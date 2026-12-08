# The Factory Dashboard Reports T3 Usage Through T3 Code's Own Reader

**Status**: Accepted; implemented on 2026-12-08. Builds on [ADR 0169](0169-t3-usage-records-stored-on-factory-host.md), which stores the authoritative `records-1` usage artifacts on the Factory Host, and [ADR 0156](0156-the-t3-code-persistent-storage-volume-keeps-usage-records-not-conversations.md), which establishes T3 Code as the only reader of those records.

The operator wants the combined T3 Code usage collected on the Factory Host to be visible in the Factory Dashboard as tokens and T3-reported USD cost, without starting a Development Sandbox. The host store already holds the records, but its dashboard-authenticated endpoints expose storage details rather than usage totals.

## Decisions

1. **A Usage page backed by a cached host report.** Add `/usage` to the Factory Dashboard. It shows a summary, a daily trend, and a provider/model breakdown with input, cached input, cache creation, output, and reasoning tokens, plus records and T3-reported cost. Provider, model, date-range, and token/cost filters run in the browser over one report; the backend does not query T3 once per filter. The report endpoints live under `/api/usage/`, so the dashboard BFF proxies them with Basic authentication; the writer-scoped `/api/t3-usage/*` routes and Caddy's direct route to the Factory Backend are unchanged.

2. **T3 Code remains the usage reader.** A refresh stages a consistent snapshot of the host store, starts a throwaway T3 Code server through `scripts.t3_usage_harness`, and aggregates its `(provider, model, day)` buckets. The report never decodes Claude, Codex, Antigravity, or OpenCode records itself, so T3 Code's decoding, retention, pricing, and deduplication rules stay authoritative. The Factory Backend image already carries the pinned T3 Code binary.

3. **Both provider-root modes are combined once, by transcript path.** The host store can hold default-root (`/root/.claude`, `/root/.codex`) and canonical Sign-in-root entries. A single report query maps default keys onto the canonical Sign-in roots and keeps the Sign-in entry when both describe the same relative transcript path, then runs T3 Code in Sign-in mode. Antigravity and OpenCode inputs are counted once. This avoids both dropping default-mode usage and double-counting a transcript present under both roots.

4. **The report is cached; refresh is explicit.** Opening the page reads the last report immediately and then recalculates it; the Refresh button recalculates again. There is no timed refresh while the page stays open. A successful refresh replaces the cache; a failed refresh leaves the previous report and timestamp visible with an error.

5. **The default period is Today, in the browser's time zone.** The report records the IANA time zone T3 Code grouped days in, and the page shows it. Other periods are 7 days, 30 days, all retained history, and a custom range.

6. **Attribution beyond provider and model is deferred.** Per-repository, per-conversation, and per-Sign-in breakdowns wait for evidence that the stored records identify those dimensions reliably.

## Rejected

- **Decoding usage records in the Factory Backend.** It would copy T3 Code's protocol readers and drift from its rules, the reason ADR 0156 rejected extracting Antigravity usage itself.
- **Recomputing on every filter change.** The report is a few hundred daily buckets; filtering in the browser keeps T3 Code scans to page opening and explicit refreshes.
- **A timed dashboard refresh.** It would start T3 Code repeatedly for data that only changes when a sandbox uploads a delta.
- **Adding default-root and Sign-in-root totals together.** Antigravity and OpenCode are mode-independent, and Claude transcripts can appear under both roots, so a naive sum double-counts.

## Consequences

- A refresh starts T3 Code and takes seconds on a populated host store; refreshes are serialized, and the page keeps the previous report available while one runs.
- The cached report is disposable and lives beside the usage store under the Factory Host state directory; it is not part of `modal-sandbox state backup`.
- The report includes the full retained history in one JSON document. Filters and the daily trend derive from it without further backend work.
