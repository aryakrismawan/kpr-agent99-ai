"use client";

import { useState, type FormEvent } from "react";

import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { wibInputToIso } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import { useAgents } from "@/lib/settings";

import { Button, ErrorBanner, Field, Input, Select, Textarea } from "./ui";

/** Book a human consultation (HUMAN_CONSULTATION callback) for a lead. Times are entered in WIB. */
export function ScheduleConsultationForm({ leadId, onClose, onDone }: { leadId: number; onClose: () => void; onDone: () => void }) {
  const { data: agents } = useAgents();
  const { user } = useAuth();
  const [when, setWhen] = useState("");
  const [agent, setAgent] = useState<string>(user?.role === "sales_agent" ? String(user.id) : "");
  const [notes, setNotes] = useState("");
  const { busy, error, run } = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    const ok = await run(() =>
      api.post("/callbacks", {
        lead_id: leadId,
        scheduled_at: wibInputToIso(when),
        callback_type: "HUMAN_CONSULTATION",
        assigned_agent_id: agent ? Number(agent) : null,
        notes: notes || null,
      }),
    );
    if (ok) {
      setWhen("");
      setNotes("");
      onDone();
      onClose();
    }
  }
  return (
    <form onSubmit={submit} className="space-y-3">
      <ErrorBanner message={error} />
      <Field label="Date & time (WIB)">{(id) => <Input id={id} type="datetime-local" required value={when} onChange={(e) => setWhen(e.target.value)} />}</Field>
      <Field label="Consultant">
        {(id) => (
          <Select id={id} value={agent} onChange={(e) => setAgent(e.target.value)}>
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
      <Field label="Notes">{(id) => <Textarea id={id} value={notes} onChange={(e) => setNotes(e.target.value)} />}</Field>
      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" busy={busy}>
          Schedule
        </Button>
      </div>
    </form>
  );
}
