import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { api, type Issue } from '../api'
import { DiffView } from './CodeViewer'
import { Button, SeverityBadge, SourceTag, Tag } from './ui'

const FP_REASON: Record<string, string> = {
  user: '직접 오탐으로 표시했습니다. 이 프로젝트의 다음 분석에도 적용됩니다.',
  memory: '이전 분석에서 오탐으로 표시한 같은 이슈라 자동으로 오탐 처리했습니다.',
  rule: '이 프로젝트에서 숨긴 규칙이라 자동으로 오탐 처리했습니다.',
  ai: 'AI 가 코드 근거를 들어 오탐으로 판단했습니다. 실제 문제라면 ‘오탐 표시 해제’를 누르세요.',
}

const CONFIDENCE = { low: '낮음', medium: '보통', high: '높음' }

export function IssueDetail({ issue, canReanalyze }: { issue: Issue; canReanalyze: boolean }) {
  const qc = useQueryClient()
  const nav = useNavigate()
  const r = issue.aiReview

  const refresh = (updated: Issue[]) => {
    const byId = new Map(updated.map((u) => [u.id, u]))
    qc.setQueryData<Issue[]>(['issues', issue.analysisId], (list) => list?.map((i) => byId.get(i.id) ?? i))
    qc.invalidateQueries({ queryKey: ['analysis', issue.analysisId] })
    qc.invalidateQueries({ queryKey: ['suppressions'] })
  }
  const triage = useMutation({
    mutationFn: () => api.updateIssueTriage(issue.id, issue.triage === 'open' ? 'false_positive' : 'open'),
    onSuccess: (updated) => refresh([updated]),
  })
  const hideRule = useMutation({
    mutationFn: () => api.suppressRule(issue.id),
    onSuccess: refresh,
  })
  function confirmHideRule() {
    if (window.confirm(`이 프로젝트에서 ‘${issue.title}’ 규칙의 모든 이슈를 오탐으로 처리합니다. 다음 분석에도 적용되며, 프로젝트 화면의 ‘오탐 기억’에서 되돌릴 수 있습니다.`))
      hideRule.mutate()
  }
  const actions = (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => triage.mutate()} disabled={triage.isPending} title={issue.triage === 'open' ? '다음 분석에서도 같은 이슈를 자동으로 오탐 처리합니다' : undefined}>
          {issue.triage === 'open' ? '오탐으로 표시' : '오탐 표시 해제'}
        </Button>
        {issue.source === 'semgrep' && issue.triageBy !== 'rule' && (
          <Button variant="ghost" onClick={confirmHideRule} disabled={hideRule.isPending}>
            이 규칙 숨기기
          </Button>
        )}
      </div>
      {issue.triage === 'open' && <p className="m-0 text-xs text-muted">오탐으로 표시하면 이 프로젝트의 다음 분석에서도 같은 이슈가 자동으로 오탐 처리됩니다.</p>}
      {(triage.isError || hideRule.isError) && (
        <p role="alert" className="m-0 text-crit">
          {((triage.error ?? hideRule.error) as Error).message}
        </p>
      )}
    </div>
  )
  const apply = useMutation({
    mutationFn: () => api.applySuggestion(issue.id),
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ['analyses', a.projectId] })
      nav(`/analyses/${a.id}`)
    },
  })

  function confirmApply() {
    if (window.confirm('제안 수정을 임시 작업 공간에 적용해 재분석합니다. 업로드한 원본 코드는 변경되지 않습니다. 진행할까요?')) apply.mutate()
  }

  const loc = `${issue.path.split('/').at(-1)}:${issue.lineStart}${issue.lineEnd !== issue.lineStart ? `–${issue.lineEnd}` : ''}`

  return (
    <div className="flex flex-col">
      <div className="flex flex-col gap-2.5 border-b border-line p-4">
        <div className="flex flex-wrap items-center gap-1.5">
          <SeverityBadge severity={issue.severity} />
          {issue.cwe && <Tag>{issue.cwe}</Tag>}
          <SourceTag source={issue.source} />
          {issue.triage === 'false_positive' && <Tag>오탐</Tag>}
          <span className="ml-auto font-mono text-xs text-muted">{loc}</span>
        </div>
        <h2 className="m-0 text-base leading-snug font-semibold">{issue.title}</h2>
        <p className="m-0 text-muted">{issue.message}</p>
        <code className="font-mono text-[11px] break-all text-muted">{issue.ruleId}</code>
        {issue.triage === 'false_positive' && (
          <p className="m-0 bg-subtle px-2.5 py-1.5 text-xs text-muted">{FP_REASON[issue.triageBy ?? 'user']}</p>
        )}
        {issue.source === 'osv' && (
          <p className="m-0 bg-subtle px-2.5 py-1.5 text-xs text-muted">
            의존성 이름·버전을 공개 취약점 DB(osv.dev)에 조회한 결과입니다. 실제 코드에서 취약한 기능을 쓰는지는 확인하지 않았습니다.
          </p>
        )}
        {issue.source === 'llm' && (
          <p className="m-0 bg-med-bg px-2.5 py-1.5 text-xs text-med">정적 분석 규칙이 아닌 AI가 단독으로 지적한 항목입니다. 오탐일 수 있으니 직접 확인하세요.</p>
        )}
      </div>

      {r ? (
        <>
          <div className="flex flex-col gap-3 border-b border-line p-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className="m-0 text-xs font-semibold tracking-wide text-muted">AI 리뷰</h3>
              <span className="text-[11px] text-muted">검토 필요 · 자동 적용 안 됨 · 확신도 {CONFIDENCE[r.confidence]}</span>
            </div>
            <dl className="m-0 grid grid-cols-[56px_minmax(0,1fr)] gap-x-3 gap-y-2">
              <dt className="text-muted">원인</dt>
              <dd className="m-0">{r.cause}</dd>
              <dt className="text-muted">영향</dt>
              <dd className="m-0">{r.impact}</dd>
              <dt className="text-muted">조건</dt>
              <dd className="m-0">{r.condition}</dd>
              <dt className="text-muted">개선</dt>
              <dd className="m-0">{r.recommendation}</dd>
            </dl>
            {r.falsePositiveLikely && issue.triageBy !== 'ai' && (
              <p className="m-0 bg-med-bg px-2.5 py-1.5 text-xs text-med">AI 판단: 오탐일 가능성이 있습니다. 코드를 확인하고 맞다면 ‘오탐으로 표시’하세요.</p>
            )}
            <span className="font-mono text-[11px] text-muted">model: {r.modelName}</span>
          </div>
          <div className="flex flex-col gap-2.5 p-4">
            <h3 className="m-0 text-xs font-semibold tracking-wide text-muted">제안 수정</h3>
            {r.patch ? <DiffView patch={r.patch} /> : <p className="m-0 text-muted">자동 수정안이 없습니다. 개선 방향을 참고해 직접 수정하세요.</p>}
            <div className="flex flex-wrap gap-2 pt-1">
              {r.patch && (
                <Button variant="primary" onClick={confirmApply} disabled={!canReanalyze || apply.isPending} title={canReanalyze ? undefined : '진행 중인 분석이 끝난 뒤 사용할 수 있습니다.'}>
                  {apply.isPending ? '재분석 준비 중…' : '적용 후 재분석'}
                </Button>
              )}
            </div>
            {r.patch && <p className="m-0 text-xs text-muted">원본은 그대로 두고 임시 작업 공간에서 재분석합니다.</p>}
            {apply.isError && (
              <p role="alert" className="m-0 text-crit">
                {(apply.error as Error).message}
              </p>
            )}
            {actions}
          </div>
        </>
      ) : (
        <div className="flex flex-col gap-3 p-4">
          <p className="m-0 text-muted">이 분석은 AI 리뷰 없이 실행되었습니다.</p>
          {actions}
        </div>
      )}
    </div>
  )
}
