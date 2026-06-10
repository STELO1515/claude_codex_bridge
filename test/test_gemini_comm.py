from __future__ import annotations

import json
from pathlib import Path

from ccb_protocol import is_done_text
from gemini_comm import GeminiLogReader


def _write_session(path: Path, *, messages: list[dict], session_id: str = "sid-1") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"sessionId": session_id, "messages": messages}
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")


def test_capture_state_finds_slugified_suffix_project_hash(tmp_path: Path) -> None:
    work_dir = tmp_path / "claude_code_bridge"
    work_dir.mkdir()
    root = tmp_path / "gemini-root"
    session_path = root / "claude-code-bridge-1" / "chats" / "session-a.json"
    _write_session(
        session_path,
        messages=[
            {"type": "user", "content": "hello"},
            {"type": "gemini", "id": "g1", "content": "world"},
        ],
    )

    reader = GeminiLogReader(root=root, work_dir=work_dir)
    state = reader.capture_state()

    assert state.get("session_path") == session_path
    assert int(state.get("msg_count") or 0) == 2


def test_wait_for_message_reads_reply_from_slugified_suffix_project_hash(tmp_path: Path) -> None:
    req_id = "20260222-161452-539-76463-1"
    work_dir = tmp_path / "claude_code_bridge"
    work_dir.mkdir()
    root = tmp_path / "gemini-root"
    session_path = root / "claude-code-bridge-1" / "chats" / "session-b.json"

    messages = [{"type": "user", "content": f"CCB_REQ_ID: {req_id}\nquestion"}]
    _write_session(session_path, messages=messages)

    reader = GeminiLogReader(root=root, work_dir=work_dir)
    state = reader.capture_state()

    messages.append({"type": "gemini", "id": "g2", "content": f"ok\nCCB_DONE: {req_id}"})
    _write_session(session_path, messages=messages)

    reply, new_state = reader.wait_for_message(state, timeout=0.5)

    assert reply is not None
    assert is_done_text(reply, req_id)
    assert new_state.get("session_path") == session_path


# ---------------------------------------------------------------------------
# Antigravity transcript parsing (CCB_DONE marker handling)
# ---------------------------------------------------------------------------


def test_antigravity_parse_preserves_done_marker() -> None:
    from gemini_comm import _parse_antigravity_transcript

    req_id = "20260610-120000-000-22222-1"
    transcript = "\n".join(
        [
            json.dumps({"type": "USER_INPUT", "content": f"CCB_REQ_ID: {req_id}\nquestion", "step_index": 0}),
            json.dumps({"type": "PLANNER_RESPONSE", "content": f"answer body\nCCB_DONE: {req_id}", "step_index": 1}),
        ]
    )

    payload = _parse_antigravity_transcript(transcript)

    assert payload is not None
    replies = [m for m in payload["messages"] if m["type"] == "gemini"]
    assert len(replies) == 1
    # The marker must survive parsing: the askd adapter confirms completion
    # via is_done_text() on this content (the 2026-06-09 false-incomplete bug
    # was caused by stripping it here).
    assert f"CCB_DONE: {req_id}" in replies[0]["content"]
    assert is_done_text(replies[0]["content"], req_id)


def test_antigravity_parse_skips_streaming_marker_less_response() -> None:
    from gemini_comm import _parse_antigravity_transcript

    transcript = "\n".join(
        [
            json.dumps({"type": "USER_INPUT", "content": "question", "step_index": 0}),
            json.dumps({"type": "PLANNER_RESPONSE", "content": "still streaming...", "step_index": 1}),
        ]
    )

    payload = _parse_antigravity_transcript(transcript)

    assert payload is not None
    assert [m for m in payload["messages"] if m["type"] == "gemini"] == []


def test_antigravity_parse_tolerates_malformed_lines() -> None:
    from gemini_comm import _parse_antigravity_transcript

    req_id = "20260610-120000-000-22222-2"
    transcript = "\n".join(
        [
            "not json at all",
            '{"type": "PLANNER_RESPONSE", "content": "half-written',
            json.dumps({"type": "PLANNER_RESPONSE", "content": f"done body\nCCB_DONE: {req_id}", "step_index": 3}),
        ]
    )

    payload = _parse_antigravity_transcript(transcript)

    assert payload is not None
    replies = [m for m in payload["messages"] if m["type"] == "gemini"]
    assert len(replies) == 1
    assert is_done_text(replies[0]["content"], req_id)


def test_latest_message_strips_done_marker_for_display(tmp_path: Path) -> None:
    req_id = "20260610-120000-000-22222-3"
    work_dir = tmp_path / "claude_code_bridge"
    work_dir.mkdir()
    root = tmp_path / "gemini-root"
    session_path = root / "claude-code-bridge-1" / "chats" / "session-d.json"
    _write_session(
        session_path,
        messages=[
            {"type": "user", "content": f"CCB_REQ_ID: {req_id}\nquestion"},
            {"type": "gemini", "id": "g9", "content": f"clean answer\nCCB_DONE: {req_id}"},
        ],
    )

    reader = GeminiLogReader(root=root, work_dir=work_dir)

    assert reader.latest_message() == "clean answer"
    conversations = reader.latest_conversations(1)
    assert len(conversations) == 1
    assert conversations[0][1] == "clean answer"
