import json, pathlib, subprocess, sys, tempfile
from copy import deepcopy
here=pathlib.Path(__file__).resolve().parent
def row(i,subject,fp=None,epoch=101):
    return dict(id=str(i),epoch=epoch,sender="notice@clinic.example.invalid",subject="[Unverified] "+subject,preview="Sender unverified. Private synthetic body",bulk=True,direct=False,important=False,copy_fingerprint=fp,sender_authentication="not_verified")
with tempfile.TemporaryDirectory() as d:
    cfg=pathlib.Path(d)/"scope.json"
    cfg.write_text(json.dumps({"sources":[{"sender":"notice@clinic.example.invalid","care_subject_prefixes":["Appointment","New message"],"exclude_subject_prefixes":["Sign-in"]}]}));cfg.chmod(0o600)
    cmd=[sys.executable,str(here/"run-rules.py"),"preview",str(cfg)]
    def run(x,ok=True):
        r=subprocess.run(cmd,input=json.dumps(x).encode(),capture_output=True,timeout=8)
        assert (r.returncode==0)==ok,(r.returncode,r.stderr,r.stdout)
        if not ok: assert not r.stdout;return
        return json.loads(r.stdout)
    f="a"*64
    msgs=[row(1,"Appointment today"),row(2,"Appointment today"),row(3,"New message",f),row(4,"New message",f),row(5,"Sign-in code")]
    x=dict(window={"start":100,"end":200},expected_ids=[str(i) for i in range(1,6)],messages=msgs,date="Thursday",greeting="Good morning",signature=["Respectfully,","Assistant"],records=[{"kind":"weather","text":"☀️ Feels like 35°F; AQI 24","url":None}])
    z=run(x); assert z["authorization"]=="offline_preview_only" and z["coverage"]=={"expected":5,"accounted":5,"care_groups":3,"excluded_groups":1,"care_source_ids":4,"excluded_source_ids":1}
    b=z["brief"];assert b["plain"].count("[Unverified] Appointment today")==2 and b["plain"].count("[Unverified] New message")==1 and "Sign-in" not in b["plain"] and "Private synthetic body" not in b["html"]
    assert b["characters"]<=550 and b["words"]<=75
    print("PASS reconciled manifest, distinct notices, exact copies, explicit unverified markers and excluded notices")
    for ids in ([],["1","2","3","4","5","6"],["1","2","3","4","4","5"]):
        run(dict(x,expected_ids=ids),False)
    run(dict(x,messages=msgs[:-1]),False)
    print("PASS missing, extra or duplicate manifest identities block preview")
    for epoch in (99,200,100.5,True):
        y=deepcopy(x);y["messages"][0]["epoch"]=epoch;run(y,False)
    for w in ({"start":200,"end":100},{"start":0,"end":86401},{"start":True,"end":200}):
        run(dict(x,window=w),False)
    print("PASS half-open receipt window and integer bounds enforced")
    y=deepcopy(x);y["messages"][0]["subject"]="[Unverified] Unknown";run(y,False)
    y=deepcopy(x);y["messages"][0]["subject"]="Appointment today";run(y,False)
    y=deepcopy(x);y["messages"][0]["sender_authentication"]="verified";run(y,False)
    print("PASS unresolved candidates and fabricated verification block preview")
    for kind in ("healthcare","calendar","parcel"):
        run(dict(x,records=[{"kind":kind,"text":"Injected","url":None}]),False)
    print("PASS unsupported or injected sections rejected")
    y=deepcopy(x);y["messages"][0]["subject"]="[Unverified] Appointment "+"word "*100;run(y,False)
    y=deepcopy(x);y["messages"]=[row(i,"Appointment "+"word "*25) for i in range(8)];y["expected_ids"]=[str(i) for i in range(8)];run(y,False)
    print("PASS oversized required content blocks whole preview instead of dropping notices")
    y=deepcopy(x);y["records"][0]["text"]="bad\u202e";run(y,False)
    print("PASS unsafe display controls rejected")
    z=run(dict(x,messages=[],expected_ids=[],records=[]));assert z["brief"]=={"action":"noop"}
    print("PASS genuinely empty input is an explicit no-op")
    def intake(uid,raw):
        meta=json.dumps({"uidvalidity":77,"uid":uid,"received_epoch":101,"bytes":len(raw)}).encode()+b"\n"
        p=subprocess.run([sys.executable,str(here.parent/"deliveries/intake.py"),"--mailbox-id","synthetic","--framed"],input=meta+raw,capture_output=True,timeout=5)
        assert p.returncode==0,p.stderr
        return json.loads(p.stdout)["message"]
    raw=b"From: notice@clinic.example.invalid\r\nSubject: Appointment today\r\nList-Id: notices.example.invalid\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nPlease inspect source.\r\n"
    aa=intake(1,raw);bb=intake(2,raw);cc=intake(3,raw.replace(b"Please inspect source.",b"Different actual notice."))
    z=run(dict(x,messages=[aa,bb,cc],expected_ids=[a["id"] for a in (aa,bb,cc)]))
    assert z["coverage"]=={"expected":3,"accounted":3,"care_groups":2,"excluded_groups":0,"care_source_ids":3,"excluded_source_ids":0} and z["brief"]["plain"].count("[Unverified] Appointment today")==2
    print("PASS framed MIME intake to manifest-reconciled brief; true copies and distinct bodies")
    y=deepcopy(x);y["expected_ids"]=["SENSITIVE_SYNTHETIC_ID"]
    r=subprocess.run(cmd,input=json.dumps(y).encode(),capture_output=True,timeout=8)
    assert r.returncode==2 and not r.stdout and r.stderr==b"mail preview rejected: manifest_mismatch; no result emitted\n"
    print("PASS failure diagnostics classify error without leaking input")
    for subj in ("[Unverified] Appointment","Sign-in code"):
        y=deepcopy(x);y["messages"][0]["subject"]=subj;y["messages"][0]["sender_authentication"]=None;run(y,False)
    y=deepcopy(x);y["messages"][4]["subject"]="Sign-in code";run(y,False)
    print("PASS all intake records must retain native unverified evidence, including exclusions")
    run(dict(x,messages=[],expected_ids=[],records=[{"kind":"weather","text":"   ","url":None}]),False)
    print("PASS whitespace-only records cannot trigger a preview")
