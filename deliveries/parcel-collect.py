#!/usr/bin/env python3
"""Private fixed-window read-only collection. Never a carrier lookup or dispatch."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"briefing"))
import collect as transport
parcel = transport.load_module("wsp_parcel", HERE/"parcel-candidate.py")

def shipment_views(groups):
    # These are observation indexes, not shipment identity or chronology.
    # Reused tracking IDs and partial masters may require provider evidence.
    tracked={}
    untracked=[]
    for i,group in enumerate(groups):
        c=group["candidate"]
        if c["tracking_candidate"] is None:
            untracked.append(i)
            continue
        key=(c["carrier"],c["tracking_candidate"])
        tracked.setdefault(key,[]).append(i)
    views=[]
    for (carrier,tracking),indices in sorted(tracked.items()):
        whole=[i for i in indices if not groups[i]["candidate"]["partial"]]
        partial=[i for i in indices if groups[i]["candidate"]["partial"]]
        estimates=[]
        absent=0
        scans=[]
        for i in whole:
            c=groups[i]["candidate"]
            if c["status_hint"]=="delivered":
                if c["delivered_local"] is not None:
                    scans.append(i)
                continue
            estimate={k:c[k] for k in ("date","window","by_local")}
            if estimate["date"] is None:
                absent+=1
            elif estimate not in estimates:
                estimates.append(estimate)
        # Even consensus is merely one observed email estimate, never a
        # current forecast; absence and conflicting values remain unresolved.
        state=("conflicting" if len(estimates)>1 else "incomplete" if absent else
               "unique_observed" if estimates else "unavailable")
        views.append({"carrier":carrier,"tracking_candidate":tracking,
                      "whole_notice_groups":whole,"partial_notice_groups":partial,
                      "whole_scan_groups":scans,
                      "observed_estimate_state":state,
                      "unique_observed_estimate":estimates[0] if state=="unique_observed" else None,
                      "current_forecast":None,"carrier_status":"not_checked",
                      "revision_order":"not_established","verification_required":True})
    return {"evidence":"email_observations_only","tracked":views,"untracked_notice_groups":untracked}

def collect(rules, request, fetch, clock, all_mail=False):
    if not isinstance(request,dict) or set(request)!={"end"}:
        raise transport.Incomplete("request")
    end=request["end"]
    start,*_=transport.ruleslib.ledger_window(end)
    aliases=transport.ruleslib.mailbox_roster(rules)
    deadline=time.monotonic()+transport.MAX_SECONDS
    exact={}
    rejected=[]
    ignored=0
    consumed={}
    def consume(body,meta,alias):
        nonlocal ignored
        if time.monotonic()>=deadline:raise transport.Incomplete("collection deadline")
        source={"id":hashlib.sha256(f'{alias}:{meta["uidvalidity"]}:{meta["uid"]}'.encode()).hexdigest(),
                "received_epoch":meta["received_epoch"]}
        if source["id"] in consumed:raise transport.Incomplete("duplicate consumed identity")
        consumed[source["id"]]=source["received_epoch"]
        fingerprint=hashlib.sha256(body).hexdigest()
        if fingerprint in exact:
            exact[fingerprint]["sources"].append(source)
            return
        try:
            # Never derive a message-local date from the mailbox receipt.
            # Relative-only dates must remain unresolved.
            obj=parcel.candidate(body,None,strict_subject=True)
        except (ValueError,LookupError,UnicodeError,RecursionError):
            rejected.append(source)
            return
        if obj is None:
            ignored+=1
            return
        exact[fingerprint]={"candidate":obj,"sources":[source]}
    rows,_,count=transport.enumerate_messages(aliases,end,fetch,clock,consume,all_mail)
    if time.monotonic()>=deadline:raise transport.Incomplete("collection deadline")
    expected={}
    for row in rows:
        for meta in row["metadata"]:
            if start<=meta["received_epoch"]<end:
                identity=hashlib.sha256(f'{row["mailbox"]}:{meta["uidvalidity"]}:{meta["uid"]}'.encode()).hexdigest()
                if identity in expected:raise transport.Incomplete("duplicate expected identity")
                expected[identity]=meta["received_epoch"]
    if consumed!=expected:raise transport.Incomplete("missing or extra consumed identity")
    inspected=len(consumed)
    groups=list(exact.values())
    matched=sum(len(x["sources"]) for x in groups)
    if matched+ignored+len(rejected)!=inspected:
        raise transport.Incomplete("coverage")
    return {"authorization":"offline_candidates_only","window":{"start":start,"end":end},
            "collection":{"evidence":"native_read_only_rechecked_not_provider_qualified",
                          "mailbox_scope":"gmail_all_special_use_only" if all_mail else "gmail_inbox_only",
                          "mailboxes_rechecked":len(rows),"candidate_uids":count,
                          "outside_window":count-inspected,"inspected":inspected,
                          "matched":matched,"not_matched":ignored,"unclassified":len(rejected)},
            "relative_date_basis":"not_available","groups":groups,"unclassified_sources":rejected,
            "shipment_views":shipment_views(groups)}

def main():
    try:
        if len(sys.argv) not in (3,4) or len(sys.argv)==4 and sys.argv[3]!="--all-mail":
            raise transport.Incomplete("usage")
        # Reuse the existing private mailbox roster, not the care rules.
        rules=transport.ruleslib.config(sys.argv[1],"ledger")
        raw=sys.stdin.buffer.read(129)
        if len(raw)>128:raise transport.Incomplete("request limit")
        request=transport.ruleslib.parse(raw)
        fetcher=None
        def fetch(alias,op,*args,folder=None):
            nonlocal fetcher
            if fetcher is None:
                fetcher=transport.native_fetch(transport.accounts(sys.argv[2],transport.ruleslib.mailbox_roster(rules)))
            return fetcher(alias,op,*args,folder=folder)
        result=collect(rules,request,fetch,lambda:int(time.time()),all_mail=len(sys.argv)==4)
        print(json.dumps(result,ensure_ascii=False,separators=(",",":")),flush=True)
        return int(bool(result["unclassified_sources"]))
    except (ValueError,LookupError,UnicodeError,OSError,KeyError,TypeError,OverflowError,RecursionError,subprocess.TimeoutExpired):
        print("parcel collection incomplete; no result emitted",file=sys.stderr)
        return 2

if __name__=="__main__":
    sys.exit(main())
