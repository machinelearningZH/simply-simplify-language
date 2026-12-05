# ---------------------------------------------------------------
# Imports

import io
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import TYPE_CHECKING, Any, TypedDict

import streamlit as st
from app_core import (
    APP_DIR,
    ResultState,
    app_path,
    build_log_payload,
    build_model_registry,
    classify_understandability,
    configure_event_logger,
    create_prompt,
    extract_tagged_response,
    format_one_click_results,
    format_understandability_message,
    get_cefr,
    get_zix,
    load_project_info,
    load_yaml_config,
    repo_path,
    result_models_used,
    rounded_score,
    safe_provider_error_summary,
    start_understandability_loading,
    strip_markdown,
    temperature_request_parameters,
    write_event_log,
)
from dotenv import load_dotenv
from utils_prompts import SAMPLE_TEXT

if TYPE_CHECKING:
    from openai import OpenAI


class ResultArtifacts(TypedDict):
    result: ResultState
    score_target: float | None
    cefr_target: str | None
    docx_bytes: bytes


st.set_page_config(layout="wide")

# ---------------------------------------------------------------
# Constants

load_dotenv(app_path(".env"))

logger = logging.getLogger(__name__)

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")


@st.cache_resource
def load_config() -> dict[str, Any]:
    """Load configuration from YAML file."""
    return load_yaml_config(repo_path("config.yaml"))


# Load configuration
config = load_config()

# Create model dictionaries from config
MODEL_IDS, MODEL_PARAMETERS = build_model_registry(config["models"])
MODEL_NAMES = list(MODEL_IDS.keys())

# Get configuration values from config
TEMPERATURE = config["api"]["temperature"]
MAX_TOKENS = config["api"]["max_tokens"]
API_BASE_URL = config["api"]["base_url"]
API_TIMEOUT_SECONDS = config["api"]["timeout_seconds"]
API_MAX_RETRIES = config["api"]["max_retries"]
TEXT_AREA_HEIGHT = config["ui"]["text_area_height"]
MAX_CHARS_INPUT = config["ui"]["max_chars_input"]
USER_WARNING = f"<sub>{config['ui']['user_warning']}</sub>"

# Document formatting constants
FONT_WORDDOC = config["document"]["font_name"]
FONT_SIZE_HEADING = config["document"]["font_size_heading"]
FONT_SIZE_PARAGRAPH = config["document"]["font_size_paragraph"]
FONT_SIZE_FOOTER = config["document"]["font_size_footer"]
DEFAULT_OUTPUT_FILENAME = config["document"]["default_output_filename"]
ANALYSIS_FILENAME = config["document"]["analysis_filename"]
PAGE_WIDTH_INCHES = config["document"]["page_width_inches"]
PAGE_HEIGHT_INCHES = config["document"]["page_height_inches"]
DOWNLOAD_MIME_TYPE = config["document"]["download_mime_type"]

# Understandability limits
LIMIT_HARD = config["understandability"]["limit_hard"]
LIMIT_MEDIUM = config["understandability"]["limit_medium"]
METRIC_LABEL = config["understandability"]["metric_label"]
METRIC_HELP = config["understandability"]["metric_help"]

DATETIME_FORMAT = config["app"]["datetime_format"]
EVENT_LOGGER = configure_event_logger(config["logging"], base_dir=APP_DIR)

# ---------------------------------------------------------------
# Functions


@st.cache_resource
def get_project_info() -> str:
    """Get markdown for project information that is shown in the expander section at the top of the app."""
    return load_project_info()


def create_project_info(project_info: str) -> None:
    """Create expander for project info. Add the image in the middle of the content."""
    with st.expander("Detaillierte Informationen zum Projekt"):
        parts = project_info.split("ADD_IMAGE_HERE")
        st.markdown(parts[0], unsafe_allow_html=True)
        st.image(str(app_path("zix_scores.jpg")), width="content")
        st.markdown(parts[1], unsafe_allow_html=True)


def get_result_from_response(response: str) -> str:
    """Extract text between tags from response."""
    tag = "leichtesprache" if leichte_sprache else "einfachesprache"
    return extract_tagged_response(response, tag)


@st.cache_resource
def get_openrouter_client() -> "OpenAI":
    """Create the API client only when the user submits a model request."""
    if not OPENROUTER_API_KEY:
        raise ValueError("OPENROUTER_API_KEY is not set")

    from openai import OpenAI

    return OpenAI(
        base_url=API_BASE_URL,
        api_key=OPENROUTER_API_KEY,
        timeout=API_TIMEOUT_SECONDS,
        max_retries=API_MAX_RETRIES,
    )


def invoke_model(
    text: str,
    model_id: str,
    analysis: bool = False,
) -> tuple[bool, str]:
    """Invoke any model through OpenRouter."""
    openrouter_client = get_openrouter_client()
    final_prompt, system = create_prompt(
        text,
        analysis=analysis,
        leichte_sprache=leichte_sprache,
        condense_text=condense_text,
    )

    try:
        message = openrouter_client.chat.completions.create(
            model=model_id,
            **MODEL_PARAMETERS[model_id],
            **temperature_request_parameters(TEMPERATURE),
            max_tokens=MAX_TOKENS,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": final_prompt},
            ],
        )
        content = message.choices[0].message.content
    except Exception as error:  # noqa: BLE001 — catch all provider/SDK errors at UI boundary
        # Intentional logger.error (not .exception): avoid leaking provider/user text in traces.
        logger.error("%s", safe_provider_error_summary(model_id, error))  # noqa: TRY400
        return False, "Model response could not be created."

    if not isinstance(content, str):
        logger.error(
            "Model invocation returned non-text content for model_id=%s content_type=%s",
            model_id,
            type(content).__name__,
        )
        return False, "Model response could not be created."

    try:
        return True, strip_markdown(get_result_from_response(content))
    except ValueError as error:
        logger.error("%s", safe_provider_error_summary(model_id, error))  # noqa: TRY400
        return False, "Model response could not be created."


def enter_sample_text() -> None:
    """Enter sample text into the text input in the left column."""
    st.session_state.key_textinput = SAMPLE_TEXT


def get_one_click_results() -> tuple[bool, str]:
    with ThreadPoolExecutor(max_workers=len(MODEL_IDS)) as executor:
        futures = {
            name: executor.submit(
                invoke_model,
                st.session_state.key_textinput,
                model_id,
            )
            for name, model_id in MODEL_IDS.items()
        }

    # invoke_model never raises: it returns (False, message) on failure.
    responses = {name: future.result() for name, future in futures.items()}

    return format_one_click_results(responses, score_fn=get_zix, cefr_fn=get_cefr)


def build_download_document(result: ResultState) -> bytes:
    """Create a downloadable Word document in memory for the given result."""
    from docx import Document
    from docx.shared import Inches, Pt

    document = Document()

    h1 = document.add_heading("Ausgangstext")
    p1 = document.add_paragraph("\n" + result.source_text)

    if result.analysis:
        h2 = document.add_heading(f"Analyse von Sprachmodell {result.model_choice}")
    elif result.one_click:
        h2 = document.add_heading("Vereinfachte Texte von Sprachmodellen")
    else:
        h2 = document.add_heading("Vereinfachter Text von Sprachmodell")

    p2 = document.add_paragraph(result.response)

    timestamp = datetime.now().strftime(DATETIME_FORMAT)
    models_used = result_models_used(result)
    footer = document.sections[0].footer
    footer.paragraphs[
        0
    ].text = f"Erstellt am {timestamp} mit der Prototyp-App «Einfache Sprache», Amt für Statistik und Daten, Kanton Zürich.\nSprachmodell(e): {models_used}\nVerarbeitungszeit: {result.time_processed:.1f} Sekunden"

    # Set font for all paragraphs.
    for paragraph in document.paragraphs:
        for run in paragraph.runs:
            run.font.name = FONT_WORDDOC

    # Set font size for all headings.
    for paragraph in [h1, h2]:
        for run in paragraph.runs:
            run.font.size = Pt(FONT_SIZE_HEADING)

    # Set font size for all paragraphs.
    for paragraph in [p1, p2]:
        for run in paragraph.runs:
            run.font.size = Pt(FONT_SIZE_PARAGRAPH)

    # Set font and font size for footer.
    for run in footer.paragraphs[0].runs:
        run.font.name = FONT_WORDDOC
        run.font.size = Pt(FONT_SIZE_FOOTER)

    section = document.sections[0]
    section.page_width = Inches(PAGE_WIDTH_INCHES)
    section.page_height = Inches(PAGE_HEIGHT_INCHES)

    io_stream = io.BytesIO()
    document.save(io_stream)
    return io_stream.getvalue()


def create_download_link(result: ResultState, document_bytes: bytes) -> None:
    """Render a download button for the generated Word document."""
    file_name = DEFAULT_OUTPUT_FILENAME

    if result.one_click:
        caption = "Vereinfachte Texte herunterladen"
    else:
        caption = "Vereinfachten Text herunterladen"

    if result.analysis:
        file_name = ANALYSIS_FILENAME
        caption = "Analyse herunterladen"
    st.download_button(
        label=caption,
        data=document_bytes,
        file_name=file_name,
        mime=DOWNLOAD_MIME_TYPE,
    )


def log_event(
    text: str,
    response: str,
    do_analysis: bool,
    do_simplification: bool,
    do_one_click: bool,
    leichte_sprache: bool,
    model_choice: str,
    time_processed: float,
    success: bool,
) -> None:
    """Log event."""
    payload = build_log_payload(
        text=text,
        response=response,
        do_analysis=do_analysis,
        do_simplification=do_simplification,
        do_one_click=do_one_click,
        leichte_sprache=leichte_sprache,
        model_choice=model_choice,
        time_processed=time_processed,
        success=success,
        datetime_format=DATETIME_FORMAT,
    )
    write_event_log(EVENT_LOGGER, payload)


def get_cached_result_artifacts(result: ResultState) -> ResultArtifacts:
    """Cache derived target scores and DOCX bytes per ResultState instance."""
    cache: ResultArtifacts | None = (
        st.session_state.last_result_artifacts
        if "last_result_artifacts" in st.session_state
        else None
    )
    if cache is None or cache.get("result") is not result:
        score_target = get_zix(result.response) if result.simplification else None
        cefr_target = get_cefr(score_target) if score_target is not None else None
        cache = {
            "result": result,
            "score_target": score_target,
            "cefr_target": cefr_target,
            "docx_bytes": build_download_document(result),
        }
        st.session_state.last_result_artifacts = cache
    return cache


def render_result(result: ResultState) -> None:
    """Render the latest generated result from session state."""
    text = "Dein vereinfachter Text"
    if result.analysis:
        text = "Deine Analyse"

    artifacts = get_cached_result_artifacts(result)
    document_bytes = artifacts["docx_bytes"]

    with placeholder_result.container():
        st.text_area(
            text,
            height=TEXT_AREA_HEIGHT,
            value=result.response,
        )

        delta = None
        if result.simplification and not result.one_click:
            score_target = artifacts["score_target"]
            metric_value = None
            if score_target is None:
                st.info(
                    "Für den vereinfachten Text ist keine Verständlichkeitsbewertung verfügbar."
                )
            else:
                metric_value = rounded_score(score_target)
                delta = rounded_score(score_target - result.score_source)
                cefr_target = artifacts["cefr_target"] or ""
                target_classification = classify_understandability(
                    score_target,
                    limit_hard=LIMIT_HARD,
                    limit_medium=LIMIT_MEDIUM,
                )
                st.markdown(
                    format_understandability_message(
                        "vereinfachter Text",
                        metric_value,
                        cefr_target,
                        target_classification,
                    )
                )
        else:
            # One-Klick already includes each model's score in the result text.
            metric_value = rounded_score(result.score_source)

        with placeholder_analysis.container():
            st.metric(label=METRIC_LABEL, value=metric_value, delta=delta, help=METRIC_HELP)
            create_download_link(result, document_bytes)
            st.caption(f"Verarbeitet in {result.time_processed:.1f} Sekunden.")


# ---------------------------------------------------------------
# Main

if not OPENROUTER_API_KEY:
    st.error("OPENROUTER_API_KEY fehlt. Bitte hinterlege den API-Key in _streamlit_app/.env.")
    st.stop()

project_info = get_project_info()

# Persist text input across sessions in session state.
# Otherwise, the text input sometimes gets lost when the user clicks on a button.
if "key_textinput" not in st.session_state:
    st.session_state.key_textinput = ""

st.markdown("## 🙋‍♀️ Sprache einfach vereinfachen")
create_project_info(project_info)
st.caption(USER_WARNING, unsafe_allow_html=True)
st.markdown("---")

# Set up first row with all buttons and settings.
button_cols = st.columns([1, 1, 1, 2])
with button_cols[0]:
    st.button(
        "Beispiel einfügen",
        on_click=enter_sample_text,
        width="stretch",
        type="secondary",
        help="Fügt einen Beispieltext ein.",
    )
    do_analysis = st.button(
        "Analysieren",
        width="stretch",
        help="Analysiert deinen Ausgangstext Satz für Satz.",
    )
with button_cols[1]:
    do_simplification = st.button(
        "Vereinfachen",
        width="stretch",
        help="Vereinfacht deinen Ausgangstext.",
    )
    do_one_click = st.button(
        "🚀 One-Klick",
        width="stretch",
        help="Schickt deinen Ausgangstext gleichzeitig an alle Modelle.",
    )
with button_cols[2]:
    leichte_sprache = st.toggle(
        "Leichte Sprache",
        value=False,
        help="**Schalter aktiviert**: «Leichte Sprache». **Schalter nicht aktiviert**: «Einfache Sprache».",
    )
    condense_text = False
    if leichte_sprache:
        condense_text = st.toggle(
            "Text verdichten",
            value=True,
            help="**Schalter aktiviert**: Modell konzentriert sich auf essentielle Informationen und versucht, Unwichtiges wegzulassen. **Schalter nicht aktiviert**: Modell versucht, alle Informationen zu übernehmen.",
        )


@st.fragment
def render_model_selector() -> None:
    """Isolate model radio reruns from the full page so switching models is instant."""
    st.radio(
        label="Sprachmodell",
        options=MODEL_NAMES,
        index=0,
        horizontal=True,
        key="key_model_choice",
    )


with button_cols[3]:
    render_model_selector()

# Instantiate empty containers for the text areas.
cols = st.columns([2, 2, 1])

with cols[0]:
    source_text = st.container()
with cols[1]:
    placeholder_result = st.empty()
with cols[2]:
    placeholder_analysis = st.empty()

# Populate containers.
with source_text:
    st.text_area(
        "Ausgangstext, den du vereinfachen möchtest",
        value=None,
        height=TEXT_AREA_HEIGHT,
        max_chars=MAX_CHARS_INPUT,
        key="key_textinput",
    )
with placeholder_result:
    st.text_area(
        "Ergebnis",
        height=TEXT_AREA_HEIGHT,
    )
with placeholder_analysis:
    st.metric(
        label=METRIC_LABEL,
        value=None,
        delta=None,
        help=METRIC_HELP,
    )

# The static UI is now available, so warm the expensive language model while the
# user reads or enters text. A quick first click waits on this same shared load.
start_understandability_loading()


# Derive model_choice and model_id from session state.
model_choice = (
    st.session_state.key_model_choice if "key_model_choice" in st.session_state else MODEL_NAMES[0]
)
model_id = MODEL_IDS[model_choice]

# Start processing if one of the processing buttons is clicked.
if do_simplification or do_analysis or do_one_click:
    start_time = time.time()
    if not st.session_state.key_textinput.strip():
        st.error("Bitte gib einen Text ein.")
        st.stop()

    score_source = get_zix(st.session_state.key_textinput)
    if score_source is None:
        st.error(
            "Der Ausgangstext kann nicht bewertet werden. Bitte gib einen Text mit Wörtern ein."
        )
        st.stop()
    score_source_rounded = rounded_score(score_source)
    cefr_source = get_cefr(score_source)
    source_classification = classify_understandability(
        score_source,
        limit_hard=LIMIT_HARD,
        limit_medium=LIMIT_MEDIUM,
    )

    # Analyze source text and display results.
    with source_text:
        st.markdown(
            format_understandability_message(
                "Ausgangstext",
                score_source_rounded,
                cefr_source,
                source_classification,
            )
        )
        with placeholder_analysis.container():
            st.metric(
                label=METRIC_LABEL,
                value=score_source_rounded,
                delta=None,
                help=METRIC_HELP,
            )

        with placeholder_analysis.container():
            with st.spinner("Ich arbeite..."):
                # One-click simplification.
                if do_one_click:
                    success, response = get_one_click_results()
                # Regular text simplification or analysis
                else:
                    success, response = invoke_model(
                        st.session_state.key_textinput,
                        model_id=model_id,
                        analysis=do_analysis,
                    )

    if success is False:
        st.error(
            "Es ist ein Fehler bei der Abfrage der APIs aufgetreten. Bitte versuche es erneut. Alternativ überprüfe Code, API-Keys, Verfügbarkeit der Modelle und ggf. Internetverbindung."
        )
        time_processed = time.time() - start_time
        log_event(
            st.session_state.key_textinput,
            "Error from model call",
            do_analysis,
            do_simplification,
            do_one_click,
            leichte_sprache,
            model_choice,
            time_processed,
            success,
        )

        st.stop()

    # Often the models return the German letter «ß». Replace it with the Swiss «ss».
    response = response.replace("ß", "ss")
    time_processed = time.time() - start_time

    result = ResultState(
        source_text=st.session_state.key_textinput,
        response=response,
        analysis=do_analysis,
        simplification=do_simplification,
        one_click=do_one_click,
        model_choice=model_choice,
        model_names=tuple(MODEL_NAMES),
        time_processed=time_processed,
        score_source=score_source,
    )
    st.session_state.last_result = result
    render_result(result)

    log_event(
        st.session_state.key_textinput,
        response,
        do_analysis,
        do_simplification,
        do_one_click,
        leichte_sprache,
        model_choice,
        time_processed,
        success,
    )
    st.stop()

if "last_result" in st.session_state:
    render_result(st.session_state.last_result)
