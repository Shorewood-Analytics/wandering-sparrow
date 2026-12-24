#!/usr/bin/env python3
"""Validate one private rules/config envelope before handing it to native jq.
No network, logging of private data, duplicate JSON keys or credentials in argv.
"""
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

MAX_CONFIG = 256 * 1024
MAX_INPUT = 4 * 1024 * 1024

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
    if not isinstance(rules,dict) or set(rules)!=({"sources"} if mode in ("scope","preview") else {"healthcare","priority"}):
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

def preview(directory,rules,env):
    """An explicit, offline batch reconciliation, not a provider completeness proof."""
    if not isinstance(env,dict) or set(env)!={"window","expected_ids","messages","date","greeting","signature","records"}:
        raise PreviewRejected("preview_schema")
    w=env["window"]
    if not isinstance(w,dict) or set(w)!={"start","end"} or any(type(x) is not int for x in w.values()):
        raise PreviewRejected("window_schema")
    start,end=w["start"],w["end"]
    if not (0<=start<end<=253402300800 and end-start<=86400):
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
    for row in result["care_candidates"]:
        if row["sender_authentication"]!="not_verified" or not row["subject"].startswith("[Unverified] "):
            raise PreviewRejected("unverified_subject_marker_missing")
        # Subject only; no private message body, inferred action or invented link.
        records.append({"kind":"healthcare","text":row["subject"],"url":None})
    if len(records)>64:
        raise PreviewRejected("too_many_required_records")
    body={k:env[k] for k in ("date","greeting","signature","records")}
    try:
        brief=parse(evaluate(directory,"compose.jq",body))
    except ValueError as exc:
        raise PreviewRejected("render_rejected") from exc
    return (json.dumps({"authorization":"offline_preview_only","coverage":{"expected":len(expected),"accounted":len(seen),"care_groups":len(result["care_candidates"]),"excluded_groups":len(result["excluded"]),"care_source_ids":sum(len(r["source_ids"]) for r in result["care_candidates"]),"excluded_source_ids":sum(len(r["source_ids"]) for r in result["excluded"])},"brief":brief},ensure_ascii=False,separators=(",",":"))+"\n").encode()

def main():
    if len(sys.argv)!=3 or sys.argv[1] not in ("digest","classify","scope","preview"):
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
    except (ValueError,OSError,UnicodeError,RecursionError,subprocess.TimeoutExpired):
        print("mail rules/input rejected; no result emitted",file=sys.stderr)
        return 2
    return 0

if __name__=="__main__":
    sys.exit(main())
