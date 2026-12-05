"""Shared offline isolation guards and test helpers."""

import logging
import os
import shutil
import socket
import subprocess
from collections.abc import Callable, Iterator

import pytest
import streamlit as st


@pytest.fixture(autouse=True)
def block_network_access(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent accidental outbound network calls in the offline test suite."""

    def _blocked_connect(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("Network access is blocked in offline tests")

    monkeypatch.setattr(socket.socket, "connect", _blocked_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked_connect)


@pytest.fixture(autouse=True)
def isolate_dotenv_and_streamlit_cache(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Block local .env loading and clear Streamlit resource caches between tests."""
    monkeypatch.setattr("dotenv.load_dotenv", lambda *_args, **_kwargs: False)
    try:
        yield
    finally:
        st.cache_resource.clear()


@pytest.fixture(autouse=True)
def restore_event_logger() -> Iterator[None]:
    """Restore process-global event logger handlers and state after each test."""
    logger = logging.getLogger("simply_simplify_language.events")
    handlers = logger.handlers[:]
    state = (logger.disabled, logger.level, logger.propagate)
    for handler in handlers:
        logger.removeHandler(handler)
    try:
        yield
    finally:
        for handler in logger.handlers[:]:
            logger.removeHandler(handler)
            handler.close()
        logger.disabled, logger.level, logger.propagate = state
        for handler in handlers:
            logger.addHandler(handler)


@pytest.fixture
def run_python_subprocess() -> Callable[[str], subprocess.CompletedProcess[bytes]]:
    """Run an offline Python snippet in a mutmut-safe subprocess.

    Forwards real mutant IDs while unsetting MUTANT_UNDER_TEST=stats, which only
    initializes inside pytest.
    """
    uv_bin = shutil.which("uv")
    if uv_bin is None:
        raise RuntimeError("uv executable not found on PATH")

    def _run(script: str, *, timeout: float = 5.0) -> subprocess.CompletedProcess[bytes]:
        child_env = os.environ.copy()
        if child_env.get("MUTANT_UNDER_TEST") == "stats":
            child_env.pop("MUTANT_UNDER_TEST")
        return subprocess.run(  # noqa: S603 — invokes resolved local uv binary with test script
            [uv_bin, "run", "--active", "--offline", "--no-sync", "python", "-c", script],
            check=False,
            capture_output=True,
            timeout=timeout,
            env=child_env,
        )

    return _run
