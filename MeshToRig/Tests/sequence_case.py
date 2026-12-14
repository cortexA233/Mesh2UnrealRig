"""Real possessable + control track for isolated editor tests."""
from contextlib import contextmanager
from uuid import uuid4
import unreal as ue


@contextmanager
def take(mesh, keys, end=5):
    actors = ue.get_editor_subsystem(ue.EditorActorSubsystem)
    world = ue.get_editor_subsystem(ue.UnrealEditorSubsystem).get_editor_world()
    actor = actors.spawn_actor_from_object(mesh, ue.Vector(), transient=True)
    editor = ue.LevelSequenceEditorBlueprintLibrary
    previous = editor.get_current_level_sequence()
    try:
        seq = ue.AssetToolsHelpers.get_asset_tools().create_asset(
            "LS_Test_" + uuid4().hex[:8], "/Game/MTRTests", ue.LevelSequence, ue.LevelSequenceFactoryNew())
        seq.set_display_rate(ue.FrameRate(30, 1))
        seq.set_playback_start(0)
        seq.set_playback_end(end)
        binding = seq.add_possessable(actor)
        assert editor.open_level_sequence(seq)
        bp = mesh.get_editor_property("default_animating_rig")
        track = ue.ControlRigSequencerLibrary.find_or_create_control_rig_track(
            world, seq, bp.generated_class(), binding)
        section = track.get_sections()[0]
        section.set_range(0, end)
        editor.refresh_current_level_sequence()
        channels = {str(c.channel_name): c for c in section.get_all_channels()}
        for name, samples in keys.items():
            for frame, value in samples.items():
                channels[name].add_key(ue.FrameNumber(frame), float(value))
        editor.refresh_current_level_sequence()
        editor.set_current_time(0)
        editor.force_update()
        yield seq, ue.ControlRigSequencerLibrary.get_control_rigs(seq)[0], actor
    finally:
        editor.close_level_sequence()
        actors.destroy_actor(actor)
        if previous:
            editor.open_level_sequence(previous)
