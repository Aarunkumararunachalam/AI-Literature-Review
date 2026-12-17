import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { CheckCircle2, Edit3, FolderPlus, Loader2, Trash2 } from 'lucide-react';
import api, { extractErrorMessage } from '../api/client';
import { useProjects } from '../context/ProjectContext';
import { AlertBanner, Card, ConfirmDialog, EmptyState, PageHeader } from '../components/UI';

export default function ProjectsPage() {
  const { projects, activeProjectId, selectProject, fetchProjects } = useProjects();
  const navigate = useNavigate();

  const [title, setTitle] = useState('');
  const [researchTopic, setResearchTopic] = useState('');
  const [description, setDescription] = useState('');
  const [editingId, setEditingId] = useState(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [deleteTarget, setDeleteTarget] = useState(null);

  const resetForm = () => {
    setTitle('');
    setResearchTopic('');
    setDescription('');
    setEditingId(null);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSuccess('');
    setSaving(true);
    try {
      if (editingId) {
        await api.put(`/api/projects/${editingId}`, {
          title,
          research_topic: researchTopic,
          description,
        });
        setSuccess('Research project updated.');
      } else {
        const { data } = await api.post('/api/projects', {
          title,
          research_topic: researchTopic,
          description,
        });
        selectProject(data.id);
        setSuccess(`Created project "${data.title}" and set it as active.`);
      }
      resetForm();
      await fetchProjects();
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to save research project.'));
    } finally {
      setSaving(false);
    }
  };

  const handleEdit = (proj) => {
    setEditingId(proj.id);
    setTitle(proj.title);
    setResearchTopic(proj.research_topic);
    setDescription(proj.description || '');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    try {
      await api.delete(`/api/projects/${deleteTarget.id}`);
      setSuccess(`Deleted project "${deleteTarget.title}".`);
      if (editingId === deleteTarget.id) resetForm();
      setDeleteTarget(null);
      await fetchProjects();
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to delete project.'));
      setDeleteTarget(null);
    }
  };

  return (
    <div>
      <PageHeader
        title="My Research Projects"
        subtitle="Organize your literature reviews into isolated workspaces with dedicated papers, ChromaDB vector collections, surveys, and reports."
      />

      <AlertBanner type="error" message={error} onClose={() => setError('')} />
      <AlertBanner type="success" message={success} onClose={() => setSuccess('')} />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Create / Edit Form */}
        <Card className="h-fit">
          <h2 className="text-base font-semibold text-[#0F172A] mb-4">
            {editingId ? 'Edit Research Project' : 'New Research Project'}
          </h2>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="proj-title" className="block text-sm font-medium text-slate-700 mb-1">
                Project Title
              </label>
              <input
                id="proj-title"
                type="text"
                required
                minLength={2}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g., Federated Learning in Healthcare"
                className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
              />
            </div>

            <div>
              <label htmlFor="proj-topic" className="block text-sm font-medium text-slate-700 mb-1">
                Research Topic / Keywords
              </label>
              <input
                id="proj-topic"
                type="text"
                required
                minLength={2}
                value={researchTopic}
                onChange={(e) => setResearchTopic(e.target.value)}
                placeholder="e.g., Privacy-preserving medical imaging AI"
                className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
              />
            </div>

            <div>
              <label htmlFor="proj-desc" className="block text-sm font-medium text-slate-700 mb-1">
                Description & Scope
              </label>
              <textarea
                id="proj-desc"
                rows={3}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Summarize inclusion criteria, research questions, or goals..."
                className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
              />
            </div>

            <div className="flex gap-2">
              <button
                type="submit"
                disabled={saving}
                className="flex-1 inline-flex items-center justify-center gap-2 px-4 py-2 bg-[#2563EB] hover:bg-blue-700 disabled:opacity-60 text-white text-sm font-semibold rounded-lg transition-colors"
              >
                {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <FolderPlus className="w-4 h-4" />}
                {editingId ? 'Save Changes' : 'Create Project'}
              </button>
              {editingId && (
                <button
                  type="button"
                  onClick={resetForm}
                  className="px-3 py-2 text-sm font-medium bg-slate-100 hover:bg-slate-200 rounded-lg"
                >
                  Cancel
                </button>
              )}
            </div>
          </form>
        </Card>

        {/* Project List */}
        <div className="lg:col-span-2 space-y-4">
          {projects.length === 0 ? (
            <EmptyState
              title="No research projects created"
              description="Create your first project on the left to start discovering academic papers or uploading PDFs."
            />
          ) : (
            projects.map((proj) => {
              const isActive = proj.id === activeProjectId;
              return (
                <Card
                  key={proj.id}
                  className={isActive ? 'border-[#2563EB] ring-1 ring-[#2563EB]/20' : ''}
                >
                  <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <h3 className="text-base font-bold text-[#0F172A]">{proj.title}</h3>
                        {isActive && (
                          <span className="inline-flex items-center gap-1 text-xs font-semibold px-2 py-0.5 rounded-full bg-blue-50 text-[#2563EB]">
                            <CheckCircle2 className="w-3 h-3" /> Active
                          </span>
                        )}
                      </div>
                      <p className="text-xs font-medium text-[#2563EB] mt-0.5">{proj.research_topic}</p>
                      {proj.description && (
                        <p className="text-sm text-slate-600 mt-2 leading-relaxed">{proj.description}</p>
                      )}
                      <div className="mt-3 flex flex-wrap gap-2 text-xs text-slate-600 tabular-nums">
                        <span className="px-2.5 py-1 rounded-md bg-slate-100">{proj.paper_count} / 10 Papers</span>
                        <span className="px-2.5 py-1 rounded-md bg-slate-100">{proj.analyzed_count} Summaries</span>
                        <span className="px-2.5 py-1 rounded-md bg-slate-100">{proj.survey_count} Surveys</span>
                      </div>
                    </div>

                    <div className="flex sm:flex-col items-center sm:items-end gap-2 shrink-0">
                      <button
                        type="button"
                        onClick={() => {
                          selectProject(proj.id);
                          navigate('/upload');
                        }}
                        className="px-3 py-1.5 text-xs font-semibold bg-[#2563EB] hover:bg-blue-700 text-white rounded-lg"
                      >
                        {isActive ? 'Open Papers' : 'Set Active'}
                      </button>
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => handleEdit(proj)}
                          className="p-1.5 text-slate-500 hover:text-[#2563EB] hover:bg-slate-100 rounded-lg"
                          aria-label={`Edit ${proj.title}`}
                        >
                          <Edit3 className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setDeleteTarget(proj)}
                          className="p-1.5 text-slate-500 hover:text-red-600 hover:bg-red-50 rounded-lg"
                          aria-label={`Delete ${proj.title}`}
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>
                  </div>
                </Card>
              );
            })
          )}
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Delete Research Project?"
        message={`This will permanently remove "${deleteTarget?.title}" along with all uploaded PDFs, summaries, RAG vectors, surveys, and reports.`}
        confirmLabel="Delete Project"
        danger
        onConfirm={handleConfirmDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
