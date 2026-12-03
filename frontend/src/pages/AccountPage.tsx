import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../api'
import { useAuth } from '../auth/AuthContext'
import { Button, Field, Panel } from '../components/ui'
import { formatDateTime } from '../lib/format'
import { validatePassword } from '../lib/validation'

function ChangePassword({ email }: { email: string }) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [errors, setErrors] = useState<Record<string, string | null>>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [done, setDone] = useState(false)
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    const found = {
      current: current ? null : '현재 비밀번호를 입력하세요.',
      next: validatePassword(next, email) ?? (next === current ? '현재 비밀번호와 다른 비밀번호를 입력하세요.' : null),
      confirm: confirm !== next ? '비밀번호가 일치하지 않습니다.' : null,
    }
    setErrors(found)
    setDone(false)
    setFormError(null)
    if (Object.values(found).some(Boolean)) return
    setBusy(true)
    try {
      await api.changePassword(current, next)
      setCurrent('')
      setNext('')
      setConfirm('')
      setDone(true)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : '비밀번호 변경에 실패했습니다.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Panel>
      <form onSubmit={submit} noValidate className="flex flex-col gap-4 p-4">
        <div className="flex flex-col gap-1">
          <h2 className="m-0 text-base font-semibold">비밀번호 변경</h2>
          <p className="m-0 text-muted">변경하면 이 기기를 제외한 모든 기기에서 로그아웃됩니다.</p>
        </div>
        <Field label="현재 비밀번호" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} error={errors.current} />
        <Field
          label="새 비밀번호"
          type="password"
          autoComplete="new-password"
          value={next}
          onChange={(e) => setNext(e.target.value)}
          error={errors.next}
          hint="예: 소문자+숫자+특수문자 8자 이상 (대문자는 선택). 2종류만 쓰면 10자 이상."
        />
        <Field label="새 비밀번호 확인" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} error={errors.confirm} />
        {formError && (
          <p role="alert" className="m-0 bg-crit-bg px-2.5 py-2 text-crit">
            {formError}
          </p>
        )}
        {done && (
          <p role="status" className="m-0 text-muted">
            비밀번호를 변경했습니다. 다른 기기에서는 로그아웃되었습니다.
          </p>
        )}
        <div>
          <Button type="submit" disabled={busy}>
            {busy ? '변경 중…' : '비밀번호 변경'}
          </Button>
        </div>
      </form>
    </Panel>
  )
}

export function AccountPage() {
  const { user, logout } = useAuth()
  const qc = useQueryClient()
  const nav = useNavigate()
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!password) return setError('비밀번호를 입력하세요.')
    if (!confirm) return setError('삭제 내용을 확인하고 체크하세요.')
    setBusy(true)
    setError(null)
    try {
      await api.deleteAccount(password)
      qc.clear()
      await logout().catch(() => undefined)
      nav('/login', { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : '탈퇴에 실패했습니다.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="mx-auto box-border flex w-full max-w-2xl flex-col gap-6 px-4 py-8 sm:px-6">
      <h1 className="m-0 text-[22px] font-semibold tracking-tight">계정</h1>
      <Panel className="p-4">
        <dl className="m-0 grid grid-cols-[100px_minmax(0,1fr)] gap-y-2">
          <dt className="text-muted">이메일</dt>
          <dd className="m-0 font-mono">{user?.email}</dd>
          <dt className="text-muted">가입일</dt>
          <dd className="m-0 font-mono">{user ? formatDateTime(user.createdAt) : ''}</dd>
          <dt className="text-muted">개인정보</dt>
          <dd className="m-0">
            <Link to="/privacy">개인정보 처리방침</Link>
          </dd>
        </dl>
      </Panel>

      {user && <ChangePassword email={user.email} />}

      <Panel>
        <form onSubmit={submit} noValidate className="flex flex-col gap-4 p-4">
          <div className="flex flex-col gap-1">
            <h2 className="m-0 text-base font-semibold text-crit">회원 탈퇴</h2>
            <p className="m-0 text-muted">
              계정과 모든 프로젝트, 업로드한 소스코드, 분석 결과, AI 리뷰, 생성된 테스트가 즉시 삭제되며 되돌릴 수 없습니다. 접속 기록은 관련 법령에 따른 기간 동안 계정과
              분리된 상태로 보관 후 삭제됩니다.
            </p>
          </div>
          <Field label="비밀번호 확인" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />위 내용을 확인했으며 모든 데이터를 삭제합니다.
          </label>
          {error && (
            <p role="alert" className="m-0 bg-crit-bg px-2.5 py-2 text-crit">
              {error}
            </p>
          )}
          <div>
            <Button type="submit" variant="danger" disabled={busy}>
              {busy ? '삭제 중…' : '계정 삭제'}
            </Button>
          </div>
        </form>
      </Panel>
    </main>
  )
}
