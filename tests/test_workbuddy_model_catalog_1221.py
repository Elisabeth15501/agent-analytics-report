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


@allure.feature("WorkBuddy 模型清单（2026-12）")
@allure.story("Kimi K3.2-Flash WorkBuddy 官方接口（2026-12-23 接入）")
class TestKimiK32FlashWorkbuddy:

    @allure.title("官方刊例价 2/8/0.04（platform.moonshot.cn）")
    def test_price(self):
        assert price_of("kimi-k3.2-flash", channel="gateway") == (2.0, 8.0)
        assert _PRICING["models"]["kimi-k3.2-flash"]["cache_hit_input"] == 0.04

    @allure.title("来源记录在 _sources（0.10x 积分倍率 / 国际版 3 天限免）")
    def test_source(self):
        src = _PRICING["_sources"]
        assert "kimi_k32flash_1222" in src
        text = src["kimi_k32flash_1222"]
        assert "kimi-k3.2-flash" in text
        assert "0.10" in text

    @allure.title("平台积分倍率不写进 models，仅 low_confidence 标注")
    def test_platform_label_boundary(self):
        cfg = _PRICING["models"]["kimi-k3.2-flash"]
        platform_only_keys = {"credits_multiplier", "subscription_only", "timed_free_until", "platform_badge"}
        assert not (set(cfg) & platform_only_keys)
        assert "kimi-k3.2-flash" in _PRICING["low_confidence"]
        assert _PRICING["low_confidence_bias"]["kimi-k3.2-flash"] == "mixed"

    @allure.title("ca_core.MODEL_PRICING 兜底种子同步含 cache_hit_input")
    def test_ca_core_seed(self):
        from ca_core import MODEL_PRICING
        entry = MODEL_PRICING["kimi-k3.2-flash"]
        assert entry["input"] == 2.0
        assert entry["output"] == 8.0
        assert entry.get("cache_hit_input") == 0.04

    @allure.title("Kimi K3.2-Flash 不下架、不限免（国内版 0.10x 标准倍率）")
    def test_adapter_rules(self):
        assert is_workbuddy_timed_free("kimi-k3.2-flash", "2026-12-24", channel="gateway") is False
        assert is_workbuddy_delisted("kimi-k3.2-flash", channel="gateway") is False


@allure.feature("WorkBuddy 模型清单（2026-12）")
@allure.story("Hy4.1 flash 上线 + Hy4 flash 下架（2026-12-24）")
class TestHy41FlashWorkbuddy:

    @allure.title("Hy4.1 flash 免费期 key 刊例价 0.5/2/0.02（与 Hy4 flash 相同）")
    def test_hy41flash_price(self):
        assert price_of("hy41flash-free", channel="gateway") == (0.5, 2.0)
        assert _PRICING["models"]["hy41flash-free"]["cache_hit_input"] == 0.02
        assert price_of("hy41flash", channel="gateway") == (0.5, 2.0)

    @allure.title("hy41flash-free 限免至 2027-01-31（截止日含当天）")
    def test_timed_free(self):
        assert _PRICING["timed_free"]["hy41flash-free"] == "2027-01-31"
        # 2027-01-31 当天归零
        assert is_workbuddy_timed_free("hy41flash-free", "2027-01-31", channel="gateway") is True
        # 2027-02-01 起不再归零
        assert is_workbuddy_timed_free("hy41flash-free", "2027-02-01", channel="gateway") is False

    @allure.title("display_merge：hy41flash-free → hy41flash")
    def test_display_merge(self):
        assert _PRICING["display_merge"]["hy41flash-free"] == "hy41flash"
        assert merge_display_key("hy41flash-free") == "hy41flash"
        # hy41flash 本身不被合并
        assert merge_display_key("hy41flash") == "hy41flash"

    @allure.title("Hy4 flash 已下架（delisted 段），历史调用仍计价")
    def test_hy4flash_delisted(self):
        assert "hy4flash" in _PRICING.get("delisted", {})
        assert "hy4flash-free" in _PRICING.get("delisted", {})
        # models 段保留（price lookup 需要）
        assert "hy4flash" in _PRICING["models"]
        assert "hy4flash-free" in _PRICING["models"]
        # delisted 标记
        assert is_workbuddy_delisted("hy4flash", channel="gateway") is True
        assert is_workbuddy_delisted("hy4flash-free", channel="gateway") is True

    @allure.title("hy4flash-free 限免至 2026-12-31（截止日含当天）")
    def test_hy4flash_free_timed(self):
        assert _PRICING["timed_free"]["hy4flash-free"] == "2026-12-31"
        assert is_workbuddy_timed_free("hy4flash-free", "2026-12-31", channel="gateway") is True
        assert is_workbuddy_timed_free("hy4flash-free", "2027-01-01", channel="gateway") is False

    @allure.title("来源记录在 _sources")
    def test_source(self):
        src = _PRICING["_sources"]
        assert "hy41flash_1224" in src
        assert "hy4flash_delisted_1224" in src
        assert "kimi_k32flash_1222" in src

    @allure.title("hy41flash-free / kimi-k3.2-flash 在 low_confidence 标注")
    def test_low_confidence(self):
        assert "hy41flash-free" in _PRICING["low_confidence"]
        assert "kimi-k3.2-flash" in _PRICING["low_confidence"]
        assert _PRICING["low_confidence_bias"]["hy41flash-free"] == "over"
        assert _PRICING["low_confidence_bias"]["kimi-k3.2-flash"] == "mixed"

    @allure.title("ca_core.MODEL_PRICING 兜底种子同步")
    def test_ca_core_seed(self):
        from ca_core import MODEL_PRICING, TIMED_FREE
        assert MODEL_PRICING["hy41flash-free"]["input"] == 0.5
        assert MODEL_PRICING["hy41flash"]["input"] == 0.5
        assert TIMED_FREE["hy41flash-free"] == "2027-01-31"
