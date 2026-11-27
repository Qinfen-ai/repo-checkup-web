"""评分引擎（R6，对应技术方案 3.5 权重表 + 需求说明书 R6 验收标准）

权重（README 公开的同一张表）：
  密钥安全 40 | 完整度 30 | 硬编码路径 20 | Windows 脚本 10
一票否决：任一 critical 密钥命中 → 总分封顶 25（密钥入库是"能不能接入"的先决问题）
定性三档：≥80 ready 可直接接入 | 50–79 fixable 修复后可接入 | <50 或触否决 blocked
"""

from dataclasses import dataclass

from scanners import Finding

# ===== 维度满分（与文档 3.5 表一致；调整权重改这里 + 同步 README）=====
MAX_SECRETS = 40
MAX_COMPLETENESS = 30
MAX_PATHS = 20
MAX_WIN_SCRIPTS = 10


@dataclass
class ScoreResult:
    """评分产物：总分 + 四维分项 + 定性结论（report 的三块核心字段）"""
    total_score: int
    verdict: str          # ready | fixable | blocked
    dimensions: list      # [{key, name, score, max}]，与契约 3.7 dimensions 同构
    veto_triggered: bool  # 是否触发一票否决（答辩/复盘用透明度信号）


def _score_secrets(findings: list[Finding]) -> int:
    """密钥安全 40 分：critical 每条 -20，warn 每条 -5，扣完为止。"""
    score = MAX_SECRETS
    for f in findings:
        if f.rule_id.startswith("SECRET_"):
            score -= 20 if f.severity == "critical" else 5
    return max(score, 0)


def _score_paths(findings: list[Finding]) -> int:
    """硬编码路径 20 分：warn 每条 -2（白名单降级后的路径命中同价），扣完为止。"""
    score = MAX_PATHS
    for f in findings:
        if f.rule_id.startswith("PATH_") and f.severity == "warn":
            score -= 2
    return max(score, 0)


def _score_win_scripts(findings: list[Finding]) -> int:
    """Windows 脚本 10 分：info 每条 -3（提示性定位），扣完为止。"""
    score = MAX_WIN_SCRIPTS
    for f in findings:
        if f.rule_id == "WIN_SCRIPT":
            score -= 3
    return max(score, 0)


def _score_completeness(panel: dict) -> int:
    """完整度 30 分：README 12（有无 6 + 质量 6）/ 依赖清单 10 / 启动脚本 8。"""
    score = 0
    if panel.get("has_readme"):
        score += 6
        if panel.get("readme_quality"):
            score += 6
    if panel.get("has_dependency_file"):
        score += 10
    if panel.get("start_scripts"):
        score += 8
    return min(score, MAX_COMPLETENESS)


def compute_score(findings: list[Finding], completeness_panel: dict) -> ScoreResult:
    """四维加权 → 一票否决检查 → 三档定性。

    一票否决判定条件：存在 severity == critical 且 rule_id 以 SECRET_ 开头的命中
    （白名单降级后的测试假密钥已降为 warn，不参与否决——D1 应对与 D3 立场的一致性）。
    """
    dims = [
        {"key": "secrets", "name": "密钥安全", "score": _score_secrets(findings), "max": MAX_SECRETS},
        {"key": "completeness", "name": "完整度", "score": _score_completeness(completeness_panel), "max": MAX_COMPLETENESS},
        {"key": "paths", "name": "硬编码路径", "score": _score_paths(findings), "max": MAX_PATHS},
        {"key": "winScripts", "name": "Windows脚本", "score": _score_win_scripts(findings), "max": MAX_WIN_SCRIPTS},
    ]
    raw_total = sum(d["score"] for d in dims)

    # 一票否决：critical 密钥 → 总分封顶 25
    veto = any(f.severity == "critical" and f.rule_id.startswith("SECRET_")
               for f in findings)
    total = min(raw_total, 25) if veto else raw_total

    # 三档定性（与文档 3.5 的三档定义严格一致）
    if veto or total < 50:
        verdict = "blocked"
    elif total >= 80:
        verdict = "ready"
    else:
        verdict = "fixable"

    return ScoreResult(total, verdict, dims, veto)
