import { describe, expect, it } from 'vitest'
import {
  commitEdits,
  EDITABLE_FIELDS,
  isConflict,
  READ_ONLY_FIELDS
} from '../asset-collector/core/fields.uts'

describe('field lists', () => {
  it('declares the 14 read-only fields', () => {
    expect(READ_ONLY_FIELDS).toEqual([
      '归属',
      '资产分类代码',
      '资产编号',
      '卡片编号',
      '财政编号',
      '二维码',
      '价值类型',
      '原值（单价）',
      '估值（单价）',
      '入账日期',
      '发票日期',
      '使用年限（月）',
      '数量',
      '计量单位'
    ])
  })

  it('declares the 9 editable fields', () => {
    expect(EDITABLE_FIELDS).toEqual([
      '资产名称',
      '资产分类',
      '使用状况',
      '使用部门',
      '管理部门',
      '存放地点',
      '规格型号',
      '备注',
      '待报'
    ])
  })

  it('keeps the two lists disjoint and complete', () => {
    const overlap = READ_ONLY_FIELDS.filter(f => EDITABLE_FIELDS.includes(f))
    expect(overlap).toEqual([])
    expect(READ_ONLY_FIELDS.length + EDITABLE_FIELDS.length).toBe(23)
  })
})

describe('commitEdits', () => {
  const base = { 财政编号: '3101010001', 存放地点: '三楼机房', 使用部门: '信息科' }

  it('creates no change when the value is unchanged', () => {
    const result = commitEdits(base, [{ field: '存放地点', before: '三楼机房', after: '三楼机房' }], 2, 'A', '2026-12-08T10:00:00+08:00')
    expect(result.changes).toHaveLength(0)
    expect(result.fields['存放地点']).toBe('三楼机房')
  })

  it('creates one change per modified field with before and after', () => {
    const result = commitEdits(
      base,
      [
        { field: '存放地点', before: '三楼机房', after: '四楼机房' },
        { field: '使用部门', before: '信息科', after: '财务科' }
      ],
      2,
      'A',
      '2026-12-08T10:00:00+08:00'
    )
    expect(result.changes).toHaveLength(2)
    expect(result.fields['存放地点']).toBe('四楼机房')
    expect(result.fields['使用部门']).toBe('财务科')
    expect(result.changes[0]).toEqual({
      importRow: 2,
      field: '存放地点',
      before: '三楼机房',
      after: '四楼机房',
      changedAt: '2026-12-08T10:00:00+08:00',
      collectorId: 'A'
    })
  })

  it('does not mutate the incoming fields', () => {
    commitEdits(base, [{ field: '存放地点', before: '三楼机房', after: '四楼机房' }], 2, 'A', 'now')
    expect(base['存放地点']).toBe('三楼机房')
  })

  it('throws when a read-only field is edited', () => {
    expect(() =>
      commitEdits(base, [{ field: '财政编号', before: '3101010001', after: '3101010002' }], 2, 'A', 'now')
    ).toThrowError(/财政编号/)
  })

  it('throws when the field name is unknown', () => {
    expect(() =>
      commitEdits(base, [{ field: '不存在的列', before: '', after: 'x' }], 2, 'A', 'now')
    ).toThrowError(/不存在的列/)
  })

  it('allows clearing an editable field', () => {
    const result = commitEdits(base, [{ field: '存放地点', before: '三楼机房', after: '' }], 2, 'A', 'now')
    expect(result.fields['存放地点']).toBe('')
    expect(result.changes).toHaveLength(1)
  })

  it('keeps a field absent from the edit list unchanged', () => {
    const result = commitEdits(base, [{ field: '存放地点', before: '三楼机房', after: '四楼机房' }], 2, 'A', 'now')
    expect(result.fields['使用部门']).toBe('信息科')
  })
})

describe('isConflict', () => {
  it('detects two different final values', () => {
    expect(isConflict('A', ['A', 'B'])).toBe(true)
  })

  it('accepts identical values', () => {
    expect(isConflict('A', ['A', 'A'])).toBe(false)
  })

  it('accepts a single value', () => {
    expect(isConflict('A', ['A'])).toBe(false)
  })

  it('accepts every value matching the baseline', () => {
    expect(isConflict('三楼', ['三楼', '三楼', '三楼'])).toBe(false)
  })
})
