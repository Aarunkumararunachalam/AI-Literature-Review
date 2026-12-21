import React, { useEffect, useState } from 'react';
import { CheckCircle2, Loader2, Save, Server, XCircle } from 'lucide-react';
import api, { extractErrorMessage } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { AlertBanner, Card, LoadingState, PageHeader } from '../components/UI';

export default function SettingsPage() {
  const { user, refreshMe } = useAuth();
  const [prefs, setPrefs] = useState({
    preferred_ai_provider: 'gemini',
    default_citation_style: 'APA',
    default_search_limit: 10,
    rag_chunk_size: 1000,
    rag_chunk_overlap: 150,
  });
  const [envStatus, setEnvStatus] = useState(null);
  const [geminiStatus, setGeminiStatus] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const { data } = await api.get('/api/settings/status');
        if (!active) return;
        setPrefs(data.preferences);
        setEnvStatus(data.environment_status);
        setGeminiStatus(data.gemini_status || null);
      } catch (err) {
        if (active) setError(extractErrorMessage(err, 'Failed to load settings.'));
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, []);

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError('');
    setSuccess('');
    try {
      await api.put('/api/settings/preferences', prefs);
      await refreshMe();
      setSuccess('Workspace preferences saved.');
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to update preferences.'));
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <LoadingState label="Loading settings and environment diagnostics..." />;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Settings & System Diagnostics"
        subtitle="Configure your default AI provider, citation style, RAG chunking parameters, and inspect backend service health."
      />

      <AlertBanner type="error" message={error} onClose={() => setError('')} />
      <AlertBanner type="success" message={success} onClose={() => setSuccess('')} />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <h2 className="text-base font-bold text-[#0F172A] mb-4">Researcher Profile & Preferences</h2>
          <div className="p-3 rounded-lg bg-[#F8FAFC] border border-slate-200 mb-4 text-sm">
            <div className="font-semibold text-[#0F172A]">{user?.name}</div>
            <div className="text-xs text-slate-500">{user?.email}</div>
          </div>

          <form onSubmit={handleSave} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">Preferred AI Provider</label>
              <select
                value={prefs.preferred_ai_provider}
                onChange={(e) => setPrefs((p) => ({ ...p, preferred_ai_provider: e.target.value }))}
                className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white"
              >
                <option value="gemini">Google Gemini (Primary)</option>
                <option value="openai">OpenAI (Optional Alternative)</option>
              </select>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Default Citation Style</label>
                <select
                  value={prefs.default_citation_style}
                  onChange={(e) => setPrefs((p) => ({ ...p, default_citation_style: e.target.value }))}
                  className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white"
                >
                  <option value="APA">APA 7th</option>
                  <option value="IEEE">IEEE</option>
                  <option value="MLA">MLA 9th</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Default Search Limit</label>
                <input
                  type="number"
                  min={5}
                  max={30}
                  value={prefs.default_search_limit}
                  onChange={(e) => setPrefs((p) => ({ ...p, default_search_limit: Number(e.target.value) }))}
                  className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">RAG Chunk Size (chars)</label>
                <input
                  type="number"
                  min={200}
                  max={4000}
                  value={prefs.rag_chunk_size}
                  onChange={(e) => setPrefs((p) => ({ ...p, rag_chunk_size: Number(e.target.value) }))}
                  className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">RAG Chunk Overlap</label>
                <input
                  type="number"
                  min={0}
                  max={1000}
                  value={prefs.rag_chunk_overlap}
                  onChange={(e) => setPrefs((p) => ({ ...p, rag_chunk_overlap: Number(e.target.value) }))}
                  className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-2 px-4 py-2 bg-[#2563EB] hover:bg-blue-700 disabled:opacity-60 text-white text-sm font-semibold rounded-lg"
            >
              {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
              Save Preferences
            </button>
          </form>
        </Card>

        <Card>
          <div className="flex items-center gap-2 mb-4">
            <Server className="w-4 h-4 text-[#2563EB]" />
            <h2 className="text-base font-bold text-[#0F172A]">Backend Environment Status</h2>
          </div>
          {envStatus && (
            <div className="space-y-2.5 text-sm">
              {[
                { label: 'Gemini API Key', ok: envStatus.gemini_configured, text: envStatus.gemini_configured ? 'Configured' : 'Not configured in .env' },
                { label: 'OpenAI API Key', ok: envStatus.openai_configured, text: envStatus.openai_configured ? 'Configured' : 'Not configured in .env' },
                { label: 'Database Connection', ok: envStatus.mongodb_connected, text: envStatus.mongodb_connected ? 'MongoDB Connected' : 'Local mongomock fallback active' },
              ].map((row) => (
                <div key={row.label} className="flex items-center justify-between p-2.5 rounded-lg bg-[#F8FAFC] border border-slate-200">
                  <span className="font-medium text-[#0F172A]">{row.label}</span>
                  <span className={`inline-flex items-center gap-1 text-xs font-semibold ${row.ok ? 'text-emerald-700' : 'text-amber-700'}`}>
                    {row.ok ? <CheckCircle2 className="w-3.5 h-3.5" /> : <XCircle className="w-3.5 h-3.5" />}
                    {row.text}
                  </span>
                </div>
              ))}

              <div className="p-3 rounded-lg bg-[#F8FAFC] border border-slate-200 text-xs space-y-1.5 text-slate-600">
                <div><strong>Environment:</strong> {envStatus.environment || 'development'}</div>
                <div><strong>Gemini Primary Model:</strong> {envStatus.gemini_model || 'gemini-3.5-flash-lite'}</div>
                <div><strong>Gemini Fallback Models:</strong> {envStatus.gemini_fallback_models || 'gemini-3.8-flash,gemini-4-hydrogen'}</div>
                <div><strong>Vector Backend:</strong> {envStatus.vector_backend || 'chroma'}</div>
                <div><strong>Embedding Model:</strong> {envStatus.embedding_model} ({envStatus.embedding_dimensions || 384} dims)</div>
                <div><strong>Storage Backend:</strong> {envStatus.storage_backend}{envStatus.supabase_storage_bucket ? ` (${envStatus.supabase_storage_bucket})` : ''}</div>
                {envStatus.storage_quota_mb ? (
                  <div><strong>Cloud Storage Usage:</strong> {envStatus.storage_used_mb} MB / {envStatus.storage_quota_mb} MB</div>
                ) : null}
                <div><strong>Max Upload Size:</strong> {envStatus.max_upload_size_mb} MB</div>
                <div><strong>Max Papers per Project:</strong> {envStatus.max_papers_per_project}</div>
                {envStatus.ai_rate_limit_per_minute ? (
                  <div><strong>AI Rate Limit:</strong> {envStatus.ai_rate_limit_per_minute} requests / min / user</div>
                ) : null}
              </div>
            </div>
          )}
        </Card>
      </div>

      {geminiStatus && (
        <Card>
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-4">
            <div>
              <h2 className="text-base font-bold text-[#0F172A]">Gemini Multi-Model Failover &amp; Cooldown Status</h2>
              <p className="text-xs text-slate-500">
                Automatic failover switches across verified models on model-specific rate limits or temporary unavailability.
              </p>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold ${
                geminiStatus.any_model_in_cooldown
                  ? 'bg-amber-50 text-amber-800 border border-amber-200'
                  : 'bg-emerald-50 text-emerald-700 border border-emerald-200'
              }`}
            >
              {geminiStatus.any_model_in_cooldown ? 'One or more models in cooldown' : 'All active candidates healthy'}
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 mb-4 text-xs">
            <div className="p-3 rounded-lg bg-[#F8FAFC] border border-slate-200">
              <div className="text-slate-500">Configured Primary Model</div>
              <div className="font-bold text-[#0F172A] mt-0.5">{geminiStatus.primary_friendly_name}</div>
              <div className="font-mono text-[11px] text-slate-500">{geminiStatus.primary_model}</div>
            </div>
            <div className="p-3 rounded-lg bg-[#F8FAFC] border border-slate-200">
              <div className="text-slate-500">Latest Successful Active Model</div>
              <div className="font-bold text-[#2563EB] mt-0.5">
                {geminiStatus.active_friendly_name || 'No requests made yet'}
              </div>
              <div className="font-mono text-[11px] text-slate-500">{geminiStatus.active_model || '—'}</div>
            </div>
            <div className="p-3 rounded-lg bg-[#F8FAFC] border border-slate-200">
              <div className="text-slate-500">Verified / Available Fallbacks</div>
              <div className="font-bold text-[#0F172A] mt-0.5 tabular-nums">
                {geminiStatus.verified_fallback_count} verified · {geminiStatus.available_fallback_count} / {geminiStatus.total_fallback_count} available
              </div>
            </div>
            <div className="p-3 rounded-lg bg-[#F8FAFC] border border-slate-200">
              <div className="text-slate-500">Latest API Method</div>
              <div className="font-bold text-[#0F172A] mt-0.5">{geminiStatus.active_method || 'Pending first call'}</div>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead>
                <tr className="bg-slate-50 text-slate-600 border-b border-slate-200">
                  <th className="p-2.5 font-semibold">Model ID</th>
                  <th className="p-2.5 font-semibold">Health / Verification</th>
                  <th className="p-2.5 font-semibold">Cooldown</th>
                  <th className="p-2.5 font-semibold">Last Error Category / HTTP</th>
                  <th className="p-2.5 font-semibold">Last Success</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(geminiStatus.models || []).map((m) => {
                  const isQuota = Boolean(m.quota_exhaustion_type) || ['quota_rpd', 'rate_limit_rpm', 'quota_global'].includes(m.last_failure_category);
                  const isOverload = ['temporary', 'timeout'].includes(m.last_failure_category);
                  const label =
                    m.status_label ||
                    (!m.available
                      ? isQuota
                        ? `Quota Exhausted (${m.quota_exhaustion_type || '429'})`
                        : isOverload
                        ? 'Temporarily Overloaded (503)'
                        : 'Unavailable'
                      : m.verified === true
                      ? 'Verified Available'
                      : 'Unverified (Pending Call)');
                  const badgeClass = !m.available
                    ? isQuota
                      ? 'bg-rose-50 text-rose-700 border border-rose-200'
                      : 'bg-amber-50 text-amber-800 border border-amber-200'
                    : m.verified === true
                    ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                    : 'bg-slate-100 text-slate-600 border border-slate-200';
                  const errorSummary = m.last_failure_category
                    ? `${isQuota ? 'Quota' : isOverload ? 'Overload' : 'Error'}: ${m.quota_exhaustion_type || m.last_failure_category}${m.last_http_status ? ` (HTTP ${m.last_http_status})` : ''}`
                    : 'None';
                  return (
                    <tr key={m.model_id}>
                      <td className="p-2.5 font-medium text-[#0F172A]">
                        {m.friendly_name} <span className="font-mono text-[11px] text-slate-400">({m.model_id})</span>
                      </td>
                      <td className="p-2.5">
                        <span className={`px-2 py-0.5 rounded-full font-semibold ${badgeClass}`}>
                          {label}
                        </span>
                      </td>
                      <td className="p-2.5 tabular-nums text-slate-600">
                        {m.in_cooldown ? `${m.cooldown_seconds_remaining}s remaining` : 'None'}
                      </td>
                      <td className="p-2.5 text-slate-600">
                        {errorSummary}
                      </td>
                      <td className="p-2.5 text-slate-500 tabular-nums">
                        {m.last_success_at ? new Date(m.last_success_at).toLocaleString() : '—'}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
