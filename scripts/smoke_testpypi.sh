#!/usr/bin/env bash
# smoke_testpypi.sh - Test installation of heldtospec from TestPyPI across Python versions
#
# This script creates isolated virtual environments for multiple Python versions
# and verifies that heldtospec can be installed and basic functionality works.
#
# Usage:
#   ./scripts/smoke_testpypi.sh [VERSION]
#
# Arguments:
#   VERSION - Optional heldtospec version to test (e.g., "0.2.0"). If omitted, tests latest.
#
# Requirements:
#   - Python 3.10, 3.11, 3.12, 3.13, 3.14 available on PATH as python3.10, python3.11, etc.
#   - Internet access to TestPyPI

set -euo pipefail

# Color output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Configuration
PYTHON_VERSIONS=("3.10" "3.11" "3.12" "3.13" "3.14")
TESTPYPI_URL="https://test.pypi.org/simple/"
PACKAGE_NAME="heldtospec"
VERSION="${1:-}"

# Temporary directory for test environments
TEMP_DIR=$(mktemp -d -t heldtospec-smoke-XXXXXX)
trap "rm -rf ${TEMP_DIR}" EXIT

echo "============================================"
echo "HeldToSpec TestPyPI Smoke Test"
echo "============================================"
echo "Package: ${PACKAGE_NAME}"
echo "Version: ${VERSION:-latest}"
echo "TestPyPI URL: ${TESTPYPI_URL}"
echo "Temp directory: ${TEMP_DIR}"
echo "============================================"
echo ""

PASSED=0
FAILED=0
SKIPPED=0

for py_version in "${PYTHON_VERSIONS[@]}"; do
    py_bin="python${py_version}"
    
    echo -e "${YELLOW}Testing Python ${py_version}...${NC}"
    
    # Check if Python version is available
    if ! command -v "${py_bin}" &> /dev/null; then
        echo -e "${YELLOW}  ⚠ Python ${py_version} not found, skipping${NC}"
        ((SKIPPED++))
        echo ""
        continue
    fi
    
    # Verify Python version
    actual_version=$("${py_bin}" --version 2>&1 | awk '{print $2}')
    echo "  Found: Python ${actual_version}"
    
    # Create virtual environment
    venv_dir="${TEMP_DIR}/venv-${py_version}"
    echo "  Creating virtual environment: ${venv_dir}"
    
    if ! "${py_bin}" -m venv "${venv_dir}"; then
        echo -e "${RED}  ✗ Failed to create venv${NC}"
        ((FAILED++))
        echo ""
        continue
    fi
    
    # Activate virtual environment
    source "${venv_dir}/bin/activate"
    
    # Upgrade pip
    echo "  Upgrading pip..."
    if ! pip install --quiet --upgrade pip; then
        echo -e "${RED}  ✗ Failed to upgrade pip${NC}"
        deactivate
        ((FAILED++))
        echo ""
        continue
    fi
    
    # Install heldtospec from TestPyPI
    echo "  Installing heldtospec from TestPyPI..."
    if [ -n "${VERSION}" ]; then
        install_spec="${PACKAGE_NAME}==${VERSION}"
    else
        install_spec="${PACKAGE_NAME}"
    fi
    
    if ! pip install --index-url "${TESTPYPI_URL}" --extra-index-url https://pypi.org/simple/ "${install_spec}"; then
        echo -e "${RED}  ✗ Failed to install ${install_spec}${NC}"
        deactivate
        ((FAILED++))
        echo ""
        continue
    fi
    
    # Verify installation
    echo "  Verifying installation..."
    
    # Check that heldtospec can be imported
    if ! python -c "import heldtospec; print(f'  Installed version: {heldtospec.__version__}')"; then
        echo -e "${RED}  ✗ Failed to import heldtospec${NC}"
        deactivate
        ((FAILED++))
        echo ""
        continue
    fi
    
    # Check CLI is available
    if ! command -v heldtospec &> /dev/null; then
        echo -e "${RED}  ✗ heldtospec CLI not available${NC}"
        deactivate
        ((FAILED++))
        echo ""
        continue
    fi
    
    # Test basic CLI functionality
    echo "  Testing CLI --version..."
    if ! heldtospec --version > /dev/null; then
        echo -e "${RED}  ✗ heldtospec --version failed${NC}"
        deactivate
        ((FAILED++))
        echo ""
        continue
    fi
    
    echo "  Testing CLI --help..."
    if ! heldtospec --help > /dev/null; then
        echo -e "${RED}  ✗ heldtospec --help failed${NC}"
        deactivate
        ((FAILED++))
        echo ""
        continue
    fi
    
    # Test list-metrics command
    echo "  Testing list-metrics..."
    if ! heldtospec list-metrics > /dev/null; then
        echo -e "${RED}  ✗ heldtospec list-metrics failed${NC}"
        deactivate
        ((FAILED++))
        echo ""
        continue
    fi
    
    # Deactivate virtual environment
    deactivate
    
    echo -e "${GREEN}  ✓ Python ${py_version} passed${NC}"
    ((PASSED++))
    echo ""
done

# Summary
echo "============================================"
echo "Summary"
echo "============================================"
echo -e "Passed:  ${GREEN}${PASSED}${NC}"
echo -e "Failed:  ${RED}${FAILED}${NC}"
echo -e "Skipped: ${YELLOW}${SKIPPED}${NC}"
echo "============================================"

if [ ${FAILED} -gt 0 ]; then
    echo -e "${RED}Some tests failed${NC}"
    exit 1
fi

if [ ${PASSED} -eq 0 ]; then
    echo -e "${YELLOW}No tests ran successfully${NC}"
    exit 1
fi

echo -e "${GREEN}All tests passed!${NC}"
exit 0
