import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parents[2] / "src"))
# Add current directory to path to import api_source
sys.path.insert(0, str(Path(__file__).parent))

# Import the plugin module to trigger registration
import api_source as _api_source  # noqa: F401 - registers the source plugin

from heldtospec.cli.main import run_pipeline
from heldtospec.config import ConfigLoader
from heldtospec.metric_loader import discover_and_load_all_metrics


def main():
    config_path = Path(__file__).parent.parent / "ex_custom_source.yaml"
    print(f"Loading config from: {config_path}")

    try:
        # Load metrics
        discover_and_load_all_metrics()

        loader = ConfigLoader()
        config = loader.load_configs([config_path])

        print("Running pipeline...")
        results, exit_code, violations = run_pipeline(config)

        print(f"Exit code: {exit_code}")
        print("Results:")
        print(results)

        if exit_code == 0:
            print("Success!")
        else:
            print("Pipeline failed.")

    except Exception as e:
        print(f"Error: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    main()
