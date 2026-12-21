import { useEffect, useRef } from 'react';
import Plotly from 'plotly.js-dist-min';
import type { Config, Data, Layout } from 'plotly.js';

interface PlotlyChartProps {
  data: Data[];
  layout?: Partial<Layout>;
  config?: Partial<Config>;
  height?: number;
}

export function PlotlyChart({ data, layout, config, height = 380 }: PlotlyChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const callerTitle =
      typeof layout?.title === 'string'
        ? { text: layout.title }
        : (layout?.title ?? {});
    const callerTitleFont =
      typeof callerTitle === 'object' && 'font' in callerTitle ? callerTitle.font : undefined;

    const normalizeAxisTitle = (
      axisTitle: NonNullable<Layout['xaxis']>['title'] | undefined,
    ) => {
      if (!axisTitle) return undefined;
      if (typeof axisTitle === 'string') {
        return { text: axisTitle, font: { size: 13 } };
      }
      return {
        ...axisTitle,
        font: { size: 13, ...axisTitle.font },
      };
    };

    const mergedLayout: Partial<Layout> = {
      height,
      autosize: true,
      paper_bgcolor: 'transparent',
      plot_bgcolor: 'transparent',
      ...layout,
      font: {
        family: 'inherit',
        size: 13,
        color: '#334155',
        ...layout?.font,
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
        font: { size: 12 },
        tracegroupgap: 6,
        bgcolor: 'rgba(255,255,255,0)',
        ...layout?.legend,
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
        tickfont: { size: 12, ...layout?.xaxis?.tickfont },
        ...(layout?.xaxis?.title
          ? { title: normalizeAxisTitle(layout.xaxis.title) }
          : {}),
      },
      yaxis: {
        gridcolor: '#e2e8f0',
        zerolinecolor: '#cbd5e1',
        automargin: true,
        ...layout?.yaxis,
        tickfont: { size: 12, ...layout?.yaxis?.tickfont },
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

    Plotly.react(el, data, mergedLayout, mergedConfig);

    const observer = new ResizeObserver(() => {
      if (el) {
        Plotly.Plots.resize(el);
      }
    });
    observer.observe(el);

    return () => {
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
