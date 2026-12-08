import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

const pagesJson = JSON.parse(readFileSync('asset-collector/pages.json', 'utf8'))
const paths: string[] = pagesJson.pages.map((p: { path: string }) => p.path)

describe('app routes', () => {
  it('declares all six app routes in order', () => {
    expect(paths).toEqual([
      'pages/index/index',
      'pages/import/import',
      'pages/scan/scan',
      'pages/asset/asset',
      'pages/records/records',
      'pages/settings/settings'
    ])
  })

  it('uses the home page as the entry page', () => {
    expect(paths[0]).toBe('pages/index/index')
  })

  it('gives every route a navigation title', () => {
    for (const page of pagesJson.pages as { style?: { navigationBarTitleText?: string } }[]) {
      expect(page.style?.navigationBarTitleText).toBeTruthy()
    }
  })
})
