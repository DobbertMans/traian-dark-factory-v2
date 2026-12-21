"""Optional pytest configuration for running Stage 1 black-box tests with --base-url."""
from __future__ import annotations

import os


def pytest_addoption(parser) -> None:
    parser.addoption(
        "--base-url",
        action="store",
        default=os.environ.get("BLACKBOX_BASE_URL", ""),
        help="Base URL of the running Exposure service (e.g. http://127.0.0.1:8000)",
    )
    parser.addoption(
        "--restart-cmd",
        action="store",
        default=os.environ.get("BLACKBOX_RESTART_CMD", ""),
        help="Optional shell command to abruptly restart the service for crash/persistence tests",
    )


def pytest_configure(config) -> None:
    base_url = config.getoption("--base-url")
    if base_url:
        os.environ["BLACKBOX_BASE_URL"] = base_url
    restart_cmd = config.getoption("--restart-cmd")
    if restart_cmd:
        os.environ["BLACKBOX_RESTART_CMD"] = restart_cmd
