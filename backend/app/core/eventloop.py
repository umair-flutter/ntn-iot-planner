"""Event loop selection.

psycopg's async mode cannot run on Windows' default ProactorEventLoop, so the app must
run on a SelectorEventLoop there. On Linux (Docker, CI, production) the default loop
is already a selector loop, so this changes nothing.

uvicorn:  uvicorn app.main:app --loop app.core.eventloop:new_selector_loop
or simply: python -m app
"""

from __future__ import annotations

import asyncio
import selectors


def new_selector_loop() -> asyncio.AbstractEventLoop:
    """Loop factory accepted by uvicorn's `--loop module:callable` option."""
    return asyncio.SelectorEventLoop(selectors.SelectSelector())
