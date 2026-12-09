/**
 * Vitest 里替身：`android.util.Log` 只在安卓运行时存在，
 * Node 下加载 `platform/dlog.uts` 会直接失败（Failed to load url android.util.Log），
 * 连带把引用它的 core 模块测试全部拖垮。这里给个空实现，测试只关心逻辑输出。
 */
const Log = {
  d(_tag: string, _message: string): number {
    return 0
  },
  i(_tag: string, _message: string): number {
    return 0
  },
  w(_tag: string, _message: string): number {
    return 0
  },
  e(_tag: string, _message: string): number {
    return 0
  }
}

export default Log
