"""ПАСПОРТ PDF: паспорт расмидан текис А4 ПДФ.

Текширилади: ПДФ ҳақиқатан чиқадими, А4 альбом бўладими, карта билан
иккови ҳам тушадими, мавжуд файл устидан ёзилмайдими, ва хато бўлганда
дастур йиқилмай одам тушунадиган жавоб берадими.

Ишлов бериш модулининг ўзи (`passport_pdf.py`) тайёр ҳолда берилган ва
ўзгартирилмайди — бу ерда унинг атрофидаги иш синалади.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("cv2")
pytest.importorskip("pypdfium2")

from src.services.passport_pdf_jobs import (  # noqa: E402
    Person,
    cross_check,
    make_all,
    make_one,
)


def _sheet(path: Path, wide: int = 900, tall: int = 620,
           ink: int = 40) -> Path:
    """Оқ фон устидаги тўғри тўртбурчак «ҳужжат» — скан каби."""
    import numpy as np
    from PIL import Image

    page = np.full((tall + 160, wide + 160, 3), 255, np.uint8)
    page[80:80 + tall, 80:80 + wide] = ink
    # ичида бир оз «ёзув» бўлсин, бўш майдон деб кесилиб кетмасин
    page[160:200, 160:160 + wide // 2] = 255
    Image.fromarray(page).save(path)
    return path


def _pdf_page(path: Path):
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(path)
    try:
        return doc[0].get_size()
    finally:
        doc.close()


# ------------------------------------------------------------ ясаш
def test_a_passport_photo_becomes_a_pdf(tmp_path) -> None:
    person = Person(passport=_sheet(tmp_path / "pasport.jpg"), name="ХАСАНОВ_ЖАСУР")

    made = make_one(person, folder=tmp_path / "out")

    assert made.ok, made.error
    assert made.pdf.suffix == ".pdf"
    assert made.pdf.stem == "ХАСАНОВ_ЖАСУР"


def test_the_page_is_a4_landscape(tmp_path) -> None:
    """A4 альбом: эни бўйидан катта, 300 dpi да 3508x2480."""
    made = make_one(Person(passport=_sheet(tmp_path / "p.jpg")),
                    folder=tmp_path / "out")

    wide, tall = _pdf_page(made.pdf)

    assert wide > tall
    assert wide / tall == pytest.approx(3508 / 2480, abs=0.02)


def test_a_card_goes_beside_the_passport(tmp_path) -> None:
    """Карта билан: паспорт чапда, карта ўнгда — иккови ҳам қоғозда."""
    import numpy as np
    import pypdfium2 as pdfium

    person = Person(passport=_sheet(tmp_path / "p.jpg"),
                    card=_sheet(tmp_path / "k.jpg", 820, 520, ink=70))

    made = make_one(person, folder=tmp_path / "out")
    assert made.ok, made.error

    doc = pdfium.PdfDocument(made.pdf)
    try:
        sheet = np.array(doc[0].render(scale=0.25).to_pil().convert("L"))
    finally:
        doc.close()
    half = sheet.shape[1] // 2
    assert (sheet[:, :half] < 200).any(), "чап томон бўш қолди"
    assert (sheet[:, half:] < 200).any(), "ўнг томон бўш қолди"


def test_without_a_card_the_passport_sits_in_the_middle(tmp_path) -> None:
    import numpy as np
    import pypdfium2 as pdfium

    made = make_one(Person(passport=_sheet(tmp_path / "p.jpg")),
                    folder=tmp_path / "out")

    doc = pdfium.PdfDocument(made.pdf)
    try:
        sheet = np.array(doc[0].render(scale=0.25).to_pil().convert("L"))
    finally:
        doc.close()
    dark = np.where((sheet < 200).any(axis=0))[0]
    middle = sheet.shape[1] / 2
    assert abs((dark.min() + dark.max()) / 2 - middle) < sheet.shape[1] * 0.06


def test_an_existing_file_is_never_written_over(tmp_path) -> None:
    person = Person(passport=_sheet(tmp_path / "p.jpg"), name="БИР")
    folder = tmp_path / "out"

    first = make_one(person, folder=folder)
    second = make_one(person, folder=folder)

    assert first.pdf != second.pdf
    assert first.pdf.exists() and second.pdf.exists()


# ------------------------------------------------------------ кўп одам
def test_each_person_gets_their_own_pdf(tmp_path) -> None:
    people = [Person(passport=_sheet(tmp_path / f"p{i}.jpg"), name=f"ОДАМ{i}")
              for i in range(3)]

    made = make_all(people, folder=tmp_path / "out")

    assert len(made) == 3
    assert all(m.ok for m in made), [m.error for m in made]
    assert len({m.pdf for m in made}) == 3


def test_one_bad_file_does_not_stop_the_rest(tmp_path) -> None:
    """Бири йиқилса, қолгани тайёрланаверади."""
    people = [Person(passport=_sheet(tmp_path / "ok.jpg"), name="ЯХШИ"),
              Person(passport=tmp_path / "yo-q.jpg", name="ЙЎҚ")]

    made = make_all(people, folder=tmp_path / "out")

    assert made[0].ok
    assert not made[1].ok and "топилмади" in made[1].error


def test_the_steps_are_told_one_by_one(tmp_path) -> None:
    said: list[str] = []
    people = [Person(passport=_sheet(tmp_path / f"p{i}.jpg")) for i in range(2)]

    make_all(people, folder=tmp_path / "out", on_step=said.append)

    assert len(said) == 2 and said[0].startswith("1 / 2")


# ------------------------------------------------------------ хатолар
def test_a_missing_passport_is_said_plainly(tmp_path) -> None:
    made = make_one(Person(passport=tmp_path / "yo-q.jpg"),
                    folder=tmp_path / "out")

    assert not made.ok
    assert "Паспорт" in made.error and made.pdf is None


def test_a_missing_card_is_said_plainly(tmp_path) -> None:
    made = make_one(Person(passport=_sheet(tmp_path / "p.jpg"),
                           card=tmp_path / "yo-q.pdf"),
                    folder=tmp_path / "out")

    assert not made.ok and "Карта" in made.error


# -------------------------------------------- паспорт ва карта солиштируви
class _Reader:
    """ИИ ўрнига — нима қайтариши олдиндан айтилган."""

    def __init__(self, passport, card) -> None:
        self._passport, self._card = passport, card

    def available(self) -> bool:
        return True

    def read_passport(self, _image):
        return self._passport

    def read_named(self, _images, _names):
        return self._card


class _Said:
    def __init__(self, surname, number, born) -> None:
        self.surname, self.number, self.birth_date = surname, number, born


def test_nothing_is_said_when_there_is_no_card(tmp_path) -> None:
    assert cross_check(_Reader(None, {}), tmp_path / "p.jpg", None) == ()


def test_nothing_is_said_without_ai(tmp_path) -> None:
    assert cross_check(None, tmp_path / "p.jpg", tmp_path / "k.jpg") == ()


def test_a_different_surname_is_pointed_out(tmp_path) -> None:
    from datetime import date

    _sheet(tmp_path / "p.jpg")
    _sheet(tmp_path / "k.jpg")
    reader = _Reader(_Said("ХАСАНОВ", "AB1234567", date(1994, 3, 14)),
                     {"Фамилия": "КАРИМОВ", "Номер паспорта": "AB1234567",
                      "Дата рождения": "14.03.1994"})

    said = cross_check(reader, tmp_path / "p.jpg", tmp_path / "k.jpg")

    assert any("Фамилия" in s for s in said)


def test_a_matching_card_says_nothing(tmp_path) -> None:
    from datetime import date

    _sheet(tmp_path / "p.jpg")
    _sheet(tmp_path / "k.jpg")
    reader = _Reader(_Said("ХАСАНОВ", "AB1234567", date(1994, 3, 14)),
                     {"Фамилия": "хасанов", "Номер паспорта": "AB 1234567",
                      "Дата рождения": "14.03.1994"})

    assert cross_check(reader, tmp_path / "p.jpg", tmp_path / "k.jpg") == ()


def test_a_different_birth_date_is_pointed_out(tmp_path) -> None:
    from datetime import date

    _sheet(tmp_path / "p.jpg")
    _sheet(tmp_path / "k.jpg")
    reader = _Reader(_Said("ХАСАНОВ", "AB1234567", date(1994, 3, 14)),
                     {"Фамилия": "ХАСАНОВ", "Номер паспорта": "AB1234567",
                      "Дата рождения": "01.01.1990"})

    said = cross_check(reader, tmp_path / "p.jpg", tmp_path / "k.jpg")

    assert any("сана" in s for s in said)


def test_the_warning_never_changes_the_paper(tmp_path) -> None:
    """Фарқ топилса ҳам ПДФ барибир чиқади — тузатиш операторнинг иши."""
    from datetime import date

    person = Person(passport=_sheet(tmp_path / "p.jpg"),
                    card=_sheet(tmp_path / "k.jpg", 820, 520, ink=70))
    reader = _Reader(_Said("ХАСАНОВ", "AB1234567", date(1994, 3, 14)),
                     {"Фамилия": "КАРИМОВ", "Номер паспорта": "",
                      "Дата рождения": ""})

    made = make_one(person, ocr=reader, folder=tmp_path / "out")

    assert made.ok
    assert made.warnings


# ------------------------------------------------------- ойнанинг ўзи
def test_the_screen_really_makes_a_pdf(tmp_path, monkeypatch) -> None:
    """Тугмани босгандан ПДФ чиққунича — бутун занжир.

    Бу текширув бир хатони дарҳол ушлади: ойна `DropZone.path()` деб
    чақирарди, у эса МЕТОД эмас, хусусият. Бўлим очиларди, тугма эса
    ишламасди — яъни «бўлим очиладими» деган текширув буни кўрмаган
    бўларди.
    """
    pytest.importorskip("PySide6")
    import time

    from PySide6.QtWidgets import QApplication

    from src.ui.views.passport_pdf_view import PassportPdfView

    QApplication.instance() or QApplication([])
    out = tmp_path / "out"
    monkeypatch.setattr("src.services.passport_pdf_jobs.output_dir",
                        lambda: (out.mkdir(parents=True, exist_ok=True), out)[1])

    view = PassportPdfView()
    view._passport._set_path(_sheet(tmp_path / "pasport.jpg"))
    view._card._set_path(_sheet(tmp_path / "karta.jpg", 820, 520, ink=70))
    view._name.setText("ХАСАНОВ_ЖАСУР")
    view._add()
    assert view._list.count() == 1

    view._start()
    for _ in range(900):
        QApplication.processEvents()
        if view._result.count():
            break
        time.sleep(0.05)

    assert view._result.count() == 1
    assert view._result.item(0).text().startswith("✅")
    assert view._made[0].ok and view._made[0].pdf.exists()
    assert view._open.isEnabled()


def test_the_screen_refuses_an_empty_run(tmp_path) -> None:
    """Паспортсиз босилса — жимгина ҳеч нарса қилмасин, айтсин."""
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QMessageBox

    from src.ui.views import passport_pdf_view as screen_module

    QApplication.instance() or QApplication([])
    said: list[str] = []
    screen_module.QMessageBox = type(
        "Quiet", (), {"warning": staticmethod(lambda *a: said.append(a[-1])),
                      "StandardButton": QMessageBox.StandardButton})
    try:
        view = screen_module.PassportPdfView()
        view._start()
    finally:
        screen_module.QMessageBox = QMessageBox

    assert said and "Паспорт" in said[0]
    assert view._result.count() == 0


# ------------------------------------- чегара топилмаганда нима бўлади
def test_a_document_with_no_edge_makes_no_pdf(tmp_path) -> None:
    """Қийшиқ расмни ўзгаришсиз қоғозга чиқариш — ишни қилмаслик.

    Шунинг учун ПДФ умуман ясалмайди: хато айтилади ва «бурчакларни
    ўзингиз белгиланг» деган ҲОЛАТ қайтарилади.
    """
    import numpy as np
    from PIL import Image

    # шовқин: чегараси йўқ, ажратиб бўлмайди
    noise = np.random.default_rng(7).integers(0, 255, (700, 900, 3), dtype=np.uint8)
    path = tmp_path / "shovqin.jpg"
    Image.fromarray(noise).save(path)
    out = tmp_path / "out"

    made = make_one(Person(passport=path), folder=out)

    assert not made.ok
    assert made.needs_corners, "бурчак ойнаси очилмас эди"
    assert made.pdf is None
    assert not list(out.glob("*.pdf")), "қийшиқ расм ПДФ бўлиб чиқиб кетди"


def test_corners_given_by_hand_are_used(tmp_path) -> None:
    """Оператор кўрсатган 4 нуқта билан текисланади."""
    import numpy as np
    from PIL import Image

    noise = np.random.default_rng(7).integers(0, 255, (700, 900, 3), dtype=np.uint8)
    path = tmp_path / "shovqin.jpg"
    Image.fromarray(noise).save(path)

    made = make_one(
        Person(passport=path,
               passport_corners=[[60, 60], [840, 70], [830, 640], [70, 630]]),
        folder=tmp_path / "out")

    assert made.ok, made.error
    assert not made.needs_corners
