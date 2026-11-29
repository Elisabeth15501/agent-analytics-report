# -*- coding: utf-8 -*-
"""阶段 2 / P0：auto 探测与默认切换验收 B1–B8。

探测函数通过 roots/env 注入 tmp_path，绝不读用户真实目录。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import allure

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SKILL_DIR))

from ca_detect import (  # noqa: E402
    PRIORITY, detect_source, detect_host, HOST_PATH_HINTS, HOST_ENV_HINTS,
)
from adapters.generic import detect_openclaw_layout  # noqa: E402

PY = sys.executable
pytestmark = [pytest.mark.regression, pytest.mark.integration]


def _roots(tmp, names, env):
    """在 tmp 下造标志目录；未列入的源给空目录，杜绝回落到用户真实目录。"""
    roots = {}
    for name in ("workbuddy", "claude-code", "codex", "qwenwork"):
        # 未列入的源给一个不存在的路径，确保 _probe 判定为未命中
        p = tmp / f"root-{name}" if name in names else tmp / f"missing-{name}"
        if name in names:
            p.mkdir(parents=True, exist_ok=True)
            if name == "workbuddy":
                (p / "traces").mkdir(exist_ok=True)
            elif name == "qwenwork":
                (p / "projects").mkdir(exist_ok=True)
        roots[name] = p
    # dumate 是 SQLite 文件而非标志目录；命中时造一个真 db，未命中给不存在路径，
    # 绝不回落到测试机真实的 %APPDATA%/qianfan-desktop-app。
    dp = (tmp / "root-dumate" / "opencode.db") if "dumate" in names \
        else (tmp / "missing-dumate" / "opencode.db")
    if "dumate" in names:
        dp.parent.mkdir(parents=True, exist_ok=True)
        dp.write_bytes(b"sqlite-fixture")
    roots["dumate"] = dp
    return roots


def _detect(tmp, names, explicit="auto", capsys=None, skill_root=None):
    env = {"OPENCLAW_HOME": str(tmp / "no-openclaw")}
    roots = _roots(tmp, names, env)
    decision = detect_source(explicit, roots=roots, env=env, skill_root=skill_root)
    return decision, capsys.readouterr().err if capsys else ""


# ── B1 / B5 / B6：显式绕过、互斥优先级、可观测 ──────────────────────────────

@allure.feature("auto 源探测")
@allure.title("B1/B6 显式 source 完全绕过探测，generic 仍可显式使用")
@pytest.mark.parametrize("explicit", ["workbuddy", "claude-code", "codex", "qwenwork", "dumate", "generic"])
def test_explicit_bypass(tmp_path, explicit, capsys):
    decision, err = _detect(tmp_path, ["workbuddy", "codex"], explicit=explicit, capsys=capsys)
    assert decision["source"] == explicit
    assert decision["explicit"] is True
    assert "跳过自动探测" in err
    assert decision["hits"] == {}


# 宿主 skill 路径提示：新规则下 auto 必须先识别宿主才能命中专用源。
_HOST_HINT = {
    "workbuddy": r"C:\Users\x\.workbuddy\skills\agent-analytics-report",
    "claude-code": r"C:\Users\x\.claude\skills\agent-analytics-report",
    "codex": r"C:\Users\x\.codex\skills\agent-analytics-report",
    "qwenwork": r"C:\Users\x\.qwenworkcn\skills\agent-analytics-report",
    "dumate": r"C:\Users\x\AppData\Roaming\qianfan-desktop-app\qianfan_desk_xdg\h\data\skills\user\agent-analytics-report",
}


@allure.feature("auto 源探测")
@allure.title("B2 宿主匹配且单源存在时按标志命中")
@pytest.mark.parametrize("name", ["workbuddy", "claude-code", "codex", "qwenwork", "dumate"])
def test_single_source_hit(tmp_path, name):
    decision, _ = _detect(tmp_path, [name], skill_root=_HOST_HINT[name])
    assert decision["source"] == name
    assert name in decision["hits"]
    assert decision["reason"] == "host"


@allure.feature("auto 源探测")
@allure.title("B3 无宿主信号走 generic（兜底源不参与标志探测）")
def test_fallback_generic(tmp_path, capsys):
    decision, err = _detect(tmp_path, [], capsys=capsys)
    assert decision["source"] == "generic"
    assert decision["reason"] == "no_host"
    assert decision["host"] is None
    assert "未能识别宿主" in err


@allure.feature("auto 源探测")
@allure.title("B4 dumate 宿主识别后 opencode.db 命中被 auto 采用")
def test_dumate_hit_by_host(tmp_path):
    hint = _HOST_HINT["dumate"]
    # 单独存在 → 命中 dumate
    decision = _host_decision(tmp_path, hint, ["dumate"])
    assert decision["source"] == "dumate"
    assert "dumate" in decision["hits"]
    assert decision["reason"] == "host"
    # workbuddy 与 dumate 并存，但宿主是百度搭子 → dumate 胜（跨宿主不误采）
    decision2 = _host_decision(tmp_path, hint, ["workbuddy", "dumate"])
    assert decision2["source"] == "dumate"
    assert "dumate" in decision2["hits"]
    assert "宿主为 dumate" in decision2["skipped"]["workbuddy"]
    # dumate 标志缺失 → generic（host_no_data），不回退 workbuddy
    decision3 = _host_decision(tmp_path, hint, [])
    assert decision3["source"] == "generic"
    assert decision3["reason"] == "host_no_data"


@allure.feature("auto 源探测")
@allure.title("B5 宿主命中后只选该源，其它命中源在 stderr 显式标为跳过")
def test_host_exclusive(tmp_path, capsys):
    decision, err = _detect(
        tmp_path, ["qwenwork", "codex", "claude-code", "workbuddy", "dumate"],
        capsys=capsys, skill_root=_HOST_HINT["workbuddy"],
    )
    assert decision["source"] == "workbuddy"
    assert decision["host"] == "workbuddy"
    assert set(decision["hits"]) == {"workbuddy", "claude-code", "codex", "qwenwork", "dumate"}
    for skipped in ("claude-code", "codex", "qwenwork", "dumate"):
        assert f"跳过 {skipped}：命中但宿主为 workbuddy" in err
    assert "auto 由宿主驱动" in err


# ── H1–H6：宿主感知（2026-11-28）─────────────────────────────────────────
# 信号优先级 skill 路径 > env；只提升已命中的源；无信号时固定优先级完全不变。

def _host_decision(tmp, root_hint, names, env_extra=None):
    env = {"OPENCLAW_HOME": str(tmp / "none")}
    env.update(env_extra or {})
    roots = _roots(tmp, names, env)
    return detect_source(
        "auto", roots=roots, env=env, report=False, skill_root=root_hint,
    )


@allure.feature("auto 源探测")
@allure.title("H1 三宿主路径信号：百度搭子 / 千问 / WorkBuddy 各自采用对应适配器")
@pytest.mark.parametrize("path_hint,host_source", [
    (r"C:\Users\x\AppData\Roaming\qianfan-desktop-app\qianfan_desk_xdg\h\data\skills\user\agent-analytics-report", "dumate"),
    (r"C:\Users\x\.qwenworkcn\skills\agent-analytics-report", "qwenwork"),
    (r"C:\Users\x\.workbuddy\skills\agent-analytics-report", "workbuddy"),
])
def test_host_path_promotes_source(tmp_path, path_hint, host_source):
    # 全源命中：宿主是谁就用谁，不再看固定优先级
    names = ["workbuddy", "claude-code", "codex", "qwenwork", "dumate"]
    decision = _host_decision(tmp_path, path_hint, names)
    assert decision["host"] == host_source
    assert "skill 路径命中" in decision["host_evidence"]
    assert decision["source"] == host_source
    assert decision["reason"] == "host"
    assert decision["host_promoted"] is (host_source != "workbuddy")
    # 被让位的 workbuddy 必须在 skipped 里显式可见
    if host_source != "workbuddy":
        assert "宿主为 " + host_source in decision["skipped"]["workbuddy"]


@allure.feature("auto 源探测")
@allure.title("H2 env 标记兜底：源码仓库路径无宿主特征时按 env 识别")
def test_host_env_fallback(tmp_path):
    env = {"CLIENT_INFO_PRODUCT_NAME": "WorkBuddy", "OPENCLAW_HOME": str(tmp_path / "none")}
    roots = _roots(tmp_path, ["workbuddy", "dumate"], env)
    decision = detect_source(
        "auto", roots=roots, env=env, report=False,
        skill_root=tmp_path / "dev" / "agent-analytics-report",
    )
    assert decision["host"] == "workbuddy"
    assert "CLIENT_INFO_PRODUCT_NAME" in decision["host_evidence"]
    assert decision["source"] == "workbuddy"
    assert decision["reason"] == "host"


@allure.feature("auto 源探测")
@allure.title("H3 无宿主信号：一律 generic，不再用固定优先级猜测")
def test_host_no_signal(tmp_path):
    decision = _host_decision(tmp_path, tmp_path / "dev" / "agent-analytics-report",
                              ["workbuddy", "qwenwork", "dumate"])
    assert decision["host"] is None
    assert decision["host_promoted"] is False
    assert decision["source"] == "generic"
    assert decision["reason"] == "no_host"
    # 命中的源仍记录，但全部标为「宿主未识别、未采用」
    assert "workbuddy" in decision["hits"]
    assert "宿主未识别" in decision["skipped"]["workbuddy"]


@allure.feature("auto 源探测")
@allure.title("H4 路径与 env 冲突：以 skill 路径为准（谁加载 skill 就是谁在跑）")
def test_host_path_wins_conflict(tmp_path):
    decision = _host_decision(
        tmp_path,
        r"C:\Users\x\AppData\Roaming\qianfan-desktop-app\qianfan_desk_xdg\h\data\skills\user\agent-analytics-report",
        ["workbuddy", "dumate"],
        env_extra={"CLIENT_INFO_PRODUCT_NAME": "WorkBuddy"},
    )
    assert decision["host"] == "dumate"
    assert decision["source"] == "dumate"
    assert decision["host_promoted"] is True


@allure.feature("auto 源探测")
@allure.title("H5 宿主源未命中：generic（host_no_data），绝不回退其它宿主")
def test_host_source_not_hit(tmp_path):
    decision = _host_decision(
        tmp_path,
        r"C:\Users\x\.qwenworkcn\skills\agent-analytics-report",
        ["workbuddy", "dumate"],  # qwenwork 标志不存在
    )
    assert decision["host"] == "qwenwork"
    assert "qwenwork" not in decision["hits"]
    assert decision["source"] == "generic"
    assert decision["host_promoted"] is False
    assert decision["reason"] == "host_no_data"


@allure.feature("auto 源探测")
@allure.title("H6 显式 --source 绕过宿主识别（S2.5 不变）")
def test_host_explicit_bypass(tmp_path):
    env = {"CLIENT_INFO_PRODUCT_NAME": "WorkBuddy", "OPENCLAW_HOME": str(tmp_path / "none")}
    roots = _roots(tmp_path, ["dumate"], env)
    decision = detect_source(
        "dumate", roots=roots, env=env, report=False,
        skill_root=tmp_path / "qianfan-desktop-app" / "skills" / "agent-analytics-report",
    )
    assert decision["source"] == "dumate"
    assert decision["explicit"] is True
    assert decision["host"] is None
    assert decision["host_promoted"] is False


@allure.feature("auto 源探测")
@allure.title("H7 detect_host 纯函数：无副作用、三表结构完整")
def test_detect_host_pure(tmp_path):
    assert detect_host(env={}, skill_root=tmp_path / "dev" / "repo") == (None, "")
    for _needles, source in HOST_PATH_HINTS:
        assert source in PRIORITY
    for _key, _values, source in HOST_ENV_HINTS:
        assert source in PRIORITY


# ── B8：OpenClaw 双路径探测扩展点（不写解析器）────────────────────────────

def _openclaw_home(tmp, variant):
    base = tmp / f"oc-{variant}"
    agent = base / ".openclaw" / "agents" / "main" / "agent"
    agent.mkdir(parents=True)
    if variant in ("sqlite", "both"):
        (agent / "openclaw-agent.sqlite").write_bytes(b"not-a-real-db")
    if variant in ("jsonl", "both"):
        (agent / "history.jsonl").write_text("{}\n", encoding="utf-8")
    return base


@allure.feature("auto 源探测")
@allure.title("B8 OpenClaw 双路径探测：SQLite 优先 / 旧 JSONL 兼容 / 空目录不臆造")
@pytest.mark.parametrize("variant,preferred", [
    ("sqlite", "sqlite"), ("jsonl", "jsonl"), ("both", "sqlite"), ("empty", None),
])
def test_openclaw_probe(tmp_path, variant, preferred):
    home = _openclaw_home(tmp_path, variant)
    oc_root = home / ".openclaw"
    result = detect_openclaw_layout(env={"OPENCLAW_HOME": str(oc_root)})
    assert result["preferred"] == preferred
    assert result["found"] == (preferred is not None)
    assert "未实现 OpenClaw 解析器" in result["note"]
    roots = _roots(home.parent / f"roots-{variant}", [], {})
    roots["openclaw"] = oc_root
    decision = detect_source(
        "auto", roots=roots, env={"OPENCLAW_HOME": str(oc_root)}, report=False,
    )
    assert decision["source"] == "generic"  # 不注册 source


# ── B3 / B7：CLI 黑盒（默认 auto）───────────────────────────────────────────

def _cli(tmp, source=None, extra=None, env_extra=None):
    env = os.environ.copy()
    # 宿主感知：清掉继承的宿主 env 标记与 skill 路径覆盖，让测试从「无宿主」基线出发；
    # 需要特定宿主时用 env_extra 显式注入 SKILL_ROOT_ENV（AAR_SKILL_ROOT）。
    for key in ("CLIENT_INFO_PRODUCT_NAME", "WORKBUDDY_APPLICATION_NAME",
                "CODEBUDDY_HOST", "CLAUDECODE", "AAR_SKILL_ROOT"):
        env.pop(key, None)
    env.update({
        "HOME": str(tmp), "USERPROFILE": str(tmp),
        "QWENWORK_HOME": str(tmp / "empty-qw"),
        "CLAUDE_PROJECTS_DIR": str(tmp / "empty-claude"),
        "CODEX_HOME": str(tmp / "empty-codex"),
        "OPENCLAW_HOME": str(tmp / "empty-openclaw"),
        "GENERIC_HOME": str(tmp / "empty-generic"),
        "GENERIC_PROJECTS_DIR": str(tmp / "empty-generic" / "projects"),
        # dumate 已入 auto：显式指向不存在的 db，杜绝读到测试机真实百度搭子库
        "DUMATE_DB_PATH": str(tmp / "empty-dumate" / "opencode.db"),
        "APPDATA": str(tmp / "empty-appdata"),
    })
    env.update(env_extra or {})
    out = tmp / "auto.json"
    cmd = [PY, str(SCRIPTS / "collect_usage_data.py"),
           "--start", "2026-02-16", "--end", "2026-02-17", "--output", str(out)]
    if source:
        cmd += ["--source", source]
    cmd += extra or []
    proc = subprocess.run(cmd, cwd=str(SKILL_DIR), env=env, capture_output=True, text=True)
    return proc, (json.loads(out.read_text(encoding="utf-8")) if out.exists() else {})


@allure.feature("auto 源探测")
@allure.title("B3 默认 auto 无标志目录 → generic 报告零金额")
def test_cli_default_auto_fallback(tmp_path):
    proc, data = _cli(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert data["meta"]["source"] == "generic"
    assert data["meta"]["cost_mode"] == "tokens_only"
    assert data["summary"]["total_cost"] == 0
    assert "未能识别宿主" in proc.stderr


@allure.feature("auto 源探测")
@allure.title("B7 宿主=workbuddy 且标志命中时不强制 tokens-only，能力不退化")
def test_cli_auto_hits_workbuddy(tmp_path):
    wb = tmp_path / ".workbuddy"
    (wb / "traces").mkdir(parents=True)
    proc, data = _cli(tmp_path, env_extra={
        "AAR_SKILL_ROOT": str(tmp_path / ".workbuddy" / "skills" / "agent-analytics-report"),
    })
    assert proc.returncode == 0, proc.stderr
    assert data["meta"]["source"] == "workbuddy"
    assert "宿主 workbuddy 命中" in proc.stderr
    # 强制 tokens-only 只发生在 generic 分支；workbuddy 保持 auto 计费判定
    assert "tokens-only" not in " ".join(a for a in proc.args if isinstance(a, str))
    assert data["meta"]["cost_supported"] is not False


@allure.feature("auto 源探测")
@allure.title("B6 显式 generic 在 auto 默认下仍可用")
def test_cli_explicit_generic(tmp_path):
    proc, data = _cli(tmp_path, source="generic")
    assert proc.returncode == 0, proc.stderr
    assert data["meta"]["source"] == "generic"
    assert "跳过自动探测" in proc.stderr


@allure.feature("auto 源探测")
@allure.title("B9 auto 命中 dumate：端到端 source=dumate 且 tokens-only")
def test_cli_auto_hits_dumate(tmp_path):
    import sqlite3
    db = tmp_path / "dumate-data" / "opencode.db"
    db.parent.mkdir(parents=True)
    con = sqlite3.connect(str(db))
    con.execute("CREATE TABLE session (id TEXT, title TEXT, directory TEXT, "
                "time_created INTEGER, time_updated INTEGER, model_settings TEXT, "
                "source TEXT, channel TEXT, type TEXT, time_deleted INTEGER)")
    con.execute("CREATE TABLE message (id TEXT, session_id TEXT, time_created INTEGER, "
                "data TEXT, time_deleted INTEGER)")
    con.execute("INSERT INTO session VALUES ('s1','修复登录 bug','/tmp/x',?,?,?,?,?,?,NULL)",
                (1761993600000, 1761993600000, '{}', '', '', 'default'))
    con.execute("INSERT INTO message VALUES ('m1','s1',?,?,NULL)",
                (1761993600000, json.dumps({
                    "role": "assistant", "modelID": "glm-5",
                    "tokens": {"total": 100, "input": 60, "output": 30,
                               "cache": {"read": 10, "write": 0}},
                    "time": {"created": 1761993600000, "completed": 1761993601000},
                })))
    con.commit()
    con.close()
    # 其它源全空，仅 dumate 有真实 db；注入百度搭子宿主 + 覆盖 DUMATE_DB_PATH
    proc, data = _cli(tmp_path, env_extra={
        "DUMATE_DB_PATH": str(db),
        "AAR_SKILL_ROOT": str(tmp_path / "qianfan-desktop-app" / "qianfan_desk_xdg"
                              / "h" / "data" / "skills" / "user" / "agent-analytics-report"),
    })
    assert proc.returncode == 0, proc.stderr
    assert data["meta"]["source"] == "dumate"
    assert data["meta"]["cost_mode"] == "tokens_only"
    assert data["summary"]["total_cost"] == 0
    assert "宿主 dumate 命中" in proc.stderr
