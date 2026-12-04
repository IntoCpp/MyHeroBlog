import logging

import pytest

from microblogger.common.logging_setup import LOGGER_NAME, REDACTED, log_verbose, setup_logging


@pytest.fixture(autouse=True)
def _detach_handlers():
    yield
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()


def _log_text(project_dir, name="blogger.log") -> str:
    for handler in logging.getLogger(LOGGER_NAME).handlers:
        handler.flush()
    return (project_dir / name).read_text(encoding="utf-8")


def test_verbose_lines_are_written_only_with_v(tmp_path):
    setup_logging(tmp_path, "blogger.log", verbose=False)
    log_verbose("hidden debug line")
    logging.getLogger(LOGGER_NAME).info("visible info line")
    text = _log_text(tmp_path)
    assert "visible info line" in text
    assert "hidden debug line" not in text


def test_verbose_flag_enables_debug_lines(tmp_path):
    setup_logging(tmp_path, "blogger.log", verbose=True)
    log_verbose("shown debug line")
    assert "shown debug line" in _log_text(tmp_path)


def test_configured_secret_values_are_masked(tmp_path):
    secret = "s3cret-value-123"
    setup_logging(tmp_path, "blogger.log", secrets=[secret])
    logging.getLogger(LOGGER_NAME).info("login with %s failed", secret)
    text = _log_text(tmp_path)
    assert secret not in text
    assert REDACTED in text


def test_app_password_shapes_are_masked_without_configuration(tmp_path):
    setup_logging(tmp_path, "blogger.log")
    logging.getLogger(LOGGER_NAME).error("rejected password abcd-efgh-ijkl-mnop")
    text = _log_text(tmp_path)
    assert "abcd-efgh-ijkl-mnop" not in text
    assert REDACTED in text


def test_errors_reach_the_log_file(tmp_path):
    setup_logging(tmp_path, "generator.log")
    logging.getLogger(LOGGER_NAME).error("chronicle not written")
    assert "chronicle not written" in _log_text(tmp_path, "generator.log")
