"""Sign-in for the dashboard: one account per install, stdlib only.

The account is one email and a scrypt hash in data/account.json (mode 600). A session is a signed cookie,
`<expiry>.<hmac>`, keyed from the stored hash, so resetting the password signs every browser out.
Forgot the password: `autoapply reset-password` on the server.
AUTOAPPLY_TOKEN is no longer a password: it is only the machine key `autoapply finish` sends as ?t= to
/bundle and /file. It is made silently once the account exists.

No sign-in from your own networks (off unless set): `review.no_login_from` in config.yaml, or AUTOAPPLY_NO_LOGIN_FROM
(comma-separated), lists the networks whose visitors skip the sign-in page: `tailscale`, `localhost`, or any address
or range such as 192.168.10.0/24. Only the connection's own address counts, never a header, and a request that came
through a proxy or tunnel (it carries X-Forwarded-For or a similar header) always has to sign in, and so does a
page opened by a name the dashboard doesn't know (DNS rebinding): an IP address, localhost, this computer's name,
*.ts.net, or a name in review.no_login_hosts.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import time
from pathlib import Path

COOKIE = "up_session"
MAX_AGE = 30 * 24 * 3600
MIN_LEN = 10
TRIES, WINDOW = 5, 300  # wrong passwords per IP, then wait WINDOW seconds
PLACEHOLDER_TOKENS = {"", "change-me-long-random"}  # the old .env.example value is public, so it never counts
_N, _R, _P = 2 ** 14, 8, 1


# Names for no_login_from. `tailscale` also needs the connection to have arrived on this computer's own Tailscale
# address: 100.64.0.0/10 is carrier-grade NAT space too, so a peer address alone doesn't prove it is your tailnet.
# Nodes shared into your tailnet from other accounts count as your tailnet; Tailscale's ACLs decide who that is. There is no "lan" or "private": Docker's own networks use private ranges too, so a LAN is
# named by its range (192.168.10.0/24).
NETWORK_NAMES = {
    "localhost": ("127.0.0.0/8", "::1/128"),
    "tailscale": ("100.64.0.0/10", "fd7a:115c:a1e0::/48"),
}
# A proxy or tunnel names the real visitor in one of these. When any is present, the connection's own address is the
# proxy's, so it says nothing about where the visitor is.
FORWARDED = ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-real-ip", "cf-connecting-ip", "true-client-ip",
             "x-client-ip", "fastly-client-ip")


class TrustedNet:
    """A network that skips sign-in. `own_side`: the connection must also have reached this computer at an address in
    the same network (its Tailscale address), not only come from one."""

    def __init__(self, net, own_side: bool = False):
        self.net, self.own_side = net, own_side

    def __str__(self):
        return str(self.net) + (" (on this computer's Tailscale address)" if self.own_side else "")

    def holds(self, ip, local) -> bool:
        if ip.version != self.net.version or ip not in self.net:
            return False
        return not self.own_side or (local is not None and local.version == self.net.version and local in self.net)


def _ip(addr):
    try:
        ip = ipaddress.ip_address(addr)
    except (TypeError, ValueError):
        return None
    return ip.ipv4_mapped if ip.version == 6 and ip.ipv4_mapped else ip


def no_login_networks(raw: dict) -> list:
    """The networks that skip sign-in, from AUTOAPPLY_NO_LOGIN_FROM or review.no_login_from. A wrong entry stops
    the dashboard from starting (ValueError) rather than being skipped quietly."""
    env = os.environ.get("AUTOAPPLY_NO_LOGIN_FROM", "").strip()
    items = env.split(",") if env else (raw.get("review") or {}).get("no_login_from") or []
    if isinstance(items, str):
        items = items.split(",")
    nets = []
    for item in items:
        name = str(item).strip().lower()
        if not name or name in ("off", "none"):
            continue
        for cidr in NETWORK_NAMES.get(name, (name,)):
            try:
                nets.append(TrustedNet(ipaddress.ip_network(cidr, strict=False), name == "tailscale"))
            except ValueError:
                raise ValueError(f"no_login_from: {item!r} is not tailscale, localhost, an address or a range "
                                 "such as 192.168.10.0/24") from None
    return nets


def no_login_hosts(raw: dict) -> frozenset:
    """Names the dashboard may be opened by without signing in: this computer's own name, localhost, plus
    review.no_login_hosts. Any IP address and Tailscale's *.ts.net names count too (see host_ok)."""
    import socket
    me = socket.gethostname().lower()
    extra = (raw.get("review") or {}).get("no_login_hosts") or []
    if isinstance(extra, str):
        extra = extra.split(",")
    return frozenset({"localhost", me, me.split(".")[0], me.split(".")[0] + ".local"} |
                     {str(h).strip().lower() for h in extra if str(h).strip()})


def host_ok(host: str | None, names: frozenset) -> bool:
    """DNS rebinding: a site's own name pointed at this computer would let its page, in your browser on your network,
    read the dashboard as if it were you. So skipping sign-in also needs the Host to be an address or a name we know."""
    from urllib.parse import urlsplit
    try:
        name = (urlsplit("//" + (host or "")).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    if not name:
        return False
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        pass
    return name in names or name.endswith(".ts.net")


def from_trusted_network(nets: list, peer: str | None, headers, names: frozenset = frozenset(),
                         local: str | None = None) -> bool:
    """True when the connection comes straight from one of `nets` (no proxy in between), opened by a known Host.
    `local` is this computer's own address on the connection (the server side of the socket)."""
    if not nets or not peer or any(h in headers for h in FORWARDED) or not host_ok(headers.get("host"), names):
        return False
    ip = _ip(peer)
    return ip is not None and any(n.holds(ip, _ip(local)) for n in nets)


def same_site(origin: str | None, host: str | None) -> bool:
    """A change sent without a cookie must not come from another site's page: with no sign-in, the cookie's SameSite
    no longer stops a form posted from elsewhere. No Origin (curl, a script) is fine; a different one is not."""
    if origin is None:
        return True
    from urllib.parse import urlsplit
    try:
        return bool(host) and origin != "null" and urlsplit(origin).netloc.lower() == host.lower()
    except ValueError:
        return False


def path(data_dir: Path) -> Path:
    return Path(data_dir) / "account.json"


def load(data_dir: Path) -> dict | None:
    """The account, read fresh every time so a reset from the CLI takes effect without a restart."""
    try:
        a = json.loads(path(data_dir).read_text())
    except (OSError, ValueError):
        return None
    return a if a.get("email") and a.get("hash") else None


def _hash(password: str, salt: bytes, n=_N, r=_R, p=_P) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=32)


def check_new(email: str, password: str, again: str) -> str:
    """Why a new account or password can't be saved, or '' when it can."""
    if "@" not in (email or "") or len(email.strip()) < 3:
        return "Enter the email address you use for your job search."
    if len(password or "") < MIN_LEN:
        return f"Use at least {MIN_LEN} characters for the password."
    if password != again:
        return "The two passwords don't match."
    return ""


def save(data_dir: Path, email: str, password: str):
    """Writes (or replaces) the account. Replacing it changes the signing key, so old sessions stop working."""
    salt = secrets.token_bytes(16)
    rec = {"email": email.strip(), "hash": f"scrypt${_N}${_R}${_P}${salt.hex()}${_hash(password, salt).hex()}"}
    p = path(data_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.touch(mode=0o600, exist_ok=True)
    os.chmod(tmp, 0o600)
    tmp.write_text(json.dumps(rec))
    os.replace(tmp, p)


def verify(account: dict, email: str, password: str) -> bool:
    try:
        _, n, r, p, salt, want = account["hash"].split("$")
        got = _hash(password or "", bytes.fromhex(salt), int(n), int(r), int(p)).hex()
    except (KeyError, ValueError):
        return False
    same_email = hmac.compare_digest((email or "").strip().lower().encode(), account["email"].strip().lower().encode())
    return hmac.compare_digest(got, want) and same_email


def _key(account: dict) -> bytes:
    # The old product name stays in this key on purpose: changing it would sign everyone out.
    return hashlib.sha256(b"unemploymentpal-session\0" + account["hash"].encode()).digest()


def make_cookie(account: dict, now: float | None = None) -> str:
    exp = int((now or time.time()) + MAX_AGE)
    return f"{exp}.{hmac.new(_key(account), str(exp).encode(), hashlib.sha256).hexdigest()}"


def valid_cookie(account: dict | None, value: str | None, now: float | None = None) -> bool:
    if not account or not value or "." not in value:
        return False
    exp, sig = value.split(".", 1)
    if not exp.isdigit() or int(exp) < (now or time.time()):
        return False
    return hmac.compare_digest(sig, hmac.new(_key(account), exp.encode(), hashlib.sha256).hexdigest())


def machine_token() -> str:
    t = os.environ.get("AUTOAPPLY_TOKEN") or ""
    return "" if t in PLACEHOLDER_TOKENS else t


def token_ok(given: str | None) -> bool:
    t = machine_token()
    return bool(t and given) and hmac.compare_digest(given.encode(), t.encode())


def ensure_token(prefs):
    """The `autoapply finish` key, made silently (in data/secrets.json) when missing."""
    if machine_token():
        return
    saved = str(prefs._read(prefs.secrets_path).get("AUTOAPPLY_TOKEN") or "")  # .env may still hold the old placeholder
    t = saved if saved not in PLACEHOLDER_TOKENS else secrets.token_urlsafe(24)
    if t != saved:
        prefs.set_key("AUTOAPPLY_TOKEN", t)
    os.environ["AUTOAPPLY_TOKEN"] = t


def safe_next(nxt: str | None) -> str:
    """Only a path on this site: starts with one '/', never '//' or '/\\' (both mean another host).
    No backslash or control character anywhere: browsers drop tabs and newlines, so "/\\t/host" reads as "//host"."""
    n = nxt or ""
    if not n.startswith("/") or n[1:2] in ("/", "\\") or "\\" in n or any(ord(c) < 32 or ord(c) == 127 for c in n):
        return "/"
    return n


class Throttle:
    """Wrong passwords per IP, in memory. TRIES within WINDOW seconds, then wait."""

    def __init__(self):
        self.fails: dict[str, list[float]] = {}

    def _recent(self, ip: str, now: float) -> list[float]:
        self.fails[ip] = [t for t in self.fails.get(ip, []) if now - t < WINDOW]
        return self.fails[ip]

    def blocked(self, ip: str, now: float | None = None) -> bool:
        return len(self._recent(ip, now or time.time())) >= TRIES

    def fail(self, ip: str, now: float | None = None):
        now = now or time.time()
        self._recent(ip, now).append(now)

    def clear(self, ip: str):
        self.fails.pop(ip, None)
