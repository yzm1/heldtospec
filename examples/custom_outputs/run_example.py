import sys
from pathlib import Path

# Add project root to path to import quivra
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

# Import plugins to register them
import examples.custom_outputs.slack as _slack  # noqa: F401 - registers output
import examples.custom_outputs.webhook as _webhook  # noqa: F401 - registers output
from quivra.api import validate
from quivra.log import logger, set_log_level


def main():
    set_log_level("INFO")

    config_path = Path(__file__).parent.parent / "ex_custom_outputs.yaml"
    logger.info(f"Running validation with config: {config_path}")

    # Run validation
    # The 'validate' function will parse the config.
    # Since we haven't updated the 'validate' API to handle 'outputs' section automatically yet,
    # we might need to do it manually or update the API.
    # Wait, I updated CLI/Evaluator to use plugins?
    # I updated `quivra.cli.output.output_results` but `quivra.api.validate` returns a result object.
    # The CLI calls `output_results`.
    # The `validate` API just returns the result.

    # So this script needs to handle the output part manually using the registry,
    # OR we update `quivra.api` to handle outputs if configured.
    # For now, let's simulate what the CLI does or just use the registry directly here.

    result = validate(config_path)

    # Process configured outputs
    if result.config and result.config.outputs:
        from quivra.output.registry import output_registry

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
