"use client";

import { api } from "./api";
import { useApi } from "./hooks";
import type { SettingsView } from "./types";

let cache: Promise<SettingsView> | null = null;

/** Settings are read often and change rarely: share one request per page load. */
export function useSettings(force = 0) {
  return useApi(
    () => {
      if (!cache || force) cache = api.get<SettingsView>("/settings").catch((e) => {
        cache = null;
        throw e;
      });
      return cache;
    },
    [force],
  );
}

export function invalidateSettings() {
  cache = null;
}

export function useAgents() {
  return useApi(() => api.get<{ id: number; name: string; role: string }[]>("/users/agents"), []);
}
