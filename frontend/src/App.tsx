import { lazy } from "react";
import { createBrowserRouter, RouterProvider } from "react-router";
import { Layout } from "./components/layout/Layout";
import { MetaProvider } from "./hooks/MetaProvider";
import LandingPage from "./pages/LandingPage";
import RouteErrorPage from "./pages/RouteErrorPage";

// The landing page ships in the main bundle; everything else loads on demand.
const AppShell = lazy(() => import("./components/shell/AppShell"));
const OverviewPage = lazy(() => import("./pages/OverviewPage"));
const RunsPage = lazy(() => import("./pages/RunsPage"));
const NewResearchPage = lazy(() => import("./pages/NewResearchPage"));
const RunPage = lazy(() => import("./pages/RunPage"));
const ProjectsPage = lazy(() => import("./pages/ProjectsPage"));
const ProjectPage = lazy(() => import("./pages/ProjectPage"));
const SourcesPage = lazy(() => import("./pages/SourcesPage"));
const ComparePage = lazy(() => import("./pages/ComparePage"));
const AnalyticsPage = lazy(() => import("./pages/AnalyticsPage"));
const TeamPage = lazy(() => import("./pages/TeamPage"));
const SettingsPage = lazy(() => import("./pages/SettingsPage"));
const AboutPage = lazy(() => import("./pages/AboutPage"));
const NotFoundPage = lazy(() => import("./pages/NotFoundPage"));

const router = createBrowserRouter([
  {
    element: <Layout />,
    errorElement: <RouteErrorPage />,
    children: [
      { index: true, element: <LandingPage /> },
      { path: "about", element: <AboutPage /> },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
  {
    element: <AppShell />,
    errorElement: <RouteErrorPage />,
    children: [
      { path: "workspace", element: <OverviewPage /> },
      { path: "research", element: <RunsPage /> },
      { path: "research/new", element: <NewResearchPage /> },
      { path: "research/:id", element: <RunPage /> },
      { path: "projects", element: <ProjectsPage /> },
      { path: "projects/:id", element: <ProjectPage /> },
      { path: "sources", element: <SourcesPage /> },
      { path: "compare", element: <ComparePage /> },
      { path: "analytics", element: <AnalyticsPage /> },
      { path: "team", element: <TeamPage /> },
      { path: "settings", element: <SettingsPage /> },
    ],
  },
]);

export function App() {
  return (
    <MetaProvider>
      <RouterProvider router={router} />
    </MetaProvider>
  );
}
