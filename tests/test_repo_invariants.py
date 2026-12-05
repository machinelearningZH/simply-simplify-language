"""Executable repository, packaging, CI, and architecture invariants."""

import ast
import re
import tomllib
from pathlib import Path
from typing import Any

import yaml

from _streamlit_app.app_core import (
    build_model_registry,
    load_yaml_config,
    temperature_request_parameters,
)


def _find_repo_root() -> Path:
    """Resolve the repository root both normally and when mutmut runs inside mutants/."""
    here = Path(__file__).resolve().parent
    for candidate in (here, *here.parents):
        if (candidate / ".git").exists():
            return candidate
        if (candidate / "pyproject.toml").exists() and (candidate / "Dockerfile").exists():
            return candidate
    raise RuntimeError("Could not locate repository root")


REPO_ROOT = _find_repo_root()


def _load_pyproject() -> dict[str, Any]:
    return tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_python_versions_stay_aligned() -> None:
    ci = yaml.safe_load((REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    pre_commit = yaml.safe_load((REPO_ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8"))
    python_version = (REPO_ROOT / ".python-version").read_text(encoding="utf-8").strip()
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")

    quality_uv_step = next(
        step for step in ci["jobs"]["quality"]["steps"] if step.get("name") == "Set up uv"
    )
    compat_uv_step = next(
        step for step in ci["jobs"]["compatibility"]["steps"] if step.get("name") == "Set up uv"
    )

    quality_python = str(quality_uv_step["with"]["python-version"])
    compat_python = str(compat_uv_step["with"]["python-version"])
    pre_commit_python = str(pre_commit["default_language_version"]["python"]).removeprefix("python")

    assert quality_python == pre_commit_python
    assert compat_python == python_version

    dockerfile_python_versions = set(re.findall(r"^FROM\s+python:(\d+\.\d+)-", dockerfile, re.M))
    assert dockerfile_python_versions == {python_version}


def test_uv_exclude_newer_policy_is_preserved() -> None:
    pyproject = _load_pyproject()
    assert pyproject["tool"]["uv"]["exclude-newer"] == "7 days"


def test_de_core_news_sm_is_declared_for_offline_zix_runtime() -> None:
    pyproject = _load_pyproject()
    deps: list[str] = pyproject["project"]["dependencies"]
    assert any(dep.startswith("de-core-news-sm") for dep in deps)


def test_mutmut_never_copies_env_or_secret_files() -> None:
    pyproject = _load_pyproject()
    also_copy: list[str] = pyproject["tool"]["mutmut"].get("also_copy", [])
    forbidden = (".env", "secret", "credential", "token", "key")
    for entry in also_copy:
        lowered = entry.lower()
        assert not any(word in lowered for word in forbidden), (
            f"mutmut also_copy must not include secrets or .env files: {entry!r}"
        )


def test_github_actions_are_pinned_to_full_commit_shas_and_keep_security_gates() -> None:
    workflows_dir = REPO_ROOT / ".github/workflows"
    workflow_files = sorted(workflows_dir.glob("*.yml"))
    assert workflow_files

    sha_pin_pattern = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
    uses_values: list[str] = []
    all_text = ""

    for workflow_path in workflow_files:
        text = workflow_path.read_text(encoding="utf-8")
        all_text += text
        data = yaml.safe_load(text)
        for job in data.get("jobs", {}).values():
            for step in job.get("steps", []):
                uses = step.get("uses")
                if uses is not None:
                    uses_values.append(uses)
                    assert sha_pin_pattern.match(uses), (
                        f"{workflow_path.name}: action {uses!r} must be pinned to a 40-char SHA"
                    )

    assert uses_values
    assert any(uses.startswith("aquasecurity/trivy-action@") for uses in uses_values)
    assert "gitleaks-history" in all_text

    ci = yaml.safe_load((workflows_dir / "ci.yml").read_text(encoding="utf-8"))
    trivy_step = next(
        step
        for step in ci["jobs"]["container"]["steps"]
        if str(step.get("uses", "")).startswith("aquasecurity/trivy-action@")
    )
    assert trivy_step["with"]["exit-code"] == "1"
    assert "HIGH" in trivy_step["with"]["severity"]
    assert "CRITICAL" in trivy_step["with"]["severity"]


def test_dockerfile_security_and_runtime_invariants() -> None:
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    dockerignore = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()

    from_images = re.findall(r"^FROM\s+(\S+)", dockerfile, re.M)
    assert len(from_images) >= 2
    for image in from_images:
        assert ":" in image, f"Base image {image!r} must specify an explicit tag"
        assert not image.endswith(":latest"), f"Base image {image!r} must not use :latest"

    users = re.findall(r"^USER\s+(\S+)", dockerfile, re.M)
    assert users
    assert users[-1] not in {"root", "0"}
    assert re.search(r"^HEALTHCHECK\b", dockerfile, re.M)
    assert "--no-dev" in dockerfile
    assert "test ! -e _streamlit_app/.env" in dockerfile
    assert ".env" in dockerignore
    assert "**/.env" in dockerignore


def test_app_core_and_prompts_stay_decoupled_from_ui_and_sdk() -> None:
    forbidden = {"streamlit", "openai"}
    for filename in ("app_core.py", "utils_prompts.py"):
        tree = ast.parse((REPO_ROOT / "_streamlit_app" / filename).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported = {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported = {node.module.split(".")[0]}
            else:
                continue
            overlap = imported & forbidden
            assert not overlap, f"_streamlit_app/{filename} must not import {sorted(overlap)}"


def test_app_dataclasses_are_frozen_with_slots() -> None:
    for path in sorted((REPO_ROOT / "_streamlit_app").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            for decorator in node.decorator_list:
                is_dataclass = (
                    isinstance(decorator, ast.Name) and decorator.id == "dataclass"
                ) or (
                    isinstance(decorator, ast.Call)
                    and isinstance(decorator.func, ast.Name)
                    and decorator.func.id == "dataclass"
                )
                if not is_dataclass:
                    continue
                assert isinstance(decorator, ast.Call), (
                    f"{path.name}:{node.name} must pass frozen=True, slots=True to @dataclass"
                )
                kwargs = {
                    kw.arg: kw.value.value
                    for kw in decorator.keywords
                    if kw.arg is not None and isinstance(kw.value, ast.Constant)
                }
                assert kwargs.get("frozen") is True, f"{path.name}:{node.name} must be frozen=True"
                assert kwargs.get("slots") is True, f"{path.name}:{node.name} must set slots=True"


def test_live_config_yaml_is_valid_and_matches_expander_thresholds() -> None:
    config = load_yaml_config(REPO_ROOT / "config.yaml")
    model_ids, model_params = build_model_registry(config["models"])
    assert len(model_ids) == len(model_params)
    temperature_request_parameters(config["api"]["temperature"])

    limit_medium = config["understandability"]["limit_medium"]
    limit_hard = config["understandability"]["limit_hard"]
    assert limit_medium < limit_hard

    expander = (REPO_ROOT / "_streamlit_app/utils_expander.md").read_text(encoding="utf-8")
    assert expander.count("ADD_IMAGE_HERE") == 1
    assert f"Unter {limit_medium}:" in expander
    assert f"Von {limit_medium} bis unter {limit_hard}:" in expander
    assert f"Ab {limit_hard}:" in expander


def test_publiccode_and_readme_metadata_and_links_stay_valid() -> None:
    pyproject = _load_pyproject()
    publiccode = yaml.safe_load((REPO_ROOT / "publiccode.yml").read_text(encoding="utf-8"))

    assert publiccode["url"] == pyproject["project"]["urls"]["Repository"]
    assert publiccode["legal"]["license"] == pyproject["project"]["license"]
    assert (
        publiccode["maintenance"]["contacts"][0]["email"]
        == (pyproject["project"]["authors"][0]["email"])
    )

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    version = pyproject["project"]["version"]
    min_python = pyproject["project"]["requires-python"].removeprefix(">=")
    assert f"[![Version {version}](" in readme
    assert f"[![Python {min_python}+](" in readme

    for raw_target in re.findall(r"\]\(([^)]+)\)", readme):
        target = raw_target.strip()
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        file_part = target.split("#", 1)[0]
        if not file_part:
            continue
        assert (REPO_ROOT / file_part).exists(), f"Broken relative link in README.md: {target!r}"
