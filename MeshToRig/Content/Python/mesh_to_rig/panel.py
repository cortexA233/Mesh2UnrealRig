"""Dockable Editor Utility Widget. The packaged blueprint only supplies an empty canvas."""
import unreal as ue
from .localization import ui_text

ASSET = "/MeshToRig/Editor/MeshToRig"
SECTIONS = (
    ("Static Mesh", "静态网格", (
        ("Suggest and review", "自动识别并预览", "fit", "Smart"),
        ("Batch selected meshes…", "批量绑定所选模型…", "batch", None),
        ("Edit selected guide…", "编辑所选关节…", "edit", "modify"),
        ("Build from guides", "从引导骨架生成", "build", None))),
    ("Skeletal Mesh", "骨骼网格", (
        ("Inspect binding", "检查绑定", "inspect", None),
        ("Next test pose", "下一个压力姿势", "edit", "next_pose"),
        ("Return to guides", "返回引导骨架", "edit", "rest"),
        ("Toggle weight map", "切换权重热力图", "edit", "weights"),
        ("Edit weights on copy…", "在副本上修改权重…", "weights_copy", None),
        ("Rebuild on copy…", "重建副本…", "rebuild", None),
        ("Retarget animations…", "重定向动画…", "transfer", None))),
    ("Sequencer", "动画序列", (
        ("Scan motion", "检查整段动画", "scan", None),
        ("Next problem frame", "下一个问题帧", "jump", None),
        ("Match to IK", "匹配并切到 IK", "pose", "ik"),
        ("Match to FK", "匹配并切到 FK", "pose", "fk"),
        ("Pin IK goal to end", "锁定 IK 目标到末尾", "pose", "lock"),
        ("Switch to world", "切到世界空间", "pose", "world"),
        ("Return to parent", "切回父空间", "pose", "parent"))),
    ("Viewport", "视口", (("Clear guides", "清除引导预览", "clear", None),)),
)


def callback(action, argument):
    def execute():
        from .editor import run
        run(action, argument)
    return execute


def populate(widget):
    canvas = widget.find_child_widget_by_name("CanvasPanel_0")
    if not canvas:
        raise RuntimeError("Missing Mesh to Rig panel canvas. Reinstall the complete plugin.")
    if canvas.get_children_count():
        return
    tree = canvas.get_outer()

    def make(cls):
        return ue.new_object(cls, outer=tree)

    def label(text, size, color):
        field = make(ue.TextBlock)
        field.set_text(text)
        field.set_font_size(size)
        field.set_color_and_opacity(ue.SlateColor(specified_color=ue.LinearColor(*color, 1)))
        field.set_auto_wrap_text(True)
        return field

    view = make(ue.ScrollBox)
    slate = canvas.add_child_to_canvas(view)
    slate.set_anchors(ue.Anchors(minimum=ue.Vector2D(0, 0), maximum=ue.Vector2D(1, 1)))
    slate.set_offsets(ue.Margin(14, 12, 10, 12))
    try:
        view.add_child(label("Mesh to Rig    2.0", 16, (.95, .97, 1.)))
        for title, chinese, actions in SECTIONS:
            head = label(ui_text(title, chinese), 11, (.26, .79, .83))
            view.add_child(head).set_padding(ue.Margin(0, 15, 0, 5))
            for index, (english, zh, action, argument) in enumerate(actions):
                button = make(ue.Button)
                text = ui_text(english, zh)
                button.set_tool_tip_text(text)
                button.set_background_color(ue.LinearColor(*((.035, .27, .37) if not index else (.15, .17, .2)), 1))
                slot = button.set_content(label(text, 10, (.96, .98, 1.)))
                slot.set_horizontal_alignment(ue.HorizontalAlignment.H_ALIGN_LEFT)
                slot.set_padding(ue.Margin(10, 6, 10, 6))
                button.on_clicked.add_callable(callback(action, argument))
                view.add_child(button).set_padding(ue.Margin(0, 0, 6, 3))
    except Exception:
        canvas.clear_children()
        raise


def open_panel():
    subsystem = ue.get_editor_subsystem(ue.EditorUtilitySubsystem)
    blueprint = ue.load_asset(ASSET)
    if not blueprint:
        raise RuntimeError("Reinstall the complete Mesh to Rig plugin, including Content/Editor.")
    widget = subsystem.spawn_and_register_tab(blueprint)
    if not widget:
        raise RuntimeError("The editor could not open the Mesh to Rig tab.")
    populate(widget)
    return widget
