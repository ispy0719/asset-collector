import { describe, expect, it } from 'vitest'
import { extractAssetCode, matchByCode } from '../asset-collector/core/matcher.uts'
import type { ImportedAsset } from '../asset-collector/core/importer.uts'

function asset(importRow: number, code: string, assetCode: string): ImportedAsset {
  return { importRow, code, fields: { 财政编号: code, 资产编号: assetCode } }
}

const assets: ImportedAsset[] = [
  asset(2, '3101010001', 'ZC-001'),
  asset(3, '3101010009', 'ZC-003'),
  asset(4, '3101010009', 'ZC-004'),
  asset(5, '', 'ZC-005')
]

describe('extractAssetCode', () => {
  it('trims surrounding spaces', () => {
    expect(extractAssetCode(' 3101010001 ')).toBe('3101010001')
  })

  it('preserves letter case', () => {
    expect(extractAssetCode('TY2013AbCd')).toBe('TY2013AbCd')
  })

  it('returns an empty string for empty input', () => {
    expect(extractAssetCode('   ')).toBe('')
    expect(extractAssetCode('')).toBe('')
  })

  it('rejects control characters and newlines', () => {
    expect(extractAssetCode('310101\n0001')).toBe('')
    expect(extractAssetCode('310101\t0001')).toBe('')
  })

  it('rejects path and filename illegal characters', () => {
    expect(extractAssetCode('A/B')).toBe('')
    expect(extractAssetCode('A:B')).toBe('')
    expect(extractAssetCode('A*B')).toBe('')
    expect(extractAssetCode('A?B')).toBe('')
    expect(extractAssetCode('A"B')).toBe('')
    expect(extractAssetCode('A<B')).toBe('')
    expect(extractAssetCode('A>B')).toBe('')
    expect(extractAssetCode('A|B')).toBe('')
    expect(extractAssetCode('A\\B')).toBe('')
  })

  it('rejects codes longer than 64 characters', () => {
    expect(extractAssetCode('1'.repeat(65))).toBe('')
    expect(extractAssetCode('1'.repeat(64))).toHaveLength(64)
  })
})

describe('matchByCode', () => {
  it('returns the single row for a unique code', () => {
    const result = matchByCode(assets, '3101010001')
    expect(result.kind).toBe('unique')
    expect(result.assets).toHaveLength(1)
    expect(result.assets[0].importRow).toBe(2)
  })

  it('returns all candidate rows for a duplicate code', () => {
    const result = matchByCode(assets, '3101010009')
    expect(result.kind).toBe('multiple')
    expect(result.assets.map(a => a.importRow)).toEqual([3, 4])
  })

  it('never falls back to the first duplicate row', () => {
    const result = matchByCode(assets, '3101010009')
    expect(result.assets).toHaveLength(2)
  })

  it('returns none for an unknown code', () => {
    const result = matchByCode(assets, '9999999999')
    expect(result.kind).toBe('none')
    expect(result.assets).toHaveLength(0)
  })

  it('never matches rows whose fiscal code is empty', () => {
    const result = matchByCode(assets, '')
    expect(result.kind).toBe('none')
  })

  it('normalizes the incoming scan result before matching', () => {
    const result = matchByCode(assets, '  3101010001  ')
    expect(result.kind).toBe('unique')
    expect(result.code).toBe('3101010001')
  })

  it('does not match a different case', () => {
    const upper = [asset(2, 'ABC123', 'ZC-001')]
    expect(matchByCode(upper, 'abc123').kind).toBe('none')
  })
})
