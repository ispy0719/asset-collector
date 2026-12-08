#!/usr/bin/env node
/**
 * 本机可做的静态检查：
 * 1. 所有 .uts 作为 TypeScript 能否被 esbuild 解析；
 * 2. 所有 .uvue 的 <script> 块能否被解析，<view> 标签是否配对；
 * 3. pages.json 路由文件是否存在。
 *
 * 这不能替代 HBuilderX 编译，但能挡住低级语法错误和漏建页面。
 */
import { readdirSync, existsSync, readFileSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { transformSync } from 'esbuild'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const project = join(root, 'asset-collector')

// HBuilderX 本地打包会在 unpackage/dist/build/.uvue/ 下生成中间产物，
// 那些 .uvue 是编译输出（没有 <script> 块），不能当源码检查；node_modules / out 同理。
const SKIP_DIRS = new Set(['node_modules', 'unpackage', 'out', 'dist', '.git', '.venv'])

function collect(dir, ext, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name)
    if (entry.isDirectory()) {
      if (SKIP_DIRS.has(entry.name) || entry.name.startsWith('.')) continue
      collect(path, ext, out)
    } else if (path.endsWith(ext)) out.push(path)
  }
  return out
}

let failures = 0
const fail = message => {
  failures += 1
  console.log('FAIL ' + message)
}

/**
 * UTS → Kotlin 的禁用写法。
 *
 * 这些在 TypeScript 里完全合法，esbuild 也不会报错，只有 HBuilderX 真的翻译成
 * Kotlin / ArkTS 时才炸，而且报错位置在几百行外的生成文件里。这一轮为了把
 * `:uniappx:compileReleaseKotlin` 的错误从 61 条清到 0 条，逐个踩过一遍，
 * 这里把它们设成守门规则，避免以后又写回去。
 *
 * 只检查代码行：注释里提到这些写法是说明文档，不该误报。
 */
const BANNED = [
  { pattern: /[=!]==\s*undefined\b/, why: 'Kotlin 没有 undefined 符号，用 == null / != null' },
  { pattern: /:\s*unknown\b/, why: 'unknown 会被翻成 Kotlin 星投影 *，写 any' },
  { pattern: /\bObject\.keys\s*\(/, why: 'Kotlin 后端没有 Object.keys，按已知列枚举' },
  // core/chars.uts 就是这个缺陷的收口层，它是唯一允许直接调原生字符 API 的地方。
  { pattern: /\.charCodeAt\s*\(/, why: 'charCodeAt 返回可空，用 core/chars.uts 的 charCode', except: ['chars.uts'] },
  { pattern: /\.fromCodePoint\s*\(/, why: 'Kotlin 后端没有 fromCodePoint，用 core/chars.uts', except: ['chars.uts'] },
  { pattern: /\.startsWith\s*\([^)]*,/, why: '双参 startsWith 不存在，先 substring 再比' },
  { pattern: /new Uint8Array\([^)]*\)\.set\s*\(/, why: 'Uint8Array.set(subarray) 不存在，逐字节或整体拷贝' }
]

function codeLines(source) {
  const lines = source.split(/\r?\n/)
  const kept = []
  let inBlock = false
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]
    const trimmed = line.trim()
    if (inBlock) {
      if (trimmed.includes('*/')) inBlock = false
      continue
    }
    if (trimmed.startsWith('/*')) {
      if (!trimmed.includes('*/')) inBlock = true
      continue
    }
    if (trimmed.startsWith('//') || trimmed.startsWith('*')) continue
    kept.push({ number: i + 1, text: line })
  }
  return kept
}

function checkBanned(file, source) {
  for (const { number, text } of codeLines(source)) {
    for (const rule of BANNED) {
      if (rule.except && rule.except.some(name => file.endsWith(name))) continue
      if (rule.pattern.test(text)) {
        fail(file + ':' + number + ' 禁用写法「' + text.trim() + '」——' + rule.why)
      }
    }
  }
}

const utsFiles = collect(project, '.uts')
for (const file of utsFiles) {
  const source = readFileSync(file, 'utf8')
  try {
    transformSync(source, { loader: 'ts' })
  } catch (error) {
    fail(file + '\n' + error.message.split('\n').slice(0, 5).join('\n'))
  }
  checkBanned(file, source)
}

const uvueFiles = collect(project, '.uvue')
for (const file of uvueFiles) {
  const source = readFileSync(file, 'utf8')
  const script = source.match(/<script[^>]*>([\s\S]*?)<\/script>/)
  if (!script) {
    fail(file + '：缺少 <script> 块')
    continue
  }
  try {
    transformSync(script[1], { loader: 'ts' })
  } catch (error) {
    fail(file + '\n' + error.message.split('\n').slice(0, 5).join('\n'))
    continue
  }
  checkBanned(file, script[1])
  const template = (source.match(/<template>([\s\S]*)<\/template>/) || [])[1] || ''
  const open = (template.match(/<view[\s>]/g) || []).length
  const close = (template.match(/<\/view>/g) || []).length
  if (open !== close) fail(file + '：<view> 标签不配对 ' + open + '/' + close)
}

const pagesJson = join(project, 'pages.json')
if (!existsSync(pagesJson)) {
  fail('缺少 pages.json')
} else {
  const pages = JSON.parse(readFileSync(pagesJson, 'utf8')).pages || []
  for (const page of pages) {
    const file = join(project, page.path + '.uvue')
    if (!existsSync(file)) fail('pages.json 声明的页面不存在：' + page.path)
  }
}

console.log('---')
console.log(
  'checked ' + utsFiles.length + ' .uts, ' + uvueFiles.length + ' .uvue, failures: ' + failures
)
process.exit(failures === 0 ? 0 : 1)
