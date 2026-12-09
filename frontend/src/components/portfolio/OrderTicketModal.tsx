import React, { useState, useEffect, useRef } from 'react';
import { X, Search, AlertCircle, CheckCircle2, Clock, Info, ShieldAlert, ChevronDown, ChevronUp, Lock } from 'lucide-react';
import { portfolioApi, Portfolio, OrderPreview, InstrumentItem } from '../../api/portfolioApi';

const REASON_OPTIONS = [
  { id: 'UNDERSTAND_BUSINESS', label: 'I understand the business' },
  { id: 'PRICE_RELATIVE_TO_PROFIT', label: 'Price relative to profit looks low' },
  { id: 'EXPECT_GROWTH', label: 'I expect growth' },
  { id: 'SPREAD_MONEY', label: 'To spread my money' },
  { id: 'HEARD_ABOUT_IT', label: 'I heard about it' },
  { id: 'PRICE_MOVED_RECENTLY', label: 'Price fell or rose recently' },
  { id: 'PRACTISING', label: 'Practising' },
  { id: 'OTHER', label: 'Other' },
];

const HORIZON_OPTIONS = [
  { id: 'DAYS', label: 'Days' },
  { id: 'WEEKS', label: 'Weeks' },
  { id: 'MONTHS', label: 'Months' },
  { id: 'NOT_SURE', label: 'Not sure' },
];

interface OrderTicketModalProps {
  isOpen: boolean;
  onClose: () => void;
  portfolio: Portfolio;
  onOrderExecuted: () => void;
  initialSymbol?: string;
  initialAsOfDate?: string;
}

export const OrderTicketModal: React.FC<OrderTicketModalProps> = ({
  isOpen,
  onClose,
  portfolio,
  onOrderExecuted,
  initialSymbol = '',
  initialAsOfDate,
}) => {
  const [symbol, setSymbol] = useState(initialSymbol);
  const [symbolQuery, setSymbolQuery] = useState(initialSymbol);
  const [searchResults, setSearchResults] = useState<InstrumentItem[]>([]);
  const [isSearching, setIsSearching] = useState(false);
  const [isDropdownOpen, setIsDropdownOpen] = useState(false);

  const [side, setSide] = useState<'BUY' | 'SELL'>('BUY');
  const [quantity, setQuantity] = useState<number>(100);
  const [asOfDate, setAsOfDate] = useState<string>(
    initialAsOfDate || new Date().toISOString().slice(0, 10)
  );

  const [preview, setPreview] = useState<OrderPreview | null>(null);
  const [isLoadingPreview, setIsLoadingPreview] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitSuccess, setSubmitSuccess] = useState<string | null>(null);

  // M4.9 Decision Journal state
  const [selectedReasons, setSelectedReasons] = useState<string[]>([]);
  const [plannedHorizon, setPlannedHorizon] = useState<string | null>(null);
  const [privateNote, setPrivateNote] = useState<string>('');
  const [isJournalOpen, setIsJournalOpen] = useState<boolean>(true);

  // Client-side generated client_order_id per ticket lifecycle
  const [clientOrderId, setClientOrderId] = useState<string>(() => crypto.randomUUID());

  const modalRef = useRef<HTMLDivElement>(null);
  const searchContainerRef = useRef<HTMLDivElement>(null);

  // Reset state when modal opens
  useEffect(() => {
    if (isOpen) {
      setClientOrderId(crypto.randomUUID());
      setSubmitError(null);
      setSubmitSuccess(null);
      setSelectedReasons([]);
      setPlannedHorizon(null);
      setPrivateNote('');
      setIsJournalOpen(true);
      if (initialSymbol) {
        setSymbol(initialSymbol);
        setSymbolQuery(initialSymbol);
      }
      if (initialAsOfDate) {
        setAsOfDate(initialAsOfDate);
      }
    }
  }, [isOpen, initialSymbol, initialAsOfDate]);

  // Keyboard escape
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    if (isOpen) window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  // Debounced search for instruments
  useEffect(() => {
    if (!symbolQuery.trim()) {
      setSearchResults([]);
      setIsSearching(false);
      return;
    }

    const timer = setTimeout(async () => {
      setIsSearching(true);
      try {
        const results = await portfolioApi.searchInstruments(symbolQuery.trim());
        setSearchResults(results);
      } catch (err) {
        console.error('Instrument search error', err);
        setSearchResults([]);
      } finally {
        setIsSearching(false);
      }
    }, 200);

    return () => clearTimeout(timer);
  }, [symbolQuery]);

  // Close search dropdown on click outside
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (searchContainerRef.current && !searchContainerRef.current.contains(e.target as Node)) {
        setIsDropdownOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  // Update real-time preview whenever symbol, side, quantity, or date changes
  useEffect(() => {
    if (!symbol || quantity <= 0 || !asOfDate) {
      setPreview(null);
      return;
    }

    let isMounted = true;
    const fetchPreview = async () => {
      setIsLoadingPreview(true);
      try {
        const prev = await portfolioApi.previewOrder(portfolio.portfolio_id, {
          symbol,
          side,
          quantity: Math.floor(quantity),
          as_of_date: asOfDate,
        });
        if (isMounted) {
          setPreview(prev);
        }
      } catch (err) {
        if (isMounted) {
          console.error('Failed to get preview', err);
          setPreview(null);
        }
      } finally {
        if (isMounted) {
          setIsLoadingPreview(false);
        }
      }
    };

    const timer = setTimeout(fetchPreview, 250);
    return () => {
      isMounted = false;
      clearTimeout(timer);
    };
  }, [portfolio.portfolio_id, symbol, side, quantity, asOfDate]);

  if (!isOpen) return null;

  const currentHolding = (portfolio.holdings || []).find(
    (h) => h.symbol.toUpperCase() === symbol.toUpperCase()
  );
  const heldQty = currentHolding?.quantity || 0;

  const handleSelectInstrument = (item: InstrumentItem) => {
    setSymbol(item.symbol);
    setSymbolQuery(item.symbol);
    setIsDropdownOpen(false);
  };

  const toggleReason = (id: string) => {
    setSelectedReasons((prev) =>
      prev.includes(id) ? prev.filter((r) => r !== id) : [...prev, id]
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSubmitting || !symbol || quantity <= 0 || !preview?.is_executable) return;

    setIsSubmitting(true);
    setSubmitError(null);
    setSubmitSuccess(null);

    try {
      const res = await portfolioApi.submitOrder(portfolio.portfolio_id, {
        client_order_id: clientOrderId,
        symbol: symbol.toUpperCase(),
        side,
        quantity: Math.floor(quantity),
        as_of_date: asOfDate,
        reasons: selectedReasons,
        planned_holding_period: plannedHorizon || undefined,
        private_note: privateNote.trim() || undefined,
      });

      if (res.status === 'REJECTED') {
        setSubmitError(res.reject_reason || 'Order rejected by simulation engine.');
      } else {
        setSubmitSuccess(
          `Order executed successfully: ${side} ${quantity} ${symbol} @ ₹${Number(res.execution_price).toFixed(2)}`
        );
        onOrderExecuted();
        // Generate new client_order_id for next order
        setClientOrderId(crypto.randomUUID());
        setTimeout(() => {
          onClose();
        }, 1200);
      }
    } catch (err: any) {
      setSubmitError(err?.message || 'Failed to submit simulated order');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="order-ticket-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-[2px]"
      onClick={(e) => {
        if (modalRef.current && !modalRef.current.contains(e.target as Node)) {
          onClose();
        }
      }}
    >
      <div
        ref={modalRef}
        className="bg-surface-raised border border-border rounded-lg shadow-2xl max-w-lg w-full overflow-hidden flex flex-col max-h-[92vh]"
      >
        {/* Ticket Header */}
        <div className="px-5 py-3.5 border-b border-border flex items-center justify-between bg-surface">
          <div>
            <h3 id="order-ticket-title" className="text-sm font-semibold text-text flex items-center space-x-2">
              <span>Simulated Order Ticket</span>
              <span className="text-[13px] font-mono px-2 py-0.5 rounded bg-primary-soft text-primary font-normal">
                Whole Shares Only
              </span>
            </h3>
            <p className="text-[13px] text-text-muted">
              Virtual execution against verified closing quotes (M4.2 Deterministic Engine)
            </p>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded text-text-muted hover:text-text hover:bg-surface-raised transition-colors"
            aria-label="Close order ticket"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Ticket Form */}
        <form onSubmit={handleSubmit} className="p-5 overflow-y-auto space-y-4 text-xs">
          {/* Messages */}
          {submitError && (
            <div className="p-3 rounded bg-danger-soft border border-danger/20 text-danger text-xs flex items-start space-x-2">
              <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold">Order Rejected</p>
                <p className="text-[13px] mt-0.5">{submitError}</p>
              </div>
            </div>
          )}

          {submitSuccess && (
            <div className="p-3 rounded bg-success-soft border border-success/20 text-success text-xs flex items-center space-x-2">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{submitSuccess}</span>
            </div>
          )}

          {/* Side Selector (BUY vs SELL) */}
          <div>
            <label className="block text-text font-medium mb-1.5">Action</label>
            <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Order direction">
              <button
                type="button"
                onClick={() => setSide('BUY')}
                className={`py-2 rounded font-semibold text-xs transition-colors flex items-center justify-center space-x-1.5 border ${
                  side === 'BUY'
                    ? 'bg-primary text-primary-contrast border-primary shadow-sm'
                    : 'bg-surface border-border text-text-muted hover:text-text hover:bg-surface-raised'
                }`}
              >
                <span>BUY (Deploy Cash)</span>
              </button>
              <button
                type="button"
                onClick={() => setSide('SELL')}
                className={`py-2 rounded font-semibold text-xs transition-colors flex items-center justify-center space-x-1.5 border ${
                  side === 'SELL'
                    ? 'bg-primary text-primary-contrast border-primary shadow-sm'
                    : 'bg-surface border-border text-text-muted hover:text-text hover:bg-surface-raised'
                }`}
              >
                <span>SELL (Liquidate)</span>
              </button>
            </div>
          </div>

          {/* Instrument Search */}
          <div ref={searchContainerRef} className="relative">
            <label htmlFor="symbol-search-input" className="block text-text font-medium mb-1.5">
              Stock Symbol
            </label>
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-text-subtle" />
              <input
                id="symbol-search-input"
                type="text"
                value={symbolQuery}
                onChange={(e) => {
                  setSymbolQuery(e.target.value);
                  setIsDropdownOpen(true);
                }}
                onFocus={() => setIsDropdownOpen(true)}
                placeholder="Search the 33 companies by symbol or name (e.g. RELIANCE, INFY)..."
                className="w-full pl-9 pr-3 py-2 rounded bg-surface border border-border text-text focus:outline-none focus:ring-1 focus:ring-primary text-xs uppercase"
                required
                autoComplete="off"
              />
              {isSearching && (
                <span className="absolute right-3 top-2.5 text-[13px] text-text-subtle animate-pulse">
                  Searching...
                </span>
              )}
            </div>

            {/* Dropdown Results */}
            {isDropdownOpen && searchResults.length > 0 && (
              <div className="absolute left-0 right-0 mt-1 max-h-48 overflow-y-auto bg-surface-raised border border-border rounded-md shadow-lg z-20 text-xs">
                {searchResults.map((item) => (
                  <button
                    key={item.instrument_id || item.symbol}
                    type="button"
                    onClick={() => handleSelectInstrument(item)}
                    className="w-full text-left px-3 py-2 hover:bg-surface flex items-center justify-between border-b border-border/50 last:border-b-0"
                  >
                    <div>
                      <span className="font-semibold text-text uppercase">{item.symbol}</span>
                      <span className="text-text-muted text-[13px] ml-2">{item.name}</span>
                    </div>
                    {item.sector && (
                      <span className="text-[13px] text-text-subtle font-mono">{item.sector}</span>
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Quantity & Date Row */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="order-quantity-input" className="block text-text font-medium mb-1.5">
                Quantity (Whole Shares)
              </label>
              <input
                id="order-quantity-input"
                type="number"
                min="1"
                step="1"
                value={quantity || ''}
                onChange={(e) => setQuantity(Math.max(1, parseInt(e.target.value, 10) || 0))}
                className="w-full px-3 py-2 rounded bg-surface border border-border text-text focus:outline-none focus:ring-1 focus:ring-primary text-xs font-mono"
                required
              />
              <span className="text-[13px] text-text-subtle mt-1 block">
                Currently held: <strong className="font-mono text-text">{heldQty}</strong> shares
              </span>
            </div>

            <div>
              <label htmlFor="order-date-input" className="block text-text font-medium mb-1.5">
                Trade Date (as-of)
              </label>
              <input
                id="order-date-input"
                type="date"
                value={asOfDate}
                onChange={(e) => setAsOfDate(e.target.value)}
                className="w-full px-3 py-2 rounded bg-surface border border-border text-text focus:outline-none focus:ring-1 focus:ring-primary text-xs font-mono"
                required
              />
              <span className="text-[13px] text-text-subtle mt-1 block">
                Historical snapshot date
              </span>
            </div>
          </div>

          {/* Pre-Execution Preview Panel */}
          <div className="p-3.5 rounded-lg bg-surface border border-border space-y-2.5">
            <div className="flex items-center justify-between pb-2 border-b border-border">
              <span className="text-text font-medium flex items-center space-x-1.5">
                <Info className="w-3.5 h-3.5 text-primary" />
                <span>Pre-Execution Preview</span>
              </span>
              {isLoadingPreview ? (
                <span className="text-[13px] text-text-subtle animate-pulse">Calculating quote...</span>
              ) : preview?.is_executable ? (
                <span className="text-[13px] font-mono px-1.5 py-0.5 rounded bg-success-soft text-success">
                  Quote Verified
                </span>
              ) : (
                <span className="text-[13px] font-mono px-1.5 py-0.5 rounded bg-danger-soft text-danger">
                  Quote Required
                </span>
              )}
            </div>

            {preview?.price !== null && preview?.price !== undefined ? (
              <div className="space-y-1.5 text-[13px]">
                <div className="flex justify-between items-center">
                  <span className="text-text-muted">Closing Price Quote:</span>
                  <span className="font-mono font-medium text-text">
                    ₹{Number(preview.price).toFixed(2)}
                    {preview.quote_date && (
                      <span className="text-text-subtle text-[13px] ml-1">({preview.quote_date})</span>
                    )}
                  </span>
                </div>
                <div className="flex justify-between items-center">
                  <span className="text-text-muted">Gross Transaction Value:</span>
                  <span className="font-mono text-text">₹{Number(preview.gross_amount).toFixed(2)}</span>
                </div>
                <div className="flex justify-between items-center">
                  <span className="text-text-muted">Simulation Fees (sell only: 0.10% + ₹20 flat):</span>
                  <span className="font-mono text-text">₹{Number(preview.fee).toFixed(2)}</span>
                </div>
                <div className="flex justify-between items-center pt-1 border-t border-border font-medium">
                  <span className="text-text">Net Cash Impact:</span>
                  <span className="font-mono text-text">
                    {side === 'BUY' ? '-' : '+'}₹{Number(preview.net_amount).toFixed(2)}
                  </span>
                </div>

                <div className="pt-2 border-t border-border grid grid-cols-2 gap-2 text-[13px]">
                  <div className="p-2 rounded bg-surface-raised border border-border">
                    <span className="text-text-subtle block">Projected Cash Balance</span>
                    <span className={`font-mono font-semibold ${preview.cash_after < 0 ? 'text-danger' : 'text-text'}`}>
                      ₹{Number(preview.cash_after).toFixed(2)}
                    </span>
                  </div>
                  <div className="p-2 rounded bg-surface-raised border border-border">
                    <span className="text-text-subtle block">Projected Holdings</span>
                    <span className="font-mono font-semibold text-text">
                      {preview.holding_qty_after} shares
                    </span>
                  </div>
                </div>

                {preview.is_stale && (
                  <div className="p-2 rounded bg-warning-soft border border-warning/20 text-warning text-[13px] flex items-center space-x-1.5">
                    <Clock className="w-3.5 h-3.5 shrink-0" />
                    <span>Quote is from a prior trading day (holiday/weekend allowable staleness).</span>
                  </div>
                )}
              </div>
            ) : (
              <div className="py-3 text-center text-text-subtle text-[13px]">
                {preview?.reject_reason ? (
                  <span className="text-danger font-medium">{preview.reject_reason}</span>
                ) : (
                  <span>Select a valid stock symbol and date to preview execution prices.</span>
                )}
              </div>
            )}

            {/* Rejection Alert if not executable */}
            {preview && !preview.is_executable && preview.reject_reason && (
              <div className="p-2.5 rounded bg-danger-soft border border-danger/30 text-danger text-[13px] flex items-start space-x-1.5">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                <div>
                  <strong className="block">Simulation Rule Violation:</strong>
                  <span>{preview.reject_reason}</span>
                </div>
              </div>
            )}
          </div>

          {/* Quick Decision Capture (M4.9 Decision Journal) */}
          <div className="border border-border rounded-lg overflow-hidden bg-surface">
            <button
              type="button"
              onClick={() => setIsJournalOpen(!isJournalOpen)}
              className="w-full px-3.5 py-2.5 flex items-center justify-between text-left hover:bg-surface-raised transition-colors"
            >
              <div className="flex items-center space-x-2">
                <span className="font-semibold text-text text-xs">Why this order?</span>
                <span className="text-[13px] text-text-subtle bg-surface-raised px-1.5 py-0.5 rounded border border-border">
                  Optional • 1 tap
                </span>
                {selectedReasons.length > 0 && (
                  <span className="text-[13px] text-primary font-medium bg-primary-soft px-1.5 py-0.5 rounded">
                    {selectedReasons.length} reason{selectedReasons.length > 1 ? 's' : ''}
                  </span>
                )}
              </div>
              <div className="text-text-muted">
                {isJournalOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
              </div>
            </button>

            {isJournalOpen && (
              <div className="p-3.5 pt-1 space-y-3 border-t border-border bg-surface-raised/30">
                {/* Reason Chips */}
                <div>
                  <label className="block text-[13px] font-medium text-text-muted mb-1.5">
                    Select reasons for your decision:
                  </label>
                  <div className="flex flex-wrap gap-1.5">
                    {REASON_OPTIONS.map((opt) => {
                      const isSelected = selectedReasons.includes(opt.id);
                      return (
                        <button
                          key={opt.id}
                          type="button"
                          onClick={() => toggleReason(opt.id)}
                          className={`px-2.5 py-1 rounded-full text-[13px] transition-all font-medium border ${
                            isSelected
                              ? 'bg-primary text-primary-contrast border-primary shadow-xs'
                              : 'bg-surface border-border text-text hover:bg-surface-raised hover:border-text-muted'
                          }`}
                        >
                          {opt.label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Horizon Selection */}
                <div>
                  <label className="block text-[13px] font-medium text-text-muted mb-1.5">
                    How long do you plan to hold?
                  </label>
                  <div className="grid grid-cols-4 gap-1.5">
                    {HORIZON_OPTIONS.map((opt) => {
                      const isSelected = plannedHorizon === opt.id;
                      return (
                        <button
                          key={opt.id}
                          type="button"
                          onClick={() => setPlannedHorizon(isSelected ? null : opt.id)}
                          className={`py-1 px-2 rounded text-center text-[13px] font-medium transition-all border ${
                            isSelected
                              ? 'bg-primary text-primary-contrast border-primary shadow-xs'
                              : 'bg-surface border-border text-text hover:bg-surface-raised'
                          }`}
                        >
                          {opt.label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Reflection Note */}
                <div>
                  <label className="block text-[13px] font-medium text-text-muted mb-1">
                    Private reflection note (optional)
                  </label>
                  <textarea
                    value={privateNote}
                    onChange={(e) => setPrivateNote(e.target.value)}
                    rows={2}
                    placeholder="Capture your thesis, risk hypothesis, or what caught your attention..."
                    className="w-full px-2.5 py-1.5 rounded border border-border bg-surface text-text text-xs placeholder:text-text-subtle focus:outline-hidden focus:border-primary resize-none"
                  />
                  <div className="mt-1 flex items-center space-x-1 text-[13px] text-text-subtle">
                    <Lock className="w-3 h-3 text-text-subtle shrink-0" />
                    <span>Stays private by default and is never sent to AI unless you opt in during debrief.</span>
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Idempotent Client Order ID display */}
          <div className="flex items-center justify-between text-[13px] text-text-subtle font-mono">
            <span>Idempotency Key:</span>
            <span className="truncate max-w-[200px]" title={clientOrderId}>
              {clientOrderId}
            </span>
          </div>

          {/* Footer Submit Buttons */}
          <div className="pt-2 flex items-center justify-end space-x-2 border-t border-border">
            <button
              type="button"
              onClick={onClose}
              disabled={isSubmitting}
              className="px-3.5 py-1.5 rounded border border-border bg-surface hover:bg-surface-raised text-text font-medium transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSubmitting || !preview?.is_executable}
              className={`px-4 py-1.5 rounded font-medium text-xs transition-colors flex items-center space-x-1.5 ${
                side === 'BUY'
                  ? 'bg-primary text-primary-contrast hover:bg-primary-hover'
                  : 'bg-primary text-primary-contrast hover:bg-primary-hover'
              } disabled:opacity-40 disabled:cursor-not-allowed`}
            >
              <span>{isSubmitting ? 'Executing Order...' : `Submit ${side} Order`}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
