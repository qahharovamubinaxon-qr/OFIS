"""Every screen scrolls when the window is shorter than the work on it.

A dense section — МИГ, МВД ТРУДАВОЙ, ПЕРЕВОД — is a page of boxes, and a
laptop screen is not always tall enough to hold one. Without somewhere to
scroll, Qt squeezes the rows until the text boxes climb on top of their own
labels, which is exactly what the office photographed: «ФАМИЛИЯ:» with the
surname printed across it, unreadable.

So the shell hangs each screen inside this: the screen keeps the height it
actually needs, and anything past the window's edge is reached by scrolling —
the one behaviour that cannot fail, however small the monitor or however many
boxes a section grows next year.

The scroll host stands between the window's stack and the screen, so the two
things the shell asks of a screen — ``refresh()`` and ``reset()`` — would
land on the wrapper instead. :attr:`view` is how the shell reaches past it;
:meth:`MainWindow.current_view` is the one place that does the unwrapping.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QTextEdit,
    QWidget,
)

#: Тор ойнада майдон шунчагача сиқилиши мумкин (пиксел). Бундан
#: кичрайтирилса, ичидаги ёзув умуман кўринмай қолади.
SHRINK_TO = 56

#: Шунча белгидан узун ёзув ўраладиган бўлади. Қисқаси («Фамилия:»)
#: барибир сиғади, ва уни ўраш фақат зарар.
WRAP_OVER = 18

#: Сиқилиши мумкин бўлган майдонлар. Расм, жадвал ва кўриниш
#: ойначаларига тегилмайди — уларнинг ўлчами ишнинг ўзидан келади.
SHRINKABLE = (QLineEdit, QComboBox, QDateEdit, QSpinBox, QDoubleSpinBox,
              QPlainTextEdit, QTextEdit)


def fit_to_width(view: QWidget) -> None:
    """Экран торайганда ЁНБОШГА эмас, пастга ўссин.

    Оператор ОФИС'ни экраннинг ярмида очганда майдонлар сиғмай қолар,
    ва уларни кўриш учун сичқонча билан ўнга-чапга суришга тўғри
    келарди. Ёнбошга суриш — энг ёмон ҳаракат: қайси майдон қаерда
    эканини эслаб туриш керак, ва ярми доим кўринмайди.

    Иккита нарса қилинади, иккови ҳам ҳар бўлимга бирданига:

    * ҳар формада ёзув майдоннинг ЁНИДА турарди; энди жой етмаса
      ЎЗИДАН ЮҚОРИГА чиқади (`WrapLongRows`), ва шу билан қатор икки
      баравар тор бўла олади;
    * қатъий кенглик берилган майдонларнинг энг КИЧИК чегараси
      бўшатилади, энг каттаси эса ўз жойида қолади — яъни кенг ойнада
      кўриниш ўзгармайди, тор ойнада эса сиқилади.

    Шундан кейин ортиб қолгани пастга тушади, ва оператор фақат
    сичқонча ғилдираги билан юради.
    """
    for form in view.findChildren(QFormLayout):
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    # Ўралмайдиган ёзув — кенгликни ушлаб турадиган энг катта сабаб.
    # Узун сарлавҳа ёки изоҳ бутун матнини битта қаторда талаб қилади,
    # ва ойна ўшанча кенг бўлишга мажбур. Ўралса, пастга тушади.
    for words in view.findChildren(QLabel):
        if len(words.text()) > WRAP_OVER and not words.wordWrap():
            words.setWordWrap(True)
    boxes = [box for kind in SHRINKABLE for box in view.findChildren(kind)]
    for box in boxes:
        smallest = box.minimumWidth()
        if smallest <= SHRINK_TO:
            continue
        # Қатъий кенглик (`setFixedWidth`) мин ва максни баравар қўяди:
        # максини сақлаб, минини бўшатамиз.
        box.setMaximumWidth(max(box.maximumWidth(), smallest))
        box.setMinimumWidth(SHRINK_TO)


class ScrollHost(QScrollArea):
    """One screen, scrollable when it does not fit."""

    def __init__(self, view: QWidget) -> None:
        super().__init__()
        self.setObjectName("screenScroll")
        self.view = view
        fit_to_width(view)
        self.setWidgetResizable(True)       # the screen still fills a tall window
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setWidget(view)


def screen_of(widget: QWidget | None) -> QWidget | None:
    """The screen itself, whether or not it is hanging in a scroll host."""
    return getattr(widget, "view", widget)
