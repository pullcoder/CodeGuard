import { useEffect, useMemo, useRef } from 'react'
import type { Issue, SuggestedPatch } from '../api/types'
import { SEVERITY_RANK } from '../lib/format'
import { diffLines } from '../lib/diff'
import { SEV_DOT, SEV_ROW, SEV_TEXT, cx } from '../lib/styles'

interface Props {
  content: string
  issues: Issue[]
  selectedId: string | null
  onSelect: (issueId: string) => void
}

/** 읽기 전용 코드 뷰어. 이슈 위치에 표시를 달고, 선택한 이슈 범위를 강조한다. */
export function CodeViewer({ content, issues, selectedId, onSelect }: Props) {
  const lines = useMemo(() => content.split('\n'), [content])
  const byLine = useMemo(() => {
    const m = new Map<number, Issue[]>()
    for (const i of issues) {
      const list = m.get(i.lineStart) ?? []
      list.push(i)
      m.set(i.lineStart, list.sort((a, b) => SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity]))
    }
    return m
  }, [issues])
  const selected = issues.find((i) => i.id === selectedId) ?? null
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!selected || !ref.current) return
    const el = ref.current.querySelector<HTMLElement>(`[data-line="${selected.lineStart}"]`)
    // jsdom에는 scrollIntoView가 없다.
    el?.scrollIntoView?.({ block: 'center', behavior: 'smooth' })
  }, [selected])

  return (
    <div ref={ref} className="overflow-auto py-2 font-mono text-[12.5px] leading-[21px]">
      {lines.map((text, idx) => {
        const n = idx + 1
        const here = byLine.get(n)
        const top = here?.[0]
        const inSel = selected && n >= selected.lineStart && n <= selected.lineEnd
        return (
          <div key={n} data-line={n} className={cx('flex min-w-max', inSel && SEV_ROW[selected.severity])}>
            <span className="flex w-[18px] shrink-0 items-center justify-center">
              {top && (
                <button
                  type="button"
                  aria-label={`${n}번째 줄 이슈: ${top.title}`}
                  onClick={() => onSelect(top.id)}
                  className={cx('size-2 border-0 p-0', SEV_DOT[top.severity], top.triage === 'false_positive' && 'opacity-30')}
                />
              )}
            </span>
            <span className="w-8 shrink-0 pr-4 text-right text-muted select-none">{n}</span>
            <span className="pr-6 whitespace-pre text-text">{text || ' '}</span>
            {here &&
              here.map((i) => (
                <button
                  key={i.id}
                  type="button"
                  onClick={() => onSelect(i.id)}
                  className={cx(
                    'mr-3 border-0 bg-transparent p-0 font-mono text-[11px] whitespace-nowrap hover:underline',
                    SEV_TEXT[i.severity],
                    i.triage === 'false_positive' && 'line-through opacity-50',
                  )}
                >
                  ← {i.cwe ?? i.source} {i.title}
                </button>
              ))}
          </div>
        )
      })}
    </div>
  )
}

const DIFF_CLS = { ' ': 'text-text', '-': 'bg-del text-del-t', '+': 'bg-add text-add-t' }

export function DiffView({ patch }: { patch: SuggestedPatch }) {
  return (
    <div className="overflow-x-auto border border-line font-mono text-xs leading-5" aria-label="제안 수정 diff">
      <div className="border-b border-line bg-subtle px-2 text-[11px] text-muted">
        @@ {patch.lineStart}
        {patch.lineEnd !== patch.lineStart ? `–${patch.lineEnd}` : ''} @@
      </div>
      {diffLines(patch.original, patch.replacement).map((l, i) => (
        <div key={i} className={cx('flex min-w-max', DIFF_CLS[l.kind])}>
          <span className="w-5 shrink-0 text-center select-none">{l.kind}</span>
          <span className="pr-3 whitespace-pre">{l.text}</span>
        </div>
      ))}
    </div>
  )
}
