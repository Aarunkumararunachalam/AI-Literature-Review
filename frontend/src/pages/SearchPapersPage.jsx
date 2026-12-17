import React, { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  ExternalLink,
  FileCheck2,
  FileX2,
  Loader2,
  Plus,
  Search,
} from 'lucide-react';
import api, { extractErrorMessage } from '../api/client';
import { useProjects } from '../context/ProjectContext';
import { AlertBanner, Card, EmptyState, LoadingState, PageHeader } from '../components/UI';

export default function SearchPapersPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { projects, activeProjectId, selectProject, fetchProjects } = useProjects();

  const [query, setQuery] = useState(() => searchParams.get('q') || '');
  const [limit, setLimit] = useState(10);
  const [selectedSources, setSelectedSources] = useState(['semantic_scholar', 'arxiv', 'crossref']);
  const [results, setResults] = useState([]);
  const [sourcesStatus, setSourcesStatus] = useState(null);
  const [searching, setSearching] = useState(false);
  const [addingKey, setAddingKey] = useState('');
  const [addedKeys, setAddedKeys] = useState({});
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const runSearch = async (topicQuery) => {
    const q = (topicQuery ?? query).trim();
    if (!q) return;
    setError('');
    setSuccess('');
    setSearching(true);
    try {
      const params = {
        q,
        limit,
        sources: selectedSources.join(','),
      };
      const { data } = await api.get('/api/search/papers', { params });
      setResults(data.results || []);
      setSourcesStatus(data.sources_status || null);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to query academic research APIs.'));
    } finally {
      setSearching(false);
    }
  };

  useEffect(() => {
    setAddedKeys({});
  }, [activeProjectId]);

  useEffect(() => {
    const initialQ = searchParams.get('q');
    if (initialQ) {
      setQuery(initialQ);
      runSearch(initialQ);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const toggleSource = (src) => {
    setSelectedSources((prev) =>
      prev.includes(src) ? (prev.length > 1 ? prev.filter((s) => s !== src) : prev) : [...prev, src]
    );
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!query.trim()) return;
    setSearchParams({ q: query.trim() });
    runSearch(query.trim());
  };

  const handleAddPaper = async (paper, idx) => {
    if (!activeProjectId) {
      setError('Please create or select a research project first.');
      return;
    }
    const key = paper.external_id || paper.doi || `${idx}_${paper.title}`;
    setAddingKey(key);
    setError('');
    setSuccess('');
    try {
      const { data } = await api.post('/api/search/add-paper', {
        project_id: activeProjectId,
        title: paper.title,
        authors: paper.authors || [],
        abstract: paper.abstract || '',
        publication_year: paper.publication_year,
        venue: paper.venue || '',
        doi: paper.doi,
        external_id: paper.external_id,
        source: paper.source,
        url: paper.url,
        pdf_url: paper.pdf_url,
        volume: paper.volume,
        issue: paper.issue,
        pages: paper.pages,
        fetch_pdf: Boolean(paper.pdf_url),
      });
      setAddedKeys((prev) => ({ ...prev, [key]: true }));
      setSuccess(`Added "${data.title}" to your project (${data.status_message}).`);
      await fetchProjects();
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not add paper to project.'));
    } finally {
      setAddingKey('');
    }
  };

  return (
    <div>
      <PageHeader
        title="Search Academic Research Papers"
        subtitle="Workflow A: Discover real scholarly papers across Semantic Scholar, arXiv, and Crossref, inspect open-access PDF availability, and import directly into your project."
      />

      <AlertBanner type="error" message={error} onClose={() => setError('')} />
      <AlertBanner type="success" message={success} onClose={() => setSuccess('')} />

      <Card className="mb-6">
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="flex flex-col md:flex-row gap-3">
            <div className="relative flex-1">
              <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                required
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Enter research topic, keywords, or methodology (e.g., retrieval augmented generation healthcare)..."
                className="w-full pl-10 pr-4 py-2.5 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
              />
            </div>

            <div className="flex items-center gap-2">
              <label htmlFor="result-limit" className="text-xs font-medium text-slate-600 whitespace-nowrap">
                Results:
              </label>
              <select
                id="result-limit"
                value={limit}
                onChange={(e) => setLimit(Number(e.target.value))}
                className="text-sm border border-slate-300 rounded-lg px-2.5 py-2.5 bg-white"
              >
                <option value={5}>5</option>
                <option value={10}>10</option>
                <option value={15}>15</option>
                <option value={20}>20</option>
              </select>

              <button
                type="submit"
                disabled={searching}
                className="inline-flex items-center gap-2 px-5 py-2.5 bg-[#2563EB] hover:bg-blue-700 disabled:opacity-60 text-white text-sm font-semibold rounded-lg transition-colors"
              >
                {searching ? <Loader2 className="w-4 h-4 animate-spin" /> : <Search className="w-4 h-4" />}
                Search
              </button>
            </div>
          </div>

          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 border-t border-slate-100">
            <div className="flex flex-wrap items-center gap-3">
              <span className="text-xs font-semibold text-slate-600">Sources:</span>
              {[
                { id: 'semantic_scholar', label: 'Semantic Scholar' },
                { id: 'arxiv', label: 'arXiv' },
                { id: 'crossref', label: 'Crossref' },
              ].map((src) => (
                <label key={src.id} className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={selectedSources.includes(src.id)}
                    onChange={() => toggleSource(src.id)}
                    className="rounded text-[#2563EB]"
                  />
                  {src.label}
                </label>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <span className="text-xs font-medium text-slate-500">Target Project:</span>
              <select
                value={activeProjectId}
                onChange={(e) => selectProject(e.target.value)}
                className="text-xs border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white max-w-[220px]"
              >
                {projects.length === 0 && <option value="">No project created</option>}
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title} ({p.paper_count}/10)
                  </option>
                ))}
              </select>
            </div>
          </div>
        </form>

        {sourcesStatus && (
          <div className="mt-4 pt-3 border-t border-slate-100 flex flex-wrap gap-2 text-xs">
            {Object.entries(sourcesStatus).map(([src, st]) => (
              <span
                key={src}
                className={`px-2.5 py-1 rounded-full border ${
                  st.ok
                    ? 'bg-emerald-50 border-emerald-200 text-emerald-700'
                    : 'bg-amber-50 border-amber-200 text-amber-700'
                }`}
              >
                {src}: {st.ok ? `${st.count} fetched` : `Unavailable (${st.error?.slice(0, 45)})`}
              </span>
            ))}
          </div>
        )}
      </Card>

      {searching ? (
        <LoadingState label="Querying Semantic Scholar, arXiv, and Crossref..." />
      ) : results.length === 0 ? (
        <EmptyState
          icon={Search}
          title="Search academic databases"
          description="Enter a research topic above to discover peer-reviewed papers and preprints with abstracts, DOIs, and open-access PDF links."
        />
      ) : (
        <div className="space-y-4">
          {results.map((paper, idx) => {
            const key = paper.external_id || paper.doi || `${idx}_${paper.title}`;
            const isAdding = addingKey === key;
            const isAdded = addedKeys[key];
            return (
              <Card key={key}>
                <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4">
                  <div className="flex-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2 mb-1.5">
                      <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-700">
                        {paper.source}
                      </span>
                      {paper.publication_year && (
                        <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-blue-50 text-[#2563EB] tabular-nums">
                          {paper.publication_year}
                        </span>
                      )}
                      {paper.pdf_available ? (
                        <span className="inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700">
                          <FileCheck2 className="w-3 h-3" /> Open-Access PDF Available
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-full bg-slate-100 text-slate-600">
                          <FileX2 className="w-3 h-3" /> Metadata & Abstract Only
                        </span>
                      )}
                    </div>

                    <h3 className="text-base font-bold text-[#0F172A] leading-snug">{paper.title}</h3>
                    <p className="text-xs text-slate-600 mt-1">
                      {paper.authors?.length > 0 ? paper.authors.slice(0, 6).join(', ') : 'Authors not reported'}
                      {paper.authors?.length > 6 ? ' et al.' : ''}
                      {paper.venue ? ` · ${paper.venue}` : ''}
                    </p>
                    {paper.doi && (
                      <p className="text-xs font-mono text-slate-500 mt-1">DOI: {paper.doi}</p>
                    )}
                    <p className="text-sm text-slate-700 mt-2.5 leading-relaxed">
                      {paper.abstract || 'No abstract provided by the indexing API.'}
                    </p>
                  </div>

                  <div className="flex flex-row lg:flex-col items-center lg:items-end gap-2 shrink-0">
                    <button
                      type="button"
                      disabled={isAdding || isAdded || !activeProjectId}
                      onClick={() => handleAddPaper(paper, idx)}
                      className={`inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold rounded-lg transition-colors ${
                        isAdded
                          ? 'bg-emerald-600 text-white'
                          : 'bg-[#2563EB] hover:bg-blue-700 disabled:opacity-50 text-white'
                      }`}
                    >
                      {isAdding ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
                      {isAdded ? 'Added to Project' : isAdding ? 'Importing...' : 'Add to Project'}
                    </button>

                    {paper.url && (
                      <a
                        href={paper.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-medium text-slate-700 border border-slate-200 hover:bg-slate-50 rounded-lg"
                      >
                        Paper Link <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                    {paper.pdf_url && (
                      <a
                        href={paper.pdf_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-medium text-[#2563EB] border border-blue-200 hover:bg-blue-50 rounded-lg"
                      >
                        Open PDF <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
