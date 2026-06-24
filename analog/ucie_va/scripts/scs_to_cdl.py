#!/usr/bin/env python3
"""
Convert Cadence Spectre netlists (.scs) to CDL format (.cdl) for spiceIn import.

Performs these transformations:
  subckt name (pins)  →  .SUBCKT name pins
  ends name            →  .ENDS
  parameters ...       →  (removed — CDL uses instance-level params)
  resistor/capacitor/inductor → R/C/L (device type mapping)
  Lowercase params     →  Uppercase (w→W, l→L, r→R, c→C, nf→NF, m→M)
  Bus \<X\>            →  <X> (remove backslash escaping)
  // comments          →  * comments

Usage:
    python scripts/scs_to_cdl.py                            # Convert all .scs in smic28/netlist/
    python scripts/scs_to_cdl.py smic28/netlist/tx/sst_driver.scs  # Single file
    python scripts/scs_to_cdl.py --output-dir /tmp/cdl/       # Custom output dir
    python scripts/scs_to_cdl.py --dry-run                    # Preview only
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCS_DIR = PROJECT_ROOT / "smic28" / "netlist"
OUTPUT_DIR = PROJECT_ROOT / "smic28" / "cdl"


# ── Device type mapping (Spectre full name → CDL abbreviation) ──────

DEVICE_MAP = {
    "resistor": "R",
    "capacitor": "C",
    "inductor": "L",
    "cap": "C",
    "res": "R",
    "ind": "L",
    "vsource": "V",
    "isource": "I",
    "vcvs": "E",
    "vccs": "G",
    "cccs": "F",
    "ccvs": "H",
}

# Spectre parameter names → CDL parameter names
PARAM_MAP = {
    "w": "W",
    "l": "L",
    "r": "R",
    "c": "C",
    "nf": "NF",
    "m": "M",
    "as": "AS",
    "ad": "AD",
    "ps": "PS",
    "pd": "PD",
    "sa": "SA",
    "sb": "SB",
    "sca": "SCA",
    "scb": "SCB",
    "scc": "SCC",
    "gmin": "GMIN",
}


def spectre_to_cdl(text: str) -> str:
    """Convert a Spectre netlist text to CDL format."""
    lines = text.split("\n")
    out_lines: List[str] = []
    in_parameters = False

    for line in lines:
        stripped = line.strip()

        # Skip comment-only lines (keep as CDL comments)
        if stripped.startswith("//"):
            out_lines.append("* " + stripped[2:].strip())
            continue

        # Skip empty lines
        if not stripped:
            out_lines.append("")
            continue

        # Skip simulator directive lines
        if stripped.startswith("simulator lang"):
            continue

        # Skip include/ahdl_include lines (must be handled separately)
        if stripped.startswith("include ") or stripped.startswith("ahdl_include"):
            continue

        # Skip global declarations
        if stripped.startswith("global "):
            continue

        # Skip save/saveOptions
        if stripped.startswith("save ") or stripped.startswith("saveOptions"):
            continue

        # Handle parameters block — just skip
        if stripped.startswith("parameters "):
            in_parameters = True
            if ";" not in stripped:  # multi-line
                continue
            else:
                in_parameters = False
                continue

        if in_parameters:
            if ";" in stripped:
                in_parameters = False
            continue

        # Transform subckt declaration
        subckt_match = re.match(
            r"^subckt\s+(\w+)\s*\((.*?)\)\s*$", stripped, re.IGNORECASE
        )
        if subckt_match:
            name = subckt_match.group(1)
            pins = subckt_match.group(2).strip()
            out_lines.append(f".SUBCKT {name} {pins}")
            continue

        # Transform subckt end
        ends_match = re.match(r"^ends\s+(\w+)?\s*$", stripped, re.IGNORECASE)
        if ends_match:
            out_lines.append(".ENDS")
            continue

        # Transform device instances
        # Pattern: NAME (node1 node2 ...) DEVICE_TYPE [PARAM=VALUE ...]
        dev_match = re.match(
            r"^(\w[\w\.]*)\s+\((.*?)\)\s+(\w+)\s*(.*?)$", stripped
        )
        if dev_match:
            inst_name = dev_match.group(1)
            nodes = dev_match.group(2).strip()
            dev_type = dev_match.group(3)
            params_str = dev_match.group(4).strip()

            # Map device type
            cdl_dev = DEVICE_MAP.get(dev_type.lower(), dev_type)

            # Transform parameters to CDL format
            cdl_params = _convert_params(params_str)

            # Remove backslash escaping from bus brackets
            nodes = nodes.replace("\\<", "<").replace("\\>", ">")

            out_lines.append(f"{inst_name} {nodes} {cdl_dev} {cdl_params}")
            continue

        # Handle line continuations (append to previous line)
        if stripped.endswith("\\") and out_lines:
            prev = out_lines[-1]
            out_lines[-1] = prev.rstrip("\\") + " " + stripped.rstrip("\\").strip()
            continue

        # Pass through other lines unchanged
        out_lines.append(stripped)

    return "\n".join(out_lines)


def _convert_params(params_str: str) -> str:
    """Convert Spectre parameter assignments to CDL format.

    Spectre: w=8u l=0.18u nf=4 r=480
    CDL:     W=8U L=0.18U NF=4 R=480
    """
    if not params_str:
        return ""

    # Split on whitespace, handling quoted values
    parts = re.findall(r'(\w+)=("[^"]*"|\S+)', params_str)
    cdl_parts = []
    for key, val in parts:
        cdl_key = PARAM_MAP.get(key.lower(), key.upper())
        # Convert SI suffixes to uppercase (u→U, n→N, etc.)
        # but keep exponent (e-15, etc.)
        cdl_val = re.sub(
            r"(\d+\.?\d*)([a-zA-Z]+)",
            lambda m: m.group(1) + m.group(2).upper(),
            val,
        )
        cdl_parts.append(f"{cdl_key}={cdl_val}")

    return " ".join(cdl_parts)


def convert_file(scs_path: Path, output_dir: Optional[Path] = None) -> Path:
    """Convert a single .scs file to .cdl."""
    if output_dir is None:
        output_dir = OUTPUT_DIR

    text = scs_path.read_text(encoding="utf-8", errors="replace")
    cdl_text = spectre_to_cdl(text)

    # Preserve directory structure
    rel_path = scs_path.relative_to(SCS_DIR) if SCS_DIR in scs_path.parents else scs_path
    out_path = output_dir / rel_path.with_suffix(".cdl")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(cdl_text)
    return out_path


def convert_all(scs_dir: Optional[Path] = None, output_dir: Optional[Path] = None):
    """Convert all .scs files under scs_dir to CDL."""
    scs_dir = scs_dir or SCS_DIR
    output_dir = output_dir or OUTPUT_DIR

    scs_files = sorted(scs_dir.rglob("*.scs"))
    results = []
    for scs_path in scs_files:
        out_path = convert_file(scs_path, output_dir)
        results.append((scs_path, out_path))
        print(f"  {scs_path.relative_to(SCS_DIR)} → {out_path.relative_to(OUTPUT_DIR)}")
    return results


# ── CLI ──────────────────────────────────────────────────────────────


def main():
    import argparse

    p = argparse.ArgumentParser(
        description="Convert Spectre netlists (.scs) to CDL format for spiceIn import"
    )
    p.add_argument(
        "target",
        nargs="*",
        help=".scs file(s) or directory to convert (default: all in smic28/netlist/)",
    )
    p.add_argument(
        "--output-dir",
        type=Path,
        default=OUTPUT_DIR,
        help=f"Output directory (default: {OUTPUT_DIR})",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview conversion without writing files",
    )
    args = p.parse_args()

    if not args.target:
        args.target = [SCS_DIR]

    print("Spectre → CDL Conversion")
    print("=" * 60)

    for t in args.target:
        p = Path(t)
        if p.is_dir():
            files = sorted(p.rglob("*.scs"))
            print(f"\nConverting {len(files)} files from {p}:")
            for scs_path in files:
                cdl_text = spectre_to_cdl(scs_path.read_text(encoding="utf-8", errors="replace"))
                if args.dry_run:
                    print(f"\n  --- {scs_path.name} ---")
                    print(cdl_text[:500])
                    print("  ...")
                else:
                    out_path = convert_file(scs_path, args.output_dir)
                    print(f"  ✓ {scs_path.name} → {out_path.name}")
        elif p.is_file() and p.suffix == ".scs":
            cdl_text = spectre_to_cdl(p.read_text(encoding="utf-8", errors="replace"))
            if args.dry_run:
                print(f"\n--- {p.name} ---")
                print(cdl_text)
            else:
                out_path = convert_file(p, args.output_dir)
                print(f"  ✓ {p.name} → {out_path.name}")
        else:
            print(f"  SKIP: {p} (not .scs)")


if __name__ == "__main__":
    main()
