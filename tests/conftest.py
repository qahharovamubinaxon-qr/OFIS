"""Тестлар операторнинг ҲАҚИҚИЙ маълумотларига асло тегмасин.

``paths.data_dir()`` Windows'да ``LOCALAPPDATA`` ни ўқийди, Linux'да эса
``XDG_DATA_HOME`` ни. Тестлар фақат иккинчисини ўрнатарди — шунинг учун
Windows'да улар ҳақиқий ``%LOCALAPPDATA%\\OFIS`` га, яъни операторнинг
базаси, бланкалари ва архиви турган жойга ёзиб юборган: хостеллар
рўйхатида «ХОСТЕЛ ЛУЖСКАЯ 10», «ХОСТЕЛ НЕВСКИЙ 5» каби тест манзиллари
пайдо бўлган, иккинчи марта ишга туширилганда эса тестлар «Internal code
already exists» деб йиқилган.

Шу ердаги фикстура ҳар бир тест учун иккала муҳит ўзгарувчисини ҳам
вақтинчалик папкага буради. Бу бутун тест тўпламига тегишли, шунинг учун
``tests/`` нинг илдизида туради.

Иккита нарсага эътибор берилган, чунки тўпламда 2000 дан ортиқ тест бор:

* папка ОЛДИНДАН яратилмайди — йўлнинг ўзи берилади, керак бўлса
  ``data_dir()`` ўзи яратади. Маълумот папкасига тегмайдиган тест
  ортидан бўш папка қолдирмайди;
* тест тугаши билан ўз папкаси ўчирилади. Акс ҳолда битта юришда
  мингларча папка тўпланиб, диск тўлиб қоларди (ПДФ ва бланкалар оғир).
"""

from __future__ import annotations

import shutil
from itertools import count

import pytest

from src.config import paths

_serial = count()


@pytest.fixture(autouse=True)
def _never_the_real_data_dir(monkeypatch, tmp_path_factory):
    """Ҳар тест ўз вақтинчалик `data_dir()` си билан ишлайди."""
    sandbox = tmp_path_factory.getbasetemp() / "ofis-data" / f"t{next(_serial)}"
    monkeypatch.setenv("LOCALAPPDATA", str(sandbox))
    monkeypatch.setenv("XDG_DATA_HOME", str(sandbox))
    paths.data_dir.cache_clear()
    try:
        yield
    finally:
        paths.data_dir.cache_clear()
        shutil.rmtree(sandbox, ignore_errors=True)
