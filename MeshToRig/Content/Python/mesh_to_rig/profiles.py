"""Built-in fits. Register additional fitters with register_profile(name, function)."""

import json
from copy import deepcopy
from math import dist, isfinite

from .guides import Guides, bounds, midpoint
from .topology import Topology


PROFILES = {}


def register_profile(name, fitter):
    """A fitter takes (Surface, segment_count) and returns a Guides tree in facing space."""
    if not name.strip() or name in PROFILES or not callable(fitter):
        raise ValueError(f"Invalid or duplicate profile: {name}")
    PROFILES[name] = fitter


def load_profile(path):
    """Read a branching template, with coordinates relative to the mesh bounds."""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    name = path.stem

    def fit_template(surface, segments):
        guides = Guides()
        for joint, parent, point in data["joints"]:
            # Saved guide edits may extend past the mesh, for example a tail tip.
            if len(point) != 3 or not all(isinstance(x, (int, float)) and isfinite(x)
                                         and (data.get("version") in (2, 3) or 0 <= x <= 1) for x in point):
                raise ValueError(f"{joint} needs three valid normalized coordinates.")
            location = [a + t * span for a, t, span in zip(surface.low, point, surface.size)]
            guides.joint(joint, parent, location)
        for start, bend, end, pole in data.get("ik", []):
            guides.ik(start, bend, end, pole)
        modules = data.get("modules", {})
        if not isinstance(modules, dict):
            raise ValueError("Expected a modules object keyed by guide name.")
        for joint, spec in modules.items():
            if joint in guides.modules or not isinstance(spec, dict):
                raise ValueError(f"Invalid or duplicate module at {joint}.")
            module = dict(spec)
            if module.get("label") == "Wheel" and "reference_span" in data:
                span = data["reference_span"]
                if not isinstance(span, (float, int)) or not isfinite(span) or span <= 0:
                    raise ValueError("Expected a positive reference_span.")
                module["radius_cm"] = float(module.get("radius_cm", 0)) * max(surface.size) / span
            guides.modules[joint] = module
        guides.skin_rules = deepcopy(data.get("skin_rules", {}))
        guides.part_owners = deepcopy(data.get("part_owners", {}))
        guides.validate()
        if "reference_span" in data and guides.skin_rules:
            span = data["reference_span"]
            if not isinstance(span, (float, int)) or not isfinite(span) or span <= 0:
                raise ValueError("Expected a positive reference_span.")
            for rule in guides.skin_rules.values():
                if "blend_distance" in rule:
                    rule["blend_distance"] *= max(surface.size) / span
        return guides

    if not isinstance(data, dict) or not isinstance(data.get("joints"), list):
        raise ValueError("Expected a joints list.")
    register_profile(name, fit_template)


def center(points, default):
    return midpoint(*bounds(points)) if points else default


def interpolate(a, b, fraction):
    return tuple(x + fraction * (y - x) for x, y in zip(a, b))


def split(points, axis):
    """Separate the two sides of a slice at its largest interior gap."""
    ordered = sorted(points, key=lambda p: p[axis])
    if len(ordered) < 4:
        raise ValueError("Could not separate the legs. Check the body type and facing axis.")
    margin = max(1, len(ordered) // 16)
    cut = max(range(margin, len(ordered) - margin + 1),
              key=lambda i: ordered[i][axis] - ordered[i - 1][axis])
    return ordered[:cut], ordered[cut:]


def legs(surface, guides, parent, tag, feet, knees, hip_z, direction):
    height = surface.size[2]
    for side, foot, knee in zip(("_l", "_r"), split(feet, 1), split(knees, 1)):
        ankle = surface.snap(center(foot, None), height * (0.12 if tag else 0.085))
        bend = surface.snap(center(knee, None), height * 0.1)
        if tag:
            base = surface.snap((ankle[0], ankle[1], hip_z), height * 0.12)
            # Project close-to-straight legs into a sagittal plane. A tiny side
            # offset must not turn the knee outward when the body crouches.
            t = (bend[2] - ankle[2]) / max(.001, base[2] - ankle[2])
            axis = interpolate(ankle, base, t)
            if dist(bend, axis) < .025 * height and bend not in surface.spheres:
                if abs(bend[0] - axis[0]) > .005 * height:
                    sign = 1 if bend[0] > axis[0] else -1
                else:
                    sign = direction
                bend = (axis[0] + sign * height * .025, axis[1], bend[2])
        else:
            base = surface.snap((bend[0], bend[1], hip_z), height * 0.09)
            # Sub-centimeter offsets on an almost straight humanoid leg can
            # point the knee at the other leg. Keep its bend in the forward plane.
            t = (bend[2] - ankle[2]) / max(.001, base[2] - ankle[2])
            axis = interpolate(ankle, base, t)
            if bend not in surface.spheres and dist(bend, axis) < .025 * height:
                bend = (axis[0] + .015 * height, axis[1], bend[2])
        if min(dist(base, bend), dist(ankle, bend)) < 0.04 * height:
            raise ValueError("Could not resolve separate hip, knee and ankle pivots.")
        upper = guides.joint(tag + "thigh" + side, parent, base)
        lower = guides.joint(tag + "calf" + side, upper, bend)
        end = guides.joint(tag + "foot" + side, lower, ankle)
        guides.ik(upper, lower, end, (direction, 0, 0))
        if not tag:
            floor = surface.low[2]
            sole = [p for p in surface.points if p[2] < floor + 0.055 * height
                    and (p[1] < surface.center[1]) == (side == "_l")]
            if sole:
                tip = max(p[0] for p in sole)
                if tip - ankle[0] > 0.035 * height:
                    guides.joint("ball" + side, end,
                                 (ankle[0] + (tip - ankle[0]) * 0.62, ankle[1], floor + 0.02 * height))


def biped(surface, segments):
    _, width, height = surface.size
    if height <= 0 or width < 0.38 * height:
        raise ValueError("Use an upright T/A pose with arms away from the torso. Check facing.")
    mid = surface.center[1]
    floor = surface.low[2]
    half = width / 2
    def height_at(t):
        return floor + height * t

    def torso(t):
        z = height_at(t)
        row = [p for p in surface.section(2, z) if abs(p[1] - mid) < half * 0.30]
        p = center(row, (surface.center[0], mid, z))
        return p[0], mid, z

    arms = {}
    for side, sign in (("_l", -1), ("_r", 1)):
        def arm_point(t):
            y = mid + half * sign * t
            row = [p for p in surface.section(1, y) if p[2] > height_at(0.30)]
            return center(row, (surface.center[0], y, height_at(0.76)))
        elbow = surface.snap(arm_point(0.50), height * 0.09)
        wrist = surface.snap(arm_point(0.83), height * 0.10)
        shoulder = interpolate(elbow, wrist, -0.90)
        shoulder = (shoulder[0], mid + sign * min(width * 0.10, height * 0.13),
                    max(height_at(0.66), min(shoulder[2], height_at(0.86))))
        shoulder = surface.snap(shoulder, height * 0.095)
        arms[side] = shoulder, elbow, wrist

    joint_height = (arms["_l"][0][2] + arms["_r"][0][2]) * 0.5
    hips = [p for p in surface.spheres if height_at(0.39) < p[2] < height_at(0.58)
            and 0.015 * height < abs(p[1] - mid) < 0.16 * height]
    pelvis_pos = midpoint(*hips) if len(hips) == 2 else torso(0.50)
    neck_pos = surface.snap((arms["_l"][0][0], mid, joint_height + 0.035 * height), height * 0.05)
    head_pos = surface.snap(torso(0.875), height * 0.08)
    if head_pos[2] <= neck_pos[2] + height * 0.02:
        head_pos = torso(0.91)

    guides = Guides()
    pelvis = guides.joint("pelvis", "root", pelvis_pos)
    waist = guides.joint("spine_01", pelvis, interpolate(pelvis_pos, neck_pos, 0.24))
    chest = guides.joint("spine_02", waist, interpolate(pelvis_pos, neck_pos, 0.58))
    neck = guides.joint("neck_01", chest, neck_pos)
    guides.joint("head", neck, head_pos)
    legs(surface, guides, pelvis, "", surface.section(2, height_at(0.105)),
         surface.section(2, height_at(0.28)), pelvis_pos[2], 1)
    for side, (shoulder, elbow, wrist) in arms.items():
        upper = guides.joint("upperarm" + side, chest, shoulder)
        lower = guides.joint("lowerarm" + side, upper, elbow)
        hand = guides.joint("hand" + side, lower, wrist)
        guides.ik(upper, lower, hand, (-1, 0, 0))
    return guides


def quadruped(surface, segments):
    height = surface.size[2]
    floor = surface.low[2]
    if height <= 0 or surface.size[0] < height * 0.45:
        raise ValueError("Choose the forward axis along the animal's body.")
    rear_feet, fore_feet = split(surface.section(2, floor + 0.065 * height), 0)
    rear = center(rear_feet, None)
    fore = center(fore_feet, None)
    if fore[0] - rear[0] < 0.16 * height:
        raise ValueError("The front and rear leg pairs need to be separated.")
    # Trace upward from the two foot pairs. A low tail can cross a knee-height
    # slice and otherwise drag the entire pelvis behind the rear legs.
    def knee_band(anchor, fraction):
        width = (fore[0] - rear[0]) * .30
        band = surface.section(2, floor + height * fraction)
        return [p for p in band if abs(p[0] - anchor[0]) < width]
    rear_knees = knee_band(rear, .24)
    fore_knees = knee_band(fore, .32)
    mid = (rear[1] + fore[1]) * 0.5
    trunk = surface.section(0, (rear[0] + fore[0]) * 0.5)
    back_z = max(floor + height * 0.53, center(trunk, surface.center)[2])
    rump = (rear[0], mid, back_z)
    chest = (fore[0], mid, back_z)
    muzzle = [p for p in surface.points if p[0] > fore[0] and p[2] > back_z]
    head = center(muzzle, (surface.high[0], mid, floor + height * 0.85))
    guides = Guides()
    hips = guides.joint("pelvis", "root", rump)
    spine = guides.joint("spine_01", hips, midpoint(rump, chest))
    shoulders = guides.joint("chest", spine, chest)
    neck = guides.joint("neck_01", shoulders, interpolate(chest, head, 0.46))
    guides.joint("head", neck, head)
    legs(surface, guides, hips, "hind_", rear_feet, rear_knees, back_z, 1)
    legs(surface, guides, shoulders, "front_", fore_feet, fore_knees, back_z, -1)
    # A tail is optional. Include it only if the model extends well beyond the rump.
    length = fore[0] - rear[0]
    # Bent rear knees can sit far ahead of the rump. Measure from the hips too.
    rear_x = min(rear[0], *(guides.positions["hind_thigh" + side][0] for side in ("_l", "_r")))
    if rear_x - surface.low[0] > 0.35 * length:
        parent = hips
        for i in range(1, 5):
            x = rear[0] - (rear[0] - surface.low[0]) * i / 4.4
            section = [p for p in surface.section(0, x) if abs(p[1] - mid) < 0.14 * height]
            if not section:
                break
            parent = guides.joint(f"tail_{i:02d}", parent, center(section, None))
    return guides


def arch_legs(surface, pairs):
    """Detect whole, unbranched legs spanning the floor and an outer high point."""
    cx, cy, _ = surface.center
    length, width, height = surface.size
    sides = {"_l": [], "_r": []}
    for part in Topology(surface.points, surface.triangles).parts:
        points = [surface.points[v] for v in part.vertices]
        lo, hi = bounds(points)
        if lo[2] > surface.low[2] + height * .06 or hi[2] - lo[2] < height * .4:
            continue
        if lo[1] <= cy <= hi[1] or hi[1] - lo[1] < width * .12:
            continue
        tip = center([p for p in points if p[2] <= lo[2] + height * .035], None)
        radii = [dist((cx, cy), p[:2]) for p in points]
        cutoff = min(radii) + .027 * max(length, width)
        base = center([p for p, r in zip(points, radii) if r <= cutoff], None)
        bend = center([p for p in points if p[2] >= hi[2] - .06 * height], None)
        if bend[2] <= base[2] or abs(tip[1] - cy) < abs(base[1] - cy) + .1 * width:
            continue
        sides["_l" if tip[1] < cy else "_r"].append((base, bend, tip))
    if not all(len(legs) == pairs for legs in sides.values()):
        return None  # Continuous skin or mechanical segments use the slice fit below.
    for row in sides.values():
        row.sort(key=lambda item: item[2][0], reverse=True)
    return sides


def foot_hinge(points, base, bend, tip):
    """Find a low, projecting foot on a tightly folded, continuous leg."""
    length = dist(bend, tip)
    rise = bend[2] - tip[2]
    if rise <= 0 or length < 1.7 * dist(base, bend):
        return None
    # A long final link leaves too little room to fold a two-bone chain.
    # Require an actual corner in the lower leg, not just a long straight shin.
    lower = [p for p in points if .04 * rise < p[2] - tip[2] < .30 * rise]
    if not lower:
        return None
    def offset(p):
        line = interpolate(tip, bend, (p[2] - tip[2]) / rise)
        return dist(p, line)
    corner = max(lower, key=offset)
    ring = [p for p in lower if dist(p, corner) <= .04 * length]
    ankle = center(ring, None)
    if (len(set(ring)) >= 3 and offset(ankle) > .10 * length
            and .13 * length < dist(tip, ankle) < .38 * length):
        return ankle


def multi_leg(surface, pairs):
    """Find separate feet at ground level, then follow each row toward the trunk."""
    length, width, height = surface.size
    cx, cy, _ = surface.center
    floor = surface.low[2]
    if min(surface.size) <= 0:
        raise ValueError("A multi-leg fit requires a 3D mesh.")
    guides = Guides()
    arches = arch_legs(surface, pairs)
    z = (sum(row[0][2] for side in arches.values() for row in side) / (2 * pairs)
         if arches else floor + height * .58)
    body = guides.joint("thorax", "root", (cx, cy, z))
    rear_x = cx - length * (.25 if arches else .21)
    rear_section = [p for p in surface.section(0, rear_x) if abs(p[1] - cy) < width * .14]
    rear_z = center(rear_section, (rear_x, cy, z))[2] if arches else z
    guides.joint("abdomen", body, (rear_x, cy, rear_z))
    guides.joint("head", body, (cx + length * (.09 if arches else .18), cy, z + height * .05))
    if arches:
        for side, rows in arches.items():
            for number, (base, bend, foot) in enumerate(rows, 1):
                add_leg(guides, body, number, side, base, bend, foot)
        return guides
    section = surface.section(2, floor + height * 0.08)
    legs = []
    for side, sign in (("_l", -1), ("_r", 1)):
        feet = sorted((p for p in section if sign * (p[1] - cy) > 0), reverse=True)
        groups = []
        for point in feet:
            if not groups or groups[-1][-1][0] - point[0] > length * 0.035:
                groups.append([])
            groups[-1].append(point)
        if len(groups) != pairs:
            raise ValueError(f"Expected {pairs} distinct feet on each side. Check the pose and forward axis.")
        for number, group in enumerate(groups, 1):
            foot = surface.snap(center(group, None), height * 0.09)
            dx = foot[0] - cx
            base = surface.snap((cx + dx * 0.32, cy + sign * width * 0.1, z), height * 0.10)
            estimate = (cx + dx * .7, cy + (foot[1] - cy) * .72, floor + height * .90)
            # A raised antenna can be taller than every leg. Prefer a nearby
            # ball joint on the same side over a fraction of that total height.
            candidates = [p for p in surface.spheres if sign * (p[1] - cy) > width * .15
                          and p[2] > z and dist(p, estimate) < height * .27]
            bend = min(candidates, key=lambda p: dist(p, estimate), default=estimate)
            legs.append((number, side, base, bend, foot))
    topology = Topology(surface.points, surface.triangles)
    branches = topology.trace_legs({i: row[-1] for i, row in enumerate(legs)}, 1)
    for i, (number, side, base, bend, foot) in enumerate(legs):
        ankle = None
        if branches:
            ids, roots = branches[i]
            points = [surface.points[i] for i in ids]
            hip = center([surface.points[i] for i in roots], None)
            peak = max(p[2] for p in points)
            knee = center([p for p in points if p[2] >= peak - height * .05], None)
            if peak > hip[2] + .10 * height and dist(hip, knee) > height * .12:
                base, bend = hip, knee
                # Long, splayed toes can extend far beyond the 8% grouping
                # section. Lock the actual floor contact rather than the shin.
                low = min(p[2] for p in points)
                foot = center([p for p in points if p[2] < low + height * .016], None)
                ankle = foot_hinge(points, base, bend, foot)
        add_leg(guides, body, number, side, base, bend, foot, ankle)
    return guides


def add_leg(guides, body, number, side, base, bend, foot, ankle=None):
    suffix = f"_{number:02d}{side}"
    hip = guides.joint("hip" + suffix, body, base)
    knee = guides.joint("knee" + suffix, hip, bend)
    if ankle is not None:
        hinge = guides.joint("ankle" + suffix, knee, ankle)
        tip = guides.joint("foot" + suffix, hinge, foot)
        guides.label(tip, "FABRIK", links=3)
        return
    tip = guides.joint("foot" + suffix, knee, foot)
    guides.ik(hip, knee, tip, (0, 0, 1))


def vehicle(surface, segments):
    """Fit four independent round tire shells with axles along the lateral axis."""
    length, width, height = surface.size
    cx, cy, _ = surface.center
    wheels = {}
    for part in surface.parts:
        points = [surface.points[i] for i in part]
        lo, hi = bounds(points)
        x, y, z = midpoint(lo, hi)
        dx, dy, dz = (b - a for a, b in zip(lo, hi))
        if (len(points) < 12 or dx <= 0 or abs(dx - dz) > 0.12 * dx or dy > dx
                or lo[2] > surface.low[2] + 0.06 * height or abs(y - cy) < 0.20 * width
                or abs(x - cx) < 0.09 * length):
            continue
        # Reject square blocks whose diagonal exceeds a tire's circular envelope.
        if max(dist((px, pz), (x, z)) for px, _, pz in points) > dx * 0.57:
            continue
        name = ("front" if x > cx else "rear") + ("_l" if y < cy else "_r")
        if name not in wheels or dx > wheels[name][0]:
            wheels[name] = (dx, (x, y, z))
    if len(wheels) != 4:
        raise ValueError("Vehicle needs four distinct, round tire shells on the ground. Check the forward axis.")
    guides = Guides()
    guides.joint("chassis", "root", surface.center)
    for name, (diameter, point) in sorted(wheels.items()):
        joint = guides.joint("wheel_" + name, "chassis", point)
        guides.label(joint, "Wheel", radius_cm=diameter * 0.5, steer=name.startswith("front"))
    return guides


def chain(surface, segments):
    if not 2 <= segments <= 64:
        raise ValueError("Use 2 to 64 joints for a chain.")
    guides = Guides()
    parent = "root"
    for i in range(segments):
        # Slice along the requested base-to-tip direction, following the local center.
        x = surface.low[0] + surface.size[0] * (i + 0.5) / segments
        point = center(surface.section(0, x), (x, *surface.center[1:]))
        parent = guides.joint(f"link_{i + 1:02d}", parent, point)
    return guides


def custom(surface, segments):
    guides = Guides()
    guides.joint("base", "root", surface.center)
    guides.joint("tip", "base", interpolate(surface.center, surface.high, 0.45))
    return guides


register_profile("Biped", biped)
register_profile("Quadruped", quadruped)
register_profile("Hexapod", lambda surface, segments: multi_leg(surface, 3))
register_profile("Spider", lambda surface, segments: multi_leg(surface, 4))
register_profile("Vehicle", vehicle)
register_profile("Chain", chain)
register_profile("Custom", custom)
