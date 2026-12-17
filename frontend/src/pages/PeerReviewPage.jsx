import React, { useEffect, useState } from 'react';
import { ClipboardCheck, Loader2 } from 'lucide-react';
import api, { extractErrorMessage } from '../api/client';
import { useProjects } from '../context/ProjectContext';
import { ActiveProjectGuard, AlertBanner, Card, EmptyState, LoadingState, PageHeader } from '../components/UI';

const CRITERION_LABELS = {
  originality_within_context: 'Originality (Within Supplied Context)',
  problem_clarity: 'Problem Clarity',
  literature_review_quality: 'Literature Review Quality',
  methodology: 'Methodology',
  technical_contribution: 'Technical Contribution',
  experimental_evaluation: 'Experimental Evaluation',
  result_interpretation: 'Result Interpretation',
  writing_quality: 'Writing Quality',
  limitations_discussion: 'Limitations Discussion',
};

export default function PeerReviewPage() {
  return (
    <div>
      <PageHeader
        title="AI Peer Review Simulator"
        subtitle="Educational manuscript evaluation generating criterion scores, strengths, weaknesses, and constructive reviewer feedback."
      />
      <ActiveProjectGuard>
        <PeerReviewContent />
      </ActiveProjectGuard>
    </div>
  );
}

function PeerReviewContent() {
  const { activeProjectId } = useProjects();
  const [papers, setPapers] = useState([]);
  const [selectedPaperId, setSelectedPaperId] = useState('');
  const [focusNotes, setFocusNotes] = useState('');
  const [review, setReview] = useState(null);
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
        const { data } = await api.get(`/api/papers/project/${activeProjectId}`);
        if (!active) return;
        setPapers(data);
        if (data.length > 0) {
          setSelectedPaperId(data[0].id);
          try {
            const revRes = await api.get(`/api/analysis/peer-reviews/${data[0].id}`);
            if (active) setReview(revRes.data[0]?.review_content || null);
          } catch {
            if (active) setReview(null);
          }
        } else {
          setSelectedPaperId('');
          setReview(null);
        }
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

  const handlePaperChange = async (pid) => {
    setSelectedPaperId(pid);
    setReview(null);
    setError('');
    if (!pid) return;
    try {
      const { data } = await api.get(`/api/analysis/peer-reviews/${pid}`);
      setReview(data[0]?.review_content || null);
    } catch {
      setReview(null);
    }
  };

  const handleSimulate = async () => {
    if (!selectedPaperId) return;
    setError('');
    setNotice('');
    setRunning(true);
    try {
      const { data } = await api.post(`/api/analysis/peer-review/${selectedPaperId}`, {
        focus_notes: focusNotes,
      });
      setReview(data.review_content);
      if (data.ai_meta?.notice) setNotice(data.ai_meta.notice);
    } catch (err) {
      setError(extractErrorMessage(err, 'Peer review simulation failed.'));
    } finally {
      setRunning(false);
    }
  };

  if (loading) return <LoadingState label="Loading project papers..." />;

  if (papers.length === 0) {
    return (
      <EmptyState
        icon={ClipboardCheck}
        title="No papers available"
        description="Upload a research PDF or import a paper before running the AI Peer Review Simulator."
      />
    );
  }

  return (
    <div className="space-y-6">
      <AlertBanner
        type="warning"
        message="Educational Simulation Notice: Scores and recommendations are AI-generated educational feedback based solely on the supplied document text. They do not represent an actual academic peer review or proof of global novelty."
      />
      <AlertBanner type="error" message={error} onClose={() => setError('')} />
      <AlertBanner type="info" message={notice} onClose={() => setNotice('')} />

      <Card>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="md:col-span-2">
            <label htmlFor="pr-paper" className="block text-xs font-semibold text-slate-600 mb-1">
              Select Paper to Review
            </label>
            <select
              id="pr-paper"
              value={selectedPaperId}
              onChange={(e) => handlePaperChange(e.target.value)}
              className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white"
            >
              {papers.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title}
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-end">
            <button
              type="button"
              disabled={running || !selectedPaperId}
              onClick={handleSimulate}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 bg-[#2563EB] hover:bg-blue-700 disabled:opacity-60 text-white text-sm font-semibold rounded-lg"
            >
              {running ? <Loader2 className="w-4 h-4 animate-spin" /> : <ClipboardCheck className="w-4 h-4" />}
              {running ? 'Reviewing...' : 'Simulate Peer Review'}
            </button>
          </div>
          <div className="md:col-span-3">
            <label htmlFor="pr-notes" className="block text-xs font-semibold text-slate-600 mb-1">
              Optional Reviewer Focus Notes
            </label>
            <input
              id="pr-notes"
              type="text"
              value={focusNotes}
              onChange={(e) => setFocusNotes(e.target.value)}
              placeholder="e.g., Focus on experimental baselines, statistical significance, and reproducibility..."
              className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg"
            />
          </div>
        </div>
      </Card>

      {running ? (
        <LoadingState label="Generating simulated peer review scorecard and critique..." />
      ) : review ? (
        <div className="space-y-6">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <Card className="flex flex-col justify-center items-center text-center">
              <div className="text-xs font-semibold text-slate-500 uppercase">Overall Score</div>
              <div className="mt-2 text-4xl font-bold text-[#2563EB] tabular-nums">
                {review.overall_score}
                <span className="text-lg text-slate-400"> / 100</span>
              </div>
              <span className="mt-3 px-3 py-1 rounded-full text-xs font-bold bg-blue-50 text-[#2563EB] border border-blue-200">
                Recommendation: {review.recommendation}
              </span>
            </Card>

            <Card className="md:col-span-2">
              <h3 className="text-sm font-bold text-[#0F172A] mb-3">Criterion Breakdown</h3>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-2.5">
                {Object.entries(review.criterion_scores || {}).map(([key, val]) => (
                  <div key={key}>
                    <div className="flex justify-between text-xs mb-1">
                      <span className="text-slate-700">{CRITERION_LABELS[key] || key}</span>
                      <span className="font-semibold text-[#0F172A] tabular-nums">{val}/100</span>
                    </div>
                    <div className="w-full bg-slate-200 rounded-full h-1.5">
                      <div className="bg-[#2563EB] h-1.5 rounded-full" style={{ width: `${val}%` }} />
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {[
              { title: 'Strengths', items: review.strengths },
              { title: 'Weaknesses', items: review.weaknesses },
              { title: 'Missing Information', items: review.missing_information },
              { title: 'Suggestions for Improvement', items: review.suggestions_for_improvement },
            ].map((sec) => (
              <Card key={sec.title}>
                <h4 className="text-sm font-bold text-[#0F172A] mb-2">{sec.title}</h4>
                <ul className="list-disc pl-5 space-y-1 text-sm text-slate-700">
                  {(sec.items || []).map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </Card>
            ))}
          </div>

          <Card>
            <h4 className="text-sm font-bold text-[#0F172A] mb-2">Detailed Reviewer Comments</h4>
            <p className="text-sm text-slate-700 leading-relaxed whitespace-pre-line">
              {review.detailed_reviewer_comments}
            </p>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
