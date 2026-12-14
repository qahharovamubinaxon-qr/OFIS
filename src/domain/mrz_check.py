"""Checking a machine-readable zone someone else printed — ICAO 9303.

:mod:`src.domain.mrz` BUILDS a strip from the worker's data. This module does
the opposite: it takes a strip off a document the office was handed — a
passport, an ID card, a visa — and works out whether its check digits add up.

Every check digit is the weighted 7-3-1 sum of the characters before it
(:func:`src.domain.document_number.check_digit`). A real document printer
never gets one wrong, so a wrong digit means one of three things: the strip
was misread, the photo was edited, or the document is not genuine. This
module cannot tell those apart and does not pretend to — it reports which
field fails and leaves the judgement to the operator.

Layouts covered (ICAO 9303 parts 4–7):

* TD3   — passport, 2 × 44
* TD2   — ID document, 2 × 36
* TD1   — ID card, 3 × 30
* MRV-A — visa sticker, 2 × 44, no composite digit
* MRV-B — visa sticker, 2 × 36, no composite digit
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date

from src.domain.document_number import check_digit

FILLER = "<"

#: Letters a reader in the wrong alphabet hands back instead of the Latin
#: ones a strip is printed in — they look identical and break the arithmetic.
_LOOKALIKES = str.maketrans({
    "А": "A", "В": "B", "С": "C", "Е": "E", "К": "K", "М": "M", "Н": "H",
    "О": "O", "Р": "P", "Т": "T", "Х": "X", "У": "Y", "І": "I",
    "«": FILLER, "‹": FILLER, "≤": FILLER, "＜": FILLER,
})

FORMATS: dict[str, str] = {
    "TD3": "Паспорт (TD3, 2×44)",
    "TD2": "ID ҳужжат (TD2, 2×36)",
    "TD1": "ID карта (TD1, 3×30)",
    "MRV-A": "Виза (MRV-A, 2×44)",
    "MRV-B": "Виза (MRV-B, 2×36)",
}


@dataclass(frozen=True)
class DigitCheck:
    """One check digit: what the strip says and what the arithmetic says."""

    label: str
    value: str
    printed: str
    expected: str
    #: The weighted 7-3-1 sum itself, so a failure can be ARGUED with rather
    #: than believed: «йиғинди 102 → 2» is checkable by hand on the spot.
    total: int = 0

    @property
    def ok(self) -> bool:
        # an empty optional field may carry «<» where the digit would be 0
        printed = "0" if self.printed == FILLER else self.printed
        return bool(self.expected) and printed == self.expected


@dataclass(frozen=True)
class MrzReport:
    """Everything read off one strip, and every check made on it."""

    kind: str = ""
    lines: tuple[str, ...] = ()
    document_code: str = ""
    issuer: str = ""
    surname: str = ""
    given_names: str = ""
    number: str = ""
    nationality: str = ""
    birth: date | None = None
    sex: str = ""
    expiry: date | None = None
    optional: str = ""
    checks: tuple[DigitCheck, ...] = ()
    problems: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def readable(self) -> bool:
        return bool(self.kind) and not self.problems

    @property
    def ok(self) -> bool:
        return self.readable and all(c.ok for c in self.checks)

    @property
    def failed(self) -> list[DigitCheck]:
        return [c for c in self.checks if not c.ok]


# ----------------------------------------------------------------------
def normalize(text: str) -> list[str]:
    """Pasted or read text → clean strip lines: upper case, no spaces."""
    out: list[str] = []
    for raw in (text or "").replace("\r", "\n").split("\n"):
        line = "".join(raw.split()).upper().translate(_LOOKALIKES)
        if line:
            out.append(line)
    return out


#: The widths a strip's lines may have, by how many lines it carries.
_WIDTHS: dict[int, tuple[int, ...]] = {2: (44, 36), 3: (30,)}

#: How many characters may be ADDED to a short line. Padding is invented, so
#: only a little of it can ever be right: a few «<» short is a reader that
#: dropped some filler, a dozen short is a strip that was never read whole.
_MAX_PAD = 4


def fit(lines: list[str]) -> tuple[list[str], list[str]]:
    """Bring each line to its layout's width using the FILLER at its end only.

    The tail of a strip is padding — «<» to the end of the field — and it is
    the part a reader gets wrong most often: an extra «<» or five, or one too
    few. None of it carries meaning.

    Refusing a strip because its padding came back long is exactly what the
    office hit: a Polish D visa whose every check digit was right, turned
    away for being 41 characters instead of 36.

    Only filler is ever cut, and only a few characters are ever added — so a
    line that is short of REAL data stays short, its check digits fail, and
    the report says so instead of papering over it. Every adjustment is
    reported back, so nothing happens silently.
    """
    widths = _WIDTHS.get(len(lines), ())
    best: tuple[int, list[str], list[str]] | None = None
    for width in widths:
        fitted: list[str] = []
        notes: list[str] = []
        cost = 0
        for number, line in enumerate(lines, start=1):
            if len(line) > width:
                if line[width:].strip(FILLER):
                    break                      # ортиқчаси тўлдирувчи эмас
                fitted.append(line[:width])
                notes.append(f"{number}-қатор: охиридаги {len(line) - width} та "
                             f"ортиқча «{FILLER}» ҳисобга олинмади "
                             f"({len(line)} → {width}).")
                cost += len(line) - width
            elif len(line) < width:
                short = width - len(line)
                if short > _MAX_PAD:
                    break
                fitted.append(line + FILLER * short)
                notes.append(f"{number}-қатор: етишмаган {short} та "
                             f"«{FILLER}» тўлдирилди ({len(line)} → {width}).")
                cost += short
            else:
                fitted.append(line)
        else:
            if best is None or cost < best[0]:
                best = (cost, fitted, notes)
    return (best[1], best[2]) if best else (lines, [])


def detect(lines: list[str]) -> str:
    """Which layout these lines are, or "" when they are none of them."""
    widths = [len(x) for x in lines]
    if widths == [30, 30, 30]:
        return "TD1"
    if widths == [44, 44]:
        return "MRV-A" if lines[0].startswith("V") else "TD3"
    if widths == [36, 36]:
        return "MRV-B" if lines[0].startswith("V") else "TD2"
    return ""


def _date(six: str, *, birth: bool, today: date) -> date | None:
    """YYMMDD → a date. Births go back a century when they would be future."""
    if len(six) != 6 or not six.isdigit():
        return None
    yy, mm, dd = int(six[:2]), int(six[2:4]), int(six[4:])
    century = 1900 if birth and 2000 + yy > today.year else 2000
    try:
        return date(century + yy, mm, dd)
    except ValueError:
        return None


def _words(zone: str) -> str:
    return " ".join(part for part in zone.split(FILLER) if part)


def _names(zone: str) -> tuple[str, str]:
    """«RUSTAMI<<ISMON<<<<» → («RUSTAMI», «ISMON»)."""
    surname, _, given = zone.partition(FILLER * 2)
    return _words(surname), _words(given)


_WEIGHTS = (7, 3, 1)


def weighted_total(value: str) -> int:
    """The 7-3-1 sum behind a check digit — shown so it can be re-done by hand.

    The same rules :func:`src.domain.document_number.check_digit` applies;
    this only keeps the running total it throws away.
    """
    total = 0
    for i, char in enumerate(value):
        if char.isdigit():
            digit = int(char)
        elif char == FILLER:
            digit = 0
        elif char.isalpha():
            digit = ord(char.upper()) - 55
        else:
            return 0
        total += digit * _WEIGHTS[i % 3]
    return total


def _digit(label: str, value: str, printed: str) -> DigitCheck:
    return DigitCheck(label=label, value=value, printed=printed,
                      expected=check_digit(value), total=weighted_total(value))


def _sex(letter: str) -> str:
    return letter if letter in ("M", "F") else ""


# ----------------------------------------------------------------------
def _two_line(kind: str, l1: str, l2: str, today: date) -> MrzReport:
    """TD3, TD2, MRV-A and MRV-B share line two up to the expiry digit."""
    surname, given = _names(l1[5:])
    checks = [
        _digit("Ҳужжат рақами", l2[0:9], l2[9]),
        _digit("Туғилган сана", l2[13:19], l2[19]),
        _digit("Амал қилиш муддати", l2[21:27], l2[27]),
    ]
    optional = l2[28:]
    if kind == "TD3":
        checks.append(_digit("Шахсий рақам", l2[28:42], l2[42]))
        checks.append(_digit("Умумий (composite)",
                             l2[0:10] + l2[13:20] + l2[21:43], l2[43]))
        optional = l2[28:42]
    elif kind == "TD2":
        checks.append(_digit("Умумий (composite)",
                             l2[0:10] + l2[13:20] + l2[21:35], l2[35]))
        optional = l2[28:35]
    return MrzReport(
        kind=kind, lines=(l1, l2), document_code=l1[0:2].rstrip(FILLER),
        issuer=l1[2:5].rstrip(FILLER), surname=surname, given_names=given,
        number=l2[0:9].rstrip(FILLER), nationality=l2[10:13].rstrip(FILLER),
        birth=_date(l2[13:19], birth=True, today=today), sex=_sex(l2[20]),
        expiry=_date(l2[21:27], birth=False, today=today),
        optional=optional.strip(FILLER), checks=tuple(checks),
    )


def _td1(l1: str, l2: str, l3: str, today: date) -> MrzReport:
    """ID card. A number longer than nine runs on into the optional field."""
    number, number_digit = l1[5:14], l1[14]
    optional1 = l1[15:30]
    if number_digit == FILLER and optional1.strip(FILLER):
        tail = optional1.split(FILLER, 1)[0]
        number, number_digit = number + tail[:-1], tail[-1]
    surname, given = _names(l3)
    checks = (
        _digit("Ҳужжат рақами", number, number_digit),
        _digit("Туғилган сана", l2[0:6], l2[6]),
        _digit("Амал қилиш муддати", l2[8:14], l2[14]),
        _digit("Умумий (composite)",
               l1[5:30] + l2[0:7] + l2[8:15] + l2[18:29], l2[29]),
    )
    return MrzReport(
        kind="TD1", lines=(l1, l2, l3), document_code=l1[0:2].rstrip(FILLER),
        issuer=l1[2:5].rstrip(FILLER), surname=surname, given_names=given,
        number=number.rstrip(FILLER), nationality=l2[15:18].rstrip(FILLER),
        birth=_date(l2[0:6], birth=True, today=today), sex=_sex(l2[7]),
        expiry=_date(l2[8:14], birth=False, today=today),
        optional=(optional1 + l2[18:29]).strip(FILLER), checks=checks,
    )


def check(text: str | list[str], today: date | None = None) -> MrzReport:
    """Read a strip and run every check digit it carries.

    Never raises on bad input: a strip that is not one comes back with
    ``problems`` filled in and ``readable`` false.
    """
    today = today or date.today()
    lines = normalize(text if isinstance(text, str) else "\n".join(text))
    lines, fitted = fit(lines)
    kind = detect(lines)
    if not kind:
        widths = ", ".join(str(len(x)) for x in lines) or "0"
        return MrzReport(lines=tuple(lines), problems=(
            f"МРЗ формати аниқланмади: қаторлар узунлиги {widths}. "
            "Кутилган: 2×44 (паспорт/виза), 2×36 (виза/ID) ёки 3×30 (ID карта).",
        ))
    bad = sorted({c for line in lines for c in line
                  if not (c.isascii() and (c.isalnum() or c == FILLER))})
    if bad:
        return MrzReport(kind=kind, lines=tuple(lines), problems=(
            "МРЗда рухсат этилмаган белгилар бор: " + " ".join(bad),
        ))

    report = (_td1(lines[0], lines[1], lines[2], today) if kind == "TD1"
              else _two_line(kind, lines[0], lines[1], today))

    notes: list[str] = list(fitted)
    if report.birth is None:
        notes.append("Туғилган сана нотўғри ёки ўқилмади.")
    elif report.birth > today:
        notes.append("Туғилган сана келажакда — хато.")
    if report.expiry is None:
        notes.append("Амал қилиш муддати нотўғри ёки ўқилмади.")
    elif report.expiry < today:
        notes.append(f"Ҳужжат муддати ўтган: {report.expiry:%d.%m.%Y}.")
    elif report.birth is not None and report.expiry <= report.birth:
        notes.append("Амал муддати туғилган санадан олдин — хато.")
    if not report.sex:
        notes.append("Жинси белгиси нотўғри: «M» ёки «F» бўлиши керак.")
    if len(report.issuer) != 3 or not report.issuer.isalpha():
        notes.append("Берган давлат коди уч ҳарф эмас.")
    elif report.nationality and (len(report.nationality) != 3
                                 or not report.nationality.isalpha()):
        notes.append("Фуқаролик коди уч ҳарф эмас.")
    return replace(report, notes=tuple(notes))


def _day(when: date | None) -> str:
    return f"{when:%d.%m.%Y}" if when else "—"


def as_text(report: MrzReport) -> str:
    """The report as plain text — for Telegram, the screen and the log."""
    if not report.readable:
        return "❌ " + "\n".join(report.problems)
    head = ("✅ МРЗ тўғри — барча назорат рақамлари мос келди."
            if report.ok else
            f"❌ МРЗда хато: {len(report.failed)} та назорат рақами мос эмас.")
    rows = [head, "",
            f"Тури: {FORMATS.get(report.kind, report.kind)}",
            f"Берган давлат: {report.issuer or '—'}",
            f"Ф.И.: {report.surname} {report.given_names}".rstrip(),
            f"Рақам: {report.number or '—'}",
            f"Фуқаролиги: {report.nationality or '—'}",
            f"Туғилган: {_day(report.birth)}",
            f"Жинси: {report.sex or '—'}",
            f"Муддати: {_day(report.expiry)}",
            ""]
    for c in report.checks:
        if c.ok:
            rows.append(f"✅ {c.label}")
        else:
            rows.append(f"❌ {c.label} — МРЗда {c.printed}, "
                        f"тўғриси {c.expected or '?'} "
                        f"(7-3-1 йиғиндиси {c.total} → {c.expected or '?'})")
    if report.notes:
        rows += [""] + [f"⚠️ {n}" for n in report.notes]
    if not report.ok:
        rows += ["", "Сабаби: МРЗ нотўғри ўқилган, расм таҳрирланган ёки "
                     "ҳужжат сохта бўлиши мумкин. Асл ҳужжатни кўринг."]
    return "\n".join(rows)


__all__ = ["DigitCheck", "FORMATS", "MrzReport", "as_text", "check", "detect",
           "normalize"]
