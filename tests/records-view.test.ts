import { describe, expect, it } from 'vitest'
import { filterRecords, validateCollectorId } from '../asset-collector/core/records-view.uts'
import type { RecordRow } from '../asset-collector/core/view-models.uts'

const rows: RecordRow[] = [
  { importRow: 2, code: 'A', assetCode: 'ZC-1', photoCount: 2, changeCount: 0, collectedAt: '2026-12-08T10:00:00+08:00' },
  { importRow: 3, code: 'B', assetCode: 'ZC-2', photoCount: 0, changeCount: 1, collectedAt: null },
  { importRow: 4, code: 'C', assetCode: 'ZC-3', photoCount: 0, changeCount: 0, collectedAt: null },
  { importRow: 5, code: 'D', assetCode: 'ZC-4', photoCount: 1, changeCount: 3, collectedAt: '2026-12-08T11:00:00+08:00' }
]

describe('filterRecords', () => {
  it('returns everything for all', () => {
    expect(filterRecords(rows, 'all')).toHaveLength(4)
  })

  it('keeps only rows with photos for collected', () => {
    expect(filterRecords(rows, 'collected').map(r => r.importRow)).toEqual([2, 5])
  })

  it('keeps only rows without photos for missing', () => {
    expect(filterRecords(rows, 'missing').map(r => r.importRow)).toEqual([3, 4])
  })

  it('keeps only rows with changes for changed', () => {
    expect(filterRecords(rows, 'changed').map(r => r.importRow)).toEqual([3, 5])
  })

  it('does not mutate the source rows', () => {
    filterRecords(rows, 'collected')
    expect(rows).toHaveLength(4)
  })

  it('handles empty input', () => {
    expect(filterRecords([], 'changed')).toEqual([])
  })
})

describe('validateCollectorId', () => {
  it('accepts letters, digits, dash and underscore', () => {
    expect(validateCollectorId('A-01')).toBeNull()
    expect(validateCollectorId('team_2')).toBeNull()
  })

  it('rejects empty, spaces, slashes and overlong values', () => {
    expect(validateCollectorId('')).not.toBeNull()
    expect(validateCollectorId('A 01')).not.toBeNull()
    expect(validateCollectorId('A/01')).not.toBeNull()
    expect(validateCollectorId('A'.repeat(21))).not.toBeNull()
  })

  it('rejects chinese characters', () => {
    expect(validateCollectorId('张三')).not.toBeNull()
  })
})
