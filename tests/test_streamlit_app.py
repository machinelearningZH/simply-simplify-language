"""Offline workflows through Streamlit's normal entry point."""

import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import streamlit as st
import yaml
from streamlit.testing.v1 import AppTest

from _streamlit_app import app_core

MODELS = (
    {"name": "Erstes Modell", "id": "offline/first"},
    {
        "name": "Zweites Modell",
        "id": "offline/second",
        "subprovider": ["offline/flex", "offline"],
        "reasoning_effort": "low",
    },
    {"name": "Drittes Modell", "id": "offline/third"},
)
SOURCE = "Der Ausgangstext."
REWRITE = "Grüsse aus Zürich."
REWRITE_LABEL = "Dein vereinfachter Text"


@dataclass(frozen=True, slots=True)
class OfflineApp:
    ui: AppTest
    connect: Mock
    complete: Mock


def reply(content: str) -> SimpleNamespace:
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def click(ui: AppTest, label: str) -> None:
    next(button for button in ui.button if button.label == label).click().run()
    assert not ui.exception


def submit(ui: AppTest, action: str, text: str = SOURCE) -> None:
    ui.text_area(key="key_textinput").input(text)
    click(ui, action)


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[OfflineApp]:
    config = app_core.load_yaml_config(app_core.repo_path("config.yaml"))
    config["models"] = list(MODELS)
    config["api"].update(
        base_url="https://offline.example/api/v1",
        timeout_seconds=7,
        max_retries=0,
        max_tokens=321,
        temperature="default",
    )
    config["logging"] = {"enabled": False}
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    monkeypatch.setattr(app_core, "REPO_ROOT", tmp_path)
    monkeypatch.syspath_prepend(str(app_core.APP_DIR))
    monkeypatch.setitem(sys.modules, "app_core", app_core)
    monkeypatch.setenv("OPENROUTER_API_KEY", "offline-test-key")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *args, **kwargs: None)

    complete = Mock(return_value=reply("<einfachesprache>**Grüße** aus Zürich.</einfachesprache>"))
    connect = Mock(
        return_value=SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=complete))
        )
    )
    monkeypatch.setattr("openai.OpenAI", connect)
    monkeypatch.setattr(app_core, "start_understandability_loading", lambda: None)
    monkeypatch.setattr(app_core, "get_zix", lambda text: {SOURCE: -1.6, REWRITE: 1.4}[text])
    monkeypatch.setattr(app_core, "get_cefr", lambda score: {-1.6: "B2", 1.4: "B1"}[score])
    ui = AppTest.from_file(str(app_core.app_path("sprache-vereinfachen.py")))
    try:
        yield OfflineApp(ui, connect, complete)
    finally:
        # Streamlit's resource cache can otherwise share the fake client and temporary config.
        st.cache_resource.clear()


def test_simplification_uses_the_client_on_submit_and_preserves_result_on_rerun(
    app: OfflineApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    ui = app.ui
    edited_text = "Geänderter Ausgangstext."
    updated_result = "Ein neuer Entwurf."
    scores = {SOURCE: -1.6, REWRITE: 1.4, edited_text: -2.7, updated_result: 2.4}
    score = Mock(side_effect=scores.__getitem__)
    monkeypatch.setattr(app_core, "get_zix", score)
    monkeypatch.setattr(
        app_core, "get_cefr", {-1.6: "B2", -2.7: "C1", 1.4: "B1", 2.4: "A2"}.__getitem__
    )
    ui.run()
    assert not ui.exception
    app.connect.assert_not_called()

    submit(ui, "Vereinfachen")

    app.connect.assert_called_once_with(
        base_url="https://offline.example/api/v1",
        api_key="offline-test-key",
        timeout=7,
        max_retries=0,
    )
    app.complete.assert_called_once()
    request = app.complete.call_args.kwargs
    assert request["model"] == "offline/first"
    assert request["extra_body"] == {"provider": {"sort": "price"}}
    assert "temperature" not in request
    assert request["max_tokens"] == 321
    assert request["messages"][1]["content"].endswith(SOURCE)
    assert ui.text_area[1].label == REWRITE_LABEL
    assert ui.text_area[1].value == REWRITE
    assert (ui.metric[0].value, ui.metric[0].delta) == ("1", "3")
    assert any("Sprachniveau B1" in element.value for element in ui.markdown)
    assert ui.get("download_button")
    assert [entry.args[0] for entry in score.call_args_list] == [SOURCE, REWRITE]

    ui.radio[0].set_value("Zweites Modell").run()
    ui.text_area(key="key_textinput").input(edited_text).run()
    assert not ui.exception
    assert ui.text_area[1].value == REWRITE
    assert (ui.metric[0].value, ui.metric[0].delta) == ("1", "3")
    assert ui.get("download_button")
    app.complete.assert_called_once()
    assert [entry.args[0] for entry in score.call_args_list] == [SOURCE, REWRITE]

    app.complete.return_value = reply(f"<einfachesprache>{updated_result}</einfachesprache>")
    click(ui, "Vereinfachen")
    assert app.complete.call_args.kwargs["model"] == "offline/second"
    assert app.complete.call_args.kwargs["messages"][1]["content"].endswith(edited_text)
    assert ui.text_area[1].value == updated_result
    assert (ui.metric[0].value, ui.metric[0].delta) == ("2", "5")
    assert any("Sprachniveau A2" in item.value for item in ui.markdown)
    assert [entry.args[0] for entry in score.call_args_list] == [
        SOURCE,
        REWRITE,
        edited_text,
        updated_result,
    ]


def test_analysis_uses_selected_model_and_language_after_settings_rerun(app: OfflineApp) -> None:
    ui = app.ui
    app.complete.return_value = reply("<leichtesprache>Eine Analyse.</leichtesprache>")
    ui.run()
    ui.radio[0].set_value("Zweites Modell").run()
    ui.toggle[0].set_value(True).run()
    assert ui.radio[0].value == "Zweites Modell"
    app.connect.assert_not_called()

    submit(ui, "Analysieren")

    request = app.complete.call_args.kwargs
    assert request["model"] == "offline/second"
    assert request["extra_body"] == {
        "reasoning": {"effort": "low"},
        "provider": {
            "only": ["offline/flex", "offline"],
            "sort": "price",
            "allow_fallbacks": True,
            "require_parameters": True,
        },
    }
    system, user = request["messages"]
    assert "<leichtesprache>" in system["content"]
    assert "Satz für Satz" in user["content"]
    assert "lass den Rest weg" not in user["content"]
    assert ui.text_area[1].label == "Deine Analyse"
    assert ui.text_area[1].value == "Eine Analyse."
    assert ui.metric[0].value == "-2"
    assert ui.get("download_button")
    app.complete.assert_called_once()


def test_leichte_sprache_rewrite_honors_condensation_toggle(app: OfflineApp) -> None:
    ui = app.ui.run()
    ui.toggle[0].set_value(True).run()
    app.complete.return_value = reply(f"<leichtesprache>{REWRITE}</leichtesprache>")

    submit(ui, "Vereinfachen")

    condensed = app.complete.call_args.kwargs["messages"][1]["content"]
    assert "lass den Rest weg" in condensed
    assert "ALLE Informationen" not in condensed
    assert ui.text_area[1].value == REWRITE

    ui.toggle[1].set_value(False).run()
    click(ui, "Vereinfachen")

    complete = app.complete.call_args.kwargs["messages"][1]["content"]
    assert "ALLE Informationen" in complete
    assert "lass den Rest weg" not in complete
    assert ui.text_area[1].value == REWRITE
    assert app.complete.call_count == 2


def test_simplification_keeps_unscorable_output_and_offers_download(
    app: OfflineApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    app.complete.return_value = reply("<einfachesprache>12345</einfachesprache>")
    monkeypatch.setattr(app_core, "get_zix", lambda text: {SOURCE: -1.6, "12345": None}[text])
    ui = app.ui.run()

    submit(ui, "Vereinfachen")

    assert not ui.error
    assert ui.text_area[1].value == "12345"
    assert any("keine Verständlichkeitsbewertung verfügbar" in item.value for item in ui.info)
    assert ui.metric[0].value == "—"
    assert ui.get("download_button")


@pytest.mark.parametrize("action", ["Vereinfachen", "Analysieren", "🚀 One-Klick"])
@pytest.mark.parametrize(
    ("text", "error"),
    [(" \t\n", "Bitte gib einen Text ein."), ("12345", "Bitte gib einen Text mit Wörtern ein.")],
)
def test_invalid_input_prevents_provider_access(
    app: OfflineApp, monkeypatch: pytest.MonkeyPatch, action: str, text: str, error: str
) -> None:
    score = Mock(side_effect={"12345": None}.__getitem__)
    monkeypatch.setattr(app_core, "get_zix", score)
    ui = app.ui.run()

    submit(ui, action, text)

    assert any(error in item.value for item in ui.error)
    assert not ui.text_area[1].value
    assert not ui.get("download_button")
    app.connect.assert_not_called()
    if text.strip():
        score.assert_called_once_with(text)
    else:
        score.assert_not_called()


def test_invalid_reply_shows_error_and_allows_retry(app: OfflineApp) -> None:
    ui = app.ui.run()
    good_reply = app.complete.return_value
    app.complete.return_value = reply("<leichtesprache>Falsche Sprache.</leichtesprache>")

    submit(ui, "Vereinfachen")

    assert any("Fehler bei der Abfrage" in error.value for error in ui.error)
    assert not ui.text_area[1].value
    assert not ui.get("download_button")

    app.complete.return_value = good_reply
    click(ui, "Vereinfachen")
    assert not ui.error
    assert ui.text_area[1].value == REWRITE
    assert app.complete.call_count == 2


def test_one_click_keeps_successful_drafts_when_a_provider_fails(
    app: OfflineApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    def complete(*, model: str, **request: object) -> SimpleNamespace:
        if model == "offline/third":
            raise TimeoutError("offline provider details")
        draft = {"offline/first": "Erster Entwurf.", "offline/second": "Zweiter Entwurf."}[model]
        return reply(f"<einfachesprache>{draft}</einfachesprache>")

    app.complete.side_effect = complete
    scores = {SOURCE: -1.6, "Erster Entwurf.": 0.0, "Zweiter Entwurf.": 1.6}
    monkeypatch.setattr(app_core, "get_zix", scores.__getitem__)
    monkeypatch.setattr(app_core, "get_cefr", {-1.6: "B2", 0.0: "B1", 1.6: "B1"}.__getitem__)
    ui = app.ui.run()

    submit(ui, "🚀 One-Klick")

    assert sorted(call.kwargs["model"] for call in app.complete.call_args_list) == [
        "offline/first",
        "offline/second",
        "offline/third",
    ]
    assert all(
        call.kwargs["messages"][1]["content"].endswith(SOURCE)
        for call in app.complete.call_args_list
    )
    output = ui.text_area[1].value
    assert output is not None
    assert "Erstes Modell (Verständlichkeit: 0, Niveau etwa B1) -----\n\nErster Entwurf." in output
    assert (
        "Zweites Modell (Verständlichkeit: 2, Niveau etwa B1) -----\n\nZweiter Entwurf." in output
    )
    assert "Fehlgeschlagen: Drittes Modell" in output
    assert "offline provider details" not in output
    assert ui.metric[0].value == "-2"
    assert ui.get("download_button")
    assert not ui.error


def test_one_click_without_success_shows_error_without_download(app: OfflineApp) -> None:
    app.complete.return_value = reply("<einfachesprache>   </einfachesprache>")
    ui = app.ui.run()

    submit(ui, "🚀 One-Klick")

    assert len(app.complete.call_args_list) == len(MODELS)
    assert any("Fehler bei der Abfrage" in error.value for error in ui.error)
    assert not ui.text_area[1].value
    assert not ui.get("download_button")


def test_sample_button_replaces_input_without_requesting_a_model(app: OfflineApp) -> None:
    ui = app.ui.run()
    ui.text_area(key="key_textinput").input(SOURCE).run()

    click(ui, "Beispiel einfügen")

    assert ui.text_area(key="key_textinput").value not in ("", None, SOURCE)
    app.connect.assert_not_called()


def test_missing_api_key_shows_setup_error_without_creating_client(
    app: OfflineApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY")
    ui = app.ui.run()

    assert not ui.exception
    assert any("OPENROUTER_API_KEY fehlt" in error.value for error in ui.error)
    app.connect.assert_not_called()
