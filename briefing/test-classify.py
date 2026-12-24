import json,subprocess,tempfile,pathlib,sys
here=pathlib.Path(__file__).resolve().parent
def row(i,sender,subject,bulk=False,important=False,direct=False):
    return dict(id=str(i),epoch=100+i,sender=sender,subject=subject,preview="",bulk=bulk,important=important,direct=direct)
msgs=[row(1,"clinic@example.invalid","Routine portal notice",True),row(2,"shop@example.invalid","Urgent sale deadline",True,True),row(3,"staff@example.invalid","Please confirm"),row(4,"friend@example.invalid","Hi",False,False,True),row(5,"other@example.invalid","Update")]
with tempfile.TemporaryDirectory() as d:
    cfg=pathlib.Path(d)/"rules.json";cfg.write_text(json.dumps({"healthcare":["clinic@example.invalid"],"priority":[]}))
    cfg.chmod(0o600)
    cmd=[sys.executable,str(here/"run-rules.py"),"classify",str(cfg)]
    def run(messages):return subprocess.run(cmd,input=json.dumps({"messages":messages}).encode(),capture_output=True,timeout=5)
    p=run(msgs+[msgs[0]]);assert p.returncode==0,p.stderr
    result={x["id"]:(x["importance"],x["reason"]) for x in json.loads(p.stdout)}
    assert result=={"1":("important","healthcare_allowlist"),"2":("bulk","bulk_indicator"),"3":("important","action_requested"),"4":("important","direct_message"),"5":("routine","routine")},result
    print("PASS classifier explains healthcare override, action, direct, routine and bulk with dedupe")
    for ctrl in ("\u009b","\u202e","\u2066"):
        p=run([row(1,"staff@example.invalid","notice"+ctrl)]);assert p.returncode!=0 and not p.stdout
    print("PASS classifier rejects unsafe Unicode controls")

    # Duplicate keys are rejected before jq can silently overwrite a healthcare rule.
    cfg.write_text('{"healthcare":["@clinic.example.invalid"],"healthcare":[],"priority":[]}')
    p=run(msgs);assert p.returncode!=0 and not p.stdout
    print("PASS duplicate private rule keys rejected")
    cfg.write_text(json.dumps({"healthcare":[],"priority":[]}))
    p=subprocess.run(cmd,input=b'{"messages":[],"messages":[]}',capture_output=True,timeout=5)
    assert p.returncode!=0 and not p.stdout
    p=subprocess.run(cmd,input=b'{"messages":[],"rules":{"healthcare":[],"priority":[]}}',capture_output=True,timeout=5)
    assert p.returncode!=0 and not p.stdout
    print("PASS classifier rejects duplicate input keys and caller rule override")
