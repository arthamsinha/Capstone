import React, { useEffect, useRef } from 'react';
import { X, BookOpen } from 'lucide-react';

interface GlossaryExplainModalProps {
  termId: string | null;
  termTitle?: string;
  onClose: () => void;
}

const GLOSSARY_DEFINITIONS: Record<string, { title: string; definition: string; formula?: string; interpretation: string }> = {
  'diversification': {
    title: 'Diversification',
    definition: 'Allocating capital across multiple non-correlated securities to reduce unsystematic (company-specific) risk without necessarily reducing expected returns.',
    formula: 'Portfolio Variance = \\sum w_i^2 \\sigma_i^2 + \\sum_{i \\ne j} w_i w_j \\text{Cov}(i, j)',
    interpretation: 'A portfolio with multiple unrelated positions experiences lower volatility than individual concentrated holdings.',
  },
  'concentration-risk': {
    title: 'Concentration Risk',
    definition: 'Vulnerability to excessive financial loss resulting from holding a disproportionate share of total portfolio equity in a single security or sector.',
    formula: '\\text{Top-1 Weight} = \\frac{\\text{Market Value of Largest Position}}{\\text{Total Portfolio Equity}} \\times 100',
    interpretation: 'Holding >25% in one stock means adverse news or earnings misses in that company dominate overall portfolio performance.',
  },
  'volatility': {
    title: 'Annualized Volatility',
    definition: 'Statistical dispersion of portfolio daily returns over a specific evaluation window, annualized assuming 252 Indian trading days per year.',
    formula: '\\sigma_{\\text{ann}} = \\sqrt{\\frac{\\sum_{t=1}^N (r_t - \\bar{r})^2}{N - 1}} \\times \\sqrt{252} \\times 100',
    interpretation: 'Higher volatility reflects wider percentage swings in account valuation. Requires at least 3 daily return observations to compute.',
  },
  'drawdown': {
    title: 'Maximum Drawdown',
    definition: 'The maximum observed percentage decline in portfolio equity from a historical high-water mark peak to a subsequent trough before a new peak is reached.',
    formula: '\\text{MDD} = \\max_t \\left(1 - \\frac{V_t}{\\max_{u \\le t} V_u}\\right) \\times 100',
    interpretation: 'Drawdown measures downside risk and capital preservation during market downturns.',
  },
  'benchmark': {
    title: 'Benchmark Comparison',
    definition: 'Evaluating portfolio return against a standardized market index (Nifty 50) under an unmanaged buy-and-hold strategy across identical dates.',
    formula: '\\text{Excess Return (Alpha)} = \\text{Portfolio Return (\\%)} - \\text{Benchmark Return (\\%)}',
    interpretation: 'Positive excess return indicates outperforming the benchmark after factoring in execution fees and cash allocation.',
  },
  'turnover': {
    title: 'Portfolio Turnover',
    definition: 'The ratio of total traded transaction volume (buys plus sells) to average portfolio equity over the evaluation timeframe.',
    formula: '\\text{Turnover Ratio} = \\frac{\\sum \\text{Traded Value}}{\\text{Average Equity}}',
    interpretation: 'High turnover indicates frequent active trading, which leads to increased transaction fee friction.',
  },
  'transaction-costs': {
    title: 'Transaction Costs & Fee Drag',
    definition: 'Brokerage fees, exchange transaction charges, and statutory levies deducted upon trade execution that erode net investment returns.',
    formula: '\\text{Fee Drag (\\%)} = \\frac{\\text{Total Simulation Fees}}{\\text{Starting Virtual Capital}} \\times 100',
    interpretation: 'In virtual simulation, each sell incurs a 0.10% variable fee plus ₹20 flat execution cost; buys are free.',
  },
  'holding-period': {
    title: 'Holding Period (FIFO)',
    definition: 'The duration in calendar days between acquiring a lot and liquidating it, matched using first-in, first-out (FIFO) accounting.',
    formula: '\\text{Lot Duration} = \\text{Sale Date} - \\text{Purchase Date}',
    interpretation: 'Contrasted with weighted-average cost accounting (used for P&L), FIFO holding periods track the actual calendar age of each traded lot.',
  },
  'realized-and-unrealized-profit': {
    title: 'Realized vs. Unrealized Profit',
    definition: 'Realized profit is cash gain locked into the cash balance upon selling; unrealized profit is paper gain on currently held shares subject to market moves.',
    interpretation: 'Until an open position is sold, unrealized profits fluctuate daily with closing market prices.',
  },
  'position-sizing': {
    title: 'Position Sizing',
    definition: 'Determining the number of shares and total rupee allocation committed to a single security relative to overall virtual portfolio equity.',
    interpretation: 'Prudent position sizing prevents single-stock drawdowns from damaging overall portfolio capital.',
  },
  'cash-allocation': {
    title: 'Cash Allocation (Cash Drag)',
    definition: 'The portion of portfolio capital held in uninvested cash, buffering against market drawdowns at the expense of potential equity growth.',
    interpretation: 'High average cash allocation dampens volatility during market corrections but drags returns in rallying bull markets.',
  },
  'return': {
    title: 'Total Return',
    definition: 'The percentage change in total portfolio equity relative to fixed initial starting capital (₹10,00,000.00).',
    formula: '\\text{Return (\\%)} = \\left(\\frac{V_t}{V_0} - 1\\right) \\times 100',
    interpretation: 'Reflects cumulative performance net of all executed trading fees with zero external cash inflows.',
  },
  'rebalancing': {
    title: 'Rebalancing',
    definition: 'Realignment of portfolio asset weights back toward target allocations by selling appreciated assets or deploying uninvested cash.',
    interpretation: 'Helps control concentration risk when individual stocks grow into outsized portions of equity.',
  },
};

export const GlossaryExplainModal: React.FC<GlossaryExplainModalProps> = ({
  termId,
  termTitle,
  onClose,
}) => {
  const modalRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  if (!termId) return null;

  const entry = GLOSSARY_DEFINITIONS[termId.toLowerCase()] || null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="glossary-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-[2px]"
      onClick={(e) => {
        if (modalRef.current && !modalRef.current.contains(e.target as Node)) {
          onClose();
        }
      }}
    >
      <div
        ref={modalRef}
        className="bg-surface-raised border border-border rounded-lg shadow-xl max-w-lg w-full overflow-hidden flex flex-col"
      >
        {/* Header */}
        <div className="px-5 py-3.5 border-b border-border flex items-center justify-between bg-surface">
          <div className="flex items-center space-x-2">
            <BookOpen className="w-4 h-4 text-primary" />
            <h3 id="glossary-title" className="text-sm font-semibold text-text">
              {entry ? entry.title : termTitle || termId}
            </h3>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded text-text-muted hover:text-text hover:bg-surface-raised transition-colors"
            aria-label="Close glossary modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Content */}
        <div className="p-5 space-y-4 text-xs">
          {entry ? (
            <>
              <div>
                <span className="text-[13px] font-mono uppercase tracking-wider text-text-subtle block mb-1">
                  Definition
                </span>
                <p className="text-text leading-relaxed">{entry.definition}</p>
              </div>

              {entry.formula && (
                <div className="p-2.5 rounded bg-surface border border-border font-mono text-[13px] text-text-muted">
                  <span className="text-[13px] uppercase tracking-wider text-text-subtle block mb-1">
                    Mathematical Formulation
                  </span>
                  <code>{entry.formula}</code>
                </div>
              )}

              <div>
                <span className="text-[13px] font-mono uppercase tracking-wider text-text-subtle block mb-1">
                  Simulation Context
                </span>
                <p className="text-text-muted leading-relaxed">{entry.interpretation}</p>
              </div>
            </>
          ) : (
            <div className="py-6 text-center space-y-2">
              <p className="text-text font-medium">Glossary Coming Soon</p>
              <p className="text-text-muted text-[13px]">
                Detailed statutory glossary and formulas for &ldquo;{termTitle || termId}&rdquo; will be available in Module 3.
              </p>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-5 py-3 border-t border-border bg-surface flex items-center justify-between text-[13px] text-text-subtle">
          <a
            href={`/terms?term=${encodeURIComponent(entry?.title || termTitle || termId || '')}`}
            className="text-primary hover:underline font-medium text-[13px] flex items-center space-x-1 font-mono"
            title="Open interactive explanation with real stock examples in Chat"
          >
            <span>Explain in Chat &rarr;</span>
          </a>
          <button
            onClick={onClose}
            className="px-3 py-1 rounded bg-surface-raised border border-border text-text font-medium hover:bg-surface transition-colors"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
};
