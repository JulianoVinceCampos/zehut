"""Primitivas de seguranca: hash de senha, TOTP, tokens e cifragem do cofre.

Nada aqui inventa criptografia: scrypt e HMAC vem da biblioteca padrao, AES-GCM
vem do pacote `cryptography`. O codigo so escolhe parametros e formatos.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import string
import struct
import time
from urllib.parse import quote

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# scrypt: N=2^14, r=8, p=1 e o perfil interativo recomendado; ~16 MiB por hash.
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_LEN = 32

TOTP_PERIOD = 30
TOTP_DIGITS = 6


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=_SCRYPT_LEN
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = encoded.split("$")
        if scheme != "scrypt":
            return False
        expected = _unb64(digest)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=_unb64(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# Hash fixo para gastar o mesmo tempo quando o usuario nao existe e nao vazar,
# pelo tempo de resposta, quais logins sao validos.
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def normalize_totp_secret(secret: str) -> str:
    return secret.replace(" ", "").upper()


def totp_code(secret: str, at: float | None = None, step_offset: int = 0) -> tuple[str, int]:
    clean = normalize_totp_secret(secret)
    key = base64.b32decode(clean + "=" * (-len(clean) % 8))
    step = int((time.time() if at is None else at) // TOTP_PERIOD) + step_offset
    mac = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    value = struct.unpack(">I", mac[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**TOTP_DIGITS).zfill(TOTP_DIGITS), step


def verify_totp(secret: str, code: str, last_step: int, at: float | None = None) -> int | None:
    """Devolve o passo aceito, ou None. Janela de +-1 passo e sem reuso de codigo."""
    code = code.strip().replace(" ", "")
    if len(code) != TOTP_DIGITS or not code.isdigit():
        return None
    for offset in (0, -1, 1):
        candidate, step = totp_code(secret, at=at, step_offset=offset)
        if step > last_step and hmac.compare_digest(candidate, code):
            return step
    return None


def otpauth_uri(secret: str, account: str, issuer: str) -> str:
    label = quote(f"{issuer}:{account}")
    return (
        f"otpauth://totp/{label}?secret={normalize_totp_secret(secret)}"
        f"&issuer={quote(issuer)}&algorithm=SHA1&digits={TOTP_DIGITS}&period={TOTP_PERIOD}"
    )


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii", "ignore")).hexdigest()


_PASSWORD_ALPHABET = string.ascii_letters + string.digits + "-_.!@#%+="


def generate_password(length: int = 24) -> str:
    while True:
        candidate = "".join(secrets.choice(_PASSWORD_ALPHABET) for _ in range(length))
        if (
            any(c.islower() for c in candidate)
            and any(c.isupper() for c in candidate)
            and any(c.isdigit() for c in candidate)
            and any(c in "-_.!@#%+=" for c in candidate)
        ):
            return candidate


class Cipher:
    """AES-256-GCM com a chave mestra. O identificador do registro entra como
    dado associado (AAD): um texto cifrado copiado para outro registro nao abre."""

    VERSION = "v1"

    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("a chave mestra precisa ter 32 bytes")
        self._aead = AESGCM(key)

    def encrypt(self, plaintext: str, aad: str) -> str:
        nonce = secrets.token_bytes(12)
        ct = self._aead.encrypt(nonce, plaintext.encode("utf-8"), aad.encode("utf-8"))
        return f"{self.VERSION}.{_b64(nonce)}.{_b64(ct)}"

    def decrypt(self, token: str, aad: str) -> str:
        try:
            version, nonce, ct = token.split(".")
            if version != self.VERSION:
                raise ValueError("versao de cifragem desconhecida")
            return self._aead.decrypt(_unb64(nonce), _unb64(ct), aad.encode("utf-8")).decode("utf-8")
        except (InvalidTag, ValueError) as exc:
            raise ValueError("segredo ilegivel: chave mestra diferente ou dado adulterado") from exc
