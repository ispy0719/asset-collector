#!/usr/bin/env node
/**
 * 用独立解码器 jsQR 回读生成的二维码图片，验证“真的能扫出来”。
 *
 * 用法：
 *   node tools/verify_qr.mjs <标签输出目录>
 *
 * 会读取目录下的 标签清单.csv，逐张解码 qr/*.png，
 * 把解码结果与二维码内容比对，报告失败项。
 */
import fs from 'node:fs'
import path from 'node:path'
import { PNG } from 'pngjs'
import jsQR from 'jsqr'

const dir = process.argv[2]
if (!dir) {
  console.error('用法：node tools/verify_qr.mjs <标签输出目录>')
  process.exit(2)
}

const manifestPath = path.join(dir, '标签清单.csv')
if (!fs.existsSync(manifestPath)) {
  console.error(`找不到 ${manifestPath}`)
  process.exit(2)
}

/** 解析带 BOM 的最简 CSV（清单里没有逗号转义，字段都是编号与文件名）。 */
function parseCsvLine(line) {
  return line.replace(/^\uFEFF/, '').split(',')
}

const lines = fs.readFileSync(manifestPath, 'utf8').split(/\r?\n/).filter(Boolean)
const header = parseCsvLine(lines[0])
const codeIndex = header.indexOf('二维码内容')
const fileIndex = header.indexOf('图片文件名')
const rowIndex = header.indexOf('导入行号')
if (codeIndex < 0 || fileIndex < 0) {
  console.error('标签清单.csv 缺少“二维码内容”或“图片文件名”列')
  process.exit(2)
}

let ok = 0
const failures = []
for (const line of lines.slice(1)) {
  const cells = parseCsvLine(line)
  const expected = cells[codeIndex]
  const file = cells[fileIndex]
  const row = rowIndex >= 0 ? cells[rowIndex] : '?'
  const filePath = path.join(dir, 'qr', file)
  if (!fs.existsSync(filePath)) {
    failures.push({ row, expected, actual: '(文件缺失)', file })
    continue
  }
  const png = PNG.sync.read(fs.readFileSync(filePath))
  const result = jsQR(new Uint8ClampedArray(png.data), png.width, png.height)
  const actual = result ? result.data : '(解码失败)'
  if (actual === expected) {
    ok += 1
  } else {
    failures.push({ row, expected, actual, file })
  }
}

console.log(`解码成功：${ok} / ${lines.length - 1}`)
if (failures.length) {
  console.log(`失败：${failures.length}`)
  for (const item of failures.slice(0, 10)) {
    console.log(`  行${item.row} 期望 ${item.expected} 实际 ${item.actual} (${item.file})`)
  }
  process.exit(1)
}
console.log('全部二维码内容与清单一致')
