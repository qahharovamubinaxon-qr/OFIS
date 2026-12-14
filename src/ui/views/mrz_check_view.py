"""МРЗ ТЕКШИРУВ — is the strip on this passport, ID card or visa genuine?

Drop a photo and the AI copies the machine-readable zone off it; or paste the
lines by hand. Either way the check itself is pure arithmetic
(:mod:`src.domain.mrz_check`) and runs on the text in the box, so the
operator can fix a misread character and check again without re-reading.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton,
    QVBoxLayout, QWidget,
)

from src.common.threading import run_async
from src.domain.mrz_check import as_text, check
from src.ocr.service import OcrService
from src.ui.widgets.drop_zone import DropZone
from src.ui.widgets.panel import panelled
from src.ui.widgets.run_progress import RunProgress

_OK = "#1f9d55"
_BAD = "#d64545"
_MUTED = "#8a94a3"


class MrzCheckView(QWidget):
    def __init__(self, ocr: OcrService) -> None:
        super().__init__()
        self._ocr = ocr

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(12)

        title = QLabel("МРЗ ТЕКШИРУВ")
        title.setObjectName("viewTitle")
        root.addWidget(title)
        sub = QLabel("Паспорт, ID карта ёки виза пастидаги МРЗ қаторларини "
                     "ICAO 9303 (7-3-1) бўйича текширади.")
        sub.setStyleSheet(f"color:{_MUTED};")
        sub.setWordWrap(True)
        root.addWidget(sub)

        row = QHBoxLayout()
        row.setSpacing(16)
        self._dz = DropZone("🛂", "Паспорт / ID / виза расми")
        self._dz.changed.connect(self._read_photo)
        row.addWidget(self._dz, stretch=2)

        col = QVBoxLayout()
        col.addWidget(QLabel("МРЗ қаторлари (расмдан ўқилади ёки қўлда ёзинг):"))
        self._text = QPlainTextEdit()
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSize(12)
        self._text.setFont(mono)
        self._text.setPlaceholderText(
            "VDPOLGHAFUROV<<ROMID<<<<<<<<<<<<<<<<\n"
            "1041993046UZB0107123M2703202<M<<0317")
        self._text.setMinimumHeight(110)
        col.addWidget(self._text, stretch=1)
        row.addLayout(col, stretch=3)
        root.addWidget(panelled("", row))

        actions = QHBoxLayout()
        self._run = QPushButton("▶  ТЕКШИРИШ")
        self._run.setObjectName("runButton")
        self._run.clicked.connect(self._check)
        clear = QPushButton("✖ Тозалаш")
        clear.clicked.connect(self._clear)
        actions.addWidget(self._run)
        actions.addWidget(clear)
        actions.addStretch(1)
        root.addLayout(actions)

        self._progress = RunProgress()
        root.addWidget(self._progress)

        self._verdict = QLabel("")
        self._verdict.setWordWrap(True)
        self._verdict.setStyleSheet("font-size:16px; font-weight:600;")
        root.addWidget(self._verdict)
        self._report = QPlainTextEdit()
        self._report.setReadOnly(True)
        self._report.setMinimumHeight(260)
        root.addWidget(self._report, stretch=1)

    # ------------------------------------------------------------------
    def _read_photo(self) -> None:
        path: Path | None = self._dz.path
        if path is None:
            return
        if not self._ocr.available():
            QMessageBox.warning(self, "AI йўқ", "AI калити созланмаган — "
                                "МРЗни қўлда ёзиб, ТЕКШИРИШ ни босинг.")
            return
        self._run.setEnabled(False)
        self._progress.start("МРЗ ўқиляпти…")
        run_async(self._ocr.read_mrz, path.read_bytes(),
                  on_success=self._read_done, on_error=self._read_failed)

    def _read_done(self, text: str) -> None:
        self._run.setEnabled(True)
        if not text:
            self._progress.fail()
            self._show(False, "МРЗ расмдан ўқилмади — аниқроқ расм юборинг "
                              "ёки қаторларни қўлда ёзинг.", "")
            return
        self._progress.finish()
        self._text.setPlainText(text)
        self._check()

    def _read_failed(self, error: Exception) -> None:
        self._run.setEnabled(True)
        self._progress.fail()
        QMessageBox.warning(self, "Хато", str(error))

    def _check(self) -> None:
        raw = self._text.toPlainText()
        if not raw.strip():
            QMessageBox.information(self, "Диққат",
                                    "Расм юкланг ёки МРЗ қаторларини ёзинг.")
            return
        report = check(raw)
        text = as_text(report)
        self._show(report.ok, text.split("\n", 1)[0], text)

    def _show(self, ok: bool, verdict: str, body: str) -> None:
        self._verdict.setText(verdict)
        self._verdict.setStyleSheet(
            f"font-size:16px; font-weight:600; color:{_OK if ok else _BAD};")
        self._report.setPlainText(body)

    def _clear(self) -> None:
        self._dz.clear()
        self._text.clear()
        self._report.clear()
        self._verdict.setText("")
