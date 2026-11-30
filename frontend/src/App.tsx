import { Navigate, Route, Routes } from 'react-router'
import { AppShell, RequireAuth } from './components/AppShell'
import { Empty } from './components/ui'
import { AnalysisPage } from './pages/AnalysisPage'
import { AccountPage } from './pages/AccountPage'
import { AuthPage } from './pages/AuthPage'
import { PrivacyPage } from './pages/PrivacyPage'
import { ProjectDetailPage } from './pages/ProjectDetailPage'
import { ProjectsPage } from './pages/ProjectsPage'
import { ReportPage } from './pages/ReportPage'

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<AuthPage mode="login" />} />
      <Route path="/register" element={<AuthPage mode="register" />} />
      <Route path="/privacy" element={<PrivacyPage />} />
      <Route element={<RequireAuth />}>
        <Route element={<AppShell />}>
          <Route index element={<Navigate to="/projects" replace />} />
          <Route path="/projects" element={<ProjectsPage />} />
          <Route path="/projects/:projectId" element={<ProjectDetailPage />} />
          <Route path="/analyses/:analysisId" element={<AnalysisPage />} />
          <Route path="/analyses/:analysisId/report" element={<ReportPage />} />
          <Route path="/account" element={<AccountPage />} />
          <Route path="*" element={<Empty title="페이지를 찾을 수 없습니다" />} />
        </Route>
      </Route>
    </Routes>
  )
}
