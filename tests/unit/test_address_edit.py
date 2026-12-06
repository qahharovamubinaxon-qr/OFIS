"""Сақланган манзилни ТАҲРИРЛАШ.

Аввал манзилни фақат яратиш ва ўчириш мумкин эди: кўча номи нотўғри
ёзилган бўлса ёки хўжайин алмашса, манзилни ўчириб, қайтадан киритишга
тўғри келарди. Энди ўзгартирилади.

Муҳими: манзил бланканинг ИЧИГА босилган. Шунинг учун ўзгартиришдан кейин
бланка қайта босилади — акс ҳолда рўйхат бир нарсани, қоғоз бошқа нарсани
кўрсатарди. Тайёр PDF юкланган манзилда буни қилиб бўлмайди, ва бу
ҳақиқат яширилмайди.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from src.common.errors import ValidationError
from src.domain.registration_address import RegistrationAddress
from src.services.registration_address_service import (
    EDITABLE,
    RegistrationAddressService,
    can_reprint,
)


class _Repo:
    """Манзиллар омбори — хотирада."""

    def __init__(self) -> None:
        self.rows: dict = {}

    def get(self, address_id):
        return self.rows.get(address_id)

    def upsert(self, address) -> None:
        self.rows[address.id] = address

    def by_internal_code(self, code):
        return next((a for a in self.rows.values()
                     if a.internal_code == code), None)


def _address(tmp_path, **over) -> RegistrationAddress:
    blank = tmp_path / "registration_parkovaya55" / "template.pdf"
    blank.parent.mkdir(parents=True, exist_ok=True)
    blank.write_bytes(b"%PDF-1.4\n")
    data = dict(
        label="ПАРКОВАЯ 55", internal_code="parkovaya55",
        address_text="Г МОСКВА, 5-Я ПАРКОВАЯ, д. 55",
        host_fio="ПОПОВ ВЛАДИМИР ГЕННАДЬЕВИЧ",
        gorod="Г МОСКВА", ulitsa="5-Я ПАРКОВАЯ", dom="55", kvartira="12",
        template_path=blank,
    )
    data.update(over)
    return RegistrationAddress(**data)


@pytest.fixture
def service(monkeypatch):
    repo = _Repo()
    svc = RegistrationAddressService(repo)
    # Бланкани ҳақиқатан қайта босиб ўтирмаймиз — қайта босилгани ёзиб олинади.
    printed: list = []
    monkeypatch.setattr(
        RegistrationAddressService, "_rebuild_template",
        lambda self, address: (printed.append(address) or address))
    svc.printed = printed          # type: ignore[attr-defined]
    svc.repo = repo                # type: ignore[attr-defined]
    return svc


# ------------------------------------------------------------- ўзгартириш
def test_a_street_can_be_corrected(service, tmp_path) -> None:
    address = _address(tmp_path)
    service.repo.upsert(address)

    changed = service.update(address.id, {"ulitsa": "9-Я ПАРКОВАЯ"})

    assert changed.ulitsa == "9-Я ПАРКОВАЯ"
    assert service.repo.get(address.id).ulitsa == "9-Я ПАРКОВАЯ"


def test_the_flat_and_the_house_can_be_corrected(service, tmp_path) -> None:
    address = _address(tmp_path)
    service.repo.upsert(address)

    changed = service.update(address.id, {"dom": "57", "kvartira": "3"})

    assert (changed.dom, changed.kvartira) == ("57", "3")


def test_the_host_can_be_changed(service, tmp_path) -> None:
    """Хўжайин алмашса — манзилни ўчириб қайта киритиш керак эмас."""
    address = _address(tmp_path)
    service.repo.upsert(address)

    changed = service.update(address.id, {"host_fio": "ИВАНОВА МАРИЯ ПЕТРОВНА"})

    assert changed.host_fio == "ИВАНОВА МАРИЯ ПЕТРОВНА"


def test_the_blank_is_printed_again_with_the_new_address(service, tmp_path) -> None:
    """Энг муҳими: қоғоз ҳам ўзгарсин, фақат рўйхат эмас."""
    address = _address(tmp_path)
    service.repo.upsert(address)

    service.update(address.id, {"ulitsa": "9-Я ПАРКОВАЯ"})

    assert service.printed, "бланка қайта босилмади"
    assert service.printed[-1].ulitsa == "9-Я ПАРКОВАЯ"


def test_what_was_not_asked_to_change_stays(service, tmp_path) -> None:
    address = _address(tmp_path)
    service.repo.upsert(address)

    changed = service.update(address.id, {"kvartira": "7"})

    assert changed.ulitsa == "5-Я ПАРКОВАЯ"
    assert changed.host_fio == "ПОПОВ ВЛАДИМИР ГЕННАДЬЕВИЧ"
    assert changed.id == address.id


def test_the_folder_key_cannot_be_renamed(service, tmp_path) -> None:
    """Код — бланка ётган папканинг номи: ўзгарса файл етим қоларди."""
    address = _address(tmp_path)
    service.repo.upsert(address)

    changed = service.update(address.id, {"internal_code": "boshqa"})

    assert changed.internal_code == "parkovaya55"
    assert "internal_code" not in EDITABLE


def test_an_address_that_is_not_there_is_refused(service) -> None:
    with pytest.raises(ValidationError):
        service.update(uuid4(), {"ulitsa": "X"})


# --------------------------------------------- тайёр PDF юкланган манзил
def test_a_ready_made_blank_cannot_be_reprinted(tmp_path) -> None:
    uploaded = _address(tmp_path, gorod=None, ulitsa=None, dom=None,
                        kvartira=None, oblast=None, raion=None,
                        korpus=None, stroenie=None)
    assert can_reprint(uploaded) is False
    assert can_reprint(_address(tmp_path)) is True


def test_a_ready_made_address_still_saves_its_fields(service, tmp_path) -> None:
    uploaded = _address(tmp_path, gorod=None, ulitsa=None, dom=None,
                        kvartira=None, oblast=None, raion=None,
                        korpus=None, stroenie=None)
    service.repo.upsert(uploaded)

    changed = service.update(uploaded.id, {"label": "ЯНГИ НОМ"})

    assert changed.label == "ЯНГИ НОМ"
    assert not service.printed, "тайёр PDF бекордан қайта босилди"


def test_a_new_pdf_replaces_the_ready_made_one(service, tmp_path, monkeypatch) -> None:
    uploaded = _address(tmp_path, gorod=None, ulitsa=None, dom=None,
                        kvartira=None, oblast=None, raion=None,
                        korpus=None, stroenie=None)
    service.repo.upsert(uploaded)
    fresh = tmp_path / "yangi.pdf"
    fresh.write_bytes(b"%PDF-1.4\n")
    monkeypatch.setattr(RegistrationAddressService, "_import_template",
                        lambda self, address, source: Path(source))

    changed = service.update(uploaded.id, {}, template_source=fresh)

    assert changed.template_path == fresh


def test_the_change_is_dated(service, tmp_path) -> None:
    address = _address(tmp_path)
    service.repo.upsert(address)
    before = address.updated_at

    changed = service.update(address.id, {"dom": "60"})

    assert changed.updated_at >= before
