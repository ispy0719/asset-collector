import { readFileSync } from 'node:fs'
import { beforeAll, describe, expect, it } from 'vitest'
import { parseCsv } from '../asset-collector/core/csv.uts'
import { buildImport, REQUIRED_COLUMNS } from '../asset-collector/core/importer.uts'
import type { ImportSummary } from '../asset-collector/core/importer.uts'

let summary: ImportSummary

/** 用完整 23 列表头造临时 CSV，只覆盖需要的字段。 */
function csvWith(rows: Record<string, string>[]): string {
  const quote = (value: string): string =>
    /[",\r\n]/.test(value) ? '"' + value.replace(/"/g, '""') + '"' : value
  const lines: string[] = [REQUIRED_COLUMNS.join(',')]
  for (const row of rows) {
    lines.push(REQUIRED_COLUMNS.map(column => quote(row[column] ?? '')).join(','))
  }
  return lines.join('\n')
}

beforeAll(() => {
  const text = readFileSync('tests/fixtures/assets-source.csv', 'utf8')
  summary = buildImport(parseCsv(text))
})

describe('required columns', () => {
  it('declares the 23 columns A through W in order', () => {
    expect(REQUIRED_COLUMNS).toHaveLength(23)
    expect(REQUIRED_COLUMNS[0]).toBe('归属')
    expect(REQUIRED_COLUMNS[4]).toBe('财政编号')
    expect(REQUIRED_COLUMNS[5]).toBe('二维码')
    expect(REQUIRED_COLUMNS[22]).toBe('待报')
  })
})

describe('buildImport', () => {
  it('counts rows, valid codes and empty codes', () => {
    expect(summary.totalRows).toBe(4)
    expect(summary.validCodes).toBe(3)
    expect(summary.emptyCodes).toBe(1)
  })

  it('numbers import rows from the source Excel header at row 1', () => {
    expect(summary.assets[0].importRow).toBe(2)
    expect(summary.assets[3].importRow).toBe(5)
  })

  it('keeps every row, including the empty-code row', () => {
    expect(summary.assets).toHaveLength(4)
    expect(summary.assets[1].code).toBe('')
  })

  it('counts duplicate groups once', () => {
    expect(summary.duplicateGroups).toBe(1)
  })

  it('records one duplicate anomaly per affected row', () => {
    const dup = summary.anomalies.filter(a => a.kind === 'duplicate_code')
    expect(dup.map(a => a.importRow)).toEqual([4, 5])
    expect(dup.map(a => a.code)).toEqual(['3101010009', '3101010009'])
    expect(dup.map(a => a.assetCode)).toEqual(['ZC-003', 'ZC-004'])
  })

  it('records an anomaly for the empty code row', () => {
    const empty = summary.anomalies.filter(a => a.kind === 'empty_code')
    expect(empty).toHaveLength(1)
    expect(empty[0].importRow).toBe(3)
  })

  it('maps fields by header name instead of position', () => {
    expect(summary.assets[0].fields['资产名称']).toBe('台式计算机')
    expect(summary.assets[0].fields['存放地点']).toBe('三楼机房')
    expect(Object.keys(summary.assets[0].fields)).toHaveLength(23)
  })

  it('trims only the matching code, not the stored value', () => {
    const table = parseCsv(csvWith([{ 财政编号: '  3101010001  ', 资产名称: '台式机' }]))
    const result = buildImport(table)
    expect(result.assets[0].code).toBe('3101010001')
    expect(result.assets[0].fields['财政编号']).toBe('  3101010001  ')
  })

  it('treats whitespace-only codes as empty', () => {
    const table = parseCsv(csvWith([{ 财政编号: '   ', 资产名称: '台式机' }]))
    const result = buildImport(table)
    expect(result.emptyCodes).toBe(1)
    expect(result.validCodes).toBe(0)
  })

  it('throws a readable error when a required column is missing', () => {
    const table = parseCsv('归属,资产名称\n信息科,台式机\n')
    expect(() => buildImport(table)).toThrowError(/财政编号/)
  })

  it('throws when the file has no data rows', () => {
    const table = parseCsv(REQUIRED_COLUMNS.join(','))
    expect(() => buildImport(table)).toThrowError(/数据行/)
  })
})
