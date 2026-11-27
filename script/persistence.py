"""报告持久化模块（加3 / 需求 R7"一次会话可复看"的彻底解决——2026-11-27 用户决策：后端落盘+索引）

设计（反过度设计原则下的最简实现）：
  落盘：任务 done 时把完整任务包 JSON 写 .reports/{taskId}.json（原子写：先 tmp 后 rename）
  查询：API-2 内存查不到 → 自动回落到落盘文件（后端重启也不丢）
  保留：文件即持久，清理策略写在文件头部注释——不做定时器（简单够用，磁盘占用极小）
  .gitignore 已排除 .reports/（R14：报告含脱敏命中串，仍视为敏感产物不入库）
"""

import json
import os
import tempfile
import time
from pathlib import Path

REPORTS_DIR = Path(__file__).parent / ".reports"
REPORT_TTL_SEC = 24 * 3600  # 落盘报告保留 24h（与内存 30 分钟互补：会话内复看 + 跨会话当天复看）


def save_report(task_id: str, task: dict) -> None:
    """任务 done 时调用：把任务包原子落盘（写失败只打日志——持久化失败不影响主流程返回）。

    原子写：先写同目录临时文件再 rename——避免写到一半被读出半截 JSON。
    """
    try:
        REPORTS_DIR.mkdir(exist_ok=True)
        payload = dict(task)
        payload["persistedAt"] = time.time()  # 落盘时间戳（复看时展示"体检时间"）
        tmp_fd, tmp_path = tempfile.mkstemp(dir=REPORTS_DIR, suffix=".tmp")
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp_path, REPORTS_DIR / f"{task_id}.json")  # 原子改名
    except OSError as e:
        print(f"[persist] 报告落盘失败（不影响主流程）: {e}")


def load_report(task_id: str) -> dict | None:
    """API-2 内存未命中时调用：从落盘文件读回任务包；过期/不存在/损坏返回 None。

    过期清理在此处顺带完成（读取时发现超 TTL 就删文件——惰性清理，与内存任务同一思路）。
    读出时顺带做旧数据归一化（findings 的 rule_id → ruleId，2026-11-27 契约修复）：
    修复前落盘的旧报告复看时才不至渲染出空"规则"列。
    """
    path = REPORTS_DIR / f"{task_id}.json"
    if not path.is_file():
        return None
    try:
        task = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None  # 损坏文件按"不存在"处理
    persisted_at = task.get("persistedAt", 0)
    if time.time() - persisted_at > REPORT_TTL_SEC:
        try:
            path.unlink(missing_ok=True)  # 惰性清理过期文件
        except OSError:
            pass
        return None
    _normalize_findings(task.get("report") or {})
    return task


def _normalize_findings(report: dict) -> None:
    """旧落盘数据兼容（2026-11-27 契约修复）：findings 键 rule_id → ruleId。

    背景：修复前后端 `[vars(f)]` 直吐 snake_case 键，前端模板按契约读 f.ruleId
    → 风险清单"规则"列渲染为空。旧报告读出时归一化，新报告已在写入侧修复。
    """
    for f in report.get("findings") or []:
        if isinstance(f, dict) and "rule_id" in f and "ruleId" not in f:
            f["ruleId"] = f.pop("rule_id")


def list_reports() -> list[dict]:
    """历史索引（前端历史面板的数据源）：返回全部未过期落盘报告的摘要。

    摘要字段刻意精简（前端表格用）：taskId / repoUrl / totalScore / verdict / 完成时间。
    这里同样顺带清一遍过期文件（列表请求频率低，清理成本可忽略）。
    """
    items: list[dict] = []
    if not REPORTS_DIR.is_dir():
        return items
    now = time.time()
    for path in REPORTS_DIR.glob("*.json"):
        try:
            task = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        persisted_at = task.get("persistedAt", 0)
        if now - persisted_at > REPORT_TTL_SEC:
            path.unlink(missing_ok=True)  # 惰性清理
            continue
        report = task.get("report") or {}
        items.append({
            "taskId": task.get("taskId"),
            "repoUrl": report.get("repoUrl"),
            "totalScore": report.get("totalScore"),
            "verdict": report.get("verdict"),
            "findingsCount": len(report.get("findings", [])),
            "finishedAt": persisted_at,
        })
    # 新完成的排前面
    items.sort(key=lambda x: x.get("finishedAt", 0), reverse=True)
    return items
