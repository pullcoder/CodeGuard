import { Link } from 'react-router'
import { Logo } from '../components/ui'

/**
 * 개인정보 처리방침 (개인정보 보호법 제30조, 「개인정보 처리방침 작성지침」의 기재 항목).
 * [대괄호] 항목은 운영자가 채워야 한다. 내용을 바꾸면 백엔드 CG_CONSENT_VERSION 도 올린다.
 */
export function PrivacyPage() {
  const h2 = 'mt-8 mb-2 text-base font-semibold'
  const td = 'border-b border-line py-2 pr-2 align-top'
  return (
    <div className="flex min-h-full flex-col">
      <header className="flex h-12 items-center px-4">
        <Link to="/" className="text-text no-underline">
          <Logo />
        </Link>
      </header>
      <main className="mx-auto w-full max-w-2xl px-4 pt-6 pb-16 leading-relaxed">
        <h1 className="m-0 text-xl font-semibold">개인정보 처리방침</h1>
        <p className="text-muted">시행일: [YYYY-MM-DD] · 버전 2026-12</p>
        <p>[운영자명](이하 "운영자")은 CodeGuard 이용자의 개인정보를 개인정보 보호법에 따라 처리하며, 다음과 같이 처리방침을 공개합니다.</p>

        <h2 className={h2}>1. 처리하는 개인정보의 항목, 목적, 근거, 보유 기간</h2>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="text-muted">
                <th className={`${td} font-medium`}>항목</th>
                <th className={`${td} font-medium`}>목적</th>
                <th className={`${td} font-medium`}>처리 근거</th>
                <th className={`${td} font-medium`}>보유 기간</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td className={td}>이메일, 비밀번호(일방향 암호화), 만 14세 이상 확인 여부</td>
                <td className={td}>회원 식별, 로그인</td>
                <td className={td}>계약 이행 (법 제15조 제1항 제4호)</td>
                <td className={td}>회원 탈퇴 시까지</td>
              </tr>
              <tr>
                <td className={td}>접속 기록(IP, 브라우저 정보, 시각, 로그인·비밀번호 변경 등 이벤트)</td>
                <td className={td}>부정 이용 방지, 보안 사고 대응</td>
                <td className={td}>운영자의 정당한 이익 (법 제15조 제1항 제6호)</td>
                <td className={td}>1년. 탈퇴 후에는 계정과 분리해 남은 기간 동안 보관</td>
              </tr>
              <tr>
                <td className={td}>업로드한 소스코드와 분석 결과</td>
                <td className={td}>코드 분석 서비스 제공</td>
                <td className={td}>계약 이행 (법 제15조 제1항 제4호)</td>
                <td className={td}>이용자가 삭제하거나 탈퇴할 때까지</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p className="text-muted">
          업로드한 소스코드에 다른 사람의 개인정보가 들어 있지 않도록 해 주세요. 서비스는 코드에서 비밀번호·키·주민등록번호·전화번호·이메일로 보이는 값을 AI
          전송 전에 가리지만, 모든 개인정보를 찾아낸다고 보장하지 않습니다.
        </p>

        <h2 className={h2}>2. 만 14세 미만 아동</h2>
        <p>서비스는 만 14세 미만 아동의 가입을 받지 않습니다. 가입 시 만 14세 이상인지 확인하며, 만 14세 미만으로 확인된 계정은 지체 없이 삭제합니다.</p>

        <h2 className={h2}>3. 제3자 제공</h2>
        <p>개인정보를 제3자에게 제공하지 않습니다. 법령에 특별한 규정이 있는 경우는 예외로 합니다.</p>

        <h2 className={h2}>4. 처리 위탁 및 국외 이전</h2>
        <p>
          AI 분석에 외부 LLM API를 사용하는 경우, 가려진 소스코드 일부가 해당 사업자에게 전송됩니다: [사업자명, 국가, 이전 항목, 이전 일시·방법, 보유 기간]. 로컬
          모델을 사용하는 경우 외부로 전송하지 않습니다.
        </p>
        <p>
          의존성 취약점 조회를 켠 경우, 의존성 파일에 적힌 라이브러리 이름과 버전이 공개 취약점 DB(OSV, Google 운영, 미국)로 전송됩니다. 소스코드와 개인정보는
          전송하지 않습니다.
        </p>

        <h2 className={h2}>5. 파기 절차와 방법</h2>
        <ul className="m-0 pl-5">
          <li>보유 기간이 끝났거나 처리 목적이 달성된 개인정보는 지체 없이 파기합니다.</li>
          <li>회원 탈퇴 시 계정, 프로젝트, 업로드한 코드, 분석 결과, 생성된 테스트를 즉시 삭제합니다.</li>
          <li>만료된 로그인 세션과 보관 기간이 지난 접속 기록은 1시간마다 자동으로 삭제합니다.</li>
          <li>전자적 파일은 데이터베이스에서 복구할 수 없도록 삭제합니다. 분석 중 만든 임시 파일은 분석이 끝나면 바로 삭제합니다.</li>
        </ul>

        <h2 className={h2}>6. 이용자의 권리와 행사 방법</h2>
        <ul className="m-0 pl-5">
          <li>이용자는 언제든지 개인정보의 열람, 정정, 삭제, 처리정지를 요구할 수 있습니다.</li>
          <li>
            <Link to="/account">계정 화면</Link>에서 가입 정보를 확인하고 비밀번호를 바꾸거나 회원 탈퇴를 할 수 있으며, 프로젝트 화면에서 프로젝트를 삭제할 수
            있습니다.
          </li>
          <li>그 밖의 요구는 아래 개인정보 보호책임자에게 이메일로 할 수 있으며, 운영자는 10일 이내에 조치하고 결과를 알립니다.</li>
          <li>법정대리인이나 위임을 받은 사람을 통해서도 요구할 수 있습니다.</li>
        </ul>

        <h2 className={h2}>7. 안전성 확보조치</h2>
        <ul className="m-0 pl-5">
          <li>비밀번호는 복호화할 수 없는 방식(Argon2id)으로 저장하고, 로그인 실패가 반복되면 계정을 잠시 잠급니다.</li>
          <li>로그인 세션 토큰은 원문을 저장하지 않으며, 비밀번호를 바꾸면 다른 기기의 세션을 모두 끊습니다.</li>
          <li>업로드한 코드는 서버에서 직접 실행하지 않으며, 네트워크가 차단된 격리 환경에서만 분석·테스트합니다.</li>
          <li>.env 파일의 값은 저장하지 않고 가려서 보관합니다. AI 분석 시 민감해 보이는 값을 가린 뒤 전송합니다.</li>
          <li>모든 데이터 조회는 소유자 확인을 거치며, 다른 이용자의 데이터에는 접근할 수 없습니다.</li>
          <li>[관리적 조치: 내부 관리계획 수립, 개인정보취급자 지정·교육, 접속기록 점검 주기 등]</li>
        </ul>

        <h2 className={h2}>8. 쿠키 등 자동 수집 장치</h2>
        <ul className="m-0 pl-5">
          <li>로그인 상태를 유지하기 위해 세션 쿠키(cg_session)를 사용합니다. 스크립트에서 읽을 수 없도록 설정하며 12시간 뒤 또는 로그아웃 시 만료됩니다.</li>
          <li>화면 테마(라이트·다크) 선택은 이용자의 브라우저에만 저장하며 서버로 보내지 않습니다.</li>
          <li>광고·행태 정보 수집용 쿠키는 사용하지 않습니다.</li>
          <li>브라우저 설정에서 쿠키를 거부할 수 있지만, 이 경우 로그인이 필요한 기능을 이용할 수 없습니다.</li>
        </ul>

        <h2 className={h2}>9. 개인정보 보호책임자</h2>
        <p>[이름] · [이메일] · [연락처]</p>

        <h2 className={h2}>10. 권익 침해 구제 방법</h2>
        <p>개인정보 침해에 대한 신고나 상담이 필요하면 아래 기관에 문의할 수 있습니다.</p>
        <ul className="m-0 pl-5">
          <li>개인정보분쟁조정위원회: 1833-6972 (www.kopico.go.kr)</li>
          <li>개인정보침해신고센터: 118 (privacy.kisa.or.kr)</li>
          <li>대검찰청: 1301 (www.spo.go.kr)</li>
          <li>경찰청: 182 (ecrm.police.go.kr)</li>
        </ul>

        <h2 className={h2}>11. 처리방침의 변경</h2>
        <p>이 처리방침을 바꾸는 경우 시행 7일 전부터 서비스 화면에 알립니다. 이용자 권리에 중요한 변경은 시행 30일 전에 알립니다.</p>
      </main>
    </div>
  )
}
