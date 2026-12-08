import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { parseXlsx, columnIndexFromRef } from '../asset-collector/core/xlsx.uts'
import { excelSerialToText, isDateFormatCode } from '../asset-collector/core/text.uts'

const fixture = (name: string): Uint8Array =>
  new Uint8Array(readFileSync(join(__dirname, 'fixtures', 'sheets', name)))

describe('columnIndexFromRef', () => {
  it('单字母从 0 开始', () => {
    expect(columnIndexFromRef('A1')).toBe(0)
    expect(columnIndexFromRef('C7')).toBe(2)
  })

  it('多字母按 26 进制进位', () => {
    expect(columnIndexFromRef('Z1')).toBe(25)
    expect(columnIndexFromRef('AA1')).toBe(26)
    expect(columnIndexFromRef('AB12')).toBe(27)
    expect(columnIndexFromRef('W1')).toBe(22)
  })

  it('没有字母前缀时返回 -1', () => {
    expect(columnIndexFromRef('12')).toBe(-1)
  })
})

describe('excelSerialToText', () => {
  it('把常规日期序列号转成 YYYY-MM-DD', () => {
    expect(excelSerialToText(1, false, false)).toBe('1900-01-01')
    expect(excelSerialToText(45366, false, false)).toBe('2024-03-15')
  })

  it('跳过 1900 年不存在的 2 月 29 日', () => {
    expect(excelSerialToText(59, false, false)).toBe('1900-02-28')
    expect(excelSerialToText(61, false, false)).toBe('1900-03-01')
  })

  it('支持 1904 日期系统', () => {
    expect(excelSerialToText(0, true, false)).toBe('1904-01-01')
    expect(excelSerialToText(1, true, false)).toBe('1904-01-02')
  })

  it('带时间时补 HH:mm', () => {
    expect(excelSerialToText(45366.5, false, true)).toBe('2024-03-15 12:00')
  })

  it('纯时间单元格不显示 1899 年', () => {
    expect(excelSerialToText(0.375, false, true)).toBe('09:00')
  })
})

describe('isDateFormatCode', () => {
  it('识别常见日期格式', () => {
    expect(isDateFormatCode('yyyy/m/d')).toBe(true)
    expect(isDateFormatCode('YYYY-MM-DD')).toBe(true)
    expect(isDateFormatCode('m/d/yy')).toBe(true)
  })

  it('不把数字格式当日期', () => {
    expect(isDateFormatCode('0.00')).toBe(false)
    expect(isDateFormatCode('#,##0')).toBe(false)
    expect(isDateFormatCode('General')).toBe(false)
    expect(isDateFormatCode('@')).toBe(false)
  })

  it('忽略引号与方括号里的字面文本', () => {
    expect(isDateFormatCode('0.00"元"')).toBe(false)
    expect(isDateFormatCode('[Red]0.00')).toBe(false)
  })
})

describe('parseXlsx', () => {
  it('读出表头与数据行', () => {
    const table = parseXlsx(fixture('mixed.xlsx'))
    expect(table.headers).toEqual(['名称', '数量', '金额', '日期', '在用', '备注'])
    expect(table.rows).toHaveLength(3)
    expect(table.rows[0][0]).toBe('办公桌')
  })

  it('数字保留原始文本', () => {
    const table = parseXlsx(fixture('mixed.xlsx'))
    expect(table.rows[0][1]).toBe('3')
    expect(table.rows[0][2]).toBe('1200.5')
    expect(table.rows[2][1]).toBe('1234567890123')
    expect(table.rows[2][2]).toBe('-99.25')
  })

  it('日期单元格转成 YYYY-MM-DD', () => {
    const table = parseXlsx(fixture('mixed.xlsx'))
    expect(table.rows[0][3]).toBe('2024-03-15')
    expect(table.rows[1][3]).toBe('2023-12-31')
    expect(table.rows[2][3]).toBe('1999-01-01')
  })

  it('布尔转成 TRUE / FALSE', () => {
    const table = parseXlsx(fixture('mixed.xlsx'))
    expect(table.rows[0][4]).toBe('TRUE')
    expect(table.rows[1][4]).toBe('FALSE')
  })

  it('保留逗号、引号与换行', () => {
    const table = parseXlsx(fixture('mixed.xlsx'))
    expect(table.rows[0][5]).toBe('含逗号,和"引号"')
    expect(table.rows[2][5]).toBe('第一行\n第二行')
  })

  it('空单元格读成空串，不丢列', () => {
    const table = parseXlsx(fixture('mixed.xlsx'))
    expect(table.rows[1][5]).toBe('')
    expect(table.rows[1]).toHaveLength(6)
  })

  it('读出 23 列台账', () => {
    const table = parseXlsx(fixture('ledger.xlsx'))
    expect(table.headers).toHaveLength(23)
    expect(table.headers[0]).toBe('归属')
    expect(table.headers[4]).toBe('财政编号')
    expect(table.rows).toHaveLength(3)
    expect(table.rows[0][4]).toBe('3101010001')
    expect(table.rows[1][4]).toBe('')
    expect(table.rows[2][4]).toBe('3101010001')
    expect(table.rows[0][11]).toBe('2020-06-01')
  })

  it('解析内联字符串 / 公式字符串 / 布尔 / 错误值', () => {
    const table = parseXlsx(fixture('manual-inline.xlsx'))
    expect(table.headers).toEqual(['名称', '类型', '值'])
    expect(table.rows[0][0]).toBe('内联字符串')
    expect(table.rows[0][1]).toBe('公式结果')
    expect(table.rows[0][2]).toBe('42')
    expect(table.rows[2][0]).toBe('错误值')
    expect(table.rows[2][1]).toBe('#N/A')
    expect(table.rows[2][2]).toBe('0.5')
  })

  it('缺列时用空串补齐', () => {
    const table = parseXlsx(fixture('manual-inline.xlsx'))
    // 第 3 行只写了 A3 和 C3，B3 应补空串
    expect(table.rows[1][0]).toBe('跳过 B3')
    expect(table.rows[1][1]).toBe('')
    expect(table.rows[1][2]).toBe('TRUE')
  })

  it('不是 xlsx 时明确报错', () => {
    expect(() => parseXlsx(new Uint8Array([80, 75, 3, 4]))).toThrow()
  })
})

describe('parseXlsx 共享字符串', () => {
  it('按索引取出共享字符串', () => {
    const table = parseXlsx(fixture('manual-shared.xlsx'))
    expect(table.headers).toEqual(['名称', '备注', '数量'])
    expect(table.rows[0][0]).toBe('办公桌')
    expect(table.rows[0][2]).toBe('7')
  })

  it('还原实体并保留前导空格', () => {
    const table = parseXlsx(fixture('manual-shared.xlsx'))
    expect(table.rows[0][1]).toBe('带 & 和 < 符号，还有前导空格 ')
  })

  it('索引越界时读成空串而不是崩溃', () => {
    // edge.xlsx 的 C1 引用了 sst 里不存在的索引 9
    const table = parseXlsx(fixture('edge.xlsx'))
    expect(table.headers[2]).toBe('')
    expect(table.headers[1]).toBe('甲')
  })
})

describe('parseXlsx 边界写法', () => {
  it('自闭合的 <si/> 占一个空串索引位，后面的引用不错位', () => {
    const table = parseXlsx(fixture('edge.xlsx'))
    // A1 引用索引 0（<si/> 空串），B1 引用索引 1，若 <si/> 没占位就会读成 "甲" 错位
    expect(table.headers[0]).toBe('')
    expect(table.headers[1]).toBe('甲')
    expect(table.headers[6]).toBe('乙')
  })

  it('带空格的 <c ... /> 被当成自闭合，不吞掉后面的单元格', () => {
    const table = parseXlsx(fixture('edge.xlsx'))
    expect(table.headers[3]).toBe('')
    expect(table.headers[4]).toBe('2024-03-15')
  })

  it('t="d" 的 ISO 日期单元格按文本取日期部分', () => {
    const table = parseXlsx(fixture('edge.xlsx'))
    expect(table.headers[4]).toBe('2024-03-15')
    expect(table.headers[5]).toBe('2024-03-15 13:45')
  })

  it('workbookPr 声明 1904 日期系统时按 1904 起算', () => {
    const table = parseXlsx(fixture('edge.xlsx'))
    // H1 是 numFmtId=14 的日期格式，值 100：1904 系统下是 1904-04-10
    expect(table.headers[7]).toBe('1904-04-10')
  })

  it('按 workbook.xml 的 tab 顺序取第一张表，而不是 sheet 编号最小的', () => {
    const table = parseXlsx(fixture('reordered.xlsx'))
    expect(table.headers[0]).toBe('主表内容')
  })
})
