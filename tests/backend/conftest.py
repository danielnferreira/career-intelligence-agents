import threading

import pytest
from career.app import create_app
from career.auth import authenticate
from career.models import Principal
from career.repository import AccountLocked
from career.service import Service
from fastapi.testclient import TestClient


class MemoryRepository:
    """Test double only. Never imported by application code."""

    def __init__(self):
        self.items = {}
        self.lock = threading.Lock()

    def get(self, p, kind, key):
        if kind == "@config":
            from career.models import Entity

            return self.items.get(("@global", kind, key), Entity(id=key, data={"paused": False}))
        item = self.items.get(("@global" if kind == "@quota" else p.tenant_id, kind, key))
        return item.model_copy(deep=True) if item else None

    def list(self, p, kind, after, limit):
        rows = [
            v
            for (tenant, collection, key), v in self.items.items()
            if tenant == p.tenant_id and collection == kind and key > after
        ]
        return sorted(rows, key=lambda row: row.id)[:limit]

    def atomic(self, p, kind, key, change, audit):
        target = f"{kind}/{key}"
        return self.transact(p, [target], lambda rows: {target: change(rows[target])})[target]

    def transact(self, p, keys, change, *, allow_locked=False):
        with self.lock:
            control = self.get(p, "control", "privacy")
            if not allow_locked and control and control.data.get("state") != "active":
                raise AccountLocked()
            rows = {
                key: self.get(p, *key.split("/"))
                for key in ["control/privacy", "control/runtime", *keys]
            }
            changes = change(rows)
            for key, value in changes.items():
                path = ("@global" if key.startswith("@") else p.tenant_id, *key.split("/"))
                if value is None:
                    self.items.pop(path, None)
                else:
                    self.items[path] = value.model_copy(deep=True)
            return changes

    def ai_paused(self):
        row = self.items.get(("@global", "@config", "ai_control"))
        return bool(row and row.data.get("paused", True))

    def query(self, p, kind, spec):
        def value(row, path):
            return (
                row.data.get(path[5:])
                if path.startswith("data.")
                else row.model_dump(mode="json")[path]
                if path in ("created_at", "updated_at")
                else getattr(row, path)
            )

        rows = self.list(p, kind, "", 10000)
        for path, op, wanted in spec.filters:

            def matches(row, path=path, op=op, wanted=wanted):
                found = value(row, path)
                if op == "==":
                    return found == wanted
                if op == "<=":
                    return found is not None and found <= wanted
                if op == ">=":
                    return found is not None and found >= wanted
                if op == "in":
                    return found in wanted
                return bool(set(found or []) & set(wanted))

            rows = [row for row in rows if matches(row)]
        rows.sort(key=lambda row: (value(row, spec.order), row.id), reverse=spec.descending)
        if spec.after:
            marker = (spec.after[spec.order], spec.after["id"])
            rows = [
                row
                for row in rows
                if (
                    (value(row, spec.order), row.id) < marker
                    if spec.descending
                    else (value(row, spec.order), row.id) > marker
                )
            ]
        return rows[: spec.limit]

    def aggregate(self, p, kind, filters, sums):
        from career.repository import QuerySpec

        rows = self.query(p, kind, QuerySpec(10000, filters))
        return {
            "count": len(rows),
            **{
                alias: sum(row.data.get(path.removeprefix("data."), 0) for row in rows)
                for alias, path in sums.items()
            },
        }

    def erase_page(self, p, limit=100):
        keys = [
            key for key in self.items if key[0] == p.tenant_id and key[1:] != ("control", "privacy")
        ][:limit]
        for key in keys:
            del self.items[key]
        return len(keys)


class MemoryStorage:
    def __init__(self):
        self.objects = {}

    def put_original(self, key, content):
        assert key not in self.objects or self.objects[key] == content
        self.objects[key] = content

    def read(self, key):
        return self.objects[key]

    def delete_prefix_page(self, prefix, limit=100):
        keys = [key for key in self.objects if key.startswith(prefix)][:limit]
        for key in keys:
            del self.objects[key]
        return len(keys)


@pytest.fixture
def repo():
    return MemoryRepository()


@pytest.fixture
def service(repo):
    return Service(
        repo, Principal(user_id="test-user", tenant_id="test-tenant"), "synthetic-test", False
    )


@pytest.fixture
def client(monkeypatch, repo):
    import career.app as module

    objects = MemoryStorage()
    monkeypatch.setattr(module, "repository", lambda: repo)
    monkeypatch.setattr(module, "storage", lambda: objects)
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: Principal(
        user_id="test-user", tenant_id="test-tenant"
    )
    with TestClient(app) as http:
        http.test_objects = objects
        http.test_app = app
        yield http
