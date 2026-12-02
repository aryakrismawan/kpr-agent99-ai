"use client";

import { CalendarPlus, Search } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { ScheduleConsultationForm } from "@/components/ScheduleConsultation";
import {
  Button,
  Card,
  CategoryBadge,
  EmptyState,
  ErrorBanner,
  Input,
  Modal,
  PageHeader,
  Pagination,
  Select,
  Spinner,
  Table,
  Td,
  Th,
} from "@/components/ui";
import { api } from "@/lib/api";
import { MANAGERS, STAFF, useAuth } from "@/lib/auth";
import { fmtDateTime, fmtIDR, humanize } from "@/lib/format";
import { useAction, useApi, useDebounced } from "@/lib/hooks";
import { useAgents } from "@/lib/settings";
import type { Lead, Page } from "@/lib/types";
import { leadHref } from "@/lib/routes";

const FOLLOW_UP = ["NEW", "ASSIGNED", "CONTACTED", "CONSULTATION_SCHEDULED", "CONSULTATION_DONE", "CONVERTED", "LOST"];
const PAGE_SIZE = 20;

export default function QualifiedLeadsPage() {
  const { can, user } = useAuth();
  const [f, setF] = useState({ q: "", lead_category: "", follow_up_status: "", assigned_agent_id: "" });
  const [page, setPage] = useState(1);
  const [scheduleFor, setScheduleFor] = useState<Lead | null>(null);
  const q = useDebounced(f.q);
  const query = { ...f, q };
  const { data, error, loading, reload } = useApi(
    () => api.get<Page<Lead>>("/qualified-leads", { ...query, page, page_size: PAGE_SIZE }),
    [JSON.stringify(query), page],
  );
  const { data: agents } = useAgents();
  const action = useAction();
  const reps = (agents ?? []).filter((a) => a.role !== "viewer");
  const set = (k: keyof typeof f, v: string) => {
    setF((s) => ({ ...s, [k]: v }));
    setPage(1);
  };

  async function patch(id: number, body: Record<string, unknown>) {
    if (await action.run(() => api.patch(`/leads/${id}`, body))) void reload();
  }

  return (
    <>
      <PageHeader
        title="Qualified leads"
        subtitle="HOT and WARM leads for human follow-up. Scores prioritise outreach; they are not credit or approval decisions."
      />
      <ErrorBanner message={error || action.error} onRetry={error ? reload : undefined} />
      <Card>
        <div className="grid gap-2 border-b border-line p-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="relative">
            <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-ink-2" aria-hidden />
            <Input aria-label="Search qualified leads" placeholder="Search…" className="pl-9" value={f.q} onChange={(e) => set("q", e.target.value)} />
          </div>
          <Select aria-label="Category" value={f.lead_category} onChange={(e) => set("lead_category", e.target.value)}>
            <option value="">Hot & warm</option>
            <option value="HOT">Hot only</option>
            <option value="WARM">Warm only</option>
          </Select>
          <Select aria-label="Follow-up status" value={f.follow_up_status} onChange={(e) => set("follow_up_status", e.target.value)}>
            <option value="">Any follow-up status</option>
            {FOLLOW_UP.map((s) => (
              <option key={s} value={s}>
                {humanize(s)}
              </option>
            ))}
          </Select>
          <Select aria-label="Assigned rep" value={f.assigned_agent_id} onChange={(e) => set("assigned_agent_id", e.target.value)}>
            <option value="">Any rep</option>
            {user?.role === "sales_agent" && <option value={user.id}>Assigned to me</option>}
            {reps.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </Select>
        </div>
        {loading && !data ? (
          <Spinner />
        ) : data && data.items.length === 0 ? (
          <EmptyState title="No qualified leads yet">Leads appear here once a call scores them HOT or WARM.</EmptyState>
        ) : (
          data && (
            <>
              <Table>
                <thead>
                  <tr>
                    <Th>Lead</Th>
                    <Th>Score</Th>
                    <Th>Mortgage</Th>
                    <Th>Interest</Th>
                    <Th>Next consultation</Th>
                    <Th>Sales rep</Th>
                    <Th>Follow-up</Th>
                    <Th />
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((l) => (
                    <tr key={l.id}>
                      <Td>
                        <Link href={leadHref(l.id)} className="font-medium text-brand-700 hover:underline">
                          {l.full_name}
                        </Link>
                        <p className="tabular text-xs text-ink-2">{l.phone_number ?? l.phone_masked}</p>
                      </Td>
                      <Td>
                        <CategoryBadge category={l.lead_category} score={l.lead_score} />
                      </Td>
                      <Td>
                        {l.mortgage_bank ?? "—"}
                        <p className="tabular text-xs text-ink-2">{fmtIDR(l.monthly_installment)}/mo</p>
                      </Td>
                      <Td>
                        {humanize(l.customer_interest)}
                        <p className="text-xs text-ink-2">Consent to follow-up: {l.follow_up_consent ? "yes" : "no"}</p>
                      </Td>
                      <Td className="whitespace-nowrap">
                        {l.next_callback ? (
                          <>
                            {fmtDateTime(l.next_callback.scheduled_at)}
                            <p className="text-xs text-ink-2">{l.next_callback.callback_type === "AI_RECALL" ? "AI recall" : "Consultation"}</p>
                          </>
                        ) : (
                          <span className="text-ink-2">—</span>
                        )}
                      </Td>
                      <Td>
                        <Select
                          aria-label={`Sales rep for ${l.full_name}`}
                          className="min-w-36"
                          disabled={!can(...MANAGERS) || action.busy}
                          value={l.assigned_agent_id ?? ""}
                          onChange={(e) => patch(l.id, { assigned_agent_id: e.target.value ? Number(e.target.value) : null })}
                        >
                          <option value="">Unassigned</option>
                          {reps.map((a) => (
                            <option key={a.id} value={a.id}>
                              {a.name}
                            </option>
                          ))}
                        </Select>
                      </Td>
                      <Td>
                        <Select
                          aria-label={`Follow-up status for ${l.full_name}`}
                          className="min-w-40"
                          disabled={!can(...STAFF) || action.busy}
                          value={l.follow_up_status}
                          onChange={(e) => patch(l.id, { follow_up_status: e.target.value })}
                        >
                          {FOLLOW_UP.map((s) => (
                            <option key={s} value={s}>
                              {humanize(s)}
                            </option>
                          ))}
                        </Select>
                      </Td>
                      <Td>
                        {can(...STAFF) && (
                          <Button size="sm" variant="secondary" onClick={() => setScheduleFor(l)}>
                            <CalendarPlus className="h-3.5 w-3.5" aria-hidden /> Schedule
                          </Button>
                        )}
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
      <Modal open={scheduleFor !== null} title={`Schedule consultation${scheduleFor ? ` — ${scheduleFor.full_name}` : ""}`} onClose={() => setScheduleFor(null)}>
        {scheduleFor && <ScheduleConsultationForm leadId={scheduleFor.id} onClose={() => setScheduleFor(null)} onDone={reload} />}
      </Modal>
    </>
  );
}
