#!/usr/bin/env python3
"""Validate one private rules/config envelope before handing it to native jq.
No network, logging of private data, duplicate JSON keys or credentials in argv.
"""
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

MAX_CONFIG = 256 * 1024
MAX_INPUT = 4 * 1024 * 1024

def write_output(output):
    remaining = memoryview(output)
    while remaining:
        n = os.write(sys.stdout.fileno(), remaining)
        if n <= 0:
            raise OSError("output write failed")
        remaining = remaining[n:]

def pairs(items):
    result = {}
    for k,v in items:
        if k in result:
            raise ValueError("duplicate JSON key")
        result[k]=v
    return result

def reject_constant(_):
    raise ValueError("invalid JSON constant")

def parse(raw):
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=reject_constant)

def config(path,mode):
    fd=os.open(path,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_size>MAX_CONFIG:
            raise ValueError("unsafe private rules file")
        data=f.read(MAX_CONFIG+1)
    if len(data)>MAX_CONFIG: raise ValueError("oversized rules")
    rules=parse(data)
    if not isinstance(rules,dict) or set(rules)!=({"sources","mailboxes"} if mode=="ledger" else {"sources"} if mode in ("scope","preview") else {"healthcare","priority"}):
        raise ValueError("rules schema")
    return rules

def evaluate(directory,program,env):
    payload=json.dumps(env,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
    if len(payload)>MAX_INPUT+MAX_CONFIG: raise ValueError("normalized input limit")
    proc=subprocess.run(["jq","-sce","-L",str(directory),"-f",str(directory/program)],
                        input=payload,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=15)
    if proc.returncode!=0: raise ValueError("rule evaluation")
    return proc.stdout

class PreviewRejected(ValueError):
    """Fixed, non-sensitive failure category for unattended diagnostics."""

def preview(directory,rules,env,max_seconds=86400):
    """An explicit, offline batch reconciliation, not a provider completeness proof."""
    if not isinstance(env,dict) or set(env)!={"window","expected_ids","messages","date","greeting","signature","records"}:
        raise PreviewRejected("preview_schema")
    w=env["window"]
    if not isinstance(w,dict) or set(w)!={"start","end"} or any(type(x) is not int for x in w.values()):
        raise PreviewRejected("window_schema")
    start,end=w["start"],w["end"]
    if not (0<=start<end<=253402300800 and end-start<=max_seconds):
        raise PreviewRejected("window_bounds")
    expected=env["expected_ids"]
    messages=env["messages"]
    if not isinstance(expected,list) or len(expected)>512 or any(not isinstance(x,str) or not 1<=len(x)<=256 for x in expected) or len(set(expected))!=len(expected):
        raise PreviewRejected("manifest_schema")
    if not isinstance(messages,list) or len(messages)>512 or any(not isinstance(x,dict) or not isinstance(x.get("id"),str) or type(x.get("epoch")) is not int or not start<=x["epoch"]<end for x in messages):
        raise PreviewRejected("message_window")
    if any(m.get("sender_authentication")!="not_verified" or not isinstance(m.get("subject"),str) or not m["subject"].startswith("[Unverified] ") for m in messages):
        raise PreviewRejected("unverified_intake_marker_missing")
    if set(expected)!={m["id"] for m in messages}:
        raise PreviewRejected("manifest_mismatch")
    try:
        result=parse(evaluate(directory,"scope.jq",{"messages":messages,"rules":rules}))
    except ValueError as exc:
        raise PreviewRejected("scope_rejected") from exc
    categories=("care_candidates","needs_review","excluded")
    seen=[i for cat in categories for row in result[cat] for i in row["source_ids"]]
    if len(seen)!=len(set(seen)) or set(seen)!=set(expected):
        raise PreviewRejected("coverage_mismatch")
    if result["needs_review"]:
        raise PreviewRejected("unresolved_source_notices")
    records=env["records"]
    # No caller-injected healthcare, parcel or calendar assertions; these
    # paths require independent qualification. Weather/task rows are supplied.
    if not isinstance(records,list) or len(records)>64 or any(not isinstance(x,dict) or set(x)!={"kind","text","url"} or x["kind"] not in ("weather","task") for x in records):
        raise PreviewRejected("unsupported_preview_section")
    records=list(records)  # do not mutate caller-owned input on repeated previews
    for row in result["care_candidates"]:
        if row["sender_authentication"]!="not_verified" or not row["subject"].startswith("[Unverified] "):
            raise PreviewRejected("unverified_subject_marker_missing")
        # Subject only; no private message body, inferred action or invented link.
        records.append({"kind":"healthcare","text":row["subject"],"url":None})
    if len(records)>64:
        raise PreviewRejected("too_many_required_records")
    body={k:env[k] for k in ("date","greeting","signature")}
    body["records"]=records
    try:
        brief=parse(evaluate(directory,"compose.jq",body))
    except ValueError as exc:
        raise PreviewRejected("render_rejected") from exc
    return (json.dumps({"authorization":"offline_preview_only","coverage":{"expected":len(expected),"accounted":len(seen),"care_groups":len(result["care_candidates"]),"excluded_groups":len(result["excluded"]),"care_source_ids":sum(len(r["source_ids"]) for r in result["care_candidates"]),"excluded_source_ids":sum(len(r["source_ids"]) for r in result["excluded"])},"brief":brief},ensure_ascii=False,separators=(",",":"))+"\n").encode()

def ledger_window(end):
    # Native IMAP date parser supports years 1970–2099.
    if type(end) is not int or not 172800<=end<4102444800:
        raise PreviewRejected("ledger_cutoff")
    denver=ZoneInfo("America/Denver")
    yesterday=datetime.fromtimestamp(end,denver).date()-timedelta(days=1)
    start=int(datetime(yesterday.year,yesterday.month,yesterday.day,tzinfo=denver).timestamp())
    # IMAP SINCE compares the internal date, ignoring the time and zone.
    # One UTC calendar day earlier covers any offset of less than 24 hours.
    coarse_date=datetime.fromtimestamp(start,timezone.utc).date()-timedelta(days=1)
    if coarse_date.year<1970:
        raise PreviewRejected("ledger_cutoff")
    # A candidate earlier than the search day even under the largest
    # accepted INTERNALDATE offset contradicts the supplied enumeration.
    earliest_candidate=int(datetime(coarse_date.year,coarse_date.month,coarse_date.day,tzinfo=timezone.utc).timestamp())-(23*3600+59*60)
    latest_candidate=4102444800+(23*3600+59*60)-1
    return start,coarse_date,earliest_candidate,latest_candidate

def mailbox_roster(rules):
    aliases=rules["mailboxes"]
    if not isinstance(aliases,list) or not 1<=len(aliases)<=16 or any(not isinstance(a,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}",a) for a in aliases) or len(set(aliases))!=len(aliases):
        raise PreviewRejected("mailbox_roster")
    return aliases

def ledger_preview(directory,rules,env):
    """Previous local calendar day through caller cutoff; offline evidence only."""
    if not isinstance(env,dict) or set(env)!={"end","enumerations","messages","date","greeting","signature","records"}:
        raise PreviewRejected("ledger_schema")
    end=env["end"]
    start,coarse_date,earliest_candidate,latest_candidate=ledger_window(end)
    coarse=coarse_date.isoformat()
    aliases=mailbox_roster(rules)
    rows=env["enumerations"]
    if not isinstance(rows,list) or len(rows)!=len(aliases):
        raise PreviewRejected("mailbox_incomplete")
    def uid_ok(v):
        return type(v) is int and 1<=v<=2**32-1
    seen=set()
    expected={}
    count=0
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"mailbox","search_since","search_started_epoch","search_completed_epoch","complete","uidvalidity","uids","metadata"}:
            raise PreviewRejected("enumeration_schema")
        alias=row["mailbox"]
        if not isinstance(alias,str) or alias not in aliases or alias in seen or row["complete"] is not True or row["search_since"]!=coarse or not uid_ok(row["uidvalidity"]):
            raise PreviewRejected("enumeration_incomplete")
        if any(type(row[k]) is not int for k in ("search_started_epoch","search_completed_epoch")) or not end<=row["search_started_epoch"]<=row["search_completed_epoch"]<253402300800:
            raise PreviewRejected("enumeration_time")
        seen.add(alias)
        uids,metadata=row["uids"],row["metadata"]
        if not isinstance(uids,list) or len(uids)>512 or any(not uid_ok(u) for u in uids) or len(set(uids))!=len(uids) or not isinstance(metadata,list) or len(metadata)!=len(uids):
            raise PreviewRejected("uid_manifest")
        known=set(uids)
        count+=len(known)
        if count>512:
            raise PreviewRejected("enumeration_limit")
        for m in metadata:
            if not isinstance(m,dict) or set(m)!={"uidvalidity","uid","received_epoch"} or not uid_ok(m["uidvalidity"]) or m["uidvalidity"]!=row["uidvalidity"] or not uid_ok(m["uid"]) or m["uid"] not in known or type(m["received_epoch"]) is not int or not max(0,earliest_candidate)<=m["received_epoch"]<=latest_candidate:
                raise PreviewRejected("metadata_unresolved")
            known.remove(m["uid"])
            if start<=m["received_epoch"]<end:
                identity=hashlib.sha256(f'{alias}:{m["uidvalidity"]}:{m["uid"]}'.encode()).hexdigest()
                expected[identity]=m["received_epoch"]
        if known:
            raise PreviewRejected("metadata_unresolved")
    messages=env["messages"]
    if not isinstance(messages,list) or len(messages)!=len(expected) or any(not isinstance(m,dict) or not isinstance(m.get("id"),str) or m["id"] not in expected or type(m.get("epoch")) is not int or m["epoch"]!=expected[m["id"]] for m in messages):
        raise PreviewRejected("ledger_message_mismatch")
    payload={k:env[k] for k in ("messages","date","greeting","signature","records")}
    payload.update(window={"start":start,"end":end},expected_ids=list(expected))
    out=parse(preview(directory,{"sources":rules["sources"]},payload,max_seconds=49*3600))
    out["enumeration"]={"evidence":"caller_supplied_not_provider_verified","window":payload["window"],"search_since":coarse,"mailboxes":len(seen),"candidate_uids":count,"in_window":len(expected),"outside_window":count-len(expected)}
    return (json.dumps(out,ensure_ascii=False,separators=(",",":"))+"\n").encode()


def main():
    if len(sys.argv)!=3 or sys.argv[1] not in ("digest","classify","scope","preview","ledger"):
        return 2
    try:
        mode=sys.argv[1]
        rules=config(sys.argv[2],mode)
        raw=sys.stdin.buffer.read(MAX_INPUT+1)
        if len(raw)>MAX_INPUT: raise ValueError("input limit")
        env=parse(raw)
        directory=Path(__file__).resolve().parent
        if mode=="preview":
            output=preview(directory,rules,env)
        elif mode=="ledger":
            output=ledger_preview(directory,rules,env)
        else:
            if not isinstance(env,dict) or set(env)!={"messages"}:
                raise ValueError("input schema")
            env["rules"]=rules
            program={"digest":"digest-rank.jq","classify":"classify-rank.jq","scope":"scope.jq"}[mode]
            output=evaluate(directory,program,env)
        sys.stdout.buffer.write(output);sys.stdout.buffer.flush()
    except PreviewRejected as exc:
        print(f"mail preview rejected: {exc}; no result emitted",file=sys.stderr)
        return 2
    except (ValueError,OSError,UnicodeError,RecursionError,KeyError,OverflowError,subprocess.TimeoutExpired):
        print("mail rules/input rejected; no result emitted",file=sys.stderr)
        return 2
    return 0

if __name__=="__main__":
    sys.exit(main())
