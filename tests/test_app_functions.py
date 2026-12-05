"""Direct offline app contracts complement Streamlit's threaded AppTest coverage.

Streamlit's AppTest runs the script as __main__, whereas mutmut tracks
_streamlit_app.sprache-vereinfachen; keeping direct function tests here ensures
mutation testing covers app functions.
"""

import importlib
import io
import json
import logging
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from threading import Event, Lock
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from docx import Document

from _streamlit_app import app_core


@pytest.fixture
def app_module(monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    """Import the trusted app in the pytest thread with inactive UI and offline services."""
    ui = MagicMock()
    ui.cache_resource = lambda function: function
    ui.button.return_value = False
    ui.toggle.return_value = False
    ui.columns.side_effect = lambda widths: [MagicMock() for _ in widths]
    # Main only asks for membership when no processing button has been pressed.
    ui.session_state = MagicMock(key_textinput="Source")
    monkeypatch.setitem(sys.modules, "streamlit", ui)
    monkeypatch.setitem(sys.modules, "app_core", app_core)
    monkeypatch.syspath_prepend(str(app_core.APP_DIR))
    monkeypatch.setenv("OPENROUTER_API_KEY", "offline-test-key")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setattr(app_core, "start_understandability_loading", lambda: None)
    monkeypatch.setattr(app_core, "get_zix", lambda text: {"Source": -1.6, "Result": 1.4}[text])
    monkeypatch.setattr(app_core, "get_cefr", lambda score: {1.4: "B1"}[score])
    name = "_streamlit_app.sprache-vereinfachen"
    monkeypatch.delitem(sys.modules, name, raising=False)
    module = importlib.import_module(name)
    ui.reset_mock()
    ui.session_state.key_textinput = "Source"
    try:
        yield module
    finally:
        sys.modules.pop(name, None)


def test_invoke_model_applies_request_overrides_and_cleans_first_choice(
    app_module: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    complete = Mock(
        return_value=SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content="  <einfachesprache># Titel\n**Result**</einfachesprache>  "
                    )
                ),
                SimpleNamespace(
                    message=SimpleNamespace(
                        content="<einfachesprache>Andere Antwort</einfachesprache>"
                    )
                ),
            ]
        )
    )
    monkeypatch.setattr(
        app_module,
        "get_openrouter_client",
        lambda: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=complete))),
    )
    monkeypatch.setattr(app_module, "TEMPERATURE", 0.7)
    monkeypatch.setattr(app_module, "MAX_TOKENS", 1234)
    monkeypatch.setattr(
        app_module,
        "MODEL_PARAMETERS",
        {"offline/model": {"extra_body": {"provider": {"only": ["offline"]}}}},
    )
    assert app_module.invoke_model("Source", "offline/model") == (
        True,
        "Titel\nResult",
    )
    complete.assert_called_once()
    request = complete.call_args.kwargs
    assert request["temperature"] == 0.7
    assert request["max_tokens"] == 1234
    assert request["extra_body"] == {"provider": {"only": ["offline"]}}
    system, user = request["messages"]
    assert (system["role"], user["role"]) == ("system", "user")
    assert "<einfachesprache>" in system["content"]
    assert user["content"].endswith("Source")
    assert "ALLE Informationen" in user["content"]


@pytest.mark.parametrize(
    "choices",
    [
        pytest.param([], id="no-choices"),
        pytest.param([SimpleNamespace(message=SimpleNamespace(content=None))], id="no-content"),
    ],
)
def test_invoke_model_missing_reply_returns_generic_failure(
    app_module: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    choices: list[SimpleNamespace],
) -> None:
    monkeypatch.setattr(
        app_module,
        "get_openrouter_client",
        lambda: SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **kwargs: SimpleNamespace(choices=choices)
                )
            )
        ),
    )
    model = next(iter(app_module.MODEL_PARAMETERS))
    assert app_module.invoke_model("Source", model) == (
        False,
        "Model response could not be created.",
    )


def test_provider_timeout_is_caught_at_client_boundary(
    app_module: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    submitted_text = "SUBMITTED_SENSITIVE_TEXT_12345"

    class ProviderRateLimitError(TimeoutError):
        status_code = 429

    complete = Mock(side_effect=ProviderRateLimitError(submitted_text))
    monkeypatch.setattr(
        app_module,
        "get_openrouter_client",
        lambda: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=complete))),
    )
    model_id = next(iter(app_module.MODEL_PARAMETERS))
    with caplog.at_level(logging.ERROR):
        result = app_module.invoke_model(submitted_text, model_id)

    assert result == (False, "Model response could not be created.")
    assert len(caplog.records) == 1
    record = caplog.records[0]
    assert f"model_id={model_id}" in record.getMessage()
    assert "error_type=ProviderRateLimitError" in record.getMessage()
    assert "status_code=429" in record.getMessage()
    assert record.exc_info is None
    assert submitted_text not in caplog.text


def test_invalid_tagged_response_logs_no_generated_text(
    app_module: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    generated_draft = "GENERATED_PRIVATE_DRAFT_98765"
    complete = Mock(
        return_value=SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=generated_draft))]
        )
    )
    monkeypatch.setattr(
        app_module,
        "get_openrouter_client",
        lambda: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=complete))),
    )
    model_id = next(iter(app_module.MODEL_PARAMETERS))
    with caplog.at_level(logging.ERROR):
        result = app_module.invoke_model("Source", model_id)

    assert result == (False, "Model response could not be created.")
    assert len(caplog.records) == 1
    record = caplog.records[0]
    assert f"model_id={model_id}" in record.getMessage()
    assert "error_type=ValueError" in record.getMessage()
    assert record.exc_info is None
    assert generated_draft not in caplog.text


def test_non_string_provider_content_returns_failure_without_leaking_payload(
    app_module: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    generated_block = "GENERATED_BLOCK_PRIVATE_42"
    complete = Mock(
        return_value=SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=[{"type": "text", "text": generated_block}])
                )
            ]
        )
    )
    monkeypatch.setattr(
        app_module,
        "get_openrouter_client",
        lambda: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=complete))),
    )
    model_id = next(iter(app_module.MODEL_PARAMETERS))
    with caplog.at_level(logging.ERROR):
        result = app_module.invoke_model("Source", model_id)

    assert result == (False, "Model response could not be created.")
    assert len(caplog.records) == 1
    record = caplog.records[0]
    assert f"model_id={model_id}" in record.getMessage()
    assert "content_type=list" in record.getMessage()
    assert record.exc_info is None
    assert generated_block not in caplog.text


@pytest.fixture
def result() -> app_core.ResultState:
    return app_core.ResultState(
        source_text="Source",
        response="Result",
        analysis=False,
        simplification=True,
        one_click=False,
        model_choice="A",
        model_names=("A", "B"),
        time_processed=1.23456,
        score_source=-1.6,
    )


@pytest.mark.parametrize("mode", ["simplification", "analysis", "one_click"])
def test_download_contains_original_output_and_mode_metadata(
    app_module: ModuleType,
    result: app_core.ResultState,
    mode: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = replace(
        result,
        analysis=mode == "analysis",
        one_click=mode == "one_click",
        simplification=mode == "simplification",
    )
    clock = Mock()
    clock.now.return_value = datetime(2026, 1, 2, 3, 4, 5)
    monkeypatch.setattr(app_module, "datetime", clock)
    monkeypatch.setattr(app_module, "DATETIME_FORMAT", "%d.%m.%Y %H:%M")
    monkeypatch.setattr(app_module, "ANALYSIS_FILENAME", "offline-analysis.docx")
    monkeypatch.setattr(app_module, "DEFAULT_OUTPUT_FILENAME", "offline-rewrite.docx")
    app_module.render_result(result)
    kwargs = app_module.st.download_button.call_args.kwargs
    assert (
        kwargs["mime"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    assert kwargs["file_name"] == (
        "offline-analysis.docx" if mode == "analysis" else "offline-rewrite.docx"
    )
    assert (
        kwargs["label"]
        == {
            "analysis": "Analyse herunterladen",
            "one_click": "Vereinfachte Texte herunterladen",
            "simplification": "Vereinfachten Text herunterladen",
        }[mode]
    )
    document = Document(io.BytesIO(kwargs["data"]))
    heading = {
        "analysis": "Analyse von Sprachmodell A",
        "one_click": "Vereinfachte Texte von Sprachmodellen",
        "simplification": "Vereinfachter Text von Sprachmodell",
    }[mode]
    assert [p.text for p in document.paragraphs] == [
        "Ausgangstext",
        "\nSource",
        heading,
        "Result",
    ]
    footer = document.sections[0].footer.paragraphs[0].text
    models = "A, B" if mode == "one_click" else "A"
    assert "Erstellt am 02.01.2026 03:04" in footer
    assert f"Sprachmodell(e): {models}" in footer.splitlines()
    assert "Verarbeitungszeit: 1.2 Sekunden" in footer


def test_log_event_writes_only_metadata_to_configured_logger(
    app_module: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    destination = tmp_path / "events.log"
    logger = app_core.configure_event_logger(
        {"enabled": True, "filename": destination.name}, base_dir=tmp_path
    )
    monkeypatch.setattr(app_module, "EVENT_LOGGER", logger)
    clock = Mock()
    clock.now.return_value = datetime(2026, 1, 2, 3, 4, 5)
    monkeypatch.setattr(app_core, "datetime", clock)
    monkeypatch.setattr(app_module, "DATETIME_FORMAT", "%d.%m.%Y %H:%M")
    app_module.log_event(
        "private source",
        "private response",
        False,
        True,
        False,
        True,
        "A",
        1.23456,
        False,
    )
    for handler in logger.handlers:
        handler.flush()
    entry = json.loads(destination.read_text(encoding="utf-8"))
    assert entry["event"] == {
        "timestamp": "02.01.2026 03:04",
        "input_chars": 14,
        "response_chars": 16,
        "do_analysis": False,
        "do_simplification": True,
        "do_one_click": False,
        "leichte_sprache": True,
        "model_choice": "A",
        "time_processed_seconds": 1.235,
        "success": False,
    }
    assert entry["logger"] == "simply_simplify_language.events"
    assert entry["module"]
    assert entry["timestamp"]
    assert "private" not in destination.read_text(encoding="utf-8")


def test_one_click_starts_every_model_before_waiting_for_results(
    app_module: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A default executor caps its pool at 32. A larger configured model set must
    # still fan out in parallel rather than queue requests behind slow providers.
    models = {f"Model {index}": f"offline/{index}" for index in range(33)}
    monkeypatch.setattr(app_module, "MODEL_IDS", models)
    monkeypatch.setattr(app_module, "get_cefr", lambda score: "B1")
    started: set[str] = set()
    lock, all_started, release = Lock(), Event(), Event()

    def complete(text: str, model: str) -> tuple[bool, str]:
        assert text == "Source"
        with lock:
            started.add(model)
            if len(started) == len(models):
                all_started.set()
        if not release.wait(5):
            raise TimeoutError("Test did not release model calls")
        return True, "Result"

    monkeypatch.setattr(app_module, "invoke_model", complete)
    with ThreadPoolExecutor(max_workers=1) as caller:
        result = caller.submit(app_module.get_one_click_results)
        try:
            assert all_started.wait(2), "A configured model was queued behind another request"
        finally:
            release.set()
        success, output = result.result(timeout=5)
    assert success is True
    assert output.count("Ergebnis von Model ") == len(models)
