"""An in-memory stand-in for the parts of the Supabase client that storage.py uses."""
import itertools
from datetime import datetime, timezone
from types import SimpleNamespace


class Query:
    def __init__(self, db, action="select", payload=None):
        self.db, self.action, self.payload = db, action, payload
        self.filters, self.wanted, self.sort, self.window, self.negate = [], None, None, None, False

    def select(self, columns):
        self.wanted = columns.split(",")
        return self

    def insert(self, row):
        self.action, self.payload = "insert", row
        return self

    def delete(self):
        self.action = "delete"
        return self

    def _filter(self, column, test):
        self.db.need(column)
        negate, self.negate = self.negate, False
        self.filters.append(lambda row: test(row.get(column)) != negate)
        return self

    def eq(self, column, value):
        return self._filter(column, lambda v: v == value)

    def lt(self, column, value):
        return self._filter(column, lambda v: v is not None and v < value)

    def gte(self, column, value):
        return self._filter(column, lambda v: v is not None and v >= value)

    def in_(self, column, values):
        return self._filter(column, lambda v: v in values)

    def is_(self, column, value):
        assert value == "null"
        return self._filter(column, lambda v: v is None)

    @property
    def not_(self):
        self.negate = True
        return self

    def order(self, column, desc=False):
        self.sort = (column, desc)
        return self

    def range(self, start, end):
        self.window = (start, end + 1)
        return self

    def limit(self, n):
        self.window = (0, n)
        return self

    def execute(self):
        if self.action == "insert":
            for column in self.payload:
                self.db.need(column)
            if self.db.fail_insert:
                raise ConnectionError("insert failed")
            row = {"id": str(next(self.db.ids)), "created_at": datetime.now(timezone.utc).isoformat(), **self.payload}
            self.db.rows.append(row)
            return SimpleNamespace(data=[row])
        found = [r for r in self.db.rows if all(f(r) for f in self.filters)]
        if self.action == "delete":
            assert self.filters, "a delete without a filter"
            self.db.rows = [r for r in self.db.rows if r not in found]
            return SimpleNamespace(data=found)
        if self.sort:
            found.sort(key=lambda r: r[self.sort[0]], reverse=self.sort[1])
        if self.window:
            found = found[slice(*self.window)]
        return SimpleNamespace(data=[{c: r.get(c) for c in self.wanted} for r in found])


class Bucket:
    def __init__(self):
        self.files = {}

    def upload(self, path, data, options=None):
        self.files[path] = data

    def remove(self, paths):
        for p in paths:
            self.files.pop(p, None)

    def download(self, path):
        return self.files[path]


class FakeSupabase:
    def __init__(self, new_columns=True):
        self.rows, self.ids, self.fail_insert = [], itertools.count(1), False
        self.bucket = Bucket()
        self.missing = set() if new_columns else {"visitor_id", "file_hash"}
        self.storage = SimpleNamespace(from_=lambda name: self.bucket)

    def need(self, column):
        if column in self.missing:
            raise RuntimeError(f"column invoice_reviews.{column} does not exist")

    def table(self, name):
        assert name == "invoice_reviews"
        return Query(self)
