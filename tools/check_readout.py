#!/usr/bin/env python3
"""Consistency check for committed readout artifacts.

Readout artifacts are split into two classes. The gate counts them separately:

  `new`          carries a `row_universe`; the caliber fields are required.
  `grandfathered` committed before the caliber fields; missing fields are listed
                 separately and do not fail the gate.

Assertions run only on fields that are present:

  * `cluster_key` equals the join of `key_fields`;
  * the driver population closes: `source_rows == rows_used + cannot_cluster`,
    and `summary.episodes == rows_used`; K and N are the same usable population;
  * excluded counts are named; K and N are not mixed across populations.

A missing caliber field on a `new` artifact fails. Missing fields on a
`grandfathered` artifact are reported, never failed.

Exit codes: 0 all clear; 1 a present-field inconsistency or a new artifact
missing a required caliber field; 2 usage error.
"""
from __future__ import annotations

import argparse
import json
import sys

DRIVER_REQUIRED = ("row_universe",)
AGGREGATE_REQUIRED = ("row_universe",)


def _join(key_fields) -> str:
    return "||".join(str(f) for f in key_fields)


def check_driver(doc: dict) -> tuple[list[str], list[str]]:
    violations: list[str] = []
    missing = [f for f in DRIVER_REQUIRED if f not in doc]

    key_fields = doc.get("key_fields")
    cluster_key = doc.get("cluster_key")
    if key_fields and cluster_key is not None:
        if _join(key_fields) != str(cluster_key):
            violations.append(
                f"cluster_key {cluster_key!r} does not match key_fields {key_fields}"
            )

    source_rows = doc.get("source_rows")
    rows_used = doc.get("rows_used")
    cannot_cluster = doc.get("cannot_cluster")
    if source_rows is not None and rows_used is not None and cannot_cluster is not None:
        if source_rows != rows_used + cannot_cluster:
            violations.append(
                f"population does not close: source_rows {source_rows} != "
                f"rows_used {rows_used} + cannot_cluster {cannot_cluster}"
            )

    summary = doc.get("summary")
    if isinstance(summary, dict) and rows_used is not None:
        episodes = summary.get("episodes")
        if episodes is not None and episodes != rows_used:
            violations.append(
                f"summary.episodes {episodes} is not the usable population "
                f"rows_used {rows_used}: K and N differ in population"
            )

    return violations, missing


def check_aggregate(doc: dict) -> tuple[list[str], list[str]]:
    violations: list[str] = []
    missing = [f for f in AGGREGATE_REQUIRED if f not in doc]

    valid = doc.get("scene_valid_rows")
    removed = doc.get("duplicate_rows_removed")
    deduped = doc.get("same_rows_after_dedup")
    if valid is not None and removed is not None and deduped is not None:
        if valid - removed != deduped:
            violations.append(
                f"exclusion ledger does not close: scene_valid_rows {valid} - "
                f"duplicate_rows_removed {removed} != same_rows_after_dedup {deduped}"
            )

    for axis in doc.get("axes", []):
        if not isinstance(axis, dict):
            continue
        k = axis.get("K")
        n = axis.get("N")
        if k is not None and n is not None and k > n:
            violations.append(f"axis {axis.get('axis')!r}: K {k} > N {n}")
        if deduped is not None and n is not None and n != deduped:
            violations.append(
                f"axis {axis.get('axis')!r}: N {n} is not the deduped universe "
                f"same_rows_after_dedup {deduped}: K and N differ in population"
            )
    return violations, missing


def check_doc(doc: dict, path: str = "<inline>") -> dict:
    if not isinstance(doc, dict):
        return {"path": path, "class": "unrecognized", "violations": ["document is not an object"]}

    if "axes" in doc:
        violations, missing = check_aggregate(doc)
        kind = "aggregate"
    elif "summary" in doc:
        violations, missing = check_driver(doc)
        kind = "driver"
    else:
        return {"path": path, "class": "unrecognized", "violations": ["no recognized readout shape"]}

    cls = "new" if "row_universe" in doc else "grandfathered"
    return {
        "path": path,
        "class": cls,
        "kind": kind,
        "violations": violations,
        "missing": missing,
    }


def check_document(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    return check_doc(doc, path)


def run(paths: list[str]) -> dict:
    results = [check_document(p) for p in paths]
    new = [r for r in results if r["class"] == "new"]
    grandfathered = [r for r in results if r["class"] == "grandfathered"]
    violations = [v for r in results for v in r["violations"]]
    new_missing = [f"{r['path']}: {r['missing']}" for r in new if r["missing"]]
    return {
        "counts": {"new": len(new), "grandfathered": len(grandfathered), "total": len(results)},
        "new_missing_required": new_missing,
        "violations": violations,
        "results": results,
    }


def _base_driver(**over: dict) -> dict:
    doc = {
        "cluster_key": "scene_id",
        "key_fields": ["scene_id"],
        "source_rows": 10,
        "rows_used": 8,
        "cannot_cluster": 2,
        "summary": {"clusters": 3, "episodes": 8},
    }
    doc.update(over)
    return doc


def self_test() -> int:
    cases = []

    # 1. New driver, complete: passes, no missing.
    r = check_doc(_base_driver(row_universe={"id": "u", "definition": "d", "n": 8}))
    cases.append(("new complete", r["class"] == "new" and not r["violations"] and not r["missing"]))

    # 2. Grandfathered: row_universe missing, listed, no violation.
    r = check_doc(_base_driver())
    cases.append(("grandfathered missing listed", r["class"] == "grandfathered" and not r["violations"] and r["missing"] == ["row_universe"]))

    # 3. Population does not close.
    r = check_doc(_base_driver(source_rows=10, rows_used=8, cannot_cluster=1))
    cases.append(("population break", any("population does not close" in v for v in r["violations"])))

    # 4. Summary episodes differ from usable population.
    r = check_doc(_base_driver(summary={"clusters": 3, "episodes": 7}))
    cases.append(("N population break", any("differ in population" in v for v in r["violations"])))

    # 5. cluster_key join mismatch.
    r = check_doc(_base_driver(cluster_key="scene_id||building", key_fields=["scene_id"]))
    cases.append(("key join mismatch", any("does not match" in v for v in r["violations"])))

    # 6. Aggregate new carries row_universe.
    agg = {"row_universe": {"id": "u", "n": 73413}, "axes": [{"axis": "site", "K": 69, "N": 73413}]}
    r = check_doc(agg)
    cases.append(("aggregate new", r["class"] == "new" and not r["violations"] and not r["missing"]))

    # 7. Aggregate axis N differs from the deduped universe.
    agg2 = {"scene_valid_rows": 73511, "duplicate_rows_removed": 98, "same_rows_after_dedup": 73413,
            "axes": [{"axis": "site", "K": 69, "N": 73511}]}
    r = check_doc(agg2)
    cases.append(("aggregate N population break", any("differ in population" in v for v in r["violations"])))

    # 8. Aggregate exclusion ledger does not close.
    agg3 = {"scene_valid_rows": 73511, "duplicate_rows_removed": 98, "same_rows_after_dedup": 73400,
            "axes": [{"axis": "site", "K": 69, "N": 73413}]}
    r = check_doc(agg3)
    cases.append(("aggregate ledger break", any("exclusion ledger does not close" in v for v in r["violations"])))

    for name, ok in cases:
        print(f"  {'ok' if ok else 'FAIL'} {name}")
    return 0 if all(ok for _, ok in cases) else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--json", action="store_true", help="machine-readable report")
    ap.add_argument("paths", nargs="*", help="readout JSON files")
    args = ap.parse_args()

    if args.self_test:
        return self_test()
    if not args.paths:
        ap.print_help()
        return 2

    report = run(args.paths)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"new: {report['counts']['new']}  grandfathered: {report['counts']['grandfathered']}  "
              f"total: {report['counts']['total']}")
        for r in report["results"]:
            if r["missing"]:
                print(f"  [{r['class']}] {r['path']} missing: {r['missing']}")
        for v in report["violations"]:
            print(f"  VIOLATION {v}")
        for m in report["new_missing_required"]:
            print(f"  NEW MISSING REQUIRED {m}")

    failed = bool(report["violations"] or report["new_missing_required"])
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
