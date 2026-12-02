"use client";

import { useState, type FormEvent } from "react";

import { DAY_NAMES, cn } from "@/lib/format";
import type { Campaign, GeneralDefaults, ProviderStatus } from "@/lib/types";

import { Button, ErrorBanner, Field, Input, Notice, Select, Textarea } from "./ui";

export interface CampaignInput {
  campaign_name: string;
  description: string;
  provider: string;
  language_mode: string;
  daily_call_limit: number;
  calling_start_time: string;
  calling_end_time: string;
  calling_days: number[];
  timezone: string;
  max_retries: number;
  retry_interval_minutes: number;
  max_concurrent_calls: number;
}

export function campaignDefaults(d: GeneralDefaults | undefined, c?: Campaign | null): CampaignInput {
  return {
    campaign_name: c?.campaign_name ?? "",
    description: c?.description ?? "",
    provider: c?.provider ?? "mock",
    language_mode: c?.language_mode ?? "auto",
    daily_call_limit: c?.daily_call_limit ?? d?.daily_call_limit ?? 100,
    calling_start_time: c?.calling_start_time ?? d?.calling_start_time ?? "09:00",
    calling_end_time: c?.calling_end_time ?? d?.calling_end_time ?? "17:00",
    calling_days: c?.calling_days ?? d?.calling_days ?? [0, 1, 2, 3, 4, 5],
    timezone: c?.timezone ?? d?.calling_timezone ?? "Asia/Jakarta",
    max_retries: c?.max_retries ?? d?.max_retries ?? 2,
    retry_interval_minutes: c?.retry_interval_minutes ?? d?.retry_interval_minutes ?? 120,
    max_concurrent_calls: c?.max_concurrent_calls ?? d?.max_concurrent_calls ?? 5,
  };
}

export function CampaignForm({
  initial,
  providers,
  busy,
  error,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  initial: CampaignInput;
  providers: ProviderStatus[];
  busy: boolean;
  error: string | null;
  submitLabel: string;
  onSubmit: (v: CampaignInput) => void;
  onCancel: () => void;
}) {
  const [v, setV] = useState<CampaignInput>(initial);
  const set = <K extends keyof CampaignInput>(k: K, val: CampaignInput[K]) => setV((s) => ({ ...s, [k]: val }));
  const num = (k: keyof CampaignInput) => (e: React.ChangeEvent<HTMLInputElement>) => set(k, Number(e.target.value) as never);
  const selected = providers.find((p) => p.name === v.provider);

  function submit(e: FormEvent) {
    e.preventDefault();
    onSubmit({ ...v, description: v.description.trim() });
  }

  return (
    <form onSubmit={submit} className="space-y-3">
      <ErrorBanner message={error} />
      <Field label="Campaign name">{(id) => <Input id={id} required value={v.campaign_name} onChange={(e) => set("campaign_name", e.target.value)} />}</Field>
      <Field label="Description">{(id) => <Textarea id={id} value={v.description} onChange={(e) => set("description", e.target.value)} />}</Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Voice provider">
          {(id) => (
            <Select id={id} value={v.provider} onChange={(e) => set("provider", e.target.value)}>
              {providers.map((p) => (
                <option key={p.name} value={p.name}>
                  {p.name === "mock" ? "Mock (simulated, no real calls)" : `${p.name}${p.configured ? "" : " — not configured"}`}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Language">
          {(id) => (
            <Select id={id} value={v.language_mode} onChange={(e) => set("language_mode", e.target.value)}>
              <option value="auto">Auto (Indonesian first, switch on request)</option>
              <option value="id">Indonesian</option>
              <option value="en">English</option>
            </Select>
          )}
        </Field>
      </div>
      {selected?.is_real && (
        <Notice tone="warn">
          {selected.name} places <strong>real phone calls</strong>. The backend refuses to start it unless ALLOW_REAL_CALLS=true and the provider is
          fully configured{selected.missing.length ? ` (missing: ${selected.missing.join(", ")})` : ""}.
        </Notice>
      )}
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Daily call limit">{(id) => <Input id={id} type="number" min={1} max={10000} required value={v.daily_call_limit} onChange={num("daily_call_limit")} />}</Field>
        <Field label="Max concurrent calls">
          {(id) => <Input id={id} type="number" min={1} max={100} required value={v.max_concurrent_calls} onChange={num("max_concurrent_calls")} />}
        </Field>
        <Field label="Max retries">{(id) => <Input id={id} type="number" min={0} max={10} required value={v.max_retries} onChange={num("max_retries")} />}</Field>
        <Field label="Retry interval (min)">
          {(id) => <Input id={id} type="number" min={1} max={10080} required value={v.retry_interval_minutes} onChange={num("retry_interval_minutes")} />}
        </Field>
        <Field label="Calling window start">
          {(id) => <Input id={id} type="time" required value={v.calling_start_time} onChange={(e) => set("calling_start_time", e.target.value)} />}
        </Field>
        <Field label="Calling window end">
          {(id) => <Input id={id} type="time" required value={v.calling_end_time} onChange={(e) => set("calling_end_time", e.target.value)} />}
        </Field>
      </div>
      <Field label="Timezone">{(id) => <Input id={id} required value={v.timezone} onChange={(e) => set("timezone", e.target.value)} />}</Field>
      <fieldset>
        <legend className="mb-1 text-xs font-medium text-ink-2">Calling days</legend>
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
      </fieldset>
      <div className="flex justify-end gap-2 pt-2">
        <Button variant="secondary" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" busy={busy} disabled={v.calling_days.length === 0}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}
