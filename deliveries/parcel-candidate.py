#!/usr/bin/env python3
"""One private parcel-email candidate, never a live tracking result or dispatch."""
import datetime as dt
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
from email.parser import BytesParser
from email.policy import default

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("parcel_mime", HERE/"normalize-mail.py")
mime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mime)
ADDRESS = re.compile(r"[A-Za-z0-9._+%-]+@[A-Za-z0-9.-]+")
MONTHS = "January February March April May June July August September October November December".split()
DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
FXCLOCK = r"(?:[1-9]|1[0-2]):[0-5][0-9](?:am|pm)"
CLOCK = r"(?:[1-9]|1[0-2]):[0-5][0-9]\s*(?:am|pm)"
DATE = r"(?:[A-Za-z]+,? )?(?:[A-Za-z]+ [0-9]{1,2}, [0-9]{4}|[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2})"
DATE_LINE = re.compile(r"^(?:scheduled delivery|estimated delivery(?: date)?|expected delivery(?: date)?)\s*:?\s*(.*)$", re.I)
WINDOW_LINE = re.compile(r"^(?:delivery window|estimated delivery window|estimated between)\s*:?\s*(.*)$", re.I)
ACTUAL_LINE = re.compile(r"^(?:delivered date|delivered at)\s*:?\s*(.*)$", re.I)
USPS_SUBJECT = re.compile(r"^USPS(?:®)? Expected Delivery by ("+DATE+r")(?: arriving by ("+CLOCK+r"))? ([0-9]{22})$", re.I)

class Invalid(ValueError):
    pass

def safe_text(s, limit):
    if not isinstance(s,str) or not s or len(s.encode("utf-8"))>limit or any(unicodedata.category(c) in ("Cc","Cf","Cs","Zl","Zp") for c in s):
        raise Invalid("field")
    return s

def iso_date(text):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",text):
        raise Invalid("date")
    day=dt.date.fromisoformat(text)
    if not 1970<=day.year<=2099:raise Invalid("year")
    return day

def local_date(text):
    text=text.strip()
    weekday=None
    head,sep,tail=text.partition(" ")
    words={x.casefold():i for i,day in enumerate(DAYS) for x in (day,day[:3])}
    if sep and head.rstrip(",").casefold() in words:
        weekday=words[head.rstrip(",").casefold()]
        text=tail
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",text):
        day=iso_date(text)
    elif re.fullmatch(r"[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}",text):
        m,d,y=map(int,text.split("/"));day=dt.date(y,m,d)
    else:
        match=re.fullmatch(r"([A-Za-z]+) ([0-9]{1,2}), ([0-9]{4})",text)
        if not match:raise Invalid("date layout")
        name,d,y=match.groups()
        names={x.casefold():i+1 for i,month in enumerate(MONTHS) for x in (month,month[:3])}
        if name.casefold() not in names:raise Invalid("month")
        day=dt.date(int(y),names[name.casefold()],int(d))
    if not 1970<=day.year<=2099 or weekday is not None and day.weekday()!=weekday:
        raise Invalid("date consistency")
    return day

def local_time(text):
    match=re.fullmatch(r"([1-9]|1[0-2]):([0-5][0-9])\s*(am|pm)",text.strip(),re.I)
    if not match:raise Invalid("time")
    h,m,period=match.groups()
    return f"{int(h)%12+(12 if period.lower()=='pm' else 0):02d}:{m}:00"

def explicit_zone_suffix(text):
    # Don't drop an unqualified offset, zone abbreviation or IANA zone.
    # Uppercase short tokens may also be ordinary next-line labels; fail
    # closed rather than silently treating a possible zone as local time.
    return bool(re.match(r"\s*(?:[+\-−][0-9]|(?:UTC|GMT|[ECMPAH][SD]?T|AK[SD]T|CET|CEST|BST|IST)\b|[A-Za-z_]+/[A-Za-z_]+)",text,re.I)
                or re.match(r"\s+[A-Z]{2,5}\b",text))

def sole(values):
    unique=set(values)
    if len(unique)>1:raise Invalid("conflicting estimates")
    return next(iter(unique),None)

def fields_for_other(carrier,status,subject,text,message_date):
    # Only explicit, bounded formats; these are synthetic layouts pending
    # provider-specific validation. Never interpret an arbitrary date in prose.
    if carrier=="amazon":return None,None,None,None
    dates=[];windows=[];actual=[];deadline=[]
    subject_fold=subject.casefold()
    if carrier=="ups" and status=="scheduled" and message_date is not None:
        if subject_fold=="ups update: package scheduled for delivery today":
            dates.append(message_date)
        elif subject_fold=="ups update: package scheduled for delivery tomorrow":
            dates.append(message_date+dt.timedelta(days=1))
    if carrier=="usps":
        match=USPS_SUBJECT.fullmatch(subject)
        if not match:raise Invalid("USPS subject layout")
        dates.append(local_date(match.group(1)))
        if match.group(2):deadline.append(local_time(match.group(2)))
    lines=text.split("\n")
    if len(lines)>32768:raise Invalid("too many lines")
    for i,line in enumerate(lines):
        for pattern,kind in ((WINDOW_LINE,"window"),(ACTUAL_LINE,"actual"),(DATE_LINE,"date")):
            match=pattern.fullmatch(line)
            if not match:continue
            value=match.group(1).strip()
            if not value and i+1<len(lines):value=lines[i+1].strip()
            if kind=="date":
                dates.append(local_date(value))
            elif kind=="window":
                w=re.fullmatch(r"("+CLOCK+r")\s*(?:and|to|-|–)\s*("+CLOCK+r")",value,re.I)
                if not w:raise Invalid("window layout")
                start,end=map(local_time,w.groups())
                if end<=start:raise Invalid("cross midnight")
                windows.append((start,end))
            else:
                a=re.fullmatch(r"("+DATE+r")\s+("+CLOCK+r")",value,re.I)
                if not a:raise Invalid("actual layout")
                actual.append((local_date(a.group(1)),local_time(a.group(2))))
            break
    if status=="delivered":
        if not actual or dates or windows or deadline:raise Invalid("ambiguous actual")
        a=sole(actual)
        return a[0].isoformat(),None,a[0].isoformat()+"T"+a[1],None
    if actual:raise Invalid("actual contradicts status")
    day=sole(dates);window=sole(windows);by=sole(deadline)
    if (window or by) and not day or (window and by):raise Invalid("ambiguous window")
    if not day:return None,None,None,None
    if not 1970<=day.year<=2099:raise Invalid("year")
    stamp=day.isoformat()
    return stamp,({"start":stamp+"T"+window[0],"end":stamp+"T"+window[1]} if window else None),None,(stamp+"T"+by if by else None)

def candidate(raw,message_date,strict_subject=False):
    if not raw or len(raw)>mime.MAX_MESSAGE:raise Invalid("message size")
    message=BytesParser(policy=default).parsebytes(raw,headersonly=True)
    if message.defects or len(message.get_all("From",[]))!=1 or len(message.get_all("Subject",[]))!=1:
        raise Invalid("headers")
    sender=message["From"]
    subject=message["Subject"]
    if sender.defects or subject.defects or len(sender.addresses)!=1:raise Invalid("sender")
    address=safe_text(sender.addresses[0].addr_spec,254)
    title=safe_text(str(subject),2047)
    if not ADDRESS.fullmatch(address):raise Invalid("address")
    envelope=mime.normalize(raw)
    # Use the existing native filter with decoded, single-address headers.
    raw_filter=("From: "+address+"\nSubject: "+title+"\n\n"+envelope["text"]).encode("utf-8")
    p=subprocess.run([str(HERE.parent/"mail-filter")],input=raw_filter,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=5)
    if p.returncode==1 and not p.stdout:
        if strict_subject:
            domain=address.rsplit("@",1)[1].lower().rstrip(".")
            if any(domain==d or domain.endswith("."+d) for d in
                   ("fedex.com","ups.com","usps.com","amazon.com","dhl.com")):
                raise Invalid("unsupported carrier sender or subject")
        return None
    if p.returncode not in (0,1,2):raise OSError("native classifier failure")
    if p.returncode or not p.stdout.endswith(b"\n") or len(p.stdout)>1024:raise Invalid("native classifier")
    row=p.stdout[:-1].decode("utf-8").split("\t")
    if len(row)!=7 or row[3]!=address or row[6]!="verification_required":raise Invalid("native fields")
    carrier,status,partial,_,track,shipper,_=row
    if carrier not in ("fedex","ups","usps","amazon") or partial not in ("0","1") or status not in ("scheduled","in_transit","out_for_delivery","delivered","update"):
        raise Invalid("native candidate")
    if shipper:
        safe_text(shipper,159)
        if re.search(r"://|www\.|mailto:",shipper,re.I):raise Invalid("shipper link")
    # Never interpret an Amazon order ID as tracking.
    if track and not re.fullmatch({"fedex":r"[0-9]{12}","ups":r"1Z[A-Z0-9]{16}","usps":r"[0-9]{22}","amazon":r"(?!)"}[carrier],track,re.I|re.ASCII):
        raise Invalid("tracking shape")
    result={"carrier":carrier,"status_hint":status,"partial":partial=="1","email_sender":address,
            "shipment_sender_hint":shipper or None,"tracking_candidate":track.upper() or None,
            "sender_authentication":"not_verified","carrier_status":"not_checked",
            "verification_required":True,"date":None,"window":None,"delivered_local":None,
            "by_local":None,"time_basis":"destination_local_unverified","eta_state":"unresolved",
            "photo_candidates":[]}
    # Only the established FedEx parser has an explicit photo metadata hint.
    # No content on disk, no remote links, no assertion that a photo is proof.
    if carrier=="fedex":
        envelope["from"]=address
        q=subprocess.run(["jq","-ce","--arg","message_local_date",message_date.isoformat() if message_date is not None else "", "-f",str(HERE/"fedex-candidate.jq")],input=json.dumps(envelope,ensure_ascii=False).encode(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=5)
        if q.returncode not in (0,1,4,5):raise OSError("FedEx parser failure")
        if q.returncode:raise Invalid("FedEx strict candidate rejected")
        x=json.loads(q.stdout)
        if x["tracking"]!=track or x["partial"]!=result["partial"]:raise Invalid("FedEx disagreement")
        # Validate every explicit label, not just the matches captured by
        # jq. A malformed duplicate or contradictory actual/estimate is not
        # silently dropped, even when another well-formed value exists.
        flat=" ".join(envelope["text"].split())
        if re.search(r"\bDelivered at\b",flat,re.I) or status!="delivered" and re.search(r"\bDelivered Date\b",flat,re.I):
            raise Invalid("actual contradicts status")
        for label in re.finditer(r"(?:Estimated delivery date|Delivered Date)\b",flat,re.I):
            after=flat[label.end():]
            m=re.match(r"\s+([A-Za-z]{3},? [0-9]{1,2}/[0-9]{1,2}/[0-9]{4})(?![0-9])",after,re.I)
            if not m:raise Invalid("FedEx date label")
            day=local_date(m.group(1)).isoformat()
            if day!=x["date"]:raise Invalid("FedEx date mismatch")
            if label.group().casefold()=="delivered date":
                actual=re.match(r"\s+("+FXCLOCK+r")(?![A-Za-z0-9+:-])",after[m.end():],re.I)
                if not actual or explicit_zone_suffix(after[m.end()+actual.end():]) or day+"T"+local_time(actual.group(1))!=x["delivered_local"]:
                    raise Invalid("FedEx actual mismatch")
        if x["date"] is not None:iso_date(x["date"])
        windows=[]
        for label in re.finditer(r"\bEstimated between\b",flat,re.I):
            m=re.match(r"\s+("+FXCLOCK+r")\s+and\s+("+FXCLOCK+r")(?![A-Za-z0-9+:-])",flat[label.end():],re.I)
            if not m or explicit_zone_suffix(flat[label.end()+m.end():]):raise Invalid("FedEx window label")
            start,end=map(local_time,m.groups())
            if end<=start:raise Invalid("FedEx window order")
            windows.append((start,end))
        w=sole(windows)
        if w and status!="delivered" and x["date"]:
            if x["window"]!={"start":x["date"]+"T"+w[0],"end":x["date"]+"T"+w[1]}:
                raise Invalid("FedEx window disagreement")
        result.update(date=x["date"],window=x["window"],delivered_local=x["delivered_local"],
                      photo_candidates=x["photo_candidates"] if status=="delivered" else [])
    elif carrier!="amazon":
        try:
            date,window,actual,by=fields_for_other(carrier,status,title,envelope["text"],message_date)
        except ValueError:
            return result   # retain tracking candidate, never an inconsistent ETA
        result.update(date=date,window=window,delivered_local=actual,by_local=by)
    if any(result[k] is not None for k in ("date","window","delivered_local","by_local")):
        result["eta_state"]="email_candidate_not_carrier_verified"
    return result

def main():
    try:
        if len(sys.argv)!=2:raise Invalid("usage")
        day=iso_date(sys.argv[1])
        obj=candidate(sys.stdin.buffer.read(mime.MAX_MESSAGE+1),day)
        if obj is None:return 1
        print(json.dumps(obj,ensure_ascii=False,separators=(",",":")),flush=True)
        return 0
    except (ValueError,LookupError,UnicodeError,OSError,KeyError,TypeError,OverflowError,RecursionError,subprocess.TimeoutExpired):
        print("parcel candidate incomplete; no result emitted",file=sys.stderr)
        return 2
if __name__=="__main__":
    sys.exit(main())
