"""MRZ check-digit validation — ICAO 9303 specimens and real office cases."""

from __future__ import annotations

from datetime import date

from src.domain.mrz_check import as_text, check, detect, normalize

TODAY = date(2026, 11, 25)

# ICAO 9303 part 4 specimen passport (TD3) — every digit correct
TD3_OK = ("P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<\n"
          "L898902C36UTO7408122F1204159ZE184226B<<<<<10")
# ICAO 9303 part 5 specimen ID card (TD1)
TD1_OK = ("I<UTOD231458907<<<<<<<<<<<<<<<\n"
          "7408122F1204159UTO<<<<<<<<<<<6\n"
          "ERIKSSON<<ANNA<MARIA<<<<<<<<<<")
# ICAO 9303 part 7 specimen visa (MRV-B)
MRVB_OK = ("V<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<\n"
           "L8988901C4XXX4009078F9612109<<<<<<<<")

# Polish D visas, in the shape the office is handed them. The people are
# invented and the numbers made up — only the ARITHMETIC is real, because
# that is all these tests are about. A worker's visa number and date of
# birth have no business living in a repository's history.
VISA_ZAMONOV = ("VDPOLZAMONOV<<BEKZOD<<<<<<<<<<<<<<<<\n"
                "2000000016UZB9001013M3012316<M<<0317")
VISA_TOSHEV = ("VDPOLTOSHEV<<AZIZ<<<<<<<<<<<<<<<<<<<\n"
               "2000000029UZB8805157M2906302<M<<0317")


def _bad(report) -> dict[str, tuple[str, str]]:
    return {c.label: (c.printed, c.expected) for c in report.failed}


def test_icao_passport_specimen_passes() -> None:
    r = check(TD3_OK, TODAY)
    assert r.kind == "TD3" and r.readable
    assert r.ok, _bad(r)
    assert r.surname == "ERIKSSON" and r.given_names == "ANNA MARIA"
    assert r.number == "L898902C3"
    assert r.birth == date(1974, 8, 12) and r.sex == "F"


def test_icao_id_card_specimen_passes() -> None:
    r = check(TD1_OK, TODAY)
    assert r.kind == "TD1" and r.ok, _bad(r)
    assert r.number == "D23145890"


def test_icao_visa_specimen_passes() -> None:
    r = check(MRVB_OK, TODAY)
    assert r.kind == "MRV-B" and r.ok, _bad(r)
    assert len(r.checks) == 3      # a visa carries no composite digit


def test_ghafurov_visa_fails_number_and_birth() -> None:
    r = check(VISA_ZAMONOV, TODAY)
    assert r.kind == "MRV-B" and not r.ok
    assert _bad(r) == {"Ҳужжат рақами": ("6", "5"),
                       "Туғилган сана": ("3", "1")}
    assert r.birth == date(1990, 1, 1)
    assert r.expiry == date(2030, 12, 31)


def test_rustami_visa_fails_number_and_birth() -> None:
    r = check(VISA_TOSHEV, TODAY)
    assert not r.ok
    assert _bad(r) == {"Ҳужжат рақами": ("9", "6"),
                       "Туғилган сана": ("7", "3")}
    assert r.surname == "TOSHEV" and r.given_names == "AZIZ"
    assert r.birth == date(1988, 5, 15)


def test_spaces_cyrillic_lookalikes_and_case_are_cleaned() -> None:
    messy = VISA_TOSHEV.lower().replace("<", " < ").replace("UZB".lower(), "uzв")
    lines = normalize(messy)
    assert lines == VISA_TOSHEV.split("\n")


def test_wrong_length_is_reported_not_raised() -> None:
    r = check("P<UZBSHORT\n123", TODAY)
    assert not r.readable and not r.ok
    assert "аниқланмади" in r.problems[0]


def test_forbidden_characters_are_reported() -> None:
    r = check(VISA_TOSHEV.replace("AZIZ", "AZ-Z"), TODAY)
    assert not r.readable
    assert "-" in r.problems[0]


def test_expired_document_is_noted() -> None:
    r = check(TD3_OK, TODAY)
    assert any("муддати ўтган" in n for n in r.notes)


def test_detect_layouts() -> None:
    assert detect(["V" + "<" * 43, "1" * 44]) == "MRV-A"
    assert detect(["P" + "<" * 43, "1" * 44]) == "TD3"
    assert detect(["I" + "<" * 35, "1" * 36]) == "TD2"
    assert detect(["x"]) == ""


def test_report_text_names_each_failure() -> None:
    text = as_text(check(VISA_ZAMONOV, TODAY))
    assert text.startswith("❌ МРЗда хато: 2 та")
    assert "Ҳужжат рақами — МРЗда 6, тўғриси 5" in text
    assert "✅ Амал қилиш муддати" in text
    assert as_text(check(TD3_OK, TODAY)).startswith("✅")


# ---------------------------------------------------------------------
# Тўлдирувчи «<» лар — OCR энг кўп шу ерда адашади
#
# Офис Польша D визасини ташлади, дастур эса рад этди: «қаторлар
# узунлиги 41, 36». Ҳолбуки МРЗнинг ўзи бенуқсон эди — учала назорат
# рақами жойида. Фарқ фақат охиридаги тўлдирувчи белгиларда: улар
# ҳеч нарса ташимайди, ўқувчи эса уларни доим нотўғри санайди.
_L2 = "2000000037UZB9503124M2804017<M<<0317"


def _visa_with_padding(fillers: int) -> str:
    return ("VDPOLARTIKOV<<SARDOR" + "<" * fillers + "\n" + _L2)


def test_the_visa_the_office_was_refused_is_read() -> None:
    """Айнан ўша виза — биринчи қатори 41 белги бўлиб ўқилган."""
    report = check(_visa_with_padding(21), today=TODAY)   # 20 + 21 = 41
    assert report.kind == "MRV-B"
    assert report.ok, [c.label for c in report.failed]
    assert report.surname == "ARTIKOV"
    assert report.given_names == "SARDOR"
    assert report.number == "200000003"
    assert report.nationality == "UZB"
    assert report.birth == date(1995, 3, 12)
    assert report.expiry == date(2028, 4, 1)


def test_extra_filler_is_never_hidden() -> None:
    """Тўғриланди — лекин жимгина эмас: операторга айтилади."""
    report = check(_visa_with_padding(21), today=TODAY)
    assert any("41" in n and "36" in n for n in report.notes), report.notes


def test_a_few_missing_fillers_are_added() -> None:
    report = check(_visa_with_padding(12), today=TODAY)   # 33 — учта кам
    assert report.ok
    assert any("тўлдирилди" in n for n in report.notes)


def test_a_line_short_of_real_data_is_not_invented() -> None:
    """Ўн иккита белги етишмаса — бу тўлдирувчи эмас, ўқилмаган МРЗ."""
    report = check("VDPOLARTIKOV<<SARDOR\n" + _L2, today=TODAY)
    assert not report.readable


def test_real_characters_past_the_width_are_not_cut() -> None:
    """Ортиқчаси «<» бўлмаса — кесиб ташлаш мумкин эмас, бу маълумот."""
    report = check("VDPOLARTIKOV<<SARDOR<<<<<<<<<<<<<<<XX\n" + _L2,
                   today=TODAY)
    assert not report.readable


def test_a_genuine_wrong_digit_still_fails() -> None:
    """Тўлдирувчига ён бериш назорат рақамига ён бериш эмас."""
    broken = _L2[:9] + "1" + _L2[10:]   # 2 → 7
    report = check("VDPOLARTIKOV<<SARDOR" + "<" * 21 + "\n" + broken,
                   today=TODAY)
    assert report.kind == "MRV-B"
    assert not report.ok
    assert [c.label for c in report.failed] == ["Ҳужжат рақами"]


# --------------------------------------------------- ҳисобни кўрсатиш
def test_the_arithmetic_is_shown_so_it_can_be_redone_by_hand() -> None:
    report = check(_visa_with_padding(21), today=TODAY)
    number = next(c for c in report.checks if c.label == "Ҳужжат рақами")
    assert number.value == "200000003"
    assert number.total == 2 * 7 + 3 * 1      # = 17
    assert number.expected == "7"

    birth = next(c for c in report.checks if c.label == "Туғилган сана")
    assert (birth.value, birth.total, birth.expected) == ("950312", 104, "4")


def test_a_failure_prints_the_sum() -> None:
    broken = _L2[:9] + "1" + _L2[10:]
    said = as_text(check("VDPOLARTIKOV<<SARDOR" + "<" * 21 + "\n" + broken,
                         today=TODAY))
    assert "7-3-1" in said and "17" in said


# ------------------------------------------------------ бошқа хатолар
def test_an_expired_document_is_said_so() -> None:
    old_visa = ("VDPOLARTIKOV<<SARDOR" + "<" * 13 + "\n"
                + _L2)
    report = check(old_visa, today=date(2030, 1, 1))
    assert any("муддати ўтган" in n for n in report.notes)


def test_a_bad_sex_letter_is_said_so() -> None:
    line2 = _L2[:20] + "X" + _L2[21:]
    report = check("VDPOLARTIKOV<<SARDOR" + "<" * 13 + "\n" + line2,
                   today=TODAY)
    assert any("Жинси" in n for n in report.notes)
