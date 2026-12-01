import { Link } from 'react-router'
import { Logo } from '../components/ui'

/** 개인정보 처리방침. [대괄호] 항목은 운영자가 채워야 한다. */
export function PrivacyPage() {
  const h2 = 'mt-8 mb-2 text-base font-semibold'
  return (
    <div className="flex min-h-full flex-col">
      <header className="flex h-12 items-center px-4">
        <Link to="/" className="text-text no-underline">
          <Logo />
        </Link>
      </header>
      <main className="mx-auto w-full max-w-2xl px-4 pt-6 pb-16 leading-relaxed">
        <h1 className="m-0 text-xl font-semibold">개인정보 처리방침</h1>
        <p className="text-muted">시행일: [YYYY-MM-DD] · 버전 2026-11</p>

        <h2 className={h2}>1. 수집하는 개인정보와 목적</h2>
        <table className="w-full border-collapse text-left text-sm">
          <thead>
            <tr className="text-muted">
              <th className="border-b border-line py-2 font-medium">항목</th>
              <th className="border-b border-line py-2 font-medium">목적</th>
              <th className="border-b border-line py-2 font-medium">보유 기간</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td className="border-b border-line py-2">이메일, 비밀번호(일방향 암호화)</td>
              <td className="border-b border-line py-2">회원 식별, 로그인</td>
              <td className="border-b border-line py-2">회원 탈퇴 시까지</td>
            </tr>
            <tr>
              <td className="border-b border-line py-2">접속 기록(IP, 브라우저 정보, 시각)</td>
              <td className="border-b border-line py-2">부정 이용 방지, 보안 사고 대응</td>
              <td className="border-b border-line py-2">1년 (관련 법령에 따름)</td>
            </tr>
            <tr>
              <td className="border-b border-line py-2">업로드한 소스코드와 분석 결과</td>
              <td className="border-b border-line py-2">코드 분석 서비스 제공</td>
              <td className="border-b border-line py-2">삭제 또는 탈퇴 시까지</td>
            </tr>
          </tbody>
        </table>

        <h2 className={h2}>2. 처리 방식</h2>
        <ul className="m-0 pl-5">
          <li>비밀번호는 복호화할 수 없는 방식(Argon2id)으로 저장합니다.</li>
          <li>업로드한 코드는 호스트에서 실행하지 않으며, 네트워크가 차단된 격리 환경에서만 분석·테스트합니다.</li>
          <li>.env 파일의 값은 저장하지 않고 가려서 보관합니다.</li>
          <li>AI 분석 시 비밀번호·키·주민등록번호·전화번호·이메일로 보이는 값을 가린 뒤 전송합니다.</li>
        </ul>

        <h2 className={h2}>3. 처리 위탁 및 국외 이전</h2>
        <p>
          AI 분석에 외부 LLM API를 사용하는 경우, 가려진 소스코드 일부가 해당 사업자에게 전송됩니다: [사업자명, 국가, 이전 항목]. 로컬 모델을 사용하는 경우 외부로 전송하지
          않습니다.
        </p>
        <p>
          의존성 취약점 조회를 켠 경우, 의존성 파일에 적힌 라이브러리 이름과 버전이 공개 취약점 DB(OSV, Google 운영, 미국)로 전송됩니다. 소스코드와 개인정보는
          전송하지 않습니다.
        </p>

        <h2 className={h2}>4. 이용자의 권리</h2>
        <p>
          이용자는 언제든지 프로젝트를 삭제하거나 <Link to="/account">계정 화면</Link>에서 회원 탈퇴를 할 수 있으며, 탈퇴 시 계정과 모든 프로젝트·분석 데이터가 즉시
          삭제됩니다.
        </p>

        <h2 className={h2}>5. 개인정보 보호책임자</h2>
        <p>[이름] · [이메일] · [연락처]</p>
      </main>
    </div>
  )
}
