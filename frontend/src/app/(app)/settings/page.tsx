"use client";

import { Bot, CheckCircle2, CircleSlash, User as UserIcon } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";

import {
  Button,
  Card,
  CardHeader,
  CategoryBadge,
  ErrorBanner,
  Field,
  Input,
  Modal,
  Notice,
  PageHeader,
  Select,
  Spinner,
  Table,
  Td,
  Textarea,
  Th,
} from "@/components/ui";
import { api } from "@/lib/api";
import { MANAGERS, useAuth } from "@/lib/auth";
import { DAY_NAMES, cn, fmtDateTime, humanize } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { invalidateSettings, useSettings } from "@/lib/settings";
import type { Role, SchedulerStatus, ScoringRules, SettingsView, TranscriptTurn, User } from "@/lib/types";

export default function SettingsPage() {
  const [version, setVersion] = useState(0);
  const { data: s, error, loading, reload } = useSettings(version);
  const { can } = useAuth();
  const refresh = () => {
    invalidateSettings();
    setVersion((v) => v + 1);
  };

  if (loading && !s) return <Spinner />;
  if (!s) return <ErrorBanner message={error ?? "Could not load settings"} onRetry={reload} />;
  const admin = can("admin");

  return (
    <>
      <PageHeader title="Settings" subtitle="Provider credentials are configured on the server (environment variables) and never sent to the browser." />
      <div className="space-y-4">
        <ProvidersCard s={s} />
        <SystemCard s={s} />
        <GeneralCard s={s} editable={admin} onSaved={refresh} />
        <ScoringCard rules={s.scoring_rules} editable={admin} onSaved={refresh} />
        {admin && <UsersCard />}
        {can(...MANAGERS) && <SandboxCard />}
      </div>
    </>
  );
}

function ProvidersCard({ s }: { s: SettingsView }) {
  return (
    <Card>
      <CardHeader title="Voice providers" subtitle={`Active: ${s.voice_provider} · real calls ${s.real_calls_allowed ? "ALLOWED" : "blocked (ALLOW_REAL_CALLS=false)"}`} />
      {s.voice_provider !== "mock" && !s.real_calls_allowed && (
        <div className="px-4 pt-3">
          <Notice tone="warn">A real provider is selected but ALLOW_REAL_CALLS is false, so no calls can be placed.</Notice>
        </div>
      )}
      <Table>
        <thead>
          <tr>
            <Th>Provider</Th>
            <Th>Implementation</Th>
            <Th>Configured</Th>
            <Th>Missing settings</Th>
          </tr>
        </thead>
        <tbody>
          {s.providers.map((p) => (
            <tr key={p.name}>
              <Td>
                <span className="font-medium text-ink">{p.name}</span>
                {p.selected && <span className="ml-2 rounded-full bg-brand-50 px-2 py-0.5 text-xs text-brand-700">selected</span>}
              </Td>
              <Td>{p.name === "mock" ? "Simulated (no network)" : humanize(p.implementation_status)}</Td>
              <Td>
                <span className="inline-flex items-center gap-1">
                  {p.configured ? <CheckCircle2 className="h-4 w-4 text-green-700" aria-hidden /> : <CircleSlash className="h-4 w-4 text-ink-2" aria-hidden />}
                  {p.configured ? "Yes" : "No"}
                </span>
              </Td>
              <Td className="text-xs text-ink-2">{p.missing.length ? p.missing.join(", ") : "—"}</Td>
            </tr>
          ))}
        </tbody>
      </Table>
      <p className="px-4 py-3 text-xs text-ink-2">
        Real integrations are untested until verified with valid credentials and an authorized test number. See docs/PROVIDER_COMPARISON.md.
      </p>
    </Card>
  );
}

function SystemCard({ s }: { s: SettingsView }) {
  const { can } = useAuth();
  const sched = useApi(() => api.get<SchedulerStatus>("/scheduler/status"), [], { pollMs: 15000 });
  const tick = useAction();
  return (
    <Card>
      <CardHeader
        title="System"
        actions={
          can(...MANAGERS) && (
            <Button size="sm" variant="secondary" busy={tick.busy} onClick={() => tick.run(async () => { await api.post("/scheduler/tick"); await sched.reload(); })}>
              Run scheduler tick
            </Button>
          )
        }
      />
      <ErrorBanner message={tick.error || sched.error} />
      <dl className="grid gap-x-6 gap-y-3 p-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
        <Kv label="Mode">
          {s.app_mode} · {s.app_env}
        </Kv>
        <Kv label="Task backend">{s.task_backend}</Kv>
        <Kv label="Scheduler">
          {sched.data ? `${sched.data.mode}${sched.data.enabled ? ` · every ${sched.data.tick_seconds}s` : ""}` : s.scheduler_mode}
        </Kv>
        <Kv label="Last tick">
          {sched.data?.last_tick_at ? fmtDateTime(sched.data.last_tick_at) : "—"}
          {sched.data?.last_result && <span className="block text-xs text-ink-2">queued {sched.data.last_result.queued}</span>}
        </Kv>
        <Kv label="Transcript extraction">
          {s.extraction.llm_active ? `LLM (${s.extraction.model}) with rules fallback` : "Rules-based"}
          {!s.extraction.llm_configured && s.extraction.mode !== "rules" && <span className="block text-xs text-ink-2">ANTHROPIC_API_KEY not set</span>}
        </Kv>
        <Kv label="Call recording">{s.recording_enabled ? "Enabled" : "Disabled"}</Kv>
        <Kv label="AI-call consent required">{s.require_ai_call_consent ? "Yes" : "No (telemarketing consent only)"}</Kv>
        <Kv label="Cost estimate">${s.estimated_cost_per_minute_usd}/min</Kv>
      </dl>
    </Card>
  );
}

function Kv({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-ink-2">{label}</dt>
      <dd className="mt-0.5 text-ink">{children}</dd>
    </div>
  );
}

function GeneralCard({ s, editable, onSaved }: { s: SettingsView; editable: boolean; onSaved: () => void }) {
  const [v, setV] = useState({
    company_name: s.company_name,
    agent_name: s.agent_name,
    data_retention_days: s.data_retention_days,
    ...s.defaults,
  });
  const { busy, error, run } = useAction();
  const [saved, setSaved] = useState(false);
  const set = (k: keyof typeof v, val: unknown) => {
    setSaved(false);
    setV((x) => ({ ...x, [k]: val }));
  };
  async function submit(e: FormEvent) {
    e.preventDefault();
    const { company_name, agent_name, data_retention_days, ...defaults } = v;
    if (await run(() => api.put("/settings/general", { company_name, agent_name, data_retention_days, defaults }))) {
      setSaved(true);
      onSaved();
    }
  }
  return (
    <Card>
      <CardHeader title="Agent & campaign defaults" subtitle="Defaults apply to new campaigns. The AI agent introduces itself with these names." />
      <form onSubmit={submit} className="space-y-3 p-4">
        <ErrorBanner message={error} />
        {saved && <Notice tone="good">Saved.</Notice>}
        <fieldset disabled={!editable} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Company name">{(id) => <Input id={id} required value={v.company_name} onChange={(e) => set("company_name", e.target.value)} />}</Field>
          <Field label="AI agent name">{(id) => <Input id={id} required value={v.agent_name} onChange={(e) => set("agent_name", e.target.value)} />}</Field>
          <Field label="Data retention (days)" hint="Transcripts & evidence older than this are purged.">
            {(id) => <Input id={id} type="number" min={7} max={3650} value={v.data_retention_days} onChange={(e) => set("data_retention_days", Number(e.target.value))} />}
          </Field>
          <Field label="Timezone">{(id) => <Input id={id} value={v.calling_timezone} onChange={(e) => set("calling_timezone", e.target.value)} />}</Field>
          <Field label="Daily call limit">{(id) => <Input id={id} type="number" min={1} value={v.daily_call_limit} onChange={(e) => set("daily_call_limit", Number(e.target.value))} />}</Field>
          <Field label="Max retries">{(id) => <Input id={id} type="number" min={0} max={10} value={v.max_retries} onChange={(e) => set("max_retries", Number(e.target.value))} />}</Field>
          <Field label="Retry interval (min)">
            {(id) => <Input id={id} type="number" min={1} value={v.retry_interval_minutes} onChange={(e) => set("retry_interval_minutes", Number(e.target.value))} />}
          </Field>
          <Field label="Max concurrent calls">
            {(id) => <Input id={id} type="number" min={1} max={100} value={v.max_concurrent_calls} onChange={(e) => set("max_concurrent_calls", Number(e.target.value))} />}
          </Field>
          <Field label="Window start">{(id) => <Input id={id} type="time" value={v.calling_start_time} onChange={(e) => set("calling_start_time", e.target.value)} />}</Field>
          <Field label="Window end">{(id) => <Input id={id} type="time" value={v.calling_end_time} onChange={(e) => set("calling_end_time", e.target.value)} />}</Field>
          <div className="sm:col-span-2">
            <p className="mb-1 text-xs font-medium text-ink-2">Calling days</p>
            <div className="flex flex-wrap gap-1.5">
              {DAY_NAMES.map((d, i) => {
                const on = v.calling_days.includes(i);
                return (
                  <button
                    key={d}
                    type="button"
                    aria-pressed={on}
                    onClick={() => set("calling_days", on ? v.calling_days.filter((x) => x !== i) : [...v.calling_days, i].sort())}
                    className={cn("rounded-lg border px-3 py-1 text-xs", on ? "border-brand-500 bg-brand-50 text-brand-700" : "border-line text-ink-2")}
                  >
                    {d}
                  </button>
                );
              })}
            </div>
          </div>
        </fieldset>
        {editable && (
          <div className="flex justify-end">
            <Button type="submit" busy={busy} disabled={v.calling_days.length === 0}>
              Save defaults
            </Button>
          </div>
        )}
      </form>
    </Card>
  );
}

const SCORE_FIELDS: [keyof ScoringRules, string][] = [
  ["active_mortgage", "Active mortgage"],
  ["mortgage_over_2_years", "Mortgage > 2 years"],
  ["has_remaining_tenure", "Remaining tenure"],
  ["lower_installments", "Wants lower installments"],
  ["lower_interest", "Wants lower interest"],
  ["refinancing_interest", "Interested in refinancing"],
  ["consultation_agreed", "Agreed to consultation"],
  ["hot_min", "HOT threshold (≥)"],
  ["warm_min", "WARM threshold (≥)"],
];

function ScoringCard({ rules, editable, onSaved }: { rules: ScoringRules; editable: boolean; onSaved: () => void }) {
  const [v, setV] = useState(rules);
  const { busy, error, run } = useAction();
  const [saved, setSaved] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (await run(() => api.put("/settings/scoring", v))) {
      setSaved(true);
      onSaved();
    }
  }
  return (
    <Card>
      <CardHeader title="Lead scoring" subtitle="Points per factor (score capped at 100). Applies to calls processed after saving." />
      <form onSubmit={submit} className="space-y-3 p-4">
        <ErrorBanner message={error} />
        {saved && <Notice tone="good">Scoring rules saved.</Notice>}
        <fieldset disabled={!editable} className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {SCORE_FIELDS.map(([k, label]) => (
            <Field key={k} label={label}>
              {(id) => (
                <Input
                  id={id}
                  type="number"
                  min={0}
                  max={100}
                  value={v[k] as number}
                  onChange={(e) => {
                    setSaved(false);
                    setV({ ...v, [k]: Number(e.target.value) });
                  }}
                />
              )}
            </Field>
          ))}
          <label className="flex items-center gap-2 self-end pb-2 text-sm text-ink">
            <input
              type="checkbox"
              checked={v.cap_not_interested_to_cold}
              onChange={(e) => setV({ ...v, cap_not_interested_to_cold: e.target.checked })}
            />
            Not interested ⇒ always COLD
          </label>
        </fieldset>
        {editable && (
          <div className="flex justify-end">
            <Button type="submit" busy={busy}>
              Save scoring
            </Button>
          </div>
        )}
      </form>
    </Card>
  );
}

const ROLES: Role[] = ["admin", "supervisor", "sales_agent", "viewer"];

function UsersCard() {
  const { data, error, reload } = useApi(() => api.get<User[]>("/users"), []);
  const { user: me } = useAuth();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: "", email: "", password: "", role: "sales_agent" as Role });
  const create = useAction();
  const toggle = useAction();

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (await create.run(() => api.post("/users", form))) {
      setForm({ name: "", email: "", password: "", role: "sales_agent" });
      setOpen(false);
      void reload();
    }
  }

  return (
    <Card>
      <CardHeader title="Users & roles" actions={<Button size="sm" onClick={() => setOpen(true)}>Add user</Button>} />
      <ErrorBanner message={error || toggle.error} />
      <Table>
        <thead>
          <tr>
            <Th>Name</Th>
            <Th>Email</Th>
            <Th>Role</Th>
            <Th>Status</Th>
            <Th />
          </tr>
        </thead>
        <tbody>
          {data?.map((u) => (
            <tr key={u.id}>
              <Td className="font-medium text-ink">{u.name}</Td>
              <Td>{u.email}</Td>
              <Td>
                <Select
                  aria-label={`Role for ${u.name}`}
                  value={u.role}
                  disabled={u.id === me?.id || toggle.busy}
                  onChange={(e) => toggle.run(async () => { await api.patch(`/users/${u.id}`, { role: e.target.value }); await reload(); })}
                  className="w-40"
                >
                  {ROLES.map((r) => (
                    <option key={r} value={r}>
                      {humanize(r)}
                    </option>
                  ))}
                </Select>
              </Td>
              <Td>{u.is_active ? "Active" : "Disabled"}</Td>
              <Td>
                {u.id !== me?.id && (
                  <Button
                    size="sm"
                    variant="secondary"
                    busy={toggle.busy}
                    onClick={() => toggle.run(async () => { await api.patch(`/users/${u.id}`, { is_active: !u.is_active }); await reload(); })}
                  >
                    {u.is_active ? "Disable" : "Enable"}
                  </Button>
                )}
              </Td>
            </tr>
          ))}
        </tbody>
      </Table>
      <Modal open={open} title="Add user" onClose={() => setOpen(false)}>
        <form onSubmit={submit} className="space-y-3">
          <ErrorBanner message={create.error} />
          <Field label="Name">{(id) => <Input id={id} required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />}</Field>
          <Field label="Email">{(id) => <Input id={id} type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />}</Field>
          <Field label="Initial password" hint="At least 8 characters.">
            {(id) => <Input id={id} type="password" minLength={8} required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />}
          </Field>
          <Field label="Role">
            {(id) => (
              <Select id={id} value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
                {ROLES.map((r) => (
                  <option key={r} value={r}>
                    {humanize(r)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" busy={create.busy}>
              Create user
            </Button>
          </div>
        </form>
      </Modal>
    </Card>
  );
}

interface SandboxResult {
  transcript: TranscriptTurn[];
  ended: boolean;
  end_reason: string | null;
  final_language: string;
  extraction: Record<string, unknown>;
  score: { score: number; category: string; breakdown: Record<string, number> };
}

const SAMPLE = ["Ya, betul saya sendiri. Boleh.", "Iya, masih ada KPR di BCA.", "Sudah 4 tahun.", "Masih 11 tahun lagi.", "Sekitar 6,5 juta per bulan."].join("\n");

function SandboxCard() {
  const [turns, setTurns] = useState(SAMPLE);
  const [mode, setMode] = useState("auto");
  const [result, setResult] = useState<SandboxResult | null>(null);
  const [prompt, setPrompt] = useState<string | null>(null);
  const run = useAction();
  const promptAction = useAction();

  async function submit(e: FormEvent) {
    e.preventDefault();
    await run.run(async () => {
      setResult(
        await api.post<SandboxResult>("/agent/test-conversation", {
          customer_turns: turns.split("\n").map((t) => t.trim()),
          language_mode: mode,
          customer_name: "Budi",
        }),
      );
    });
  }

  return (
    <Card>
      <CardHeader
        title="AI agent sandbox"
        subtitle="Type the customer's replies (one per line, blank line = silence). Runs the conversation policy + extractor; no phone call is made."
        actions={
          <Button
            size="sm"
            variant="secondary"
            busy={promptAction.busy}
            onClick={() => promptAction.run(async () => setPrompt((await api.get<{ prompt: string }>("/agent/prompt", { language_mode: mode })).prompt))}
          >
            View system prompt
          </Button>
        }
      />
      <div className="grid gap-4 p-4 lg:grid-cols-2">
        <form onSubmit={submit} className="space-y-3">
          <ErrorBanner message={run.error || promptAction.error} />
          <Field label="Customer replies">{(id) => <Textarea id={id} rows={9} value={turns} onChange={(e) => setTurns(e.target.value)} />}</Field>
          <Field label="Language mode">
            {(id) => (
              <Select id={id} value={mode} onChange={(e) => setMode(e.target.value)}>
                <option value="auto">Auto (Indonesian first)</option>
                <option value="id">Indonesian</option>
                <option value="en">English</option>
              </Select>
            )}
          </Field>
          <Button type="submit" busy={run.busy} disabled={!turns.trim()}>
            Run conversation
          </Button>
        </form>
        <div className="min-h-40 rounded-lg border border-line bg-slate-50 p-3 text-sm">
          {!result ? (
            <p className="text-ink-2">The transcript and extracted fields will appear here.</p>
          ) : (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-2 text-xs text-ink-2">
                <CategoryBadge category={result.score.category} score={result.score.score} />
                <span>Language: {result.final_language.toUpperCase()}</span>
                <span>End: {result.end_reason ? humanize(result.end_reason) : "still talking"}</span>
                <span>Outcome: {humanize(String(result.extraction.call_outcome))}</span>
              </div>
              <ol className="max-h-80 space-y-1.5 overflow-y-auto" aria-label="Sandbox transcript">
                {result.transcript.map((t, i) => (
                  <li key={i} className="flex gap-2">
                    {t.role === "agent" ? <Bot className="mt-0.5 h-4 w-4 shrink-0 text-brand-700" aria-label="Agent" /> : <UserIcon className="mt-0.5 h-4 w-4 shrink-0 text-ink-2" aria-label="Customer" />}
                    <span className={t.role === "agent" ? "text-ink" : "text-ink-2"}>{t.text || <em>(silence)</em>}</span>
                  </li>
                ))}
              </ol>
              <p className="text-xs text-ink-2">{String(result.extraction.summary ?? "")}</p>
            </div>
          )}
        </div>
      </div>
      <Modal open={prompt !== null} title="Provider system prompt" onClose={() => setPrompt(null)} wide>
        <pre className="text-xs whitespace-pre-wrap text-ink">{prompt}</pre>
      </Modal>
    </Card>
  );
}
