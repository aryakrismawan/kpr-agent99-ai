# Voice AI Provider Comparison — KPR Takeover Outbound Campaign (Indonesia)

Research date: 2026-12-02. Sources are the providers' official documentation, plus third-party
pricing write-ups where the vendor page could not be read directly. Every claim is labeled:

- **VERIFIED (docs)**: read on the provider's official documentation during this research.
- **SECONDARY**: from third-party articles; may be stale or inaccurate.
- **UNVERIFIED**: could not be confirmed; must be checked with the vendor before go-live.

> **Bottom line:** none of the three providers is a "plug-and-call Indonesia" product. All three
> can run an Indonesian-language agent, but **calling +62 numbers needs telephony you bring
> yourself**: an Indonesian-capable carrier or SIP trunk with a registered Indonesian caller ID.
> Treat telephony and regulatory onboarding as a separate workstream from the AI agent.

## 1. Summary matrix

| Criterion (importance) | Retell AI | Vapi | Bland AI |
|---|---|---|---|
| Outbound calling (Critical) | Yes: `POST /v2/create-phone-call` — VERIFIED | Yes: `POST /call` with `customer.number` — VERIFIED | Yes: `POST /v1/calls` — VERIFIED |
| Indonesian (Critical) | `id-ID` listed in language-support docs — VERIFIED | Depends on the transcriber/voice chosen. Deepgram `multi` and Soniox (auto language detection and mid-call switching) are documented integrations. Indonesian quality is UNVERIFIED | `language: "id"` listed in call API — VERIFIED |
| English (Critical) | Yes — VERIFIED | Yes — VERIFIED | Yes — VERIFIED |
| ID↔EN switching mid-call | "Multilingual" agent setting exists; whether `id`+`en` switching is supported is UNVERIFIED | Soniox transcriber advertises mid-conversation switching — SECONDARY | UNVERIFIED |
| Real-time conversation / interruption handling | Native (turn-taking, interruption sensitivity) — SECONDARY | Native — SECONDARY | `interruptibility` 0–4 parameter — VERIFIED |
| Webhooks (Critical) | `call_started`, `call_ended`, `call_analyzed` (+ transcript/transfer events); retried up to 3x, may arrive out of order — VERIFIED | Server messages: `status-update`, `end-of-call-report`, `transcript`, …; tries once by default (retries need a `backoffPlan`) — VERIFIED | Post-call `webhook` URL per call — VERIFIED |
| Webhook authenticity | `x-retell-signature: v=<ms>,d=<hex>` = HMAC-SHA256(body+timestamp, API key), 5-min window — VERIFIED | Credential-based: Bearer, OAuth2, or HMAC (`x-signature` over `{timestamp}.{body}`) — VERIFIED | Post-call webhook signing scheme NOT FOUND in the docs read — UNVERIFIED |
| Transcripts | `transcript`, `transcript_object` (per turn), `call_analysis.call_summary` — VERIFIED | `artifact.transcript`, `artifact.messages` — VERIFIED | `concatenated_transcript`, `transcripts[]` — VERIFIED |
| Recordings | `recording_url` — VERIFIED | `artifact.recordingUrl` — VERIFIED | `recording_url` when `record: true` — VERIFIED |
| Idempotent call creation | `idempotency_key` (5–255 chars, 1-hour window) — VERIFIED | NOT FOUND | NOT FOUND |
| End an in-progress call via API | No endpoint found (`/end-call` page is 404) — UNVERIFIED | Not checked | Not checked |
| Price (High) | ~$0.07–0.31/min all-in (base $0.055/min + voice + LLM + telephony), batch dial +$0.005/dial — SECONDARY | $0.05/min platform fee + at-cost STT/LLM/TTS/telephony; ~$0.07–0.13/min typical — VERIFIED (platform fee) / SECONDARY (all-in) | Start $0.14/min (free plan), Build $0.12/min + $299/mo, Scale $0.11/min + $499/mo; $0.015 minimum per outbound attempt — SECONDARY / partly VERIFIED (billing docs) |
| Concurrency (High) | 20 free concurrent calls reported; extra concurrency ~$8/mo each — SECONDARY | Extra concurrency lines ~$10/mo each — SECONDARY | Plan-dependent — UNVERIFIED |
| **Indonesian phone numbers (Critical)** | "If using a number purchased from Retell, only US numbers are supported as destination." **+62 requires importing your own number via SIP trunk** — VERIFIED | "Free Vapi phone numbers use US area codes, and only inbound calls are supported." **Outbound/international requires importing Twilio/Telnyx/DIDWW/SIP numbers** — VERIFIED | Defaults to a US number pool. International calls need ≥$5 purchased credit. Explicit +62 support NOT FOUND — UNVERIFIED |
| Data privacy (Critical) | Data-storage settings and scrubbed transcript/recording fields exist — VERIFIED (fields). DPA, residency, and certifications UNVERIFIED | HIPAA add-on (pricing figures conflict) — SECONDARY | Enterprise terms — UNVERIFIED |

### Telephony into Indonesia (applies to every provider)

From Twilio's Indonesia guidelines (VERIFIED, Twilio docs):
- Calls to Indonesian numbers from outside Indonesia are "reachable, but not guaranteed".
- Calls to Indonesian numbers from toll-free caller IDs are not allowed. Twilio recommends a
  **Twilio Indonesian local number as CLI** (caller ID). Verified caller ID is "best effort".
- Local numbers need national ID / business registration and an address inside the number's
  locality. Number portability is not available.
- Twilio advises spreading traffic over several From numbers to keep volume per number low.

Practical consequence: plan for an **Indonesian local or mobile caller ID from a carrier that
terminates in Indonesia** (Twilio Elastic SIP Trunking, or a local Indonesian SIP provider),
imported into the voice platform. Unrecognised foreign caller IDs answer badly and can be
filtered as spam.

## 2. Indonesian regulatory notes (flag for Legal/Compliance; not legal advice)

- **UU No. 27 Tahun 2022 (PDP Law)**: needs a lawful basis for processing, purpose limitation,
  data-subject rights (access, deletion, objection), and breach notification.
- **POJK 22/2023 (OJK consumer protection)**: Art. 39 requires the consumer's **consent before
  a financial services business contacts them through personal communication channels to offer
  products**. Collection-call hours in Art. 62 (Mon–Sat 08:00–20:00 local time) apply to
  *collection*, not telemarketing. The telemarketing schedule rules need Legal to confirm
  (SECONDARY).
- Whether AI disclosure is required, and how, must be confirmed by Legal. The agent discloses it
  anyway.

The platform therefore makes **documented consent a hard precondition for dialing** (see
`ARCHITECTURE.md` §6). The default calling window is Mon–Sat 09:00–17:00 WIB, configurable per
campaign.

## 3. Decision

**Primary provider: Retell AI.** Secondary/fallback: **Vapi**. Bland remains an adapter skeleton.

Rationale:
1. **Indonesian is first-class and documented** (`id-ID`). This was verified in docs, not only in
   marketing pages.
2. **Webhook security is fully specified**: signed with a timestamp, 5-minute replay window,
   documented dedupe key (`event + call_id`), and documented out-of-order delivery. This maps
   directly onto our idempotent webhook processor.
3. **`idempotency_key` on call creation** protects against double-dialing a customer when a
   worker retries. That matters for both compliance and customer experience.
4. **Rich terminal data**: the `disconnection_reason` enum (dial_no_answer, dial_busy,
   voicemail_reached, user_requested_dnc, user_requested_callback, …) maps cleanly onto our retry
   policy, and `call_analysis` provides summaries.
5. Pricing is in the same band as the alternatives (~$0.07–0.31/min, SECONDARY). It has no
   monthly platform minimum, which suits a 100-attempts/day pilot.

Known Retell limitations we design around:
- **No Indonesian numbers from Retell**: we must import an Indonesian caller ID via SIP trunk.
  This is configuration, not code: `RETELL_FROM_NUMBER` is the imported number.
- No documented "end call" API endpoint. `RetellProvider.end_call()` raises
  `VoiceProviderError`, and `POST /calls/{id}/end` returns 409 with that message. The call is
  **not** marked canceled locally, so its real outcome and transcript are still recorded.
- Whether one agent can switch between `id` and `en` mid-call is unverified. We use Retell's
  multilingual setting, and the prompt instructs the language policy. This must be tested with a
  real call before launch.

Why not Vapi first: equally capable and similarly priced, but webhook auth must be configured
per credential, delivery is attempted once by default, and call-creation idempotency was not
found. Vapi's adapter is implemented against the documented API and can be switched in with
`VOICE_PROVIDER=vapi`.

Why not Bland: the post-call webhook signing scheme could not be verified, and the plan fee and
higher per-minute rates are worse for a pilot. Its adapter guards webhooks with a per-deployment
shared secret token in the webhook URL. That scheme is our own design.

## 4. Cost estimate (SECONDARY pricing, assumptions stated)

Assumptions: 100 attempts/day, 22 working days/month (2,200 attempts). 45% connect rate (990
conversations) with an average of 2.5 billed minutes. Unanswered attempts bill ~0.2 min
(ring/voicemail detection).

| | Retell (assume $0.12/min all-in) | Vapi (assume $0.11/min) | Bland Build ($0.12/min + $299 + $0.015/attempt) |
|---|---|---|---|
| Conversation minutes | 2,475 → $297 | $272 | $297 |
| Unanswered (1,210 × 0.2 min) | 242 → $29 | $27 | $29 |
| Fixed / per-attempt | ~$0–20 (numbers, concurrency) | ~$10–30 | $299 + $33 |
| **AI platform subtotal/month** | **≈ $330–350** | **≈ $310–330** | **≈ $660** |

Excluded and must be quoted separately: Indonesian SIP trunk and termination per minute (varies
widely by carrier), the Indonesian number rental, and LLM extraction (only if
`EXTRACTION_MODE=llm`). If 10% of conversations become qualified leads (~99/month), the cost per
qualified lead is ≈ $3.5 at the platform level. The dashboard computes actual cost per
conversation and per qualified lead from real call data (`ESTIMATED_COST_PER_MINUTE_USD` is used
only when the provider returns no cost).

## 5. Sources

- Retell docs: [create-phone-call](https://docs.retellai.com/api-references/create-phone-call),
  [get-call](https://docs.retellai.com/api-references/get-call),
  [webhook overview](https://docs.retellai.com/features/webhook-overview),
  [secure webhook](https://docs.retellai.com/features/secure-webhook),
  [custom telephony](https://docs.retellai.com/deploy/custom-telephony),
  [language support](https://docs.retellai.com/build/language-support)
- Vapi docs: [create call](https://docs.vapi.ai/api-reference/calls/create),
  [server events](https://docs.vapi.ai/server-url/events),
  [server authentication](https://docs.vapi.ai/server-url/server-authentication),
  [end-of-call report](https://docs.vapi.ai/server-url/end-of-call-report),
  [phone calling](https://docs.vapi.ai/phone-calling),
  [ended reasons](https://docs.vapi.ai/calls/call-ended-reason),
  [pricing](https://docs.vapi.ai/pricing), [multilingual](https://docs.vapi.ai/customization/multilingual)
- Bland docs: [POST /v1/calls](https://docs.bland.ai/api-v1/post/calls),
  [GET /v1/calls/{id}](https://docs.bland.ai/api-v1/get/calls-id),
  [billing](https://docs.bland.ai/platform/billing), [pricing](https://bland.ai/pricing)
- Twilio: [Indonesia voice guidelines](https://www.twilio.com/en-us/guidelines/id/voice),
  [Indonesia regulatory](https://www.twilio.com/en-us/guidelines/id/regulatory)
- Pricing (secondary): [Retell pricing guide (dupple)](https://dupple.com/learn/retell-ai-pricing),
  [eesel Retell pricing](https://www.eesel.ai/blog/retell-ai-pricing),
  [zeeg Vapi pricing](https://www.zeeg.me/en/blog/post/vapi-ai-pricing),
  [activepieces Bland pricing](https://www.activepieces.com/blog/bland-ai-pricing-in-2026-plans-and-cost-per-minute)
- Regulation: [OJK — POJK 22/2023](https://ojk.go.id/id/regulasi/Pages/Pelindungan-Konsumen-dan-Masyarakat-di-Sektor-Jasa-Keuangan.aspx),
  [Kontan on collection hours](https://keuangan.kontan.co.id/news/ojk-penagihan-bisa-di-luar-jam-yang-telah-ditetapkan-asal-sepertujuan-konsumen)
