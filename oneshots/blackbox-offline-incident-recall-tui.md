# Blackbox — Offline Incident Recall TUI

**Difficulty:** hard  |  **Stack:** Python 3.10+ + Textual  |  **Estimated time:** 4–7 h

## The Problem

When production breaks at 03:00, the fastest path to a fix is usually a past
postmortem that describes the exact same failure. But those postmortems live in
a folder of markdown files nobody reads: grep finds words, not meaning, and it
can't rank "connection pool exhaustion" above a passing mention, can't show you
the sentence that matched, and forgets every bookmark and note you left behind.
You are building **Blackbox** — a keyboard-driven terminal application that
indexes a local folder of incident write-ups, answers queries in milliseconds,
and remembers what *you* learned from each one. No server, no network, no
search engine library: the index, the ranking, the query parser and the UI are
all yours.

## Requirements

1. **Corpus loading.** On launch, read every `*.md` file directly inside
   `./corpus` (non-recursive). Each file starts with a front-matter block
   delimited by `---` lines containing `id`, `title`, `date` (`YYYY-MM-DD`),
   `service`, `severity` (integer 1–3) and `tags` (comma-separated, trimmed,
   lowercased). Missing body, extra unknown keys, or CRLF line endings must be
   tolerated. A file with a malformed or missing header is skipped, counted in
   the status bar as `skipped`, and never crashes the app. A missing `corpus/`
   directory renders an empty-state panel naming the expected path instead of
   exiting.

2. **Tokenizer.** Lowercase the text, then emit maximal runs of alphanumeric
   characters as tokens (so `Connection-pool EXHAUSTION (p99)!` yields
   `connection`, `pool`, `exhaustion`, `p99`). Token positions are recorded per
   field: body, title and tags. Tags are tokenized the same way, including
   multi-word tags such as `connection-pool` → `connection`, `pool`.

3. **From-scratch inverted index.** Build term → postings in memory:
   `{term: {doc_id: {"body": [positions], "title": [...], "tags": [...]}}}`,
   plus document lengths and per-document term frequencies. Nothing may
   delegate this work to SQLite FTS, Whoosh, Tantivy, ripgrep, `grep`, or any
   search library — only the Python standard library and Textual.

4. **Persistent index + incremental rebuild.** Serialize the index and a file
   manifest to `data/index.json`. The manifest stores, per corpus file, its
   size, `mtime_ns` and SHA-256. On startup and on a 2-second poll, hash the
   corpus: new or modified files are re-indexed, deleted files are dropped, and
   untouched files are reused as-is. A changed file must cause exactly one
   document to be re-indexed. The status bar briefly shows
   `Indexed <n> docs · <k> changed`, and the current query, result selection
   and scroll position survive the refresh.

5. **BM25 ranking (exact formula).** For a positive query `q` and document `d`:

   - `idf(t) = ln(1 + (N - df(t) + 0.5) / (df(t) + 0.5))`, with `N` = number of
     indexed documents and `df(t)` = documents whose body, title or tags
     contain `t`.
   - `tf(t, d) = 3 * tf_body + 2 * tf_tags + 1 * tf_title` — title is weighted
     highest, then tags, then body.
   - `len_d` = number of body tokens; `avg_len` = mean body length over the
     corpus; `k1 = 1.2`, `b = 0.75`.
   - `score(q, d) = Σ_t idf(t) * (tf(t,d) * (k1 + 1)) / (tf(t,d) + k1 * (1 - b + b * len_d / avg_len))`
   - Order results by score descending, then `date` descending, then `id`
     ascending. Scores are rounded to 3 decimals for display only; ordering uses
     full precision.

6. **Query language.** Whitespace-separated clauses: bare terms are ANDed;
   `OR` between two clauses is a union; `"a b c"` is a contiguous phrase matched
   against body token positions; a leading `-` excludes matching documents
   (`-kafka`, `-"retry storm"`); filters are `tag:<tag>`, `sev:<1|2|3>`,
   `service:<name>`, `after:YYYY-MM-DD`, `before:YYYY-MM-DD`, `is:bookmarked`
   and `is:noted`. Filters AND with the text clauses. An empty query lists all
   documents, newest first, while still honouring filters.

7. **Invalid queries are non-destructive.** An unterminated quote, an unknown
   field (`color:red`), a non-integer `sev:`, or an unparsable date shows a red
   message in the status bar (e.g. `unterminated phrase`) and leaves the
   previous results untouched. The app must never raise.

8. **Result list.** The left pane lists one row per hit: date, severity badge,
   service, `★` when bookmarked, `✎` when a note exists, title, the rounded
   score, and one highlighted snippet. The focused row is visually distinct and
   the list stays usable at 80×24.

9. **Snippets with highlights.** For every result, take the first body match and
   show the 20-token window around it (±10 tokens), with `…` marking truncation;
   if there is no body match, show the first 20 body tokens. Every query term
   occurring in the snippet is reverse-video, and a matched phrase is
   additionally underlined. Highlighting must be computed from token spans, not
   by blind substring replacement (searching `pool` must not highlight `spool`).

10. **Reader pane and keyboard control.** The right pane shows the selected
    document's title, metadata line, note (if any) and body with query terms
    highlighted, and scrolls independently. Bindings: `/` focus search and
    `esc` release it; `↑`/`↓` or `k`/`j` move the selection; `enter` focus the
    reader; `space` / `pgdn` page down the reader and `g`/`G` jump to
    top/bottom; `o` toggle bookmark; `n` open the note editor; `t` add a tag;
    `ctrl+z` undo and `ctrl+y` redo; `s` save the current query as a named view;
    `v` open the saved-views picker; `?` open help; `q` quit. Search updates
    120 ms after the last keystroke.

11. **Notes.** `n` opens a modal with a multi-line editor; `ctrl+s` saves,
    `esc` cancels. Notes are per document, shown in the reader, and saving an
    empty note deletes it. Notes survive restarts.

12. **Undo / redo.** Bookmark toggles, note saves, tag additions and view
    creation each push an entry onto a 50-step undo stack. `ctrl+z` reverts in
    reverse order and `ctrl+y` reapplies; the status bar announces the action
    (`Undid: bookmark INC-004`). Undo must never resurrect a deleted document or
    touch the corpus.

13. **Persistence.** Write bookmarks, notes, user-added tags, saved views, the
    last query, the selected document id and the reader scroll offset to
    `data/state.json` on every mutation and on quit, and restore them on launch.
    A corrupt state file is renamed to `state.json.bak`, replaced with a clean
    one, and reported in the status bar.

14. **CLI modes.** `python blackbox.py --selftest` runs headless assertions
    against a temporary copy of the corpus (never the real one), prints one
    `PASS`/`FAIL` line per check and exits non-zero on any failure, without
    opening the TUI. `python blackbox.py --reindex` forces a full rebuild,
    prints `docs`, `terms`, `postings` and `elapsed_ms`, then exits. Both flags
    must work with no terminal attached.

15. **Sign-off:** the finished solution must display, somewhere easy to spot,
    the date and time it was produced and the model/author that produced it —
    the final line of the `?` help overlay must read
    `Blackbox 1.0 · built <YYYY-MM-DD HH:MM> · <model or author>`.

## Constraints

- Python 3.10+; the only third-party package is `textual` (`pip install textual`).
  Everything else is the standard library.
- No network access at runtime, no external services, no telemetry.
- The index, query parser, phrase matcher and BM25 scorer are implemented in the
  submitted code; no search library, no `subprocess` calls to `grep`/`rg`.
- `corpus/` is read-only input — never modify, rename or write into it. All
  generated files live under `data/`.
- Deterministic: the same corpus, state and query always produce the same
  ordering.
- Startup with the sample corpus in under 1 second; re-indexing the 10 provided
  documents after one edit in under 300 ms on a laptop-class machine.
- The TUI must not crash at 80×24 and must degrade gracefully (panes hide or
  stack) below 100 columns.

## Sample Data / Inputs

Create `corpus/` with exactly these ten files.

`corpus/INC-001.md`
```
---
id: INC-001
title: Checkout latency spike after pool resize
date: 2025-11-03
service: checkout
severity: 1
tags: database, connection-pool, latency
---
At 14:02 UTC the checkout API's p99 latency climbed from 180 ms to 4.8 s and the
error rate hit 11%. The on-call engineer found connection pool exhaustion in the
payments-db client: a capacity cleanup had resized the pool from 40 to 12
connections during the lunch peak.

Every request thread waited on a free connection, so retries stacked up and the
queue depth grew until the circuit breaker tripped. Restoring the pool size
drained the backlog within four minutes.

Follow-ups: pin pool size in config, alert on pool wait time above 250 ms, and
require a canary for capacity changes.
```

`corpus/INC-002.md`
```
---
id: INC-002
title: Redis eviction storm during flash sale
date: 2025-10-21
service: cart
severity: 2
tags: cache, redis, memory
---
A flash sale sent 9x normal traffic to the cart service. The Redis cluster began
evicting keys under allkeys-lru and the hit rate fell from 96% to 41%, so every
miss fell through to the primary database.

The eviction storm was self-inflicted: session keys and product detail keys
shared one cluster with no maxmemory policy tuned per workload. We split hot and
cold keys into separate clusters and added a memory headroom alert at 70%.

The lesson is that a memory limit without a policy is not a limit.
```

`corpus/INC-003.md`
```
---
id: INC-003
title: DNS resolver timeout in eu-west
date: 2025-09-14
service: edge
severity: 1
tags: network, dns, outage
---
At 03:14 UTC the edge fleet started returning 5 s resolver timeouts for roughly
6% of requests in eu-west. The primary DNS resolver had stopped answering AAAA
queries after a routine upgrade.

Failover to the secondary resolver was manual and took 22 minutes because the
runbook still described the old VIP. We now health-check both resolvers every
10 s and fail over automatically.

Postmortem action: rewrite the runbook, add resolver latency to the edge
dashboard.
```

`corpus/INC-004.md`
```
---
id: INC-004
title: Kafka consumer lag from poison message
date: 2025-08-30
service: billing
severity: 2
tags: kafka, queue, retry
---
A malformed invoice event entered the billing topic and every consumer retried
it forever. The retry storm pushed consumer lag to 2.1 million messages within
40 minutes.

The root cause was a bare except that retried all errors with no backoff and no
cap. The handler now retries three times with exponential backoff, then routes
the event to a dead-letter queue with the original headers attached.

We also added a lag alert at 50k messages per partition.
```

`corpus/INC-005.md`
```
---
id: INC-005
title: Disk full on log shipper nodes
date: 2025-08-12
service: observability
severity: 3
tags: disk, logging, retention
---
Log shipper nodes filled their disks because retention was configured per stream
rather than per node. When the busiest stream doubled its volume, /var filled
and the shipper stopped writing.

Recovery meant deleting 1.4 TB of rotated segments by hand. We moved to a 14-day
retention window, enabled zstd compression, and added a disk watermark alert at
80%.
```

`corpus/INC-006.md`
```
---
id: INC-006
title: Certificate expiry breaks internal mTLS
date: 2025-07-27
service: auth
severity: 1
tags: tls, certificates, auth
---
An internal certificate expired at 09:00 UTC and every service mesh sidecar began
refusing mTLS handshakes. Roughly 70% of internal calls failed for 18 minutes
until the new certificate was rolled out.

Rotation existed but only as a calendar reminder owned by one team. Certificates
now rotate every 90 days through automation, and an alert fires 21 days before
any expiry.
```

`corpus/INC-007.md`
```
---
id: INC-007
title: Bad deploy causes retry storm against payment gateway
date: 2025-12-02
service: payments
severity: 1
tags: deploy, retry, third-party
---
A bad deploy removed the jitter from the payment client's backoff, so every
failed authorization fired a retry storm at the gateway. The gateway answered
with 429s, which the client treated as retryable, which made the storm worse.

We rolled back in 6 minutes. The client now uses full jitter, caps retries at
five, respects Retry-After, and the deploy pipeline runs a 5% canary with
automatic rollback when the 429 rate passes 1%.
```

`corpus/INC-008.md`
```
---
id: INC-008
title: NTP drift causes token validation failures
date: 2025-06-19
service: auth
severity: 2
tags: clock, jwt, auth
---
Clock drift on two auth hosts reached 7 minutes after a hypervisor migration, and
the token service rejected every freshly minted JWT as not yet valid. Login error
rates hit 40% for 25 minutes.

NTP was configured but the daemon had been masked during a previous debugging
session. We now monitor clock offset per host and alert above 2 s, and token
validation errors are broken out by reason.
```

`corpus/INC-009.md`
```
---
id: INC-009
title: Connection pool exhaustion in analytics worker
date: 2025-05-08
service: analytics
severity: 2
tags: database, connection-pool, worker
---
An analytics backfill opened a new database connection for every row and
exhausted the pool within 90 seconds. Dashboards saw connection pool exhaustion
errors for the duration of the job.

The job now uses a bounded executor with a semaphore of 8 workers and streams
results in batches of 500. A saturation alert on pool wait time catches the next
offender.
```

`corpus/INC-010.md`
```
---
id: INC-010
title: Stale cache after deploy breaks CDN purge
date: 2025-04-16
service: storefront
severity: 3
tags: cache, cdn, deploy
---
A deploy changed the purge key without changing the purge tag, so the edge kept
serving stale cache for 40 minutes. Customers saw yesterday's prices on the
storefront.

We now purge by surrogate key, verify the purge in the deploy pipeline by
fetching the changed URL through the edge, and alert when edge and origin differ
for more than two minutes.
```

Required `--selftest` assertions (all must pass on the data above):

| Check | Command / condition | Expected |
|---|---|---|
| tokenize | `"Connection-pool EXHAUSTION (p99)!"` | `connection pool exhaustion p99` |
| phrase | `"connection pool exhaustion"` | exactly `{INC-001, INC-009}` |
| negation | `retry -kafka` | includes `INC-007`, excludes `INC-004` |
| filter | `tag:auth sev:1` | exactly `{INC-006}` |
| dates | `after:2025-11-01` | exactly `{INC-001, INC-007}` |
| empty query | `` (empty) | 10 docs, newest `INC-007` first |
| incremental | edit one file, re-index | `changed == 1`, `docs == 10` |
| undo | bookmark 3 docs, undo twice | only the first bookmark remains |

## Deliverable

- `blackbox.py` — a single-file application (Textual app, index, parser, CLI).
- `corpus/` — the ten `.md` files above, verbatim.
- `data/` — created at runtime; must not be committed by hand.
- Run the app: `pip install textual && python blackbox.py`
- Verify headless: `python blackbox.py --selftest`
- Rebuild the index: `python blackbox.py --reindex`

## Done When

- [ ] `python blackbox.py` opens a Textual app with search, results and reader
      panes, and the ten sample incidents appear before you type anything.
- [ ] Typing `connection pool` narrows to INC-001 and INC-009, with snippets
      showing the highlighted phrase.
- [ ] `tag:auth sev:1` returns only INC-006; `retry -kafka` hides INC-004.
- [ ] An unterminated quote (`"retry`) shows a status-bar error and leaves the
      previous results on screen.
- [ ] Bookmarking INC-004, quitting with `q` and restarting shows `★` still on
      that row, and `is:bookmarked` filters to it.
- [ ] Writing a note on INC-006 persists across a restart; `ctrl+z` after saving
      restores the previous note text.
- [ ] Editing a file in `corpus/` and waiting two seconds updates the status bar
      (`Indexed 10 docs · 1 changed`) without losing the selection.
- [ ] Deleting a corpus file removes it from results and its bookmarks/notes on
      the next refresh.
- [ ] `python blackbox.py --selftest` prints eight `PASS` lines and exits `0`.
- [ ] `python blackbox.py --reindex` prints doc/term/posting counts and elapsed
      time, then exits.
- [ ] The `?` overlay ends with the `Blackbox 1.0 · built …` sign-off line.
- [ ] The UI is readable at 80×24 with no traceback.

## Stretch Goals (optional)

- Prefix/fuzzy matching (edit distance 1) with the matched spelling shown in the
  snippet.
- A "related incidents" strip in the reader, scored by shared rare terms.
- Export the current result set to `data/export.md` as a dated timeline with
  links back to each document id.
