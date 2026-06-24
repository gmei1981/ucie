#!/bin/bash
# ============================================================================
# SMIC28 UCIe 16G PHY — Master Simulation Runner
# Runs all simulation tiers: VerilogA, Corners, Monte Carlo, AMS
#
# Usage:
#   ./run_all.sh              # Run all (Tier 1 only: VerilogA)
#   ./run_all.sh --tier 2     # Run Tier 2: Corners
#   ./run_all.sh --tier 3     # Run Tier 3: Monte Carlo
#   ./run_all.sh --tier 4     # Run Tier 4: AMS co-sim (slow)
#   ./run_all.sh --plot       # Generate plots from results
# ============================================================================

set -e

SPECTRE="/opt/cadence/SPECTRE201/bin/spectre"
SPECTRE_OPTS="-64 +aps +logstatus"
SMIC28_DIR="$(cd "$(dirname "$0")" && pwd)"
RESULT_DIR="${SMIC28_DIR}/results"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

log()    { echo -e "${GREEN}[INFO]${NC}  $1"; }
warn()   { echo -e "${YELLOW}[WARN]${NC}  $1"; }
error()  { echo -e "${RED}[ERROR]${NC} $1"; }

# ============================================================================
# Tier 1: VerilogA Behavioral (Fast, no PDK license needed)
# ============================================================================
run_tier1() {
    log "Tier 1: VerilogA Behavioral Simulation"
    log "Running Python numerical simulation..."

    cd "${SMIC28_DIR}/.."
    python3 sim/ucie_sim.py --plot --n-bits 50000

    log "Tier 1 complete. Results in ucie_va/sim/"
}

# ============================================================================
# Tier 2: Corner Simulations (Requires SMIC28 PDK)
# ============================================================================
run_tier2() {
    log "Tier 2: Corner Simulations"
    mkdir -p "${RESULT_DIR}/corners/${TIMESTAMP}"

    # VCO phase noise vs corners
    log "Running VCO PN vs corners..."
    ${SPECTRE} ${SPECTRE_OPTS} \
        -o "${RESULT_DIR}/corners/${TIMESTAMP}/vco" \
        "${SMIC28_DIR}/netlist/pll/lc_vco_8ghz.scs" \
        +section=tt

    # CTLE AC response vs corners
    log "Running CTLE AC vs corners..."
    ${SPECTRE} ${SPECTRE_OPTS} \
        -o "${RESULT_DIR}/corners/${TIMESTAMP}/ctle" \
        "${SMIC28_DIR}/netlist/rx/ctle_3stage.scs"

    # Sampler DC offset vs corners
    log "Running Sampler offset vs corners..."
    ${SPECTRE} ${SPECTRE_OPTS} \
        -o "${RESULT_DIR}/corners/${TIMESTAMP}/sampler" \
        "${SMIC28_DIR}/netlist/rx/strongarm_sampler.scs"

    # TX driver impedance vs corners
    log "Running TX Zout vs corners..."
    ${SPECTRE} ${SPECTRE_OPTS} \
        -o "${RESULT_DIR}/corners/${TIMESTAMP}/tx" \
        "${SMIC28_DIR}/netlist/tx/sst_driver.scs"

    # Full E2E corners
    log "Running full E2E corners..."
    for corner in tt ss ff snfp fnsp; do
        log "  Corner: ${corner}..."
        ${SPECTRE} ${SPECTRE_OPTS} \
            -o "${RESULT_DIR}/corners/${TIMESTAMP}/e2e_${corner}" \
            "${SMIC28_DIR}/spectre/run_corners.scs" \
            +section=${corner}
    done

    log "Tier 2 complete. Results in ${RESULT_DIR}/corners/${TIMESTAMP}/"
}

# ============================================================================
# Tier 3: Monte Carlo Simulations (Requires SMIC28 PDK + MC license)
# ============================================================================
run_tier3() {
    log "Tier 3: Monte Carlo Simulations"
    mkdir -p "${RESULT_DIR}/monte_carlo/${TIMESTAMP}"

    # Sampler offset (500 runs)
    log "MC: Sampler offset (500 runs)..."
    ${SPECTRE} ${SPECTRE_OPTS} \
        -o "${RESULT_DIR}/monte_carlo/${TIMESTAMP}/sampler_mc" \
        "${SMIC28_DIR}/spectre/run_monte_carlo.scs" \
        +mc_sampler

    # PI INL/DNL (200 runs)
    log "MC: PI INL/DNL (200 runs)..."
    ${SPECTRE} ${SPECTRE_OPTS} \
        -o "${RESULT_DIR}/monte_carlo/${TIMESTAMP}/pi_mc" \
        "${SMIC28_DIR}/spectre/run_monte_carlo.scs" \
        +mc_pi

    # CTLE peaking (200 runs)
    log "MC: CTLE peaking (200 runs)..."
    ${SPECTRE} ${SPECTRE_OPTS} \
        -o "${RESULT_DIR}/monte_carlo/${TIMESTAMP}/ctle_mc" \
        "${SMIC28_DIR}/spectre/run_monte_carlo.scs" \
        +mc_ctle

    # TX Zout (200 runs)
    log "MC: TX Zout (200 runs)..."
    ${SPECTRE} ${SPECTRE_OPTS} \
        -o "${RESULT_DIR}/monte_carlo/${TIMESTAMP}/tx_mc" \
        "${SMIC28_DIR}/spectre/run_monte_carlo.scs" \
        +mc_tx

    # VCO phase noise (100 runs)
    log "MC: VCO Phase Noise (100 runs)..."
    ${SPECTRE} ${SPECTRE_OPTS} \
        -o "${RESULT_DIR}/monte_carlo/${TIMESTAMP}/vco_mc" \
        "${SMIC28_DIR}/spectre/run_monte_carlo.scs" \
        +mc_vco

    log "Tier 3 complete. Results in ${RESULT_DIR}/monte_carlo/${TIMESTAMP}/"
}

# ============================================================================
# Tier 4: AMS Co-Simulation (Requires SMIC28 PDK + Xcelium for digital)
# ============================================================================
run_tier4() {
    log "Tier 4: AMS Co-Simulation"
    mkdir -p "${RESULT_DIR}/ams/${TIMESTAMP}"

    # Step 4.1: All VerilogA (baseline)
    log "AMS Step 4.1: All VerilogA baseline..."
    ${SPECTRE} ${SPECTRE_OPTS} \
        -o "${RESULT_DIR}/ams/${TIMESTAMP}/all_va" \
        "${SMIC28_DIR}/netlist/top/ucie_e2e_ams.scs" \
        +USE_SCHEMATIC_CTLE=0 +USE_SCHEMATIC_VCO=0 \
        +USE_SCHEMATIC_TX=0 +USE_SCHEMATIC_RX=0

    # Step 4.2: CTLE schematic + rest VA
    log "AMS Step 4.2: CTLE schematic + rest VerilogA..."
    ${SPECTRE} ${SPECTRE_OPTS} \
        -o "${RESULT_DIR}/ams/${TIMESTAMP}/ctle_sch" \
        "${SMIC28_DIR}/netlist/top/ucie_e2e_ams.scs" \
        +USE_SCHEMATIC_CTLE=1 +USE_SCHEMATIC_VCO=0 \
        +USE_SCHEMATIC_TX=0 +USE_SCHEMATIC_RX=0

    # Step 4.3: VCO schematic + CTLE schematic + rest VA
    log "AMS Step 4.3: VCO + CTLE schematic..."
    ${SPECTRE} ${SPECTRE_OPTS} \
        -o "${RESULT_DIR}/ams/${TIMESTAMP}/vco_ctle_sch" \
        "${SMIC28_DIR}/netlist/top/ucie_e2e_ams.scs" \
        +USE_SCHEMATIC_CTLE=1 +USE_SCHEMATIC_VCO=1 \
        +USE_SCHEMATIC_TX=0 +USE_SCHEMATIC_RX=0

    # Step 4.4: Full schematic (all critical blocks)
    log "AMS Step 4.4: Full schematic (CTLE + VCO + TX + Sampler)..."
    ${SPECTRE} ${SPECTRE_OPTS} \
        -o "${RESULT_DIR}/ams/${TIMESTAMP}/full_sch" \
        "${SMIC28_DIR}/netlist/top/ucie_e2e_ams.scs" \
        +USE_SCHEMATIC_CTLE=1 +USE_SCHEMATIC_VCO=1 \
        +USE_SCHEMATIC_TX=1 +USE_SCHEMATIC_RX=1

    log "Tier 4 complete. Results in ${RESULT_DIR}/ams/${TIMESTAMP}/"
}

# ============================================================================
# Generate Plots from Results
# ============================================================================
run_plots() {
    log "Generating plots..."
    cd "${SMIC28_DIR}/.."
    python3 sim/ucie_sim.py --plot --n-bits 20000
    log "Plots generated in ucie_va/sim/"
}

# ============================================================================
# Verify Environment
# ============================================================================
verify_env() {
    log "Verifying environment..."

    # Check Spectre
    if [ -x "${SPECTRE}" ]; then
        SPECTRE_VER=$(${SPECTRE} -W 2>&1 | grep "sub-version" | awk '{print $2}')
        log "  Spectre: ${SPECTRE_VER} ✓"
    else
        warn "  Spectre not found. Only Tier 1 will work."
    fi

    # Check SMIC28 PDK
    PDK_LIB="/home/lib/SPDK28HKCPlusLG_0925_OA_CDS_V1.0_0/smic28hkcPluslg_0925_1P8M_7Ic_1TMc_ALPA1_oa_cds_2018_07_04_v1.0_0/models/spectre/l0028hkcplus_io25_v1p0_spe.lib"
    if [ -f "${PDK_LIB}" ]; then
        log "  SMIC28 PDK: $(dirname ${PDK_LIB}) ✓"
    else
        warn "  SMIC28 PDK not found. Only Tier 1 will work."
    fi

    # Check Python
    if command -v python3 &>/dev/null; then
        log "  Python3: $(python3 --version) ✓"
    else
        error "  Python3 not found!"
    fi
}

# ============================================================================
# Main
# ============================================================================

echo ""
echo "╔══════════════════════════════════════════════════════════════╗"
echo "║  SMIC28 UCIe 16G PHY — Simulation Runner                    ║"
echo "║  PDK: SMIC28HKCPlus | VDD: 0.9V | fT: 63GHz                ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""

verify_env

TIER=1
PLOT=0

while [[ $# -gt 0 ]]; do
    case $1 in
        --tier) TIER="$2"; shift 2 ;;
        --plot) PLOT=1; shift ;;
        --help) echo "Usage: $0 [--tier 1|2|3|4] [--plot]"; exit 0 ;;
        *) shift ;;
    esac
done

case ${TIER} in
    1) run_tier1 ;;
    2) run_tier1; run_tier2 ;;
    3) run_tier1; run_tier2; run_tier3 ;;
    4) run_tier1; run_tier2; run_tier3; run_tier4 ;;
    *) error "Unknown tier: ${TIER}. Use 1, 2, 3, or 4."; exit 1 ;;
esac

if [ ${PLOT} -eq 1 ]; then
    run_plots
fi

echo ""
log "Simulation complete!"
log "Results directory: ${RESULT_DIR}/"
echo ""
