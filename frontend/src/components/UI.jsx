import React from 'react';
import { AlertCircle, CheckCircle2, FolderOpen, Loader2, X } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useProjects } from '../context/ProjectContext';

export function PageHeader({ title, subtitle, actions }) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between mb-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-[#0F172A]">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-600 max-w-3xl">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Card({ children, className = '' }) {
  return (
    <div className={`bg-white border border-slate-200 rounded-xl p-5 ${className}`}>
      {children}
    </div>
  );
}

export function AlertBanner({ type = 'info', message, onClose }) {
  if (!message) return null;
  const styles = {
    error: 'bg-red-50 border-red-200 text-red-800',
    success: 'bg-emerald-50 border-emerald-200 text-emerald-800',
    warning: 'bg-amber-50 border-amber-200 text-amber-800',
    info: 'bg-blue-50 border-blue-200 text-blue-800',
  };
  return (
    <div className={`flex items-start gap-3 px-4 py-3 rounded-xl border text-sm mb-4 ${styles[type] || styles.info}`}>
      {type === 'success' ? (
        <CheckCircle2 className="w-4 h-4 mt-0.5 shrink-0" />
      ) : (
        <AlertCircle className="w-4 h-4 mt-0.5 shrink-0" />
      )}
      <div className="flex-1 leading-relaxed">{message}</div>
      {onClose && (
        <button
          type="button"
          onClick={onClose}
          className="opacity-70 hover:opacity-100 p-0.5 rounded"
          aria-label="Dismiss notification"
        >
          <X className="w-4 h-4" />
        </button>
      )}
    </div>
  );
}

export function LoadingState({ label = 'Processing request...' }) {
  return (
    <div className="flex flex-col items-center justify-center py-12 text-slate-600">
      <Loader2 className="w-7 h-7 animate-spin text-[#2563EB] mb-3" />
      <p className="text-sm font-medium">{label}</p>
    </div>
  );
}

export function EmptyState({ icon: Icon = FolderOpen, title, description, action }) {
  return (
    <div className="bg-white border border-dashed border-slate-300 rounded-xl py-12 px-6 text-center">
      <div className="mx-auto w-11 h-11 rounded-full bg-blue-50 text-[#2563EB] flex items-center justify-center mb-3">
        <Icon className="w-5 h-5" />
      </div>
      <h3 className="text-base font-semibold text-[#0F172A]">{title}</h3>
      <p className="mt-1 text-sm text-slate-500 max-w-md mx-auto">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ConfirmDialog({ open, title, message, confirmLabel = 'Confirm', danger = false, onConfirm, onCancel }) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 px-4">
      <div className="bg-white border border-slate-200 rounded-xl max-w-md w-full p-6 shadow-lg">
        <h3 className="text-lg font-semibold text-[#0F172A]">{title}</h3>
        <p className="mt-2 text-sm text-slate-600 leading-relaxed">{message}</p>
        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            className="px-4 py-2 text-sm font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-lg transition-colors"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            className={`px-4 py-2 text-sm font-medium text-white rounded-lg transition-colors ${
              danger ? 'bg-red-600 hover:bg-red-700' : 'bg-[#2563EB] hover:bg-blue-700'
            }`}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

export function ActiveProjectGuard({ children }) {
  const { projects, activeProject, activeProjectId, selectProject, loadingProjects } = useProjects();

  if (loadingProjects && projects.length === 0) {
    return <LoadingState label="Loading research projects..." />;
  }

  if (projects.length === 0) {
    return (
      <EmptyState
        title="No Research Project Yet"
        description="Create a research project first to organize your papers, summaries, RAG chat, citations, and reports."
        action={
          <Link
            to="/projects"
            className="inline-flex items-center gap-2 px-4 py-2 bg-[#2563EB] text-white text-sm font-medium rounded-lg hover:bg-blue-700 transition-colors"
          >
            Create Research Project
          </Link>
        }
      />
    );
  }

  return (
    <div>
      <div className="mb-5 bg-white border border-slate-200 rounded-xl px-4 py-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="flex items-center gap-2 text-sm">
          <span className="font-medium text-slate-500">Active Project:</span>
          <span className="font-semibold text-[#0F172A]">{activeProject?.title}</span>
          {activeProject?.research_topic && (
            <span className="hidden md:inline-block text-xs px-2 py-0.5 rounded-full bg-blue-50 text-[#2563EB] border border-blue-100">
              {activeProject.research_topic}
            </span>
          )}
        </div>
        <select
          aria-label="Switch active research project"
          value={activeProjectId}
          onChange={(e) => selectProject(e.target.value)}
          className="text-sm border border-slate-300 rounded-lg px-3 py-1.5 bg-white text-[#0F172A] focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
        >
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.title} ({p.paper_count} papers)
            </option>
          ))}
        </select>
      </div>
      {children}
    </div>
  );
}
