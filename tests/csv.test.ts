import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { parseCsv, stripBom } from '../asset-collector/core/csv.uts'

describe('stripBom', () => {
  it('removes a leading BOM only', () => {
    expect(stripBom('\uFEFFA,B')).toBe('A,B')
  })

  it('leaves text without BOM untouched', () => {
    expect(stripBom('A,B')).toBe('A,B')
  })
})

describe('parseCsv', () => {
  it('splits headers and rows', () => {
    const table = parseCsv('\uFEFFA,B\n1,2')
    expect(table.headers).toEqual(['A', 'B'])
    expect(table.rows).toEqual([['1', '2']])
  })

  it('drops the BOM from the first header', () => {
    expect(parseCsv('\uFEFF财政编号,资产名称\n1,2').headers[0]).toBe('财政编号')
  })

  it('keeps quoted commas inside one cell', () => {
    expect(parseCsv('A,B\n"x,y",2').rows[0]).toEqual(['x,y', '2'])
  })

  it('keeps quoted newlines inside one cell', () => {
    const table = parseCsv('A\n"x\ny"')
    expect(table.rows[0][0]).toBe('x\ny')
    expect(table.rows).toHaveLength(1)
  })

  it('unescapes doubled quotes', () => {
    expect(parseCsv('A\n"他说""好"""').rows[0][0]).toBe('他说"好"')
  })

  it('accepts CRLF line endings', () => {
    const table = parseCsv('A,B\r\n1,2\r\n3,4\r\n')
    expect(table.rows).toEqual([
      ['1', '2'],
      ['3', '4']
    ])
  })

  it('does not create an extra row from a trailing blank line', () => {
    expect(parseCsv('A\r\n1\r\n').rows).toHaveLength(1)
    expect(parseCsv('A\n1\n\n').rows).toHaveLength(1)
  })

  it('preserves empty cells and does not trim', () => {
    expect(parseCsv('A,B,C\n,,  x  ').rows[0]).toEqual(['', '', '  x  '])
  })

  it('handles an empty document', () => {
    expect(parseCsv('')).toEqual({ headers: [], rows: [] })
  })

  it('parses the quoted fixture without shifting rows', () => {
    const text = readFileSync('tests/fixtures/assets-quoted.csv', 'utf8')
    const table = parseCsv(text)
    expect(table.headers).toEqual(['财政编号', '资产名称', '备注'])
    expect(table.rows).toHaveLength(2)
    expect(table.rows[0][2]).toBe('放在三楼,靠窗')
    expect(table.rows[1][2]).toBe('第一行\n第二行')
  })
})
