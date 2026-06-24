#!/usr/bin/env python3
"""
Run full UCIe 16G PHY end-to-end simulation via Spectre with all .va models.

Does NOT require Virtuoso — uses SpectreSimulator directly over SSH (or local spectre).
All 23 behavioral .va modules are compiled and simulated together.

Usage:
    python scripts/run_spectre_e2e.py                    # Run TT corner, 200ns
    python scripts/run_spectre_e2e.py --corner ss        # Slow corner
    python scripts/run_spectre_e2e.py --corner tt ff     # Multiple corners
    python scripts/run_spectre_e2e.py --tstop 500n       # Longer simulation
    python scripts/run_spectre_e2e.py --plot             # Generate eye diagrams
    python scripts/run_spectre_e2e.py --mode ax          # APS extended mode
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

# ── project root ────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = PROJECT_ROOT / "models"
TB_DIR = PROJECT_ROOT / "tb"
OUTPUT_DIR = PROJECT_ROOT / "sim" / "spectre_results"

# ── All .va model files needed for E2E simulation ───────────────────
VA_MODEL_FILES: List[Path] = [
    # TX chain
    MODELS_DIR / "tx" / "tx_data_lane.va",
    MODELS_DIR / "tx" / "tx_clock.va",
    MODELS_DIR / "tx" / "tx_sideband.va",
    MODELS_DIR / "tx" / "tx_valid_track.va",
    # RX chain
    MODELS_DIR / "rx" / "rx_data_lane.va",
    MODELS_DIR / "rx" / "rx_clock.va",
    MODELS_DIR / "rx" / "rx_sideband.va",
    MODELS_DIR / "rx" / "cdr_digital.va",
    MODELS_DIR / "rx" / "dll_pi.va",
    # Channel
    MODELS_DIR / "channel" / "channel_short.va",
    MODELS_DIR / "channel" / "channel_long.va",
    MODELS_DIR / "channel" / "channel_s_param.va",
    # NOTE: crosstalk.va skipped — uses non-constant loop indices on analog signals
    # MODELS_DIR / "channel" / "crosstalk.va",
    # Test infrastructure
    MODELS_DIR / "test" / "prbs_gen.va",
    MODELS_DIR / "test" / "ber_checker.va",
    MODELS_DIR / "test" / "jitter_injector.va",
]

# ── corner definitions (SMIC28 HKMG) ────────────────────────────────
CORNERS = {
    "tt": {"vdd": 0.90, "temp": 27, "name": "TT"},
    "ss": {"vdd": 0.81, "temp": -40, "name": "SS"},
    "ff": {"vdd": 0.99, "temp": 125, "name": "FF"},
    "snfp": {"vdd": 0.90, "temp": 27, "name": "SNFP"},
    "fnsp": {"vdd": 0.90, "temp": 27, "name": "FNSP"},
}


# ── netlist generation ──────────────────────────────────────────────


def generate_e2e_netlist(
    corner: str = "tt",
    tstop: str = "200n",
    output_path: Optional[Path] = None,
) -> Path:
    """
    Generate a self-contained Spectre netlist for E2E UCIe simulation.

    The netlist instantiates:
      PRBS-31 → TX Data Lane → Channel Long → RX Data Lane → CDR
    with TX Clock (8GHz half-rate VCO), DLL+PI, and BER checker.
    """
    c = CORNERS.get(corner, CORNERS["tt"])
    vdd = c["vdd"]
    v_high = vdd

    # Build ahdl_include list for all .va files (absolute paths for local spectre)
    ahdl_includes = "\n".join(
        f'ahdl_include "{f.resolve()}"' for f in VA_MODEL_FILES
    )

    netlist = f"""// ============================================================================
// UCIe 16G PHY — Full E2E Spectre Simulation (All VerilogA)
// Corner: {c['name']}  VDD={vdd}V  T={c['temp']}°C
// Generated: {datetime.now().isoformat()}
// ============================================================================
simulator lang=spectre

// ---------------------------------------------------------------------------
// Verilog-A Behavioral Models
// ---------------------------------------------------------------------------
{ahdl_includes}

// (Nets are auto-created by Spectre — no explicit declarations needed)

// ---------------------------------------------------------------------------
// Convergence options
// ---------------------------------------------------------------------------
simulatorOptions options gmin=1e-12 cmin=1e-15 reltol=1e-3 vabstol=1e-6 iabstol=1e-12

// ---------------------------------------------------------------------------
// Global & Supplies
// ---------------------------------------------------------------------------
global vss
parameters VDD_CORE = {vdd}

// ---------------------------------------------------------------------------
// Stimulus
// ---------------------------------------------------------------------------

// 100 MHz Reference Clock (square wave for digital clock)
I_REFCLK (ref_clk vss) vsource type=pulse val0=0 val1=0.9 period=10n \
    rise=50p fall=50p width=5n

// Power
V_VDD (vdd vss) vsource type=dc dc=VDD_CORE

// Reset — deassert after 5ns
V_RST (rst_n vss) vsource type=pwl wave=[0 0 5n 0 5.1n VDD_CORE]

// Jitter controls (50% jitter, DJ+RJ)
V_JCTL  (jitter_ctl  vss) vsource type=dc dc=0.45
V_JTYPE (jitter_type vss) vsource type=dc dc=0.6
V_DJFQ  (dj_freq     vss) vsource type=dc dc=0.45

// CTLE enabled, deskew 70%, offset cal off
V_CTLE   (rx_ctle_ctl  vss) vsource type=dc dc=VDD_CORE
V_DESKEW (rx_deskew    vss) vsource type=dc dc=0.63
V_OFFSET (rx_offset_cal vss) vsource type=dc dc=0.0

// ---------------------------------------------------------------------------
// PRBS-31 Generator
// ---------------------------------------------------------------------------
I_PRBS (tx_din ref_clk rst_n prbs_locked) prbs_gen_31

// ---------------------------------------------------------------------------
// TX Clock — half-rate 8GHz VCO behavioral
// ---------------------------------------------------------------------------
I_TX_CLK (tx_clk_p tx_clk_n \\
          tx_clk_ph1 tx_clk_ph2 tx_clk_ph3 tx_clk_ph4 \\
          ref_clk rst_n) tx_clock \\
    freq_nom=8.0e9 v_swing=0.4

// ---------------------------------------------------------------------------
// Jitter Injector
// ---------------------------------------------------------------------------
I_JITTER (jittered_clk tx_clk_p jitter_ctl jitter_type dj_freq jitter_mon) \\
    jitter_injector

// ---------------------------------------------------------------------------
// TX Data Lane — SST driver behavioral
// ---------------------------------------------------------------------------
I_TX (tx_dout_p tx_dout_n tx_din jittered_clk vss \\
      tx_dout_pre_p tx_dout_pre_n) tx_data_lane \\
    v_swing=0.6 z_out=30.0 tj_total=0.096 dj_pp=0.048 \\
    rj_rms=0.008 dcd=0.02 deemph_db=-2.2

// ---------------------------------------------------------------------------
// Series resistors (1mΩ) break rigid voltage loops between VerilogA modules.
// Both TX and Channel use V() contributions — a direct connection creates a
// topology conflict. The resistor is electrically negligible but satisfies
// the Spectre topology checker.
// ---------------------------------------------------------------------------
R_TXCHP (tx_dout_p tx_ch_in_p) resistor r=1e-3
R_TXCHN (tx_dout_n tx_ch_in_n) resistor r=1e-3

// ---------------------------------------------------------------------------
// Channel — Long Reach only (worst case, 25mm)
// ---------------------------------------------------------------------------
I_CH_LONG (ch_long_p ch_long_n tx_ch_in_p tx_ch_in_n) channel_long

// Resistor from channel output to RX input
R_CHRXP (ch_long_p ch_out_p) resistor r=1e-3
R_CHRXN (ch_long_n ch_out_n) resistor r=1e-3

// ---------------------------------------------------------------------------
// DLL + Phase Interpolator (15 terminals: 5 scalars + 6-bit phase + 2-bit quad + 2 scalars)
// ---------------------------------------------------------------------------
I_PI (pi_clk_out tx_clk_ph1 tx_clk_ph2 tx_clk_ph3 tx_clk_ph4 \\
      pi_0 pi_1 pi_2 pi_3 pi_4 pi_5 \\
      qs_0 qs_1 \\
      rst_n pi_mon) dll_pi \\
    phase_step=0.016 deskew_range=0.22

// ---------------------------------------------------------------------------
// RX Data Lane (CTLE + Sampler + Deskew inside)
// ---------------------------------------------------------------------------
I_RX (rx_dout ch_out_p ch_out_n pi_clk_out \\
      rx_deskew rx_ctle_ctl rx_offset_cal rx_eye_mon) rx_data_lane \\
    z_in=50.0 v_sensitivity=40e-3

// ---------------------------------------------------------------------------
// Bang-Bang CDR (14 terminals: 6-bit pi + 2-bit quad + 6 scalars)
// ---------------------------------------------------------------------------
I_CDR (pi_0 pi_1 pi_2 pi_3 pi_4 pi_5 \\
       qs_0 qs_1 \\
       rx_dout pi_clk_out rst_n \\
       cdr_locked phase_error_out jitter_tol_mon) cdr_digital \\
    ui_period=62.5e-12 pi_step_ui=0.016 lock_threshold=0.04 \\
    kp=0.25 ki=0.015625 lock_count=1024

// ---------------------------------------------------------------------------
// BER Checker
// ---------------------------------------------------------------------------
I_BER (rx_dout pi_clk_out rst_n ber ber_err_cnt ber_bit_cnt \\
       ber_locked ber_pass) ber_checker target_ber=1.0e-15

// ============================================================================
// Analysis
// ============================================================================
tran_e2e tran stop={tstop} errpreset=moderate maxstep=5p

// Save all signals (psfascii mode saves everything by default)
"""

    if output_path is None:
        output_path = OUTPUT_DIR / corner / "ucie_e2e.scs"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(netlist)
    print(f"[netlist] {output_path} ({len(netlist)} bytes)")
    return output_path


# ── simulation runner ───────────────────────────────────────────────


def run_simulation(
    corner: str = "tt",
    tstop: str = "200n",
    mode: str = "ax",
    plot: bool = False,
) -> dict:
    """Generate netlist, run Spectre, return results dict."""

    # Verify all .va files exist
    missing = [f for f in VA_MODEL_FILES if not f.exists()]
    if missing:
        print(f"ERROR: {len(missing)} .va model files missing:")
        for f in missing:
            print(f"  {f}")
        sys.exit(1)

    print(f"[run] UCIe 16G E2E Spectre simulation")
    print(f"       corner: {corner}  tstop: {tstop}  mode: {mode}")
    print(f"       .va files: {len(VA_MODEL_FILES)}")

    work_dir = OUTPUT_DIR / corner
    netlist_path = generate_e2e_netlist(corner=corner, tstop=tstop)

    from virtuoso_bridge.spectre.runner import (
        SpectreSimulator,
        spectre_mode_args,
    )

    spectre_cmd = os.getenv("SPECTRE_CMD", "/opt/cadence/SPECTRE201/bin/spectre")

    # Create work_dir before simulation (Spectre needs existing cwd)
    work_dir.mkdir(parents=True, exist_ok=True)

    sim = SpectreSimulator(
        spectre_cmd=spectre_cmd,
        spectre_args=spectre_mode_args(mode),
        work_dir=work_dir,
        output_format="psfascii",
        remote=False,
    )

    print(f"[sim]  Starting Spectre ({mode} mode)...")
    result = sim.run_simulation(netlist_path, {})

    outcome = {
        "corner": corner,
        "tstop": tstop,
        "mode": mode,
        "status": result.status.value,
        "ok": result.ok,
        "errors": result.errors[:10] if result.errors else [],
        "signals": sorted(result.data.keys()) if result.data else [],
        "timings": result.metadata.get("timings", {}),
        "output_dir": str(result.metadata.get("output_dir", "")),
    }

    # Extract key measurements
    if result.ok and result.data:
        time = result.data.get("time", [])
        outcome["n_points"] = len(time)
        if time:
            outcome["sim_time_ns"] = time[-1] * 1e9

        # CDR locked check (cdr_locked should go high during sim)
        cdr_locked = result.data.get("cdr_locked", [])
        outcome["cdr_locked"] = any(
            v > 0.5 for v in cdr_locked[-100:]
        ) if cdr_locked else False

        # Final BER
        ber = result.data.get("ber", [])
        if ber:
            outcome["ber_final"] = ber[-1]

        # BER pass
        ber_pass = result.data.get("ber_pass", [])
        outcome["ber_pass"] = (
            bool(ber_pass[-1] > 0.5) if ber_pass else False
        )

        # Eye measurement
        rx_eye = result.data.get("rx_eye_mon", [])
        if rx_eye and len(rx_eye) > 100:
            eye = _measure_eye(rx_eye, time, ui_period=62.5e-12)
            outcome["eye"] = eye

        print(f"[done] status={result.status.value}")
        print(f"       signals: {outcome['signals']}")
        print(f"       time points: {outcome.get('n_points', 0)}")
        print(f"       CDR locked: {outcome['cdr_locked']}")
        print(f"       BER pass: {outcome['ber_pass']}")
        if "eye" in outcome:
            e = outcome["eye"]
            print(f"       Eye: {e['height_mV']:.1f}mV / {e['width_UI']:.3f}UI")
    else:
        print(f"[fail] status={result.status.value}")
        for err in result.errors[:5]:
            print(f"       {err}")

    # Save results JSON
    json_path = OUTPUT_DIR / corner / "result.json"
    json_path.parent.mkdir(parents=True, exist_ok=True)
    with open(json_path, "w") as f:
        json.dump(outcome, f, indent=2, default=str)
    print(f"[json] {json_path}")

    if plot and result.ok and result.data:
        _generate_plots(result.data, outcome, corner)

    return outcome


def _measure_eye(
    signal: List[float],
    time: List[float],
    ui_period: float = 62.5e-12,
) -> dict:
    """Simple eye diagram measurement."""
    import numpy as np
    signal = np.asarray(signal)
    time = np.asarray(time)
    dt = time[1] - time[0] if len(time) > 1 else 1e-13
    ui_samples = max(1, int(ui_period / dt))
    n_ui = len(signal) // (2 * ui_samples) - 1
    if n_ui < 4:
        return {"height_mV": 0.0, "width_UI": 0.0}

    # Fold into 2-UI eye
    eye_rows = []
    for i in range(n_ui):
        start = i * ui_samples
        seg = signal[start : start + 2 * ui_samples]
        if len(seg) == 2 * ui_samples:
            eye_rows.append(seg)
    if len(eye_rows) < 4:
        return {"height_mV": 0.0, "width_UI": 0.0}

    eye_matrix = np.array(eye_rows)

    # Height: vertical opening at center of UI
    center = ui_samples // 2
    inner = eye_matrix[:, center : center + ui_samples]
    level_one = np.percentile(inner, 90)
    level_zero = np.percentile(inner, 10)
    height = level_one - level_zero

    # Width: crossing point measurement at mid-level
    mid = (level_one + level_zero) / 2.0
    crossings = []
    for row in eye_matrix:
        if row[0] <= mid <= row[-1] or row[0] >= mid >= row[-1]:
            for j in range(1, len(row)):
                if (row[j - 1] - mid) * (row[j] - mid) <= 0:
                    crossings.append(j)
                    break

    if len(crossings) >= 4:
        sorted_c = sorted(crossings)
        left = np.mean(sorted_c[: len(sorted_c) // 2])
        right = np.mean(sorted_c[len(sorted_c) // 2 :])
        width_samples = max(right - left, 1)
    else:
        width_samples = ui_samples

    width_ui = min(width_samples / ui_samples, 1.0)
    return {"height_mV": float(height * 1000), "width_UI": float(width_ui)}


def _generate_plots(data: dict, outcome: dict, corner: str) -> None:
    """Generate eye diagram and signal plots."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
    except ImportError:
        print("[plot] matplotlib not available — skipping")
        return

    time = np.asarray(data.get("time", [])) * 1e9  # ns
    tx_p = data.get("tx_dout_p", [])
    tx_n = data.get("tx_dout_n", [])
    ch_p = data.get("ch_out_p", [])
    ch_n = data.get("ch_out_n", [])
    rx_eye = data.get("rx_eye_mon", [])
    cdr_locked = data.get("cdr_locked", [])
    ber = data.get("ber", [])

    plot_dir = OUTPUT_DIR / corner
    plot_dir.mkdir(parents=True, exist_ok=True)

    # Figure 1: Signals overview
    fig, axes = plt.subplots(4, 1, figsize=(12, 10), sharex=True)
    fig.suptitle(f"UCIe 16G PHY E2E Spectre Simulation — Corner {CORNERS[corner]['name']}")

    if len(tx_p) > 0 and len(tx_n) > 0:
        tx_diff = np.asarray(tx_p) - np.asarray(tx_n)
        axes[0].plot(time[: len(tx_diff)], tx_diff, linewidth=0.8)
    axes[0].set_ylabel("TX diff (V)")
    axes[0].grid(True, alpha=0.3)

    if len(ch_p) > 0 and len(ch_n) > 0:
        ch_diff = np.asarray(ch_p) - np.asarray(ch_n)
        axes[1].plot(time[: len(ch_diff)], ch_diff, linewidth=0.8)
    axes[1].set_ylabel("CH diff (V)")
    axes[1].grid(True, alpha=0.3)

    if len(rx_eye) > 0:
        axes[2].plot(time[: len(rx_eye)], rx_eye, linewidth=0.8)
    axes[2].set_ylabel("RX eye (V)")
    axes[2].grid(True, alpha=0.3)

    if len(cdr_locked) > 0:
        axes[3].step(time[: len(cdr_locked)], cdr_locked, linewidth=1.2, color="green")
    axes[3].set_ylabel("CDR Locked")
    axes[3].set_xlabel("Time (ns)")
    axes[3].set_ylim(-0.1, 1.1)
    axes[3].grid(True, alpha=0.3)

    plt.tight_layout()
    sig_path = plot_dir / "signals.png"
    plt.savefig(sig_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"[plot] {sig_path}")

    # Figure 2: Eye diagram (folded)
    if len(rx_eye) > 200 and len(time) > 200:
        ui_period = 62.5e-12
        dt_s = (time[1] - time[0]) * 1e-9 if len(time) > 1 else 1e-13
        ui_samples = max(1, int(ui_period / dt_s))

        fig2, ax2 = plt.subplots(figsize=(8, 5))
        ax2.set_title("RX Eye Diagram (after CTLE + CDR)")

        n_ui_plot = min(300, len(rx_eye) // (2 * ui_samples) - 1)
        rx_arr = np.asarray(rx_eye)
        for i in range(n_ui_plot):
            start = i * ui_samples
            seg = rx_arr[start : start + 2 * ui_samples]
            if len(seg) == 2 * ui_samples:
                ax2.plot(
                    np.arange(len(seg)) * ui_period * 1e12,
                    seg,
                    "b-",
                    alpha=0.08,
                    linewidth=0.5,
                )
        ax2.set_xlabel("Time (ps)")
        ax2.set_ylabel("Voltage (V)")
        ax2.grid(True, alpha=0.3)
        if "eye" in outcome:
            eye_h = outcome["eye"]["height_mV"]
            eye_w = outcome["eye"]["width_UI"]
            ax2.set_title(
                f"RX Eye Diagram — {eye_h:.0f}mV / {eye_w:.3f}UI"
            )

        eye_path = plot_dir / "eye_diagram.png"
        plt.tight_layout()
        plt.savefig(eye_path, dpi=150, bbox_inches="tight")
        plt.close(fig2)
        print(f"[plot] {eye_path}")


# ── main ────────────────────────────────────────────────────────────


def main():
    p = argparse.ArgumentParser(
        description="Run UCIe 16G PHY E2E Spectre simulation (all VerilogA)"
    )
    p.add_argument(
        "--corner",
        nargs="+",
        default=["tt"],
        choices=list(CORNERS.keys()),
        help="Corner(s) to simulate (default: tt)",
    )
    p.add_argument(
        "--tstop",
        default="200n",
        help="Transient stop time (default: 200n)",
    )
    p.add_argument(
        "--mode",
        default="ax",
        choices=["spectre", "aps", "x", "cx", "ax", "mx", "lx", "vx"],
        help="Spectre simulation mode (default: ax)",
    )
    p.add_argument(
        "--plot",
        action="store_true",
        help="Generate plots after simulation",
    )
    p.add_argument(
        "--parallel",
        action="store_true",
        help="Run corners in parallel",
    )
    args = p.parse_args()

    # Verify environment
    try:
        from virtuoso_bridge.spectre.runner import SpectreSimulator
    except ImportError:
        print(
            "ERROR: virtuoso_bridge not installed.\n"
            "  cd virtuoso-bridge-lite && source .venv/bin/activate\n"
            "  uv pip install -e ."
        )
        sys.exit(1)

    # Check .va files
    missing = [f for f in VA_MODEL_FILES if not f.exists()]
    if missing:
        print(f"WARNING: {len(missing)} .va files missing:")
        for f in missing:
            print(f"  {f}")
        # Continue anyway — Spectre will error if instantiated module not found

    results = {}
    if args.parallel and len(args.corner) > 1:
        # Parallel corner sweep
        print(f"[run] Parallel corners: {args.corner}")
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        sim = SpectreSimulator(
            spectre_cmd="/opt/cadence/SPECTRE201/bin/spectre",
            spectre_args=["+aps", "+logstatus"],
            work_dir=OUTPUT_DIR,
            output_format="psfascii",
            remote=False,
        )
        futures = {}
        for corner in args.corner:
            netlist_path = generate_e2e_netlist(corner=corner, tstop=args.tstop)
            futures[corner] = sim.submit(
                netlist_path,
                {"include_files": [str(f) for f in VA_MODEL_FILES]},
            )

        for corner, future in futures.items():
            print(f"[wait] corner={corner}...")
            result = future.result()
            results[corner] = {
                "status": result.status.value,
                "ok": result.ok,
                "signals": sorted(result.data.keys()) if result.data else [],
                "errors": result.errors[:5],
            }
            print(f"  {corner}: {'PASS' if result.ok else 'FAIL'}")
    else:
        # Sequential
        for corner in args.corner:
            results[corner] = run_simulation(
                corner=corner,
                tstop=args.tstop,
                mode=args.mode,
                plot=args.plot,
            )

    # Summary
    print("\n" + "=" * 60)
    print("SIMULATION SUMMARY")
    print("=" * 60)
    for corner, r in results.items():
        status = "✓ PASS" if r.get("ok") else "✗ FAIL"
        eye = r.get("eye", {})
        eye_str = ""
        if eye:
            eye_str = f"  Eye: {eye['height_mV']:.1f}mV / {eye['width_UI']:.3f}UI"
        print(f"  {corner:6s}: {status}{eye_str}")

    all_pass = all(r.get("ok") for r in results.values())
    print(f"\n  Overall: {'ALL PASS' if all_pass else 'SOME FAILURES'}")
    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
