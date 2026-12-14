"""Small, deterministic skin tests. Run in UE via acceptance.py."""
from mesh_to_rig import Guides, editing
from mesh_to_rig.skinning import compute_weights
from mesh_to_rig.topology import Topology
import unreal as ue


def test():
    points = [(x, y, 0) for x in range(9) for y in (0, 1)]
    faces = [tri for v in range(0, 16, 2) for tri in ((v, v + 2, v + 1), (v + 1, v + 2, v + 3))]
    g = Guides()
    for name, x in (("a", 0), ("b", 4), ("c", 8)):
        g.joint(name, "root", (x, .5, 0))
    part = Topology(points, faces).parts[0]
    g = editing.assign_parts(g, [part.key], "a")
    g = editing.set_skin(g, "a", dict(mode="Smooth", region="fin", max_influences=2,
                                      falloff=1.0, blend_distance=10.0))
    g = editing.set_skin(g, "b", {"region": "fin"})
    soft = compute_weights(points, faces, g)
    assert all("c" not in row for row in soft)
    assert any(len(row) == 2 for row in soft)
    for change in (dict(blend_distance=0.1), dict(falloff=5.0), dict(max_influences=1)):
        edited = editing.set_skin(g, "a", dict(g.skin_rules["a"], **change))
        assert compute_weights(points, faces, edited) != soft
    edited = editing.set_skin(g, "a", dict(g.skin_rules["a"], exclude=["b"]))
    assert all(row == {"a": 1.0} for row in compute_weights(points, faces, edited))
    edited = editing.set_skin(g, "a", dict(mode="Rigid", owner="b"))
    assert all(row == {"b": 1.0} for row in compute_weights(points, faces, edited))
    try:
        compute_weights(points + [(10, 1, 0)], faces, edited)
    except ValueError:
        pass
    else:
        raise AssertionError("Stale part assignment accepted")
    ue.log("MTRTEST SURFACE RULES PASS")


test()
