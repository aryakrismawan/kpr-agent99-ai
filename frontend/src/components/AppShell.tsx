"use client";

import {
  BadgeCheck,
  LayoutDashboard,
  LogOut,
  Megaphone,
  Menu,
  PhoneCall,
  Settings,
  Users,
  X,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, humanize } from "@/lib/format";

const NAV: { href: string; label: string; icon: LucideIcon }[] = [
  { href: "/overview", label: "Overview", icon: LayoutDashboard },
  { href: "/leads", label: "Leads", icon: Users },
  { href: "/campaigns", label: "Campaigns", icon: Megaphone },
  { href: "/calls", label: "Call history", icon: PhoneCall },
  { href: "/qualified", label: "Qualified leads", icon: BadgeCheck },
  { href: "/settings", label: "Settings", icon: Settings },
];

interface Health {
  provider: string;
  real_calls_allowed: boolean;
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const [health, setHealth] = useState<Health | null>(null);

  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    api.get<Health>("/health/ready").then(setHealth).catch(() => setHealth(null));
  }, []);

  const mock = health?.provider === "mock";
  const nav = (
    <nav aria-label="Main" className="flex flex-col gap-0.5 p-3">
      {NAV.map(({ href, label, icon: Icon }) => {
        const active = pathname === href || pathname.startsWith(`${href}/`);
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm",
              active ? "bg-brand-50 font-medium text-brand-700" : "text-ink-2 hover:bg-slate-100 hover:text-ink",
            )}
          >
            <Icon className="h-4 w-4" aria-hidden />
            {label}
          </Link>
        );
      })}
    </nav>
  );

  return (
    <div className="min-h-screen lg:flex">
      {/* desktop sidebar */}
      <aside className="hidden w-60 shrink-0 border-r border-line bg-white lg:block" data-testid="sidebar">
        <Brand />
        {nav}
      </aside>

      {/* mobile drawer */}
      {open && (
        <div className="fixed inset-0 z-40 bg-black/30 lg:hidden" onClick={() => setOpen(false)}>
          <aside className="h-full w-64 bg-white shadow-xl" onClick={(e) => e.stopPropagation()} data-testid="mobile-nav">
            <div className="flex items-center justify-between pr-3">
              <Brand />
              <button type="button" aria-label="Close menu" onClick={() => setOpen(false)} className="rounded-md p-1.5 hover:bg-slate-100">
                <X className="h-4 w-4" />
              </button>
            </div>
            {nav}
          </aside>
        </div>
      )}

      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line bg-white/90 px-4 backdrop-blur">
          <button
            type="button"
            aria-label="Open menu"
            onClick={() => setOpen(true)}
            className="rounded-md p-1.5 text-ink-2 hover:bg-slate-100 lg:hidden"
          >
            <Menu className="h-5 w-5" />
          </button>
          {health && (
            <span
              className={cn(
                "rounded-full px-2.5 py-0.5 text-xs font-medium",
                mock ? "bg-amber-50 text-amber-800 ring-1 ring-amber-200" : "bg-green-50 text-green-800 ring-1 ring-green-200",
              )}
              title={mock ? "Mock provider: no real phone calls are placed" : undefined}
            >
              {mock ? "Mock mode · no real calls" : `Provider: ${health.provider}${health.real_calls_allowed ? " · live" : " · dialing blocked"}`}
            </span>
          )}
          <div className="ml-auto flex items-center gap-3">
            {user && (
              <div className="hidden text-right sm:block">
                <p className="text-sm font-medium text-ink">{user.name}</p>
                <p className="text-xs text-ink-2">{humanize(user.role)}</p>
              </div>
            )}
            <button
              type="button"
              onClick={logout}
              className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm text-ink-2 hover:bg-slate-100 hover:text-ink"
            >
              <LogOut className="h-4 w-4" aria-hidden />
              <span className="hidden sm:inline">Sign out</span>
            </button>
          </div>
        </header>
        <main className="mx-auto max-w-7xl p-4 sm:p-6">{children}</main>
      </div>
    </div>
  );
}

function Brand() {
  return (
    <div className="flex h-14 items-center gap-2 px-5">
      <span className="flex h-7 w-7 items-center justify-center rounded-md bg-brand-600 text-white">
        <PhoneCall className="h-3.5 w-3.5" aria-hidden />
      </span>
      <span className="text-sm font-semibold text-ink">KPR Agent99</span>
    </div>
  );
}
