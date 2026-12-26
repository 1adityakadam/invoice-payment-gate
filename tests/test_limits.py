"""Rate limits, counted in memory."""
import pytest

from gate import intake, limits

SMALL = limits.Limits(burst=2, burst_seconds=600, daily=3, site_daily=5)


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for name in ("SUPABASE_URL", "SUPABASE_SERVICE_KEY", "LIMIT_BURST", "LIMIT_BURST_SECONDS", "LIMIT_DAILY",
                 "LIMIT_SITE_DAILY", "CLIENT_IP_HEADER"):
        monkeypatch.delenv(name, raising=False)
    limits._memory.clear()


def test_same_address_stays_blocked_whatever_the_session():
    assert limits.take(SMALL, ip="1.1.1.1") is None and limits.take(SMALL, ip="1.1.1.1") is None
    assert "limit" in limits.take(SMALL, ip="1.1.1.1")   # nothing about the browser is consulted


def test_daily_cap_outlasts_the_burst_window(monkeypatch):
    now = [86400 * 10.0]
    monkeypatch.setattr(limits.time, "time", lambda: now[0])
    assert limits.take(SMALL, 2, ip="1.1.1.1") is None
    now[0] += 700
    assert limits.take(SMALL, 1, ip="1.1.1.1") is None
    now[0] += 700
    assert "hours" in limits.take(SMALL, ip="1.1.1.1")


def test_site_cap_holds_when_the_address_changes():
    for n in range(5):
        assert limits.take(SMALL, ip=f"2.2.2.{n}") is None
    assert "today" in limits.take(SMALL, ip="9.9.9.9")


def test_a_refused_request_is_not_counted():
    assert "at once" in limits.take(SMALL, 3, ip="1.1.1.1")
    assert limits.take(SMALL, 2, ip="1.1.1.1") is None


def test_a_broken_store_falls_back_to_memory(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "http://invalid")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "x")

    def broken(*args):
        raise ConnectionError

    monkeypatch.setattr(limits, "_take_supabase", broken)
    assert limits.take(SMALL, 2, ip="1.1.1.1") is None
    assert limits.take(SMALL, ip="1.1.1.1")


def test_address_comes_from_proxy_headers_and_ipv6_is_grouped():
    assert limits.pick_ip({"X-Forwarded-For": "3.3.3.3, 10.0.0.1"}, "10.0.0.2") == "3.3.3.3"
    assert limits.pick_ip({"CF-Connecting-IP": "4.4.4.4", "X-Forwarded-For": "3.3.3.3"}) == "4.4.4.4"
    assert limits.pick_ip({"X-Forwarded-For": "junk"}, "5.5.5.5") == "5.5.5.5"
    assert limits.pick_ip({}, None) == "unknown"
    assert limits.pick_ip({}, "2001:db8::1") == limits.pick_ip({}, "2001:db8::ffff")


def test_only_so_many_jobs_run_at_once():
    with limits.slot("t", size=1, wait=0):
        with pytest.raises(limits.Busy):
            with limits.slot("t", size=1, wait=0):
                pass
    with limits.slot("t", size=1, wait=0):
        pass


def test_a_new_browser_session_on_the_same_address_is_still_blocked(monkeypatch):
    monkeypatch.setenv("LIMIT_BURST", "2")
    assert intake.Charge("7.7.7.7")() and intake.Charge("7.7.7.7")()
    fresh = intake.Charge("7.7.7.7")        # nothing carries over from a session, cookie or cache
    assert not fresh() and "limit" in fresh.refused


def test_one_document_is_counted_once(monkeypatch):
    monkeypatch.setenv("LIMIT_BURST", "1")
    charge = intake.Charge("8.8.8.8")
    assert charge() and charge() and not intake.Charge("8.8.8.8")()
