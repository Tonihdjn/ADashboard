import clsx from "clsx";
import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import type { ComponentPropsWithoutRef, ReactNode } from "react";

export function Card({
  className,
  children,
  ...props
}: ComponentPropsWithoutRef<"div">) {
  return (
    <div
      className={clsx(
        "rounded-card border border-line/70 bg-surface p-5 shadow-card",
        className,
      )}
      {...props}
    >
      {children}
    </div>
  );
}

export const buttonClass = ({
  variant = "primary",
  size = "md",
  className,
}: {
  variant?: "primary" | "dark" | "soft" | "ghost" | "outline";
  size?: "sm" | "md";
  className?: string;
} = {}) =>
  clsx(
    "inline-flex items-center justify-center gap-2 rounded-pill font-medium transition-all disabled:cursor-not-allowed disabled:opacity-50",
    size === "sm" ? "px-3.5 py-2 text-xs" : "px-5 py-2.5 text-sm",
    variant === "primary" &&
      "bg-accent text-white shadow-sm hover:bg-accent-dark",
    variant === "dark" && "bg-ink text-white hover:bg-black",
    variant === "soft" && "bg-accent-soft text-accent hover:bg-[#ffe3d6]",
    variant === "outline" &&
      "border border-line bg-surface text-ink hover:bg-black/[0.03]",
    variant === "ghost" && "text-ink/70 hover:bg-black/[0.05] hover:text-ink",
    className,
  );

export function Badge({
  children,
  tone = "neutral",
  className,
}: {
  children: ReactNode;
  tone?: "neutral" | "accent" | "success" | "danger" | "dark";
  className?: string;
}) {
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1.5 rounded-pill px-2.5 py-1 text-[11px] font-medium",
        tone === "neutral" && "bg-black/[0.04] text-ink/70",
        tone === "accent" && "bg-accent-soft text-accent",
        tone === "success" && "bg-emerald-50 text-emerald-600",
        tone === "danger" && "bg-red-50 text-red-500",
        tone === "dark" && "bg-ink text-white",
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Delta({
  value,
  positive = true,
  className,
}: {
  value: string;
  positive?: boolean;
  className?: string;
}) {
  const Icon = positive ? ArrowUpRight : ArrowDownRight;
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1 text-[11.5px] font-medium",
        positive ? "text-success" : "text-danger",
        className,
      )}
    >
      <Icon className="h-3.5 w-3.5" />
      {value}
    </span>
  );
}

export function SectionHeading({
  title,
  subtitle,
  action,
}: {
  title: string;
  subtitle?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h2 className="text-[15px] font-semibold tracking-tight">{title}</h2>
        {subtitle ? (
          <p className="mt-0.5 text-[12px] text-muted">{subtitle}</p>
        ) : null}
      </div>
      {action}
    </div>
  );
}

export function Dot({ className }: { className?: string }) {
  return <span className={clsx("h-1.5 w-1.5 rounded-full", className)} />;
}
