import subprocess,json
def row(i,sender,subject,bulk=False,important=False,direct=False,preview="Routine",epoch=1):
 return dict(id=i,sender=sender,subject=subject,bulk=bulk,important=important,direct=direct,preview=preview,epoch=epoch)
R={"healthcare":["@clinic.example.invalid"],"priority":["admin@example.invalid"]}
def run(rows,ok=True,rules=R):
 p=subprocess.run(["jq","-sce","-L",".","-f","digest-rank.jq"],input=json.dumps({"rules":rules,"messages":rows}).encode(),capture_output=True,timeout=3)
 assert(p.returncode==0)==ok,(p.returncode,p.stderr,p.stdout)
 return json.loads(p.stdout) if ok else None
j=run([row("1","notices@clinic.example.invalid","Appointment change",bulk=True),row("2","marketing@example.invalid","Urgent sale deadline",bulk=True,important=True),row("3","person@example.invalid","Please reply",direct=True),row("4","admin@example.invalid","Notice",bulk=True),row("5","foo@example.invalid","FYI")])
assert len(j["healthcare"])==1 and j["omitted_bulk_count"]==1 and len(j["priority"])==2 and len(j["ordinary"])==1
print("PASS healthcare and configured priority override mass mail; marketing suppressed")
assert len(run([row("1","notices@clinic.example.invalid","Notice"),row("1","notices@clinic.example.invalid","Notice",epoch=2)])["healthcare"])==1
print("PASS repeated mailbox identity deduplicated")
run([row("1","a@example.invalid","one"),row("1","a@example.invalid","two")],False)
print("PASS conflicting identity rejected")
j=run([row("1","clinic.example.invalid@evil.invalid","Notice",bulk=True)])
assert j["omitted_bulk_count"]==1 and not j["healthcare"]
print("PASS sender lookalike excluded")
j=run([row("1","notices@clinic.example.invalid","😀"*300,preview="x"*400)])
assert len(j["healthcare"][0]["subject"])==140 and j["healthcare"][0]["subject"].endswith("…") and len(j["healthcare"][0]["preview"])==180
print("PASS Unicode subject/preview caps with marker")
run([row(str(i),"a@example.invalid","x") for i in range(513)],False)
print("PASS bounded digest batch")
run([row("1","a@example.invalid","bad\nline")],False)
print("PASS control character rejected")

j=run([row("1","person@example.invalid","Notice",direct=True,preview="Please reply",epoch=1),row("1","person@example.invalid","Notice",bulk=True,preview="Routine",epoch=2)])
assert len(j["priority"])==1 and j["omitted_bulk_count"]==0
print("PASS dedupe preserves strongest evidence across copies")
j=run([row("1","person@example.invalid","Urgent appointment",bulk=True,direct=True,important=True)])
assert len(j["priority"])==1
print("PASS direct important bulk notice retained")
p=subprocess.run(["jq","-sce","-L",".","-f","digest-rank.jq"],input=(json.dumps({"rules":R,"messages":[]})+"\n{}").encode(),capture_output=True,timeout=3)
assert p.returncode!=0 and not p.stdout
print("PASS multiple digest envelopes rejected")

# Different mailboxes can independently receive byte-identical copies; explicit raw fingerprints
# are supplied by local intake. Distinct content with identical subject must not collapse.
exact=dict(row("mailbox-a","notices@clinic.example.invalid","Appointment update",True,preview="9 AM"),copy_fingerprint="a"*64,sender_authentication="not_verified")
copy=dict(exact,id="mailbox-b",epoch=2)
changed=dict(exact,id="mailbox-c",copy_fingerprint="b"*64,preview="10 AM")
security=dict(exact,id="mailbox-d",copy_fingerprint="c"*64,subject="Sign-in alert",preview="Security")
j=run([exact,copy,changed,security])
assert len(j["healthcare"])==3 and any(x["source_ids"]==["mailbox-a","mailbox-b"] for x in j["healthcare"])
assert all(x["sender_authentication"]=="not_verified" for x in j["healthcare"])
print("PASS exact copy across mailbox identities collapses, changed notice and security stay distinct")
conflict=dict(copy,preview="different")
run([exact,conflict],False);print("PASS conflicting fingerprint claim rejected")
