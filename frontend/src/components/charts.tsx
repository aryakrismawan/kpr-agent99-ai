"use client";

/**
 * Dashboard charts. Palette & marks follow the dataviz reference (light mode):
 *  - categorical slots in fixed order: series-1 blue #257de0, series-2 orange #f47230 (validated: CVD ΔE 26.6)
 *  - orange is < 3:1 on white -> every chart has a Table view (relief rule) and a legend for >= 2 series
 *  - thin marks: 2px lines, 4px rounded bar ends, 2px surface gap between stacked segments, recessive grid
 *  - one y-axis per chart (success rate is its own chart, never a dual axis)
 */
import { BarChart3, Table2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { cn, fmtDate, fmtPct, humanize } from "@/lib/format";
import type { DailyPoint } from "@/lib/types";

import { Card, CardHeader } from "./ui";

const C = {
  s1: "#257de0",
  s2: "#f47230",
  grid: "#e7e7e7",
  axis: "#c2c2c2",
  ink2: "#666666",
  surface: "#ffffff",
};
const tick = { fill: C.ink2, fontSize: 11 };

export interface Column<T> {
  key: keyof T & string;
  label: string;
  format?: (v: T[keyof T]) => ReactNode;
}

export function ChartCard<T extends object>({
  title,
  subtitle,
  rows,
  columns,
  children,
  height = 240,
}: {
  title: string;
  subtitle?: string;
  rows: T[];
  columns: Column<T>[];
  children: ReactNode;
  height?: number;
}) {
  const [view, setView] = useState<"chart" | "table">("chart");
  const toggle = (
    <div className="inline-flex rounded-lg border border-line p-0.5" role="group" aria-label={`${title} view`}>
      {(["chart", "table"] as const).map((v) => (
        <button
          key={v}
          type="button"
          aria-pressed={view === v}
          onClick={() => setView(v)}
          className={cn("flex items-center gap-1 rounded-md px-2 py-1 text-xs", view === v ? "bg-slate-100 text-ink" : "text-ink-2")}
        >
          {v === "chart" ? <BarChart3 className="h-3 w-3" aria-hidden /> : <Table2 className="h-3 w-3" aria-hidden />}
          {v === "chart" ? "Chart" : "Table"}
        </button>
      ))}
    </div>
  );
  return (
    <Card>
      <CardHeader title={title} subtitle={subtitle} actions={toggle} />
      <div className="p-3">
        {rows.length === 0 ? (
          <p className="py-16 text-center text-sm text-ink-2">No data yet.</p>
        ) : view === "chart" ? (
          <div style={{ height }} aria-label={`${title} chart`}>
            {children}
          </div>
        ) : (
          <div className="overflow-auto" style={{ maxHeight: height }}>
            <table className="w-full text-left text-xs" aria-label={`${title} data`}>
              <thead>
                <tr>
                  {columns.map((c) => (
                    <th key={c.key} className="border-b border-line px-2 py-1.5 font-medium text-ink-2">
                      {c.label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="tabular">
                {rows.map((r, i) => (
                  <tr key={i}>
                    {columns.map((c) => (
                      <td key={c.key} className="border-b border-line px-2 py-1.5">
                        {c.format ? c.format(r[c.key]) : String(r[c.key] ?? "—")}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Card>
  );
}

function TooltipBox({ title, rows }: { title: string; rows: { label: string; value: string; color?: string }[] }) {
  return (
    <div className="rounded-lg border border-line bg-white px-3 py-2 text-xs shadow-md">
      <p className="mb-1 font-medium text-ink">{title}</p>
      {rows.map((r) => (
        <p key={r.label} className="flex items-center gap-2 text-ink-2">
          {r.color && <span className="inline-block h-2 w-2 rounded-sm" style={{ background: r.color }} />}
          <span className="flex-1">{r.label}</span>
          <span className="tabular font-medium text-ink">{r.value}</span>
        </p>
      ))}
    </div>
  );
}

type TipProps = {
  active?: boolean;
  label?: unknown;
  payload?: readonly { name?: unknown; value?: unknown; color?: string; payload?: Record<string, unknown> }[];
};

export function DailyVolumeChart({ data }: { data: DailyPoint[] }) {
  return (
    <ChartCard
      title="Daily call volume"
      subtitle="Attempts by result, last 14 days (WIB)"
      rows={data}
      columns={[
        { key: "date", label: "Date", format: (v) => fmtDate(String(v)) },
        { key: "attempts", label: "Attempts" },
        { key: "answered", label: "Answered" },
        { key: "unanswered", label: "Unanswered" },
        { key: "qualified", label: "Qualified" },
      ]}
    >
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 8, left: -16, bottom: 0 }} barCategoryGap="25%">
          <CartesianGrid vertical={false} stroke={C.grid} />
          <XAxis dataKey="date" tickFormatter={(v) => fmtDate(String(v))} tick={tick} axisLine={{ stroke: C.axis }} tickLine={false} />
          <YAxis allowDecimals={false} tick={tick} axisLine={false} tickLine={false} />
          <Tooltip
            cursor={{ fill: "rgba(11,11,11,0.04)" }}
            content={({ active, payload, label }: TipProps) =>
              active && payload?.length ? (
                <TooltipBox
                  title={fmtDate(String(label))}
                  rows={payload.map((p) => ({ label: String(p.name), value: String(p.value ?? 0), color: p.color }))}
                />
              ) : null
            }
          />
          <Legend iconType="square" iconSize={8} wrapperStyle={{ fontSize: 11, color: C.ink2 }} />
          <Bar dataKey="answered" name="Answered" stackId="a" fill={C.s1} stroke={C.surface} strokeWidth={2} />
          <Bar dataKey="unanswered" name="Unanswered" stackId="a" fill={C.s2} stroke={C.surface} strokeWidth={2} radius={[4, 4, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function SuccessRateChart({ data }: { data: DailyPoint[] }) {
  const rows = data.filter((d) => d.answered + d.unanswered > 0);
  return (
    <ChartCard
      title="Connection success rate"
      subtitle="Answered ÷ finished attempts per day (days with calls)"
      rows={rows}
      columns={[
        { key: "date", label: "Date", format: (v) => fmtDate(String(v)) },
        { key: "success_rate", label: "Success rate", format: (v) => fmtPct(Number(v)) },
        { key: "attempts", label: "Attempts" },
      ]}
    >
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={rows} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke={C.grid} />
          <XAxis dataKey="date" tickFormatter={(v) => fmtDate(String(v))} tick={tick} axisLine={{ stroke: C.axis }} tickLine={false} />
          <YAxis domain={[0, 1]} tickFormatter={(v) => fmtPct(Number(v))} tick={tick} axisLine={false} tickLine={false} />
          <Tooltip
            cursor={{ stroke: C.axis, strokeWidth: 1 }}
            content={({ active, payload, label }: TipProps) =>
              active && payload?.length ? (
                <TooltipBox
                  title={fmtDate(String(label))}
                  rows={[
                    { label: "Success rate", value: fmtPct(Number(payload[0].value)), color: C.s1 },
                    { label: "Attempts", value: String(payload[0].payload?.attempts ?? "") },
                  ]}
                />
              ) : null
            }
          />
          <Line
            type="monotone"
            dataKey="success_rate"
            stroke={C.s1}
            strokeWidth={2}
            dot={{ r: 4, fill: C.s1, stroke: C.surface, strokeWidth: 2 }}
            activeDot={{ r: 5, stroke: C.surface, strokeWidth: 2 }}
          />
        </LineChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

/** Horizontal single-series bars (magnitude by category). One hue; values labelled at bar ends. */
export function HBarChart({
  title,
  subtitle,
  data,
  labelFormat = humanize,
}: {
  title: string;
  subtitle?: string;
  data: { label: string; count: number }[];
  labelFormat?: (s: string) => string;
}) {
  const rows = data.map((d) => ({ ...d, name: labelFormat(d.label) }));
  const height = Math.max(160, rows.length * 34 + 24);
  return (
    <ChartCard title={title} subtitle={subtitle} rows={rows} height={height} columns={[{ key: "name", label: "Category" }, { key: "count", label: "Count" }]}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 36, left: 8, bottom: 0 }} barCategoryGap="22%">
          <XAxis type="number" hide allowDecimals={false} />
          <YAxis type="category" dataKey="name" width={150} tick={tick} axisLine={{ stroke: C.axis }} tickLine={false} />
          <Tooltip
            cursor={{ fill: "rgba(11,11,11,0.04)" }}
            content={({ active, payload }: TipProps) =>
              active && payload?.length ? (
                <TooltipBox title={String(payload[0].payload?.name)} rows={[{ label: "Count", value: String(payload[0].value), color: C.s1 }]} />
              ) : null
            }
          />
          <Bar dataKey="count" fill={C.s1} radius={[0, 4, 4, 0]}>
            <LabelList dataKey="count" position="right" style={{ fill: C.ink2, fontSize: 11 }} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}
