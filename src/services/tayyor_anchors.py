"""ТАЙЁР: «бир марта кўрсат — кейин ўзи топсин».

Оператор ҳар куни бошқа-бошқа ҳужжатларга печать, ФИО ва имзо қўяди.
Ҳужжатлар бир хил эмас: бирида имзо жойи 1-варақда, бошқасида 2-варақда;
бирида тепада, бошқасида пастда. Шунинг учун «x=120, y=400» деб эслаб
қўйиш фойда бермайди — кейинги ҳужжатда ўша нуқта бўм-бўш жой бўлиб
чиқади.

Шу модул бошқа нарсани эслаб қолади: оператор босган жойнинг ЁНИДА нима
турганини. Қоғозда имзо жойини одам ҳам шундай топади — «Подпись» деган
сўзни ёки узун чизиқни қидиради, рақамни эмас. Демак эсда қоладигани:

* қайси сўз (ёки сўзлар) ёнида эди — «Подпись», «М.П.», «Ф.И.О.»;
* ўша сўздан қанча нарида — варақ кенглигининг улуши билан;
* остида узун чизиқ бормиди, ва чизиқнинг қайси жойида эди.

Кейинги ҳужжатда ўша сўз қидирилади — нечанчи варақда ва қаерда
бўлишидан қатъи назар — ва силжиш ўшанга нисбатан қўлланади.

Бу ерда ИИ йўқ, ва атайин: Word'да ясалган ҳужжатда «Подпись» сўзи ҳам,
узун чизиқ ҳам ҳужжатнинг ичида ҚАТЪИЙ ёзилган, уни топиш тахмин эмас.
ИИ фақат матн қатлами умуман йўқ сканер учун керак — уни чақириш
:mod:`src.services.tayyor_service` нинг иши.

Координаталар ҳамма жойда варақ ўлчамининг УЛУШИ (0..1): варақлар турли
ўлчамда бўлади, улуш эса А4'да ҳам, Letter'да ҳам бир хил жойни
кўрсатади.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Iterable

import fitz

from src.common.logging import get_logger

log = get_logger(__name__)

#: Узун чизиқ деб ҳисобланиш учун энг кам кенглик (варақ кенглигининг улуши).
#: Имзо чизиғи одатда варақнинг ярмидан узун; жадвал катаги эса калта.
MIN_LINE = 0.18

#: Чизиқ «ётиқ» саналиши учун энг катта қийшиқлик (пунктда).
FLAT = 2.0

#: Босилган нуқта чизиққа тегишли саналадиган масофа (варақ бўйининг улуши).
#: Имзо чизиқнинг УСТИГА қўйилади, шунинг учун юқорига кенгроқ қаралади.
NEAR_ABOVE = 0.035
NEAR_BELOW = 0.012

#: Лангар сўз шу доирадан узоқда бўлса, у бошқа нарсанинг сўзи.
REACH_X = 0.55
REACH_Y = 0.08

#: Шу сўзлар ёнида турган жой — одатда айнан ўша жой. Лангар танлашда
#: уларга устунлик берилади, чунки ҳужжатдан ҳужжатга ўзгармайди.
KNOWN = (
    "подпись", "подписи", "подписал", "мп", "м.п", "печать", "печати",
    "фио", "ф.и.о", "фамилия", "имя", "отчество", "руководитель",
    "директор", "начальник", "работодатель", "представитель",
    "заявитель", "исполнитель", "должность", "расшифровка",
)

_WORD = re.compile(r"[^\w]+", re.UNICODE)


def _norm(text: str) -> str:
    """Сўзни таққослашга яроқли ҳолга: кичик ҳарф, тиниш белгисиз."""
    return _WORD.sub("", (text or "").lower())


@dataclass(frozen=True)
class Spot:
    """Варақдаги бир нуқта — улуш билан."""

    page: int           # 1 дан бошлаб
    x: float            # варақ кенглигининг улуши
    y: float            # варақ бўйининг улуши

    def as_dict(self) -> dict:
        # Яхлитланмайди: лангар ёзиб-ўқилганда АЙНАН ўша жой қайтсин,
        # акс ҳолда иккита лангарни таққослаб бўлмай қолади.
        return {"page": self.page, "x": self.x, "y": self.y}

    @staticmethod
    def from_dict(raw: dict) -> "Spot":
        return Spot(page=int(raw.get("page") or 1),
                    x=float(raw.get("x") or 0.0),
                    y=float(raw.get("y") or 0.0))


@dataclass(frozen=True)
class Anchor:
    """Босилган жой — бошқа ҳужжат ҳам жавоб бера оладиган тилда."""

    #: Лангар сўзлар (меъёрлаштирилган). Бўш бўлса, фақат чизиққа таянади.
    words: tuple[str, ...] = ()
    #: Лангарнинг чап-юқори бурчагидан силжиш, улуш билан.
    dx: float = 0.0
    dy: float = 0.0
    #: Жой узун чизиқнинг устидами.
    on_line: bool = False
    #: Чизиқнинг қайси ерида — 0 чап учи, 1 ўнг учи.
    along: float = 0.0
    #: Чизиқдан қанча юқорида (улуш).
    above: float = 0.0
    #: Бир хил лангар бир неча марта учраса — нечанчиси (0 дан).
    ordinal: int = 0
    #: Ҳеч нарса топилмаса ишлатиладиган заҳира: кўрсатилган жойнинг ўзи.
    fallback: Spot | None = None

    def as_dict(self) -> dict:
        made = asdict(self)
        made["words"] = list(self.words)
        made["fallback"] = self.fallback.as_dict() if self.fallback else None
        return made

    @staticmethod
    def from_dict(raw: dict) -> "Anchor":
        spot = raw.get("fallback")
        return Anchor(
            words=tuple(str(w) for w in (raw.get("words") or [])),
            dx=float(raw.get("dx") or 0.0), dy=float(raw.get("dy") or 0.0),
            on_line=bool(raw.get("on_line")),
            along=float(raw.get("along") or 0.0),
            above=float(raw.get("above") or 0.0),
            ordinal=int(raw.get("ordinal") or 0),
            fallback=Spot.from_dict(spot) if isinstance(spot, dict) else None)


@dataclass(frozen=True)
class _Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass(frozen=True)
class _Line:
    x0: float
    x1: float
    y: float


def words_of(page: fitz.Page) -> list[_Word]:
    """Варақдаги сўзлар, ҳар бири ўз қутиси билан — улуш ўлчовида."""
    width, height = page.rect.width or 1.0, page.rect.height or 1.0
    out: list[_Word] = []
    for x0, y0, x1, y1, text, *_rest in page.get_text("words"):
        if not str(text).strip():
            continue
        out.append(_Word(str(text), x0 / width, y0 / height,
                         x1 / width, y1 / height))
    return out


def long_lines(page: fitz.Page) -> list[_Line]:
    """Варақдаги узун ётиқ чизиқлар — улуш ўлчовида, юқоридан пастга.

    Иккита кўринишда бўлади, ва иккови ҳам қидирилади:

    * чизилган чизиқ (Word'даги «граница» ёки чизиқ шакли);
    * тагчизиқлар сатри — «________» — бу матн, лекин одам уни чизиқ деб
      кўради ва имзони ўшанинг устига қўяди.
    """
    width, height = page.rect.width or 1.0, page.rect.height or 1.0
    found: list[_Line] = []

    for drawing in page.get_drawings():
        for item in drawing.get("items", []):
            if item[0] == "l":                      # чизиқ
                (ax, ay), (bx, by) = item[1], item[2]
            elif item[0] == "re":                   # жуда ясси тўртбурчак
                rect = item[1]
                if rect.height > FLAT:
                    continue
                ax, ay, bx, by = rect.x0, rect.y0, rect.x1, rect.y1
            else:
                continue
            if abs(ay - by) > FLAT:
                continue
            x0, x1 = sorted((ax, bx))
            if (x1 - x0) / width < MIN_LINE:
                continue
            found.append(_Line(x0 / width, x1 / width,
                               ((ay + by) / 2) / height))

    for word in words_of(page):
        if set(word.text) <= {"_"} and len(word.text) >= 4:
            if (word.x1 - word.x0) >= MIN_LINE:
                found.append(_Line(word.x0, word.x1, word.y1))

    return sorted(found, key=lambda ln: (ln.y, ln.x0))


def _near_line(lines: Iterable[_Line], spot: Spot) -> _Line | None:
    """Босилган нуқта қайси чизиққа тегишли."""
    best: _Line | None = None
    best_gap = 1e9
    for line in lines:
        if not (line.x0 - 0.05 <= spot.x <= line.x1 + 0.05):
            continue
        gap = spot.y - line.y          # мусбат: нуқта чизиқдан пастда
        if -NEAR_ABOVE <= gap <= NEAR_BELOW and abs(gap) < best_gap:
            best, best_gap = line, abs(gap)
    return best


def _anchor_words(words: list[_Word], spot: Spot) -> list[_Word]:
    """Нуқтага энг яқин турган маъноли сўз (ёки «М.П.» каби жуфтлик).

    Танланганда таниш сўзларга устунлик берилади: улар ҳужжатдан
    ҳужжатга ўзгармайди, одамнинг исми эса ҳар сафар бошқа.
    """
    candidates: list[tuple[float, int, _Word]] = []
    for word in words:
        clean = _norm(word.text)
        if len(clean) < 2 or clean.isdigit():
            continue
        dx, dy = spot.x - word.x0, spot.y - word.y1
        if abs(dx) > REACH_X or abs(dy) > REACH_Y:
            continue
        known = 0 if any(clean.startswith(k) for k in KNOWN) else 1
        candidates.append(((dx * dx + dy * dy) ** 0.5, known, word))
    if not candidates:
        return []
    candidates.sort(key=lambda item: (item[1], item[0]))
    return [candidates[0][2]]


def learn(doc: fitz.Document, spot: Spot) -> Anchor:
    """Оператор кўрсатган жойни кейинги ҳужжат ҳам топа оладиган қилиб ёзиш."""
    page = doc[spot.page - 1]
    words = words_of(page)
    lines = long_lines(page)

    line = _near_line(lines, spot)
    picked = _anchor_words(words, spot)
    if not picked and line is None:
        log.info("ТАЙЁР: лангар топилмади — жой ўзи эсда қолади")
        return Anchor(fallback=spot)

    words_key: tuple[str, ...] = ()
    dx = dy = 0.0
    ordinal = 0
    if picked:
        anchor = picked[0]
        words_key = (_norm(anchor.text),)
        dx, dy = spot.x - anchor.x0, spot.y - anchor.y1
        ordinal = _ordinal_of(doc, words_key, spot.page, anchor)

    along = above = 0.0
    if line is not None:
        span = max(line.x1 - line.x0, 1e-6)
        along = min(max((spot.x - line.x0) / span, 0.0), 1.0)
        above = line.y - spot.y

    return Anchor(words=words_key, dx=dx, dy=dy, on_line=line is not None,
                  along=along, above=above, ordinal=ordinal, fallback=spot)


def _ordinal_of(doc: fitz.Document, words: tuple[str, ...], page_no: int,
                anchor: _Word) -> int:
    """Бир хил лангар бир неча марта учраса — бу нечанчиси."""
    seen = 0
    for index in range(doc.page_count):
        for word in words_of(doc[index]):
            if _norm(word.text) != words[0]:
                continue
            if index + 1 == page_no and abs(word.y0 - anchor.y0) < 1e-6 \
                    and abs(word.x0 - anchor.x0) < 1e-6:
                return seen
            seen += 1
    return 0


def locate(doc: fitz.Document, anchor: Anchor) -> Spot | None:
    """Шу лангарни ЯНГИ ҳужжатдан топиш. Топилмаса — ``None``.

    Варақ рақами эсланмайди, атайин: бир ҳужжатда имзо 1-варақда, бошқасида
    2-варақда бўлади. Лангар қаерда бўлса, жой ҳам ўша ерда.
    """
    if anchor.words:
        spot = _by_words(doc, anchor)
        if spot is not None:
            return spot
    if anchor.on_line:
        spot = _by_line_alone(doc, anchor)
        if spot is not None:
            return spot
    return None


def _by_words(doc: fitz.Document, anchor: Anchor) -> Spot | None:
    matches: list[tuple[int, _Word]] = []
    for index in range(doc.page_count):
        for word in words_of(doc[index]):
            if _norm(word.text) == anchor.words[0]:
                matches.append((index + 1, word))
    if not matches:
        return None
    page_no, word = matches[min(anchor.ordinal, len(matches) - 1)]

    guess = Spot(page_no, word.x0 + anchor.dx, word.y1 + anchor.dy)
    if anchor.on_line:
        # Чизиқ янги ҳужжатда бошқа жойдан бошланиши мумкин, шунинг учун
        # «нуқта чизиқнинг устидами» деб эмас, БЎЙИ бўйича қидирилади:
        # лангардан қанча пастда эди — ўшанча пастдаги чизиқ. Чап-ўнги
        # эса `along` дан келади.
        line = _line_near_y(long_lines(doc[page_no - 1]), guess.y)
        if line is not None:
            return _on(line, page_no, anchor)
    return guess


#: Қайта топишда чизиқ шу масофагача «ўша чизиқ» саналади (варақ бўйининг
#: улуши). Ўрганишдагидан кенгроқ: ҳужжатлар бир хил терилмайди.
_SAME_LINE = 0.03


def _line_near_y(lines: list[_Line], y: float) -> _Line | None:
    best, best_gap = None, _SAME_LINE
    for line in lines:
        gap = abs(line.y - y)
        if gap <= best_gap:
            best, best_gap = line, gap
    return best


def _by_line_alone(doc: fitz.Document, anchor: Anchor) -> Spot | None:
    """Лангар сўз топилмаса — ўша тартибдаги узун чизиқ."""
    lines: list[tuple[int, _Line]] = []
    for index in range(doc.page_count):
        lines.extend((index + 1, line) for line in long_lines(doc[index]))
    if not lines:
        return None
    page_no, line = lines[min(anchor.ordinal, len(lines) - 1)]
    return _on(line, page_no, anchor)


def _on(line: _Line, page_no: int, anchor: Anchor) -> Spot:
    span = line.x1 - line.x0
    return Spot(page_no, line.x0 + anchor.along * span, line.y - anchor.above)
