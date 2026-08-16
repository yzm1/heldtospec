import sys
from pathlib import Path

import questionary  # type: ignore
import yaml
from pydantic import ValidationError as PydanticValidationError

from ..config import RootConfig
from ..errors import ConfigError
from ..log import logger
from .steps.analysistask import prompt_estimator
from .steps.datasource import prompt_dataset
from .utils.inspection import inspect_file_schema as _inspect_file_schema
from .utils.prompts import safe_print


# --- Backward Compatibility / Helper ---
def inspect_file_schema(
    file_path_str: str, file_type_hint: str | None = None
) -> list[str]:
    """Tries to read the first few rows of a file to get its schema/headers."""
    return _inspect_file_schema(file_path_str, file_type_hint)


# --- Main Builder Loop ---
def run_interactive_builder(output_config_path: Path | None = None):
    """Main function to run the interactive YAML builder."""
    logger.info(
        f"Starting interactive YAML builder. Target file: {output_config_path or 'Not specified'}"
    )
    config = RootConfig()
    initial_load_path = output_config_path
    if initial_load_path and initial_load_path.exists():
        confirm_prompt = questionary.confirm(
            f"Load existing configuration from '{initial_load_path}'?", default=True
        )
        load_existing = confirm_prompt.ask()
        if load_existing is None:
            return  # Handle cancel
        if load_existing:
            try:
                cfg_data = yaml.safe_load(initial_load_path.read_text(encoding="utf-8"))
                if cfg_data:
                    config = RootConfig.model_validate(cfg_data)
                    print_result = questionary.print(
                        f"Loaded {len(config.data_sources)} dataset(s) and {len(config.analysis_tasks)} estimator(s).",
                        style="fg:green",
                    )
                    safe_print(print_result)
            except Exception as e:
                print_result = questionary.print(
                    f"Error loading existing config: {e}", style="fg:red"
                )
                safe_print(print_result)

    while True:
        action_prompt = questionary.select(
            "Main Menu:",
            choices=[
                "Manage Datasets",
                "Manage Estimators",
                "View Current Config",
                "Save Config and Exit",
                "Exit Without Saving",
            ],
        )
        action = action_prompt.ask()
        if action is None:
            confirm_prompt = questionary.confirm(
                "Exit builder without saving?", default=False
            )
            exit_confirm = confirm_prompt.ask()
            if exit_confirm:
                break
            else:
                continue

        if action == "Manage Datasets":
            select_prompt = questionary.select(
                "Dataset Management:", choices=["Add New", "List", "Back"]
            )
            ds_action = select_prompt.ask()
            if ds_action is None:
                continue
            if ds_action == "Add New":
                new_ds = prompt_dataset([ds.name for ds in config.data_sources])
                if new_ds:
                    config.data_sources.append(new_ds)
            elif ds_action == "List":
                print_result = questionary.print("Defined Datasets:", style="fg:bold")
                safe_print(print_result)
                if config.data_sources:
                    for i, ds in enumerate(config.data_sources):
                        print_result = questionary.print(
                            f" {i + 1}. {ds.name} ({len(ds.files)} files, {len(ds.join)} joins)",
                            style="fg:cyan",
                        )
                        safe_print(print_result)
                else:
                    print_result = questionary.print(
                        "No datasets defined.", style="fg:yellow"
                    )
                    safe_print(print_result)

        elif action == "Manage Estimators":
            select_prompt = questionary.select(
                "Estimator Management:", choices=["Add New", "List", "Back"]
            )
            est_action = select_prompt.ask()
            if est_action is None:
                continue
            if est_action == "Add New":
                new_est = prompt_estimator(config)
                if new_est:
                    config.analysis_tasks.append(new_est)
            elif est_action == "List":
                print_result = questionary.print("Defined Estimators:", style="fg:bold")
                safe_print(print_result)
                if config.analysis_tasks:
                    for i, est in enumerate(config.analysis_tasks):
                        print_result = questionary.print(
                            f" {i + 1}. {est.name} "
                            f"(dataset: {est.data_source_name}, scope: {est.scope})",
                            style="fg:cyan",
                        )
                        safe_print(print_result)
                else:
                    print_result = questionary.print(
                        "No estimators defined.", style="fg:yellow"
                    )
                    safe_print(print_result)

        elif action == "View Current Config":
            try:
                config_dict = config.model_dump(
                    mode="json", exclude_none=True, exclude_defaults=False
                )
                yaml_str = yaml.dump(
                    config_dict, sort_keys=False, indent=2, default_flow_style=False
                )
                print_result = questionary.print(
                    "\n--- Current Configuration ---", style="fg:bold"
                )
                safe_print(print_result)
                print_result = questionary.print(yaml_str, style="fg:grey")
                safe_print(print_result)
                print_result = questionary.print(
                    "--- End Configuration ---", style="fg:bold"
                )
                safe_print(print_result)
            except Exception as e:
                print_result = questionary.print(
                    f"Error generating config view: {e}", style="fg:red"
                )
                safe_print(print_result)

        elif action == "Save Config and Exit":
            save_path = output_config_path
            if not save_path:
                path_prompt = questionary.path(
                    "Enter path to save configuration YAML:", default="config.yaml"
                )
                save_path_str = path_prompt.ask()
                if save_path_str is None:
                    print_result = questionary.print(
                        "Save cancelled.", style="fg:yellow"
                    )
                    safe_print(print_result)
                    continue
                save_path = Path(save_path_str)

            try:
                # Validate before save
                RootConfig.model_validate(config.model_dump())
                config_dict_to_save = config.model_dump(
                    mode="json", exclude_none=True, exclude_defaults=False
                )
                save_path.parent.mkdir(parents=True, exist_ok=True)
                with open(save_path, "w", encoding="utf-8") as f:
                    yaml.dump(
                        config_dict_to_save,
                        f,
                        sort_keys=False,
                        indent=2,
                        default_flow_style=False,
                    )
                print_result = questionary.print(
                    f"Configuration successfully saved to {save_path}", style="fg:green"
                )
                safe_print(print_result)
                break
            except (PydanticValidationError, ConfigError) as e:
                print_result = questionary.print(
                    f"Configuration is invalid, cannot save: {e}", style="fg:red"
                )
                safe_print(print_result)
            except Exception as e:
                print_result = questionary.print(
                    f"Error saving configuration to {save_path}: {e}", style="fg:red"
                )
                safe_print(print_result)

        elif action == "Exit Without Saving":
            confirm_prompt = questionary.confirm(
                "Discard changes and exit?", default=False
            )
            exit_confirm = confirm_prompt.ask()
            if exit_confirm:
                break

    logger.info("Interactive YAML builder session finished.")
