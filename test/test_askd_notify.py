"""Tests for notify (fire-and-forget) mode through the unified askd daemon.

Covers:
- daemon-level immediate ack for requests carrying notify=true
- the real GeminiAdapter fast path (no reply wait, raw vs wrapped prompt)
- worker throughput: a normal request queued behind a notify request on the
  same session worker completes promptly
- static guarantee that every unified adapter implements the no_wrap and
  notify handling (the edit is mechanical across 8 files; this keeps it honest)
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Optional

from askd.adapters.base import (
    BaseProviderAdapter,
    ProviderRequest,
    ProviderResult,
    QueuedTask,
)
from askd.daemon import UnifiedAskDaemon, _UnifiedWorkerPool
from askd.registry import ProviderRegistry
from providers import GASKD_SPEC

REQ_ID = "20260610-120000-000-11111-1"


def _provider_request(message: str = "hello", **overrides: Any) -> ProviderRequest:
    kwargs: dict[str, Any] = dict(
        client_id="c-1",
        work_dir="/tmp",
        timeout_s=30.0,
        quiet=False,
        message=message,
        caller="claude",
    )
    kwargs.update(overrides)
    return ProviderRequest(**kwargs)


def _queued_task(req: ProviderRequest, req_id: str = REQ_ID) -> QueuedTask:
    return QueuedTask(
        request=req,
        created_ms=0,
        req_id=req_id,
        done_event=threading.Event(),
        cancel_event=threading.Event(),
    )


# ---------------------------------------------------------------------------
# Daemon-level ack
# ---------------------------------------------------------------------------


class _BlockingAdapter(BaseProviderAdapter):
    """Stub adapter whose handle_task blocks until released."""

    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()

    @property
    def key(self) -> str:
        return "gemini"

    @property
    def spec(self):
        return GASKD_SPEC

    @property
    def session_filename(self) -> str:
        return ".stub-session"

    def load_session(self, work_dir: Path, instance: Optional[str] = None):
        return None

    def compute_session_key(self, session: Any, instance: Optional[str] = None) -> str:
        return "gemini:stub"

    def handle_task(self, task: QueuedTask) -> ProviderResult:
        self.started.set()
        self.release.wait(timeout=10)
        return ProviderResult(
            exit_code=0,
            reply="done",
            req_id=task.req_id,
            session_key="gemini:stub",
            done_seen=True,
        )


def _request_msg(**overrides: Any) -> dict:
    msg: dict[str, Any] = {
        "type": "ask.request",
        "v": 1,
        "id": "client-1",
        "provider": "gemini",
        "work_dir": "/tmp",
        "timeout_s": 30.0,
        "message": "hello",
        "caller": "claude",
    }
    msg.update(overrides)
    return msg


def test_handle_request_notify_acks_immediately(tmp_path: Path) -> None:
    adapter = _BlockingAdapter()
    registry = ProviderRegistry()
    registry.register(adapter)
    daemon = UnifiedAskDaemon(state_file=tmp_path / "askd.json", registry=registry)

    start = time.time()
    resp = daemon._handle_request(_request_msg(notify=True))
    elapsed = time.time() - start

    try:
        assert resp["exit_code"] == 0
        assert "[CCB_NOTIFY_SUBMITTED]" in resp["reply"]
        # Immediate ack: nowhere near the 30s request timeout even though the
        # adapter is still blocked.
        assert elapsed < 2.0
        # The task really was queued and started.
        assert adapter.started.wait(timeout=5.0)
    finally:
        adapter.release.set()


def test_handle_request_without_notify_waits_for_result(tmp_path: Path) -> None:
    adapter = _BlockingAdapter()
    adapter.release.set()  # complete instantly
    registry = ProviderRegistry()
    registry.register(adapter)
    daemon = UnifiedAskDaemon(state_file=tmp_path / "askd.json", registry=registry)

    resp = daemon._handle_request(_request_msg())

    assert resp["exit_code"] == 0
    assert resp["reply"] == "done"


# ---------------------------------------------------------------------------
# Real GeminiAdapter fast path (mocked session/backend/log reader)
# ---------------------------------------------------------------------------


class _FakeBackend:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send_text(self, pane_id: str, text: str) -> None:
        self.sent.append((pane_id, text))

    def is_alive(self, pane_id: str) -> bool:
        return True


class _FakeSession:
    def __init__(self, work_dir: Path) -> None:
        self.data: dict = {}
        self.work_dir = str(work_dir)
        self.gemini_session_path = None

    def ensure_pane(self):
        return True, "pane-1"


class _FakeLogReader:
    """Echoes a CCB_DONE reply for whatever req_id was last sent to the pane."""

    def __init__(self, backend: _FakeBackend) -> None:
        self._backend = backend

    def capture_state(self) -> dict:
        return {"msg_count": 0, "session_path": None}

    def set_preferred_session(self, path: Path) -> None:
        pass

    def wait_for_message(self, state: dict, timeout: float):
        for _pane, text in reversed(self._backend.sent):
            first = text.splitlines()[0] if text.splitlines() else ""
            if first.startswith("CCB_REQ_ID:"):
                req_id = first.split(":", 1)[1].strip()
                return f"ok\nCCB_DONE: {req_id}", dict(state)
        return None, dict(state)


def _patched_gemini_adapter(monkeypatch, tmp_path: Path):
    import askd.adapters.gemini as gem_mod

    backend = _FakeBackend()
    session = _FakeSession(tmp_path)
    monkeypatch.setenv("CCB_COMPLETION_HOOK_ENABLED", "0")
    monkeypatch.setenv("CCB_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setattr(gem_mod, "load_project_session", lambda wd, instance=None: session)
    monkeypatch.setattr(gem_mod, "compute_session_key", lambda s, instance=None: "gemini:test")
    monkeypatch.setattr(gem_mod, "get_backend_for_session", lambda data: backend)
    monkeypatch.setattr(gem_mod, "GeminiLogReader", lambda work_dir: _FakeLogReader(backend))
    return gem_mod.GeminiAdapter(), backend


def test_gemini_adapter_notify_returns_after_send(monkeypatch, tmp_path: Path) -> None:
    adapter, backend = _patched_gemini_adapter(monkeypatch, tmp_path)
    task = _queued_task(_provider_request("fyi message", notify=True, timeout_s=60.0))

    start = time.time()
    result = adapter.handle_task(task)
    elapsed = time.time() - start

    assert result.exit_code == 0
    assert result.reply == "[CCB_NOTIFY_SENT]"
    assert result.done_seen is True
    # No reply wait: nowhere near the 60s request timeout.
    assert elapsed < 2.0
    # The message was wrapped (default) and delivered to the pane.
    assert len(backend.sent) == 1
    assert "fyi message" in backend.sent[0][1]
    assert backend.sent[0][1].startswith("CCB_REQ_ID:")


def test_gemini_adapter_notify_no_wrap_sends_raw_message(monkeypatch, tmp_path: Path) -> None:
    adapter, backend = _patched_gemini_adapter(monkeypatch, tmp_path)
    task = _queued_task(_provider_request("raw note", notify=True, no_wrap=True))

    result = adapter.handle_task(task)

    assert result.reply == "[CCB_NOTIFY_SENT]"
    assert backend.sent == [("pane-1", "raw note")]


def test_gemini_adapter_normal_request_still_waits_for_done(monkeypatch, tmp_path: Path) -> None:
    adapter, backend = _patched_gemini_adapter(monkeypatch, tmp_path)
    task = _queued_task(_provider_request("real question", timeout_s=10.0))

    result = adapter.handle_task(task)

    assert result.exit_code == 0
    assert result.done_seen is True
    assert result.reply == "ok"


def test_normal_request_not_blocked_behind_notify(monkeypatch, tmp_path: Path) -> None:
    """A notify task must not occupy the per-session worker.

    The notify request carries a 120s timeout; if its adapter call waited for
    a reply, the normal request queued behind it on the same session worker
    could not finish within the 10s assertion window below.
    """
    adapter, backend = _patched_gemini_adapter(monkeypatch, tmp_path)
    registry = ProviderRegistry()
    registry.register(adapter)
    pool = _UnifiedWorkerPool(registry)

    notify_task = pool.submit(
        "gemini", _provider_request("fyi", notify=True, no_wrap=True, timeout_s=120.0)
    )
    normal_task = pool.submit("gemini", _provider_request("question", timeout_s=120.0))
    assert notify_task is not None and normal_task is not None

    assert normal_task.done_event.wait(timeout=10.0), "normal request starved behind notify"
    assert normal_task.result is not None
    assert normal_task.result.done_seen is True
    assert notify_task.done_event.wait(timeout=1.0)
    assert notify_task.result is not None
    assert notify_task.result.reply == "[CCB_NOTIFY_SENT]"


# ---------------------------------------------------------------------------
# Static coverage: every adapter implements the mechanical edit
# ---------------------------------------------------------------------------

_ADAPTER_FILES = (
    "claude.py",
    "codebuddy.py",
    "codex.py",
    "copilot.py",
    "droid.py",
    "gemini.py",
    "opencode.py",
    "qwen.py",
)


def test_every_adapter_handles_no_wrap_and_notify() -> None:
    adapters_dir = Path(__file__).resolve().parents[1] / "lib" / "askd" / "adapters"
    for name in _ADAPTER_FILES:
        src = (adapters_dir / name).read_text(encoding="utf-8")
        assert "if req.no_wrap:" in src, f"{name}: missing no_wrap prompt selection"
        assert "if req.notify:" in src, f"{name}: missing notify fast path"
        assert "[CCB_NOTIFY_SENT]" in src, f"{name}: missing notify result reply"
