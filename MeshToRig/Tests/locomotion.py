"""Short planted strides, a faster stride, a vertical jump and an in-place turn."""
from math import sin, pi
from pathlib import Path
import runpy

import unreal as ue
import mesh_to_rig as mtr
from mesh_to_rig.controls import bone

take = runpy.run_path(str(Path(__file__).with_name("sequence_case.py")))["take"]


def run(results):
    mesh = ue.load_asset(results["Woman"]["mesh"])
    h = mesh.get_editor_property("default_animating_rig").get_hierarchy()
    measurements = {}
    for action, count in (("walk", 25), ("run", 15), ("jump", 21), ("turn", 21)):
        keys = {}
        planted = {}
        half = count // 2
        for i in range(count):
            t = i / (count-1)
            if action == "jump":
                keys.setdefault("root_ctrl.Location.Z", {})[i] = 35 * sin(pi*t)**2
                keys.setdefault("pelvis_ctrl.Location.Z", {})[i] = -6 * sin(2*pi*t)**2
            elif action == "turn":
                keys.setdefault("root_ctrl.Rotation.Z", {})[i] = 75 * t
            else:
                stride = 14 if action == "walk" else 20
                keys.setdefault("root_ctrl.Location.X", {})[i] = stride * 2*t
                keys.setdefault("pelvis_ctrl.Location.Z", {})[i] = -4 + sin(4*pi*t)
                for side in ("l", "r"):
                    foot = "foot_" + side
                    if side == "l":
                        phase, offset = min(2*t, 1), 0
                        planted[foot] = [(half, count)]
                    else:
                        phase, offset = max(2*t-1, 0), stride
                        planted[foot] = [(0, half+1)]
                    x = offset + stride * 2*(phase-t) - stride*.5
                    height = (7 if action == "walk" else 12) * sin(pi*phase)
                    rest = h.get_global_transform(bone(foot), True)
                    local = rest.rotation.unrotate_vector(ue.Vector(x, 0, height))
                    for axis, value in zip("XYZ", local.to_tuple()):
                        keys.setdefault(foot + "_ik_ctrl.Location." + axis, {})[i] = value
        with take(mesh, keys, count):
            report = mtr.audit_sequence(mesh, planted=planted, slide_cm=.05, save=False)
            assert report["samples"] == count and report["peak_motion_cm"] > 5
            assert not report["warnings"], (action, report["warnings"][:8])
            measurements[action] = dict(frames=count, max_cm=round(report["peak_motion_cm"], 3))
    return measurements
