import { useMemo, useRef } from 'react'
import { Link, useParams } from 'react-router'
import { useQueries, useQuery } from '@tanstack/react-query'
import { api } from '../api'
import { Button, Empty, ErrorState, Loading } from '../components/ui'
import { buildReportHtml } from '../lib/reportHtml'

export function ReportPage() {
  const { analysisId = '' } = useParams()
  const frame = useRef<HTMLIFrameElement>(null)
  const analysis = useQuery({ queryKey: ['analysis', analysisId], queryFn: () => api.getAnalysis(analysisId) })
  const a = analysis.data
  const project = useQuery({ queryKey: ['project', a?.projectId], queryFn: () => api.getProject(a!.projectId), enabled: !!a })
  const issues = useQuery({ queryKey: ['issues', analysisId], queryFn: () => api.listIssues(analysisId), enabled: a?.status === 'COMPLETED' })
  const tests = useQuery({ queryKey: ['tests', analysisId], queryFn: () => api.listTests(analysisId), enabled: a?.status === 'COMPLETED' && !!a.options.generateTests })
  const fileIds = useMemo(() => [...new Set((issues.data ?? []).filter((i) => i.triage === 'open').map((i) => i.fileId))], [issues.data])
  const contents = useQueries({
    queries: fileIds.map((fid) => ({ queryKey: ['content', analysisId, fid], queryFn: () => api.getAnalysisFileContent(analysisId, fid) })),
  })

  const ready = project.data && issues.data && contents.every((c) => c.data) && (!a?.options.generateTests || tests.data)
  const html = ready
    ? buildReportHtml(project.data!, a!, issues.data!, Object.fromEntries(contents.map((c) => [c.data!.fileId, c.data!.content])), tests.data ?? null)
    : null

  const err = analysis.error ?? project.error ?? issues.error ?? contents.find((c) => c.error)?.error
  if (err) return <ErrorState error={err} />
  if (a && a.status !== 'COMPLETED') return <Empty title="완료된 분석만 보고서를 만들 수 있습니다" />
  if (!html) return <Loading label="보고서 생성 중" />

  function download() {
    const blob = new Blob([html!], { type: 'text/html;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const el = document.createElement('a')
    el.href = url
    el.download = `codeguard-${project.data!.name}-${a!.number}.html`
    el.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center gap-3 border-b border-line bg-panel px-4 py-2">
        <Link to={`/analyses/${analysisId}`} className="text-muted no-underline hover:underline">
          ← 분석 #{a!.number}
        </Link>
        <span className="font-medium">보고서</span>
        <div className="ml-auto flex gap-2">
          <Button onClick={download}>HTML 다운로드</Button>
          <Button variant="primary" onClick={() => frame.current?.contentWindow?.print()} title="인쇄 창에서 ‘PDF로 저장’을 선택하세요.">
            PDF 저장
          </Button>
        </div>
      </div>
      {/* 스크립트 없는 문서를 격리된 iframe에 표시한다. 인쇄를 위해 same-origin만 허용. */}
      <iframe ref={frame} title="분석 보고서" sandbox="allow-same-origin allow-modals" srcDoc={html} className="min-h-[70vh] w-full flex-1 border-0 bg-white" />
    </div>
  )
}
