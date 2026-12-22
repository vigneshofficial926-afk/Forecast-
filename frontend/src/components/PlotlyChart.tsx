import { useEffect, useRef } from 'react';
import Plotly from 'plotly.js-dist-min';
import type { Config, Data, Layout } from 'plotly.js';

interface PlotlyChartProps {
  data: Data[];
  layout?: Partial<Layout>;
  config?: Partial<Config>;
  height?: number;
}

const CHART_FONT_FAMILY = 'Arial, Helvetica, sans-serif';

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

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const drawing = (Plotly as unknown as { Drawing?: { savedBBoxes?: Record<string, unknown> } }).Drawing;
    if (drawing?.savedBBoxes) {
      drawing.savedBBoxes = {};
    }

    const callerTitle =
      typeof layout?.title === 'string'
        ? { text: layout.title }
        : (layout?.title ?? {});
    const callerTitleFont =
      typeof callerTitle === 'object' && 'font' in callerTitle ? callerTitle.font : undefined;

    const resolvedBaseFamily =
      layout?.font?.family && layout.font.family.toLowerCase() !== 'inherit'
        ? layout.font.family
        : CHART_FONT_FAMILY;

    const normalizeAxisTitle = (
      axisTitle: NonNullable<Layout['xaxis']>['title'] | undefined,
    ) => {
      if (!axisTitle) return undefined;
      if (typeof axisTitle === 'string') {
        return { text: axisTitle, font: { family: resolvedBaseFamily, size: 13 } };
      }
      return {
        ...axisTitle,
        font: { family: resolvedBaseFamily, size: 13, ...axisTitle.font },
      };
    };

    const mergedLayout: Partial<Layout> = {
      height,
      autosize: true,
      paper_bgcolor: 'transparent',
      plot_bgcolor: 'transparent',
      ...layout,
      font: {
        size: 13,
        color: '#334155',
        ...layout?.font,
        family: resolvedBaseFamily,
      },
      title: layout?.title
        ? ({
            x: 0.0,
            xanchor: 'left',
            xref: 'paper',
            y: 0.985,
            yanchor: 'top',
            yref: 'container',
            ...callerTitle,
            font: {
              family: resolvedBaseFamily,
              color: '#0f2a4a',
              size: 17,
              ...callerTitleFont,
            },
          } as Partial<Layout>['title'])
        : undefined,
      legend: {
        orientation: 'h',
        yanchor: 'bottom',
        y: 1.03,
        xanchor: 'left',
        x: 0.0,
        tracegroupgap: 6,
        bgcolor: 'rgba(255,255,255,0)',
        ...layout?.legend,
        font: {
          family: resolvedBaseFamily,
          size: 12,
          ...layout?.legend?.font,
        },
      },
      margin: {
        l: 56,
        r: 24,
        t: 104,
        b: 48,
        ...layout?.margin,
      },
      xaxis: {
        gridcolor: '#e2e8f0',
        zerolinecolor: '#cbd5e1',
        automargin: true,
        ...layout?.xaxis,
        tickfont: { family: resolvedBaseFamily, size: 12, ...layout?.xaxis?.tickfont },
        ...(layout?.xaxis?.title
          ? { title: normalizeAxisTitle(layout.xaxis.title) }
          : {}),
      },
      yaxis: {
        gridcolor: '#e2e8f0',
        zerolinecolor: '#cbd5e1',
        automargin: true,
        ...layout?.yaxis,
        tickfont: { family: resolvedBaseFamily, size: 12, ...layout?.yaxis?.tickfont },
        ...(layout?.yaxis?.title
          ? { title: normalizeAxisTitle(layout.yaxis.title) }
          : {}),
      },
    };

    const mergedConfig: Partial<Config> = {
      responsive: true,
      displayModeBar: false,
      ...config,
    };

    let cancelled = false;
    const renderAndFix = () => {
      Promise.resolve(Plotly.react(el, data, mergedLayout, mergedConfig)).then(() => {
        if (!cancelled) {
          fixHorizontalLegendLayout(el);
        }
      });
    };

    renderAndFix();

    const observer = new ResizeObserver(() => {
      if (el) {
        Promise.resolve(Plotly.Plots.resize(el)).then(() => {
          if (!cancelled) {
            fixHorizontalLegendLayout(el);
          }
        });
      }
    });
    observer.observe(el);

    return () => {
      cancelled = true;
      observer.disconnect();
    };
  }, [data, layout, config, height]);

  useEffect(() => {
    return () => {
      if (containerRef.current) {
        Plotly.purge(containerRef.current);
      }
    };
  }, []);

  return <div ref={containerRef} className="fc-chart-box" style={{ minHeight: height }} />;
}
