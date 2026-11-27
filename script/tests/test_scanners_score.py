"""检测器 + 评分引擎单测（排期 D1 5-11h 配套用例；纯本地临时目录，不依赖网络）

覆盖点（对应需求说明书验收标准）：
  R4 双写法：C:\\ 反斜杠 / C:/ 正斜杠都要命中（AI_USAGE 预埋素材①）
  R5 脱敏：密钥命中只留首尾 4 位；白名单目录降级：test/ 里的假密钥 critical→warn
  R5 文件级：.env 入库按 critical 上报
  R6 一票否决：critical 密钥 → 总分封顶 25 / blocked；无密钥仓库不触发
  R2 完整度：三件套信号（README/依赖清单/启动脚本）
"""

import json
from pathlib import Path

import pytest

import score
import scanners
from scanners import Finding, mask_secret


def _mkrepo(tmp_path: Path) -> Path:
    """测试脚手架：一个空仓库目录。"""
    repo = tmp_path / "repo"
    repo.mkdir()
    return repo


# ================= R3：Windows 脚本检测 =================

def test_win_scripts(tmp_path):
    repo = _mkrepo(tmp_path)
    (repo / "install.bat").write_text("@echo off\n")
    (repo / "run.cmd").write_text("echo hi\n")
    (repo / "deploy.ps1").write_text("Write-Host ok\n")
    (repo / "setup.vbs").write_text("MsgBox 1\n")
    (repo / "app.py").write_text("print(1)\n")  # 非脚本后缀不应命中

    findings = scanners.check_win_scripts(repo)
    assert len(findings) == 4
    assert all(f.rule_id == "WIN_SCRIPT" and f.severity == "info" for f in findings)


# ================= R4：硬编码路径双写法（契约关键用例） =================

def test_hardcoded_path_both_slashes(tmp_path):
    repo = _mkrepo(tmp_path)
    (repo / "a.py").write_text("path = 'C:\\Program Files\\app\\bin'\n")   # 反斜杠
    (repo / "b.py").write_text("path = 'C:/Program Files/app/bin'\n")      # 正斜杠（AI 首版正则最易漏）
    (repo / "c.py").write_text("path = 'D:/data/cache'\n")                # D: 盘同样算硬编码
    (repo / "d.py").write_text("path = './config'\n")                     # 相对路径不应命中
    (repo / "e.py").write_text("home = '/Users/zhang/code'\n")            # macOS /Users/

    findings = scanners.check_hardcoded_paths(repo)
    files_hit = {f.file for f in findings}
    # d.py 相对路径不得命中；其余四文件（含 D:/ 任意盘符）都应命中
    assert files_hit == {"a.py", "b.py", "c.py", "e.py"}
    assert all(f.severity == "warn" for f in findings)


# ================= R5：密钥检测 + 脱敏 + 白名单降级 =================

def test_secret_detect_and_mask(tmp_path):
    repo = _mkrepo(tmp_path)
    (repo / "config.js").write_text(
        'const API_KEY = "sk-abcdefghijKLMNOPqrstuvwx32";\n')  # 28 位假 sk- key
    findings = scanners.check_secrets(repo)
    # 同一行可同时命中 SECRET_OPENAI 与 SECRET_ASSIGN（多规则富集，合理）；
    # 断言聚焦：至少含一条 SECRET_OPENAI 的 critical 命中
    openai_hits = [f for f in findings if f.rule_id == "SECRET_OPENAI"]
    assert len(openai_hits) == 1
    f = openai_hits[0]
    assert f.severity == "critical"
    assert f.line == 1
    # 脱敏断言：完整密钥绝不出现，仅首尾 4 位
    assert "sk-abcdefghij" not in f.masked
    assert f.masked == "sk-a***wx32"


def test_secret_in_test_dir_downgraded(tmp_path):
    """白名单目录（test/）里的假密钥降级 critical→warn（D1 应对①）。"""
    repo = _mkrepo(tmp_path)
    (repo / "test").mkdir()
    (repo / "test" / "mock_api.py").write_text(
        'token = "AKID1234567890abcdEFGH"\n')
    findings = scanners.check_secrets(repo)
    # 双规则命中（SECRET_TENCENT + SECRET_ASSIGN）都已降级为 warn
    assert len(findings) >= 1
    assert all(f.severity == "warn" for f in findings)
    tencent_hits = [f for f in findings if f.rule_id == "SECRET_TENCENT"]
    assert len(tencent_hits) == 1
    assert tencent_hits[0].file == "test/mock_api.py"


def test_env_file_itself_reported(tmp_path):
    """题目点名场景：.env 文件本体入库 → 文件级 critical。"""
    repo = _mkrepo(tmp_path)
    (repo / ".env").write_text("API_KEY=sk-xxxxxxxxxxxxxxxx1234\n")
    (repo / "server.pem").write_text("-----BEGIN PRIVATE KEY-----\n")
    findings = scanners.check_secrets(repo)
    file_level = [f for f in findings if f.rule_id == "SECRET_FILE"]
    assert {f.file for f in file_level} == {".env", "server.pem"}
    assert all(f.severity == "critical" for f in file_level)


def test_short_doc_sample_not_reported(tmp_path):
    """文档里的示例短串（<20 位）不命中——D1 应对②长度阈值。"""
    repo = _mkrepo(tmp_path)
    (repo / "README.md").write_text(
        "用法：export TOKEN=sk-abc\n")  # sk- 后仅 3 位，低于长度阈值
    findings = [f for f in scanners.check_secrets(repo) if f.rule_id == "SECRET_OPENAI"]
    assert findings == []


# ================= R14 自扫修正：环境目录整体排除 =================

def test_env_dirs_excluded_not_downgraded(tmp_path):
    """2026-11-27 R14 自扫实测缺陷回归：.venv/.repos 等环境目录必须整体排除，
    而非降级——.venv 里的第三方库内容（含其文档示例）与克隆缓存不是"仓库内容"。"""
    repo = _mkrepo(tmp_path)
    # 造 .venv 里的第三方库文件：正文带假密钥 + 一个 .pem
    venv_lib = repo / ".venv" / "site-packages"
    venv_lib.mkdir(parents=True)
    (venv_lib / "lib.py").write_text('token = "sk-abcdefghij1234567890wxyz"\n')
    (repo / ".venv" / "cacert.pem").write_text("-----BEGIN CERTIFICATE-----\n")
    # 造克隆缓存：.repos 里也有假密钥
    repos_dir = repo / ".repos"
    repos_dir.mkdir()
    (repos_dir / "x.py").write_text('k = "AKID1234567890abcdEFGH"\n')
    # 正常源码目录里同样内容应命中
    (repo / "app.py").write_text('k = "AKID1234567890abcdEFGH"\n')

    findings = scanners.scan_all(repo)
    files_hit = {f.file for f in findings}
    assert "app.py" in files_hit                       # 正常目录照常检出
    assert not any(f.startswith(".venv") for f in files_hit)   # 环境目录零命中
    assert not any(f.startswith(".repos") for f in files_hit)



# ================= R2：完整度面板 =================

def test_completeness(tmp_path):
    repo = _mkrepo(tmp_path)
    panel = scanners.check_completeness(repo)
    assert panel["has_readme"] is False
    assert panel["has_dependency_file"] is False
    assert panel["start_scripts"] == []

    # 造一个"优等生"：README 带 Installation 章节 + package.json + docker-compose
    (repo / "README.md").write_text("# App\n" + ("x" * 300) + "\n## Installation\nnpm i\n## Run\nnpm run dev\n")
    (repo / "package.json").write_text(json.dumps({"scripts": {"dev": "vite"}}))
    (repo / "docker-compose.yml").write_text("services: {}\n")
    panel2 = scanners.check_completeness(repo)
    assert panel2["has_readme"] and panel2["readme_quality"]
    assert panel2["ecosystem"] == "npm/Node"
    assert "docker-compose.yml" in panel2["start_scripts"]


# ================= R6：评分引擎（含一票否决） =================

def _finding(rule_id: str, severity: str) -> Finding:
    """快速构造 Finding（评分测试不需要真实文件上下文）。"""
    return Finding(rule_id=rule_id, severity=severity, file="x", line=1,
                   masked="m", context="", fix="")


def test_score_clean_repo():
    """干净仓库（三件齐全 + 无命中）→ 满分 100 / ready。"""
    panel = {"has_readme": True, "readme_quality": True, "has_dependency_file": True,
             "start_scripts": ["docker-compose.yml"]}
    result = score.compute_score([], panel)
    assert result.total_score == 100
    assert result.verdict == "ready"
    assert result.veto_triggered is False


def test_score_veto_by_critical_secret():
    """一票否决：任一 critical 密钥 → 总分封顶 25 / blocked（需求 R6 核心立场）。"""
    findings = [_finding("SECRET_OPENAI", "critical")]
    panel = {"has_readme": True, "readme_quality": True, "has_dependency_file": True,
             "start_scripts": ["Makefile"]}
    result = score.compute_score(findings, panel)
    # 原始分 100 - 20(密钥扣分) = 80，但封顶 25
    assert result.total_score <= 25
    assert result.verdict == "blocked"
    assert result.veto_triggered is True


def test_score_whitelisted_test_secret_not_veto():
    """test/ 目录降级后的密钥（warn）不参与一票否决（与 D1 应对一致）。"""
    findings = [_finding("SECRET_TENCENT", "warn")]  # 白名单降级后的形态
    panel = {"has_readme": True, "readme_quality": True, "has_dependency_file": True,
             "start_scripts": ["run.sh"]}
    result = score.compute_score(findings, panel)
    assert result.veto_triggered is False
    # 40 - 5(warn 密钥) + 30 + 20 + 10 = 95 → fixable 都不到，是 ready
    assert result.total_score == 95
    assert result.verdict == "ready"


def test_score_missing_docs():
    """缺文档仓库：B 仓形态 → 50-79 区间 / fixable。"""
    panel = {"has_readme": False, "readme_quality": False, "has_dependency_file": False,
             "start_scripts": []}
    findings = [_finding("PATH_WIN_DISK", "warn"), _finding("PATH_MAC_HOME", "warn"),
                _finding("WIN_SCRIPT", "info")]
    result = score.compute_score(findings, panel)
    # 40 + 0 + (20-4) + (10-3) = 63 → fixable
    assert 50 <= result.total_score < 80
    assert result.verdict == "fixable"


# ================= 脱敏函数直测 =================

@pytest.mark.parametrize("raw,expected", [
    ("sk-abcdefghij1234567890wx", "sk-a***-wx".replace("-w", "890wx")[:4] + "***" + "89wx"),  # 手工核对见下
    ("short", "short"),   # ≤8 位原样返回
    ("12345678", "12345678"),  # 恰 8 位原样返回
])
def test_mask_secret(raw, expected):
    """脱敏规则直测：首4+尾4；≤8 位原样。"""
    if len(raw) <= 8:
        assert mask_secret(raw) == raw
    else:
        m = mask_secret(raw)
        assert m.startswith(raw[:4]) and m.endswith(raw[-4:]) and "***" in m
        assert raw not in m  # 完整原串绝不出现
