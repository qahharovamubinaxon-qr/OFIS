"""ТАЙЁР: бир марта кўрсатилган жойни бошқа ҳужжатдан топиш.

Оператор айтган шарт шу эди: «бир марта кўрсатаман, ҳар сафар ПДФ
юклаганимда ўша жойни ўзи топиб қўйсин. Баъзи ҳужжатларда 1-варақда,
баъзиларида 2-варақда, тепада ёки ўртада ёки пастда бўлиши мумкин».

Демак текшириладигани — координата эмас, ТОПИШ: ўрганилган ҳужжат билан
кейингиси бир хил бўлмайди, ва жой барибир тўғри чиқиши керак.
"""

from __future__ import annotations

import fitz
import pytest

from src.services.tayyor_anchors import Anchor, Spot, learn, locate, long_lines


def _doc(pages: int = 1, size=(595, 842)) -> fitz.Document:
    doc = fitz.open()
    for _ in range(pages):
        doc.new_page(width=size[0], height=size[1])
    return doc


def _say(page: fitz.Page, text: str, x: float, y: float) -> None:
    """Кирилл ёзадиган шрифт билан — `helv` да «Подпись» нуқтага айланади
    ва ҳужжатдан умуман ўқилмайди."""
    from src.pdf.engine import _font_file

    page.insert_font(fontname="t", fontfile=str(_font_file("OfisSerif")))
    page.insert_text((x, y), text, fontname="t", fontsize=11)


def _rule(page: fitz.Page, x0: float, x1: float, y: float) -> None:
    page.draw_line((x0, y), (x1, y), width=0.8)


def _frac(page: fitz.Page, x: float, y: float) -> tuple[float, float]:
    return x / page.rect.width, y / page.rect.height


# ------------------------------------------------------------ чизиқни кўриш
def test_a_drawn_rule_is_seen_as_a_line() -> None:
    doc = _doc()
    _rule(doc[0], 70, 400, 700)

    lines = long_lines(doc[0])

    assert len(lines) == 1
    assert lines[0].y == pytest.approx(700 / 842, abs=0.003)


def test_a_row_of_underscores_is_a_line_too() -> None:
    """Word'да чизиқ кўпинча «________» бўлиб келади — одам уни чизиқ кўради."""
    doc = _doc()
    _say(doc[0], "_" * 60, 70, 700)

    assert len(long_lines(doc[0])) == 1


def test_a_short_dash_is_not_a_line() -> None:
    """Жадвал катагининг чети имзо чизиғи эмас."""
    doc = _doc()
    _rule(doc[0], 70, 100, 700)

    assert long_lines(doc[0]) == []


# ------------------------------------------- бошқа варақдан топиш
def test_the_place_is_found_on_another_page_of_another_document() -> None:
    """Ўргатилганда 1-варақда эди, янгисида 2-варақда — барибир топилади."""
    taught = _doc()
    _say(taught[0], "Подпись", 70, 690)
    _rule(taught[0], 150, 400, 700)
    spot = Spot(1, *_frac(taught[0], 160, 695))
    anchor = learn(taught, spot)

    fresh = _doc(pages=2)
    _say(fresh[1], "Подпись", 70, 300)
    _rule(fresh[1], 150, 400, 310)

    found = locate(fresh, anchor)

    assert found is not None
    assert found.page == 2
    assert found.y == pytest.approx(305 / 842, abs=0.01)
    assert found.x == pytest.approx(160 / 595, abs=0.02)


def test_the_place_is_found_when_the_page_is_a_different_size() -> None:
    """А4'да ўргатилгани Letter'да ҳам ўша нисбий жойга тушади."""
    taught = _doc()
    _say(taught[0], "Подпись", 70, 690)
    _rule(taught[0], 150, 400, 700)
    anchor = learn(taught, Spot(1, *_frac(taught[0], 160, 695)))

    fresh = _doc(size=(612, 792))
    _say(fresh[0], "Подпись", 72, 650)
    _rule(fresh[0], 154, 412, 660)

    found = locate(fresh, anchor)

    assert found is not None
    assert found.page == 1
    assert 0.0 < found.x < 1.0 and 0.0 < found.y < 1.0
    assert found.y == pytest.approx(655 / 792, abs=0.012)


def test_the_stamp_place_is_found_by_its_own_word() -> None:
    taught = _doc()
    _say(taught[0], "М.П.", 300, 640)
    anchor = learn(taught, Spot(1, *_frac(taught[0], 320, 680)))

    fresh = _doc(pages=2)
    _say(fresh[1], "М.П.", 90, 200)

    found = locate(fresh, anchor)

    assert found is not None
    assert found.page == 2
    # лангардан ўша силжишда
    assert found.x == pytest.approx((90 + 20) / 595, abs=0.02)


def test_where_along_the_line_it_sat_is_kept() -> None:
    """Чизиқнинг чап учида босилган бўлса — янгисида ҳам чап учида."""
    taught = _doc()
    _say(taught[0], "Подпись", 70, 690)
    _rule(taught[0], 100, 500, 700)
    anchor = learn(taught, Spot(1, *_frac(taught[0], 110, 696)))

    fresh = _doc()
    _say(fresh[0], "Подпись", 70, 400)
    _rule(fresh[0], 200, 560, 410)

    found = locate(fresh, anchor)

    assert found is not None
    # чизиқ чап учидан 10/400 = 2.5% нарида эди
    assert found.x == pytest.approx((200 + 0.025 * 360) / 595, abs=0.02)


def test_the_right_one_is_chosen_when_the_word_repeats() -> None:
    """Ҳужжатда иккита «Подпись» бўлса — ўргатилгани нечанчиси бўлса, ўша."""
    taught = _doc()
    _say(taught[0], "Подпись", 70, 400)
    _rule(taught[0], 150, 400, 410)
    _say(taught[0], "Подпись", 70, 690)
    _rule(taught[0], 150, 400, 700)
    anchor = learn(taught, Spot(1, *_frac(taught[0], 160, 695)))
    assert anchor.ordinal == 1

    fresh = _doc()
    _say(fresh[0], "Подпись", 70, 200)
    _rule(fresh[0], 150, 400, 210)
    _say(fresh[0], "Подпись", 70, 500)
    _rule(fresh[0], 150, 400, 510)

    found = locate(fresh, anchor)

    assert found is not None
    assert found.y == pytest.approx(505 / 842, abs=0.012)


def test_a_name_is_not_taken_as_the_anchor() -> None:
    """Ёнида одамнинг исми турса ҳам, лангар «Подпись» бўлиши керак —
    исм ҳар ҳужжатда бошқа."""
    taught = _doc()
    _say(taught[0], "Подпись", 70, 690)
    _say(taught[0], "Зарифов", 240, 690)
    _rule(taught[0], 150, 400, 700)

    anchor = learn(taught, Spot(1, *_frac(taught[0], 250, 695)))

    assert anchor.words == ("подпись",)


# ------------------------------------------------------ топилмаган ҳол
def test_an_empty_page_teaches_only_the_bare_spot() -> None:
    """Ҳеч нарса йўқ бўлса — ваъда берилмайди, жойнинг ўзи эсда қолади."""
    taught = _doc()
    spot = Spot(1, 0.5, 0.5)

    anchor = learn(taught, spot)

    assert anchor.words == ()
    assert anchor.on_line is False
    assert anchor.fallback == spot


def test_nothing_found_says_nothing_found() -> None:
    """Лангар йўқ ҳужжатда ўзидан жой ўйлаб топмайди — оператор босади."""
    anchor = Anchor(words=("подпись",), dx=0.02, dy=0.0)

    assert locate(_doc(), anchor) is None


def test_the_line_alone_still_finds_the_place() -> None:
    """Сўз ўзгарган бўлса ҳам, ўша тартибдаги узун чизиқ топилади."""
    taught = _doc()
    _rule(taught[0], 150, 400, 700)
    anchor = learn(taught, Spot(1, *_frac(taught[0], 160, 695)))
    assert anchor.on_line is True

    fresh = _doc()
    _rule(fresh[0], 150, 400, 250)

    found = locate(fresh, anchor)

    assert found is not None
    assert found.y == pytest.approx(245 / 842, abs=0.012)


# ------------------------------------------------------------- сақлаш
def test_an_anchor_survives_being_written_down_and_read_back() -> None:
    taught = _doc()
    _say(taught[0], "Подпись", 70, 690)
    _rule(taught[0], 150, 400, 700)
    anchor = learn(taught, Spot(1, *_frac(taught[0], 160, 695)))

    again = Anchor.from_dict(anchor.as_dict())

    assert again == anchor
