import runpy,sys
from types import SimpleNamespace
e=SimpleNamespace(**runpy.run_path(sys.argv[1]))
c=e.Conn(None,3,1,None,SimpleNamespace(write=lambda **kw:None),arena=("full",52,0),arena_appear=1)
sent=[]
c.send=lambda packet,*a,**kw:sent.append(packet)
c.practice_property=lambda *args:10000
c.practice_player_hp=3000
c.practice_bots={1:SimpleNamespace(index=1,hp=9500),2:SimpleNamespace(index=2,hp=1000)}
def packets():
 return [tuple(p[2:4]) for p in sent]
def value(p,k):
 return e.required_field(p[4:],k,0)
c.heal_practice_bot(c.practice_bots[1],1500,100)
assert packets()==[(52,142),(52,148)] and value(sent[0],1)==1 and value(sent[0],2)==500 and value(sent[1],2)==10000
sent.clear()
c.heal_practice_bot(c.practice_bots[1],1500,101)
assert packets()==[(52,148)]
sent.clear()
c.practice_set_health(2,3000)
assert packets()==[(52,142),(52,148)] and value(sent[0],1)==2 and value(sent[0],2)==2000
sent.clear()
c.practice_set_health(2,2000)
assert packets()==[(52,148)] and c.practice_bots[2].hp==2000
sent.clear()
c.practice_set_health(0,5000)
assert packets()==[(52,140)] and value(sent[0],1)==5000
print("PASS remote actual healing amount and HP, no duplicate self or zero-heal number")
