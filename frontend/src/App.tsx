import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Spinner } from "@/components/ui";
import { PERM, useAuth } from "@/hooks/useAuth";
import { AppLayout } from "@/layouts/AppLayout";
import LoginPage from "@/pages/LoginPage";

const DashboardPage = lazy(() => import("@/pages/DashboardPage"));
const ReportWizardPage = lazy(() => import("@/pages/ReportWizardPage"));
const ReportsListPage = lazy(() => import("@/pages/ReportsListPage"));
const ReportViewerPage = lazy(() => import("@/pages/ReportViewerPage"));
const SchedulesPage = lazy(() => import("@/pages/SchedulesPage"));
const HistoryPage = lazy(() => import("@/pages/HistoryPage"));
const AIAssistantPage = lazy(() => import("@/pages/AIAssistantPage"));
const AdminPage = lazy(() => import("@/pages/AdminPage"));

const Loading = () => <div className="flex justify-center py-20"><Spinner /></div>;

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const loc = useLocation();
  if (loading) return <Loading />;
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname }} />;
  return <>{children}</>;
}

function RequirePerm({ perm, children }: { perm: string; children: ReactNode }) {
  const { has } = useAuth();
  return has(perm) ? <>{children}</> : <p className="p-6 text-sm text-muted-foreground">You do not have access to this page.</p>;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<RequireAuth><AppLayout /></RequireAuth>}>
        <Route path="/" element={<Suspense fallback={<Loading />}><DashboardPage /></Suspense>} />
        <Route path="/wizard" element={<Suspense fallback={<Loading />}><RequirePerm perm={PERM.CREATE}><ReportWizardPage key="new" /></RequirePerm></Suspense>} />
        <Route path="/wizard/:id" element={<Suspense fallback={<Loading />}><ReportWizardPage /></Suspense>} />
        <Route path="/reports/:id/run" element={<Suspense fallback={<Loading />}><ReportViewerPage /></Suspense>} />
        <Route path="/reports/:scope" element={<Suspense fallback={<Loading />}><ReportsListPage /></Suspense>} />
        <Route path="/schedules" element={<Suspense fallback={<Loading />}><SchedulesPage /></Suspense>} />
        <Route path="/history" element={<Suspense fallback={<Loading />}><HistoryPage /></Suspense>} />
        <Route path="/ai" element={<Suspense fallback={<Loading />}><RequirePerm perm={PERM.AI}><AIAssistantPage /></RequirePerm></Suspense>} />
        <Route path="/admin" element={<Suspense fallback={<Loading />}><RequirePerm perm={PERM.ADMIN}><AdminPage /></RequirePerm></Suspense>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
