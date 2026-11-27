"""advisor 单测（R11）——不真调 LLM（网络/额度不可控），测纯函数与降级路径。

覆盖：prompt 构造（只喂摘要不喂全码）/ JSON 提取容错（```json 包裹）/
契约校验（缺字段拒绝）/ advise 的重试与降级（monkeypatch 模拟 LLM 行为）。
"""

import pytest

import advisor
from advisor import AiUnavailable, _extract_json, advise, build_prompt


def _mk_report() -> dict:
    """构造体检报告（build_prompt 的输入形态）。"""
    return {
        "totalScore": 25,
        "verdict": "blocked",
        "dimensions": [
            {"key": "secrets", "name": "密钥安全", "score": 0, "max": 40},
            {"key": "completeness", "name": "完整度", "score": 22, "max": 30},
        ],
        "findings": [
            # snake_case 形态（主链路 vars(Finding) 的真实键名——2026-11-27 实测揪出的 KeyError）
            {"rule_id": "SECRET_OPENAI", "severity": "critical", "file": "config.js", "line": 1},
            {"ruleId": "PATH_WIN_DISK", "severity": "warn", "file": "app.js", "line": 2},
        ],
        "completeness": {"has_readme": True, "readme_quality": True,
                         "ecosystem": "pip/Python", "start_scripts": []},
    }


# ================= prompt 构造（D4：上下文控制） =================

def test_build_prompt_feeds_summary_not_code():
    """prompt 只含摘要：四维/风险/完整度，且不含任何"喂全码"的痕迹。
    （含 snake_case rule_id 与 camelCase ruleId 双形态——2026-11-27 KeyError 修复的回归位）"""
    prompt = build_prompt(_mk_report())
    assert "25/100" in prompt and "blocked" in prompt
    assert "密钥安全 0/40" in prompt
    assert "SECRET_OPENAI" in prompt and "config.js" in prompt
    assert "PATH_WIN_DISK" in prompt and "app.js" in prompt
    # 摘要式：不含"请分析以下完整代码"之类引导（防把克隆内容整包外发）
    assert "完整代码" not in prompt
    # JSON 输出约定必须在 prompt 里
    assert "adviceList" in prompt and "summary" in prompt


# ================= JSON 提取容错 =================

@pytest.mark.parametrize("text", [
    '{"summary": "ok", "adviceList": ["a"]}',
    '前置废话```json\n{"summary": "ok", "adviceList": ["a"]}\n```后置废话',
    '{"summary": "结论", "adviceList": ["建议1", "建议2"]}',
])
def test_extract_json_ok(text):
    data = _extract_json(text)
    assert data["summary"] and isinstance(data["adviceList"], list)


def test_extract_json_missing():
    """无 JSON 的输出 → AiUnavailable。"""
    with pytest.raises(AiUnavailable):
        _extract_json("抱歉我不能给出 JSON")


def test_extract_json_broken():
    """半截 JSON → AiUnavailable（不抛裸 JSONDecodeError）。"""
    with pytest.raises(AiUnavailable):
        _extract_json('{"summary": "broken', )


# ================= advise 主流程（monkeypatch 模拟 LLM） =================

def test_advise_success(monkeypatch):
    """LLM 正常返回约定 JSON → advise 产出 dict（含 model 名）。"""
    good = '{"summary": "存在密钥风险，先轮换", "adviceList": ["轮换密钥", "改环境变量"]}'
    monkeypatch.setattr(advisor, "_call_llm", lambda p: good)
    result = advise(_mk_report())
    assert result["summary"].startswith("存在密钥风险")
    assert result["adviceList"] == ["轮换密钥", "改环境变量"]
    assert result["model"] == advisor.LLM_MODEL


def test_advise_retries_then_success(monkeypatch):
    """第一次输出坏 JSON、第二次好——advise 应重试成功（双层降级的重试层）。"""
    calls = iter(["坏输出没有 JSON", '{"summary": "s", "adviceList": ["b"]}'])
    monkeypatch.setattr(advisor, "_call_llm", lambda p: next(calls))
    result = advise(_mk_report())
    assert result["summary"] == "s"


def test_advise_quota_downgrade(monkeypatch):
    """LLM 报额度不足 → AiUnavailable（main.py 据此置降级占位卡片）。"""
    def boom(prompt):
        raise AiUnavailable("AI 额度不足（模型 qwen-turbo 免费额度耗尽）")
    monkeypatch.setattr(advisor, "_call_llm", boom)
    with pytest.raises(AiUnavailable, match="额度不足"):
        advise(_mk_report())


def test_advise_contract_violation_rejected(monkeypatch):
    """输出 JSON 缺 adviceList 字段 → 判不可用（重试后抛 AiUnavailable）。"""
    bad = '{"summary": "有 summary 而已"}'
    monkeypatch.setattr(advisor, "_call_llm", lambda p: bad)
    with pytest.raises(AiUnavailable, match="重试"):
        advise(_mk_report())


def test_advise_missing_key(monkeypatch):
    """环境变量无 key → 安静降级（AiUnavailable，不打扰主流程）。"""
    monkeypatch.delenv("AI_API_KEY", raising=False)
    monkeypatch.setattr(advisor, "_call_llm", advisor._call_llm)  # 走真实 _call_llm 入口
    with pytest.raises(AiUnavailable, match="AI_API_KEY"):
        advise(_mk_report())
