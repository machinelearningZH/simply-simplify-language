"""Regression tests for preserving conditional meaning in Leichte Sprache prompts."""

from _streamlit_app.app_core import create_prompt


def test_leichte_sprache_prompt_preserves_condition_and_consequence() -> None:
    prompt, system = create_prompt(
        "Wenn Sie den Antrag bis Freitag einreichen, erhalten Sie eine Bestätigung.",
        analysis=False,
        leichte_sprache=True,
        condense_text=False,
    )

    combined = f"{prompt}\n{system}"
    assert "Erhalte immer die Bedingung und ihre Folge." in combined
    assert "nur wenn" in combined
    assert "klaren Wenn-dann-Form" in combined
    assert "vielleicht niemals als Ersatz für die Bedingung" in combined


def test_einfache_sprache_prompt_is_not_changed_by_leichtesprache_rule() -> None:
    prompt, system = create_prompt(
        "Wenn Sie den Antrag bis Freitag einreichen, erhalten Sie eine Bestätigung.",
        analysis=False,
        leichte_sprache=False,
        condense_text=False,
    )

    combined = f"{prompt}\n{system}"
    assert "Erhalte immer die Bedingung und ihre Folge." not in combined
