import React, { useEffect, useState } from 'react';
import {
  BookMarked,
  Database,
  Loader2,
  MessageSquarePlus,
  MessageSquareText,
  Send,
  Trash2,
} from 'lucide-react';
import api, { extractErrorMessage } from '../api/client';
import { useProjects } from '../context/ProjectContext';
import { ActiveProjectGuard, AlertBanner, Card, EmptyState, LoadingState, PageHeader } from '../components/UI';

const QUICK_PROMPTS = [
  'Summarize the common findings across all papers in this project.',
  'Compare the algorithms and methodologies used across the papers.',
  'What limitations and dataset constraints are reported across these papers?',
  'Which evaluation metrics are most frequently reported?',
];

export default function RagChatPage() {
  return (
    <div>
      <PageHeader
        title="AI Research Chat (RAG)"
        subtitle="Ask evidence-grounded questions across your project's uploaded papers using LangChain chunking, SentenceTransformers embeddings, and ChromaDB retrieval."
      />
      <ActiveProjectGuard>
        <RagChatContent />
      </ActiveProjectGuard>
    </div>
  );
}

function RagChatContent() {
  const { activeProjectId } = useProjects();
  const [papers, setPapers] = useState([]);
  const [sessions, setSessions] = useState([]);
  const [activeSessionId, setActiveSessionId] = useState('');
  const [messages, setMessages] = useState([]);
  const [selectedPaperId, setSelectedPaperId] = useState('');
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(true);
  const [indexing, setIndexing] = useState(false);
  const [sending, setSending] = useState(false);
  const [indexInfo, setIndexInfo] = useState(null);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  useEffect(() => {
    let active = true;
    async function load() {
      if (!activeProjectId) return;
      setLoading(true);
      setError('');
      try {
        const [pRes, hRes] = await Promise.all([
          api.get(`/api/papers/project/${activeProjectId}`),
          api.get(`/api/rag/history/${activeProjectId}`),
        ]);
        if (!active) return;
        setPapers(pRes.data);
        setSessions(hRes.data);
        if (hRes.data.length > 0) {
          setActiveSessionId(hRes.data[0].id);
          setMessages(hRes.data[0].messages || []);
        } else {
          setActiveSessionId('');
          setMessages([]);
        }
      } catch (err) {
        if (active) setError(extractErrorMessage(err, 'Failed to load RAG workspace.'));
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [activeProjectId]);

  const handleIndexPapers = async () => {
    setError('');
    setSuccess('');
    setIndexing(true);
    try {
      const { data } = await api.post(`/api/rag/index/${activeProjectId}`, {});
      setIndexInfo(data);
      setSuccess(
        `Indexed ${data.indexed_papers} paper(s) into ${data.total_chunks} vector chunks in ChromaDB.`
      );
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to index project papers into ChromaDB.'));
    } finally {
      setIndexing(false);
    }
  };

  const handleNewChat = () => {
    setActiveSessionId('');
    setMessages([]);
  };

  const handleSelectSession = (sess) => {
    setActiveSessionId(sess.id);
    setMessages(sess.messages || []);
  };

  const handleDeleteSession = async (sessId) => {
    try {
      await api.delete(`/api/rag/history/${activeProjectId}/${sessId}`);
      const next = sessions.filter((s) => s.id !== sessId);
      setSessions(next);
      if (activeSessionId === sessId) {
        setActiveSessionId(next[0]?.id || '');
        setMessages(next[0]?.messages || []);
      }
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to delete conversation.'));
    }
  };

  const handleSend = async (promptOverride) => {
    const q = (promptOverride ?? question).trim();
    if (!q || sending) return;
    setError('');
    setSending(true);
    if (!promptOverride) setQuestion('');

    const optimisticUserMsg = { role: 'user', content: q, timestamp: new Date().toISOString() };
    setMessages((prev) => [...prev, optimisticUserMsg]);

    try {
      const { data } = await api.post('/api/rag/chat', {
        project_id: activeProjectId,
        question: q,
        session_id: activeSessionId || undefined,
        paper_id: selectedPaperId || undefined,
        top_k: 6,
      });
      setActiveSessionId(data.session_id);
      setMessages(data.messages || []);
      if (data.ai_meta?.notice) setSuccess(data.ai_meta.notice);
      const histRes = await api.get(`/api/rag/history/${activeProjectId}`);
      setSessions(histRes.data);
    } catch (err) {
      setError(extractErrorMessage(err, 'RAG chat request failed.'));
      setMessages((prev) => prev.slice(0, -1));
      if (!promptOverride) setQuestion(q);
    } finally {
      setSending(false);
    }
  };

  if (loading) return <LoadingState label="Loading ChromaDB RAG chat workspace..." />;

  if (papers.length === 0) {
    return (
      <EmptyState
        icon={MessageSquareText}
        title="No papers in project"
        description="Upload PDFs or import papers first, then index them into ChromaDB for page-cited RAG Q&A."
      />
    );
  }

  return (
    <div className="space-y-4">
      <AlertBanner type="error" message={error} onClose={() => setError('')} />
      <AlertBanner type="success" message={success} onClose={() => setSuccess('')} />

      {/* Index & Filter Bar */}
      <Card className="p-4">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={indexing}
              onClick={handleIndexPapers}
              className="inline-flex items-center gap-2 px-4 py-2 bg-[#2563EB] hover:bg-blue-700 disabled:opacity-60 text-white text-xs font-semibold rounded-lg"
            >
              {indexing ? <Loader2 className="w-4 h-4 animate-spin" /> : <Database className="w-4 h-4" />}
              {indexing ? 'Embedding & Indexing...' : 'Index Papers for RAG'}
            </button>

            <div className="flex items-center gap-2">
              <label htmlFor="rag-paper-filter" className="text-xs font-medium text-slate-600">
                Scope:
              </label>
              <select
                id="rag-paper-filter"
                value={selectedPaperId}
                onChange={(e) => setSelectedPaperId(e.target.value)}
                className="text-xs border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white max-w-[260px]"
              >
                <option value="">All Project Papers ({papers.length})</option>
                {papers.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {indexInfo && (
            <span className="text-xs text-slate-500 tabular-nums">
              Last index: {indexInfo.indexed_papers} papers · {indexInfo.total_chunks} chunks
            </span>
          )}
        </div>
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Conversations Sidebar */}
        <Card className="lg:col-span-3 p-3 h-[620px] flex flex-col">
          <button
            type="button"
            onClick={handleNewChat}
            className="w-full inline-flex items-center justify-center gap-2 px-3 py-2 text-xs font-semibold bg-slate-900 hover:bg-slate-800 text-white rounded-lg mb-3"
          >
            <MessageSquarePlus className="w-4 h-4" />
            New Conversation
          </button>

          <div className="text-xs font-semibold text-slate-500 px-1 mb-2">Previous Chats</div>
          <div className="flex-1 overflow-y-auto space-y-1.5">
            {sessions.length === 0 ? (
              <p className="text-xs text-slate-400 px-2 py-4 text-center">No saved chat sessions yet.</p>
            ) : (
              sessions.map((s) => (
                <div
                  key={s.id}
                  className={`group flex items-center justify-between gap-1 px-2.5 py-2 rounded-lg text-xs cursor-pointer ${
                    activeSessionId === s.id
                      ? 'bg-blue-50 text-[#2563EB] font-semibold'
                      : 'text-slate-700 hover:bg-slate-100'
                  }`}
                  onClick={() => handleSelectSession(s)}
                >
                  <span className="truncate flex-1">{s.title || 'Research Chat'}</span>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      handleDeleteSession(s.id);
                    }}
                    className="opacity-0 group-hover:opacity-100 p-1 text-slate-400 hover:text-red-600"
                    aria-label="Delete conversation"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))
            )}
          </div>
        </Card>

        {/* Chat Area */}
        <Card className="lg:col-span-9 p-4 h-[620px] flex flex-col">
          <div className="flex-1 overflow-y-auto space-y-4 pr-1 mb-4">
            {messages.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center px-4">
                <MessageSquareText className="w-10 h-10 text-[#2563EB] mb-3" />
                <h3 className="text-base font-bold text-[#0F172A]">Ask Questions Across Your Literature</h3>
                <p className="text-xs text-slate-500 max-w-md mt-1 mb-5">
                  Click &ldquo;Index Papers for RAG&rdquo; first, then ask about algorithms, datasets, metrics, or limitations with page-level citations.
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-w-2xl w-full">
                  {QUICK_PROMPTS.map((qp) => (
                    <button
                      key={qp}
                      type="button"
                      onClick={() => handleSend(qp)}
                      className="text-left text-xs p-3 rounded-lg border border-slate-200 hover:border-[#2563EB] hover:bg-blue-50/40 text-slate-700"
                    >
                      {qp}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg, idx) => (
                <div
                  key={idx}
                  className={`flex flex-col ${msg.role === 'user' ? 'items-end' : 'items-start'}`}
                >
                  <div
                    className={`max-w-[85%] rounded-xl px-4 py-3 text-sm leading-relaxed whitespace-pre-line ${
                      msg.role === 'user'
                        ? 'bg-[#2563EB] text-white'
                        : 'bg-[#F8FAFC] border border-slate-200 text-[#0F172A]'
                    }`}
                  >
                    {msg.content}
                  </div>

                  {msg.role === 'assistant' && Array.isArray(msg.sources) && msg.sources.length > 0 && (
                    <div className="mt-2 max-w-[90%] w-full">
                      <div className="text-[11px] font-semibold text-slate-500 flex items-center gap-1 mb-1">
                        <BookMarked className="w-3.5 h-3.5 text-[#2563EB]" />
                        Retrieved Sources ({msg.sources.length})
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        {msg.sources.map((src, sIdx) => (
                          <div
                            key={sIdx}
                            className="p-2.5 rounded-lg bg-white border border-slate-200 text-[11px]"
                          >
                            <div className="font-semibold text-[#0F172A] truncate">{src.paper_title}</div>
                            <div className="text-[#2563EB] font-medium mt-0.5 tabular-nums">
                              Page {src.page_number} · Chunk #{src.chunk_index}
                              {src.score !== null && src.score !== undefined ? ` · Relevance ${src.score}` : ''}
                            </div>
                            <p className="text-slate-500 mt-1 line-clamp-2">{src.snippet}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ))
            )}
            {sending && (
              <div className="flex items-center gap-2 text-xs text-slate-500">
                <Loader2 className="w-4 h-4 animate-spin text-[#2563EB]" />
                Retrieving ChromaDB chunks and generating grounded response...
              </div>
            )}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleSend();
            }}
            className="flex gap-2 pt-3 border-t border-slate-200"
          >
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask a question across your indexed papers..."
              className="flex-1 px-3.5 py-2.5 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
            />
            <button
              type="submit"
              disabled={sending || !question.trim()}
              className="inline-flex items-center gap-1.5 px-4 py-2.5 bg-[#2563EB] hover:bg-blue-700 disabled:opacity-50 text-white text-sm font-semibold rounded-lg"
            >
              <Send className="w-4 h-4" />
              Send
            </button>
          </form>
        </Card>
      </div>
    </div>
  );
}
