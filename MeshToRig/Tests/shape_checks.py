"""Analytic controls for deformed edge and triangle checks at multiple scales."""
from mesh_to_rig.shape import ShapeCheck


def test():
    for scale in (0.01, 1.0, 100.0):
        rest = [(0, 0, 0), (4, 0, 0), (0, 4, 0), (1, 1, 1), (2, 1, 2), (1, 2, 2)]
        cross = rest[:3] + [(1, 1, -1), (2, 1, 2), (1, 2, 2)]
        def scaled(points):
            return [tuple(v * scale for v in p) for p in points]
        faces = [(0, 1, 2), (3, 4, 5)]
        check = ShapeCheck(scaled(rest), faces)
        stats, marks = check.measure(scaled(rest))
        assert not marks and stats["new_intersections"] == 0
        stats, marks = check.measure(scaled(cross))
        assert stats["new_intersections"] == 1
        assert marks["intersection"] == set(range(6))
        previous = ShapeCheck(scaled(cross), faces)
        stats, marks = previous.measure(scaled(cross))
        assert not marks and stats["rest_intersections"] == 1
        flat = [(0, 0, 0), (9, 0, 0), (0, .01, 0)] + rest[3:]
        stats, marks = check.measure(scaled(flat))
        assert stats["max_edge_ratio"] >= 2.25
        assert stats["min_area_ratio"] < .01
        assert marks["collapse"] == {0, 1, 2}
        assert marks["stretch"] and marks["compression"]
        touching = rest[:3] + [(2, 0, 0), (0, 0, 4), (0, 4, 0)]
        stats, marks = check.measure(scaled(touching))
        assert stats["new_intersections"] == 0


test()
