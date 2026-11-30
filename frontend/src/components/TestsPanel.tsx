import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, type Analysis, type TestCase, type TestStatus } from '../api'
import { cx } from '../lib/styles'
import { CodeViewer } from './CodeViewer'
import { Empty, ErrorState, Loading, Tag } from './ui'

const STATUS: Record<TestStatus, { label: string; cls: string }> = {
  passed: { label: 'PASSED', cls: 'bg-ok-bg text-ok' },
  failed: { label: 'FAILED', cls: 'bg-crit-bg text-crit' },
  error: { label: 'ERROR', cls: 'bg-high-bg text-high' },
  not_run: { label: 'NOT RUN', cls: 'bg-subtle text-muted' },
}

export function TestStatusBadge({ status }: { status: TestStatus }) {
  return <span className={cx('px-1.5 py-px font-mono text-[11px] font-semibold', STATUS[status].cls)}>{STATUS[status].label}</span>
}

const pct = (v: number | null) => (v === null ? '—' : `${v}%`)

function Detail({ t }: { t: TestCase }) {
  return (
    <div className="flex min-w-0 flex-col">
      <div className="flex flex-col gap-2 border-b border-line p-4">
        <div className="flex flex-wrap items-center gap-1.5">
          <TestStatusBadge status={t.status} />
          <Tag>{t.framework}</Tag>
          <span className="font-mono text-xs text-muted">
            {t.testsPassed}/{t.testsTotal} passed · coverage {pct(t.coverage)} · {t.durationMs}ms
          </span>
          <span className="ml-auto font-mono text-xs text-muted">
            {t.path}:{t.lineStart}
          </span>
        </div>
        <h2 className="m-0 font-mono text-base font-semibold">{t.function}()</h2>
        {t.rationale && <p className="m-0 text-muted">{t.rationale}</p>}
        <p className="m-0 text-xs text-muted">
          AI 가 생성한 테스트입니다 · 검토 필요 · 실패는 함수의 결함일 수도, 테스트가 잘못된 것일 수도 있습니다 · model: {t.modelName}
        </p>
      </div>
      {t.output && (
        <div className="border-b border-line p-4">
          <h3 className="m-0 mb-2 text-xs font-semibold tracking-wide text-muted">실행 결과</h3>
          <pre className="m-0 max-h-60 overflow-auto border border-line bg-bg p-2 font-mono text-xs leading-5 whitespace-pre-wrap">{t.output}</pre>
        </div>
      )}
      <div className="p-4 pb-0">
        <h3 className="m-0 text-xs font-semibold tracking-wide text-muted">생성된 테스트 코드</h3>
      </div>
      <CodeViewer content={t.code} issues={[]} selectedId={null} onSelect={() => undefined} />
    </div>
  )
}

export function TestsPanel({ analysis }: { analysis: Analysis }) {
  const q = useQuery({ queryKey: ['tests', analysis.id], queryFn: () => api.listTests(analysis.id) })
  const [selected, setSelected] = useState<string | null>(null)
  if (q.isPending) return <Loading />
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  const { summary: s, cases } = q.data
  if (cases.length === 0)
    return (
      <Empty title="생성된 테스트가 없습니다">
        테스트할 수 있는 모듈 최상위 함수가 없거나, AI 가 유효한 테스트를 만들지 못했습니다.
      </Empty>
    )
  const current = cases.find((c) => c.id === selected) ?? cases[0]
  const stat = (label: string, value: string | number, cls = 'text-text') => (
    <div className="flex min-w-[110px] flex-[1_1_110px] flex-col gap-0.5 border-r border-line px-4 py-3">
      <span className="text-xs text-muted">{label}</span>
      <span className={cx('font-mono text-[20px] font-medium', cls)}>{value}</span>
    </div>
  )
  return (
    <>
      <section aria-label="테스트 요약" className="flex flex-wrap border-b border-line bg-panel">
        {stat('생성 함수', s.generated)}
        {stat('통과', s.passed, 'text-ok')}
        {stat('실패', s.failed, s.failed ? 'text-crit' : 'text-text')}
        {stat('오류·미실행', s.error + s.notRun, s.error + s.notRun ? 'text-high' : 'text-text')}
        {stat('테스트 케이스', `${s.testsPassed}/${s.testsTotal}`)}
        {stat('라인 커버리지', pct(s.coverage))}
      </section>
      <div className="flex min-h-0 flex-1 flex-wrap lg:flex-nowrap">
        <aside aria-label="테스트 목록" className="w-full overflow-auto border-r border-line bg-panel lg:w-80 lg:shrink-0">
          <ul className="m-0 list-none p-0">
            {cases.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  aria-current={c.id === current.id ? 'true' : undefined}
                  onClick={() => setSelected(c.id)}
                  className={cx('flex w-full flex-col gap-1 border-0 border-b border-line px-3 py-2 text-left', c.id === current.id ? 'bg-sel' : 'bg-transparent hover:bg-bg')}
                >
                  <span className="flex items-center gap-1.5">
                    <TestStatusBadge status={c.status} />
                    <span className="ml-auto font-mono text-[11px] text-muted">
                      {c.testsPassed}/{c.testsTotal} · {pct(c.coverage)}
                    </span>
                  </span>
                  <span className="font-mono text-[13px] text-text">{c.function}()</span>
                  <span className="truncate font-mono text-[11px] text-muted">
                    {c.path}:{c.lineStart}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </aside>
        <section aria-label="테스트 상세" className="min-h-0 min-w-0 flex-1 overflow-auto bg-panel">
          <Detail key={current.id} t={current} />
        </section>
      </div>
    </>
  )
}
