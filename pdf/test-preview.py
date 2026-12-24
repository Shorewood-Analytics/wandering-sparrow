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

 newline=d/"sample.pdf\n";newline.write_bytes(blank.read_bytes())
 res=subprocess.run(["sh",str(SCRIPT),str(newline)],capture_output=True,timeout=5)
 assert res.returncode==2 and not res.stdout
 alias=d/"alias.pdf";alias.symlink_to(newline)
 res=subprocess.run(["sh",str(SCRIPT),str(alias)],capture_output=True,timeout=5)
 assert res.returncode==2 and not res.stdout
 print("PASS newline path or resolved target cannot select a different PDF")
 # Use a private tool stub to replace pathname after metadata. The opened inode stays pinned.
 stub=d/"stub";stub.mkdir()
 real_pdfinfo=shutil.which("pdfinfo")
 replacement=d/"replacement.pdf";replacement.write_bytes(blank.read_bytes())
 script=stub/"pdfinfo"
 script.write_text('#!/bin/sh\n"'+real_pdfinfo+'" "$@" || exit $?\nmv "$WSP_REPLACEMENT" "$WSP_ORIGINAL"\n')
 script.chmod(0o700)
 env=dict(os.environ,PATH=str(stub)+":"+os.environ["PATH"],WSP_REPLACEMENT=str(replacement),WSP_ORIGINAL=str(p))
 res=subprocess.run(["sh",str(SCRIPT),str(p),"1"],env=env,capture_output=True,timeout=30)
 # Rename may alter old inode ctime; either reject or extract only original, never replacement.
 assert (res.returncode==2 and not res.stdout) or (res.returncode==0 and b"Synthetic first page" in res.stdout),(res.returncode,res.stdout,res.stderr)
 print("PASS pathname replacement cannot swap preview to different inode")

 (stub/"pdfinfo").unlink()
 textstub=stub/"pdftotext"
 textstub.write_text('#!/bin/sh\nfor last do :; done\nprintf "%b" "$WSP_SYNTH_TEXT" > "$last"\n')
 textstub.chmod(0o700)
 for encoded in (r"bad\0233",r"bad\0302\0233",r"bad\0342\0200\0256",r"bad\0342\0201\0246"):
  env=dict(os.environ,PATH=str(stub)+":"+os.environ["PATH"],WSP_SYNTH_TEXT=encoded)
  res=subprocess.run(["sh",str(SCRIPT),str(blank),"1"],env=env,capture_output=True,timeout=30)
  assert res.returncode==2 and not res.stdout,(encoded,res.returncode,res.stdout,res.stderr)
 print("PASS invalid UTF-8, C1 and bidi controls rejected without output")
