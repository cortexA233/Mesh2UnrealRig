"""Guide tree edits are built on a copy. A failed validation leaves the preview intact."""
from copy import deepcopy
import json
import re

from .guides import FRAMES, Guides, midpoint, orient
from .profiles import PROFILES, load_profile


def branch(tree, start):
    if start not in tree.parents:
        raise ValueError("Select one joint guide.")
    names = {start}
    for name, parent in tree.parents.items():
        if parent in names:
            names.add(name)
    return [n for n in tree.parents if n in names]


def ordered(tree):
    """Reorder parents before children after reparenting. Reject cycles and broken IK."""
    result = Guides(modules=deepcopy(tree.modules), axes=tree.axes,
                    skin_rules=deepcopy(tree.skin_rules), part_owners=dict(tree.part_owners))
    pending = dict(tree.parents)
    while pending:
        count = len(pending)
        for name, parent in list(pending.items()):
            if parent == "root" or parent in result.positions:
                result.joint(name, parent, tree.positions[name])
                del pending[name]
        if len(pending) == count:
            raise ValueError(f"Missing parent or cycle at {next(iter(pending))}.")
    result.validate()
    return result


def set_skin(tree, selected, rule):
    result = deepcopy(tree)
    if rule:
        result.skin_rules[selected] = deepcopy(rule)
    else:
        result.skin_rules.pop(selected, None)
    result.validate()
    return result


def assign_parts(tree, keys, owner):
    result = deepcopy(tree)
    for key in keys:
        if owner is None:
            result.part_owners.pop(key, None)
        else:
            result.part_owners[key] = owner
    result.validate()
    return result


def remap_rule(rule, rename):
    result = deepcopy(rule)
    if "owner" in result:
        result["owner"] = rename(result["owner"])
    if "exclude" in result:
        result["exclude"] = [rename(n) for n in result["exclude"]]
    return result


def set_joint(tree, selected, name, parent, point, module=None):
    candidate = deepcopy(tree)
    if selected is None:
        candidate.joint(name, parent, point)
    else:
        if selected not in tree.parents:
            raise ValueError("Select one joint guide.")
        if name != selected and name in tree.parents:
            raise ValueError(f"A guide named {name} already exists.")
        def rename(key):
            return name if key == selected else key
        candidate.parents = {rename(k): rename(v) for k, v in tree.parents.items()}
        candidate.parents[name] = parent
        candidate.positions = {rename(k): v for k, v in tree.positions.items()}
        candidate.positions[name] = tuple(point)
        if parent != tree.parents[selected] and any(selected in l.joints[1:] for l in tree.limbs):
            raise ValueError("Change the IK end label to FK before reparenting this joint.")
        candidate.modules = {rename(k): v for k, v in candidate.modules.items()}
        candidate.skin_rules = {rename(k): remap_rule(v, rename) for k, v in tree.skin_rules.items()}
        candidate.part_owners = {k: rename(v) for k, v in tree.part_owners.items()}
    if module is not None:
        candidate.modules[name] = dict(module)
    return ordered(candidate)


def insert_parent(tree, selected, name):
    parent = tree.parents[selected]
    if parent == "root":
        raise ValueError("Select a link between two guides.")
    if any(selected in l.joints[1:] for l in tree.limbs):
        raise ValueError("Switch the IK end to FK before splitting a solved link.")
    result = deepcopy(tree)
    result.joint(name, parent, midpoint(tree.positions[parent], tree.positions[selected]))
    result.parents[selected] = name
    return ordered(result)


def remove_branch(tree, selected):
    names = set(branch(tree, selected))
    candidate = deepcopy(tree)
    for name in names:
        del candidate.positions[name], candidate.parents[name]
        candidate.modules.pop(name, None)
        candidate.skin_rules.pop(name, None)
    candidate.part_owners = {k: v for k, v in tree.part_owners.items() if v not in names}
    return ordered(candidate)


def opposite(name):
    if name.endswith(("_l", "_r")):
        return name[:-1] + ("r" if name.endswith("_l") else "l")
    return name


def copy_branch(tree, selected, facing, low, high, mirror=False):
    names = branch(tree, selected)
    candidate = deepcopy(tree)
    axis = abs(FRAMES[facing][1]) - 1
    center = midpoint(low, high)[axis]
    offset = 0.08 * max(b - a for a, b in zip(low, high))
    mapping = {}
    for name in names:
        if mirror:
            target = opposite(name)
            if target == name:
                raise ValueError("Mirror requires _l or _r on all joints in the branch.")
        else:
            side = name[-2:] if name.endswith(("_l", "_r")) else ""
            prefix = name.removesuffix(side)
            i = 1
            target = f"{prefix}_copy{side}"
            while target in candidate.positions:
                i += 1
                target = f"{prefix}_copy{i}{side}"
        mapping[name] = target
        parent = tree.parents[name]
        parent = mapping.get(parent, opposite(parent) if mirror else parent)
        position = list(tree.positions[name])
        if mirror:
            position[axis] = 2 * center - position[axis]
        else:
            position[2] += offset
        if target in tree.parents:
            if target in names or tree.parents[target] != parent:
                raise ValueError(f"Incompatible mirror hierarchy at {target}.")
            candidate.positions[target] = tuple(position)
        else:
            candidate.joint(target, parent, position)
    for name, target in mapping.items():
        if name in tree.skin_rules:
            def rename(n):
                return mapping.get(n, opposite(n) if mirror and opposite(n) in candidate.parents else n)
            candidate.skin_rules[target] = remap_rule(tree.skin_rules[name], rename)
        module = deepcopy(tree.modules.get(name, {"label": "FK"}))
        if module["label"] in ("FABRIK", "TwoBoneIK"):
            chain = next(limb for limb in tree.limbs if limb.end == name)
            if chain.start not in mapping and target not in tree.parents:
                continue  # Copying only the tip must not share an existing solver's bones.
        if module["label"] == "TwoBoneIK":
            pole = list(module.get("pole", (0, 0, 1)))
            if mirror:
                pole[axis] *= -1
            module["pole"] = pole
        candidate.modules[target] = module
    return ordered(candidate), mapping[selected]


def profile_data(tree, facing, low, high):
    tree.validate()
    axes = FRAMES[facing]
    inverse = tuple(axes.index(i) + 1 if i in axes else -axes.index(-i) - 1 for i in (1, 2, 3))
    a, b = orient(low, inverse), orient(high, inverse)
    def normalize(point):
        xyz = orient(point, inverse)
        if any(l == h and abs(v - l) > 0.001 for v, l, h in zip(xyz, a, b)):
            raise ValueError("Cannot save off-plane guides relative to a flat mesh.")
        return [(v - min(l, h)) / abs(h - l) if l != h else 0.5 for v, l, h in zip(xyz, a, b)]
    modules = deepcopy(tree.modules)
    for module in modules.values():
        if module["label"] == "TwoBoneIK":
            module["pole"] = orient(module.get("pole", (0, 0, 1)), inverse)
    return {"version": 3, "reference_span": max(h - l for l, h in zip(low, high)),
            "joints": [[n, p, normalize(tree.positions[n])] for n, p in tree.parents.items()],
            "modules": modules, "skin_rules": deepcopy(tree.skin_rules),
            "part_owners": dict(tree.part_owners)}


def save_profile(directory, name, data):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name):
        raise ValueError("Use a letter followed by letters, digits or underscores (64 characters maximum).")
    if name.lower() in {p.lower() for p in PROFILES}:
        raise ValueError("Profile already exists. Choose another name.")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (name + ".json")
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
    load_profile(path)
    return path
