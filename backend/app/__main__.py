"""Development server: `python -m app` (works on Windows, Linux and macOS)."""

from __future__ import annotations

import os

import uvicorn


def main() -> None:
    uvicorn.run(
        "app.main:app",
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8000")),
        reload=True,
        reload_dirs=["app"],
        loop="app.core.eventloop:new_selector_loop",
    )


if __name__ == "__main__":
    main()
