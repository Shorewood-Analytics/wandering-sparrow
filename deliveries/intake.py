#!/usr/bin/env python3
"""Offline normalized mailbox envelope. No network, no trust assertion, no dispatch.
Metadata must come from the receiving mailbox, not untrusted Date/Message-ID headers.
"""
import argparse
import hashlib
import json
import re
import sys
import unicodedata
from email.parser import BytesParser
from email.policy import default
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path

spec = spec_from_file_location("wsp_normalize", Path(__file__).with_name("normalize-mail.py"))
mime = module_from_spec(spec)
spec.loader.exec_module(mime)
MAX = mime.MAX_MESSAGE
ADDR = re.compile(r"^[A-Za-z0-9._+%-]+@[A-Za-z0-9.-]+$")
ALIAS = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def clean(text, limit):
    # No terminal controls or invisible bidi formatting in a digest record.
    text = "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Cs") else c for c in text)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit-1] + "…"


def normalize_envelope(raw, alias, uidvalidity, uid, epoch, important=False, direct=False):
    if not raw or len(raw) > MAX:
        raise ValueError("message size")
    if not ALIAS.fullmatch(alias) or not 1 <= uidvalidity <= 2**32-1 or not 1 <= uid <= 2**32-1:
        raise ValueError("mailbox identity")
    if not 0 <= epoch <= 253402300799:
        raise ValueError("provider receipt time")
    msg = BytesParser(policy=default).parsebytes(raw, headersonly=True)
    if msg.defects or len(msg.get_all("From", [])) != 1 or len(msg.get_all("Subject", [])) != 1:
        raise ValueError("ambiguous message headers")
    sender = msg["From"]
    subject = msg["Subject"]
    if sender.defects or subject.defects or len(sender.addresses) != 1:
        raise ValueError("ambiguous sender")
    address = sender.addresses[0].addr_spec
    if not ADDR.fullmatch(address) or len(address) > 254:
        raise ValueError("invalid sender")
    # Header-based bulk signals are only candidate ranking hints, not trust.
    bulk = bool(msg.get_all("List-Id")) or any(str(x).casefold().strip() in
        ("bulk", "list", "junk") for x in msg.get_all("Precedence", []))
    body = None
    try:
        body = mime.normalize(raw)
    except (ValueError, LookupError, UnicodeError, OSError, RecursionError):
        pass  # preserve a visible subject-only candidate rather than omitting the notice
    preview = clean(body["text"], 975) if body is not None else "Body unavailable; inspect source message"
    record = {"id": hashlib.sha256(f"{alias}:{uidvalidity}:{uid}".encode()).hexdigest(),
        "epoch": epoch, "copy_fingerprint": hashlib.sha256(raw).hexdigest(), "sender_authentication":"not_verified", "sender": address, "subject": "[Unverified] " + clean(str(subject), 386),
        "preview": "Sender unverified. " + preview, "bulk": bulk,
        "important": bool(important), "direct": bool(direct)}
    return {"message": record, "delivery_input": body,
        "body_state": "decoded" if body is not None else "unavailable",
        "sender_authentication": "not_verified",
        "identity_scope": "mailbox_uid"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mailbox-id", required=True, help="local opaque mailbox alias")
    parser.add_argument("--uidvalidity", type=int)
    parser.add_argument("--uid", type=int)
    parser.add_argument("--received-epoch", type=int, help="independent mailbox receipt time")
    parser.add_argument("--framed", action="store_true", help="read exact native mail-fetch read frame")
    parser.add_argument("--important", action="store_true", help="external provider label")
    parser.add_argument("--direct", action="store_true", help="external provider evidence")
    args = parser.parse_args()
    try:
        if args.framed:
            if any(x is not None for x in (args.uidvalidity,args.uid,args.received_epoch)):
                raise ValueError("ambiguous metadata")
            line = sys.stdin.buffer.readline(256)
            if not line.endswith(b"\n"):
                raise ValueError("missing frame")
            def no_duplicates(pairs):
                result = {}
                for k,v in pairs:
                    if k in result: raise ValueError("repeated metadata field")
                    result[k]=v
                return result
            metadata=json.loads(line,object_pairs_hook=no_duplicates)
            if not isinstance(metadata,dict) or set(metadata)!={"uidvalidity","uid","received_epoch","bytes"} or any(type(v) is not int for v in metadata.values()):
                raise ValueError("invalid frame metadata")
            n=metadata["bytes"]
            if not 1<=n<=MAX: raise ValueError("frame size")
            raw=sys.stdin.buffer.read(n+1)
            if len(raw)!=n: raise ValueError("incomplete or trailing frame")
            args.uidvalidity=metadata["uidvalidity"];args.uid=metadata["uid"];args.received_epoch=metadata["received_epoch"]
        else:
            if any(x is None for x in (args.uidvalidity,args.uid,args.received_epoch)):
                raise ValueError("required explicit provider metadata")
            raw=sys.stdin.buffer.read(MAX+1)
        result = normalize_envelope(raw, args.mailbox_id, args.uidvalidity,
                                    args.uid, args.received_epoch, args.important, args.direct)
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
        sys.stdout.flush()
    except (ValueError, UnicodeError, OSError, RecursionError):
        print("mail intake rejected input", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
