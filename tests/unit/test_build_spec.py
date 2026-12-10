"""EXE га HTTPS учун керакли нарсалар тушганини текшириш.

Офисда бир кун Gemini ҳам, imgbb ҳам ишламай қолди. Логда 48 марта:

    LookupError: unknown encoding: idna

Сабаби: PyInstaller `encodings` папкасини бутунлай қўшади, лекин
ичидагиларнинг импортларини ТАҲЛИЛ ҚИЛМАЙДИ. `encodings/idna.py` эса
биринчи қаторида `stringprep` ва `unicodedata` ни сўрайди — улар
тушмаган. Кодек юкланмаса Python «бундай кодировка йўқ» дейди, ва ҳар
қандай HTTPS мурожаат йиқилади.

Манбадан ишлаганда (bot.bat каби) билинмайди: у ерда бутун stdlib
жойида. Шунинг учун буни фақат йиғилган EXE да сезиш мумкин эди — ва
офис сезди. Бу тест рўйхатдан тушиб қолмаслигини ушлаб туради.
"""

from __future__ import annotations

from pathlib import Path

import pytest

SPEC = Path(__file__).resolve().parents[2] / "build" / "ofis.spec"

#: HTTPS нинг ўзи учун керак — `encodings.idna` ва у сўрайдиган иккита модул.
NEEDED = ("encodings.idna", "stringprep", "unicodedata")


@pytest.fixture(scope="module")
def spec_text() -> str:
    assert SPEC.exists(), f"йиғиш рўйхати топилмади: {SPEC}"
    return SPEC.read_text(encoding="utf-8")


@pytest.mark.parametrize("module", NEEDED)
def test_https_needs_this_in_the_exe(spec_text: str, module: str) -> None:
    assert f'"{module}"' in spec_text, (
        f"«{module}» EXE га қўшилмайди — ундан кейин ҳар қандай HTTPS "
        "мурожаат «unknown encoding: idna» билан йиқилади")


def test_the_idna_codec_really_wants_those_two() -> None:
    """Рўйхат тахминдан эмас — кодекнинг ўзидан.

    Келажакда Python бу модулларни алмаштирса, тест ўзи айтади.
    """
    import encodings.idna
    import inspect

    source = Path(inspect.getfile(encodings.idna)).read_text(encoding="utf-8")
    head = "\n".join(source.splitlines()[:8])
    assert "stringprep" in head and "unicodedata" in head


def test_the_codec_can_be_looked_up_here() -> None:
    """Манбадан ишлаганда ҳам ишласин — EXE билан солиштириш учун таянч."""
    import codecs

    assert codecs.lookup("idna").name == "idna"
    assert "api.imgbb.com".encode("idna").decode() == "api.imgbb.com"
