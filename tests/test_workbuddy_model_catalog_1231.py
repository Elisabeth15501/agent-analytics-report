# -*- coding: utf-8 -*-
"""WorkBuddy 2026-12-31 新年限免：DeepSeek-V4.1-Flash / GLM-5.3-Flash 两周限免至 2027-01-14。

锁死四条契约：
  1. 限免是「每日额度制」（同 Hy4 正式版 11-04 活动），base key（deepseek-v4.1-flash /
     glm-5.3-flash）**不进** timed_free，仍按刊例价全时段计费；
  2. 按 hy4flash→hy4flash-free 实测 key 切换机制预配 -free trace key（timed_free=2027-01-14
     + display_merge），标注「待实测确认」；
  3. -free 条目刊例价与付费期完全相同（DeepSeek 空闲档 1/4/0.02、GLM 0.8/2.8/0.23）；
  4. base key 的 low_confidence 标注限免期高估风险，-free key 方向 under。
"""
import json
import sys
from pathlib import Path

import allure

_SKILL_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_SKILL_ROOT / "scripts"), str(_SKILL_ROOT)):
    if _p not in sys.path:
        sys.path.append(_p)

from ca_core import merge_display_key, price_of  # noqa: E402
from adapters.workbuddy import (  # noqa: E402
    is_workbuddy_delisted,
    is_workbuddy_timed_free,
)

_PRICING = json.loads((_SKILL_ROOT / "scripts" / "pricing.json").read_text(encoding="utf-8"))


@allure.feature("WorkBuddy 模型清单（2026-12-31 新年限免）")
@allure.story("DeepSeek-V4.1-Flash 两周限免至 2027-01-14")
class TestDeepseekV41FlashNewYearFree:

    @allure.title("-free key 刊例价与付费期相同（空闲档 1/4/0.02，peak 字段保留）")
    def test_free_key_price(self):
        cfg = _PRICING["models"]["deepseek-v4.1-flash-free"]
        assert cfg["input"] == 1.0
        assert cfg["output"] == 4.0
        assert cfg["cache_hit_input"] == 0.02
        assert cfg["peak_input"] == 2.0
        assert cfg["peak_output"] == 8.0
        assert price_of("deepseek-v4.1-flash-free", channel="gateway") == (1.0, 4.0)

    @allure.title("timed_free 至 2027-01-14（截止日含当天；01-15 起不再归零）")
    def test_timed_free_window(self):
        assert _PRICING["timed_free"]["deepseek-v4.1-flash-free"] == "2027-01-14"
        assert is_workbuddy_timed_free("deepseek-v4.1-flash-free", "2027-01-14", channel="gateway") is True
        assert is_workbuddy_timed_free("deepseek-v4.1-flash-free", "2027-01-15", channel="gateway") is False
        assert is_workbuddy_timed_free("deepseek-v4.1-flash-free", "2026-12-31", channel="gateway") is True

    @allure.title("base key 不进 timed_free（每日额度制静态价表无法表达）")
    def test_base_key_not_timed_free(self):
        assert "deepseek-v4.1-flash" not in _PRICING["timed_free"]
        assert is_workbuddy_timed_free("deepseek-v4.1-flash", "2027-01-05", channel="gateway") is False
        assert is_workbuddy_delisted("deepseek-v4.1-flash", channel="gateway") is False
        assert is_workbuddy_delisted("deepseek-v4.1-flash-free", channel="gateway") is False

    @allure.title("display_merge：-free → base，base 本身不被合并")
    def test_display_merge(self):
        assert _PRICING["display_merge"]["deepseek-v4.1-flash-free"] == "deepseek-v4.1-flash"
        assert merge_display_key("deepseek-v4.1-flash-free") == "deepseek-v4.1-flash"
        assert merge_display_key("deepseek-v4.1-flash") == "deepseek-v4.1-flash"

    @allure.title("来源记录在 _sources（公告 + 12-14 更新）")
    def test_sources(self):
        src = _PRICING["_sources"]
        assert "workbuddy_free_1231" in src
        assert "2027-01-14" in src["workbuddy_free_1231"]
        assert "ithome.com" in src["workbuddy_free_1231"]
        assert "deepseek_v41flash_1214update" in src
        assert "V4.1-Flash-1214" in src["deepseek_v41flash_1214update"]
        assert "价格保持不变" in src["deepseek_v41flash_1214update"]

    @allure.title("low_confidence：base 标限免期高估风险（bias 不变 under），-free 为 under")
    def test_low_confidence(self):
        lc = _PRICING["low_confidence"]
        assert "deepseek-v4.1-flash" in lc
        assert "限免" in lc["deepseek-v4.1-flash"]
        assert "deepseek-v4.1-flash-free" in lc
        assert _PRICING["low_confidence_bias"]["deepseek-v4.1-flash-free"] == "under"
        # base 的峰谷 under 偏差不因限免说明改变
        assert _PRICING["low_confidence_bias"]["deepseek-v4.1-flash"] == "under"

    @allure.title("ca_core.MODEL_PRICING / TIMED_FREE 兜底种子同步")
    def test_ca_core_seed(self):
        from ca_core import MODEL_PRICING, TIMED_FREE
        assert MODEL_PRICING["deepseek-v4.1-flash-free"]["input"] == 1.0
        assert MODEL_PRICING["deepseek-v4.1-flash-free"]["cache_hit_input"] == 0.02
        assert MODEL_PRICING["deepseek-v4.1-flash"]["input"] == 1.0
        assert TIMED_FREE["deepseek-v4.1-flash-free"] == "2027-01-14"


@allure.feature("WorkBuddy 模型清单（2026-12-31 新年限免）")
@allure.story("GLM-5.3-Flash 两周限免至 2027-01-14")
class TestGlm53FlashNewYearFree:

    @allure.title("-free key 刊例价 0.8/2.8/0.23；base key 本次补齐 cache_hit_input")
    def test_price_and_cache(self):
        for key in ("glm-5.3-flash", "glm-5.3-flash-free"):
            cfg = _PRICING["models"][key]
            assert cfg["input"] == 0.8, key
            assert cfg["output"] == 2.8, key
            assert cfg["cache_hit_input"] == 0.23, key
        assert price_of("glm-5.3-flash-free", channel="gateway") == (0.8, 2.8)

    @allure.title("timed_free 至 2027-01-14（截止日含当天；01-15 起不再归零）")
    def test_timed_free_window(self):
        assert _PRICING["timed_free"]["glm-5.3-flash-free"] == "2027-01-14"
        assert is_workbuddy_timed_free("glm-5.3-flash-free", "2027-01-14", channel="gateway") is True
        assert is_workbuddy_timed_free("glm-5.3-flash-free", "2027-01-15", channel="gateway") is False

    @allure.title("base key 不进 timed_free、不下架")
    def test_base_key_not_timed_free(self):
        assert "glm-5.3-flash" not in _PRICING["timed_free"]
        assert is_workbuddy_timed_free("glm-5.3-flash", "2027-01-05", channel="gateway") is False
        assert is_workbuddy_delisted("glm-5.3-flash", channel="gateway") is False

    @allure.title("display_merge：-free → base")
    def test_display_merge(self):
        assert _PRICING["display_merge"]["glm-5.3-flash-free"] == "glm-5.3-flash"
        assert merge_display_key("glm-5.3-flash-free") == "glm-5.3-flash"

    @allure.title("low_confidence：base 追加限免期高估说明，-free 为 under")
    def test_low_confidence(self):
        lc = _PRICING["low_confidence"]
        assert "限免" in lc["glm-5.3-flash"]
        assert "glm-5.3-flash-free" in lc
        assert _PRICING["low_confidence_bias"]["glm-5.3-flash-free"] == "under"
        assert _PRICING["low_confidence_bias"]["glm-5.3-flash"] == "over"

    @allure.title("ca_core.MODEL_PRICING / TIMED_FREE 兜底种子同步")
    def test_ca_core_seed(self):
        from ca_core import MODEL_PRICING, TIMED_FREE
        assert MODEL_PRICING["glm-5.3-flash-free"]["input"] == 0.8
        assert MODEL_PRICING["glm-5.3-flash-free"]["cache_hit_input"] == 0.23
        assert MODEL_PRICING["glm-5.3-flash"]["cache_hit_input"] == 0.23
        assert TIMED_FREE["glm-5.3-flash-free"] == "2027-01-14"


@allure.feature("WorkBuddy 模型清单（2026-12-31 新年限免）")
@allure.story("活动定义与既有条目不受影响")
class TestEventDefinitionAndRegression:

    @allure.title("_definitions.workbuddy_newyear_free_1231 存在且写明每日额度制定性")
    def test_definition(self):
        text = _PRICING["_definitions"]["workbuddy_newyear_free_1231"]
        assert "每日额度制" in text
        assert "待实测确认" in text
        assert "2027-01-14" in text

    @allure.title("Hy4.1 flash 既有条目不受本次改动影响（限免仍至 01-31）")
    def test_hy41flash_regression(self):
        assert _PRICING["timed_free"]["hy41flash-free"] == "2027-01-31"
        assert _PRICING["display_merge"]["hy41flash-free"] == "hy41flash"
        assert is_workbuddy_timed_free("hy41flash-free", "2027-01-31", channel="gateway") is True

    @allure.title("Kimi K3.2-Flash / MiniMax-M4-Highspeed 不在本次限免名单")
    def test_others_unaffected(self):
        assert "kimi-k3.2-flash" not in _PRICING["timed_free"]
        assert "minimax-m4-highspeed" not in _PRICING["timed_free"]
        assert is_workbuddy_timed_free("kimi-k3.2-flash", "2027-01-05", channel="gateway") is False

    @allure.title("平台积分倍率（0.11x 等）不写进 models，仅 _sources/low_confidence 口径")
    def test_platform_label_boundary(self):
        for key in ("deepseek-v4.1-flash-free", "glm-5.3-flash-free", "deepseek-v4.1-flash", "glm-5.3-flash"):
            platform_only_keys = {"credits_multiplier", "subscription_only", "timed_free_until", "platform_badge"}
            assert not (set(_PRICING["models"][key]) & platform_only_keys), key
