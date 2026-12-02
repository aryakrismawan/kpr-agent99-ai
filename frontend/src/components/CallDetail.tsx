"use client";

import { Bot, User as UserIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { MANAGERS, useAuth } from "@/lib/auth";
import { fmtDateTime, fmtDuration, fmtIDR, fmtUSD, humanize } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import type { CallDetail } from "@/lib/types";
import { leadHref } from "@/lib/routes";

import { Button, CategoryBadge, ErrorBanner, Modal, OutcomeBadge, Spinner, StatusBadge } from "./ui";

const FIELDS: [string, string, (v: unknown) => string][] = [
  ["mortgage_status", "Mortgage status", (v) => humanize(String(v))],
  ["mortgage_bank", "Bank", (v) => String(v)],
  ["mortgage_duration_years", "Running for", (v) => `${v} yrs`],
  ["remaining_tenure_years", "Remaining tenure", (v) => `${v} yrs`],
  ["monthly_installment", "Monthly installment", (v) => fmtIDR(Number(v))],
  ["outstanding_balance", "Outstanding balance", (v) => fmtIDR(Number(v))],
  ["interest_rate", "Interest rate", (v) => `${v}%`],
  ["interest_type", "Rate type", (v) => humanize(String(v))],
  ["customer_interest", "Interest", (v) => humanize(String(v))],
  ["follow_up_consent", "Follow-up consent", (v) => (v ? "Yes" : "No")],
  ["preferred_callback_time", "Preferred time", (v) => fmtDateTime(String(v))],
  ["wants_human", "Asked for human", (v) => (v ? "Yes" : "No")],
  ["do_not_contact", "Do-not-contact request", (v) => (v ? "Yes" : "No")],
];

export function CallDetailModal({ callId, onClose, onChanged }: { callId: number | null; onClose: () => void; onChanged?: () => void }) {
  const { can } = useAuth();
  const [polling, setPolling] = useState(true);
  const { data, error, loading, reload } = useApi(
    () => (callId ? api.get<CallDetail>(`/calls/${callId}`) : Promise.resolve(null)),
    [callId],
    { pollMs: polling ? 3000 : undefined },
  );
  const action = useAction();
  const live = !!data && ["QUEUED", "INITIATED", "RINGING", "IN_PROGRESS"].includes(data.call_status);
  // Refresh while the call is live, or while an answered call still awaits its transcript.
  const waiting = live || (!!data && data.call_status === "COMPLETED" && data.call_outcome === "PENDING");
  useEffect(() => setPolling(callId !== null && (data === null || waiting)), [callId, data, waiting]);

  async function act(path: string) {
    if (await action.run(() => api.post(path))) {
      await reload();
      onChanged?.();
    }
  }

  const x = (data?.extracted_data ?? {}) as Record<string, unknown>;
  const evidence = (x.evidence ?? {}) as Record<string, string>;

  return (
    <Modal open={callId !== null} title={`Call #${callId ?? ""}`} onClose={onClose} wide
      footer={
        data && can(...MANAGERS) ? (
          <>
            {live && (
              <Button variant="danger" busy={action.busy} onClick={() => act(`/calls/${data.id}/end`)}>
                End call
              </Button>
            )}
            {!live && (
              <Button variant="secondary" busy={action.busy} onClick={() => act(`/calls/${data.id}/retry`)}>
                Call again
              </Button>
            )}
          </>
        ) : undefined
      }
    >
      <ErrorBanner message={error || action.error} />
      {loading && !data ? (
        <Spinner />
      ) : (
        data && (
          <div className="space-y-4 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge status={data.call_status} />
              <OutcomeBadge outcome={data.call_outcome} />
              {typeof x.lead_category === "string" && <CategoryBadge category={x.lead_category} score={x.lead_score as number} />}
              {data.is_callback && <span className="text-xs text-ink-2">Scheduled callback</span>}
            </div>
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-4">
              <Info label="Lead">
                <Link href={leadHref(data.lead_id)} className="text-brand-700 hover:underline">
                  {data.lead_name}
                </Link>
              </Info>
              <Info label="Campaign">{data.campaign_name ?? "Manual call"}</Info>
              <Info label="Started">{fmtDateTime(data.started_at ?? data.created_at)}</Info>
              <Info label="Duration">{fmtDuration(data.call_duration)}</Info>
              <Info label="Language">{data.language_detected?.toUpperCase() ?? "—"}</Info>
              <Info label="Attempt">#{data.attempt_number}</Info>
              <Info label="Provider">{data.provider}</Info>
              <Info label="Est. cost">{fmtUSD(data.estimated_cost_usd, 3)}</Info>
            </dl>
            {data.failure_reason && <p className="text-xs text-red-700">Failure: {data.failure_reason}</p>}
            {data.summary && (
              <section>
                <h3 className="mb-1 text-xs font-semibold text-ink-2 uppercase">Summary</h3>
                <p className="text-ink">{data.summary}</p>
              </section>
            )}
            {data.extracted_data && (
              <section>
                <h3 className="mb-1 text-xs font-semibold text-ink-2 uppercase">
                  Extracted data{" "}
                  <span className="font-normal normal-case">
                    ({String(x.extraction_method ?? "rules")}, confidence {Math.round((data.confidence_score ?? 0) * 100)}%)
                  </span>
                </h3>
                <dl className="grid gap-x-4 gap-y-1.5 sm:grid-cols-2">
                  {FIELDS.filter(([k]) => x[k] !== null && x[k] !== undefined && x[k] !== "UNKNOWN" && x[k] !== false).map(([k, label, fmt]) => (
                    <div key={k} className="flex justify-between gap-3 border-b border-line py-1">
                      <dt className="text-ink-2">{label}</dt>
                      <dd className="text-right">
                        <span className="font-medium text-ink">{fmt(x[k])}</span>
                        {evidence[k] && <span className="block text-xs text-ink-2 italic">“{evidence[k]}”</span>}
                      </dd>
                    </div>
                  ))}
                </dl>
                {data.score_breakdown && Object.keys(data.score_breakdown).length > 0 && (
                  <p className="mt-2 text-xs text-ink-2">
                    Score:{" "}
                    {Object.entries(data.score_breakdown)
                      .map(([k, v]) => `${humanize(k)} +${v}`)
                      .join(" · ")}
                  </p>
                )}
              </section>
            )}
            <section>
              <h3 className="mb-2 text-xs font-semibold text-ink-2 uppercase">Transcript</h3>
              {data.transcript && data.transcript.length > 0 ? (
                <ol className="space-y-2" aria-label="Transcript">
                  {data.transcript.map((t, i) => (
                    <li key={i} className={t.role === "agent" ? "flex gap-2" : "flex flex-row-reverse gap-2"}>
                      <span
                        className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full ${t.role === "agent" ? "bg-brand-50 text-brand-700" : "bg-slate-100 text-ink-2"}`}
                        aria-label={t.role === "agent" ? "AI agent" : "Customer"}
                      >
                        {t.role === "agent" ? <Bot className="h-3.5 w-3.5" /> : <UserIcon className="h-3.5 w-3.5" />}
                      </span>
                      <p
                        className={`max-w-[80%] rounded-xl px-3 py-2 ${t.role === "agent" ? "bg-brand-50 text-ink" : "bg-slate-100 text-ink"}`}
                      >
                        {t.text || <em className="text-ink-2">(silence)</em>}
                      </p>
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="text-ink-2">{live ? "Call in progress — transcript will appear when the call ends." : "No transcript for this call."}</p>
              )}
            </section>
          </div>
        )
      )}
    </Modal>
  );
}

function Info({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-ink-2">{label}</dt>
      <dd className="text-ink">{children}</dd>
    </div>
  );
}
