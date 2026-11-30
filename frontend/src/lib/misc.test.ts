import { describe, expect, it } from 'vitest'
import { diffLines } from './diff'
import { buildTree } from './tree'
import { escapeHtml } from './reportHtml'
import { formatDuration } from './format'

describe('buildTree', () => {
  it('디렉터리를 먼저, 이름순으로 정렬한다', () => {
    const t = buildTree([
      { id: '1', path: 'b.py' },
      { id: '2', path: 'app/z.py' },
      { id: '3', path: 'app/api/r.py' },
      { id: '4', path: 'a.py' },
    ])
    expect(t.map((n) => `${'  '.repeat(n.depth)}${n.name}${n.isDir ? '/' : ''}`)).toEqual(['app/', '  api/', '    r.py', '  z.py', 'a.py', 'b.py'])
  })
})

describe('diffLines', () => {
  it('공통 앞뒤 줄은 문맥으로 둔다', () => {
    expect(diffLines(['x'], ['if', 'raise', 'x'])).toEqual([
      { kind: '+', text: 'if' },
      { kind: '+', text: 'raise' },
      { kind: ' ', text: 'x' },
    ])
  })
  it('전부 다르면 삭제 후 추가', () => {
    expect(diffLines(['a'], ['b'])).toEqual([
      { kind: '-', text: 'a' },
      { kind: '+', text: 'b' },
    ])
  })
})

describe('escapeHtml', () => {
  it('HTML 특수문자를 이스케이프한다', () => {
    expect(escapeHtml(`<script>alert("x")&'</script>`)).toBe('&lt;script&gt;alert(&quot;x&quot;)&amp;&#39;&lt;/script&gt;')
  })
})

describe('formatDuration', () => {
  it('초·분 표기', () => {
    expect(formatDuration(null)).toBe('—')
    expect(formatDuration(4200)).toBe('4s')
    expect(formatDuration(134000)).toBe('2m 14s')
  })
})
