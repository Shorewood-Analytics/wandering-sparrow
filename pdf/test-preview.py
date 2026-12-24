import tempfile,pathlib,subprocess,shutil,hashlib,os
SCRIPT=pathlib.Path(__file__).with_name("preview.sh").resolve()
if any(not shutil.which(x) for x in ("pdfinfo","pdftotext","gs")):
 print("SKIP optional PDF tests (Poppler/Ghostscript missing)");raise SystemExit(1 if os.getenv("WSP_REQUIRE_PDF_TESTS")=="1" else 0)
with tempfile.TemporaryDirectory() as t:
 d=pathlib.Path(t)
 def pdf(name,ps):
  src=d/(name+".ps");dest=d/(name+".pdf");src.write_text(ps)
  subprocess.run(["gs","-q","-dSAFER","-dBATCH","-dNOPAUSE","-sDEVICE=pdfwrite","-sOutputFile="+str(dest),str(src)],check=True,timeout=10)
  return dest
 p=pdf("sample","%!PS\n/Helvetica findfont 12 scalefont setfont 40 700 moveto (Synthetic first page) show showpage\n/Helvetica findfont 12 scalefont setfont 40 700 moveto (Synthetic second page) show showpage\n")
 orig=hashlib.sha256(p.read_bytes()).digest()
 res=subprocess.run(["sh",str(SCRIPT),str(p),"1"],capture_output=True,timeout=30)
 assert res.returncode==0 and b"Synthetic first page" in res.stdout and b"second page" not in res.stdout,(res.returncode,res.stdout,res.stderr)
 assert hashlib.sha256(p.read_bytes()).digest()==orig
 print("PASS limited PDF preview preserves original")
 blank=pdf("blank","%!PS\nshowpage\n")
 res=subprocess.run(["sh",str(SCRIPT),str(blank)],capture_output=True,timeout=30)
 assert res.returncode==1 and not res.stdout and b"OCR candidate" in res.stderr,(res.returncode,res.stdout,res.stderr)
 print("PASS blank preview explicit OCR candidate")
 bad=d/"invalid.pdf";bad.write_text("not a PDF")
 res=subprocess.run(["sh",str(SCRIPT),str(bad)],capture_output=True,timeout=30)
 assert res.returncode==2 and not res.stdout
 print("PASS invalid PDF fails with no partial output")
 large=pdf("long","%!PS\n/Helvetica findfont 8 scalefont setfont\n"+''.join(f"40 {700-i*10} moveto ({'x'*110}) show\n" for i in range(60))+"showpage\n")
 res=subprocess.run(["sh",str(SCRIPT),str(large),"1","1024"],capture_output=True,timeout=30)
 assert res.returncode==2 and not res.stdout,(res.returncode,len(res.stdout),res.stderr)
 print("PASS PDF text cap fails without partial output")

 for args in (["01"],["1","001024"],["0"],["21"],["1","262145"]):
  res=subprocess.run(["sh",str(SCRIPT),str(p),*args],capture_output=True,timeout=5)
  assert res.returncode==2 and not res.stdout,(args,res)
 print("PASS PDF numeric bounds reject noncanonical and out-of-range limits")
