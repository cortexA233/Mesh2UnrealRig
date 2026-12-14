"""Read-only LOD topology shared by the viewport, fitters and skinning."""
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from math import dist


@dataclass
class Part:
    key: str
    vertices: list
    faces: list


class Topology:
    """Bridge coincident boundary edges across normal/UV splits without welding the mesh."""

    def __init__(self, points, faces):
        self.points = points
        self.faces = faces
        low = tuple(map(min, zip(*points)))
        span = max(b - a for a, b in zip(low, map(max, zip(*points))))
        if span <= 0:
            raise ValueError("The mesh has no extent.")
        coords = [tuple(round((x - a) * 1e6 / span) for x, a in zip(p, low)) for p in points]
        self.neighbors = [set() for p in points]
        counts = defaultdict(int)
        for a, b, c in faces:
            for i, j in ((a, b), (b, c), (c, a)):
                self.neighbors[i].add(j)
                self.neighbors[j].add(i)
                counts[min(i, j), max(i, j)] += 1
        boundaries = defaultdict(list)
        for (i, j), count in counts.items():
            if count == 1 and coords[i] != coords[j]:
                if coords[j] < coords[i]:
                    i, j = j, i
                boundaries[coords[i], coords[j]].append((i, j))
        for pairs in boundaries.values():
            if len(pairs) == 2:
                for i, j in zip(*pairs):
                    if i != j:
                        self.neighbors[i].add(j)
                        self.neighbors[j].add(i)

        self.parts = []
        self.part_at = [None] * len(points)
        for i in range(len(points)):
            if self.part_at[i] is not None:
                continue
            index = len(self.parts)
            pending = [i]
            self.part_at[i] = index
            ids = []
            while pending:
                v = pending.pop()
                ids.append(v)
                for j in self.neighbors[v]:
                    if self.part_at[j] is None:
                        self.part_at[j] = index
                        pending.append(j)
            ids.sort()
            # A geometry key survives changes in vertex order. Do not trust shell ordinals.
            key = sha256(repr(sorted({coords[v] for v in ids})).encode()).hexdigest()[:16]
            self.parts.append(Part(key, ids, []))
        for face in faces:
            self.parts[self.part_at[face[0]]].faces.append(face)

    def trace_legs(self, tips, lateral):
        """Walk in from each contact until the branches meet the center of a continuous body."""
        if len(tips) < 6:
            return {}
        points = self.points
        low = min(p[lateral] for p in points)
        high = max(p[lateral] for p in points)
        mid = (high + low) / 2
        seeds = {k: min(range(len(points)), key=lambda i: dist(points[i], tip)) for k, tip in tips.items()}
        if len({self.part_at[i] for i in seeds.values()}) != 1:
            return {}
        for fraction in (.05, .07, .09, .12, .15):
            cut = fraction * (high - low)
            available = {i for i, p in enumerate(points) if abs(p[lateral] - mid) >= cut}
            rows = {}
            for key, seed in seeds.items():
                if seed not in available:
                    break  # Two feet still reach the same component.
                available.remove(seed)
                stack = [seed]
                members, roots = [], []
                while stack:
                    i = stack.pop()
                    members.append(i)
                    for j in self.neighbors[i]:
                        if abs(points[j][lateral] - mid) < cut:
                            roots.append(j)
                        elif j in available:
                            available.remove(j)
                            stack.append(j)
                if not roots or len(members) < 6:
                    break
                rows[key] = (members, roots)
            if len(rows) == len(tips):
                return rows
        return {}
