import { describe, expect, it } from 'vitest'
import { analyze, applyPatch } from './analyzer'
import { SAMPLE_FILES } from './fixtures'

const files = Object.entries(SAMPLE_FILES).map(([path, content], i) => ({ id: `f${i}`, path, content }))

describe('mock analyzer', () => {
  const issues = analyze(files, { aiReview: true })
  const report = issues.filter((i) => i.path === 'app/services/report.py')

  it('샘플 report.py에서 기대한 규칙을 탐지한다', () => {
    expect(report.map((i) => [i.lineStart, i.cwe]).sort((a, b) => (a[0] as number) - (b[0] as number))).toEqual([
      [11, 'CWE-502'],
      [15, 'CWE-377'],
      [17, 'CWE-78'],
      [23, 'CWE-89'],
      [28, 'CWE-369'],
    ])
  })

  it('AI 리뷰를 끄면 llm 탐지와 리뷰가 모두 빠진다', () => {
    const off = analyze(files, { aiReview: false })
    expect(off.some((i) => i.source === 'llm')).toBe(false)
    expect(off.every((i) => i.aiReview === null)).toBe(true)
  })

  it('주석은 검사하지 않는다', () => {
    expect(analyze([{ id: 'x', path: 'a.py', content: '# eval(x)' }], { aiReview: true })).toEqual([])
  })

  it.each(['CWE-89', 'CWE-78', 'CWE-502', 'CWE-369'])('%s 제안을 적용하면 해당 이슈가 사라진다', (cwe) => {
    const issue = report.find((i) => i.cwe === cwe)!
    const content = SAMPLE_FILES['app/services/report.py']
    const patched = applyPatch(content, issue.aiReview!.patch!)
    const after = analyze([{ id: 'r', path: 'app/services/report.py', content: patched }], { aiReview: true })
    expect(after.some((i) => i.cwe === cwe)).toBe(false)
    // 다른 이슈는 그대로 남는다
    expect(after.length).toBe(report.length - 1)
  })

  it('원본이 바뀌었으면 패치 적용을 거부한다', () => {
    const issue = report.find((i) => i.cwe === 'CWE-78')!
    expect(() => applyPatch('changed\ncontent', issue.aiReview!.patch!)).toThrow()
  })

  it('같은 코드에는 같은 fingerprint를 준다', () => {
    const again = analyze(files, { aiReview: true })
    expect(again.map((i) => i.fingerprint)).toEqual(issues.map((i) => i.fingerprint))
  })
})
