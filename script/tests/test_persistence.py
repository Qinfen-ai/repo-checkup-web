"""报告持久化单测（加3 / R7 复看——2026-11-27 用户决策：后端落盘+索引）

覆盖：原子写+读回 / 损坏文件按不存在处理 / 过期惰性清理 / 索引排序与字段 / .gitignore 排除。
用 monkeypatch 把落盘目录指到 tmp_path，绝不碰真实 .reports/。
"""

import json
import time

import persistence


def _use_tmp_reports(tmp_path, monkeypatch):
    """把 persistence.REPORTS_DIR 指到测试临时目录（隔离真实数据）。"""
    monkeypatch.setattr(persistence, "REPORTS_DIR", tmp_path)


def _mk_task(task_id: str, total: int = 70, verdict: str = "fixable") -> dict:
    """构造一个 done 态任务包（含 report）——落盘的最小可信形态。"""
    return {
        "taskId": task_id,
        "status": "done",
        "stage": "done",
        "progress": 100,
        "message": "体检完成",
        "report": {
            "repoUrl": "https://github.com/x/y",
            "totalScore": total,
            "verdict": verdict,
            "dimensions": [],
            "findings": [{"ruleId": "SECRET_OPENAI", "severity": "critical"}],
            "summaryText": "测试",
        },
        "error": None,
    }


def test_save_and_load_roundtrip(tmp_path, monkeypatch):
    """落盘 → 读回：字段一致，且带 persistedAt 时间戳。"""
    _use_tmp_reports(tmp_path, monkeypatch)
    persistence.save_report("abc12345", _mk_task("abc12345"))
    loaded = persistence.load_report("abc12345")
    assert loaded is not None
    assert loaded["taskId"] == "abc12345"
    assert loaded["report"]["totalScore"] == 70
    assert "persistedAt" in loaded  # 落盘时间戳（复看展示用）


def test_load_missing_returns_none(tmp_path, monkeypatch):
    """不存在的 taskId → None（API-2 据此回 404）。"""
    _use_tmp_reports(tmp_path, monkeypatch)
    assert persistence.load_report("not-exist") is None


def test_corrupted_file_treated_as_missing(tmp_path, monkeypatch):
    """损坏 JSON → None（不抛异常，按不存在处理）。"""
    _use_tmp_reports(tmp_path, monkeypatch)
    (tmp_path / "bad.json").write_text("{ broken json", encoding="utf-8")
    assert persistence.load_report("bad") is None


def test_expired_report_lazy_cleanup(tmp_path, monkeypatch):
    """超 TTL 的落盘报告：load 返回 None 且文件被惰性删除。"""
    _use_tmp_reports(tmp_path, monkeypatch)
    persistence.save_report("old1", _mk_task("old1"))
    # 伪造落盘时间戳为 25 小时前（直接改文件里的 persistedAt）
    path = tmp_path / "old1.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["persistedAt"] = time.time() - 25 * 3600
    path.write_text(json.dumps(data), encoding="utf-8")
    assert persistence.load_report("old1") is None
    assert not path.exists()  # 惰性清理：文件已删


def test_list_reports_sorted_desc(tmp_path, monkeypatch):
    """索引：新完成的排前面，摘要字段齐全。"""
    _use_tmp_reports(tmp_path, monkeypatch)
    persistence.save_report("t1", _mk_task("t1", 70))
    time.sleep(0.05)
    persistence.save_report("t2", _mk_task("t2", 25, "blocked"))
    items = persistence.list_reports()
    assert [i["taskId"] for i in items] == ["t2", "t1"]  # 新的在前
    t2 = items[0]
    assert t2["totalScore"] == 25 and t2["verdict"] == "blocked"
    assert t2["findingsCount"] == 1 and t2["repoUrl"] == "https://github.com/x/y"


def test_gitignore_excludes_reports():
    """R14 红线：.reports/ 必须在 .gitignore（报告含脱敏命中串，不入库）。"""
    gitignore = (persistence.REPORTS_DIR.parent / ".gitignore").read_text(encoding="utf-8")
    assert ".reports/" in gitignore
