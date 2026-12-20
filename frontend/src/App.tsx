import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/Layout/AppShell";
import { AuthProvider, useAuth } from "./contexts/AuthContext";
import { ThemeProvider } from "./contexts/ThemeContext";
import { ForgotPasswordPage, LoginPage, RegisterPage, ResetPasswordPage, StudentOnboardingPage } from "./pages/auth/AuthPages";
import { AdminDashboardPage, ParentDashboardPage, TeacherClassroomsPage, TeacherDashboardPage } from "./pages/roles/RolePortals";
import { CbtExamPlayer } from "./pages/exams/CbtExamPlayer";
import { ExamCentrePage } from "./pages/exams/ExamCentrePage";
import { TeacherExamsPage } from "./pages/exams/TeacherExamsPage";
import { MentorPage } from "./pages/student/MentorPage";
import { OpportunitiesPage } from "./pages/opportunities/OpportunitiesPage";
import { RoadmapPage } from "./pages/student/RoadmapPage";
import { StudentDashboard } from "./pages/student/StudentDashboard";
import { AcademicsPage, NetworkPage, NewsPage, PortfolioPage, SettingsPage } from "./pages/student/StudentModules";
import { TodayPage } from "./pages/student/TodayPage";

function RequireAuth({ children, roles }: { children: React.ReactNode; roles?: string[] }) {
  const { user, loading } = useAuth();
  if (loading) return <div className="min-h-screen flex items-center justify-center text-sm text-zeno-muted">Loading ZENO…</div>;
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !roles.includes(user.role)) {
    const home = user.role === "teacher" ? "/teacher" : user.role === "admin" ? "/admin" : user.role === "parent" ? "/parent" : "/";
    return <Navigate to={home} replace />;
  }
  return <>{children}</>;
}

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/forgot-password" element={<ForgotPasswordPage />} />
            <Route path="/reset-password" element={<ResetPasswordPage />} />
            <Route
              path="/onboarding"
              element={
                <RequireAuth roles={["student"]}>
                  <StudentOnboardingPage />
                </RequireAuth>
              }
            />
            <Route
              path="/exam-centre/:kind/:examId"
              element={
                <RequireAuth roles={["student"]}>
                  <CbtExamPlayer />
                </RequireAuth>
              }
            />

            <Route
              element={
                <RequireAuth>
                  <AppShell />
                </RequireAuth>
              }
            >
              {/* Student routes */}
              <Route path="/" element={<RequireAuth roles={["student"]}><StudentDashboard /></RequireAuth>} />
              <Route path="/today" element={<RequireAuth roles={["student"]}><TodayPage /></RequireAuth>} />
              <Route path="/roadmap" element={<RequireAuth roles={["student"]}><RoadmapPage /></RequireAuth>} />
              <Route path="/mentor" element={<RequireAuth roles={["student"]}><MentorPage /></RequireAuth>} />
              <Route path="/academics" element={<RequireAuth roles={["student"]}><AcademicsPage /></RequireAuth>} />
              <Route path="/assessments" element={<RequireAuth roles={["student"]}><ExamCentrePage /></RequireAuth>} />
              <Route path="/portfolio" element={<RequireAuth roles={["student"]}><PortfolioPage /></RequireAuth>} />
              <Route path="/opportunities" element={<OpportunitiesPage />} />

              {/* Teacher routes */}
              <Route path="/teacher" element={<RequireAuth roles={["teacher"]}><TeacherDashboardPage /></RequireAuth>} />
              <Route path="/teacher/classrooms" element={<RequireAuth roles={["teacher"]}><TeacherClassroomsPage /></RequireAuth>} />
              <Route path="/teacher/exams" element={<RequireAuth roles={["teacher"]}><TeacherExamsPage /></RequireAuth>} />

              {/* Admin & Parent routes */}
              <Route path="/admin" element={<RequireAuth roles={["admin"]}><AdminDashboardPage /></RequireAuth>} />
              <Route path="/parent" element={<RequireAuth roles={["parent"]}><ParentDashboardPage /></RequireAuth>} />

              {/* Shared routes */}
              <Route path="/news" element={<NewsPage />} />
              <Route path="/network" element={<NetworkPage />} />
              <Route path="/settings" element={<SettingsPage />} />
            </Route>

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </ThemeProvider>
  );
}
