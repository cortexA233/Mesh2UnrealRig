"""Key animator commands in the active top-level Sequencer track."""
import unreal as ue

from .controls import bone
from .deformation import control
from .motion import active_track, editor, seek, sequencer
from .stress import read_setup


def current(seq):
    frame = editor.get_global_position().frame.frame_number.value
    if not seq.get_playback_start() <= frame < seq.get_playback_end():
        raise ValueError("Place the playhead inside the playback range.")
    return frame


def match_limb(end, ik, mesh=None):
    """Match a limb at the playhead. Reject poses the destination solver cannot represent."""
    seq, rig, _, mesh = active_track(mesh)
    chain = next((c for c in read_setup(mesh)[1].limbs if c.end == end), None)
    if not chain:
        raise ValueError("Choose the name of an IK end joint.")
    f = current(seq)
    seek(f, rig)
    h = rig.get_hierarchy()
    blend = end + "_ik"
    target = float(bool(ik))
    value = h.get_float_from_control_value(h.get_control_value(control(blend)))
    if abs(target - value) < 1.e-5:
        return
    old = {name: h.get_global_transform(bone(name)) for name in chain.joints}
    keys = {}
    channels = {blend: target}

    def place(name, transform):
        key = control(name)
        h.set_global_transform(key, transform)
        keys[name] = h.get_euler_transform_from_control_value(h.get_control_value(key))

    try:
        if ik:
            place(end + "_ik_ctrl", old[end])
            if h.contains(control(end + "_roll")):
                channels[end + "_roll"] = 0.
            if len(chain.joints) == 3:
                a, b, c = (old[n].translation for n in chain.joints)
                axis = (c - a).normal()
                offset = b - a - axis * (b - a).dot(axis)
                pole = chain.bend + "_pole_ctrl"
                transform = h.get_global_transform(control(pole))
                if offset.length() > .0001:
                    transform.translation = b + offset.normal() * (c - a).length()
                    place(pole, transform)
        else:
            for name, pose in old.items():
                place(name + "_ctrl", pose)
        for name, amount in channels.items():
            h.set_control_value(control(name), h.make_control_value_from_float(amount))
        if not rig.execute("Forwards Solve"):
            raise RuntimeError("Pose evaluation failed")
        for name, pose in old.items():
            actual = h.get_global_transform(bone(name))
            if ((actual.translation - pose.translation).length() > .01
                    or pose.rotation.angular_distance(actual.rotation) > .002):
                raise ValueError(f"Cannot match {name}. Check reach, twist, limits and clearance.")
    finally:
        seek(f, rig)
    with ue.ScopedEditorTransaction("Match limb and switch IK/FK"):
        for name, transform in keys.items():
            sequencer.set_local_control_rig_euler_transform(seq, rig, name, ue.FrameNumber(f), transform)
        for name, amount in channels.items():
            if f > seq.get_playback_start():
                prev = ue.FrameNumber(f - 1)
                old_value = sequencer.get_local_control_rig_float(seq, rig, name, prev)
                sequencer.set_local_control_rig_float(seq, rig, name, prev, old_value)
            sequencer.set_local_control_rig_float(seq, rig, name, ue.FrameNumber(f), amount)
    seek(f, rig)


def switch_space(name, space, mesh=None):
    """Key a world, default parent or named control space with native compensation."""
    seq, rig, _, mesh = active_track(mesh)
    h = rig.get_hierarchy()
    key = (sequencer.get_default_parent_key() if space == "parent" else
           sequencer.get_world_space_reference_key() if space == "world" else control(space))
    if not h.contains(control(name)) or (space not in ("world", "parent") and
            (not h.contains(key) or name == space or h.is_parented_to(key, control(name)))):
        raise ValueError("Invalid control or cyclic control space")
    f = current(seq)
    with ue.ScopedEditorTransaction("Switch control space"):
        changed = sequencer.set_control_rig_space(seq, rig, name, key, ue.FrameNumber(f))
    seek(f, rig)
    return changed


def lock_goal(end, start, stop, mesh=None):
    """Bake a stationary world IK control from the first frame through stop-1."""
    seq, rig, _, mesh = active_track(mesh)
    name = end + "_ik_ctrl"
    if (not rig.get_hierarchy().contains(control(name))
            or not seq.get_playback_start() <= start < stop <= seq.get_playback_end()):
        raise ValueError("Choose an IK goal and a non-empty playback interval.")
    frames = [ue.FrameNumber(i) for i in range(start, stop)]
    f = current(seq)
    try:
        pose = sequencer.get_control_rig_world_transform(seq, rig, name, frames[0])
        with ue.ScopedEditorTransaction("Pin world IK goal"):
            sequencer.set_control_rig_world_transforms(seq, rig, name, frames, [pose] * len(frames))
    finally:
        seek(f, rig)


def command(action, mesh):
    seq, rig, _, mesh = active_track(mesh)
    selection = list(map(str, rig.current_control_selection()))
    if len(selection) != 1:
        raise ValueError("Select one limb control in Sequencer.")
    name = selection[0]
    if action in ("world", "parent"):
        return switch_space(name, action, mesh)
    for c in read_setup(mesh)[1].limbs:
        if name in [c.end + "_ik_ctrl", c.bend + "_pole_ctrl", *(n + "_ctrl" for n in c.joints)]:
            if action == "lock":
                return lock_goal(c.end, current(seq), seq.get_playback_end(), mesh)
            return match_limb(c.end, action == "ik", mesh)
    raise ValueError("Select a control on a solved limb.")
