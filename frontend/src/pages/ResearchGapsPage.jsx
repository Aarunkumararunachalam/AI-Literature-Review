import React, { useEffect, useState } from 'react';
import { Lightbulb, Loader2 } from 'lucide-react';
import api, { extractErrorMessage } from '../api/client';
import { useProjects } from '../context/ProjectContext';
import { ActiveProjectGuard, AlertBanner, Card, EmptyState, LoadingState, PageHeader } from '../components/UI';

const CATEGORY_LABELS = {
  explicit_author_limitation: { label: 'Explicit Author Limitation', cls: 'bg-amber-50 text-amber-800 border-amber-200' },
  author_suggested_future_work: { label: 'Author-Suggested Future Work', cls: 'bg-blue-50 text-[#2563EB] border-blue-200' },
  ai_inferred_opportunity: { label: 'AI-Inferred Opportunity', cls: 'bg-purple-50 text-purple-800 border-purple-200' },
};

export default function ResearchGapsPage() {
  return (
    <div>
      <PageHeader
        title="Research Gap Analysis"
        subtitle="Identify limitations, methodological bottlenecks, and potential research opportunities strictly grounded in your analyzed papers."
      />
      <ActiveProjectGuard>
        <ResearchGapsContent />
      </ActiveProjectGuard>
    </div>
  );
}

function ResearchGapsContent() {
  const { activeProjectId } = useProjects();
  const [papers, setPapers] = useState([]);
  const [selectedIds, setSelectedIds] = useState([]);
  const [gapData, setGapData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    let active = true;
    async function load() {
      if (!activeProjectId) return;
      setLoading(true);
      setError('');
      try {
        const [pRes, gRes] = await Promise.all([
          api.get(`/api/papers/project/${activeProjectId}`),
          api.get(`/api/analysis/research-gaps/${activeProjectId}`),
        ]);
        if (!active) return;
        setPapers(pRes.data);
        setSelectedIds(pRes.data.map((p) => p.id));
        setGapData(gRes.data[0]?.gap_analysis || null);
      } catch (err) {
        if (active) setError(extractErrorMessage(err, 'Failed to load gap analysis.'));
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [activeProjectId]);

  const handleAnalyze = async () => {
    setError('');
    setNotice('');
    setRunning(true);
    try {
      const { data } = await api.post(`/api/analysis/research-gaps/${activeProjectId}`, {
        paper_ids: selectedIds,
      });
      setGapData(data.gap_analysis);
      if (data.ai_meta?.notice) setNotice(data.ai_meta.notice);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to analyze research gaps.'));
    } finally {
      setRunning(false);
    }
  };

  if (loading) return <LoadingState label="Loading research papers and gap history..." />;

  if (papers.length === 0) {
    return (
      <EmptyState
        icon={Lightbulb}
        title="No papers in project"
        description="Upload or add papers to this project before running research gap detection."
      />
    );
  }

  return (
    <div className="space-y-6">
      <AlertBanner type="error" message={error} onClose={() => setError('')} />
      <AlertBanner type="info" message={notice} onClose={() => setNotice('')} />

      <Card>
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-3">
          <div>
            <h2 className="text-base font-semibold text-[#0F172A]">Corpus for Gap Detection ({selectedIds.length} papers)</h2>
            <p className="text-xs text-slate-500">Distinguishes explicit author limitations, author-suggested future work, and AI-inferred opportunities.</p>
          </div>
          <button
            type="button"
            disabled={running || selectedIds.length === 0}
            onClick={handleAnalyze}
            className="inline-flex items-center gap-2 px-4 py-2 bg-[#2563EB] hover:bg-blue-700 disabled:opacity-60 text-white text-sm font-semibold rounded-lg"
          >
            {running ? <Loader2 className="w-4 h-4 animate-spin" /> : <Lightbulb className="w-4 h-4" />}
            {running ? 'Analyzing Gaps...' : 'Analyze Research Gaps'}
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {papers.map((p) => (
            <label key={p.id} className="flex items-start gap-2 p-2.5 rounded-lg border border-slate-200 text-sm cursor-pointer">
              <input
                type="checkbox"
                checked={selectedIds.includes(p.id)}
                onChange={() =>
                  setSelectedIds((prev) =>
                    prev.includes(p.id) ? prev.filter((x) => x !== p.id) : [...prev, p.id]
                  )
                }
                className="mt-1 rounded text-[#2563EB]"
              />
              <span className="font-medium text-[#0F172A]">{p.title}</span>
            </label>
          ))}
        </div>
      </Card>

      {running ? (
        <LoadingState label="Detecting limitations, unexplored combinations, and research questions..." />
      ) : gapData ? (
        <div className="space-y-5">
          {gapData.scope_disclaimer && (
            <AlertBanner type="info" message={gapData.scope_disclaimer} />
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {[
              { title: 'Dataset Limitations', items: gapData.dataset_limitations },
              { title: 'Methodological Limitations', items: gapData.methodological_limitations },
              { title: 'Performance Limitations', items: gapData.performance_limitations },
              { title: 'Unexplored Technique Combinations', items: gapData.unexplored_combinations },
            ].map((sec) => (
              <Card key={sec.title}>
                <h3 className="text-sm font-bold text-[#0F172A] mb-2">{sec.title}</h3>
                <ul className="list-disc pl-5 space-y-1 text-sm text-slate-700">
                  {(sec.items || []).map((it, idx) => (
                    <li key={idx}>{it}</li>
                  ))}
                </ul>
              </Card>
            ))}
          </div>

          <div className="space-y-4">
            <h3 className="text-base font-bold text-[#0F172A]">Identified Potential Research Gaps</h3>
            {(gapData.gaps || []).map((gap, idx) => {
              const cat = CATEGORY_LABELS[gap.category] || CATEGORY_LABELS.ai_inferred_opportunity;
              return (
                <Card key={idx}>
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                    <h4 className="text-base font-bold text-[#0F172A]">{gap.gap_title}</h4>
                    <span className={`text-xs font-semibold px-2.5 py-0.5 rounded-full border ${cat.cls}`}>
                      {cat.label}
                    </span>
                  </div>
                  <p className="text-sm text-slate-700 leading-relaxed mb-3">{gap.detailed_explanation}</p>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs bg-[#F8FAFC] p-3.5 rounded-lg border border-slate-200">
                    <div>
                      <span className="font-semibold text-[#0F172A]">Supporting Papers:</span>{' '}
                      <span className="text-slate-700">{(gap.supporting_paper_references || []).join('; ')}</span>
                    </div>
                    <div>
                      <span className="font-semibold text-[#0F172A]">Evidence:</span>{' '}
                      <span className="text-slate-700">{gap.evidence_from_papers}</span>
                    </div>
                    <div>
                      <span className="font-semibold text-[#0F172A]">Why It Matters:</span>{' '}
                      <span className="text-slate-700">{gap.why_important}</span>
                    </div>
                    <div>
                      <span className="font-semibold text-[#0F172A]">Possible Direction:</span>{' '}
                      <span className="text-slate-700">{gap.possible_research_direction}</span>
                    </div>
                    <div className="md:col-span-2 pt-2 border-t border-slate-200">
                      <span className="font-semibold text-[#2563EB]">Suggested Research Question:</span>{' '}
                      <span className="text-[#0F172A] font-medium">{gap.suggested_research_question}</span>
                    </div>
                  </div>
                </Card>
              );
            })}
          </div>
        </div>
      ) : null}
    </div>
  );
}
