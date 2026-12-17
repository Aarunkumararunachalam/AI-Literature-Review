import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  BookOpen,
  FileText,
  FileUp,
  FolderKanban,
  GitCompare,
  Lightbulb,
  MessageSquareText,
  Search,
  Sparkles,
  ArrowRight,
} from 'lucide-react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import api, { extractErrorMessage } from '../api/client';
import { useProjects } from '../context/ProjectContext';
import { AlertBanner, Card, LoadingState, PageHeader } from '../components/UI';

export default function DashboardPage() {
  const navigate = useNavigate();
  const { selectProject } = useProjects();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const res = await api.get('/api/dashboard/overview');
        if (active) setData(res.data);
      } catch (err) {
        if (active) setError(extractErrorMessage(err, 'Failed to load dashboard overview.'));
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, []);

  if (loading) return <LoadingState label="Loading research workspace overview..." />;

  const stats = data?.stats || {};
  const recentProjects = data?.recent_projects || [];
  const recentActivity = data?.recent_activity || [];
  const papersBySource = data?.papers_by_source || [];

  const statItems = [
    { label: 'Research Projects', value: stats.total_projects ?? 0, icon: FolderKanban, to: '/projects' },
    { label: 'Papers in Workspace', value: stats.total_papers ?? 0, icon: FileText, to: '/upload' },
    { label: 'Papers Summarized', value: stats.papers_analyzed ?? 0, icon: Sparkles, to: '/upload' },
    { label: 'Literature Surveys', value: stats.surveys_generated ?? 0, icon: BookOpen, to: '/literature-survey' },
  ];

  const quickActions = [
    { title: 'Search Academic Papers', desc: 'Query Semantic Scholar, arXiv & Crossref', icon: Search, to: '/search' },
    { title: 'Upload & Extract PDFs', desc: 'Batch upload up to 10 PDFs with PyMuPDF', icon: FileUp, to: '/upload' },
    { title: 'Compare Methodologies', desc: 'Side-by-side matrix across papers', icon: GitCompare, to: '/compare' },
    { title: 'Detect Research Gaps', desc: 'Evidence-based limitations & opportunities', icon: Lightbulb, to: '/research-gaps' },
    { title: 'Ask RAG Research Chat', desc: 'Page-cited Q&A across indexed papers', icon: MessageSquareText, to: '/rag-chat' },
    { title: 'Generate Literature Survey', desc: 'Structured 11-section academic survey', icon: BookOpen, to: '/literature-survey' },
  ];

  return (
    <div>
      <PageHeader
        title="Research Workspace Dashboard"
        subtitle="Real-time overview of your academic literature projects, extracted papers, AI syntheses, and RAG pipelines."
        actions={
          <>
            <Link
              to="/search"
              className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium border border-slate-300 bg-white hover:bg-slate-50 rounded-lg transition-colors"
            >
              <Search className="w-4 h-4" />
              Search Papers
            </Link>
            <Link
              to="/projects"
              className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium bg-[#2563EB] hover:bg-blue-700 text-white rounded-lg transition-colors"
            >
              <FolderKanban className="w-4 h-4" />
              Manage Projects
            </Link>
          </>
        }
      />

      <AlertBanner type="error" message={error} onClose={() => setError('')} />

      {/* Summary Metrics */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        {statItems.map((item) => {
          const Icon = item.icon;
          return (
            <Link
              key={item.label}
              to={item.to}
              className="bg-white border border-slate-200 hover:border-blue-300 rounded-xl p-5 transition-colors flex items-center justify-between"
            >
              <div>
                <div className="text-xs font-medium text-slate-500">{item.label}</div>
                <div className="mt-1.5 text-2xl font-bold text-[#0F172A] tabular-nums">{item.value}</div>
              </div>
              <div className="w-10 h-10 rounded-lg bg-blue-50 text-[#2563EB] flex items-center justify-center">
                <Icon className="w-5 h-5" />
              </div>
            </Link>
          );
        })}
      </div>

      {/* Quick Actions */}
      <Card className="mb-6">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-base font-semibold text-[#0F172A]">Research Workflows & Quick Actions</h2>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {quickActions.map((act) => {
            const Icon = act.icon;
            return (
              <Link
                key={act.title}
                to={act.to}
                className="group p-3.5 rounded-xl border border-slate-200 hover:border-[#2563EB] hover:bg-blue-50/30 transition-colors flex items-start gap-3"
              >
                <div className="w-9 h-9 rounded-lg bg-slate-100 group-hover:bg-blue-100 text-slate-700 group-hover:text-[#2563EB] flex items-center justify-center shrink-0">
                  <Icon className="w-4 h-4" />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-semibold text-[#0F172A] flex items-center justify-between">
                    <span>{act.title}</span>
                    <ArrowRight className="w-3.5 h-3.5 opacity-0 group-hover:opacity-100 text-[#2563EB] transition-opacity" />
                  </div>
                  <p className="text-xs text-slate-500 mt-0.5">{act.desc}</p>
                </div>
              </Link>
            );
          })}
        </div>
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Recent Projects */}
        <Card className="lg:col-span-2">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-base font-semibold text-[#0F172A]">Recent Research Projects</h2>
            <Link to="/projects" className="text-xs font-semibold text-[#2563EB] hover:underline">
              View all
            </Link>
          </div>
          {recentProjects.length === 0 ? (
            <div className="py-8 text-center text-sm text-slate-500">
              No projects created yet.{' '}
              <Link to="/projects" className="text-[#2563EB] font-medium hover:underline">
                Create your first research project
              </Link>
              .
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {recentProjects.map((proj) => (
                <div key={proj.id} className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-semibold text-sm text-[#0F172A] truncate">{proj.title}</div>
                    <div className="text-xs text-slate-500 truncate">{proj.research_topic}</div>
                  </div>
                  <div className="flex items-center gap-3 shrink-0">
                    <span className="text-xs px-2.5 py-1 rounded-full bg-slate-100 text-slate-700 tabular-nums">
                      {proj.paper_count} papers · {proj.analyzed_count} summaries
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        selectProject(proj.id);
                        navigate('/upload');
                      }}
                      className="text-xs font-semibold text-[#2563EB] hover:underline"
                    >
                      Open
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>

        {/* Sources Breakdown Chart */}
        <Card>
          <h2 className="text-base font-semibold text-[#0F172A] mb-4">Papers by Source</h2>
          {papersBySource.length === 0 ? (
            <div className="py-10 text-center text-xs text-slate-500">
              Add papers via Academic Search or PDF Upload to see source distribution.
            </div>
          ) : (
            <div className="h-52">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={papersBySource} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#475569' }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: '#475569' }} />
                  <Tooltip />
                  <Bar dataKey="value" fill="#2563EB" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>
      </div>

      {/* Recent Activity */}
      <Card className="mt-6">
        <h2 className="text-base font-semibold text-[#0F172A] mb-3">Recent Research Activity</h2>
        {recentActivity.length === 0 ? (
          <p className="text-sm text-slate-500 py-4">No activity recorded yet.</p>
        ) : (
          <div className="space-y-2">
            {recentActivity.map((act, idx) => (
              <div
                key={act.id || idx}
                className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 px-3 py-2 rounded-lg bg-[#F8FAFC] border border-slate-100 text-sm"
              >
                <span className="text-[#0F172A]">{act.description}</span>
                <span className="text-xs text-slate-400 tabular-nums">
                  {new Date(act.created_at).toLocaleString()}
                </span>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
