"""Synthetic transport and immutable snapshot tests; no real repo or token."""
import base64
import copy
import hashlib
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile

here=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("monitor",here/"monitor.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
now=1800000360
assert now%300==60
newest=now-360
head="f"*40
api="https://api.github.com/repos/example/repo"
def commit(slot,n):
    return {"sha":f"{n:040x}","commit":{"message":f"heartbeat {slot}"}}
def blob(slot,state="OK",failed=0):
    raw=json.dumps(dict(slot=slot,status=state,ok=2,failed=failed)).encode()
    return {"type":"file","path":"heartbeat.json","encoding":"base64","sha":hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest(),"size":len(raw),"content":base64.b64encode(raw).decode()}
def fixture(times):
    h=[commit(t,n+1) for n,t in enumerate(times)]
    r={api:({"private":True,"full_name":"example/repo"},b""),
       api+"/branches/ops":({"name":"ops","commit":{"sha":head}},b""),
       api+f"/commits?sha={head}&path=heartbeat.json&per_page=6":(h,b"")}
    for item,t in zip(h,times):
        r[api+"/contents/heartbeat.json?ref="+item["sha"]]=(blob(t),b"")
    return r
history=api+f"/commits?sha={head}&path=heartbeat.json&per_page=6"
def run(r):
    return m.monitor("example","repo","ops",5,3,lambda:now,lambda u: r[u])
def fail(r):
    try: run(r)
    except (m.Invalid, ValueError): return
    raise AssertionError("failure not detected")
base=fixture([newest,newest-300,newest-600,newest-900])
x=run(base)
assert x["status"]=="OK" and x["seen"]==3 and x["head"]==head and x["observation"]=="github_snapshot_not_arrival_proof"
print("PASS private pinned history, validated blobs and exact 5-minute slots")
x=run(fixture([newest,newest-600,newest-900]));assert x["missing_slots"]==[newest-300] and x["status"]=="FAIL"
x=run(fixture([]));assert x["missing_slots"]==[newest-600,newest-300,newest]
print("PASS exact missing slot and empty history distinguished from transport failure")
r=copy.deepcopy(base);r[api+"/contents/heartbeat.json?ref="+f"{2:040x}"]=(blob(newest-300,"OK",1),b"")
assert run(r)["reported_failures"]==[{"slot":newest-300,"status":"OK","failed":1}]
r=copy.deepcopy(base);r[api+"/contents/heartbeat.json?ref="+f"{1:040x}"]=(blob(newest,"DEGRADED"),b"")
assert run(r)["status"]=="FAIL"
print("PASS degraded status or nonzero failure count cannot look healthy")
for times in ([newest,newest,newest-600],[newest+600],[newest,newest-299],[newest-600,newest-300]):
    fail(fixture(times))
print("PASS duplicate, future, off-cadence and non-descending commit slots rejected")
r=copy.deepcopy(base);r[history]=(r[history][0][:2],b'<next>; rel="next"');fail(r)
r=copy.deepcopy(base);r[history]=(r[history][0],b'<next>; rel="next"');assert run(r)["status"]=="OK"
print("PASS incomplete page without verified older boundary fails closed")
for key,val in (("private",False),("full_name","other/repo")):
    r=copy.deepcopy(base);r[api][0][key]=val;fail(r)
r=copy.deepcopy(base);r[api+"/branches/ops"][0]["commit"]["sha"]="not-sha";fail(r)
print("PASS public, wrong repository and invalid branch snapshot rejected")
url=api+"/contents/heartbeat.json?ref="+f"{1:040x}"
for key,val in (("sha","a"*40),("path","wrong.json"),("size",0),("content","%%%"),
                ("encoding","utf8")):
    r=copy.deepcopy(base);r[url][0][key]=val;fail(r)
r=copy.deepcopy(base);r[url]=(blob(newest-300),b"");fail(r)
print("PASS mismatched content hash, path, length, encoding and slot rejected")
# 10-minute cadence and grace, independent of mock system clock.
n=((now-60)//600-1)*600
r=fixture([n,n-600,n-1200,n-1800])
assert m.monitor("example","repo","ops",10,3,lambda:now,lambda u:r[u])["status"]=="OK"
r=fixture([newest-300,newest-600,newest-900,newest-1200])
assert m.monitor("example","repo","ops",5,3,lambda:now-1,lambda u:r[u])["status"]=="OK"
print("PASS 10-minute cadence and sixty-second grace boundaries")
# At the start of a fresh active slot, the latest publication can appear
# while branch resolution is running. It must not be rejected as future.
r=fixture([newest+300,newest,newest-300,newest-600,newest-900])
wall=[newest+299]
def late_branch(u):
    if u==api+"/branches/ops": wall[0]=newest+301
    return r[u]
z=m.monitor("example","repo","ops",5,3,lambda:wall[0],late_branch)
assert z["observed_epoch"]==newest+301 and z["last_slot"]==newest-300 and z["status"]=="OK"
# A publisher running two minutes after slot start is not yet late.
r=fixture([newest,newest-300,newest-600,newest-900])
assert m.monitor("example","repo","ops",5,3,lambda:newest+361,lambda u:r[u])["status"]=="OK"
print("PASS observation pins cutoff after branch lookup and never requires unfinished slot")
with tempfile.TemporaryDirectory() as tmp:
    p=pathlib.Path(tmp);k=p/"key";k.write_text("github_pat_SYNTHETIC_1234567890\n");k.chmod(0o600)
    mock=p/"curl";mock.write_text("""#!/usr/bin/env python3
import json,sys
a=sys.argv[1:]
assert a[0]=='-q' and '--request' not in a and '-L' not in a
assert 'github_pat_' not in ' '.join(a)
assert sys.stdin.read()=='header = "Authorization: Bearer github_pat_SYNTHETIC_1234567890"\\n'
assert a[-1]=='https://api.github.com/repos/example/repo'
print('{"private":true,"full_name":"example/repo"}\\n200\\n',end='')
""");mock.chmod(0o700)
    old=os.environ["PATH"];os.environ["PATH"]=tmp+":"+old
    try:
        assert m.transport(m.token_file(k))(api)==({"private":True,"full_name":"example/repo"},b"")
        k.chmod(0o644)
        try:m.token_file(k)
        except m.Invalid:pass
        else:raise AssertionError("unsafe token accepted")
        k.chmod(0o600);(p/"link").symlink_to(k)
        try:m.token_file(p/"link")
        except OSError:pass
        else:raise AssertionError("symlink token accepted")
        q=subprocess.run([sys.executable,str(here/"monitor.py"),"example","repo","ops","5","3",str(p/"link")],capture_output=True)
        assert q.returncode==2 and not q.stdout and b"github_pat_" not in q.stderr
    finally:os.environ["PATH"]=old
print("PASS mock curl uses stdin token, read-only HTTP and refuses unsafe token file")
