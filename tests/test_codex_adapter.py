# -*- coding: utf-8 -*-
"""L1/L3 · OpenAI Codex CLI 适配器测试

覆盖：
  - JSONL 解析：turn.completed usage → 统一 trace schema（token / 成本 / 通道）
  - 日期窗口过滤（闭区间，越界丢弃）
  - 缓存命中折扣：effective_tokens / effective_cost
  - 健壮性：坏 JSON 行、非 dict、无 usage 的 turn.completed、缺字段
  - 未知模型零成本且被记录
  - 会话派生：title / cwd / task_type / model 前缀
  - 路径探测：CODEX_HOME 覆盖默认探测路径
  - 黑盒：collect_usage_data.py --source codex 产出合法 JSON 且能渲染报告

⚠️ 本测试通过 CODEX_HOME 环境变量把 fixture 根目录指向 tmp_path，
   绝不读取真实的 ~/.codex/。
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import allure

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
for _p in (str(SKILL_DIR), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from adapters.codex import (  # noqa: E402
    CODEX_CHANNEL,
    _parse_codex_file,
    _ts_to_ms,
    collect_codex,
    collect_codex_sessions,
    collect_codex_traces,
    resolve_codex_sessions_root,
)

pytestmark = [pytest.mark.unit, pytest.mark.integration]

PY = sys.executable


# ── fixture 构造 ────────────────────────────────────────────────────────────

def _line(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _session_meta(sid="s1", cwd="/Users/t/proj", model="gpt-5-codex"):
    return _line({
        "type": "session_meta",
        "timestamp": "2026-02-10T09:59:00.000Z",
        "payload": {"id": sid, "cwd": cwd, "cli_version": "0.134.0",
                    "model_provider": "openai", "model": model, "source": "cli"},
    })


def _user_msg(ts, text, sid="s1"):
    # Codex 用户消息：response_item / payload.type=message, role=user
    return _line({
        "type": "response_item", "timestamp": ts, "sessionId": sid,
        "payload": {"type": "message", "role": "user",
                    "content": [{"type": "input_text", "text": text}]},
    })


def _assistant_msg(ts, text, model="gpt-5-codex", sid="s1"):
    return _line({
        "type": "response_item", "timestamp": ts, "sessionId": sid,
        "payload": {"type": "message", "role": "assistant", "model": model,
                    "content": [{"type": "output_text", "text": text}]},
    })


def _turn_completed(ts, inp, out, cache_read=0, reasoning=0, sid="s1"):
    # ⭐ 主用量来源：turn.completed 含 usage（顶层，与 danielvaughan 文档一致）
    usage = {"input_tokens": inp, "cached_input_tokens": cache_read,
             "output_tokens": out, "reasoning_output_tokens": reasoning}
    return _line({
        "type": "turn.completed", "timestamp": ts, "sessionId": sid,
        "usage": usage,
    })


@pytest.fixture
def codex_home(tmp_path):
    """临时 CODEX_HOME，其下 sessions/ 写入 rollout 文件，通过环境变量注入。"""
    home = tmp_path / "codex_home"
    (home / "sessions" / "2026" / "02" / "10").mkdir(parents=True)
    old = os.environ.get("CODEX_HOME")
    os.environ["CODEX_HOME"] = str(home)
    yield home
    if old is None:
        os.environ.pop("CODEX_HOME", None)
    else:
        os.environ["CODEX_HOME"] = old


def _write_session(home, name, lines, datepath="2026/02/10"):
    p = home / "sessions" / datepath / f"rollout-{name}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


# ── 解析正确性 ──────────────────────────────────────────────────────────────

@allure.feature("Codex CLI 适配器")
@allure.story("JSONL 解析")
@allure.title("turn.completed usage 被解析为统一 trace schema")
@allure.severity(allure.severity_level.CRITICAL)
def test_parse_turn_completed_to_trace(codex_home):
    _write_session(codex_home, "s1", [
        _session_meta("s1", "/Users/t/proj", "gpt-5-codex"),
        _user_msg("2026-02-10T10:00:00.000Z", "帮我用 python 写一个快排函数并加上单元测试"),
        _turn_completed("2026-02-10T10:00:05.000Z", 2000, 500, cache_read=5000, reasoning=128),
    ])
    traces, meta = _parse_codex_file(
        codex_home / "sessions" / "2026" / "02" / "10" / "rollout-s1.jsonl",
        "2026-02-01", "2026-02-28")

    assert len(traces) == 1, "应解析出 1 条 trace"
    t = traces[0]
    assert t["date"] == "2026-02-10"
    assert t["session_id"] == "s1"
    assert t["exec_model"] == "gpt-5-codex"
    assert t["channel"] == CODEX_CHANNEL
    assert t["raw_model"] == f"{CODEX_CHANNEL}:gpt-5-codex"
    assert t["input_tokens"] == 2000
    assert t["output_tokens"] == 500
    assert t["total_tokens"] == 7500, "raw total 应含缓存读（透明口径，A1 修复；2000+500+5000）"
    assert t["cached_tokens"] == 5000, "cached 应等于 cached_input_tokens"
    assert t["_reasoning_output_tokens"] == 128
    assert t["call_count"] == 1
    assert t["status"] == "success"
    assert t["total_cost"] > 0, "已登记模型应产出非零成本"
    assert t["effective_cost"] <= t["total_cost"] + 1e-9, "缓存折扣后成本不应高于原价"
    assert meta["title"].startswith("帮我用 python"), "title 应取首条用户消息"
    assert meta["cwd"] == "/Users/t/proj"


@allure.feature("Codex CLI 适配器")
@allure.story("缓存折扣")
@allure.title("缓存命中使 effective_tokens / effective_cost 下降")
def test_cache_discount_applied(codex_home):
    _write_session(codex_home, "s2", [
        _session_meta("s2", "/Users/t/proj", "gpt-5-codex"),
        _user_msg("2026-02-11T09:00:00.000Z", "重构这个模块"),
        _turn_completed("2026-02-11T09:00:10.000Z", 10000, 1000, cache_read=8000),
    ])
    traces, _ = _parse_codex_file(
        codex_home / "sessions" / "2026" / "02" / "10" / "rollout-s2.jsonl",
        "2026-02-01", "2026-02-28")
    t = traces[0]
    assert t["effective_tokens"] < t["total_tokens"], "缓存命中应降低有效 token"
    assert t["effective_cost"] < t["total_cost"], "缓存命中应降低有效成本"


@allure.feature("Codex CLI 适配器")
@allure.story("日期过滤")
@allure.title("窗口外的 turn.completed 被丢弃")
def test_date_window_filter(codex_home):
    # 混在三个日期目录里，仅 02-12 在窗口内
    _write_session(codex_home, "s_a", [
        _session_meta("sa", "/p", "gpt-5-codex"),
        _user_msg("2026-01-05T10:00:00.000Z", "窗口前"),
        _turn_completed("2026-01-05T10:00:05.000Z", 100, 50),
    ], datepath="2026/01/05")
    _write_session(codex_home, "s_b", [
        _session_meta("sb", "/p", "gpt-5-codex"),
        _user_msg("2026-02-12T10:00:00.000Z", "窗口内"),
        _turn_completed("2026-02-12T10:00:05.000Z", 200, 60),
    ], datepath="2026/02/12")
    _write_session(codex_home, "s_c", [
        _session_meta("sc", "/p", "gpt-5-codex"),
        _user_msg("2026-03-20T10:00:00.000Z", "窗口后"),
        _turn_completed("2026-03-20T10:00:05.000Z", 300, 70),
    ], datepath="2026/03/20")
    traces = collect_codex_traces("2026-02-01", "2026-02-28")
    assert len(traces) == 1, "只应保留窗口内的 1 条"
    assert traces[0]["date"] == "2026-02-12"


@allure.feature("Codex CLI 适配器")
@allure.story("健壮性")
@allure.title("坏行 / 无 usage / 非 dict 不导致崩溃")
def test_malformed_lines_skipped(codex_home):
    p = codex_home / "sessions" / "2026" / "02" / "10" / "rollout-s4.jsonl"
    p.write_text(
        _session_meta("s4", "/p", "gpt-5-codex") + "\n"
        + "{ this is not json" + "\n"
        + _line(["not", "a", "dict"]) + "\n"
        + _line({"type": "turn.completed", "timestamp": "2026-02-13T10:00:01.000Z"}) + "\n"  # 无 usage
        + _line({"type": "system", "timestamp": "2026-02-13T10:00:02.000Z"}) + "\n"
        + _turn_completed("2026-02-13T10:00:03.000Z", 10, 20, cache_read=4) + "\n",
        encoding="utf-8")
    traces, meta = _parse_codex_file(p, "2026-02-01", "2026-02-28")
    assert len(traces) == 1, "仅保留带 usage 的正常 turn.completed"
    assert meta["id"] == "s4"


@allure.feature("Codex CLI 适配器")
@allure.story("健壮性")
@allure.title("未登记模型产出零成本且被记录")
def test_unknown_model_zero_cost(codex_home):
    _write_session(codex_home, "s5", [
        _session_meta("s5", "/p", "codex-future-9"),
        _user_msg("2026-02-14T10:00:00.000Z", "未知模型"),
        _turn_completed("2026-02-14T10:00:05.000Z", 999, 999, cache_read=100),
    ])
    traces, _ = _parse_codex_file(
        codex_home / "sessions" / "2026" / "02" / "10" / "rollout-s5.jsonl",
        "2026-02-01", "2026-02-28")
    t = traces[0]
    assert t["total_cost"] == 0.0
    assert t["exec_model"] == "codex-future-9", "未知模型仍应被记录，不丢数据"


@allure.feature("Codex CLI 适配器")
@allure.story("路径探测")
@allure.title("CODEX_HOME 覆盖默认探测路径")
def test_sessions_root_override(codex_home):
    assert str(resolve_codex_sessions_root()) == str(codex_home / "sessions")


@allure.feature("Codex CLI 适配器")
@allure.story("工具函数")
@allure.title("ISO 时间戳解析为毫秒")
def test_ts_to_ms():
    assert _ts_to_ms("2026-02-10T10:00:00.000Z") > 0
    assert _ts_to_ms("") == 0
    assert _ts_to_ms("not-a-timestamp") == 0


@allure.feature("Codex CLI 适配器")
@allure.story("会话派生")
@allure.title("collect_codex 产出 traces 与可分类的 sessions")
def test_collect_codex_returns_traces_and_sessions(codex_home):
    _write_session(codex_home, "s6", [
        _session_meta("s6", "/p", "gpt-5-codex"),
        _user_msg("2026-02-15T10:00:00.000Z", "帮我用 python 写一个快排函数并加上单元测试"),
        _turn_completed("2026-02-15T10:00:05.000Z", 3000, 800, cache_read=1000),
    ])
    _write_session(codex_home, "s7", [
        _session_meta("s7", "/p", "gpt-4o"),
        _user_msg("2026-02-16T10:00:00.000Z", "修复登录接口的 bug"),
        _turn_completed("2026-02-16T10:00:05.000Z", 5000, 400),
    ])
    traces, db = collect_codex("2026-02-01", "2026-02-28")

    assert len(traces) == 2
    assert len(db["sessions"]) == 2
    assert db["automation_runs"] == []
    assert db["session_credits"] == []
    for s in db["sessions"]:
        assert "task_type" in s, "会话必须被预分类任务类型"
        assert s["mode"] == CODEX_CHANNEL
        assert s["model"].startswith(f"{CODEX_CHANNEL}:")
        assert "_dialogue_text" not in s, "内部辅助字段不应外泄"
    assert {t["session_id"] for t in traces} == {s["id"] for s in db["sessions"]}


@allure.feature("Codex 适配器")
@allure.story("隐私边界")
@allure.title("collect_codex 排除越窗会话（SDI-1 回归）")
@allure.severity(allure.severity_level.CRITICAL)
def test_collect_codex_excludes_out_of_window_sessions(codex_home):
    """回归：合并 collector 必须与 collect_codex_sessions 一致，越窗会话整体跳过，
    不进 sessions 元数据、不泄漏 trace（clawscan SDI-1 / SDI-4）。"""
    _write_session(codex_home, "in", [
        _session_meta("in", "/p", "gpt-5-codex"),
        _user_msg("2026-02-15T10:00:00.000Z", "窗内任务"),
        _turn_completed("2026-02-15T10:00:05.000Z", 3000, 800, cache_read=1000),
    ], datepath="2026/02/15")
    _write_session(codex_home, "out", [
        _session_meta("out", "/p", "gpt-4o"),
        _user_msg("2026-01-05T10:00:00.000Z", "越窗任务，不应出现"),
        _turn_completed("2026-01-05T10:00:05.000Z", 3000, 800),
    ], datepath="2026/01/05")
    traces, db = collect_codex("2026-02-01", "2026-02-28")

    assert len(traces) == 1, "越窗会话的 trace 不得泄漏"
    assert len(db["sessions"]) == 1, "越窗会话元数据不得进报告"
    assert db["sessions"][0]["id"] == "in"
    joined = json.dumps(db, ensure_ascii=False)
    assert "越窗任务" not in joined, "越窗会话内容不得进报告"


@allure.feature("Codex 适配器")
@allure.story("隐私边界")
@allure.title("collect_codex 与 collect_codex_sessions 窗口口径一致（SDI-4 回归）")
def test_codex_combined_and_sessions_agree_on_window(codex_home):
    _write_session(codex_home, "a", [
        _session_meta("a", "/p", "gpt-5-codex"),
        _user_msg("2026-02-15T10:00:00.000Z", "一致校验 in"),
        _turn_completed("2026-02-15T10:00:05.000Z", 100, 50),
    ], datepath="2026/02/15")
    _write_session(codex_home, "b", [
        _session_meta("b", "/p", "gpt-4o"),
        _user_msg("2026-01-09T10:00:00.000Z", "一致校验 out"),
        _turn_completed("2026-01-09T10:00:05.000Z", 100, 50),
    ], datepath="2026/01/09")
    tr_db = collect_codex("2026-02-01", "2026-02-28")
    sess_db = collect_codex_sessions("2026-02-01", "2026-02-28")
    assert {t["session_id"] for t in tr_db[0]} == {s["id"] for s in sess_db["sessions"]}, \
        "合并 collector 与分表 collector 的窗口口径必须一致"


@allure.feature("Codex CLI 适配器")
@allure.story("会话派生")
@allure.title("sessions 接口与 traces 接口结果一致")
def test_sessions_api_consistent_with_traces(codex_home):
    _write_session(codex_home, "s8", [
        _session_meta("s8", "/p", "gpt-5-codex"),
        _user_msg("2026-02-17T10:00:00.000Z", "写个文档"),
        _turn_completed("2026-02-17T10:00:05.000Z", 100, 50),
    ])
    tr = collect_codex_traces("2026-02-01", "2026-02-28")
    db = collect_codex_sessions("2026-02-01", "2026-02-28")
    assert len(tr) == 1 and len(db["sessions"]) == 1
    assert tr[0]["session_id"] == db["sessions"][0]["id"]


@allure.feature("Codex CLI 适配器")
@allure.story("端到端")
@allure.title("--source codex 产出合法 JSON 且可渲染报告")
@allure.severity(allure.severity_level.CRITICAL)
def test_cli_source_codex_end_to_end(codex_home, tmp_path):
    _write_session(codex_home, "e2e", [
        _session_meta("e2e", "/p", "gpt-5-codex"),
        _user_msg("2026-02-18T10:00:00.000Z", "帮我用 python 写一个快排函数并加上单元测试"),
        _turn_completed("2026-02-18T10:00:05.000Z", 4000, 900, cache_read=2000),
        _user_msg("2026-02-18T10:10:00.000Z", "再加个基准测试"),
        _turn_completed("2026-02-18T10:10:08.000Z", 6000, 300),
    ])
    env = dict(os.environ)
    env["CODEX_HOME"] = str(codex_home)
    env["PYTHONIOENCODING"] = "utf-8"

    out_json = tmp_path / "codex.json"
    r = subprocess.run(
        [PY, str(SCRIPTS_DIR / "collect_usage_data.py"),
         "--source", "codex", "--start", "2026-02-01", "--end", "2026-02-28",
         "-o", str(out_json)],
        capture_output=True, text=True, encoding="utf-8", env=env, cwd=str(SKILL_DIR))
    assert r.returncode == 0, f"采集失败: {r.stderr[-800:]}"
    assert out_json.exists()

    d = json.loads(out_json.read_text(encoding="utf-8"))
    assert d["meta"]["source"] == "codex"
    assert len(d["traces"]) == 2
    assert len(d["sessions"]) == 1
    s = d["summary"]
    assert s["total_tokens"] == (4000 + 900 + 2000) + (6000 + 300), "raw total 应含缓存读（A1 修复）"
    assert s["total_cost"] > 0
    assert s["total_effective_cost"] <= s["total_cost"] + 1e-9
    assert all(m["channel"] == CODEX_CHANNEL for m in d["model_exec_stats"])

    out_html = tmp_path / "codex.html"
    r2 = subprocess.run(
        [PY, str(SCRIPTS_DIR / "generate_report.py"), str(out_json),
         "--output", str(out_html), "--format", "html"],
        capture_output=True, text=True, encoding="utf-8", env=env, cwd=str(SKILL_DIR))
    assert r2.returncode == 0, f"报告渲染失败: {r2.stderr[-800:]}"
    assert out_html.exists() and out_html.stat().st_size > 0
    html = out_html.read_text(encoding="utf-8")
    assert "Codex" in html or "codex" in html, "HTML 应体现 Codex 通道"


@allure.feature("Codex CLI 适配器")
@allure.story("端到端")
@allure.title("空 sessions 目录不崩溃，产出空报告")
def test_cli_empty_root(tmp_path):
    empty_home = tmp_path / "empty_home"
    (empty_home / "sessions").mkdir(parents=True)
    env = dict(os.environ)
    env["CODEX_HOME"] = str(empty_home)
    env["PYTHONIOENCODING"] = "utf-8"
    out_json = tmp_path / "empty.json"
    r = subprocess.run(
        [PY, str(SCRIPTS_DIR / "collect_usage_data.py"),
         "--source", "codex", "--start", "2026-02-01", "--end", "2026-02-28",
         "-o", str(out_json)],
        capture_output=True, text=True, encoding="utf-8", env=env, cwd=str(SKILL_DIR))
    assert r.returncode == 0, f"空目录应正常退出: {r.stderr[-800:]}"
    d = json.loads(out_json.read_text(encoding="utf-8"))
    assert d["traces"] == []
    assert d["summary"]["total_tokens"] == 0


@allure.feature("Codex CLI 适配器")
@allure.story("账单对账 · 累计去重")
@allure.title("total_token_usage 累计快照按增量计入，不重复计（A2 修复回归）")
@allure.severity(allure.severity_level.CRITICAL)
def test_cumulative_token_count_emits_deltas_not_full_snapshots(codex_home):
    """v1.9.12 A2：total_token_usage 是累计快照，必须按会话基线算增量，
    不得把整段历史当一轮重复计入（skillspector SDI-4：否则总 token 被放大数倍）。"""
    lines = [
        _session_meta("s1", "/p", "gpt-5-codex"),
        _user_msg("2026-02-20T10:00:00.000Z", "累计快照测试"),
        _line({"type": "event_msg", "timestamp": "2026-02-20T10:00:01.000Z", "sessionId": "s1",
               "payload": {"type": "token_count",
                           "info": {"total_token_usage": {"input_tokens": 100, "output_tokens": 10}}}}),
        _line({"type": "event_msg", "timestamp": "2026-02-20T10:00:02.000Z", "sessionId": "s1",
               "payload": {"type": "token_count",
                           "info": {"total_token_usage": {"input_tokens": 200, "output_tokens": 20}}}}),
        _line({"type": "event_msg", "timestamp": "2026-02-20T10:00:03.000Z", "sessionId": "s1",
               "payload": {"type": "token_count",
                           "info": {"total_token_usage": {"input_tokens": 350, "output_tokens": 35}}}}),
    ]
    _write_session(codex_home, "cum", lines)
    traces, _ = _parse_codex_file(
        codex_home / "sessions" / "2026" / "02" / "10" / "rollout-cum.jsonl",
        "2026-02-01", "2026-02-28")
    assert len(traces) == 3, "累计快照应按增量各出一条 trace"
    inputs = sorted(t["input_tokens"] for t in traces)
    assert inputs == [100, 100, 150], "每条应为增量（100 / 100 / 150），非整段累计"
    assert sum(t["input_tokens"] for t in traces) == 350, "总输入应为增量之和，不得重复计"


@allure.feature("Codex CLI 适配器")
@allure.story("账单对账 · 累计去重")
@allure.title("计数重置时更新基线且不把历史重复计入（A2 修复回归）")
def test_cumulative_token_count_handles_reset(codex_home):
    lines = [
        _session_meta("s1", "/p", "gpt-5-codex"),
        _user_msg("2026-02-21T10:00:00.000Z", "重置测试"),
        _line({"type": "event_msg", "timestamp": "2026-02-21T10:00:01.000Z", "sessionId": "s1",
               "payload": {"type": "token_count",
                           "info": {"total_token_usage": {"input_tokens": 100, "output_tokens": 10}}}}),
        # 计数重置（累计值回落）→ 仅最新基线计入，不把历史重复计入窗口
        _line({"type": "event_msg", "timestamp": "2026-02-21T10:05:00.000Z", "sessionId": "s1",
               "payload": {"type": "token_count",
                           "info": {"total_token_usage": {"input_tokens": 50, "output_tokens": 5}}}}),
    ]
    _write_session(codex_home, "reset", lines)
    traces, _ = _parse_codex_file(
        codex_home / "sessions" / "2026" / "02" / "10" / "rollout-reset.jsonl",
        "2026-02-01", "2026-02-28")
    assert len(traces) == 1, "重置后只计最新基线，不得把历史重复计入"
    assert traces[0]["input_tokens"] == 100


# ── P2-1：会话文件枚举边界 ──────────────────────────────────────────────────

@allure.feature("Codex CLI 适配器")
@allure.story("隐私边界 · P2-1")
@allure.title("归档目录与非 rollout 命名的 jsonl 不再被读取")
def test_iter_jsonl_files_excludes_archived_and_foreign_names(codex_home):
    from adapters.codex import _iter_jsonl_files

    root = codex_home / "sessions"
    good = _write_session(codex_home, "keep", [_session_meta("keep", "/p", "gpt-5-codex")])
    # 归档目录：旧实现 rglob 会读进来
    archived = root / "archived_sessions" / "2026" / "02" / "10" / "rollout-old.jsonl"
    archived.parent.mkdir(parents=True)
    archived.write_text(_session_meta("old", "/p", "gpt-5-codex") + "\n", encoding="utf-8")
    # 日期目录内但非 rollout 命名
    other = root / "2026" / "02" / "10" / "notes.jsonl"
    other.write_text(_session_meta("notes", "/p", "gpt-5-codex") + "\n", encoding="utf-8")

    found = list(_iter_jsonl_files(root, "2026-02-01", "2026-02-28"))
    assert found == [good], "只应枚举日期目录下的 rollout-*.jsonl"


@allure.feature("Codex CLI 适配器")
@allure.story("隐私边界 · P2-1")
@allure.title("未来日期目录被上界过滤；跨周会话的早日期目录仍保留")
def test_iter_jsonl_files_date_boundary(codex_home):
    from adapters.codex import _iter_jsonl_files

    root = codex_home / "sessions"
    future = _write_session(codex_home, "future", [_session_meta("future", "/p", "g")],
                            datepath="2026/03/15")
    early = _write_session(codex_home, "early", [_session_meta("early", "/p", "g")],
                           datepath="2026/02/01")
    found = list(_iter_jsonl_files(root, "2026-02-10", "2026-02-28"))
    assert future not in found, "目录日期晚于窗口上界应跳过"
    assert early in found, "早日期目录可能含窗内活动，不能按目录日期下界砍掉"


@allure.feature("Codex CLI 适配器")
@allure.story("隐私边界 · P2-1")
@allure.title("符号链接指向 sessions 根之外时拒绝读取")
def test_iter_jsonl_files_rejects_symlink_escape(codex_home, tmp_path):
    from adapters.codex import _iter_jsonl_files

    root = codex_home / "sessions"
    outside = tmp_path / "outside.jsonl"
    outside.write_text(_session_meta("outside", "/p", "g") + "\n", encoding="utf-8")
    link = root / "2026" / "02" / "10" / "rollout-link.jsonl"
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("当前平台/权限不支持创建符号链接")
    assert link not in list(_iter_jsonl_files(root, "2026-02-01", "2026-02-28"))
