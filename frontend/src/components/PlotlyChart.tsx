import { useEffect, useRef, useState } from 'react';
import type { Config, Data, Layout } from 'plotly.js';
import { getThemeTokens, type ForecastrThemeTokens } from '../styles/themeTokens';

type PlotlyModule = typeof import('plotly.js-dist-min');

let plotlyPromise: Promise<PlotlyModule> | null = null;

function loadPlotly(): Promise<PlotlyModule> {
  if (!plotlyPromise) {
    plotlyPromise = import('plotly.js-dist-min').then((mod) => {
      const candidate = (mod as unknown as { default?: PlotlyModule }).default ?? mod;
      return candidate;
    });
  }
  return plotlyPromise;
}

interface PlotlyChartProps {
  data: Data[];
  layout?: Partial<Layout>;
  config?: Partial<Config>;
  height?: number;
}

const CHART_FONT_FAMILY = 'Arial, Helvetica, sans-serif';

function wrapChartTitle(rawText: string, maxChars: number): { text: string; lines: number } {
  if (!rawText) return { text: '', lines: 0 };
  if (rawText.includes('<br>')) {
    return { text: rawText, lines: rawText.split('<br>').length };
  }
  if (rawText.length <= maxChars) {
    return { text: rawText, lines: 1 };
  }
  const midDotIdx = rawText.indexOf(' · ');
  if (midDotIdx > 4 && midDotIdx < rawText.length - 4) {
    const first = rawText.slice(0, midDotIdx).trim();
    const second = rawText.slice(midDotIdx + 3).trim();
    if (first.length <= maxChars && second.length <= maxChars) {
      return { text: `${first}<br>${second}`, lines: 2 };
    }
  }
  const words = rawText.split(/\s+/);
  let line1 = '';
  let splitIdx = words.length;
  for (let i = 0; i < words.length; i += 1) {
    const next = line1 ? `${line1} ${words[i]}` : words[i];
    if (next.length <= maxChars || i === 0) {
      line1 = next;
    } else {
      splitIdx = i;
      break;
    }
  }
  if (splitIdx < words.length) {
    const line2 = words.slice(splitIdx).join(' ');
    return { text: `${line1}<br>${line2}`, lines: 2 };
  }
  return { text: rawText, lines: 1 };
}

function styleHoverLayer(el: HTMLElement, tokens: ForecastrThemeTokens): void {
  const hoverLayer = el.querySelector<SVGGElement>('g.hoverlayer');
  if (!hoverLayer) return;

  hoverLayer.querySelectorAll<SVGRectElement>('rect.bg').forEach((bg) => {
    bg.setAttribute('rx', '6');
    bg.setAttribute('ry', '6');
    bg.setAttribute('stroke', tokens.borderStrong);
    bg.setAttribute('stroke-width', '1');
    bg.setAttribute('fill', tokens.bgSurface);
  });

  hoverLayer.querySelectorAll<SVGTextElement>('g.legend > text').forEach((headerText) => {
    headerText.style.fill = tokens.textPrimary;
    headerText.style.fontWeight = '700';
  });
}

function fixHorizontalLegendLayout(el: HTMLElement): void {
  const legend = el.querySelector<SVGGElement>('g.legend');
  if (!legend) return;

  const traceNodes = Array.from(legend.querySelectorAll<SVGGElement>('g.traces'));
  if (traceNodes.length === 0) return;

  const parseTranslate = (node: SVGGElement): [number, number] => {
    const t = node.getAttribute('transform') || '';
    const m = /translate\(\s*([-\d.]+)(?:[\s,]+([-\d.]+))?\s*\)/.exec(t);
    return m ? [parseFloat(m[1]) || 0, parseFloat(m[2] ?? '0') || 0] : [0, 0];
  };

  interface TraceItem {
    node: SVGGElement;
    x: number;
    y: number;
    visualWidth: number;
  }

  const items: TraceItem[] = traceNodes.map((node) => {
    const [x, y] = parseTranslate(node);
    const textEl = node.querySelector<SVGTextElement>('text.legendtext');
    let visualWidth = 0;
    if (textEl) {
      const textX = parseFloat(textEl.getAttribute('x') || '40') || 40;
      const computedLen =
        typeof textEl.getComputedTextLength === 'function' ? textEl.getComputedTextLength() : 0;
      const bboxLen = textEl.getBoundingClientRect().width;
      visualWidth = textX + Math.max(computedLen, bboxLen);
    }
    return { node, x, y, visualWidth };
  });

  // Sort left-to-right per row so horizontal spacing never overlaps symbols
  items.sort((a, b) => (Math.abs(a.y - b.y) < 8 ? a.x - b.x : a.y - b.y));

  const svgEl = legend.closest('svg');
  const svgWidth = parseFloat(svgEl?.getAttribute('width') || '0') || el.clientWidth || 800;
  const [legendOriginX] = parseTranslate(legend);
  const maxRowWidth = Math.max(240, svgWidth - legendOriginX - 24);
  const firstX = items[0].x;
  const rowStep = 20;

  let prevPlotlyRowY = items[0].y;
  let currentY = items[0].y;
  let nextMinX = firstX;
  let extraRows = 0;
  const placements: Array<{ item: TraceItem; x: number; y: number }> = [];

  for (const item of items) {
    if (Math.abs(item.y - prevPlotlyRowY) >= 8) {
      prevPlotlyRowY = item.y;
      currentY += rowStep;
      nextMinX = firstX;
    }
    let targetX = Math.max(item.x, nextMinX);
    if (targetX > firstX && item.visualWidth > 0 && targetX + item.visualWidth > maxRowWidth) {
      currentY += rowStep;
      extraRows += 1;
      nextMinX = firstX;
      targetX = firstX;
    }
    placements.push({ item, x: targetX, y: currentY });
    if (item.visualWidth > 0) {
      const toggleRect = item.node.querySelector<SVGRectElement>('rect.legendtoggle');
      if (toggleRect) {
        toggleRect.setAttribute('width', String(Math.ceil(item.visualWidth + 8)));
      }
      nextMinX = targetX + item.visualWidth + 16;
    }
  }

  const yShift = extraRows * rowStep;
  let maxRight = 0;
  for (const p of placements) {
    const finalY = p.y - yShift;
    if (Math.abs(p.x - p.item.x) > 0.5 || Math.abs(finalY - p.item.y) > 0.5) {
      p.item.node.setAttribute('transform', `translate(${p.x}, ${finalY})`);
    }
    if (p.item.visualWidth > 0) {
      maxRight = Math.max(maxRight, p.x + p.item.visualWidth + 12);
    }
  }

  if (maxRight > 0) {
    const clipRects = svgEl?.querySelectorAll<SVGRectElement>('defs clipPath[id*="legend"] rect');
    clipRects?.forEach((clipRect) => {
      const currentW = parseFloat(clipRect.getAttribute('width') || '0') || 0;
      if (maxRight > currentW) {
        clipRect.setAttribute('width', String(Math.ceil(maxRight)));
      }
      if (yShift > 0) {
        const currentYAttr = parseFloat(clipRect.getAttribute('y') || '0') || 0;
        const currentHAttr = parseFloat(clipRect.getAttribute('height') || '0') || 0;
        clipRect.setAttribute('y', String(currentYAttr - yShift));
        clipRect.setAttribute('height', String(Math.ceil(currentHAttr + yShift)));
      }
    });
    const bgRect = legend.querySelector<SVGRectElement>('rect.bg');
    if (bgRect) {
      const currentBgW = parseFloat(bgRect.getAttribute('width') || '0') || 0;
      if (maxRight > currentBgW) {
        bgRect.setAttribute('width', String(Math.ceil(maxRight)));
      }
    }
  }
}

export function PlotlyChart({ data, layout, config, height = 380 }: PlotlyChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const plotlyRef = useRef<PlotlyModule | null>(null);
  const [ready, setReady] = useState(() => plotlyRef.current !== null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const tokens = getThemeTokens();
    const containerWidth =
      el.clientWidth || (typeof window !== 'undefined' ? window.innerWidth : 1024);
    const isMobile = containerWidth < 540;

    const callerTitle =
      typeof layout?.title === 'string'
        ? { text: layout.title }
        : (layout?.title ?? {});
    const callerTitleFont =
      typeof callerTitle === 'object' && 'font' in callerTitle ? callerTitle.font : undefined;
    const rawTitleText =
      typeof callerTitle === 'object' && 'text' in callerTitle && typeof callerTitle.text === 'string'
        ? callerTitle.text
        : '';
    const maxTitleChars = Math.max(22, Math.floor((containerWidth - 36) / (isMobile ? 7.8 : 9.5)));
    const wrappedTitle = isMobile
      ? wrapChartTitle(rawTitleText, maxTitleChars)
      : { text: rawTitleText, lines: rawTitleText ? rawTitleText.split('<br>').length : 0 };

    const resolvedBaseFamily =
      layout?.font?.family && layout.font.family.toLowerCase() !== 'inherit'
        ? layout.font.family
        : CHART_FONT_FAMILY;

    const normalizeAxisTitle = (
      axisTitle: NonNullable<Layout['xaxis']>['title'] | undefined,
    ) => {
      if (!axisTitle) return undefined;
      const axisFontSize = isMobile ? 11 : 13;
      if (typeof axisTitle === 'string') {
        return { text: axisTitle, font: { family: resolvedBaseFamily, size: axisFontSize } };
      }
      return {
        ...axisTitle,
        font: { family: resolvedBaseFamily, size: axisFontSize, ...axisTitle.font },
      };
    };

    const legendTraceCount = data.filter(
      (t) => t.type !== 'heatmap' && (t as { showlegend?: boolean }).showlegend !== false,
    ).length;
    const hasLegend =
      layout?.showlegend === true || (layout?.showlegend !== false && legendTraceCount > 1);
    const titleExtraLines = Math.max(0, wrappedTitle.lines - 1);
    const baseTopMargin = !layout?.title
      ? hasLegend
        ? 40
        : 20
      : !hasLegend
        ? 44
        : legendTraceCount > 4
          ? 92
          : 66;
    const defaultTopMargin = baseTopMargin + titleExtraLines * 18;

    const mergedLayout: Partial<Layout> = {
      height,
      autosize: true,
      paper_bgcolor: 'transparent',
      plot_bgcolor: 'transparent',
      ...layout,
      font: {
        size: isMobile ? 11 : 13,
        color: tokens.textSecondary,
        ...layout?.font,
        family: resolvedBaseFamily,
      },
      title: layout?.title
        ? ({
            x: 0.0,
            xanchor: 'left',
            xref: 'paper',
            y: 0.975,
            yanchor: 'top',
            yref: 'container',
            ...callerTitle,
            text: wrappedTitle.text || rawTitleText,
            font: {
              family: resolvedBaseFamily,
              color: tokens.textPrimary,
              size: isMobile ? 14 : 16,
              ...callerTitleFont,
            },
          } as Partial<Layout>['title'])
        : undefined,
      legend: {
        orientation: 'h',
        yanchor: 'bottom',
        y: 1.02,
        xanchor: 'left',
        x: 0.0,
        tracegroupgap: 6,
        bgcolor: 'transparent',
        ...layout?.legend,
        font: {
          family: resolvedBaseFamily,
          size: isMobile ? 11 : 12,
          color: tokens.textSecondary,
          ...layout?.legend?.font,
        },
      },
      margin: {
        l: isMobile ? 42 : 52,
        r: isMobile ? 10 : 16,
        t: defaultTopMargin,
        b: isMobile ? 34 : 38,
        ...layout?.margin,
      },
      xaxis: {
        gridcolor: tokens.chartGrid,
        zerolinecolor: tokens.borderStrong,
        automargin: true,
        ...layout?.xaxis,
        tickfont: { family: resolvedBaseFamily, size: isMobile ? 11 : 12, ...layout?.xaxis?.tickfont },
        ...(layout?.xaxis?.title
          ? { title: normalizeAxisTitle(layout.xaxis.title) }
          : {}),
      },
      yaxis: {
        gridcolor: tokens.chartGrid,
        zerolinecolor: tokens.borderStrong,
        automargin: true,
        ...layout?.yaxis,
        tickfont: { family: resolvedBaseFamily, size: isMobile ? 11 : 12, ...layout?.yaxis?.tickfont },
        ...(layout?.yaxis?.title
          ? { title: normalizeAxisTitle(layout.yaxis.title) }
          : {}),
      },
      hoverdistance: layout?.hoverdistance ?? 8,
      hoverlabel: {
        namelength: -1,
        bgcolor: tokens.bgSurface,
        bordercolor: tokens.borderStrong,
        align: 'left',
        ...layout?.hoverlabel,
        font: {
          family: resolvedBaseFamily,
          size: 12,
          color: tokens.textPrimary,
          ...layout?.hoverlabel?.font,
        },
      },
    };

    const mergedConfig: Partial<Config> = {
      responsive: true,
      displayModeBar: false,
      ...config,
    };

    let cancelled = false;
    let observer: ResizeObserver | null = null;
    const plotlyEl = el as HTMLElement & {
      on?: (event: string, cb: () => void) => void;
      removeAllListeners?: (event: string) => void;
    };

    const handleHover = () => {
      if (!cancelled) {
        styleHoverLayer(el, tokens);
      }
    };

    const mountChart = (Plotly: PlotlyModule) => {
      if (cancelled) return;
      plotlyRef.current = Plotly;
      setLoadError(null);
      setReady(true);

      const drawing = (Plotly as unknown as { Drawing?: { savedBBoxes?: Record<string, unknown> } }).Drawing;
      if (drawing?.savedBBoxes) {
        drawing.savedBBoxes = {};
      }

      Promise.resolve(Plotly.react(el, data, mergedLayout, mergedConfig)).then(() => {
        if (!cancelled) {
          fixHorizontalLegendLayout(el);
          plotlyEl.removeAllListeners?.('plotly_hover');
          plotlyEl.on?.('plotly_hover', handleHover);
        }
      });

      observer = new ResizeObserver(() => {
        Promise.resolve(Plotly.Plots.resize(el)).then(() => {
          if (!cancelled) {
            fixHorizontalLegendLayout(el);
          }
        });
      });
      observer.observe(el);
    };

    if (plotlyRef.current) {
      mountChart(plotlyRef.current);
    } else {
      loadPlotly()
        .then(mountChart)
        .catch((err) => {
          if (!cancelled) {
            setLoadError(err instanceof Error ? err.message : 'Failed to load chart library');
          }
        });
    }

    return () => {
      cancelled = true;
      observer?.disconnect();
    };
  }, [data, layout, config, height]);

  useEffect(() => {
    return () => {
      if (containerRef.current && plotlyRef.current) {
        plotlyRef.current.purge(containerRef.current);
      }
    };
  }, []);

  return (
    <div style={{ position: 'relative', minHeight: height }}>
      {!ready && !loadError ? (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '8px',
            color: 'var(--fc-text-secondary)',
            fontSize: '13px',
          }}
        >
          <span className="fc-upload-spinner" aria-hidden="true" />
          <span>Loading chart…</span>
        </div>
      ) : null}
      {loadError ? (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            color: 'var(--fc-error)',
            fontSize: '13px',
          }}
        >
          {loadError}
        </div>
      ) : null}
      <div ref={containerRef} className="fc-chart-box" style={{ minHeight: height }} />
    </div>
  );
}
