"use client";

import { Flame, Snowflake, Sun } from "lucide-react";
import Link from "next/link";

import { DailyVolumeChart, HBarChart, SuccessRateChart } from "@/components/charts";
import { Card, CardHeader, ErrorBanner, Notice, PageHeader, Spinner, StatTile, StatusBadge, Table, Td, Th } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDuration, fmtPct, fmtUSD } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { DailyPoint, Overview } from "@/lib/types";
import { campaignHref } from "@/lib/routes";

interface CampaignSummary {
  campaign_id: number;
  campaign_name: string;
  status: string;
  attempts: number;
  answered: number;
  qualified: number;
  connection_rate: number;
  conversion_rate: number;
  cost_usd: number;
}

interface Bundle {
  overview: Overview;
  daily: DailyPoint[];
  interest: { interest: string; count: number }[];
  funnel: { stage: string; count: number }[];
  outcomes: { outcome: string; count: number }[];
  campaigns: CampaignSummary[];
}

async function load(): Promise<Bundle> {
  const [overview, daily, interest, funnel, outcomes, campaigns] = await Promise.all([
    api.get<Overview>("/analytics/overview"),
    api.get<DailyPoint[]>("/analytics/daily", { days: 14 }),
    api.get<{ interest: string; count: number }[]>("/analytics/interest-distribution"),
    api.get<{ stage: string; count: number }[]>("/analytics/funnel"),
    api.get<{ outcome: string; count: number }[]>("/analytics/outcomes"),
    api.get<CampaignSummary[]>("/analytics/campaigns"),
  ]);
  return { overview, daily, interest, funnel, outcomes, campaigns };
}

export default function OverviewPage() {
  const { data, error, loading, reload } = useApi(load, [], { pollMs: 15000 });

  if (loading && !data) return <Spinner />;
  return (
    <>
      <PageHeader title="Campaign overview" subtitle="All figures are computed from recorded calls and leads." />
      <ErrorBanner message={error} onRetry={reload} />
      {data && <OverviewBody d={data} />}
    </>
  );
}

function OverviewBody({ d }: { d: Bundle }) {
  const o = d.overview;
  return (
    <div className="space-y-5">
      {o.demo_mode && (
        <Notice tone="warn">
          Demo mode: the calls shown here were simulated by the <strong>mock voice provider</strong>. No real phone calls were placed.
        </Notice>
      )}

      <section aria-label="Key metrics" className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <StatTile label="Total leads" value={o.total_leads} hint={`${o.eligible_leads} eligible · ${o.do_not_contact_leads} DNC`} />
        <StatTile label="Calls today" value={o.calls_today} hint={`${o.answered_today} answered · ${o.unanswered_today} unanswered`} />
        <StatTile label="Connection rate" value={fmtPct(o.connection_rate)} hint={`${o.answered_total} of ${o.calls_total} calls answered`} />
        <StatTile label="Successful conversations" value={o.successful_conversations} hint={`${fmtPct(o.successful_conversation_rate)} of finished calls`} />
        <StatTile label="Qualified leads" value={o.qualified_leads} hint={`${fmtPct(o.qualified_rate)} of contacted leads`} />
        <StatTile label="Consultations booked" value={o.consultation_bookings} hint={`${fmtPct(o.booking_rate)} booking rate`} />
      </section>

      <section aria-label="Lead temperature and efficiency" className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <TempTile href="/leads?lead_category=HOT" label="Hot leads" value={o.hot} icon={<Flame className="h-4 w-4 text-red-600" aria-hidden />} />
        <TempTile href="/leads?lead_category=WARM" label="Warm leads" value={o.warm} icon={<Sun className="h-4 w-4 text-amber-600" aria-hidden />} />
        <TempTile href="/leads?lead_category=COLD" label="Cold leads" value={o.cold} icon={<Snowflake className="h-4 w-4 text-sky-600" aria-hidden />} />
        <StatTile label="Mortgage identified" value={fmtPct(o.mortgage_identification_rate)} hint="of conversations: active KPR" />
        <StatTile label="Avg. call duration" value={fmtDuration(o.avg_call_duration)} hint={`${o.in_progress_calls} calls in progress`} />
        <StatTile
          label="Est. cost / qualified lead"
          value={fmtUSD(o.cost_per_qualified_lead_usd)}
          hint={`${fmtUSD(o.estimated_cost_total_usd)} total · ${fmtUSD(o.cost_per_successful_conversation_usd)}/conversation`}
        />
      </section>

      <div className="grid gap-4 xl:grid-cols-2">
        <DailyVolumeChart data={d.daily} />
        <SuccessRateChart data={d.daily} />
        <HBarChart
          title="Qualification funnel"
          subtitle="Each stage is a subset of the one above"
          data={d.funnel.map((f) => ({ label: f.stage, count: f.count }))}
          labelFormat={(s) => s}
        />
        <HBarChart
          title="Customer interest"
          subtitle="Leads by most recent stated interest"
          data={d.interest.map((i) => ({ label: i.interest, count: i.count }))}
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <div className="xl:col-span-1">
          <HBarChart title="Call outcomes" subtitle="All finished calls" data={d.outcomes.map((x) => ({ label: x.outcome, count: x.count }))} />
        </div>
        <Card className="xl:col-span-2">
          <CardHeader title="Campaigns" subtitle="Performance by campaign" />
          <Table>
            <thead>
              <tr>
                <Th>Campaign</Th>
                <Th>Status</Th>
                <Th className="text-right">Attempts</Th>
                <Th className="text-right">Connected</Th>
                <Th className="text-right">Qualified</Th>
                <Th className="text-right">Conversion</Th>
                <Th className="text-right">Cost</Th>
              </tr>
            </thead>
            <tbody className="tabular">
              {d.campaigns.map((c) => (
                <tr key={c.campaign_id}>
                  <Td>
                    <Link href={campaignHref(c.campaign_id)} className="font-medium text-brand-700 hover:underline">
                      {c.campaign_name}
                    </Link>
                  </Td>
                  <Td>
                    <StatusBadge status={c.status} />
                  </Td>
                  <Td className="text-right">{c.attempts}</Td>
                  <Td className="text-right">{fmtPct(c.connection_rate)}</Td>
                  <Td className="text-right">{c.qualified}</Td>
                  <Td className="text-right">{fmtPct(c.conversion_rate)}</Td>
                  <Td className="text-right">{fmtUSD(c.cost_usd)}</Td>
                </tr>
              ))}
              {d.campaigns.length === 0 && (
                <tr>
                  <Td colSpan={7} className="text-center text-ink-2">
                    No campaigns yet.
                  </Td>
                </tr>
              )}
            </tbody>
          </Table>
        </Card>
      </div>
    </div>
  );
}

function TempTile({ href, label, value, icon }: { href: string; label: string; value: number; icon: React.ReactNode }) {
  return (
    <Card className="px-4 py-3">
      <p className="flex items-center gap-1.5 text-xs font-medium text-ink-2">
        {icon}
        {label}
      </p>
      <p className="mt-1 text-2xl font-semibold text-ink">{value}</p>
      <Link href={href} className="mt-0.5 text-xs text-brand-700 hover:underline">
        View leads
      </Link>
    </Card>
  );
}
