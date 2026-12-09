import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import {
  extensionOf,
  isSupportedFile,
  locateHeaderRow,
  parseSheetFile,
  sniffFormat
} from '../asset-collector/core/sheet-import.uts'
import { buildImport } from '../asset-collector/core/importer.uts'
import type { CsvTable } from '../asset-collector/core/types.uts'

const fixture = (name: string): Uint8Array =>
  new Uint8Array(readFileSync(join(__dirname, 'fixtures', 'sheets', name)))

const REQUIRED_HEADERS: string[] = [
  '归属', '资产分类代码', '资产编号', '卡片编号', '财政编号', '二维码',
  '资产名称', '资产分类', '价值类型', '原值（单价）', '估值（单价）',
  '入账日期', '发票日期', '使用状况', '使用年限（月）', '使用部门',
  '管理部门', '存放地点', '数量', '计量单位', '规格型号', '备注', '待报'
]

function table(headers: string[], rows: string[][]): CsvTable {
  return { headers, rows }
}

describe('extensionOf', () => {
  it('取小写扩展名', () => {
    expect(extensionOf('/data/app/el2/base/资产清单.CSV')).toBe('csv')
    expect(extensionOf('C:\\Users\\me\\台账.xlsx')).toBe('xlsx')
    expect(extensionOf('no-extension')).toBe('')
    expect(extensionOf('.hidden')).toBe('')
  })
})

describe('sniffFormat', () => {
  it('按文件头认出 xlsx 与 xls', () => {
    expect(sniffFormat(fixture('ledger.xlsx'))).toBe('xlsx')
    expect(sniffFormat(fixture('ledger.xls'))).toBe('xls')
  })

  it('CSV 认不出来，返回空串', () => {
    const csv = new Uint8Array(Buffer.from('归属,资产编号\n1,2', 'utf8'))
    expect(sniffFormat(csv)).toBe('')
  })
})

describe('isSupportedFile', () => {
  it('内容能认出就允许，哪怕没有后缀', () => {
    expect(isSupportedFile(fixture('ledger.xlsx'), '/tmp/noext')).toBe(true)
  })

  it('纯文本按后缀放行', () => {
    const csv = new Uint8Array(Buffer.from('a,b', 'utf8'))
    expect(isSupportedFile(csv, '/tmp/a.csv')).toBe(true)
    expect(isSupportedFile(csv, '/tmp/a.txt')).toBe(true)
    expect(isSupportedFile(csv, '/tmp/a.pdf')).toBe(false)
  })

  it('没有后缀时按内容判断', () => {
    const csv = new Uint8Array(Buffer.from('归属,资产编号\n1,2', 'utf8'))
    expect(isSupportedFile(csv, '/tmp/7f3a2b')).toBe(true)
    const binary = new Uint8Array([0x00, 0x01, 0x02, 0x00, 0x03])
    expect(isSupportedFile(binary, '/tmp/7f3a2b')).toBe(false)
  })

  it('空文件不支持', () => {
    expect(isSupportedFile(new Uint8Array(0), '/tmp/a.csv')).toBe(false)
  })
})

describe('locateHeaderRow', () => {
  it('第 1 行就是表头时原样返回', () => {
    const source = table(REQUIRED_HEADERS, [['1', '2']])
    const located = locateHeaderRow(source)
    expect(located.headerRow).toBe(1)
    expect(located.table.headers).toEqual(REQUIRED_HEADERS)
    expect(located.table.rows).toHaveLength(1)
  })

  it('跳过顶部的标题行', () => {
    const source = table(['某单位 2026 年资产台账', '', '', ''], [
      ['制表人：张三', '', '', ''],
      REQUIRED_HEADERS,
      ['财政局', '311', '0001']
    ])
    const located = locateHeaderRow(source)
    expect(located.headerRow).toBe(3)
    expect(located.table.headers).toEqual(REQUIRED_HEADERS)
    expect(located.table.rows).toHaveLength(1)
    expect(located.table.rows[0][0]).toBe('财政局')
  })

  it('找不到像表头的行时保持原样，让后续报缺列', () => {
    const source = table(['甲乙丙'], [['1', '2', '3']])
    const located = locateHeaderRow(source)
    expect(located.headerRow).toBe(1)
    expect(located.table.headers).toEqual(['甲乙丙'])
  })

  it('表头带尾随空格也能识别（从别的系统导出的表头常有空格）', () => {
    const padded: string[] = REQUIRED_HEADERS.map(name => name + '  ')
    const source = table(padded, [['财政局', '311', '0001']])
    const located = locateHeaderRow(source)
    expect(located.headerRow).toBe(1)
    expect(located.table.headers).toEqual(REQUIRED_HEADERS)
  })

  it('标题行超过 30 行也能找到表头', () => {
    const lines: string[][] = []
    for (let i = 0; i < 60; i++) {
      lines.push(['说明文字 ' + i.toString()])
    }
    const source = table(lines[0], lines.slice(1).concat([REQUIRED_HEADERS, ['财政局']]))
    const located = locateHeaderRow(source)
    expect(located.table.headers).toEqual(REQUIRED_HEADERS)
    expect(located.table.rows).toHaveLength(1)
  })
})

describe('parseSheetFile', () => {
  it('解析 xlsx，并且能直接喂给 buildImport', () => {
    const result = parseSheetFile(fixture('ledger.xlsx'), '/tmp/ledger.xlsx')
    expect(result.format).toBe('xlsx')
    expect(result.headerRow).toBe(1)
    const summary = buildImport(result.table)
    expect(summary.totalRows).toBe(3)
    expect(summary.validCodes).toBe(2)
    expect(summary.duplicateGroups).toBe(1)
  })

  it('解析 xls，结果与 xlsx 一致', () => {
    const fromXlsx = parseSheetFile(fixture('ledger.xlsx'), '/tmp/a.xlsx')
    const fromXls = parseSheetFile(fixture('ledger.xls'), '/tmp/a.xls')
    expect(fromXls.format).toBe('xls')
    expect(fromXls.table.headers).toEqual(fromXlsx.table.headers)
    expect(fromXls.table.rows).toEqual(fromXlsx.table.rows)
  })

  it('解析 csv', () => {
    const csv = Buffer.from(
      REQUIRED_HEADERS.join(',') + '\n' + '财政局,311,0001,,,,办公桌,,,,,,,在用,,,,' + '\n',
      'utf8'
    )
    const result = parseSheetFile(new Uint8Array(csv), '/tmp/a.csv')
    expect(result.format).toBe('csv')
    expect(result.table.headers).toEqual(REQUIRED_HEADERS)
  })

  it('解析带 BOM 的 UTF-16LE CSV', () => {
    const body = REQUIRED_HEADERS.join(',') + '\n'
    const bytes = Buffer.concat([
      Buffer.from([0xff, 0xfe]),
      Buffer.from(body, 'utf16le')
    ])
    const result = parseSheetFile(new Uint8Array(bytes), '/tmp/a.csv')
    expect(result.format).toBe('csv')
    expect(result.table.headers[0]).toBe('归属')
  })

  it('长 UTF-16LE 文本跨过切块边界也不丢字', () => {
    // 解码器按 512 字符切块再 join，边界处最容易漏掉/重复一个字符。
    // 这里拼一条远超 512 字符的记录，逐字比对首尾与总长。
    const remark = '备注'.repeat(400)
    const body = REQUIRED_HEADERS.join(',') + '\n' + '财政局,311,0001,,,,办公桌,' + remark + '\n'
    const bytes = Buffer.concat([
      Buffer.from([0xff, 0xfe]),
      Buffer.from(body, 'utf16le')
    ])
    const result = parseSheetFile(new Uint8Array(bytes), '/tmp/a.csv')
    expect(result.table.headers).toEqual(REQUIRED_HEADERS)
    expect(result.table.rows).toHaveLength(1)
    expect(result.table.rows[0][6]).toBe('办公桌')
    expect(result.table.rows[0][7]).toBe(remark)
  })

  it('后缀是 xlsx 但内容不是时明确报错', () => {
    const bytes = new Uint8Array(Buffer.from('随便一段文本', 'utf8'))
    expect(() => parseSheetFile(bytes, '/tmp/fake.xlsx')).toThrow(/不是有效的 Excel/)
  })

  it('空文件直接提示', () => {
    expect(() => parseSheetFile(new Uint8Array(0), '/tmp/empty.csv')).toThrow(/空/)
  })

  it('表头在第 3 行时，异常行号跟着偏移，指回 Excel 里的真实行', () => {
    const result = parseSheetFile(fixture('ledger.xlsx'), '/tmp/a.xlsx')
    expect(result.headerRow).toBe(1)
    const summary = buildImport(result.table, result.headerRow)
    // 数据第 2 行（空编号）在 Excel 里是第 3 行
    const emptyAnomaly = summary.anomalies.find(item => item.kind === 'empty_code')
    expect(emptyAnomaly?.importRow).toBe(3)

    const offset = buildImport(result.table, 3)
    const shifted = offset.anomalies.find(item => item.kind === 'empty_code')
    expect(shifted?.importRow).toBe(5)
  })

  it('空工作表明确报错，而不是让下游报「缺少必需列」', () => {
    const yellow = Buffer.from('', 'utf8')
    expect(() => parseSheetFile(new Uint8Array(yellow), '/tmp/empty.csv')).toThrow(/空/)
  })

  it('22 列无二维码的原始台账能解析并直接导入，末列全空不截断表头', () => {
    const result = parseSheetFile(fixture('ledger-22col.xlsx'), '/tmp/ledger-22col.xlsx')
    expect(result.format).toBe('xlsx')
    expect(result.table.headers).toHaveLength(22)
    expect(result.table.headers).not.toContain('二维码')
    expect(result.table.headers[21]).toBe('待报')
    const summary = buildImport(result.table)
    expect(summary.totalRows).toBe(3)
    expect(summary.columns).toEqual(result.table.headers)

    const fromXls = parseSheetFile(fixture('ledger-22col.xls'), '/tmp/ledger-22col.xls')
    expect(fromXls.table.headers).toEqual(result.table.headers)
  })
})
