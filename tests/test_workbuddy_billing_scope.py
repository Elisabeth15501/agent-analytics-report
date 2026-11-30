# -*- coding: utf-8 -*-
"""P1-3 计费规则归属验收：WorkBuddy 平台规则只作用于官方通道。

四条硬断言：
  1. custom-local:hy4flash-free 限免期内按 API 标准价（0.5/2），不归零；
  2. custom-local:glm-5 不标「官方已下架」（自定义端点复用标准价）；
  3. claude-code 源同名 hy4flash-free 不受 WorkBuddy 限免；
  4. WorkBuddy gateway 的 hy4flash-free 仍归零（零漂移）。
"""
import os
import sys
from pathlib import Path

import allure
import pytest

_SKILL_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_SKILL_ROOT / "scripts"), str(_SKILL_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ca_core
from ca_core import price_of
from adapters.workbuddy import (
    is_workbuddy_delisted,
    is_workbuddy_timed_free,
    platform_rules_apply,
    workbuddy_glm52_multiplier,
)


@allure.feature("计费规则归属（P1-3）")
@allure.story("通道门控")
class TestBillingScope:

    @allure.title("custom-local 限免期内按标准价，不归零")
    def test_custom_local_not_timed_free(self):
        # 限免判定：官方通道 True，custom-local False
        assert is_workbuddy_timed_free("hy4flash-free", "2026-11-20", "gateway") is True
        assert is_workbuddy_timed_free("hy4flash-free", "2026-11-20", "custom-local") is False
        # 计价：custom-local 拿到 API 文档标准价 0.5/2，不是 ¥0
        assert price_of("hy4flash-free", channel="custom-local", as_of_date="2026-11-20") == (0.5, 2.0)

    @allure.title("custom-local 下架模型不标官方已下架，但价仍可复用")
    def test_custom_local_not_delisted(self):
        assert is_workbuddy_delisted("glm-5", "gateway") is True
        assert is_workbuddy_delisted("glm-5", "custom-local") is False
        # 标准价全通道可查（下架价本身是 API 刊例价）
        assert price_of("glm-5", channel="custom-local") == (6.0, 22.0)

    @allure.title("claude-code 源同名限免模型不套 WorkBuddy 限免")
    def test_claude_code_not_timed_free(self):
        assert platform_rules_apply("claude-code") is False
        assert is_workbuddy_timed_free("hy4flash-free", "2026-11-20", "claude-code") is False
        assert price_of("hy4flash-free", channel="claude-code", as_of_date="2026-11-20") == (0.5, 2.0)

    @allure.title("WorkBuddy gateway 限免模型仍归零（零漂移）")
    def test_gateway_timed_free_unchanged(self):
        assert platform_rules_apply("gateway") is True
        assert price_of("hy4flash-free", channel="gateway", as_of_date="2026-11-20") == (0.0, 0.0)

    @allure.title("GLM-5.2 夜猫子折扣仅官方通道")
    def test_glm52_multiplier_scope(self):
        assert workbuddy_glm52_multiplier("glm-5.2", "gateway") == 0.79
        assert workbuddy_glm52_multiplier("glm-5.2", "custom-local") == 1.0

    @allure.title("下架价表已与 skill 标准价表物理分离")
    def test_delisted_price_separated(self):
        assert "glm-5" in ca_core.DELISTED_PRICING
        assert "glm-5" not in ca_core.MODEL_PRICING
