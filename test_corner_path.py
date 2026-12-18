import runpy
from pathlib import Path
e=runpy.run_path("localgame.py")
g=e["terrain"](66)
pos=(214.5703974854757,.83,166.93483477805714)
goal=(213,.83,165)
clear=1.8803
assert not g.clear_path(pos,goal,clear)
route=g.route(pos,(190,.83,140),clear)
print("route",route[:6])
assert route and g.clear_path(pos,route[0],clear)
for a,b in zip(route,route[1:]):
 assert g.clear_path(a,b,clear),(a,b)
print("PASS no skipped obstacle, valid replacement route")
