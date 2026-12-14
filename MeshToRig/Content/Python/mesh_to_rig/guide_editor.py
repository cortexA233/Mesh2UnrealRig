"""UE details dialogs operating on the active level preview."""
from pathlib import Path

import unreal as ue

from . import editing
from .localization import ui_text
from .menus import install_menu
from .modules import LABELS
from .rules import ROLES, MODES
from .editor_types import MeshRigPartMode, MeshRigRole, MeshRigSkinSettings


def show_skin(options, rule):
    options.role = getattr(MeshRigRole, rule.get("role", "Auto").upper())
    options.mode = getattr(MeshRigPartMode, rule.get("mode", "Auto").upper())
    options.region = rule.get("region", "")
    options.owner = rule.get("owner", "")
    options.exclude = ", ".join(rule.get("exclude", []))
    options.max_influences = rule.get("max_influences", 4)
    options.falloff = rule.get("falloff", 2.0)
    options.blend_distance = rule.get("blend_distance", 0.0)


def skin_attributes(options):
    spec = dict(role=ROLES[options.role.value], mode=MODES[options.mode.value],
                max_influences=options.max_influences, falloff=options.falloff,
                blend_distance=options.blend_distance)
    if options.region.strip():
        spec["region"] = options.region.strip()
    if options.owner.strip():
        spec["owner"] = options.owner.strip()
    if options.exclude.strip():
        spec["exclude"] = [n.strip() for n in options.exclude.split(",") if n.strip()]
    return spec


@ue.uenum()
class MeshRigLabel(ue.EnumBase):
    FK = ue.uvalue(0, meta={"DisplayName": "FK"})
    TWO_BONE_IK = ue.uvalue(1, meta={"DisplayName": ui_text("Two-Bone IK End", "两段 IK 末端")})
    WHEEL = ue.uvalue(2, meta={"DisplayName": ui_text("Wheel", "车轮")})
    FABRIK = ue.uvalue(3, meta={"DisplayName": ui_text("FABRIK End", "多段 FABRIK 末端")})


@ue.uclass()
class MeshRigGuideSettings(ue.Object):
    joint = ue.uproperty(str, meta={"DisplayName": ui_text("Guide Name", "关节名")})
    parent_joint = ue.uproperty(str, meta={"DisplayName": ui_text("Parent Name", "父关节名")})
    position = ue.uproperty(ue.Vector, meta={"DisplayName": ui_text("Mesh Position (cm)", "模型坐标 (cm)")})
    rig_label = ue.uproperty(MeshRigLabel, meta={"DisplayName": ui_text("Label", "标签")})
    control_scale = ue.uproperty(float, meta={"DisplayName": ui_text("Control Scale", "控制器大小"),
                                              "ClampMin": "0.01"})
    twist = ue.uproperty(bool, meta={"DisplayName": ui_text("Twist / volume helper", "扭转及体积辅助骨")})
    limit_fk = ue.uproperty(bool, meta={"DisplayName": ui_text("Limit FK rotation", "限制 FK 旋转")})
    minimum = ue.uproperty(ue.Vector, meta={"DisplayName": ui_text("Min XYZ (degrees)", "XYZ 最小角度")})
    maximum = ue.uproperty(ue.Vector, meta={"DisplayName": ui_text("Max XYZ (degrees)", "XYZ 最大角度")})
    default_ik = ue.uproperty(bool, meta={"DisplayName": ui_text("IK · Start in IK", "IK · 默认启用")})
    links = ue.uproperty(int, meta={"DisplayName": ui_text("FABRIK · Link Count", "FABRIK · 骨段数"),
                                   "ClampMin": "3", "ClampMax": "63"})
    pole = ue.uproperty(ue.Vector, meta={"DisplayName": ui_text("IK · Fallback Pole", "IK · 备用弯曲方向")})
    radius = ue.uproperty(float, meta={"DisplayName": ui_text("Wheel · Radius (cm)", "车轮 · 半径 (cm)"),
                                      "ClampMin": "0.01"})
    steer = ue.uproperty(bool, meta={"DisplayName": ui_text("Wheel · Steering", "车轮 · 参与转向")})


def show_attributes(options, spec):
    labels = dict(zip(LABELS, (MeshRigLabel.FK, MeshRigLabel.TWO_BONE_IK, MeshRigLabel.WHEEL, MeshRigLabel.FABRIK)))
    options.rig_label = labels[spec.get("label", "FK")]
    options.control_scale = spec.get("scale", 1.0)
    options.twist = spec.get("twist", False)
    options.limit_fk = "rotation_limits" in spec
    lo, hi = spec.get("rotation_limits", ([-180]*3, [180]*3))
    options.minimum, options.maximum = ue.Vector(*lo), ue.Vector(*hi)
    options.default_ik = spec.get("default_ik", True)
    options.links = spec.get("links", 3)
    options.pole = ue.Vector(*spec.get("pole", (0, 0, 1)))
    options.radius = spec.get("radius_cm", 25.0)
    options.steer = spec.get("steer", False)


def attributes(options):
    label = LABELS[options.rig_label.value]
    spec = {"label": label, "scale": options.control_scale}
    if options.twist:
        spec["twist"] = True
    if options.limit_fk:
        spec["rotation_limits"] = [options.minimum.to_tuple(), options.maximum.to_tuple()]
    if label == "TwoBoneIK":
        spec.update(pole=options.pole.to_tuple(), default_ik=options.default_ik)
    elif label == "FABRIK":
        spec.update(links=options.links, default_ik=options.default_ik)
    elif label == "Wheel":
        spec.update(radius_cm=options.radius, steer=options.steer)
    return spec


@ue.uclass()
class MeshRigSaveSettings(ue.Object):
    profile = ue.uproperty(str, meta={"DisplayName": ui_text("New Profile Name", "新模板名")})


def dialog(title, settings):
    options = ue.EditorDialogLibraryObjectDetailsViewOptions()
    options.show_object_name = False
    options.allow_search = False
    options.min_width = 580
    return ue.EditorDialog.show_object_details_view("Mesh to Rig · " + title, settings, options)


def selected_guide(preview, required=True):
    selected = preview.actors.get_selected_level_actors()
    if not selected and not required:
        return "root"
    if len(selected) == 1:
        for name, actor in preview.markers.items():
            if actor == selected[0]:
                return name
    raise ValueError(ui_text("Select one guide sphere in the viewport or Outliner.",
                             "请在视口或大纲中选择一个引导关节。"))


def run(preview, action):
    if not preview or not ue.SystemLibrary.is_valid(preview.model):
        raise ValueError(ui_text("Start a profile with Review Joint Guides enabled.",
                                 "请先选择模板并启用关节预览。"))
    if action == "undo":
        preview.undo()
        return
    if action == "redo":
        preview.redo()
        return
    if action == "toggle":
        preview.toggle_mesh()
        return
    if action == "parts":
        preview.toggle_parts()
        return
    if action in ("next_pose", "previous_pose"):
        preview.overlay.show_pose(1 if action == "next_pose" else -1)
        return
    if action == "rest":
        preview.overlay.clear_surface()
        return
    if action == "weights":
        if preview.overlay.weights_for:
            preview.overlay.clear_surface()
        else:
            preview.overlay.show_weights(selected_guide(preview))
        return
    if action == "axes":
        if preview.overlay.axes_for:
            preview.overlay.clear_axes()
        else:
            preview.overlay.draw_axes(selected_guide(preview))
        return
    tree = preview.read()
    if action in ("assign", "unassign"):
        actors = preview.actors.get_selected_level_actors()
        parts = [k for k, a in preview.parts.items() if a in actors]
        joints = [n for n, a in preview.markers.items() if a in actors]
        if not parts or (action == "assign" and len(joints) != 1):
            raise ValueError(ui_text("Show Parts, then select parts and one guide to assign them.",
                                     "显示部件后，多选部件和一个引导关节。"))
        owner = joints[0] if action == "assign" else None
        preview.apply(editing.assign_parts(tree, parts, owner), owner)
        return
    if action == "save":
        options = MeshRigSaveSettings()
        options.profile = "MyProfile"
        if dialog(ui_text("Save as Profile", "另存为模板"), options):
            data = editing.profile_data(tree, preview.facing, preview.low, preview.high)
            config = Path(ue.Paths.convert_relative_path_to_full(ue.Paths.project_config_dir()))
            path = editing.save_profile(config / "MeshToRig", options.profile.strip(), data)
            install_menu()
            ue.log(f"Mesh to Rig: saved {path}")
        return
    selected = selected_guide(preview, required=action != "add")
    if action == "skin":
        settings = MeshRigSkinSettings()
        show_skin(settings, tree.skin_rules.get(selected, {}))
        if dialog(ui_text("Skin Rules", "蒙皮规则") + " · " + selected, settings):
            preview.apply(editing.set_skin(tree, selected, skin_attributes(settings)), selected)
    elif action == "branch":
        preview.actors.set_selected_level_actors([preview.markers[n] for n in editing.branch(tree, selected)])
    elif action == "insert":
        side = selected[-2:] if selected.endswith(("_l", "_r")) else ""
        prefix = selected.removesuffix(side)
        i = 1
        while f"{prefix}_mid{i}{side}" in tree.parents:
            i += 1
        name = f"{prefix}_mid{i}{side}"
        preview.apply(editing.insert_parent(tree, selected, name), name)
    elif action in ("add", "modify"):
        add = action == "add"
        options = MeshRigGuideSettings()
        options.joint = "new_joint" if add else selected
        options.parent_joint = selected if add else tree.parents[selected]
        point = ue.Vector(*tree.positions.get(selected, (0, 0, 0)))
        options.position = point + ue.Vector(0, 0, preview.span * 0.1) if add else point
        show_attributes(options, {} if add else tree.modules.get(selected, {}))
        title = ui_text("Add Child", "添加子关节") if add else ui_text("Edit Guide", "编辑关节")
        if dialog(title, options):
            name = options.joint.strip()
            updated = editing.set_joint(tree, None if add else selected, name, options.parent_joint.strip(),
                                        options.position.to_tuple(), attributes(options))
            preview.apply(updated, name)
    elif action == "delete":
        count = len(editing.branch(tree, selected))
        message = ui_text(f"Delete {selected} and its descendants ({count} joints)?",
                          f"删除 {selected} 及其子关节（共 {count} 个）？")
        if ue.EditorDialog.show_message("Mesh to Rig", message, ue.AppMsgType.YES_NO) == ue.AppReturnType.YES:
            preview.apply(editing.remove_branch(tree, selected), tree.parents[selected])
    elif action in ("mirror", "duplicate"):
        updated, name = editing.copy_branch(tree, selected, preview.facing, preview.low, preview.high,
                                            mirror=action == "mirror")
        preview.apply(updated, name)
    else:
        raise ValueError(f"Unknown guide operation {action}.")
