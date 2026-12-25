#!/usr/bin/env python3
"""Explicit read-only recent-mail collection; no sends, storage or scheduler."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent

def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

ruleslib = load_module("wsp_rules", HERE/"run-rules.py")
intake = load_module("wsp_intake", HERE.parent/"deliveries"/"intake.py")
MAX_UID = 2**32-1
MONTHS = ("Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec")
MAX_BODY = 2*1024*1024
MAX_SECONDS = 120

class Incomplete(ValueError):
    pass

def private_file(path, limit):
    fd = os.open(path, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        s = os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_uid != os.getuid() or stat.S_IMODE(s.st_mode) not in (0o400,0o600) or s.st_size>limit:
            raise Incomplete("private file")
        raw=f.read(limit+1)
    if len(raw)>limit:
        raise Incomplete("file limit")
    return raw

def accounts(path, aliases):
    cfg=ruleslib.parse(private_file(path, 32768))
    if not isinstance(cfg,dict) or set(cfg)!=set(aliases):
        raise Incomplete("account roster")
    out={}
    names=set()
    for alias in aliases:
        a=cfg[alias]
        if not isinstance(a,dict) or set(a)!={"account","password_file"}:
            raise Incomplete("account configuration")
        name,key=a["account"],a["password_file"]
        if not isinstance(name,str) or len(name)>254 or not re.fullmatch(r"[A-Za-z0-9+._-]+@[A-Za-z0-9._-]+",name) or name.casefold() in names:
            raise Incomplete("account identity")
        if not isinstance(key,str) or not os.path.isabs(key):
            raise Incomplete("password file path")
        raw=private_file(key,128)
        # Gmail app password; allow grouping spaces, no extra lines.
        if raw.endswith(b"\n"):
            raw=raw[:-1]
        if not re.fullmatch(rb"[A-Za-z0-9 \t]+",raw):
            raise Incomplete("password syntax")
        pw=raw.replace(b" ",b"").replace(b"\t",b"")
        if len(pw)!=16:
            raise Incomplete("password length")
        names.add(name.casefold())
        out[alias]=(name,pw+b"\n")
    return out

def native_fetch(config):
    deadline=time.monotonic()+MAX_SECONDS
    def fetch(alias, op, *args, folder=None):
        remaining=min(25, deadline-time.monotonic())
        if remaining<=0:
            raise Incomplete("collection deadline")
        account,password=config[alias]
        cmd=[str(HERE.parent/"mail-fetch")]
        if folder is not None:cmd+=["--all-mail",folder]
        cmd += [account,op,*map(str,args)]
        p=subprocess.run(cmd,input=password,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=remaining)
        if p.returncode or len(p.stdout)>MAX_BODY+256:
            raise Incomplete("native fetch unsuccessful")
        return p.stdout
    return fetch

def uid_number(raw):
    if not re.fullmatch(rb"[1-9][0-9]{0,9}",raw) or not 1<=int(raw)<=MAX_UID:
        raise Incomplete("UID value")
    return int(raw)

def search(raw):
    if not isinstance(raw,bytes) or len(raw)>16384 or not raw.endswith(b"\n"):
        raise Incomplete("search framing")
    lines=raw[:-1].split(b"\n")
    if not lines or not lines[0].startswith(b"UIDVALIDITY ") or len(lines)>513:
        raise Incomplete("search header")
    generation=uid_number(lines[0][len(b"UIDVALIDITY "):])
    uids=[uid_number(line) for line in lines[1:]]
    if len(uids)!=len(set(uids)):
        raise Incomplete("duplicate UID")
    return generation, sorted(uids)

def receipt(raw, generation, uid, lower, upper):
    obj=ruleslib.parse(raw)
    if not isinstance(obj,dict) or set(obj)!={"uidvalidity","uid","received_epoch"} or any(type(v) is not int for v in obj.values()) or obj["uidvalidity"]!=generation or obj["uid"]!=uid or not max(0,lower)<=obj["received_epoch"]<=upper:
        raise Incomplete("receipt metadata")
    return obj

def body_frame(raw, metadata):
    if not isinstance(raw,bytes) or len(raw)>MAX_BODY+256:
        raise Incomplete("body frame limit")
    head,sep,body=raw.partition(b"\n")
    if not sep or len(head)>=256:
        raise Incomplete("body frame")
    frame=ruleslib.parse(head)
    if not isinstance(frame,dict) or set(frame)!={"uidvalidity","uid","received_epoch","bytes"} or any(type(v) is not int for v in frame.values()) or any(frame[k]!=v for k,v in metadata.items()) or not 1<=frame["bytes"]<=MAX_BODY or frame["bytes"]!=len(body):
        raise Incomplete("body metadata mismatch")
    return body

def message(raw, metadata, alias):
    body=body_frame(raw,metadata)
    normalized=intake.normalize_envelope(body,alias,metadata["uidvalidity"],metadata["uid"],metadata["received_epoch"])
    return normalized["message"],normalized["body_state"]

def all_folder(raw):
    if not isinstance(raw,bytes) or not re.fullmatch(rb"[A-Za-z0-9 ._/&+,\[\]()=\-]{1,255}\n",raw) or raw[:-1].lower() in (b"inbox",b".",b".."):
        raise Incomplete("All Mail folder")
    return raw[:-1].decode("ascii")

def scoped_alias(alias,folder):
    return hashlib.sha256(("gmail_all\0"+alias+"\0"+folder).encode("ascii")).hexdigest()

def enumerate_messages(aliases,end,fetch,clock,consume,all_mail=False):
    start,coarse,lower,upper=ruleslib.ledger_window(end)
    # Discover every All Mail scope before enumerating; pin the name
    # through all subsequent native operations. Preserve existing INBOX IDs.
    folders={}
    identities={a:a for a in aliases}
    if all_mail:
        now=clock()
        if type(now) is not int or now<end:raise Incomplete("future cutoff")
        for alias in aliases:
            folders[alias]=all_folder(fetch(alias,"discover-all"))
            identities[alias]=scoped_alias(alias,folders[alias])
    original={v:k for k,v in identities.items()}
    if len(original)!=len(aliases):raise Incomplete("scope identity collision")
    def scoped_fetch(alias,op,*args):
        if all_mail:return fetch(alias,op,*args,folder=folders[alias])
        return fetch(alias,op,*args)
    date=f"{coarse.day:02d}-{MONTHS[coarse.month-1]}-{coarse.year:04d}"
    enumerations=[]
    count=0
    # Enumerate every configured mailbox independently before inspecting bodies.
    for alias in aliases:
        before=clock()
        if type(before) is not int or before<end:
            raise Incomplete("future cutoff")
        generation,uids=search(scoped_fetch(alias,"search",date))
        after=clock()
        if type(after) is not int or after<before:
            raise Incomplete("search timing")
        count+=len(uids)
        if count>512:
            raise Incomplete("aggregate UID limit")
        enumerations.append(dict(mailbox=identities[alias], search_since=coarse.isoformat(),
            search_started_epoch=before,search_completed_epoch=after,complete=True,
            uidvalidity=generation,uids=uids,metadata=[]))
    for row in enumerations:
        alias,generation=original[row["mailbox"]],row["uidvalidity"]
        for uid in row["uids"]:
            meta=receipt(scoped_fetch(alias,"metadata",generation,uid),generation,uid,lower,upper)
            row["metadata"].append(meta)
            # Never request bodies outside the exact receipt window.
            if start<=meta["received_epoch"]<end:
                consume(body_frame(scoped_fetch(alias,"read",generation,uid),meta),meta,identities[alias])
    # Re-enumeration is deliberately strict: if the coarse candidate set
    # changes at any point, the batch is incomplete, not a successful no-op.
    for row in enumerations:
        if search(scoped_fetch(original[row["mailbox"]],"search",date))!=(row["uidvalidity"],row["uids"]):
            raise Incomplete("mailbox changed")
    return enumerations,identities,count

def collect(rules, request, fetch, clock, all_mail=False):
    if not isinstance(request,dict) or set(request)!={"end","date","greeting","signature","records"}:
        raise Incomplete("request schema")
    end=request["end"]
    start,coarse,lower,upper=ruleslib.ledger_window(end)
    aliases=ruleslib.mailbox_roster(rules)
    # Validate source rules and every non-mail brief field before any
    # credential access or mailbox operation. Empty preview is discarded.
    preflight={k:request[k] for k in ("date","greeting","signature","records")}
    preflight.update(window={"start":start,"end":end},expected_ids=[],messages=[])
    ruleslib.preview(HERE,{"sources":rules["sources"]},preflight,max_seconds=49*3600)
    messages=[]
    body_unavailable=0
    def consume(body,meta,alias):
        nonlocal body_unavailable
        normalized=intake.normalize_envelope(body,alias,meta["uidvalidity"],meta["uid"],meta["received_epoch"])
        messages.append(normalized["message"])
        body_unavailable+=int(normalized["body_state"]=="unavailable")
    enumerations,identities,count=enumerate_messages(aliases,end,fetch,clock,consume,all_mail)
    env=dict(request,enumerations=enumerations,messages=messages)
    scoped_rules=dict(rules,mailboxes=list(identities.values()))
    result=ruleslib.parse(ruleslib.ledger_preview(HERE,scoped_rules,env))
    result["collection"]={"evidence":"native_read_only_rechecked_not_provider_qualified",
                          "mailbox_scope":"gmail_all_special_use_only" if all_mail else "gmail_inbox_only",
                          "mailboxes_rechecked":len(enumerations),"candidate_uids":count,"body_unavailable":body_unavailable}
    return result

def output_options(args):
    all_mail=bool(args and args[0]=="--all-mail")
    if all_mail:args=args[1:]
    if not args:return all_mail,None,None
    if len(args)!=4 or args[0]!="--preview-message":
        raise Incomplete("usage")
    message=load_module("wsp_brief_message", HERE/"brief-message.py")
    message.headers(*args[1:])
    return all_mail,message,args[1:]

def emit_result(result,message,headers):
    if message is None:
        ruleslib.write_output((json.dumps(result,ensure_ascii=False,separators=(",",":"))+"\n").encode("utf-8"))
        return 0
    artifact=message.render(result,*headers)
    if artifact is None:
        print("brief message: no-op; no artifact",file=sys.stderr)
        return 3
    message.write_output(artifact)
    return 0

def main():
    message=None
    try:
        if len(sys.argv)<3:
            raise Incomplete("usage")
        all_mail,message,headers=output_options(sys.argv[3:])
        rules=ruleslib.config(sys.argv[1],"ledger")
        raw=sys.stdin.buffer.read(ruleslib.MAX_INPUT+1)
        if len(raw)>ruleslib.MAX_INPUT:
            raise Incomplete("input limit")
        request=ruleslib.parse(raw)
        # Defer private credential access until after collect's input
        # preflight, then validate every mailbox before the first read.
        transport=None
        def fetch(alias,op,*args,folder=None):
            nonlocal transport
            if transport is None:
                transport=native_fetch(accounts(sys.argv[2],ruleslib.mailbox_roster(rules)))
            return transport(alias,op,*args,folder=folder)
        result=collect(rules,request,fetch,lambda:int(time.time()),all_mail=all_mail)
        return emit_result(result,message,headers)
    except (ValueError,OSError,UnicodeError,RecursionError,KeyError,TypeError,OverflowError,subprocess.TimeoutExpired):
        print("mail collection incomplete; no result emitted" if message is None else "mail preview rejected; no complete artifact",file=sys.stderr)
        return 2

if __name__=="__main__":
    sys.exit(main())
