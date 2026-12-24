#!/usr/bin/env python3
"""Bounded read-only MIME decode; no network, attachment writes, or authenticity claims.
Emit normalized text and attachment metadata separately. Never execute or load HTML."""
import email.policy
from email.parser import BytesParser
from html.parser import HTMLParser
import json
import sys

MAX_MESSAGE = 2 * 1024 * 1024
MAX_TEXT = 512 * 1024
MAX_PARTS = 64
class HTMLText(HTMLParser):
    block = frozenset("p div br tr td th li h1 h2 h3 h4 table section article".split())
    hidden = frozenset(("script","style","head","noscript","template"))
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out=[]
        self.skip=[]
        self.length=0
    def append(self, s):
        self.length += len(s)
        if self.length > MAX_TEXT: raise ValueError("text too large")
        self.out.append(s)
    def handle_starttag(self, tag, attrs):
        attributes=dict(attrs)
        style=(attributes.get("style") or "").lower().replace(" ","").replace("\t","").replace("\n","")
        hidden=(tag in self.hidden or "hidden" in attributes or
                "display:none" in style or "visibility:hidden" in style)
        void=tag in ("area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr")
        if hidden or self.skip:
            if not void: self.skip.append(tag)
        elif tag in self.block: self.append("\n")
    def handle_endtag(self, tag):
        if self.skip:
            if tag==self.skip[-1]: self.skip.pop()
            elif tag in self.skip: raise ValueError("malformed hidden subtree")
        elif tag in self.block: self.append("\n")
    def handle_data(self, data):
        if not self.skip: self.append(data)
def normalize(data):
    if not data or len(data)>MAX_MESSAGE: raise ValueError("message size")
    msg=BytesParser(policy=email.policy.default).parsebytes(data)
    if len(msg.get_all("From",[]))!=1 or len(msg.get_all("Subject",[]))!=1:
        raise ValueError("ambiguous headers")
    texts={"text/plain":[],"text/html":[]}
    attachments=[]
    for i,part in enumerate(msg.walk()):
        if i>=MAX_PARTS or part.defects: raise ValueError("malformed/oversize MIME")
        typ=part.get_content_type()
        if typ=="message/rfc822": raise ValueError("embedded message not supported")
        disposition=part.get_content_disposition()
        filename=part.get_filename()
        if part.is_multipart():
            if filename or disposition=="attachment": raise ValueError("attached multipart container")
            continue
        payload=part.get_payload(decode=True)
        if payload is None: raise ValueError("bad MIME body")
        if part.defects: raise ValueError("malformed transfer encoding")
        if filename or disposition=="attachment" or typ not in texts:
            attachments.append({"type":typ,"size":len(payload),"disposition":disposition,
                                "is_image":typ.startswith("image/"),"proof_verified":False})
            continue
        if len(payload)>MAX_TEXT: raise ValueError("text part size")
        text=payload.decode(part.get_content_charset() or "ascii",errors="strict")
        if typ=="text/html":
            parser=HTMLText();parser.feed(text);parser.close()
            if parser.skip: raise ValueError("unclosed hidden content")
            text="".join(parser.out)
        lines=[" ".join(x.split()) for x in text.splitlines()]
        texts[typ].append("\n".join(x for x in lines if x))
    # Never pick a preferred body from multiple independent alternatives silently.
    if any(len(v)>1 for v in texts.values()): raise ValueError("ambiguous body")
    if texts["text/plain"] and texts["text/html"]:
        # Narrow adapter: fail closed on unequal normalized alternatives rather than
        # silently trusting one. Real alternative reconciliation remains separate.
        if " ".join(texts["text/plain"][0].split()) != " ".join(texts["text/html"][0].split()):
            raise ValueError("conflicting MIME alternatives")
    body=(texts["text/plain"] or texts["text/html"])
    if not body: raise ValueError("missing text")
    if sum(map(len,body))>MAX_TEXT: raise ValueError("text size")
    # Header/body are candidates only; DKIM trust is determined outside this parser.
    return {"from":str(msg["From"]),"subject":str(msg["Subject"]),
            "text":body[0],"attachments":attachments,"verification_required":True}
if __name__=="__main__":
    try:
        result=normalize(sys.stdin.buffer.read(MAX_MESSAGE+1))
        print(json.dumps(result,ensure_ascii=False,separators=(",",":")))
        sys.stdout.flush()
    except (ValueError, LookupError, UnicodeError, OSError, RecursionError) as e:
        print("MIME normalization failed",file=sys.stderr)
        sys.exit(2)
