"""Topology-checked edits to the final weight buffer. The source asset stays untouched."""
from collections import defaultdict
from itertools import product
import json
from math import dist, floor, isfinite

import unreal as ue

from .deformation import read_binding
from .guides import bounds
from .stress import read_setup
from .topology import Topology

LOCKS = "MeshToRig.LockedVertices"


def normalize(row, limit=4):
    keep = sorted(((-v, n) for n, v in row.items() if v > 0))[:limit]
    total = sum(v for v, n in keep)
    if not total or not isfinite(total):
        raise ValueError("Empty or invalid influence list")
    return {n: v / total for v, n in keep}


def twist_weights(rows, guides, locked=(), existing=()):
    for end, spec in guides.modules.items():
        if end in existing or not spec.get("twist"):
            continue
        parent = guides.parents[end]
        name = "twist_" + end
        for i, row in enumerate(rows):
            amount = min(row.get(parent, 0), row.get(end, 0))
            if amount > 0 and i not in locked and name not in row:
                shifted = dict(row)
                shifted[parent] -= amount
                shifted[end] -= amount
                shifted[name] = amount * 2
                rows[i] = normalize(shifted)
    return rows


class SkinEdits:
    """Stage changes by final LOD 0 vertex ID, then build a new SK/SKEL/CR set."""

    def __init__(self, mesh):
        self.mesh = mesh
        self.locked_only = False
        self.source, self.guides, self.mode, self.output, _ = read_setup(mesh)
        self.points, self.faces, self.rows = read_binding(mesh)
        self.topology = Topology(self.points, self.faces)
        self.low, self.high = bounds(self.points)
        self.locked = self.indices(json.loads(str(ue.EditorAssetLibrary.get_metadata_tag(mesh, LOCKS) or "[]")))
        self.existing = {n for n, spec in self.guides.modules.items() if spec.get("twist")}

    def indices(self, ids):
        result = set(ids)
        if any(type(i) is not int or not 0 <= i < len(self.rows) for i in result):
            raise ValueError("Vertex outside LOD 0")
        return result

    def lock(self, ids, enabled=True):
        ids = self.indices(ids)
        if enabled:
            self.locked.update(ids)
        else:
            self.locked.difference_update(ids)

    def paint(self, ids, name, amount):
        if name not in self.guides.positions or not 0 <= amount <= 1:
            raise ValueError("Choose a guide and a weight between zero and one.")
        changes = {}
        for i in self.indices(ids) - self.locked:
            other = {n: w for n, w in self.rows[i].items() if n != name}
            if not other and amount < 1:
                parent = self.guides.parents[name]
                if parent == "root":
                    raise ValueError("Paint a second influence before reducing a sole top-level influence.")
                other[parent] = 1.
            row = {} if amount == 1 else {n: w * (1-amount) for n, w in normalize(other, 3 if amount else 4).items()}
            if amount:
                row[name] = amount
            changes[i] = row
        for i, row in changes.items():
            self.rows[i] = row

    def smooth(self, ids, strength=.5):
        if not 0 <= strength <= 1:
            raise ValueError("Strength outside [0,1]")
        changes = {}
        for i in self.indices(ids) - self.locked:
            ring = self.topology.neighbors[i]
            if not ring:
                continue
            row = defaultdict(float)
            for n, w in self.rows[i].items():
                row[n] = w * (1-strength)
            for j in ring:
                for n, w in self.rows[j].items():
                    row[n] += w * strength / len(ring)
            changes[i] = normalize(row)
        for i, row in changes.items():
            self.rows[i] = row

    def mirror(self, ids, tolerance=None):
        axis = abs(self.guides.axes[1])-1
        center = self.low[axis] + self.high[axis]
        size = dist(self.low, self.high)*.001 if tolerance is None else tolerance
        if not isfinite(size) or size <= 0:
            raise ValueError("Invalid mirror tolerance")

        def cell(p):
            return tuple(floor(v / size) for v in p)

        def opposite(n):
            return n[:-2] + ("_r" if n.endswith("_l") else "_l") if n.endswith(("_l", "_r")) else n

        lookup = defaultdict(list)
        for j, point in enumerate(self.points):
            lookup[cell(point)].append(j)
        changes = {}
        for i in sorted(self.indices(ids)):
            reflected = list(self.points[i])
            reflected[axis] = center - reflected[axis]
            matches = [(dist(reflected, self.points[j]), j)
                       for key in product(*(range(x-1, x+2) for x in cell(reflected))) for j in lookup[key]]
            nearest = min(matches, default=(float("inf"), -1))[0]
            row = {opposite(n): w for n, w in self.rows[i].items()}
            if nearest > size or set(row) - self.bones():
                raise ValueError(f"Missing mirrored vertex or bone at {i}")
            for d, j in matches:
                if d <= nearest + 1e-6 and j not in self.locked:
                    if j in changes and row != changes[j]:
                        raise ValueError(f"Ambiguous mirror at {j}")
                    changes[j] = row
        for j, row in changes.items():
            self.rows[j] = row.copy()
        return sorted(changes)

    def twist(self, end):
        if self.guides.parents.get(end, "root") == "root":
            raise ValueError("Choose an existing joint with a non-root parent.")
        self.guides.modules.setdefault(end, {"label": "FK"})["twist"] = True
        self.guides.validate()

    def bones(self):
        return set(self.guides.positions) | {"twist_" + n for n, s in self.guides.modules.items() if s.get("twist")}

    def apply(self, plan):
        topology = plan.topology
        if self.points != topology.points or self.faces != topology.faces or len(self.rows) != len(self.points):
            raise ValueError("Different topology or vertex order. No weights transferred.")
        allowed = self.bones()
        if any(not r or len(r) > 4 or set(r) - allowed or abs(sum(r.values())-1) > .0002
               or any(not isfinite(w) or w < 0 for w in r.values()) for r in self.rows):
            raise ValueError("Invalid weights or missing bones.")
        if self.locked_only:
            rows = twist_weights(plan.solve(), self.guides)
            for i in self.locked:
                rows[i] = self.rows[i]
            return rows
        return twist_weights(list(self.rows), self.guides, self.locked, self.existing)

    def build(self):
        from . import generate
        lods = ue.get_editor_subsystem(ue.SkeletalMeshEditorSubsystem).get_lod_count(self.mesh)
        return generate(self.source, guides=self.guides, skin=self.mode, output=self.output, edits=self, lod_count=lods)
