import json
import logging
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from textwrap import dedent
from threading import Event
from unittest.mock import Mock

import pytest

from _streamlit_app import app_core
from _streamlit_app.app_core import (
    ScoreClassification,
    classify_understandability,
    configure_event_logger,
    create_prompt,
    extract_tagged_response,
    format_one_click_results,
    get_cefr,
    get_zix,
    load_understandability_functions,
    model_request_parameters,
    start_understandability_loading,
    strip_markdown,
    temperature_request_parameters,
    write_event_log,
)


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (-3, ScoreClassification("schwer verständlich", "red")),
        (-2, ScoreClassification("nur mässig verständlich", "orange")),
        (-1, ScoreClassification("nur mässig verständlich", "orange")),
        (0, ScoreClassification("gut verständlich", "green")),
        (5, ScoreClassification("gut verständlich", "green")),
    ],
)
def test_classify_understandability_maps_score_to_band(score, expected):
    assert classify_understandability(score, limit_hard=0, limit_medium=-2) == expected


@pytest.mark.parametrize(
    ("limit_hard", "limit_medium"),
    [
        (-2, 0),
        (0, 0),
    ],
)
def test_classify_understandability_rejects_invalid_thresholds(limit_hard, limit_medium):
    with pytest.raises(ValueError, match="limit_medium must be lower than limit_hard"):
        classify_understandability(
            0,
            limit_hard=limit_hard,
            limit_medium=limit_medium,
        )


@pytest.mark.parametrize(
    ("response", "error"),
    [
        ("<leichtesprache>Falsche Sprache.</leichtesprache>", "expected <einfachesprache>"),
        ("<einfachesprache>Erster Text.", "expected <einfachesprache>"),
        ("<einfachesprache>   </einfachesprache>", "empty"),
    ],
)
def test_extract_tagged_response_requires_non_empty_matching_tag(response: str, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        extract_tagged_response(response, "einfachesprache")


def test_model_request_parameters_preserves_defaults() -> None:
    expected = {"extra_body": {"provider": {"sort": "price"}}}
    assert model_request_parameters({"id": "example/model"}) == expected
    assert (
        model_request_parameters({"reasoning_effort": "default", "subprovider": "default"})
        == expected
    )


@pytest.mark.parametrize("effort", ["none", "minimal", "low", "medium", "high", "xhigh", "max"])
def test_reasoning_without_provider_requires_parameter_support(effort: str) -> None:
    assert model_request_parameters({"reasoning_effort": effort}) == {
        "extra_body": {
            "reasoning": {"effort": effort},
            "provider": {"sort": "price", "require_parameters": True},
        }
    }


def test_model_request_parameters_applies_reasoning_and_strict_provider() -> None:
    assert model_request_parameters(
        {"reasoning_effort": "high", "subprovider": "vendor_name/region-1"}
    ) == {
        "extra_body": {
            "reasoning": {"effort": "high"},
            "provider": {
                "only": ["vendor_name/region-1"],
                "allow_fallbacks": True,
                "require_parameters": True,
                "sort": "price",
            },
        }
    }


def test_model_request_parameters_routes_among_allowed_providers_by_price() -> None:
    assert model_request_parameters({"subprovider": ["openai/flex", "openai"]}) == {
        "extra_body": {
            "provider": {
                "only": ["openai/flex", "openai"],
                "allow_fallbacks": True,
                "require_parameters": True,
                "sort": "price",
            }
        }
    }


@pytest.mark.parametrize("effort", ["invalid", None])
def test_model_request_parameters_rejects_invalid_reasoning(effort: object) -> None:
    with pytest.raises(ValueError, match="reasoning_effort"):
        model_request_parameters({"reasoning_effort": effort})


@pytest.mark.parametrize(
    "provider",
    [
        "",
        "OpenAI",
        None,
        ("openai",),
        "../openai",
        "openai//flex",
        "openai/",
        "openai\n",
        [],
        ["default"],
        ["openai", 1],
    ],
)
def test_model_request_parameters_rejects_invalid_provider(provider: object) -> None:
    with pytest.raises(ValueError, match="subprovider"):
        model_request_parameters({"subprovider": provider})


@pytest.mark.parametrize("temperature", ["0.5", 1, True, None])
def test_temperature_request_parameters_rejects_invalid_values(temperature):
    with pytest.raises(ValueError, match="'default' or a float"):
        temperature_request_parameters(temperature)


@pytest.mark.parametrize("analysis", [False, True])
@pytest.mark.parametrize(
    ("leichte_sprache", "language", "level", "tag", "rule"),
    [
        (
            False,
            "Einfache Sprache",
            "B1 bis A2",
            "einfachesprache",
            "höchstens 12 Wörtern",
        ),
        (True, "Leichte Sprache", "A2 bis A1", "leichtesprache", "maximal 85 Zeichen"),
    ],
)
def test_prompt_preserves_source_and_language_contract(
    analysis: bool,
    leichte_sprache: bool,
    language: str,
    level: str,
    tag: str,
    rule: str,
) -> None:
    # Literal contract anchors protect routing without duplicating template assembly.
    source = "Grüsse: {rules} und <Beispiel> bleiben erhalten."
    prompt, system = create_prompt(
        source, analysis=analysis, leichte_sprache=leichte_sprache, condense_text=False
    )
    assert prompt.endswith(source)
    assert prompt.count(source) == 1
    assert language in prompt and language in system
    assert level in system
    assert f"<{tag}>" in prompt and f"<{tag}>" in system
    assert rule in prompt
    if analysis:
        assert "Satz für Satz" in prompt
        assert "Mache einen Vorschlag für einen vereinfachten Satz." in prompt
        assert "Befolge diesen Ablauf von Anfang bis Ende" in prompt
    else:
        assert "ALLE Informationen" in prompt


@pytest.mark.parametrize("analysis", [False, True])
@pytest.mark.parametrize("leichte_sprache", [False, True])
def test_condensing_changes_only_leichte_sprache_rewrites(
    analysis: bool, leichte_sprache: bool
) -> None:
    options = {"analysis": analysis, "leichte_sprache": leichte_sprache}
    complete, system = create_prompt("Quelltext", condense_text=False, **options)
    condensed, condensed_system = create_prompt("Quelltext", condense_text=True, **options)
    if leichte_sprache and not analysis:
        assert "ALLE Informationen" in complete
        assert "lass den Rest weg" in condensed
        assert "ALLE Informationen" not in condensed
        assert "kürze nicht" not in condensed_system
        assert "vollständig" not in condensed
    else:
        assert (condensed, condensed_system) == (complete, system)


def test_strip_markdown_removes_headers_and_emphasis():
    text = "# Titel\n## Untertitel\nDies ist **fett** und *kursiv* und __auch__ und _so_."

    result = strip_markdown(text)

    assert result == "Titel\nUntertitel\nDies ist fett und kursiv und auch und so."


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("######## Titel", "Titel"),
        (" \t##   Eingerückt", "Eingerückt"),
        ("Text\n## Titel\nText", "Text\nTitel\nText"),
        ("#", ""),
        ("Text\n###   \nText", "Text\n\nText"),
        ("# Titel ###", "Titel"),
        ("## ##", ""),
        ("## Titel ##   \r\nText", "Titel\r\nText"),
    ],
)
def test_strip_markdown_removes_header_markers_at_line_start(text, expected):
    assert strip_markdown(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("# C#", "C#"),
        ("## Titel#", "Titel#"),
        ("### foo ### b", "foo ### b"),
    ],
)
def test_strip_markdown_keeps_hashes_belonging_to_header_text(text, expected):
    assert strip_markdown(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "C# Kurs am Montag",
        "Raum # 3",
        "#Zürich ist schön",
    ],
)
def test_strip_markdown_keeps_hash_outside_headers(text):
    assert strip_markdown(text) == text


@pytest.mark.parametrize(
    "text",
    [
        "anmeldung_kurs@example.ch",
        "www.example.ch/formular_2026.pdf",
        "Bürger*innen",
        "Liebe Kund*innen und Mitarbeiter_innen",
    ],
)
def test_strip_markdown_keeps_literal_underscores_and_asterisks(text):
    assert strip_markdown(text) == text


def test_strip_markdown_keeps_gender_star_inside_emphasis():
    assert strip_markdown("**Bürger*innen** und *Kund*innen*") == "Bürger*innen und Kund*innen"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Das ist **sehr\nwichtig** heute.", "Das ist sehr\nwichtig heute."),
        ("Das ist __sehr\nwichtig__ heute.", "Das ist sehr\nwichtig heute."),
        ("Das ist *sehr\nwichtig* heute.", "Das ist sehr\nwichtig heute."),
        ("Das ist _sehr\nwichtig_ heute.", "Das ist sehr\nwichtig heute."),
        (
            "Das ist *eins\nzwei\ndrei\nvier* heute.",
            "Das ist eins\nzwei\ndrei\nvier heute.",
        ),
    ],
)
def test_strip_markdown_removes_emphasis_across_line_breaks(text, expected):
    assert strip_markdown(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Erster **Absatz\n\nZweiter** Absatz.",
        "Erster *Absatz\n\nZweiter* Absatz.",
        "Erster **Absatz\n  \nZweiter** Absatz.",
    ],
)
def test_strip_markdown_keeps_markers_separated_by_blank_line(text):
    assert strip_markdown(text) == text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("* **eins**\n* *zwei*\n* drei", "* eins\n* zwei\n* drei"),
        ("* Bürger*innen\n* Kund*innen", "* Bürger*innen\n* Kund*innen"),
    ],
)
def test_strip_markdown_keeps_star_list_bullets(text, expected):
    assert strip_markdown(text) == expected


def test_strip_markdown_handles_mixed_emphasis_and_literal_markers_in_text():
    text = dedent("""\
        # Anmeldung

        ## Für **alle Bürger*innen**

        Melden Sie sich **bis Freitag** an. Das ist ***sehr wichtig***.
        Schreiben Sie an anmeldung_kurs@example.ch (_nicht_ per Post).

        Bringen Sie mit:

        * Ihre **Kranken*versicherungs*karte**
        * einen _gültigen_ Ausweis
        * *das ausgefüllte Formular*

        Das Formular finden Sie hier: www.example.ch/formular_2026.pdf

        Fragen? Unsere **_Mitarbeiter_innen_** und __Kund*innen-Beratung__ helfen.
        """)

    result = strip_markdown(text)

    assert result == dedent("""\
        Anmeldung

        Für alle Bürger*innen

        Melden Sie sich bis Freitag an. Das ist sehr wichtig.
        Schreiben Sie an anmeldung_kurs@example.ch (nicht per Post).

        Bringen Sie mit:

        * Ihre Kranken*versicherungs*karte
        * einen gültigen Ausweis
        * das ausgefüllte Formular

        Das Formular finden Sie hier: www.example.ch/formular_2026.pdf

        Fragen? Unsere Mitarbeiter_innen und Kund*innen-Beratung helfen.
        """)


def test_extract_tagged_response_preserves_paragraphs_and_joins_matching_blocks() -> None:
    response = (
        "<einfachesprache>\nTitel\n\nErster Absatz.</einfachesprache>"
        "<leichtesprache>Anderer Entwurf.</leichtesprache>"
        "<einfachesprache>Zweiter Teil.</einfachesprache>"
    )

    assert extract_tagged_response(response, "einfachesprache") == (
        "Titel\n\nErster Absatz.\nZweiter Teil."
    )


@pytest.fixture
def isolated_loader(monkeypatch: pytest.MonkeyPatch) -> None:
    # Reset shared cache only for isolation; assertions use the public loader API.
    monkeypatch.setattr("_streamlit_app.app_core._understandability_future", None)


def test_understandability_background_load_serves_concurrent_callers(
    monkeypatch: pytest.MonkeyPatch, isolated_loader: None
) -> None:
    import_started = Event()
    release_import = Event()
    imports = []

    def slow_import() -> tuple:
        imports.append(1)
        import_started.set()
        if not release_import.wait(timeout=5):
            raise TimeoutError("Test did not release loader")
        return (lambda text: {"Ein Text.": 1.5}[text], lambda score: {1.5: "B1"}[score])

    monkeypatch.setattr("_streamlit_app.app_core._import_understandability_functions", slow_import)
    future = start_understandability_loading()
    try:
        assert import_started.wait(timeout=5)
        assert not future.done()
        with ThreadPoolExecutor(max_workers=4) as executor:
            callers = [executor.submit(start_understandability_loading) for _ in range(4)]
            warmups = [caller.result(timeout=5) for caller in callers]
    finally:
        release_import.set()
        future.result(timeout=5)

    for warmup in warmups:
        score, cefr = warmup.result(timeout=5)
        assert score("Ein Text.") == 1.5
        assert cefr(1.5) == "B1"
    assert get_zix("Ein Text.") == 1.5
    assert get_cefr(1.5) == "B1"
    assert len(imports) == 1


def test_understandability_load_failure_reaches_public_callers(
    monkeypatch: pytest.MonkeyPatch, isolated_loader: None
) -> None:
    def fail_import() -> tuple:
        raise RuntimeError("ZIX import failed")

    monkeypatch.setattr("_streamlit_app.app_core._import_understandability_functions", fail_import)
    future = start_understandability_loading()
    with pytest.raises(RuntimeError, match="ZIX import failed"):
        future.result(timeout=5)
    for operation in (
        load_understandability_functions,
        lambda: get_zix("Text"),
        lambda: get_cefr(1),
    ):
        with pytest.raises(RuntimeError, match="ZIX import failed"):
            operation()


def test_background_loading_does_not_prevent_process_exit(
    monkeypatch: pytest.MonkeyPatch, isolated_loader: None
) -> None:
    # Record the loader call in this process: mutmut's stats plugin is not
    # initialized in a standalone interpreter. Actual mutant IDs are forwarded.
    monkeypatch.setattr(app_core, "_import_understandability_functions", lambda: (str, str))
    app_core.start_understandability_loading().result(timeout=2)
    child_env = os.environ.copy()
    if child_env.get("MUTANT_UNDER_TEST") == "stats":
        child_env.pop("MUTANT_UNDER_TEST")
    # The worker deliberately never finishes. Process exit is the public daemon
    # behavior; subprocess.run kills and reaps the child if a mutation hangs it.
    script = """
from threading import Event
from _streamlit_app import app_core
started = Event()
def load():
    started.set()
    Event().wait()
app_core._import_understandability_functions = load
app_core.start_understandability_loading()
assert started.wait(2)
"""
    completed = subprocess.run(
        ["uv", "run", "--active", "--offline", "--no-sync", "python", "-c", script],
        check=False,
        capture_output=True,
        timeout=5,
        env=child_env,
    )
    assert completed.returncode == 0, completed.stderr.decode()


@pytest.mark.parametrize("settings", [{}, {"enabled": False}])
def test_disabled_event_logging_creates_no_file(tmp_path: Path, settings: dict) -> None:
    logger = configure_event_logger(settings, base_dir=tmp_path)
    write_event_log(logger, {"success": True})
    assert not list(tmp_path.iterdir())


def test_reconfiguring_logging_replaces_destination_and_disabled_logging_stops_writes(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    with caplog.at_level(logging.INFO):
        logger = configure_event_logger({"enabled": True}, base_dir=tmp_path)
        write_event_log(logger, {"sequence": 1})
        write_event_log(logger, {"sequence": 2})
        destination = tmp_path / "second.log"
        logger = configure_event_logger(
            {"enabled": True, "filename": str(destination), "level": "WARNING"},
            base_dir=tmp_path / "unused",
        )
        write_event_log(logger, {"sequence": 3})
        logger.warning("Grüezi %s", "Zürich")
        logger = configure_event_logger({}, base_dir=tmp_path)
        logger.warning("This event must not be logged")

    first = (tmp_path / "app.log").read_text(encoding="utf-8").splitlines()
    entries = [json.loads(line) for line in first]
    assert [entry["event"] for entry in entries] == [{"sequence": 1}, {"sequence": 2}]
    assert all(entry["message"] == "model_request" for entry in entries)
    filtered = json.loads(destination.read_text(encoding="utf-8"))
    assert filtered["level"] == "WARNING"
    assert filtered["message"] == "Grüezi Zürich"
    assert not caplog.records
    assert "This event must not be logged" not in capsys.readouterr().err


def test_one_click_preserves_unscorable_output_and_other_model_results() -> None:
    cefr = Mock(return_value="B1")
    success, output = format_one_click_results(
        {
            "Unscorable": (True, "12345"),
            "Scored": (True, "Ein Text."),
            "Failed": (False, "private failure details"),
        },
        score_fn=lambda text: {"12345": None, "Ein Text.": 1.6}[text],
        cefr_fn=cefr,
    )

    assert success is True
    assert "Ergebnis von Unscorable (Verständlichkeit: nicht verfügbar) -----\n\n12345" in output
    assert "Scored (Verständlichkeit: 2, Niveau etwa B1) -----\n\nEin Text." in output
    assert "Fehlgeschlagen: Failed" in output
    assert "private failure details" not in output
    cefr.assert_called_once_with(1.6)


def test_one_click_does_not_score_failures_or_whitespace() -> None:
    score, cefr = Mock(), Mock()
    success, output = format_one_click_results(
        {"Failed": (False, "private failure details"), "Blank": (True, " \n ")},
        score_fn=score,
        cefr_fn=cefr,
    )
    assert success is False
    assert "Fehlgeschlagen: Failed, Blank" in output
    assert "private failure details" not in output
    score.assert_not_called()
    cefr.assert_not_called()
