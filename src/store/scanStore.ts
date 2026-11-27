// Pinia 数据容器（TS 版）——"数据放 store"的落点：
// 本文件只存"共享数据"与状态读写动作，不发请求、不定时器（那些在 useScanFlow）。
// 组件分工：ScanFormCard 经 hook 间接写；TaskProgressCard / ScanReportCard 只读。
//
// 2026-11-27 用户需求③修正：复看与拉取进度彻底隔离——
//   task = 正在进行/刚完成的"本轮体检"任务包（轮询唯一数据源）
//   viewingTask = 历史复看的落盘任务包（独立字段，点复看不再覆盖 task）
// 报告卡显示优先级：本轮任务有报告 → 显示本轮；否则有 viewingTask → 显示复看。
import { defineStore } from 'pinia'
import type { ErrorCodeItem, ErrorPayload, Report, TaskPackage, UpdateCheckResult } from '@/types/scan'

export const useScanStore = defineStore('scan', {
  state: () => ({
    /** 输入框绑定值（默认演示仓库；v-model 直绑） */
    url: 'https://github.com/octocat/Hello-World',
    /** 扫描模式：'github' 正式链路（API-1 克隆）| 'local' dev 本地直扫（API /api/scan-local） */
    mode: 'github' as 'github' | 'local',
    /** 本地直扫目录输入值（dev 模式用） */
    localDir: '',
    /** 本轮体检的任务包（API-2 轮询唯一数据源；复看绝不写入此字段） */
    task: null as TaskPackage | null,
    /** 历史复看的任务包（加3：独立字段，与本轮任务互不干扰） */
    viewingTask: null as TaskPackage | null,
    /** 轮询中标记：控制"开始体检"按钮禁用 */
    isPolling: false,
    /** 本轮任务已用时（秒，整数）：前端本地秒级计时器驱动，每秒跳动；
     * null = 未在计时（无任务/瞬间失败）。定时器本体在 useScanFlow（store 不定时器）。 */
    elapsedSec: null as number | null,
    /** 轮询定时器句柄（setInterval 返回值类型跨平台，用 ReturnType 归一） */
    _timer: null as ReturnType<typeof setInterval> | null,
    /** 加4：上游更新检查结果（API-4 返回；null = 尚未检查/已清空） */
    updateCheck: null as UpdateCheckResult | null,
    /** 加4：检查中标记（控制"检查上游更新"按钮禁用防重复点击） */
    updateChecking: false,
    /** 错误码对照表（后端 /api/error-codes 拉取；后端 errcodes 注册表唯一源，前端不自建表）。
     *  空数组 = 未拉取或拉取失败（失败态卡片码表区显示降级提示） */
    errorCodes: [] as ErrorCodeItem[],
  }),

  getters: {
    /** 报告包（报告卡渲染源）：优先本轮任务 → 退到复看任务（需求③隔离语义） */
    report: (s): Report | null => s.viewingTask?.report ?? s.task?.report ?? null,
    /** 错误包：仅本轮任务的失败态（复看是 done 数据，不参与） */
    error: (s): ErrorPayload | null => s.task?.error ?? null,
    /** 进度百分比 0-100：仅本轮任务（进度条与复看无关） */
    progressPercent: (s): number => s.task?.progress ?? 0,
    /** 当前报告是否来自历史复看（报告卡据此显示"复看中"提示条与退出按钮） */
    isViewingHistory: (s): boolean => s.viewingTask !== null,
    /** 加2/加4：当前展示中报告所属任务 id（导出与检查更新的目标）——
     *  与报告 getter 同源：本轮有报告用本轮任务，否则用复看任务 */
    currentTaskId: (s): string | null =>
      s.viewingTask?.taskId ?? s.task?.taskId ?? null,
  },

  actions: {
    /** 【数据动作】写入/刷新本轮任务包（轮询到新数据、乐观更新都走这里；不影响复看态） */
    setTask(task: TaskPackage): void {
      this.task = task
    },

    /** 【数据动作】复看历史报告（加3）：写入独立的 viewingTask 字段。
     * 需求③修正：不再覆盖 task/不停止轮询——拉取中的任务照常推进，复看只是"另开一个窗口看旧报告"。
     * 加4 顺带：切换目标报告后旧的上游检查结果失效，一并清空。 */
    viewHistoryTask(task: TaskPackage): void {
      this.viewingTask = task
      this.updateCheck = null
    },

    /** 【数据动作】退出复看（只清 viewingTask，本轮任务不动） */
    exitHistoryView(): void {
      this.viewingTask = null
    },

    /** 【数据动作】置失败态（API-1 请求失败/轮询中断时构造 failed 任务包；只写本轮字段） */
    failTask(error: ErrorPayload, taskId = ''): void {
      this.task = {
        taskId,
        status: 'failed',
        stage: '',
        progress: 0,
        message: '任务失败',
        report: null,
        error,
      }
    },

    /** 【数据动作】写入本轮已用时秒数（useScanFlow 的秒级计时器每秒写；null=停止展示） */
    setElapsed(sec: number | null): void {
      this.elapsedSec = sec
    },

    /** 【数据动作】写入上游更新检查结果（加4：useUpdateCheck 驱动；null = 清空） */
    setUpdateCheck(result: UpdateCheckResult | null): void {
      this.updateCheck = result
    },

    /** 【数据动作】写入错误码对照表（useErrorCodes hook 拉取后写入；全局静态数据，任务重置不清） */
    setErrorCodes(items: ErrorCodeItem[]): void {
      this.errorCodes = items
    },

    /** 【数据动作】置检查中标记（加4：按钮防重复点击） */
    setUpdateChecking(flag: boolean): void {
      this.updateChecking = flag
    },

    /** 【数据动作】登记轮询定时器（useScanFlow 创建后存这里，便于停表） */
    setTimer(id: ReturnType<typeof setInterval>): void {
      this._timer = id
    },

    /** 【数据动作】停止轮询：清定时器 + 复位按钮态（终态/中断都会调用） */
    stopPolling(): void {
      if (this._timer) {
        clearInterval(this._timer)
        this._timer = null
      }
      this.isPolling = false
    },

    /** 【数据动作】整卡重置：停表 + 清本轮任务与复看 + 复位计时与检查更新（连续测试不同仓库用） */
    resetTask(): void {
      this.stopPolling()
      this.task = null
      this.viewingTask = null
      this.elapsedSec = null
      this.updateCheck = null
    },
  },
})
