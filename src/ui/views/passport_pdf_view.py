"""ПАСПОРТ PDF — паспорт (ва миграцион карта) расмидан текис А4 ПДФ.

Оператор телефонда қийшиқ олинган суратни ёки сканердан чиққан ПДФ ни
ташлайди, дастур ҳужжатнинг чегарасини топиб текислайди ва А4 га жойлайди:
карта бўлса паспорт чапда, карта ўнгда; картасиз паспорт ўртада.

Иккита нарса алоҳида ўйланган:

* **Автомат топилмаса** — дастур тўхтамайди, «бурчакларни ўзингиз
  белгиланг» ойнасини очади, ва ўша нуқталар бўйича текислайди.
* **Кўп одам** — ҳар бири рўйхатда алоҳида қатор ва алоҳида ПДФ. Бири
  йиқилса қолгани тўхтамайди.

Ҳужжатдаги матн, расм, муҳр ва имзога тегилмайди. Паспорт билан
картадаги фамилия, туғилган сана ва паспорт рақами солиштирилади, лекин
фарқ топилса фақат айтилади — тузатиш операторнинг иши.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from src.common.errors import OfisError
from src.common.threading import run_async
from src.services.passport_pdf_jobs import (
    KINDS,
    STYLES,
    Made,
    Person,
    make_all,
    output_dir,
)
from src.ui.widgets.drop_zone import DropZone
from src.ui.widgets.flow import flowing
from src.ui.widgets.panel import panelled
from src.ui.widgets.run_progress import RunProgress


class PassportPdfView(QWidget):
    def __init__(self, ocr=None) -> None:
        super().__init__()
        self._ocr = ocr
        self._people: list[Person] = []
        self._made: list[Made] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(12)

        title = QLabel("ПАСПОРТ PDF")
        title.setObjectName("viewTitle")
        root.addWidget(title)

        # ------------------------------------------------- ҳужжатлар
        self._passport = DropZone("🛂", "Паспорт", extensions=set(KINDS))
        self._card = DropZone("🪪", "Миграцион карта (ихтиёрий)",
                              extensions=set(KINDS))
        for zone in (self._passport, self._card):
            zone.setMinimumWidth(240)
        zones = QHBoxLayout()
        zones.addWidget(self._passport, 1)
        zones.addWidget(self._card, 1)
        root.addLayout(zones)

        self._name = QLineEdit()
        self._name.setPlaceholderText("ФАМИЛИЯ_ИСМ")
        self._name.setMinimumWidth(170)
        add = QPushButton("➕ Рўйхатга қўшиш")
        add.setToolTip("Бир нечта одамни кетма-кет тайёрлаш учун")
        add.clicked.connect(self._add)
        # Ўраладиган қатор: ойна торайса, тугма пастга тушади —
        # ёнбошга суриш керак бўлмайди.
        who = flowing(QLabel("Файл номи:"), self._name, add)
        root.addWidget(panelled("ИШЧИ", who))

        # ------------------------------------------------- услуб
        how = QHBoxLayout()
        self._styles: list[tuple[str, QRadioButton]] = []
        for index, (key, label) in enumerate(STYLES):
            button = QRadioButton(label)
            button.setChecked(index == 0)
            how.addWidget(button)
            self._styles.append((key, button))
        how.addStretch(1)
        root.addWidget(panelled("УСЛУБ", how))

        # ------------------------------------------------- рўйхат
        self._list = QListWidget()
        self._list.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self._list.setMaximumHeight(150)
        rows = QVBoxLayout()
        rows.addWidget(self._list)
        drop = QPushButton("🗑 Танлангани")
        drop.clicked.connect(self._remove)
        clear = QPushButton("✖ Рўйхатни тозалаш")
        clear.clicked.connect(self._clear)
        rows.addLayout(flowing(drop, clear))
        root.addWidget(panelled("РЎЙХАТ (бўш бўлса — юқоридаги битта одам)",
                                rows))

        # ------------------------------------------------- қилиш
        self._run = QPushButton("📄 PDF қилиш")
        self._run.setObjectName("runButton")
        self._run.clicked.connect(self._start)
        self._open = QPushButton("📂 Очиш")
        self._open.clicked.connect(self._open_pdf)
        self._open.setEnabled(False)
        self._reveal = QPushButton("🗂 Папкада кўрсатиш")
        self._reveal.clicked.connect(self._reveal_pdf)
        self._reveal.setEnabled(False)
        root.addLayout(flowing(self._run, self._open, self._reveal))

        self._progress = RunProgress()
        root.addWidget(self._progress)

        self._result = QListWidget()
        self._result.setMaximumHeight(130)
        self._result.currentRowChanged.connect(self._pick_result)
        root.addWidget(panelled("НАТИЖА", self._result_box()))
        root.addStretch(1)

    def _result_box(self) -> QVBoxLayout:
        box = QVBoxLayout()
        box.addWidget(self._result)
        return box

    # ------------------------------------------------------------ рўйхат
    def _style(self) -> str:
        return next((key for key, button in self._styles if button.isChecked()),
                    "color")

    def _typed(self) -> Person | None:
        # `DropZone.path` — хусусият, метод эмас.
        passport = self._passport.path
        if passport is None:
            return None
        card = self._card.path
        return Person(passport=Path(passport),
                      card=Path(card) if card is not None else None,
                      name=self._name.text().strip())

    def _add(self) -> None:
        person = self._typed()
        if person is None:
            QMessageBox.warning(self, "Diqqat", "Аввал паспортни юкланг.")
            return
        self._people.append(person)
        said = person.label()
        if person.card is not None:
            said += "  ·  карта билан"
        self._list.addItem(QListWidgetItem(said))
        self._passport.clear()
        self._card.clear()
        self._name.clear()

    def _remove(self) -> None:
        row = self._list.currentRow()
        if row < 0:
            return
        self._list.takeItem(row)
        del self._people[row]

    def _clear(self) -> None:
        self._list.clear()
        self._people.clear()

    # ------------------------------------------------------------ қилиш
    def _start(self) -> None:
        people = list(self._people)
        if not people:
            alone = self._typed()
            if alone is None:
                QMessageBox.warning(
                    self, "Diqqat",
                    "Паспортни юкланг — ёки рўйхатга одам қўшинг.")
                return
            people = [alone]

        self._run.setEnabled(False)
        self._result.clear()
        self._made = []
        self._progress.start_steps([p.label() for p in people],
                                   "Ҳужжатлар тайёрланмоқда…")
        run_async(make_all, people, self._style(), ocr=self._ocr,
                  on_success=self._done, on_error=self._failed)

    def _done(self, made: list[Made]) -> None:
        self._progress.finish()
        self._run.setEnabled(True)
        self._made = made
        for item in made:
            if item.ok:
                said = f"✅ {item.pdf.name}"
            else:
                said = f"❌ {item.person.label()} — {item.error}"
            if item.warnings:
                said += "   ⚠ " + "; ".join(item.warnings)
            self._result.addItem(QListWidgetItem(said))
        if made and made[0].ok:
            self._result.setCurrentRow(0)

        stuck = [m for m in made if not m.ok and "чегараси" in m.error.lower()]
        if stuck:
            self._offer_corners(stuck[0])
        elif all(m.ok for m in made):
            self._clear()

    def _failed(self, error: Exception) -> None:
        self._progress.fail(str(error))
        self._run.setEnabled(True)
        message = error.message if isinstance(error, OfisError) else str(error)
        QMessageBox.warning(self, "Xato", message)

    # --------------------------------------------- бурчакларни белгилаш
    def _offer_corners(self, failed: Made) -> None:
        """Чегара топилмади — оператор ўзи кўрсатади."""
        answer = QMessageBox.question(
            self, "Чегара топилмади",
            f"{failed.person.label()}: ҳужжатнинг чегараси топилмади.\n\n"
            "Бурчакларни ўзингиз белгилайсизми?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        from PySide6.QtWidgets import QDialog

        from src.services.passport_pdf import find_corners, load_image
        from src.ui.widgets.corner_picker import CornerPicker

        try:
            sheet = load_image(failed.person.passport)
        except Exception as exc:                        # noqa: BLE001
            QMessageBox.warning(self, "Xato", f"Расм очилмади: {exc}")
            return
        picker = CornerPicker(sheet, "Паспортнинг бурчаклари", self)
        picker.suggest(find_corners(sheet))
        if picker.exec() != QDialog.DialogCode.Accepted:
            return

        from dataclasses import replace

        person = replace(failed.person, passport_corners=picker.corners())
        self._progress.start("Қайта тайёрланмоқда…")
        self._run.setEnabled(False)
        run_async(make_all, [person], self._style(), ocr=self._ocr,
                  on_success=self._done, on_error=self._failed)

    # ------------------------------------------------------------ натижа
    def _chosen(self) -> Path | None:
        row = self._result.currentRow()
        if 0 <= row < len(self._made) and self._made[row].ok:
            return self._made[row].pdf
        return None

    def _pick_result(self, _row: int) -> None:
        there = self._chosen() is not None
        self._open.setEnabled(there)
        self._reveal.setEnabled(there)

    def _open_pdf(self) -> None:
        pdf = self._chosen()
        if pdf is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(pdf)))

    def _reveal_pdf(self) -> None:
        pdf = self._chosen()
        if pdf is None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(output_dir())))
            return
        try:
            subprocess.Popen(["explorer", "/select,", str(pdf)])  # noqa: S603,S607
        except OSError:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(pdf.parent)))
