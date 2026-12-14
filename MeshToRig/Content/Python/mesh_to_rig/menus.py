"""Shared menus for the level editor and the Content Browser."""

import unreal as ue

from .localization import ui_text
from .profiles import PROFILES


OWNER = "MeshToRig"
ENTRY_OWNER = ue.ToolMenuOwner(OWNER)
LABEL = "Mesh to Rig"
HINT = ui_text("Choose a profile to rig a Static Mesh and generate a native Control Rig.",
               "选择体型并从静态网格体生成骨架、蒙皮和原生 Control Rig")
TOOLBAR = "LevelEditor.LevelEditorToolBar.User"


def populate(menu):
    menu.add_section("Project", ui_text("Project", "工程"))
    menu.add_section("Fit", "Static Mesh")
    menu.add_section("Diagnostics", ui_text("Diagnostics", "变形诊断"))
    menu.add_section("Guides", "Guide Preview")
    menu.add_section("Samples", "Examples")

    def entry(section, name, label, hint, action, profile=None):
        item = ue.ToolMenuEntry(name=name, owner=ENTRY_OWNER, type=ue.MultiBlockType.MENU_ENTRY)
        item.set_label(label)
        item.set_tool_tip(hint)
        item.set_string_command(ue.ToolMenuStringCommandType.PYTHON, "",
                                f"import mesh_to_rig.editor as mtr; mtr.run({action!r}, {profile!r})")
        menu.add_menu_entry(section, item)

    for action, en, zh in (("panel", "Open Mesh to Rig Panel", "打开 Mesh to Rig 面板"),
                           ("batch", "Batch Selected Meshes…", "批量绑定所选模型…"),
                           ("rebuild", "Rebuild on Copy…", "重建副本…"),
                           ("transfer", "Retarget Animations…", "重定向动画…")):
        entry("Project", "Project_" + action, ui_text(en, zh), ui_text(en, zh), action)
    entry("Fit", "Smart", ui_text("Suggest and Review…", "自动识别并预览…"),
          ui_text("Estimate the body type, axis and extra guides from geometry.", "根据几何结构估算模板、方向及附加关节。"),
          "fit", "Smart")
    for i, name in enumerate(PROFILES):
        entry("Fit", f"Fit{i}", name + "…",
              ui_text("Choose a mesh, axis and skinning mode.", "选择模型、朝向和蒙皮方式"), "fit", name)
    entry("Diagnostics", "Inspect", ui_text("Inspect Binding…", "检查绑定…"),
          ui_text("Stress test a generated Skeletal Mesh and highlight suspect vertices.",
                  "对已生成的骨骼网格进行姿势压力测试，高亮可疑顶点。"), "inspect")
    entry("Diagnostics", "WeightEdit", ui_text("Edit Weights on Copy…", "在副本上修改权重…"),
          ui_text("Use final vertex IDs from a diagnostic report.", "使用检查报告中的最终顶点编号。"), "weights_copy")
    entry("Diagnostics", "ScanTake", ui_text("Scan Sequencer Motion", "检查整段动画"),
          ui_text("Check every display frame in the open sequence.", "逐帧检查已打开的顶层序列。"), "scan")
    entry("Diagnostics", "Jump", ui_text("Next Problem Frame", "下一个问题帧"),
          ui_text("Jump to a flagged frame and highlight its location.", "定位下一帧异常并标出位置。"), "jump")
    for key, label, hint in DIAGNOSTICS:
        entry("Diagnostics", "Display_" + key, label, hint, "edit", key)
    menu.add_section("Animate", ui_text("Sequencer · Selected Control", "Sequencer · 所选控制器"))
    for action, en, zh in (("ik", "Match to IK", "匹配并切到 IK"), ("fk", "Match to FK", "匹配并切到 FK"),
                           ("world", "Switch to World", "切到世界空间"), ("parent", "Return to Parent", "切回父空间"),
                           ("lock", "Pin IK Goal to Playback End", "从当前帧锁定 IK 目标到播放末尾")):
        entry("Animate", "Pose_" + action, ui_text(en, zh),
              ui_text("Key the active sequence. Undo with Ctrl+Z.", "在当前序列写关键帧，用 Ctrl+Z 撤销。"),
              "pose", action)
    entry("Guides", "Build", "Build from Guides",
          ui_text("Build the skeleton, skin weights and controls from the adjusted guides.",
                  "用调整后的关节生成骨架、蒙皮和控制器"), "build")
    entry("Guides", "Clear", "Clear Guides",
          ui_text("Remove the guides and restore the viewport camera.", "关闭临时预览并恢复视角"), "clear")
    menu.add_section("Editor", ui_text("Guide Skeleton", "引导骨架"))
    for action, label, hint in GUIDE_ACTIONS:
        entry("Editor", "Guide_" + action, label, hint, "edit", action)
    entry("Samples", "CreateSamples", ui_text("Create Sample Meshes", "生成示例静态模型"),
          ui_text("Create Hound, Beetle, Spider and Rover in /Game/MeshToRigSamples.",
                  "在 /Game/MeshToRigSamples 下创建四足兽、甲虫、蜘蛛和四轮车。"), "samples")


DIAGNOSTICS = [
    ("next_pose", ui_text("Next Pose", "下一个姿势"), ui_text("Cycle through stress poses.", "依次查看测试姿势。")),
    ("previous_pose", ui_text("Previous Pose", "上一个姿势"), ui_text("Return to the previous pose.", "查看上一个测试姿势。")),
    ("rest", ui_text("Return to Guides", "返回引导骨架"), ui_text("Hide the active diagnostic layer.", "隐藏当前诊断图层。")),
    ("weights", ui_text("Show / Hide Weights", "显示 / 隐藏权重"),
     ui_text("Select one guide. Dark = zero, red = full weight.", "选择一个关节，深色为零权重，红色为满权重。")),
    ("axes", ui_text("Joint Axes and IK Pole", "关节轴和 IK 极向"),
     ui_text("Show the selected joint frame and two-bone bend direction.", "显示关节坐标轴和两段 IK 的弯曲方向。")),
]


GUIDE_ACTIONS = [
    ("parts", ui_text("Show / Hide Parts", "显示 / 隐藏部件"),
     ui_text("Inspect connected mesh parts in the viewport.", "在视口中检查连通网格部件。")),
    ("assign", ui_text("Assign Parts to Guide", "指定部件所属关节"),
     ui_text("Select parts and one guide. Assignments are stored in the profile.", "多选部件和一个引导关节，归属会随模板保存。")),
    ("unassign", ui_text("Clear Part Assignment", "清除部件归属"),
     ui_text("Return selected parts to automatic binding.", "让所选部件恢复自动绑定。")),
    ("skin", ui_text("Edit Skin Rules…", "编辑蒙皮规则…"),
     ui_text("Edit the selected guide's skinning region, owner and weights.", "设置所选关节的区域、归属和权重限制。")),
    ("toggle", ui_text("Show / Hide Mesh", "显示 / 隐藏模型"),
     ui_text("Toggle the wireframe while keeping the guide skeleton visible.", "切换线框显示，保留引导骨架。")),
    ("modify", ui_text("Edit Selected Guide…", "编辑所选关节…"),
     ui_text("Edit a guide, its parent, rig label and attributes.", "修改关节、父级、绑定标签和属性。")),
    ("add", ui_text("Add Child…", "添加子关节…"),
     ui_text("Use the selected guide as parent, or root if none.", "新关节挂在所选关节下，无选择时挂在 root 下。")),
    ("duplicate", ui_text("Duplicate Branch", "复制分支"),
     ui_text("Copy a joint with its children and move the copy up.", "复制此关节和所有子关节并向上偏移。")),
    ("branch", ui_text("Select Branch", "选中整个分支"),
     ui_text("Select this joint and its descendants for a group move.", "选中此关节及后代，便于整体移动。")),
    ("insert", ui_text("Insert Parent Guide", "插入父关节"),
     ui_text("Split the selected guide's incoming FK link at its midpoint.", "在所选关节与父关节之间的 FK 连线中点插入关节。")),
    ("mirror", ui_text("Mirror Branch", "镜像分支"),
     ui_text("Mirror _l and _r across the mesh center. Update matching joints.", "按模型中心镜像，更新已有的对侧关节。")),
    ("delete", ui_text("Delete Branch…", "删除分支…"),
     ui_text("Remove the selected guide and all its children.", "删除所选关节及其所有子关节。")),
    ("undo", ui_text("Undo Guide Edit", "撤销关节编辑"),
     ui_text("Undo a menu edit. Use Ctrl+Z for viewport drags.", "撤销菜单操作。视口移动请使用 Ctrl+Z。")),
    ("save", ui_text("Save as Profile…", "另存为模板…"),
     ui_text("Save a new project profile and refresh the menu.", "保存为新工程模板并刷新菜单。")),
    ("redo", ui_text("Redo Guide Edit", "重做关节编辑"),
     ui_text("Reapply the last undone guide edit.", "重新应用上次撤销的关节操作。")),
]


def install_menu():
    menus = ue.ToolMenus.get()
    menus.unregister_owner_by_name(OWNER)

    for path, section in (("LevelEditor.MainMenu.Tools", OWNER),
                          ("ContentBrowser.AssetContextMenu.SkeletalMesh", "GetAssetActions"),
                          ("ContentBrowser.AssetContextMenu.StaticMesh", "GetAssetActions")):
        parent = menus.extend_menu(path)
        populate(parent.add_sub_menu(OWNER, section, OWNER, LABEL, HINT))

    # The slim level toolbar normally hides labels. Keep the name beside the rig icon.
    button = ue.ToolMenuEntry(name=OWNER, owner=ENTRY_OWNER, type=ue.MultiBlockType.TOOL_BAR_COMBO_BUTTON,
                              style_name_override="CalloutToolbar")
    button.set_label(LABEL)
    button.set_tool_tip(HINT)
    button.set_icon("ControlRigEditorStyle", "ClassIcon.ControlRigBlueprint")
    menus.extend_menu(TOOLBAR).add_menu_entry(OWNER, button)
    populate(menus.extend_menu(f"{TOOLBAR}.{OWNER}"))
    menus.refresh_all_widgets()
