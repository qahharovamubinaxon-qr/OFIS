"""One section, as a card on the home screen.

The office does not look for a section by reading forty names down a list —
they look for the colour of the paper it prints and the shape of its icon, the
way they reach into their own stack of blanks. So the card carries the
section's own colour (:mod:`src.ui.theme`), its icon, and the one number that
says whether it has been used today.

Painted rather than styled: the cut corner has no stylesheet equivalent (see
:mod:`src.ui.widgets.chamfer`), and a real :class:`QAbstractButton` underneath
keeps the keyboard working — Tab reaches it, Space and Enter open it, which a
clickable ``QFrame`` would quietly take away.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen,
)
from PySide6.QtWidgets import QAbstractButton, QWidget

from src.ui.sections import Section
#: Юмшоқ бурчак — неоморфизмнинг ўз шакли. Кесилган бурчак
#: (`chamfer`) HUD кўринишиники эди.
RADIUS = 14.0


@dataclass(frozen=True)
class CardInk:
    """The inks a card is drawn with — everything except its own colour."""

    panel: str
    panel_hover: str
    #: Соя чети — пастки-ўнг томон. Неоморфизмда чуқурлик шундан келади.
    line: str
    ink: str
    muted: str
    machine: str
    #: Ёруғ чет — юқори-чап томон.
    light: str = "#333945"


#: The night ground's inks. The home screen hands the daylight ones in.
NIGHT = CardInk(panel="#262B33", panel_hover="#2E343D", line="#1B1F26",
                ink="#E6EAF2", muted="#97A1B5", machine="#FF8C3A",
                light="#333945")
DAY = CardInk(panel="#FFFFFF", panel_hover="#F7F9FC", line="#D7DEE9",
              ink="#1F3354", muted="#6B7A96", machine="#D4660C",
              light="#FFFFFF")


class SectionCard(QAbstractButton):
    """A section the operator can open, in the colour of what it prints."""

    chosen = Signal(str)

    def __init__(self, section: Section, colour: str, ink: CardInk = NIGHT,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sectionCard")
        self.section = section
        self._colour = QColor(colour)
        self._ink = ink
        self._count: int | None = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(190, 96)
        self.setToolTip(f"{section.title} — {section.subtitle}")
        self.setAccessibleName(section.title)
        self.clicked.connect(lambda: self.chosen.emit(self.section.key))

    def sizeHint(self) -> QSize:                               # noqa: N802
        return QSize(236, 96)

    # -------------------------------------------------------------- state
    def set_count(self, count: int | None) -> None:
        """How many documents this section made today. ``None`` prints nothing
        — a section whose work is not counted must not show a false zero."""
        self._count = count
        self.update()

    def set_ink(self, ink: CardInk) -> None:
        self._ink = ink
        self.update()

    def set_colour(self, colour: str) -> None:
        self._colour = QColor(colour)
        self.update()

    # ----------------------------------------------------------- painting
    def paintEvent(self, event) -> None:                       # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        lit = self.underMouse() or self.hasFocus()
        down = self.isDown()
        box = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        path = QPainterPath()
        path.addRoundedRect(box, RADIUS, RADIUS)

        painter.fillPath(path, QColor(self._ink.panel_hover if lit
                                      else self._ink.panel))
        # Неоморфизм: ёруғи юқори-чапда, сояси пастки-ўнгда. Босилганда
        # тескариси — карточка ичига ботгандек кўринади.
        top_left = QColor(self._ink.line if down else self._ink.light)
        bottom_right = QColor(self._ink.light if down else self._ink.line)
        painter.strokePath(path, QPen(top_left, 2.0))
        painter.save()
        corner = QPainterPath()
        corner.moveTo(box.right(), box.top())
        corner.lineTo(box.right(), box.bottom())
        corner.lineTo(box.left(), box.bottom())
        corner.closeSubpath()
        painter.setClipPath(corner)
        painter.strokePath(path, QPen(bottom_right, 2.0))
        painter.restore()
        if lit:                      # танланганини билдирувчи юпқа ҳошия
            painter.strokePath(path, QPen(QColor(self._colour), 1.0))

        pad = 16.0
        self._paint_head(painter, pad, lit)
        self._paint_rule(painter, pad, lit)
        self._paint_foot(painter, pad, lit)

    def _paint_head(self, painter: QPainter, pad: float, lit: bool) -> None:
        icon = QFont(self.font())
        icon.setPointSizeF(13.0)
        painter.setFont(icon)
        painter.setPen(self._colour)
        icon_w = QFontMetricsF(icon).horizontalAdvance(self.section.icon)
        painter.drawText(QRectF(pad, 14.0, icon_w + 4.0, 22.0),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         self.section.icon)

        name = QFont(self.font())
        name.setPointSizeF(10.0)
        name.setWeight(QFont.Weight.DemiBold)
        painter.setFont(name)
        painter.setPen(QColor("#FFFFFF") if lit else QColor(self._ink.ink))
        left = pad + icon_w + 10.0
        room = self.width() - left - pad
        text = QFontMetricsF(name).elidedText(
            self.section.title, Qt.TextElideMode.ElideRight, room)
        painter.drawText(QRectF(left, 14.0, room, 22.0),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         text)

    def _paint_rule(self, painter: QPainter, pad: float, lit: bool) -> None:
        """The dashed bar in the section's colour — the card's paper stripe."""
        end = self.width() - pad
        groove = QRectF(pad, 45.0, end - pad, 5.0)
        well = QPainterPath()
        well.addRoundedRect(groove, 2.5, 2.5)
        # ботиқ новча: ичи қоронғи, ёқаси ёруғ
        painter.fillPath(well, QColor(self._ink.line))
        painter.strokePath(well, QPen(QColor(self._ink.light), 1.0))
        colour = QColor(self._colour)
        if not lit:
            colour.setAlpha(190)
        filled = QRectF(groove)
        filled.setWidth(groove.width() * (1.0 if lit else 0.45))
        bar = QPainterPath()
        bar.addRoundedRect(filled, 2.5, 2.5)
        painter.fillPath(bar, colour)

    def _paint_foot(self, painter: QPainter, pad: float, lit: bool) -> None:
        """The line under the stripe: today's count where the program really
        knows it, and otherwise what the section does.

        The archive records which company a document was made for, not which
        section made it, so most sections have no honest count — and «БУГУН ·
        0» under every one of them would be a number the office could not
        trust. The subtitle is true, and it is what a new operator needs.
        """
        small = QFont(self.font())
        small.setPointSizeF(7.5)
        if self._count is None:
            text = self.section.subtitle
            painter.setPen(QColor(self._ink.muted))
        else:
            text = f"БУГУН · {self._count}"
            small.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.1)
            painter.setPen(QColor(self._colour) if lit
                           else QColor(self._ink.muted))
        painter.setFont(small)
        room = self.width() - 2 * pad - (14.0 if lit else 0.0)
        painter.drawText(QRectF(pad, self.height() - 34.0, room, 24.0),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         QFontMetricsF(small).elidedText(
                             text, Qt.TextElideMode.ElideRight, room))

        if lit:
            chevron = QPen(QColor(self._ink.machine), 2.0)
            chevron.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(chevron)
            right = self.width() - pad - 10.0
            middle = self.height() - 22.0
            painter.drawLine(QRectF(right, middle - 4, 0, 0).topLeft(),
                             QRectF(right + 4, middle, 0, 0).topLeft())
            painter.drawLine(QRectF(right + 4, middle, 0, 0).topLeft(),
                             QRectF(right, middle + 4, 0, 0).topLeft())
