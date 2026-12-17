import React, { useEffect, useState, useCallback } from 'react';
import { Download, Eye, FileSpreadsheet, Loader2, Trash2 } from 'lucide-react';
import api, { extractErrorMessage } from '../api/client';
import { useProjects } from '../context/ProjectContext';
import { ActiveProjectGuard, AlertBanner, Card, EmptyState, LoadingState, PageHeader } from '../components/UI';

const REPORT_TYPES = [
  { id: 'individual_summary', label: 'Individual Paper Summary' },
  { id: 'multi_paper_comparison', label: 'Multi-Paper Comparison' },
  { id: 'research_gap_analysis', label: 'Research Gap Analysis' },
  { id: 'literature_survey', label: 'Literature Survey' },
  { id: 'complete_report', label: 'Complete Research Analysis Report' },
];

export default function ReportsPage() {
  return (
    <div>
      <PageHeader
        title="Research Reports (PDF & DOCX)"
        subtitle="Preview structured research deliverables and export formatted PDF (ReportLab) or Word DOCX (python-docx) reports."
      />
      <ActiveProjectGuard>
        <ReportsContent />
      </ActiveProjectGuard>
    </div>
  );
}

function ReportsContent() {
  const { activeProjectId } = useProjects();
  const [papers, setPapers] = useState([]);
  const [reports, setReports] = useState([]);
  const [reportType, setReportType] = useState('complete_report');
  const [format, setFormat] = useState('pdf');
  const [paperId, setPaperId] = useState('');
  const [customTitle, setCustomTitle] = useState('');
  const [previewPayload, setPreviewPayload] = useState(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const loadData = useCallback(async () => {
    if (!activeProjectId) return;
    setLoading(true);
    setError('');
    try {
      const [pRes, rRes] = await Promise.all([
        api.get(`/api/papers/project/${activeProjectId}`),
        api.get(`/api/reports/project/${activeProjectId}`),
      ]);
      setPapers(pRes.data);
      setReports(rRes.data);
      if (pRes.data.length > 0) setPaperId(pRes.data[0].id);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to load reports.'));
    } finally {
      setLoading(false);
    }
  }, [activeProjectId]);

  useEffect(() => {
    setPreviewPayload(null);
    loadData();
  }, [loadData]);

  const buildReqBody = () => ({
    project_id: activeProjectId,
    report_type: reportType,
    format,
    paper_id: reportType === 'individual_summary' ? paperId || undefined : undefined,
    title: customTitle.trim() || undefined,
  });

  const handlePreview = async () => {
    setError('');
    setPreviewing(true);
    try {
      const { data } = await api.post('/api/reports/preview', buildReqBody());
      setPreviewPayload(data);
    } catch (err) {
      setError(extractErrorMessage(err, 'Unable to preview report. Ensure prerequisite analyses exist.'));
    } finally {
      setPreviewing(false);
    }
  };

  const handleGenerate = async () => {
    setError('');
    setSuccess('');
    setGenerating(true);
    try {
      const { data } = await api.post('/api/reports/generate', buildReqBody());
      setSuccess(`Generated ${data.format.toUpperCase()} report "${data.title}".`);
      await loadData();
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to generate report.'));
    } finally {
      setGenerating(false);
    }
  };

  const handleDownload = async (rep) => {
    try {
      const res = await api.get(`/api/reports/${rep.id}/download`, { responseType: 'blob' });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = rep.filename || `report.${rep.format}`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to download report.'));
    }
  };

  const handleDelete = async (repId) => {
    try {
      await api.delete(`/api/reports/${repId}`);
      setReports((prev) => prev.filter((r) => r.id !== repId));
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to delete report.'));
    }
  };

  if (loading) return <LoadingState label="Loading project reports..." />;

  return (
    <div className="space-y-6">
      <AlertBanner type="error" message={error} onClose={() => setError('')} />
      <AlertBanner type="success" message={success} onClose={() => setSuccess('')} />

      <Card>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <div>
            <label htmlFor="rep-type" className="block text-xs font-semibold text-slate-600 mb-1">
              Report Type
            </label>
            <select
              id="rep-type"
              value={reportType}
              onChange={(e) => setReportType(e.target.value)}
              className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white"
            >
              {REPORT_TYPES.map((rt) => (
                <option key={rt.id} value={rt.id}>
                  {rt.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="rep-format" className="block text-xs font-semibold text-slate-600 mb-1">
              Format
            </label>
            <select
              id="rep-format"
              value={format}
              onChange={(e) => setFormat(e.target.value)}
              className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white"
            >
              <option value="pdf">PDF (ReportLab)</option>
              <option value="docx">Word DOCX (python-docx)</option>
            </select>
          </div>

          {reportType === 'individual_summary' ? (
            <div>
              <label htmlFor="rep-paper" className="block text-xs font-semibold text-slate-600 mb-1">
                Paper
              </label>
              <select
                id="rep-paper"
                value={paperId}
                onChange={(e) => setPaperId(e.target.value)}
                className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white"
              >
                {papers.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title}
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <div>
              <label htmlFor="rep-title" className="block text-xs font-semibold text-slate-600 mb-1">
                Custom Title (Optional)
              </label>
              <input
                id="rep-title"
                type="text"
                value={customTitle}
                onChange={(e) => setCustomTitle(e.target.value)}
                placeholder="Auto-generated if blank"
                className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg"
              />
            </div>
          )}

          <div className="flex items-end gap-2">
            <button
              type="button"
              disabled={previewing}
              onClick={handlePreview}
              className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-semibold border border-slate-300 hover:bg-slate-50 rounded-lg"
            >
              {previewing ? <Loader2 className="w-4 h-4 animate-spin" /> : <Eye className="w-4 h-4" />}
              Preview
            </button>
            <button
              type="button"
              disabled={generating}
              onClick={handleGenerate}
              className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-semibold bg-[#2563EB] hover:bg-blue-700 disabled:opacity-60 text-white rounded-lg"
            >
              {generating ? <Loader2 className="w-4 h-4 animate-spin" /> : <FileSpreadsheet className="w-4 h-4" />}
              Generate
            </button>
          </div>
        </div>
      </Card>

      {previewPayload && (
        <Card>
          <div className="pb-3 mb-4 border-b border-slate-200 flex items-center justify-between">
            <div>
              <div className="text-xs font-semibold text-[#2563EB]">{previewPayload.app_title}</div>
              <h3 className="text-lg font-bold text-[#0F172A]">{previewPayload.report_title}</h3>
              <p className="text-xs text-slate-500">
                Project: {previewPayload.project_title} · Topic: {previewPayload.research_topic} · {previewPayload.generated_at}
              </p>
            </div>
          </div>

          <div className="space-y-4 max-h-96 overflow-y-auto pr-2">
            {(previewPayload.sections || []).map((sec, idx) => (
              <div key={idx} className="p-3 rounded-lg bg-[#F8FAFC] border border-slate-200">
                <h4 className="text-sm font-bold text-[#0F172A] mb-2">{sec.heading}</h4>
                {sec.type === 'paragraph' && (
                  <p className="text-xs text-slate-700 whitespace-pre-line">{sec.text}</p>
                )}
                {sec.type === 'kv' && (
                  <div className="space-y-1 text-xs">
                    {(sec.items || []).map(([k, v], i) =>
                      v ? (
                        <div key={i}>
                          <span className="font-semibold text-[#0F172A]">{k}:</span>{' '}
                          <span className="text-slate-700">{v}</span>
                        </div>
                      ) : null
                    )}
                  </div>
                )}
                {sec.type === 'list' && (
                  <ol className="list-decimal pl-5 space-y-1 text-xs text-slate-700">
                    {(sec.items || []).map((it, i) => (
                      <li key={i}>{it}</li>
                    ))}
                  </ol>
                )}
                {sec.type === 'table' && (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs border-collapse">
                      <thead>
                        <tr className="bg-blue-50">
                          {(sec.headers || []).map((h, i) => (
                            <th key={i} className="p-2 text-left border border-slate-200 font-semibold">
                              {h}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {(sec.rows || []).map((r, ri) => (
                          <tr key={ri}>
                            {r.map((c, ci) => (
                              <td key={ci} className="p-2 border border-slate-200 align-top">
                                {c}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            ))}
          </div>
        </Card>
      )}

      <Card>
        <h3 className="text-base font-bold text-[#0F172A] mb-4">Generated Reports History</h3>
        {reports.length === 0 ? (
          <EmptyState
            icon={FileSpreadsheet}
            title="No reports generated yet"
            description="Select a report type and format above, preview the content, and generate your PDF or DOCX deliverable."
          />
        ) : (
          <div className="divide-y divide-slate-100">
            {reports.map((rep) => (
              <div key={rep.id} className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div>
                  <div className="text-sm font-semibold text-[#0F172A]">{rep.title}</div>
                  <div className="text-xs text-slate-500 tabular-nums">
                    Format: {rep.format.toUpperCase()} · {Math.round((rep.size_bytes || 0) / 1024)} KB ·{' '}
                    {new Date(rep.created_at).toLocaleString()}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => handleDownload(rep)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-[#2563EB] hover:bg-blue-700 text-white rounded-lg"
                  >
                    <Download className="w-3.5 h-3.5" />
                    Download {rep.format.toUpperCase()}
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDelete(rep.id)}
                    className="p-1.5 text-slate-400 hover:text-red-600 rounded-lg"
                    aria-label="Delete report"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
