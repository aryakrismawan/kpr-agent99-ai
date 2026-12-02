"use client";

import { Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { CampaignForm, campaignDefaults, type CampaignInput } from "@/components/CampaignForm";
import { Button, Card, EmptyState, ErrorBanner, Modal, PageHeader, Spinner, StatusBadge } from "@/components/ui";
import { api } from "@/lib/api";
import { MANAGERS, useAuth } from "@/lib/auth";
import { DAY_NAMES, humanize } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useSettings } from "@/lib/settings";
import type { Campaign } from "@/lib/types";
import { campaignHref } from "@/lib/routes";

export default function CampaignsPage() {
  const { can } = useAuth();
  const router = useRouter();
  const { data, error, loading, reload } = useApi(() => api.get<Campaign[]>("/campaigns"), [], { pollMs: 10000 });
  const { data: settings } = useSettings();
  const [creating, setCreating] = useState(false);
  const create = useAction();

  async function submit(v: CampaignInput) {
    let id = 0;
    const ok = await create.run(async () => {
      id = (await api.post<Campaign>("/campaigns", { ...v, description: v.description || null })).id;
    });
    if (ok) router.push(campaignHref(id));
  }

  return (
    <>
      <PageHeader
        title="Campaigns"
        subtitle="The scheduler places up to the daily limit of eligible attempts, only inside each campaign's calling window."
        actions={
          can(...MANAGERS) && (
            <Button onClick={() => setCreating(true)} disabled={!settings}>
              <Plus className="h-4 w-4" aria-hidden /> New campaign
            </Button>
          )
        }
      />
      <ErrorBanner message={error} onRetry={reload} />
      {loading && !data ? (
        <Spinner />
      ) : data && data.length === 0 ? (
        <Card>
          <EmptyState title="No campaigns yet">Create a campaign, assign consented leads, then start it.</EmptyState>
        </Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data?.map((c) => (
            <Link key={c.id} href={campaignHref(c.id)} className="block rounded-xl focus-visible:outline-2">
              <Card className="h-full p-4 transition-shadow hover:shadow-md">
                <div className="flex items-start justify-between gap-2">
                  <h2 className="font-semibold text-ink">{c.campaign_name}</h2>
                  <StatusBadge status={c.status} />
                </div>
                {c.description && <p className="mt-1 line-clamp-2 text-sm text-ink-2">{c.description}</p>}
                <dl className="tabular mt-4 grid grid-cols-3 gap-2 text-center">
                  <Stat label="Today" value={`${c.stats.attempts_today}/${c.daily_call_limit}`} />
                  <Stat label="Assigned" value={c.stats.assigned_leads} />
                  <Stat label="Qualified" value={c.stats.qualified_total} />
                </dl>
                <p className="mt-3 text-xs text-ink-2">
                  {c.provider === "mock" ? "Mock provider" : `Provider: ${c.provider}`} · {humanize(c.language_mode)} ·{" "}
                  {c.calling_start_time}–{c.calling_end_time} {c.calling_days.map((d) => DAY_NAMES[d]).join(", ")}
                </p>
              </Card>
            </Link>
          ))}
        </div>
      )}
      <Modal open={creating} title="New campaign" onClose={() => setCreating(false)} wide>
        {settings && (
          <CampaignForm
            initial={campaignDefaults(settings.defaults)}
            providers={settings.providers}
            busy={create.busy}
            error={create.error}
            submitLabel="Create campaign"
            onSubmit={submit}
            onCancel={() => setCreating(false)}
          />
        )}
      </Modal>
    </>
  );
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-lg bg-slate-50 px-2 py-1.5">
      <dt className="text-[11px] text-ink-2">{label}</dt>
      <dd className="text-sm font-semibold text-ink">{value}</dd>
    </div>
  );
}
