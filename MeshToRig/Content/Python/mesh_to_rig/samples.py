"""Small original rigid-shell examples. Built on demand with stock Geometry Script."""
import unreal as ue


FOLDER = "/Game/MeshToRigSamples"
PALETTE = {
    "Ink": (0.025, 0.044, 0.07),
    "Steel": (0.24, 0.36, 0.43),
    "Pearl": (0.76, 0.86, 0.88),
    "Teal": (0.015, 0.45, 0.39),
    "Amber": (1.0, 0.37, 0.035),
    "Coral": (0.83, 0.065, 0.04),
    "Ice": (0.08, 0.87, 1.0),
}


class Model:
    """Each primitive stays a separate connected component, including the joint caps."""

    def __init__(self):
        self.mesh = ue.DynamicMesh()
        self.colors = []

    def part(self, color, primitive, transform, *dimensions):
        if color not in self.colors:
            self.colors.append(color)
        piece = ue.DynamicMesh()
        primitive(piece, ue.GeometryScriptPrimitiveOptions(), transform, *dimensions,
                  origin=ue.GeometryScriptPrimitiveOriginMode.CENTER)
        ue.GeometryScript_Materials.clear_material_i_ds(piece, self.colors.index(color))
        ue.GeometryScript_MeshEdits.append_mesh(self.mesh, piece, ue.Transform())

    def ball(self, center, size, color):
        scale = (size,) * 3 if isinstance(size, (int, float)) else size
        self.part(color, ue.GeometryScript_Primitives.append_sphere_lat_long,
                  ue.Transform(location=center, scale=scale), 1, 8, 12)

    def box(self, center, dimensions, color):
        self.part(color, ue.GeometryScript_Primitives.append_box,
                  ue.Transform(location=center), *dimensions)

    def rod(self, start, end, radius, color, tip=None):
        a, b = ue.Vector(*start), ue.Vector(*end)
        transform = ue.Transform(location=(a + b) * 0.5, rotation=ue.MathLibrary.make_rot_from_z(b - a))
        self.part(color, ue.GeometryScript_Primitives.append_cone, transform,
                  radius, tip or radius, (b - a).length(), 20, 1)

    def leg(self, hip, knee, ankle, paint):
        self.rod(hip, knee, 4.3, paint, 3.4)
        self.rod(knee, ankle, 3.1, "Steel", 1.5)
        self.ball(hip, 5.2, "Ink")
        self.ball(knee, 4.6, "Ink")
        self.ball(ankle, 3, "Ink")


def crawler(pairs):
    m = Model()
    paint = "Teal" if pairs == 3 else "Coral"
    m.ball((-26, 0, 41), (30, 23, 20), "Ink")
    for sign in (-1, 1):
        m.ball((-26, sign * 10, 48), (29, 13, 14), paint)
    m.ball((14, 0, 41), (29, 19, 15), "Steel")
    m.ball((32, 0, 44), (16, 17, 14), "Ink")
    for sign in (-1, 1):
        m.ball((45, sign * 7, 48), 3.6, "Ice")
        if pairs == 3:
            m.rod((40, sign * 8, 51), (62, sign * 19, 68), 1.4, "Ink", 0.8)
            m.ball((62, sign * 19, 68), 2.6, "Amber")
        else:
            m.ball((41, sign * 13, 44), 2.4, "Ice")
            m.rod((41, sign * 7, 36), (51, sign * 6, 26), 3, "Pearl", 0.6)
        for i in range(pairs):
            row = 1 - 2 * i / (pairs - 1)
            m.leg((7 + 25 * row, sign * 16, 40),
                  (7 + 55 * row, sign * (57 - 11 * row**2), 63),
                  (7 + 78 * row, sign * (81 - 19 * row**2), 3), paint)
    return m


def hound():
    m = Model()
    m.box((0, 0, 62), (91, 29, 19), "Ink")
    m.box((0, 0, 73), (79, 36, 9), "Amber")
    m.rod((35, 0, 68), (54, 0, 90), 9, "Steel")
    m.box((60, 0, 92), (32, 28, 22), "Amber")
    m.box((74, 0, 92), (9, 30, 12), "Ink")
    m.box((79, 0, 93), (2, 23, 3), "Ice")
    for side in (-1, 1):
        m.box((49, side * 11, 105), (6, 5, 13), "Ink")
        for x in (-36, 36):
            m.leg((x, side * 18, 62), (x * 0.73, side * 18, 36), (x, side * 18, 3), "Amber")
            m.box((x + 2, side * 18, 3), (13, 10, 6), "Ink")
    return m


def rover():
    m = Model()
    m.box((0, 0, 38), (167, 74, 18), "Ink")
    m.box((0, 0, 51), (178, 82, 14), "Amber")
    m.box((-6, 0, 70), (92, 74, 25), "Steel")
    m.box((-6, 0, 85), (102, 82, 7), "Pearl")
    m.box((89, 0, 54), (3, 67, 5), "Ice")
    for side in (-1, 1):
        for x in (-60, 60):
            def axle(y):
                return (x, y * side, 26)
            m.rod(axle(37), axle(59), 26, "Ink")
            m.rod(axle(59), axle(61), 17, "Steel")
            m.rod(axle(61), axle(63), 8, "Amber")
            m.box((x, 62 * side, 38), (4, 3, 8), "Pearl")
    return m


SAMPLES = {"Hound": ("Quadruped", hound), "Beetle": ("Hexapod", lambda: crawler(3)),
           "Spider": ("Spider", lambda: crawler(4)), "Rover": ("Vehicle", rover)}


def material(color):
    path = FOLDER + "/MI_" + color
    lib = ue.EditorAssetLibrary
    if lib.does_asset_exist(path):
        return lib.load_asset(path)
    asset = ue.AssetToolsHelpers.get_asset_tools().create_asset(
        "MI_" + color, FOLDER, ue.MaterialInstanceConstant, ue.MaterialInstanceConstantFactoryNew())
    edit = ue.MaterialEditingLibrary
    edit.set_material_instance_parent(asset, ue.load_asset("/Engine/BasicShapes/BasicShapeMaterial"))
    edit.set_material_instance_vector_parameter_value(asset, "Color", ue.LinearColor(*PALETTE[color], 1))
    edit.update_material_instance(asset)
    if not lib.save_loaded_asset(asset, False):
        raise RuntimeError(f"Could not save {path}.")
    return asset


def create_samples():
    lib = ue.EditorAssetLibrary
    result = {}
    for name, (profile, factory) in SAMPLES.items():
        path = FOLDER + "/SM_" + name
        if lib.does_asset_exist(path):
            asset = lib.load_asset(path)
            if not isinstance(asset, ue.StaticMesh):
                raise ValueError(f"Expected a Static Mesh at {path}.")
        else:
            model = factory()
            opts = ue.GeometryScriptCreateNewStaticMeshAssetOptions()
            opts.enable_collision = False
            asset, status = ue.GeometryScript_NewAssetUtils.create_new_static_mesh_asset_from_mesh(
                model.mesh, path, opts)
            if not asset or status != ue.GeometryScriptOutcomePins.SUCCESS:
                raise RuntimeError(f"Could not build {path}.")
            slots = [ue.StaticMaterial(material_interface=material(c), material_slot_name=c)
                     for c in model.colors]
            asset.set_editor_property("static_materials", slots)
            if not lib.save_loaded_asset(asset, False):
                raise RuntimeError(f"Could not save {path}.")
        result[profile] = asset
    return result
