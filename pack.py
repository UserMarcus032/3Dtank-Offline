from pathlib import Path
import zipfile,struct
src=Path('python')
def manifest(data):
 b=bytearray(data)
 base=8+struct.unpack_from('<I',b,28)[0]
 names=[]
 for j in range(struct.unpack_from('<I',b,16)[0]):
  a=base+struct.unpack_from('<I',b,36+j*4)[0]
  names.append(b[a+2:a+2+2*struct.unpack_from('<H',b,a)[0]].decode('utf-16le'))
 old='com.zhangqu.game.tank3D';new='com.offline.game.arm003'
 for x in (old,old+'.AUTH_PUSHID','ourpalm.pushserver.notice.'+old):
  pattern=struct.pack('<H',len(x))+x.encode('utf-16le')+b'\0\0'
  assert pattern in b
  b=b.replace(pattern,struct.pack('<H',len(x))+x.replace(old,new).encode('utf-16le')+b'\0\0')
 i=8;out=b[:8];skip=False
 while i<len(b):
  t,h,n=struct.unpack_from('<HHI',b,i)
  if t==258:
   tag=names[struct.unpack_from('<I',b,i+20)[0]]
   for j in range(struct.unpack_from('<H',b,i+28)[0]):
    off=i+36+j*20
    k=names[struct.unpack_from('<I',b,off+4)[0]]
    val=struct.unpack_from('<I',b,off+16)[0]
    if tag=='manifest' and k=='versionCode':print('version',val);struct.pack_into('<I',b,off+16,val+12)
    if tag=='uses-sdk' and k in ['minSdkVersion','targetSdkVersion']:struct.pack_into('<I',b,off+16,21 if k=='minSdkVersion' else 26)
    if tag=='uses-permission' and k=='name':
     skip=names[val] not in ['android.permission.INTERNET','android.permission.ACCESS_NETWORK_STATE','android.permission.WAKE_LOCK']
  if not skip:out.extend(b[i:i+n])
  if t==259:skip=False
  i+=n
 struct.pack_into('<I',out,4,len(out))
 return out
with zipfile.ZipFile('base.apk') as old,zipfile.ZipFile('unsigned.apk','w',compression=8,compresslevel=5) as z:
 for info in old.infolist():
  n=info.filename
  if n.startswith('META-INF/') or (n.startswith('lib/') and not n.startswith('lib/armeabi-v7a/')):continue
  b=old.read(info)
  if n=='AndroidManifest.xml':b=manifest(b)
  if n.endswith('/Assembly-CSharp.dll'):b=Path('client.dll').read_bytes()
  z.writestr(n,b,compress_type=info.compress_type)
 for p in map(Path, 'boot.py depot.json localgame.py map_runtime.py parts-catalog.json practice_world.py practice-crew-skills.json practice-map050.json practice-map052.json practice-map061.json practice-map064.json practice-map066.json practice-map072.json practice-map073.json practice-map077.json practice-map083.json practice-map088.json practice-map099.json practice-modes.json'.split()):
  assert p.is_file() and p.suffix in ('.py','.json')
  z.write(p,'assets/local/'+p.name)
 z.write(src/'install/bin/python3.13','assets/local/bin/python3.13')
 z.write('python313.zip','assets/local/lib/python313.zip')
 z.write(src/'install/lib/python3.13/os.py','assets/local/lib/python3.13/os.py')
 z.writestr('assets/local/lib/python3.13/lib-dynload/.empty',b'')
 for p in (src/'licenses').glob('*.txt'):z.write(p,'assets/licenses/'+p.name)





