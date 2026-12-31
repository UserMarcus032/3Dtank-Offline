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
MATCH_SLOTS = {"capture": 9, "capture_3v3": 4, "encounter": 2, "three": 5}
ENCOUNTER_ENTRY = 75
BIOCHEMICAL_ENTRY = 3
LARGE_CAPTURE_SCENES = frozenset((50, 77, 88))


def match_config():
    config = json.loads(Path(__file__).with_name('practice-modes.json').read_text(encoding='utf-8-sig'))
    for key in tuple(config["rotation"]):
        scene, rule = config["matches"][key]
        if rule == "capture":
            variant = key + "_3v3"
            config["matches"][variant] = [scene, "capture_3v3"]
            config["rotation"].append(variant)
    return config


def next_match(history, requested=0, forced=52):
    config = match_config()
    if requested == BIOCHEMICAL_ENTRY:
        return 0, dict(history)
    pool = config["rotation"]
    if requested == ENCOUNTER_ENTRY:
        choices = [key for key in pool if config["matches"][key][1] == "encounter"]
        previous = history.get("encounter_last")
        key = random.choice([key for key in choices if key != previous] or choices)
        return pool.index(key), dict(history, encounter_last=key)
    if requested in (4, 5):
        return pool.index('three'), dict(history, last=50)
    if forced in (50, 83):
        return 0, dict(history, last=forced)
    mode_layout = {key: config["matches"][key][1] for key in pool}
    previous = history if history.get("pool") == pool and history.get("modes") == mode_layout else {}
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
    return pool.index(key), {**history, "last": scenes[key], "pending": pending,
                             "pool": pool, "modes": mode_layout, "queues": queues}


def select_match(sequence, requested=0, forced=52):
    config = match_config()
    if requested == BIOCHEMICAL_ENTRY:
        settings = config["biochemical"]
        scene = settings["scene"]
        return scene, "biochemical", {**config["maps"][str(scene)], **settings}
    rotation = config['rotation']
    if not rotation:
        raise ValueError('empty rotation')
    key = rotation[sequence % len(rotation)]
    if requested != ENCOUNTER_ENTRY:
        key = ('three' if requested in (4, 5) else {50:'airport',83:'lake'}.get(forced)) or key
    scene, rule = config['matches'][key]
    if scene in config.get('arena_only',[]) or rule not in MATCH_SLOTS:
        raise ValueError('unsupported map/mode')
    data = config["maps"][str(scene)]
    if rule in ("capture", "capture_3v3") and scene in LARGE_CAPTURE_SCENES:
        return scene, "capture", {**data, "team_size": random.choice((3, 7))}
    if rule == "capture_3v3":
        return scene, "capture", {**data, "team_size": 3}
    return scene, rule, data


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
        # Traverse every clearance-grid cell crossed by the segment. Sampling at
        # fixed intervals can skip a blocked cell near a corner, even though a
        # short movement on that same segment collides with it.
        sx, sz = start[0], start[2]
        ex, ez = end[0], end[2]
        dx, dz = ex - sx, ez - sz
        x, z = math.floor(sx + .5), math.floor(sz + .5)
        end_x, end_z = math.floor(ex + .5), math.floor(ez + .5)
        step_x = 1 if dx > 0 else -1
        step_z = 1 if dz > 0 else -1
        delta_x = 1 / abs(dx) if dx else math.inf
        delta_z = 1 / abs(dz) if dz else math.inf
        next_x = (x + .5 * step_x - sx) / dx if dx else math.inf
        next_z = (z + .5 * step_z - sz) / dz if dz else math.inf
        minimum = 10 * (clearance + .55)

        def free_cell(cx, cz):
            return (0 <= cx < self.width and 0 <= cz < self.width
                    and self.free[cz * self.width + cx] >= minimum)

        while True:
            if not free_cell(x, z):
                return False
            if (x, z) == (end_x, end_z):
                return True
            if x == end_x:
                z += step_z
                next_z += delta_z
            elif z == end_z:
                x += step_x
                next_x += delta_x
            elif abs(next_x - next_z) < 1e-9:
                # A corner crossing touches both adjacent cells.
                if not free_cell(x + step_x, z) or not free_cell(x, z + step_z):
                    return False
                x += step_x
                z += step_z
                next_x += delta_x
                next_z += delta_z
            elif next_x < next_z:
                x += step_x
                next_x += delta_x
            else:
                z += step_z
                next_z += delta_z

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
