"""Expression analysis utilities.

Composes API results into DataFrames for downstream analysis.
"""

from __future__ import annotations

from typing import Literal

import pandas as pd

from multiomics_explorer.api import functions as api
from multiomics_explorer.kg.connection import GraphConnection


# ---------------------------------------------------------------------------
# Direction classification
# ---------------------------------------------------------------------------

def _classify_direction(entry: dict) -> str:
    """Classify a response_summary entry as up/down/mixed/not_responded.

    Args:
        entry: A single group's stats dict from response_summary, containing
               at minimum experiments_up and experiments_down counts.

    Returns:
        "mixed"         if both up and down experiments present
        "up"            if only up experiments present
        "down"          if only down experiments present
        "not_responded" if tested but neither up nor down
    """
    up = entry.get("experiments_up", 0) or 0
    down = entry.get("experiments_down", 0) or 0

    if up > 0 and down > 0:
        return "mixed"
    if up > 0:
        return "up"
    if down > 0:
        return "down"
    return "not_responded"


# ---------------------------------------------------------------------------
# response_matrix
# ---------------------------------------------------------------------------

_METADATA_COLS = ["gene_name", "product", "gene_category"]


def response_matrix(
    genes: list[str],
    organism: str | None = None,
    experiment_ids: list[str] | None = None,
    group_map: dict[str, str] | None = None,
    conn: GraphConnection | None = None,
    group_by: Literal["treatment_type", "experiment", "timepoint"] = "treatment_type",
    paralog_aware: bool = False,
    exclude_low_signal: bool = False,
) -> pd.DataFrame:
    """Build a pivot DataFrame of gene response directions across groups.

    Without group_map:
        Calls gene_response_profile with ``group_by`` (default
        "treatment_type"). Each column is a group key: a treatment type
        (e.g. "nitrogen"), an experiment id, or — with
        group_by="timepoint" — an ``"<experiment_id>|<time_point_order>"``
        key (gene x experiment x time point heatmap input; pair it with
        experiment_ids). Uses the API's triage lists to fill non-response
        cells. With group_by="timepoint",
        ``df.attrs["timepoints"] = {key: {experiment_id, timepoint,
        timepoint_order, timepoint_hours}}``.

    With group_map:
        Calls gene_response_profile with group_by="experiment" and
        experiment_ids=list(group_map.keys()).
        Re-aggregates per-experiment stats by summing experiments_up/experiments_down
        for experiments that share the same label in group_map.
        Experiment IDs not in group_map are ignored.
        A label with no edge for the gene gets "not_responded" when every
        one of its experiments is a significant-only table (absence = missed
        the cutoff or not detected), else "not_known" (filtered subset,
        all-detected, top_n, or an experiment not in the organism).
        group_by is ignored (always "experiment"); group_by="timepoint"
        with a group_map raises ValueError (labels span experiments with
        different time points).

    Cell values: "up", "down", "mixed", "not_responded", "not_known", and —
    only with paralog_aware=True — "paralog_reported": the gene has no edge
    in the group but a paralog is reported there (a labelled inference:
    possibly a collapsed probe / multi-mapped read, not a non-response).
    It takes precedence over the other no-edge values; with group_map, a
    label with no edge gets it when any of its experiments is in the
    gene's groups_paralog_reported.

    Every found gene gets a row, including genes with no edge under the
    filters (gene_response_profile's filtered_out / no_expression);
    not_found locus tags are dropped and listed in ``df.attrs["not_found"]``;
    the profile's ``warnings`` (e.g. data-caveat notes) are in
    ``df.attrs["warnings"]``.

    Args:
        genes:          Locus tags to query.
        organism:       Optional organism filter.
        experiment_ids: Optional experiment ID filter (ignored when group_map is set).
        group_map:      Optional mapping of experiment_id → group label for
                        re-aggregation. When provided, overrides experiment_ids.
        conn:           Optional Neo4j connection.
        group_by:       "treatment_type" (default), "experiment" or
                        "timepoint"; used when group_map is None.
        paralog_aware:  Forwarded to gene_response_profile; enables the
                        "paralog_reported" cell.
        exclude_low_signal: Forwarded to gene_response_profile; drops
                        expression rows flagged ``low_signal_reason``
                        (fold change untrustworthy at low counts) before
                        aggregation, instead of dropping the whole experiment.

    Returns:
        DataFrame with index=locus_tag, metadata columns (gene_name,
        product, gene_category) first, then one column per group. Empty DataFrame (index.name="locus_tag")
        if no results.
    """
    if group_map is not None and group_by == "timepoint":
        raise ValueError(
            "group_by='timepoint' cannot be combined with group_map "
            "(labels span experiments with different time points); use "
            "group_by='timepoint' without group_map, or group_map alone.")
    if group_map is not None:
        # Call with group_by="experiment" using the group_map keys as experiment_ids
        result = api.gene_response_profile(
            locus_tags=genes,
            organism=organism,
            experiment_ids=list(group_map.keys()),
            group_by="experiment",
            paralog_aware=paralog_aware,
            exclude_low_signal=exclude_low_signal,
            conn=conn,
        )
    else:
        result = api.gene_response_profile(
            locus_tags=genes,
            organism=organism,
            experiment_ids=experiment_ids,
            group_by=group_by,
            paralog_aware=paralog_aware,
            exclude_low_signal=exclude_low_signal,
            conn=conn,
        )
    timepoint_grain = group_map is None and group_by == "timepoint"

    rows = result.get("results", [])
    if not rows:
        df = pd.DataFrame()
        df.index.name = "locus_tag"
        _set_result_attrs(df, result)
        if timepoint_grain:
            df.attrs["timepoints"] = {}
        return df

    records = []
    timepoints: dict[str, dict] = {}
    for gene in rows:
        locus_tag = gene["locus_tag"]
        record: dict = {"locus_tag": locus_tag}

        # Metadata
        for col in _METADATA_COLS:
            record[col] = gene.get(col)

        summary = gene.get("response_summary", {})
        paralog_list = list(gene.get("groups_paralog_reported") or [])
        paralog_reported = set(paralog_list)

        if group_map is not None:
            # Re-aggregate: sum experiments_up/down for each label
            label_up: dict[str, int] = {}
            label_down: dict[str, int] = {}
            for exp_id, label in group_map.items():
                if exp_id not in summary:
                    continue
                entry = summary[exp_id]
                label_up[label] = label_up.get(label, 0) + (entry.get("experiments_up", 0) or 0)
                label_down[label] = label_down.get(label, 0) + (entry.get("experiments_down", 0) or 0)

            # A label with no edge for this gene is not_responded only when
            # every one of its experiments is a significant-only table (the
            # profile's groups_tested_not_responded); otherwise not_known.
            tested_absent = set(gene.get("groups_tested_not_responded", []))
            label_exps: dict[str, list[str]] = {}
            for exp_id, label in group_map.items():
                label_exps.setdefault(label, []).append(exp_id)

            for label, exp_ids in label_exps.items():
                if label not in label_up and label not in label_down:
                    if any(e in paralog_reported for e in exp_ids):
                        record[label] = "paralog_reported"
                    else:
                        record[label] = (
                            "not_responded"
                            if all(e in tested_absent for e in exp_ids)
                            else "not_known"
                        )
                else:
                    record[label] = _classify_direction({
                        "experiments_up": label_up.get(label, 0),
                        "experiments_down": label_down.get(label, 0),
                    })
        else:
            # Use triage lists for non-response cells
            not_responded = set(gene.get("groups_not_responded", []))
            tested_not_responded = set(gene.get("groups_tested_not_responded", []))
            not_known = set(gene.get("groups_not_known", []))

            # Paralog-reported groups take precedence over other no-edge cells
            for group_key in paralog_list:
                record[group_key] = "paralog_reported"

            # Groups present in response_summary (responded or not_responded)
            for group_key, entry in summary.items():
                if timepoint_grain and group_key not in timepoints:
                    timepoints[group_key] = {
                        f: entry.get(f) for f in _TIMEPOINT_FIELDS}
                if group_key in record:
                    continue
                if group_key in not_known:
                    record[group_key] = "not_known"
                elif group_key in not_responded:
                    record[group_key] = "not_responded"
                else:
                    record[group_key] = _classify_direction(entry)

            # Groups with no edge where every experiment is a significant-only table
            for group_key in tested_not_responded:
                if group_key not in record:
                    record[group_key] = "not_responded"

            # Groups only in not_known (no summary entry)
            for group_key in not_known:
                if group_key not in record:
                    record[group_key] = "not_known"

            # Groups only in not_responded (no summary entry)
            for group_key in not_responded:
                if group_key not in record:
                    record[group_key] = "not_responded"

        records.append(record)

    df = pd.DataFrame(records).set_index("locus_tag")
    df.index.name = "locus_tag"
    _set_result_attrs(df, result)
    if timepoint_grain:
        # Keys seen only in triage lists: parse experiment / order from the key
        for col in df.columns:
            if col in _METADATA_COLS or col in timepoints:
                continue
            exp_id, _, order = str(col).rpartition("|")
            try:
                order_val = int(order)
            except ValueError:
                order_val = None
            timepoints[col] = {
                "experiment_id": exp_id or None, "timepoint": None,
                "timepoint_order": order_val, "timepoint_hours": None}
        # Columns in (experiment, numeric order) order, metadata first
        group_cols = sorted(
            (c for c in df.columns if c not in _METADATA_COLS),
            key=lambda c: (
                timepoints[c]["experiment_id"] or str(c),
                timepoints[c]["timepoint_order"] is None,
                timepoints[c]["timepoint_order"] or 0))
        meta_cols = [c for c in df.columns if c in _METADATA_COLS]
        attrs = dict(df.attrs)
        df = df[meta_cols + group_cols]
        df.attrs.update(attrs)
        df.attrs["timepoints"] = {c: timepoints[c] for c in group_cols}
    return df


_TIMEPOINT_FIELDS = (
    "experiment_id", "timepoint", "timepoint_order", "timepoint_hours")


def _set_result_attrs(df: pd.DataFrame, result: dict) -> None:
    """Carry the profile envelope's warnings + not_found onto the frame."""
    df.attrs["warnings"] = list(result.get("warnings") or [])
    df.attrs["not_found"] = list(result.get("not_found") or [])


# ---------------------------------------------------------------------------
# gene_set_compare
# ---------------------------------------------------------------------------

_RESPONDING_VALUES = {"up", "down", "mixed"}


def gene_set_compare(
    set_a: list[str],
    set_b: list[str],
    organism: str | None = None,
    set_a_name: str = "set_a",
    set_b_name: str = "set_b",
    experiment_ids: list[str] | None = None,
    group_map: dict[str, str] | None = None,
    conn: GraphConnection | None = None,
    group_by: Literal["treatment_type", "experiment", "timepoint"] = "treatment_type",
    paralog_aware: bool = False,
    exclude_low_signal: bool = False,
) -> dict[str, pd.DataFrame | list[str]]:
    """Compare expression response profiles for two gene sets.

    Computes a union of set_a and set_b, fetches the response matrix for all
    genes in a single API call, then partitions rows into overlap/only_a/only_b
    and produces a per-group summary with responding-gene counts for each set.

    Args:
        set_a:          First gene locus tag list.
        set_b:          Second gene locus tag list.
        organism:       Optional organism filter forwarded to response_matrix.
        set_a_name:     Label for set_a in summary_per_group columns.
        set_b_name:     Label for set_b in summary_per_group columns.
        experiment_ids: Optional experiment ID filter (ignored when group_map is set).
        group_map:      Optional experiment_id → group label mapping.
        conn:           Optional Neo4j connection.
        group_by:       Forwarded to response_matrix (used when group_map
                        is None).
        paralog_aware:  Forwarded to response_matrix. "paralog_reported"
                        cells are not counted as responding.
        exclude_low_signal: Forwarded to response_matrix; drops low-signal
                        expression rows before aggregation.

    Returns:
        Dict with keys:
            overlap         — DataFrame of genes in both sets
            only_a          — DataFrame of genes only in set_a
            only_b          — DataFrame of genes only in set_b
            shared_groups   — list[str] of group names where both sets respond
            divergent_groups — list[str] of group names where exactly one set responds
            summary_per_group — DataFrame indexed by group with columns:
                                {set_a_name}, {set_b_name}, overlap, shared
            warnings        — list[str], the profile envelope's warnings
    """
    set_a_set = set(set_a)
    set_b_set = set(set_b)
    union = list(dict.fromkeys(list(set_a) + [g for g in set_b if g not in set_a_set]))

    matrix = response_matrix(
        genes=union,
        organism=organism,
        experiment_ids=experiment_ids,
        group_map=group_map,
        conn=conn,
        group_by=group_by,
        paralog_aware=paralog_aware,
        exclude_low_signal=exclude_low_signal,
    )

    # Partition rows into overlap / only_a / only_b
    overlap_mask = matrix.index.isin(set_a_set) & matrix.index.isin(set_b_set)
    only_a_mask = matrix.index.isin(set_a_set) & ~matrix.index.isin(set_b_set)
    only_b_mask = ~matrix.index.isin(set_a_set) & matrix.index.isin(set_b_set)

    overlap_df = matrix[overlap_mask]
    only_a_df = matrix[only_a_mask]
    only_b_df = matrix[only_b_mask]

    # Identify group columns (all except metadata)
    group_cols = [c for c in matrix.columns if c not in _METADATA_COLS]

    # Build per-group summary
    summary_records = []
    for group in group_cols:
        col = matrix[group]

        a_count = int(col[matrix.index.isin(set_a_set)].isin(_RESPONDING_VALUES).sum())
        b_count = int(col[matrix.index.isin(set_b_set)].isin(_RESPONDING_VALUES).sum())
        overlap_count = int(col[overlap_mask].isin(_RESPONDING_VALUES).sum())
        is_shared = a_count >= 1 and b_count >= 1

        summary_records.append({
            "group": group,
            set_a_name: a_count,
            set_b_name: b_count,
            "overlap": overlap_count,
            "shared": is_shared,
        })

    summary_df = pd.DataFrame(summary_records).set_index("group")

    # Derive shared and divergent group lists
    shared_groups = list(summary_df.index[summary_df["shared"]])
    divergent_groups = list(
        summary_df.index[
            (summary_df[set_a_name] >= 1) != (summary_df[set_b_name] >= 1)
        ]
    )

    return {
        "overlap": overlap_df,
        "only_a": only_a_df,
        "only_b": only_b_df,
        "shared_groups": shared_groups,
        "divergent_groups": divergent_groups,
        "summary_per_group": summary_df,
        "warnings": list(matrix.attrs.get("warnings", [])),
    }
