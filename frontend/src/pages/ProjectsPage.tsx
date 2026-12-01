import { useRef, useState, type DragEvent, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, isRunning, type Project } from '../api'
import { SeverityBar, SeverityLegend } from '../components/SeverityBar'
import { Button, Empty, ErrorState, Field, Loading, Panel, StatusBadge } from '../components/ui'
import { cx } from '../lib/styles'
import { formatBytes, formatCount, formatRelative } from '../lib/format'
import { UPLOAD_LIMITS, parseGithubUrl, validateProjectName, validateZipFile } from '../lib/validation'

type SourceMode = 'zip' | 'github'

function guessName(mode: SourceMode, file: File | null, url: string): string {
  if (mode === 'zip' && file) return file.name.replace(/\.zip$/i, '')
  if (mode === 'github') {
    const p = parseGithubUrl(url)
    if (p.ok) return p.value.repo
  }
  return ''
}

function NewProject() {
  const qc = useQueryClient()
  const nav = useNavigate()
  const inputRef = useRef<HTMLInputElement>(null)
  const [mode, setMode] = useState<SourceMode>('zip')
  const [file, setFile] = useState<File | null>(null)
  const [url, setUrl] = useState('')
  const [name, setName] = useState('')
  const [dragging, setDragging] = useState(false)
  const [errors, setErrors] = useState<{ source?: string | null; name?: string | null }>({})

  const create = useMutation({
    mutationFn: async () => {
      const finalName = name.trim() || guessName(mode, file, url)
      const project = await api.createProject({ name: finalName })
      try {
        return mode === 'zip' ? await api.uploadZip(project.id, file!) : await api.importGithub(project.id, url)
      } catch (e) {
        // 소스 등록에 실패하면 빈 프로젝트를 남기지 않는다.
        await api.deleteProject(project.id).catch(() => undefined)
        throw e
      }
    },
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ['projects'] })
      nav(`/projects/${p.id}`)
    },
  })

  function pick(f: File | null) {
    setFile(f)
    setErrors((e) => ({ ...e, source: f ? validateZipFile(f) : null }))
  }

  function onDrop(e: DragEvent) {
    e.preventDefault()
    setDragging(false)
    setMode('zip')
    pick(e.dataTransfer.files[0] ?? null)
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    const source =
      mode === 'zip' ? (file ? validateZipFile(file) : 'ZIP 파일을 선택하세요.') : (() => {
        const p = parseGithubUrl(url)
        return p.ok ? null : p.error
      })()
    const finalName = name.trim() || guessName(mode, file, url)
    const nameErr = source ? null : validateProjectName(finalName)
    setErrors({ source, name: nameErr })
    if (source || nameErr) return
    create.mutate()
  }

  const tab = (m: SourceMode, label: string) => (
    <button
      type="button"
      role="tab"
      aria-selected={mode === m}
      onClick={() => {
        setMode(m)
        setErrors({})
      }}
      className={cx('h-9 border-0 border-b-2 bg-transparent px-3', mode === m ? 'border-text font-medium text-text' : 'border-transparent text-muted')}
    >
      {label}
    </button>
  )

  return (
    <Panel>
      <form onSubmit={submit} noValidate>
        <div role="tablist" aria-label="소스 가져오기 방식" className="flex border-b border-line px-2">
          {tab('zip', 'ZIP 업로드')}
          {tab('github', '공개 GitHub 저장소')}
        </div>
        <div className="flex flex-wrap items-start gap-4 p-4">
          <div className="flex min-w-0 flex-[2_1_320px] flex-col gap-1">
            {mode === 'zip' ? (
              <>
                <span className="text-xs font-semibold text-muted">소스코드</span>
                <button
                  type="button"
                  onClick={() => inputRef.current?.click()}
                  onDragOver={(e) => {
                    e.preventDefault()
                    setDragging(true)
                  }}
                  onDragLeave={() => setDragging(false)}
                  onDrop={onDrop}
                  className={cx(
                    'flex min-h-16 items-center justify-center gap-2 border border-dashed px-3 text-muted',
                    dragging ? 'border-text bg-subtle' : errors.source ? 'border-crit bg-bg' : 'border-line bg-bg',
                  )}
                >
                  <svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
                    <path d="M8 10.5V2.5M4.5 6 8 2.5 11.5 6M2.5 10.5v3h11v-3" />
                  </svg>
                  {file ? (
                    <span className="font-mono text-text">
                      {file.name} <span className="text-muted">· {formatBytes(file.size)}</span>
                    </span>
                  ) : (
                    <span>ZIP 파일을 끌어다 놓거나 선택 · 최대 {UPLOAD_LIMITS.maxZipBytes / 1024 / 1024} MB</span>
                  )}
                </button>
                <input
                  ref={inputRef}
                  type="file"
                  accept=".zip,application/zip"
                  className="sr-only"
                  tabIndex={-1}
                  aria-label="ZIP 파일 선택"
                  onChange={(e) => pick(e.target.files?.[0] ?? null)}
                />
                {errors.source ? (
                  <span role="alert" className="text-xs text-crit">
                    {errors.source}
                  </span>
                ) : (
                  <span className="text-xs text-muted">Python, JavaScript/TypeScript, Java, HTML 과 설정·의존성 파일을 분석합니다. 그 밖의 텍스트 파일은 비밀값만 검사합니다. .env 값은 가려서 저장하고, 실행 파일이 포함된 ZIP은 거부됩니다.</span>
                )}
              </>
            ) : (
              <Field
                label="저장소 URL"
                type="url"
                placeholder="https://github.com/owner/repo"
                className="font-mono"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                error={errors.source}
                hint="기본 브랜치의 최신 커밋을 가져옵니다. 브랜치 지정: …/tree/브랜치이름. 비공개 저장소는 지원하지 않습니다."
              />
            )}
          </div>
          <Field
            label="프로젝트 이름"
            className="flex-[1_1_200px]"
            placeholder={guessName(mode, file, url) || 'my-project'}
            value={name}
            onChange={(e) => setName(e.target.value)}
            error={errors.name}
            hint="비우면 파일·저장소 이름을 사용합니다."
          />
          <div className="flex flex-[0_0_auto] flex-col gap-1">
            <span className="text-xs text-transparent select-none" aria-hidden="true">
              .
            </span>
            <Button type="submit" variant="primary" className="h-9" disabled={create.isPending}>
              {create.isPending ? '가져오는 중…' : '프로젝트 만들기'}
            </Button>
          </div>
        </div>
        {create.isError && (
          <p role="alert" className="m-0 border-t border-line bg-crit-bg px-4 py-2 text-crit">
            {(create.error as Error).message}
          </p>
        )}
      </form>
    </Panel>
  )
}

function sourceLabel(p: Project) {
  if (!p.source) return '—'
  return p.source.type === 'zip' ? 'zip' : p.source.url.replace('https://', '')
}

function ProjectTable({ projects }: { projects: Project[] }) {
  if (projects.length === 0) return <Empty title="아직 프로젝트가 없습니다">위에서 ZIP을 올리거나 GitHub 저장소를 가져오세요.</Empty>
  const th = 'border-b border-line px-4 py-2.5 text-left text-xs font-medium text-muted'
  const td = 'border-b border-line px-4 py-3 align-middle'
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[820px] border-collapse">
        <thead>
          <tr>
            <th className={th}>이름</th>
            <th className={th}>소스</th>
            <th className={th}>최근 분석</th>
            <th className={cx(th, 'w-64')}>이슈 분포</th>
            <th className={cx(th, 'text-right')}>이슈</th>
            <th className={cx(th, 'text-right')}>업데이트</th>
          </tr>
        </thead>
        <tbody>
          {projects.map((p) => (
            <tr key={p.id} className="hover:bg-bg">
              <td className={td}>
                <Link to={`/projects/${p.id}`} className="font-medium text-text no-underline hover:underline">
                  {p.name}
                </Link>
                <div className="font-mono text-[11px] text-muted">
                  {p.fileCount} files · {formatCount(p.lineCount)} loc
                </div>
              </td>
              <td className={cx(td, 'max-w-60 truncate font-mono text-xs text-muted')}>{sourceLabel(p)}</td>
              <td className={td}>{p.latestAnalysis ? <StatusBadge status={p.latestAnalysis.status} /> : <span className="text-muted">분석 전</span>}</td>
              <td className={td}>{p.latestAnalysis?.status === 'COMPLETED' ? <SeverityBar counts={p.latestAnalysis.severityCounts} /> : <span className="text-muted">—</span>}</td>
              <td className={cx(td, 'text-right font-mono')}>{p.latestAnalysis?.status === 'COMPLETED' ? p.latestAnalysis.issueCount : '—'}</td>
              <td className={cx(td, 'text-right font-mono text-xs text-muted')}>{formatRelative(p.updatedAt)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function ProjectsPage() {
  const q = useQuery({
    queryKey: ['projects'],
    queryFn: api.listProjects,
    refetchInterval: (query) => (query.state.data?.some((p) => p.latestAnalysis && isRunning(p.latestAnalysis.status)) ? 2000 : false),
  })
  return (
    <main className="mx-auto box-border flex w-full max-w-6xl flex-col gap-6 px-4 py-8 sm:px-6">
      <div className="flex flex-col gap-1">
        <h1 className="m-0 text-[22px] font-semibold tracking-tight">프로젝트</h1>
        <p className="m-0 text-muted">Python 소스코드를 업로드하거나 공개 GitHub 저장소를 가져와 분석합니다.</p>
      </div>
      <NewProject />
      <Panel>{q.isPending ? <Loading /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : <ProjectTable projects={q.data} />}</Panel>
      <SeverityLegend />
    </main>
  )
}
