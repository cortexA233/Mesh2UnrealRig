"""Local, reversible weight edits plus native half-angle helper under axial twist."""
import unreal as ue
import mesh_to_rig as mtr
from mesh_to_rig.deformation import control, estimate, read_binding
from mesh_to_rig.controls import bone
from mesh_to_rig.stress import read_setup


def run(results):
    mesh = ue.load_asset(results["Woman"]["mesh"])
    edit = mtr.SkinEdits(mesh)
    i = min(range(len(edit.points)), key=lambda i: edit.points[i][1])
    original = dict(edit.rows[i])
    edit.paint([i], "hand_l", .75)
    assert abs(edit.rows[i]["hand_l"] - .75) < .0001
    edit.lock([i])
    edit.smooth([i])
    edit.paint([i], "lowerarm_l", .5)
    assert abs(edit.rows[i]["hand_l"] - .75) < .0001
    targets = edit.mirror([i])
    assert targets and all(abs(edit.rows[j]["hand_r"] - .75) < .0001 for j in targets)
    assert read_binding(mesh)[2][i] == original
    edit.lock([i], False)
    edit.smooth([i])
    assert edit.rows[i]["hand_l"] != .75
    edit.lock([i])
    edit.twist("lowerarm_l")
    changed, bp = edit.build()
    assert mesh != changed and read_binding(mesh)[2][i] == original
    new = mtr.SkinEdits(changed)
    assert i in new.locked
    assert abs(new.rows[i]["hand_l"] - edit.rows[i]["hand_l"]) < .0002
    helper = "twist_lowerarm_l"
    shared = [j for j, row in enumerate(new.rows) if row.get(helper, 0) > .8]
    assert shared and all(len(r) <= 4 and abs(sum(r.values()) - 1) < .0002 for r in new.rows)
    assert not mtr.audit_deformation(changed, bp, read_setup(changed)[1])["warnings"]
    # Compare radial collapse at the elbow under an actual 120-degree axial twist.
    instance = bp.create_control_rig()
    assert instance.execute("Forwards Solve")
    h = instance.get_hierarchy()
    rest = {n: h.get_global_transform(bone(n), True) for n in new.guides.positions}
    pivot = rest["lowerarm_l"]
    axis = pivot.rotation.vector_forward()
    h.set_control_value(control("hand_l_ik"), h.make_control_value_from_float(0.))
    pose = h.get_global_transform(control("lowerarm_l_ctrl"))
    pose.rotation = pose.rotation * ue.Rotator(roll=120).quaternion()
    h.set_global_transform(control("lowerarm_l_ctrl"), pose)
    assert instance.execute("Forwards Solve")
    turn = h.get_global_transform(bone(helper)).rotation.angular_distance(pivot.rotation)
    assert abs(turn - 1.04719755) < .001, turn

    def radius(points):
        total = 0.
        for j in shared:
            delta = ue.Vector(*points[j]) - pivot.translation
            total += (delta - axis * delta.dot(axis)).length()
        return total / len(shared)

    before = radius(estimate(new.points, edit.rows, rest, h)) / radius(new.points)
    after = radius(estimate(new.points, new.rows, rest, h)) / radius(new.points)
    assert after > before + .2 and after > .8, (before, after)
    return dict(locked=1, mirrored=len(targets), high_helper_weight=len(shared),
                mean_radius_ratio_before=before, mean_radius_ratio_after=after)
