"""Rate limits that a new browser session cannot reset.

Every paid action is counted against two things the visitor cannot clear: their IP address (a short burst
window and a day) and a daily total for the whole site. Counts live in Supabase when it is configured, so
they survive restarts. Without Supabase, or if it cannot be reached, they are kept in memory.
"""
import hashlib
import hmac
import ipaddress
import logging
import os
import re
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass

APP = "invoice_gate"     # prefix for the Supabase table and function: letters, digits and underscores
log = logging.getLogger(__name__)
DAY = 86400


@dataclass(frozen=True)
class Limits:
    burst: int            # units per IP inside one burst window
    burst_seconds: int
    daily: int            # units per IP per day
    site_daily: int       # units for everyone together per day

    def from_env(self):
        def read(name, default):
            try:
                return max(int(os.getenv(name, default)), 0)
            except ValueError:
                return default
        return Limits(read("LIMIT_BURST", self.burst), max(read("LIMIT_BURST_SECONDS", self.burst_seconds), 1),
                      read("LIMIT_DAILY", self.daily), read("LIMIT_SITE_DAILY", self.site_daily))


# ---------------------------------------------------------------- who is asking
def pick_ip(headers, fallback=None):
    """The visitor's address. Behind a proxy the socket address is the proxy, so headers come first.
    CLIENT_IP_HEADER names the one header to trust if the host needs something else."""
    low = {str(k).lower(): str(v) for k, v in dict(headers or {}).items()}
    chosen = os.getenv("CLIENT_IP_HEADER", "").strip().lower()
    for name in ([chosen] if chosen else ["cf-connecting-ip", "true-client-ip", "x-forwarded-for"]):
        value = low.get(name, "").split(",")[0].strip()
        if value:
            try:
                return _bucket_address(ipaddress.ip_address(value))
            except ValueError:
                continue
    try:
        return _bucket_address(ipaddress.ip_address(fallback))
    except ValueError:
        return "unknown"


def _bucket_address(address):
    """One IPv6 user owns a whole /64, so count the block, not each address in it."""
    if address.version == 6:
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return str(address)


def client_ip():
    import streamlit as st
    try:
        headers, remote = st.context.headers, st.context.ip_address
    except Exception:
        headers, remote = {}, None
    address = pick_ip(headers, remote)
    if os.getenv("LOG_CLIENT_IP"):   # turn on once after deploying to check the right address is seen
        log.warning("client address %s from headers %s", re.sub(r"[.:][^.:]*[.:][^.:]*$", ".x.x", address),
                    sorted(k for k in dict(headers) if "ip" in k.lower() or "forward" in k.lower()))
    return address


def _key(ip):
    secret = os.getenv("RATE_LIMIT_SALT") or os.getenv("SUPABASE_SERVICE_KEY") or APP
    return hmac.new(secret.encode(), ip.encode(), hashlib.sha256).hexdigest()[:32]


# ---------------------------------------------------------------- counting
_memory = {}                # (bucket, window start) -> units used
_lock = threading.Lock()
_client = None


def _take_memory(buckets, windows, caps, units, now):
    with _lock:
        slots = [(b, int(now // w) * w) for b, w in zip(buckets, windows)]
        for i, (slot, cap) in enumerate(zip(slots, caps), 1):
            if _memory.get(slot, 0) + units > cap:
                return i
        for slot in slots:
            _memory[slot] = _memory.get(slot, 0) + units
        for old in [s for s in _memory if s[1] < now - 2 * DAY]:
            del _memory[old]
    return 0


def _take_supabase(buckets, windows, caps, units):
    global _client
    if _client is None:
        from supabase import create_client
        _client = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    args = {"p_buckets": buckets, "p_windows": windows, "p_limits": caps, "p_units": units}
    return int(_client.rpc(f"{APP}_take", args).execute().data)


def take(limits, units=1, ip=None):
    """Counts `units` and returns None, or counts nothing and returns a message saying why not."""
    limits = limits.from_env()
    who = _key(ip if ip is not None else client_ip())
    buckets = [f"burst:{who}", f"day:{who}", "site"]
    windows = [limits.burst_seconds, DAY, DAY]
    caps = [limits.burst, limits.daily, limits.site_daily]
    now = time.time()
    hit = None
    if os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_SERVICE_KEY"):
        try:
            hit = _take_supabase(buckets, windows, caps, units)
        except Exception as error:
            log.warning("limit store unavailable (%s), counting in memory", type(error).__name__)
    if hit is None:
        hit = _take_memory(buckets, windows, caps, units, now)
    if not hit:
        return None
    if units > caps[hit - 1]:
        return f"That is more than allowed at once. The limit is {caps[hit - 1]}."
    wait = int(windows[hit - 1] - now % windows[hit - 1])
    when = f"{wait // 3600 + 1} hours" if wait > 5400 else f"{wait // 60 + 1} minutes"
    if hit == 3:
        return f"This demo has reached its limit for today. Try again in about {when}."
    return f"You have reached the request limit. Try again in about {when}."


# ---------------------------------------------------------------- how many at once
class Busy(Exception):
    pass


_slots = {}


@contextmanager
def slot(name="run", size=2, wait=5.0):
    """Lets only `size` expensive jobs run at the same time across all visitors."""
    with _lock:
        gate = _slots.setdefault(name, threading.BoundedSemaphore(size))
    if not gate.acquire(timeout=wait):
        raise Busy("The server is busy with other requests. Try again in a moment.")
    try:
        yield
    finally:
        gate.release()
