"""R1 仓库拉取模块（对应技术方案 3.3 浅克隆三道闸门 + 骨架二 + 接口契约 3.7 错误码表）

三道闸门（R1 验收标准：30 秒内拉到代码；非法/私有/404/过大均有明确友好报错）：
  闸门一 预检：GitHub API 查 size / 存在性 / 默认分支 → 错误码 E01 / E02 / E03 / E05
  闸门二 浅克隆：subprocess 起 git clone --depth 1 → 错误码 E01 / E03 / E04
  闸门三 文件数熔断：预留（MAX_FILE_COUNT），扫描器阶段按排期接入
"""

import os
import re
import signal
import subprocess
import tempfile
import time
from pathlib import Path

import requests

import config
from errcodes import (
    CODE_E00, CODE_E01, CODE_E02, CODE_E03, CODE_E03_CONN,
    CODE_E03_DNS, CODE_E03_TRANSFER, CODE_E04, CODE_E05,
)


class FetchError(Exception):
    """拉取失败统一异常：携带接口契约（3.7）定义的错误码（常量来自 errcodes 注册表），main.py 捕获后写入任务 error 字段"""

    def __init__(self, code: str, message: str):
        self.code = code      # errcodes 常量（E00–E05 及其子码）
        self.message = message
        super().__init__(message)


# GitHub 仓库 URL 解析正则：容忍 .git 后缀、结尾斜杠、www 前缀、http/https
_URL_PATTERN = re.compile(
    r"^https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)


def parse_github_url(url: str) -> tuple[str, str]:
    """解析 GitHub 仓库 URL → (owner, repo)。

    格式非法抛 FetchError(E00)——对应接口契约 API-1 的 400 场景。
    """
    m = _URL_PATTERN.match(url.strip())
    if not m:
        raise FetchError(CODE_E00, "URL 格式不正确")
    return m.group(1), m.group(2)


def preload_check(owner: str, repo: str) -> dict:
    """闸门一：克隆前的 API 预检。

    返回仓库元信息 dict（size_kb / default_branch / pushed_at 等）。
    失败按契约错误码表抛 FetchError：
      404 → E01 仓库不存在或私有 / 403,429 → E05 限流 / 其他 → E03 网络
      size 超上限 → E02 仓库过大（难点 D2：超大仓库直接拒绝，不进克隆）
    """
    try:
        resp = requests.get(
            f"{config.GITHUB_API_BASE}/repos/{owner}/{repo}",
            timeout=config.GITHUB_API_TIMEOUT,
            headers={"Accept": "application/vnd.github+json"},
        )
    except requests.RequestException:
        # 网络层失败（连不上 / 超时 / DNS）——统一归一化为错误码，绝不裸抛原始异常
        raise FetchError(CODE_E03, "GitHub 连接失败，请稍后重试")

    if resp.status_code == 404:
        raise FetchError(CODE_E01, "仓库不存在或为私有，请检查链接（工具仅支持公开仓库）")
    if resp.status_code in (403, 429):
        # 匿名 API 限流 60 次/小时（需求 R13 / 难点 D5）——ETag+退避的兜底设计写 README，这里按错误返回
        raise FetchError(CODE_E05, "请求过于频繁（GitHub 限流），请 1 分钟后再试")
    if resp.status_code != 200:
        raise FetchError(CODE_E03, "GitHub 连接失败，请稍后重试")

    meta = resp.json()
    if int(meta.get("size", 0)) > config.MAX_REPO_SIZE_KB:
        raise FetchError(CODE_E02, "仓库体积过大，暂不支持在线体检")
    return meta


# 注：已用时格式化（fmt_elapsed）已删（2026-11-27 去重复计时需求）——
# 计时展示单轨归前端（errorCodes.ts 的 fmtElapsed + 本地秒级计时器），后端不再产生计时文字。


def compare_upstream(owner: str, repo: str, base_sha: str, branch: str) -> dict:
    """API-4（加4 / R13 更新跟踪）底座：查上游分支领先基准 commit 多少个提交。

    用 GitHub compare API（base_sha...branch）：ahead_by = 上游领先的提交数。
    返回契约 dict（前端直接渲染，绝不让异常裸抛到路由层）：
      正常：{"available": True, "hasUpdate": ahead>0, "aheadBy": N, "latestSha": …, "baseSha": …}
      不可用：{"available": False, "reason": "…"}（网络/限流/基准被重写等）
    """
    try:
        resp = requests.get(
            f"{config.GITHUB_API_BASE}/repos/{owner}/{repo}/compare/{base_sha}...{branch}",
            timeout=config.GITHUB_API_TIMEOUT,
            headers={"Accept": "application/vnd.github+json"},
        )
    except requests.RequestException as e:
        return {"available": False, "reason": f"GitHub 连接失败（{e.__class__.__name__}），请稍后重试"}

    if resp.status_code == 404:
        # base commit 在上游已不存在（force push 重写历史）——比对基准失效，引导重新体检
        return {"available": False, "reason": "比对基准 commit 在上游已不存在（历史可能被重写），建议重新体检"}
    if resp.status_code in (403, 429):
        return {"available": False, "reason": "GitHub 限流，请 1 分钟后再试"}
    if resp.status_code != 200:
        return {"available": False, "reason": f"GitHub 查询失败（HTTP {resp.status_code}）"}

    data = resp.json()
    ahead = int(data.get("ahead_by", 0))
    commits = data.get("commits") or []
    latest = commits[-1]["sha"] if commits else base_sha  # 无领先提交时上游即基准
    return {
        "available": True,
        "hasUpdate": ahead > 0,
        "aheadBy": ahead,
        "latestSha": latest,
        "baseSha": base_sha,
    }


def fetch_by_clone(url: str, dest: str, on_progress=None) -> None:
    """闸门二：浅克隆（轮询版）。只取默认分支最新一个 commit（需求 R1）。

    与早期版本的差异（2026-11-27 用户需求驱动）：
    ① CLONE_TIMEOUT_SEC 历经 60→300→600（用户网络拉 16MB 仓不够，调参入口统一在 config.py）；
    ② on_progress(elapsed) 回调每秒上报——main.py 只用它推进度条（30%→64%）；
      计时展示已归前端本地秒级计时器，message 不再拼"已用时"文字（去重复需求）；
    ③ stderr 重定向到临时文件而非管道——git 进度输出可能塞满管道缓冲造成死锁，
       落文件后轮询 proc.poll() 天然安全，超时直接杀树读文件分类。
    选 subprocess 而非封装库（技术方案 3.3）：零额外依赖 + stderr 原样可读。
    扩展留白：保持独立函数，后续可替换为同签名的 fetch_by_api()。
    """
    if Path(dest).exists():
        # 防御：目标目录已存在时 git clone 会拒绝执行，直接按可重试错误处理
        raise FetchError(CODE_E03, "任务目录冲突，请重试")

    # stderr 落临时文件（命名规范进系统 temp，任务结束后删除）
    err_fd, err_path = tempfile.mkstemp(prefix="gitclone_err_", suffix=".txt")
    try:
        os.close(err_fd)  # 只借用文件名，由 Popen 以写模式接管
        proc = subprocess.Popen(
            ["git", "clone", "--depth", "1", "--single-branch", url, dest],
            stdout=subprocess.DEVNULL,
            stderr=open(err_path, "w", encoding="utf-8", errors="ignore"),
        )
        start = time.time()
        while proc.poll() is None:
            elapsed = time.time() - start
            # 回调上报已用时秒数（main.py 借此推进进度条；计时文字展示归前端本地秒表）
            if on_progress:
                try:
                    on_progress(elapsed)
                except Exception:
                    pass  # 回调异常绝不影响克隆本体
            if elapsed > config.CLONE_TIMEOUT_SEC:
                # 超时熔断：杀整棵树（git 可能带 git-remote-https 子进程）后读文件分类
                _kill_tree(proc.pid)
                proc.wait(timeout=5)
                raise FetchError(
                    CODE_E04,
                    f"仓库拉取超时（超过 {config.CLONE_TIMEOUT_SEC} 秒上限），"
                    f"网络到 github.com 过慢或传输停滞；可稍后重试，反复超时请检查代理/网络",
                )
            time.sleep(1)  # 轮询节拍 1 秒

        # 正常退出：读 stderr 文件做六类细分（classify_clone_failure）
        if proc.returncode != 0:
            stderr = Path(err_path).read_text(encoding="utf-8", errors="ignore")
            raise classify_clone_failure(stderr)
    finally:
        try:
            os.remove(err_path)  # 临时文件清理
        except OSError:
            pass


def classify_clone_failure(stderr: str) -> "FetchError":
    """把 git clone 的 stderr 细分为六类（需求：失败必须说清"为什么"——
    超时？连不上？私有？DNS？传输中断？），错误码 + 人话原因 + stderr 尾部证据。

    2026-11-27 用户需求②：网络层三个子类拆为唯一编号（E03-DNS / E03-CONN / E03-TRANSFER）
    ——同类问题保留 E03 前缀标明类别，后缀唯一便于分辨具体错误；前端错误码表同步展示。
    判定顺序即优先级：先"仓库本身"（E01），再强传输信号，再连接层，再 DNS。
    匹配规则与真实 git 输出逐条核对（2026-11-27 实测样本），新增样本只需加关键词。
    """
    tail = stderr.strip().splitlines()[-1][:100] if stderr.strip() else "(无 stderr 输出)"

    # ① E01 仓库不存在/私有/无权限（git 认证类失败——快失败，通常 1-3 秒内返回）
    e01_keywords = ("Repository not found", "not found", "does not exist",
                    "Authentication failed", "Access denied", "requested URL returned error: 403",
                    "requested URL returned error: 404")
    if any(k in stderr for k in e01_keywords):
        return FetchError(
            CODE_E01,
            "仓库不存在或为私有（GitHub 返回 404/403/认证失败）——工具仅支持公开仓库；"
            f"证据：{tail}",
        )

    # ② E03-DNS 域名解析失败（连 IP 都拿不到）——唯一子码
    if "Could not resolve host" in stderr:
        return FetchError(CODE_E03_DNS, f"DNS 解析失败（github.com 域名无法解析），请检查本机网络/DNS：{tail}")

    # ③ E03-TRANSFER-强传输中断信号（优先于连接层判定：RPC/EOF 类信号一旦出现必是中途断流；
    #    "Connection was reset" 在两种场景都会出现，靠强信号先分流）
    transfer_strong = ("remote end hung up", "RPC failed", "early EOF",
                       "fetch-pack", "curl 56", "curl 92", "GnuTLS",
                       "HTTP 502", "HTTP 503", "HTTP 504")
    if any(k in stderr for k in transfer_strong):
        return FetchError(
            CODE_E03_TRANSFER,
            f"传输中断（克隆中途断流，网络不稳或被限速）：{tail}",
        )

    # ④ E03-CONN 连接层失败（TCP/TLS 建立失败，秒级返回）
    # 注意 "Connection was reset"（带 was）与 "Connection reset" 两种形态都收
    conn_keywords = ("Connection refused", "Connection reset", "Connection was reset",
                     "Connection timed out", "Connection aborted",
                     "Failed to connect", "timed out", "SSL", "certificate",
                     "TLS", "Proxy CONNECT", "Recv failure", "Send failure")
    if any(k in stderr for k in conn_keywords):
        return FetchError(
            CODE_E03_CONN,
            f"连接 github.com 失败（拒绝/重置/握手超时），网络或代理问题：{tail}",
        )

    # ⑤ E05 类：GitHub 明确限流/拒绝服务（罕见但可辨识）
    if "429" in stderr or "rate limit" in stderr.lower():
        return FetchError(CODE_E05, f"GitHub 限流/拒绝服务：{tail}")

    # ⑥ 兑底 E03：未识别的 git 报错——带原始 stderr 尾部，绝不看掉原因
    return FetchError(CODE_E03, f"克隆失败（未归类错误，附 git 原始输出尾部）：{tail}")


def _kill_tree(pid: int) -> None:
    """杀整棵进程树（父 + 全部子孙）。Windows 用 taskkill /T /F；
    其他平台退化为杀单进程（本项目部署目标为 Windows，跨平台仅作不崩兜底）。"""
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            capture_output=True, timeout=15,
        )
    else:
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass  # 进程已死或无权限：忽略，收尸逻辑兜底


def get_commit_sha(repo_dir: str) -> str:
    """读取克隆结果当前 commit SHA——R13 埋点：报告必须标注所基于的 commit。"""
    result = subprocess.run(
        ["git", "-C", repo_dir, "rev-parse", "HEAD"],
        capture_output=True,
        timeout=10,
    )
    if result.returncode != 0:
        raise FetchError(CODE_E03, "读取 commit 信息失败")
    return result.stdout.decode().strip()


def count_files(repo_dir: str) -> int:
    """统计工作区文件数（不含 .git）——闸门三的燃料，也让报告有"规模感"。"""
    from scanners import iter_text_files
    return sum(1 for _ in iter_text_files(Path(repo_dir)))
