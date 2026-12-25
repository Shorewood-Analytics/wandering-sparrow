#!/usr/bin/env python3
"""Render a reconciled offline ledger as a private MIME preview. Never send."""
import hashlib
import importlib.util
import json
import os
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("wsp_rules", HERE / "run-rules.py")
ruleslib = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ruleslib)

def address(value):
    # Deliberately narrow: no display names, lists, quoted local parts or IDN.
    if len(value) > 254 or value.count("@") != 1:
        raise ValueError("address")
    local, domain = value.split("@")
    if not 1 <= len(local) <= 64 or not re.fullmatch(
            r"[A-Za-z0-9_+-]+(?:\.[A-Za-z0-9_+-]+)*", local):
        raise ValueError("address")
    labels = domain.split(".")
    if len(labels) < 2 or any(not re.fullmatch(
            r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", s)
            for s in labels):
        raise ValueError("address")
    return value

def headers(sender, recipient, subject):
    address(sender)
    address(recipient)
    if not 1 <= len(subject) <= 68 or subject != subject.strip() or "=?" in subject or not re.fullmatch(
            r"[ -~]+", subject):
        raise ValueError("subject")
    return sender, recipient, "[Preview] " + subject

def render(result, sender, recipient, subject):
    """Only called with the result of the in-process reconciled ledger."""
    sender, recipient, title = headers(sender, recipient, subject)
    if result["authorization"] != "offline_preview_only":
        raise ValueError("authorization")
    if result.get("collection", {}).get("body_unavailable", 0):
        raise ValueError("body unavailable")
    b = result["brief"]
    if b == {"action": "noop"}:
        return None
    if b["action"] != "render" or not (0 < b["characters"] <= 550 and 0 < b["words"] <= 75):
        raise ValueError("brief")
    cutoff = result["enumeration"]["window"]["end"]
    stamp = datetime.fromtimestamp(cutoff, timezone.utc)
    # Hash canonical fields, not raw messages. Stable for the same artifact;
    # this is a message identity, NOT a delivery or idempotency guarantee.
    key = json.dumps([sender, recipient, title, cutoff, b["plain"], b["html"]],
                     ensure_ascii=False, separators=(",", ":")).encode()
    digest = hashlib.sha256(key).hexdigest()
    msg = EmailMessage(policy=policy.SMTP)
    msg["From"], msg["To"], msg["Subject"] = sender, recipient, title
    msg["Date"] = format_datetime(stamp)
    msg["Message-ID"] = f"<{digest}@wandering-sparrow.invalid>"
    msg["X-WSP-Preview"] = "offline-only"
    msg.set_content(b["plain"], charset="utf-8", cte="base64")
    msg.add_alternative(b["html"], subtype="html", charset="utf-8", cte="base64")
    # Base64 parts cannot collide with a hyphen-prefixed boundary.
    msg.set_boundary("wsp-" + digest[:48])
    output = msg.as_bytes()
    if len(output) > 65536:
        raise ValueError("MIME output cap")
    return output

def main():
    try:
        if len(sys.argv) != 5:
            raise ValueError("usage")
        _, config, sender, recipient, subject = sys.argv
        headers(sender, recipient, subject)
        raw = sys.stdin.buffer.read(ruleslib.MAX_INPUT + 1)
        if len(raw) > ruleslib.MAX_INPUT:
            raise ValueError("input cap")
        rules = ruleslib.config(config, "ledger")
        result = ruleslib.parse(ruleslib.ledger_preview(HERE, rules, ruleslib.parse(raw)))
        output = render(result, sender, recipient, subject)
        if output is None:
            print("brief message: no-op; no artifact", file=sys.stderr)
            return 3
        remaining = memoryview(output)
        while remaining:
            n = os.write(sys.stdout.fileno(), remaining)
            if n <= 0:
                raise OSError("output write failed")
            remaining = remaining[n:]
        return 0
    except (ValueError, OSError, UnicodeError, RecursionError, KeyError,
            TypeError, OverflowError, subprocess.TimeoutExpired):
        print("brief message rejected; no complete artifact", file=sys.stderr)
        return 2

if __name__ == "__main__":
    sys.exit(main())
