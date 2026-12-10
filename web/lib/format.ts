export function toNumber(value: unknown): number {
  const number = typeof value === "number" ? value : Number(value);
  return Number.isFinite(number) ? number : 0;
}

export function formatCurrency(value: unknown, compact = false): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "IDR",
    maximumFractionDigits: 0,
    notation: compact ? "compact" : "standard",
  }).format(toNumber(value));
}

export function formatNumber(value: unknown, compact = false): string {
  return new Intl.NumberFormat("en-US", {
    maximumFractionDigits: 0,
    notation: compact ? "compact" : "standard",
  }).format(toNumber(value));
}

export function formatValue(value: unknown, format?: string): string {
  if (format === "currency") return formatCurrency(value);
  if (format === "percent") return `${formatNumber(value)}%`;
  return formatNumber(value);
}

export function formatAxis(value: unknown): string {
  return new Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(toNumber(value));
}

export function formatDimension(value: unknown): string {
  const text = String(value ?? "—");
  if (/^\d{4}-\d{2}-\d{2}T/.test(text)) {
    const date = new Date(text);
    if (!Number.isNaN(date.getTime())) {
      const hasTime = !/T00:00:00(\.000)?$/.test(text);
      return date.toLocaleString(
        "en-US",
        hasTime
          ? {
              day: "2-digit",
              month: "short",
              hour: "2-digit",
              minute: "2-digit",
            }
          : { day: "2-digit", month: "short", year: "2-digit" },
      );
    }
  }
  return text;
}

export function formatCell(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "number") {
    return Number.isInteger(value) ? formatNumber(value) : String(value);
  }
  if (typeof value === "boolean") return value ? "Yes" : "No";
  const text = String(value);
  if (/^\d{4}-\d{2}-\d{2}T/.test(text)) {
    const date = new Date(text);
    if (!Number.isNaN(date.getTime())) {
      return date.toLocaleString("en-US", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    }
  }
  return text;
}
