"""Public Python API for the multi-omics knowledge graph.

Each function wraps query builders + connection.execute_query to provide
a clean interface for scripts, notebooks, and the MCP tool layer.

No limit parameters — callers slice results as needed.
No JSON formatting — returns Python dicts/lists.
Validation errors raise ValueError with specific messages.
"""

import logging
import os
import re
import statistics
import weakref
from functools import lru_cache
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _pkg_version
from pathlib import Path
from typing import Literal

import yaml
from packaging.version import InvalidVersion, Version

from CyVer import PropertiesValidator, SchemaValidator, SyntaxValidator

from neo4j.exceptions import ClientError as Neo4jClientError

from multiomics_explorer.api._guards import listify_bare_str
from multiomics_explorer.kg.connection import GraphConnection
from multiomics_explorer.kg.constants import (
    ALL_ONTOLOGIES,
    EXPECTED_KG_SHAPE,
    GO_ONTOLOGIES,
    MAX_SPECIFICITY_RANK,
    VALID_OG_SOURCES,
    VALID_OMICS_TYPES,
    VALID_TAXONOMIC_LEVELS,
)
from multiomics_explorer.kg.queries_lib import (
    ONTOLOGY_CONFIG,
    TRUST_FILTER_AXIS,
    verbose_edge_pairs,
    ontology_row_columns,
    ontology_trust_axes,
    build_evidence_score_signals,
    build_de_table_qc,
    build_de_table_qc_absent_with_paralog,
    build_de_table_qc_experiment_diagnostics,
    build_de_table_qc_identical_pairs,
    build_de_table_qc_target_paralogs,
    build_gene_response_profile_edge_keys,
    build_de_table_qc_targets,
    build_experiment_caveats,
    WARNED_FOLD_CHANGE_PROVENANCE,
    build_clustering_analysis_experiments,
    build_vocab_pivot_values,
    build_vocab_values,
    build_discussed_by_publication,
    build_discussed_by_publication_summary,
    build_gene_aa_sequence,
    build_gene_set_members,
    build_gene_aa_sequence_summary,
    build_gene_existence_check,
    build_locus_tag_case_matches,
    build_gene_neighbors,
    build_gene_neighbors_summary,
    build_gene_ontology_terms,
    build_gene_ontology_terms_summary,
    build_gene_overview,
    build_gene_overview_summary,
    build_gene_overview_top_discussing_publications,
    build_genes_by_function,
    build_genes_by_function_summary,
    build_genes_by_ontology_detail,
    build_genes_by_ontology_per_gene,
    build_genes_by_ontology_per_term,
    build_genes_by_ontology_trust_rollups,
    build_genes_by_ontology_validate,
    build_kegg_module_completeness,
    build_kegg_module_completeness_resolve,
    build_kegg_module_completeness_scope,
    build_kegg_module_completeness_summary,
    build_gene_details,
    build_gene_details_summary,
    build_gene_homologs,
    build_gene_homologs_summary,
    build_list_brite_trees,
    build_list_compartments,
    build_list_evidence_sources,
    build_list_gene_categories,
    build_list_growth_phases,
    build_list_metric_types,
    build_list_omics_types,
    build_list_value_kinds,
    build_list_organisms,
    build_list_organisms_capability,
    build_list_organisms_summary,
    build_list_publications,
    build_list_publications_summary,
    build_list_experiments,
    build_list_experiments_summary,
    build_resolve_gene,
    build_search_homolog_groups,
    build_search_homolog_groups_summary,
    build_genes_by_homolog_group,
    build_genes_by_homolog_group_by_clade,
    build_genes_by_homolog_group_diagnostics,
    build_genes_by_homolog_group_summary,
    build_search_ontology,
    build_search_ontology_summary,
    build_differential_expression_by_gene,
    build_differential_expression_by_gene_summary_global,
    build_differential_expression_by_gene_summary_by_experiment,
    build_differential_expression_by_gene_summary_diagnostics,
    build_differential_expression_by_gene_experiment_diagnostics,
    build_resolve_organism_for_organism,
    build_resolve_organism_for_locus_tags,
    build_resolve_organism_for_experiments,
    build_differential_expression_by_ortholog_group_check,
    build_differential_expression_by_ortholog_summary_global,
    build_differential_expression_by_ortholog_top_groups,
    build_differential_expression_by_ortholog_top_experiments,
    build_differential_expression_by_ortholog_results,
    build_differential_expression_by_ortholog_membership_counts,
    build_differential_expression_by_ortholog_diagnostics,
    build_gene_response_profile_envelope,
    build_gene_response_profile,
    build_kg_release_info,
    build_list_clustering_analyses,
    build_list_clustering_analyses_summary,
    build_list_derived_metrics,
    build_list_derived_metrics_summary,
    build_list_metabolite_assays,
    build_list_metabolite_assays_summary,
    build_metabolites_by_quantifies_assay,
    build_metabolites_by_quantifies_assay_diagnostics,
    build_metabolites_by_quantifies_assay_summary,
    build_metabolite_assay_kind_lookup,
    build_metabolites_by_flags_assay,
    build_metabolites_by_flags_assay_summary,
    build_assays_by_metabolite,
    build_assays_by_metabolite_summary,
    build_list_metabolites,
    build_list_metabolites_summary,
    build_list_metabolites_no_formula_count,
    build_resolve_metabolite_curies,
    build_genes_by_metabolite_metabolism,
    build_genes_by_metabolite_transport,
    build_genes_by_metabolite_go_transport,
    build_genes_by_metabolite_tcdb_family,
    build_genes_by_metabolite_tcdb_family_hint,
    build_genes_by_metabolite_summary,
    build_metabolite_stereo_relatives,
    build_metabolites_by_gene_metabolism,
    build_metabolites_by_gene_transport,
    build_metabolites_by_gene_go_transport,
    build_metabolites_by_gene_tcdb_family,
    build_metabolites_by_gene_tcdb_family_hint,
    build_metabolites_by_gene_summary,
    build_metabolites_by_gene_no_formula_count,
    build_gene_clusters_by_gene,
    build_gene_clusters_by_gene_summary,
    build_gene_derived_metrics,
    build_gene_derived_metrics_summary,
    build_derived_metric_kind_lookup,
    build_genes_by_boolean_metric,
    build_genes_by_boolean_metric_diagnostics,
    build_genes_by_boolean_metric_summary,
    build_genes_by_categorical_metric,
    build_genes_by_categorical_metric_diagnostics,
    build_genes_by_categorical_metric_summary,
    build_genes_by_numeric_metric,
    build_genes_by_numeric_metric_diagnostics,
    build_genes_by_numeric_metric_summary,
    build_genes_in_cluster,
    build_genes_in_cluster_summary,
    build_ontology_experiment_check,
    build_ontology_expcov,
    build_ontology_landscape,
    build_ontology_max_level,
    build_ontology_organism_gene_count,
    build_ontology_term_details,
)
from multiomics_explorer.kg.schema import load_schema_from_neo4j

logger = logging.getLogger(__name__)

# Suppress EXPLAIN notification noise emitted by CyVer validators.
logging.getLogger("neo4j").setLevel(logging.ERROR)


def _default_conn(conn: GraphConnection | None) -> GraphConnection:
    if conn is None:
        return GraphConnection()
    return conn


def _chunk_locus_tags(locus_tags: list[str]) -> list[list[str]]:
    """Split locus_tags into chunks for memory-bounded transactions.

    Default 500; override via MULTIOMICS_KG_BATCH_SIZE env var.
    Chunking prevents Neo4j's 1.4 GiB transaction cap on large
    gene × term fan-out queries (e.g. 2000 × GO MF).
    """
    size = int(os.getenv("MULTIOMICS_KG_BATCH_SIZE", "500"))
    if size <= 0 or len(locus_tags) <= size:
        return [locus_tags]
    return [locus_tags[i: i + size] for i in range(0, len(locus_tags), size)]


def _rename_freq(freq_list: list[dict], key_name: str) -> list[dict]:
    """Rename APOC ``{item, count}`` rows to ``{<key_name>, count}``, sorted desc by count.

    Ties sort by the value (``None`` last), so the order does not depend on
    storage order and stays stable across KG rebuilds.
    """
    return sorted(
        [{key_name: f["item"], "count": f["count"]} for f in freq_list],
        key=lambda x: (-x["count"], x[key_name] is None, str(x[key_name])),
    )


def _by_organism_counts(raw_summary: dict) -> list[dict]:
    """APOC ``by_organism`` ``[{item, count}]`` → ``[{organism_name, count}]``,
    count desc then name. ``[]`` when the summary row has no rollup."""
    return sorted(
        ({"organism_name": f["item"], "count": f["count"]}
         for f in raw_summary.get("by_organism") or []
         if f.get("item") is not None),
        key=lambda x: (-x["count"], x["organism_name"]),
    )


def _rename_measurement_coverage(raw: dict | None) -> dict:
    """Rename apoc.coll.frequencies output for `by_measurement_coverage`.

    The Cypher emits both sub-rollups as ``[{item, count}, ...]`` lists. The
    Pydantic boundary expects ``[{paper_count, count}]`` for `by_paper_count`
    and ``[{compartment, count}]`` for `by_compartment`. Returns the
    sub-rollups in canonical-order (paper_count ascending; compartment
    alphabetical) so the response is deterministic.
    """
    if not raw:
        return {"by_paper_count": [], "by_compartment": []}
    by_pc = sorted(
        [{"paper_count": f["item"], "count": f["count"]}
         for f in raw.get("by_paper_count", []) if f.get("item") is not None],
        key=lambda x: x["paper_count"],
    )
    by_comp = sorted(
        [{"compartment": f["item"], "count": f["count"]}
         for f in raw.get("by_compartment", []) if f.get("item") is not None],
        key=lambda x: x["compartment"],
    )
    return {"by_paper_count": by_pc, "by_compartment": by_comp}


# Shared with analysis/enrichment.py — see api/envelope.py (backlog 2b.11).
# Re-exported under the private names every call site below already uses.
from multiomics_explorer.api.envelope import (  # noqa: E402
    BREAKDOWN_CAP as _BREAKDOWN_CAP,
    cap_breakdowns as _cap_breakdowns,
)


# Regex for blocking write operations in raw Cypher.
_WRITE_KEYWORDS = re.compile(
    r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|FOREACH|CALL\s*\{|CALL\s+\w+\.\w+|LOAD\s+CSV)\b",
    re.IGNORECASE,
)

# Regex for escaping Lucene special characters on retry.
_LUCENE_SPECIAL = re.compile(r'[+\-!(){}\[\]^"~*?:\\/]')


def _normalize_search_text(search_text: str | None) -> str | None:
    """Map an ASCII apostrophe to ’ (U+2019), the form the KG stores.

    The fulltext index keeps "ocean’s" as one token, so "ocean's" would
    match nothing. None passes through.
    """
    if search_text is None:
        return None
    return search_text.replace("'", "\u2019")



def _run_fulltext(conn: "GraphConnection", cypher: str, params: dict, search_text: str):
    """Execute a `db.index.fulltext.queryNodes` query, turning a Lucene
    parse error — or a missing / unavailable fulltext index — into a
    readable `ValueError` (only a real `ParseException` gets the Lucene
    message; backlog 2b.12).

    Call this only for the LAST attempt on a given `search_text` (after
    any escape-and-retry) — every fulltext tool retries once with
    `_LUCENE_SPECIAL`-escaped text on a `ClientError`, and that retry
    should surface a message a caller can act on rather than the raw
    driver exception.
    """
    try:
        return conn.execute_query(cypher, **params)
    except Neo4jClientError as exc:
        msg = str(exc)
        detail = next((ln for ln in msg.splitlines() if ln.strip()), msg)
        if "ParseException" in msg:
            raise ValueError(
                f"search_text {search_text!r} is not valid Lucene syntax: "
                f"{detail}. Quote phrases, escape special characters, or "
                f"drop trailing operators."
            ) from exc
        if "queryNodes" in msg or "fulltext" in msg.lower():
            raise ValueError(
                f"fulltext index unavailable for this query: {detail}. The KG "
                f"may be mid-rebuild or missing the index — check kg_release_info."
            ) from exc
        raise


# ---------------------------------------------------------------------------
# Annotation-trust surface: shared helpers
#
# One vocabulary of trust axes across every gene->term edge. ONTOLOGY_CONFIG
# owns the shape (which axes an ontology carries, which native scalars are
# verbose-only, which facet it exposes); ControlledVocabulary nodes in the
# graph own the allowed values. Nothing here hard-codes a value set.
# ---------------------------------------------------------------------------

# Every generic trust / facet filter, in the order envelopes echo them.
# `tree`, `interpro_type` and `module_type` are facets: they narrow terms
# rather than edges,
# and they route to their owning ontology through `_facet_owner`.
_TRUST_PARAMS: tuple[str, ...] = (
    "sources", "evidence", "max_tier", "min_evidence_score",
    "call_class", "tcdb_call", "interpro_type", "tree", "module_type",
)

_TRUST_AXIS_HINT = "list_filter_values(filter_type='trust_axes')"

_TRUST_AXIS_DESCRIPTIONS: dict[str, str] = {
    "sources": "Which pipelines asserted the annotation (membership list).",
    "evidence": "Strength ladder: curated > signature > homology > "
                "family_inferred > domain_inferred.",
    "evidence_score": "Composite trust score in 0..1 — the only numeric "
                      "cutoff (min_evidence_score) and the within-ontology "
                      "sort key.",
    "tier": "Confidence band 1..3. TCDB: consensus tier on diamond_tier "
            "edges, identity band on diamond_best_hit edges (never compare "
            "across call kinds), null on eggNOG calls. MEROPS: diamond "
            "truncation depth.",
}

# Cached ControlledVocabulary reads, keyed by (applies_to, property). The
# graph is read once per process; a missing node degrades to a pivot query
# plus a warning, never a raise.
_VOCAB_CACHE: dict[tuple[str, str], dict] = {}


def _reset_vocab_cache() -> None:
    """Drop the cached ControlledVocabulary reads."""
    _VOCAB_CACHE.clear()


def _facet_owner(param: str) -> str | None:
    """Ontology key whose facet is driven by `param`, if any."""
    for key, cfg in ONTOLOGY_CONFIG.items():
        facet = cfg.get("facet")
        if isinstance(facet, dict) and facet.get("param") == param:
            return key
    return None


def _compact_edge_owners(param: str) -> list[str]:
    """Ontology keys carrying `param` as a compact edge column."""
    return [
        key for key, cfg in ONTOLOGY_CONFIG.items()
        if param in (cfg.get("compact_edge") or {})
    ]


def _ontology_carries(ontology: str, param: str) -> bool:
    """True when `ontology` can be filtered on `param`."""
    if param in TRUST_FILTER_AXIS:
        return TRUST_FILTER_AXIS[param] in ontology_trust_axes(ontology)
    cfg = ONTOLOGY_CONFIG.get(ontology, {})
    if param in (cfg.get("compact_edge") or {}):
        return True
    facet = cfg.get("facet")
    return isinstance(facet, dict) and facet.get("param") == param


def _active_trust_filters(**filters) -> dict:
    """The subset of trust filters the caller actually set."""
    return {p: filters[p] for p in _TRUST_PARAMS if filters.get(p) is not None}


def _axes_phrase(ontology: str) -> str:
    axes = ontology_trust_axes(ontology)
    return ", ".join(axes) if axes else "none"


def _unsupported_axis_error(ontology: str, param: str) -> ValueError:
    """ValueError naming the ontology's axes and where to look them up."""
    owner = _facet_owner(param)
    owners = [owner] if owner else _compact_edge_owners(param)
    if owners:
        head = (
            f"{param} is only carried by ontology "
            f"{' / '.join(repr(o) for o in owners)}, not '{ontology}'."
        )
    else:
        head = f"Ontology '{ontology}' does not carry the {param} filter."
    return ValueError(
        f"{head} Trust axes on '{ontology}': {_axes_phrase(ontology)}. "
        f"Call {_TRUST_AXIS_HINT} for the per-ontology axis map."
    )


def _validate_trust_filters(ontology: str, filters: dict) -> None:
    """Raise when a single-ontology call sets a filter it cannot carry."""
    for param in filters:
        if not _ontology_carries(ontology, param):
            raise _unsupported_axis_error(ontology, param)


def _normalize_ontology_arg(ontology) -> list[str] | None:
    """Accept a key, a list of keys, or None; validate every name."""
    if ontology is None:
        return None
    names = [ontology] if isinstance(ontology, str) else list(ontology)
    if not names:
        return None
    unknown = [n for n in names if n not in ONTOLOGY_CONFIG]
    if unknown:
        raise ValueError(
            f"Invalid ontology {', '.join(repr(n) for n in unknown)}. "
            f"Valid: {sorted(ONTOLOGY_CONFIG)}"
        )
    seen: list[str] = []
    for n in names:
        if n not in seen:
            seen.append(n)
    return seen


def _resolve_multi_ontology(
    ontologies: list[str], filters: dict,
) -> tuple[list[str], list[dict], list[str], dict[str, dict]]:
    """Apply the multi-ontology skip / raise rules to a filter set.

    Carried by all -> applied everywhere. Carried by some -> applied to the
    carriers, the rest are dropped into `skipped` with a reason plus a
    warning. Carried by none -> raise. A facet applies to its owner only and
    never skips the others; a facet whose owner is absent raises.

    Returns (targets, skipped, warnings, per_ontology_filters).
    """
    skipped: dict[str, str] = {}
    warns: list[str] = []
    per_ontology: dict[str, dict] = {o: {} for o in ontologies}

    for param, value in filters.items():
        carriers = [o for o in ontologies if _ontology_carries(o, param)]
        if not carriers:
            raise ValueError(
                f"None of the requested ontologies "
                f"({', '.join(ontologies)}) carries the {param} filter. "
                f"Axes: "
                + "; ".join(f"{o}=[{_axes_phrase(o)}]" for o in ontologies)
                + f". Call {_TRUST_AXIS_HINT} for the per-ontology axis map."
            )
        for o in carriers:
            per_ontology[o][param] = value
        if _facet_owner(param) is not None:
            continue
        dropped = [o for o in ontologies if o not in carriers]
        if dropped:
            for o in dropped:
                skipped.setdefault(o, f"does not carry the {param} filter")
            warns.append(
                f"Dropped {len(dropped)} ontologies that do not carry "
                f"{param}: {', '.join(dropped)}. Re-run without {param} to "
                f"see them."
            )

    targets = [o for o in ontologies if o not in skipped]
    skipped_rows = [
        {"ontology": o, "reason": skipped[o]} for o in ontologies if o in skipped
    ]
    return targets, skipped_rows, warns, per_ontology


def _freq_rollup(counter, key: str) -> list[dict]:
    """Counter -> the codebase's [{<key>, count}] rollup shape."""
    return [{key: value, "count": n} for value, n in counter.most_common()]


def _trust_rollups(rows: list[dict]) -> dict:
    """Row-derived envelope rollups for the trust axes present in `rows`.

    An axis no ontology in the batch carries yields an empty rollup rather
    than a missing key, so a reader can tell "no rows" from "not carried"
    by reading `trust_axes`.
    """
    from collections import Counter

    evidence_counter: Counter = Counter()
    tier_counter: Counter = Counter()
    sources_counter: Counter = Counter()
    call_class_counter: Counter = Counter()
    tcdb_call_counter: Counter = Counter()
    scores: list[float] = []
    n_null_score = 0

    for r in rows:
        if "evidence" in r and r["evidence"] is not None:
            evidence_counter[r["evidence"]] += 1
        if "tier" in r:
            tier_counter["null" if r["tier"] is None else r["tier"]] += 1
        if "sources" in r:
            for s in r["sources"] or []:
                sources_counter[s] += 1
        if "call_class" in r and r["call_class"] is not None:
            call_class_counter[r["call_class"]] += 1
        if "tcdb_call" in r and r["tcdb_call"] is not None:
            tcdb_call_counter[r["tcdb_call"]] += 1
        if "evidence_score" in r:
            if r["evidence_score"] is None:
                n_null_score += 1
            else:
                scores.append(float(r["evidence_score"]))

    stats = {
        "min": min(scores) if scores else None,
        "median": float(statistics.median(scores)) if scores else None,
        "max": max(scores) if scores else None,
        "n_null": n_null_score,
    }
    return {
        "by_evidence": _freq_rollup(evidence_counter, "evidence"),
        "by_tier": _freq_rollup(tier_counter, "tier"),
        "by_sources": _freq_rollup(sources_counter, "source"),
        "by_call_class": _freq_rollup(call_class_counter, "call_class"),
        "by_tcdb_call": _freq_rollup(tcdb_call_counter, "tcdb_call"),
        "evidence_score_stats": stats,
    }


def _trust_row_warnings(
    rows: list[dict], targets: list[str], filters: dict,
) -> list[str]:
    """Rows-conditional auto-warnings over the matched rows.

    `rows` is the full match wherever the caller can supply it, so the
    warning does not appear and disappear as a reader pages.
    """
    warns: list[str] = []
    for ontology in targets:
        cfg = ONTOLOGY_CONFIG.get(ontology, {})
        for name, spec in (cfg.get("compact_edge") or {}).items():
            if filters.get(name) is not None:
                continue
            warn_values = set(spec.get("warn_values") or [])
            hits = [r for r in rows if r.get(name) in warn_values]
            if not hits:
                continue
            observed = sorted({r[name] for r in hits})
            warns.append(
                f"{len(hits)} of {len(rows)} matching rows carry "
                f"{name}={observed} — catalytically-dead homologs that keep "
                f"the family fold but not a working active site. Pass "
                f"{name}=[...] to scope the set."
            )
    if filters.get("max_tier") is not None:
        n_null = sum(1 for r in rows if "tier" in r and r["tier"] is None)
        if n_null:
            warns.append(
                f"max_tier={filters['max_tier']} kept {n_null} rows that "
                f"carry no tier — not a tier-1 call: tier is set only on "
                f"truncated diamond edges (for TCDB, null = an eggNOG call)."
            )
    if filters.get("min_evidence_score") is not None:
        warns.append(
            f"min_evidence_score={filters['min_evidence_score']} applied — "
            f"the one numeric trust cutoff. Read evidence_score_signals for "
            f"the signals that fed each score."
        )
    return warns


_TRUST_ROLLUP_KEYS: tuple[str, ...] = (
    "by_evidence", "by_tier", "by_sources", "by_call_class", "by_tcdb_call",
)


# Ontologies whose composite evidence_score was retired by the KG: their
# `evidence_score_stats` envelope key reads None instead of an all-null
# stats dict (TCDB cleanup). Other unscored ontologies keep the dict shape.
_SCORE_RETIRED_ONTOLOGIES = frozenset({"tcdb"})


def _any_scored(ontologies: list[str]) -> bool:
    """False when every ontology in the batch had its evidence_score
    retired (TCDB); `evidence_score_stats` is then None."""
    return not ontologies or any(
        o not in _SCORE_RETIRED_ONTOLOGIES for o in ontologies)


def _trust_rollups_from_aggregate(agg: dict | None) -> dict:
    """Normalize the one-row output of the aggregate-only trust builder.

    Same envelope keys and value shapes as `_trust_rollups`, read from
    Cypher `count()` aggregations instead of a second per-row scan. A
    missing rollup defaults to `[]`; missing stats to the all-null shape.
    """
    agg = agg or {}
    out = {key: list(agg.get(key) or []) for key in _TRUST_ROLLUP_KEYS}
    stats = dict(agg.get("evidence_score_stats") or {})
    out["evidence_score_stats"] = {
        "min": stats.get("min"),
        "median": stats.get("median"),
        "max": stats.get("max"),
        "n_null": int(stats.get("n_null") or 0),
    }
    return out


def _trust_aggregate_warnings(
    rollups: dict, targets: list[str], filters: dict, total_rows: int,
) -> list[str]:
    """The `_trust_row_warnings` set, derived from full-match rollups.

    Mirrors the per-row variant message for message so a reader sees the
    same warning whether the envelope came from rows or from the aggregate.
    """
    warns: list[str] = []
    for ontology in targets:
        cfg = ONTOLOGY_CONFIG.get(ontology, {})
        for name, spec in (cfg.get("compact_edge") or {}).items():
            if filters.get(name) is not None:
                continue
            warn_values = set(spec.get("warn_values") or [])
            rollup = rollups.get(f"by_{name}") or []
            hits = [e for e in rollup if e.get(name) in warn_values]
            if not hits:
                continue
            n_hits = sum(int(e.get("count") or 0) for e in hits)
            observed = sorted({e[name] for e in hits})
            warns.append(
                f"{n_hits} of {total_rows} matching rows carry "
                f"{name}={observed} — catalytically-dead homologs that keep "
                f"the family fold but not a working active site. Pass "
                f"{name}=[...] to scope the set."
            )
    if filters.get("max_tier") is not None:
        n_null = sum(
            int(e.get("count") or 0)
            for e in (rollups.get("by_tier") or [])
            if e.get("tier") in (None, "null")
        )
        if n_null:
            warns.append(
                f"max_tier={filters['max_tier']} kept {n_null} rows that "
                f"carry no tier — not a tier-1 call: tier is set only on "
                f"truncated diamond edges (for TCDB, null = an eggNOG call)."
            )
    if filters.get("min_evidence_score") is not None:
        warns.append(
            f"min_evidence_score={filters['min_evidence_score']} applied — "
            f"the one numeric trust cutoff. Read evidence_score_signals for "
            f"the signals that fed each score."
        )
    return warns


def _evidence_score_signals(conn, targets: list[str]) -> dict:
    """Vocabulary-declared signals behind evidence_score, per edge type."""
    edge_types = [
        ONTOLOGY_CONFIG[o]["gene_rel"]
        for o in targets
        if "evidence_score" in ontology_trust_axes(o)
        and ONTOLOGY_CONFIG.get(o, {}).get("gene_rel")
    ]
    if not edge_types:
        return {}
    cypher, params = build_evidence_score_signals(edge_types=edge_types)
    rows = conn.execute_query(cypher, **params)
    out: dict[str, list] = {}
    for r in rows:
        edge_type = r.get("edge_type") or r.get("applies_to")
        if edge_type:
            out[edge_type] = list(r.get("signals") or [])
    return out


def _strip_value_prefix(value: str, text: str) -> str:
    """KG `value_descriptions` entries read ``"<value>: <text>"``; the value
    is already on the row, so keep only the text."""
    prefix = f"{value}:"
    if text.startswith(prefix):
        return text[len(prefix):].strip()
    return text


def _read_vocab_values(
    conn, applies_to: str, prop: str, kind: str, *, cache: bool = True,
) -> dict:
    """Allowed values for one (applies_to, property) pair.

    Reads the ControlledVocabulary node first. When the node is missing the
    values are derived from the graph with a pivot query and the result
    carries a warning — never a raise.

    Returns a dict with keys: values, value_descriptions (``{value: text}``
    from the node's parallel ``value_descriptions`` list, with a leading
    ``"<value>: "`` prefix stripped; empty when the node carries none),
    description, source, warning.
    """
    key = (applies_to, prop)
    if cache and key in _VOCAB_CACHE:
        return _VOCAB_CACHE[key]

    values: list = []
    value_descriptions: dict = {}
    description = None
    v_cypher, v_params = build_vocab_values(applies_to=applies_to, prop=prop)
    for r in conn.execute_query(v_cypher, **v_params) or []:
        node_values = r.get("values") or []
        node_texts = r.get("value_descriptions") or []
        for i, v in enumerate(node_values):
            if v not in values:
                values.append(v)
            if i < len(node_texts) and node_texts[i] and v not in value_descriptions:
                value_descriptions[v] = _strip_value_prefix(v, node_texts[i])
        description = description or r.get("description")

    if values:
        out = {
            "values": values, "value_descriptions": value_descriptions,
            "description": description,
            "source": "vocabulary", "warning": None,
        }
    else:
        p_cypher, p_params = build_vocab_pivot_values(
            applies_to=applies_to, prop=prop, kind=kind,
        )
        pivoted: list = []
        for r in conn.execute_query(p_cypher, **p_params) or []:
            v = r.get("value")
            if v is None:
                continue
            if isinstance(v, list):
                pivoted.extend(x for x in v if x not in pivoted)
            elif v not in pivoted:
                pivoted.append(v)
        out = {
            "values": pivoted, "value_descriptions": {},
            "description": description, "source": "pivot",
            "warning": (
                f"No ControlledVocabulary entry for {applies_to}.{prop}; "
                f"allowed values derived from the graph "
                f"(KG-side fix pending)"
            ),
        }
    if cache:
        _VOCAB_CACHE[key] = out
    return out


# Closed-vocabulary filter params -> where their allowed values live.
# param name: (applies_to label, ControlledVocabulary / pivot property,
# list_filter_values filter_type). `None` marks a param that is
# deliberately NOT closed (open-ended; e.g. DM metric_types).
_CLOSED_VOCAB_PARAMS: dict[str, tuple[str, str, str] | None] = {
    "treatment_type": ("Experiment", "treatment_type", "treatment_type"),
    "treatment_types": ("Experiment", "treatment_type", "treatment_type"),
    "background_factors": ("Experiment", "background_factors", "background_factors"),
    "compartment": ("Experiment", "compartment", "compartment"),
    "table_scope": ("Experiment", "table_scope", "table_scope"),
    "control_timing": ("Experiment", "control_timing", "control_timing"),
    "data_caveats": ("Experiment", "data_caveats", "data_caveats"),
    "exclude_data_caveats": ("Experiment", "data_caveats", "data_caveats"),
    "fold_change_provenance": (
        "Experiment", "fold_change_provenance", "fold_change_provenance"),
    # growth_phase has no ControlledVocabulary node (always a pivot read);
    # `growth_phases` is the real Experiment property (list<string>) — the
    # edge-level `Changes_expression_of.growth_phase` singular used by
    # differential_expression_by_gene draws from the same label set.
    "growth_phases": ("Experiment", "growth_phases", "growth_phase"),
    "omics_type": ("Experiment", "omics_type", "omics_type"),
    "category": ("Gene", "gene_category", "gene_category"),
    "gene_categories": ("Gene", "gene_category", "gene_category"),
    "cluster_type": ("ClusteringAnalysis", "cluster_type", "cluster_type"),
    "assembly_levels": ("OrganismTaxon", "assembly_level", "assembly_level"),
    "metric_types": None,  # DM metric types are open-ended; see genes_by_*_metric
    # list_metabolites (metabolite-identity surface §C / §C2)
    "structure_kind": ("Metabolite", "structure_kind", "structure_kind"),
    "kegg_functional_categories": (
        "Metabolite", "kegg_functional_categories", "kegg_functional_category"),
    "kegg_brite_classes": (
        "Metabolite", "kegg_brite_classes", "kegg_brite_class"),
}

# Params whose Cypher filters match case-insensitively (toLower / toUpper
# on both sides) — their vocab check must too, or a value the filter
# matched ('Nitrogen' vs 'nitrogen') is reported as matching nothing.
# Every other closed param is matched exactly in Cypher, so its check
# stays exact.
_CASE_INSENSITIVE_VOCAB_PARAMS: frozenset[str] = frozenset({
    "treatment_type", "treatment_types", "background_factors",
    "growth_phases", "omics_type",
})

# Closed-vocabulary EDGE filter params -> the relationship types whose
# ControlledVocabulary nodes hold the allowed values (unioned), plus the
# list_filter_values filter_type. Kept apart from the node-only
# `_CLOSED_VOCAB_PARAMS` so its readers are untouched
# (metabolite-identity surface §D).
_CLOSED_EDGE_VOCAB_PARAMS: dict[str, tuple[str, tuple[str, ...], str]] = {
    "stereo_assignment": (
        "stereo_assignment",
        ("Assay_quantifies_metabolite", "Assay_flags_metabolite"),
        "stereo_assignment",
    ),
}


def _closed_vocab_warnings(conn, **params) -> list[str]:
    """Warn on closed-vocabulary filter values not in the live vocabulary.

    Table-driven generalisation of the 2b.1 T6 per-field helper: pass any
    subset of `_CLOSED_VOCAB_PARAMS` keys as kwargs (scalar or list; a
    `None` / absent / unmapped param is silently skipped — callers can pass
    every filter kwarg they have without checking membership first).

    Never raises and never filters — the caller decides what to do with
    unmatched values (typically: land the affected genes in
    ``filtered_out`` rather than a false ``no_expression`` / silent empty
    result).
    """
    warnings: list[str] = []
    for param, values in params.items():
        if not values:
            continue
        entry = _CLOSED_VOCAB_PARAMS.get(param)
        if entry is None:
            continue
        applies_to, prop, filter_type = entry
        values_list = values if isinstance(values, list) else [values]
        read = _read_vocab_values(conn, applies_to, prop, "node")
        valid = set(read["values"])
        if not valid:
            continue
        if param in _CASE_INSENSITIVE_VOCAB_PARAMS:
            valid_ci = {str(x).lower() for x in valid}
            bad = [v for v in values_list if str(v).lower() not in valid_ci]
        else:
            bad = [v for v in values_list if v not in valid]
        if not bad:
            continue
        shown = ", ".join(sorted(valid)[:8]) + (", …" if len(valid) > 8 else "")
        warnings.extend(
            f"{param} value '{v}' matched nothing — valid values: {shown}"
            f" (list_filter_values(filter_type='{filter_type}'))"
            for v in bad
        )
    return warnings


def _closed_edge_vocab_warnings(
    conn, param: str, values: list[str] | None,
    rel_types: tuple[str, ...] | None = None,
) -> list[str]:
    """Edge-vocabulary twin of `_closed_vocab_warnings` for one param in
    `_CLOSED_EDGE_VOCAB_PARAMS`. Allowed values are unioned over
    `rel_types` (default: every relationship type registered for the
    param). Exact comparison — the edge filters (`stereo_assignment IN
    $stereo_assignment`) match case-sensitively. Never raises, never
    filters."""
    if not values:
        return []
    prop, default_rels, filter_type = _CLOSED_EDGE_VOCAB_PARAMS[param]
    valid: set = set()
    for rel in rel_types or default_rels:
        valid.update(_read_vocab_values(conn, rel, prop, "edge")["values"])
    if not valid:
        return []
    shown = ", ".join(sorted(valid)[:8]) + (", …" if len(valid) > 8 else "")
    return [
        f"{param} value '{v}' matched nothing — valid values: {shown}"
        f" (list_filter_values(filter_type='{filter_type}'))"
        for v in values if v not in valid
    ]


def _stereo_assignment_envelope(
    raw_freq: list[dict] | None, total_matching: int,
    stereo_filter: list[str] | None = None,
) -> tuple[list[dict], list[str]]:
    """`by_stereo_assignment` rows (renamed from apoc frequency rows, count
    desc) and the dominant-form warning when any matched row carries
    `stereo_assignment='dominant_form_assumed'`. The warning is skipped
    when `stereo_filter` already excludes 'as_reported' — the caller asked
    for the assumed rows on purpose."""
    by_stereo = sorted(
        _rename_freq(raw_freq or [], "stereo_assignment"),
        key=lambda r: (-(r.get("count") or 0), str(r.get("stereo_assignment"))),
    )
    n_assumed = sum(
        r.get("count") or 0 for r in by_stereo
        if r.get("stereo_assignment") == "dominant_form_assumed"
    )
    warnings: list[str] = []
    asked_for_assumed = bool(stereo_filter) and "as_reported" not in stereo_filter
    if n_assumed and not asked_for_assumed:
        warnings.append(
            f"{n_assumed} of {total_matching} rows assume the dominant stereo "
            "form — the paper named no form (e.g. 'Alanine' placed on "
            "L-Alanine); filter stereo_assignment=['as_reported'] to drop them."
        )
    return by_stereo, warnings


def _resolve_organism_row(conn, organism: str) -> dict:
    """One round-trip of the tiered organism resolver
    (`build_resolve_organism_for_organism`: exact name / synonym, then whole
    words, then substring — best tier only). Returns the single row
    (`organisms`, `match_tier`, `geneless_matches`), `{}` when none."""
    cypher, params = build_resolve_organism_for_organism(organism=organism)
    rows = conn.execute_query(cypher, **params)
    return rows[0] if rows else {}


def _resolve_organism_entry(
    conn, organism: str, *, include_geneless: bool = False,
) -> list[str]:
    """Canonical names one organism text resolves to (gene-bearing, plus the
    gene-less taxa when `include_geneless`). `geneless_matches` is read with
    `.get` — resolver rows from before backlog 2.8 omit it."""
    row = _resolve_organism_row(conn, organism)
    names = list(row.get("organisms") or [])
    if include_geneless:
        names += [n for n in (row.get("geneless_matches") or [])
                  if n not in names]
    return names


def _resolve_organism_filter(
    organism: str | list[str] | None,
    conn,
    *,
    include_geneless: bool = False,
) -> list[str] | None:
    """Resolve an organism filter to exact canonical names for the builders'
    `organism_names` (backlog 2.8).

    - `None` (or blank text) → `None`: no filter, no query.
    - `str` → the resolver's `organisms` (several when a genus pools
      strains; `[]` when nothing matches → the builder returns 0 rows).
    - `list[str]` → each entry resolved, unioned in first-seen order,
      duplicates dropped; unresolved entries are skipped.
    - `include_geneless=True` (only `list_publications`) appends the
      gene-less taxa the text matched.
    """
    if organism is None:
        return None
    if isinstance(organism, str):
        if not organism.strip():
            return None
        entries = [organism]
    else:
        entries = list(organism)
    out: list[str] = []
    for entry in entries:
        for name in _resolve_organism_entry(
                conn, entry, include_geneless=include_geneless):
            if name not in out:
                out.append(name)
    return out


def _organism_inputs(
    organisms: list[str] | None, conn,
) -> tuple[list[dict] | None, list[str] | None]:
    """Per-entry resolution for the list-param tools (`genes_by_homolog_group`,
    `differential_expression_by_ortholog`): returns
    (`organism_inputs=[{"input": raw, "names": [...]}, ...]` for the
    diagnostics builders, the first-seen union for `organism_names`).
    `(None, None)` when `organisms` is None."""
    if organisms is None:
        return None, None
    inputs: list[dict] = []
    union: list[str] = []
    for entry in organisms:
        names = _resolve_organism_entry(conn, entry)
        inputs.append({"input": entry, "names": names})
        for n in names:
            if n not in union:
                union.append(n)
    return inputs, union


def _organism_resolves(conn, organism: str | None) -> bool:
    """True if `organism` resolves to at least one gene-bearing
    OrganismTaxon. Shared existence check behind `_organism_zero_match_warning`
    and `_assay_organism_warnings` (llm-review 2b.3 Task 5) — one query,
    reused rather than re-run per caller.
    """
    if not organism:
        return False
    return bool(_resolve_organism_entry(conn, organism))


_UNRESOLVED = object()


def _organism_zero_match_warning(
    conn, organism: str | None, names=_UNRESOLVED,
) -> list[str]:
    """Warn when a scalar `organism` filter resolves to no OrganismTaxon.

    Runs the same tiered resolve query
    `_validate_organism_inputs` uses (`build_resolve_organism_for_organism`,
    gated on `gene_count > 0`) without raising — for tools that treat an
    unmatched organism as a normal empty result rather than a hard error.
    Tools that already raise via `_validate_organism_inputs` (or otherwise
    already surface a zero-match organism, e.g. `not_found.organism`) must
    not call this — it would be unreachable dead code there.
    """
    if not isinstance(organism, str) or not organism.strip():
        # A list filter (Python callers) is resolved per entry by
        # _resolve_organism_filter; this scalar check doesn't apply.
        return []
    if names is not _UNRESOLVED:
        # Backlog 2.8: the caller already resolved the organism for its
        # builders — reuse that result, no second round-trip.
        if names:
            return []
    elif _organism_resolves(conn, organism):
        return []
    return [f"organism '{organism}' matched no organism — see list_organisms()"]


def _assay_organism_warnings(
    conn, organism: str | None, names=_UNRESOLVED,
) -> list[str]:
    """Organism warnings for the MetaboliteAssay-anchored tools
    (`list_metabolite_assays`, `assays_by_metabolite`), llm-review 2b.3
    Task 5:

    1. `organism` resolves to no gene-bearing OrganismTaxon at all — same
       message as `_organism_zero_match_warning`.
    2. `organism` resolves genomically (has genes) but has zero
       MetaboliteAssay nodes — the metabolomics layer is a separate
       empty-data-layer axis from genomic presence (e.g. a genome-only /
       expression-only organism has genes but was never assayed). Two-stage
       so the (potentially large) full organism-name list is only fetched
       when the cheap targeted existence check comes back empty: a single
       `MATCH (a:MetaboliteAssay) RETURN collect(DISTINCT a.organism_name)`
       runs at most once per call, only for a resolved organism with zero
       assays.

    Never both at once — case 2 only runs when case 1 didn't fire.

    `names`: the caller's already-resolved organism names (backlog 2.8) —
    reused instead of a second resolver round-trip.
    """
    if not organism or not organism.strip():
        return []
    if names is _UNRESOLVED:
        names = _resolve_organism_entry(conn, organism)
    if not names:
        return [f"organism '{organism}' matched no organism — see list_organisms()"]

    exists_rows = conn.execute_query(
        "MATCH (a:MetaboliteAssay) "
        "WHERE a.organism_name IN $organism_names "
        "RETURN count(a) > 0 AS has_assays",
        organism_names=list(names),
    )
    has_assays = exists_rows[0]["has_assays"] if exists_rows else False
    if has_assays:
        return []

    names_rows = conn.execute_query(
        "MATCH (a:MetaboliteAssay) RETURN collect(DISTINCT a.organism_name) AS orgs"
    )
    assay_orgs = sorted(
        o for o in (names_rows[0]["orgs"] if names_rows else []) if o
    )
    return [
        f"organism '{organism}' has no metabolomics assays — organisms "
        f"with assays: {', '.join(assay_orgs)}"
    ]


def _classify_dm_kind_mismatch(
    diagnostics: list[dict],
    expected_kind: str,
    derived_metric_ids: list[str] | None,
    metric_types: list[str] | None,
) -> tuple[list[dict], list[str], list[str], list[str], list[str], list[str]]:
    """Partition kind-agnostic DM diagnostics rows for the genes_by_*_metric
    drill-downs (llm-review 2b.3).

    `diagnostics` comes from a diagnostics builder that no longer hardcodes
    `value_kind` — it can contain DMs of ANY kind matching the
    id/metric_type selection + other scoping filters. This splits that
    into the kind-correct subset (what the rest of the tool operates on)
    plus the not_found_* / not_matched_* buckets:

    - not_found_ids / not_found_metric_types: absent from `diagnostics`
      entirely (regardless of kind) — the id/metric_type doesn't exist,
      or was excluded by a non-kind scoping filter (compartment, ...).
    - not_matched_ids / not_matched_metric_types: present in `diagnostics`
      but every matching DM has a different `value_kind` — genuinely
      exists, wrong tool. Each gets a sibling-tool warning appended.

    Returns (correct_kind_rows, not_found_ids, not_matched_ids,
    not_found_metric_types, not_matched_metric_types, warnings).
    """
    surviving_ids_all = {d["derived_metric_id"] for d in diagnostics}
    surviving_mt_all = {d["metric_type"] for d in diagnostics}

    not_found_ids = [
        x for x in (derived_metric_ids or []) if x not in surviving_ids_all
    ]
    not_found_metric_types = [
        x for x in (metric_types or []) if x not in surviving_mt_all
    ]

    correct_kind = [d for d in diagnostics if d["value_kind"] == expected_kind]
    wrong_kind_by_id = {
        d["derived_metric_id"]: d["value_kind"]
        for d in diagnostics if d["value_kind"] != expected_kind
    }

    warnings: list[str] = []
    not_matched_ids = [
        x for x in (derived_metric_ids or []) if x in wrong_kind_by_id
    ]
    for x in not_matched_ids:
        kind = wrong_kind_by_id[x]
        warnings.append(
            f"{x} exists as value_kind={kind} — use genes_by_{kind}_metric"
        )

    not_matched_metric_types: list[str] = []
    if metric_types:
        for mt in metric_types:
            kinds_for_mt = {
                d["value_kind"] for d in diagnostics if d["metric_type"] == mt
            }
            if not kinds_for_mt:
                continue  # absent entirely — already in not_found_metric_types
            if expected_kind not in kinds_for_mt:
                other_kind = sorted(kinds_for_mt)[0]
                not_matched_metric_types.append(mt)
                warnings.append(
                    f"{mt} exists as value_kind={other_kind} — use "
                    f"genes_by_{other_kind}_metric"
                )

    return (
        correct_kind, not_found_ids, not_matched_ids,
        not_found_metric_types, not_matched_metric_types, warnings,
    )


def _classify_dm_organism_mismatch(
    diagnostics: list[dict], organism: str | None,
    organism_names: list[str] | None = None,
) -> tuple[list[dict], str | None, list[str]]:
    """Filter kind-correct DM diagnostics rows to the canonical names
    `organism` resolved to (`organism_names`, exact match — the same tiered
    resolver every organism filter uses) — done in Python so a kind-correct
    DM outside the requested organism can be reported as
    `not_matched_organism` instead of silently vanishing (llm-review 2b.3).

    `not_matched_organism` is set only when `diagnostics` was non-empty
    BEFORE this filter (the selected DM(s) genuinely exist) but none of
    them touch the requested organism — never when `diagnostics` was
    already empty for an unrelated reason (id/metric_type doesn't exist,
    scoping filters excluded it).

    Returns (organism_filtered_rows, not_matched_organism, warnings).
    """
    if not organism or organism_names is None:
        return diagnostics, None, []

    wanted = set(organism_names)
    matched = [d for d in diagnostics if d.get("organism_name") in wanted]
    if diagnostics and not matched:
        dm_organisms = sorted({
            d["organism_name"] for d in diagnostics if d.get("organism_name")
        })
        warning = (
            f"organism '{organism}' has no edges for the selected DM(s); "
            f"they belong to: {', '.join(dm_organisms)}"
        )
        return [], organism, [warning]
    return matched, None, []


# ---------------------------------------------------------------------------
# Bare ontology-term / ortholog-group ID coercion (llm-review 2b.3 Task 2).
# Deterministic regex table, tried in order, first match wins. Unlike the
# metabolite-ID coercion below (`_canonicalize_metabolite_ids`), this is a
# pure local regex — no DB round trip and no ambiguity, since a bare
# accession maps onto exactly one ontology / OG source. Patterns verified
# against live KG IDs (go:0098045, kegg.pathway:ko01100,
# kegg.orthology:K##### , pfam:PF#####, interpro:IPR######, ec:2.-.-.-,
# cazy:GT2, merops.family:S33, ncbifam:TIGR00254, tcdb:3.A.1...,
# cyanorak:CK_########, eggnog:1H29V@1129 / eggnog:COG0592@2).
# ---------------------------------------------------------------------------

_TERM_ID_COERCIONS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"^(?:kegg\.pathway:)?(?:map|ko)?(\d{5})$"), "kegg.pathway:ko{0}"),
    (re.compile(r"^(?:kegg\.orthology:|kegg:|ko:)?(K\d{5})$", re.I), "kegg.orthology:{0}"),
    (re.compile(r"^(?:go:)?(?:GO:)?(\d{7})$"), "go:{0}"),
    (re.compile(r"^(?:pfam:)?(PF\d{5})$", re.I), "pfam:{0}"),
    (re.compile(r"^(?:interpro:)?(IPR\d{6})$", re.I), "interpro:{0}"),
    (re.compile(r"^(?:tcdb:)?(\d\.[A-Z]\.\d+(?:\.\d+){0,2})$"), "tcdb:{0}"),
    (re.compile(r"^(?:ec:)?(\d+(?:\.(?:\d+|-)){3})$"), "ec:{0}"),
    (re.compile(r"^(?:cazy:)?((?:GH|GT|PL|CE|AA|CBM)\d+(?:_\d+)?)$"), "cazy:{0}"),
    (re.compile(r"^(?:merops\.family:)?([ACGMNPSTUI]\d{2}[A-Z]?)$"), "merops.family:{0}"),
    (re.compile(r"^(?:ncbifam:)?((?:TIGR|NF)\d{5,6})$"), "ncbifam:{0}"),
]
_GROUP_ID_COERCIONS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"^(?:cyanorak:)?(CK_\d{8})$"), "cyanorak:{0}"),
    (re.compile(r"^(?:eggnog:)?((?:COG|ENOG|[0-9A-Z]{5,7})\d*@\d+)$"), "eggnog:{0}"),
]


def _coerce_ids(
    ids: list[str] | None, rules: list[tuple[re.Pattern, str]],
) -> tuple[list[str] | None, dict[str, list[str]]]:
    """Coerce bare ontology-term / ortholog-group IDs to their canonical form.

    Tries each `(pattern, template)` rule in order; the first match wins
    and the input is rewritten via `template.format(match.group(1))` (e.g.
    `'ko00910'` -> `'kegg.pathway:ko00910'`, `'CK_00000570'` ->
    `'cyanorak:CK_00000570'`). Already-canonical or non-matching input
    passes through unchanged (every pattern's prefix group is optional, so
    a canonical ID round-trips to itself and is never reported as coerced).

    Returns `(canonical ids in first-seen input order with duplicates
    removed, {input: [canonical]} for the ones that changed)`. Duplicates
    are dropped after coercion, so `['cyanorak:CK_00000570',
    'CK_00000570']` reaches the query once and counts are not doubled.

    The alias-map shape — a list per input — mirrors
    `_canonicalize_metabolite_ids`'s `resolved_aliases` for cross-tool
    consistency, even though every match here is 1:1 (no collision is
    possible: unlike a metabolite xref, a bare term/group accession cannot
    resolve to more than one canonical ID).

    `None` / `[]` pass through unchanged (mirrors the metabolite coercer).
    """
    if not ids:
        return ids, {}
    canonical: list[str] = []
    seen: set[str] = set()
    resolved: dict[str, list[str]] = {}
    for raw in ids:
        canonical_form = raw
        for pattern, template in rules:
            m = pattern.match(raw)
            if m:
                accession = m.group(1)
                # Case-insensitive rules (kegg.orthology, pfam, interpro)
                # accept a lowercase accession but the KG's canonical form
                # is uppercase — normalise before substitution so the
                # coerced ID actually matches Metabolite/Term.id downstream.
                if pattern.flags & re.IGNORECASE:
                    accession = accession.upper()
                canonical_form = template.format(accession)
                break
        if canonical_form not in seen:
            seen.add(canonical_form)
            canonical.append(canonical_form)
        if canonical_form != raw:
            resolved[raw] = [canonical_form]
    return canonical, resolved


def _case_mismatch_warnings(
    conn: GraphConnection, not_found: list[str],
) -> list[str]:
    """Warn when a not_found locus_tag differs only by case from a real one.

    One extra lookup over the not_found batch (`toUpper(g.locus_tag) IN
    $upper`) — advisory only, never changes which rows come back and never
    normalises the input. No uppercase normalisation of locus_tags: ~20,700
    real `Gene.locus_tag` values are case-mixed KG-wide (e.g.
    'A9601_pseudoVIMSS1362517'), so case is significant and a blanket
    upper() would silently change which gene an ambiguous-cased input
    resolves to.

    Self-match guard: some callers scope their own `not_found` to one
    organism (e.g. a gene that exists, just under a different organism than
    requested) rather than to global existence — for those, a tag can land
    in `not_found` even though a Gene with the exact same spelling exists.
    Skip that case (`existing == tag`) so the warning never fires when
    nothing actually differs by case.
    """
    if not not_found:
        return []
    cypher, params = build_locus_tag_case_matches(not_found=not_found)
    rows = conn.execute_query(cypher, **params)
    by_upper: dict[str, list[str]] = {}
    for r in rows:
        by_upper.setdefault(r["locus_tag"].upper(), []).append(r["locus_tag"])
    warnings: list[str] = []
    for tag in not_found:
        for existing in by_upper.get(tag.upper(), []):
            if existing == tag:
                continue
            warnings.append(f"{tag} not found; '{existing}' differs only by case")
    return warnings


# Categorical filter params -> where their allowed values live.
_CATEGORICAL_VALUE_SOURCE: dict[str, tuple[str, str]] = {
    "evidence": ("edge", "evidence"),
    "sources": ("edge", "sources"),
    "call_class": ("edge", "call_class"),
    "tcdb_call": ("edge", "tcdb_call"),
    "interpro_type": ("node", "interpro_type"),
    "module_type": ("node", "module_type"),
}


def _validate_categorical_values(
    conn, ontology: str, filters: dict,
) -> list[str]:
    """Check categorical filter values against the graph's vocabulary.

    Silent when the vocabulary yields nothing — an unknown value is only
    ever rejected against a known allowed set.
    """
    warns: list[str] = []
    cfg = ONTOLOGY_CONFIG.get(ontology, {})
    for param, value in filters.items():
        if param not in _CATEGORICAL_VALUE_SOURCE:
            continue
        kind, prop = _CATEGORICAL_VALUE_SOURCE[param]
        applies_to = cfg.get("gene_rel") if kind == "edge" else cfg.get("label")
        if not applies_to:
            continue
        read = _read_vocab_values(conn, applies_to, prop, kind)
        if read["warning"]:
            warns.append(read["warning"])
        allowed = read["values"]
        if not allowed:
            continue
        wanted = value if isinstance(value, list) else [value]
        unknown = [v for v in wanted if v not in allowed]
        if unknown:
            # Point at list_filter_values only when it serves this param.
            hint = (
                f" Call list_filter_values(filter_type='{param}') for the "
                "full set."
                if param in _TRUST_FILTER_VALUE_SPECS
                or param in _ORDERED_VOCABS else ""
            )
            raise ValueError(
                f"Unknown {param} value(s) {', '.join(map(repr, unknown))} "
                f"for ontology '{ontology}'. Allowed: "
                f"{', '.join(map(str, allowed))}.{hint}"
            )
    return warns


# Annotation-trust `filter_type` values -> where their allowed values live.
# `scope` says how the owning ontologies are found in ONTOLOGY_CONFIG:
# "trust_axis" (the axis is declared), "compact_edge", "verbose_edge", or an
# explicit ontology list for the node-side term-character values.
_TRUST_FILTER_VALUE_SPECS: dict[str, dict] = {
    "evidence": {"kind": "edge", "prop": "evidence", "scope": "trust_axis"},
    "sources": {"kind": "edge", "prop": "sources", "scope": "trust_axis"},
    "call_class": {"kind": "edge", "prop": "call_class",
                   "scope": "compact_edge"},
    "best_hit_kind": {"kind": "edge", "prop": "best_hit_kind",
                      "scope": "verbose_edge"},
    "pfam_support": {"kind": "edge", "prop": "pfam_support",
                     "scope": "verbose_edge"},
    "tcdb_call": {"kind": "edge", "prop": "tcdb_call",
                  "scope": "compact_edge"},
    "tcdb_gate": {"kind": "edge", "prop": "tcdb_gate",
                  "scope": "compact_edge"},
    "direction": {"kind": "node", "prop": "direction",
                  "ontologies": ["tcdb"]},
    "interpro_type": {"kind": "node", "prop": "interpro_type",
                      "ontologies": ["interpro"]},
    "ncbifam_family_type": {"kind": "node", "prop": "family_type",
                            "ontologies": ["ncbifam"]},
    "merops_catalytic_type": {"kind": "node", "prop": "catalytic_type",
                              "ontologies": ["merops"]},
    "merops_family_class": {"kind": "node", "prop": "family_class",
                            "ontologies": ["merops"]},
}


def _trust_value_owners(filter_type: str, ontology: str | None) -> list[str]:
    """Ontology keys whose config declares this filter_type's property."""
    spec = _TRUST_FILTER_VALUE_SPECS[filter_type]
    prop = spec["prop"]
    scope = spec.get("scope")
    owners: list[str] = []
    for key, cfg in ONTOLOGY_CONFIG.items():
        if scope == "trust_axis":
            hit = prop in ontology_trust_axes(key)
        elif scope == "compact_edge":
            hit = prop in (cfg.get("compact_edge") or {})
        elif scope == "verbose_edge":
            hit = prop in {p for p, _c in verbose_edge_pairs(cfg)}
        else:
            hit = key in spec.get("ontologies", [])
        if hit:
            owners.append(key)
    if ontology is not None:
        owners = [o for o in owners if o == ontology]
    return owners


def _trust_filter_values(
    conn, filter_type: str, ontology: str | None,
) -> tuple[list[dict], list[str], str | None]:
    """Allowed values for one annotation-trust filter_type.

    One row per distinct value, carrying every edge type or label it applies
    to, so a reader can see that `evidence` means the same thing everywhere.

    Description parity with `cluster_type` (backlog 2.3): the property-level
    vocabulary text is returned once (third element, for the envelope — the
    first owner's when several edge types carry the property); rows carry
    only the per-value text from `value_descriptions`, and the row key is
    absent when no owner has any (sparse row).
    """
    spec = _TRUST_FILTER_VALUE_SPECS[filter_type]
    kind, prop = spec["kind"], spec["prop"]
    applies_to_keys = []
    for key in _trust_value_owners(filter_type, ontology):
        cfg = ONTOLOGY_CONFIG[key]
        target = cfg.get("gene_rel") if kind == "edge" else cfg.get("label")
        if target and target not in applies_to_keys:
            applies_to_keys.append(target)

    aggregated: dict[str, dict] = {}
    warns: list[str] = []
    property_description: str | None = None
    for applies_to in applies_to_keys:
        read = _read_vocab_values(conn, applies_to, prop, kind, cache=False)
        if read["warning"]:
            warns.append(read["warning"])
        property_description = property_description or read["description"]
        for value in read["values"]:
            row = aggregated.setdefault(value, {
                "value": value,
                "applies_to": [],
                "source": read["source"],
            })
            if applies_to not in row["applies_to"]:
                row["applies_to"].append(applies_to)
            text = read["value_descriptions"].get(value)
            if text and "description" not in row:
                row["description"] = text
    return list(aggregated.values()), warns, property_description


def _trust_axes_filter_values(ontology: str | None) -> list[dict]:
    """Which trust axes each ontology carries, read from the registry."""
    aggregated: dict[str, dict] = {}
    for key in ONTOLOGY_CONFIG:
        if ontology is not None and key != ontology:
            continue
        for axis in ontology_trust_axes(key):
            row = aggregated.setdefault(axis, {
                "value": axis,
                "applies_to": [],
                "description": _TRUST_AXIS_DESCRIPTIONS.get(axis),
                "source": "config",
            })
            row["applies_to"].append(key)
    return list(aggregated.values())


def _link_kind_filter_values(ontology: str | None) -> list[dict]:
    """The bridge kinds terms link out on, read from the registry."""
    aggregated: dict[str, dict] = {}
    for key, cfg in ONTOLOGY_CONFIG.items():
        if ontology is not None and key != ontology:
            continue
        for bridge in cfg.get("bridges_out") or []:
            if len(bridge) < 3:
                continue
            link_kind = bridge[2]
            row = aggregated.setdefault(link_kind, {
                "value": link_kind,
                "applies_to": [],
                "description": None,
                "source": "config",
            })
            if key not in row["applies_to"]:
                row["applies_to"].append(key)
    return list(aggregated.values())


def _require_interpro_stratum(ontology: str, interpro_type: str | None) -> None:
    """InterPro enrichment must name one stratum.

    InterPro entry types are separate strata, not levels of one hierarchy.
    Pooling them puts families, domains and homologous superfamilies in the
    same test and the result reads as significance where it is only overlap.
    """
    if ontology == "interpro" and interpro_type is None:
        raise ValueError(
            "interpro_type is required when ontology='interpro'. InterPro "
            "entry types are separate strata, not levels of one hierarchy — "
            "pick one (e.g. 'FAMILY', 'DOMAIN', 'HOMOLOGOUS_SUPERFAMILY'). "
            "Call list_filter_values(filter_type='interpro_type') for the "
            "full set."
        )


def _enrichment_trust_params(
    ontology: str, trust_filters: dict, interpro_type: str | None,
) -> dict:
    """The trust block enrichment envelopes echo back.

    `background_filtered` counts only the *edge* filters. A facet
    (`interpro_type`, `tree`, `module_type`) selects which terms are tested;
    it never removes a gene from the universe, so it does not make the
    background narrower than the organism. `module_type` is echoed from
    `trust_filters` (None when not requested).
    """
    narrowing = [p for p in trust_filters if _facet_owner(p) is None]
    return {
        "filters_applied": dict(trust_filters),
        "trust_axes": {ontology: ontology_trust_axes(ontology)},
        "background_filtered": bool(narrowing),
        "interpro_type": interpro_type,
        "module_type": trust_filters.get("module_type"),
    }


# Gene x term row columns the KG's TCDB cleanup retired from TCDB rows (some
# are still owned by MEROPS / others). Stripped whenever the row's ontology
# does not own them, so a stale projection never reaches a caller.
_RETIRED_ROW_COLUMNS = frozenset({
    "attachment_depth", "evidence_score", "confidence_score",
    "source_agreement", "pfam_support", "go_support", "consensus_n",
})


@lru_cache(maxsize=1)
def _owned_row_columns() -> frozenset[str]:
    """Union of every column any registered ontology owns on a gene x term row."""
    return frozenset({
        col
        for ont in ALL_ONTOLOGIES
        for col in ontology_row_columns(ont, verbose=True)
    })


def _strip_unowned_columns(rows: list[dict], ontology: str, verbose: bool) -> None:
    """Drop columns the ontology does not own; keep owned-but-null ones.

    A null in an owned column is information (a single-source edge has no
    tier, a PROSITE-only match has no e-value); a null in a column the
    ontology never carries is noise.
    """
    owned = set(ontology_row_columns(ontology, verbose=verbose))
    drop = (_owned_row_columns() | _RETIRED_ROW_COLUMNS) - owned
    if not drop:
        return
    for r in rows:
        for col in drop:
            r.pop(col, None)


_EDGE_DESCRIPTIONS_PATH = (
    Path(__file__).parent.parent / "config" / "edge_descriptions.yaml"
)


@lru_cache(maxsize=1)
def _edge_descriptions() -> dict[str, str]:
    """`{relationship_type: description}` from `config/edge_descriptions.yaml`
    (hand-authored caveats; `{}` when the file is absent or empty)."""
    try:
        data = yaml.safe_load(_EDGE_DESCRIPTIONS_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return {str(k): str(v) for k, v in (data or {}).items()}


@listify_bare_str
def kg_schema(
    labels: list[str] | None = None,
    relationship_types: list[str] | None = None,
    section: Literal["nodes", "relationships", "both"] = "both",
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Get the knowledge graph schema as a plain dict.

    `labels` / `relationship_types` restrict introspection to those values
    (unknown ones are reported, not an error); `section` skips the other
    half of the schema entirely. Omit all three for the full dump.

    Returns dict with keys:
      nodes: {label: {properties: {name: type}}}
      relationships: {type: {source_labels, target_labels, properties,
        description?}} — `description` (str) is present only on types that
        carry a curated caveat (e.g. the four GO transport edges
        `Molecular_function_transports_metabolite`, ...): read it before
        querying that edge with run_cypher.
      not_found_labels: labels requested but absent from the KG
      not_found_relationship_types: relationship types requested but absent
      warnings: always [] (unknown inputs are reported in the two
        not_found_* lists above)
    """
    conn = _default_conn(conn)

    not_found_labels: list[str] = []
    valid_labels = None
    if labels is not None:
        all_labels = set(conn.get_labels())
        valid_labels = [label for label in labels if label in all_labels]
        not_found_labels = sorted(set(labels) - all_labels)

    not_found_relationship_types: list[str] = []
    valid_relationship_types = None
    if relationship_types is not None:
        all_rel_types = set(conn.get_relationship_types())
        valid_relationship_types = [rt for rt in relationship_types if rt in all_rel_types]
        not_found_relationship_types = sorted(set(relationship_types) - all_rel_types)

    schema = load_schema_from_neo4j(
        conn,
        labels=valid_labels,
        relationship_types=valid_relationship_types,
        section=section,
        with_counts=False,
    )
    result = schema.to_dict()
    descriptions = _edge_descriptions()
    for rel_type, rel in (result.get("relationships") or {}).items():
        desc = descriptions.get(rel_type)
        if desc is not None and isinstance(rel, dict):
            rel["description"] = desc
    result["not_found_labels"] = not_found_labels
    result["not_found_relationship_types"] = not_found_relationship_types
    result["warnings"] = []
    return result


def resolve_gene(
    identifier: str,
    organism: str | None = None,
    limit: int | None = None,
    offset: int = 0,
    summary: bool = False,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Resolve a gene identifier to matching graph nodes.

    Returns dict with keys: total_matching, by_organism, returned, offset,
    truncated, warnings, results.
    Per result: locus_tag, gene_name, product, organism_name.

    warnings: one note when `organism` matches no organism (the result is
    then empty — check this before reading 0 matches as "no such gene");
    [] otherwise, summary=True included.

    by_organism is capped to 10 entries on every call, summary=True included
    (`by_organism_truncated: True` when trimmed); summary=True returns
    results=[], returned=0, truncated = total_matching > 0.
    """
    if not identifier or not identifier.strip():
        logger.debug("resolve_gene: empty identifier")
        raise ValueError("identifier must not be empty.")
    conn = _default_conn(conn)
    organism_names = _resolve_organism_filter(organism, conn)
    warnings = _organism_zero_match_warning(
        conn, organism, names=organism_names)
    cypher, params = build_resolve_gene(
        identifier=identifier,
        organism_names=organism_names,
    )
    all_results = conn.execute_query(cypher, **params)
    total = len(all_results)

    # Compute by_organism from all matching results
    org_counts: dict[str, int] = {}
    for row in all_results:
        org = row.get("organism_name", "Unknown")
        org_counts[org] = org_counts.get(org, 0) + 1
    by_organism = sorted(
        [{"organism_name": k, "count": v} for k, v in org_counts.items()],
        key=lambda x: x["count"],
        reverse=True,
    )

    if summary:
        results = []
    else:
        results = all_results[offset:offset + limit] if limit else all_results[offset:]
    envelope = {
        "total_matching": total,
        "by_organism": by_organism,
        "returned": len(results),
        "offset": offset,
        "truncated": (total > 0) if summary else (total > offset + len(results)),
        "warnings": warnings,
        "results": results,
    }
    # backlog 2d.2: capped on summary calls too, so summary=True stays smaller
    # than a default page.
    return _cap_breakdowns(envelope, ("by_organism",), summary=False)


@listify_bare_str
def genes_by_function(
    search_text: str,
    organism: str | None = None,
    gene_categories: list[str] | None = None,
    min_quality: int = 0,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Search genes by functional annotation text.

    search_text is Lucene syntax; multi-word input is OR'd — quote the
    phrase or join with AND for an exact/combined match.

    Returns dict with keys: total_search_hits, total_matching,
    by_organism, by_category, score_max, score_median, warnings,
    returned, truncated, results.
    Per result: locus_tag, gene_name, product, organism_name,
    gene_category, annotation_quality, score.
    Verbose adds: function_description, gene_summary.

    warnings: an empty intersection (search_text hit, filters left 0 rows),
    a `gene_categories` value not in the live vocabulary, or an
    `organism` that matches no OrganismTaxon. Advisory only — never
    changes which rows are returned.

    Raises ValueError if search_text is empty.
    """
    search_text = _normalize_search_text(search_text)
    if not search_text or not search_text.strip():
        raise ValueError("search_text must not be empty.")
    if summary:
        limit = 0

    conn = _default_conn(conn)
    warnings = _closed_vocab_warnings(conn, gene_categories=gene_categories)
    organism_names = _resolve_organism_filter(organism, conn)
    warnings += _organism_zero_match_warning(
        conn, organism, names=organism_names)
    filter_kwargs = dict(
        search_text=search_text, organism_names=organism_names,
        gene_categories=gene_categories, min_quality=min_quality,
    )

    def _run_summary(st=search_text, final=False):
        kw = {**filter_kwargs, "search_text": st}
        cypher, params = build_genes_by_function_summary(**kw)
        if final:
            return _run_fulltext(conn, cypher, params, st)[0]
        return conn.execute_query(cypher, **params)[0]

    def _run_detail(st=search_text, final=False):
        kw = {**filter_kwargs, "search_text": st}
        cypher, params = build_genes_by_function(
            **kw, verbose=verbose, limit=limit, offset=offset,
        )
        if final:
            return _run_fulltext(conn, cypher, params, st)
        return conn.execute_query(cypher, **params)

    # Always run summary query
    try:
        raw_summary = _run_summary()
    except Neo4jClientError:
        logger.debug("genes_by_function: Lucene parse error, retrying with escaped query")
        escaped = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
        raw_summary = _run_summary(st=escaped, final=True)
        filter_kwargs["search_text"] = escaped

    total_matching = raw_summary["total_matching"]
    envelope = {
        "total_search_hits": raw_summary["total_search_hits"],
        "total_matching": total_matching,
        "by_organism": _rename_freq(raw_summary["by_organism"], "organism_name"),
        "by_category": _rename_freq(raw_summary["by_category"], "category"),
        "score_max": raw_summary["score_max"],
        "score_median": raw_summary["score_median"],
    }

    # Empty intersection: the fulltext search hit, but organism /
    # gene_categories / min_quality left nothing. Without this a caller who
    # reads only total_matching sees a bare 0 and concludes "no such genes
    # here" (upstream ticket 2026-08 #1: gene_categories=['Transport'] is a
    # real but small category; most transporters sit under 'Inorganic ion
    # transport').
    hits = envelope["total_search_hits"]
    active = [f"{k}={v!r}" for k, v in (
        ("organism", organism), ("gene_categories", gene_categories),
        ("min_quality", min_quality or None)) if v is not None]
    # Skipped when a vocabulary / organism warning already explains the zero.
    if hits > 0 and total_matching == 0 and active and not warnings:
        warnings.append(
            f"search_text matched {hits} genes but {', '.join(active)} left"
            " none — an empty intersection, not an absence of matching genes."
            " Re-run without the filter and read by_organism / by_category"
            " to see where the hits fall (gene_category values are exact —"
            " list_filter_values(filter_type='gene_category')).")
    envelope["warnings"] = warnings

    # Detail query — skip when limit=0
    if limit == 0:
        envelope["returned"] = 0
        envelope["offset"] = offset
        envelope["truncated"] = total_matching > 0
        envelope["results"] = []
        return _cap_breakdowns(envelope, ("by_organism",), summary=summary)

    try:
        results = _run_detail()
    except Neo4jClientError:
        if filter_kwargs["search_text"] == search_text:
            # Not yet escaped (summary succeeded without retry)
            logger.debug("genes_by_function detail: Lucene parse error, retrying")
            escaped = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
            results = _run_detail(st=escaped, final=True)
        else:
            raise

    envelope["returned"] = len(results)
    envelope["offset"] = offset
    envelope["truncated"] = total_matching > offset + len(results)
    envelope["results"] = results
    return _cap_breakdowns(envelope, ("by_organism",), summary=summary)


@listify_bare_str
def gene_overview(
    locus_tags: list[str],
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Get overview of genes: identity + data availability signals.

    Returns dict with keys: total_matching, by_organism, by_category,
    by_annotation_type, has_expression, has_significant_expression,
    has_orthologs, has_clusters, has_discussed, top_discussing_publications,
    returned, truncated, not_found, warnings, results.

    warnings: a not_found locus_tag that differs only by case from a real
    Gene.locus_tag (e.g. 'pmm0001' vs 'PMM0001'). Advisory only — locus_tags
    are never case-normalised (the KG carries case-mixed real tags).
    Per result: locus_tag, gene_name, product, gene_category,
    annotation_quality, organism_name, annotation_types,
    expression_edge_count, significant_up_count, significant_down_count,
    closest_ortholog_group_size, closest_ortholog_genera,
    cluster_membership_count, cluster_types, discussed_in_publication_count,
    plus the chemistry signals reaction_count, catalyzed_metabolite_count,
    evidence_sources (chemistry routes; 'transport' means the gene has a
    direct TCDB system call curated with a substrate), and the TCDB pair:
    transported_metabolite_count (distinct Metabolite substrates of the
    systems the gene points at directly, `tcdb_gate='direct'` — the same set
    metabolites_by_gene's direct transport rows enumerate) and
    tcdb_best_hit_identity (float | None, percent — identity of the gene's
    rank-1 DIAMOND best hit, read live and not gated: it is reported even
    when the hit is a weak `below_gate` one, as a "how close is the nearest
    characterised system" hint; rank with it, don't filter; None when the
    gene has no best hit).
    go_transport_metabolite_count (int, 0 default) mirrors
    transported_metabolite_count for the GO route: distinct Metabolite
    targets reached through the gene's own GO terms. It counts term
    definitions, not gene facts; ChemicalRole targets and is_a-inherited
    targets are not counted. Drill in with metabolites_by_gene.
    Rows also carry the protease / family-domain routing trio:
    merops_classes (list — 'peptidase' vs 'nonpeptidase_homolog', the
    catalytically-dead homologs), ncbifam_family_count (int, 0 default) and
    merops_evidence_score_max (float | None — None means no MEROPS call at
    all, 0 means an uncorroborated one; rank with it, don't filter).
    Rows also carry tcdb_assignment_count (int, 0 default — the KG
    precompute: distinct gate-passing TCDB targets of the gene, minus any
    that is an ancestor of another; most targets are systems or
    subfamilies; 0 means no gate-passing TCDB call) and cazy_family_count
    (int, 0 default — distinct CAZy families, precomputed on the gene).
    Drill in with gene_ontology_terms(ontology=['tcdb'] or ['cazy']).
    Envelope adds by_merops_class, has_ncbifam, has_tcdb (input genes with
    tcdb_assignment_count > 0) and has_cazy (ints — input genes with at
    least one family of that kind).
    Verbose adds: gene_summary, function_description, all_identifiers,
    discussed_in_publications (list of {doi, prominence, evidence}; see
    discussed_by_publication for a paper's full discussed set).

    Raises ValueError if locus_tags is empty.
    """
    if not locus_tags:
        raise ValueError("locus_tags must not be empty.")
    if summary:
        limit = 0

    conn = _default_conn(conn)

    # Summary query — always runs
    sum_cypher, sum_params = build_gene_overview_summary(locus_tags=locus_tags)
    raw_summary = conn.execute_query(sum_cypher, **sum_params)[0]

    total_matching = raw_summary["total_matching"]
    _KIND_FIELD_MAP = [
        ("numeric_metric_count", "numeric"),
        ("boolean_metric_count", "boolean"),
        ("categorical_metric_count", "categorical"),
    ]
    _VERBOSE_DM_FIELDS = (
        "numeric_metric_count", "boolean_metric_count", "categorical_metric_count",
        "numeric_metric_types_observed", "boolean_metric_types_observed",
        "categorical_metric_types_observed", "compartments_observed",
    )

    envelope = {
        "total_matching": total_matching,
        "by_organism": _rename_freq(raw_summary["by_organism"], "organism_name"),
        "by_category": _rename_freq(raw_summary["by_category"], "category"),
        "by_annotation_type": _rename_freq(
            raw_summary["by_annotation_type"], "annotation_type",
        ),
        "by_annotation_state": _rename_freq(
            raw_summary.get("by_annotation_state", []), "annotation_state",
        ),
        "has_expression": raw_summary["has_expression"],
        "has_significant_expression": raw_summary["has_significant_expression"],
        "has_orthologs": raw_summary["has_orthologs"],
        "has_clusters": raw_summary["has_clusters"],
        "has_derived_metrics": raw_summary["has_derived_metrics"],
        # Phase 1 plumbing (spec §6.1): count of genes in batch with non-empty
        # evidence_sources. Mirrors has_orthologs / has_clusters envelope keys.
        "has_chemistry": raw_summary.get("has_chemistry", 0),
        # Literature "discusses" arm (spec Extension 1): count of input genes
        # with >=1 discussing publication. Mirrors has_expression / has_chemistry.
        "has_discussed": raw_summary.get("has_discussed", 0),
        # Protease / family-domain routing. by_merops_class splits real
        # peptidases from catalytically-dead homologs across the batch;
        # has_ncbifam counts input genes with at least one NCBIfam family.
        "by_merops_class": _rename_freq(
            raw_summary.get("by_merops_class", []), "merops_class",
        ),
        "has_ncbifam": raw_summary.get("has_ncbifam", 0),
        # Transporter / CAZyme routing: input genes with
        # tcdb_assignment_count > 0 / >=1 CAZy family.
        "has_tcdb": raw_summary.get("has_tcdb", 0),
        "has_cazy": raw_summary.get("has_cazy", 0),
        "not_found": raw_summary["not_found"],
        "warnings": _case_mismatch_warnings(conn, raw_summary["not_found"]),
    }

    # Detail query — skip when limit=0
    if limit == 0:
        envelope["returned"] = 0
        envelope["offset"] = offset
        envelope["truncated"] = total_matching > 0
        envelope["results"] = []
        envelope["top_discussing_publications"] = []
        return envelope

    det_cypher, det_params = build_gene_overview(
        locus_tags=locus_tags, verbose=verbose, limit=limit, offset=offset,
    )
    results = conn.execute_query(det_cypher, **det_params)

    # Envelope rollup `top_discussing_publications` (spec Extension 1): one extra
    # builder call ranking publications by distinct queried-gene count — the
    # batch set-coverage signal the per-gene rows cannot yield. Same multi-query
    # orchestration shape as gene_ontology_terms. Skipped (empty rollup) when no
    # queried gene has a discussing publication — no edges to rank.
    if envelope["has_discussed"]:
        td_cypher, td_params = build_gene_overview_top_discussing_publications(
            locus_tags=locus_tags,
        )
        envelope["top_discussing_publications"] = conn.execute_query(
            td_cypher, **td_params,
        )
    else:
        envelope["top_discussing_publications"] = []

    # Synthesize compact DM fields; strip verbose-only fields in compact mode
    for r in results:
        counts = {kind: r.get(field, 0) for field, kind in _KIND_FIELD_MAP}
        r["derived_metric_count"] = sum(counts.values())
        r["derived_metric_value_kinds"] = [k for k, v in counts.items() if v > 0]
        if not verbose:
            for f in _VERBOSE_DM_FIELDS:
                r.pop(f, None)

    envelope["returned"] = len(results)
    envelope["offset"] = offset
    envelope["truncated"] = total_matching > offset + len(results)
    envelope["results"] = results
    return envelope


_DISCUSSES_ENTITY_KINDS = ("gene", "kegg_pathway")
_DISCUSSES_PROMINENCE = ("central", "peripheral")


@listify_bare_str
def discussed_by_publication(
    publication_dois: list[str],
    entity_kind: str | None = None,
    prominence: str | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int = 50,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """List the genes and KEGG pathways each publication discusses in prose.

    Recall-biased narrative literature router over the two `discusses` edge
    types (prose mentions with prominence + evidence quote) — NOT exhaustive
    coverage and NOT DE-table expression data (use differential_expression_by_gene
    for that). Batch tool over DOIs; DOI match is case-insensitive.

    Args:
        publication_dois: Publication DOIs (case-insensitive match).
        entity_kind: Restrict to one arm: 'gene' or 'kegg_pathway'. None = both.
        prominence: Filter edges by prominence: 'central' or 'peripheral'.
        summary: Return only summary fields (forces limit=0, empty results).
        verbose: Include the full `evidence` extraction quote per row.
        limit: Max detail rows (default 50).
        offset: Skip this many detail rows (pagination).
        conn: Optional graph connection (defaults to the shared connection).

    Returns dict with keys: total_entries (all discusses edges from matched DOIs,
    before entity_kind/prominence filters), total_matching (rows after filters),
    returned, offset, truncated, by_entity_kind, by_prominence, top_kegg_pathways,
    top_publications, not_found (DOIs absent from the KG), not_matched (DOIs
    present but with no discusses edge after filters), warnings (always [];
    bad DOIs are reported in not_found / not_matched), results.
    Per result (compact): doi, entity_kind, entity_id, entity_name, organism_name
    (gene-only; None on pathway rows), prominence. Verbose adds: evidence.

    Raises ValueError if publication_dois is empty, or entity_kind / prominence
    is not a recognized value.
    """
    if not publication_dois:
        raise ValueError("publication_dois must not be empty.")
    if entity_kind is not None and entity_kind not in _DISCUSSES_ENTITY_KINDS:
        raise ValueError(
            f"Invalid entity_kind '{entity_kind}'. "
            f"Valid: {list(_DISCUSSES_ENTITY_KINDS)}"
        )
    if prominence is not None and prominence not in _DISCUSSES_PROMINENCE:
        raise ValueError(
            f"Invalid prominence '{prominence}'. "
            f"Valid: {list(_DISCUSSES_PROMINENCE)}"
        )
    if summary:
        limit = 0

    conn = _default_conn(conn)

    # DOIs are matched case-insensitively (toLower(p.doi) IN $publication_dois).
    lowered = [d.lower() for d in publication_dois]

    # Summary query — always runs.
    sum_cypher, sum_params = build_discussed_by_publication_summary(
        publication_dois=lowered, entity_kind=entity_kind, prominence=prominence,
    )
    raw_summary = conn.execute_query(sum_cypher, **sum_params)[0]

    total_matching = raw_summary["total_matching"]

    # not_found / not_matched — computed in the API by diffing the input DOIs
    # against the summary builder's resolved_dois (DOIs that resolve to a
    # Publication) and matched_dois (DOIs with >=1 edge after filters). Both
    # builder sets are lowercased; `lowered` is already lowercased. not_found =
    # never resolved; not_matched = resolved but no surviving edge.
    resolved = set(raw_summary.get("resolved_dois", []))
    matched = set(raw_summary.get("matched_dois", []))
    unique_lowered = list(dict.fromkeys(lowered))
    not_found = [d for d in unique_lowered if d not in resolved]
    not_matched = [d for d in unique_lowered if d in resolved and d not in matched]

    envelope: dict = {
        "total_entries": raw_summary["total_entries"],
        "total_matching": total_matching,
        # Rename APOC {item, count} frequency rows to the semantic key the MCP
        # breakdown models expect (parallels by_organism -> organism_name etc.).
        "by_entity_kind": _rename_freq(
            raw_summary.get("by_entity_kind", []), "entity_kind",
        ),
        "by_prominence": _rename_freq(
            raw_summary.get("by_prominence", []), "prominence",
        ),
        "top_kegg_pathways": raw_summary.get("top_kegg_pathways", []),
        "top_publications": raw_summary.get("top_publications", []),
        "not_found": not_found,
        "not_matched": not_matched,
        "warnings": [],
    }

    # Detail query — skip when limit=0 (summary mode).
    if limit == 0:
        envelope["returned"] = 0
        envelope["offset"] = offset
        envelope["truncated"] = total_matching > 0
        envelope["results"] = []
        return envelope

    det_cypher, det_params = build_discussed_by_publication(
        publication_dois=lowered, entity_kind=entity_kind, prominence=prominence,
        verbose=verbose, limit=limit, offset=offset,
    )
    results = conn.execute_query(det_cypher, **det_params)

    envelope["returned"] = len(results)
    envelope["offset"] = offset
    envelope["truncated"] = total_matching > offset + len(results)
    envelope["results"] = results
    return envelope


@listify_bare_str
def gene_details(
    locus_tags: list[str],
    summary: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Get all properties for genes (deep-dive complement to gene_overview).

    Returns dict with keys: total_matching, returned, truncated,
    not_found, warnings, results.
    Each result is a flat dict of all Gene node properties (g {.*}).

    summary=True is sugar for limit=0: results=[], summary fields only.
    not_found: input locus_tags not in KG.
    warnings: a not_found locus_tag that differs only by case from a real
    Gene.locus_tag. Advisory only — locus_tags are never case-normalised.
    """
    if not locus_tags:
        raise ValueError("locus_tags must be a non-empty list")

    if summary:
        limit = 0

    conn = _default_conn(conn)

    # Summary query — always runs
    sum_cypher, sum_params = build_gene_details_summary(locus_tags=locus_tags)
    raw_summary = conn.execute_query(sum_cypher, **sum_params)[0]

    total_matching = raw_summary["total_matching"]
    envelope: dict = {
        "total_matching": total_matching,
        "not_found": raw_summary["not_found"],
        "warnings": _case_mismatch_warnings(conn, raw_summary["not_found"]),
    }

    # Detail query — skip when limit=0
    if limit == 0:
        envelope["returned"] = 0
        envelope["offset"] = offset
        envelope["truncated"] = total_matching > 0
        envelope["results"] = []
        return envelope

    det_cypher, det_params = build_gene_details(
        locus_tags=locus_tags, limit=limit, offset=offset,
    )
    results = [r["gene"] for r in conn.execute_query(det_cypher, **det_params)]

    envelope["returned"] = len(results)
    envelope["offset"] = offset
    envelope["truncated"] = total_matching > offset + len(results)
    envelope["results"] = results
    return envelope



@listify_bare_str
def gene_homologs(
    locus_tags: list[str],
    source: str | None = None,
    taxonomic_level: str | None = None,
    max_specificity_rank: int | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Get ortholog group memberships for genes.

    Returns dict with keys: total_matching, by_organism, by_source,
    top_cyanorak_roles, top_cog_categories,
    returned, truncated, not_found, no_groups, warnings, results.
    Per result (compact): locus_tag, organism_name, group_id,
    consensus_gene_name, consensus_product, taxonomic_level, source,
    specificity_rank.
    Per result (verbose): adds member_count, organism_count, genera,
    has_cross_genus_members, description, functional_description.

    Raises ValueError if locus_tags is empty.

    summary=True is sugar for limit=0: results=[], summary fields only.
    not_found: input locus_tags not in KG.
    no_groups: genes that exist but have zero matching OGs.
    warnings: a not_found locus_tag that differs only by case from a real
    Gene.locus_tag. Advisory only — locus_tags are never case-normalised.
    """
    if not locus_tags:
        raise ValueError("locus_tags must not be empty.")
    if summary:
        limit = 0

    conn = _default_conn(conn)

    # Validate enum params
    if source is not None and source not in VALID_OG_SOURCES:
        raise ValueError(
            f"Invalid source '{source}'. Valid: {sorted(VALID_OG_SOURCES)}"
        )
    if taxonomic_level is not None and taxonomic_level not in VALID_TAXONOMIC_LEVELS:
        raise ValueError(
            f"Invalid taxonomic_level '{taxonomic_level}'. "
            f"Valid: {sorted(VALID_TAXONOMIC_LEVELS)}"
        )
    if max_specificity_rank is not None and not (
        0 <= max_specificity_rank <= MAX_SPECIFICITY_RANK
    ):
        raise ValueError(
            f"Invalid max_specificity_rank {max_specificity_rank}. "
            f"Valid: 0-{MAX_SPECIFICITY_RANK}."
        )

    filter_kwargs = dict(
        source=source, taxonomic_level=taxonomic_level,
        max_specificity_rank=max_specificity_rank,
    )

    # Summary query — always runs
    sum_cypher, sum_params = build_gene_homologs_summary(
        locus_tags=locus_tags, **filter_kwargs,
    )
    raw_summary = conn.execute_query(sum_cypher, **sum_params)[0]

    def _sorted_breakdown(freq_list, key_name):
        return sorted(
            [{key_name: f["item"], "count": f["count"]} for f in freq_list],
            key=lambda x: x["count"],
            reverse=True,
        )

    envelope = {
        "total_matching": raw_summary["total_matching"],
        "by_organism": _sorted_breakdown(raw_summary["by_organism"], "organism_name"),
        "by_source": _sorted_breakdown(raw_summary["by_source"], "source"),
        "not_found": raw_summary["not_found"],
        "no_groups": raw_summary["no_groups"],
        "top_cyanorak_roles": raw_summary["top_cyanorak_roles"],
        "top_cog_categories": raw_summary["top_cog_categories"],
        "warnings": _case_mismatch_warnings(conn, raw_summary["not_found"]),
    }

    # Detail query — skip when limit=0
    if limit == 0:
        envelope["returned"] = 0
        envelope["offset"] = offset
        envelope["truncated"] = envelope["total_matching"] > 0
        envelope["results"] = []
        return envelope

    det_cypher, det_params = build_gene_homologs(
        locus_tags=locus_tags, **filter_kwargs,
        verbose=verbose, limit=limit, offset=offset,
    )
    results = conn.execute_query(det_cypher, **det_params)

    envelope["returned"] = len(results)
    envelope["offset"] = offset
    envelope["truncated"] = envelope["total_matching"] > offset + len(results)
    envelope["results"] = results
    return envelope


# filter_type -> (property, applies_to labels/rel types, kind) for the
# closed vocabularies that live on more than one node label, or on an edge
# type rather than a node. Same read-then-pivot rule as cluster_type; rows
# union the values across labels and record which labels carry each one.
_MULTI_LABEL_VOCABS: dict[str, tuple[str, tuple[str, ...], str]] = {
    "treatment_type": ("treatment_type",
                        ("Experiment", "DerivedMetric", "MetaboliteAssay",
                         "ClusteringAnalysis"), "node"),
    "background_factors": ("background_factors",
                           ("Experiment", "DerivedMetric", "MetaboliteAssay",
                            "ClusteringAnalysis"), "node"),
    "table_scope": ("table_scope", ("Experiment",), "node"),
    "control_timing": ("control_timing", ("Experiment",), "node"),
    # DE table quality (curated per DE experiment / per DE edge)
    "data_caveats": ("data_caveats", ("Experiment",), "node"),
    "fold_change_provenance": ("fold_change_provenance", ("Experiment",), "node"),
    "fold_change_type": ("fold_change_type", ("Experiment",), "node"),
    "low_signal_basis": ("low_signal_basis", ("Experiment",), "node"),
    "low_signal_reason": ("low_signal_reason", ("Changes_expression_of",), "edge"),
    "detection_status": ("detection_status",
                         ("Assay_quantifies_metabolite",), "edge"),
    "expression_status": ("expression_status",
                         ("Changes_expression_of",), "edge"),
    "partner_role": ("partner_role", ("Tests_coculture_with",), "edge"),
    "stereo_assignment": ("stereo_assignment",
                          ("Assay_quantifies_metabolite",
                           "Assay_flags_metabolite"), "edge"),
    # Metabolite node vocabularies (metabolite-identity surface §E); the
    # filter_type is singular (`gene_category` precedent), the property
    # plural where the KG stores a list.
    "structure_kind": ("structure_kind", ("Metabolite",), "node"),
    "kegg_functional_category": ("kegg_functional_categories",
                                 ("Metabolite",), "node"),
    "kegg_brite_class": ("kegg_brite_classes", ("Metabolite",), "node"),
}

# Single-owner vocabularies whose values keep the ControlledVocabulary order
# (an ordered band, not an alphabet): filter_type -> (applies_to, property,
# kind).
_ORDERED_VOCABS: dict[str, tuple[str, str, str]] = {
    "kegg_module_status": ("Organism_has_kegg_module", "status", "edge"),
    "module_type": ("KeggModule", "module_type", "node"),
    # OrganismTaxon assembly quality, best assembly first
    "assembly_level": ("OrganismTaxon", "assembly_level", "node"),
    "assembly_status": ("OrganismTaxon", "assembly_status", "node"),
}


def list_filter_values(
    filter_type: str = "gene_category",
    ontology: str | None = None,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """List valid values for a categorical filter.

    Returns dict with keys: filter_type, total_entries, returned, truncated,
    warnings, results.
    Per result: value, count (graph-derived types) or value, applies_to,
    description, source (annotation-trust types).

    filter_type options:
      - ``gene_category``: gene functional categories.
      - ``brite_tree``: KEGG BRITE hierarchy trees.
      - ``growth_phase``: growth phase values on Experiment nodes.
      - ``metric_type``: DerivedMetric.metric_type tag values.
      - ``value_kind``: DerivedMetric.value_kind enum.
      - ``compartment``: Experiment.compartment values.
      - ``omics_type``: Experiment.omics_type values; result merges the
        canonical OMICS_TYPE enum (9 values) so METABOLOMICS surfaces with
        count=0 even when no experiments of that type exist.
      - ``evidence_source``: Metabolite.evidence_sources buckets
        (metabolism / transport / metabolomics).
      - ``evidence``, ``sources``, ``call_class``, ``best_hit_kind``,
        ``pfam_support``: gene-to-term edge trust values, one row per value
        with the edge types it applies to.
      - ``tcdb_call`` (``diamond_best_hit`` / ``diamond_tier`` / ``eggnog``:
        the call kind on a ``Gene_has_tcdb_family`` edge; the values
        accepted by the ``tcdb_call`` filter) and ``tcdb_gate`` (``direct``
        / ``annotated`` / ``below_gate``: the KG's ordered gate on that
        edge; default reads keep ``direct`` + ``annotated``).
      - ``interpro_type``, ``ncbifam_family_type``, ``merops_catalytic_type``,
        ``merops_family_class``: term-side character values.
      - ``direction``: TcdbFamily.direction (``uptake`` / ``export`` /
        ``unknown``), the TCDB-stated transport direction of a node.
      - ``trust_axes``: which trust axes each ontology carries.
      - ``link_kinds``: the bridge kinds a term can link out on.
      - ``cluster_type``: ClusteringAnalysis.cluster_type values (closed
        vocabulary; the ``cluster_type`` filter on
        ``list_clustering_analyses`` / ``gene_clusters_by_gene``). Rows carry
        value, applies_to (``['ClusteringAnalysis']``), description, source.
        ``ontology`` does not apply and is ignored.
      - ``treatment_type``, ``background_factors``: closed vocabularies that
        live on four node labels (Experiment, DerivedMetric, MetaboliteAssay,
        ClusteringAnalysis); values are unioned across labels and each row's
        ``applies_to`` lists only the labels that carry it.
      - ``table_scope``: Experiment.table_scope values (single label).
      - ``control_timing``: Experiment.control_timing values (``matched`` /
        ``baseline`` / ``mixed``; single label) — when the control arm was
        sampled relative to the treatment arm; the values accepted by
        ``list_experiments(control_timing=...)``.
      - ``data_caveats``: curated problems with a DE table (Experiment;
        rows carry value descriptions); the values accepted by
        ``list_experiments(data_caveats=..., exclude_data_caveats=...)``.
      - ``fold_change_provenance``: what the KG did to a DE table's fold
        changes (Experiment); the values accepted by
        ``list_experiments(fold_change_provenance=...)``.
      - ``fold_change_type``: the fold-change form of the source table
        (Experiment).
      - ``low_signal_basis``: how a DE table's low-signal edges were
        assessed (Experiment); ``low_signal_reason``: why one edge is flagged
        low-signal (on the ``Changes_expression_of`` edge).
      - ``detection_status``: values on the ``Assay_quantifies_metabolite``
        edge (``applies_to`` names the relationship type).
      - ``expression_status``: values on the ``Changes_expression_of`` edge
        (``applies_to`` names the relationship type).
      - ``partner_role``: coculture partner roles (``treatment`` /
        ``background``) on the ``Tests_coculture_with`` edge; the values
        accepted by ``list_experiments(coculture_role=...)``.
      - ``stereo_assignment``: ``as_reported`` / ``dominant_form_assumed``
        on the ``Assay_quantifies_metabolite`` and ``Assay_flags_metabolite``
        edges (``applies_to`` names both relationship types); the values
        accepted by the three assay drill-downs' ``stereo_assignment``.
      - ``structure_kind``: Metabolite.structure_kind (``defined`` /
        ``generic`` / ``polymer``).
      - ``kegg_functional_category``: the 9 KEGG br08001 categories on
        Metabolite.kegg_functional_categories (rows carry the value
        description where the KG provides one).
      - ``kegg_brite_class``: ``'Tree: Class'`` values on
        Metabolite.kegg_brite_classes (7 other KEGG compound BRITE trees).
        No per-value descriptions; the envelope ``description`` names the
        tree codes.
      - ``assembly_level``: OrganismTaxon.assembly_level, the NCBI assembly
        level (``complete_genome`` / ``chromosome`` / ``scaffold`` /
        ``contig``); the values accepted by
        ``list_organisms(assembly_levels=...)``.
      - ``assembly_status``: OrganismTaxon.assembly_status (``current`` /
        ``suppressed`` / ``previous``); ``suppressed`` = RefSeq withdrew the
        assembly record, the organism's genes stay valid.
      - ``kegg_module_status``: the completeness bands on the
        ``Organism_has_kegg_module`` edge (``complete`` /
        ``one_step_missing`` / ``two_steps_missing`` / ``partial``, in band
        order, with value descriptions); the values accepted by
        ``kegg_module_completeness(status=...)``.
      - ``module_type``: KeggModule.module_type (``pathway`` = a route,
        ``signature`` = a marker set); the values accepted by the
        ``module_type`` parameter of ``kegg_module_completeness`` and the
        kegg_module ontology tools.

    ``ontology`` scopes any of the annotation-trust types to one ontology.
    Values come from the graph's ControlledVocabulary nodes; when a node is
    missing they are derived from the graph instead, ``source`` reads
    "pivot" and a warning says so.

    Raises ValueError on an unknown filter_type or ontology.
    """
    conn = _default_conn(conn)
    warnings_out: list[str] = []
    envelope_description: str | None = None
    if ontology is not None and ontology not in ONTOLOGY_CONFIG:
        raise ValueError(
            f"Invalid ontology '{ontology}'. Valid: {sorted(ONTOLOGY_CONFIG)}"
        )
    if filter_type in _TRUST_FILTER_VALUE_SPECS:
        results, warnings_out, envelope_description = _trust_filter_values(
            conn, filter_type, ontology,
        )
    elif filter_type == "trust_axes":
        results = _trust_axes_filter_values(ontology)
    elif filter_type == "link_kinds":
        results = _link_kind_filter_values(ontology)
    elif filter_type == "cluster_type":
        # Slice 4 (§3.4): closed vocab on ClusteringAnalysis.cluster_type.
        # Same read-then-pivot rule as the annotation-trust types; the
        # vocabulary node is not ontology-scoped, so `ontology` is ignored.
        read = _read_vocab_values(
            conn, "ClusteringAnalysis", "cluster_type", "node", cache=False,
        )
        if read["warning"]:
            warnings_out.append(read["warning"])
        # The vocabulary description is per-property, not per-value: emit it
        # once on the envelope and leave the per-row key absent (sparse row).
        envelope_description = read["description"]
        results = [
            {
                "value": v,
                "applies_to": ["ClusteringAnalysis"],
                "source": read["source"],
            }
            for v in read["values"]
        ]
    elif filter_type in _ORDERED_VOCABS:
        applies_to, prop, kind = _ORDERED_VOCABS[filter_type]
        read = _read_vocab_values(conn, applies_to, prop, kind, cache=False)
        if read["warning"]:
            warnings_out.append(read["warning"])
        envelope_description = read["description"]
        results = [
            {"value": v, "applies_to": [applies_to], "source": read["source"],
             **({"description": read["value_descriptions"][v]}
                if v in read["value_descriptions"] else {})}
            for v in read["values"]
        ]
    elif filter_type in _MULTI_LABEL_VOCABS:
        prop, labels, kind = _MULTI_LABEL_VOCABS[filter_type]
        carriers: dict[str, list[str]] = {}
        descs: dict[str, str] = {}
        # Per-value provenance: a value's source is "vocabulary" if ANY
        # label that carries it read from the vocabulary node, else
        # "pivot" — never a single flag stamped from the last label read,
        # which would mislabel values carried only by a vocabulary-sourced
        # label whenever a later, unrelated label fell back to pivot.
        sources_by_value: dict[str, set[str]] = {}
        for label in labels:
            read = _read_vocab_values(conn, label, prop, kind, cache=False)
            if read["warning"]:
                warnings_out.append(read["warning"])
            if envelope_description is None:
                envelope_description = read["description"]
            for v in read["values"]:
                carriers.setdefault(v, []).append(label)
                sources_by_value.setdefault(v, set()).add(read["source"])
                if v in read["value_descriptions"]:
                    descs.setdefault(v, read["value_descriptions"][v])
        results = [
            {"value": v, "applies_to": sorted(ls),
             "source": ("vocabulary" if "vocabulary" in sources_by_value[v]
                        else "pivot"),
             **({"description": descs[v]} if v in descs else {})}
            for v, ls in sorted(carriers.items())
        ]
    elif filter_type == "gene_category":
        cypher, params = build_list_gene_categories()
        rows = conn.execute_query(cypher, **params)
        results = [{"value": r["category"], "count": r["gene_count"]} for r in rows]
    elif filter_type == "brite_tree":
        cypher, params = build_list_brite_trees()
        rows = conn.execute_query(cypher, **params)
        results = [
            {"value": r["tree"], "tree_code": r["tree_code"], "count": r["term_count"]}
            for r in rows
        ]
    elif filter_type == "growth_phase":
        cypher, params = build_list_growth_phases()
        rows = conn.execute_query(cypher, **params)
        results = [{"value": r["phase"], "count": r["experiment_count"]} for r in rows]
    elif filter_type == "metric_type":
        cypher, params = build_list_metric_types()
        rows = conn.execute_query(cypher, **params)
        results = [{"value": r["value"], "count": r["count"]} for r in rows]
    elif filter_type == "value_kind":
        cypher, params = build_list_value_kinds()
        rows = conn.execute_query(cypher, **params)
        results = [{"value": r["value"], "count": r["count"]} for r in rows]
    elif filter_type == "compartment":
        cypher, params = build_list_compartments()
        rows = conn.execute_query(cypher, **params)
        results = [{"value": r["value"], "count": r["count"]} for r in rows]
    elif filter_type == "omics_type":
        # Phase 1 plumbing (spec §6.5): merge canonical OMICS_TYPE enum
        # so METABOLOMICS (and any future enum addition) surfaces with
        # count=0 when no experiments of that type exist yet.
        cypher, params = build_list_omics_types()
        rows = conn.execute_query(cypher, **params)
        observed = {r["value"]: r["count"] for r in rows}
        results = [
            {"value": v, "count": observed.get(v, 0)}
            for v in sorted(VALID_OMICS_TYPES)
        ]
    elif filter_type == "evidence_source":
        cypher, params = build_list_evidence_sources()
        rows = conn.execute_query(cypher, **params)
        results = [{"value": r["value"], "count": r["count"]} for r in rows]
    else:
        valid = [
            "gene_category", "brite_tree", "growth_phase", "metric_type",
            "value_kind", "compartment", "omics_type", "evidence_source",
            *sorted(_TRUST_FILTER_VALUE_SPECS), "trust_axes", "link_kinds",
            "cluster_type", *sorted(_MULTI_LABEL_VOCABS),
            *_ORDERED_VOCABS,
        ]
        raise ValueError(
            f"Unknown filter_type: {filter_type!r}. Valid options: "
            + ", ".join(repr(v) for v in valid) + "."
        )
    total = len(results)
    if envelope_description is None:
        # Trust types keep the per-row description (one vocab read per
        # applies_to may differ); the envelope carries it only when every
        # row agrees on a single non-null text.
        descs = {r.get("description") for r in results} - {None}
        if len(descs) == 1 and all(r.get("description") for r in results):
            envelope_description = descs.pop()
    return {
        "filter_type": filter_type,
        "description": envelope_description,
        "total_entries": total,
        "returned": total,
        "truncated": False,
        "warnings": warnings_out,
        "results": results,
    }


# list_organisms assembly-quality row fields (all sparse: omitted when null).
_ASSEMBLY_COMPACT_FIELDS = (
    "assembly_level", "assembly_status",
    "checkm_completeness", "checkm_contamination",
)
_ASSEMBLY_VERBOSE_FIELDS = (
    "assembly_name", "assembly_release_date", "assembly_report_date",
    "assembly_suppression_reason", "assembly_current_accession",
    "genome_length", "contig_count", "contig_n50", "gc_percent",
    "checkm_marker_set", "checkm_marker_set_rank", "checkm_version",
)


@listify_bare_str
def list_organisms(
    organism_names: list[str] | None = None,
    compartment: str | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    assembly_levels: list[str] | None = None,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """List organisms in the knowledge graph, optionally filtered by name, compartment or assembly level.

    organism_names: when provided, each name goes through the shared organism
        resolver (matched by name on `preferred_name` and `name_synonyms`:
        exact name or synonym first, then whole words, then partial; best
        tier wins — so 'MED4' works as everywhere else); an exact
        `preferred_name` also matches gene-less treatment taxa. Names that
        resolve to nothing are returned in `not_found`.
    compartment: when provided, restricts to organisms with at least one
        experiment in that wet-lab compartment ('whole_cell', 'vesicle',
        'exoproteome', 'spent_medium', 'lysate').
    summary: when True, sets limit=0 internally — results=[], summary fields only.
    assembly_levels: when provided, keeps organisms whose NCBI
        `assembly_level` is in the list (values from
        list_filter_values('assembly_level'): 'complete_genome',
        'chromosome', 'scaffold', 'contig'). Organisms without an assembly
        (gene-less treatment taxa) never match. Use
        ['complete_genome'] to restrict a presence / absence comparison to
        closed genomes, then pass the names on as `organism=[...]`.

    Returns dict with keys: total_entries, total_matching, returned, offset,
    truncated, by_cluster_type, by_organism_type, by_value_kind, by_metric_type,
    by_compartment, by_assembly_level, by_assembly_status,
    top_metabolic_capability, by_measurement_capability,
    top_annotation_capability, not_found, warnings, results.

    warnings: a `compartment` or `assembly_levels` value not in the live
    vocabulary (case-sensitive). Advisory only — never changes which rows
    are returned.
    Per result (compact): organism_name, organism_type, genus, species,
    strain, clade, ncbi_taxon_id, gene_count, publication_count,
    experiment_count (experiments that profile this organism),
    partner_experiment_count (int, 0 default — experiments in which this
    organism is the coculture partner, either coculture_role, rather than
    the profiled organism; list them with
    list_experiments(coculture_partner=organism_name)),
    treatment_types, omics_types, clustering_analysis_count,
    cluster_types, derived_metric_count, derived_metric_value_kinds, compartments,
    reaction_count, catalyzed_metabolite_count, transported_metabolite_count
    (distinct substrates reached via the organism's genes' deepest TCDB
    attachments), go_transport_metabolite_count (int, 0 default — distinct
    metabolites reached by the organism's genes through GO transport terms;
    direct terms, Metabolite targets only; same set as list_metabolites
    go_transport_organism_names), measured_metabolite_count, peptidase_gene_count,
    nonpeptidase_homolog_gene_count, interpro_gene_count, ncbifam_gene_count
    (annotation-coverage counts of genes carrying a MEROPS peptidase call,
    a MEROPS non-peptidase-homolog call, at least one InterPro term, at
    least one NCBIfam family; 0 when the organism has none),
    complete_pathway_module_count (KEGG pathway modules whose every step
    has an annotated gene in this organism; signature modules are not
    counted; 0 for organisms without genes — per-module detail and the
    near-misses via kegg_module_completeness(organism=...)).
    Sparse fields (omitted when null): reference_database, reference_proteome,
    assembly_level (NCBI: complete_genome / chromosome / scaffold / contig),
    assembly_status (current / suppressed / previous; suppressed = RefSeq
    withdrew the record, the genes stay valid), checkm_completeness and
    checkm_contamination (float percent; 0.0 contamination is a value).
    Assembly fields are absent on treatment taxa; CheckM is absent on a few
    strains. On reference_proteome_match organisms they describe the
    reference assembly the proteome match used. Judge whether a gene can be
    truly absent by assembly_level (a complete_genome has no gaps), not by
    checkm_completeness: CheckM under-scores streamlined genomes (the closed
    Cyanobium NS01 genome scores 87.3%). A high checkm_contamination reads
    as a mixed-culture warning.
    When verbose=True, also includes: family, order, tax_class, phylum, kingdom,
    superkingdom, lineage, cluster_count, derived_metric_gene_count,
    derived_metric_types, and (sparse, omitted when null) assembly_name,
    assembly_release_date, assembly_report_date (ISO dates),
    assembly_suppression_reason, assembly_current_accession, genome_length,
    contig_count, contig_n50, gc_percent, checkm_marker_set,
    checkm_marker_set_rank, checkm_version.
    by_assembly_level / by_assembly_status: [{assembly_level, count}] /
    [{assembly_status, count}] over the matched set, count desc (ties by
    value); organisms without an assembly are not counted, so each sums
    to <= total_matching. Returned with summary=True too.
    top_metabolic_capability: organisms (within matched set) ranked by
    catalyzed_metabolite_count, sorted desc; excludes zero-chemistry
    organisms. Ranks on the catalysis arm only (metabolites reached via
    Gene -> Reaction); each entry also carries transported_metabolite_count
    and go_transport_metabolite_count as columns, so a transport-heavy
    organism is visible without changing the ranking. For per-gene TCDB
    detail, read tcdb_assignment_count / tcdb_best_hit_identity via
    gene_overview.
    by_measurement_capability: binary 2-bucket count
    {has_metabolomics: N, no_metabolomics: M} where has_metabolomics counts
    organisms with measured_metabolite_count > 0. Sums to total_matching.
    top_annotation_capability: organisms (within matched set) ranked by
    peptidase_gene_count desc, then preferred_name; each entry carries
    preferred_name, organism_name and all four annotation counts. Organisms
    with all four counts at 0 are excluded. A reading aid for choosing an
    organism for MEROPS / InterPro / NCBIfam questions — there is no filter
    on these counts.
    top_metabolic_capability / top_annotation_capability / by_metric_type
    are capped to the first 10 entries on every call (summary=True
    included), with a sparse `<key>_truncated=True` flag when capped.
    """
    conn = _default_conn(conn)
    if summary:
        limit = 0

    warnings = _closed_vocab_warnings(
        conn, compartment=compartment, assembly_levels=assembly_levels)

    # Resolve each input through the shared organism resolver (tiered match
    # on preferred_name + name_synonyms, gene_count > 0) so 'MED4' works here
    # like everywhere else; exact preferred_name stays a fallback so gene-less
    # treatment taxa remain addressable (backlog 3.3).
    names_lc: list[str] | None = None
    unresolved: list[str] = []
    if organism_names:
        resolved: set[str] = set()
        for name in organism_names:
            cypher, params = build_resolve_organism_for_organism(organism=name)
            rows = conn.execute_query(cypher, **params)
            hits = rows[0]["organisms"] if rows else []
            if hits:
                resolved.update(h.lower() for h in hits)
            else:
                unresolved.append(name)
            resolved.add(name.lower())
        names_lc = sorted(resolved)

    # Always run summary first — provides total_entries, total_matching,
    # and the 3 new rollup envelope keys.
    summary_cypher, summary_params = build_list_organisms_summary(
        organism_names_lc=names_lc, compartment=compartment,
        assembly_levels=assembly_levels,
    )
    summary_rows = conn.execute_query(summary_cypher, **summary_params)
    summary_row = summary_rows[0] if summary_rows else {
        "total_entries": 0, "total_matching": 0,
        "by_value_kind": [], "by_metric_type": [], "by_compartment": [],
        "by_cluster_type": [], "by_organism_type": [],
        "by_measurement_capability": {
            "has_metabolomics": 0, "no_metabolomics": 0,
        },
        "top_annotation_capability": [],
        "by_assembly_level": [], "by_assembly_status": [],
    }
    total_entries = summary_row["total_entries"]
    total_matching = summary_row["total_matching"]

    # top_metabolic_capability source: detail-mode callers reuse matched rows
    # (avoids a second round-trip); summary-mode callers run a small dedicated
    # capability projection so the summary fast path stays cheap and doesn't
    # pull verbose detail columns just to throw them away.
    matched: list[dict] = []
    if limit == 0:
        results: list[dict] = []
        if total_matching > 0:
            cap_cypher, cap_params = build_list_organisms_capability(
                organism_names_lc=names_lc, compartment=compartment,
                assembly_levels=assembly_levels,
            )
            capability_rows = conn.execute_query(cap_cypher, **cap_params)
        else:
            capability_rows = []
    else:
        detail_cypher, detail_params = build_list_organisms(
            organism_names_lc=names_lc, compartment=compartment, verbose=verbose,
            assembly_levels=assembly_levels,
        )
        matched = conn.execute_query(detail_cypher, **detail_params)
        capability_rows = matched
        # The detail projection is unpaged (slicing happens below), so the
        # matched-row count is the authoritative total for the same filters.
        total_matching = len(matched)

        sliced = matched
        if offset:
            sliced = sliced[offset:]
        if limit is not None:
            sliced = sliced[:limit]
        results = list(sliced)

        # Sparse-strip reference fields when null
        for r in results:
            if r.get("reference_database") is None:
                r.pop("reference_database", None)
                r.pop("reference_proteome", None)
            # Assembly / CheckM fields are sparse: drop nulls (0.0 is kept).
            for k in (*_ASSEMBLY_COMPACT_FIELDS, *_ASSEMBLY_VERBOSE_FIELDS):
                if k in r and r[k] is None:
                    del r[k]

        # Gate verbose-only fields
        if not verbose:
            hidden = {"cluster_count", "derived_metric_gene_count",
                      "derived_metric_types", *_ASSEMBLY_VERBOSE_FIELDS}
            results = [{k: v for k, v in r.items() if k not in hidden}
                       for r in results]

    # top_metabolic_capability: organisms ranked by catalyzed_metabolite_count
    # in the matched set; excludes zero-chemistry rows. transported_metabolite_count
    # and go_transport_metabolite_count ride along as columns (ranking
    # unchanged — catalysis arm). Capped to
    # top 10 on every call by _cap_breakdowns below.
    chemistry_capable = [
        {
            "organism_name": r["organism_name"],
            "reaction_count": r.get("reaction_count", 0),
            "catalyzed_metabolite_count": r.get("catalyzed_metabolite_count", 0),
            "transported_metabolite_count": r.get(
                "transported_metabolite_count", 0) or 0,
            "go_transport_metabolite_count": r.get(
                "go_transport_metabolite_count", 0) or 0,
        }
        for r in capability_rows
        if r.get("catalyzed_metabolite_count", 0) > 0
        or r.get("reaction_count", 0) > 0
    ]
    chemistry_capable.sort(
        key=lambda r: r["catalyzed_metabolite_count"], reverse=True,
    )
    # Full sorted list; _cap_breakdowns below caps to top 10 on every call,
    # summary included.
    top_metabolic_capability = chemistry_capable

    # top_annotation_capability (slice 4 §3.3): organisms ranked by
    # peptidase_gene_count desc then preferred_name; all-four-zero rows
    # excluded. Ranked api-side from the full matched capability rows (same
    # set in both detail and summary mode); the ranking is identical
    # in both modes; _cap_breakdowns caps to top 10 on every call.
    top_annotation_capability = _rank_annotation_capability(capability_rows)

    # not_found: input names that didn't match any OrganismTaxon
    # (case-insensitive). Original casing preserved in the returned list.
    if unresolved:
        not_found_cypher = (
            "MATCH (o:OrganismTaxon) "
            "WHERE toLower(o.preferred_name) IN $names_lc "
            "RETURN collect(toLower(o.preferred_name)) AS found"
        )
        nf_rows = conn.execute_query(
            not_found_cypher, names_lc=[n.lower() for n in unresolved])
        found = set(nf_rows[0]["found"]) if nf_rows else set()
        not_found = [n for n in unresolved if n.lower() not in found]
    else:
        not_found = []

    envelope = {
        "total_entries": total_entries,
        "total_matching": total_matching,
        "by_cluster_type": _rename_freq(
            summary_row.get("by_cluster_type", []), "cluster_type"),
        "by_organism_type": _rename_freq(
            summary_row.get("by_organism_type", []), "organism_type"),
        "by_value_kind": _rename_freq(summary_row.get("by_value_kind", []),
                                      "value_kind"),
        "by_metric_type": _rename_freq(summary_row.get("by_metric_type", []),
                                       "metric_type"),
        "by_compartment": _rename_freq(summary_row.get("by_compartment", []),
                                       "compartment"),
        "by_assembly_level": _rename_freq(
            summary_row.get("by_assembly_level") or [], "assembly_level"),
        "by_assembly_status": _rename_freq(
            summary_row.get("by_assembly_status") or [], "assembly_status"),
        "top_metabolic_capability": top_metabolic_capability,
        # Phase 1 plumbing (spec §6.4): pass-through binary 2-bucket dict
        # surfaced by build_list_organisms_summary. Default to zero-bucket
        # dict on no-summary fall-through.
        "by_measurement_capability": summary_row.get(
            "by_measurement_capability",
            {"has_metabolomics": 0, "no_metabolomics": 0},
        ),
        "top_annotation_capability": top_annotation_capability,
        "returned": len(results),
        "offset": offset,
        "truncated": total_matching > offset + len(results),
        "not_found": not_found,
        "warnings": warnings,
        "results": results,
    }
    # backlog 2d.2: capped on summary calls too (uncapped they were ~5x a
    # default page); the per-organism counts are on the rows themselves.
    return _cap_breakdowns(
        envelope,
        ("by_metric_type", "top_annotation_capability", "top_metabolic_capability"),
        summary=False,
    )


_ANNOTATION_CAPABILITY_COLS = (
    "peptidase_gene_count", "nonpeptidase_homolog_gene_count",
    "interpro_gene_count", "ncbifam_gene_count",
)


def _rank_annotation_capability(rows: list[dict]) -> list[dict]:
    """Full ranked `top_annotation_capability` entries over organism rows.

    Sort key: peptidase_gene_count desc, then preferred_name (== organism_name
    on the row projection). Rows with all four counts at 0 are dropped.
    The caller caps to the top 10 (see `_cap_breakdowns`) on every call.
    """
    entries = []
    for r in rows:
        counts = {c: r.get(c) or 0 for c in _ANNOTATION_CAPABILITY_COLS}
        if not any(counts.values()):
            continue
        name = r.get("preferred_name") or r.get("organism_name")
        entries.append({
            "preferred_name": name,
            "organism_name": r.get("organism_name") or name,
            **counts,
        })
    entries.sort(key=lambda e: (-e["peptidase_gene_count"], e["preferred_name"]))
    return entries


@listify_bare_str
def list_publications(
    organism: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    search_text: str | None = None,
    author: str | None = None,
    publication_dois: list[str] | None = None,
    compartment: str | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    summary: bool = False,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """List publications with expression data.

    Returns dict with keys: total_entries, total_matching, returned, offset,
    truncated, by_organism, by_treatment_type, by_background_factors,
    by_omics_type, by_cluster_type, by_value_kind, by_metric_type,
    by_compartment, by_discusses_coverage, not_found, warnings, results.

    summary=True: results=[], returned=0, truncated = total_matching > 0.
    by_organism / by_metric_type are capped to 10 with a `<key>_truncated`
    flag on every call, summary=True included.
    The detail Cypher is skipped entirely.

    warnings: a closed-vocabulary filter value (treatment_type /
    background_factors / growth_phases / compartment) not in the live
    vocabulary, or an organism that matches no OrganismTaxon. Advisory
    only — never changes which rows are returned.
    Per result (compact): doi, title, authors, year, journal, study_type,
    organisms, experiment_count, treatment_types, background_factors,
    omics_types, clustering_analysis_count, cluster_types, growth_phases,
    derived_metric_count, derived_metric_value_kinds, compartments,
    metabolite_count, metabolite_assay_count, metabolite_compartments,
    discussed_gene_count, discussed_pathway_count (narrative-index rollups; see
    discussed_by_publication).
    When verbose=True, also includes abstract, description, cluster_count,
    derived_metric_gene_count, derived_metric_types.
    When search_text is provided, also includes score.

    growth_phases: if provided, restricts to publications whose growth_phases
    array contains any of the specified values (case-insensitive).

    compartment: if provided, restricts to publications with at least one
    experiment in that wet-lab compartment (e.g. 'vesicle', 'whole_cell').
    Use list_filter_values(filter_type='compartment') to enumerate values.

    publication_dois: if provided, restricts to publications whose `doi`
    matches any of the listed values (case-insensitive). Mirrors the filter
    shape on sibling list_* tools (list_experiments.experiment_ids).
    `not_found` in the envelope lists any provided DOIs that did not match.
    """
    search_text = _normalize_search_text(search_text)
    # `summary` is rebound to the summary *row* below — keep the flag apart.
    summary_flag = summary
    conn = _default_conn(conn)
    warnings = _closed_vocab_warnings(
        conn, treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases, compartment=compartment,
    )
    # `p.organisms` also lists gene-less taxa (Phage, Escherichia coli, …),
    # so the publication filter keeps the resolver's geneless_matches.
    organism_names = _resolve_organism_filter(
        organism, conn, include_geneless=True)
    warnings += _organism_zero_match_warning(
        conn, organism, names=organism_names)
    filter_kwargs = dict(
        organism_names=organism_names, treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases,
        search_text=search_text, author=author,
        publication_dois=publication_dois,
        compartment=compartment,
    )

    def _execute(st=search_text, final=False):
        kw = {**filter_kwargs, "search_text": st}
        summary_cypher, summary_params = build_list_publications_summary(**kw)
        if final:
            summary_row = _run_fulltext(conn, summary_cypher, summary_params, st)[0]
        else:
            summary_row = conn.execute_query(summary_cypher, **summary_params)[0]
        if summary_flag:
            return summary_row, []
        data_cypher, data_params = build_list_publications(
            **kw, verbose=verbose,
        )
        if final:
            # Fetch all matching detail rows, then slice for results.
            all_results = _run_fulltext(conn, data_cypher, data_params, st)
        else:
            all_results = conn.execute_query(data_cypher, **data_params)
        return summary_row, all_results

    try:
        summary, all_results = _execute()
    except Neo4jClientError:
        if search_text:
            logger.debug("list_publications: Lucene parse error, retrying with escaped query")
            escaped = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
            summary, all_results = _execute(st=escaped, final=True)
        else:
            raise

    if summary_flag:
        results = []
    else:
        results = all_results[offset:offset + limit] if limit else all_results[offset:]

    # Gate verbose-only fields
    if not verbose:
        results = [{k: v for k, v in r.items()
                    if k not in ("cluster_count", "derived_metric_gene_count",
                                 "derived_metric_types")}
                   for r in results]

    # Compute not_found: provided publication_dois that no Publication node
    # matches. Only the publication_dois filter is used (other filters could
    # exclude a real DOI, which is "filtered out" rather than "not found").
    if publication_dois:
        doi_cypher = (
            "MATCH (p:Publication) WHERE toLower(p.doi) IN $dois "
            "RETURN collect(toLower(p.doi)) AS found"
        )
        doi_rows = conn.execute_query(
            doi_cypher, dois=[d.lower() for d in publication_dois],
        )
        found_dois = set(doi_rows[0]["found"]) if doi_rows else set()
        not_found = [d for d in publication_dois if d.lower() not in found_dois]
    else:
        not_found = []

    envelope = {
        "total_entries": summary["total_entries"],
        "total_matching": summary["total_matching"],
        "by_organism": _rename_freq(
            summary.get("by_organism", []), "organism_name"),
        "by_treatment_type": _rename_freq(
            summary.get("by_treatment_type", []), "treatment_type"),
        "by_background_factors": _rename_freq(
            summary.get("by_background_factors", []), "background_factor"),
        "by_omics_type": _rename_freq(
            summary.get("by_omics_type", []), "omics_type"),
        "by_cluster_type": _rename_freq(
            summary.get("by_cluster_type", []), "cluster_type"),
        "by_value_kind": _rename_freq(
            summary.get("by_value_kind", []), "value_kind"),
        "by_metric_type": _rename_freq(
            summary.get("by_metric_type", []), "metric_type"),
        "by_compartment": _rename_freq(
            summary.get("by_compartment", []), "compartment"),
        # Literature "discusses" coverage (spec Extension 3): binary
        # {has_discusses, no_discusses} split across the matched publications.
        "by_discusses_coverage": summary.get("by_discusses_coverage", {}),
        "returned": len(results),
        "offset": offset,
        "truncated": (
            (summary["total_matching"] > 0) if summary_flag
            else summary["total_matching"] > offset + len(results)
        ),
        "not_found": not_found,
        "warnings": warnings,
        "results": results,
    }
    # backlog 2d.2: capped on summary calls too, so summary=True stays smaller
    # than a default page.
    return _cap_breakdowns(
        envelope, ("by_metric_type", "by_organism"), summary=False,
    )


def _cap_list_experiments_breakdowns(envelope: dict, *, summary: bool) -> dict:
    """by_publication / by_metric_type / by_organism are capped on every call
    (backlog 2d.2 — uncapped they made summary=True larger than a default
    page); the short vocabulary rollups stay uncapped on summary calls."""
    _cap_breakdowns(
        envelope, ("by_publication", "by_metric_type", "by_organism"),
        summary=False,
    )
    return _cap_breakdowns(
        envelope, ("by_treatment_type", "by_background_factors"),
        summary=summary,
    )


# list_experiments table_stats: output key -> KG Experiment array property
# (parallel to time_point_orders; [] or absent on non-DE experiments).
_TABLE_STATS_ARRAYS: tuple[tuple[str, str], ...] = (
    ("negative_fraction", "time_point_negative_fractions"),
    ("median_log2fc", "time_point_median_log2fc"),
    ("max_abs_log2fc", "time_point_max_abs_log2fc"),
    ("large_fc_not_significant_count", "time_point_large_fc_not_significant"),
    ("extreme_fc_count", "time_point_extreme_fc_count"),
    ("low_signal_count", "time_point_low_signal_count"),
)


@listify_bare_str
def list_experiments(
    organism: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    omics_type: list[str] | None = None,
    publication_dois: list[str] | None = None,
    coculture_partner: str | None = None,
    coculture_role: str | None = None,
    search_text: str | None = None,
    time_course_only: bool = False,
    table_scope: list[str] | None = None,
    growth_phases: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    compartment: str | None = None,
    control_timing: list[str] | None = None,
    data_caveats: list[str] | None = None,
    exclude_data_caveats: list[str] | None = None,
    fold_change_provenance: list[str] | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """List experiments with gene count statistics.

    Always returns: total_entries, total_matching, by_organism,
    by_treatment_type, by_background_factors, by_omics_type,
    by_publication, by_table_scope, by_control_timing, by_cluster_type,
    by_growth_phase, by_value_kind, by_metric_type, by_compartment,
    by_coculture_role, by_data_caveat, by_fold_change_provenance,
    by_fold_change_type, unreviewed_count, time_course_count, returned,
    truncated, not_found, warnings, results.

    by_data_caveat: list of {data_caveat, count};
    by_fold_change_provenance: list of {fold_change_provenance, count};
    by_fold_change_type: list of {fold_change_type, count} — matching
    experiments per value, count desc (experiments without a DE table carry
    none). unreviewed_count: matching DE experiments without a
    data_caveats_reviewed_on date.

    by_control_timing: list of {control_timing, count} — matching
    experiments per control_timing value, count desc. Experiments with no
    DE contrast carry no control_timing and are not counted.

    by_coculture_role: list of {coculture_role, count} — matching
    experiments per partner role ('treatment' / 'background'), count desc.
    An experiment counts once per distinct role across its partners;
    axenic experiments count in none, so the counts need not sum to
    total_matching. [] when no matching experiment has a partner.

    warnings: a closed-vocabulary filter value (treatment_type /
    background_factors / omics_type / table_scope / control_timing /
    growth_phases / compartment / data_caveats / exclude_data_caveats /
    fold_change_provenance) not in the live vocabulary, or an organism that matches no
    OrganismTaxon. Advisory only — never changes which rows are returned.

    summary=True is sugar for limit=0: results is empty list,
    returned=0, truncated=True.
    by_organism / by_publication / by_metric_type are capped to 10 with a
    `<key>_truncated` flag on every call; by_treatment_type /
    by_background_factors are capped on detail calls only.
    When summary=False (default): results populated with experiments.
    Per result (compact): experiment_id, experiment_name, publication_doi,
    authors, organism_name, treatment_type, background_factors, coculture_partner,
    omics_type, is_time_course (bool), table_scope, table_scope_detail,
    control_timing, design_notes (omitted when the KG has none),
    gene_count, distinct_gene_count, genes_by_status (dict),
    clustering_analysis_count, cluster_types, growth_phases,
    timepoints (list, omitted if not time-course),
    derived_metric_count, derived_metric_value_kinds, compartment,
    metabolite_count, metabolite_assay_count, metabolite_compartments,
    data_caveats, fold_change_provenance, fold_change_type,
    data_caveats_reviewed_on (the four are None on experiments without a DE
    table).
    Per timepoint dict: timepoint, timepoint_order, timepoint_hours,
    growth_phase (str | None), gene_count, genes_by_status.
    When verbose=True, also includes: publication_title, treatment,
    control, light_condition, light_intensity, medium, temperature,
    statistical_test, experimental_context,
    derived_metric_gene_count, derived_metric_types,
    reports_derived_metric_types, coculture_partners, data_notes,
    low_signal_basis, table_stats.
    table_stats (DE experiments; [] otherwise): one dict per time point
    with timepoint, timepoint_order, timepoint_hours, reported_gene_count,
    negative_fraction, median_log2fc, max_abs_log2fc,
    large_fc_not_significant_count, extreme_fc_count, low_signal_count
    (None when the experiment has no low_signal_basis: not assessed, not
    zero).
    coculture_partners: list of {name, role, organism_id, organism_type},
    one per culture partner, sorted by name ([] when axenic). name matches
    the compact coculture_partner list; role is 'treatment' or
    'background'; organism_type 'genome_strain' means the partner has
    genes in the KG, so gene tools can follow it.
    Both derived_metric_types and reports_derived_metric_types source
    from the same KG property (e.reports_derived_metric_types) and are
    identical in current data. Both are emitted for forward-compat
    with a future KG distinction between "DMs reported by this experiment"
    and "DMs associated with this experiment" (slice-2 D5).
    When search_text is provided, detail results include score.

    organism: the profiled organism (e.organism_name only), matched by
        name: exact name or synonym first, then whole words, then partial;
        best tier wins (a genus pools its strains). For partner-side filtering, use
        coculture_partner=; the two filters AND-compose.

    coculture_partner: case-insensitive substring match against any entry
        of e.coculture_partner — a list of every organism sharing the
        culture (treatment and background partners, phage; [] when
        axenic). Per-row coculture_partner is that list.

    coculture_role: 'treatment' (the partner's presence is the contrast —
        coculture vs axenic, or phage infection) or 'background' (the
        culture was a coculture; the contrast is something else). Keeps
        experiments with a partner of that role. With coculture_partner=,
        the role and the name must hold for the same partner. Valid values:
        list_filter_values(filter_type='partner_role').

    compartment: if provided, restricts to experiments in that wet-lab
    compartment (scalar equality match on e.compartment, e.g. 'vesicle',
    'whole_cell', 'exoproteome'). Use list_filter_values(filter_type=
    'compartment') to enumerate values.

    growth_phases: if provided, restricts to experiments whose growth_phases
    array contains any of the specified values (case-insensitive).

    experiment_ids: if provided, restricts to experiments whose `id` matches
    any of the listed values (exact match). Mirrors the filter shape on
    sibling tools (pathway_enrichment, ontology_landscape, etc.).
    `not_found` in the envelope lists any provided IDs that did not match.

    control_timing: if provided, keeps experiments whose control_timing is
    in the list. Values: 'matched' (control sampled at the same time or
    growth state as the treatment arm), 'baseline' (control sampled once,
    at another time), 'mixed' (matched at some timepoints only). Valid
    values: list_filter_values(filter_type='control_timing'). Experiments
    with no DE contrast have control_timing None and never match.

    Per-row timepoint labels and growth_phase describe the treatment arm;
    control_timing says when the control was sampled. Read design_notes
    (free text: which control each timepoint was compared to, and how the
    match was made) before comparing timepoints — a 'matched' experiment
    may be matched by growth state rather than by sampling day.

    data_caveats: keeps experiments carrying any of these caveats.
    exclude_data_caveats: drops experiments carrying any of these caveats.
    fold_change_provenance: keeps experiments with any of these values.
    Valid values: list_filter_values(filter_type='data_caveats') /
    list_filter_values(filter_type='fold_change_provenance'). Experiments
    without a DE table never match data_caveats / fold_change_provenance and
    always pass exclude_data_caveats.

    Raises ValueError if coculture_role is not 'treatment' or 'background'.

    gene_count vs distinct_gene_count
    ---------------------------------
    For time-course experiments, top-level `gene_count` is the cumulative row
    count across timepoints (= ``sum(time_point_totals)``). A 6-TP experiment
    with 1697 genes per TP has ``gene_count == 10182``. Use
    ``distinct_gene_count`` for detection-power / pathway-background reasoning
    — that's the number of distinct genes with at least one measurement edge,
    regardless of timepoint. For non-time-course experiments the two are
    equal. Per-TP detail lives in ``timepoints[].gene_count``.
    """
    search_text = _normalize_search_text(search_text)
    if coculture_role is not None and coculture_role not in (
        "treatment", "background",
    ):
        raise ValueError(
            f"Invalid coculture_role: {coculture_role!r}. "
            "Valid values: 'treatment', 'background' (or None for any)."
        )
    if summary:
        limit = 0

    conn = _default_conn(conn)
    warnings = _closed_vocab_warnings(
        conn, treatment_type=treatment_type,
        background_factors=background_factors, omics_type=omics_type,
        table_scope=table_scope, growth_phases=growth_phases,
        compartment=compartment, control_timing=control_timing,
        data_caveats=data_caveats, exclude_data_caveats=exclude_data_caveats,
        fold_change_provenance=fold_change_provenance,
    )
    organism_names = _resolve_organism_filter(organism, conn)
    warnings += _organism_zero_match_warning(
        conn, organism, names=organism_names)
    filter_kwargs = dict(
        organism_names=organism_names, treatment_type=treatment_type,
        background_factors=background_factors,
        omics_type=omics_type, publication_doi=publication_dois,
        coculture_partner=coculture_partner, coculture_role=coculture_role,
        search_text=search_text,
        time_course_only=time_course_only, table_scope=table_scope,
        growth_phases=growth_phases, experiment_ids=experiment_ids,
        compartment=compartment, control_timing=control_timing,
        data_caveats=data_caveats, exclude_data_caveats=exclude_data_caveats,
        fold_change_provenance=fold_change_provenance,
    )

    def _run_summary(st=search_text, final=False):
        kw = {**filter_kwargs, "search_text": st}
        cypher, params = build_list_experiments_summary(**kw)
        if final:
            return _run_fulltext(conn, cypher, params, st)[0]
        return conn.execute_query(cypher, **params)[0]

    def _run_detail(st=search_text, final=False):
        kw = {**filter_kwargs, "search_text": st}
        cypher, params = build_list_experiments(
            **kw, verbose=verbose, limit=limit, offset=offset,
        )
        if final:
            return _run_fulltext(conn, cypher, params, st)
        return conn.execute_query(cypher, **params)

    # Always run summary query
    try:
        raw_summary = _run_summary()
    except Neo4jClientError:
        if search_text:
            logger.debug("list_experiments: Lucene parse error, retrying with escaped query")
            escaped = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
            raw_summary = _run_summary(st=escaped, final=True)
            # Update search_text for detail query too
            filter_kwargs["search_text"] = escaped
        else:
            raise

    # Get total_entries (unfiltered count)
    total_cypher, total_params = build_list_experiments_summary()
    total_raw = conn.execute_query(total_cypher, **total_params)[0]
    total_entries = total_raw["total_matching"]

    envelope = {
        "total_entries": total_entries,
        "total_matching": raw_summary["total_matching"],
        "by_organism": _rename_freq(raw_summary["by_organism"], "organism_name"),
        "by_treatment_type": _rename_freq(raw_summary["by_treatment_type"], "treatment_type"),
        "by_background_factors": _rename_freq(raw_summary["by_background_factors"], "background_factor"),
        "by_omics_type": _rename_freq(raw_summary["by_omics_type"], "omics_type"),
        "by_publication": _rename_freq(raw_summary["by_publication"], "publication_doi"),
        "by_table_scope": _rename_freq(raw_summary["by_table_scope"], "table_scope"),
        "by_control_timing": _rename_freq(
            raw_summary.get("by_control_timing", []), "control_timing"),
        "by_cluster_type": _rename_freq(raw_summary["by_cluster_type"], "cluster_type"),
        "by_growth_phase": _rename_freq(raw_summary.get("by_growth_phase", []), "growth_phase"),
        "by_value_kind": _rename_freq(
            raw_summary.get("by_value_kind", []), "value_kind"),
        "by_metric_type": _rename_freq(
            raw_summary.get("by_metric_type", []), "metric_type"),
        "by_compartment": _rename_freq(
            raw_summary.get("by_compartment", []), "compartment"),
        "by_coculture_role": _rename_freq(
            raw_summary.get("by_coculture_role", []), "coculture_role"),
        "by_data_caveat": _rename_freq(
            raw_summary.get("by_data_caveat") or [], "data_caveat"),
        "by_fold_change_provenance": _rename_freq(
            raw_summary.get("by_fold_change_provenance") or [],
            "fold_change_provenance"),
        "by_fold_change_type": _rename_freq(
            raw_summary.get("by_fold_change_type") or [], "fold_change_type"),
        "unreviewed_count": raw_summary.get("unreviewed_count") or 0,
        "time_course_count": raw_summary["time_course_count"],
    }

    # Compute not_found: provided experiment_ids that no Experiment node matches.
    # Only the experiment_ids filter is used (other filters could exclude a real
    # ID, which is "filtered out" rather than "not found").
    if experiment_ids:
        eid_cypher = (
            "MATCH (e:Experiment) WHERE e.id IN $experiment_ids "
            "RETURN collect(e.id) AS found"
        )
        eid_rows = conn.execute_query(eid_cypher, experiment_ids=experiment_ids)
        found_ids = set(eid_rows[0]["found"]) if eid_rows else set()
        envelope["not_found"] = [eid for eid in experiment_ids if eid not in found_ids]
    else:
        envelope["not_found"] = []

    envelope["warnings"] = warnings

    # Score distribution (only when search_text used)
    if "score_max" in raw_summary:
        envelope["score_max"] = raw_summary["score_max"]
        envelope["score_median"] = raw_summary["score_median"]
    else:
        envelope["score_max"] = None
        envelope["score_median"] = None

    if limit == 0:
        envelope["returned"] = 0
        envelope["offset"] = offset
        envelope["truncated"] = envelope["total_matching"] > 0
        envelope["results"] = []
        return _cap_list_experiments_breakdowns(envelope, summary=summary)

    # Detail: run detail query
    try:
        results = _run_detail()
    except Neo4jClientError:
        if search_text and filter_kwargs["search_text"] == search_text:
            # Not yet escaped (summary succeeded without retry)
            logger.debug("list_experiments detail: Lucene parse error, retrying")
            escaped = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
            results = _run_detail(st=escaped, final=True)
        else:
            raise

    # Post-process results
    processed = []
    for row in results:
        r = dict(row)
        # Cast is_time_course string to bool
        r["is_time_course"] = r["is_time_course"] == "time_course"

        # Consolidate gene status counts into dict
        sig_up = r.pop("significant_up_count")
        sig_down = r.pop("significant_down_count")
        r["genes_by_status"] = {
            "significant_up": sig_up,
            "significant_down": sig_down,
            "not_significant": r["gene_count"] - sig_up - sig_down,
        }

        # Assemble timepoints from parallel arrays
        tp_count = r.pop("time_point_count", 0)
        tp_labels = r.pop("time_point_labels", [])
        tp_orders = r.pop("time_point_orders", [])
        tp_hours = r.pop("time_point_hours", [])
        tp_totals = r.pop("time_point_totals", [])
        tp_sig_up = r.pop("time_point_significant_up", [])
        tp_sig_down = r.pop("time_point_significant_down", [])
        # Pop (don't get) — strips the experiment-level field from r so it
        # doesn't leak into the response. Per-TP growth_phase below replaces it.
        tp_growth_phases = r.pop("time_point_growth_phases", [])
        stat_arrays = {
            out_key: r.pop(kg_key, None) or []
            for out_key, kg_key in _TABLE_STATS_ARRAYS
        }
        low_signal_basis = r.get("low_signal_basis")
        if verbose and r.get("data_caveats") is not None:
            r["table_stats"] = [
                {
                    "timepoint": (tp_labels[i] or None) if i < len(tp_labels) else None,
                    "timepoint_order": tp_orders[i],
                    "timepoint_hours": (
                        tp_hours[i] if i < len(tp_hours) and tp_hours[i] != -1.0
                        else None),
                    "reported_gene_count": (
                        tp_totals[i] if i < len(tp_totals) else None),
                    **{
                        k: (arr[i] if i < len(arr) else None)
                        for k, arr in stat_arrays.items()
                        if k != "low_signal_count"
                    },
                    "low_signal_count": (
                        stat_arrays["low_signal_count"][i]
                        if low_signal_basis
                        and i < len(stat_arrays["low_signal_count"])
                        else None),
                }
                for i in range(len(tp_orders))
            ]
        elif verbose:
            r["table_stats"] = []

        if r["is_time_course"] and tp_count > 0:
            timepoints = []
            for i in range(tp_count):
                tp_total = tp_totals[i]
                tp_up = tp_sig_up[i]
                tp_down = tp_sig_down[i]
                tp = {
                    "timepoint": tp_labels[i] if tp_labels[i] != "" else None,
                    "timepoint_order": tp_orders[i],
                    "timepoint_hours": tp_hours[i] if tp_hours[i] != -1.0 else None,
                    "growth_phase": (
                        tp_growth_phases[i]
                        if i < len(tp_growth_phases) and tp_growth_phases[i]
                        else None
                    ),
                    "gene_count": tp_total,
                    "genes_by_status": {
                        "significant_up": tp_up,
                        "significant_down": tp_down,
                        "not_significant": tp_total - tp_up - tp_down,
                    },
                }
                timepoints.append(tp)
            r["timepoints"] = timepoints
        # Non-time-course: omit timepoints key entirely. tp_growth_phases is
        # popped above so the experiment-level field never leaks into r.

        # Sparse: design_notes only when the KG carries it.
        if r.get("design_notes") is None:
            r.pop("design_notes", None)

        # Gate verbose-only fields
        if not verbose:
            r.pop("cluster_count", None)
            r.pop("derived_metric_gene_count", None)
            r.pop("derived_metric_types", None)
            r.pop("reports_derived_metric_types", None)
            r.pop("data_notes", None)
            r.pop("low_signal_basis", None)

        processed.append(r)

    envelope["returned"] = len(processed)
    envelope["offset"] = offset
    envelope["truncated"] = envelope["total_matching"] > offset + len(processed)
    envelope["results"] = processed
    return _cap_list_experiments_breakdowns(envelope, summary=summary)


_SEARCH_ONTOLOGY_NARROWING = (
    "level", "tree", "interpro_type", "module_type", "min_gene_count", "organism",
)


def _search_ontology_one(
    conn, ontology: str, *, search_text: str | None, mode: str,
    limit: int | None, offset: int, level: int | None,
    facet: dict, informative_only: bool, verbose: bool,
    min_gene_count: int | None, organism: str | None,
) -> tuple[dict, list[dict], str | None]:
    """Run the summary (+ detail) query for ONE ontology with Lucene retry.

    Returns (summary_row, detail_rows, effective_text). `detail_rows` is
    empty when `limit == 0`. `effective_text` is the search_text actually
    used — the Lucene-escaped form when a retry occurred, else the input
    unchanged (or None in browse mode). Search mode retries once with the
    Lucene-escaped text on a parse error; browse mode never touches the
    fulltext index.
    """
    effective_text = search_text
    common = dict(
        ontology=ontology, level=level, informative_only=informative_only,
        min_gene_count=min_gene_count, organism=organism, **facet,
    )

    def _summary(text, final=False):
        cypher, params = build_search_ontology_summary(
            search_text=text, **common,
        )
        rows = (
            _run_fulltext(conn, cypher, params, text) if final
            else conn.execute_query(cypher, **params)
        )
        return rows[0] if rows else {}

    def _detail(text, final=False):
        cypher, params = build_search_ontology(
            search_text=text, limit=limit, offset=offset, verbose=verbose,
            **common,
        )
        if final:
            return _run_fulltext(conn, cypher, params, text)
        return conn.execute_query(cypher, **params)

    try:
        raw_summary = _summary(effective_text)
    except Neo4jClientError:
        if mode != "search":
            raise
        logger.debug(
            "search_ontology[%s]: Lucene parse error, retrying escaped", ontology,
        )
        effective_text = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
        raw_summary = _summary(effective_text, final=True)

    if limit == 0:
        return raw_summary, [], effective_text

    try:
        rows = _detail(effective_text)
    except Neo4jClientError:
        if mode != "search" or effective_text != search_text:
            raise
        logger.debug(
            "search_ontology[%s] detail: Lucene parse error, retrying", ontology,
        )
        effective_text = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
        rows = _detail(effective_text, final=True)
    return raw_summary, rows, effective_text


def search_ontology(
    search_text: str | None = None,
    ontology: str | list[str] | None = None,
    summary: bool = False,
    limit: int | None = None,
    offset: int = 0,
    level: int | None = None,
    tree: str | None = None,
    informative_only: bool = False,
    verbose: bool = False,
    interpro_type: str | None = None,
    min_gene_count: int | None = None,
    organism: str | None = None,
    module_type: str | None = None,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Search or browse ontology terms, one or many ontologies per call.

    Two modes, chosen by `search_text`:

    - **search** (`search_text` given): Lucene fulltext query over term
      names, rows ranked by `score` DESC within each ontology.
    - **browse** (`search_text` None / empty): plain label scan, rows ranked
      by `gene_count` DESC then id, `score` is None. Narrow with `level`,
      a facet (`tree` / `interpro_type` / `module_type`), `min_gene_count`
      or `organism`; a truncated browse with none of those set adds a warning.

    Args:
        search_text: Lucene fulltext query, or None/'' for browse mode.
        ontology: One ontology key, a list of keys, or None for all 18 in
            ONTOLOGY_CONFIG order. Duplicates collapse; unknown keys raise.
        summary: Return only summary fields (forces limit=0, empty results).
        limit: Max detail rows PER ONTOLOGY (lockstep paging on multi-
            ontology calls — `returned` is at most `limit * n_ontologies`).
        offset: Skip this many detail rows per ontology.
        level: Restrict to terms at this hierarchy level (0 = root).
        tree: BRITE-only sub-tree facet; raises when brite is not in the set.
        informative_only: Drop uninformative (root / catch-all) terms.
        verbose: Add `description`, `level_kind`, `direct_gene_count`
            (hierarchical ontologies), the per-ontology `term_verbose`
            columns, and the KEGG `discussed_in_publications` list.
        interpro_type: InterPro-only stratum facet (e.g. 'FAMILY'); raises
            when interpro is not in the set.
        min_gene_count: Keep terms with at least this many annotated genes
            (`organism_gene_count` when `organism` is set).
        organism: Scope gene counts to one organism; rows gain
            `organism_gene_count` and browse ranks by it. Resolved by the
            shared organism resolver (matched by name: exact name or
            synonym first, then whole words, then partial; best tier wins;
            e.g. 'MED4'); an unknown
            or ambiguous name raises ValueError.
        module_type: kegg_module-only facet: 'pathway' (a route) or
            'signature' (a marker set). None keeps both. Raises when
            kegg_module is not in the set.
        conn: Optional graph connection (defaults to the shared connection).

    Returns dict with keys: mode ('search' | 'browse'), total_entries,
    total_matching, score_max, score_median, returned, offset, truncated,
    by_ontology [{ontology, total_entries, total_matching, score_max,
    returned, truncated}], by_level [{level, count}] (browse, single ontology only —
    `[]` on multi-ontology browse because level scales differ),
    by_interpro_type, by_family_type, skipped_ontologies, warnings, results.
    On multi-ontology calls the flat counts are sums (score_max the max)
    across ontologies and rows are grouped by ontology in config order.
    Per result: id, name, ontology_type, score, level, is_informative,
    gene_count, organism_count, tree / tree_code (BRITE), interpro_type
    (InterPro), module_type (kegg_module), organism_gene_count (when `organism` is set). KEGG rows
    also carry discussed_by_n_publications.

    Raises ValueError on an unknown ontology key, or when a facet's owning
    ontology is not in the requested set.
    """
    search_text = _normalize_search_text(search_text)
    from collections import Counter

    mode = "search" if search_text and search_text.strip() else "browse"
    effective_text = search_text if mode == "search" else None

    requested = _normalize_ontology_arg(ontology)
    if requested is None:
        requested = list(ONTOLOGY_CONFIG)
    # Config order is the row / by_ontology order, whatever the caller wrote.
    ontologies = [key for key in ONTOLOGY_CONFIG if key in requested]

    facet_filters = _active_trust_filters(
        tree=tree, interpro_type=interpro_type, module_type=module_type,
    )
    if len(ontologies) == 1:
        _validate_trust_filters(ontologies[0], facet_filters)
    targets, skipped, warnings, per_ontology = _resolve_multi_ontology(
        ontologies, facet_filters,
    )
    if summary:
        limit = 0

    conn = _default_conn(conn)
    if organism is not None:
        # Same tiered resolution as every other organism-taking tool
        # ('MED4' -> 'Prochlorococcus MED4'; unknown / ambiguous raises).
        organism = _validate_organism_inputs(organism, None, None, conn)

    results: list[dict] = []
    by_ontology: list[dict] = []
    level_counter: Counter = Counter()
    single_summary: dict | None = None
    sanitised_text: str | None = None
    for key in targets:
        raw_summary, rows, used_text = _search_ontology_one(
            conn, key, search_text=effective_text, mode=mode,
            limit=limit, offset=offset, level=level,
            facet=per_ontology.get(key, {}),
            informative_only=informative_only, verbose=verbose,
            min_gene_count=min_gene_count, organism=organism,
        )
        if used_text is not None and used_text != effective_text:
            sanitised_text = used_text
        if single_summary is None:
            single_summary = raw_summary
        o_total = raw_summary.get("total_matching") or 0
        for r in rows:
            r["ontology_type"] = key
            # Strip sparse BRITE-only fields when absent
            if r.get("tree") is None:
                r.pop("tree", None)
                r.pop("tree_code", None)
            # Sparse kegg_module-only facet column
            if r.get("module_type") is None:
                r.pop("module_type", None)
        results.extend(rows)
        by_ontology.append({
            "ontology": key,
            "total_entries": raw_summary.get("total_entries") or 0,
            "total_matching": o_total,
            "score_max": raw_summary.get("score_max"),
            "returned": len(rows),
            "truncated": (
                o_total > 0 if limit == 0 else o_total > offset + len(rows)
            ),
        })
        for entry in raw_summary.get("by_level") or []:
            if entry and entry.get("level") is not None:
                level_counter[entry["level"]] += entry.get("count") or 0

    score_values = [e["score_max"] for e in by_ontology if e["score_max"] is not None]
    if len(by_ontology) == 1 and single_summary is not None:
        score_median = single_summary.get("score_median")
    else:
        returned_scores = [
            r["score"] for r in results if r.get("score") is not None
        ]
        score_median = (
            float(statistics.median(returned_scores)) if returned_scores else None
        )

    truncated = any(e["truncated"] for e in by_ontology)
    if mode == "browse" and truncated and not any(
        v is not None
        for v in (level, tree, interpro_type, module_type, min_gene_count, organism)
    ):
        warnings = warnings + [
            "Browse mode truncated with no narrowing filter — set level, "
            "min_gene_count, organism or a facet (tree / interpro_type / "
            "module_type), "
            "or raise limit / page with offset, to see the rest."
        ]
    if sanitised_text is not None:
        warnings = warnings + [
            f"search_text was sanitised to '{sanitised_text}'"
        ]

    def _facet_rollup(owner: str, column: str) -> list[dict]:
        counter = Counter(
            r.get(column) for r in results
            if r.get("ontology_type") == owner and r.get(column) is not None
        )
        return _freq_rollup(counter, column)

    return {
        "mode": mode,
        "total_entries": sum(e["total_entries"] for e in by_ontology),
        "total_matching": sum(e["total_matching"] for e in by_ontology),
        "score_max": max(score_values) if score_values else None,
        "score_median": score_median,
        "returned": len(results),
        "offset": offset,
        "truncated": truncated,
        "by_ontology": by_ontology,
        # Levels are ontology-scoped scales (GO depth != KEGG != TCDB), so
        # the rollup is only meaningful for a single-ontology browse.
        "by_level": (
            [{"level": lvl, "count": n} for lvl, n in sorted(level_counter.items())]
            if len(by_ontology) == 1 else []
        ),
        "by_interpro_type": _facet_rollup("interpro", "interpro_type"),
        "by_family_type": _facet_rollup("ncbifam", "family_type"),
        "skipped_ontologies": skipped,
        "warnings": warnings,
        "results": results,
    }


@listify_bare_str
def search_homolog_groups(
    search_text: str,
    source: str | None = None,
    taxonomic_level: str | None = None,
    max_specificity_rank: int | None = None,
    cyanorak_roles: list[str] | None = None,
    cog_categories: list[str] | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Search ortholog groups by text (Lucene fulltext).

    Returns dict with keys: total_entries, total_matching, by_source,
    by_level, top_cyanorak_roles, top_cog_categories,
    score_max, score_median, warnings (always []), returned, truncated,
    results.

    cyanorak_roles: filter to groups linked to these Cyanorak role IDs.
    cog_categories: filter to groups linked to these COG category IDs.
    Per result (compact): group_id, group_name, consensus_gene_name,
    consensus_product, source, taxonomic_level, specificity_rank,
    member_count, organism_count, score.
    Per result (verbose): adds description, functional_description,
    genera, has_cross_genus_members.

    summary=True: results=[], summary fields only.
    """
    search_text = _normalize_search_text(search_text)
    if not search_text or not search_text.strip():
        raise ValueError("search_text must not be empty.")
    if summary:
        limit = 0

    conn = _default_conn(conn)

    # Validate enum params
    if source is not None and source not in VALID_OG_SOURCES:
        raise ValueError(
            f"Invalid source '{source}'. Valid: {sorted(VALID_OG_SOURCES)}"
        )
    if taxonomic_level is not None and taxonomic_level not in VALID_TAXONOMIC_LEVELS:
        raise ValueError(
            f"Invalid taxonomic_level '{taxonomic_level}'. "
            f"Valid: {sorted(VALID_TAXONOMIC_LEVELS)}"
        )
    if max_specificity_rank is not None and not (
        0 <= max_specificity_rank <= MAX_SPECIFICITY_RANK
    ):
        raise ValueError(
            f"Invalid max_specificity_rank {max_specificity_rank}. "
            f"Valid: 0-{MAX_SPECIFICITY_RANK}."
        )

    filter_kwargs = dict(
        source=source, taxonomic_level=taxonomic_level,
        max_specificity_rank=max_specificity_rank,
        cyanorak_roles=cyanorak_roles, cog_categories=cog_categories,
    )

    effective_text = search_text

    # Summary query — always runs
    try:
        sum_cypher, sum_params = build_search_homolog_groups_summary(
            search_text=effective_text, **filter_kwargs)
        raw_summary = conn.execute_query(sum_cypher, **sum_params)[0]
    except Neo4jClientError:
        logger.debug("search_homolog_groups: Lucene parse error, retrying with escaped query")
        effective_text = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
        sum_cypher, sum_params = build_search_homolog_groups_summary(
            search_text=effective_text, **filter_kwargs)
        raw_summary = _run_fulltext(conn, sum_cypher, sum_params, effective_text)[0]

    total_matching = raw_summary["total_matching"]
    envelope = {
        "total_entries": raw_summary["total_entries"],
        "total_matching": total_matching,
        "by_source": _rename_freq(raw_summary["by_source"], "source"),
        "by_level": _rename_freq(raw_summary["by_level"], "taxonomic_level"),
        "top_cyanorak_roles": raw_summary["top_cyanorak_roles"],
        "top_cog_categories": raw_summary["top_cog_categories"],
        "score_max": raw_summary["score_max"],
        "score_median": raw_summary["score_median"],
        "warnings": [],
    }

    # Detail query — skip when limit=0
    if limit == 0:
        envelope["returned"] = 0
        envelope["offset"] = offset
        envelope["truncated"] = total_matching > 0
        envelope["results"] = []
        return envelope

    try:
        det_cypher, det_params = build_search_homolog_groups(
            search_text=effective_text, **filter_kwargs,
            verbose=verbose, limit=limit, offset=offset)
        results = conn.execute_query(det_cypher, **det_params)
    except Neo4jClientError:
        if effective_text == search_text:
            logger.debug("search_homolog_groups detail: Lucene parse error, retrying")
            effective_text = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
            det_cypher, det_params = build_search_homolog_groups(
                search_text=effective_text, **filter_kwargs,
                verbose=verbose, limit=limit, offset=offset)
            results = _run_fulltext(conn, det_cypher, det_params, effective_text)
        else:
            raise

    envelope["returned"] = len(results)
    envelope["offset"] = offset
    envelope["truncated"] = total_matching > offset + len(results)
    envelope["results"] = results
    return envelope


@listify_bare_str
def genes_by_homolog_group(
    group_ids: list[str],
    organisms: list[str] | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Find member genes of ortholog groups.

    Returns dict with keys: total_matching, total_genes,
    total_categories, genes_per_group_max, genes_per_group_median,
    by_organism, by_clade, top_categories, top_groups,
    not_found_groups, not_matched_groups,
    not_found_organisms, not_matched_organisms, resolved_aliases,
    warnings (advisory, [] when clean), returned, truncated, results.
    Per result (compact): locus_tag, gene_name, product,
    organism_name, gene_category, group_id.
    Per result (verbose): adds gene_summary, function_description,
    consensus_product, source.

    by_clade: one entry per (genus, clade) among matched genes, with
    genus, clade, organism_count, organisms_in_clade, gene_count; sorted
    by genus then clade, nulls last; [] when nothing matched. Counts are
    a union across the input groups; call once per group for per-group
    breadth. organisms_in_clade counts every KG organism in that genus
    and clade, and ignores the organisms filter.

    group_ids: Accepts the canonical prefixed form (`cyanorak:CK_00000364`,
        `eggnog:COG0592@2`) or a bare accession (`CK_00000364`,
        `COG0592@2`) — resolved to canonical before the query runs; see
        `resolved_aliases` in the envelope.

    summary=True: results=[], summary fields only.

    Raises:
        ValueError: if group_ids is empty.
    """
    if not group_ids:
        raise ValueError("group_ids must not be empty.")
    if summary:
        limit = 0

    # Bare group IDs (`CK_00000364`, `COG0592@2`) coerced to canonical
    # prefixed form before any query.
    group_ids, resolved_aliases = _coerce_ids(group_ids, _GROUP_ID_COERCIONS)

    conn = _default_conn(conn)

    # Backlog 2.8: each `organisms` entry resolves to exact canonical names
    # (per-entry for the not_found / not_matched diagnostics, unioned for
    # the row / summary builders).
    organism_inputs, organism_names = _organism_inputs(organisms, conn)

    # Summary query — always runs
    sum_cypher, sum_params = build_genes_by_homolog_group_summary(
        group_ids=group_ids, organism_names=organism_names,
    )
    raw_summary = conn.execute_query(sum_cypher, **sum_params)[0]

    by_group_all = _rename_freq(raw_summary["by_group_raw"], "group_id")
    group_counts = [g["count"] for g in by_group_all]

    total_matching = raw_summary["total_matching"]
    # count DESC, then organism_name ASC — apoc.coll.frequencies has no
    # defined tie order, so ties (equal counts) would otherwise reorder
    # between KG builds; _rename_freq's sort is by count only.
    by_organism = _rename_freq(raw_summary["by_organism"], "organism_name")
    by_organism.sort(key=lambda row: (-row["count"], row["organism_name"]))
    envelope = {
        "total_matching": total_matching,
        "total_genes": raw_summary["total_genes"],
        "total_categories": raw_summary["total_categories"],
        "genes_per_group_max": max(group_counts) if group_counts else 0,
        "genes_per_group_median": (
            statistics.median(group_counts) if group_counts else 0
        ),
        "by_organism": by_organism,
        "top_categories": _rename_freq(raw_summary["by_category_raw"], "category")[:5],
        "top_groups": by_group_all[:5],
        "not_found_groups": raw_summary["not_found_groups"],
        "not_matched_groups": raw_summary["not_matched_groups"],
        "resolved_aliases": resolved_aliases,
        "warnings": [],
    }

    # Diagnostics query — only when organisms filter is active
    if organisms is not None:
        diag_cypher, diag_params = build_genes_by_homolog_group_diagnostics(
            group_ids=group_ids, organism_inputs=organism_inputs,
        )
        raw_diag = conn.execute_query(diag_cypher, **diag_params)[0]
        envelope["not_found_organisms"] = raw_diag["not_found_organisms"]
        envelope["not_matched_organisms"] = raw_diag["not_matched_organisms"]
    else:
        envelope["not_found_organisms"] = []
        envelope["not_matched_organisms"] = []

    # by_clade query — runs on summary and detail calls alike. Sorted in
    # Python (genus, clade; nulls last) for a deterministic order.
    clade_cypher, clade_params = build_genes_by_homolog_group_by_clade(
        group_ids=group_ids, organism_names=organism_names,
    )
    by_clade = [
        {
            "genus": r["genus"],
            "clade": r["clade"],
            "organism_count": r["organism_count"],
            "organisms_in_clade": r["organisms_in_clade"],
            "gene_count": r["gene_count"],
        }
        for r in conn.execute_query(clade_cypher, **clade_params)
    ]
    by_clade.sort(key=lambda e: (
        e["genus"] is None, e["genus"] or "",
        e["clade"] is None, e["clade"] or "",
    ))
    envelope["by_clade"] = by_clade

    # Detail query — skip when limit=0
    if limit == 0:
        envelope["returned"] = 0
        envelope["offset"] = offset
        envelope["truncated"] = total_matching > 0
        envelope["results"] = []
        return envelope

    det_cypher, det_params = build_genes_by_homolog_group(
        group_ids=group_ids, organism_names=organism_names,
        verbose=verbose, limit=limit, offset=offset,
    )
    results = conn.execute_query(det_cypher, **det_params)

    envelope["returned"] = len(results)
    envelope["offset"] = offset
    envelope["truncated"] = total_matching > offset + len(results)
    envelope["results"] = results
    return envelope


_LINK_KINDS: tuple[str, ...] = ("composition", "membership", "router")


@lru_cache(maxsize=1)
def _term_label_to_ontology() -> dict[str, str]:
    """Node label -> ontology key, PfamClan folding into pfam."""
    out: dict[str, str] = {}
    for key, cfg in ONTOLOGY_CONFIG.items():
        out[cfg["label"]] = key
        if cfg.get("parent_label"):
            out[cfg["parent_label"]] = key
    return out


@lru_cache(maxsize=1)
def _bridge_registry() -> dict[str, tuple[str, str]]:
    """Bridge rel type -> (target ontology key, link_kind), from config."""
    out: dict[str, tuple[str, str]] = {}
    for cfg in ONTOLOGY_CONFIG.values():
        for rel, target, kind in cfg.get("bridges_out") or []:
            out[rel] = (target, kind)
    return out


# Props carried by only SOME nodes of their label (KEGG chemistry counts live
# on pathway terms, not KO / module rows; KeggModule `module_id` /
# `step_count` / `definition` live on level-3 modules, not class nodes).
# Neo4j has no null property, so a null here means "not carried" — stripped,
# like `direct_gene_count`. Every other owned prop keeps a null (e.g. ncbifam
# `gene_symbol`), which is information.
_TERM_DETAILS_SPARSE_COUNTS: frozenset[str] = frozenset({
    "direct_gene_count", "reaction_count", "metabolite_count",
    "module_id", "step_count", "definition",
})


def _term_details_row(row: dict, *, verbose: bool, organism: str | None) -> dict:
    """Project one builder row onto the compact / verbose term-details shape.

    Only the props the term's ontology declares under `term_details_compact`
    are carried (owned-but-null survives, except the count props in
    `_TERM_DETAILS_SPARSE_COUNTS`, which are stripped when null; a prop
    another ontology owns is absent). `direct_gene_count` is emitted only
    when the node carries a value — flat labels, PfamClan and BriteCategory
    have none.
    """
    labels = _term_label_to_ontology()
    label = next((lab for lab in row.get("labels") or [] if lab in labels), None)
    ontology = labels.get(label) if label else None
    cfg = ONTOLOGY_CONFIG.get(ontology, {}) if ontology else {}
    props_map = row.get("properties") or {}

    def _prop(name):
        if name in row:
            return row[name]
        return props_map.get(name)

    out: dict = {
        "term_id": row["term_id"],
        "ontology": ontology,
        "label": label,
        "name": row.get("name"),
        "description": row.get("description"),
        "level": row.get("level"),
        "level_kind": row.get("level_kind"),
        "is_informative": row.get("is_informative"),
        "gene_count": row.get("gene_count"),
        "organism_count": row.get("organism_count"),
    }
    compact_props = list(cfg.get("term_details_compact") or [])
    # Strip rule: emitted only when the node actually carries it (null on
    # flat labels, PfamClan, BriteCategory -> key absent, not null).
    direct_gene_count = _prop("direct_gene_count")
    if direct_gene_count is not None:
        out["direct_gene_count"] = direct_gene_count
    for prop in compact_props:
        if prop == "direct_gene_count" or prop in out:
            continue
        if prop in row or prop in props_map:
            value = _prop(prop)
            if value is None and prop in _TERM_DETAILS_SPARSE_COUNTS:
                continue
            out[prop] = value
    if organism is not None:
        out["organism_gene_count"] = row.get("organism_gene_count")
        # Level-3 KEGG modules carry the organism's completeness edge; a
        # null status means no step is covered, so it is kept, not stripped.
        if ontology == "kegg_module" and row.get("level") == 3:
            out["organism_module_status"] = _prop("organism_module_status")
            out["organism_steps_present"] = _prop("organism_steps_present")

    children = list(row.get("children") or [])
    children_total = row.get("children_total")
    if children_total is None:
        children_total = len(children)
    out["parents"] = list(row.get("parents") or [])
    out["children"] = children
    out["children_total"] = children_total
    out["children_truncated"] = children_total > len(children)

    bridges = _bridge_registry()
    raw_links = list(row.get("links_out") or [])
    n_router = sum(
        1 for link in raw_links
        if bridges.get(link.get("rel"), (None, None))[1] == "router"
    )
    interpro_type = _prop("interpro_type")
    links_out: list[dict] = []
    for link in raw_links:
        target_ontology, kind = bridges.get(link.get("rel"), (None, None))
        entry = {
            "rel": link.get("rel"),
            "link_kind": kind,
            "target_id": link.get("target_id"),
            "target_ontology": target_ontology,
            "target_name": link.get("target_name"),
        }
        if verbose:
            props = dict(link.get("props") or {})
            if kind == "router" and ontology == "interpro":
                props["router_ambiguous"] = bool(
                    n_router > 1 or interpro_type != "FAMILY"
                )
            entry["props"] = props
        links_out.append(entry)
    out["links_out"] = links_out

    if verbose:
        out["properties"] = props_map
        out["genes_by_organism"] = list(row.get("genes_by_organism") or [])
    return out


@listify_bare_str
def ontology_term_details(
    term_ids: list[str],
    organism: str | None = None,
    link_kinds: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = 50,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Describe ontology terms: hierarchy, counts, and cross-ontology links.

    Batch and cross-ontology — term IDs are self-prefixed CURIEs
    (`go:0006979`, `tcdb:3.A.1`, `merops.family:S14`, `interpro:IPR000362`,
    `ncbifam:NF000812`, `kegg.pathway:ko00010`, `kegg.module:M00531`,
    `pfam:PF00005`, `ec:1.1.1.1`, `cazy:GH13`). Rows come back in input order; IDs with no node land in
    `not_found`.

    Links are forward-only by construction. `composition` (tcdb / merops ->
    pfam, tcdb -> go_*) says what a family is built from — read it forward,
    never as "this Pfam domain implies that transporter". `membership`
    (pfam / ncbifam -> interpro, kegg -> brite, KO -> kegg_module,
    kegg_module -> pathway map) is a grouping. `router`
    (interpro -> ec / cazy) is recall-biased: it points at candidate
    functions and never assigns one to a gene — verbose `router_ambiguous`
    flags entries with more than one target or a non-FAMILY type.

    Args:
        term_ids: Term CURIEs to describe (any ontology, mixed is fine).
        organism: Scope `genes_by_organism` (verbose) to one organism and
            add `organism_gene_count` to every row. On KEGG module rows
            (level 3 of kegg_module) also add `organism_module_status` (the
            organism's completeness band) and `organism_steps_present`;
            both are null when no step of the module is covered in that
            organism. Resolved by the shared organism resolver (matched by
            name: exact name or synonym first, then whole words, then
            partial; best tier wins; e.g. 'MED4'); an unknown or ambiguous
            name raises ValueError.
        link_kinds: Keep only these link kinds ('composition', 'membership',
            'router'); None keeps all.
        verbose: Add `properties` (every node prop), `links_out[].props`
            (edge props such as `curated_tcids` / `member_id_count`, plus
            `router_ambiguous` on router links) and `genes_by_organism`.
        limit: Max rows returned per page (found rows only).
        offset: Skip this many found rows.
        conn: Optional graph connection (defaults to the shared connection).

    Returns dict with keys: total_matching (found rows), returned, offset,
    truncated, not_found, by_ontology [{ontology, count}], links_out_total,
    by_link_kind [{link_kind, count}], warnings, results.
    Per result: term_id, ontology, label (node label), name, description,
    level, level_kind, is_informative, gene_count, organism_count,
    direct_gene_count (hierarchical ontologies), the ontology's own detail
    props (e.g. tcdb_id / tc_class_id, family_class / catalytic_type,
    interpro_type, family_type / gene_symbol, module_type / module_id /
    step_count / definition / complete_organism_count — a prop the ontology
    does not own is absent, an owned null survives; module_id / step_count /
    definition are absent on KEGG module class nodes), parents [{id, name, level}],
    children [{id, name, level}] (capped at 50), children_total,
    children_truncated, links_out [{rel, link_kind, target_id,
    target_ontology, target_name}]. The rollups describe the whole batch,
    not the page.

    Raises ValueError when `term_ids` is empty or `link_kinds` names an
    unknown kind.

    Routing: genes_by_ontology(term_ids=[...]) for the annotated genes;
    search_ontology for discovery; kegg_module_completeness for module
    completeness across organisms; docs://ontologies/{ontology} for the
    per-ontology reference.
    """
    from collections import Counter

    if not term_ids:
        raise ValueError("term_ids must not be empty.")
    if link_kinds is not None:
        unknown = [k for k in link_kinds if k not in _LINK_KINDS]
        if unknown:
            raise ValueError(
                f"Unknown link_kind {', '.join(repr(k) for k in unknown)}. "
                f"Valid link_kinds: {', '.join(_LINK_KINDS)}."
            )
        link_kinds = list(link_kinds)

    # Bare term IDs (`ko00910`, `GO:0006979`) coerced to canonical CURIEs.
    term_ids, resolved_aliases = _coerce_ids(term_ids, _TERM_ID_COERCIONS)

    conn = _default_conn(conn)
    if organism is not None:
        organism = _validate_organism_inputs(organism, None, None, conn)
    cypher, params = build_ontology_term_details(
        term_ids=list(term_ids), link_kinds=link_kinds, verbose=verbose,
        organism=organism,
    )
    raw_rows = conn.execute_query(cypher, **params)

    found: list[dict] = []
    not_found: list[str] = []
    for row in raw_rows:
        if row.get("not_found") or not row.get("labels"):
            not_found.append(row["term_id"])
            continue
        found.append(_term_details_row(row, verbose=verbose, organism=organism))
    ontology_counter = Counter(r["ontology"] for r in found)
    link_counter: Counter = Counter()
    for r in found:
        for link in r["links_out"]:
            link_counter[link["link_kind"]] += 1

    total_matching = len(found)
    page = found[offset:] if limit is None else found[offset:offset + limit]

    return {
        "total_matching": total_matching,
        "returned": len(page),
        "offset": offset,
        "truncated": total_matching > offset + len(page),
        "not_found": not_found,
        "by_ontology": _freq_rollup(ontology_counter, "ontology"),
        "links_out_total": sum(link_counter.values()),
        "by_link_kind": _freq_rollup(link_counter, "link_kind"),
        "resolved_aliases": resolved_aliases,
        "warnings": [],
        "results": page,
    }


class _DefaultGeneSetSize(int):
    """An int that remembers it is a default (backlog 2d.8).

    genes_by_ontology warns about size-dropped terms only when the caller
    left both size bounds at their defaults: an explicit window (even one
    equal to the defaults) is a deliberate choice, not a silent drop. The
    value behaves as a plain int everywhere else (repr, arithmetic, JSON).
    """

    __slots__ = ()

    @classmethod
    def __get_pydantic_core_schema__(cls, source, handler):
        # Lets the MCP wrapper use these markers as parameter defaults: the
        # JSON schema then shows a plain integer default (5 / 500).
        from pydantic_core import core_schema
        return core_schema.int_schema(
            serialization=core_schema.plain_serializer_function_ser_schema(int),
        )


GENE_SET_SIZE_MIN_DEFAULT = _DefaultGeneSetSize(5)
GENE_SET_SIZE_MAX_DEFAULT = _DefaultGeneSetSize(500)


def _is_default_size(value) -> bool:
    return isinstance(value, _DefaultGeneSetSize)


def _size_warning_due(min_gene_set_size, max_gene_set_size) -> bool:
    """The genes_by_ontology size-filter warning fires while either bound is
    still the default: a bound the caller never chose can drop terms
    silently. Both bounds explicit (even 5 / 500) = the caller chose the
    window; counts stay in the envelope, the warning does not fire."""
    return (_is_default_size(min_gene_set_size)
            or _is_default_size(max_gene_set_size))


# Full fetches (limit=None) run the detail query in chunks of contiguous
# buckets summing to at most this many rows; a larger bucket goes alone.
_GBO_DETAIL_CHUNK_ROWS = 20_000


def _gbo_page_buckets(
    buckets: list[dict], offset: int, limit: int,
) -> tuple[list[dict], int]:
    """Buckets overlapping rows [offset, offset + limit) of the match.

    ``buckets`` are ordered (organism_name, term_id) with ``n_genes`` each;
    the detail rows follow the same order, so cumulative ``n_genes`` maps a
    row window onto buckets. Returns (page buckets, inner offset into the
    first of them). Empty when the window starts past the end.
    """
    out: list[dict] = []
    pos = 0
    first_lo: int | None = None
    for b in buckets:
        lo, hi = pos, pos + b["n_genes"]
        pos = hi
        if hi <= offset:
            continue
        if lo >= offset + limit:
            break
        if first_lo is None:
            first_lo = lo
        out.append(b)
    return out, (offset - first_lo if first_lo is not None else 0)


def _gbo_full_fetch_chunks(
    buckets: list[dict], offset: int,
) -> list[tuple[list[dict], int]]:
    """limit=None: every bucket from ``offset`` on, in chunks of contiguous
    buckets summing to <= _GBO_DETAIL_CHUNK_ROWS rows (a larger bucket goes
    alone). Returns [(chunk buckets, inner offset)]; only the first chunk can
    carry a non-zero inner offset."""
    chunks: list[tuple[list[dict], int]] = []
    cur: list[dict] = []
    cur_rows = 0
    cur_inner = 0
    pos = 0
    for b in buckets:
        lo, hi = pos, pos + b["n_genes"]
        pos = hi
        if hi <= offset:
            continue
        inner = max(offset - lo, 0)
        n = b["n_genes"] - inner
        if cur and cur_rows + n > _GBO_DETAIL_CHUNK_ROWS:
            chunks.append((cur, cur_inner))
            cur, cur_rows = [], 0
        if not cur:
            cur_inner = inner
        cur.append(b)
        cur_rows += n
    if cur:
        chunks.append((cur, cur_inner))
    return chunks


def _gbo_resolve_organism_scope(
    organism: "str | list[str] | None", conn: "GraphConnection",
) -> tuple["str | list[str] | None", list[str]]:
    """Resolve genes_by_ontology's organism scope.

    Returns (scope, not_found_organisms). ``scope`` is the canonical name for
    a str, a sorted de-duplicated list of canonical names for a list (may be
    empty when nothing matched), or None for every organism.
    """
    if organism is None:
        return None, []
    if isinstance(organism, str):
        try:
            resolved = _validate_organism_inputs(
                organism=organism, locus_tags=None, experiment_ids=None,
                conn=conn,
            )
        except ValueError as exc:
            if "matches multiple organisms" in str(exc):
                raise ValueError(
                    f"{exc}. To query several organisms at once, pass a "
                    f"list (e.g. organism=['{organism}'])."
                ) from exc
            raise
        return resolved, []
    entries = list(organism)
    if not entries:
        raise ValueError("organism list must not be empty.")
    scope: set[str] = set()
    not_found: list[str] = []
    for entry in entries:
        cypher, params = build_resolve_organism_for_organism(organism=entry)
        rows = conn.execute_query(cypher, **params)
        orgs = rows[0].get("organisms", []) if rows else []
        if orgs:
            scope.update(orgs)
        elif entry not in not_found:
            not_found.append(entry)
    return sorted(scope), not_found


def _gbo_organisms_with_genes(conn: "GraphConnection") -> list[str]:
    """Every organism with genes — the universe behind organism=None."""
    rows = conn.execute_query(
        "MATCH (o:OrganismTaxon) WHERE coalesce(o.gene_count, 0) > 0 "
        "RETURN collect(DISTINCT o.preferred_name) AS organisms"
    )
    names: set[str] = set()
    for r in rows or []:
        if r.get("organisms"):
            names.update(r["organisms"])
        elif r.get("organism_name"):
            names.add(r["organism_name"])
    return sorted(names)


@listify_bare_str
def genes_by_ontology(
    ontology: str,
    organism: str | list[str] | None = None,
    level: int | None = None,
    term_ids: list[str] | None = None,
    min_gene_set_size: int = GENE_SET_SIZE_MIN_DEFAULT,
    max_gene_set_size: int | None = GENE_SET_SIZE_MAX_DEFAULT,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    tree: str | None = None,
    informative_only: bool = False,
    sources: list[str] | None = None,
    evidence: list[str] | None = None,
    max_tier: int | None = None,
    min_evidence_score: float | None = None,
    call_class: list[str] | None = None,
    tcdb_call: list[str] | None = None,
    interpro_type: str | None = None,
    include_weak_tcdb_hits: bool = False,
    module_type: str | None = None,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Find genes x ontology-term pairs (TERM2GENE), three input modes.

    Mode 1 (term_ids only): expand DOWN, row term_id = input term.
    Mode 2 (level only): roll UP, row term_id = level-N ancestor.
    Mode 3 (level + term_ids): Mode 2 scoped to provided level-N terms.

    ``organism`` sets which genomes are searched:

    - a ``str``: one organism. It must match exactly one organism; a name
      that matches several raises ``ValueError`` (pass a list instead).
    - a ``list[str]``: these organisms. Each entry is matched by name
      (exact name or synonym first, then whole words, then partial; best
      tier wins) and may
      expand to several strains (``"Prochlorococcus"`` matches every
      Prochlorococcus genome); the matches are unioned and de-duplicated.
      Entries that match nothing are listed in ``not_found_organisms``. An
      empty list raises ``ValueError``.
    - ``None`` (default): every organism with genes.

    Gene sets are counted per (term, organism): ``min_gene_set_size`` /
    ``max_gene_set_size`` bound a term's gene set inside one genome. Left at
    their defaults, the bounds are 5 / 500 for a single ``str`` organism and
    off (1 / None) for a list or None, so a term with a few genes per strain
    is not dropped from a presence answer. Explicit values always apply.

    Rows carry ``organism_name`` and are ordered by
    (``organism_name``, ``term_id``, ``locus_tag``); ``offset`` / ``limit``
    page over that order, and ``limit=None`` returns every row.

    Trust filters bind on the gene->term edge before the hierarchy walk, so
    they shape the gene set itself and not just the rows you read. They all
    default to None and none of them filters by default:

    - ``sources``: keep edges asserted by any of the named pipelines.
    - ``evidence``: keep edges on the named rungs of the strength ladder
      (curated > signature > homology > family_inferred > domain_inferred).
    - ``max_tier``: keep edges at or above this confidence band (tier 1..3;
      see the ``tier`` trust axis for its per-ontology meaning). Edges with
      no tier are kept and counted in the ``by_tier`` null bucket.
    - ``min_evidence_score``: the one numeric cutoff. Sets
      ``evidence_score_signals`` in the envelope.
    - ``call_class``: MEROPS only — separate real peptidases from
      catalytically-dead homologs.
    - ``tcdb_call``: TCDB only — keep edges of the named call kinds
      (``diamond_best_hit``, ``diamond_tier``, ``eggnog``); values are
      validated against the ``Gene_has_tcdb_family.tcdb_call`` vocabulary.
    - ``interpro_type``: InterPro only — the term-side stratum facet.
    - ``module_type``: kegg_module only — the term-side facet:
      ``'pathway'`` (a route) or ``'signature'`` (a marker set). None keeps
      both. Rows of kegg_module carry ``module_type``.

    TCDB gene sets are gated: only ``tcdb_gate`` ``direct`` / ``annotated``
    edges count, so distinct genes per term equal ``TcdbFamily.gene_count``.
    One row per (gene, term); the row reports one representative edge
    (best hit, then tier, then eggNOG, then identity) as ``tcdb_call`` /
    ``tcdb_gate``, and ``tcdb_calls`` lists every call kind on the gene's
    edges along the term's lineage. ``min_evidence_score`` raises on TCDB
    (no composite score).

    ``include_weak_tcdb_hits`` (default False) also returns the edges the KG
    stamps ``tcdb_gate='below_gate'`` (weak DIAMOND hits), one row each,
    tagged ``tcdb_gate='below_gate'``; default rows are unchanged. TCDB only:
    passing True for any other ontology changes nothing.

    Returns dict with the standard envelope plus ``trust_axes``,
    ``by_evidence``, ``by_tier``, ``by_sources``, ``by_call_class``,
    ``by_tcdb_call`` (always present; empty unless TCDB is queried, like ``by_call_class``), ``evidence_score_stats`` (None for TCDB,
    which has no composite score), ``filters_applied``,
    ``skipped_ontologies`` and ``warnings``.

    Organism keys: ``organism_name`` (the organism when exactly one is in
    scope, else None); ``by_organism`` (``organism_name``, ``gene_count``,
    ``term_count``, ``row_count`` per organism with at least one row,
    largest ``gene_count`` first; ``row_count`` sums to
    ``total_matching``); ``organisms_without_genes`` (organisms in scope
    with no row, sorted); ``not_found_organisms`` (list entries that
    matched no organism). ``top_terms`` entries carry ``organism_count``
    and a ``count`` summed across organisms; ``total_terms`` and
    ``by_level.n_terms`` count distinct terms; ``genes_per_term_*`` are
    over per-(term, organism) gene sets.

    ``size_filtered_terms`` / ``size_filtered_genes`` (always present, int)
    report what the ``min_gene_set_size`` / ``max_gene_set_size`` bounds
    dropped: (term, organism) gene sets that pass every other filter but
    fall outside the size window, and distinct genes lost from ``total_genes`` because they sit
    only in those terms. Both are 0 when nothing is dropped or when the size
    filters are no-ops (``min_gene_set_size <= 1`` and
    ``max_gene_set_size=None``). A warning fires when terms were dropped
    and either bound was left at its default (passing both bounds, even
    5 / 500, is a deliberate window and gets no warning); pass
    ``min_gene_set_size=1, max_gene_set_size=None`` to enumerate every
    gene.

    Raises ValueError when the ontology does not carry a filter you set.
    """
    from collections import Counter

    # --- Input validation ---
    if ontology not in ALL_ONTOLOGIES:
        raise ValueError(
            f"Invalid ontology '{ontology}'. Valid: {ALL_ONTOLOGIES}"
        )
    trust_filters = _active_trust_filters(
        sources=sources, evidence=evidence, max_tier=max_tier,
        min_evidence_score=min_evidence_score, call_class=call_class,
        tcdb_call=tcdb_call, interpro_type=interpro_type, tree=tree,
        module_type=module_type,
    )
    _validate_trust_filters(ontology, trust_filters)
    if level is None and not term_ids:
        raise ValueError(
            "At least one of `level` or `term_ids` must be provided."
        )
    # Cross-organism scope (list / None): size bounds still at their default
    # markers resolve to "no bound"; one organism (str) keeps 5 / 500.
    # Explicit values always apply, per (term, organism).
    single_scope = isinstance(organism, str)
    if organism is not None and not single_scope and not list(organism):
        raise ValueError("organism list must not be empty.")
    eff_min = min_gene_set_size
    eff_max = max_gene_set_size
    if not single_scope:
        if _is_default_size(eff_min):
            eff_min = 1
        if _is_default_size(eff_max):
            eff_max = None
    if eff_min < 0:
        raise ValueError("min_gene_set_size must be >= 0.")
    if eff_max is not None and eff_max < eff_min:
        raise ValueError("max_gene_set_size must be >= min_gene_set_size.")
    bounds_active = eff_min > 1 or eff_max is not None
    if summary:
        limit = 0

    # Bare term IDs (`ko00910`, `GO:0006979`) coerced to canonical CURIEs
    # before validation — see `_coerce_ids`.
    term_ids, resolved_aliases = _coerce_ids(term_ids, _TERM_ID_COERCIONS)

    conn = _default_conn(conn)

    # Categorical filter values are owned by the graph's ControlledVocabulary
    # nodes, never by this file. A missing node degrades to a pivot read.
    trust_warnings = _validate_categorical_values(conn, ontology, trust_filters)

    # Resolve the organism scope: canonical str, resolved list, or None.
    scope, not_found_organisms = _gbo_resolve_organism_scope(organism, conn)
    if single_scope:
        organism_name = scope
    elif scope is not None and len(scope) == 1:
        organism_name = scope[0]
    else:
        organism_name = None
    scope_empty = scope is not None and not single_scope and not scope

    # --- Query V: validate term_ids (only when provided) ---
    not_found: list[str] = []
    wrong_ontology: list[str] = []
    wrong_level: list[str] = []
    ok_term_ids: list[str] | None = None  # None = no validation needed
    if term_ids:
        v_cypher, v_params = build_genes_by_ontology_validate(
            term_ids=term_ids, ontology=ontology, level=level,
        )
        v_rows = conn.execute_query(v_cypher, **v_params)
        for r in v_rows:
            if r["status"] == "not_found":
                not_found.append(r["tid"])
            elif r["status"] == "wrong_ontology":
                wrong_ontology.append(r["tid"])
            elif r["status"] == "wrong_level":
                wrong_level.append(r["tid"])
        ok_term_ids = [r["tid"] for r in v_rows if r["status"] == "ok"]

    # Short-circuit when all term_ids are invalid or no organism resolved:
    # skip queries A/B/C/D and assemble an empty envelope. _stats and Counter
    # handle empty inputs; `if limit == 0:` below skips Query D.
    effective_term_ids = ok_term_ids if term_ids else None
    size_filtered_terms = 0
    size_filtered_genes = 0
    scope_kwargs = dict(
        ontology=ontology, organism=scope,
        level=level, term_ids=effective_term_ids,
        informative_only=informative_only,
        include_weak_tcdb_hits=include_weak_tcdb_hits,
        **trust_filters,
    )
    if (term_ids and not effective_term_ids) or scope_empty:
        per_term: list[dict] = []
        per_gene: list[dict] = []
        limit = 0  # forces detail to be skipped without re-checking summary flag
    else:
        # --- Query A: one bucket per (organism, term) ---
        pt_cypher, pt_params = build_genes_by_ontology_per_term(
            min_gene_set_size=eff_min, max_gene_set_size=eff_max,
            **scope_kwargs,
        )
        per_term = conn.execute_query(pt_cypher, **pt_params)

        # --- Query B: per-gene aggregate ---
        pg_cypher, pg_params = build_genes_by_ontology_per_gene(
            min_gene_set_size=eff_min, max_gene_set_size=eff_max,
            **scope_kwargs,
        )
        per_gene = conn.execute_query(pg_cypher, **pg_params)

        # --- Queries A'/B': size-filter diagnostic (only when active) ---
        # Re-run A and B with the size filters disabled; the difference is
        # what the size bounds silently dropped.
        if bounds_active:
            upt_cypher, upt_params = build_genes_by_ontology_per_term(
                min_gene_set_size=0, max_gene_set_size=None,
                **scope_kwargs,
            )
            unfiltered_per_term = conn.execute_query(upt_cypher, **upt_params)
            upg_cypher, upg_params = build_genes_by_ontology_per_gene(
                min_gene_set_size=0, max_gene_set_size=None,
                **scope_kwargs,
            )
            unfiltered_per_gene = conn.execute_query(upg_cypher, **upg_params)
            size_filtered_terms = max(
                len(unfiltered_per_term) - len(per_term), 0)
            size_filtered_genes = max(
                len(unfiltered_per_gene) - len(per_gene), 0)

    # One organism: tolerate rows without organism_name.
    if single_scope:
        for r in per_term:
            r.setdefault("organism_name", scope)
        for r in per_gene:
            r.setdefault("organism_name", scope)
    # Bucket order is the detail row order; the page planner walks it.
    per_term = sorted(
        per_term, key=lambda r: (r["organism_name"] or "", r["term_id"]))

    size_warnings: list[str] = []
    if size_filtered_terms > 0 and _size_warning_due(
            min_gene_set_size, max_gene_set_size):
        size_warnings.append(
            f"{size_filtered_terms} terms ({size_filtered_genes} genes not "
            f"otherwise covered) fell outside "
            f"min_gene_set_size={int(eff_min)} / "
            f"max_gene_set_size={None if eff_max is None else int(eff_max)} "
            "and were dropped. "
            "The defaults suit enrichment; to enumerate every gene pass "
            "min_gene_set_size=1 and a large max_gene_set_size "
            "(e.g. 100000 via MCP; None from Python)."
        )

    # --- Compose envelope ---
    # per_term rows are (organism, term) buckets; per-term fields sum the
    # buckets of each term.
    total_matching = sum(r["n_genes"] for r in per_term)
    total_genes = len(per_gene)

    terms: dict[str, dict] = {}
    for r in per_term:
        e = terms.get(r["term_id"])
        if e is None:
            terms[r["term_id"]] = {
                "term_id": r["term_id"], "term_name": r["term_name"],
                "level": r["level"], "best_effort": r["best_effort"],
                "is_informative": r["is_informative"],
                "count": r["n_genes"], "organism_count": 1,
            }
        else:
            e["count"] += r["n_genes"]
            e["organism_count"] += 1
    total_terms = len(terms)
    n_best_effort_terms = sum(1 for e in terms.values() if e["best_effort"])

    # by_category from per_gene
    cat_counter = Counter(r["gene_category"] for r in per_gene)
    by_category = [
        {"category": c, "count": n}
        for c, n in cat_counter.most_common()
    ]
    total_categories = len(cat_counter)

    # by_level: distinct terms (n_terms) and rows (row_count) from the
    # buckets, genes (n_genes) from per_gene.
    level_terms: dict[int, dict] = {}
    for t_entry in terms.values():
        lvl = t_entry["level"]
        e = level_terms.setdefault(
            lvl,
            {"level": lvl, "n_terms": 0, "n_genes": 0, "row_count": 0},
        )
        e["n_terms"] += 1
        e["row_count"] += t_entry["count"]
    # n_genes per level from per_gene.levels_hit
    for r in per_gene:
        for lvl in r["levels_hit"]:
            # Only count levels that have surviving terms in per_term -- a gene
            # that hits a level whose terms were size-filtered out shouldn't
            # contribute to by_level for that level.
            if lvl in level_terms:
                level_terms[lvl]["n_genes"] += 1  # count once per gene per level
    by_level = sorted(level_terms.values(), key=lambda e: e["level"])

    # top_terms: top 5 by rows summed across organisms desc, tie term_id asc
    top_terms_sorted = sorted(
        terms.values(), key=lambda e: (-e["count"], e["term_id"])
    )[:5]
    top_terms = [
        {"term_id": e["term_id"], "term_name": e["term_name"],
         "count": e["count"], "organism_count": e["organism_count"],
         "is_informative": e["is_informative"]}
        for e in top_terms_sorted
    ]

    # Distributions: genes per (term, organism) gene set
    genes_per_term_vals = [r["n_genes"] for r in per_term]
    terms_per_gene_vals = [r["n_terms"] for r in per_gene]

    def _stats(vals):
        if not vals:
            return 0, 0.0, 0
        return min(vals), float(statistics.median(vals)), max(vals)

    g_min, g_med, g_max = _stats(genes_per_term_vals)
    t_min, t_med, t_max = _stats(terms_per_gene_vals)

    # filtered_out: ok term_ids with no surviving bucket in any organism
    filtered_out: list[str] = []
    if effective_term_ids:
        filtered_out = [
            tid for tid in effective_term_ids if tid not in terms
        ]

    # by_organism: organisms with >= 1 row
    org_entries: dict[str, dict] = {}
    for r in per_term:
        e = org_entries.setdefault(
            r["organism_name"],
            {"organism_name": r["organism_name"], "gene_count": 0,
             "term_count": 0, "row_count": 0},
        )
        e["term_count"] += 1
        e["row_count"] += r["n_genes"]
    for r in per_gene:
        e = org_entries.get(r.get("organism_name"))
        if e is not None:
            e["gene_count"] += 1
    by_organism = sorted(
        org_entries.values(),
        key=lambda e: (-e["gene_count"], e["organism_name"] or ""),
    )

    # organisms_without_genes: organisms in scope with no row
    if scope_empty:
        in_scope: list[str] = []
    elif scope is None:
        in_scope = _gbo_organisms_with_genes(conn)
    elif single_scope:
        in_scope = [scope]
    else:
        in_scope = list(scope)
    organisms_without_genes = sorted(
        o for o in set(in_scope) if o not in org_entries)

    envelope = {
        "ontology": ontology,
        "organism_name": organism_name,
        "total_matching": total_matching,
        "total_genes": total_genes,
        "total_terms": total_terms,
        "total_categories": total_categories,
        "genes_per_term_min": g_min,
        "genes_per_term_median": g_med,
        "genes_per_term_max": g_max,
        "terms_per_gene_min": t_min,
        "terms_per_gene_median": t_med,
        "terms_per_gene_max": t_max,
        "by_category": by_category,
        "by_level": by_level,
        "top_terms": top_terms,
        "by_organism": by_organism,
        "organisms_without_genes": organisms_without_genes,
        "not_found_organisms": not_found_organisms,
        "n_best_effort_terms": n_best_effort_terms,
        "not_found": not_found,
        "wrong_ontology": wrong_ontology,
        "wrong_level": wrong_level,
        "filtered_out": filtered_out,
        "size_filtered_terms": size_filtered_terms,
        "size_filtered_genes": size_filtered_genes,
        "resolved_aliases": resolved_aliases,
        "offset": offset,
        "trust_axes": {ontology: ontology_trust_axes(ontology)},
        "filters_applied": dict(trust_filters),
        "skipped_ontologies": [],
    }
    # --- Query C: full-match trust rollups (aggregate-only) ---
    # The `by_*` rollups and the row-conditional warnings describe the whole
    # match, not the page the caller happens to be reading, and they must be
    # there in summary mode too. The detail query below already IS the full
    # match when it is unpaginated; on a paged or summary call the rollups
    # come from Cypher count() aggregations — never a second row scan.
    # With size bounds active the rollups read only the surviving buckets.
    aggregate_done = False
    scored = _any_scored([ontology])
    if ontology_row_columns(ontology, verbose=False, force_trust_axes=True) and (
        per_term and not (limit is None and offset == 0)
    ):
        agg_cypher, agg_params = build_genes_by_ontology_trust_rollups(
            min_gene_set_size=eff_min, max_gene_set_size=eff_max,
            buckets=(
                [{"organism_name": r["organism_name"],
                  "term_id": r["term_id"]} for r in per_term]
                if bounds_active else None
            ),
            **scope_kwargs,
        )
        agg_rows = conn.execute_query(agg_cypher, **agg_params)
        agg_row = agg_rows[0] if agg_rows else None
        rollups = _trust_rollups_from_aggregate(agg_row)
        if not scored and not (agg_row or {}).get("evidence_score_stats"):
            rollups["evidence_score_stats"] = None
        envelope.update(rollups)
        envelope["warnings"] = trust_warnings + _trust_aggregate_warnings(
            rollups, [ontology], trust_filters, total_matching,
        ) + size_warnings
        aggregate_done = True
    else:
        envelope.update(_trust_rollups([]))
        if not scored:
            envelope["evidence_score_stats"] = None
        envelope["warnings"] = trust_warnings + _trust_row_warnings(
            [], [ontology], trust_filters,
        ) + size_warnings
    if min_evidence_score is not None:
        envelope["evidence_score_signals"] = _evidence_score_signals(
            conn, [ontology],
        )

    # --- Query D: detail rows (skipped when summary=True) ---
    if limit == 0:
        envelope["returned"] = 0
        envelope["truncated"] = total_matching > 0
        envelope["results"] = []
        return envelope

    # Page planner: each detail query reads only the buckets overlapping
    # its row window, plus an inner offset into the first of them. A full
    # fetch (limit=None) runs in chunks of at most _GBO_DETAIL_CHUNK_ROWS.
    if limit is None:
        pages = _gbo_full_fetch_chunks(per_term, offset)
    else:
        page, inner_offset = _gbo_page_buckets(per_term, offset, limit)
        pages = [(page, inner_offset)] if page else []

    results: list[dict] = []
    for page, inner_offset in pages:
        det_cypher, det_params = build_genes_by_ontology_detail(
            ontology=ontology,
            buckets=[{"organism_name": b["organism_name"],
                      "term_id": b["term_id"]} for b in page],
            level=level,
            verbose=verbose, limit=limit, offset=inner_offset,
            informative_only=informative_only,
            include_weak_tcdb_hits=include_weak_tcdb_hits,
            **trust_filters,
        )
        results.extend(conn.execute_query(det_cypher, **det_params))

    # Rollups and warnings read the raw rows: the compact strip below hides
    # the verbose axes from the caller, but the distribution still belongs
    # in the envelope. When the aggregate was skipped these rows ARE the
    # full match.
    if not aggregate_done:
        envelope.update(_trust_rollups(results))
        if not scored:
            envelope["evidence_score_stats"] = None
        envelope["warnings"] = trust_warnings + _trust_row_warnings(
            results, [ontology], trust_filters,
        ) + size_warnings

    # Strip sparse level_is_best_effort=False from rows (verbose only)
    if verbose:
        for r in results:
            if r.get("level_is_best_effort") is False:
                r.pop("level_is_best_effort", None)

    # Strip sparse tree/tree_code for non-BRITE results
    for r in results:
        if r.get("tree") is None:
            r.pop("tree", None)
            r.pop("tree_code", None)

    # Strip-non-applicable: drop the columns this ontology does not own.
    _strip_unowned_columns(results, ontology, verbose)

    envelope["returned"] = len(results)
    envelope["truncated"] = total_matching > offset + len(results)
    envelope["results"] = results
    return envelope


@listify_bare_str
def gene_ontology_terms(
    locus_tags: list[str],
    organism: str | None = None,
    ontology: str | list[str] | None = None,
    mode: str = "leaf",
    level: int | None = None,
    tree: str | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    informative_only: bool = False,
    sources: list[str] | None = None,
    evidence: list[str] | None = None,
    max_tier: int | None = None,
    min_evidence_score: float | None = None,
    call_class: list[str] | None = None,
    tcdb_call: list[str] | None = None,
    interpro_type: str | None = None,
    include_weak_tcdb_hits: bool = False,
    module_type: str | None = None,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Get ontology annotations for genes. One row per gene × term.

    ``organism`` is optional. Omitted, the call is not scoped to an
    organism: a batch may mix genes from several organisms, and each gene
    answers for itself. Given, every known locus_tag must belong to it, and
    a tag from another organism raises ValueError naming the tag and its
    organism (omit ``organism`` to query across organisms). Unknown tags go
    to ``not_found`` either way. Envelope ``by_organism`` (list of
    ``{organism_name, gene_count}``, gene_count desc then name) counts the
    genes with at least one row per organism; ``[]`` when nothing matched.

    ``ontology`` takes one key, a list of keys, or None for every registered
    ontology. With several ontologies in play a trust filter that all of
    them carry is applied everywhere; one only some of them carry is applied
    to the carriers and the rest are reported in ``skipped_ontologies``; one
    none of them carries raises. A facet applies to its owner alone and
    raises when that owner is absent from the list. The facets are ``tree``
    (BRITE), ``interpro_type`` (InterPro) and ``module_type`` (kegg_module:
    ``'pathway'`` or ``'signature'``; None keeps both).

    TCDB rows read gated edges only (``tcdb_gate`` ``direct`` /
    ``annotated``). Leaf mode drops a target that is an ancestor of another
    gated target of the same gene, so per gene the leaf row count equals
    ``Gene.tcdb_assignment_count``; rollup mode returns distinct (gene,
    ancestor) pairs. One row per (gene, term): compact ``tcdb_call`` /
    ``tcdb_gate`` come from one representative edge (best hit, then tier,
    then eggNOG, then identity), and ``tcdb_calls`` lists every call kind
    on the gene's edges along the term's lineage. ``diamond_best_hit`` and
    ``diamond_tier`` come from one DIAMOND run, so only eggNOG plus a
    DIAMOND kind is independent agreement. ``tcdb_call`` filters on the
    call kind (TCDB only, same scoping as ``call_class``).
    ``min_evidence_score`` raises on TCDB (no composite score).

    ``include_weak_tcdb_hits`` (default False) also returns the edges the KG
    stamps ``tcdb_gate='below_gate'`` (weak DIAMOND hits: tier-3 calls,
    near-tie best hits, best hits under 40% identity), one row each, tagged
    ``tcdb_gate='below_gate'``. Default rows are unchanged; in leaf mode a
    weak edge on an ancestor of a returned row is skipped. On the added
    rows ``tcdb_calls`` counts weak calls too. TCDB only: passing True for
    any other ontology changes nothing.

    Returns dict with keys: total_matching, total_genes, total_terms,
    by_ontology, by_term, by_organism, terms_per_gene_min, terms_per_gene_max,
    terms_per_gene_median, returned, truncated, not_found, no_terms,
    results, plus trust_axes, by_evidence, by_tier, by_sources,
    by_call_class, by_tcdb_call (always present; empty unless TCDB is queried),
    evidence_score_stats (None when TCDB is the only ontology queried — it
    has no composite score), filters_applied, skipped_ontologies and
    warnings.
    Per result: locus_tag, term_id, term_name, level.
    Verbose adds: organism_name.
    All-ontology queries add: ontology_type.
    BRITE results include sparse tree/tree_code fields; kegg_module results
    include module_type.

    Raises ValueError if locus_tags is empty or None (checked first), if an
    ontology name is unknown, if an ontology cannot carry a filter you set,
    if ``organism`` matches no organism or several, or if a locus_tag
    belongs to an organism other than ``organism``.
    """
    if not locus_tags:
        raise ValueError("locus_tags must not be empty.")
    ontology_arg = ontology
    requested = _normalize_ontology_arg(ontology)
    single_ontology = isinstance(ontology_arg, str)
    if mode not in ("leaf", "rollup"):
        raise ValueError(f"mode must be 'leaf' or 'rollup', got '{mode}'")
    if mode == "rollup" and level is None:
        raise ValueError(_rollup_level_required_message(
            requested[0] if single_ontology else None, _default_conn(conn)))
    if summary:
        limit = 0

    trust_filters = _active_trust_filters(
        sources=sources, evidence=evidence, max_tier=max_tier,
        min_evidence_score=min_evidence_score, call_class=call_class,
        tcdb_call=tcdb_call, interpro_type=interpro_type, tree=tree,
        module_type=module_type,
    )
    requested_all = requested if requested is not None else sorted(ONTOLOGY_CONFIG)
    if single_ontology:
        _validate_trust_filters(requested_all[0], trust_filters)
        targets = list(requested_all)
        skipped_ontologies: list[dict] = []
        trust_warnings: list[str] = []
        per_ontology_filters = {requested_all[0]: dict(trust_filters)}
    else:
        (targets, skipped_ontologies, trust_warnings,
         per_ontology_filters) = _resolve_multi_ontology(
            requested_all, trust_filters,
        )

    conn = _default_conn(conn)

    for ont in targets:
        trust_warnings += _validate_categorical_values(
            conn, ont, per_ontology_filters.get(ont, {}),
        )

    # Resolve organism (optional). Given: every known tag must belong to it.
    # Omitted: builders run unscoped ($org = None); the tag list bounds them.
    organism_name: str | None = None
    if organism:
        organism_name = _validate_locus_tags_in_organism(
            organism, locus_tags, conn,
            hint="Omit organism to query across organisms.",
        )

    # Step 1: gene existence check
    exist_cypher, exist_params = build_gene_existence_check(locus_tags=locus_tags)
    exist_rows = conn.execute_query(exist_cypher, **exist_params)
    not_found = [r["lt"] for r in exist_rows if not r["found"]]
    found_tags = [r["lt"] for r in exist_rows if r["found"]]
    organism_of_tag = {
        r["lt"]: r.get("organism_name") or organism_name
        for r in exist_rows if r["found"]
    }

    # Determine which ontologies to query (skipped ones already dropped)
    ontologies = list(targets)

    # Step 2: summary queries — chunked to avoid 1.4 GiB Neo4j transaction cap
    by_ontology: list[dict] = []
    all_by_term: list[dict] = []
    gene_term_counts: dict[str, int] = {lt: 0 for lt in found_tags}

    if found_tags:
        for ont in ontologies:
            merged_gene_count = 0
            merged_term_count = 0
            merged_by_term: dict[str, dict] = {}
            for chunk in _chunk_locus_tags(found_tags):
                sum_cypher, sum_params = build_gene_ontology_terms_summary(
                    locus_tags=chunk, ontology=ont,
                    organism_name=organism_name,
                    mode=mode, level=level,
                    informative_only=informative_only,
                    include_weak_tcdb_hits=include_weak_tcdb_hits,
                    **per_ontology_filters.get(ont, {}),
                )
                rows = conn.execute_query(sum_cypher, **sum_params)
                if not rows or rows[0]["gene_count"] == 0:
                    continue
                row = rows[0]
                merged_gene_count += row["gene_count"]
                merged_term_count += row["term_count"]
                for bt in row["by_term"]:
                    key = bt["term_id"]
                    if key not in merged_by_term:
                        entry: dict = {
                            "term_id": key, "term_name": bt["term_name"],
                            "level": bt.get("level"),
                            "count": 0,
                        }
                        # Include sparse BRITE fields
                        if bt.get("tree") is not None:
                            entry["tree"] = bt["tree"]
                        if bt.get("tree_code") is not None:
                            entry["tree_code"] = bt["tree_code"]
                        merged_by_term[key] = entry
                    merged_by_term[key]["count"] += bt["count"]
                for gtc in row["gene_term_counts"]:
                    gene_term_counts[gtc["locus_tag"]] = (
                        gene_term_counts.get(gtc["locus_tag"], 0)
                        + gtc["term_count"]
                    )
            if merged_gene_count == 0:
                continue
            by_ontology.append({
                "ontology_type": ont,
                "term_count": merged_term_count,
                "gene_count": merged_gene_count,
            })
            for bt in merged_by_term.values():
                all_by_term.append({**bt, "ontology_type": ont})

    total_matching = sum(o["term_count"] for o in by_ontology)

    # Step 3: detail queries — skip when limit=0 (summary only)
    # Rollups read the pre-strip rows so the envelope carries the trust
    # distribution even in compact mode.
    raw_trust_rows: list[dict] = []
    if limit == 0:
        results: list[dict] = []
    else:
        all_detail_rows: list[dict] = []
        if found_tags:
            for ont in ontologies:
                for chunk in _chunk_locus_tags(found_tags):
                    det_cypher, det_params = build_gene_ontology_terms(
                        locus_tags=chunk, ontology=ont,
                        organism_name=organism_name,
                        mode=mode, level=level,
                        verbose=verbose, limit=None,
                        informative_only=informative_only,
                        include_weak_tcdb_hits=include_weak_tcdb_hits,
                        **per_ontology_filters.get(ont, {}),
                    )
                    rows = conn.execute_query(det_cypher, **det_params)
                    # Strip sparse tree/tree_code when None
                    for r in rows:
                        if r.get("tree") is None:
                            r.pop("tree", None)
                        if r.get("tree_code") is None:
                            r.pop("tree_code", None)
                    raw_trust_rows.extend({**r} for r in rows)
                    # Strip-non-applicable, keyed on the chunk's ontology.
                    _strip_unowned_columns(rows, ont, verbose)
                    if not single_ontology:
                        for r in rows:
                            r["ontology_type"] = ont
                    all_detail_rows.extend(rows)

        all_detail_rows.sort(key=lambda r: (r["locus_tag"], r["term_id"]))
        # Apply offset then limit on the merged result set
        sliced = all_detail_rows[offset:]
        if limit is not None:
            results = sliced[:limit]
        else:
            results = sliced

    # Sort breakdowns
    by_ontology.sort(key=lambda x: x["term_count"], reverse=True)
    all_by_term.sort(key=lambda x: x["count"], reverse=True)

    # Compute totals
    no_terms = [lt for lt in found_tags if gene_term_counts.get(lt, 0) == 0]
    genes_with_terms = [lt for lt in found_tags
                        if gene_term_counts.get(lt, 0) > 0]
    total_genes = len(genes_with_terms)
    total_terms = len({bt["term_id"] for bt in all_by_term})
    genes_per_organism: dict[str, int] = {}
    for lt in genes_with_terms:
        org = organism_of_tag.get(lt)
        if org:
            genes_per_organism[org] = genes_per_organism.get(org, 0) + 1
    by_organism = [
        {"organism_name": org, "gene_count": n}
        for org, n in sorted(genes_per_organism.items(),
                             key=lambda kv: (-kv[1], kv[0]))
    ]

    # Per-gene distribution (only genes with terms)
    counts = [gene_term_counts[lt] for lt in genes_with_terms]
    if counts:
        terms_per_gene_min = min(counts)
        terms_per_gene_max = max(counts)
        terms_per_gene_median = statistics.median(counts)
    else:
        terms_per_gene_min = 0
        terms_per_gene_max = 0
        terms_per_gene_median = 0.0

    envelope = {
        "total_matching": total_matching,
        "total_genes": total_genes,
        "total_terms": total_terms,
        "by_ontology": by_ontology,
        "by_term": all_by_term,
        "by_organism": by_organism,
        "terms_per_gene_min": terms_per_gene_min,
        "terms_per_gene_max": terms_per_gene_max,
        "terms_per_gene_median": terms_per_gene_median,
        "returned": len(results),
        "offset": offset,
        "truncated": total_matching > offset + len(results),
        "not_found": not_found,
        "no_terms": no_terms,
        "results": results,
        "trust_axes": {o: ontology_trust_axes(o) for o in targets},
        "filters_applied": dict(trust_filters),
        "skipped_ontologies": skipped_ontologies,
    }
    envelope.update(_trust_rollups(raw_trust_rows))
    if not _any_scored(targets):
        envelope["evidence_score_stats"] = None
    if min_evidence_score is not None:
        envelope["evidence_score_signals"] = _evidence_score_signals(
            conn, targets,
        )
    envelope["warnings"] = (
        trust_warnings
        + _trust_row_warnings(raw_trust_rows, targets, trust_filters)
        + _case_mismatch_warnings(conn, not_found)
    )
    return envelope


# ---------------------------------------------------------------------------
# KEGG module completeness (organism-level, Organism_has_kegg_module edges)
# ---------------------------------------------------------------------------

_KMC_BANDS: tuple[str, ...] = (
    "complete", "one_step_missing", "two_steps_missing", "partial",
)
_KMC_TOP_N = 20
_KMC_BARE_MODULE_RE = re.compile(r"^M\d{5}$", re.I)
_KMC_STATUS_HINT = "list_filter_values(filter_type='kegg_module_status')"
_KMC_MODULE_TYPE_HINT = "list_filter_values(filter_type='module_type')"


def _kmc_normalise_module_id(mid: str) -> str:
    """Bare ``M00531`` -> ``kegg.module:M00531``; anything else unchanged."""
    s = str(mid).strip()
    if _KMC_BARE_MODULE_RE.match(s):
        return f"kegg.module:M{s[1:]}"
    return s


def _kmc_band_counts(counts: dict | None) -> dict:
    counts = counts or {}
    return {b: int(counts.get(b, 0)) for b in _KMC_BANDS}


def _kmc_by_status(rows: list[dict] | None) -> list[dict]:
    counts: dict[str, int] = {}
    for r in rows or []:
        st = r.get("status")
        counts[st] = counts.get(st, 0) + int(r.get("count") or 0)
    out = [{"status": b, "count": counts.pop(b, 0)} for b in _KMC_BANDS]
    out.extend({"status": s, "count": n} for s, n in counts.items()
               if s is not None)
    return out


def _kmc_validate_vocab(
    conn, status: list[str] | None, module_type: str | None,
) -> list[str]:
    """Check `status` / `module_type` against the ControlledVocabulary.

    Raises ValueError listing the allowed set on an unknown value; returns
    the pivot-fallback warnings (if any).
    """
    warns: list[str] = []
    if status is not None:
        if not status:
            raise ValueError(
                "status must not be empty; pass None for every band.")
        read = _read_vocab_values(
            conn, "Organism_has_kegg_module", "status", "edge")
        if read["warning"]:
            warns.append(read["warning"])
        allowed = read["values"] or list(_KMC_BANDS)
        bad = [s for s in status if s not in allowed]
        if bad:
            raise ValueError(
                f"Unknown status value(s) {', '.join(map(repr, bad))}. "
                f"Allowed: {', '.join(map(str, allowed))}. "
                f"See {_KMC_STATUS_HINT}."
            )
    if module_type is not None:
        read = _read_vocab_values(conn, "KeggModule", "module_type", "node")
        if read["warning"]:
            warns.append(read["warning"])
        allowed = read["values"] or ["pathway", "signature"]
        if module_type not in allowed:
            raise ValueError(
                f"Unknown module_type {module_type!r}. Allowed: "
                f"{', '.join(map(str, allowed))}, or None for every type. "
                f"See {_KMC_MODULE_TYPE_HINT}."
            )
    return warns


def _kmc_empty_envelope(
    *, offset: int, organism_name: str | None, organisms_in_scope: int,
    not_found_modules: list[str], not_matched_modules: list[str],
    not_found_organisms: list[str], warnings: list[str],
) -> dict:
    return {
        "total_entries": 0,
        "total_matching": 0,
        "returned": 0,
        "truncated": False,
        "offset": offset,
        "organism_name": organism_name,
        "organisms_in_scope": organisms_in_scope,
        "modules_in_scope": 0,
        "by_status": _kmc_by_status([]),
        "no_edge_count": 0,
        "by_class": [],
        "top_organisms": [],
        "top_modules": [],
        "not_found_modules": not_found_modules,
        "not_matched_modules": not_matched_modules,
        "not_found_organisms": not_found_organisms,
        "warnings": warnings,
        "results": [],
    }


@listify_bare_str
def kegg_module_completeness(
    organism: str | list[str] | None = None,
    module_ids: list[str] | None = None,
    status: list[str] | None = None,
    module_type: str | None = "pathway",
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Report how complete each KEGG module is in each organism.

    Completeness is the KEGG Mapper band over the module's steps, from KO
    annotations plus an EC fallback. One row per (organism, module) pair
    with at least one step covered; organisms with no covered step on a
    module have no row and are counted in the envelope (``no_edge``) instead.
    ``complete`` means every step has an annotated gene, not that the route
    is shown to run. No row does not mean no genes: a one-step complex
    module with a single unannotated subunit has no covered step.

    Args:
        organism: ``str`` = exactly one organism (matched by name: exact
            name or synonym first, then whole words, then partial; best tier
            wins; e.g. 'MED4'; a name matching several raises ValueError —
            pass a list); ``list[str]`` = the union of matched organisms
            (unmatched
            entries land in ``not_found_organisms``; an empty list raises);
            None = every organism with genes.
        module_ids: KeggModule ids at any level — a module
            (``kegg.module:M00531``; bare ``M00531`` accepted) or a type /
            class / subclass id, which expands to every module under it.
            Unknown ids land in ``not_found_modules``; ids that exist but
            hold no module of ``module_type`` land in
            ``not_matched_modules`` with a warning. None = every module.
            An empty list raises ValueError.
        status: Keep only these bands (``complete``, ``one_step_missing``,
            ``two_steps_missing``, ``partial``). Filters rows and the
            status counts, never the ``no_edge`` counts. An unknown value
            raises ValueError listing the allowed set.
        module_type: 'pathway' (default, routes), 'signature' (marker
            sets) or None for both.
        summary: Envelope only (same as ``limit=0``).
        verbose: Add module_subclass, definition, missing_step_definitions,
            ec_filled_step_indices and ec_genes to each row.
        limit: Max rows returned (None = all).
        offset: Skip this many rows.
        conn: Optional graph connection (defaults to the shared connection).

    Returns dict with keys: total_entries (all organism-module completeness
    edges in the KG), total_matching, returned, truncated, offset,
    organism_name (the organism when exactly one is in scope, else None),
    organisms_in_scope, modules_in_scope, by_status [{status, count}] (all
    four bands, band order), no_edge_count ((organism, module) pairs in
    scope with no covered step; independent of ``status``), by_class
    [{class_id, class_name, module_count, complete, one_step_missing,
    two_steps_missing, partial, no_edge}] (every class in scope),
    top_organisms [{organism_name, <bands>, no_edge}] (capped at 20,
    sorted by complete descending), top_modules [{module_id, module_name,
    module_type, <bands>, no_edge, organisms_without_edge}] (capped at 20,
    sorted by complete descending; ``organisms_without_edge`` only when
    modules_in_scope is 3 or fewer), not_found_modules,
    not_matched_modules, not_found_organisms, warnings, results.
    Compare the length of top_organisms / top_modules with
    organisms_in_scope / modules_in_scope; page rows for the whole table.

    Per result (compact): organism_name, module_id, module_name,
    module_type, module_class, status, steps_total, steps_present,
    steps_present_via_ec (steps covered only through EC), missing_step_indices
    (1-based), missing_kos (bare ``K#####`` ids named in the missing steps,
    flattened; prefix ``kegg.orthology:`` to chain into ontology_term_details
    / genes_by_ontology(ontology='kegg'); one KO alone may not complete a
    step that needs a complex). Verbose adds module_subclass, definition,
    missing_step_definitions, ec_filled_step_indices, ec_genes (locus tag
    per EC-filled step; a module id in a slot = a module-reference step
    completed through EC). Rows sort by module_id, then band (complete
    first), then organism_name.

    Routing: missing_kos -> genes_by_function / resolve_gene to look for an
    unannotated candidate; genes_by_ontology(ontology='kegg_module',
    term_ids=[module_id], organism=..., min_gene_set_size=1) for the genes
    behind KO-covered steps; list_organisms for complete_pathway_module_count per organism.
    """
    conn = _default_conn(conn)
    if summary:
        limit = 0

    warnings: list[str] = list(_kmc_validate_vocab(conn, status, module_type))
    status_arg = list(status) if status is not None else None

    # --- organism scope --------------------------------------------------
    scope, not_found_organisms = _gbo_resolve_organism_scope(organism, conn)
    if scope is None:
        universe = _gbo_organisms_with_genes(conn)
        organisms_arg = None
    elif isinstance(scope, str):
        universe = [scope]
        organisms_arg = [scope]
    else:
        universe = list(scope)
        organisms_arg = list(scope)
    universe_set = set(universe)
    organism_name = universe[0] if len(universe) == 1 else None

    # --- module ids --------------------------------------------------------
    not_found_modules: list[str] = []
    not_matched_modules: list[str] = []
    module_ids_arg: list[str] | None = None
    if module_ids is not None:
        if not module_ids:
            raise ValueError(
                "module_ids must not be empty; pass None for every module.")
        original: dict[str, str] = {}
        for mid in module_ids:
            original.setdefault(_kmc_normalise_module_id(mid), mid)
        normalised = list(original)
        r_cypher, r_params = build_kegg_module_completeness_resolve(
            module_ids=normalised, module_type=module_type,
        )
        status_by_id = {
            r["module_id"]: r for r in conn.execute_query(r_cypher, **r_params)
        }
        matched: list[str] = []
        for mid in normalised:
            r = status_by_id.get(mid) or {}
            if not r.get("found"):
                not_found_modules.append(original[mid])
            elif not r.get("matched"):
                not_matched_modules.append(original[mid])
            else:
                matched.append(mid)
        if not_matched_modules:
            if module_type == "pathway":
                fix = "module_type='signature' or module_type=None"
            elif module_type == "signature":
                fix = "module_type='pathway' or module_type=None"
            else:
                fix = "module_type=None"
            warnings.append(
                f"module_ids {', '.join(not_matched_modules)}: no "
                f"{module_type} module at or under these ids, skipped; "
                f"pass {fix} to include them."
            )
        module_ids_arg = matched

    def _empty(organisms_in_scope: int) -> dict:
        env = _kmc_empty_envelope(
            offset=offset, organism_name=organism_name,
            organisms_in_scope=organisms_in_scope,
            not_found_modules=not_found_modules,
            not_matched_modules=not_matched_modules,
            not_found_organisms=not_found_organisms, warnings=warnings,
        )
        # total_entries is KG-wide: an empty scope (organisms=[]) still
        # returns the full edge count from the summary query.
        t_cypher, t_params = build_kegg_module_completeness_summary(
            organisms=[], module_ids=None, module_type=module_type,
            status=None,
        )
        t_rows = conn.execute_query(t_cypher, **t_params) or []
        if t_rows:
            env["total_entries"] = t_rows[0].get("total_entries") or 0
        return env

    if not universe or (module_ids_arg is not None and not module_ids_arg):
        return _empty(len(universe))

    # --- scope (status-independent absence) -------------------------------
    s_cypher, s_params = build_kegg_module_completeness_scope(
        organisms=organisms_arg, module_ids=module_ids_arg,
        module_type=module_type,
    )
    scope_rows = conn.execute_query(s_cypher, **s_params) or []
    if not scope_rows:
        return _empty(len(universe))
    n_orgs = len(universe)
    n_mods = len(scope_rows)
    with_edge: dict[str, set[str]] = {
        r["module_id"]: set(r.get("organisms_with_edge") or []) & universe_set
        for r in scope_rows
    }
    modules_with_edge_by_org: dict[str, int] = {o: 0 for o in universe}
    for orgs in with_edge.values():
        for o in orgs:
            modules_with_edge_by_org[o] += 1
    no_edge_count = n_orgs * n_mods - sum(len(v) for v in with_edge.values())

    # --- summary (status-filtered rollups) --------------------------------
    sm_cypher, sm_params = build_kegg_module_completeness_summary(
        organisms=organisms_arg, module_ids=module_ids_arg,
        module_type=module_type, status=status_arg,
    )
    sm_rows = conn.execute_query(sm_cypher, **sm_params) or []
    sm = sm_rows[0] if sm_rows else {}
    total_entries = int(sm.get("total_entries") or 0)
    total_matching = int(sm.get("total_matching") or 0)

    org_counts: dict[str, dict[str, int]] = {}
    for r in sm.get("by_organism_status") or []:
        d = org_counts.setdefault(r["organism_name"], {})
        d[r["status"]] = d.get(r["status"], 0) + int(r.get("count") or 0)
    mod_counts: dict[str, dict[str, int]] = {}
    for r in sm.get("by_module_status") or []:
        d = mod_counts.setdefault(r["module_id"], {})
        d[r["status"]] = d.get(r["status"], 0) + int(r.get("count") or 0)
    cls_counts: dict[str, dict[str, int]] = {}
    for r in sm.get("by_class_status") or []:
        d = cls_counts.setdefault(r["class_id"], {})
        d[r["status"]] = d.get(r["status"], 0) + int(r.get("count") or 0)

    # by_class: every class with a module in scope.
    classes: dict[str, dict] = {}
    for r in scope_rows:
        c = classes.setdefault(r["class_id"], {
            "class_id": r["class_id"], "class_name": r.get("class_name"),
            "module_count": 0, "no_edge": 0,
        })
        c["module_count"] += 1
        c["no_edge"] += n_orgs - len(with_edge[r["module_id"]])
    by_class = []
    for cid in sorted(classes):
        c = classes[cid]
        by_class.append({
            "class_id": cid, "class_name": c["class_name"],
            "module_count": c["module_count"],
            **_kmc_band_counts(cls_counts.get(cid)),
            "no_edge": c["no_edge"],
        })

    top_organisms = [
        {"organism_name": o, **_kmc_band_counts(org_counts.get(o)),
         "no_edge": n_mods - modules_with_edge_by_org[o]}
        for o in universe
    ]
    top_organisms.sort(key=lambda e: (-e["complete"], e["organism_name"]))
    top_organisms = top_organisms[:_KMC_TOP_N]

    name_absent = n_mods <= 3
    top_modules = []
    for r in scope_rows:
        mid = r["module_id"]
        entry = {
            "module_id": mid, "module_name": r.get("module_name"),
            "module_type": r.get("module_type"),
            **_kmc_band_counts(mod_counts.get(mid)),
            "no_edge": n_orgs - len(with_edge[mid]),
        }
        if name_absent:
            entry["organisms_without_edge"] = sorted(
                universe_set - with_edge[mid])
        top_modules.append(entry)
    top_modules.sort(key=lambda e: (-e["complete"], e["module_id"]))
    top_modules = top_modules[:_KMC_TOP_N]

    # --- detail ------------------------------------------------------------
    results: list[dict] = []
    if limit != 0:
        d_cypher, d_params = build_kegg_module_completeness(
            organisms=organisms_arg, module_ids=module_ids_arg,
            module_type=module_type, status=status_arg, verbose=verbose,
            limit=limit, offset=offset,
        )
        results = list(conn.execute_query(d_cypher, **d_params) or [])

    return {
        "total_entries": total_entries,
        "total_matching": total_matching,
        "returned": len(results),
        "truncated": total_matching > offset + len(results),
        "offset": offset,
        "organism_name": organism_name,
        "organisms_in_scope": n_orgs,
        "modules_in_scope": n_mods,
        "by_status": _kmc_by_status(sm.get("by_status")),
        "no_edge_count": no_edge_count,
        "by_class": by_class,
        "top_organisms": top_organisms,
        "top_modules": top_modules,
        "not_found_modules": not_found_modules,
        "not_matched_modules": not_matched_modules,
        "not_found_organisms": not_found_organisms,
        "warnings": warnings,
        "results": results,
    }


def run_cypher(
    query: str,
    limit: int | None = None,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Execute a raw Cypher query (read-only).

    Write operations are blocked via keyword detection.
    Syntax is validated via CyVer before execution; schema and property
    warnings are included in the returned dict.

    Returns dict with keys: returned, truncated, warnings, results.

    Raises ValueError if the query contains write keywords or has a syntax error.

    Note: SyntaxValidator returns False for parameterized queries ($param) due to
    a ParameterNotProvided notification — not a real syntax error. run_cypher users
    should write literal values, so this is not an issue in practice.
    """
    if not query or not query.strip():
        raise ValueError("query must not be empty.")
    conn = _default_conn(conn)

    # 1. Write blocking
    if _WRITE_KEYWORDS.search(query):
        raise ValueError("Write operations are not allowed. This interface is read-only.")

    # 2. Syntax validation (hard block)
    valid, meta = SyntaxValidator(conn.driver).validate(query)
    if not valid:
        msg = meta[0]["description"] if meta else "Syntax error"
        raise ValueError(f"Syntax error: {msg}")

    # 3–4. Schema + property warnings (soft); deduplicate preserving order
    raw_warnings: list[str] = []
    _, schema_meta = SchemaValidator(conn.driver).validate(query)
    raw_warnings.extend(m["description"] for m in schema_meta)
    _, prop_meta = PropertiesValidator(conn.driver).validate(query)
    raw_warnings.extend(m["description"] for m in prop_meta)
    warnings = list(dict.fromkeys(raw_warnings))

    # 5. Limit injection + semicolon strip (only when limit provided)
    if limit is not None and not re.search(r"\bLIMIT\b", query, re.IGNORECASE):
        query = query.rstrip().rstrip(";")
        query += f"\nLIMIT {limit}"

    # 6. Execute
    results = conn.execute_query(query)
    return {
        "returned": len(results),
        "truncated": len(results) == limit if limit is not None else False,
        "warnings": warnings,
        "results": results,
    }


# ---------------------------------------------------------------------------
# Expression: differential_expression_by_gene
# ---------------------------------------------------------------------------

# What a gene missing from a DE table means, keyed on (table_scope,
# omics_type). Any other pair (unknown scope, null scope) reads 'unknown'.
_ABSENT_GENE_MEANS: dict[tuple[str, str], str] = {
    **{("all_detected_genes", o): m for o, m in (
        ("RNASEQ", "not_detected"), ("MICROARRAY", "not_on_array"),
        ("PROTEOMICS", "not_detected"), ("EXOPROTEOMICS", "not_detected"))},
    **{(s, o): m
       for s in ("significant_only", "significant_any_timepoint")
       for o, m in (
           ("RNASEQ", "not_significant"),
           ("MICROARRAY", "not_significant_or_not_on_array"),
           ("PROTEOMICS", "not_significant_or_not_detected"),
           ("EXOPROTEOMICS", "not_significant_or_not_detected"))},
    **{("filtered_subset", o): "outside_published_subset"
       for o in ("RNASEQ", "MICROARRAY", "PROTEOMICS", "EXOPROTEOMICS")},
}

_CAVEAT_WARNING_MAX = 10


def _format_caveat_warning(
    caveated: list[tuple[str, list[str]]],
    pointer: str = ("list_filter_values(filter_type='data_caveats') "
                    "or de_table_qc"),
) -> str | None:
    """One warning naming the caveated experiments, or None when there are
    none. `caveated` is [(experiment_id, data_caveats)]; entries with an
    empty caveat list are ignored, ids are listed in sorted order.
    `pointer` is where the warning sends the reader for the meanings."""
    entries = sorted(
        {eid: list(cv) for eid, cv in caveated if eid and cv}.items())
    if not entries:
        return None
    shown = "; ".join(
        f"{eid} ({', '.join(cv)})" for eid, cv in entries[:_CAVEAT_WARNING_MAX])
    more = len(entries) - _CAVEAT_WARNING_MAX
    if more > 0:
        shown += f"; … and {more} more"
    return (
        f"{len(entries)} experiment(s) in these results carry data caveats: "
        f"{shown} — see {pointer}."
    )


# fold_change_provenance values that change what a stored value means
# relative to the paper (warned); computed_by_kg only changes how it was
# derived, so it is described but never warned. Same set the caveat query
# matches on.
_WARNED_FOLD_CHANGE_PROVENANCE = tuple(WARNED_FOLD_CHANGE_PROVENANCE)


def _format_provenance_warning(
    entries: list[tuple[str, list[str]]],
    pointer: str = ("list_filter_values(filter_type='fold_change_provenance') "
                    "or de_table_qc"),
) -> str | None:
    """One warning naming the experiments whose values the KG changed from
    the paper, or None when none does. `entries` is
    [(experiment_id, fold_change_provenance)]; only the warned values
    (adjusted_p_value_is_significance_mark,
    significance_rule_differs_from_paper, sign_reversed_by_kg) are listed,
    in stored order; computed_by_kg alone never warns. Ids are sorted and
    capped like the data-caveat warning. `pointer` is where the warning
    sends the reader for the meanings."""
    warned: dict[str, list[str]] = {}
    for eid, values in entries:
        hits = [v for v in (values or [])
                if v in _WARNED_FOLD_CHANGE_PROVENANCE]
        if eid and hits:
            warned[eid] = hits
    if not warned:
        return None
    ordered = sorted(warned.items())
    shown = "; ".join(
        f"{eid} ({', '.join(vs)})" for eid, vs in ordered[:_CAVEAT_WARNING_MAX])
    more = len(ordered) - _CAVEAT_WARNING_MAX
    if more > 0:
        shown += f"; … and {more} more"
    return (
        f"{len(ordered)} experiment(s) in these results carry values the KG "
        f"changed from the paper: {shown} — see {pointer}."
    )


def _experiment_caveat_rows(conn, experiment_ids: list[str] | None) -> list[dict]:
    """Rows of build_experiment_caveats for `experiment_ids` (experiments
    with a data caveat or a warned fold_change_provenance value). No query
    when `experiment_ids` is empty."""
    ids = sorted({e for e in (experiment_ids or []) if e})
    if not ids:
        return []
    cypher, params = build_experiment_caveats(experiment_ids=ids)
    return conn.execute_query(cypher, **params) or []


def _caveat_warning(conn, experiment_ids: list[str] | None) -> str | None:
    """The data-caveat warning for the experiments that contributed rows or
    tests to a result, or None when none of them carries a caveat. No query
    when `experiment_ids` is empty."""
    rows = _experiment_caveat_rows(conn, experiment_ids)
    return _format_caveat_warning(
        [(r.get("experiment_id"), r.get("data_caveats") or []) for r in rows])


def _caveat_warnings(conn, experiment_ids: list[str] | None) -> list[str]:
    """The data-caveat warning and the provenance warning (each only when it
    applies) for the experiments that contributed rows or tests to a
    result, from one query. [] when `experiment_ids` is empty."""
    rows = _experiment_caveat_rows(conn, experiment_ids)
    out = [
        _format_caveat_warning(
            [(r.get("experiment_id"), r.get("data_caveats") or [])
             for r in rows]),
        _format_provenance_warning(
            [(r.get("experiment_id"), r.get("fold_change_provenance") or [])
             for r in rows]),
    ]
    return [w for w in out if w]


def _append_caveat_warning(warnings: list[str], warning: str | None) -> list[str]:
    if warning:
        warnings.append(warning)
    return warnings


_EXPRESSION_STATUS_KEYS = ("significant_up", "significant_down", "not_significant")
_VALID_DIRECTIONS_BY_GENE = {"up", "down", "both"}
_VALID_DIRECTIONS_BY_ORTHOLOG = {"up", "down", "both"}

# Per-experiment fields kept when verbose=False. Dropped fields
# (experiment_name, background_factors, coculture_partner,
# table_scope_detail, timepoints) are restored only with verbose=True.
_DE_EXPERIMENT_COMPACT_KEYS = (
    "experiment_id", "treatment_type", "table_scope",
    "is_time_course", "matching_genes", "rows_by_status", "omics_type",
    "control_timing", "design_notes", "data_caveats", "fold_change_provenance",
    "rows_by_significance_mark",
)


def _apoc_freq_to_mark_dict(freq_list: list[dict] | None) -> dict[str, int]:
    """apoc.coll.frequencies of significance marks [{item: int, count}] ->
    {"0": n, "1": n, ...} (string keys, ascending mark); {} when empty."""
    pairs = sorted(
        (int(f["item"]), f["count"]) for f in (freq_list or [])
        if f.get("item") is not None)
    return {str(mark): count for mark, count in pairs}


def _apoc_freq_to_dict(freq_list: list[dict]) -> dict[str, int]:
    """Convert apoc.coll.frequencies [{item, count}] to {item: count} dict.

    Fills missing expression_status keys with 0.
    """
    d = {f["item"]: f["count"] for f in freq_list}
    for key in _EXPRESSION_STATUS_KEYS:
        d.setdefault(key, 0)
    return d


def _apoc_freq_to_treatment_dict(freq_list: list[dict]) -> dict[str, int]:
    """Convert apoc.coll.frequencies [{item, count}] to {item: count} dict.

    For treatment_type — no default keys needed.
    """
    return {f["item"]: f["count"] for f in freq_list}


def _validate_organism_inputs(
    organism: str | None,
    locus_tags: list[str] | None,
    experiment_ids: list[str] | None,
    conn: "GraphConnection",
) -> str:
    """Pre-validate that all inputs refer to a single organism.

    Returns the resolved organism_name string.
    Raises ValueError on validation failure.
    """
    resolved: dict[str, list[str]] = {}

    if organism:
        row = _resolve_organism_row(conn, organism)
        orgs = list(row.get("organisms") or [])
        if len(orgs) == 0 and row.get("geneless_matches"):
            raise ValueError(
                f"'{organism}' is in the KG as a taxon without genes (a "
                "coculture partner or treatment taxon); it cannot be the "
                "organism here. Use list_organisms to see organisms with "
                "genes."
            )
        if len(orgs) == 0:
            raise ValueError(
                f"no organism matching '{organism}' found. "
                "Use list_organisms to see valid organism names."
            )
        if len(orgs) > 1:
            names = ", ".join(sorted(orgs))
            raise ValueError(
                f"organism '{organism}' matches multiple organisms: {names}"
                " — be more specific"
            )
        resolved["organism"] = orgs

    if locus_tags:
        cypher, params = build_resolve_organism_for_locus_tags(
            locus_tags=locus_tags
        )
        rows = conn.execute_query(cypher, **params)
        orgs = rows[0]["organisms"] if rows else []
        if len(orgs) > 1:
            names = ", ".join(sorted(orgs))
            raise ValueError(
                f"locus_tags span multiple organisms: {names}"
                " — call once per organism"
            )
        if orgs:
            resolved["locus_tags"] = orgs

    if experiment_ids:
        cypher, params = build_resolve_organism_for_experiments(
            experiment_ids=experiment_ids
        )
        orgs = conn.execute_query(cypher, **params)[0]["organisms"]
        if len(orgs) > 1:
            names = ", ".join(sorted(orgs))
            raise ValueError(
                f"experiment_ids span multiple organisms: {names}"
                " — call once per organism"
            )
        if orgs:
            resolved["experiment_ids"] = orgs

    # Cross-validate: all resolved sets must agree
    all_orgs = list(resolved.values())
    if not all_orgs:
        # No organism resolved from any input — shouldn't happen if at least
        # one input is provided, but handle gracefully
        raise ValueError(
            "at least one of organism, locus_tags, or experiment_ids is required. "
            "Use list_organisms for organisms, resolve_gene for locus_tags, "
            "or list_experiments for experiment_ids."
        )

    first = all_orgs[0][0]
    for source, orgs in resolved.items():
        if orgs[0] != first:
            # Find which sources disagree
            if "organism" in resolved and source != "organism":
                raise ValueError(
                    f"organism '{organism}' does not match"
                    f" {source} organism '{orgs[0]}'"
                )
            if source == "experiment_ids" and "locus_tags" in resolved:
                raise ValueError(
                    f"locus_tags are {resolved['locus_tags'][0]} genes"
                    f" but experiment_ids cover {orgs[0]}"
                    " — organisms must match"
                )

    return first


def _validate_locus_tags_in_organism(
    organism: str,
    locus_tags: list[str],
    conn: "GraphConnection",
    *,
    hint: str,
) -> str:
    """Resolve `organism` and check every known locus_tag belongs to it.

    Wraps `_validate_organism_inputs(organism, locus_tags, None, conn)`.
    When a locus_tag mismatch is raised, the error is re-raised naming the
    foreign tags and their organisms (from the gene existence check), ending
    with `hint`. Organism-word errors (no match / ambiguous) propagate as-is.
    Unknown tags never raise here; callers report them in `not_found`.

    Returns the resolved organism_name.
    """
    try:
        return _validate_organism_inputs(organism, locus_tags, None, conn)
    except ValueError as e:
        if "locus_tags" not in str(e):
            raise
        organism_name = _validate_organism_inputs(organism, None, None, conn)
        exist_cypher, exist_params = build_gene_existence_check(
            locus_tags=locus_tags)
        foreign = [
            (r["lt"], r["organism_name"])
            for r in conn.execute_query(exist_cypher, **exist_params)
            if r.get("found") and r.get("organism_name")
            and r["organism_name"] != organism_name
        ]
        if not foreign:
            raise
        raise ValueError(
            _foreign_locus_tags_message(organism_name, foreign, hint)
        ) from e


def _foreign_locus_tags_message(
    organism_name: str, foreign: list[tuple[str, str]], hint: str,
) -> str:
    named = ", ".join(f"{lt} ({org})" for lt, org in foreign)
    return f"locus_tags not in organism '{organism_name}': {named}. {hint}"


def _raise_if_foreign_locus_tags(
    organism_name: str,
    locus_tags: list[str],
    conn: "GraphConnection",
    *,
    hint: str,
) -> None:
    """Raise ValueError when a known locus_tag belongs to another organism.

    One gene existence check over the tag list (locus-tag index); unknown
    tags never raise. The message names each foreign tag and its organism.
    """
    exist_cypher, exist_params = build_gene_existence_check(
        locus_tags=locus_tags)
    foreign = [
        (r["lt"], r["organism_name"])
        for r in conn.execute_query(exist_cypher, **exist_params)
        if r.get("found") and r.get("organism_name")
        and r["organism_name"] != organism_name
    ]
    if foreign:
        raise ValueError(
            _foreign_locus_tags_message(organism_name, foreign, hint))


@listify_bare_str
def differential_expression_by_gene(
    organism: str | None = None,
    locus_tags: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Query gene-centric differential expression data.

    Returns dict with summary fields + results list. Results are long form:
    one row per gene x experiment x timepoint, all context inlined.

    direction: ``'up'`` / ``'down'`` / ``'both'`` / ``None``. ``'both'`` is
        the explicit, self-documenting spelling for "return rows with
        ``expression_status`` ∈ {``'significant_up'``, ``'significant_down'``}"
        — functionally equivalent to ``direction=None, significant_only=True``;
        pick whichever spelling is clearer at the call site.
        Default ``None`` is unchanged.

    Raises:
        ValueError: if no filter provided, if inputs span multiple organisms,
            if organisms don't match each other, if `organism` matches
            several organisms, or if it names a taxon without genes.

    Returns:
        dict with keys: organism_name, matching_genes, total_matching,
        rows_by_status, median_abs_log2fc, max_abs_log2fc, experiment_count,
        rows_by_treatment_type, rows_by_background_factors,
        by_table_scope, rows_by_growth_phase, top_categories, experiments,
        low_signal_row_count, low_signal_excluded_count (None unless
        exclude_low_signal=True), returned, truncated, not_found,
        no_expression, filtered_out, warnings, not_found_experiments,
        not_matched_experiments, results.
        Per result (compact): locus_tag, gene_name, product, experiment_id,
        treatment_type, timepoint, timepoint_hours, timepoint_order,
        log2fc, padj, rank, rank_up, rank_down, expression_status,
        growth_phase, control_timing, low_signal_reason (omitted unless the KG
        flagged the edge), significance_mark and adjusted_p_value_below
        (omitted unless the experiment's paper marks significance with
        asterisks; significance_mark 0 = unmarked; adjusted_p_value_below is
        the q bound the mark certifies — an inequality, not a p-value).
        padj is None when the source reports no p-value (e.g. asterisk-
        marked tables). Per result (verbose): adds
        experiment_name, treatment, gene_category, omics_type,
        coculture_partner, table_scope, table_scope_detail,
        background_factors.
        not_found_experiments/not_matched_experiments are populated only
        when experiment_ids is provided (empty lists otherwise).
        no_expression: gene has NO Changes_expression_of edge at all in the
        organism. filtered_out: gene has edges but none survive the active
        experiment_ids / direction / significant_only / growth_phases /
        treatment_type / background_factors filters (e.g. a
        growth_phases vocabulary typo) — never confuse this with
        no_expression. warnings: one entry per growth_phases /
        treatment_type / background_factors value not in
        the live vocabulary, plus one per not_found locus_tag that differs
        only by case from a real Gene.locus_tag (locus_tags are never
        case-normalised). experiment_count: count of
        matching experiments before any list capping (always the full
        count). `experiments` is sorted by total significant rows desc and
        capped to the first 10 entries with `experiments_truncated=True`
        when it exceeds that; summary=True returns the full list. Each
        experiment entry is compact by default ({experiment_id,
        treatment_type, table_scope, is_time_course, matching_genes,
        rows_by_status, omics_type, control_timing, design_notes,
        data_caveats, fold_change_provenance, rows_by_significance_mark});
        design_notes and rows_by_significance_mark are omitted when empty. verbose=True restores
        experiment_name, background_factors, coculture_partner,
        table_scope_detail, timepoints.
        low_signal_row_count: matching rows whose edge carries
        low_signal_reason. low_signal_excluded_count: rows the other filters
        match that exclude_low_signal dropped.
        warnings also carries one entry naming the experiments in these
        results that carry data caveats (see list_filter_values(
        filter_type='data_caveats') or de_table_qc), and a separate one
        naming the experiments whose values the KG changed from the paper
        (fold_change_provenance adjusted_p_value_is_significance_mark,
        significance_rule_differs_from_paper or sign_reversed_by_kg; see
        list_filter_values(filter_type='fold_change_provenance') or
        de_table_qc). computed_by_kg alone never warns.
        rows_by_significance_mark: on an experiments[] entry only when its
        paper marks significance with asterisks instead of printing
        p-values — {"0": n, "1": n, ...} rows per mark (string keys,
        ascending; 0 = unmarked), counted under the call's filters. Marks
        are comparable only within one experiment, so there is no
        top-level rollup.

    exclude_low_signal: drop edges the KG flagged with low_signal_reason.
    An absent flag means the edge passed or was not assessed; check the
    experiment's low_signal_basis (list_experiments verbose).

    control_timing: every result row and experiments[] entry carries the
    experiment's control_timing ('matched' / 'baseline' / 'mixed'). A row's
    timepoint and growth_phase describe the treatment arm; control_timing
    says whether the control was sampled at the same time or growth state
    ('matched'), once at another time ('baseline'), or only at some
    timepoints ('mixed' — every row of that experiment reads 'mixed'). Read
    the experiment's design_notes before comparing timepoints; a 'matched'
    experiment may be matched by growth state rather than sampling day.

    growth_phases: if provided, restricts DE rows to those whose edge-level
    growth_phase property matches any of the specified values (case-insensitive).

    treatment_type / background_factors: if provided, restrict DE rows to
    experiments whose treatment_type / background_factors array contains any
    of the specified values (case-insensitive; same semantics as
    list_experiments). Genes whose edges all fail these filters land in
    ``filtered_out``, never ``no_expression``; unknown values add a
    ``warnings`` entry.
    """
    conn = _default_conn(conn)

    warnings = _closed_vocab_warnings(
        conn, growth_phases=growth_phases,
        treatment_type=treatment_type, background_factors=background_factors,
    )

    # Validate direction
    if direction is not None and direction not in _VALID_DIRECTIONS_BY_GENE:
        raise ValueError(
            f"Invalid direction '{direction}'. Valid: {sorted(_VALID_DIRECTIONS_BY_GENE)}"
        )

    # Require at least one filter
    if organism is None and locus_tags is None and experiment_ids is None:
        raise ValueError(
            "at least one of organism, locus_tags, or experiment_ids is required. "
            "Use list_organisms for organisms, resolve_gene for locus_tags, "
            "or list_experiments for experiment_ids."
        )

    if summary:
        limit = 0

    # Pre-validate single organism
    organism_name = _validate_organism_inputs(
        organism, locus_tags, experiment_ids, conn
    )
    # Backlog 2.8: builders match the resolved canonical name exactly (no
    # Cypher re-match of the raw text, which leaked e.g. PAC1 → EQPAC1).
    organism_names = [organism_name] if organism else None

    # Common filter kwargs for all builders
    filter_kwargs = dict(
        organism_names=organism_names,
        locus_tags=locus_tags,
        experiment_ids=experiment_ids,
        direction=direction,
        significant_only=significant_only,
        growth_phases=growth_phases,
        treatment_type=treatment_type,
        background_factors=background_factors,
        exclude_low_signal=exclude_low_signal,
    )

    # --- Summary query 1: global stats ---
    global_cypher, global_params = (
        build_differential_expression_by_gene_summary_global(
            **filter_kwargs)
    )
    global_raw = conn.execute_query(global_cypher, **global_params)[0]

    total_matching = global_raw["total_matching"]
    matching_genes = global_raw["matching_genes"]
    rows_by_status = _apoc_freq_to_dict(global_raw["rows_by_status"])
    rows_by_treatment_type = _apoc_freq_to_treatment_dict(
        global_raw["rows_by_treatment_type"]
    )
    rows_by_background_factors = _apoc_freq_to_treatment_dict(
        global_raw["rows_by_background_factors"]
    )
    by_table_scope = _apoc_freq_to_treatment_dict(
        global_raw["by_table_scope"]
    )
    rows_by_growth_phase = _apoc_freq_to_treatment_dict(
        global_raw.get("rows_by_growth_phase") or []
    )

    # --- Summary query 2: per-experiment with nested timepoints ---
    exp_cypher, exp_params = (
        build_differential_expression_by_gene_summary_by_experiment(
            **filter_kwargs
        )
    )
    exp_raw = conn.execute_query(exp_cypher, **exp_params)

    experiments: list[dict] = []
    if exp_raw:
        for exp in exp_raw[0]["experiments"]:
            e = dict(exp)
            e["rows_by_status"] = _apoc_freq_to_dict(e["rows_by_status"])

            # Handle timepoints
            if e.get("is_time_course") == "single_time_point":
                e["timepoints"] = None
            elif e.get("timepoints"):
                tps = []
                for tp in e["timepoints"]:
                    tp_dict = dict(tp)
                    tp_dict["rows_by_status"] = _apoc_freq_to_dict(
                        tp_dict["rows_by_status"]
                    )
                    tps.append(tp_dict)
                # Sort by timepoint_order
                tps.sort(key=lambda t: t["timepoint_order"])
                e["timepoints"] = tps

            experiments.append(e)

    # Sort experiments by total significant rows DESC
    experiments.sort(
        key=lambda e: (
            e["rows_by_status"]["significant_up"]
            + e["rows_by_status"]["significant_down"]
        ),
        reverse=True,
    )

    experiment_count = len(experiments)
    # Every experiment that contributed rows (before any cap).
    caveat_warning = _format_caveat_warning(
        [(e.get("experiment_id"), e.get("data_caveats") or [])
         for e in experiments])
    provenance_warning = _format_provenance_warning(
        [(e.get("experiment_id"), e.get("fold_change_provenance") or [])
         for e in experiments])
    if not verbose:
        experiments = [
            {k: v for k, v in e.items() if k in _DE_EXPERIMENT_COMPACT_KEYS}
            for e in experiments
        ]
    # Sparse in both modes: design_notes only when the KG carries it.
    for e in experiments:
        if e.get("design_notes") is None:
            e.pop("design_notes", None)
        # Sparse in both modes: only on experiments whose paper marks
        # significance with asterisks.
        marks = _apoc_freq_to_mark_dict(e.pop("rows_by_significance_mark", None))
        if marks:
            e["rows_by_significance_mark"] = marks

    # --- Summary query 3: categories + batch diagnostics ---
    diag_cypher, diag_params = (
        build_differential_expression_by_gene_summary_diagnostics(
            **filter_kwargs
        )
    )
    diag_raw = conn.execute_query(diag_cypher, **diag_params)[0]

    top_categories = diag_raw["top_categories"]
    not_found = diag_raw["not_found"]
    no_expression = diag_raw["no_expression"]
    filtered_out = diag_raw["filtered_out"]
    warnings = warnings + _case_mismatch_warnings(conn, not_found)
    _append_caveat_warning(warnings, caveat_warning)
    _append_caveat_warning(warnings, provenance_warning)

    # --- Experiment diagnostics (only when experiment_ids provided) ---
    if experiment_ids:
        exp_diag_cypher, exp_diag_params = (
            build_differential_expression_by_gene_experiment_diagnostics(
                experiment_ids=experiment_ids,
                organism_names=organism_names,
                locus_tags=locus_tags,
                direction=direction,
                significant_only=significant_only,
                growth_phases=growth_phases,
                treatment_type=treatment_type,
                background_factors=background_factors,
                exclude_low_signal=exclude_low_signal,
            )
        )
        exp_diag_raw = conn.execute_query(
            exp_diag_cypher, **exp_diag_params
        )[0]
        not_found_experiments = exp_diag_raw["not_found_experiments"]
        not_matched_experiments = exp_diag_raw["not_matched_experiments"]
    else:
        not_found_experiments = []
        not_matched_experiments = []

    # --- Detail query (skip when limit=0) ---
    if limit == 0:
        results = []
    else:
        det_cypher, det_params = build_differential_expression_by_gene(
            **filter_kwargs,
            verbose=verbose, limit=limit, offset=offset,
        )
        results = conn.execute_query(det_cypher, **det_params)
        # Sparse: low_signal_reason only on edges the KG flagged;
        # significance_mark / adjusted_p_value_below only on asterisk-marked
        # experiments (mark 0 = unmarked is kept).
        for r in results:
            for key in ("low_signal_reason", "significance_mark",
                        "adjusted_p_value_below"):
                if r.get(key) is None:
                    r.pop(key, None)

    returned = len(results)
    envelope = {
        "organism_name": organism_name,
        "matching_genes": matching_genes,
        "total_matching": total_matching,
        "rows_by_status": rows_by_status,
        "median_abs_log2fc": global_raw["median_abs_log2fc"],
        "max_abs_log2fc": global_raw["max_abs_log2fc"],
        "experiment_count": experiment_count,
        "rows_by_treatment_type": rows_by_treatment_type,
        "rows_by_background_factors": rows_by_background_factors,
        "by_table_scope": by_table_scope,
        "rows_by_growth_phase": rows_by_growth_phase,
        "top_categories": top_categories,
        "experiments": experiments,
        "low_signal_row_count": global_raw.get("low_signal_row_count") or 0,
        "low_signal_excluded_count": (
            (global_raw.get("low_signal_excluded_count") or 0)
            if exclude_low_signal else None),
        "not_found": not_found,
        "no_expression": no_expression,
        "filtered_out": filtered_out,
        "warnings": warnings,
        "not_found_experiments": not_found_experiments,
        "not_matched_experiments": not_matched_experiments,
        "returned": returned,
        "offset": offset,
        "truncated": total_matching > offset + returned,
        "results": results,
    }
    return _cap_breakdowns(envelope, ("experiments",), summary=summary)


@listify_bare_str
def differential_expression_by_ortholog(
    group_ids: list[str],
    organisms: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Differential expression framed by ortholog groups.

    Cross-organism by design. Results at group x experiment x timepoint
    granularity showing how many group members respond (gene counts,
    not individual genes).

    Returns dict with keys: total_matching, matching_genes, matching_groups,
    experiment_count, median_abs_log2fc, max_abs_log2fc,
    by_organism, rows_by_status, rows_by_treatment_type,
    rows_by_background_factors, by_table_scope, rows_by_growth_phase,
    top_groups, top_experiments, low_signal_row_count,
    low_signal_excluded_count (None unless exclude_low_signal=True),
    not_found_groups, not_matched_groups,
    not_found_organisms, not_matched_organisms,
    not_found_experiments, not_matched_experiments, resolved_aliases,
    warnings (advisory, [] when clean),
    returned, truncated, results.
    Per result (compact): group_id, consensus_gene_name, consensus_product,
    experiment_id, treatment_type, organism_name, coculture_partner,
    timepoint, timepoint_hours, timepoint_order, control_timing,
    genes_with_expression, total_genes,
    significant_up, significant_down, not_significant.
    Per result (verbose): adds experiment_name, treatment, omics_type,
    table_scope, table_scope_detail.
    control_timing ('matched' / 'baseline' / 'mixed'): timepoint labels
    describe the treatment arm; control_timing says when the control was
    sampled. For the per-timepoint detail read design_notes via
    list_experiments(experiment_ids=[...]).
    top_experiments entries carry the experiment's data_caveats and
    fold_change_provenance. warnings carries one entry naming every
    experiment in these results that carries data caveats (see
    list_filter_values(filter_type='data_caveats') or de_table_qc), and a
    separate one naming those whose values the KG changed from the paper
    (warned fold_change_provenance values; see
    list_filter_values(filter_type='fold_change_provenance') or de_table_qc).
    low_signal_row_count: matching rows whose edge carries
    low_signal_reason; low_signal_excluded_count: rows the other filters
    match that exclude_low_signal dropped.

    exclude_low_signal: drop edges the KG flagged with low_signal_reason.
    An absent flag means the edge passed or was not assessed; check the
    experiment's low_signal_basis (list_experiments verbose).

    group_ids: Accepts the canonical prefixed form (`cyanorak:CK_00000364`,
        `eggnog:COG0592@2`) or a bare accession (`CK_00000364`,
        `COG0592@2`) — resolved to canonical before the query runs; see
        `resolved_aliases` in the envelope.

    Raises:
        ValueError: if group_ids is empty or direction is invalid.

    growth_phases: if provided, restricts DE rows to those whose edge-level
    growth_phase property matches any of the specified values (case-insensitive).

    treatment_type / background_factors: if provided, restrict DE rows to
    experiments whose treatment_type / background_factors array contains any
    of the specified values (case-insensitive; same semantics as
    list_experiments). Unknown values add a ``warnings`` entry.
    """
    if not group_ids:
        raise ValueError("group_ids must not be empty.")

    if direction is not None and direction not in _VALID_DIRECTIONS_BY_ORTHOLOG:
        raise ValueError(
            f"Invalid direction '{direction}'. Valid: {sorted(_VALID_DIRECTIONS_BY_ORTHOLOG)}"
        )

    if summary:
        limit = 0

    # Bare group IDs (`CK_00000364`, `COG0592@2`) coerced to canonical
    # prefixed form before any query.
    group_ids, resolved_aliases = _coerce_ids(group_ids, _GROUP_ID_COERCIONS)

    conn = _default_conn(conn)

    warnings = _closed_vocab_warnings(
        conn, growth_phases=growth_phases,
        treatment_type=treatment_type, background_factors=background_factors,
    )

    # Backlog 2.8: each `organisms` entry resolves to exact canonical names
    # (per-entry for the diagnostics, unioned for the row / summary builders).
    organism_inputs, organism_names = _organism_inputs(organisms, conn)

    # Common filter kwargs for all builders
    filter_kwargs = dict(
        organism_names=organism_names,
        experiment_ids=experiment_ids,
        direction=direction,
        significant_only=significant_only,
        growth_phases=growth_phases,
        treatment_type=treatment_type,
        background_factors=background_factors,
        exclude_low_signal=exclude_low_signal,
    )

    # --- Q1a: group existence check ---
    check_cypher, check_params = (
        build_differential_expression_by_ortholog_group_check(
            group_ids=group_ids,
        )
    )
    not_found_groups = conn.execute_query(
        check_cypher, **check_params
    )[0]["not_found"]
    found_group_ids = [
        gid for gid in group_ids if gid not in not_found_groups
    ]

    # --- Q1b: summary_global (for found groups only) ---
    _empty_global = {
        "total_matching": 0, "matching_genes": 0,
        "matching_groups": 0, "experiment_count": 0,
        "by_organism": [], "rows_by_status": [],
        "rows_by_treatment_type": [], "rows_by_background_factors": [],
        "by_table_scope": [],
        "sig_log2fcs": [], "matched_group_ids": [],
    }
    if found_group_ids:
        global_cypher, global_params = (
            build_differential_expression_by_ortholog_summary_global(
                group_ids=found_group_ids, **filter_kwargs,
            )
        )
        global_rows = conn.execute_query(global_cypher, **global_params)
        global_raw = global_rows[0] if global_rows else _empty_global
        not_matched_groups = [
            gid for gid in found_group_ids
            if gid not in global_raw["matched_group_ids"]
        ]
    else:
        global_raw = _empty_global
        not_matched_groups = []

    rows_by_status = _apoc_freq_to_dict(global_raw["rows_by_status"])
    rows_by_treatment_type = _apoc_freq_to_treatment_dict(
        global_raw["rows_by_treatment_type"]
    )
    rows_by_background_factors = _apoc_freq_to_treatment_dict(
        global_raw["rows_by_background_factors"]
    )
    by_table_scope = _apoc_freq_to_treatment_dict(
        global_raw["by_table_scope"]
    )
    rows_by_growth_phase = _apoc_freq_to_treatment_dict(
        global_raw.get("rows_by_growth_phase") or []
    )

    sig_log2fcs = global_raw.get("sig_log2fcs") or []
    median_abs_log2fc = statistics.median(sig_log2fcs) if sig_log2fcs else None
    max_abs_log2fc = max(sig_log2fcs) if sig_log2fcs else None

    # --- Q2: top_groups (always) ---
    tg_cypher, tg_params = build_differential_expression_by_ortholog_top_groups(
        group_ids=group_ids, **filter_kwargs,
    )
    top_groups_raw = conn.execute_query(tg_cypher, **tg_params)

    # --- Q3: top_experiments (always) ---
    te_cypher, te_params = (
        build_differential_expression_by_ortholog_top_experiments(
            group_ids=group_ids, **filter_kwargs,
        )
    )
    top_exp_raw = conn.execute_query(te_cypher, **te_params)

    # --- Q4: results (skip when limit=0 / summary mode) ---
    if limit == 0:
        results = []
    else:
        res_cypher, res_params = build_differential_expression_by_ortholog_results(
            group_ids=group_ids, **filter_kwargs, verbose=verbose, limit=limit, offset=offset,
        )
        results = conn.execute_query(res_cypher, **res_params)

    # --- Q5: membership_counts (always) ---
    mc_cypher, mc_params = (
        build_differential_expression_by_ortholog_membership_counts(
            group_ids=group_ids, organism_names=organism_names,
        )
    )
    mc_rows = conn.execute_query(mc_cypher, **mc_params)
    mc_lookup = {
        (r["group_id"], r["organism_name"]): r["total_genes"]
        for r in mc_rows
    }
    for r in results:
        key = (r["group_id"], r["organism_name"])
        r["total_genes"] = mc_lookup.get(key, 0)

    # --- Q6: diagnostics (conditional) ---
    if organisms is not None or experiment_ids is not None:
        diag_queries = build_differential_expression_by_ortholog_diagnostics(
            group_ids=group_ids, organism_inputs=organism_inputs,
            experiment_ids=experiment_ids,
            direction=direction, significant_only=significant_only,
            growth_phases=growth_phases,
            treatment_type=treatment_type,
            background_factors=background_factors,
            exclude_low_signal=exclude_low_signal,
        )
        not_found_organisms = []
        not_matched_organisms = []
        not_found_experiments = []
        not_matched_experiments = []
        if diag_queries:
            for diag_cypher, diag_params in diag_queries:
                diag_row = conn.execute_query(diag_cypher, **diag_params)[0]
                if "not_found_organisms" in diag_row:
                    not_found_organisms = diag_row["not_found_organisms"]
                    not_matched_organisms = diag_row["not_matched_organisms"]
                if "not_found_experiments" in diag_row:
                    not_found_experiments = diag_row["not_found_experiments"]
                    not_matched_experiments = diag_row["not_matched_experiments"]
    else:
        not_found_organisms = []
        not_matched_organisms = []
        not_found_experiments = []
        not_matched_experiments = []

    by_organism = _rename_freq(global_raw["by_organism"], "organism_name")
    top_experiments = top_exp_raw[0]["top_experiments"] if top_exp_raw else []
    # Every experiment that contributed rows (uncapped, from the summary).
    warnings.extend(
        _caveat_warnings(conn, global_raw.get("experiment_ids") or []))

    envelope = {
        "total_matching": global_raw["total_matching"],
        "matching_genes": global_raw["matching_genes"],
        "matching_groups": global_raw["matching_groups"],
        "experiment_count": global_raw["experiment_count"],
        "median_abs_log2fc": median_abs_log2fc,
        "max_abs_log2fc": max_abs_log2fc,
        "by_organism": by_organism,
        "rows_by_status": rows_by_status,
        "rows_by_treatment_type": rows_by_treatment_type,
        "rows_by_background_factors": rows_by_background_factors,
        "by_table_scope": by_table_scope,
        "rows_by_growth_phase": rows_by_growth_phase,
        "top_groups": (
            top_groups_raw[0]["top_groups"] if top_groups_raw else []
        ),
        "top_experiments": top_experiments,
        "low_signal_row_count": global_raw.get("low_signal_row_count") or 0,
        "low_signal_excluded_count": (
            (global_raw.get("low_signal_excluded_count") or 0)
            if exclude_low_signal else None),
        "not_found_groups": not_found_groups,
        "not_matched_groups": not_matched_groups,
        "not_found_organisms": not_found_organisms,
        "not_matched_organisms": not_matched_organisms,
        "not_found_experiments": not_found_experiments,
        "not_matched_experiments": not_matched_experiments,
        "resolved_aliases": resolved_aliases,
        "warnings": warnings,
        "returned": len(results),
        "offset": offset,
        "truncated": global_raw["total_matching"] > offset + len(results),
        "results": results,
    }
    return envelope


_FULL_COVERAGE_SCOPES = {"significant_only", "significant_any_timepoint"}


@listify_bare_str
def gene_response_profile(
    locus_tags: list[str],
    organism: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    group_by: str = "treatment_type",
    exclude_low_signal: bool = False,
    limit: int | None = None,
    offset: int = 0,
    paralog_aware: bool = False,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Cross-experiment gene-level response profile.

    Returns one result per gene summarizing its expression response
    across all experiments, grouped by ``group_by``:

    - ``'treatment_type'`` (default): one group per treatment type.
    - ``'experiment'``: one group per experiment id.
    - ``'timepoint'``: one group per experiment x time point, keyed
      ``"<experiment_id>|<time_point_order>"`` (``'na'`` when the order is
      null). Entries per gene = tested experiments x time points (hundreds
      for a well-studied organism) — pair it with ``experiment_ids``.

    Results are sorted by response breadth (groups responded, then
    experiments responded, then time points responded, all descending;
    ties by locus_tag), so ``limit`` / ``offset`` page broadest first.
    Genes with no surviving edge come after all edge genes, in input
    order (first occurrence), so paging over them never repeats or skips.

    Raises:
        ValueError: if locus_tags is empty, group_by is invalid,
            or organism validation fails.

    Returns:
        dict with keys: organism_name, genes_queried, genes_with_response,
        not_found, no_expression, filtered_out, low_signal_excluded_count
        (only when exclude_low_signal=True), warnings, returned, offset,
        truncated, results.
        Each result has: locus_tag, gene_name, product, gene_category,
        groups_responded, groups_not_responded, groups_tested_not_responded,
        groups_not_known, response_summary.
        With group_by='timepoint' each response_summary entry also carries
        experiment_id, timepoint (label), timepoint_order and
        timepoint_hours (None when the KG has none); the count fields keep
        their meaning (experiments_* and timepoints_* are 0/1). Other
        grains carry no such keys.
        groups_tested_not_responded: groups where the gene has no expression
        edges and every experiment in the group is a significant-only table
        (significant_only or significant_any_timepoint): the gene missed the
        cutoff or was not detected — not a tested negative.
        Every found gene gets a row: genes with no surviving edge (listed in
        filtered_out / no_expression) come after the others with an empty
        response_summary, every group in groups_tested_not_responded or
        groups_not_known.
        no_expression: gene has NO Changes_expression_of edge at all in the
        organism. filtered_out: gene has edges but none survive the active
        experiment_ids / treatment_type / background_factors filters (e.g. a
        treatment_type vocabulary typo, or requested experiments that don't
        report the gene) — never confuse this with no_expression. warnings:
        one entry per treatment_type / background_factors value not in the
        live vocabulary, plus one per not_found locus_tag that differs only
        by case from a real Gene.locus_tag (locus_tags are never
        case-normalised), plus one naming the experiments in these results
        that carry data caveats (see list_filter_values(
        filter_type='data_caveats') or de_table_qc), plus one naming those
        whose values the KG changed from the paper (warned
        fold_change_provenance values; see list_filter_values(
        filter_type='fold_change_provenance') or de_table_qc).
        low_signal_excluded_count: edges on the found genes, under the
        filters, that exclude_low_signal dropped.

    exclude_low_signal: drop edges the KG flagged with low_signal_reason.
    An absent flag means the edge passed or was not assessed; check the
    experiment's low_signal_basis (list_experiments verbose). Ranks are the
    KG's precomputed per-table ranks and are not recomputed after the drop.

    paralog_aware: opt-in, labelled inference (off by default). For each
    gene, a group with no edge for it (one that would land in
    groups_tested_not_responded or groups_not_known) moves to
    groups_paralog_reported when a paralog of the gene is reported in at
    least one of the group's experiments (timepoint grain: at that
    experiment x time point) — the gene's absence may be a collapsed probe
    or multi-mapped read, not a non-response. Paralog = de_table_qc's rule
    (same organism, same ortholog group at the organism's paralog rank).
    Groups where the gene has edges are never re-labelled, low-signal edges
    included (with exclude_low_signal=True a group missing only because its
    edges were dropped keeps its label). A paralog counts as reported
    whether or not its own edge is low-signal. When True every
    row carries groups_paralog_reported (list) and paralog_reported
    ({group_key: sorted paralog locus_tags}), possibly empty; when False
    neither key is present.
    """
    if not locus_tags:
        raise ValueError(
            "locus_tags must not be empty. "
            "Use resolve_gene or gene_overview to find locus_tags."
        )
    if group_by not in ("treatment_type", "experiment", "timepoint"):
        raise ValueError(
            "group_by must be 'treatment_type', 'experiment' or 'timepoint', "
            f"got '{group_by}'"
        )

    conn = _default_conn(conn)

    warnings = _closed_vocab_warnings(
        conn, treatment_type=treatment_type,
        background_factors=background_factors,
    )

    # Resolve organism upfront — validates single-organism constraint
    organism_name = _validate_organism_inputs(
        organism=organism,
        locus_tags=locus_tags,
        experiment_ids=experiment_ids,
        conn=conn,
    )

    # Q1: Envelope — gene existence, expression flags, group totals
    env_cypher, env_params = build_gene_response_profile_envelope(
        locus_tags=locus_tags,
        organism_name=organism_name,
        treatment_types=treatment_type,
        background_factors=background_factors,
        experiment_ids=experiment_ids,
        group_by=group_by,
        exclude_low_signal=exclude_low_signal,
    )
    env_row = conn.execute_query(env_cypher, **env_params)[0]

    found_genes = env_row["found_genes"]
    has_expression = set(env_row["has_expression"])
    has_significant = set(env_row["has_significant"])
    has_any_edge = set(env_row["has_any_edge"])
    group_totals: dict[str, dict] = {}
    for gt in env_row["group_totals"]:
        gk = gt["group_key"]
        if gk is None:
            continue
        total = {
            "experiments": gt["experiments"],
            "timepoints": gt["timepoints"],
            "table_scopes": gt.get("table_scopes", []),
            "experiment_ids": list(gt.get("experiment_ids") or []),
        }
        if group_by == "timepoint":
            key_exp, key_order = _grp_parse_timepoint_key(gk)
            total["experiment_id"] = gt.get("experiment_id") or key_exp
            total["timepoint_order"] = (
                gt["timepoint_order"] if gt.get("timepoint_order") is not None
                else key_order)
            total["timepoint"] = gt.get("timepoint")
            total["timepoint_hours"] = gt.get("timepoint_hours")
            if not total["experiment_ids"] and total["experiment_id"]:
                total["experiment_ids"] = [total["experiment_id"]]
        group_totals[gk] = total
    # collect() order is not guaranteed: sort so triage lists are stable
    # (timepoint keys by experiment, then numeric order — '|10' after '|2').
    group_totals = dict(sorted(
        group_totals.items(),
        key=lambda kv: _grp_group_sort_key(kv[0], group_by)))

    not_found = [lt for lt in locus_tags if lt not in found_genes]
    warnings = warnings + _case_mismatch_warnings(conn, not_found)
    filtered_out = [
        lt for lt in found_genes
        if lt in has_any_edge and lt not in has_expression
    ]
    no_expression = [lt for lt in found_genes if lt not in has_any_edge]
    genes_with_response = len(has_significant)

    # Q2: Aggregation — per gene x group detail (paginated)
    genes_with_expr = [lt for lt in found_genes if lt in has_expression]
    if genes_with_expr:
        agg_cypher, agg_params = build_gene_response_profile(
            locus_tags=genes_with_expr,
            organism_name=organism_name,
            treatment_types=treatment_type,
            background_factors=background_factors,
            experiment_ids=experiment_ids,
            group_by=group_by,
            exclude_low_signal=exclude_low_signal,
            limit=limit,
            offset=offset,
        )
        agg_rows = conn.execute_query(agg_cypher, **agg_params)
    else:
        agg_rows = []

    # Pivot flat rows into per-gene nested structure
    genes_dict: dict[str, dict] = {}
    for row in agg_rows:
        lt = row["locus_tag"]
        if lt not in genes_dict:
            genes_dict[lt] = {
                "locus_tag": lt,
                "gene_name": row["gene_name"],
                "product": row["product"],
                "gene_category": row["gene_category"],
                "response_summary": {},
            }
        group_key = row["group_key"]
        totals = group_totals.get(group_key, {"experiments": 0, "timepoints": 0})

        entry: dict = {
            "experiments_total": totals["experiments"],
            "experiments_tested": row["experiments_tested"],
            "experiments_up": row["experiments_up"],
            "experiments_down": row["experiments_down"],
            "timepoints_total": totals["timepoints"],
            "timepoints_tested": row["timepoints_tested"],
            "timepoints_up": row["timepoints_up"],
            "timepoints_down": row["timepoints_down"],
        }

        # Directional rank/log2fc — only when experiments in that direction
        rank_ups = [r for r in row["rank_ups"] if r is not None]
        if rank_ups:
            entry["up_best_rank"] = min(rank_ups)
            entry["up_median_rank"] = statistics.median(rank_ups)
            entry["up_max_log2fc"] = max(row["log2fcs_up"])

        rank_downs = [r for r in row["rank_downs"] if r is not None]
        if rank_downs:
            entry["down_best_rank"] = min(rank_downs)
            entry["down_median_rank"] = statistics.median(rank_downs)
            entry["down_max_log2fc"] = min(row["log2fcs_down"])

        if group_by == "timepoint":
            tot = group_totals.get(group_key, {})
            entry["experiment_id"] = row.get(
                "experiment_id", tot.get("experiment_id"))
            entry["timepoint"] = row.get("timepoint", tot.get("timepoint"))
            entry["timepoint_order"] = row.get(
                "timepoint_order", tot.get("timepoint_order"))
            entry["timepoint_hours"] = row.get(
                "timepoint_hours", tot.get("timepoint_hours"))

        genes_dict[lt]["response_summary"][group_key] = entry

    # Genes with no surviving edge (filtered_out / no_expression) still get
    # a row — empty response_summary, groups triaged by table scope — placed
    # after the edge genes (breadth 0) and paged on the same offset/limit.
    meta = {m["locus_tag"]: m for m in env_row.get("found_gene_meta") or []}
    # Input order (first occurrence), not found_genes: that is an unordered
    # collect(), so paging over it could repeat or skip a gene.
    found_set = set(found_genes)
    zero_edge = [
        lt for lt in dict.fromkeys(locus_tags)
        if lt in found_set and lt not in has_expression
    ]
    tail_start = max(0, offset - len(genes_with_expr))
    tail_take = None if limit is None else max(0, limit - len(genes_dict))
    tail = zero_edge[tail_start:] if tail_take is None else (
        zero_edge[tail_start:tail_start + tail_take])
    for lt in tail:
        m = meta.get(lt, {})
        genes_dict[lt] = {
            "locus_tag": lt,
            "gene_name": m.get("gene_name"),
            "product": m.get("product"),
            "gene_category": m.get("gene_category"),
            "response_summary": {},
        }

    # Build triage lists per gene
    results = []
    for gene in genes_dict.values():
        if group_by == "timepoint":
            # Cypher sorts group_key as a string ('|10' before '|2')
            gene["response_summary"] = dict(sorted(
                gene["response_summary"].items(),
                key=lambda kv: _grp_group_sort_key(kv[0], group_by)))
        rs = gene["response_summary"]
        gene["groups_responded"] = [
            gk for gk, v in rs.items()
            if v["experiments_up"] > 0 or v["experiments_down"] > 0
        ]
        gene["groups_not_responded"] = [
            gk for gk, v in rs.items()
            if v["experiments_up"] == 0 and v["experiments_down"] == 0
        ]
        missing_groups = [gk for gk in group_totals if gk not in rs]
        gene["groups_tested_not_responded"] = [
            gk for gk in missing_groups
            if set(group_totals[gk]["table_scopes"]) <= _FULL_COVERAGE_SCOPES
        ]
        gene["groups_not_known"] = [
            gk for gk in missing_groups
            if gk not in gene["groups_tested_not_responded"]
        ]
        results.append(gene)

    if paralog_aware:
        _grp_apply_paralog_rule(
            conn, results, group_totals, group_by,
            exclude_low_signal=exclude_low_signal)

    # Determine truncation
    truncated = (
        len(results) + offset < len(found_genes)
        if limit is not None
        else False
    )

    # Every experiment that contributed an edge (envelope, unpaged).
    warnings.extend(
        _caveat_warnings(conn, env_row.get("experiment_ids") or []))

    return {
        "organism_name": organism_name,
        "genes_queried": len(locus_tags),
        "genes_with_response": genes_with_response,
        "not_found": not_found,
        "no_expression": no_expression,
        "filtered_out": filtered_out,
        "low_signal_excluded_count": (
            (env_row.get("low_signal_excluded_count") or 0)
            if exclude_low_signal else None),
        "warnings": warnings,
        "returned": len(results),
        "offset": offset,
        "truncated": truncated,
        "results": results,
    }


def _grp_group_sort_key(key: str, group_by: str) -> tuple:
    """Stable group order: timepoint keys by (experiment, numeric order,
    'na' last); other grains by key."""
    if group_by == "timepoint":
        exp_id, order = _grp_parse_timepoint_key(key)
        return (exp_id or key, order is None, order or 0)
    return (key,)


def _grp_parse_timepoint_key(key: str) -> tuple[str | None, int | None]:
    """``"<experiment_id>|<order>"`` -> (experiment_id, order); 'na' -> None."""
    if "|" not in key:
        return None, None
    exp_id, order = key.rsplit("|", 1)
    try:
        return exp_id, int(order)
    except ValueError:
        return exp_id, None


def _grp_has_own_edge(own: set[tuple], tot: dict, group_by: str) -> bool:
    """True when the gene has any edge (low-signal included) in the group."""
    if group_by == "timepoint":
        return (tot.get("experiment_id"), tot.get("timepoint_order")) in own
    exps = set(tot.get("experiment_ids", []))
    return any(e in exps for e, _ in own)


def _grp_apply_paralog_rule(
    conn, results: list[dict], group_totals: dict[str, dict], group_by: str,
    *, exclude_low_signal: bool = False,
) -> None:
    """paralog_aware: move no-edge groups with a reported paralog into
    groups_paralog_reported (in place). One paralog query, skipped when no
    gene has a missing group. With exclude_low_signal, a group missing only
    because its edges were low-signal keeps its label (one extra query):
    the gene is in that table, so a paralog is not standing in for it."""
    for gene in results:
        gene["groups_paralog_reported"] = []
        gene["paralog_reported"] = {}
    missing_by_gene = {
        gene["locus_tag"]: (
            gene["groups_tested_not_responded"] + gene["groups_not_known"])
        for gene in results
    }
    tags = [lt for lt, m in missing_by_gene.items() if m]
    if not tags:
        return
    exp_ids = sorted({
        e for lt in tags for gk in missing_by_gene[lt]
        for e in group_totals.get(gk, {}).get("experiment_ids", [])
    })
    if not exp_ids:
        return
    own_edges: dict[str, set[tuple]] = {}
    if exclude_low_signal:
        k_cypher, k_params = build_gene_response_profile_edge_keys(
            locus_tags=tags, experiment_ids=exp_ids)
        for r in conn.execute_query(k_cypher, **k_params):
            own_edges[r["locus_tag"]] = {
                (k.get("experiment_id"), k.get("timepoint_order"))
                for k in r.get("edge_keys") or [] if k}
    cypher, params = build_de_table_qc_target_paralogs(
        locus_tags=tags, experiment_ids=exp_ids)
    # locus_tag -> experiment_id -> order -> {paralog}
    hits: dict[str, dict[str, dict]] = {}
    for r in conn.execute_query(cypher, **params):
        per = hits.setdefault(r["locus_tag"], {})
        for h in r.get("paralog_hits") or []:
            if not h or h.get("paralog") is None:
                continue
            per.setdefault(h.get("experiment_id"), {}).setdefault(
                h.get("timepoint_order"), set()).add(h["paralog"])
    for gene in results:
        per = hits.get(gene["locus_tag"])
        if not per:
            continue
        moved: dict[str, list[str]] = {}
        own = own_edges.get(gene["locus_tag"], set())
        for gk in missing_by_gene[gene["locus_tag"]]:
            tot = group_totals.get(gk, {})
            if own and _grp_has_own_edge(own, tot, group_by):
                continue
            found: set[str] = set()
            if group_by == "timepoint":
                by_order = per.get(tot.get("experiment_id"), {})
                found |= by_order.get(tot.get("timepoint_order"), set())
            else:
                for e in tot.get("experiment_ids", []):
                    for ps in per.get(e, {}).values():
                        found |= ps
            if found:
                moved[gk] = sorted(found)
        if not moved:
            continue
        gene["groups_tested_not_responded"] = [
            gk for gk in gene["groups_tested_not_responded"]
            if gk not in moved]
        gene["groups_not_known"] = [
            gk for gk in gene["groups_not_known"] if gk not in moved]
        gene["groups_paralog_reported"] = list(moved)
        gene["paralog_reported"] = moved


_DTQ_PARALOG_GROUP_CAP = 20


def _union_find_groups(pairs: list[list[str]]) -> list[list[str]]:
    """Connected components of an undirected pair list, each sorted, the
    list sorted by first member."""
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for pair in pairs:
        if len(pair) != 2:
            continue
        a, b = find(pair[0]), find(pair[1])
        if a != b:
            parent[max(a, b)] = min(a, b)
    groups: dict[str, list[str]] = {}
    for x in parent:
        groups.setdefault(find(x), []).append(x)
    return sorted((sorted(g) for g in groups.values()), key=lambda g: g[0])


def _dtq_value_counts(values, key: str) -> list[dict]:
    """[{key: value, count}] for a list of values, count desc then value."""
    counts: dict = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    return sorted(
        ({key: v, "count": c} for v, c in counts.items()),
        key=lambda x: (-x["count"], x[key] is None, str(x[key])),
    )


def _dtq_experiment_diagnostics(
    conn, experiment_ids: list[str], organism_name: str | None,
) -> tuple[list[str], list[str]]:
    """(not_found_experiments, not_matched_experiments) for `experiment_ids`:
    unknown ids / known ids that are not a DE experiment of the organism."""
    cypher, params = build_de_table_qc_experiment_diagnostics(
        experiment_ids=experiment_ids, organism_name=organism_name)
    rows = conn.execute_query(cypher, **params)
    row = rows[0] if rows else {}
    nf = set(row.get("not_found_experiments") or [])
    nm = set(row.get("not_matched_experiments") or [])
    return ([e for e in experiment_ids if e in nf],
            [e for e in experiment_ids if e in nm and e not in nf])


@listify_bare_str
def de_table_qc(
    locus_tags: list[str],
    organism: str | None = None,
    experiment_ids: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    omics_type: list[str] | None = None,
    table_scope: list[str] | None = None,
    publication_dois: list[str] | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Check DE tables against target genes (presence only, never values).

    One organism per call. Scope = that organism's DE experiments, narrowed
    by `experiment_ids` and the filters. One row per experiment × time
    point (a "table"), sorted by experiment_id then timepoint_order. The
    envelope and `by_target` are computed from the whole scope before
    `offset` / `limit` page the rows, so `total_matching` is the row count.
    No row or envelope key carries a target's log2FC, p-value or
    expression status.

    `organism` is optional. Omitted, it is inferred from the known
    locus_tags. Given, every known locus_tag must belong to it. Unknown tags
    go to `not_found`; when every tag is unknown the call returns zero rows
    with `organism_name` None.

    Returns dict with keys: organism_name, total_matching, experiment_count,
    targets_found, by_data_caveat, by_fold_change_provenance,
    by_table_scope, by_omics_type, by_absent_gene_means,
    unreviewed_experiment_count, caveat_descriptions,
    provenance_descriptions, by_target,
    targets_never_reported, not_found, not_matched, not_found_experiments,
    not_matched_experiments, warnings, returned, truncated, offset, results.

    by_data_caveat: [{data_caveat, count}] and by_fold_change_provenance:
    [{fold_change_provenance, count}] count experiments; by_table_scope
    [{table_scope, count}], by_omics_type [{omics_type, count}] and
    by_absent_gene_means [{absent_gene_means, count}] count rows; all count
    desc. unreviewed_experiment_count: experiments in scope without a
    data_caveats_reviewed_on date. caveat_descriptions: {caveat: text} for
    each caveat present in scope ({} when none). provenance_descriptions:
    {fold_change_provenance: text} for each provenance value present in
    scope, computed_by_kg included ({} when none).
    by_target: every found target (no cap), each {locus_tag,
    tables_in_scope, tables_reported, tables_low_signal,
    tables_duplicated_with_paralog, tables_missing_with_reported_paralog},
    sorted by tables_reported asc, then the two paralog counts summed desc,
    then locus_tag. tables_low_signal is None when no table in scope has a
    low_signal_basis. targets_never_reported: found targets with no edge in
    any table in scope. not_found: tags with no Gene. not_matched: every
    found tag when the scope holds no table. not_found_experiments /
    not_matched_experiments: `experiment_ids` entries that are unknown /
    known but not a DE experiment of the organism ([] without
    experiment_ids). warnings: closed-vocabulary filter values matching
    nothing, the caveated experiments in scope, the experiments in scope
    whose values the KG changed from the paper
    (adjusted_p_value_is_significance_mark,
    significance_rule_differs_from_paper, sign_reversed_by_kg; never
    computed_by_kg alone; pointing at provenance_descriptions), tags
    differing from a real locus_tag only by case.

    Per row (compact): experiment_id, experiment_name, publication_doi,
    omics_type, table_scope, treatment_type, timepoint, timepoint_order,
    timepoint_hours, data_caveats, fold_change_provenance, fold_change_type,
    data_caveats_reviewed_on, reported_gene_count, negative_fraction,
    median_log2fc, max_abs_log2fc, large_fc_not_significant_count,
    extreme_fc_count, low_signal_count (None when the experiment has no
    low_signal_basis: not assessed, not zero), absent_gene_means,
    targets_total, targets_reported, targets_low_signal (None without
    low_signal_basis), paralog_identical_groups (connected groups of
    paralogs with identical log2FC and adjusted p-value at this time point,
    zero-fold-change ties excluded), absent_genes_with_reported_paralog
    (all_detected_genes tables only, else None), targets_duplicated_with_paralog,
    missing_targets_with_reported_paralog.
    Per row (verbose adds): data_notes, table_scope_detail,
    low_signal_basis, missing_targets, target_paralog_flags
    ([{locus_tag, paralog, kind}], kind 'duplicated' or 'collapsed'),
    paralog_identical_group_members (at most 20 groups),
    paralog_identical_group_members_truncated.

    absent_gene_means (what a missing gene means in that table):
    'not_detected', 'not_on_array', 'not_significant',
    'not_significant_or_not_on_array', 'not_significant_or_not_detected',
    'outside_published_subset', or 'unknown'.

    summary=True is sugar for limit=0: results is [], returned=0.

    Raises:
        ValueError: if locus_tags is empty; if `organism` matches no
            organism, several organisms, or a taxon without genes; if the
            known locus_tags span more than one organism (`organism`
            omitted); if a known locus_tag belongs to an organism other than
            `organism`.
    """
    if not locus_tags:
        raise ValueError(
            "locus_tags must not be empty. "
            "Use resolve_gene or genes_by_function to find locus_tags."
        )
    if summary:
        limit = 0
    # Empty list = no filter.
    experiment_ids = experiment_ids or None
    treatment_type = treatment_type or None
    background_factors = background_factors or None
    omics_type = omics_type or None
    table_scope = table_scope or None
    publication_dois = publication_dois or None
    conn = _default_conn(conn)

    warnings = _closed_vocab_warnings(
        conn, treatment_type=treatment_type,
        background_factors=background_factors, omics_type=omics_type,
        table_scope=table_scope,
    )

    # 1. Target resolution + organism gate (one organism per call).
    t_cypher, t_params = build_de_table_qc_targets(locus_tags=locus_tags)
    t_rows = conn.execute_query(t_cypher, **t_params)
    t_row = t_rows[0] if t_rows else {}
    not_found = list(t_row.get("not_found") or [])
    org_by_tag: dict[str, str] = {}
    for f in t_row.get("found") or []:
        org_by_tag.setdefault(f["locus_tag"], f.get("organism_name"))
    found = [lt for lt in dict.fromkeys(locus_tags) if lt in org_by_tag]

    if organism:
        organism_name = _validate_organism_inputs(organism, None, None, conn)
        foreign = [(lt, org_by_tag[lt]) for lt in found
                   if org_by_tag[lt] != organism_name]
        if foreign:
            raise ValueError(_foreign_locus_tags_message(
                organism_name, foreign,
                "de_table_qc checks one organism per call."))
    else:
        tags_by_org: dict[str, list[str]] = {}
        for lt in found:
            tags_by_org.setdefault(org_by_tag[lt], []).append(lt)
        if len(tags_by_org) > 1:
            named = "; ".join(
                f"{org}: {', '.join(tags)}"
                for org, tags in sorted(tags_by_org.items()))
            raise ValueError(
                f"locus_tags span multiple organisms ({named}) — "
                "de_table_qc checks one organism per call; call once per "
                "organism.")
        organism_name = next(iter(tags_by_org), None)

    warnings += _case_mismatch_warnings(conn, not_found)

    # 2. Scope + statistics + presence (one row per experiment × time point).
    main_rows: list[dict] = []
    if organism_name is not None and found:
        m_cypher, m_params = build_de_table_qc(
            locus_tags=found, organism_name=organism_name,
            experiment_ids=experiment_ids, treatment_type=treatment_type,
            background_factors=background_factors, omics_type=omics_type,
            table_scope=table_scope, publication_dois=publication_dois,
        )
        main_rows = [dict(r) for r in conn.execute_query(m_cypher, **m_params)]
    main_rows.sort(key=lambda r: (str(r.get("experiment_id")),
                                  r.get("timepoint_order") or 0))

    if experiment_ids:
        not_found_experiments, not_matched_experiments = (
            _dtq_experiment_diagnostics(conn, experiment_ids, organism_name))
    else:
        not_found_experiments, not_matched_experiments = [], []

    scoped_ids = list(dict.fromkeys(r["experiment_id"] for r in main_rows))

    # 3-5. Paralog hints over the scoped experiments (skipped on empty scope).
    pairs_by_key: dict[tuple, list[list[str]]] = {}
    paralog_hits: dict[str, dict[tuple, list[str]]] = {}
    absent_by_key: dict[tuple, int] = {}
    if scoped_ids:
        p_cypher, p_params = build_de_table_qc_identical_pairs(
            experiment_ids=scoped_ids)
        for r in conn.execute_query(p_cypher, **p_params):
            pairs_by_key[(r["experiment_id"], r["timepoint_order"])] = [
                list(p) for p in (r.get("identical_pairs") or [])]
        tp_cypher, tp_params = build_de_table_qc_target_paralogs(
            locus_tags=found, experiment_ids=scoped_ids)
        for r in conn.execute_query(tp_cypher, **tp_params):
            hits = paralog_hits.setdefault(r["locus_tag"], {})
            for h in r.get("paralog_hits") or []:
                if not h:
                    continue
                key = (h.get("experiment_id"), h.get("timepoint_order"))
                plist = hits.setdefault(key, [])
                if h.get("paralog") not in plist:
                    plist.append(h.get("paralog"))
        a_cypher, a_params = build_de_table_qc_absent_with_paralog(
            experiment_ids=scoped_ids)
        for r in conn.execute_query(a_cypher, **a_params):
            absent_by_key[(r["experiment_id"], r["timepoint_order"])] = (
                r.get("absent_genes_with_reported_paralog") or 0)

    found_set = set(found)
    any_basis = any(r.get("low_signal_basis") for r in main_rows)
    per_target = {lt: {
        "locus_tag": lt, "tables_in_scope": len(main_rows),
        "tables_reported": 0,
        "tables_low_signal": 0 if any_basis else None,
        "tables_duplicated_with_paralog": 0,
        "tables_missing_with_reported_paralog": 0,
    } for lt in found}

    results: list[dict] = []
    for raw in main_rows:
        key = (raw["experiment_id"], raw["timepoint_order"])
        reported = [lt for lt in dict.fromkeys(raw.get("reported_targets") or [])
                    if lt in found_set]
        reported_set = set(reported)
        missing = [lt for lt in found if lt not in reported_set]
        has_basis = bool(raw.get("low_signal_basis"))
        low_signal_set = set(raw.get("low_signal_targets") or []) & found_set
        pairs = pairs_by_key.get(key, [])
        groups = _union_find_groups(pairs)
        paired_partners: dict[str, list[str]] = {}
        for a, b in (p for p in pairs if len(p) == 2):
            paired_partners.setdefault(a, []).append(b)
            paired_partners.setdefault(b, []).append(a)
        duplicated = [lt for lt in reported if lt in paired_partners]
        collapsed = {
            lt: paralog_hits.get(lt, {}).get(key, []) for lt in missing
        }
        collapsed = {lt: ps for lt, ps in collapsed.items() if ps}

        for lt in reported:
            per_target[lt]["tables_reported"] += 1
        if any_basis:
            for lt in low_signal_set:
                per_target[lt]["tables_low_signal"] += 1
        for lt in duplicated:
            per_target[lt]["tables_duplicated_with_paralog"] += 1
        for lt in collapsed:
            per_target[lt]["tables_missing_with_reported_paralog"] += 1

        row = {
            "experiment_id": raw.get("experiment_id"),
            "experiment_name": raw.get("experiment_name"),
            "publication_doi": raw.get("publication_doi"),
            "omics_type": raw.get("omics_type"),
            "table_scope": raw.get("table_scope"),
            "treatment_type": raw.get("treatment_type"),
            "timepoint": raw.get("timepoint"),
            "timepoint_order": raw.get("timepoint_order"),
            "timepoint_hours": raw.get("timepoint_hours"),
            "data_caveats": raw.get("data_caveats"),
            "fold_change_provenance": raw.get("fold_change_provenance"),
            "fold_change_type": raw.get("fold_change_type"),
            "data_caveats_reviewed_on": raw.get("data_caveats_reviewed_on"),
            "reported_gene_count": raw.get("reported_gene_count"),
            "negative_fraction": raw.get("negative_fraction"),
            "median_log2fc": raw.get("median_log2fc"),
            "max_abs_log2fc": raw.get("max_abs_log2fc"),
            "large_fc_not_significant_count": raw.get(
                "large_fc_not_significant_count"),
            "extreme_fc_count": raw.get("extreme_fc_count"),
            "low_signal_count": (raw.get("low_signal_count_raw")
                                 if has_basis else None),
            "absent_gene_means": _ABSENT_GENE_MEANS.get(
                (raw.get("table_scope"), raw.get("omics_type")), "unknown"),
            "targets_total": len(found),
            "targets_reported": len(reported),
            "targets_low_signal": len(low_signal_set) if has_basis else None,
            "paralog_identical_groups": len(groups),
            "absent_genes_with_reported_paralog": (
                absent_by_key.get(key, 0)
                if raw.get("table_scope") == "all_detected_genes" else None),
            "targets_duplicated_with_paralog": len(duplicated),
            "missing_targets_with_reported_paralog": len(collapsed),
        }
        if verbose:
            flags = [
                {"locus_tag": lt, "paralog": p, "kind": "duplicated"}
                for lt in duplicated for p in paired_partners[lt]
            ] + [
                {"locus_tag": lt, "paralog": p, "kind": "collapsed"}
                for lt, ps in collapsed.items() for p in ps
            ]
            row.update({
                "data_notes": raw.get("data_notes"),
                "table_scope_detail": raw.get("table_scope_detail"),
                "low_signal_basis": raw.get("low_signal_basis"),
                "missing_targets": missing,
                "target_paralog_flags": flags,
                "paralog_identical_group_members": groups[:_DTQ_PARALOG_GROUP_CAP],
                "paralog_identical_group_members_truncated": (
                    len(groups) > _DTQ_PARALOG_GROUP_CAP),
            })
        results.append(row)

    # Envelope from the full scope (C7), then page.
    first_by_exp: dict[str, dict] = {}
    for r in results:
        first_by_exp.setdefault(r["experiment_id"], r)
    exps = list(first_by_exp.values())
    caveats_present = list(dict.fromkeys(
        c for e in exps for c in (e.get("data_caveats") or [])))
    caveat_descriptions: dict[str, str] = {}
    if caveats_present:
        descs = _read_vocab_values(
            conn, "Experiment", "data_caveats", "node")["value_descriptions"]
        caveat_descriptions = {
            c: descs[c] for c in sorted(caveats_present) if c in descs}
    # Own envelope already carries the meanings: point there, not at itself.
    _append_caveat_warning(warnings, _format_caveat_warning(
        [(e["experiment_id"], e.get("data_caveats") or []) for e in exps],
        pointer="caveat_descriptions"))
    provenance_present = list(dict.fromkeys(
        v for e in exps for v in (e.get("fold_change_provenance") or [])))
    provenance_descriptions: dict[str, str] = {}
    if provenance_present:
        pdescs = _read_vocab_values(
            conn, "Experiment", "fold_change_provenance",
            "node")["value_descriptions"]
        provenance_descriptions = {
            v: pdescs[v] for v in sorted(provenance_present) if v in pdescs}
    _append_caveat_warning(warnings, _format_provenance_warning(
        [(e["experiment_id"], e.get("fold_change_provenance") or [])
         for e in exps],
        pointer="provenance_descriptions"))

    by_target = sorted(
        per_target.values() if results else [],
        key=lambda t: (
            t["tables_reported"],
            -(t["tables_missing_with_reported_paralog"]
              + t["tables_duplicated_with_paralog"]),
            t["locus_tag"],
        ),
    )
    total = len(results)
    page = results[offset:] if limit is None else results[offset:offset + limit]
    return {
        "organism_name": organism_name,
        "total_matching": total,
        "experiment_count": len(exps),
        "targets_found": len(found),
        "by_data_caveat": _dtq_value_counts(
            [c for e in exps for c in (e.get("data_caveats") or [])],
            "data_caveat"),
        "by_fold_change_provenance": _dtq_value_counts(
            [v for e in exps for v in (e.get("fold_change_provenance") or [])],
            "fold_change_provenance"),
        "by_table_scope": _dtq_value_counts(
            [r["table_scope"] for r in results], "table_scope"),
        "by_omics_type": _dtq_value_counts(
            [r["omics_type"] for r in results], "omics_type"),
        "by_absent_gene_means": _dtq_value_counts(
            [r["absent_gene_means"] for r in results], "absent_gene_means"),
        "unreviewed_experiment_count": sum(
            1 for e in exps if not e.get("data_caveats_reviewed_on")),
        "caveat_descriptions": caveat_descriptions,
        "provenance_descriptions": provenance_descriptions,
        "by_target": by_target,
        "targets_never_reported": [
            lt for lt in found if results
            and per_target[lt]["tables_reported"] == 0],
        "not_found": not_found,
        "not_matched": list(found) if not results else [],
        "not_found_experiments": not_found_experiments,
        "not_matched_experiments": not_matched_experiments,
        "warnings": warnings,
        "returned": len(page),
        "truncated": total > offset + len(page),
        "offset": offset,
        "results": page,
    }


@listify_bare_str
def list_clustering_analyses(
    search_text: str | None = None,
    organism: str | None = None,
    cluster_type: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    omics_type: list[str] | None = None,
    publication_dois: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    analysis_ids: list[str] | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Browse, search, and filter clustering analyses.

    Returns dict with keys: total_entries, total_matching,
    by_organism, by_cluster_type, by_treatment_type, by_background_factors,
    by_omics_type, by_growth_phase, warnings, returned, offset, truncated,
    results.

    warnings: a closed-vocabulary filter value (cluster_type /
    treatment_type / background_factors / growth_phases / omics_type) not
    in the live vocabulary, or an organism that matches no OrganismTaxon.
    Advisory only — never changes which rows are returned.
    When search_text provided: adds score_max, score_median.
    Per result (compact): analysis_id, name, organism_name, cluster_method,
    cluster_type, cluster_count, total_gene_count, treatment_type,
    background_factors, omics_type, experiment_ids, clusters, score (when searching).
    Per result (verbose): adds treatment, light_condition, experimental_context.

    summary=True: results=[], summary fields only.

    growth_phases: if provided, restricts to analyses whose growth_phases
    array contains any of the specified values (case-insensitive).
    """
    search_text = _normalize_search_text(search_text)
    if search_text is not None and not search_text.strip():
        raise ValueError("search_text must not be empty.")
    if summary:
        limit = 0

    conn = _default_conn(conn)

    warnings = _closed_vocab_warnings(
        conn, cluster_type=cluster_type, treatment_type=treatment_type,
        background_factors=background_factors, growth_phases=growth_phases,
        omics_type=omics_type,
    )
    organism_names = _resolve_organism_filter(organism, conn)
    warnings += _organism_zero_match_warning(
        conn, organism, names=organism_names)

    filter_kwargs = dict(
        organism_names=organism_names, cluster_type=cluster_type,
        treatment_type=treatment_type, background_factors=background_factors,
        growth_phases=growth_phases,
        omics_type=omics_type, publication_doi=publication_dois,
        experiment_ids=experiment_ids, analysis_ids=analysis_ids,
    )

    effective_text = search_text

    # Summary query — always runs
    try:
        sum_cypher, sum_params = build_list_clustering_analyses_summary(
            search_text=effective_text, **filter_kwargs)
        raw_summary = conn.execute_query(sum_cypher, **sum_params)[0]
    except Neo4jClientError:
        if search_text is not None:
            logger.debug("list_clustering_analyses: Lucene parse error, retrying")
            effective_text = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
            sum_cypher, sum_params = build_list_clustering_analyses_summary(
                search_text=effective_text, **filter_kwargs)
            raw_summary = _run_fulltext(conn, sum_cypher, sum_params, effective_text)[0]
        else:
            raise

    total_matching = raw_summary["total_matching"]
    envelope = {
        "total_entries": raw_summary["total_entries"],
        "total_matching": total_matching,
        "by_organism": _rename_freq(raw_summary["by_organism"], "organism_name"),
        "by_cluster_type": _rename_freq(
            raw_summary["by_cluster_type"], "cluster_type"),
        "by_treatment_type": _rename_freq(
            raw_summary["by_treatment_type"], "treatment_type"),
        "by_background_factors": _rename_freq(
            raw_summary["by_background_factors"], "background_factor"),
        "by_omics_type": _rename_freq(raw_summary["by_omics_type"], "omics_type"),
        "by_growth_phase": _rename_freq(
            raw_summary.get("by_growth_phase", []), "growth_phase"),
        "warnings": warnings,
    }

    if search_text is not None:
        envelope["score_max"] = raw_summary.get("score_max")
        envelope["score_median"] = raw_summary.get("score_median")
    else:
        envelope["score_max"] = None
        envelope["score_median"] = None

    # Detail query — skip when limit=0
    if limit == 0:
        envelope["returned"] = 0
        envelope["offset"] = offset
        envelope["truncated"] = total_matching > 0
        envelope["results"] = []
        return envelope

    try:
        det_cypher, det_params = build_list_clustering_analyses(
            search_text=effective_text, **filter_kwargs,
            verbose=verbose, limit=limit, offset=offset)
        results = conn.execute_query(det_cypher, **det_params)
    except Neo4jClientError:
        if search_text is not None and effective_text == search_text:
            logger.debug("list_clustering_analyses detail: Lucene parse error, retrying")
            effective_text = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
            det_cypher, det_params = build_list_clustering_analyses(
                search_text=effective_text, **filter_kwargs,
                verbose=verbose, limit=limit, offset=offset)
            results = _run_fulltext(conn, det_cypher, det_params, effective_text)
        else:
            raise

    envelope["returned"] = len(results)
    envelope["offset"] = offset
    envelope["truncated"] = total_matching > offset + len(results)
    envelope["results"] = results
    return envelope


# Compact-row drop list for list_derived_metrics: fields that are either
# verbose-only detail (has_p_value, field_description, experiment_id,
# publication_doi) or duplicated in an envelope breakdown (compartment,
# omics_type, treatment_type, background_factors, growth_phases all have a
# `by_*` rollup). `unit` stays compact — a numeric `value` is unreadable
# without it. organism_name/rankable/value_kind/metric_type also stay
# compact — they're the row's own identity, not redundant. Dropped
# unconditionally from `results` rows when verbose=False. The Cypher
# builder still selects these columns regardless of `verbose` (only
# treatment/light_condition/experimental_context are builder-gated) — the
# strip happens here.
_LIST_DM_COMPACT_DROP = (
    "has_p_value",
    "field_description",
    "experiment_id",
    "publication_doi",
    "compartment",
    "omics_type",
    "treatment_type",
    "background_factors",
    "growth_phases",
)


@listify_bare_str
def list_derived_metrics(
    search_text: str | None = None,
    organism: str | None = None,
    metric_types: list[str] | None = None,
    value_kind: Literal["numeric", "boolean", "categorical"] | None = None,
    compartment: str | None = None,
    omics_type: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    publication_dois: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    derived_metric_ids: list[str] | None = None,
    rankable: bool | None = None,
    has_p_value: bool | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Browse, search, and filter DerivedMetric nodes.

    Returns dict with keys: total_entries, total_matching, by_organism,
    by_value_kind, by_metric_type, by_compartment, by_omics_type,
    by_treatment_type, by_background_factors, by_growth_phase, warnings,
    score_max, score_median, returned, offset, truncated, results.

    warnings: a closed-vocabulary filter value (compartment / omics_type /
    treatment_type / background_factors / growth_phases) not in the live
    vocabulary, or an organism that matches no OrganismTaxon. Advisory
    only — never changes which rows are returned.
    Per result (compact): derived_metric_id, name, metric_type, value_kind,
    rankable, organism_name, unit, total_gene_count, allowed_categories,
    score (when searching).
    Per result (verbose): adds has_p_value, field_description,
    experiment_id, publication_doi, compartment, omics_type, treatment_type,
    background_factors, growth_phases, treatment, light_condition,
    experimental_context.

    summary=True: results=[], summary fields only.
    """
    search_text = _normalize_search_text(search_text)
    if search_text is not None and not search_text.strip():
        raise ValueError("search_text must not be empty.")
    if summary:
        limit = 0

    conn = _default_conn(conn)

    warnings = _closed_vocab_warnings(
        conn, compartment=compartment, omics_type=omics_type,
        treatment_type=treatment_type, background_factors=background_factors,
        growth_phases=growth_phases,
    )
    organism_names = _resolve_organism_filter(organism, conn)
    warnings += _organism_zero_match_warning(
        conn, organism, names=organism_names)

    filter_kwargs = dict(
        organism_names=organism_names, metric_types=metric_types,
        value_kind=value_kind,
        compartment=compartment, omics_type=omics_type,
        treatment_type=treatment_type, background_factors=background_factors,
        growth_phases=growth_phases, publication_doi=publication_dois,
        experiment_ids=experiment_ids, derived_metric_ids=derived_metric_ids,
        rankable=rankable, has_p_value=has_p_value,
    )

    effective_text = search_text

    # Summary query — always runs
    try:
        sum_cypher, sum_params = build_list_derived_metrics_summary(
            search_text=effective_text, **filter_kwargs)
        raw_summary = conn.execute_query(sum_cypher, **sum_params)[0]
    except Neo4jClientError:
        if search_text is not None:
            logger.debug("list_derived_metrics: Lucene parse error, retrying")
            effective_text = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
            sum_cypher, sum_params = build_list_derived_metrics_summary(
                search_text=effective_text, **filter_kwargs)
            raw_summary = _run_fulltext(conn, sum_cypher, sum_params, effective_text)[0]
        else:
            raise

    total_matching = raw_summary["total_matching"]
    envelope = {
        "total_entries": raw_summary["total_entries"],
        "total_matching": total_matching,
        "by_organism": _rename_freq(raw_summary["by_organism"], "organism_name"),
        "by_value_kind": _rename_freq(raw_summary["by_value_kind"], "value_kind"),
        "by_metric_type": _rename_freq(raw_summary["by_metric_type"], "metric_type"),
        "by_compartment": _rename_freq(raw_summary["by_compartment"], "compartment"),
        "by_omics_type": _rename_freq(raw_summary["by_omics_type"], "omics_type"),
        "by_treatment_type": _rename_freq(
            raw_summary["by_treatment_type"], "treatment_type"),
        "by_background_factors": _rename_freq(
            raw_summary["by_background_factors"], "background_factor"),
        "by_growth_phase": _rename_freq(
            raw_summary.get("by_growth_phase", []), "growth_phase"),
        "warnings": warnings,
    }

    if search_text is not None:
        envelope["score_max"] = raw_summary.get("score_max")
        envelope["score_median"] = raw_summary.get("score_median")
    else:
        envelope["score_max"] = None
        envelope["score_median"] = None

    # Detail query — skip when limit=0
    if limit == 0:
        envelope["returned"] = 0
        envelope["offset"] = offset
        envelope["truncated"] = total_matching > 0
        envelope["results"] = []
        return envelope

    try:
        det_cypher, det_params = build_list_derived_metrics(
            search_text=effective_text, **filter_kwargs,
            verbose=verbose, limit=limit, offset=offset)
        results = conn.execute_query(det_cypher, **det_params)
    except Neo4jClientError:
        if search_text is not None and effective_text == search_text:
            logger.debug("list_derived_metrics detail: Lucene parse error, retrying")
            effective_text = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
            det_cypher, det_params = build_list_derived_metrics(
                search_text=effective_text, **filter_kwargs,
                verbose=verbose, limit=limit, offset=offset)
            results = _run_fulltext(conn, det_cypher, det_params, effective_text)
        else:
            raise

    if not verbose:
        results = [
            {k: v for k, v in row.items() if k not in _LIST_DM_COMPACT_DROP}
            for row in results
        ]

    envelope["returned"] = len(results)
    envelope["offset"] = offset
    envelope["truncated"] = total_matching > offset + len(results)
    envelope["results"] = results
    return envelope


@listify_bare_str
def gene_clusters_by_gene(
    locus_tags: list[str],
    organism: str | None = None,
    cluster_type: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    publication_dois: list[str] | None = None,
    analysis_ids: list[str] | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Gene-centric cluster lookup. One row per gene × cluster membership.

    `organism` is optional. Omitted, a batch may mix genes from several
    organisms; each gene answers for itself. Given, every known locus_tag
    must belong to it, and a tag from another organism raises ValueError.
    Unknown tags go to `not_found` either way.

    Returns dict with keys: total_matching, total_clusters,
    genes_with_clusters, genes_without_clusters,
    not_found, not_matched,
    by_cluster_type, by_treatment_type, by_background_factors, by_analysis,
    by_organism, warnings, returned, offset, truncated, results.

    by_organism: list of `{organism_name, count}` (rows per organism,
    count desc then name); `[]` when nothing matched.

    warnings: a closed-vocabulary filter value (cluster_type /
    treatment_type / background_factors) not in the live vocabulary, plus
    one per not_found locus_tag that differs only by case from a real
    Gene.locus_tag (locus_tags are never case-normalised).
    Advisory only — never changes which rows are returned.
    Per result (compact): locus_tag, gene_name, cluster_id, cluster_name,
    cluster_type, membership_score, analysis_id, analysis_name,
    treatment_type, background_factors.
    Per result (verbose): adds cluster_method, member_count,
    cluster_functional_description, cluster_expression_dynamics,
    cluster_temporal_pattern, treatment, light_condition,
    experimental_context, p_value, organism_name.

    summary=True: results=[], summary fields only.

    Raises:
        ValueError: if locus_tags is empty or None (checked first), if
            `organism` matches no organism or several, or if a locus_tag
            belongs to an organism other than `organism`.
    """
    if not locus_tags:
        raise ValueError("locus_tags must not be empty.")
    if summary:
        limit = 0

    conn = _default_conn(conn)

    # Organism is optional: given, every known tag must belong to it;
    # omitted, a mixed batch is a plain union of per-gene rows.
    if organism:
        _validate_locus_tags_in_organism(
            organism, locus_tags, conn,
            hint="Omit organism to query across organisms.",
        )

    warnings = _closed_vocab_warnings(
        conn, cluster_type=cluster_type, treatment_type=treatment_type,
        background_factors=background_factors,
    )

    filter_kwargs = dict(
        cluster_type=cluster_type, treatment_type=treatment_type,
        background_factors=background_factors,
        publication_doi=publication_dois,
        analysis_ids=analysis_ids,
    )

    # Summary query — always runs
    sum_cypher, sum_params = build_gene_clusters_by_gene_summary(
        locus_tags=locus_tags, **filter_kwargs)
    raw_summary = conn.execute_query(sum_cypher, **sum_params)[0]

    total_matching = raw_summary["total_matching"]
    envelope = {
        "total_matching": total_matching,
        "total_clusters": raw_summary["total_clusters"],
        "genes_with_clusters": raw_summary["genes_with_clusters"],
        "genes_without_clusters": raw_summary["genes_without_clusters"],
        "not_found": raw_summary["not_found"],
        "not_matched": raw_summary["not_matched"],
        "by_cluster_type": _rename_freq(
            raw_summary["by_cluster_type"], "cluster_type"),
        "by_treatment_type": _rename_freq(
            raw_summary["by_treatment_type"], "treatment_type"),
        "by_background_factors": _rename_freq(
            raw_summary["by_background_factors"], "background_factor"),
        "by_analysis": _rename_freq(
            raw_summary["by_analysis"], "analysis_id"),
        "by_organism": _by_organism_counts(raw_summary),
        "warnings": warnings + _case_mismatch_warnings(conn, raw_summary["not_found"]),
    }

    # Detail query — skip when limit=0
    if limit == 0:
        envelope["returned"] = 0
        envelope["offset"] = offset
        envelope["truncated"] = total_matching > 0
        envelope["results"] = []
        return envelope

    det_cypher, det_params = build_gene_clusters_by_gene(
        locus_tags=locus_tags, **filter_kwargs,
        verbose=verbose, limit=limit, offset=offset)
    results = conn.execute_query(det_cypher, **det_params)

    envelope["returned"] = len(results)
    envelope["offset"] = offset
    envelope["truncated"] = total_matching > offset + len(results)
    envelope["results"] = results
    return envelope


@listify_bare_str
def gene_derived_metrics(
    locus_tags: list[str],
    organism: str | None = None,
    metric_types: list[str] | None = None,
    value_kind: Literal["numeric", "boolean", "categorical"] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    publication_dois: list[str] | None = None,
    derived_metric_ids: list[str] | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Gene-centric DerivedMetric lookup. One row per gene × metric.

    `organism` is optional. Omitted, a batch may mix genes from several
    organisms; each gene answers for itself. Given, every known locus_tag
    must belong to it, and a tag from another organism raises ValueError.
    Unknown tags go to `not_found` either way.

    Returns dict with keys: total_matching, total_derived_metrics,
    genes_with_metrics, genes_without_metrics, not_found, not_matched,
    by_value_kind, by_metric_type, by_metric, by_compartment,
    by_treatment_type, by_background_factors, by_publication, by_organism,
    warnings, returned, offset, truncated, results.

    by_organism: list of `{organism_name, count}` (rows per organism,
    count desc then name); `[]` when nothing matched.

    warnings: a closed-vocabulary filter value (compartment /
    treatment_type / background_factors) not in the live vocabulary, plus
    one per not_found locus_tag that differs only by case from a real
    Gene.locus_tag (locus_tags are never case-normalised). When both
    `value_kind` and (`derived_metric_ids` or `metric_types`) are given
    and an id/metric_type actually exists as a DIFFERENT kind, adds
    `"<id> exists as value_kind=<kind> — use genes_by_<kind>_metric"` —
    those ids/metric_types still land in `not_matched` (kind mismatch is
    already one of its causes), the warning just names why.
    Advisory only — never changes which rows are returned.
    Per result (compact, 13 Pydantic fields; 11 emitted by Cypher in the
    current KG): locus_tag, gene_name, derived_metric_id, value_kind, name,
    value, rankable, has_p_value, rank_by_metric, metric_percentile,
    metric_bucket, adjusted_p_value (None), significant (None).
    Per result (verbose adds, 13 Pydantic; 12 emitted): metric_type,
    field_description, unit, allowed_categories, compartment,
    treatment_type, background_factors, publication_doi, treatment,
    light_condition, experimental_context, organism_name, p_value (None).

    summary=True: results=[], summary fields only.

    Raises:
        ValueError: if locus_tags is empty or None (checked first), if
            `organism` matches no organism or several, or if a locus_tag
            belongs to an organism other than `organism`.
    """
    if not locus_tags:
        raise ValueError("locus_tags must not be empty.")
    if summary:
        limit = 0

    conn = _default_conn(conn)

    # Organism is optional: given, every known tag must belong to it;
    # omitted, a mixed batch is a plain union of per-gene rows.
    if organism:
        _validate_locus_tags_in_organism(
            organism, locus_tags, conn,
            hint="Omit organism to query across organisms.",
        )

    warnings = _closed_vocab_warnings(
        conn, compartment=compartment, treatment_type=treatment_type,
        background_factors=background_factors,
    )

    # Sibling-tool warning: value_kind filter conflicts with the actual
    # kind of a requested id/metric_type (llm-review 2b.3). Kind-agnostic
    # lookup — independent of whether the DM touches these locus_tags;
    # `not_matched` already captures the kind-mismatch exclusion itself.
    if value_kind and (derived_metric_ids or metric_types):
        lookup_cypher, lookup_params = build_derived_metric_kind_lookup(
            derived_metric_ids=derived_metric_ids, metric_types=metric_types,
        )
        kind_rows = conn.execute_query(lookup_cypher, **lookup_params)
        if derived_metric_ids:
            requested_ids = set(derived_metric_ids)
            for row in kind_rows:
                if (row["derived_metric_id"] in requested_ids
                        and row["value_kind"] != value_kind):
                    warnings.append(
                        f"{row['derived_metric_id']} exists as "
                        f"value_kind={row['value_kind']} — use "
                        f"genes_by_{row['value_kind']}_metric"
                    )
        if metric_types:
            kinds_by_mt: dict[str, set[str]] = {}
            for row in kind_rows:
                if row["metric_type"] in metric_types:
                    kinds_by_mt.setdefault(
                        row["metric_type"], set()).add(row["value_kind"])
            for mt in metric_types:
                kinds = kinds_by_mt.get(mt)
                if kinds and value_kind not in kinds:
                    other_kind = sorted(kinds)[0]
                    warnings.append(
                        f"{mt} exists as value_kind={other_kind} — use "
                        f"genes_by_{other_kind}_metric"
                    )

    filter_kwargs = dict(
        metric_types=metric_types, value_kind=value_kind,
        compartment=compartment, treatment_type=treatment_type,
        background_factors=background_factors,
        publication_doi=publication_dois,
        derived_metric_ids=derived_metric_ids,
    )

    # Summary query — always runs
    sum_cypher, sum_params = build_gene_derived_metrics_summary(
        locus_tags=locus_tags, **filter_kwargs)
    raw_summary = conn.execute_query(sum_cypher, **sum_params)[0]

    total_matching = raw_summary["total_matching"]

    # by_metric is already shaped — sort by count desc, ties by
    # derived_metric_id (collect order is storage order); no rename
    by_metric = sorted(
        raw_summary["by_metric"],
        key=lambda x: (-x["count"], x["derived_metric_id"]))

    envelope = {
        "total_matching": total_matching,
        "total_derived_metrics": raw_summary["total_derived_metrics"],
        "genes_with_metrics": raw_summary["genes_with_metrics"],
        "genes_without_metrics": raw_summary["genes_without_metrics"],
        "not_found": raw_summary["not_found"],
        "not_matched": raw_summary["not_matched"],
        "by_value_kind": _rename_freq(
            raw_summary["by_value_kind"], "value_kind"),
        "by_metric_type": _rename_freq(
            raw_summary["by_metric_type"], "metric_type"),
        "by_metric": by_metric,
        "by_compartment": _rename_freq(
            raw_summary["by_compartment"], "compartment"),
        "by_treatment_type": _rename_freq(
            raw_summary["by_treatment_type"], "treatment_type"),
        "by_background_factors": _rename_freq(
            raw_summary["by_background_factors"], "background_factor"),
        "by_publication": _rename_freq(
            raw_summary["by_publication"], "publication_doi"),
        "by_organism": _by_organism_counts(raw_summary),
        "warnings": warnings + _case_mismatch_warnings(conn, raw_summary["not_found"]),
    }

    # Detail query — skip when limit=0
    if limit == 0:
        envelope["returned"] = 0
        envelope["offset"] = offset
        envelope["truncated"] = total_matching > 0
        envelope["results"] = []
        return envelope

    det_cypher, det_params = build_gene_derived_metrics(
        locus_tags=locus_tags, **filter_kwargs,
        verbose=verbose, limit=limit, offset=offset)
    results = conn.execute_query(det_cypher, **det_params)

    envelope["returned"] = len(results)
    envelope["offset"] = offset
    envelope["truncated"] = total_matching > offset + len(results)
    envelope["results"] = results
    return envelope


# Compact-row drop list for the three genes_by_{numeric,boolean,categorical}
# _metric drill-downs (llm-review 2b.2 Task 5). These 5 fields are
# metric-level facts constant across every gene row sharing the same
# derived_metric_id — they duplicate the per-metric `by_metric[]` envelope
# entry — so they are dropped unconditionally from `results` rows when
# verbose=False. Per-gene fields (gene_category, product, ...) are NOT in
# this set — they vary row to row and are neither parent-constant nor
# verbose-only. The detail query builders return these columns
# unconditionally (not gated on their own `verbose` arg); the strip
# happens here at the api layer.
_DM_COMPACT_DROP = (
    "name",
    "value_kind",
    "rankable",
    "has_p_value",
    "organism_name",
)


@listify_bare_str
def genes_by_numeric_metric(
    derived_metric_ids: list[str] | None = None,
    metric_types: list[str] | None = None,
    organism: str | None = None,
    locus_tags: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    publication_dois: list[str] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    min_value: float | None = None,
    max_value: float | None = None,
    min_percentile: float | None = None,
    max_percentile: float | None = None,
    metric_bucket: list[str] | None = None,
    max_rank: int | None = None,
    significant_only: bool = False,
    max_adjusted_p_value: float | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Numeric DerivedMetric drill-down. Cross-organism by design.

    3-query orchestration:
      1. diagnostics — resolve selection, fetch gate states.
      2. (api/ validates) — value_kind=='numeric' check; rankable /
         has_p_value gate compat; build excluded_derived_metrics + warnings.
      3. summary — aggregations over surviving DM ID list (always runs).
      4. detail — rows; skipped when limit==0.

    Selection is mutually exclusive: pass exactly one of
    `derived_metric_ids` or `metric_types`.

    Returns dict with keys: total_matching, total_derived_metrics,
    total_genes, by_organism, by_compartment, by_publication,
    by_experiment, by_metric, top_categories, genes_per_metric_max,
    genes_per_metric_median, not_found_ids, not_matched_ids,
    not_found_metric_types, not_matched_metric_types,
    not_matched_organism, excluded_derived_metrics, warnings,
    returned, offset, truncated, results.
    warnings also carries: a closed-vocabulary filter value (compartment /
    treatment_type / background_factors / growth_phases) not in the live
    vocabulary, and an `organism` that matches no OrganismTaxon at all
    (distinct from `not_matched_organism`, which means the organism exists
    but the selected DMs have no edges in it).
    Per result (compact, 9 cols): locus_tag, gene_name, product,
    gene_category, derived_metric_id, value, rank_by_metric,
    metric_percentile, metric_bucket.
    Per result (verbose adds, 18 cols): name, value_kind, rankable,
    has_p_value, organism_name (all also in `by_metric` / `by_organism`),
    metric_type, field_description, unit, compartment, experiment_id,
    publication_doi, treatment_type, background_factors, treatment,
    light_condition, experimental_context, gene_function_description,
    gene_summary.

    summary=True: results=[], summary fields only.

    Raises:
        ValueError: derived_metric_ids+metric_types both/neither set;
                    rankable-gated filter used and ALL selected DMs
                    rankable=False;
                    has_p_value-gated filter used and ALL selected DMs
                    has_p_value=False.
    """
    # 1. Mutual exclusion check
    if derived_metric_ids is not None and metric_types is not None:
        raise ValueError(
            "provide one of derived_metric_ids or metric_types, not both")
    if derived_metric_ids is None and metric_types is None:
        raise ValueError(
            "must provide one of derived_metric_ids or metric_types")

    # 2. summary=True shortcut
    if summary:
        limit = 0

    conn = _default_conn(conn)

    # 3. Q1: diagnostics (kind- and organism-agnostic — see builder docstring)
    diag_cypher, diag_params = build_genes_by_numeric_metric_diagnostics(
        derived_metric_ids=derived_metric_ids,
        metric_types=metric_types,
        experiment_ids=experiment_ids,
        publication_doi=publication_dois,
        compartment=compartment,
        treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases,
    )
    diagnostics_raw = conn.execute_query(diag_cypher, **diag_params)

    # 4. Partition by value_kind: not_found_* (absent entirely) vs
    #    not_matched_* (exists, wrong kind — sibling warning) vs
    #    correct-kind survivors.
    (
        diagnostics, not_found_ids, not_matched_ids_kind,
        not_found_metric_types, not_matched_metric_types_kind, kind_warnings,
    ) = _classify_dm_kind_mismatch(
        diagnostics_raw, "numeric", derived_metric_ids, metric_types,
    )

    excluded_derived_metrics: list[dict] = []
    warnings: list[str] = _closed_vocab_warnings(
        conn, compartment=compartment, treatment_type=treatment_type,
        background_factors=background_factors, growth_phases=growth_phases,
    )
    organism_names = _resolve_organism_filter(organism, conn)
    warnings += _organism_zero_match_warning(
        conn, organism, names=organism_names)
    warnings += kind_warnings

    # 4b. Partition correct-kind survivors by organism.
    diagnostics, not_matched_organism, organism_warnings = (
        _classify_dm_organism_mismatch(diagnostics, organism, organism_names)
    )
    warnings += organism_warnings

    # 5. Validate rankable gate
    rankable_filters = {
        "min_percentile": min_percentile,
        "max_percentile": max_percentile,
        "metric_bucket": metric_bucket,
        "max_rank": max_rank,
    }
    triggered_rank = [
        name for name, val in rankable_filters.items() if val is not None
    ]
    if triggered_rank:
        rankable_dms = [d for d in diagnostics if d["rankable"]]
        non_rankable_dms = [d for d in diagnostics if not d["rankable"]]
        if not diagnostics:
            # Nothing survived diagnostic scoping — fall through; summary
            # will be empty.
            pass
        elif not rankable_dms and non_rankable_dms:
            non_rankable_repr = [
                f"{d['derived_metric_id']} (rankable=False)"
                for d in non_rankable_dms
            ]
            raise ValueError(
                f"All {len(non_rankable_dms)} selected DMs are non-rankable; "
                f"cannot apply rankable-gated filter(s) {triggered_rank}. "
                f"Selected DMs: {non_rankable_repr}. "
                f"Inspect rankable=true DMs via "
                f"list_derived_metrics(value_kind='numeric', rankable=True)."
            )
        elif non_rankable_dms:
            filter_label = ", ".join(f"`{f}`" for f in triggered_rank)
            for d in non_rankable_dms:
                excluded_derived_metrics.append({
                    "derived_metric_id": d["derived_metric_id"],
                    "metric_type": d["metric_type"],
                    "rankable": False,
                    "has_p_value": d["has_p_value"],
                    "reason": (
                        f"non-rankable; {filter_label} filter does not apply"
                    ),
                })
            mt_list = ", ".join(d["metric_type"] for d in non_rankable_dms)
            warnings.append(
                f"{len(non_rankable_dms)} non-rankable DM(s) excluded by "
                f"{filter_label} filter ({mt_list})"
            )

    # 6. Validate has_p_value gate
    pval_filters = {
        "significant_only": significant_only if significant_only else None,
        "max_adjusted_p_value": max_adjusted_p_value,
    }
    triggered_pval = [
        name for name, val in pval_filters.items() if val is not None
    ]
    if triggered_pval:
        excluded_set_for_pval = {
            x["derived_metric_id"] for x in excluded_derived_metrics
        }
        pval_dms = [
            d for d in diagnostics
            if d["has_p_value"]
            and d["derived_metric_id"] not in excluded_set_for_pval
        ]
        non_pval_dms = [
            d for d in diagnostics
            if not d["has_p_value"]
            and d["derived_metric_id"] not in excluded_set_for_pval
        ]
        if not diagnostics:
            pass
        elif not pval_dms and non_pval_dms:
            raise ValueError(
                f"All {len(non_pval_dms)} selected DMs have "
                f"has_p_value=False; cannot apply has_p_value-gated "
                f"filter(s) {triggered_pval}. No numeric DM in the current "
                f"KG has p-values. Inspect has_p_value=true DMs via "
                f"list_derived_metrics(has_p_value=True)."
            )
        elif non_pval_dms:
            filter_label = ", ".join(f"`{f}`" for f in triggered_pval)
            for d in non_pval_dms:
                excluded_derived_metrics.append({
                    "derived_metric_id": d["derived_metric_id"],
                    "metric_type": d["metric_type"],
                    "rankable": d["rankable"],
                    "has_p_value": False,
                    "reason": (
                        f"has_p_value=False; {filter_label} filter does "
                        f"not apply"
                    ),
                })
            mt_list = ", ".join(d["metric_type"] for d in non_pval_dms)
            warnings.append(
                f"{len(non_pval_dms)} has_p_value=False DM(s) excluded by "
                f"{filter_label} filter ({mt_list})"
            )

    # 7. Build surviving DM ID list (post-gate)
    excluded_set = {x["derived_metric_id"] for x in excluded_derived_metrics}
    surviving = [
        d["derived_metric_id"]
        for d in diagnostics
        if d["derived_metric_id"] not in excluded_set
    ]

    # Defensive: if everything got soft-excluded, return empty envelope
    # without calling summary/detail (which require non-empty list).
    if not surviving:
        return {
            "total_matching": 0,
            "total_derived_metrics": 0,
            "total_genes": 0,
            "by_organism": [],
            "by_compartment": [],
            "by_publication": [],
            "by_experiment": [],
            "by_metric": [],
            "top_categories": [],
            "genes_per_metric_max": 0,
            "genes_per_metric_median": 0.0,
            "not_found_ids": not_found_ids,
            "not_matched_ids": not_matched_ids_kind,
            "not_found_metric_types": not_found_metric_types,
            "not_matched_metric_types": not_matched_metric_types_kind,
            "not_matched_organism": not_matched_organism,
            "excluded_derived_metrics": excluded_derived_metrics,
            "warnings": warnings,
            "returned": 0,
            "offset": offset,
            "truncated": False,
            "results": [],
        }

    # 8. Q2: summary (always runs)
    sum_cypher, sum_params = build_genes_by_numeric_metric_summary(
        derived_metric_ids=surviving,
        locus_tags=locus_tags,
        min_value=min_value, max_value=max_value,
        min_percentile=min_percentile, max_percentile=max_percentile,
        bucket=metric_bucket, max_rank=max_rank,
    )
    sum_rows = conn.execute_query(sum_cypher, **sum_params)
    sum_row = sum_rows[0] if sum_rows else {}

    # 9. Frequency-list rename + post-processing
    by_organism = _rename_freq(
        sum_row.get("by_organism", []), "organism_name")
    by_compartment = _rename_freq(
        sum_row.get("by_compartment", []), "compartment")
    by_publication = _rename_freq(
        sum_row.get("by_publication", []), "publication_doi")
    by_experiment = _rename_freq(
        sum_row.get("by_experiment", []), "experiment_id")
    top_categories = _rename_freq(
        sum_row.get("top_categories_raw", []), "gene_category")[:5]

    # by_metric is already shaped — sort by count desc
    by_metric = sorted(
        sum_row.get("by_metric", []),
        key=lambda x: x["count"],
        reverse=True,
    )

    # 10. Compute not_matched_ids / not_matched_metric_types (zero-genes
    #     reason) and merge with the kind-mismatch buckets from step 4.
    contributed_ids = {entry["derived_metric_id"] for entry in by_metric}
    not_matched_ids_all = (set(surviving) - contributed_ids) | set(
        not_matched_ids_kind)
    not_matched_ids = [
        x for x in (derived_metric_ids or []) if x in not_matched_ids_all
    ]

    not_matched_metric_types_all = set(not_matched_metric_types_kind)
    if metric_types:
        for mt in metric_types:
            dm_ids_for_mt = [
                d["derived_metric_id"]
                for d in diagnostics
                if d["metric_type"] == mt
            ]
            if not dm_ids_for_mt:
                continue  # already in not_found_metric_types / kind-mismatch
            if all(
                d_id in excluded_set or d_id in not_matched_ids_all
                for d_id in dm_ids_for_mt
            ):
                not_matched_metric_types_all.add(mt)
    not_matched_metric_types = [
        mt for mt in (metric_types or []) if mt in not_matched_metric_types_all
    ]

    # not_matched_organism already computed in step 4b (pre-summary) —
    # `diagnostics` here is already organism-filtered, so by_organism can
    # never disagree with it.

    # 11. Q3: detail (skip when limit=0)
    results: list[dict] = []
    if limit != 0:
        det_cypher, det_params = build_genes_by_numeric_metric(
            derived_metric_ids=surviving,
            locus_tags=locus_tags,
            min_value=min_value, max_value=max_value,
            min_percentile=min_percentile, max_percentile=max_percentile,
            bucket=metric_bucket, max_rank=max_rank,
            verbose=verbose, limit=limit, offset=offset,
        )
        results = conn.execute_query(det_cypher, **det_params)
        if not verbose:
            results = [
                {k: v for k, v in row.items() if k not in _DM_COMPACT_DROP}
                for row in results
            ]

    # 12. Build envelope
    total_matching = sum_row.get("total_matching", 0)
    returned = len(results)
    truncated = total_matching > offset + returned

    return {
        "total_matching": total_matching,
        "total_derived_metrics": sum_row.get("total_derived_metrics", 0),
        "total_genes": sum_row.get("total_genes", 0),
        "by_organism": by_organism,
        "by_compartment": by_compartment,
        "by_publication": by_publication,
        "by_experiment": by_experiment,
        "by_metric": by_metric,
        "top_categories": top_categories,
        "genes_per_metric_max": sum_row.get("genes_per_metric_max", 0) or 0,
        "genes_per_metric_median": (
            sum_row.get("genes_per_metric_median", 0.0) or 0.0
        ),
        "not_found_ids": not_found_ids,
        "not_matched_ids": not_matched_ids,
        "not_found_metric_types": not_found_metric_types,
        "not_matched_metric_types": not_matched_metric_types,
        "not_matched_organism": not_matched_organism,
        "excluded_derived_metrics": excluded_derived_metrics,
        "warnings": warnings,
        "returned": returned,
        "offset": offset,
        "truncated": truncated,
        "results": results,
    }


@listify_bare_str
def genes_by_boolean_metric(
    derived_metric_ids: list[str] | None = None,
    metric_types: list[str] | None = None,
    organism: str | None = None,
    locus_tags: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    publication_dois: list[str] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    flag_value: bool | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Boolean DerivedMetric drill-down. Cross-organism by design.

    3-query orchestration:
      1. diagnostics — resolve selection against scoping filters only
         (kind- and organism-agnostic); a wrong-kind id/metric_type
         surfaces in `not_matched_ids` / `not_matched_metric_types` with
         a sibling-tool warning naming the actual kind, an id/metric_type
         absent entirely surfaces in `not_found_ids` /
         `not_found_metric_types`, and a correct-kind DM outside the
         requested `organism` surfaces via `not_matched_organism`.
      2. summary — aggregations over surviving DM ID list (always runs).
      3. detail — rows; skipped when limit==0.

    Selection is mutually exclusive: pass exactly one of
    `derived_metric_ids` or `metric_types`. No rankable / has_p_value
    gates exist for boolean DMs, so `excluded_derived_metrics` is always
    returned as `[]` (kept for envelope-shape consistency with
    genes_by_numeric_metric); `warnings` still carries closed-vocabulary
    (compartment / treatment_type / background_factors / growth_phases),
    organism-existence, and kind-mismatch notices.

    `flag_value=False` against a DM that stores no `not_flagged` edges (11 of
    27 boolean DMs are positive-only) keeps that DM's `by_metric` row
    (count / false_count both 0 — the DM isn't dropped from the
    envelope) and appends a warning pointing at `by_metric[*].false_count`.

    Returns dict with keys: total_matching, total_derived_metrics,
    total_genes, by_organism, by_compartment, by_publication,
    by_experiment, by_value, by_metric, top_categories,
    genes_per_metric_max, genes_per_metric_median, not_found_ids,
    not_matched_ids, not_found_metric_types, not_matched_metric_types,
    not_matched_organism, excluded_derived_metrics (always []),
    warnings, returned, offset, truncated, results.
    Per result (compact, 6 cols): locus_tag, gene_name, product,
    gene_category, derived_metric_id, value.
    Per result (verbose adds, 18 cols): name, value_kind, rankable,
    has_p_value, organism_name (all also in `by_metric` / `by_organism`),
    metric_type, field_description, unit, compartment, experiment_id,
    publication_doi, treatment_type, background_factors, treatment,
    light_condition, experimental_context, gene_function_description,
    gene_summary.

    summary=True: results=[], summary fields only.

    Raises:
        ValueError: derived_metric_ids+metric_types both/neither set.
    """
    # 1. Mutual exclusion check
    if derived_metric_ids is not None and metric_types is not None:
        raise ValueError(
            "provide one of derived_metric_ids or metric_types, not both")
    if derived_metric_ids is None and metric_types is None:
        raise ValueError(
            "must provide one of derived_metric_ids or metric_types")

    # 2. summary=True shortcut
    if summary:
        limit = 0

    conn = _default_conn(conn)

    # 3. Q1: diagnostics (kind- and organism-agnostic)
    diag_cypher, diag_params = build_genes_by_boolean_metric_diagnostics(
        derived_metric_ids=derived_metric_ids,
        metric_types=metric_types,
        experiment_ids=experiment_ids,
        publication_doi=publication_dois,
        compartment=compartment,
        treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases,
    )
    diagnostics_raw = conn.execute_query(diag_cypher, **diag_params)

    # 4. Partition by value_kind, then by organism.
    (
        diagnostics, not_found_ids, not_matched_ids_kind,
        not_found_metric_types, not_matched_metric_types_kind, kind_warnings,
    ) = _classify_dm_kind_mismatch(
        diagnostics_raw, "boolean", derived_metric_ids, metric_types,
    )

    # No rankable / has_p_value gates exist for boolean DMs, so
    # excluded_derived_metrics stays empty; warnings still carries
    # closed-vocabulary / organism-existence / kind-mismatch notices
    # (llm-review 2b.3).
    warnings: list[str] = _closed_vocab_warnings(
        conn, compartment=compartment, treatment_type=treatment_type,
        background_factors=background_factors, growth_phases=growth_phases,
    )
    organism_names = _resolve_organism_filter(organism, conn)
    warnings += _organism_zero_match_warning(
        conn, organism, names=organism_names)
    warnings += kind_warnings

    diagnostics, not_matched_organism, organism_warnings = (
        _classify_dm_organism_mismatch(diagnostics, organism, organism_names)
    )
    warnings += organism_warnings

    # 5. No gate validation for boolean — excluded_derived_metrics always
    #    empty. Surviving = all kind-/organism-correct diagnostics survivors.
    surviving = [d["derived_metric_id"] for d in diagnostics]

    # 6. Defensive: if everything got filtered out at diagnostics, skip
    #    summary/detail (Cypher's `IN $derived_metric_ids` would receive
    #    an empty list).
    if not surviving:
        return {
            "total_matching": 0,
            "total_derived_metrics": 0,
            "total_genes": 0,
            "by_organism": [],
            "by_compartment": [],
            "by_publication": [],
            "by_experiment": [],
            "by_value": [],
            "by_metric": [],
            "top_categories": [],
            "genes_per_metric_max": 0,
            "genes_per_metric_median": 0.0,
            "not_found_ids": not_found_ids,
            "not_matched_ids": not_matched_ids_kind,
            "not_found_metric_types": not_found_metric_types,
            "not_matched_metric_types": not_matched_metric_types_kind,
            "not_matched_organism": not_matched_organism,
            "excluded_derived_metrics": [],
            "warnings": warnings,
            "returned": 0,
            "offset": offset,
            "truncated": False,
            "results": [],
        }

    # 7. Q2: summary (always runs)
    sum_cypher, sum_params = build_genes_by_boolean_metric_summary(
        derived_metric_ids=surviving,
        locus_tags=locus_tags,
        flag=flag_value,
    )
    sum_rows = conn.execute_query(sum_cypher, **sum_params)
    sum_row = sum_rows[0] if sum_rows else {}

    # 8. Frequency-list rename + post-processing
    by_organism = _rename_freq(
        sum_row.get("by_organism", []), "organism_name")
    by_compartment = _rename_freq(
        sum_row.get("by_compartment", []), "compartment")
    by_publication = _rename_freq(
        sum_row.get("by_publication", []), "publication_doi")
    by_experiment = _rename_freq(
        sum_row.get("by_experiment", []), "experiment_id")
    by_value = _rename_freq(sum_row.get("by_value", []), "value")
    top_categories = _rename_freq(
        sum_row.get("top_categories_raw", []), "gene_category")[:5]

    # by_metric: per-DM scalar rollups (true_count / false_count /
    # dm_*_count are scalars, not freq lists — no nested rename). A
    # positive-only DM under flag_value=False keeps its row here (count=0,
    # false_count=0 — the builder no longer hard-filters `flag` at
    # MATCH time) rather than vanishing from the envelope.
    by_metric = sorted(
        sum_row.get("by_metric", []),
        key=lambda x: x["count"],
        reverse=True,
    )
    if flag_value is False:
        for entry in by_metric:
            if not entry.get("dm_false_count"):
                warnings.append(
                    f"{entry['derived_metric_id']} stores positive flags "
                    f"only — flag_value=False cannot match; read "
                    f"by_metric[*].false_count"
                )

    # 9. Compute not_matched_ids / not_matched_metric_types (zero-genes
    #    reason) and merge with the kind-mismatch buckets from step 4.
    contributed_ids = {entry["derived_metric_id"] for entry in by_metric}
    not_matched_ids_all = (set(surviving) - contributed_ids) | set(
        not_matched_ids_kind)
    not_matched_ids = [
        x for x in (derived_metric_ids or []) if x in not_matched_ids_all
    ]

    not_matched_metric_types_all = set(not_matched_metric_types_kind)
    if metric_types:
        for mt in metric_types:
            dm_ids_for_mt = [
                d["derived_metric_id"]
                for d in diagnostics
                if d["metric_type"] == mt
            ]
            if not dm_ids_for_mt:
                continue  # already in not_found_metric_types / kind-mismatch
            if all(d_id in not_matched_ids_all for d_id in dm_ids_for_mt):
                not_matched_metric_types_all.add(mt)
    not_matched_metric_types = [
        mt for mt in (metric_types or []) if mt in not_matched_metric_types_all
    ]

    # not_matched_organism already computed in step 4 (pre-summary).

    # 10. Q3: detail (skip when limit=0)
    results: list[dict] = []
    if limit != 0:
        det_cypher, det_params = build_genes_by_boolean_metric(
            derived_metric_ids=surviving,
            locus_tags=locus_tags,
            flag=flag_value,
            verbose=verbose, limit=limit, offset=offset,
        )
        results = conn.execute_query(det_cypher, **det_params)
        if not verbose:
            results = [
                {k: v for k, v in row.items() if k not in _DM_COMPACT_DROP}
                for row in results
            ]

    # 11. Build envelope
    total_matching = sum_row.get("total_matching", 0)
    returned = len(results)
    truncated = total_matching > offset + returned

    return {
        "total_matching": total_matching,
        "total_derived_metrics": sum_row.get("total_derived_metrics", 0),
        "total_genes": sum_row.get("total_genes", 0),
        "by_organism": by_organism,
        "by_compartment": by_compartment,
        "by_publication": by_publication,
        "by_experiment": by_experiment,
        "by_value": by_value,
        "by_metric": by_metric,
        "top_categories": top_categories,
        "genes_per_metric_max": sum_row.get("genes_per_metric_max", 0) or 0,
        "genes_per_metric_median": (
            sum_row.get("genes_per_metric_median", 0.0) or 0.0
        ),
        "not_found_ids": not_found_ids,
        "not_matched_ids": not_matched_ids,
        "not_found_metric_types": not_found_metric_types,
        "not_matched_metric_types": not_matched_metric_types,
        "not_matched_organism": not_matched_organism,
        "excluded_derived_metrics": [],
        "warnings": warnings,
        "returned": returned,
        "offset": offset,
        "truncated": truncated,
        "results": results,
    }


@listify_bare_str
def genes_by_categorical_metric(
    derived_metric_ids: list[str] | None = None,
    metric_types: list[str] | None = None,
    organism: str | None = None,
    locus_tags: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    publication_dois: list[str] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    categories: list[str] | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Categorical DerivedMetric drill-down. Cross-organism by design.

    3-query orchestration (same as genes_by_boolean_metric, plus a
    categories-subset validation step):
      1. diagnostics — resolve selection against scoping filters only
         (kind- and organism-agnostic); a wrong-kind id/metric_type
         surfaces in `not_matched_ids` / `not_matched_metric_types` with
         a sibling-tool warning naming the actual kind, an id/metric_type
         absent entirely surfaces in `not_found_ids` /
         `not_found_metric_types`, and a correct-kind DM outside the
         requested `organism` surfaces via `not_matched_organism`.
         Collect each surviving DM's allowed_categories.
      2. (api/ validates) — `categories` ⊆ union of surviving DMs'
         `allowed_categories` (raise on unknowns).
      3. summary — aggregations over surviving DM ID list (always runs).
      4. detail — rows; skipped when limit==0.

    Selection is mutually exclusive: pass exactly one of
    `derived_metric_ids` or `metric_types`. No rankable / has_p_value
    gates exist for categorical DMs, so `excluded_derived_metrics` is
    always returned as `[]` (kept for envelope-shape consistency with
    genes_by_numeric_metric); `warnings` still carries closed-vocabulary
    (compartment / treatment_type / background_factors / growth_phases),
    organism-existence, and kind-mismatch notices.

    Returns dict with keys: total_matching, total_derived_metrics,
    total_genes, by_organism, by_compartment, by_publication,
    by_experiment, by_category, by_metric, top_categories,
    genes_per_metric_max, genes_per_metric_median, not_found_ids,
    not_matched_ids, not_found_metric_types, not_matched_metric_types,
    not_matched_organism, excluded_derived_metrics (always []),
    warnings, returned, offset, truncated, results.
    Per result (compact, 6 cols): locus_tag, gene_name, product,
    gene_category, derived_metric_id, value.
    Per result (verbose adds, 19 cols): name, value_kind, rankable,
    has_p_value, organism_name (all also in `by_metric` / `by_organism`),
    metric_type, field_description, unit, compartment, experiment_id,
    publication_doi, treatment_type, background_factors, treatment,
    light_condition, experimental_context, gene_function_description,
    gene_summary, allowed_categories.

    summary=True: results=[], summary fields only.

    Raises:
        ValueError: derived_metric_ids+metric_types both/neither set;
                    categories includes value not in union of selected
                    DMs' allowed_categories.
    """
    # 1. Mutual exclusion check
    if derived_metric_ids is not None and metric_types is not None:
        raise ValueError(
            "provide one of derived_metric_ids or metric_types, not both")
    if derived_metric_ids is None and metric_types is None:
        raise ValueError(
            "must provide one of derived_metric_ids or metric_types")

    # 2. summary=True shortcut
    if summary:
        limit = 0

    conn = _default_conn(conn)

    # 3. Q1: diagnostics (kind- and organism-agnostic)
    diag_cypher, diag_params = build_genes_by_categorical_metric_diagnostics(
        derived_metric_ids=derived_metric_ids,
        metric_types=metric_types,
        experiment_ids=experiment_ids,
        publication_doi=publication_dois,
        compartment=compartment,
        treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases,
    )
    diagnostics_raw = conn.execute_query(diag_cypher, **diag_params)

    # 4. Partition by value_kind, then by organism.
    (
        diagnostics, not_found_ids, not_matched_ids_kind,
        not_found_metric_types, not_matched_metric_types_kind, kind_warnings,
    ) = _classify_dm_kind_mismatch(
        diagnostics_raw, "categorical", derived_metric_ids, metric_types,
    )

    # No rankable / has_p_value gates exist for categorical DMs, so
    # excluded_derived_metrics stays empty; warnings still carries
    # closed-vocabulary / organism-existence / kind-mismatch notices
    # (llm-review 2b.3).
    warnings: list[str] = _closed_vocab_warnings(
        conn, compartment=compartment, treatment_type=treatment_type,
        background_factors=background_factors, growth_phases=growth_phases,
    )
    organism_names = _resolve_organism_filter(organism, conn)
    warnings += _organism_zero_match_warning(
        conn, organism, names=organism_names)
    warnings += kind_warnings

    diagnostics, not_matched_organism, organism_warnings = (
        _classify_dm_organism_mismatch(diagnostics, organism, organism_names)
    )
    warnings += organism_warnings

    # 5. Validate categories ⊆ union of surviving (kind+organism correct)
    #    DMs' allowed_categories
    if categories:
        allowed_union: set[str] = set()
        for d in diagnostics:
            allowed_union.update(d.get("allowed_categories") or [])
        unknown = [c for c in categories if c not in allowed_union]
        if unknown:
            raise ValueError(
                f"categories include value(s) not in any selected DM's "
                f"allowed_categories: {sorted(set(unknown))}. Allowed "
                f"union across surviving DMs: {sorted(allowed_union)}. "
                f"Inspect via "
                f"list_derived_metrics(value_kind='categorical')."
            )

    # 6. No gate validation for categorical — excluded_derived_metrics /
    #    warnings always empty. Surviving = all kind-/organism-correct
    #    diagnostics survivors.
    surviving = [d["derived_metric_id"] for d in diagnostics]

    # 7. Defensive: if everything got filtered out at diagnostics, skip
    #    summary/detail.
    if not surviving:
        return {
            "total_matching": 0,
            "total_derived_metrics": 0,
            "total_genes": 0,
            "by_organism": [],
            "by_compartment": [],
            "by_publication": [],
            "by_experiment": [],
            "by_category": [],
            "by_metric": [],
            "top_categories": [],
            "genes_per_metric_max": 0,
            "genes_per_metric_median": 0.0,
            "not_found_ids": not_found_ids,
            "not_matched_ids": not_matched_ids_kind,
            "not_found_metric_types": not_found_metric_types,
            "not_matched_metric_types": not_matched_metric_types_kind,
            "not_matched_organism": not_matched_organism,
            "excluded_derived_metrics": [],
            "warnings": warnings,
            "returned": 0,
            "offset": offset,
            "truncated": False,
            "results": [],
        }

    # 8. Q2: summary (always runs)
    sum_cypher, sum_params = build_genes_by_categorical_metric_summary(
        derived_metric_ids=surviving,
        locus_tags=locus_tags,
        categories=categories,
    )
    sum_rows = conn.execute_query(sum_cypher, **sum_params)
    sum_row = sum_rows[0] if sum_rows else {}

    # 9. Frequency-list rename + post-processing
    by_organism = _rename_freq(
        sum_row.get("by_organism", []), "organism_name")
    by_compartment = _rename_freq(
        sum_row.get("by_compartment", []), "compartment")
    by_publication = _rename_freq(
        sum_row.get("by_publication", []), "publication_doi")
    by_experiment = _rename_freq(
        sum_row.get("by_experiment", []), "experiment_id")
    by_category = _rename_freq(sum_row.get("by_category", []), "category")
    top_categories = _rename_freq(
        sum_row.get("top_categories_raw", []), "gene_category")[:5]

    # by_metric: rename nested by_category / dm_by_category freq lists
    # (item → category) on top of the envelope-level rename. Top-level
    # keys (count, allowed_categories, dm_total_gene_count) are scalars
    # / pass-through and don't need renaming.
    by_metric_raw = sum_row.get("by_metric", [])
    by_metric: list[dict] = []
    for entry in by_metric_raw:
        new_entry = dict(entry)
        new_entry["by_category"] = _rename_freq(
            entry.get("by_category", []), "category")
        new_entry["dm_by_category"] = _rename_freq(
            entry.get("dm_by_category", []), "category")
        by_metric.append(new_entry)
    by_metric.sort(key=lambda x: x["count"], reverse=True)

    # 10. Compute not_matched_ids / not_matched_metric_types (zero-genes
    #     reason) and merge with the kind-mismatch buckets from step 4.
    contributed_ids = {entry["derived_metric_id"] for entry in by_metric}
    not_matched_ids_all = (set(surviving) - contributed_ids) | set(
        not_matched_ids_kind)
    not_matched_ids = [
        x for x in (derived_metric_ids or []) if x in not_matched_ids_all
    ]

    not_matched_metric_types_all = set(not_matched_metric_types_kind)
    if metric_types:
        for mt in metric_types:
            dm_ids_for_mt = [
                d["derived_metric_id"]
                for d in diagnostics
                if d["metric_type"] == mt
            ]
            if not dm_ids_for_mt:
                continue  # already in not_found_metric_types / kind-mismatch
            if all(d_id in not_matched_ids_all for d_id in dm_ids_for_mt):
                not_matched_metric_types_all.add(mt)
    not_matched_metric_types = [
        mt for mt in (metric_types or []) if mt in not_matched_metric_types_all
    ]

    # not_matched_organism already computed in step 4 (pre-summary).

    # 11. Q3: detail (skip when limit=0)
    results: list[dict] = []
    if limit != 0:
        det_cypher, det_params = build_genes_by_categorical_metric(
            derived_metric_ids=surviving,
            locus_tags=locus_tags,
            categories=categories,
            verbose=verbose, limit=limit, offset=offset,
        )
        results = conn.execute_query(det_cypher, **det_params)
        if not verbose:
            results = [
                {k: v for k, v in row.items() if k not in _DM_COMPACT_DROP}
                for row in results
            ]

    # 12. Build envelope
    total_matching = sum_row.get("total_matching", 0)
    returned = len(results)
    truncated = total_matching > offset + returned

    return {
        "total_matching": total_matching,
        "total_derived_metrics": sum_row.get("total_derived_metrics", 0),
        "total_genes": sum_row.get("total_genes", 0),
        "by_organism": by_organism,
        "by_compartment": by_compartment,
        "by_publication": by_publication,
        "by_experiment": by_experiment,
        "by_category": by_category,
        "by_metric": by_metric,
        "top_categories": top_categories,
        "genes_per_metric_max": sum_row.get("genes_per_metric_max", 0) or 0,
        "genes_per_metric_median": (
            sum_row.get("genes_per_metric_median", 0.0) or 0.0
        ),
        "not_found_ids": not_found_ids,
        "not_matched_ids": not_matched_ids,
        "not_found_metric_types": not_found_metric_types,
        "not_matched_metric_types": not_matched_metric_types,
        "not_matched_organism": not_matched_organism,
        "excluded_derived_metrics": [],
        "warnings": warnings,
        "returned": returned,
        "offset": offset,
        "truncated": truncated,
        "results": results,
    }


@listify_bare_str
def genes_in_cluster(
    cluster_ids: list[str] | None = None,
    analysis_id: str | None = None,
    organism: str | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Cluster IDs or analysis ID → member genes.

    Returns dict with keys: total_matching, by_organism, by_cluster,
    top_categories, genes_per_cluster_max, genes_per_cluster_median,
    not_found_clusters, not_matched_clusters, not_matched_organism,
    not_found_analysis, warnings, returned, offset, truncated, results.
    When analysis_id: also returns analysis_name.

    not_found_analysis: the `analysis_id` you passed, when no
    ClusteringAnalysis node with that id exists in the KG (None
    otherwise, including when `cluster_ids` was used instead). Distinct
    from an analysis that exists but has zero clusters / member genes —
    that case returns `not_found_analysis=None` with `total_matching=0`.
    A `not_found_analysis` also adds a `warnings` entry pointing at
    `list_clustering_analyses(organism=...)`.
    not_matched_organism (analysis_id mode): set only when the requested
    `organism` genuinely differs from the analysis's own organism
    (compared word-for-word); an analysis that matches your organism but
    still has zero cluster->gene rows returns `not_matched_organism=None`
    with `total_matching=0` — a normal empty result, not a mismatch claim.
    Per result (compact): locus_tag, gene_name, product, gene_category,
    organism_name, cluster_id, cluster_name, membership_score.
    Per result (verbose): adds gene_function_description, gene_summary,
    p_value, cluster_functional_description, cluster_expression_dynamics,
    cluster_temporal_pattern.

    summary=True: results=[], summary fields only.

    Raises:
        ValueError: if neither or both of cluster_ids and analysis_id provided.
    """
    if cluster_ids is not None and analysis_id is not None:
        raise ValueError("Provide cluster_ids or analysis_id, not both.")
    if cluster_ids is None and analysis_id is None:
        raise ValueError("Must provide cluster_ids or analysis_id.")
    if summary:
        limit = 0

    conn = _default_conn(conn)

    # Backlog 2.8: organism text → exact canonical names for the builders.
    organism_names = _resolve_organism_filter(organism, conn)

    # Summary query — always runs
    sum_cypher, sum_params = build_genes_in_cluster_summary(
        cluster_ids=cluster_ids, analysis_id=analysis_id,
        organism_names=organism_names)
    raw_summary = conn.execute_query(sum_cypher, **sum_params)[0]

    by_cluster = raw_summary["by_cluster"]
    cluster_counts = [c["count"] for c in by_cluster]

    total_matching = raw_summary["total_matching"]
    envelope = {
        "total_matching": total_matching,
        "by_organism": _rename_freq(raw_summary["by_organism"], "organism_name"),
        "by_cluster": by_cluster,
        "top_categories": _rename_freq(
            raw_summary["by_category_raw"], "category")[:5],
        "genes_per_cluster_max": max(cluster_counts) if cluster_counts else 0,
        "genes_per_cluster_median": (
            statistics.median(cluster_counts) if cluster_counts else 0
        ),
        "not_found_clusters": raw_summary["not_found_clusters"],
        "not_matched_clusters": raw_summary["not_matched_clusters"],
    }

    envelope["analysis_name"] = (
        raw_summary.get("analysis_name") if analysis_id is not None else None
    )

    # not_found_analysis: analysis_id genuinely absent from the KG (llm-review
    # 2b.3 Task 5) — distinct from an analysis that exists but has zero
    # clusters / member genes (that case keeps not_found_analysis=None,
    # total_matching=0). `analysis_exists` comes from the summary builder's
    # OPTIONAL MATCH split, which survives even when analysis_id matches
    # nothing at all.
    warnings: list[str] = []
    not_found_analysis: str | None = None
    if analysis_id is not None and not raw_summary.get("analysis_exists", False):
        not_found_analysis = analysis_id
        warnings.append(
            f"analysis_id '{analysis_id}' not found — see "
            "list_clustering_analyses(organism=...)"
        )
    envelope["not_found_analysis"] = not_found_analysis
    envelope["warnings"] = warnings

    # Check organism match.
    #
    # analysis_id mode: `not_found_clusters` is hardcoded [] in the builder
    # (see build_genes_in_cluster_summary), so "any zero-row result with
    # organism set" used to ALWAYS flag not_matched_organism, even when the
    # analysis genuinely belongs to the requested organism and simply has
    # zero cluster->gene rows for some other reason. That made the "exists
    # but empty" case (cluster_enrichment_inputs's third branch) permanently
    # unreachable (llm-review 2b.3 Task 5 controller fix). Fix: compare the
    # analysis's own `ca_organism_name` (a direct ClusteringAnalysis
    # property, same convention `_clustering_analysis_where` filters on)
    # against the names the requested `organism` resolved to (backlog 2.8:
    # exact canonical names, not a word match) — flag a mismatch only when they
    # genuinely differ. A missing `ca_organism_name` (unknown analysis, or
    # a real analysis that somehow carries no organism_name) never counts
    # as a mismatch here — `not_found_analysis` already covers the unknown
    # case, and an organism-less analysis falls through to a normal empty
    # result instead of a manufactured "wrong organism" claim.
    #
    # cluster_ids mode: `not_found_clusters` genuinely tracks unknown
    # cluster_ids there, so a real cluster matched + zero organism-filtered
    # rows already means "this cluster has no members of that organism" —
    # unchanged.
    if analysis_id is not None:
        ca_organism_name = raw_summary.get("ca_organism_name")
        if (
            organism_names is not None
            and ca_organism_name is not None
            and ca_organism_name not in organism_names
        ):
            envelope["not_matched_organism"] = organism
        else:
            envelope["not_matched_organism"] = None
    elif organism_names is not None and total_matching == 0 and not raw_summary["not_found_clusters"]:
        envelope["not_matched_organism"] = organism
    else:
        envelope["not_matched_organism"] = None

    # Detail query — skip when limit=0
    if limit == 0:
        envelope["returned"] = 0
        envelope["offset"] = offset
        envelope["truncated"] = total_matching > 0
        envelope["results"] = []
        return envelope

    det_cypher, det_params = build_genes_in_cluster(
        cluster_ids=cluster_ids, analysis_id=analysis_id,
        organism_names=organism_names,
        verbose=verbose, limit=limit, offset=offset)
    results = conn.execute_query(det_cypher, **det_params)

    envelope["returned"] = len(results)
    envelope["offset"] = offset
    envelope["truncated"] = total_matching > offset + len(results)
    envelope["results"] = results
    return envelope


# ---------------------------------------------------------------------------
# ontology_landscape helpers
# ---------------------------------------------------------------------------


def _ontology_size_factor(median: float) -> float:
    """[5, 50] sweet-spot penalty on median term size."""
    if median <= 0:
        return 0.0
    return min(1.0, median / 5.0) * min(1.0, 50.0 / median)


def _ontology_relevance_score(
    row: dict, experiment_weighted: bool,
) -> float:
    sf = _ontology_size_factor(row["median_genes_per_term"])
    if experiment_weighted and "median_exp_coverage" in row:
        return row["median_exp_coverage"] * sf
    return row["genome_coverage"] * sf


def _ontology_exp_coverage_stats(
    expcov_rows: list[dict],
    valid_eids: list[str],
    level_keys: list[tuple],
) -> dict:
    """Zero-fill + min/median/max across experiments per stratum.

    expcov_rows: rows from build_ontology_expcov for a single ontology.
    valid_eids: experiments known to be valid -- any missing from a given
                stratum contributes 0 to the aggregation.
    level_keys: `(level, facet_value)` strata observed in landscape stats;
                experiments contribute 0 where they emit no row. The facet
                is part of the key so InterPro's types (and BRITE's trees)
                do not share one set of coverage numbers.

    Returns {(level, facet_value): {min_exp_coverage, median_exp_coverage,
    max_exp_coverage, n_experiments_with_coverage}}.
    """
    per_level: dict = {
        key: {eid: 0.0 for eid in valid_eids} for key in level_keys
    }
    for r in expcov_rows:
        key = (r["level"], r.get("facet_value"))
        eid = r["eid"]
        if key in per_level and eid in per_level[key]:
            per_level[key][eid] = (
                r["n_at_level"] / r["n_total"] if r["n_total"] else 0.0
            )
    out: dict = {}
    for key, by_eid in per_level.items():
        covs = list(by_eid.values())
        out[key] = {
            "min_exp_coverage": min(covs) if covs else 0.0,
            "median_exp_coverage": statistics.median(covs) if covs else 0.0,
            "max_exp_coverage": max(covs) if covs else 0.0,
            "n_experiments_with_coverage": sum(1 for c in covs if c > 0),
        }
    return out


# ---------------------------------------------------------------------------
# ontology_landscape
# ---------------------------------------------------------------------------


@listify_bare_str
def ontology_landscape(
    organism: str,
    ontology: str | list[str] | None = None,
    experiment_ids: list[str] | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    min_gene_set_size: int = 5,
    max_gene_set_size: int = 500,
    tree: str | None = None,
    informative_only: bool = True,
    call_class: list[str] | None = None,
    tcdb_call: list[str] | None = None,
    interpro_type: str | None = None,
    module_type: str | None = None,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Characterise ontologies for enrichment in one organism.

    Per-(ontology x level) rows. Ranked by spec_score (genome_coverage
    x size_factor(median_genes_per_term)) when experiment_ids is None,
    or median_exp_coverage x size_factor when set. Only terms with
    min_gene_set_size <= gene_count <= max_gene_set_size contribute to
    per-level stats -- same filter as pathway_enrichment.

    ``ontology`` takes one key, a list of keys, or None to survey every
    registered ontology. InterPro is stratified by (interpro_type, level)
    because its types are not comparable strata; ``by_ontology`` reports
    ``best_interpro_type`` alongside ``best_level``. kegg_module rows are
    split by (module_type, level) the same way and carry ``module_type``
    ('pathway' = routes, 'signature' = marker sets). ``module_type``
    narrows kegg_module to one kind; None keeps both. Like ``tree`` and
    ``interpro_type``, it raises on a single ontology that does not own it.

    ``call_class`` (MEROPS) and ``tcdb_call`` (TCDB call kind:
    ``diamond_best_hit`` / ``diamond_tier`` / ``eggnog``) narrow the
    gene→term edges the stats count; each raises on a single ontology that
    does not carry it, and skips non-carriers in a list. TCDB term sizes
    and coverage count gated edges only (``tcdb_gate`` ``direct`` /
    ``annotated``).

    Returns dict with keys: organism_name, organism_gene_count,
    n_ontologies, by_ontology, not_found, not_matched, results,
    returned, total_matching, truncated, offset, filters_applied,
    trust_axes, skipped_ontologies, warnings.

    Raises ValueError on unknown/ambiguous organism, an unknown ontology
    name, or a filter the ontology cannot carry.
    """
    requested = _normalize_ontology_arg(ontology)
    if summary:
        limit = 0

    trust_filters = _active_trust_filters(
        call_class=call_class, tcdb_call=tcdb_call,
        interpro_type=interpro_type, tree=tree, module_type=module_type,
    )
    requested_all = requested if requested is not None else list(ALL_ONTOLOGIES)
    if isinstance(ontology, str):
        _validate_trust_filters(requested_all[0], trust_filters)
        target_keys = list(requested_all)
        skipped_ontologies: list[dict] = []
        trust_warnings: list[str] = []
        per_ontology_filters = {requested_all[0]: dict(trust_filters)}
    else:
        (target_keys, skipped_ontologies, trust_warnings,
         per_ontology_filters) = _resolve_multi_ontology(
            requested_all, trust_filters,
        )

    conn = _default_conn(conn)

    # Step 1: Resolve organism to canonical string (raises on unknown/ambiguous)
    canonical_org = _validate_organism_inputs(
        organism=organism, locus_tags=None, experiment_ids=None, conn=conn,
    )

    # Step 2: Total gene count for genome_coverage denominator
    gc_cypher, gc_params = build_ontology_organism_gene_count(
        organism_name=canonical_org,
    )
    organism_gene_count = conn.execute_query(gc_cypher, **gc_params)[0]["total_genes"]

    # Step 3: Experiment validation
    valid_eids: list[str] = []
    not_found: list[str] = []
    not_matched: list[str] = []
    if experiment_ids:
        ec_cypher, ec_params = build_ontology_experiment_check(
            experiment_ids=experiment_ids,
        )
        ec_rows = conn.execute_query(ec_cypher, **ec_params)
        for r in ec_rows:
            if not r["exists"]:
                not_found.append(r["eid"])
            elif r["exp_organism"] != canonical_org:
                not_matched.append(r["eid"])
            else:
                valid_eids.append(r["eid"])

    # Step 4: Per-ontology landscape queries
    targets = list(target_keys)
    all_rows: list[dict] = []
    for ont in targets:
        ls_cypher, ls_params = build_ontology_landscape(
            ontology=ont, organism_name=canonical_org, verbose=verbose,
            min_gene_set_size=min_gene_set_size,
            max_gene_set_size=max_gene_set_size,
            informative_only=informative_only,
            **per_ontology_filters.get(ont, {}),
        )
        stat_rows = conn.execute_query(ls_cypher, **ls_params)
        # Distinct levels, not stat rows: a faceted ontology emits one row
        # per (facet_value, level), and InterPro's 6 strata sit on 2 levels.
        n_levels = len({r["level"] for r in stat_rows})
        # A facet marks a separate stratum, so it is part of the coverage key.
        ont_facet = ONTOLOGY_CONFIG[ont].get("facet")
        facet_prop = ont_facet["prop"] if ont_facet else None

        # Experiment coverage aggregation (per-ontology)
        exp_stats: dict = {}
        if valid_eids:
            ec_cypher2, ec_params2 = build_ontology_expcov(
                ontology=ont, organism_name=canonical_org,
                experiment_ids=valid_eids,
                min_gene_set_size=min_gene_set_size,
                max_gene_set_size=max_gene_set_size,
            )
            expcov_rows = conn.execute_query(ec_cypher2, **ec_params2)
            exp_stats = _ontology_exp_coverage_stats(
                expcov_rows, valid_eids,
                level_keys=[
                    (r["level"], r.get(facet_prop) if facet_prop else None)
                    for r in stat_rows
                ],
            )

        for r in stat_rows:
            tree_val = r.get("tree")
            row: dict = {
                "ontology_type": ont,
                "level": r["level"],
                "n_terms_with_genes": r["n_terms_with_genes"],
                "n_genes_at_level": r["n_genes_at_level"],
                "genome_coverage": (
                    r["n_genes_at_level"] / organism_gene_count
                    if organism_gene_count else 0.0
                ),
                "min_genes_per_term": r["min_genes_per_term"],
                "q1_genes_per_term": r["q1_genes_per_term"],
                "median_genes_per_term": r["median_genes_per_term"],
                "q3_genes_per_term": r["q3_genes_per_term"],
                "max_genes_per_term": r["max_genes_per_term"],
                "n_levels_in_ontology": n_levels,
            }
            # best_effort_share -- GO ontologies only
            if ont in GO_ONTOLOGIES:
                row["best_effort_share"] = (
                    r["n_best_effort"] / r["n_terms_with_genes"]
                    if r["n_terms_with_genes"] else 0.0
                )
            else:
                row["best_effort_share"] = None
            if tree_val is not None:
                row["tree"] = tree_val
                row["tree_code"] = r.get("tree_code")
            # Sparse facet column: only the ontology that owns it carries it.
            if r.get("interpro_type") is not None:
                row["interpro_type"] = r["interpro_type"]
            if r.get("module_type") is not None:
                row["module_type"] = r["module_type"]
            if verbose:
                row["example_terms"] = r["example_terms"]
            if valid_eids:
                cov_key = (
                    r["level"], r.get(facet_prop) if facet_prop else None,
                )
                e = exp_stats.get(cov_key, {
                    "min_exp_coverage": 0.0,
                    "median_exp_coverage": 0.0,
                    "max_exp_coverage": 0.0,
                    "n_experiments_with_coverage": 0,
                })
                row.update(e)
            all_rows.append(row)

    # Step 5: Rank in Python. Before limit/offset so relevance_rank is
    # stable when caller paginates.
    experiment_weighted = bool(valid_eids)
    for r in all_rows:
        r["_score"] = _ontology_relevance_score(r, experiment_weighted)
    all_rows.sort(
        key=lambda r: (-r["_score"], -r["genome_coverage"], r["level"]),
    )
    for i, r in enumerate(all_rows):
        r["relevance_rank"] = i + 1
        r.pop("_score", None)

    # by_ontology: summary keyed by ontology_type (or "brite:tree_name"
    # for BRITE with tree); first row per key (already sorted by rank)
    # provides best_* fields.
    by_ontology: dict[str, dict] = {}
    levels_seen: dict[str, set] = {}
    for r in all_rows:
        ont = r["ontology_type"]
        tree_val = r.get("tree")
        key = f"{ont}:{tree_val}" if tree_val else ont
        if key not in by_ontology:
            by_ontology[key] = {
                "best_level": r["level"],
                "best_genome_coverage": r["genome_coverage"],
                "best_relevance_rank": r["relevance_rank"],
                "n_levels": 0,
            }
            if tree_val:
                by_ontology[key]["tree"] = tree_val
                by_ontology[key]["tree_code"] = r.get("tree_code")
            if r.get("interpro_type") is not None:
                by_ontology[key]["best_interpro_type"] = r["interpro_type"]
            levels_seen[key] = set()
        levels_seen[key].add(r["level"])
        # Distinct levels, not rows: a faceted ontology contributes one row
        # per (facet_value, level) under a single key.
        by_ontology[key]["n_levels"] = len(levels_seen[key])

    # Step 6: Paginate + envelope
    total_matching = len(all_rows)
    sliced = all_rows[offset:]
    if limit is not None:
        results = [] if limit == 0 else sliced[:limit]
    else:
        results = sliced

    return {
        "organism_name": canonical_org,
        "organism_gene_count": organism_gene_count,
        "n_ontologies": len({r["ontology_type"] for r in all_rows}),
        "by_ontology": by_ontology,
        "not_found": not_found,
        "not_matched": not_matched,
        "results": results,
        "returned": len(results),
        "total_matching": total_matching,
        "truncated": total_matching > offset + len(results),
        "offset": offset,
        "filters_applied": dict(trust_filters),
        "trust_axes": {o: ontology_trust_axes(o) for o in targets},
        "skipped_ontologies": skipped_ontologies,
        "warnings": trust_warnings,
    }


# ---------------------------------------------------------------------------
# pathway_enrichment helpers
# ---------------------------------------------------------------------------


_MAX_LEVEL_CACHE: dict[str, int] = {}


def _ontology_max_level(ontology: str, conn: "GraphConnection") -> int:
    """Loosest-bound max hierarchy level for `ontology`, cached per-process.

    Flat ontologies (no `level` property anywhere, or `max(t.level)` is
    null) resolve to 0. BRITE's bound is looser (per-tree levels collapsed
    to one max over the whole label) — acceptable for range-checking.
    """
    if ontology not in _MAX_LEVEL_CACHE:
        cypher, params = build_ontology_max_level(ontology)
        rows = conn.execute_query(cypher, **params)
        _MAX_LEVEL_CACHE[ontology] = int((rows[0]["max_level"] if rows else 0) or 0)
    return _MAX_LEVEL_CACHE[ontology]


def _rollup_level_required_message(
    ontology: str | None, conn: "GraphConnection",
) -> str:
    """Error text for `mode='rollup'` without `level`: says why and how to fix.

    For a single ontology it names that ontology's level range; the range
    lookup is best-effort and never masks the original error.
    """
    msg = (
        "level is required when mode='rollup' (there is no default): pass "
        "the ancestor level to roll up to, 0 = root (broadest)."
    )
    rng = None
    if ontology is not None:
        try:
            max_level = _ontology_max_level(ontology, conn)
            rng = (
                f" For '{ontology}': levels 0–{max_level}." if max_level
                else f" '{ontology}' is flat: level=0 only."
            )
        except Exception:  # noqa: BLE001 — hint only
            rng = None
    msg += rng or (
        " Level ranges per ontology: ontology_landscape() or "
        "docs://ontologies/{key}."
    )
    return msg + " For the most specific terms without a level, use mode='leaf'."


def _check_enrichment_brite_tree(ontology: str, tree: str | None) -> None:
    """Raise ValueError when a BRITE enrichment run omits `tree`.

    A tree-less BRITE run pools all 12 hierarchies into one term set,
    mixing taxonomy trees with functional trees — checked before any
    query (background / DE / cluster fetch), same as `_check_enrichment_level`.
    """
    if ontology == "brite" and not tree:
        raise ValueError(
            "ontology='brite' needs tree= (12 trees; see "
            "list_filter_values(filter_type='brite_tree')) — a tree-less "
            "run mixes taxonomy and function terms."
        )


def _check_enrichment_level(ontology: str, level: int | None, conn: "GraphConnection") -> None:
    """Raise ValueError when `level` is out of range for `ontology`.

    Checked once per call, before any gene-set query — a bad level should
    fail before the (potentially expensive) DE / cluster fetch runs.
    """
    if level is None:
        return
    max_level = _ontology_max_level(ontology, conn)
    if level < 0 or level > max_level:
        rng = (
            f"levels 0–{max_level}; 0 = root" if max_level
            else "levels 0 only — this ontology is flat"
        )
        raise ValueError(
            f"level {level} is out of range for ontology '{ontology}' ({rng})."
        )


def _annotated_background(term2gene, gbo_kwargs: dict) -> list[str]:
    """`background='annotated'` universe (backlog 3.12): genes that reach at
    least one term of the ontology under the run's own TERM2GENE rules —
    same trust filters, tree, interpro_type, module_type and
    informative_only, before the
    gene-set size filter. With `level` + `term_ids` the universe is every
    term at that level (one extra genes_by_ontology call), not only the
    requested terms; with `term_ids` alone it is their union."""
    if gbo_kwargs.get("term_ids") and gbo_kwargs.get("level") is not None:
        from multiomics_explorer.analysis.frames import to_dataframe
        term2gene = to_dataframe(
            genes_by_ontology(**{**gbo_kwargs, "term_ids": None}))
    if term2gene.empty or "locus_tag" not in term2gene.columns:
        return []
    return sorted(set(term2gene["locus_tag"].dropna()))


def _apply_annotated_background(
    inputs, term2gene, gbo_kwargs: dict, default_bg: dict,
) -> None:
    """Set ``inputs.background`` for ``background='annotated'``: per gene set,
    the annotated genes (``_annotated_background``) intersected with that
    gene set's default universe (the auto background / cluster_union), so genes that could never be in a gene set (unquantified,
    unclustered) stay out. Warns when ``term_ids`` without ``level`` makes the
    universe just the requested terms' genes (each term then covers most of
    it and the test has no power)."""
    annotated = set(_annotated_background(term2gene, gbo_kwargs))
    inputs.background = {
        c: sorted(annotated & set(default_bg.get(c) or []))
        for c in inputs.gene_sets
    }
    if gbo_kwargs.get("term_ids") and gbo_kwargs.get("level") is None:
        inputs.warnings.append(
            "background='annotated' with term_ids and no level is the union "
            "of the requested terms' genes, so every tested term covers most "
            "of the universe and the test has little power; pass level= to "
            "use every term at that level as the annotated universe."
        )


# ---------------------------------------------------------------------------
# Shared DE-enrichment body (pathway_enrichment, gene_set_enrichment)
# ---------------------------------------------------------------------------

# table_scope values whose rows list every gene the table measured; any other
# known scope lists only genes selected by a rule (significance, a filter).
_DE_FULL_TABLE_SCOPES = frozenset({"all_detected_genes"})
_DE_SELECTED_TABLE_SCOPES = frozenset({
    "significant_only", "significant_any_timepoint", "filtered_subset",
    "top_n",
})


def _organism_locus_tags(conn, organism_name: str) -> list[str]:
    """Every locus tag of `organism_name` (the 'organism' background)."""
    rows = conn.execute_query(
        "MATCH (g:Gene {organism_name: $org}) "
        "RETURN collect(g.locus_tag) AS locus_tags",
        org=organism_name,
    )
    return list(rows[0]["locus_tags"]) if rows else []


def _explicit_background_echo(background: list[str]) -> dict:
    """`params['background_mode']` echo for an explicit locus-tag list."""
    return {
        "explicit": list(background)[:5] + (
            [f"+{len(background) - 5} more"] if len(background) > 5 else []
        ),
    }


def _resolve_de_background(inputs, background, conn):
    """Set ``inputs.background`` per DE cluster and record the mode used.

    ``background``: ``'auto'`` (full table → its listed genes, mode
    ``'table_scope'``; rule-selected table → the organism's genes, mode
    ``'organism'``; missing / unknown ``table_scope`` → the organism's
    genes plus one warning naming the experiments), ``'table_scope'``,
    ``'organism'``, ``'annotated'`` (resolved here to the ``'auto'``
    universe; the caller intersects it with the annotated genes once
    TERM2GENE exists), or an explicit locus-tag list.

    Writes ``inputs.cluster_metadata[cluster]['background_mode']`` for every
    cluster. Returns the ``params['background_mode']`` echo: the requested
    string, or ``{'explicit': [first 5 tags, '+N more']}`` for a list.
    """
    org_cache: list[list[str]] = []

    def _org() -> list[str]:
        if not org_cache:
            org_cache.append(_organism_locus_tags(conn, inputs.organism_name))
        return list(org_cache[0])

    listed = inputs.background
    resolved: dict[str, list[str]] = {}
    unknown_scope_experiments: set[str] = set()
    clusters = list(dict.fromkeys([*inputs.gene_sets, *inputs.cluster_metadata]))
    for cluster in clusters:
        md = inputs.cluster_metadata.setdefault(cluster, {})
        if isinstance(background, list):
            resolved[cluster], mode = list(background), "explicit"
        elif background == "table_scope":
            resolved[cluster], mode = list(listed.get(cluster) or []), "table_scope"
        elif background == "organism":
            resolved[cluster], mode = _org(), "organism"
        else:  # 'auto', or 'annotated' (starts from the auto universe)
            scope = md.get("table_scope")
            if scope in _DE_FULL_TABLE_SCOPES:
                resolved[cluster] = list(listed.get(cluster) or [])
                mode = "table_scope"
            else:
                if scope not in _DE_SELECTED_TABLE_SCOPES:
                    unknown_scope_experiments.add(
                        str(md.get("experiment_id") or cluster))
                resolved[cluster], mode = _org(), "organism"
            if background == "annotated":
                mode = "annotated"
        md["background_mode"] = mode
    inputs.background = resolved
    if unknown_scope_experiments:
        _add_inputs_warning(inputs, (
            "table_scope missing or unknown for experiment(s) "
            f"{sorted(unknown_scope_experiments)}; their tests use the "
            "organism's genes as background. Check the table with "
            "list_experiments or de_table_qc, or pass background="
            "'table_scope' to use the genes the table lists."
        ))
    if isinstance(background, list):
        return _explicit_background_echo(background)
    return background


def _check_de_enrichment_common(
    *, direction, experiment_ids, min_gene_set_size, max_gene_set_size,
    pvalue_cutoff,
) -> None:
    """Validation shared by the DE-driven enrichment tools."""
    if direction not in {"up", "down", "both"}:
        raise ValueError(f"direction must be 'up'|'down'|'both'; got {direction!r}")
    if min_gene_set_size < 0:
        raise ValueError("min_gene_set_size must be >= 0.")
    if max_gene_set_size is not None and max_gene_set_size < min_gene_set_size:
        raise ValueError("max_gene_set_size must be >= min_gene_set_size.")
    if not (0 < pvalue_cutoff < 1):
        raise ValueError(f"pvalue_cutoff must be in (0, 1); got {pvalue_cutoff}")
    if not experiment_ids:
        raise ValueError("at least one experiment_id required")


def _check_p_adjust_across(p_adjust_across, allowed: tuple[str, str]) -> str:
    """Validate a wrapper's ``p_adjust_across`` and map it to fisher_ora's
    ``'terms'`` | ``'foregrounds'``."""
    if p_adjust_across not in allowed:
        raise ValueError(
            f"p_adjust_across must be one of {list(allowed)}; "
            f"got {p_adjust_across!r}"
        )
    return "terms" if p_adjust_across == "terms" else "foregrounds"


def _de_enrichment_inputs_checked(
    *, organism, organism_name, experiment_ids, direction, significant_only,
    timepoint_filter, growth_phases, conn,
):
    """Fetch DE inputs; raise when every requested experiment is unknown."""
    from multiomics_explorer.analysis.enrichment import de_enrichment_inputs

    inputs = de_enrichment_inputs(
        experiment_ids=experiment_ids,
        organism=organism,
        direction=direction,
        significant_only=significant_only,
        timepoint_filter=timepoint_filter,
        growth_phases=growth_phases,
        conn=conn,
    )
    if inputs.not_found_experiments and set(inputs.not_found_experiments) >= set(experiment_ids):
        raise ValueError(
            f"experiment_ids not found: {inputs.not_found_experiments}. "
            f"Get ids from list_experiments(organism='{organism_name}')."
        )
    return inputs


def _de_enrichment_run(
    *, kind, inputs, term2gene, ontology, level,
    min_gene_set_size, max_gene_set_size, fisher_p_adjust_across, conn,
):
    """Fisher ORA over DE inputs + the DE result dressing shared by
    pathway_enrichment and gene_set_enrichment: cluster-metadata merge onto
    rows, ``signed_score``, ``clusters_skipped`` and the caveat /
    provenance warnings for the tested experiments.

    Returns ``(result, produced_clusters, skipped)``.
    """
    from multiomics_explorer.analysis.enrichment import (
        fisher_ora, EnrichmentResult,
    )
    import pandas as pd
    import numpy as np

    if term2gene.empty or not inputs.gene_sets:
        result = EnrichmentResult(
            kind=kind, organism_name=inputs.organism_name,
            ontology=ontology, level=level,
            results=pd.DataFrame(), inputs=inputs, term2gene=term2gene,
        )
    else:
        result = fisher_ora(
            inputs, term2gene,
            min_gene_set_size=min_gene_set_size,
            max_gene_set_size=max_gene_set_size,
            p_adjust_across=fisher_p_adjust_across,
        )
        result.kind = kind
        result.ontology = ontology
        result.level = level

        md_df = pd.DataFrame.from_dict(
            inputs.cluster_metadata, orient="index"
        ).reset_index().rename(columns={"index": "cluster"})
        result.results = result.results.merge(md_df, on="cluster", how="left")
        sign = np.where(result.results["direction"] == "up", 1,
                        np.where(result.results["direction"] == "down", -1, 0))
        result.results["signed_score"] = (
            sign * -np.log10(result.results["p_adjust"].clip(lower=1e-300))
        )

    produced = set(result.results["cluster"]) if not result.results.empty else set()
    skipped = []
    for cluster in inputs.cluster_metadata:
        if cluster in produced:
            continue
        if cluster not in inputs.background or not inputs.background.get(cluster):
            reason = "empty_background"
        elif not inputs.gene_sets.get(cluster):
            reason = "empty_gene_set"
        else:
            reason = "no_pathways_in_size_range"
        skipped.append({"cluster": cluster, "reason": reason})
    skipped.sort(key=lambda s: (s["cluster"], s["reason"]))
    result.clusters_skipped = skipped

    tested_experiments = sorted({
        (inputs.cluster_metadata.get(c) or {}).get("experiment_id")
        for c in produced} - {None})
    for w in _caveat_warnings(conn, tested_experiments):
        _add_inputs_warning(inputs, w)
    return result, produced, skipped


def _de_enrichment_params(
    *, organism, experiment_ids, direction, significant_only,
    timepoint_filter, growth_phases, background_mode, p_adjust_across,
    min_gene_set_size, max_gene_set_size, pvalue_cutoff,
    include_nonsignificant, inputs, produced, skipped, term2gene,
) -> dict:
    """``result.params`` keys shared by the DE-driven enrichment tools."""
    return {
        "organism": organism,
        "min_gene_set_size": min_gene_set_size,
        "max_gene_set_size": max_gene_set_size,
        "pvalue_cutoff": pvalue_cutoff,
        "include_nonsignificant": include_nonsignificant,
        "background_mode": background_mode,
        "experiment_ids": experiment_ids,
        "direction": direction,
        "significant_only": significant_only,
        "timepoint_filter": timepoint_filter,
        "growth_phases": growth_phases,
        "n_clusters_input": len(inputs.cluster_metadata),
        "n_clusters_tested": len(produced),
        "n_clusters_skipped": len(skipped),
        "term2gene_row_count": int(len(term2gene)),
        "n_unique_terms": int(term2gene["term_id"].nunique()) if not term2gene.empty else 0,
        "multitest_method": "fdr_bh",
        "p_adjust_across": p_adjust_across,
    }


# ---------------------------------------------------------------------------
# pathway_enrichment public function
# ---------------------------------------------------------------------------


@listify_bare_str
def pathway_enrichment(
    organism: str,
    experiment_ids: list[str],
    ontology: str,
    level: int | None = None,
    term_ids: list[str] | None = None,
    direction: str = "both",
    significant_only: bool = True,
    background: str | list[str] = "auto",
    min_gene_set_size: int = 5,
    max_gene_set_size: int | None = 500,
    pvalue_cutoff: float = 0.05,
    include_nonsignificant: bool = True,
    timepoint_filter: list[str] | None = None,
    growth_phases: list[str] | None = None,
    tree: str | None = None,
    informative_only: bool = True,
    sources: list[str] | None = None,
    evidence: list[str] | None = None,
    max_tier: int | None = None,
    min_evidence_score: float | None = None,
    call_class: list[str] | None = None,
    tcdb_call: list[str] | None = None,
    interpro_type: str | None = None,
    module_type: str | None = None,
    p_adjust_across: str = "terms",
    *,
    conn: GraphConnection | None = None,
):
    """Pathway over-representation analysis from DE results.

    Tests each ontology term (Fisher exact, one-sided) against the
    significant genes of every DE table x time point x direction of
    ``experiment_ids``; one foreground ("cluster") per
    ``{experiment}|{timepoint}|{direction}``.

    The trust filters (``sources``, ``evidence``, ``max_tier``,
    ``min_evidence_score``, ``call_class``, ``tcdb_call``,
    ``interpro_type``) shape the gene-to-term mapping itself, so tested
    sets and background move together; the envelope echoes that as
    ``background_filtered``. TCDB gene sets are gated (``tcdb_gate``
    ``direct`` / ``annotated`` only; weak hits never enter enrichment), and
    ``min_evidence_score`` raises on TCDB.

    ``interpro_type`` is required when ``ontology='interpro'``: InterPro
    types are separate strata, not levels of one hierarchy, and pooling
    them mixes families with domains and superfamilies.

    ``module_type`` (kegg_module only) narrows the tested modules to
    ``'pathway'`` (routes) or ``'signature'`` (marker sets) and shapes
    TERM2GENE and the annotated background the same way. It is optional:
    None tests both kinds together, which is valid (unlike InterPro
    strata). ``ontology='kegg_module', level=3`` is module ORA; rows carry
    ``module_type`` and the envelope echoes the requested value.

    ``background``, chosen per table:

    - ``'auto'`` (default): a full table (``table_scope`` =
      ``all_detected_genes``) tests against the genes it lists at that time
      point; a table that lists only rule-selected genes
      (``significant_only``, ``significant_any_timepoint``,
      ``filtered_subset``, ``top_n``) tests against the organism's genes, because its
      own rows are only up + down genes. A missing or unknown
      ``table_scope`` falls back to the organism's genes and warns.
    - ``'table_scope'``: the genes each table lists, for every table.
    - ``'organism'``: every gene of the organism.
    - ``'annotated'``: genes with at least one edge in the chosen ontology
      under the same trust filters / tree / interpro_type / module_type /
      informative_only as TERM2GENE (counters annotation-coverage bias such
      as TIGR roles covering only part of the genome), intersected with
      the ``'auto'`` background; with ``level`` + ``term_ids`` it spans
      every term at that level, with ``term_ids`` alone their union, which
      warns.
    - an explicit locus-tag list, shared by every table.

    Each row and ``result.inputs.cluster_metadata[cluster]`` carry
    ``background_mode``, the background used for that test
    (``table_scope`` | ``organism`` | ``annotated`` | ``explicit``); the
    envelope counts them in ``by_background_mode``.
    ``result.params['background_mode']`` echoes the requested value.

    ``p_adjust_across`` names the Benjamini-Hochberg family: ``'terms'``
    (default) = all terms tested against one table x time point x
    direction; ``'tables'`` = one term's tests across every table x time
    point x direction of this call (so adding experiments changes
    ``p_adjust``). Echoed in ``result.params['p_adjust_across']``.

    ``include_nonsignificant`` (default True — the package returns the
    full ranked list) is stored on ``result.params`` and consumed by
    ``result.to_envelope(...)``: when False, rows with ``p_adjust >=
    pvalue_cutoff`` are dropped before the ``offset``/``limit`` slice, and
    ``total_matching`` counts only that pageable (significant) subset —
    equal to ``n_significant`` — so an empty ``results`` page always means
    ``total_matching == 0``. ``n_significant`` and every other summary
    aggregate (``by_experiment``, ``clusters_skipped``, ...) always reflect
    the full tested set regardless of this flag.

    Returns an EnrichmentResult (``kind='pathway'``). Callers who need the
    MCP-dict envelope should call result.to_envelope(...).

    The envelope's ``warnings`` names the tested experiments that carry
    data caveats (see list_filter_values(filter_type='data_caveats') or
    de_table_qc), and in a separate entry those whose values the KG changed
    from the paper (warned fold_change_provenance values; see
    list_filter_values(filter_type='fold_change_provenance') or
    de_table_qc); experiments that produced no test are not checked.

    Raises ValueError when the ontology cannot carry a filter you set, when
    an InterPro run omits interpro_type, when a BRITE run omits tree, when
    ``background`` or ``p_adjust_across`` is not an accepted value, when
    every requested experiment_id is unknown, or when level is out of
    range for ontology.
    """
    if ontology not in ALL_ONTOLOGIES:
        raise ValueError(f"Invalid ontology '{ontology}'. Valid: {ALL_ONTOLOGIES}")
    _check_enrichment_brite_tree(ontology, tree)
    trust_filters = _active_trust_filters(
        sources=sources, evidence=evidence, max_tier=max_tier,
        min_evidence_score=min_evidence_score, call_class=call_class,
        tcdb_call=tcdb_call, interpro_type=interpro_type, tree=tree,
        module_type=module_type,
    )
    _require_interpro_stratum(ontology, interpro_type)
    _validate_trust_filters(ontology, trust_filters)
    if level is None and not term_ids:
        raise ValueError("At least one of `level` or `term_ids` must be provided.")
    if direction not in {"up", "down", "both"}:
        raise ValueError(f"direction must be 'up'|'down'|'both'; got {direction!r}")
    if isinstance(background, str):
        if background not in {"auto", "table_scope", "organism", "annotated"}:
            raise ValueError(
                "background must be 'auto', 'table_scope', 'organism', "
                f"'annotated', or a list; got {background!r}"
            )
    elif isinstance(background, list):
        if not background:
            raise ValueError("background list must be non-empty")
    else:
        raise ValueError(
            "background must be 'auto', 'table_scope', 'organism', "
            f"'annotated', or a list; got {type(background).__name__}"
        )
    fisher_across = _check_p_adjust_across(p_adjust_across, ("terms", "tables"))
    _check_de_enrichment_common(
        direction=direction, experiment_ids=experiment_ids,
        min_gene_set_size=min_gene_set_size,
        max_gene_set_size=max_gene_set_size, pvalue_cutoff=pvalue_cutoff,
    )

    conn = _default_conn(conn)
    organism_name = _validate_organism_inputs(organism, None, experiment_ids, conn)
    _check_enrichment_level(ontology, level, conn)

    inputs = _de_enrichment_inputs_checked(
        organism=organism, organism_name=organism_name,
        experiment_ids=experiment_ids, direction=direction,
        significant_only=significant_only, timepoint_filter=timepoint_filter,
        growth_phases=growth_phases, conn=conn,
    )
    background_mode = _resolve_de_background(inputs, background, conn)

    gbo_kwargs = dict(
        ontology=ontology, organism=inputs.organism_name,
        level=level, term_ids=term_ids,
        min_gene_set_size=0, max_gene_set_size=None,
        summary=False, verbose=False,
        limit=None, offset=0,
        informative_only=informative_only,
        conn=conn,
        **trust_filters,
    )
    gbo_result = genes_by_ontology(**gbo_kwargs)
    from multiomics_explorer.analysis.frames import to_dataframe
    term2gene = to_dataframe(gbo_result)
    if background == "annotated":
        _apply_annotated_background(
            inputs, term2gene, gbo_kwargs, dict(inputs.background))

    result, produced, skipped = _de_enrichment_run(
        kind="pathway", inputs=inputs, term2gene=term2gene,
        ontology=ontology, level=level,
        min_gene_set_size=min_gene_set_size,
        max_gene_set_size=max_gene_set_size,
        fisher_p_adjust_across=fisher_across, conn=conn,
    )

    result.term_validation = {
        "not_found": list(gbo_result.get("not_found", [])),
        "wrong_ontology": list(gbo_result.get("wrong_ontology", [])),
        "wrong_level": list(gbo_result.get("wrong_level", [])),
        "filtered_out": list(gbo_result.get("filtered_out", [])),
        "resolved_aliases": dict(gbo_result.get("resolved_aliases", {})),
    }

    result.params = {
        "organism": organism,
        "ontology": ontology, "level": level, "term_ids": term_ids,
        "tree": tree, "informative_only": informative_only,
        **_de_enrichment_params(
            organism=organism, experiment_ids=experiment_ids,
            direction=direction, significant_only=significant_only,
            timepoint_filter=timepoint_filter, growth_phases=growth_phases,
            background_mode=background_mode, p_adjust_across=p_adjust_across,
            min_gene_set_size=min_gene_set_size,
            max_gene_set_size=max_gene_set_size, pvalue_cutoff=pvalue_cutoff,
            include_nonsignificant=include_nonsignificant, inputs=inputs,
            produced=produced, skipped=skipped, term2gene=term2gene,
        ),
    }
    result.params.update(
        _enrichment_trust_params(ontology, trust_filters, interpro_type)
    )

    return result


# ---------------------------------------------------------------------------
# gene_set_enrichment public function
# ---------------------------------------------------------------------------


def _check_gene_sets(gene_sets) -> dict[str, list[str]]:
    """Validate ``gene_sets`` and return it with each set de-duplicated
    (first occurrence order kept)."""
    if not isinstance(gene_sets, dict) or not gene_sets:
        raise ValueError(
            "gene_sets must be a non-empty dict of set name -> list of "
            "locus tags, e.g. {'hli': ['PMM0001', ...]}."
        )
    out: dict[str, list[str]] = {}
    for name, tags in gene_sets.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError(
                f"gene_sets: every set name must be a non-empty string; got {name!r}."
            )
        if isinstance(tags, str) or not isinstance(tags, (list, tuple, set)):
            raise ValueError(
                f"gene_sets[{name!r}] must be a list of locus tags; "
                f"got {type(tags).__name__}."
            )
        if not tags:
            raise ValueError(f"gene_sets[{name!r}] is empty; pass at least one locus tag.")
        bad = [t for t in tags if not isinstance(t, str) or not t]
        if bad:
            raise ValueError(
                f"gene_sets[{name!r}]: locus tags must be non-empty strings; "
                f"got {bad[:5]!r}."
            )
        out[name] = list(dict.fromkeys(tags))
    return out


@listify_bare_str
def gene_set_enrichment(
    organism: str,
    experiment_ids: list[str],
    gene_sets: dict[str, list[str]],
    direction: str = "both",
    significant_only: bool = True,
    background: str | list[str] = "auto",
    p_adjust_across: str = "tables",
    min_gene_set_size: int = 1,
    max_gene_set_size: int | None = None,
    pvalue_cutoff: float = 0.05,
    include_nonsignificant: bool = True,
    timepoint_filter: list[str] | None = None,
    growth_phases: list[str] | None = None,
    *,
    conn: GraphConnection | None = None,
):
    """Test your own gene sets for over-representation among DE genes.

    For each DE table x time point x direction of ``experiment_ids`` (one
    foreground per ``{experiment}|{timepoint}|{direction}``), runs a
    one-sided Fisher exact test of every set in ``gene_sets`` against the
    table's significant genes. Same DE inputs, backgrounds, test, rows and
    envelope as ``pathway_enrichment``; the tested sets come from the
    caller instead of an ontology. Sets can come from anywhere —
    ``genes_by_ontology``, ``genes_by_homolog_group``, ``genes_in_cluster``
    or a paper's list.

    Parameters
    ----------
    organism : str
        One organism (name match, exact first). Every set member and
        experiment must belong to it.
    experiment_ids : list[str]
        DE experiments to test (from ``list_experiments`` / ``de_table_qc``).
    gene_sets : dict[str, list[str]]
        Set name -> locus tags. At least one set; each set non-empty, with
        string locus tags. Tags absent from the organism are reported in
        ``not_found_genes``; a set left with no gene is listed in
        ``empty_gene_sets``, warned about and not tested.
    direction : {'both', 'up', 'down'}
        ``'both'`` tests the up and the down genes separately.
    significant_only : bool
        Foreground = significant genes only (default True).
    background : {'auto', 'table_scope', 'organism'} or list[str]
        ``'auto'`` (default): a full table (``table_scope`` =
        ``all_detected_genes``) tests against the genes it lists at that
        time point; a table listing only rule-selected genes tests against
        the organism's genes; a missing or unknown ``table_scope`` falls
        back to the organism and warns. ``'table_scope'``: the genes each
        table lists. ``'organism'``: every gene. A list: an explicit
        universe shared by every test. ``'annotated'`` is not accepted
        (there is no ontology).
    p_adjust_across : {'tables', 'terms'}
        Benjamini-Hochberg family. ``'tables'`` (default): one set's tests
        across every table x time point x direction of this call — so
        adding experiments changes ``p_adjust``. ``'terms'``: all sets
        tested against one table x time point x direction (with 2-3 sets
        that is nearly no correction).
    min_gene_set_size, max_gene_set_size : int, int | None
        Per-test bounds on a set's size within the background (M); default
        1 and no upper bound.
    pvalue_cutoff : float
        ``p_adjust`` threshold for ``n_significant`` (default 0.05).
    include_nonsignificant : bool
        Kept on ``result.params``; when False, ``to_envelope`` pages only
        rows with ``p_adjust < pvalue_cutoff``.
    timepoint_filter, growth_phases : list[str] | None
        Restrict the DE time points tested.
    conn : GraphConnection, optional
        Defaults to the configured connection.

    Returns
    -------
    EnrichmentResult
        ``kind='gene_set'``, ``ontology=None``, ``level=None``. Rows
        (``result.results``) are one per (foreground, set) with
        ``term_id`` = ``term_name`` = the set name, ``count`` /
        ``bg_count`` / ``gene_ratio`` / ``bg_ratio`` / ``fold_enrichment``
        / ``pvalue`` / ``p_adjust`` / ``signed_score``, the DE context
        (``experiment_id``, ``timepoint``, ``direction``, ``table_scope``,
        ...) and ``background_mode`` (``table_scope`` | ``organism`` |
        ``explicit``), sorted by ``p_adjust``, ``cluster``, ``term_id``.
        ``result.term2gene`` holds ``term_id``, ``term_name``,
        ``locus_tag``, ``gene_name``, ``product`` for the members found.
        ``result.to_envelope()`` returns the pathway_enrichment envelope
        (``by_experiment``, ``by_direction``, ``by_omics_type``,
        ``cluster_summary``, ``top_clusters_by_min_padj``,
        ``top_pathways_by_padj``, ``clusters_skipped``, ``warnings``,
        ``enrichment_params``, ...) plus ``not_found_genes``
        (``{set_name: [locus_tags]}``), ``empty_gene_sets`` and
        ``by_background_mode``. ``result.params`` echoes
        ``background_mode`` (requested) and ``p_adjust_across``.

    Raises
    ------
    ValueError
        When ``gene_sets`` is malformed (not a dict, empty, an empty set,
        an empty name, a non-string tag), when the set members and
        experiments span more than one organism, when ``background`` is
        ``'annotated'`` or not an accepted value, when ``p_adjust_across``
        is not ``'tables'`` or ``'terms'``, when ``direction`` /
        ``pvalue_cutoff`` / the size bounds are invalid, when
        ``experiment_ids`` is empty, or when every experiment_id is
        unknown.

    Examples
    --------
    >>> from multiomics_explorer import gene_set_enrichment
    >>> result = gene_set_enrichment(  # doctest: +SKIP
    ...     organism="MED4", experiment_ids=["<experiment_id>"],
    ...     gene_sets={"hli": ["PMM0817", "PMM1404"]},
    ... )
    >>> result.to_envelope(limit=10)["results"]  # doctest: +SKIP
    """
    sets = _check_gene_sets(gene_sets)
    if isinstance(background, str):
        if background == "annotated":
            raise ValueError(
                "background='annotated' is not available in "
                "gene_set_enrichment (there is no ontology to annotate "
                "against); use 'auto', 'table_scope', 'organism', or a list."
            )
        if background not in {"auto", "table_scope", "organism"}:
            raise ValueError(
                "background must be 'auto', 'table_scope', 'organism', or a "
                f"list; got {background!r}"
            )
    elif isinstance(background, list):
        if not background:
            raise ValueError("background list must be non-empty")
    else:
        raise ValueError(
            "background must be 'auto', 'table_scope', 'organism', or a "
            f"list; got {type(background).__name__}"
        )
    fisher_across = _check_p_adjust_across(p_adjust_across, ("tables", "terms"))
    _check_de_enrichment_common(
        direction=direction, experiment_ids=experiment_ids,
        min_gene_set_size=min_gene_set_size,
        max_gene_set_size=max_gene_set_size, pvalue_cutoff=pvalue_cutoff,
    )

    import pandas as pd

    all_tags = sorted({t for tags in sets.values() for t in tags})
    conn = _default_conn(conn)
    organism_name = _validate_organism_inputs(
        organism, all_tags, experiment_ids, conn)

    cypher, params = build_gene_set_members(
        locus_tags=all_tags, organism_name=organism_name)
    members = {r["locus_tag"]: r for r in (conn.execute_query(cypher, **params) or [])}

    t2g_rows: list[dict] = []
    not_found_genes: dict[str, list[str]] = {}
    empty_gene_sets: list[str] = []
    for name, tags in sets.items():
        missing = [t for t in tags if t not in members]
        if missing:
            not_found_genes[name] = missing
        found = [t for t in tags if t in members]
        if not found:
            empty_gene_sets.append(name)
            continue
        for t in found:
            t2g_rows.append({
                "term_id": name, "term_name": name, "locus_tag": t,
                "gene_name": members[t].get("gene_name"),
                "product": members[t].get("product"),
            })
    term2gene = pd.DataFrame(
        t2g_rows,
        columns=["term_id", "term_name", "locus_tag", "gene_name", "product"],
    )

    inputs = _de_enrichment_inputs_checked(
        organism=organism, organism_name=organism_name,
        experiment_ids=experiment_ids, direction=direction,
        significant_only=significant_only, timepoint_filter=timepoint_filter,
        growth_phases=growth_phases, conn=conn,
    )
    if empty_gene_sets:
        _add_inputs_warning(inputs, (
            f"gene set(s) {empty_gene_sets} have no locus tag in "
            f"{organism_name} and were not tested; see not_found_genes."
        ))
    background_mode = _resolve_de_background(inputs, background, conn)

    result, produced, skipped = _de_enrichment_run(
        kind="gene_set", inputs=inputs, term2gene=term2gene,
        ontology=None, level=None,
        min_gene_set_size=min_gene_set_size,
        max_gene_set_size=max_gene_set_size,
        fisher_p_adjust_across=fisher_across, conn=conn,
    )
    result.not_found_genes = not_found_genes
    result.empty_gene_sets = empty_gene_sets
    result.params = {
        "gene_set_sizes": {
            name: int((term2gene["term_id"] == name).sum()) for name in sets},
        **_de_enrichment_params(
            organism=organism, experiment_ids=experiment_ids,
            direction=direction, significant_only=significant_only,
            timepoint_filter=timepoint_filter, growth_phases=growth_phases,
            background_mode=background_mode, p_adjust_across=p_adjust_across,
            min_gene_set_size=min_gene_set_size,
            max_gene_set_size=max_gene_set_size, pvalue_cutoff=pvalue_cutoff,
            include_nonsignificant=include_nonsignificant, inputs=inputs,
            produced=produced, skipped=skipped, term2gene=term2gene,
        ),
    }
    return result


# ---------------------------------------------------------------------------
# cluster_enrichment envelope helper
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# cluster_enrichment public function
# ---------------------------------------------------------------------------


@listify_bare_str
def cluster_enrichment(
    analysis_id: str,
    organism: str,
    ontology: str,
    level: int | None = None,
    term_ids: list[str] | None = None,
    background: str | list[str] = "cluster_union",
    min_gene_set_size: int = 5,
    max_gene_set_size: int | None = 500,
    min_cluster_size: int = 3,
    max_cluster_size: int | None = None,
    pvalue_cutoff: float = 0.05,
    include_nonsignificant: bool = True,
    tree: str | None = None,
    informative_only: bool = True,
    sources: list[str] | None = None,
    evidence: list[str] | None = None,
    max_tier: int | None = None,
    min_evidence_score: float | None = None,
    call_class: list[str] | None = None,
    tcdb_call: list[str] | None = None,
    interpro_type: str | None = None,
    module_type: str | None = None,
    p_adjust_across: str = "terms",
    *,
    conn: GraphConnection | None = None,
):
    """Cluster-based over-representation analysis — returns EnrichmentResult.

    Takes the same trust filters as pathway_enrichment (including
    ``tcdb_call``); they shape the gene-to-term mapping, so tested sets and
    background move together. TCDB gene sets are gated, as in
    pathway_enrichment.
    ``interpro_type`` is required when ``ontology='interpro'``.
    ``module_type`` (kegg_module only, optional) narrows the tested modules
    to ``'pathway'`` or ``'signature'`` exactly as in pathway_enrichment.

    ``background``: ``'cluster_union'`` (default), ``'organism'``,
    ``'annotated'`` (genes with at least one edge in the chosen ontology,
    built as in pathway_enrichment and intersected with the cluster union),
    or an explicit locus-tag list. Each row and
    ``result.inputs.cluster_metadata[cluster]`` carry ``background_mode``
    (``cluster_union`` | ``organism`` | ``annotated`` | ``explicit``); the
    envelope counts them in ``by_background_mode``.

    ``p_adjust_across`` names the Benjamini-Hochberg family: ``'terms'``
    (default) = all terms tested against one cluster; ``'clusters'`` = one
    term's tests across every cluster of the analysis tested in this call.
    Echoed in ``result.params['p_adjust_across']``.

    ``include_nonsignificant`` (default True) behaves exactly as in
    ``pathway_enrichment``: stored on ``result.params``, consumed by
    ``result.to_envelope(...)`` to drop non-significant rows before
    pagination; ``total_matching`` then counts that pageable (significant)
    subset — ``n_significant`` is unaffected either way.

    Raises ValueError when the ontology cannot carry a filter you set, when
    an InterPro run omits interpro_type, when a BRITE run omits tree, when
    ``background`` or ``p_adjust_across`` is not an accepted value, when
    analysis_id doesn't exist in the KG at all, or when level is out of
    range for ontology. An analysis_id that EXISTS and matches `organism`
    but yields zero cluster→gene rows does NOT raise — it returns a
    well-formed empty result (``total_matching=0``) with a `warnings`
    entry naming the analysis.

    The envelope's ``warnings`` names the DE experiments the analysis was
    built from that carry data caveats (see list_filter_values(
    filter_type='data_caveats') or de_table_qc), and in a separate entry
    those whose values the KG changed from the paper (warned
    fold_change_provenance values; see list_filter_values(
    filter_type='fold_change_provenance') or de_table_qc). An analysis with
    no linked experiment (e.g. a genomic-island analysis) is not checked.
    """
    if ontology not in ALL_ONTOLOGIES:
        raise ValueError(f"Invalid ontology '{ontology}'. Valid: {ALL_ONTOLOGIES}")
    _check_enrichment_brite_tree(ontology, tree)
    trust_filters = _active_trust_filters(
        sources=sources, evidence=evidence, max_tier=max_tier,
        min_evidence_score=min_evidence_score, call_class=call_class,
        tcdb_call=tcdb_call, interpro_type=interpro_type, tree=tree,
        module_type=module_type,
    )
    _require_interpro_stratum(ontology, interpro_type)
    _validate_trust_filters(ontology, trust_filters)
    if level is None and not term_ids:
        raise ValueError("At least one of `level` or `term_ids` must be provided.")
    if isinstance(background, str):
        if background not in {"cluster_union", "organism", "annotated"}:
            raise ValueError(
                "background must be 'cluster_union', 'organism', 'annotated', "
                f"or a list; got {background!r}"
            )
    elif isinstance(background, list):
        if not background:
            raise ValueError("background list must be non-empty")
    else:
        raise ValueError(
            "background must be 'cluster_union', 'organism', 'annotated', or "
            f"a list; got {type(background).__name__}"
        )
    if min_gene_set_size < 0:
        raise ValueError("min_gene_set_size must be >= 0.")
    if max_gene_set_size is not None and max_gene_set_size < min_gene_set_size:
        raise ValueError("max_gene_set_size must be >= min_gene_set_size.")
    fisher_across = _check_p_adjust_across(
        p_adjust_across, ("terms", "clusters"))
    if min_cluster_size < 0:
        raise ValueError("min_cluster_size must be >= 0.")
    if max_cluster_size is not None and max_cluster_size < min_cluster_size:
        raise ValueError("max_cluster_size must be >= min_cluster_size.")
    if not (0 < pvalue_cutoff < 1):
        raise ValueError(f"pvalue_cutoff must be in (0, 1]; got {pvalue_cutoff}")

    conn = _default_conn(conn)
    organism_name = _validate_organism_inputs(organism, None, None, conn)
    _check_enrichment_level(ontology, level, conn)

    from multiomics_explorer.analysis.enrichment import (
        cluster_enrichment_inputs, fisher_ora, EnrichmentResult,
    )
    import pandas as pd

    inputs = cluster_enrichment_inputs(
        analysis_id=analysis_id,
        organism=organism_name,
        min_cluster_size=min_cluster_size,
        max_cluster_size=max_cluster_size,
        conn=conn,
    )

    if inputs.not_found:
        raise ValueError(
            f"analysis_id not found: '{analysis_id}'. "
            f"Get ids from list_clustering_analyses(organism='{organism_name}')."
        )
    for w in _caveat_warnings(conn, _analysis_experiment_ids(conn, analysis_id)):
        _add_inputs_warning(inputs, w)

    default_bg = inputs.background
    if background == "cluster_union":
        resolved_bg = inputs.background
        background_mode = "cluster_union"
    elif background == "organism":
        org_rows = conn.execute_query(
            "MATCH (g:Gene {organism_name: $org}) "
            "RETURN collect(g.locus_tag) AS locus_tags",
            org=inputs.organism_name,
        )
        org_locus_tags = org_rows[0]["locus_tags"] if org_rows else []
        resolved_bg = {c: list(org_locus_tags) for c in inputs.gene_sets}
        background_mode = "organism"
    elif background == "annotated":
        # Filled in once TERM2GENE is built (_annotated_background).
        resolved_bg = {c: [] for c in inputs.gene_sets}
        background_mode = "annotated"
    else:
        resolved_bg = {c: list(background) for c in inputs.gene_sets}
        background_mode = {
            "explicit": list(background)[:5] + (
                [f"+{len(background) - 5} more"] if len(background) > 5 else []
            ),
        }
    inputs.background = resolved_bg
    row_mode = (background_mode if isinstance(background_mode, str)
                else "explicit")
    for md in inputs.cluster_metadata.values():
        md["background_mode"] = row_mode

    if not inputs.gene_sets:
        result = EnrichmentResult(
            kind="cluster", organism_name=inputs.organism_name,
            ontology=ontology, level=level,
            results=pd.DataFrame(), inputs=inputs, term2gene=pd.DataFrame(),
        )
        result.term_validation = {
            "not_found": [], "wrong_ontology": [], "wrong_level": [],
            "filtered_out": [], "resolved_aliases": {},
        }
        result.clusters_skipped = list(inputs.clusters_skipped)
        result.params = _cluster_enrichment_params_dict(
            analysis_id=analysis_id, organism=organism,
            ontology=ontology, level=level, term_ids=term_ids, tree=tree,
            informative_only=informative_only,
            background_mode=background_mode,
            min_gene_set_size=min_gene_set_size, max_gene_set_size=max_gene_set_size,
            min_cluster_size=min_cluster_size, max_cluster_size=max_cluster_size,
            pvalue_cutoff=pvalue_cutoff,
            include_nonsignificant=include_nonsignificant,
            inputs=inputs, produced=set(), term2gene=pd.DataFrame(),
            p_adjust_across=p_adjust_across,
        )
        result.params.update(
            _enrichment_trust_params(ontology, trust_filters, interpro_type)
        )
        return result

    gbo_kwargs = dict(
        ontology=ontology, organism=inputs.organism_name,
        level=level, term_ids=term_ids,
        min_gene_set_size=0, max_gene_set_size=None,
        summary=False, verbose=False,
        limit=None, offset=0,
        informative_only=informative_only,
        conn=conn,
        **trust_filters,
    )
    gbo_result = genes_by_ontology(**gbo_kwargs)
    from multiomics_explorer.analysis.frames import to_dataframe
    term2gene = to_dataframe(gbo_result)
    if background == "annotated":
        _apply_annotated_background(
            inputs, term2gene, gbo_kwargs, default_bg)

    if term2gene.empty:
        result = EnrichmentResult(
            kind="cluster", organism_name=inputs.organism_name,
            ontology=ontology, level=level,
            results=pd.DataFrame(), inputs=inputs, term2gene=term2gene,
        )
    else:
        result = fisher_ora(
            inputs, term2gene,
            min_gene_set_size=min_gene_set_size,
            max_gene_set_size=max_gene_set_size,
            p_adjust_across=fisher_across,
        )
        result.kind = "cluster"
        result.ontology = ontology
        result.level = level
        if not result.results.empty:
            md_df = pd.DataFrame.from_dict(
                inputs.cluster_metadata, orient="index"
            ).reset_index().rename(columns={"index": "cluster"})
            result.results = result.results.merge(md_df, on="cluster", how="left")

    result.term_validation = {
        "not_found": list(gbo_result.get("not_found", [])),
        "wrong_ontology": list(gbo_result.get("wrong_ontology", [])),
        "wrong_level": list(gbo_result.get("wrong_level", [])),
        "filtered_out": list(gbo_result.get("filtered_out", [])),
        "resolved_aliases": dict(gbo_result.get("resolved_aliases", {})),
    }

    produced = set(result.results["cluster"]) if not result.results.empty else set()
    skipped = list(inputs.clusters_skipped)
    skipped_names = {s.get("cluster_name") for s in skipped}
    for cluster in inputs.cluster_metadata:
        if cluster in produced or cluster in skipped_names:
            continue
        if cluster not in inputs.background or not inputs.background.get(cluster):
            reason = "empty_background"
        elif not inputs.gene_sets.get(cluster):
            reason = "empty_gene_set"
        else:
            reason = "no_pathways_in_size_range"
        md = inputs.cluster_metadata.get(cluster, {})
        skipped.append({
            "cluster_id": md.get("cluster_id"),
            "cluster_name": cluster,
            "member_count": md.get("member_count"),
            "reason": reason,
        })
    skipped.sort(
        key=lambda s: (
            s.get("cluster_name") or "",
            s.get("cluster_id") or "",
            s.get("reason") or "",
        )
    )
    result.clusters_skipped = skipped

    result.params = _cluster_enrichment_params_dict(
        analysis_id=analysis_id, organism=organism,
        ontology=ontology, level=level, term_ids=term_ids, tree=tree,
        informative_only=informative_only,
        background_mode=background_mode,
        min_gene_set_size=min_gene_set_size, max_gene_set_size=max_gene_set_size,
        min_cluster_size=min_cluster_size, max_cluster_size=max_cluster_size,
        pvalue_cutoff=pvalue_cutoff,
        include_nonsignificant=include_nonsignificant,
        inputs=inputs, produced=produced, term2gene=term2gene,
        p_adjust_across=p_adjust_across,
    )
    result.params.update(
        _enrichment_trust_params(ontology, trust_filters, interpro_type)
    )
    return result


def _add_inputs_warning(inputs, warning: str | None) -> None:
    """Append `warning` to the enrichment inputs' warnings (threaded into
    the envelope by EnrichmentResult.to_envelope)."""
    if warning:
        inputs.warnings = [*(getattr(inputs, "warnings", None) or []), warning]


def _analysis_experiment_ids(conn, analysis_id: str) -> list[str]:
    """Experiments a clustering analysis was built from
    (ExperimentHasClusteringAnalysis); [] when none is linked."""
    cypher, params = build_clustering_analysis_experiments(
        analysis_id=analysis_id)
    rows = conn.execute_query(cypher, **params) or []
    return rows[0]["experiment_ids"] if rows else []


def _analysis_caveat_warning(conn, analysis_id: str) -> str | None:
    """Caveat warning for the experiments a clustering analysis was built
    from (ExperimentHasClusteringAnalysis); None when none is linked."""
    return _caveat_warning(conn, _analysis_experiment_ids(conn, analysis_id))


def _cluster_enrichment_params_dict(
    *, analysis_id, organism, ontology, level, term_ids, tree,
    informative_only, background_mode,
    min_gene_set_size, max_gene_set_size,
    min_cluster_size, max_cluster_size, pvalue_cutoff,
    inputs, produced, term2gene,
    include_nonsignificant=True,
    p_adjust_across="terms",
):
    return {
        "analysis_id": analysis_id, "organism": organism,
        "ontology": ontology, "level": level, "term_ids": term_ids, "tree": tree,
        "informative_only": informative_only,
        "background_mode": background_mode,
        "min_gene_set_size": min_gene_set_size,
        "max_gene_set_size": max_gene_set_size,
        "min_cluster_size": min_cluster_size,
        "max_cluster_size": max_cluster_size,
        "pvalue_cutoff": pvalue_cutoff,
        "include_nonsignificant": include_nonsignificant,
        "n_clusters_input": len(inputs.cluster_metadata),
        "n_clusters_tested": len(produced),
        "n_clusters_skipped": len(inputs.clusters_skipped),
        "term2gene_row_count": int(len(term2gene)),
        "n_unique_terms": int(term2gene["term_id"].nunique()) if not term2gene.empty else 0,
        "multitest_method": "fdr_bh",
        "p_adjust_across": p_adjust_across,
    }


_VALID_EVIDENCE_SOURCES = (
    "metabolism", "transport", "metabolomics", "go_transport")


# ---------------------------------------------------------------------------
# Metabolite-ID CURIE resolver (shared by the 7 metabolite_ids tools).
# Spec: docs/tool-specs/metabolite-identity-surface.md §A (supersedes
# docs/tool-specs/bare-metabolite-id-coercion.md).
# ---------------------------------------------------------------------------

_CANONICAL_METABOLITE_PREFIXES = (
    "kegg.compound", "chebi", "mnx", "hmdb", "inchikey", "chebi.role",
)
_KEGG_COMPOUND_BARE_RE = re.compile(r"^C\d{5}$", re.I)
_DIGITS_RE = re.compile(r"^\d+$")
_MNXM_BARE_RE = re.compile(r"^MNXM\d+$", re.I)
_HMDB_LOCAL_RE = re.compile(r"^(?:HMDB)?(\d+)$", re.I)
_HMDB_BARE_RE = re.compile(r"^HMDB(\d+)$", re.I)
_INCHIKEY_RE = re.compile(r"^[A-Z]{14}-[A-Z]{10}-[A-Z]$", re.I)


def _hmdb_curie(digits: str) -> str:
    return f"hmdb:HMDB{digits.zfill(7)}"


def _normalize_metabolite_curie(raw: str) -> str:
    """Normalise one metabolite identifier to the CURIE form stored in
    `Metabolite.all_identifiers` (pure Python, no KG round-trip).

    Rules: `kegg.compound:<x>` / bare `C\\d{5}` →
    `kegg.compound:` + upper; `chebi:<digits>` / `CHEBI:<digits>` / bare
    digits → `chebi:` + digits without leading zeros; `mnx:<x>` / bare
    `MNXM\\d+` → `mnx:` + upper; `hmdb:<x>` / bare `HMDB\\d+` →
    `hmdb:HMDB` + 7-digit zero-padded number; `inchikey:<key>` / bare
    InChIKey → `inchikey:` + upper; `chebi.role:<n>` → lower-case prefix,
    digits without leading zeros; anything else
    (unknown prefix, a metabolite name) are returned unchanged.
    """
    if not isinstance(raw, str):
        return raw
    if ":" in raw:
        prefix, local = raw.split(":", 1)
        p = prefix.lower()
        if p == "kegg.compound":
            return f"kegg.compound:{local.upper()}"
        if p == "chebi":
            if _DIGITS_RE.match(local):
                return f"chebi:{int(local)}"
            return raw
        if p == "mnx":
            return f"mnx:{local.upper()}"
        if p == "hmdb":
            m = _HMDB_LOCAL_RE.match(local)
            return _hmdb_curie(m.group(1)) if m else f"hmdb:{local.upper()}"
        if p == "inchikey":
            return f"inchikey:{local.upper()}"
        if p == "chebi.role" and _DIGITS_RE.match(local):
            return f"chebi.role:{int(local)}"
        return raw
    if _KEGG_COMPOUND_BARE_RE.match(raw):
        return f"kegg.compound:{raw.upper()}"
    if _DIGITS_RE.match(raw):
        return f"chebi:{int(raw)}"
    if _MNXM_BARE_RE.match(raw):
        return f"mnx:{raw.upper()}"
    m = _HMDB_BARE_RE.match(raw)
    if m:
        return _hmdb_curie(m.group(1))
    if _INCHIKEY_RE.match(raw):
        return f"inchikey:{raw.upper()}"
    return raw


def _normalize_metabolite_curies(values: list[str] | None) -> list[str] | None:
    """`_normalize_metabolite_curie` over a list, deduped in first-seen
    order. `None` / `[]` returned unchanged."""
    if not values:
        return values
    return list(dict.fromkeys(_normalize_metabolite_curie(v) for v in values))


def _looks_like_metabolite_id(raw: str) -> bool:
    """True when `raw` normalises to a CURIE with a metabolite (or chemical
    role) prefix — see `_CANONICAL_METABOLITE_PREFIXES`.

    False means `raw` will be forwarded verbatim and land in `not_found` /
    `not_matched` — usually because the caller passed a metabolite NAME
    (e.g. 'glutamate') rather than an id (llm-review 2b.3 Task 5).
    """
    curie = _normalize_metabolite_curie(raw)
    if not isinstance(curie, str) or ":" not in curie:
        return False
    return curie.split(":", 1)[0].lower() in _CANONICAL_METABOLITE_PREFIXES


def _metabolite_id_shape_warnings(raw_ids: list[str] | None) -> list[str]:
    """One warning per entry in `raw_ids` that doesn't look like a
    metabolite id at all (see `_looks_like_metabolite_id`) — pointed at
    `list_metabolites(search_text=...)` to resolve a name to an id
    (llm-review 2b.3 Task 5). Call with the RAW caller input, before
    `_canonicalize_metabolite_ids` overwrites it.
    """
    if not raw_ids:
        return []
    return [
        f"'{raw}' is not a metabolite id — resolve names with "
        f"list_metabolites(search_text=...)"
        for raw in raw_ids
        if not _looks_like_metabolite_id(raw)
    ]


def _canonicalize_metabolite_ids(
    conn: GraphConnection, ids: list[str] | None,
    *, roles_are_targets: bool = False,
) -> tuple[list[str] | None, dict[str, list[str]], list[str]]:
    """Resolve metabolite identifiers (any id form, incl. retired ids) to
    canonical `Metabolite.id` in ONE KG round-trip.

    Each input is normalised to a CURIE (`_normalize_metabolite_curie`)
    and looked up by `build_resolve_metabolite_curies`: `Metabolite.id`
    first, then `Metabolite.all_identifiers`, then the diagnostic
    `recurated_from_ids`, `removed_stereo_xrefs` and `ChemicalRole` branches.

    Returns `(canonical_ids, resolved_aliases, warnings)`:
      - `canonical_ids`: input order preserved, resolved inputs replaced by
        their canonical id(s), duplicates removed (first-seen order).
        Recurated, role and unresolved inputs are kept verbatim (caller's
        form) so the existence probes report them in `not_found`.
        `None` / `[]` are returned unchanged with no query.
      - `resolved_aliases`: `{input: [canonical, ...]}` for every resolved
        input whose first canonical id differs from the raw input (case /
        prefix / retired-id normalisation); an input that already is the
        canonical id is not reported.
      - `warnings`: a recurated id (names the node now holding its paper
        measurements), a removed stereo-specific id (names the
        stereo-unspecified node it was removed from), a chemical-role id
        (names the role), and the defensive multi-match expansion.

    `roles_are_targets=True` (genes_by_metabolite / metabolites_by_gene,
    where `ChemicalRole` nodes are valid TCDB / GO transport targets): a
    chemical-role input is kept as its canonical `chebi.role:<n>` id (an
    input that changed is reported in `resolved_aliases`) and gets no
    "not a metabolite" warning.
    """
    if not ids:
        return ids, {}, []

    curie_of = {raw: _normalize_metabolite_curie(raw) for raw in ids}
    curies = list(dict.fromkeys(curie_of.values()))
    cypher, params = build_resolve_metabolite_curies(curies)
    rows = conn.execute_query(cypher, **params) or []
    lookup = {r["curie"]: r for r in rows}

    canonical: list[str] = []
    seen: set[str] = set()
    resolved: dict[str, list[str]] = {}
    warnings: list[str] = []
    warned: set[str] = set()

    def _push(x: str) -> None:
        if x not in seen:
            seen.add(x)
            canonical.append(x)

    def _warn(msg: str) -> None:
        if msg not in warned:
            warned.add(msg)
            warnings.append(msg)

    for raw in ids:
        row = lookup.get(curie_of[raw]) or {}
        matches = list(row.get("canonical") or [])
        if matches:
            if raw != matches[0] or len(matches) > 1:
                resolved[raw] = matches
            if len(matches) > 1:
                _warn(
                    f"'{raw}' resolved to {len(matches)} metabolites: "
                    f"{matches} — pass the canonical id to narrow."
                )
            for m in matches:
                _push(m)
            continue
        recurated = [t for t in (row.get("recurated_to") or []) if t.get("id")]
        stereo_from = [
            t for t in (row.get("stereo_removed_from") or []) if t.get("id")]
        roles = [r for r in (row.get("roles") or []) if r.get("id")]
        if roles and roles_are_targets and not (recurated or stereo_from):
            role_id = roles[0]["id"]
            if role_id != raw:
                resolved[raw] = [role_id]
            _push(role_id)
            continue
        _push(raw)
        if recurated:
            targets = ", ".join(f"{t['id']} ({t.get('name')})" for t in recurated)
            _warn(
                f"'{raw}' was removed; its paper measurements now live on "
                f"{targets} — pass that id to see them."
            )
        elif stereo_from:
            for t in stereo_from:
                _warn(
                    f"'{raw}' is a stereo-specific form with no node in the "
                    f"KG; it was removed from {t.get('name')} ({t['id']}), "
                    f"its stereo-unspecified form. Use that id, or a linked "
                    f"specific form (list_metabolites stereo_relatives)."
                )
        elif roles:
            for r in roles:
                _warn(
                    f"'{raw}' is the chemical role '{r.get('name')}' "
                    f"({r['id']}), not a metabolite — pass it to "
                    f"genes_by_metabolite / metabolites_by_gene for the genes "
                    f"that transport it (see docs://analysis/metabolites)."
                )

    return canonical, resolved, warnings


def _canonicalize_metabolite_id_params(
    conn: GraphConnection,
    metabolite_ids: list[str] | None,
    exclude_metabolite_ids: list[str] | None,
    *,
    roles_are_targets: bool = False,
) -> tuple[list[str] | None, list[str] | None, dict[str, list[str]], list[str]]:
    """Canonicalize `metabolite_ids` then `exclude_metabolite_ids`, merging
    the alias maps and collision warnings into one of each.
    `roles_are_targets` is passed to both `_canonicalize_metabolite_ids`
    calls."""
    mids, aliases, warnings = _canonicalize_metabolite_ids(
        conn, metabolite_ids, roles_are_targets=roles_are_targets)
    xids, x_aliases, x_warnings = _canonicalize_metabolite_ids(
        conn, exclude_metabolite_ids, roles_are_targets=roles_are_targets)
    merged = {**aliases, **x_aliases}
    merged_warnings = list(warnings)
    for w in x_warnings:
        if w not in merged_warnings:
            merged_warnings.append(w)
    return mids, xids, merged, merged_warnings


# `Metabolite.elements` stores case-sensitive one/two-letter symbols. The
# ~12 biologically common elements this KG's chemistry layer actually
# carries — accept a case-insensitive symbol (`n` -> `N`, `fe` -> `Fe`) or
# a full element name (`Nitrogen` -> `N`) for these, unambiguously; anything
# else is reported in `not_found.elements` (llm-review 2b.3 Task 5,
# resolution 2).
_VALID_ELEMENT_SYMBOLS = (
    "C", "H", "N", "O", "P", "S",
    "Fe", "Mg", "Mn", "Zn", "Cu", "Co", "Mo", "Ni", "Se",
)
_ELEMENT_NAME_TO_SYMBOL = {
    "carbon": "C", "hydrogen": "H", "nitrogen": "N", "oxygen": "O",
    "phosphorus": "P", "sulfur": "S", "sulphur": "S", "iron": "Fe",
    "magnesium": "Mg", "manganese": "Mn", "zinc": "Zn", "copper": "Cu",
    "cobalt": "Co", "molybdenum": "Mo", "nickel": "Ni", "selenium": "Se",
}
_ELEMENT_SYMBOL_LOWER = {s.lower(): s for s in _VALID_ELEMENT_SYMBOLS}


def _normalize_elements(
    elements: list[str] | None,
) -> tuple[list[str] | None, list[str]]:
    """Case-insensitive element-symbol / common-name normalisation for
    `list_metabolites(elements=)`.

    Accepts unchanged a correctly-cased symbol, silently normalises a
    case-insensitive one/two-letter symbol (`n` -> `N`, `fe` -> `Fe`) or a
    full element name (`Nitrogen` -> `N`) for the ~12 elements above.
    Anything else is left out of the returned filter list and reported
    back for the caller to place in `not_found.elements`.

    Returns `(normalized, unmatched)`:
      - `normalized`: recognized symbols only, in input order, `None` when
        every input failed to normalize (so the query builder sees "no
        filter" rather than an impossible empty-list AND). `None` / `[]`
        input is returned unchanged.
      - `unmatched`: inputs that matched neither a known symbol nor a
        known element name — verbatim, in input order.
    """
    if not elements:
        return elements, []
    normalized: list[str] = []
    unmatched: list[str] = []
    for raw in elements:
        if raw in _VALID_ELEMENT_SYMBOLS:
            normalized.append(raw)
            continue
        symbol = (
            _ELEMENT_NAME_TO_SYMBOL.get(raw.lower())
            or _ELEMENT_SYMBOL_LOWER.get(raw.lower())
        )
        if symbol:
            normalized.append(symbol)
        else:
            unmatched.append(raw)
    return (normalized or None), unmatched


def _no_formula_warning(n: int, param: str) -> str:
    """Warning for metabolites silently excluded by an element filter
    because they carry no formula (empty `m.elements`)."""
    return (
        f"{n} metabolites have no formula and can never match an element "
        "filter (often generic classes such as 'amino acid' or 'dipeptide'). "
        f"Re-run without {param} to inspect them."
    )


# list_metabolites row fields dropped when null (chebi_id) or null / empty
# (the sparse KEGG class lists, stereo_relatives).
_LM_SPARSE_FIELDS = (
    "chebi_id", "kegg_functional_categories", "kegg_brite_classes",
    "stereo_relatives",
)


def _with_not_classified(
    raw_freq: list[dict] | None, key_name: str, unclassified: int | None,
) -> list[dict]:
    """Rename apoc frequency rows to `{<key_name>, count}` (count desc, ties
    by name) and append the trailing `{<key_name>: "not classified",
    count: N}` entry — always present, even when N = 0."""
    rows = sorted(
        ({key_name: f["item"], "count": f["count"]} for f in raw_freq or []),
        key=lambda r: (-(r["count"] or 0), str(r[key_name])),
    )
    rows.append({key_name: "not classified", "count": int(unclassified or 0)})
    return rows


@listify_bare_str
def list_metabolites(
    search_text: str | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    kegg_compound_ids: list[str] | None = None,
    chebi_ids: list[str] | None = None,
    hmdb_ids: list[str] | None = None,
    mnxm_ids: list[str] | None = None,
    elements: list[str] | None = None,
    min_mass: float | None = None,
    max_mass: float | None = None,
    organism_names: list[str] | None = None,
    pathway_ids: list[str] | None = None,
    evidence_sources: list[str] | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
    structure_kind: list[str] | None = None,
    kegg_functional_categories: list[str] | None = None,
    kegg_brite_classes: list[str] | None = None,
) -> dict:
    """List metabolites in the chemistry layer with rich filtering.

    Returns dict with keys: total_entries, total_matching, returned, offset,
    truncated, top_organisms, top_metabolite_pathways, by_evidence_source,
    by_structure_kind, by_kegg_functional_category, by_kegg_brite_class,
    xref_coverage, mass_stats, by_measurement_coverage, score_max,
    score_median, not_found, resolved_aliases, warnings, results.
    Per result (compact): metabolite_id, name, formula, elements, mass,
    structure_kind (`defined` / `generic` / `polymer`; always present),
    kegg_functional_categories (sparse — absent when KEGG br08001 does not
    list the metabolite, ~90% of metabolites; absent is not 'none apply'),
    kegg_brite_classes (sparse — 'Tree: Class' from 7 other KEGG compound
    BRITE trees; absent for ~80% of metabolites),
    catalyst_gene_count (genes reaching this metabolite via Reaction —
    catalysis arm only; a transport-only metabolite reads 0 here, so use
    evidence_sources or transporter_gene_count > 0, NOT
    catalyst_gene_count == 0, to spot metabolomics-only metabolites),
    transporter_gene_count (genes reaching this metabolite through a
    deepest TCDB attachment — the same set genes_by_metabolite's transport
    rows enumerate, summed across organisms), organism_count,
    transporter_count, evidence_sources,
    chebi_id (sparse), pathway_ids, pathway_count, measured_assay_count,
    measured_paper_count, measured_organisms, measured_compartments.
    stereo_relatives (sparse — absent when the metabolite has no stereo
    or enantiomer edge): list of {metabolite_id, name, relation
    (`specific_form` / `unspecified_form` / `enantiomer`),
    catalyst_gene_count, transporter_gene_count}, sorted by relation then
    id. Counts never combine across stereo forms: a 0 catalyst_gene_count
    on a generic form (e.g. Cysteine) can be non-zero on its specific form
    (L-Cysteine).
    When verbose=True, also includes: inchikey, smiles, mnxm_id, hmdb_id,
    pathway_names. (For per-organism gene tallies, drill into
    genes_by_metabolite — slice-1 Tool #2.)
    by_measurement_coverage envelope: sub-rollups
    {by_paper_count: [{paper_count, n}], by_compartment: [{compartment, n}]}
    over the matched metabolite set.
    When search_text is provided, also includes score (per row) +
    score_max, score_median (envelope, otherwise None).

    exclude_metabolite_ids: Exclude metabolites with these IDs. Set-difference
        semantics with metabolite_ids — exclude wins on overlap (computed on
        the canonical ids, so `metabolite_ids=['C00064']` with
        `exclude_metabolite_ids=['kegg.compound:C00064']` excludes). Empty
        list is no-op.
    metabolite_ids / exclude_metabolite_ids: Any identifier of a metabolite
        resolves to its canonical `Metabolite.id` before the query runs —
        see "Metabolite ids" below.
    kegg_compound_ids / chebi_ids / hmdb_ids / mnxm_ids: Each value matches
        any of the metabolite's identifiers, including secondary and retired
        ones (`C00085`, `kegg.compound:C00085`, `14654`, `CHEBI:14654`,
        `HMDB02878`, `MNXM732398` all work). OR within a filter, AND across
        filters.
    structure_kind: `defined` (one molecule), `generic` (a class such as
        'amino acid'; generic formula, no mass) or `polymer` (OR). Values:
        list_filter_values('structure_kind').
    kegg_functional_categories: KEGG br08001 categories (OR). Hand-curated
        and partial: only ~10% of metabolites are listed, so a missing
        category means 'KEGG did not list it', not 'not in it' (fumarate is
        unclassified). Use it to describe or group results, not to exclude
        compounds; for an over-representation test the background must be
        the classified metabolites only. Values:
        list_filter_values('kegg_functional_category'). See
        docs://analysis/metabolites.
    kegg_brite_classes: Classes from 7 other KEGG compound BRITE trees, as
        'Tree: Class' (OR), e.g. 'Lipids: Fatty acyls'. Curated and partial
        (~20% of metabolites): unlisted = 'KEGG did not list it', not 'not in
        it'. Same background rule as kegg_functional_categories. Values:
        list_filter_values('kegg_brite_class').
    elements: Case-insensitive one/two-letter symbol (`n` -> `N`, `fe` ->
        `Fe`) or full element name (`Nitrogen` -> `N`) accepted for the
        ~12 elements this KG's chemistry layer carries (C, H, N, O, P, S,
        Fe, Mg, Mn, Zn, Cu, Co, Mo, Ni, Se); normalized silently.
        Anything else is dropped from the filter, reported in
        `not_found.elements`, and adds a warning. AND-of-presence
        semantics across the surviving (recognized) symbols. Metabolites
        with no formula (empty `elements`, often generic classes such as
        'amino acid') can never match; when the filter is active the
        envelope carries `no_formula_excluded` (int: metabolites passing
        every other filter but lacking a formula) and a warning fires when
        it is > 0. The key is absent when no element filter applies.

    Metabolite ids: `metabolite_ids` / `exclude_metabolite_ids` accept any
    form — canonical (`kegg.compound:C00064`), bare KEGG (`C00064`), ChEBI
    (`CHEBI:17234`, `17234`), HMDB (`HMDB0000122`, `HMDB02878`), MetaNetX
    (`MNXM1095050`, `mnx:WATER`), InChIKey — including secondary and retired
    ids. `resolved_aliases` maps each input that changed to the canonical
    id(s) it became. A removed id whose paper measurements moved to another
    metabolite, or a ChEBI chemical-role id, stays in `not_found` with a
    warning naming where to go instead. Anything else unresolved is kept
    verbatim, so it surfaces in `not_found` in the form you passed.

    Envelope breakdowns over the matched set (also on summary=True):
    by_structure_kind [{structure_kind, count}];
    by_kegg_functional_category [{kegg_functional_category, count}] and
    by_kegg_brite_class [{kegg_brite_class, count}] — count desc, a
    metabolite in two classes counts in both, and each list ends with a
    `"not classified"` entry (the matched metabolites KEGG does not list;
    present even at count 0). "not classified" is a label, not a filter
    value.

    Envelope also carries `resolved_aliases` (dict, `{input: [canonical,
    ...]}`; `{}` when none) and `warnings` (list of str; removed /
    chemical-role ids, a `metabolite_ids` / `exclude_metabolite_ids` entry
    matching no recognized id pattern at all — e.g. a metabolite NAME like
    'glutamate' — an unknown structure_kind / KEGG class value, an
    `elements` entry that isn't a recognized symbol or name, and
    no-formula metabolites excluded by the element filter).

    GO transport route: `evidence_sources=['go_transport']` keeps
    metabolites a GO term names as transported (any organism). Rows carry
    `go_transport_organism_names` (list[str]) and
    `go_transport_organism_count` (int): organisms with a gene directly
    annotated to such a term. Absent = no directly annotated gene path, not
    "no GO edge". `organism_names` matches an organism on either
    `organism_names` or `go_transport_organism_names`, and `top_organisms`
    counts that union once per metabolite.

    Raises:
        ValueError: if search_text is empty/whitespace, or evidence_sources
            contains values outside {"metabolism", "transport",
            "metabolomics", "go_transport"}.
    """
    search_text = _normalize_search_text(search_text)

    # 1. Validate search_text (non-empty when provided)
    if search_text is not None and not search_text.strip():
        raise ValueError("search_text must not be empty or whitespace.")

    # 1. Validate evidence_sources enum (defensive — MCP wrapper also gates)
    if evidence_sources is not None:
        invalid = [s for s in evidence_sources if s not in _VALID_EVIDENCE_SOURCES]
        if invalid:
            raise ValueError(
                f"evidence_sources contains invalid value(s) {invalid}; "
                f"allowed: {list(_VALID_EVIDENCE_SOURCES)}."
            )

    # 3. summary=True is sugar for limit=0
    if summary:
        limit = 0

    conn = _default_conn(conn)

    # 1b. Coerce bare / xref metabolite IDs to canonical Metabolite.id
    # before any other query and before the exclude-overlap set-difference.
    # Shape-check the RAW input first (llm-review 2b.3 Task 5) — an input
    # matching no known id pattern at all (e.g. a metabolite NAME like
    # 'glutamate') gets its own warning distinct from the alias-collision
    # warnings _canonicalize_metabolite_id_params produces.
    warnings = (
        _metabolite_id_shape_warnings(metabolite_ids)
        + _metabolite_id_shape_warnings(exclude_metabolite_ids)
    )
    metabolite_ids, exclude_metabolite_ids, resolved_aliases, _coerce_warnings = (
        _canonicalize_metabolite_id_params(
            conn, metabolite_ids, exclude_metabolite_ids)
    )
    warnings += _coerce_warnings

    # 1b'. Closed-vocab warnings (never raise; an unknown value matches
    # nothing) for the Metabolite classification filters.
    warnings += _closed_vocab_warnings(
        conn,
        structure_kind=structure_kind,
        kegg_functional_categories=kegg_functional_categories,
        kegg_brite_classes=kegg_brite_classes,
    )

    # 1c. Normalise `elements` (case-insensitive symbol / common name for
    # the ~12 recognized elements) — llm-review 2b.3 Task 5 resolution 2.
    # Unmatched entries are dropped from the filter, reported in
    # `not_found.elements`, and get a warning; a successful normalization
    # (even case- or name-form) is silent.
    elements, not_found_elements = _normalize_elements(elements)
    warnings += [
        f"'{raw}' is not a recognized element symbol or name "
        f"(supported: {', '.join(_VALID_ELEMENT_SYMBOLS)} or their full names)"
        for raw in not_found_elements
    ]

    # 2. Lowercase organism_names for WHERE
    organism_names_lc = (
        [o.lower() for o in organism_names] if organism_names else None
    )

    # Xref filters match `m.all_identifiers` (CURIEs) — normalise each
    # value with its own shape's rule (§B).
    filter_kwargs = dict(
        metabolite_ids=metabolite_ids,
        kegg_compound_ids=_normalize_metabolite_curies(kegg_compound_ids),
        chebi_ids=_normalize_metabolite_curies(chebi_ids),
        hmdb_ids=_normalize_metabolite_curies(hmdb_ids),
        mnxm_ids=_normalize_metabolite_curies(mnxm_ids),
        elements=elements,
        mass_min=min_mass,
        mass_max=max_mass,
        organism_names_lc=organism_names_lc,
        pathway_ids=pathway_ids,
        evidence_sources=evidence_sources,
        structure_kind=structure_kind,
        kegg_functional_categories=kegg_functional_categories,
        kegg_brite_classes=kegg_brite_classes,
    )
    if exclude_metabolite_ids:
        filter_kwargs["exclude_metabolite_ids"] = exclude_metabolite_ids

    def _run_summary(st=search_text, final=False):
        cypher, params = build_list_metabolites_summary(
            search_text=st, **filter_kwargs,
        )
        if final:
            return _run_fulltext(conn, cypher, params, st)[0]
        return conn.execute_query(cypher, **params)[0]

    def _run_detail(st=search_text):
        cypher, params = build_list_metabolites(
            search_text=st, **filter_kwargs,
            verbose=verbose, limit=limit, offset=offset,
        )
        return _run_fulltext(conn, cypher, params, st)

    # 4. Always run summary builder (with Lucene retry)
    effective_search = search_text
    try:
        raw_summary = _run_summary()
    except Neo4jClientError:
        if search_text:
            logger.debug(
                "list_metabolites: Lucene parse error, "
                "retrying with escaped query"
            )
            effective_search = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
            raw_summary = _run_summary(st=effective_search, final=True)
        else:
            raise

    # 4b. No-formula diagnostic (only when an element filter survives
    # normalisation): metabolites with empty `m.elements` can never match
    # the element filter, so count the ones that pass every other filter.
    no_formula_excluded: int | None = None
    if elements:
        nf_cypher, nf_params = build_list_metabolites_no_formula_count(
            search_text=effective_search, **filter_kwargs,
        )
        nf_rows = _run_fulltext(conn, nf_cypher, nf_params, effective_search)
        no_formula_excluded = int(
            (nf_rows[0].get("metabolites") if nf_rows else 0) or 0)
        if no_formula_excluded > 0:
            warnings.append(_no_formula_warning(no_formula_excluded, "elements"))

    # 5. Run detail builder when limit != 0
    if limit == 0:
        results = []
    else:
        results = _run_detail(st=effective_search)

    # 6. Sparse-strip null chebi_id, null / empty KEGG class lists
    # (absent = KEGG did not list the metabolite) and empty
    # stereo_relatives (absent = no stereo / enantiomer edge).
    results = [
        {k: v for k, v in row.items()
         if not (k in _LM_SPARSE_FIELDS and not v)}
        for row in results
    ]

    # 7. Compute typed not_found dict (one quick existence Cypher per filter)
    not_found: dict[str, list[str]] = {
        "metabolite_ids": [],
        "organism_names": [],
        "pathway_ids": [],
        "elements": not_found_elements,
    }
    if metabolite_ids:
        rows = conn.execute_query(
            "MATCH (m:Metabolite) WHERE m.id IN $ids "
            "RETURN collect(m.id) AS found",
            ids=metabolite_ids,
        )
        found = set(rows[0]["found"]) if rows else set()
        not_found["metabolite_ids"] = [
            x for x in metabolite_ids if x not in found
        ]
    if organism_names:
        rows = conn.execute_query(
            "MATCH (o:OrganismTaxon) "
            "WHERE toLower(o.preferred_name) IN $names "
            "RETURN collect(toLower(o.preferred_name)) AS found",
            names=[o.lower() for o in organism_names],
        )
        found = set(rows[0]["found"]) if rows else set()
        not_found["organism_names"] = [
            x for x in organism_names if x.lower() not in found
        ]
    if pathway_ids:
        rows = conn.execute_query(
            "MATCH (p:KeggTerm) WHERE p.id IN $ids "
            "RETURN collect(p.id) AS found",
            ids=pathway_ids,
        )
        found = set(rows[0]["found"]) if rows else set()
        not_found["pathway_ids"] = [
            x for x in pathway_ids if x not in found
        ]

    # 8. Assemble + return envelope
    total_matching = raw_summary.get("total_matching", 0)
    envelope = {
        "total_entries": raw_summary.get("total_entries", 0),
        "total_matching": total_matching,
        "top_organisms": raw_summary.get("top_organisms", []) or [],
        "top_metabolite_pathways": raw_summary.get(
            "top_metabolite_pathways", []
        ) or [],
        "by_evidence_source": _rename_freq(
            raw_summary.get("by_evidence_source", []) or [],
            "evidence_source",
        ),
        "by_structure_kind": _rename_freq(
            raw_summary.get("by_structure_kind", []) or [],
            "structure_kind",
        ),
        "by_kegg_functional_category": _with_not_classified(
            raw_summary.get("by_kegg_functional_category"),
            "kegg_functional_category",
            raw_summary.get("kegg_functional_unclassified"),
        ),
        "by_kegg_brite_class": _with_not_classified(
            raw_summary.get("by_kegg_brite_class"),
            "kegg_brite_class",
            raw_summary.get("kegg_brite_unclassified"),
        ),
        "xref_coverage": {
            "with_chebi": raw_summary.get("with_chebi", 0),
            "with_hmdb": raw_summary.get("with_hmdb", 0),
            "with_mnxm": raw_summary.get("with_mnxm", 0),
        },
        "mass_stats": {
            "mass_min": raw_summary.get("mass_min"),
            "mass_median": raw_summary.get("mass_median"),
            "mass_max": raw_summary.get("mass_max"),
        },
        # Phase 1 plumbing (spec §6.6): pass-through measurement-coverage
        # rollup surfaced by build_list_metabolites_summary. Two sub-rollups:
        # by_paper_count (distribution over m.measured_paper_count) and
        # by_compartment (frequency over m.measured_compartments). Both come
        # from apoc.coll.frequencies as [{item, count}] and need renaming to
        # the {paper_count, count} / {compartment, count} shape Pydantic
        # expects.
        "by_measurement_coverage": _rename_measurement_coverage(
            raw_summary.get("by_measurement_coverage"),
        ),
        "score_max": raw_summary.get("score_max") if search_text else None,
        "score_median": raw_summary.get("score_median") if search_text else None,
        "returned": len(results),
        "offset": offset,
        "truncated": total_matching > offset + len(results),
        "not_found": not_found,
        "resolved_aliases": resolved_aliases,
        "warnings": warnings,
        "results": results,
    }
    if no_formula_excluded is not None:
        envelope["no_formula_excluded"] = no_formula_excluded
    return envelope


# evidence_sources accepted by `genes_by_metabolite` — diverges intentionally
# from `_VALID_EVIDENCE_SOURCES` (which includes `"metabolomics"` for the
# metabolite-anchored `list_metabolites`). Gene-anchored tools have no
# metabolomics path (DerivedMetric → Metabolite carries no Gene anchor), so
# we reject `"metabolomics"` at the boundary instead of silently returning
# zero rows. Canonical arm order; also the default arm set.
_VALID_EVIDENCE_SOURCES_GBM = ("metabolism", "transport", "go_transport")

# Exact warning copy (docs/tool-specs/go-transport-surface.md §8).
_GO_EXCLUDED_TARGET_WARNING = (
    "'{id}' is excluded from the GO transport route by curation (coupling "
    "ion or upper-level class) — an empty GO answer is not biology; TCDB "
    "rows still answer."
)
_TCDB_EXCLUDED_TARGET_WARNING = (
    "'{id}' is excluded from the TCDB substrate route by curation (coupling "
    "ion or placeholder) — an empty TCDB answer is not biology."
)
_TRANSPORT_EXCLUDED_TARGET_WARNING = (
    "'{id}' is excluded from both transport routes (TCDB and GO) by "
    "curation (coupling ion or placeholder) — an empty transport answer is "
    "not biology."
)
_NEUROTRANSMITTER_ROLE_ID = "chebi.role:25512"
_NEUROTRANSMITTER_WARNING = (
    "chebi.role:25512 (neurotransmitter) on the GO route is mostly "
    "bacterial NSS amino-acid transporters, not neurotransmitter transport."
)


def _active_chemistry_arms(
    evidence_sources: list[str] | None,
) -> tuple[str, ...]:
    """Arms to run, in canonical order; all three when `evidence_sources`
    is None."""
    if evidence_sources is None:
        return _VALID_EVIDENCE_SOURCES_GBM
    return tuple(
        arm for arm in _VALID_EVIDENCE_SOURCES_GBM if arm in evidence_sources)


def _rows_by_go_term_depth(raw_summary: dict) -> list[dict]:
    """`[{go_term_depth, count}]` from the summary row, depth ascending."""
    return sorted(
        [
            {"go_term_depth": e["go_term_depth"], "count": e["count"]}
            for e in (raw_summary.get("rows_by_go_term_depth") or [])
        ],
        key=lambda r: r["go_term_depth"],
    )


# Sparse-strip: nullable result columns dropped when null. Per-arm-specific
# fields (reaction_id, transport_confidence, etc.) are NOT in this set —
# Phase 3 Item 6.1 keeps them as explicit None on cross-arm rows so every
# row carries identical keys. Only naturally-sparse fields (gene_name,
# product, formula, verbose-only IDs) appear here.
_GBM_SPARSE_FIELDS = (
    "gene_name",
    "product",
    "metabolite_formula",
    "metabolite_mass",
    "metabolite_chebi_id",
    # verbose fields — sparse-strip when null on the other arm or
    # when KG simply has no value
    "gene_category",
    "metabolite_inchikey",
    "metabolite_smiles",
    "metabolite_mnxm_id",
    "metabolite_hmdb_id",
    "reaction_mnxr_id",
    "reaction_rhea_ids",
    "tcdb_level_kind",
    "tc_class_id",
    "go_chebi_ids",
)


# TCDB family walk (`include_tcdb_family_substrates`): canonical route order
# for `by_tcdb_route`, and the cap on how many genes / nodes a hint warning
# names.
_TCDB_ROUTE_ORDER = ("direct", "family")
_TCDB_WARNING_MAX_NAMES = 8


def _by_tcdb_route(raw_summary: dict) -> list[dict]:
    """`by_tcdb_route` rollup: `{tcdb_route, count}` entries in route order
    (direct, then family) whatever the counts; routes with no rows absent."""
    counts = {
        e.get("tcdb_route"): e.get("count") or 0
        for e in (raw_summary.get("rows_by_tcdb_route") or [])
    }
    return [
        {"tcdb_route": route, "count": counts[route]}
        for route in _TCDB_ROUTE_ORDER if route in counts
    ]


def _tcdb_hint(conn: GraphConnection, cypher: str, params: dict) -> dict:
    """Run the family-substrates hint query; missing pieces default to
    zeros / [] so the envelope keys are always present."""
    rows = conn.execute_query(cypher, **params)
    row = dict(rows[0]) if rows else {}
    ns = row.get("tcdb_family_substrates_not_shown") or {}
    return {
        "not_shown": {
            "genes": ns.get("genes", 0) or 0,
            "metabolites": ns.get("metabolites", 0) or 0,
            "rows": ns.get("rows", 0) or 0,
        },
        "skipped": [
            dict(s) for s in (row.get("tcdb_family_substrates_skipped") or [])],
        "example_genes": list(row.get("example_genes") or []),
        "no_direct_genes": [
            dict(g) for g in (row.get("tcdb_no_direct_genes") or [])],
    }


def _empty_tcdb_hint() -> dict:
    return {"not_shown": {"genes": 0, "metabolites": 0, "rows": 0},
            "skipped": [], "example_genes": [], "no_direct_genes": []}


def _name_list(names: list[str], cap: int = _TCDB_WARNING_MAX_NAMES) -> str:
    out = ", ".join(names[:cap])
    if len(names) > cap:
        out += f" and {len(names) - cap} more"
    return out


def _tcdb_walk_off_warning() -> str:
    return (
        "include_tcdb_family_substrates applies to the transport (TCDB) arm "
        "only, which evidence_sources excluded — switch ignored."
    )


def _tcdb_breadth_cap_warning(skipped: list[dict]) -> str | None:
    """One warning naming the superfamily nodes whose family walk was
    skipped by the breadth cap, with the genes behind each."""
    if not skipped:
        return None
    by_node: dict[str, dict] = {}
    for s in skipped:
        node = by_node.setdefault(
            s.get("tcdb_id") or "", {"count": s.get("tcdb_substrate_count"),
                                     "genes": []})
        lt = s.get("locus_tag")
        if lt and lt not in node["genes"]:
            node["genes"].append(lt)
    parts = [
        f"{tid} ({info['count']} substrates; {_name_list(info['genes'])})"
        for tid, info in by_node.items()
    ]
    return (
        "Family walk skipped for nodes curated with over 200 substrates: "
        + "; ".join(parts)
        + ". These genes carry a superfamily-level TCDB call, so their "
        "substrate is unknown — tcdb_family_substrates_skipped lists them; "
        "ontology_term_details shows a node's substrate range."
    )


# GO-arm filters (go_namespace / go_evidence) on genes_by_metabolite and
# metabolites_by_gene. The namespace pair is structural (fixed by the
# gene→GO edge type); the evidence values live on the two gene→GO edges'
# ControlledVocabulary nodes (unioned; pivot fallback + warning).
_VALID_GO_NAMESPACES = ("molecular_function", "biological_process")
_GO_GENE_EVIDENCE_RELS = (
    "Gene_enables_molecular_function", "Gene_involved_in_biological_process",
)


def _validate_go_namespace(go_namespace: list[str] | None) -> None:
    """Raise ValueError on `go_namespace` values outside the GO pair."""
    if go_namespace is None:
        return
    invalid = [v for v in go_namespace if v not in _VALID_GO_NAMESPACES]
    if invalid:
        raise ValueError(
            f"go_namespace contains invalid value(s) {invalid}; "
            f"allowed: {list(_VALID_GO_NAMESPACES)}."
        )


def _validate_go_evidence(conn, go_evidence: list[str] | None) -> list[str]:
    """Validate `go_evidence` against the union of the two gene→GO edge
    `evidence` vocabularies.

    Raises ValueError (naming the allowed list) on unknown values. Returns
    the vocabulary warnings (pivot fallback when a ControlledVocabulary node
    is missing) — never raises for a missing node. An empty allowed set
    (neither node nor pivot yields values) skips the check.
    """
    if go_evidence is None:
        return []
    allowed: list[str] = []
    warnings: list[str] = []
    for rel in _GO_GENE_EVIDENCE_RELS:
        read = _read_vocab_values(conn, rel, "evidence", "edge")
        allowed.extend(v for v in read["values"] if v not in allowed)
        if read.get("warning"):
            warnings.append(read["warning"])
    if allowed:
        invalid = [v for v in go_evidence if v not in allowed]
        if invalid:
            raise ValueError(
                f"go_evidence contains invalid value(s) {invalid}; "
                f"allowed: {allowed}."
            )
    return warnings


def _go_arm_off_warning(
    go_namespace: list[str] | None, go_evidence: list[str] | None,
) -> str | None:
    """Warning for GO-arm filters set while `evidence_sources` excluded the
    GO arm; names only the param(s) actually set (non-empty). None when
    neither is set."""
    names = [
        n for n, v in (("go_namespace", go_namespace),
                       ("go_evidence", go_evidence))
        if v
    ]
    if not names:
        return None
    verb = "apply" if len(names) > 1 else "applies"
    return (
        f"{' / '.join(names)} {verb} to the go_transport arm only, which "
        "evidence_sources excluded — filter ignored."
    )


def _sorted_evidence_source_combinations(raw: list[dict] | None) -> list[dict]:
    """`by_evidence_source_combination` rollup: `{evidence_sources,
    pair_count}` entries sorted pair_count desc, then evidence_sources
    (deterministic across APOC's unordered sets). `[]` when absent."""
    return sorted(
        [
            {
                "evidence_sources": sorted(e.get("evidence_sources") or []),
                "pair_count": e.get("pair_count") or 0,
            }
            for e in (raw or [])
        ],
        key=lambda r: (-r["pair_count"], r["evidence_sources"]),
    )


_GO_NS_RANK = {"molecular_function": 0, "biological_process": 1}  # else 2
_GO_EVIDENCE_RANK = {
    "curated": 0, "family_inferred": 1, "domain_inferred": 2}  # else 3


def _identity_desc(row: dict) -> tuple:
    """`tcdb_identity` DESC NULLS LAST as a sort-key fragment."""
    ident = row.get("tcdb_identity")
    return (ident is None, -(ident or 0.0))


def _gbm_sort_key(row: dict) -> tuple:
    """Global sort key for genes_by_metabolite detail rows.

    Three tiers:
      0. metabolism and direct TCDB rows, by (metabolite_id, evidence_source
         (metabolism before transport), tcdb_identity desc with None last,
         secondary_id, locus_tag). `secondary_id` is `reaction_id` on
         metabolism rows and `tcdb_family_id` on transport rows.
      1. family-walk rows (`tcdb_route='family'`), by (metabolite_id,
         tcdb_identity desc with None last, tcdb_family_id, locus_tag), so
         the opt-in walk never pushes direct rows off the page.
      2. GO transport rows, by (go_term_depth, metabolite_id, namespace (MF
         before BP), go_evidence (curated < family_inferred <
         domain_inferred), go_term_id, locus_tag).

    The restriction of this key to each arm is its builder's ORDER BY.
    """
    if row.get("evidence_source") == "go_transport":
        return (
            2,
            row.get("go_term_depth") or 0,
            row.get("metabolite_id") or "",
            _GO_NS_RANK.get(row.get("go_namespace"), 2),
            _GO_EVIDENCE_RANK.get(row.get("go_evidence"), 3),
            row.get("go_term_id") or "",
            row.get("locus_tag") or "",
        )
    if row.get("tcdb_route") == "family":
        return (
            1,
            row.get("metabolite_id") or "",
            "",
            _identity_desc(row),
            row.get("tcdb_family_id") or "",
            row.get("locus_tag") or "",
        )
    if row.get("evidence_source") == "metabolism":
        secondary = row.get("reaction_id") or ""
    else:
        secondary = row.get("tcdb_family_id") or ""
    return (
        0,
        row.get("metabolite_id") or "",
        row.get("evidence_source") or "",
        _identity_desc(row),
        secondary,
        row.get("locus_tag") or "",
    )


def _chemistry_input_probes(
    conn: GraphConnection,
    metabolite_ids: list[str] | None,
    pathway_ids: list[str] | None,
    elements: list[str] | None = None,
) -> dict:
    """Shared existence probes for `genes_by_metabolite` / `metabolites_by_gene`.

    Both tools run the same three cheap existence checks twice per call —
    once in the organism-unresolved short-circuit (metabolite-side probes
    still run there since they don't depend on organism), once in the main
    path (llm-review 2b.3 Task 6, carried over from the 2b.1 final review's
    M4). Consolidated here so there is exactly one copy of each probe's
    Cypher.

    `elements` is optional — only `metabolites_by_gene` has an elements
    filter; `genes_by_metabolite` calls this with `elements=None` and gets
    `not_found_elements: []` back unconditionally. Each probe is skipped
    (no query dispatched) when its input is empty/None, mirroring each
    call site's pre-existing "only query when asked" discipline.

    `metabolite_ids` match `Metabolite` or `ChemicalRole` nodes.

    Returns `{"not_found_metabolite_ids": [...], "not_found_pathway_ids":
    [...], "not_found_elements": [...]}`.
    """
    if metabolite_ids:
        # ChemicalRole ids are valid transport targets (TCDB / GO role
        # edges), so they count as found. Label-scoped UNION keeps both
        # lookups on their id index.
        rows = conn.execute_query(
            "CALL { MATCH (m:Metabolite) WHERE m.id IN $ids RETURN m.id AS id "
            "UNION MATCH (r:ChemicalRole) WHERE r.id IN $ids RETURN r.id AS id } "
            "RETURN collect(id) AS found",
            ids=metabolite_ids,
        )
        found_metab = set(rows[0]["found"]) if rows else set()
        not_found_metabolite_ids = [
            x for x in metabolite_ids if x not in found_metab
        ]
    else:
        not_found_metabolite_ids = []

    if pathway_ids:
        rows = conn.execute_query(
            "MATCH (p:KeggTerm) WHERE p.id IN $ids "
            "RETURN collect(p.id) AS found",
            ids=pathway_ids,
        )
        found_paths = set(rows[0]["found"]) if rows else set()
        not_found_pathway_ids = [
            x for x in pathway_ids if x not in found_paths
        ]
    else:
        not_found_pathway_ids = []

    if elements:
        rows = conn.execute_query(
            "MATCH (m:Metabolite) "
            "WHERE size(m.elements) > 0 "
            "WITH apoc.coll.toSet(apoc.coll.flatten(collect(m.elements))) AS all_elements "
            "RETURN [e IN $elements WHERE e IN all_elements] AS found",
            elements=elements,
        )
        found_elems = set(rows[0]["found"]) if rows else set()
        not_found_elements = [e for e in elements if e not in found_elems]
    else:
        not_found_elements = []

    return {
        "not_found_metabolite_ids": not_found_metabolite_ids,
        "not_found_pathway_ids": not_found_pathway_ids,
        "not_found_elements": not_found_elements,
    }


# ---------------------------------------------------------------------------
# Stereo-form hint (backlog 2c.8 part 3) — shared by genes_by_metabolite and
# metabolites_by_gene. See docs/tool-specs/metabolite-stereo-hint.md.
# ---------------------------------------------------------------------------

# genes_by_metabolite filters that scope the relative counts identically to
# the caller's own by_metabolite entries.
_GBM_STEREO_FILTER_KEYS = (
    "ec_numbers", "mass_balance", "metabolite_pathway_ids",
    "gene_categories", "go_namespace", "go_evidence",
    "include_tcdb_family_substrates",
)

_STEREO_WARNING_MAX_SOURCES = 5


def _stereo_relatives_in_organism(
    conn: GraphConnection,
    metabolite_ids: list[str],
    organism: str,
    *,
    exclude_ids: list[str] | None,
    gbm_filters: dict | None,
    arms: tuple[str, ...],
    source_names: dict[str, str] | None = None,
    include_ancestors: bool = False,
) -> dict[str, list[dict]]:
    """Organism-scoped generic ↔ specific stereo relatives of `metabolite_ids`.

    When `source_names` is given, it is filled with `{source_id: name}` from
    the relatives query (no extra query).

    Returns `{source_id: [{metabolite_id, name, relation, reaction_count,
    transporter_count, gene_count}]}`. The counts are the relative's
    `by_metabolite` entry from `genes_by_metabolite` over the same organism,
    `gbm_filters`, `arms` and `include_ancestors` (GO arm). Relatives with
    no rows in the organism are
    dropped, and so are sources left with none. Relative order follows the
    builder (`relation`, then id).

    At most 2 queries: none when `metabolite_ids` is empty, and no summary
    query when no input has a stereo edge.
    """
    if not metabolite_ids:
        return {}
    rel_cypher, rel_params = build_metabolite_stereo_relatives(
        metabolite_ids=list(metabolite_ids),
        exclude_ids=list(exclude_ids) if exclude_ids is not None else None,
    )
    rel_rows = conn.execute_query(rel_cypher, **rel_params)
    if not rel_rows:
        return {}
    if source_names is not None:
        for r in rel_rows:
            if r.get("metabolite_name"):
                source_names.setdefault(r["metabolite_id"], r["metabolite_name"])

    relative_ids: list[str] = []
    for r in rel_rows:
        if r["relative_id"] not in relative_ids:
            relative_ids.append(r["relative_id"])

    filters = {
        k: v for k, v in (gbm_filters or {}).items()
        if k in _GBM_STEREO_FILTER_KEYS
    }
    sum_cypher, sum_params = build_genes_by_metabolite_summary(
        metabolite_ids=relative_ids,
        organism_names=[organism],
        exclude_metabolite_ids=None,
        arms=tuple(arms),
        include_ancestors=include_ancestors,
        **filters,
    )
    sum_rows = conn.execute_query(sum_cypher, **sum_params)
    raw = sum_rows[0] if sum_rows else {}
    entries = {
        e.get("metabolite_id"): e for e in (raw.get("by_metabolite") or [])
    }

    out: dict[str, list[dict]] = {}
    for r in rel_rows:
        entry = entries.get(r["relative_id"])
        if not entry or not (entry.get("gene_count") or 0):
            continue
        out.setdefault(r["metabolite_id"], []).append({
            "metabolite_id": r["relative_id"],
            "name": r.get("relative_name") or entry.get("name"),
            "relation": r["relation"],
            "reaction_count": entry.get("reaction_count", 0) or 0,
            "transporter_count": entry.get("transporter_count", 0) or 0,
            "gene_count": entry.get("gene_count", 0) or 0,
        })
    return out


def _stereo_hint_warning(
    stereo_relatives: dict[str, list[dict]],
    source_names: dict[str, str],
    *,
    suggest_include: bool,
) -> str:
    """One warning naming up to 5 sources and their organism-scoped relatives."""

    def _label(mid: str, name: str | None) -> str:
        return f"{name or mid} ({mid})"

    def _counts(r: dict) -> str:
        n_rx, n_tf = r["reaction_count"], r["transporter_count"]
        return (f"{n_rx} reaction{'' if n_rx == 1 else 's'}, "
                f"{n_tf} transporter famil{'y' if n_tf == 1 else 'ies'}")

    sources = list(stereo_relatives)
    parts = []
    for src in sources[:_STEREO_WARNING_MAX_SOURCES]:
        rels = " and ".join(
            f"{_label(r['metabolite_id'], r.get('name'))}: {_counts(r)}"
            for r in stereo_relatives[src]
        )
        parts.append(f"{_label(src, source_names.get(src))} → {rels}")
    text = "Stereo forms hold more rows: " + "; ".join(parts)
    extra = len(sources) - _STEREO_WARNING_MAX_SOURCES
    if extra > 0:
        text += f", and {extra} more"
    text += ". Counts never combine across stereo forms, see stereo_relatives."
    if suggest_include:
        text += (" Re-run with include_stereo_forms=True to add them "
                 "(rows tagged via_stereo_form_of).")
    return text


@listify_bare_str
def genes_by_metabolite(
    metabolite_ids: list[str],
    organism: str,
    *,
    exclude_metabolite_ids: list[str] | None = None,
    ec_numbers: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    mass_balance: str | None = None,
    gene_categories: list[str] | None = None,
    evidence_sources: list[str] | None = None,
    include_tcdb_family_substrates: bool = False,
    include_stereo_forms: bool = False,
    go_include_ancestors: bool = False,
    go_namespace: list[str] | None = None,
    go_evidence: list[str] | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = 10,
    offset: int = 0,
    conn: GraphConnection | None = None,
) -> dict:
    """Find genes connected to specified metabolites in one organism.

    Three evidence arms (joined api-side, not via Cypher UNION), each row
    labelled by `evidence_source`, never blended:
      - metabolism: `Gene → Reaction → Metabolite`
      - transport:  `Gene → TcdbFamily → Metabolite | ChemicalRole`, over
        the gene's `tcdb_gate='direct'` edges only: each points at a TC
        system, and the row's substrate is one the system is curated with.
        Over `target_kind='metabolite'` rows these are the same (gene,
        metabolite) set as the KG's `transported_metabolite_count` /
        `transporter_gene_count`.
      - go_transport: `Gene → GO term → Metabolite | ChemicalRole`, where GO
        defines the term as moving the target (`has primary input`).
    `evidence_sources=None` runs all three.

    Path-scoped filters narrow only their own arm; the other arms run
    unfiltered: `ec_numbers` / `mass_balance` (metabolism) never touch
    transport or GO rows. Shared filters
    (`exclude_metabolite_ids`, `metabolite_pathway_ids`, `gene_categories`)
    apply to all three. Use `evidence_sources` to suppress an entire arm.

    metabolite_ids may include ChEBI chemical-role ids (`chebi.role:26672`
    siderophore); they reach TCDB and GO role edges. A role id with no rows
    in the organism is in `not_matched`, not `not_found`.

    GO transport rows (`evidence_source='go_transport'`) carry the gene's
    own GO term and the gene→GO edge, all None on the other arms:
      - `go_term_id` / `go_term_name`: the gene's own GO term. GO defines
        the term as moving the target — a term definition, not a gene fact;
        whether the gene deserves the term is `go_evidence` / `go_sources`.
      - `go_namespace` (`molecular_function` | `biological_process`): BP
        terms are broader (storage, regulation, accessory subunits), so a
        BP row does not make the gene a transporter.
      - `go_evidence` (`curated` | `family_inferred` | `domain_inferred`)
        and `go_sources` (list[str]): the gene→GO edge.
      - `go_term_depth` (int): 0 = the own term names the target; n = the
        target is reached through an is_a ancestor n hops up
        (`go_include_ancestors=True` only).
      - `go_axiom_term_id` / `go_axiom_term_name`: the term whose axiom
        names the target (= the own term at depth 0).
      - verbose `go_chebi_ids` (list[str]): ChEBI ids as GO states them.
    Every row of every arm carries `target_kind` (`metabolite` |
    `chemical_role`). Role rows (TCDB or GO) have `metabolite_id` = the
    role id, `metabolite_name` = the role name and no formula / mass.

    go_include_ancestors: Also return GO rows that reach a target through
        an is_a ancestor of the gene's own term (one row per gene × own term
        × target at the fewest hops), only for (gene, target) pairs with no
        direct GO path. Default False (direct rows only).
    go_namespace: GO-arm filter, list of `molecular_function` /
        `biological_process` (the gene→GO edge type fixes the namespace).
        Unknown values raise ValueError naming the allowed pair.
    go_evidence: GO-arm filter on the gene→GO edge `evidence`, validated
        against the union of the `Gene_enables_molecular_function.evidence`
        / `Gene_involved_in_biological_process.evidence` ControlledVocabulary
        nodes (pivot fallback + warning when a node is missing). Unknown
        values raise ValueError listing the allowed values.
    Both GO filters narrow only `go_transport` rows (metabolism / transport
    rows untouched), apply to direct and inherited GO rows, and reach every
    GO-emitting query (detail, summary, stereo-relative counts). The
    inherited branch's "no direct GO path for the pair" check stays
    unfiltered, so a filtered result is always a subset of the unfiltered
    one. When `evidence_sources` excludes `go_transport` the filters are
    ignored and a warning is appended: `"go_namespace / go_evidence apply
    to the go_transport arm only, which evidence_sources excluded — filter
    ignored."` (naming only the param(s) set).

    Transport rows carry these TCDB fields (explicit None on metabolism and
    GO rows):
      - `tcdb_route` (`direct` | `family`): `direct` rows come from a
        system the gene points at directly; `family` rows come from the
        opt-in family walk (see `include_tcdb_family_substrates`).
      - `tcdb_calls` (list[str]): the call kinds (`diamond_best_hit`,
        `diamond_tier`, `eggnog`) on the gene's TCDB edges anywhere on the
        row node's lineage, in that order. `diamond_best_hit` and
        `diamond_tier` come from one DIAMOND run, so only eggNOG plus a
        DIAMOND kind is independent agreement.
      - `tcdb_identity` (float | None, percent): identity of the gene's
        representative edge to the attached node (best hit, then tier, then
        eggNOG). None when that edge is eggNOG. Rank with it within a route.
      - `tcdb_direction` (`uptake` | `export` | `unknown`): the node's
        TCDB-stated direction, not a per-gene fact.
      - `attached_tcdb_id`: the TC node the gene's edge points at. Equals
        `tcdb_family_id` on every row.
      - `tcdb_substrate_system_count` (int | None): on `family` rows, how
        many systems under the attached node are curated with the
        metabolite; None on `direct` rows.

    include_tcdb_family_substrates: Also return `tcdb_route='family'` rows
        (default False). This is a fallback for genes TCDB could not place
        in a system. The walk starts from the gene's `tcdb_gate='annotated'`
        family / subfamily calls (the deepest per lineage, never above a
        direct system of the same gene, never on a node curated with over
        200 substrates) and reaches the substrates of every system under
        that node. One row per gene × attached node × metabolite; a (gene,
        metabolite) with a direct row gets no family row. Direct rows are
        unchanged. Family rows count in `by_evidence_source`,
        `by_evidence_source_combination` and the `multi_source_*` counts
        only when the switch is on. TCDB curates some catch-all substrates
        ("molecule", "Peptide", "Protein"); they pass through as curated.
        Ignored, with a warning, when `evidence_sources` excludes
        `transport`.

    Envelope TCDB keys:
      - `by_tcdb_route` (list of `{tcdb_route, count}`, direct then family).
      - `tcdb_family_substrates_not_shown` (dict `{genes, metabolites,
        rows}` | None): what passing `include_tcdb_family_substrates=True`
        would add; zeros when nothing; None when the walk is on (the rows
        are in `results`).
      - `tcdb_family_substrates_skipped` (list of `{locus_tag, tcdb_id,
        tcdb_substrate_count}`): genes whose walk start was removed by the
        200-substrate cap — a superfamily-level call, substrate unknown.
        Always computed; scoped to superfamilies whose systems carry a
        queried metabolite.
      - `by_metabolite[]` entries carry `tcdb_direct_rows` /
        `tcdb_family_rows`; `top_genes[]` entries carry `tcdb_direct_rows`,
        `tcdb_family_rows` and `tcdb_assignment_count` (KG precompute,
        distinct gated TCDB targets of the gene); `top_tcdb_families[]`
        entries carry `tcdb_route` and `direction`.
    `top_genes` / `top_reactions` / `top_tcdb_families` are capped to the
    first 10 entries (each already sorted desc by its ranking count) with
    a sparse `{key}_truncated=True` flag when capped; `summary=True` returns
    the full ranked list uncapped.

    TCDB warnings (transport arm active):
      - when `tcdb_family_substrates_not_shown.genes > 0`: `"N more genes
        reach these metabolites only through a TCDB family or subfamily
        call (e.g. phnD); pass include_tcdb_family_substrates=True ..."`,
        led by "No gene reaches these metabolites through a direct TCDB
        system call" when the direct arm is empty.
    No breadth-cap warning: `tcdb_family_substrates_skipped` is listed in
    the envelope only.
    Genes with only weak TCDB hits (`tcdb_gate='below_gate'`) never reach
    substrates here; `gene_ontology_terms(..., include_weak_tcdb_hits=True)`
    shows them.

    Detail sort: per metabolite, metabolism then direct transport rows
    (`tcdb_identity` desc, None last, then family / locus_tag); then every
    family-walk row (per metabolite, same tiebreakers); then every GO row,
    by `go_term_depth`, metabolite_id, MF before BP, curated <
    family_inferred < domain_inferred, go_term_id, locus_tag.

    GO envelope (GO arm active only): `rows_by_go_term_depth` (list of
    `{go_term_depth, count}`, depth ascending; `[]` when no GO rows);
    `by_evidence_source` gains `go_transport`; `by_metabolite[]` and
    `top_genes[]` entries carry `go_transport_rows` (int).

    Route agreement (always present): a pair is (gene, metabolite_id) after
    all filters; its evidence sources are the sorted arms with ≥1 row for
    it (`transport` is one route, direct or family; role ids are their own
    target). Envelope `by_evidence_source_combination`
    (list of `{evidence_sources: list[str], pair_count: int}`, sorted
    pair_count desc then evidence_sources; `[]` on an empty result).
    `by_metabolite[]` entries carry `multi_source_gene_count` (genes
    reaching that metabolite through ≥2 sources); `top_genes[]` entries
    carry `multi_source_metabolite_count`. Agreement = independent routes
    naming the same pair; the routes are correlated (InterPro2GO and eggNOG
    share homology), so it raises confidence without proving it, and a
    single-source pair is not wrong.

    Curated-exclusion warnings: one per requested id that the KG curated
    out of an active transport route (`kg_release_info`
    `kg.go_transport_excluded_targets` for GO,
    `kg.tcdb_substrate_excluded_targets` for TCDB: H+, Na+, placeholder
    and upper-level ChEBI classes). The text names the route(s) the id is
    excluded from — both (`"... excluded from both transport routes (TCDB
    and GO) by curation ..."`; also when only the GO arm is on), TCDB only,
    or GO only (`"... TCDB rows still answer."`) — and says an empty answer
    is not biology. GO arm
    only: when `chebi.role:25512` (neurotransmitter) is an input, a note
    that its GO rows are mostly bacterial NSS amino-acid transporters.

    Stereo forms: the KG keeps a stereo-unspecified metabolite (Cysteine)
    and its specific forms (L-Cysteine, D-Cysteine) as separate nodes, and
    no count combines across them. TCDB substrate lists name the generic
    form; KEGG reactions name the specific one.
      - Default (`include_stereo_forms=False`): envelope `stereo_relatives`
        (dict, `{input_id: [{metabolite_id, name, relation, reaction_count,
        transporter_count, gene_count}]}`; `{}` when none) lists each
        input's generic ↔ specific relatives that have rows in this
        organism, counted under the same filters and arms. Inputs in
        `not_matched` are covered too. Relatives you passed or excluded are
        never listed. `by_metabolite[*].stereo_relative_ids` (sparse) marks
        the inputs that have them, and one warning, first in `warnings`,
        names up to 5 of them.
      - `include_stereo_forms=True`: those relatives are queried too. Their
        rows and `by_metabolite` entries carry `via_stereo_form_of`
        (the input id that reached them; first input wins on a shared
        relative). Envelope `stereo_forms_added` (dict, `{input_id:
        [added_id, ...]}`; `{}` when none) records every added id; an added
        id with no rows is never in `not_matched`. No hint, no warning.
    Enantiomers (L ↔ D) are never hinted or added.

    include_stereo_forms: Also query the generic ↔ specific stereo forms of
        each metabolite_id (e.g. Cysteine ↔ L-Cysteine). Default False.
    exclude_metabolite_ids: Exclude metabolites with these IDs. Set-difference
        semantics with metabolite_ids — exclude wins on overlap (computed on
        the canonical ids). Empty list is no-op.
    metabolite_ids / exclude_metabolite_ids: Accept any metabolite id
        form — canonical (`kegg.compound:C00064`), bare KEGG (`C00064`),
        ChEBI (`CHEBI:17234`, `17234`), HMDB (`HMDB0000122`), MetaNetX
        (`MNXM1095050`), InChIKey — including secondary and retired ids;
        each resolves to the canonical `Metabolite.id` before the query
        runs. A ChEBI chemical-role id is kept as `chebi.role:<n>` and
        queried as a transport target. `resolved_aliases` in the envelope
        maps each input that changed to the canonical id(s) it became. A
        removed id whose paper measurements moved to another metabolite
        stays in `not_found` with a warning naming where to go instead;
        anything else unresolved is kept verbatim so it surfaces in
        `not_found` in the form you passed.

    Envelope also carries `resolved_aliases` (dict, `{input: [canonical,
    ...]}`, only inputs that changed; `{}` when none); removed metabolite
    ids, a `gene_categories` value not in the live vocabulary, and
    a `metabolite_ids` / `exclude_metabolite_ids` entry matching no
    recognized id pattern at all (e.g. a metabolite NAME like
    'glutamate') — `"'<v>' is not a metabolite id — resolve names with
    list_metabolites(search_text=...)"` — are appended to `warnings`.

    Raises:
        ValueError: if `evidence_sources` contains values outside
            ``("metabolism", "transport", "go_transport")``. Note this
            diverges from `list_metabolites` — gene-anchored tools reject
            ``"metabolomics"``. Also on unknown `go_namespace` or
            `go_evidence` values (raised even when the
            GO arm is off). Also if `organism` matches multiple
            organisms (be more specific) or names a taxon without genes;
            a name matching zero organisms
            does not raise — it returns an empty envelope with
            `not_found.organism` set.
    """
    # 1. Defense-in-depth validators (before any Cypher executes).
    if evidence_sources is not None:
        invalid = [
            s for s in evidence_sources
            if s not in _VALID_EVIDENCE_SOURCES_GBM
        ]
        if invalid:
            raise ValueError(
                f"evidence_sources contains invalid value(s) {invalid}; "
                f"allowed: {list(_VALID_EVIDENCE_SOURCES_GBM)}."
            )
    _validate_go_namespace(go_namespace)

    # Arm selection driven solely by evidence_sources (canonical order).
    active_arms = _active_chemistry_arms(evidence_sources)
    go_active = "go_transport" in active_arms
    tcdb_active = "transport" in active_arms

    conn = _default_conn(conn)
    go_filter_warnings = _validate_go_evidence(conn, go_evidence)
    # GO-arm filters apply to the GO arm only; with the arm off they are
    # ignored (None to every builder) and a warning names the set param(s).
    if not go_active:
        _off = _go_arm_off_warning(go_namespace, go_evidence)
        if _off:
            go_filter_warnings.append(_off)
        go_namespace = None
        go_evidence = None
    # The family walk extends the TCDB arm only; with the arm off the switch
    # is ignored with a warning (same rule as the GO-arm filters).
    if include_tcdb_family_substrates and not tcdb_active:
        go_filter_warnings.append(_tcdb_walk_off_warning())
        include_tcdb_family_substrates = False
    walk_on = bool(include_tcdb_family_substrates)

    # 1b. Coerce bare / xref metabolite IDs to canonical Metabolite.id
    # before any other query and before the exclude-overlap set-difference.
    # Shape-check the RAW input first (llm-review 2b.3 Task 5) — an input
    # matching no known id pattern at all (e.g. a metabolite NAME like
    # 'glutamate') gets its own warning distinct from the alias-collision
    # warnings _canonicalize_metabolite_id_params produces.
    alias_warnings = (
        _metabolite_id_shape_warnings(metabolite_ids)
        + _metabolite_id_shape_warnings(exclude_metabolite_ids)
    )
    metabolite_ids, exclude_metabolite_ids, resolved_aliases, _coerce_warnings = (
        _canonicalize_metabolite_id_params(
            conn, metabolite_ids, exclude_metabolite_ids,
            roles_are_targets=True)
    )
    alias_warnings += _coerce_warnings + go_filter_warnings

    # 1c. Pre-validate & resolve organism to its canonical preferred_name.
    # Both the builders' organism filter and the existence probe (step 6
    # below) need the canonical form — a genus word (e.g. 'Prochlorococcus')
    # resolves to every strain instead of the single organism intended.
    # Ambiguous input propagates the ValueError (mirrors
    # `differential_expression_by_gene`); input matching zero organisms
    # short-circuits to an empty envelope with `not_found.organism` set —
    # the metabolite-side probes still run since they don't depend on
    # organism.
    try:
        organism_resolved = _validate_organism_inputs(organism, None, None, conn)
    except ValueError as e:
        if "no organism matching" not in str(e):
            raise
        _probes = _chemistry_input_probes(
            conn, metabolite_ids, metabolite_pathway_ids)
        not_found_metab = _probes["not_found_metabolite_ids"]
        not_found_paths = _probes["not_found_pathway_ids"]
        empty = {
            "total_matching": 0,
            "returned": 0,
            "offset": offset,
            "truncated": False,
            "warnings": list(alias_warnings) + _closed_vocab_warnings(
                conn, gene_categories=gene_categories),
            "resolved_aliases": resolved_aliases,
            "not_found": {
                "metabolite_ids": not_found_metab,
                "organism": organism,
                "metabolite_pathway_ids": not_found_paths,
            },
            "not_matched": [],
            "by_metabolite": [],
            "by_evidence_source": [],
            "by_evidence_source_combination": [],
            "by_tcdb_route": [],
            "tcdb_family_substrates_not_shown": (
                None if walk_on
                else {"genes": 0, "metabolites": 0, "rows": 0}),
            "tcdb_family_substrates_skipped": [],
            "top_reactions": [],
            "top_tcdb_families": [],
            "top_gene_categories": [],
            "top_genes": [],
            "gene_count_total": 0,
            "reaction_count_total": 0,
            "transporter_count_total": 0,
            "metabolite_count_total": 0,
            "stereo_relatives": {},
            "stereo_forms_added": {},
            "results": [],
        }
        if go_active:
            empty["rows_by_go_term_depth"] = []
        return empty
    organism = organism_resolved

    # 2b. Stereo forms. Relatives the caller already passed or excluded are
    # never hinted or added. In expansion mode the relative ids join the
    # query list; `stereo_added` maps relative → the first input (in input
    # order) that reached it. `caller_ids` keeps not_found / not_matched
    # scoped to what the caller passed.
    caller_ids = list(metabolite_ids)
    stereo_exclude_ids = list(dict.fromkeys(
        caller_ids + list(exclude_metabolite_ids or [])))
    # An input that is also excluded is not a stereo source either.
    stereo_source_ids = [
        m for m in caller_ids if m not in set(exclude_metabolite_ids or [])]
    stereo_added: dict[str, str] = {}
    stereo_forms_added: dict[str, list[str]] = {}
    if include_stereo_forms and stereo_source_ids:
        rel_cypher, rel_params = build_metabolite_stereo_relatives(
            metabolite_ids=stereo_source_ids, exclude_ids=stereo_exclude_ids,
        )
        rel_by_source: dict[str, list[str]] = {}
        for r in conn.execute_query(rel_cypher, **rel_params) or []:
            rel_by_source.setdefault(r["metabolite_id"], []).append(
                r["relative_id"])
        for src in stereo_source_ids:
            for rid in rel_by_source.get(src, []):
                if rid in stereo_added:
                    continue
                stereo_added[rid] = src
                stereo_forms_added.setdefault(src, []).append(rid)
        metabolite_ids = caller_ids + list(stereo_added)

    # 3. Always run summary builder (envelope rollups even when
    # summary=True).
    sum_cypher, sum_params = build_genes_by_metabolite_summary(
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        organism_names=[organism],
        ec_numbers=ec_numbers,
        mass_balance=mass_balance,
        metabolite_pathway_ids=metabolite_pathway_ids,
        gene_categories=gene_categories,
        arms=active_arms,
        include_ancestors=go_include_ancestors,
        go_namespace=go_namespace,
        go_evidence=go_evidence,
        include_tcdb_family_substrates=walk_on,
    )
    summary_rows = conn.execute_query(sum_cypher, **sum_params)
    raw_summary = summary_rows[0] if summary_rows else {}

    total_matching = raw_summary.get("total_matching", 0) or 0
    gene_count_total = raw_summary.get("gene_count_total", 0) or 0
    by_metabolite = raw_summary.get("by_metabolite", []) or []

    # 4. Detail collection — Mode 1 (single arm), Mode 2 (summary), or
    # Mode 3 (several arms: over-fetch + concat + global sort + slice).
    # Each arm builder takes only the filters it owns: ec_numbers /
    # mass_balance are metabolism-only, include_ancestors GO-only. The
    # family walk (opt-in) is its own detail query next to the direct
    # transport arm.
    def _arm_query(arm: str, arm_limit: int, arm_offset: int):
        if arm == "metabolism":
            return build_genes_by_metabolite_metabolism(
                metabolite_ids=metabolite_ids,
                exclude_metabolite_ids=exclude_metabolite_ids,
                organism_names=[organism],
                ec_numbers=ec_numbers,
                mass_balance=mass_balance,
                metabolite_pathway_ids=metabolite_pathway_ids,
                gene_categories=gene_categories,
                verbose=verbose,
                limit=arm_limit,
                offset=arm_offset,
            )
        if arm == "transport":
            return build_genes_by_metabolite_transport(
                metabolite_ids=metabolite_ids,
                exclude_metabolite_ids=exclude_metabolite_ids,
                organism_names=[organism],
                metabolite_pathway_ids=metabolite_pathway_ids,
                gene_categories=gene_categories,
                verbose=verbose,
                limit=arm_limit,
                offset=arm_offset,
            )
        if arm == "tcdb_family":
            return build_genes_by_metabolite_tcdb_family(
                metabolite_ids=metabolite_ids,
                exclude_metabolite_ids=exclude_metabolite_ids,
                organism_names=[organism],
                metabolite_pathway_ids=metabolite_pathway_ids,
                gene_categories=gene_categories,
                verbose=verbose,
                limit=arm_limit,
                offset=arm_offset,
            )
        return build_genes_by_metabolite_go_transport(
            metabolite_ids=metabolite_ids,
            organism_names=[organism],
            exclude_metabolite_ids=exclude_metabolite_ids,
            metabolite_pathway_ids=metabolite_pathway_ids,
            gene_categories=gene_categories,
            include_ancestors=go_include_ancestors,
            go_namespace=go_namespace,
            go_evidence=go_evidence,
            verbose=verbose,
            limit=arm_limit,
            offset=arm_offset,
        )

    detail_arms = tuple(
        a for arm in active_arms
        for a in ((arm, "tcdb_family") if arm == "transport" and walk_on
                  else (arm,))
    )
    results: list[dict]
    if summary:
        results = []
    elif offset >= total_matching:
        # Deep-paging guardrail: short-circuit; don't touch detail arms
        # but still run existence probes so not_found is populated.
        results = []
    elif len(detail_arms) == 1:
        # Mode 1: pass limit + offset directly into the single arm.
        cypher, params = _arm_query(detail_arms[0], limit, offset)
        results = list(conn.execute_query(cypher, **params))
    else:
        # Mode 3: over-fetch limit+offset per arm, concat, global-sort,
        # slice. Each builder's ORDER BY is the restriction of
        # _gbm_sort_key to its arm, so the slice is exact.
        per_arm_fetch = None if limit is None else limit + offset
        combined: list[dict] = []
        for arm in detail_arms:
            cypher, params = _arm_query(arm, per_arm_fetch, 0)
            combined.extend(conn.execute_query(cypher, **params))
        combined.sort(key=_gbm_sort_key)
        results = (combined[offset:] if limit is None
                   else combined[offset:offset + limit])

    # 5. Sparse-strip nullable result columns; tag rows reached through an
    # added stereo form (expansion mode only).
    results = [
        {k: v for k, v in row.items()
         if not (k in _GBM_SPARSE_FIELDS and v is None)}
        for row in results
    ]
    if stereo_added:
        for row in results:
            src = stereo_added.get(row.get("metabolite_id"))
            if src is not None:
                row["via_stereo_form_of"] = src

    # 6-7. Compute not_found.metabolite_ids / not_found.metabolite_pathway_ids
    # via the shared existence probes (also used by the organism-unresolved
    # short-circuit above). Scoped to the caller's ids: added stereo forms
    # are recorded in stereo_forms_added, never in not_found / not_matched.
    metabolite_ids = caller_ids
    _probes = _chemistry_input_probes(conn, metabolite_ids, metabolite_pathway_ids)
    not_found_metab = _probes["not_found_metabolite_ids"]
    not_found_paths = _probes["not_found_pathway_ids"]

    # 8. not_found.organism — organism existence was already validated in
    # step 1c (_validate_organism_inputs); reaching here means it resolved,
    # so this is always None. A zero-row slice (gene_count_total == 0) is a
    # legitimate empty result, not an invalid organism — the short-circuit
    # in step 1c is the only path that sets this field.
    not_found_org = None

    # 9. not_matched: input metabolite_ids that exist as Metabolite nodes
    # but produced 0 rows in this organism slice. Computed as
    # `(input - not_found.metabolite_ids) - <ids present in by_metabolite>`.
    summary_metab_ids = {
        entry.get("metabolite_id") for entry in by_metabolite
    }
    not_found_set = set(not_found_metab)
    not_matched = [
        mid for mid in metabolite_ids
        if mid not in not_found_set and mid not in summary_metab_ids
    ]

    # 10. Build envelope rollups from the summary builder output.
    # APOC's coll.toSet() yields unordered arrays — we sort api-side for
    # deterministic snapshots, and slice top_* arrays to the spec'd top-10.
    rows_by_es = raw_summary.get("rows_by_evidence_source", []) or []

    by_evidence_source = sorted(
        [
            {"evidence_source": e["evidence_source"], "count": e["count"]}
            for e in rows_by_es
        ],
        key=lambda r: (-r["count"], r["evidence_source"]),
    )
    by_tcdb_route = _by_tcdb_route(raw_summary)

    # by_metabolite: bounded by input size; sort by metabolite_id asc, no slice.
    by_metabolite = sorted(
        by_metabolite,
        key=lambda r: r.get("metabolite_id") or "",
    )

    # 10b. Stereo hint (default mode): organism-scoped generic ↔ specific
    # relatives of every existing input (not_matched inputs included), under
    # the call's own filters and arms. Expansion mode instead tags the
    # entries of added relatives.
    stereo_relatives: dict[str, list[dict]] = {}
    stereo_source_names: dict[str, str] = {}
    if include_stereo_forms:
        if stereo_added:
            by_metabolite = [
                {**e, "via_stereo_form_of": stereo_added[e["metabolite_id"]]}
                if e.get("metabolite_id") in stereo_added else e
                for e in by_metabolite
            ]
    else:
        stereo_relatives = _stereo_relatives_in_organism(
            conn,
            [m for m in stereo_source_ids if m not in not_found_set],
            organism,
            exclude_ids=stereo_exclude_ids,
            source_names=stereo_source_names,
            gbm_filters={
                "ec_numbers": ec_numbers,
                "mass_balance": mass_balance,
                "metabolite_pathway_ids": metabolite_pathway_ids,
                "gene_categories": gene_categories,
                "go_namespace": go_namespace,
                "go_evidence": go_evidence,
                "include_tcdb_family_substrates": walk_on,
            },
            arms=active_arms,
            include_ancestors=go_include_ancestors,
        )
        if stereo_relatives:
            by_metabolite = [
                {**e, "stereo_relative_ids": [
                    r["metabolite_id"]
                    for r in stereo_relatives[e["metabolite_id"]]]}
                if e.get("metabolite_id") in stereo_relatives else e
                for e in by_metabolite
            ]

    # top_* envelopes: sort by gene_count desc + stable tiebreaker, full list
    # here — _cap_breakdowns below caps to 10 on detail calls and keeps the
    # full list when summary=True (top_gene_categories keeps its unconditional
    # top-10 cap; it's not part of the summary/detail parity contract).
    top_reactions = sorted(
        raw_summary.get("top_reactions", []) or [],
        key=lambda r: (-(r.get("gene_count") or 0), r.get("reaction_id") or ""),
    )
    top_tcdb_families = sorted(
        raw_summary.get("top_tcdb_families", []) or [],
        key=lambda r: (
            -(r.get("gene_count") or 0),
            r.get("tcdb_family_id") or "",
        ),
    )
    top_gene_categories = sorted(
        raw_summary.get("top_gene_categories", []) or [],
        key=lambda r: (-(r.get("gene_count") or 0), r.get("category") or ""),
    )[:10]
    # top_genes ranked by combined reaction + transporter breadth (per spec
    # § "Return envelope" line 366 / GbmTopGene docstring), with locus_tag
    # tiebreaker (gene_name may be None and would TypeError on sort).
    # Entries carry the per-route row counts and the KG's
    # `tcdb_assignment_count` (0 default, so every entry has identical keys).
    top_genes = sorted(
        [
            {
                **r,
                "tcdb_direct_rows": r.get("tcdb_direct_rows") or 0,
                "tcdb_family_rows": r.get("tcdb_family_rows") or 0,
                "tcdb_assignment_count": r.get("tcdb_assignment_count") or 0,
            }
            for r in (raw_summary.get("top_genes", []) or [])
        ],
        key=lambda r: (
            -((r.get("reaction_count") or 0) + (r.get("transporter_count") or 0)),
            r.get("locus_tag") or "",
        ),
    )

    # 11. TCDB family-substrates hint (transport arm active): what the
    # opt-in walk would add (walk off) and the breadth-capped starts
    # (always). One extra query.
    if tcdb_active:
        hint_cypher, hint_params = build_genes_by_metabolite_tcdb_family_hint(
            metabolite_ids=metabolite_ids,
            exclude_metabolite_ids=exclude_metabolite_ids,
            organism_names=[organism],
            metabolite_pathway_ids=metabolite_pathway_ids,
            gene_categories=gene_categories,
        )
        hint = _tcdb_hint(conn, hint_cypher, hint_params)
    else:
        hint = _empty_tcdb_hint()
    warnings: list[str] = list(alias_warnings) + _closed_vocab_warnings(
        conn, gene_categories=gene_categories)
    n_hint_genes = hint["not_shown"]["genes"]
    if tcdb_active and not walk_on and n_hint_genes > 0:
        direct_rows = next(
            (e["count"] for e in by_tcdb_route if e["tcdb_route"] == "direct"),
            0)
        examples = (f" (e.g. {_name_list(hint['example_genes'], 3)})"
                    if hint["example_genes"] else "")
        genes_phrase = (f"{n_hint_genes} gene reaches" if n_hint_genes == 1
                        else f"{n_hint_genes} genes reach")
        tail = (
            f"these metabolites only through a TCDB family or subfamily "
            f"call{examples}; pass include_tcdb_family_substrates=True to add "
            "those rows (counts in tcdb_family_substrates_not_shown)."
        )
        if direct_rows == 0:
            warnings.append(
                "No gene reaches these metabolites through a direct TCDB "
                f"system call in this organism. {genes_phrase} {tail}")
        else:
            more = genes_phrase.replace(" gene", " more gene", 1)
            warnings.append(f"{more} {tail}")
    # No breadth-cap warning here (spec decision 7): ABC 3.A.1 covers most
    # substrates, so it would name the same genes for almost any query. The
    # envelope keeps tcdb_family_substrates_skipped.
    # 11b. Curated-exclusion warnings: one per requested id the KG curated
    # out of an active transport route (TCDB and / or GO), and the GO
    # neurotransmitter-role caveat.
    if (go_active or tcdb_active) and caller_ids:
        go_excluded = _go_transport_excluded_targets(conn)
        tcdb_excluded = _tcdb_substrate_excluded_targets(conn)
        # Normalise first: an excluded id with no Metabolite node passes
        # alias resolution unchanged, so `CHEBI:23906` / bare `23906`
        # would otherwise miss the canonical `chebi:23906` entry.
        for mid in caller_ids:
            canon = _normalize_metabolite_curie(mid)
            in_go = go_active and canon in go_excluded
            # A GO hit names TCDB too even with the TCDB arm off, so the
            # GO-only text ("TCDB rows still answer") is never wrong.
            in_tcdb = canon in tcdb_excluded and (tcdb_active or in_go)
            if in_go and in_tcdb:
                template = _TRANSPORT_EXCLUDED_TARGET_WARNING
            elif in_go:
                template = _GO_EXCLUDED_TARGET_WARNING
            elif in_tcdb:
                template = _TCDB_EXCLUDED_TARGET_WARNING
            else:
                continue
            warnings.append(template.format(id=canon))
        if go_active and _NEUROTRANSMITTER_ROLE_ID in caller_ids:
            warnings.append(_NEUROTRANSMITTER_WARNING)
    if stereo_relatives:
        source_names = {
            e.get("metabolite_id"): e.get("name") for e in by_metabolite
            if e.get("name")}
        source_names.update(stereo_source_names)
        warnings.insert(0, _stereo_hint_warning(
            stereo_relatives, source_names, suggest_include=True))

    # 12. Assemble + return envelope.
    not_found = {
        "metabolite_ids": not_found_metab,
        "organism": not_found_org,
        "metabolite_pathway_ids": not_found_paths,
    }

    envelope = {
        "total_matching": total_matching,
        "returned": len(results),
        "offset": offset,
        # Per spec § "Result-size controls" line 966 + Pydantic doc:
        # truncated iff (offset + limit) < total_matching.
        "truncated": limit is not None and (offset + limit) < total_matching,
        "warnings": warnings,
        "resolved_aliases": resolved_aliases,
        "not_found": not_found,
        "not_matched": not_matched,
        "by_metabolite": by_metabolite,
        "by_evidence_source": by_evidence_source,
        "by_evidence_source_combination": _sorted_evidence_source_combinations(
            raw_summary.get("by_evidence_source_combination")),
        "by_tcdb_route": by_tcdb_route,
        "tcdb_family_substrates_not_shown": (
            None if walk_on else hint["not_shown"]),
        "tcdb_family_substrates_skipped": hint["skipped"],
        "top_reactions": top_reactions,
        "top_tcdb_families": top_tcdb_families,
        "top_gene_categories": top_gene_categories,
        "top_genes": top_genes,
        "gene_count_total": gene_count_total,
        "reaction_count_total": raw_summary.get("reaction_count_total", 0) or 0,
        "transporter_count_total": raw_summary.get("transporter_count_total", 0) or 0,
        "metabolite_count_total": raw_summary.get("metabolite_count_total", 0) or 0,
        "stereo_relatives": stereo_relatives,
        "stereo_forms_added": stereo_forms_added,
        "results": results,
    }
    if go_active:
        envelope["rows_by_go_term_depth"] = _rows_by_go_term_depth(raw_summary)
    return _cap_breakdowns(
        envelope, ("top_genes", "top_reactions", "top_tcdb_families"),
        summary=summary,
    )


# ---------------------------------------------------------------------------
# metabolites_by_gene — gene-anchored mirror of genes_by_metabolite.
# ---------------------------------------------------------------------------

# Same evidence-source Literal as GBM (gene-anchored tools reject
# 'metabolomics' — there is no gene anchor on metabolomics evidence).
_VALID_EVIDENCE_SOURCES_MBG = _VALID_EVIDENCE_SOURCES_GBM


# Sparse-strip set is identical to GBM's: only naturally-sparse fields
# (gene_name, product, formula, verbose-only IDs) drop when null. Cross-arm
# fields are intentionally NOT in this set — Phase 3 Item 6.1 keeps them
# as explicit None on cross-arm rows so every row carries identical keys.
_MBG_SPARSE_FIELDS = _GBM_SPARSE_FIELDS


def _mbg_sort_key(row: dict, locus_index: dict[str, int]) -> tuple:
    """Global sort key for metabolites_by_gene detail rows.

    Sort order:
      1. tier: 0 = metabolism, 1 = transport `direct`, 2 = transport
         `family` (opt-in walk), 3 + go_term_depth = GO transport (so
         direct GO rows precede inherited ones)
      2. tcdb_identity desc, None last (metabolism rows all tie)
      3. input gene order
      4. locus_tag (deterministic tiebreaker)
      5. metabolite_id
      6. reaction_id (metabolism) / tcdb_family_id (transport) — makes the
         key unique per row so paging never overlaps (mirrors the builders'
         ORDER BY).

    GO transport rows, within their tier: input gene order, locus_tag,
    namespace (MF before BP), go_evidence (curated < family_inferred <
    domain_inferred), go_term_id, metabolite_id.
    """
    if row.get("evidence_source") == "go_transport":
        lt = row.get("locus_tag") or ""
        return (
            3 + (row.get("go_term_depth") or 0),
            (False, 0.0),
            locus_index.get(lt, len(locus_index)),
            lt,
            _GO_NS_RANK.get(row.get("go_namespace"), 2),
            _GO_EVIDENCE_RANK.get(row.get("go_evidence"), 3),
            row.get("go_term_id") or "",
            row.get("metabolite_id") or "",
        )
    if row.get("evidence_source") == "metabolism":
        tier = 0
    elif row.get("tcdb_route") == "family":
        tier = 2
    else:
        tier = 1
    locus = row.get("locus_tag") or ""
    # Genes not in the input list (shouldn't happen but be defensive) sort
    # last within their tier.
    input_pos = locus_index.get(locus, len(locus_index))
    return (
        tier,
        (False, 0.0) if tier == 0 else _identity_desc(row),
        input_pos,
        locus,
        row.get("metabolite_id") or "",
        row.get("reaction_id") or row.get("tcdb_family_id") or "",
    )


@listify_bare_str
def metabolites_by_gene(
    locus_tags: list[str],
    organism: str | None = None,
    *,
    metabolite_elements: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    ec_numbers: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    mass_balance: str | None = None,
    gene_categories: list[str] | None = None,
    evidence_sources: list[str] | None = None,
    include_tcdb_family_substrates: bool = False,
    go_include_ancestors: bool = False,
    go_namespace: list[str] | None = None,
    go_evidence: list[str] | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = 10,
    offset: int = 0,
    conn: GraphConnection | None = None,
) -> dict:
    """Find metabolites the input gene set's chemistry reaches in one organism.

    `organism` is optional. Omitted, it is inferred from the known
    locus_tags; tags from more than one organism raise ValueError (the
    organism-wide counts and the stereo hint need one organism, so call
    once per organism). Given, every known locus_tag must belong to it, and
    a tag from another organism raises ValueError naming the tag and its
    organism. Unknown tags go to `not_found.locus_tags` either way; when
    every tag is unknown and `organism` is omitted, the call returns the
    empty envelope (every tag in `not_found.locus_tags`, totals 0).

    Three evidence arms (joined api-side, not via Cypher UNION), each row
    labelled by `evidence_source`, never blended:
      - metabolism: `Gene → Reaction → Metabolite`
      - transport:  `Gene → TcdbFamily → Metabolite | ChemicalRole`, over
        the gene's `tcdb_gate='direct'` edges only: each points at a TC
        system, and the row's substrate is one the system is curated with.
        Distinct metabolites across `target_kind='metabolite'`
        transport rows equal the KG's `transported_metabolite_count` on
        `gene_overview`; role rows are extra targets, so
        `metabolite_count_total` / `by_gene[].metabolite_count` count them
        too.
      - go_transport: `Gene → GO term → Metabolite | ChemicalRole`, where GO
        defines the term as moving the target (`has primary input`).
    `evidence_sources=None` runs all three.

    Path-scoped filters narrow only their own arm; the other arms run
    unfiltered: `ec_numbers` / `mass_balance` (metabolism) never touch
    transport or GO rows. Shared filters
    (`metabolite_ids`, `exclude_metabolite_ids`, `metabolite_pathway_ids`,
    `metabolite_elements`, `gene_categories`) apply to all three;
    `metabolite_elements` drops role rows (no formula). Use
    `evidence_sources` to suppress an entire arm.

    GO transport rows (`evidence_source='go_transport'`) carry the gene's
    own GO term and the gene→GO edge, all None on the other arms:
      - `go_term_id` / `go_term_name`: the gene's own GO term. GO defines
        the term as moving the target — a term definition, not a gene fact;
        whether the gene deserves the term is `go_evidence` / `go_sources`.
      - `go_namespace` (`molecular_function` | `biological_process`): BP
        terms are broader (storage, regulation, accessory subunits), so a
        BP row does not make the gene a transporter.
      - `go_evidence` (`curated` | `family_inferred` | `domain_inferred`)
        and `go_sources` (list[str]): the gene→GO edge.
      - `go_term_depth` (int): 0 = the own term names the target; n = the
        target is reached through an is_a ancestor n hops up
        (`go_include_ancestors=True` only).
      - `go_axiom_term_id` / `go_axiom_term_name`: the term whose axiom
        names the target (= the own term at depth 0).
      - verbose `go_chebi_ids` (list[str]): ChEBI ids as GO states them.
    Every row of every arm carries `target_kind` (`metabolite` |
    `chemical_role`). Role rows (TCDB or GO) have `metabolite_id` = the
    role id, `metabolite_name` = the role name and no formula / mass.

    go_include_ancestors: Also return GO rows that reach a target through
        an is_a ancestor of the gene's own term (one row per gene × own term
        × target at the fewest hops), only for (gene, target) pairs with no
        direct GO path. Default False (direct rows only).
    go_namespace: GO-arm filter, list of `molecular_function` /
        `biological_process` (the gene→GO edge type fixes the namespace).
        Unknown values raise ValueError naming the allowed pair.
    go_evidence: GO-arm filter on the gene→GO edge `evidence`, validated
        against the union of the `Gene_enables_molecular_function.evidence`
        / `Gene_involved_in_biological_process.evidence` ControlledVocabulary
        nodes (pivot fallback + warning when a node is missing). Unknown
        values raise ValueError listing the allowed values.
    Both GO filters narrow only `go_transport` rows (metabolism / transport
    rows untouched), apply to direct and inherited GO rows, and reach every
    GO-emitting query (detail, summary, no-formula count). The inherited
    branch's "no direct GO path for the pair" check stays unfiltered, so a
    filtered result is always a subset of the unfiltered one. The stereo
    hint ignores them (see Stereo forms). When `evidence_sources` excludes
    `go_transport` the filters are ignored and a warning is appended:
    `"go_namespace / go_evidence apply to the go_transport arm only, which
    evidence_sources excluded — filter ignored."` (naming only the
    param(s) set).

    Transport rows carry these TCDB fields (explicit None on metabolism and
    GO rows):
      - `tcdb_route` (`direct` | `family`): `direct` rows come from a
        system the gene points at directly; `family` rows come from the
        opt-in family walk (see `include_tcdb_family_substrates`).
      - `tcdb_calls` (list[str]): the call kinds (`diamond_best_hit`,
        `diamond_tier`, `eggnog`) on the gene's TCDB edges anywhere on the
        row node's lineage, in that order. The two DIAMOND kinds come from
        one run, so only eggNOG plus a DIAMOND kind is independent
        agreement.
      - `tcdb_identity` (float | None, percent): identity of the gene's
        representative edge to the attached node (best hit, then tier, then
        eggNOG). None when that edge is eggNOG. Rank with it within a route.
      - `tcdb_direction` (`uptake` | `export` | `unknown`): the node's
        TCDB-stated direction, not a per-gene fact.
      - `attached_tcdb_id`: the TC node the gene's edge points at. Equals
        `tcdb_family_id` on every row.
      - `tcdb_substrate_system_count` (int | None): on `family` rows, how
        many systems under the attached node are curated with the
        metabolite; None on `direct` rows.

    include_tcdb_family_substrates: Also return `tcdb_route='family'` rows
        (default False). This is a fallback for genes TCDB could not place
        in a system. The walk starts from the gene's `tcdb_gate='annotated'`
        family / subfamily calls (the deepest per lineage, never above a
        direct system of the same gene, never on a node curated with over
        200 substrates) and reaches the substrates of every system under
        that node. One row per gene × attached node × metabolite; a (gene,
        metabolite) with a direct row gets no family row. Direct rows are
        unchanged. Family rows count in `by_evidence_source`,
        `by_evidence_source_combination` and the `multi_source_*` counts
        only when the switch is on. Shared filters (`metabolite_elements`,
        `metabolite_ids`, `exclude_metabolite_ids`, `metabolite_pathway_ids`,
        `gene_categories`) apply to family rows too. Ignored, with a
        warning, when `evidence_sources` excludes `transport`.

    Envelope TCDB keys:
      - `by_tcdb_route` (list of `{tcdb_route, count}`, direct then family).
      - `tcdb_family_substrates_not_shown` (dict `{genes, metabolites,
        rows}` | None): what passing `include_tcdb_family_substrates=True`
        would add; zeros when nothing; None when the walk is on.
      - `tcdb_family_substrates_skipped` (list of `{locus_tag, tcdb_id,
        tcdb_substrate_count}`): genes whose walk start was removed by the
        200-substrate cap — a superfamily-level call, substrate unknown.
        Always computed; with a metabolite filter, scoped to superfamilies
        whose systems carry a matching metabolite.
      - `by_gene[]` entries carry `tcdb_direct_rows`, `tcdb_family_rows`
        and `tcdb_assignment_count` (KG precompute, distinct gated TCDB
        targets of the gene); `top_tcdb_families[]` entries carry
        `tcdb_route` and `direction`.

    TCDB warnings (transport arm active), for requested genes with a
    gate-passing TCDB call but no direct system:
      - a walk is possible: one warning naming them, saying their transport
        arm is empty and suggesting `include_tcdb_family_substrates=True`
        (not emitted when the walk is on);
      - every walk start is capped: one warning naming them, saying the
        TCDB call is superfamily-level and the substrate unknown.
    Plus one breadth-cap warning naming the skipped superfamily nodes when
    `tcdb_family_substrates_skipped` is non-empty. Genes with only weak
    TCDB hits (`tcdb_gate='below_gate'`) get no rows and no warning here;
    `gene_ontology_terms(..., include_weak_tcdb_hits=True)` shows them.

    `top_metabolite_pathways` (sorted desc by `gene_count`, then asc by
    `pathway_metabolite_count`) and `by_element` (singleton elements with
    `metabolite_count < 2` dropped first) are capped to the first 10
    entries with a sparse `{key}_truncated=True` flag when capped;
    `summary=True` returns the full list uncapped.

    Detail sort: metabolism → direct transport → family transport → GO
    depth 0 → GO depth 1 → … globally (so one gene can't eat `limit`);
    within a transport route `tcdb_identity` desc (None last), then input
    gene order; within a GO tier input gene order, MF before BP,
    curated < family_inferred < domain_inferred, go_term_id.

    GO envelope (GO arm active only): `rows_by_go_term_depth` (list of
    `{go_term_depth, count}`, depth ascending; `[]` when no GO rows);
    `by_evidence_source` gains `go_transport`; `by_gene[]` and
    `top_metabolites[]` entries carry `go_transport_rows` (int). GO
    warning (GO arm active only): when a returned GO row targets
    `chebi.role:25512` (neurotransmitter), a note that those rows are
    mostly bacterial NSS amino-acid transporters.

    Route agreement (always present): a pair is (gene, metabolite_id) after
    all filters; its evidence sources are the sorted arms with ≥1 row for
    it (`transport` is one route, direct or family; role ids are their own
    target). Envelope `by_evidence_source_combination`
    (list of `{evidence_sources: list[str], pair_count: int}`, sorted
    pair_count desc then evidence_sources; `[]` on an empty result).
    `top_metabolites[]` entries carry `multi_source_gene_count` (genes
    reaching that metabolite through ≥2 sources); `by_gene[]` entries carry
    `multi_source_metabolite_count`. Agreement = independent routes naming
    the same pair; the routes are correlated (InterPro2GO and eggNOG share
    homology), so it raises confidence without proving it, and a
    single-source pair is not wrong.

    Stereo forms: the KG keeps a stereo-unspecified metabolite (Cysteine)
    and its specific forms (L-Cysteine) as separate nodes, and no count
    combines across them. Envelope `stereo_relatives` (dict, `{metabolite_id:
    [{metabolite_id, name, relation, reaction_count, transporter_count,
    gene_count}]}`; `{}` when none) covers every metabolite in the filtered
    slice with a generic ↔ specific relative that has genes anywhere in the
    organism (counts are organism-wide and unfiltered: they equal a default
    `genes_by_metabolite` call on the relative — metabolism, transport and
    direct GO rows — whatever this call's `evidence_sources` /
    `go_include_ancestors` / `go_namespace` / `go_evidence`). Rows on the
    page carry sparse `stereo_relative_ids`, and one warning, first in
    `warnings`, names up to 5 of them. To pull a relative's genes, call
    `genes_by_metabolite(metabolite_ids=[...], include_stereo_forms=True)`.

    exclude_metabolite_ids: Exclude metabolites with these IDs. Set-difference
        semantics with metabolite_ids — exclude wins on overlap (computed on
        the canonical ids). Empty list is no-op.
    metabolite_ids / exclude_metabolite_ids: Accept any metabolite id
        form — canonical (`kegg.compound:C00064`), bare KEGG (`C00064`),
        ChEBI (`CHEBI:17234`, `17234`), HMDB (`HMDB0000122`), MetaNetX
        (`MNXM1095050`), InChIKey — including secondary and retired ids;
        each resolves to the canonical `Metabolite.id` before the query
        runs. A ChEBI chemical-role id is kept as `chebi.role:<n>` and
        queried as a transport target. `resolved_aliases` in the envelope
        maps each input that changed to the canonical id(s) it became. A
        removed id whose paper measurements moved to another metabolite
        stays in `not_found` with a warning naming where to go instead;
        anything else unresolved is kept verbatim so it surfaces in
        `not_found` in the form you passed.

    Envelope also carries `resolved_aliases` (dict, `{input: [canonical,
    ...]}`, only inputs that changed; `{}` when none); removed metabolite
    ids, a `gene_categories` value not in the live vocabulary, and a
    `not_found.locus_tags` entry that differs only by case from a real
    Gene.locus_tag (locus_tags are never case-normalised) are appended to
    `warnings`.

    No-formula exclusion: metabolites with no formula (empty `elements`,
    often generic classes such as 'amino acid') can never match
    `metabolite_elements`. When that filter is set the envelope carries
    `no_formula_excluded` (int, rows passing every other filter but
    dropped for lacking a formula) and `no_formula_excluded_metabolites`
    (int, distinct metabolites behind those rows), and a warning fires
    when the count is > 0. Both keys are absent when `metabolite_elements`
    is unset or the call returns the empty envelope (organism does not
    resolve, or every tag is unknown with `organism` omitted).

    Raises:
        ValueError: if `locus_tags` is empty or None (checked first, before
            any other validation). If `locus_tags` span more than one
            organism with `organism` omitted, or a locus_tag belongs to an
            organism other than `organism`. If `evidence_sources` contains values outside
            ``("metabolism", "transport", "go_transport")``. Mirrors
            `genes_by_metabolite`
            — gene-anchored tools reject ``"metabolomics"``. Also on
            unknown `go_namespace` or `go_evidence` values (raised even when the GO arm is off). Also if `organism`
            matches multiple organisms (be more specific) or names a taxon
            without genes; a name matching zero organisms does not raise — it returns an empty
            envelope with `not_found.organism` set.
    """
    # 0. Empty gene list raises before anything else (no query runs).
    if not locus_tags:
        raise ValueError("locus_tags must not be empty.")

    # 1. Defense-in-depth validators (before any Cypher executes).
    if evidence_sources is not None:
        invalid = [
            s for s in evidence_sources
            if s not in _VALID_EVIDENCE_SOURCES_MBG
        ]
        if invalid:
            raise ValueError(
                f"evidence_sources contains invalid value(s) {invalid}; "
                f"allowed: {list(_VALID_EVIDENCE_SOURCES_MBG)}."
            )
    _validate_go_namespace(go_namespace)

    # Arm selection driven solely by evidence_sources (canonical order).
    active_arms = _active_chemistry_arms(evidence_sources)
    go_active = "go_transport" in active_arms
    tcdb_active = "transport" in active_arms

    conn = _default_conn(conn)
    go_filter_warnings = _validate_go_evidence(conn, go_evidence)
    # GO-arm filters apply to the GO arm only; with the arm off they are
    # ignored (None to every builder) and a warning names the set param(s).
    if not go_active:
        _off = _go_arm_off_warning(go_namespace, go_evidence)
        if _off:
            go_filter_warnings.append(_off)
        go_namespace = None
        go_evidence = None
    # The family walk extends the TCDB arm only; with the arm off the switch
    # is ignored with a warning (same rule as the GO-arm filters).
    if include_tcdb_family_substrates and not tcdb_active:
        go_filter_warnings.append(_tcdb_walk_off_warning())
        include_tcdb_family_substrates = False
    walk_on = bool(include_tcdb_family_substrates)

    # 1b. Coerce bare / xref metabolite IDs to canonical Metabolite.id
    # before any other query and before the exclude-overlap set-difference.
    metabolite_ids, exclude_metabolite_ids, resolved_aliases, alias_warnings = (
        _canonicalize_metabolite_id_params(
            conn, metabolite_ids, exclude_metabolite_ids,
            roles_are_targets=True)
    )
    alias_warnings = list(alias_warnings) + go_filter_warnings

    def _empty_envelope(not_found_organism: str | None) -> dict:
        # Every requested tag reported as not_found; the metabolite-side
        # probes still run since they don't depend on organism.
        _probes = _chemistry_input_probes(
            conn, metabolite_ids, metabolite_pathway_ids, metabolite_elements)
        empty = {
            "total_matching": 0,
            "returned": 0,
            "offset": offset,
            "truncated": False,
            "warnings": list(alias_warnings) + _closed_vocab_warnings(
                conn, gene_categories=gene_categories),
            "resolved_aliases": resolved_aliases,
            "not_found": {
                "locus_tags": list(locus_tags),
                "organism": not_found_organism,
                "metabolite_ids": _probes["not_found_metabolite_ids"],
                "metabolite_pathway_ids": _probes["not_found_pathway_ids"],
                "metabolite_elements": _probes["not_found_elements"],
            },
            "not_matched": [],
            "by_gene": [],
            "by_evidence_source": [],
            "by_evidence_source_combination": [],
            "by_tcdb_route": [],
            "tcdb_family_substrates_not_shown": (
                None if walk_on
                else {"genes": 0, "metabolites": 0, "rows": 0}),
            "tcdb_family_substrates_skipped": [],
            "by_element": [],
            "top_metabolites": [],
            "top_reactions": [],
            "top_tcdb_families": [],
            "top_gene_categories": [],
            "top_metabolite_pathways": [],
            "gene_count_total": 0,
            "reaction_count_total": 0,
            "transporter_count_total": 0,
            "metabolite_count_total": 0,
            "stereo_relatives": {},
            "results": [],
        }
        if go_active:
            empty["rows_by_go_term_depth"] = []
        return empty

    # 1c. Resolve the organism to its canonical preferred_name.
    # The existence probe below (step 6) requires an EXACT match on
    # `Gene.organism_name` — passing the raw input through (e.g.
    # 'MED4') would never match, listing every found gene as not_found.
    organism_given = bool(organism)
    if organism:
        # Given: ambiguous words propagate the ValueError (mirrors
        # `differential_expression_by_gene` / `genes_by_metabolite`), and a
        # known tag from another organism raises naming it. A word matching
        # zero organisms short-circuits to an empty envelope with
        # `not_found.organism` set.
        try:
            organism_resolved = _validate_organism_inputs(
                organism, None, None, conn)
        except ValueError as e:
            if "no organism matching" not in str(e):
                raise
            return _empty_envelope(organism)
        organism = organism_resolved
    else:
        # Omitted: inferred from the known tags. The organism-wide counts
        # and the stereo hint have no single meaning across organisms, so a
        # mixed batch raises; all-unknown tags return the empty envelope.
        res_cypher, res_params = build_resolve_organism_for_locus_tags(
            locus_tags=locus_tags)
        res_rows = conn.execute_query(res_cypher, **res_params)
        tag_orgs = sorted(res_rows[0]["organisms"]) if res_rows else []
        if len(tag_orgs) > 1:
            raise ValueError(
                f"locus_tags span multiple organisms: {', '.join(tag_orgs)}"
                " — call once per organism"
            )
        if not tag_orgs:
            return _empty_envelope(None)
        organism = tag_orgs[0]

    # 3. Always run summary builder (envelope rollups even when summary=True).
    sum_cypher, sum_params = build_metabolites_by_gene_summary(
        locus_tags=locus_tags,
        organism_names=[organism],
        metabolite_elements=metabolite_elements,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        ec_numbers=ec_numbers,
        mass_balance=mass_balance,
        metabolite_pathway_ids=metabolite_pathway_ids,
        gene_categories=gene_categories,
        arms=active_arms,
        include_ancestors=go_include_ancestors,
        go_namespace=go_namespace,
        go_evidence=go_evidence,
        include_tcdb_family_substrates=walk_on,
    )
    summary_rows = conn.execute_query(sum_cypher, **sum_params)
    raw_summary = summary_rows[0] if summary_rows else {}

    # 3b. No-formula diagnostic (only when metabolite_elements is set):
    # metabolites with empty `m.elements` can never match the element
    # filter; count the rows / distinct metabolites passing every other
    # filter that it silently drops.
    no_formula_rows: int | None = None
    no_formula_metabolites: int | None = None
    if metabolite_elements:
        nf_cypher, nf_params = build_metabolites_by_gene_no_formula_count(
            locus_tags=locus_tags,
            organism_names=[organism],
            metabolite_elements=metabolite_elements,
            metabolite_ids=metabolite_ids,
            exclude_metabolite_ids=exclude_metabolite_ids,
            ec_numbers=ec_numbers,
            mass_balance=mass_balance,
            metabolite_pathway_ids=metabolite_pathway_ids,
            gene_categories=gene_categories,
            arms=active_arms,
            include_ancestors=go_include_ancestors,
            go_namespace=go_namespace,
            go_evidence=go_evidence,
            include_tcdb_family_substrates=walk_on,
        )
        nf_rows = conn.execute_query(nf_cypher, **nf_params)
        nf_row = nf_rows[0] if nf_rows else {}
        no_formula_rows = int(nf_row.get("rows", 0) or 0)
        no_formula_metabolites = int(nf_row.get("metabolites", 0) or 0)

    total_matching = raw_summary.get("total_matching", 0) or 0
    gene_count_total = raw_summary.get("gene_count_total", 0) or 0
    by_gene = raw_summary.get("by_gene", []) or []

    # 4. Detail collection — Mode 1 (single arm), Mode 2 (summary), or
    # Mode 3 (several arms: over-fetch + concat + global sort + slice).
    # Each arm builder takes only the filters it owns: ec_numbers /
    # mass_balance are metabolism-only, include_ancestors GO-only. The
    # family walk (opt-in) is its own detail query next to the direct
    # transport arm.
    locus_index = {lt: idx for idx, lt in enumerate(locus_tags)}

    def _arm_query(arm: str, arm_limit: int, arm_offset: int):
        if arm == "metabolism":
            return build_metabolites_by_gene_metabolism(
                locus_tags=locus_tags,
                organism_names=[organism],
                metabolite_elements=metabolite_elements,
                metabolite_ids=metabolite_ids,
                exclude_metabolite_ids=exclude_metabolite_ids,
                ec_numbers=ec_numbers,
                mass_balance=mass_balance,
                metabolite_pathway_ids=metabolite_pathway_ids,
                gene_categories=gene_categories,
                verbose=verbose,
                limit=arm_limit,
                offset=arm_offset,
            )
        if arm == "transport":
            return build_metabolites_by_gene_transport(
                locus_tags=locus_tags,
                organism_names=[organism],
                metabolite_elements=metabolite_elements,
                metabolite_ids=metabolite_ids,
                exclude_metabolite_ids=exclude_metabolite_ids,
                metabolite_pathway_ids=metabolite_pathway_ids,
                gene_categories=gene_categories,
                verbose=verbose,
                limit=arm_limit,
                offset=arm_offset,
            )
        if arm == "tcdb_family":
            return build_metabolites_by_gene_tcdb_family(
                locus_tags=locus_tags,
                organism_names=[organism],
                metabolite_elements=metabolite_elements,
                metabolite_ids=metabolite_ids,
                exclude_metabolite_ids=exclude_metabolite_ids,
                metabolite_pathway_ids=metabolite_pathway_ids,
                gene_categories=gene_categories,
                verbose=verbose,
                limit=arm_limit,
                offset=arm_offset,
            )
        return build_metabolites_by_gene_go_transport(
            locus_tags=locus_tags,
            organism_names=[organism],
            metabolite_ids=metabolite_ids,
            exclude_metabolite_ids=exclude_metabolite_ids,
            metabolite_pathway_ids=metabolite_pathway_ids,
            metabolite_elements=metabolite_elements,
            gene_categories=gene_categories,
            include_ancestors=go_include_ancestors,
            go_namespace=go_namespace,
            go_evidence=go_evidence,
            verbose=verbose,
            limit=arm_limit,
            offset=arm_offset,
        )

    detail_arms = tuple(
        a for arm in active_arms
        for a in ((arm, "tcdb_family") if arm == "transport" and walk_on
                  else (arm,))
    )
    results: list[dict]
    if summary:
        results = []
    elif offset > 0 and offset >= total_matching:
        # Deep-paging guardrail: short-circuit; don't touch detail arms
        # but still run existence probes so not_found is populated.
        # Only kicks in for explicit pagination (offset>0); offset=0 with
        # total_matching=0 still dispatches the arms (cheap; preserves
        # symmetry with non-empty case for callers/mocks).
        results = []
    elif len(detail_arms) == 1:
        # Mode 1: pass limit + offset directly into the single arm.
        cypher, params = _arm_query(detail_arms[0], limit, offset)
        results = list(conn.execute_query(cypher, **params))
    else:
        # Mode 3: over-fetch limit+offset per arm, concat, global-sort,
        # slice. Each builder's ORDER BY is the restriction of
        # _mbg_sort_key to its arm, so the slice is exact.
        per_arm_fetch = None if limit is None else limit + offset
        combined: list[dict] = []
        for arm in detail_arms:
            cypher, params = _arm_query(arm, per_arm_fetch, 0)
            combined.extend(conn.execute_query(cypher, **params))
        combined.sort(key=lambda r: _mbg_sort_key(r, locus_index))
        results = (combined[offset:] if limit is None
                   else combined[offset:offset + limit])

    # 5. Sparse-strip nullable result columns.
    results = [
        {k: v for k, v in row.items()
         if not (k in _MBG_SPARSE_FIELDS and v is None)}
        for row in results
    ]

    # 5b. Stereo hint: organism-wide generic ↔ specific relatives of every
    # stereo-linked metabolite in the filtered slice — "where else does this
    # compound have genes", so no exclude list, no filters, and the DEFAULT
    # genes_by_metabolite arms (all three, direct GO only) regardless of the
    # call's evidence_sources / go_include_ancestors — counts equal a
    # default genes_by_metabolite call on the relative.
    stereo_source_names: dict[str, str] = {}
    stereo_relatives = _stereo_relatives_in_organism(
        conn,
        sorted(raw_summary.get("stereo_linked_metabolite_ids") or []),
        organism,
        exclude_ids=[],
        gbm_filters=None,
        arms=_VALID_EVIDENCE_SOURCES_GBM,
        source_names=stereo_source_names,
        include_ancestors=False,
    )
    # Most consequential first: the warning names only 5 sources.
    stereo_relatives = dict(sorted(
        stereo_relatives.items(),
        key=lambda kv: (-max(r["gene_count"] for r in kv[1]), kv[0]),
    ))
    if stereo_relatives:
        for row in results:
            rels = stereo_relatives.get(row.get("metabolite_id"))
            if rels:
                row["stereo_relative_ids"] = [r["metabolite_id"] for r in rels]

    # 6. Compute not_found.locus_tags via existence probe (always run).
    rows = conn.execute_query(
        "MATCH (g:Gene {organism_name: $organism}) "
        "WHERE g.locus_tag IN $locus_tags "
        "RETURN collect(DISTINCT g.locus_tag) AS found",
        organism=organism, locus_tags=locus_tags,
    )
    found_locus = set(rows[0]["found"]) if rows else set()
    not_found_locus = [lt for lt in locus_tags if lt not in found_locus]
    # 6b. organism given: a tag missing from it but present in another
    # organism is a caller error, not a not_found (rule 2). Checked here,
    # after the organism-scoped queries, so it costs a query only when
    # some tag was not found; no path returns before this point.
    if organism_given and not_found_locus:
        _raise_if_foreign_locus_tags(
            organism, not_found_locus, conn, hint="Call once per organism.")

    # 7-9. Compute not_found.metabolite_pathway_ids / not_found.metabolite_elements
    # / not_found.metabolite_ids via the shared existence probes (also used
    # by the organism-unresolved short-circuit above).
    _probes = _chemistry_input_probes(
        conn, metabolite_ids, metabolite_pathway_ids, metabolite_elements)
    not_found_paths = _probes["not_found_pathway_ids"]
    not_found_elements = _probes["not_found_elements"]
    not_found_metab = _probes["not_found_metabolite_ids"]

    # 10. not_found.organism — organism existence was already validated in
    # step 1c (_validate_organism_inputs); reaching here means it resolved,
    # so this is always None (mirrors GBM — a zero-row slice is a
    # legitimate empty result, not an invalid organism).
    not_found_org = None

    # 11. not_matched: locus_tags that resolve to a Gene in the requested
    # organism (i.e. exist in `found_locus`) but produced 0 rows in the
    # filtered slice (i.e. NOT in by_gene). This is symmetric to GBM's
    # `not_matched` (which uses metabolite_ids).
    summary_locus_tags = {
        entry.get("locus_tag") for entry in by_gene
    }
    not_matched = [
        lt for lt in locus_tags
        if lt in found_locus and lt not in summary_locus_tags
    ]

    # 12. Build envelope rollups from the summary builder output.
    rows_by_es = raw_summary.get("rows_by_evidence_source", []) or []

    by_evidence_source = sorted(
        [
            {"evidence_source": e["evidence_source"], "count": e["count"]}
            for e in rows_by_es
        ],
        key=lambda r: (-r["count"], r["evidence_source"]),
    )
    by_tcdb_route = _by_tcdb_route(raw_summary)

    # by_gene: bounded by input list; sort by input order (mirror builder
    # ORDER BY apoc.coll.indexOf), then locus_tag for stability. Entries
    # carry the per-route row counts and the KG's `tcdb_assignment_count`
    # (0 default, so every entry carries identical keys).
    by_gene = sorted(
        [
            {
                **r,
                "tcdb_direct_rows": r.get("tcdb_direct_rows") or 0,
                "tcdb_family_rows": r.get("tcdb_family_rows") or 0,
                "tcdb_assignment_count": r.get("tcdb_assignment_count") or 0,
            }
            for r in by_gene
        ],
        key=lambda r: (
            locus_index.get(r.get("locus_tag") or "", len(locus_index)),
            r.get("locus_tag") or "",
        ),
    )

    # by_element: full freq, periodic-table-bounded (~30 max). Sort desc by
    # count + ascending element for deterministic output; drop singleton
    # elements (count < 2) before the top-10 cap so the cap keeps the
    # elements that actually characterize the gene set.
    by_element = sorted(
        [
            r for r in (raw_summary.get("by_element", []) or [])
            if (r.get("metabolite_count") or 0) >= 2
        ],
        key=lambda r: (
            -(r.get("metabolite_count") or 0),
            r.get("element") or "",
        ),
    )

    # top_* envelopes: sort by gene_count desc + stable tiebreaker, then [:10].
    top_metabolites = sorted(
        raw_summary.get("top_metabolites", []) or [],
        key=lambda r: (
            -(r.get("gene_count") or 0),
            r.get("metabolite_id") or "",
        ),
    )[:10]
    top_reactions = sorted(
        raw_summary.get("top_reactions", []) or [],
        key=lambda r: (-(r.get("gene_count") or 0), r.get("reaction_id") or ""),
    )[:10]
    top_tcdb_families = sorted(
        raw_summary.get("top_tcdb_families", []) or [],
        key=lambda r: (
            -(r.get("gene_count") or 0),
            r.get("tcdb_family_id") or "",
        ),
    )[:10]
    top_gene_categories = sorted(
        raw_summary.get("top_gene_categories", []) or [],
        key=lambda r: (-(r.get("gene_count") or 0), r.get("category") or ""),
    )[:10]
    # Phase 2 Item 2: top_metabolite_pathways now sourced directly from the
    # summary builder, which produces a chemistry-pathway-filtered rollup
    # (p.reaction_count >= 3) over m.pathway_ids (KG-A5 denorm,
    # transport-extended; uniform coverage across both arms). Sorted desc
    # by gene_count, then asc by pathway_metabolite_count (breadth
    # tiebreaker — prefer the more chemistry-specific pathway).
    top_metabolite_pathways = sorted(
        raw_summary.get("top_metabolite_pathways", []) or [],
        key=lambda r: (
            -(r.get("gene_count") or 0),
            r.get("pathway_metabolite_count") or 0,
        ),
    )

    # 13. TCDB family-substrates hint (transport arm active): what the
    # opt-in walk would add (walk off), the breadth-capped starts, and the
    # requested genes with a gate-passing TCDB call but no direct system.
    if tcdb_active:
        hint_cypher, hint_params = build_metabolites_by_gene_tcdb_family_hint(
            locus_tags=locus_tags,
            organism_names=[organism],
            metabolite_elements=metabolite_elements,
            metabolite_ids=metabolite_ids,
            exclude_metabolite_ids=exclude_metabolite_ids,
            metabolite_pathway_ids=metabolite_pathway_ids,
            gene_categories=gene_categories,
        )
        hint = _tcdb_hint(conn, hint_cypher, hint_params)
    else:
        hint = _empty_tcdb_hint()
    warnings: list[str] = list(alias_warnings) + _closed_vocab_warnings(
        conn, gene_categories=gene_categories,
    ) + _case_mismatch_warnings(conn, not_found_locus)
    no_direct = sorted(
        (g_ for g_ in hint["no_direct_genes"] if g_.get("locus_tag")),
        key=lambda g_: (locus_index.get(g_["locus_tag"], len(locus_index)),
                        g_["locus_tag"]),
    )
    walkable = [g_["locus_tag"] for g_ in no_direct if g_.get("walkable")]
    skipped_tags = {s.get("locus_tag") for s in hint["skipped"]}
    not_walkable = [g_["locus_tag"] for g_ in no_direct if not g_.get("walkable")]
    # `capped` is the per-gene flag (unscoped by metabolite filters, backlog
    # 2d.6); fall back to the skipped list for hint rows without it.
    capped_tags = {
        g_["locus_tag"] for g_ in no_direct
        if g_.get("capped", g_["locus_tag"] in skipped_tags)
    }
    capped = [lt for lt in not_walkable if lt in capped_tags]
    no_range = [lt for lt in not_walkable if lt not in capped_tags]
    if walkable and not walk_on:
        warnings.append(
            f"No direct TCDB system call for {_name_list(walkable)}: their "
            "transport arm is empty, but a TCDB family or subfamily call "
            "can reach substrates — pass include_tcdb_family_substrates=True "
            "to add those rows."
        )
    if capped:
        warnings.append(
            f"No direct TCDB system call for {_name_list(capped)}: the TCDB "
            "call is superfamily-level, so the substrate is unknown"
            + (" (see tcdb_family_substrates_skipped)."
               if any(lt in skipped_tags for lt in capped) else ".")
        )
    if no_range:
        warnings.append(
            f"No direct TCDB system call for {_name_list(no_range)}: TCDB "
            "curates no substrates under their family or subfamily call, so "
            "TCDB names no substrate for them."
        )
    _cap = _tcdb_breadth_cap_warning(hint["skipped"])
    if _cap:
        warnings.append(_cap)
    # Page rows OR the (uncapped) summary top_metabolites rollup, so the
    # warning also fires on summary=True and when the role's rows fall
    # past `limit`.
    if go_active and (
        any(
            r.get("evidence_source") == "go_transport"
            and r.get("metabolite_id") == _NEUROTRANSMITTER_ROLE_ID
            for r in results
        )
        or any(
            m.get("metabolite_id") == _NEUROTRANSMITTER_ROLE_ID
            and (m.get("go_transport_rows") or 0) > 0
            for m in (raw_summary.get("top_metabolites") or [])
        )
    ):
        warnings.append(_NEUROTRANSMITTER_WARNING)
    if no_formula_metabolites:
        warnings.append(
            _no_formula_warning(no_formula_metabolites, "metabolite_elements"))
    if stereo_relatives:
        known_names: dict[str, str | None] = {
            r.get("metabolite_id"): r.get("metabolite_name") for r in results
        }
        known_names.update({
            m.get("metabolite_id"): m.get("name") or m.get("metabolite_name")
            for m in top_metabolites
        })
        source_names = {k: v for k, v in known_names.items() if v}
        source_names.update(stereo_source_names)
        warnings.insert(0, _stereo_hint_warning(
            stereo_relatives, source_names, suggest_include=False))

    # 14. Assemble + return envelope.
    not_found = {
        "locus_tags": not_found_locus,
        "organism": not_found_org,
        "metabolite_ids": not_found_metab,
        "metabolite_pathway_ids": not_found_paths,
        "metabolite_elements": not_found_elements,
    }

    envelope = {
        "total_matching": total_matching,
        "returned": len(results),
        "offset": offset,
        # truncated iff (offset + limit) < total_matching (mirrors GBM).
        "truncated": limit is not None and (offset + limit) < total_matching,
        "warnings": warnings,
        "resolved_aliases": resolved_aliases,
        "not_found": not_found,
        "not_matched": not_matched,
        "by_gene": by_gene,
        "by_evidence_source": by_evidence_source,
        "by_evidence_source_combination": _sorted_evidence_source_combinations(
            raw_summary.get("by_evidence_source_combination")),
        "by_tcdb_route": by_tcdb_route,
        "tcdb_family_substrates_not_shown": (
            None if walk_on else hint["not_shown"]),
        "tcdb_family_substrates_skipped": hint["skipped"],
        "by_element": by_element,
        "top_metabolites": top_metabolites,
        "top_reactions": top_reactions,
        "top_tcdb_families": top_tcdb_families,
        "top_gene_categories": top_gene_categories,
        "top_metabolite_pathways": top_metabolite_pathways,
        "gene_count_total": gene_count_total,
        "reaction_count_total": raw_summary.get("reaction_count_total", 0) or 0,
        "transporter_count_total": raw_summary.get("transporter_count_total", 0) or 0,
        "metabolite_count_total": raw_summary.get("metabolite_count_total", 0) or 0,
        "stereo_relatives": stereo_relatives,
        "results": results,
    }
    if go_active:
        envelope["rows_by_go_term_depth"] = _rows_by_go_term_depth(raw_summary)
    if no_formula_rows is not None:
        envelope["no_formula_excluded"] = no_formula_rows
        envelope["no_formula_excluded_metabolites"] = no_formula_metabolites
    return _cap_breakdowns(
        envelope, ("top_metabolite_pathways", "by_element"), summary=summary,
    )


# ---------------------------------------------------------------------------
# list_metabolite_assays — Phase 5 metabolomics-measurement discovery surface
# Mirrors list_derived_metrics; 2-query pattern (summary always; detail when
# limit != 0). Lucene retry on metaboliteAssayFullText parse errors.
# ---------------------------------------------------------------------------


@listify_bare_str
def list_metabolite_assays(
    search_text: str | None = None,
    organism: str | None = None,
    metric_types: list[str] | None = None,
    value_kind: Literal["numeric", "boolean"] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    publication_dois: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    assay_ids: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    rankable: bool | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """List MetaboliteAssay nodes — discovery surface for the metabolomics
    measurement layer. Mirrors `list_derived_metrics`.

    Returns dict with envelope keys:
      total_entries, total_matching, metabolite_count_total,
      by_organism, by_value_kind, by_compartment, top_metric_types,
      by_treatment_type, by_background_factors, by_growth_phase,
      by_detection_status, score_max (opt), score_median (opt),
      returned, offset, truncated, not_found, resolved_aliases, warnings,
      results.

    Per-result compact:
      assay_id, name, metric_type, value_kind, rankable, unit,
      field_description, organism_name, experiment_id, publication_doi,
      compartment, omics_type, treatment_type, background_factors,
      growth_phases, total_metabolite_count, aggregation_method,
      preferred_id, value_min, value_q1, value_median, value_q3, value_max,
      timepoints, detection_status_counts (+ score when searching).
    Verbose adds: treatment, light_condition, experimental_context.

    `not_found` is a structured dict, one bucket per batch input:
      {assay_ids: [...], metabolite_ids: [...], experiment_ids: [...],
       publication_dois: [...]}. Empty per field
      when all matched.

    summary=True forces limit=0 and skips the detail query.

    metabolite_ids / exclude_metabolite_ids: Accept any metabolite id
        form — canonical (`kegg.compound:C00064`), bare KEGG (`C00064`),
        ChEBI (`CHEBI:17234`, `17234`), HMDB (`HMDB0000122`), MetaNetX
        (`MNXM1095050`), InChIKey — including secondary and retired ids;
        each resolves to the canonical `Metabolite.id` before the query
        runs. `resolved_aliases` in the envelope maps each input that
        changed to the canonical id(s) it became. A removed id whose paper
        measurements moved to another metabolite, or a ChEBI chemical-role
        id, stays in `not_found` with a warning naming where to go instead;
        anything else unresolved is kept verbatim so it surfaces in
        `not_found` in the form you passed.
    exclude_metabolite_ids: Set-difference semantics with metabolite_ids —
        exclude wins on overlap (computed on the canonical ids).

    Envelope `resolved_aliases` (dict, `{input: [canonical, ...]}`, only
    inputs that changed; `{}` when none) and `warnings` (list of str;
    removed / chemical-role metabolite ids, a closed-vocabulary filter value
    (compartment / treatment_type / background_factors / growth_phases)
    not in the live vocabulary, an organism that matches no OrganismTaxon,
    or an organism that resolves genomically but has zero MetaboliteAssay
    nodes — `"organism '<name>' has no metabolomics assays — organisms
    with assays: <names>"`, distinct from the unmatched-organism case).
    """
    search_text = _normalize_search_text(search_text)
    if search_text is not None and not search_text.strip():
        raise ValueError("search_text must not be empty if provided.")

    conn = _default_conn(conn)
    if summary:
        limit = 0

    # Coerce bare / xref metabolite IDs to canonical Metabolite.id before
    # any other query and before the exclude-overlap set-difference.
    metabolite_ids, exclude_metabolite_ids, resolved_aliases, warnings = (
        _canonicalize_metabolite_id_params(
            conn, metabolite_ids, exclude_metabolite_ids)
    )
    warnings = list(warnings) + _closed_vocab_warnings(
        conn, compartment=compartment, treatment_type=treatment_type,
        background_factors=background_factors, growth_phases=growth_phases,
    )
    organism_names = _resolve_organism_filter(organism, conn)
    warnings += _assay_organism_warnings(conn, organism, names=organism_names)

    builder_kwargs = dict(
        search_text=search_text, organism_names=organism_names,
        metric_types=metric_types,
        value_kind=value_kind, compartment=compartment,
        treatment_type=treatment_type, background_factors=background_factors,
        growth_phases=growth_phases, publication_doi=publication_dois,
        experiment_ids=experiment_ids, assay_ids=assay_ids,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids, rankable=rankable,
    )

    effective_text = search_text

    # ---- Summary query (always runs) -------------------------------------
    try:
        sum_cypher, sum_params = build_list_metabolite_assays_summary(
            **builder_kwargs)
        sum_result = conn.execute_query(sum_cypher, **sum_params)
    except Neo4jClientError:
        if search_text is not None:
            logger.debug(
                "list_metabolite_assays summary: Lucene parse error, retrying")
            effective_text = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
            retry_kwargs = {**builder_kwargs, "search_text": effective_text}
            sum_cypher, sum_params = build_list_metabolite_assays_summary(
                **retry_kwargs)
            sum_result = _run_fulltext(conn, sum_cypher, sum_params, effective_text)
        else:
            raise

    summary_row = sum_result[0] if sum_result else {}
    total_entries = summary_row.get("total_entries", 0)
    total_matching = summary_row.get("total_matching", 0)
    metabolite_count_total = summary_row.get("metabolite_count_total", 0)

    # Rename apoc.coll.frequencies output keys (item/count → domain).
    by_organism = _rename_freq(
        summary_row.get("by_organism", []), "organism_name")
    by_value_kind = _rename_freq(
        summary_row.get("by_value_kind", []), "value_kind")
    by_compartment = _rename_freq(
        summary_row.get("by_compartment", []), "compartment")
    top_metric_types = _rename_freq(
        summary_row.get("top_metric_types", []), "metric_type")
    by_treatment_type = _rename_freq(
        summary_row.get("by_treatment_type", []), "treatment_type")
    by_background_factors = _rename_freq(
        summary_row.get("by_background_factors", []), "background_factor")
    by_growth_phase = _rename_freq(
        summary_row.get("by_growth_phase", []), "growth_phase")
    by_detection_status = _rename_freq(
        summary_row.get("by_detection_status", []), "detection_status")
    score_max = summary_row.get("score_max")
    score_median = summary_row.get("score_median")

    # ---- Detail query (skipped when limit == 0) ---------------------------
    if limit == 0:
        results: list[dict] = []
    else:
        detail_kwargs = {**builder_kwargs, "search_text": effective_text}
        try:
            det_cypher, det_params = build_list_metabolite_assays(
                **detail_kwargs, verbose=verbose,
                limit=limit, offset=offset)
            results = conn.execute_query(det_cypher, **det_params)
        except Neo4jClientError:
            if search_text is not None and effective_text == search_text:
                logger.debug(
                    "list_metabolite_assays detail: Lucene parse error, retrying")
                effective_text = _LUCENE_SPECIAL.sub(r'\\\g<0>', search_text)
                retry_kwargs = {**builder_kwargs, "search_text": effective_text}
                det_cypher, det_params = build_list_metabolite_assays(
                    **retry_kwargs, verbose=verbose,
                    limit=limit, offset=offset)
                results = _run_fulltext(conn, det_cypher, det_params, effective_text)
            else:
                raise

    # ---- not_found (structured per §11 Conv B / §13.6) -------------------
    # One existence-check Cypher per batch input. Mirrors the
    # `MetNotFound` pattern on list_metabolites (api/functions.py §7
    # of list_metabolites). Each query is cheap — indexed lookups on
    # the KG's primary-key properties.
    not_found: dict[str, list[str]] = {
        "assay_ids": [],
        "metabolite_ids": [],
        "experiment_ids": [],
        "publication_dois": [],
    }
    if assay_ids:
        rows = conn.execute_query(
            "MATCH (a:MetaboliteAssay) WHERE a.id IN $ids "
            "RETURN collect(a.id) AS found",
            ids=assay_ids,
        )
        found = set(rows[0]["found"]) if rows else set()
        not_found["assay_ids"] = [x for x in assay_ids if x not in found]
    if metabolite_ids:
        rows = conn.execute_query(
            "MATCH (m:Metabolite) WHERE m.id IN $ids "
            "RETURN collect(m.id) AS found",
            ids=metabolite_ids,
        )
        found = set(rows[0]["found"]) if rows else set()
        not_found["metabolite_ids"] = [
            x for x in metabolite_ids if x not in found
        ]
    if experiment_ids:
        rows = conn.execute_query(
            "MATCH (e:Experiment) WHERE e.id IN $ids "
            "RETURN collect(e.id) AS found",
            ids=experiment_ids,
        )
        found = set(rows[0]["found"]) if rows else set()
        not_found["experiment_ids"] = [
            x for x in experiment_ids if x not in found
        ]
    if publication_dois:
        rows = conn.execute_query(
            "MATCH (p:Publication) WHERE p.id IN $ids "
            "RETURN collect(p.id) AS found",
            ids=publication_dois,
        )
        found = set(rows[0]["found"]) if rows else set()
        not_found["publication_dois"] = [
            x for x in publication_dois if x not in found
        ]

    return {
        "total_entries": total_entries,
        "total_matching": total_matching,
        "metabolite_count_total": metabolite_count_total,
        "by_organism": by_organism,
        "by_value_kind": by_value_kind,
        "by_compartment": by_compartment,
        "top_metric_types": top_metric_types,
        "by_treatment_type": by_treatment_type,
        "by_background_factors": by_background_factors,
        "by_growth_phase": by_growth_phase,
        "by_detection_status": by_detection_status,
        "score_max": score_max,
        "score_median": score_median,
        "returned": len(results),
        "offset": offset,
        "truncated": total_matching > offset + len(results),
        "not_found": not_found,
        "resolved_aliases": resolved_aliases,
        "warnings": warnings,
        "results": results,
    }


# ---------------------------------------------------------------------------
# Metabolites-by-assay slice — 3 tools (slice spec 2026-05-06)
# ---------------------------------------------------------------------------

# Closed vocabularies for the numeric drill-down's edge-level filters.
_VALID_METRIC_BUCKETS = {"top_decile", "top_quartile", "mid", "low"}
_VALID_DETECTION_STATUS = {"detected", "sporadic", "not_detected"}


def _mqa_build_by_metric(
    diag_rows: list[dict],
    summary_by_assay: list[dict],
    summary_filtered_min: float | None,
    summary_filtered_max: float | None,
    surviving_ids: list[str],
) -> list[dict]:
    """Build `by_metric` envelope: per-assay precomputed-vs-filtered range.

    Each surviving assay gets a row pairing the full-assay value range
    (echoed from diagnostics: value_min/q1/median/q3/max) with the
    filtered-slice count + min/max. The filtered_value_min/max from the
    summary is global across assays in the current slice; we surface it
    on every contributing assay so the LLM can compare slice vs full
    range inline (mirrors DM `by_metric`).
    """
    surviving_set = set(surviving_ids)
    diag_by_id = {r["assay_id"]: r for r in diag_rows if r["assay_id"] in surviving_set}
    summary_count_by_id = {r["item"]: r["count"] for r in (summary_by_assay or [])}

    by_metric: list[dict] = []
    for aid in sorted(surviving_set):
        d = diag_by_id.get(aid, {})
        count = summary_count_by_id.get(aid, 0)
        by_metric.append({
            "assay_id": aid,
            "name": d.get("name"),
            "value_kind": d.get("value_kind"),
            "rankable": d.get("rankable", False),
            "count": count,
            # Full-assay precomputed range (echoed from diagnostics).
            "assay_value_min": d.get("value_min"),
            "assay_value_q1": d.get("value_q1"),
            "assay_value_median": d.get("value_median"),
            "assay_value_q3": d.get("value_q3"),
            "assay_value_max": d.get("value_max"),
            # Filtered-slice min/max (global across the current selection).
            "filtered_value_min": (
                summary_filtered_min if count > 0 else None
            ),
            "filtered_value_max": (
                summary_filtered_max if count > 0 else None
            ),
        })
    by_metric.sort(key=lambda r: (-(r["count"] or 0), r["assay_id"]))
    return by_metric


def _probe_existence(
    conn: GraphConnection,
    label: str,
    id_property: str,
    ids: list[str],
) -> list[str]:
    """Helper: probe which of `ids` exist on (label) nodes via id_property.

    Returns sorted list of IDs NOT found (input set − returned set).
    """
    if not ids:
        return []
    rows = conn.execute_query(
        f"MATCH (n:{label}) WHERE n.{id_property} IN $ids RETURN collect(n.{id_property}) AS found",
        ids=ids,
    )
    found = set(rows[0]["found"]) if rows else set()
    return sorted(set(ids) - found)


# Rank/display fields that only mean something on a rankable, actually-
# measured row. A tested-absent row (`detection_status='not_detected'`)
# can still tie into a high metric_bucket / metric_percentile purely from
# the raw-zero coincidence (many edges are zero), so those columns are
# nulled post-query for display — shared by `metabolites_by_quantifies_assay`
# and `assays_by_metabolite` (the numeric-arm rows of both).
_RANK_FIELDS = ("metric_bucket", "metric_percentile", "rank_by_metric")


def _null_rank_on_absent(rows: list[dict]) -> list[dict]:
    """Null `_RANK_FIELDS` in place on rows where detection_status is
    'not_detected'. The underlying KG values are left untouched — this is
    a display-layer fix only. No-op for rows without a `detection_status`
    key (e.g. boolean-arm rows) or without the rank keys at all.
    """
    for r in rows:
        if r.get("detection_status") == "not_detected":
            for k in _RANK_FIELDS:
                if k in r:
                    r[k] = None
    return rows


@listify_bare_str
def metabolites_by_quantifies_assay(
    *,
    assay_ids: list[str],
    organism: str | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    publication_dois: list[str] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    min_value: float | None = None,
    max_value: float | None = None,
    detection_status: list[str] | None = None,
    timepoint: list[str] | None = None,
    metric_bucket: list[str] | None = None,
    min_percentile: float | None = None,
    max_percentile: float | None = None,
    max_rank: int | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int = 5,
    offset: int = 0,
    conn: GraphConnection | None = None,
    stereo_assignment: list[str] | None = None,
) -> dict:
    """Drill into numeric MetaboliteAssay edges.

    Three-query dispatch per `genes_by_numeric_metric` precedent:
      1. diagnostics — probe rankable + per-assay precomputed range
         (echoed into envelope `by_metric`).
      2. summary — envelope rollups; runs over surviving (rankable)
         assay_ids when rankable-gated filters apply.
      3. detail — top-N rows; skipped when `summary=True`.

    Tested-absent rows (`detection_status='not_detected'` / `value=0`)
    are real biology — kept in `results`, counted in `total_matching`
    and `by_detection_status` rollups.

    `not_found` is a structured dict, one bucket per batch input
    (`assay_ids`, `metabolite_ids`, `experiment_ids`, `publication_dois`).
    An `assay_ids` entry that exists but as `value_kind='boolean'` is NOT
    in `not_found.assay_ids` (it's genuinely found) — it's silently
    excluded from this numeric-only dispatch and reported via a
    `"<id> exists as value_kind=boolean — use metabolites_by_flags_assay"`
    warning instead (llm-review 2b.3 Task 5).

    metabolite_ids / exclude_metabolite_ids: Accept any metabolite id
        form — canonical (`kegg.compound:C00064`), bare KEGG (`C00064`),
        ChEBI (`CHEBI:17234`, `17234`), HMDB (`HMDB0000122`), MetaNetX
        (`MNXM1095050`), InChIKey — including secondary and retired ids;
        each resolves to the canonical `Metabolite.id` before the query
        runs. `resolved_aliases` in the envelope maps each input that
        changed to the canonical id(s) it became. A removed id whose paper
        measurements moved to another metabolite, or a ChEBI chemical-role
        id, stays in `not_found` with a warning naming where to go instead;
        anything else unresolved is kept verbatim so it surfaces in
        `not_found` in the form you passed.
    exclude_metabolite_ids: Set-difference semantics with metabolite_ids —
        exclude wins on overlap (computed on the canonical ids).
    stereo_assignment: `as_reported` (the paper named the stereo form) /
        `dominant_form_assumed` (the paper named none, e.g. 'Alanine', and
        the KG placed the row on the dominant form, L-Alanine). OR within
        the list; `['as_reported']` drops the assumed rows. Each row carries
        `stereo_assignment`; the envelope's `by_stereo_assignment`
        [{stereo_assignment, count}] covers the matched set, and a warning
        reports how many matched rows assume the dominant form. Values:
        list_filter_values('stereo_assignment').

    Envelope `resolved_aliases` (dict, `{input: [canonical, ...]}`, only
    inputs that changed; `{}` when none); removed / chemical-role metabolite
    ids, an unknown stereo_assignment value, the dominant-form notice and
    the wrong-kind sibling-tool notice are appended to `warnings`
    alongside the rankable-gate messages.

    Raises:
        ValueError: empty `assay_ids`; `metric_bucket` / `detection_status`
        contains invalid values; rankable-gated filter set with all
        selected assays non-rankable.
    """

    conn = _default_conn(conn)

    # ---- Validation ------------------------------------------------------
    if not assay_ids:
        raise ValueError("assay_ids must not be empty")
    if metric_bucket is not None:
        bad = set(metric_bucket) - _VALID_METRIC_BUCKETS
        if bad:
            raise ValueError(
                f"Invalid metric_bucket value(s): {sorted(bad)}. "
                f"Allowed: {sorted(_VALID_METRIC_BUCKETS)}."
            )
    if detection_status is not None:
        bad = set(detection_status) - _VALID_DETECTION_STATUS
        if bad:
            raise ValueError(
                f"Invalid detection_status value(s): {sorted(bad)}. "
                f"Allowed: {sorted(_VALID_DETECTION_STATUS)}."
            )

    # ---- Q0: bare / xref metabolite-ID coercion ---------------------------
    # Before any other query and before the exclude-overlap set-difference.
    metabolite_ids, exclude_metabolite_ids, resolved_aliases, alias_warnings = (
        _canonicalize_metabolite_id_params(
            conn, metabolite_ids, exclude_metabolite_ids)
    )

    # Backlog 2.8: organism text → exact canonical names for the builders.
    organism_names = _resolve_organism_filter(organism, conn)

    # ---- Q1: diagnostics probe (kind-agnostic — see builder docstring) --
    diag_cypher, diag_params = build_metabolites_by_quantifies_assay_diagnostics(
        assay_ids=assay_ids,
        organism_names=organism_names,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        experiment_ids=experiment_ids,
        publication_doi=publication_dois,
        compartment=compartment,
        treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases,
    )
    diag_rows_all = conn.execute_query(diag_cypher, **diag_params)

    found_ids_all = {r["assay_id"] for r in diag_rows_all}
    not_found_assay_ids = sorted(set(assay_ids) - found_ids_all)

    # Partition by value_kind (llm-review 2b.3 Task 5, mirrors Task 3's DM
    # fix): a wrong-kind (boolean) assay_id is genuinely found — excluded
    # from not_found_assay_ids — but reported via a sibling-tool warning
    # instead of silently landing in not_found. Only kind-correct rows
    # drive the rest of this dispatch (rankable-gating, by_metric).
    diag_rows = [r for r in diag_rows_all if r["value_kind"] == "numeric"]
    found_ids = {r["assay_id"] for r in diag_rows}
    surviving_ids = sorted(found_ids)

    warnings: list[str] = list(alias_warnings) + _closed_edge_vocab_warnings(
        conn, "stereo_assignment", stereo_assignment,
        ("Assay_quantifies_metabolite",))
    for x in sorted(found_ids_all - found_ids):
        if x in assay_ids:
            kind = next(
                r["value_kind"] for r in diag_rows_all if r["assay_id"] == x)
            warnings.append(
                f"{x} exists as value_kind={kind} — use "
                "metabolites_by_flags_assay"
            )

    # ---- Rankable-gating logic ------------------------------------------
    rankable_filter_set = any([
        metric_bucket,
        min_percentile is not None,
        max_percentile is not None,
        max_rank is not None,
    ])
    excluded_assays: list[str] = []
    if rankable_filter_set and diag_rows:
        rankable_ids = {r["assay_id"] for r in diag_rows if r["rankable"]}
        if not rankable_ids:
            raise ValueError(
                f"All selected assays have rankable=False, but a rankable-"
                f"gated filter (metric_bucket / min_percentile / "
                f"max_percentile / max_rank) was set. Selected assay_ids: "
                f"{sorted(found_ids)}. Pre-flight: "
                f"list_metabolite_assays(rankable=True, value_kind='numeric')."
            )
        excluded_assays = sorted(found_ids - rankable_ids)
        if excluded_assays:
            warnings.append(
                f"Soft-excluded {len(excluded_assays)} non-rankable "
                f"assay(s) from rankable-gated filter: {excluded_assays}"
            )
        surviving_ids = sorted(rankable_ids)

    # ---- Defensive: if nothing survived, return empty envelope ----------
    if not surviving_ids:
        return {
            "results": [],
            "total_matching": 0,
            "by_detection_status": [],
            "by_metric_bucket": [],
            "by_assay": [],
            "by_compartment": [],
            "by_organism": [],
            "by_metric": [],
            "by_stereo_assignment": [],
            "excluded_assays": excluded_assays,
            "warnings": warnings,
            "resolved_aliases": resolved_aliases,
            "not_found": {
                "assay_ids": not_found_assay_ids,
                "metabolite_ids": _probe_existence(
                    conn, "Metabolite", "id", metabolite_ids or []),
                "experiment_ids": _probe_existence(
                    conn, "Experiment", "id", experiment_ids or []),
                "publication_dois": _probe_existence(
                    conn, "Publication", "id", publication_dois or []),
            },
            "returned": 0,
            "truncated": False,
            "offset": offset,
        }

    # ---- Q2: summary ----------------------------------------------------
    sum_cypher, sum_params = build_metabolites_by_quantifies_assay_summary(
        assay_ids=surviving_ids,
        organism_names=organism_names,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        experiment_ids=experiment_ids,
        publication_doi=publication_dois,
        compartment=compartment,
        treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases,
        value_min=min_value,
        value_max=max_value,
        detection_status=detection_status,
        timepoint=timepoint,
        metric_bucket=metric_bucket,
        metric_percentile_min=min_percentile,
        metric_percentile_max=max_percentile,
        rank_by_metric_max=max_rank,
        stereo_assignment=stereo_assignment,
    )
    sum_rows = conn.execute_query(sum_cypher, **sum_params)
    sum_row = sum_rows[0] if sum_rows else {}

    by_detection_status = _rename_freq(
        sum_row.get("by_detection_status", []) or [], "detection_status")
    by_metric_bucket = _rename_freq(
        sum_row.get("by_metric_bucket", []) or [], "bucket")
    by_assay_freq = sum_row.get("by_assay", []) or []
    by_assay = _rename_freq(by_assay_freq, "assay_id")
    by_compartment = _rename_freq(
        sum_row.get("by_compartment", []) or [], "compartment")
    by_organism = _rename_freq(
        sum_row.get("by_organism", []) or [], "organism_name")
    by_metric = _mqa_build_by_metric(
        diag_rows=diag_rows,
        summary_by_assay=by_assay_freq,
        summary_filtered_min=sum_row.get("filtered_value_min"),
        summary_filtered_max=sum_row.get("filtered_value_max"),
        surviving_ids=surviving_ids,
    )

    total_matching = sum_row.get("total_matching", 0) or 0
    by_stereo_assignment, stereo_warnings = _stereo_assignment_envelope(
        sum_row.get("by_stereo_assignment"), total_matching, stereo_assignment)
    warnings.extend(stereo_warnings)

    # ---- Q3: detail (skipped when summary=True) -------------------------
    results: list[dict] = []
    if not summary:
        det_cypher, det_params = build_metabolites_by_quantifies_assay(
            assay_ids=surviving_ids,
            organism_names=organism_names,
            metabolite_ids=metabolite_ids,
            exclude_metabolite_ids=exclude_metabolite_ids,
            experiment_ids=experiment_ids,
            publication_doi=publication_dois,
            compartment=compartment,
            treatment_type=treatment_type,
            background_factors=background_factors,
            growth_phases=growth_phases,
            value_min=min_value,
            value_max=max_value,
            detection_status=detection_status,
            timepoint=timepoint,
            metric_bucket=metric_bucket,
            metric_percentile_min=min_percentile,
            metric_percentile_max=max_percentile,
            rank_by_metric_max=max_rank,
            stereo_assignment=stereo_assignment,
            verbose=verbose,
            limit=limit,
            offset=offset,
        )
        results = _null_rank_on_absent(conn.execute_query(det_cypher, **det_params))

    return {
        "results": results,
        "total_matching": total_matching,
        "by_detection_status": by_detection_status,
        "by_metric_bucket": by_metric_bucket,
        "by_assay": by_assay,
        "by_compartment": by_compartment,
        "by_organism": by_organism,
        "by_metric": by_metric,
        "by_stereo_assignment": by_stereo_assignment,
        "excluded_assays": excluded_assays,
        "warnings": warnings,
        "resolved_aliases": resolved_aliases,
        "not_found": {
            "assay_ids": not_found_assay_ids,
            "metabolite_ids": _probe_existence(
                conn, "Metabolite", "id", metabolite_ids or []),
            "experiment_ids": _probe_existence(
                conn, "Experiment", "id", experiment_ids or []),
            "publication_dois": _probe_existence(
                conn, "Publication", "id", publication_dois or []),
        },
        "returned": len(results),
        "truncated": total_matching > offset + len(results),
        "offset": offset,
    }


@listify_bare_str
def metabolites_by_flags_assay(
    *,
    assay_ids: list[str],
    organism: str | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    publication_dois: list[str] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    flag_value: bool | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int = 5,
    offset: int = 0,
    conn: GraphConnection | None = None,
    stereo_assignment: list[str] | None = None,
) -> dict:
    """Drill into boolean MetaboliteAssay edges.

    Three-query dispatch (no rankable-gate diagnostics — boolean tool has
    no rankable gate — but a kind-agnostic existence probe, llm-review
    2b.3 Task 5):
      1. kind lookup — every assay_id's existence + `value_kind`, no
         scoping filters. Populates `not_found.assay_ids` honestly (an id
         absent entirely) and classifies a wrong-kind (numeric) id as
         genuinely found — excluded from `not_found.assay_ids` — with a
         sibling-tool warning naming `metabolites_by_quantifies_assay`,
         instead of silently vanishing.
      2. summary — envelope rollups.
      3. detail — top-N rows; skipped when `summary=True`.

    The API coerces `flag_value: bool | None` to string `'detected'` /
    `'not_detected'` for Cypher (KG two-state string, HO-001).
    `flag_value=False` returns rows in this slice (KG stores both true
    and false flags; differs from DM `genes_by_boolean_metric`).

    Tested-absent rows (`flag_value=False`) are real biology — 62% of
    boolean rows in the live KG. Don't default-filter.

    `excluded_assays` is always `[]` here (no rankable gates) — kept for
    cross-tool envelope-shape consistency. `warnings` carries
    removed / chemical-role metabolite ids from metabolite-ID coercion plus the
    wrong-kind sibling-tool notice.

    metabolite_ids / exclude_metabolite_ids: Accept any metabolite id
        form — canonical (`kegg.compound:C00064`), bare KEGG (`C00064`),
        ChEBI (`CHEBI:17234`, `17234`), HMDB (`HMDB0000122`), MetaNetX
        (`MNXM1095050`), InChIKey — including secondary and retired ids;
        each resolves to the canonical `Metabolite.id` before the query
        runs. `resolved_aliases` in the envelope maps each input that
        changed to the canonical id(s) it became. A removed id whose paper
        measurements moved to another metabolite, or a ChEBI chemical-role
        id, stays in `not_found` with a warning naming where to go instead;
        anything else unresolved is kept verbatim so it surfaces in
        `not_found` in the form you passed.
    exclude_metabolite_ids: Set-difference semantics with metabolite_ids —
        exclude wins on overlap (computed on the canonical ids).
    stereo_assignment: `as_reported` (the paper named the stereo form) /
        `dominant_form_assumed` (the paper named none, e.g. 'Alanine', and
        the KG placed the row on the dominant form, L-Alanine). OR within
        the list; `['as_reported']` drops the assumed rows. Each row carries
        `stereo_assignment`; the envelope's `by_stereo_assignment`
        [{stereo_assignment, count}] covers the matched set, and a warning
        reports how many matched rows assume the dominant form. Values:
        list_filter_values('stereo_assignment').

    Envelope `resolved_aliases` (dict, `{input: [canonical, ...]}`, only
    inputs that changed; `{}` when none). `not_found.assay_ids` is a real
    existence check (an assay_id that doesn't exist at all) — an
    assay_id that exists as `value_kind='numeric'` is NOT in there; it's
    silently excluded from this boolean-only dispatch and reported via a
    `"<id> exists as value_kind=numeric — use
    metabolites_by_quantifies_assay"` warning instead.

    Raises:
        ValueError: empty `assay_ids`.
    """
    conn = _default_conn(conn)

    if not assay_ids:
        raise ValueError("assay_ids must not be empty")

    # Bare / xref metabolite-ID coercion — before any other query and
    # before the exclude-overlap set-difference.
    metabolite_ids, exclude_metabolite_ids, resolved_aliases, alias_warnings = (
        _canonicalize_metabolite_id_params(
            conn, metabolite_ids, exclude_metabolite_ids)
    )

    # D4: bool → string coercion at API boundary (parent §11 Conv K).
    flag_value_str: str | None
    if flag_value is True:
        flag_value_str = "detected"
    elif flag_value is False:
        flag_value_str = "not_detected"
    else:
        flag_value_str = None

    # ---- Q1: kind-agnostic existence + value_kind probe ------------------
    # (llm-review 2b.3 Task 5) — no scoping filters, pure id/kind lookup.
    kind_cypher, kind_params = build_metabolite_assay_kind_lookup(assay_ids)
    kind_rows = conn.execute_query(kind_cypher, **kind_params)
    kind_by_id = {r["assay_id"]: r["value_kind"] for r in kind_rows}
    not_found_assay_ids = sorted(
        x for x in set(assay_ids) if x not in kind_by_id)
    warnings: list[str] = list(alias_warnings) + _closed_edge_vocab_warnings(
        conn, "stereo_assignment", stereo_assignment,
        ("Assay_flags_metabolite",))
    for x in sorted(set(assay_ids)):
        kind = kind_by_id.get(x)
        if kind is not None and kind != "boolean":
            warnings.append(
                f"{x} exists as value_kind={kind} — use "
                "metabolites_by_quantifies_assay"
            )

    # Backlog 2.8: organism text → exact canonical names for the builders.
    organism_names = _resolve_organism_filter(organism, conn)

    # ---- Q2: summary ----------------------------------------------------
    sum_cypher, sum_params = build_metabolites_by_flags_assay_summary(
        assay_ids=assay_ids,
        organism_names=organism_names,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        experiment_ids=experiment_ids,
        publication_doi=publication_dois,
        compartment=compartment,
        treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases,
        flag_value=flag_value_str,
        stereo_assignment=stereo_assignment,
    )
    sum_rows = conn.execute_query(sum_cypher, **sum_params)
    sum_row = sum_rows[0] if sum_rows else {}

    by_value = _rename_freq(
        sum_row.get("by_value", []) or [], "flag_value")
    by_assay_freq = sum_row.get("by_assay", []) or []
    by_assay = _rename_freq(by_assay_freq, "assay_id")
    by_compartment = _rename_freq(
        sum_row.get("by_compartment", []) or [], "compartment")
    by_organism = _rename_freq(
        sum_row.get("by_organism", []) or [], "organism_name")

    total_matching = sum_row.get("total_matching", 0) or 0
    by_stereo_assignment, stereo_warnings = _stereo_assignment_envelope(
        sum_row.get("by_stereo_assignment"), total_matching, stereo_assignment)
    warnings.extend(stereo_warnings)

    # `by_metric` per spec §5.3: per-assay scalar rollup. Boolean has
    # no diagnostics builder, so the precomputed dm_true_count /
    # dm_false_count side is left as None today (best-effort). The
    # filtered-slice `count` comes from by_assay.
    summary_count_by_id = {r["item"]: r["count"] for r in by_assay_freq}
    by_metric: list[dict] = []
    for aid in sorted(set(assay_ids)):
        by_metric.append({
            "assay_id": aid,
            "count": summary_count_by_id.get(aid, 0),
        })
    by_metric.sort(key=lambda r: (-(r["count"] or 0), r["assay_id"]))

    # ---- Q3: detail (skipped when summary=True) -------------------------
    results: list[dict] = []
    if not summary:
        det_cypher, det_params = build_metabolites_by_flags_assay(
            assay_ids=assay_ids,
            organism_names=organism_names,
            metabolite_ids=metabolite_ids,
            exclude_metabolite_ids=exclude_metabolite_ids,
            experiment_ids=experiment_ids,
            publication_doi=publication_dois,
            compartment=compartment,
            treatment_type=treatment_type,
            background_factors=background_factors,
            growth_phases=growth_phases,
            flag_value=flag_value_str,
            stereo_assignment=stereo_assignment,
            verbose=verbose,
            limit=limit,
            offset=offset,
        )
        results = conn.execute_query(det_cypher, **det_params)

    return {
        "results": results,
        "total_matching": total_matching,
        "by_value": by_value,
        "by_assay": by_assay,
        "by_compartment": by_compartment,
        "by_organism": by_organism,
        "by_metric": by_metric,
        "by_stereo_assignment": by_stereo_assignment,
        "excluded_assays": [],
        "warnings": warnings,
        "resolved_aliases": resolved_aliases,
        "not_found": {
            "assay_ids": not_found_assay_ids,
            "metabolite_ids": _probe_existence(
                conn, "Metabolite", "id", metabolite_ids or []),
            "experiment_ids": _probe_existence(
                conn, "Experiment", "id", experiment_ids or []),
            "publication_dois": _probe_existence(
                conn, "Publication", "id", publication_dois or []),
        },
        "returned": len(results),
        "truncated": total_matching > offset + len(results),
        "offset": offset,
    }


@listify_bare_str
def assays_by_metabolite(
    *,
    metabolite_ids: list[str],
    organism: str | None = None,
    evidence_kind: Literal["quantifies", "flags"] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    metric_types: list[str] | None = None,
    compartment: str | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int = 5,
    offset: int = 0,
    conn: GraphConnection | None = None,
    stereo_assignment: list[str] | None = None,
) -> dict:
    """Polymorphic reverse-lookup: metabolite IDs → measurement evidence
    across both arms (quantifies + flags).

    Cross-organism by default (metabolite IDs are organism-agnostic).
    Three-query dispatch:
      1. existence-probe — populate flat `not_found`.
      2. summary — UNION ALL envelope rollups.
      3. detail — polymorphic rows; skipped when `summary=True`.

    Polymorphic rows: numeric-arm rows carry value/detection_status/
    timepoint*; boolean-arm rows carry flag_value/n_positive. Cross-arm
    fields explicit `None` (UNION ALL union-shape padding).

    Three states for a metabolite:
      1. `not_found` — ID not in the KG (unmeasured).
      2. `not_matched` — ID in KG, no assay edge after filters
         (unmeasured for this scope).
      3. Row in `results` with `value=0` / `flag_value=False` /
         `detection_status='not_detected'` — *tested-absent* (real biology).

    `not_found` is a flat `list[str]` (single batch input —
    `metabolite_ids` only). `not_matched` likewise flat.

    metabolite_ids / exclude_metabolite_ids: Accept any metabolite id
        form — canonical (`kegg.compound:C00064`), bare KEGG (`C00064`),
        ChEBI (`CHEBI:17234`, `17234`), HMDB (`HMDB0000122`), MetaNetX
        (`MNXM1095050`), InChIKey — including secondary and retired ids;
        each resolves to the canonical `Metabolite.id` before the query
        runs. `resolved_aliases` in the envelope maps each input that
        changed to the canonical id(s) it became. A removed id whose paper
        measurements moved to another metabolite, or a ChEBI chemical-role
        id, stays in `not_found` with a warning naming where to go instead;
        anything else unresolved is kept verbatim so it surfaces in
        `not_found` in the form you passed.
    exclude_metabolite_ids: Set-difference semantics with metabolite_ids —
        exclude wins on overlap (computed on the canonical ids).
    stereo_assignment: `as_reported` (the paper named the stereo form) /
        `dominant_form_assumed` (the paper named none, e.g. 'Alanine', and
        the KG placed the row on the dominant form, L-Alanine). OR within
        the list; `['as_reported']` drops the assumed rows. Rows of both arms carry
        `stereo_assignment`; the envelope's `by_stereo_assignment`
        [{stereo_assignment, count}] covers the matched set, and a warning
        reports how many matched rows assume the dominant form. Values:
        list_filter_values('stereo_assignment').

    Envelope `resolved_aliases` (dict, `{input: [canonical, ...]}`, only
    inputs that changed; `{}` when none) and `warnings` (list of str;
    removed / chemical-role metabolite ids, an unknown stereo_assignment
    value, the dominant-form notice, an `organism` that matches no OrganismTaxon,
    or an `organism` that resolves genomically but has zero
    MetaboliteAssay nodes — `"organism '<name>' has no metabolomics
    assays — organisms with assays: <names>"`).

    Raises:
        ValueError: empty `metabolite_ids`; `evidence_kind` not in
        {None, 'quantifies', 'flags'}.
    """
    conn = _default_conn(conn)

    if not metabolite_ids:
        raise ValueError("metabolite_ids must not be empty")
    if evidence_kind is not None and evidence_kind not in ("quantifies", "flags"):
        raise ValueError(
            f"Invalid evidence_kind: {evidence_kind!r}. "
            f"Allowed: 'quantifies', 'flags', or None (both)."
        )

    # ---- Q0: bare / xref metabolite-ID coercion ---------------------------
    # Before any other query and before the exclude-overlap set-difference.
    metabolite_ids, exclude_metabolite_ids, resolved_aliases, warnings = (
        _canonicalize_metabolite_id_params(
            conn, metabolite_ids, exclude_metabolite_ids)
    )
    organism_names = _resolve_organism_filter(organism, conn)
    warnings += _assay_organism_warnings(conn, organism, names=organism_names)
    warnings += _closed_edge_vocab_warnings(
        conn, "stereo_assignment", stereo_assignment,
        {"quantifies": ("Assay_quantifies_metabolite",),
         "flags": ("Assay_flags_metabolite",)}.get(evidence_kind),
    )

    # ---- Q1: existence-probe (populate flat not_found per §13.6) --------
    probe_rows = conn.execute_query(
        "MATCH (m:Metabolite) WHERE m.id IN $ids RETURN m.id AS metabolite_id",
        ids=metabolite_ids,
    )
    kg_present = {r["metabolite_id"] for r in probe_rows}
    not_found = sorted(set(metabolite_ids) - kg_present)

    # ---- Q2: summary (UNION ALL envelope) -------------------------------
    sum_cypher, sum_params = build_assays_by_metabolite_summary(
        metabolite_ids=metabolite_ids,
        organism_names=organism_names,
        evidence_kind=evidence_kind,
        exclude_metabolite_ids=exclude_metabolite_ids,
        metric_types=metric_types,
        compartment=compartment,
        stereo_assignment=stereo_assignment,
    )
    sum_rows = conn.execute_query(sum_cypher, **sum_params)
    sum_row = sum_rows[0] if sum_rows else {}

    total_matching = sum_row.get("total_matching", 0) or 0
    by_evidence_kind = _rename_freq(
        sum_row.get("by_evidence_kind", []) or [], "evidence_kind")
    by_organism = _rename_freq(
        sum_row.get("by_organism", []) or [], "organism_name")
    by_compartment = _rename_freq(
        sum_row.get("by_compartment", []) or [], "compartment")
    by_assay = _rename_freq(
        sum_row.get("by_assay", []) or [], "assay_id")
    by_detection_status = _rename_freq(
        sum_row.get("by_detection_status", []) or [], "detection_status")
    by_flag_value = _rename_freq(
        sum_row.get("by_flag_value", []) or [], "flag_value")
    metabolites_matched = sum_row.get("metabolites_matched", 0) or 0
    by_stereo_assignment, stereo_warnings = _stereo_assignment_envelope(
        sum_row.get("by_stereo_assignment"), total_matching, stereo_assignment)
    warnings += stereo_warnings

    # ---- Q3: detail (skipped when summary=True) -------------------------
    results: list[dict] = []
    if not summary:
        det_cypher, det_params = build_assays_by_metabolite(
            metabolite_ids=metabolite_ids,
            organism_names=organism_names,
            evidence_kind=evidence_kind,
            exclude_metabolite_ids=exclude_metabolite_ids,
            metric_types=metric_types,
            compartment=compartment,
            stereo_assignment=stereo_assignment,
            verbose=verbose,
            limit=limit,
            offset=offset,
        )
        results = _null_rank_on_absent(conn.execute_query(det_cypher, **det_params))

    # ---- Compute partition (metabolites_with / without_evidence) --------
    # Authoritative source is the summary's unpaged `matched_metabolite_ids`
    # — NOT `results`, which is a paginated page (and empty entirely in
    # summary mode). Using `results` here previously reported every matched
    # metabolite as unmatched whenever summary=True, or under-reported it
    # once the input batch exceeded `limit` rows.
    metabolites_with_evidence = sorted(
        set(sum_row.get("matched_metabolite_ids", []) or [])
    )

    metabolites_without_evidence = sorted(
        set(metabolite_ids) - set(metabolites_with_evidence)
    )
    not_matched = sorted(
        (kg_present - set(metabolites_with_evidence))
        & set(metabolite_ids)
    )

    return {
        "results": results,
        "total_matching": total_matching,
        "by_evidence_kind": by_evidence_kind,
        "by_organism": by_organism,
        "by_compartment": by_compartment,
        "by_assay": by_assay,
        "by_detection_status": by_detection_status,
        "by_flag_value": by_flag_value,
        "by_stereo_assignment": by_stereo_assignment,
        "metabolites_matched": metabolites_matched,
        "metabolites_with_evidence": metabolites_with_evidence,
        "metabolites_without_evidence": metabolites_without_evidence,
        "not_found": not_found,
        "not_matched": not_matched,
        "resolved_aliases": resolved_aliases,
        "warnings": warnings,
        "returned": len(results),
        "truncated": total_matching > offset + len(results),
        "offset": offset,
    }


# ---------------------------------------------------------------------------
# gene_aa_sequence
# ---------------------------------------------------------------------------


@listify_bare_str
def gene_aa_sequence(
    locus_tags: list[str],
    fasta: bool = False,
    summary: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Fetch amino-acid sequences for a batch of genes, export-optimized.

    Resolves each input locus_tag, keeps genes that carry a non-null
    ``sequence``, and assembles a paginated detail list plus full-match
    summary statistics. Use ``fasta=True`` to receive one multi-FASTA blob
    instead of per-row sequences (the two carriers are mutually exclusive —
    a sequence is never emitted in both).

    Returns a dict with keys: total_matching, returned, truncated,
    by_organism, sequence_length_stats, not_found, not_matched, warnings,
    fasta, results.

    - total_matching: input locus_tags resolving to a gene with a sequence.
    - by_organism: list of {organism_name, count} over matched genes.
    - sequence_length_stats: {count, min, q1, median, q3, max, mean} over all
      matched genes (full match, not just the page — stable across limit and
      offset).
    - not_found: input locus_tags absent from the KG.
    - not_matched: locus_tags whose gene exists but has a null sequence.
    - warnings: a not_found locus_tag that differs only by case from a real
      Gene.locus_tag. Advisory only — locus_tags are never case-normalised.
    - fasta: multi-FASTA blob (non-empty only when fasta=True), else "".

    Per result: locus_tag, organism_name, gene_name, product, protein_id,
    sequence_length, sequence. When fasta=False the sequence carries the
    amino-acid string; when fasta=True it is None and the envelope fasta
    blob carries the sequences instead.

    Summary fields cover the full match and are page-independent. summary=True
    returns the envelope with results=[] (sugar for limit=0).

    Raises ValueError if locus_tags is empty.
    """
    if not locus_tags:
        raise ValueError("locus_tags must not be empty.")
    if summary:
        limit = 0

    conn = _default_conn(conn)

    # Step 1: gene existence check (reused primitive)
    exist_cypher, exist_params = build_gene_existence_check(locus_tags=locus_tags)
    exist_rows = conn.execute_query(exist_cypher, **exist_params)
    not_found = [r["lt"] for r in exist_rows if not r["found"]]
    found_tags = [r["lt"] for r in exist_rows if r["found"]]

    # Step 2: summary builder — always runs (cheap, no sequences transferred)
    sum_cypher, sum_params = build_gene_aa_sequence_summary(locus_tags=locus_tags)
    sum_rows = conn.execute_query(sum_cypher, **sum_params)
    summary_row = sum_rows[0] if sum_rows else {}
    total_matching = summary_row.get("total_matching", 0) or 0
    matched_tags = summary_row.get("matched_tags") or []
    # Zero-match: aggregates are undefined. apoc.agg.percentiles over an empty set
    # returns a variable-length all-null list, so emit explicit None stats rather
    # than indexing into it.
    if total_matching == 0:
        sequence_length_stats = {
            "count": 0, "min": None, "q1": None, "median": None,
            "q3": None, "max": None, "mean": None,
        }
    else:
        len_pcts = summary_row.get("len_pcts") or [None, None, None]
        sequence_length_stats = {
            "count": total_matching,
            "min": summary_row.get("len_min"),
            "q1": len_pcts[0],
            "median": len_pcts[1],
            "q3": len_pcts[2],
            "max": summary_row.get("len_max"),
            "mean": summary_row.get("len_mean"),
        }
    by_organism = _rename_freq(summary_row.get("by_organism") or [], "organism_name")
    not_matched = [t for t in found_tags if t not in matched_tags]

    # Step 3: detail builder — skip when summary-only
    results: list[dict] = []
    if not (summary or limit == 0):
        det_cypher, det_params = build_gene_aa_sequence(
            locus_tags=locus_tags, limit=limit, offset=offset,
        )
        results = conn.execute_query(det_cypher, **det_params)

    fasta_blob = ""
    if fasta and results:
        lines = []
        for row in results:
            header = (
                f">{row['locus_tag']} {row.get('organism_name') or ''}"
                f"|{row.get('protein_id') or ''}|{row.get('product') or ''}"
            )
            lines.append(header)
            lines.append(row.get("sequence") or "")
        fasta_blob = "\n".join(lines) + "\n"
        for row in results:
            row["sequence"] = None

    returned = len(results)
    return {
        "total_matching": total_matching,
        "returned": returned,
        "truncated": offset + returned < total_matching,
        "by_organism": by_organism,
        "sequence_length_stats": sequence_length_stats,
        "not_found": not_found,
        "not_matched": not_matched,
        "warnings": _case_mismatch_warnings(conn, not_found),
        "fasta": fasta_blob,
        "results": results,
    }


# ---------------------------------------------------------------------------
# gene_neighbors
# ---------------------------------------------------------------------------


# gene_neighbors guards (backlog 2c.2): the detail query materializes every
# anchor × neighbor row before `limit` applies, so window=10000 over a whole
# genome (~3.7M rows) exhausted the Neo4j transaction memory pool.
GENE_NEIGHBORS_MAX_WINDOW = 100
GENE_NEIGHBORS_MAX_ROWS = 100_000


@listify_bare_str
def gene_neighbors(
    locus_tags: list[str],
    window: int = 5,
    max_bp_distance: int | None = None,
    same_strand: bool | None = None,
    summary: bool = False,
    limit: int | None = None,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Fetch each gene's genomic neighborhood for operon or synteny reasoning.

    For every anchor locus_tag, returns the closest ``window`` genes upstream
    and downstream on the same contig and organism, with strand orientation
    and intergenic distance. Neighbors are positional only (same-contig
    adjacency) — not co-expression. Fragmented assemblies yield fewer or no
    neighbors near contig ends.

    Returns a dict with keys: total_matching, returned, truncated, anchors,
    by_organism, not_found, not_matched, warnings, results.

    - total_matching: neighbor rows after max_bp_distance and same_strand
      filters (pre-limit).
    - anchors: list of per-anchor blocks {locus_tag, organism_name, contig,
      start, end, strand, product, neighbors_returned, dropped_null_strand}.
    - by_organism: list of {organism_name, count} over neighbor rows.
    - not_found: anchor locus_tags absent from the KG.
    - not_matched: anchors that exist but lack coordinates (no neighborhood).
    - warnings: e.g. same_strand requested but an anchor's own strand is null,
      so its neighbors are returned unfiltered; or a not_found locus_tag that
      differs only by case from a real Gene.locus_tag (locus_tags are never
      case-normalised).

    Per result (flat long, one row per anchor × neighbor): anchor_locus_tag,
    neighbor_locus_tag, rank_offset (signed, negative = upstream by start),
    bp_gap (unsigned intergenic distance, 0 if intervals overlap), strand,
    same_strand (True/False/None — None when either strand is null), product,
    gene_name, gene_category.

    same_strand=None returns all neighbors; True keeps co-oriented only; False
    keeps opposite-strand only. When set, null-strand neighbors are dropped and
    counted into the anchor's dropped_null_strand, except when the anchor's own
    strand is null — then all its neighbors are kept and a warning is added.
    summary=True returns the envelope with results=[] (sugar for limit=0).

    Raises ValueError if locus_tags is empty, if window > 100, or (detail
    mode) if len(locus_tags) × 2 × window exceeds 100,000 rows — split
    locus_tags into batches.
    """
    if not locus_tags:
        raise ValueError("locus_tags must not be empty.")
    if window > GENE_NEIGHBORS_MAX_WINDOW:
        raise ValueError(
            f"window must be <= {GENE_NEIGHBORS_MAX_WINDOW} (got {window}). "
            "gene_neighbors is for local operon / synteny context; for "
            "genome-wide coordinates use gene_details (contig, start, end, "
            "strand) over the organism's locus tags."
        )
    if summary:
        limit = 0
    elif len(set(locus_tags)) * 2 * window > GENE_NEIGHBORS_MAX_ROWS:
        raise ValueError(
            f"{len(set(locus_tags))} anchors × 2 × window={window} could return "
            f"more than {GENE_NEIGHBORS_MAX_ROWS:,} neighbor rows. Split "
            "locus_tags into batches, lower window, or pass summary=True."
        )

    conn = _default_conn(conn)

    # Step 1: gene existence check (reused primitive)
    exist_cypher, exist_params = build_gene_existence_check(locus_tags=locus_tags)
    exist_rows = conn.execute_query(exist_cypher, **exist_params)
    not_found = [r["lt"] for r in exist_rows if not r["found"]]

    # Step 2: anchor metadata over existing anchors
    anc_cypher, anc_params = build_gene_neighbors_summary(locus_tags=locus_tags)
    anc_rows = conn.execute_query(anc_cypher, **anc_params)
    not_matched = [r["anchor_locus_tag"] for r in anc_rows if not r["has_coords"]]

    # anchor strand lookup for same_strand handling; build anchor blocks
    anchor_strand: dict[str, str | None] = {}
    anchors: list[dict] = []
    for r in anc_rows:
        if not r["has_coords"]:
            continue
        lt = r["anchor_locus_tag"]
        anchor_strand[lt] = r.get("strand")
        anchors.append({
            "locus_tag": lt,
            "organism_name": r.get("organism_name"),
            "contig": r.get("contig"),
            "start": r.get("start"),
            "end": r.get("end"),
            "strand": r.get("strand"),
            "product": r.get("product"),
            "neighbors_returned": 0,
            "dropped_null_strand": 0,
        })

    # Step 3: detail builder — skip when summary-only
    warnings: list[str] = []
    filtered: list[dict] = []
    anchor_by_tag = {a["locus_tag"]: a for a in anchors}
    if not (summary or limit == 0):
        det_cypher, det_params = build_gene_neighbors(
            locus_tags=locus_tags, window=window, max_bp_distance=max_bp_distance,
        )
        detail_rows = conn.execute_query(det_cypher, **det_params)

        # same_strand filter applied in Python, per anchor
        per_anchor: dict[str, list[dict]] = {}
        for row in detail_rows:
            per_anchor.setdefault(row["anchor_locus_tag"], []).append(row)

        warned_null_anchor: set[str] = set()
        for anchor_tag, rows in per_anchor.items():
            block = anchor_by_tag.get(anchor_tag)
            if same_strand is None:
                kept = rows
            elif anchor_strand.get(anchor_tag) is None:
                # Anchor's own strand is null → filter unappliable; keep all.
                kept = rows
                if anchor_tag not in warned_null_anchor:
                    warnings.append(
                        f"same_strand requested but anchor {anchor_tag} has a "
                        f"null strand; its neighbors are returned unfiltered."
                    )
                    warned_null_anchor.add(anchor_tag)
            else:
                kept = []
                dropped_null = 0
                for row in rows:
                    if row.get("same_strand") == same_strand:
                        kept.append(row)
                    elif row.get("strand") is None:
                        dropped_null += 1
                if block is not None:
                    block["dropped_null_strand"] = dropped_null
            if block is not None:
                block["neighbors_returned"] = len(kept)
            filtered.extend(kept)

        filtered.sort(key=lambda r: (r["anchor_locus_tag"], r["rank_offset"]))

    total_matching = len(filtered)
    results = filtered[:limit] if limit else filtered

    # by_organism rolls up neighbor rows over the post-filter set. Neighbor
    # rows are same-contig/organism as their anchor, so the organism comes
    # from the anchor block.
    anchor_org = {a["locus_tag"]: a["organism_name"] for a in anchors}
    org_counts: dict[str, int] = {}
    for row in filtered:
        org = anchor_org.get(row["anchor_locus_tag"])
        if org is not None:
            org_counts[org] = org_counts.get(org, 0) + 1
    by_organism = sorted(
        [{"organism_name": org, "count": cnt} for org, cnt in org_counts.items()],
        key=lambda x: x["count"],
        reverse=True,
    )

    returned = len(results)
    return {
        "total_matching": total_matching,
        "returned": returned,
        "truncated": total_matching > returned,
        "anchors": anchors,
        "by_organism": by_organism,
        "not_found": not_found,
        "not_matched": not_matched,
        "warnings": warnings + _case_mismatch_warnings(conn, not_found),
        "results": results,
    }


# --- kg_release_info helpers (compat check) ----------------------------------

_KG_IDENTITY_FIELDS = (
    "version", "built_at", "mcp_min_version", "git_sha_short", "git_branch",
    "gene_count", "experiment_count", "paper_count", "organism_count",
    "expression_edge_count", "release_notes_url",
    "release_highlights", "breaking_changes", "deployment_role", "kegg_release",
    "controlled_vocabularies_hash", "go_transport_excluded_targets",
    "tcdb_substrate_excluded_targets",
)

# The `Schema_info` curated-exclusion id lists
# (`go_transport_excluded_targets`, `tcdb_substrate_excluded_targets`),
# read once per KG endpoint (GraphConnection) or per connection object
# (fakes / custom conns), keyed by property. The cache lives for the
# process (like the kg_release_info cache): restart the server after a KG
# rebuild.
_EXCLUDED_TARGET_PROPS = (
    "go_transport_excluded_targets", "tcdb_substrate_excluded_targets",
)
_EXCLUDED_BY_ENDPOINT: dict[tuple, dict[str, frozenset[str]]] = {}
_EXCLUDED_BY_CONN: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def _excluded_targets(conn: GraphConnection, prop: str) -> frozenset[str]:
    """One `Schema_info` curated-exclusion id list (`_EXCLUDED_TARGET_PROPS`).

    Runs the `kg_release_info` query (`build_kg_release_info`) once and
    reads both lists; the result is cached per process for each KG
    endpoint. Empty when the KG does not carry the property or the query
    fails (the caller's warning is advisory).
    """
    settings = getattr(conn, "_settings", None)
    endpoint = (
        (settings.neo4j_uri, settings.neo4j_database)
        if isinstance(conn, GraphConnection) and settings is not None
        else None
    )
    if endpoint is not None and endpoint in _EXCLUDED_BY_ENDPOINT:
        return _EXCLUDED_BY_ENDPOINT[endpoint][prop]
    if endpoint is None:
        try:
            if conn in _EXCLUDED_BY_CONN:
                return _EXCLUDED_BY_CONN[conn][prop]
        except TypeError:
            pass
    try:
        cypher, params = build_kg_release_info()
        rows = conn.execute_query(cypher, **params) or []
        schema_info = (rows[0].get("schema_info") if rows else None) or {}
        lists = {
            p: frozenset(schema_info.get(p) or [])
            for p in _EXCLUDED_TARGET_PROPS}
    except Exception:  # noqa: BLE001 — advisory lookup, never fails a call
        logger.debug("excluded-targets lookup failed", exc_info=True)
        return frozenset()
    if endpoint is not None:
        _EXCLUDED_BY_ENDPOINT[endpoint] = lists
    else:
        try:
            _EXCLUDED_BY_CONN[conn] = lists
        except TypeError:
            pass
    return lists[prop]


def _go_transport_excluded_targets(conn: GraphConnection) -> frozenset[str]:
    """Metabolite ids curated out of the GO transport route."""
    return _excluded_targets(conn, "go_transport_excluded_targets")


def _tcdb_substrate_excluded_targets(conn: GraphConnection) -> frozenset[str]:
    """Metabolite ids curated out of the TCDB substrate route."""
    return _excluded_targets(conn, "tcdb_substrate_excluded_targets")


_VOCAB_HASH_KEY = "controlled_vocabularies_hash"
_VOCAB_MISMATCH_SENTENCE = (
    "Vocabulary set differs from the one this explorer was built against — "
    "filters still validate live and `list_filter_values` reads live, but "
    "docs://ontologies pages and parameter descriptions may list stale values"
)


def _evaluate_vocabulary_hash(schema_info: dict) -> dict:
    """Build assert bucket 6 — the vocabulary-set check.

    Compares `Schema_info.controlled_vocabularies_hash` with the pin in
    `EXPECTED_KG_SHAPE` (read at call time). A KG that predates the
    vocabulary contract has no such property and fails the bucket.
    """
    expected = EXPECTED_KG_SHAPE[_VOCAB_HASH_KEY]
    actual = schema_info.get(_VOCAB_HASH_KEY)
    base = {
        "name": _VOCAB_HASH_KEY, "kind": _VOCAB_HASH_KEY,
        "expected": expected, "actual": actual,
    }
    if actual is None:
        return {
            **base, "passed": False,
            "detail": (
                "KG predates the vocabulary contract "
                "(no Schema_info.controlled_vocabularies_hash)."
            ),
        }
    if actual == expected:
        return {**base, "passed": True, "detail": None}
    return {
        **base, "passed": False,
        "detail": (
            f"Schema_info.controlled_vocabularies_hash is {actual}, "
            f"explorer was built against {expected}."
        ),
    }


def _get_explorer_version() -> str:
    """Return the installed multiomics-explorer version via importlib.metadata.

    Returns 'unknown' if the package metadata cannot be located (rare —
    only when running against a tree that was never installed via uv/pip)."""
    try:
        return _pkg_version("multiomics-explorer")
    except PackageNotFoundError:
        return "unknown"


def _evaluate_version_compat(explorer_version: str, kg_min: str | None) -> dict:
    """Build the version_compat assert dict.

    PEP 440 semantics — `0.1.0a1 < 0.1.0` (pre-release < release).
    This is the explorer↔KG coordination edge case the CHANGELOG flagged.
    """
    name = "version_compat"
    if explorer_version == "unknown":
        return {
            "name": name, "kind": "version_compat", "passed": False,
            "detail": (
                "Explorer version unknown (package metadata not installed via "
                "uv/pip); cannot evaluate compatibility."
            ),
        }
    if kg_min is None:
        return {
            "name": name, "kind": "version_compat", "passed": False,
            "detail": "KG did not declare mcp_min_version.",
        }
    try:
        ev = Version(explorer_version)
        kv = Version(kg_min)
    except InvalidVersion as e:
        return {
            "name": name, "kind": "version_compat", "passed": False,
            "detail": f"Could not parse a version: {e}.",
        }
    if ev >= kv:
        return {"name": name, "kind": "version_compat", "passed": True, "detail": None}
    return {
        "name": name, "kind": "version_compat", "passed": False,
        "detail": f"Explorer {explorer_version} < KG mcp_min_version {kg_min} (PEP 440).",
    }


_DATA_SOURCE_PREFIX = "data_source:"


def _map_data_sources(
    raw: list[dict] | None, kegg_release: str | None = None,
) -> list[dict]:
    """Map raw DataSource rows to the public `data_sources` entries.

    KEGG without a stamped version takes `kegg_release` (the per-database
    release dates on Schema_info) as its version.
    """
    out: list[dict] = []
    for d in raw or []:
        sid = d.get("id") or ""
        if sid.startswith(_DATA_SOURCE_PREFIX):
            sid = sid[len(_DATA_SOURCE_PREFIX):]
        version = d.get("version") or None
        if version is None and sid == "kegg":
            version = kegg_release or None
        out.append({
            "source": sid,
            "name": d.get("name"),
            "version": version,
            "scope": d.get("scope"),
            "url": d.get("url"),
            "dois": list(d.get("dois") or []),
            "citations": list(d.get("citations") or []),
        })
    return out


def kg_release_info(*, conn: GraphConnection | None = None) -> dict:
    """Compute the KG release identity + compatibility verdict.

    One Cypher round-trip; pure Python evaluation of EXPECTED_KG_SHAPE.
    Returns a dict matching the KGReleaseInfoResponse Pydantic shape
    (verdict, explorer_version, kg, asserts, summary, warnings). Cached by the
    MCP server at lifespan startup; the kg_release_info MCP tool reads
    from cache.

    Six assert buckets: Schema_info props, node labels, relationship
    types, non-zero counts, version compatibility, and the vocabulary set
    (`controlled_vocabularies_hash` vs the pin this explorer was built
    against; that assert also carries `expected` / `actual`). A vocabulary
    mismatch — or a KG that predates the contract — yields `warn`, never
    worse: filters still validate live and `list_filter_values` reads live,
    but baked docs may list stale values. `kg` carries the live hash and
    `go_transport_excluded_targets` (list[str] | None: metabolite ids the
    KG curated out of the GO transport route — coupling ions such as H+ /
    Na+ and upper-level ChEBI classes; an empty GO answer for them is
    curation, not biology) and `tcdb_substrate_excluded_targets` (the same
    for the TCDB substrate route; a superset of the GO list that adds
    placeholders such as molecule / cation / anion). `warnings` is always
    [] (failed checks are reported in `asserts` and `verdict`).

    `data_sources` (list[dict], always present, `[]` when the KG records
    none) cites the source databases the KG was built from, ordered by
    `source`. Each entry has exactly the keys `source` (str: short key that
    matches `Gene.contributing_sources` and annotation-row `sources` values,
    e.g. 'cyanorak', 'eggnog', 'kegg'), `name` (display name), `version`
    (str | None: the release the KG ingested; None when the KG records no
    version — cite the KG release / `built_at` instead; KEGG falls back to
    `kg.kegg_release`, its per-database release dates), `scope`, `url`,
    `dois` (list[str], the papers to cite; may be []) and `citations`
    (list[str], the reference text for each DOI, same order; may be []).
    """
    conn = _default_conn(conn)
    cypher, params = build_kg_release_info()
    rows = conn.execute_query(cypher, **params)
    row = rows[0] if rows else {"schema_info": None, "labels": [], "rel_types": []}

    schema_info = row.get("schema_info")
    if schema_info is not None and not schema_info.get("breaking_changes"):
        # `/release-kg` stamps the CHANGELOG `### Breaking` section as
        # `release_breaking`; surfaced under the public `breaking_changes`.
        schema_info = {
            **schema_info, "breaking_changes": schema_info.get("release_breaking"),
        }
    labels = set(row.get("labels") or [])
    rel_types = set(row.get("rel_types") or [])

    explorer_version = _get_explorer_version()
    data_sources = _map_data_sources(
        row.get("data_sources"),
        kegg_release=(schema_info or {}).get("kegg_release"),
    )

    # No Schema_info node -> verdict='unknown', short-circuit
    if schema_info is None:
        return {
            "verdict": "unknown",
            "explorer_version": explorer_version,
            "kg": {},
            "asserts": [],
            "summary": (
                "UNKNOWN: Schema_info node not found "
                "(legacy KG build without release metadata, or wrong database?)."
            ),
            "warnings": [],
            "data_sources": data_sources,
        }

    asserts: list[dict] = []

    for prop in EXPECTED_KG_SHAPE["schema_info_required_props"]:
        present = prop in schema_info and schema_info[prop] is not None
        asserts.append({
            "name": f"schema_info_prop:{prop}",
            "kind": "schema_info_prop",
            "passed": present,
            "detail": None if present else f"Schema_info is missing or null on '{prop}'.",
        })

    for label in EXPECTED_KG_SHAPE["required_node_labels"]:
        passed = label in labels
        asserts.append({
            "name": f"node_label:{label}",
            "kind": "node_label",
            "passed": passed,
            "detail": None if passed else f"Node label '{label}' not found in db.labels().",
        })

    for rt in EXPECTED_KG_SHAPE["required_relationship_types"]:
        passed = rt in rel_types
        asserts.append({
            "name": f"relationship_type:{rt}",
            "kind": "relationship_type",
            "passed": passed,
            "detail": None if passed else f"Relationship type '{rt}' not found in db.relationshipTypes().",
        })

    for count_prop in EXPECTED_KG_SHAPE["required_nonzero_counts"]:
        value = schema_info.get(count_prop)
        passed = isinstance(value, int) and value > 0
        asserts.append({
            "name": f"nonzero_count:{count_prop}",
            "kind": "nonzero_count",
            "passed": passed,
            "detail": None if passed else f"Schema_info.{count_prop} is {value!r}, expected positive int.",
        })

    kg_min = schema_info.get("mcp_min_version")
    asserts.append(_evaluate_version_compat(explorer_version, kg_min))

    # Bucket 6 — vocabulary set (slice 4 §3.1). A failure folds into `warn`,
    # never worse: filters still validate live against the KG's vocab nodes.
    asserts.append(_evaluate_vocabulary_hash(schema_info))

    failed = [a for a in asserts if not a["passed"]]
    verdict = "ok" if not failed else "warn"

    if verdict == "ok":
        summary = (
            f"OK: explorer {explorer_version} satisfies KG mcp_min_version "
            f"{kg_min}; {len(asserts)}/{len(asserts)} schema asserts pass."
        )
    else:
        version_fail = next((a for a in failed if a["kind"] == "version_compat"), None)
        vocab_fail = next((a for a in failed if a["kind"] == _VOCAB_HASH_KEY), None)
        shape_fails = [a for a in failed
                       if a["kind"] not in ("version_compat", _VOCAB_HASH_KEY)]
        parts: list[str] = []
        if version_fail:
            parts.append(version_fail["detail"].rstrip("."))
        if shape_fails:
            kinds = sorted({a["kind"] for a in shape_fails})
            parts.append(
                f"{len(shape_fails)} schema assert(s) failed ({', '.join(kinds)})"
            )
        if vocab_fail:
            parts.append(_VOCAB_MISMATCH_SENTENCE)
        summary = "WARN: " + "; ".join(parts) + "."

    # Preflight change-list pointers (nullable, absent on dev builds). Keep the
    # one-liner short — point at the full markdown carried in kg{}. Breaking
    # changes first: the higher-value field a user most needs at preflight.
    if schema_info.get("breaking_changes"):
        summary += " ⚠ Breaking changes in this release — see kg.breaking_changes."
    if schema_info.get("release_highlights"):
        summary += " New in this release — see kg.release_highlights."

    return {
        "verdict": verdict,
        "explorer_version": explorer_version,
        "kg": {k: schema_info.get(k) for k in _KG_IDENTITY_FIELDS},
        "asserts": asserts,
        "summary": summary,
        "warnings": [],
        "data_sources": data_sources,
    }
