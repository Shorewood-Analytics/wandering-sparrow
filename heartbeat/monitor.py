#!/usr/bin/env python3
"""One-shot read-only private GitHub heartbeat snapshot; no local state or sends."""
import base64
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time

SHA = re.compile(r"[0-9a-f]{40}")
NAME = re.compile(r"[A-Za-z0-9_.-]{1,100}")
TOKEN = re.compile(rb"github_pat_[A-Za-z0-9_]{9,245}")
MAX_RESPONSE = 1024 * 1024
MAX_EPOCH = 253402300799
GRACE = 60

class Invalid(ValueError):
    pass

def pairs(items):
    d = {}
    for k, v in items:
        if k in d:
            raise Invalid("duplicate_json")
        d[k] = v
    return d

def reject_constant(_):
    raise Invalid("invalid_json")

def parse(raw):
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=reject_constant)

def token_file(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        s = os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_uid != os.getuid() or stat.S_IMODE(s.st_mode) not in (0o400, 0o600) or s.st_size > 256:
            raise Invalid("unsafe_token")
        key = f.read(257)
    if key.endswith(b"\n"):
        key = key[:-1]
    if not TOKEN.fullmatch(key):
        raise Invalid("invalid_token")
    return key

def transport(key):
    deadline = time.monotonic() + 45
    def get(url):
        remaining = min(5, deadline - time.monotonic())
        if remaining < 0.2:
            raise Invalid("monitor_timeout")
        cmd = ["curl", "-q", "--config", "-", "--silent", "--show-error",
               "--proto", "=https", "--noproxy", "*", "--connect-timeout", "3",
               "--max-time", str(remaining), "--max-filesize", str(MAX_RESPONSE),
               "--header", "Accept: application/vnd.github+json", "--header",
               "X-GitHub-Api-Version: 2026-03-10", "--header", "User-Agent: wandering-sparrow-monitor/1",
               "--write-out", "\n%{http_code}\n%header{link}", url]
        proc = subprocess.run(cmd, input=b'header = "Authorization: Bearer ' + key + b'"\n',
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=remaining + 1)
        if proc.returncode or len(proc.stdout) > MAX_RESPONSE + 16384:
            raise Invalid("api_transport")
        chunks = proc.stdout.rsplit(b"\n", 2)
        if len(chunks) != 3 or chunks[1] != b"200" or len(chunks[0]) > MAX_RESPONSE:
            raise Invalid("api_response")
        return parse(chunks[0]), chunks[2]
    return get

def valid_sha(s):
    return isinstance(s, str) and SHA.fullmatch(s)

def slot_record(raw, slot):
    if not isinstance(raw, dict) or raw.keys() != {"slot", "status", "ok", "failed"}:
        raise Invalid("heartbeat_schema")
    if type(raw["slot"]) is not int or raw["slot"] != slot or raw["status"] not in ("OK", "DEGRADED", "FAIL") or any(type(raw[k]) is not int or not 0 <= raw[k] <= 999999 for k in ("ok", "failed")):
        raise Invalid("heartbeat_schema")
    return raw

def monitor(owner, repo, branch, cadence, slots, clock, get):
    if any(not isinstance(s, str) or not NAME.fullmatch(s) or s in (".", "..") for s in (owner, repo, branch)):
        raise Invalid("target")
    if cadence not in (5, 10) or not 1 <= slots <= 12:
        raise Invalid("window")
    step = cadence * 60
    api = f"https://api.github.com/repos/{owner}/{repo}"
    meta, links = get(api)
    if links or not isinstance(meta, dict) or meta.get("private") is not True or not isinstance(meta.get("full_name"), str) or meta["full_name"].casefold() != f"{owner}/{repo}".casefold():
        raise Invalid("repository")
    ref, links = get(api + "/branches/" + branch)
    if links or not isinstance(ref, dict) or ref.get("name") != branch or not isinstance(ref.get("commit"), dict) or not valid_sha(ref["commit"].get("sha")):
        raise Invalid("branch")
    head = ref["commit"]["sha"]
    # Capture the observation when the pinned branch is actually obtained,
    # not before possibly slow repository/branch calls.
    now = clock()
    if type(now) is not int or not 86400 <= now <= MAX_EPOCH:
        raise Invalid("window")
    # A publisher may run at any point within its slot, so only complete
    # slots whose end plus grace has elapsed are required.
    newest = ((now - GRACE) // step - 1) * step
    oldest = newest - (slots - 1) * step
    limit = slots + 3
    history, links = get(api + f"/commits?sha={head}&path=heartbeat.json&per_page={limit}")
    if not isinstance(history, list) or len(history) > limit:
        raise Invalid("history")
    seen, records = set(), {}
    previous = None
    crossed = False
    for item in history:
        if not isinstance(item, dict) or not valid_sha(item.get("sha")) or item["sha"] in seen or not isinstance(item.get("commit"), dict):
            raise Invalid("commit_identity")
        sha = item["sha"]
        seen.add(sha)
        message = item["commit"].get("message")
        m = re.fullmatch(r"heartbeat (0|[1-9][0-9]{0,11})", message) if isinstance(message, str) else None
        if not m:
            raise Invalid("commit_message")
        slot = int(m.group(1))
        if slot > now // step * step or slot % step or (previous is not None and slot >= previous):
            raise Invalid("commit_slot")
        previous = slot
        # Validate every returned row's shape/order. Fetch only this window
        # and the first older boundary, so API usage is bounded.
        if crossed:
            continue
        blob, blob_links = get(api + f"/contents/heartbeat.json?ref={sha}")
        if blob_links or not isinstance(blob, dict) or blob.get("type") != "file" or blob.get("path") != "heartbeat.json" or blob.get("encoding") != "base64" or not valid_sha(blob.get("sha")) or not isinstance(blob.get("content"), str) or len(blob["content"]) > 1024:
            raise Invalid("blob")
        raw = base64.b64decode(blob["content"].replace("\n", ""), validate=True)
        if len(raw) > 512 or type(blob.get("size")) is not int or blob["size"] != len(raw):
            raise Invalid("blob_size")
        git_hash = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
        if git_hash != blob["sha"]:
            raise Invalid("blob_hash")
        record = slot_record(parse(raw), slot)
        if slot < oldest:
            crossed = True
        elif slot <= newest:
            records[slot] = record
    missing = [s for s in range(oldest, newest + step, step) if s not in records]
    # A next page without a validated older boundary cannot justify a
    # complete gap report. Even a full page with no link is ambiguous.
    if not crossed and (links or len(history) == limit):
        raise Invalid("history_incomplete")
    failure = [{"slot":s,"status":r["status"],"failed":r["failed"]} for s,r in sorted(records.items()) if r["status"] != "OK" or r["failed"]]
    return {"observation":"github_snapshot_not_arrival_proof","observed_epoch":now,"head":head,
            "cadence_minutes":cadence,"first_slot":oldest,"last_slot":newest,"expected":slots,
            "seen":len(records),"missing_slots":missing,"reported_failures":failure,
            "status":"FAIL" if missing or failure else "OK"}

def main():
    try:
        if len(sys.argv) != 7:
            raise Invalid("usage")
        owner, repo, branch, cadence, slots, path = sys.argv[1:]
        if cadence not in ("5","10") or not re.fullmatch(r"(?:[1-9]|1[0-2])", slots):
            raise Invalid("usage")
        result = monitor(owner, repo, branch, int(cadence), int(slots), lambda: int(time.time()), transport(token_file(path)))
        print(json.dumps(result, separators=(",",":")), flush=True)
        return 0 if result["status"] == "OK" else 1
    except (Invalid, ValueError, OSError, subprocess.TimeoutExpired, RecursionError, OverflowError):
        print("heartbeat observation unavailable or inconsistent; no status emitted", file=sys.stderr)
        return 2

if __name__ == "__main__":
    sys.exit(main())
