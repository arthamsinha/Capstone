import React, { useEffect, useRef, useState } from 'react';
import * as echarts from 'echarts';
import {
  HelpCircle,
  TrendingUp,
  Scale,
  LineChart,
  Table as TableIcon,
  Percent,
  Compass,
  Info,
  CheckCircle,
} from 'lucide-react';
import { PortfolioAttribution } from '../../api/portfolioApi';
import { useTheme } from '../../design/theme';
import { lightTokens, darkTokens } from '../../design/tokens';

interface AttributionTabProps {
  attribution: PortfolioAttribution | null;
  isLoading?: boolean;
  onOpenExplain: (termId: string, title?: string) => void;
}

export const AttributionTab: React.FC<AttributionTabProps> = ({
  attribution,
  isLoading = false,
  onOpenExplain,
}) => {
  const { resolvedTheme } = useTheme();
  const currentTokens = (resolvedTheme === 'dark' ? darkTokens : lightTokens).colors;
  const chartPalette = (resolvedTheme === 'dark' ? darkTokens : lightTokens).chart.palette;

  const [selectedSymbol, setSelectedSymbol] = useState<string>('');
  const [showTableView, setShowTableView] = useState(false);
  const chartRef = useRef<HTMLDivElement>(null);
  const chartInstance = useRef<echarts.ECharts | null>(null);

  // Initialize or update Baseline Chart
  useEffect(() => {
    if (!chartRef.current || !attribution?.baselines?.series || showTableView) return;

    if (!chartInstance.current) {
      chartInstance.current = echarts.init(chartRef.current);
    }
    const chart = chartInstance.current;

    const dates = attribution.baselines.series.map((s) => s.date);
    const portEquities = attribution.baselines.series.map((s) => Number(s.portfolio_equity));
    const niftyEquities = attribution.baselines.series.map((s) => (s.nifty_equity !== null ? Number(s.nifty_equity) : null));
    const firstBuysEquities = attribution.baselines.series.map((s) => (s.first_buys_equity !== null ? Number(s.first_buys_equity) : null));
    const cashEquities = attribution.baselines.series.map((s) => Number(s.cash_equity));

    const option: echarts.EChartsOption = {
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'axis',
        backgroundColor: currentTokens.surfaceRaised,
        borderColor: currentTokens.border,
        textStyle: { color: currentTokens.text, fontSize: 11 },
        formatter: (params: any) => {
          if (!Array.isArray(params) || params.length === 0) return '';
          const dateStr = params[0].axisValue;
          let html = `
            <div style="font-family: inherit; font-size: 11px; padding: 2px;">
              <div style="font-weight: 600; margin-bottom: 4px; border-bottom: 1px solid ${currentTokens.border}; padding-bottom: 2px;">
                Date: ${dateStr}
              </div>
          `;
          params.forEach((p: any) => {
            if (p.data !== null && p.data !== undefined) {
              html += `
                <div style="display: flex; justify-content: space-between; gap: 12px; margin-top: 2px;">
                  <span style="color: ${p.color}; font-weight: 500;">${p.seriesName}:</span>
                  <span style="font-family: monospace; font-weight: 600;">₹${Number(p.data).toLocaleString('en-IN', { minimumFractionDigits: 2 })}</span>
                </div>
              `;
            }
          });
          html += '</div>';
          return html;
        },
      },
      legend: {
        data: ['Actual Portfolio', 'Nifty 50 Buy & Hold', 'First Buys Left Alone', 'Cash Only'],
        textStyle: { color: currentTokens.textMuted, fontSize: 11 },
        top: 0,
      },
      grid: {
        left: '2%',
        right: '3%',
        bottom: '8%',
        top: '14%',
        containLabel: true,
      },
      xAxis: {
        type: 'category',
        data: dates,
        axisLine: { lineStyle: { color: currentTokens.border } },
        axisLabel: { color: currentTokens.textMuted, fontSize: 10, rotate: 25 },
      },
      yAxis: {
        type: 'value',
        axisLine: { lineStyle: { color: currentTokens.border } },
        splitLine: { lineStyle: { color: currentTokens.border, type: 'dashed' } },
        axisLabel: {
          color: currentTokens.textMuted,
          fontSize: 10,
          formatter: (v: number) => `₹${(v / 100000).toFixed(1)}L`,
        },
      },
      series: [
        {
          name: 'Actual Portfolio',
          type: 'line',
          data: portEquities,
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 2.5, color: currentTokens.primary },
          itemStyle: { color: currentTokens.primary },
        },
        {
          name: 'Nifty 50 Buy & Hold',
          type: 'line',
          data: niftyEquities,
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 2, color: currentTokens.textSubtle, type: 'dashed' },
          itemStyle: { color: currentTokens.textSubtle },
        },
        {
          name: 'First Buys Left Alone',
          type: 'line',
          data: firstBuysEquities,
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 2, color: chartPalette[5] },
          itemStyle: { color: chartPalette[5] },
        },
        {
          name: 'Cash Only',
          type: 'line',
          data: cashEquities,
          showSymbol: false,
          lineStyle: { width: 1.5, color: currentTokens.border, type: 'dotted' },
          itemStyle: { color: currentTokens.border },
        },
      ],
    };

    chart.setOption(option);

    const handleResize = () => chart.resize();
    window.addEventListener('resize', handleResize);
    return () => {
      window.removeEventListener('resize', handleResize);
    };
  }, [attribution, showTableView, currentTokens]);

  if (isLoading) {
    return (
      <div className="p-8 rounded-lg bg-surface border border-border text-center text-xs text-text-muted animate-pulse">
        Calculating deterministic return attribution and multi-baseline trajectories...
      </div>
    );
  }

  if (!attribution) {
    return (
      <div className="p-8 rounded-lg bg-surface border border-border text-center text-xs text-text-muted">
        No return attribution data available. Submit simulated orders to view detailed return decomposition.
      </div>
    );
  }

  // Portfolio-level beta is not offered; the panel works per stock only.
  const moveItems = attribution.move_vs_market.filter((m) => !m.is_portfolio);
  const activeMoveSplit = moveItems.find((m) => m.symbol === selectedSymbol) || moveItems[0];
  const totalReturn = Number(attribution.total_return_pct.value ?? 0);
  const feeDrag = Number(attribution.fee_drag_pct.value ?? 0);
  const sumContributions = attribution.contributions.reduce(
    (acc, c) => acc + Number(c.contribution_pct.value ?? 0),
    0,
  );
  const reconcileDiff = Number(attribution.reconciliation_diff_pct.value ?? 0);

  return (
    <div className="space-y-6">
      {/* 1. Overview & Reconciliation Summary Card */}
      <div className="bg-surface border border-border rounded-lg p-5 shadow-sm space-y-4">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 border-b border-border pb-4">
          <div>
            <div className="flex items-center space-x-2">
              <Compass className="w-5 h-5 text-primary" />
              <h3 className="text-sm font-semibold text-text">Understand Your Return</h3>
              <button
                onClick={() => onOpenExplain('return', 'Return')}
                className="text-text-muted hover:text-text transition-colors"
                title="Explain return concept"
                aria-label="Explain return concept"
              >
                <HelpCircle className="w-3.5 h-3.5" />
              </button>
            </div>
            <p className="text-xs text-text-muted mt-1">
              Deconstructs where your portfolio&apos;s return came from over the evaluation window ({attribution.window_from} to {attribution.window_to}).
            </p>
          </div>

          <div className="flex items-center space-x-3 text-xs">
            <div className="px-3 py-1.5 rounded bg-surface-raised border border-border flex items-center space-x-2">
              <CheckCircle className="w-3.5 h-3.5 text-primary" />
              <span className="font-mono text-[13px] text-text">
                Reconciliation: {Math.abs(reconcileDiff) <= 0.01 ? 'Reconciled to 0.00%' : `${reconcileDiff.toFixed(2)}% diff`}
              </span>
            </div>
          </div>
        </div>

        {/* Headline Metrics Grid */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="p-4 rounded-lg bg-surface-raised border border-border">
            <span className="text-[13px] font-mono uppercase text-text-subtle">Total Portfolio Return</span>
            <div className={`text-xl font-bold font-mono mt-1 ${totalReturn >= 0 ? 'text-primary' : 'text-danger'}`}>
              {totalReturn >= 0 ? `+${totalReturn.toFixed(2)}%` : `${totalReturn.toFixed(2)}%`}
            </div>
            <span className="text-[13px] text-text-muted mt-1 block">
              Cumulative mark-to-market performance
            </span>
          </div>

          <div className="p-4 rounded-lg bg-surface-raised border border-border">
            <div className="flex items-center justify-between">
              <span className="text-[13px] font-mono uppercase text-text-subtle">Trading Friction Costs</span>
              <button
                onClick={() => onOpenExplain('transaction-costs', 'Transaction Costs')}
                className="text-text-muted hover:text-text"
                title="Explain trading costs"
              >
                <HelpCircle className="w-3 h-3" />
              </button>
            </div>
            <div className="text-xl font-bold font-mono mt-1 text-text">
              -{feeDrag.toFixed(2)}%
            </div>
            <span className="text-[13px] text-text-muted mt-1 block">
              Total transaction fees as % of starting capital
            </span>
          </div>

          <div className="p-4 rounded-lg bg-surface-raised border border-border">
            <div className="flex items-center justify-between">
              <span className="text-[13px] font-mono uppercase text-text-subtle">Active Stock Contributions</span>
              <button
                onClick={() => onOpenExplain('contribution', 'Return Contribution')}
                className="text-text-muted hover:text-text"
                title="Explain return contribution"
              >
                <HelpCircle className="w-3 h-3" />
              </button>
            </div>
            <div className="text-xl font-bold font-mono mt-1 text-text">
              {attribution.contributions.length} Holdings
            </div>
            <span className="text-[13px] text-text-muted mt-1 block">
              Sum of stock contributions: {sumContributions.toFixed(2)} pts
            </span>
          </div>
        </div>
      </div>

      {/* 2. Contribution by Holding (Ranked Horizontal Bars) */}
      <div className="bg-surface border border-border rounded-lg p-5 shadow-sm space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center space-x-2">
            <TrendingUp className="w-4 h-4 text-primary" />
            <h4 className="text-xs font-semibold uppercase tracking-wider text-text">
              Contribution by Holding
            </h4>
            <button
              onClick={() => onOpenExplain('contribution', 'Return Contribution')}
              className="text-text-muted hover:text-text transition-colors"
              title="Explain contribution calculation"
            >
              <HelpCircle className="w-3.5 h-3.5" />
            </button>
          </div>
          <span className="text-[13px] text-text-muted">
            Daily start-of-day weight &times; stock daily return
          </span>
        </div>

        {attribution.contributions.length === 0 ? (
          <div className="p-6 text-center text-xs text-text-muted bg-surface-raised rounded-lg border border-border">
            No stock contributions recorded yet. Cash contributed 0.00 points.
          </div>
        ) : (
          <div className="space-y-3">
            {attribution.contributions.map((c) => {
              const cVal = Number(c.contribution_pct.value ?? 0);
              const maxAbs = Math.max(...attribution.contributions.map((item) => Math.abs(Number(item.contribution_pct.value ?? 0))), 1);
              const barWidthPct = Math.min(100, Math.round((Math.abs(cVal) / maxAbs) * 100));
              const isPos = cVal >= 0;

              return (
                <div key={c.symbol} className="p-3.5 rounded-lg bg-surface-raised border border-border space-y-2">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 text-xs">
                    <div className="flex items-center space-x-2">
                      <span className="font-semibold text-text font-mono">{c.symbol}</span>
                      {c.company_name && (
                        <span className="text-text-muted text-[13px]">({c.company_name})</span>
                      )}
                    </div>
                    <div className="flex items-center space-x-4 text-[13px]">
                      <span className="text-text-muted">
                        Avg Weight: <strong className="text-text font-mono">{Number(c.avg_weight_pct.value ?? 0).toFixed(1)}%</strong>
                      </span>
                      <span className="text-text-muted">
                        Stock Return: <strong className="text-text font-mono">{Number(c.stock_return_pct.value ?? 0).toFixed(1)}%</strong>
                      </span>
                      <span className={`font-mono font-bold text-xs ${isPos ? 'text-primary' : 'text-danger'}`}>
                        {isPos ? `+${cVal.toFixed(2)}` : cVal.toFixed(2)} pts
                      </span>
                    </div>
                  </div>

                  {/* Horizontal Bar Visual */}
                  <div className="w-full bg-surface h-2 rounded overflow-hidden">
                    <div
                      className={`h-full rounded transition-all duration-300 ${isPos ? 'bg-primary' : 'bg-danger'}`}
                      style={{ width: `${barWidthPct}%` }}
                    />
                  </div>

                  {/* Plain English Reading */}
                  <p className="text-[13px] text-text-muted italic">
                    {c.plain_reading}
                  </p>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* 3. Move Versus Market (Beta & Idiosyncratic Decomposition) */}
      <div className="bg-surface border border-border rounded-lg p-5 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-border pb-3">
          <div className="flex items-center space-x-2">
            <Scale className="w-4 h-4 text-primary" />
            <h4 className="text-xs font-semibold uppercase tracking-wider text-text">
              Move Versus Market
            </h4>
            <button
              onClick={() => onOpenExplain('beta', 'Market Beta')}
              className="text-text-muted hover:text-text"
              title="Explain market beta"
            >
              <HelpCircle className="w-3.5 h-3.5" />
            </button>
          </div>

          <div className="flex items-center space-x-2 text-xs">
            <span className="text-text-muted text-[13px]">Select Position:</span>
            <select
              value={activeMoveSplit?.symbol ?? ''}
              onChange={(e) => setSelectedSymbol(e.target.value)}
              className="px-2.5 py-1 rounded bg-surface-raised border border-border text-xs text-text font-medium focus:outline-none focus:ring-1 focus:ring-primary"
            >
              {moveItems.map((m) => (
                <option key={m.symbol} value={m.symbol}>
                  {m.symbol}
                </option>
              ))}
            </select>
          </div>
        </div>

        {activeMoveSplit ? (
          <div className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="p-3.5 rounded bg-surface-raised border border-border">
                <span className="text-[13px] uppercase font-mono text-text-subtle">
                  Trailing 250-Day Beta
                </span>
                <div className="text-lg font-bold font-mono mt-1 text-text">
                  {activeMoveSplit.is_available && activeMoveSplit.beta.value !== null
                    ? Number(activeMoveSplit.beta.value).toFixed(2)
                    : 'Not Available'}
                </div>
                <span className="text-[13px] text-text-muted mt-1 block">
                  {activeMoveSplit.is_available
                    ? `Estimated from ${activeMoveSplit.beta_observations} trading days`
                    : activeMoveSplit.unavailable_reason || 'Requires 200 observation pairs'}
                </span>
              </div>

              <div className="p-3.5 rounded bg-surface-raised border border-border">
                <span className="text-[13px] uppercase font-mono text-text-subtle">
                  Market-Explained Move
                </span>
                <div className="text-lg font-bold font-mono mt-1 text-text">
                  {activeMoveSplit.market_explained_pct.value !== null
                    ? `${Number(activeMoveSplit.market_explained_pct.value).toFixed(2)} pts`
                    : '—'}
                </div>
                <span className="text-[13px] text-text-muted mt-1 block">
                  Beta &times; Nifty 50 Return ({Number(activeMoveSplit.benchmark_return_pct.value ?? 0).toFixed(1)}%)
                </span>
              </div>

              <div className="p-3.5 rounded bg-surface-raised border border-border">
                <span className="text-[13px] uppercase font-mono text-text-subtle">
                  Stock-Own Residual Part
                </span>
                <div className="text-lg font-bold font-mono mt-1 text-text">
                  {activeMoveSplit.stock_own_pct.value !== null
                    ? `${Number(activeMoveSplit.stock_own_pct.value).toFixed(2)} pts`
                    : '—'}
                </div>
                <span className="text-[13px] text-text-muted mt-1 block">
                  Move not explained by general market direction
                </span>
              </div>
            </div>

            <div className="p-3 rounded bg-surface-raised border border-border text-xs text-text-muted space-y-1">
              <p className="italic text-text">{activeMoveSplit.plain_reading}</p>
              <p className="text-[13px] text-text-subtle">
                <strong>Educational Notice:</strong> Beta measures how much a stock historically moved for each 1% move in the Nifty 50. It is an empirical estimate, not a cause.
              </p>
            </div>
          </div>
        ) : null}
      </div>

      {/* 4. Portfolio Versus Nifty 50 Benchmark Decomposition */}
      <div className="bg-surface border border-border rounded-lg p-5 shadow-sm space-y-4">
        <div className="flex items-center justify-between border-b border-border pb-3">
          <div className="flex items-center space-x-2">
            <Percent className="w-4 h-4 text-primary" />
            <h4 className="text-xs font-semibold uppercase tracking-wider text-text">
              Portfolio Versus Nifty 50
            </h4>
            <button
              onClick={() => onOpenExplain('benchmark', 'Benchmark Comparison')}
              className="text-text-muted hover:text-text"
              title="Explain benchmark decomposition"
            >
              <HelpCircle className="w-3.5 h-3.5" />
            </button>
          </div>
          <span className="text-xs font-mono font-bold text-text">
            Difference: {Number(attribution.benchmark_decomposition.total_difference_pct.value ?? 0).toFixed(2)} pts
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="p-3.5 rounded-lg bg-surface-raised border border-border">
            <div className="flex items-center justify-between">
              <span className="text-[13px] uppercase font-mono text-text-subtle">Cash Allocation Effect</span>
              <span className="text-[13px] font-semibold px-2 py-0.5 rounded bg-surface border border-border text-text-muted">
                {attribution.benchmark_decomposition.cash_impact_type === 'CASH_DRAG'
                  ? 'Cash Drag'
                  : attribution.benchmark_decomposition.cash_impact_type === 'CASH_CUSHION'
                  ? 'Cash Cushion'
                  : 'Neutral'}
              </span>
            </div>
            <div className="text-lg font-bold font-mono mt-1 text-text">
              {Number(attribution.benchmark_decomposition.cash_impact_pct.value ?? 0).toFixed(2)} pts
            </div>
            <span className="text-[13px] text-text-muted mt-1 block">
              Impact of holding unallocated cash vs market return
            </span>
          </div>

          <div className="p-3.5 rounded-lg bg-surface-raised border border-border">
            <span className="text-[13px] uppercase font-mono text-text-subtle">Trading Friction</span>
            <div className="text-lg font-bold font-mono mt-1 text-text">
              -{Number(attribution.benchmark_decomposition.fee_drag_pct.value ?? 0).toFixed(2)} pts
            </div>
            <span className="text-[13px] text-text-muted mt-1 block">
              Direct drag from execution fees and turnover
            </span>
          </div>

          <div className="p-3.5 rounded-lg bg-surface-raised border border-border">
            <span className="text-[13px] uppercase font-mono text-text-subtle">Stock Choices &amp; Timing</span>
            <div className="text-lg font-bold font-mono mt-1 text-text">
              {Number(attribution.benchmark_decomposition.stock_selection_timing_pct.value ?? 0).toFixed(2)} pts
            </div>
            <span className="text-[13px] text-text-muted mt-1 block">
              Residual effect of specific equity selections and trade entry/exit dates
            </span>
          </div>
        </div>

        <p className="text-xs text-text-muted italic bg-surface-raised p-3 rounded border border-border">
          {attribution.benchmark_decomposition.plain_reading}
        </p>
      </div>

      {/* 5. Reference Baselines ("Your first buys, left alone") */}
      <div className="bg-surface border border-border rounded-lg p-5 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-3">
          <div>
            <div className="flex items-center space-x-2">
              <LineChart className="w-4 h-4 text-primary" />
              <h4 className="text-xs font-semibold uppercase tracking-wider text-text">
                Performance Baselines
              </h4>
              <button
                onClick={() => onOpenExplain('rebalancing', 'Trading Baselines')}
                className="text-text-muted hover:text-text"
                title="Explain baseline comparisons"
              >
                <HelpCircle className="w-3.5 h-3.5" />
              </button>
            </div>
            <p className="text-xs text-text-muted mt-1">
              Isolates the effect of later trading by comparing your portfolio against untouched reference baselines.
            </p>
          </div>

          <button
            onClick={() => setShowTableView(!showTableView)}
            className="flex items-center space-x-1.5 px-3 py-1.5 rounded bg-surface-raised border border-border text-xs text-text font-medium hover:bg-surface transition-colors"
          >
            {showTableView ? <LineChart className="w-3.5 h-3.5" /> : <TableIcon className="w-3.5 h-3.5" />}
            <span>{showTableView ? 'Show Chart' : 'Show Data Table'}</span>
          </button>
        </div>

        {/* Plain reading sentence on later trading effect */}
        <div className="p-3 rounded-lg bg-surface-raised border border-border text-xs text-text font-medium flex items-center space-x-2">
          <Info className="w-4 h-4 text-primary shrink-0" />
          <span>{attribution.baselines.plain_reading}</span>
        </div>

        {showTableView ? (
          <div className="overflow-x-auto border border-border rounded-lg">
            <table className="w-full text-xs text-left">
              <thead className="bg-surface-raised text-[13px] uppercase font-mono text-text-subtle border-b border-border">
                <tr>
                  <th className="py-2.5 px-4 font-semibold">Date</th>
                  <th className="py-2.5 px-4 font-semibold text-right">Actual Portfolio</th>
                  <th className="py-2.5 px-4 font-semibold text-right">Nifty 50 Buy &amp; Hold</th>
                  <th className="py-2.5 px-4 font-semibold text-right">First Buys Untouched</th>
                  <th className="py-2.5 px-4 font-semibold text-right">Cash Baseline</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border font-mono text-[13px]">
                {attribution.baselines.series.map((pt) => (
                  <tr key={pt.date} className="hover:bg-surface-raised/50 transition-colors">
                    <td className="py-2 px-4 text-text">{pt.date}</td>
                    <td className="py-2 px-4 text-right text-text font-semibold">
                      ₹{Number(pt.portfolio_equity).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                    </td>
                    <td className="py-2 px-4 text-right text-text-muted">
                      {pt.nifty_equity !== null
                        ? `₹${Number(pt.nifty_equity).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`
                        : '—'}
                    </td>
                    <td className="py-2 px-4 text-right text-text-muted">
                      {pt.first_buys_equity !== null
                        ? `₹${Number(pt.first_buys_equity).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`
                        : '—'}
                    </td>
                    <td className="py-2 px-4 text-right text-text-subtle">
                      ₹{Number(pt.cash_equity).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div ref={chartRef} className="w-full h-80 min-h-[320px]" />
        )}
      </div>
    </div>
  );
};
