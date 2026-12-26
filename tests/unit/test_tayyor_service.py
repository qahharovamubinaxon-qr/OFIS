"""ТАЙЁР бўлими: печать, ФИО ва имзони тайёр ҳужжатга қўйиш.

Оператор ишчининг ҳужжатини ПДФ ҳолида олади, унга идоранинг печати ва
имзосини қўяди, ФИО ни ёзади ва WhatsApp'дан юборади. Бўлимдан кутилган
асосий нарса — жойни бир марта кўрсатиш, кейин ҳар ҳужжатда ўзи топиши.

Шу ерда текшириладигани: кўрсатилгани эсда қоладими, бошқа ҳужжатда
топиладими, ва натижа ҳақиқатан ПДФ га тушадими.
"""

from __future__ import annotations

from pathlib import Path

import fitz
import pytest

from src.common.errors import ValidationError
from src.pdf.universal_fields import SIGNATURE, STAMP, UniversalData
from src.services import tayyor_service as tayyor
from src.services.tayyor_anchors import Spot


def _say(page: fitz.Page, text: str, x: float, y: float) -> None:
    from src.pdf.engine import _font_file

    page.insert_font(fontname="t", fontfile=str(_font_file("OfisSerif")))
    page.insert_text((x, y), text, fontname="t", fontsize=11)


def _document(tmp_path: Path, name: str, *, pages: int = 1,
              word_at: tuple[int, float, float] = (1, 70, 690),
              rule_y: float | None = 700) -> Path:
    doc = fitz.open()
    for _ in range(pages):
        doc.new_page(width=595, height=842)
    page_no, x, y = word_at
    _say(doc[page_no - 1], "Подпись", x, y)
    if rule_y is not None:
        doc[page_no - 1].draw_line((150, rule_y), (400, rule_y), width=0.8)
    out = tmp_path / name
    doc.save(str(out))
    doc.close()
    return out


def _png(tmp_path: Path, name: str, colour=(255, 0, 0)) -> Path:
    from PIL import Image

    path = tmp_path / name
    Image.new("RGB", (240, 240), colour).save(path)
    return path


# --------------------------------------------------------- печать ва имзо
def test_the_office_stamp_is_kept_once_and_found_again(tmp_path) -> None:
    assert tayyor.picture_of(STAMP) is None

    tayyor.set_picture(STAMP, _png(tmp_path, "pechat.png"), "БИРИНЧИ")

    kept = tayyor.picture_of(STAMP)
    assert kept is not None and kept.exists()


def test_a_picture_that_is_not_there_is_refused(tmp_path) -> None:
    with pytest.raises(ValidationError):
        tayyor.set_picture(STAMP, tmp_path / "yo-q.png", "БИРИНЧИ")


def test_only_a_stamp_or_a_signature_is_a_picture(tmp_path) -> None:
    with pytest.raises(ValidationError):
        tayyor.set_picture(tayyor.FIO, _png(tmp_path, "x.png"), "БИРИНЧИ")


# ------------------------------------------------- кўрсат — кейин ўзи топсин
def test_a_place_shown_once_is_found_in_the_next_document(tmp_path) -> None:
    """Бўлимнинг бутун маъноси шу."""
    taught = _document(tmp_path, "birinchi.pdf")
    tayyor.remember(SIGNATURE, taught, Spot(1, 160 / 595, 695 / 842))

    # кейинги ҳужжат: имзо жойи 2-варақда ва юқорироқда
    fresh = _document(tmp_path, "ikkinchi.pdf", pages=2,
                      word_at=(2, 70, 300), rule_y=310)

    found = tayyor.suggest(fresh)

    assert found[SIGNATURE] is not None
    assert found[SIGNATURE].page == 2
    assert found[SIGNATURE].y == pytest.approx(305 / 842, abs=0.012)


def test_a_place_that_cannot_be_found_says_so(tmp_path) -> None:
    """«Билмадим» — бу жавоб. Ўзидан жой ўйлаб топилмайди."""
    taught = _document(tmp_path, "birinchi.pdf")
    tayyor.remember(SIGNATURE, taught, Spot(1, 160 / 595, 695 / 842))

    empty = fitz.open()
    empty.new_page(width=595, height=842)
    bare = tmp_path / "bo-sh.pdf"
    empty.save(str(bare))
    empty.close()

    assert tayyor.suggest(bare)[SIGNATURE] is None


def test_nothing_taught_means_nothing_suggested(tmp_path) -> None:
    assert tayyor.suggest(_document(tmp_path, "x.pdf")) == {}


def test_what_was_taught_survives_a_restart(tmp_path) -> None:
    taught = _document(tmp_path, "birinchi.pdf")
    tayyor.remember(STAMP, taught, Spot(1, 0.5, 0.8))

    again = tayyor.anchors()

    assert STAMP in again
    assert again[STAMP].fallback is not None


def test_a_place_can_be_forgotten(tmp_path) -> None:
    taught = _document(tmp_path, "birinchi.pdf")
    tayyor.remember(STAMP, taught, Spot(1, 0.5, 0.8))

    tayyor.forget(STAMP)

    assert STAMP not in tayyor.anchors()


# ------------------------------------------------------------- қўйиш
def _data() -> UniversalData:
    return UniversalData(surname="ЗАРИФОВ", name="НОДИР",
                         patronymic="БАХОДИРОВИЧ")


def test_the_name_really_lands_on_the_paper(tmp_path) -> None:
    source = _document(tmp_path, "hujjat.pdf")
    out = tmp_path / "tayyor.pdf"

    tayyor.apply(source, _data(), {tayyor.FIO: Spot(1, 0.25, 0.82)}, out)

    with fitz.open(out) as doc:
        text = " ".join(doc[0].get_text().split()).replace("\xa0", " ")
    assert "ЗАРИФОВ НОДИР БАХОДИРОВИЧ" in text


def test_the_stamp_lands_on_the_page_it_was_given(tmp_path) -> None:
    source = _document(tmp_path, "hujjat.pdf", pages=2)
    tayyor.set_picture(STAMP, _png(tmp_path, "pechat.png"), "БИРИНЧИ")
    out = tmp_path / "tayyor.pdf"

    tayyor.apply(source, _data(), {STAMP: Spot(2, 0.5, 0.6)}, out)

    with fitz.open(out) as doc:
        assert doc[1].get_images(), "печать 2-варақда йўқ"
        assert not doc[0].get_images(), "печать нотўғри варақда"


def test_a_stamp_without_its_picture_is_refused(tmp_path) -> None:
    """Жойи бор, расми йўқ — жимгина бўш ҳужжат бермайди."""
    source = _document(tmp_path, "hujjat.pdf")

    with pytest.raises(ValidationError, match="танланмаган"):
        tayyor.apply(source, _data(), {STAMP: Spot(1, 0.5, 0.6)},
                     tmp_path / "x.pdf")


def test_putting_nothing_anywhere_is_refused(tmp_path) -> None:
    source = _document(tmp_path, "hujjat.pdf")

    with pytest.raises(ValidationError):
        tayyor.apply(source, _data(), {}, tmp_path / "x.pdf")


def test_the_original_document_is_not_touched(tmp_path) -> None:
    """Ишчининг ҳужжати ўзгармайди — натижа ЯНГИ файл."""
    source = _document(tmp_path, "hujjat.pdf")
    before = source.read_bytes()

    tayyor.apply(source, _data(), {tayyor.FIO: Spot(1, 0.25, 0.82)},
                 tmp_path / "tayyor.pdf")

    assert source.read_bytes() == before


# ------------------------------------------------- имзо ФИО дан кейин
def test_the_signature_stands_after_the_name(tmp_path) -> None:
    style = tayyor.styles()
    fio = tayyor._field(tayyor.FIO, Spot(1, 0.2, 0.8), style[tayyor.FIO])
    page = fitz.Rect(0, 0, 595, 842)

    after = tayyor.signature_after(fio, "ЗАРИФОВ НОДИР", style[SIGNATURE],
                                   page)

    assert after.key == SIGNATURE
    assert after.x > fio.x
    assert after.page == fio.page


def test_a_longer_name_pushes_the_signature_further(tmp_path) -> None:
    style = tayyor.styles()
    fio = tayyor._field(tayyor.FIO, Spot(1, 0.2, 0.8), style[tayyor.FIO])
    page = fitz.Rect(0, 0, 595, 842)

    short = tayyor.signature_after(fio, "ЛИ", style[SIGNATURE], page)
    long = tayyor.signature_after(
        fio, "АБДУРАХМОНОВ БАХТИЁРЖОН", style[SIGNATURE], page)

    assert long.x > short.x


# ------------------------------------------------------------- услуб
def test_the_chosen_colour_and_size_are_remembered() -> None:
    chosen = dict(tayyor.styles())
    chosen[tayyor.FIO] = tayyor.Style(size=0.02, colour=(0.0, 0.0, 0.8),
                                      font="Arial", bold=True)

    tayyor.save_styles(chosen)
    again = tayyor.styles()

    assert again[tayyor.FIO].colour == (0.0, 0.0, 0.8)
    assert again[tayyor.FIO].size == pytest.approx(0.02)
    assert again[tayyor.FIO].bold is True


def test_the_default_sizes_are_shares_of_the_page_not_points() -> None:
    """Рендерер `size * варақ бўйи` деб ўқийди — пункт ёзилса ҳарф
    варақдан юз баравар катта бўлиб кетарди."""
    for what, size in tayyor.DEFAULT_SIZE.items():
        assert 0.0 < size < 0.5, what


# --------------------------------------------- оператор танлаган сиёҳ
def test_the_pen_colour_the_office_chose_is_the_default() -> None:
    """ФИО ва имзо қуюқ кўк (#160896) — оператор шуни айтди."""
    chosen = tayyor.styles()

    assert chosen[tayyor.FIO].colour == tayyor.PEN
    assert chosen[SIGNATURE].colour == tayyor.PEN
    assert "#%02X%02X%02X" % tuple(
        round(c * 255) for c in tayyor.PEN) == "#160896"


def test_the_name_is_written_in_the_handwriting_face() -> None:
    assert tayyor.styles()[tayyor.FIO].font == "Eskal Font4You"


def test_the_stamp_keeps_its_own_colours() -> None:
    """Печать расми қандай бўлса шундай босилади — унга ранг берилмайди."""
    assert tayyor.styles()[STAMP].colour == (0.0, 0.0, 0.0)


def test_a_black_signature_becomes_the_chosen_ink(tmp_path) -> None:
    from io import BytesIO

    from PIL import Image

    sheet = Image.new("RGB", (40, 20), (255, 255, 255))   # оқ фон
    for x in range(5, 35):
        sheet.putpixel((x, 10), (0, 0, 0))                # қора чизиқ
    raw = BytesIO()
    sheet.save(raw, format="PNG")

    out = tayyor.inked(raw.getvalue(), tayyor.PEN)

    with Image.open(BytesIO(out)) as made:
        assert made.mode == "RGBA"
        assert made.getpixel((0, 0))[3] == 0, "оқ фон шаффоф бўлмади"
        r, g, b, alpha = made.getpixel((20, 10))
        assert (r, g, b) == tuple(round(c * 255) for c in tayyor.PEN)
        assert alpha > 200, "сиёҳ йўқолиб қолди"


def test_the_signature_on_the_paper_is_not_the_raw_picture(tmp_path) -> None:
    """Бўяш ҳақиқатан қўлланади — созлама ёлғон бўлиб қолмасин."""
    source = _document(tmp_path, "hujjat.pdf")
    tayyor.set_picture(SIGNATURE, _png(tmp_path, "imzo.png", (0, 0, 0)),
                       "БИРИНЧИ")
    out = tmp_path / "tayyor.pdf"

    tayyor.apply(source, _data(), {SIGNATURE: Spot(1, 0.4, 0.8)}, out)

    with fitz.open(out) as doc:
        images = doc[0].get_images()
        assert images
        put = doc.extract_image(images[0][0])["image"]
    assert put != tayyor.picture_of(SIGNATURE).read_bytes()


def test_the_signature_can_follow_the_name_on_the_line(tmp_path) -> None:
    """Оператор сўраганича: ФИО тугаган ердан битта пробел кейин."""
    source = _document(tmp_path, "hujjat.pdf")
    fio = Spot(1, 0.20, 0.83)

    after = tayyor.after_name(source, fio, "ЗАРИФОВ НОДИР БАХОДИРОВИЧ")

    assert after.page == fio.page
    assert after.y == pytest.approx(fio.y)
    assert after.x > fio.x


# -------------------------------------------- бир неча фирма, бир неча печать
def test_each_firm_keeps_its_own_stamp(tmp_path) -> None:
    """Идорада 2-3 фирма бор, ҳар бирининг ўз печати."""
    tayyor.set_picture(STAMP, _png(tmp_path, "a.png", (255, 0, 0)), "ФИРМА А")
    tayyor.set_picture(STAMP, _png(tmp_path, "b.png", (0, 0, 255)), "ФИРМА Б")

    assert tayyor.picture_names(STAMP) == ["ФИРМА А", "ФИРМА Б"]
    assert tayyor.picture_of(STAMP, "ФИРМА Б").stem == "ФИРМА Б"


def test_one_stamp_needs_no_choosing(tmp_path) -> None:
    """Биттагина бўлса, ҳар ҳужжатда танлаб ўтириш ортиқча иш."""
    tayyor.set_picture(STAMP, _png(tmp_path, "a.png"), "ЯГОНА")

    assert tayyor.picture_of(STAMP) is not None


def test_with_several_stamps_the_choice_must_be_made(tmp_path) -> None:
    """Иккита бўлса — ўзи танламайди. Нотўғри печать ҳужжатни бузади."""
    tayyor.set_picture(STAMP, _png(tmp_path, "a.png"), "ФИРМА А")
    tayyor.set_picture(STAMP, _png(tmp_path, "b.png"), "ФИРМА Б")

    assert tayyor.picture_of(STAMP) is None


def test_the_chosen_firms_stamp_is_the_one_that_lands(tmp_path) -> None:
    tayyor.set_picture(STAMP, _png(tmp_path, "a.png", (255, 0, 0)), "ФИРМА А")
    tayyor.set_picture(STAMP, _png(tmp_path, "b.png", (0, 255, 0)), "ФИРМА Б")
    source = _document(tmp_path, "hujjat.pdf")
    out = tmp_path / "tayyor.pdf"

    tayyor.apply(source, _data(), {STAMP: Spot(1, 0.5, 0.6)}, out,
                 names={STAMP: "ФИРМА Б"})

    # Байтини таққослаб бўлмайди — ПДФ расмни қайта кодлайди. Рангига
    # қаралади: А қизил, Б яшил.
    from io import BytesIO

    from PIL import Image

    with fitz.open(out) as doc:
        put = doc.extract_image(doc[0].get_images()[0][0])["image"]
    with Image.open(BytesIO(put)) as made:
        red, green, blue = made.convert("RGB").getpixel((10, 10))
    assert green > 200 and red < 80, "бошқа фирманинг печати тушди"


def test_a_stamp_can_be_removed_by_name(tmp_path) -> None:
    tayyor.set_picture(STAMP, _png(tmp_path, "a.png"), "ФИРМА А")

    tayyor.clear_picture(STAMP, "ФИРМА А")

    assert tayyor.picture_names(STAMP) == []


# ------------------------------------------------------------- бланкалар
def test_a_blank_keeps_its_front_and_its_back(tmp_path) -> None:
    tayyor.set_blank_side("БЛАНКА 1", tayyor.FRONT, _png(tmp_path, "o.png"))
    tayyor.set_blank_side("БЛАНКА 1", tayyor.BACK, _png(tmp_path, "r.png"))

    assert tayyor.blank_names() == ["БЛАНКА 1"]
    sides = tayyor.blank_sides("БЛАНКА 1")
    assert set(sides) == {tayyor.FRONT, tayyor.BACK}


def test_there_may_be_several_blanks(tmp_path) -> None:
    tayyor.set_blank_side("БЛАНКА 1", tayyor.FRONT, _png(tmp_path, "a.png"))
    tayyor.set_blank_side("БЛАНКА 2", tayyor.FRONT, _png(tmp_path, "b.png"))

    assert tayyor.blank_names() == ["БЛАНКА 1", "БЛАНКА 2"]


def test_a_blank_can_be_removed(tmp_path) -> None:
    tayyor.set_blank_side("БЛАНКА 1", tayyor.FRONT, _png(tmp_path, "a.png"))

    tayyor.remove_blank("БЛАНКА 1")

    assert tayyor.blank_names() == []


def test_the_first_page_gets_the_front_and_the_second_the_back(
        tmp_path) -> None:
    """Оператор айтганича: 1-варақ олдига, 2-варақ орқасига."""
    tayyor.set_blank_side("БЛАНКА", tayyor.FRONT,
                          _png(tmp_path, "old.png", (255, 0, 0)))
    tayyor.set_blank_side("БЛАНКА", tayyor.BACK,
                          _png(tmp_path, "orqa.png", (0, 0, 255)))
    source = _document(tmp_path, "hujjat.pdf", pages=2)
    out = tmp_path / "blankada.pdf"

    tayyor.on_blank(source, "БЛАНКА", out)

    with fitz.open(out) as doc:
        assert doc.page_count == 2
        first = doc[0].get_pixmap(dpi=40)
        second = doc[1].get_pixmap(dpi=40)
    assert first.pixel(5, 5)[0] > 200, "1-варақнинг фони қизил бўлмади"
    assert second.pixel(5, 5)[2] > 200, "2-варақнинг фони кўк бўлмади"


def test_what_the_document_says_survives_the_blank(tmp_path) -> None:
    """Бланка остига тушади, ҳужжатнинг ёзуви эса ўқилиб туради."""
    tayyor.set_blank_side("БЛАНКА", tayyor.FRONT, _png(tmp_path, "old.png"))
    source = _document(tmp_path, "hujjat.pdf")
    out = tmp_path / "blankada.pdf"

    tayyor.on_blank(source, "БЛАНКА", out)

    with fitz.open(out) as doc:
        text = " ".join(doc[0].get_text().split()).replace("\xa0", " ")
    assert "Подпись" in text


def test_a_blank_that_was_never_uploaded_is_refused(tmp_path) -> None:
    source = _document(tmp_path, "hujjat.pdf")

    with pytest.raises(ValidationError, match="топилмади"):
        tayyor.on_blank(source, "ЙЎҚ БЛАНКА", tmp_path / "x.pdf")


def test_the_whole_run_can_end_on_the_blank(tmp_path) -> None:
    """Печать, ФИО, имзо қўйилади — ва ҳаммаси бланканинг устида."""
    tayyor.set_blank_side("БЛАНКА", tayyor.FRONT,
                          _png(tmp_path, "old.png", (255, 0, 0)))
    source = _document(tmp_path, "hujjat.pdf")
    out = tmp_path / "tayyor.pdf"

    tayyor.apply(source, _data(), {tayyor.FIO: Spot(1, 0.25, 0.82)}, out,
                 blank="БЛАНКА")

    with fitz.open(out) as doc:
        text = " ".join(doc[0].get_text().split()).replace("\xa0", " ")
        assert doc[0].get_pixmap(dpi=40).pixel(5, 5)[0] > 200
    assert "ЗАРИФОВ НОДИР БАХОДИРОВИЧ" in text


# ----------------------------------------------- сканернинг оқ фони
def test_a_white_background_becomes_see_through(tmp_path) -> None:
    """Акс ҳолда оқ тўртбурчак бланканинг безагини ёпиб қўяди."""
    from io import BytesIO

    from PIL import Image

    sheet = Image.new("RGB", (20, 20), (255, 255, 255))
    sheet.putpixel((10, 10), (10, 10, 10))
    raw = BytesIO()
    sheet.save(raw, format="PNG")

    out = tayyor.see_through(raw.getvalue())

    with Image.open(BytesIO(out)) as made:
        assert made.getpixel((0, 0))[3] == 0, "оқ фон шаффоф бўлмади"
        assert made.getpixel((10, 10))[3] == 255, "ёзув йўқолди"


# ------------------------------------- ҳужжатни бланка ичига жойлаш
def test_the_document_can_be_made_smaller_inside_the_blank(tmp_path) -> None:
    """Бланкада юқорида идора номи бор — ҳужжат ўртага сиғиши керак."""
    tayyor.set_blank_side("БЛАНКА", tayyor.FRONT,
                          _png(tmp_path, "old.png", (255, 0, 0)))
    source = _document(tmp_path, "hujjat.pdf")
    out = tmp_path / "blankada.pdf"

    tayyor.on_blank(source, "БЛАНКА", out, where=(0.1, 0.2, 0.6))

    with fitz.open(out) as doc:
        page = doc[0]
        # юқориги чекка — фақат бланка кўриниб турибди
        assert page.get_pixmap(dpi=50).pixel(5, 5)[0] > 200
        # ҳужжатнинг ёзуви варақнинг ўртасида қолган
        words = page.get_text("words")
        height = page.rect.height
    assert words, "ҳужжат умуман тушмади"
    assert min(w[1] for w in words) / height > 0.2, "ҳужжат юқорига чиқди"


def test_without_a_placing_the_document_fills_the_sheet(tmp_path) -> None:
    """Айтилмаса — аввалгидек бутун варақ."""
    tayyor.set_blank_side("БЛАНКА", tayyor.FRONT, _png(tmp_path, "old.png"))
    source = _document(tmp_path, "hujjat.pdf")
    out = tmp_path / "blankada.pdf"

    tayyor.on_blank(source, "БЛАНКА", out)

    with fitz.open(out) as doc:
        words = doc[0].get_text("words")
        top = min(w[1] for w in words) / doc[0].rect.height
        assert words
    assert top < 0.9


def test_where_the_document_sat_is_remembered(tmp_path) -> None:
    assert tayyor.doc_place("БЛАНКА") == tayyor.WHOLE_PAGE

    tayyor.save_doc_place("БЛАНКА", (0.1, 0.25, 0.5))

    assert tayyor.doc_place("БЛАНКА") == (0.1, 0.25, 0.5)


def test_each_blank_remembers_its_own_placing(tmp_path) -> None:
    tayyor.save_doc_place("БИРИНЧИ", (0.1, 0.2, 0.5))
    tayyor.save_doc_place("ИККИНЧИ", (0.0, 0.0, 1.0))

    assert tayyor.doc_place("БИРИНЧИ") == (0.1, 0.2, 0.5)
    assert tayyor.doc_place("ИККИНЧИ") == (0.0, 0.0, 1.0)


def test_the_pages_to_arrange_on_come_from_the_blank(tmp_path) -> None:
    """Иккита варақ — биринчиси олди, иккинчиси орқаси."""
    tayyor.set_blank_side("БЛАНКА", tayyor.FRONT,
                          _png(tmp_path, "old.png", (255, 0, 0)))
    tayyor.set_blank_side("БЛАНКА", tayyor.BACK,
                          _png(tmp_path, "orqa.png", (0, 0, 255)))

    sheets = tayyor.blank_pages("БЛАНКА", 2)

    assert len(sheets) == 2
    assert sheets[0] != sheets[1]


def test_the_document_can_be_shown_before_it_is_saved(tmp_path) -> None:
    """Жойлаш ойнаси ҳужжатни сақланмасдан туриб кўрсатади."""
    source = _document(tmp_path, "hujjat.pdf")

    stamped = tayyor.stamp_only(source, _data(),
                                {tayyor.FIO: Spot(1, 0.2, 0.8)})
    sheets = tayyor.stamped_pages(stamped)

    assert stamped.startswith(b"%PDF")
    assert len(sheets) == 1 and sheets[0].startswith(b"\x89PNG")
