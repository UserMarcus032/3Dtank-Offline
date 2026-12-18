import os,sys,time
os.chdir(os.path.dirname(os.path.abspath(__file__)))
sys.stdout=sys.stderr=open('startup.log','w',buffering=1)
import threading,socket,random
parent=int(sys.argv[1])
def watch():
 while True:
  if os.getppid()!=parent:os._exit(0)
  time.sleep(1)
threading.Thread(target=watch,daemon=True).start()
# Before the first upgrade write, keep the original save in private app storage.
def backup_for_upgrade():
 marker='upgrade-arm13.done'
 save='parts-state.json'
 backup='parts-state.before-arm13.json'
 if os.path.exists(marker):return
 if os.path.isfile(save) and not os.path.exists(backup):
  with open(save,'rb') as src,open(backup+'.tmp','wb') as dst:
   dst.write(src.read())
   dst.flush()
   os.fsync(dst.fileno())
  os.replace(backup+'.tmp',backup)
 with open(marker,'w') as out:out.write('1')
backup_for_upgrade()
import localgame
for attempt in range(20):
 port=random.randrange(21000,31000)
 sockets=[]
 try:
  for i in range(3):
   sock=socket.socket()
   sockets.append(sock)
   sock.bind(('127.0.0.1',port+i))
  break
 except OSError:continue
 finally:
  for sock in sockets:sock.close()
else:raise RuntimeError("No local port group")
class Events:
 def __init__(self,*args,**kw):
  self.accepts=self.packets=0
  self.lock=threading.Lock()
  self.ports=set()
 def write(self,**event):
  with self.lock:
   if event['event']=='listen':
    self.ports.add(event['port'])
    if len(self.ports)==3:
     with open('ready.tmp','w') as stream:stream.write(str(port))
     os.replace('ready.tmp','ready')
   if event['event'] in ('error','depot_done','practice_task_error','practice_map'):
    print(event['event'],event.get('message',''),event.get('scene',''))
 def close(self):pass
localgame.Recorder=Events
sys.argv=['offline','--bind','127.0.0.1','--port',str(port)]+('--offline-supply --advertise-host 127.0.0.1 --depot full --depot-file depot.json --parts-save parts-state.json --parts-catalog parts-catalog.json --arena full --match-start-delay 1 --match-start-repeat --arena-self-delay 4 --arena-appear 6 --arena-end 9:69 --arena-end-repeat --seconds 0 --log disabled').split()
raise SystemExit(localgame.main())

