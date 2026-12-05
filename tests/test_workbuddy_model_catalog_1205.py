# -*- coding: utf-8 -*-
"""WorkBuddy 2026-12 模型清单更新验收（用户截图 2026-12-05 + 联网核实）。

锁死三类契约：
  1. 新增模型 ¥ 标准价（GLM-5.4 / MiniMax-M4）来自官方 API 文档；
  2. Kimi-K3-Pro 是 kimi-k3.1-pro 的 UI 简写，双 key 同价 + display_merge 归一；
  3. 平台积分标签（订阅优先 / 限时免费 / 限时折扣）不写进 models 段，
     仅以 low_confidence 标注，避免把平台分人群减免当成 ¥ 标准价。
"""
import json
import sys
from pathlib import Path

import allure

_SKILL_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_SKILL_ROOT / "scripts"), str(_SKILL_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ca_core  # noqa: E402
from ca_core import price_of, merge_display_key  # noqa: E402

_PRICING = json.loads((_SKILL_ROOT / "scripts" / "pricing.json").read_text(encoding="utf-8"))


@allure.feature("WorkBuddy 模型清单（2026-12）")
@allure.story("新增模型标准价")
class TestNewModels:

    @allure.title("GLM-5.4 官方刊例价 8/28/2，与 GLM-5.3 同价但独立 key")
    def test_glm54_price(self):
        assert price_of("glm-5.4", channel="gateway") == (8.0, 28.0)
        assert _PRICING["models"]["glm-5.4"]["cache_hit_input"] == 2.0
        assert price_of("glm-5.3", channel="gateway") == (8.0, 28.0)
        assert "glm54_api_1202" in _PRICING["_sources"]

    @allure.title("MiniMax-M4 官方刊例价 5/20/0.3")
    def test_minimax_m4_price(self):
        assert price_of("minimax-m4", channel="gateway") == (5.0, 20.0)
        assert _PRICING["models"]["minimax-m4"]["cache_hit_input"] == 0.3
        assert "minimax_m4_1203" in _PRICING["_sources"]

    @allure.title("新增模型在 custom-local 通道同样按标准价（P1-3 职责边界）")
    def test_new_models_custom_local_same_price(self):
        for m, pair in (("glm-5.4", (8.0, 28.0)), ("minimax-m4", (5.0, 20.0))):
            assert price_of(m, channel="custom-local") == pair, m


@allure.feature("WorkBuddy 模型清单（2026-12）")
@allure.story("Kimi-K3-Pro 别名")
class TestKimiAlias:

    @allure.title("kimi-k3-pro 与 kimi-k3.1-pro 双 key 同价")
    def test_dual_key_same_price(self):
        assert price_of("kimi-k3-pro", channel="gateway") == (13.0, 68.0)
        assert price_of("kimi-k3.1-pro", channel="gateway") == (13.0, 68.0)
        assert _PRICING["models"]["kimi-k3-pro"]["cache_hit_input"] == 1.3

    @allure.title("display_merge 把 kimi-k3-pro 归一到 kimi-k3.1-pro（不重复计价）")
    def test_display_merge(self):
        assert merge_display_key("kimi-k3-pro") == "kimi-k3.1-pro"
        assert _PRICING["display_merge"]["kimi-k3-pro"] == "kimi-k3.1-pro"


@allure.feature("WorkBuddy 模型清单（2026-12）")
@allure.story("平台标签与标准价职责边界")
class TestPlatformLabelBoundary:

    @allure.title("订阅优先/限时免费/限时折扣不写进 models 段（只作 low_confidence 标注）")
    def test_platform_labels_not_in_models(self):
        # 截图里带平台活动标签的模型，models 段不得出现 timed_free_until / multiplier 等平台字段
        platform_only_keys = {"credits_multiplier", "subscription_only", "timed_free_until", "platform_badge"}
        for name, cfg in _PRICING["models"].items():
            if isinstance(cfg, dict):
                assert not (set(cfg) & platform_only_keys), f"{name} 混入了平台活动字段"

    @allure.title("GLM-5.4 订阅优先标 low_confidence=over")
    def test_glm54_low_confidence(self):
        assert "glm-5.4" in _PRICING["low_confidence"]
        assert _PRICING["low_confidence_bias"]["glm-5.4"] == "over"
        assert ca_core.low_confidence_bias("glm-5.4") == "over"

    @allure.title("GLM-5.2 / DeepSeek-V4.1-Flash 的「限时免费」标签未误写进 timed_free")
    def test_misleading_free_labels_not_timed_free(self):
        # 国内版截图标签为限时免费，但实测是夜间折扣/夜猫子价（0.79x / 0.11x），
        # 若误加入 timed_free 会把付费调用算成 ¥0 —— 本断言守住这条边界。
        assert "glm-5.2" not in _PRICING["timed_free"]
        assert "deepseek-v4.1-flash" not in _PRICING["timed_free"]
        assert "deepseek-flash" not in _PRICING["timed_free"]
