"""Local fixture only; Python is not part of the C client or deployment."""
import base64
import pathlib
import socketserver
import ssl
import subprocess
import tempfile
import threading

PASSWORD = b'abcdefghijklmnop'  # synthetic, not an account credential
AUTH = b'\0mock@example.invalid\0' + PASSWORD
MAIL = b'From: sender@example.invalid\r\nSubject: Mock parcel delivery\r\n\r\nTracking fixture: 123456789\r\n'

class TLSFixture(socketserver.TCPServer):
    allow_reuse_address = True
    def __init__(self, handler, context):
        self.context = context
        self.messages = []
        self.authenticated = 0
        self.imap_payload=MAIL
        self.seen=False
        self.imap_commands=[]
        self.required_folder=None
        self.list_ok=True
        self.disconnect_after_list=False
        self.list_response=b'* LIST (\\HasNoChildren \\All) "/" "[Gmail]/Courrier"\r\n'
        self.examine_ok=True
        self.uidvalidity=1
        self.search_response=b"* SEARCH 1 2 3\r\n"
        self.false_readonly=False
        self.returned_uid="1"
        self.internaldate=b"24-Dec-2026 09:15:00 -0700"
        self.metadata_duplicate=False
        self.omit_uid=False
        self.change_epoch=False
        self.disconnect_after_examine=False
        super().__init__(('127.0.0.1', 0), handler)
    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(4)
        try:
            return self.context.wrap_socket(sock, server_side=True), addr
        except Exception:
            sock.close()
            raise

class Fixture(socketserver.StreamRequestHandler):
    def send(self, line):
        self.wfile.write(line); self.wfile.flush()
    def line(self):
        return self.rfile.readline(65536).rstrip(b'\r\n')
    def auth(self, encoded):
        try: ok = base64.b64decode(encoded, validate=True) == AUTH
        except ValueError: ok = False
        if ok: self.server.authenticated += 1
        return ok

class IMAP(Fixture):
    def handle(self):
        self.send(b'* OK Local mock IMAP\r\n')
        authorized = False
        read_only = False
        while True:
            line = self.line()
            if not line: return
            parts = line.split(b' ', 2); tag, action = parts[:2]; action = action.upper()
            args = parts[2] if len(parts) > 2 else b''
            if action!=b'AUTHENTICATE': self.server.imap_commands.append((action,args))
            if action == b'CAPABILITY':
                self.send(b'* CAPABILITY IMAP4rev1 AUTH=PLAIN SASL-IR\r\n'+tag+b' OK CAPABILITY\r\n')
            elif action == b'AUTHENTICATE' and args.startswith(b'PLAIN'):
                payload = args.split(b' ',1)
                if len(payload) == 1: self.send(b'+ \r\n'); encoded = self.line()
                else: encoded = payload[1]
                authorized = self.auth(encoded)
                self.send(tag+(b' OK authenticated\r\n' if authorized else b' NO authentication failed\r\n'))
            elif action == b'LIST' and authorized:
                try:self.send(self.server.list_response+tag+(b' OK list complete\r\n' if self.server.list_ok else b' NO list refused\r\n'))
                except (BrokenPipeError,ConnectionResetError,ssl.SSLError):return
                if self.server.disconnect_after_list:return
            elif action in (b'SELECT', b'EXAMINE') and authorized:
                if self.server.required_folder is not None and args.strip(b'"')!=self.server.required_folder:
                    self.send(tag+b' NO unexpected folder\r\n');continue
                read_only=action==b'EXAMINE' and self.server.examine_ok
                mode=b'READ-ONLY' if read_only else b'READ-WRITE'
                if action==b'EXAMINE' and self.server.false_readonly:
                    read_only=False
                    self.send(b'* OK [UIDVALIDITY 1] status mentions [READ-ONLY]\r\n')
                    mode=b'READ-WRITE'
                self.send(b'* 1 EXISTS\r\n* 0 RECENT\r\n* OK [UIDVALIDITY '+str(self.server.uidvalidity).encode()+b'] stable\r\n* OK [UIDNEXT 2] next\r\n'+tag+b' OK ['+mode+b'] selected\r\n')
                if action==b'EXAMINE' and self.server.disconnect_after_examine:return
            elif action == b'UID' and args.upper().startswith(b'SEARCH SINCE ') and authorized:
                if not read_only:
                    self.send(tag+b' NO readonly required\r\n')
                else:self.send(self.server.search_response+tag+b' OK SEARCH completed\r\n')
            elif action == b'UID' and args.upper()==b'FETCH 1 (UID INTERNALDATE)' and authorized:
                if not read_only:
                    self.send(tag+b' NO readonly required\r\n')
                else:
                    row=b'* 1 FETCH (UID '+self.server.returned_uid.encode()+b' INTERNALDATE "'+self.server.internaldate+b'")\r\n'
                    self.send(row+(row if self.server.metadata_duplicate else b'')+tag+b' OK metadata complete\r\n')
            elif action == b'UID' and args.upper().startswith(b'FETCH 1') and authorized:
                if not read_only and b'BODY.PEEK' not in args.upper(): self.server.seen=True
                payload=self.server.imap_payload
                try:
                    uid=b'' if self.server.omit_uid else b'UID '+self.server.returned_uid.encode()+b' '
                    changed=b'* OK [UIDVALIDITY 2] reset\r\n' if self.server.change_epoch else b''
                    self.send(b'* 1 FETCH ('+uid+b'BODY[] {'+str(len(payload)).encode()+b'}\r\n'+payload+b')\r\n'+changed+tag+b' OK FETCH complete\r\n')
                except (BrokenPipeError, ConnectionResetError, ssl.SSLError):return
            elif action == b'LOGOUT':
                self.send(b'* BYE\r\n'+tag+b' OK LOGOUT\r\n'); return
            else: self.send(tag+b' NO unsupported or unauthorized fixture command\r\n')

class SMTP(Fixture):
    def handle(self):
        self.send(b'220 mock.example.invalid ESMTP fixture\r\n')
        authorized = False; sender = False; recipient = False
        while True:
            line = self.line()
            if not line: return
            upper=line.upper()
            if upper.startswith(b'EHLO '): self.send(b'250-mock.example.invalid\r\n250-AUTH PLAIN\r\n250 SIZE 65536\r\n')
            elif upper.startswith(b'AUTH PLAIN'):
                payload=line.split(b' ',2)
                if len(payload)==2: self.send(b'334 \r\n'); encoded=self.line()
                else: encoded=payload[2]
                authorized=self.auth(encoded)
                self.send(b'235 Authentication successful\r\n' if authorized else b'535 Authentication failed\r\n')
            elif upper.startswith(b'MAIL FROM:<MOCK@EXAMPLE.INVALID>') and authorized:
                sender=True; self.send(b'250 OK\r\n')
            elif upper.startswith(b'RCPT TO:<RECEIVER@EXAMPLE.INVALID>') and sender:
                recipient=True; self.send(b'250 OK\r\n')
            elif upper==b'DATA' and recipient:
                self.send(b'354 End with dot\r\n'); data=bytearray()
                while True:
                    part=self.rfile.readline(65536)
                    if not part: return
                    if part==b'.\r\n': break
                    data.extend(part)
                    if len(data)>65536: self.send(b'552 too large\r\n'); return
                self.server.messages.append(bytes(data)); self.send(b'250 accepted into mock memory only\r\n')
            elif upper==b'QUIT': self.send(b'221 Bye\r\n'); return
            else: self.send(b'503 unsupported or unauthorized fixture command\r\n')

def main():
    with tempfile.TemporaryDirectory() as tmp:
        cert=pathlib.Path(tmp)/'test-ca.pem'; key=pathlib.Path(tmp)/'test-key.pem'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-keyout',str(key),'-out',str(cert),'-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); context.load_cert_chain(cert,key)
        with TLSFixture(IMAP,context) as imap, TLSFixture(SMTP,context) as smtp:
            for s in (imap,smtp): threading.Thread(target=s.serve_forever,daemon=True).start()
            def run(mode,s,password=PASSWORD,ca=cert):
                p=subprocess.run(['./mock-mail',mode,str(s.server_address[1]),str(ca)],input=password+b'\n',capture_output=True,timeout=12)
                assert PASSWORD not in (p.stdout+p.stderr), 'synthetic credential leaked'
                return p
            try:
                p=run('imap',imap); assert p.returncode==0 and p.stdout==MAIL, (p.returncode,p.stderr,p.stdout)
                print('PASS IMAPS TLS + mock app-password authentication + exact message fetch')
                assert not imap.seen
                print('PASS IMAP unread status preserved on read-only fixture')
                p=run('smtp',smtp); assert p.returncode==0 and len(smtp.messages)==1 and b'Mock message only.' in smtp.messages[0], (p.returncode,p.stderr)
                print('PASS SMTPS TLS + mock app-password authentication + delivery into fixture memory')
                p=run('imap',imap,b'wrongmockpassword'); assert p.returncode!=0 and not p.stdout
                p=run('smtp',smtp,b'wrongmockpassword'); assert p.returncode!=0 and len(smtp.messages)==1
                print('PASS incorrect mock credential rejected by both servers')
                p=run('imap',imap,ca=pathlib.Path(tmp)/'missing.pem'); assert p.returncode!=0 and not p.stdout
                print('PASS missing TLS trust file rejected')
                assert imap.authenticated==1 and smtp.authenticated==1
                print('PASS no credential in client outputs; no external recipient')
                imap.imap_payload=b'Z'*65536
                p=run('imap',imap);assert p.returncode==0 and len(p.stdout)==65536 and not imap.seen
                print('PASS exact 65536-byte bound')
                imap.imap_payload=b'Z'*65537
                p=run('imap',imap);assert p.returncode!=0 and not p.stdout and not imap.seen
                print('PASS oversized fetch fails with no partial output')
                imap.imap_payload=MAIL
                if pathlib.Path('/dev/full').exists():
                    with open('/dev/full','wb') as full:
                        p=subprocess.run(['./mock-mail','imap',str(imap.server_address[1]),str(cert)],input=PASSWORD+b'\n',stdout=full,stderr=subprocess.PIPE,timeout=12)
                    assert p.returncode!=0 and b'passed' not in p.stderr
                    print('PASS output flush failure propagated')
                # Production client is still exercised only against this synthetic TLS server.
                def run_fetch(op,arg,credential=PASSWORD,epoch='1'):
                    params=['./mail-fetch','--fixture',str(imap.server_address[1]),str(cert),op]+([epoch] if op in ('fetch','metadata','read') else [])+[arg]
                    return subprocess.run(params,input=credential+b'\n',capture_output=True,timeout=25)
                p=run_fetch('search','24-Dec-2026');assert p.returncode==0 and p.stdout==b'UIDVALIDITY 1\n1\n2\n3\n',(p.returncode,p.stdout,p.stderr)
                print('PASS native IMAP UID SEARCH on read-only TLS connection')

                folder=b"[Gmail]/Tous les messages &AMk-"
                response=b'* LIST (\\HasNoChildren) "/" "INBOX"\r\n* LIST () "/" "Research: 2026"\r\n* LIST (\\HasNoChildren \\aLl) "/" "'+folder+b'"\r\n'
                response=b'* LIST () "/" "Ben\'s docs"\r\n'+response
                imap.list_response=response
                def all_fetch(op,*params,name=folder):
                    cmd=['./mail-fetch']
                    if name is not None:cmd+=['--all-mail',name.decode()]
                    cmd+=['--fixture',str(imap.server_address[1]),str(cert),op,*params]
                    return subprocess.run(cmd,input=PASSWORD+b'\n',capture_output=True,timeout=25)
                imap.imap_commands.clear()
                found=all_fetch('discover-all',name=None)
                assert found.returncode==0 and found.stdout==folder+b'\n',found.stderr
                assert [a for a,_ in imap.imap_commands if a not in (b'CAPABILITY',b'LOGOUT')]==[b'LIST'],imap.imap_commands
                print('PASS native special-use discovery without a selected mailbox')
                imap.list_response=b'* LIST (\\All) "/" [Gmail]/AllMail\r\n'
                found=all_fetch('discover-all',name=None)
                assert found.returncode==0 and found.stdout==b'[Gmail]/AllMail\n',found.stderr
                imap.list_response=response
                print('PASS valid unquoted astring mailbox with closing bracket')
                imap.required_folder=folder
                imap.imap_commands.clear();before_auth=imap.authenticated
                fetched=all_fetch('read','1','1')
                assert fetched.returncode==0 and fetched.stdout.split(b'\n',1)[1]==MAIL and imap.authenticated==before_auth+1,(fetched.stderr,imap.imap_commands)
                commands=[(a,b) for a,b in imap.imap_commands if a not in (b'CAPABILITY',b'LOGOUT')]
                assert [a for a,_ in commands]==[b'LIST',b'SELECT',b'EXAMINE',b'UID',b'UID'],commands
                assert all(not a.startswith((b'STORE',b'EXPUNGE',b'CLOSE',b'APPEND',b'COPY',b'MOVE',b'DELETE')) for a,_ in commands)
                assert not imap.seen
                found=all_fetch('search','24-Dec-2026')
                assert found.returncode==0 and found.stdout==b'UIDVALIDITY 1\n1\n2\n3\n',found.stderr
                print('PASS localized All Mail name pinned; same authenticated connection, exact EXAMINE before reads')
                imap.required_folder=None
                for invalid in (b'',response+response,b'* LIST (\\All \\Noselect) "/" "Hidden"\r\n',b'* LIST (\\All) "/" "INBOX"\r\n',b'* LIST (\\All) "/" "bad%2Fname"\r\n',b'* LIST (\\All) "/" {4}\r\nmail\r\n',b'* LIST (\\All) "/" Bad unquoted\r\n',b'* LIST (\\All) "/" "."\r\n',b'* LIST (\\All) "/" "New Folder"\r\n',response+b'broken\r\n',response*2048, response+b'* LIST (\\Noselect) "/" "'+folder+b'"\r\n', b'* LIST (\\Noselect) "/" "'+folder+b'"\r\n'+response):
                    imap.list_response=invalid
                    imap.imap_commands.clear()
                    p=all_fetch('search','24-Dec-2026')
                    assert p.returncode!=0 and not p.stdout and not any(a in (b'SELECT',b'EXAMINE',b'UID') for a,_ in imap.imap_commands),(invalid,p.stdout,imap.imap_commands)
                imap.list_response=response
                imap.list_ok=False
                p=all_fetch('discover-all',name=None);assert p.returncode!=0 and not p.stdout
                imap.list_ok=True;imap.disconnect_after_list=True
                p=all_fetch('search','24-Dec-2026');assert p.returncode!=0 and not p.stdout
                imap.disconnect_after_list=False
                print('PASS tagged LIST failure and disconnect after LIST cannot authorize reads')
                print('PASS absent, ambiguous, unsafe, malformed, nonselectable and renamed All Mail fail before selection')
                import datetime,json
                expected=int(datetime.datetime(2026,12,24,16,15,tzinfo=datetime.timezone.utc).timestamp())
                p=run_fetch('metadata','1');assert p.returncode==0 and json.loads(p.stdout)=={"uidvalidity":1,"uid":1,"received_epoch":expected},(p.returncode,p.stdout,p.stderr)
                print('PASS native IMAP INTERNALDATE converts server offset, not Date header')
                imap.returned_uid="2";p=run_fetch('metadata','1');assert p.returncode!=0 and not p.stdout
                imap.returned_uid="1";imap.metadata_duplicate=True;p=run_fetch('metadata','1');assert p.returncode!=0 and not p.stdout
                imap.metadata_duplicate=False
                print('PASS wrong or duplicate metadata response rejected')
                imap.internaldate=b"30-Feb-2026 09:15:00 -0700";p=run_fetch('metadata','1');assert p.returncode!=0 and not p.stdout
                imap.internaldate=b"24-Dec-2026 09:15:00 -0761";p=run_fetch('metadata','1');assert p.returncode!=0 and not p.stdout
                imap.internaldate=b"24-Dec-2026 09:15:00 -0700"
                print('PASS malformed dates and offsets rejected')
                imap.imap_payload=MAIL
                before_auth=imap.authenticated
                p=run_fetch('read','1');line,raw=p.stdout.split(b'\n',1)
                assert p.returncode==0 and json.loads(line)=={"uidvalidity":1,"uid":1,"received_epoch":expected,"bytes":len(MAIL)} and raw==MAIL and imap.authenticated==before_auth+1,(p.returncode,p.stdout,p.stderr)
                print('PASS combined metadata/body frame uses one read-only authenticated connection')
                imap.change_epoch=True
                p=run_fetch('read','1');assert p.returncode!=0 and not p.stdout
                imap.change_epoch=False
                print('PASS combined epoch change fails before metadata or body output')
                from email.message import EmailMessage
                delivered=EmailMessage();delivered["From"]="FedEx Delivery Manager <TrackingUpdates@fedex.com>";delivered["Subject"]="Your shipment is out for delivery today 123456789012";delivered["Date"]="Thu, 01 Jan 1970 00:00:00 +0000"
                delivered.set_content("Scheduled delivery Estimated between 10:13am and 2:13pm Tracking ID 123456789012")
                imap.imap_payload=delivered.as_bytes()
                wire=run_fetch('read','1')
                intake=subprocess.run(['python3','deliveries/intake.py','--mailbox-id','synthetic','--framed'],input=wire.stdout,capture_output=True,timeout=5)
                assert wire.returncode==0 and intake.returncode==0,(wire.stderr,intake.stderr)
                obj=json.loads(intake.stdout);assert obj["sender_authentication"]=="not_verified" and obj["message"]["epoch"]==expected
                parcel=subprocess.run(["jq","-ce","--arg","message_local_date","2026-12-24","-f","deliveries/fedex-candidate.jq"],input=json.dumps(obj["delivery_input"]).encode(),capture_output=True,timeout=5)
                assert parcel.returncode==0 and json.loads(parcel.stdout)["verification_required"] and json.loads(parcel.stdout)["window"]["start"]=="2026-12-24T10:13:00",parcel.stderr
                digest=subprocess.run(["jq","-sce","-L","briefing","-f","briefing/digest-rank.jq"],input=json.dumps({"rules":{"healthcare":[],"priority":["@fedex.com"]},"messages":[obj["message"],obj["message"]]}).encode(),capture_output=True,timeout=5)
                assert digest.returncode==0 and len(json.loads(digest.stdout)["priority"])==1 and json.loads(digest.stdout)["priority"][0]["subject"].startswith("[Unverified]"),digest.stderr
                imap.imap_payload=MAIL
                print('PASS native TLS frame to unverified carrier candidate and deduplicated digest')
                imap.search_response=b'* SEARCH 1 1\r\n'
                p=run_fetch('search','24-Dec-2026');assert p.returncode!=0 and not p.stdout
                print('PASS native search duplicate UID fails closed')
                imap.search_response=b'* SEARCH\r\n'
                p=run_fetch('search','24-Dec-2026');assert p.returncode==0 and p.stdout==b'UIDVALIDITY 1\n'
                print('PASS native empty search explicitly valid')
                imap.search_response=b'* SEARCH 1 2 3\r\n'
                imap.uidvalidity=2
                p=run_fetch('fetch','1');assert p.returncode!=0 and not p.stdout
                print('PASS changed UIDVALIDITY blocks stale UID fetch')
                imap.uidvalidity=1
                imap.imap_payload=b'Z'*215000
                p=run_fetch('fetch','1');assert p.returncode==0 and p.stdout==imap.imap_payload and not imap.seen,(p.returncode,len(p.stdout),p.stderr)
                print('PASS native IMAP large actual-shape fixture')
                imap.imap_payload=MAIL
                imap.returned_uid="2"
                p=run_fetch('fetch','1');assert p.returncode!=0 and not p.stdout
                print('PASS wrong returned UID rejected')
                imap.returned_uid="1";imap.omit_uid=True
                p=run_fetch('fetch','1');assert p.returncode!=0 and not p.stdout
                print('PASS absent returned UID rejected')
                imap.omit_uid=False;imap.change_epoch=True
                p=run_fetch('fetch','1');assert p.returncode!=0 and not p.stdout
                print('PASS UIDVALIDITY change during fetch rejected')
                imap.change_epoch=False;imap.false_readonly=True
                p=run_fetch('fetch','1');assert p.returncode!=0 and not p.stdout and not imap.seen
                print('PASS false READ-ONLY marker rejected')
                imap.false_readonly=False
                imap.imap_payload=b'Z'*(2*1024*1024+1)
                p=run_fetch('fetch','1');assert p.returncode!=0 and not p.stdout and not imap.seen
                print('PASS native fetch cap no partial output')
                imap.imap_payload=MAIL
                p=run_fetch('search','30-Feb-2026');assert p.returncode!=0 and not p.stdout
                print('PASS malformed native search date rejected')
                imap.examine_ok=False
                p=run('imap',imap);assert p.returncode!=0 and not p.stdout and not imap.seen
                print('PASS failure to establish read-only mailbox blocks fetch')
                p=run_fetch('fetch','1');assert p.returncode!=0 and not p.stdout and not imap.seen
                print('PASS native read-only access failure blocks fetch')
                imap.examine_ok=True;imap.disconnect_after_examine=True
                p=run('imap',imap);assert p.returncode!=0 and not p.stdout and not imap.seen
                print('PASS connection loss cannot silently reopen mailbox read-write')
                p=run_fetch('fetch','1');assert p.returncode!=0 and not p.stdout and not imap.seen
                print('PASS native connection loss cannot reopen read-write')
                from email.parser import BytesParser
                from email.policy import default
                body=pathlib.Path(tmp)/'body.txt';body.write_text("Synthetic mail body ☀️")
                html=pathlib.Path(tmp)/'body.html';html.write_text('<a href="https://example.invalid">Example</a>')
                photo=pathlib.Path(tmp)/'photo.jpg';photo.write_bytes(b'\xff\xd8fixture\xff\xd9')
                def send_native(subject,paths,cred=PASSWORD):
                    return subprocess.run(['./mail-send','--fixture',str(smtp.server_address[1]),str(cert),subject,'a'*32,*map(str,paths)],input=cred+b'\n',capture_output=True,timeout=25)
                p=send_native('Synthetic delivery',[body,html,photo]);assert p.returncode==0,(p.returncode,p.stdout,p.stderr)
                msg=BytesParser(policy=default).parsebytes(smtp.messages[-1])
                assert str(msg['To'])=='receiver@example.invalid' and str(msg['Message-ID'])=='<'+('a'*32)+'@wandering-sparrow.invalid>',msg
                leaves=[x for x in msg.walk() if not x.is_multipart()]
                assert any(x.get_content_type()=='text/plain' and 'Synthetic mail body' in x.get_content() for x in leaves)
                assert any(x.get_content_type()=='text/html' and 'https://example.invalid' in x.get_content() for x in leaves)
                assert any(x.get_content_type()=='image/jpeg' and x.get_payload(decode=True)==photo.read_bytes() for x in leaves)
                print('PASS native SMTPS MIME text and separate synthetic JPEG')
                before=len(smtp.messages)
                p=send_native('header\r\nBcc: attacker@example.invalid',[body]);assert p.returncode!=0 and len(smtp.messages)==before
                print('PASS native SMTP header injection rejected')
                photo.write_bytes(b'not JPEG')
                p=send_native('Synthetic delivery',[body,html,photo]);assert p.returncode!=0 and len(smtp.messages)==before
                print('PASS native SMTP invalid attachment rejected')
                p=send_native('Synthetic delivery',[body],b'wrongmockpass123');assert p.returncode!=0 and len(smtp.messages)==before
                print('PASS native SMTP bad credential rejected')
                body.write_bytes(b'invalid utf8 \xff')
                p=send_native('Synthetic delivery',[body]);assert p.returncode!=0 and len(smtp.messages)==before
                print('PASS native SMTP malformed UTF-8 rejected')
                body.write_text("Synthetic mail body")
                import os
                pipe=pathlib.Path(tmp)/"fifo";os.mkfifo(pipe)
                p=send_native('Synthetic delivery',[pipe]);assert p.returncode!=0 and len(smtp.messages)==before
                print('PASS native SMTP FIFO path rejected without blocking')
                if pathlib.Path('/dev/full').exists():
                    with open('/dev/full','wb') as sink:
                        p=subprocess.run(['./mail-send','--fixture',str(smtp.server_address[1]),str(cert),'Synthetic delivery','b'*32,str(body)],input=PASSWORD+b'\n',stdout=sink,stderr=subprocess.PIPE,timeout=25)
                    assert p.returncode==5 and len(smtp.messages)==before+1 and b'accepted' in p.stderr
                    print('PASS accepted SMTP receipt failure remains distinct')
            finally:
                imap.shutdown(); smtp.shutdown()
if __name__=='__main__': main()
