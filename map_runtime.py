"""Offline map navigation. Grid cells are indexed by Z then X."""
import base64
import json
import math
import random
from collections import Counter
import struct
import zlib
from functools import lru_cache
from pathlib import Path

from practice_world import PracticeGeometry, map052_geometry


# Every 20 admissions. Rotate the remainder across bags for equal scene shares.
MATCH_SLOTS = {"capture": 13, "encounter": 2, "three": 5}


def next_match(history, requested=0, forced=52):
    config = json.loads(Path(__file__).with_name('practice-modes.json').read_bytes())
    pool = config["rotation"]
    if requested == 5 or forced in (50,83):
        return 0, dict(history,last=forced if forced in (50,83) else 50)
    previous = history if history.get("pool")==pool else {}
    queues = dict(previous.get("queues",{}))
    pending = list(previous.get("pending",[]))
    if not pending:
        for rule, count in MATCH_SLOTS.items():
            keys = [k for k in pool if config['matches'][k][1]==rule]
            if not keys:
                raise ValueError("empty pool for "+rule)
            left = list(queues.get(rule,[]))
            for _ in range(count):
                if not left:
                    left = random.sample(keys,len(keys))
                pending.append(left.pop())
            queues[rule] = left
    # The last pre-migration battle was on the airport.
    last = history.get("last", 50)
    scenes = {k: config["matches"][k][0] for k in pool}
    counts = Counter(scenes[k] for k in pending)
    # Use a majority scene first if saving it would force a repeat later.
    choices = [k for k in pending if scenes[k] != last]
    if not choices:
        # A manually selected match can interrupt the final slot. Keep its quota.
        choices = pending
    mandatory = [k for k in choices if counts[scenes[k]] * 2 > len(pending)]
    key = random.choice(mandatory or choices)
    pending.remove(key)
    return pool.index(key), {"last": scenes[key], "pending": pending, "pool": pool, "queues": queues}


def select_match(sequence, requested=0, forced=52):
    config = json.loads(Path(__file__).with_name('practice-modes.json').read_text(encoding='utf-8-sig'))
    rotation = config['rotation']
    if not rotation:
        raise ValueError('empty rotation')
    key = {50:'airport',83:'lake'}.get(forced) or {5:'three'}.get(requested) or rotation[sequence % len(rotation)]
    scene, rule = config['matches'][key]
    if scene in config.get('arena_only',[]) or rule not in MATCH_SLOTS:
        raise ValueError('unsupported map/mode')
    return scene, rule, config['maps'][str(scene)]


class Terrain(PracticeGeometry):
    def __init__(self, data):
        super().__init__(data)
        self.width = data['width']
        self.hulls = map052_geometry().hulls
        self.free = zlib.decompress(base64.b64decode(data['clearance']))
        self.heights = struct.unpack('<%dh' % (self.width**2), zlib.decompress(base64.b64decode(data['heights'])))
        # Partition the original colliders for line-of-sight queries.
        self.cells = {}
        for group, objects in enumerate((self.boxes, self.triangles)):
            for i, obj in enumerate(objects):
                if group:
                    xs, _, zs = zip(*obj)
                else:
                    (x, _, z), _, _, r = obj
                    xs, zs = (x-r,x+r), (z-r,z+r)
                for a in range(math.floor(min(xs)/20), math.floor(max(xs)/20)+1):
                    for b in range(math.floor(min(zs)/20), math.floor(max(zs)/20)+1):
                        self.cells.setdefault((a,b), ([],[]))[group].append(i)

    def point(self, x, z):
        if not (0 <= round(x) < self.width and 0 <= round(z) < self.width):
            raise ValueError('map coordinate outside grid')
        return x, self.heights[round(z)*self.width+round(x)]/100 + .1, z

    def node_position(self, node, height):
        return self.point(node[0]*self.grid_size, node[1]*self.grid_size)

    def route(self, start, destination, clearance=.8, blockers=()):
        # The terrain fixes Y per node. Use one cache key across slopes.
        return super().route((start[0],0,start[2]),destination,clearance,blockers)

    def clear_path(self, start, end, clearance=0):
        if not clearance:
            return super().clear_path(start,end)
        dx,dz=end[0]-start[0],end[2]-start[2]
        steps=max(1,math.ceil(max(abs(dx),abs(dz))*1.5))
        for i in range(steps+1):
            x,z=round(start[0]+dx*i/steps),round(start[2]+dz*i/steps)
            if not (0<=x<self.width and 0<=z<self.width) or self.free[z*self.width+x] < 10*(clearance+.55):
                return False
        return True

    def world_hit(self, start, delta, clearance=0.0):
        x,_,z=start
        dx,_,dz=delta
        boxes,triangles=set(),set()
        for a in range(math.floor((min(x,x+dx)-clearance)/20), math.floor((max(x,x+dx)+clearance)/20)+1):
            for b in range(math.floor((min(z,z+dz)-clearance)/20), math.floor((max(z,z+dz)+clearance)/20)+1):
                cell=self.cells.get((a,b))
                if cell:
                    boxes.update(cell[0])
                    triangles.update(cell[1])
        return self.hit_candidates(start,delta,clearance,(self.boxes[i] for i in boxes),
                                   (self.triangles[i] for i in triangles))


@lru_cache(maxsize=2)
def terrain(scene):
    path=Path(__file__).with_name(f'practice-map{scene:03}.json')
    return Terrain(json.loads(path.read_bytes()))
