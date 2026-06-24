#!/usr/bin/env python3
"""
Batch import all Verilog-A (.va) files into a Cadence Virtuoso OA library.

Uses virtuoso-bridge-lite to create proper Cadence cellviews with:
  - schematic view (placeholder with pins)
  - symbol view (auto-generated from schematic)
  - veriloga view (with the actual .va content)

The 5-step recipe is from virtuoso-bridge-lite's examples/01_virtuoso/veriloga/import_veriloga.py

REQUIRES: Virtuoso running with bridge daemon loaded in CIW.

Usage:
    # Import all .va from models/ into library "UCIe_16G_PHY"
    python scripts/import_all_va.py

    # Import specific file(s)
    python scripts/import_all_va.py models/tx/tx_data_lane.va

    # Specify target library
    python scripts/import_all_va.py --lib MyLib

    # Dry run (just show what would be done)
    python scripts/import_all_va.py --dry-run

    # Import only models (skip smic28 variants)
    python scripts/import_all_va.py --only-models
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = PROJECT_ROOT / "models"
TB_DIR = PROJECT_ROOT / "tb"
SMIC28_SPECTRE_DIR = PROJECT_ROOT / "smic28" / "spectre"

# All .va files to import
VA_FILE_GROUPS = {
    "models": [
        MODELS_DIR / "tx" / "tx_data_lane.va",
        MODELS_DIR / "tx" / "tx_clock.va",
        MODELS_DIR / "tx" / "tx_sideband.va",
        MODELS_DIR / "tx" / "tx_valid_track.va",
        MODELS_DIR / "rx" / "rx_data_lane.va",
        MODELS_DIR / "rx" / "rx_clock.va",
        MODELS_DIR / "rx" / "rx_sideband.va",
        MODELS_DIR / "rx" / "cdr_digital.va",
        MODELS_DIR / "rx" / "dll_pi.va",
        MODELS_DIR / "channel" / "channel_short.va",
        MODELS_DIR / "channel" / "channel_long.va",
        MODELS_DIR / "channel" / "channel_s_param.va",
        MODELS_DIR / "channel" / "crosstalk.va",
        MODELS_DIR / "test" / "prbs_gen.va",
        MODELS_DIR / "test" / "ber_checker.va",
        MODELS_DIR / "test" / "jitter_injector.va",
    ],
    "smic28": [
        SMIC28_SPECTRE_DIR / "smic28_cdr.va",
        SMIC28_SPECTRE_DIR / "smic28_dll_pi.va",
        SMIC28_SPECTRE_DIR / "smic28_vco.va",
        SMIC28_SPECTRE_DIR / "smic28_tx_clock.va",
        SMIC28_SPECTRE_DIR / "smic28_rx_data_lane.va",
        SMIC28_SPECTRE_DIR / "smic28_tx_data_lane.va",
    ],
}


def get_va_info(
    client: "VirtuosoClient",
    lib: str,
    cell: str,
) -> Optional[Dict]:
    """Check if a cell already has veriloga view."""
    try:
        r = client.execute_skill(f'ddGetObj("{lib}" "{cell}")~>views~>name')
        import re

        return {"cell": cell, "views": re.findall(r'"([^"]+)"', r.output or "")}
    except Exception:
        return None


def import_one_va(
    client: "VirtuosoClient",
    va_path: Path,
    lib: str,
    cell: str,
    ports: List[Tuple[str, str]],  # [(name, direction), ...]
    dry_run: bool = False,
) -> bool:
    """
    Import a single .va file into Virtuoso.

    5-step recipe from virtuoso-bridge-lite veriloga example:
    1. Placeholder schematic with pins
    2. Generate symbol via schSchemToPinList + schPinListToSymbol
    3. Generate veriloga skeleton via schViewToView
    4. Upload real .va over skeleton
    5. Reparse via ahdlUpdateViewInfo
    """
    from virtuoso_bridge.virtuoso.schematic.ops import schematic_create_pin

    inputs = [name for name, d in ports if d == "input"]
    outputs = [name for name, d in ports if d == "output"]
    inouts = [name for name, d in ports if d == "inout"]

    print(f"\n  [{'DRY' if dry_run else 'IMPORT'}] {cell} ({len(ports)} ports)")

    if dry_run:
        print(f"    Inputs:  {inputs}")
        print(f"    Outputs: {outputs}")
        print(f"    Inouts:  {inouts}")
        return True

    # ── Step 1: Placeholder schematic ──
    try:
        with client.schematic.edit(lib, cell) as sch:
            for i, name in enumerate(inputs):
                sch.add(schematic_create_pin(name, 0.0, -i * 1.0, direction="input"))
            for i, name in enumerate(outputs):
                sch.add(
                    schematic_create_pin(name, 4.0, -i * 1.0, direction="output")
                )
            for i, name in enumerate(inouts):
                sch.add(
                    schematic_create_pin(
                        name, 2.0, -i * 1.0, direction="inputOutput"
                    )
                )
        print(f"    ✓ schematic created")
    except Exception as e:
        print(f"    ✗ schematic failed: {e}")
        return False

    # ── Step 2: Generate symbol ──
    try:
        client.execute_skill('schSetEnv("ssgSortPins" "geometric")')
        r = client.execute_skill(
            f'let((pl) pl = schSchemToPinList("{lib}" "{cell}" "schematic") '
            f'schPinListToSymbol("{lib}" "{cell}" "symbol" pl))'
        )
        if r.errors:
            raise RuntimeError(r.errors[0])
        print(f"    ✓ symbol generated")
    except Exception as e:
        print(f"    ✗ symbol failed: {e}")
        return False

    # ── Step 3: Generate veriloga skeleton ──
    try:
        r = client.execute_skill(
            f'schViewToView("{lib}" "{cell}" nil nil "symbol" "veriloga" '
            f'"schSymbolToPinList" "ahdlPinListToveriloga")'
        )
        if r.errors or not r.output or r.output.strip() in ("nil", ""):
            raise RuntimeError(f"veriloga skeleton failed: {r.errors}")
        print(f"    ✓ veriloga skeleton generated")
    except Exception as e:
        print(f"    ✗ veriloga skeleton failed: {e}")
        return False

    # ── Step 4: Overwrite skeleton with real .va ──
    try:
        # Find the remote path for the veriloga view
        r = client.execute_skill(f'ddGetObj("{lib}")~>readPath')
        lib_path = (r.output or "").strip().strip('"')
        if not lib_path or lib_path == "nil":
            raise RuntimeError("could not resolve library readPath")

        remote_va = f"{lib_path}/{cell}/veriloga/veriloga.va"
        client.upload_file(va_path, remote_va)
        print(f"    ✓ .va uploaded")
    except Exception as e:
        print(f"    ✗ upload failed: {e}")
        return False

    # ── Step 5: Reparse ──
    try:
        r = client.execute_skill(
            f'ahdlUpdateViewInfo(?lib "{lib}" ?cell "{cell}" ?view "veriloga")'
        )
        if r.errors:
            raise RuntimeError(r.errors[0])
        print(f"    ✓ reparse complete")
    except Exception as e:
        print(f"    ✗ reparse failed: {e}")
        return False

    return True


def main():
    p = argparse.ArgumentParser(
        description="Batch import Verilog-A (.va) files into Cadence Virtuoso"
    )
    p.add_argument(
        "target",
        nargs="*",
        help=".va file(s) to import (default: all known .va files)",
    )
    p.add_argument(
        "--lib",
        default="UCIe_16G_PHY",
        help="Target OA library name (default: UCIe_16G_PHY)",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview without making changes",
    )
    p.add_argument(
        "--only-models",
        action="store_true",
        help="Only import models/ .va, skip smic28 variants",
    )
    p.add_argument(
        "--only-smic28",
        action="store_true",
        help="Only import smic28/spectre/ .va, skip models",
    )
    args = p.parse_args()

    # Collect .va files to import
    va_files: List[Path] = []
    if args.target:
        for t in args.target:
            p = Path(t)
            if p.is_dir():
                va_files.extend(sorted(p.rglob("*.va")))
            elif p.suffix == ".va":
                va_files.append(p)
    else:
        if not args.only_smic28:
            va_files.extend(VA_FILE_GROUPS["models"])
        if not args.only_models:
            va_files.extend(VA_FILE_GROUPS["smic28"])

    # Filter to existing files
    va_files = [f for f in va_files if f.exists()]
    print(f"Found {len(va_files)} .va files to import")

    if args.dry_run:
        # Parse ports from each file for preview
        sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
        from va_parser import parse_va_file

        for va_path in va_files:
            try:
                info = parse_va_file(va_path)
                ports = [(p.name, p.direction) for p in info.ports]
                import_one_va(None, va_path, args.lib, info.name, ports, dry_run=True)
            except Exception as e:
                print(f"  SKIP {va_path}: {e}")
        return 0

    # Connect to Virtuoso
    try:
        from virtuoso_bridge import VirtuosoClient
        client = VirtuosoClient.from_env()
    except Exception as e:
        print(f"ERROR: Cannot connect to Virtuoso: {e}")
        print("\nMake sure:")
        print("  1. virtuoso-bridge start (status shows [daemon] OK)")
        print("  2. load(...) script has been pasted in Virtuoso CIW")
        print("\nUse --dry-run to preview without Virtuoso")
        return 1

    # Ensure library exists
    try:
        client.execute_skill(f'ddCreateLib("{args.lib}")')
        print(f"Library {args.lib} ready")
    except Exception:
        print(f"Library {args.lib} already exists (or could not create)")

    # Import each .va
    sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
    from va_parser import parse_va_file

    success = 0
    failed = 0
    skipped = 0

    for va_path in va_files:
        try:
            info = parse_va_file(va_path)
        except Exception as e:
            print(f"  SKIP {va_path}: parse error ({e})")
            skipped += 1
            continue

        cell = info.name
        ports = [(p.name, p.direction) for p in info.ports]

        # Check if already imported
        existing = get_va_info(client, args.lib, cell)
        if existing and "veriloga" in existing.get("views", []):
            print(f"  SKIP {cell}: already has veriloga view")
            skipped += 1
            continue

        ok = import_one_va(client, va_path, args.lib, cell, ports)
        if ok:
            success += 1
        else:
            failed += 1
        time.sleep(0.5)  # Brief pause between imports

    print(f"\n{'='*60}")
    print(f"Import complete: {success} success, {failed} failed, {skipped} skipped")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    main()
