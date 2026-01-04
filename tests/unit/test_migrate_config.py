from pathlib import Path
import yaml
from quivra.cli.migrate import migrate_config

def test_migrate_config_v1_to_v2(tmp_path):
    # Create a v1 config
    config_file = tmp_path / "v1_config.yaml"
    config_content = {
        "data_sources": [
            {"name": "ds1", "files": [{"alias": "f1", "path": "data.csv"}]}
        ],
        "analysis_tasks": [
            {
                "name": "task1",
                "dataset": "ds1",
                "scope": "table",
                "checks": ["row_count"],
                "thresholds": {"row_count": {"min": 100}}
            }
        ]
    }
    with open(config_file, "w") as f:
        yaml.dump(config_content, f)

    # Run migration
    exit_code = migrate_config(config_file)
    assert exit_code == 0

    # Verify changes
    with open(config_file) as f:
        new_config = yaml.safe_load(f)

    assert new_config["version"] == "2"
    assert "datasets" in new_config
    assert "checks" in new_config
    
    assert "ds1" in new_config["datasets"]
    assert new_config["datasets"]["ds1"]["source"] == "data.csv"
    
    assert "task1" in new_config["checks"]
    assert new_config["checks"]["task1"]["metrics"] == ["row_count"]
    assert new_config["checks"]["task1"]["expect"]["row_count"]["min"] == 100

def test_migrate_config_dry_run(tmp_path):
    config_file = tmp_path / "v1_config.yaml"
    config_content = {
        "data_sources": [{"name": "ds1", "files": [{"alias": "f1", "path": "data.csv"}]}],
        "analysis_tasks": []
    }
    with open(config_file, "w") as f:
        yaml.dump(config_content, f)

    # Run migration with dry_run=True
    exit_code = migrate_config(config_file, dry_run=True)
    assert exit_code == 0

    # Verify NO changes
    with open(config_file) as f:
        content = yaml.safe_load(f)
    
    assert "version" not in content
    assert "data_sources" in content

def test_migrate_already_v2(tmp_path):
    config_file = tmp_path / "v2_config.yaml"
    config_content = {
        "version": "2",
        "datasets": {},
        "checks": {}
    }
    with open(config_file, "w") as f:
        yaml.dump(config_content, f)

    exit_code = migrate_config(config_file)
    assert exit_code == 0
