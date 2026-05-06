#!/usr/bin/env python3
"""
Parse Liberty (.lib) timing tables and evaluate cell_rise/cell_fall
for a given transition and fanout_load using bilinear interpolation.
"""

from __future__ import annotations

import argparse
import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional


BLOCK_RE = re.compile(r'^\s*([A-Za-z_]\w*)\s*(?:\(([^)]*)\))?\s*\{')
RELATED_PIN_RE = re.compile(r'^\s*related_pin\s*:\s*"([^"]+)"\s*;')
SDF_COND_RE = re.compile(r'^\s*sdf_cond\s*:\s*(?:"([^"]*)"|([^;]+))\s*;')
INDEX_RE = re.compile(r'^\s*index_([12])\s*\(\s*"([^"]*)"\s*\)\s*;')
QUOTED_RE = re.compile(r'"([^"]*)"')


@dataclass
class TableData:
    index_1: List[float]
    index_2: List[float]
    values: List[List[float]]


@dataclass
class ArcResult:
    cell: str
    to_pin: str
    related_pin: str
    sdf_cond: str
    cell_rise: Optional[float]
    cell_fall: Optional[float]


def parse_float_list(raw: str) -> List[float]:
    return [float(x.strip()) for x in raw.split(",") if x.strip()]


def parse_values_rows(raw_lines: List[str]) -> List[List[float]]:
    rows: List[List[float]] = []
    for line in raw_lines:
        for match in QUOTED_RE.findall(line):
            rows.append(parse_float_list(match))
    return rows


def locate_bounds(points: List[float], value: float) -> tuple[int, int, float]:
    if len(points) < 2:
        raise ValueError("index list length must be at least 2 for interpolation")
    if value <= points[0]:
        return 0, 1, points[0]
    if value >= points[-1]:
        return len(points) - 2, len(points) - 1, points[-1]
    for i in range(len(points) - 1):
        if points[i] <= value <= points[i + 1]:
            return i, i + 1, value
    return len(points) - 2, len(points) - 1, points[-1]


def bilinear_interpolate(table: TableData, x0: float, y0: float) -> float:
    i1, i2, x = locate_bounds(table.index_1, x0)
    j1, j2, y = locate_bounds(table.index_2, y0)

    x1 = table.index_1[i1]
    x2 = table.index_1[i2]
    y1 = table.index_2[j1]
    y2 = table.index_2[j2]

    t11 = table.values[i1][j1]
    t12 = table.values[i1][j2]
    t21 = table.values[i2][j1]
    t22 = table.values[i2][j2]

    x01 = (x - x1) / (x2 - x1)
    x20 = (x2 - x) / (x2 - x1)
    y01 = (y - y1) / (y2 - y1)
    y20 = (y2 - y) / (y2 - y1)

    return x20 * y20 * t11 + x20 * y01 * t12 + x01 * y20 * t21 + x01 * y01 * t22


def parse_lib_and_eval(lib_path: Path, transition: float, fanout_load: float) -> List[ArcResult]:
    results: List[ArcResult] = []
    stack: List[str] = []

    current_cell: Optional[str] = None
    current_pin: Optional[str] = None
    current_arc: Optional[ArcResult] = None

    active_table_name: Optional[str] = None
    active_index_1: Optional[List[float]] = None
    active_index_2: Optional[List[float]] = None
    collecting_values = False
    values_lines: List[str] = []

    with lib_path.open("r", encoding="utf-8") as f:
        for raw in f:
            line = raw.rstrip("\n")

            if collecting_values:
                values_lines.append(line)
                if ");" in line:
                    collecting_values = False
                continue

            block_match = BLOCK_RE.match(line)
            if block_match:
                block_name = block_match.group(1)
                block_arg = (block_match.group(2) or "").strip().strip('"')
                stack.append(block_name)

                if block_name == "cell":
                    current_cell = block_arg
                elif block_name == "pin":
                    current_pin = block_arg
                elif block_name == "timing":
                    current_arc = ArcResult(
                        cell=current_cell or "",
                        to_pin=current_pin or "",
                        related_pin="",
                        sdf_cond="",
                        cell_rise=None,
                        cell_fall=None,
                    )
                elif block_name in ("cell_rise", "cell_fall"):
                    active_table_name = block_name
                    active_index_1 = None
                    active_index_2 = None
                    values_lines = []
                continue

            rel_match = RELATED_PIN_RE.match(line)
            if rel_match and current_arc is not None:
                current_arc.related_pin = rel_match.group(1)
                continue
            sdf_match = SDF_COND_RE.match(line)
            if sdf_match and current_arc is not None:
                current_arc.sdf_cond = (sdf_match.group(1) or sdf_match.group(2) or "").strip()
                continue

            if active_table_name:
                idx_match = INDEX_RE.match(line)
                if idx_match:
                    idx_no = idx_match.group(1)
                    idx_values = parse_float_list(idx_match.group(2))
                    if idx_no == "1":
                        active_index_1 = idx_values
                    else:
                        active_index_2 = idx_values
                    continue

                if "values" in line and "(" in line:
                    values_lines = [line]
                    collecting_values = not (");" in line)
                    if not collecting_values:
                        table_values = parse_values_rows(values_lines)
                        if active_index_1 and active_index_2 and current_arc is not None:
                            table = TableData(active_index_1, active_index_2, table_values)
                            value = bilinear_interpolate(table, transition, fanout_load)
                            if active_table_name == "cell_rise":
                                current_arc.cell_rise = value
                            else:
                                current_arc.cell_fall = value
                    continue

            close_count = line.count("}")
            for _ in range(close_count):
                if not stack:
                    break
                ended = stack.pop()

                if ended in ("cell_rise", "cell_fall"):
                    if active_table_name == ended and values_lines and current_arc is not None:
                        table_values = parse_values_rows(values_lines)
                        if active_index_1 and active_index_2:
                            table = TableData(active_index_1, active_index_2, table_values)
                            value = bilinear_interpolate(table, transition, fanout_load)
                            if ended == "cell_rise":
                                current_arc.cell_rise = value
                            else:
                                current_arc.cell_fall = value
                    active_table_name = None
                    active_index_1 = None
                    active_index_2 = None
                    values_lines = []
                    collecting_values = False

                elif ended == "timing":
                    if current_arc is not None and current_arc.related_pin:
                        results.append(current_arc)
                    current_arc = None

                elif ended == "pin":
                    current_pin = None

                elif ended == "cell":
                    current_cell = None

    return results


def write_csv(
    path: Path,
    data: List[ArcResult],
    transition: float,
    fanout_load: float,
) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "cell",
                "related_pin",
                "to_pin",
                "sdf_cond",
                "cell_rise",
                "cell_fall",
                "cell_avg",
                "transition",
                "fanout_load",
            ]
        )
        for row in data:
            cell_avg: Optional[float] = None
            if row.cell_rise is not None and row.cell_fall is not None:
                cell_avg = (row.cell_rise + row.cell_fall) / 2.0
            writer.writerow(
                [
                    row.cell,
                    row.related_pin,
                    row.to_pin,
                    row.sdf_cond,
                    "" if row.cell_rise is None else f"{row.cell_rise:.6f}",
                    "" if row.cell_fall is None else f"{row.cell_fall:.6f}",
                    "" if cell_avg is None else f"{cell_avg:.6f}",
                    f"{transition:.6f}",
                    f"{fanout_load:.6f}",
                ]
            )


def filter_results(
    data: List[ArcResult],
    cells: Optional[List[str]],
    from_pins: Optional[List[str]],
    to_pins: Optional[List[str]],
) -> List[ArcResult]:
    filtered: List[ArcResult] = []
    cell_set = set(cells or [])
    from_pin_set = set(from_pins or [])
    to_pin_set = set(to_pins or [])
    for arc in data:
        if cell_set and arc.cell not in cell_set:
            continue
        if from_pin_set and arc.related_pin not in from_pin_set:
            continue
        if to_pin_set and arc.to_pin not in to_pin_set:
            continue
        filtered.append(arc)
    return filtered


def parse_multi_values(raw: Optional[str]) -> Optional[List[str]]:
    if not raw:
        return None
    values = [x.strip() for x in raw.split(",") if x.strip()]
    return values or None


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Parse .lib timing arcs and compute cell_rise/cell_fall by bilinear interpolation."
    )
    parser.add_argument("--lib", required=True, help="Path to Liberty .lib file")
    parser.add_argument("--transition", type=float, help="Input transition (index_1 domain)")
    parser.add_argument("--fanout-load", type=float, help="Output fanout load (index_2 domain)")
    parser.add_argument("--output", default="timing_results.csv", help="CSV output path")
    parser.add_argument(
        "--example-cell",
        default="A2O1A1Ixp33_ASAP7_75t_L",
        help="Cell name used for highlighted example print",
    )
    parser.add_argument("--example-from-pin", default="A1", help="Related/input pin for highlighted example")
    parser.add_argument("--example-to-pin", default="Y", help="Output pin for highlighted example")
    parser.add_argument(
        "--filter-cell",
        help="Only keep arcs in these cells, comma-separated (e.g. CELL1,CELL2)",
    )
    parser.add_argument(
        "--filter-from-pin",
        help="Only keep arcs with these related/input pins, comma-separated (e.g. A1,A2)",
    )
    parser.add_argument(
        "--filter-to-pin",
        help="Only keep arcs with these output pins, comma-separated (e.g. Y,ZN)",
    )
    args = parser.parse_args()

    if args.transition is None:
        args.transition = float(input("请输入 transition: ").strip())
    if args.fanout_load is None:
        args.fanout_load = float(input("请输入 fanout_load: ").strip())

    lib_path = Path(args.lib)
    if not lib_path.exists():
        raise FileNotFoundError(f"Lib file not found: {lib_path}")

    results = parse_lib_and_eval(lib_path, args.transition, args.fanout_load)
    filter_cells = parse_multi_values(args.filter_cell)
    filter_from_pins = parse_multi_values(args.filter_from_pin)
    filter_to_pins = parse_multi_values(args.filter_to_pin)
    filtered_results = filter_results(results, filter_cells, filter_from_pins, filter_to_pins)
    output_path = Path(args.output)
    write_csv(
        output_path,
        filtered_results,
        args.transition,
        args.fanout_load,
    )

    print(f"Parsed arcs: {len(results)}")
    print(f"Filtered arcs: {len(filtered_results)}")
    print("Per-row average column exported: cell_avg=(cell_rise+cell_fall)/2")
    print(f"CSV written: {output_path.resolve()}")

    found_example = False
    for arc in filtered_results:
        if (
            arc.cell == args.example_cell
            and arc.related_pin == args.example_from_pin
            and arc.to_pin == args.example_to_pin
        ):
            print(
                f"Example {arc.cell} ({arc.related_pin} -> {arc.to_pin}): "
                f"cell_rise={arc.cell_rise:.6f}, cell_fall={arc.cell_fall:.6f}"
            )
            found_example = True
            break

    if not found_example:
        print("Example arc not found in parsed results.")


if __name__ == "__main__":
    main()
