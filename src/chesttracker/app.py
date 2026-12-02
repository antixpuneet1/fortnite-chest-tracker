"""Entry point. `python -m chesttracker --check` runs without opening a window."""

from __future__ import annotations

import logging
import sys

from chesttracker.paths import log_path


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--check" in args:
        from chesttracker.selfcheck import run_self_check

        return run_self_check()
    _configure_logging()
    from chesttracker.runtime import run_app

    return run_app()


def _configure_logging() -> None:
    try:
        path = log_path()
    except Exception:
        logging.basicConfig(level=logging.INFO)
        return
    logging.basicConfig(
        filename=path,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    def _hook(exc_type, exc, tb) -> None:  # type: ignore[no-untyped-def]
        logging.exception("Unhandled error", exc_info=(exc_type, exc, tb))
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = _hook
