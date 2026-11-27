// 阶段文案 + 计时格式化 + 码表查询纯函数（纯常量与纯函数层）。
// 与后端 fetcher 的 stage 值保持同步（契约同步点）。
//
// 2026-11-27 用户决策：错误码表 ERROR_TABLE 已删——后端 errcodes 注册表是唯一事实源，
// 前端经 GET /api/error-codes 拉取（useErrorCodes hook 写 store.errorCodes），不再自建静态表；
// 本文件只保留与后端无重复的纯函数（阶段文案/计时格式化/码表查询逻辑）。

/** 阶段英文标识 → 中文文案（需求④：进度提醒全部中文，去掉括号原文） */
export const STAGE_TEXT: Record<string, string> = {
  '': '排队中',
  fetching: '正在拉取仓库代码',
  scanning: '正在执行风险检测',
  scoring: '正在计算接入评分',
  advising: '正在生成 AI 建议',
  done: '体检完成',
}

/** 把任务 status+stage 翻译成人话（一行摘要，进度卡直接渲染） */
export function stageText(stage: string): string {
  return STAGE_TEXT[stage] ?? stage
}

/** 计时格式化（需求④：秒级旁挂，过 60 秒用"x 分 x 秒"） */
export function fmtElapsed(seconds: number): string {
  const s = Math.floor(seconds)
  if (s < 60) return `${s} 秒`
  return `${Math.floor(s / 60)} 分 ${s % 60} 秒`
}

/** 在给定码表里查错误码元数据（表数据来自后端 API，本函数只做查询逻辑）：
 *  支持子码精确匹配（E03-DNS）与裸码前缀回退（E03-UNKNOWN → E03 行） */
export function lookupErrorIn(table: { code: string }[], code: string) {
  return (
    table.find((e) => e.code === code)
    ?? table.find((e) => e.code === code.split('-')[0])
  )
}
