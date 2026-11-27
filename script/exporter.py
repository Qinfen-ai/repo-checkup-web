"""报告 Markdown 导出模块（加2 / API-3：GET /api/report/{task_id}/markdown）

纯函数拼装：report dict（契约 camelCase 键）→ Markdown 字符串。
不做任何网络/文件 IO，方便单测与后续扩展（如 HTML 导出复用同结构）。
字段缺失一律优雅降级（"-"），绝不抛异常——导出永远能给出一份可读文档。
"""

from datetime import datetime

# 定性结论三档中文（与 main.py 的 verdict_text 同口径，导出独立持有一份）
from errcodes import VERDICT_TEXT

# 严重度中文（与前端 severityText 同口径）
_SEV_TEXT = {"critical": "高危", "warn": "中危", "info": "提示"}


def _sev_cn(severity: str) -> str:
    """严重度英文 → 中文（未知值原样返回）"""
    return _SEV_TEXT.get(severity, severity or "-")


def render_markdown(report: dict) -> str:
    """把 Report dict 拼成完整 Markdown 报告（加2 的唯一拼装入口）。

    段落顺序与前端报告卡一致：基本信息 → 评分结论 → 四维 → 完整度 → 风险清单 → AI 建议。
    """
    repo_url = report.get("repoUrl") or "-"
    sha = report.get("commitSha") or "-"
    branch = report.get("defaultBranch") or "-"
    file_count = report.get("fileCount")
    total = report.get("totalScore")
    verdict = report.get("verdict")
    findings = report.get("findings") or []
    dimensions = report.get("dimensions") or []
    completeness = report.get("completeness") or {}
    ai = report.get("aiAdvice") or None

    lines: list[str] = []
    lines.append("# Git 仓库接入体检报告")
    lines.append("")
    lines.append(f"- 仓库：`{repo_url}`")
    lines.append(f"- 基准 commit：`{sha}`（默认分支 `{branch}`）")
    lines.append(f"- 文件数：{file_count if file_count is not None else '-'}")
    lines.append("")

    # ===== 评分与结论 =====
    lines.append("## 接入就绪度评分")
    lines.append("")
    verdict_cn = VERDICT_TEXT.get(verdict, "-")
    total_text = f"{total}" if total is not None else "-"
    lines.append(f"**{total_text} / 100 —— {verdict_cn}**")
    lines.append("")
    summary = report.get("summaryText")
    if summary:
        lines.append(f"> {summary}")
        lines.append("")

    # ===== 四维得分 =====
    if dimensions:
        lines.append("### 四维得分")
        lines.append("")
        lines.append("| 维度 | 得分 | 满分 |")
        lines.append("| --- | --- | --- |")
        for d in dimensions:
            score = d.get("score")
            score_text = f"{score}" if score is not None else "未评"
            lines.append(f"| {d.get('name') or d.get('key') or '-'} | {score_text} | {d.get('max', '-')} |")
        lines.append("")

    # ===== 完整度面板 =====
    if completeness:
        readme_state = ("缺失" if not completeness.get("has_readme")
                        else ("完整" if completeness.get("readme_quality") else "有但简略"))
        scripts = completeness.get("start_scripts") or []
        lines.append("### 完整度面板")
        lines.append("")
        lines.append(f"- 生态：{completeness.get('ecosystem') or '未识别'}")
        lines.append(f"- README：{readme_state}")
        lines.append(f"- 依赖清单：{completeness.get('dependency_file') or '缺失'}")
        lines.append(f"- 启动脚本：{' / '.join(scripts) if scripts else '缺失'}")
        lines.append("")

    # ===== 风险清单 =====
    lines.append(f"## 风险清单（{len(findings)} 条，按严重度排序）")
    lines.append("")
    if findings:
        lines.append("| 级别 | 规则 | 位置 | 命中（脱敏） | 建议 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for f in findings:
            line_no = f.get("line")
            loc = f"{f.get('file') or '-'}" + (f":{line_no}" if line_no else "")
            lines.append(
                f"| {_sev_cn(f.get('severity', ''))} | `{f.get('ruleId') or '-'}` "
                f"| `{loc}` | `{f.get('masked') or '-'}` | {f.get('fix') or '-'} |"
            )
    else:
        lines.append("未检出风险项。")
    lines.append("")

    # ===== AI 建议（降级态也如实导出） =====
    if ai:
        lines.append("## AI 接入建议")
        lines.append("")
        if ai.get("available") is False:
            # reason 本身已含"AI 建议当前不可用（…）"完整句式，直接透传避免双层前缀
            lines.append(f"{ai.get('reason') or 'AI 建议当前不可用，原因未知'}")
        else:
            if ai.get("summary"):
                lines.append(f"{ai['summary']}")
                lines.append("")
            for i, advice in enumerate(ai.get("adviceList") or [], 1):
                lines.append(f"{i}. {advice}")
        lines.append("")

    lines.append("---")
    lines.append(f"*由 Git 仓库接入体检工具生成 · {datetime.now().strftime('%Y-%m-%d %H:%M')}*")
    return "\n".join(lines)
