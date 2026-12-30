# -*- coding: utf-8 -*-
"""2.0.8 后续加固 · ClawHub 安全扫描（A.I.G T09 / SkillSpector SDI-1）回归守护。

1. HTML 报告对外部派生模型名做同文件 html.escape，并附 CSP 阻断外传；
2. qwenwork 转录读取器不再静默吞掉读失败与非对象 JSONL 行，
   tolerant 模式计数披露、strict 模式硬失败。
"""

import json
import sys
from pathlib import Path

import pytest
import allure

SKILL_ROOT = Path(__file__).resolve().parent.parent
for _p in (str(SKILL_ROOT), str(SKILL_ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.append(_p)

import generate_report as gr
from adapters import qwenwork as qw

pytestmark = [pytest.mark.regression, pytest.mark.privacy]

EVIL = '<img src=x onerror=alert(1)>'


def _data_with_evil_model():
    return {
        "meta": {"period": "week", "source": "workbuddy",
                 "start_date": "2026-12-01", "end_date": "2026-12-07"},
        "cost_mode": "priced",
        "model_stats": [{"model": EVIL, "calls": 3, "effective_cost": 1.0,
                         "input_tokens": 100, "output_tokens": 50,
                         "cache_read_tokens": 0}],
        "session_stats": {
            "rows": [{"session_id": "s1", "title": "t", "task_type": EVIL,
                      "models": [EVIL], "effective_cost": 1.0,
                      "effective_tokens": 100, "calls": 3,
                      "input_tokens": 100, "output_tokens": 50,
                      "cache_read_tokens": 0}],
            "buckets": [],
        },
        "savings_insights": {"items": [{"model": EVIL, "alternative": EVIL,
                                        "note": EVIL, "cost": 1.0,
                                        "cost_share": 100.0,
                                        "estimated_monthly_save": 1.0}]},
        "cost_anomalies": {"cost": {"daily": [], "session": []},
                           "token": {"daily": [], "session": []},
                           "cost_all_zero": False},
        "daily_tokens": {"2026-12-01": {"effective_cost": 1.0,
                                        "effective": 100}},
        "task_token_stats": [{"task_type": EVIL, "effective_tokens": 100,
                              "total_tokens": 100, "effective_cost": 1.0,
                              "session_count": 1, "input_tokens": 100,
                              "output_tokens": 50, "cached_tokens": 0}],
        "automation_runs": [],
    }


@allure.feature("ClawHub 安全扫描闭环")
@allure.story("A.I.G T09 · HTML 模型名转义与 CSP")
class TestHtmlEscaping209:

    @allure.title("含事件处理器的模型名在 HTML 报告中被转义")
    def test_model_name_escaped(self):
        assert gr._esc(EVIL) == "&lt;img src=x onerror=alert(1)&gt;"
        html = gr.generate_html_report(_data_with_evil_model())
        assert EVIL not in html
        assert "&lt;img src=x onerror=alert(1)&gt;" in html
        assert "connect-src 'none'" in html


@allure.feature("ClawHub 安全扫描闭环")
@allure.story("SkillSpector SDI-1 · 坏数据计数与 strict 硬失败")
class TestQwenworkDirtyData209:

    @allure.title("非对象 JSONL 行在 tolerant 模式计入 parse_failures")
    def test_non_object_jsonl_counted(self, tmp_path):
        p = tmp_path / "s.jsonl"
        p.write_text(
            json.dumps({"type": "user", "timestamp": "2026-12-01T00:00:00+08:00"}) + "\n"
            + json.dumps([1, 2, 3]) + "\n"
            + json.dumps("scalar") + "\n",
            encoding="utf-8",
        )
        stats = {"parse_failures": 0, "read_errors": []}
        objs = list(qw._read_jsonl_lines(p, stats, strict=False))
        assert len(objs) == 1
        assert stats["parse_failures"] == 2

    @allure.title("非对象 JSONL 行在 strict 模式抛 ValueError")
    def test_non_object_jsonl_strict(self, tmp_path):
        p = tmp_path / "s.jsonl"
        p.write_text(json.dumps([1, 2, 3]) + "\n", encoding="utf-8")
        with pytest.raises(ValueError, match="非对象 JSONL 行"):
            list(qw._read_jsonl_lines(p, {"parse_failures": 0}, strict=True))

    @allure.title("不可读文件在 tolerant 模式记录 read_errors，strict 模式抛错")
    def test_read_error_diagnostics(self, tmp_path):
        missing = tmp_path / "missing.jsonl"
        stats = {"parse_failures": 0, "read_errors": []}
        assert list(qw._iter_lines(missing, stats, strict=False)) == []
        assert str(missing) in stats["read_errors"]
        with pytest.raises(ValueError, match="无法读取转录文件"):
            list(qw._iter_lines(missing, stats, strict=True))
