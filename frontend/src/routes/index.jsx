import { Navigate, createBrowserRouter } from "react-router-dom";
import { RouteErrorElement } from "../components/ErrorBoundary.jsx";
import ProtectedRoute from "../components/ProtectedRoute.jsx";
import AppLayout from "../layouts/AppLayout.jsx";
import CoverLettersPage from "../pages/CoverLetters.jsx";
import DashboardPage from "../pages/DashboardPage.jsx";
import LoginPage from "../pages/LoginPage.jsx";
import ProfilePage from "../pages/ProfilePage.jsx";
import ResumeAnalyzerPage from "../pages/ResumeAnalyzerPage.jsx";
import SignupPage from "../pages/SignupPage.jsx";
import NotFoundPage from "../pages/NotFoundPage.jsx";
import ForgotPasswordPage from "../pages/ForgotPasswordPage.jsx";
import ResetPasswordPage from "../pages/ResetPasswordPage.jsx";

const router = createBrowserRouter([
  { path: "/login", element: <LoginPage /> },
  { path: "/signup", element: <SignupPage /> },
  { path: "/register", element: <SignupPage /> },
  { path: "/forgot-password", element: <ForgotPasswordPage /> },
  { path: "/reset-password", element: <ResetPasswordPage /> },
  {
    path: "/",
    errorElement: <RouteErrorElement />,
    element: (
      <ProtectedRoute>
        <AppLayout />
      </ProtectedRoute>
    ),
    children: [
      { index: true, element: <Navigate to="/dashboard" replace /> },
      { path: "dashboard", element: <DashboardPage /> },
      {
        path: "job-recommendations",
        lazy: async () => {
          const { default: Component } = await import(
            "../pages/JobRecommendationsPage.jsx"
          );
          return { Component };
        },
      },
      {
        path: "jobs/recommended",
        lazy: async () => {
          const { default: Component } = await import(
            "../pages/JobRecommendationsPage.jsx"
          );
          return { Component };
        },
      },
      { path: "resume-analyzer", element: <ResumeAnalyzerPage /> },
      { path: "cover-letters", element: <CoverLettersPage /> },
      {
        path: "job-search",
        lazy: async () => {
          const { default: Component } = await import(
            "../pages/JobSearchPage.jsx"
          );
          return { Component };
        },
      },
      {
        path: "ai-agent",
        lazy: async () => {
          const { default: Component } = await import("../pages/AgentPage.jsx");
          return { Component };
        },
      },
      {
        path: "applications",
        lazy: async () => {
          const { default: Component } = await import(
            "../pages/ApplicationsPage.jsx"
          );
          return { Component };
        },
      },
      {
        path: "interviews",
        lazy: async () => {
          const { default: Component } = await import(
            "../pages/InterviewsPage.jsx"
          );
          return { Component };
        },
      },
      {
        path: "reminders",
        lazy: async () => {
          const { default: Component } = await import(
            "../pages/RemindersPage.jsx"
          );
          return { Component };
        },
      },
      {
        path: "analytics",
        lazy: async () => {
          const { default: Component } = await import(
            "../pages/AnalyticsPage.jsx"
          );
          return { Component };
        },
      },
      { path: "profile", element: <ProfilePage /> },
    ],
  },
  { path: "*", element: <NotFoundPage /> },
]);

export default router;
