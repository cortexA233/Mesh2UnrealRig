"""Validate joint references before creating any assets."""
from math import isfinite
import re

ROLES = ("Auto", "Body", "Head", "Limb", "Eye", "Accessory")
MODES = ("Auto", "Smooth", "Rigid")
FIELDS = {"role", "mode", "owner", "exclude", "region", "max_influences", "falloff", "blend_distance"}


def validate_rules(guides):
    if not isinstance(guides.part_owners, dict) or not isinstance(guides.skin_rules, dict):
        raise ValueError("Expected dictionaries for skin_rules and part_owners.")
    for part, name in guides.part_owners.items():
        if not re.fullmatch(r"[a-f0-9]{16}", part) or name not in guides.parents:
            raise ValueError(f"Invalid part or guide {part} / {name}.")
    for name, rule in guides.skin_rules.items():
        if name not in guides.parents or not isinstance(rule, dict) or set(rule) - FIELDS:
            raise ValueError(f"Unknown guide or skin rule field on {name}.")
        if rule.get("role", "Auto") not in ROLES or rule.get("mode", "Auto") not in MODES:
            raise ValueError(f"Invalid role or skin mode on {name}.")
        region = rule.get("region", "")
        if not isinstance(region, str) or (region and not re.fullmatch(r"[A-Za-z0-9_]+", region)):
            raise ValueError("Use letters, numbers and underscores in region names.")
        excluded = rule.get("exclude", [])
        if not isinstance(excluded, list) or any(not isinstance(k, str) or k not in guides.parents for k in excluded):
            raise ValueError(f"Unknown excluded joint on {name}.")
        if "owner" in rule:
            owner = rule["owner"]
            if owner not in guides.parents or owner in excluded or rule.get("mode") == "Smooth":
                raise ValueError(f"Invalid rigid owner on {name}. Check the name, mode and exclusions.")
        limit = rule.get("max_influences", 4)
        if type(limit) is not int or not 1 <= limit <= 4:
            raise ValueError(f"Use 1 to 4 influences on {name}.")
        for field in ("falloff", "blend_distance"):
            value = rule.get(field, 1)
            if type(value) not in (float, int) or not isfinite(value) or value < 0:
                raise ValueError(f"Invalid {field} on {name}.")
        if not 0.1 <= rule.get("falloff", 2) <= 12:
            raise ValueError("Falloff must be between 0.1 and 12.")
