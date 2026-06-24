#!/usr/bin/env python3
"""
Build the UCIe 16G PHY end-to-end testbench schematic in Virtuoso.

Creates UCIe_16G_PHY/e2e_testbench/schematic instantiating all Verilog-A symbols
and wiring them according to the architecture in full_e2e_pvt_tb.va.

REQUIRES: Steps 2-3 completed (all .va imported as cells with symbols).

Architecture (from UCIe_design.md and full_e2e_pvt_tb.va):
    PRBS31 → TX_Data_Lane → Channel_Long → RX_Data_Lane → CDR
                                     ↑
                               TX_Clock (VCO+PLL)

Usage:
    python scripts/build_e2e_schematic.py
    python scripts/build_e2e_schematic.py --lib UCIe_16G_PHY
    python scripts/build_e2e_schematic.py --cell e2e_top
    python scripts/build_e2e_schematic.py --dry-run  # Show connectivity
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# ── Architecture: block → symbol cell name ──────────────────────────
# These are the cell names from the Verilog-A modules.
# After import_all_va.py, each has veriloga+symbol+schematic views.

BLOCKS = {
    "prbs": "prbs_gen_31",
    "tx_data": "tx_data_lane",
    "tx_clock": "tx_clock",
    "jitter": "jitter_injector",
    "channel_short": "channel_short",
    "channel_long": "channel_long",
    "rx_data": "rx_data_lane",
    "dll_pi": "dll_pi",
    "cdr": "cdr_digital",
    "ber": "ber_checker",
}

# ── Grid placement ──────────────────────────────────────────────────
# fmt: off
PLACEMENT = [
    # (inst_name, cell, col, row, orient)
    # TX path
    ("I_PRBS",      "prbs_gen_31",      0, 0, "R0"),
    ("I_TX_CLK",    "tx_clock",         0, 4, "R0"),
    ("I_JITTER",    "jitter_injector",  2, 4, "R0"),
    ("I_TX",        "tx_data_lane",     3, 0, "R0"),
    # Channel
    ("I_CH_LONG",   "channel_long",     5, 0, "R0"),
    # RX path
    ("I_RX",        "rx_data_lane",     7, 0, "R0"),
    ("I_PI",        "dll_pi",           7, 3, "R0"),
    ("I_CDR",       "cdr_digital",      9, 0, "R0"),
    # Monitoring
    ("I_BER",       "ber_checker",     11, 0, "R0"),
]
# fmt: on

GRID = 1.5  # Grid spacing

# ── Connectivity ────────────────────────────────────────────────────
# Each entry: (from_inst, from_port, to_inst, to_port)
CONNECTIONS = [
    # PRBS → TX
    ("I_PRBS", "dout", "I_TX", "din"),
    # Clock → Jitter → TX
    ("I_TX_CLK", "clk_out_p", "I_JITTER", "clk_in"),
    ("I_JITTER", "clk_out", "I_TX", "clk"),
    # TX → Channel
    ("I_TX", "vout_p", "I_CH_LONG", "vin_p"),
    ("I_TX", "vout_n", "I_CH_LONG", "vin_n"),
    # Channel → RX
    ("I_CH_LONG", "vout_p", "I_RX", "vin_p"),
    ("I_CH_LONG", "vout_n", "I_RX", "vin_n"),
    # PI → RX (clock)
    ("I_PI", "clk_out", "I_RX", "clk"),
    # RX → CDR
    ("I_RX", "dout", "I_CDR", "data_in"),
    ("I_PI", "clk_out", "I_CDR", "clk_in"),
    # CDR → PI (phase code feedback)
    ("I_CDR", "pi_code[0]", "I_PI", "phase_code[0]"),
    ("I_CDR", "pi_code[1]", "I_PI", "phase_code[1]"),
    ("I_CDR", "pi_code[2]", "I_PI", "phase_code[2]"),
    ("I_CDR", "pi_code[3]", "I_PI", "phase_code[3]"),
    ("I_CDR", "pi_code[4]", "I_PI", "phase_code[4]"),
    ("I_CDR", "pi_code[5]", "I_PI", "phase_code[5]"),
    ("I_CDR", "quad_sel[0]", "I_PI", "quadrant_sel[0]"),
    ("I_CDR", "quad_sel[1]", "I_PI", "quadrant_sel[1]"),
    # CDR → BER
    ("I_CDR", "cdr_locked", "I_BER", "locked"),
    ("I_RX", "dout", "I_BER", "din"),
    ("I_PI", "clk_out", "I_BER", "clk"),
]

# Control connections (from pins/supplies to instances)
CONTROLS = [
    ("I_PRBS", "clk", "ref_clk"),
    ("I_PRBS", "rst_n", "rst_n"),
    ("I_TX_CLK", "ref_clk", "ref_clk"),
    ("I_TX_CLK", "rst_n", "rst_n"),
    ("I_TX", "deemphasis_ctl", "vss"),
    ("I_RX", "deskew_phase", "rx_deskew"),
    ("I_RX", "ctle_ctl", "rx_ctle_ctl"),
    ("I_RX", "offset_cal", "rx_offset_cal"),
    ("I_CDR", "rst_n", "rst_n"),
    ("I_BER", "rst_n", "rst_n"),
    # Jitter controls
    ("I_JITTER", "jitter_ctl", "jitter_ctl"),
    ("I_JITTER", "jitter_type", "jitter_type"),
    ("I_JITTER", "dj_freq", "dj_freq"),
    # PI
    ("I_PI", "rst_n", "rst_n"),
]

# ── I/O Pins ────────────────────────────────────────────────────────
PINS = [
    ("ref_clk", "input", -1, 4),   # Reference clock input
    ("rst_n", "input", -1, 3),     # Reset
    ("vdd", "inputOutput", -1, 5),  # Power
    ("vss", "inputOutput", -1, 0),  # Ground
    ("jitter_ctl", "input", -1, 2),
    ("jitter_type", "input", -1, 1),
    ("dj_freq", "input", -1, 0),
    ("rx_deskew", "input", -2, 0),
    ("rx_ctle_ctl", "input", -2, 1),
    ("rx_offset_cal", "input", -2, 2),
    # Monitor outputs
    ("ber", "output", 13, 0),
    ("ber_pass", "output", 13, 1),
    ("cdr_locked", "output", 13, 2),
    ("phase_error_out", "output", 13, 3),
    ("rx_eye_mon", "output", 13, 4),
]


def _print_connectivity():
    """Print the connectivity table for verification."""
    print("\nBlock Placement (Grid = 1.5):")
    print(f"  {'Name':<15s} {'Cell':<20s} {'Col':>4s} {'Row':>4s}")
    print(f"  {'-'*15} {'-'*20} {'-'*4} {'-'*4}")
    for name, cell, col, row, orient in PLACEMENT:
        print(f"  {name:<15s} {cell:<20s} {col:>4.1f} {row:>4.1f}")

    print(f"\nConnections ({len(CONNECTIONS)} total):")
    for src, sport, dst, dport in CONNECTIONS[:10]:
        print(f"  {src}.{sport} → {dst}.{dport}")
    if len(CONNECTIONS) > 10:
        print(f"  ... ({len(CONNECTIONS)-10} more)")

    print(f"\nPins ({len(PINS)} total):")
    for name, direction, x, y in PINS:
        print(f"  {direction:12s} {name} @ ({x}, {y})")


def build_schematic(
    client: "VirtuosoClient",
    lib: str,
    cell: str,
    symbol_lib: str,
) -> bool:
    """Create the E2E testbench schematic in Virtuoso."""
    from virtuoso_bridge.virtuoso.schematic import (
        schematic_create_inst_by_master_name as inst,
        schematic_create_pin as pin,
        schematic_create_wire_between_instance_terms as wire,
    )

    print(f"\nBuilding {lib}/{cell}/schematic ...")

    with client.schematic.edit(lib, cell) as sch:
        # ── Place instances ──
        for name, cell_name, col, row, orient in PLACEMENT:
            x = col * GRID
            y = row * GRID
            sch.add(
                inst(symbol_lib, cell_name, "symbol", name, x, y, orient)
            )
            print(f"  + {name} ({cell_name}) @ ({x:.1f}, {y:.1f})")

        # ── Add I/O pins ──
        for name, direction, x, y in PINS:
            px = x * GRID
            py = y * GRID
            sch.add(pin(name, px, py, "R0", direction=direction))

        # ── Wire connections between instances ──
        for src, sport, dst, dport in CONNECTIONS:
            sch.add(wire(src, sport, dst, dport))

        # schCheck + dbSave happen automatically on context exit

    print(f"  ✓ Schematic created and saved")
    return True


def main():
    p = argparse.ArgumentParser(
        description="Build UCIe E2E testbench schematic in Virtuoso"
    )
    p.add_argument(
        "--lib",
        default="UCIe_16G_PHY",
        help="Target OA library (default: UCIe_16G_PHY)",
    )
    p.add_argument(
        "--cell",
        default="e2e_testbench",
        help="Schematic cell name (default: e2e_testbench)",
    )
    p.add_argument(
        "--symbol-lib",
        default="UCIe_16G_PHY",
        help="Library containing the Verilog-A symbols (default: same as --lib)",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Print connectivity without connecting to Virtuoso",
    )
    args = p.parse_args()

    if args.dry_run:
        _print_connectivity()
        return 0

    # Connect to Virtuoso
    try:
        from virtuoso_bridge import VirtuosoClient

        client = VirtuosoClient.from_env()

        # Verify library exists and has cells
        r = client.execute_skill(f'ddGetObj("{args.symbol_lib}")~>cells~>name')
        existing = r.output or ""
        print(f"Library {args.symbol_lib} cells: {existing}")
    except Exception as e:
        print(f"ERROR: Cannot connect to Virtuoso: {e}")
        print("  Use --dry-run to preview connectivity")
        return 1

    ok = build_schematic(
        client=client,
        lib=args.lib,
        cell=args.cell,
        symbol_lib=args.symbol_lib,
    )

    if ok:
        print(f"\nDone! Open in Virtuoso: {args.lib}/{args.cell}/schematic")
    return 0 if ok else 1


if __name__ == "__main__":
    main()
