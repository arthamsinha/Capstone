import React from 'react';
import {
  PieChart,
  Activity,
  Calendar,
  TrendingDown,
  Scale,
  HelpCircle,
  AlertCircle,
} from 'lucide-react';
import { BehaviourAnalytics } from '../../api/portfolioApi';

interface BehaviourTabProps {
  behaviour: BehaviourAnalytics | null;
  onOpenExplain: (termId: string, title?: string) => void;
}

export const BehaviourTab: React.FC<BehaviourTabProps> = ({ behaviour, onOpenExplain }) => {
  if (!behaviour) {
    return (
      <div className="p-8 rounded-lg bg-surface border border-border text-center space-y-2">
        <div className="w-9 h-9 rounded-full bg-surface-raised border border-border flex items-center justify-center mx-auto text-text-subtle">
          <Activity className="w-4 h-4" />
        </div>
        <h4 className="text-sm font-semibold text-text">Loading Behavioural Metrics...</h4>
        <p className="text-xs text-text-muted">
          Computing concentration, trading turnover, and FIFO holding periods.
        </p>
      </div>
    );
  }

  const { concentration, trading_activity, holding_periods, drawdown_timing, benchmark } = behaviour;

  return (
    <div className="space-y-5 text-xs">
      {/* Top Row: Concentration & Trading Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Concentration Card */}
        <div className="bg-surface border border-border rounded-lg p-5 shadow-sm space-y-4">
          <div className="flex items-center justify-between pb-2 border-b border-border">
            <div className="flex items-center space-x-2">
              <PieChart className="w-4 h-4 text-primary" />
              <h3 className="text-sm font-semibold text-text">Portfolio Concentration</h3>
            </div>
            <button
              onClick={() => onOpenExplain('concentration-risk', 'Concentration Risk')}
              className="text-text-subtle hover:text-primary transition-colors flex items-center space-x-1 text-[13px]"
            >
              <HelpCircle className="w-3.5 h-3.5" />
              <span>Explain</span>
            </button>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="p-3 rounded bg-surface-raised border border-border">
              <span className="text-text-subtle text-[13px] block">Max Single Stock Weight</span>
              <span className="text-lg font-semibold font-mono text-text block mt-0.5">
                {Number(concentration?.max_single_position_weight?.value ?? 0).toFixed(2)}%
              </span>
              <span className="text-[13px] text-text-muted mt-0.5 block">
                Peak exposure in any individual stock
              </span>
            </div>

            <div className="p-3 rounded bg-surface-raised border border-border">
              <span className="text-text-subtle text-[13px] block">Top 1 / Top 3 Weight</span>
              <span className="text-lg font-semibold font-mono text-text block mt-0.5">
                {Number(concentration?.top_1_weight?.value ?? 0).toFixed(1)}% /{' '}
                {Number(concentration?.top_3_weight?.value ?? 0).toFixed(1)}%
              </span>
              <span className="text-[13px] text-text-muted mt-0.5 block">
                At period close
              </span>
            </div>

            <div className="p-3 rounded bg-surface-raised border border-border">
              <span className="text-text-subtle text-[13px] block">Herfindahl Index (HHI)</span>
              <span className="text-lg font-semibold font-mono text-text block mt-0.5">
                {Number(concentration?.herfindahl_index?.value ?? 0).toFixed(4)}
              </span>
              <span className="text-[13px] text-text-muted mt-0.5 block">
                {Number(concentration?.herfindahl_index?.value ?? 0) > 0.25 ? 'High concentration' : 'Moderate dispersion'}
              </span>
            </div>

            <div className="p-3 rounded bg-surface-raised border border-border">
              <span className="text-text-subtle text-[13px] block">Average Cash Drag</span>
              <span className="text-lg font-semibold font-mono text-text block mt-0.5">
                {Number(concentration?.cash_drag_pct?.value ?? 0).toFixed(2)}%
              </span>
              <span className="text-[13px] text-text-muted mt-0.5 block">
                Uninvested capital buffer
              </span>
            </div>
          </div>

          {Number(concentration?.days_above_50pct_single_stock?.value ?? 0) > 0 && (
            <div className="p-2.5 rounded bg-warning-soft border border-warning/20 text-warning text-[13px] flex items-center space-x-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>
                Portfolio exceeded 50% single-stock weight for{' '}
                <strong>{Number(concentration?.days_above_50pct_single_stock?.value)}</strong> trading days.
              </span>
            </div>
          )}
        </div>

        {/* Trading Activity & Costs Card */}
        <div className="bg-surface border border-border rounded-lg p-5 shadow-sm space-y-4">
          <div className="flex items-center justify-between pb-2 border-b border-border">
            <div className="flex items-center space-x-2">
              <Activity className="w-4 h-4 text-primary" />
              <h3 className="text-sm font-semibold text-text">Trading Activity & Friction</h3>
            </div>
            <button
              onClick={() => onOpenExplain('turnover', 'Portfolio Turnover')}
              className="text-text-subtle hover:text-primary transition-colors flex items-center space-x-1 text-[13px]"
            >
              <HelpCircle className="w-3.5 h-3.5" />
              <span>Explain</span>
            </button>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="p-3 rounded bg-surface-raised border border-border">
              <span className="text-text-subtle text-[13px] block">Total Traded Volume</span>
              <span className="text-lg font-semibold font-mono text-text block mt-0.5">
                ₹{Number(trading_activity?.total_traded_value?.value ?? 0).toLocaleString('en-IN', { maximumFractionDigits: 0 })}
              </span>
              <span className="text-[13px] text-text-muted mt-0.5 block">
                Across {Number(trading_activity?.trade_count?.value ?? 0)} executed orders
              </span>
            </div>

            <div className="p-3 rounded bg-surface-raised border border-border">
              <span className="text-text-subtle text-[13px] block">Portfolio Turnover</span>
              <span className="text-lg font-semibold font-mono text-text block mt-0.5">
                {Number(trading_activity?.turnover?.value ?? 0).toFixed(4)}x
              </span>
              <span className="text-[13px] text-text-muted mt-0.5 block">
                Traded value / Average equity
              </span>
            </div>

            <div className="p-3 rounded bg-surface-raised border border-border">
              <span className="text-text-subtle text-[13px] block">Simulation Fees Deducted</span>
              <span className="text-lg font-semibold font-mono text-text block mt-0.5">
                ₹{Number(trading_activity?.total_fees?.value ?? 0).toFixed(2)}
              </span>
              <span className="text-[13px] text-text-muted mt-0.5 block">
                0.10% + ₹20 flat per sell (buys free)
              </span>
            </div>

            <div className="p-3 rounded bg-surface-raised border border-border">
              <span className="text-text-subtle text-[13px] block">Fee Drag on Capital</span>
              <span className="text-lg font-semibold font-mono text-text block mt-0.5">
                {Number(trading_activity?.fee_drag_pct?.value ?? 0).toFixed(2)}%
              </span>
              <span className="text-[13px] text-text-muted mt-0.5 block">
                Total fees / Starting capital
              </span>
            </div>
          </div>

          <div className="p-2.5 rounded bg-surface-raised border border-border text-[13px] text-text-muted">
            <span>Trading intensity reflects turnover velocity. Frequent trading accumulates fee drag that erodes gross equity gains.</span>
          </div>
        </div>
      </div>

      {/* Middle Row: Benchmark Comparison & Holding Periods */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Benchmark Comparison Card */}
        <div className="bg-surface border border-border rounded-lg p-5 shadow-sm space-y-4">
          <div className="flex items-center justify-between pb-2 border-b border-border">
            <div className="flex items-center space-x-2">
              <Scale className="w-4 h-4 text-primary" />
              <h3 className="text-sm font-semibold text-text">Benchmark Comparison</h3>
            </div>
            <button
              onClick={() => onOpenExplain('benchmark', 'Benchmark Comparison')}
              className="text-text-subtle hover:text-primary transition-colors flex items-center space-x-1 text-[13px]"
            >
              <HelpCircle className="w-3.5 h-3.5" />
              <span>Explain</span>
            </button>
          </div>

          {benchmark?.status === 'AVAILABLE' ? (
            <div className="space-y-3">
              <div className="grid grid-cols-3 gap-2 text-center">
                <div className="p-3 rounded bg-surface-raised border border-border">
                  <span className="text-text-subtle text-[13px] block">Portfolio Return</span>
                  <span className="font-mono text-base font-semibold text-text mt-0.5 block">
                    {Number(benchmark?.portfolio_return_pct?.value ?? (benchmark as any)?.portfolio_return_pct ?? 0).toFixed(2)}%
                  </span>
                </div>
                <div className="p-3 rounded bg-surface-raised border border-border">
                  <span className="text-text-subtle text-[13px] block">Nifty 50 Return</span>
                  <span className="font-mono text-base font-semibold text-text mt-0.5 block">
                    {Number(benchmark?.benchmark_return_pct?.value ?? (benchmark as any)?.benchmark_return_pct ?? 0).toFixed(2)}%
                  </span>
                </div>
                <div className="p-3 rounded bg-surface-raised border border-border">
                  <span className="text-text-subtle text-[13px] block">Excess Return (Alpha)</span>
                  <span
                    className={`font-mono text-base font-semibold mt-0.5 block ${
                      Number(benchmark?.excess_return_pct?.value ?? (benchmark as any)?.excess_return_pct ?? 0) >= 0 ? 'text-success' : 'text-danger'
                    }`}
                  >
                    {Number(benchmark?.excess_return_pct?.value ?? (benchmark as any)?.excess_return_pct ?? 0) >= 0 ? '+' : ''}
                    {Number(benchmark?.excess_return_pct?.value ?? (benchmark as any)?.excess_return_pct ?? 0).toFixed(2)}%
                  </span>
                </div>
              </div>

              <div className="p-3 rounded bg-surface-raised border border-border text-[13px] text-text-muted leading-relaxed">
                <span>
                  Comparing your virtual trading strategy against an unmanaged buy-and-hold position in {benchmark.benchmark_symbol} over the identical timeline window.
                </span>
              </div>
            </div>
          ) : (
            <div className="py-6 text-center space-y-2">
              <span className="inline-block px-2 py-0.5 rounded text-[13px] font-mono bg-surface-raised border border-border text-text-subtle font-medium">
                BENCHMARK UNAVAILABLE
              </span>
              <p className="text-[13px] text-text-muted max-w-sm mx-auto">
                {benchmark.reason || 'Nifty 50 index price bars are unseeded for this simulation date range.'}
              </p>
            </div>
          )}
        </div>

        {/* FIFO Holding Periods Card */}
        <div className="bg-surface border border-border rounded-lg p-5 shadow-sm space-y-4">
          <div className="flex items-center justify-between pb-2 border-b border-border">
            <div className="flex items-center space-x-2">
              <Calendar className="w-4 h-4 text-primary" />
              <h3 className="text-sm font-semibold text-text">Holding Periods (FIFO Lots)</h3>
            </div>
            <button
              onClick={() => onOpenExplain('holding-period', 'Holding Period')}
              className="text-text-subtle hover:text-primary transition-colors flex items-center space-x-1 text-[13px]"
            >
              <HelpCircle className="w-3.5 h-3.5" />
              <span>Explain</span>
            </button>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="p-3 rounded bg-surface-raised border border-border">
              <span className="text-text-subtle text-[13px] block">Average Closed Holding</span>
              <span className="text-lg font-semibold font-mono text-text block mt-0.5">
                {holding_periods.avg_holding_days_closed.value !== null
                  ? `${Number(holding_periods.avg_holding_days_closed.value).toFixed(1)} days`
                  : '—'}
              </span>
              <span className="text-[13px] text-text-muted mt-0.5 block">
                {holding_periods.avg_holding_days_closed.reason || 'FIFO duration between buy and sell'}
              </span>
            </div>

            <div className="p-3 rounded bg-surface-raised border border-border">
              <span className="text-text-subtle text-[13px] block">Median Closed Holding</span>
              <span className="text-lg font-semibold font-mono text-text block mt-0.5">
                {holding_periods.median_holding_days_closed.value !== null
                  ? `${Number(holding_periods.median_holding_days_closed.value).toFixed(1)} days`
                  : '—'}
              </span>
              <span className="text-[13px] text-text-muted mt-0.5 block">
                {holding_periods.median_holding_days_closed.reason || 'Half of closed lots held longer'}
              </span>
            </div>
          </div>

          {/* Open Lots Summary */}
          <div>
            <span className="text-[13px] font-medium text-text block mb-1.5">
              Active Open Lots ({holding_periods.open_lots.length})
            </span>
            {holding_periods.open_lots.length > 0 ? (
              <div className="max-h-28 overflow-y-auto border border-border rounded divide-y divide-border">
                {holding_periods.open_lots.map((lot) => (
                  <div key={lot.order_id} className="p-2 flex items-center justify-between text-[13px] font-mono bg-surface-raised">
                    <span className="font-sans font-semibold text-text">{lot.symbol}</span>
                    <span className="text-text-muted">{lot.remaining_qty} shares</span>
                    <span className="text-text-subtle">Acquired: {lot.acquisition_date}</span>
                    <span className="text-primary font-medium">{lot.age_days}d old</span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-[13px] text-text-subtle">No open lots currently active.</p>
            )}
          </div>
        </div>
      </div>

      {/* Drawdown Dynamics Row */}
      <div className="p-4 rounded-lg bg-surface border border-border flex flex-col md:flex-row md:items-center justify-between gap-3 text-xs">
        <div className="flex items-center space-x-2">
          <TrendingDown className="w-4 h-4 text-primary shrink-0" />
          <div>
            <span className="font-semibold text-text block">Drawdown Trajectory</span>
            <span className="text-[13px] text-text-muted">
              Peak: {drawdown_timing.peak_date || 'None'} | Trough: {drawdown_timing.trough_date || 'None'}{' '}
              {(() => {
                // The API does not send a duration, so derive it from the peak and trough dates.
                const d =
                  drawdown_timing.drawdown_duration_days ??
                  (drawdown_timing.peak_date && drawdown_timing.trough_date
                    ? Math.round(
                        (new Date(drawdown_timing.trough_date).getTime() -
                          new Date(drawdown_timing.peak_date).getTime()) /
                          86400000,
                      )
                    : null);
                return d !== null && !Number.isNaN(d) ? `(${d} calendar days decline)` : null;
              })()}
            </span>
          </div>
        </div>
        <div className="text-[13px] font-mono text-text-subtle">
          Status: {drawdown_timing.is_recovered ? 'Recovered to new high' : 'Below peak valuation'}
        </div>
      </div>
    </div>
  );
};
