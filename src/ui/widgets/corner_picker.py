"""Ҳужжатнинг 4 бурчагини сичқонча билан белгилаш.

Автомат топиш кўп ҳолда ишлайди, лекин ҳар доим эмас: фон ола-була бўлса,
ҳужжат четига бошқа қоғоз тушиб қолса ёки сурат жуда қийшиқ бўлса,
чегара топилмайди. Ўшанда дастур «тополмадим» деб тўхтайди — ва мана шу
ойна очилади: оператор тўртта нуқтани ҳужжатнинг бурчакларига суриб
қўяди, ва текислаш ўшанга қараб бажарилади.

Нуқталар АСЛ расмнинг координатасида қайтарилади, экрандагисида эмас:
расм ойнага сиғиш учун кичрайтирилган бўлади, ва текислаш тўлиқ
ўлчамдаги расм устида ишлайди.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QVBoxLayout,
    QWidget,
)

#: Тутқичнинг экрандаги катталиги (радиус, пиксел).
GRIP = 9

#: Ойнада расм шунчадан катта бўлмайди.
VIEW_W, VIEW_H = 940, 620


def _as_pixmap(image: np.ndarray) -> QPixmap:
    """BGR расмни экранга чиқариш учун."""
    tall, wide = image.shape[:2]
    rgb = np.ascontiguousarray(image[:, :, ::-1])
    picture = QImage(rgb.data, wide, tall, 3 * wide, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(picture.copy())


class _Sheet(QWidget):
    """Расм ва унинг устидаги тўртта нуқта."""

    def __init__(self, image: np.ndarray, parent=None) -> None:
        super().__init__(parent)
        self._full = _as_pixmap(image)
        self._scale = min(VIEW_W / self._full.width(),
                          VIEW_H / self._full.height(), 1.0)
        self._shown = self._full.scaled(
            int(self._full.width() * self._scale),
            int(self._full.height() * self._scale),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        self.setFixedSize(self._shown.size())
        self.setMouseTracking(True)
        wide, tall = self._shown.width(), self._shown.height()
        inset_x, inset_y = wide * 0.08, tall * 0.08
        #: Бошланғич жой — расмнинг четидан бироз ичкарида, соат йўналишида.
        self._points = [QPointF(inset_x, inset_y),
                        QPointF(wide - inset_x, inset_y),
                        QPointF(wide - inset_x, tall - inset_y),
                        QPointF(inset_x, tall - inset_y)]
        self._held: int | None = None

    def corners(self) -> list[list[float]]:
        """Нуқталар — АСЛ расм координатасида."""
        return [[p.x() / self._scale, p.y() / self._scale]
                for p in self._points]

    def suggest(self, found) -> None:
        """Автомат топилган бурчакларни бошланғич ҳолат қилиб қўйиш."""
        if found is None or len(found) != 4:
            return
        self._points = [QPointF(float(x) * self._scale, float(y) * self._scale)
                        for x, y in found]
        self.update()

    # -- сичқонча ------------------------------------------------------
    def _near(self, where: QPointF) -> int | None:
        for index, point in enumerate(self._points):
            if (point - where).manhattanLength() <= GRIP * 3:
                return index
        return None

    def mousePressEvent(self, event) -> None:      # noqa: N802 - Qt override
        self._held = self._near(event.position())

    def mouseMoveEvent(self, event) -> None:       # noqa: N802 - Qt override
        if self._held is None:
            self.setCursor(
                Qt.CursorShape.PointingHandCursor
                if self._near(event.position()) is not None
                else Qt.CursorShape.ArrowCursor)
            return
        where = event.position()
        self._points[self._held] = QPointF(
            min(max(where.x(), 0.0), float(self._shown.width())),
            min(max(where.y(), 0.0), float(self._shown.height())))
        self.update()

    def mouseReleaseEvent(self, _event) -> None:   # noqa: N802 - Qt override
        self._held = None

    # -- чизиш ---------------------------------------------------------
    def paintEvent(self, _event) -> None:          # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._shown)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        edge = QPen(QColor("#2F6BD8"), 2)
        painter.setPen(edge)
        for index, point in enumerate(self._points):
            painter.drawLine(point, self._points[(index + 1) % 4])

        for index, point in enumerate(self._points):
            painter.setBrush(QColor("#FFFFFF"))
            painter.setPen(QPen(QColor("#2F6BD8"), 2))
            painter.drawEllipse(point, GRIP, GRIP)
            painter.setPen(QPen(QColor("#1F3354")))
            painter.drawText(
                QRect(QPoint(int(point.x()) - GRIP, int(point.y()) - GRIP),
                      QPoint(int(point.x()) + GRIP, int(point.y()) + GRIP)),
                Qt.AlignmentFlag.AlignCenter, str(index + 1))
        painter.end()


class CornerPicker(QDialog):
    """«Бурчакларни ўзингиз белгиланг» ойнаси."""

    def __init__(self, image: np.ndarray, title: str = "Бурчакларни белгиланг",
                 parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        outer = QVBoxLayout(self)

        hint = QLabel(
            "Тўртта нуқтани ҳужжатнинг бурчакларига суринг: 1 — юқори чап, "
            "2 — юқори ўнг, 3 — пастки ўнг, 4 — пастки чап.\n"
            "Ҳужжатнинг чети ичида қолсин: ташқарисидаги стол ҳам кесилиб "
            "қўшилиб кетмасин.")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        self._sheet = _Sheet(image)
        outer.addWidget(self._sheet, alignment=Qt.AlignmentFlag.AlignCenter)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

    def suggest(self, found) -> None:
        self._sheet.suggest(found)

    def corners(self) -> list[list[float]]:
        return self._sheet.corners()
