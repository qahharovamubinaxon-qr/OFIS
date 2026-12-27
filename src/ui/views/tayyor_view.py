"""ТАЙЁР — тайёр ҳужжатга печать, ФИО ва имзо қўйиб, WhatsApp'га тайёрлаш.

Иш тартиби оператор айтганича:

1. ПДФ юкланади;
2. ФИО ёзилади;
3. «Жойлаш» — ҳужжат экранга чиқади, ҳар нарса сичқонча билан ўз жойига
   қўйилади, ранги-ўлчами ўша ерда танланади;
4. «Тайёрлаш» — натижа янги ПДФ бўлиб сақланади, қаерга — оператор айтади.

Иккинчи ҳужжатдан бошлаб 3-қадам одатда керак эмас: жойлар эсда қолган
ва ўзи топилади (:mod:`src.services.tayyor_anchors`). Топилмагани
айтилади — ўшанигина кўрсатилади. Ҳеч нарса ўйлаб топилмайди: нотўғри
жойга босилган печать ҳужжатни бузади.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.common.errors import OfisError
from src.common.threading import run_async
from src.pdf.universal_fields import SIGNATURE, STAMP, UniversalData
from src.pdf.universal_renderer import page_pngs
from src.services import tayyor_service as tayyor
from src.services.tayyor_anchors import Spot
from src.ui.widgets.flow import flowing
from src.ui.widgets.layout_editor import Item
from src.ui.widgets.multipage_layout_editor import MultiPageLayoutEditor
from src.ui.widgets.panel import panelled
from src.ui.widgets.run_progress import RunProgress

#: Жойлашда ҳар нарса ўрнига нима кўринади.
SAMPLE = {tayyor.FIO: "ФАМИЛИЯ ИСМ ОТАСИ", STAMP: "ПЕЧАТЬ",
          SIGNATURE: "ИМЗО"}

#: Ҳеч қаерга қўйилмаган нарса шу жойдан бошлаб суриладi.
START = {STAMP: (0.55, 0.78), tayyor.FIO: (0.18, 0.86),
         SIGNATURE: (0.55, 0.86)}


class TayyorView(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._pdf: Path | None = None
        self._spots: dict[str, Spot] = {}

        root = QVBoxLayout(self)

        # -------------------------------------------------- ҳужжат
        docs = QHBoxLayout()
        self._open = QPushButton("📄 ПДФ ҳужжатни юклаш")
        self._open.clicked.connect(self._pick)
        self._name = QLabel("Ҳужжат танланмаган")
        self._name.setStyleSheet("color:#8a94a3;")
        docs.addWidget(self._open)
        docs.addWidget(self._name, 1)
        root.addWidget(panelled("ҲУЖЖАТ", docs))

        # -------------------------------------------------- ишчи
        who = QFormLayout()
        self._surname = QLineEdit()
        self._first = QLineEdit()
        self._patronymic = QLineEdit()
        for label, box in (("Фамилия:", self._surname), ("Исм:", self._first),
                           ("Отасининг исми:", self._patronymic)):
            who.addRow(label, box)
        root.addWidget(panelled("ФИО", who))

        # -------------------------------------------------- муҳр ва имзо
        # Идорада бир неча фирма бор, ҳар бирининг ўз печати — шунинг
        # учун рўйхатдан танланади, ва янгиси ном билан юкланади.
        kept = QFormLayout()
        self._picked: dict[str, QComboBox] = {}
        for which, title in ((STAMP, "Печать:"), (SIGNATURE, "Имзо:")):
            box = QComboBox()
            box.setMinimumWidth(160)
            self._picked[which] = box
            cells: list = [box]
            if which == SIGNATURE:
                # Имзони ҳар сафар расмга айлантириб юришнинг кераги йўқ:
                # шу ернинг ўзида сичқонча билан чизилади.
                draw = QPushButton("✍ Чизиш")
                draw.setToolTip("Сичқонча билан имзо қўйинг — шу ернинг "
                                "ўзида сақланади")
                draw.clicked.connect(self._draw)
                cells.append(draw)
            upload = QPushButton("Юклаш…")
            upload.clicked.connect(lambda _c=False, w=which: self._upload(w))
            cells.append(upload)
            drop = QPushButton("Ўчириш")
            drop.clicked.connect(lambda _c=False, w=which: self._drop(w))
            cells.append(drop)
            holder = QWidget()
            holder.setLayout(flowing(*cells))
            kept.addRow(title, holder)
        self._after = QCheckBox("Имзо ФИО дан кейин турсин (битта пробел ташлаб)")
        self._after.setChecked(True)
        kept.addRow("", self._after)
        root.addWidget(panelled("ПЕЧАТЬ ВА ИМЗО", kept))

        # -------------------------------------------------- бланка
        paper = QFormLayout()
        self._on_blank = QCheckBox("Ҳужжат бланканинг устига қўйилсин")
        paper.addRow("", self._on_blank)
        self._blank = QComboBox()
        self._blank.setMinimumWidth(160)
        pick_cells: list = [self._blank]
        for side, title in ((tayyor.FRONT, "Олдини юклаш…"),
                            (tayyor.BACK, "Орқасини юклаш…")):
            button = QPushButton(title)
            button.clicked.connect(
                lambda _c=False, sd=side: self._upload_blank(sd))
            pick_cells.append(button)
        drop = QPushButton("Ўчириш")
        drop.clicked.connect(self._drop_blank)
        pick_cells.append(drop)
        holder = QWidget()
        holder.setLayout(flowing(*pick_cells))
        paper.addRow("Бланка:", holder)
        self._blank_state = QLabel("")
        self._blank_state.setStyleSheet("color:#8a94a3;")
        paper.addRow("", self._blank_state)
        self._blank.currentTextChanged.connect(lambda _t: self._say_blank())
        root.addWidget(panelled("БЛАНКА", paper))

        # -------------------------------------------------- қилиш
        run_row = QHBoxLayout()
        self._arrange = QPushButton("📐 Жойлаш")
        self._arrange.clicked.connect(self._place)
        self._make = QPushButton("✅ Тайёрлаш")
        self._make.clicked.connect(self._finish)
        run_row.addWidget(self._arrange)
        run_row.addWidget(self._make)
        root.addLayout(run_row)

        self._progress = RunProgress()
        root.addWidget(self._progress)
        self._found = QLabel("")
        self._found.setWordWrap(True)
        root.addWidget(self._found)
        root.addStretch(1)

        self._show_pictures()

    # ------------------------------------------------------------ ёрдамчи
    def _show_pictures(self) -> None:
        for which, box in self._picked.items():
            keep = box.currentText()
            box.blockSignals(True)
            box.clear()
            box.addItems(tayyor.picture_names(which))
            if keep:
                box.setCurrentText(keep)
            box.blockSignals(False)
        keep = self._blank.currentText()
        self._blank.blockSignals(True)
        self._blank.clear()
        self._blank.addItems(tayyor.blank_names())
        if keep:
            self._blank.setCurrentText(keep)
        self._blank.blockSignals(False)
        self._say_blank()

    def _say_blank(self) -> None:
        name = self._blank.currentText()
        if not name:
            self._blank_state.setText(
                "Бланка юкланмаган — олди ва орқасини юкланг.")
            return
        sides = tayyor.blank_sides(name)
        said = [("олди" if s == tayyor.FRONT else "орқаси")
                for s in (tayyor.FRONT, tayyor.BACK) if s in sides]
        self._blank_state.setText(
            f"«{name}»: " + (", ".join(said) + " бор" if said
                             else "ҳали ҳеч нарса юкланмаган"))

    def _ask_name(self, title: str, current: str = "") -> str:
        name, ok = QInputDialog.getText(self, title, "Номи (фирма):",
                                        text=current)
        return name.strip() if ok else ""

    def _upload(self, which: str) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self, f"{tayyor.WHAT_LABELS[which]} расми", "",
            "Расм (*.png *.jpg *.jpeg *.webp)")
        if not chosen:
            return
        name = self._ask_name(f"{tayyor.WHAT_LABELS[which]} — номи")
        if not name:
            return
        try:
            tayyor.set_picture(which, Path(chosen), name)
        except OfisError as exc:
            QMessageBox.warning(self, "Xato", exc.message)
            return
        self._show_pictures()
        self._picked[which].setCurrentText(name)

    def _draw(self) -> None:
        """Имзони дастурнинг ўзида чизиш."""
        from src.ui.widgets.signature_pad import SignaturePad

        pad = SignaturePad(self)
        pad.set_ink(tuple(round(c * 255) for c in tayyor.PEN))
        if pad.exec() != QDialog.DialogCode.Accepted:
            return
        png = pad.signature_png()
        if not png:
            QMessageBox.warning(self, "Diqqat", "Имзо чизилмади.")
            return
        name = self._ask_name("Имзо — кимники (фирма)",
                              self._picked[SIGNATURE].currentText())
        if not name:
            return
        try:
            tayyor.save_drawn(SIGNATURE, png, name)
        except OfisError as exc:
            QMessageBox.warning(self, "Xato", exc.message)
            return
        self._show_pictures()
        self._picked[SIGNATURE].setCurrentText(name)

    def _drop(self, which: str) -> None:
        name = self._picked[which].currentText()
        if not name:
            return
        if QMessageBox.question(
                self, "Ўчирилсинми?",
                f"«{name}» ўчирилсинми?") != QMessageBox.StandardButton.Yes:
            return
        tayyor.clear_picture(which, name)
        self._show_pictures()

    def _upload_blank(self, side: str) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self, "Бланка", "", "Бланка (*.pdf *.png *.jpg *.jpeg *.webp)")
        if not chosen:
            return
        name = self._ask_name("Бланканинг номи", self._blank.currentText())
        if not name:
            return
        try:
            tayyor.set_blank_side(name, side, Path(chosen))
        except OfisError as exc:
            QMessageBox.warning(self, "Xato", exc.message)
            return
        self._show_pictures()
        self._blank.setCurrentText(name)

    def _drop_blank(self) -> None:
        name = self._blank.currentText()
        if not name:
            return
        if QMessageBox.question(
                self, "Ўчирилсинми?",
                f"«{name}» бланкаси ўчирилсинми?"
        ) != QMessageBox.StandardButton.Yes:
            return
        tayyor.remove_blank(name)
        self._show_pictures()

    def _names(self) -> dict[str, str]:
        return {w: box.currentText() for w, box in self._picked.items()}

    def _data(self) -> UniversalData:
        return UniversalData(surname=self._surname.text().strip(),
                             name=self._first.text().strip(),
                             patronymic=self._patronymic.text().strip())

    def _wanted(self) -> list[str]:
        """Шу ҳужжатга нима қўйилади."""
        out = [tayyor.FIO] if self._data().fio() else []
        names = self._names()
        out += [w for w in (STAMP, SIGNATURE)
                if tayyor.picture_of(w, names.get(w, ""))]
        return [w for w in tayyor.WHAT if w in out]

    # ------------------------------------------------------------ ҳужжат
    def _pick(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self, "Ҳужжат", "", "ПДФ (*.pdf)")
        if not chosen:
            return
        self._pdf = Path(chosen)
        self._name.setText(self._pdf.name)
        self._spots = {}
        try:
            guessed = tayyor.suggest(self._pdf)
        except Exception as exc:                          # noqa: BLE001
            QMessageBox.warning(self, "Xato", str(exc))
            return
        self._spots = {w: s for w, s in guessed.items() if s is not None}
        self._say_what_was_found(guessed)

    def _say_what_was_found(self, guessed: dict[str, Spot | None]) -> None:
        if not guessed:
            self._found.setText(
                "Биринчи ҳужжат: «📐 Жойлаш» орқали ҳар нарсани бир марта "
                "кўрсатинг — кейингиларида ўзи топади.")
            return
        found = [tayyor.WHAT_LABELS[w] for w, s in guessed.items()
                 if s is not None]
        missing = [tayyor.WHAT_LABELS[w] for w, s in guessed.items()
                   if s is None]
        said = []
        if found:
            said.append("Ўзи топди: " + ", ".join(found))
        if missing:
            said.append("Топилмади, кўрсатинг: " + ", ".join(missing))
        self._found.setText(" · ".join(said))

    # ------------------------------------------------------------ жойлаш
    def _place(self) -> None:
        if self._pdf is None:
            QMessageBox.warning(self, "Diqqat", "Аввал ПДФ ҳужжатни юкланг.")
            return
        wanted = self._wanted()
        if not wanted:
            QMessageBox.warning(
                self, "Diqqat",
                "Қўядиган нарса йўқ: ФИО ёзинг ёки печать/имзо юкланг.")
            return

        style = tayyor.styles()
        pages = page_pngs(self._pdf)
        items: dict[int, list[Item]] = {}
        made: dict[str, Item] = {}
        for what in wanted:
            spot = self._spots.get(what)
            x, y = (spot.x, spot.y) if spot else START[what]
            page = spot.page if spot else 1
            picture = (tayyor.picture_of(what, self._names().get(what, ""))
                       if what in tayyor.PICTURES else None)
            item = Item(key=what, label=tayyor.WHAT_LABELS[what],
                        sample=SAMPLE[what], x=x, baseline=y,
                        size=style[what].size, colour=style[what].colour,
                        font_family=style[what].font, bold=style[what].bold,
                        image=picture.read_bytes() if picture else None)
            items.setdefault(page, []).append(item)
            made[what] = item

        dialog = MultiPageLayoutEditor(pages, items, "ТАЙЁР — жойлаш", self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._harvest(dialog.result().items, made, items)

    def _harvest(self, placed: dict[str, list[float]], made: dict[str, Item],
                 by_page: dict[int, list[Item]]) -> None:
        """Қаерга қўйилгани — ҳам шу ҳужжат учун, ҳам кейингилари учун."""
        page_of = {item.key: page for page, group in by_page.items()
                   for item in group}
        chosen = dict(tayyor.styles())
        for what, values in placed.items():
            if what not in made or len(values) < 3:
                continue
            x, baseline, size = values[0], values[1], values[2]
            spot = Spot(page_of.get(what, 1), x, baseline)
            self._spots[what] = spot
            item = made[what]
            chosen[what] = tayyor.Style(size=size, colour=item.colour,
                                        font=item.font_family, bold=item.bold)
            if self._pdf is not None:
                try:
                    tayyor.remember(what, self._pdf, spot)
                except OfisError:
                    pass          # бу ҳужжатга қўйилади, эслаб қолинмайди
        tayyor.save_styles(chosen)
        self._found.setText("Жойлар ёзиб олинди — кейинги ҳужжатда ўзи топади.")

    # ------------------------------------------------------------ тайёрлаш
    def _finish(self) -> None:
        if self._pdf is None:
            QMessageBox.warning(self, "Diqqat", "Аввал ПДФ ҳужжатни юкланг.")
            return
        spots = {w: s for w, s in self._spots.items() if w in self._wanted()}
        # «Имзо ФИО дан кейин турсин» — имзонинг ўз жойи ўрнига ФИО
        # тугаган ердан ҳисобланади, ҳар ишчида қайтадан.
        if (self._after.isChecked() and tayyor.FIO in spots
                and SIGNATURE in self._wanted()):
            spots[SIGNATURE] = tayyor.after_name(
                self._pdf, spots[tayyor.FIO], self._data().fio())
        if not spots:
            QMessageBox.warning(
                self, "Diqqat",
                "Ҳеч нарса жойлаштирилмаган — «📐 Жойлаш» орқали қўйинг.")
            return

        data = self._data()
        blank = (self._blank.currentText()
                 if self._on_blank.isChecked() else "")

        # Бланкага қўйиладиган бўлса — аввал КЎРСАТИЛАДИ. Бланкада юқорида
        # идоранинг номи, пастда реквизитлари бўлади, ва ҳужжат уларнинг
        # орасига сиғиши керак: шунинг учун ҳар сафар суриб-кичрайтириб
        # кўриб олинади, ва сўнггиси эсда қолади.
        where = None
        if blank:
            where = self._place_on_blank(data, spots, blank)
            if where is None:
                return

        stem = (data.surname or self._pdf.stem).strip() or "TAYYOR"
        chosen, _ = QFileDialog.getSaveFileName(
            self, "Қаерга сақлансин?", f"{stem}_ТАЙЁР.pdf", "ПДФ (*.pdf)")
        if not chosen:
            return

        self._progress.start("Ҳужжат тайёрланмоқда…")
        source, out = self._pdf, Path(chosen)
        run_async(tayyor.apply, source, data, spots, out,
                  names=self._names(), blank=blank, where=where,
                  on_success=self._done, on_error=self._failed)

    def _place_on_blank(self, data, spots: dict,
                        blank: str) -> tuple[float, float, float] | None:
        """Ҳужжатни бланканинг ичига суриб-кичрайтириб жойлаш.

        Бекор қилинса ``None`` қайтади — ҳеч нарса сақланмайди.
        """
        try:
            stamped = tayyor.stamp_only(self._pdf, data, spots,
                                        names=self._names())
            sheets = tayyor.stamped_pages(stamped)
            papers = tayyor.blank_pages(blank, len(sheets))
        except OfisError as exc:
            QMessageBox.warning(self, "Xato", exc.message)
            return None

        left, top, tall = tayyor.doc_place(blank)
        items = {
            index + 1: [Item(key=f"doc{index + 1}", label="📄 Ҳужжат",
                             sample="ҲУЖЖАТ", x=left, baseline=top,
                             size=tall, image=sheet)]
            for index, sheet in enumerate(sheets)
        }
        dialog = MultiPageLayoutEditor(
            papers, items, "ТАЙЁР — ҳужжатни бланкага жойлаш", self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None

        values = dialog.result().items.get("doc1")
        if not values or len(values) < 3:
            return None
        where = (values[0], values[1], values[2])
        tayyor.save_doc_place(blank, where)
        return where

    def _done(self, result: tayyor.ReadyResult) -> None:
        self._progress.finish()
        QMessageBox.information(
            self, "Тайёр",
            f"Сақланди:\n{result.pdf}\n\nҚўйилди: "
            + ", ".join(tayyor.WHAT_LABELS[w] for w in result.placed))

    def _failed(self, error: Exception) -> None:
        self._progress.fail(str(error))
        message = error.message if isinstance(error, OfisError) else str(error)
        QMessageBox.warning(self, "Xato", message)
