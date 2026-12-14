"""The fitting API uses mesh-local cm. Profiles can branch anywhere in the tree."""

from dataclasses import dataclass, field
from math import dist, isfinite
import re

from .modules import resolve_limbs
from .rules import validate_rules


def midpoint(a, b):
    return tuple((x + y) * 0.5 for x, y in zip(a, b))


def bounds(points):
    if not points:
        raise ValueError("The selected mesh has no vertices.")
    low = tuple(min(p[i] for p in points) for i in range(3))
    high = tuple(max(p[i] for p in points) for i in range(3))
    return low, high


@dataclass
class Guides:
    positions: dict = field(default_factory=dict)
    parents: dict = field(default_factory=dict)
    modules: dict = field(default_factory=dict)
    axes: tuple = (1, 2, 3)
    skin_rules: dict = field(default_factory=dict)
    part_owners: dict = field(default_factory=dict)

    @property
    def limbs(self):
        return resolve_limbs(self.parents, self.modules)

    def label(self, name, label, **attributes):
        candidate = {**self.modules, name: {"label": label, **attributes}}
        resolve_limbs(self.parents, candidate)
        self.modules = candidate

    def joint(self, name, parent, position):
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name):
            raise ValueError(f"Invalid joint name: {name}")
        if name.lower() in ("root", "none") or any(k.lower() == name.lower() for k in self.positions):
            raise ValueError(f"Duplicate or reserved name: {name}")
        if parent != "root" and parent not in self.positions:
            raise ValueError(f"Define {parent} before its child {name}.")
        self.positions[name] = tuple(position)
        self.parents[name] = parent
        return name

    def ik(self, start, bend, end, pole):
        if start not in self.positions or self.parents.get(bend) != start or self.parents.get(end) != bend:
            raise ValueError(f"{start}, {bend}, {end} must form a direct two-bone chain.")
        if end in self.modules:
            raise ValueError(f"Duplicate module at {end}.")
        self.label(end, "TwoBoneIK", pole=tuple(pole))

    def validate(self):
        validate_rules(self)
        if len(self.positions) < 2:
            raise ValueError("A profile needs at least two joints.")
        for name, point in self.positions.items():
            if len(point) != 3 or not all(map(isfinite, point)):
                raise ValueError(f"Invalid position for {name}.")
            parent = self.parents[name]
            if parent != "root" and dist(self.positions[parent], point) < 0.001:
                raise ValueError(f"Separate the overlapping guides {parent} and {name}.")
        for limb in self.limbs:
            if dist(self.positions[limb.start], self.positions[limb.end]) < 0.001:
                raise ValueError(f"Move {limb.end} away from {limb.start}.")


# Signed axes mapping a canonical (+X forward, +Y right, +Z up) point to the mesh.
FRAMES = {
    "+X": (1, 2, 3), "-X": (-1, -2, 3),
    "+Y": (-2, 1, 3), "-Y": (2, -1, 3),
    "+Z": (-3, 2, 1), "-Z": (3, 2, -1),
}


def orient(point, axes):
    return tuple(point[abs(i) - 1] if i > 0 else -point[abs(i) - 1] for i in axes)


class Surface:
    """Coordinates in the chosen facing frame. Cross sections include triangle edges."""

    def __init__(self, points, triangles, facing):
        self.axes = FRAMES[facing]
        inverse = tuple((self.axes.index(i) + 1 if i in self.axes else -self.axes.index(-i) - 1)
                        for i in (1, 2, 3))
        self.points = [orient(point, inverse) for point in points]
        self.low, self.high = bounds(self.points)
        self.size = tuple(b - a for a, b in zip(self.low, self.high))
        self.center = midpoint(self.low, self.high)
        if max(self.size) < 0.01 or not triangles:
            raise ValueError("Select a non-empty 3D Static Mesh.")
        edges = set()
        self.triangles = list(triangles)
        adjacent = [[] for _ in points]
        for a, b, c in self.triangles:
            for i, j in ((a, b), (b, c), (c, a)):
                edges.add((i, j) if i < j else (j, i))
        for i, j in edges:
            adjacent[i].append(j)
            adjacent[j].append(i)
        self.edges = list(edges)
        self.parts = []
        self.spheres = []
        remaining = set(range(len(points)))
        while remaining:
            stack = [remaining.pop()]
            part = []
            while stack:
                index = stack.pop()
                part.append(index)
                for neighbor in adjacent[index]:
                    if neighbor in remaining:
                        remaining.remove(neighbor)
                        stack.append(neighbor)
            self.parts.append(part)
            if len(part) >= 12:
                low, high = bounds([self.points[i] for i in part])
                spans = [b - a for a, b in zip(low, high)]
                radius = max(spans) * 0.5
                if radius > 0 and min(spans) > 1.8 * radius:
                    center = midpoint(low, high)
                    if all(abs(dist(self.points[i], center) - radius) < radius * 0.12 for i in part):
                        self.spheres.append(center)

    def section(self, axis, value):
        cut = []
        for i, j in self.edges:
            a, b = self.points[i], self.points[j]
            if (a[axis] <= value) == (b[axis] <= value):
                continue
            t = (value - a[axis]) / (b[axis] - a[axis])
            cut.append(tuple(x + t * (y - x) for x, y in zip(a, b)))
        return cut

    def snap(self, estimate, tolerance):
        nearest = min(self.spheres, key=lambda p: dist(estimate, p), default=None)
        return nearest if nearest and dist(estimate, nearest) < tolerance else estimate

    def to_mesh(self, guides):
        guides.validate()
        guides.axes = self.axes
        for name, point in guides.positions.items():
            guides.positions[name] = orient(point, self.axes)
        for module in guides.modules.values():
            if module["label"] == "TwoBoneIK":
                module["pole"] = orient(module.get("pole", (0, 0, 1)), self.axes)
        return guides
