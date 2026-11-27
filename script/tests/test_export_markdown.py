"""exporter.render_markdown 单测（加2 / API-3：Markdown 导出）

验收口径：关键段落齐全、字段缺失优雅降级（"-"不崩）、
风险表用契约 camelCase 键（ruleId）渲染——2026-11-27 契约修复的回归保障。
另含 main._finding_dict 的 rule_id → ruleId 序列化回归测试。
"""

from scanners import Finding
from exporter import render_markdown


def _sample_report() -> dict:
    """最小可用报告样本（契约 camelCase 键，与 API-2 done 态 report 同构）"""
    return {
        "repoUrl": "https://github.com/octocat/Hello-World",
        "commitSha": "abcdef1234567890",
        "defaultBranch": "main",
        "fileCount": 12,
        "totalScore": 76,
        "verdict": "fixable",
        "dimensions": [
            {"key": "completeness", "name": "完整度", "score": 20, "max": 25},
            {"key": "secret", "name": "密钥安全", "score": None, "max": 25},
        ],
        "findings": [
            {
                "ruleId": "PATH_MAC_HOME", "severity": "warn",
                "file": "config.py", "line": 3, "masked": "/Users/zh***code",
                "context": "home = '/Users/zhang/code'", "fix": "改相对路径或环境变量拼接",
            },
        ],
        "completeness": {
            "has_readme": True, "readme_quality": False, "readme_file": "README.md",
            "has_dependency_file": False, "dependency_file": None,
            "ecosystem": None, "start_scripts": ["start.bat"],
        },
        "summaryText": "检出 0 项高危 / 1 项中危风险，总分 76",
        "aiAdvice": {"available": True, "summary": "整体可接入",
                     "adviceList": ["补充 README 使用说明"], "model": "qwen-max"},
    }


def test_markdown_key_sections_present():
    """关键段落：标题/仓库/commit/评分结论/四维/完整度/风险清单/AI 建议/页脚"""
    md = render_markdown(_sample_report())
    assert "Git 仓库接入体检报告" in md
    assert "https://github.com/octocat/Hello-World" in md
    assert "abcdef1234567890" in md and "main" in md
    assert "76 / 100" in md and "修复后可接入" in md
    assert "检出 0 项高危 / 1 项中危风险，总分 76" in md
    assert "四维得分" in md and "完整度" in md and "密钥安全" in md and "未评" in md
    assert "完整度面板" in md and "有但简略" in md and "start.bat" in md
    assert "风险清单（1 条" in md
    assert "AI 接入建议" in md and "qwen-max" not in md  # 模型名不进导出正文
    assert "Git 仓库接入体检工具生成" in md  # 页脚


def test_markdown_finding_row_uses_camelcase():
    """风险表行用契约键 ruleId 渲染（2026-11-27 空列 bug 的导出侧回归）"""
    md = render_markdown(_sample_report())
    assert "PATH_MAC_HOME" in md
    assert "config.py:3" in md
    assert "/Users/zh***code" in md
    assert "改相对路径或环境变量拼接" in md
    assert "中危" in md


def test_markdown_empty_findings():
    """零风险：渲染'未检出风险项'而非空表"""
    r = _sample_report()
    r["findings"] = []
    md = render_markdown(r)
    assert "风险清单（0 条" in md and "未检出风险项" in md


def test_markdown_degraded_ai_advice():
    """AI 降级态如实导出原因，不丢段落"""
    r = _sample_report()
    r["aiAdvice"] = {"available": False, "reason": "额度不足"}
    md = render_markdown(r)
    assert "额度不足" in md


def test_markdown_minimal_report_no_crash():
    """字段大面积缺失时优雅降级：不抛异常、占位 '-' 兜底"""
    r = {
        "repoUrl": "u", "commitSha": "s", "totalScore": None, "verdict": None,
        "dimensions": [], "findings": [], "summaryText": "",
    }
    md = render_markdown(r)
    assert "Git 仓库接入体检报告" in md
    assert "- / 100" in md  # totalScore 缺失降级


def test_finding_dict_rule_id_to_camelcase():
    """main._finding_dict：rule_id → ruleId，其余键同名直传（契约修复回归）"""
    import main
    f = Finding(rule_id="WIN_SCRIPT", severity="info", file="run.bat",
                line=1, masked="run.bat", context="", fix="补充说明")
    d = main._finding_dict(f)
    assert d["ruleId"] == "WIN_SCRIPT"
    assert "rule_id" not in d
    assert d["severity"] == "info" and d["file"] == "run.bat" and d["line"] == 1
