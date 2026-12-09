import React, { useEffect, useRef, useState } from 'react';
import * as echarts from 'echarts';
import {
  Table,
  TrendingUp,
  PieChart,
  Info,
  ChevronDown,
  Check,
  LineChart,
  AreaChart,
  CandlestickChart,
  BarChart2,
} from 'lucide-react';
import {
  ComparedInstrumentHeader,
  ComparePricesResponseData,
  CompareShareholdingResponseData,
} from '../../api/client';
import { useTheme } from '../../design/theme';
import { lightTokens, darkTokens } from '../../design/tokens';

export type ChartDisplayMode = 'line' | 'area' | 'candle' | 'bar';
export type PriceScaleMode = 'percent' | 'actual';

/** Ownership parts in percent; null when the source filing does not state that part. */
interface ShareholdingParts {
  promoter: number | null;
  fii: number | null;
  dii: number | null;
  public: number | null;
}

interface CompareChartsProps {
  instruments: ComparedInstrumentHeader[];
  pricesData: ComparePricesResponseData | null;
  shareholdingData: CompareShareholdingResponseData | null;
  selectedRange: string;
  onRangeChange: (range: string) => void;
}

const toNum = (val: any, fallback = 0): number => {
  if (val === null || val === undefined) return fallback;
  const parsed = typeof val === 'number' ? val : parseFloat(String(val));
  return isNaN(parsed) ? fallback : parsed;
};

export const CompareCharts: React.FC<CompareChartsProps> = ({
  instruments,
  pricesData,
  shareholdingData,
  selectedRange,
  onRangeChange,
}) => {
  const { resolvedTheme } = useTheme();
  const currentTokens = resolvedTheme === 'dark' ? darkTokens : lightTokens;

  const [activeTab, setActiveTab] = useState<'prices' | 'shareholding'>('prices');
  const [showTableView, setShowTableView] = useState(false);
  const [displayMode, setDisplayMode] = useState<ChartDisplayMode>('line');
  const [scaleMode, setScaleMode] = useState<PriceScaleMode>('percent');
  const [isModeDropdownOpen, setIsModeDropdownOpen] = useState(false);

  const priceChartRef = useRef<HTMLDivElement>(null);
  const shareholdingChartRef = useRef<HTMLDivElement>(null);
  const modeDropdownRef = useRef<HTMLDivElement>(null);
  const priceChartInstance = useRef<echarts.ECharts | null>(null);
  const shareholdingChartInstance = useRef<echarts.ECharts | null>(null);

  // Close mode dropdown when clicking outside
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (modeDropdownRef.current && !modeDropdownRef.current.contains(event.target as Node)) {
        setIsModeDropdownOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  // Extract Dates & Series robustly across backend schemas and display modes
  const { dates, seriesData, tablePoints, latestStats } = React.useMemo(() => {
    if (!pricesData) return { dates: [], seriesData: [], tablePoints: [], latestStats: {} };

    // Format A: backend returns { points: [{ trade_date, rebased_prices, pct_return, raw_close, rebased_ohlc, raw_ohlc }] }
    if (Array.isArray(pricesData.points) && pricesData.points.length > 0) {
      const d = pricesData.points.map((p) => p.trade_date);
      const statsMap: Record<string, { pct?: number; price?: number }> = {};

      const s = instruments.map((inst, idx) => {
        const iid = inst.instrument_id;
        const sym = inst.symbol;
        const shortName = (inst.name || inst.symbol || '').split(' ')[0] || inst.symbol;
        const displayName = `${inst.symbol}${shortName ? ` (${shortName})` : ''}`;
        const stockColor = currentTokens.chart.palette[idx % currentTokens.chart.palette.length];

        // Compute percentage return or actual rupee price
        const data = pricesData.points!.map((pt) => {
          if (scaleMode === 'actual') {
            const raw = pt.raw_close?.[iid] ?? pt.raw_close?.[sym];
            if (raw !== undefined && raw !== null) return toNum(raw);
            return toNum(pt.rebased_prices?.[iid] ?? pt.rebased_prices?.[sym], 100);
          }
          // Default: 'percent' (% change from base date, starting at 0.0%)
          if (pt.pct_return && (pt.pct_return[iid] !== undefined || pt.pct_return[sym] !== undefined)) {
            return toNum(pt.pct_return[iid] ?? pt.pct_return[sym]);
          }
          const reb = toNum(pt.rebased_prices?.[iid] ?? pt.rebased_prices?.[sym], 100);
          return parseFloat((reb - 100).toFixed(2));
        });

        // Record latest stat for legend badges
        if (pricesData.points!.length > 0) {
          const lastPt = pricesData.points![pricesData.points!.length - 1];
          const lastPct = lastPt.pct_return?.[iid] ?? lastPt.pct_return?.[sym];
          const lastRaw = lastPt.raw_close?.[iid] ?? lastPt.raw_close?.[sym];
          const computedPct = lastPct !== undefined && lastPct !== null
            ? toNum(lastPct)
            : toNum(lastPt.rebased_prices?.[iid] ?? lastPt.rebased_prices?.[sym], 100) - 100;
          statsMap[iid] = {
            pct: computedPct,
            price: lastRaw !== undefined && lastRaw !== null ? toNum(lastRaw) : undefined,
          };
        }

        if (displayMode === 'area') {
          return {
            name: displayName,
            type: 'line',
            data,
            smooth: true,
            showSymbol: false,
            lineStyle: { width: 2.2, color: stockColor },
            itemStyle: { color: stockColor },
            // Flat fill, no gradient (docs/UI_THEME_SPEC.md 2.2)
            areaStyle: { opacity: 0.08, color: stockColor },
          };
        }

        if (displayMode === 'bar') {
          return {
            name: displayName,
            type: 'bar',
            data,
            barMaxWidth: 14,
            itemStyle: {
              color: stockColor,
              borderRadius: [2, 2, 0, 0],
            },
          };
        }

        if (displayMode === 'candle') {
          const candleData = pricesData.points!.map((pt) => {
            if (scaleMode === 'actual' && pt.raw_ohlc && (pt.raw_ohlc[iid] || pt.raw_ohlc[sym])) {
              const o = pt.raw_ohlc[iid] ?? pt.raw_ohlc[sym]!;
              return [toNum(o[0]), toNum(o[1]), toNum(o[2]), toNum(o[3])];
            }
            const ohlc = pt.rebased_ohlc?.[iid] ?? pt.rebased_ohlc?.[sym];
            if (Array.isArray(ohlc) && ohlc.length === 4) {
              if (scaleMode === 'percent') {
                return [
                  toNum(ohlc[0]) - 100,
                  toNum(ohlc[1]) - 100,
                  toNum(ohlc[2]) - 100,
                  toNum(ohlc[3]) - 100,
                ];
              }
              return [toNum(ohlc[0]), toNum(ohlc[1]), toNum(ohlc[2]), toNum(ohlc[3])];
            }
            const val = data[0] ?? 0;
            return [val, val, val, val];
          });

          return {
            name: displayName,
            type: 'candlestick',
            data: candleData,
            itemStyle: {
              color: currentTokens.chart.candle?.up ?? stockColor,
              color0: currentTokens.chart.candle?.down ?? stockColor,
              borderColor: currentTokens.chart.candle?.up ?? stockColor,
              borderColor0: currentTokens.chart.candle?.down ?? stockColor,
            },
          };
        }

        // Default 'line' mode
        return {
          name: displayName,
          type: 'line',
          data,
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 2.2, color: stockColor },
          itemStyle: { color: stockColor },
        };
      });

      const tbl = pricesData.points.slice(-15).map((pt) => ({
        date: pt.trade_date,
        values: instruments.reduce((acc, inst) => {
          const iid = inst.instrument_id;
          const sym = inst.symbol;
          const pct = pt.pct_return?.[iid] ?? pt.pct_return?.[sym];
          const raw = pt.raw_close?.[iid] ?? pt.raw_close?.[sym];
          const computedPct = pct !== undefined && pct !== null
            ? toNum(pct)
            : toNum(pt.rebased_prices?.[iid] ?? pt.rebased_prices?.[sym], 100) - 100;
          acc[iid] = {
            pct: computedPct,
            price: raw !== undefined && raw !== null ? toNum(raw) : undefined,
          };
          return acc;
        }, {} as Record<string, { pct: number; price?: number }>),
      }));

      return { dates: d, seriesData: s, tablePoints: tbl, latestStats: statsMap };
    }

    // Format B: { series: { SYMBOL: [{ date, rebased_price }] } }
    if (pricesData.series && typeof pricesData.series === 'object') {
      const keys = Object.keys(pricesData.series);
      const d = keys.length > 0 ? (pricesData.series[keys[0]] || []).map((p) => p.date) : [];
      const statsMap: Record<string, { pct?: number; price?: number }> = {};

      const s = instruments.map((inst, idx) => {
        const pts = pricesData.series![inst.symbol] || [];
        const shortName = (inst.name || inst.symbol || '').split(' ')[0] || inst.symbol;
        const displayName = `${inst.symbol}${shortName ? ` (${shortName})` : ''}`;
        const stockColor = currentTokens.chart.palette[idx % currentTokens.chart.palette.length];
        const data = pts.map((p) => {
          const val = toNum(p.rebased_price, 100);
          return scaleMode === 'percent' ? val - 100 : val;
        });

        if (pts.length > 0) {
          const lastVal = toNum(pts[pts.length - 1].rebased_price, 100);
          statsMap[inst.instrument_id] = { pct: lastVal - 100 };
        }

        if (displayMode === 'area') {
          return {
            name: displayName,
            type: 'line',
            data,
            smooth: true,
            showSymbol: false,
            lineStyle: { width: 2.2, color: stockColor },
            itemStyle: { color: stockColor },
            // Flat fill, no gradient (docs/UI_THEME_SPEC.md 2.2)
            areaStyle: { opacity: 0.08, color: stockColor },
          };
        }

        if (displayMode === 'bar') {
          return {
            name: displayName,
            type: 'bar',
            data,
            barMaxWidth: 14,
            itemStyle: {
              color: stockColor,
              borderRadius: [2, 2, 0, 0],
            },
          };
        }

        return {
          name: displayName,
          type: 'line',
          data,
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 2.2, color: stockColor },
          itemStyle: { color: stockColor },
        };
      });

      const firstSym = instruments[0]?.symbol;
      const pts = pricesData.series[firstSym] || [];
      const tbl = pts.slice(-15).map((p, idx) => ({
        date: p.date,
        values: instruments.reduce((acc, inst) => {
          const val = toNum(pricesData.series![inst.symbol]?.[idx]?.rebased_price, 100);
          acc[inst.instrument_id] = { pct: val - 100 };
          return acc;
        }, {} as Record<string, { pct: number; price?: number }>),
      }));

      return { dates: d, seriesData: s, tablePoints: tbl, latestStats: statsMap };
    }

    return { dates: [], seriesData: [], tablePoints: [], latestStats: {} };
  }, [pricesData, instruments, currentTokens, displayMode, scaleMode]);

  // Extract Shareholding breakdown robustly
  const shareholdingMap = React.useMemo(() => {
    const map = new Map<string, ShareholdingParts>();

    if (!shareholdingData) return map;

    // Only real figures. A part the filing does not report stays null (shown as "—"), never a default.
    const real = (v: unknown): number | null =>
      v === null || v === undefined || isNaN(toNum(v, NaN)) ? null : toNum(v);
    const build = (raw: unknown[]): ShareholdingParts | null => {
      const [promoter, fii, dii, pub] = raw.map(real);
      if ([promoter, fii, dii, pub].every((v) => v === null)) return null;
      return { promoter, fii, dii, public: pub };
    };

    // Format A: { items: [ShareholdingItem] }
    if (Array.isArray(shareholdingData.items)) {
      shareholdingData.items.forEach((item) => {
        const parsed = build([
          item.promoter_pct?.value ?? item.promoter,
          item.fii_pct?.value ?? item.fii,
          item.dii_pct?.value ?? item.dii,
          item.public_pct?.value ?? item.public_holding,
        ]);
        if (!parsed) return;
        map.set(item.instrument_id, parsed);
        map.set(item.symbol, parsed);
      });
      return map;
    }

    // Format B: { instruments: { SYMBOL: ShareholdingItem } }
    if (shareholdingData.instruments && typeof shareholdingData.instruments === 'object') {
      Object.entries(shareholdingData.instruments).forEach(([sym, sh]) => {
        const parsed = build([sh.promoter, sh.fii, sh.dii, sh.public_holding]);
        if (parsed) map.set(sym, parsed);
      });
      return map;
    }

    return map;
  }, [shareholdingData]);

  // Initialize Price Chart
  useEffect(() => {
    if (activeTab !== 'prices' || !priceChartRef.current || dates.length === 0 || showTableView) {
      return;
    }

    if (!priceChartInstance.current) {
      priceChartInstance.current = echarts.init(priceChartRef.current);
    }
    const chart = priceChartInstance.current;

    const option: echarts.EChartsOption = {
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'axis',
        backgroundColor: currentTokens.chart.tooltipBg,
        borderColor: currentTokens.chart.tooltipBorder,
        textStyle: { color: currentTokens.colors.text, fontSize: 11 },
        formatter: (params: any) => {
          if (!Array.isArray(params)) return '';
          const date = params[0]?.axisValue || '';
          const lines = params.map((p: any) => {
            const marker = p.marker || '';
            const name = p.seriesName || '';
            if (p.seriesType === 'candlestick') {
              const val = p.value || [];
              const [o, c, l, h] = Array.isArray(val) && val.length >= 5 ? val.slice(1) : (Array.isArray(val) ? val : [0, 0, 0, 0]);
              const unit = scaleMode === 'percent' ? '%' : '';
              const prefix = scaleMode === 'actual' ? '₹' : '';
              return `<div style="display:flex;justify-content:space-between;gap:12px;margin-top:2px;"><span>${marker} ${name}</span><span style="font-family:monospace;font-size:10px;">O:${prefix}${toNum(o).toFixed(1)}${unit} C:${prefix}${toNum(c).toFixed(1)}${unit} H:${prefix}${toNum(h).toFixed(1)}${unit} L:${prefix}${toNum(l).toFixed(1)}${unit}</span></div>`;
            }
            const val = toNum(p.value);
            if (scaleMode === 'percent') {
              const sign = val >= 0 ? '+' : '';
              return `<div style="display:flex;justify-content:space-between;gap:12px;margin-top:2px;"><span>${marker} ${name}</span><b style="font-family:monospace;">${sign}${val.toFixed(2)}%</b></div>`;
            }
            return `<div style="display:flex;justify-content:space-between;gap:12px;margin-top:2px;"><span>${marker} ${name}</span><b style="font-family:monospace;">₹${val.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</b></div>`;
          });
          return `<b>${date}</b><div style="margin-top:4px;">${lines.join('')}</div>`;
        },
      },
      legend: {
        bottom: 0,
        textStyle: { color: currentTokens.chart.textColor, fontSize: 11 },
      },
      grid: {
        top: 20,
        left: 55,
        right: 20,
        bottom: 45,
      },
      xAxis: {
        type: 'category',
        data: dates,
        axisLine: { lineStyle: { color: currentTokens.chart.splitLine } },
        axisLabel: { color: currentTokens.chart.textColor, fontSize: 10 },
      },
      yAxis: {
        type: 'value',
        scale: true,
        splitLine: { lineStyle: { color: currentTokens.chart.splitLine, type: 'dashed' } },
        axisLabel: {
          color: currentTokens.chart.textColor,
          fontSize: 10,
          formatter: (val: number) => {
            if (scaleMode === 'percent') {
              return `${val >= 0 ? '+' : ''}${val.toFixed(0)}%`;
            }
            return `₹${val >= 1000 ? `${(val / 1000).toFixed(1)}k` : val.toFixed(0)}`;
          },
        },
      },
      series: seriesData as any,
    };

    chart.setOption(option, true);

    const handleResize = () => chart.resize();
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, [dates, seriesData, activeTab, showTableView, currentTokens, scaleMode]);

  // Initialize Shareholding Chart
  useEffect(() => {
    if (
      activeTab !== 'shareholding' ||
      !shareholdingChartRef.current ||
      instruments.length === 0 ||
      showTableView
    ) {
      return;
    }

    if (!shareholdingChartInstance.current) {
      shareholdingChartInstance.current = echarts.init(shareholdingChartRef.current);
    }
    const chart = shareholdingChartInstance.current;

    // Companies with no reported figure are left off the chart rather than drawn with made-up values.
    const shown = instruments.filter(
      (inst) => shareholdingMap.get(inst.instrument_id) || shareholdingMap.get(inst.symbol),
    );
    const names = shown.map((i) => i.symbol);
    const promoterData: (number | null)[] = [];
    const fiiData: (number | null)[] = [];
    const diiData: (number | null)[] = [];
    const publicData: (number | null)[] = [];

    shown.forEach((inst) => {
      const sh = (shareholdingMap.get(inst.instrument_id) || shareholdingMap.get(inst.symbol))!;
      promoterData.push(sh.promoter);
      fiiData.push(sh.fii);
      diiData.push(sh.dii);
      publicData.push(sh.public);
    });
    // Parts that no selected company reports are not drawn at all
    const hasAny = (d: (number | null)[]) => d.some((v) => v !== null);

    const option: echarts.EChartsOption = {
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        backgroundColor: currentTokens.chart.tooltipBg,
        borderColor: currentTokens.chart.tooltipBorder,
        textStyle: { color: currentTokens.colors.text, fontSize: 11 },
        valueFormatter: (val: any) =>
          val === null || val === undefined || val === '-' ? 'not reported' : `${toNum(val).toFixed(2)}%`,
      },
      legend: {
        bottom: 0,
        textStyle: { color: currentTokens.chart.textColor, fontSize: 11 },
      },
      grid: {
        top: 20,
        left: 45,
        right: 20,
        bottom: 45,
      },
      xAxis: {
        type: 'category',
        data: names,
        axisLine: { lineStyle: { color: currentTokens.chart.splitLine } },
        axisLabel: { color: currentTokens.chart.textColor, fontSize: 10 },
      },
      yAxis: {
        type: 'value',
        max: 100,
        splitLine: { lineStyle: { color: currentTokens.chart.splitLine, type: 'dashed' } },
        axisLabel: {
          color: currentTokens.chart.textColor,
          fontSize: 10,
          formatter: '{value}%',
        },
      },
      // Side-by-side bars, not stacked: filings often report only some parts, so a stack would not total 100%
      series: (
        [
          { name: 'Promoter', data: promoterData, color: currentTokens.chart.palette[0] },
          { name: 'FII', data: fiiData, color: currentTokens.chart.palette[1] },
          { name: 'DII', data: diiData, color: currentTokens.chart.palette[3] },
          { name: 'Public', data: publicData, color: currentTokens.chart.palette[4] },
        ]
          .filter((s) => hasAny(s.data))
          .map((s) => ({ ...s, type: 'bar', barMaxWidth: 28 }))
      ) as any,
    };

    chart.setOption(option, true);

    const handleResize = () => chart.resize();
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, [shareholdingMap, instruments, activeTab, showTableView, currentTokens]);

  const ranges = ['1M', '6M', '1Y', '3Y', '5Y'];

  return (
    <div className="w-full bg-surface border border-border rounded-lg shadow-sm overflow-hidden flex flex-col p-4 space-y-4">
      {/* Chart Top Bar Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
        {/* Chart View Toggle (Prices vs Shareholding) */}
        <div className="flex items-center space-x-1 bg-surface-raised p-1 rounded border border-border">
          <button
            onClick={() => setActiveTab('prices')}
            className={`px-3 py-1 rounded text-xs font-medium flex items-center space-x-1.5 transition-colors ${
              activeTab === 'prices'
                ? 'bg-primary text-primary-contrast shadow-sm'
                : 'text-text-muted hover:text-text'
            }`}
          >
            <TrendingUp className="w-3.5 h-3.5" />
            <span>Price Performance &amp; Trends</span>
          </button>
          <button
            onClick={() => setActiveTab('shareholding')}
            className={`px-3 py-1 rounded text-xs font-medium flex items-center space-x-1.5 transition-colors ${
              activeTab === 'shareholding'
                ? 'bg-primary text-primary-contrast shadow-sm'
                : 'text-text-muted hover:text-text'
            }`}
          >
            <PieChart className="w-3.5 h-3.5" />
            <span>Shareholding Distribution</span>
          </button>
        </div>

        {/* Right Actions: Scale Toggle (% vs ₹), Chart Mode Dropdown, Range Selector & Table Toggle */}
        <div className="flex flex-wrap items-center gap-2">
          {activeTab === 'prices' && (
            <>
              {/* Scale Mode Toggle: % Return (Google Finance style) vs Actual INR (₹) */}
              <div className="flex items-center space-x-0.5 bg-surface-raised p-0.5 rounded border border-border">
                <button
                  type="button"
                  onClick={() => setScaleMode('percent')}
                  className={`px-2 py-0.5 rounded text-[13px] font-medium transition-colors ${
                    scaleMode === 'percent'
                      ? 'bg-primary text-primary-contrast shadow-xs font-semibold'
                      : 'text-text-muted hover:text-text'
                  }`}
                  title="Percentage performance starting from 0.0%"
                >
                  % Return
                </button>
                <button
                  type="button"
                  onClick={() => setScaleMode('actual')}
                  className={`px-2 py-0.5 rounded text-[13px] font-medium transition-colors ${
                    scaleMode === 'actual'
                      ? 'bg-primary text-primary-contrast shadow-xs font-semibold'
                      : 'text-text-muted hover:text-text'
                  }`}
                  title="Actual stock price in Indian Rupees (₹)"
                >
                  Price (₹)
                </button>
              </div>

              {/* Chart Mode Dropdown (Line, Area, Candle, Bar) */}
              <div className="relative" ref={modeDropdownRef}>
                <button
                  type="button"
                  onClick={() => setIsModeDropdownOpen((v) => !v)}
                  className="px-2.5 py-1 rounded text-xs font-medium flex items-center space-x-1.5 bg-surface-raised border border-border text-text hover:bg-surface-raised/80 transition-colors shadow-xs"
                  aria-label="Select chart visualization type"
                >
                  {displayMode === 'line' && <LineChart className="w-3.5 h-3.5 text-primary" />}
                  {displayMode === 'area' && <AreaChart className="w-3.5 h-3.5 text-primary" />}
                  {displayMode === 'candle' && <CandlestickChart className="w-3.5 h-3.5 text-primary" />}
                  {displayMode === 'bar' && <BarChart2 className="w-3.5 h-3.5 text-primary" />}
                  <span className="capitalize">{displayMode}</span>
                  <ChevronDown
                    className={`w-3 h-3 text-text-muted transition-transform duration-200 ${
                      isModeDropdownOpen ? 'rotate-180' : ''
                    }`}
                  />
                </button>

                {isModeDropdownOpen && (
                  <div className="absolute right-0 mt-1.5 w-36 bg-surface border border-border rounded-lg shadow-xl py-1 z-30 divide-y divide-border/40">
                    <div className="py-0.5">
                      <button
                        type="button"
                        onClick={() => {
                          setDisplayMode('line');
                          setIsModeDropdownOpen(false);
                        }}
                        className={`w-full px-3 py-2 text-xs text-left flex items-center justify-between hover:bg-surface-raised transition-colors ${
                          displayMode === 'line' ? 'text-primary font-medium' : 'text-text'
                        }`}
                      >
                        <span className="flex items-center space-x-2.5">
                          {displayMode === 'line' ? (
                            <Check className="w-4 h-4 text-primary shrink-0" />
                          ) : (
                            <LineChart className="w-4 h-4 text-text-muted shrink-0" />
                          )}
                          <span>Line</span>
                        </span>
                      </button>

                      <button
                        type="button"
                        onClick={() => {
                          setDisplayMode('area');
                          setIsModeDropdownOpen(false);
                        }}
                        className={`w-full px-3 py-2 text-xs text-left flex items-center justify-between hover:bg-surface-raised transition-colors ${
                          displayMode === 'area' ? 'text-primary font-medium' : 'text-text'
                        }`}
                      >
                        <span className="flex items-center space-x-2.5">
                          {displayMode === 'area' ? (
                            <Check className="w-4 h-4 text-primary shrink-0" />
                          ) : (
                            <AreaChart className="w-4 h-4 text-text-muted shrink-0" />
                          )}
                          <span>Area</span>
                        </span>
                      </button>

                      <button
                        type="button"
                        onClick={() => {
                          setDisplayMode('candle');
                          setIsModeDropdownOpen(false);
                        }}
                        className={`w-full px-3 py-2 text-xs text-left flex items-center justify-between hover:bg-surface-raised transition-colors ${
                          displayMode === 'candle' ? 'text-primary font-medium' : 'text-text'
                        }`}
                      >
                        <span className="flex items-center space-x-2.5">
                          {displayMode === 'candle' ? (
                            <Check className="w-4 h-4 text-primary shrink-0" />
                          ) : (
                            <CandlestickChart className="w-4 h-4 text-text-muted shrink-0" />
                          )}
                          <span>Candle</span>
                        </span>
                      </button>

                      <button
                        type="button"
                        onClick={() => {
                          setDisplayMode('bar');
                          setIsModeDropdownOpen(false);
                        }}
                        className={`w-full px-3 py-2 text-xs text-left flex items-center justify-between hover:bg-surface-raised transition-colors ${
                          displayMode === 'bar' ? 'text-primary font-medium' : 'text-text'
                        }`}
                      >
                        <span className="flex items-center space-x-2.5">
                          {displayMode === 'bar' ? (
                            <Check className="w-4 h-4 text-primary shrink-0" />
                          ) : (
                            <BarChart2 className="w-4 h-4 text-text-muted shrink-0" />
                          )}
                          <span>Bar</span>
                        </span>
                      </button>
                    </div>
                  </div>
                )}
              </div>

              {/* Range Selector */}
              <div className="flex items-center space-x-1 bg-surface-raised p-0.5 rounded border border-border">
                {ranges.map((r) => (
                  <button
                    key={r}
                    onClick={() => onRangeChange(r)}
                    className={`px-2 py-0.5 rounded text-[13px] font-mono font-medium transition-colors ${
                      selectedRange === r
                        ? 'bg-primary text-primary-contrast'
                        : 'text-text-muted hover:text-text'
                    }`}
                  >
                    {r}
                  </button>
                ))}
              </div>
            </>
          )}

          {/* Accessibility Table Toggle */}
          <button
            onClick={() => setShowTableView(!showTableView)}
            className={`px-2.5 py-1 rounded border text-xs font-medium flex items-center space-x-1.5 transition-colors ${
              showTableView
                ? 'bg-primary-soft text-primary border-primary/30'
                : 'border-border text-text-muted hover:bg-surface-raised'
            }`}
            title="Toggle tabular representation for accessibility"
          >
            <Table className="w-3.5 h-3.5" />
            <span>{showTableView ? 'Chart View' : 'Table View'}</span>
          </button>
        </div>
      </div>

      {/* Distinct Stock Legend Badges with % Return and Price */}
      {activeTab === 'prices' && instruments.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 pt-0.5 pb-1">
          {instruments.map((inst, idx) => {
            const stockColor = currentTokens.chart.palette[idx % currentTokens.chart.palette.length];
            const stat = latestStats[inst.instrument_id];
            const pct = stat?.pct;
            const price = stat?.price;
            return (
              <div
                key={inst.instrument_id}
                className="flex items-center space-x-1.5 px-2.5 py-0.5 rounded-full bg-surface-raised border border-border text-xs font-mono shadow-xs"
              >
                <span
                  className="w-2.5 h-2.5 rounded-full inline-block shrink-0 shadow-xs"
                  style={{ backgroundColor: stockColor }}
                />
                <span className="font-semibold text-text">{inst.symbol}</span>
                {pct !== undefined && (
                  <span className={`text-[13px] font-bold ${pct >= 0 ? 'text-success' : 'text-danger'}`}>
                    {pct >= 0 ? '+' : ''}{pct.toFixed(2)}%
                  </span>
                )}
                {price !== undefined && (
                  <span className="text-text-muted text-[13px]">
                    (₹{price.toFixed(1)})
                  </span>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Notes / Contextual Caveat Banner */}
      {pricesData?.notes && pricesData.notes.length > 0 && activeTab === 'prices' && (
        <div className="bg-warning-soft border border-warning/30 rounded p-2.5 text-xs text-warning flex items-start space-x-2">
          <Info className="w-4 h-4 mt-0.5 shrink-0 text-warning" />
          <div className="space-y-1">
            {pricesData.notes.map((note, idx) => (
              <p key={idx}>{note}</p>
            ))}
          </div>
        </div>
      )}

      {/* Main Chart or Table View */}
      {activeTab === 'shareholding' && shareholdingMap.size === 0 ? (
        <div
          data-testid="shareholding-not-available"
          className="p-4 rounded border border-dashed border-border bg-surface-raised text-xs text-text-muted space-y-1"
        >
          <div className="font-semibold text-text">Shareholding: not available yet</div>
          <p className="leading-relaxed">
            {shareholdingData?.notice ||
              "No verified shareholding source is connected yet. It will come from each company's annual report."}
          </p>
        </div>
      ) : showTableView ? (
        <div className="overflow-x-auto text-xs py-2">
          {activeTab === 'prices' && (
            <table className="w-full border-collapse border border-border text-left">
              <thead>
                <tr className="bg-surface-raised border-b border-border">
                  <th className="p-2 border-r border-border font-medium">Date</th>
                  {instruments.map((inst) => (
                    <th key={inst.instrument_id} className="p-2 border-r border-border text-right font-medium">
                      {inst.symbol} ({scaleMode === 'percent' ? '% Return' : '₹ Price'})
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {tablePoints.map((pt) => (
                  <tr key={pt.date} className="hover:bg-surface-raised font-mono">
                    <td className="p-2 border-r border-border text-text-muted">{pt.date}</td>
                    {instruments.map((inst) => {
                      const v = pt.values[inst.instrument_id];
                      if (!v) return <td key={inst.instrument_id} className="p-2 border-r border-border text-right">—</td>;
                      if (scaleMode === 'percent') {
                        return (
                          <td
                            key={inst.instrument_id}
                            className={`p-2 border-r border-border text-right font-semibold ${
                              v.pct >= 0 ? 'text-success' : 'text-danger'
                            }`}
                          >
                            {v.pct >= 0 ? '+' : ''}{v.pct.toFixed(2)}%
                          </td>
                        );
                      }
                      return (
                        <td key={inst.instrument_id} className="p-2 border-r border-border text-right">
                          {v.price !== undefined ? `₹${v.price.toFixed(2)}` : '—'}
                        </td>
                      );
                    })}
                  </tr>
                ))}
                {tablePoints.length === 0 && (
                  <tr>
                    <td colSpan={instruments.length + 1} className="p-4 text-center text-text-muted">
                      No price points available for tabular display.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          )}

          {activeTab === 'shareholding' && (
            <table className="w-full border-collapse border border-border text-left">
              <thead>
                <tr className="bg-surface-raised border-b border-border">
                  <th className="p-2 border-r border-border font-medium">Instrument</th>
                  <th className="p-2 border-r border-border text-right font-medium">Promoter %</th>
                  <th className="p-2 border-r border-border text-right font-medium">FII %</th>
                  <th className="p-2 border-r border-border text-right font-medium">DII %</th>
                  <th className="p-2 border-r border-border text-right font-medium">Public %</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border font-mono">
                {instruments.map((inst) => {
                  const sh = shareholdingMap.get(inst.instrument_id) || shareholdingMap.get(inst.symbol);
                  const pct = (v: number | null | undefined) => (v === null || v === undefined ? '—' : `${v.toFixed(2)}%`);
                  return (
                    <tr key={inst.instrument_id} className="hover:bg-surface-raised">
                      <td className="p-2 border-r border-border font-sans font-medium text-text">{inst.symbol}</td>
                      <td className="p-2 border-r border-border text-right">{pct(sh?.promoter)}</td>
                      <td className="p-2 border-r border-border text-right">{pct(sh?.fii)}</td>
                      <td className="p-2 border-r border-border text-right">{pct(sh?.dii)}</td>
                      <td className="p-2 border-r border-border text-right">{pct(sh?.public)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      ) : (
        <div className="relative w-full h-72">
          {activeTab === 'prices' ? (
            <div ref={priceChartRef} className="w-full h-full" />
          ) : (
            <div ref={shareholdingChartRef} className="w-full h-full" />
          )}
        </div>
      )}

      {/* Chart Footer Notice */}
      <div className="flex flex-wrap items-center justify-between text-[13px] text-text-subtle border-t border-border pt-2 gap-2">
        <div>
          {activeTab === 'prices' ? (
            <span>
              {scaleMode === 'percent'
                ? `Percentage return measured from base date (${pricesData?.base_date || 'N/A'}).`
                : `Closing prices in Indian Rupees (INR).`}{' '}
              Source: <strong className="text-text">{pricesData?.source || pricesData?.source_name || 'Yahoo Finance (NSE Adjusted EOD)'}</strong>
              {pricesData?.trading_days ? ` · ${pricesData.trading_days} common trading sessions` : ''}
            </span>
          ) : (
            <span>
              Shareholding as stated in each company's latest annual report (FY2026). Parts a report does not
              state are shown as "—"
              {(() => {
                const none = instruments
                  .filter((i) => !shareholdingMap.get(i.instrument_id) && !shareholdingMap.get(i.symbol))
                  .map((i) => i.symbol);
                return none.length > 0 && shareholdingMap.size > 0 ? `; not available yet for ${none.join(', ')}.` : '.';
              })()}
            </span>
          )}
        </div>
        <div className="font-mono">
          {pricesData?.end_date ? `Latest Date: ${pricesData.end_date}` : (pricesData?.as_of ? `As of: ${new Date(pricesData.as_of).toLocaleDateString()}` : 'Real-time Feed')}
        </div>
      </div>
    </div>
  );
};
