from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from zehut.__main__ import main
from zehut.config import ConfigError, load_settings
from zehut.seed import SeedError, read_bundle

ROOT = Path(__file__).resolve().parents[1]


def test_default_bundle_is_valid() -> None:
    bundle = read_bundle(ROOT / "docker")
    assert len(bundle.identities) >= 20
    assert {p["usuario"] for p in bundle.personas["personas"]} >= {"ana.ribeiro", "elisa.rocha"}
    assert "pagamentos:consultar-transacoes" in bundle.entitlement_ids
    assert len(bundle.fingerprint) == 16


def _copy(tmp_path: Path) -> Path:
    target = tmp_path / "docker"
    shutil.copytree(ROOT / "docker", target)
    return target


def test_broken_seed_lists_every_problem(tmp_path: Path) -> None:
    config = _copy(tmp_path)
    ident = config / "seed" / "identidades.yaml"
    text = ident.read_text(encoding="utf-8")
    text = text.replace(
        "gestor: carla.mendes, nivel_acesso: 3, local: Remoto",
        "gestor: ninguem, nivel_acesso: 7, local: Remoto",
    )
    ident.write_text(text, encoding="utf-8")
    sod = config / "seed" / "sod.yaml"
    sod.write_text(
        sod.read_text(encoding="utf-8").replace('"rh-folha:aprovar-folha"', '"rh-folha:nao-existe"'),
        encoding="utf-8",
    )
    with pytest.raises(SeedError) as exc:
        read_bundle(config)
    joined = "\n".join(exc.value.errors)
    assert "gestor 'ninguem' nao existe" in joined
    assert "nivel_acesso precisa ser 1, 2, 3 ou 4" in joined
    assert "rh-folha:nao-existe" in joined


def test_manager_cycle_is_detected(tmp_path: Path) -> None:
    config = _copy(tmp_path)
    ident = config / "seed" / "identidades.yaml"
    text = ident.read_text(encoding="utf-8").replace(
        "id: ricardo.prado, nome: Ricardo Prado, departamento: engenharia, cargo: CTO,",
        "id: ricardo.prado, nome: Ricardo Prado, departamento: engenharia, cargo: CTO, gestor: carla.mendes,",
    )
    ident.write_text(text, encoding="utf-8")
    with pytest.raises(SeedError, match="ciclo de gestores"):
        read_bundle(config)


def test_settings_require_config_and_strong_keys(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        load_settings({"ZEHUT_CONFIG_DIR": str(tmp_path), "ZEHUT_DATA_DIR": str(tmp_path / "d")})
    with pytest.raises(ConfigError):
        load_settings(
            {
                "ZEHUT_CONFIG_DIR": str(ROOT / "docker"),
                "ZEHUT_DATA_DIR": str(tmp_path / "d"),
                "ZEHUT_SIGNING_KEY": "curta",
                "ZEHUT_MASTER_KEY": "curta",
            }
        )


def test_keys_persist_in_data_dir(tmp_path: Path) -> None:
    env = {"ZEHUT_CONFIG_DIR": str(ROOT / "docker"), "ZEHUT_DATA_DIR": str(tmp_path / "d")}
    first = load_settings(env)
    second = load_settings(env)
    assert first.keys_source == "arquivo"
    assert first.master_key == second.master_key
    assert (tmp_path / "d" / "chaves.json").exists()


def test_cli_check(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ZEHUT_CONFIG_DIR", str(ROOT / "docker"))
    monkeypatch.setenv("ZEHUT_DATA_DIR", str(tmp_path / "d"))
    assert main(["check"]) == 0
    assert "guarda-producao-exige-mfa" in capsys.readouterr().out
