"""Process-wide logging — readable console output for local development.

Environment
-----------
LOG_LEVEL — DEBUG, INFO, WARNING, ERROR (default INFO). Use WARNING in production.

LOG_COLOR — auto | always | never (default auto). When ``auto``, colors apply only if
            stderr is a TTY. ``always`` forces ANSI colors; ``never`` disables them.

NO_COLOR — Any non-empty value disables colors (see https://no-color.org/).

HTTP stacks (urllib3, httpx, werkzeug, openai SDK) stay at WARNING unless LOG_LEVEL is DEBUG.
"""

from __future__ import annotations

import logging
import os
import sys
import time


class DevConsoleFormatter(logging.Formatter):
    """Multi-column layout: time │ level │ logger │ message (optional ANSI)."""

    _RESET = "\033[0m"
    _DIM = "\033[2m"
    _LEVEL_COLORS = {
        logging.DEBUG: "\033[36m",  # cyan
        logging.INFO: "\033[32m",  # green
        logging.WARNING: "\033[33m",  # yellow
        logging.ERROR: "\033[31m",  # red
        logging.CRITICAL: "\033[1;31m",
    }

    def __init__(self, *, use_color: bool) -> None:
        super().__init__()
        self._use_color = use_color

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        ct = self.converter(record.created)
        head = time.strftime("%Y-%m-%d %H:%M:%S", ct)
        return f"{head}.{record.msecs:03.0f}"

    def _short_name(self, record: logging.LogRecord) -> str:
        name = record.name
        if name.startswith("team_activity_monitor."):
            name = name[len("team_activity_monitor.") :]
        if name == "__main__":
            name = "app"
        max_len = 18
        if len(name) > max_len:
            return name[: max_len - 1] + "…"
        return name

    def format(self, record: logging.LogRecord) -> str:
        ts = self.formatTime(record)
        short = self._short_name(record).ljust(18)
        level = record.levelname.ljust(8)
        msg = record.getMessage()
        if self._use_color:
            dim = self._DIM
            reset = self._RESET
            lc = self._LEVEL_COLORS.get(record.levelno, "")
            ts_s = f"{dim}{ts}{reset}"
            lvl_s = f"{lc}{level}{reset}"
        else:
            ts_s = ts
            lvl_s = level
        line = f"{ts_s} │ {lvl_s} │ {short} │ {msg}"
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


def _stderr_color_requested() -> bool:
    if os.getenv("NO_COLOR", "").strip():
        return False
    raw = (os.getenv("LOG_COLOR") or "auto").strip().lower()
    if raw in ("0", "false", "never", "no"):
        return False
    if raw in ("1", "true", "always", "yes", "force"):
        return True
    try:
        return sys.stderr.isatty()
    except (AttributeError, OSError):
        return False


def configure_logging() -> None:
    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, None)
    if not isinstance(level, int):
        level = logging.INFO

    root = logging.getLogger()
    use_color = _stderr_color_requested()

    if not root.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(DevConsoleFormatter(use_color=use_color))
        root.addHandler(handler)

    root.setLevel(level)

    # When not in full DEBUG, keep vendor chatter minimal.
    if level > logging.DEBUG:
        logging.getLogger("urllib3").setLevel(logging.WARNING)
        logging.getLogger("urllib3.connectionpool").setLevel(logging.WARNING)
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)
        logging.getLogger("werkzeug").setLevel(logging.WARNING)
        logging.getLogger("werkzeug.serving").setLevel(logging.WARNING)
        logging.getLogger("openai").setLevel(logging.WARNING)

    log = logging.getLogger(__name__)
    log.debug(
        "Logging ready │ level=%s │ color=%s",
        logging.getLevelName(level),
        "on" if use_color else "off",
    )

