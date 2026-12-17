import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ProjectProvider } from './context/ProjectContext';
import Layout from './components/Layout';
import { LoadingState } from './components/UI';
import LoginPage from './pages/LoginPage';
import RegisterPage from './pages/RegisterPage';
import DashboardPage from './pages/DashboardPage';
import SearchPapersPage from './pages/SearchPapersPage';
import ProjectsPage from './pages/ProjectsPage';
import UploadAnalyzePage from './pages/UploadAnalyzePage';
import ComparePapersPage from './pages/ComparePapersPage';
import ResearchGapsPage from './pages/ResearchGapsPage';
import LiteratureSurveyPage from './pages/LiteratureSurveyPage';
import RagChatPage from './pages/RagChatPage';
import CitationsPage from './pages/CitationsPage';
import PeerReviewPage from './pages/PeerReviewPage';
import ReportsPage from './pages/ReportsPage';
import SettingsPage from './pages/SettingsPage';

function ProtectedRoute({ children }) {
  const { isAuthenticated, loading } = useAuth();
  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F8FAFC]">
        <LoadingState label="Verifying researcher session..." />
      </div>
    );
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  return children;
}

function PublicOnlyRoute({ children }) {
  const { isAuthenticated, loading } = useAuth();
  if (loading) return null;
  if (isAuthenticated) {
    return <Navigate to="/dashboard" replace />;
  }
  return children;
}

export default function App() {
  return (
    <AuthProvider>
      <ProjectProvider>
        <BrowserRouter>
          <Routes>
            <Route
              path="/login"
              element={
                <PublicOnlyRoute>
                  <LoginPage />
                </PublicOnlyRoute>
              }
            />
            <Route
              path="/register"
              element={
                <PublicOnlyRoute>
                  <RegisterPage />
                </PublicOnlyRoute>
              }
            />

            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <Layout />
                </ProtectedRoute>
              }
            >
              <Route index element={<Navigate to="/dashboard" replace />} />
              <Route path="dashboard" element={<DashboardPage />} />
              <Route path="search" element={<SearchPapersPage />} />
              <Route path="projects" element={<ProjectsPage />} />
              <Route path="upload" element={<UploadAnalyzePage />} />
              <Route path="compare" element={<ComparePapersPage />} />
              <Route path="research-gaps" element={<ResearchGapsPage />} />
              <Route path="literature-survey" element={<LiteratureSurveyPage />} />
              <Route path="rag-chat" element={<RagChatPage />} />
              <Route path="citations" element={<CitationsPage />} />
              <Route path="peer-review" element={<PeerReviewPage />} />
              <Route path="reports" element={<ReportsPage />} />
              <Route path="settings" element={<SettingsPage />} />
            </Route>

            <Route path="*" element={<Navigate to="/dashboard" replace />} />
          </Routes>
        </BrowserRouter>
      </ProjectProvider>
    </AuthProvider>
  );
}
