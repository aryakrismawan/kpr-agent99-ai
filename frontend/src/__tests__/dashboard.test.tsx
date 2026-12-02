import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "@/lib/api";
import type { Campaign, Lead, LeadDetail } from "@/lib/types";

// ----------------------------------------------------------------------------- module mocks
const h = vi.hoisted(() => ({
  role: "admin" as string,
  pathname: "/overview",
  params: {} as Record<string, string>,
  push: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: h.push, replace: h.push, back: vi.fn() }),
  usePathname: () => h.pathname,
  useParams: () => h.params,
  useSearchParams: () => new URLSearchParams(h.params),
}));

vi.mock("@/lib/auth", async (orig) => ({
  ...(await orig<typeof import("@/lib/auth")>()),
  useAuth: () => ({
    user: { id: 1, name: "Test User", email: "t@example.com", role: h.role, is_active: true, created_at: "" },
    loading: false,
    login: vi.fn(),
    logout: vi.fn(),
    can: (...roles: string[]) => roles.includes(h.role),
  }),
}));

vi.mock("@/lib/api", async (orig) => ({
  ...(await orig<typeof import("@/lib/api")>()),
  api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), del: vi.fn(), upload: vi.fn(), download: vi.fn() },
}));

import CampaignDetailPage from "@/app/(app)/campaigns/view/page";
import CallsPage from "@/app/(app)/calls/page";
import LeadDetailPage from "@/app/(app)/leads/view/page";
import LeadsPage from "@/app/(app)/leads/page";
import OverviewPage from "@/app/(app)/overview/page";
import { AppShell } from "@/components/AppShell";

// ----------------------------------------------------------------------------- fixtures
const SETTINGS = {
  app_mode: "demo",
  voice_provider: "mock",
  real_calls_allowed: false,
  providers: [{ name: "mock", configured: true, missing: [], implementation_status: "mock", is_real: false, selected: true }],
  defaults: {
    daily_call_limit: 100,
    max_retries: 2,
    retry_interval_minutes: 120,
    max_concurrent_calls: 5,
    calling_timezone: "Asia/Jakarta",
    calling_start_time: "09:00",
    calling_end_time: "17:00",
    calling_days: [0, 1, 2, 3, 4, 5],
  },
};

function lead(over: Partial<Lead> = {}): Lead {
  return {
    id: 1,
    full_name: "Budi Santoso",
    phone_masked: "+62812****801",
    phone_number: "+6281234567801",
    language_preference: "auto",
    mortgage_status: "ACTIVE_MORTGAGE",
    mortgage_bank: "BCA",
    mortgage_duration: 4,
    remaining_tenure: 11,
    outstanding_balance: null,
    monthly_installment: 6500000,
    interest_rate: 9,
    interest_type: "FLOATING",
    customer_interest: "HIGHLY_INTERESTED",
    lead_score: 100,
    lead_category: "HOT",
    follow_up_consent: true,
    preferred_callback_time: null,
    do_not_contact: false,
    contact_eligibility_status: "ELIGIBLE",
    follow_up_status: "NEW",
    assigned_agent_id: null,
    assigned_agent_name: null,
    last_call_at: "2026-12-01T03:00:00Z",
    last_call_outcome: "QUALIFIED_LEAD",
    source: "demo_seed",
    mock_scenario: null,
    created_at: "2026-11-20T03:00:00Z",
    updated_at: "2026-12-01T03:00:00Z",
    ...over,
  };
}

const CALL = {
  id: 7,
  lead_id: 1,
  lead_name: "Budi Santoso",
  phone_masked: "+62812****801",
  campaign_id: 1,
  campaign_name: "Pilot",
  provider: "mock",
  provider_call_id: "mock_7",
  call_status: "COMPLETED",
  call_outcome: "QUALIFIED_LEAD",
  language_detected: "id",
  call_duration: 95,
  summary: "Active KPR at BCA; interested.",
  attempt_number: 1,
  is_callback: false,
  end_reason: "agent_hangup",
  failure_reason: null,
  estimated_cost_usd: 0.19,
  has_recording: false,
  started_at: "2026-12-01T03:00:00Z",
  ended_at: "2026-12-01T03:01:35Z",
  created_at: "2026-12-01T03:00:00Z",
};

function campaign(over: Partial<Campaign> = {}): Campaign {
  return {
    id: 1,
    campaign_name: "Jabodetabek Pilot",
    description: "Pilot",
    daily_call_limit: 100,
    calling_start_time: "09:00",
    calling_end_time: "17:00",
    calling_days: [0, 1, 2, 3, 4, 5],
    timezone: "Asia/Jakarta",
    language_mode: "auto",
    provider: "mock",
    max_retries: 2,
    retry_interval_minutes: 120,
    max_concurrent_calls: 5,
    status: "DRAFT",
    created_at: "",
    started_at: null,
    stopped_at: null,
    stats: {
      assigned_leads: 10,
      eligible_leads: 8,
      status_counts: { PENDING: 8 },
      attempts_today: 12,
      remaining_today: 88,
      active_calls: 0,
      calls_total: 30,
      answered_total: 20,
      qualified_total: 6,
      completed_leads: 2,
      in_calling_window: true,
    },
    ...over,
  };
}

type Routes = Record<string, unknown | ((q?: Record<string, unknown>) => unknown)>;
function routeGet(routes: Routes) {
  vi.mocked(api.get).mockImplementation(async (path: string, q?: Record<string, unknown>) => {
    const r = routes[path];
    if (r === undefined) throw new Error(`unmocked GET ${path}`);
    return (typeof r === "function" ? (r as (q?: Record<string, unknown>) => unknown)(q) : r) as never;
  });
}
const lastQuery = (path: string) => {
  const calls = vi.mocked(api.get).mock.calls.filter((c) => c[0] === path);
  return calls[calls.length - 1]?.[1] as Record<string, unknown> | undefined;
};

beforeEach(() => {
  h.role = "admin";
  h.params = {};
  h.pathname = "/overview";
});

// ----------------------------------------------------------------------------- 1. dashboard rendering
describe("Overview dashboard", () => {
  const overview = {
    total_leads: 64, eligible_leads: 50, do_not_contact_leads: 3, calls_today: 21, answered_today: 15, unanswered_today: 6,
    in_progress_calls: 0, calls_total: 61, answered_total: 42, connection_rate: 0.6885, successful_conversations: 38,
    successful_conversation_rate: 0.62, mortgage_identification_rate: 0.79, interested_total: 20, interested_rate: 0.5,
    qualified_leads: 24, qualified_rate: 0.6, consultation_bookings: 19, booking_rate: 0.5, hot: 18, warm: 6, cold: 14,
    unscored: 26, conversion_rate: 0.5, avg_call_duration: 92, estimated_cost_total_usd: 10.03,
    cost_per_successful_conversation_usd: 0.26, cost_per_qualified_lead_usd: 0.42, demo_mode: true, voice_provider: "mock",
  };
  const daily = [
    { date: "2026-12-01", attempts: 10, answered: 7, unanswered: 3, interested: 3, qualified: 2, success_rate: 0.7 },
    { date: "2026-12-02", attempts: 21, answered: 15, unanswered: 6, interested: 5, qualified: 4, success_rate: 0.714 },
  ];

  beforeEach(() =>
    routeGet({
      "/analytics/overview": overview,
      "/analytics/daily": daily,
      "/analytics/interest-distribution": [{ interest: "INTERESTED", count: 9 }],
      "/analytics/funnel": [{ stage: "Attempted", count: 61 }, { stage: "Connected", count: 42 }],
      "/analytics/outcomes": [{ outcome: "QUALIFIED_LEAD", count: 19 }],
      "/analytics/campaigns": [
        { campaign_id: 1, campaign_name: "Jabodetabek Pilot", status: "ACTIVE", attempts: 61, answered: 42, qualified: 19,
          connection_rate: 0.69, conversion_rate: 0.5, cost_usd: 10.03 },
      ],
    }),
  );

  it("renders KPIs from the API, the demo-mode notice and every chart", async () => {
    render(<OverviewPage />);
    expect(await screen.findByText("Total leads")).toBeInTheDocument();
    const kpis = screen.getByRole("region", { name: "Key metrics" });
    expect(within(kpis).getByText("64")).toBeInTheDocument();
    expect(within(kpis).getByText("69%")).toBeInTheDocument(); // connection rate
    expect(screen.getByText(/No real phone calls were placed/)).toBeInTheDocument();
    for (const t of ["Daily call volume", "Connection success rate", "Qualification funnel", "Customer interest", "Call outcomes"]) {
      expect(screen.getByText(t)).toBeInTheDocument();
    }
    expect(screen.getByRole("link", { name: "Jabodetabek Pilot" })).toHaveAttribute("href", "/campaigns/view?id=1");
  });

  it("every chart offers an accessible table view", async () => {
    render(<OverviewPage />);
    const group = await screen.findByRole("group", { name: "Daily call volume view" });
    await userEvent.click(within(group).getByRole("button", { name: /Table/ }));
    const table = screen.getByRole("table", { name: "Daily call volume data" });
    expect(within(table).getByText("Answered")).toBeInTheDocument();
    expect(within(table).getByText("15")).toBeInTheDocument();
  });
});

// ----------------------------------------------------------------------------- 2-4. leads: search, filters, CSV upload
describe("Leads page", () => {
  beforeEach(() => {
    window.history.replaceState(null, "", "/leads");
    routeGet({
      "/leads": (q?: Record<string, unknown>) => {
        const all = [lead(), lead({ id: 2, full_name: "Siti Aminah", lead_category: "WARM", lead_score: 55 })];
        const items = q?.q ? all.filter((l) => l.full_name.toLowerCase().includes(String(q.q).toLowerCase())) : all;
        return { items, total: items.length, page: 1, page_size: 20 };
      },
    });
  });

  it("lists leads with eligibility and score badges", async () => {
    render(<LeadsPage />);
    expect(await screen.findByRole("link", { name: "Budi Santoso" })).toHaveAttribute("href", "/leads/view?id=1");
    expect(screen.getAllByText("Eligible").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Rp 6.500.000")).toHaveLength(2);
  });

  it("searches by text (debounced) and sends q to the API", async () => {
    render(<LeadsPage />);
    await screen.findByText("Siti Aminah");
    await userEvent.type(screen.getByLabelText("Search leads"), "siti");
    await waitFor(() => expect(lastQuery("/leads")?.q).toBe("siti"));
    await waitFor(() => expect(screen.queryByText("Budi Santoso")).not.toBeInTheDocument());
    expect(screen.getByText("Siti Aminah")).toBeInTheDocument();
  });

  it("applies filters and sort, resetting to page 1", async () => {
    render(<LeadsPage />);
    await screen.findByText("Budi Santoso");
    await userEvent.selectOptions(screen.getByLabelText("Lead category"), "HOT");
    await userEvent.selectOptions(screen.getByLabelText("Eligibility"), "PENDING_CONSENT");
    await userEvent.selectOptions(screen.getByLabelText("Sort"), "full_name");
    await waitFor(() =>
      expect(lastQuery("/leads")).toMatchObject({ lead_category: "HOT", contact_eligibility_status: "PENDING_CONSENT", sort: "full_name", page: 1 }),
    );
  });

  it("reads initial filters from the URL", async () => {
    window.history.replaceState(null, "", "/leads?lead_category=COLD");
    render(<LeadsPage />);
    await waitFor(() => expect(lastQuery("/leads")?.lead_category).toBe("COLD"));
  });

  it("uploads a CSV and shows the import summary", async () => {
    vi.mocked(api.upload).mockResolvedValue({ created: 2, duplicates: 1, invalid: 1, errors: [{ row: 4, error: "duplicate phone number" }] } as never);
    render(<LeadsPage />);
    await userEvent.click(await screen.findByRole("button", { name: /Import CSV/ }));
    const dialog = screen.getByRole("dialog", { name: "Import leads from CSV" });
    expect(within(dialog).getByText(/does/)).toHaveTextContent("Uploading numbers does not authorize calling");
    const file = new File(["full_name,phone_number\nA,0812\n"], "leads.csv", { type: "text/csv" });
    await userEvent.upload(within(dialog).getByLabelText(/CSV file/), file);
    await userEvent.click(within(dialog).getByRole("button", { name: "Upload" }));
    expect(api.upload).toHaveBeenCalledWith("/leads/import", file);
    expect(await within(dialog).findByText(/Imported 2 · 1 duplicates · 1 invalid/)).toBeInTheDocument();
    expect(within(dialog).getByText(/Row 4: duplicate phone number/)).toBeInTheDocument();
  });

  it("hides management actions from viewers", async () => {
    h.role = "viewer";
    render(<LeadsPage />);
    await screen.findByText("Budi Santoso");
    expect(screen.queryByRole("button", { name: /Import CSV/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add lead/ })).not.toBeInTheDocument();
  });
});

// ----------------------------------------------------------------------------- 5. campaign controls
describe("Campaign controls", () => {
  function setup(status: Campaign["status"]) {
    h.params = { id: "1" };
    let current = campaign({ status });
    routeGet({
      "/campaigns/1": () => current,
      "/campaigns/1/leads": { items: [], total: 0, page: 1, page_size: 20 },
      "/settings": SETTINGS,
    });
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path === "/campaigns/1/start") current = campaign({ status: "ACTIVE" });
      if (path === "/campaigns/1/pause") current = campaign({ status: "PAUSED" });
      return current as never;
    });
  }

  it("starts a draft campaign, then can pause it", async () => {
    setup("DRAFT");
    render(<CampaignDetailPage />);
    await userEvent.click(await screen.findByRole("button", { name: /Start/ }));
    expect(api.post).toHaveBeenCalledWith("/campaigns/1/start");
    await userEvent.click(await screen.findByRole("button", { name: /Pause/ }));
    expect(api.post).toHaveBeenCalledWith("/campaigns/1/pause");
    expect(await screen.findByRole("button", { name: /Resume/ })).toBeInTheDocument();
  });

  it("shows stats and offers mock simulation for active mock campaigns", async () => {
    setup("ACTIVE");
    render(<CampaignDetailPage />);
    expect(await screen.findByText("12 / 100")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Simulate calls/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Run scheduler now/ })).toBeInTheDocument();
  });

  it("surfaces backend refusals (e.g. no eligible leads)", async () => {
    setup("DRAFT");
    vi.mocked(api.post).mockRejectedValue(new Error("No eligible leads assigned."));
    render(<CampaignDetailPage />);
    await userEvent.click(await screen.findByRole("button", { name: /Start/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No eligible leads assigned.");
  });

  it("viewers get no controls", async () => {
    h.role = "viewer";
    setup("ACTIVE");
    render(<CampaignDetailPage />);
    await screen.findByText("12 / 100");
    expect(screen.queryByRole("button", { name: /Pause|Stop|Start/ })).not.toBeInTheDocument();
  });
});

// ----------------------------------------------------------------------------- 6. call history
describe("Call history", () => {
  it("lists calls, filters by outcome, and opens the transcript", async () => {
    routeGet({
      "/calls": { items: [CALL], total: 1, page: 1, page_size: 25 },
      "/campaigns": [campaign()],
      "/calls/7": {
        ...CALL,
        transcript: [
          { role: "agent", text: "Halo, saya Sari, asisten virtual berbasis AI." },
          { role: "customer", text: "Iya, masih ada KPR di BCA." },
        ],
        extracted_data: { mortgage_bank: "BCA", lead_score: 100, lead_category: "HOT", evidence: { mortgage_bank: "di BCA" } },
        confidence_score: 0.8,
        score_breakdown: { active_mortgage: 30 },
        recording_url: null,
      },
    });
    render(<CallsPage />);
    expect(await screen.findByText("Active KPR at BCA; interested.")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Call outcome"), "QUALIFIED_LEAD");
    await waitFor(() => expect(lastQuery("/calls")?.call_outcome).toBe("QUALIFIED_LEAD"));
    await userEvent.click(screen.getByText("Active KPR at BCA; interested."));
    const dialog = await screen.findByRole("dialog", { name: "Call #7" });
    const transcript = await within(dialog).findByRole("list", { name: "Transcript" });
    expect(within(transcript).getByText(/asisten virtual berbasis AI/)).toBeInTheDocument();
    expect(within(dialog).getByText("“di BCA”")).toBeInTheDocument();
  });
});

// ----------------------------------------------------------------------------- 7. lead detail
describe("Lead detail", () => {
  function setup(over: Partial<LeadDetail> = {}) {
    h.params = { id: "1" };
    const detail: LeadDetail = {
      ...lead(),
      calls: [CALL],
      qualifications: [],
      callbacks: [],
      consents: [{ id: 1, lead_id: 1, consent_type: "TELEMARKETING_CALL", consent_status: "GRANTED", consent_source: "Web form", call_id: null, recorded_at: "2026-11-20T03:00:00Z", revoked_at: null }],
      notes: [],
      ...over,
    };
    routeGet({ "/leads/1": detail, "/settings": SETTINGS, "/users/agents": [{ id: 3, name: "Rani", role: "sales_agent" }] });
  }

  it("shows the mortgage profile, consent trail and call history", async () => {
    setup();
    render(<LeadDetailPage />);
    expect(await screen.findByRole("heading", { name: "Budi Santoso" })).toBeInTheDocument();
    expect(screen.getByText("Rp 6.500.000")).toBeInTheDocument();
    expect(screen.getByText(/Web form/)).toBeInTheDocument();
    expect(screen.getByText("Active KPR at BCA; interested.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Simulate call \(mock\)/ })).toBeEnabled();
  });

  it("blocks calling a DNC lead and explains why", async () => {
    setup({ do_not_contact: true, contact_eligibility_status: "DO_NOT_CONTACT" });
    render(<LeadDetailPage />);
    expect(await screen.findByText(/on the Do-Not-Contact list/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Simulate call/ })).toBeDisabled();
    expect(screen.queryByRole("button", { name: /^Do not contact$/ })).not.toBeInTheDocument();
  });

  it("marks a lead Do-Not-Contact", async () => {
    setup();
    vi.mocked(api.post).mockResolvedValue({} as never);
    render(<LeadDetailPage />);
    await userEvent.click(await screen.findByRole("button", { name: /Do not contact/ }));
    const dialog = screen.getByRole("dialog", { name: "Add to Do-Not-Contact list" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Confirm" }));
    expect(api.post).toHaveBeenCalledWith("/leads/1/do-not-contact", { reason: "Customer requested no further contact" });
  });

  it("adds a note", async () => {
    setup();
    vi.mocked(api.post).mockResolvedValue({} as never);
    render(<LeadDetailPage />);
    await userEvent.type(await screen.findByLabelText("New note"), "Prefers WhatsApp");
    await userEvent.click(screen.getByRole("button", { name: "Add note" }));
    expect(api.post).toHaveBeenCalledWith("/leads/1/notes", { text: "Prefers WhatsApp" });
  });
});

// ----------------------------------------------------------------------------- 8. responsive layout
describe("Responsive app shell", () => {
  beforeEach(() => routeGet({ "/health/ready": { provider: "mock", real_calls_allowed: false } }));

  it("has a desktop sidebar (lg+) and a mobile drawer behind a menu button", async () => {
    render(
      <AppShell>
        <p>content</p>
      </AppShell>,
    );
    const sidebar = screen.getByTestId("sidebar");
    expect(sidebar.className).toMatch(/hidden/);
    expect(sidebar.className).toMatch(/lg:block/);
    const menu = screen.getByRole("button", { name: "Open menu" });
    expect(menu.className).toMatch(/lg:hidden/);
    expect(screen.queryByTestId("mobile-nav")).not.toBeInTheDocument();
    await userEvent.click(menu);
    const drawer = screen.getByTestId("mobile-nav");
    expect(within(drawer).getByRole("link", { name: /Leads/ })).toHaveAttribute("href", "/leads");
    await userEvent.click(within(drawer).getByRole("button", { name: "Close menu" }));
    expect(screen.queryByTestId("mobile-nav")).not.toBeInTheDocument();
  });

  it("marks the current page and shows the mock-mode badge", async () => {
    h.pathname = "/leads/view";
    render(
      <AppShell>
        <p>content</p>
      </AppShell>,
    );
    const link = within(screen.getByTestId("sidebar")).getByRole("link", { name: /Leads/ });
    expect(link).toHaveAttribute("aria-current", "page");
    expect(await screen.findByText(/Mock mode · no real calls/)).toBeInTheDocument();
  });
});
