"""Ed25519 (RFC 8032, section 6 reference algorithm) in pure Python, for DI-0's **simulated** approval keys only.

Not constant-time and not reviewed for real keys: DI-0 uses test keys generated from fixed seeds inside the test run (DI-0-SPEC 3.1).
"""
from __future__ import annotations

import hashlib

_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)


def _sha512(b: bytes) -> bytes:
    return hashlib.sha512(b).digest()


def _sha512_mod_l(b: bytes) -> int:
    return int.from_bytes(_sha512(b), "little") % _L


def _add(P, Q):
    A = (P[1] - P[0]) * (Q[1] - Q[0]) % _P
    B = (P[1] + P[0]) * (Q[1] + Q[0]) % _P
    C = 2 * P[3] * Q[3] * _D % _P
    D = 2 * P[2] * Q[2] % _P
    E, F, G, H = B - A, D - C, D + C, B + A
    return (E * F % _P, G * H % _P, F * G % _P, E * H % _P)


def _mul(s: int, P):
    Q = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            Q = _add(Q, P)
        P = _add(P, P)
        s >>= 1
    return Q


def _equal(P, Q) -> bool:
    if (P[0] * Q[2] - Q[0] * P[2]) % _P != 0:
        return False
    return (P[1] * Q[2] - Q[1] * P[2]) % _P == 0


def _recover_x(y: int, sign: int):
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P)
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


_GY = 4 * pow(5, _P - 2, _P) % _P
_GX = _recover_x(_GY, 0)
_G = (_GX, _GY, 1, _GX * _GY % _P)


def _compress(P) -> bytes:
    zinv = pow(P[2], _P - 2, _P)
    x = P[0] * zinv % _P
    y = P[1] * zinv % _P
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _decompress(s: bytes):
    if len(s) != 32:
        return None
    y = int.from_bytes(s, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, x * y % _P)


def _plain(b):
    """The real contents of a ``bytes`` object as a plain ``bytes`` (a subclass may override ``len``, slicing or ``__bytes__``)."""
    return b if type(b) is bytes else memoryview(b).tobytes()


def _plain_like(b):
    """Like ``_plain`` but also for ``bytearray``/``memoryview`` inputs, which ``sign`` and key derivation accept."""
    if type(b) is bytes:
        return b
    if isinstance(b, (bytes, bytearray, memoryview)):
        return memoryview(b).tobytes()
    return b


def _expand(secret: bytes):
    if len(secret) != 32:
        raise ValueError("an Ed25519 seed is 32 bytes")
    h = _sha512(secret)
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def public_from_seed(seed: bytes) -> bytes:
    a, _ = _expand(_plain_like(seed))
    return _compress(_mul(a, _G))


def sign(seed: bytes, msg: bytes) -> bytes:
    a, prefix = _expand(_plain_like(seed))
    msg = _plain_like(msg)
    A = _compress(_mul(a, _G))
    r = _sha512_mod_l(prefix + msg)
    R = _compress(_mul(r, _G))
    h = _sha512_mod_l(R + A + msg)
    s = (r + h * a) % _L
    return R + int.to_bytes(s, 32, "little")


def is_usable_public_key(public: bytes) -> bool:
    """A canonical point that is not of small order (review fix R9: the identity point verifies forged signatures)."""
    if not isinstance(public, (bytes, bytearray, memoryview)):
        return False
    public = _plain_like(public)
    A = _decompress(public)
    if A is None or _compress(A) != public:
        return False
    return not _equal(_mul(8, A), (0, 1, 1, 0))


def verify(public: bytes, msg: bytes, signature: bytes) -> bool:
    if not isinstance(public, bytes) or not isinstance(signature, bytes):
        return False
    public, signature = _plain(public), _plain(signature)
    if len(public) != 32 or len(signature) != 64:
        return False
    if isinstance(msg, (bytes, bytearray, memoryview)):
        msg = _plain_like(msg)
    A = _decompress(public)
    if A is None or _equal(_mul(8, A), (0, 1, 1, 0)):
        return False
    R = _decompress(signature[:32])
    if R is None:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= _L:
        return False
    h = _sha512_mod_l(signature[:32] + public + msg)
    return _equal(_mul(s, _G), _add(R, _mul(h, A)))
