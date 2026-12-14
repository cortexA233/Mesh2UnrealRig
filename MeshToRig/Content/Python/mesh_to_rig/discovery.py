"""Geometry-only suggestions. Always show the proposed fit for review in the UI."""
from collections import defaultdict
from heapq import heappop, heappush
from math import dist

from .binding import read_mesh
from .guides import FRAMES, Guides, Surface, bounds, midpoint
from .profiles import PROFILES, center
from .topology import Topology


def groups(topology, ids):
    unseen = set(ids)
    while unseen:
        pending, group = [unseen.pop()], []
        while pending:
            i = pending.pop()
            group.append(i)
            for j in topology.neighbors[i]:
                if j in unseen:
                    pending.append(j)
                    unseen.remove(j)
        yield group


def mechanical(topology, axis):
    """Search for a thin support ending under a shade or a repeated radial blade assembly."""
    p = topology.points
    boxes = [(part.vertices, *bounds([p[i] for i in part.vertices])) for part in topology.parts]
    low, high = bounds(p)
    height = high[2] - low[2]
    base = max((r for r in boxes if r[1][2] <= low[2]+.01*height),
               key=lambda r: len(r[0]), default=None)
    if not base or len(boxes) < 3:
        return
    lateral = 1-axis
    blades = defaultdict(list)
    for ids, lo, hi in boxes:
        size = [b-a for a, b in zip(lo, hi)]
        if size[2] > height * .22 and size[lateral] > height * .18 and size[axis] < height * .2:
            blades[len(ids)].append((ids, lo, hi))
    for matching in blades.values():
        if len(matching) < 3:
            continue
        tip = center([p[i] for ids, _, _ in matching for i in ids], None)
        hubs = [midpoint(lo, hi) for ids, lo, hi in boxes if lo[2] < tip[2] < hi[2]
                and lo[lateral] < tip[lateral] < hi[lateral] and hi[axis]-lo[axis] > height*.2]
        if hubs:
            return min(hubs, key=lambda v: dist(v, tip)), tip
    for ids, lo, hi in boxes:
        if (hi[2] - lo[2] > .45*height and lo[2] < low[2]+.2*height
                and hi[lateral]-lo[lateral] < .12*height and hi[2] < high[2]-.03*height):
            tip = center([p[i] for i in ids if p[i][2] >= hi[2]-.04*height], None)
            return midpoint(base[1], base[2]), tip


def classify(points, faces):
    topology = Topology(points, faces)
    lo, hi = bounds(points)
    size = [b-a for a, b in zip(lo, hi)]
    mid = midpoint(lo, hi)
    cloud = {tuple(round(90*(v-c)/max(size)) for v, c in zip(p, mid)) for p in points}
    scores = [sum(tuple(-v if i == axis else v for i, v in enumerate(p)) in cloud for p in cloud)
              / len(cloud) for axis in (0, 1)]
    side = int(scores[1] > scores[0])
    axis = 1-side
    floor = [i for i, p in enumerate(points) if p[2] <= lo[2]+size[2]*.025]
    contacts = list(groups(topology, floor))
    count = len(contacts)
    high = center([p for p in points if p[2] >= hi[2] - size[2]*.18], mid)
    forward = high[axis] - mid[axis]
    pivots = None
    if count == 2 and size[2] > size[axis] * 1.4 and size[side] > .38*size[2]:
        profile = "Biped"
        feet = center([points[i] for i in floor], mid)
        shin = center([p for p in points if .08*size[2] < p[2]-lo[2] < .28*size[2]], mid)
        forward = feet[axis]-shin[axis]
    elif count == 4:
        try:
            PROFILES["Vehicle"](Surface(points, faces, "+" + "XY"[axis]), 8)
            profile = "Vehicle"
            forward = sum(p[axis]-mid[axis] for p in points)/len(points)
        except ValueError:
            profile = "Quadruped"
    elif count in (6, 8):
        profile = "Hexapod" if count == 6 else "Spider"
        if count == 8:
            forward *= -1
        elif len(topology.parts) > count:
            body = max(topology.parts, key=lambda p: len(p.vertices))
            forward = mid[axis] - center([points[i] for i in body.vertices], mid)[axis]
    else:
        pivots = mechanical(topology, axis)
        if pivots:
            profile = "Custom"
            forward = pivots[1][axis] - pivots[0][axis]
        elif max(size) > 2.35 * min(size):
            profile = "Chain"
            axis = size.index(max(size))
            if axis == 2:
                forward = size[2]
            else:
                def thickness(end):
                    band = [p[side] for p in points if abs(p[axis]-end) <= .23 * size[axis]]
                    return max(band) - min(band)
                forward = thickness(lo[axis])-thickness(hi[axis])
        else:
            profile = "Custom"
    facing = ("+" if forward >= 0 else "-") + "XYZ"[axis]
    skin = ("Rigid" if profile in ("Custom", "Vehicle") else
            "Auto" if len(topology.parts) > 3*count and count >= 6 else "Smooth")
    return dict(profile=profile, facing=facing, skin=skin, contacts=count, symmetry=round(scores[side], 3),
                ambiguous=(abs(forward) < .02*size[axis] or scores[side] < .55
                           or (profile == "Custom" and not pivots)), pivots=pivots)


def recommend(source):
    return classify(*read_mesh(source)[1:])


def distances(topology, region, seeds):
    allowed = set(region)
    costs, queue = {}, []
    for i in seeds:
        costs[i] = 0.
        heappush(queue, (0., i))
    while queue:
        cost, i = heappop(queue)
        if cost != costs[i]:
            continue
        for j in topology.neighbors[i]:
            if j in allowed:
                d = cost + dist(topology.points[i], topology.points[j])
                if d < costs.get(j, float("inf")):
                    costs[j] = d
                    heappush(queue, (d, j))
    return costs


def trace(topology, region, seeds, count):
    """Center a chain on bands of surface distance, even when the tip folds back."""
    costs = distances(topology, region, seeds)
    step = max(costs.values(), default=0) / count
    if step < .001:
        return []
    bands = [[] for _ in range(count)]
    for i, d in costs.items():
        bands[min(int(d/step), count-1)].append(topology.points[i])
    return [center(band, None) for band in bands if band]


def add_branch(tree, parent, prefix, path, suffix=""):
    for i, point in enumerate(path, 1):
        if parent != "root" and dist(tree.positions[parent], point) < .001:
            continue
        parent = tree.joint(f"{prefix}_{i:02d}{suffix}", parent, point)


def curved_chain(topology, direction, segments):
    if not 2 <= segments <= 64:
        raise ValueError("Use 2 to 64 stations.")
    p = topology.points
    region = max((part.vertices for part in topology.parts),
                 key=lambda ids: dist(*bounds([p[i] for i in ids])))
    axis = "XYZ".index(direction[1])
    sign = 1 if direction[0] == "+" else -1
    end = max(region, key=lambda i: sign*p[i][axis])
    costs = distances(topology, region, [end])
    start = max(costs, key=costs.get)
    tree = Guides(axes=FRAMES[direction])
    path = trace(topology, region, [start], segments)
    if len(path) < 2:
        raise ValueError("The surface has too few stations for a chain.")
    add_branch(tree, "root", "link", path)
    # The longitudinal spline cannot distinguish a folded tail from the upright trunk.
    # Explicit surface distance rules route these stations through geodesic weighting.
    for name in tree.positions:
        tree.skin_rules[name] = {"falloff": 2.}
    return tree


def extensions(tree, topology, parent, axis, sign, cut, prefix, links, suffix="", minimum=4):
    outside = {i for i, p in enumerate(topology.points) if sign*(p[axis]-cut) > 0}
    branches = []
    for region in groups(topology, outside):
        base = [i for i in region if topology.neighbors[i] - outside]
        if len(region) < minimum or not base:
            continue
        path = trace(topology, region, base, links)
        if len(path) > 1:
            branches.append(path)
    # Number paired digits consistently in the forward frame on either side.
    forward = next(i for i, a in enumerate(tree.axes) if abs(a) == 1)
    branches.sort(key=lambda path: -tree.axes[forward] * path[-1][forward])
    for i, path in enumerate(branches, 1):
        add_branch(tree, parent, f"{prefix}_{i:02d}", path, suffix)
    return len(branches)


def fit_extensions(source, guides, parent, direction, cut_cm, prefix="extra", links=3):
    """Detect branches past a mesh-local plane. Return a new tree with independent FK chains."""
    from copy import deepcopy
    if parent not in guides.positions or direction not in FRAMES or not 2 <= links <= 16:
        raise ValueError("Choose a parent guide, signed axis and 2–16 links.")
    tree = deepcopy(guides)
    topology = Topology(*read_mesh(source)[1:])
    if not extensions(tree, topology, parent, "XYZ".index(direction[1]), 1 if direction[0] == "+" else -1,
                      cut_cm, prefix, links):
        raise ValueError("No connected branches cross that plane.")
    tree.validate()
    return tree


def digits(tree, topology):
    side = abs(tree.axes[1]) - 1
    for suffix in ("_l", "_r"):
        hand = "hand" + suffix
        wrist = tree.positions[hand][side]
        sign = 1 if wrist > tree.positions["lowerarm" + suffix][side] else -1
        span = max(sign*(p[side]-wrist) for p in topology.points)
        # Use the cut which separates the most real branches. Do not invent five fingers on a mitten.
        candidates = []
        for fraction in (.25, .35, .45, .55, .65):
            cut = wrist + fraction * span * sign
            ids = {i for i, p in enumerate(topology.points) if sign*(p[side]-cut) > 0}
            count = sum(len(r) >= 6 and any(topology.neighbors[i] - ids for i in r)
                        for r in groups(topology, ids))
            if 2 <= count <= 6:
                candidates.append((count, -fraction, cut))
        if candidates:
            extensions(tree, topology, hand, side, sign, max(candidates)[2], "digit", 3, suffix, 6)


def curled_tail(tree, topology):
    if "tail_01" in tree.positions:
        return
    axis = next(i for i, a in enumerate(tree.axes) if abs(a) == 1)
    sign = tree.axes[axis]
    points = topology.points
    low, high = bounds(points)
    height = high[2]-low[2]
    hip = tree.positions["pelvis"][axis]
    cutoff = low[2] + height*.665
    ids = {i for i, p in enumerate(points) if p[2] > cutoff and sign*(p[axis]-hip) < .28*height}
    for region in sorted(groups(topology, ids), key=len, reverse=True):
        if min(sign*(points[i][axis]-hip) for i in region) > -.04*height:
            continue
        base = [i for i in region if any(points[j][2] <= cutoff for j in topology.neighbors[i])]
        path = trace(topology, region, base, 5)
        if len(path) == 5 and max(p[2] for p in path) > cutoff+.08*height:
            add_branch(tree, "pelvis", "tail", path)
            break


def fit_smart(source, segments=8, *, facing=None):
    _, points, faces = read_mesh(source)
    guess = classify(points, faces)
    direction = facing or guess["facing"]
    profile = guess["profile"]
    topology = Topology(points, faces)
    if direction not in FRAMES or (profile != "Chain" and direction.endswith("Z")):
        raise ValueError("Choose a horizontal facing for standing profiles.")
    if profile == "Chain" and direction.endswith("Z"):
        tree = curved_chain(topology, direction, segments)
    elif profile == "Custom" and guess["pivots"]:
        tree = Guides(axes=FRAMES[direction])
        base, tip = guess["pivots"]
        tree.joint("base", "root", base)
        tree.joint("tip", "base", tip)
    else:
        surface = Surface(points, faces, direction)
        tree = surface.to_mesh(PROFILES[profile](surface, segments))
        if profile == "Quadruped":
            curled_tail(tree, topology)
        elif profile == "Biped":
            digits(tree, topology)
    tree.validate()
    return tree
