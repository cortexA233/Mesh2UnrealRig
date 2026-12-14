"""Non-destructive final-weight edits from the Skeletal Mesh context menu."""
from math import dist
import unreal as ue

from .guide_editor import dialog
from .localization import ui_text
from .weight_edit import SkinEdits


@ue.uenum()
class MTRWeightAction(ue.EnumBase):
    PAINT = ue.uvalue(0, meta={"DisplayName": ui_text("Set influence", "设置权重")})
    SMOOTH = ue.uvalue(1, meta={"DisplayName": ui_text("Smooth", "平滑")})
    MIRROR = ue.uvalue(2, meta={"DisplayName": ui_text("Mirror across center", "镜像到对侧")})
    LOCK = ue.uvalue(3, meta={"DisplayName": ui_text("Lock", "锁定")})
    UNLOCK = ue.uvalue(4, meta={"DisplayName": ui_text("Unlock", "解锁")})
    TWIST = ue.uvalue(5, meta={"DisplayName": ui_text("Add twist helper", "增加扭转辅助骨")})


@ue.uclass()
class MTRWeightOptions(ue.Object):
    action = ue.uproperty(MTRWeightAction, meta={"DisplayName": ui_text("Action", "操作")})
    vertices = ue.uproperty(str, meta={"DisplayName": ui_text("Vertex IDs (e.g. 4,8,12)", "顶点编号（逗号分隔）")})
    radius = ue.uproperty(float, meta={"DisplayName": ui_text("Radius (cm)", "半径（厘米）"), "ClampMin": "0"})
    joint = ue.uproperty(str, meta={"DisplayName": ui_text("Joint (paint or twist)", "关节名（设置权重或扭转）")})
    amount = ue.uproperty(float, meta={"DisplayName": ui_text("Weight or smoothing", "权重或平滑强度"),
                                      "ClampMin": "0", "ClampMax": "1"})


def show(mesh):
    if not mesh:
        raise ValueError(ui_text("Select a generated SK mesh.", "请选择已生成的骨骼网格。"))
    edit = SkinEdits(mesh)
    options = MTRWeightOptions()
    options.amount = .5
    if not dialog(ui_text("Edit weights on a copy", "在副本上修改权重"), options):
        return
    if options.action == MTRWeightAction.TWIST:
        edit.twist(options.joint.strip())
    else:
        ids = edit.indices(int(i.strip()) for i in options.vertices.split(",") if i.strip())
        if not ids:
            raise ValueError("Specify one or more final vertex IDs from the diagnostic report.")
        if options.radius > 0:
            centers = [edit.points[i] for i in ids]
            ids = {i for i, p in enumerate(edit.points) if any(dist(p, c) <= options.radius for c in centers)}
        if options.action == MTRWeightAction.PAINT:
            edit.paint(ids, options.joint.strip(), options.amount)
        elif options.action == MTRWeightAction.SMOOTH:
            edit.smooth(ids, options.amount)
        elif options.action == MTRWeightAction.MIRROR:
            edit.mirror(ids)
        else:
            edit.lock(ids, options.action == MTRWeightAction.LOCK)
    result, _ = edit.build()
    ue.EditorAssetLibrary.sync_browser_to_objects([result.get_path_name()])
