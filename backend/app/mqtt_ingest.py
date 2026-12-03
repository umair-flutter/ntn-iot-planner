"""Entry point: ``python -m app.mqtt_ingest``."""

from __future__ import annotations

import asyncio

from app.core.config import get_settings
from app.core.eventloop import new_selector_loop
from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.services.ingest.mqtt_ingest import run


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    with asyncio.Runner(loop_factory=new_selector_loop) as runner:
        runner.run(run(settings, get_sessionmaker()))


if __name__ == "__main__":
    main()
