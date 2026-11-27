"""fetcher 首批单测（骨架四：URL 解析与 E00 错误码，纯本地、不依赖网络）

运行方式（在项目根目录）：
  .venv\\Scripts\\python.exe -m pytest tests -v
注意用 python -m pytest（会把当前目录加进 sys.path，fetcher 才能被 import 到）。
"""

import pytest

from fetcher import FetchError, parse_github_url

# —— URL 解析：合法变体（.git 后缀 / 结尾斜杠 / www 前缀 / http）——
@pytest.mark.parametrize("url,owner,repo", [
    ("https://github.com/octocat/Hello-World", "octocat", "Hello-World"),
    ("https://github.com/octocat/Hello-World.git", "octocat", "Hello-World"),
    ("https://github.com/octocat/Hello-World/", "octocat", "Hello-World"),
    ("https://www.github.com/octocat/Hello-World", "octocat", "Hello-World"),
    ("http://github.com/octocat/Hello-World", "octocat", "Hello-World"),
])
def test_parse_github_url_ok(url, owner, repo):
    assert parse_github_url(url) == (owner, repo)


# —— URL 解析：非法输入应抛 E00（接口契约错误码表）——
@pytest.mark.parametrize("url", [
    "https://gitlab.com/octocat/Hello-World",   # 非 GitHub 域（后续扩展多平台再放开）
    "https://github.com/octet",                 # 少一段（owner 没有 repo）
    "ftp://github.com/a/b",                     # 非 http(s) 协议
    "随便一段话",                                 # 完全非法
    "",                                          # 空串
])
def test_parse_github_url_bad(url):
    with pytest.raises(FetchError) as exc_info:  # 异常断言（用法类比 JUnit 的 assertThrows）
        parse_github_url(url)
    assert exc_info.value.code == "E00"          # 且错误码必须是 E00——契约行为，不是实现细节
