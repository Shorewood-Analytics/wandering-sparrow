import json,pathlib,subprocess,sys,tempfile
here=pathlib.Path(__file__).resolve().parent
def row(i,subject,sender="notice@clinic.example.invalid",bulk=True,fp=None,epoch=None):
    return dict(id=str(i),epoch=i if epoch is None else epoch,sender=sender,subject="[Unverified] "+subject,preview="Sender unverified. Synthetic notice",bulk=bulk,direct=False,important=False,copy_fingerprint=fp,sender_authentication="not_verified")
sources=[dict(sender="notice@clinic.example.invalid",care_subject_prefixes=["Appointment","New result","New message"],exclude_subject_prefixes=["Sign-in","Security alert"])]
with tempfile.TemporaryDirectory() as d:
    cfg=pathlib.Path(d)/"scope.json"
    def write(s):
        cfg.write_text(json.dumps(s));cfg.chmod(0o600)
    write({"sources":sources})
    cmd=[sys.executable,str(here/"run-rules.py"),"scope",str(cfg)]
    def run(rows):return subprocess.run(cmd,input=json.dumps({"messages":rows}).encode(),capture_output=True,timeout=6)
    msgs=[row(1,"Appointment today"),row(2,"Appointment today"),row(3,"New result"),row(4,"Sign-in code"),row(5,"Security alert"),row(6,"New feature"),row(7,"Appointment today","other@example.invalid")]
    p=run(msgs);assert p.returncode==0,p.stderr;z=json.loads(p.stdout)
    assert [x["id"] for x in z["care_candidates"]]==["3","2","1"] and [x["id"] for x in z["needs_review"]]==["6"]
    assert [x["id"] for x in z["excluded"]]==["7","5","4"] and all("subject" not in x for x in z["excluded"])
    assert z["authorization"]=="offline_candidates_only" and all(x["sender_authentication"]=="not_verified" for x in z["care_candidates"])
    print("PASS care scope independent of bulk/importance; distinct subjects retained and non-care excluded")
    f="a"*64;r=row(8,"New message",fp=f);s=row(9,"New message",fp=f)
    p=run([r,s,r]);assert p.returncode==0,p.stderr;assert json.loads(p.stdout)["care_candidates"][0]["source_ids"]==["8","9"]
    print("PASS byte-identical copies deduplicated with all source identities")
    for conflict in [row(8,"Sign-in code",fp=f),row(10,"Sign-in code",fp=f)]:
        p=run([r,conflict]);assert p.returncode!=0 and not p.stdout
    print("PASS conflicting identity or fingerprint rejected")
    write({"sources":[dict(sources[0],exclude_subject_prefixes=["Appointment"])]})
    p=run([row(1,"Appointment today")]);assert p.returncode==0 and json.loads(p.stdout)["needs_review"][0]["reason"]=="overlapping_subject_rules"
    print("PASS overlapping rules explicitly unresolved rather than silently excluded")
    for bad in [{"sources":[]},{"sources":[sources[0],dict(sources[0],sender="NOTICE@CLINIC.EXAMPLE.INVALID")]},{"sources":[dict(sources[0],care_subject_prefixes=[""])]},{"sources":[dict(sources[0],sender="@clinic.example.invalid")]}]:
        write(bad);p=run(msgs);assert p.returncode!=0 and not p.stdout
    print("PASS empty, duplicate and broad sender scope rejected")
    write({"sources":sources});cfg.chmod(0o644);p=run(msgs);assert p.returncode!=0 and not p.stdout
    print("PASS private scope configuration required")
    write({"sources":sources})
    for bad_epoch in (-1, 253402300800, 10**25, 0.5):
        p=run([row(1,"Appointment",epoch=bad_epoch)]);assert p.returncode!=0 and not p.stdout
    print("PASS impossible provider receipt timestamps rejected")
