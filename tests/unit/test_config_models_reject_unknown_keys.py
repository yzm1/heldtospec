"""Every model the user's YAML is parsed into must reject keys it does not know.

Pydantic's default is `extra="ignore"`: an unrecognised key is dropped in
silence. For a config file that means a misspelled option is accepted and does
nothing, and the run reports success having ignored the thing the user asked
for. `test_config_loader_hardening.py` records the sharper version of the same
risk - only `extra="forbid"` caught YAML-anchor payloads that smuggled an extra
data file into a source.

Every config model declares `forbid` today. Nothing enforced it, so a model
added without a `model_config` would inherit Pydantic's silent default and no
test would notice.

Scoped to the three modules holding models parsed from user YAML:
`heldtospec.config.models`, `heldtospec.config.runtime_models` and
`heldtospec.config.source_models`. Fifteen other models in the
package carry no explicit policy, and were checked one by one: all but
`anomaly.models.Baseline` are constructed in code rather than validated from
external data, so `extra` never comes into play. `Baseline` *is* read back from
JSON on disk, and `ignore` is the right choice for a persisted format - a file
written by an older version must still load, which `forbid` would break. That is
a decision, not an oversight, and it is not this test's business.
"""

import inspect

import pytest
from pydantic import BaseModel, ValidationError

import heldtospec.config.models as config_models
import heldtospec.config.runtime_models as runtime_models
import heldtospec.config.source_models as source_models

#: All three modules hold models parsed from the user's YAML. `runtime_models`
#: and later `source_models` were split out of `models` as it kept reaching the
#: maintainability gate's 900-line limit; the sweep follows the models rather
#: than the file, or the ones that moved would silently stop being checked.
#: The count assertion below is what makes that failure loud: when the four
#: source models moved, it dropped from 18 to 14 and failed.
CONFIG_MODULES = (config_models, runtime_models, source_models)

#: Models allowed to accept unknown keys, with the reason.
DELIBERATELY_OPEN = {
    "ConfigMetadata": "carries `tags` and a free-form `custom` dict for user metadata",
}


def _config_models():
    return {
        name: obj
        for module in CONFIG_MODULES
        for name, obj in vars(module).items()
        if inspect.isclass(obj)
        and issubclass(obj, BaseModel)
        and obj is not BaseModel
        and obj.__module__ == module.__name__
    }


def test_the_sweep_finds_the_config_models():
    """Without this, a renamed module or a failed import reports success having
    checked nothing."""
    found = _config_models()
    assert len(found) >= 15, sorted(found)  # 18 today
    assert "RootConfig" in found


@pytest.mark.parametrize("name", sorted(_config_models()))
def test_the_model_declares_an_explicit_extra_policy(name):
    policy = _config_models()[name].model_config.get("extra")
    assert policy is not None, (
        f"{name} declares no `extra` policy, so Pydantic silently ignores "
        "unknown keys and a misspelled option in a config file does nothing."
    )
    if name in DELIBERATELY_OPEN:
        assert policy == "allow", f"{name} is listed as open but declares {policy!r}"
    else:
        assert policy == "forbid", (
            f"{name} declares extra={policy!r}. If that is deliberate, add it to "
            "DELIBERATELY_OPEN with the reason."
        )


def test_the_open_list_does_not_rot():
    """A model listed as deliberately open must still exist and still be open."""
    found = _config_models()
    for name in DELIBERATELY_OPEN:
        assert name in found, f"{name} is listed as open but no longer exists"


def test_a_misspelled_key_is_actually_rejected():
    """The policy has to bite, not just be declared. `checks` is the field a
    user is most likely to misspell, and dropping it silently would mean a task
    that validates nothing."""
    with pytest.raises(ValidationError):
        config_models.AnalysisTask(
            name="t", data_source_name="s", scope="table", checkz=["row_count"]
        )
