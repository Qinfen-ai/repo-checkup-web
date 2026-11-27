"""AI 建议模块（R11 加分项，排期 D2 18-20h / 技术方案骨架五）

设计要点（对应需求说明书 R11 + 难点 D4）：
  ① 只喂"扫描结果摘要"不喂全量代码（上下文控制 + 不把克隆内容整包发给 LLM）；
  ② 输出 JSON 约定（summary + adviceList[]），解析失败重试 1 次再失败就整体降级；
  ③ key 从环境变量 AI_API_KEY 读取（R14：绝不硬编码、绝不入库）；
  ④ 429 限流指数退避（5s、10s 两次），额度耗尽(403)/key 无效(401) 直接降级——
     降级永远只是"没有 AI 卡片"，绝不影响主报告（需求说明书 R11 验收标准）。

2026-11-27 实测背景：用户 qwen 免费层 qwen-max/plus/flash/long 额度耗尽（403），
故模型名改由环境变量 AI_MODEL_NAME 指定，未配置即降级为无 AI 卡片。

"""

import json
import os
import re
import time

import requests

# ===== 配置（key 敏感信息只在环境变量，本文件零硬编码）=====
DASHSCOPE_URL = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text-generation/generation"
LLM_MODEL = os.environ.get("AI_MODEL_NAME")  # 免费层唯一可能可用：turbo
LLM_TIMEOUT_SEC = 30
RETRY_429_DELAYS = [5, 10]  # 限流退避：5s、10s（指数级）


class AiUnavailable(Exception):
    """AI 不可用（额度/限流/key/解析失败）——main.py 捕获后 report.aiAdvice 置降级占位。"""


def _api_key() -> str:
    """读环境变量 key；缺失时直接判不可用（不报错给用户，安静降级）。"""
    key = os.environ.get("AI_API_KEY")
    if not key:
        raise AiUnavailable("未配置 AI_API_KEY 环境变量")
    return key


def _call_llm(prompt: str) -> str:
    """调通义千问（DashScope 原生协议），返回模型文本。429 退避重试；401/403 判额度/key 问题。"""
    key = _api_key()
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    payload = {
        "model": LLM_MODEL,
        "input": {"messages": [{"role": "user", "content": prompt}]},
        "parameters": {"max_tokens": 600, "result_format": "message", "temperature": 0.3},
    }
    delays = list(RETRY_429_DELAYS)
    while True:
        try:
            resp = requests.post(DASHSCOPE_URL, headers=headers,
                                 json=payload, timeout=LLM_TIMEOUT_SEC)
        except requests.RequestException as e:
            raise AiUnavailable(f"AI 网络请求失败：{e}") from e
        if resp.status_code == 200:
            content = resp.json()["output"]["choices"][0]["message"]["content"]
            return content
        if resp.status_code == 429 and delays:
            wait = delays.pop(0)  # 限流退避：等 5s / 10s 再试（免费层限流通常短时自愈）
            time.sleep(wait)
            continue
        if resp.status_code == 401:
            raise AiUnavailable("AI key 无效或已过期")
        if resp.status_code == 403:
            raise AiUnavailable(f"AI 额度不足（模型 {LLM_MODEL} 免费额度耗尽）")
        raise AiUnavailable(f"AI 服务返回异常状态 {resp.status_code}")


def _extract_json(text: str) -> dict:
    """从模型输出中提取 JSON（容忍 ```json 包裹与前后杂讯——LLM 输出不稳定的第一道防线）。"""
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        raise AiUnavailable("AI 输出中未找到 JSON")
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise AiUnavailable(f"AI 输出 JSON 解析失败：{e}") from e


def build_prompt(report: dict) -> str:
    """构造提示词：只喂"结果摘要"（四维得分 + 风险 Top 8 + 完整度信号 + README 首段）。

    约定输出 JSON：{"summary": "一段结论", "adviceList": ["建议1", "建议2", ...]}。
    """
    dims = report.get("dimensions") or []
    dim_text = "；".join(f"{d['name']} {d['score']}/{d['max']}" for d in dims)
    findings = report.get("findings") or []
    top = findings[:8]  # Top8 足够 LLM 给出针对性建议（D4：控制上下文）
    # 字段名兼容：主链路 findings 来自 vars(Finding)（snake_case：rule_id/severity），
    # 单测/外部构造可能是 camelCase（ruleId）——两种键名都兼容，防御式取值。
    def _f(f: dict, snake: str, camel: str, default: object = "") -> object:
        return f.get(snake, f.get(camel, default))
    find_text = "\n".join(
        f"- [{_f(f, 'severity', 'severity')}] {_f(f, 'rule_id', 'ruleId')} "
        f"@ {_f(f, 'file', 'file')}:{_f(f, 'line', 'line', 0)}"
        for f in top
    ) or "（无风险命中）"
    comp = report.get("completeness") or {}
    comp_text = (f"README {'有' if comp.get('has_readme') else '无'}"
                 f"（质量{'好' if comp.get('readme_quality') else '差'}）、"
                 f"生态 {comp.get('ecosystem') or '未识别'}、"
                 f"启动脚本 {len(comp.get('start_scripts') or [])} 个")

    return (
        "你是资深开源组件引入评审专家。以下是某 Git 仓库的接入体检结果，"
        "请给出接入建议（只依据给定信息，不要编造）。\n\n"
        f"总分：{report.get('totalScore')}/100，结论：{report.get('verdict')}\n"
        f"四维得分：{dim_text}\n"
        f"完整度：{comp_text}\n"
        f"风险清单（前 8 条）：\n{find_text}\n\n"
        "请严格按以下 JSON 格式输出（不要输出任何 JSON 以外的内容）：\n"
        '{"summary": "50字内的总体结论", "adviceList": ["具体建议1", "具体建议2", "具体建议3"]}'
    )


def advise(report: dict) -> dict:
    """主入口：体检报告 → AI 建议 dict（写进 report.aiAdvice）。

    失败策略（双层降级）：_call_llm 失败 → 抛 AiUnavailable；
    JSON 提取失败 → 重试一次完整调用，再失败 → AiUnavailable。
    main.py 捕获后置降级占位（见 run_scan 的 advising 阶段）。
    """
    prompt = build_prompt(report)
    last_err: Exception | None = None
    for attempt in (1, 2):  # 解析失败重试 1 次（新的模型输出可能修正格式问题）
        try:
            text = _call_llm(prompt)
            data = _extract_json(text)
            # 契约校验：必须含 summary 与 adviceList
            if not isinstance(data.get("summary"), str) or not isinstance(data.get("adviceList"), list):
                raise AiUnavailable("AI 输出缺少 summary/adviceList 字段")
            return {
                "summary": data["summary"],
                "adviceList": [str(a) for a in data["adviceList"]][:6],  # 上限 6 条防灌水
                "model": LLM_MODEL,
            }
        except AiUnavailable as e:
            last_err = e
            continue
    raise AiUnavailable(f"AI 建议生成失败（已重试）：{last_err}")
