/// <reference types="vite/client" />

// .vue 单文件组件的类型垫片：让 TS 把 import X from '*.vue' 识别为 Vue 组件
declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<object, object, unknown>
  export default component
}
