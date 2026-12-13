"""Loopback-only local preview of both built applications with the test API."""

import os
from pathlib import Path

from sqlalchemy.engine import make_url

url = make_url(os.environ["DATABASE_URL"])
if (
    os.environ.get("ENV") != "development"
    or url.host != "127.0.0.1"
    or url.database != "networkdev"
    or os.environ.get("OTP_PROVIDER") != "local"
):
    raise RuntimeError("Укажите отдельную локальную базу networkdev и локальный OTP")

from starlette.exceptions import HTTPException  # noqa: E402
from starlette.staticfiles import StaticFiles  # noqa: E402

from app.main import app  # noqa: E402


class Spa(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != 404 or "." in path:
                raise
            return await super().get_response("index.html", scope)


root = Path(__file__).resolve().parents[2] / "frontend"
for name in ("admin", "client"):
    app.mount("/" + name, Spa(directory=root / name / "dist" / "spa", html=True))
