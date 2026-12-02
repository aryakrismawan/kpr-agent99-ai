"use client";

import { ArrowLeft, Pause, Pencil, Play, Square, UserPlus, Zap } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { CampaignForm, campaignDefaults, type CampaignInput } from "@/components/CampaignForm";
import {
  Button,
  Card,
  CardHeader,
  CategoryBadge,
  EligibilityBadge,
  ErrorBanner,
  Field,
  Input,
  Modal,
  Notice,
  OutcomeBadge,
  PageHeader,
  Pagination,
  Select,
  Spinner,
  StatTile,
  StatusBadge,
  Table,
  Td,
  Th,
} from "@/components/ui";
import { api } from "@/lib/api";
import { MANAGERS, useAuth } from "@/lib/auth";
import { DAY_NAMES, fmtDateTime, humanize } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useSettings } from "@/lib/settings";
import type { Campaign, CampaignLeadRow, Page } from "@/lib/types";
import { leadHref } from "@/lib/routes";

const CL_STATUSES = ["PENDING", "IN_PROGRESS", "RETRY_SCHEDULED", "CALLBACK_SCHEDULED", "DONE", "EXCLUDED"];

interface SimResult {
  initiated: number;
  completed: number;
  outcomes: Record<string, number>;
  skipped: Record<string, number>;
}

export default function CampaignDetailPage() {
  return (
    <Suspense fallback={<Spinner />}>
      <CampaignDetailView />
    </Suspense>
  );
}

function CampaignDetailView() {
  const id = useSearchParams().get("id") ?? "";
  const { can } = useAuth();
  const manager = can(...MANAGERS);
  const { data: c, error, loading, reload } = useApi(
    () => (id ? api.get<Campaign>(`/campaigns/${id}`) : Promise.reject(new Error("Campaign not found"))),
    [id],
    { pollMs: 5000 },
  );
  const { data: settings } = useSettings();
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const leads = useApi(
    () =>
      id
        ? api.get<Page<CampaignLeadRow>>(`/campaigns/${id}/leads`, { status, page, page_size: 20 })
        : Promise.reject(new Error("Campaign not found")),
    [id, status, page],
  );
  const action = useAction();
  const [editing, setEditing] = useState(false);
  const [simOpen, setSimOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  if (loading && !c) return <Spinner />;
  if (!c) return <ErrorBanner message={error ?? "Campaign not found"} onRetry={reload} />;

  const refresh = () => {
    void reload();
    void leads.reload();
  };

  async function control(act: "start" | "pause" | "stop") {
    if (act === "stop" && !window.confirm("Stop this campaign? Pending leads will not be called.")) return;
    if (await action.run(() => api.post(`/campaigns/${c!.id}/${act}`))) {
      setNotice(null);
      refresh();
    }
  }

  async function assignAll() {
    let msg = "";
    const ok = await action.run(async () => {
      const r = await api.post<{ assigned: number; skipped: { reason: string }[] }>(`/campaigns/${c!.id}/leads`, { all_eligible: true });
      msg = `Assigned ${r.assigned} eligible lead${r.assigned === 1 ? "" : "s"}${r.skipped.length ? ` · ${r.skipped.length} skipped (already assigned or ineligible)` : ""}.`;
    });
    if (ok) {
      setNotice(msg);
      refresh();
    }
  }

  async function runTick() {
    let msg = "";
    const ok = await action.run(async () => {
      const r = await api.post<{ queued: number; skipped: Record<string, number> }>("/scheduler/tick");
      const sk = Object.entries(r.skipped)
        .map(([k, v]) => `${humanize(k)} (${v})`)
        .join(", ");
      msg = `Scheduler queued ${r.queued} call${r.queued === 1 ? "" : "s"}${sk ? `; skipped: ${sk}` : ""}.`;
    });
    if (ok) {
      setNotice(msg);
      refresh();
    }
  }

  async function saveEdit(v: CampaignInput) {
    if (await action.run(() => api.patch(`/campaigns/${c!.id}`, { ...v, description: v.description || null }))) {
      setEditing(false);
      refresh();
    }
  }

  const s = c.stats;
  const closed = c.status === "STOPPED" || c.status === "COMPLETED";
  return (
    <>
      <Link href="/campaigns" className="mb-3 inline-flex items-center gap-1 text-sm text-ink-2 hover:text-ink">
        <ArrowLeft className="h-4 w-4" aria-hidden /> Campaigns
      </Link>
      <PageHeader
        title={c.campaign_name}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <StatusBadge status={c.status} />
            <span>
              {c.provider === "mock" ? "Mock provider" : c.provider} · {humanize(c.language_mode)} · {c.calling_start_time}–{c.calling_end_time}{" "}
              {c.timezone} · {c.calling_days.map((d) => DAY_NAMES[d]).join(", ")}
            </span>
          </span>
        }
        actions={
          manager && (
            <>
              {(c.status === "DRAFT" || c.status === "PAUSED") && (
                <Button onClick={() => control("start")} busy={action.busy}>
                  <Play className="h-4 w-4" aria-hidden /> {c.status === "PAUSED" ? "Resume" : "Start"}
                </Button>
              )}
              {c.status === "ACTIVE" && (
                <Button variant="secondary" onClick={() => control("pause")} busy={action.busy}>
                  <Pause className="h-4 w-4" aria-hidden /> Pause
                </Button>
              )}
              {!closed && (
                <Button variant="secondary" onClick={() => control("stop")} busy={action.busy}>
                  <Square className="h-4 w-4" aria-hidden /> Stop
                </Button>
              )}
              {!closed && (
                <Button variant="secondary" onClick={assignAll} busy={action.busy}>
                  <UserPlus className="h-4 w-4" aria-hidden /> Assign eligible leads
                </Button>
              )}
              {!closed && (
                <Button variant="secondary" onClick={() => setEditing(true)} disabled={!settings}>
                  <Pencil className="h-4 w-4" aria-hidden /> Edit
                </Button>
              )}
            </>
          )
        }
      />
      <ErrorBanner message={error || action.error} />
      {notice && (
        <div className="mb-4">
          <Notice tone="good">{notice}</Notice>
        </div>
      )}
      {c.description && <p className="mb-4 text-sm text-ink-2">{c.description}</p>}

      <section className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <StatTile label="Attempts today" value={`${s.attempts_today} / ${c.daily_call_limit}`} hint={`${s.remaining_today} remaining`} />
        <StatTile label="Active calls" value={`${s.active_calls} / ${c.max_concurrent_calls}`} hint="concurrency limit" />
        <StatTile label="Assigned leads" value={s.assigned_leads} hint={`${s.eligible_leads} waiting & eligible`} />
        <StatTile label="Calls placed" value={s.calls_total} hint={`${s.answered_total} answered`} />
        <StatTile label="Qualified" value={s.qualified_total} />
        <StatTile
          label="Calling window"
          value={s.in_calling_window ? "Open" : "Closed"}
          hint={s.in_calling_window ? "scheduler may dial now" : "no calls outside the window"}
        />
      </section>

      {manager && c.status === "ACTIVE" && (
        <Card className="mt-4">
          <CardHeader
            title="Dialing"
            subtitle={`Retries: up to ${c.max_retries} after ${c.retry_interval_minutes} min (busy: half). Callbacks are prioritised.`}
            actions={
              <>
                <Button variant="secondary" onClick={runTick} busy={action.busy}>
                  <Zap className="h-4 w-4" aria-hidden /> Run scheduler now
                </Button>
                {c.provider === "mock" && (
                  <Button onClick={() => setSimOpen(true)}>
                    <Play className="h-4 w-4" aria-hidden /> Simulate calls
                  </Button>
                )}
              </>
            }
          />
          <p className="px-4 py-3 text-xs text-ink-2">
            The scheduler also runs automatically. &ldquo;Run scheduler now&rdquo; obeys the calling window, daily limit and concurrency.
            {c.provider === "mock" && " Simulation runs mock calls immediately (ignoring the window) — no real phone calls are placed."}
          </p>
        </Card>
      )}

      <Card className="mt-4">
        <CardHeader
          title="Campaign leads"
          actions={
            <Select
              aria-label="Filter by status"
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setPage(1);
              }}
              className="w-48"
            >
              <option value="">All statuses</option>
              {CL_STATUSES.map((x) => (
                <option key={x} value={x}>
                  {humanize(x)}
                  {s.status_counts[x] ? ` (${s.status_counts[x]})` : ""}
                </option>
              ))}
            </Select>
          }
        />
        <ErrorBanner message={leads.error} />
        {leads.loading && !leads.data ? (
          <Spinner />
        ) : (
          <>
            <Table>
              <thead>
                <tr>
                  <Th>Lead</Th>
                  <Th>Queue status</Th>
                  <Th className="text-right">Attempts</Th>
                  <Th>Next attempt</Th>
                  <Th>Last outcome</Th>
                  <Th>Eligibility</Th>
                  <Th>Score</Th>
                </tr>
              </thead>
              <tbody>
                {leads.data?.items.map((r) => (
                  <tr key={r.id}>
                    <Td>
                      <Link href={leadHref(r.lead.id)} className="font-medium text-brand-700 hover:underline">
                        {r.lead.full_name}
                      </Link>
                    </Td>
                    <Td>
                      {humanize(r.status)}
                      {r.excluded_reason && <p className="text-xs text-ink-2">{humanize(r.excluded_reason)}</p>}
                    </Td>
                    <Td className="tabular text-right">{r.attempts}</Td>
                    <Td className="whitespace-nowrap">{fmtDateTime(r.next_attempt_at)}</Td>
                    <Td>
                      <OutcomeBadge outcome={r.last_outcome} />
                    </Td>
                    <Td>
                      <EligibilityBadge status={r.lead.contact_eligibility_status} />
                    </Td>
                    <Td>
                      <CategoryBadge category={r.lead.lead_category} score={r.lead.lead_score} />
                    </Td>
                  </tr>
                ))}
                {leads.data?.items.length === 0 && (
                  <tr>
                    <Td colSpan={7} className="text-center text-ink-2">
                      No leads{status ? " with this status" : " assigned yet"}.
                    </Td>
                  </tr>
                )}
              </tbody>
            </Table>
            {leads.data && <Pagination page={page} pageSize={20} total={leads.data.total} onPage={setPage} />}
          </>
        )}
      </Card>

      <Modal open={editing} title="Edit campaign" onClose={() => setEditing(false)} wide>
        {settings && (
          <CampaignForm
            initial={campaignDefaults(settings.defaults, c)}
            providers={settings.providers}
            busy={action.busy}
            error={action.error}
            submitLabel="Save changes"
            onSubmit={saveEdit}
            onCancel={() => setEditing(false)}
          />
        )}
      </Modal>
      <SimulateModal open={simOpen} campaignId={c.id} onClose={() => setSimOpen(false)} onDone={refresh} />
    </>
  );
}

function SimulateModal({ open, campaignId, onClose, onDone }: { open: boolean; campaignId: number; onClose: () => void; onDone: () => void }) {
  const [count, setCount] = useState(10);
  const [result, setResult] = useState<SimResult | null>(null);
  const { busy, error, run } = useAction();
  async function go() {
    await run(async () => {
      setResult(await api.post<SimResult>("/demo/simulate", { campaign_id: campaignId, count, ignore_window: true }));
      onDone();
    });
  }
  return (
    <Modal
      open={open}
      title="Simulate mock calls"
      onClose={() => {
        setResult(null);
        onClose();
      }}
      footer={
        <Button onClick={go} busy={busy}>
          Run simulation
        </Button>
      }
    >
      <div className="space-y-3 text-sm">
        <Notice tone="info">
          Runs calls through the mock provider: scripted bilingual conversations, signed webhooks, extraction, scoring and retry rules. Daily
          limit, concurrency, consent and DNC checks still apply.
        </Notice>
        <ErrorBanner message={error} />
        <Field label="Number of calls (1–200)">
          {(id) => <Input id={id} type="number" min={1} max={200} value={count} onChange={(e) => setCount(Number(e.target.value))} />}
        </Field>
        {result && (
          <div role="status" className="rounded-lg border border-line bg-slate-50 p-3">
            <p className="font-medium text-ink">
              {result.initiated} calls placed, {result.completed} finished.
            </p>
            <p className="mt-1 text-xs text-ink-2">
              {Object.entries(result.outcomes)
                .map(([k, v]) => `${humanize(k)}: ${v}`)
                .join(" · ") || "No calls were due."}
            </p>
            {Object.keys(result.skipped).length > 0 && (
              <p className="mt-1 text-xs text-ink-2">
                Skipped:{" "}
                {Object.entries(result.skipped)
                  .map(([k, v]) => `${humanize(k)} (${v})`)
                  .join(", ")}
              </p>
            )}
          </div>
        )}
      </div>
    </Modal>
  );
}
