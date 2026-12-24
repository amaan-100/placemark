"""Error tracking is off by default and reports through Sentry only with a DSN."""

import asyncio
import sys
import types

import pytest

from app import errors, observability
from app.config import settings


@pytest.fixture(autouse=True)
def _reset_tracking(monkeypatch):
    monkeypatch.setattr(observability, "_active", False)
    monkeypatch.setattr(settings, "sentry_dsn", "")
    yield
    # monkeypatch restores the module state after each test


def test_error_tracking_is_off_without_a_dsn(monkeypatch):
    calls = []

    fake = types.ModuleType("sentry_sdk")

    def fail_init(**kwargs):
        calls.append(kwargs)

    fake.init = fail_init
    monkeypatch.setitem(sys.modules, "sentry_sdk", fake)

    assert observability.init_error_tracking() is False
    assert observability.is_active() is False
    assert calls == []
    # Capturing without a DSN is a harmless no-op.
    observability.capture_exception(RuntimeError("boom"), request_id="req-1")


def test_error_tracking_initialises_sentry_when_dsn_is_set(monkeypatch):
    class FakeScope:
        def __init__(self):
            self.tags = {}

        def set_tag(self, key, value):
            self.tags[key] = value

    class FakeSentry(types.ModuleType):
        def __init__(self):
            super().__init__("sentry_sdk")
            self.init_kwargs = None
            self.captured = []
            self.scopes = []

        def init(self, **kwargs):
            self.init_kwargs = kwargs

        def push_scope(self):
            scope = FakeScope()
            self.scopes.append(scope)

            class _Ctx:
                def __enter__(self_inner):
                    return scope

                def __exit__(self_inner, *args):
                    return False

            return _Ctx()

        def capture_exception(self, error):
            self.captured.append(error)

    fake = FakeSentry()
    monkeypatch.setitem(sys.modules, "sentry_sdk", fake)
    monkeypatch.setattr(settings, "sentry_dsn", "https://key@example.invalid/1")

    assert observability.init_error_tracking() is True
    assert observability.is_active() is True
    assert observability.init_error_tracking() is True, "init is idempotent"

    assert fake.init_kwargs["dsn"] == "https://key@example.invalid/1"
    assert fake.init_kwargs["send_default_pii"] is False
    assert fake.init_kwargs["traces_sample_rate"] == 0.0
    assert fake.init_kwargs["auto_enabling_integrations"] is False
    assert fake.init_kwargs["default_integrations"] is False

    error = RuntimeError("kaboom")
    observability.capture_exception(
        error, request_id="req-1", method="GET", path="/api/boom"
    )
    assert fake.captured == [error]
    assert fake.scopes[0].tags == {
        "request_id": "req-1",
        "method": "GET",
        "path": "/api/boom",
    }


def test_unhandled_error_handler_reports_the_error(monkeypatch):
    captured = {}

    def fake_capture(exc, **kwargs):
        captured["exc"] = exc
        captured.update(kwargs)

    monkeypatch.setattr(errors, "capture_exception", fake_capture)

    class _Url:
        path = "/api/boom"

    class _State:
        request_id = "req-abc"

    class _Request:
        method = "POST"
        url = _Url()
        state = _State()

    error = RuntimeError("boom")
    response = asyncio.run(errors.unhandled_error_handler(_Request(), error))

    assert response.status_code == 500
    assert captured["exc"] is error
    assert captured["request_id"] == "req-abc"
    assert captured["method"] == "POST"
    assert captured["path"] == "/api/boom"
