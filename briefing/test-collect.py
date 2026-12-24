"""Loopback TLS only; no account access or sends."""
import importlib.util
import json
import os
import pathlib
import ssl
import subprocess
import sys
import tempfile
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

here=pathlib.Path(__file__).resolve().parent
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
c=load("collect",here/"collect.py")
mock=load("mock",here.parent/"test-mock.py")
cutoff=int(datetime(2026,12,24,18,tzinfo=ZoneInfo("America/Denver")).timestamp())
rules={"sources":[{"sender":"notice@clinic.example.invalid","care_subject_prefixes":["Appointment"],"exclude_subject_prefixes":["Sign-in"]}],"mailboxes":["one","two"]}
req=dict(end=cutoff,date="Thursday",greeting="Good evening",signature=["Respectfully,","Assistant"],records=[])
raw=b"From: notice@clinic.example.invalid\r\nSubject: Appointment tomorrow\r\nContent-Type: text/plain\r\n\r\nPrivate synthetic text.\r\n"
with tempfile.TemporaryDirectory() as tmp:
    d=pathlib.Path(tmp);cert=d/"ca.pem";key=d/"key.pem"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-keyout",str(key),"-out",str(cert),"-subj","/CN=127.0.0.1","-addext","subjectAltName=IP:127.0.0.1"],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(cert,key)
    with mock.TLSFixture(mock.IMAP,context) as one,mock.TLSFixture(mock.IMAP,context) as two:
        for s in (one,two):
            s.search_response=b"* SEARCH 1\r\n";s.imap_payload=raw
            threading.Thread(target=s.serve_forever,daemon=True).start()
        two.internaldate=b"22-Dec-2026 09:15:00 -0700"
        servers={"one":one,"two":two};calls=[];captured={}
        def fetch(alias,op,*args):
            if op=="search": assert args==("22-Dec-2026",)
            calls.append((alias,op))
            p=subprocess.run([str(here.parent/"mail-fetch"),"--fixture",str(servers[alias].server_address[1]),str(cert),op,*map(str,args)],input=mock.PASSWORD+b"\n",capture_output=True,timeout=25)
            if p.returncode: raise c.Incomplete("fixture read failure")
            captured[(alias,op,*args)]=p.stdout
            return p.stdout
        try:
            z=c.collect(rules,req,fetch,lambda:cutoff+1)
            assert z["authorization"]=="offline_preview_only" and z["collection"]["mailboxes_rechecked"]==2 and z["collection"]["mailbox_scope"]=="gmail_inbox_only" and z["enumeration"]["candidate_uids"]==2 and z["enumeration"]["outside_window"]==1 and z["coverage"]["expected"]==1
            assert z["brief"]["plain"].count("[Unverified] Appointment tomorrow")==1 and "Private synthetic" not in z["brief"]["plain"]
            assert calls[:2]==[("one","search"),("two","search")] and calls[-2:]==calls[:2] and ("two","read") not in calls and not one.seen and not two.seen
            print("PASS real native loopback TLS search and receipt to reconciled brief, no outside-window body fetch")
            cache=dict(captured)
            def replay(a,o,*args): return cache[(a,o,*args)]
            def reject(fetcher, request=req):
                try:c.collect(rules,request,fetcher,lambda:cutoff+1)
                except (ValueError,KeyError):return
                raise AssertionError("incomplete batch accepted")
            def absent(a,o,*args):
                if a=="two" and o=="metadata":raise c.Incomplete("unavailable mailbox")
                return replay(a,o,*args)
            reject(absent)
            def changed(a,o,*args):
                if o=="read":
                    h,b=replay(a,o,*args).split(b"\n",1)
                    meta=json.loads(h);meta["received_epoch"]+=1
                    return json.dumps(meta).encode()+b"\n"+b
                return replay(a,o,*args)
            reject(changed)
            print("PASS lost metadata outside window or changed read receipt blocks entire result")
            def generation(a,o,*args):
                if o=="metadata":
                    meta=json.loads(replay(a,o,*args));meta["uidvalidity"]+=1
                    return json.dumps(meta).encode()
                return replay(a,o,*args)
            reject(generation)
            def invalid_header(a,o,*args):
                if o=="read":
                    h,b=replay(a,o,*args).split(b"\n",1);b=b.replace(b"Subject:",b"Not-Subject:")
                    obj=json.loads(h);obj["bytes"]=len(b)
                    return json.dumps(obj).encode()+b"\n"+b
                return replay(a,o,*args)
            reject(invalid_header)
            print("PASS changed UIDVALIDITY and undecodable in-window header fail closed")
            n=0
            def added(a,o,*args):
                global n
                if a=="one" and o=="search":
                    n+=1
                    if n==2:return b"UIDVALIDITY 1\n1\n2\n"
                return replay(a,o,*args)
            reject(added)
            n=0
            def vanished(a,o,*args):
                global n
                if a=="one" and o=="search":
                    n+=1
                    if n==2:return b"UIDVALIDITY 1\n"
                return replay(a,o,*args)
            reject(vanished)
            print("PASS candidate added or vanished on final search blocks stale manifest")
            def empty(a,o,*args):
                assert o=="search"
                return b"UIDVALIDITY 1\n"
            z=c.collect(rules,req,empty,lambda:cutoff+1)
            assert z["brief"]=={"action":"noop"} and z["collection"]["candidate_uids"]==0
            print("PASS independently empty and rechecked mailboxes are explicit no-op")
            one.imap_payload=raw.replace(b"Content-Type: text/plain",b"Content-Type: multipart/mixed; boundary=missing")
            z=c.collect(rules,req,fetch,lambda:cutoff+1)
            assert z["collection"]["body_unavailable"]==1 and z["coverage"]["care_groups"]==1 and "[Unverified] Appointment tomorrow" in z["brief"]["plain"]
            one.imap_payload=raw
            print("PASS malformed body retains valid unverified notice and explicit unavailable-body count")
            two.internaldate=one.internaldate;two.imap_payload=raw.replace(b"Private synthetic",b"Distinct synthetic")
            z=c.collect(rules,req,fetch,lambda:cutoff+1)
            assert z["coverage"]["expected"]==2 and z["coverage"]["care_groups"]==2 and z["brief"]["plain"].count("[Unverified] Appointment tomorrow")==2
            print("PASS two aliases with same UID/generation preserve distinct notices")
            reject(replay,dict(req,end=cutoff+2))
            def over(a,o,*args):
                assert o=="search"
                return b"UIDVALIDITY 1\n"+b"".join(f"{i}\n".encode() for i in range(1,258))
            reject(over)
            print("PASS future cutoff and combined candidate overflow rejected before body reads")
            def never(*args):
                raise AssertionError("invalid input initiated a read")
            reject(never,dict(req,records=[{"kind":"healthcare","text":"Injected","url":None}]))
            reject(never,dict(req,date=" "))
            reject(never,dict(req,greeting="bad\u202e"))
            reject(never,dict(req,signature=[]))
            try:c.collect(dict(rules,sources=[]),req,never,lambda:cutoff+1)
            except ValueError:pass
            else:raise AssertionError("invalid source configuration accepted")
            print("PASS invalid report or source rules fail before any mailbox operation")
        finally:
            one.shutdown();two.shutdown()
    password=d/"app-password";password.write_bytes(mock.PASSWORD+b"\n");password.chmod(0o600)
    other=d/"app-password-two";other.write_bytes(mock.PASSWORD+b"\n");other.chmod(0o600)
    cfg=d/"accounts.json"
    settings={"one":{"account":"mock-one@example.invalid","password_file":str(password)},"two":{"account":"mock-two@example.invalid","password_file":str(other)}}
    cfg.write_text(json.dumps(settings));cfg.chmod(0o600)
    assert c.accounts(cfg,rules["mailboxes"])["one"][1]==mock.PASSWORD+b"\n"
    password.chmod(0o644)
    try:c.accounts(cfg,rules["mailboxes"])
    except c.Incomplete:pass
    else:raise AssertionError("unsafe password file")
    password.chmod(0o600)
    settings["two"]["account"]=settings["one"]["account"]
    cfg.write_text(json.dumps(settings))
    try:c.accounts(cfg,rules["mailboxes"])
    except c.Incomplete:pass
    else:raise AssertionError("duplicate account")
    print("PASS private credential preflight and distinct account roster")
    p=subprocess.run([sys.executable,str(here/"collect.py"),str(d/"missing"),str(cfg)],input=json.dumps(req).encode(),capture_output=True)
    assert p.returncode==2 and not p.stdout and p.stderr==b"mail collection incomplete; no result emitted\n"
    print("PASS CLI missing config produces fixed private-safe failure without network")
