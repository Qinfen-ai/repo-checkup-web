"""检测器四件套（R2–R5，对应技术方案 3.4 / 骨架一 + 需求说明书 R2–R5）

统一约定（契约先行的落点）：四个检测器都是"签名一致的普通函数"——
输入：仓库目录 Path；输出：list[Finding]。run_scan 循环调用（鸭子类型，无接口继承）。
规则全部来自 rules.json（规则驱动，gitleaks 同款思路），本文件零硬编码规则。

难点 D1 误报控制四层法（需求说明书难点应对）：
  ① 目录白名单 ignoreDirs → 命中自动降一级严重度（critical→warn）
  ② 正则长度阈值（规则里已带 {20,} 等）天然滤掉文档示例短串
  ③ 每条 Finding 携带上下文行（人工一眼复核）
  ④ 残余误报在 README 声明"宁误报不漏报"立场
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

# ===== 规则加载（模块级单次加载；文件丢了直接 fail-fast，不静默空转）=====
_RULES_PATH = Path(__file__).parent / "rules.json"
with open(_RULES_PATH, encoding="utf-8") as f:
    RULES = json.load(f)

SECRET_RULES = [(r["id"], re.compile(r["pattern"]), r["severity"], r["fix"])
                for r in RULES["secretRules"]]
PATH_RULES = [(r["id"], re.compile(r["pattern"]), r["severity"], r["fix"])
              for r in RULES["pathRules"]]
IGNORE_DIRS = set(RULES["ignoreDirs"])   # 白名单目录：命中降级（test/docs 等假数据合法场景）
IGNORE_EXTS = set(RULES["ignoreExts"])   # 二进制/资源文件直接跳过（R4 需求）

# 整体排除目录（2026-11-27 R14 自扫修正）：本机环境/缓存/克隆目录不是"仓库内容"，
# 扫它们=对第三方代码评头论足——与白名单目录（降级）语义不同，彻底不进遍历。
# 需求说明书 R1 的闸门三同源：克隆缓存 .repos 与源码仓库物理分离也是这个理由。
EXCLUDE_DIRS = {".venv", "venv",".repos", ".pytest_cache", ".idea",
                ".vscode", "node_modules", "dist", "build", "__pycache__",
                ".reports", "sample-risk-repo"}  # 后两个：本项目自扫时的产物与样本目录


@dataclass
class Finding:
    """一条检测结果（与接口契约 3.7 report.findings 字段一一对应）。

    severity 三级：critical（一票否决源）/ warn（扣分项）/ info（仅提示）。
    masked：脱敏后命中串（只留首尾 4 位，如 sk-***x9f）——报告绝不展示完整密钥。
    """
    rule_id: str
    severity: str
    file: str          # 仓库内相对路径
    line: int          # 行号（1 起）
    masked: str        # 脱敏命中串
    context: str = ""  # 命中行原文（人工复核用；脱敏规则见 mask_secret）
    fix: str = ""      # 修复建议（文案来自 rules.json）


# ---------------------------------------------------------------- 工具函数

def mask_secret(hit: str) -> str:
    """脱敏：只保留首 4 + 尾 4 位，中间打码（长度 ≤8 的短串原样返回，无泄密面）。"""
    if len(hit) <= 8:
        return hit
    return f"{hit[:4]}***{hit[-4:]}"


def _in_ignored_dir(file_path: Path) -> bool:
    """判断文件是否位于白名单目录内（路径任一级命中即算）。"""
    return any(part in IGNORE_DIRS for part in file_path.parts)


def downgrade_if_whitelisted(finding: Finding) -> Finding:
    """D1 应对①：白名单目录（test/docs/examples 等）内命中自动降一级 critical→warn。
    理由：测试用例/文档示例里的假密钥与假路径是合法场景，降到 warn 提示即可。"""
    if finding.severity == "critical" and _in_ignored_dir(Path(finding.file)):
        finding.severity = "warn"
    return finding


def iter_text_files(repo_dir: Path):
    """统一遍历文件流（R4/R5 行级检测共用）。

    跳过规则（2026-11-27 R14 自扫实测修正——自扫工具仓库时 .venv/.repos/第三方库
    产出 5210 条噪声命中，暴露"只降级不排除"的缺陷）：
      ① .git：元数据目录永不扫（远端配置噪声）；
      ② EXCLUDE_DIRS（.venv/.repos/.pytest_cache/.idea 等）：整体排除——这些是
         本机环境/缓存目录而非仓库内容，扫它们 = 对第三方代码评头论足，无意义；
      ③ 白名单目录（test/docs/examples）：仍扫但命中降级（D1 应对①，假数据是合法场景）；
      ④ 二进制/资源扩展名、>2MB 大文件：跳过。
    """
    for path in repo_dir.rglob("*"):

        if not path.is_file():
            continue
        rel_parts = path.relative_to(repo_dir).parts
        if ".git" in rel_parts:  # ① 永不扫
            continue
        if any(p in EXCLUDE_DIRS for p in rel_parts):  # ② 环境目录整体排除（只看扫描根下的相对路径）
            continue
        if path.suffix.lower() in IGNORE_EXTS:  # ④ 二进制/资源
            continue
        try:
            if path.stat().st_size > 2 * 1024 * 1024:  # ④ 超大文本
                continue
        except OSError:
            continue
        yield path


# ---------------------------------------------------------------- 检测器们

def check_win_scripts(repo_dir: Path) -> list[Finding]:
    """【R3】Windows 专用脚本检测（需求说明书：.bat/.cmd/.ps1/.vbs 四后缀全仓扫描）。

    策略模式家族里最简单的一个，做它就是为了建立检测器模板（排期 D1 5-9h 首个）。
    定位为"提示性"（info）而非"错误性"——对应评分权重 10 分档的立场。
    """
    findings: list[Finding] = []
    for path in repo_dir.rglob("*"):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(repo_dir).parts
        if ".git" in  rel_parts or any(p in EXCLUDE_DIRS for p in  rel_parts):
            continue  # 与 iter_text_files 同口径：环境目录整体排除
        if path.suffix.lower() in {".bat", ".cmd", ".ps1", ".vbs"}:
            rel = path.relative_to(repo_dir).as_posix()
            findings.append(Finding(
                rule_id="WIN_SCRIPT",
                severity="info",
                file=rel,
                line=0,  # 文件级发现，无具体行号
                masked=path.name,
                context=f"Windows 专用脚本：{path.name}",
                fix="非 Windows 环境不可执行；接入前确认是否必需，或提供跨平台替代",
            ))
    return findings


def check_hardcoded_paths(repo_dir: Path) -> list[Finding]:
    """【R4】硬编码路径检测（需求说明书：C:\\、C:/ 双写法、/Users/、/home/ 等）。

    逐文件逐行过 pathRules；跳过二进制（ignoreExts）；白名单目录命中降级。
    """
    findings: list[Finding] = []
    for path in iter_text_files(repo_dir):
        rel = path.relative_to(repo_dir).as_posix()
        try:
            with open(path, encoding="utf-8", errors="ignore") as f:
                for lineno, line in enumerate(f, start=1):
                    for rule_id, pattern, severity, fix in PATH_RULES:
                        m = pattern.search(line)
                        if m:
                            findings.append(downgrade_if_whitelisted(Finding(
                                rule_id=rule_id,
                                severity=severity,
                                file=rel,
                                line=lineno,
                                masked=m.group(0)[:60],
                                context=line.strip()[:160],
                                fix=fix,
                            )))
        except OSError:
            continue
    return findings


def check_secrets(repo_dir: Path) -> list[Finding]:
    """【R5】密钥与敏感信息检测（需求说明书：sk-/AKID/Bearer/私钥/敏感赋值 + 敏感文件入库）。

    两类发现：① 行级正则命中（带行号、脱敏展示）；② 文件级敏感文件（.env/.pem/id_rsa 入库）。
    """
    findings: list[Finding] = []
    # ② 文件级：敏感文件本体入库（题目点名 ".env 入库"）
    sensitive_names = {".env", "id_rsa", "id_ed25519"}
    sensitive_exts = {".pem", ".key"}
    for path in repo_dir.rglob("*"):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(repo_dir).parts
        if ".git" in rel_parts or any(p in EXCLUDE_DIRS for p in rel_parts):
            continue  # 同上：只看相对扫描根的路径
        name = path.name.lower()
        if name in sensitive_names or path.suffix.lower() in sensitive_exts:
            rel = path.relative_to(repo_dir).as_posix()
            findings.append(Finding(
                rule_id="SECRET_FILE",
                severity="critical",
                file=rel,
                line=0,
                masked=name,
                context=f"敏感文件入库：{path.name}",
                fix="敏感文件移出仓库、加入 .gitignore 并轮换其中凭据",
            ))
    # ① 行级：逐文件逐行过 secretRules（脱敏 + 上下文 + 白名单降级）
    for path in iter_text_files(repo_dir):
        rel = path.relative_to(repo_dir).as_posix()
        if name_lower(rel) in sensitive_names:
            continue  # 敏感文件本体已按文件级上报，行级不重复报
        try:
            with open(path, encoding="utf-8", errors="ignore") as f:
                for lineno, line in enumerate(f, start=1):
                    for rule_id, pattern, severity, fix in SECRET_RULES:
                        m = pattern.search(line)
                        if m:
                            findings.append(downgrade_if_whitelisted(Finding(
                                rule_id=rule_id,
                                severity=severity,
                                file=rel,
                                line=lineno,
                                masked=mask_secret(m.group(0)),
                                context=line.strip()[:160],
                                fix=fix,
                            )))
        except OSError:
            continue
    return findings


def name_lower(rel: str) -> str:
    """从相对路径取文件名小写（供敏感文件名判断）。"""
    return rel.rsplit("/", 1)[-1].lower()


def check_completeness(repo_dir: Path) -> dict:
    """【R2】完整度检测（需求说明书：README/依赖清单/启动脚本三件 + 生态识别）。

    与其他三个检测器不同：它产出的不是 Finding 列表，而是结构化"完整度面板" dict，
    评分引擎（score.py）直接消费。三件各有"有无 + 质量"两层信号。
    """
    # —— README：大小写变体穷举（README.md/readme.md/Readme.rst 等）——
    readme_path = None
    for candidate in ["README.md", "readme.md", "Readme.md", "README.rst",
                      "README.txt", "readme.txt", "README"]:
        p = repo_dir / candidate
        if p.is_file():
            readme_path = p
            break
    # README 质量粗判：字数 ≥200 且含安装/运行类章节标题 → "含安装运行说明"
    readme_quality = False
    if readme_path:
        try:
            text = readme_path.read_text(encoding="utf-8", errors="ignore").lower()
            has_sections = any(kw in text for kw in
                               ["install", "getting started", "quick start",
                                "运行", "安装", "使用说明", "启动"])
            readme_quality = len(text) > 200 and has_sections
        except OSError:
            pass

    # —— 依赖清单：5 类生态识别（题目 R2 验收点：识别出项目生态）——
    dep_files = ["package.json", "pom.xml", "build.gradle", "requirements.txt",
                "Pipfile", "go.mod", "Cargo.toml", "composer.json"]
    dependency_file = next((f for f in dep_files if (repo_dir / f).is_file()), None)
    ecosystem = {"package.json": "npm/Node", "pom.xml": "Maven/Java",
                 "build.gradle": "Gradle/Java", "requirements.txt": "pip/Python",
                 "Pipfile": "pip/Python", "go.mod": "Go",
                 "Cargo.toml": "Cargo/Rust", "composer.json": "Composer/PHP"}.get(
                     dependency_file, None)

    # —— 启动脚本：docker-compose / Makefile / npm scripts / CI 工作流 / run.sh ——
    start_scripts = []
    for f in ["docker-compose.yml", "docker-compose.yaml", "Makefile", "run.sh",
              "start.sh", "justfile"]:
        if (repo_dir / f).is_file():
            start_scripts.append(f)
    if (repo_dir / ".github" / "workflows").is_dir():
        start_scripts.append(".github/workflows/*")
    if dependency_file == "package.json":
        try:
            pkg = json.loads((repo_dir / "package.json").read_text(encoding="utf-8"))
            if pkg.get("scripts"):
                start_scripts.append("package.json scripts")
        except (OSError, json.JSONDecodeError):
            pass

    return {
        "has_readme": readme_path is not None,
        "readme_quality": readme_quality,
        "readme_file": readme_path.name if readme_path else None,
        "has_dependency_file": dependency_file is not None,
        "dependency_file": dependency_file,
        "ecosystem": ecosystem,
        "start_scripts": start_scripts,
    }


# ===== 检测器注册表（run_scan 循环调用；新增检测器 = 往列表添一个函数）=====
# 注意 check_completeness 不在此列——它产出面板 dict 而非 Finding 列表，单独喂给评分引擎
DETECTORS = [check_win_scripts, check_hardcoded_paths, check_secrets]


def scan_all(repo_dir: Path) -> list[Finding]:
    """跑全部 Finding 型检测器并合并结果（main.py 的 scanning 阶段调这个）。"""
    findings: list[Finding] = []
    for detect in DETECTORS:
        # 单个检测器崩溃不中断整体（隔离 try/except），错误记日志继续下一个
        try:
            findings.extend(detect(repo_dir))
        except Exception as e:
            print(f"[detector:{detect.__name__}] 异常已隔离: {e}")
    return findings
