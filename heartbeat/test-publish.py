"""Offline mock API, no secrets, no real GitHub network."""
import pathlib,tempfile,subprocess,os,json
SCRIPT=pathlib.Path(__file__).with_name("publish.sh").resolve()
MOCK=r'''#!/usr/bin/env python3
import sys,os,json,pathlib,base64
args=sys.argv[1:]; inp=sys.stdin.read(); root=pathlib.Path(os.environ["FIXTURE"])
assert "Authorization: Bearer github_pat_SYNTHETIC_test_1234567890" in inp
assert args[0]=="-q" and "--proto" in args and "-L" not in args
url=args[-1];out=pathlib.Path(args[args.index("-o")+1])
mode=(root/"mode").read_text()
code=200
if url.endswith("/repos/example/repo"):
 payload={"private":mode!="public","full_name":"example/repo"}
elif "/branches/" in url:
 payload={"name":"ops"}
elif "heartbeat.json?ref=ops" in url:
 if (root/"saved").exists():
  payload={"sha":"a"*40,"encoding":"base64","content":base64.b64encode((root/"saved").read_bytes()).decode()}
 else: code=404;payload={}
elif url.endswith("/contents/heartbeat.json"):
 (root/"put-count").write_text(str(int((root/"put-count").read_text())+1))
 data=json.loads(pathlib.Path(args[args.index("--data-binary")+1][1:]).read_text())
 assert data["branch"]=="ops" and data["message"].startswith("heartbeat ")
 if (root/"saved").exists():assert data["sha"]=="a"*40
 else:assert "sha" not in data
 if mode=="conflict":code=409;payload={}
 else:
  (root/"saved").write_bytes(base64.b64decode(data["content"]))
  code=201;payload={"commit":{"sha":"b"*40}}
else:raise ValueError(url)
out.write_text(json.dumps(payload))
print(code,end="")
'''
with tempfile.TemporaryDirectory() as t:
 d=pathlib.Path(t);(d/"curl").write_text(MOCK);(d/"curl").chmod(0o700)
 (d/"date").write_text("#!/bin/sh\necho 1798129800\n");(d/"date").chmod(0o700)
 key=d/"token";key.write_text("github_pat_SYNTHETIC_test_1234567890\n");key.chmod(0o600)
 (d/"mode").write_text("normal");(d/"put-count").write_text("0")
 env=dict(os.environ,PATH=t+":"+os.environ["PATH"],FIXTURE=t)
 def run(state="OK"):
  p=subprocess.run(["sh",str(SCRIPT),"example","repo","ops","5",str(key),state,"4","0"],capture_output=True,env=env,timeout=5)
  assert b"github_pat_SYNTHETIC" not in p.stdout+p.stderr
  return p
 p=run();assert p.returncode==0 and int((d/"put-count").read_text())==1,p
 print("PASS private heartbeat commit confirmed")
 p=run();assert p.returncode==0 and int((d/"put-count").read_text())==1,p
 print("PASS repeat slot is idempotent")
 p=run("FAIL");assert p.returncode!=0 and int((d/"put-count").read_text())==1
 print("PASS conflicting same slot refused")
 (d/"date").write_text("#!/bin/sh\necho 1798130100\n")
 (d/"mode").write_text("conflict");p=run();assert p.returncode!=0 and int((d/"put-count").read_text())==2
 print("PASS concurrent update conflict not retried")
 (d/"mode").write_text("normal");p=run();assert p.returncode==0 and int((d/"put-count").read_text())==3
 print("PASS later slot uses exact existing SHA")
 (d/"date").write_text("#!/bin/sh\necho 1798129800\n");p=run();assert p.returncode!=0 and int((d/"put-count").read_text())==3
 print("PASS stale slot refused")
 (d/"mode").write_text("public");p=run();assert p.returncode!=0 and int((d/"put-count").read_text())==3
 print("PASS public repository refused")
 (d/"mode").write_text("normal")
 (d/"saved").write_text('{"slot":4100000000}\n{"slot":4200000000}')
 p=run();assert p.returncode!=0 and int((d/"put-count").read_text())==3
 print("PASS malformed multiple previous JSON values refuse heartbeat")
 key.chmod(0o644);p=run();assert p.returncode!=0 and int((d/"put-count").read_text())==3
 print("PASS unsafe token permissions rejected")
