import React, { useState, useEffect } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import {
  LayoutDashboard,
  Search,
  FolderKanban,
  FileUp,
  GitCompare,
  Lightbulb,
  BookOpen,
  MessageSquareText,
  Quote,
  ClipboardCheck,
  FileSpreadsheet,
  Settings,
  LogOut,
  Bell,
  Menu,
  X,
  GraduationCap,
  ChevronDown,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useProjects } from '../context/ProjectContext';
import api from '../api/client';
import { ConfirmDialog } from './UI';

const NAV_ITEMS = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/search', label: 'Search Research Papers', icon: Search },
  { to: '/projects', label: 'My Research Projects', icon: FolderKanban },
  { to: '/upload', label: 'Upload & Analyze Papers', icon: FileUp },
  { to: '/compare', label: 'Paper Comparison', icon: GitCompare },
  { to: '/research-gaps', label: 'Research Gap Analysis', icon: Lightbulb },
  { to: '/literature-survey', label: 'Literature Survey', icon: BookOpen },
  { to: '/rag-chat', label: 'AI Research Chat', icon: MessageSquareText },
  { to: '/citations', label: 'Citation Generator', icon: Quote },
  { to: '/peer-review', label: 'Peer Review Simulator', icon: ClipboardCheck },
  { to: '/reports', label: 'Reports', icon: FileSpreadsheet },
  { to: '/settings', label: 'Settings', icon: Settings },
];

export default function Layout() {
  const { user, logout } = useAuth();
  const { projects, activeProjectId, selectProject } = useProjects();
  const navigate = useNavigate();

  const [mobileOpen, setMobileOpen] = useState(false);
  const [quickSearch, setQuickSearch] = useState('');
  const [notifOpen, setNotifOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [logoutOpen, setLogoutOpen] = useState(false);
  const [notifications, setNotifications] = useState([]);
  const [envStatus, setEnvStatus] = useState(null);

  useEffect(() => {
    let mounted = true;
    async function loadHeaderMeta() {
      try {
        const [dashRes, setRes] = await Promise.all([
          api.get('/api/dashboard/overview'),
          api.get('/api/settings/status'),
        ]);
        if (!mounted) return;
        setNotifications(dashRes.data.recent_activity || []);
        setEnvStatus(setRes.data.environment_status || null);
      } catch {
        // ignore transient errors
      }
    }
    loadHeaderMeta();
    return () => {
      mounted = false;
    };
  }, []);

  const handleQuickSearch = (e) => {
    e.preventDefault();
    if (!quickSearch.trim()) return;
    navigate(`/search?q=${encodeURIComponent(quickSearch.trim())}`);
    setQuickSearch('');
  };

  const handleConfirmLogout = () => {
    setLogoutOpen(false);
    logout();
    navigate('/login');
  };

  const initials = (user?.name || 'R')
    .split(' ')
    .map((p) => p[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();

  const SidebarContent = () => (
    <div className="flex flex-col h-full bg-white border-r border-slate-200">
      <div className="h-16 px-5 flex items-center gap-2.5 border-b border-slate-200 shrink-0">
        <div className="w-8 h-8 rounded-lg bg-[#2563EB] text-white flex items-center justify-center">
          <GraduationCap className="w-5 h-5" />
        </div>
        <div className="leading-tight">
          <div className="font-bold text-sm text-[#0F172A] tracking-tight">ScholarForge AI</div>
          <div className="text-[11px] text-slate-500">Literature Review Tool</div>
        </div>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-1" aria-label="Main navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2 rounded-lg text-[13.5px] font-medium transition-colors ${
                  isActive
                    ? 'bg-blue-50 text-[#2563EB]'
                    : 'text-slate-700 hover:bg-slate-100 hover:text-[#0F172A]'
                }`
              }
            >
              <Icon className="w-4 h-4 shrink-0" />
              <span className="truncate">{item.label}</span>
            </NavLink>
          );
        })}
      </nav>

      <div className="p-3 border-t border-slate-200 shrink-0">
        <button
          type="button"
          onClick={() => setLogoutOpen(true)}
          className="w-full flex items-center gap-3 px-3 py-2 rounded-lg text-[13.5px] font-medium text-red-600 hover:bg-red-50 transition-colors"
        >
          <LogOut className="w-4 h-4 shrink-0" />
          <span>Logout</span>
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex bg-[#F8FAFC] text-[#0F172A]">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:block w-64 shrink-0 sticky top-0 h-screen">
        <SidebarContent />
      </aside>

      {/* Mobile Sidebar Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="fixed inset-0 bg-slate-900/40" onClick={() => setMobileOpen(false)} />
          <div className="relative w-64 max-w-[80vw] h-full z-10">
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              className="absolute top-4 right-3 p-1.5 rounded-lg text-slate-500 hover:bg-slate-100"
              aria-label="Close navigation menu"
            >
              <X className="w-5 h-5" />
            </button>
            <SidebarContent />
          </div>
        </div>
      )}

      {/* Main Column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Header */}
        <header className="h-16 bg-white border-b border-slate-200 sticky top-0 z-30 px-4 sm:px-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 flex-1 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="lg:hidden p-2 rounded-lg text-slate-600 hover:bg-slate-100"
              aria-label="Open navigation menu"
            >
              <Menu className="w-5 h-5" />
            </button>

            {/* Quick Search Shortcut */}
            <form onSubmit={handleQuickSearch} className="relative flex-1 max-w-md">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={quickSearch}
                onChange={(e) => setQuickSearch(e.target.value)}
                placeholder="Search academic papers by topic or keyword..."
                className="w-full pl-9 pr-3 py-1.5 text-sm bg-[#F8FAFC] border border-slate-200 rounded-lg focus:outline-none focus:bg-white focus:ring-2 focus:ring-[#2563EB]"
              />
            </form>
          </div>

          <div className="flex items-center gap-2 sm:gap-3">
            {projects.length > 0 && (
              <select
                aria-label="Header active project"
                value={activeProjectId}
                onChange={(e) => selectProject(e.target.value)}
                className="hidden md:block text-xs font-medium border border-slate-200 rounded-lg px-2.5 py-1.5 bg-[#F8FAFC] text-[#0F172A] max-w-[200px] truncate"
              >
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title}
                  </option>
                ))}
              </select>
            )}

            {/* Notifications */}
            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  setNotifOpen((v) => !v);
                  setProfileOpen(false);
                }}
                className="p-2 rounded-lg text-slate-600 hover:bg-slate-100 relative"
                aria-label="Notifications"
              >
                <Bell className="w-4 h-4" />
                {envStatus && !envStatus.ai_ready && (
                  <span className="w-2 h-2 rounded-full bg-amber-500 absolute top-1.5 right-1.5" />
                )}
              </button>

              {notifOpen && (
                <div className="absolute right-0 mt-2 w-80 bg-white border border-slate-200 rounded-xl shadow-lg p-3 z-40">
                  <div className="flex items-center justify-between pb-2 mb-2 border-b border-slate-100">
                    <span className="text-xs font-semibold text-[#0F172A]">Workspace Notifications</span>
                    <span className="text-[11px] text-slate-500">Recent</span>
                  </div>
                  {envStatus && !envStatus.ai_ready && (
                    <div className="mb-2 p-2 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-800">
                      AI API key not configured. Add <code>GEMINI_API_KEY</code> or <code>OPENAI_API_KEY</code> in{' '}
                      <code>.env</code> for AI modules.
                    </div>
                  )}
                  <div className="max-h-60 overflow-y-auto space-y-2">
                    {notifications.length === 0 ? (
                      <p className="text-xs text-slate-500 py-3 text-center">No recent activity yet.</p>
                    ) : (
                      notifications.slice(0, 6).map((n, i) => (
                        <div key={n.id || i} className="text-xs p-2 rounded-lg bg-slate-50">
                          <div className="font-medium text-[#0F172A]">{n.description}</div>
                          <div className="text-[11px] text-slate-400 mt-0.5">
                            {new Date(n.created_at).toLocaleString()}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* Profile Menu */}
            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  setProfileOpen((v) => !v);
                  setNotifOpen(false);
                }}
                className="flex items-center gap-2 pl-2 pr-2.5 py-1 rounded-lg hover:bg-slate-100 transition-colors"
              >
                <div className="w-7 h-7 rounded-full bg-[#2563EB] text-white text-xs font-semibold flex items-center justify-center">
                  {initials}
                </div>
                <span className="hidden sm:inline text-sm font-medium text-[#0F172A] max-w-[120px] truncate">
                  {user?.name}
                </span>
                <ChevronDown className="w-3.5 h-3.5 text-slate-500" />
              </button>

              {profileOpen && (
                <div className="absolute right-0 mt-2 w-56 bg-white border border-slate-200 rounded-xl shadow-lg py-2 z-40">
                  <div className="px-3.5 py-2 border-b border-slate-100">
                    <div className="text-sm font-semibold text-[#0F172A] truncate">{user?.name}</div>
                    <div className="text-xs text-slate-500 truncate">{user?.email}</div>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setProfileOpen(false);
                      navigate('/settings');
                    }}
                    className="w-full text-left px-3.5 py-2 text-sm text-slate-700 hover:bg-slate-50 flex items-center gap-2"
                  >
                    <Settings className="w-4 h-4" />
                    Settings
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setProfileOpen(false);
                      setLogoutOpen(true);
                    }}
                    className="w-full text-left px-3.5 py-2 text-sm text-red-600 hover:bg-red-50 flex items-center gap-2"
                  >
                    <LogOut className="w-4 h-4" />
                    Logout
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        {/* Page Content */}
        <main className="flex-1 p-4 sm:p-6 lg:p-8 max-w-7xl w-full mx-auto">
          <Outlet />
        </main>
      </div>

      <ConfirmDialog
        open={logoutOpen}
        title="Sign out of ScholarForge AI?"
        message="Your research projects, uploaded papers, and analysis results remain safely saved in your workspace."
        confirmLabel="Logout"
        danger
        onConfirm={handleConfirmLogout}
        onCancel={() => setLogoutOpen(false)}
      />
    </div>
  );
}
