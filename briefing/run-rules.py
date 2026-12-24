#!/usr/bin/env python3
"""Validate one private rules/config envelope before handing it to native jq.
No network, logging of private data, duplicate JSON keys or credentials in argv.
"""
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

MAX_CONFIG = 256 * 1024
MAX_INPUT = 4 * 1024 * 1024

def pairs(items):
    result = {}
    for k,v in items:
        if k in result:
            raise ValueError("duplicate JSON key")
        result[k]=v
    return result

def reject_constant(_):
    raise ValueError("invalid JSON constant")

def parse(raw):
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=reject_constant)

def config(path,mode):
    fd=os.open(path,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_size>MAX_CONFIG:
            raise ValueError("unsafe private rules file")
        data=f.read(MAX_CONFIG+1)
    if len(data)>MAX_CONFIG: raise ValueError("oversized rules")
    rules=parse(data)
    if not isinstance(rules,dict) or set(rules)!=({"sources"} if mode=="scope" else {"healthcare","priority"}):
        raise ValueError("rules schema")
    return rules

def main():
    if len(sys.argv)!=3 or sys.argv[1] not in ("digest","classify","scope"):
        return 2
    try:
        rules=config(sys.argv[2],sys.argv[1])
        raw=sys.stdin.buffer.read(MAX_INPUT+1)
        if len(raw)>MAX_INPUT: raise ValueError("input limit")
        env=parse(raw)
        if not isinstance(env,dict) or set(env)!={"messages"}:
            raise ValueError("input schema")
        env["rules"]=rules
        directory=Path(__file__).resolve().parent
        program={"digest":"digest-rank.jq","classify":"classify-rank.jq","scope":"scope.jq"}[sys.argv[1]]
        payload=json.dumps(env,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
        proc=subprocess.run(["jq","-sce","-L",str(directory),"-f",str(directory/program)],
                            input=payload,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=15)
        if proc.returncode!=0: raise ValueError("rule evaluation")
        sys.stdout.buffer.write(proc.stdout);sys.stdout.buffer.flush()
    except (ValueError,OSError,UnicodeError,RecursionError,subprocess.TimeoutExpired):
        print("mail rules/input rejected; no result emitted",file=sys.stderr)
        return 2
    return 0

if __name__=="__main__":
    sys.exit(main())
