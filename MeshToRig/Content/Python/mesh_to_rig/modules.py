"""Compile per-guide labels into independent native rig operations."""
from dataclasses import dataclass
from math import isfinite

LABELS = ("FK", "TwoBoneIK", "Wheel", "FABRIK")
ALLOWED = {"FK": set(), "TwoBoneIK": {"pole", "default_ik"}, "Wheel": {"radius_cm", "steer"},
           "FABRIK": {"links", "default_ik"}}


@dataclass(frozen=True)
class Limb:
    joints: tuple
    pole: tuple
    default_ik: bool

    @property
    def start(self):
        return self.joints[0]

    @property
    def bend(self):
        return self.joints[1]

    @property
    def end(self):
        return self.joints[-1]


def positive(value):
    return type(value) in (float, int) and isfinite(value) and value > 0


def validate_module(name, module):
    if not isinstance(module, dict) or module.get("label") not in LABELS:
        raise ValueError(f"Unknown rig label on {name}. Choose from {LABELS}.")
    label = module["label"]
    unknown = set(module) - {"label", "scale", "rotation_limits", "twist"} - ALLOWED[label]
    if unknown:
        raise ValueError(f"Unexpected {label} attributes on {name}: {sorted(unknown)}")
    if not positive(module.get("scale", 1)):
        raise ValueError(f"Control scale must be positive on {name}.")
    if "rotation_limits" in module:
        limits = module["rotation_limits"]
        if (not isinstance(limits, (list, tuple)) or len(limits) != 2
                or not all(isinstance(row, (list, tuple)) and len(row) == 3 and
                           all(type(x) in (float, int) and isfinite(x) for x in row) for row in limits)
                or any(not -180 <= lo <= 0 <= hi <= 180 for lo, hi in zip(*limits))):
            raise ValueError(f"FK limits must include zero and stay within ±180 degrees on {name}.")
    if label == "Wheel":
        if not positive(module.get("radius_cm")) or type(module.get("steer", False)) is not bool:
            raise ValueError(f"Wheel {name} needs a positive radius_cm and a boolean steer option.")
    if label == "FABRIK":
        links = module.get("links", 3)
        if type(links) is not int or not 3 <= links <= 63 or type(module.get("default_ik", True)) is not bool:
            raise ValueError(f"Use 3 to 63 FABRIK links on {name} and a boolean default_ik.")
    if label == "TwoBoneIK":
        pole = module.get("pole", (0, 0, 1))
        if (not isinstance(pole, (tuple, list)) or len(pole) != 3 or not any(pole)
                or not all(type(x) in (int, float) and isfinite(x) for x in pole)
                or type(module.get("default_ik", True)) is not bool):
            raise ValueError(f"Check the fallback pole and default_ik on {name}.")


def resolve_limbs(parents, modules):
    """Derive the ordered links of each solver from the end label and the hierarchy."""
    for name, module in modules.items():
        if name not in parents:
            raise ValueError(f"Missing guide {name}.")
        validate_module(name, module)
        if "twist" in module and (type(module["twist"]) is not bool or
                (module["twist"] and (parents[name] == "root" or
                 ("twist_" + name).lower() in {n.lower() for n in parents}))):
            raise ValueError(f"Invalid or conflicting twist helper for {name}")
    busy = {n for n, m in modules.items() if m["label"] == "Wheel"}
    limbs = []
    for end in parents:
        module = modules.get(end, {})
        if module.get("label") not in ("TwoBoneIK", "FABRIK"):
            continue
        count = module.get("links", 3) if module["label"] == "FABRIK" else 2
        chain = [end]
        for _ in range(count):
            parent = parents[chain[-1]]
            if parent not in parents:
                raise ValueError(f"{end} needs {count} parent joints for {module['label']}.")
            chain.append(parent)
        if busy.intersection(chain):
            raise ValueError(f"Each joint can belong to only one IK or wheel solver. Check {end}.")
        busy.update(chain)
        limbs.append(Limb(tuple(reversed(chain)), tuple(module.get("pole", (0, 0, 1))),
                          module.get("default_ik", True)))
    return limbs
