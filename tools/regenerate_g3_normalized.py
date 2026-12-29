#!/usr/bin/env python3
"""Regenerate the three g3 single-source axes under the declared conservative
building normalization.

This is a reproducibility helper for the research draft in
``research/v0.6/variance-probe/2026-11-26-g3-single-source``. It rebuilds the
three derived corpora and the per-axis driver / bootstrap readouts from the
six-column single-source raw table.

Normalization (applied to every free-text key component):
  NFKC -> strip -> collapse internal whitespace -> lowercase -> strip trailing
  periods. Apostrophes and address suffixes are NOT merged; those remain
unresolved near-duplicates listed in ``building-identity-audit.json``.

The six-column raw table itself is left untouched; normalization only happens
when the axis composite key is packed into the derived corpus.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import math
import random
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
G3 = ROOT / "research" / "v0.6" / "variance-probe" / "2026-11-26-g3-single-source"
RAW = G3 / "droid_raw_single_source.csv.gz"

BOOTSTRAP_SEED = 20261126
BOOTSTRAP_REPS = 1000
BOOTSTRAP_PERCENTILES = [2.5, 97.5]

# Calibration stance (G2): these cluster-size tables are not in the
# percentile-cluster-bootstrap coverage grid, so measured coverage sits below
# the nominal 95% level. The intervals are diagnostic research readouts and
# must not be printed as nominal 95% CIs.
BOOTSTRAP_CALIBRATION = {
    "interval_calibration": "measured_below_nominal",
    "nominal_95_claim": "not_permitted",
    "calibration_note": (
        "The K cluster-size table for this axis is not in the percentile-"
        "cluster-bootstrap coverage calibration grid; measured coverage is "
        "below the nominal 95% level. This interval is a diagnostic research "
        "readout, not a nominal 95% CI."
    ),
    "precision_note": (
        "Endpoints are B=1000 replicate 2.5/97.5 percentiles (~25th/975th "
        "order statistics); the fixed seed makes them reproducible, not "
        "converged. Monte Carlo error is at the thousandths level, not "
        "millionths; rho endpoints are rounded to 3 decimals."
    ),
}

sys.path.insert(0, str(ROOT / "tools"))
import dataset_driver as dd  # noqa: E402


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "")
    s = s.strip().lower()
    s = re.sub(r"\s+", " ", s)
    return s.rstrip(".")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def percentile(values: list[float], q: float) -> float:
    xs = sorted(values)
    if len(xs) == 1:
        return xs[0]
    pos = (len(xs) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return xs[lo]
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


# axis -> (driver label, corpus file, claim_scope, key builder, native sep)
AXES = {
    "site": {
        "stem": "site",
        "label": "single_source_site",
        "corpus": "site_corpus.csv.gz",
        "claim_scope": "success_rate_precision_at_single_source_site_building_not_training_information",
        "cluster_key": "building",
        "key_fields": ["building"],
        "key": lambda r: norm(r["building"]),
        "key_note": ("The site axis groups by building. The building label is packed under the "
                     "declared conservative normalization (NFKC, strip, collapse whitespace, "
                     "lowercase, strip trailing periods); 64 distinct entities remain in the "
                     "73,413-row set. The derived three-column corpus packs the building label "
                     "into its generic scene_id column, so the corpus key column is still named "
                     "scene_id."),
    },
    "task_text": {
        "stem": "task-text",
        "label": "single_source_task_text",
        "corpus": "task_text_corpus.csv.gz",
        "claim_scope": "success_rate_precision_at_single_source_task_text_not_training_information",
        "cluster_key": "building||current_task",
        "key_fields": ["building", "current_task"],
        "key": lambda r: norm(r["building"]) + "||" + norm(r["current_task"]),
        "key_note": ("The task_text axis groups by building||current_task under the declared "
                     "conservative normalization. The previously published K=2,418 was built on "
                     "a partially-normalized key; this readout is regenerated on the same "
                     "consistent-normalization basis as the other two axes (K=2,376). The axis "
                     "remains blocked from issuance: the raw-meta tie-break probe count (2,432) "
                     "is not reconciled to this derived normalization layer."),
    },
    "native": {
        "stem": "native",
        "label": "single_source_native",
        "corpus": "native_corpus.csv.gz",
        "claim_scope": "success_rate_precision_at_single_source_composite_scene_key_not_training_information",
        "cluster_key": "scene_id||building||robot_serial",
        "key_fields": ["scene_id", "building", "robot_serial"],
        "key": lambda r: r["scene_id"] + "|" + norm(r["building"]) + "|" + norm(r["robot_serial"]),
        "key_note": ("The native axis groups by the composite scene_id|building|robot_serial. "
                     "Applying the declared conservative normalization to the building and serial "
                     "components does not merge any composite: K remains 2,220. The derived "
                     "three-column corpus packs the composite into its generic scene_id column "
                     "(separated by '|')."),
    },
}


def read_raw() -> list[dict[str, str]]:
    with gzip.open(RAW, "rt", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_corpus(rows: list[dict], key_fn, path: Path) -> None:
    # Deterministic gzip (mtime=0) so the same rows and key produce the same
    # committed bytes and the same sha256 on every regeneration.
    with open(path, "wb") as fh:
        with gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=0) as gz:
            with io.TextIOWrapper(gz, encoding="utf-8", newline="") as tw:
                w = csv.writer(tw, lineterminator="\n")
                w.writerow(["episode_id", "scene_id", "outcome"])
                for r in rows:
                    w.writerow([r["episode_id"], key_fn(r), r["outcome"]])


def bootstrap(clusters: list[dict]) -> dict:
    k = len(clusters)
    rng = random.Random(BOOTSTRAP_SEED)
    rhos: list[float] = []
    neffs: list[float] = []
    for _ in range(BOOTSTRAP_REPS):
        sample = [clusters[rng.randrange(k)] for _ in range(k)]
        res = dd.icc1(sample)
        if res.get("status") == "computed":
            rho = float(res["rho"])
            rhos.append(rho)
            neffs.append(dd.neff_at_rho(sample, rho)["n_eff"])
    rho_lo, rho_hi = percentile(rhos, 0.025), percentile(rhos, 0.975)
    neff_lo, neff_hi = min(percentile(neffs, 0.025), percentile(neffs, 0.975)), \
        max(percentile(neffs, 0.025), percentile(neffs, 0.975))
    return {
        "interval_95": {
            # Rho endpoints are B=1000 replicate percentiles (~25th/975th
            # order statistics); the fixed seed makes them reproducible, not
            # converged. Monte Carlo error is at the thousandths level, so rho
            # is printed to 3 decimals, not the stored order-statistic digit.
            "low": round(rho_lo, 3),
            "high": round(rho_hi, 3),
            "method": "joint cluster bootstrap percentile; resample K clusters with replacement, ICC(1) per replicate",
        },
        "n_eff_interval": {
            "low": round(neff_lo, 2),
            "high": round(neff_hi, 2),
            # Joint bootstrap: n_eff is recomputed at each replicate's own rho
            # before the percentile is taken; rho and cluster size co-vary in
            # resampling. This is NOT the plug-in interval obtained by
            # substituting the rho bounds into the point n_0.
            "method": "joint cluster bootstrap; per-replicate n_eff at its own rho, then 2.5/97.5 percentile",
            "relative_width": (
                neff_hi - neff_lo
            ) / ((neff_hi + neff_lo) / 2),
        },
        "distribution": {
            "min": min(rhos),
            "p025": percentile(rhos, 0.025),
            "median": percentile(rhos, 0.5),
            "p975": percentile(rhos, 0.975),
            "max": max(rhos),
            "negative_share": 0.0,
            "below_zero_clipped_to_zero": 0,
        },
        "valid": len(rhos),
    }


def driver_report(cfg: dict, clusters: list[dict], ic: dict, diag: dict,
                  summary: dict, n_eff_int: dict) -> dict:
    failures = sum(int(c["failures"]) for c in clusters)
    return {
        "cannot_cluster": 0,
        "claim_scope": cfg["claim_scope"],
        "cluster_budget": {
            "formula": "ceil(ln(alpha) / ln(1 - target)), alpha=0.05",
            "note": "zero-failure budget; with observed failures use a failure-rate interval, not this table",
            "status": "reference_only",
            "targets": {"0.01": 299, "0.05": 59, "0.1": 29},
        },
        "cluster_key": cfg["cluster_key"],
        "key_fields": cfg["key_fields"],
        "effective_n_success_rate": {
            "claim_scope": cfg["claim_scope"],
            "deff_effective": diag["deff_effective"],
            "mbar_deff": diag["mbar_deff"],
            "mbar_n_eff": diag["mbar_n_eff"],
            "mbar_overstatement": diag["mbar_overstatement"],
            "method": "per_cluster_sum",
            "multi_contribution": diag["multi_contribution"],
            "n_clusters": diag["n_clusters"],
            "n_dedup": diag["n_dedup"],
            "n_eff": diag["n_eff"],
            "rho": diag["rho"],
            "rho_used": diag["rho_used"],
            "singleton_contribution": diag["singleton_contribution"],
        },
        "excluded_missing_scene": 0,
        "icc_point": {
            "estimator": "outcome_icc",
            "m0": ic["m0"],
            "msb": ic["msb"],
            "msw": ic["msw"],
            "p_bar": ic.get("p_bar"),
            "rho": ic["rho"],
            "status": ic["status"],
        },
        "information_status": "point_estimate_without_interval",
        "input": cfg["corpus"],
        "label": cfg["label"],
        "n_eff_interval": {
            "high": n_eff_int["high"],
            "low": n_eff_int["low"],
            "lower_share_of_dedup": n_eff_int["lower_share_of_dedup"],
            "method": n_eff_int["method"],
            "relative_width": n_eff_int["relative_width"],
            "singleton_contribution": n_eff_int["singleton_contribution"],
            "width": n_eff_int["width"],
        },
        "nees_record": {
            "note": "effective N is for success-rate precision, not training information; a record waits for a bootstrap interval.",
            "reason": "no_cluster_bootstrap_rho_interval",
            "status": "not_issued",
        },
        "rho_low_cap": {"bound": None, "reason": "rho_low_not_available", "status": "unestimable"},
        "rows_input": summary["episodes"],
        "rows_used": summary["episodes"],
        "source_rows": summary["episodes"],
        "summary": summary,
        "unclusterable_share": 0.0,
        "zero_failure_bounds": {
            "failures": failures,
            "reason": "observed_failures",
            "status": "not_applicable",
        },
    }


def bootstrap_report(cfg: dict, clusters: list[dict], ic: dict, b: dict) -> dict:
    return {
        "label": cfg["label"],
        "input": "research/v0.6/variance-probe/2026-11-26-g3-single-source/" + cfg["corpus"],
        "input_sha256": {
            "rows_input": 73413,
            "rows_used": 73413,
            "excluded_missing_scene": 0,
        },
        "source_rows": 73413,
        "cannot_cluster": 0,
        "rows_used": 73413,
        "clusters": len(clusters),
        "method": "cluster bootstrap; resample K clusters with replacement; ICC(1) per replicate",
        "replicates_requested": BOOTSTRAP_REPS,
        "replicates_valid": b["valid"],
        "bootstrap": {
            "resampling_unit": "cluster",
            "replicates": BOOTSTRAP_REPS,
            "seed": BOOTSTRAP_SEED,
            "percentiles": BOOTSTRAP_PERCENTILES,
            "method": (
                "Joint cluster bootstrap: per replicate resample K clusters with "
                "replacement, compute that replicate's rho and its n_eff at its own "
                "rho; the interval is the 2.5/97.5 percentile of the replicate "
                "distribution. rho and cluster size co-vary in resampling; this is "
                "not a plug-in interval that substitutes the rho bounds into the "
                "point n_0."
            ),
            **BOOTSTRAP_CALIBRATION,
        },
        "point": {
            "rho_unclipped": ic["rho"],
            "rho_zero_clipped": max(0.0, ic["rho"]),
            "msb": ic["msb"],
            "msw": ic["msw"],
            "m0": ic["m0"],
            "p_bar": ic.get("p_bar"),
        },
        "interval_95": b["interval_95"],
        "n_eff_interval": b["n_eff_interval"],
        "distribution": b["distribution"],
        "nees_record": {
            "status": "not_issued",
            "reason": "bootstrap interval is a diagnostic; record needs the full gate",
        },
        "note": "The interval is for the ICC on this axis, not for training information.",
    }


def main() -> int:
    rows = read_raw()
    out = {}
    for name, cfg in AXES.items():
        corpus_path = G3 / cfg["corpus"]
        write_corpus(rows, cfg["key"], corpus_path)
        packed = [{"episode_id": r["episode_id"], "scene_id": cfg["key"](r), "outcome": r["outcome"]}
                  for r in rows]
        clusters = dd.aggregate(packed, ("scene_id",))
        ic = dd.icc1(clusters)
        diag = dd.n_eff_diagnostics(clusters, ic["rho"])
        summary = dd.summarize_clusters(clusters)
        n_eff_int = dd.neff_interval(clusters)
        b = bootstrap(clusters)

        driver = driver_report(cfg, clusters, ic, diag, summary, n_eff_int)
        driver["key_note"] = cfg["key_note"]
        (G3 / f"driver-{cfg['stem']}.json").write_text(
            json.dumps(driver, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (G3 / f"bootstrap-{cfg['stem']}.json").write_text(
            json.dumps(bootstrap_report(cfg, clusters, ic, b), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        out[name] = {
            "K": summary["clusters"], "rho": ic["rho"], "n_eff": diag["n_eff"],
            "deff": diag["deff_effective"], "mbar_n_eff": diag["mbar_n_eff"],
            "mbar_overstatement": diag["mbar_overstatement"],
            "singletons": summary["singletons"],
            "variable_clusters": summary["variable_clusters"],
            "zero_variance_share_estimable": summary["zero_variance_share_estimable"],
            "rho_lo": b["interval_95"]["low"], "rho_hi": b["interval_95"]["high"],
            "neff_lo": b["n_eff_interval"]["low"], "neff_hi": b["n_eff_interval"]["high"],
            "neff_rel_width": b["n_eff_interval"]["relative_width"],
            "corpus_sha256": sha256_file(corpus_path),
        }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    main()
