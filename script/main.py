"""Git 仓库接入体检工具 · 后端入口（FastAPI，对应技术方案 3.1 架构图 / 骨架三）

排期进度对照（1.2 排期表）：
  [done] D1 0-2h  工程骨架 + API-6 健康检查（前后端联调验收载体）
  [done] D1 2-5h  R1 仓库拉取：API-1 建任务 + API-2 任务态框架 + E01-E05 错误码
  [done] D1 5-9h  R2-R5 四个检测器（scanners.py + rules.json 规则驱动）
  [done] D1 9-11h R6 评分引擎（score.py 权重 + 一票否决 + 三档定性）→ Report 完整
"""
import shutil
import threading
import time
import traceback
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

import config
import errcodes
import exporter
import fetcher
import persistence
import scanners
import score
import advisor
from errcodes import CODE_E99, CODE_E00
from fetcher import FetchError

# ===== 应用实例与跨域（前端 vite 5173；技术方案 3.8"CORS 三行中间件"）=====
app = FastAPI(title="Git 仓库接入体检")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ===== 内存任务表：taskId → 任务包（骨架三；单进程内存态，重启即清空，够用见 2.3 反过度设计）=====
tasks: dict = {}
lock = threading.Lock()  # 后台线程写 / 路由线程读，必须互斥


class ScanRequest(BaseModel):
    """API-1 请求体：Pydantic 自动校验（缺 url 字段 / 类型错误 → 自动 422，无需手写）"""

    url: str


# ---------------------------------------------------------------- 工具函数

def _now_str() -> str:
    """任务包里的可读时间戳（健康检查 / 展示用）"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _finding_dict(f) -> dict:
    """Finding → 契约 camelCase 键（rule_id → ruleId；其余字段同名直传）。

    2026-11-27 实测发现：此前 `[vars(f)]` 直吐 snake_case 键，前端模板按契约用
    f.ruleId 渲染 → 风险清单"规则"列一直是空列（其余列同名幸免）。序列化统一走这里。"""
    d = vars(f)
    d["ruleId"] = d.pop("rule_id")
    return d


def _new_task(task_id: str) -> dict:
    """新建任务包：字段与接口契约 3.7 API-2 的统一结构一一对应"""
    return {
        "taskId": task_id,
        "status": "queued",      # queued | running | done | failed 四态
        "stage": "",             # running 时：fetching | scanning | scoring | advising
        "progress": 0,           # 0-100
        "message": "排队中",
        "report": None,          # 仅 done 时填充（R1 阶段为空壳，字段名与契约一致）
        "error": None,           # 仅 failed 时填充 {"code": "Exx", "message": "..."}
        "createdAt": time.time(),
        "finishedAtTs": None,
    }


def _update(task_id: str, **fields):
    """线程安全地更新任务包字段（run_scan 在后台线程跑，路由在请求线程读）"""
    with lock:
        tasks[task_id].update(fields)


# ---------------------------------------------------------------- 后台任务主体

def run_scan(task_id: str, url: str):
    """扫描状态机（骨架三的执行体）：
    queued → running(fetching → scanning → scoring [→ advising]) → done | failed

    当前 fetching（R1）完整实现；scanning / scoring 为占位推进，按排期 D1 5-11h 接入。
    """
    try:
        # ===== 阶段一 fetching：R1 三道闸门（预检 → 浅克隆 → 读 SHA）=====
        _update(task_id, status="running", stage="fetching", progress=10,
                message="正在预检仓库信息…")

        owner, repo = fetcher.parse_github_url(url)  # 双保险：POST 已校验过格式
        meta = fetcher.preload_check(owner, repo)    # E01 / E02 / E03 / E05 在此抛出

        _update(task_id, progress=30,
                message=f"预检通过，仓库体积 {meta.get('size', '?')} KB，开始拉取代码…")

        # 克隆落盘位置：项目内 .repos/{taskId}（.gitignore 已排除——R14：克隆内容视为不可信数据，绝不入库）
        repo_dir = str(Path(config.REPO_CACHE_DIR) / task_id)

        def _clone_progress(elapsed: float):
            """克隆进度回调（2026-11-27 用户需求改版）：
            message 只写"正在拉取仓库代码…"——计时文字已从 message 移除（与前端 ⏱ 旁挂重复）；
            已用时由前端本地秒级计时器独立负责（store.elapsedSec，每秒跳动），
            本回调只负责把进度条按 elapsed/上限 从 30% 推进到 64%。"""
            _update(
                task_id,
                progress=min(64, 30 + int(34 * elapsed / config.CLONE_TIMEOUT_SEC)),
                message="正在拉取仓库代码…",
            )

        fetcher.fetch_by_clone(url, repo_dir, on_progress=_clone_progress)  # E01/E03/E04 在此抛出

        # R13 埋点：报告必须记录所基于的 commit（需求说明书 R13 / 难点 D5）
        sha = fetcher.get_commit_sha(repo_dir)
        file_count = fetcher.count_files(repo_dir)

        # ===== 阶段二 scanning：检测器四件套真实接入（排期 D1 5-9h / 需求 R2-R5）=====
        _update(task_id, stage="scanning", progress=70,
                message="正在执行完整度 / Windows 脚本 / 路径 / 密钥四类检测…")

        repo_path = Path(repo_dir)
        completeness_panel = scanners.check_completeness(repo_path)   # R2：完整度面板
        findings = scanners.scan_all(repo_path)                        # R3/R4/R5：Finding 列表

        # ===== 阶段三 scoring：评分引擎真实接入（排期 D1 9-11h / 需求 R6）=====
        _update(task_id, stage="scoring", progress=90,
                message="正在计算接入就绪度评分（密钥一票否决制）…")
        score_result = score.compute_score(findings, completeness_panel)

        # ===== 任务完成：完整 Report（契约 3.7 同名字段全部填充）=====
        # findings 按严重度排序输出（需求说明书 R7：风险清单按严重程度排序）
        order = {"critical": 0, "warn": 1, "info": 2}
        findings.sort(key=lambda f: (order.get(f.severity, 3), f.rule_id))

        # 一句话结论（需求说明书 R7 的"定性结论"）：分档 + 风险计数
        crit = sum(1 for f in findings if f.severity == "critical")
        warn = sum(1 for f in findings if f.severity == "warn")
        verdict_text = {"ready": "可直接接入", "fixable": "修复后可接入", "blocked": "不建议直接接入"}[
            score_result.verdict]
        if score_result.veto_triggered:
            summary = (f"触发密钥一票否决：检出 {crit} 项高危密钥风险，"
                       f"总分封顶 {score_result.total_score}，{verdict_text}")
        elif crit:
            summary = f"检出 {crit} 项高危 / {warn} 项中危风险，总分 {score_result.total_score}，{verdict_text}"
        else:
            summary = f"无高危风险（中危 {warn} 项），总分 {score_result.total_score}，{verdict_text}"

        report = {
            "repoUrl": url,
            "commitSha": sha,
            "defaultBranch": meta.get("default_branch"),
            "fileCount": file_count,
            "totalScore": score_result.total_score,        # R6
            "verdict": score_result.verdict,               # ready | fixable | blocked
            "dimensions": score_result.dimensions,          # 四维分项
            "findings": [_finding_dict(f) for f in findings],    # R2-R5 全部命中（已排序，契约 camelCase）
            "completeness": completeness_panel,              # R2 面板（生态/文档/启动脚本）
            "summaryText": summary,
            "aiAdvice": None,      # R11 占位：advising 阶段成功后回填（失败保持 None=前端整卡隐藏）
        }

        # ===== 阶段四 advising（R11 加分项，排期 D2 18-20h）=====
        # 只喂摘要不喂全码（D4）；失败双层降级：额度不足/限流/解析失败 → aiAdvice 置降级占位，
        # 主报告完全不受影响（R11 验收标准：AI 卡片正常渲染，拔 key 也不崩）。
        _update(task_id, stage="advising", progress=95,
                message="正在生成 AI 接入建议（仅结果摘要）…")
        try:
            report["aiAdvice"] = advisor.advise(report)
            _update(task_id, report=report)  # 中途回填（防后续异常丢结果）
        except advisor.AiUnavailable as e:
            # 降级占位（用户要求写明额度原因）：available=False → 前端显示灰卡片而非隐藏
            report["aiAdvice"] = {
                "available": False,
                "reason": f"AI 建议当前不可用（{e}）。请直接参考下方风险清单与修复建议。",
            }
            print(f"[advising] AI 降级：{e}")  # 服务日志留痕（原因不打进报告正文）
        _update(task_id, status="done", stage="done", progress=100,
                message="体检完成", report=report, finishedAtTs=time.time())
        # 加3/R7 复看：任务 done 后同步落盘一份（写失败不影响主流程，见 persistence.save_report）
        with lock:
            snapshot = dict(tasks[task_id])
        persistence.save_report(task_id, snapshot)
        shutil.rmtree(repo_dir, ignore_errors=True)

    except FetchError as e:
        # 三道闸门失败：错误码按契约写入任务包（E00-E05 错误码表）
        _update(task_id, status="failed",
                error={"code": e.code, "message": e.message},
                finishedAtTs=time.time())
        shutil.rmtree(repo_dir, ignore_errors=True)
    except Exception:
        # 未预期异常：堆栈打到服务日志（后台线程里看不见异常就是灾难），错误码用扩展位 E99
        traceback.print_exc()
        _update(task_id, status="failed",
                error={"code": CODE_E99, "message": "服务内部错误，请稍后重试"},
                finishedAtTs=time.time())
        shutil.rmtree(repo_dir, ignore_errors=True)


# ---------------------------------------------------------------- 路由层（接口契约 3.7）

@app.post("/api/scan", status_code=202)
def create_scan(req: ScanRequest):
    """API-1：创建体检任务。

    只做格式层校验（不发任何网络请求），秒回 taskId——
    重校验（存在性/大小/克隆）全部转后台任务（难点 D6：POST 绝不阻塞）。
    """
    try:
        fetcher.parse_github_url(req.url)  # 复用它的格式校验逻辑
    except FetchError as e:
        # 契约：400 {"code":"E00","message":"..."}（HTTPException 默认包成 detail，这里手动对齐契约结构）
        return JSONResponse(status_code=400, content={"code": e.code, "message": e.message})

    task_id = uuid.uuid4().hex[:8]
    with lock:
        tasks[task_id] = _new_task(task_id)
    # 后台线程跑状态机；daemon=True：主进程退出时一起结束，不留孤儿线程
    threading.Thread(target=run_scan, args=(task_id, req.url), daemon=True).start()
    return {"taskId": task_id, "status": "queued"}


# ---------------------------------------------------------------- 开发期专用：本地目录直扫通道
# 背景说明（2026-11-27 实测）：当日 github.com 克隆通道超时不可用（api.github.com 正常），
# 为不阻塞 R2-R6 的 API 链路验证新增此接口——它跳过 R1（不预检不克隆），
# 直接对本地已存在的仓库目录跑 scanning + scoring，任务包结构与 API-1 完全一致。
# 评审/正式场景走 API-1（GitHub URL）；本接口是联调后门，README 标注 DEV ONLY。

class LocalScanRequest(BaseModel):
    """dev-scan 请求体：本地仓库目录的绝对或相对路径"""
    dir: str


@app.post("/api/scan-local", status_code=202)
def create_local_scan(req: LocalScanRequest):
    """DEV ONLY：本地目录直扫（绕过 R1 网络通道，直接验证 R2-R6 的 API 输出）。"""
    if not req.dir.strip():
        return JSONResponse(status_code=400,
                            content={"code": CODE_E00, "message": "目录不能为空"})
    repo_path = Path(req.dir.strip()).resolve()

    if not repo_path.is_dir():
        return JSONResponse(status_code=400,
                             content={"code": CODE_E00, "message": "目录不存在"})

    task_id = uuid.uuid4().hex[:8]
    with lock:
        tasks[task_id] = _new_task(task_id)

    def _run_local(task_id: str, repo_path: Path):
        """本地版 run_scan：共用 scanning/scoring 逻辑，skip 掉 R1。"""
        try:
            _update(task_id, status="running", stage="scanning", progress=50,
                    message=f"正在扫描本地目录 {repo_path.name} …")
            completeness_panel = scanners.check_completeness(repo_path)
            findings = scanners.scan_all(repo_path)

            _update(task_id, stage="scoring", progress=85,
                    message="正在计算接入就绪度评分…")
            score_result = score.compute_score(findings, completeness_panel)

            order = {"critical": 0, "warn": 1, "info": 2}
            findings.sort(key=lambda f: (order.get(f.severity, 3), f.rule_id))
            crit = sum(1 for f in findings if f.severity == "critical")
            warn = sum(1 for f in findings if f.severity == "warn")
            verdict_text = {"ready": "可直接接入", "fixable": "修复后可接入",
                            "blocked": "不建议直接接入"}[score_result.verdict]
            if score_result.veto_triggered:
                summary = (f"触发密钥一票否决：检出 {crit} 项高危密钥风险，"
                           f"总分封顶 {score_result.total_score}，{verdict_text}")
            elif crit:
                summary = f"检出 {crit} 项高危 / {warn} 项中危风险，总分 {score_result.total_score}，{verdict_text}"
            else:
                summary = f"无高危风险（中危 {warn} 项），总分 {score_result.total_score}，{verdict_text}"

            report = {
                "repoUrl": f"local:{repo_path}",
                "commitSha": "local",
                "defaultBranch": None,
                "fileCount": fetcher.count_files(str(repo_path)),
                "totalScore": score_result.total_score,
                "verdict": score_result.verdict,
                "dimensions": score_result.dimensions,
                "findings": [_finding_dict(f) for f in findings],
                "completeness": completeness_panel,
                "summaryText": summary,
                "aiAdvice": None,  # R11 占位：advising 成功后回填（见下方，与 GitHub 主链路同一逻辑）
            }
            # ===== advising 阶段（R11）：本地直扫同样生成 AI 建议（与主链路一致） =====
            _update(task_id, stage="advising", progress=95,
                    message="正在生成 AI 接入建议（仅结果摘要）…")
            try:
                report["aiAdvice"] = advisor.advise(report)
            except advisor.AiUnavailable as e:
                report["aiAdvice"] = {
                    "available": False,
                    "reason": f"AI 建议当前不可用（{e}）。请直接参考风险清单与修复建议。",
                }
                print(f"[advising:local] AI 降级：{e}")
            _update(task_id, status="done", stage="done", progress=100,
                    message="体检完成", report=report, finishedAtTs=time.time())
            # 加3/R7 复看：本地直扫报告同样落盘
            with lock:
                persistence.save_report(task_id, tasks[task_id])
        except Exception:
            traceback.print_exc()
            _update(task_id, status="failed",
                    error={"code": CODE_E99, "message": "服务内部错误，请稍后重试"},
                    finishedAtTs=time.time())

    threading.Thread(target=_run_local, args=(task_id, repo_path), daemon=True).start()
    return {"taskId": task_id, "status": "queued"}


@app.get("/api/scan/{task_id}")
def get_scan(task_id: str):
    """API-2：轮询任务状态；done 携带完整报告，failed 携带错误码。

    查询顺序（加3/R7 复看）：内存任务表 → 落盘报告（后端重启也不丢）→ 404。
    内存任务 TTL 30 分钟（轮询期短时窗口）；落盘保留 24h（会话复看窗口）。
    """
    with lock:
        task = tasks.get(task_id)
        if task is not None:
            if (task["finishedAtTs"] is not None
                    and time.time() - task["finishedAtTs"] > config.TASK_TTL_SEC):
                del tasks[task_id]  # 惰性清理：过期内存任务移除
                task = None
        snapshot = dict(task) if task else None
    if snapshot is not None:
        return snapshot
    # 内存未命中 → 落盘回落（历史复看）；落盘也没有才 404
    persisted = persistence.load_report(task_id)
    if persisted is not None:
        return persisted
    return JSONResponse(status_code=404, content={"message": "任务不存在或已过期"})


@app.get("/api/history")
def get_history():
    """API-7（加3 新增）：历史报告索引——前端历史面板数据源。

    返回全部未过期（24h 内）落盘报告摘要列表，新完成的排前面。
    前端 localStorage 只存本地偏好，报告真源在后端（换浏览器/清缓存不丢——用户决策的后端落盘方案）。
    """
    return {"items": persistence.list_reports()}


@app.get("/api/scan/{task_id}/export")
def export_report_markdown(task_id: str):
    """API-3（加2）：把已完成的报告导出为 Markdown 文件下载。

    路径与接口契约 3.7 完全一致（GET /api/scan/{taskId}/export）；
    取数顺序与 API-2 相同：内存任务表 → 落盘报告 → 404；
    拼装在 exporter.render_markdown（纯函数），文件名带 taskId 便于归档。"""
    with lock:
        task = tasks.get(task_id)
    if task is None:
        task = persistence.load_report(task_id)
        if task is None:
            return JSONResponse(status_code=404,
                                content={"message": "报告不存在或已过期（仅保留 24 小时）"})
    report = task.get("report")
    if not report:
        return JSONResponse(status_code=404,
                            content={"message": "任务未完成，暂无报告可导出"})
    md = exporter.render_markdown(report)
    return Response(
        content=md,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="repo-checkup-{task_id}.md"'},
    )


@app.post("/api/scan/{task_id}/check-update")
def update_check(task_id: str):
    """API-4（加4 / R13 更新跟踪实物）：检查体检基准之后上游是否有新提交。

    方法与路径与接口契约 3.7 一致（POST /api/scan/{taskId}/check-update）；
    对 GitHub 报告用 compare API（基准 sha...默认分支）比对上游领先数；
    返回体比原契约略丰富：available=false 时带 reason 人话原因，正常态带 aheadBy/latestSha。
    local 直扫报告无上游信息，直接返回 available=False 说明（前端按钮也随之隐藏）。"""
    with lock:
        task = tasks.get(task_id)
    if task is None:
        task = persistence.load_report(task_id)
        if task is None:
            return JSONResponse(status_code=404,
                                content={"message": "报告不存在或已过期（仅保留 24 小时）"})
    report = task.get("report") or {}
    url = report.get("repoUrl") or ""
    if url.startswith("local:"):
        return {"available": False, "reason": "本地直扫报告没有上游仓库信息"}
    try:
        owner, repo = fetcher.parse_github_url(url)
    except FetchError:
        return {"available": False, "reason": "报告仓库地址无法解析为 GitHub 仓库"}
    sha = report.get("commitSha") or ""
    if not sha:
        return {"available": False, "reason": "报告缺少基准 commit，无法比对"}
    branch = report.get("defaultBranch") or "HEAD"
    return fetcher.compare_upstream(owner, repo, sha, branch)


@app.get("/api/error-codes")
def get_error_codes():
    """错误码对照表（2026-11-27 用户决策新增）：后端 errcodes 注册表是唯一事实源，
    前端拉取本接口渲染失败态的"错误码对照表"，不再自建静态表（消灭双轨漂移）。"""
    return {"items": errcodes.all_codes()}


@app.get("/api/health")
def health():
    """API-6：健康检查——排期 D1 0-2h 的联调验收载体"""
    return {"status": "UP", "time": _now_str()}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
