import subprocess,sys,json, email.message
from pathlib import Path
CMD=[sys.executable,str(Path(__file__).with_name("normalize-mail.py"))]
def run(msg):
    return subprocess.run(CMD,input=msg,capture_output=True,timeout=5)
m=email.message.EmailMessage()
m["From"]="Carrier <parcel@example.invalid>"
m["Subject"]="Synthetic delivery 123456789012"
m.set_content('<html><head><style>secret noise</style></head><body><div>Estimated between 9:30am and 1:30pm</div><p>Tracking ID</p><div>123456789012</div><script>bad</script><img src="https://example.invalid/never-fetch"></body></html>'+" "*210000,subtype="html")
m.add_attachment(b"\xff\xd8synthetic\xff\xd9",maintype="image",subtype="jpeg",filename="proof.jpg")
p=run(m.as_bytes());assert p.returncode==0,p.stderr
j=json.loads(p.stdout);assert "Estimated between 9:30am and 1:30pm" in j["text"] and "123456789012" in j["text"]
assert all(x not in j["text"] for x in ("secret noise","bad","https://"));assert j["attachments"]==[{"type":"image/jpeg","size":13,"disposition":"attachment","is_image":True,"proof_verified":False}],j["attachments"]
assert j["verification_required"] is True
print("PASS large HTML + JPEG separately")
for name,data in [("oversized message",b"x"*(2*1024*1024+1)),("ambiguous From",b"From: a@example.invalid\nFrom: b@example.invalid\nSubject: S\n\ntext"),("broken MIME",b"From: a@example.invalid\nSubject: S\nContent-Type: multipart/mixed; boundary=x\n\ninvalid")]:
    p=run(data);assert p.returncode==2 and not p.stdout,(name,p.returncode,p.stderr);print("PASS",name)
