"""Transient diagnostic geometry for guide review. Never write colors to source assets."""
from copy import deepcopy
from math import dist

import unreal as ue

from .binding import limb_frames
from .localization import ui_text
from .skinning import compute_weights
from .stress import ADVICE


RAMP = ((.035, .055, .09), (.025, .18, .92), (.01, .82, .69), (1, .72, .04), (1, .035, .01))


def heat(value):
    scaled = max(0, min(1, value)) * (len(RAMP) - 1)
    index = min(int(scaled), len(RAMP) - 2)
    return tuple(a + (b - a) * (scaled - index) for a, b in zip(RAMP[index], RAMP[index + 1]))


def valid(actor):
    return actor is not None and ue.SystemLibrary.is_valid(actor)


class Overlay:
    def __init__(self, view):
        self.view = view
        self.surface = None
        self.axes = []
        self.rows = None
        self.weights_for = None
        self.axes_for = None
        self.snapshot = {}
        self.elapsed = 0
        self.result = None
        self.pose = None

    def remove(self, actor):
        if valid(actor):
            self.view.actors.destroy_actor(actor)

    def clear_surface(self):
        self.remove(self.surface)
        self.surface = self.weights_for = self.rows = None
        if self.pose is not None:
            for actor in (*self.view.markers.values(), *self.view.links.values()):
                if valid(actor):
                    actor.static_mesh_component.set_visibility(True, False)
            self.pose = None
        if valid(self.view.model):
            self.view.model.static_mesh_component.set_visibility(self.view.mesh_visible and not self.view.parts, False)

    def clear_axes(self):
        for actor in self.axes:
            self.remove(actor)
        self.axes.clear()
        self.axes_for = None

    def clear(self):
        self.clear_axes()
        self.clear_surface()
        self.result = None
        self.snapshot.clear()

    def invalidate_if_moved(self):
        if self.snapshot and any(not valid(a) or dist(a.get_actor_location().to_tuple(), self.snapshot[n]) > .0001
                                 for n, a in self.view.markers.items()):
            self.clear()
            return True
        return False

    def remember(self):
        self.snapshot = {n: a.get_actor_location().to_tuple() for n, a in self.view.markers.items()}

    def paint(self, points, faces, colors, label):
        view = self.view
        material = ue.load_asset("/Engine/EngineDebugMaterials/VertexColorViewMode_ColorOnly")
        if not material:
            raise RuntimeError("UE vertex color material is unavailable.")
        buffers = ue.GeometryScriptSimpleMeshBuffers()
        buffers.vertices = [ue.Vector(*p) for p in points]
        buffers.triangles = [ue.IntVector(*f) for f in faces]
        buffers.vertex_colors = [ue.LinearColor(*c, 1) for c in colors]
        selected = list(view.actors.get_selected_level_actors())
        actor = view.actors.spawn_actor_from_class(ue.DynamicMeshActor, view.origin, transient=True)
        try:
            actor.set_actor_label(label, False)
            actor.set_actor_hidden_in_game(True)
            actor.set_actor_enable_collision(False)
            comp = actor.dynamic_mesh_component
            ue.GeometryScript_MeshEdits.append_buffers_to_mesh(comp.get_dynamic_mesh(), buffers)
            comp.set_material(0, material)
            self.remove(self.surface)
            self.surface = actor
            view.model.static_mesh_component.set_visibility(False, False)
            self.remember()
        except Exception:
            self.remove(actor)
            raise
        finally:
            view.actors.set_selected_level_actors([a for a in selected if valid(a)])

    def show_weights(self, name):
        self.invalidate_if_moved()
        self.view.clear_parts()
        if self.pose is not None:
            self.clear_surface()
        if self.result:
            points, faces, rows = self.result.points, self.result.faces, self.result.weights
            tag = "Bound"
        else:
            points, faces = self.view.points, self.view.faces
            if self.rows is None:
                self.rows = compute_weights(points, faces, deepcopy(self.view.read()), self.view.skin)
            rows = self.rows
            tag = "Preview"
        values = [row.get(name, 0) for row in rows]
        self.paint(points, faces, [heat(w) for w in values], f"{tag} weights | {name} | peak {max(values):.3f}")
        self.weights_for = name

    def show_pose(self, step=1):
        self.invalidate_if_moved()
        if not self.result:
            raise ValueError(ui_text("Inspect a generated Skeletal Mesh first. Rebuild after guide changes.",
                                     "请先检查已生成的骨骼网格。修改关节后请重新生成。"))
        poses = self.result.report["poses"]
        adjustments = self.result.report["adjustments"]
        names = sorted(poses, key=lambda n: (not poses[n]["findings"], n not in adjustments))
        name = names[(names.index(self.pose) + step) % len(names)] if self.pose in names else names[0]
        stats, marks, points = self.result.inspect(name)
        self.view.clear_parts()
        self.clear_axes()
        self.clear_surface()
        colors = [(.08, .16, .24)] * len(points)
        palette = {"intersection": (.8, .04, .9), "compression": (1., .52, .04),
                   "stretch": (1., .78, .04), "collapse": (1., .15, .02), "drift": (1., .005, .005)}
        for category, color in palette.items():
            for i in marks.get(category, ()):
                colors[i] = color
        label = f"Pose {names.index(name)+1}/{len(names)} | {name} | " + (", ".join(marks) or "No flagged vertices")
        if name in adjustments:
            label += ui_text(f" | Clearance {adjustments[name]:.2f} cm", f" | 避让 {adjustments[name]:.2f} cm")
        self.paint(points, self.result.faces, colors, label)
        self.pose = name
        for actor in (*self.view.markers.values(), *self.view.links.values()):
            actor.static_mesh_component.set_visibility(False, False)
        ue.log("Mesh to Rig: " + label)
        for category, finding in stats["findings"].items():
            ue.log(f"Mesh to Rig: {category} · vertex {finding['sample_vertex']} · part {finding['part']} · "
                   f"{finding['influences']} · {ADVICE[category]}")

    def draw_axes(self, name):
        self.invalidate_if_moved()
        view = self.view
        tree = deepcopy(view.read())
        rotations, poles = limb_frames(tree)
        q = rotations.get(name, ue.Rotator()).quaternion()
        pos = view.markers[name].get_actor_location()
        selected = list(view.actors.get_selected_level_actors())
        self.clear_axes()

        def line(label, pos, delta, color, width):
            bar = view.spawn(view.cylinder, pos + delta * .5, label, view.colors[color])
            self.axes.append(bar)
            bar.set_actor_rotation(ue.MathLibrary.make_rot_from_z(delta), False)
            bar.set_actor_scale3d(ue.Vector(width, width, delta.length() / 100))

        try:
            size = view.span * .11
            for axis, direction in zip("XYZ", (q.vector_forward(), q.vector_right(), q.vector_up())):
                line(f"{name} | {axis}", pos, direction * size, axis, size * .00085)
            for limb in tree.limbs:
                if name in limb.joints and limb.end in poles:
                    pole = view.origin + poles[limb.end]
                    start = view.markers[limb.bend].get_actor_location()
                    line(f"{limb.bend} | Pole", start, pole - start, "Z", size * .00032)
                    marker = view.spawn(view.sphere, pole, "IK pole", view.colors["Z"])
                    self.axes.append(marker)
                    marker.set_actor_scale3d(ue.Vector(1, 1, 1) * (size * .0025))
            self.axes_for = name
            self.remember()
        except Exception:
            self.clear_axes()
            raise
        finally:
            view.actors.set_selected_level_actors([a for a in selected if valid(a)])

    def tick(self, dt):
        if not self.snapshot:
            return
        self.elapsed += dt
        if self.elapsed < .15:
            return
        self.elapsed = 0
        try:
            if self.invalidate_if_moved():
                ue.log(ui_text("Guides moved. Refresh the overlay to recalculate.",
                               "已移动关节，请重新打开可视化以刷新结果。"))
                return
            selected = self.view.actors.get_selected_level_actors()
            if len(selected) != 1:
                return
            name = next((n for n, a in self.view.markers.items() if a == selected[0]), None)
            if name and self.weights_for and self.weights_for != name:
                self.show_weights(name)
            if name and self.axes_for and self.axes_for != name:
                self.draw_axes(name)
        except Exception as error:
            self.clear()
            ue.log_warning(f"Mesh to Rig: {error}")
