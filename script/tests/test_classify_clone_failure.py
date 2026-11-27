"""classify_clone_failure 单测（用户反馈驱动的细分需求：失败必须说清"为什么"）

六类样本全部取自 git 真实输出形态（2026-11-27 实测/known git errors），零网络依赖。
验收口径：错误码正确 + 消息含原因关键词 + 带 stderr 证据尾部。
注：fmt_elapsed 已用时格式化测试已删（2026-11-27 去重复计时需求）——计时展示单轨归前端。
"""

import pytest

from fetcher import FetchError, classify_clone_failure


@pytest.mark.parametrize("stderr,expect_code,expect_kw", [
    # ① E01：私有/不存在（git 快失败形态）
    ("remote: Repository not found.\nfatal: repository 'https://github.com/x/y/' not found",
     "E01", "私有"),
    ("fatal: unable to access 'https://github.com/x/y/': The requested URL returned error: 403",
     "E01", "403"),
    # ② E03-DNS：域名解析失败
    ("fatal: unable to access 'https://github.com/x/y/': Could not resolve host: github.com",
     "E03-DNS", "DNS"),
    # ③ E03-CONN：连接层失败
    ("fatal: unable to access 'https://github.com/x/y/': Failed to connect to github.com port 443: Timed out",
     "E03-CONN", "连接"),
    ("fatal: unable to access 'https://github.com/x/y/': SSL certificate problem",
     "E03-CONN", "连接"),
    # ③-CONN 用户实测样本（2026-11-27 RocoKingdom：Recv failure: Connection was reset）
    # 判定顺序说明：无强传输信号（RPC failed 等）时 Recv failure 归连接层
    ("fatal: unable to access 'https://github.com/Tsuann/RocoKingdom-AutoCapture/': Recv failure: Connection was reset",
     "E03-CONN", "连接"),
    # ④ E03-TRANSFER：传输中断（用户实测 RocoKingdom 场景）
    ("error: RPC failed; curl 56 Recv failure: Connection was reset", "E03-TRANSFER", "传输中断"),
    ("fatal: the remote end hung up unexpectedly", "E03-TRANSFER", "传输中断"),
    ("fatal: early EOF", "E03-TRANSFER", "传输中断"),
    # ⑤ E05：限流
    ("fatal: unable to access 'https://github.com/x/y/': The requested URL returned error: 429",
     "E05", "限流"),
    # ⑥ 兜底：未归类仍要带原始 stderr
    ("fatal: weird unknown git error XYZ", "E03", "未归类"),
    ("", "E03", "无 stderr"),
])
def test_classify(stderr, expect_code, expect_kw):
    err = classify_clone_failure(stderr)
    assert isinstance(err, FetchError)
    assert err.code == expect_code
    assert expect_kw in err.message, f"消息应含『{expect_kw}』，实际：{err.message}"
    # 证据尾部约定：除空 stderr 外，消息必须带尾部证据（含「：」分隔的 git 输出）
    if stderr:
        assert "：" in err.message
