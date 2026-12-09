/**
 * Vitest 里替身：`android.content.Intent` 只在安卓运行时存在，
 * Node 下加载 `platform/android-saf.uts` 会直接失败。这层只做类型与常量占位，
 * 具体行为由测试自身的 uni mock 决定。
 */
const Intent = {
  ACTION_OPEN_DOCUMENT: 'android.intent.action.OPEN_DOCUMENT',
  ACTION_GET_CONTENT: 'android.intent.action.GET_CONTENT',
  ACTION_VIEW: 'android.intent.action.VIEW',
  CATEGORY_OPENABLE: 'android.intent.category.OPENABLE'
}

export default Intent
