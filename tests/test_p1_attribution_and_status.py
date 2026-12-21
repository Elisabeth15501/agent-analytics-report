# -*- coding: utf-8 -*-
"""P1 回归测试：OpenCode 会话累计口径标注 + QwenWork 状态派生。

覆盖：
  * generic 的 OpenCode 两个 reader：trace 带 _period_usage / _window_attribution /
    _period_usage_note，数值不变、tokens_source 值域不变；
  * collect_generic meta 清点 session_window_attribution，报告 md/html 出脚注；
  * 非 OpenCode 数据源不出现口径标注字段（零漂移）；
  * qwenwork：trace 状态 / 会话状态由 run 日志 stop_reason 派生，
    不再硬编码 success / completed（success / error / interrupted / unknown 四类）。
"""

import json
import sqlite3
import sys
from pathlib import Path

import pytest
import allure

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"
for _p in (str(REPO), str(SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import adapters.generic as G  # noqa: E402
import adapters.qwenwork as Q  # noqa: E402

pytestmark = pytest.mark.unit

WIN_START, WIN_END = "2026-02-01", "2026-02-28"
TOK_MS = 1771322400000  # 2026-02-16 前后的合法毫秒时间戳


# ───────────────── A. generic OpenCode 会话累计口径 ─────────────────

def _make_opencode_current(path):
    con = sqlite3.connect(str(path))
    con.executescript(
        "CREATE TABLE session_v2 (id TEXT, time_created INT, tokens_input INT, "
        "tokens_output INT, tokens_reasoning INT, tokens_cache_read INT, "
        "tokens_cache_write INT);"
        "CREATE TABLE session_message (id TEXT, session_id TEXT, data TEXT);"
        "INSERT INTO session_v2 VALUES ('s1', %d, 1000, 200, 0, 0, 0);"
        "INSERT INTO session_message VALUES ('m1', 's1', '{\"modelID\":\"gpt-x\"}');"
        "INSERT INTO session_message VALUES ('m2', 's1', '{\"modelID\":\"gpt-x\"}');"
        % TOK_MS
    )
    con.commit()
    con.close()


def _make_opencode_legacy(path):
    con = sqlite3.connect(str(path))
    con.executescript(
        "CREATE TABLE session (id TEXT, prompt_tokens INT, completion_tokens INT, "
        "time_created INT);"
        "CREATE TABLE message (id TEXT, session_id TEXT, data TEXT);"
        "INSERT INTO session VALUES ('s2', 300, 40, %d);"
        "INSERT INTO message VALUES ('m1', 's2', '{\"modelID\":\"gpt-y\"}');"
        % TOK_MS
    )
    con.commit()
    con.close()


@allure.feature("P1 口径与状态")
@allure.title("OpenCode current reader 标注会话累计口径，数值不变")
def test_opencode_current_marks_session_cumulative(tmp_path):
    db = tmp_path / "opencode.db"
    _make_opencode_current(db)
    con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        traces = G._read_opencode_current(con, "2026-02-16", "2026-02-18")
    finally:
        con.close()
    assert len(traces) == 1
    t = traces[0]
    assert t["total_tokens"] == 1200            # 数值不变：会话累计值照旧整笔计一次
    assert t["_period_usage"] == "unavailable"
    assert t["_window_attribution"] == "session_created"
    assert "会话级累计" in t["_period_usage_note"]
    assert t["tokens_source"] in {
        "reported", "reported_partial", "estimated_heuristic", "missing"
    }


@allure.feature("P1 口径与状态")
@allure.title("OpenCode legacy reader 同样标注会话累计口径")
def test_opencode_legacy_marks_session_cumulative(tmp_path):
    db = tmp_path / "legacy.db"
    _make_opencode_legacy(db)
    con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        traces = G._read_opencode_legacy(con, "2026-02-16", "2026-02-18")
    finally:
        con.close()
    assert len(traces) == 1
    t = traces[0]
    assert t["total_tokens"] == 340
    assert t["_period_usage"] == "unavailable"
    assert t["_window_attribution"] == "session_created"


@allure.feature("P1 口径与状态")
@allure.title("collect_generic 清点会话累计口径并落 meta")
def test_collect_generic_meta_counts_session_attribution(tmp_path, monkeypatch):
    home = tmp_path / "ghome"
    (home / "projects").mkdir(parents=True)
    _make_opencode_current(home / "opencode.db")
    monkeypatch.setenv("GENERIC_HOME", str(home))
    monkeypatch.delenv("GENERIC_PROJECTS_DIR", raising=False)
    traces, db = G.collect_generic(WIN_START, WIN_END)
    assert len(traces) == 1
    attr = db["_meta"]["session_window_attribution"]
    assert attr["sessions"] == 1
    assert attr["traces"] == 1
    assert attr["tokens"] == 1200
    assert "创建日" in attr["note"]


@allure.feature("P1 口径与状态")
@allure.title("报告 md/html 均渲染会话累计口径脚注")
def test_report_renders_session_attribution_footnote(report_module):
    data = {
        "meta": {
            "source": "generic",
            "cost_mode": "tokens_only",
            "session_window_attribution": {
                "sessions": 1, "traces": 1, "tokens": 1200,
            },
        },
        "traces": [],
        "summary": {},
    }
    md = "\n".join(report_module._cost_hidden_banner("md", data))
    html = "\n".join(report_module._cost_hidden_banner("html", data))
    assert "会话累计口径" in md and "1200 token" in md
    assert "会话累计口径" in html and "1200 token" in html


@allure.feature("P1 口径与状态")
@allure.title("JSONL 等其他数据源不带会话累计口径字段（零漂移）")
def test_jsonl_traces_have_no_session_attribution(tmp_path, monkeypatch):
    home = tmp_path / "ghome"
    proj = home / "projects" / "p1"
    proj.mkdir(parents=True)
    (proj / "s.jsonl").write_text(json.dumps({
        "timestamp": "2026-02-16T09:00:00Z",
        "message": {
            "role": "assistant", "model": "gpt-x",
            "usage": {"input_tokens": 10, "output_tokens": 5},
            "content": [{"type": "text", "text": "ok"}],
        },
        "session_id": "s1",
    }) + "\n", encoding="utf-8")
    monkeypatch.setenv("GENERIC_HOME", str(home))
    monkeypatch.delenv("GENERIC_PROJECTS_DIR", raising=False)
    traces, db = G.collect_generic(WIN_START, WIN_END)
    assert traces and all(
        "_window_attribution" not in t and "_period_usage" not in t
        for t in traces
    )
    assert db["_meta"]["session_window_attribution"] == {}


# ───────────────── B. qwenwork 状态派生 ─────────────────

def _qw_line(obj):
    return json.dumps(obj, ensure_ascii=False)


def _qw_session_file(tmp_path, sid, rid, model="flash"):
    lines = [
        _qw_line({"type": "runtime-config", "sessionId": sid, "model": model,
                  "contextWindow": 1000000, "reasoningEffort": "medium",
                  "timestamp": "2026-02-16T09:00:00.000Z"}),
        _qw_line({"type": "user", "sessionId": sid, "timestamp": "2026-02-16T09:00:01.000Z",
                  "cwd": "C:\\work\\p1", "version": "1.1.59", "isSidechain": False,
                  "humanInput": {"text": "写一段脚本", "mode": "prompt"},
                  "message": {"role": "user", "content": [{"type": "text", "text": "写一段脚本"}]}}),
        _qw_line({"type": "assistant", "sessionId": sid,
                  "timestamp": "2026-02-16T09:01:00.000Z",
                  "cwd": "C:\\work\\p1", "version": "1.1.59", "isSidechain": False,
                  "requestTokenAnchor": {"request": "rq", "response": "rs", "requestId": rid},
                  "message": {"role": "assistant", "model": model,
                              "content": [{"type": "text", "text": "好的"}]}}),
    ]
    p = tmp_path / f"{sid}.jsonl"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def _usage(stop_reason):
    return {"session_id": "s1", "model": "flash", "started_ts": 0,
            "completed_ts": 0, "duration_ms": 10, "stop_reason": stop_reason,
            "tokens": {}}


@allure.feature("P1 口径与状态")
@allure.title("_derive_trace_status：无日志 unknown / 失败 error / 中断 / 截断 / 正常 / 空 stop_reason unknown")
def test_derive_trace_status():
    assert Q._derive_trace_status({}) == "unknown"
    assert Q._derive_trace_status(_usage("tool_use")) == "success"
    assert Q._derive_trace_status(_usage("end_turn")) == "success"
    assert Q._derive_trace_status(_usage("error")) == "error"
    assert Q._derive_trace_status(_usage("ERROR")) == "error"
    assert Q._derive_trace_status(_usage("cancelled")) == "interrupted"
    assert Q._derive_trace_status(_usage("timeout")) == "interrupted"
    assert Q._derive_trace_status(_usage("max_tokens")) == "truncated"
    # P2-2：usage 存在但 stop_reason 为空 → unknown（缺失结果证据，不乐观判 success）
    assert Q._derive_trace_status(_usage("")) == "unknown"
    assert Q._derive_trace_status(_usage(None)) == "unknown"


@allure.feature("P1 口径与状态")
@allure.title("_derive_session_status：completed / failed / partial / interrupted / unknown")
def test_derive_session_status():
    assert Q._derive_session_status(["success", "success"]) == "completed"
    assert Q._derive_session_status(["error", "error"]) == "failed"
    assert Q._derive_session_status(["success", "error"]) == "partial"
    assert Q._derive_session_status(["success", "interrupted"]) == "interrupted"
    assert Q._derive_session_status(["unknown"]) == "unknown"
    assert Q._derive_session_status([], synthetic_skipped=0) == "unknown"
    assert Q._derive_session_status([], synthetic_skipped=1) == "interrupted"


@allure.feature("P1 口径与状态")
@allure.title("parse_session_file：成功调用派生成 success / completed")
def test_parse_session_success_status(tmp_path):
    rid = "11111111-1111-1111-1111-111111111111"
    path = _qw_session_file(tmp_path, "s1", rid)
    traces, meta = Q._parse_session_file(
        path, WIN_START, WIN_END, run_usage={rid: _usage("tool_use")}
    )
    assert traces[0]["status"] == "success"
    assert traces[0]["is_error"] is False
    assert traces[0]["_status_source"] == "run_log_stop_reason"
    assert meta["status"] == "completed"


@allure.feature("P1 口径与状态")
@allure.title("parse_session_file：失败调用派生 error + is_error，会话 failed")
def test_parse_session_failed_status(tmp_path):
    rid = "22222222-2222-2222-2222-222222222222"
    path = _qw_session_file(tmp_path, "s1", rid)
    traces, meta = Q._parse_session_file(
        path, WIN_START, WIN_END, run_usage={rid: _usage("error")}
    )
    assert traces[0]["status"] == "error"
    assert traces[0]["is_error"] is True
    assert meta["status"] == "failed"


@allure.feature("P1 口径与状态")
@allure.title("parse_session_file：无 run 日志→unknown，不再冒充 success/completed")
def test_parse_session_unknown_without_run_log(tmp_path):
    rid = "33333333-3333-3333-3333-333333333333"
    path = _qw_session_file(tmp_path, "s1", rid)
    traces, meta = Q._parse_session_file(path, WIN_START, WIN_END, run_usage={})
    assert traces[0]["status"] == "unknown"
    assert traces[0]["is_error"] is False
    assert traces[0]["_status_source"] == "no_run_log"
    assert meta["status"] == "unknown"
