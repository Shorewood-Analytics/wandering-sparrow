# Delivery email candidate processing

This is a deterministic offline stage, not a live mailbox reader or dispatch service.
The existing C/libcurl transport remains loopback-only pending qualification of production IMAPS. 
Python's standard-library email parser and HTMLParser handle nested MIME, transfer encodings, and HTML text without introducing a new native parser or external Python package. jq extracts the narrow observed FedEx layout. No arbitrary HTML execution, downloads, credentials, local attachment writes or outbound email. Candidate data is private and must never be committed or included in heartbeat logs.

    python3 normalize-mail.py < synthetic.eml | jq -ce --arg message_local_date 2026-12-24 -f fedex-candidate.jq

Runtime input: destination-local date, obtained independently from trusted message/recipient metadata. Output dates and local times are **not** UTC; the caller must resolve the destination timezone before display. A carrier identity and delivery window are not independently authenticated by this program. Trusted receiving-server authentication and current carrier status remain separate steps. A partial shipment does not establish a whole-shipment estimate. A photo candidate is not proof until its origin and content are verified. Do not fetch remote HTML images. Limits: 2 MiB raw message, 512 KiB text, 64 MIME parts; reject malformed/ambiguous bodies (including repeated text alternatives), oversize input, and inconsistent tracking/date/time data. The original C mock transport's 64 KiB limit is not lifted blindly. Production IMAP must use bounded part selection or a qualified bounded whole-message path and maintain read-only semantics.

Run `make test` from the repository root. All fixtures are invented; no actual email or private identifier is present. Calendar integration is intentionally excluded from this release.
