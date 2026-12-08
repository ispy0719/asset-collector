import { describe, expect, it } from 'vitest'
import { CANCEL_PREFIX, ensureDir, exportAndShare, isPickCancelled, isShareCancelled } from '../asset-collector/core/platform.uts'
import type { CameraGateway, FileGateway, ShareGateway } from '../asset-collector/core/platform.uts'
import type { ExportPackage } from '../asset-collector/core/export-package.uts'

function pkg(name: string): ExportPackage {
  return {
    folderName: 'export_A_20261208_1200',
    zipName: name,
    entries: [],
    zipBytes: new Uint8Array([1, 2, 3])
  }
}

function fakeFiles(options?: { failOnWrite?: boolean; failOnMkdir?: boolean }): FileGateway & {
  written: string[]
  blobs: Map<string, Uint8Array>
  dirs: Set<string>
  mkdirCalls: string[]
} {
  const written: string[] = []
  const blobs = new Map<string, Uint8Array>()
  const dirs = new Set<string>()
  const mkdirCalls: string[] = []
  const gateway = {
    written,
    blobs,
    dirs,
    mkdirCalls,
    async write(path: string, data: Uint8Array): Promise<void> {
      if (options?.failOnWrite === true) {
        throw new Error('磁盘已满')
      }
      written.push(path)
      blobs.set(path, data)
    },
    async read(path: string): Promise<Uint8Array> {
      const data = blobs.get(path)
      if (data === undefined) throw new Error('文件不存在：' + path)
      return data
    },
    async exists(path: string): Promise<boolean> {
      return blobs.has(path) || dirs.has(path)
    },
    async remove(path: string): Promise<void> {
      blobs.delete(path)
    },
    async mkdir(path: string): Promise<void> {
      if (options?.failOnMkdir === true) {
        throw new Error('mkdir:fail no permission')
      }
      mkdirCalls.push(path)
      dirs.add(path)
    }
  }
  return gateway
}

function fakeShare(options?: { cancelOn?: number; failWith?: string }):
  ShareGateway & { shared: string[]; titles: string[] } {
  const shared: string[] = []
  const titles: string[] = []
  return {
    shared,
    titles,
    async shareFile(path: string, title: string): Promise<void> {
      if (options?.failWith !== undefined) {
        throw new Error(options.failWith)
      }
      if (options?.cancelOn !== undefined && shared.length === options.cancelOn) {
        // 适配层按官方错误码 1310600 转成这个前缀，这里照实模拟
        throw new Error(CANCEL_PREFIX + '用户取消分享')
      }
      shared.push(path)
      titles.push(title)
    }
  }
}

describe('exportAndShare', () => {
  it('writes every zip and shares them in order', async () => {
    const files = fakeFiles()
    const share = fakeShare()
    const paths = await exportAndShare(
      [pkg('资产采集_A_20261208_1200_p01.zip'), pkg('资产采集_A_20261208_1200_p02.zip')],
      files,
      share,
      '/sandbox/export'
    )

    expect(files.written).toEqual([
      '/sandbox/export/资产采集_A_20261208_1200_p01.zip',
      '/sandbox/export/资产采集_A_20261208_1200_p02.zip'
    ])
    expect(share.shared).toEqual(files.written)
    expect(paths).toEqual(files.written)
  })

  it('writes each zip exactly once', async () => {
    const files = fakeFiles()
    const share = fakeShare()
    await exportAndShare([pkg('a.zip')], files, share, '/sandbox')
    expect(files.written).toHaveLength(1)
  })

  it('treats a cancelled share as a recoverable error and keeps the files', async () => {
    const files = fakeFiles()
    const share = fakeShare({ cancelOn: 0 })
    let caught: unknown = null
    try {
      await exportAndShare([pkg('a.zip'), pkg('b.zip')], files, share, '/sandbox')
    } catch (error) {
      caught = error
    }
    expect(isShareCancelled(caught)).toBe(true)
    expect(files.written).toHaveLength(2)
    expect(share.shared).toHaveLength(0)
  })

  it('reports a genuine share failure as a failure, not a cancellation', async () => {
    const files = fakeFiles()
    const share = fakeShare({ failWith: 'file 文件不存在' })
    let caught: unknown = null
    try {
      await exportAndShare([pkg('a.zip')], files, share, '/sandbox')
    } catch (error) {
      caught = error
    }
    expect(isShareCancelled(caught)).toBe(false)
    expect(String(caught)).toContain('file 文件不存在')
    // 真失败也要保留 ZIP，用户才能重试
    expect(files.written).toHaveLength(1)
  })

  it('does not share anything when writing fails', async () => {
    const files = fakeFiles({ failOnWrite: true })
    const share = fakeShare()
    await expect(exportAndShare([pkg('a.zip')], files, share, '/sandbox')).rejects.toThrowError(/磁盘已满/)
    expect(share.shared).toHaveLength(0)
  })

  it('rejects a package list with no entries', async () => {
    const files = fakeFiles()
    const share = fakeShare()
    await expect(exportAndShare([], files, share, '/sandbox')).rejects.toThrowError(/导出包/)
  })

  it('joins the base directory without duplicate slashes', async () => {
    const files = fakeFiles()
    const share = fakeShare()
    await exportAndShare([pkg('a.zip')], files, share, '/sandbox/')
    expect(files.written[0]).toBe('/sandbox/a.zip')
  })
})

describe('isShareCancelled', () => {
  it('is false for unrelated errors', () => {
    expect(isShareCancelled(new Error('磁盘已满'))).toBe(false)
    expect(isShareCancelled(null)).toBe(false)
  })
})

describe('camera gateway contract', () => {
  it('returns the picked paths', async () => {
    const camera: CameraGateway = {
      async pick(source: 'camera' | 'album', count: number): Promise<string[]> {
        return source === 'camera' ? ['/sandbox/tmp/photo.jpg'] : ['/a.jpg', '/b.png'].slice(0, count)
      }
    }
    await expect(camera.pick('camera', 1)).resolves.toEqual(['/sandbox/tmp/photo.jpg'])
    await expect(camera.pick('album', 9)).resolves.toEqual(['/a.jpg', '/b.png'])
  })
})

describe('ensureDir', () => {
  it('creates the directory once and is a no-op afterwards', async () => {
    const files = fakeFiles()
    await ensureDir(files, '/sandbox/photos')
    await ensureDir(files, '/sandbox/photos')
    expect(files.mkdirCalls).toEqual(['/sandbox/photos'])
    expect(Array.from(files.dirs)).toEqual(['/sandbox/photos'])
  })

  it('does not call mkdir when the directory already exists', async () => {
    const files = fakeFiles()
    files.dirs.add('/sandbox/photos')
    await ensureDir(files, '/sandbox/photos')
    expect(files.mkdirCalls).toEqual([])
  })

  it('throws a readable error when mkdir fails and the directory is still missing', async () => {
    const files = fakeFiles({ failOnMkdir: true })
    let caught: unknown = null
    try {
      await ensureDir(files, '/sandbox/photos')
    } catch (error) {
      caught = error
    }
    expect(String(caught)).toContain('创建目录失败')
    expect(String(caught)).toContain('/sandbox/photos')
  })
})

describe('isPickCancelled', () => {
  it('treats the platform cancel message as a cancel', () => {
    expect(isPickCancelled(new Error('chooseImage:fail cancel'))).toBe(true)
    expect(isPickCancelled(new Error('chooseImage:fail CANCEL'))).toBe(true)
  })

  it('does not swallow real failures', () => {
    expect(isPickCancelled(new Error('writeFile:fail No such file or directory'))).toBe(false)
    expect(isPickCancelled(null)).toBe(false)
    expect(isPickCancelled(undefined)).toBe(false)
  })
})
