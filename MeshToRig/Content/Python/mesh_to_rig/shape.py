"""Compare posed and rest triangles. Coordinates are mesh-local centimeters."""
from collections import defaultdict
from itertools import product
from math import dist, floor, sqrt

from .guides import bounds


def sub(a, b):
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def dot(a, b):
    return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]


def cross(a, b):
    return (a[1]*b[2] - a[2]*b[1], a[2]*b[0] - a[0]*b[2], a[0]*b[1] - a[1]*b[0])


def normal(a, b, c):
    return cross(sub(b, a), sub(c, a))


def area(tri):
    n = normal(*tri)
    return sqrt(dot(n, n)) * .5


def interval(tri, side, axis):
    """Project the intersection of a triangle and a cutting plane onto one axis."""
    hits = []
    for i, p in enumerate(tri):
        a, b = side[i], side[i-1]
        if a == 0:
            hits.append(p[axis])
        elif a * b < 0:
            hits.append(p[axis] + a / (a - b) * (tri[i-1][axis] - p[axis]))
    return min(hits), max(hits)


def crosses(first, second, eps):
    # Require both open interiors to cross. Mere touches and coplanar
    # overlaps are deliberately excluded, including coincident UV seams.
    a, b = normal(*first), normal(*second)
    sides = []
    for tri, origin, n in ((first, second[0], b), (second, first[0], a)):
        h = [dot(sub(x, origin), n) for x in tri]
        tolerance = eps * sqrt(dot(n, n))
        if min(h) >= -tolerance or max(h) <= tolerance:
            return False
        sides.append(h)
    line = cross(a, b)
    axis = max(range(3), key=lambda i: abs(line[i]))
    left = interval(first, sides[0], axis)
    right = interval(second, sides[1], axis)
    return min(left[1], right[1]) - max(left[0], right[0]) > eps


def intersections(points, faces, eps, cell, budget=600000):
    """Grid broad phase. Report truncated work explicitly instead of a clean result."""
    grid, boxes, triangles = defaultdict(list), [], []
    hits = set()
    for i, face in enumerate(faces):
        tri = tuple(points[v] for v in face)
        lo, hi = bounds(tri)
        ranges = [range(floor(l / cell), floor(h / cell) + 1) for l, h in zip(lo, hi)]
        if len(ranges[0])*len(ranges[1])*len(ranges[2]) > 2048:
            return hits, True
        seen = set()
        for bucket in product(*ranges):
            for j in grid[bucket]:
                if j in seen:
                    continue
                seen.add(j)
                budget -= 1
                if budget < 0:
                    return hits, True
                a, b = boxes[j]
                if (lo[0] > b[0] or hi[0] < a[0] or lo[1] > b[1] or hi[1] < a[1]
                        or lo[2] > b[2] or hi[2] < a[2]):
                    continue
                if any(v in face for v in faces[j]) or any(p in tri for p in triangles[j]):
                    continue
                if crosses(tri, triangles[j], eps):
                    hits.add((j, i))
            grid[bucket].append(i)
        boxes.append((lo, hi))
        triangles.append(tri)
    return hits, False


class ShapeCheck:
    """Diagnostic thresholds, not physical material properties."""

    def __init__(self, points, faces, part_at=None):
        self.faces = faces
        lo, hi = bounds(points)
        span = max(v - u for u, v in zip(lo, hi))
        self.eps = max(1e-9, span * 1e-7)
        self.cell = span / max(6, min(80, int(sqrt(len(faces)))))
        self.edges = {}
        self.areas = []
        for face in faces:
            self.areas.append(area([points[v] for v in face]))
            for i, v in enumerate(face):
                w = face[i-1]
                length = dist(points[v], points[w])
                if length > self.eps:
                    self.edges[min(v, w), max(v, w)] = length
        self.initial, self.limited = intersections(points, faces, self.eps, self.cell)
        self.part_at = part_at
        self.contacts = {self.pair(i, j) for i, j in self.initial} - {None}

    def pair(self, i, j):
        if self.part_at is not None:
            a, b = self.part_at[self.faces[i][0]], self.part_at[self.faces[j][0]]
            if a != b:
                return min(a, b), max(a, b)
        return None

    def measure(self, points):
        marks = defaultdict(set)
        lo = hi = 1.0
        for (i, j), length in self.edges.items():
            ratio = dist(points[i], points[j]) / length
            lo, hi = min(lo, ratio), max(hi, ratio)
            if ratio > 1.8:
                marks["stretch"].update((i, j))
            elif ratio < .45:
                marks["compression"].update((i, j))
        minimum = 1.
        for face, size in zip(self.faces, self.areas):
            if size <= self.eps ** 2:
                continue
            ratio = area([points[i] for i in face]) / size
            minimum = min(minimum, ratio)
            if ratio < .25:
                marks["collapse"].update(face)
        hits, limited = intersections(points, self.faces, self.eps, self.cell)
        # Rolling a tire inside an overlapping wheel well changes triangle
        # pairs even if the two parts were already touching at rest.
        changed = hits - self.initial
        new = {(i, j) for i, j in changed if self.pair(i, j) not in self.contacts}
        for i, j in new:
            marks["intersection"].update(self.faces[i])
            marks["intersection"].update(self.faces[j])
        stats = dict(max_edge_ratio=hi, min_edge_ratio=lo, min_area_ratio=minimum,
                     rest_intersections=len(self.initial), new_intersections=len(new),
                     changed_pairs_at_existing_contacts=len(changed) - len(new),
                     intersection_check_limited=limited or self.limited)
        return stats, dict(marks)
