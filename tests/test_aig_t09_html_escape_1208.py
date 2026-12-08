# -*- coding: utf-8 -*-
"""AIG T09（ClawHub 安全扫描）回归：报告 HTML 中所有动态模型名必须转义。

ClawHub 1.9.15 的 AIG `aig-skill-scan` 报 T09：
「Unescaped response-derived model names inject active content into HTML reports」。
回源码核实：generate_report.py 的三处 HTML 渲染路径（成本章节每会话模型列表、
省钱建议的 model / alternative / note、Token 章节任务类型）确实把动态字符串
直接拼进 `<td>` / `<b>` / 正文，未过 `_esc()`。本测试端到端实跑渲染函数，
断言恶意模型名不会以可执行标记出现在 HTML 输出中。
"""
import sys
from pathlib import Path

import pytest
import allure

SKILL_DIR = Path(__file__).resolve().parent.parent
for _p in (str(SKILL_DIR), str(SKILL_DIR / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import generate_report as g  # noqa: E402

pytestmark = [pytest.mark.regression, pytest.mark.privacy]

# 恶意模型名：含 `<script>`、属性闭合引号与 `</code>` 逃逸
EVIL = '"><script>alert(1)</script>'


def _data_with_evil_model():
    return {
        "meta": {"period": "week", "source": "workbuddy",
                 "start_date": "2026-12-01", "end_date": "2026-12-07"},
        "cost_mode": "priced",
        "model_stats": [{"model": EVIL, "calls": 3, "effective_cost": 1.0, "input_tokens": 100,
                         "output_tokens": 50, "cache_read_tokens": 0}],
        "session_stats": {
            "rows": [{"session_id": "s1", "title": "t", "task_type": EVIL,
                      "models": [EVIL], "effective_cost": 1.0, "effective_tokens": 100,
                      "calls": 3, "input_tokens": 100, "output_tokens": 50,
                      "cache_read_tokens": 0}],
            "buckets": [],
        },
        "savings_insights": {"items": [{"model": EVIL, "alternative": EVIL, "note": EVIL,
                                        "cost": 1.0, "cost_share": 100.0,
                                        "estimated_monthly_save": 1.0}]},
        "cost_anomalies": {"cost": {"daily": [], "session": []},
                           "token": {"daily": [], "session": []}, "cost_all_zero": False},
        "daily_tokens": {"2026-12-01": {"effective_cost": 1.0, "effective": 100}},
        "task_token_stats": [{"task_type": EVIL, "effective_tokens": 100,
                              "total_tokens": 100, "effective_cost": 1.0,
                              "session_count": 1, "input_tokens": 100,
                              "output_tokens": 50, "cached_tokens": 0}],
        "automation_runs": [],
    }


@allure.feature("AIG T09 修复")
@allure.story("HTML 输出转义")
@allure.title("build_cost_analysis_section 成本章节不泄漏可执行模型名")
def test_cost_section_escapes_models():
    html = "".join(g.build_cost_analysis_section("html", _data_with_evil_model()))
    assert EVIL not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


@allure.feature("AIG T09 修复")
@allure.story("HTML 输出转义")
@allure.title("省钱建议的 model / alternative / note 全部转义")
def test_savings_insights_escapes_all_dynamic_fields():
    html = "".join(g.build_cost_analysis_section("html", _data_with_evil_model()))
    # 三处动态字段都来自同一个 EVIL，任一未转义都会留下原始 <script>
    assert EVIL not in html
    assert html.count("&lt;script&gt;alert(1)&lt;/script&gt;") >= 3


@allure.feature("AIG T09 修复")
@allure.story("HTML 输出转义")
@allure.title("generate_html_report 任务类型动态串转义")
def test_html_report_escapes_task_type():
    html = g.generate_html_report(_data_with_evil_model())
    assert EVIL not in html
