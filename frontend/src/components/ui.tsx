"use client";

import {
  AlertCircle,
  AlertTriangle,
  Ban,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CircleDashed,
  Clock,
  Flame,
  Loader2,
  Minus,
  Snowflake,
  Sun,
  X,
} from "lucide-react";
import {
  useEffect,
  useId,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";

import { cn, humanize } from "@/lib/format";

// ----------------------------------------------------------------------------- buttons
type Variant = "primary" | "secondary" | "ghost" | "danger";
const VARIANTS: Record<Variant, string> = {
  primary: "bg-brand-600 text-white hover:bg-brand-700 disabled:bg-brand-600/50",
  secondary: "bg-white text-ink border border-line hover:bg-slate-50 disabled:text-ink-2/60",
  ghost: "text-ink-2 hover:bg-slate-100 hover:text-ink",
  danger: "bg-red-600 text-white hover:bg-red-700 disabled:bg-red-600/50",
};

export function Button({
  variant = "primary",
  size = "md",
  busy,
  className,
  children,
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md"; busy?: boolean }) {
  return (
    <button
      type="button"
      {...rest}
      disabled={disabled || busy}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-colors disabled:cursor-not-allowed",
        size === "sm" ? "h-8 px-2.5 text-xs" : "h-9 px-3.5 text-sm",
        VARIANTS[variant],
        className,
      )}
    >
      {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

// ----------------------------------------------------------------------------- layout
export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return <div className={cn("rounded-xl border border-line bg-white shadow-sm", className)}>{children}</div>;
}

export function CardHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line px-4 py-3">
      <div>
        <h2 className="text-sm font-semibold text-ink">{title}</h2>
        {subtitle && <p className="mt-0.5 text-xs text-ink-2">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-ink-2">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function StatTile({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "good" | "warn" }) {
  return (
    <Card className="px-4 py-3">
      <p className="text-xs font-medium text-ink-2">{label}</p>
      <p className={cn("mt-1 text-2xl font-semibold text-ink", tone === "good" && "text-[#006c10]")}>{value}</p>
      {hint && <p className="mt-0.5 text-xs text-ink-2">{hint}</p>}
    </Card>
  );
}

// ----------------------------------------------------------------------------- feedback
export function Spinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div role="status" className="flex items-center justify-center gap-2 py-10 text-sm text-ink-2">
      <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {label}
    </div>
  );
}

export function ErrorBanner({ message, onRetry }: { message: string | null; onRetry?: () => void }) {
  if (!message) return null;
  return (
    <div role="alert" className="mb-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <span className="flex-1">{message}</span>
      {onRetry && (
        <button type="button" className="font-medium underline" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}

export function Notice({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "warn" | "good" }) {
  const styles = {
    info: "border-brand-100 bg-brand-50 text-brand-900",
    warn: "border-amber-200 bg-amber-50 text-amber-900",
    good: "border-green-200 bg-green-50 text-green-900",
  }[tone];
  const Icon = tone === "warn" ? AlertTriangle : tone === "good" ? CheckCircle2 : AlertCircle;
  return (
    <div className={cn("flex items-start gap-2 rounded-lg border px-3 py-2 text-sm", styles)}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <div className="flex-1">{children}</div>
    </div>
  );
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="px-4 py-12 text-center">
      <p className="text-sm font-medium text-ink">{title}</p>
      {children && <div className="mt-1 text-sm text-ink-2">{children}</div>}
    </div>
  );
}

// ----------------------------------------------------------------------------- forms
export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: (id: string) => ReactNode }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-xs font-medium text-ink-2">
        {label}
      </label>
      {children(id)}
      {hint && <p className="text-xs text-ink-2">{hint}</p>}
    </div>
  );
}

const control =
  "h-9 w-full rounded-lg border border-line bg-white px-3 text-sm text-ink placeholder:text-ink-2/70 focus:border-brand-500 focus:outline-none disabled:bg-slate-50";

export function Input({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...rest} className={cn(control, className)} />;
}

export function Textarea({ className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...rest} className={cn(control, "h-auto min-h-20 py-2", className)} />;
}

export function Select({ className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select {...rest} className={cn(control, "pr-8", className)}>
      {children}
    </select>
  );
}

// ----------------------------------------------------------------------------- modal
export function Modal({
  open,
  title,
  onClose,
  children,
  footer,
  wide,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/30 p-0 sm:items-center sm:p-4" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onClick={(e) => e.stopPropagation()}
        className={cn(
          "flex max-h-[92vh] w-full flex-col rounded-t-2xl bg-white shadow-xl sm:rounded-2xl",
          wide ? "sm:max-w-3xl" : "sm:max-w-lg",
        )}
      >
        <div className="flex items-center justify-between border-b border-line px-5 py-3">
          <h2 className="text-base font-semibold text-ink">{title}</h2>
          <button type="button" aria-label="Close" onClick={onClose} className="rounded-md p-1 text-ink-2 hover:bg-slate-100">
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="overflow-y-auto px-5 py-4">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-line px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
}

// ----------------------------------------------------------------------------- table + pagination
export function Table({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={cn("overflow-x-auto", className)}>
      <table className="w-full min-w-[640px] border-collapse text-left text-sm">{children}</table>
    </div>
  );
}

export function Th({ children, className }: { children?: ReactNode; className?: string }) {
  return (
    <th className={cn("border-b border-line bg-slate-50 px-3 py-2 text-xs font-medium whitespace-nowrap text-ink-2", className)}>
      {children}
    </th>
  );
}

export function Td({ children, className, colSpan }: { children?: ReactNode; className?: string; colSpan?: number }) {
  return (
    <td colSpan={colSpan} className={cn("border-b border-line px-3 py-2 align-top", className)}>
      {children}
    </td>
  );
}

export function Pagination({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="flex items-center justify-between px-4 py-3 text-xs text-ink-2">
      <span className="tabular">
        {total === 0 ? "0 results" : `${(page - 1) * pageSize + 1}–${Math.min(page * pageSize, total)} of ${total}`}
      </span>
      <div className="flex items-center gap-1">
        <Button variant="secondary" size="sm" aria-label="Previous page" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          <ChevronLeft className="h-3.5 w-3.5" />
        </Button>
        <span className="tabular px-2">
          {page} / {pages}
        </span>
        <Button variant="secondary" size="sm" aria-label="Next page" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          <ChevronRight className="h-3.5 w-3.5" />
        </Button>
      </div>
    </div>
  );
}

// ----------------------------------------------------------------------------- badges (icon + label, never color alone)
function Pill({ className, icon, children }: { className: string; icon?: ReactNode; children: ReactNode }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap", className)}>
      {icon}
      {children}
    </span>
  );
}

export function CategoryBadge({ category, score }: { category: string; score?: number | null }) {
  const map: Record<string, [string, ReactNode]> = {
    HOT: ["bg-red-50 text-red-700 ring-1 ring-red-200", <Flame key="i" className="h-3 w-3" aria-hidden />],
    WARM: ["bg-amber-50 text-amber-800 ring-1 ring-amber-200", <Sun key="i" className="h-3 w-3" aria-hidden />],
    COLD: ["bg-sky-50 text-sky-800 ring-1 ring-sky-200", <Snowflake key="i" className="h-3 w-3" aria-hidden />],
    UNSCORED: ["bg-slate-100 text-slate-600", <Minus key="i" className="h-3 w-3" aria-hidden />],
  };
  const [cls, icon] = map[category] ?? map.UNSCORED;
  return (
    <Pill className={cls} icon={icon}>
      {category === "UNSCORED" ? "Unscored" : humanize(category)}
      {score !== undefined && score !== null && category !== "UNSCORED" && <span className="tabular opacity-80">· {score}</span>}
    </Pill>
  );
}

export function EligibilityBadge({ status }: { status: string }) {
  const map: Record<string, [string, ReactNode, string]> = {
    ELIGIBLE: ["bg-green-50 text-green-800 ring-1 ring-green-200", <CheckCircle2 key="i" className="h-3 w-3" aria-hidden />, "Eligible"],
    PENDING_CONSENT: ["bg-amber-50 text-amber-800 ring-1 ring-amber-200", <Clock key="i" className="h-3 w-3" aria-hidden />, "Consent pending"],
    DO_NOT_CONTACT: ["bg-red-50 text-red-700 ring-1 ring-red-200", <Ban key="i" className="h-3 w-3" aria-hidden />, "Do not contact"],
    INVALID_NUMBER: ["bg-slate-100 text-slate-700", <AlertTriangle key="i" className="h-3 w-3" aria-hidden />, "Invalid number"],
  };
  const [cls, icon, label] = map[status] ?? ["bg-slate-100 text-slate-700", null, humanize(status)];
  return (
    <Pill className={cls} icon={icon}>
      {label}
    </Pill>
  );
}

const STATUS_STYLE: Record<string, string> = {
  COMPLETED: "bg-green-50 text-green-800 ring-1 ring-green-200",
  IN_PROGRESS: "bg-brand-50 text-brand-700 ring-1 ring-brand-100",
  RINGING: "bg-brand-50 text-brand-700 ring-1 ring-brand-100",
  INITIATED: "bg-brand-50 text-brand-700 ring-1 ring-brand-100",
  QUEUED: "bg-slate-100 text-slate-700",
  NO_ANSWER: "bg-slate-100 text-slate-700",
  BUSY: "bg-amber-50 text-amber-800 ring-1 ring-amber-200",
  FAILED: "bg-red-50 text-red-700 ring-1 ring-red-200",
  CANCELED: "bg-slate-100 text-slate-600",
  ACTIVE: "bg-green-50 text-green-800 ring-1 ring-green-200",
  PAUSED: "bg-amber-50 text-amber-800 ring-1 ring-amber-200",
  DRAFT: "bg-slate-100 text-slate-700",
  STOPPED: "bg-red-50 text-red-700 ring-1 ring-red-200",
};

export function StatusBadge({ status }: { status: string }) {
  const live = ["IN_PROGRESS", "RINGING", "INITIATED", "QUEUED"].includes(status);
  return (
    <Pill
      className={STATUS_STYLE[status] ?? "bg-slate-100 text-slate-700"}
      icon={live ? <CircleDashed className="h-3 w-3 animate-spin" aria-hidden /> : undefined}
    >
      {humanize(status)}
    </Pill>
  );
}

export function OutcomeBadge({ outcome }: { outcome: string | null }) {
  if (!outcome) return <span className="text-ink-2">—</span>;
  const good = ["QUALIFIED_LEAD", "INTERESTED"].includes(outcome);
  const bad = ["DO_NOT_CONTACT", "FAILED"].includes(outcome);
  return (
    <Pill
      className={
        good ? "bg-green-50 text-green-800 ring-1 ring-green-200" : bad ? "bg-red-50 text-red-700 ring-1 ring-red-200" : "bg-slate-100 text-slate-700"
      }
    >
      {humanize(outcome)}
    </Pill>
  );
}
