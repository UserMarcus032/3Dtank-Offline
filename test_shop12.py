from pathlib import Path
import runpy,tempfile,json
from types import SimpleNamespace
e=SimpleNamespace(**runpy.run_path('localgame.py'))
with tempfile.TemporaryDirectory() as d:
 def load():
  return e.DepotPartsState(e.load_depot(Path('depot.json')),Path(d)/'save.json',json.loads(Path('parts-catalog.json').read_bytes()))
 s=load()
 s.crew['members']={}
 s.balances=(1,300000,1)
 out=[]
 def reject(sku):
  old=e.deepcopy((s.crew,s.balances,s.shop_bought,s.shop_items))
  try:s.buy_gift(sku,out.append)
  except (ValueError,OSError):pass
  else:raise AssertionError
  assert old==(s.crew,s.balances,s.shop_bought,s.shop_items)
 s.refresh_shop_day()
 s.crew['capacity']=0
 reject(933530)
 s.crew['capacity']=200
 save=s.save
 def fail():raise OSError()
 s.save=fail
 reject(933530)
 s.save=save
 for sku,entry in e.GIFT_SHOP.items():
  if sku<920007:continue
  for _ in range(entry[5]):
   out.clear()
   s.buy_gift(sku,out.append)
   if sku>930000:
    assert any(pkt[2:4]==bytes([40,1]) for pkt in out)
    assert list(s.crew['members'].values())[-1]['std']==sku-930000
  reject(sku)
 s=load()
 assert len(s.crew['members'])==28
 assert s.balances[1]==300000-350-66000-59994,s.balances
 assert s.shop_items=={'9013':5,'9011':5},s.shop_items
 reject(933530)
 s.shop_day='2000-01-01'
 s.buy_gift(933530,out.append)
 assert s.shop_bought=={'933530':1}
 s.balances=(0,0,0)
 reject(920007)
 print('PASS shop purchases, inventory, 28 members, daily reset, capacity, persistence, rollback')
