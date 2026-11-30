# -*- coding: utf-8 -*-
"""L1 · P1-2 Claude 计费双口径的汇总与三格式呈现回归。

覆盖：
  - total_cost 保持 list-price 未折扣估算；billing_equivalent_cost 单独落库
  - 仅 claude-code 源写 summary/meta 新字段，其他源 JSON 零漂移
  - MD / HTML / JSON 三格式条件性展示新口径与 TTL 假设注脚
"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
for _p in (str(SKILL_DIR), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from ca_analytics import build_summary, compute_totals  # noqa: E402
from ca_billing import decorate_pricing_meta  # noqa: E402
import generate_report as gr  # noqa: E402

pytestmark = [pytest.mark.unit, pytest.mark.regression]


def _bundle(with_claude):
    trace = {
        "date": "2026-02-10",
        "total_tokens": 8500,
        "input_tokens": 2000,
        "output_tokens": 500,
        "cached_tokens": 5000,
        "effective_tokens": 2000,
        "total_cost": 0.0972,
        "input_cost": 0.0432,
        "output_cost": 0.054,
        "effective_cost": 0.054,
    }
    if with_claude:
        # 只有 Claude 适配器会产出这个字段（TTL 假设随 trace 落库）
        trace["billing_equivalent_cost"] = 0.135
        trace["_billing_equivalent_ttl"] = "5m_assumed"
    return SimpleNamespace(
        traces=[trace],
        sessions=[],
        automation_runs=[],
        outputs=[],
        skill_usage={"skills": {}},
        session_credits=[],
        memory_logs={},
        task_types={},
    )


def _collected(with_claude):
    bundle = _bundle(with_claude)
    result = {"meta": {}, "summary": {}}
    totals = compute_totals(bundle)
    counts = SimpleNamespace(
        error_traces=0, unknown_model_traces=0, cache_rate=58.8,
        tier_traces=[], tier_name_cost=0.0, tier_alt_hy3_cost=0.0,
    )
    build_summary(result, bundle, totals, 1, counts)
    decorate_pricing_meta(result)
    return result


def _report_data(with_claude):
    """驱动三格式渲染的最小完整数据包。"""
    data = {
        "meta": {
            "period": "week", "start_date": "2026-02-09", "end_date": "2026-02-15",
            "source": "claude-code", "cost_mode": "priced",
        },
        "summary": {
            "active_day_count": 1,
            "active_days": ["2026-02-10"],
            "total_sessions": 1, "total_traces": 1,
            "total_automation_runs": 0, "successful_automation_runs": 0,
            "total_outputs": 0, "skills_used": 0,
            "total_tokens": 8500, "total_effective_tokens": 2000,
            "total_input_tokens": 2000, "total_output_tokens": 500,
            "total_cached_tokens": 5000, "cache_rate": 58.8,
            "total_cost": 0.0972, "total_effective_cost": 0.054,
            "total_input_cost": 0.0432, "total_output_cost": 0.054,
            "task_type_distribution": {},
        },
        "daily_tokens": {},
        "skill_usage": {"skills": {}},
        "outputs": [], "automation_runs": [], "traces": [],
        "model_stats": [], "model_exec_stats": [],
        "session_stats": {"rows": [], "buckets": []},
        "session_credits": [], "sessions": [],
        "cost_anomalies": {}, "savings_insights": {},
    }
    collected = _collected(with_claude)
    data["summary"].update(collected["summary"])
    data["meta"].update(collected["meta"])
    return data


def test_claude_fields_present_and_other_sources_untouched():
    claude = _collected(True)
    assert claude["summary"]["total_cost"] == 0.0972
    # 汇总口径与 total_effective_cost 一致保留 2 位；trace 级 0.135 显示为 ¥0.14
    assert claude["summary"]["total_billing_equivalent_cost"] == 0.14
    basis = claude["meta"]["billing_equivalent_basis"]
    assert basis["source"] == "claude-code"
    assert basis["cache_write_ttl"] == "5m_assumed"
    assert basis["cache_write_multiplier"] == 1.25
    assert "订阅用户" in basis["billing_notice"]

    other = _collected(False)
    assert "total_billing_equivalent_cost" not in other["summary"]
    assert "billing_equivalent_basis" not in other["meta"]


def test_three_formats_show_billing_equivalent_only_for_claude():
    md = gr.generate_markdown_report(_report_data(True))
    html = gr.generate_html_report(_report_data(True))
    payload = json.loads(gr.generate_json_report(_report_data(True)))

    assert "Claude 官方倍率等效成本（5m 假设）" in md
    assert "订阅用户的会话成本不用于账单对账" in md
    assert "Claude 官方倍率等效成本" in html
    assert "Claude 计费口径" in html
    assert "5m 假设" in html
    assert payload["summary"]["token_usage"]["total_billing_equivalent_cost"] == 0.14
    assert payload["meta"]["billing_equivalent_basis"]["cache_write_ttl"] == "5m_assumed"

    md_other = gr.generate_markdown_report(_report_data(False))
    html_other = gr.generate_html_report(_report_data(False))
    payload_other = json.loads(gr.generate_json_report(_report_data(False)))
    assert "Claude 官方倍率等效成本" not in md_other
    assert "Claude 计费口径" not in html_other
    assert "total_billing_equivalent_cost" not in payload_other["summary"]["token_usage"]
    assert "billing_equivalent_basis" not in payload_other["meta"]
