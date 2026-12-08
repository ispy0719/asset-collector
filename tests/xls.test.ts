import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { decodeRk, parseXls, readOleStream } from '../asset-collector/core/xls.uts'

const fixture = (name: string): Uint8Array =>
  new Uint8Array(readFileSync(join(__dirname, 'fixtures', 'sheets', name)))

describe('decodeRk', () => {
  it('解出 30 位整数', () => {
    // 3 的编码是 (3 << 2) | 0x02
    expect(decodeRk((3 << 2) | 0x02)).toBe(3)
  })

  it('解出负数整数', () => {
    const encoded = ((-7 << 2) | 0x02) >>> 0
    expect(decodeRk(encoded)).toBe(-7)
  })

  it('带 /100 标志时除以 100', () => {
    const encoded = ((120050 << 2) | 0x03) >>> 0
    expect(decodeRk(encoded)).toBe(1200.5)
  })

  it('解出浮点编码（double 高 30 位）', () => {
    // RK 存的是 double 高 32 位去掉低 2 位，低 32 位尾数为 0。
    // 用 Node 算出 1200.5 的高位再回填，验证浮点分支而不是整数分支。
    const scratch = Buffer.alloc(8)
    scratch.writeDoubleLE(1200.5)
    const high = (scratch.readUInt32LE(4) & 0xfffffffc) >>> 0
    expect(decodeRk(high)).toBe(1200.5)
  })

  it('浮点编码的负数也对', () => {
    const scratch = Buffer.alloc(8)
    scratch.writeDoubleLE(-0.25)
    const high = (scratch.readUInt32LE(4) & 0xfffffffc) >>> 0
    expect(decodeRk(high)).toBe(-0.25)
  })
})

describe('readOleStream', () => {
  it('取出小文件里的 Workbook 流（走 miniFAT）', () => {
    const stream = readOleStream(fixture('ledger.xls'), 'Workbook')
    expect(stream).not.toBeNull()
    expect(stream!.length).toBeGreaterThan(0)
  })

  it('取出大文件里的 Workbook 流（走常规 FAT）', () => {
    const stream = readOleStream(fixture('big.xls'), 'Workbook')
    expect(stream).not.toBeNull()
    expect(stream!.length).toBeGreaterThan(4096)
  })

  it('不存在的流返回 null', () => {
    expect(readOleStream(fixture('ledger.xls'), 'Nope')).toBeNull()
  })

  it('不是 OLE2 文件时明确报错', () => {
    expect(() => readOleStream(new Uint8Array(600), 'Workbook')).toThrow(/OLE2/)
  })
})

describe('parseXls', () => {
  it('读出表头与数据行', () => {
    const table = parseXls(fixture('mixed.xls'))
    expect(table.headers).toEqual(['名称', '数量', '金额', '日期', '在用', '备注'])
    expect(table.rows).toHaveLength(3)
    expect(table.rows[0][0]).toBe('办公桌')
  })

  it('数字保持原样，不出现浮点尾巴', () => {
    const table = parseXls(fixture('mixed.xls'))
    expect(table.rows[0][1]).toBe('3')
    expect(table.rows[0][2]).toBe('1200.5')
    expect(table.rows[2][2]).toBe('-99.25')
  })

  it('日期单元格转成 YYYY-MM-DD', () => {
    const table = parseXls(fixture('mixed.xls'))
    expect(table.rows[0][3]).toBe('2024-03-15')
    expect(table.rows[1][3]).toBe('2023-12-31')
    expect(table.rows[2][3]).toBe('1999-01-01')
  })

  it('布尔转成 TRUE / FALSE', () => {
    const table = parseXls(fixture('mixed.xls'))
    expect(table.rows[0][4]).toBe('TRUE')
    expect(table.rows[1][4]).toBe('FALSE')
  })

  it('保留逗号、引号与换行', () => {
    const table = parseXls(fixture('mixed.xls'))
    expect(table.rows[0][5]).toBe('含逗号,和"引号"')
    expect(table.rows[2][5]).toBe('第一行\n第二行')
  })

  it('空字符串单元格读成空串，不丢列', () => {
    const table = parseXls(fixture('mixed.xls'))
    expect(table.rows[1][5]).toBe('')
    expect(table.rows[1]).toHaveLength(6)
  })

  it('读出 23 列台账，空编号与重复编号都保留', () => {
    const table = parseXls(fixture('ledger.xls'))
    expect(table.headers).toHaveLength(23)
    expect(table.headers[4]).toBe('财政编号')
    expect(table.rows).toHaveLength(3)
    expect(table.rows[0][4]).toBe('3101010001')
    expect(table.rows[1][4]).toBe('')
    expect(table.rows[2][4]).toBe('3101010001')
    expect(table.rows[0][11]).toBe('2020-06-01')
  })

  it('读出超过 4096 字节的大表', () => {
    const table = parseXls(fixture('big.xls'))
    expect(table.headers).toHaveLength(23)
    expect(table.rows).toHaveLength(120)
    expect(table.rows[0][4]).toBe('31010100011')
    expect(table.rows[1][4]).toBe('')
    expect(table.rows[0][11]).toBe('2020-06-01')
  })

  it('不是 xls 时明确报错', () => {
    expect(() => parseXls(new Uint8Array([1, 2, 3, 4]))).toThrow()
  })

  it('共享字符串表跨 CONTINUE 记录也能正确解码', () => {
    // continue.xls 的 SST 有 8221 字节 + 2 条 CONTINUE，正好覆盖跨段重读编码标志的分支
    const table = parseXls(fixture('continue.xls'))
    expect(table.headers).toEqual(['编号', '名称'])
    expect(table.rows).toHaveLength(400)
    expect(table.rows[0][0]).toBe('C0001')
    expect(table.rows[0][1]).toBe('资产名称第1号，含中文与数字7')
    expect(table.rows[399][0]).toBe('C0400')
    expect(table.rows[399][1]).toBe('资产名称第400号，含中文与数字2800')
  })

  it('xlsx 当成 xls 读时明确报错', () => {
    const xlsx = fixture('ledger.xlsx')
    expect(() => parseXls(xlsx)).toThrow()
  })
})
