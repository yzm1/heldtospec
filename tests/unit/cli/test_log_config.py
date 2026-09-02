import logging
from unittest.mock import MagicMock, patch

import pytest

from heldtospec.cli.log import LOGGER_NAME, configure_logging


@pytest.fixture
def mock_logger():
    with patch("heldtospec.cli.log.logging.getLogger") as mock_get:
        # Create a dict of mocks to distinguish calls to different loggers
        loggers = {}

        def side_effect(name=None):
            key = name or "root"
            if key not in loggers:
                loggers[key] = MagicMock()
            return loggers[key]

        mock_get.side_effect = side_effect
        yield mock_get


@pytest.fixture
def mock_basic_config():
    with patch("heldtospec.cli.log.logging.basicConfig") as mock_basic:
        yield mock_basic


def test_configure_logging_defaults(mock_basic_config, mock_logger):
    configure_logging()

    mock_basic_config.assert_called_once()
    call_kwargs = mock_basic_config.call_args.kwargs
    assert call_kwargs["level"] == logging.INFO
    assert call_kwargs["force"] is True

    # Check heldtospec logger
    heldtospec_logger = mock_logger(LOGGER_NAME)
    heldtospec_logger.setLevel.assert_called_with(logging.INFO)

    # Check polars logger (silenced)
    polars_logger = mock_logger("polars")
    polars_logger.setLevel.assert_called_with(logging.WARNING)


def test_configure_logging_verbose(mock_basic_config, mock_logger):
    configure_logging(verbosity=1)

    call_kwargs = mock_basic_config.call_args.kwargs
    assert call_kwargs["level"] == logging.DEBUG

    heldtospec_logger = mock_logger(LOGGER_NAME)
    heldtospec_logger.setLevel.assert_called_with(logging.DEBUG)


def test_configure_logging_quiet(mock_basic_config, mock_logger):
    configure_logging(quiet=True)

    call_kwargs = mock_basic_config.call_args.kwargs
    assert call_kwargs["level"] == logging.ERROR

    heldtospec_logger = mock_logger(LOGGER_NAME)
    heldtospec_logger.setLevel.assert_called_with(logging.ERROR)


def test_configure_logging_explicit_level(mock_basic_config, mock_logger):
    configure_logging(level_name="WARNING")

    call_kwargs = mock_basic_config.call_args.kwargs
    assert call_kwargs["level"] == logging.WARNING

    heldtospec_logger = mock_logger(LOGGER_NAME)
    heldtospec_logger.setLevel.assert_called_with(logging.WARNING)


def test_configure_logging_explicit_invalid(mock_basic_config, mock_logger):
    configure_logging(level_name="INVALID_LEVEL")

    call_kwargs = mock_basic_config.call_args.kwargs
    assert call_kwargs["level"] == logging.INFO
