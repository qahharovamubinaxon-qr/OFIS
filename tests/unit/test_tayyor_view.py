"""ТАЙЁР ойнаси: «Жойлаш» тугмаси ҳақиқатан ишласин.

Оператор шу тугмани босганда ҳеч нарса бўлмади. Сабаби кўринмас эди:
ойна ҲАР бир нарса учун расм сўрар, ФИО эса расм эмас — хизмат хато
чиқарарди, хато Qt тугмасининг ичида ютилиб кетарди, ва тугма жимгина
ўлик бўлиб турарди.

Шунинг учун бу ерда тугманинг ўзи босилади. «Бўлим очиладими» деган
текширув буни ушламаган эди: ойна очиларди, фақат тугмаси ишламасди.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")


@pytest.fixture
def ready(tmp_path, monkeypatch):
    """Ҳамма нарсаси юкланган ТАЙЁР ойнаси, ва очилмайдиган муҳаррир."""
    import fitz
    from PIL import Image
    from PySide6.QtWidgets import QApplication, QDialog

    from src.pdf.engine import _font_file
    from src.pdf.universal_fields import SIGNATURE, STAMP
    from src.services import tayyor_service as tayyor
    import src.ui.views.tayyor_view as view_module

    QApplication.instance() or QApplication([])

    picture = tmp_path / "p.png"
    Image.new("RGB", (200, 200), (255, 0, 0)).save(picture)
    tayyor.set_picture(STAMP, picture, "ФИРМА А")
    tayyor.set_picture(SIGNATURE, picture, "ФИРМА А")

    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_font(fontname="t", fontfile=str(_font_file("OfisSerif")))
    page.insert_text((70, 690), "Подпись", fontname="t", fontsize=11)
    page.draw_line((150, 700), (400, 700), width=0.8)
    pdf = tmp_path / "hujjat.pdf"
    doc.save(str(pdf))
    doc.close()

    opened: dict = {}

    def _fake_exec(self) -> int:
        opened["items"] = sum(len(v) for v in self._items.values())
        opened["collected"] = dict(self._collected)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(view_module.MultiPageLayoutEditor, "exec", _fake_exec)

    screen = view_module.TayyorView()
    screen._pdf = pdf
    screen._surname.setText("ЗАРИФОВ")
    screen._first.setText("НОДИР")
    return screen, opened, pdf


def test_pressing_arrange_opens_the_editor(ready) -> None:
    """Тугма жимгина ўлик бўлиб қолмасин."""
    screen, opened, _pdf = ready

    screen._place()

    assert opened.get("items") == 3, "муҳаррир умуман очилмади"


def test_every_piece_reaches_the_editor(ready) -> None:
    """Печать, ФИО ва имзо — учаласи ҳам."""
    from src.pdf.universal_fields import SIGNATURE, STAMP
    from src.services import tayyor_service as tayyor

    screen, opened, _pdf = ready

    screen._place()

    assert set(opened["collected"]) == {STAMP, tayyor.FIO, SIGNATURE}


def test_the_places_come_back_even_if_no_page_was_opened(ready) -> None:
    """OK босилганда ҳар нарсанинг жойи қайтади — кўрилмагани ҳам."""
    screen, _opened, _pdf = ready

    screen._place()

    assert len(screen._spots) == 3


def test_asking_for_a_picture_of_the_name_is_not_an_error() -> None:
    """ФИО нинг расми йўқ — бу кутилган ҳол, носозлик эмас."""
    from src.services import tayyor_service as tayyor

    assert tayyor.picture_of(tayyor.FIO) is None
    assert tayyor.picture_of(tayyor.FIO, "ФИРМА А") is None


def test_a_signature_drawn_in_the_program_is_kept(tmp_path) -> None:
    """Оператор имзони расмга айлантириб юрмасин — шу ерда чизади."""
    from src.pdf.universal_fields import SIGNATURE
    from src.services import tayyor_service as tayyor

    tayyor.save_drawn(SIGNATURE, b"\x89PNG\r\n\x1a\n" + b"0" * 32, "ЧИЗИЛГАН")

    assert "ЧИЗИЛГАН" in tayyor.picture_names(SIGNATURE)


def test_an_untouched_pad_is_refused() -> None:
    from src.common.errors import ValidationError
    from src.pdf.universal_fields import SIGNATURE
    from src.services import tayyor_service as tayyor

    with pytest.raises(ValidationError):
        tayyor.save_drawn(SIGNATURE, b"", "ҲЕЧ НАРСА")


# ------------------------------------------- кўп саҳифали муҳаррирнинг ўзи
def _page_png(colour=(255, 255, 255)) -> bytes:
    from io import BytesIO

    from PIL import Image

    raw = BytesIO()
    Image.new("RGB", (120, 170), colour).save(raw, format="PNG")
    return raw.getvalue()


def test_a_picture_keeps_its_picture_when_pages_are_swapped() -> None:
    """Саҳифа алмаштирилганда печать ўз расмисиз қолиб кетарди."""
    from PySide6.QtWidgets import QApplication

    from src.ui.widgets.layout_editor import Item
    from src.ui.widgets.multipage_layout_editor import MultiPageLayoutEditor

    QApplication.instance() or QApplication([])
    ink = _page_png((255, 0, 0))
    stamp = Item(key="stamp", label="Печать", sample="ПЕЧАТЬ", x=0.5,
                 baseline=0.5, size=0.1, image=ink)
    dialog = MultiPageLayoutEditor([_page_png(), _page_png()],
                                   {1: [stamp], 2: []})

    dialog._show(2)
    dialog._show(1)

    assert dialog._canvas.items["stamp"].image == ink


def test_a_page_never_opened_still_gives_its_places() -> None:
    """Печать 2-саҳифада бўлса ва оператор у ерга кирмаса ҳам."""
    from PySide6.QtWidgets import QApplication

    from src.ui.widgets.layout_editor import Item
    from src.ui.widgets.multipage_layout_editor import MultiPageLayoutEditor

    QApplication.instance() or QApplication([])
    here = Item(key="fio", label="ФИО", sample="ФИО", x=0.2, baseline=0.8,
                size=0.013)
    far = Item(key="stamp", label="Печать", sample="ПЕЧАТЬ", x=0.6,
               baseline=0.4, size=0.1)
    dialog = MultiPageLayoutEditor([_page_png(), _page_png()],
                                   {1: [here], 2: [far]})

    places = dialog.result().items        # 2-саҳифа умуман очилмади

    assert set(places) == {"fio", "stamp"}
    assert places["stamp"][0] == pytest.approx(0.6)


def test_a_picture_is_shown_where_it_will_be_printed() -> None:
    """Муҳаррир кўрсатган жой — қоғозга тушадиган жой бўлсин.

    Илгари муҳаррир печатни белги чизиғининг УСТИГА кўрсатар, чизувчи
    эса ОСТИГА қўярди: оператор жойига қўйган печать қоғозда ўз бўйича
    пастга тушиб кетарди.
    """
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QApplication

    from src.ui.widgets.layout_editor import Item, _Canvas

    QApplication.instance() or QApplication([])
    page = QPixmap(400, 800)
    page.fill()
    stamp = Item(key="stamp", label="Печать", sample="ПЕЧАТЬ", x=0.25,
                 baseline=0.50, size=0.10, image=_page_png((255, 0, 0)))
    canvas = _Canvas(page, [stamp], [])

    shown = canvas._rect_of(stamp)

    # чизувчи: top = baseline * бўйи, пасти = top + size * бўйи
    assert shown.top() == pytest.approx(0.50 * 800, abs=1)
    assert shown.height() == pytest.approx(0.10 * 800, abs=1)
