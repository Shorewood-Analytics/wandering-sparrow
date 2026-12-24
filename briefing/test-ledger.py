import hashlib, json, pathlib, subprocess, sys, tempfile
from copy import deepcopy
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

here=pathlib.Path(__file__).resolve().parent
zone=ZoneInfo("America/Denver")
def epoch(y,m,d,h=0,minute=0):
    return int(datetime(y,m,d,h,minute,tzinfo=zone).timestamp())
def row(uid,when,uv=77):
    return {"uidvalidity":uv,"uid":uid,"received_epoch":when}
def msg(uid,when,alias="one",uv=77):
    return dict(id=hashlib.sha256(f"{alias}:{uv}:{uid}".encode()).hexdigest(),epoch=when,
                sender="notice@clinic.example.invalid",subject="[Unverified] Appointment",
                preview="Synthetic",bulk=True,direct=False,important=False,copy_fingerprint=None,
                sender_authentication="not_verified")
def enumeration(alias,since,items):
    return dict(mailbox=alias,search_since=since,complete=True,search_started_epoch=epoch(2026,12,24,18),search_completed_epoch=epoch(2026,12,24,18)+1,uidvalidity=77,
                uids=[r["uid"] for r in items],metadata=items)
with tempfile.TemporaryDirectory() as d:
    cfg=pathlib.Path(d)/"ledger.json"
    cfg.write_text(json.dumps({"sources":[{"sender":"notice@clinic.example.invalid","care_subject_prefixes":["Appointment"],"exclude_subject_prefixes":["Sign-in"]}],"mailboxes":["one","two"]}));cfg.chmod(0o600)
    cmd=[sys.executable,str(here/"run-rules.py"),"ledger",str(cfg)]
    def run(x,ok=True):
        r=subprocess.run(cmd,input=json.dumps(x).encode(),capture_output=True,timeout=8)
        assert (r.returncode==0)==ok,(r.returncode,r.stderr,r.stdout)
        if not ok:
            assert not r.stdout
            return
        return json.loads(r.stdout)
    start=epoch(2026,12,23)
    end=epoch(2026,12,24,18)
    x=dict(end=end,enumerations=[enumeration("one","2026-12-22",[row(1,start-1),row(2,start),row(3,end)]),enumeration("two","2026-12-22",[])],messages=[msg(2,start)],date="Thursday",greeting="Good evening",signature=["Respectfully,","Assistant"],records=[])
    z=run(x)
    assert z["enumeration"]==dict(evidence="caller_supplied_not_provider_verified",window={"start":start,"end":end},search_since="2026-12-22",mailboxes=2,candidate_uids=3,in_window=1,outside_window=2)
    assert z["coverage"]["expected"]==1
    print("PASS local prior midnight through 42-hour slot, exact receipt boundaries, separate empty mailbox")
    for h,minute,hours in ((5,45,29.75),(12,0,36)):
        y=deepcopy(x);y["end"]=epoch(2026,12,24,h,minute)
        assert (run(y)["enumeration"]["window"]["end"]-start)/3600==hours
    print("PASS morning and noon windows retain prior calendar day")
    y=deepcopy(x);s=epoch(2026,11,1);e=epoch(2026,11,2,23,59)
    y.update(end=e,enumerations=[enumeration("one","2026-10-31",[row(2,s)]),enumeration("two","2026-10-31",[])],messages=[msg(2,s)])
    assert run(y)["enumeration"]["window"]=={"start":s,"end":e} and e-s==49*3600-60
    print("PASS fall-back calendar day uses real elapsed time, not 24-hour subtraction")
    y=deepcopy(x);y["enumerations"].pop();run(y,False)
    y=deepcopy(x);y["enumerations"][1]["mailbox"]="one";run(y,False)
    y=deepcopy(x);y["enumerations"][0]["complete"]=False;run(y,False)
    y=deepcopy(x);y["enumerations"][0]["search_since"]="2026-12-23";run(y,False)
    print("PASS missing, duplicated, incomplete or wrongly bounded mailbox fails closed")
    y=deepcopy(x);y["enumerations"][0]["search_started_epoch"]=end-1;run(y,False)
    y=deepcopy(x);y["enumerations"][0]["search_completed_epoch"]=end-1;run(y,False)
    y=deepcopy(x);y["enumerations"][0].pop("search_started_epoch");run(y,False)
    print("PASS stale, reversed or absent enumeration observation times fail closed")
    y=deepcopy(x);y["enumerations"][0]["metadata"].pop();run(y,False)
    y=deepcopy(x);y["enumerations"][0]["metadata"][0]["uidvalidity"]=78;run(y,False)
    y=deepcopy(x);y["enumerations"][0]["metadata"][0]["uid"]=2;run(y,False)
    y=deepcopy(x);y["enumerations"][0]["metadata"][0]["received_epoch"]=None;run(y,False)
    print("PASS missing, changed-generation, duplicate or unresolved metadata fails even for outside-window candidate")
    y=deepcopy(x);y["enumerations"][0]["metadata"][0]["received_epoch"]=0;run(y,False)
    y=deepcopy(x);y["enumerations"][0]["metadata"][0]["received_epoch"]=253402300799;run(y,False)
    earliest=int(datetime(2026,12,22,tzinfo=timezone.utc).timestamp())-86340
    y=deepcopy(x);y["enumerations"][0]["metadata"][0]["received_epoch"]=earliest;run(y)
    y["enumerations"][0]["metadata"][0]["received_epoch"]-=1;run(y,False)
    print("PASS contradictory coarse search metadata rejected, earliest feasible offset accepted")
    y=deepcopy(x);y["messages"]=[];run(y,False)
    y=deepcopy(x);y["messages"][0]["epoch"]+=1;run(y,False)
    y=deepcopy(x);y["messages"][0]["id"]="forged";run(y,False)
    print("PASS missing normalized message, inconsistent receipt time or forged UID identity fails")
    y=deepcopy(x);y["enumerations"][0]=enumeration("one","2026-12-22",[row(i,start-1) for i in range(1,514)]);run(y,False)
    y=deepcopy(x);y["enumerations"][0]=enumeration("one","2026-12-22",[row(i,start-1) for i in range(1,513)]);y["enumerations"][1]=enumeration("two","2026-12-22",[row(1,start-1)]);run(y,False)
    print("PASS per-mailbox and aggregate UID cap fail closed")
    y=deepcopy(x);y["enumerations"]=[enumeration("one","2026-12-22",[]),enumeration("two","2026-12-22",[])];y["messages"]=[]
    assert run(y)["brief"]["action"]=="noop"
    print("PASS independently supplied complete empty enumeration returns explicit no-op")
