"""Process Employee screen — the main workflow.

Top: company + form date + должность (apply to both modes).
Two paths: AI (upload passport+patent → RUN) and Manual (open the 16-field
table). Generation runs on a worker thread; the view only shows the result.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.common.errors import OfisError
from src.common.logging import get_logger
from src.common.threading import run_async
from src.controllers.process_controller import ProcessController
from src.services.generation_service import GenerationResult
from src.services.manual_entry import DEFAULT_PROFESSION
from src.ui.i18n import Translator
from src.ui.views.manual_dialog import ManualFillDialog
from src.ui.widgets.drop_zone import DropZone
from src.ui.widgets.flow import flowing
from src.ui.widgets.run_progress import RunProgress
from src.ui.widgets.section import field, header

log = get_logger(__name__)


class ProcessView(QWidget):
    def __init__(self, controller: ProcessController, translator: Translator) -> None:
        super().__init__()
        self._c = controller
        self._tr = translator

        root = QVBoxLayout(self)
        root.setContentsMargins(30, 26, 30, 24)
        root.setSpacing(20)

        badge = "🟢 AI тайёр" if self._ai_ready() else "⚪ AI калити йўқ"
        root.addWidget(header(
            self._tr.tr("nav.process", "Обработка сотрудника"),
            "Паспорт ва патентни юкланг — AI ўқийди, RUN билан ҳужжат "
            "тайёр бўлади.", badge))

        # -- company + date + должность --------------------------------
        # Ҳар устунча алоҳида идишда: ўраладиган қатор фақат виджет
        # қабул қилади, тартибни эмас. Тор ойнада улар пастга тушади.
        self._company = QComboBox()
        self._reload_companies()
        self._company.setMinimumWidth(220)
        self._date = QDateEdit()
        self._date.setDisplayFormat("dd.MM.yyyy")
        self._date.setDate(QDate.currentDate())
        self._date.setCalendarPopup(True)
        self._profession = QLineEdit(DEFAULT_PROFESSION)
        self._profession.setMinimumWidth(200)
        cells = []
        for label, box in (("Фирма", self._company), ("Дата", self._date),
                           ("Должность", self._profession)):
            holder = QWidget()
            holder.setLayout(field(label, box, stretch=1))
            cells.append(holder)
        root.addLayout(flowing(*cells))

        # -- AI upload: big drag & drop tiles ---------------------------
        kept: list = []
        self._dz_passport = DropZone("🛂", "Паспорт")
        self._dz_patent = DropZone("📄", "Патент (олд)")
        self._dz_patent_back = DropZone("🔄", "Патент (орқа)")
        # dropped and read at once, coalesced so passport+patent read together
        for dz in (self._dz_passport, self._dz_patent, self._dz_patent_back):
            dz.changed.connect(self._on_dropped)
            dz.setMinimumWidth(250)
            kept.append(dz)
        # Ўраладиган қатор: тор ойнада майдонлар пастга тушади. Илгари
        # булар ўралмайдиган қаторда турарди ва ўнгдагиси кесиларди.
        root.addLayout(flowing(*kept))

        # -- what was read, for the operator to check -------------------
        from src.ui.widgets.passport_review import PassportReview
        self._review = PassportReview()
        root.addWidget(self._review)
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(400)
        self._settle.timeout.connect(self._read_now)

        # -- actions ----------------------------------------------------
        self._run = QPushButton("▶  RUN (AI)")
        self._run.setObjectName("runButton")
        self._run.clicked.connect(self._run_ai)
        self._manual = QPushButton("✎  Qo'lda to'ldirish")
        self._manual.clicked.connect(self._run_manual)
        self._batch = QPushButton("📦  ZIP (ko'p ishchi)")
        self._batch.clicked.connect(self._run_batch)
        actions = flowing(self._run, self._manual, self._batch)
        root.addLayout(actions)

        self._progress = RunProgress()
        root.addWidget(self._progress)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        root.addWidget(line)

        self._status = QLabel(self._ai_hint())
        self._status.setWordWrap(True)
        self._status.setStyleSheet("color:#8a94a3;")
        root.addWidget(self._status)
        root.addStretch(1)

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Called when the screen is shown — pick up new companies + reg number."""
        current = self._company.currentText()
        self._reload_companies()
        idx = self._company.findText(current)
        if idx >= 0:
            self._company.setCurrentIndex(idx)
        self._status.setText(self._ai_hint())

    def _reload_companies(self) -> None:
        self._company.clear()
        self._companies = self._c.companies()
        for comp in self._companies:
            self._company.addItem(comp.name)

    def _selected_company(self):
        idx = self._company.currentIndex()
        return self._companies[idx] if 0 <= idx < len(self._companies) else None

    def _form_date(self) -> date:
        q = self._date.date()
        return date(q.year(), q.month(), q.day())

    def _ai_ready(self) -> bool:
        try:
            return self._c.ai_available()
        except Exception:  # noqa: BLE001 - the badge must never break the screen
            return False

    def _ai_hint(self) -> str:
        if self._c.ai_available():
            return f"AI tayyor. Keyingi PDF raqami: {self._c.next_reg_number()}."
        return ("AI kaliti yo'q — Sozlamalarga Gemini kalitini kiriting yoki "
                f"«Qo'lda to'ldirish» dan foydalaning. Keyingi raqam: {self._c.next_reg_number()}.")

    # ------------------------------------------------------------------
    # ------------------------------------------------------------ reading
    def _on_dropped(self) -> None:
        """A file landed — read after a short settle so passport and patent
        dropped one after the other are read together, once."""
        if self._dz_passport.path is None or not self._c.ai_available():
            return
        self._settle.start()

    def _read_now(self) -> None:
        if self._dz_passport.path is None or not self._c.ai_available():
            return
        passport = self._c.read_image(self._dz_passport.path)
        patent = (self._c.read_image(self._dz_patent.path)
                  if self._dz_patent.path else None)
        patent_back = (self._c.read_image(self._dz_patent_back.path)
                       if self._dz_patent_back.path else None)
        self._review.start_reading()
        self._status.setText("⏳ Ҳужжатлар ўқиляпти…")
        self._progress.start("Ҳужжатлар ўқиляпти…")
        run_async(self._c.read_documents, passport, patent, patent_back,
                  on_success=self._filled, on_error=self._read_failed)

    def _filled(self, pair) -> None:
        self._progress.finish()
        passport, patent = pair
        self._review.fill(passport, patent)
        self._status.setText(self._read_report(patent))

    def _read_report(self, patent) -> str:
        """Нима ўқилганини АЙТИШ — патент ҳақида ҳам.

        Паспортнинг ўқилгани майдонларда кўриниб турибди, патентники эса
        йўқ: экранда унинг серияси ҳам, санаси ҳам чиқмайди. Шунинг учун
        патент ўқилмай қолса оператор буни билмай RUN босарди ва бланканинг
        учинчи бўлими («Сведения о патенте») бўм-бўш чиқарди. Энди ҳар
        ўқишдан кейин патентнинг аҳволи шу ерда ёзилади.
        """
        ok = "✅ Ўқилди — текширинг, хатоси бўлса тўғриланг, кейин RUN."
        if self._dz_patent.path is None:
            return ok
        if patent is None:
            return ("⚠️ Паспорт ўқилди, ПАТЕНТ ўқилмади — бланканинг патент "
                    "бўлими бўш чиқади. Патент расмини қайта ташланг.")
        said = (f"{patent.series} №{patent.number}"
                if patent.series else patent.number)
        if patent.issue_date is None:
            return (f"⚠️ Патент ўқилди ({said}), лекин ОЛИНГАН САНАСИ йўқ — "
                    "у патентнинг ОРҚА томонида ёзилган. Орқа расмини ҳам "
                    "ташланг, акс ҳолда «дата выдачи» ва «срок действия» "
                    "бўш қолади.")
        return (f"✅ Ўқилди — патент {said}, "
                f"{patent.issue_date.strftime('%d.%m.%Y')}. "
                "Текширинг, кейин RUN.")

    def _read_failed(self, error: Exception) -> None:
        self._progress.finish()
        self._review.reveal()          # so it can be typed by hand
        msg = error.message if isinstance(error, OfisError) else str(error)
        self._status.setText(f"❌ Ўқилмади: {msg}. Қўлда ёзинг.")

    # ------------------------------------------------------------ printing
    def _run_ai(self) -> None:
        company = self._selected_company()
        if company is None:
            self._warn("Avval firma tanlang.")
            return
        from src.ui.widgets.passport_review import ready_or_start
        if not ready_or_start(
                self._review, has_images=self._dz_passport.path is not None,
                ai_available=self._c.ai_available(), start_read=self._read_now,
                warn=self._warn, no_images_msg="Pasport rasmini yuklang."):
            return
        if not self._review.has_surname():
            self._warn("Фамилия бўш — ўқилганини текширинг.")
            return

        profession = self._profession.text().strip() or None
        form_date = self._form_date()
        # Ҳалқа ҲАҚИҚИЙ қадамларни санайди: хизмат ҳар қадамни тугатганда
        # хабар беради (generation_service.STEPS), шунинг учун ўртадаги фоиз
        # тахмин эмас. Хабар фон оқимидан келади — StepReporter уни ойнанинг
        # оқимига ўтказади, ва у ўзида сақланади, акс ҳолда йиғиштирилиб
        # кетиб, қадамлар келмай қоларди.
        from src.common.threading import StepReporter
        from src.services.generation_service import STEPS

        self._steps = StepReporter()
        self._steps.step.connect(self._progress.step_done)
        self._busy("PDF яратиляпти…")
        self._progress.start_steps(list(STEPS), "PDF яратиляпти…")
        # Патент ҲАМ юборилади. Бланканинг 3-бўлими — «Сведения о патенте» —
        # фақат шундан тўлади: серия, номер, дата выдачи, кем выдан, срок
        # действия. Аввал бу ерда `None` турган эди (ўқиш-кўрсатиш-чоп этиш
        # оқимига ўтилганда тушиб қолган), шунинг учун паспорт тўлиқ тушиб,
        # патент бўлими бўм-бўш чиқарди.
        run_async(
            self._c.generate, company,
            self._review.edited(), self._review.edited_patent(),
            form_date=form_date, profession=profession, on_step=self._steps,
            on_success=self._done, on_error=self._failed,
        )

    def _run_manual(self) -> None:
        company = self._selected_company()
        if company is None:
            self._warn("Avval firma tanlang.")
            return
        dialog = ManualFillDialog(
            self._tr.language,
            prefill={"profession": self._profession.text().strip()}, parent=self)
        if dialog.exec() != ManualFillDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        profession = values.get("profession") or None
        form_date = self._form_date()
        self._busy("PDF yaratyapti…")
        run_async(
            self._c.generate_from_manual, company, values,
            form_date=form_date, profession=profession,
            on_success=self._done, on_error=self._failed,
        )

    def _run_batch(self) -> None:
        company = self._selected_company()
        if company is None:
            self._warn("Avval firma tanlang.")
            return
        if not self._c.ai_available():
            self._warn("ZIP paket rejimi AI bilan ishlaydi. Sozlamalarga Gemini kalitini kiriting.")
            return
        path, _ = QFileDialog.getOpenFileName(self, "Ishchilar ZIP fayli", "", "ZIP (*.zip)")
        if not path:
            return
        profession = self._profession.text().strip() or None
        form_date = self._form_date()
        self._busy("ZIP ochilyapti, har bir ishchi uchun PDF yaratyapti… (biroz kutiladi)")
        run_async(
            self._c.process_zip, Path(path), company,
            form_date=form_date, profession=profession,
            on_success=self._batch_done, on_error=self._failed,
        )

    def _batch_done(self, summary) -> None:
        self._enable()
        self._progress.finish()
        self._status.setText(
            f"✅ Paket tayyor: {summary.ok_count}/{summary.total}"
            f"  →  {summary.output_dir}")
        failed = [i for i in summary.items if not i.ok]
        detail = ""
        if failed:
            detail = "\n\nBajarilmadi:\n" + "\n".join(
                f"• {i.folder}: {i.error}" for i in failed[:12])
        box = QMessageBox(self)
        box.setWindowTitle("Paket tayyor")
        box.setText(
            f"{summary.ok_count}/{summary.total} ta PDF yaratildi.\n"
            f"{summary.output_dir}{detail}")
        open_btn = box.addButton("Papkani ochish", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("OK", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is open_btn:
            self._open_folder(summary.output_dir)

    # ------------------------------------------------------------------
    def _enable(self) -> None:
        self._run.setEnabled(True)
        self._manual.setEnabled(True)
        self._batch.setEnabled(True)

    def _busy(self, msg: str) -> None:
        self._run.setEnabled(False)
        self._manual.setEnabled(False)
        self._batch.setEnabled(False)
        self._status.setText("⏳ " + msg)
        self._progress.start(msg)

    def _done(self, result: GenerationResult) -> None:
        self._enable()
        self._progress.finish()
        for dz in (self._dz_passport, self._dz_patent, self._dz_patent_back):
            dz.clear()  # ready for the next worker
        self._review.reset()
        self._status.setText(
            f"✅ Tayyor: {result.pdf_path.name}  (№ {result.reg_number})")
        from src.ui.widgets.save_to import ask_save_dir

        ask_save_dir(self, [result.pdf_path])
        box = QMessageBox(self)
        box.setWindowTitle("Tayyor")
        box.setText(f"PDF yaratildi:\n{result.pdf_path}")
        open_btn = box.addButton("Papkani ochish", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("OK", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is open_btn:
            self._open_folder(result.pdf_path.parent)

    def _failed(self, error: Exception) -> None:
        self._enable()
        self._progress.fail()
        msg = error.message if isinstance(error, OfisError) else str(error)
        self._status.setText("❌ " + msg)
        self._warn(msg)

    def _warn(self, msg: str) -> None:
        QMessageBox.warning(self, "Diqqat", msg)

    @staticmethod
    def _open_folder(folder: Path) -> None:
        import subprocess
        import sys

        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", str(folder)])  # noqa: S603,S607
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(folder)])  # noqa: S603,S607
            else:
                subprocess.Popen(["xdg-open", str(folder)])  # noqa: S603,S607
        except OSError:
            pass
