// axios 统一出口：所有 HTTP 请求经此实例发出。
// baseURL 留空走相对路径 /api/*，由 vite 代理转发到后端 8000（见 vite.config.js）。
// 后续若加统一错误码拦截、鉴权头，都只改这一个文件，业务调用方不动。
import axios from 'axios'
import type { AxiosInstance } from 'axios'

const request: AxiosInstance = axios.create({
  timeout: 15000, // 单请求 15s 上限：防网络抖动时 UI 永久挂起
})

export default request
