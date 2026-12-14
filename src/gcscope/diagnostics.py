from __future__ import annotations

import logging
import os
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOGGER_NAME = "gcscope"
_log_path: Path | None = None


def default_log_path() -> Path:
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        root = Path(os.environ["LOCALAPPDATA"])
    else:
        root = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    return root / "gcscope" / "gcscope.log"


class _RedactingFormatter(logging.Formatter):
    _secrets = re.compile(
        r"(?i)(access_token|refresh_token|id_token|authorization|client_secret)"
        r"([\s\"':=]+)([^\s,}\"]+)"
    )

    def format(self, record: logging.LogRecord) -> str:
        return self._secrets.sub(r"\1\2[REDACTED]", super().format(record))


def configure_logging(path: str | None = None, *, debug: bool = False) -> Path:
    global _log_path
    _log_path = Path(path).expanduser() if path else default_log_path()
    _log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(LOGGER_NAME)
    logger.handlers.clear()
    logger.setLevel(logging.DEBUG if debug else logging.INFO)
    handler = RotatingFileHandler(_log_path, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(_RedactingFormatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logger.addHandler(handler)
    logger.propagate = False
    logger.info("event=application_start debug=%s", debug)
    return _log_path


def log_path() -> Path:
    return _log_path or default_log_path()


def tail_log(lines: int = 100) -> list[str]:
    try:
        return log_path().read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]
    except OSError as exc:
        return [f"Unable to read diagnostic log: {exc}"]
