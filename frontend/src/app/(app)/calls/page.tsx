"use client";

import { Search } from "lucide-react";
import { useState } from "react";

import { CallDetailModal } from "@/components/CallDetail";
import {
  Card,
  EmptyState,
  ErrorBanner,
  Input,
  OutcomeBadge,
  PageHeader,
  Pagination,
  Select,
  Spinner,
  StatusBadge,
  Table,
  Td,
  Th,
} from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDateTime, fmtDuration, fmtUSD, humanize } from "@/lib/format";
import { useApi, useDebounced } from "@/lib/hooks";
import type { Call, Campaign, Page } from "@/lib/types";

const STATUSES = ["QUEUED", "INITIATED", "RINGING", "IN_PROGRESS", "COMPLETED", "NO_ANSWER", "BUSY", "FAILED", "CANCELED"];
const OUTCOMES = [
  "QUALIFIED_LEAD",
  "INTERESTED",
  "NOT_INTERESTED",
  "NO_ACTIVE_MORTGAGE",
  "CALLBACK_REQUESTED",
  "DO_NOT_CONTACT",
  "NO_ANSWER",
  "BUSY",
  "VOICEMAIL",
  "FAILED",
  "INCOMPLETE",
  "WRONG_PERSON",
];
const PAGE_SIZE = 25;

export default function CallsPage() {
  const [f, setF] = useState({ q: "", call_status: "", call_outcome: "", language: "", campaign_id: "" });
  const [page, setPage] = useState(1);
  const [callId, setCallId] = useState<number | null>(null);
  const q = useDebounced(f.q);
  const query = { ...f, q };
  const { data, error, loading, reload } = useApi(
    () => api.get<Page<Call>>("/calls", { ...query, page, page_size: PAGE_SIZE }),
    [JSON.stringify(query), page],
    { pollMs: 10000 },
  );
  const { data: campaigns } = useApi(() => api.get<Campaign[]>("/campaigns"), []);
  const set = (k: keyof typeof f, v: string) => {
    setF((s) => ({ ...s, [k]: v }));
    setPage(1);
  };

  return (
    <>
      <PageHeader title="Call history" subtitle="Every attempt, with transcript, extracted data and outcome." />
      <ErrorBanner message={error} onRetry={reload} />
      <Card>
        <div className="grid gap-2 border-b border-line p-3 sm:grid-cols-2 lg:grid-cols-5">
          <div className="relative">
            <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-ink-2" aria-hidden />
            <Input aria-label="Search calls" placeholder="Lead name or summary…" className="pl-9" value={f.q} onChange={(e) => set("q", e.target.value)} />
          </div>
          <Select aria-label="Call status" value={f.call_status} onChange={(e) => set("call_status", e.target.value)}>
            <option value="">Any status</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {humanize(s)}
              </option>
            ))}
          </Select>
          <Select aria-label="Call outcome" value={f.call_outcome} onChange={(e) => set("call_outcome", e.target.value)}>
            <option value="">Any outcome</option>
            {OUTCOMES.map((s) => (
              <option key={s} value={s}>
                {humanize(s)}
              </option>
            ))}
          </Select>
          <Select aria-label="Language" value={f.language} onChange={(e) => set("language", e.target.value)}>
            <option value="">Any language</option>
            <option value="id">Indonesian</option>
            <option value="en">English</option>
          </Select>
          <Select aria-label="Campaign" value={f.campaign_id} onChange={(e) => set("campaign_id", e.target.value)}>
            <option value="">All campaigns</option>
            {campaigns?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.campaign_name}
              </option>
            ))}
          </Select>
        </div>
        {loading && !data ? (
          <Spinner />
        ) : data && data.items.length === 0 ? (
          <EmptyState title="No calls match these filters" />
        ) : (
          data && (
            <>
              <Table>
                <thead>
                  <tr>
                    <Th>When</Th>
                    <Th>Lead</Th>
                    <Th>Status</Th>
                    <Th>Outcome</Th>
                    <Th>Lang</Th>
                    <Th className="text-right">Duration</Th>
                    <Th className="text-right">Cost</Th>
                    <Th>Summary</Th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((c) => (
                    <tr key={c.id} className="cursor-pointer hover:bg-slate-50" onClick={() => setCallId(c.id)}>
                      <Td className="whitespace-nowrap">
                        <button type="button" className="text-brand-700 hover:underline" onClick={() => setCallId(c.id)}>
                          {fmtDateTime(c.started_at ?? c.created_at)}
                        </button>
                        <p className="text-xs text-ink-2">
                          #{c.id} · attempt {c.attempt_number}
                          {c.is_callback ? " · callback" : ""}
                        </p>
                      </Td>
                      <Td>
                        <span className="font-medium text-ink">{c.lead_name}</span>
                        <p className="tabular text-xs text-ink-2">{c.phone_masked}</p>
                      </Td>
                      <Td>
                        <StatusBadge status={c.call_status} />
                      </Td>
                      <Td>
                        <OutcomeBadge outcome={c.call_outcome} />
                      </Td>
                      <Td>{c.language_detected?.toUpperCase() ?? "—"}</Td>
                      <Td className="tabular text-right">{fmtDuration(c.call_duration)}</Td>
                      <Td className="tabular text-right">{fmtUSD(c.estimated_cost_usd, 3)}</Td>
                      <Td className="max-w-sm text-ink-2">
                        <span className="line-clamp-2">{c.summary ?? c.failure_reason ?? "—"}</span>
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
              <Pagination page={page} pageSize={PAGE_SIZE} total={data.total} onPage={setPage} />
            </>
          )
        )}
      </Card>
      <CallDetailModal callId={callId} onClose={() => setCallId(null)} onChanged={reload} />
    </>
  );
}
