"use client";

import { Download, FileUp, Plus, Search } from "lucide-react";
import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";

import {
  Button,
  Card,
  CategoryBadge,
  EligibilityBadge,
  EmptyState,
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
  Table,
  Td,
  Th,
} from "@/components/ui";
import { api } from "@/lib/api";
import { MANAGERS, useAuth } from "@/lib/auth";
import { fmtDateTime, fmtIDR, humanize } from "@/lib/format";
import { useAction, useApi, useDebounced } from "@/lib/hooks";
import type { Lead, Page } from "@/lib/types";
import { leadHref } from "@/lib/routes";

const PAGE_SIZE = 20;
const CATEGORIES = ["HOT", "WARM", "COLD", "UNSCORED"];
const ELIGIBILITY = ["ELIGIBLE", "PENDING_CONSENT", "DO_NOT_CONTACT", "INVALID_NUMBER"];
const INTEREST = ["HIGHLY_INTERESTED", "INTERESTED", "MAYBE", "NOT_INTERESTED", "NEEDS_MORE_INFORMATION", "UNKNOWN"];
const MORTGAGE = ["ACTIVE_MORTGAGE", "NO_ACTIVE_MORTGAGE", "MORTGAGE_PAID_OFF", "UNCERTAIN", "DECLINED_TO_ANSWER", "UNKNOWN"];
const SORTS: [string, string][] = [
  ["-lead_score", "Score (high → low)"],
  ["-last_call_at", "Last call (recent)"],
  ["-created_at", "Newest"],
  ["full_name", "Name (A → Z)"],
  ["-monthly_installment", "Installment (high → low)"],
];

interface LeadFilters {
  q: string;
  lead_category: string;
  contact_eligibility_status: string;
  customer_interest: string;
  mortgage_status: string;
  sort: string;
}

const EMPTY: LeadFilters = { q: "", lead_category: "", contact_eligibility_status: "", customer_interest: "", mortgage_status: "", sort: "-lead_score" };

export default function LeadsPage() {
  const { can } = useAuth();
  const manager = can(...MANAGERS);
  const [filters, setFilters] = useState<LeadFilters>(EMPTY);
  const [page, setPage] = useState(1);
  const [showAdd, setShowAdd] = useState(false);
  const [showImport, setShowImport] = useState(false);
  const exportAction = useAction();
  const q = useDebounced(filters.q, 300);

  // Allow deep links such as /leads?lead_category=HOT
  useEffect(() => {
    const sp = new URLSearchParams(window.location.search);
    const init: Partial<LeadFilters> = {};
    for (const k of Object.keys(EMPTY) as (keyof LeadFilters)[]) {
      const v = sp.get(k);
      if (v) init[k] = v;
    }
    if (Object.keys(init).length) setFilters((f) => ({ ...f, ...init }));
  }, []);

  const query = { ...filters, q };
  const { data, error, loading, reload } = useApi(
    () => api.get<Page<Lead>>("/leads", { ...query, page, page_size: PAGE_SIZE }),
    [JSON.stringify(query), page],
  );

  const set = (k: keyof LeadFilters, v: string) => {
    setFilters((f) => ({ ...f, [k]: v }));
    setPage(1);
  };
  const { q: _q, ...exportQuery } = query;

  return (
    <>
      <PageHeader
        title="Leads"
        subtitle="Consent and Do-Not-Contact status are checked again before every call."
        actions={
          manager && (
            <>
              <Button variant="secondary" onClick={() => setShowImport(true)}>
                <FileUp className="h-4 w-4" aria-hidden /> Import CSV
              </Button>
              <Button
                variant="secondary"
                busy={exportAction.busy}
                onClick={() => exportAction.run(() => api.download("/leads/export", "leads_export.csv", { ...exportQuery, q: q || undefined }))}
              >
                <Download className="h-4 w-4" aria-hidden /> Export CSV
              </Button>
              <Button onClick={() => setShowAdd(true)}>
                <Plus className="h-4 w-4" aria-hidden /> Add lead
              </Button>
            </>
          )
        }
      />
      <ErrorBanner message={error || exportAction.error} onRetry={error ? reload : undefined} />
      <Card>
        <LeadFilterBar filters={filters} onChange={set} />
        {loading && !data ? (
          <Spinner />
        ) : data && data.items.length === 0 ? (
          <EmptyState title="No leads match these filters">Try clearing a filter{manager ? " or import a CSV." : "."}</EmptyState>
        ) : (
          data && (
            <>
              <LeadTable leads={data.items} />
              <Pagination page={page} pageSize={PAGE_SIZE} total={data.total} onPage={setPage} />
            </>
          )
        )}
      </Card>
      <AddLeadModal open={showAdd} onClose={() => setShowAdd(false)} onCreated={reload} />
      <ImportModal open={showImport} onClose={() => setShowImport(false)} onImported={reload} />
    </>
  );
}

function LeadFilterBar({ filters, onChange }: { filters: LeadFilters; onChange: (k: keyof LeadFilters, v: string) => void }) {
  return (
    <div className="grid gap-2 border-b border-line p-3 sm:grid-cols-2 lg:grid-cols-6">
      <div className="relative lg:col-span-2">
        <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-ink-2" aria-hidden />
        <Input
          aria-label="Search leads"
          placeholder="Search name, bank or phone…"
          className="pl-9"
          value={filters.q}
          onChange={(e) => onChange("q", e.target.value)}
        />
      </div>
      <Select aria-label="Lead category" value={filters.lead_category} onChange={(e) => onChange("lead_category", e.target.value)}>
        <option value="">All categories</option>
        {CATEGORIES.map((c) => (
          <option key={c} value={c}>
            {humanize(c)}
          </option>
        ))}
      </Select>
      <Select
        aria-label="Eligibility"
        value={filters.contact_eligibility_status}
        onChange={(e) => onChange("contact_eligibility_status", e.target.value)}
      >
        <option value="">Any eligibility</option>
        {ELIGIBILITY.map((c) => (
          <option key={c} value={c}>
            {humanize(c)}
          </option>
        ))}
      </Select>
      <Select aria-label="Customer interest" value={filters.customer_interest} onChange={(e) => onChange("customer_interest", e.target.value)}>
        <option value="">Any interest</option>
        {INTEREST.map((c) => (
          <option key={c} value={c}>
            {humanize(c)}
          </option>
        ))}
      </Select>
      <Select aria-label="Mortgage status" value={filters.mortgage_status} onChange={(e) => onChange("mortgage_status", e.target.value)}>
        <option value="">Any mortgage status</option>
        {MORTGAGE.map((c) => (
          <option key={c} value={c}>
            {humanize(c)}
          </option>
        ))}
      </Select>
      <Select aria-label="Sort" value={filters.sort} onChange={(e) => onChange("sort", e.target.value)} className="lg:col-start-6">
        {SORTS.map(([v, l]) => (
          <option key={v} value={v}>
            {l}
          </option>
        ))}
      </Select>
    </div>
  );
}

function LeadTable({ leads }: { leads: Lead[] }) {
  return (
    <Table>
      <thead>
        <tr>
          <Th>Name</Th>
          <Th>Phone</Th>
          <Th>Eligibility</Th>
          <Th>Mortgage</Th>
          <Th className="text-right">Installment</Th>
          <Th>Interest</Th>
          <Th>Score</Th>
          <Th>Last call</Th>
        </tr>
      </thead>
      <tbody>
        {leads.map((l) => (
          <tr key={l.id} className="hover:bg-slate-50">
            <Td>
              <Link href={leadHref(l.id)} className="font-medium text-brand-700 hover:underline">
                {l.full_name}
              </Link>
              <p className="text-xs text-ink-2">{l.language_preference === "auto" ? "Auto language" : l.language_preference.toUpperCase()}</p>
            </Td>
            <Td className="tabular whitespace-nowrap">{l.phone_number ?? l.phone_masked}</Td>
            <Td>
              <EligibilityBadge status={l.contact_eligibility_status} />
            </Td>
            <Td>
              {humanize(l.mortgage_status)}
              {l.mortgage_bank && <p className="text-xs text-ink-2">{l.mortgage_bank}</p>}
            </Td>
            <Td className="tabular text-right whitespace-nowrap">{fmtIDR(l.monthly_installment)}</Td>
            <Td>{humanize(l.customer_interest)}</Td>
            <Td>
              <CategoryBadge category={l.lead_category} score={l.lead_score} />
            </Td>
            <Td className="whitespace-nowrap">
              {l.last_call_outcome ? <OutcomeBadge outcome={l.last_call_outcome} /> : <span className="text-ink-2">Never called</span>}
              {l.last_call_at && <p className="mt-0.5 text-xs text-ink-2">{fmtDateTime(l.last_call_at)}</p>}
            </Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

function AddLeadModal({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: () => void }) {
  const blank = { full_name: "", phone_number: "", language_preference: "auto", consent_status: "NONE", consent_source: "", mortgage_bank: "" };
  const [form, setForm] = useState(blank);
  const { busy, error, setError, run } = useAction();
  const set = (k: keyof typeof blank, v: string) => setForm((f) => ({ ...f, [k]: v }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    const ok = await run(() =>
      api.post("/leads", {
        ...form,
        consent_source: form.consent_status === "GRANTED" ? form.consent_source : null,
        mortgage_bank: form.mortgage_bank || null,
      }),
    );
    if (ok) {
      setForm(blank);
      onCreated();
      onClose();
    }
  }

  return (
    <Modal
      open={open}
      title="Add lead"
      onClose={() => {
        setError(null);
        onClose();
      }}
    >
      <form onSubmit={submit} className="space-y-3">
        <ErrorBanner message={error} />
        <Field label="Full name">{(id) => <Input id={id} required value={form.full_name} onChange={(e) => set("full_name", e.target.value)} />}</Field>
        <Field label="Phone number" hint="Indonesian numbers are normalized to +62 format.">
          {(id) => <Input id={id} required placeholder="0812…" value={form.phone_number} onChange={(e) => set("phone_number", e.target.value)} />}
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Language">
            {(id) => (
              <Select id={id} value={form.language_preference} onChange={(e) => set("language_preference", e.target.value)}>
                <option value="auto">Auto-detect</option>
                <option value="id">Indonesian</option>
                <option value="en">English</option>
              </Select>
            )}
          </Field>
          <Field label="Mortgage bank (optional)">
            {(id) => <Input id={id} value={form.mortgage_bank} onChange={(e) => set("mortgage_bank", e.target.value)} />}
          </Field>
        </div>
        <Field label="Telemarketing consent">
          {(id) => (
            <Select id={id} value={form.consent_status} onChange={(e) => set("consent_status", e.target.value)}>
              <option value="NONE">Not yet documented (lead cannot be called)</option>
              <option value="GRANTED">Granted — documented source below</option>
            </Select>
          )}
        </Field>
        {form.consent_status === "GRANTED" && (
          <Field label="Consent source" hint="Where and when consent was given, e.g. 'Website form 2026-11-20, telemarketing checkbox'.">
            {(id) => <Input id={id} required minLength={3} value={form.consent_source} onChange={(e) => set("consent_source", e.target.value)} />}
          </Field>
        )}
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" busy={busy}>
            Add lead
          </Button>
        </div>
      </form>
    </Modal>
  );
}

interface ImportResult {
  created: number;
  duplicates: number;
  invalid: number;
  errors: { row: number; error: string }[];
}

function ImportModal({ open, onClose, onImported }: { open: boolean; onClose: () => void; onImported: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const { busy, error, setError, run } = useAction();
  const template = useAction();

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    await run(async () => {
      const r = await api.upload<ImportResult>("/leads/import", file);
      setResult(r);
      onImported();
    });
  }

  function close() {
    setFile(null);
    setResult(null);
    setError(null);
    onClose();
  }

  return (
    <Modal open={open} title="Import leads from CSV" onClose={close}>
      <form onSubmit={submit} className="space-y-3">
        <Notice tone="info">
          Uploading numbers does <strong>not</strong> authorize calling. Only rows with <code>consent_status=GRANTED</code> and a documented{" "}
          <code>consent_source</code> become eligible. Duplicates (same normalized phone) are skipped.
        </Notice>
        <ErrorBanner message={error || template.error} />
        <Field label="CSV file (max 5 MB)">
          {(id) => (
            <input
              id={id}
              type="file"
              accept=".csv,text/csv"
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                setResult(null);
              }}
              className="block w-full text-sm file:mr-3 file:rounded-lg file:border file:border-line file:bg-white file:px-3 file:py-1.5 file:text-sm"
            />
          )}
        </Field>
        <button
          type="button"
          className="text-xs font-medium text-brand-700 hover:underline"
          onClick={() => template.run(() => api.download("/leads/import-template", "leads_template.csv"))}
        >
          Download CSV template
        </button>
        {result && (
          <div role="status" className="rounded-lg border border-line bg-slate-50 p-3 text-sm">
            <p className="font-medium text-ink">
              Imported {result.created} · {result.duplicates} duplicates · {result.invalid} invalid
            </p>
            {result.errors.length > 0 && (
              <ul className="mt-2 max-h-40 list-disc overflow-y-auto pl-5 text-xs text-ink-2">
                {result.errors.map((er) => (
                  <li key={`${er.row}-${er.error}`}>
                    Row {er.row}: {er.error}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" onClick={close}>
            {result ? "Done" : "Cancel"}
          </Button>
          <Button type="submit" busy={busy} disabled={!file}>
            Upload
          </Button>
        </div>
      </form>
    </Modal>
  );
}
