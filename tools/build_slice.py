#!/usr/bin/env python3
"""Offline replay: turn an existing committed readout into a slice conforming to the
DSR cluster-identity segment.

This is a reference implementation of the slice profile in `schema/slice/README.md`.
It does not collect episodes or touch a harness; it reads a committed driver readout
and emits the DSR cluster-identity segment alongside pointers to the ERS report,
eval_log_min snapshot, and Croissant/RO-Crate provenance segments.

The emitted document conforms to the DSR cluster-identity segment schema; it does not
claim to satisfy the full four-segment record contract (the report, snapshot and
provenance segments are referenced, not re-declared here).

The DSR segment is validated against `schema/slice/dsr-cluster-identity.schema.json`.
Exit codes: 0 ok; 1 validation failed or self-test failed; 2 usage error.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEGMENT_SCHEMA = ROOT / "schema" / "slice" / "dsr-cluster-identity.schema.json"

# Profile tokens. The slice profile token and the cluster-identity segment token are
# distinct; this mapping is the single source that binds them.
PROFILE_SLICE = "eeo-slice/0.1"
PROFILE_SEGMENT = "dsr-cluster-identity/0.1"

SNAPSHOT_REFERENCE = "eval_log_min"
ERS_REPORT_PROFILE = "ers-report.schema.json"
ERS_STANDARD = "EEO-ERS"
ERS_VERSION = "1.0.1"
ERS_VERSION_DOI = "10.5281/zenodo.25683788"
PROVENANCE_REFERENCES = ["croissant-1.1", "ro-crate/workflow-run-crate"]

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

# Axes whose tie-break block has not been lifted. While listed here, a slice
# carrying this cluster_key is rejected outright, regardless of whether its own
# tie_break status field is flagged. This is the structured fallback until
# records carry a readout artifact pointer; once that exists, the gate can
# resolve status through the pointer and keep this set as a backstop.
#
# Reason pointer: the task_text reconciliation note in
# research/v0.6/variance-probe/2026-11-26-g3-single-source/README.md.
# Removal condition: the building||current_task per-cluster reconciliation
# closes and the decision to lift the block is recorded in the record ledger;
# removal is a recorded decision, not a silent deletion of this constant.
BLOCKED_CLUSTER_KEYS = frozenset({"building||current_task"})
BLOCKED_AXIS_POLICY = {
    "reason_pointer": (
        "research/v0.6/variance-probe/2026-11-26-g3-single-source/README.md "
        "(task_text K=2,432 vs 2,376 reconciliation unclosed)"
    ),
    "removal_condition": (
        "the building||current_task per-cluster reconciliation closes and the "
        "block-lifting decision is recorded in the record ledger"
    ),
}


def derive_key_fields(cluster_key: str) -> list[str]:
    return cluster_key.split("||")


def _same_universe(readout: dict) -> bool:
    source_rows = readout.get("source_rows")
    rows_used = readout.get("rows_used")
    cannot = readout.get("cannot_cluster", 0)
    episodes = readout.get("summary", {}).get("episodes")
    if source_rows is None or rows_used is None or episodes is None:
        return False
    return source_rows == rows_used + cannot and episodes == rows_used


def _load_manifest_digests(manifest: str | None) -> dict[str, str]:
    digests: dict[str, str] = {}
    if not manifest:
        return digests
    for line in open(manifest, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        digest, rel = line.split("  ", 1)
        digests[os.path.basename(rel.lstrip("./"))] = digest
    return digests


def build_cluster_identity(readout: dict, universe: dict,
                          tie_break: dict | None, key_source: dict,
                          upstream: dict | None) -> dict:
    key_fields = derive_key_fields(readout["cluster_key"])
    cannot = readout.get("cannot_cluster", 0)
    ident: dict = {
        "segment": "dsr.cluster_identity",
        "key_fields": key_fields,
        "cluster_key": readout["cluster_key"],
        "key_source": key_source,
        "row_universe": {
            "id": universe["id"],
            "definition": universe.get("definition", ""),
            "n": universe["n"],
        },
        "tie_break": tie_break or {"status": "not_required"},
        "unclusterable": {
            "count": cannot,
            "basis": ("rows with an empty or missing cluster key dropped at corpus read; "
                      "this count is scoped to the row_universe above"),
            "k_and_n_same_universe": _same_universe(readout),
        },
        "declarations": {
            "per_trial_rows": {
                "state": "declared_missing",
                "note": "aggregate-exact artifact; no per-episode rows released",
            }
        },
    }
    if upstream:
        ident["unclusterable"]["upstream_exclusions"] = upstream
    return ident


def build_slice(readout: dict, universe: dict, *, snapshot_state: str,
                provenance_state: str, tie_break: dict | None = None,
                key_source: dict | None = None, upstream: dict | None = None,
                status_note: str = "unreviewed_draft_in_repo") -> dict:
    return {
        "slice_profile": PROFILE_SLICE,
        "profiles": {"slice": PROFILE_SLICE, "cluster_identity": PROFILE_SEGMENT},
        "status": status_note,
        "report": {
            "profile": ERS_REPORT_PROFILE,
            "anchor": {
                "state": "declared",
                "standard": ERS_STANDARD,
                "version": ERS_VERSION,
                "doi": ERS_VERSION_DOI,
                "note": ("Report profile cited by name; this slice has not been run through "
                         "the ERS validator. The followed standard version and its version "
                         "DOI are recorded; the mutable Pages URL is not used as an anchor."),
            },
            "release": {"id": readout.get("label")},
        },
        "snapshot": {
            "reference": SNAPSHOT_REFERENCE,
            "state": snapshot_state,
            "reason": "aggregate-exact readout; no per-attempt seed or init_state_digest released",
        },
        "provenance": {
            "references": PROVENANCE_REFERENCES,
            "state": provenance_state,
        },
        "cluster_identity": build_cluster_identity(
            readout, universe, tie_break, key_source or {}, upstream),
    }


def validate_slice(slice_doc: dict) -> list[str]:
    violations: list[str] = []
    try:
        import jsonschema
    except ImportError:
        return ["jsonschema: skipped (package not installed)"]

    schema = json.load(open(SEGMENT_SCHEMA, encoding="utf-8"))
    try:
        jsonschema.validate(slice_doc["cluster_identity"], schema)
    except Exception as exc:  # jsonschema.ValidationError
        violations.append(f"cluster_identity: {exc.message}")

    ident = slice_doc["cluster_identity"]
    if "||".join(ident["key_fields"]) != ident["cluster_key"]:
        violations.append("cluster_key does not match join of key_fields")

    if ident.get("cluster_key") in BLOCKED_CLUSTER_KEYS:
        violations.append(
            f"cluster_key {ident['cluster_key']!r} is on a blocked axis; while its "
            f"tie-break block stands this readout cannot enter an issuance path "
            f"({BLOCKED_AXIS_POLICY['reason_pointer']}). The block lifts only when "
            f"{BLOCKED_AXIS_POLICY['removal_condition']}.")

    uncl = ident.get("unclusterable", {})
    if uncl.get("k_and_n_same_universe") is not True:
        violations.append("k_and_n_same_universe must be true: K and N are not over the same "
                           "remaining population; a mixed-population ledger is a hard failure")

    ks = ident.get("key_source", {})
    if ks.get("state") == "declared":
        if not ks.get("artifact"):
            violations.append("key_source.declared carries no artifact pointer")
        if ks.get("digest") and not SHA256_RE.fullmatch(ks["digest"]):
            violations.append("key_source.digest is not a 64-char sha256 hex digest")

    tb = ident.get("tie_break", {})
    if tb.get("status") == "applied" and tb.get("rule") is None and not tb.get("note"):
        violations.append("tie_break.applied needs a rule, or a note stating the rule is "
                          "not evidenced from the released artifact")
    if tb.get("status") == "blocked":
        violations.append("tie_break.blocked: the conflict set cannot be reconciled from the "
                          "released artifact; this readout is retained as blocked and cannot "
                          "enter an issuance path")

    if slice_doc["snapshot"]["state"] not in {"declared", "declared_missing", "undeclared"}:
        violations.append("snapshot state is not one of the three declared states")
    if slice_doc["provenance"]["state"] not in {"declared", "declared_missing", "undeclared"}:
        violations.append("provenance state is not one of the three declared states")
    return violations


def _load(path: str) -> dict:
    return json.load(open(path, encoding="utf-8"))


def _self_test() -> int:
    cases = []

    def _mk_readout(**over) -> dict:
        base = {
            "label": "single_source_site",
            "input": "site_corpus.csv.gz",
            "cluster_key": "scene_id",
            "source_rows": 73413,
            "rows_used": 73413,
            "cannot_cluster": 0,
            "summary": {"clusters": 69, "episodes": 73413},
        }
        base.update(over)
        return base

    universe = {"id": "single_source_rows", "definition": "six-column single-source table", "n": 73413}
    key_source = {"state": "declared", "artifact": "site_corpus.csv.gz",
                  "revision": None, "digest": "7" * 64}
    upstream = {"ledger": "row-universes.json",
                "note": "missing/negative scene key and duplicate-uuid exclusions are booked "
                        "there; count covers only this corpus-read layer."}

    # 1. Complete driver readout, aggregate-exact snapshot declared_missing.
    s = build_slice(_mk_readout(), universe, snapshot_state="declared_missing",
                    provenance_state="undeclared", key_source=key_source, upstream=upstream)
    v = validate_slice(s)
    cases.append(("complete slice valid", not v))
    cases.append(("snapshot declared_missing", s["snapshot"]["state"] == "declared_missing"))
    cases.append(("K/N same universe", s["cluster_identity"]["unclusterable"]["k_and_n_same_universe"] is True))
    cases.append(("key_source carries artifact and digest",
                  s["cluster_identity"]["key_source"]["artifact"] == "site_corpus.csv.gz"
                  and bool(s["cluster_identity"]["key_source"]["digest"])))
    cases.append(("upstream ledger referenced",
                  s["cluster_identity"]["unclusterable"]["upstream_exclusions"]["ledger"] == "row-universes.json"))

    # 2. Blocked tie-break is retained as an artifact but flagged non-issuable (hard failure).
    s2 = build_slice(_mk_readout(cluster_key="building||current_task"), universe,
                     snapshot_state="declared_missing", provenance_state="undeclared",
                     key_source=key_source, upstream=upstream,
                     tie_break={"status": "blocked", "rule": "first", "note": "2,432 vs 2,418 unreconciled"})
    v2 = validate_slice(s2)
    cases.append(("blocked tie-break retained but non-issuable",
                   s2["cluster_identity"]["tie_break"]["status"] == "blocked"
                   and any("blocked" in x for x in v2)))

    # 2b. The blocked-axis key is rejected even when its own tie_break status is
    # not flagged blocked: the frozen blocked-key set is the backstop.
    s2b = build_slice(_mk_readout(cluster_key="building||current_task"), universe,
                      snapshot_state="declared_missing", provenance_state="undeclared",
                      key_source=key_source, upstream=upstream,
                      tie_break={"status": "applied", "rule": "first",
                                 "note": "not marked blocked, but the axis key is frozen"})
    v2b = validate_slice(s2b)
    cases.append(("blocked-axis cluster_key rejected without a blocked tie-break flag",
                   any("blocked axis" in x for x in v2b)))

    # 3. Ledger that still counts excluded rows in N: same-universe False is a hard failure.
    bad = _mk_readout(source_rows=73511, rows_used=73413, cannot_cluster=98,
                      summary={"clusters": 69, "episodes": 73511})
    s3 = build_slice(bad, universe, snapshot_state="declared_missing", provenance_state="undeclared",
                     key_source=key_source, upstream=upstream)
    v3 = validate_slice(s3)
    cases.append(("mixed-population ledger rejected",
                  s3["cluster_identity"]["unclusterable"]["k_and_n_same_universe"] is False
                  and any("same_universe" in x for x in v3)))

    # 4. join mismatch is caught by validator.
    s4 = build_slice(_mk_readout(), universe, snapshot_state="declared_missing",
                     provenance_state="undeclared", key_source=key_source, upstream=upstream)
    s4["cluster_identity"]["cluster_key"] = "scene_id||building"
    v4 = validate_slice(s4)
    cases.append(("join mismatch caught", any("cluster_key" in x for x in v4)))

    # 5. Declared key_source without a digest is allowed only when digest is omitted; a bad digest fails.
    s5 = build_slice(_mk_readout(), universe, snapshot_state="declared_missing",
                     provenance_state="undeclared",
                     key_source={"state": "declared", "artifact": "site_corpus.csv.gz", "digest": "zz"})
    v5 = validate_slice(s5)
    cases.append(("bad digest caught", any("digest" in x for x in v5)))

    for name, ok in cases:
        print(f"  {'ok' if ok else 'FAIL'} {name}")
    return 0 if all(ok for _, ok in cases) else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--validate", help="validate an existing slice JSON and exit")
    ap.add_argument("--readout", help="committed driver readout JSON")
    ap.add_argument("--universes", help="row-universes JSON")
    ap.add_argument("--universe-id", help="id of the named universe in --universes")
    ap.add_argument("--manifest", help="SHA256SUMS manifest resolving the key-source artifact digest")
    ap.add_argument("--universe-ledger", help="pointer to the row-universe ledger booking upstream exclusions")
    ap.add_argument("--out", help="write slice JSON to this path")
    ap.add_argument("--snapshot", choices=["declared", "declared_missing", "undeclared"],
                    default="declared_missing")
    ap.add_argument("--provenance", choices=["declared", "declared_missing", "undeclared"],
                    default="undeclared")
    ap.add_argument("--tie-break-status", choices=["not_required", "applied", "blocked"])
    ap.add_argument("--tie-break-rule", default=None)
    ap.add_argument("--tie-break-note", default=None)
    args = ap.parse_args()

    if args.self_test:
        return _self_test()
    if args.validate:
        violations = validate_slice(_load(args.validate))
        for v in violations:
            print(f"VIOLATION {v}")
        return 1 if violations else 0
    if not (args.readout and args.universes and args.universe_id and args.out):
        ap.print_help()
        return 2

    readout = _load(args.readout)
    universes = _load(args.universes)["universes"]
    raw = universes[args.universe_id]
    universe = {"id": args.universe_id, "definition": raw.get("definition", ""), "n": raw["count"]}

    digests = _load_manifest_digests(args.manifest)
    artifact = readout.get("input")
    key_source = {"state": "declared", "artifact": artifact, "revision": None}
    if artifact and artifact in digests:
        key_source["digest"] = digests[artifact]

    upstream = None
    if args.universe_ledger:
        upstream = {
            "ledger": os.path.basename(args.universe_ledger),
            "note": ("Missing/negative scene key and duplicate-uuid rows are booked in this "
                     "ledger; the unclusterable count covers only this corpus-read layer."),
        }

    tie_break = None
    if args.tie_break_status:
        tie_break = {"status": args.tie_break_status, "rule": args.tie_break_rule}
        if args.tie_break_note:
            tie_break["note"] = args.tie_break_note

    slice_doc = build_slice(readout, universe, snapshot_state=args.snapshot,
                            provenance_state=args.provenance, tie_break=tie_break,
                            key_source=key_source, upstream=upstream)
    violations = validate_slice(slice_doc)
    if violations:
        for v in violations:
            print(f"VIOLATION {v}")
        return 1

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(slice_doc, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print(f"slice written: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
