"use client";

import { ArrowLeft, Ban, CalendarPlus, PhoneOutgoing, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent, type ReactNode } from "react";

import { CallDetailModal } from "@/components/CallDetail";
import { ScheduleConsultationForm } from "@/components/ScheduleConsultation";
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
  Select,
  Spinner,
  StatusBadge,
  Table,
  Td,
  Textarea,
  Th,
} from "@/components/ui";
import { api } from "@/lib/api";
import { MANAGERS, STAFF, useAuth } from "@/lib/auth";
import { fmtDateTime, fmtDuration, fmtIDR, fmtNum, humanize } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useAgents, useSettings } from "@/lib/settings";
import type { LeadDetail } from "@/lib/types";

const FOLLOW_UP = ["NEW", "ASSIGNED", "CONTACTED", "CONSULTATION_SCHEDULED", "CONSULTATION_DONE", "CONVERTED", "LOST"];

export default function LeadDetailPage() {
  return (
    <Suspense fallback={<Spinner />}>
      <LeadDetailView />
    </Suspense>
  );
}

function LeadDetailView() {
  const id = useSearchParams().get("id") ?? "";
  const { can } = useAuth();
  const { data: lead, error, loading, reload } = useApi(
    () => (id ? api.get<LeadDetail>(`/leads/${id}`) : Promise.reject(new Error("Lead not found"))),
    [id],
  );
  const { data: settings } = useSettings();
  const action = useAction();
  const [callId, setCallId] = useState<number | null>(null);
  const [modal, setModal] = useState<"consent" | "dnc" | "callback" | null>(null);

  if (loading && !lead) return <Spinner />;
  if (!lead) return <ErrorBanner message={error ?? "Lead not found"} onRetry={reload} />;

  const mock = settings?.voice_provider === "mock";
  const eligible = lead.contact_eligibility_status === "ELIGIBLE";

  async function callNow() {
    const ok = await action.run(async () => {
      const call = await api.post<{ id: number }>("/calls", { lead_id: lead!.id, ignore_window: mock });
      setCallId(call.id);
    });
    if (ok) void reload();
  }

  return (
    <>
      <Link href="/leads" className="mb-3 inline-flex items-center gap-1 text-sm text-ink-2 hover:text-ink">
        <ArrowLeft className="h-4 w-4" aria-hidden /> Leads
      </Link>
      <PageHeader
        title={lead.full_name}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <span className="tabular">{lead.phone_number ?? lead.phone_masked}</span>
            <EligibilityBadge status={lead.contact_eligibility_status} />
            <CategoryBadge category={lead.lead_category} score={lead.lead_score} />
          </span>
        }
        actions={
          <>
            {can(...MANAGERS) && (
              <Button onClick={callNow} busy={action.busy} disabled={!eligible} title={eligible ? undefined : "Lead is not eligible for contact"}>
                <PhoneOutgoing className="h-4 w-4" aria-hidden /> {mock ? "Simulate call (mock)" : "Call now"}
              </Button>
            )}
            {can(...STAFF) && (
              <Button variant="secondary" onClick={() => setModal("callback")} disabled={lead.do_not_contact}>
                <CalendarPlus className="h-4 w-4" aria-hidden /> Schedule consultation
              </Button>
            )}
            {can(...MANAGERS) && !lead.do_not_contact && (
              <Button variant="secondary" onClick={() => setModal("consent")}>
                <ShieldCheck className="h-4 w-4" aria-hidden /> Record consent
              </Button>
            )}
            {can(...STAFF) && !lead.do_not_contact && (
              <Button variant="danger" onClick={() => setModal("dnc")}>
                <Ban className="h-4 w-4" aria-hidden /> Do not contact
              </Button>
            )}
          </>
        }
      />
      <ErrorBanner message={error || action.error} />
      {lead.do_not_contact && (
        <div className="mb-4">
          <Notice tone="warn">This number is on the Do-Not-Contact list. It is excluded from all campaigns and cannot be called.</Notice>
        </div>
      )}
      {lead.contact_eligibility_status === "PENDING_CONSENT" && (
        <div className="mb-4">
          <Notice tone="info">No documented telemarketing consent. Record consent (with its source) before this lead can be called.</Notice>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Mortgage profile" subtitle="Values confirmed by the customer. Blank = not provided (never guessed)." />
          <dl className="grid gap-x-6 gap-y-3 p-4 text-sm sm:grid-cols-3">
            <Item label="Mortgage status">{humanize(lead.mortgage_status)}</Item>
            <Item label="Bank">{lead.mortgage_bank ?? "—"}</Item>
            <Item label="Running for">{fmtNum(lead.mortgage_duration, " yrs")}</Item>
            <Item label="Remaining tenure">{fmtNum(lead.remaining_tenure, " yrs")}</Item>
            <Item label="Monthly installment">{fmtIDR(lead.monthly_installment)}</Item>
            <Item label="Outstanding balance">{fmtIDR(lead.outstanding_balance)}</Item>
            <Item label="Interest rate">{lead.interest_rate !== null ? `${lead.interest_rate}%` : "—"}</Item>
            <Item label="Rate type">{humanize(lead.interest_type)}</Item>
            <Item label="Interest">{humanize(lead.customer_interest)}</Item>
            <Item label="Follow-up consent">{lead.follow_up_consent === null ? "—" : lead.follow_up_consent ? "Yes" : "No"}</Item>
            <Item label="Preferred time">{fmtDateTime(lead.preferred_callback_time)}</Item>
            <Item label="Language">{lead.language_preference === "auto" ? "Auto-detect" : lead.language_preference.toUpperCase()}</Item>
          </dl>
          {lead.qualifications[0] && (
            <p className="border-t border-line px-4 py-3 text-xs text-ink-2">
              Latest score {lead.qualifications[0].lead_score}:{" "}
              {Object.entries(lead.qualifications[0].score_breakdown)
                .map(([k, v]) => `${humanize(k)} +${v}`)
                .join(" · ") || "no scoring factors"}
            </p>
          )}
        </Card>
        <FollowUpCard lead={lead} onSaved={reload} />
      </div>

      <Card className="mt-4">
        <CardHeader title="Call history" subtitle={`${lead.calls.length} call${lead.calls.length === 1 ? "" : "s"}`} />
        <Table>
          <thead>
            <tr>
              <Th>When</Th>
              <Th>Status</Th>
              <Th>Outcome</Th>
              <Th>Duration</Th>
              <Th>Summary</Th>
            </tr>
          </thead>
          <tbody>
            {lead.calls.map((c) => (
              <tr key={c.id} className="cursor-pointer hover:bg-slate-50" onClick={() => setCallId(c.id)}>
                <Td className="whitespace-nowrap">
                  <button type="button" className="text-brand-700 hover:underline" onClick={() => setCallId(c.id)}>
                    {fmtDateTime(c.started_at ?? c.created_at)}
                  </button>
                </Td>
                <Td>
                  <StatusBadge status={c.call_status} />
                </Td>
                <Td>
                  <OutcomeBadge outcome={c.call_outcome} />
                </Td>
                <Td className="tabular">{fmtDuration(c.call_duration)}</Td>
                <Td className="max-w-md text-ink-2">{c.summary ?? c.failure_reason ?? "—"}</Td>
              </tr>
            ))}
            {lead.calls.length === 0 && (
              <tr>
                <Td colSpan={5} className="text-center text-ink-2">
                  Not called yet.
                </Td>
              </tr>
            )}
          </tbody>
        </Table>
      </Card>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader title="Callbacks & consultations" />
          <ul className="divide-y divide-line text-sm">
            {lead.callbacks.map((cb) => (
              <li key={cb.id} className="px-4 py-2.5">
                <p className="font-medium text-ink">
                  {cb.callback_type === "HUMAN_CONSULTATION" ? "Consultation" : "AI recall"} · {fmtDateTime(cb.scheduled_at)}
                </p>
                <p className="text-xs text-ink-2">
                  {humanize(cb.callback_status)}
                  {cb.assigned_agent_name && ` · ${cb.assigned_agent_name}`}
                </p>
                {cb.notes && <p className="mt-0.5 text-xs text-ink-2">{cb.notes}</p>}
              </li>
            ))}
            {lead.callbacks.length === 0 && <li className="px-4 py-6 text-center text-ink-2">None scheduled.</li>}
          </ul>
        </Card>
        <Card>
          <CardHeader title="Consent record" subtitle="Audit trail of lawful basis (UU PDP)" />
          <ul className="divide-y divide-line text-sm">
            {lead.consents.map((c) => (
              <li key={c.id} className="px-4 py-2.5">
                <p className="font-medium text-ink">
                  {humanize(c.consent_type)}: {humanize(c.consent_status)}
                  {c.revoked_at && c.consent_status === "GRANTED" && <span className="text-xs font-normal text-ink-2"> (superseded)</span>}
                </p>
                <p className="text-xs text-ink-2">
                  {c.consent_source} · {fmtDateTime(c.recorded_at)}
                </p>
              </li>
            ))}
            {lead.consents.length === 0 && <li className="px-4 py-6 text-center text-ink-2">No consent recorded.</li>}
          </ul>
        </Card>
        <NotesCard lead={lead} onAdded={reload} />
      </div>

      <CallDetailModal callId={callId} onClose={() => setCallId(null)} onChanged={reload} />
      <ConsentModal open={modal === "consent"} leadId={lead.id} onClose={() => setModal(null)} onDone={reload} />
      <DncModal open={modal === "dnc"} leadId={lead.id} onClose={() => setModal(null)} onDone={reload} />
      <CallbackModal open={modal === "callback"} leadId={lead.id} onClose={() => setModal(null)} onDone={reload} />
    </>
  );
}

function Item({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-ink-2">{label}</dt>
      <dd className="mt-0.5 font-medium text-ink">{children}</dd>
    </div>
  );
}

function FollowUpCard({ lead, onSaved }: { lead: LeadDetail; onSaved: () => void }) {
  const { can, user } = useAuth();
  const { data: agents } = useAgents();
  const { busy, error, run } = useAction();
  const editable = can(...STAFF);
  const salesOnly = user?.role === "sales_agent";

  async function patch(body: Record<string, unknown>) {
    if (await run(() => api.patch(`/leads/${lead.id}`, body))) onSaved();
  }

  return (
    <Card>
      <CardHeader title="Follow-up" />
      <div className="space-y-3 p-4">
        <ErrorBanner message={error} />
        <Field label="Assigned sales rep">
          {(id) => (
            <Select
              id={id}
              disabled={!editable || salesOnly || busy}
              value={lead.assigned_agent_id ?? ""}
              onChange={(e) => patch({ assigned_agent_id: e.target.value ? Number(e.target.value) : null })}
            >
              <option value="">Unassigned</option>
              {(agents ?? [])
                .filter((a) => a.role !== "viewer")
                .map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
            </Select>
          )}
        </Field>
        <Field label="Follow-up status">
          {(id) => (
            <Select id={id} disabled={!editable || busy} value={lead.follow_up_status} onChange={(e) => patch({ follow_up_status: e.target.value })}>
              {FOLLOW_UP.map((s) => (
                <option key={s} value={s}>
                  {humanize(s)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <p className="text-xs text-ink-2">
          Source: {lead.source ?? "—"} · Added {fmtDateTime(lead.created_at)}
          {lead.mock_scenario && ` · Mock scenario: ${lead.mock_scenario}`}
        </p>
      </div>
    </Card>
  );
}

function NotesCard({ lead, onAdded }: { lead: LeadDetail; onAdded: () => void }) {
  const { can } = useAuth();
  const [text, setText] = useState("");
  const { busy, error, run } = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (await run(() => api.post(`/leads/${lead.id}/notes`, { text }))) {
      setText("");
      onAdded();
    }
  }
  return (
    <Card>
      <CardHeader title="Notes" />
      {can(...STAFF) && (
        <form onSubmit={submit} className="space-y-2 border-b border-line p-3">
          <ErrorBanner message={error} />
          <Textarea aria-label="New note" placeholder="Add a note…" required value={text} onChange={(e) => setText(e.target.value)} />
          <div className="flex justify-end">
            <Button type="submit" size="sm" busy={busy} disabled={!text.trim()}>
              Add note
            </Button>
          </div>
        </form>
      )}
      <ul className="max-h-72 divide-y divide-line overflow-y-auto text-sm">
        {lead.notes.map((n) => (
          <li key={n.id} className="px-4 py-2.5">
            <p className="whitespace-pre-wrap text-ink">{n.text}</p>
            <p className="mt-0.5 text-xs text-ink-2">
              {n.author_name} · {fmtDateTime(n.created_at)}
            </p>
          </li>
        ))}
        {lead.notes.length === 0 && <li className="px-4 py-6 text-center text-ink-2">No notes.</li>}
      </ul>
    </Card>
  );
}

function ConsentModal({ open, leadId, onClose, onDone }: { open: boolean; leadId: number; onClose: () => void; onDone: () => void }) {
  const [form, setForm] = useState({ consent_type: "TELEMARKETING_CALL", consent_status: "GRANTED", consent_source: "" });
  const { busy, error, run } = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (await run(() => api.post(`/leads/${leadId}/consent`, form))) {
      setForm((f) => ({ ...f, consent_source: "" }));
      onDone();
      onClose();
    }
  }
  return (
    <Modal open={open} title="Record consent" onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <ErrorBanner message={error} />
        <div className="grid grid-cols-2 gap-3">
          <Field label="Consent type">
            {(id) => (
              <Select id={id} value={form.consent_type} onChange={(e) => setForm({ ...form, consent_type: e.target.value })}>
                <option value="TELEMARKETING_CALL">Telemarketing call</option>
                <option value="AI_CALL">AI-voiced call</option>
                <option value="FOLLOW_UP_CONTACT">Follow-up contact</option>
                <option value="RECORDING">Call recording</option>
              </Select>
            )}
          </Field>
          <Field label="Status">
            {(id) => (
              <Select id={id} value={form.consent_status} onChange={(e) => setForm({ ...form, consent_status: e.target.value })}>
                <option value="GRANTED">Granted</option>
                <option value="REVOKED">Revoked</option>
              </Select>
            )}
          </Field>
        </div>
        <Field label="Source / evidence" hint="Required. Where, when and how the customer gave or withdrew consent.">
          {(id) => <Input id={id} required minLength={3} value={form.consent_source} onChange={(e) => setForm({ ...form, consent_source: e.target.value })} />}
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" busy={busy}>
            Save
          </Button>
        </div>
      </form>
    </Modal>
  );
}

function DncModal({ open, leadId, onClose, onDone }: { open: boolean; leadId: number; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState("Customer requested no further contact");
  const { busy, error, run } = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (await run(() => api.post(`/leads/${leadId}/do-not-contact`, { reason }))) {
      onDone();
      onClose();
    }
  }
  return (
    <Modal open={open} title="Add to Do-Not-Contact list" onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <Notice tone="warn">
          This immediately revokes calling consent, removes the lead from all campaigns and cancels pending AI recalls. The number stays
          suppressed even if the lead is deleted or re-imported.
        </Notice>
        <ErrorBanner message={error} />
        <Field label="Reason">{(id) => <Input id={id} required value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="danger" busy={busy}>
            Confirm
          </Button>
        </div>
      </form>
    </Modal>
  );
}

function CallbackModal({ open, leadId, onClose, onDone }: { open: boolean; leadId: number; onClose: () => void; onDone: () => void }) {
  return (
    <Modal open={open} title="Schedule human consultation" onClose={onClose}>
      <ScheduleConsultationForm leadId={leadId} onClose={onClose} onDone={onDone} />
    </Modal>
  );
}
