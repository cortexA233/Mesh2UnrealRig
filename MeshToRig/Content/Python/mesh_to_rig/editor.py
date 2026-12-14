"""UE menu commands and temporary, draggable fitting guides."""

import traceback
from copy import deepcopy
import unreal as ue

from . import fit, generate
from . import guide_editor
from .binding import read_mesh
from .deformation import audit_deformation, save_report
from .guides import bounds
from .topology import Topology
from .visuals import Overlay
from .stress import StressSession, read_setup
from .localization import ui_text
from .menus import install_menu


@ue.uenum()
class MeshRigAxis(ue.EnumBase):
    POS_X = ue.uvalue(0, meta={"DisplayName": "+X"})
    NEG_X = ue.uvalue(1, meta={"DisplayName": "-X"})
    POS_Y = ue.uvalue(2, meta={"DisplayName": "+Y"})
    NEG_Y = ue.uvalue(3, meta={"DisplayName": "-Y"})
    POS_Z = ue.uvalue(4, meta={"DisplayName": "+Z (chain)"})
    NEG_Z = ue.uvalue(5, meta={"DisplayName": "-Z (chain)"})


@ue.uenum()
class MeshRigSkin(ue.EnumBase):
    AUTO = ue.uvalue(0, meta={"DisplayName": ui_text("Auto (Rigid and Smooth)", "Auto · 刚性零件与柔性表面")})
    SMOOTH = ue.uvalue(1, meta={"DisplayName": ui_text("Smooth", "Smooth · 平滑蒙皮")})
    RIGID = ue.uvalue(2, meta={"DisplayName": ui_text("Rigid (One Bone per Shell)", "Rigid · 每个网格壳绑定一根骨骼")})


@ue.uclass()
class MeshRigOptions(ue.Object):
    source = ue.uproperty(ue.StaticMesh, meta={"DisplayName": "Static Mesh"})
    facing = ue.uproperty(MeshRigAxis, meta={"DisplayName": ui_text("Forward / Chain Axis", "朝向 / 骨链延伸方向")})
    skin = ue.uproperty(MeshRigSkin, meta={"DisplayName": ui_text("Skinning Mode", "蒙皮方式")})
    review = ue.uproperty(bool, meta={"DisplayName": ui_text("Review Joint Guides", "先在视口调整关节")})
    output = ue.uproperty(str, meta={"DisplayName": ui_text("Output Folder", "输出目录")})


@ue.uclass()
class MeshRigChainOptions(MeshRigOptions):
    joints = ue.uproperty(int, meta={"DisplayName": ui_text("Joint Count", "关节数量"),
                                      "ClampMin": "2", "ClampMax": "64"})


class Preview:
    def __init__(self, source, guides, skin, output, facing):
        self.source = source
        self.guides = guides
        self.skin = skin
        self.output = output
        self.facing = facing
        self.markers = {}
        self.links = {}
        self.endpoints = {}
        self.mesh_visible = True
        self.history = []
        self.future = []
        self.parts = {}
        self.topology = None
        self.overlay = Overlay(self)
        self.model = None
        self.tick = None
        self.actors = ue.get_editor_subsystem(ue.EditorActorSubsystem)
        self.editor = ue.get_editor_subsystem(ue.UnrealEditorSubsystem)
        self.camera = self.editor.get_level_viewport_camera_info()

    def spawn(self, mesh, point, name, material):
        actor = self.actors.spawn_actor_from_object(mesh, point, transient=True)
        if not actor:
            raise RuntimeError("Could not create the preview. Open a level and exit Play mode.")
        actor.set_actor_label("Guide " + name, False)
        actor.set_actor_hidden_in_game(True)
        actor.set_actor_enable_collision(False)
        component = actor.static_mesh_component
        component.set_mobility(ue.ComponentMobility.MOVABLE)
        for index in range(component.get_num_materials()):
            component.set_material(index, material)
        return actor

    def show(self):
        mesh_bounds = self.source.get_bounds()
        self.span = 2 * max(mesh_bounds.box_extent.to_tuple())
        center = ue.Vector(30000, 0, max(3000, self.span * 3))
        self.origin = center - mesh_bounds.origin
        wire = ue.load_asset("/Engine/EngineDebugMaterials/WireframeMaterial")
        self.model = self.spawn(self.source, self.origin, "Preview", wire)
        self.sphere = ue.load_asset("/Engine/BasicShapes/Sphere")
        self.cylinder = ue.load_asset("/Engine/BasicShapes/Cylinder")
        self.colors = {axis: ue.load_asset("/Engine/EditorMaterials/WidgetMaterial_" + axis)
                       for axis in "XYZ"}
        _, self.points, self.faces = read_mesh(self.source)
        self.low, self.high = bounds(self.points)
        self.sync(self.guides)
        direction = {"+X": (1, 0, 0), "-X": (-1, 0, 0), "+Y": (0, 1, 0),
                     "-Y": (0, -1, 0), "+Z": (1, 0, 0), "-Z": (1, 0, 0)}[self.facing]
        if not self.guides.limbs and self.facing.endswith(("X", "Y")):
            direction = (-direction[1], direction[0], 0)
        if len(self.guides.limbs) > 4:
            direction = (direction[0] * 0.60, direction[1] * 0.60, 0.85)
        view = center + ue.Vector(*direction) * (self.span * 1.3)
        self.editor.set_level_viewport_camera_info(view, ue.MathLibrary.find_look_at_rotation(view, center))
        self.tick = ue.register_slate_post_tick_callback(self.draw)

    def sync(self, tree, selected=None):
        self.overlay.clear()
        # Keep handles for unchanged joints. Create missing handles before removing old ones.
        created = {}
        try:
            for name, position in tree.positions.items():
                if name in self.markers and ue.SystemLibrary.is_valid(self.markers[name]):
                    continue
                color = "Z" if name.endswith("_l") else "X" if name.endswith("_r") else "Y"
                actor = self.spawn(self.sphere, self.origin + ue.Vector(*position), name, self.colors[color])
                created[name] = actor
                actor.set_actor_scale3d(ue.Vector(1, 1, 1) * (self.span * 0.04 / 100))
        except Exception:
            for actor in created.values():
                self.actors.destroy_actor(actor)
            raise
        self.markers.update(created)
        for name in set(self.markers) - set(tree.positions):
            actor = self.markers.pop(name)
            if ue.SystemLibrary.is_valid(actor):
                self.actors.destroy_actor(actor)
        for name, point in tree.positions.items():
            self.markers[name].set_actor_location(self.origin + ue.Vector(*point), False, True)
        self.guides = tree
        self.refresh_parts()
        # Debug lines can disappear in editor-only worlds. Use transient connectors
        # grouped under the wireframe actor, leaving selectable joint handles at the top.
        wanted = {n for n, p in tree.parents.items() if p != "root"}
        for name in set(self.links) - wanted:
            link = self.links.pop(name)
            self.endpoints.pop(name, None)
            if ue.SystemLibrary.is_valid(link):
                self.actors.destroy_actor(link)
        keep = ue.AttachmentRule.KEEP_WORLD
        for name in wanted:
            if name not in self.links or not ue.SystemLibrary.is_valid(self.links[name]):
                link = self.spawn(self.cylinder, self.origin, "Link " + name, self.colors["Y"])
                self.links[name] = link
                self.endpoints.pop(name, None)
                link.attach_to_actor(self.model, "", keep, keep, keep, False)
        self.draw(0)
        self.actors.set_selected_level_actors([self.markers[selected]] if selected in self.markers else [])

    def toggle_mesh(self):
        self.overlay.clear_surface()
        self.clear_parts()
        self.mesh_visible = not self.mesh_visible
        self.model.static_mesh_component.set_visibility(self.mesh_visible, False)

    def refresh_parts(self):
        for i, (key, actor) in enumerate(self.parts.items(), 1):
            if ue.SystemLibrary.is_valid(actor):
                owner = self.guides.part_owners.get(key, "Auto")
                actor.set_actor_label(f"Part {i:03d}  {owner}  [{key}]", False)

    def clear_parts(self):
        if not self.parts:
            return
        for actor in self.parts.values():
            if ue.SystemLibrary.is_valid(actor):
                self.actors.destroy_actor(actor)
        self.parts.clear()
        if ue.SystemLibrary.is_valid(self.model):
            self.model.static_mesh_component.set_visibility(self.mesh_visible, False)

    def toggle_parts(self):
        self.overlay.clear_surface()
        if self.parts:
            self.clear_parts()
            return
        if self.topology is None:
            self.topology = Topology(self.points, self.faces)
        pieces = [p for p in self.topology.parts if p.faces]
        if len(pieces) > 256:
            raise ValueError(ui_text("Part preview supports up to 256 connected parts.",
                                     "部件预览最多支持 256 个连通部件。"))
        if len(set(p.key for p in pieces)) != len(pieces):
            raise ValueError("Overlapping duplicate parts have the same geometry. Separate them first.")
        self.model.static_mesh_component.set_visibility(False, False)
        try:
            for i, part in enumerate(pieces):
                actor = self.actors.spawn_actor_from_class(ue.DynamicMeshActor, self.origin, transient=True)
                if not actor:
                    raise RuntimeError("Could not create a mesh part preview.")
                self.parts[part.key] = actor
                actor.set_actor_hidden_in_game(True)
                actor.set_actor_enable_collision(False)
                component = actor.dynamic_mesh_component
                ids = {v: j for j, v in enumerate(part.vertices)}
                buffers = ue.GeometryScriptSimpleMeshBuffers()
                buffers.vertices = [ue.Vector(*self.points[v]) for v in part.vertices]
                buffers.triangles = [ue.IntVector(*(ids[v] for v in face)) for face in part.faces]
                ue.GeometryScript_MeshEdits.append_buffers_to_mesh(component.get_dynamic_mesh(), buffers)
                component.set_material(0, self.colors["XYZ"[i % 3]])
            self.refresh_parts()
            self.actors.set_selected_level_actors([])
        except Exception:
            self.clear_parts()
            self.model.static_mesh_component.set_visibility(self.mesh_visible, False)
            raise

    def apply(self, tree, selected=None):
        tree.validate()
        previous = deepcopy(self.guides)
        self.sync(tree, selected)
        self.history = self.history[-19:] + [previous]
        self.future.clear()

    def undo(self):
        if not self.history:
            raise ValueError(ui_text("No guide edit to undo.", "没有可撤销的关节编辑。"))
        previous = deepcopy(self.read())
        self.sync(self.history[-1])
        self.history.pop()
        self.future.append(previous)

    def redo(self):
        if not self.future:
            raise ValueError(ui_text("No guide edit to redo.", "没有可重做的关节编辑。"))
        previous = deepcopy(self.read())
        self.sync(self.future[-1])
        self.future.pop()
        self.history.append(previous)

    def draw(self, delta):
        if not ue.SystemLibrary.is_valid(self.model):
            self.stop_drawing()
            return
        self.overlay.tick(delta)
        for name, parent in self.guides.parents.items():
            if parent == "root":
                continue
            a, b, link = self.markers[name], self.markers[parent], self.links[name]
            if not all(ue.SystemLibrary.is_valid(item) for item in (a, b, link)):
                continue
            start, end = a.get_actor_location(), b.get_actor_location()
            points = (start.to_tuple(), end.to_tuple())
            if self.endpoints.get(name) == points:
                continue
            self.endpoints[name] = points
            axis = end - start
            radius = self.span * 0.007 / 100
            link.set_actor_transform(ue.Transform(location=(start + end) * 0.5,
                                                  rotation=ue.MathLibrary.make_rot_from_z(axis),
                                                  scale=(radius, radius, axis.length() / 100)), False, True)

    def read(self):
        if not ue.SystemLibrary.is_valid(self.model):
            raise ValueError("The guide preview was closed. Fit the mesh again.")
        for name, marker in self.markers.items():
            if not ue.SystemLibrary.is_valid(marker):
                raise ValueError(f"Missing guide {name}. Clear the preview and fit again.")
            position = marker.get_actor_location() - self.origin
            self.guides.positions[name] = (position.x, position.y, position.z)
        self.guides.validate()
        return self.guides

    def stop_drawing(self):
        if self.tick is not None:
            ue.unregister_slate_post_tick_callback(self.tick)
            self.tick = None

    def clear(self):
        self.stop_drawing()
        self.overlay.clear()
        self.clear_parts()
        if self.camera and ue.SystemLibrary.is_valid(self.model):
            self.editor.set_level_viewport_camera_info(*self.camera)
        for actor in [*self.links.values(), *self.markers.values(), self.model]:
            if actor and ue.SystemLibrary.is_valid(actor):
                self.actors.destroy_actor(actor)


preview = None


def clear_preview():
    global preview
    if preview:
        preview.clear()
        preview = None


def create(source, guides, skin, output, profile="Biped", facing="+X", segments=8):
    message = ui_text("Building the skeleton, skin weights and Control Rig…", "正在生成骨架、蒙皮和 Control Rig…")
    with ue.ScopedSlowTask(1, message) as progress:
        progress.make_dialog(False)
        if guides is None:
            guides = fit(source, profile, facing, segments)
        mesh, rig = generate(source, profile, facing, segments, skin, guides, output)
    clear_preview()
    try:
        report = audit_deformation(mesh, rig, guides)
        path = save_report(report)
        if report["warnings"]:
            ue.EditorDialog.show_message("Mesh to Rig", ui_text(
                f"Rig built. Review the deformation warnings in {path}",
                f"绑定已生成。请查看变形检测报告中的警告：{path}"), ue.AppMsgType.OK)
    except Exception:
        ue.log_warning("Mesh to Rig: assets saved, deformation check failed. " + traceback.format_exc())
    ue.EditorAssetLibrary.sync_browser_to_objects([rig.get_path_name(), mesh.get_path_name()])
    ue.get_editor_subsystem(ue.AssetEditorSubsystem).open_editor_for_assets([rig])


def choose(profile):
    global preview
    if preview and ue.SystemLibrary.is_valid(preview.model):
        raise ValueError(ui_text(
            "A guide preview is open. Choose Build from Guides or Clear Guides first.",
            "已有一组可编辑关节。请先选 Build from Guides 或 Clear Guides。"))
    clear_preview()
    smart = profile == "Smart"
    chain = profile == "Chain"
    options = MeshRigChainOptions() if chain else MeshRigOptions()
    selected = [a for a in ue.EditorUtilityLibrary.get_selected_assets() if isinstance(a, ue.StaticMesh)]
    if len(selected) == 1:
        options.source = selected[0]
    options.output = "/Game/AutoRigs"
    options.review = profile == "Custom"
    if profile == "Vehicle":
        options.skin = MeshRigSkin.RIGID
    if chain:
        options.joints = 8
        options.skin = MeshRigSkin.SMOOTH
    title = profile
    axes = ("+X", "-X", "+Y", "-Y", "+Z", "-Z")
    if smart:
        from .discovery import fit_smart, recommend
        if len(selected) != 1:
            raise ValueError(ui_text("Select one Static Mesh.", "请选择一个静态网格。"))
        guess = recommend(selected[0])
        options.facing = (MeshRigAxis.POS_X, MeshRigAxis.NEG_X, MeshRigAxis.POS_Y, MeshRigAxis.NEG_Y,
                          MeshRigAxis.POS_Z, MeshRigAxis.NEG_Z)[axes.index(guess["facing"])]
        options.skin = getattr(MeshRigSkin, guess["skin"].upper())
        options.review = True
        title = profile + " · " + guess["profile"]
        if guess["ambiguous"]:
            title += ui_text(" · Check facing", " · 请复查朝向")
    dialog = ue.EditorDialogLibraryObjectDetailsViewOptions()
    dialog.show_object_name = False
    dialog.allow_search = False
    dialog.min_width = 560
    if not ue.EditorDialog.show_object_details_view("Mesh to Rig · " + title, options, dialog):
        return
    facing = axes[options.facing.value]
    if smart and options.source != selected[0]:
        raise ValueError("Select the new mesh and reopen Suggest and Review to recalculate.")
    skin = ("Auto", "Smooth", "Rigid")[options.skin.value]
    segments = options.joints if chain else 8
    if smart or options.review:
        guides = (fit_smart(options.source, facing=facing) if smart else fit(options.source, profile, facing, segments))
        preview = Preview(options.source, guides, skin, options.output, facing)
        try:
            preview.show()
        except Exception:
            clear_preview()
            raise
        message = ui_text(
            "Move guides in the viewport or use Guide Skeleton to edit the hierarchy. Choose Mesh to Rig → Build from Guides "
            "on the toolbar. To discard your edits, choose Clear Guides.",
            "在视口移动关节球，或用引导骨架菜单编辑层级。修改后选择 Mesh to Rig → Build from Guides，放弃可选 Clear Guides。")
        ue.EditorDialog.show_message("Mesh to Rig", message, ue.AppMsgType.OK)
    else:
        create(options.source, None, skin, options.output, profile, facing, segments)


def inspect_mesh(mesh):
    global preview
    if preview and ue.SystemLibrary.is_valid(preview.model):
        raise ValueError(ui_text("Finish or clear the current guides before inspecting a rig.",
                                 "请先生成或清除当前引导骨架。"))
    clear_preview()
    source, tree, skin, output, facing = read_setup(mesh)
    rig = mesh.get_editor_property("default_animating_rig")
    message = ui_text("Checking poses and mesh deformation…", "正在检查姿势和网格变形…")
    with ue.ScopedSlowTask(1, message) as progress:
        progress.make_dialog(False)
        session = StressSession(mesh, rig, tree)
        report = session.run()
        path = save_report(report, "_stress")
    preview = Preview(source, tree, skin, output, facing)
    try:
        preview.show()
        preview.overlay.result = session
        preview.overlay.show_pose()
    except Exception:
        clear_preview()
        raise
    return report, path


motion_report = None
issue_index = 0


def selected_mesh():
    selected = [m for m in ue.EditorUtilityLibrary.get_selected_assets() if isinstance(m, ue.SkeletalMesh)]
    if len(selected) > 1:
        raise ValueError(ui_text("Select just one Skeletal Mesh.", "请只选择一个骨骼网格。"))
    return selected[0] if selected else None


def run(action, profile=None):
    global motion_report, issue_index
    try:
        if action == "panel":
            from .panel import open_panel
            open_panel()
        elif action in ("batch", "rebuild", "transfer"):
            from .jobs import run as run_job
            run_job(action)
        elif action == "samples":
            from .samples import create_samples
            assets = create_samples()
            ue.EditorAssetLibrary.sync_browser_to_objects([a.get_path_name() for a in assets.values()])
        elif action == "weights_copy":
            from .weight_dialog import show
            show(selected_mesh())
        elif action == "pose":
            from .posing import command
            command(profile, selected_mesh())
            motion_report = None
        elif action == "scan":
            from .motion import audit_sequence
            motion_report, issue_index = None, 0
            motion_report = audit_sequence(selected_mesh())
            count = motion_report["samples"]
            flagged = len({e["frame"] for e in motion_report["findings"]})
            ue.EditorDialog.show_message("Mesh to Rig", ui_text(
                f"Scanned {count} frames. {flagged} flagged. Use Next Problem Frame. Reports in Saved/MeshToRig.",
                f"已检查 {count} 帧，{flagged} 帧需复查。用「下一个问题帧」定位。报告在 Saved/MeshToRig。"),
                ue.AppMsgType.OK)
        elif action == "jump":
            from .motion import jump_to_issue
            if not motion_report or not motion_report["findings"]:
                raise ValueError(ui_text("No problem frames in the last scan.", "上次检查没有可定位的问题帧。"))
            jump_to_issue(motion_report, issue_index)
            issue_index += 1
        elif action == "inspect":
            selected = [m for m in ue.EditorUtilityLibrary.get_selected_assets() if isinstance(m, ue.SkeletalMesh)]
            if len(selected) != 1:
                raise ValueError(ui_text("Select one generated Skeletal Mesh in the Content Browser.",
                                         "请在内容浏览器选择一个已生成的骨骼网格。"))
            report, path = inspect_mesh(selected[0])
            count, warnings = len(report["poses"]), len(report["warnings"])
            adjusted = len(report["adjustments"])
            ue.EditorDialog.show_message("Mesh to Rig", ui_text(
                f"Checked {count} poses. {warnings} need review. Clearance adjusted {adjusted}.\n"
                "Use Next Pose or Return to Guides.\n"
                f"Red = drift, gold = stretch or compression, orange = collapse, purple = crossings.\n{path}",
                f"已检查 {count} 个姿势，{warnings} 个需复查，{adjusted} 个已应用避让。\n"
                "用「下一个姿势」或「返回引导骨架」。\n"
                f"红色表示误动，金色表示拉伸或压缩，橙色表示塌陷，紫色表示穿插。\n{path}"), ue.AppMsgType.OK)
        elif action == "edit":
            guide_editor.run(preview, profile)
        elif action == "clear":
            clear_preview()
        elif action == "build":
            if not preview:
                raise ValueError(ui_text("Choose a profile and enable Review Joint Guides first.",
                                         "请先选择体型并启用关节预览。"))
            create(preview.source, preview.read(), preview.skin, preview.output)
        else:
            choose(profile)
    except Exception as error:
        ue.log_error(traceback.format_exc())
        ue.EditorDialog.show_message("Mesh to Rig", str(error), ue.AppMsgType.OK)
