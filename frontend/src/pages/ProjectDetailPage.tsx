import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, isRunning, type Analysis, type Project, type SourceFile, type Suppression } from '../api'
import { SeverityBar } from '../components/SeverityBar'
import { Button, Empty, ErrorState, Field, Loading, Panel, StatusBadge, TextArea } from '../components/ui'
import { cx } from '../lib/styles'
import { formatBytes, formatCount, formatDateTime, formatDuration } from '../lib/format'
import { validateProjectName } from '../lib/validation'

function AnalysisTable({ analyses }: { analyses: Analysis[] }) {
  if (analyses.length === 0) return <Empty title="아직 분석 이력이 없습니다">오른쪽 위 ‘분석 실행’으로 첫 분석을 시작하세요.</Empty>
  const byId = new Map(analyses.map((a) => [a.id, a]))
  const th = 'border-b border-line px-4 py-2.5 text-left text-xs font-medium text-muted'
  const td = 'border-b border-line px-4 py-3'
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[760px] border-collapse">
        <thead>
          <tr>
            <th className={th}>분석</th>
            <th className={th}>상태</th>
            <th className={th}>시작</th>
            <th className={cx(th, 'text-right')}>소요</th>
            <th className={cx(th, 'w-56')}>이슈 분포</th>
            <th className={cx(th, 'text-right')}>이슈</th>
          </tr>
        </thead>
        <tbody>
          {analyses.map((a) => {
            const parent = a.parentAnalysisId ? byId.get(a.parentAnalysisId) : null
            return (
              <tr key={a.id} className="hover:bg-bg">
                <td className={td}>
                  <Link to={`/analyses/${a.id}`} className="font-mono font-medium text-text no-underline hover:underline">
                    #{a.number}
                  </Link>
                  <div className="text-[11px] text-muted">
                    {parent ? `제안 적용 재분석 · #${parent.number} 기반` : a.options.aiReview ? 'Semgrep + AI 리뷰' : 'Semgrep만'}
                    {a.options.generateTests ? ` · 테스트${a.testCoverage != null ? ` ${a.testCoverage}%` : ''}` : ''}
                  </div>
                </td>
                <td className={td}>
                  <StatusBadge status={a.status} />
                </td>
                <td className={cx(td, 'font-mono text-xs text-muted')}>{formatDateTime(a.createdAt)}</td>
                <td className={cx(td, 'text-right font-mono text-xs text-muted')}>{formatDuration(a.durationMs)}</td>
                <td className={td}>{a.status === 'COMPLETED' ? <SeverityBar counts={a.severityCounts} /> : <span className="text-muted">—</span>}</td>
                <td className={cx(td, 'text-right font-mono')}>{a.status === 'COMPLETED' ? a.issueCount : '—'}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function FileTable({ files }: { files: SourceFile[] }) {
  if (files.length === 0) return <Empty title="등록된 소스 파일이 없습니다" />
  const th = 'border-b border-line px-4 py-2.5 text-left text-xs font-medium text-muted'
  const td = 'border-b border-line px-4 py-2 font-mono text-xs'
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] border-collapse">
        <thead>
          <tr>
            <th className={th}>경로</th>
            <th className={th}>종류</th>
            <th className={cx(th, 'text-right')}>줄</th>
            <th className={cx(th, 'text-right')}>크기</th>
            <th className={th}>체크섬</th>
          </tr>
        </thead>
        <tbody>
          {files.map((f) => (
            <tr key={f.id}>
              <td className={td}>{f.path}</td>
              <td className={cx(td, 'text-muted')}>
                {f.language}
                {f.analyzed === false && <span title="규칙·AI 분석 미지원 언어 (비밀값 검사만 적용)"> · 미분석</span>}
              </td>
              <td className={cx(td, 'text-right text-muted')}>{f.lineCount}</td>
              <td className={cx(td, 'text-right text-muted')}>{formatBytes(f.size)}</td>
              <td className={cx(td, 'text-muted')}>{f.checksum.slice(0, 12)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function SuppressionTable({ projectId, rows }: { projectId: string; rows: Suppression[] }) {
  const qc = useQueryClient()
  const del = useMutation({
    mutationFn: (id: string) => api.deleteSuppression(projectId, id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['suppressions', projectId] })
      qc.invalidateQueries({ queryKey: ['issues'] })
      qc.invalidateQueries({ queryKey: ['analysis'] })
      qc.invalidateQueries({ queryKey: ['analyses', projectId] })
    },
  })
  if (rows.length === 0)
    return <Empty title="기억된 오탐이 없습니다">분석 결과에서 ‘오탐으로 표시’하거나 ‘이 규칙 숨기기’를 누르면 여기에 쌓이고, 다음 분석부터 자동으로 적용됩니다.</Empty>
  const th = 'border-b border-line px-4 py-2.5 text-left text-xs font-medium text-muted'
  const td = 'border-b border-line px-4 py-2'
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] border-collapse">
        <thead>
          <tr>
            <th className={th}>종류</th>
            <th className={th}>대상</th>
            <th className={th}>규칙</th>
            <th className={th}>등록</th>
            <th className={th} />
          </tr>
        </thead>
        <tbody>
          {rows.map((s) => (
            <tr key={s.id}>
              <td className={cx(td, 'whitespace-nowrap')}>{s.kind === 'rule' ? '규칙 숨김' : '이슈'}</td>
              <td className={td}>
                <div>{s.title}</div>
                {s.path && <div className="font-mono text-[11px] text-muted">{s.path}</div>}
              </td>
              <td className={cx(td, 'font-mono text-[11px] text-muted')}>{s.ruleId}</td>
              <td className={cx(td, 'font-mono text-xs text-muted')}>{formatDateTime(s.createdAt)}</td>
              <td className={cx(td, 'text-right')}>
                <Button size="sm" onClick={() => del.mutate(s.id)} disabled={del.isPending}>
                  해제
                </Button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="m-0 px-4 py-2 text-xs text-muted">해제하면 이 기억으로 오탐 처리됐던 이슈가 다시 열립니다.</p>
    </div>
  )
}

function EditProject({ project, onClose }: { project: Project; onClose: () => void }) {
  const qc = useQueryClient()
  const [name, setName] = useState(project.name)
  const [description, setDescription] = useState(project.description)
  const [err, setErr] = useState<string | null>(null)
  const m = useMutation({
    mutationFn: () => api.updateProject(project.id, { name, description }),
    onSuccess: (p) => {
      qc.setQueryData(['project', p.id], p)
      qc.invalidateQueries({ queryKey: ['projects'] })
      onClose()
    },
  })
  function submit(e: FormEvent) {
    e.preventDefault()
    const v = validateProjectName(name)
    setErr(v)
    if (!v) m.mutate()
  }
  return (
    <Panel className="p-4">
      <form onSubmit={submit} noValidate className="flex flex-col gap-3">
        <Field label="프로젝트 이름" value={name} onChange={(e) => setName(e.target.value)} error={err} />
        <TextArea label="설명" value={description} maxLength={300} onChange={(e) => setDescription(e.target.value)} />
        {m.isError && (
          <p role="alert" className="m-0 text-crit">
            {(m.error as Error).message}
          </p>
        )}
        <div className="flex gap-2">
          <Button type="submit" variant="primary" disabled={m.isPending}>
            저장
          </Button>
          <Button onClick={onClose}>취소</Button>
        </div>
      </form>
    </Panel>
  )
}

export function ProjectDetailPage() {
  const { projectId = '' } = useParams()
  const nav = useNavigate()
  const qc = useQueryClient()
  const [tab, setTab] = useState<'analyses' | 'files' | 'suppressions'>('analyses')
  const [aiReview, setAiReview] = useState(true)
  const [genTests, setGenTests] = useState(false)
  const [editing, setEditing] = useState(false)

  const project = useQuery({ queryKey: ['project', projectId], queryFn: () => api.getProject(projectId) })
  const analyses = useQuery({
    queryKey: ['analyses', projectId],
    queryFn: () => api.listAnalyses(projectId),
    refetchInterval: (q) => (q.state.data?.some((a) => isRunning(a.status)) ? 1500 : false),
  })
  const files = useQuery({ queryKey: ['files', projectId], queryFn: () => api.listFiles(projectId), enabled: tab === 'files' })
  const sups = useQuery({ queryKey: ['suppressions', projectId], queryFn: () => api.listSuppressions(projectId) })
  const meta = useQuery({ queryKey: ['meta'], queryFn: api.meta, staleTime: 60_000 })
  const aiAvailable = meta.data?.aiAvailable ?? false

  const start = useMutation({
    mutationFn: () => api.createAnalysis(projectId, { aiReview: aiReview && aiAvailable, generateTests: genTests && aiReview && aiAvailable }),
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ['analyses', projectId] })
      qc.invalidateQueries({ queryKey: ['projects'] })
      nav(`/analyses/${a.id}`)
    },
  })
  const remove = useMutation({
    mutationFn: () => api.deleteProject(projectId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['projects'] })
      nav('/projects', { replace: true })
    },
  })

  if (project.isPending) return <Loading />
  if (project.isError) return <ErrorState error={project.error} onRetry={() => project.refetch()} />
  const p = project.data
  const running = analyses.data?.some((a) => isRunning(a.status)) ?? false

  function confirmDelete() {
    if (window.confirm(`‘${p.name}’ 프로젝트와 모든 분석 이력을 삭제합니다. 되돌릴 수 없습니다.`)) remove.mutate()
  }

  const tabBtn = (t: typeof tab, label: string) => (
    <button
      type="button"
      role="tab"
      aria-selected={tab === t}
      onClick={() => setTab(t)}
      className={cx('h-9 border-0 border-b-2 bg-transparent px-3', tab === t ? 'border-text font-medium text-text' : 'border-transparent text-muted')}
    >
      {label}
    </button>
  )

  return (
    <main className="mx-auto box-border flex w-full max-w-6xl flex-col gap-6 px-4 py-8 sm:px-6">
      <nav aria-label="경로" className="flex gap-1.5 text-muted">
        <Link to="/projects" className="text-muted no-underline hover:underline">
          프로젝트
        </Link>
        <span aria-hidden="true">/</span>
        <span className="text-text">{p.name}</span>
      </nav>

      <div className="flex flex-wrap items-end gap-4">
        <div className="flex min-w-0 flex-col gap-1">
          <h1 className="m-0 text-[22px] font-semibold tracking-tight">{p.name}</h1>
          {p.description && <p className="m-0 text-muted">{p.description}</p>}
          <div className="flex flex-wrap gap-x-4 font-mono text-xs text-muted">
            <span>python</span>
            <span>
              {p.fileCount} files · {formatCount(p.lineCount)} loc
            </span>
            <span>
              {p.source?.type === 'github' ? (
                <>
                  {p.source.url.replace('https://', '')} @ {p.source.commit}
                </>
              ) : p.source?.type === 'zip' ? (
                p.source.fileName
              ) : (
                '소스 없음'
              )}
            </span>
          </div>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1.5 text-muted" title={aiAvailable ? undefined : '서버에 LLM이 설정되지 않아 정적 분석만 실행합니다.'}>
            <input type="checkbox" checked={aiReview && aiAvailable} disabled={!aiAvailable} onChange={(e) => setAiReview(e.target.checked)} />
            {aiAvailable ? 'AI 리뷰 포함' : 'AI 리뷰 (LLM 미설정)'}
          </label>
          <label className="flex items-center gap-1.5 text-muted" title="함수별 pytest 를 AI 가 만들고 격리 환경에서 실행합니다. 시간이 더 걸립니다.">
            <input type="checkbox" checked={genTests && aiReview && aiAvailable} disabled={!aiAvailable || !aiReview} onChange={(e) => setGenTests(e.target.checked)} />
            테스트 생성
          </label>
          <Button variant="primary" onClick={() => start.mutate()} disabled={start.isPending || running || p.fileCount === 0}>
            {running ? '분석 진행 중' : '분석 실행'}
          </Button>
          <Button onClick={() => setEditing((v) => !v)}>수정</Button>
          <Button variant="danger" onClick={confirmDelete} disabled={remove.isPending}>
            삭제
          </Button>
        </div>
      </div>
      {(start.isError || remove.isError) && (
        <p role="alert" className="m-0 bg-crit-bg px-3 py-2 text-crit">
          {((start.error ?? remove.error) as Error).message}
        </p>
      )}
      {editing && <EditProject project={p} onClose={() => setEditing(false)} />}

      <Panel>
        <div role="tablist" aria-label="프로젝트 정보" className="flex border-b border-line px-2">
          {tabBtn('analyses', `분석 이력${analyses.data ? ` ${analyses.data.length}` : ''}`)}
          {tabBtn('files', `파일 ${p.fileCount}`)}
          {tabBtn('suppressions', `오탐 기억${sups.data ? ` ${sups.data.length}` : ''}`)}
        </div>
        {tab === 'suppressions' ? (
          sups.isPending ? (
            <Loading />
          ) : sups.isError ? (
            <ErrorState error={sups.error} onRetry={() => sups.refetch()} />
          ) : (
            <SuppressionTable projectId={projectId} rows={sups.data} />
          )
        ) : tab === 'analyses' ? (
          analyses.isPending ? <Loading /> : analyses.isError ? <ErrorState error={analyses.error} onRetry={() => analyses.refetch()} /> : <AnalysisTable analyses={analyses.data} />
        ) : files.isPending ? (
          <Loading />
        ) : files.isError ? (
          <ErrorState error={files.error} onRetry={() => files.refetch()} />
        ) : (
          <FileTable files={files.data} />
        )}
      </Panel>
    </main>
  )
}
