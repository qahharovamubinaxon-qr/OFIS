"""Ёнма-ён терилган нарсалар жой етмаганда пастга тушсин.

Qt'нинг ўз `QHBoxLayout`и ҳеч қачон ўралмайди: ичига бешта майдон
қўйилса, ойна шунча кенг бўлишга МАЖБУР. Оператор ОФИС'ни экраннинг
ярмида очганда айнан шу сабабли майдонлар сиғмай, уларни кўриш учун
сичқонча билан ўнга-чапга суришга тўғри келарди.

Бу тартиб эса браузердаги каби ишлайди: қаторга нечта сиғса шунча
қўяди, қолганини кейинги қаторга туширади. Шу билан бир саҳифа кенг
ойнада ҳам, тор ойнада ҳам бутунича кўринади — фақат бўйи ўзгаради,
ва пастга сичқонча ғилдираги билан юрилади.

Qt'нинг ўз намунасидаги тартиб; бу ерда ОФИС учун керак бўлган
`heightForWidth` ва бўш жойларни ташлаб кетиш қўшилган.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QSizePolicy, QWidget

#: ЭСЛАТМА. Мавжуд `QHBoxLayout`ларни иш пайтида шу тартибга
#: алмаштириб кўрилди — Qt йиқилди (segfault). Тартибни ишлаб турган
#: ойнадан суғуриб олиш хавфли. Шунинг учун бўлим ёзилаётганда
#: `flowing(...)` ишлатилади, кейин эмас.


class FlowLayout(QLayout):
    """Қаторга сиғмаганини пастга туширадиган тартиб."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 8) -> None:
        super().__init__(parent)
        self._items: list = []
        self.setSpacing(spacing)

    # -- QLayout нинг талаблари ---------------------------------------
    def addItem(self, item) -> None:          # noqa: N802 - Qt override
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):             # noqa: N802 - Qt override
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):             # noqa: N802 - Qt override
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):            # noqa: N802 - Qt override
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:      # noqa: N802 - Qt override
        return True

    def heightForWidth(self, width: int) -> int:   # noqa: N802 - Qt override
        return self._lay(QRect(0, 0, width, 0), measure=True)

    def setGeometry(self, rect: QRect) -> None:    # noqa: N802 - Qt override
        super().setGeometry(rect)
        self._lay(rect, measure=False)

    def sizeHint(self) -> QSize:              # noqa: N802 - Qt override
        return self.minimumSize()

    def minimumSize(self) -> QSize:           # noqa: N802 - Qt override
        """Энг кенг БИТТА нарсанинг кенглиги — қолгани пастга тушади."""
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        edges = self.contentsMargins()
        return size + QSize(edges.left() + edges.right(),
                            edges.top() + edges.bottom())

    # -- ишнинг ўзи ----------------------------------------------------
    def _lay(self, rect: QRect, *, measure: bool) -> int:
        edges = self.contentsMargins()
        area = rect.adjusted(edges.left(), edges.top(),
                             -edges.right(), -edges.bottom())
        x, y, tallest = area.x(), area.y(), 0
        gap = self.spacing()
        for item in self._items:
            wide = item.sizeHint().width()
            tall = item.sizeHint().height()
            if x > area.x() and x + wide > area.right() + 1:
                x, y = area.x(), y + tallest + gap
                tallest = 0
            if not measure:
                item.setGeometry(QRect(QPoint(x, y), QSize(wide, tall)))
            x += wide + gap
            tallest = max(tallest, tall)
        return y + tallest - rect.y() + edges.bottom()


def flowing(*widgets: QWidget) -> FlowLayout:
    """Янги ўраладиган қатор — бўлим ёзаётганда шуни ишлатинг."""
    flow = FlowLayout()
    for item in widgets:
        item.setSizePolicy(QSizePolicy.Policy.Preferred,
                           QSizePolicy.Policy.Fixed)
        flow.addWidget(item)
    return flow
