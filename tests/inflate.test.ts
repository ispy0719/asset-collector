import { deflateRawSync } from 'node:zlib'
import { describe, expect, it } from 'vitest'
import { inflateRaw } from '../asset-collector/core/inflate.uts'

/** 造一份包含中文、数字、重复片段和随机字节的内容，覆盖三种块类型。 */
function sampleText(): string {
  const lines: string[] = []
  for (let i = 0; i < 400; i++) {
    lines.push(`${i},资产编号${i},财政编号${1000 + i},办公桌,三楼 301 室`)
  }
  return lines.join('\n')
}

function randomBytes(count: number, seed: number): Uint8Array {
  const bytes = new Uint8Array(count)
  let state = seed
  for (let i = 0; i < count; i++) {
    state = (state * 1103515245 + 12345) & 0x7fffffff
    bytes[i] = state & 0xff
  }
  return bytes
}

describe('inflateRaw', () => {
  it('解出存储块（level 0）', () => {
    const source = Buffer.from('A,B\n1,2\n', 'utf8')
    const compressed = deflateRawSync(source, { level: 0 })
    expect(Buffer.from(inflateRaw(new Uint8Array(compressed))).toString('utf8')).toBe('A,B\n1,2\n')
  })

  it('解出短文本（固定 Huffman 块）', () => {
    const compressed = deflateRawSync(Buffer.from('资产采集', 'utf8'), { level: 1 })
    expect(Buffer.from(inflateRaw(new Uint8Array(compressed))).toString('utf8')).toBe('资产采集')
  })

  it('解出长文本（动态 Huffman 块）', () => {
    const text = sampleText()
    const compressed = deflateRawSync(Buffer.from(text, 'utf8'), { level: 9 })
    const restored = Buffer.from(inflateRaw(new Uint8Array(compressed))).toString('utf8')
    expect(restored).toBe(text)
  })

  it('按预期大小预分配也能正确解出', () => {
    const text = sampleText()
    const source = Buffer.from(text, 'utf8')
    const compressed = deflateRawSync(source, { level: 9 })
    const restored = inflateRaw(new Uint8Array(compressed), source.length)
    expect(restored.length).toBe(source.length)
    expect(Buffer.from(restored).toString('utf8')).toBe(text)
  })

  it('解出二进制数据，逐字节一致', () => {
    const bytes = randomBytes(70000, 20261208)
    const compressed = deflateRawSync(Buffer.from(bytes), { level: 6 })
    const restored = inflateRaw(new Uint8Array(compressed), bytes.length)
    expect(restored.length).toBe(bytes.length)
    for (let i = 0; i < bytes.length; i++) {
      if (restored[i] !== bytes[i]) {
        throw new Error('第 ' + i.toString() + ' 字节不一致')
      }
    }
  })

  it('空输入解出空结果', () => {
    const compressed = deflateRawSync(Buffer.alloc(0))
    expect(inflateRaw(new Uint8Array(compressed)).length).toBe(0)
  })

  it('数据被截断时报错而不是返回半截内容', () => {
    const compressed = deflateRawSync(Buffer.from(sampleText(), 'utf8'))
    const broken = new Uint8Array(compressed.subarray(0, Math.floor(compressed.length / 2)))
    expect(() => inflateRaw(broken)).toThrow()
  })
})
