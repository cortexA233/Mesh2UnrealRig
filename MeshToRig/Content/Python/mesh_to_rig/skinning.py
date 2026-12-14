"""Resolve parts and skin weights in mesh space. No editor or NumPy dependencies."""
from bisect import bisect_right
from collections import defaultdict
from heapq import heappop, heappush
from math import dist, floor

from .guides import bounds, midpoint
from .topology import Topology


def nearest_on_line(p, a, b):
    axis = tuple(y - x for x, y in zip(a, b))
    length_sq = sum(d * d for d in axis)
    t = sum((v - x) * d for v, x, d in zip(p, a, axis)) / max(1e-20, length_sq)
    return tuple(x + min(1, max(0, t)) * d for x, d in zip(a, axis))


def shoulder_spans(guides, chains):
    """Signed half-widths of the upright biped's shoulders in mesh space."""
    if not {"pelvis", "spine_02", "neck_01"} <= guides.positions.keys():
        return {}
    lateral = abs(guides.axes[1]) - 1
    center = guides.positions["spine_02"][lateral]
    arms = {}
    for chain in chains:
        if guides.parents[chain.start] != "spine_02":
            continue
        width = guides.positions[chain.start][lateral] - center
        if abs(width) > .001 and (guides.positions[chain.end][lateral] - center) / width > 1:
            arms[chain.end] = (chain, width)
    return arms


def standing_legs(guides, chains):
    """Standing limbs on a biped or quadruped, with the midline at the parent joint."""
    if not {"pelvis", "spine_01"} <= guides.positions.keys():
        return {}
    lateral = abs(guides.axes[1]) - 1
    legs = {}
    for chain in chains:
        parent = guides.parents[chain.start]
        if parent not in ("pelvis", "chest"):
            continue
        center = guides.positions[parent][lateral]
        top = guides.positions[chain.start]
        height = top[2] - guides.positions[chain.end][2]
        side = top[lateral] - center
        if height > 0 and all((guides.positions[n][lateral] - center) * side > 0 for n in chain.joints):
            legs[chain.end] = (top[2], height, center, side)
    return legs


def surface_distances(topology, part, seeds, count=6):
    """Keep the nearest few different bone sources along actual triangle edges."""
    distances = {i: {} for i in part.vertices}
    heap = []
    for name, positions in seeds.items():
        for p in positions:
            v = min(part.vertices, key=lambda i: dist(p, topology.points[i]))
            heappush(heap, (dist(p, topology.points[v]), name, v))
    while heap:
        cost, name, i = heappop(heap)
        if name in distances[i] or len(distances[i]) >= count:
            continue
        distances[i][name] = cost
        for j in topology.neighbors[i]:
            if name not in distances[j] and len(distances[j]) < count:
                heappush(heap, (cost + dist(topology.points[i], topology.points[j]), name, j))
    return distances


def detached_limbs(topology, guides):
    """A whole disconnected limb must approach both the root and tip of one chain."""
    found = {}
    for chain in guides.limbs:
        a, b = guides.positions[chain.start], guides.positions[chain.end]
        reach = dist(a, b)
        if reach < 1e-6:
            continue
        nearest = min(range(len(topology.points)), key=lambda i: dist(b, topology.points[i]))
        part = topology.part_at[nearest]
        if dist(topology.points[nearest], b) > 0.20 * reach:
            continue
        if min(dist(a, topology.points[i]) for i in topology.parts[part].vertices) > reach * 0.32:
            continue
        # A continuous torso supporting several legs needs surface partitioning instead.
        found[part] = chain if part not in found else None
    return {i: chain for i, chain in found.items() if chain is not None and len(topology.parts) > 1}


def segmented_legs(topology, guides):
    """Find articulated assemblies by matching complete links before small joint caps."""
    chains = guides.limbs
    if len(chains) < 6 or len(topology.parts) < 2 * len(chains):
        return {}
    assigned, joints = {}, {}
    shells = [[topology.points[v] for v in part.vertices] for part in topology.parts]
    centers = [midpoint(*bounds(pts)) for pts in shells]
    for chain in chains:
        for a, b in zip(chain.joints, chain.joints[1:]):
            start, end = guides.positions[a], guides.positions[b]
            length = dist(start, end)
            middle = midpoint(start, end)
            best = .34 * length
            candidate = None
            for i, pts in enumerate(shells):
                if i in assigned or dist(centers[i], middle) > best:
                    continue
                # Require a long part that reaches both pivots and stays close to the link.
                error = max(min(dist(q, p) for p in pts) for q in (start, end))
                if error >= best:
                    continue
                error = max(error, max(dist(p, nearest_on_line(p, start, end)) for p in pts))
                if error < best:
                    best, candidate = error, i
            if candidate is None:
                return {}  # Never infer the rest of the character from a partial match.
            assigned[candidate] = a
            for joint in (a, b):
                joints[joint] = min(length, joints.get(joint, length))
    for i, pts in enumerate(shells):
        if i in assigned:
            continue
        radius = max(dist(centers[i], p) for p in pts)
        closest = min(joints, key=lambda n: dist(centers[i], guides.positions[n]))
        size = joints[closest]
        if radius < .30 * size and dist(centers[i], guides.positions[closest]) < .18 * size:
            assigned[i] = closest
    return assigned


class SkinPlan:
    def __init__(self, topology, guides, mode):
        self.topology = topology
        self.guides = guides
        self.mode = mode
        self.pivots = guides.positions
        self.rules = guides.skin_rules
        self.chains = guides.limbs
        self.shoulders = shoulder_spans(guides, self.chains)
        self.leg_bounds = {}
        forward = abs(guides.axes[0]) - 1
        lateral = abs(guides.axes[1]) - 1
        for end, (top, height, center, side) in standing_legs(guides, self.chains).items():
            # Below the lowest central surface the two legs separate. A fixed
            # height cut would split the chest of a low-slung quadruped.
            station = self.pivots[end][forward]
            bridge = min((p[2] for p in topology.points
                          if abs(p[lateral] - center) < .2 * abs(side)
                          and abs(p[forward] - station) < .65 * height), default=top)
            split = min(bridge - .02 * height, top - .15 * height)
            self.leg_bounds[end] = (top + .1 * height, split, center, side)
        self.regions = {n: limb.end for limb in self.chains for n in limb.joints}
        self.distal = {n for limb in self.chains for n in limb.joints[1:]}
        self.roles = {n: self.rules.get(n, {}).get("role", "Auto") for n in self.pivots}
        self.wheels = {n: spec["radius_cm"] for n, spec in guides.modules.items() if spec["label"] == "Wheel"}
        self.low, high = bounds(topology.points)
        self.span = max(b - a for a, b in zip(self.low, high))
        self.lines = defaultdict(list)
        for child, parent in guides.parents.items():
            if parent != "root" and child not in self.wheels and (
                    child not in self.regions or self.regions[child] == self.regions.get(parent)):
                self.lines[parent].append(self.pivots[child])
        self.solo = detached_limbs(topology, guides)
        self.segments = {} if self.solo else segmented_legs(topology, guides)
        branches = topology.trace_legs({c.end: self.pivots[c.end] for c in self.chains},
                                       abs(guides.axes[1]) - 1)
        self.connected = {v: name for name, (members, _) in branches.items() for v in members}
        self.feet = {c.end: c.joints[-2] for c in self.chains
                     if c.end in branches and len(c.joints) == 4 and c.joints[-2].startswith("ankle_")}
        self.separate = {n for c in self.solo.values() for n in c.joints}
        if self.segments:
            self.separate.update(self.regions)
        self.weights = [None] * len(topology.points)
        self.rigid_count = 0
        self.heads = [n for n in self.pivots if self.rules.get(n, {}).get("role") == "Head"
                      or (n.lower() == "head" and self.rules.get(n, {}).get("role", "Auto") == "Auto")]

    def distance(self, p, n):
        start = self.pivots[n]
        return min([dist(p, start)] + [dist(p, nearest_on_line(p, start, end)) for end in self.lines[n]])

    def closest(self, point, names):
        if not names:
            raise ValueError("No eligible bones. Check the region and exclusions.")
        return min(names, key=lambda n: (self.distance(point, n) + .025 * dist(point, self.pivots[n]), n))

    def wheel_for(self, points):
        # A wheel may own only parts inside its rim envelope. Bumpers, lights and
        # plates can be closer to the hub than the chassis without belonging to it.
        axle = abs(self.guides.axes[1]) - 1
        for name, radius in self.wheels.items():
            center = self.pivots[name]
            if all(abs(p[axle] - center[axle]) <= radius and
                   sum((p[i] - center[i])**2 for i in range(3) if i != axle) <= (1.10 * radius)**2
                   for p in points):
                return name

    def group(self, index, part, points):
        explicit = self.guides.part_owners.get(part.key)
        if explicit:
            return explicit, list(self.pivots), True
        if index in self.segments:
            owner = self.segments[index]
            return owner, [owner], True
        wheel = self.wheel_for(points)
        if wheel:
            return wheel, [wheel], True
        candidates = [n for n in self.pivots if n not in self.wheels and n not in self.separate]
        if index in self.solo:
            candidates = list(self.solo[index].joints)
        center = midpoint(*bounds(points))
        if self.segments:
            # Shells outside complete leg assemblies (e.g. eyes, wing covers,
            # antennae) follow a body pivot, never a nearby leg.
            owner = min(candidates, key=lambda n: dist(center, self.pivots[n]))
            return owner, candidates, True
        if self.solo and index not in self.solo and self.heads:
            # Keep small detached facial details rigid with the head. A manual
            # part assignment always takes priority over this geometric hint.
            head = self.closest(center, self.heads)
            radius = max(dist(p, center) for p in points)
            if radius < .15 * self.span and dist(center, self.pivots[head]) < .19 * self.span:
                return head, [head], True
        owner = self.closest(center, candidates)
        return owner, candidates, False

    def bone_seeds(self, names):
        result = {}
        for n in names:
            a = self.pivots[n]
            seeds = []
            for b in self.lines[n]:
                for t in (.14, .43, .72, .9):
                    seeds.append(tuple(x + t * (y - x) for x, y in zip(a, b)))
            result[n] = seeds or [a]
        return result

    def outside_arm(self, point, arm, width):
        # A short surface path through the armpit is not evidence that a chest
        # vertex belongs to the arm. Keep a transition around the shoulder socket.
        lateral = abs(self.guides.axes[1]) - 1
        across = (point[lateral] - self.pivots["spine_02"][lateral]) / width
        if across < .78:
            return True
        if across >= 1.4:
            return False
        axis = nearest_on_line(point, self.pivots[arm.start], self.pivots[arm.bend])
        return dist(point, axis) > .6 * abs(width)

    def body_region(self, point, candidates):
        if self.shoulders and "spine_02" in candidates:
            if "head" in candidates and self.guides.parents["head"] == "neck_01":
                neck, head = self.pivots["neck_01"], self.pivots["head"]
                lateral = abs(self.guides.axes[1]) - 1
                half = min(abs(width) for _, width in self.shoulders.values())
                # Keep the skull and facial details together. Leave the lower
                # part of the neck free for the normal surface blend.
                if (head[2] > neck[2] and point[2] >= neck[2] + .6 * (head[2] - neck[2])
                        and abs(point[lateral] - head[lateral]) < half):
                    return ["head"]
                chest = self.pivots["spine_02"]
                if (point[2] < neck[2] - .25 * (neck[2] - chest[2])
                        or abs(point[lateral] - head[lateral]) > half):
                    candidates = [n for n in candidates if n != "head"]
            for arm, width in self.shoulders.values():
                if self.outside_arm(point, arm, width):
                    candidates = [n for n in candidates if n not in arm.joints]
        if self.leg_bounds and "pelvis" in candidates:
            # Leave room for a soft hip crease but keep the opposite leg and
            # the back (including a curled tail) out of the limb's influence.
            lateral = abs(self.guides.axes[1]) - 1
            blocked = set()
            for end, (ceiling, split, center, side) in self.leg_bounds.items():
                if point[2] > ceiling or (point[2] < split and (point[lateral] - center) * side < 0):
                    blocked.add(end)
            candidates = [n for n in candidates if self.regions.get(n) not in blocked
                          and self.guides.parents[n] not in blocked]
        return candidates

    def allowed(self, owner, candidates, vertex=None, assigned=False):
        rule = self.rules.get(owner, {})
        region = rule.get("region")
        excluded = rule.get("exclude", ())
        role = self.roles[owner]
        # Apply the same boundary during propagation and one-ring relaxation.
        if vertex is not None and not assigned and not region and not excluded and role == "Auto":
            candidates = self.body_region(self.topology.points[vertex], candidates)
        result = []
        for n in candidates:
            if n in excluded:
                continue
            if region:
                if self.rules.get(n, {}).get("region") != region:
                    continue
            elif vertex is not None and self.connected:
                if n in self.regions and self.regions[n] != self.connected.get(vertex):
                    continue
            elif role in ("Body", "Head") and (n in self.regions or self.roles[n] == "Limb"):
                continue
            elif owner in self.distal or role == "Limb":
                if n in self.regions and self.regions.get(owner) != self.regions[n]:
                    continue
            result.append(n)
        return result

    def smooth(self, part, names, forced):
        if not names:
            raise ValueError("No bones in the selected skin region.")
        if not forced and self.spline_chain(part, names):
            return
        costs = surface_distances(self.topology, part, self.bone_seeds(names))
        eps = self.span * .003
        tips = [c.end for c in self.chains if c.end in names]
        fixed = set()
        for i in part.vertices:
            point = self.topology.points[i]
            row = costs[i]
            owner = forced or min(row, key=row.get)
            rule = self.rules.get(owner, {})
            choices = self.allowed(owner, names, i, assigned=bool(forced))
            if not choices:
                raise ValueError(f"No eligible influences for {owner}.")
            if ("owner" in rule or rule.get("mode") == "Rigid" or
                    self.roles[owner] in ("Accessory", "Eye") and rule.get("mode", "Auto") == "Auto"):
                target = rule.get("owner", owner)
                if target in rule.get("exclude", ()):
                    raise ValueError(f"Rigid owner {target} is excluded on {owner}.")
                self.weights[i] = {target: 1.0}
                fixed.add(i)
                continue
            # Lock the contact patch to the nearest endpoint, including split UV wedges.
            end = self.connected.get(i)
            if not forced and end in self.feet and end in choices and self.feet[end] in choices:
                # On a hinged foot the heel follows the last rotating link.
                # Pin just the toe ring to the IK target, not the entire foot.
                heel = self.feet[end]
                length = dist(self.pivots[end], self.pivots[heel])
                if dist(point, self.pivots[end]) <= 1.1 * length:
                    target = end if dist(point, self.pivots[end]) < .15 * length else heel
                    self.weights[i] = {target: 1.0}
                    fixed.add(i)
                    continue
            if tips and point[2] <= self.low[2] + .025 * self.span:
                tip = min(tips, key=lambda n: dist(point, self.pivots[n]))
                if tip in choices and dist(point, self.pivots[tip]) < .12 * self.span:
                    self.weights[i] = {tip: 1.0}
                    fixed.add(i)
                    continue
            ranked = []
            for n, cost in row.items():
                if n not in choices:
                    continue
                direct = self.distance(point, n)
                ranked.append((0.55 * cost + 0.45 * direct, n))
            if not ranked:
                ranked = [(self.distance(point, n), n) for n in choices]
            ranked.sort()
            radius = rule.get("blend_distance", 0) or self.span * .115
            falloff = rule.get("falloff", 2.0)
            best = ranked[0][0]
            weights = {}
            for distance, n in ranked[:rule.get("max_influences", 4)]:
                if distance - best >= radius:
                    break
                value = ((best + eps) / (distance + eps) * (1 - (distance - best) / radius)) ** falloff
                if value > 1e-5:
                    weights[n] = value
            total = sum(weights.values())
            self.weights[i] = {k: v / total for k, v in weights.items()}
        if len(names) > 1:
            self.relax(part, fixed, costs, names, forced)

    def spline_chain(self, part, names):
        """A monotone FK spine can blend by longitudinal station, including fins far from the axis."""
        if (len(names) < 4 or self.rules or self.guides.part_owners or
                any(spec["label"] != "FK" for spec in self.guides.modules.values())):
            return False
        if any(self.guides.parents[b] != a for a, b in zip(names, names[1:])):
            return False
        axis = next(i for i, value in enumerate(self.guides.axes) if abs(value) == 1)
        sign = self.guides.axes[axis]
        stations = [self.pivots[n][axis] * sign for n in names]
        if any(b <= a for a, b in zip(stations, stations[1:])):
            return False
        for vertex in part.vertices:
            x = self.topology.points[vertex][axis] * sign
            k = min(len(names)-2, max(0, bisect_right(stations, x)-1))
            u = k + (x-stations[k]) / (stations[k+1]-stations[k]) - .5
            start = floor(u)
            r = u - start
            # Cubic uniform B-spline. Contributions beyond the ends fold into
            # the first/last bone, preserving a partition of unity at both tips.
            basis = ((1-r)**3, 4-6*r*r+3*r**3, 1+3*r+3*r*r-3*r**3, r**3)
            weights = defaultdict(float)
            for j, f in enumerate(basis):
                if f > 0:
                    weights[names[min(len(names)-1, max(0, start+j-1))]] += f / 6
            self.weights[vertex] = dict(weights)
        return True

    def relax(self, part, fixed, costs, names, forced):
        # Give identical seam vertices the same one-ring. Short edges receive
        # greater weight so the transition doesn't fold across narrow triangles.
        points = self.topology.points
        ids = defaultdict(list)
        for i in part.vertices:
            ids[tuple(points[i])].append(i)
        rings = {}
        for point, group in ids.items():
            if any(i in fixed for i in group):
                continue
            neighbors = {tuple(points[j]) for v in group for j in self.topology.neighbors[v]} - {point}
            if not neighbors:
                continue
            owner = forced or min(costs[group[0]], key=costs[group[0]].get)
            rule = self.rules.get(owner, {})
            allowed = set(self.allowed(owner, names, group[0], assigned=bool(forced)))
            distance = rule.get("blend_distance", 0)
            strengths = {ids[p][0]: 1 / dist(p, point)**1.4 for p in sorted(neighbors)
                         if not distance or dist(p, point) <= distance}
            total = sum(strengths.values())
            if total:
                rings[point] = ([(j, value / total) for j, value in strengths.items()],
                                allowed, rule.get("max_influences", 4))
        for _ in range(8):
            updated = {}
            for point, (neighbors, allowed, limit) in rings.items():
                row = defaultdict(float)
                for n, weight in self.weights[ids[point][0]].items():
                    row[n] = .4 * weight
                for j, scale in neighbors:
                    for n, weight in self.weights[j].items():
                        if n in allowed:
                            row[n] += .6 * scale * weight
                ranked = sorted(row.items(), key=lambda v: (-v[1], v[0]))[:limit]
                total = sum(v for _, v in ranked)
                updated[point] = {n: v / total for n, v in ranked}
            for point, row in updated.items():
                for i in ids[point]:
                    self.weights[i] = row

    def solve(self):
        parts = self.topology.parts
        if self.mode == "Rigid" and len(parts) == 1 and not self.guides.part_owners:
            raise ValueError("Rigid needs separate parts. Use Smooth for a connected surface.")
        keys = [p.key for p in parts]
        if any(keys.count(key) != 1 for key in self.guides.part_owners):
            raise ValueError("An assigned mesh part is missing or ambiguous. Reassign parts on this mesh.")
        for index, part in enumerate(parts):
            points = [self.topology.points[i] for i in part.vertices]
            owner, names, assigned = self.group(index, part, points)
            rule = self.rules.get(owner, {})
            # On a connected character a local rigid rule must not freeze the
            # whole mesh merely because its bounding box is centered on that joint.
            mode = rule.get("mode", "Auto") if assigned or len(parts) > 1 else self.mode
            if mode == "Auto":
                mode = "Rigid" if assigned or rule.get("role") in ("Eye", "Accessory") else self.mode
            if mode == "Auto":
                lo, hi = bounds(points)
                inside = sum(all(a <= v <= b for a, b, v in zip(lo, hi, p)) for p in self.pivots.values())
                mode = "Rigid" if len(parts) > 1 and inside < 2 and index not in self.solo else "Smooth"
            if mode == "Rigid" or assigned and "owner" in rule:
                target = rule.get("owner", owner)
                if target in rule.get("exclude", ()):
                    raise ValueError(f"Rigid owner {target} is excluded on {owner}.")
                for i in part.vertices:
                    self.weights[i] = {target: 1.0}
                self.rigid_count += 1
            else:
                self.smooth(part, self.allowed(owner, names) if assigned else names, owner if assigned else None)
        return self.weights


def compute_weights(points, faces, guides, mode="Auto"):
    guides.validate()
    return SkinPlan(Topology(points, faces), guides, mode).solve()
