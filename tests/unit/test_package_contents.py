"""
Test package distribution includes required files.

Tests verify that LICENSE, NOTICE, and other important files are properly
included in both wheel (.whl) and source distribution (.tar.gz) packages.
"""

import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest


def test_license_and_notice_in_wheel():
    """Verify LICENSE and NOTICE files are included in wheel distribution."""
    # Build wheel
    result = subprocess.run(
        ["python", "-m", "build", "--wheel"],
        cwd=Path(__file__).parent.parent.parent,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"Build failed: {result.stderr}"

    # Find the wheel file
    dist_dir = Path(__file__).parent.parent.parent / "dist"
    wheels = list(dist_dir.glob("quivra-*.whl"))
    assert len(wheels) > 0, "No wheel file found in dist/"
    
    wheel_path = wheels[0]
    
    # Check wheel contents
    with zipfile.ZipFile(wheel_path) as zf:
        names = zf.namelist()
        
        # Check for LICENSE and NOTICE in dist-info/licenses/
        license_files = [n for n in names if n.endswith("/licenses/LICENSE")]
        notice_files = [n for n in names if n.endswith("/licenses/NOTICE")]
        
        assert len(license_files) == 1, f"LICENSE not found in wheel. Files: {names}"
        assert len(notice_files) == 1, f"NOTICE not found in wheel. Files: {names}"


def test_documentation_files_in_sdist():
    """Verify all documentation files are included in source distribution."""
    # Build sdist
    result = subprocess.run(
        ["python", "-m", "build", "--sdist"],
        cwd=Path(__file__).parent.parent.parent,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"Build failed: {result.stderr}"

    # Find the source distribution
    dist_dir = Path(__file__).parent.parent.parent / "dist"
    sdists = list(dist_dir.glob("quivra-*.tar.gz"))
    assert len(sdists) > 0, "No source distribution found in dist/"
    
    sdist_path = sdists[0]
    
    # Expected files in root of sdist
    expected_files = [
        "LICENSE",
        "NOTICE",
        "README.md",
        "CHANGELOG.md",
        "CODE_OF_CONDUCT.md",
        "CONTRIBUTING.md",
        "SECURITY.md",
    ]
    
    # Check sdist contents
    with tarfile.open(sdist_path, "r:gz") as tf:
        names = tf.getnames()
        # Extract just the filenames (remove quivra-x.y.z/ prefix)
        files_in_root = [
            name.split("/", 1)[1] for name in names if "/" in name and len(name.split("/")) == 2
        ]
        
        for expected in expected_files:
            assert expected in files_in_root, (
                f"{expected} not found in sdist. "
                f"Root files: {sorted(files_in_root)}"
            )


def test_examples_in_sdist():
    """Verify example configuration files are included in source distribution."""
    # Find the source distribution
    dist_dir = Path(__file__).parent.parent.parent / "dist"
    sdists = list(dist_dir.glob("quivra-*.tar.gz"))
    assert len(sdists) > 0, "No source distribution found"
    
    sdist_path = sdists[0]
    
    # Check for examples directory
    with tarfile.open(sdist_path, "r:gz") as tf:
        names = tf.getnames()
        example_files = [n for n in names if "/examples/" in n and n.endswith(".yaml")]
        
        # Should have at least 3-4 example YAML files
        assert len(example_files) >= 3, (
            f"Expected at least 3 example files, found {len(example_files)}: {example_files}"
        )
        
        # Verify examples/data/ is included
        data_files = [n for n in names if "/examples/data/" in n]
        assert len(data_files) > 0, "examples/data/ directory not included"
        
        # Verify examples/data/runs/ is NOT included (test data, not for distribution)
        runs_files = [n for n in names if "/examples/data/runs/" in n]
        assert len(runs_files) == 0, f"examples/data/runs/ should be excluded, found: {runs_files}"


def test_pyproject_toml_license_files():
    """Verify pyproject.toml specifies both LICENSE and NOTICE."""
    pyproject_path = Path(__file__).parent.parent.parent / "pyproject.toml"
    content = pyproject_path.read_text()
    
    # Check for license-files configuration
    assert 'license-files = ["LICENSE", "NOTICE"]' in content or \
           "license-files = ['LICENSE', 'NOTICE']" in content, \
           "pyproject.toml should specify both LICENSE and NOTICE in license-files"


def test_manifest_in_exists():
    """Verify MANIFEST.in file exists and includes key directives."""
    manifest_path = Path(__file__).parent.parent.parent / "MANIFEST.in"
    assert manifest_path.exists(), "MANIFEST.in file should exist"
    
    content = manifest_path.read_text()
    
    # Check for key include directives
    assert "include LICENSE" in content, "MANIFEST.in should include LICENSE"
    assert "include NOTICE" in content, "MANIFEST.in should include NOTICE"
    assert "include README.md" in content, "MANIFEST.in should include README.md"
    assert "include CHANGELOG.md" in content, "MANIFEST.in should include CHANGELOG.md"
    
    # Check for examples
    assert "recursive-include examples" in content, "MANIFEST.in should include examples"
    
    # Check for exclusions
    assert "prune examples/data/runs" in content, "MANIFEST.in should exclude runs directory"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
