import React, { useState, useEffect } from 'react';
import {
  Sparkles,
  RefreshCw,
  FileCode,
  ShieldAlert,
  Info,
  Trash2,
  BookOpen,
  History,
  AlertTriangle,
  FileText,
} from 'lucide-react';
import {
  SessionDebrief,
  SessionDebriefSummary,
  portfolioApi,
  Portfolio,
} from '../../api/portfolioApi';

interface DebriefPanelProps {
  portfolio: Portfolio;
  onOpenWhatWasSent: (debrief: SessionDebrief) => void;
  onOpenExplain: (termId: string, title?: string) => void;
}

export const DebriefPanel: React.FC<DebriefPanelProps> = ({
  portfolio,
  onOpenWhatWasSent,
  onOpenExplain,
}) => {
  const [activeTier, setActiveTier] = useState<'BEGINNER' | 'EXPERT'>('BEGINNER');
  const [viewMode, setViewMode] = useState<'SIMPLE' | 'DETAILED'>('SIMPLE');
  const [includePrivateNotes, setIncludePrivateNotes] = useState<boolean>(false);
  const [debrief, setDebrief] = useState<SessionDebrief | null>(null);
  const [history, setHistory] = useState<SessionDebriefSummary[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [hoveredValueId, setHoveredValueId] = useState<string | null>(null);
  // Citation chip clicked open, keyed by "<bullet key>:<value id>" so each bullet toggles on its own.
  const [openCitation, setOpenCitation] = useState<string | null>(null);

  // Resolve a citation id (e.g. v23) to its human-readable fact-pack entry.
  const describeCitation = (vid: string): string => {
    const c = (debrief?.what_was_sent?.citations ?? {})[vid] as
      | { label?: string; value?: unknown; unit?: string | null; source?: string; formatted?: unknown; provenance?: string }
      | undefined;
    if (!c || !c.label) return `Fact Pack Citation: ${vid}`;
    const f = c.formatted ? String(c.formatted) : '';
    const val = c.value === null || c.value === undefined ? 'n/a' : String(c.value);
    const unit = c.unit && c.unit !== 'RAW' ? ` ${c.unit}` : '';
    const shown = f || `${val}${unit}`;
    const src = c.provenance || c.source;
    return `${c.label}: ${shown}${src ? ` (source: ${String(src).toLowerCase().replace(/_/g, ' ')})` : ''}`;
  };

  const renderCitationDetail = (bulletKey: string, ids: string[]) => {
    const active = ids.find((vid) => openCitation === `${bulletKey}:${vid}`);
    if (!active) return null;
    return (
      <div className="mt-1 px-2 py-1 rounded bg-surface-raised border border-border text-[13px] text-text-muted">
        <span className="font-mono font-semibold text-text">{active}</span> = {describeCitation(active)}
      </div>
    );
  };

  // Load history on mount or portfolio change
  useEffect(() => {
    let isMounted = true;
    const fetchHistory = async () => {
      try {
        const hist = await portfolioApi.listDebriefs(portfolio.portfolio_id);
        if (isMounted) {
          setHistory(hist);
        }
      } catch (err) {
        console.error('Failed to load debrief history', err);
      }
    };
    fetchHistory();
    return () => {
      isMounted = false;
    };
  }, [portfolio.portfolio_id]);

  const handleGenerate = async (tier = activeTier) => {
    if (isLoading) return;
    setIsLoading(true);
    setError(null);
    try {
      const res = await portfolioApi.generateDebrief(
        portfolio.portfolio_id,
        {
          tier,
          view_mode: viewMode,
          include_private_notes: includePrivateNotes,
        });
      setDebrief(res);
      // Refresh history list
      const updatedHist = await portfolioApi.listDebriefs(portfolio.portfolio_id);
      setHistory(updatedHist);
    } catch (err: any) {
      setError(err?.message || 'Failed to generate session debrief.');
    } finally {
      setIsLoading(false);
    }
  };

  const handleDeleteHistory = async (debriefId: string) => {
    try {
      await portfolioApi.deleteDebrief(portfolio.portfolio_id, debriefId);
      setHistory((prev) => prev.filter((d) => d.debrief_id !== debriefId));
      if (debrief?.debrief_id === debriefId) {
        setDebrief(null);
      }
    } catch (err) {
      console.error('Failed to delete debrief record', err);
    }
  };

  const getSourcePathBadge = (source: string) => {
    switch (source) {
      case 'groq':
        return { label: 'Primary LLM (Groq Cloud)', color: 'bg-primary-soft text-primary border-primary/20' };
      case 'groq_retry':
        return { label: 'Groq (Verified Retry)', color: 'bg-primary-soft text-primary border-primary/20' };
      case 'gemini':
        return { label: 'Fallback LLM (Gemini)', color: 'bg-primary-soft text-primary border-primary/20' };
      case 'template':
        return { label: 'Deterministic Template Engine', color: 'bg-surface-raised text-text-muted border-border' };
      default:
        return { label: `Source: ${source}`, color: 'bg-surface-raised text-text-muted border-border' };
    }
  };

  const activeSummary =
    activeTier === 'BEGINNER' ? debrief?.content.beginner_summary : debrief?.content.expert_summary;

  return (
    <div className="space-y-5 text-xs">
      {/* Top Banner & Generation Trigger */}
      <div className="bg-surface border border-border rounded-lg p-5 shadow-sm space-y-4">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-3 border-b border-border">
          <div>
            <h3 className="text-sm font-semibold text-text flex items-center space-x-2">
              <Sparkles className="w-4 h-4 text-primary" />
              <span>Verified AI Session Debrief</span>
            </h3>
            <p className="text-[13px] text-text-muted mt-0.5">
              Grounded plain-language coaching derived strictly from your practice session fact pack.
            </p>
          </div>

          <div className="flex items-center space-x-2">
            {debrief && (
              <button
                onClick={() => onOpenWhatWasSent(debrief)}
                className="px-3 py-1.5 rounded border border-border bg-surface-raised hover:bg-surface text-text font-medium text-xs flex items-center space-x-1.5 transition-colors"
                title="Inspect exact fact pack sent to the LLM (zero PII)"
              >
                <FileCode className="w-3.5 h-3.5 text-primary" />
                <span>What was sent to the AI</span>
              </button>
            )}

            <button
              onClick={() => handleGenerate(activeTier)}
              disabled={isLoading}
              className="px-4 py-1.5 rounded bg-primary text-primary-contrast font-medium text-xs hover:bg-primary-hover transition-colors flex items-center space-x-1.5 shadow-sm disabled:opacity-50"
            >
              {isLoading ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                  <span>Generating Debrief...</span>
                </>
              ) : (
                <>
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>{debrief ? 'Regenerate Debrief' : 'Generate Session Debrief'}</span>
                </>
              )}
            </button>
          </div>
        </div>

        {/* Presentation Tier & View Mode Switcher */}
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 pt-1">
          <div className="flex flex-wrap items-center gap-2">
            {/* Beginner vs Expert Tabs */}
            <div className="flex items-center space-x-1 p-0.5 rounded bg-surface-raised border border-border">
              <button
                onClick={() => setActiveTier('BEGINNER')}
                className={`px-3 py-1 rounded text-xs font-medium transition-colors ${
                  activeTier === 'BEGINNER'
                    ? 'bg-primary text-primary-contrast shadow-xs'
                    : 'text-text-muted hover:text-text'
                }`}
              >
                Beginner Summary
              </button>
              <button
                onClick={() => setActiveTier('EXPERT')}
                className={`px-3 py-1 rounded text-xs font-medium transition-colors ${
                  activeTier === 'EXPERT'
                    ? 'bg-primary text-primary-contrast shadow-xs'
                    : 'text-text-muted hover:text-text'
                }`}
              >
                Institutional Expert
              </button>
            </div>

            {/* Simple vs Detailed View Toggle */}
            <div className="flex items-center space-x-1 p-0.5 rounded bg-surface-raised border border-border">
              <button
                onClick={() => setViewMode('SIMPLE')}
                className={`px-2.5 py-1 rounded text-xs font-medium transition-colors ${
                  viewMode === 'SIMPLE'
                    ? 'bg-surface text-text shadow-xs border border-border'
                    : 'text-text-muted hover:text-text'
                }`}
              >
                Simple View
              </button>
              <button
                onClick={() => setViewMode('DETAILED')}
                className={`px-2.5 py-1 rounded text-xs font-medium transition-colors ${
                  viewMode === 'DETAILED'
                    ? 'bg-surface text-text shadow-xs border border-border'
                    : 'text-text-muted hover:text-text'
                }`}
              >
                Detailed (7 Sections)
              </button>
            </div>
          </div>

          {/* Include Notes Checkbox & Source Status */}
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center space-x-2 text-[13px] text-text cursor-pointer select-none">
              <input
                type="checkbox"
                checked={includePrivateNotes}
                onChange={(e) => setIncludePrivateNotes(e.target.checked)}
                className="w-3.5 h-3.5 rounded border-border text-primary focus:ring-primary/30"
              />
              <span title="Emails, phone numbers, and IDs are automatically masked via regex before processing">
                Include my notes in debrief (anonymized)
              </span>
            </label>

            {debrief && (
              <div className="flex items-center space-x-2 text-[13px]">
                <span
                  className={`px-2 py-0.5 rounded font-mono border text-[13px] ${
                    getSourcePathBadge(debrief.source_path).color
                  }`}
                >
                  {getSourcePathBadge(debrief.source_path).label}
                </span>
                <span className="text-text-subtle font-mono text-[13px]">
                  Model: {debrief.model_id}
                </span>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Error Notice */}
      {error && (
        <div className="p-3 rounded-lg bg-danger-soft border border-danger/20 text-danger text-xs flex items-start space-x-2">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
          <div className="space-y-0.5">
            <strong>Debrief Generation Error:</strong>
            <p className="text-[13px]">{error}</p>
          </div>
        </div>
      )}

      {/* Loading Skeleton */}
      {isLoading && (
        <div className="p-6 rounded-lg bg-surface border border-border space-y-4 animate-pulse">
          <div className="h-4 bg-surface-raised rounded w-1/3" />
          <div className="space-y-2">
            <div className="h-3 bg-surface-raised rounded w-full" />
            <div className="h-3 bg-surface-raised rounded w-5/6" />
            <div className="h-3 bg-surface-raised rounded w-4/6" />
          </div>
          <div className="grid grid-cols-3 gap-3 pt-4">
            <div className="h-16 bg-surface-raised rounded" />
            <div className="h-16 bg-surface-raised rounded" />
            <div className="h-16 bg-surface-raised rounded" />
          </div>
        </div>
      )}

      {/* Debrief Content Panel */}
      {debrief && !isLoading && (
        <div className="space-y-5">
          {/* High-Level Overview Summary */}
          {activeSummary && activeSummary.length > 0 && (
            <div className="p-5 rounded-lg bg-surface border border-border shadow-sm space-y-3">
              <h4 className="text-sm font-semibold text-text flex items-center space-x-1.5">
                <span>{activeTier === 'BEGINNER' ? 'Plain-Language Overview' : 'Executive Analytical Summary'}</span>
              </h4>
              <div className="space-y-2">
                {activeSummary.map((b, idx) => (
                  <div key={idx} className="flex items-start space-x-2 leading-relaxed text-text">
                    <span className="w-1.5 h-1.5 rounded-full bg-primary shrink-0 mt-1.5" />
                    <div>
                      <span>{b.text}</span>
                      {b.value_ids && b.value_ids.length > 0 && (
                        <span className="inline-flex items-center space-x-1 ml-2">
                          {b.value_ids.map((vid) => (
                            <button
                              type="button"
                              key={vid}
                              onClick={() => setOpenCitation(openCitation === `s${idx}:${vid}` ? null : `s${idx}:${vid}`)}
                              onMouseEnter={() => setHoveredValueId(vid)}
                              onMouseLeave={() => setHoveredValueId(null)}
                              className="px-1.5 py-0.2 rounded font-mono text-[13px] bg-primary-soft text-primary border border-primary/20 cursor-pointer"
                              title={describeCitation(vid)}
                              aria-expanded={openCitation === `s${idx}:${vid}`}
                            >
                              {vid}
                            </button>
                          ))}
                        </span>
                      )}
                      {b.value_ids && renderCitationDetail(`s${idx}`, b.value_ids)}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Analytical Sections (Filtered by Simple vs Detailed) */}
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-semibold text-text uppercase tracking-wider">
                {viewMode === 'SIMPLE' ? 'Session Highlights' : '7 Detailed Debrief Sections'}
              </h4>
              {viewMode === 'SIMPLE' && (
                <button
                  onClick={() => setViewMode('DETAILED')}
                  className="text-[13px] text-primary hover:underline font-medium"
                >
                  View all 7 sections &rarr;
                </button>
              )}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {debrief.content.sections
                .filter((sec) => {
                  if (viewMode === 'SIMPLE') {
                    return ['what_happened', 'what_you_decided', 'ideas_to_explore'].includes(sec.key);
                  }
                  return true;
                })
                .map((sec) => (
                  <div key={sec.key} className="p-4 rounded-lg bg-surface border border-border space-y-2.5">
                    <h4 className="font-semibold text-text text-xs border-b border-border pb-1.5 flex items-center justify-between">
                      <span>{sec.title}</span>
                      <span className="text-[13px] text-text-subtle font-mono font-normal">
                        {sec.bullets.length} point{sec.bullets.length !== 1 ? 's' : ''}
                      </span>
                    </h4>
                    <div className="space-y-2 text-text leading-relaxed">
                      {sec.bullets.map((b, bIdx) => (
                        <div key={bIdx} className="flex items-start space-x-2 text-[13px]">
                          <span className="w-1.5 h-1.5 rounded-full bg-primary/60 shrink-0 mt-1.5" />
                          <div>
                            <span>{b.text}</span>
                            {b.value_ids && b.value_ids.length > 0 && (
                              <span className="inline-flex items-center space-x-1 ml-1.5">
                                {b.value_ids.map((vid) => (
                                  <button
                                    type="button"
                                    key={vid}
                                    onClick={() =>
                                      setOpenCitation(openCitation === `d${sec.key}${bIdx}:${vid}` ? null : `d${sec.key}${bIdx}:${vid}`)
                                    }
                                    onMouseEnter={() => setHoveredValueId(vid)}
                                    onMouseLeave={() => setHoveredValueId(null)}
                                    className={`px-1 py-0.2 rounded font-mono text-[13px] border transition-colors cursor-pointer ${
                                      hoveredValueId === vid || openCitation === `d${sec.key}${bIdx}:${vid}`
                                        ? 'bg-primary text-primary-contrast border-primary font-bold'
                                        : 'bg-surface-raised text-text-subtle border-border'
                                    }`}
                                    title={describeCitation(vid)}
                                  >
                                    {vid}
                                  </button>
                                ))}
                              </span>
                            )}
                            {b.value_ids && renderCitationDetail(`d${sec.key}${bIdx}`, b.value_ids)}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
            </div>
          </div>

          {/* Learning Points (Concepts for further study) */}
          {debrief.content.learning_points && debrief.content.learning_points.length > 0 && (
            <div className="p-5 rounded-lg bg-surface border border-border shadow-sm space-y-3">
              <div className="flex items-center justify-between pb-2 border-b border-border">
                <div className="flex items-center space-x-2">
                  <BookOpen className="w-4 h-4 text-primary" />
                  <h4 className="text-sm font-semibold text-text">Recommended Learning Points</h4>
                </div>
                <span className="text-[13px] text-text-subtle">
                  Whitelisted Statutory Glossary Concepts
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                {debrief.content.learning_points.map((lp, idx) => (
                  <div
                    key={idx}
                    className="p-3 rounded-lg bg-surface-raised border border-border flex flex-col justify-between space-y-2 hover:border-primary/40 transition-colors"
                  >
                    <div>
                      <button
                        onClick={() => onOpenExplain(lp.term_id)}
                        className="font-semibold text-xs text-primary hover:underline flex items-center space-x-1 capitalize text-left"
                      >
                        <span>{lp.term_id.replace(/-/g, ' ')}</span>
                      </button>
                      <p className="text-[13px] text-text-muted mt-1 leading-normal">
                        {lp.text}
                      </p>
                    </div>
                    <div className="pt-2 border-t border-border flex items-center justify-between text-[13px] text-text-subtle">
                      <a
                        href={`/terms?term=${encodeURIComponent(lp.term_id)}`}
                        className="text-primary hover:underline font-medium flex items-center space-x-1 font-mono"
                        title="Ask Financial Terms Chatbot about this concept"
                      >
                        <span>Explain in Chat &rarr;</span>
                      </a>
                      <button
                        onClick={() => onOpenExplain(lp.term_id)}
                        className="text-text-muted hover:text-text font-medium"
                      >
                        Quick Definition
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Mandatory Disclaimers & Model Notice */}
          <div className="p-4 rounded-lg bg-surface-raised border border-border space-y-2 text-[13px] text-text-muted">
            <div className="flex items-center space-x-2 text-text font-medium">
              <ShieldAlert className="w-3.5 h-3.5 text-primary shrink-0" />
              <span>{debrief.educational_disclaimer}</span>
            </div>
            <div className="flex items-center space-x-2 text-text-subtle">
              <Info className="w-3.5 h-3.5 shrink-0" />
              <span>{debrief.ai_notice}</span>
            </div>
          </div>
        </div>
      )}

      {/* Historical Debriefs List */}
      {history.length > 0 && (
        <div className="bg-surface border border-border rounded-lg p-5 shadow-sm space-y-3">
          <div className="flex items-center space-x-2 pb-2 border-b border-border">
            <History className="w-4 h-4 text-primary" />
            <h4 className="text-sm font-semibold text-text">Past Session Debriefs</h4>
            <span className="text-[13px] font-mono px-2 py-0.5 rounded bg-surface-raised border border-border text-text-muted">
              {history.length} saved
            </span>
          </div>

          <div className="divide-y divide-border border border-border rounded overflow-hidden">
            {history.map((item) => (
              <div
                key={item.debrief_id}
                className="p-3 bg-surface-raised hover:bg-surface flex items-center justify-between transition-colors text-xs font-mono"
              >
                <div className="flex items-center space-x-3">
                  <FileText className="w-4 h-4 text-text-subtle" />
                  <div>
                    <span className="text-text font-medium font-sans block">
                      Debrief ({item.tier}) &mdash; {item.source_path}
                    </span>
                    <span className="text-[13px] text-text-subtle">
                      {new Date(item.created_at).toLocaleString('en-IN')} &bull; ID: {item.debrief_id.slice(0, 8)}...
                    </span>
                  </div>
                </div>

                <div className="flex items-center space-x-2">
                  <button
                    onClick={() => handleDeleteHistory(item.debrief_id)}
                    className="p-1 rounded text-text-muted hover:text-danger hover:bg-danger-soft transition-colors"
                    title="Delete historical debrief record"
                    aria-label="Delete debrief record"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
