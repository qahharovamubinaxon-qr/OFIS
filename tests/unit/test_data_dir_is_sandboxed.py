"""Тест операторнинг ҳақиқий папкасига ёзмаслигининг кафолати.

Бу қоида бир марта бузилган эди — ва натижада операторнинг хостеллар
рўйхатида сохта «ХОСТЕЛ ЛУЖСКАЯ 10» пайдо бўлган, базасига эса тест
ёзувлари тушган. Шу текширув ўша хатони қайтиб келишига йўл қўймайди.
"""

from __future__ import annotations

from pathlib import Path

from src.config import paths


def test_the_data_dir_is_a_temporary_one(tmp_path_factory) -> None:
    """`data_dir()` pytest нинг вақтинчалик папкаси ичида бўлсин."""
    sandbox_root = Path(tmp_path_factory.getbasetemp()).resolve().parent

    here = paths.data_dir().resolve()

    assert sandbox_root in here.parents, (
        f"тест ҳақиқий папкага ёзмоқчи: {here}")


def test_the_templates_and_archive_follow_it() -> None:
    """Бланкалар ва архив ҳам ўша вақтинчалик папка ичида."""
    root = paths.data_dir().resolve()

    for folder in (paths.user_templates_dir(), paths.archive_dir(),
                   paths.logs_dir()):
        assert root in folder.resolve().parents or folder.resolve() == root, \
            f"{folder} — маълумот папкасидан ташқарида"
