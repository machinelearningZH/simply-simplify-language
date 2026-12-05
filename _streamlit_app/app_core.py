import json
import logging
import re
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from threading import Lock, Thread
from typing import Any, TypedDict, overload

import yaml

if __package__:
    from . import utils_prompts
else:  # Streamlit puts the app directory on sys.path.
    import utils_prompts

APP_DIR = Path(__file__).resolve().parent
REPO_ROOT = APP_DIR.parent
UnderstandabilityFunctions = tuple[
    Callable[[str], float | None], Callable[[float | None], str | None]
]
_understandability_future: Future[UnderstandabilityFunctions] | None = None
_understandability_lock = Lock()


def _import_understandability_functions() -> UnderstandabilityFunctions:
    from zix.understandability import get_cefr, get_zix

    return get_zix, get_cefr


def _complete_understandability_load(
    future: Future[UnderstandabilityFunctions],
) -> None:
    try:
        future.set_result(_import_understandability_functions())
    except Exception as error:  # noqa: BLE001 — forward any import error to awaiting callers
        future.set_exception(error)


def start_understandability_loading() -> Future[UnderstandabilityFunctions]:
    """Start one shared background load of the expensive ZIX stack."""
    global _understandability_future

    with _understandability_lock:
        if _understandability_future is None:
            _understandability_future = Future()
            Thread(
                target=_complete_understandability_load,
                args=(_understandability_future,),
                name="zix-loader",
                daemon=True,
            ).start()
        return _understandability_future


def load_understandability_functions() -> UnderstandabilityFunctions:
    """Return the shared ZIX functions, waiting for background loading if needed."""
    return start_understandability_loading().result()


def get_zix(text: str) -> float | None:
    """Calculate understandability without slowing down initial app rendering."""
    score_fn, _ = load_understandability_functions()
    return score_fn(text)


@overload
def get_cefr(score: float) -> str: ...


@overload
def get_cefr(score: None) -> None: ...


def get_cefr(score: float | None) -> str | None:
    """Map a ZIX score to CEFR using the lazily loaded ZIX package."""
    _, cefr_fn = load_understandability_functions()
    return cefr_fn(score)


@dataclass(frozen=True, slots=True)
class ScoreClassification:
    label: str
    color: str


@dataclass(frozen=True, slots=True)
class ResultState:
    source_text: str
    response: str
    analysis: bool
    simplification: bool
    one_click: bool
    model_choice: str
    model_names: tuple[str, ...]
    time_processed: float
    score_source: float


def result_models_used(result: ResultState) -> str:
    if result.one_click:
        return ", ".join(result.model_names)
    return result.model_choice


def app_path(*parts: str) -> Path:
    """Resolve a path relative to the Streamlit app directory."""
    return APP_DIR.joinpath(*parts)


def repo_path(*parts: str) -> Path:
    """Resolve a path relative to the repository root."""
    return REPO_ROOT.joinpath(*parts)


def load_yaml_config(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as file:
        return yaml.safe_load(file)


class TemperatureRequestParameters(TypedDict, total=False):
    temperature: float


class ModelRequestParameters(TypedDict):
    extra_body: dict[str, object]


def build_model_registry(
    models: object,
) -> tuple[dict[str, str], dict[str, ModelRequestParameters]]:
    """Validate configured models and return unique name->id and id->request-parameter maps.

    Raises:
        ValueError: If models are missing, malformed, or contain duplicate names or IDs.
    """
    if not isinstance(models, list) or not models:
        raise ValueError("config.models must be a non-empty list")

    model_ids: dict[str, str] = {}
    model_parameters: dict[str, ModelRequestParameters] = {}
    seen_ids: set[str] = set()

    for entry in models:
        if not isinstance(entry, dict):
            raise TypeError("Each model entry in config.models must be a mapping")
        name = entry.get("name")
        model_id = entry.get("id")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Each model must have a non-empty string 'name'")
        if not isinstance(model_id, str) or not model_id.strip():
            raise ValueError("Each model must have a non-empty string 'id'")
        if name in model_ids:
            raise ValueError(f"Duplicate model name in config.yaml: {name!r}")
        if model_id in seen_ids:
            raise ValueError(f"Duplicate model id in config.yaml: {model_id!r}")

        model_ids[name] = model_id
        seen_ids.add(model_id)
        model_parameters[model_id] = model_request_parameters(entry)

    return model_ids, model_parameters


def safe_provider_error_summary(model_id: str, error: BaseException) -> str:
    """Build a log-safe error summary without raw provider payloads or user text."""
    status = getattr(error, "status_code", None)
    if status is None:
        status = getattr(getattr(error, "response", None), "status_code", None)
    status_part = (
        f" status_code={status}" if isinstance(status, int) and not isinstance(status, bool) else ""
    )
    return (
        f"Model invocation failed for model_id={model_id} "
        f"error_type={type(error).__name__}{status_part}"
    )


def load_project_info(path: Path | None = None) -> str:
    project_info_path = path or app_path("utils_expander.md")
    return project_info_path.read_text(encoding="utf-8")


def temperature_request_parameters(temperature: object) -> TemperatureRequestParameters:
    """Build an optional temperature override for a model request."""
    if temperature == "default":
        return {}
    if isinstance(temperature, float):
        return {"temperature": temperature}
    raise ValueError("api.temperature must be 'default' or a float")


def model_request_parameters(model: dict[str, object]) -> ModelRequestParameters:
    """Build OpenRouter overrides from per-model configuration.

    Raises:
        ValueError: If reasoning effort or the provider slug is invalid.
    """
    effort = model.get("reasoning_effort", "default")
    if not isinstance(effort, str) or effort not in {
        "default",
        "none",
        "minimal",
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
    }:
        raise ValueError("model.reasoning_effort must be a supported effort or 'default'")
    provider = model.get("subprovider", "default")
    providers = (
        [] if provider == "default" else ([provider] if isinstance(provider, str) else provider)
    )
    if not isinstance(providers, list) or (provider != "default" and not providers):
        raise ValueError("model.subprovider must be 'default', a slug, or a non-empty list")
    for slug in providers:
        if (
            not isinstance(slug, str)
            or slug == "default"
            or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*(?:/[a-z0-9][a-z0-9_-]*)*", slug)
        ):
            raise ValueError("model.subprovider must contain valid provider slugs")
    routing: dict[str, object] = {"sort": "price"}
    body: dict[str, object] = {"provider": routing}
    if effort != "default":
        body["reasoning"] = {"effort": effort}
    if providers:
        routing.update(only=providers, allow_fallbacks=True, require_parameters=True)
    elif effort != "default":
        routing["require_parameters"] = True
    return {"extra_body": body}


def classify_understandability(
    score: float,
    *,
    limit_hard: float,
    limit_medium: float,
) -> ScoreClassification:
    if limit_medium >= limit_hard:
        raise ValueError("limit_medium must be lower than limit_hard")

    if score < limit_medium:
        return ScoreClassification("schwer verständlich", "red")
    if score < limit_hard:
        return ScoreClassification("nur mässig verständlich", "orange")
    return ScoreClassification("gut verständlich", "green")


def format_understandability_message(
    subject: str,
    rounded_score: int,
    cefr: str,
    classification: ScoreClassification,
) -> str:
    return (
        f"Dein {subject} ist **:{classification.color}[{classification.label}]**. "
        f"({rounded_score} auf einer Skala von -10 bis 10). "
        f"Das entspricht etwa dem **:{classification.color}[Sprachniveau {cefr}]**."
    )


def extract_tagged_response(response: str, tag: str) -> str:
    result = re.findall(rf"<{re.escape(tag)}>(.*?)</{re.escape(tag)}>", response, re.DOTALL)
    extracted = "\n".join(result).strip()
    if not result:
        raise ValueError(f"Model response did not contain expected <{tag}> tags")
    if extracted == "":
        raise ValueError(f"Model response contained empty <{tag}> tags")
    return extracted


def create_prompt(
    text: str,
    *,
    analysis: bool,
    leichte_sprache: bool,
    condense_text: bool,
) -> tuple[str, str]:
    """Create the user prompt and system message according to the app settings."""
    if leichte_sprache:
        rules = utils_prompts.RULES_LS
        system = utils_prompts.SYSTEM_MESSAGE_LS
        analysis_template = utils_prompts.TEMPLATE_ANALYSIS_LS
        rewrite_template = utils_prompts.TEMPLATE_LS
    else:
        rules = utils_prompts.RULES_ES
        system = utils_prompts.SYSTEM_MESSAGE_ES
        analysis_template = utils_prompts.TEMPLATE_ANALYSIS_ES
        rewrite_template = utils_prompts.TEMPLATE_ES

    if analysis:
        return analysis_template.format(rules=rules, prompt=text), system

    completeness = (
        utils_prompts.REWRITE_CONDENSED
        if leichte_sprache and condense_text
        else utils_prompts.REWRITE_COMPLETE
    )
    return rewrite_template.format(rules=rules, completeness=completeness, prompt=text), system


def strip_markdown(text: str) -> str:
    """Strip markdown headers and bold/italic markers from text."""
    # Remove header markers only at line start, so "C# Kurs" or "Raum # 3" survive.
    # Like Markdown, an opening marker needs a following space or the line end ("#Zürich"
    # stays), and closing hashes of any count need a preceding space ("# C#" stays).
    text = re.sub(
        r"^[ \t]*#+(?:[ \t]+|(?=\r?$))(.*?)[ \t]*(?:(?<=[ \t])#+[ \t]*)?(?=\r?$)",
        r"\1",
        text,
        flags=re.MULTILINE,
    )
    # Remove bold and italic markers only where they wrap text, so literal
    # characters in e-mail addresses, URLs, and gendered forms (Bürger*innen) survive.
    # Like Markdown, emphasis may span a line break but not a blank line (new paragraph),
    # so markers split across paragraphs are left as they are.
    inner = r"((?:[^\n]|\n(?!\s*\n))+?)"
    text = re.sub(rf"(\*\*|__)(?=\S){inner}(?<=\S)\1", r"\2", text)
    text = re.sub(rf"(?<![\w*])([*_])(?=\S){inner}(?<=\S)\1(?![\w*])", r"\2", text)
    return text


def rounded_score(score: float) -> int:
    return int(round(score, 0))


def format_one_click_results(
    responses: dict[str, tuple[bool, str]],
    *,
    score_fn: Callable[[str], float | None],
    cefr_fn: Callable[[float], str],
) -> tuple[bool, str]:
    response_texts = []
    failed_models = []

    for name, (success, response) in responses.items():
        if success and response.strip():
            score = score_fn(response)
            if score is None:
                rating = "Verständlichkeit: nicht verfügbar"
            else:
                rating = f"Verständlichkeit: {rounded_score(score)}, Niveau etwa {cefr_fn(score)}"
            response_texts.append(f"\n----- Ergebnis von {name} ({rating}) -----\n\n{response}")
        else:
            failed_models.append(name)

    has_results = bool(response_texts)
    if failed_models:
        response_texts.append(
            "\n----- Fehlgeschlagen: "
            f"{', '.join(failed_models)} -----\n\n"
            "Für diese Modelle konnte kein Ergebnis erstellt werden."
        )

    return has_results, "\n\n\n".join(response_texts) or "Es ist ein Fehler aufgetreten."


def build_log_payload(
    *,
    text: str,
    response: str,
    do_analysis: bool,
    do_simplification: bool,
    do_one_click: bool,
    leichte_sprache: bool,
    model_choice: str,
    time_processed: float,
    success: bool,
    datetime_format: str,
) -> dict[str, object]:
    return {
        "timestamp": datetime.now().strftime(datetime_format),
        "input_chars": len(text),
        "response_chars": len(response),
        "do_analysis": do_analysis,
        "do_simplification": do_simplification,
        "do_one_click": do_one_click,
        "leichte_sprache": leichte_sprache,
        "model_choice": model_choice,
        "time_processed_seconds": round(time_processed, 3),
        "success": success,
    }


class JSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "timestamp": self.formatTime(record, self.datefmt),
        }
        if hasattr(record, "event"):
            payload["event"] = record.event
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_event_logger(
    logging_config: dict[str, Any], *, base_dir: Path = APP_DIR
) -> logging.Logger:
    logger = logging.getLogger("simply_simplify_language.events")

    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    if not logging_config.get("enabled", False):
        logger.disabled = True
        return logger

    logger.disabled = False
    logger.setLevel(logging_config.get("level", "INFO"))
    logger.propagate = False

    log_path = Path(logging_config.get("filename", "app.log"))
    if not log_path.is_absolute():
        log_path = base_dir / log_path

    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(JSONFormatter())
    logger.addHandler(handler)
    return logger


def write_event_log(logger: logging.Logger, payload: dict[str, object]) -> None:
    logger.info("model_request", extra={"event": payload})
