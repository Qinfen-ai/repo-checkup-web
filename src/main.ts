// 应用入口（TS 版）。业务分层结构（依赖方向自上而下，禁止反向引用）：
//   types/       契约类型层：与后端接口契约 3.7 一一对应的 TS interface
//   api/         接口层：封装 HTTP（axios），返回已脱壳的强类型数据
//   store/       Pinia 数据容器：只放"共享数据"与状态读写，不含请求/定时器逻辑
//   composables/  Hooks：业务函数逻辑（轮询、健康检查等），操作 store 数据
//   components/  展示组件：template → script → style 顺序，只渲染不请求
// Element Plus / ECharts 按排期 D2 12-18h（报告页阶段）再引入
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import './styles/common.css'

const app = createApp(App)
app.use(createPinia()) // 先装 pinia 再挂载，组件里 useXxxStore() 才可用
app.mount('#app')
