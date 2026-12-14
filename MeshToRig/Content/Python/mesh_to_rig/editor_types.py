"""Details panel fields for per-guide skinning."""
import unreal as ue

from .localization import ui_text


@ue.uenum()
class MeshRigRole(ue.EnumBase):
    AUTO = ue.uvalue(0)
    BODY = ue.uvalue(1)
    HEAD = ue.uvalue(2)
    LIMB = ue.uvalue(3)
    EYE = ue.uvalue(4)
    ACCESSORY = ue.uvalue(5)


@ue.uenum()
class MeshRigPartMode(ue.EnumBase):
    AUTO = ue.uvalue(0)
    SMOOTH = ue.uvalue(1)
    RIGID = ue.uvalue(2)


@ue.uclass()
class MeshRigSkinSettings(ue.Object):
    role = ue.uproperty(MeshRigRole, meta={"DisplayName": ui_text("Skin Role", "部位类型")})
    mode = ue.uproperty(MeshRigPartMode, meta={"DisplayName": ui_text("Skin Mode", "蒙皮方式")})
    region = ue.uproperty(str, meta={"DisplayName": ui_text("Skin Region", "蒙皮区域")})
    owner = ue.uproperty(str, meta={"DisplayName": ui_text("Rigid Owner", "刚性所属骨骼")})
    exclude = ue.uproperty(str, meta={"DisplayName": ui_text("Exclude Bones (comma-separated)", "排除骨骼（英文逗号分隔）")})
    max_influences = ue.uproperty(int, meta={"DisplayName": ui_text("Max Influences", "最大影响数"),
                                            "ClampMin": "1", "ClampMax": "4"})
    falloff = ue.uproperty(float, meta={"DisplayName": ui_text("Falloff", "权重衰减"),
                                       "ClampMin": "0.1", "ClampMax": "12"})
    blend_distance = ue.uproperty(float, meta={"DisplayName": ui_text("Blend Distance (cm, 0 = auto)", "混合距离 (cm，0 为自动)"),
                                              "ClampMin": "0"})
