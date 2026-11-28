import { useEffect, useRef } from "react";
import * as echarts from "echarts/core";
import { LineChart, BarChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import type { ECharts, EChartsCoreOption } from "echarts/core";
import type { WeatherPoint } from "./api";

echarts.use([LineChart, BarChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

type Metric = "temperature_c" | "humidity_percent" | "wind_speed_mps";
type Series = { name: string; color: string; points: WeatherPoint[] };

const labels: Record<Metric, { name: string; unit: string }> = {
  temperature_c: { name: "Temperature", unit: "°C" },
  humidity_percent: { name: "Humidity", unit: "%" },
  wind_speed_mps: { name: "Wind speed", unit: "m/s" },
};

function localTime(value: string | number): string {
  const date = typeof value === "number" ? new Date(value) : new Date(value);
  return new Intl.DateTimeFormat(undefined, { dateStyle: "short", timeStyle: "short" }).format(date);
}

export function WeatherChart({
  metric,
  series,
  comparison = false,
  maxGapMilliseconds = 1_800_000,
}: {
  metric: Metric;
  series: Series[];
  comparison?: boolean;
  maxGapMilliseconds?: number;
}) {
  const element = useRef<HTMLDivElement>(null);
  const chart = useRef<ECharts | null>(null);
  const definition = labels[metric];

  useEffect(() => {
    if (!element.current) return;
    chart.current = echarts.init(element.current, undefined, { renderer: "canvas" });
    const resize = new ResizeObserver(() => chart.current?.resize());
    resize.observe(element.current);
    return () => {
      resize.disconnect();
      chart.current?.dispose();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    const option: EChartsCoreOption = comparison
      ? {
          animation: false,
          color: series.map((item) => item.color),
          grid: { left: 12, right: 18, top: 16, bottom: 16, containLabel: true },
          tooltip: { trigger: "axis", backgroundColor: "#182637", borderColor: "#314257", textStyle: { color: "#e7eef7" }, valueFormatter: (value: string | number) => `${value} ${definition.unit}` },
          xAxis: { type: "value", axisLabel: { color: "#93a4bc" }, splitLine: { lineStyle: { color: "#26364b" } } },
          yAxis: { type: "category", data: series.map((item) => item.name), axisLabel: { color: "#e2e8f0" } },
          series: [{ type: "bar", data: series.map((item) => item.points[0]?.[metric] ?? null), barMaxWidth: 26 }],
        }
      : {
          animation: false,
          color: series.map((item) => item.color),
          grid: { left: 12, right: 18, top: 28, bottom: 12, containLabel: true },
          legend: { top: 0, textStyle: { color: "#b8c5d8" } },
          tooltip: {
            trigger: "axis",
            backgroundColor: "#182637",
            borderColor: "#314257",
            textStyle: { color: "#e7eef7" },
            valueFormatter: (value: string | number) => `${value} ${definition.unit}`,
            axisPointer: { type: "line" },
          },
          xAxis: {
            type: "time",
            axisLabel: { color: "#93a4bc", hideOverlap: true, formatter: (value: string | number) => localTime(value) },
            axisLine: { lineStyle: { color: "#334155" } },
            splitLine: { show: false },
          },
          yAxis: {
            type: "value",
            name: definition.unit,
            nameTextStyle: { color: "#93a4bc" },
            axisLabel: { color: "#93a4bc" },
            splitLine: { lineStyle: { color: "#26364b" } },
          },
          series: series.map((item) => ({
            type: "line",
            name: item.name,
            showSymbol: item.points.length < 36,
            symbolSize: 6,
            connectNulls: false,
            data: item.points.flatMap((point, index) => {
              const previous = item.points[index - 1];
              const pointTime = new Date(point.timestamp).getTime();
              const previousTime = previous ? new Date(previous.timestamp).getTime() : null;
              const gap = previousTime !== null && pointTime - previousTime > maxGapMilliseconds;
              return gap
                ? [[previousTime + 1, null], [point.timestamp, point[metric]]]
                : [[point.timestamp, point[metric]]];
            }),
            lineStyle: { width: 2 },
          })),
        };
    chart.current?.setOption(option, true);
  }, [comparison, definition.name, definition.unit, maxGapMilliseconds, metric, series]);

  return <div ref={element} role="img" aria-label={comparison ? `Current ${definition.name.toLowerCase()} comparison` : `Historical ${definition.name.toLowerCase()} chart`} className="weather-chart" />;
}

export type { Metric };
