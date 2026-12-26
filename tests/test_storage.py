"""Private history, Clear history and the 7 day purge, against a fake Supabase."""
from datetime import datetime, timedelta, timezone

import pytest

from fakes import FakeSupabase
from gate import storage

RECORD = {"invoice_id": "INV-001"}
REPORT = {"recommendation": "approve"}


@pytest.fixture
def db(monkeypatch):
    fake = FakeSupabase()
    monkeypatch.setenv("SUPABASE_URL", "http://fake.invalid")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "fake")
    monkeypatch.setattr(storage, "_client", fake)
    return fake


def save(visitor, file_hash="h1", pdf=b"%PDF", record=RECORD, **extra):
    return storage.save_review(pdf, "a.pdf", record, REPORT, "pdf-ai", visitor, file_hash, **extra)


def old_row(db, visitor, days):
    path = f"old-{len(db.rows)}/x.pdf"
    db.bucket.files[path] = b"x"
    db.rows.append({"id": str(next(db.ids)), "visitor_id": visitor, "file_path": path,
                    "created_at": (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()})


def test_one_visitor_never_sees_another(db):
    save("alice", "h1")
    save("bob", "h2")
    rows, error = storage.recent_reviews("alice")
    assert error is None and len(rows) == 1
    assert rows[0]["file_path"] == db.rows[0]["file_path"]
    assert storage.recent_reviews("carol") == ([], None)
    assert storage.recent_reviews("") == ([], None)


def test_clear_history_removes_only_your_own_rows_and_files(db):
    save("alice", "h1")
    save("alice", "h2")
    save("bob", "h1")
    ok, message = storage.clear_history("alice")
    assert ok and message == "Deleted 2 saved reviews."
    assert [r["visitor_id"] for r in db.rows] == ["bob"]
    assert list(db.bucket.files) == [db.rows[0]["file_path"]]


def test_the_same_file_is_saved_once_per_visitor(db):
    assert save("alice")[0] and save("alice") == (True, "Already in your history.")
    assert save("bob")[0]
    assert len(db.rows) == 2 and len(db.bucket.files) == 2


def test_purge_takes_old_visitor_rows_and_leaves_rows_without_a_visitor(db):
    old_row(db, "alice", 8)
    old_row(db, "alice", 6)
    old_row(db, None, 400)     # saved before history was private: never deleted
    assert storage.purge_old() == 1
    assert [r["visitor_id"] for r in db.rows] == ["alice", None]
    assert len(db.bucket.files) == 2
    assert storage.purge_old() == 0     # at most once an hour


def test_old_rows_without_a_visitor_are_never_listed_or_cleared(db):
    old_row(db, None, 1)
    assert storage.recent_reviews("alice") == ([], None)
    assert storage.clear_history("alice")[0] and len(db.rows) == 1


def test_before_the_new_sql_is_run_nothing_is_saved_listed_or_crashes(monkeypatch, db):
    db.missing = {"visitor_id", "file_hash"}
    db.rows.append({"id": "9", "file_path": "someone-else.pdf"})
    ok, message = save("alice")
    assert not ok and "supabase_setup.sql" in message
    assert db.bucket.files == {}, "no file may be uploaded without a row"
    rows, error = storage.recent_reviews("alice")
    assert rows == [] and "supabase_setup.sql" in error       # never an unfiltered list
    assert not storage.clear_history("alice")[0] and len(db.rows) == 1


def test_a_failed_insert_leaves_no_file_behind(db):
    db.fail_insert = True
    assert not save("alice")[0]
    assert db.bucket.files == {}


def test_the_limit_is_asked_before_anything_new_is_written(db):
    assert save("alice", allow=lambda: False) == (False, "Not saved: the request limit was reached.")
    assert db.rows == [] and db.bucket.files == {}


def test_a_document_cannot_choose_the_file_path(db):
    save("alice", record={"invoice_id": "../../etc/x y"})
    folder, name = db.rows[0]["file_path"].split("/")
    assert name == "etc-x-y.pdf"


def test_show_more_pages_through_the_list(db):
    for n in range(12):
        save("alice", f"h{n}", pdf=None)
    first, _ = storage.recent_reviews("alice", 10, 0)
    assert len(first) == 11            # one extra says there is more
    rest, _ = storage.recent_reviews("alice", 10, 10)
    assert len(rest) == 2


def test_the_real_query_builder_understands_the_purge_filter():
    from postgrest import SyncPostgrestClient
    query = (SyncPostgrestClient("http://fake.invalid").from_("invoice_reviews").select("id,file_path")
             .not_.is_("visitor_id", "null").lt("created_at", "2026-01-01").limit(100))
    params = str(getattr(query, "params", None) or query.request.params)
    assert "visitor_id=not.is.null" in params and "created_at=lt.2026-01-01" in params
