# -*- coding: utf-8 -*-
"""P0 跨数据源 transcript 读取收敛回归测试。

被测对象：
  * scripts/ca_sessions.py  collect_task_types(source=..., start_date=..., end_date=...)
  * scripts/ca_sources.py   get_session_content / get_session_artifact_fingerprint 窗口裁剪
  * scripts/ca_collect.py   各源分发时透传 source 与报告窗口

白盒手段：monkeypatch ca_sources.PROJECTS_DIR / SESSIONS_DIR 到 tmp_path，
不读也不写用户真实会话目录。
"""

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import allure

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"
for _p in (str(REPO), str(SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ca_sessions  # noqa: E402
import ca_sources  # noqa: E402

pytestmark = pytest.mark.unit

CWD = "C:/Users/elisa/test"
WIN_START = "2026-11-01"
WIN_END = "2026-11-30"


def _ts_ms(year, month, day):
    """当日 12:00 UTC（东八区 20:00）：日内换算不会跨日。"""
    return int(datetime(year, month, day, 12, 0, tzinfo=timezone.utc).timestamp() * 1000)


def _message(ts_ms, text):
    return {
        "timestamp": ts_ms,
        "type": "message",
        "role": "user",
        "content": [{"type": "input_text", "text": text}],
    }


def _plant_transcript(tmp_path, monkeypatch, session_id, records):
    projects = tmp_path / "projects"
    project = projects / ca_sources._transform_cwd(CWD)
    project.mkdir(parents=True, exist_ok=True)
    sessions = tmp_path / "sessions"
    sessions.mkdir(exist_ok=True)
    f = project / f"{session_id}.jsonl"
    f.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records),
        encoding="utf-8",
    )
    monkeypatch.setattr(ca_sources, "PROJECTS_DIR", projects)
    monkeypatch.setattr(ca_sources, "SESSIONS_DIR", sessions)
    return f


def _load_collect():
    spec = importlib.util.spec_from_file_location(
        "ca_collect_p0_unit", SCRIPTS / "ca_collect.py"
    )
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@allure.feature("P0 跨源读取收敛")
@allure.title("非 WorkBuddy 源不读 WorkBuddy transcript")
@pytest.mark.parametrize(
    "source", ["claude-code", "codex", "qwenwork", "dumate", "generic"]
)
def test_non_workbuddy_source_never_reads_transcript(tmp_path, monkeypatch, source):
    _plant_transcript(
        tmp_path,
        monkeypatch,
        "sess-x1",
        [_message(_ts_ms(2026, 11, 10), "帮我修复 bug 并编写代码")],
    )

    def _must_not_read(*args, **kwargs):
        raise AssertionError("非 WorkBuddy 源不得读取 WorkBuddy transcript")

    monkeypatch.setattr(ca_sessions, "get_session_content", _must_not_read)
    monkeypatch.setattr(ca_sessions, "get_session_artifact_fingerprint", _must_not_read)

    sessions = [
        {"id": "sess-x1", "cwd": CWD, "title": "帮我修复 bug", "_dialogue_text": ""}
    ]
    task_map = ca_sessions.collect_task_types(
        sessions, source=source, start_date=WIN_START, end_date=WIN_END
    )
    assert task_map["sess-x1"]
    assert "_task_confidence" in sessions[0]


@allure.feature("P0 跨源读取收敛")
@allure.title("非 WorkBuddy 源用 _dialogue_text 兜底分类")
def test_non_workbuddy_source_classifies_by_dialogue_text(monkeypatch):
    monkeypatch.setattr(ca_sessions, "get_session_content", lambda *a, **k: "")
    monkeypatch.setattr(ca_sessions, "get_session_artifact_fingerprint", lambda *a, **k: "")
    sessions = [
        {"id": "s1", "cwd": "", "title": "", "_dialogue_text": "帮我用 python 写代码实现一个爬虫"}
    ]
    ca_sessions.collect_task_types(sessions, source="claude-code")
    assert sessions[0]["task_type"] == "代码开发"


@allure.feature("P0 跨源读取收敛")
@allure.title("WorkBuddy 源读 transcript 时透传报告窗口")
def test_workbuddy_source_passes_window_to_readers(monkeypatch):
    seen = {}

    def fake_content(session_id, cwd, **kwargs):
        seen["content"] = kwargs
        return ""

    def fake_artifacts(session_id, cwd, **kwargs):
        seen["artifacts"] = kwargs
        return ""

    monkeypatch.setattr(ca_sessions, "get_session_content", fake_content)
    monkeypatch.setattr(ca_sessions, "get_session_artifact_fingerprint", fake_artifacts)
    sessions = [{"id": "s1", "cwd": CWD, "title": "写代码"}]
    ca_sessions.collect_task_types(
        sessions, source="workbuddy", start_date=WIN_START, end_date=WIN_END
    )
    expect = {"start_date": WIN_START, "end_date": WIN_END}
    assert seen["content"] == expect
    assert seen["artifacts"] == expect


@allure.feature("P0 跨源读取收敛")
@allure.title("P2-1：缺省 source=None 不读 transcript（fail-closed）")
def test_default_source_fail_closed(monkeypatch):
    called = []

    def fake_content(session_id, cwd, **kwargs):
        called.append("content")
        return ""

    def fake_artifacts(session_id, cwd, **kwargs):
        called.append("artifacts")
        return ""

    monkeypatch.setattr(ca_sessions, "get_session_content", fake_content)
    monkeypatch.setattr(ca_sessions, "get_session_artifact_fingerprint", fake_artifacts)
    ca_sessions.collect_task_types([{"id": "s1", "cwd": CWD, "title": "写代码"}])
    # P2-1：默认 source=None 不再读 transcript（fail-closed），只有显式 source="workbuddy" 才读
    assert "content" not in called, "source=None 不应读 transcript"
    assert "artifacts" not in called, "source=None 不应读 transcript 指纹"


@allure.feature("P0 跨源读取收敛")
@allure.title("get_session_content 只纳入窗口内的行，缺时间戳不误删")
def test_get_session_content_filters_out_of_window_lines(tmp_path, monkeypatch):
    records = [
        _message(_ts_ms(2026, 11, 10), "帮我用 python 编写代码"),
        _message(_ts_ms(2026, 1, 15), "帮我做红烧肉菜谱"),
        {
            "type": "message",
            "role": "user",
            "content": [{"type": "input_text", "text": "无时间戳的行"}],
        },
    ]
    _plant_transcript(tmp_path, monkeypatch, "sess-win", records)

    windowed = ca_sources.get_session_content(
        "sess-win", CWD, start_date=WIN_START, end_date=WIN_END
    )
    assert "python" in windowed
    assert "红烧肉" not in windowed
    assert "无时间戳的行" in windowed

    full = ca_sources.get_session_content("sess-win", CWD)
    assert "红烧肉" in full


@allure.feature("P0 跨源读取收敛")
@allure.title("get_session_artifact_fingerprint 同样按窗口裁剪")
def test_artifact_fingerprint_filters_out_of_window_lines(tmp_path, monkeypatch):
    records = [
        {
            "timestamp": _ts_ms(2026, 11, 10),
            "type": "function_call",
            "name": "ImageGen",
            "arguments": {},
        },
        {
            "timestamp": _ts_ms(2026, 1, 15),
            "type": "file-history-snapshot",
            "snapshot": {"trackedFileBackups": {"old.mp4": {}}},
        },
    ]
    _plant_transcript(tmp_path, monkeypatch, "sess-art", records)

    windowed = ca_sources.get_session_artifact_fingerprint(
        "sess-art", CWD, start_date=WIN_START, end_date=WIN_END
    )
    assert "imagegen" in windowed
    assert "old.mp4" not in windowed

    full = ca_sources.get_session_artifact_fingerprint("sess-art", CWD)
    assert "old.mp4" in full


@allure.feature("P0 跨源读取收敛")
@allure.title("generic 分发把 source 与窗口透传给 collect_task_types")
def test_collect_generic_forwards_source(monkeypatch):
    mod = _load_collect()
    db = {
        "sessions": [{"id": "s1", "model": "m"}],
        "automation_runs": [],
        "session_credits": [],
        "_meta": {},
    }
    monkeypatch.setattr("adapters.generic.SUPPORTS_COST", False, raising=False)
    monkeypatch.setattr("adapters.generic.collect_generic", lambda s, e: ([], db))
    seen = {}

    def fake(sessions, classifier=None, **kwargs):
        seen["kwargs"] = kwargs
        return {"s1": "问答"}

    monkeypatch.setattr(mod, "collect_task_types", fake)
    mod.collect_from_source(SimpleNamespace(source="generic"), WIN_START, WIN_END, None)
    assert seen["kwargs"] == {
        "source": "generic",
        "start_date": WIN_START,
        "end_date": WIN_END,
    }


@allure.feature("P0 跨源读取收敛")
@allure.title("WorkBuddy 三步时序透传 source='workbuddy' 与窗口")
def test_collect_workbuddy_forwards_source(monkeypatch):
    mod = _load_collect()
    db = {
        "sessions": [{"id": "s1", "model": "m"}],
        "automation_runs": [],
        "session_credits": [],
    }
    monkeypatch.setattr(mod, "collect_db_data", lambda s, e: db)
    monkeypatch.setattr(mod, "collect_traces", lambda s, e, m, stats=None: [])
    monkeypatch.setattr(mod, "collect_skill_usage", lambda s, e: {})
    monkeypatch.setattr(mod, "collect_session_outputs", lambda s, e: ([], {}))
    seen = {}

    def fake(sessions, classifier=None, **kwargs):
        seen["kwargs"] = kwargs
        return {}

    monkeypatch.setattr(mod, "collect_task_types", fake)
    mod.collect_workbuddy_bundle(WIN_START, WIN_END, None)
    assert seen["kwargs"] == {
        "source": "workbuddy",
        "start_date": WIN_START,
        "end_date": WIN_END,
    }
