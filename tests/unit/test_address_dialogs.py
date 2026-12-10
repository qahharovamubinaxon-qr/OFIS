"""Манзил ойналари бутун бўлсин — тугмалари жойида турсин.

Бу тест бир хатодан кейин ёзилди: хостел ойнасига таҳрирлаш қўшилганда,
янги методлар `__init__` нинг ЎРТАСИГА тушиб қолган. Ундан кейинги ҳамма
нарса — «Tayyor shablon…» тугмаси, «Boshlanish sanasi joyi…» ва ҳатто
OK/Cancel — `return` дан кейин қолиб, умуман чизилмай қўйган. Синтаксис
текшируви буни тутмаган: `return` дан кейинги код Python учун хато эмас.

Шунинг учун бу ерда ойналар ҚУРИЛАДИ ва тугмалари саналади.
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest

pytestmark = pytest.mark.usefixtures("qapp")


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    yield QApplication.instance() or QApplication([])


def _buttons(dialog) -> list[str]:
    from PySide6.QtWidgets import QPushButton

    return [b.text() for b in dialog.findChildren(QPushButton)]


def _has_ok_and_cancel(dialog) -> bool:
    from PySide6.QtWidgets import QDialogButtonBox

    box = dialog.findChild(QDialogButtonBox)
    if box is None:
        return False
    return (box.button(QDialogButtonBox.StandardButton.Ok) is not None
            and box.button(QDialogButtonBox.StandardButton.Cancel) is not None)


def _address(kind: str = "hostel"):
    from pathlib import Path

    from src.domain.registration_address import RegistrationAddress

    return RegistrationAddress(
        id=uuid4(), label="ХОСТЕЛ ЛУЖСКАЯ 10", internal_code="luzhskaya10",
        address_text="САНКТ-ПЕТЕРБУРГ, ЛУЖСКАЯ, д. 10", host_fio="ДЯГИЛЕВА ЮЛИЯ",
        kind=kind, gorod="САНКТ-ПЕТЕРБУРГ", ulitsa="ЛУЖСКАЯ", dom="10",
        komnata="7", organization_name="ИП ДЯГИЛЕВА", inn="780000000000",
        template_path=Path("template.pdf"))


# --------------------------------------------------------------- хостел
def _hostel_dialog(address=None):
    from src.ui.views.hostel_view import AddHostelDialog

    return AddHostelDialog(SimpleNamespace(), None, address=address)


def test_a_new_hostel_can_still_be_given_a_ready_blank(qapp) -> None:
    """«Tayyor shablon…» — тайёр бланка PDF юклаш. У йўқолмасин."""
    dialog = _hostel_dialog()
    assert any(b.startswith("Tayyor shablon") for b in _buttons(dialog)), \
        f"бланка юклаш тугмаси йўқ: {_buttons(dialog)}"


def test_a_new_hostel_dialog_can_be_accepted(qapp) -> None:
    assert _has_ok_and_cancel(_hostel_dialog()), "OK/Cancel тугмалари йўқ"


def test_a_new_hostel_can_still_place_the_start_date(qapp) -> None:
    dialog = _hostel_dialog()
    assert any("Boshlanish" in b for b in _buttons(dialog))


def test_editing_a_hostel_keeps_every_button(qapp) -> None:
    dialog = _hostel_dialog(_address())
    assert any(b.startswith("Tayyor shablon") for b in _buttons(dialog))
    assert any("Boshlanish" in b for b in _buttons(dialog))
    assert _has_ok_and_cancel(dialog)


def test_editing_a_hostel_fills_in_what_is_there(qapp) -> None:
    dialog = _hostel_dialog(_address())
    assert dialog._edits["ulitsa"].text() == "ЛУЖСКАЯ"
    assert dialog._edits["komnata"].text() == "7"
    assert dialog._edits["inn"].text() == "780000000000"


def test_the_hostel_code_is_locked_while_editing(qapp) -> None:
    """Код — бланка папкасининг номи: ўзгарса файл етим қолади."""
    # ойналарга ҳавола сақланади: акс ҳолда Qt уларни дарҳол ўчириб юборади
    editing = _hostel_dialog(_address())
    fresh = _hostel_dialog()
    assert editing._edits["internal_code"].isReadOnly()
    assert not fresh._edits["internal_code"].isReadOnly()


def test_hostel_changes_carry_the_edited_values(qapp) -> None:
    dialog = _hostel_dialog(_address())
    dialog._edits["ulitsa"].setText("НОВАЯ")
    changed = dialog.changes()
    assert changed["ulitsa"] == "НОВАЯ"
    assert "internal_code" not in changed


# --------------------------------------------------------- регистрация
def _reg_dialog(address=None):
    from src.ui.views.registration_view import AddAddressDialog

    return AddAddressDialog(None, address=address)


def test_a_new_address_can_still_be_given_a_ready_blank(qapp) -> None:
    assert any(b.startswith("Tayyor shablon") for b in _buttons(_reg_dialog()))


def test_a_new_address_dialog_can_be_accepted(qapp) -> None:
    assert _has_ok_and_cancel(_reg_dialog())


def test_editing_an_address_keeps_every_button(qapp) -> None:
    dialog = _reg_dialog(_address(kind="regular"))
    assert any(b.startswith("Tayyor shablon") for b in _buttons(dialog))
    assert _has_ok_and_cancel(dialog)


def test_editing_an_address_fills_in_what_is_there(qapp) -> None:
    dialog = _reg_dialog(_address(kind="regular"))
    assert dialog._edits["ulitsa"].text() == "ЛУЖСКАЯ"
    assert dialog._edits["dom"].text() == "10"


def test_the_address_code_is_locked_while_editing(qapp) -> None:
    editing = _reg_dialog(_address(kind="regular"))
    fresh = _reg_dialog()
    assert editing._edits["internal_code"].isReadOnly()
    assert not fresh._edits["internal_code"].isReadOnly()


def test_address_changes_carry_the_edited_values(qapp) -> None:
    dialog = _reg_dialog(_address(kind="regular"))
    dialog._edits["kvartira"].setText("55")
    changed = dialog.changes()
    assert changed["kvartira"] == "55"
    assert "internal_code" not in changed
