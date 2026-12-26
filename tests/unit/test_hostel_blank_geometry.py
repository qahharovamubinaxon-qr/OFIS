"""Хостел бланкасига манзил ҚАЕРГА босилиши.

МВД бланкасида манзилнинг ҳар бўлаги учун битта қатор катак бор, холос.
Район, шаҳар ва комната эса катакнинг ПАСТИГА — изоҳ ёзуви устига тушиб
қолган эди. Оператор буни таҳрирлашда кўтармоқчи бўлган, лекин бу матн
бланканинг ичига босилган: уни сичқонча билан суриб бўлмайди. Демак
тузатиш координатада.

Иккинчи муҳим нарса: хостелларнинг баъзисига оператор ТАЙЁР бланка
юклайди — унда манзил расмнинг ўзида туради, ва ОФИС унга фақат ишчи
маълумоти билан саналарни босади. Шунинг учун эски бланкаларни тузатиш
юкланган бланкага асло тегмаслиги керак: акс ҳолда расмий қоғозда иккита
манзил пайдо бўларди.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from uuid import uuid4

import pymupdf
import pytest

from src.config import paths
from src.domain.registration_address import RegistrationAddress
from src.pdf.engine import fill
from src.pdf.mapping import FieldMapping
from src.services.hostel_service import (
    SUPERSEDED_BASELINES,
    UPLOADED,
    HostelTemplateBuilder,
    address_map_version,
    needs_reprint,
    printed_by_ofis,
    read_stamp,
    write_stamp,
)
from src.services.registration_address_service import RegistrationAddressService

ROOT = Path(__file__).resolve().parents[2]
BLANK = ROOT / "templates" / "hostel_blank" / "blank.pdf"

pytestmark = pytest.mark.skipif(not BLANK.exists(), reason="hostel blank not bundled")

#: Бланкадан ўлчанган катак қаторлари: (юқори чизиқ, паст чизиқ) — пунктда.
#: Расмдаги қора чизиқлардан олинган; хостел ва МВД бланкалари бир хил.
CELLS = {
    "host.addr.subject": (188.6, 202.1),
    "host.addr.locality": (211.7, 225.1),      # район
    "host.addr.settlement": (234.9, 248.6),    # аҳоли пункти / шаҳар
    "host.addr.street": (258.7, 272.2),
    "host.addr.dom": (281.3, 294.7),
    "host.addr.korpus": (281.3, 294.7),
    "host.addr.litera": (281.3, 294.7),
    "host.addr.komnata": (304.8, 318.2),       # комната
}

MAPS = ("hostel", "mvdreg")


@pytest.fixture(autouse=True)
def _appdata(monkeypatch):
    sandbox = tempfile.mkdtemp()
    monkeypatch.setenv("XDG_DATA_HOME", sandbox)
    monkeypatch.setenv("LOCALAPPDATA", sandbox)
    paths.data_dir.cache_clear()
    yield
    paths.data_dir.cache_clear()


def _hostel(tmp_path: Path, **extra) -> RegistrationAddress:
    data = dict(
        id=uuid4(), label="ХОСТЕЛ", internal_code="x", address_text="-",
        host_fio="ИВАНОВ ИВАН ИВАНОВИЧ", kind="hostel",
        oblast="РЕСПУБЛИКА ТАТАРСТАН", raion="ПРИВОЛЖСКИЙ",
        gorod="Г. КАЗАНЬ", ulitsa="УЛ. КУЛГАЛИ", dom="2А", komnata="12",
        template_path=tmp_path / "hostel_x" / "template.pdf",
    )
    data.update(extra)
    return RegistrationAddress(**data)


#: Манзил блоки 1-саҳифанинг шу оралиғида туради (субъектдан комнатагача).
ADDRESS_BAND = (185.0, 325.0)


def _baselines(pdf: Path) -> list[float]:
    """1-саҳифадаги манзил блокига босилган матнларнинг таг чизиғи.

    Бланкага хўжайин ФИО си, ташкилот ва ИНН ҳам босилади — улар бошқа
    жойда, шунинг учун фақат манзил оралиғи олинади.
    """
    top, bottom = ADDRESS_BAND
    out: list[float] = []
    with pymupdf.open(pdf) as doc:
        for block in doc[0].get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    y = round(span["origin"][1], 1)
                    if top <= y <= bottom:
                        out.append(y)
    return out


# --------------------------------------------- координата катакнинг ичидами
@pytest.mark.parametrize("name", MAPS)
def test_every_address_line_is_written_inside_its_cells(name) -> None:
    """Ҳар бир бўлак ўз катагининг ичида — на устида, на пастида."""
    data = json.loads(
        (ROOT / "templates" / name / "address_mapping.v1.json").read_text("utf-8"))
    checked = 0
    for field in data["fields"]:
        bounds = CELLS.get(field["id"])
        if bounds is None:
            continue
        top, bottom = bounds
        y = field["y"]
        assert top < y < bottom, (
            f"{name}: {field['id']} катакдан ташқарида "
            f"(y={y}, катак {top}…{bottom})")
        checked += 1
    assert checked == len(CELLS), f"{name}: майдонлар тўлиқ текширилмади"


@pytest.mark.parametrize("name", MAPS)
def test_the_glyphs_do_not_sit_on_the_cell_line(name) -> None:
    """Ҳарф катакнинг пастки чизиғига ёпишиб қолмасин."""
    data = json.loads(
        (ROOT / "templates" / name / "address_mapping.v1.json").read_text("utf-8"))
    for field in data["fields"]:
        bounds = CELLS.get(field["id"])
        if bounds is None:
            continue
        assert bounds[1] - field["y"] >= 2.0, (
            f"{name}: {field['id']} чизиққа жуда яқин")


def test_the_old_places_are_gone_from_the_map() -> None:
    """Тузатилган қаторлар эски жойида қолиб кетмасин."""
    data = json.loads(
        (ROOT / "templates" / "hostel" / "address_mapping.v1.json").read_text("utf-8"))
    printed = {f["id"]: f["y"] for f in data["fields"]}
    for old in SUPERSEDED_BASELINES:
        assert all(abs(y - old) > 1.5 for y in printed.values()), \
            f"{old} — эски, катакдан ташқаридаги жой"


def test_the_printed_text_really_lands_in_the_cells(tmp_path) -> None:
    """Харита эмас, ҚОҒОЗ текширилади: босилган матн катакда турибдими."""
    out = tmp_path / "hostel_x" / "template.pdf"
    HostelTemplateBuilder().build(out, _hostel(tmp_path))

    rows = list(CELLS.values())
    found = _baselines(out)
    assert len(found) >= 4, "манзил умуман босилмаган"
    for y in found:
        assert any(top < y < bottom for top, bottom in rows), \
            f"катакдан ташқарига босилди: y={y}"


# ----------------------------------------------------------------- белгилар
def test_a_blank_ofis_printed_is_stamped(tmp_path) -> None:
    out = tmp_path / "hostel_x" / "template.pdf"
    HostelTemplateBuilder().build(out, _hostel(tmp_path))

    assert read_stamp(out) == address_map_version()


def test_a_fresh_blank_is_not_reprinted(tmp_path) -> None:
    out = tmp_path / "hostel_x" / "template.pdf"
    HostelTemplateBuilder().build(out, _hostel(tmp_path))

    assert needs_reprint(out) is False


def test_a_blank_from_an_older_ofis_is_reprinted(tmp_path) -> None:
    """Эски нусха босган бланка — белгисиз ва катакдан пастда."""
    out = _print_the_old_way(tmp_path)

    assert read_stamp(out) is None
    assert printed_by_ofis(out) is True
    assert needs_reprint(out) is True


def test_an_uploaded_blank_is_never_reprinted(tmp_path) -> None:
    """Тайёр юкланган бланкага тегилмайди — манзили расмнинг ўзида."""
    out = _print_the_old_way(tmp_path)   # эски жойида матни бор
    write_stamp(out, UPLOADED)

    assert needs_reprint(out) is False


def test_a_blank_that_is_not_ours_is_left_alone(tmp_path) -> None:
    """Бошқа ердан келган PDF — ОФИС босгани эмас."""
    other = tmp_path / "other.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((60, 233.0), "ПРИВОЛЖСКИЙ")
    doc.save(str(other))
    doc.close()

    assert printed_by_ofis(other) is False
    assert needs_reprint(other) is False


def test_the_bundled_blank_alone_is_not_ours() -> None:
    """Ҳеч нарса босилмаган бланка — ҳали «ОФИС босгани» эмас."""
    assert printed_by_ofis(BLANK) is False


def _print_the_old_way(tmp_path: Path) -> Path:
    """Эски, катакдан пастга тушадиган координата билан босиш."""
    source = ROOT / "templates" / "hostel" / "address_mapping.v1.json"
    mapping = FieldMapping.load(source)
    old = {"host.addr.locality": 233.0, "host.addr.settlement": 256.2,
           "host.addr.komnata": 324.6}
    fields = [f.model_copy(update={"y": old[f.id]}) if f.id in old else f
              for f in mapping.fields]
    out = tmp_path / "hostel_x" / "template.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)
    fill(BLANK, mapping.model_copy(update={"fields": fields}), {
        "host.addr.subject": "РЕСПУБЛИКА ТАТАРСТАН",
        "host.addr.locality": "ПРИВОЛЖСКИЙ",
        "host.addr.settlement": "Г. КАЗАНЬ",
        "host.addr.street": "УЛ. КУЛГАЛИ",
        "host.addr.komnata": "КОМ. 12",
    }, out)
    return out


# ------------------------------------------------- эскиларни бир марта тузатиш
class _Repo:
    def __init__(self) -> None:
        self.rows: dict = {}

    def get(self, address_id):
        return self.rows.get(address_id)

    def upsert(self, address) -> None:
        self.rows[address.id] = address

    def by_internal_code(self, code):
        return next((a for a in self.rows.values()
                     if a.internal_code == code), None)


def test_an_old_crooked_blank_is_put_right_by_itself(tmp_path, monkeypatch) -> None:
    """Оператор ҳар хостелни қўлда қайта сақлаб чиқмасин."""
    out = _print_the_old_way(tmp_path)
    address = _hostel(tmp_path, template_path=out)
    service = RegistrationAddressService(_Repo())
    service._repo.upsert(address)
    monkeypatch.setattr(RegistrationAddressService, "_hostel_dest",
                        lambda self, a: out)

    [fixed] = service.reprint_outdated([address])

    assert needs_reprint(fixed.template_path) is False
    rows = list(CELLS.values())
    found = _baselines(fixed.template_path)
    assert len(found) >= 4, "манзил умуман босилмаган"
    for y in found:
        assert any(top < y < bottom for top, bottom in rows), f"ҳали ташқарида: {y}"


def test_an_uploaded_blank_survives_the_repair(tmp_path, monkeypatch) -> None:
    """Энг хавфли ҳолат: тайёр бланка қайта босилиб кетмасин."""
    out = _print_the_old_way(tmp_path)
    write_stamp(out, UPLOADED)
    before = out.read_bytes()
    address = _hostel(tmp_path, template_path=out)
    service = RegistrationAddressService(_Repo())
    service._repo.upsert(address)
    monkeypatch.setattr(RegistrationAddressService, "_hostel_dest",
                        lambda self, a: out)

    [kept] = service.reprint_outdated([address])

    assert kept.template_path.read_bytes() == before


def test_editing_an_uploaded_hostel_saves_the_fields_but_keeps_the_paper(
        tmp_path, monkeypatch) -> None:
    """Майдонлар сақланади, лекин қоғозга иккинчи манзил босилмайди."""
    out = _print_the_old_way(tmp_path)
    write_stamp(out, UPLOADED)
    before = out.read_bytes()
    address = _hostel(tmp_path, template_path=out)
    service = RegistrationAddressService(_Repo())
    service._repo.upsert(address)
    monkeypatch.setattr(RegistrationAddressService, "_hostel_dest",
                        lambda self, a: out)

    changed = service.update(address.id, {"raion": "ВАХИТОВСКИЙ"})

    assert changed.raion == "ВАХИТОВСКИЙ"
    assert out.read_bytes() == before, "юкланган бланка қайта босилди"


def test_editing_a_blank_ofis_printed_does_reach_the_paper(
        tmp_path, monkeypatch) -> None:
    out = tmp_path / "hostel_x" / "template.pdf"
    HostelTemplateBuilder().build(out, _hostel(tmp_path, template_path=out))
    address = _hostel(tmp_path, template_path=out)
    service = RegistrationAddressService(_Repo())
    service._repo.upsert(address)
    monkeypatch.setattr(RegistrationAddressService, "_hostel_dest",
                        lambda self, a: out)

    service.update(address.id, {"raion": "ВАХИТОВСКИЙ"})

    with pymupdf.open(out) as doc:
        printed = "".join(doc[0].get_text().split())
    assert "ВАХИТОВСКИЙ" in printed
    assert "ПРИВОЛЖСКИЙ" not in printed


def test_a_ready_blank_handed_in_for_a_hostel_goes_to_the_hostel_folder(
        tmp_path) -> None:
    """Хостелнинг бланкаси ўз папкасига тушсин — `registration_*` га эмас."""
    source = tmp_path / "ready.pdf"
    source.write_bytes(BLANK.read_bytes())
    service = RegistrationAddressService(_Repo())
    address = _hostel(tmp_path)

    dest = service._import_template(address, source)

    assert dest.parent.name == f"hostel_{address.internal_code}"
    assert read_stamp(dest) == UPLOADED


def test_the_operator_is_told_the_truth_about_the_paper(tmp_path) -> None:
    """«Бланка қайта босилди» дейилса — ҳақиқатан босилган бўлсин."""
    service = RegistrationAddressService(_Repo())

    ours = tmp_path / "ours" / "template.pdf"
    HostelTemplateBuilder().build(ours, _hostel(tmp_path, template_path=ours))
    uploaded = _print_the_old_way(tmp_path)
    write_stamp(uploaded, UPLOADED)

    assert service.reprints_blank(_hostel(tmp_path, template_path=ours)) is True
    assert service.reprints_blank(
        _hostel(tmp_path, template_path=uploaded)) is False


def test_an_uploaded_blank_is_marked_once_and_then_left_in_peace(
        tmp_path, monkeypatch) -> None:
    """Текширув ҳар очилишда 28 та PDF очиб ўтирмасин."""
    uploaded = tmp_path / "hostel_x" / "template.pdf"
    uploaded.parent.mkdir(parents=True, exist_ok=True)
    uploaded.write_bytes(BLANK.read_bytes())      # матнсиз — бизники эмас
    address = _hostel(tmp_path, template_path=uploaded)
    service = RegistrationAddressService(_Repo())
    service._repo.upsert(address)

    opened: list = []
    import src.services.hostel_service as hs
    real = hs.printed_by_ofis
    monkeypatch.setattr(
        hs, "printed_by_ofis",
        lambda path: (opened.append(path) or real(path)))

    service.reprint_outdated([address])
    assert read_stamp(uploaded) == UPLOADED
    first = len(opened)

    service.reprint_outdated([address])
    assert len(opened) == first, "белгиланган бланка яна очилди"
