# Wandering Sparrow

Small portable C utilities, with isolated, reproducible synthetic tests. Early experimental code: not deployed, not a complete mail or monitoring application.

| Utility | Purpose | Boundary |
|---|---|---|
| `github-branch` | GET a public GitHub branch via libcurl | Read-only; no token, private-repo access or publisher |
| `heartbeat-check` | Find gaps in descending UTC epoch timestamps | Caller supplies timestamps; validates all ≤4096 rows; no scheduler or database |
| `heartbeat-summary` | Count words/characters and bound normalized ASCII output | Input **must already be sanitized and allowlisted**; not a redactor |
| `mock-mail` | Loopback-only TLS IMAP read-only EXAMINE and SMTP transport probe | Only mock addresses and fake credentials; no real mailbox or recipient |
| `mail-filter` | Candidate classification of normalized carrier messages | FedEx, UPS, USPS, Amazon. Not an authentication or general MIME/HTML parser |
| [weather](weather/README.md) | Keyless station weather, measured AirNow, per-pollutant local observations and optional personal-use model forecasts | Runtime location only; no persistent DB, live email send or site deployment |

## Build and test

C17 compiler, make, pkg-config, and libcurl development headers. The C programs require no Python runtime. Python 3 and OpenSSL run synthetic tests; the separate bounded MIME adapter also uses only Python's mature standard library, without a persistent process or installed Python packages. Weather and briefing wrappers use curl and jq (both compiled utilities). The calendar-day briefing ledger requires installed IANA timezone data (tzdata on Debian).

On Debian 13:
```sh
# Only needed on a development or CI machine missing these packages:
# apt install build-essential pkg-config libcurl4-openssl-dev curl jq python3 openssl ca-certificates tzdata
make
make test
make sanitize
```

Tests never connect to real mail accounts or ship real messages. GitHub probe argument tests do not make network calls. The loopback mail fixture generates a temporary TLS certificate and deletes it when done. IMAP uses a bounded buffer and publishes the message only after a successful fetch. Output write/flush errors fail the command. A mock read-only EXAMINE and blocked reconnect are tested; actual Gmail read-only behavior remains unqualified.

The classifier accepts decoded `From:` and `Subject:` headers, a blank separator, and optional normalized plain text. The TSV output contains carrier, status, partial flag, carrier email sender, tracking ID (if identified), shipment sender (if identified), and `verification_required`. Exit 0 means candidate, 1 means no match, 2 means invalid or ambiguous. Never treat a candidate as authenticated; genuine ingress verification and safe MIME parsing are separate gates. Do not commit real messages, tracking IDs, private repository data, credentials, logs, or raw tool transcripts.

## Portability and release gates

Targets: existing Debian 13 x86_64 test environment; GitHub CI is configured for Debian 13 containers on x86_64 and arm64. No tested Pi hardware, macOS or Windows deployment yet. No scheduled jobs, live system changes or production release deployment. Treat CI failures as review items; approve fixes through pull requests.

### Delivery mail adapter (candidate only)

The bounded MIME/HTML normalizer and FedEx candidate extraction are in [deliveries/](deliveries/README.md). They use existing standard-library MIME/HTML handling and jq, without AI, an account password, a database, or remote image loads. No calendar integration or mail send is enabled.

### Deterministic brief and recent-mail digest

`jq` rules prioritize exact healthcare/priority senders, group routine bulk notices, dedupe, and explicitly truncate long excerpts; no AI decides what is important. The 75-word/550-codepoint morning formatter preserves checked sections, escapes HTML and fails rather than silently dropping qualifying records. Both require normalized, verified upstream input. No real account data or live outbound sends.

### Native Debian / Raspberry Pi install (no container)

From a checked-out, reviewed repository version, as your normal user:

    sh install/bootstrap.sh

If build prerequisites are missing, the explicit provisioning option is `sh install/bootstrap.sh --with-deps`. It uses existing Debian repositories, does not upgrade the OS, and invokes sudo only for the prerequisite packages. All tests run first. User-local `~/.local/bin/wsp` dispatches small tools, with config in `$XDG_CONFIG_HOME/wandering-sparrow` (default `~/.config/wandering-sparrow`). One atomic release pointer switches to a fully copied version including a previous-release reference; a marked previous release is retained. Atomic rename is not a guarantee of SD-card durability after power loss; physical interruption survival remains unqualified. Concurrent installs refuse rather than race. No system services, credential files, live mailbox, cron/timer, calendar changes, or outbound sends are enabled automatically. The local mock transport is not installed as a production tool.

For resource investigation run `wsp pi-audit`: read-only memory, load, disk, process RSS and five seconds of vmstat. It reads no command arguments, environment variables, application payloads or remote services and uploads nothing. The Pi itself has not yet been qualified.

### Native Gmail transport (explicit operations only)

`wsp mail-fetch ACCOUNT search 24-Dec-2026 < CREDENTIAL_FILE` returns bounded UIDs and UIDVALIDITY. `wsp mail-fetch ACCOUNT fetch UIDVALIDITY UID < CREDENTIAL_FILE` retrieves up to 2 MiB into memory; no partial output on a failed network fetch, never mutates unread state, refuses changed UIDVALIDITY or reconnect after read-only EXAMINE, checks exact tagged read-only response and returned UID/literal length. Unrecognized FETCH layout fails closed. Caller checks process exit and message authenticity; native real Gmail behavior has not been qualified. Do not store mail on SD card unnecessarily, publish it, or confuse the mock fixture with live operation.

`wsp mail-send --send FROM ONE_RECIPIENT SUBJECT JOB_HEX_ID TEXTFILE [HTMLFILE|-] [VERIFIED_JPEG] < CREDENTIAL_FILE` explicitly submits a single-recipient bounded UTF-8 text body (64 KiB), optional trusted generated HTML alternative (64 KiB), and optional caller-verified JPEG (1 MiB) through libcurl MIME with TLS. No raw arbitrary headers, no shell interpolation, no FIFO/symlink file inputs; no automatic sends. SMTP 250 indicates server acceptance only, not recipient delivery. Stable caller job Message-ID supports reconciliation, not exactly-once SMTP. Exit 5 is accepted but receipt output failed; exit 4 means acceptance not confirmed. Do not blindly retry either. Sender/recipient/subject are local process arguments; keep them out of tool audit logs. Source-specific authenticity, address ownership, per-job idempotency/receipt reconciliation and live Gmail credential checks are separate qualification gates. Test mode only targets a synthetic loopback TLS endpoint.

Heartbeat publication is separate: [heartbeat/README.md](heartbeat/README.md). It refuses public repositories and uses bounded counters only, never mail or raw logs.
Read-only independent snapshot monitor: `wsp heartbeat-monitor` (5/10-minute slots, separate read-only token, bounded GitHub history, no live activation). See heartbeat/README.md.

### Optional bounded PDF preview

`wsp pdf-preview FILE [PAGE_LIMIT] [BYTE_LIMIT]` extracts only the first 1–20 pages (default 3) with Poppler, limits input to 512 MiB, child virtual memory to 384 MiB, output to 1–256 KiB and enforces separate metadata/extraction timeouts. The source is opened once and pinned through both reads; observed metadata changes and control bytes are rejected. CR/LF pathnames are refused. The original remains untouched. Exit 1 means no extractable text in the inspected pages, not a determination that the entire document is scanned; exit 2 means refusal/error. Temporary files prefer RAM-backed storage and are cleaned. No partial text on extractor failure, no upload, no OCR or compression. These limits are not a sandbox for malicious PDFs. Provide a regular local file in a trusted directory; no guarantee against hostile concurrent filesystem manipulation.

The runtime optional Debian package is `poppler-utils`; `ghostscript` is needed only to generate synthetic test fixtures. The normal bootstrap does not install either. CI requires both and fails if PDF tests are skipped. Only run on authorized local files; no real documents in fixtures.

### Native read-only mail intake and importance classifier

`wsp mail-fetch ACCOUNT metadata UIDVALIDITY UID` reads a strict server INTERNALDATE response; `wsp mail-fetch ACCOUNT read UIDVALIDITY UID` returns one JSON metadata line, then exact message bytes, using one read-only authenticated connection. Credentials still enter via stdin only. `wsp mail-intake --mailbox-id LOCAL_ALIAS --framed` parses exact bounded frames, outputs a digest candidate even if MIME body normalization fails, and labels sender unverified. The metadata is mailbox INTERNALDATE, not claimed RFC5322 Date, and does not prove sender authenticity. Imported messages can carry other INTERNALDATE values. No live Gmail check, dispatch, attachment transfer or calendar writes. The CLI rejects unfamiliar response layouts and truncated frames.

`wsp classify` reads one normalized `{"messages":[...]}` envelope on stdin and validates private JSON rules (duplicate keys and unsafe file permissions rejected) in a short-lived standard-library wrapper before native jq evaluation (existing `rules.json`); it gives important/routine/bulk plus explicit reason, preserving healthcare allowlist override and direct/action/provider importance signals. `wsp digest` shares ranking logic. These classifications are explainable heuristics, not guaranteed relevance or verified provenance; they never authorize external action. No messages or rules are committed. Use the classifier after extracting `message` objects from intake results; sender unverified labels and structured authentication status are retained. Mailbox-local immutable IDs are preserved; identical raw bytes can be deduplicated across aliases via a local SHA-256 fingerprint, never just a matching subject or Message-ID. Do not publish raw fingerprints or source IDs. General importance ranking is advisory, separate from the user's strict scheduled briefing scope. Sign-in/security notices, parcels and other non-care mail need an independent briefing eligibility gate; the general classifier does not apply it.
 
### Optional pthread pool library

See [pool/README.md](pool/README.md). A bounded static C library using pthreads with fixed worker/queue budgets, blocking/non-blocking submit, stats, dynamic active-worker limit, asynchronous completion callback and explicit close/drain/join. No automatic resource governor or forced thread interruption. No always-running service, no automatic retries, no requirement to use threads for small standalone tools.

C17 remains the compatibility default. The explicit `make check-c23` rebuilds and tests the same source in C23 mode; CI exercises both modes on Debian 13 AMD64/ARM64. GCC 14.2 accepts `-std=c23` but advertises the provisional `__STDC_VERSION__=202000L`, so this is a compatibility test, not a claim that all C23 features/libraries are supported. No newer compiler is installed by the bootstrap; no C23-only dependency is required. See [GCC C standards support](https://gcc.gnu.org/projects/c-status.html). The pthread pool also has an explicit opt-in `make -C pool tsan` race-detector test; sanitizer runtimes need suitable host support.

### Strict brief eligibility (offline candidates, not dispatch)

`wsp brief-scope` accepts the same normalized message envelope but uses a separate private `$XDG_CONFIG_HOME/wandering-sparrow/scope.json` (default `~/.config`). Configure exact sender addresses and explicit subject prefixes per source; no config is generated automatically. Illustrative **synthetic** configuration, owned by the invoking user and mode 0600:

```json
{"sources":[{"sender":"notice@clinic.example.invalid","care_subject_prefixes":["Appointment","New result","New message"],"exclude_subject_prefixes":["Sign-in","Security alert"]}]}
```

All distinct matched care candidates are retained regardless of bulk/importance, including automated notices. Exact byte-identical copies retain all source IDs. Unrecognized subjects from configured senders and overlapping inclusion/exclusion rules produce an explicit `needs_review` list rather than silent omission; other senders are counted as excluded, with no subject or preview in excluded records. Prefix rules are ASCII case-insensitive and must be qualified against source-specific notice formats. The caller supplies the time-bounded normalized intake; this is not an authentication mechanism, calendar or parcel resolver, or a guarantee of complete provider discovery. All candidates remain unverified. A separate verified upstream caller must resolve ambiguity, determine actual eligibility and render the strict brief; no automatic send. Do not store real source addresses/rules or output in the repository.

### Native visual delta (optional CPU baseline)

`wsp frame-diff BEFORE.ppm AFTER.ppm [CHANNEL_THRESHOLD]` compares two already-captured regular P6 RGB 8-bit images, up to 64 MiB per input and 8192 pixels per dimension. It reads two rows at a time, skips byte-identical rows with portable libc memcmp, reports exact changed pixel count (any channel difference above threshold), bounding rectangle and up to 256 changed 64x64 tiles; larger tile sets explicitly report incomplete listing. No capture, OCR, UI input, GPU or neural engine, AI, or persistent files. Refuses symlinks, mismatched dimensions, malformed or oversized headers, incorrect size and detected concurrent source changes. Source files must be trusted and stable; metadata checks do not prove protection from every concurrent writer. This is a baseline for future measured vectorized/accelerated paths, not a claim of hardware acceleration. Debian CI only; no Mac, Pi or live screen qualification.

### Offline morning-brief preview (no send)

`wsp brief-preview` combines the scope filter with strict formatting and checks coverage against a caller-supplied manifest. Its stdin JSON must contain `window: {"start": UTC_EPOCH, "end": UTC_EPOCH}` (half-open, no longer than 24 hours), `expected_ids` (unique identities from an independently obtained listing), `messages` (normalized intake records), `date`, `greeting`, two-line `signature`, and `records` (normalized weather/task rows, or empty array). The private scope config is the same as `brief-scope`. All input messages must be inside the window, every expected identity must be accounted for, and ambiguous configured notices block the entire preview. Exact copies are grouped; distinct notices are represented individually by their unverified subjects, without fetching links or exposing body text. An overlong brief fails rather than removing records. Only weather/task rows may be supplied separately; no caller-injected healthcare, parcel or calendar assertions.

The result wraps the strict formatter in `authorization: offline_preview_only` with explicit deduplicated group and original source-ID coverage counts. The caller-supplied display date is not a verified calendar or freshness assertion. Failed previews emit only fixed, non-sensitive failure categories. It is not an SMTP payload or authorization to send. This validates the supplied manifest, not its completeness against a live provider. No real account, sender trust, parcel verification, calendar, delivery receipt, or scheduler qualification.

`wsp brief-ledger` is an alternative offline input contract for “since yesterday” interpreted as the previous America/Denver calendar day's midnight through a supplied fixed UTC cutoff. It uses the system IANA timezone data (including DST), not rolling 24 hours. Its private `ledger.json` contains `sources` (same as scope) and a fixed `mailboxes` array of opaque, unique local aliases. Input: `end` (UTC epoch), `enumerations` (one row per configured mailbox), normalized `messages`, and the same `date`, `greeting`, `signature`, and `records` as preview. Each enumeration row must contain `mailbox`, `search_since` (ISO date, one calendar day before the window start expressed in UTC; convert to DD-Mon-YYYY for native IMAP SEARCH), integer `search_started_epoch` and `search_completed_epoch` (caller-observed, cutoff <= start <= completion), `complete: true`, `uidvalidity`, independently listed `uids`, and `metadata` (one native metadata record containing `uidvalidity`, `uid`, `received_epoch` for every UID). The UID list must originate from a successful independent read-only search, not decoded messages. The earlier date is a coarse superset because IMAP SINCE ignores time and zone; exact INTERNALDATE determines membership. Any missing mailbox, failed search, changed generation, missing/ambiguous metadata, inconsistent normalized receipt or missing in-window message blocks the entire preview. Total candidate cap 512, including out-of-window candidates; overflow fails closed. This is an offline validator of *supplied* evidence, not a live enumeration orchestrator, provider-completeness proof or permission to send. The original `brief-preview` rolling-window limit remains unchanged.

`wsp brief-collect` is the explicit read-only collection bridge for the optional calendar-day ledger. **No live Gmail qualification, activation or dispatch.** On a separately authorized host, configure the same private `ledger.json` as `brief-ledger` plus a separate private `accounts.json` object keyed by exactly those mailbox aliases; each value has `account` (Gmail login) and `password_file` (absolute path to an owned 0400/0600 regular app-password file). The config itself must be an owned 0400/0600 regular file; symlink final paths are refused. Credentials are preflighted for all aliases, sent to native read-only mail-fetch through stdin only (account address is a process argument). No credential or real account example belongs in Git. Run only when authorized to read the configured mailboxes. Supply stdin JSON with fixed UTC epoch `end`, `date`, `greeting`, `signature`, and existing weather/task `records`. No recipient field, no sends, no calendar, no file storage.

The collector uses the native read-only UID SEARCH for every configured Gmail INBOX before fetching metadata, then exact server INTERNALDATE per UID before requesting in-window bodies. Reconcile frame generation/UID/receipt with the earlier metadata and normalize using the existing bounded MIME adapter. Re-enumerate the same coarse search in every mailbox after processing; a changed generation or candidate set aborts the entire batch. Validate source rules and briefing fields before opening credentials or mailbox connections. The native transport currently selects INBOX only: archived or filtered notices outside INBOX are not searched, and iCloud or other providers are not supported. Account-wide coverage requires separately qualified folder discovery and search. Cross-mailbox observations are not an atomic server snapshot: mail can arrive while collection is running and the provider could omit data. Any missing/changed result, frame mismatch or invalid message header is incomplete, not empty. If only MIME body decoding fails, preserve the valid unverified subject and expose the explicit body_unavailable count in the private collection evidence; do not claim full decode. Candidate cap 512 combined, 2 MiB per message, 120-second native collection budget, ≤25 seconds per invocation; a large/slow inbox may hit the timeout instead of returning a partial result. Output is the private offline preview only, with a collection-evidence marker, not a provider-authentication or deliverability claim. It may include unverified subjects, and must not be published to a public repo or log. Two independently configured loopback TLS fixtures exercise the whole pipeline and failure cases; no real credentials or live data used.
