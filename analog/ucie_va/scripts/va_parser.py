#!/usr/bin/env python3
"""
Parse Verilog-A (.va) files to extract module metadata.

Extracts:
  - module name
  - port list with directions (input/output/inout)
  - parameter declarations
  - bus-ranged ports (e.g., pi_code[0:5])

Usage:
    from va_parser import parse_va_file, batch_parse

    info = parse_va_file("models/tx/tx_data_lane.va")
    print(info["name"])          # 'tx_data_lane'
    print(info["ports"])         # [{'name': 'vout_p', 'direction': 'output', ...}, ...]

    all_info = batch_parse("models/")
    for cell, info in all_info.items():
        print(f"{cell}: {len(info['ports'])} ports")
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple


@dataclass
class Port:
    name: str
    direction: str  # "input", "output", "inout"
    bus_range: Optional[str] = None  # e.g., "[0:5]" or None for scalar
    comment: str = ""  # inline comment stripped from declaration


@dataclass
class Parameter:
    name: str
    param_type: str  # "real", "integer", "integer_array"
    default_value: str = ""
    comment: str = ""


@dataclass
class VAModuleInfo:
    name: str
    ports: List[Port] = field(default_factory=list)
    parameters: List[Parameter] = field(default_factory=list)
    source_file: str = ""
    raw_module_line: str = ""


# ── comment stripping ───────────────────────────────────────────────

_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_LINE_COMMENT_RE = re.compile(r"//.*$", re.MULTILINE)


def strip_comments(text: str) -> str:
    """Remove both block and line comments from Verilog-A source."""
    text = _BLOCK_COMMENT_RE.sub(" ", text)
    text = _LINE_COMMENT_RE.sub(" ", text)
    return text


def _split_port_list(text: str) -> List[str]:
    """Split comma-separated port names, respecting brackets."""
    items = []
    depth = 0
    current = []
    for ch in text:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        if ch == "," and depth == 0:
            items.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    if current:
        items.append("".join(current).strip())
    return [i for i in items if i]


# ── module-level parsing ────────────────────────────────────────────

# Match module header: module name (ports...);  — non-greedy to stop at first );
_MODULE_RE = re.compile(
    r"^\s*module\s+(\w+)\s*\(\s*(.*?)\s*\)\s*;", re.MULTILINE | re.DOTALL
)

# Match module with NO ports: module name;
_MODULE_NO_PORT_RE = re.compile(r"^\s*module\s+(\w+)\s*;", re.MULTILINE)

# Match a single port entry: [direction] [bus] name
_PORT_ENTRY_RE = re.compile(
    r"^\s*(input|output|inout)\s+"  # direction keyword
    r"(?:\[\s*(\d+)\s*:\s*(\d+)\s*\]\s+)?"  # optional bus BEFORE name: output [0:5] pi_code
    r"(\w+)"  # port name
    r"(?:\s*\[\s*(\d+)\s*:\s*(\d+)\s*\])?"  # optional bus AFTER name: output pi_code[0:5]
    r"\s*$",
)

_PARAM_RE = re.compile(
    r"^\s*parameter\s+(real|integer)\s+(\w+(?:\[\s*\d+\s*:\s*\d+\s*\])?)"
    r"\s*=\s*([^;]+?)\s*;",
    re.MULTILINE,
)

_PARAM_ARRAY_RE = re.compile(
    r"^\s*parameter\s+(integer)\s+(\w+)\[(\d+)\s*:\s*(\d+)\]\s*="
    r"\s*'\{([^}]+)\}\s*;",
    re.MULTILINE,
)


def parse_va_text(text: str, source_file: str = "") -> VAModuleInfo:
    """Parse a Verilog-A source text and return module metadata."""
    info = VAModuleInfo(name="", source_file=source_file)

    # Strip comments for structural parsing
    clean = strip_comments(text)

    # --- module name & port list ---
    m = _MODULE_RE.search(clean)
    if not m:
        # Try no-port variant (testbench modules)
        m2 = _MODULE_NO_PORT_RE.search(clean)
        if not m2:
            raise ValueError(f"No module declaration found in {source_file}")
        info.name = m2.group(1)
        info.raw_module_line = m2.group(0)
        info.ports = []
        info.parameters = []
        return info

    info.name = m.group(1)
    info.raw_module_line = m.group(0)
    port_list_str = m.group(2).strip()

    # The port list in the module header INCLUDES direction keywords:
    #   output vout_p, input din, output pi_code[0:5], ...
    # Split by comma, then parse each entry for direction + name.
    port_entries = _split_port_list(port_list_str)

    ports = []
    for entry in port_entries:
        entry = entry.strip()
        if not entry:
            continue
        pm = _PORT_ENTRY_RE.match(entry)
        if pm:
            direction = pm.group(1)
            name = pm.group(4)  # Name is group 4 now
            bus_range = None
            # Check bus-before-name: output [0:5] pi_code
            if pm.group(2) is not None:
                bus_range = f"[{pm.group(2)}:{pm.group(3)}]"
            # Check bus-after-name: output pi_code[0:5]
            elif pm.group(5) is not None:
                bus_range = f"[{pm.group(5)}:{pm.group(6)}]"
            ports.append(
                Port(name=name, direction=direction, bus_range=bus_range)
            )
        else:
            # Fallback: try to find a bare name (should not happen in proper .va)
            bare = re.match(r"(\w+(?:\[\d+:\d+\])?)", entry)
            if bare:
                ports.append(
                    Port(name=bare.group(1), direction="inout", bus_range=None)
                )

    info.ports = ports

    # --- parameter declarations (from body) ---
    body_start = m.end()
    body = clean[body_start:]

    for pm in _PARAM_RE.finditer(body):
        info.parameters.append(
            Parameter(
                name=pm.group(2),
                param_type=pm.group(1),
                default_value=pm.group(3).strip(),
            )
        )

    # integer array parameters
    for pm in _PARAM_ARRAY_RE.finditer(body):
        info.parameters.append(
            Parameter(
                name=pm.group(2),
                param_type="integer_array",
                default_value=pm.group(0).strip(),
            )
        )

    return info


def parse_va_file(path: Path | str) -> VAModuleInfo:
    """Parse a .va file from disk."""
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    return parse_va_text(text, source_file=str(path))


def batch_parse(root: Path | str, pattern: str = "**/*.va") -> Dict[str, VAModuleInfo]:
    """Parse all .va files under root, keyed by module name."""
    root = Path(root)
    results = {}
    for va_path in sorted(root.glob(pattern)):
        try:
            info = parse_va_file(va_path)
            if info.name in results and results[info.name].source_file != info.source_file:
                print(
                    f"WARNING: duplicate module '{info.name}' — "
                    f"{results[info.name].source_file} vs {info.source_file}",
                    file=sys.stderr,
                )
            results[info.name] = info
        except ValueError as e:
            print(f"SKIP {va_path}: {e}", file=sys.stderr)
    return results


# ── CLI ──────────────────────────────────────────────────────────────


def main():
    import argparse, json

    p = argparse.ArgumentParser(description="Parse Verilog-A (.va) module metadata")
    p.add_argument("target", nargs="+", help=".va file(s) or directory to scan")
    p.add_argument("--json", action="store_true", help="Output as JSON")
    p.add_argument("--summary", action="store_true", help="Print summary table")
    args = p.parse_args()

    all_info = {}
    for t in args.target:
        p = Path(t)
        if p.is_dir():
            all_info.update(batch_parse(p))
        elif p.is_file():
            info = parse_va_file(p)
            all_info[info.name] = info

    if args.json:
        # Convert to serializable dicts
        out = {}
        for name, info in all_info.items():
            out[name] = {
                "name": info.name,
                "ports": [asdict(port) for port in info.ports],
                "parameters": [asdict(p) for p in info.parameters],
                "source_file": info.source_file,
            }
        print(json.dumps(out, indent=2, default=str))
    elif args.summary:
        print(f"{'Module':<30s} {'Inputs':<8s} {'Outputs':<8s} {'Inouts':<8s} {'Params':<8s}")
        print("-" * 62)
        for name, info in sorted(all_info.items()):
            n_in = sum(1 for p in info.ports if p.direction == "input")
            n_out = sum(1 for p in info.ports if p.direction == "output")
            n_io = sum(1 for p in info.ports if p.direction == "inout")
            n_p = len(info.parameters)
            print(f"{name:<30s} {n_in:<8d} {n_out:<8d} {n_io:<8d} {n_p:<8d}")
    else:
        for name, info in sorted(all_info.items()):
            print(f"\nModule: {info.name}  ({info.source_file})")
            print(f"  Ports ({len(info.ports)}):")
            for port in info.ports:
                bus = port.bus_range or ""
                print(f"    {port.direction:8s} {port.name}{bus}")
            if info.parameters:
                print(f"  Parameters ({len(info.parameters)}):")
                for param in info.parameters:
                    print(f"    {param.param_type:8s} {param.name} = {param.default_value}")


if __name__ == "__main__":
    main()
