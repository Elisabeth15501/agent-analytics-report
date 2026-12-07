# -*- coding: utf-8 -*-
"""Hy4 flash 免费期延续至 2026-12-31 的边界回归（2026-12-08）。

权威源是 scripts/pricing.json 的 timed_free 段；ca_core.TIMED_FREE 只是冷启动
兜底种子，两者必须同值，否则定价会在配置加载失败时悄悄回退到旧截止日。
"""
import json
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
from adapters.workbuddy import is_workbuddy_timed_free


@allure.feature("定价（Hy4 flash 限免延期）")
@allure.story("2026-12-31 截止边界")
class TestHy4flashFreeExtension:

    @allure.title("pricing.json 权威源与 ca_core 兜底种子同为 2026-12-31")
    def test_authority_and_seed_aligned(self):
        cfg = json.loads((_SKILL_ROOT / "scripts" / "pricing.json").read_text(encoding="utf-8"))
        assert cfg["timed_free"]["hy4flash-free"] == "2026-12-31"
        assert ca_core.TIMED_FREE["hy4flash-free"] == "2026-12-31"

    @allure.title("官方通道 12 月全月仍限免，截止日含 12-31")
    @pytest.mark.parametrize("day", ["2026-12-01", "2026-12-15", "2026-12-31"])
    def test_gateway_free_through_december(self, day):
        assert is_workbuddy_timed_free("hy4flash-free", day, "gateway") is True
        assert price_of("hy4flash-free", channel="gateway", as_of_date=day) == (0.0, 0.0)

    @allure.title("次年 1 月起恢复标准价，不再归零")
    @pytest.mark.parametrize("day", ["2027-01-01", "2027-02-15"])
    def test_gateway_priced_after_deadline(self, day):
        assert is_workbuddy_timed_free("hy4flash-free", day, "gateway") is False
        assert price_of("hy4flash-free", channel="gateway", as_of_date=day) == (0.5, 2.0)

    @allure.title("自定义端点不受延期影响，12 月仍按标准价")
    def test_custom_local_unchanged(self):
        assert is_workbuddy_timed_free("hy4flash-free", "2026-12-15", "custom-local") is False
        assert price_of("hy4flash-free", channel="custom-local", as_of_date="2026-12-15") == (0.5, 2.0)
