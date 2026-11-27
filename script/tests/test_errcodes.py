"""errcodes 注册表单测（错误码单源化改造）

验收口径：
  ① 码表完整性——code 全局唯一、三字段齐全非空、抛错常量全部在表中有登记；
  ② lookup_error 前缀回退——E03-DNS 精确命中、未知子码回退 E03、完全未知名返回 None；
  ③ all_codes 深拷贝——调用方改 dict 不污染注册表。
"""

import errcodes
from errcodes import ERROR_TABLE, all_codes, lookup_error


def test_table_codes_unique():
    """码表 code 全局唯一（子码与裸码并存时也不冲突）"""
    codes = [e["code"] for e in ERROR_TABLE]
    assert len(codes) == len(set(codes))


def test_table_fields_complete():
    """每行三字段齐全且非空（前端码表三列直接渲染）"""
    for e in ERROR_TABLE:
        assert set(e.keys()) == {"code", "group", "label"}
        assert e["code"] and e["group"] and e["label"]


def test_all_raise_constants_registered():
    """fetcher/main 抛错用的全部常量都在码表中有登记（防常量加表漏行）"""
    registered = {e["code"] for e in ERROR_TABLE}
    for name in dir(errcodes):
        if name.startswith("CODE_"):
            assert getattr(errcodes, name) in registered, f"常量 {name} 未登记进 ERROR_TABLE"


def test_lookup_exact_and_prefix_fallback():
    """精确命中子码；未知子码按前缀回退裸码；完全未知返回 None"""
    assert lookup_error("E03-DNS")["code"] == "E03-DNS"
    assert lookup_error("E03-UNKNOWN")["code"] == "E03"   # 前缀回退
    assert lookup_error("E00")["group"] == "输入错误"
    assert lookup_error("EXX") is None


def test_all_codes_deep_copy():
    """all_codes 返回深拷贝行——调用方改 dict 不污染注册表"""
    items = all_codes()
    items[0]["label"] = "被篡改了"
    assert ERROR_TABLE[0]["label"] != "被篡改了"
