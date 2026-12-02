# -*- coding: utf-8 -*-
"""P3-3 回归：LOW_CONFIDENCE 模块级值绑定不跟随 monkeypatch（non-假绿）。

背景（批次6 兼容排查 §4.3）：
  - ca_billing.py 原用 `from ca_core import LOW_CONFIDENCE` 值绑定，
    patch `ca_core.LOW_CONFIDENCE` 后展示字段 `meta["low_confidence"]` 不跟随；
  - 行为判定走 `ca_core.low_confidence_reason()`（函数内引用，本就跟随）。

修复：decorate_pricing_meta 改用 `ca_core.LOW_CONFIDENCE` 模块引用。
本文件锁死两条断言，防止将来回退成值绑定后测试假绿：
  1. patch ca_core.LOW_CONFIDENCE 后 meta 展示字段跟随；
  2. 行为判定（low_confidence_reason）与展示口径一致（同一 patch 同时命中）。
"""
import sys
from pathlib import Path

import allure

_SKILL_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_SKILL_ROOT / "scripts"), str(_SKILL_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ca_core  # noqa: E402
from ca_billing import decorate_pricing_meta  # noqa: E402


@allure.feature("计费透明度（P3-3）")
@allure.story("LOW_CONFIDENCE 绑定一致性")
class TestLowConfidenceBinding:

    def test_meta_follows_patched_low_confidence(self, monkeypatch):
        """patch ca_core.LOW_CONFIDENCE 后，meta 展示字段必须跟随（原来不跟随=假绿）。"""
        patched = {"patched-model": "测试：运行时注入的低置信度原因"}
        monkeypatch.setattr(ca_core, "LOW_CONFIDENCE", patched)

        result = {"meta": {}}
        decorate_pricing_meta(result)

        assert result["meta"]["low_confidence"] == patched, (
            "展示字段仍指向旧 dict（from-import 值绑定），P3-3 修复回退"
        )

    def test_meta_follows_patched_bias(self, monkeypatch):
        """low_confidence_bias 同为展示字段，patch 后也必须跟随。"""
        patched = {"patched-model": "over"}
        monkeypatch.setattr(ca_core, "LOW_CONFIDENCE_BIAS", patched)

        result = {"meta": {}}
        decorate_pricing_meta(result)

        assert result["meta"]["low_confidence_bias"] == patched

    def test_behavior_and_display_share_same_patched_source(self, monkeypatch):
        """行为判定与展示字段命中同一 patch 源（口径一致，无假绿）。"""
        patched = {"glm-5.2": "测试：低置信度"}
        monkeypatch.setattr(ca_core, "LOW_CONFIDENCE", patched)

        # 行为判定：函数内引用，跟随 patch
        assert ca_core.low_confidence_reason("glm-5.2") == patched["glm-5.2"]
        # 展示字段：修复后同样跟随
        result = {"meta": {}}
        decorate_pricing_meta(result)
        assert "glm-5.2" in result["meta"]["low_confidence"]
