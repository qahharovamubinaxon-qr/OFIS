"""Applies a Qt stylesheet (light/dark) to the running app at runtime.

Themes are plain ``.qss`` files in ``resources/qss`` so designers can tweak them
without touching Python. Switching is instant — no restart.

**The colour on screen is the colour of the paper.** This program prints
migration documents, and each of them comes on its own stock: the патент card
is pink, the разрешение sage, the ОСАГО policy blue, the ДМС red. So the
section you are working in colours the three places that say *where you are* —
the rail beside it in the sidebar, the hairline under the screen's title, and
the RUN button — and nothing else on screen is coloured at all. The operator
learns the program the way they know their own stack of blanks.

The stylesheets carry ``@ACCENT@`` where that colour goes; this module fills it
in and re-applies the sheet whenever the section changes. Re-applying costs
milliseconds and cannot half-happen, which a per-widget property dance can.
"""

from __future__ import annotations

from typing import NamedTuple

from PySide6.QtWidgets import QApplication

from src.common.logging import get_logger
from src.config import constants, paths

log = get_logger(__name__)


class Stock(NamedTuple):
    """A paper: its colour, the colour it lightens to, and what reads on it."""

    base: str
    soft: str
    ink: str


#: Which paper each section prints on. Sections that print no card of their
#: own — the dashboard, the archive, settings, the МВД paperwork — take
#: ``house``, the ink those forms are set in.
PAPER: dict[str, str] = {
    "nav.patent": "pink",          # пушти патент картаси
    "nav.beydjik": "pink",         # ўша бланка
    "nav.chek": "pink",            # патентнинг чеки — ўша дастада юради
    "nav.razreshenie": "sage",     # яшил разрешение
    "nav.ppu": "sage",             # регистрация оиласи
    # …ва оиланинг қолгани. Булар ҳам ўша яшил уведомлениени босади,
    # лекин рўйхатда йўқлиги учун «уй сиёҳи»да — кўк бўлиб чиқарди, ва
    # экрандаги ранг қўлдаги қоғозга тўғри келмасди.
    "nav.registration": "sage",    # уведомление о прибытии
    "nav.hostel": "sage",          # хостел — ўша уведомление
    "nav.mvdreg": "sage",          # МВД рўйхатга қўйиш бланкаси
    "nav.rusreg": "sage",          # РФ фуқароси ишчининг регистрацияси
    "nav.qrreg": "sage",           # QR кодли регистрация
    "nav.snils": "house",          # оддий оқ варақ
    "nav.mig": "sage",             # ИШЧИ КАРТАСИ — регистрация оиласи
    "nav.strahovka": "blue",       # ОСАГО полиси
    "nav.dms": "red",              # ДМС
    "nav.svera": "violet",         # свера
    "nav.sertifikat": "rose",      # рус тили сертификати — малина гильош
    "nav.dover": "brass",          # нотариус — муҳр
    "nav.perevod": "brass",
    "nav.uzbspravka": "sage",      # ўзбек давлат портали — яшил муҳр
    "nav.kukpatent": "sage",       # картанинг ўзи яшил-кўк
    "nav.universal": "brass",      # ҳар хил бланка — нейтрал
    "nav.passportpdf": "blue",     # паспортдан A4 PDF
    "nav.tayyor": "violet",        # тайёр ҳужжатга муҳр ва имзо
}

#: The machine's own voice. Everything the PROGRAM says about itself — the
#: progress ring, the section headings on the home screen, the search mark,
#: the chevron on a card under the cursor — is written in this one colour, and
#: nothing the DOCUMENT says ever is. So the operator can tell at a glance
#: what is the paper and what is the machine, which is the whole point of
#: giving each section its own colour in the first place.
MACHINE: dict[str, str] = {"dark": "#FF7A18", "light": "#B4530A"}

#: The text colours each theme sets its own ink in, for the parts of the window
#: that are painted rather than styled — currently the brand mark. (ink, muted)
INKS: dict[str, tuple[str, str]] = {
    "dark": ("#E8E6E3", "#8E8B96"),
    "light": ("#1B1A18", "#6E6A62"),
}

#: The section's colour on the night ground. Vivid mid-tones — a saturated
#: version of the paper the section prints on — so the RUN button, the nav
#: rail and the focus ring read as a confident, modern accent rather than a
#: washed-out pastel. The ink is near-black, which sits cleanly on every one
#: of these tones (the RUN button is coloured with dark text, like a printed
#: chip). Softer, brighter twin for hover.
#: Неоморфизмда бутун дастур битта оҳангда туради, шунинг учун ранг
#: ТЎРТТАГИНА: кўк, тўқ сариқ, қизил, яшил — оператор шуни танлади.
#: Эски саккизта ном ўз жойида қолди (бўлимлар ўшанга боғланган), фақат
#: қиймати шу тўрттадан берилади.
DARK: dict[str, Stock] = {
    "blue": Stock("#4D87F0", "#6098FF", "#0B1020"),
    "house": Stock("#4D87F0", "#6098FF", "#0B1020"),
    "violet": Stock("#4D87F0", "#6098FF", "#0B1020"),
    "brass": Stock("#FF8C3A", "#FF9F57", "#2A1405"),
    "sage": Stock("#2FBE7E", "#45CE90", "#06200F"),
    "red": Stock("#F0564E", "#FF6B63", "#2A0A08"),
    "pink": Stock("#F0564E", "#FF6B63", "#2A0A08"),
    "rose": Stock("#F0564E", "#FF6B63", "#2A0A08"),
}

#: On paper, the same document's *ink* rather than its stock — a pastel on
#: cream would be a smudge, and the eye is looking for the printed line.
LIGHT: dict[str, Stock] = {
    "blue": Stock("#2F6BD8", "#3F7BE8", "#FFFFFF"),
    "house": Stock("#2F6BD8", "#3F7BE8", "#FFFFFF"),
    "violet": Stock("#2F6BD8", "#3F7BE8", "#FFFFFF"),
    "brass": Stock("#D4660C", "#E8771C", "#FFFFFF"),
    "sage": Stock("#1C9A63", "#25AC72", "#FFFFFF"),
    "red": Stock("#D23A32", "#E24A42", "#FFFFFF"),
    "pink": Stock("#D23A32", "#E24A42", "#FFFFFF"),
    "rose": Stock("#D23A32", "#E24A42", "#FFFFFF"),
}


#: Неоморфизм кўк, тўқ сариқ ва оқда ишланди: кўк — асосий ҳаракат
#: (тугма, фокус, жараён), тўқ сариқ — огоҳлантириш. Лекин ҳар
#: бўлимнинг ЎЗ ранги ўчирилмади: оператор бўлимни рангидан ҳам
#: танийди, ва уни олиб ташлаш — ишлаб турган нарсани бузиш.
#: Ҳаммасини кўк қилиш керак бўлса, қуйидаги иккита қатор етарли:
#: `return NEUMORPHIC_INK["light" if theme == "light" else "dark"]`.
NEUMORPHIC_INK = {"light": Stock("#2F6BD8", "#3F7BE8", "#FFFFFF"),
                  "dark": Stock("#4D87F0", "#6098FF", "#0B1020")}


def stock_for(nav_key: str, theme: str = "dark") -> Stock:
    """The colour this section is written in, for this theme."""
    table = LIGHT if theme == "light" else DARK
    return table[PAPER.get(nav_key, "house")]


def apply_theme(app: QApplication, theme: str, nav_key: str = "") -> None:
    """Paint the app in ``theme``, in the colour of ``nav_key``'s document."""
    name = theme if theme in constants.SUPPORTED_THEMES else constants.DEFAULT_THEME
    qss_path = paths.resources_dir() / "qss" / f"{name}.qss"
    if not qss_path.exists():
        log.warning("Theme file missing: %s", qss_path)
        return
    stock = stock_for(nav_key, name)
    sheet = (qss_path.read_text(encoding="utf-8")
             .replace("@ACCENT_SOFT@", stock.soft)
             .replace("@ACCENT_INK@", stock.ink)
             .replace("@ACCENT@", stock.base))
    app.setStyleSheet(sheet)
    log.info("Applied theme: %s (%s → %s)", name,
             PAPER.get(nav_key, "house"), stock.base)
