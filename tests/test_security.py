from __future__ import annotations

import base64

import pytest

from zehut.security import (
    Cipher,
    generate_password,
    hash_password,
    otpauth_uri,
    token_digest,
    totp_code,
    verify_password,
    verify_totp,
)


def test_password_roundtrip_and_salt() -> None:
    first = hash_password("correta-cavalo-bateria")
    second = hash_password("correta-cavalo-bateria")
    assert first != second  # sal diferente
    assert verify_password("correta-cavalo-bateria", first)
    assert not verify_password("errada", first)
    assert not verify_password("x", "lixo")


def test_totp_matches_rfc6238_vector() -> None:
    # RFC 6238, apendice B: segredo ASCII "12345678901234567890", T=59 -> 94287082 (8 digitos)
    secret = base64.b32encode(b"12345678901234567890").decode()
    code, step = totp_code(secret, at=59)
    assert code == "287082"  # os 6 ultimos digitos
    assert step == 1


def test_totp_rejects_replay_and_window() -> None:
    secret = base64.b32encode(b"zehut-segredo-teste!").decode()
    code, step = totp_code(secret, at=1_000_000)
    accepted = verify_totp(secret, code, last_step=0, at=1_000_000)
    assert accepted == step
    assert verify_totp(secret, code, last_step=accepted, at=1_000_000) is None  # reuso
    far, _ = totp_code(secret, at=1_000_000 + 300)
    assert verify_totp(secret, far, last_step=0, at=1_000_000) is None
    assert verify_totp(secret, "12ab56", last_step=0) is None


def test_cipher_binds_record_id() -> None:
    cipher = Cipher(b"k" * 32)
    token = cipher.encrypt("senha-super-secreta", aad="cofre:a")
    assert "senha" not in token
    assert cipher.decrypt(token, aad="cofre:a") == "senha-super-secreta"
    with pytest.raises(ValueError):
        cipher.decrypt(token, aad="cofre:b")
    with pytest.raises(ValueError):
        Cipher(b"z" * 32).decrypt(token, aad="cofre:a")


def test_generated_password_and_helpers() -> None:
    password = generate_password()
    assert len(password) == 24
    assert any(c.isupper() for c in password) and any(c.isdigit() for c in password)
    assert len(token_digest("abc")) == 64
    assert otpauth_uri("ABCD", "ana", "zehut").startswith("otpauth://totp/zehut%3Aana?secret=ABCD")
