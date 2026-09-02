import sys
from pathlib import Path

# Add project root to path to import heldtospec
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

# Import plugins to register them
import examples.custom_outputs.slack as _slack  # noqa: F401 - registers output
import examples.custom_outputs.webhook as _webhook  # noqa: F401 - registers output
from heldtospec.api import validate
from heldtospec.log import logger, set_log_level


def main():
    set_log_level("INFO")

    config_path = Path(__file__).parent.parent / "ex_custom_outputs.yaml"
    logger.info(f"Running validation with config: {config_path}")

    # `heldtospec.api.validate()` runs the checks and returns the result; it does
    # not execute a config's `outputs:` block - that is the CLI's job. A
    # library caller who wants configured outputs dispatches them, as below.
    result = validate(config_path)

    # Process configured outputs
    if result.config and result.config.outputs:
        from heldtospec.output.registry import output_registry

        for out_cfg in result.config.outputs:
            out_type = out_cfg.get("type")
            if not out_type:
                continue

            logger.info(f"Executing output plugin: {out_type}")
            try:
                plugin_cls = output_registry.get(out_type)
                plugin = plugin_cls()
                plugin.write(result, out_cfg)
            except Exception as e:
                logger.error(f"Output {out_type} failed: {e}")


if __name__ == "__main__":
    main()
