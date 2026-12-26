"""ТАЙЁР — тайёр ҳужжатга печать, ФИО ва имзо қўйиш.

Оператор ишчининг ҳужжатини ПДФ ҳолида олади, унга идоранинг электрон
печати ва имзосини қўяди, ФИО ни ёзади, ва натижани WhatsApp орқали
юборади. Қўлда қилинганда бу ҳар ҳужжатга бир неча дақиқа.

Бўлим шуни қилади, ва энг муҳими — **жойни эслаб қолади**. Бир марта
кўрсатилади: «печать мана бу ерга, ФИО мана бу чизиққа, имзо ундан
кейин». Кейинги ҳужжатларда жой ўзи топилади
(:mod:`src.services.tayyor_anchors`) — варақ рақами ва баландлиги бошқа
бўлса ҳам. Топилмаса, ҳеч нарса ўйлаб топилмайди: оператор ўзи босади.

Нима қаерда туради
------------------
::

    <AppData>/OFIS/templates/tayyor/stamp.png      идоранинг печати
                                   /signature.png  имзо
                                   /anchors.json   «қаерга қўйилади»
                                   /style.json     ранг, ўлчам, шрифт

AppData да, чунки дастур ёнига ёзилган нарса EXE қайта йиғилганда
йўқолади — бир марта созланган печать эса йўқолмаслиги керак.

Чизишни бу модул ўзи қилмайди: УНИВЕРСАЛ бўлимининг рендерери
(:mod:`src.pdf.universal_renderer`) аллақачон матнни ҳам, печать ва
имзо расмини ҳам ранги, ўлчами ва шрифти билан чиза олади. Иккинчи
нусхасини ёзиш — иккинчи хато манбаи.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, replace
from pathlib import Path

import fitz

from src.common.errors import ValidationError
from src.common.logging import get_logger
from src.config import paths
from src.pdf.trud8_fields import BLACK, DEFAULT_FAMILY, Field
from src.pdf.universal_fields import SIGNATURE, STAMP, UniversalData
from src.pdf.universal_renderer import font_file, render
from src.services.tayyor_anchors import Anchor, Spot, learn, locate

log = get_logger(__name__)

SECTION = "tayyor"

#: Ҳужжатга қўйиладиган учта нарса. `fio` — матн, қолган иккови — расм.
FIO = "fio"
WHAT = (STAMP, FIO, SIGNATURE)
WHAT_LABELS = {
    STAMP: "🔴 Печать",
    FIO: "✍️ Фамилия Исм Отаси",
    SIGNATURE: "✒️ Имзо",
}

#: Расм сифатида қўйиладиганлар — уларнинг «ўлчами» бу БАЛАНДЛИГИ.
PICTURES = (STAMP, SIGNATURE)

ANCHORS_FILE = "anchors.json"
STYLE_FILE = "style.json"

#: Оператор танлаган сиёҳ ранги: #160896 — қуюқ кўк, ҳақиқий ручка каби.
PEN = (0x16 / 255, 0x08 / 255, 0x96 / 255)

#: ФИО чизиқ устига қўл билан ёзилгандек кўринсин деб, оператор қўл
#: ёзуви шрифтини танлади. Компютерда ўрнатилмаган бўлса, чизувчи ўзи
#: оддий шрифтга ўтади — ҳужжат барибир чиқади.
PEN_FONT = "Eskal Font4You"

#: Бошланғич ўлчамлар — варақ БЎЙИНИНГ улуши (рендерер шундай ўқийди:
#: `size * page.height`). А4 да 0.0130 ≈ 11 pt матн, 0.134 ≈ 4 см печать,
#: 0.068 ≈ 2 см имзо. Улуш бўлгани учун Letter да ҳам шу нисбатда чиқади.
DEFAULT_SIZE = {STAMP: 0.134, FIO: 0.0130, SIGNATURE: 0.068}

#: ФИО дан кейин имзо қўйилганда орадаги бўшлиқ — битта пробел эни.
#: Оператор шундай сўради: «ФИО ни ёзиб тугаган жойидан битта пробел
#: ташлаб имзони қўяди».
ONE_SPACE = " "


@dataclass(frozen=True)
class Style:
    """Бир нарса қандай кўринишда қўйилади."""

    #: Варақ бўйининг улуши. Расмлар учун бу БАЛАНДЛИГИ.
    size: float = 0.0130
    colour: tuple[float, float, float] = BLACK
    font: str = DEFAULT_FAMILY
    bold: bool = False

    def as_dict(self) -> dict:
        return {"size": self.size, "colour": list(self.colour),
                "font": self.font, "bold": self.bold}

    @staticmethod
    def from_dict(raw: dict, fallback: float = 0.0130) -> "Style":
        colour = raw.get("colour") or list(BLACK)
        try:
            ink = (float(colour[0]), float(colour[1]), float(colour[2]))
        except (TypeError, ValueError, IndexError):
            ink = BLACK
        return Style(size=float(raw.get("size") or fallback), colour=ink,
                     font=str(raw.get("font") or DEFAULT_FAMILY),
                     bold=bool(raw.get("bold")))


@dataclass(frozen=True)
class ReadyResult:
    pdf: Path
    placed: tuple[str, ...]


def home() -> Path:
    folder = paths.user_templates_dir() / SECTION
    folder.mkdir(parents=True, exist_ok=True)
    return folder


# ----------------------------------------------------------- печать, имзо
def picture_of(which: str) -> Path | None:
    """Идоранинг печати ёки имзоси — бир марта юкланади, доим шу ишлатилади."""
    if which not in PICTURES:
        return None
    found = home() / f"{which}.png"
    return found if found.exists() else None


def set_picture(which: str, source: Path | str) -> Path:
    if which not in PICTURES:
        raise ValidationError(f"«{which}» — расм эмас.")
    src = Path(source)
    if not src.exists():
        raise ValidationError(f"Файл топилмади: {src.name}")
    dest = home() / f"{which}.png"
    shutil.copyfile(src, dest)
    log.info("ТАЙЁР: %s юкланди (%s)", which, src.name)
    return dest


def clear_picture(which: str) -> None:
    found = picture_of(which)
    if found is not None:
        found.unlink()
        log.info("ТАЙЁР: %s ўчирилди", which)


# ------------------------------------------------------------- жойлар
def anchors() -> dict[str, Anchor]:
    """«Қаерга қўйилади» — ўрганилганича."""
    store = home() / ANCHORS_FILE
    if not store.exists():
        return {}
    try:
        raw = json.loads(store.read_text("utf-8"))
    except (OSError, ValueError):
        log.warning("ТАЙЁР: жойлар ўқилмади — қайтадан кўрсатилади")
        return {}
    if not isinstance(raw, dict):
        return {}
    return {key: Anchor.from_dict(value) for key, value in raw.items()
            if key in WHAT and isinstance(value, dict)}


def _save_anchors(kept: dict[str, Anchor]) -> None:
    (home() / ANCHORS_FILE).write_text(
        json.dumps({k: v.as_dict() for k, v in kept.items()},
                   ensure_ascii=False, indent=2), encoding="utf-8")


def remember(what: str, pdf: Path | str, spot: Spot) -> Anchor:
    """«Мана бу ерга» — кўрсатилган жойни кейинги ҳужжатлар учун ёзиб олиш."""
    if what not in WHAT:
        raise ValidationError(f"«{what}» — бўлимда бундай нарса йўқ.")
    with fitz.open(str(pdf)) as doc:
        if not 1 <= spot.page <= doc.page_count:
            raise ValidationError("Бундай варақ йўқ.")
        anchor = learn(doc, spot)
    kept = anchors()
    kept[what] = anchor
    _save_anchors(kept)
    log.info("ТАЙЁР: %s жойи ёзиб олинди (лангар: %s)", what,
             ", ".join(anchor.words) or "чизиқ")
    return anchor


def forget(what: str) -> None:
    kept = anchors()
    if kept.pop(what, None) is not None:
        _save_anchors(kept)
        log.info("ТАЙЁР: %s жойи унутилди", what)


def suggest(pdf: Path | str) -> dict[str, Spot | None]:
    """Шу ҳужжатда ҳар нарса қаерга тушиши — топилганича.

    Топилмагани ``None`` бўлиб қайтади: бу «билмадим» дегани, ва ойна
    операторга ўша нарсани босишни айтади. Ўзидан жой ўйлаб топилмайди —
    нотўғри жойга босилган печать ҳужжатни бузади.
    """
    kept = anchors()
    if not kept:
        return {}
    out: dict[str, Spot | None] = {}
    with fitz.open(str(pdf)) as doc:
        for what, anchor in kept.items():
            out[what] = locate(doc, anchor)
    found = [w for w, s in out.items() if s is not None]
    log.info("ТАЙЁР: %d жойдан %d таси топилди (%s)", len(out), len(found),
             ", ".join(found) or "—")
    return out


# ------------------------------------------------------------- услуб
#: Ҳеч нарса танланмаганда нима бўлади. Оператор айтганича: ФИО ва имзо
#: қуюқ кўк сиёҳда, ФИО қўл ёзуви шрифтида. Печать — ўз расми қандай
#: бўлса шундай, унга ранг берилмайди.
DEFAULT_STYLE = {
    STAMP: Style(size=DEFAULT_SIZE[STAMP]),
    FIO: Style(size=DEFAULT_SIZE[FIO], colour=PEN, font=PEN_FONT),
    SIGNATURE: Style(size=DEFAULT_SIZE[SIGNATURE], colour=PEN),
}


def styles() -> dict[str, Style]:
    store = home() / STYLE_FILE
    raw: dict = {}
    if store.exists():
        try:
            loaded = json.loads(store.read_text("utf-8"))
            raw = loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            log.warning("ТАЙЁР: услуб ўқилмади — бошланғичи олинади")
    return {what: (Style.from_dict(raw[what])
                   if isinstance(raw.get(what), dict) else DEFAULT_STYLE[what])
            for what in WHAT}


def save_styles(chosen: dict[str, Style]) -> None:
    (home() / STYLE_FILE).write_text(
        json.dumps({k: v.as_dict() for k, v in chosen.items()},
                   ensure_ascii=False, indent=2), encoding="utf-8")


# ------------------------------------------------------------- қўйиш
def _field(what: str, spot: Spot, style: Style) -> Field:
    return Field(key=what, page=spot.page, x=spot.x, baseline=spot.y,
                 size=style.size, bold=style.bold, font=style.font,
                 colour=style.colour)


def signature_after(fio: Field, text: str, style: Style,
                    page: fitz.Rect) -> Field:
    """Имзонинг жойи — ФИО тугаган ердан битта пробел кейин.

    Оператор шуни сўради: «ФИО ни ёзиб тугаган жойидан битта пробел
    ташлаб имзони қўяди». ФИО ҳар ишчида турли узунликда, шунинг учун
    силжиш ҳар сафар ўлчанади — бир марта эмас.

    Ўлчов ҳақиқий варақ ўлчами билан: `Field` даги ҳамма сон варақнинг
    улуши, шунинг учун пунктда ўлчанган эни кенгликка бўлинади.
    """
    face, _faux = font_file(fio.font, fio.bold)
    written = fitz.Font(fontfile=str(face)).text_length(
        f"{text}{ONE_SPACE}", fontsize=fio.size * page.height)
    return replace(fio, key=SIGNATURE, size=style.size,
                   x=fio.x + written / page.width, colour=style.colour)


def inked(png: bytes, colour: tuple[float, float, float]) -> bytes:
    """Имзо расмини танланган сиёҳ рангига бўяш.

    Иккита иш бир йўла бажарилади. Биринчиси — оператор танлаган ранг
    ҳақиқатан ишласин: имзо РАСМ бўлгани учун, бўялмаса, созламадаги
    ранг ҳеч нарсага таъсир қилмасди — яъни ёлғон созлама бўларди.
    Иккинчиси — сканер қилинган имзонинг ОҚ фони шаффоф бўлади: акс
    ҳолда оқ тўртбурчак ҳужжатдаги чизиқни ёпиб қўяди.

    Қораликнинг ўзи шаффофликка айлантирилади, шунинг учун ручканинг
    ингичка жойлари ҳам йўқолмайди.
    """
    from io import BytesIO

    from PIL import Image

    with Image.open(BytesIO(png)) as source:
        grey = source.convert("LA" if source.mode in ("LA", "L") else "RGBA")
        if grey.mode != "RGBA":
            grey = grey.convert("RGBA")
        # Байт сатри билан ишланади: `getdata()` Pillow 14 да олиб
        # ташланади, `tobytes()` эса ҳар нусхада бор ва тезроқ.
        raw = grey.tobytes()
        red, green, blue = (round(c * 255) for c in colour)
        made = bytearray(len(raw))
        for i in range(0, len(raw), 4):
            alpha = raw[i + 3]
            dark = (raw[i] + raw[i + 1] + raw[i + 2]) // 3
            made[i:i + 4] = bytes((red, green, blue,
                                   0 if alpha == 0 else 255 - dark))
        out = Image.frombytes("RGBA", grey.size, bytes(made))
        buffer = BytesIO()
        out.save(buffer, format="PNG")
        return buffer.getvalue()


def after_name(pdf: Path | str, fio: Spot, text: str,
               chosen: dict[str, Style] | None = None) -> Spot:
    """ФИО ёзиб тугагандан кейинги жой — имзо ўша ерга тушади.

    Оператор айтганича: «ФИО ни ёзиб тугаган жойидан битта пробел
    ташлаб имзони қўяди». Силжиш ҳақиқий варақ ўлчами ва ҳақиқий шрифт
    билан ўлчанади, чунки ФИО ҳар ишчида турли узунликда.
    """
    style = chosen or styles()
    with fitz.open(str(pdf)) as doc:
        page = doc[max(0, min(fio.page, doc.page_count) - 1)].rect
    placed = signature_after(_field(FIO, fio, style[FIO]), text,
                             style[SIGNATURE], page)
    return Spot(fio.page, placed.x, placed.baseline)


def apply(pdf: Path | str, data: UniversalData, spots: dict[str, Spot],
          out: Path, *, chosen: dict[str, Style] | None = None) -> ReadyResult:
    """Ҳужжатга печать, ФИО ва имзони қўйиб, янги ПДФ қилиб сақлаш."""
    source = Path(pdf)
    if not source.exists():
        raise ValidationError(f"Ҳужжат топилмади: {source.name}")
    placed = {w: s for w, s in spots.items() if w in WHAT and s is not None}
    if not placed:
        raise ValidationError(
            "Ҳеч нарса жойлаштирилмаган — печать, ФИО ёки имзони қўйинг.")

    style = chosen or styles()
    for which in PICTURES:
        if which not in placed:
            continue
        kept = picture_of(which)
        if kept is None:
            raise ValidationError(
                f"{WHAT_LABELS[which]} юкланмаган — аввал расмини юкланг.")
        png = kept.read_bytes()
        if which == SIGNATURE:
            png = inked(png, style[SIGNATURE].colour)
        setattr(data, f"{which}_png", png)

    fields = [_field(what, spot, style[what]) for what, spot in placed.items()]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(render(data, source, fields))
    log.info("ТАЙЁР: %s → %s (%s)", source.name, out.name,
             ", ".join(sorted(placed)))
    return ReadyResult(pdf=out, placed=tuple(sorted(placed)))
