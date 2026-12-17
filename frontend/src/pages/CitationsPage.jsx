import React, { useEffect, useState } from 'react';
import { Check, Copy, Download, Loader2, Quote } from 'lucide-react';
import api, { extractErrorMessage } from '../api/client';
import { useProjects } from '../context/ProjectContext';
import { ActiveProjectGuard, AlertBanner, Card, EmptyState, LoadingState, PageHeader } from '../components/UI';

export default function CitationsPage() {
  return (
    <div>
      <PageHeader
        title="Citation Generator"
        subtitle="Format IEEE, APA 7th Edition, and MLA 9th Edition in-text citations and full references strictly from verified paper metadata."
      />
      <ActiveProjectGuard>
        <CitationsContent />
      </ActiveProjectGuard>
    </div>
  );
}

function CitationsContent() {
  const { activeProjectId } = useProjects();
  const [papers, setPapers] = useState([]);
  const [selectedIds, setSelectedIds] = useState([]);
  const [style, setStyle] = useState('IEEE');
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [copiedId, setCopiedId] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    async function load() {
      if (!activeProjectId) return;
      setLoading(true);
      setError('');
      try {
        const { data } = await api.get(`/api/papers/project/${activeProjectId}`);
        if (!active) return;
        setPapers(data);
        setSelectedIds(data.map((p) => p.id));
        setResult(null);
      } catch (err) {
        if (active) setError(extractErrorMessage(err, 'Failed to load papers.'));
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [activeProjectId]);

  const handleGenerate = async (targetStyle = style) => {
    if (selectedIds.length === 0) {
      setError('Select at least one paper.');
      return;
    }
    setError('');
    setGenerating(true);
    try {
      const { data } = await api.post('/api/citations/generate', {
        project_id: activeProjectId,
        paper_ids: selectedIds,
        style: targetStyle,
      });
      setResult(data);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to generate citations.'));
    } finally {
      setGenerating(false);
    }
  };

  const handleCopy = async (text, key) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(key);
      setTimeout(() => setCopiedId(''), 1800);
    } catch {
      // clipboard fallback
    }
  };

  const handleExportList = () => {
    if (!result?.bibliography_text) return;
    const blob = new Blob([result.bibliography_text], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `references_${result.style.toLowerCase()}.txt`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (loading) return <LoadingState label="Loading project papers..." />;

  if (papers.length === 0) {
    return (
      <EmptyState
        icon={Quote}
        title="No papers to cite"
        description="Add papers from Academic Search or upload PDFs first to generate IEEE, APA, or MLA citations."
      />
    );
  }

  return (
    <div className="space-y-6">
      <AlertBanner type="error" message={error} onClose={() => setError('')} />

      <Card>
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-4">
          <div className="flex items-center gap-2">
            {['IEEE', 'APA', 'MLA'].map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => {
                  setStyle(st);
                  if (selectedIds.length > 0) handleGenerate(st);
                }}
                className={`px-4 py-2 text-xs font-semibold rounded-lg border transition-colors ${
                  style === st
                    ? 'bg-[#2563EB] border-[#2563EB] text-white'
                    : 'bg-white border-slate-300 text-slate-700 hover:bg-slate-50'
                }`}
              >
                {st === 'APA' ? 'APA 7th' : st === 'MLA' ? 'MLA 9th' : 'IEEE'}
              </button>
            ))}
          </div>

          <button
            type="button"
            disabled={generating || selectedIds.length === 0}
            onClick={() => handleGenerate(style)}
            className="inline-flex items-center gap-2 px-4 py-2 bg-[#0F172A] hover:bg-slate-800 disabled:opacity-50 text-white text-sm font-semibold rounded-lg"
          >
            {generating ? <Loader2 className="w-4 h-4 animate-spin" /> : <Quote className="w-4 h-4" />}
            Generate Citations ({selectedIds.length})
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

      {result && (
        <Card>
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 mb-4 border-b border-slate-200">
            <div>
              <h3 className="text-base font-bold text-[#0F172A]">
                Formatted Citations ({result.style})
              </h3>
              <p className="text-xs text-slate-500">Missing bibliographic fields are explicitly flagged rather than fabricated.</p>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => handleCopy(result.bibliography_text, 'all')}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold border border-slate-300 hover:bg-slate-50 rounded-lg"
              >
                {copiedId === 'all' ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
                {copiedId === 'all' ? 'Copied All' : 'Copy Reference List'}
              </button>
              <button
                type="button"
                onClick={handleExportList}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-[#2563EB] text-white rounded-lg"
              >
                <Download className="w-3.5 h-3.5" /> Export TXT
              </button>
            </div>
          </div>

          <div className="space-y-3">
            {result.citations.map((cit, idx) => (
              <div key={cit.paper_id || idx} className="p-4 rounded-xl bg-[#F8FAFC] border border-slate-200">
                <div className="flex items-center justify-between gap-2 mb-1.5">
                  <span className="text-xs font-semibold text-[#2563EB]">
                    In-text: <code className="bg-blue-50 px-1.5 py-0.5 rounded">{cit.in_text}</code>
                  </span>
                  <button
                    type="button"
                    onClick={() => handleCopy(cit.full_reference, cit.paper_id || String(idx))}
                    className="inline-flex items-center gap-1 text-xs font-medium text-slate-600 hover:text-[#2563EB]"
                  >
                    {copiedId === (cit.paper_id || String(idx)) ? (
                      <Check className="w-3.5 h-3.5 text-emerald-600" />
                    ) : (
                      <Copy className="w-3.5 h-3.5" />
                    )}
                    Copy
                  </button>
                </div>
                <p className="text-sm text-[#0F172A] leading-relaxed">{cit.full_reference}</p>
                {cit.missing_fields?.length > 0 && (
                  <p className="mt-1.5 text-[11px] text-amber-700">
                    Unavailable metadata fields: {cit.missing_fields.join(', ')}
                  </p>
                )}
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
