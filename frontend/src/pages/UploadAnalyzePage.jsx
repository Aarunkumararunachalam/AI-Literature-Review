import React, { useEffect, useState, useCallback, useRef } from 'react';
import {
  CheckCircle2,
  Download,
  Edit3,
  FileText,
  FileUp,
  Loader2,
  RefreshCw,
  Save,
  Sparkles,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import api, { extractErrorMessage } from '../api/client';
import { useProjects } from '../context/ProjectContext';
import {
  ActiveProjectGuard,
  AlertBanner,
  Card,
  ConfirmDialog,
  EmptyState,
  LoadingState,
  PageHeader,
} from '../components/UI';

const SUMMARY_FIELDS = [
  { key: 'research_title', label: '1. Research Title' },
  { key: 'research_objective', label: '2. Research Objective' },
  { key: 'problem_statement', label: '3. Problem Statement' },
  { key: 'research_methodology', label: '4. Research Methodology' },
  { key: 'dataset_used', label: '5. Dataset Used' },
  { key: 'algorithms_or_techniques', label: '6. Algorithms / Techniques' },
  { key: 'important_results', label: '7. Important Results' },
  { key: 'performance_metrics', label: '8. Performance Metrics' },
  { key: 'advantages', label: '9. Advantages' },
  { key: 'limitations', label: '10. Limitations' },
  { key: 'future_research_directions', label: '11. Future Research Directions' },
  { key: 'conclusion', label: '12. Conclusion' },
];

export default function UploadAnalyzePage() {
  return (
    <div>
      <PageHeader
        title="Upload & Analyze Research Papers"
        subtitle="Workflow B: Drag-and-drop up to 10 PDFs per project, extract page-level text via PyMuPDF, and generate or edit structured 12-point paper summaries."
      />
      <ActiveProjectGuard>
        <UploadAnalyzeContent />
      </ActiveProjectGuard>
    </div>
  );
}

function UploadAnalyzeContent() {
  const { activeProjectId, fetchProjects } = useProjects();
  const fileInputRef = useRef(null);

  const [papers, setPapers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [summarizingId, setSummarizingId] = useState('');
  const [batchTask, setBatchTask] = useState(null);
  const [selectedPaper, setSelectedPaper] = useState(null);
  const [summaryData, setSummaryData] = useState(null);
  const [editingSummary, setEditingSummary] = useState(false);
  const [draftSummary, setDraftSummary] = useState(null);
  const [savingSummary, setSavingSummary] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const loadPapers = useCallback(async () => {
    if (!activeProjectId) return;
    setLoading(true);
    try {
      const { data } = await api.get(`/api/papers/project/${activeProjectId}`);
      setPapers(data);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to load papers.'));
    } finally {
      setLoading(false);
    }
  }, [activeProjectId]);

  useEffect(() => {
    setSelectedPaper(null);
    setSummaryData(null);
    setBatchTask(null);
    setError('');
    setSuccess('');
    loadPapers();
  }, [loadPapers]);

  // Poll batch summarization task
  useEffect(() => {
    if (!batchTask || batchTask.status === 'completed' || batchTask.status === 'failed') return;
    const timer = setInterval(async () => {
      try {
        const { data } = await api.get(`/api/tasks/${batchTask.task_id}`);
        setBatchTask(data);
        if (data.status === 'completed') {
          setSuccess(`Batch summarization finished (${data.result?.summarized_count || 0} papers summarized).`);
          loadPapers();
          fetchProjects();
        } else if (data.status === 'failed') {
          setError(data.error || 'Batch summarization failed.');
        }
      } catch {
        clearInterval(timer);
      }
    }, 1500);
    return () => clearInterval(timer);
  }, [batchTask, loadPapers, fetchProjects]);

  const handleFilesUpload = async (fileList) => {
    const files = Array.from(fileList || []);
    if (files.length === 0) return;

    setError('');
    setSuccess('');
    setUploading(true);
    setUploadProgress(0);

    const formData = new FormData();
    formData.append('project_id', activeProjectId);
    files.forEach((f) => formData.append('files', f));

    try {
      const { data } = await api.post('/api/papers/upload', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
        onUploadProgress: (evt) => {
          if (evt.total) {
            setUploadProgress(Math.round((evt.loaded * 100) / evt.total));
          }
        },
      });
      const count = data.uploaded?.length || 0;
      const errCount = data.errors?.length || 0;
      if (count > 0) {
        setSuccess(
          `Uploaded and extracted ${count} paper(s).${errCount ? ` ${errCount} file(s) skipped.` : ''}`
        );
      }
      if (errCount > 0) {
        setError(data.errors.map((e) => `${e.filename}: ${e.error}`).join(' | '));
      }
      await loadPapers();
      await fetchProjects();
    } catch (err) {
      setError(extractErrorMessage(err, 'PDF upload failed.'));
    } finally {
      setUploading(false);
      setUploadProgress(0);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleAttachPdf = async (paperId, file) => {
    if (!file) return;
    setError('');
    setSuccess('');
    const formData = new FormData();
    formData.append('file', file);
    try {
      const { data } = await api.post(`/api/papers/${paperId}/attach-pdf`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      setSuccess(`Attached PDF to "${data.title}" (${data.page_count} pages extracted).`);
      loadPapers();
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to attach PDF.'));
    }
  };

  const handleSummarize = async (paper) => {
    setError('');
    setSuccess('');
    setSummarizingId(paper.id);
    try {
      const { data } = await api.post(`/api/analysis/summarize/${paper.id}`);
      setSelectedPaper(paper);
      setSummaryData(data.summary_content);
      setDraftSummary(data.summary_content);
      setEditingSummary(false);
      setSuccess(
        data.ai_meta?.notice
          ? `Generated summary for "${paper.title}". ${data.ai_meta.notice}`
          : `Generated structured summary for "${paper.title}".`
      );
      loadPapers();
      fetchProjects();
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to summarize paper.'));
    } finally {
      setSummarizingId('');
    }
  };

  const handleViewSummary = async (paper) => {
    setError('');
    setSelectedPaper(paper);
    setEditingSummary(false);
    try {
      const { data } = await api.get(`/api/analysis/summary/${paper.id}`);
      setSummaryData(data.summary_content);
      setDraftSummary(data.summary_content);
    } catch (err) {
      setSummaryData(null);
      setError(extractErrorMessage(err, 'No summary generated yet for this paper. Click Summarize first.'));
    }
  };

  const handleSaveEditedSummary = async () => {
    if (!selectedPaper || !draftSummary) return;
    setSavingSummary(true);
    setError('');
    try {
      const { data } = await api.put(`/api/analysis/summary/${selectedPaper.id}`, {
        summary_content: draftSummary,
      });
      setSummaryData(data.summary_content);
      setEditingSummary(false);
      setSuccess('Summary edits saved.');
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to save summary edits.'));
    } finally {
      setSavingSummary(false);
    }
  };

  const handleDownloadSummaryTxt = () => {
    if (!summaryData || !selectedPaper) return;
    const text = SUMMARY_FIELDS.map((f) => `${f.label}\n${summaryData[f.key] || 'Not reported'}\n`).join('\n');
    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${selectedPaper.title.slice(0, 40).replace(/[^a-z0-9]/gi, '_')}_summary.txt`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleBatchSummarize = async () => {
    setError('');
    setSuccess('');
    try {
      const { data } = await api.post(`/api/analysis/summarize-project/${activeProjectId}`);
      setBatchTask({ task_id: data.task_id, status: 'running', progress: 5 });
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not start batch summarization.'));
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    try {
      await api.delete(`/api/papers/${deleteTarget.id}`);
      setSuccess(`Removed "${deleteTarget.title}".`);
      if (selectedPaper?.id === deleteTarget.id) {
        setSelectedPaper(null);
        setSummaryData(null);
      }
      setDeleteTarget(null);
      loadPapers();
      fetchProjects();
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to delete paper.'));
      setDeleteTarget(null);
    }
  };

  return (
    <div className="space-y-6">
      <AlertBanner type="error" message={error} onClose={() => setError('')} />
      <AlertBanner type="success" message={success} onClose={() => setSuccess('')} />

      {/* Drag & Drop Upload Box */}
      <Card>
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            handleFilesUpload(e.dataTransfer.files);
          }}
          className={`border-2 border-dashed rounded-xl p-8 text-center transition-colors ${
            dragging ? 'border-[#2563EB] bg-blue-50/50' : 'border-slate-300 bg-[#F8FAFC]'
          }`}
        >
          <UploadCloud className="w-10 h-10 text-[#2563EB] mx-auto mb-3" />
          <h3 className="text-base font-semibold text-[#0F172A]">
            Drag & drop PDF research papers here
          </h3>
          <p className="text-xs text-slate-500 mt-1">
            Up to 10 PDFs per project ({papers.length}/10 used). Selectable text and page numbers are extracted via PyMuPDF.
          </p>

          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,application/pdf"
            multiple
            className="hidden"
            onChange={(e) => handleFilesUpload(e.target.files)}
          />

          <div className="mt-4 flex flex-wrap items-center justify-center gap-3">
            <button
              type="button"
              disabled={uploading || papers.length >= 10}
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-2 px-4 py-2 bg-[#2563EB] hover:bg-blue-700 disabled:opacity-50 text-white text-sm font-semibold rounded-lg"
            >
              {uploading ? <Loader2 className="w-4 h-4 animate-spin" /> : <FileUp className="w-4 h-4" />}
              {uploading ? `Uploading (${uploadProgress}%)...` : 'Select PDF Files'}
            </button>

            {papers.length > 0 && (
              <button
                type="button"
                onClick={handleBatchSummarize}
                disabled={batchTask?.status === 'running'}
                className="inline-flex items-center gap-2 px-4 py-2 border border-slate-300 bg-white hover:bg-slate-50 text-sm font-semibold text-[#0F172A] rounded-lg"
              >
                <Sparkles className="w-4 h-4 text-[#2563EB]" />
                Summarize All Papers
              </button>
            )}
          </div>

          {uploading && (
            <div className="mt-4 max-w-md mx-auto w-full bg-slate-200 rounded-full h-2 overflow-hidden">
              <div className="bg-[#2563EB] h-2 transition-all" style={{ width: `${uploadProgress}%` }} />
            </div>
          )}

          {batchTask && batchTask.status === 'running' && (
            <div className="mt-4 max-w-md mx-auto">
              <div className="text-xs font-medium text-[#2563EB] mb-1">
                Summarizing project papers in background... {batchTask.progress}%
              </div>
              <div className="w-full bg-slate-200 rounded-full h-2 overflow-hidden">
                <div className="bg-[#2563EB] h-2 transition-all" style={{ width: `${batchTask.progress}%` }} />
              </div>
            </div>
          )}
        </div>
      </Card>

      {/* Papers List & Summary Viewer */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-5 space-y-3">
          <h2 className="text-base font-semibold text-[#0F172A]">
            Project Papers ({papers.length}/10)
          </h2>

          {loading ? (
            <LoadingState label="Loading project papers..." />
          ) : papers.length === 0 ? (
            <EmptyState
              icon={FileText}
              title="No papers in this project"
              description="Upload PDFs above or import papers from Search Research Papers."
            />
          ) : (
            papers.map((paper) => {
              const isSelected = selectedPaper?.id === paper.id;
              return (
                <Card
                  key={paper.id}
                  className={`p-4 ${isSelected ? 'border-[#2563EB] ring-1 ring-[#2563EB]/20' : ''}`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <h3 className="text-sm font-bold text-[#0F172A] leading-snug">{paper.title}</h3>
                      <p className="text-xs text-slate-500 mt-0.5 truncate">
                        {paper.authors?.length > 0 ? paper.authors.join(', ') : 'Authors not extracted'}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setDeleteTarget(paper)}
                      className="p-1 text-slate-400 hover:text-red-600 rounded"
                      aria-label={`Remove ${paper.title}`}
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>

                  <div className="mt-2.5 flex flex-wrap items-center gap-1.5 text-[11px]">
                    <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700">
                      {paper.source}
                    </span>
                    {paper.page_count > 0 && (
                      <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 tabular-nums">
                        {paper.page_count} pages
                      </span>
                    )}
                    <span
                      className={`px-2 py-0.5 rounded-full font-medium ${
                        paper.extracted_text_status === 'extracted'
                          ? 'bg-emerald-50 text-emerald-700'
                          : paper.extracted_text_status === 'ocr_required'
                          ? 'bg-amber-50 text-amber-700'
                          : 'bg-slate-100 text-slate-600'
                      }`}
                    >
                      {paper.extracted_text_status === 'extracted'
                        ? 'Text Extracted'
                        : paper.extracted_text_status === 'ocr_required'
                        ? 'OCR Required'
                        : 'Metadata Only'}
                    </span>
                    {paper.has_summary && (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-blue-50 text-[#2563EB] font-medium">
                        <CheckCircle2 className="w-3 h-3" /> Summarized
                      </span>
                    )}
                  </div>

                  {paper.status_message && paper.extracted_text_status !== 'extracted' && (
                    <p className="mt-2 text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg p-2">
                      {paper.status_message}
                    </p>
                  )}

                  <div className="mt-3 flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={summarizingId === paper.id}
                      onClick={() => handleSummarize(paper)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-[#2563EB] hover:bg-blue-700 disabled:opacity-60 text-white rounded-lg"
                    >
                      {summarizingId === paper.id ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : paper.has_summary ? (
                        <RefreshCw className="w-3.5 h-3.5" />
                      ) : (
                        <Sparkles className="w-3.5 h-3.5" />
                      )}
                      {paper.has_summary ? 'Regenerate Summary' : 'Summarize'}
                    </button>

                    {paper.has_summary && (
                      <button
                        type="button"
                        onClick={() => handleViewSummary(paper)}
                        className="px-3 py-1.5 text-xs font-semibold border border-slate-300 hover:bg-slate-50 rounded-lg"
                      >
                        View Summary
                      </button>
                    )}

                    {paper.extracted_text_status !== 'extracted' && (
                      <label className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-medium border border-slate-300 hover:bg-slate-50 rounded-lg cursor-pointer">
                        Attach PDF
                        <input
                          type="file"
                          accept=".pdf,application/pdf"
                          className="hidden"
                          onChange={(e) => handleAttachPdf(paper.id, e.target.files?.[0])}
                        />
                      </label>
                    )}
                  </div>
                </Card>
              );
            })
          )}
        </div>

        {/* Summary Inspector / Editor */}
        <div className="lg:col-span-7">
          <Card className="sticky top-20">
            {!selectedPaper || !summaryData ? (
              <div className="py-16 text-center text-sm text-slate-500">
                Select a paper and click <strong>Summarize</strong> or <strong>View Summary</strong> to inspect, edit, and export its 12-point structured research summary.
              </div>
            ) : (
              <div>
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-4 mb-4 border-b border-slate-200">
                  <div>
                    <h3 className="text-base font-bold text-[#0F172A]">{selectedPaper.title}</h3>
                    <p className="text-xs text-slate-500">Structured 12-Point Paper Analysis</p>
                  </div>
                  <div className="flex items-center gap-2">
                    {!editingSummary ? (
                      <button
                        type="button"
                        onClick={() => {
                          setDraftSummary({ ...summaryData });
                          setEditingSummary(true);
                        }}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold border border-slate-300 hover:bg-slate-50 rounded-lg"
                      >
                        <Edit3 className="w-3.5 h-3.5" /> Edit
                      </button>
                    ) : (
                      <button
                        type="button"
                        disabled={savingSummary}
                        onClick={handleSaveEditedSummary}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-[#2563EB] text-white rounded-lg"
                      >
                        {savingSummary ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
                        Save
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={handleDownloadSummaryTxt}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold border border-slate-300 hover:bg-slate-50 rounded-lg"
                    >
                      <Download className="w-3.5 h-3.5" /> Export TXT
                    </button>
                  </div>
                </div>

                <div className="space-y-3 max-h-[65vh] overflow-y-auto pr-1">
                  {SUMMARY_FIELDS.map((field) => (
                    <div key={field.key} className="p-3 rounded-lg bg-[#F8FAFC] border border-slate-200">
                      <div className="text-xs font-semibold text-[#2563EB] mb-1">{field.label}</div>
                      {editingSummary ? (
                        <textarea
                          rows={2}
                          value={draftSummary?.[field.key] || ''}
                          onChange={(e) =>
                            setDraftSummary((prev) => ({ ...prev, [field.key]: e.target.value }))
                          }
                          className="w-full text-sm border border-slate-300 rounded-lg p-2 bg-white"
                        />
                      ) : (
                        <p className="text-sm text-[#0F172A] leading-relaxed whitespace-pre-line">
                          {summaryData[field.key] || 'Not reported in the provided document.'}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </Card>
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Remove Paper?"
        message={`Remove "${deleteTarget?.title}" and its extracted text, summary, and ChromaDB chunks from this project?`}
        confirmLabel="Remove Paper"
        danger
        onConfirm={handleConfirmDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
