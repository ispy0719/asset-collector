import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { listEntries, readEntry, readEntryText } from '../asset-collector/core/zip-read.uts'

const fixture = (name: string): Uint8Array =>
  new Uint8Array(readFileSync(join(__dirname, 'fixtures', 'sheets', name)))

describe('listEntries', () => {
  it('列出中央目录里的所有条目', () => {
    const names = listEntries(fixture('sample.zip')).map(entry => entry.name)
    expect(names).toEqual(['stored.txt', 'deflated.txt', 'nested/dir/file.txt'])
  })

  it('记录每条的压缩方式', () => {
    const entries = listEntries(fixture('sample.zip'))
    const stored = entries.find(entry => entry.name === 'stored.txt')
    const deflated = entries.find(entry => entry.name === 'deflated.txt')
    expect(stored?.method).toBe(0)
    expect(deflated?.method).toBe(8)
  })

  it('不是 ZIP 时明确报错', () => {
    expect(() => listEntries(new Uint8Array([1, 2, 3, 4, 5]))).toThrow(/中央目录/)
  })
})

describe('readEntry', () => {
  it('读出不压缩的条目', () => {
    const text = readEntryText(fixture('sample.zip'), 'stored.txt')
    expect(text).toBe('原样存储')
  })

  it('读出 deflate 压缩的条目', () => {
    const text = readEntryText(fixture('sample.zip'), 'deflated.txt')
    expect(text).toBe('压缩条目'.repeat(500))
  })

  it('支持带子目录的条目名', () => {
    expect(readEntryText(fixture('sample.zip'), 'nested/dir/file.txt')).toBe('abc')
  })

  it('条目不存在返回 null', () => {
    expect(readEntry(fixture('sample.zip'), 'missing.txt')).toBeNull()
  })

  it('能从真实 xlsx 里取出 workbook.xml', () => {
    const text = readEntryText(fixture('ledger.xlsx'), 'xl/workbook.xml')
    expect(text).not.toBeNull()
    expect(text).toContain('<workbook')
  })
})
