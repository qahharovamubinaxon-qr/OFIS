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


# -------------------------------------------------- номли печать ва имзо
#: Идорада бир неча фирма бор, ва ҳар бирининг ўз печати. Шунинг учун
#: печать ҳам, имзо ҳам НОМ билан сақланади, ва қайси ишлатилиши ҳар
#: ҳужжатда танланади. Фирма қўшилганда код ўзгармайди.
FOLDER_OF = {STAMP: "stamps", SIGNATURE: "signatures"}

#: Расм қандай кўринишда келиши мумкин.
PICTURE_KINDS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


def _safe(name: str) -> str:
    """Ном — папка номи ҳам бўлади, шунинг учун хавфсиз ҳолга келтирилади."""
    clean = "".join(c for c in (name or "").strip()
                    if c.isalnum() or c in " -_()№.").strip()
    if not clean:
        raise ValidationError("Ном ёзилмади.")
    return clean[:60]


def _shelf(which: str) -> Path:
    if which not in PICTURES:
        raise ValidationError(f"«{which}» — расм эмас.")
    folder = home() / FOLDER_OF[which]
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def picture_names(which: str) -> list[str]:
    """Сақланган печатлар (ёки имзолар) рўйхати — алифбо бўйича."""
    return sorted(p.stem for p in _shelf(which).iterdir()
                  if p.suffix.lower() in PICTURE_KINDS)


def picture_of(which: str, name: str = "") -> Path | None:
    """Номи айтилган печать/имзо. Ном айтилмаса — биттагина бўлса ўша.

    Биттагина бўлса номини сўраб ўтирмайди: кўп идорада битта печать
    бор, ва ҳар ҳужжатда уни танлаб ўтириш — ортиқча иш.

    Бу — САВОЛ, шунинг учун расм бўлмаган нарса сўралса ҳам хато
    чиқармайди, «йўқ» деб жавоб беради: ФИО нинг расми бўлмагани
    кутилган ҳол, носозлик эмас.
    """
    if which not in PICTURES:
        return None
    shelf = _shelf(which)
    if name:
        for kind in PICTURE_KINDS:
            found = shelf / f"{_safe(name)}{kind}"
            if found.exists():
                return found
        return None
    have = [p for p in sorted(shelf.iterdir())
            if p.suffix.lower() in PICTURE_KINDS]
    return have[0] if len(have) == 1 else None


def set_picture(which: str, source: Path | str, name: str) -> Path:
    """Фирманинг печати ёки имзоси — номи билан сақланади."""
    src = Path(source)
    if not src.exists():
        raise ValidationError(f"Файл топилмади: {src.name}")
    if src.suffix.lower() not in PICTURE_KINDS:
        raise ValidationError(f"«{src.suffix}» — расм эмас.")
    dest = _shelf(which) / f"{_safe(name)}{src.suffix.lower()}"
    shutil.copyfile(src, dest)
    log.info("ТАЙЁР: %s «%s» юкланди", which, dest.stem)
    return dest


def save_drawn(which: str, png: bytes, name: str) -> Path:
    """Дастурнинг ўзида чизилган имзо — файлсиз, тўғридан-тўғри сақланади.

    Оператор ҳар имзони олдин расмга айлантириб, кейин юклашни
    сўрамади: сичқонча билан чизади ва ўша ернинг ўзида сақланади.
    """
    if not png:
        raise ValidationError("Имзо чизилмади.")
    dest = _shelf(which) / f"{_safe(name)}.png"
    dest.write_bytes(png)
    log.info("ТАЙЁР: %s «%s» чизиб сақланди", which, dest.stem)
    return dest


def clear_picture(which: str, name: str) -> None:
    found = picture_of(which, name)
    if found is not None:
        found.unlink()
        log.info("ТАЙЁР: %s «%s» ўчирилди", which, name)


# ------------------------------------------------------------- бланкалар
BLANKS = "blanks"
FRONT, BACK = "front", "back"

#: Бланканинг олди ва орқаси расм ҳам, ПДФ ҳам бўлиши мумкин.
BLANK_KINDS = PICTURE_KINDS + (".pdf",)


def _blanks() -> Path:
    folder = home() / BLANKS
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def blank_names() -> list[str]:
    """Сақланган бланкалар — идорада 2-3 хили бўлади."""
    return sorted(p.name for p in _blanks().iterdir() if p.is_dir())


def blank_sides(name: str) -> dict[str, Path]:
    """Шу бланканинг олди ва орқаси — борича."""
    home_of = _blanks() / _safe(name)
    out: dict[str, Path] = {}
    if not home_of.is_dir():
        return out
    for side in (FRONT, BACK):
        for kind in BLANK_KINDS:
            found = home_of / f"{side}{kind}"
            if found.exists():
                out[side] = found
                break
    return out


def set_blank_side(name: str, side: str, source: Path | str) -> Path:
    if side not in (FRONT, BACK):
        raise ValidationError("Бланканинг олди ёки орқаси бўлиши керак.")
    src = Path(source)
    if not src.exists():
        raise ValidationError(f"Файл топилмади: {src.name}")
    if src.suffix.lower() not in BLANK_KINDS:
        raise ValidationError(f"«{src.suffix}» — бланка эмас.")
    home_of = _blanks() / _safe(name)
    home_of.mkdir(parents=True, exist_ok=True)
    for kind in BLANK_KINDS:                     # эскиси қолиб кетмасин
        old = home_of / f"{side}{kind}"
        if old.exists():
            old.unlink()
    dest = home_of / f"{side}{src.suffix.lower()}"
    shutil.copyfile(src, dest)
    log.info("ТАЙЁР: «%s» бланкасининг %s и юкланди", _safe(name), side)
    return dest


def remove_blank(name: str) -> None:
    home_of = _blanks() / _safe(name)
    if home_of.is_dir():
        shutil.rmtree(home_of, ignore_errors=True)
        log.info("ТАЙЁР: «%s» бланкаси ўчирилди", _safe(name))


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


#: Ҳужжат бланканинг ичида қаерда туриши: чапи, юқориси ва бўйи —
#: ҳаммаси бланка ўлчамининг улуши. Бошланғичи — бутун варақ.
WHOLE_PAGE = (0.0, 0.0, 1.0)
PLACE_FILE = "place.json"


def doc_place(blank: str) -> tuple[float, float, float]:
    """Шу бланкада ҳужжат охирги марта қаерга қўйилган эди."""
    store = home() / PLACE_FILE
    if not store.exists():
        return WHOLE_PAGE
    try:
        raw = json.loads(store.read_text("utf-8"))
        kept = raw.get(_safe(blank)) if isinstance(raw, dict) else None
        if isinstance(kept, list) and len(kept) == 3:
            return (float(kept[0]), float(kept[1]), float(kept[2]))
    except (OSError, ValueError, TypeError):
        log.warning("ТАЙЁР: ҳужжатнинг жойи ўқилмади")
    return WHOLE_PAGE


def save_doc_place(blank: str, where: tuple[float, float, float]) -> None:
    store = home() / PLACE_FILE
    raw: dict = {}
    if store.exists():
        try:
            loaded = json.loads(store.read_text("utf-8"))
            raw = loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            raw = {}
    raw[_safe(blank)] = [round(v, 5) for v in where]
    store.write_text(json.dumps(raw, ensure_ascii=False, indent=2),
                     encoding="utf-8")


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


# --------------------------------------------- ҳужжатни бланкага қўйиш
#: Шу даражадан ёруғ пиксел — қоғознинг фони, ҳужжатнинг ўзи эмас.
#: Сканерда фон соф оқ бўлмайди, шунинг учун 255 эмас.
WHITE = 236

#: Варақнинг шунча қисмини расм эгалласа — бу сканер қилинган варақ.
SCANNED = 0.6

#: Шаффофлаштиришда варақ қайси аниқликда расмга айлантирилади.
SEE_DPI = 200


def _scanned_part(page: fitz.Page) -> float:
    """Варақнинг қанча қисмини расм эгаллаган."""
    area = page.rect.get_area() or 1.0
    widest = 0.0
    for info in page.get_images(full=True):
        for rect in page.get_image_rects(info[0]):
            widest = max(widest, rect.get_area() / area)
    return widest


def see_through(png: bytes) -> bytes:
    """Оқ фонни шаффоф қилиш — бланка остидан кўриниб турсин.

    Сканер қилинган ҳужжат — бу оқ қоғознинг расми. Уни бланка устига
    шундайлигича қўйилса, оқ тўртбурчак бланканинг бутун безагини ёпиб
    қўяди. Шунинг учун ёруғ пикселлар шаффоф қилинади, ёзув эса жойида
    қолади.
    """
    from io import BytesIO

    from PIL import Image

    with Image.open(BytesIO(png)) as source:
        sheet = source.convert("RGBA")
        raw = sheet.tobytes()
        made = bytearray(raw)
        for i in range(0, len(raw), 4):
            if raw[i] >= WHITE and raw[i + 1] >= WHITE and raw[i + 2] >= WHITE:
                made[i + 3] = 0
        out = Image.frombytes("RGBA", sheet.size, bytes(made))
        buffer = BytesIO()
        out.save(buffer, format="PNG")
        return buffer.getvalue()


def _lay_blank(page: fitz.Page, sheet: Path) -> None:
    """Бланкани варақнинг фонига ёйиш."""
    if sheet.suffix.lower() == ".pdf":
        with fitz.open(str(sheet)) as paper:
            if paper.page_count:
                page.show_pdf_page(page.rect, paper, 0, overlay=False)
        return
    page.insert_image(page.rect, filename=str(sheet), overlay=False,
                      keep_proportion=False)


def _window(page: fitz.Page, source: fitz.Page,
            where: tuple[float, float, float] | None) -> fitz.Rect:
    """Ҳужжат бланканинг қаерига тушади.

    Бланкада юқорида идоранинг номи, пастда реквизитлари бўлади, ва
    ҳужжат уларнинг орасига сиғиши керак. Шунинг учун ўрни ҳам, ўлчами
    ҳам танланади; айтилмаса — бутун варақ, яъни аввалгидек.
    """
    if where is None:
        return page.rect
    left, top, tall = where
    height = max(1.0, tall * page.rect.height)
    shape = source.rect
    wide = height * (shape.width / shape.height) if shape.height else height
    x = left * page.rect.width
    y = top * page.rect.height
    return fitz.Rect(x, y, x + wide, y + height)


def _compose(doc: fitz.Document, name: str, out: Path,
             where: tuple[float, float, float] | None = None) -> Path:
    """Ҳужжатни бланканинг устига кўчириш: 1-варақ олдига, 2-варақ орқасига."""
    sides = blank_sides(name)
    if not sides:
        raise ValidationError(f"«{name}» бланкаси топилмади.")
    front = sides.get(FRONT) or sides.get(BACK)
    back = sides.get(BACK) or front

    made = fitz.open()
    try:
        for index in range(doc.page_count):
            source = doc[index]
            page = made.new_page(width=source.rect.width,
                                 height=source.rect.height)
            _lay_blank(page, front if index % 2 == 0 else back)
            window = _window(page, source, where)
            if _scanned_part(source) >= SCANNED:
                # Сканер варақ: оқ фони бланкани ёпмасин деб, бутун варақ
                # расмга айлантирилиб шаффофлаштирилади. Шу йўлда биз
                # қўйган печать ва имзо ҳам ўз жойида қолади.
                pixels = source.get_pixmap(dpi=SEE_DPI).tobytes("png")
                page.insert_image(window, stream=see_through(pixels),
                                  overlay=True)
            else:
                # Матнли ҳужжат: фони умуман йўқ, шунинг учун шундайлигича
                # устига қўйилади ва ёзув ўткир қолади.
                page.show_pdf_page(window, doc, index, overlay=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        made.save(str(out), garbage=4, deflate=True)
    finally:
        made.close()
    log.info("ТАЙЁР: «%s» бланкасига қўйилди (%d варақ)", name, doc.page_count)
    return out


def on_blank(pdf: Path | str, name: str, out: Path,
             where: tuple[float, float, float] | None = None) -> Path:
    """Тайёр ҳужжатни бланканинг устига қўйиб, янги ПДФ қилиш."""
    with fitz.open(str(pdf)) as doc:
        return _compose(doc, name, out, where)


def stamped_pages(stamped: bytes, zoom: float = 1.4) -> list[bytes]:
    """Печать-ФИО-имзо қўйилган ҳужжатнинг варақлари — расм ҳолида.

    Жойлаш ойнаси ҳужжатни бланка устида СУРИШ учун уни расм сифатида
    кўрсатади, шунинг учун ҳужжат ҳали сақланмасданоқ керак бўлади.
    """
    out: list[bytes] = []
    with fitz.open("pdf", stamped) as doc:
        for page in doc:
            out.append(page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
                       .tobytes("png"))
    return out


def blank_pages(name: str, count: int, zoom: float = 1.4) -> list[bytes]:
    """Бланканинг варақлари — ҳужжатда нечта варақ бўлса шунча.

    Биринчиси олди, иккинчиси орқаси, учинчиси яна олди.
    """
    sides = blank_sides(name)
    if not sides:
        raise ValidationError(f"«{name}» бланкаси топилмади.")
    front = sides.get(FRONT) or sides.get(BACK)
    back = sides.get(BACK) or front
    out: list[bytes] = []
    for index in range(max(1, count)):
        sheet = front if index % 2 == 0 else back
        if sheet.suffix.lower() == ".pdf":
            with fitz.open(str(sheet)) as paper:
                out.append(paper[0].get_pixmap(matrix=fitz.Matrix(zoom, zoom))
                           .tobytes("png"))
        else:
            out.append(sheet.read_bytes())
    return out


def stamp_only(pdf: Path | str, data: UniversalData,
               spots: dict[str, Spot], *,
               chosen: dict[str, Style] | None = None,
               names: dict[str, str] | None = None) -> bytes:
    """Печать, ФИО ва имзо қўйилган ҳужжат — ҳали сақланмаган."""
    return _stamped(Path(pdf), data, spots, chosen, names)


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


def _placed(spots: dict[str, Spot]) -> dict[str, Spot]:
    kept = {w: s for w, s in spots.items() if w in WHAT and s is not None}
    if not kept:
        raise ValidationError(
            "Ҳеч нарса жойлаштирилмаган — печать, ФИО ёки имзони қўйинг.")
    return kept


def _stamped(source: Path, data: UniversalData, spots: dict[str, Spot],
             chosen: dict[str, Style] | None,
             names: dict[str, str] | None) -> bytes:
    """Печать, ФИО ва имзо қўйилган ҳужжат — байтлар ҳолида.

    Файлга ёзилмайди: жойлаш ойнаси уни бланка устида суриш учун
    сақланмасдан туриб кўрсатиши керак.
    """
    if not source.exists():
        raise ValidationError(f"Ҳужжат топилмади: {source.name}")
    placed = _placed(spots)
    style = chosen or styles()
    for which in PICTURES:
        if which not in placed:
            continue
        kept = picture_of(which, (names or {}).get(which, ""))
        if kept is None:
            raise ValidationError(
                f"{WHAT_LABELS[which]} танланмаган — аввал расмини юкланг "
                "ва қайси фирманики эканини танланг.")
        png = kept.read_bytes()
        if which == SIGNATURE:
            png = inked(png, style[SIGNATURE].colour)
        setattr(data, f"{which}_png", png)
    fields = [_field(what, spot, style[what]) for what, spot in placed.items()]
    return render(data, source, fields)


def apply(pdf: Path | str, data: UniversalData, spots: dict[str, Spot],
          out: Path, *, chosen: dict[str, Style] | None = None,
          names: dict[str, str] | None = None,
          blank: str = "",
          where: tuple[float, float, float] | None = None) -> ReadyResult:
    """Ҳужжатга печать, ФИО ва имзони қўйиб, янги ПДФ қилиб сақлаш.

    ``names`` — қайси фирманинг печати ва имзоси ишлатилиши. ``blank``
    айтилса, тайёр ҳужжат ўша бланканинг устига кўчирилади: биринчи
    варақ олдига, иккинчиси орқасига.
    """
    source = Path(pdf)
    stamped = _stamped(source, data, spots, chosen, names)
    placed = _placed(spots)
    out.parent.mkdir(parents=True, exist_ok=True)
    if blank:
        with fitz.open("pdf", stamped) as ready:
            _compose(ready, blank, out, where)
    else:
        out.write_bytes(stamped)
    log.info("ТАЙЁР: %s → %s (%s)", source.name, out.name,
             ", ".join(sorted(placed)))
    return ReadyResult(pdf=out, placed=tuple(sorted(placed)))
