from __future__ import annotations

import logging
from pathlib import Path

import pytest

from gcscope.diagnostics import LOGGER_NAME, configure_logging, default_log_path, tail_log


def test_logging_redacts_tokens(tmp_path: Path) -> None:
    path = configure_logging(str(tmp_path / "audit.log"), debug=True)
    logging.getLogger(LOGGER_NAME + ".test").warning(
        'access_token: "secret-value" client_secret=hidden'
    )

    content = path.read_text()
    assert "secret-value" not in content
    assert "hidden" not in content
    assert content.count("[REDACTED]") == 2


def test_tail_log_returns_recent_lines(tmp_path: Path) -> None:
    path = configure_logging(str(tmp_path / "audit.log"))
    path.write_text("one\ntwo\nthree\n")

    assert tail_log(2) == ["two", "three"]


def test_default_log_path_honours_xdg_state_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))

    assert default_log_path() == tmp_path / "gcscope" / "gcscope.log"
