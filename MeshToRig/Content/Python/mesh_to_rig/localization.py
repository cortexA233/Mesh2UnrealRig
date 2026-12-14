"""UE registers property and enum display names when the editor starts."""

import unreal as ue


_LANGUAGE = ue.InternationalizationLibrary.get_current_language().split("-")[0].lower()


def ui_text(english, chinese):
    return chinese if _LANGUAGE == "zh" else english
