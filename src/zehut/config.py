"""Configuracao lida do ambiente.

Tudo tem default funcional: `docker compose up` ou `make serve` sobem sem
nenhuma variavel definida. As chaves seguem esta ordem de precedencia:

1. variavel de ambiente (producao: vem de um cofre ou do painel da plataforma);
2. arquivo `chaves.json` no diretorio de dados, criado com permissao 0600 na
   primeira subida (desenvolvimento e compose: sobrevive a reinicios);
3. chave efemera do processo, quando o diretorio de dados nao aceita escrita.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
MIN_KEY_CHARS = 32


class ConfigError(ValueError):
    """Configuracao invalida, com mensagem que diz o que corrigir."""


def _default_config_dir() -> Path:
    candidates = [
        Path.cwd() / "docker",
        PACKAGE_DIR.parent.parent / "docker",
        Path("/app/docker"),
    ]
    for candidate in candidates:
        if (candidate / "seed").is_dir():
            return candidate
    return candidates[0]


def _truthy(value: str | None, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "sim", "on"}


def _derive(value: str, name: str) -> bytes:
    if len(value) < MIN_KEY_CHARS:
        raise ConfigError(f"{name} precisa de pelo menos {MIN_KEY_CHARS} caracteres")
    return hashlib.sha256(value.encode("utf-8")).digest()


def _load_keys(env: Mapping[str, str], data_dir: Path) -> tuple[bytes, bytes, str]:
    signing_env = env.get("ZEHUT_SIGNING_KEY", "")
    master_env = env.get("ZEHUT_MASTER_KEY", "")
    if signing_env and master_env:
        return (
            _derive(signing_env, "ZEHUT_SIGNING_KEY"),
            _derive(master_env, "ZEHUT_MASTER_KEY"),
            "ambiente",
        )

    keys_file = data_dir / "chaves.json"
    stored: dict[str, str] = {}
    source = "arquivo"
    try:
        if keys_file.exists():
            stored = json.loads(keys_file.read_text(encoding="utf-8"))
        else:
            stored = {"assinatura": secrets.token_urlsafe(48), "mestra": secrets.token_urlsafe(48)}
            fd = os.open(keys_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(stored, handle)
    except OSError:
        stored = {"assinatura": secrets.token_urlsafe(48), "mestra": secrets.token_urlsafe(48)}
        source = "efemera"

    signing = (
        _derive(signing_env, "ZEHUT_SIGNING_KEY")
        if signing_env
        else _derive(stored["assinatura"], "assinatura")
    )
    master = _derive(master_env, "ZEHUT_MASTER_KEY") if master_env else _derive(stored["mestra"], "mestra")
    return signing, master, source


@dataclass(frozen=True)
class Settings:
    config_dir: Path
    data_dir: Path
    database_url: str
    signing_key: bytes
    master_key: bytes
    keys_source: str
    demo_password_override: str | None
    session_ttl_s: int
    secure_cookies: bool
    trust_proxy: bool
    auto_reset_hours: float
    reset_on_boot: bool

    @property
    def seed_dir(self) -> Path:
        return self.config_dir / "seed"

    @property
    def policies_dir(self) -> Path:
        return self.config_dir / "policies"

    @property
    def targets_dir(self) -> Path:
        return self.data_dir / "alvos"


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env
    config_dir = Path(env.get("ZEHUT_CONFIG_DIR") or _default_config_dir()).resolve()
    if not (config_dir / "seed").is_dir() or not (config_dir / "policies").is_dir():
        raise ConfigError(
            f"ZEHUT_CONFIG_DIR={config_dir} precisa ter as pastas seed/ e policies/ "
            "(no repositorio elas ficam em docker/)"
        )
    data_dir = Path(env.get("ZEHUT_DATA_DIR") or ".data").resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "alvos").mkdir(exist_ok=True)

    database_url = env.get("ZEHUT_DATABASE_URL") or f"sqlite:///{(data_dir / 'zehut.sqlite').as_posix()}"
    signing, master, source = _load_keys(env, data_dir)

    try:
        ttl = int(env.get("ZEHUT_SESSION_TTL", "7200"))
        auto_reset = float(env.get("ZEHUT_AUTO_RESET_HOURS", "0"))
    except ValueError as exc:
        raise ConfigError(f"valor numerico invalido: {exc}") from exc
    if ttl < 300:
        raise ConfigError("ZEHUT_SESSION_TTL precisa ser de pelo menos 300 segundos")

    return Settings(
        config_dir=config_dir,
        data_dir=data_dir,
        database_url=database_url,
        signing_key=signing,
        master_key=master,
        keys_source=source,
        demo_password_override=env.get("ZEHUT_DEMO_PASSWORD") or None,
        session_ttl_s=ttl,
        secure_cookies=_truthy(env.get("ZEHUT_SECURE_COOKIES")),
        trust_proxy=_truthy(env.get("ZEHUT_TRUST_PROXY")),
        auto_reset_hours=max(auto_reset, 0.0),
        reset_on_boot=_truthy(env.get("ZEHUT_RESET_ON_BOOT")),
    )
