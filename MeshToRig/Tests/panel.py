"""Open, reuse, close and recreate the real dockable editor widget."""
import unreal as ue
from mesh_to_rig import panel


def run(results):
    from mesh_to_rig import jobs
    options = jobs.MTRTransferOptions()
    options.source, options.target = (ue.load_asset(results[n]["mesh"]) for n in ("Woman", "Man"))
    assert options.source and options.target and jobs.MTRRebuildOptions().preserve == jobs.MTRKeepWeights.ALL
    subsystem = ue.get_editor_subsystem(ue.EditorUtilitySubsystem)
    widget = panel.open_panel()
    tab_id = subsystem.get_tab_id_from_blueprint(ue.load_asset(panel.ASSET))
    assert subsystem.does_tab_exist(tab_id)
    assert widget == panel.open_panel()
    root = widget.find_child_widget_by_name("CanvasPanel_0")
    assert root.get_children_count() == 1
    view = root.get_child_at(0)
    controls = [w for w in view.get_all_children() if isinstance(w, ue.Button)]
    assert len(controls) >= 15 and all(b.on_clicked.is_bound() for b in controls)
    controls[-1].on_clicked.broadcast()  # clear the preview, a safe no-op in a clean project
    assert subsystem.close_tab_by_id(tab_id)
    reopened = panel.open_panel()
    assert reopened.find_child_widget_by_name("CanvasPanel_0").get_children_count() == 1
    subsystem.close_tab_by_id(tab_id)
    return dict(buttons=len(controls), reopened=True)
