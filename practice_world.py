"""Collision and navigation for the local four-vehicle practice match."""

from dataclasses import dataclass, field
from functools import lru_cache
import heapq
import json
import math
from pathlib import Path


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def subtract(a, b):
    return tuple(x - y for x, y in zip(a, b))


def cross(a, b):
    x, y, z = a
    u, v, w = b
    return y * w - z * v, z * u - x * w, x * v - y * u


def box_fraction(start, delta, half):
    entry, exit = 0.0, 1.0
    for position, travel, radius in zip(start, delta, half):
        if abs(travel) < 1e-8:
            if abs(position) > radius:
                return None
            continue
        a, b = sorted(((-radius - position) / travel, (radius - position) / travel))
        entry, exit = max(entry, a), min(exit, b)
        if entry > exit:
            return None
    return entry


def triangle_fraction(start, delta, triangle):
    origin, b, c = triangle
    first, second = subtract(b, origin), subtract(c, origin)
    perpendicular = cross(delta, second)
    determinant = dot(first, perpendicular)
    if abs(determinant) < 1e-8:
        return None
    offset = subtract(start, origin)
    u = dot(offset, perpendicular) / determinant
    directed = cross(offset, first)
    v = dot(delta, directed) / determinant
    distance = dot(second, directed) / determinant
    if 0 <= u and 0 <= v and u + v <= 1 and 0 <= distance <= 1:
        return distance
    return None


def angle_to(start, end):
    return math.degrees(math.atan2(end[0] - start[0], end[2] - start[2])) % 360


def angle_delta(current, desired):
    return (desired - current + 180) % 360 - 180


def planar_distance(a, b):
    return math.hypot(a[0] - b[0], a[2] - b[2])


def hull_footprint(position, yaw, hull=None):
    center, half = hull or ((0, 1, 0), (1.55, 1.0, 2.4))
    angle = math.radians(yaw)
    side = (math.cos(angle), -math.sin(angle))
    front = (math.sin(angle), math.cos(angle))
    x = position[0] + center[0] * side[0] + center[2] * front[0]
    z = position[2] + center[0] * side[1] + center[2] * front[1]
    return (x, z), ((side, half[0]), (front, half[2]))


def footprint_gap(first, second):
    offset = subtract(second[0], first[0])
    axes = first[1] + second[1]
    return max(abs(dot(axis, offset)) - sum(abs(dot(axis, side)) * half for side, half in axes)
               for axis, _ in axes)


def vehicle_fraction(start, delta, position, yaw, hull=None):
    """Use an oriented hull for hit detection and return the struck armor face."""
    a = math.radians(yaw)
    sine, cosine = math.sin(a), math.cos(a)

    def local(vector):
        x, y, z = vector
        return x * cosine - z * sine, y, x * sine + z * cosine

    center, half = hull or ((0, 1, 0), (1.55, 1.0, 2.4))
    offset, motion = subtract(local(subtract(start, position)), center), local(delta)
    fraction = box_fraction(offset, motion, half)
    if fraction is None:
        return None
    x, _, z = (origin + travel * fraction for origin, travel in zip(offset, motion))
    plate = (0 if z > 0 else 2) if abs(z) / half[2] >= abs(x) / half[0] else 1
    return fraction, plate


class PracticeGeometry:
    grid_size = 3
    width = 250

    def __init__(self, data):
        self.hulls = data.get("hulls", {})
        self.boxes = []
        self.triangles = data["walls"] + data["ground"]
        for center, inverse, half in data["boxes"]:
            radius = sum(h / max(1e-8, math.sqrt(dot(row, row))) for h, row in zip(half, inverse))
            self.boxes.append((center, inverse, half, radius))

    def world_hit(self, start, delta, clearance=0.0):
        return self.hit_candidates(start, delta, clearance, self.boxes, self.triangles)

    @staticmethod
    def hit_candidates(start, delta, clearance, boxes, triangles):
        closest = None
        midpoint = tuple(a + b * 0.5 for a, b in zip(start, delta))
        reach = math.sqrt(dot(delta, delta)) * 0.5 + clearance
        for center, inverse, half, radius in boxes:
            if math.dist(midpoint, center) > reach + radius:
                continue
            relative = subtract(start, center)
            local = tuple(dot(row, relative) for row in inverse)
            travel = tuple(dot(row, delta) for row in inverse)
            padded = tuple(h + clearance * math.hypot(row[0], row[2]) for h, row in zip(half, inverse))
            fraction = box_fraction(local, travel, padded)
            if fraction is not None and (closest is None or fraction < closest):
                closest = fraction
        for tri in triangles:
            fraction = triangle_fraction(start, delta, tri)
            if fraction is not None and (closest is None or fraction < closest):
                closest = fraction
        return closest

    def clear_path(self, start, end, clearance=0):
        a = (start[0], start[1] + 1.5, start[2])
        b = (end[0], end[1] + 1.5, end[2])
        return self.world_hit(a, subtract(b, a), clearance) is None

    def node_position(self, node, height):
        return node[0] * self.grid_size, height, node[1] * self.grid_size

    def nearby_nodes(self, point, height):
        size = self.grid_size
        x, z = round(point[0] / size), round(point[2] / size)
        nodes = ((ix, iz) for ix in range(x - 3, x + 4) for iz in range(z - 3, z + 4)
                 if 2 <= ix * size <= self.width - 2 and 2 <= iz * size <= self.width - 2)
        return sorted(nodes, key=lambda node: planar_distance(point, self.node_position(node, height)))

    @lru_cache(maxsize=32768)
    def grid_edge_clear(self, first, second, height, clearance):
        return self.clear_path(self.node_position(first, height), self.node_position(second, height), clearance)

    def route(self, start, destination, clearance=0.8, blockers=()):
        height = start[1]
        grid_clearance = math.ceil(clearance * 4) / 4
        starts, goals = {}, {}
        for node in self.nearby_nodes(start, height):
            position = self.node_position(node, height)
            if self.clear_path(start, position, clearance):
                starts[node] = planar_distance(start, position) / self.grid_size
                if len(starts) == 5:
                    break
        for node in self.nearby_nodes(destination, height):
            position = self.node_position(node, height)
            if (not any(planar_distance(position, center) < radius for center, radius in blockers)
                    and self.clear_path(position, position, grid_clearance)):
                goals[node] = planar_distance(destination, position) / self.grid_size
                if len(goals) == 16:
                    break
        if not starts or not goals:
            return []

        def estimate(node):
            return min(abs(goal[0] - node[0]) + abs(goal[1] - node[1]) + penalty
                       for goal, penalty in goals.items())

        queue = [(cost + estimate(node), cost, node) for node, cost in starts.items()]
        heapq.heapify(queue)
        costs, parents = dict(starts), {}
        while queue:
            _, cost, node = heapq.heappop(queue)
            if cost != costs[node]:
                continue
            if node in goals:
                position = self.node_position(node, height)
                can_finish = (not blockers and self.clear_path(position, destination, clearance))
                path = [destination] if can_finish else []
                while node in parents:
                    path.append(self.node_position(node, height))
                    node = parents[node]
                path.append(self.node_position(node, height))
                return path[::-1]
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                neighbor = node[0] + dx, node[1] + dz
                point = self.node_position(neighbor, height)
                if (not all(2 <= coordinate <= self.width - 2 for coordinate in (point[0], point[2]))
                        or cost + 1 >= costs.get(neighbor, math.inf)):
                    continue
                if any(planar_distance(point, position) < radius for position, radius in blockers):
                    continue
                first, second = sorted((node, neighbor))
                if not self.grid_edge_clear(first, second, height, grid_clearance):
                    continue
                costs[neighbor], parents[neighbor] = cost + 1, node
                heapq.heappush(queue, (cost + 1 + estimate(neighbor), cost + 1, neighbor))
        return []


class BiochemicalGeometry(PracticeGeometry):
    def __init__(self, data):
        super().__init__(data)
        self.perimeter = []
        middle = (self.width / 2, 0, self.width / 2)
        for center, inverse, half, _ in self.boxes:
            # The eight outer-wall colliders share the same long dimension.
            dimensions = [2 * h / math.sqrt(dot(row, row)) for h, row in zip(half, inverse)]
            if max(dimensions) < 100:
                continue
            row = inverse[2]
            norm = math.hypot(row[0], row[2])
            inward = (row[0] / norm, 0, row[2] / norm)
            if dot(subtract(middle, center), inward) < 0:
                inward = tuple(-value for value in inward)
            self.perimeter.append((center, inward, half[2] / norm))
        if len(self.perimeter) != 8:
            raise ValueError("052 biochemical perimeter must have eight walls")

    def contains(self, point, clearance=0):
        return all(dot(subtract(point, center), inward) >= thickness + clearance
                   for center, inward, thickness in self.perimeter)

    def clear_path(self, start, end, clearance=0):
        return (self.contains(start, clearance) and self.contains(end, clearance)
                and super().clear_path(start, end, clearance))


@lru_cache(maxsize=2)
def map052_geometry(biochemical=False):
    # Derived from the existing scene's enabled layer 11/12 colliders in level3.
    path = Path(__file__).with_name("practice-map052.json")
    geometry = BiochemicalGeometry if biochemical else PracticeGeometry
    return geometry(json.loads(path.read_bytes()))


@dataclass
class HeavyCoverPlan:
    target: int
    threat: tuple
    last_seen: float
    next_scan: float = 0.0
    shelter: tuple | None = None
    peek: tuple | None = None
    returning: bool = False


@dataclass
class PracticeBot:
    index: int
    camp: int
    loadout: dict
    spawn: tuple
    yaw: float
    turret: float
    inventory: dict
    position: tuple = field(init=False)
    hp: int = field(init=False)
    rounds: int = field(init=False)
    next_fire: float = 0.0
    aim_target: int | None = None
    aim_ready_at: float = 0.0
    aim_aligned_at: float | None = None
    combat_target: int | None = None
    target_challenger: int | None = None
    target_switch_at: float = 0.0
    roam_lane: int = 0
    roam_entry: list = field(default_factory=list)
    roam_patrol: tuple = ()
    roam_goal: tuple | None = None
    roam_goal_until: float = 0.0
    last_contact: tuple | None = None
    last_contact_at: float = 0.0
    search_until: float = 0.0
    flank_target: int | None = None
    flank_side: int = 1
    flank_end: int = 1
    retreat_target: int | None = None
    support_ally: int | None = None
    support_anchor: tuple | None = None
    support_goal: tuple | None = None
    pursuit_target: tuple | None = None
    pursuit_until: float = 0.0
    pursuit_deaths: dict = field(default_factory=dict)
    turret_command: float | None = None
    flame_firing: bool = False
    flame_stop_retry_at: float = 0.0
    velocity: float = 0.0
    reload_at: float = 0.0
    respawn_at: float = 0.0
    invincible_until: float = 0.0
    next_item: float = 0.0
    next_attack_item: float = 0.0
    item_cooldowns: dict = field(default_factory=dict)
    effects: dict = field(default_factory=dict)
    visuals: dict = field(default_factory=dict)
    repairs: list = field(default_factory=list)
    path: list = field(default_factory=list)
    navigation_goal: tuple | None = None
    replan_at: float = 0.0
    target: int | None = None
    blocked_since: float | None = None
    escape_until: float = 0.0
    cover_plan: HeavyCoverPlan | None = None
    flag_role: str | None = None
    flag_patrol: tuple[tuple, tuple] | None = None
    flag_patrol_retry_at: float = 0.0
    blind_wandering: bool = False
    encounter_retreating: bool = False
    encounter_heal_at: float | None = None
    kills: int = 0
    deaths: int = 0
    damage: int = 0
    received: int = 0

    def __post_init__(self):
        self.position = self.spawn
        self.hp = self.loadout["prop"][0]
        self.rounds = (self.loadout["magazine"] or self.loadout["flame"] or (0,))[0]

    @property
    def player_id(self):
        return f"practice-ai-{self.index}"
