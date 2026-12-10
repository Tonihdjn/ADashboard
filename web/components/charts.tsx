"use client";

import clsx from "clsx";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  Pie,
  PieChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { formatAxis, formatCell, formatDimension, formatValue } from "@/lib/format";
import { mockCategories, mockMonthly, mockProducts } from "@/lib/mock";
import type { PanelResult } from "@/lib/types";
import { Card, SectionHeading } from "./ui";

const PALETTE = [
  "#FF5A1F",
  "#101010",
  "#FFA07A",
  "#6B6B6B",
  "#FFD3BF",
  "#2B2B2B",
  "#FF8A5C",
  "#A3A3A3",
];

function tooltipFormatter(format?: string) {
  return (value: unknown) => formatValue(value, format);
}

export function RevenueChart() {
  return (
    <Card className="flex h-full flex-col">
      <SectionHeading
        title="Revenue & Transactions"
        subtitle="Sales performance over the last 8 months"
        action={
          <div className="flex items-center gap-3 text-[10.5px] text-ink/60">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-accent" /> Revenue
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-ink" /> Transactions
            </span>
          </div>
        }
      />
      <div className="mt-5 h-[236px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart
            data={mockMonthly}
            margin={{ top: 4, right: 0, left: -10, bottom: 0 }}
          >
            <CartesianGrid
              vertical={false}
              stroke="#ECECEC"
              strokeDasharray="3 6"
            />
            <XAxis
              dataKey="month"
              axisLine={false}
              tickLine={false}
              tick={{ fontSize: 11, fill: "#8B8B8B" }}
              dy={8}
            />
            <YAxis
              yAxisId="left"
              axisLine={false}
              tickLine={false}
              tick={{ fontSize: 10.5, fill: "#8B8B8B" }}
              tickFormatter={formatAxis}
              width={52}
            />
            <YAxis yAxisId="right" orientation="right" hide />
            <Tooltip
              cursor={{ fill: "rgba(16,16,16,0.04)" }}
              formatter={tooltipFormatter("number")}
              contentStyle={{
                borderRadius: 14,
                border: "1px solid #ECECEC",
                boxShadow: "0 12px 30px rgba(16,16,16,0.10)",
                fontSize: 12,
              }}
            />
            <Bar
              yAxisId="left"
              dataKey="omset"
              name="Revenue"
              fill="#FF5A1F"
              radius={[7, 7, 3, 3]}
              barSize={24}
            />
            <Line
              yAxisId="right"
              type="monotone"
              dataKey="transaksi"
              name="Transactions"
              stroke="#101010"
              strokeWidth={2.2}
              dot={{ r: 2.5, fill: "#101010", strokeWidth: 0 }}
              activeDot={{ r: 4 }}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </Card>
  );
}

export function CategoryDonut() {
  const total = mockCategories.reduce((sum, item) => sum + item.amount, 0);
  return (
    <Card className="flex h-full flex-col">
      <SectionHeading title="Revenue Share" subtitle="By category" />
      <div className="relative mt-2 h-[190px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={mockCategories}
              dataKey="amount"
              nameKey="name"
              innerRadius={58}
              outerRadius={82}
              paddingAngle={3}
              stroke="none"
            >
              {mockCategories.map((entry, index) => (
                <Cell key={entry.name} fill={PALETTE[index % PALETTE.length]} />
              ))}
            </Pie>
            <Tooltip
              formatter={tooltipFormatter("currency")}
              contentStyle={{
                borderRadius: 14,
                border: "1px solid #ECECEC",
                fontSize: 12,
              }}
            />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 grid place-items-center">
          <div className="text-center">
            <p className="text-[10px] uppercase tracking-wide text-muted">
              Total
            </p>
            <p className="text-[15px] font-semibold">{formatAxis(total)}</p>
          </div>
        </div>
      </div>
      <ul className="mt-1 grid grid-cols-2 gap-x-4 gap-y-1.5">
        {mockCategories.map((item, index) => (
          <li
            key={item.name}
            className="flex items-center justify-between text-[11px]"
          >
            <span className="inline-flex items-center gap-1.5 text-ink/70">
              <span
                className="h-1.5 w-1.5 rounded-full"
                style={{ background: PALETTE[index % PALETTE.length] }}
              />
              {item.name}
            </span>
            <span className="font-medium">{item.value}%</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function TopProductsList() {
  const max = Math.max(...mockProducts.map((item) => item.qty));
  return (
    <Card className="flex h-full flex-col">
      <SectionHeading
        title="Top Products"
        subtitle="By units sold"
      />
      <ul className="mt-5 space-y-4">
        {mockProducts.map((product, index) => (
          <li key={product.name}>
            <div className="flex items-center justify-between text-[12px]">
              <span className="inline-flex items-center gap-2 font-medium">
                <span
                  className={clsx(
                    "grid h-5 w-5 place-items-center rounded-full text-[9px] font-semibold",
                    index === 0
                      ? "bg-accent text-white"
                      : "bg-black/[0.05] text-ink/60",
                  )}
                >
                  {index + 1}
                </span>
                {product.name}
              </span>
              <span className="text-ink/60">{product.qty} pcs</span>
            </div>
            <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-pill bg-black/[0.05]">
              <div
                className={clsx(
                  "h-full rounded-pill",
                  index === 0 ? "bg-accent" : "bg-ink/75",
                )}
                style={{ width: `${Math.round((product.qty / max) * 100)}%` }}
              />
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

type ChartRow = Record<string, unknown>;

function normalizeRows(rows: ChartRow[]): {
  rows: ChartRow[];
  seriesKeys: string[];
} {
  const hasSeries = rows.some((row) => row.series !== null && row.series !== undefined);
  if (!hasSeries) {
    return {
      rows: rows.map((row) => ({
        dimension: formatDimension(row.dimension),
        value: Number(row.value ?? 0),
      })),
      seriesKeys: ["value"],
    };
  }

  const dimensions = [
    ...new Set(rows.map((row) => String(row.dimension ?? "—"))),
  ];
  const seriesKeys = [
    ...new Set(rows.map((row) => String(row.series ?? "Lainnya"))),
  ];
  const data = dimensions.map((dimension) => {
    const point: ChartRow = { dimension: formatDimension(dimension) };
    rows
      .filter((row) => String(row.dimension ?? "—") === dimension)
      .forEach((row) => {
        point[String(row.series ?? "Lainnya")] = Number(row.value ?? 0);
      });
    return point;
  });
  return { rows: data, seriesKeys };
}

export function PanelChart({ result }: { result: PanelResult }) {
  const panel = result.panel;
  const rows = (result.rows ?? []) as ChartRow[];
  const format = panel.options?.format;
  const { rows: data, seriesKeys } = normalizeRows(rows);

  if (data.length === 0) {
    return (
      <div className="grid h-[220px] place-items-center rounded-2xl bg-black/[0.02] text-[12px] text-muted">
        No data for this panel.
      </div>
    );
  }

  if (panel.type === "pie") {
    return (
      <div className="h-[240px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={data}
              dataKey="value"
              nameKey="dimension"
              innerRadius={panel.options?.donut ? 54 : 0}
              outerRadius={88}
              paddingAngle={2}
              stroke="none"
            >
              {data.map((entry, index) => (
                <Cell
                  key={String(entry.dimension)}
                  fill={PALETTE[index % PALETTE.length]}
                />
              ))}
            </Pie>
            <Tooltip
              formatter={tooltipFormatter(format)}
              contentStyle={{ borderRadius: 14, border: "1px solid #ECECEC", fontSize: 12 }}
            />
          </PieChart>
        </ResponsiveContainer>
      </div>
    );
  }

  if (panel.type === "scatter") {
    return (
      <div className="h-[240px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 8, right: 8, left: -8, bottom: 0 }}>
            <CartesianGrid stroke="#ECECEC" strokeDasharray="3 6" />
            <XAxis
              type="number"
              dataKey="dimension"
              name={panel.dimension ?? "x"}
              axisLine={false}
              tickLine={false}
              tick={{ fontSize: 10.5, fill: "#8B8B8B" }}
            />
            <YAxis
              type="number"
              dataKey="value"
              name={panel.metric ?? "y"}
              axisLine={false}
              tickLine={false}
              tick={{ fontSize: 10.5, fill: "#8B8B8B" }}
              tickFormatter={formatAxis}
              width={52}
            />
            <Tooltip
              formatter={tooltipFormatter(format)}
              contentStyle={{ borderRadius: 14, border: "1px solid #ECECEC", fontSize: 12 }}
            />
            <Scatter data={data} fill="#FF5A1F" />
          </ScatterChart>
        </ResponsiveContainer>
      </div>
    );
  }

  if (panel.type === "heatmap") {
    const matrix = result.matrix;
    if (!matrix) return null;
    const flat = matrix.values.flat().map((value) => Number(value ?? 0));
    const max = Math.max(1, ...flat);
    return (
      <div className="overflow-x-auto">
        <div
          className="grid gap-1"
          style={{
            gridTemplateColumns: `92px repeat(${matrix.columns.length}, minmax(34px, 1fr))`,
          }}
        >
          <span />
          {matrix.columns.map((column) => (
            <span
              key={column}
              className="truncate pb-1 text-center text-[10px] text-muted"
            >
              {column}
            </span>
          ))}
          {matrix.index.map((row, rowIndex) => (
            <div key={row} className="contents">
              <span className="truncate pr-1 text-[10.5px] text-ink/60">
                {row}
              </span>
              {matrix.columns.map((column, columnIndex) => {
                const value = Number(matrix.values[rowIndex]?.[columnIndex] ?? 0);
                const alpha = Math.max(0.06, Math.min(1, value / max));
                return (
                  <span
                    key={`${row}-${column}`}
                    title={`${row} · ${column}: ${formatValue(value, format)}`}
                    className="grid h-6 place-items-center rounded-md text-[9px] font-medium"
                    style={{
                      background: `rgba(255,90,31,${alpha})`,
                      color: alpha > 0.55 ? "white" : "#3a3a3a",
                    }}
                  >
                    {formatAxis(value)}
                  </span>
                );
              })}
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (panel.type === "table") {
    const columns = data.length
      ? Object.keys(data[0]).filter((key) => key !== "dimension")
      : [];
    return (
      <div className="overflow-x-auto">
        <table className="w-full text-left text-[11.5px]">
          <thead>
            <tr className="border-b border-line text-[10.5px] uppercase tracking-wide text-muted">
              <th className="py-2 pr-3 font-medium">Dimension</th>
              {columns.map((column) => (
                <th key={column} className="py-2 pr-3 font-medium">
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.slice(0, 50).map((row, index) => (
              <tr key={index} className="border-b border-line/60">
                <td className="py-2 pr-3 font-medium">
                  {formatCell(row.dimension)}
                </td>
                {columns.map((column) => (
                  <td key={column} className="py-2 pr-3 text-ink/70">
                    {formatCell(row[column])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  if (panel.type === "bar") {
    const horizontal = panel.options?.horizontal;
    return (
      <div className="h-[240px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={data}
            layout={horizontal ? "vertical" : "horizontal"}
            margin={{ top: 4, right: 8, left: horizontal ? 8 : -10, bottom: 0 }}
          >
            <CartesianGrid
              stroke="#ECECEC"
              strokeDasharray="3 6"
              vertical={horizontal}
              horizontal={!horizontal}
            />
            {/* Axes are direct children: Recharts does not read axes wrapped in a fragment. */}
            <XAxis
              type={horizontal ? "number" : "category"}
              dataKey={horizontal ? undefined : "dimension"}
              axisLine={false}
              tickLine={false}
              tick={{ fontSize: 10.5, fill: "#8B8B8B" }}
              tickFormatter={horizontal ? formatAxis : undefined}
              interval={horizontal ? undefined : 0}
              angle={!horizontal && data.length > 6 ? -18 : 0}
              textAnchor={!horizontal && data.length > 6 ? "end" : "middle"}
              height={!horizontal && data.length > 6 ? 58 : 30}
            />
            <YAxis
              type={horizontal ? "category" : "number"}
              dataKey={horizontal ? "dimension" : undefined}
              axisLine={false}
              tickLine={false}
              width={horizontal ? 110 : 52}
              interval={horizontal ? 0 : undefined}
              tick={{ fontSize: 10.5, fill: horizontal ? "#4B4B4B" : "#8B8B8B" }}
              tickFormatter={horizontal ? undefined : formatAxis}
            />
            <Tooltip
              cursor={{ fill: "rgba(16,16,16,0.04)" }}
              formatter={tooltipFormatter(format)}
              contentStyle={{ borderRadius: 14, border: "1px solid #ECECEC", fontSize: 12 }}
            />
            {seriesKeys.map((key, index) => (
              <Bar
                key={key}
                dataKey={key}
                name={key === "value" ? (panel.metric ?? "Value") : key}
                fill={PALETTE[index % PALETTE.length]}
                radius={horizontal ? [0, 6, 6, 0] : [6, 6, 0, 0]}
                stackId={panel.options?.stacked ? "stack" : undefined}
                barSize={22}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    );
  }

  if (panel.type === "area") {
    return (
      <div className="h-[240px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 4, right: 8, left: -8, bottom: 0 }}>
            <defs>
              <linearGradient id="panelArea" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#FF5A1F" stopOpacity={0.34} />
                <stop offset="100%" stopColor="#FF5A1F" stopOpacity={0.02} />
              </linearGradient>
            </defs>
            <CartesianGrid vertical={false} stroke="#ECECEC" strokeDasharray="3 6" />
            <XAxis
              dataKey="dimension"
              axisLine={false}
              tickLine={false}
              tick={{ fontSize: 10.5, fill: "#8B8B8B" }}
            />
            <YAxis
              axisLine={false}
              tickLine={false}
              tick={{ fontSize: 10.5, fill: "#8B8B8B" }}
              tickFormatter={formatAxis}
              width={52}
            />
            <Tooltip
              formatter={tooltipFormatter(format)}
              contentStyle={{ borderRadius: 14, border: "1px solid #ECECEC", fontSize: 12 }}
            />
            <Area
              type="monotone"
              dataKey="value"
              name={panel.metric ?? "Value"}
              stroke="#FF5A1F"
              strokeWidth={2.2}
              fill="url(#panelArea)"
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    );
  }

  return (
    <div className="h-[240px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data} margin={{ top: 4, right: 8, left: -8, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke="#ECECEC" strokeDasharray="3 6" />
          <XAxis
            dataKey="dimension"
            axisLine={false}
            tickLine={false}
            tick={{ fontSize: 10.5, fill: "#8B8B8B" }}
          />
          <YAxis
            axisLine={false}
            tickLine={false}
            tick={{ fontSize: 10.5, fill: "#8B8B8B" }}
            tickFormatter={formatAxis}
            width={52}
          />
          <Tooltip
            formatter={tooltipFormatter(format)}
            contentStyle={{ borderRadius: 14, border: "1px solid #ECECEC", fontSize: 12 }}
          />
          {seriesKeys.map((key, index) => (
            <Line
              key={key}
              type="monotone"
              dataKey={key}
              name={key === "value" ? (panel.metric ?? "Value") : key}
              stroke={PALETTE[index % PALETTE.length]}
              strokeWidth={2.2}
              dot={{ r: 2.5, strokeWidth: 0, fill: PALETTE[index % PALETTE.length] }}
              activeDot={{ r: 4 }}
            />
          ))}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
