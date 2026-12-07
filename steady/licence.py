"""Max licence keys - built, and switched OFF (REQUIRED = False): Max is free for a limited time.

When the owner decides to sell Max (a one-time purchase), set REQUIRED = True and put the public key in PUBLIC_KEY.
Keys are checked on this computer only (no account, no server, nothing sent): a key is

    STEADY-MAX-<base64url(json)>.<base64url(Ed25519 signature)>

where the json says who it is for and when it was issued. Only the owner's private key (kept OFF this repository,
made with tools/licence_tool.py) can make a valid key; the app only holds the public half. Ed25519 is written out
here in plain Python (RFC 8032) so no new dependency is needed; verifying takes a few milliseconds."""
import base64
import hashlib
import json

REQUIRED = False                  # Max is free for now (owner's decision, 2026-12-07)
PUBLIC_KEY = ""                   # hex, 64 characters, from tools/licence_tool.py new-keys
PREFIX = "STEADY-MAX-"

# ------------------------------------------------------------------ Ed25519 (RFC 8032, section 5.1)
_p = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_d = -121665 * pow(121666, _p - 2, _p) % _p
_I = pow(2, (_p - 1) // 4, _p)


def _H(m):
    return hashlib.sha512(m).digest()


def _xrecover(y, sign):
    x2 = (y * y - 1) * pow(_d * y * y + 1, _p - 2, _p) % _p
    if x2 == 0:
        if sign:
            return None
        return 0
    x = pow(x2, (_p + 3) // 8, _p)
    if (x * x - x2) % _p != 0:
        x = x * _I % _p
    if (x * x - x2) % _p != 0:
        return None
    if (x & 1) != sign:
        x = _p - x
    return x


_By = 4 * pow(5, _p - 2, _p) % _p
_B = (_xrecover(_By, 0), _By, 1, _xrecover(_By, 0) * _By % _p)


def _add(P, Q):
    x1, y1, z1, t1 = P
    x2, y2, z2, t2 = Q
    A = (y1 - x1) * (y2 - x2) % _p
    B = (y1 + x1) * (y2 + x2) % _p
    C = t1 * 2 * _d * t2 % _p
    D = z1 * 2 * z2 % _p
    E, F, G, H = B - A, D - C, D + C, B + A
    return (E * F % _p, G * H % _p, F * G % _p, E * H % _p)


def _mul(s, P):
    Q = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            Q = _add(Q, P)
        P = _add(P, P)
        s >>= 1
    return Q


def _enc(P):
    x, y, z, _t = P
    zi = pow(z, _p - 2, _p)
    x, y = x * zi % _p, y * zi % _p
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _dec(b):
    if len(b) != 32:
        return None
    y = int.from_bytes(b, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    if y >= _p:
        return None
    x = _xrecover(y, sign)
    if x is None:
        return None
    return (x, y, 1, x * y % _p)


def _eq(P, Q):
    x1, y1, z1, _ = P
    x2, y2, z2, _ = Q
    return (x1 * z2 - x2 * z1) % _p == 0 and (y1 * z2 - y2 * z1) % _p == 0


def _secret(sk):
    h = _H(sk)
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def public_key(sk):
    a, _ = _secret(sk)
    return _enc(_mul(a, _B))


def sign(sk, msg):
    a, prefix = _secret(sk)
    A = _enc(_mul(a, _B))
    r = int.from_bytes(_H(prefix + msg), "little") % _L
    R = _enc(_mul(r, _B))
    h = int.from_bytes(_H(R + A + msg), "little") % _L
    return R + int.to_bytes((r + h * a) % _L, 32, "little")


def verify(pk, msg, sig):
    if len(sig) != 64 or len(pk) != 32:
        return False
    A, R = _dec(pk), _dec(sig[:32])
    if A is None or R is None:
        return False
    s = int.from_bytes(sig[32:], "little")
    if s >= _L:
        return False
    h = int.from_bytes(_H(sig[:32] + pk + msg), "little") % _L
    return _eq(_mul(s, _B), _add(R, _mul(h, A)))


# ------------------------------------------------------------------ keys
def _b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_key(sk_hex, name, issued):
    """Owner side (tools/licence_tool.py): a key for `name`."""
    body = json.dumps(dict(edition="max", name=str(name)[:80], issued=str(issued)[:10]), separators=(",", ":")).encode()
    return PREFIX + _b64(body) + "." + _b64(sign(bytes.fromhex(sk_hex), body))


def check(key, pk_hex=None):
    """-> dict(name, issued) for a valid Max key, else None. Never raises on bad input."""
    pk_hex = pk_hex or PUBLIC_KEY
    try:
        key = (key or "").strip()
        if not key.startswith(PREFIX) or not pk_hex:
            return None
        body_s, sig_s = key[len(PREFIX):].split(".", 1)
        body, sig = _unb64(body_s), _unb64(sig_s)
        if not verify(bytes.fromhex(pk_hex), body, sig):
            return None
        d = json.loads(body)
        return dict(name=d.get("name", ""), issued=d.get("issued", "")) if d.get("edition") == "max" else None
    except Exception:                                     # noqa - any malformed key is simply not valid
        return None


def max_allowed(store):
    """Can this computer use Max? Always, while REQUIRED is False."""
    if not REQUIRED:
        return True
    return check(store.get("max_key") if store is not None else "") is not None
