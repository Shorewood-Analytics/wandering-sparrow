"""Loopback TLS only; no account access or sends."""
import importlib.util
import json
import contextlib
import io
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
bm=load("brief_message",here/"brief-message.py")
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
            from email import policy
            from email.parser import BytesParser
            artifact=bm.render(z,"mock@example.invalid","receiver@example.invalid","Evening briefing")
            parsed=BytesParser(policy=policy.default).parsebytes(artifact)
            assert parsed["X-WSP-Preview"]=="offline-only" and "Appointment tomorrow" in parsed.get_body(preferencelist=("plain",)).get_content() and "Private synthetic text" not in parsed.get_body(preferencelist=("plain",)).get_content()
            print("PASS native loopback collection result renders a private MIME artifact in-process")
            # Exercise the actual output adapter against the same native TLS
            # result; capture bytes without adding any transport or file path.
            args=["--preview-message","mock@example.invalid","receiver@example.invalid","Evening briefing"]
            scope,writer,fields=c.output_options(args)
            assert not scope
            out=[]
            writer.write_output=out.append
            assert c.emit_result(z,writer,fields)==0 and out==[artifact]
            assert c.output_options(["--all-mail",*args])[0]
            assert c.output_options([])==(False,None,None) and c.output_options(["--all-mail"])==(True,None,None)
            for bad in (["--send"],args[:-1],[*args,"--all-mail"],["--all-mail","--all-mail"],[args[0],args[1],"bad",args[3]],[*args[:3],"=?UTF-8?Q?bad?="]):
                try:c.output_options(bad)
                except ValueError:pass
                else:raise AssertionError("bad preview arguments accepted")
            print("PASS explicit preview output and flag order preserve default JSON and reject malformed options")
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
            with contextlib.redirect_stderr(io.StringIO()):
                assert c.emit_result(z,writer,fields)==3 and out==[artifact]
            print("PASS independently empty and rechecked mailboxes are explicit no-op")
            one.imap_payload=raw.replace(b"Content-Type: text/plain",b"Content-Type: multipart/mixed; boundary=missing")
            z=c.collect(rules,req,fetch,lambda:cutoff+1)
            assert z["collection"]["body_unavailable"]==1 and z["coverage"]["care_groups"]==1 and "[Unverified] Appointment tomorrow" in z["brief"]["plain"]
            try:c.emit_result(z,writer,fields)
            except ValueError:pass
            else:raise AssertionError("unavailable body accepted by artifact path")
            assert out==[artifact]
            one.imap_payload=raw
            print("PASS unavailable-body metadata blocks direct MIME output")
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
            # All Mail is explicit, no mixed-folder enumeration. The fixture
            # refuses an INBOX selection when the test declares archived mail.
            names={"one":"[Gmail]/Tous les messages","two":"[Gmail]/Alle Nachrichten"}
            for alias,server in servers.items():
                server.required_folder=names[alias].encode()
                server.list_response=b'* LIST (\\All) "/" "'+server.required_folder+b'"\r\n'
                server.imap_commands.clear()
            two.internaldate=b"22-Dec-2026 09:15:00 -0700"
            one.imap_payload=raw.replace(b"Appointment tomorrow",b"Appointment archived")
            all_calls=[]
            def all_fetch(alias,op,*args,folder=None):
                all_calls.append((alias,op,folder))
                params=[str(here.parent/"mail-fetch")]
                if folder is not None:params+=["--all-mail",folder]
                p=subprocess.run(params+["--fixture",str(servers[alias].server_address[1]),str(cert),op,*map(str,args)],input=mock.PASSWORD+b"\n",capture_output=True,timeout=25)
                if p.returncode:raise c.Incomplete("All Mail fixture failed")
                return p.stdout
            z=c.collect(rules,req,all_fetch,lambda:cutoff+1,all_mail=True)
            assert z["collection"]["mailbox_scope"]=="gmail_all_special_use_only" and z["collection"]["candidate_uids"]==2 and z["coverage"]["expected"]==1 and "Appointment archived" in z["brief"]["plain"]
            assert all_calls[:2]==[("one","discover-all",None),("two","discover-all",None)]
            assert all(folder==names[a] for a,op,folder in all_calls[2:]) and not any(a=="two" and o=="read" for a,o,_ in all_calls)
            assert all(args.strip(b'"')==names[a].encode() for a,server in servers.items() for action,args in server.imap_commands if action in (b"SELECT",b"EXAMINE"))
            assert c.scoped_alias("one",names["one"]) not in ("one",c.scoped_alias("two",names["one"]),c.scoped_alias("one",names["two"]))
            _,writer_all,fields_all=c.output_options(["--all-mail",*args])
            writer_all.write_output=out.append
            assert c.emit_result(z,writer_all,fields_all)==0
            assert "Appointment archived" in BytesParser(policy=policy.default).parsebytes(out[-1]).get_body(preferencelist=("plain",)).get_content()
            print("PASS explicit All Mail preview retains archived notice")
            print("PASS distinct localized All Mail scopes reconcile archived notice without INBOX read; bounded scope-specific identity")
            def reject_all(fetcher,request=req):
                try:c.collect(rules,request,fetcher,lambda:cutoff+1,all_mail=True)
                except (ValueError,KeyError):return
                raise AssertionError("invalid All Mail accepted")
            calls_before=len(all_calls)
            reject_all(all_fetch,dict(req,greeting=""))
            assert len(all_calls)==calls_before
            def missing(a,o,*args,folder=None):
                return b"" if a=="two" and o=="discover-all" else all_fetch(a,o,*args,folder=folder)
            reject_all(missing)
            n=0
            def rename(a,o,*args,folder=None):
                global n
                if a=="one" and o=="search":
                    n+=1
                    if n==2:one.list_response=b'* LIST (\\All) "/" "Different name"\r\n'
                return all_fetch(a,o,*args,folder=folder)
            reject_all(rename)
            print("PASS absent All Mail, invalid preflight and renamed folder on reconciliation fail closed")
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

    # Invalid header must be rejected before opening even the rules config.
    argv=sys.argv
    config=c.ruleslib.config
    def forbidden(*a,**kw):raise AssertionError("configuration opened before header preflight")
    try:
        c.ruleslib.config=forbidden
        sys.argv=["collect.py","unused","unused","--preview-message","mail@example.invalid","bad","Subject"]
        with contextlib.redirect_stderr(io.StringIO()):
            assert c.main()==2
    finally:
        sys.argv=argv
        c.ruleslib.config=config
    print("PASS invalid preview header rejected before config or mailbox access")

    # Deterministic synthetic CLI process: native transport is never called.
    # Test both output branches with a closed pipe and a full device.
    cli = """
import importlib.util,sys
spec=importlib.util.spec_from_file_location("collector",sys.argv[1])
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
sys.argv=[sys.argv[1],"unused","unused",*sys.argv[2:]]
c.ruleslib.config=lambda *a: {}
c.collect=lambda *a,**k: {"authorization":"offline_preview_only","collection":{"body_unavailable":0},"enumeration":{"window":{"end":1798131600}},"brief":{"action":"render","characters":5,"words":1,"plain":"Hello","html":"Hello"}}
sys.exit(c.main())
"""
    for flags,expected in (([],b"mail collection incomplete; no result emitted\n"), (args,b"mail preview rejected; no complete artifact\n")):
        cmd=[sys.executable,"-c",cli,str(here/"collect.py"),*flags]
        okay=subprocess.run(cmd,input=b"{}",capture_output=True,timeout=15)
        assert okay.returncode==0 and okay.stdout and not okay.stderr
        if not flags:assert json.loads(okay.stdout)["brief"]["plain"]=="Hello"
        else:assert BytesParser(policy=policy.default).parsebytes(okay.stdout)["X-WSP-Preview"]=="offline-only"
        def fail(fd):
            p=subprocess.run(cmd,input=b"{}",stdout=fd,stderr=subprocess.PIPE,timeout=15)
            assert p.returncode==2 and p.stderr==expected
        rd,wr=os.pipe();os.close(rd)
        try:fail(wr)
        finally:os.close(wr)
        if pathlib.Path("/dev/full").exists():
            with open("/dev/full","wb") as full:fail(full)
    print("PASS both collector CLI output modes return fixed error on closed pipe and full output")
