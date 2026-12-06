"""Ҳар бланканинг жойлашуви ЎЗИНИКИ бўлсин.

Офис хабар қилди: хостелнинг бир манзилида «бошланиш числоси»ни суриб
қўйса, ёки рангини ўзгартирса, ёки олиб ташласа — ҚОЛГАН ҲАММА хостел
манзилида ҳам ўзгариб кетарди.

Сабаби: жойлашув бланка файлининг НОМИ бўйича сақланарди, ҳар манзилнинг
бланкаси эса бир хил номланади — `…/hostel_luzhskaya10/template.pdf`,
`…/hostel_77/template.pdf`. Номи бўйича улар бир хил «template» эди, ва
ҳаммаси битта `layouts/hostel/template.json` файлини бўлишарди.
"""

from __future__ import annotations

import json

import pytest

from src.services import blank_layout


@pytest.fixture
def store(tmp_path, monkeypatch):
    """Жойлашувлар омбори — ҳақиқий AppData'га тегмайди."""
    monkeypatch.setattr(blank_layout.paths, "user_templates_dir",
                        lambda: tmp_path)
    return tmp_path


def _blank(root, folder: str) -> str:
    path = root / folder / "template.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4\n")
    return str(path)


# ------------------------------------------------- ҳар бири ўзиники
def test_two_addresses_do_not_share_one_layout(store) -> None:
    first = _blank(store, "hostel_luzhskaya10")
    second = _blank(store, "hostel_77")
    assert (blank_layout.layout_file("hostel", first)
            != blank_layout.layout_file("hostel", second))


def test_arranging_one_address_leaves_the_others_alone(store) -> None:
    first = _blank(store, "hostel_luzhskaya10")
    second = _blank(store, "hostel_77")
    blank_layout.save("hostel", first, {"fields": {"stay.from": {"x": 0.5}}})

    assert blank_layout.load("hostel", second) == {}, \
        "бир манзилни жойлаш бошқасига тегди"
    assert blank_layout.load("hostel", first)["fields"]["stay.from"]["x"] == 0.5


def test_hiding_a_value_on_one_blank_is_not_hiding_it_everywhere(store) -> None:
    """«Кўринмайдиган қилсам ҳаммасида йўқолади» — энди йўқ."""
    first = _blank(store, "hostel_first1")
    second = _blank(store, "hostel_hostel")
    blank_layout.save("hostel", first, {"fields": {"stay.from": {"hidden": True}}})
    blank_layout.save("hostel", second, {"fields": {"stay.from": {"hidden": False}}})

    assert blank_layout.load("hostel", first)["fields"]["stay.from"]["hidden"] is True
    assert blank_layout.load("hostel", second)["fields"]["stay.from"]["hidden"] is False


def test_resetting_one_address_keeps_the_rest(store) -> None:
    first = _blank(store, "hostel_a")
    second = _blank(store, "hostel_b")
    blank_layout.save("hostel", first, {"fields": {"a": 1}})
    blank_layout.save("hostel", second, {"fields": {"b": 2}})

    blank_layout.reset("hostel", first)
    assert blank_layout.load("hostel", first) == {}
    assert blank_layout.load("hostel", second) == {"fields": {"b": 2}}


def test_sections_do_not_reach_into_each_other(store) -> None:
    blank = _blank(store, "hostel_a")
    blank_layout.save("hostel", blank, {"fields": {"a": 1}})
    assert blank_layout.load("chek", blank) == {}


# ------------------------------------- эски иш йўқолмасин (кўчириб олинади)
def test_work_arranged_before_the_fix_is_inherited(store) -> None:
    """Эски умумий файлдаги жойлашув йўқолмайди — ўзиникига кўчирилади."""
    blank = _blank(store, "hostel_luzhskaya10")
    shared = store / "layouts" / "hostel" / "template.json"
    shared.parent.mkdir(parents=True, exist_ok=True)
    shared.write_text(json.dumps({"fields": {"reg.surname": {"x": 0.18}}}),
                      encoding="utf-8")

    got = blank_layout.load("hostel", blank)
    assert got["fields"]["reg.surname"]["x"] == 0.18
    own = blank_layout.layout_file("hostel", blank)
    assert own.exists() and own != shared, "ўзининг файлига кўчирилмади"


def test_once_inherited_the_addresses_part_ways(store) -> None:
    first = _blank(store, "hostel_luzhskaya10")
    second = _blank(store, "hostel_77")
    shared = store / "layouts" / "hostel" / "template.json"
    shared.parent.mkdir(parents=True, exist_ok=True)
    shared.write_text(json.dumps({"fields": {"x": 1}}), encoding="utf-8")

    blank_layout.load("hostel", first)          # иккови ҳам эскисини олади
    blank_layout.load("hostel", second)
    blank_layout.save("hostel", first, {"fields": {"x": 999}})

    assert blank_layout.load("hostel", second)["fields"]["x"] == 1


# ------------------------------------------------------- имзо ва печать
def test_a_signature_belongs_to_one_blank(store, tmp_path) -> None:
    first = _blank(store, "hostel_a")
    second = _blank(store, "hostel_b")
    picture = tmp_path / "imzo.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n")

    blank_layout.set_mark("hostel", first, "signature", picture)
    assert blank_layout.mark_file("hostel", first, "signature") is not None
    assert blank_layout.mark_file("hostel", second, "signature") is None


def test_an_older_signature_is_inherited_not_lost(store, tmp_path) -> None:
    blank = _blank(store, "hostel_a")
    folder = store / "layouts" / "hostel"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "template.signature.png").write_bytes(b"\x89PNG\r\n\x1a\n")

    found = blank_layout.mark_file("hostel", blank, "signature")
    assert found is not None and found.exists()
