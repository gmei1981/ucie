#!/bin/bash
# ============================================================================
# UCIe 16G PHY — Standalone Spectre Simulation Runner
# Uses ALL local Verilog-A models (FIXED versions)
# Mirrors Virtuoso schematic e2e_testbench topology
# ============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
RESULT_DIR="${SCRIPT_DIR}/tt"
NETLIST="${RESULT_DIR}/ucie_e2e_schematic.scs"
LOG_FILE="${RESULT_DIR}/spectre_run.log"

echo "=============================================="
echo " UCIe 16G PHY — E2E Simulation (Local Models)"
echo "=============================================="
echo "Netlist : ${NETLIST}"
echo "Results : ${RESULT_DIR}"
echo ""

# Check netlist exists
if [ ! -f "${NETLIST}" ]; then
    echo "ERROR: Netlist not found: ${NETLIST}"
    exit 1
fi

# Check spectre is available
if ! command -v spectre &> /dev/null; then
    # Try Cadence path
    SPECTRE="/opt/cadence/SPECTRE201/tools.lnx86/bin/spectre"
    if [ -x "${SPECTRE}" ]; then
        echo "Using spectre: ${SPECTRE}"
    else
        echo "ERROR: spectre not found in PATH or /opt/cadence"
        exit 1
    fi
else
    SPECTRE="spectre"
fi

# Create results directory
mkdir -p "${RESULT_DIR}"

# Clean previous results
rm -f "${RESULT_DIR}"/tran.tran.*
rm -f "${RESULT_DIR}"/*.info
rm -f "${RESULT_DIR}"/spectre.ic
rm -f "${RESULT_DIR}"/spectre.fc

# Clear cached ahdlSimDB to force recompilation with fixed models
rm -rf "${RESULT_DIR}"/ucie_e2e.ahdlSimDB

echo "Clearing cached AHDL compilation..."
echo "Running spectre..."

# Run simulation
cd "${RESULT_DIR}"
${SPECTRE} -64 "${NETLIST}" \
    +escchars \
    -format psfxl \
    -raw "${RESULT_DIR}" \
    2>&1 | tee "${LOG_FILE}"

# Check result
if grep -q "spectre completes with 0 errors" "${LOG_FILE}"; then
    echo ""
    echo "=============================================="
    echo " SIMULATION COMPLETED SUCCESSFULLY"
    echo "=============================================="
    echo ""
    echo "Output files:"
    ls -lh "${RESULT_DIR}"/tran.tran.* 2>/dev/null || true
    echo ""
    echo "Key signals saved:"
    echo "  dout, locked          — PRBS data & lock"
    echo "  tx_dout_p, tx_dout_n  — TX differential output"
    echo "  ch_out_p, ch_out_n    — Channel output"
    echo "  rx_dout               — RX recovered data"
    echo "  cdr_locked            — CDR lock indicator"
    echo "  ber, error_count      — BER checker results"
    echo "  pi_clk                — PI output clock"
    echo "  eye_monitor           — RX eye monitor"
    echo ""
    echo "To view results in Python:"
    echo "  import numpy as np"
    echo "  from pypsf import PsfSignal"
    echo ""
else
    echo ""
    echo "=============================================="
    echo " SIMULATION FAILED — check log above"
    echo "=============================================="
    exit 1
fi
