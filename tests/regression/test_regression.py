"""Regression tests: golden-file comparison for KG query results.

Detects ANY change in query output after KG rebuilds or code changes.
Uses pytest-regressions to save full results as YAML baselines.

Usage:
    pytest tests/regression/ -v                # compare against baselines
    pytest tests/regression/ --force-regen     # update baselines after intentional changes
"""

from pathlib import Path

import pytest
import yaml

import multiomics_explorer.api.functions as api
from multiomics_explorer.kg.queries_lib import (
    build_de_table_qc,
    build_differential_expression_by_gene,
    build_differential_expression_by_ortholog_results,
    build_gene_aa_sequence,
    build_gene_derived_metrics,
    build_gene_derived_metrics_summary,
    build_gene_details,
    build_gene_neighbors,
    build_genes_by_boolean_metric,
    build_genes_by_boolean_metric_summary,
    build_genes_by_categorical_metric,
    build_genes_by_categorical_metric_summary,
    build_genes_by_numeric_metric,
    build_gene_homologs,
    build_gene_ontology_terms,
    build_gene_overview,
    build_gene_response_profile,
    build_genes_by_function,
    build_genes_by_homolog_group,
    build_genes_by_homolog_group_summary,
    build_list_derived_metrics,
    build_list_derived_metrics_summary,
    build_list_experiments,
    build_list_experiments_summary,
    build_list_compartments,
    build_list_gene_categories,
    build_genes_by_metabolite_metabolism,
    build_list_metabolite_assays,
    build_list_metabolites,
    build_metabolites_by_gene_metabolism,
    build_metabolites_by_quantifies_assay,
    build_metabolites_by_quantifies_assay_summary,
    build_metabolites_by_flags_assay,
    build_metabolites_by_flags_assay_summary,
    build_assays_by_metabolite,
    build_assays_by_metabolite_summary,
    build_list_metric_types,
    build_list_organisms,
    build_list_publications,
    build_list_value_kinds,
    build_resolve_gene,
    build_search_homolog_groups,
    build_search_homolog_groups_summary,
    build_search_ontology,
    build_discussed_by_publication,
    build_discussed_by_publication_summary,
)

# ---------------------------------------------------------------------------
# Load cases (shared with evals)
# ---------------------------------------------------------------------------

CASES_PATH = Path(__file__).parent.parent / "evals" / "cases.yaml"
CASES = yaml.safe_load(CASES_PATH.read_text(encoding="utf-8"))
CASE_IDS = [c["id"] for c in CASES]

# ---------------------------------------------------------------------------
# Expected-failure cases (slice-2 worklist)
# ---------------------------------------------------------------------------
# Mechanism kept for future slices. The slice-2 worklist (6
# genes_by_metabolite cases pinned on the retired transport_confidence
# semantics) was cleared by the TCDB substrate_depth migration
# (docs/tool-specs/2026-08-20-tcdb-substrate-depth-migration.md): those
# cases are live acceptance again and their goldens are regenerated at
# Stage 3 of that build. Add an id here (with a dated reason) only when a
# golden must be held stale on purpose; strict=False — cases fail on value
# mismatch against the stale golden, not by raising.
_XFAIL_REASON = "no expected-failure cases currently"
XFAIL_CASES: set[str] = set()

_CASE_PARAMS = [
    pytest.param(
        c, marks=pytest.mark.xfail(reason=_XFAIL_REASON, strict=False),
    )
    if c["id"] in XFAIL_CASES
    else c
    for c in CASES
]

TOOL_BUILDERS = {
    "resolve_gene": build_resolve_gene,
    "genes_by_function": build_genes_by_function,
    "gene_overview": build_gene_overview,
    "gene_details": build_gene_details,
    "gene_homologs": build_gene_homologs,
    "gene_aa_sequence": build_gene_aa_sequence,
    "gene_neighbors": build_gene_neighbors,
    "list_organisms": build_list_organisms,
    "search_ontology": build_search_ontology,
    # genes_by_ontology: dispatched via api (L2) — returns envelope, not flat rows
    "genes_by_ontology": None,
    # ontology_term_details (PR 3b): every case uses `dispatch: api` — the
    # envelope (not_found, by_ontology, links_out_total, by_link_kind) is
    # the contract; the builder rows alone would hide it.
    "ontology_term_details": None,
    "gene_ontology_terms": build_gene_ontology_terms,
    "list_publications": build_list_publications,
    "discussed_by_publication": build_discussed_by_publication,
    "discussed_by_publication_summary": build_discussed_by_publication_summary,
    "list_metabolites": build_list_metabolites,
    "list_metabolite_assays": build_list_metabolite_assays,
    "genes_by_metabolite": build_genes_by_metabolite_metabolism,
    "metabolites_by_gene": build_metabolites_by_gene_metabolism,
    "metabolites_by_quantifies_assay": build_metabolites_by_quantifies_assay,
    "metabolites_by_quantifies_assay_summary": build_metabolites_by_quantifies_assay_summary,
    "metabolites_by_flags_assay": build_metabolites_by_flags_assay,
    "metabolites_by_flags_assay_summary": build_metabolites_by_flags_assay_summary,
    "assays_by_metabolite": build_assays_by_metabolite,
    "assays_by_metabolite_summary": build_assays_by_metabolite_summary,
    "list_derived_metrics": build_list_derived_metrics,
    "list_derived_metrics_summary": build_list_derived_metrics_summary,
    "gene_derived_metrics": build_gene_derived_metrics,
    "gene_derived_metrics_summary": build_gene_derived_metrics_summary,
    "genes_by_numeric_metric": build_genes_by_numeric_metric,
    "genes_by_boolean_metric": build_genes_by_boolean_metric,
    "genes_by_boolean_metric_summary": build_genes_by_boolean_metric_summary,
    "genes_by_categorical_metric": build_genes_by_categorical_metric,
    "genes_by_categorical_metric_summary": build_genes_by_categorical_metric_summary,
    "list_experiments": build_list_experiments,
    "list_experiments_summary": build_list_experiments_summary,
    "differential_expression_by_gene": build_differential_expression_by_gene,
    "search_homolog_groups": build_search_homolog_groups,
    "search_homolog_groups_summary": build_search_homolog_groups_summary,
    "genes_by_homolog_group": build_genes_by_homolog_group,
    "genes_by_homolog_group_summary": build_genes_by_homolog_group_summary,
    "differential_expression_by_ortholog": build_differential_expression_by_ortholog_results,
    "gene_response_profile": build_gene_response_profile,
    # ontology_landscape: dispatched via api (L2), not a query builder
    "ontology_landscape": None,
    # pathway_enrichment: dispatched via api (L2), not a query builder
    "pathway_enrichment": None,
    # kegg_module_completeness: every case uses `dispatch: api` — the
    # envelope (by_status, no_edge_count, by_class, top_organisms,
    # top_modules[*].organisms_without_edge) is the contract; the detail
    # builder rows alone would hide it.
    "kegg_module_completeness": None,
    # de_table_qc (docs/tool-specs/de-table-quality-surface.md): the builder
    # takes the api-resolved organism_name, so every case uses
    # `dispatch: api` (envelope incl. by_target is the contract).
    "de_table_qc": build_de_table_qc,
    # gene_set_enrichment (docs/tool-specs/gene-set-enrichment.md): returns
    # an EnrichmentResult like pathway_enrichment — dispatched via api (L2)
    # and captured as its full envelope (branch below), not a query builder.
    "gene_set_enrichment": None,
}


# ---------------------------------------------------------------------------
# Normalization for stable golden files
# ---------------------------------------------------------------------------


def _normalize(results: list[dict]) -> list[dict]:
    """Prepare query results for deterministic golden-file comparison.

    - Sort rows by locus_tag or gene key for stable ordering
    - Round floats to 4 decimal places to avoid precision noise
    - Sort dict keys and list values for consistent YAML output
    """
    # Determine sort key
    if results and "locus_tag" in results[0]:
        sort_key = "locus_tag"
    elif results and "gene" in results[0]:
        sort_key = "gene"
    elif results and "category" in results[0]:
        sort_key = "category"
    elif results and "id" in results[0]:
        sort_key = "id"
    elif results and "organism_name" in results[0]:
        sort_key = "organism_name"
    else:
        sort_key = None

    if sort_key:
        results = sorted(results, key=lambda r: str(r.get(sort_key, "")))

    cleaned = []
    for row in results:
        cleaned_row = {}
        for k in sorted(row.keys()):
            v = row[k]
            if isinstance(v, float):
                cleaned_row[k] = round(v, 4)
            elif isinstance(v, list):
                cleaned_row[k] = sorted(str(x) for x in v) if v else []
            else:
                cleaned_row[k] = v
        cleaned.append(cleaned_row)

    return cleaned


# ---------------------------------------------------------------------------
# Parameterized regression test
# ---------------------------------------------------------------------------


@pytest.mark.kg
@pytest.mark.parametrize("case", _CASE_PARAMS, ids=CASE_IDS)
def test_regression(conn, case, data_regression):
    tool = case["tool"]
    params = case.get("params", {})

    if case.get("dispatch") == "api":
        # Generic api (L2) envelope capture, opted in per case via
        # `dispatch: api` — for tools whose TOOL_BUILDERS entry pins the
        # builder-row shape on existing goldens (gene_overview,
        # list_organisms, metabolites_by_gene) but whose new envelope
        # surface (warnings, by_gene[], top_metabolic_capability) must be
        # pinned too. Same shape as the explicit api branches below.
        data = getattr(api, tool)(**params, conn=conn)
        normalized_rows = _normalize(data.get("results", []))
        envelope = {k: v for k, v in data.items() if k != "results"}
        envelope["results"] = normalized_rows
        envelope["row_count"] = len(normalized_rows)
        data_regression.check(
            {"case_id": case["id"], **envelope},
            basename=case["id"],
        )
        return
    if tool == "raw_cypher":
        results = conn.execute_query(params["query"])
    elif tool == "list_filter_values":
        filter_type = params.get("filter_type", "gene_category")
        _filter_builders = {
            "gene_category": build_list_gene_categories,
            "metric_type": build_list_metric_types,
            "value_kind": build_list_value_kinds,
            "compartment": build_list_compartments,
        }
        fb = _filter_builders.get(filter_type, build_list_gene_categories)
        cat_cypher, cat_params = fb()
        results = conn.execute_query(cat_cypher, **cat_params)
    elif tool == "gene_homologs_with_members":
        cypher, params_b = build_gene_homologs(locus_tags=params["locus_tags"])
        results = conn.execute_query(cypher, **params_b)
    elif tool == "ontology_landscape":
        data = api.ontology_landscape(**params, conn=conn)
        results = data["results"]
    elif tool == "genes_by_ontology":
        # Capture full envelope (top-level fields + results rows) — the new
        # response shape is rich and changes here should surface cleanly.
        data = api.genes_by_ontology(**params, conn=conn)
        normalized_rows = _normalize(data.get("results", []))
        envelope = {k: v for k, v in data.items() if k != "results"}
        envelope["results"] = normalized_rows
        envelope["row_count"] = len(normalized_rows)
        data_regression.check(
            {"case_id": case["id"], **envelope},
            basename=case["id"],
        )
        return
    elif tool == "pathway_enrichment":
        # Capture full envelope — shape changes (new summary fields, etc.)
        # should surface cleanly in the golden file diff.
        data = api.pathway_enrichment(**params, conn=conn).to_envelope()
        normalized_rows = _normalize(data.get("results", []))
        envelope = {k: v for k, v in data.items() if k != "results"}
        envelope["results"] = normalized_rows
        envelope["row_count"] = len(normalized_rows)
        data_regression.check(
            {"case_id": case["id"], **envelope},
            basename=case["id"],
        )
        return
    elif tool == "gene_set_enrichment":
        # EnrichmentResult (kind='gene_set'), same capture as
        # pathway_enrichment: the full envelope incl. not_found_genes /
        # empty_gene_sets / by_background_mode.
        data = api.gene_set_enrichment(**params, conn=conn).to_envelope()
        normalized_rows = _normalize(data.get("results", []))
        envelope = {k: v for k, v in data.items() if k != "results"}
        envelope["results"] = normalized_rows
        envelope["row_count"] = len(normalized_rows)
        data_regression.check(
            {"case_id": case["id"], **envelope},
            basename=case["id"],
        )
        return
    elif tool == "genes_by_numeric_metric":
        # Dispatch via api (L2) — builder takes resolved derived_metric_ids
        # only; the api handles metric_types → ID resolution + gate
        # validation. Capture full envelope so shape changes surface cleanly.
        data = api.genes_by_numeric_metric(**params, conn=conn)
        normalized_rows = _normalize(data.get("results", []))
        envelope = {k: v for k, v in data.items() if k != "results"}
        envelope["results"] = normalized_rows
        envelope["row_count"] = len(normalized_rows)
        data_regression.check(
            {"case_id": case["id"], **envelope},
            basename=case["id"],
        )
        return
    elif tool == "genes_by_boolean_metric":
        # Dispatch via api (L2) — builder takes resolved derived_metric_ids
        # only; the api handles metric_types → ID resolution. Capture full
        # envelope so shape changes surface cleanly.
        data = api.genes_by_boolean_metric(**params, conn=conn)
        normalized_rows = _normalize(data.get("results", []))
        envelope = {k: v for k, v in data.items() if k != "results"}
        envelope["results"] = normalized_rows
        envelope["row_count"] = len(normalized_rows)
        data_regression.check(
            {"case_id": case["id"], **envelope},
            basename=case["id"],
        )
        return
    elif tool == "genes_by_categorical_metric":
        # Dispatch via api (L2) — same as boolean. The api handles
        # metric_types → ID resolution + categories ⊆ allowed_categories
        # validation.
        data = api.genes_by_categorical_metric(**params, conn=conn)
        normalized_rows = _normalize(data.get("results", []))
        envelope = {k: v for k, v in data.items() if k != "results"}
        envelope["results"] = normalized_rows
        envelope["row_count"] = len(normalized_rows)
        data_regression.check(
            {"case_id": case["id"], **envelope},
            basename=case["id"],
        )
        return
    elif tool == "list_metabolites":
        # Dispatch via api (L2) — organism_names lowercasing + summary/detail
        # split + not_found computation live above the builder.
        data = api.list_metabolites(**params, conn=conn)
        normalized_rows = _normalize(data.get("results", []))
        envelope = {k: v for k, v in data.items() if k != "results"}
        envelope["results"] = normalized_rows
        envelope["row_count"] = len(normalized_rows)
        data_regression.check(
            {"case_id": case["id"], **envelope},
            basename=case["id"],
        )
        return
    elif tool == "discussed_by_publication":
        # Dispatch via api (L2) — case-insensitive DOI lowering + summary/detail
        # split + not_found / not_matched diff (resolved vs matched DOIs) live
        # above the builders. Mixed valid / edgeless / garbage DOIs pin the full
        # envelope incl. not_found / not_matched / top_publications.
        data = api.discussed_by_publication(**params, conn=conn)
        normalized_rows = _normalize(data.get("results", []))
        envelope = {k: v for k, v in data.items() if k != "results"}
        envelope["results"] = normalized_rows
        envelope["row_count"] = len(normalized_rows)
        data_regression.check(
            {"case_id": case["id"], **envelope},
            basename=case["id"],
        )
        return
    elif tool == "genes_by_metabolite":
        # Dispatch via api (L2) — two-arm dispatch + global sort + slice +
        # not_found / not_matched + auto-warning live above the builders.
        data = api.genes_by_metabolite(**params, conn=conn)
        normalized_rows = _normalize(data.get("results", []))
        envelope = {k: v for k, v in data.items() if k != "results"}
        envelope["results"] = normalized_rows
        envelope["row_count"] = len(normalized_rows)
        data_regression.check(
            {"case_id": case["id"], **envelope},
            basename=case["id"],
        )
        return
    else:
        builder = TOOL_BUILDERS[tool]
        # Strip tool-level params that aren't accepted by query builders
        builder_params = {k: v for k, v in params.items() if k not in ("deduplicate", "limit")}
        # Backlog 2.8: builders take exact canonical `organism_names`; the
        # case's organism text resolves through the api resolver first
        # (list_publications also keeps gene-less taxa, as the api does).
        for org_key in ("organism", "organisms"):
            if org_key in builder_params:
                builder_params["organism_names"] = api._resolve_organism_filter(
                    builder_params.pop(org_key), conn,
                    include_geneless=(tool.startswith("list_publications")),
                )
        cypher, query_params = builder(**builder_params)
        results = conn.execute_query(cypher, **query_params)
        # gene_details returns g{.*} AS gene — unwrap for flat comparison
        if tool == "gene_details" and results and "gene" in results[0]:
            results = [r["gene"] for r in results if r.get("gene") is not None]

    normalized = _normalize(results)
    data_regression.check({
        "case_id": case["id"],
        "row_count": len(normalized),
        "rows": normalized,
    }, basename=case["id"])
