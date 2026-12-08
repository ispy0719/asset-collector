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

function collect(dir, ext, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name)
    if (entry.isDirectory()) collect(path, ext, out)
    else if (path.endsWith(ext)) out.push(path)
  }
  return out
}

let failures = 0
const fail = message => {
  failures += 1
  console.log('FAIL ' + message)
}

const utsFiles = collect(project, '.uts')
for (const file of utsFiles) {
  try {
    transformSync(readFileSync(file, 'utf8'), { loader: 'ts' })
  } catch (error) {
    fail(file + '\n' + error.message.split('\n').slice(0, 5).join('\n'))
  }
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
