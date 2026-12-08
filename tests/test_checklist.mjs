/**
 * 用 jsdom 真实执行打印核对表里的脚本，验证勾选、筛选、统计都能用。
 *
 *   node tests/test_checklist.mjs out/labels/打印核对表.html
 */
import fs from 'node:fs'
import assert from 'node:assert/strict'
import { JSDOM } from 'jsdom'

const file = process.argv[2] || 'out/labels/打印核对表.html'
if (!fs.existsSync(file)) {
  console.error(`找不到 ${file}`)
  process.exit(2)
}

const html = fs.readFileSync(file, 'utf8')
const dom = new JSDOM(html, { runScripts: 'dangerously', url: 'http://localhost/', pretendToBeVisual: true })
const { document, localStorage } = dom.window

const rows = () => document.querySelectorAll('#rows tr')
const num = id => Number(document.getElementById(id).textContent.replace('%', ''))
const fire = (element, type) => element.dispatchEvent(new dom.window.Event(type, { bubbles: true }))

const total = Number(document.querySelectorAll('#rows tr').length ? 0 : 0)
const expected = JSON.parse(html.match(/const DATA = (\[.*?\]);/s)[1]).length

assert.equal(rows().length, expected, '表格行数应等于标签总数')
assert.equal(num('done'), 0, '初始应为 0 张已打印')
assert.equal(num('todo'), expected, '初始未打印数应等于总数')

// 勾选第一张
const first = rows()[0].querySelector('input[type=checkbox]')
first.checked = true
fire(first, 'change')
assert.equal(num('done'), 1, '勾选后已打印应为 1')
assert.ok(rows()[0].classList.contains('done'), '勾选行应加到 done 样式')
assert.equal(rows()[0].querySelector('.pill').textContent, '已打印', '状态文字应变为已打印')
assert.ok(localStorage.getItem(localStorage.key(0)).includes('"1":1'), '勾选应写入 localStorage')

// 只看未打印
fire(document.getElementById('f-todo'), 'click')
assert.equal(rows().length, expected - 1, '只看未打印应少一行')

// 搜索定位
const q = document.getElementById('q')
const target = JSON.parse(html.match(/const DATA = (\[.*?\]);/s)[1])[5]
q.value = target.c
fire(q, 'input')
assert.equal(rows().length, 1, '按编号搜索应只剩一行')
assert.equal(rows()[0].dataset.seq, String(target.s), '搜索结果应是目标序号')

// 全部标为已打印（当前筛选是 未打印 + 搜索命中的那一条）
const before = num('done')
fire(document.getElementById('mark-visible'), 'click')
assert.equal(num('done'), before + 1, '批量标记应只影响当前可见行')

// 回到全部，确认勾选仍未丢失
q.value = ''
fire(q, 'input')
fire(document.getElementById('f-all'), 'click')
assert.equal(rows().length, expected)
assert.equal(num('done'), 2)

console.log(`核对表功能正常：总数 ${expected}，可勾选、可筛选、可搜索、可批量标记、可持久化`)
