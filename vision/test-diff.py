import tempfile,pathlib,subprocess,json,os
with tempfile.TemporaryDirectory() as t:
 d=pathlib.Path(t);a=d/'a.ppm';b=d/'b.ppm'
 a.write_bytes(b'P6\n2 2\n255\n'+bytes(12));b.write_bytes(b'P6\n2 2\n255\n'+bytes([0,0,0,0,0,0,0,0,0,10,20,30]))
 def run(*args):return subprocess.run(['./frame-diff',str(a),str(b),*args],capture_output=True,timeout=3)
 p=run();assert p.returncode==0,p.stderr;j=json.loads(p.stdout);assert j['changed_pixels']==1 and j['bounds']=={'x':1,'y':1,'width':1,'height':1} and j['tile_count']==1
 print('PASS exact visual delta and bounding region')
 p=run('30');assert p.returncode==0 and json.loads(p.stdout)['changed_pixels']==0
 print('PASS configurable channel threshold')
 b.write_bytes(a.read_bytes());p=run();assert p.returncode==0 and json.loads(p.stdout)['bounds'] is None
 print('PASS identical frames yield no delta')
 for invalid in (b'P6\n999999 2\n255\n',b'P6\n3 1\n255\n'+bytes(9),a.read_bytes()[:-1],a.read_bytes()+b'x'):
    b.write_bytes(invalid);p=run();assert p.returncode!=0 and not p.stdout
 print('PASS malformed mismatch truncated and trailing images rejected')
 b.unlink();os.mkfifo(b);p=run();assert p.returncode!=0 and not p.stdout
 print('PASS FIFO source refused without blocking')
 b.unlink()
 for field in (b'P6\n# synthetic comment\n2 2\n255\n',b'P6\r\n2 2\r\n255\r\n'):
    a.write_bytes(field+b'\n# '+bytes(9));b.write_bytes(a.read_bytes())
    p=run();assert p.returncode==0 and json.loads(p.stdout)['changed_pixels']==0,p.stderr
 print('PASS comments and CRLF headers preserve binary raster whitespace')
 a.write_bytes(b'P6\n2 2\n255\n'+bytes(12));b.write_bytes(a.read_bytes())
 for invalid in ('-1','256','hello','1.0'):
    p=run(invalid);assert p.returncode!=0 and not p.stdout
 print('PASS invalid threshold refused')
 b.unlink();b.symlink_to(a);p=run();assert p.returncode!=0 and not p.stdout
 print('PASS symlink source refused')
 b.unlink()
 size=1088
 header=f'P6\n{size} {size}\n255\n'.encode()
 a.write_bytes(header+bytes(size*size*3));b.write_bytes(header+bytes([255])*(size*size*3))
 p=run();j=json.loads(p.stdout);assert p.returncode==0 and j['changed_pixels']==size*size and j['tile_count']==289 and not j['tile_list_complete'] and len(j['tiles'])==256
 print('PASS exact total retained when tile list capped')
 if os.path.exists('/dev/full'):
    with open('/dev/full','wb') as full:
      p=subprocess.run(['./frame-diff',str(a),str(b)],stdout=full,stderr=subprocess.PIPE,timeout=3)
      assert p.returncode!=0
    print('PASS output failure exits nonzero')
