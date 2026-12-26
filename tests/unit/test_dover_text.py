"""ДОВЕРЕННОСТЬ матни: нима ёзилади ва нима ЁЗИЛМАЙДИ.

Оператор учта нарсани айтди:

* исм-шариф ва паспортни берган орган паспортдаги ёзувича қолиб кетарди —
  «выдан OSHB dar …», «ZARIFOV NODIR». Нотариал акт рус тилида
  бўлади, демак дастурнинг умумий рус қоидалари бу бўлимга ҳам тегишли;
* прописка паспортда (ЎЗБ, ТЖК, КГЗ) умуман йўқ, ИИ эса «зарегистрирован:
  ________» деб бўш жой қолдирарди. Бўш жой — актдаги тешик, нотариус уни
  қайтаради. Адрес берилсагина ёзилсин;
* код подразделения фақат РФ паспортида бор. Бошқасида — ёзилмасин.

Кўрсатма — ярим ҳимоя: ИИ уни баъзан унутади. Шунинг учун матн сақланишдан
олдин тозаланади, ва шу иккови ҳам текширилади.
"""

from __future__ import annotations

import pytest

from src.services.dover_service import _SYSTEM, without_empty_clauses


# ------------------------------------------------------------- кўрсатма
@pytest.mark.parametrize("must", [
    "O'G'LI→УГЛИ",          # ўзбек лотинидан
    "Ҷ/ҷ→ДЖ/дж",            # тожик кирилидан
    "FB2254876",            # рақам таржима қилинмайди
    "ТАДЖИКИСТАН",
])
def test_the_deed_carries_the_programs_russian_rules(must) -> None:
    """Бир одам бир хил ёзилсин — патентда ҳам, доверенностьда ҳам."""
    assert must in _SYSTEM, must


def test_the_deed_is_told_the_authority_name_is_written_in_russian() -> None:
    """Чет тилидаги орган номи эмас — рус ҳарфлари билан."""
    assert "ОРГАНА пиши РУССКИМИ БУКВАМИ" in _SYSTEM


@pytest.mark.parametrize("must", [
    "ЧЕГО В ДОКУМЕНТАХ НЕТ — ТОГО НЕ ПИШИ",
    "АДРЕС РЕГИСТРАЦИИ",
    "КОД ПОДРАЗДЕЛЕНИЯ",
])
def test_the_deed_is_forbidden_to_invent_a_blank(must) -> None:
    assert must in _SYSTEM, must


def test_the_deed_may_still_write_an_address_the_operator_gave() -> None:
    """Адрес берилса — ёзилсин. Ман қилинган нарса бўш жой, адрес эмас."""
    assert "назван оператором" in _SYSTEM


# ------------------------------------------------------------- тозалаш
def test_an_empty_registration_clause_is_dropped() -> None:
    line = ("Я, гражданин Зарифов Нодир, 25 февраля 1996 года рождения, "
            "паспорт 900112233, зарегистрирован по адресу: ________, "
            "выдан ОВД 16 июля 2024 года.")

    out = without_empty_clauses(line)

    assert "зарегистрирован" not in out
    assert "паспорт 900112233" in out
    assert "выдан ОВД 16 июля 2024 года." in out


def test_an_empty_subdivision_code_is_dropped() -> None:
    line = "Паспорт 900112233, код подразделения: ______, выдан ОВД."

    out = without_empty_clauses(line)

    assert "подразделения" not in out
    assert "Паспорт 900112233" in out


def test_a_whole_line_that_is_only_a_hole_goes() -> None:
    text = ("Я, гражданин Тошматов Жасур.\n"
            "Зарегистрирован по адресу: ______________\n"
            "Настоящая доверенность выдана сроком на один год.")

    out = without_empty_clauses(text)

    assert "Зарегистрирован" not in out
    assert out.splitlines() == [
        "Я, гражданин Тошматов Жасур.",
        "Настоящая доверенность выдана сроком на один год.",
    ]


def test_the_signature_line_is_a_real_blank_and_stays() -> None:
    """Одам ўша ерга қўл қўяди — у тешик эмас."""
    text = "Подпись: ______________________________________"

    assert without_empty_clauses(text) == text


def test_an_address_that_was_given_is_kept() -> None:
    """Оператор адресни берса, бўлак сақланади."""
    line = ("Я, гражданин Тошматов Жасур, зарегистрирован по адресу: "
            "город Москва, улица Ленина, дом 5, паспорт FB2254876.")

    out = without_empty_clauses(line)

    assert "город Москва, улица Ленина, дом 5" in out
    assert "зарегистрирован по адресу" in out


def test_a_clean_document_is_not_touched() -> None:
    text = ("ДОВЕРЕННОСТЬ\n"
            "Город Москва.\n"
            "Двадцать шестое декабря две тысячи двадцать шестого года.\n"
            "Я, гражданин Республики Таджикистан Зарифов Нодир Баходирович, "
            "паспорт 900112233, выдан ОВД города Навои 16 июля 2024 года.")

    assert without_empty_clauses(text) == text


def test_the_number_is_never_spaced_away_from_its_full_stop() -> None:
    """Бўлак олиб ташлангач «паспорт 12345 .» бўлиб қолмасин."""
    out = without_empty_clauses("Паспорт 12345, код подразделения ___ .")

    assert out == "Паспорт 12345."


def test_a_hole_said_in_words_goes_too() -> None:
    """«зарегистрирован: не указан» ҳам ёзувдир — у ҳам ташланади."""
    line = ("Я, гражданин Тошматов Жасур, паспорт 900112233, "
            "зарегистрирован по адресу: не указан, выдан ОВД города Навои.")

    out = without_empty_clauses(line)

    assert "зарегистрирован" not in out
    assert "выдан ОВД города Навои." in out


def test_the_code_said_to_be_absent_goes_too() -> None:
    out = without_empty_clauses(
        "Паспорт 900112233, код подразделения: отсутствует.")

    assert "подразделения" not in out
    assert out == "Паспорт 900112233."
