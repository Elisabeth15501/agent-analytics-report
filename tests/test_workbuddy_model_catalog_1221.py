# -*- coding: utf-8 -*-
"""WorkBuddy 2026-12 模型清单更新：MiniMax-M4-Highspeed（2026-12-15 接入）。

锁死三条契约：
  1. 官方国内 API 刊例价为标准 M4 的 2 倍：输入 10 / 输出 40 / 缓存读取 0.6（元每百万 tokens）；
  2. 与标准版 minimax-m4 是独立计价 key，不做 display_merge、不互相覆盖；
  3. 平台积分倍率 0.7x /「订阅优先」属积分口径，不写进 models，仅以 low_confidence 标注。
"""
import json
import sys
from pathlib import Path

import allure

_SKILL_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_SKILL_ROOT / "scripts"), str(_SKILL_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from ca_core import merge_display_key, price_of  # noqa: E402
from adapters.workbuddy import (  # noqa: E402
    is_workbuddy_delisted,
    is_workbuddy_timed_free,
    workbuddy_glm52_multiplier,
)

_PRICING = json.loads((_SKILL_ROOT / "scripts" / "pricing.json").read_text(encoding="utf-8"))


@allure.feature("WorkBuddy 模型清单（2026-12）")
@allure.story("MiniMax-M4-Highspeed 标准价")
class TestMiniMaxM4Highspeed:

    @allure.title("官方刊例价 10/40/0.6，恰为标准 M4（5/20/0.3）的 2 倍")
    def test_price(self):
        assert price_of("minimax-m4-highspeed", channel="gateway") == (10.0, 40.0)
        assert _PRICING["models"]["minimax-m4-highspeed"]["cache_hit_input"] == 0.6
        assert _PRICING["models"]["minimax-m4"]["cache_hit_input"] == 0.3
        assert price_of("minimax-m4", channel="gateway") == (5.0, 20.0)

    @allure.title("外部通道按同一标准价（不继承平台活动）")
    def test_custom_local_same_price(self):
        for ch in ("gateway", "custom-local"):
            assert price_of("minimax-m4-highspeed", channel=ch) == (10.0, 40.0), ch

    @allure.title("来源记录在 _sources（官方 id / 积分倍率 / 出处）")
    def test_source(self):
        src = _PRICING["_sources"]
        assert "minimax_m4_highspeed_1215" in src
        text = src["minimax_m4_highspeed_1215"]
        assert "minimax-m4-highspeed" in text
        assert "0.7" in text

    @allure.title("与标准 M4 独立计价，不做 display_merge")
    def test_not_merged(self):
        assert merge_display_key("minimax-m4-highspeed") == "minimax-m4-highspeed"
        assert "minimax-m4-highspeed" not in _PRICING["display_merge"]

    @allure.title("平台积分倍率不写进 models，仅 low_confidence 标注")
    def test_platform_label_boundary(self):
        cfg = _PRICING["models"]["minimax-m4-highspeed"]
        platform_only_keys = {"credits_multiplier", "subscription_only", "timed_free_until", "platform_badge"}
        assert not (set(cfg) & platform_only_keys)
        assert "minimax-m4-highspeed" in _PRICING["low_confidence"]
        assert _PRICING["low_confidence_bias"]["minimax-m4-highspeed"] == "mixed"


@allure.feature("WorkBuddy 模型清单（2026-12）")
@allure.story("MiniMax-M4-Highspeed 平台规则")
class TestMiniMaxM4HighspeedPlatformRules:

    @allure.title("不限免、不下架、无 GLM-5.2 夜猫子折扣")
    def test_adapter_rules(self):
        assert is_workbuddy_timed_free("minimax-m4-highspeed", "2026-12-21", channel="gateway") is False
        assert is_workbuddy_delisted("minimax-m4-highspeed", channel="gateway") is False
        assert workbuddy_glm52_multiplier("minimax-m4-highspeed", channel="gateway") == 1.0


@allure.feature("WorkBuddy 模型清单（2026-12）")
@allure.story("Qwen4-Max WorkBuddy 官方接口（2026-12-19 接入）")
class TestQwen4MaxWorkbuddy:

    @allure.title("官方刊例价 10/30/0.5（百炼华北2北京）")
    def test_price(self):
        assert price_of("qwen4-max", channel="gateway") == (10.0, 30.0)
        assert _PRICING["models"]["qwen4-max"]["cache_hit_input"] == 0.5

    @allure.title("来源记录在 _sources（WorkBuddy 0.53x 订阅优先）")
    def test_source(self):
        src = _PRICING["_sources"]
        assert "qwen4max_workbuddy_1219" in src
        text = src["qwen4max_workbuddy_1219"]
        assert "qwen4-max" in text.lower() or "Qwen4-Max" in text
        assert "0.53" in text

    @allure.title("平台积分倍率不写进 models，仅 low_confidence 标注")
    def test_platform_label_boundary(self):
        cfg = _PRICING["models"]["qwen4-max"]
        platform_only_keys = {"credits_multiplier", "subscription_only", "timed_free_until", "platform_badge"}
        assert not (set(cfg) & platform_only_keys)
        assert "qwen4-max" in _PRICING["low_confidence"]
        assert _PRICING["low_confidence_bias"]["qwen4-max"] == "mixed"

    @allure.title("ca_core.MODEL_PRICING 兜底种子同步含 cache_hit_input")
    def test_ca_core_seed(self):
        from ca_core import MODEL_PRICING
        entry = MODEL_PRICING["qwen4-max"]
        assert entry["input"] == 10.0
        assert entry["output"] == 30.0
        assert entry.get("cache_hit_input") == 0.5
