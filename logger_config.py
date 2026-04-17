import logging
import sys
import tempfile
from pathlib import Path

APP_NAME = "AudioChunker"


def _resolve_writable_file_path(filename, macos_subdir):
    candidates = [
        Path.home() / "Library" / macos_subdir / APP_NAME / filename,
        Path(tempfile.gettempdir()) / APP_NAME / filename,
        Path.cwd() / filename,
    ]

    for candidate in candidates:
        try:
            candidate.parent.mkdir(parents=True, exist_ok=True)
            with open(candidate, "a", encoding="utf-8"):
                pass
            return str(candidate)
        except OSError:
            continue

    return str(Path(tempfile.gettempdir()) / filename)


def resolve_writable_log_path(filename):
    """
    Returns a writable log path, preferring macOS Library/Logs to avoid Desktop/Documents
    privacy prompts that can crash a frozen app on startup.
    """
    return _resolve_writable_file_path(filename, "Logs")


def resolve_writable_app_support_path(filename):
    """
    Returns a writable app-support path for persistent runtime state such as history.json.
    """
    return _resolve_writable_file_path(filename, "Application Support")


def setup_logging(level=logging.INFO, log_file=None):
    """
    Configures the logging system for the application.
    """
    log_format = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

    # Console Handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(log_format)

    # File Handler
    if log_file is None:
        log_file = resolve_writable_log_path("AudioChunker_app.log")

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(log_format)

    # Root Logger Configuration
    logging.basicConfig(
        level=level,
        handlers=[console_handler, file_handler],
        force=True,
    )

    logging.info("Logging initialized successfully. Log file: %s", log_file)


def get_logger(name):
    """
    Returns a logger instance for a specific module.
    """
    return logging.getLogger(name)
