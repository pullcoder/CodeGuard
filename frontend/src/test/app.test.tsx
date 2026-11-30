import { beforeEach, describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { App } from '../App'
import { AuthProvider } from '../auth/AuthContext'
import { mockSession, mockTiming, resetMockDb } from '../api/mock/mockApi'

function renderApp(path = '/') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  resetMockDb()
  mockSession.set(null)
  mockTiming.latency = 0
})

describe('화면 흐름 (Mock API)', () => {
  it('로그인하지 않으면 로그인 화면으로 보낸다', async () => {
    renderApp('/projects')
    expect(await screen.findByRole('heading', { name: '로그인' })).toBeInTheDocument()
  })

  it('가입 폼은 잘못된 입력을 알려준다', async () => {
    const user = userEvent.setup()
    renderApp('/register')
    await user.type(await screen.findByLabelText('이메일'), 'bad')
    await user.type(screen.getByLabelText('비밀번호'), 'short')
    await user.type(screen.getByLabelText('비밀번호 확인'), 'other')
    await user.click(screen.getByRole('button', { name: '가입하기' }))
    expect(screen.getByText('이메일 형식이 올바르지 않습니다.')).toBeInTheDocument()
    expect(screen.getByText(/대문자는 필수가 아닙니다/)).toBeInTheDocument()
    expect(screen.getByText('개인정보 수집·이용에 동의해야 합니다.')).toBeInTheDocument()
    expect(screen.getByText('비밀번호가 일치하지 않습니다.')).toBeInTheDocument()
  })

  it('데모 로그인 → 프로젝트 → 분석 결과 → 이슈 상세 → 오탐 표시', async () => {
    const user = userEvent.setup()
    renderApp('/login')
    await user.click(await screen.findByRole('button', { name: '데모 계정으로 시작' }))

    await user.click(await screen.findByRole('link', { name: 'payment-service' }))
    await user.click(await screen.findByRole('link', { name: '#1' }))

    // 가장 심각한 이슈(SQL 주입)가 기본 선택된다
    const detail = await screen.findByRole('complementary', { name: '이슈 상세' })
    expect(await within(detail).findByRole('heading', { name: '문자열 포매팅으로 만든 SQL 쿼리' })).toBeInTheDocument()
    expect(within(detail).getByText('CWE-89')).toBeInTheDocument()
    expect(within(detail).getByLabelText('제안 수정 diff')).toBeInTheDocument()

    // 코드 뷰어의 이슈 태그를 눌러 다른 이슈 선택
    const viewer = screen.getByRole('region', { name: '코드 뷰어' })
    await user.click(within(viewer).getByRole('button', { name: /CWE-78 shell=True/ }))
    expect(await within(detail).findByRole('heading', { name: 'shell=True로 셸 명령 실행' })).toBeInTheDocument()

    await user.click(within(detail).getByRole('button', { name: '오탐으로 표시' }))
    expect(await within(detail).findByRole('button', { name: '오탐 표시 해제' })).toBeInTheDocument()
  })

  it('새 프로젝트: 잘못된 GitHub URL은 막는다', async () => {
    const user = userEvent.setup()
    renderApp('/login')
    await user.click(await screen.findByRole('button', { name: '데모 계정으로 시작' }))
    await user.click(await screen.findByRole('tab', { name: '공개 GitHub 저장소' }))
    await user.type(screen.getByLabelText('저장소 URL'), 'https://gitlab.com/a/b')
    await user.click(screen.getByRole('button', { name: '프로젝트 만들기' }))
    expect(screen.getByText(/https:\/\/github.com\/소유자\/저장소 또는/)).toBeInTheDocument()
  })
})

describe('계정·개인정보', () => {
  it('처리방침은 로그인 없이 볼 수 있다', async () => {
    renderApp('/privacy')
    expect(await screen.findByRole('heading', { name: '개인정보 처리방침' })).toBeInTheDocument()
  })

  it('회원 탈퇴: 확인 체크 없이는 진행하지 않고, 확인 후 로그인 화면으로 간다', async () => {
    const user = userEvent.setup()
    renderApp('/login')
    await user.click(await screen.findByRole('button', { name: '데모 계정으로 시작' }))
    await user.click(await screen.findByRole('link', { name: 'demo@codeguard.dev' }))
    await user.type(await screen.findByLabelText('비밀번호 확인'), 'Guard!pass2026')
    await user.click(screen.getByRole('button', { name: '계정 삭제' }))
    expect(screen.getByText('삭제 내용을 확인하고 체크하세요.')).toBeInTheDocument()
    await user.click(screen.getByLabelText(/모든 데이터를 삭제합니다/))
    await user.click(screen.getByRole('button', { name: '계정 삭제' }))
    expect(await screen.findByRole('heading', { name: '로그인' })).toBeInTheDocument()
  })
})
