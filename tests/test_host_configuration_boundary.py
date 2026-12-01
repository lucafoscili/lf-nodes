"""The CPU suite runs on its own configuration, never the machine's.

A checkout's ``.env`` names a workstation's run gate, extra workflow roots and secrets: read into the suite, a
gate holds every submission test's run, and another project's workflows load in the registry the tests scan.
"""

import os


def test_the_suite_reads_no_dotenv(tmp_path, monkeypatch) -> None:
    from modules.utils.env import maybe_load_dotenv

    monkeypatch.delenv("LF_DOTENV_PROBE", raising=False)
    (tmp_path / ".env").write_text("LF_DOTENV_PROBE=read\n", encoding="utf-8")

    maybe_load_dotenv(tmp_path / ".env")

    assert "LF_DOTENV_PROBE" not in os.environ
