"""Interactive batch, rebuild and transfer dialogs for the shared editor commands."""
from collections import Counter
import unreal as ue

from .guide_editor import dialog
from .localization import ui_text
from .stress import read_setup
from .transfer import retarget, transfer_plan
from .workflow import batch_generate, compatibility, rebuild


@ue.uclass()
class MTRBatchOptions(ue.Object):
    output = ue.uproperty(str, meta={"DisplayName": ui_text("Output folder", "输出目录")})
    lod_count = ue.uproperty(int, meta={"ClampMin": "1", "ClampMax": "8", "DisplayName": "LOD count"})
    allow_ambiguous = ue.uproperty(bool, meta={"DisplayName": ui_text(
        "Build ambiguous suggestions too", "也生成识别结果有歧义的资产")})


@ue.uenum()
class MTRKeepWeights(ue.EnumBase):
    ALL = ue.uvalue(0, meta={"DisplayName": ui_text("Preserve all final weights", "保留全部最终权重")})
    LOCKED = ue.uvalue(1, meta={"DisplayName": ui_text("Preserve locked vertices", "仅保留锁定顶点")})
    NONE = ue.uvalue(2, meta={"DisplayName": ui_text("Refit all weights", "重新计算全部权重")})


@ue.uclass()
class MTRRebuildOptions(ue.Object):
    output = ue.uproperty(str, meta={"DisplayName": ui_text("New output folder", "新资产输出目录")})
    preserve = ue.uproperty(MTRKeepWeights, meta={"DisplayName": ui_text("Weights", "权重")})
    lod_count = ue.uproperty(int, meta={"ClampMin": "1", "ClampMax": "8", "DisplayName": "LOD count"})


@ue.uclass()
class MTRTransferOptions(ue.Object):
    source = ue.uproperty(ue.SkeletalMesh, meta={"DisplayName": ui_text("Source SK", "来源骨骼网格")})
    target = ue.uproperty(ue.SkeletalMesh, meta={"DisplayName": ui_text("Target SK", "目标骨骼网格")})
    clips = ue.uproperty(ue.Array(ue.AnimSequence), meta={"DisplayName": ui_text(
        "Animations to copy (optional)", "要复制的动画（可选）")})


def message(text):
    ue.EditorDialog.show_message("Mesh to Rig", text, ue.AppMsgType.OK)


def run(action):
    from . import editor
    selected = ue.EditorUtilityLibrary.get_selected_assets()
    meshes = [a for a in selected if isinstance(a, ue.SkeletalMesh)]
    if action == "batch":
        inputs = [a for a in selected if isinstance(a, ue.StaticMesh)]
        if not inputs:
            raise ValueError(ui_text("Select Static Mesh assets.", "请选择静态网格。"))
        options = MTRBatchOptions()
        options.output, options.lod_count = "/Game/AutoRigs", 1
        if not dialog(ui_text(f"Batch · {len(inputs)} meshes", f"批处理 · {len(inputs)} 个模型"), options):
            return
        report = batch_generate(inputs, output=options.output, lod_count=options.lod_count,
                                allow_ambiguous=options.allow_ambiguous)
        counts = Counter(r["status"] for r in report["items"])
        summary = " · ".join(f"{k} {v}" for k, v in counts.items())
        if report["cancelled"]:
            summary += ui_text(" · Cancelled", " · 已取消")
        message(summary + "\n" + report["path"])
    elif action == "rebuild":
        mesh = editor.selected_mesh()
        if not mesh:
            raise ValueError(ui_text("Select the SK mesh to rebuild.", "请选择要重建的骨骼网格。"))
        source, tree, _, folder, _ = read_setup(mesh)
        if editor.preview:
            if editor.preview.source != source:
                raise ValueError(ui_text("Clear the unrelated guide preview first.", "请先关闭其他模型的引导预览。"))
            tree = editor.preview.read()
        options = MTRRebuildOptions()
        options.output = folder
        options.lod_count = ue.get_editor_subsystem(ue.SkeletalMeshEditorSubsystem).get_lod_count(mesh)
        diff = compatibility(mesh, tree)
        if any(diff.values()):
            ue.log_warning("Mesh to Rig: " + str(diff))
        title = ui_text("Rebuild with current guides", "使用当前引导重建") if editor.preview else ui_text(
            "Rebuild with saved guides", "使用已保存引导重建")
        if not dialog(title, options):
            return
        result = rebuild(mesh, tree, preserve=("all", "locked", "none")[options.preserve.value],
                         output=options.output, lod_count=options.lod_count)
        editor.clear_preview()
        ue.EditorAssetLibrary.sync_browser_to_objects([result["mesh"].get_path_name()])
        message(result["mesh"].get_path_name() + "\n" + result["stress"]["status"])
    elif action == "transfer":
        options = MTRTransferOptions()
        if meshes:
            options.source = meshes[0]
        if len(meshes) > 1:
            options.target = meshes[1]
        options.clips = [a for a in selected if isinstance(a, ue.AnimSequence)]
        if not dialog(ui_text("Retarget copies", "重定向到新副本"), options):
            return
        if not options.source or not options.target:
            raise ValueError(ui_text("Choose both meshes.", "请选择来源和目标网格。"))
        plan = transfer_plan(options.source, options.target)
        ue.log("Mesh to Rig: " + str(plan))
        result = retarget(options.source, options.target, options.clips)
        assets = [result["retargeter"], *result["animations"]]
        ue.EditorAssetLibrary.sync_browser_to_objects([a.get_path_name() for a in assets])
        message(ui_text("Mapped chains · ", "已映射骨链 · ") + ", ".join(plan["mapped"]) +
                ui_text("\nSource only · ", "\n仅来源 · ") + ", ".join(plan["source_only"]) +
                ui_text("\nTarget only · ", "\n仅目标 · ") + ", ".join(plan["target_only"]))
