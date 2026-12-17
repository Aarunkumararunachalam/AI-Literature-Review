import React, { useEffect, useState } from 'react';
import { BookOpen, Download, Edit3, Loader2, Save } from 'lucide-react';
import api, { extractErrorMessage } from '../api/client';
import { useProjects } from '../context/ProjectContext';
import { ActiveProjectGuard, AlertBanner, Card, EmptyState, LoadingState, PageHeader } from '../components/UI';

const TEXT_SECTIONS = [
  { key: 'introduction', label: '1. Introduction' },
  { key: 'background', label: '2. Background of the Research Topic' },
  { key: 'review_of_existing_research', label: '3. Review of Existing Research' },
  { key: 'comparison_of_methodologies', label: '5. Comparison of Existing Methodologies' },
  { key: 'comparative_findings', label: '6. Comparative Findings' },
  { key: 'research_limitations', label: '7. Research Limitations' },
  { key: 'identified_research_gaps', label: '8. Identified Research Gaps' },
  { key: 'future_research_directions', label: '9. Future Research Directions' },
  { key: 'conclusion', label: '10. Conclusion' },
];

export default function LiteratureSurveyPage() {
  return (
    <div>
      <PageHeader
        title="Literature Survey Generator"
        subtitle="Generate, edit, and export a complete 11-section academic literature survey grounded in your project papers."
      />
      <ActiveProjectGuard>
        <SurveyContent />
      </ActiveProjectGuard>
    </div>
  );
}

function SurveyContent() {
  const { activeProject, activeProjectId, fetchProjects } = useProjects();
  const [papers, setPapers] = useState([]);
  const [selectedIds, setSelectedIds] = useState([]);
  const [title, setTitle] = useState('');
  const [citationStyle, setCitationStyle] = useState('APA');
  const [survey, setSurvey] = useState(null);
  const [editing, setEditing] = useState(false);
  const [draftContent, setDraftContent] = useState(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [exporting, setExporting] = useState('');
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  useEffect(() => {
    let active = true;
    async function load() {
      if (!activeProjectId) return;
      setLoading(true);
      setError('');
      try {
        const [pRes, sRes] = await Promise.all([
          api.get(`/api/papers/project/${activeProjectId}`),
          api.get(`/api/analysis/literature-surveys/${activeProjectId}`),
        ]);
        if (!active) return;
        setPapers(pRes.data);
        setSelectedIds(pRes.data.map((p) => p.id));
        const latest = sRes.data[0] || null;
        setSurvey(latest);
        setTitle(latest?.title || `Literature Survey on ${activeProject?.research_topic || ''}`);
        setCitationStyle(latest?.citation_style || 'APA');
      } catch (err) {
        if (active) setError(extractErrorMessage(err, 'Failed to load survey data.'));
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [activeProjectId, activeProject?.research_topic]);

  const handleGenerate = async () => {
    setError('');
    setSuccess('');
    setGenerating(true);
    try {
      const { data } = await api.post(`/api/analysis/literature-survey/${activeProjectId}`, {
        paper_ids: selectedIds,
        title: title.trim() || undefined,
        citation_style: citationStyle,
      });
      setSurvey(data);
      setEditing(false);
      setSuccess(
        data.ai_meta?.notice
          ? `Literature survey generated and saved. ${data.ai_meta.notice}`
          : 'Literature survey generated and saved.'
      );
      fetchProjects();
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to generate literature survey.'));
    } finally {
      setGenerating(false);
    }
  };

  const handleSaveEdits = async () => {
    if (!survey || !draftContent) return;
    setSaving(true);
    setError('');
    try {
      const { data } = await api.put(`/api/analysis/literature-survey/${survey.id}`, {
        title,
        citation_style: citationStyle,
        content: draftContent,
      });
      setSurvey(data);
      setEditing(false);
      setSuccess('Literature survey edits saved.');
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to save edits.'));
    } finally {
      setSaving(false);
    }
  };

  const handleExport = async (fmt) => {
    if (!survey) return;
    setExporting(fmt);
    setError('');
    try {
      const { data } = await api.post('/api/reports/generate', {
        project_id: activeProjectId,
        report_type: 'literature_survey',
        format: fmt,
        survey_id: survey.id,
        title: survey.title,
      });
      const dl = await api.get(`/api/reports/${data.id}/download`, { responseType: 'blob' });
      const url = URL.createObjectURL(dl.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = data.filename || `literature_survey.${fmt}`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(extractErrorMessage(err, `Failed to export ${fmt.toUpperCase()}.`));
    } finally {
      setExporting('');
    }
  };

  if (loading) return <LoadingState label="Loading project papers and literature surveys..." />;

  if (papers.length === 0) {
    return (
      <EmptyState
        icon={BookOpen}
        title="No papers available"
        description="Add or upload research papers first to generate a structured literature survey."
      />
    );
  }

  const content = survey?.content || {};

  return (
    <div className="space-y-6">
      <AlertBanner type="error" message={error} onClose={() => setError('')} />
      <AlertBanner type="success" message={success} onClose={() => setSuccess('')} />

      <Card>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4">
          <div className="md:col-span-2">
            <label htmlFor="survey-title" className="block text-xs font-semibold text-slate-600 mb-1">
              Survey Title
            </label>
            <input
              id="survey-title"
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg"
            />
          </div>
          <div>
            <label htmlFor="survey-style" className="block text-xs font-semibold text-slate-600 mb-1">
              Citation Style
            </label>
            <select
              id="survey-style"
              value={citationStyle}
              onChange={(e) => setCitationStyle(e.target.value)}
              className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white"
            >
              <option value="APA">APA 7th Edition</option>
              <option value="IEEE">IEEE</option>
              <option value="MLA">MLA 9th Edition</option>
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="text-xs text-slate-500">
            Using {selectedIds.length} of {papers.length} project papers
          </span>
          <button
            type="button"
            disabled={generating || selectedIds.length === 0}
            onClick={handleGenerate}
            className="inline-flex items-center gap-2 px-4 py-2 bg-[#2563EB] hover:bg-blue-700 disabled:opacity-60 text-white text-sm font-semibold rounded-lg"
          >
            {generating ? <Loader2 className="w-4 h-4 animate-spin" /> : <BookOpen className="w-4 h-4" />}
            {generating ? 'Synthesizing Survey...' : 'Generate Literature Survey'}
          </button>
        </div>
      </Card>

      {generating ? (
        <LoadingState label="Drafting 11-section academic literature survey..." />
      ) : survey ? (
        <Card>
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 mb-5 border-b border-slate-200">
            <div>
              <h2 className="text-lg font-bold text-[#0F172A]">{survey.title}</h2>
              <p className="text-xs text-slate-500">Citation Style: {survey.citation_style}</p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {!editing ? (
                <button
                  type="button"
                  onClick={() => {
                    setDraftContent({ ...content });
                    setEditing(true);
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold border border-slate-300 hover:bg-slate-50 rounded-lg"
                >
                  <Edit3 className="w-3.5 h-3.5" /> Edit Survey
                </button>
              ) : (
                <button
                  type="button"
                  disabled={saving}
                  onClick={handleSaveEdits}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-[#2563EB] text-white rounded-lg"
                >
                  {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
                  Save Edits
                </button>
              )}

              <button
                type="button"
                disabled={Boolean(exporting)}
                onClick={() => handleExport('pdf')}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold border border-slate-300 hover:bg-slate-50 rounded-lg"
              >
                <Download className="w-3.5 h-3.5" />
                {exporting === 'pdf' ? 'Exporting...' : 'Export PDF'}
              </button>

              <button
                type="button"
                disabled={Boolean(exporting)}
                onClick={() => handleExport('docx')}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold border border-slate-300 hover:bg-slate-50 rounded-lg"
              >
                <Download className="w-3.5 h-3.5" />
                {exporting === 'docx' ? 'Exporting...' : 'Export DOCX'}
              </button>
            </div>
          </div>

          <div className="space-y-5">
            {TEXT_SECTIONS.slice(0, 3).map((sec) => (
              <div key={sec.key}>
                <h3 className="text-sm font-bold text-[#0F172A] mb-1.5">{sec.label}</h3>
                {editing ? (
                  <textarea
                    rows={4}
                    value={draftContent?.[sec.key] || ''}
                    onChange={(e) => setDraftContent((prev) => ({ ...prev, [sec.key]: e.target.value }))}
                    className="w-full text-sm border border-slate-300 rounded-lg p-2.5"
                  />
                ) : (
                  <p className="text-sm text-slate-700 leading-relaxed whitespace-pre-line">{content[sec.key]}</p>
                )}
              </div>
            ))}

            {/* Section 4: Paper-wise Contributions */}
            {Array.isArray(content.paper_wise_contributions) && content.paper_wise_contributions.length > 0 && (
              <div>
                <h3 className="text-sm font-bold text-[#0F172A] mb-2">4. Paper-wise Research Contributions</h3>
                <div className="space-y-2">
                  {content.paper_wise_contributions.map((item, idx) => (
                    <div key={idx} className="p-3 rounded-lg bg-[#F8FAFC] border border-slate-200 text-sm">
                      <span className="font-semibold text-[#2563EB]">{item.citation}</span>{' '}
                      <span className="font-semibold text-[#0F172A]">{item.title}:</span>{' '}
                      <span className="text-slate-700">{item.contribution}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {TEXT_SECTIONS.slice(3).map((sec) => (
              <div key={sec.key}>
                <h3 className="text-sm font-bold text-[#0F172A] mb-1.5">{sec.label}</h3>
                {editing ? (
                  <textarea
                    rows={4}
                    value={draftContent?.[sec.key] || ''}
                    onChange={(e) => setDraftContent((prev) => ({ ...prev, [sec.key]: e.target.value }))}
                    className="w-full text-sm border border-slate-300 rounded-lg p-2.5"
                  />
                ) : (
                  <p className="text-sm text-slate-700 leading-relaxed whitespace-pre-line">{content[sec.key]}</p>
                )}
              </div>
            ))}

            {/* Section 11: References */}
            {Array.isArray(content.references) && content.references.length > 0 && (
              <div className="pt-4 border-t border-slate-200">
                <h3 className="text-sm font-bold text-[#0F172A] mb-2">11. References</h3>
                <ol className="list-decimal pl-5 space-y-1.5 text-xs text-slate-700">
                  {content.references.map((ref, idx) => (
                    <li key={idx}>{ref}</li>
                  ))}
                </ol>
              </div>
            )}
          </div>
        </Card>
      ) : null}
    </div>
  );
}
