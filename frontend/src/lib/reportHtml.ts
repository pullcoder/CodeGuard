import { SEVERITIES, type Analysis, type Issue, type Project, type TestsResponse } from '../api/types'
import { SEVERITY_LABEL, SEVERITY_RANK, formatDateTime, formatDuration } from './format'

export const escapeHtml = (s: string) =>
  s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;')

const SEV_COLOR: Record<string, string> = { CRITICAL: '#B3261E', HIGH: '#B4440B', MEDIUM: '#8A5A00', LOW: '#2457C5', INFO: '#5E5E5A' }

/** 코드 조각: 이슈 줄 앞뒤 2줄 */
function snippet(content: string | undefined, issue: Issue): string {
  if (!content) return ''
  const lines = content.split('\n')
  const from = Math.max(1, issue.lineStart - 2)
  const to = Math.min(lines.length, issue.lineEnd + 2)
  const rows: string[] = []
  for (let n = from; n <= to; n++) {
    const hit = n >= issue.lineStart && n <= issue.lineEnd
    rows.push(`<div class="ln${hit ? ' hit' : ''}"><span class="no">${n}</span><span>${escapeHtml(lines[n - 1] ?? '') || ' '}</span></div>`)
  }
  return `<pre class="code">${rows.join('')}</pre>`
}

/**
 * 독립 실행 가능한 HTML 보고서를 만든다. 모든 값은 이스케이프하며 스크립트를 포함하지 않는다.
 * (브라우저 인쇄 → PDF 저장에도 같은 문서를 사용한다.)
 */
function overviewSection(a: Analysis): string {
  const langs = a.languages ?? []
  const s = a.aiSummary
  const parts: string[] = []
  if (langs.length) {
    const ok = langs.filter((l) => l.analyzed).map((l) => `${escapeHtml(l.language)} ${l.files}`).join(' · ')
    const no = langs.filter((l) => !l.analyzed).map((l) => `${escapeHtml(l.language)} ${l.files}`).join(' · ')
    parts.push(`<p><b>분석 범위</b> ${ok || '—'}${no ? `<br><span class="muted">미분석(비밀값 검사만): ${no}</span>` : ''}</p>`)
  }
  if (s) {
    parts.push(`<p>${escapeHtml(s.summary)}</p>${s.architecture ? `<p class="muted">${escapeHtml(s.architecture)}</p>` : ''}`)
    if (s.riskAreas.length) parts.push(`<p><b>위험 영역</b></p><ul>${s.riskAreas.map((r) => `<li><code>${escapeHtml(r.path)}</code> — ${escapeHtml(r.reason)}</li>`).join('')}</ul>`)
    if (s.recommendations.length) parts.push(`<p><b>우선 조치</b></p><ol>${s.recommendations.map((r) => `<li>${escapeHtml(r)}</li>`).join('')}</ol>`)
    parts.push('<p class="note">저장소 요약은 AI 가 생성했으며 검토가 필요합니다.</p>')
  }
  return parts.length ? `<h2>저장소 개요</h2>${parts.join('\n')}` : ''
}

function testsSection(tests: TestsResponse | null): string {
  if (!tests || tests.cases.length === 0) return ''
  const s = tests.summary
  const rows = tests.cases
    .map(
      (c) =>
        `<tr><td><code>${escapeHtml(c.function)}()</code><br><span class="muted">${escapeHtml(c.path)}:${c.lineStart}</span></td><td>${c.status}</td><td class="num">${c.testsPassed}/${c.testsTotal}</td><td class="num">${c.coverage ?? '—'}${c.coverage != null ? '%' : ''}</td></tr>`,
    )
    .join('')
  return `<h2>AI 생성 테스트</h2>
<p>생성 ${s.generated}개 함수 · 통과 ${s.passed} · 실패 ${s.failed} · 오류/미실행 ${s.error + s.notRun} · 테스트 케이스 ${s.testsPassed}/${s.testsTotal} 통과 · 라인 커버리지 ${s.coverage ?? '—'}${s.coverage != null ? '%' : ''}</p>
<table><thead><tr><th>함수</th><th>결과</th><th>통과</th><th>커버리지</th></tr></thead><tbody>${rows}</tbody></table>
<p class="note">테스트는 AI 가 생성해 네트워크가 차단된 격리 컨테이너에서 실행했습니다. 실패는 함수 결함 또는 잘못된 테스트일 수 있어 검토가 필요합니다.</p>`
}

export function buildReportHtml(project: Project, analysis: Analysis, issues: Issue[], contents: Record<string, string>, tests: TestsResponse | null = null): string {
  const open = issues.filter((i) => i.triage === 'open').sort((a, b) => SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity] || a.path.localeCompare(b.path) || a.lineStart - b.lineStart)
  const fp = issues.filter((i) => i.triage === 'false_positive')

  const summaryRows = SEVERITIES.map(
    (s) => `<tr><td><span class="dot" style="background:${SEV_COLOR[s]}"></span>${SEVERITY_LABEL[s]}</td><td class="num">${open.filter((i) => i.severity === s).length}</td></tr>`,
  ).join('')

  const issueBlocks = open
    .map((i, idx) => {
      const r = i.aiReview
      return `<section class="issue">
  <h3><span class="sev" style="color:${SEV_COLOR[i.severity]}">${SEVERITY_LABEL[i.severity]}</span> ${idx + 1}. ${escapeHtml(i.title)}</h3>
  <p class="meta">${escapeHtml(i.path)}:${i.lineStart}${i.lineEnd !== i.lineStart ? `–${i.lineEnd}` : ''} · ${escapeHtml(i.cwe ?? '—')} · ${i.source === 'llm' ? 'AI 단독 탐지' : i.source === 'osv' ? 'OSV 취약점 DB' : 'Semgrep'} · <code>${escapeHtml(i.ruleId)}</code></p>
  <p>${escapeHtml(i.message)}</p>
  ${snippet(contents[i.fileId], i)}
  ${
    r
      ? `<dl><dt>원인</dt><dd>${escapeHtml(r.cause)}</dd><dt>영향</dt><dd>${escapeHtml(r.impact)}</dd><dt>조건</dt><dd>${escapeHtml(r.condition)}</dd><dt>개선</dt><dd>${escapeHtml(r.recommendation)}</dd></dl>`
      : ''
  }
</section>`
    })
    .join('\n')

  return `<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>CodeGuard 보고서 · ${escapeHtml(project.name)} #${analysis.number}</title>
<style>
body{margin:0;background:#fff;color:#1A1A19;font:13px/1.55 'Pretendard Variable',Pretendard,system-ui,sans-serif}
main{max-width:860px;margin:0 auto;padding:40px 24px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:15px;margin:32px 0 10px;padding-bottom:6px;border-bottom:1px solid #E2E2DE}
h3{font-size:14px;margin:0 0 4px}.sev{font-family:ui-monospace,monospace;font-size:12px;margin-right:4px}
.meta,.muted{color:#5E5E5A}.meta{font-size:12px;margin:0 0 6px}code,pre{font-family:'JetBrains Mono',ui-monospace,monospace}
table{border-collapse:collapse;min-width:280px}td,th{border:1px solid #E2E2DE;padding:6px 10px;text-align:left}.num{text-align:right;font-family:ui-monospace,monospace}
.dot{display:inline-block;width:8px;height:8px;margin-right:6px}
.kv{display:grid;grid-template-columns:120px 1fr;gap:4px 12px;margin:16px 0}
.issue{padding:14px 0;border-bottom:1px solid #E2E2DE;break-inside:avoid}
.code{margin:8px 0;border:1px solid #E2E2DE;font-size:11.5px;line-height:18px;overflow-x:auto;white-space:pre}
.ln{display:flex}.ln.hit{background:#FCEEE4}.no{display:inline-block;width:36px;padding-right:12px;text-align:right;color:#8C8C87;user-select:none}
dl{display:grid;grid-template-columns:48px 1fr;gap:4px 10px;margin:8px 0 0}dt{color:#5E5E5A}dd{margin:0}
.note{font-size:12px;color:#5E5E5A;border:1px solid #E2E2DE;padding:8px 10px;margin-top:16px}
</style></head><body><main>
<h1>코드 분석 보고서</h1>
<p class="muted">${escapeHtml(project.name)} · 분석 #${analysis.number}</p>
<div class="kv">
<span class="muted">분석 시각</span><span>${formatDateTime(analysis.createdAt)} (소요 ${formatDuration(analysis.durationMs)})</span>
<span class="muted">분석 파일</span><span>${analysis.fileCount}개</span>
<span class="muted">정적 분석</span><span>semgrep ${escapeHtml(analysis.toolVersions.semgrep)} · ${escapeHtml(analysis.toolVersions.ruleset)}</span>
<span class="muted">AI 리뷰</span><span>${escapeHtml(analysis.toolVersions.model ?? '사용 안 함')}</span>
${analysis.parentAnalysisId ? '<span class="muted">유형</span><span>제안 수정 적용 후 재분석</span>' : ''}
</div>
${overviewSection(analysis)}
<h2>요약</h2>
<table><thead><tr><th>심각도</th><th>건수</th></tr></thead><tbody>${summaryRows}<tr><td><b>합계</b></td><td class="num"><b>${open.length}</b></td></tr></tbody></table>
${fp.length ? `<p class="muted">오탐으로 표시되어 제외된 항목: ${fp.length}건</p>` : ''}
<h2>이슈 상세</h2>
${issueBlocks || '<p class="muted">탐지된 이슈가 없습니다.</p>'}
${testsSection(tests)}
<p class="note">AI 리뷰는 참고용이며 검토가 필요합니다. 정적 분석 결과와 AI 설명은 오탐·누락이 있을 수 있습니다.</p>
</main></body></html>`
}
