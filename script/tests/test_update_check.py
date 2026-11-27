"""fetcher.compare_upstream 单测（加4 / API-4：上游更新检查）

零真实网络：monkeypatch 掉 fetcher.requests.get，喂四种形态样本——
① 有更新（ahead_by=3）② 无更新（ahead_by=0）③ 基准被重写（404）④ 限流（403/429）⑤ 网络异常。
验收口径：URL 拼对（base...branch）+ 契约字段齐全 + 异常绝不裸抛。
"""

import pytest

import fetcher


class _FakeResp:
    """假 Response：只提供 compare_upstream 用到的两个成员"""

    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


def _install(monkeypatch, captured, resp):
    """把 fetcher.requests.get 换成假实现，并记录收到的 URL"""

    def fake_get(url, timeout=None, headers=None):
        captured["url"] = url
        return resp

    monkeypatch.setattr(fetcher.requests, "get", fake_get)


def test_compare_upstream_has_update(monkeypatch):
    """有更新：ahead_by=3 → hasUpdate=True，latestSha 取最后一个 commit"""
    captured = {}
    _install(monkeypatch, captured,
             _FakeResp(payload={"ahead_by": 3, "commits": [{"sha": "aaa111"}, {"sha": "bbb222"}, {"sha": "ccc333"}]}))
    r = fetcher.compare_upstream("octocat", "Hello-World", "basesha0", "main")
    assert r["available"] is True
    assert r["hasUpdate"] is True
    assert r["aheadBy"] == 3
    assert r["latestSha"] == "ccc333"
    assert r["baseSha"] == "basesha0"
    assert "repos/octocat/Hello-World/compare/basesha0...main" in captured["url"]


def test_compare_upstream_no_update(monkeypatch):
    """无更新：ahead_by=0 → hasUpdate=False，latestSha 回退为基准 sha"""
    captured = {}
    _install(monkeypatch, captured,
             _FakeResp(payload={"ahead_by": 0, "commits": []}))
    r = fetcher.compare_upstream("o", "r", "same0sha", "main")
    assert r["available"] is True
    assert r["hasUpdate"] is False
    assert r["latestSha"] == "same0sha"


def test_compare_upstream_base_not_found(monkeypatch):
    """404：基准 commit 被重写 → available=False 引导重新体检"""
    _install(monkeypatch, {}, _FakeResp(status_code=404))
    r = fetcher.compare_upstream("o", "r", "gone0sha", "main")
    assert r["available"] is False
    assert "重新体检" in r["reason"]


@pytest.mark.parametrize("code", [403, 429])
def test_compare_upstream_rate_limited(monkeypatch, code):
    """403/429：限流 → available=False，文案提示 1 分钟后再试"""
    _install(monkeypatch, {}, _FakeResp(status_code=code))
    r = fetcher.compare_upstream("o", "r", "sha0", "main")
    assert r["available"] is False
    assert "限流" in r["reason"]


def test_compare_upstream_network_error(monkeypatch):
    """网络异常（连不上 GitHub）：绝不裸抛 → available=False"""
    def broken_get(url, timeout=None, headers=None):
        raise fetcher.requests.ConnectionError("no route to host")

    monkeypatch.setattr(fetcher.requests, "get", broken_get)
    r = fetcher.compare_upstream("o", "r", "sha0", "main")
    assert r["available"] is False
    assert "连接失败" in r["reason"]


def test_compare_upstream_other_http_error(monkeypatch):
    """其他非 200：available=False 带状态码"""
    _install(monkeypatch, {}, _FakeResp(status_code=500))
    r = fetcher.compare_upstream("o", "r", "sha0", "main")
    assert r["available"] is False
    assert "500" in r["reason"]
