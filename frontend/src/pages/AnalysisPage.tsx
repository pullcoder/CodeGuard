import { useMemo, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { SEVERITIES, api, isRunning, type Analysis, type AnalysisStatus, type Issue, type Severity, type SourceFile } from '../api'
import { CodeViewer } from '../components/CodeViewer'
import { IssueDetail } from '../components/IssueDetail'
import { RepoOverview } from '../components/RepoOverview'
import { TestsPanel } from '../components/TestsPanel'
import { Button, Empty, ErrorState, Loading, SeverityBadge, StatusBadge } from '../components/ui'
import { SEV_DOT, SEV_ROW, SEV_TEXT, cx } from '../lib/styles'
import { SEVERITY_LABEL, SEVERITY_RANK, STATUS_LABEL, formatDateTime, formatDuration } from '../lib/format'
import { buildTree } from '../lib/tree'

const sortIssues = (list: Issue[]) =>
  [...list].sort((a, b) => SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity] || a.path.localeCompare(b.path) || a.lineStart - b.lineStart)

/* ---------- 진행 상태 ---------- */

function Progress({ analysis }: { analysis: Analysis }) {
  const qc = useQueryClient()
  const steps: AnalysisStatus[] = [
    'PENDING',
    'PREPROCESSING',
    'STATIC_ANALYSIS',
    ...(analysis.options.aiReview ? (['AI_ANALYSIS'] as AnalysisStatus[]) : []),
    ...(analysis.options.generateTests ? (['TEST_GENERATION', 'TEST_EXECUTION'] as AnalysisStatus[]) : []),
  ]
  const current = steps.indexOf(analysis.status)
  const cancel = useMutation({
    mutationFn: () => api.cancelAnalysis(analysis.id),
    onSuccess: (a) => qc.setQueryData(['analysis', a.id], a),
  })
  return (
    <div className="mx-auto w-full max-w-xl px-4 py-12">
      <h2 className="m-0 mb-1 text-lg font-semibold">분석 진행 중</h2>
      <p className="m-0 mb-6 text-muted">격리된 환경에서 분석합니다. 이 페이지를 닫아도 분석은 계속됩니다.</p>
      <ol className="m-0 flex list-none flex-col border border-line bg-panel p-0" aria-label="분석 단계">
        {steps.map((s, i) => {
          const state = i < current ? 'done' : i === current ? 'active' : 'todo'
          return (
            <li key={s} aria-current={state === 'active' ? 'step' : undefined} className="flex items-center gap-3 border-b border-line px-4 py-3 last:border-b-0">
              <span className={cx('size-2', state === 'done' ? 'bg-ok' : state === 'active' ? 'animate-pulse bg-low' : 'bg-line')} />
              <span className={cx('flex-1', state === 'todo' && 'text-muted')}>{STATUS_LABEL[s]}</span>
              <span className="font-mono text-[11px] text-muted">{state === 'done' ? 'done' : state === 'active' ? 'running' : ''}</span>
            </li>
          )
        })}
      </ol>
      <div className="mt-4 flex items-center gap-3">
        <Button variant="danger" onClick={() => cancel.mutate()} disabled={cancel.isPending}>
          분석 취소
        </Button>
        {cancel.isError && (
          <span role="alert" className="text-crit">
            {(cancel.error as Error).message}
          </span>
        )}
      </div>
    </div>
  )
}

/* ---------- 요약 ---------- */

function Summary({ analysis, filter, onFilter }: { analysis: Analysis; filter: Severity | null; onFilter: (s: Severity | null) => void }) {
  return (
    <section aria-label="심각도 요약" className="flex flex-wrap border-b border-line bg-panel">
      {SEVERITIES.map((s) => (
        <button
          key={s}
          type="button"
          aria-pressed={filter === s}
          onClick={() => onFilter(filter === s ? null : s)}
          className={cx(
            'flex min-w-[120px] flex-[1_1_120px] flex-col gap-0.5 border-0 border-r border-line px-4 py-3 text-left',
            filter === s ? SEV_ROW[s] : 'bg-transparent hover:bg-bg',
          )}
        >
          <span className="flex items-center gap-1.5 text-xs text-muted">
            <span className={cx('size-2', SEV_DOT[s])} />
            {SEVERITY_LABEL[s]}
          </span>
          <span className="font-mono text-[22px] font-medium text-text">{analysis.severityCounts[s]}</span>
        </button>
      ))}
      <div className="flex flex-[1_1_220px] flex-col gap-0.5 px-4 py-3">
        <span className="text-xs text-muted">분석 파일 · 탐지 출처</span>
        <span className="pt-1.5 font-mono text-[13px]">
          {analysis.fileCount} files · semgrep {analysis.sourceCounts.semgrep} · llm {analysis.sourceCounts.llm}
          {analysis.depScan && (
            <span className={analysis.depScan.status === 'failed' ? 'text-crit' : undefined}>
              {' · '}
              {analysis.depScan.status === 'ok' ? `CVE ${analysis.depScan.vulnerable}/${analysis.depScan.packages} pkgs` : 'CVE 조회 실패'}
            </span>
          )}
          {analysis.falsePositiveCount ? <span className="text-muted"> · 오탐 제외 {analysis.falsePositiveCount}</span> : null}
        </span>
      </div>
    </section>
  )
}

function Comparison({ analysis }: { analysis: Analysis }) {
  const q = useQuery({ queryKey: ['comparison', analysis.id], queryFn: () => api.compareWithParent(analysis.id) })
  if (!q.data) return null
  const c = q.data
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-line bg-panel px-4 py-2 text-xs">
      <span className="text-muted">
        제안 적용 후 재분석 ·{' '}
        <Link to={`/analyses/${c.baseAnalysisId}`} className="font-mono">
          이전 분석
        </Link>{' '}
        대비
      </span>
      <span className="font-mono text-ok">해결 {c.resolved.length}</span>
      <span className={cx('font-mono', c.introduced.length ? 'text-crit' : 'text-muted')}>신규 {c.introduced.length}</span>
      <span className="font-mono text-muted">유지 {c.unchanged}</span>
      {c.resolved.length > 0 && <span className="text-muted">해결: {c.resolved.map((i) => `${i.title} (${i.path.split('/').at(-1)}:${i.lineStart})`).join(', ')}</span>}
      {c.introduced.length > 0 && <span className="text-crit">새로 생긴 이슈를 확인하세요.</span>}
    </div>
  )
}

/* ---------- 왼쪽 패널 ---------- */

function FilesPane({ files, issues, fileId, onPick }: { files: SourceFile[]; issues: Issue[]; fileId: string | null; onPick: (id: string) => void }) {
  const tree = useMemo(() => buildTree(files), [files])
  const unanalyzed = useMemo(() => new Set(files.filter((f) => f.analyzed === false).map((f) => f.id)), [files])
  const stats = useMemo(() => {
    const m = new Map<string, { count: number; worst: Severity }>()
    for (const i of issues) {
      if (i.triage === 'false_positive') continue
      const s = m.get(i.fileId)
      if (!s) m.set(i.fileId, { count: 1, worst: i.severity })
      else {
        s.count++
        if (SEVERITY_RANK[i.severity] < SEVERITY_RANK[s.worst]) s.worst = i.severity
      }
    }
    return m
  }, [issues])
  return (
    <ul className="m-0 list-none py-1.5 pl-0">
      {tree.map((n) => {
        const st = n.fileId ? stats.get(n.fileId) : undefined
        return (
          <li key={n.path}>
            {n.isDir ? (
              <div className="flex min-h-7 items-center px-3 font-mono text-xs text-muted" style={{ paddingLeft: 12 + n.depth * 14 }}>
                {n.name}/
              </div>
            ) : (
              <button
                type="button"
                aria-current={n.fileId === fileId ? 'true' : undefined}
                onClick={() => onPick(n.fileId!)}
                className={cx('flex min-h-7 w-full items-center gap-1.5 border-0 pr-3 text-left font-mono text-xs text-text', n.fileId === fileId ? 'bg-sel' : 'bg-transparent hover:bg-bg')}
                style={{ paddingLeft: 12 + n.depth * 14 }}
              >
                <span className={cx('flex-1 truncate', n.fileId && unanalyzed.has(n.fileId) && 'text-muted')}>{n.name}</span>
                {n.fileId && unanalyzed.has(n.fileId) && !st && (
                  <span className="text-[10px] text-muted" title="규칙·AI 분석 미지원 언어 (비밀값 검사만 적용)">
                    미분석
                  </span>
                )}
                {st && <span className={cx('px-1.5 text-[11px]', SEV_ROW[st.worst], SEV_TEXT[st.worst])}>{st.count}</span>}
              </button>
            )}
          </li>
        )
      })}
    </ul>
  )
}

function IssueRow({ i, selectedId, onPick }: { i: Issue; selectedId: string | null; onPick: (i: Issue) => void }) {
  return (
    <li>
      <button
        type="button"
        aria-current={i.id === selectedId ? 'true' : undefined}
        onClick={() => onPick(i)}
        className={cx(
          'flex w-full flex-col gap-1 border-0 border-b border-line px-3 py-2 text-left',
          i.id === selectedId ? 'bg-sel' : 'bg-transparent hover:bg-bg',
          i.triage === 'false_positive' && 'opacity-55',
        )}
      >
        <span className="flex items-center gap-1.5">
          <SeverityBadge severity={i.severity} />
          {i.source !== 'semgrep' && <span className="font-mono text-[11px] text-muted">{i.source === 'osv' ? 'cve' : 'llm'}</span>}
          {i.triage === 'false_positive' && <span className="font-mono text-[11px] text-muted">오탐</span>}
          <span className="ml-auto truncate font-mono text-[11px] text-muted">
            {i.path.split('/').at(-1)}:{i.lineStart}
          </span>
        </span>
        <span className={cx('text-[13px] text-text', i.triage === 'false_positive' && 'line-through')}>{i.title}</span>
      </button>
    </li>
  )
}

function IssuesPane({ issues, selectedId, onPick, grouped }: { issues: Issue[]; selectedId: string | null; onPick: (i: Issue) => void; grouped: boolean }) {
  if (issues.length === 0) return <Empty title="조건에 맞는 이슈가 없습니다" />
  if (!grouped)
    return (
      <ul className="m-0 list-none py-1 pl-0">
        {issues.map((i) => (
          <IssueRow key={i.id} i={i} selectedId={selectedId} onPick={onPick} />
        ))}
      </ul>
    )
  // 같은 규칙끼리 묶어 접어서 보여준다 (반복되는 지적이 많을 때)
  const groups = new Map<string, Issue[]>()
  for (const i of issues) groups.set(i.ruleId, [...(groups.get(i.ruleId) ?? []), i])
  return (
    <div className="py-1">
      {[...groups.values()].map((list) => (
        <details key={list[0].ruleId} open={list.some((i) => i.id === selectedId)} className="border-b border-line">
          <summary className="flex cursor-pointer items-center gap-1.5 px-3 py-2">
            <SeverityBadge severity={list[0].severity} />
            <span className="flex-1 truncate text-[13px]">{list[0].title}</span>
            <span className="font-mono text-[11px] text-muted">{list.length}</span>
          </summary>
          <ul className="m-0 list-none border-t border-line bg-bg py-0 pl-0">
            {list.map((i) => (
              <IssueRow key={i.id} i={i} selectedId={selectedId} onPick={onPick} />
            ))}
          </ul>
        </details>
      ))}
    </div>
  )
}

/* ---------- 페이지 ---------- */

function Workspace({ analysis }: { analysis: Analysis }) {
  const [params, setParams] = useSearchParams()
  const [leftTab, setLeftTab] = useState<'files' | 'issues'>('files')
  const [sevFilter, setSevFilter] = useState<Severity | null>(null)
  const [hideFp, setHideFp] = useState(true)
  const [groupByRule, setGroupByRule] = useState(false)

  const files = useQuery({ queryKey: ['analysisFiles', analysis.id], queryFn: () => api.listAnalysisFiles(analysis.id) })
  const issues = useQuery({ queryKey: ['issues', analysis.id], queryFn: () => api.listIssues(analysis.id) })
  const sorted = useMemo(() => sortIssues(issues.data ?? []), [issues.data])

  const issueId = params.get('issue')
  const selected = sorted.find((i) => i.id === issueId) ?? null
  const firstFile = sorted[0]?.fileId ?? files.data?.find((f) => f.path.endsWith('.py') && f.lineCount > 0)?.id ?? null
  const fileId = params.get('file') ?? selected?.fileId ?? firstFile
  const file = files.data?.find((f) => f.id === fileId) ?? null

  const content = useQuery({
    queryKey: ['content', analysis.id, fileId],
    queryFn: () => api.getAnalysisFileContent(analysis.id, fileId!),
    enabled: !!fileId,
  })

  const visible = sorted.filter((i) => (!sevFilter || i.severity === sevFilter) && (!hideFp || i.triage === 'open'))
  const fileIssues = sorted.filter((i) => i.fileId === fileId)
  const detail = selected ?? fileIssues[0] ?? null

  const pickIssue = (i: Issue) => setParams({ file: i.fileId, issue: i.id }, { replace: true })
  const pickFile = (id: string) => {
    const first = sorted.find((i) => i.fileId === id)
    setParams(first ? { file: id, issue: first.id } : { file: id }, { replace: true })
  }

  if (files.isError || issues.isError) return <ErrorState error={files.error ?? issues.error} onRetry={() => (files.refetch(), issues.refetch())} />
  if (files.isPending || issues.isPending) return <Loading />

  const tabBtn = (t: typeof leftTab, label: string) => (
    <button
      type="button"
      role="tab"
      aria-selected={leftTab === t}
      onClick={() => setLeftTab(t)}
      className={cx('h-[34px] flex-1 border-0 border-b-2 bg-transparent', leftTab === t ? 'border-text font-medium text-text' : 'border-transparent text-muted')}
    >
      {label}
    </button>
  )

  return (
    <>
      <Summary
        analysis={analysis}
        filter={sevFilter}
        onFilter={(s) => {
          setSevFilter(s)
          if (s) setLeftTab('issues')
        }}
      />
      <RepoOverview
        analysis={analysis}
        onOpenPath={(path) => {
          const f = files.data.find((x) => x.path === path) ?? files.data.find((x) => x.path.startsWith(path.replace(/\/$/, '') + '/'))
          if (f) {
            setLeftTab('files')
            pickFile(f.id)
          }
        }}
      />
      <Comparison analysis={analysis} />
      <div className="flex min-h-0 flex-1 flex-wrap lg:flex-nowrap">
        <aside aria-label="탐색" className="flex w-full flex-col border-r border-line bg-panel lg:w-64 lg:shrink-0">
          <div role="tablist" aria-label="파일 또는 이슈" className="flex border-b border-line">
            {tabBtn('files', '파일')}
            {tabBtn('issues', `이슈 ${analysis.issueCount}`)}
          </div>
          {leftTab === 'issues' && (
            <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2 text-xs">
              <span className="text-muted">{sevFilter ? SEVERITY_LABEL[sevFilter] : '전체'}</span>
              {sevFilter && (
                <button type="button" onClick={() => setSevFilter(null)} className="border-0 bg-transparent p-0 text-low underline">
                  필터 해제
                </button>
              )}
              <label className="ml-auto flex items-center gap-1 text-muted">
                <input type="checkbox" checked={groupByRule} onChange={(e) => setGroupByRule(e.target.checked)} />
                규칙별
              </label>
              <label className="flex items-center gap-1 text-muted">
                <input type="checkbox" checked={hideFp} onChange={(e) => setHideFp(e.target.checked)} />
                오탐 숨김
              </label>
            </div>
          )}
          <div className="max-h-80 min-h-0 flex-1 overflow-auto lg:max-h-none">
            {leftTab === 'files' ? (
              <FilesPane files={files.data} issues={sorted} fileId={fileId} onPick={pickFile} />
            ) : (
              <IssuesPane issues={visible} selectedId={detail?.id ?? null} onPick={pickIssue} grouped={groupByRule} />
            )}
          </div>
        </aside>

        <section aria-label="코드 뷰어" className="flex min-h-0 min-w-0 flex-[999_1_480px] flex-col bg-panel">
          <div className="flex h-[34px] shrink-0 items-center gap-3 overflow-hidden border-b border-line px-4 font-mono text-xs">
            <span className="truncate">{file?.path ?? '파일 없음'}</span>
            {file && (
              <span className="shrink-0 text-muted">
                {file.language} · {file.lineCount} lines · sha {file.checksum.slice(0, 7)}
              </span>
            )}
          </div>
          <div className="max-h-[60vh] min-h-0 flex-1 overflow-auto lg:max-h-none">
            {!fileId ? (
              <Empty title="표시할 파일이 없습니다" />
            ) : content.isPending ? (
              <Loading />
            ) : content.isError ? (
              <ErrorState error={content.error} onRetry={() => content.refetch()} />
            ) : (
              <CodeViewer content={content.data.content} issues={fileIssues} selectedId={detail?.id ?? null} onSelect={(id) => pickIssue(sorted.find((i) => i.id === id)!)} />
            )}
          </div>
        </section>

        <aside aria-label="이슈 상세" className="min-h-0 w-full overflow-auto border-l border-line bg-panel lg:w-[400px] lg:shrink-0 xl:w-[440px]">
          {detail ? (
            <IssueDetail key={detail.id} issue={detail} canReanalyze={!isRunning(analysis.status)} />
          ) : (
            <Empty title={analysis.issueCount === 0 ? '탐지된 이슈가 없습니다' : '이 파일에는 이슈가 없습니다'}>
              {analysis.issueCount === 0 ? '설정된 규칙 기준으로 문제가 발견되지 않았습니다.' : '왼쪽에서 다른 파일이나 이슈를 선택하세요.'}
            </Empty>
          )}
        </aside>
      </div>
    </>
  )
}

function Results({ analysis }: { analysis: Analysis }) {
  const [view, setView] = useState<'issues' | 'tests'>('issues')
  if (!analysis.options.generateTests) return <Workspace analysis={analysis} />
  const tab = (v: typeof view, label: string) => (
    <button
      type="button"
      role="tab"
      aria-selected={view === v}
      onClick={() => setView(v)}
      className={cx('h-9 border-0 border-b-2 bg-transparent px-3', view === v ? 'border-text font-medium text-text' : 'border-transparent text-muted')}
    >
      {label}
    </button>
  )
  return (
    <>
      <div role="tablist" aria-label="결과 보기" className="flex border-b border-line bg-panel px-2">
        {tab('issues', `코드 이슈 ${analysis.issueCount}`)}
        {tab('tests', `테스트${analysis.testCoverage != null ? ` · 커버리지 ${analysis.testCoverage}%` : ''}`)}
      </div>
      {view === 'issues' ? <Workspace analysis={analysis} /> : <TestsPanel analysis={analysis} />}
    </>
  )
}

export function AnalysisPage() {
  const { analysisId = '' } = useParams()
  const nav = useNavigate()
  const qc = useQueryClient()
  const analysis = useQuery({
    queryKey: ['analysis', analysisId],
    queryFn: () => api.getAnalysis(analysisId),
    refetchInterval: (q) => (q.state.data && isRunning(q.state.data.status) ? 1000 : false),
  })
  const a = analysis.data
  const project = useQuery({ queryKey: ['project', a?.projectId], queryFn: () => api.getProject(a!.projectId), enabled: !!a })

  const rerun = useMutation({
    mutationFn: () => api.createAnalysis(a!.projectId, a!.options),
    onSuccess: (n) => {
      qc.invalidateQueries({ queryKey: ['analyses', n.projectId] })
      nav(`/analyses/${n.id}`)
    },
  })

  if (analysis.isPending) return <Loading />
  if (analysis.isError) return <ErrorState error={analysis.error} onRetry={() => analysis.refetch()} />
  const done = a!.status === 'COMPLETED'

  return (
    <div className="flex min-h-full flex-col lg:h-full">
      <div className="flex min-h-11 flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-panel px-4 py-1.5">
        <nav aria-label="경로" className="flex items-center gap-1.5 text-muted">
          <Link to="/projects" className="text-muted no-underline hover:underline">
            프로젝트
          </Link>
          <span aria-hidden="true">/</span>
          <Link to={`/projects/${a!.projectId}`} className="text-muted no-underline hover:underline">
            {project.data?.name ?? '…'}
          </Link>
          <span aria-hidden="true">/</span>
          <span className="font-medium text-text">분석 #{a!.number}</span>
        </nav>
        <StatusBadge status={a!.status} />
        <span className="font-mono text-xs text-muted">
          {formatDateTime(a!.createdAt)} · {formatDuration(a!.durationMs)}
        </span>
        <div className="ml-auto flex flex-wrap gap-2">
          {done && (
            <Link to={`/analyses/${a!.id}/report`} className="inline-flex h-8 items-center rounded-xs border border-line bg-panel px-3 text-text no-underline hover:bg-subtle">
              보고서
            </Link>
          )}
          {!isRunning(a!.status) && (
            <Button variant="primary" onClick={() => rerun.mutate()} disabled={rerun.isPending}>
              재분석
            </Button>
          )}
        </div>
      </div>
      {rerun.isError && (
        <p role="alert" className="m-0 bg-crit-bg px-4 py-2 text-crit">
          {(rerun.error as Error).message}
        </p>
      )}

      {isRunning(a!.status) ? (
        <Progress analysis={a!} />
      ) : a!.status === 'FAILED' ? (
        <Empty title="분석에 실패했습니다">{a!.error ?? '알 수 없는 오류'}</Empty>
      ) : a!.status === 'CANCELLED' ? (
        <Empty title="취소된 분석입니다">‘재분석’으로 다시 실행할 수 있습니다.</Empty>
      ) : (
        <Results analysis={a!} />
      )}

      <footer className="no-print flex min-h-[26px] flex-wrap items-center gap-x-4 border-t border-line bg-panel px-4 font-mono text-[11px] text-muted">
        <span>
          semgrep {a!.toolVersions.semgrep} · ruleset {a!.toolVersions.ruleset}
        </span>
        <span>ai: {a!.toolVersions.model ?? 'off'}</span>
      </footer>
    </div>
  )
}
