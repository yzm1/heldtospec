import pytest
from pydantic import ValidationError

from heldtospec.config.models import HealthConfig, LoggingConfig, RuntimeConfig
from heldtospec.memory import MemoryConfig


@pytest.mark.parametrize("port", [-1, 65536])
def test_health_config_rejects_ports_that_cannot_bind(port):
    with pytest.raises(ValidationError):
        HealthConfig(port=port)


def test_health_config_allows_os_assigned_port():
    assert HealthConfig(port=0).port == 0


def test_logging_config_normalises_and_validates_levels():
    assert LoggingConfig(level="debug").level == "DEBUG"
    with pytest.raises(ValidationError):
        LoggingConfig(level="verbose")


def test_memory_config_rejects_misspelled_options():
    with pytest.raises(ValidationError):
        MemoryConfig(max_memroy_mb=512)


def test_runtime_logging_fields_remain_explicit():
    default = RuntimeConfig()
    configured = RuntimeConfig(logging={"level": "debug"})
    assert default.logging.model_fields_set == set()
    assert configured.logging.model_fields_set == {"level"}


@pytest.mark.parametrize("field", ["memory", "rate_limit"])
def test_runtime_rejects_unenforced_safety_controls(field):
    with pytest.raises(ValidationError, match=field):
        RuntimeConfig.model_validate({field: {}})


def test_source_rejects_unenforced_rate_limit():
    from heldtospec.config.models import DataSourceDefinition

    with pytest.raises(ValidationError, match="rate_limit"):
        DataSourceDefinition.model_validate(
            {
                "name": "remote",
                "files": [{"alias": "input", "path": "https://example.test/a.csv"}],
                "rate_limit": {"requests_per_second": 1},
            }
        )
