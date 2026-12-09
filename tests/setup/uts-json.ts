/**
 * UTSJSONObject 在 Node 下的替身。
 *
 * 安卓侧 `JSON.parse(text) as UTSJSONObject` 拿到的是 Kotlin 的 UTSJSONObject，
 * 读字段要走 `getString/getNumber/getArray/getJSON`；换成 Node 的普通对象后这些方法
 * 根本不存在（`root.getNumber is not a function`），session / importer 的测试全部跑不了。
 *
 * 做法：包一层 `JSON.parse`，把解析结果递归补上这几个方法（用 defineProperty 设成
 * 不可枚举，`toEqual` 与 `JSON.stringify` 的语义都不受影响）。
 * 这样测试跑的就是生产里同一段反序列化代码，而不是给它另写一套分支。
 */
type Bag = Record<string, unknown>

const METHODS = ['getString', 'getNumber', 'getBoolean', 'getArray', 'getJSON']

function attach(obj: Bag): Bag {
  const raw = obj as Record<string, unknown>

  Object.defineProperty(raw, 'getString', {
    value: (key: string): string | null => (typeof raw[key] === 'string' ? (raw[key] as string) : null),
    enumerable: false,
    configurable: true
  })
  Object.defineProperty(raw, 'getNumber', {
    value: (key: string): number | null => (typeof raw[key] === 'number' ? (raw[key] as number) : null),
    enumerable: false,
    configurable: true
  })
  Object.defineProperty(raw, 'getBoolean', {
    value: (key: string): boolean | null =>
      typeof raw[key] === 'boolean' ? (raw[key] as boolean) : null,
    enumerable: false,
    configurable: true
  })
  Object.defineProperty(raw, 'getArray', {
    value: (key: string): unknown[] | null => {
      const value = raw[key]
      return Array.isArray(value) ? (value.map(wrap) as unknown[]) : null
    },
    enumerable: false,
    configurable: true
  })
  Object.defineProperty(raw, 'getJSON', {
    value: (key: string): Bag | null => {
      const value = raw[key]
      if (value == null || typeof value !== 'object' || Array.isArray(value)) {
        return null
      }
      return wrap(value) as Bag
    },
    enumerable: false,
    configurable: true
  })

  for (const key of Object.keys(raw)) {
    raw[key] = wrap(raw[key])
  }
  return obj
}

function wrap(value: unknown): unknown {
  if (Array.isArray(value)) {
    return value.map((item) => wrap(item))
  }
  if (value != null && typeof value === 'object') {
    if (METHODS.some((name) => typeof (value as Bag)[name] === 'function')) {
      return value
    }
    return attach(value as Bag)
  }
  return value
}

const nativeParse = JSON.parse.bind(JSON)

JSON.parse = ((text: string, reviver?: (this: unknown, key: string, value: unknown) => unknown) => {
  return wrap(nativeParse(text, reviver))
}) as typeof JSON.parse
