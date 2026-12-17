import React, { useEffect, useState } from 'react';
import { GitCompare, Loader2 } from 'lucide-react';
import api, { extractErrorMessage } from '../api/client';
import { useProjects } from '../context/ProjectContext';
import { ActiveProjectGuard, AlertBanner, Card, EmptyState, LoadingState, PageHeader } from '../components/UI';

export default function ComparePapersPage() {
  return (
    <div>
      <PageHeader
        title="Multi-Paper Comparison"
        subtitle="Select two or more papers in your active project to generate an evidence-grounded side-by-side comparison matrix."
      />
      <ActiveProjectGuard>
        <CompareContent />
      </ActiveProjectGuard>
    </div>
  );
}

function CompareContent() {
  const { activeProjectId } = useProjects();
  const [papers, setPapers] = useState([]);
  const [selectedIds, setSelectedIds] = useState([]);
  const [comparison, setComparison] = useState(null);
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
        const [pRes, cRes] = await Promise.all([
          api.get(`/api/papers/project/${activeProjectId}`),
          api.get(`/api/analysis/comparisons/${activeProjectId}`),
        ]);
        if (!active) return;
        setPapers(pRes.data);
        setSelectedIds(pRes.data.map((p) => p.id));
        setComparison(cRes.data[0]?.comparison_content || null);
      } catch (err) {
        if (active) setError(extractErrorMessage(err, 'Failed to load papers for comparison.'));
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [activeProjectId]);

  const togglePaper = (id) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleRunComparison = async () => {
    if (selectedIds.length < 2) {
      setError('Select at least 2 papers to run comparison.');
      return;
    }
    setError('');
    setNotice('');
    setRunning(true);
    try {
      const { data } = await api.post(`/api/analysis/compare/${activeProjectId}`, {
        paper_ids: selectedIds,
      });
      setComparison(data.comparison_content);
      if (data.ai_meta?.notice) setNotice(data.ai_meta.notice);
    } catch (err) {
      setError(extractErrorMessage(err, 'Comparison generation failed.'));
    } finally {
      setRunning(false);
    }
  };

  if (loading) return <LoadingState label="Loading project papers and previous comparisons..." />;

  if (papers.length < 2) {
    return (
      <EmptyState
        icon={GitCompare}
        title="At least 2 papers required"
        description="Upload or import at least 2 papers into the active project to compare objectives, methodologies, datasets, and metrics."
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
            <h2 className="text-base font-semibold text-[#0F172A]">Select Papers to Compare ({selectedIds.length} selected)</h2>
            <p className="text-xs text-slate-500">All fields are grounded strictly in extracted paper text and summaries.</p>
          </div>
          <button
            type="button"
            disabled={running || selectedIds.length < 2}
            onClick={handleRunComparison}
            className="inline-flex items-center gap-2 px-4 py-2 bg-[#2563EB] hover:bg-blue-700 disabled:opacity-60 text-white text-sm font-semibold rounded-lg"
          >
            {running ? <Loader2 className="w-4 h-4 animate-spin" /> : <GitCompare className="w-4 h-4" />}
            {running ? 'Comparing Papers...' : 'Generate Comparison'}
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {papers.map((p) => (
            <label
              key={p.id}
              className="flex items-start gap-2.5 p-2.5 rounded-lg border border-slate-200 hover:bg-slate-50 cursor-pointer text-sm"
            >
              <input
                type="checkbox"
                checked={selectedIds.includes(p.id)}
                onChange={() => togglePaper(p.id)}
                className="mt-1 rounded text-[#2563EB]"
              />
              <span className="font-medium text-[#0F172A] leading-snug">{p.title}</span>
            </label>
          ))}
        </div>
      </Card>

      {running ? (
        <LoadingState label="Synthesizing multi-paper comparative matrix..." />
      ) : comparison ? (
        <div className="space-y-6">
          <Card className="overflow-hidden">
            <h3 className="text-base font-bold text-[#0F172A] mb-3">Side-by-Side Comparison Matrix</h3>
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left border-collapse min-w-[1000px]">
                <thead>
                  <tr className="bg-blue-50 text-[#0F172A] border-b border-slate-200">
                    <th className="p-3 font-semibold">Paper</th>
                    <th className="p-3 font-semibold">Objective</th>
                    <th className="p-3 font-semibold">Problem</th>
                    <th className="p-3 font-semibold">Methodology</th>
                    <th className="p-3 font-semibold">Algorithms</th>
                    <th className="p-3 font-semibold">Dataset</th>
                    <th className="p-3 font-semibold">Metrics</th>
                    <th className="p-3 font-semibold">Results</th>
                    <th className="p-3 font-semibold">Advantages</th>
                    <th className="p-3 font-semibold">Limitations</th>
                    <th className="p-3 font-semibold">Contributions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {(comparison.comparison_table || []).map((row, i) => (
                    <tr key={row.paper_id || i} className="align-top hover:bg-slate-50">
                      <td className="p-3 font-semibold text-[#0F172A] min-w-[160px]">{row.paper_title}</td>
                      <td className="p-3 text-slate-700">{row.research_objective}</td>
                      <td className="p-3 text-slate-700">{row.problem_addressed}</td>
                      <td className="p-3 text-slate-700">{row.methodology}</td>
                      <td className="p-3 text-slate-700">{row.algorithms}</td>
                      <td className="p-3 text-slate-700">{row.dataset}</td>
                      <td className="p-3 text-slate-700">{row.evaluation_metrics}</td>
                      <td className="p-3 text-slate-700">{row.results}</td>
                      <td className="p-3 text-slate-700">{row.advantages}</td>
                      <td className="p-3 text-slate-700">{row.limitations}</td>
                      <td className="p-3 text-slate-700">{row.research_contributions}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {[
              { title: 'Common Methodologies', items: comparison.common_methodologies },
              { title: 'Different Approaches', items: comparison.different_approaches },
              { title: 'Common Findings', items: comparison.common_findings },
              { title: 'Conflicting Findings', items: comparison.conflicting_findings },
            ].map((block) => (
              <Card key={block.title}>
                <h4 className="text-sm font-bold text-[#0F172A] mb-2">{block.title}</h4>
                <ul className="list-disc pl-5 space-y-1 text-sm text-slate-700">
                  {(block.items || []).map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </Card>
            ))}
          </div>

          <Card>
            <h4 className="text-sm font-bold text-[#0F172A] mb-2">Overall Comparative Analysis</h4>
            <p className="text-sm text-slate-700 leading-relaxed whitespace-pre-line">
              {comparison.overall_comparative_analysis}
            </p>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
