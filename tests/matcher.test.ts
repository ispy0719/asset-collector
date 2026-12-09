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

// 回归：真实资产标签二维码除了财政编号还带其他信息（多行、标签、URL 等）。
// extractAssetCode 对换行/冒号一律返回空串，导致整串匹配失效。
// matchByCode 需在整串匹配失败时，从复合文本中识别清单里已有的财政编号。
describe('matchByCode 复合二维码', () => {
  const realAssets: ImportedAsset[] = [
    asset(2, '310101E78803438219000001', 'ZC-001'),
    asset(3, '310101E78803438219000002', 'ZC-002'),
    asset(4, '310101E78803438219000003', 'ZC-003')
  ]

  it('matches a code embedded in a labeled multiline QR', () => {
    const raw = '资产编号：ZC-001\n财政编号：310101E78803438219000001\n存放地点：三楼'
    const result = matchByCode(realAssets, raw)
    expect(result.kind).toBe('unique')
    expect(result.code).toBe('310101E78803438219000001')
  })

  it('matches a code inside key=value text', () => {
    const raw = 'FISCAL_CODE=310101E78803438219000002;DEPT=财务'
    const result = matchByCode(realAssets, raw)
    expect(result.kind).toBe('unique')
    expect(result.code).toBe('310101E78803438219000002')
  })

  it('matches a code in a URL query', () => {
    const raw = 'https://example.com/asset?code=310101E78803438219000003&t=1'
    const result = matchByCode(realAssets, raw)
    expect(result.kind).toBe('unique')
    expect(result.code).toBe('310101E78803438219000003')
  })

  it('still returns none when no known code is present', () => {
    const raw = '财政编号：9999999999\n资产名称：某资产'
    expect(matchByCode(realAssets, raw).kind).toBe('none')
  })

  it('returns all candidates when embedded code is duplicated in list', () => {
    const dupAssets: ImportedAsset[] = [
      asset(2, '310101E78803438219000001', 'ZC-001'),
      asset(3, '310101E78803438219000001', 'ZC-002')
    ]
    const raw = '财政编号：310101E78803438219000001\n备注：重复'
    const result = matchByCode(dupAssets, raw)
    expect(result.kind).toBe('multiple')
    expect(result.assets).toHaveLength(2)
  })

  it('prefers exact whole-string match over substring match', () => {
    const result = matchByCode(realAssets, '310101E78803438219000001')
    expect(result.kind).toBe('unique')
    expect(result.code).toBe('310101E78803438219000001')
  })

  // 用户真实资产标签二维码原文（zxingcpp 解码所得），财政编号藏在多行键值对中间。
  it('matches the real hospital asset label QR with fiscal code in the middle', () => {
    const realAssetsLabel: ImportedAsset[] = [asset(9, 'TY2020000007', '标签-001')]
    const raw = '医院：上海市黄浦区香山中医医院\n' +
      '科室：信息科（黄）（机房中心）\n' +
      '名称：安全防护设备\n' +
      '型号：HPE F1000 AK135\n' +
      '购置：2020-08-18\n' +
      '财政编号：TY2020000007\n' +
      '资产编号：06-71-6-1-02-0306-0002'
    const result = matchByCode(realAssetsLabel, raw)
    expect(result.kind).toBe('unique')
    expect(result.code).toBe('TY2020000007')
  })
})
