"""错误码注册表（接口契约 3.7 错误码表的唯一事实源）

2026-11-27 用户决策驱动：后端 fetcher.py 各处 raise 硬编码错误码字符串 + 前端
errorCodes.ts 又自建一份码表——双轨重复、易漂移。改为后端单源：
  ① 本文件常量 + 码表是唯一定义点，fetcher/main 抛错一律引用常量（消灭魔法字符串）；
  ② 前端经 GET /api/error-codes 拉取码表渲染"错误码对照表"，不再自建静态表；
  ③ raise 时携带的 message 是场景化文案（含 stderr 证据等），与码表的静态含义 label
    并行不悖——label 讲"这个码是什么"，message 讲"这次为什么触发"。

NET 是前端网络层自造码（后端无法感知前端 axios 失败），也登记在本表保证展示统一。
"""

# ---------------------------------------------------------------- 错误码常量（抛错引用，禁止散落字符串）
CODE_E00 = "E00"            # 输入错误：URL 格式非法
CODE_E01 = "E01"            # 仓库问题：不存在/私有
CODE_E02 = "E02"            # 仓库问题：体积过大
CODE_E03 = "E03"            # 网络层：兜底（未归类）
CODE_E03_DNS = "E03-DNS"    # 网络层子码：域名解析失败
CODE_E03_CONN = "E03-CONN"  # 网络层子码：连接层失败
CODE_E03_TRANSFER = "E03-TRANSFER"  # 网络层子码：传输中断
CODE_E04 = "E04"            # 网络层：拉取超时
CODE_E05 = "E05"            # 服务端：GitHub 限流
CODE_E99 = "E99"            # 服务端：内部错误（未预期异常）
CODE_NET = "NET"            # 前端网络层：请求失败（前端自造码，登记于此保证统一）
VERDICT_TEXT = {"ready": "可直接接入", "fixable": "修复后可接入", "blocked": "不建议直接接入"}

# ---------------------------------------------------------------- 码表（前端"错误码对照表"数据源）
# 行结构 {code, group, label} 与前端 ErrorMeta 一一对应；E03 子码带类别前缀 + 唯一后缀。

ERROR_TABLE: list[dict] = [
    {"code": CODE_E00, "group": "输入错误",
     "label": "URL 格式不正确（不是合法的 GitHub 仓库链接）"},
    {"code": CODE_E01, "group": "仓库问题",
     "label": "仓库不存在或为私有（GitHub 返回 404/403/认证失败）"},
    {"code": CODE_E02, "group": "仓库问题",
     "label": "仓库体积过大（超过 300MB 上限，不支持在线体检）"},
    {"code": CODE_E03_DNS, "group": "网络层",
     "label": "DNS 解析失败（github.com 域名无法解析）"},
    {"code": CODE_E03_CONN, "group": "网络层",
     "label": "连接失败（TCP/TLS 建立失败：拒绝/重置/握手超时）"},
    {"code": CODE_E03_TRANSFER, "group": "网络层",
     "label": "传输中断（连上了但中途断流，网络不稳或被限速）"},
    {"code": CODE_E03, "group": "网络层",
     "label": "网络层其他错误（兜底：未归类的网络/克隆失败，附 git 原始输出尾部）"},
    {"code": CODE_E04, "group": "网络层",
     "label": "拉取超时（超过时限仍没拉完，网络过慢或传输停滞）"},
    {"code": CODE_E05, "group": "服务端",
     "label": "GitHub 限流（匿名 API 60 次/小时用尽）"},
    {"code": CODE_E99, "group": "服务端",
     "label": "服务内部错误（未预期异常，可重试）"},
    {"code": CODE_NET, "group": "网络层",
     "label": "前端请求失败（后端不可达或已断开）"},
]


def lookup_error(code: str) -> dict | None:
    """按码查表：先精确匹配（如 E03-DNS），未命中再按前缀回退（如 E03）。

    与前端 lookupError 语义一致（前端码表 API 化后此函数仍是后端内部用的查询口）。
    """
    for e in ERROR_TABLE:
        if e["code"] == code:
            return e
    prefix = code.split("-")[0]
    for e in ERROR_TABLE:
        if e["code"] == prefix:
            return e
    return None


def all_codes() -> list[dict]:
    """API /api/error-codes 的响应体（深拷贝防御：调用方改 dict 不污染注册表）。"""
    return [dict(e) for e in ERROR_TABLE]
