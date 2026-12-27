"""ПАСПОРТ PDF — бир нечта одамнинг ҳужжатини кетма-кет тайёрлаш.

Расмни текислаш ва А4 га жойлашни :mod:`src.services.passport_pdf` қилади —
у тайёр ҳолда берилган ва ўзгартирилмайди. Бу ерда унинг атрофидаги иш:

* ҳар одамга алоҳида ПДФ, бири йиқилса қолгани тўхтамайди;
* паспорт билан картадаги фамилия, туғилган сана ва паспорт рақами
  солиштирилади — **фақат огоҳлантириш учун**. Дастур ҳеч нарсани ўзи
  тузатмайди: ҳужжатдаги ёзув нима бўлса, ўша қоғозга тушади;
* хатолар одам тушунадиган сўз билан қайтарилади.

Логга ишчининг исми ҳам, паспорт рақами ҳам ёзилмайди — фақат нечта
ҳужжат тайёрлангани. Натижалар `output/pasport_pdf` да, мавжуд файл
ҳеч қачон устидан ёзилмайди.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Sequence

from src.common.errors import OfisError
from src.common.logging import get_logger
from src.config import paths

log = get_logger(__name__)

SECTION = "pasport_pdf"

#: Қайси файллар қабул қилинади.
KINDS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".pdf")

#: Иккита услуб: ранглар асл ҳолида, ёки сканердагидек тозаланган.
STYLES = (("color", "Рангли (асл)"), ("scan", "Сканер"))

#: Картадан сўраладиган майдонлар — паспорт билан солиштириш учун.
#: Номлар рус тилида, чунки ҳужжатнинг ўзи шу тилда.
CARD_FIELDS = ("Фамилия", "Дата рождения", "Номер паспорта")


@dataclass(frozen=True)
class Person:
    """Битта одам: паспорти, (ихтиёрий) картаси ва файл номи."""

    passport: Path
    card: Path | None = None
    name: str = ""
    #: Автомат топилмаса, оператор белгилаган 4 бурчак — асл расм
    #: координатасида.
    passport_corners: list | None = None
    card_corners: list | None = None

    def label(self) -> str:
        return self.name.strip() or self.passport.stem


@dataclass(frozen=True)
class Made:
    """Нима чиқди: ПДФ, ёки хато, ва огоҳлантиришлар."""

    person: Person
    pdf: Path | None = None
    error: str = ""
    warnings: tuple[str, ...] = field(default_factory=tuple)
    #: Ҳужжатнинг чегараси топилмади — оператор 4 бурчакни ўзи
    #: кўрсатиши керак. Бу ҲОЛАТ, хато матни эмас: матнга қараб
    #: иш тутилса, бир сўз ўзгариши билан ойна очилмай қоларди.
    needs_corners: bool = False

    @property
    def ok(self) -> bool:
        return self.pdf is not None


def output_dir() -> Path:
    folder = paths.output_dir() / SECTION
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _same(left: str, right: str) -> bool:
    """Иккита ёзув бир нарсами — бўшлиқ ва ҳарф катталиги ҳисобга олинмай."""
    def plain(text: str) -> str:
        return "".join(ch for ch in (text or "").upper() if ch.isalnum())
    a, b = plain(left), plain(right)
    return bool(a) and bool(b) and a == b


def cross_check(ocr, passport: Path, card: Path | None) -> tuple[str, ...]:
    """Паспорт билан карта бир одамникими.

    Фарқ топилса айтилади, лекин ҲЕЧ НАРСА ТУЗАТИЛМАЙДИ: қоғозга ҳужжатда
    нима ёзилган бўлса ўша тушади, ва қарорни оператор чиқаради.

    ИИ йўқ бўлса ёки ўқий олмаса — жим. Текширув бор нарсанинг устига
    қўшимча, унинг ўрнига эмас.
    """
    if card is None or ocr is None or not ocr.available():
        return ()
    try:
        read = ocr.read_passport(passport.read_bytes())
        said = ocr.read_named([card.read_bytes()], list(CARD_FIELDS))
    except Exception as exc:                            # noqa: BLE001
        log.info("ПАСПОРТ PDF: солиштириб бўлмади (%s)", type(exc).__name__)
        return ()

    out: list[str] = []
    surname = said.get("Фамилия", "")
    if surname and read.surname and not _same(surname, read.surname):
        out.append("Фамилия паспортда ва картада бошқа-бошқа")
    number = said.get("Номер паспорта", "")
    if number and read.number and not _same(number, read.number):
        out.append("Паспорт рақами картада бошқача ёзилган")
    born = said.get("Дата рождения", "")
    if born and read.birth_date:
        digits = "".join(ch for ch in born if ch.isdigit())
        theirs = read.birth_date.strftime("%d%m%Y")
        if len(digits) == 8 and digits != theirs:
            out.append("Туғилган сана паспортда ва картада мос келмади")
    if out:
        log.info("ПАСПОРТ PDF: %d та фарқ топилди", len(out))
    return tuple(out)


def make_one(person: Person, style: str = "color", *, ocr=None,
             folder: Path | None = None) -> Made:
    """Битта одамнинг ПДФ и. Хато бўлса — ташланмайди, айтилади."""
    from src.services.passport_pdf import make_pdf

    if not person.passport.exists():
        return Made(person, error="Паспорт файли топилмади.")
    if person.card is not None and not person.card.exists():
        return Made(person, error="Карта файли топилмади.")

    warnings = cross_check(ocr, person.passport, person.card)
    try:
        made = make_pdf(
            person.passport, folder or output_dir(),
            card_path=person.card, name=person.name or None, style=style,
            passport_corners=person.passport_corners,
            card_corners=person.card_corners)
    except ValueError as exc:
        # Ҳужжат чегараси топилмади. ПДФ ЯСАЛМАЙДИ: асл қийшиқ расмни
        # ўзгаришсиз қоғозга чиқариш — ишни қилмай, қилдим деб кўрсатиш.
        # Оператор бурчакларни ўзи белгилайди.
        return Made(person, error=str(exc), warnings=warnings,
                    needs_corners=True)
    except OfisError as exc:
        return Made(person, error=exc.message, warnings=warnings)
    except Exception as exc:                            # noqa: BLE001
        log.warning("ПАСПОРТ PDF: тайёрлаб бўлмади (%s)", type(exc).__name__)
        return Made(person, error=f"Тайёрлаб бўлмади: {exc}",
                    warnings=warnings)
    return Made(person, pdf=Path(made), warnings=warnings)


def make_all(people: Sequence[Person], style: str = "color", *, ocr=None,
             folder: Path | None = None,
             on_step: Callable[[str], None] | None = None) -> list[Made]:
    """Ҳар одамга алоҳида ПДФ. Бири йиқилса, қолгани давом этади."""
    out: list[Made] = []
    for index, person in enumerate(people, start=1):
        if on_step is not None:
            try:
                on_step(f"{index} / {len(people)} — {person.label()}")
            except Exception:                           # noqa: BLE001
                pass
        out.append(make_one(person, style, ocr=ocr, folder=folder))
    log.info("ПАСПОРТ PDF: %d та ҳужжатдан %d таси тайёр",
             len(out), sum(1 for m in out if m.ok))
    return out
