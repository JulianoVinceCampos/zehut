from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from zehut.api.app import create_app
from zehut.config import Settings, load_settings
from zehut.models import Credential
from zehut.runtime import Runtime
from zehut.security import totp_code

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "zehut-2026"
HEADERS = {"X-Requested-With": "zehut", "User-Agent": "pytest (desktop)"}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return load_settings(
        {
            "ZEHUT_CONFIG_DIR": str(ROOT / "docker"),
            "ZEHUT_DATA_DIR": str(tmp_path / "data"),
            "ZEHUT_SIGNING_KEY": "assinatura-de-teste-" + "x" * 32,
            "ZEHUT_MASTER_KEY": "mestra-de-teste-" + "y" * 32,
        }
    )


@pytest.fixture
def app(settings: Settings) -> Iterator[FastAPI]:
    application = create_app(settings, start_ticker=False)
    with TestClient(application, headers=HEADERS):  # roda o lifespan (seed)
        yield application


@pytest.fixture
def rt(app: FastAPI) -> Runtime:
    runtime: Runtime = app.state.rt
    return runtime


class User:
    def __init__(self, app: FastAPI, username: str, user_agent: str = "pytest (desktop)") -> None:
        self.username = username
        self.app = app
        self.client = TestClient(app, headers={**HEADERS, "User-Agent": user_agent})
        response = self.client.post("/api/auth/login", json={"usuario": username, "senha": PASSWORD})
        assert response.status_code == 200, response.text

    def mfa(self) -> None:
        rt: Runtime = self.app.state.rt
        with rt.db.scope() as db:
            from zehut.services.auth import totp_secret

            secret = totp_secret(rt, db, self.username)
            last = db.scalar(select(Credential.totp_last_step).where(Credential.identity_id == self.username))
        assert secret
        code, step = totp_code(secret)
        if last is not None and step <= last:  # o passo atual ja foi usado por outra sessao: usa o proximo
            code, step = totp_code(secret, step_offset=1)
        response = self.client.post("/api/auth/mfa", json={"codigo": code})
        assert response.status_code == 200, response.text

    def get(self, url: str, **kw: object) -> object:
        return self.client.get(url, **kw)  # type: ignore[arg-type]

    def post(self, url: str, **kw: object) -> object:
        return self.client.post(url, **kw)  # type: ignore[arg-type]

    def put(self, url: str, **kw: object) -> object:
        return self.client.put(url, **kw)  # type: ignore[arg-type]


@pytest.fixture
def login(app: FastAPI) -> object:
    def _login(username: str, user_agent: str = "pytest (desktop)") -> User:
        return User(app, username, user_agent)

    return _login
