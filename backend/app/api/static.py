"""Serve the built front end (production mode)."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles


def mount_frontend(app: FastAPI, dist_dir: Path) -> bool:
    """Serve ``dist_dir`` at "/" (``index.html`` for "/"), after every ``/api`` route.

    Does nothing and returns False when the folder has no ``index.html`` (no build yet).
    """
    if not (dist_dir / "index.html").is_file():
        return False
    app.mount("/", StaticFiles(directory=dist_dir, html=True), name="frontend")
    return True
