import { useEffect, useState } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import Sidebar from "../components/Sidebar.jsx";
import Topbar from "../components/Topbar.jsx";
import ReminderAlertMonitor from "../components/ReminderAlertMonitor.jsx";
import api from "../lib/api.js";

export default function AppLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [gmailNotice, setGmailNotice] = useState(null);
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    if (!sidebarOpen) return undefined;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    function handleEscape(event) {
      if (event.key === "Escape") {
        setSidebarOpen(false);
        document.getElementById("mobile-nav-trigger")?.focus();
      }
    }
    window.addEventListener("keydown", handleEscape);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", handleEscape);
    };
  }, [sidebarOpen]);

  function closeSidebar() {
    setSidebarOpen(false);
    requestAnimationFrame(() => {
      document.getElementById("mobile-nav-trigger")?.focus();
    });
  }

  useEffect(() => {
    const params = new URLSearchParams(location.search);
    const result = params.get("gmail_oauth");
    if (result !== "connected" && result !== "error") return;

    params.delete("gmail_oauth");
    const query = params.toString();
    navigate(
      `${location.pathname}${query ? `?${query}` : ""}${location.hash}`,
      { replace: true },
    );

    setGmailNotice({
      type: result === "connected" ? "success" : "error",
      message:
        result === "connected"
          ? "Gmail authorization completed. Checking your connection…"
          : "Gmail could not be connected. You can try again from Cover Letters.",
    });

    api
      .get("/gmail/status")
      .then(({ data }) => {
        if (result === "connected" && !data.connected) {
          setGmailNotice({
            type: "error",
            message:
              "Gmail authorization returned, but the connection could not be verified. Please try connecting again.",
          });
        } else if (result === "connected") {
          setGmailNotice({
            type: "success",
            message: "Gmail is connected and ready for draft creation.",
          });
        }
      })
      .catch(() => {
        setGmailNotice({
          type: "error",
          message:
            "The Gmail connection status could not be refreshed. Check your sign-in and try again.",
        });
      });
  }, [location.hash, location.pathname, location.search, navigate]);

  return (
    <div className="min-h-screen bg-[#0b0b12] text-slate-100">
      {sidebarOpen && (
        <button
          aria-label="Close navigation menu"
          className="fixed inset-0 z-30 cursor-default bg-black/70 backdrop-blur-[2px] md:hidden"
          onClick={closeSidebar}
          type="button"
        />
      )}
      <Sidebar
        isOpen={sidebarOpen}
        onNavigate={closeSidebar}
      />
      <div className="min-h-screen md:pl-[260px]">
        <Topbar
          onMenuClick={() => setSidebarOpen(true)}
          sidebarOpen={sidebarOpen}
        />
        <main className="mx-auto w-full max-w-[1500px] px-4 pb-10 pt-6 sm:px-7 sm:pt-8 lg:px-10">
          {gmailNotice && (
            <div
              className={`mb-5 flex items-start justify-between gap-4 rounded-xl border px-4 py-3 text-sm ${
                gmailNotice.type === "success"
                  ? "border-emerald-400/20 bg-emerald-400/[0.06] text-emerald-200"
                  : "border-amber-400/20 bg-amber-400/[0.06] text-amber-100"
              }`}
              role={gmailNotice.type === "success" ? "status" : "alert"}
            >
              <p>{gmailNotice.message}</p>
              <button
                aria-label="Dismiss Gmail notification"
                className="shrink-0 text-current opacity-70 hover:opacity-100"
                onClick={() => setGmailNotice(null)}
                type="button"
              >
                ×
              </button>
            </div>
          )}
          <Outlet />
        </main>
      </div>
      <ReminderAlertMonitor />
    </div>
  );
}
