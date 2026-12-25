# Delivery email candidate processing

This is a deterministic offline stage, not a live mailbox reader or dispatch service.
The existing C/libcurl transport remains loopback-only pending qualification of production IMAPS. 
Python's standard-library email parser and HTMLParser handle nested MIME, transfer encodings, and HTML text without introducing a new native parser or external Python package. jq extracts the narrow observed FedEx layout. No arbitrary HTML execution, downloads, credentials, local attachment writes or outbound email. Candidate data is private and must never be committed or included in heartbeat logs.

    python3 normalize-mail.py < synthetic.eml | jq -ce --arg message_local_date 2026-12-24 -f fedex-candidate.jq

Runtime input: destination-local date, obtained independently from trusted message/recipient metadata. Output dates and local times are **not** UTC; the caller must resolve the destination timezone before display. A carrier identity and delivery window are not independently authenticated by this program. Trusted receiving-server authentication and current carrier status remain separate steps. A partial shipment does not establish a whole-shipment estimate. A photo candidate is not proof until its origin and content are verified. Do not fetch remote HTML images. Limits: 2 MiB raw message, 512 KiB text, 64 MIME parts; reject malformed/ambiguous bodies (including repeated text alternatives), oversize input, and inconsistent tracking/date/time data. The original C mock transport's 64 KiB limit is not lifted blindly. Production IMAP must use bounded part selection or a qualified bounded whole-message path and maintain read-only semantics.

Run `make test` from the repository root. All fixtures are invented; no actual email or private identifier is present. Calendar integration is intentionally excluded from this release.

## Unified candidate command

Use `wsp parcel-candidate 2026-12-24 < synthetic.eml` (the argument is the explicitly known message-local date, not an inferred time zone). This is one offline, bounded raw-MIME-to-JSON candidate pipeline using the native C sender/tracking filter, standard-library MIME decoder, and existing strict FedEx jq formatter. Exit 0 emits one candidate, 1 means no recognized sender/subject, 2 means incomplete or ambiguous input, with no partial stdout. FedEx strict body/subject mismatch fails; UPS/USPS status and ID may survive an unresolved ETA, but no conflicting time assertion is emitted. The UPS and USPS date/window forms are narrow synthetic layouts, not authenticated real-provider templates. The output separates email sender, shipment sender hint, tracking candidate, subject status hint, date-only, estimated window, single by-time deadline and claimed actual delivery time. Missing tracking remains null; never substitute an order reference. Amazon produces a notice-only candidate; DHL is not recognized because the sender/template is not qualified. Only FedEx JPEG attachment metadata is exposed and explicitly unverified; no raw body, link, image, attachment bytes, send, or calendar operation. Caller must independently obtain destination timezone, sender authentication, current carrier state and shipment association. Date/time is unverified and is not dispatch authorization. No actual mailbox or carrier network request is made.

The candidate tracking formats are deliberately narrower than provider-wide capabilities: [UPS Tracking Support](https://www.ups.com/us/en/support/tracking-support) documents multiple formats; our narrow UPS 1Z-format candidate is not a claim all UPS shipments use 1Z. [USPS Tracking Basics](https://faq.usps.com/s/article/USPS-Tracking-The-Basics) describes tracking and delivery notices, and its [Text Tracking FAQ](https://www.usps.com/sms-tracking/) differentiates delivery date/window and actual activity. Those sources do not establish the synthetic email grammar or sender identity. [DHL Express](https://www.dhl.com/discover/en-gb/ship-with-dhl/contact-us/get-in-touch) documents 10-digit waybills; this does not establish a trusted sender or permit guessing based on an arbitrary 10-digit number.

### Private collection (synthetic qualification only)

`printf '{"end":%s}\n' "$(date +%s)" | wsp parcel-collect [--all-mail]` (omit bracketed option for INBOX).
Uses the existing private ledger mailbox roster and accounts config, previous Denver
calendar day through the explicit epoch cutoff, native receipt metadata, bounded
raw frames, and final UID re-enumeration. No local database, persistence, scheduler,
carrier network query, calendar, or send. Output is private: it contains candidate
shipment identifiers and sender hints. Never redirect it into a public log or repository.
Only identical raw candidate messages are grouped; different messages (even with
the same tracking ID or conflicting status), partial notices and missing IDs stay
separate. Receipt is not a delivery timestamp or message-local date. Relative-only
dates remain unresolved; explicit email dates are unverified. Unsupported subjects and senders within the known carrier domains (FedEx, UPS,
USPS, Amazon, DHL) are not silently ignored. Unclassified messages
are counted by opaque source ID; exit 1 means classification incomplete with a
partial JSON report, exit 2 means collection failed with no report, exit 0 means
the configured batch was processed, **not** that every carrier notice was recognized
or that any delivery status is true. INBOX/All Mail scopes are not a complete account
history. Live Gmail/carrier behavior and credentials have not been qualified.

### Read-only shipment observation view

The collector also emits `shipment_views` indexed into its unchanged `groups`
array (zero-based indices, not chronology). Track candidates are grouped only by
carrier and candidate tracking ID, not established package identity. Separate
whole notices, partial notices, whole claimed scans, and untracked notices.
An explicit estimate is shown only as a **unique observed email estimate** when
all non-delivered whole notices have the same date/window/by-time tuple. Missing
or conflicting values yield an unresolved state. The actual scan remains a
separate email claim, not a current forecast. A delivered partial never proves
whole-shipment delivery. Neither receipt order nor the email Date establishes
carrier revision order; `current_forecast` is always null. An unclassified source
or a reused tracking ID can leave even this bounded view incomplete.

Official service boundary (checked 2026-12-24): [FedEx authorization](https://developer.fedex.com/api/en-na/catalog/authorization/docs.html) requires project OAuth credentials; its [Basic Integrated Visibility](https://developer.fedex.com/api/en-mf/catalog/track/v1/docs.html) provides tracking detail but not every shipment has an estimated delivery window. [Advanced Integrated Visibility pricing](https://developer.fedex.com/api/en-us/guides/pricing-guide.html) requires billing and charges by tracking number. [UPS onboarding](https://developer.ups.com/get-started?loc=en_EN) requires OAuth application credentials; [Track API](https://developer.ups.com/tag/Tracking?loc=en_US) and [Track Alert catalogue](https://developer.ups.com/catalog?loc=en_CA) document pull and push options. [USPS onboarding](https://developers.usps.com/getting-started) requires a business account and OAuth; [Tracking 3.2](https://developers.usps.com/trackingv3r2) and [Subscriptions 3.2](https://developers.usps.com/subscriptions-trackingv3r2) describe tracking and a listener URL with OAuth. None establishes credential-free recipient tracking or a one-minute end-to-end delivery guarantee. Do not automate public tracking pages or register billing/API credentials without separate authorization. [Gmail's IMAP OAuth scope](https://developers.google.com/workspace/gmail/imap/xoauth2-protocol) is full mail access; read-only client behavior is not a server-enforced app-password restriction. Gmail API [read-only scope](https://developers.google.com/workspace/gmail/api/auth/scopes) requires separate OAuth provisioning, not the existing app password. The present code does not connect to carrier APIs.
