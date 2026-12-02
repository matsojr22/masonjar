"""Pure-Python Ed25519 (RFC 8032), public-domain style arithmetic.

Signing and verification are slow on purpose. Grants are checked once per job,
not once per image chunk.
"""

from __future__ import annotations

import hashlib

_b = 256
_q = 2**255 - 19
_l = 2**252 + 27742317777372353535851937790883648493


def _H(message: bytes) -> bytes:
    return hashlib.sha512(message).digest()


def _expmod(base: int, exponent: int, modulus: int) -> int:
    return pow(base, exponent, modulus)


def _inv(x: int) -> int:
    return _expmod(x, _q - 2, _q)


_d = (-121665 * _inv(121666)) % _q
_I = _expmod(2, (_q - 1) // 4, _q)


def _xrecover(y: int) -> int:
    xx = (y * y - 1) * _inv(_d * y * y + 1) % _q
    x = _expmod(xx, (_q + 3) // 8, _q)
    if (x * x - xx) % _q != 0:
        x = (x * _I) % _q
    if x % 2 != 0:
        x = _q - x
    return x


_By = (4 * _inv(5)) % _q
_Bx = _xrecover(_By)
_B = (_Bx % _q, _By % _q, 1, (_Bx * _By) % _q)


def _edwards(P, Q):
    x1, y1, z1, t1 = P
    x2, y2, z2, t2 = Q
    a = (y1 - x1) * (y2 - x2) % _q
    b = (y1 + x1) * (y2 + x2) % _q
    c = (2 * t1 * t2 * _d) % _q
    d = (2 * z1 * z2) % _q
    e = (b - a) % _q
    f = (d - c) % _q
    g = (d + c) % _q
    h = (b + a) % _q
    return (e * f % _q, g * h % _q, f * g % _q, e * h % _q)


def _scalarmult(P, e: int):
    Q = (0, 1, 1, 0)
    # Iterate bits so a 253-bit scalar does not recurse 256 frames.
    for shift in range(255, -1, -1):
        Q = _edwards(Q, Q)
        if (e >> shift) & 1:
            Q = _edwards(Q, P)
    return Q


def _encodeint(y: int) -> bytes:
    return y.to_bytes(32, "little")


def _encodepoint(P) -> bytes:
    x, y, z, _t = P
    zi = _inv(z)
    x = (x * zi) % _q
    y = (y * zi) % _q
    bits = [(y >> i) & 1 for i in range(_b - 1)] + [x & 1]
    out = bytearray(32)
    for i, bit in enumerate(bits):
        out[i // 8] |= bit << (i % 8)
    return bytes(out)


def _bit(h: bytes, i: int) -> int:
    return (h[i // 8] >> (i % 8)) & 1


def _hint(message: bytes) -> int:
    h = _H(message)
    return sum(2**i * _bit(h, i) for i in range(512))


def _decodeint(s: bytes) -> int:
    return int.from_bytes(s, "little")


def _decodepoint(s: bytes):
    y = sum(2**i * _bit(s, i) for i in range(0, _b - 1))
    x = _xrecover(y)
    if (x & 1) != _bit(s, _b - 1):
        x = _q - x
    return (x, y, 1, (x * y) % _q)


def _isoncurve(P) -> bool:
    x, y, z, t = P
    return (
        z % _q != 0
        and (x * y - z * t) % _q == 0
        and (y * y - x * x - z * z - _d * t * t) % _q == 0
    )


def _secret_expand(seed: bytes) -> tuple[int, bytes]:
    h = _H(seed)
    a = 2 ** (_b - 2) + sum(2**i * _bit(h, i) for i in range(3, _b - 2))
    return a, h[_b // 8 :]


def publickey_from_seed(seed: bytes) -> bytes:
    a, _prefix = _secret_expand(seed)
    return _encodepoint(_scalarmult(_B, a))


def sign(message: bytes, seed: bytes) -> bytes:
    a, prefix = _secret_expand(seed)
    public = _encodepoint(_scalarmult(_B, a))
    r = _hint(prefix + message) % _l
    R = _encodepoint(_scalarmult(_B, r))
    S = (r + _hint(R + public + message) * a) % _l
    return R + _encodeint(S)


def _same_point(P, Q) -> bool:
    return (P[0] * Q[2] - Q[0] * P[2]) % _q == 0 and (P[1] * Q[2] - Q[1] * P[2]) % _q == 0


def verify(signature: bytes, message: bytes, public: bytes) -> bool:
    if len(signature) != 64 or len(public) != 32:
        return False
    try:
        R = _decodepoint(signature[:32])
        A = _decodepoint(public)
    except Exception:
        return False
    if not _isoncurve(R) or not _isoncurve(A):
        return False
    S = _decodeint(signature[32:])
    if S >= _l:
        return False
    h = _hint(signature[:32] + public + message) % _l
    return _same_point(_scalarmult(_B, S), _edwards(R, _scalarmult(A, h)))
