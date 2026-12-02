"""MCP tool implementations for the Multiomics Knowledge Graph."""

import logging
from typing import Annotated, Literal

from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field, model_serializer


class SparseRow(BaseModel):
    """Row model that serializes only the fields the api layer actually set.

    The api layer strips columns an ontology does not own (design §3 strip
    rule); Pydantic would otherwise re-add every Optional field as ``null``
    on the wire. This base keeps a field iff it was explicitly provided —
    so an owned-but-absent value (``tier: null`` on an eggNOG-only TCDB
    edge) survives, while a non-applicable column (``bit_score`` on a GO
    row) is omitted. ``outputSchema`` is unchanged (all fields Optional).
    """

    @model_serializer(mode="wrap")
    def _only_set_fields(self, handler):
        data = handler(self)
        keep = self.model_fields_set
        return {k: v for k, v in data.items() if k in keep}

# SparseRow is defined above the package imports on purpose (base class for
# every row model below; keeps the wire-format rule next to the models).
import multiomics_explorer.api.functions as api  # noqa: E402
from multiomics_explorer.kg.connection import GraphConnection  # noqa: E402
from multiomics_explorer.kg.constants import VALID_CLUSTER_TYPES  # noqa: E402
from multiomics_explorer.mcp_server.params import (  # noqa: E402
    BackgroundFactorsParam,
    CallClassParam,
    CompartmentParam,
    EvidenceParam,
    ExcludeMetaboliteIdsParam,
    GrowthPhasesParam,
    InformativeOnlyParam,
    LimitOptionalParam,
    LimitParam,
    MaxTierParam,
    MetaboliteIdsChemistryParam,
    MetaboliteIdsChemistryRequiredParam,
    MetaboliteIdsParam,
    MetaboliteIdsRequiredParam,
    MinEvidenceScoreParam,
    ModuleTypeParam,
    OffsetParam,
    OmicsTypeParam,
    OntologyKey,
    OrganismContainsParam,
    OrganismFromTagsParam,
    OrganismFromTagsSingleParam,
    OrganismParam,
    OrganismRequiredParam,
    OrganismScopeParam,
    OrganismSingleParam,
    OrganismsParam,
    PublicationDoisParam,
    PublicationDoisRequiredParam,
    SourcesParam,
    SummaryParam,
    TcdbCallParam,
    TreatmentTypeParam,
    VerboseParam,
)

logger = logging.getLogger(__name__)


def _conn(ctx: Context) -> GraphConnection:
    """Get the Neo4j connection from lifespan context."""
    return ctx.request_context.lifespan_context.conn


def _kg_compat_report(ctx: Context) -> dict:
    """Get the cached KG compatibility report from lifespan context.

    Computed once in mcp_server/server.py:lifespan; the kg_release_info
    tool reads from this cache."""
    return ctx.request_context.lifespan_context.kg_compat_report


def _resolve_batch_limit(locus_tags: list[str], k: int = 1) -> int:
    """Resolve a batch tool's `limit=None` default to a concrete row count.

    Sized for an LLM context window (llm-review 2b.2): return the whole
    batch by default (fan-out `k` rows per input gene), floored at 25 so a
    tiny batch still gets a sane page size. Callers should only invoke this
    when `limit is None`.
    """
    return max(25, len(locus_tags) * k)


# ---------------------------------------------------------------------------
# shared enrichment models (pathway / cluster / gene_set enrichment)
# ---------------------------------------------------------------------------

_DE_BACKGROUND_MODE_DESC = (
    "Background this test used: 'table_scope' (genes the DE table lists), "
    "'organism' (whole genome), 'annotated' or 'explicit'. Under "
    "background='auto' a full table uses 'table_scope', a significant-only "
    "or filtered table 'organism'."
)


class EnrichmentByBackgroundMode(BaseModel):
    background_mode: str = Field(
        description="Background used by these tests (e.g. 'table_scope', 'organism', 'cluster_union')."
    )
    n_tests: int = Field(description="Fisher tests run with this background")
    n_significant: int = Field(description="Tests with p_adjust below pvalue_cutoff")


_BY_BACKGROUND_MODE_DESC = (
    "Tests per background mode actually used (one entry per mode). "
    "See docs://analysis/enrichment."
)


# ---------------------------------------------------------------------------
# pathway_enrichment response models (module-level for direct importability)
# ---------------------------------------------------------------------------

class PathwayEnrichmentResult(SparseRow):
    cluster: str = Field(
        description="Cluster key '{experiment_id}|{timepoint}|{direction}'"
    )
    experiment_id: str = Field(description="Experiment identifier")
    name: str | None = Field(
        default=None, description="Experiment display name"
    )
    timepoint: str = Field(
        description="Timepoint label; 'NA' for experiments without timepoints"
    )
    timepoint_hours: float | None = Field(
        default=None,
        description="Numeric time in hours",
    )
    timepoint_order: int | None = Field(
        default=None, description="Integer ordinal of the timepoint"
    )
    direction: str = Field(
        description="Expression direction: 'up' or 'down'"
    )
    omics_type: str | None = Field(
        default=None,
        description="Experiment omics type (transcriptomics, proteomics, ...)",
    )
    table_scope: str | None = Field(
        default=None, description="Coarse table_scope classifier"
    )
    background_mode: str | None = Field(
        default=None,
        description=_DE_BACKGROUND_MODE_DESC,
    )
    treatment_type: list[str] | None = Field(
        default=None, description="Treatment-type tags"
    )
    background_factors: list[str] | None = Field(
        default=None, description="Background-condition tags"
    )
    is_time_course: bool | None = Field(
        default=None, description="True for time-course experiments"
    )
    growth_phase: str | None = Field(
        default=None,
        description="Physiological state of the culture at this timepoint. Timepoint-level, not gene-specific.",
    )
    term_id: str = Field(description="Ontology term ID")
    term_name: str = Field(description="Ontology term display name")
    level: int | None = Field(
        default=None, description="Hierarchy depth of the term (0 = root)"
    )
    is_informative: bool = Field(
        description=(
            "True if the term is not flagged is_uninformative in the KG. Always "
            "present, regardless of informative_only setting, so callers can "
            "post-filter or diagnose. With default informative_only=True, all rows "
            "have is_informative=True by construction; pass informative_only=False "
            "to opt out and see uninformative terms."
        ),
    )
    tree: str | None = Field(default=None, description="BRITE tree name (sparse: BRITE only)")
    tree_code: str | None = Field(default=None, description="BRITE tree code (sparse: BRITE only)")
    module_type: str | None = Field(
        default=None,
        description="KEGG module type: 'pathway' (a route) or 'signature' (a marker set). kegg_module only.",
    )
    gene_ratio: str = Field(
        description="'k/n' string — DE genes in pathway over total DE genes in cluster (clusterProfiler: GeneRatio)"
    )
    gene_ratio_numeric: float = Field(
        description="k/n as float"
    )
    bg_ratio: str = Field(
        description="'M/N' string — pathway members over background size (clusterProfiler: BgRatio)"
    )
    bg_ratio_numeric: float = Field(
        description="M/N as float"
    )
    rich_factor: float = Field(
        description="k/M — fraction of pathway's background members that are DE (clusterProfiler: RichFactor)"
    )
    fold_enrichment: float = Field(
        description="(k/n) / (M/N) — observed over null (clusterProfiler: FoldEnrichment)"
    )
    pvalue: float = Field(
        description="Fisher-exact p-value (one-sided enrichment)"
    )
    p_adjust: float = Field(
        description="Benjamini-Hochberg FDR within cluster (clusterProfiler: p.adjust)"
    )
    count: int = Field(
        description="k — DE genes in pathway (clusterProfiler: Count)"
    )
    bg_count: int = Field(
        description="M — pathway members in cluster's background"
    )
    signed_score: float = Field(
        description="sign * -log10(p_adjust); sign from direction (up: +, down: -)"
    )
    foreground_gene_ids: list[str] | None = Field(
        default=None,
        description="Verbose only: the k DE genes in this pathway (clusterProfiler: geneID split)",
    )
    background_gene_ids: list[str] | None = Field(
        default=None,
        description="Verbose only: pathway members in background NOT in DE set (non-overlapping complement)",
    )


class PathwayEnrichmentByExperiment(BaseModel):
    experiment_id: str = Field(description="Experiment identifier")
    name: str | None = Field(default=None, description="Experiment display name")
    omics_type: str | None = Field(default=None, description="Omics type")
    table_scope: str | None = Field(default=None, description="table_scope classifier")
    treatment_type: list[str] | None = Field(default=None, description="Treatment tags")
    background_factors: list[str] | None = Field(default=None, description="Background condition tags")
    is_time_course: bool | None = Field(default=None, description="Time-course flag")
    n_tests: int = Field(description="Total Fisher tests across this experiment's clusters")
    n_significant: int = Field(description="Tests with p_adjust below cutoff")
    n_clusters: int = Field(description="Distinct clusters contributed by this experiment")


class PathwayEnrichmentByDirection(BaseModel):
    direction: str = Field(description="Expression direction: 'up' or 'down'")
    n_tests: int = Field(description="Total tests for this direction")
    n_significant: int = Field(description="Significant tests for this direction")


class PathwayEnrichmentByOmicsType(BaseModel):
    omics_type: str = Field(description="Omics type")
    n_tests: int = Field(description="Total tests for this omics type")
    n_significant: int = Field(description="Significant tests for this omics type")


class PathwayEnrichmentClusterSummary(BaseModel):
    n_clusters: int = Field(description="Total clusters produced")
    n_tests_min: int = Field(description="Min tests per cluster")
    n_tests_median: float = Field(description="Median tests per cluster")
    n_tests_max: int = Field(description="Max tests per cluster")
    n_significant_min: int = Field(description="Min significant tests per cluster")
    n_significant_median: float = Field(description="Median significant tests per cluster")
    n_significant_max: int = Field(description="Max significant tests per cluster")
    universe_size_min: int = Field(description="Min background size across clusters")
    universe_size_median: float = Field(description="Median background size")
    universe_size_max: int = Field(description="Max background size")


class PathwayEnrichmentTopCluster(BaseModel):
    cluster: str = Field(description="Cluster key")
    experiment_id: str = Field(description="Experiment identifier")
    name: str | None = Field(default=None, description="Experiment display name")
    timepoint: str = Field(description="Timepoint label")
    timepoint_hours: float | None = Field(default=None, description="Hours")
    timepoint_order: int | None = Field(default=None, description="Ordinal")
    direction: str = Field(description="Expression direction")
    omics_type: str | None = Field(default=None, description="Omics type")
    table_scope: str | None = Field(default=None, description="table_scope")
    treatment_type: list[str] | None = Field(default=None, description="Treatment tags")
    background_factors: list[str] | None = Field(default=None, description="Background tags")
    is_time_course: bool | None = Field(default=None, description="Time-course flag")
    n_tests: int = Field(description="Tests in this cluster")
    n_significant: int = Field(description="Significant tests in this cluster")
    universe_size: int = Field(description="Cluster's background size")
    min_padj: float = Field(description="Smallest p_adjust within this cluster")


class PathwayEnrichmentTopPathway(BaseModel):
    cluster: str = Field(description="Cluster key")
    term_id: str = Field(description="Ontology term ID")
    term_name: str = Field(description="Ontology term name")
    p_adjust: float = Field(description="BH-adjusted p-value")
    signed_score: float = Field(description="Signed score")


class PathwayEnrichmentTermValidation(BaseModel):
    not_found: list[str] = Field(
        default_factory=list,
        description="term_ids absent from the KG entirely",
    )
    wrong_ontology: list[str] = Field(
        default_factory=list,
        description="term_ids present but in a different ontology label",
    )
    wrong_level: list[str] = Field(
        default_factory=list,
        description="term_ids in the ontology but at the wrong level",
    )
    filtered_out: list[str] = Field(
        default_factory=list,
        description="term_ids valid but excluded by size bounds (irrelevant here since wide bounds are used internally)",
    )
    resolved_aliases: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Bare term_ids (e.g. 'ko00910', 'GO:0006979') coerced to canonical CURIEs, {input: [canonical]}. Empty when none were coerced.",
    )


class PathwayEnrichmentClusterSkipped(BaseModel):
    cluster: str = Field(description="Cluster key that was skipped")
    reason: str = Field(
        description="Skip reason: 'empty_gene_set' | 'no_pathways_in_size_range' | 'empty_background'"
    )


class PathwayEnrichmentResponse(BaseModel):
    organism_name: str = Field(description="Single organism")
    ontology: str = Field(description="Ontology used")
    level: int | None = Field(default=None, description="Hierarchy level used (or None for term_ids-only)")
    total_matching: int = Field(
        description="Rows pageable under the active `include_nonsignificant` filter, "
                    "pre-offset/limit: all Fisher tests run when True, or just "
                    "`n_significant` when False (the default) — so an empty `results` "
                    "page always means total_matching=0."
    )
    returned: int = Field(description="Rows in this response")
    truncated: bool = Field(description="True when total_matching exceeds offset+returned")
    offset: int = Field(default=0, description="Pagination offset")
    n_significant: int = Field(description="Rows with p_adjust below pvalue_cutoff")
    by_experiment: list[PathwayEnrichmentByExperiment] = Field(
        default_factory=list,
        description="Per-experiment tests + significance, sorted desc by "
                    "n_significant. Capped to the first 10 on detail calls; "
                    "summary=True returns the full list.",
    )
    by_experiment_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 — `summary=True` returns the full list.")
    by_direction: list[PathwayEnrichmentByDirection] = Field(
        default_factory=list, description="Per-direction aggregates"
    )
    by_omics_type: list[PathwayEnrichmentByOmicsType] = Field(
        default_factory=list, description="Per-omics-type aggregates"
    )
    by_background_mode: list[EnrichmentByBackgroundMode] = Field(
        default_factory=list, description=_BY_BACKGROUND_MODE_DESC,
    )
    cluster_summary: PathwayEnrichmentClusterSummary = Field(
        description="Distribution stats across clusters"
    )
    top_clusters_by_min_padj: list[PathwayEnrichmentTopCluster] = Field(
        default_factory=list, description="Top 5 clusters by smallest p_adjust"
    )
    top_pathways_by_padj: list[PathwayEnrichmentTopPathway] = Field(
        default_factory=list,
        description="Top 10 pathways ranked by p_adjust ascending across "
                    "all clusters — a genuine top-10 in both summary and "
                    "detail calls (unlike `by_experiment`, `summary=True` "
                    "does not expand this list).",
    )
    not_found: list[str] = Field(
        default_factory=list, description="Requested experiment_ids absent from KG"
    )
    not_matched: list[str] = Field(
        default_factory=list, description="Experiment IDs found but wrong organism"
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="Diagnostic strings: tested experiments that carry data "
        "caveats, those whose values the KG changed from the paper "
        "(fold_change_provenance), and experiments with no known table_scope "
        "(tested against the organism under 'auto'). [] when clean.",
    )
    no_expression: list[str] = Field(
        default_factory=list, description="Experiments matching organism but with no DE rows"
    )
    not_found_experiments: list[str] = Field(
        default_factory=list,
        description="experiment_ids absent from the KG (partial-batch bucket; "
                    "raises instead when every requested experiment_id lands here).",
    )
    term_validation: PathwayEnrichmentTermValidation = Field(
        description="Namespaced passthrough of term_id validation from genes_by_ontology"
    )
    clusters_skipped: list[PathwayEnrichmentClusterSkipped] = Field(
        default_factory=list, description="Clusters that produced no rows, with reason"
    )
    enrichment_params: dict | None = Field(
        default=None,
        description="ORA parameters used for this call. See docs://analysis/enrichment.",
    )
    filters_applied: dict = Field(
        default_factory=dict,
        description="Echo of the trust filters actually set on this call. See docs://analysis/annotation_evidence.",
    )
    trust_axes: dict = Field(
        default_factory=dict,
        description="Trust axes the chosen ontology carries, e.g. {'tcdb': ['sources','evidence','tier']} (TCDB has no evidence_score).",
    )
    background_filtered: bool = Field(
        default=False,
        description="True when a trust filter narrowed the background.",
    )
    interpro_type: str | None = Field(
        default=None,
        description="Echo of the interpro_type stratum used (sparse: only when ontology='interpro').",
    )
    module_type: str | None = Field(
        default=None,
        description="Echo of the module_type filter used; null when none was given (kegg_module only).",
    )
    results: list[PathwayEnrichmentResult] = Field(
        default_factory=list, description="Long-format result rows (one Fisher test per row)"
    )


# ---------------------------------------------------------------------------
# cluster_enrichment response models (module-level for direct importability)
# ---------------------------------------------------------------------------

class ClusterEnrichmentResult(SparseRow):
    cluster: str = Field(description="Cluster name from the clustering analysis")
    cluster_id: str = Field(description="Cluster ID from KG")
    term_id: str = Field(description="Ontology term ID")
    term_name: str = Field(description="Ontology term display name")
    level: int | None = Field(default=None, description="Hierarchy depth (0 = root)")
    is_informative: bool = Field(
        description=(
            "True if the term is not flagged is_uninformative in the KG. Always "
            "present, regardless of informative_only setting, so callers can "
            "post-filter or diagnose. With default informative_only=True, all rows "
            "have is_informative=True by construction; pass informative_only=False "
            "to opt out and see uninformative terms."
        ),
    )
    tree: str | None = Field(default=None, description="BRITE tree name (sparse: BRITE only)")
    tree_code: str | None = Field(default=None, description="BRITE tree code (sparse: BRITE only)")
    module_type: str | None = Field(
        default=None,
        description="KEGG module type: 'pathway' (a route) or 'signature' (a marker set). kegg_module only.",
    )
    gene_ratio: str = Field(
        description="'k/n' string — cluster genes in pathway over total cluster genes (clusterProfiler: GeneRatio)"
    )
    gene_ratio_numeric: float = Field(description="k/n as float")
    bg_ratio: str = Field(
        description="'M/N' string — pathway members over background size (clusterProfiler: BgRatio)"
    )
    bg_ratio_numeric: float = Field(description="M/N as float")
    rich_factor: float = Field(
        description="k/M — fraction of pathway's background members in cluster (clusterProfiler: RichFactor)"
    )
    fold_enrichment: float = Field(
        description="(k/n) / (M/N) — observed over null (clusterProfiler: FoldEnrichment)"
    )
    pvalue: float = Field(description="Fisher-exact p-value (one-sided enrichment)")
    p_adjust: float = Field(
        description="Benjamini-Hochberg FDR within cluster (clusterProfiler: p.adjust)"
    )
    count: int = Field(description="k — cluster genes in pathway (clusterProfiler: Count)")
    bg_count: int = Field(description="M — pathway members in cluster's background")
    background_mode: str | None = Field(
        default=None,
        description="Background this test used: 'cluster_union', 'organism', 'annotated' or 'explicit'.",
    )
    # Verbose fields
    cluster_functional_description: str | None = Field(
        default=None, description="Verbose: functional description of cluster"
    )
    cluster_expression_dynamics: str | None = Field(
        default=None, description="Verbose: expression dynamics of cluster"
    )
    cluster_temporal_pattern: str | None = Field(
        default=None, description="Verbose: temporal pattern of cluster"
    )
    cluster_member_count: int | None = Field(
        default=None, description="Verbose: total genes in this cluster"
    )


class ClusterEnrichmentByCluster(BaseModel):
    cluster_id: str = Field(description="Cluster ID")
    cluster_name: str = Field(description="Cluster name")
    member_count: int = Field(description="Genes in cluster")
    significant_terms: int = Field(description="Terms with p_adjust below cutoff")


class ClusterEnrichmentByTerm(BaseModel):
    term_id: str = Field(description="Term ID")
    term_name: str = Field(description="Term name")
    n_clusters: int = Field(description="Clusters where this term is significant")


class ClusterEnrichmentClusterSkipped(BaseModel):
    cluster_id: str = Field(description="Cluster ID")
    cluster_name: str = Field(description="Cluster name")
    member_count: int | None = Field(default=None, description="Genes in cluster")
    reason: str = Field(description="Why skipped")


class ClusterEnrichmentResponse(BaseModel):
    analysis_id: str | None = Field(default=None, description="Clustering analysis ID")
    analysis_name: str | None = Field(default=None, description="Clustering analysis name")
    organism_name: str = Field(description="Single organism")
    cluster_method: str | None = Field(default=None, description="Clustering method")
    cluster_type: str | None = Field(default=None, description="Cluster type")
    omics_type: str | None = Field(default=None, description="Omics type")
    treatment_type: list[str] = Field(default_factory=list, description="Treatment types")
    background_factors: list[str] = Field(default_factory=list, description="Background factors")
    growth_phases: list[str] = Field(default_factory=list, description="Growth phases")
    experiment_ids: list[str] = Field(default_factory=list, description="Linked experiment IDs")
    ontology: str = Field(description="Ontology used")
    level: int | None = Field(default=None, description="Hierarchy level")
    tree: str | None = Field(default=None, description="BRITE tree (if applicable)")
    total_matching: int = Field(
        description="Rows pageable under the active `include_nonsignificant` filter, "
                    "pre-offset/limit: all Fisher tests run when True, or just "
                    "`n_significant` when False (the default) — so an empty `results` "
                    "page always means total_matching=0."
    )
    returned: int = Field(description="Rows in this response")
    truncated: bool = Field(description="True when total_matching exceeds offset+returned")
    offset: int = Field(default=0, description="Pagination offset")
    n_significant: int = Field(description="Rows with p_adjust below cutoff")
    by_cluster: list[ClusterEnrichmentByCluster] = Field(
        default_factory=list, description="Per-cluster significance counts"
    )
    by_term: list[ClusterEnrichmentByTerm] = Field(
        default_factory=list, description="Top terms by number of clusters"
    )
    by_background_mode: list[EnrichmentByBackgroundMode] = Field(
        default_factory=list, description=_BY_BACKGROUND_MODE_DESC,
    )
    clusters_tested: int = Field(description="Clusters passing size filter")
    not_found: list[str] = Field(default_factory=list, description="Analysis IDs absent from KG")
    not_matched: list[str] = Field(default_factory=list, description="Analysis IDs wrong organism")
    warnings: list[str] = Field(
        default_factory=list,
        description="Diagnostic strings: an analysis with zero cluster→gene "
        "rows (a normal empty result, not the not_found raise); its "
        "experiments that carry data caveats, or whose values the KG "
        "changed from the paper. [] when clean.")
    clusters_skipped: list[ClusterEnrichmentClusterSkipped] = Field(
        default_factory=list, description="Clusters filtered out or producing no rows"
    )
    term_validation: PathwayEnrichmentTermValidation = Field(
        description="Namespaced passthrough of term_id validation from genes_by_ontology"
    )
    enrichment_params: dict | None = Field(
        default=None,
        description="ORA parameters used for this call. See docs://analysis/enrichment.",
    )
    filters_applied: dict = Field(
        default_factory=dict,
        description="Echo of the trust filters actually set on this call. See docs://analysis/annotation_evidence.",
    )
    trust_axes: dict = Field(
        default_factory=dict,
        description="Trust axes the chosen ontology carries, e.g. {'tcdb': ['sources','evidence','tier']} (TCDB has no evidence_score).",
    )
    background_filtered: bool = Field(
        default=False,
        description="True when a trust filter narrowed the background.",
    )
    interpro_type: str | None = Field(
        default=None,
        description="Echo of the interpro_type stratum used (sparse: only when ontology='interpro').",
    )
    module_type: str | None = Field(
        default=None,
        description="Echo of the module_type filter used; null when none was given (kegg_module only).",
    )
    results: list[ClusterEnrichmentResult] = Field(
        default_factory=list, description="Long-format result rows"
    )


# ---------------------------------------------------------------------------
# gene_set_enrichment response models (module-level for direct importability)
# ---------------------------------------------------------------------------

class GeneSetEnrichmentResult(SparseRow):
    cluster: str = Field(
        description="Cluster key '{experiment_id}|{timepoint}|{direction}'"
    )
    experiment_id: str = Field(description="Experiment identifier")
    name: str | None = Field(default=None, description="Experiment display name")
    timepoint: str = Field(
        description="Timepoint label; 'NA' for experiments without timepoints"
    )
    timepoint_hours: float | None = Field(default=None, description="Numeric time in hours")
    timepoint_order: int | None = Field(
        default=None, description="Integer ordinal of the timepoint"
    )
    direction: str = Field(description="Expression direction: 'up' or 'down'")
    omics_type: str | None = Field(
        default=None,
        description="Experiment omics type (transcriptomics, proteomics, ...)",
    )
    table_scope: str | None = Field(
        default=None, description="Coarse table_scope classifier"
    )
    background_mode: str | None = Field(
        default=None, description=_DE_BACKGROUND_MODE_DESC,
    )
    treatment_type: list[str] | None = Field(default=None, description="Treatment-type tags")
    background_factors: list[str] | None = Field(
        default=None, description="Background-condition tags"
    )
    is_time_course: bool | None = Field(
        default=None, description="True for time-course experiments"
    )
    growth_phase: str | None = Field(
        default=None,
        description="Physiological state of the culture at this timepoint. Timepoint-level, not gene-specific.",
    )
    term_id: str = Field(description="Gene-set name (the key you passed in gene_sets)")
    term_name: str = Field(description="Gene-set name (same as term_id)")
    gene_ratio: str = Field(
        description="'k/n' string — DE genes in the set over total DE genes in cluster (clusterProfiler: GeneRatio)"
    )
    gene_ratio_numeric: float = Field(description="k/n as float")
    bg_ratio: str = Field(
        description="'M/N' string — set members in background over background size (clusterProfiler: BgRatio)"
    )
    bg_ratio_numeric: float = Field(description="M/N as float")
    rich_factor: float = Field(
        description="k/M — fraction of the set's background members that are DE (clusterProfiler: RichFactor)"
    )
    fold_enrichment: float = Field(
        description="(k/n) / (M/N) — observed over null (clusterProfiler: FoldEnrichment)"
    )
    pvalue: float = Field(description="Fisher-exact p-value (one-sided enrichment)")
    p_adjust: float = Field(
        description="Benjamini-Hochberg FDR over the family set by p_adjust_across: "
                    "this set across all tables ('tables') or all sets in this cluster ('terms')."
    )
    count: int = Field(description="k — DE genes in the set (clusterProfiler: Count)")
    bg_count: int = Field(description="M — set members in cluster's background")
    signed_score: float = Field(
        description="sign * -log10(p_adjust); sign from direction (up: +, down: -)"
    )


class GeneSetEnrichmentResponse(BaseModel):
    organism_name: str = Field(description="Single organism")
    total_matching: int = Field(
        description="Rows pageable under the active `include_nonsignificant` filter, "
                    "pre-offset/limit: all Fisher tests run when True, or just "
                    "`n_significant` when False (the default)."
    )
    returned: int = Field(description="Rows in this response")
    truncated: bool = Field(description="True when total_matching exceeds offset+returned")
    offset: int = Field(default=0, description="Pagination offset")
    n_significant: int = Field(description="Rows with p_adjust below pvalue_cutoff")
    by_experiment: list[PathwayEnrichmentByExperiment] = Field(
        default_factory=list,
        description="Per-experiment tests + significance, sorted desc by "
                    "n_significant. Capped to the first 10 on detail calls; "
                    "summary=True returns the full list.",
    )
    by_experiment_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 — `summary=True` returns the full list.")
    by_direction: list[PathwayEnrichmentByDirection] = Field(
        default_factory=list, description="Per-direction aggregates"
    )
    by_omics_type: list[PathwayEnrichmentByOmicsType] = Field(
        default_factory=list, description="Per-omics-type aggregates"
    )
    by_background_mode: list[EnrichmentByBackgroundMode] = Field(
        default_factory=list, description=_BY_BACKGROUND_MODE_DESC,
    )
    cluster_summary: PathwayEnrichmentClusterSummary = Field(
        description="Distribution stats across clusters"
    )
    top_clusters_by_min_padj: list[PathwayEnrichmentTopCluster] = Field(
        default_factory=list, description="Top 5 clusters by smallest p_adjust"
    )
    top_pathways_by_padj: list[PathwayEnrichmentTopPathway] = Field(
        default_factory=list,
        description="Top 10 (cluster, gene set) tests ranked by p_adjust ascending "
                    "across all clusters (term_id = set name).",
    )
    not_found: list[str] = Field(
        default_factory=list, description="Requested experiment_ids absent from KG"
    )
    not_matched: list[str] = Field(
        default_factory=list, description="Experiment IDs found but wrong organism"
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="Diagnostic strings: empty gene sets, tested experiments that "
        "carry data caveats or whose values the KG changed from the paper "
        "(fold_change_provenance), and experiments with no known table_scope "
        "(tested against the organism under 'auto'). [] when clean.",
    )
    no_expression: list[str] = Field(
        default_factory=list, description="Experiments matching organism but with no DE rows"
    )
    not_found_experiments: list[str] = Field(
        default_factory=list,
        description="experiment_ids absent from the KG (partial-batch bucket; "
                    "raises instead when every requested experiment_id lands here).",
    )
    not_found_genes: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Per set, the locus tags not found in the organism, {set_name: [locus_tags]}. "
                    "They are dropped before testing.",
    )
    empty_gene_sets: list[str] = Field(
        default_factory=list,
        description="Sets left with no gene in the organism; not tested.",
    )
    clusters_skipped: list[PathwayEnrichmentClusterSkipped] = Field(
        default_factory=list, description="Clusters that produced no rows, with reason"
    )
    enrichment_params: dict | None = Field(
        default=None,
        description="ORA parameters used for this call (incl. background_mode as "
                    "requested and p_adjust_across). See docs://analysis/enrichment.",
    )
    results: list[GeneSetEnrichmentResult] = Field(
        default_factory=list, description="Long-format result rows (one Fisher test per row)"
    )


# ---------------------------------------------------------------------------
# list_metabolites response models (module-level for direct importability)
# ---------------------------------------------------------------------------

class MetaboliteStereoRelative(BaseModel):
    """One stereo relative of a list_metabolites row (KG-wide counts)."""
    metabolite_id: str = Field(description="Relative's full prefixed ID (e.g. 'kegg.compound:C00097' L-Cysteine). Pass it to genes_by_metabolite(metabolite_ids=...).")
    name: str = Field(description="Relative's name (e.g. 'L-Cysteine').")
    relation: Literal["specific_form", "unspecified_form", "enantiomer"] = Field(description="What the relative is to this row's metabolite: 'specific_form' (L-Cysteine of Cysteine), 'unspecified_form' (Cysteine of L-Cysteine) or 'enantiomer' (D-Cysteine of L-Cysteine).")
    catalyst_gene_count: int = Field(default=0, description="KG-wide catalyst genes on the relative (same meaning as the row field), e.g. 652 for L-Cysteine.")
    transporter_gene_count: int = Field(default=0, description="KG-wide transporter genes on the relative (same meaning as the row field), e.g. 2554 for L-Cysteine.")


class MetaboliteResult(SparseRow):
    # compact
    metabolite_id: str = Field(description="Full prefixed ID (e.g. 'kegg.compound:C00031'). Most carry the kegg.compound: namespace; a smaller set carry chebi: (TCDB-curated transport-only substrates).")
    name: str = Field(description="Metabolite name (e.g. 'D-Glucose', 'L-Glutamate').")
    formula: str | None = Field(default=None, description="Hill-notation chemical formula (e.g. 'C6H12O6'). Null on a minority of metabolites (mostly TCDB-curated generic substrates).")
    elements: list[str] = Field(default_factory=list, description="Sorted unique element symbols present in formula (e.g. ['C','H','O']). Empty when formula is null. Filter on this — never on `formula` substring (Hill notation has element-clash footguns: 'Cl' contains 'C', 'Na' contains 'N'). Presence list (no atom counts; stoichiometry lives in `formula`).")
    mass: float | None = Field(default=None, description="Monoisotopic mass in Da (e.g. 180.156). Null on a minority of metabolites.")
    catalyst_gene_count: int = Field(default=0, description="Distinct catalyst genes via Gene → Reaction → Metabolite (catalysis arm only). Transport-only metabolites read 0 here with transporter_gene_count > 0; evidence_sources==['metabolomics'] means no gene path at all. Drill in via genes_by_metabolite.")
    organism_count: int = Field(default=0, description="Distinct organisms reaching this metabolite via KEGG reactions or TCDB transport only; GO reach is go_transport_organism_count. The organism_names filter matches either.")
    transporter_count: int = Field(default=0, description="Distinct TCDB systems curated with this metabolite that some gene points at directly (tcdb_gate='direct'). Systems, not genes — pair with transporter_gene_count and catalyst_gene_count; drill via genes_by_metabolite.")
    transporter_gene_count: int = Field(default=0, description="Distinct genes (all organisms) with a direct TCDB system curated with this metabolite (precomputed Metabolite.transporter_gene_count). catalyst_gene_count=0 with transporter_gene_count>0 = transport-only; drill via genes_by_metabolite.")
    evidence_sources: list[str] = Field(default_factory=list, description="Path provenance, any of 'metabolism', 'transport', 'metabolomics', 'go_transport' (e.g. ['metabolism', 'transport']). Definitions: list_filter_values(filter_type='evidence_source').")
    go_transport_organism_names: list[str] | None = Field(default=None, description="Organisms with a gene directly annotated to a GO transport term for this target. Absent = no directly annotated gene path, not 'no GO transport edge'. Drill via genes_by_metabolite(evidence_sources=['go_transport']).")
    go_transport_organism_count: int | None = Field(default=None, description="Number of organisms in go_transport_organism_names. Absent = no directly annotated gene path, not 'no GO transport edge'.")
    chebi_id: str | None = Field(default=None, description="ChEBI ID (raw numeric, e.g. '4167'). Populated on most metabolites — 100% of chebi:-IDed transport-only metabolites (extracted from the ID itself), plus the kegg.compound:-IDed metabolites that cross-ref ChEBI.")
    pathway_ids: list[str] = Field(default_factory=list, description="KEGG pathway memberships (e.g. ['kegg.pathway:ko00010', 'kegg.pathway:ko01100']). Empty when no Metabolite_in_pathway edges. Drill in via genes_by_ontology(ontology='kegg', term_ids=[pathway_id], organism=...).")
    pathway_count: int = Field(default=0, description="Distinct count of KEGG pathways this metabolite is in (e.g. 5). Routing signal — when > 0, drill in via genes_by_ontology(ontology='kegg', term_ids=[pathway_id], organism=...) for genes annotated to those pathways. Equal to size(pathway_ids).")
    # Metabolomics measurement rollup (Phase 1 plumbing — spec §6.6)
    measured_assay_count: int = Field(default=0, description="Distinct MetaboliteAssay edges anchored to this metabolite (precomputed Metabolite.measured_assay_count). When > 0, the metabolite has experimental measurement coverage.")
    measured_paper_count: int = Field(default=0, description="Distinct papers measuring this metabolite (precomputed). Non-zero on metabolites with metabolomics evidence.")
    measured_organisms: list[str] = Field(default_factory=list, description="Organism preferred_names with at least one MetaboliteAssay anchored to this metabolite. Populated when measured_assay_count > 0; [] otherwise.")
    measured_compartments: list[str] = Field(default_factory=list, description="Wet-lab compartments observed for this metabolite (subset of {'whole_cell', 'extracellular', 'vesicle'}). Empty on unmeasured metabolites — use len(measured_compartments) >= 1 to filter for measurement-anchored rows.")
    score: float | None = Field(default=None, description="Lucene relevance score (only with `search_text`).")
    # Identity / KEGG classification (spec metabolite-identity-surface §C/§C2)
    structure_kind: str | None = Field(default=None, description="'defined' (one molecule), 'generic' (a compound class, e.g. 'amino acid') or 'polymer'. Generic / polymer entries carry a generic formula (R or * groups) and no mass. Values: list_filter_values('structure_kind').")
    kegg_functional_categories: list[str] | None = Field(default=None, description="KEGG br08001 categories this metabolite is listed under. Absent = KEGG did not list it (~90% of metabolites), not 'none apply'. Curated, functional headings (amines sit under Peptides).")
    kegg_brite_classes: list[str] | None = Field(default=None, description="'Tree: Class' from 7 KEGG compound BRITE trees (lipids, phytochemicals, glycosides, pesticides, toxins, endocrine disruptors, bioactive peptides). Absent = KEGG did not list it (~80% of metabolites).")
    stereo_relatives: list[MetaboliteStereoRelative] | None = Field(default=None, description="Other stereo forms of this metabolite (1 hop), e.g. Cysteine -> L-Cysteine, D-Cysteine. Counts never combine across stereo forms: a 0 here can be non-zero on a relative. Absent when none.")

    # verbose
    inchikey: str | None = Field(default=None, description="InChIKey structural fingerprint (e.g. 'WQZGKKKJIJFFOK-GASJEMHNSA-N'). Verbose only.")
    smiles: str | None = Field(default=None, description="SMILES structural string (e.g. 'OC[C@H]1OC(O)[C@H](O)[C@@H](O)[C@@H]1O'). Verbose only.")
    mnxm_id: str | None = Field(default=None, description="MetaNetX canonical ID (e.g. 'MNXM1364061'). Verbose only — populated on 100% of metabolites.")
    hmdb_id: str | None = Field(default=None, description="HMDB ID (e.g. 'HMDB0304632'). Verbose only — populated on 47%.")
    pathway_names: list[str] | None = Field(default=None, description="Pathway names aligned with pathway_ids (verbose only).")


class MetTopOrganism(BaseModel):
    organism_name: str = Field(description="Organism name (e.g. 'Ruegeria pomeroyi DSS-3').")
    count: int = Field(description="Number of matched metabolites this organism reaches.")


class MetTopPathway(BaseModel):
    metabolite_pathway_id: str = Field(description="KEGG pathway ID (e.g. 'kegg.pathway:ko01100'). Metabolite-pathway rollup (distinct from KO-pathway annotations on `genes_by_ontology`).")
    metabolite_pathway_name: str = Field(description="Pathway name (e.g. 'Metabolic pathways'). Metabolite-pathway rollup (distinct from KO-pathway annotations on `genes_by_ontology`).")
    count: int = Field(description="Number of matched metabolites in this pathway.")


class MetEvidenceSourceBreakdown(BaseModel):
    evidence_source: str = Field(description="Evidence path (e.g. 'metabolism', 'transport').")
    count: int = Field(description="Number of matched metabolites with this evidence source. Sums to > total_matching when metabolites carry multiple sources.")


class MetXrefCoverage(BaseModel):
    with_chebi: int = Field(description="Matched metabolites with chebi_id.")
    with_hmdb: int = Field(description="Matched metabolites with hmdb_id.")
    with_mnxm: int = Field(description="Matched metabolites with mnxm_id (typically full coverage).")


class MetMassStats(BaseModel):
    mass_min: float | None = Field(default=None, description="Minimum monoisotopic mass (Da) across matched metabolites. Null when no matched metabolite has a mass.")
    mass_median: float | None = Field(default=None, description="Median monoisotopic mass (Da).")
    mass_max: float | None = Field(default=None, description="Maximum monoisotopic mass (Da).")


class MetNotFound(BaseModel):
    metabolite_ids: list[str] = Field(default_factory=list, description="Input metabolite_ids that don't exist in the KG (e.g. ['kegg.compound:C99999']).")
    organism_names: list[str] = Field(default_factory=list, description="Input organism_names with no matching OrganismTaxon (e.g. ['Bogus organism']).")
    pathway_ids: list[str] = Field(default_factory=list, description="Input pathway_ids with no matching KeggTerm (e.g. ['kegg.pathway:bogus']).")
    elements: list[str] = Field(default_factory=list, description="Input `elements` entries that are neither a recognized element symbol nor a recognized full name (e.g. ['Xx']) — dropped from the filter; see `warnings` for the supported list. A correctly-cased symbol, a case-insensitive symbol ('n'), or a recognized full name ('Nitrogen') is normalized silently and never appears here.")


class MetPaperCountBucket(BaseModel):
    paper_count: int = Field(description="Number of distinct papers measuring a metabolite (e.g. 0, 1, 2).")
    count: int = Field(description="Number of metabolites in the matched set with this paper_count value.")


class MetCompartmentBucket(BaseModel):
    compartment: str = Field(description="Wet-lab compartment (e.g. 'whole_cell', 'extracellular').")
    count: int = Field(description="Number of matched measured metabolites observed in this compartment.")


class MetMeasurementCoverage(BaseModel):
    by_paper_count: list[MetPaperCountBucket] = Field(default_factory=list, description="Frequency distribution of measured_paper_count across the matched metabolite set.")
    by_compartment: list[MetCompartmentBucket] = Field(default_factory=list, description="Frequency distribution of measured_compartments values across the matched set. Sums to >= count of measured metabolites because the same metabolite can be measured in multiple compartments.")


class MetStructureKindBucket(BaseModel):
    structure_kind: str = Field(description="Structure kind ('defined', 'generic' or 'polymer').")
    count: int = Field(description="Matched metabolites with this structure kind.")


class MetKeggFunctionalCategoryBucket(BaseModel):
    kegg_functional_category: str = Field(description="KEGG br08001 category (e.g. 'Peptides'), or the trailing 'not classified' label: matched metabolites KEGG did not list. That label is not a filter value.")
    count: int = Field(description="Matched metabolites in this category. A metabolite in two categories counts in both.")


class MetKeggBriteClassBucket(BaseModel):
    kegg_brite_class: str = Field(description="'Tree: Class' (e.g. 'Lipids: Fatty acyls'), or the trailing 'not classified' label: matched metabolites KEGG did not list. That label is not a filter value.")
    count: int = Field(description="Matched metabolites in this class. A metabolite in two classes counts in both.")


class ListMetabolitesResponse(BaseModel):
    total_entries: int = Field(description="Total Metabolite nodes in KG (unfiltered).")
    total_matching: int = Field(description="Metabolites matching filters.")
    top_organisms: list[MetTopOrganism] = Field(default_factory=list, description="Top 10 organisms by metabolite count (within matched set), sorted desc. With evidence_sources, an organism counts only by those routes.")
    top_metabolite_pathways: list[MetTopPathway] = Field(default_factory=list, description="Top 10 pathways by metabolite count (within matched set), sorted desc. Metabolite-pathway rollup (distinct from KO-pathway annotations on `genes_by_ontology`).")
    by_evidence_source: list[MetEvidenceSourceBreakdown] = Field(default_factory=list, description="Frequency of evidence_sources values across matched set. Bounded by the {metabolism, transport, metabolomics, go_transport} domain.")
    xref_coverage: MetXrefCoverage = Field(description="Cross-ref ID coverage within matched set.")
    mass_stats: MetMassStats = Field(description="Mass distribution within matched set.")
    by_measurement_coverage: MetMeasurementCoverage = Field(default_factory=MetMeasurementCoverage, description="Metabolomics measurement coverage rollup across matched metabolites. Two sub-rollups: by_paper_count (frequency by measured_paper_count value) + by_compartment (frequency by measured_compartments value).")
    by_structure_kind: list[MetStructureKindBucket] = Field(default_factory=list, description="Matched metabolites per structure_kind ('defined' / 'generic' / 'polymer'), sorted desc.")
    by_kegg_functional_category: list[MetKeggFunctionalCategoryBucket] = Field(default_factory=list, description="Matched metabolites per KEGG br08001 category, sorted desc, always ending with 'not classified' (KEGG did not list them; not a filter value). Unlisted is not 'in none of these'.")
    by_kegg_brite_class: list[MetKeggBriteClassBucket] = Field(default_factory=list, description="Matched metabolites per 'Tree: Class' from 7 KEGG compound BRITE trees, sorted desc, always ending with 'not classified' (KEGG did not list them; not a filter value).")
    score_max: float | None = Field(default=None, description="Max Lucene score (only with `search_text`).")
    score_median: float | None = Field(default=None, description="Median Lucene score (only with `search_text`).")
    returned: int = Field(description="Metabolites in this response.")
    offset: int = Field(default=0, description="Offset into full result set.")
    truncated: bool = Field(description="True if total_matching > returned.")
    not_found: MetNotFound = Field(default_factory=MetNotFound, description="Per-filter buckets for unknown input IDs.")
    resolved_aliases: dict[str, list[str]] = Field(default_factory=dict, description="Metabolite inputs resolved to a different canonical ID (bare, xref, secondary or retired ids), `{input: [canonical]}`, across `metabolite_ids` and `exclude_metabolite_ids`. Inputs already canonical are not listed.")
    warnings: list[str] = Field(default_factory=list, description="Diagnostics: a removed compound (names the id now holding its measurements), a chemical role rather than a metabolite, an id-shaped NAME (use `search_text`), an unknown vocabulary value, or an unrecognized `elements` entry.")
    no_formula_excluded: int | None = Field(default=None, description="Metabolites passing every other filter but dropped by `elements` because they have no formula (generic classes like 'amino acid' never match an element filter). Null when no `elements` filter.")
    results: list[MetaboliteResult] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# genes_by_metabolite response models (module-level for direct importability)
#
# Naming convention: tool-anchored `Gbm*` prefix because the envelope mixes
# entity types (metabolite-anchored `by_metabolite`, reaction-anchored
# `top_reactions`, TCDB-anchored `top_tcdb_families`, gene-anchored `top_genes`).
# The shared row class `GeneReactionMetaboliteTriplet` keeps its descriptive
# name — it is reused by `metabolites_by_gene` (Tool 3) and naming it after
# either tool would suggest false ownership.
# ---------------------------------------------------------------------------

class GeneReactionMetaboliteTriplet(SparseRow):
    """Shared row class for genes_by_metabolite and metabolites_by_gene.

    Compact mode carries evidence_source plus the per-arm fields (a
    transport row adds tcdb_route, tcdb_calls, tcdb_identity,
    tcdb_direction, attached_tcdb_id). Verbose mode adds 9 more. All
    per-arm-specific fields are Optional and explicitly `None` on rows
    from the other arm — every row carries identical keys. Direct transport
    rows read only `tcdb_gate='direct'` edges onto TCDB systems, one row
    per (gene, system, metabolite), so row sets agree with the KG's
    precomputed transport counts. Family rows (opt-in walk) are a recall
    expansion and sort after direct rows.

    Reaction edges are undirected AND carry no reversibility flag —
    interpret all reaction-arm rows as 'involved in', never 'produces' /
    'consumes' / 'reversible'. KEGG-anchored reactions lack both direction
    and `is_reversible`. See `docs://guide/conventions`.
    """
    locus_tag: str = Field(
        description="Gene locus tag (e.g. 'PMM0974' for MED4 urtE).")
    gene_name: str | None = Field(
        default=None,
        description="Curated gene name (e.g. 'urtE'); often null.")
    product: str | None = Field(
        default=None,
        description="Annotated gene product description (high-signal short "
        "label, e.g. 'ABC-type urea transporter, ATPase component UrtE').")

    evidence_source: Literal["metabolism", "transport", "go_transport"] = Field(
        description="Path to the metabolite: 'metabolism' = `Gene → "
        "Reaction → Metabolite`; 'transport' = `Gene → TCDB node → "
        "Metabolite` (see `tcdb_route`); 'go_transport' = `Gene → GO term → "
        "target`. Metabolomics has no gene anchor here.")
    tcdb_route: Literal["direct", "family"] | None = Field(
        default=None,
        description="Transport rows only. 'direct' = the gene's "
        "tcdb_gate='direct' edge onto a TCDB system curated with the "
        "metabolite. 'family' = opt-in walk (include_tcdb_family_substrates) "
        "from a family / subfamily call down to its systems.")
    tcdb_calls: list[str] | None = Field(
        default=None,
        description="Transport rows only. Call kinds on the gene's gated "
        "TCDB edges along the row node's lineage, in precedence order (e.g. "
        "['diamond_best_hit', 'eggnog']). The two diamond kinds are one "
        "source; only eggnog + diamond is independent agreement.")
    tcdb_identity: float | None = Field(
        default=None,
        description="Transport rows only. Percent identity of the row's "
        "representative TCDB edge (best hit > tier > eggnog); on family "
        "rows the gene's edge to the attached node. Null when that edge is "
        "eggnog. Rank within a route by it.")
    tcdb_direction: Literal["uptake", "export", "unknown"] | None = Field(
        default=None,
        description="Transport rows only. TCDB-stated `direction` of the "
        "row's node (the system; on family rows the attached node). "
        "Node-level, not per gene. Set only by ABC uptake numbering or a "
        "system's own name; family rows mostly read 'unknown'.")
    attached_tcdb_id: str | None = Field(
        default=None,
        description="Transport rows only. The TC node the gene's edge points "
        "at (e.g. 'tcdb:3.A.1.9'). Equals `tcdb_family_id` on direct and "
        "family rows.")
    tcdb_substrate_system_count: int | None = Field(
        default=None,
        description="Family rows only (null on direct rows): number of "
        "descendant TCDB systems of the attached node curated with this "
        "metabolite (e.g. 5).")

    # metabolism-arm fields (None on transport rows)
    reaction_id: str | None = Field(
        default=None,
        description="Full prefixed Reaction ID (e.g. 'kegg.reaction:R00253'). "
        "Metabolism rows only — see class-level note on undirected, "
        "non-reversible interpretation.")
    reaction_name: str | None = Field(
        default=None,
        description="Reaction systematic name + KEGG equation (raw KEGG "
        "value, can be lengthy; a small fraction of reactions have empty "
        "`''`). Metabolism rows only — see class-level note on undirected, "
        "non-reversible interpretation.")
    ec_numbers: list[str] | None = Field(
        default=None,
        description="EC classification(s) for this reaction. Empty list on "
        "reactions without an EC annotation. None on TCDB and GO rows.")
    mass_balance: Literal["balanced", "unbalanced"] | None = Field(
        default=None,
        description="Reaction mass-balance status. None on TCDB and GO rows.")

    # transport-arm fields (None on metabolism rows)
    tcdb_family_id: str | None = Field(
        default=None,
        description="Full prefixed TcdbFamily ID (e.g. 'tcdb:3.A.1.4.5'). "
        "Transport rows only.")
    tcdb_family_name: str | None = Field(
        default=None,
        description="TCDB name of `tcdb_family_id`; for a subfamily or "
        "system TCDB left unnamed, the nearest named ancestor's name plus "
        "'— subfamily <id>' / '— system <id>'. Transport rows only.")

    # GO-transport-arm fields (None on metabolism / transport rows)
    go_term_id: str | None = Field(
        default=None,
        description="GO route rows only. The gene's own GO term (e.g. "
        "'go:0015891'). A term definition, not a gene fact: the term "
        "names the target; the gene is annotated to the term.")
    go_term_name: str | None = Field(
        default=None,
        description="Name of `go_term_id` (e.g. 'siderophore transport'). "
        "GO route rows only.")
    go_namespace: Literal["molecular_function", "biological_process"] | None = Field(
        default=None,
        description="GO route rows only. Namespace of the term. BP terms "
        "are broader than MF ones (a process, not a specific activity).")
    go_evidence: str | None = Field(
        default=None,
        description="GO route rows only. Evidence class of the gene→GO "
        "annotation (e.g. 'curated').")
    go_sources: list[str] | None = Field(
        default=None,
        description="GO route rows only. Annotation sources behind the "
        "gene→GO edge (e.g. ['ncbi']).")
    go_term_depth: int | None = Field(
        default=None,
        description="GO route rows only. 0 = the gene's own term names the "
        "target; n = is_a hops up to the naming ancestor (inherited; needs "
        "go_include_ancestors=True).")
    go_axiom_term_id: str | None = Field(
        default=None,
        description="GO route rows only. Term that names the target: the "
        "gene's own term at depth 0, the ancestor when inherited.")
    go_axiom_term_name: str | None = Field(
        default=None,
        description="Name of `go_axiom_term_id`. GO route rows only.")
    target_kind: Literal["metabolite", "chemical_role"] | None = Field(
        default=None,
        description="What `metabolite_id` is: a 'metabolite' or a "
        "'chemical_role' (e.g. siderophore, chebi.role:26672). Roles have "
        "no formula or mass.")

    # always-populated metabolite fields
    metabolite_id: str = Field(
        description="Full prefixed Metabolite ID (e.g. 'kegg.compound:C00086').")
    metabolite_name: str = Field(
        description="Metabolite display name (e.g. 'Urea').")
    metabolite_formula: str | None = Field(
        default=None,
        description="Hill-notation formula; null on a minority of "
        "metabolites (transport-only ChEBI generics).")
    metabolite_mass: float | None = Field(
        default=None,
        description="Monoisotopic mass (Da); null on a minority of metabolites.")
    metabolite_chebi_id: str | None = Field(
        default=None,
        description="ChEBI numeric ID; populated on most metabolites.")
    metabolite_structure_kind: Literal["defined", "generic", "polymer"] | None = Field(
        default=None,
        description="'defined' (one molecule), 'generic' (a compound class, "
        "e.g. 'Peptide', 'Fatty acid') or 'polymer'. Null on chemical-role "
        "targets.")
    via_stereo_form_of: str | None = Field(
        default=None,
        description="genes_by_metabolite with include_stereo_forms=True: "
        "the input id this row's metabolite is a stereo form of (e.g. "
        "'kegg.compound:C00736'). Absent on rows for inputs.")
    stereo_relative_ids: list[str] | None = Field(
        default=None,
        description="metabolites_by_gene: stereo forms of this row's "
        "metabolite with genes in this organism (e.g. "
        "['kegg.compound:C00097']); counts in envelope stereo_relatives. "
        "Absent when none.")

    # verbose-only fields:
    gene_category: str | None = Field(
        default=None,
        description="Curated `Gene.gene_category` value (e.g. 'Transport', "
        "'Amino acid metabolism'). Verbose only.")
    metabolite_inchikey: str | None = Field(
        default=None,
        description="Structural fingerprint. Verbose only.")
    metabolite_smiles: str | None = Field(
        default=None,
        description="Canonical SMILES. Verbose only.")
    metabolite_mnxm_id: str | None = Field(
        default=None,
        description="MetaNetX ID (e.g. 'MNXM731'). Verbose only.")
    metabolite_hmdb_id: str | None = Field(
        default=None,
        description="HMDB ID (e.g. 'HMDB0000122'). Verbose only.")
    reaction_mnxr_id: str | None = Field(
        default=None,
        description="Reaction MetaNetX ID. Verbose, metabolism rows only.")
    reaction_rhea_ids: list[str] | None = Field(
        default=None,
        description="Rhea reaction cross-refs. Verbose, metabolism rows only.")
    tcdb_level_kind: Literal["tc_class", "tc_subclass", "tc_family",
                             "tc_subfamily", "tc_system"] | None = Field(
        default=None,
        description="TCDB hierarchy level of `tcdb_family_id` (ontology "
        "convention): always 'tc_system' on direct rows; 'tc_family' / "
        "'tc_subfamily' on family rows. Verbose, transport rows only.")
    tc_class_id: str | None = Field(
        default=None,
        description="TCDB class ancestor (e.g. 'tcdb:3' for Primary Active "
        "Transporters). Pre-computed pointer. Verbose, transport rows only.")
    go_chebi_ids: list[str] | None = Field(
        default=None,
        description="ChEBI ids carried by the GO term (e.g. "
        "['CHEBI:26672']). Verbose, GO route rows only.")


class StereoRelative(BaseModel):
    """A stereo relative with rows in this organism (genes_by_metabolite /
    metabolites_by_gene). Counts equal the relative's `by_metabolite` entry
    from `genes_by_metabolite(metabolite_ids=[relative], organism=...)`."""
    metabolite_id: str = Field(
        description="Relative's full prefixed ID (e.g. "
        "'kegg.compound:C00097' L-Cysteine). Pass it to "
        "genes_by_metabolite(metabolite_ids=...).")
    name: str = Field(description="Relative's name (e.g. 'L-Cysteine').")
    relation: Literal["specific_form", "unspecified_form"] = Field(
        description="What the relative is to the keyed metabolite: "
        "'specific_form' (L-Cysteine of Cysteine; can be a D-form) or "
        "'unspecified_form' (Cysteine of L-Cysteine). Enantiomers are "
        "never listed here.")
    reaction_count: int = Field(
        description="Distinct reactions with genes in this organism on the "
        "relative (e.g. 13 for L-Cysteine in MED4).")
    transporter_count: int = Field(
        description="Distinct TCDB families with genes in this organism on "
        "the relative (e.g. 3).")
    gene_count: int = Field(
        description="Distinct genes across all arms on the relative in "
        "this organism (e.g. 38). Only relatives with gene_count > 0 are "
        "listed.")


class GbmByMetabolite(SparseRow):
    """Per-metabolite rollup. One entry per matched input metabolite_id.

    Cardinality bounded by the input list — kept as `by_*` (full rollup),
    not `top_*`.
    """
    metabolite_id: str = Field(
        description="Full prefixed Metabolite ID (e.g. 'kegg.compound:C00086').")
    name: str = Field(
        description="Metabolite display name (e.g. 'Urea').")
    formula: str | None = Field(
        default=None,
        description="Hill-notation formula (e.g. 'CH4N2O'); null on "
        "transport-only ChEBI generics.")
    rows: int = Field(
        description="Total rows for this metabolite across all arms in the "
        "filtered slice.")
    gene_count: int = Field(
        description="Distinct genes touching this metabolite via any arm "
        "(deduplicated across metabolism, TCDB and GO transport).")
    reaction_count: int = Field(
        description="Distinct Reactions (metabolism arm). 0 when the "
        "metabolite is reachable only via TCDB / GO transport.")
    transporter_count: int = Field(
        description="Distinct TcdbFamily nodes (transport arm). 0 when the "
        "metabolite is reachable only via metabolism / GO transport.")
    metabolism_rows: int = Field(
        description="Row count for the metabolism arm.")
    tcdb_direct_rows: int = Field(
        default=0,
        description="Transport rows with `tcdb_route='direct'` (a direct "
        "gene edge onto a TCDB system curated with the metabolite).")
    tcdb_family_rows: int = Field(
        default=0,
        description="Transport rows with `tcdb_route='family'` (opt-in "
        "family walk; 0 unless include_tcdb_family_substrates=True). A "
        "recall expansion, not a capability claim.")
    go_transport_rows: int = Field(
        default=0,
        description="GO route (go_transport) rows in the filtered slice. "
        "`rows` = metabolism + TCDB direct + TCDB family + this.")
    multi_source_gene_count: int = Field(
        default=0,
        description="Genes reaching this metabolite through >=2 evidence "
        "sources (see by_evidence_source_combination). Correlated routes "
        "(shared homology): raises confidence, does not prove.")
    stereo_relative_ids: list[str] | None = Field(
        default=None,
        description="Stereo forms of this metabolite that have rows in this "
        "organism (e.g. ['kegg.compound:C00097']); counts are in the "
        "envelope `stereo_relatives`. Absent when none.")
    via_stereo_form_of: str | None = Field(
        default=None,
        description="Set when include_stereo_forms=True added this "
        "metabolite: the input id it is a stereo form of (e.g. "
        "'kegg.compound:C00736'). Absent on inputs.")


class GbmByEvidenceSource(BaseModel):
    """Frequency rollup over `evidence_source` values present in the slice.

    ≤3 entries — `metabolism`, `transport` and/or `go_transport`. (Metabolomics has no gene
    anchor and never produces rows here.)
    """
    evidence_source: Literal["metabolism", "transport", "go_transport"] = Field(
        description="Path through which the gene reaches the metabolite.")
    count: int = Field(
        description="Row count for this evidence_source in the filtered slice.")


class GbmByTcdbRoute(BaseModel):
    """Frequency rollup over `tcdb_route` for transport rows only.

    ≤2 entries — `direct` then `family` (family only when
    include_tcdb_family_substrates=True). Metabolism / GO rows excluded.
    """
    tcdb_route: Literal["direct", "family"] = Field(
        description="'direct' = gene's direct edge onto a TCDB system; "
        "'family' = opt-in walk from a family / subfamily call.")
    count: int = Field(
        description="Transport-row count for this tcdb_route in the "
        "filtered slice.")


class GbmTopReaction(BaseModel):
    """Top-N (truncated to 10) reactions by gene count in the filtered slice."""
    reaction_id: str = Field(
        description="Full prefixed Reaction ID (e.g. 'kegg.reaction:R00253').")
    name: str = Field(
        description="Reaction systematic name + KEGG equation (raw KEGG; "
        "may be empty `''` on a small fraction of reactions).")
    ec_numbers: list[str] = Field(
        description="EC classification(s) for this reaction; empty list "
        "on reactions without an EC annotation.")
    gene_count: int = Field(
        description="Distinct genes catalyzing this reaction in the filtered "
        "slice.")
    metabolite_count: int = Field(
        description="Distinct input metabolites this reaction connects to "
        "(useful when batch-querying multiple metabolite_ids).")


class GbmTopTcdbFamily(BaseModel):
    """Top-N (truncated to 10) TCDB families by gene count in transport rows."""
    tcdb_family_id: str = Field(
        description="Full prefixed TcdbFamily ID (e.g. 'tcdb:3.A.1.4.5').")
    tcdb_family_name: str = Field(
        description="TCDB name; for a subfamily or system TCDB left unnamed, "
        "the nearest named ancestor's name plus '— subfamily <id>' / "
        "'— system <id>'.")
    level_kind: str = Field(
        description="One of tc_family / tc_subfamily / tc_system (ontology "
        "convention): tc_system on direct rows, tc_family / tc_subfamily "
        "on family-walk rows.")
    tcdb_route: Literal["direct", "family"] = Field(
        description="Route of this node's rows: 'direct' (a system the "
        "genes point at directly) or 'family' (opt-in family walk start).")
    direction: Literal["uptake", "export", "unknown"] | None = Field(
        default=None,
        description="TCDB-stated `direction` of the node (node-level, not "
        "per gene).")
    gene_count: int = Field(
        description="Distinct genes with rows through this TCDB node in "
        "the filtered transport-row slice.")
    metabolite_count: int = Field(
        description="Distinct input metabolites this family transports.")


class GbmTopGeneCategory(BaseModel):
    """Top-N (truncated to 10) `Gene.gene_category` values by gene count."""
    category: str = Field(
        description="One of the curated Gene.gene_category values (use "
        "`list_filter_values(filter_type=\"gene_category\")` for valid set).")
    gene_count: int = Field(
        description="Distinct genes in this category contributing rows in "
        "the filtered slice.")


class GbmTopGene(BaseModel):
    """Top-N (truncated to 10) genes ranked by total reaction + transporter
    breadth in the filtered slice. The gene-level rollup useful for picking
    candidate genes to drill into via `differential_expression_by_gene` /
    `gene_overview`.
    """
    locus_tag: str = Field(
        description="Gene locus tag (e.g. 'PMM0974').")
    gene_name: str | None = Field(
        default=None,
        description="Curated gene name (e.g. 'urtE'); often null.")
    reaction_count: int = Field(
        description="Distinct reactions this gene catalyzes in the filtered "
        "metabolism-arm slice.")
    transporter_count: int = Field(
        description="Distinct TCDB families this gene is annotated to in the "
        "filtered transport-arm slice.")
    metabolite_count: int = Field(
        description="Distinct input metabolites this gene reaches via any "
        "arm.")
    metabolism_rows: int = Field(
        description="Metabolism-arm row count for this gene.")
    tcdb_direct_rows: int = Field(
        default=0,
        description="Transport rows with `tcdb_route='direct'` (a direct "
        "gene edge onto a TCDB system curated with the metabolite).")
    tcdb_family_rows: int = Field(
        default=0,
        description="Transport rows with `tcdb_route='family'` (opt-in "
        "family walk; 0 unless include_tcdb_family_substrates=True). A "
        "recall expansion, not a capability claim.")
    go_transport_rows: int = Field(
        default=0,
        description="GO route (go_transport) rows in the filtered slice. "
        "`rows` = metabolism + TCDB direct + TCDB family + this.")
    multi_source_metabolite_count: int = Field(
        default=0,
        description="Metabolites this gene reaches through >=2 evidence "
        "sources (see by_evidence_source_combination). Correlated routes "
        "(shared homology): raises confidence, does not prove.")
    tcdb_assignment_count: int | None = Field(
        default=None,
        description="KG precompute `Gene.tcdb_assignment_count`: distinct "
        "gated TCDB targets of the gene, minus any that is an ancestor of "
        "another. 0 = no gated TCDB call.")


class RowsByGoTermDepth(BaseModel):
    """Row count per `go_term_depth` over GO route rows (present only when
    the go_transport arm is active)."""
    go_term_depth: int = Field(
        description="0 = the gene's own GO term names the target; n = is_a "
        "hops to the naming ancestor (inherited; go_include_ancestors=True).")
    count: int = Field(
        description="GO route rows at this depth in the filtered slice.")


class EvidenceSourceCombination(BaseModel):
    """Route-agreement rollup entry: (gene, metabolite_id) pairs grouped by
    the set of evidence sources that reach them. Shared by
    genes_by_metabolite and metabolites_by_gene.
    """
    evidence_sources: list[Literal["metabolism", "transport", "go_transport"]] = Field(
        description="Sorted set of arms with >=1 row for the pair (e.g. "
        "['go_transport', 'transport']). Transport counts once whatever "
        "its tcdb_route; family rows join only when "
        "include_tcdb_family_substrates=True.")
    pair_count: int = Field(
        description="Distinct (gene, metabolite_id) pairs reached by exactly "
        "this set of sources in the filtered slice (e.g. 5).")


class TcdbFamilySubstratesNotShown(BaseModel):
    """What include_tcdb_family_substrates=True would add (shared by
    genes_by_metabolite and metabolites_by_gene), after the walk start
    rules, the breadth cap and the dedupe against direct rows."""
    genes: int = Field(
        default=0,
        description="Distinct genes the family walk would add (e.g. 4 for "
        "orthophosphate in MED4: phnC, phnD, phnE, PMM0717).")
    metabolites: int = Field(
        default=0,
        description="Distinct metabolites the family walk would add.")
    rows: int = Field(
        default=0,
        description="Family rows (gene x attached node x metabolite) the "
        "walk would add.")


class TcdbFamilySubstrateSkipped(BaseModel):
    """A family-walk start removed by the breadth cap: the gene's TCDB call
    is superfamily-level and its substrate is unknown."""
    locus_tag: str = Field(
        description="Gene locus tag (e.g. 'PMM0234').")
    tcdb_id: str = Field(
        description="The capped start node (e.g. 'tcdb:3.A.1', the ABC "
        "superfamily). Inspect its range via ontology_term_details.")
    tcdb_substrate_count: int = Field(
        description="Substrates curated under the node (e.g. 547); above "
        "the 200-substrate walk cap.")


class GbmNotFound(BaseModel):
    """Diagnostics for inputs that did not resolve to any KG node.

    See also `not_matched` (top-level field on the response): metabolite_ids
    that DO resolve to a Metabolite node but produce zero rows in the
    requested organism slice — different concept.
    """
    metabolite_ids: list[str] = Field(
        default_factory=list,
        description="Input metabolite_ids that don't exist as a Metabolite "
        "node (e.g. typo, wrong prefix, ChEBI ID not in our KG).")
    organism: str | None = Field(
        default=None,
        description="Set to the input string when the organism name match resolves "
        "to zero organisms (typo, unsupported strain). None on success — "
        "including a valid organism with zero matching rows (see "
        "`not_matched` for that case).")
    metabolite_pathway_ids: list[str] = Field(
        default_factory=list,
        description="Input metabolite_pathway_ids that don't exist as a "
        "KeggTerm node.")


class GenesByMetaboliteResponse(BaseModel):
    """Top-level response envelope for genes_by_metabolite."""
    total_matching: int = Field(
        description="Total row count after all filters, across all arms.")
    returned: int = Field(
        description="Number of rows in `results` (≤ `limit`).")
    offset: int = Field(
        description="Echo of the requested offset.")
    truncated: bool = Field(
        description="True when `offset + limit < total_matching`.")
    warnings: list[str] = Field(
        default_factory=list,
        description="Diagnostics: stereo relatives with rows (first); genes "
        "reachable only via a family call (pass "
        "include_tcdb_family_substrates=True); removed / chemical-role "
        "ids; unknown gene_categories.")
    stereo_relatives: dict[str, list[StereoRelative]] = Field(
        default_factory=dict,
        description="Input id -> its stereo forms with rows in this organism "
        "under the same filters, e.g. {'kegg.compound:C00736': [L-Cysteine "
        "entry]}. Counts never combine across forms. Empty with "
        "include_stereo_forms=True.")
    stereo_forms_added: dict[str, list[str]] = Field(
        default_factory=dict,
        description="include_stereo_forms=True: input id -> stereo forms "
        "added to the query (e.g. {'kegg.compound:C00736': "
        "['kegg.compound:C00097']}). Added ids with no rows are not in "
        "not_matched.")
    resolved_aliases: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Metabolite inputs resolved to a different canonical ID (bare, xref, secondary or retired ids), `{input: [canonical]}`, across `metabolite_ids` and `exclude_metabolite_ids`. Inputs already canonical are not listed.")
    not_found: GbmNotFound = Field(
        default_factory=GbmNotFound,
        description="Inputs that did not resolve to a KG node — see model.")
    not_matched: list[str] = Field(
        default_factory=list,
        description="Input metabolite_ids that exist as Metabolite nodes "
        "but produced zero rows in this organism slice (under the active "
        "filters). Distinct from `not_found.metabolite_ids` (those don't "
        "exist at all).")
    by_metabolite: list[GbmByMetabolite] = Field(
        default_factory=list,
        description="Per-metabolite rollup. One entry per input metabolite_id "
        "that produced ≥1 row.")
    by_evidence_source: list[GbmByEvidenceSource] = Field(
        default_factory=list,
        description="Frequency over `evidence_source` values present in "
        "the slice (≤3 entries).")
    by_evidence_source_combination: list[EvidenceSourceCombination] = Field(
        default_factory=list,
        description="Gene x metabolite pairs per set of routes naming "
        "them, pair_count desc. Routes share homology, so agreement raises "
        "confidence but does not prove. [] on empty.")
    by_tcdb_route: list[GbmByTcdbRoute] = Field(
        default_factory=list,
        description="Frequency over `tcdb_route` across transport rows "
        "only, direct then family (≤2 entries; family only with "
        "include_tcdb_family_substrates=True).")
    tcdb_family_substrates_not_shown: TcdbFamilySubstratesNotShown | None = Field(
        default=None,
        description="Walk off: what include_tcdb_family_substrates=True "
        "would add ({genes, metabolites, rows}; zeros = nothing). Null "
        "when the walk is on (those rows are in results). Read it before "
        "concluding 'no transporter'.")
    tcdb_family_substrates_skipped: list[TcdbFamilySubstrateSkipped] = Field(
        default_factory=list,
        description="Genes whose family-walk start (e.g. ABC 3.A.1) was "
        "removed by the 200-substrate breadth cap and carries a queried "
        "metabolite. ABC genes recur for most compounds: read as 'substrate "
        "unknown', not as candidates for this one.")
    rows_by_go_term_depth: list[RowsByGoTermDepth] | None = Field(
        default=None,
        description="GO route rows per `go_term_depth`, sorted by depth "
        "asc. Null unless the go_transport arm is active; depth > 0 "
        "rows need go_include_ancestors=True.")
    top_reactions: list[GbmTopReaction] = Field(
        default_factory=list,
        description="Top 10 reactions by gene_count in the metabolism arm. "
        "summary=True returns the full ranked list.")
    top_reactions_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 — `summary=True` returns the full list.")
    top_tcdb_families: list[GbmTopTcdbFamily] = Field(
        default_factory=list,
        description="Top 10 TCDB families by gene_count in the transport arm. "
        "summary=True returns the full ranked list.")
    top_tcdb_families_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 — `summary=True` returns the full list.")
    top_gene_categories: list[GbmTopGeneCategory] = Field(
        default_factory=list,
        description="Top 10 gene categories by gene_count across all arms.")
    top_genes: list[GbmTopGene] = Field(
        default_factory=list,
        description="Top 10 genes by reaction_count + transporter_count; "
        "GO-only genes rank last (their GO rows are counted in "
        "go_transport_rows). summary=True returns the full ranked list.")
    top_genes_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 — `summary=True` returns the full list.")
    gene_count_total: int = Field(
        description="Distinct genes in the filtered slice (across all arms).")
    reaction_count_total: int = Field(
        description="Distinct reactions in the filtered metabolism arm.")
    transporter_count_total: int = Field(
        description="Distinct TcdbFamily nodes in the filtered transport arm.")
    metabolite_count_total: int = Field(
        description="Distinct metabolite_ids that produced ≥1 row.")
    results: list[GeneReactionMetaboliteTriplet] = Field(
        default_factory=list,
        description="Detail rows after global sort + slice. Empty when "
        "`summary=True`.")


# ---------------------------------------------------------------------------
# metabolites_by_gene response models (module-level for direct importability)
#
# Naming convention: tool-anchored `Mbg*` prefix because the envelope mixes
# entity types (gene-anchored `by_gene`, element-anchored `by_element`,
# metabolite-anchored `top_metabolites`, pathway-anchored `top_metabolite_pathways`).
# `GeneReactionMetaboliteTriplet` is REUSED VERBATIM from
# `genes_by_metabolite` (defined above at module level) — the per-row payload
# is identical regardless of which side anchored the query.
# ---------------------------------------------------------------------------

class MbgByGene(BaseModel):
    """Per-gene rollup. One entry per input locus_tag that produced ≥1 row.

    Cardinality bounded by the input list — kept as `by_*` (full rollup),
    not `top_*`. The gene-anchored mirror of GBM's `by_metabolite`.
    """
    locus_tag: str = Field(
        description="Gene locus tag (e.g. 'PMM0963').")
    gene_name: str | None = Field(
        default=None,
        description="Curated gene name (e.g. 'ureC'); often null.")
    product: str | None = Field(
        default=None,
        description="Annotated product description (e.g. 'urease alpha "
        "subunit'). Often null.")
    rows: int = Field(
        description="Total rows for this gene across all arms in the "
        "filtered slice.")
    metabolite_count: int = Field(
        description="Distinct metabolites this gene reaches via any arm "
        "(deduplicated across metabolism, TCDB and GO transport).")
    reaction_count: int = Field(
        description="Distinct Reactions this gene catalyzes (metabolism "
        "arm). 0 when the gene is reachable only via TCDB / GO transport.")
    transporter_count: int = Field(
        description="Distinct TcdbFamily nodes this gene is annotated to "
        "(transport arm). 0 when the gene is reachable only via "
        "metabolism / GO transport.")
    metabolism_rows: int = Field(
        description="Row count for the metabolism arm.")
    tcdb_direct_rows: int = Field(
        default=0,
        description="Transport rows with `tcdb_route='direct'` (a direct "
        "gene edge onto a TCDB system curated with the metabolite).")
    tcdb_family_rows: int = Field(
        default=0,
        description="Transport rows with `tcdb_route='family'` (opt-in "
        "family walk; 0 unless include_tcdb_family_substrates=True). A "
        "recall expansion, not a capability claim.")
    go_transport_rows: int = Field(
        default=0,
        description="GO route (go_transport) rows in the filtered slice. "
        "`rows` = metabolism + TCDB direct + TCDB family + this.")
    multi_source_metabolite_count: int = Field(
        default=0,
        description="Metabolites this gene reaches through >=2 evidence "
        "sources (see by_evidence_source_combination). Correlated routes "
        "(shared homology): raises confidence, does not prove.")
    tcdb_assignment_count: int | None = Field(
        default=None,
        description="KG precompute `Gene.tcdb_assignment_count`: distinct "
        "gated TCDB targets of the gene, minus any that is an ancestor of "
        "another. 0 = no gated TCDB call.")


class MbgByEvidenceSource(BaseModel):
    """Frequency rollup over `evidence_source` values present in the slice.

    ≤3 entries — `metabolism`, `transport` and/or `go_transport`. Identical shape to GBM's
    `GbmByEvidenceSource`. (Metabolomics has no gene anchor and never
    produces rows here.)
    """
    evidence_source: Literal["metabolism", "transport", "go_transport"] = Field(
        description="Path through which the gene reaches the metabolite. "
        "'metabolism' = `Gene → Reaction → Metabolite`. 'transport' = "
        "`Gene → TCDB system → Metabolite` (see `tcdb_route`).")
    count: int = Field(
        description="Row count for this evidence_source in the filtered "
        "slice.")


class MbgByTcdbRoute(BaseModel):
    """Frequency rollup over `tcdb_route` for transport rows only.

    ≤2 entries — `direct` then `family`. Identical shape to GBM's
    `GbmByTcdbRoute`. Metabolism / GO rows excluded.
    """
    tcdb_route: Literal["direct", "family"] = Field(
        description="'direct' = gene's direct edge onto a TCDB system; "
        "'family' = opt-in walk from a family / subfamily call.")
    count: int = Field(
        description="Transport-row count for this tcdb_route in the "
        "filtered slice.")


class MbgByElement(BaseModel):
    """Element-presence rollup across the metabolites the gene set
    touches. Periodic-table-bounded (~30 elements max in KG); kept as
    `by_*` (full rollup, not top-N).

    Answers the C/N/P/S/metal-presence signature question. Anchored on
    `Metabolite.elements` (Hill-parsed presence list).

    Presence-only — count of distinct compounds containing each element
    at all. NOT stoichiometric (no atom counts per compound; stoichiometry
    lives in `metabolite.formula`). NOT mass-balanced (KG carries no
    substrate-vs-product role on `Reaction_has_metabolite`).
    """
    element: str = Field(
        description="Element symbol (Hill notation, e.g. 'C', 'N', 'P', "
        "'S', 'Fe').")
    metabolite_count: int = Field(
        description="Distinct metabolites in the filtered slice that "
        "contain this element. Metabolites without a formula do not "
        "contribute. Presence-only count — see class docstring for "
        "'not stoichiometric, not mass-balanced' semantics.")


class MbgTopMetabolite(BaseModel):
    """Top-N (truncated to 10) metabolites by gene reach in the filtered
    slice. The headline answer to 'what metabolites do my gene set hit
    most.' The gene-anchored mirror of GBM's `top_genes`.

    Drill-down: pass any `metabolite_id` to
    `list_metabolites(metabolite_ids=[...])` for richer per-metabolite
    cross-refs, or
    `list_metabolites(metabolite_ids=[...], organism_names=[partner])`
    for cross-organism presence (cross-feeding primitive).
    """
    metabolite_id: str = Field(
        description="Full prefixed Metabolite ID (e.g. "
        "'kegg.compound:C00086').")
    name: str = Field(
        description="Metabolite display name (e.g. 'Urea').")
    formula: str | None = Field(
        default=None,
        description="Hill-notation formula (e.g. 'CH4N2O'); null on a "
        "minority of metabolites (transport-only ChEBI generics).")
    gene_count: int = Field(
        description="Distinct input genes touching this metabolite via "
        "any arm.")
    reaction_count: int = Field(
        description="Distinct Reactions in the filtered metabolism arm "
        "connecting this metabolite to input genes. 0 when the metabolite "
        "is reachable only via TCDB / GO transport.")
    transporter_count: int = Field(
        description="Distinct TcdbFamily nodes (transport arm). 0 when "
        "reachable only via metabolism / GO transport.")
    metabolism_rows: int = Field(
        description="Metabolism-arm row count for this metabolite.")
    tcdb_direct_rows: int = Field(
        default=0,
        description="Transport rows with `tcdb_route='direct'` (a direct "
        "gene edge onto a TCDB system curated with the metabolite).")
    tcdb_family_rows: int = Field(
        default=0,
        description="Transport rows with `tcdb_route='family'` (opt-in "
        "family walk; 0 unless include_tcdb_family_substrates=True). A "
        "recall expansion, not a capability claim.")
    go_transport_rows: int = Field(
        default=0,
        description="GO route (go_transport) rows in the filtered slice. "
        "`rows` = metabolism + TCDB direct + TCDB family + this.")
    multi_source_gene_count: int = Field(
        default=0,
        description="Input genes reaching this metabolite through >=2 "
        "evidence sources (see by_evidence_source_combination). Correlated "
        "routes (shared homology): raises confidence, does not prove.")


class MbgTopReaction(BaseModel):
    """Top-N (truncated to 10) reactions by gene_count in the metabolism
    arm. Identical shape to GBM's `GbmTopReaction`.

    Drill-down: pass any `ec_numbers` entry to
    `genes_by_ontology(ontology="ec", term_ids=[ec], organism=...)` for
    genes in adjacent reactions, or `pathway_enrichment` for context.
    """
    reaction_id: str = Field(
        description="Full prefixed Reaction ID (e.g. "
        "'kegg.reaction:R00131').")
    name: str = Field(
        description="Reaction systematic name + KEGG equation (raw KEGG; "
        "may be empty `''` on a small fraction of reactions).")
    ec_numbers: list[str] = Field(
        description="EC classification(s) for this reaction; empty list "
        "on reactions without an EC annotation.")
    gene_count: int = Field(
        description="Distinct input genes catalyzing this reaction in "
        "the filtered slice.")
    metabolite_count: int = Field(
        description="Distinct metabolites this reaction connects to in "
        "the filtered slice.")


class MbgTopTcdbFamily(BaseModel):
    """Top-N (truncated to 10) TCDB families by gene_count in transport
    rows. Identical shape to GBM's `GbmTopTcdbFamily`.

    Drill-down: pass any `tcdb_family_id` to
    `genes_by_ontology(ontology="tcdb", term_ids=[id], organism=...)`
    for sibling genes in the same family.
    """
    tcdb_family_id: str = Field(
        description="Full prefixed TcdbFamily ID (e.g. 'tcdb:3.A.1.4.5').")
    tcdb_family_name: str = Field(
        description="TCDB name; for a subfamily or system TCDB left unnamed, "
        "the nearest named ancestor's name plus '— subfamily <id>' / "
        "'— system <id>'.")
    level_kind: str = Field(
        description="One of tc_family / tc_subfamily / tc_system (ontology "
        "convention): tc_system on direct rows, tc_family / tc_subfamily "
        "on family-walk rows.")
    tcdb_route: Literal["direct", "family"] = Field(
        description="Route of this node's rows: 'direct' (a system the "
        "genes point at directly) or 'family' (opt-in family walk start).")
    direction: Literal["uptake", "export", "unknown"] | None = Field(
        default=None,
        description="TCDB-stated `direction` of the node (node-level, not "
        "per gene).")
    gene_count: int = Field(
        description="Distinct input genes with rows through this TCDB "
        "node in the filtered transport-row slice.")
    metabolite_count: int = Field(
        description="Distinct metabolites this family transports in the "
        "filtered slice.")


class MbgTopGeneCategory(BaseModel):
    """Top-N (truncated to 10) `Gene.gene_category` values by gene_count
    over the input gene set. Identical shape to GBM's `GbmTopGeneCategory`.
    """
    category: str = Field(
        description="One of the curated Gene.gene_category values (e.g. "
        "'Amino acid metabolism', 'Transport'). Use "
        "`list_filter_values(filter_type=\"gene_category\")` for the "
        "valid set.")
    gene_count: int = Field(
        description="Distinct input genes in this category contributing "
        "rows in the filtered slice.")


class MbgTopPathway(BaseModel):
    """Top-N (truncated to 10) KEGG pathways the gene set's chemistry
    reaches. Pathway namespace explicitly distinct from gene-KO pathway
    annotations available via `genes_by_ontology(ontology="kegg")`
    (where pathway membership is asserted by the gene's KO assignment,
    not by chemistry reach).

    Source: UNION of `Reaction_in_kegg_pathway` (reaction-side) +
    `Metabolite_in_pathway` (metabolite-side, via reaction-arm
    metabolites OR transport-arm metabolites). Pathways with fewer than
    3 reactions in the KG are dropped to filter out signaling/disease
    pathways with no chemistry breadth. Rank: `gene_count DESC,
    pathway_reaction_count ASC` (more genes hitting + more focused
    pathway).

    Drill-down: pass any `metabolite_pathway_id` to
    `list_metabolites(pathway_ids=[...])` for the full metabolite roster
    of the pathway (not just gene-set hits), or
    `genes_by_ontology(ontology="kegg", term_ids=[id], organism=...)`
    for gene-KO-mediated pathway annotations. For metabolic pathway
    analysis with a hypothesis test, use `pathway_enrichment`.
    """
    metabolite_pathway_id: str = Field(
        description="Full prefixed KEGG pathway ID (e.g. "
        "'kegg.pathway:ko00910'). Metabolite-pathway rollup (distinct "
        "from KO-pathway annotations on `genes_by_ontology`).")
    metabolite_pathway_name: str = Field(
        description="Pathway display name (e.g. 'Nitrogen metabolism'). "
        "Metabolite-pathway rollup (distinct from KO-pathway "
        "annotations on `genes_by_ontology`).")
    gene_count: int = Field(
        description="Distinct input genes with ≥1 chemistry edge into "
        "this pathway (via reaction-side or metabolite-side).")
    pathway_reaction_count: int = Field(
        description="Total reactions in this pathway in the KG. "
        "At-a-glance pathway sizing.")
    pathway_metabolite_count: int = Field(
        description="Total metabolites in this pathway in the KG.")


class MbgNotFound(BaseModel):
    """Diagnostics for inputs that did not resolve to any KG node.

    See also `not_matched` (top-level field on the response): locus_tags
    that DO resolve to a Gene in the requested organism but produce zero
    chemistry rows — different concept.
    """
    locus_tags: list[str] = Field(
        default_factory=list,
        description="Input locus_tags that don't resolve to any Gene in "
        "the requested organism (typo, wrong organism, gene removed in "
        "KG rebuild). E.g. ['PMM9999'].")
    organism: str | None = Field(
        default=None,
        description="Set to the input string when the organism name match "
        "resolves to zero organisms. None on success — including a valid "
        "organism where none of the input locus_tags resolve (see "
        "`locus_tags` above for that case).")
    metabolite_ids: list[str] = Field(
        default_factory=list,
        description="Input metabolite_ids that don't exist as a "
        "Metabolite node (typo, wrong prefix, ChEBI ID not in our KG). "
        "E.g. ['kegg.compound:C99999'].")
    metabolite_pathway_ids: list[str] = Field(
        default_factory=list,
        description="Input metabolite_pathway_ids that don't exist as a "
        "KeggTerm node. E.g. ['kegg.pathway:bogus'].")
    metabolite_elements: list[str] = Field(
        default_factory=list,
        description="Input element symbols that don't appear on any KG "
        "Metabolite (typo, lowercase). E.g. ['Nx'].")


class MetabolitesByGeneResponse(BaseModel):
    """Top-level response envelope for metabolites_by_gene."""
    total_matching: int = Field(
        description="Total row count after all filters, across all arms.")
    returned: int = Field(
        description="Number of rows in `results` (≤ `limit`).")
    offset: int = Field(
        description="Echo of the requested offset.")
    truncated: bool = Field(
        description="True when `offset + limit < total_matching`.")
    warnings: list[str] = Field(
        default_factory=list,
        description="Diagnostics: stereo relatives (first); per gene with "
        "TCDB calls but no direct system, try "
        "include_tcdb_family_substrates=True (or superfamily-only, substrate "
        "unknown); capped starts; removed ids; locus_tag case mismatches.")
    stereo_relatives: dict[str, list[StereoRelative]] = Field(
        default_factory=dict,
        description="Slice metabolite id -> its stereo forms with genes in "
        "this organism (whole organism, not just these genes), e.g. "
        "{'kegg.compound:C00736': [L-Cysteine entry]}. Counts never "
        "combine across forms.")
    resolved_aliases: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Metabolite inputs resolved to a different canonical ID (bare, xref, secondary or retired ids), `{input: [canonical]}`, across `metabolite_ids` and `exclude_metabolite_ids`. Inputs already canonical are not listed.")
    not_found: MbgNotFound = Field(
        default_factory=MbgNotFound,
        description="Inputs that did not resolve to a KG node — see model.")
    not_matched: list[str] = Field(
        default_factory=list,
        description="Input locus_tags that resolve to a Gene in the "
        "requested organism but produced zero chemistry rows (no "
        "reaction, TCDB or GO transport path). Distinct "
        "from `not_found.locus_tags` (those don't resolve at all).")
    by_gene: list[MbgByGene] = Field(
        default_factory=list,
        description="Per-gene rollup. One entry per input locus_tag that "
        "produced ≥1 row.")
    by_evidence_source: list[MbgByEvidenceSource] = Field(
        default_factory=list,
        description="Frequency over `evidence_source` values present in "
        "the slice (≤3 entries).")
    by_evidence_source_combination: list[EvidenceSourceCombination] = Field(
        default_factory=list,
        description="Gene x metabolite pairs per set of routes naming "
        "them, pair_count desc. Routes share homology, so agreement raises "
        "confidence but does not prove. [] on empty.")
    by_tcdb_route: list[MbgByTcdbRoute] = Field(
        default_factory=list,
        description="Frequency over `tcdb_route` across transport rows "
        "only, direct then family (≤2 entries; family only with "
        "include_tcdb_family_substrates=True).")
    tcdb_family_substrates_not_shown: TcdbFamilySubstratesNotShown | None = Field(
        default=None,
        description="Walk off: what include_tcdb_family_substrates=True "
        "would add ({genes, metabolites, rows}; zeros = nothing). Null "
        "when the walk is on (those rows are in results). Read it before "
        "concluding 'no transporter'.")
    tcdb_family_substrates_skipped: list[TcdbFamilySubstrateSkipped] = Field(
        default_factory=list,
        description="Genes whose family-walk start was removed by the "
        "200-substrate breadth cap (superfamily call, substrate unknown), "
        "e.g. ABC 3.A.1. Always computed. With a metabolite filter, only "
        "starts whose systems carry a matching metabolite.")
    rows_by_go_term_depth: list[RowsByGoTermDepth] | None = Field(
        default=None,
        description="GO route rows per `go_term_depth`, sorted by depth "
        "asc. Null unless the go_transport arm is active; depth > 0 "
        "rows need go_include_ancestors=True.")
    by_element: list[MbgByElement] = Field(
        default_factory=list,
        description="Element-presence rollup across the metabolites the "
        "gene set touches. Singleton elements (metabolite_count < 2) are "
        "dropped, then capped to the top 10 by metabolite_count desc on "
        "detail calls; summary=True returns the full rollup. Presence-only "
        "— count of distinct compounds containing each element at all. NOT "
        "stoichiometric (no atom counts per compound; stoichiometry lives "
        "in `metabolite.formula`). NOT mass-balanced (KG carries no "
        "substrate-vs-product role on `Reaction_has_metabolite`).")
    by_element_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 — `summary=True` returns the full list.")
    top_metabolites: list[MbgTopMetabolite] = Field(
        default_factory=list,
        description="Top 10 metabolites by gene reach in the filtered "
        "slice. The headline answer to 'what metabolites do my gene set "
        "hit most.' Drill into any entry via "
        "`list_metabolites(metabolite_ids=[id])`.")
    top_reactions: list[MbgTopReaction] = Field(
        default_factory=list,
        description="Top 10 reactions by gene_count in the metabolism "
        "arm. Drill into any entry via "
        "`genes_by_ontology(ontology=\"ec\", term_ids=[ec], "
        "organism=...)`.")
    top_tcdb_families: list[MbgTopTcdbFamily] = Field(
        default_factory=list,
        description="Top 10 TCDB families by gene_count in the transport "
        "arm. Drill into any entry via "
        "`genes_by_ontology(ontology=\"tcdb\", term_ids=[id], "
        "organism=...)`.")
    top_gene_categories: list[MbgTopGeneCategory] = Field(
        default_factory=list,
        description="Top 10 gene categories by gene_count across all "
        "arms.")
    top_metabolite_pathways: list[MbgTopPathway] = Field(
        default_factory=list,
        description="NEW (vs GBM): top 10 KEGG pathways the gene set's "
        "chemistry reaches, sorted by gene_count desc then "
        "pathway_metabolite_count asc. Metabolite-pathway rollup (distinct "
        "from KO-pathway annotations on `genes_by_ontology(ontology=\"kegg\")`) "
        "— see model docstring for naming disambiguation. Drill into "
        "any entry via `list_metabolites(pathway_ids=[id])`. summary=True "
        "returns the full ranked list.")
    top_metabolite_pathways_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 — `summary=True` returns the full list.")
    no_formula_excluded: int | None = Field(default=None, description="Rows passing every other filter but dropped by `metabolite_elements` because the metabolite has no formula (generic classes like 'amino acid' never match). Null when no element filter.")
    no_formula_excluded_metabolites: int | None = Field(default=None, description="Distinct metabolites behind `no_formula_excluded` (no formula, so never match `metabolite_elements`). Null when no element filter.")
    gene_count_total: int = Field(
        description="Distinct input genes in the filtered slice (across "
        "all arms).")
    reaction_count_total: int = Field(
        description="Distinct reactions in the filtered metabolism arm.")
    transporter_count_total: int = Field(
        description="Distinct TcdbFamily nodes in the filtered transport "
        "arm.")
    metabolite_count_total: int = Field(
        description="Distinct metabolites that produced ≥1 row across "
        "all arms.")
    results: list[GeneReactionMetaboliteTriplet] = Field(
        default_factory=list,
        description="Detail rows after global sort + slice. Empty when "
        "`summary=True`. SHARED row class with `genes_by_metabolite` — "
        "same Pydantic class.")


# ---------------------------------------------------------------------------
# kg_release_info response models (module-level for direct importability)
# ---------------------------------------------------------------------------

class KGAssert(BaseModel):
    """One element of the kg_release_info schema-shape assertion checklist."""
    name: str = Field(
        description=(
            "Stable identifier in `{kind}:{value}` format (e.g. 'node_label:Gene', "
            "'schema_info_prop:gene_count', 'nonzero_count:gene_count'). "
            "The bare `version_compat` assert is the one exception — only one of its kind exists."
        ),
    )
    kind: Literal[
        "schema_info_prop", "node_label", "relationship_type",
        "nonzero_count", "version_compat", "controlled_vocabularies_hash",
    ] = Field(
        description=(
            "Assertion family: schema_info_prop (property present), node_label, "
            "relationship_type, nonzero_count (positive count), version_compat "
            "(PEP 440 vs mcp_min_version), controlled_vocabularies_hash "
            "(pinned hash match; a miss is only 'warn')."
        ),
    )
    passed: bool = Field(description="True if the assertion held against the live KG.")
    expected: str | None = Field(
        default=None,
        description="Value this explorer expects (bucket 6: the pinned 'sha256:…' vocabulary-set hash). Null on older assert kinds.",
    )
    actual: str | None = Field(
        default=None,
        description="Value read from the live KG (bucket 6: Schema_info.controlled_vocabularies_hash; null when the KG predates the vocabulary contract). Null on older assert kinds.",
    )
    detail: str | None = Field(
        default=None,
        description="Human-readable explanation when failed; null when passed.",
    )


class KGIdentity(BaseModel):
    """Schema_info node properties — the KG's self-declared release identity.
    Mostly-null on verdict='unknown'."""
    version: str | None = Field(default=None, description="KG release version (e.g. '0.1.0-alpha.1'); '0.0.0-dev' on dev builds.")
    built_at: str | None = Field(default=None, description="ISO-8601 UTC build timestamp.")
    mcp_min_version: str | None = Field(
        default=None,
        description=(
            "Minimum compatible explorer-MCP version (PEP 440 / semver). The contract surface — "
            "if `verdict='warn'` and the failing assert is `version_compat`, the user must either "
            "upgrade their installed explorer-MCP, or downgrade to a KG release whose "
            "mcp_min_version is satisfied by their explorer."
        ),
    )
    git_sha_short: str | None = Field(default=None, description="Short git SHA of the KG build.")
    git_branch: str | None = Field(default=None, description="Git branch of the KG build.")
    controlled_vocabularies_hash: str | None = Field(
        default=None,
        description=(
            "'sha256:…' digest of the KG's ControlledVocabulary set (values, closedness, signals; "
            "descriptions excluded). Compared against the explorer's pin in the "
            "'controlled_vocabularies_hash' assert. Null on KGs built before the vocabulary contract."
        ),
    )
    deployment_role: str | None = Field(
        default=None,
        description=(
            "KG's self-declared deployment identity, stamped at build time from the "
            "KG_DEPLOYMENT_ROLE env var: 'local-dev' (plain `docker compose up`), "
            "'staging', or 'production' (set by the KG's /release-kg deploy). The KG is "
            "the source of truth here — the explorer no longer infers dev-vs-prod from "
            "the Neo4j host/port. Null on KGs built before this property existed; treat "
            "null as unknown."
        ),
    )
    go_transport_excluded_targets: list[str] | None = Field(
        default=None,
        description="Metabolite ids curated out of the GO transport route (coupling ions, upper-level classes). An empty GO answer for these is curation, not biology. Null on older KGs.",
    )
    tcdb_substrate_excluded_targets: list[str] | None = Field(
        default=None,
        description="Metabolite ids curated out of the TCDB substrate route (coupling ions H+ / Na+, placeholders such as molecule / cation / anion); a superset of go_transport_excluded_targets. An empty TCDB answer for these is curation, not biology: Na+/H+ antiporters carry no metabolite rows. Null on older KGs.",
    )
    kegg_release: str | None = Field(
        default=None,
        description="KEGG release dates per database (pathway, brite, module, ko, ...) the KG was built from, e.g. 'pathway 2026-11-18, module 2026-11-09'. Null on older KGs.",
    )
    gene_count: int | None = Field(default=None, description="Number of Gene nodes in the KG.")
    experiment_count: int | None = Field(default=None, description="Number of Experiment nodes in the KG.")
    paper_count: int | None = Field(default=None, description="Number of Publication nodes in the KG.")
    organism_count: int | None = Field(default=None, description="Number of OrganismTaxon nodes in the KG.")
    expression_edge_count: int | None = Field(default=None, description="Number of Changes_expression_of edges in the KG.")
    release_notes_url: str | None = Field(default=None, description="URL of the KG release notes, when stamped.")
    release_highlights: str | None = Field(
        default=None,
        description=(
            "Preflight 'what can I now ask?' — short markdown bullets of the user-facing "
            "capability/data changes in this KG release. Null on dev builds and legacy KGs "
            "(stamped only on official releases). The `summary` points here when present."
        ),
    )
    breaking_changes: str | None = Field(
        default=None,
        description=(
            "Preflight 'did anything change meaning under me?' — short markdown bullets of "
            "semantics changes that alter results without erroring (redefinitions, repurposed "
            "fields, default-behavior flips; e.g. the annotation_quality 0..3 redefinition). "
            "Null when none / on dev builds. The higher-value field; `summary` flags it when present."
        ),
    )


class KGReleaseInfoResponse(BaseModel):
    """Response for the kg_release_info tool — release identity + compat verdict."""
    verdict: Literal["ok", "warn", "unknown"] = Field(
        description=(
            "'ok' = explorer version satisfies KG.mcp_min_version AND all schema asserts pass. "
            "'warn' = at least one assert failed; tools still work but may emit confusing errors. "
            "'unknown' = check could not be evaluated (Schema_info missing — legacy KG build without release metadata, or wrong DB)."
        )
    )
    explorer_version: str = Field(description="Installed multiomics-explorer version (PEP 440 form, e.g. '0.1.0a1').")
    kg: KGIdentity = Field(description="The KG's self-declared release identity.")
    asserts: list[KGAssert] = Field(description="Every assertion evaluated, pass + fail. Filter `passed=False` for the failure list.")
    summary: str = Field(description="One-line human-readable verdict.")
    warnings: list[str] = Field(default_factory=list, description="Always [] (failed checks are in `asserts` + `verdict`) — the field exists for envelope-shape parity with the other tools.")


class DiscussedPublicationRef(BaseModel):
    """Shared sub-model: one publication that discusses an entity (gene or
    KEGG pathway) in prose. Reused verbatim by the gene_overview and
    search_ontology verbose `discussed_in_publications` lists.

    Recall-biased narrative mention (prose, not DE-table expression). The
    `evidence` quote answers 'why does this paper discuss the entity' inline.
    For a paper's full discussed set, call discussed_by_publication.
    """
    doi: str = Field(description="Discussing publication DOI (e.g. '10.1038/ismej.2016.70').")
    prominence: Literal["central", "peripheral"] = Field(
        description="How prominently the paper discusses the entity: 'central' (a focus) or 'peripheral' (a passing mention).")
    evidence: str = Field(description="Extraction quote from the paper text supporting the mention.")


def register_tools(mcp: FastMCP):
    """Register all KG tools with the MCP server."""
    # Spec 2b.5 D1: outputSchema is client-side only and never reaches the
    # model; the response shape the model reads is the docstring's
    # "Returns" slot + docs://tools/{name}. structuredContent is unaffected.
    _tool = mcp.tool

    def _tool_no_output_schema(*args, **kwargs):
        kwargs.setdefault("output_schema", None)
        return _tool(*args, **kwargs)

    mcp.tool = _tool_no_output_schema  # type: ignore[method-assign]

    # -------------------------------------------------------------------
    # Annotation-trust surface (PR 3a). Shared Field descriptions for
    # sources / evidence / max_tier / min_evidence_score / call_class now
    # live in mcp_server/params.py (SourcesParam and friends, spec 2b.5
    # D3). interpro_type and include_weak_tcdb_hits stay tool-local — each
    # site inlines its own description below.
    # See docs://analysis/annotation_evidence for the full trust model.
    # -------------------------------------------------------------------
    _INTERPRO_TYPES = Literal[
        "FAMILY", "DOMAIN", "HOMOLOGOUS_SUPERFAMILY", "REPEAT",
        "CONSERVED_SITE", "ACTIVE_SITE", "BINDING_SITE", "PTM",
    ]

    class KgSchemaResponse(BaseModel):
        nodes: dict[str, dict] = Field(
            default_factory=dict,
            description="Node labels mapped to their property definitions. "
                        "Each value is {'properties': {'prop_name': 'type_string', ...}}. "
                        "Empty when `section='relationships'`.",
        )
        relationships: dict[str, dict] = Field(
            default_factory=dict,
            description="Relationship types mapped to their definitions. "
                        "Each value is {'source_labels': [...], 'target_labels': [...], "
                        "'properties': {'prop_name': 'type_string', ...}, "
                        "'description': optional caveat text for edge types that carry one}. "
                        "Empty when `section='nodes'`.",
        )
        not_found_labels: list[str] = Field(
            default_factory=list,
            description="Requested `labels` values not present in the KG. "
                        "Empty when `labels` was omitted or every value matched.",
        )
        not_found_relationship_types: list[str] = Field(
            default_factory=list,
            description="Requested `relationship_types` values not present in the KG. "
                        "Empty when `relationship_types` was omitted or every value matched.",
        )
        warnings: list[str] = Field(
            default_factory=list,
            description="Always [] (unknown inputs land in the not_found_* lists) — "
                        "the field exists for envelope-shape parity with the other tools.",
        )

    @mcp.tool(
        tags={"utility", "schema"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def kg_schema(
        ctx: Context,
        labels: Annotated[list[str] | None, Field(
            description="Restrict the node section to these labels (e.g. "
                        "['Gene', 'Experiment']). Omit for every label. Unknown "
                        "values land in `not_found_labels`, not an error.",
        )] = None,
        relationship_types: Annotated[list[str] | None, Field(
            description="Restrict the relationship section to these types "
                        "(e.g. ['Changes_expression_of']). Omit for every type. "
                        "Unknown values land in `not_found_relationship_types`, "
                        "not an error.",
        )] = None,
        section: Annotated[Literal["nodes", "relationships", "both"], Field(
            description="Which half of the schema to return. 'both' (default) "
                        "returns both node and relationship sections; 'nodes' / "
                        "'relationships' returns only that section (the other "
                        "comes back as an empty dict).",
        )] = "both",
    ) -> KgSchemaResponse:
        """Live-KG schema: node labels with property names and types, relationship types with source and target labels.

        Use before writing a `run_cypher` query; for filter values use `list_filter_values`, for the entity model docs://guide/concepts.
        Filters: labels, relationship_types, section.
        Returns: nodes, relationships, not_found_labels, not_found_relationship_types; no row list — scope the call or it dumps the whole graph.
        docs://tools/kg_schema.
        """
        await ctx.info(f"kg_schema section={section}")
        try:
            data = api.kg_schema(
                labels=labels,
                relationship_types=relationship_types,
                section=section,
                conn=_conn(ctx),
            )
            return KgSchemaResponse(**data)
        except Exception as e:
            await ctx.error(f"kg_schema unexpected error: {e}")
            raise ToolError(f"Error in kg_schema: {e}")

    @mcp.tool(
        tags={"utility", "schema", "compatibility"},
        annotations={
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    )
    async def kg_release_info(ctx: Context) -> KGReleaseInfoResponse:
        """KG release identity (Schema_info version, built_at, node counts) plus a compatibility verdict against this explorer build.

        Use as the first call of a session; for the graph shape use `kg_schema`, for live vocabulary values `list_filter_values`.
        Filters: none.
        Returns: verdict, explorer_version, kg (incl. go_transport_excluded_targets / tcdb_substrate_excluded_targets — they explain an empty transport answer), asserts, summary; no row list. `warn` means quoted value lists may be stale, never that calls fail.
        docs://tools/kg_release_info.
        """
        await ctx.info("kg_release_info")
        try:
            report = _kg_compat_report(ctx)
            response = KGReleaseInfoResponse(**report)
            if response.verdict != "ok":
                await ctx.warning(response.summary)
            return response
        except Exception as e:
            await ctx.error(f"kg_release_info unexpected error: {e}")
            raise ToolError(f"Error in kg_release_info: {e}")

    class FilterValueResult(SparseRow):
        value: str = Field(
            description="Filter value (e.g. 'Photosynthesis', 'Transport', 'Unknown')."
        )
        count: int | None = Field(
            default=None,
            description="Number of items with this value. None on trust "
                        "filter types (ControlledVocabulary/pivot rows carry "
                        "no per-value graph count).",
        )
        tree_code: str | None = Field(
            default=None,
            description="BRITE tree code (sparse: only for brite_tree filter, e.g. 'ko01000').",
        )
        source: str | None = Field(
            default=None,
            description="Provenance of this value (sparse: trust filter types "
                        "only): 'vocabulary' (from ControlledVocabulary) or "
                        "'pivot' (KG-side vocab node missing; derived from the "
                        "graph, see envelope warnings).",
        )
        applies_to: list[str] | None = Field(
            default=None,
            description="Edge/node type(s) this value is scoped to (sparse: "
                        "trust filter types only), e.g. ['Gene_has_merops_family'].",
        )
        description: str | None = Field(
            default=None,
            description="Meaning of THIS value (sparse: vocabulary-backed filter "
                        "types only, from ControlledVocabulary.value_descriptions). "
                        "Absent when the KG carries no per-value text (e.g. "
                        "cluster_type, interpro_type). The property-level text "
                        "is on the envelope `description`, never repeated per row.",
        )

    class ListFilterValuesResponse(BaseModel):
        filter_type: str = Field(description="The filter type returned (e.g. 'gene_category').")
        description: str | None = Field(
            default=None,
            description="Vocabulary-level description of the property behind this "
                        "filter (ControlledVocabulary text; cluster_type and the trust "
                        "types — first owner's text when a value spans several edge "
                        "types). Emitted once here, not per row. None elsewhere.",
        )
        total_entries: int = Field(description="Total distinct values for this filter.")
        returned: int = Field(description="Number of results returned.")
        truncated: bool = Field(description="True if total_entries > returned.")
        warnings: list[str] = Field(
            default_factory=list,
            description="E.g. a KG-side ControlledVocabulary-missing notice "
                        "when a trust filter_type fell back to the pivot query.",
        )
        results: list[FilterValueResult] = Field(default_factory=list)

    @mcp.tool(
        tags={"filters", "discovery"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def list_filter_values(
        ctx: Context,
        filter_type: Annotated[
            Literal["gene_category", "brite_tree", "growth_phase",
                    "metric_type", "value_kind", "compartment",
                    "omics_type", "evidence_source",
                    "evidence", "sources", "call_class", "interpro_type",
                    "ncbifam_family_type", "merops_catalytic_type",
                    "merops_family_class", "best_hit_kind", "pfam_support",
                    "tcdb_call", "tcdb_gate", "direction",
                    "trust_axes", "link_kinds",
                    "cluster_type", "treatment_type", "background_factors",
                    "table_scope", "detection_status", "expression_status",
                    "partner_role", "structure_kind",
                    "kegg_functional_category", "kegg_brite_class",
                    "stereo_assignment", "control_timing",
                    "kegg_module_status", "module_type",
                    "data_caveats", "fold_change_provenance",
                    "fold_change_type", "low_signal_basis",
                    "low_signal_reason", "assembly_level",
                    "assembly_status"],
            Field(description=(
                "Vocabulary to enumerate: gene / expression (incl. cluster_type, "
                "low_signal_reason), DerivedMetric, chemistry, experiment "
                "(partner_role, control_timing, data_caveats, fold_change_*, "
                "low_signal_basis), organism assembly_*, KEGG modules, trust."
            )),
        ] = "gene_category",
        ontology: Annotated[OntologyKey | None, Field(
            description="Scope a trust filter_type (e.g. 'trust_axes') to "
                        "one ontology key. Ignored on non-trust filter types.",
        )] = None,
    ) -> ListFilterValuesResponse:
        """Valid values for one closed vocabulary, with counts where the KG pivots them and descriptions where it stores them.

        Use whenever a filter takes a controlled value you would otherwise guess; for organism names use `list_organisms`, for ontology terms `search_ontology`.
        Filters: filter_type, ontology.
        Returns: filter_type, description, total_entries, warnings; one row = (value, count, description, applies_to).
        docs://tools/list_filter_values.
        """
        await ctx.info(f"list_filter_values filter_type={filter_type}")
        try:
            conn = _conn(ctx)
            data = api.list_filter_values(
                filter_type=filter_type, ontology=ontology, conn=conn,
            )
            results = [FilterValueResult(**r) for r in data["results"]]
            response = ListFilterValuesResponse(**{**data, "results": results})
            await ctx.info(f"Returning {response.total_entries} values for {filter_type}")
            return response
        except ValueError as e:
            await ctx.warning(f"list_filter_values error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"list_filter_values unexpected error: {e}")
            raise ToolError(f"Error in list_filter_values: {e}")

    class OrganismResult(SparseRow):
        organism_name: str = Field(description="Display name (e.g. 'Prochlorococcus MED4'). Use for organism filters in other tools.")
        organism_type: str = Field(description="Classification: 'genome_strain', 'treatment', or 'reference_proteome_match'.")
        genus: str | None = Field(default=None, description="Genus (e.g. 'Prochlorococcus', 'Alteromonas').")
        species: str | None = Field(default=None, description="Binomial species name (e.g. 'Prochlorococcus marinus').")
        strain: str | None = Field(default=None, description="Strain identifier (e.g. 'MED4', 'EZ55').")
        clade: str | None = Field(default=None, description="Ecotype clade, Prochlorococcus-specific (e.g. 'HLI', 'LLIV').")
        ncbi_taxon_id: int | None = Field(default=None, description="NCBI Taxonomy ID for cross-referencing external databases.")
        gene_count: int = Field(description="Number of genes in the KG for this organism.")
        publication_count: int = Field(description="Number of publications naming this organism, including as a coculture partner.")
        experiment_count: int = Field(description="Experiments profiling this organism (Experiment.organism_name), including BIOINFORMATIC annotation surveys. Experiments where it is only the coculture partner are counted in partner_experiment_count instead.")
        partner_experiment_count: int = Field(default=0, description="Experiments in which this organism is the coculture partner (either role), not the profiled organism. Disjoint from experiment_count. List them with list_experiments(coculture_partner=organism_name).")
        treatment_types: list[str] = Field(default_factory=list, description="Distinct treatment types across this organism's own experiments (e.g. ['coculture', 'nitrogen', 'light']). Live vocabulary: list_filter_values(filter_type='treatment_type') or list_experiments(summary=True).")
        background_factors: list[str] = Field(default_factory=list, description="Distinct background factors across this organism's own experiments (e.g. ['axenic', 'light', 'diel']). Live vocabulary: list_experiments(summary=True).")
        omics_types: list[str] = Field(default_factory=list, description="Distinct omics types across this organism's own experiments (e.g. ['RNASEQ', 'PROTEOMICS']; 'BIOINFORMATIC' = annotation-only).")
        clustering_analysis_count: int = Field(default=0, description="Number of clustering analyses for this organism.")
        cluster_types: list[str] = Field(default_factory=list, description="Distinct cluster types (e.g. ['condition_comparison', 'diel']).")
        growth_phases: list[str] = Field(default_factory=list, description="Distinct growth phases across this organism's own experiments (e.g. ['exponential', 'nutrient_limited']). Timepoint-level condition, not gene-specific.")
        # verbose-only fields
        family: str | None = Field(default=None, description="Taxonomic family (e.g. 'Prochlorococcaceae').")
        order: str | None = Field(default=None, description="Taxonomic order (e.g. 'Synechococcales').")
        tax_class: str | None = Field(default=None, description="Taxonomic class (e.g. 'Cyanophyceae').")
        phylum: str | None = Field(default=None, description="Taxonomic phylum (e.g. 'Cyanobacteriota').")
        kingdom: str | None = Field(default=None, description="Taxonomic kingdom (e.g. 'Bacillati').")
        superkingdom: str | None = Field(default=None, description="Taxonomic superkingdom (e.g. 'Bacteria').")
        lineage: str | None = Field(default=None, description="Full NCBI taxonomy lineage string.")
        cluster_count: int | None = Field(default=None, description="Total gene clusters across analyses (verbose-only).")
        # DM compact fields
        derived_metric_count: int = Field(default=0, description="Total DerivedMetric annotations on this organism's experiments. 0 when none.")
        derived_metric_value_kinds: list[str] = Field(default_factory=list, description="Subset of {numeric, boolean, categorical} present across this organism's DMs. Use to route to genes_by_{numeric,boolean,categorical}_metric.")
        compartments: list[str] = Field(default_factory=list, description="Wet-lab compartments measured for this organism (e.g. ['whole_cell', 'vesicle']).")
        # Chemistry rollups
        reaction_count: int = Field(default=0, description="Distinct reactions catalyzed by genes in this organism. When > 0, drill in via list_metabolites(organism_names=[organism_name]).")
        catalyzed_metabolite_count: int = Field(default=0, description="Distinct metabolites this organism's genes can catalyze reactions on (Gene → Reaction → Metabolite; catalysis arm only — transport-reach excluded). Does NOT mean measured. When > 0, drill in via list_metabolites(organism_names=[organism_name]).")
        transported_metabolite_count: int = Field(default=0, description="Distinct metabolites this organism's genes transport via their direct TCDB systems (tcdb_gate='direct'; precomputed OrganismTaxon.transported_metabolite_count). Pairs with catalyzed_metabolite_count; 0 when no TCDB calls.")
        go_transport_metabolite_count: int = Field(default=0, description="Distinct metabolites (not roles) this organism's genes reach via direct GO transport terms; same set as list_metabolites go_transport_organism_names. Term-definition count, not a gene fact.")
        # Metabolomics measurement rollup
        measured_metabolite_count: int = Field(default=0, description="Distinct metabolites measured in this organism via any MetaboliteAssay (precomputed OrganismTaxon.measured_metabolite_count). Different from catalyzed_metabolite_count (catalysis-arm chemistry capability). When > 0, drill in via list_metabolite_assays(organism=organism_name).")
        # Annotation-capability rollups (precomputed OrganismTaxon props, coalesced to 0)
        peptidase_gene_count: int = Field(default=0, description="Genes in this organism with a MEROPS 'peptidase' call (merops_classes). Precomputed OrganismTaxon.peptidase_gene_count; 0 when none. Drill in via genes_by_ontology(ontology='merops', call_class='peptidase').")
        nonpeptidase_homolog_gene_count: int = Field(default=0, description="Genes with a MEROPS 'nonpeptidase_homolog' call (a gene can carry both classes). Precomputed OrganismTaxon.nonpeptidase_homolog_gene_count; 0 when none.")
        interpro_gene_count: int = Field(default=0, description="Genes with at least one InterPro entry. Precomputed OrganismTaxon.interpro_gene_count; 0 when none. Coverage count for reading, not selecting.")
        ncbifam_gene_count: int = Field(default=0, description="Genes with at least one NCBIfam family. Precomputed OrganismTaxon.ncbifam_gene_count; 0 when none. Coverage count for reading, not selecting.")
        complete_pathway_module_count: int = Field(default=0, description="KEGG pathway modules with every step covered in this organism (signature modules not counted); 0 without genes. Equals kegg_module_completeness(organism=X, status=['complete'], summary=True).total_matching.")
        # DM verbose-only fields
        derived_metric_gene_count: int | None = Field(default=None, description="Total gene-level DM annotation count (verbose-only).")
        derived_metric_types: list[str] | None = Field(default=None, description="Distinct metric_type tags observed (verbose-only).")
        # sparse reference fields (reference_proteome_match only)
        reference_database: str | None = Field(default=None, description="Reference database used for matching (e.g. 'MarRef v6'). Only on reference_proteome_match organisms.")
        reference_proteome: str | None = Field(default=None, description="Accession of matched reference proteome (e.g. 'GCA_003513035.1'). Only on reference_proteome_match organisms.")
        # sparse assembly-quality fields (absent on treatment taxa; reference_proteome_match rows describe the reference assembly)
        assembly_level: str | None = Field(default=None, description="NCBI assembly level: complete_genome, chromosome, scaffold or contig. Judge gene absence by this, not CheckM. Absent on treatment taxa.")
        assembly_status: str | None = Field(default=None, description="NCBI assembly status: current, suppressed or previous. 'suppressed' = RefSeq withdrew the record; the genes stay valid KG content.")
        checkm_completeness: float | None = Field(default=None, description="CheckM completeness (percent). Under-scores streamlined genomes (a closed genome can score ~87%); not an absence signal. Absent where NCBI has no CheckM.")
        checkm_contamination: float | None = Field(default=None, description="CheckM contamination (percent); high values flag a mixed culture. 0.0 = zero (NCBI omits the field when it is zero).")
        assembly_name: str | None = Field(default=None, description="NCBI assembly name (verbose-only).")
        assembly_release_date: str | None = Field(default=None, description="Assembly release date (verbose-only).")
        assembly_report_date: str | None = Field(default=None, description="Date of the assembly report the values come from (verbose-only).")
        assembly_suppression_reason: str | None = Field(default=None, description="Why RefSeq suppressed the assembly (verbose-only; only on suppressed assemblies).")
        assembly_current_accession: str | None = Field(default=None, description="Accession of the current assembly that replaced this one (verbose-only; only where applicable).")
        genome_length: int | None = Field(default=None, description="Total assembly length in bp (verbose-only).")
        contig_count: int | None = Field(default=None, description="Number of contigs in the assembly (verbose-only).")
        contig_n50: int | None = Field(default=None, description="Contig N50 in bp (verbose-only).")
        gc_percent: float | None = Field(default=None, description="Genome GC content, percent (verbose-only).")
        checkm_marker_set: str | None = Field(default=None, description="Taxon whose CheckM marker set was used (verbose-only).")
        checkm_marker_set_rank: str | None = Field(default=None, description="Taxonomic rank of the CheckM marker set (verbose-only).")
        checkm_version: str | None = Field(default=None, description="CheckM version that produced the scores (verbose-only).")

    class OrgClusterTypeBreakdown(BaseModel):
        cluster_type: str = Field(description="Cluster type (e.g. 'condition_comparison').")
        count: int = Field(description="Number of organisms with this cluster type.")

    class OrgTypeBreakdown(BaseModel):
        organism_type: str = Field(description="Organism type (e.g. 'genome_strain').")
        count: int = Field(description="Number of organisms of this type.")

    class OrgValueKindBreakdown(BaseModel):
        value_kind: str = Field(description="DerivedMetric value kind (e.g. 'numeric', 'boolean', 'categorical').")
        count: int = Field(description="Number of DerivedMetrics with this value_kind across matched organisms.")

    class OrgMetricTypeBreakdown(BaseModel):
        metric_type: str = Field(description="DerivedMetric type (e.g. 'diel_rhythmicity', 'darkness_survival_class').")
        count: int = Field(description="Number of DerivedMetrics with this metric_type across matched organisms.")

    class OrgCompartmentBreakdown(BaseModel):
        compartment: str = Field(description="Wet-lab compartment (e.g. 'whole_cell', 'vesicle').")
        count: int = Field(description="Number of DerivedMetrics in this compartment across matched organisms.")

    class OrgMetabolicCapabilityBreakdown(BaseModel):
        organism_name: str = Field(description="Organism name (e.g. 'Prochlorococcus MED4').")
        reaction_count: int = Field(description="Distinct reactions catalyzed by this organism's genes.")
        catalyzed_metabolite_count: int = Field(description="Distinct metabolites reachable via catalysis (Gene → Reaction → Metabolite). Same semantics as OrganismResult.catalyzed_metabolite_count.")
        transported_metabolite_count: int = Field(default=0, description="Distinct metabolites transported via direct TCDB systems. Same semantics as OrganismResult.transported_metabolite_count. Column only — ranking stays on catalyzed_metabolite_count.")
        go_transport_metabolite_count: int = Field(default=0, description="Distinct metabolites (not roles) reached via direct GO transport terms. Same semantics as OrganismResult.go_transport_metabolite_count. Column only — ranking stays on catalysis.")

    class OrgAnnotationCapabilityBreakdown(BaseModel):
        preferred_name: str = Field(description="OrganismTaxon.preferred_name (tie-break sort key).")
        organism_name: str = Field(description="Organism name as used by organism= filters elsewhere (e.g. 'Prochlorococcus MED4').")
        peptidase_gene_count: int = Field(default=0, description="Genes with a MEROPS 'peptidase' call. Same semantics as OrganismResult.peptidase_gene_count; the ranking key.")
        nonpeptidase_homolog_gene_count: int = Field(default=0, description="Genes with a MEROPS 'nonpeptidase_homolog' call. Same semantics as OrganismResult.nonpeptidase_homolog_gene_count.")
        interpro_gene_count: int = Field(default=0, description="Genes with at least one InterPro entry. Same semantics as OrganismResult.interpro_gene_count.")
        ncbifam_gene_count: int = Field(default=0, description="Genes with at least one NCBIfam family. Same semantics as OrganismResult.ncbifam_gene_count.")

    class OrgAssemblyLevelBreakdown(BaseModel):
        assembly_level: str = Field(description="NCBI assembly level (e.g. 'complete_genome').")
        count: int = Field(description="Number of matched organisms at this assembly level.")

    class OrgAssemblyStatusBreakdown(BaseModel):
        assembly_status: str = Field(description="NCBI assembly status (e.g. 'current', 'suppressed').")
        count: int = Field(description="Number of matched organisms with this assembly status.")

    class OrgMeasurementCapability(BaseModel):
        has_metabolomics: int = Field(default=0, description="Number of matched organisms with measured_metabolite_count > 0.")
        no_metabolomics: int = Field(default=0, description="Number of matched organisms with measured_metabolite_count == 0.")

    class ListOrganismsResponse(BaseModel):
        total_entries: int = Field(description="Total organisms in the KG.")
        total_matching: int = Field(description="Organisms matching the filter (= total_entries when no filter).")
        by_cluster_type: list[OrgClusterTypeBreakdown] = Field(default_factory=list, description="Organism counts per cluster type over the matched set, sorted desc.")
        by_organism_type: list[OrgTypeBreakdown] = Field(default_factory=list, description="Organism counts per type over the matched set, sorted desc.")
        by_value_kind: list[OrgValueKindBreakdown] = Field(default_factory=list, description="DM value_kind frequency rollup across matched organisms.")
        by_metric_type: list[OrgMetricTypeBreakdown] = Field(default_factory=list, description="DM metric_type frequency rollup across matched organisms.")
        by_metric_type_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 (detail and summary calls alike).")
        by_compartment: list[OrgCompartmentBreakdown] = Field(default_factory=list, description="Wet-lab compartment frequency rollup across matched organisms.")
        top_metabolic_capability: list[OrgMetabolicCapabilityBreakdown] = Field(default_factory=list, description="Top 10 organisms by catalyzed_metabolite_count (within matched set), sorted desc. Filter excludes organisms with zero chemistry. [] when no matched organism has chemistry. Use list_metabolites(organism_names=[organism_name]) on top entries to enumerate their metabolites. Capped at 10 in summary mode too; every organism's counts are on its row.")
        top_metabolic_capability_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 (detail and summary calls alike).")
        top_annotation_capability: list[OrgAnnotationCapabilityBreakdown] = Field(default_factory=list, description="Top 10 organisms (within matched set) by peptidase_gene_count desc, then preferred_name. Carries all four annotation counts; excludes organisms with all four = 0. [] when none. Coverage ranking for reading, not a filter. Capped at 10 in summary mode too; every organism's counts are on its row.")
        top_annotation_capability_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 (detail and summary calls alike).")
        by_measurement_capability: OrgMeasurementCapability = Field(default_factory=OrgMeasurementCapability, description="Binary rollup of metabolomics measurement coverage across matched organisms: {has_metabolomics, no_metabolomics} (tool-specific deviation from list_/by_-style frequency rollups elsewhere — exactly two keys).")
        by_assembly_level: list[OrgAssemblyLevelBreakdown] = Field(default_factory=list, description="Organism counts per NCBI assembly level over the matched set, sorted desc. Organisms without an assembly are not counted (sums to <= total_matching).")
        by_assembly_status: list[OrgAssemblyStatusBreakdown] = Field(default_factory=list, description="Organism counts per NCBI assembly status over the matched set, sorted desc. Organisms without an assembly are not counted.")
        returned: int = Field(description="Number of results returned.")
        offset: int = Field(default=0, description="Offset into full result set.")
        truncated: bool = Field(description="True if total_matching > offset + returned.")
        not_found: list[str] = Field(default_factory=list, description="organism_names inputs that didn't match any organism (case-insensitive); [] when no filter.")
        warnings: list[str] = Field(default_factory=list, description="A `compartment` or `assembly_levels` value not found in the live vocabulary (see list_filter_values). Advisory only — never changes which rows are returned. Empty when clean.")
        results: list[OrganismResult]

    @mcp.tool(
        tags={"organisms", "discovery"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def list_organisms(
        ctx: Context,
        organism_names: Annotated[list[str] | None, Field(
            description=(
                "Each entry matched by name (exact first, then whole words, "
                "then partial) on preferred_name / synonyms ('MED4'; synonym "
                "'Meiothermus taiwanensis' → 'Meiothermus ruber'); a genus "
                "word like 'Alteromonas' matches every strain. Unknown names "
                "go to not_found."
            ),
        )] = None,
        compartment: CompartmentParam = None,
        assembly_levels: Annotated[list[str] | None, Field(
            description=(
                "Keep organisms with these NCBI assembly levels (complete_genome, "
                "chromosome, scaffold, contig). Values: list_filter_values with "
                "filter_type assembly_level. Judge gene absence by assembly "
                "level, not CheckM."
            ),
        )] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
    ) -> ListOrganismsResponse:
        """Every organism with taxonomy, assembly quality (NCBI level / status, CheckM) and per-organism data rollups — genes, publications, experiments, DMs, chemistry, metabolomics, annotation.

        Use to pick an organism or check what data it carries before scoping another tool; for gene lookup use `resolve_gene`.
        Filters: organism_names, compartment, assembly_levels.
        Returns: by_organism_type, by_assembly_level / _status, top_metabolic_capability, top_annotation_capability, not_found; one row = one OrganismTaxon.
        docs://tools/list_organisms; summary=True caps rollups at 10.
        """
        await ctx.info(
            f"list_organisms organism_names={organism_names} compartment={compartment} "
            f"assembly_levels={assembly_levels} "
            f"summary={summary} verbose={verbose} limit={limit} offset={offset}"
        )
        try:
            conn = _conn(ctx)
            result = api.list_organisms(
                organism_names=organism_names,
                compartment=compartment,
                assembly_levels=assembly_levels,
                summary=summary,
                verbose=verbose,
                limit=limit,
                offset=offset,
                conn=conn,
            )
            organisms = [OrganismResult(**r) for r in result["results"]]
            by_cluster_type = [OrgClusterTypeBreakdown(**b) for b in result.get("by_cluster_type", [])]
            by_organism_type = [OrgTypeBreakdown(**b) for b in result.get("by_organism_type", [])]
            by_value_kind = [OrgValueKindBreakdown(**b) for b in result.get("by_value_kind", [])]
            by_metric_type = [OrgMetricTypeBreakdown(**b) for b in result.get("by_metric_type", [])]
            by_compartment = [OrgCompartmentBreakdown(**b) for b in result.get("by_compartment", [])]
            top_metabolic_capability = [
                OrgMetabolicCapabilityBreakdown(**b)
                for b in result.get("top_metabolic_capability", [])
            ]
            top_annotation_capability = [
                OrgAnnotationCapabilityBreakdown(**b)
                for b in result.get("top_annotation_capability", [])
            ]
            measurement_cap_data = result.get("by_measurement_capability") or {}
            by_measurement_capability = OrgMeasurementCapability(**measurement_cap_data)
            response = ListOrganismsResponse(
                total_entries=result["total_entries"],
                total_matching=result["total_matching"],
                by_cluster_type=by_cluster_type,
                by_organism_type=by_organism_type,
                by_value_kind=by_value_kind,
                by_metric_type=by_metric_type,
                by_metric_type_truncated=result.get("by_metric_type_truncated"),
                by_compartment=by_compartment,
                top_metabolic_capability=top_metabolic_capability,
                top_metabolic_capability_truncated=result.get("top_metabolic_capability_truncated"),
                top_annotation_capability=top_annotation_capability,
                top_annotation_capability_truncated=result.get("top_annotation_capability_truncated"),
                by_measurement_capability=by_measurement_capability,
                by_assembly_level=[OrgAssemblyLevelBreakdown(**b) for b in result.get("by_assembly_level", [])],
                by_assembly_status=[OrgAssemblyStatusBreakdown(**b) for b in result.get("by_assembly_status", [])],
                returned=result["returned"],
                offset=result.get("offset", 0),
                truncated=result["truncated"],
                not_found=result.get("not_found", []),
                warnings=result.get("warnings", []),
                results=organisms,
            )
            await ctx.info(
                f"Returning {response.returned} of {response.total_matching} matched "
                f"({response.total_entries} in KG) organisms"
            )
            return response
        except Exception as e:
            await ctx.error(f"list_organisms unexpected error: {e}")
            raise ToolError(f"Error in list_organisms: {e}")

    class GeneMatch(SparseRow):
        locus_tag: str = Field(description="Gene locus tag (e.g. 'PMM0001')")
        gene_name: str | None = Field(default=None, description="Gene name (e.g. 'dnaN')")
        product: str | None = Field(default=None, description="Gene product (e.g. 'DNA polymerase III, beta subunit')")
        organism_name: str = Field(description="Organism (e.g. 'Prochlorococcus MED4')")

    class ResolveOrganismBreakdown(BaseModel):
        organism_name: str = Field(description="Organism name (e.g. 'Prochlorococcus MED4')")
        count: int = Field(description="Number of matching genes in this organism (e.g. 1)")

    class ResolveGeneResponse(BaseModel):
        total_matching: int = Field(description="Total genes matching identifier + organism filter.")
        by_organism: list[ResolveOrganismBreakdown] = Field(description="Match counts per organism, sorted desc.")
        by_organism_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 (detail and summary calls alike) — pass organism= to narrow.")
        returned: int = Field(description="Genes in this response (0 when summary=True).")
        offset: int = Field(default=0, description="Offset into full result set.")
        truncated: bool = Field(description="True if total_matching > returned.")
        warnings: list[str] = Field(default_factory=list, description="An `organism` that matches no organism (see list_organisms()) — read this before taking total_matching=0 as an absent gene. Advisory only. Empty when clean.")
        results: list[GeneMatch] = Field(description="Matching genes sorted by organism_name, locus_tag.")

    @mcp.tool(
        tags={"genes", "discovery"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def resolve_gene(
        ctx: Context,
        identifier: Annotated[str, Field(
            description="Gene identifier (case-insensitive) — locus_tag "
            "(e.g. 'PMM0001'), gene name (e.g. 'dnaN'), old locus tag, "
            "or RefSeq protein ID.",
        )],
        organism: OrganismParam = None,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
        summary: SummaryParam = False,
    ) -> ResolveGeneResponse:
        """Resolve a gene identifier (locus tag, gene name, old locus tag, RefSeq protein ID; case-insensitive) to matching Gene nodes.

        Use when the input is an exact name, locus tag or alias (no partial matching); for partial / free-text use `genes_by_function`, for what a gene does `gene_overview`.
        Filters: identifier, organism.
        Returns: total_matching, by_organism, warnings (unmatched organism); one row = one Gene match (locus_tag, gene_name, product, organism_name).
        docs://tools/resolve_gene; summary=True caps by_organism at 10 too (smaller than the default call).
        """
        await ctx.info(f"resolve_gene identifier={identifier} organism={organism} offset={offset} summary={summary}")
        try:
            conn = _conn(ctx)
            result = api.resolve_gene(
                identifier, organism=organism, limit=limit, offset=offset,
                summary=summary, conn=conn,
            )
            genes = [GeneMatch(**r) for r in result["results"]]
            by_organism = [ResolveOrganismBreakdown(**b) for b in result["by_organism"]]
            return ResolveGeneResponse(
                total_matching=result["total_matching"],
                by_organism=by_organism,
                by_organism_truncated=result.get("by_organism_truncated"),
                returned=result["returned"],
                offset=result.get("offset", 0),
                truncated=result["truncated"],
                warnings=result.get("warnings", []),
                results=genes,
            )
        except ValueError as e:
            await ctx.warning(f"resolve_gene error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"resolve_gene unexpected error: {e}")
            raise ToolError(f"Error in resolve_gene: {e}")

    # --- genes_by_function ---

    class FunctionOrganismBreakdown(BaseModel):
        organism_name: str = Field(description="Organism name (e.g. 'Prochlorococcus MED4').")
        count: int = Field(description="Number of matching genes.")

    class FunctionCategoryBreakdown(BaseModel):
        category: str = Field(description="Gene category (e.g. 'Photosynthesis').")
        count: int = Field(description="Number of matching genes.")

    class GenesByFunctionResult(SparseRow):
        locus_tag: str = Field(description="Gene locus tag (e.g. 'PMM0001').")
        gene_name: str | None = Field(default=None, description="Gene name (e.g. 'dnaN').")
        product: str | None = Field(default=None, description="Gene product (e.g. 'DNA polymerase III subunit beta').")
        organism_name: str = Field(description="Organism name (e.g. 'Prochlorococcus MED4').")
        gene_category: str | None = Field(default=None, description="Functional category (e.g. 'Photosynthesis').")
        annotation_quality: int = Field(description="Annotation quality, 0..3 numeric encoding of `Gene.annotation_state` (informative-evidence count). 3=informative_multi, 2=informative_single, 1=catch_all_only, 0=no_evidence. [AQ] see docs://guide/conventions.")
        score: float = Field(description="Lucene relevance score.")
        # verbose only
        function_description: str | None = Field(default=None, description="Functional description text (verbose-only).")
        gene_summary: str | None = Field(default=None, description="Combined gene annotation summary (verbose-only).")

    class GenesByFunctionResponse(BaseModel):
        total_search_hits: int = Field(description="Total genes matching search text (before organism/gene_categories/quality filters).")
        total_matching: int = Field(description="Total genes matching search + all filters.")
        by_organism: list[FunctionOrganismBreakdown] = Field(description="Gene counts per organism, sorted desc.")
        by_organism_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 — `summary=True` returns the full list.")
        by_category: list[FunctionCategoryBreakdown] = Field(description="Gene counts per category, sorted desc.")
        score_max: float | None = Field(default=None, description="Highest relevance score (null if 0 matches).")
        score_median: float | None = Field(default=None, description="Median relevance score (null if 0 matches).")
        returned: int = Field(description="Number of results returned.")
        offset: int = Field(default=0, description="Offset into full result set.")
        truncated: bool = Field(description="True when total_matching > returned.")
        warnings: list[str] = Field(default_factory=list, description="An empty intersection (search_text hit genes but `organism` / `gene_categories` / `min_quality` left total_matching=0 — not an absence of matching genes), a `gene_categories` value not found in the live vocabulary (see list_filter_values(filter_type='gene_category')), or an `organism` that matches no OrganismTaxon. Advisory only — never changes which rows are returned. Empty when clean.")
        results: list[GenesByFunctionResult] = Field(description="Gene results ranked by relevance.")

    @mcp.tool(
        tags={"genes", "discovery"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def genes_by_function(
        ctx: Context,
        search_text: Annotated[str, Field(
            description="Free-text query (Lucene syntax: quoted phrases, "
            "AND/OR, wildcards `*`, fuzzy `~`). E.g. 'photosystem', "
            "'nitrogen AND transport', 'dnaN~'. Multi-word input is OR'd — "
            "quote the phrase or join with AND for an exact/combined match. "
            "See docs://guide/conventions for Lucene scoring details.",
        )],
        organism: OrganismParam = None,
        gene_categories: Annotated[list[str] | None, Field(
            description="Filter by gene_category — matches any of the given "
            "values. E.g. ['Photosynthesis', 'Transport']. "
            "Use list_filter_values to see valid values.",
        )] = None,
        min_quality: Annotated[int, Field(
            description="Minimum annotation_quality (0..3 numeric encoding "
            "of `Gene.annotation_state`): 0=no_evidence, 1=catch_all_only, "
            "2=informative_single, 3=informative_multi. Use 2 to require at "
            "least one informative annotation source (a hypothetical protein "
            "with a Pfam / KO call still passes); 3 for multi-source support. "
            "[AQ] see docs://guide/conventions.",
            ge=0, le=3,
        )] = 0,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
    ) -> GenesByFunctionResponse:
        """Free-text Lucene search over gene names, products and functional descriptions, ranked by relevance score.

        Use when you have a description and no term ID; when the keyword maps to an ontology term use `search_ontology` then `genes_by_ontology`, for an exact identifier `resolve_gene`.
        Filters: search_text, organism, gene_categories, min_quality.
        Returns: total_search_hits, total_matching, by_organism, by_category, score stats; one row = one gene with its score.
        docs://tools/genes_by_function; summary=True first.
        """
        await ctx.info(f"genes_by_function search_text={search_text} organism={organism} "
                       f"gene_categories={gene_categories} min_quality={min_quality}")
        try:
            conn = _conn(ctx)
            data = api.genes_by_function(
                search_text, organism=organism,
                gene_categories=gene_categories, min_quality=min_quality,
                summary=summary, verbose=verbose, limit=limit, offset=offset, conn=conn,
            )
            by_organism = [FunctionOrganismBreakdown(**b) for b in data["by_organism"]]
            by_category = [FunctionCategoryBreakdown(**b) for b in data["by_category"]]
            results = [GenesByFunctionResult(**r) for r in data["results"]]
            response = GenesByFunctionResponse(
                total_search_hits=data["total_search_hits"],
                total_matching=data["total_matching"],
                by_organism=by_organism,
                by_organism_truncated=data.get("by_organism_truncated"),
                by_category=by_category,
                score_max=data["score_max"],
                score_median=data["score_median"],
                returned=data["returned"],
                offset=data.get("offset", 0),
                truncated=data["truncated"],
                warnings=data.get("warnings", []),
                results=results,
            )
            await ctx.info(f"Returning {response.returned} of {response.total_matching} "
                           f"matching genes ({response.total_search_hits} search hits before filters)")
            return response
        except ValueError as e:
            await ctx.warning(f"genes_by_function error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"genes_by_function unexpected error: {e}")
            raise ToolError(f"Error in genes_by_function: {e}")

    # --- gene_overview ---

    class GeneOverviewResult(SparseRow):
        locus_tag: str = Field(description="Gene locus tag (e.g. 'PMM0001').")
        gene_name: str | None = Field(default=None, description="Gene name (e.g. 'dnaN').")
        product: str | None = Field(default=None, description="Gene product (e.g. 'DNA polymerase III subunit beta').")
        gene_category: str | None = Field(default=None, description="Functional category (e.g. 'Replication and repair').")
        annotation_quality: int | None = Field(default=None, description="0..3 numeric encoding of `Gene.annotation_state` (informative-evidence count). 3=informative_multi, 2=informative_single, 1=catch_all_only, 0=no_evidence. [AQ] see docs://guide/conventions.")
        organism_name: str = Field(description="Organism (e.g. 'Prochlorococcus MED4').")
        annotation_types: list[str] = Field(default_factory=list, description="Ontology source types where this gene has at least one annotation (e.g. ['go_bp', 'ec', 'kegg']). Presence-only — does NOT indicate content informativeness; a 'cog_category' entry may be 'Function unknown'. For term content, call gene_ontology_terms.")
        annotation_state: str = Field(description="Informativeness state: informative_multi | informative_single | catch_all_only | no_evidence.")
        informative_annotation_types: list[str] = Field(default_factory=list, description="Evidence kinds that make this gene informative (mostly annotation_types keys, plus 'reaction' / 'transporter' for KEGG-reaction / TCDB evidence); not a strict subset of annotation_types.")
        expression_edge_count: int = Field(default=0, description="Number of expression data points. When > 0, drill via differential_expression_by_gene(locus_tags=[...]) or gene_response_profile.")
        significant_up_count: int = Field(default=0, description="Significant up-regulated DE observations. When > 0, drill via differential_expression_by_gene(direction='up').")
        significant_down_count: int = Field(default=0, description="Significant down-regulated DE observations. When > 0, drill via differential_expression_by_gene(direction='down').")
        closest_ortholog_group_size: int | None = Field(default=None, description="Size of tightest ortholog group. Use gene_homologs for full per-group membership and source/level metadata.")
        closest_ortholog_genera: list[str] | None = Field(default=None, description="Genera in tightest ortholog group (e.g. ['Prochlorococcus', 'Synechococcus']). Use gene_homologs for full membership; genes_by_homolog_group to expand a specific group.")
        cluster_membership_count: int = Field(default=0, description="Number of cluster memberships. When > 0, drill via gene_clusters_by_gene for per-cluster details.")
        cluster_types: list[str] = Field(default_factory=list, description="Distinct cluster types (e.g. ['condition_comparison', 'diel']). Use gene_clusters_by_gene with cluster_type filter to scope drill-down.")
        # Compact DM fields (always present)
        derived_metric_count: int = Field(
            default=0,
            description="Total DerivedMetric annotations on this gene (sum across numeric/boolean/categorical kinds).",
        )
        derived_metric_value_kinds: list[str] = Field(
            default_factory=list,
            description="Subset of {numeric, boolean, categorical} where this gene has DM annotations. Use to route to genes_by_{kind}_metric drill-downs.",
        )
        # Chemistry rollups
        reaction_count: int = Field(
            default=0,
            description="Distinct reactions catalysed by this gene (precomputed Gene-side rollup). When > 0, drill via metabolites_by_gene(locus_tags=[locus_tag], organism=...).",
        )
        catalyzed_metabolite_count: int = Field(
            default=0,
            description="Distinct metabolites reachable via catalysis only (Gene_catalyzes_reaction → Reaction_has_metabolite). Transport-only genes read 0 — check transported_metabolite_count / 'transport' in evidence_sources (e.g. cynD PMM0372: 0 here, 3 transported).",
        )
        tcdb_best_hit_identity: float | None = Field(
            default=None,
            description="Percent identity of the gene's rank-1 diamond best hit to TCDB, read live and NOT gated (reported even below the 40% gate). How close the nearest characterised system is; rank, don't filter. None = no best hit.",
        )
        transported_metabolite_count: int = Field(
            default=0,
            description="Distinct metabolites (not chemical roles) this gene transports via its direct TCDB systems (tcdb_gate='direct'). Can be 0 on a gene tagged 'transport' by role substrates only. When > 0, drill via metabolites_by_gene.",
        )
        go_transport_metabolite_count: int = Field(
            default=0,
            description="GO-route mirror of transported_metabolite_count: distinct metabolites (not roles) via the gene's direct GO terms; is_a-inherited not counted. A term-definition count, not a gene fact. Drill via metabolites_by_gene.",
        )
        evidence_sources: list[str] = Field(
            default_factory=list,
            description="Path provenance: 'metabolism', 'transport', 'metabolomics', 'go_transport'. 'transport' includes TCDB chemical-role substrates (e.g. 'drug'), so transported_metabolite_count may be 0. Drill via metabolites_by_gene.",
        )
        # Annotation-trust surface: protease / family-domain routing columns.
        merops_classes: list[str] = Field(
            default_factory=list,
            description="Distinct MEROPS call_class values across this gene's MEROPS "
                        "calls (e.g. ['peptidase']). Empty when no MEROPS annotation. "
                        "Drill via gene_ontology_terms(ontology='merops').",
        )
        ncbifam_family_count: int = Field(
            default=0,
            description="Distinct NCBIfam family annotations on this gene. When > 0, "
                        "drill via gene_ontology_terms(ontology='ncbifam').",
        )
        tcdb_assignment_count: int = Field(
            0,
            description="Distinct gated TCDB targets (systems, subfamilies, families) "
                        "minus any that is an ancestor of another (precomputed "
                        "Gene.tcdb_assignment_count); equals the default TCDB leaf row "
                        "count from gene_ontology_terms. 0 = no gated TCDB call.",
        )
        cazy_family_count: int = Field(
            0,
            description="Distinct CAZy families on this gene (precomputed "
                        "Gene.cazy_family_count). When > 0, drill via "
                        "gene_ontology_terms(ontology=['cazy']) or find peers with "
                        "genes_by_ontology(ontology='cazy').",
        )
        merops_evidence_score_max: float | None = Field(
            default=None,
            description="Max MEROPS evidence_score over this gene's calls, in [0,1]. "
                        "Uncoalesced: None = no MEROPS "
                        "call at all, 0 = an uncorroborated one. Rank with it, don't filter.",
        )
        # Literature 'discusses' rollup
        discussed_in_publication_count: int = Field(
            default=0,
            description="Distinct publications that discuss this gene in prose (precomputed Gene.discussed_in_publication_count). Recall-biased narrative mention, NOT DE-table expression. When > 0, set verbose=True for the per-paper DOI list, or call discussed_by_publication for a paper's full discussed set.",
        )
        # verbose-only
        discussed_in_publications: list[DiscussedPublicationRef] | None = Field(
            default=None,
            description="Per-paper {doi, prominence, evidence} for papers discussing this gene (verbose-only; avg ~1, max ~8 per gene). The evidence quote explains the mention inline. Call discussed_by_publication for a paper's full discussed set.",
        )
        gene_summary: str | None = Field(default=None, description="Concatenated summary text (verbose-only, e.g. 'prmA :: ribosomal protein L11 methyltransferase :: Methylates ribosomal protein L11').")
        function_description: str | None = Field(default=None, description="Curated functional description (verbose-only). May be null when no curated text exists.")
        all_identifiers: list[str] | None = Field(default=None, description="Cross-references: UniProt, CyanorakID, RefSeq, etc. (verbose-only).")
        # Verbose-only DM fields (None on compact responses)
        numeric_metric_count: int | None = Field(default=None, description="Numeric DM count (verbose-only).")
        boolean_metric_count: int | None = Field(default=None, description="Boolean DM count (verbose-only).")
        categorical_metric_count: int | None = Field(default=None, description="Categorical DM count (verbose-only).")
        numeric_metric_types_observed: list[str] | None = Field(default=None, description="Numeric metric_types observed (verbose-only).")
        boolean_metric_types_observed: list[str] | None = Field(default=None, description="Boolean metric_types observed (verbose-only).")
        categorical_metric_types_observed: list[str] | None = Field(default=None, description="Categorical metric_types observed (verbose-only).")
        compartments_observed: list[str] | None = Field(default=None, description="DM compartments observed for this gene (verbose-only).")

    class OverviewOrganismBreakdown(BaseModel):
        organism_name: str = Field(description="Organism name (e.g. 'Prochlorococcus MED4').")
        count: int = Field(description="Genes from this organism.")

    class OverviewCategoryBreakdown(BaseModel):
        category: str = Field(description="Gene category (e.g. 'Photosynthesis').")
        count: int = Field(description="Genes in this category.")

    class OverviewAnnotationTypeBreakdown(BaseModel):
        annotation_type: str = Field(description="Ontology type (e.g. 'go_bp', 'ec', 'kegg').")
        count: int = Field(description="Genes with this annotation type.")

    class OverviewAnnotationStateBreakdown(BaseModel):
        annotation_state: str = Field(description="Informativeness state (e.g. 'informative_multi', 'informative_single', 'catch_all_only', 'no_evidence').")
        count: int = Field(description="Genes in this state.")

    class OverviewDiscussingPublication(BaseModel):
        doi: str = Field(description="Publication DOI (e.g. '10.1038/ismej.2016.70').")
        title: str | None = Field(default=None, description="Publication title.")
        n_genes: int = Field(description="Number of the queried genes this publication discusses (batch set-coverage — which one paper covers most of your gene set).")

    class OverviewMeropsClassBreakdown(BaseModel):
        merops_class: str = Field(description="MEROPS call_class value (e.g. 'peptidase').")
        count: int = Field(description="Genes with this call_class.")

    class GeneOverviewResponse(BaseModel):
        total_matching: int = Field(description="Genes found in KG from input locus_tags.")
        by_organism: list[OverviewOrganismBreakdown] = Field(description="Gene counts per organism, sorted desc.")
        by_category: list[OverviewCategoryBreakdown] = Field(description="Gene counts per category, sorted desc.")
        by_annotation_type: list[OverviewAnnotationTypeBreakdown] = Field(description="Gene counts per annotation type, sorted desc.")
        by_annotation_state: list[OverviewAnnotationStateBreakdown] = Field(default_factory=list, description="Rollup of annotation_state over result set, sorted desc by count.")
        has_expression: int = Field(description="Genes with expression data (expression_edge_count > 0).")
        has_significant_expression: int = Field(description="Genes with significant DE observations.")
        has_orthologs: int = Field(description="Genes with ortholog group membership.")
        has_clusters: int = Field(description="Genes with cluster membership.")
        has_derived_metrics: int = Field(
            default=0,
            description="Count of requested locus_tags carrying any DM annotation.",
        )
        has_chemistry: int = Field(
            default=0,
            description="Count of requested locus_tags with non-empty evidence_sources (a reaction, transport or measurement path; TCDB transport includes chemical-role substrates such as 'drug').",
        )
        has_discussed: int = Field(
            default=0,
            description="Count of requested locus_tags discussed in prose by at least one publication (discussed_in_publication_count > 0).",
        )
        top_discussing_publications: list[OverviewDiscussingPublication] = Field(
            default_factory=list,
            description="Publications ranked by how many of the queried genes they discuss (batch set-coverage — recovers 'which one paper covers most of my gene set'). Feed a doi into discussed_by_publication for that paper's full discussed set.",
        )
        has_ncbifam: int = Field(
            default=0,
            description="Count of requested locus_tags with at least one NCBIfam family annotation (ncbifam_family_count > 0).",
        )
        has_tcdb: int = Field(
            default=0,
            description="Count of requested locus_tags with at least one gated TCDB call (tcdb_assignment_count > 0).",
        )
        has_cazy: int = Field(
            default=0,
            description="Count of requested locus_tags with at least one CAZy family annotation (cazy_family_count > 0).",
        )
        by_merops_class: list[OverviewMeropsClassBreakdown] = Field(
            default_factory=list,
            description="Rollup of merops_classes over the result set, sorted desc by count.",
        )
        returned: int = Field(description="Results in this response (0 when summary=true).")
        offset: int = Field(default=0, description="Offset into full result set.")
        truncated: bool = Field(description="True if total_matching > returned.")
        not_found: list[str] = Field(default_factory=list, description="Input locus_tags not in KG.")
        warnings: list[str] = Field(default_factory=list, description="Advisory diagnostics — e.g. a not_found locus_tag differs only by case from a real one (locus_tags are never case-normalised).")
        results: list[GeneOverviewResult] = Field(default_factory=list, description="One row per gene.")

    @mcp.tool(
        tags={"genes"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def gene_overview(
        ctx: Context,
        locus_tags: Annotated[list[str], Field(
            description="Gene locus tags to look up. "
            "E.g. ['PMM0001', 'PMM0845'].",
        )],
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitOptionalParam = None,
        offset: OffsetParam = 0,
    ) -> GeneOverviewResponse:
        """Batch gene triage: identity plus per-gene data-availability signals — expression, ortholog, cluster, DM, chemistry, annotation-family and literature counts.

        Use to decide which drill-down has evidence for a gene batch; for the raw node dump use `gene_details`.
        Filters: locus_tags.
        Returns: by_organism, by_category, by_annotation_type, has_* batch counts, top_discussing_publications, not_found; one row = one gene's routing counts.
        docs://tools/gene_overview; summary=True for batches over a few hundred genes.
        """
        await ctx.info(f"gene_overview locus_tags={locus_tags} summary={summary}")
        try:
            conn = _conn(ctx)
            resolved_limit = limit if limit is not None else _resolve_batch_limit(locus_tags)
            data = api.gene_overview(
                locus_tags, summary=summary, verbose=verbose,
                limit=resolved_limit, offset=offset, conn=conn,
            )
            by_organism = [OverviewOrganismBreakdown(**b) for b in data["by_organism"]]
            by_category = [OverviewCategoryBreakdown(**b) for b in data["by_category"]]
            by_annotation_type = [OverviewAnnotationTypeBreakdown(**b) for b in data["by_annotation_type"]]
            by_annotation_state = [
                OverviewAnnotationStateBreakdown(**b)
                for b in data.get("by_annotation_state", [])
            ]
            results = [GeneOverviewResult(**r) for r in data["results"]]
            top_discussing_publications = [
                OverviewDiscussingPublication(**p)
                for p in data.get("top_discussing_publications", [])
            ]
            by_merops_class = [
                OverviewMeropsClassBreakdown(**b)
                for b in data.get("by_merops_class", [])
            ]
            return GeneOverviewResponse(
                total_matching=data["total_matching"],
                by_organism=by_organism,
                by_category=by_category,
                by_annotation_type=by_annotation_type,
                by_annotation_state=by_annotation_state,
                has_expression=data["has_expression"],
                has_significant_expression=data["has_significant_expression"],
                has_orthologs=data["has_orthologs"],
                has_clusters=data["has_clusters"],
                has_derived_metrics=data["has_derived_metrics"],
                has_chemistry=data.get("has_chemistry", 0),
                has_discussed=data.get("has_discussed", 0),
                top_discussing_publications=top_discussing_publications,
                has_ncbifam=data.get("has_ncbifam", 0),
                has_tcdb=data.get("has_tcdb", 0),
                has_cazy=data.get("has_cazy", 0),
                by_merops_class=by_merops_class,
                returned=data["returned"],
                offset=data.get("offset", 0),
                truncated=data["truncated"],
                not_found=data["not_found"],
                warnings=data.get("warnings", []),
                results=results,
            )
        except ValueError as e:
            await ctx.warning(f"gene_overview error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"gene_overview unexpected error: {e}")
            raise ToolError(f"Error in gene_overview: {e}")

    class GeneDetailResponse(BaseModel):
        total_matching: int = Field(description="Genes found from input locus_tags.")
        returned: int = Field(description="Results in this response (0 when summary=true).")
        offset: int = Field(default=0, description="Offset into full result set.")
        truncated: bool = Field(description="True if total_matching > returned.")
        not_found: list[str] = Field(default_factory=list, description="Input locus_tags not in KG.")
        warnings: list[str] = Field(default_factory=list, description="Advisory diagnostics — e.g. a not_found locus_tag differs only by case from a real one (locus_tags are never case-normalised).")
        results: list[dict] = Field(default_factory=list, description="One row per gene — all Gene node properties via g{.*} (~50 fields incl. locus_tag, gene_name, product, organism_name, gene_category, annotation_quality, sequence, coordinates, function_description, catalytic_activities, precomputed *_count rollups). Sparse fields only present when populated. annotation_quality is 0..3 ([AQ] see docs://guide/conventions). TCDB and CAZy memberships are graph edges (Gene_has_tcdb_family / Gene_has_cazy_family), not properties.")

    @mcp.tool(
        tags={"genes"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def gene_details(
        ctx: Context,
        locus_tags: Annotated[list[str], Field(
            description="Gene locus tags to look up. "
            "E.g. ['PMM0001', 'sync_0001'].",
        )],
        summary: SummaryParam = False,
        limit: LimitOptionalParam = None,
        offset: OffsetParam = 0,
    ) -> GeneDetailResponse:
        """Every Gene node property for a locus-tag batch — sequence, gene_summary, function_description, catalytic_activities, contributing_sources, coordinates.

        Use when triage counts are not enough; for routing use `gene_overview`. Ontology and chemistry are edges, not properties — use `gene_ontology_terms` / `metabolites_by_gene`.
        Filters: locus_tags.
        Returns: total_matching, not_found, warnings; one row = one gene's full property dict.
        docs://tools/gene_details; summary=True first.
        """
        await ctx.info(f"gene_details locus_tags={locus_tags} summary={summary}")
        try:
            conn = _conn(ctx)
            resolved_limit = limit if limit is not None else _resolve_batch_limit(locus_tags)
            data = api.gene_details(
                locus_tags, summary=summary, limit=resolved_limit, offset=offset, conn=conn,
            )
            return GeneDetailResponse(**data)
        except ValueError as e:
            await ctx.warning(f"gene_details error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"gene_details unexpected error: {e}")
            raise ToolError(f"Error in gene_details: {e}")

    # --- shared models ---

    class OntologyBreakdown(BaseModel):
        id: str = Field(description="Ontology term ID (e.g. 'cyanorak.role:G.3')")
        name: str = Field(description="Ontology term name (e.g. 'Energy metabolism > Electron transport')")
        count: int = Field(description="Groups with this annotation (e.g. 42)")

    # --- gene_homologs ---

    class GeneHomologResult(SparseRow):
        locus_tag: str = Field(description="Gene locus tag (e.g. 'PMM0001')")
        organism_name: str = Field(description="Organism (e.g. 'Prochlorococcus MED4')")
        group_id: str = Field(description="Prefixed ortholog group ID for chaining to genes_by_homolog_group (e.g. 'cyanorak:CK_00000364', 'eggnog:COG0592@2')")
        consensus_gene_name: str | None = Field(default=None, description="Consensus gene name across group members (e.g. 'dnaN'). Often null.")
        consensus_product: str | None = Field(default=None, description="Consensus product across group members (e.g. 'DNA polymerase III, beta subunit')")
        taxonomic_level: str = Field(description="Taxonomic scope (e.g. 'curated', 'Prochloraceae', 'Bacteria')")
        source: str = Field(description="Source database (e.g. 'cyanorak', 'eggnog')")
        specificity_rank: int = Field(description="Group breadth: 0=curated, 1=family, 2=order, 3=domain (e.g. 0)")
        # verbose-only
        member_count: int | None = Field(default=None, description="Total genes in group (e.g. 9)")
        organism_count: int | None = Field(default=None, description="Distinct organisms in group (e.g. 9)")
        genera: list[str] | None = Field(default=None, description="Genera represented (e.g. ['Prochlorococcus', 'Synechococcus'])")
        has_cross_genus_members: str | None = Field(default=None, description="'cross_genus' or 'single_genus'")
        description: str | None = Field(default=None, description="Group description text")
        functional_description: str | None = Field(default=None, description="Functional annotation text")
        cyanorak_roles: list[dict] | None = Field(default=None,
            description="Consensus Cyanorak roles [{id, name}]. Verbose only.")
        cog_categories: list[dict] | None = Field(default=None,
            description="Consensus COG categories [{id, name}]. Verbose only.")

    class HomologOrganismBreakdown(BaseModel):
        organism_name: str = Field(description="Organism name (e.g. 'Prochlorococcus MED4')")
        count: int = Field(description="Gene×group rows for this organism (e.g. 3)")

    class HomologSourceBreakdown(BaseModel):
        source: str = Field(description="OG source (e.g. 'cyanorak')")
        count: int = Field(description="Gene×group rows from this source (e.g. 5)")

    class GeneHomologsResponse(BaseModel):
        total_matching: int = Field(description="Total gene×group rows matching filters")
        by_organism: list[HomologOrganismBreakdown] = Field(description="Gene×group counts per organism, sorted by count descending")
        by_source: list[HomologSourceBreakdown] = Field(description="Gene×group counts per source, sorted by count descending")
        returned: int = Field(description="Results in this response (0 when summary=true)")
        offset: int = Field(default=0, description="Offset into full result set (e.g. 0)")
        truncated: bool = Field(description="True if total_matching > returned")
        not_found: list[str] = Field(default_factory=list, description="Input locus_tags not in KG")
        no_groups: list[str] = Field(default_factory=list, description="Genes that exist but have zero matching ortholog groups")
        top_cyanorak_roles: list[OntologyBreakdown] = Field(
            default_factory=list,
            description="Top 5 CyanorakRole annotations by frequency")
        top_cog_categories: list[OntologyBreakdown] = Field(
            default_factory=list,
            description="Top 5 CogFunctionalCategory annotations by frequency")
        warnings: list[str] = Field(default_factory=list, description="Advisory diagnostics — e.g. a not_found locus_tag differs only by case from a real one (locus_tags are never case-normalised).")
        results: list[GeneHomologResult] = Field(default_factory=list, description="One row per gene × ortholog group")

    @mcp.tool(
        tags={"genes", "homology"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def gene_homologs(
        ctx: Context,
        locus_tags: Annotated[list[str], Field(
            description="Gene locus tags to look up. "
            "E.g. ['PMM0001', 'PMM0845'].",
        )],
        source: Annotated[str | None, Field(
            description="Filter by OG source: 'cyanorak' or 'eggnog'.",
        )] = None,
        taxonomic_level: Annotated[str | None, Field(
            description="Filter by taxonomic level. "
            "E.g. 'curated', 'Prochloraceae', 'Bacteria'.",
        )] = None,
        max_specificity_rank: Annotated[int | None, Field(
            description="Cap group breadth. 0=curated only, 1=+family, "
            "2=+order, 3=+domain (all).",
            ge=0, le=3,
        )] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitOptionalParam = None,
        offset: OffsetParam = 0,
    ) -> GeneHomologsResponse:
        """Ortholog group memberships for a gene batch — one row per gene × group, most-specific (curated) first.

        Use to find a gene's groups before a cross-organism comparison; for a group's members use `genes_by_homolog_group`, for text search `search_homolog_groups`.
        Filters: locus_tags, source, taxonomic_level, max_specificity_rank.
        Returns: by_organism, by_source, top_cyanorak_roles, not_found, no_groups; one row = (locus_tag, group_id, source, taxonomic_level).
        docs://tools/gene_homologs; summary=True first.
        """
        await ctx.info(f"gene_homologs locus_tags={locus_tags} source={source} "
                       f"taxonomic_level={taxonomic_level}")
        try:
            conn = _conn(ctx)
            resolved_limit = limit if limit is not None else _resolve_batch_limit(locus_tags, k=5)
            data = api.gene_homologs(
                locus_tags, source=source,
                taxonomic_level=taxonomic_level,
                max_specificity_rank=max_specificity_rank,
                summary=summary, verbose=verbose, limit=resolved_limit, offset=offset, conn=conn,
            )
            by_organism = [HomologOrganismBreakdown(**b) for b in data["by_organism"]]
            by_source = [HomologSourceBreakdown(**b) for b in data["by_source"]]
            top_cr = [OntologyBreakdown(**b) for b in data.get("top_cyanorak_roles", [])]
            top_cc = [OntologyBreakdown(**b) for b in data.get("top_cog_categories", [])]
            results = [GeneHomologResult(**r) for r in data["results"]]
            response = GeneHomologsResponse(
                total_matching=data["total_matching"],
                by_organism=by_organism,
                by_source=by_source,
                returned=data["returned"],
                offset=data.get("offset", 0),
                truncated=data["truncated"],
                not_found=data["not_found"],
                no_groups=data["no_groups"],
                top_cyanorak_roles=top_cr,
                top_cog_categories=top_cc,
                warnings=data.get("warnings", []),
                results=results,
            )
            await ctx.info(f"Returning {response.returned} of {response.total_matching} "
                           f"gene×group rows ({len(response.not_found)} not found, "
                           f"{len(response.no_groups)} no groups)")
            return response
        except ValueError as e:
            await ctx.warning(f"gene_homologs error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"gene_homologs unexpected error: {e}")
            raise ToolError(f"Error in gene_homologs: {e}")

    class RunCypherResponse(BaseModel):
        returned: int = Field(description="Number of rows returned (e.g. 12)")
        truncated: bool = Field(
            description="True when returned == limit (more rows may exist)"
        )
        warnings: list[str] = Field(
            default_factory=list,
            description="Schema or property warnings from CyVer (non-blocking). "
            "Empty list means query is fully valid against the current KG schema.",
        )
        results: list[dict] = Field(
            default_factory=list,
            description="Raw query results, one dict per row",
        )

    @mcp.tool(
        tags={"raw", "escape-hatch"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def run_cypher(
        ctx: Context,
        query: Annotated[str, Field(
            description="Cypher query string. Write operations are blocked. "
            "A LIMIT clause is added automatically if absent.",
        )],
        limit: LimitParam = 25,
    ) -> RunCypherResponse:
        """Read-only Cypher escape hatch — writes are blocked, syntax and schema validated before execution.

        Use only when no tool covers the question; read the shape first with `kg_schema(labels=[...])`.
        Filters: query, limit.
        Returns: returned, truncated, warnings (non-blocking) and results as raw column dicts; there is no total_matching.
        docs://tools/run_cypher.
        """
        await ctx.info(f"run_cypher limit={limit}")
        try:
            conn = _conn(ctx)
            data = api.run_cypher(query, limit=limit, conn=conn)
            response = RunCypherResponse(**data)
            await ctx.info(
                f"Returning {response.returned} rows"
                + (f" ({len(response.warnings)} warnings)" if response.warnings else "")
            )
            return response
        except ValueError as e:
            await ctx.warning(f"run_cypher error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"run_cypher unexpected error: {e}")
            raise ToolError(f"Error in run_cypher: {e}")

    # --- search_ontology ---

    class SearchOntologyResult(SparseRow):
        id: str = Field(description="Term ID (e.g. 'go:0006260')")
        name: str = Field(description="Term name (e.g. 'DNA replication')")
        ontology_type: str | None = Field(default=None,
            description="Ontology key this row came from (e.g. 'go_bp', 'tcdb'); "
                        "set on every compact row, single- or multi-ontology.")
        score: float | None = Field(default=None,
            description="Fulltext relevance score (e.g. 5.23); null in browse mode "
                        "(no search_text).")
        level: int = Field(description="Hierarchy level of this term (0 = broadest)")
        is_informative: bool = Field(description="True iff term is not flagged is_uninformative (positive framing; coerced from sparse '<term>.is_uninformative' KG flag)")
        tree: str | None = Field(default=None, description="BRITE tree name (sparse: BRITE only)")
        tree_code: str | None = Field(default=None, description="BRITE tree code (sparse: BRITE only)")
        interpro_type: str | None = Field(default=None,
            description="InterPro entry type (sparse: interpro only), e.g. "
                        "'DOMAIN', 'FAMILY', 'HOMOLOGOUS_SUPERFAMILY'.")
        module_type: str | None = Field(default=None,
            description="KEGG module type: 'pathway' (a route) or 'signature' (a marker set). kegg_module only.")
        discussed_by_n_publications: int | None = Field(
            default=None,
            description="Publications that discuss this KEGG pathway in prose (KEGG only; None on other ontologies). Recall-biased narrative mention, NOT gene annotation. When > 0, set verbose=True for the per-paper DOI list, or call discussed_by_publication.")
        discussed_in_publications: list[DiscussedPublicationRef] | None = Field(
            default=None,
            description="Per-paper {doi, prominence, evidence} for papers discussing this KEGG pathway (verbose-only; KEGG only). Call discussed_by_publication for a paper's full discussed set.")
        gene_count: int | None = Field(default=None,
            description="Subtree gene count on this term (precomputed Node.gene_count; sparse until every ontology's builder emits it).")
        organism_count: int | None = Field(default=None,
            description="Distinct organisms reaching this term (precomputed Node.organism_count; sparse until every ontology's builder emits it).")
        organism_gene_count: int | None = Field(default=None,
            description="Genes of `organism` in the term's SUBTREE (term + descendants; "
                        "same scope as gene_count and as ontology_term_details."
                        "organism_gene_count); only when organism is set; browse sorts by it.")
        # verbose-only term columns
        description: str | None = Field(default=None,
            description="Term description / definition (verbose only; sparse).")
        level_kind: str | None = Field(default=None,
            description="What `level` measures for this ontology, e.g. 'depth', "
                        "'tc_family' (verbose only).")
        direct_gene_count: int | None = Field(default=None,
            description="Genes annotated directly to this term, excluding "
                        "descendants (verbose only; hierarchical ontologies).")
        superfamily: str | None = Field(default=None,
            description="TCDB's own superfamily label, copied as is; "
                        "unreliable for whole groups (ABC 3.A.1 nodes read "
                        "ArsA) (verbose only; sparse: tcdb).")
        tcdb_substrate_count: int | None = Field(default=None,
            description="Distinct substrates curated under this TCDB node, all "
                        "levels (verbose only; sparse: tcdb).")
        direction: str | None = Field(default=None,
            description="TCDB-stated transport direction: 'uptake' / 'export' / "
                        "'unknown'; only systems and ABC uptake subfamilies "
                        "carry one (verbose only; sparse: tcdb).")
        proteins: str | None = Field(default=None,
            description="TCDB's protein list for a tc_system: gene symbols, "
                        "accessions, source organism, joined by '; ' (e.g. "
                        "'UrtA (R); UrtB (M)'); searched by search_text "
                        "(verbose only; sparse: tcdb systems).")
        family_type: str | None = Field(default=None,
            description="NCBIfam family type, e.g. 'equivalog', 'subfamily' "
                        "(verbose only; sparse: ncbifam).")
        gene_symbol: str | None = Field(default=None,
            description="NCBIfam gene symbol (verbose only; sparse: ncbifam).")
        family_class: str | None = Field(default=None,
            description="MEROPS family class ('peptidase' or 'inhibitor'; verbose only; sparse: merops).")
        catalytic_type: str | None = Field(default=None,
            description="MEROPS catalytic type, e.g. 'serine', 'metallo' (verbose only; sparse: merops).")
        peptidase_gene_count: int | None = Field(default=None,
            description="Genes with a 'peptidase' call_class on this MEROPS "
                        "family (verbose only; sparse: merops).")

    class SearchOntologyByOntology(BaseModel):
        ontology: str = Field(description="Ontology key (e.g. 'go_bp')")
        total_entries: int = Field(description="Total terms in this ontology")
        total_matching: int = Field(description="Terms matching in this ontology")
        score_max: float | None = Field(default=None,
            description="Highest relevance score in this ontology (null in browse / 0 matches)")
        returned: int = Field(description="Rows returned for this ontology (per-ontology limit)")
        truncated: bool = Field(description="True if this ontology has more matches than returned")

    class SearchOntologyLevelBreakdown(BaseModel):
        level: int = Field(description="Hierarchy level (0 = broadest)")
        count: int = Field(description="Matching terms at this level (full match, not the page)")

    class SearchOntologyInterproTypeBreakdown(BaseModel):
        interpro_type: str = Field(description="InterPro entry type (e.g. 'DOMAIN')")
        count: int = Field(description="Matching InterPro terms of this type")

    class SearchOntologyFamilyTypeBreakdown(BaseModel):
        family_type: str = Field(description="NCBIfam family type (e.g. 'equivalog')")
        count: int = Field(description="Matching NCBIfam terms of this type")

    class SearchOntologyResponse(BaseModel):
        mode: Literal["search", "browse"] = Field(default="search",
            description="'search' (Lucene over search_text) or 'browse' (no search_text; "
                        "sorted by gene_count).")
        total_entries: int = Field(description="Total terms in the selected ontologies (e.g. 847; summed over the set)")
        total_matching: int = Field(description="Terms matching the search (e.g. 31; summed over the set)")
        score_max: float | None = Field(default=None, description="Highest relevance score (null if 0 matches or browse, e.g. 5.23)")
        score_median: float | None = Field(default=None, description="Median relevance score (null if 0 matches or browse). Single ontology: over the full match; multi-ontology: over the returned page only.")
        returned: int = Field(description="Results in this response (0 when summary=true; <= limit x n_ontologies)")
        offset: int = Field(default=0, description="Offset into each ontology's result set (lockstep paging, e.g. 0)")
        truncated: bool = Field(description="True if any selected ontology has more matches than returned")
        by_ontology: list[SearchOntologyByOntology] = Field(default_factory=list,
            description="Per-ontology totals + truncation flags, in ONTOLOGY_CONFIG order.")
        by_level: list[SearchOntologyLevelBreakdown] = Field(default_factory=list,
            description="Terms per hierarchy level over the full match (browse mode, single ontology only — [] on multi-ontology browse because level scales differ).")
        by_interpro_type: list[SearchOntologyInterproTypeBreakdown] = Field(default_factory=list,
            description="Matching InterPro terms per entry type (only when 'interpro' is in the set).")
        by_family_type: list[SearchOntologyFamilyTypeBreakdown] = Field(default_factory=list,
            description="Matching NCBIfam terms per family type (only when 'ncbifam' is in the set).")
        skipped_ontologies: list[dict] = Field(default_factory=list,
            description="[{ontology, reason}] for ontologies in the set skipped because a filter does not apply to them.")
        warnings: list[str] = Field(default_factory=list,
            description="Auto-warnings, e.g. browse truncated with no narrowing filter.")
        results: list[SearchOntologyResult] = Field(
            default_factory=list, description="One row per matching term",
        )

    @mcp.tool(
        tags={"ontology"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def search_ontology(
        ctx: Context,
        search_text: Annotated[str | None, Field(
            description="Lucene query over term names, e.g. 'replication', 'oxido*', "
            "'transport AND membrane'. None/'' = browse mode: list terms sorted by "
            "gene_count DESC (score null). See docs://guide/conventions for Lucene scoring.",
        )] = None,
        ontology: Annotated[list[OntologyKey] | OntologyKey | None, Field(
            description="Ontology key or list. None = all 18. limit/offset "
            "apply per ontology.",
        )] = None,
        summary: SummaryParam = False,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
        level: Annotated[int | None, Field(
            description="Hierarchy level filter (0 = broadest). "
            "See docs://guide/conventions for the level convention.",
            ge=0,
        )] = None,
        tree: Annotated[str | None, Field(
            description="BRITE tree name filter (e.g. 'transporters'). Applies to "
            "'brite' only; raises if 'brite' is not in the ontology set. See "
            "docs://guide/conventions for the BRITE-tree scoping rule.",
        )] = None,
        informative_only: InformativeOnlyParam = False,
        verbose: VerboseParam = False,
        interpro_type: Annotated[_INTERPRO_TYPES | None, Field(
            description="Restrict to this InterPro entry type. Applies to "
                        "'interpro' only; raises if 'interpro' is not in the set.",
        )] = None,
        module_type: ModuleTypeParam = None,
        min_gene_count: Annotated[int | None, Field(
            description="Keep terms with gene_count >= this (subtree organism_gene_count "
                        "when `organism` is set). Works in search and browse mode.",
            ge=0,
        )] = None,
        organism: OrganismSingleParam = None,
    ) -> SearchOntologyResponse:
        """Search (Lucene over term names) or browse (omit search_text: terms by gene_count) across one or many of the 18 ontologies.

        Use to find term IDs or size an ontology; a term's hierarchy and bridges are `ontology_term_details`, its genes `genes_by_ontology`.
        Filters: search_text, ontology, level, tree, interpro_type, min_gene_count, organism, informative_only.
        Returns: mode, by_ontology, by_level, score stats, skipped_ontologies; one row = one term. Counts are subtree-scoped; limit / offset apply per ontology.
        docs://tools/search_ontology and docs://ontologies/{key}; summary=True first.
        """
        await ctx.info(f"search_ontology search_text={search_text!r} ontology={ontology}")
        try:
            conn = _conn(ctx)
            data = api.search_ontology(
                search_text, ontology, summary=summary,
                limit=limit, offset=offset,
                level=level, tree=tree,
                informative_only=informative_only,
                verbose=verbose,
                interpro_type=interpro_type,
                module_type=module_type,
                min_gene_count=min_gene_count,
                organism=organism,
                conn=conn,
            )
            results = [SearchOntologyResult(**r) for r in data["results"]]
            response = SearchOntologyResponse(**{**data, "results": results})
            for w in response.warnings:
                await ctx.warning(w)
            if response.skipped_ontologies:
                await ctx.warning(
                    f"skipped_ontologies: {response.skipped_ontologies}")
            return response
        except ValueError as e:
            await ctx.warning(f"search_ontology error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"search_ontology unexpected error: {e}")
            raise ToolError(f"Error in search_ontology: {e}")

    # --- ontology_term_details ---

    class OntologyTermRef(BaseModel):
        id: str = Field(description="Term ID (e.g. 'tcdb:3.A')")
        name: str | None = Field(default=None, description="Term name")
        level: int | None = Field(default=None,
            description="Hierarchy level of this term (0 = broadest)")

    class OntologyTermLink(SparseRow):
        rel: str = Field(description="Bridge edge type (e.g. 'Tcdb_family_has_pfam_domain')")
        link_kind: Literal["composition", "membership", "router"] = Field(
            description="'composition' (source term is built from target), "
                        "'membership' (source belongs to target), 'router' "
                        "(recall-biased cross-reference — never a function assignment).")
        target_id: str = Field(description="Target term ID (e.g. 'pfam:PF00005')")
        target_ontology: str = Field(description="Target ontology key (e.g. 'pfam')")
        target_name: str | None = Field(default=None, description="Target term name")
        props: dict | None = Field(default=None,
            description="Edge properties (verbose only; key absent in compact rows): "
                        "curated_tcids, member_id_count, router_ambiguous (InterPro "
                        "router links).")

    class OntologyTermGenesByOrganism(BaseModel):
        organism: str = Field(description="Organism preferred_name")
        gene_count: int = Field(description="Genes reaching this term (subtree) in this organism")

    class OntologyTermDetailsRow(SparseRow):
        term_id: str = Field(description="Term ID as given (e.g. 'tcdb:3.A.1')")
        ontology: str = Field(
            description="Ontology key derived from the node label (e.g. 'tcdb'; "
                        "PfamClan -> 'pfam'). See docs://ontologies/{key} for how to "
                        "read this ontology.")
        label: str = Field(description="Neo4j node label (e.g. 'TcdbFamily')")
        name: str | None = Field(default=None, description="Term name")
        description: str | None = Field(default=None,
            description="Term description / definition (null when the ontology has none)")
        level: int | None = Field(default=None,
            description="Hierarchy level (0 = broadest); null on flat ontologies")
        level_kind: str | None = Field(default=None,
            description="What `level` measures, e.g. 'depth', 'tc_family'")
        is_informative: bool | None = Field(default=None,
            description="True iff term is not flagged is_uninformative")
        gene_count: int | None = Field(default=None,
            description="Subtree gene count across all organisms (precomputed)")
        organism_count: int | None = Field(default=None,
            description="Distinct organisms reaching this term (precomputed)")
        direct_gene_count: int | None = Field(default=None,
            description="Genes annotated directly to this term, excluding descendants "
                        "(sparse: hierarchical ontologies)")
        organism_gene_count: int | None = Field(default=None,
            description="Genes of `organism` in this term's SUBTREE (term + descendants; "
                        "same scope as gene_count and as search_ontology."
                        "organism_gene_count). Only when organism set.")
        # term_details_compact — per-ontology native columns (sparse: strip rule)
        code: str | None = Field(default=None,
            description="Category code (sparse: cog_category, cyanorak_role, tigr_role)")
        short_name: str | None = Field(default=None,
            description="Pfam short name, e.g. 'ABC_tran' (sparse: pfam)")
        tree: str | None = Field(default=None, description="BRITE tree name (sparse: brite)")
        tree_code: str | None = Field(default=None, description="BRITE tree code (sparse: brite)")
        tcdb_id: str | None = Field(default=None, description="Bare TC number, e.g. '3.A.1' (sparse: tcdb)")
        tc_class_id: str | None = Field(default=None, description="Parent TC class, e.g. '3.A' (sparse: tcdb)")
        member_count: int | None = Field(default=None,
            description="Child/member term count (sparse: tcdb, interpro, merops)")
        superfamily: str | None = Field(default=None, description="TCDB's own superfamily label, copied as is; unreliable for whole groups (ABC 3.A.1 nodes read ArsA) (sparse: tcdb)")
        tcdb_substrate_count: int | None = Field(default=None,
            description="Distinct substrates curated under this TCDB node, any level (sparse: tcdb). Substrate edges leave tc_system nodes only.")
        direction: str | None = Field(default=None,
            description="TCDB-stated transport direction: 'uptake' / 'export' / 'unknown' (sparse: tcdb). Conservative: only tc_system nodes and the ABC uptake subfamilies (3.A.1.1-99) carry one; families read 'unknown'.")
        direction_basis: str | None = Field(default=None,
            description="How the TCDB direction was assigned: 'abc_numbering' (ABC uptake range, uptake only) or 'tcdb_name' (a system's own name) (sparse: tcdb; absent when unstated)")
        proteins: str | None = Field(default=None,
            description="TCDB's protein list for a tc_system: gene symbols, accessions, source organism, joined by '; ' (e.g. 'UrtA (R); UrtB (M)') (sparse: tcdb systems)")
        metabolite_count: int | None = Field(default=None,
            description="Distinct metabolites attached (sparse: KEGG pathway chemistry)")
        reaction_count: int | None = Field(default=None,
            description="Reactions mapped to this KEGG pathway (sparse: kegg pathway terms)")
        cazy_id: str | None = Field(default=None, description="CAZy family ID (sparse: cazy)")
        psortb_id: str | None = Field(default=None, description="PSORTb localization ID (sparse: subcellular_localization)")
        signalp_id: str | None = Field(default=None, description="SignalP type ID (sparse: signal_peptide_type)")
        interpro_id: str | None = Field(default=None, description="Bare InterPro accession (sparse: interpro)")
        interpro_type: str | None = Field(default=None,
            description="InterPro entry type, e.g. 'FAMILY', 'DOMAIN' (sparse: interpro)")
        module_type: str | None = Field(default=None,
            description="KEGG module type: 'pathway' (a route) or 'signature' (a marker set). kegg_module only.")
        module_id: str | None = Field(default=None,
            description="Bare KEGG module ID, e.g. 'M00531' (sparse: kegg_module modules, level 3).")
        step_count: int | None = Field(default=None,
            description="Steps in the KEGG module definition (sparse: kegg_module modules, level 3).")
        definition: str | None = Field(default=None,
            description="KEGG module definition over KOs: top-level space = next step, space inside () = all of, ',' = alternatives, '+' = complex subunits, '-K' = optional (sparse: modules, level 3).")
        complete_organism_count: int | None = Field(default=None,
            description="Organisms whose module edge is 'complete' (sparse: kegg_module). Differs from organism_count, which counts organisms with any gene reaching the module via the KO bridge.")
        organism_module_status: str | None = Field(default=None,
            description="`organism`'s completeness band for this module ('complete', 'one_step_missing', 'two_steps_missing', 'partial'); null = no step covered in that organism (no edge). Only on level-3 kegg_module rows with organism set.")
        organism_steps_present: int | None = Field(default=None,
            description="Module steps covered in `organism` (KO or EC fallback); null = no step covered. Only on level-3 kegg_module rows with organism set. Full detail: kegg_module_completeness.")
        ncbifam_family_count: int | None = Field(default=None,
            description="NCBIfam families whose router link points at this TIGR role (sparse: tigr_role). A router, not gene evidence.")
        ncbifam_id: str | None = Field(default=None, description="Bare NCBIfam accession (sparse: ncbifam)")
        family_type: str | None = Field(default=None,
            description="NCBIfam family type, e.g. 'equivalog' (sparse: ncbifam)")
        gene_symbol: str | None = Field(default=None, description="NCBIfam gene symbol (sparse: ncbifam)")
        merops_id: str | None = Field(default=None, description="Bare MEROPS family ID, e.g. 'S14' (sparse: merops)")
        family_class: str | None = Field(default=None, description="MEROPS family class ('peptidase' or 'inhibitor'; sparse: merops)")
        catalytic_type: str | None = Field(default=None, description="MEROPS catalytic type, e.g. 'serine', 'metallo' (sparse: merops)")
        peptidase_gene_count: int | None = Field(default=None,
            description="Genes with a 'peptidase' call on this family (sparse: merops)")
        peptidase_organism_count: int | None = Field(default=None,
            description="Organisms with a 'peptidase' call on this family (sparse: merops)")
        cleavage_summary: str | None = Field(default=None,
            description="MEROPS cleavage-specificity summary (sparse: merops)")
        cleavage_p1_residues: list[str] | str | None = Field(default=None,
            description="MEROPS preferred P1 residues (sparse: merops)")
        known_cleavage_count: int | None = Field(default=None,
            description="Known cleavage sites recorded for this family (sparse: merops)")
        # hierarchy + bridges
        parents: list[OntologyTermRef] = Field(default_factory=list,
            description="Direct parent terms ({id, name, level}); [] on roots / flat ontologies")
        children: list[OntologyTermRef] = Field(default_factory=list,
            description="Direct child terms ({id, name, level}), capped at 50 — see children_total")
        children_total: int = Field(default=0, description="Total direct children (uncapped)")
        children_truncated: bool = Field(default=False,
            description="True when children_total > len(children)")
        links_out: list[OntologyTermLink] = Field(default_factory=list,
            description="Forward-only cross-ontology bridges "
                        "({rel, link_kind, target_id, target_ontology, target_name}); "
                        "filtered by link_kinds")
        # verbose only
        properties: dict | None = Field(default=None,
            description="Every node property (verbose only)")
        genes_by_organism: list[OntologyTermGenesByOrganism] | None = Field(default=None,
            description="Subtree gene count per organism (verbose only; scoped to `organism` when set)")

    class OntologyTermDetailsByOntology(BaseModel):
        ontology: str = Field(description="Ontology key (e.g. 'tcdb')")
        count: int = Field(description="Found terms from this ontology")

    class OntologyTermDetailsByLinkKind(BaseModel):
        link_kind: str = Field(description="'composition' / 'membership' / 'router'")
        count: int = Field(description="links_out entries of this kind (across returned rows)")

    class OntologyTermDetailsResponse(BaseModel):
        total_matching: int = Field(description="Term IDs found in the KG (e.g. 5)")
        returned: int = Field(description="Rows in this response (after limit/offset)")
        offset: int = Field(default=0, description="Offset into the found rows")
        truncated: bool = Field(description="True if total_matching > offset + returned")
        not_found: list[str] = Field(default_factory=list,
            description="Input term IDs with no node in the KG")
        by_ontology: list[OntologyTermDetailsByOntology] = Field(default_factory=list,
            description="Found terms per ontology")
        links_out_total: int = Field(default=0,
            description="Total links_out entries across returned rows")
        by_link_kind: list[OntologyTermDetailsByLinkKind] = Field(default_factory=list,
            description="links_out entries per link_kind")
        resolved_aliases: dict[str, list[str]] = Field(default_factory=dict,
            description="Bare term_ids (e.g. 'ko00910', 'GO:0006979') coerced to canonical CURIEs, {input: [canonical]}. Empty when none were coerced.")
        warnings: list[str] = Field(default_factory=list,
            description="Auto-warnings (reserved for future use; always empty)")
        results: list[OntologyTermDetailsRow] = Field(default_factory=list,
            description="One row per found term, in input order")

    @mcp.tool(
        tags={"ontology"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def ontology_term_details(
        ctx: Context,
        term_ids: Annotated[list[str], Field(
            description="Self-prefixed term IDs, any ontology mix (e.g. 'go:0006979', "
                        "'tcdb:3.A.1', 'interpro:IPR000362', 'pfam:PF00005', "
                        "'kegg.pathway:ko00010'). Rows return in input order. Bare "
                        "ids accepted (e.g. 'ko00910', 'GO:0006979') — see `resolved_aliases`.",
        )],
        organism: OrganismSingleParam = None,
        link_kinds: Annotated[list[Literal["composition", "membership", "router"]] | None, Field(
            description="Keep links_out of these kinds (None: all): 'composition' = built from "
                        "target (tcdb -> pfam/go, merops -> pfam); 'membership' = member of "
                        "(pfam/ncbifam -> interpro, kegg -> brite); 'router' = recall-biased "
                        "(interpro -> ec/cazy, ncbifam -> tigr.role).",
        )] = None,
        verbose: VerboseParam = False,
        limit: LimitParam = 50,
        offset: OffsetParam = 0,
    ) -> OntologyTermDetailsResponse:
        """Batch term lookup across the 18 ontologies — name, level, informativeness, gene and organism counts, parents, children, forward-only cross-ontology bridges.

        Use when you already hold self-prefixed term IDs; to find IDs use `search_ontology`, for the member genes `genes_by_ontology`.
        Filters: term_ids, organism, link_kinds.
        Returns: by_ontology, by_link_kind, links_out_total, not_found; one row = one term with parents[], children[], links_out[] (composition / membership / recall-biased router).
        docs://tools/ontology_term_details; per-ontology semantics docs://ontologies/{key}.
        """
        await ctx.info(
            f"ontology_term_details term_ids={len(term_ids)} organism={organism} "
            f"link_kinds={link_kinds} verbose={verbose}")
        if not term_ids:
            raise ToolError("term_ids must not be empty.")
        try:
            conn = _conn(ctx)
            data = api.ontology_term_details(
                term_ids=term_ids, organism=organism, link_kinds=link_kinds,
                verbose=verbose, limit=limit, offset=offset, conn=conn,
            )
            results = [OntologyTermDetailsRow(**r) for r in data["results"]]
            response = OntologyTermDetailsResponse(**{**data, "results": results})
            for w in response.warnings:
                await ctx.warning(w)
            if response.not_found:
                await ctx.warning(
                    f"{len(response.not_found)} term_ids not_found: "
                    f"{response.not_found[:5]}")
            await ctx.info(
                f"Returning {response.returned}/{response.total_matching} terms, "
                f"{response.links_out_total} links_out")
            return response
        except ValueError as e:
            await ctx.warning(f"ontology_term_details error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"ontology_term_details unexpected error: {e}")
            raise ToolError(f"Error in ontology_term_details: {e}")

    # --- kegg_module_completeness ---

    class KeggModuleCompletenessRow(SparseRow):
        organism_name: str = Field(
            description="Organism (e.g. 'Prochlorococcus MIT9313').")
        module_id: str = Field(
            description="KEGG module ID (e.g. 'kegg.module:M00531').")
        module_name: str | None = Field(default=None,
            description="Module name (e.g. 'Assimilatory nitrate reduction, nitrate => ammonia').")
        module_type: str | None = Field(default=None,
            description="'pathway' (a route) or 'signature' (a marker set).")
        module_class: str | None = Field(default=None,
            description="Level-1 module class name (e.g. 'Energy metabolism').")
        status: str = Field(
            description="Completeness band: 'complete', 'one_step_missing', 'two_steps_missing', 'partial'. 'complete' = every step has an annotated gene (KO or EC fallback), not that the route is shown to run.")
        steps_total: int | None = Field(default=None,
            description="Steps in the module (optional '--' steps excluded).")
        steps_present: int | None = Field(default=None,
            description="Steps covered in this organism, by KO or EC fallback.")
        steps_present_via_ec: int | None = Field(default=None,
            description="Of steps_present, covered only through EC; KO-covered = steps_present - steps_present_via_ec.")
        missing_step_indices: list[int] = Field(default_factory=list,
            description="1-based indices of uncovered steps; [] when complete.")
        missing_kos: list[str] = Field(default_factory=list,
            description="Every KO named in the missing steps, bare as stored (e.g. ['K00367','K00372','K10534']); prefix 'kegg.orthology:' to chain. One KO may not complete a step ('+' complexes need all subunits).")
        # verbose only
        module_subclass: str | None = Field(default=None,
            description="Level-2 subclass name (e.g. 'Nitrogen metabolism') (verbose only).")
        definition: str | None = Field(default=None,
            description="Module KO formula: space = next step, ',' = alternatives, '+' = complex subunits (verbose only).")
        missing_step_definitions: list[str] | None = Field(default=None,
            description="Formula of each missing step, parallel to missing_step_indices (e.g. ['(K00367,K10534,K00372+K00360)']) (verbose only).")
        ec_filled_step_indices: list[int] | None = Field(default=None,
            description="Steps covered only through EC; [] when none (verbose only).")
        ec_genes: list[str] | None = Field(default=None,
            description="Locus tag filling each EC step, parallel to ec_filled_step_indices; a module ID ('M#####') = a module-reference step completed via EC; [] when none (verbose only).")

    class KmcStatusCount(BaseModel):
        status: str = Field(description="Completeness band (e.g. 'complete').")
        count: int = Field(description="Rows in this band after filters (e.g. 56).")

    class KmcByClass(BaseModel):
        class_id: str = Field(
            description="Level-1 module class ID (e.g. 'kegg.module:pathway_modules.energy_metabolism').")
        class_name: str = Field(description="Class name (e.g. 'Energy metabolism').")
        module_count: int = Field(description="Modules in scope under this class.")
        complete: int = Field(default=0, description="Rows with status 'complete' (after filters).")
        one_step_missing: int = Field(default=0, description="Rows with status 'one_step_missing' (after filters).")
        two_steps_missing: int = Field(default=0, description="Rows with status 'two_steps_missing' (after filters).")
        partial: int = Field(default=0, description="Rows with status 'partial' (after filters).")
        no_edge: int = Field(default=0,
            description="(organism, module) pairs under this class with no step covered; independent of status.")

    class KmcTopOrganism(BaseModel):
        organism_name: str = Field(description="Organism (e.g. 'Prochlorococcus MED4').")
        complete: int = Field(default=0, description="Modules 'complete' in this organism (after filters).")
        one_step_missing: int = Field(default=0, description="Modules 'one_step_missing' (after filters).")
        two_steps_missing: int = Field(default=0, description="Modules 'two_steps_missing' (after filters).")
        partial: int = Field(default=0, description="Modules 'partial' (after filters).")
        no_edge: int = Field(default=0,
            description="Modules in scope with no step covered in this organism; independent of status.")

    class KmcTopModule(SparseRow):
        module_id: str = Field(description="KEGG module ID (e.g. 'kegg.module:M00531').")
        module_name: str | None = Field(default=None,
            description="Module name (e.g. 'Assimilatory nitrate reduction, nitrate => ammonia').")
        module_type: str | None = Field(default=None, description="'pathway' or 'signature'.")
        complete: int = Field(default=0, description="Organisms with the module 'complete' (after filters).")
        one_step_missing: int = Field(default=0, description="Organisms at 'one_step_missing' (after filters).")
        two_steps_missing: int = Field(default=0, description="Organisms at 'two_steps_missing' (after filters).")
        partial: int = Field(default=0, description="Organisms at 'partial' (after filters).")
        no_edge: int = Field(default=0,
            description="Organisms in scope with no step of this module covered; independent of status.")
        organisms_without_edge: list[str] | None = Field(default=None,
            description="Names of organisms in scope with no step covered (sorted); present only when modules_in_scope <= 3.")

    class KeggModuleCompletenessResponse(BaseModel):
        total_entries: int = Field(description="All organism-module completeness edges in the KG.")
        total_matching: int = Field(description="Rows matching every filter.")
        returned: int = Field(description="Rows in this response.")
        truncated: bool = Field(description="True when total_matching > offset + returned.")
        offset: int = Field(default=0, description="Offset into the matching rows.")
        organism_name: str | None = Field(default=None,
            description="The organism when exactly one is in scope (e.g. 'Prochlorococcus MED4'); null otherwise.")
        organisms_in_scope: int = Field(default=0, description="Organisms the call covers after resolution.")
        modules_in_scope: int = Field(default=0,
            description="Level-3 modules the call covers after module_ids expansion and module_type.")
        by_status: list[KmcStatusCount] = Field(default_factory=list,
            description="Rows per band, all four bands in band order (after filters).")
        no_edge_count: int = Field(default=0,
            description="(organism, module) pairs in scope with no step covered (no row); independent of status.")
        by_class: list[KmcByClass] = Field(default_factory=list,
            description="Complete breakdown per level-1 class with a module in scope: module_count, band counts, no_edge.")
        top_organisms: list[KmcTopOrganism] = Field(default_factory=list,
            description="Organisms in scope sorted by complete desc, capped at 20 — compare length with organisms_in_scope; page rows for the full table.")
        top_modules: list[KmcTopModule] = Field(default_factory=list,
            description="Modules in scope sorted by complete desc, capped at 20 — compare length with modules_in_scope; organisms_without_edge only when modules_in_scope <= 3.")
        not_found_modules: list[str] = Field(default_factory=list,
            description="Input module_ids with no KEGG module node.")
        not_matched_modules: list[str] = Field(default_factory=list,
            description="Input module_ids that exist but yield no module under module_type (set module_type='signature' or None).")
        not_found_organisms: list[str] = Field(default_factory=list,
            description="Organism list entries matching no organism.")
        warnings: list[str] = Field(default_factory=list, description="Advisory messages (e.g. not_matched_modules fix).")
        results: list[KeggModuleCompletenessRow] = Field(default_factory=list,
            description="One row per (organism, module) with at least one step covered; sorted module_id, band, organism_name.")

    @mcp.tool(
        tags={"kegg", "modules", "organism", "metabolism"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False},
    )
    async def kegg_module_completeness(
        ctx: Context,
        organism: OrganismScopeParam = None,
        module_ids: Annotated[list[str] | None, Field(
            description="KEGG module IDs (e.g. 'kegg.module:M00531'; bare 'M00531' accepted). A class, subclass or type ID expands to every module under it. None = all modules.",
        )] = None,
        status: Annotated[list[Literal["complete", "one_step_missing", "two_steps_missing", "partial"]] | None, Field(
            description="Keep rows in these bands. Filters rows and band counts, never the no-edge counts. Values: list_filter_values with filter_type kegg_module_status.",
        )] = None,
        module_type: Annotated[Literal["pathway", "signature"] | None, Field(
            description="'pathway' (default; routes) or 'signature' (marker sets such as drug resistance); None = both.",
        )] = "pathway",
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 50,
        offset: OffsetParam = 0,
    ) -> KeggModuleCompletenessResponse:
        """Report how complete each KEGG module is per organism (KEGG Mapper bands; KO + EC); rows = organism x module, a step covered.

        Use for what a strain can run or lacks; 'complete' = every step annotated, not shown to run; no edge != no genes.
        Filters: organism, module_ids (classes expand), status, module_type.
        Returns: by_status, by_class, top_organisms, top_modules (cap 20), no_edge_count; one row = (organism, module, status, missing_kos).
        docs://tools/kegg_module_completeness. Routing: missing_kos to genes_by_function; genes: genes_by_ontology(ontology='kegg_module', min_gene_set_size=1).
        """
        await ctx.info(
            f"kegg_module_completeness organism={organism} "
            f"module_ids_count={len(module_ids) if module_ids else 0} "
            f"status={status} module_type={module_type} summary={summary}")
        try:
            conn = _conn(ctx)
            data = api.kegg_module_completeness(
                organism=organism, module_ids=module_ids, status=status,
                module_type=module_type, summary=summary, verbose=verbose,
                limit=limit, offset=offset, conn=conn,
            )
            response = KeggModuleCompletenessResponse(**data)
            for w in response.warnings:
                await ctx.warning(w)
            if response.not_found_modules:
                await ctx.warning(
                    f"{len(response.not_found_modules)} module_ids not_found: "
                    f"{response.not_found_modules[:5]}")
            if response.not_found_organisms:
                await ctx.warning(
                    f"{len(response.not_found_organisms)} organisms not_found: "
                    f"{response.not_found_organisms[:5]}")
            await ctx.info(
                f"Returning {response.returned}/{response.total_matching} rows")
            return response
        except ValueError as e:
            await ctx.warning(f"kegg_module_completeness error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"kegg_module_completeness unexpected error: {e}")
            raise ToolError(f"Error in kegg_module_completeness: {e}")

    # --- genes_by_ontology ---

    class GenesByOntologyResult(SparseRow):
        locus_tag: str = Field(description="Gene locus tag (e.g. 'PMM0001')")
        organism_name: str | None = Field(default=None,
            description="Organism of this gene (e.g. 'Prochlorococcus MED4'). On every row; rows sort by organism_name, term_id, locus_tag.")
        gene_name: str | None = Field(default=None,
            description="Gene name (e.g. 'dnaN')")
        product: str | None = Field(default=None,
            description="Gene product (e.g. 'DNA polymerase III, beta subunit')")
        gene_category: str | None = Field(default=None,
            description="Functional category (e.g. 'Replication and repair')")
        term_id: str = Field(description="Ontology term ID (e.g. 'go:0050896')")
        term_name: str = Field(description="Term name (e.g. 'response to stimulus')")
        level: int = Field(description="Hierarchy level of this term (0 = broadest)")
        is_informative: bool = Field(description="True iff term is not flagged is_uninformative (positive framing; coerced from sparse '<term>.is_uninformative' KG flag)")
        tree: str | None = Field(default=None, description="BRITE tree name (sparse: BRITE only)")
        tree_code: str | None = Field(default=None, description="BRITE tree code (sparse: BRITE only)")
        # Edge-prop columns (sparse — only set when matching ontology)
        localization_score: float | None = Field(default=None,
            description="PSORTb confidence score (sparse: only set when "
                        "ontology='subcellular_localization'). Range 7.5–10.0.")
        signal_peptide_probability: float | None = Field(default=None,
            description="SignalP winning-class probability (sparse: only set "
                        "when ontology='signal_peptide_type'). Range 0–1.")
        signal_peptide_cleavage_site: int | None = Field(default=None,
            description="SignalP-predicted cleavage residue position (sparse: "
                        "only set when ontology='signal_peptide_type'; absent "
                        "when SignalP reports no cleavage site).")
        signal_peptide_cleavage_probability: float | None = Field(default=None,
            description="SignalP cleavage-site probability (sparse: only set "
                        "when ontology='signal_peptide_type' and cleavage_site "
                        "present).")
        # Trust surface — compact (sparse: strip-non-applicable, owner keeps
        # owned-but-null). See docs://analysis/annotation_evidence.
        evidence: str | None = Field(default=None,
            description="Compact trust ladder value (read it as-is; rung "
                        "assignment is per ontology — see "
                        "docs://analysis/annotation_evidence). Present on the "
                        "15 functional-edge ontologies; null on PSORTb/SignalP.")
        call_class: str | None = Field(default=None,
            description="MEROPS peptidase call (sparse: merops only). "
                        "'nonpeptidase_homolog' rows are catalytically dead.")
        tcdb_call: str | None = Field(default=None,
            description="TCDB call kind of the row's representative edge "
                        "(precedence diamond_best_hit > diamond_tier > eggnog, "
                        "then identity). Sparse: tcdb only.")
        tcdb_gate: str | None = Field(default=None,
            description="KG gate of the representative TCDB edge: 'direct' / "
                        "'annotated' (default rows) or 'below_gate' (only with "
                        "include_weak_tcdb_hits=True). Sparse: tcdb only.")
        tcdb_calls: list[str] | None = Field(default=None,
            description="TCDB call kinds on the gene's gated edges along the "
                        "term's lineage, in precedence order. The two diamond "
                        "kinds are one run; eggnog + diamond = independent "
                        "agreement. Sparse: tcdb only.")
        interpro_type: str | None = Field(default=None,
            description="InterPro entry type (sparse: interpro only), e.g. "
                        "'DOMAIN', 'FAMILY', 'HOMOLOGOUS_SUPERFAMILY'.")
        module_type: str | None = Field(default=None,
            description="KEGG module type: 'pathway' (a route) or 'signature' (a marker set). kegg_module only.")
        # Trust surface — verbose axes + native detail (never a cross-ontology
        # comparison; rank within one ontology only).
        sources: list[str] | None = Field(default=None,
            description="Provenance tags on this edge (verbose only; sparse "
                        "outside the 15 functional-edge ontologies), e.g. ['eggnog'].")
        evidence_score: float | None = Field(default=None,
            description="Composite trust score in [0,1] (verbose only; sparse: "
                        "go_bp/mf/cc, ec, pfam, cazy, merops).")
        tier: int | None = Field(default=None,
            description="Diamond tier 1-3 (verbose only; sparse: tcdb, merops). "
                        "TCDB: consensus tier on diamond_tier, identity band on "
                        "diamond_best_hit, null on eggnog; never compare across "
                        "kinds or ontologies.")
        confidence_score: float | None = Field(default=None,
            description="Native rank score (verbose only; sparse: merops only).")
        pfam_support: str | None = Field(default=None,
            description="Pfam-domain corroboration detail (verbose only; sparse: merops only).")
        identity: float | None = Field(default=None,
            description="Alignment percent identity (verbose only; sparse: tcdb, merops).")
        qcov: float | None = Field(default=None,
            description="Query coverage, percent (verbose only; sparse: tcdb, merops).")
        evalue: float | None = Field(default=None,
            description="Alignment e-value (verbose only; sparse: tcdb, merops, interpro, ncbifam). Never a filter cutoff.")
        consensus_n: int | None = Field(default=None,
            description="Number of corroborating calls in consensus (verbose only; sparse: merops only).")
        tcdb_scov: float | None = Field(default=None,
            description="TCDB diamond subject coverage, percent (verbose only; "
                        "sparse: tcdb diamond edges).")
        tcdb_best_hit_rank: int | None = Field(default=None,
            description="Rank of this TCDB best hit among the gene's hits (edge "
                        "`rank`; 1 = top). Not a row rank (verbose only; sparse: "
                        "tcdb diamond_best_hit edges).")
        tcdb_bitscore: float | None = Field(default=None,
            description="TCDB diamond best-hit bit score (verbose only; sparse: "
                        "tcdb diamond_best_hit edges).")
        tcdb_bitscore_ratio: float | None = Field(default=None,
            description="TCDB best-hit bit score relative to the top hit (verbose "
                        "only; sparse: tcdb diamond_best_hit edges).")
        best_hit_kind: str | None = Field(default=None,
            description="MEROPS best-hit classification (verbose only; sparse: merops only).")
        best_hit_id: str | None = Field(default=None,
            description="MEROPS best-hit identifier (verbose only; sparse: merops only).")
        libraries: list[str] | None = Field(default=None,
            description="InterPro member-database libraries backing this match (verbose only; sparse: interpro only).")
        evalue_library: str | None = Field(default=None,
            description="InterPro per-library e-value detail (verbose only; sparse: interpro only).")
        match_count: int | None = Field(default=None,
            description="InterPro match-segment count (verbose only; sparse: interpro only).")
        start: int | None = Field(default=None,
            description="Match start coordinate (verbose only; sparse: interpro, ncbifam).")
        end: int | None = Field(default=None,
            description="Match end coordinate (verbose only; sparse: interpro, ncbifam).")
        bit_score: float | None = Field(default=None,
            description="NCBIfam alignment bit score (verbose only; sparse: ncbifam only).")
        # verbose only
        function_description: str | None = Field(default=None,
            description="Curated functional description (verbose only)")
        level_is_best_effort: bool | None = Field(default=None,
            description="True when GO term's level is best-effort min-path "
                        "(sparse: absent for non-GO or non-best-effort; "
                        "verbose only)")

    class OntologyCategoryBreakdown(BaseModel):
        category: str = Field(description="gene_category value (e.g. 'Replication and repair')")
        count: int = Field(description="Distinct gene count (e.g. 101)")

    class OntologyLevelBreakdown(BaseModel):
        level: int = Field(description="Hierarchy level (e.g. 1)")
        n_terms: int = Field(description="Distinct terms at this level")
        n_genes: int = Field(description="Distinct genes reached via this level")
        row_count: int = Field(description="(gene × term) rows at this level")

    class OntologyTermBreakdown(BaseModel):
        term_id: str = Field(description="Term ID (e.g. 'go:0050896')")
        term_name: str = Field(description="Term name (e.g. 'response to stimulus')")
        count: int = Field(description="Distinct gene count, summed across organisms (e.g. 152)")
        organism_count: int = Field(default=1,
            description="Organisms with at least one gene under this term (e.g. 2)")
        is_informative: bool = Field(
            description="True iff term is not flagged is_uninformative")

    class GboOrganismBreakdown(BaseModel):
        organism_name: str = Field(description="Organism (e.g. 'Prochlorococcus MED4')")
        gene_count: int = Field(description="Distinct genes of this organism in the result (e.g. 2)")
        term_count: int = Field(description="Distinct terms reached by this organism's genes (e.g. 1)")
        row_count: int = Field(description="(gene × term) rows for this organism; sums to total_matching")

    class GenesByOntologyResponse(BaseModel):
        ontology: str = Field(description="Echo of input ontology (e.g. 'go_bp')")
        organism_name: str | None = Field(default=None,
            description="The organism when exactly one is in scope (a string, or a list that resolves to one organism); None when several or all organisms are in scope")
        by_organism: list[GboOrganismBreakdown] = Field(default_factory=list,
            description="Per-organism counts for organisms with at least one row, sorted gene_count desc then name")
        organisms_without_genes: list[str] = Field(default_factory=list,
            description="Organisms in scope with no matching row, sorted by name (presence answer: these genomes lack the term). Can be long when organism is omitted.")
        not_found_organisms: list[str] = Field(default_factory=list,
            description="organism list entries that matched no organism. Always [] for a single string or None.")
        total_matching: int = Field(description="(gene × term) row count matching all filters")
        total_genes: int = Field(description="Distinct genes across results")
        total_terms: int = Field(description="Distinct terms emitted")
        total_categories: int = Field(description="Distinct gene_category values")
        genes_per_term_min: int = Field(description="Fewest genes in any surviving (term, organism) gene set")
        genes_per_term_median: float = Field(description="Median genes per (term, organism) gene set")
        genes_per_term_max: int = Field(description="Most genes in any surviving (term, organism) gene set")
        terms_per_gene_min: int = Field(description="Fewest terms for any gene")
        terms_per_gene_median: float = Field(description="Median terms per gene")
        terms_per_gene_max: int = Field(description="Most terms for any gene")
        by_category: list[OntologyCategoryBreakdown] = Field(
            description="Distinct-gene counts per gene_category, sorted desc")
        by_level: list[OntologyLevelBreakdown] = Field(
            description="Per-level summary, sorted by level asc")
        top_terms: list[OntologyTermBreakdown] = Field(
            description="Top 5 terms by distinct-gene count, tie-break term_id asc")
        n_best_effort_terms: int = Field(
            description="Distinct best-effort terms (GO-only marker; 0 for other ontologies)")
        not_found: list[str] = Field(default_factory=list,
            description="Input term_ids absent from the KG entirely")
        wrong_ontology: list[str] = Field(default_factory=list,
            description="Input term_ids present but in a different ontology label")
        wrong_level: list[str] = Field(default_factory=list,
            description="Input term_ids in the ontology but at wrong level (only when level + term_ids both set)")
        filtered_out: list[str] = Field(default_factory=list,
            description="Input term_ids valid but outside [min, max]_gene_set_size")
        size_filtered_terms: int = Field(default=0,
            description="(Term, organism) gene sets passing every other filter but outside min/max_gene_set_size, dropped. >0 adds a warning while either bound is still the default; to enumerate all pass min_gene_set_size=1 and a large max_gene_set_size (e.g. 100000; Python also accepts None).")
        size_filtered_genes: int = Field(default=0,
            description="Genes found only in size-dropped terms (missing from total_genes).")
        resolved_aliases: dict[str, list[str]] = Field(default_factory=dict,
            description="Bare term_ids (e.g. 'ko00910', 'GO:0006979') coerced to canonical CURIEs, {input: [canonical]}. Empty when none were coerced.")
        returned: int = Field(description="Rows in this response")
        offset: int = Field(default=0, description="Offset into full result set")
        truncated: bool = Field(description="True when total_matching > offset + returned")
        # Trust surface envelope. See docs://analysis/annotation_evidence.
        trust_axes: dict[str, list[str]] = Field(
            default_factory=dict,
            description="Trust axes this ontology carries, e.g. {'tcdb': "
                        "['sources','evidence','tier']} (TCDB has no "
                        "evidence_score).")
        warnings: list[str] = Field(default_factory=list,
            description="Auto-warnings (e.g. nonpeptidase_homolog rows without a call_class filter).")
        filters_applied: dict = Field(default_factory=dict,
            description="Echo of the trust filters that were actually set on this call.")
        skipped_ontologies: list[dict] = Field(default_factory=list,
            description="Always empty here (single ontology); same shape as gene_ontology_terms.skipped_ontologies.")
        by_evidence: list[dict] = Field(default_factory=list,
            description="Rollup of the compact evidence column over every "
                        "matching row, not just the page you are reading.")
        by_tier: list[dict] = Field(default_factory=list,
            description="Rollup of tier over every matching row; carries an "
                        "explicit 'null' bucket. Present in compact mode too, "
                        "where tier itself is not on the row.")
        by_sources: list[dict] = Field(default_factory=list,
            description="Membership counts per source value over every "
                        "matching row.")
        by_call_class: list[dict] = Field(default_factory=list,
            description="Rollup of MEROPS call_class over every matching row "
                        "(merops only).")
        by_tcdb_call: list[dict] = Field(default_factory=list,
            description="Rollup of the representative tcdb_call over every "
                        "matching row (tcdb only); twin of by_call_class.")
        evidence_score_stats: dict | None = Field(default=None,
            description="{min, median, max, n_null} over evidence_score across "
                        "every matching row. None for TCDB (no evidence_score).")
        evidence_score_signals: dict | None = Field(default=None,
            description="Fired ControlledVocabulary signals per edge_type; present only "
                        "when min_evidence_score was set.")
        results: list[GenesByOntologyResult] = Field(
            default_factory=list,
            description="One row per (gene × term) pair")

    @mcp.tool(
        tags={"genes", "ontology", "enrichment"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False},
    )
    async def genes_by_ontology(
        ctx: Context,
        ontology: Annotated[OntologyKey, Field(
            description="Ontology for these term_ids / this level.",
        )],
        organism: OrganismScopeParam = None,
        tree: Annotated[str | None, Field(
            description="BRITE tree name filter (e.g. 'transporters'). Only valid when "
                        "ontology='brite'. See docs://guide/conventions for the BRITE-tree "
                        "scoping rule.",
        )] = None,
        level: Annotated[int | None, Field(
            description="Hierarchy level to roll UP to (0 = broadest). At least one of "
                        "`level` or `term_ids` must be provided. See docs://guide/conventions.",
            ge=0,
        )] = None,
        term_ids: Annotated[list[str] | None, Field(
            description="Ontology term IDs (from search_ontology). "
                        "Without `level`: expand DOWN from each input term. "
                        "With `level`: scope rollup to these level-N terms. "
                        "Bare ids are accepted (e.g. 'ko00910', 'GO:0006979') and "
                        "coerced to canonical (see `resolved_aliases`).",
        )] = None,
        min_gene_set_size: Annotated[int, Field(
            description="Exclude (term, organism) gene sets with fewer genes than this "
                        "(per genome, as `ontology_landscape`). Default 5 applies to a single "
                        "organism only; with a list or all organisms the default means no bound.",
            ge=0,
        )] = api.GENE_SET_SIZE_MIN_DEFAULT,
        max_gene_set_size: Annotated[int, Field(
            description="Exclude (term, organism) gene sets with more genes than this "
                        "(per genome). Default 500 applies to a single organism only; with "
                        "a list or all organisms the default means no bound. 100000 disables.",
            ge=1,
        )] = api.GENE_SET_SIZE_MAX_DEFAULT,
        informative_only: InformativeOnlyParam = False,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        sources: SourcesParam = None,
        evidence: EvidenceParam = None,
        max_tier: MaxTierParam = None,
        min_evidence_score: MinEvidenceScoreParam = None,
        call_class: CallClassParam = None,
        tcdb_call: TcdbCallParam = None,
        interpro_type: Annotated[_INTERPRO_TYPES | None, Field(
            description=(
                "Restrict to this InterPro entry type (e.g. 'DOMAIN', 'FAMILY'). InterPro only; required on interpro enrichment/landscape strata - ranking across mixed entry types is not meaningful."
            ),
        )] = None,
        module_type: ModuleTypeParam = None,
        include_weak_tcdb_hits: Annotated[bool, Field(
            description=(
                "TCDB only: also return one row per weak hit (tcdb_gate='below_gate', diamond only), tagged in tcdb_gate. Adds rows; default rows are unchanged. No-op for other ontologies."
            ),
        )] = False,
        limit: LimitParam = 50,
        offset: OffsetParam = 0,
    ) -> GenesByOntologyResponse:
        """Gene × term pairs for ontology terms in one, several or all organisms (term_ids expand down, level rolls up, both = scoped rollup).

        Use to build TERM2GENE or list a term's genes; for a gene's own annotations use `gene_ontology_terms`, for substrate-anchored TCDB / EC `genes_by_metabolite`.
        Filters: ontology, organism, term_ids, level, tree, min/max_gene_set_size, informative_only, trust filters.
        Returns: by_organism, organisms_without_genes, by_level, top_terms, trust rollups; one row = (locus_tag, organism_name, term_id, evidence).
        docs://tools/genes_by_ontology; summary=True first.
        """
        await ctx.info(
            f"genes_by_ontology ontology={ontology} organism={organism} "
            f"level={level} term_ids_count={len(term_ids) if term_ids else 0}"
        )
        try:
            conn = _conn(ctx)
            data = api.genes_by_ontology(
                ontology=ontology, organism=organism,
                level=level, term_ids=term_ids,
                min_gene_set_size=min_gene_set_size,
                max_gene_set_size=max_gene_set_size,
                informative_only=informative_only,
                summary=summary, verbose=verbose,
                limit=limit, offset=offset,
                tree=tree,
                sources=sources, evidence=evidence,
                max_tier=max_tier, min_evidence_score=min_evidence_score,
                call_class=call_class, tcdb_call=tcdb_call, interpro_type=interpro_type,
                module_type=module_type,
                include_weak_tcdb_hits=include_weak_tcdb_hits,
                conn=conn,
            )
            if data["wrong_ontology"]:
                await ctx.warning(
                    f"genes_by_ontology: {len(data['wrong_ontology'])} "
                    f"term_ids in wrong ontology (see response.wrong_ontology)"
                )
            if data["wrong_level"]:
                await ctx.warning(
                    f"genes_by_ontology: {len(data['wrong_level'])} "
                    f"term_ids at wrong level (see response.wrong_level)"
                )
            if data.get("size_filtered_terms") and api._size_warning_due(
                    min_gene_set_size, max_gene_set_size):
                await ctx.warning(
                    f"genes_by_ontology: {data['size_filtered_terms']} "
                    f"(term, organism) gene sets outside min/max_gene_set_size "
                    f"were dropped "
                    f"(see response.size_filtered_terms)"
                )
            return GenesByOntologyResponse(**data)
        except ValueError as e:
            await ctx.warning(f"genes_by_ontology error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"genes_by_ontology unexpected error: {e}")
            raise ToolError(f"Error in genes_by_ontology: {e}")

    class OntologyTermRow(SparseRow):
        locus_tag: str = Field(description="Gene locus tag (e.g. 'PMM0001')")
        term_id: str = Field(description="Ontology term ID (e.g. 'go:0006260')")
        term_name: str = Field(description="Term name (e.g. 'DNA replication')")
        level: int = Field(description="Hierarchy level of this term (0 = broadest)")
        is_informative: bool = Field(description="True iff term is not flagged is_uninformative (positive framing; coerced from sparse '<term>.is_uninformative' KG flag)")
        ontology_type: str | None = Field(default=None, description="Ontology type when querying all (e.g. 'go_bp')")
        tree: str | None = Field(default=None, description="BRITE tree name (sparse: BRITE only)")
        tree_code: str | None = Field(default=None, description="BRITE tree code (sparse: BRITE only)")
        # Edge-prop columns (sparse — only set when matching ontology)
        localization_score: float | None = Field(default=None,
            description="PSORTb confidence score (sparse: only set when "
                        "ontology='subcellular_localization'). Range 7.5–10.0.")
        signal_peptide_probability: float | None = Field(default=None,
            description="SignalP winning-class probability (sparse: only set "
                        "when ontology='signal_peptide_type'). Range 0–1.")
        signal_peptide_cleavage_site: int | None = Field(default=None,
            description="SignalP-predicted cleavage residue position (sparse: "
                        "only set when ontology='signal_peptide_type'; absent "
                        "when SignalP reports no cleavage site).")
        signal_peptide_cleavage_probability: float | None = Field(default=None,
            description="SignalP cleavage-site probability (sparse: only set "
                        "when ontology='signal_peptide_type' and cleavage_site "
                        "present).")
        # Trust surface — compact + verbose (sparse). See docs://analysis/annotation_evidence.
        evidence: str | None = Field(default=None,
            description="Compact trust ladder value (read it as-is; rung "
                        "assignment is per ontology — see "
                        "docs://analysis/annotation_evidence). Present on the "
                        "15 functional-edge ontologies; null on PSORTb/SignalP.")
        call_class: str | None = Field(default=None,
            description="MEROPS peptidase call (sparse: merops only).")
        tcdb_call: str | None = Field(default=None,
            description="TCDB call kind of the row's representative edge "
                        "(precedence diamond_best_hit > diamond_tier > eggnog, "
                        "then identity). Sparse: tcdb only.")
        tcdb_gate: str | None = Field(default=None,
            description="KG gate of the representative TCDB edge: 'direct' / "
                        "'annotated' (default rows) or 'below_gate' (only with "
                        "include_weak_tcdb_hits=True). Sparse: tcdb only.")
        tcdb_calls: list[str] | None = Field(default=None,
            description="TCDB call kinds on the gene's gated edges along the "
                        "term's lineage, in precedence order. The two diamond "
                        "kinds are one run; eggnog + diamond = independent "
                        "agreement. Sparse: tcdb only.")
        interpro_type: str | None = Field(default=None,
            description="InterPro entry type (sparse: interpro only).")
        module_type: str | None = Field(default=None,
            description="KEGG module type: 'pathway' (a route) or 'signature' (a marker set). kegg_module only.")
        sources: list[str] | None = Field(default=None,
            description="Provenance tags on this edge (verbose only; sparse).")
        evidence_score: float | None = Field(default=None,
            description="Composite trust score in [0,1] (verbose only; sparse).")
        tier: int | None = Field(default=None,
            description="Diamond tier 1-3 (verbose only; sparse: tcdb, merops). TCDB: consensus tier on diamond_tier, identity band on diamond_best_hit, null on eggnog; never compare across kinds or ontologies.")
        confidence_score: float | None = Field(default=None,
            description="Native rank score (verbose only; sparse: merops only).")
        pfam_support: str | None = Field(default=None,
            description="Pfam-domain corroboration detail (verbose only; sparse: merops only).")
        identity: float | None = Field(default=None,
            description="Alignment percent identity (verbose only; sparse: tcdb, merops).")
        qcov: float | None = Field(default=None,
            description="Query coverage, percent (verbose only; sparse: tcdb, merops).")
        evalue: float | None = Field(default=None,
            description="Alignment e-value (verbose only; sparse). Never a filter cutoff.")
        consensus_n: int | None = Field(default=None,
            description="Corroborating-calls count (verbose only; sparse: merops only).")
        tcdb_scov: float | None = Field(default=None,
            description="TCDB diamond subject coverage, percent (verbose only; "
                        "sparse: tcdb diamond edges).")
        tcdb_best_hit_rank: int | None = Field(default=None,
            description="Rank of this TCDB best hit among the gene's hits (edge "
                        "`rank`; 1 = top). Not a row rank (verbose only; sparse: "
                        "tcdb diamond_best_hit edges).")
        tcdb_bitscore: float | None = Field(default=None,
            description="TCDB diamond best-hit bit score (verbose only; sparse: "
                        "tcdb diamond_best_hit edges).")
        tcdb_bitscore_ratio: float | None = Field(default=None,
            description="TCDB best-hit bit score relative to the top hit (verbose "
                        "only; sparse: tcdb diamond_best_hit edges).")
        best_hit_kind: str | None = Field(default=None,
            description="MEROPS best-hit classification (verbose only; sparse: merops only).")
        best_hit_id: str | None = Field(default=None,
            description="MEROPS best-hit identifier (verbose only; sparse: merops only).")
        libraries: list[str] | None = Field(default=None,
            description="InterPro member-database libraries (verbose only; sparse: interpro only).")
        evalue_library: str | None = Field(default=None,
            description="InterPro per-library e-value detail (verbose only; sparse: interpro only).")
        match_count: int | None = Field(default=None,
            description="InterPro match-segment count (verbose only; sparse: interpro only).")
        start: int | None = Field(default=None,
            description="Match start coordinate (verbose only; sparse: interpro, ncbifam).")
        end: int | None = Field(default=None,
            description="Match end coordinate (verbose only; sparse: interpro, ncbifam).")
        bit_score: float | None = Field(default=None,
            description="NCBIfam alignment bit score (verbose only; sparse: ncbifam only).")
        # verbose-only
        organism_name: str | None = Field(default=None, description="Organism (e.g. 'Prochlorococcus MED4')")

    class OntologyTypeBreakdown(BaseModel):
        ontology_type: str = Field(description="Ontology type (e.g. 'go_bp', 'kegg')")
        term_count: int = Field(description="Total leaf terms in this ontology (e.g. 12)")
        gene_count: int = Field(description="Input genes with at least one term in this ontology (e.g. 8)")
        tree: str | None = Field(default=None, description="BRITE tree name (sparse: BRITE only)")
        tree_code: str | None = Field(default=None, description="BRITE tree code (sparse: BRITE only)")

    class TermBreakdown(BaseModel):
        term_id: str = Field(description="Ontology term ID (e.g. 'go:0015979')")
        term_name: str = Field(description="Term name (e.g. 'photosynthesis')")
        level: int = Field(description="Hierarchy level of this term (0 = broadest)")
        ontology_type: str = Field(description="Ontology type (e.g. 'go_bp')")
        count: int = Field(description="Genes annotated to this term (e.g. 4)")

    class GeneOntologyOrganismBreakdown(BaseModel):
        organism_name: str = Field(description="Organism (e.g. 'Prochlorococcus MED4')")
        gene_count: int = Field(description="Input genes from this organism with at least one row (e.g. 3)")

    class GeneOntologyTermsResponse(BaseModel):
        total_matching: int = Field(description="Total gene × term annotation rows")
        total_genes: int = Field(description="Distinct genes with at least one term")
        total_terms: int = Field(description="Distinct terms across all input genes")
        by_ontology: list[OntologyTypeBreakdown] = Field(description="Per ontology type: term + gene counts, sorted by term_count desc")
        by_term: list[TermBreakdown] = Field(description="Gene counts per term, sorted desc — shows shared terms across input genes")
        terms_per_gene_min: int = Field(description="Fewest leaf terms on any gene with terms (e.g. 1)")
        terms_per_gene_max: int = Field(description="Most leaf terms on any gene with terms (e.g. 15)")
        terms_per_gene_median: float = Field(description="Median leaf terms per gene with terms (e.g. 6.0)")
        returned: int = Field(description="Results in this response (0 when summary=true)")
        offset: int = Field(default=0, description="Offset into full result set (e.g. 0)")
        truncated: bool = Field(description="True if total_matching > returned")
        not_found: list[str] = Field(default_factory=list, description="Input locus_tags not in KG")
        no_terms: list[str] = Field(default_factory=list, description="Input locus_tags in KG but with no terms for queried ontology")
        by_organism: list[GeneOntologyOrganismBreakdown] = Field(default_factory=list,
            description="Genes with at least one row, per organism; sorted by gene_count desc, then name")
        # Trust surface envelope + multi-ontology skip/raise matrix.
        trust_axes: dict[str, list[str]] = Field(default_factory=dict,
            description="Trust axes carried per queried ontology.")
        by_evidence: list[dict] = Field(default_factory=list,
            description="Rollup of the compact evidence column over every "
                        "matching row, not just the page you are reading. "
                        "Empty with summary=true, which fetches no rows.")
        by_tier: list[dict] = Field(default_factory=list,
            description="Rollup of tier over every matching row; carries an "
                        "explicit 'null' bucket. Present in compact mode too, "
                        "where tier itself is not on the row. Empty with "
                        "summary=true.")
        by_sources: list[dict] = Field(default_factory=list,
            description="Membership counts per source value over every "
                        "matching row. Empty with summary=true.")
        by_call_class: list[dict] = Field(default_factory=list,
            description="Rollup of MEROPS call_class over every matching row "
                        "(merops only). Empty with summary=true.")
        by_tcdb_call: list[dict] = Field(default_factory=list,
            description="Rollup of the representative tcdb_call over every "
                        "matching row (tcdb only); twin of by_call_class. "
                        "Empty with summary=true.")
        evidence_score_stats: dict | None = Field(default=None,
            description="{min, median, max, n_null} over evidence_score across "
                        "every matching row. None for TCDB (no evidence_score). "
                        "All-null with summary=true.")
        evidence_score_signals: dict | None = Field(default=None,
            description="Fired ControlledVocabulary signals per edge_type; present only "
                        "when min_evidence_score was set.")
        filters_applied: dict = Field(default_factory=dict,
            description="Echo of the trust filters that were actually set on this call.")
        skipped_ontologies: list[dict] = Field(default_factory=list,
            description="Multi-ontology: [{ontology, reason}] for ontologies dropped "
                        "because a filter/facet only some of the queried ontologies own.")
        warnings: list[str] = Field(default_factory=list,
            description="Auto-warnings, incl. skipped-ontology, trust-cutoff, and locus_tag case-mismatch notices.")
        results: list[OntologyTermRow] = Field(default_factory=list, description="One row per gene × term")

    @mcp.tool(
        tags={"genes", "ontology"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def gene_ontology_terms(
        ctx: Context,
        locus_tags: Annotated[list[str], Field(
            description="Gene locus tags to look up. "
            "E.g. ['PMM0001', 'PMM0845'].",
        )],
        organism: OrganismFromTagsParam = None,
        ontology: Annotated[
            list[OntologyKey] | OntologyKey | None,
            Field(description="Filter to one ontology, or a list of ontologies "
                              "(trust filters/facets shape all-or-skip-or-raise "
                              "per docs://guide/conventions). None returns all."),
        ] = None,
        mode: Annotated[Literal["leaf", "rollup"], Field(
            description="'leaf' returns most-specific annotations (default). "
                        "'rollup' walks up to ancestors at `level` (required; no default).",
        )] = "leaf",
        level: Annotated[int | None, Field(
            description="Hierarchy level (0 = broadest). In leaf mode: filter to leaves "
                        "at this level. In rollup mode: required — target ancestor level. "
                        "See docs://guide/conventions.",
            ge=0,
        )] = None,
        tree: Annotated[str | None, Field(
            description="BRITE tree name filter. Narrows brite and leaves any "
                        "other ontology in the list untouched; raises when "
                        "brite is not among them. See docs://guide/conventions "
                        "for the BRITE-tree scoping rule.",
        )] = None,
        informative_only: InformativeOnlyParam = False,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        sources: SourcesParam = None,
        evidence: EvidenceParam = None,
        max_tier: MaxTierParam = None,
        min_evidence_score: MinEvidenceScoreParam = None,
        call_class: CallClassParam = None,
        tcdb_call: Annotated[list[str] | None, Field(
            description="TCDB only: keep edges whose tcdb_call is in this list, "
                        "applied before the representative edge is picked. Leaf "
                        "mode drops ancestors via all gated edges, so a kind only "
                        "on an ancestor yields no row. Values: "
                        "list_filter_values('tcdb_call').",
        )] = None,
        interpro_type: Annotated[_INTERPRO_TYPES | None, Field(
            description=(
                "Restrict to this InterPro entry type (e.g. 'DOMAIN', 'FAMILY'). InterPro only; required on interpro enrichment/landscape strata - ranking across mixed entry types is not meaningful."
            ),
        )] = None,
        module_type: ModuleTypeParam = None,
        include_weak_tcdb_hits: Annotated[bool, Field(
            description=(
                "TCDB only: also return one row per weak hit (tcdb_gate='below_gate', diamond only), tagged in tcdb_gate. Adds rows; default rows are unchanged. No-op for other ontologies."
            ),
        )] = False,
        limit: LimitParam = 50,
        offset: OffsetParam = 0,
    ) -> GeneOntologyTermsResponse:
        """Reverse lookup: locus_tags to their ontology annotations, most-specific leaves (default) or rolled up to a level.

        Use for what a gene carries; for which genes carry a term use `genes_by_ontology`, to find term IDs `search_ontology`.
        Filters: locus_tags, organism, ontology, mode, level, tree, informative_only, include_weak_tcdb_hits, trust filters.
        Returns: by_ontology, by_term, by_organism, terms-per-gene stats, trust rollups (not with summary=True), skipped_ontologies, not_found, no_terms; one row = (locus_tag, term_id, evidence).
        docs://tools/gene_ontology_terms; summary=True first.
        """
        await ctx.info(
            f"gene_ontology_terms locus_tags={locus_tags} organism={organism} "
            f"ontology={ontology} mode={mode} level={level}"
        )
        try:
            conn = _conn(ctx)
            data = api.gene_ontology_terms(
                locus_tags, organism=organism, ontology=ontology,
                mode=mode, level=level, tree=tree,
                informative_only=informative_only,
                summary=summary, verbose=verbose, limit=limit, offset=offset,
                sources=sources, evidence=evidence,
                max_tier=max_tier, min_evidence_score=min_evidence_score,
                call_class=call_class, tcdb_call=tcdb_call, interpro_type=interpro_type,
                module_type=module_type,
                include_weak_tcdb_hits=include_weak_tcdb_hits,
                conn=conn,
            )
            results = [OntologyTermRow(**r) for r in data["results"]]
            by_ontology = [OntologyTypeBreakdown(**b) for b in data["by_ontology"]]
            by_term = [TermBreakdown(**b) for b in data["by_term"]]
            by_organism = [GeneOntologyOrganismBreakdown(**b)
                           for b in data.get("by_organism", [])]
            return GeneOntologyTermsResponse(
                **{**data, "results": results, "by_ontology": by_ontology,
                   "by_term": by_term, "by_organism": by_organism},
            )
        except ValueError as e:
            await ctx.warning(f"gene_ontology_terms error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"gene_ontology_terms unexpected error: {e}")
            raise ToolError(f"Error in gene_ontology_terms: {e}")

    class PublicationResult(SparseRow):
        doi: str = Field(description="Publication DOI (e.g. '10.1038/s41396-022-01202-1').")
        title: str = Field(description="Publication title.")
        authors: list[str] = Field(description="Author list (free-text, semicolon- or comma-delimited).")
        year: int = Field(description="Publication year (e.g. 2022).")
        journal: str | None = Field(default=None, description="Journal name (e.g. 'The ISME Journal').")
        study_type: str | None = Field(default=None, description="Study type tag (e.g. 'metabolomics', 'transcriptomics').")
        organisms: list[str] = Field(default=[], description="Organisms studied in this publication.")
        experiment_count: int = Field(default=0, description="Number of experiments in KG from this publication.")
        treatment_types: list[str] = Field(default=[], description="Experiment treatment types (e.g. coculture, nitrogen). Live vocabulary: list_filter_values(filter_type='treatment_type') or list_experiments(summary=True).")
        background_factors: list[str] = Field(default_factory=list, description="Distinct background factors across experiments (e.g. ['axenic', 'diel']).")
        omics_types: list[str] = Field(default=[], description="Omics data types (e.g. RNASEQ, PROTEOMICS).")
        clustering_analysis_count: int = Field(default=0, description="Number of clustering analyses from this publication.")
        cluster_types: list[str] = Field(default_factory=list, description="Distinct cluster types (e.g. ['condition_comparison']).")
        growth_phases: list[str] = Field(default_factory=list, description="Distinct growth phases across experiments. Timepoint-level condition, not gene-specific.")
        derived_metric_count: int = Field(default=0, description="Number of DerivedMetric nodes from this publication.")
        derived_metric_value_kinds: list[str] = Field(default_factory=list, description="Value kinds of DerivedMetrics in this publication (subset of {numeric, boolean, categorical}). Use to route to genes_by_{kind}_metric.")
        compartments: list[str] = Field(default_factory=list, description="Wet-lab compartments measured in this publication (e.g. ['whole_cell', 'vesicle']).")
        # Metabolomics measurement rollup
        metabolite_count: int = Field(default=0, description="Distinct metabolites measured in this publication (precomputed Publication.metabolite_count). Non-zero on metabolomics-bearing papers. When > 0, drill via list_metabolite_assays(publication_dois=[...]) to inspect the paper's MetaboliteAssay nodes.")
        metabolite_assay_count: int = Field(default=0, description="Distinct MetaboliteAssay edges anchored to this publication (precomputed). Diverges from metabolite_count when the same metabolite is measured in multiple compartments per paper.")
        metabolite_compartments: list[str] = Field(default_factory=list, description="Wet-lab compartments measured for metabolomics in this publication (e.g. ['whole_cell', 'extracellular']). Populated only when metabolite_assay_count > 0; [] otherwise.")
        # Literature 'discusses' rollup
        discussed_gene_count: int = Field(default=0, description="Distinct genes this publication discusses in prose (precomputed Publication.discussed_gene_count). Recall-biased narrative index, NOT DE-table expression. When > 0, drill via discussed_by_publication(publication_dois=[doi]).")
        discussed_pathway_count: int = Field(default=0, description="Distinct KEGG pathways this publication discusses in prose (precomputed Publication.discussed_pathway_count). When > 0, drill via discussed_by_publication(publication_dois=[doi], entity_kind='kegg_pathway').")
        score: float | None = Field(default=None, description="Lucene relevance score (only with search_text).")

        abstract: str | None = Field(default=None, description="Publication abstract (verbose-only).")
        description: str | None = Field(default=None, description="Curated study description (verbose-only).")
        cluster_count: int | None = Field(default=None, description="Total gene clusters across analyses (verbose-only).")
        derived_metric_gene_count: int | None = Field(default=None, description="Total genes annotated by DerivedMetrics in this publication (verbose-only).")
        derived_metric_types: list[str] | None = Field(default=None, description="Distinct DerivedMetric types in this publication (verbose-only).")

    class PubOrganismBreakdown(BaseModel):
        organism_name: str = Field(description="Organism name (e.g. 'Prochlorococcus MED4').")
        count: int = Field(description="Number of publications studying this organism.")

    class PubTreatmentTypeBreakdown(BaseModel):
        treatment_type: str = Field(description="Treatment category (e.g. 'coculture').")
        count: int = Field(description="Number of publications.")

    class PubOmicsTypeBreakdown(BaseModel):
        omics_type: str = Field(description="Omics platform (e.g. 'RNASEQ').")
        count: int = Field(description="Number of publications.")

    class PubBackgroundFactorBreakdown(BaseModel):
        background_factor: str = Field(description="Background factor (e.g. 'axenic', 'diel').")
        count: int = Field(description="Number of publications.")

    class PubClusterTypeBreakdown(BaseModel):
        cluster_type: str = Field(description="Cluster type (e.g. 'condition_comparison').")
        count: int = Field(description="Number of publications.")

    class PubValueKindBreakdown(BaseModel):
        value_kind: str = Field(description="DerivedMetric value kind (e.g. 'numeric', 'boolean', 'categorical').")
        count: int = Field(description="Number of publications with this value kind.")

    class PubMetricTypeBreakdown(BaseModel):
        metric_type: str = Field(description="DerivedMetric type (e.g. 'diel_rhythmicity', 'darkness_survival_class').")
        count: int = Field(description="Number of publications with this metric type.")

    class PubCompartmentBreakdown(BaseModel):
        compartment: str = Field(description="Wet-lab compartment (e.g. 'whole_cell', 'vesicle').")
        count: int = Field(description="Number of publications with this compartment.")

    class PubDiscussesCoverageBreakdown(BaseModel):
        has_discusses: int = Field(default=0, description="Matched publications carrying >=1 discussed gene or pathway (a narrative 'discusses' literature index).")
        no_discusses: int = Field(default=0, description="Matched publications with no 'discusses' edges.")

    class ListPublicationsResponse(BaseModel):
        total_entries: int = Field(description="Total publications in KG (unfiltered).")
        total_matching: int = Field(description="Publications matching filters.")
        by_organism: list[PubOrganismBreakdown] = Field(description="Publication counts per organism, sorted desc.")
        by_organism_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 (detail and summary calls alike).")
        by_treatment_type: list[PubTreatmentTypeBreakdown] = Field(description="Publication counts per treatment type, sorted desc.")
        by_background_factors: list[PubBackgroundFactorBreakdown] = Field(description="Publication counts per background factor, sorted desc.")
        by_omics_type: list[PubOmicsTypeBreakdown] = Field(description="Publication counts per omics platform, sorted desc.")
        by_cluster_type: list[PubClusterTypeBreakdown] = Field(default_factory=list, description="Publication counts per cluster type, sorted desc.")
        by_value_kind: list[PubValueKindBreakdown] = Field(default_factory=list, description="DerivedMetric value kind frequency rollup across matched publications.")
        by_metric_type: list[PubMetricTypeBreakdown] = Field(default_factory=list, description="DerivedMetric type frequency rollup across matched publications.")
        by_metric_type_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 (detail and summary calls alike).")
        by_compartment: list[PubCompartmentBreakdown] = Field(default_factory=list, description="Wet-lab compartment frequency rollup across matched publications.")
        by_discusses_coverage: PubDiscussesCoverageBreakdown = Field(default_factory=PubDiscussesCoverageBreakdown, description="Binary split {has_discusses, no_discusses} of matched publications by whether they carry a narrative 'discusses' literature index (56 vs 4 in the current KG).")
        returned: int = Field(description="Publications in this response (0 when summary=True).")
        offset: int = Field(default=0, description="Offset into full result set.")
        truncated: bool = Field(description="True if total_matching > returned.")
        not_found: list[str] = Field(default_factory=list, description="Input publication_dois that did not match any Publication node (empty unless publication_dois was provided).")
        warnings: list[str] = Field(default_factory=list, description="A closed-vocabulary filter value (treatment_type / background_factors / growth_phases / compartment) not found in the live vocabulary (see list_filter_values), or an organism that matches no OrganismTaxon. Advisory only — never changes which rows are returned. Empty when clean.")
        results: list[PublicationResult]

    @mcp.tool(
        tags={"publications", "discovery"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def list_publications(
        ctx: Context,
        organism: OrganismParam = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        growth_phases: GrowthPhasesParam = None,
        search_text: Annotated[str | None, Field(
            description="Free-text search on title, abstract, and description "
            "(Lucene syntax). E.g. 'nitrogen', 'co-culture AND phage'.",
        )] = None,
        author: Annotated[str | None, Field(
            description="Filter by author name (case-insensitive). "
            "E.g. 'Sher', 'Chisholm'.",
        )] = None,
        publication_dois: PublicationDoisParam = None,
        compartment: CompartmentParam = None,
        verbose: VerboseParam = False,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
        summary: SummaryParam = False,
    ) -> ListPublicationsResponse:
        """Publications with experiment, DM, metabolomics and literature-index rollups.

        Use as the study-level discovery entry point; for per-experiment detail use `list_experiments(publication_dois=[...])`, for the entities a paper names `discussed_by_publication`.
        Filters: organism, search_text, author, publication_dois, compartment, plus the condition filters.
        Returns: by_organism, by_treatment_type, by_omics_type, by_compartment, by_discusses_coverage, not_found; one row = one publication.
        docs://tools/list_publications; summary=True caps the same rollups (smaller than the default call).
        """
        await ctx.info(f"list_publications organism={organism} treatment_type={treatment_type} "
                       f"growth_phases={growth_phases} search_text={search_text} author={author} "
                       f"compartment={compartment} offset={offset} summary={summary}")
        try:
            conn = _conn(ctx)
            result = api.list_publications(
                organism=organism, treatment_type=treatment_type,
                background_factors=background_factors,
                growth_phases=growth_phases,
                search_text=search_text, author=author,
                publication_dois=publication_dois,
                compartment=compartment,
                verbose=verbose, limit=limit, offset=offset,
                summary=summary, conn=conn,
            )
            results = [PublicationResult(**r) for r in result["results"]]
            by_organism = [PubOrganismBreakdown(**b) for b in result["by_organism"]]
            by_treatment_type = [PubTreatmentTypeBreakdown(**b) for b in result["by_treatment_type"]]
            by_background_factors = [PubBackgroundFactorBreakdown(**b) for b in result["by_background_factors"]]
            by_omics_type = [PubOmicsTypeBreakdown(**b) for b in result["by_omics_type"]]
            by_cluster_type = [PubClusterTypeBreakdown(**b) for b in result.get("by_cluster_type", [])]
            by_value_kind = [PubValueKindBreakdown(**b) for b in result.get("by_value_kind", [])]
            by_metric_type = [PubMetricTypeBreakdown(**b) for b in result.get("by_metric_type", [])]
            by_compartment = [PubCompartmentBreakdown(**b) for b in result.get("by_compartment", [])]
            by_discusses_coverage = PubDiscussesCoverageBreakdown(**(result.get("by_discusses_coverage") or {}))
            response = ListPublicationsResponse(
                total_entries=result["total_entries"],
                total_matching=result["total_matching"],
                by_organism=by_organism,
                by_organism_truncated=result.get("by_organism_truncated"),
                by_treatment_type=by_treatment_type,
                by_background_factors=by_background_factors,
                by_omics_type=by_omics_type,
                by_cluster_type=by_cluster_type,
                by_value_kind=by_value_kind,
                by_metric_type=by_metric_type,
                by_metric_type_truncated=result.get("by_metric_type_truncated"),
                by_compartment=by_compartment,
                by_discusses_coverage=by_discusses_coverage,
                returned=result["returned"],
                offset=result.get("offset", 0),
                truncated=result["truncated"],
                not_found=result.get("not_found", []),
                warnings=result.get("warnings", []),
                results=results,
            )
            await ctx.info(f"Returning {response.returned} of {response.total_matching} "
                           f"matching publications ({response.total_entries} total in KG)")
            return response
        except ValueError as e:
            await ctx.warning(f"list_publications error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"list_publications unexpected error: {e}")
            raise ToolError(f"Error in list_publications: {e}")

    # --- list_experiments ---

    class GeneStatusBreakdown(BaseModel):
        significant_up: int = Field(default=0, description="Genes with significant upregulation.")
        significant_down: int = Field(default=0, description="Genes with significant downregulation.")
        not_significant: int = Field(default=0, description="Genes not meeting significance threshold (tested-absent for the comparison; populated only when table_scope='all_detected_genes' — see docs://guide/conventions).")

    class TimePoint(BaseModel):
        timepoint: str | None = Field(default=None, description="Time point label, null if unlabeled (e.g. '24h', '5h extended darkness (40h)').")
        timepoint_order: int = Field(description="Sort order within experiment.")
        timepoint_hours: float | None = Field(default=None, description="Time in hours, null if unknown.")
        growth_phase: str | None = Field(default=None, description="Growth phase observed at this timepoint (e.g. 'exponential', 'nutrient_limited', 'death'). Null when not annotated.")
        gene_count: int = Field(description="Total genes with expression data at this time point.")
        genes_by_status: GeneStatusBreakdown = Field(description="Gene counts by expression status at this time point.")

    class CoculturePartner(BaseModel):
        name: str = Field(description="Partner OrganismTaxon preferred_name (matches an entry of coculture_partner).")
        role: str = Field(description="Tests_coculture_with.partner_role: 'treatment' (presence is the contrast) or 'background' (culture context).")
        organism_id: str = Field(description="OrganismTaxon id (e.g. 'insdc.gcf:GCF_001578515.1', 'ncbitaxon:2908095').")
        organism_type: str = Field(description="'genome_strain' (has genes in the KG — gene tools work on it), 'reference_proteome_match', or 'treatment'.")

    class ExperimentTableStat(BaseModel):
        timepoint: str | None = Field(default=None, description="Time point label, null if unlabeled (e.g. '24h').")
        timepoint_order: int = Field(description="Sort order within the experiment (e.g. 1).")
        timepoint_hours: float | None = Field(default=None, description="Time in hours, null if unknown.")
        reported_gene_count: int | None = Field(default=None, description="Genes the DE table reports at this time point (e.g. 1700).")
        negative_fraction: float | None = Field(default=None, description="Fraction of reported genes with log2FC < 0 (e.g. 0.82). Far from 0.5 can mean a direction or normalization problem; read with table_scope.")
        median_log2fc: float | None = Field(default=None, description="Median log2FC over all reported genes (e.g. -1.1).")
        max_abs_log2fc: float | None = Field(default=None, description="Largest |log2FC| in the table (e.g. 15.4). Very large values often come from genes with near-zero counts.")
        large_fc_not_significant_count: int | None = Field(default=None, description="Reported genes with |log2FC| > 5 called not significant (e.g. 291). 0 by construction in significant-only tables.")
        extreme_fc_count: int | None = Field(default=None, description="Reported genes with |log2FC| > 10 (e.g. 265). Usually near-zero-count genes with inflated fold changes.")
        low_signal_count: int | None = Field(default=None, description="Reported genes flagged low signal. None = not assessed (the experiment has no low_signal_basis), not zero.")

    class ExperimentResult(SparseRow):
        # compact fields (always returned)
        experiment_id: str = Field(description="Experiment identifier (e.g. '10.1038/ismej.2016.70_coculture_alteromonas_hot1a3_med4_rnaseq').")
        experiment_name: str = Field(description="Experiment display name.")
        publication_doi: str = Field(description="Publication DOI (e.g. '10.1038/ismej.2016.70').")
        authors: list[str] = Field(default_factory=list, description="Publication authors. Sourced from Publication.authors via the Has_experiment edge — no need to join with list_publications for author attribution.")
        organism_name: str = Field(description="Profiled organism (e.g. 'Prochlorococcus MED4').")
        treatment_type: list[str] = Field(description="Treatment categories (e.g. ['coculture'], ['nitrogen', 'coculture']). Live vocabulary: list_filter_values(filter_type='treatment_type') or list_experiments(summary=True).")
        background_factors: list[str] = Field(default_factory=list, description="Background experimental factors (e.g. ['axenic', 'light']). Empty list when none specified. Live vocabulary: list_experiments(summary=True).")
        coculture_partner: list[str] = Field(default_factory=list, description="Every organism sharing the culture, sorted preferred_names: treatment partners (coculture-vs-axenic, phage infection) AND background partners (the culture was a coculture; the experiment tests something else). [] when axenic. Role per partner is on the Tests_coculture_with edge (partner_role); 'coculture' IN treatment_type does not tell you the role.")
        omics_type: str = Field(description="Omics platform (e.g. 'RNASEQ', 'MICROARRAY', 'PROTEOMICS').")
        is_time_course: bool = Field(description="Whether experiment has multiple time points.")
        table_scope: str | None = Field(default=None, description="What genes the source DE table contains. Values: all_detected_genes (tested-absent rows kept — `not_significant` represents real biology), significant_any_timepoint, significant_only (tested-absent rows collapsed), top_n, filtered_subset. Critical for interpreting missing genes — see docs://guide/conventions.")
        table_scope_detail: str | None = Field(default=None, description="Free-text clarification of table_scope (e.g. 'FDR < 0.05 and |logFC| > 0.8').")
        control_timing: str | None = Field(default=None, description="Whether the control arm was sampled at the same time / growth state as the treatment ('matched'), at another time ('baseline'), or partly ('mixed'). Null when no DE contrast; timepoint / growth_phase describe the treatment arm.")
        design_notes: str | None = Field(default=None, description="Curator note on how treatment and control arms were sampled / matched (names timepoints). Present only when the KG has one; read before comparing timepoints.")
        data_caveats: list[str] | None = Field(default=None, description="KG-curated problems with this DE table (e.g. ['fold_change_inflated_at_low_counts']); [] = none found; null without DE. Meanings: list_filter_values('data_caveats').")
        fold_change_provenance: list[str] | None = Field(default=None, description="What the KG did to the published values (e.g. ['sign_reversed_by_kg'], ['computed_by_kg']); not a data problem. Null without DE. Meanings: list_filter_values('fold_change_provenance').")
        fold_change_type: str | None = Field(default=None, description="Fold-change form of the source table ('log2' or 'signed_linear'); log2fc on DE rows is always log2. Null without DE.")
        data_caveats_reviewed_on: str | None = Field(default=None, description="ISO date (YYYY-MM-DD) the KG last reviewed this table for caveats. Null without DE or when not yet reviewed.")
        gene_count: int = Field(description="Cumulative row count across timepoints (= sum(time_point_totals) for time-course experiments — a 6-TP experiment with 1697 genes/TP has gene_count=10182). Equals distinct_gene_count for non-time-course experiments.")
        distinct_gene_count: int = Field(description="Distinct gene count across the experiment — unique gene IDs with at least one measurement edge, regardless of timepoint. Use for detection-power / pathway-background sizing. distinct_gene_count <= gene_count.")
        genes_by_status: GeneStatusBreakdown = Field(description="Gene counts by expression status.")
        timepoints: list[TimePoint] | None = Field(default=None, description="Per-timepoint gene counts. Omitted for non-time-course experiments.")
        clustering_analysis_count: int = Field(default=0, description="Number of clustering analyses for this experiment.")
        cluster_types: list[str] = Field(default_factory=list, description="Distinct cluster types (e.g. ['condition_comparison']).")
        growth_phases: list[str] = Field(default_factory=list, description="Distinct growth phases in this experiment. Timepoint-level condition, not gene-specific.")
        derived_metric_count: int = Field(default=0, description="Number of DerivedMetrics associated with this experiment.")
        derived_metric_value_kinds: list[str] = Field(default_factory=list, description="Distinct DerivedMetric value kinds for this experiment (subset of {numeric, boolean, categorical}). Use to route to genes_by_{kind}_metric.")
        compartment: str | None = Field(default=None, description="Wet-lab fraction this experiment profiles (e.g. 'whole_cell', 'vesicle', 'exoproteome'). Scalar per experiment.")
        # Metabolomics measurement rollup
        metabolite_count: int = Field(default=0, description="Distinct metabolites measured in this experiment (precomputed Experiment.metabolite_count). Non-zero on metabolomics-paired experiments. When > 0, drill via list_metabolite_assays(experiment_ids=[...]).")
        metabolite_assay_count: int = Field(default=0, description="Distinct MetaboliteAssay edges anchored to this experiment (precomputed).")
        metabolite_compartments: list[str] = Field(default_factory=list, description="Wet-lab compartments measured for metabolomics in this experiment (subset of {'whole_cell', 'extracellular', 'vesicle'}). Populated only when metabolite_assay_count > 0.")
        score: float | None = Field(default=None, description="Lucene relevance score, present only when search_text is used.")
        # verbose-only fields
        publication_title: str | None = Field(default=None, description="Publication title (verbose-only).")
        treatment: str | None = Field(default=None, description="Treatment description (verbose-only, e.g. 'Coculture with Alteromonas HOT1A3').")
        control: str | None = Field(default=None, description="Control description (verbose-only).")
        light_condition: str | None = Field(default=None, description="Light regime (verbose-only).")
        light_intensity: str | None = Field(default=None, description="Light intensity (verbose-only).")
        medium: str | None = Field(default=None, description="Growth medium (verbose-only).")
        temperature: str | None = Field(default=None, description="Temperature (verbose-only).")
        statistical_test: str | None = Field(default=None, description="Statistical method (verbose-only).")
        experimental_context: str | None = Field(default=None, description="Context summary (verbose-only).")
        cluster_count: int | None = Field(default=None, description="Total gene clusters across analyses (verbose-only).")
        derived_metric_gene_count: int | None = Field(default=None, description="Number of distinct genes with DerivedMetric annotations in this experiment (verbose-only).")
        derived_metric_types: list[str] | None = Field(default=None, description="Distinct DerivedMetric metric_type values for this experiment (verbose-only).")
        reports_derived_metric_types: list[str] | None = Field(default=None, description="DerivedMetric types reported by (not just associated with) this experiment (verbose-only).")
        coculture_partners: list[CoculturePartner] = Field(default_factory=list, description="Verbose only. One entry per coculture partner with its role (name, role, organism_id, organism_type), sorted by name; [] when axenic. Omitted from compact rows.")
        data_notes: str | None = Field(default=None, description="Verbose only. Curator note on the DE table (how it was read or what to watch for). Present only when the KG has one.")
        low_signal_basis: str | None = Field(default=None, description="Verbose only. How the KG assessed low-signal genes in this table; null = not assessed (low_signal_count is then None).")
        table_stats: list[ExperimentTableStat] = Field(default_factory=list, description="Verbose only, DE experiments. Per time point: reported genes, negative fraction, median / max |log2FC|, large-but-not-significant and extreme counts, low_signal_count.")

    class OrganismBreakdown(BaseModel):
        organism_name: str = Field(description="Organism name (e.g. 'Prochlorococcus MED4').")
        count: int = Field(description="Number of experiments for this organism.")

    class TreatmentTypeBreakdown(BaseModel):
        treatment_type: str = Field(description="Treatment category (e.g. 'coculture').")
        count: int = Field(description="Number of experiments.")

    class BackgroundFactorBreakdown(BaseModel):
        background_factor: str = Field(description="Background factor (e.g. 'axenic', 'diel').")
        count: int = Field(description="Number of experiments.")

    class OmicsTypeBreakdown(BaseModel):
        omics_type: str = Field(description="Omics platform (e.g. 'RNASEQ').")
        count: int = Field(description="Number of experiments.")

    class PublicationBreakdown(BaseModel):
        publication_doi: str = Field(description="Publication DOI (e.g. '10.1038/ismej.2016.70').")
        count: int = Field(description="Number of experiments from this publication.")

    class TableScopeBreakdown(BaseModel):
        table_scope: str = Field(description="Table scope value (e.g. 'all_detected_genes', 'significant_only').")
        count: int = Field(description="Number of experiments with this scope.")

    class ClusterTypeBreakdown(BaseModel):
        cluster_type: str = Field(description="Cluster type (e.g. 'condition_comparison').")
        count: int = Field(description="Number of experiments with this cluster type.")

    class GrowthPhaseBreakdown(BaseModel):
        growth_phase: str = Field(description="Growth phase (e.g. 'exponential'). Timepoint-level condition, not gene-specific.")
        count: int = Field(description="Number of experiments with this growth phase.")

    class ExpValueKindBreakdown(BaseModel):
        value_kind: str = Field(description="DerivedMetric value kind (e.g. 'numeric', 'boolean', 'categorical').")
        count: int = Field(description="Number of experiments whose DMs include this value kind.")

    class ExpMetricTypeBreakdown(BaseModel):
        metric_type: str = Field(description="DerivedMetric type name (e.g. 'damping_ratio', 'diel_amplitude_protein_log2').")
        count: int = Field(description="Number of experiments associated with DMs of this type.")

    class CocultureRoleBreakdown(BaseModel):
        coculture_role: str = Field(description="Coculture partner role ('treatment' or 'background').")
        count: int = Field(description="Number of matching experiments with a partner of this role.")

    class ControlTimingBreakdown(BaseModel):
        control_timing: str = Field(description="Control-arm timing ('matched', 'baseline', 'mixed').")
        count: int = Field(description="Number of experiments with this control timing.")

    class ExpCompartmentBreakdown(BaseModel):
        compartment: str = Field(description="Wet-lab fraction (e.g. 'whole_cell', 'vesicle', 'exoproteome').")
        count: int = Field(description="Number of experiments in this compartment.")

    class DataCaveatBreakdown(BaseModel):
        data_caveat: str = Field(description="KG-curated DE table caveat (e.g. 'fold_change_inflated_at_low_counts').")
        count: int = Field(description="Number of experiments carrying this caveat.")

    class FoldChangeProvenanceBreakdown(BaseModel):
        fold_change_provenance: str = Field(description="What the KG did to the published values (e.g. 'computed_by_kg', 'sign_reversed_by_kg').")
        count: int = Field(description="Number of experiments with this provenance value.")

    class FoldChangeTypeBreakdown(BaseModel):
        fold_change_type: str = Field(description="Fold-change form of the source table ('log2', 'signed_linear').")
        count: int = Field(description="Number of experiments with this fold-change type.")

    class ListExperimentsResponse(BaseModel):
        total_entries: int = Field(description="Total experiments in the KG (unfiltered).")
        total_matching: int = Field(description="Experiments matching filters.")
        returned: int = Field(description="Number of results returned (0 when summary=true).")
        offset: int = Field(default=0, description="Offset into full result set.")
        truncated: bool = Field(description="True if results were truncated by limit or summary=true.")
        by_organism: list[OrganismBreakdown] = Field(description="Experiment counts per organism, sorted desc.")
        by_organism_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 (detail and summary calls alike).")
        by_treatment_type: list[TreatmentTypeBreakdown] = Field(description="Experiment counts per treatment type, sorted desc.")
        by_treatment_type_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 — `summary=True` returns the full list.")
        by_background_factors: list[BackgroundFactorBreakdown] = Field(description="Experiment counts per background factor, sorted desc.")
        by_background_factors_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 — `summary=True` returns the full list.")
        by_omics_type: list[OmicsTypeBreakdown] = Field(description="Experiment counts per omics platform, sorted desc.")
        by_publication: list[PublicationBreakdown] = Field(description="Experiment counts per publication, sorted desc.")
        by_publication_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 (detail and summary calls alike).")
        by_table_scope: list[TableScopeBreakdown] = Field(description="Experiment counts per table scope, sorted desc.")
        by_control_timing: list[ControlTimingBreakdown] = Field(default_factory=list, description="Experiment counts per control_timing, sorted desc. Experiments without DE (null control_timing) are not counted.")
        by_cluster_type: list[ClusterTypeBreakdown] = Field(default_factory=list, description="Experiment counts per cluster type, sorted desc.")
        by_growth_phase: list[GrowthPhaseBreakdown] = Field(default_factory=list, description="Experiment counts per growth phase, sorted desc.")
        by_value_kind: list[ExpValueKindBreakdown] = Field(default_factory=list, description="Experiment counts by DerivedMetric value_kind across matching experiments.")
        by_metric_type: list[ExpMetricTypeBreakdown] = Field(default_factory=list, description="Experiment counts by DerivedMetric metric_type across matching experiments.")
        by_metric_type_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 (detail and summary calls alike).")
        by_compartment: list[ExpCompartmentBreakdown] = Field(default_factory=list, description="Experiment counts per wet-lab compartment.")
        by_coculture_role: list[CocultureRoleBreakdown] = Field(default_factory=list, description="Matching experiments per coculture partner role, sorted desc. An experiment counts once per distinct role among its partners; axenic experiments count in none, so the sum need not equal total_matching.")
        by_data_caveat: list[DataCaveatBreakdown] = Field(default_factory=list, description="Matching experiments per data caveat, sorted desc. An experiment counts once per caveat it carries; uncaveated and non-DE experiments count in none.")
        by_fold_change_provenance: list[FoldChangeProvenanceBreakdown] = Field(default_factory=list, description="Matching experiments per fold_change_provenance value, sorted desc (what the KG did to the values, not a data problem).")
        by_fold_change_type: list[FoldChangeTypeBreakdown] = Field(default_factory=list, description="Matching DE experiments per source fold-change type, sorted desc. Non-DE experiments are not counted.")
        unreviewed_count: int = Field(default=0, description="Matching DE experiments with no data_caveats_reviewed_on date (not yet reviewed for caveats).")
        time_course_count: int = Field(description="Number of time-course experiments in matching set.")
        score_max: float | None = Field(default=None, description="Max Lucene relevance score, present only when search_text is used.")
        score_median: float | None = Field(default=None, description="Median Lucene relevance score, present only when search_text is used.")
        not_found: list[str] = Field(default_factory=list, description="Input experiment_ids that did not match any Experiment node (empty unless experiment_ids was provided).")
        warnings: list[str] = Field(default_factory=list, description="A closed-vocabulary filter value (treatment_type, table_scope, control_timing, data_caveats, fold_change_provenance, ...) not in the live vocabulary (see list_filter_values), or an organism matching no OrganismTaxon. Advisory only.")
        results: list[ExperimentResult] = Field(description="Individual experiments (empty when summary=true).")

    @mcp.tool(
        tags={"experiments", "expression", "discovery"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def list_experiments(
        ctx: Context,
        organism: OrganismParam = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        growth_phases: GrowthPhasesParam = None,
        omics_type: OmicsTypeParam = None,
        publication_dois: PublicationDoisParam = None,
        coculture_partner: Annotated[str | None, Field(
            description="Filter by coculture partner organism (case-insensitive "
            "substring match against any entry of the coculture_partner list). "
            "Matches treatment AND background partners — do not combine with "
            "treatment_type=['coculture'] unless you want coculture-vs-axenic "
            "comparisons only. E.g. 'Alteromonas', 'HOT1A3'.",
        )] = None,
        coculture_role: Annotated[Literal["treatment", "background"] | None, Field(
            description="Keep experiments with a partner of this role: 'treatment' (the "
            "partner's presence is the contrast: coculture vs axenic, or phage) or 'background' "
            "(contrast is something else). With coculture_partner=, both hold for one partner.",
        )] = None,
        search_text: Annotated[str | None, Field(
            description="Free-text search on experiment name, treatment, control, "
            "experimental context, light condition and design_notes (Lucene "
            "fulltext, case-insensitive). E.g. 'continuous light', 'diel'.",
        )] = None,
        time_course_only: Annotated[bool, Field(
            description="If true, return only time-course experiments "
            "(multiple time points).",
        )] = False,
        table_scope: Annotated[list[str] | None, Field(
            description="Filter by table scope — what genes the source DE table "
            "contains. Values: 'all_detected_genes', "
            "'significant_any_timepoint', 'significant_only', 'top_n', "
            "'filtered_subset'. E.g. ['all_detected_genes'] for fair "
            "cross-experiment comparison.",
        )] = None,
        experiment_ids: Annotated[list[str] | None, Field(
            description="Restrict to specific experiments by id (exact match). "
            "Combines with other filters via AND. `not_found` in the response "
            "lists any provided ids that did not match. Mirrors the filter "
            "shape on sibling tools (pathway_enrichment, ontology_landscape).",
        )] = None,
        control_timing: Annotated[list[str] | None, Field(
            description="Keep experiments whose control arm timing is one of: "
            "'matched' (same time or growth state), 'baseline' (control sampled "
            "at another time), 'mixed'. Experiments without DE never match. "
            "Live values: list_filter_values('control_timing').",
        )] = None,
        compartment: CompartmentParam = None,
        data_caveats: Annotated[list[str] | None, Field(
            description="Keep experiments carrying ANY of these caveats (e.g. "
            "['fold_change_inflated_at_low_counts']). Experiments without DE never "
            "match. Values: list_filter_values('data_caveats').",
        )] = None,
        exclude_data_caveats: Annotated[list[str] | None, Field(
            description="Drop experiments carrying ANY of these caveats (e.g. "
            "['table_may_be_a_different_comparison']). Experiments without DE "
            "always pass. Values: list_filter_values('data_caveats').",
        )] = None,
        fold_change_provenance: Annotated[list[str] | None, Field(
            description="Keep experiments with ANY of these provenance values "
            "(e.g. ['sign_reversed_by_kg']). Experiments without DE never match. "
            "Values: list_filter_values('fold_change_provenance').",
        )] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
    ) -> ListExperimentsResponse:
        """Differential-expression and characterization experiments with per-timepoint, DM and metabolomics rollups.

        Use to pick experiment_ids and read their table_scope before interpreting missing DE rows; for study-level metadata use `list_publications`.
        Filters: organism, coculture_partner, coculture_role, table_scope, experiment_ids, search_text, time_course_only, plus publication / condition filters.
        Returns: by_organism, by_treatment_type, by_table_scope, by_control_timing, by_omics_type, by_growth_phase, not_found; one row = one experiment.
        docs://tools/list_experiments; summary=True first.
        """
        await ctx.info(f"list_experiments summary={summary} organism={organism} "
                       f"treatment_type={treatment_type} search_text={search_text}")
        try:
            conn = _conn(ctx)
            result = api.list_experiments(
                organism=organism, treatment_type=treatment_type,
                background_factors=background_factors,
                growth_phases=growth_phases,
                omics_type=omics_type, publication_dois=publication_dois,
                coculture_partner=coculture_partner,
                coculture_role=coculture_role, search_text=search_text,
                time_course_only=time_course_only, table_scope=table_scope,
                experiment_ids=experiment_ids, compartment=compartment,
                control_timing=control_timing,
                data_caveats=data_caveats,
                exclude_data_caveats=exclude_data_caveats,
                fold_change_provenance=fold_change_provenance,
                summary=summary,
                verbose=verbose, limit=limit, offset=offset, conn=conn,
            )

            # Build breakdown models
            by_organism = [OrganismBreakdown(**b) for b in result["by_organism"]]
            by_treatment_type = [TreatmentTypeBreakdown(**b) for b in result["by_treatment_type"]]
            by_background_factors = [BackgroundFactorBreakdown(**b) for b in result["by_background_factors"]]
            by_omics_type = [OmicsTypeBreakdown(**b) for b in result["by_omics_type"]]
            by_publication = [PublicationBreakdown(**b) for b in result["by_publication"]]
            by_table_scope = [TableScopeBreakdown(**b) for b in result["by_table_scope"]]
            by_control_timing = [ControlTimingBreakdown(**b) for b in result.get("by_control_timing", [])]
            by_cluster_type = [ClusterTypeBreakdown(**b) for b in result.get("by_cluster_type", [])]
            by_growth_phase = [GrowthPhaseBreakdown(**b) for b in result.get("by_growth_phase", [])]
            by_value_kind = [ExpValueKindBreakdown(**b) for b in result.get("by_value_kind", [])]
            by_metric_type = [ExpMetricTypeBreakdown(**b) for b in result.get("by_metric_type", [])]
            by_compartment = [ExpCompartmentBreakdown(**b) for b in result.get("by_compartment", [])]
            by_coculture_role = [CocultureRoleBreakdown(**b) for b in result.get("by_coculture_role", [])]

            # Build result models (empty list when summary=True)
            experiments = []
            for r in result["results"]:
                tp_data = r.get("timepoints")
                tp_list = (
                    [TimePoint(genes_by_status=GeneStatusBreakdown(**tp.pop("genes_by_status")), **tp)
                     for tp in tp_data]
                    if tp_data else None
                )
                gbs = GeneStatusBreakdown(**r.pop("genes_by_status"))
                experiments.append(ExperimentResult(
                    **{k: v for k, v in r.items() if k != "timepoints"},
                    genes_by_status=gbs,
                    timepoints=tp_list,
                ))

            response = ListExperimentsResponse(
                total_entries=result["total_entries"],
                total_matching=result["total_matching"],
                returned=result["returned"],
                offset=result.get("offset", 0),
                truncated=result["truncated"],
                by_organism=by_organism,
                by_organism_truncated=result.get("by_organism_truncated"),
                by_treatment_type=by_treatment_type,
                by_treatment_type_truncated=result.get("by_treatment_type_truncated"),
                by_background_factors=by_background_factors,
                by_background_factors_truncated=result.get("by_background_factors_truncated"),
                by_omics_type=by_omics_type,
                by_publication=by_publication,
                by_publication_truncated=result.get("by_publication_truncated"),
                by_table_scope=by_table_scope,
                by_control_timing=by_control_timing,
                by_cluster_type=by_cluster_type,
                by_growth_phase=by_growth_phase,
                by_value_kind=by_value_kind,
                by_metric_type=by_metric_type,
                by_metric_type_truncated=result.get("by_metric_type_truncated"),
                by_compartment=by_compartment,
                by_coculture_role=by_coculture_role,
                by_data_caveat=[DataCaveatBreakdown(**b) for b in result.get("by_data_caveat", [])],
                by_fold_change_provenance=[
                    FoldChangeProvenanceBreakdown(**b)
                    for b in result.get("by_fold_change_provenance", [])],
                by_fold_change_type=[
                    FoldChangeTypeBreakdown(**b)
                    for b in result.get("by_fold_change_type", [])],
                unreviewed_count=result.get("unreviewed_count", 0),
                time_course_count=result["time_course_count"],
                score_max=result.get("score_max"),
                score_median=result.get("score_median"),
                not_found=result.get("not_found", []),
                warnings=result.get("warnings", []),
                results=experiments,
            )
            await ctx.info(f"Returning {response.returned} of {response.total_matching} "
                           f"matching experiments ({response.total_entries} total in KG)")
            return response
        except ValueError as e:
            await ctx.warning(f"list_experiments error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"list_experiments unexpected error: {e}")
            raise ToolError(f"Error in list_experiments: {e}")

    # ------------------------------------------------------------------
    # Differential expression by gene
    # ------------------------------------------------------------------

    class ExpressionStatusBreakdown(BaseModel):
        significant_up: int = Field(
            default=0,
            description="Rows with significant upregulation (e.g. 3)",
        )
        significant_down: int = Field(
            default=0,
            description="Rows with significant downregulation (e.g. 1)",
        )
        not_significant: int = Field(
            default=0,
            description="Rows not meeting significance threshold (e.g. 12)",
        )

    class ExpressionTimepoint(BaseModel):
        timepoint: str | None = Field(
            description="Timepoint label (e.g. 'day 18', 'days 60+89')."
            " Null when edge has no label.",
        )
        timepoint_hours: float | None = Field(
            description="Hours numeric value (e.g. 432.0)."
            " Null for non-numeric labels like 'days 60+89'.",
        )
        timepoint_order: int = Field(
            description="Sort key for time course reconstruction (e.g. 1)",
        )
        matching_genes: int = Field(
            description="Distinct genes at this timepoint (e.g. 5)",
        )
        rows_by_status: ExpressionStatusBreakdown = Field(
            description="Row counts by expression_status at this timepoint",
        )
        growth_phase: str | None = Field(
            default=None,
            description="Physiological state at this timepoint. Timepoint-level, not gene-specific.",
        )

    class ExpressionByExperiment(SparseRow):
        experiment_id: str = Field(
            description="Experiment ID (e.g. '10.1101/2025.11.24.690089_...')",
        )
        experiment_name: str | None = Field(
            default=None,
            description="Human-readable name"
            " (e.g. 'HOT1A3 PRO99-lowN nutrient starvation (RNASEQ)')."
            " Verbose only.",
        )
        treatment_type: list[str] = Field(
            description="Treatment categories"
            " (e.g. ['nitrogen'], ['nitrogen', 'coculture'])",
        )
        background_factors: list[str] | None = Field(
            default=None,
            description="Background experimental factors. Verbose only.",
        )
        omics_type: str = Field(
            description="Omics type (e.g. 'RNASEQ', 'PROTEOMICS')."
            " Always present — cheap to keep, and needed to distinguish"
            " RNASEQ vs PROTEOMICS entries in a compact call.",
        )
        coculture_partner: list[str] = Field(
            default_factory=list,
            description="Organisms sharing the culture (treatment and"
            " background partners, phage); [] when axenic. Verbose only.",
        )
        is_time_course: str = Field(
            description="KG two-state literal: 'time_course' or 'single_time_point'.",
        )
        table_scope: str = Field(
            description="What genes the source DE table contains."
            " Values: all_detected_genes, significant_any_timepoint,"
            " significant_only, top_n, filtered_subset."
            " Critical for interpreting missing genes.",
        )
        table_scope_detail: str | None = Field(
            default=None,
            description="Free-text clarification of table_scope"
            " (e.g. 'Top 50% of genes by expression level'). Verbose only.",
        )
        control_timing: str | None = Field(
            default=None,
            description="Control-arm timing: 'matched' (same time or growth"
            " state as treatment), 'baseline' (control sampled at another"
            " time) or 'mixed'. Row timepoint / growth_phase describe the"
            " treatment arm.",
        )
        design_notes: str | None = Field(
            default=None,
            description="Curator note on how treatment and control arms were"
            " sampled / matched (names timepoints). Omitted when the KG has"
            " none; read before comparing timepoints.",
        )
        data_caveats: list[str] | None = Field(
            default=None,
            description="KG-curated problems with this DE table"
            " (e.g. ['fold_change_inflated_at_low_counts']); [] = none found."
            " Meanings: list_filter_values('data_caveats'); per-table check:"
            " de_table_qc.",
        )
        fold_change_provenance: list[str] | None = Field(
            default=None,
            description="What the KG did to the published values"
            " (e.g. ['sign_reversed_by_kg']); not a data problem."
            " Meanings: list_filter_values('fold_change_provenance').",
        )
        matching_genes: int = Field(
            description="Distinct genes with data in this experiment (e.g. 5)",
        )
        rows_by_status: ExpressionStatusBreakdown = Field(
            description="Row counts by expression_status across all timepoints",
        )
        rows_by_significance_mark: dict[str, int] | None = Field(
            default=None,
            description="Rows per asterisk mark (e.g. {'0': 9308, '1': 249,"
            " '2': 619}); only on experiments whose paper marks significance"
            " with asterisks. Marks are comparable only within one experiment.",
        )
        timepoints: list[ExpressionTimepoint] | None = Field(
            default=None,
            description="Per-timepoint breakdown, sorted by timepoint_order."
            " Null for non-time-course experiments; present only with"
            " verbose=True.",
        )

    class ExpressionTopCategory(BaseModel):
        category: str = Field(
            description="Gene category (e.g. 'Signal transduction')",
        )
        total_genes: int = Field(
            description="All input genes in this category (e.g. 2)",
        )
        significant_genes: int = Field(
            description="Genes with at least one significant row (e.g. 2)",
        )

    class ExpressionRow(SparseRow):
        # Compact (always present)
        locus_tag: str = Field(
            description="Gene locus tag (e.g. 'ACZ81_01830')",
        )
        gene_name: str | None = Field(
            description="Gene name (e.g. 'amtB'). Null if unannotated.",
        )
        product: str | None = Field(
            default=None,
            description="Gene product description"
            " (e.g. 'Ammonium transporter'). Null if the gene has no product.",
        )
        experiment_id: str = Field(
            description="Experiment ID (e.g. '10.1101/2025.11.24.690089_...')",
        )
        treatment_type: list[str] = Field(
            description="Treatment types from experiment"
            " (e.g. ['nitrogen'])",
        )
        timepoint: str | None = Field(
            description="Timepoint label (e.g. 'days 60+89')."
            " Null when edge has no label.",
        )
        timepoint_hours: float | None = Field(
            description="Numeric hours (e.g. 432.0)."
            " Null for non-numeric labels.",
        )
        timepoint_order: int = Field(
            description="Sort key for time course order (e.g. 3)",
        )
        control_timing: str | None = Field(
            default=None,
            description="Experiment's control-arm timing: 'matched' (same"
            " time or growth state), 'baseline' (control sampled at another"
            " time) or 'mixed'. timepoint / growth_phase are the treatment"
            " arm's; see experiments[].design_notes.",
        )
        log2fc: float = Field(
            description="Log2 fold change (e.g. 3.591). Positive = up.",
        )
        padj: float | None = Field(
            description="Adjusted p-value (e.g. 1.13e-12)."
            " Null when the source reports no p-value (e.g. asterisk-marked"
            " tables: see significance_mark).",
        )
        significance_mark: int | None = Field(
            default=None,
            description="Asterisks the source table printed (0 = unmarked);"
            " only on experiments whose paper marks significance instead of"
            " printing p-values. Compare marks within one experiment.",
        )
        adjusted_p_value_below: float | None = Field(
            default=None,
            description="q bound the gene's mark certifies (the paper reports"
            " q below it). An inequality, not a p-value: filter with <=, never"
            " sort or combine. Only on marked rows.",
        )
        rank: int = Field(
            description="Rank by |log2FC| within experiment x timepoint;"
            " 1 = strongest (e.g. 77). KG property `rank_by_effect`."
            " Direction-blind and populated on EVERY reported edge — the"
            " only genome-wide rank on this row (see rank_up / rank_down).",
        )
        rank_up: int | None = Field(
            default=None,
            description="Rank by |log2FC| among significant_up genes"
            " within experiment x timepoint. Null if not significant_up."
            " 1 = strongest. NOT a genome-wide directional rank — it is"
            " populated only on the significant-up subset, so it cannot"
            " serve as a ranked list over all detected genes (e.g. for"
            " GSEA); sort `log2fc` yourself for that.",
        )
        rank_down: int | None = Field(
            default=None,
            description="Rank by |log2FC| among significant_down genes"
            " within experiment x timepoint. Null if not significant_down."
            " 1 = strongest. NOT a genome-wide directional rank —"
            " populated only on the significant-down subset (see rank_up).",
        )
        expression_status: Literal[
            "significant_up", "significant_down", "not_significant"
        ] = Field(
            description="Significance call using publication-specific"
            " threshold (e.g. 'significant_up')",
        )
        growth_phase: str | None = Field(
            default=None,
            description="Physiological state of the culture at this timepoint "
            "(e.g. 'exponential', 'nutrient_limited'). "
            "Timepoint-level condition — not gene-specific.",
        )
        low_signal_reason: str | None = Field(
            default=None,
            description="Why the KG flags this value low signal. Omitted when"
            " the row passed or the table was not assessed (see the"
            " experiment's low_signal_basis)."
            " Values: list_filter_values('low_signal_reason').",
        )
        # Verbose (present when verbose=True)
        experiment_name: str | None = Field(
            default=None,
            description="Human-readable experiment name",
        )
        treatment: str | None = Field(
            default=None,
            description="Treatment details"
            " (e.g. 'PRO99-lowN nutrient starvation')",
        )
        gene_category: str | None = Field(
            default=None,
            description="Gene functional category"
            " (e.g. 'Inorganic ion transport')",
        )
        omics_type: str | None = Field(
            default=None,
            description="Omics type (e.g. 'RNASEQ')",
        )
        coculture_partner: list[str] = Field(
            default_factory=list,
            description="Organisms sharing the culture (treatment and"
            " background partners, phage); [] when axenic",
        )
        table_scope: str | None = Field(
            default=None,
            description="What genes the source DE table contains"
            " (e.g. 'all_detected_genes'). Verbose only.",
        )
        table_scope_detail: str | None = Field(
            default=None,
            description="Free-text clarification of table_scope."
            " Verbose only.",
        )
        background_factors: list[str] = Field(
            default_factory=list,
            description="Background experimental factors."
            " Verbose only.",
        )

    class DifferentialExpressionByGeneResponse(BaseModel):
        organism_name: str = Field(
            description="Single organism for all results"
            " (e.g. 'Alteromonas macleodii HOT1A3')",
        )
        matching_genes: int = Field(
            description="Distinct genes in results after filters (e.g. 5)",
        )
        total_matching: int = Field(
            description="Total gene x experiment x timepoint rows"
            " matching filters (e.g. 15)",
        )
        rows_by_status: ExpressionStatusBreakdown = Field(
            description="Row counts by expression_status across all results",
        )
        median_abs_log2fc: float | None = Field(
            description="Median |log2FC| for significant rows only"
            " (e.g. 1.978). Null if no significant rows.",
        )
        max_abs_log2fc: float | None = Field(
            description="Max |log2FC| for significant rows only"
            " (e.g. 3.591). Null if no significant rows.",
        )
        experiment_count: int = Field(
            description="Number of matching experiments, uncapped (e.g. 1)"
            " — the `experiments` list may be capped to 10 on detail calls.",
        )
        rows_by_treatment_type: dict[str, int] = Field(
            description="Row counts by treatment type"
            " (e.g. {'nitrogen': 15})",
        )
        rows_by_background_factors: dict[str, int] = Field(
            description="Row counts by background factor"
            " (e.g. {'axenic': 10, 'diel': 5})",
        )
        rows_by_growth_phase: dict[str, int] = Field(
            default_factory=dict,
            description="Row counts by growth phase. Growth phase is a timepoint-level condition, not gene-specific.",
        )
        by_table_scope: dict[str, int] = Field(
            description="Row counts by experiment table_scope"
            " (e.g. {'all_detected_genes': 100, 'significant_only': 50})."
            " `all_detected_genes` keeps tested-absent (`not_significant`)"
            " rows; any other scope (`significant_only`,"
            " `significant_any_timepoint`, `filtered_subset`, `top_n`)"
            " collapses tested-absent with not-detected. Check before"
            " reading missing rows. See `docs://guide/conventions`.",
        )
        top_categories: list[ExpressionTopCategory] = Field(
            description="Top gene categories by significant gene count,"
            " max 5",
        )
        experiments: list[ExpressionByExperiment] = Field(
            description="Per-experiment summary, sorted by significant row"
            " count desc. Compact by default (experiment_id, treatment_type,"
            " table_scope, control_timing, design_notes (omitted when absent),"
            " is_time_course, matching_genes, rows_by_status, omics_type);"
            " verbose=True restores experiment_name,"
            " background_factors, coculture_partner, table_scope_detail,"
            " and the nested per-timepoint breakdown. Capped to the first 10"
            " entries; summary=True returns the full list — "
            " experiment_count always reflects the full count.",
        )
        experiments_truncated: bool | None = Field(default=None, description="True when the list was capped at 10 — `summary=True` returns the full list.")
        low_signal_row_count: int = Field(
            default=0,
            description="Matching rows the KG flags low signal (row"
            " low_signal_reason set; e.g. 0). Rows of tables without a"
            " low_signal_basis are never flagged.",
        )
        low_signal_excluded_count: int | None = Field(
            default=None,
            description="Rows dropped by exclude_low_signal=True (e.g. 0)."
            " Present only when exclude_low_signal is on.",
        )
        not_found: list[str] = Field(
            default_factory=list,
            description="Input locus_tags not found in KG",
        )
        no_expression: list[str] = Field(
            default_factory=list,
            description="Locus tags in KG with NO Changes_expression_of"
            " edge at all in the organism",
        )
        filtered_out: list[str] = Field(
            default_factory=list,
            description="Locus tags that DO have expression edges but none"
            " survive the active experiment_ids / direction /"
            " significant_only / growth_phases / treatment_type /"
            " background_factors filters — e.g. a growth_phases vocabulary"
            " typo, or requested experiments that don't report the gene."
            " Never confuse with no_expression.",
        )
        warnings: list[str] = Field(
            default_factory=list,
            description="Entries for filter values not in the live"
            " vocabulary, not_found locus_tags differing only by case,"
            " result experiments carrying data caveats, and those whose"
            " values the KG changed from the paper. Empty when clean.",
        )
        not_found_experiments: list[str] = Field(
            default_factory=list,
            description="Input experiment_ids not found in KG"
            " (empty unless experiment_ids was provided)",
        )
        not_matched_experiments: list[str] = Field(
            default_factory=list,
            description="experiment_ids in KG but with no"
            " Changes_expression_of edges satisfying the active filters"
            " (e.g. vesicle proteomics / metabolomics experiments that"
            " never wire up DE edges; or experiments where no row passes"
            " direction / significant_only / growth_phases /"
            " treatment_type / background_factors)."
            " Empty unless experiment_ids was provided.",
        )
        returned: int = Field(
            description="Rows in results (e.g. 5)",
        )
        offset: int = Field(default=0, description="Offset into full result set (e.g. 0)")
        truncated: bool = Field(
            description="True if total_matching > returned",
        )
        results: list[ExpressionRow] = Field(default_factory=list)

    @mcp.tool(
        tags={"expression", "genes"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def differential_expression_by_gene(
        ctx: Context,
        organism: OrganismSingleParam = None,
        locus_tags: Annotated[list[str] | None, Field(
            description="Gene locus tags. E.g. ['PMM0001', 'PMM0845']. "
                        "Get these from resolve_gene / gene_overview.",
        )] = None,
        experiment_ids: Annotated[list[str] | None, Field(
            description="Experiment IDs to restrict to. "
                        "Get these from list_experiments.",
        )] = None,
        direction: Annotated[Literal["up", "down", "both"] | None, Field(
            description="Filter by expression direction. `'up'` / `'down'` "
            "restrict to one arm. `'both'` is the union of significant up + "
            "significant down — functionally identical to "
            "`direction=None, significant_only=True`; pick whichever spelling "
            "is clearer at the call site. Default `None` = all statuses.",
        )] = None,
        significant_only: Annotated[bool, Field(
            description="If true, return only statistically significant"
                        " results.",
        )] = False,
        growth_phases: GrowthPhasesParam = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        exclude_low_signal: Annotated[bool, Field(
            description="If true, drop rows the KG flags low signal (row "
            "low_signal_reason set). Absent flag = passed or not assessed; check "
            "the experiment's low_signal_basis (list_experiments verbose).",
        )] = False,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
    ) -> DifferentialExpressionByGeneResponse:
        """DE rows for ONE organism (inferred from locus_tags / experiment_ids) — one row per gene × experiment × timepoint, sorted by |log2FC|.

        Use for row-level fold changes and timepoint dynamics; a cross-experiment rollup is `gene_response_profile`, cross-organism `differential_expression_by_ortholog`.
        Filters: organism, locus_tags, experiment_ids, direction, significant_only, growth_phases, treatment_type, background_factors.
        Returns: rows_by_status, by_table_scope, experiments, not_found, no_expression, filtered_out.
        docs://tools/differential_expression_by_gene; summary=True first.
        """
        await ctx.info(
            f"differential_expression_by_gene"
            f" organism={organism} locus_tags={locus_tags}"
            f" limit={limit} summary={summary}"
        )
        try:
            conn = _conn(ctx)
            data = api.differential_expression_by_gene(
                organism=organism,
                locus_tags=locus_tags,
                experiment_ids=experiment_ids,
                direction=direction,
                significant_only=significant_only,
                growth_phases=growth_phases,
                treatment_type=treatment_type,
                background_factors=background_factors,
                exclude_low_signal=exclude_low_signal,
                summary=summary,
                verbose=verbose,
                limit=limit,
                offset=offset,
                conn=conn,
            )

            # Build nested Pydantic models. `exp` only carries the keys the
            # api layer set (compact strips experiment_name,
            # background_factors, coculture_partner, table_scope_detail,
            # timepoints) — pass through only those keys so ExpressionByExperiment
            # (a SparseRow) omits them on the wire instead of serializing null.
            exp_models = []
            for exp in data["experiments"]:
                exp_kwargs = {k: v for k, v in exp.items() if k != "timepoints"}
                exp_kwargs["rows_by_status"] = ExpressionStatusBreakdown(
                    **exp["rows_by_status"]
                )
                if "timepoints" in exp:
                    exp_kwargs["timepoints"] = (
                        [
                            ExpressionTimepoint(
                                **{
                                    **tp,
                                    "rows_by_status": ExpressionStatusBreakdown(
                                        **tp["rows_by_status"]
                                    ),
                                }
                            )
                            for tp in exp["timepoints"]
                        ]
                        if exp["timepoints"] is not None
                        else None
                    )
                exp_models.append(ExpressionByExperiment(**exp_kwargs))

            top_cat_models = [
                ExpressionTopCategory(**c) for c in data["top_categories"]
            ]
            result_models = [
                ExpressionRow(**r) for r in data["results"]
            ]

            response = DifferentialExpressionByGeneResponse(
                organism_name=data["organism_name"],
                matching_genes=data["matching_genes"],
                total_matching=data["total_matching"],
                rows_by_status=ExpressionStatusBreakdown(
                    **data["rows_by_status"]
                ),
                median_abs_log2fc=data["median_abs_log2fc"],
                max_abs_log2fc=data["max_abs_log2fc"],
                experiment_count=data["experiment_count"],
                offset=data.get("offset", 0),
                rows_by_treatment_type=data["rows_by_treatment_type"],
                rows_by_background_factors=data["rows_by_background_factors"],
                rows_by_growth_phase=data.get("rows_by_growth_phase", {}),
                by_table_scope=data["by_table_scope"],
                top_categories=top_cat_models,
                experiments=exp_models,
                experiments_truncated=data.get("experiments_truncated"),
                low_signal_row_count=data.get("low_signal_row_count", 0),
                low_signal_excluded_count=data.get("low_signal_excluded_count"),
                not_found=data["not_found"],
                no_expression=data["no_expression"],
                filtered_out=data["filtered_out"],
                warnings=data["warnings"],
                not_found_experiments=data["not_found_experiments"],
                not_matched_experiments=data["not_matched_experiments"],
                returned=data["returned"],
                truncated=data["truncated"],
                results=result_models,
            )
            await ctx.info(
                f"Returning {response.returned} of {response.total_matching}"
                f" rows ({response.experiment_count} experiments)"
            )
            return response
        except ValueError as e:
            await ctx.warning(
                f"differential_expression_by_gene error: {e}"
            )
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(
                f"differential_expression_by_gene unexpected error: {e}"
            )
            raise ToolError(
                f"Error in differential_expression_by_gene: {e}"
            )

    # ------------------------------------------------------------------
    # search_homolog_groups
    # ------------------------------------------------------------------

    class SearchHomologGroupsResult(SparseRow):
        group_id: str = Field(description="OG identifier (e.g. 'cyanorak:CK_00000570')")
        group_name: str = Field(description="Raw OG name (e.g. 'CK_00000570')")
        consensus_gene_name: str | None = Field(default=None,
            description="Consensus gene name (e.g. 'psbB'). Often null.")
        consensus_product: str = Field(
            description="Consensus product (e.g. 'photosystem II chlorophyll-binding protein CP47')")
        source: str = Field(description="Source database (e.g. 'cyanorak')")
        taxonomic_level: str = Field(description="Taxonomic scope (e.g. 'curated')")
        specificity_rank: int = Field(description="0=curated, 1=family, 2=order, 3=domain (e.g. 0)")
        member_count: int = Field(description="Total genes in group (e.g. 9)")
        organism_count: int = Field(description="Distinct organisms (e.g. 9)")
        score: float = Field(description="Lucene relevance score (e.g. 5.23)")
        # verbose-only
        description: str | None = Field(default=None,
            description="Functional narrative from eggNOG (e.g. 'photosynthesis')")
        functional_description: str | None = Field(default=None,
            description="Derived from member gene roles (e.g. 'Photosynthesis and respiration > Photosystem II')")
        genera: list[str] | None = Field(default=None,
            description="Genera represented (e.g. ['Prochlorococcus', 'Synechococcus'])")
        has_cross_genus_members: str | None = Field(default=None,
            description="'cross_genus' or 'single_genus'")
        cyanorak_roles: list[dict] | None = Field(default=None,
            description="Consensus Cyanorak roles [{id, name}]. Verbose only.")
        cog_categories: list[dict] | None = Field(default=None,
            description="Consensus COG categories [{id, name}]. Verbose only.")

    class SearchHomologGroupsSourceBreakdown(BaseModel):
        source: str = Field(description="OG source (e.g. 'cyanorak')")
        count: int = Field(description="Groups from this source (e.g. 237)")

    class SearchHomologGroupsLevelBreakdown(BaseModel):
        taxonomic_level: str = Field(description="Taxonomic level (e.g. 'curated')")
        count: int = Field(description="Groups at this level (e.g. 237)")

    class SearchHomologGroupsResponse(BaseModel):
        total_entries: int = Field(description="Total OrthologGroup nodes in KG")
        total_matching: int = Field(description="Groups matching search + filters (e.g. 884)")
        by_source: list[SearchHomologGroupsSourceBreakdown] = Field(
            description="Groups per source, sorted by count desc")
        by_level: list[SearchHomologGroupsLevelBreakdown] = Field(
            description="Groups per taxonomic level, sorted by count desc")
        score_max: float | None = Field(default=None,
            description="Highest Lucene score (null if 0 matches, e.g. 6.13)")
        score_median: float | None = Field(default=None,
            description="Median Lucene score (null if 0 matches, e.g. 1.06)")
        top_cyanorak_roles: list[OntologyBreakdown] = Field(
            default_factory=list,
            description="Top 5 CyanorakRole annotations by frequency")
        top_cog_categories: list[OntologyBreakdown] = Field(
            default_factory=list,
            description="Top 5 CogFunctionalCategory annotations by frequency")
        returned: int = Field(description="Results in this response (0 when summary=true)")
        offset: int = Field(default=0, description="Offset into full result set (e.g. 0)")
        truncated: bool = Field(description="True if total_matching > returned")
        warnings: list[str] = Field(default_factory=list,
            description="Always [] (invalid enum params raise) — the field exists for envelope-shape parity with the other tools.")
        results: list[SearchHomologGroupsResult] = Field(
            default_factory=list, description="One row per matching ortholog group")

    @mcp.tool(
        tags={"homology", "search"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def search_homolog_groups(
        ctx: Context,
        search_text: Annotated[str, Field(
            description="Search query (Lucene syntax — boolean operators, "
            "phrase matching, wildcards). Searches consensus_product, "
            "consensus_gene_name, description, functional_description. "
            "See `docs://guide/conventions` for Lucene scoring.",
        )],
        source: Annotated[str | None, Field(
            description="Filter by OG source: 'cyanorak' or 'eggnog'.",
        )] = None,
        taxonomic_level: Annotated[str | None, Field(
            description="Filter by taxonomic level. "
            "E.g. 'curated', 'Prochloraceae', 'Bacteria'.",
        )] = None,
        max_specificity_rank: Annotated[int | None, Field(
            description="Cap group breadth. 0=curated only, 1=+family, "
            "2=+order, 3=+domain (all).",
            ge=0, le=3,
        )] = None,
        cyanorak_roles: Annotated[list[str] | None, Field(
            description="Filter by CyanorakRole term IDs. OR within list. "
            "E.g. ['cyanorak.role:G.3', 'cyanorak.role:J.8'].",
        )] = None,
        cog_categories: Annotated[list[str] | None, Field(
            description="Filter by CogFunctionalCategory term IDs. OR within list. "
            "E.g. ['cog.category:C', 'cog.category:J'].",
        )] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
    ) -> SearchHomologGroupsResponse:
        """Lucene search over ortholog groups (consensus product, consensus gene name, description).

        Use to find group IDs from text; for one gene's groups use `gene_homologs`, for member genes `genes_by_homolog_group`.
        Filters: search_text, source, taxonomic_level, max_specificity_rank, cyanorak_roles, cog_categories.
        Returns: by_source, by_level, score stats, top_cyanorak_roles, top_cog_categories; one row = one ortholog group.
        docs://tools/search_homolog_groups; summary=True first.
        """
        await ctx.info(f"search_homolog_groups search_text={search_text!r} "
                       f"source={source} limit={limit}")
        try:
            conn = _conn(ctx)
            data = api.search_homolog_groups(
                search_text, source=source,
                taxonomic_level=taxonomic_level,
                max_specificity_rank=max_specificity_rank,
                cyanorak_roles=cyanorak_roles,
                cog_categories=cog_categories,
                summary=summary, verbose=verbose, limit=limit, offset=offset, conn=conn,
            )
            by_source = [SearchHomologGroupsSourceBreakdown(**b) for b in data["by_source"]]
            by_level = [SearchHomologGroupsLevelBreakdown(**b) for b in data["by_level"]]
            top_cr = [OntologyBreakdown(**b) for b in data.get("top_cyanorak_roles", [])]
            top_cc = [OntologyBreakdown(**b) for b in data.get("top_cog_categories", [])]
            results = [SearchHomologGroupsResult(**r) for r in data["results"]]
            response = SearchHomologGroupsResponse(
                total_entries=data["total_entries"],
                total_matching=data["total_matching"],
                by_source=by_source,
                by_level=by_level,
                score_max=data["score_max"],
                score_median=data["score_median"],
                top_cyanorak_roles=top_cr,
                top_cog_categories=top_cc,
                returned=data["returned"],
                offset=data.get("offset", 0),
                truncated=data["truncated"],
                warnings=data.get("warnings", []),
                results=results,
            )
            await ctx.info(f"Returning {response.returned} of {response.total_matching} groups")
            return response
        except ValueError as e:
            await ctx.warning(f"search_homolog_groups error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"search_homolog_groups unexpected error: {e}")
            raise ToolError(f"Error in search_homolog_groups: {e}")

    # -----------------------------------------------------------------
    # genes_by_homolog_group
    # -----------------------------------------------------------------

    class GenesByHomologGroupResult(SparseRow):
        locus_tag: str = Field(description="Gene locus tag (e.g. 'PMM0315')")
        gene_name: str | None = Field(default=None,
            description="Gene name (e.g. 'psbB')")
        product: str | None = Field(default=None,
            description="Gene product (e.g. 'photosystem II chlorophyll-binding protein CP47')")
        organism_name: str = Field(
            description="Organism (e.g. 'Prochlorococcus MED4')")
        gene_category: str | None = Field(default=None,
            description="Functional category (e.g. 'Photosynthesis')")
        group_id: str = Field(
            description="Ortholog group ID (e.g. 'cyanorak:CK_00000570')")
        # verbose only
        gene_summary: str | None = Field(default=None,
            description="Concatenated summary text")
        function_description: str | None = Field(default=None,
            description="Curated functional description")
        consensus_product: str | None = Field(default=None,
            description="Group consensus product (e.g. 'photosystem II chlorophyll-binding protein CP47')")
        source: str | None = Field(default=None,
            description="OG source (e.g. 'cyanorak')")

    class HomologGroupOrganismBreakdown(BaseModel):
        organism_name: str = Field(
            description="Organism name (e.g. 'Prochlorococcus MED4')")
        count: int = Field(description="Member genes from this organism")

    class HomologGroupCladeBreakdown(BaseModel):
        genus: str | None = Field(
            description="Organism genus (e.g. 'Prochlorococcus'). Null when the KG has no genus.")
        clade: str | None = Field(
            description="Ecotype clade (e.g. 'HLII'). Labels repeat across genera ('III', '5.2'), so read it with genus. Null when the KG has no clade (e.g. Alteromonas).")
        organism_count: int = Field(
            description="Organisms in this genus + clade with ≥1 matched gene, union across input groups (e.g. 18)")
        organisms_in_clade: int = Field(
            description="All KG organisms with genes in this genus + clade — the denominator; ignores the organisms filter (e.g. 19)")
        gene_count: int = Field(
            description="Matched gene×group rows in this genus + clade (e.g. 30)")

    class HomologGroupCategoryBreakdown(BaseModel):
        category: str = Field(
            description="Gene category (e.g. 'Photosynthesis')")
        count: int = Field(description="Member genes in this category")

    class HomologGroupGroupBreakdown(BaseModel):
        group_id: str = Field(
            description="Ortholog group ID (e.g. 'cyanorak:CK_00000570')")
        count: int = Field(description="Member genes in this group")

    class GenesByHomologGroupResponse(BaseModel):
        total_matching: int = Field(
            description="Gene×group rows matching filters (e.g. 33)")
        total_genes: int = Field(
            description="Distinct genes (a gene in 2 input groups counted once, e.g. 30)")
        total_categories: int = Field(
            description="Distinct gene categories (e.g. 12)")
        offset: int = Field(default=0, description="Offset into full result set (e.g. 0)")
        genes_per_group_max: int = Field(
            description="Largest group's gene count (e.g. 13)")
        genes_per_group_median: float = Field(
            description="Median gene count across groups (e.g. 3.0)")
        by_organism: list[HomologGroupOrganismBreakdown] = Field(
            description="Member counts per organism, sorted by count desc (all)")
        top_categories: list[HomologGroupCategoryBreakdown] = Field(
            description="Top 5 gene categories by member count, sorted by count desc")
        top_groups: list[HomologGroupGroupBreakdown] = Field(
            description="Top 5 groups by member count, sorted by count desc")
        by_clade: list[HomologGroupCladeBreakdown] = Field(default_factory=list,
            description="Breadth per (genus, clade): organism_count of organisms_in_clade carry a member, sorted by genus then clade. Counts are a union over all input groups; call once per group for per-group breadth. Empty when nothing matched.")
        not_found_groups: list[str] = Field(default_factory=list,
            description="Input group_ids not found in KG")
        not_matched_groups: list[str] = Field(default_factory=list,
            description="Groups that exist but have 0 member genes after organism filter")
        not_found_organisms: list[str] = Field(default_factory=list,
            description="Organism filter values matching zero Gene nodes in KG")
        not_matched_organisms: list[str] = Field(default_factory=list,
            description="Organisms in KG but with zero genes in the requested groups")
        resolved_aliases: dict[str, list[str]] = Field(default_factory=dict,
            description="Bare group_ids (e.g. 'CK_00000570', 'COG0592@2') coerced to canonical prefixed form, {input: [canonical]}. Empty when none were coerced.")
        warnings: list[str] = Field(default_factory=list,
            description="Advisory diagnostics; empty when clean. Never changes which rows are returned.")
        returned: int = Field(description="Results in this response")
        truncated: bool = Field(
            description="True if total_matching > returned")
        results: list[GenesByHomologGroupResult] = Field(
            default_factory=list, description="One row per gene × group")

    @mcp.tool(
        tags={"genes", "homology"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def genes_by_homolog_group(
        ctx: Context,
        group_ids: Annotated[list[str], Field(
            description="Ortholog group IDs (from search_homolog_groups or "
            "gene_homologs). E.g. ['cyanorak:CK_00000570']. Bare ids are accepted "
            "(e.g. 'CK_00000570', 'COG0592@2') and coerced to canonical (see "
            "`resolved_aliases`).",
        )],
        organisms: OrganismsParam = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
    ) -> GenesByHomologGroupResponse:
        """Group IDs to their member genes per organism — one row per gene × group.

        Use to enumerate a group's members; for a gene's own groups use `gene_homologs`, for expression across organisms `differential_expression_by_ortholog`.
        Filters: group_ids, organisms.
        Returns: by_organism, by_clade, top_categories, top_groups, genes-per-group stats, and a not_found / not_matched pair for each of groups and organisms; one row = (locus_tag, group_id).
        docs://tools/genes_by_homolog_group; summary=True first.
        """
        await ctx.info(f"genes_by_homolog_group group_ids={group_ids} organisms={organisms}")
        try:
            conn = _conn(ctx)
            data = api.genes_by_homolog_group(
                group_ids, organisms=organisms,
                summary=summary, verbose=verbose, limit=limit, offset=offset, conn=conn,
            )
            by_organism = [HomologGroupOrganismBreakdown(**b) for b in data["by_organism"]]
            top_categories = [HomologGroupCategoryBreakdown(**b) for b in data["top_categories"]]
            top_groups = [HomologGroupGroupBreakdown(**b) for b in data["top_groups"]]
            by_clade = [HomologGroupCladeBreakdown(**b) for b in data.get("by_clade", [])]
            results = [GenesByHomologGroupResult(**r) for r in data["results"]]
            response = GenesByHomologGroupResponse(
                total_matching=data["total_matching"],
                total_genes=data["total_genes"],
                total_categories=data["total_categories"],
                genes_per_group_max=data["genes_per_group_max"],
                genes_per_group_median=data["genes_per_group_median"],
                by_organism=by_organism,
                top_categories=top_categories,
                top_groups=top_groups,
                by_clade=by_clade,
                not_found_groups=data["not_found_groups"],
                not_matched_groups=data["not_matched_groups"],
                not_found_organisms=data["not_found_organisms"],
                not_matched_organisms=data["not_matched_organisms"],
                resolved_aliases=data.get("resolved_aliases", {}),
                warnings=data.get("warnings", []),
                returned=data["returned"],
                offset=data.get("offset", 0),
                truncated=data["truncated"],
                results=results,
            )
            await ctx.info(f"Returning {response.returned} of {response.total_matching} gene×group rows")
            return response
        except ValueError as e:
            await ctx.warning(f"genes_by_homolog_group error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"genes_by_homolog_group unexpected error: {e}")
            raise ToolError(f"Error in genes_by_homolog_group: {e}")

    # -----------------------------------------------------------------
    # differential_expression_by_ortholog
    # -----------------------------------------------------------------

    class DifferentialExpressionByOrthologResult(SparseRow):
        # --- always present ---
        group_id: str = Field(
            description="Ortholog group ID"
            " (e.g. 'cyanorak:CK_00000570')",
        )
        consensus_gene_name: str | None = Field(
            description="Short gene name (e.g. 'psbB')."
            " Null for hypotheticals.",
        )
        consensus_product: str = Field(
            description="Group product description"
            " (e.g. 'photosystem II chlorophyll-binding protein CP47')",
        )
        experiment_id: str = Field(
            description="Experiment ID",
        )
        treatment_type: list[str] = Field(
            description="Treatment categories"
            " (e.g. ['nitrogen'])",
        )
        background_factors: list[str] = Field(
            default_factory=list,
            description="Background experimental factors",
        )
        organism_name: str = Field(
            description="Organism (e.g. 'Prochlorococcus MED4')",
        )
        coculture_partner: list[str] = Field(
            default_factory=list,
            description="Organisms sharing the culture (treatment and"
            " background partners, phage); [] when axenic",
        )
        timepoint: str | None = Field(
            description="Timepoint label (e.g. '24h')."
            " Null when edge has no label.",
        )
        timepoint_hours: float | None = Field(
            description="Numeric hours (e.g. 24.0)."
            " Null for non-numeric labels.",
        )
        timepoint_order: int = Field(
            description="Sort key for time course order (e.g. 3)",
        )
        control_timing: str | None = Field(
            default=None,
            description="Experiment's control-arm timing: 'matched' (same"
            " time or growth state), 'baseline' (control sampled at another"
            " time) or 'mixed'. timepoint / growth_phase are the treatment"
            " arm's; read design_notes via list_experiments(experiment_ids=...).",
        )
        genes_with_expression: int = Field(
            description="Group members with expression at this timepoint",
        )
        total_genes: int = Field(
            description="Total group members in this organism (computed)",
        )
        significant_up: int = Field(
            description="Genes significantly upregulated",
        )
        significant_down: int = Field(
            description="Genes significantly downregulated",
        )
        not_significant: int = Field(
            description="Genes not meeting significance threshold",
        )
        growth_phase: str | None = Field(
            default=None,
            description="Physiological state of the culture at this timepoint "
            "(e.g. 'exponential', 'nutrient_limited'). "
            "Timepoint-level condition — not gene-specific.",
        )
        # --- verbose only ---
        experiment_name: str | None = Field(
            default=None,
            description="Human-readable experiment name. Verbose only.",
        )
        treatment: str | None = Field(
            default=None,
            description="Detailed treatment string. Verbose only.",
        )
        omics_type: str | None = Field(
            default=None,
            description="Omics type (e.g. 'RNASEQ'). Verbose only.",
        )
        table_scope: str | None = Field(
            default=None,
            description="What genes the DE table contains. Verbose only.",
        )
        table_scope_detail: str | None = Field(
            default=None,
            description="Free-text clarification of table_scope."
            " Verbose only.",
        )

    class DifferentialExpressionByOrthologTopGroup(BaseModel):
        group_id: str = Field(
            description="Ortholog group ID",
        )
        consensus_gene_name: str | None = Field(
            description="Short gene name",
        )
        consensus_product: str = Field(
            description="Group product description",
        )
        significant_genes: int = Field(
            description="Distinct significant genes in this group",
        )
        total_genes: int = Field(
            description="Distinct genes with expression in this group",
        )

    class DifferentialExpressionByOrthologTopExperiment(BaseModel):
        experiment_id: str = Field(
            description="Experiment ID",
        )
        treatment_type: list[str] = Field(
            description="Treatment categories",
        )
        background_factors: list[str] = Field(
            default_factory=list,
            description="Background experimental factors",
        )
        organism_name: str = Field(
            description="Organism name",
        )
        significant_genes: int = Field(
            description="Distinct significant genes in this experiment"
            " across groups",
        )
        data_caveats: list[str] | None = Field(
            default=None,
            description="KG-curated problems with this DE table"
            " (e.g. ['fold_change_inflated_at_low_counts']); [] = none found."
            " Meanings: list_filter_values('data_caveats').",
        )
        fold_change_provenance: list[str] | None = Field(
            default=None,
            description="What the KG did to the published values"
            " (e.g. ['computed_by_kg']); not a data problem.",
        )

    class DEByOrthologOrganismBreakdown(BaseModel):
        organism_name: str = Field(
            description="Organism name (e.g. 'Prochlorococcus MED4')",
        )
        count: int = Field(
            description="Rows for this organism",
        )

    class DifferentialExpressionByOrthologResponse(BaseModel):
        total_matching: int = Field(
            description="Gene x experiment x timepoint rows"
            " matching all filters",
        )
        matching_genes: int = Field(
            description="Distinct genes with expression",
        )
        matching_groups: int = Field(
            description="Distinct groups with >=1 gene having expression",
        )
        experiment_count: int = Field(
            description="Distinct experiments in results",
        )
        median_abs_log2fc: float | None = Field(
            description="Median |log2FC| for significant rows."
            " Null if none.",
        )
        max_abs_log2fc: float | None = Field(
            description="Max |log2FC| for significant rows."
            " Null if none.",
        )
        results: list[DifferentialExpressionByOrthologResult] = Field(
            default_factory=list,
        )
        returned: int = Field(
            description="Rows in results",
        )
        offset: int = Field(default=0, description="Offset into full result set (e.g. 0)")
        truncated: bool = Field(
            description="True if more results exist than returned",
        )
        by_organism: list[DEByOrthologOrganismBreakdown] = Field(
            description="Rows per organism, sorted by count desc",
        )
        rows_by_status: dict[str, int] = Field(
            description="{significant_up, significant_down,"
            " not_significant}",
        )
        rows_by_treatment_type: dict[str, int] = Field(
            description="Row counts by treatment type",
        )
        rows_by_background_factors: dict[str, int] = Field(
            description="Row counts by background factor",
        )
        rows_by_growth_phase: dict[str, int] = Field(
            default_factory=dict,
            description="Row counts by growth phase. Growth phase is a timepoint-level condition, not gene-specific.",
        )
        by_table_scope: dict[str, int] = Field(
            description="Row counts by experiment table_scope."
            " `all_detected_genes` keeps tested-absent (`not_significant`)"
            " rows; any other scope (`significant_only`,"
            " `significant_any_timepoint`, `filtered_subset`, `top_n`)"
            " collapses tested-absent with not-detected."
            " See `docs://guide/conventions`.",
        )
        top_groups: list[DifferentialExpressionByOrthologTopGroup] = Field(
            default_factory=list,
            description="Top 5 groups by significant gene count",
        )
        top_experiments: list[DifferentialExpressionByOrthologTopExperiment] = Field(
            default_factory=list,
            description="Top 5 experiments by significant gene count",
        )
        not_found_groups: list[str] = Field(
            default_factory=list,
            description="Input group_ids not found in KG",
        )
        not_matched_groups: list[str] = Field(
            default_factory=list,
            description="Groups that exist but have 0 expression"
            " matching filters",
        )
        not_found_organisms: list[str] = Field(
            default_factory=list,
            description="Organism filter values matching zero genes in KG",
        )
        not_matched_organisms: list[str] = Field(
            default_factory=list,
            description="Organisms in KG but with zero expression"
            " in groups",
        )
        not_found_experiments: list[str] = Field(
            default_factory=list,
            description="Experiment IDs not found in KG",
        )
        not_matched_experiments: list[str] = Field(
            default_factory=list,
            description="Experiments that exist but have 0 expression"
            " edges to group members",
        )
        resolved_aliases: dict[str, list[str]] = Field(
            default_factory=dict,
            description="Bare group_ids (e.g. 'CK_00000570', 'COG0592@2') coerced to "
            "canonical prefixed form, {input: [canonical]}. Empty when none were coerced.",
        )
        low_signal_row_count: int = Field(
            default=0,
            description="Matching gene rows the KG flags low signal (e.g. 0)."
            " Tables without a low_signal_basis are never flagged.",
        )
        low_signal_excluded_count: int | None = Field(
            default=None,
            description="Gene rows dropped by exclude_low_signal=True (e.g. 0)."
            " Present only when exclude_low_signal is on.",
        )
        warnings: list[str] = Field(default_factory=list,
            description="Advisory diagnostics (incl. one naming result experiments that carry data caveats, one naming those whose values the KG changed from the paper); empty when clean. Never changes which rows are returned.")

    @mcp.tool(
        tags={"expression", "homology"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def differential_expression_by_ortholog(
        ctx: Context,
        group_ids: Annotated[list[str], Field(
            description="Ortholog group IDs (from search_homolog_groups or "
            "gene_homologs). E.g. ['cyanorak:CK_00000570']. Bare ids are accepted "
            "(e.g. 'CK_00000570', 'COG0592@2') and coerced to canonical (see "
            "`resolved_aliases`).",
        )],
        organisms: OrganismsParam = None,
        experiment_ids: Annotated[list[str] | None, Field(
            description="Filter to these experiments. "
            "Get IDs from list_experiments.",
        )] = None,
        direction: Annotated[Literal["up", "down", "both"] | None, Field(
            description="Filter by expression direction. `'up'` / `'down'` "
            "restrict to one arm. `'both'` is the union of significant up + "
            "significant down — functionally identical to "
            "`direction=None, significant_only=True`; pick whichever spelling "
            "is clearer at the call site. Default `None` = all statuses.",
        )] = None,
        significant_only: Annotated[bool, Field(
            description="If true, return only statistically significant"
            " rows.",
        )] = False,
        growth_phases: GrowthPhasesParam = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        exclude_low_signal: Annotated[bool, Field(
            description="If true, drop rows the KG flags low signal (row "
            "low_signal_reason set). Absent flag = passed or not assessed; check "
            "the experiment's low_signal_basis (list_experiments verbose).",
        )] = False,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
    ) -> DifferentialExpressionByOrthologResponse:
        """DE framed by ortholog group across organisms — one row per group × experiment × timepoint, values are member gene counts per status.

        Use to compare a group's response across strains; per-gene detail is `differential_expression_by_gene`, membership `genes_by_homolog_group`.
        Filters: group_ids, organisms, experiment_ids, direction, significant_only, growth_phases, treatment_type, background_factors.
        Returns: by_organism, rows_by_status, by_table_scope, top_groups, a not_found / not_matched pair per input.
        docs://tools/differential_expression_by_ortholog; summary=True first.
        """
        await ctx.info(
            f"differential_expression_by_ortholog"
            f" group_ids={group_ids} limit={limit}"
        )
        try:
            conn = _conn(ctx)
            data = api.differential_expression_by_ortholog(
                group_ids=group_ids,
                organisms=organisms,
                experiment_ids=experiment_ids,
                direction=direction,
                significant_only=significant_only,
                growth_phases=growth_phases,
                treatment_type=treatment_type,
                background_factors=background_factors,
                exclude_low_signal=exclude_low_signal,
                summary=summary,
                verbose=verbose,
                limit=limit,
                offset=offset,
                conn=conn,
            )
            # Build Pydantic models from dict results
            top_groups = [
                DifferentialExpressionByOrthologTopGroup(**g)
                for g in data["top_groups"]
            ]
            top_experiments = [
                DifferentialExpressionByOrthologTopExperiment(**e)
                for e in data["top_experiments"]
            ]
            results = [
                DifferentialExpressionByOrthologResult(**r)
                for r in data["results"]
            ]

            response = DifferentialExpressionByOrthologResponse(
                total_matching=data["total_matching"],
                matching_genes=data["matching_genes"],
                matching_groups=data["matching_groups"],
                experiment_count=data["experiment_count"],
                median_abs_log2fc=data["median_abs_log2fc"],
                max_abs_log2fc=data["max_abs_log2fc"],
                results=results,
                returned=data["returned"],
                offset=data.get("offset", 0),
                truncated=data["truncated"],
                by_organism=[DEByOrthologOrganismBreakdown(**b) for b in data["by_organism"]],
                rows_by_status=data["rows_by_status"],
                rows_by_treatment_type=data["rows_by_treatment_type"],
                rows_by_background_factors=data["rows_by_background_factors"],
                rows_by_growth_phase=data.get("rows_by_growth_phase", {}),
                by_table_scope=data["by_table_scope"],
                top_groups=top_groups,
                top_experiments=top_experiments,
                not_found_groups=data["not_found_groups"],
                not_matched_groups=data["not_matched_groups"],
                not_found_organisms=data["not_found_organisms"],
                not_matched_organisms=data["not_matched_organisms"],
                not_found_experiments=data["not_found_experiments"],
                not_matched_experiments=data["not_matched_experiments"],
                resolved_aliases=data.get("resolved_aliases", {}),
                low_signal_row_count=data.get("low_signal_row_count", 0),
                low_signal_excluded_count=data.get("low_signal_excluded_count"),
                warnings=data.get("warnings", []),
            )
            await ctx.info(
                f"Returning {response.returned} rows"
                f" ({response.matching_groups} groups,"
                f" {response.experiment_count} experiments)"
            )
            return response
        except ValueError as e:
            await ctx.warning(
                f"differential_expression_by_ortholog error: {e}"
            )
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(
                f"differential_expression_by_ortholog unexpected error: {e}"
            )
            raise ToolError(
                f"Error in differential_expression_by_ortholog: {e}"
            )

    # --- gene_response_profile ---

    class GeneResponseGroupSummary(SparseRow):
        experiments_total: int = Field(description="Total experiments for this group in the organism (e.g. 4)")
        experiments_tested: int = Field(description="Experiments where this gene has expression edges (e.g. 3)")
        experiments_up: int = Field(description="Experiments with significant_up in at least one timepoint (e.g. 3)")
        experiments_down: int = Field(description="Experiments with significant_down in at least one timepoint (e.g. 0)")
        timepoints_total: int = Field(description="Total timepoints across experiments for this group (e.g. 14)")
        timepoints_tested: int = Field(description="Timepoints where gene has an expression edge (e.g. 8)")
        timepoints_up: int = Field(description="Timepoints where gene is significant_up (e.g. 8)")
        timepoints_down: int = Field(description="Timepoints where gene is significant_down (e.g. 0)")
        up_best_rank: int | None = Field(default=None, description="Best (lowest) rank_up across significant_up timepoints. 1 = strongest. Present only when experiments_up > 0.")
        up_median_rank: float | None = Field(default=None, description="Median rank_up across significant_up timepoints. Present only when experiments_up > 0.")
        up_max_log2fc: float | None = Field(default=None, description="Largest positive log2FC across significant_up timepoints. Present only when experiments_up > 0.")
        down_best_rank: int | None = Field(default=None, description="Best (lowest) rank_down across significant_down timepoints. 1 = strongest. Present only when experiments_down > 0.")
        down_median_rank: float | None = Field(default=None, description="Median rank_down across significant_down timepoints. Present only when experiments_down > 0.")
        down_max_log2fc: float | None = Field(default=None, description="Most negative log2FC across significant_down timepoints. Present only when experiments_down > 0.")
        experiment_id: str | None = Field(default=None, description="Timepoint grain only. Experiment of this entry (e.g. '10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray').")
        timepoint: str | None = Field(default=None, description="Timepoint grain only. Time point label (e.g. '6h'); labels can repeat within an experiment, the key uses timepoint_order.")
        timepoint_order: int | None = Field(default=None, description="Timepoint grain only. Sort order of the time point within the experiment (e.g. 4).")
        timepoint_hours: float | None = Field(default=None, description="Timepoint grain only. Time in hours (e.g. 6.0); null when the KG has none (e.g. 'steady state').")

    class GeneResponseProfileResult(SparseRow):
        locus_tag: str = Field(description="Gene locus tag (e.g. 'PMM0370')")
        gene_name: str | None = Field(description="Gene name (e.g. 'cynA'). Null if unannotated.")
        product: str | None = Field(description="Gene product description (e.g. 'cyanate transporter')")
        gene_category: str | None = Field(description="Functional category (e.g. 'Inorganic ion transport')")
        groups_responded: list[str] = Field(description="Groups where gene is significant in at least one timepoint")
        groups_not_responded: list[str] = Field(description="Groups where expression edges exist but none significant")
        groups_tested_not_responded: list[str] = Field(description="Groups where every experiment is a significant-only table (table_scope significant_only / significant_any_timepoint) and the gene has no row: it missed the paper's cutoff or was not detected — the table cannot tell which. A weaker 'probably not responding', not a tested negative.")
        groups_not_known: list[str] = Field(description="Groups with no expression edge for this gene where at least one experiment is not a significant-only table — no basis for inference")
        response_summary: dict[str, GeneResponseGroupSummary] = Field(description="Per-group detail. Keys are treatment types, experiment IDs, or '<experiment_id>|<time_point_order>' depending on group_by.")
        groups_paralog_reported: list[str] | None = Field(default=None, description="Present only with paralog_aware=True. Groups with no row for the gene where a paralog is reported in the same table — maybe a collapsed probe or multi-mapped read. An inference, not a non-response.")
        paralog_reported: dict[str, list[str]] | None = Field(default=None, description="Present only with paralog_aware=True. Per groups_paralog_reported key, the paralog locus tags reported there (e.g. {'E|2': ['PMM1396']}).")

    class GeneResponseProfileResponse(BaseModel):
        organism_name: str | None = Field(description="Resolved organism name")
        genes_queried: int = Field(description="Count of input locus_tags (e.g. 17)")
        genes_with_response: int = Field(description="Genes with at least one significant expression edge (e.g. 15)")
        not_found: list[str] = Field(default_factory=list, description="Input locus_tags not found in KG")
        no_expression: list[str] = Field(default_factory=list, description="Gene exists but has NO Changes_expression_of edge at all in the organism")
        filtered_out: list[str] = Field(default_factory=list, description="Gene has expression edges but none survive the active experiment_ids / treatment_type / background_factors filters — e.g. a treatment_type vocabulary typo, or requested experiments that don't report the gene. Never confuse with no_expression. These genes (and no_expression genes) still get a result row, with empty response_summary and groups triaged by table scope.")
        warnings: list[str] = Field(default_factory=list, description="Entries for filter values not in the live vocabulary, not_found locus_tags differing only by case, contributing experiments carrying data caveats, and those whose values the KG changed from the paper. Empty when clean.")
        low_signal_excluded_count: int | None = Field(default=None, description="Expression edges dropped by exclude_low_signal=True (e.g. 0); ranks are not recomputed. Present only when exclude_low_signal is on.")
        returned: int = Field(description="Genes in results after pagination (e.g. 15)")
        offset: int = Field(description="Offset into paginated gene list (e.g. 0)")
        truncated: bool = Field(description="True if more genes available beyond returned + offset")
        results: list[GeneResponseProfileResult] = Field(default_factory=list)

    @mcp.tool(
        tags={"expression", "gene"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def gene_response_profile(
        ctx: Context,
        locus_tags: Annotated[list[str], Field(description="Gene locus tags. E.g. ['PMM0370', 'PMM0920']. Get these from resolve_gene / gene_overview.")],
        organism: OrganismSingleParam = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        experiment_ids: Annotated[list[str] | None, Field(description="Restrict to specific experiments. Get these from list_experiments.")] = None,
        group_by: Annotated[Literal["treatment_type", "experiment", "timepoint"], Field(description="Group response summary by treatment_type (across experiments), experiment (one entry per experiment), or timepoint (one entry per experiment x time point, key '<experiment_id>|<time_point_order>'; pair with experiment_ids — many entries per gene).")] = "treatment_type",
        exclude_low_signal: Annotated[bool, Field(description="If true, drop expression edges the KG flags low signal before rolling up; dropped edges count as not responded (the group still counts as tested). Ranks are not recomputed. Unflagged = passed or not assessed.")] = False,
        paralog_aware: Annotated[bool, Field(description="Opt-in, labelled inference: a group with no row for the gene where a paralog is reported in the same table moves to groups_paralog_reported (paralogs named in paralog_reported).")] = False,
        limit: LimitParam = 50,
        offset: OffsetParam = 0,
    ) -> GeneResponseProfileResponse:
        """Cross-experiment rollup for ONE organism (inferred from locus_tags) — one row per gene, responses per treatment, experiment or time point, broadest first.

        Use to see which treatments a gene set responds to; for log2FC per timepoint use `differential_expression_by_gene`.
        Filters: locus_tags, organism, treatment_type, background_factors, experiment_ids, group_by, exclude_low_signal, paralog_aware.
        Returns: genes_queried, genes_with_response, not_found, no_expression, filtered_out; one row = one gene with response_summary and groups_tested_not_responded.
        docs://tools/gene_response_profile.
        """
        await ctx.info(f"gene_response_profile locus_tags={locus_tags} group_by={group_by} limit={limit}")
        try:
            conn = _conn(ctx)
            data = api.gene_response_profile(
                locus_tags=locus_tags, organism=organism,
                treatment_type=treatment_type,
                background_factors=background_factors,
                experiment_ids=experiment_ids,
                group_by=group_by, exclude_low_signal=exclude_low_signal,
                paralog_aware=paralog_aware,
                limit=limit, offset=offset, conn=conn,
            )
            data["results"] = [
                GeneResponseProfileResult(
                    **{
                        **{k: v for k, v in r.items() if k != "response_summary"},
                        "response_summary": {
                            gk: GeneResponseGroupSummary(**gv)
                            for gk, gv in r["response_summary"].items()
                        },
                    }
                )
                for r in data["results"]
            ]
            response = GeneResponseProfileResponse(**data)
            await ctx.info(f"Returning {response.returned} of {response.genes_queried} genes ({response.genes_with_response} with response)")
            return response
        except ValueError as e:
            await ctx.warning(f"gene_response_profile error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"gene_response_profile unexpected error: {e}")
            raise ToolError(f"Error in gene_response_profile: {e}")

    # -----------------------------------------------------------------
    # de_table_qc
    # -----------------------------------------------------------------

    class DeTableQcTargetParalogFlag(BaseModel):
        locus_tag: str = Field(description="Target gene (e.g. 'PMM1396').")
        paralog: str = Field(description="Its paralog in this table (e.g. 'PMM0815'), from shared ortholog groups.")
        kind: Literal["duplicated", "collapsed"] = Field(
            description="'duplicated' = target and paralog reported with identical values; "
            "'collapsed' = target missing while the paralog is reported. An inference, not a probe map.")

    class DeTableQcResult(SparseRow):
        # compact
        experiment_id: str = Field(description="Experiment ID (e.g. '10.1038/ismej.2016.70_coculture_alteromonas_hot1a3_med4_rnaseq').")
        experiment_name: str | None = Field(default=None, description="Experiment display name (e.g. 'MED4 Coculture with Alteromonas HOT1A3 vs Pro99 medium growth conditions (RNASEQ)').")
        publication_doi: str | None = Field(default=None, description="Publication DOI (e.g. '10.1038/ismej.2016.70').")
        omics_type: str | None = Field(default=None, description="Omics platform ('RNASEQ', 'MICROARRAY', 'PROTEOMICS', 'EXOPROTEOMICS').")
        table_scope: str | None = Field(default=None, description="What genes the source DE table contains (e.g. 'all_detected_genes', 'significant_only'). Sets what a missing gene means; see absent_gene_means.")
        treatment_type: list[str] | None = Field(default=None, description="Treatment categories (e.g. ['coculture']).")
        timepoint: str | None = Field(default=None, description="Time point label, null if unlabeled (e.g. '24h').")
        timepoint_order: int = Field(description="Sort order within the experiment (e.g. 1). One row = one experiment x time point (one 'table').")
        timepoint_hours: float | None = Field(default=None, description="Time in hours, null if unknown.")
        data_caveats: list[str] | None = Field(default=None, description="KG-curated problems with this table (e.g. ['fold_change_inflated_at_low_counts']); [] = none found. Meanings in the envelope caveat_descriptions.")
        fold_change_provenance: list[str] | None = Field(default=None, description="What the KG did to the published values (e.g. ['computed_by_kg']); not a data problem.")
        fold_change_type: str | None = Field(default=None, description="Fold-change form of the source table ('log2' or 'signed_linear'); DE tools always return log2.")
        data_caveats_reviewed_on: str | None = Field(default=None, description="ISO date (YYYY-MM-DD) the KG last reviewed this table for caveats; null = not reviewed.")
        reported_gene_count: int | None = Field(default=None, description="Genes the table reports at this time point (e.g. 1700).")
        negative_fraction: float | None = Field(default=None, description="Fraction of reported genes with log2FC < 0 (e.g. 0.82). Far from 0.5 can mean a direction or normalization problem; read with table_scope.")
        median_log2fc: float | None = Field(default=None, description="Median log2FC over all reported genes (e.g. -1.1). Table-wide, not the targets'.")
        max_abs_log2fc: float | None = Field(default=None, description="Largest |log2FC| in the table (e.g. 15.4). Table-wide, not the targets'; includes low-signal edges (a capped infinite ratio shows as the cap, e.g. 10.0).")
        large_fc_not_significant_count: int | None = Field(default=None, description="Reported genes with |log2FC| > 5 called not significant (e.g. 291). 0 by construction in significant-only tables.")
        extreme_fc_count: int | None = Field(default=None, description="Reported genes with |log2FC| > 10 (e.g. 265). Usually near-zero-count genes with inflated fold changes.")
        low_signal_count: int | None = Field(default=None, description="Reported genes the KG flags low signal. None = not assessed (no low_signal_basis), not zero.")
        absent_gene_means: str | None = Field(default=None, description="What a missing gene means in this table (e.g. 'not_detected', 'not_on_array', 'not_significant_or_not_on_array', 'outside_published_subset'). Derived from table_scope x omics_type.")
        targets_total: int | None = Field(default=None, description="Found target genes (e.g. 6); same on every row.")
        targets_reported: int | None = Field(default=None, description="Presence only: targets the table reports at this time point (e.g. 5). No values. In a significant-only table this equals targets significant.")
        targets_low_signal: int | None = Field(default=None, description="Presence only: reported targets flagged low signal (e.g. 0). None = not assessed (no low_signal_basis).")
        paralog_identical_groups: int | None = Field(default=None, description="Table-wide: groups of paralogs reported with identical log2FC and adjusted p-value (zero fold changes ignored; e.g. 4). Hints at collapsed probes or shared reads.")
        absent_genes_with_reported_paralog: int | None = Field(default=None, description="Table-wide, all_detected_genes tables only (else None): genes missing here while a paralog is reported (e.g. 12).")
        targets_duplicated_with_paralog: int | None = Field(default=None, description="Presence only: reported targets in an identical-value paralog group (e.g. 2).")
        missing_targets_with_reported_paralog: int | None = Field(default=None, description="Presence only: missing targets whose paralog is reported here (e.g. 1). Read with absent_gene_means.")
        # verbose
        data_notes: str | None = Field(default=None, description="Verbose only. Curator note on the table; present only when the KG has one.")
        table_scope_detail: str | None = Field(default=None, description="Verbose only. Free-text clarification of table_scope (e.g. 'FDR < 0.05 and |logFC| > 0.8').")
        low_signal_basis: str | None = Field(default=None, description="Verbose only. How the KG assessed low-signal genes here; null = not assessed.")
        missing_targets: list[str] | None = Field(default=None, description="Verbose only. Presence only: targets the table does not report at this time point (e.g. ['PMM1396']).")
        target_paralog_flags: list[DeTableQcTargetParalogFlag] = Field(default_factory=list, description="Verbose only. Per target: a paralog it duplicates or that stands in for it here.")
        paralog_identical_group_members: list[list[str]] | None = Field(default=None, description="Verbose only. Locus tags per identical-value paralog group (e.g. [['PMM0816', 'PMM1397']]); first 20 groups.")
        paralog_identical_group_members_truncated: bool | None = Field(default=None, description="Verbose only. True when paralog_identical_group_members was capped at 20 groups.")

    class DeTableQcByTarget(BaseModel):
        locus_tag: str = Field(description="Target gene (e.g. 'PMM0815').")
        tables_in_scope: int = Field(description="Tables (experiment x time point rows) in scope (e.g. 83).")
        tables_reported: int = Field(description="Presence only: tables reporting this gene (e.g. 40). No values.")
        tables_low_signal: int | None = Field(default=None, description="Tables where this gene is flagged low signal. None = no table in scope has a low_signal_basis (not assessed).")
        tables_duplicated_with_paralog: int = Field(description="Tables where this gene shares identical values with a paralog (e.g. 9).")
        tables_missing_with_reported_paralog: int = Field(description="Tables missing this gene while a paralog is reported (e.g. 2).")

    class DeTableQcDataCaveatBreakdown(BaseModel):
        data_caveat: str = Field(description="Caveat (e.g. 'fold_change_inflated_at_low_counts').")
        count: int = Field(description="Experiments in scope carrying it.")

    class DeTableQcProvenanceBreakdown(BaseModel):
        fold_change_provenance: str = Field(description="Provenance value (e.g. 'computed_by_kg').")
        count: int = Field(description="Experiments in scope with it.")

    class DeTableQcTableScopeBreakdown(BaseModel):
        table_scope: str = Field(description="Table scope (e.g. 'all_detected_genes').")
        count: int = Field(description="Rows (experiment x time point) in scope.")

    class DeTableQcOmicsBreakdown(BaseModel):
        omics_type: str = Field(description="Omics platform (e.g. 'MICROARRAY').")
        count: int = Field(description="Rows (experiment x time point) in scope.")

    class DeTableQcAbsentMeansBreakdown(BaseModel):
        absent_gene_means: str = Field(description="What a missing gene means (e.g. 'not_significant_or_not_on_array').")
        count: int = Field(description="Rows (experiment x time point) in scope.")

    class DeTableQcResponse(BaseModel):
        organism_name: str | None = Field(default=None, description="The one organism of the targets (e.g. 'Prochlorococcus MED4'); null when no tag is found.")
        total_matching: int = Field(description="Rows (experiment x time point) in scope (e.g. 83).")
        experiment_count: int = Field(description="Distinct experiments in scope (e.g. 37).")
        targets_found: int = Field(description="Input locus tags that exist as genes (e.g. 6).")
        by_data_caveat: list[DeTableQcDataCaveatBreakdown] = Field(default_factory=list, description="Experiments in scope per caveat, count desc.")
        by_fold_change_provenance: list[DeTableQcProvenanceBreakdown] = Field(default_factory=list, description="Experiments in scope per fold_change_provenance value, count desc.")
        by_table_scope: list[DeTableQcTableScopeBreakdown] = Field(default_factory=list, description="Rows in scope per table_scope, count desc.")
        by_omics_type: list[DeTableQcOmicsBreakdown] = Field(default_factory=list, description="Rows in scope per omics platform, count desc.")
        by_absent_gene_means: list[DeTableQcAbsentMeansBreakdown] = Field(default_factory=list, description="Rows in scope per absent_gene_means value, count desc.")
        unreviewed_experiment_count: int = Field(default=0, description="Experiments in scope with no data_caveats_reviewed_on date.")
        caveat_descriptions: dict[str, str] = Field(default_factory=dict, description="One description per caveat present in scope (e.g. {'comparison_direction_unclear': '...'}); full list: list_filter_values('data_caveats').")
        provenance_descriptions: dict[str, str] = Field(default_factory=dict, description="One description per fold_change_provenance value present in scope (e.g. {'sign_reversed_by_kg': '...'}); full list: list_filter_values('fold_change_provenance').")
        by_target: list[DeTableQcByTarget] = Field(default_factory=list, description="Every found target (no cap), least covered first: tables_reported asc, then paralog flags desc.")
        targets_never_reported: list[str] = Field(default_factory=list, description="Found targets no table in scope reports (e.g. ['PMM0958']).")
        not_found: list[str] = Field(default_factory=list, description="Input locus tags with no gene in the KG.")
        not_matched: list[str] = Field(default_factory=list, description="Genes that exist, but their organism has no DE experiment in scope (e.g. genome-only strains); zero rows.")
        not_found_experiments: list[str] = Field(default_factory=list, description="Input experiment_ids unknown to the KG.")
        not_matched_experiments: list[str] = Field(default_factory=list, description="Input experiment_ids that exist but are not DE experiments of the targets' organism.")
        warnings: list[str] = Field(default_factory=list, description="Filter values not in the live vocabulary, caveated experiments in scope, experiments whose values the KG changed from the paper, and not_found tags differing only by case. Empty when clean.")
        returned: int = Field(description="Rows in results (e.g. 50).")
        truncated: bool = Field(description="True if total_matching > offset + returned.")
        offset: int = Field(default=0, description="Offset into the full row list (e.g. 0).")
        results: list[DeTableQcResult] = Field(default_factory=list, description="One row per experiment x time point, sorted by experiment_id, timepoint_order (empty when summary=True).")

    @mcp.tool(
        tags={"expression", "quality", "batch"},
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    async def de_table_qc(
        ctx: Context,
        locus_tags: Annotated[list[str], Field(
            description="Target genes to check the DE tables against (locus tags of ONE "
                        "organism, e.g. ['PMM0815', 'PMM1396']). Only presence is reported, "
                        "never values.",
            min_length=1,
        )],
        organism: OrganismFromTagsSingleParam = None,
        experiment_ids: Annotated[list[str] | None, Field(
            description="Check only these experiments. Default: all DE experiments of the "
                        "targets' organism. Unknown ids go to not_found_experiments; ids of "
                        "another organism or of non-DE experiments go to not_matched_experiments.",
        )] = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        omics_type: OmicsTypeParam = None,
        table_scope: Annotated[list[str] | None, Field(
            description="Restrict to these table scopes (e.g. ['all_detected_genes']). "
                        "Valid values: list_filter_values(filter_type='table_scope').",
        )] = None,
        publication_dois: PublicationDoisParam = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 50,
        offset: OffsetParam = 0,
    ) -> DeTableQcResponse:
        """Check DE tables against ONE organism's target genes: per experiment × time point, caveats, table stats, targets reported, meaning of a missing gene, paralog hints. No values.

        Use before reading DE values. Routing: pick experiment_ids, then differential_expression_by_gene or pathway_enrichment; caveats: list_filter_values('data_caveats').
        Filters: locus_tags, organism, experiment_ids, omics_type, table_scope, publication / condition filters.
        Returns: by_target, by_data_caveat, caveat_descriptions, targets_never_reported, not_matched.
        docs://tools/de_table_qc; docs://analysis/expression
        """
        await ctx.info(
            f"de_table_qc locus_tags={len(locus_tags)} organism={organism}"
            f" experiment_ids={experiment_ids} summary={summary} limit={limit}"
        )
        try:
            conn = _conn(ctx)
            data = api.de_table_qc(
                locus_tags=locus_tags,
                organism=organism,
                experiment_ids=experiment_ids,
                treatment_type=treatment_type,
                background_factors=background_factors,
                omics_type=omics_type,
                table_scope=table_scope,
                publication_dois=publication_dois,
                summary=summary,
                verbose=verbose,
                limit=limit,
                offset=offset,
                conn=conn,
            )
            response = DeTableQcResponse(**{
                **data,
                "results": [DeTableQcResult(**r) for r in data.get("results", [])],
            })
            await ctx.info(
                f"Returning {response.returned} of {response.total_matching} rows"
                f" ({response.experiment_count} experiments,"
                f" {response.targets_found} targets found)"
            )
            return response
        except ValueError as e:
            await ctx.warning(f"de_table_qc error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"de_table_qc unexpected error: {e}")
            raise ToolError(f"Error in de_table_qc: {e}")

    # -----------------------------------------------------------------
    # list_clustering_analyses
    # -----------------------------------------------------------------

    class GeneClusterOrganismBreakdown(BaseModel):
        organism_name: str
        count: int

    class GeneClusterTypeBreakdown(BaseModel):
        cluster_type: str
        count: int

    class GeneClusterTreatmentBreakdown(BaseModel):
        treatment_type: str
        count: int

    class GeneClusterBackgroundFactorBreakdown(BaseModel):
        background_factor: str
        count: int

    class GeneClusterOmicsBreakdown(BaseModel):
        omics_type: str
        count: int

    class InlineCluster(BaseModel):
        cluster_id: str = Field(
            description="GeneCluster node ID (e.g. 'cluster:msb4100087:med4_kmeans_nstarvation:8')")
        name: str = Field(
            description="Cluster name (e.g. 'MED4 cluster 1 (up, N transport)')")
        member_count: int = Field(
            description="Number of genes in this cluster")
        # verbose-only
        functional_description: str | None = Field(default=None,
            description="What the cluster genes ARE")
        expression_dynamics: str | None = Field(default=None,
            description="Expression dynamics label (e.g. 'periodic in L:D only')")
        temporal_pattern: str | None = Field(default=None,
            description="Detailed temporal pattern description")

    class ListClusteringAnalysesResult(SparseRow):
        analysis_id: str = Field(
            description="ClusteringAnalysis node ID (e.g. 'clustering_analysis:msb4100087:med4_kmeans_nstarvation')")
        name: str = Field(
            description="Analysis name (e.g. 'MED4 nitrogen stress response clustering')")
        organism_name: str = Field(
            description="Organism (e.g. 'Prochlorococcus MED4')")
        cluster_method: str | None = Field(default=None,
            description="Clustering method, free text (e.g. 'K-means (K=9)', 'Fuzzy c-means (K=5)')")
        cluster_type: str = Field(
            description="Cluster category (e.g. 'condition_comparison')")
        cluster_count: int = Field(
            description="Number of clusters in this analysis")
        total_gene_count: int = Field(
            description="Total genes across all clusters")
        treatment_type: list[str] = Field(
            description="Treatment types (e.g. ['nitrogen', 'coculture'])")
        growth_phases: list[str] = Field(default_factory=list, description="Distinct growth phases. Physiological state of the culture at sampling — timepoint-level, not gene-specific.")
        background_factors: list[str] = Field(default_factory=list,
            description="Background experimental factors (e.g. ['axenic', 'light'])")
        omics_type: str | None = Field(default=None,
            description="Omics data type (e.g. 'MICROARRAY')")
        experiment_ids: list[str] = Field(default_factory=list,
            description="Linked experiment IDs")
        clusters: list["InlineCluster"] = Field(default_factory=list,
            description="Clusters belonging to this analysis")
        score: float | None = Field(default=None,
            description="Lucene relevance score (only when search_text used)")
        # verbose-only
        treatment: str | None = Field(default=None,
            description="Free-text condition description")
        light_condition: str | None = Field(default=None,
            description="Light regime, free text (e.g. 'continuous light', '14:10 light:dark cycle')")
        experimental_context: str | None = Field(default=None,
            description="Full experimental context description")

    class ListClusteringAnalysesResponse(BaseModel):
        total_entries: int = Field(
            description="Total analyses in KG (before filters)")
        total_matching: int = Field(
            description="Analyses matching current filters")
        by_organism: list["GeneClusterOrganismBreakdown"] = Field(
            description="Analyses per organism")
        by_cluster_type: list["GeneClusterTypeBreakdown"] = Field(
            description="Analyses per cluster type")
        by_treatment_type: list["GeneClusterTreatmentBreakdown"] = Field(
            description="Analyses per treatment type")
        by_background_factors: list["GeneClusterBackgroundFactorBreakdown"] = Field(
            description="Analyses per background factor")
        by_omics_type: list["GeneClusterOmicsBreakdown"] = Field(
            description="Analyses per omics type")
        by_growth_phase: list["GrowthPhaseBreakdown"] = Field(
            default_factory=list, description="Analysis counts per growth phase, sorted by count descending")
        score_max: float | None = Field(default=None,
            description="Highest Lucene score (search only)")
        score_median: float | None = Field(default=None,
            description="Median Lucene score (search only)")
        returned: int = Field(description="Results in this response")
        offset: int = Field(default=0, description="Offset into result set")
        truncated: bool = Field(
            description="True if total_matching > offset + returned")
        warnings: list[str] = Field(default_factory=list, description="A closed-vocabulary filter value (cluster_type / treatment_type / background_factors / growth_phases / omics_type) not found in the live vocabulary (see list_filter_values), or an organism that matches no OrganismTaxon. Advisory only — never changes which rows are returned. Empty when clean.")
        results: list["ListClusteringAnalysesResult"] = Field(
            default_factory=list, description="One row per clustering analysis")

    @mcp.tool(
        tags={"clusters", "search"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False},
    )
    async def list_clustering_analyses(
        ctx: Context,
        search_text: Annotated[str | None, Field(
            description="Lucene full-text query over analysis name, cluster names, "
            "functional/behavioral descriptions, experimental_context. "
            "Results ranked by score.",
        )] = None,
        organism: OrganismParam = None,
        cluster_type: Annotated[str | None, Field(
            description="Filter by cluster type. Live vocabulary: "
                        "list_filter_values(filter_type='cluster_type'). Offline examples: "
                        + ", ".join(f"'{v}'" for v in sorted(VALID_CLUSTER_TYPES)) + ".",
        )] = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        growth_phases: GrowthPhasesParam = None,
        omics_type: OmicsTypeParam = None,
        publication_dois: PublicationDoisParam = None,
        experiment_ids: Annotated[list[str] | None, Field(
            description="Filter by experiment IDs.",
        )] = None,
        analysis_ids: Annotated[list[str] | None, Field(
            description="Filter by analysis IDs.",
        )] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
    ) -> ListClusteringAnalysesResponse:
        """Published clustering analyses with their GeneCluster children inlined; Lucene over analysis and cluster names, descriptions and context.

        Use to discover an analysis_id or cluster_ids; for a cluster's members use `genes_in_cluster`, for one gene's memberships `gene_clusters_by_gene`.
        Filters: search_text, organism, cluster_type, analysis_ids, plus the omics / publication / experiment / condition filters.
        Returns: by_organism, by_cluster_type, by_treatment_type, by_omics_type, score stats; one row = one analysis with its clusters.
        docs://tools/list_clustering_analyses; summary=True first.
        """
        await ctx.info(f"list_clustering_analyses search_text={search_text!r} "
                       f"organism={organism} limit={limit}")
        try:
            conn = _conn(ctx)
            data = api.list_clustering_analyses(
                search_text=search_text, organism=organism,
                cluster_type=cluster_type, treatment_type=treatment_type,
                background_factors=background_factors,
                growth_phases=growth_phases,
                omics_type=omics_type, publication_dois=publication_dois,
                experiment_ids=experiment_ids, analysis_ids=analysis_ids,
                summary=summary, verbose=verbose, limit=limit, offset=offset,
                conn=conn,
            )
            by_organism = [GeneClusterOrganismBreakdown(**b)
                           for b in data["by_organism"]]
            by_cluster_type = [GeneClusterTypeBreakdown(**b)
                               for b in data["by_cluster_type"]]
            by_treatment_type = [GeneClusterTreatmentBreakdown(**b)
                                 for b in data["by_treatment_type"]]
            by_background_factors = [GeneClusterBackgroundFactorBreakdown(**b)
                                     for b in data["by_background_factors"]]
            by_omics_type = [GeneClusterOmicsBreakdown(**b)
                             for b in data["by_omics_type"]]
            by_growth_phase = [GrowthPhaseBreakdown(**b)
                               for b in data.get("by_growth_phase", [])]
            results = [
                ListClusteringAnalysesResult(
                    **{k: v for k, v in r.items() if k != "clusters"},
                    clusters=[InlineCluster(**c) for c in r.get("clusters", [])],
                )
                for r in data["results"]
            ]
            response = ListClusteringAnalysesResponse(
                total_entries=data["total_entries"],
                total_matching=data["total_matching"],
                by_organism=by_organism,
                by_cluster_type=by_cluster_type,
                by_treatment_type=by_treatment_type,
                by_background_factors=by_background_factors,
                by_omics_type=by_omics_type,
                by_growth_phase=by_growth_phase,
                score_max=data.get("score_max"),
                score_median=data.get("score_median"),
                returned=data["returned"],
                offset=data.get("offset", 0),
                truncated=data["truncated"],
                warnings=data.get("warnings", []),
                results=results,
            )
            await ctx.info(f"Returning {response.returned} of "
                           f"{response.total_matching} analyses")
            return response
        except ValueError as e:
            await ctx.warning(f"list_clustering_analyses error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"list_clustering_analyses unexpected error: {e}")
            raise ToolError(f"Error in list_clustering_analyses: {e}")

    # ── gene_derived_metrics breakdowns ────────────────────────────────

    class GeneDmValueKindBreakdown(BaseModel):
        value_kind: Literal["numeric", "boolean", "categorical"] = Field(
            description="DM value kind.")
        count: int = Field(description="Rows of this value_kind.")

    class GeneDmMetricTypeBreakdown(BaseModel):
        metric_type: str = Field(description="DM metric_type tag.")
        count: int = Field(description="Rows of this metric_type.")

    class GeneDmMetricBreakdown(BaseModel):
        derived_metric_id: str = Field(description="Unique DM id.")
        name: str = Field(description="Human-readable DM name.")
        metric_type: str = Field(description="Category tag.")
        value_kind: Literal["numeric", "boolean", "categorical"] = Field(
            description="Routes to the matching genes_by_*_metric drill-down.")
        count: int = Field(description="Rows contributed by this DM.")

    class GeneDmCompartmentBreakdown(BaseModel):
        compartment: str = Field(
            description="Sample compartment ('whole_cell', 'vesicle', etc.).")
        count: int = Field(description="Rows in this compartment.")

    class GeneDmTreatmentBreakdown(BaseModel):
        treatment_type: str = Field(description="Treatment type.")
        count: int = Field(description="Rows touching this treatment.")

    class GeneDmBackgroundFactorBreakdown(BaseModel):
        background_factor: str = Field(description="Background experimental factor.")
        count: int = Field(description="Rows under this factor.")

    class GeneDmPublicationBreakdown(BaseModel):
        publication_doi: str = Field(description="Parent publication DOI.")
        count: int = Field(description="Rows from this publication.")

    class GeneDmOrganismBreakdown(BaseModel):
        organism_name: str = Field(description="Organism (e.g. 'Prochlorococcus MED4').")
        count: int = Field(description="Gene × DM rows from this organism.")

    class GeneDerivedMetricsResult(SparseRow):
        # ── compact (always populated by api/) ──────────────────────────
        locus_tag: str = Field(description="Gene locus tag (e.g. 'PMM1714').")
        gene_name: str | None = Field(
            default=None,
            description="Gene name (e.g. 'dnaN') — null when KG has no name.")
        derived_metric_id: str = Field(
            description="Unique parent-DM id. Pass to `derived_metric_ids` "
                        "on genes_by_*_metric drill-downs to pin this exact "
                        "DM. metric_type, compartment, publication_doi etc. "
                        "are available in verbose mode or via "
                        "list_derived_metrics(derived_metric_ids=[...]).")
        value_kind: Literal["numeric", "boolean", "categorical"] = Field(
            description="Determines how to interpret `value`. Routes to the "
                        "matching genes_by_*_metric drill-down.")
        name: str = Field(
            description="Human-readable DM name (e.g. 'Transcript:protein "
                        "amplitude ratio'). Saves a round-trip to "
                        "list_derived_metrics for opaque metric_type codes.")
        value: float | str = Field(
            description="Polymorphic measurement: float on numeric rows, "
                        "'flagged'/'not_flagged' string on boolean rows, category "
                        "string on categorical rows. Branch on `value_kind`.")
        rankable: bool = Field(
            description="Echoed from parent DM. True iff this row's `value` "
                        "carries rank/percentile/bucket extras.")
        has_p_value: bool = Field(
            description="Echoed from parent DM. True iff adjusted_p_value/"
                        "significant carry data. No DM in current KG has p-values.")
        rank_by_metric: int | None = Field(
            default=None,
            description="Rank by metric value (1 = highest). Populated only "
                        "when parent DM rankable=True.")
        metric_percentile: float | None = Field(
            default=None,
            description="Percentile within metric distribution (0-100). "
                        "Same gate as rank_by_metric.")
        metric_bucket: str | None = Field(
            default=None,
            description="Bucket label ('top_decile', 'top_quartile', 'mid', "
                        "'low'). Same gate as rank_by_metric.")
        adjusted_p_value: float | None = Field(
            default=None,
            description="BH-adjusted p-value. Populated only when parent DM "
                        "has_p_value=True. No DM in current KG has p-values; "
                        "Cypher RETURN omits this column.")
        significant: bool | None = Field(
            default=None,
            description="Significance flag at the DM's p_value_threshold. "
                        "Same gate as adjusted_p_value.")
        # ── verbose adds (default None / [] when verbose=False) ─────────
        metric_type: str | None = Field(
            default=None,
            description="Category tag for this DM (e.g. 'damping_ratio'). "
                        "Verbose only.")
        field_description: str | None = Field(
            default=None,
            description="Detailed explanation of what this DM measures. "
                        "Verbose only.")
        unit: str | None = Field(
            default=None,
            description="Measurement unit (e.g. 'hours', 'log2'). "
                        "Verbose only.")
        allowed_categories: list[str] | None = Field(
            default=None,
            description="Valid category strings — non-null only on "
                        "categorical rows. Verbose only.")
        compartment: str | None = Field(
            default=None,
            description="Sample compartment. Verbose only.")
        treatment_type: list[str] = Field(
            default_factory=list,
            description="Treatment type(s) for the parent experiment. "
                        "Verbose only.")
        background_factors: list[str] = Field(
            default_factory=list,
            description="Background experimental factors (may be empty). "
                        "Verbose only.")
        publication_doi: str | None = Field(
            default=None,
            description="Parent publication DOI. Verbose only.")
        treatment: str | None = Field(
            default=None,
            description="Treatment description in plain language. Verbose only.")
        light_condition: str | None = Field(
            default=None,
            description="Light regime. Verbose only.")
        experimental_context: str | None = Field(
            default=None,
            description="Longer experimental setup description. Verbose only.")
        p_value: float | None = Field(
            default=None,
            description="Raw p-value. Populated only when parent DM "
                        "has_p_value=True (none in current KG). Verbose only.")
        organism_name: str | None = Field(
            default=None,
            description="Organism of the gene (e.g. 'Prochlorococcus MED4'). "
                        "Verbose only.")

    class GeneDerivedMetricsResponse(BaseModel):
        total_matching: int = Field(
            description="Gene × DM rows matching all filters.")
        total_derived_metrics: int = Field(
            description="Distinct DMs touching the input genes after filters.")
        genes_with_metrics: int = Field(
            description="Input genes with >=1 matching DM row.")
        genes_without_metrics: int = Field(
            description="Input genes present in KG but with zero matching "
                        "DM rows after filters.")
        not_found: list[str] = Field(
            default_factory=list,
            description="Input locus_tags absent from the KG (echo).")
        not_matched: list[str] = Field(
            default_factory=list,
            description="Input locus_tags in KG but with zero DM rows after "
                        "filters (includes kind-mismatch when value_kind set).")
        by_value_kind: list[GeneDmValueKindBreakdown] = Field(
            description="Rows per value_kind.")
        by_metric_type: list[GeneDmMetricTypeBreakdown] = Field(
            description="Rows per metric_type — coarse rollup; same "
                        "metric_type may aggregate across publications.")
        by_metric: list[GeneDmMetricBreakdown] = Field(
            description="Rows per unique DerivedMetric — fine breakdown that "
                        "disambiguates within a metric_type. Each entry "
                        "embeds name, metric_type, and value_kind so "
                        "derived_metric_ids can be picked for downstream "
                        "drill-down. Sorted by count desc.")
        by_compartment: list[GeneDmCompartmentBreakdown] = Field(
            description="Rows per compartment.")
        by_treatment_type: list[GeneDmTreatmentBreakdown] = Field(
            description="Rows per treatment_type (flattened).")
        by_background_factors: list[GeneDmBackgroundFactorBreakdown] = Field(
            description="Rows per background factor (flattened).")
        by_publication: list[GeneDmPublicationBreakdown] = Field(
            description="Rows per parent publication.")
        by_organism: list[GeneDmOrganismBreakdown] = Field(
            default_factory=list,
            description="Rows per organism, sorted by count desc, then name.")
        returned: int = Field(description="Length of results list.")
        offset: int = Field(default=0, description="Pagination offset used.")
        truncated: bool = Field(
            description="True when total_matching > offset + returned.")
        warnings: list[str] = Field(
            default_factory=list,
            description="A closed-vocabulary filter value (compartment / "
                        "treatment_type / background_factors) not found in "
                        "the live vocabulary (see list_filter_values), plus "
                        "a not_found locus_tag differing only by case from "
                        "a real one (locus_tags are never case-normalised). "
                        "Advisory only — never changes which rows are "
                        "returned. Empty when clean.")
        results: list[GeneDerivedMetricsResult] = Field(
            default_factory=list,
            description="One row per gene × DM. Empty when summary=True.")

    # -----------------------------------------------------------------
    # list_derived_metrics
    # -----------------------------------------------------------------

    class ListDerivedMetricsResult(SparseRow):
        derived_metric_id: str = Field(
            description=(
                "Unique id for this DerivedMetric. Pass to `derived_metric_ids` "
                "on drill-down tools (gene_derived_metrics, genes_by_*_metric) "
                "to select this exact DM."
            ),
        )
        name: str = Field(
            description=(
                "Human-readable DM name "
                "(e.g. 'Transcript:protein amplitude ratio')."
            ),
        )
        metric_type: str = Field(
            description=(
                "Category tag identifying what is measured "
                "(e.g. 'diel_amplitude_protein_log2'). The same metric_type may "
                "appear across organisms / publications — pair with organism or "
                "publication_dois when that matters, or use derived_metric_id to "
                "pin one specific DM."
            ),
        )
        value_kind: Literal["numeric", "boolean", "categorical"] = Field(
            description=(
                "Routes to the correct drill-down tool: 'numeric' → "
                "genes_by_numeric_metric, 'boolean' → genes_by_boolean_metric, "
                "'categorical' → genes_by_categorical_metric."
            ),
        )
        rankable: bool = Field(
            description=(
                "True if this DM supports rank / percentile / bucket analysis "
                "on `genes_by_numeric_metric`. Rankable-gated filters raise "
                "if every selected DM is non-rankable, soft-exclude on mixed "
                "input. See `docs://guide/conventions` (DM family gating)."
            ),
        )
        has_p_value: bool | None = Field(
            default=None,
            description=(
                "True if this DM carries statistical p-values, enabling "
                "`significant_only` / `max_adjusted_p_value` on drill-downs. "
                "No DM in the current KG carries p-values. Verbose only."
            ),
        )
        unit: str = Field(
            description=(
                "Measurement unit for numeric DMs (e.g. 'hours', 'log2'). "
                "Empty string for boolean and categorical DMs."
            ),
        )
        allowed_categories: list[str] | None = Field(
            description=(
                "Valid category strings for this DM. Non-null only when "
                "value_kind='categorical'; pass a subset as `categories` to "
                "genes_by_categorical_metric."
            ),
        )
        field_description: str | None = Field(
            default=None,
            description=(
                "Detailed explanation of what this DM measures and how to "
                "interpret its values. Verbose only."
            ),
        )
        organism_name: str = Field(
            description=(
                "Full organism name (e.g. 'Prochlorococcus MED4', "
                "'Alteromonas macleodii MIT1002')."
            ),
        )
        experiment_id: str | None = Field(
            default=None,
            description=(
                "Parent Experiment node id. Look up context via "
                "list_experiments. Verbose only."
            ),
        )
        publication_doi: str | None = Field(
            default=None,
            description="Parent publication DOI (e.g. "
                        "'10.1128/mSystems.00040-18'). Verbose only.",
        )
        compartment: str | None = Field(
            default=None,
            description=(
                "Sample compartment or scope (e.g. 'whole_cell', 'vesicle', "
                "'exoproteome', 'extracellular'). Verbose only."
            ),
        )
        omics_type: str | None = Field(
            default=None,
            description=(
                "Omics assay type (e.g. 'RNASEQ', 'PROTEOME', "
                "'PAIRED_RNASEQ_PROTEOME'). Verbose only."
            ),
        )
        treatment_type: list[str] | None = Field(
            default=None,
            description="Treatment type(s) (e.g. ['diel'], ['darkness']). "
                        "Verbose only.",
        )
        background_factors: list[str] | None = Field(
            default=None,
            description=(
                "Background experimental factors (e.g. ['axenic'], "
                "['coculture', 'diel']). May be empty. Verbose only."
            ),
        )
        total_gene_count: int = Field(
            description=(
                "Number of distinct genes with at least one measurement for "
                "this DM."
            ),
        )
        growth_phases: list[str] | None = Field(
            default=None,
            description=(
                "Growth phase(s) this DM pertains to (e.g. ['darkness']). "
                "May be empty. Also in `by_growth_phase`. Verbose only."
            ),
        )
        score: float | None = Field(
            default=None,
            description=(
                "Full-text relevance score; present only when search_text was "
                "provided."
            ),
        )
        treatment: str | None = Field(
            default=None,
            description="Treatment description in plain language (verbose mode only).",
        )
        light_condition: str | None = Field(
            default=None,
            description="Light regime (e.g. 'light:dark cycle'; verbose mode only).",
        )
        experimental_context: str | None = Field(
            default=None,
            description=(
                "Longer description of the experimental setup that produced "
                "this DM (verbose mode only)."
            ),
        )
        p_value_threshold: float | None = Field(
            default=None,
            description=(
                "Threshold that defines statistical significance for this DM. "
                "Non-null only when has_p_value=True (verbose mode only; no DM "
                "in current KG has a threshold)."
            ),
        )

    class ListDerivedMetricsResponse(BaseModel):
        total_entries: int = Field(description="Total DMs in the KG (unfiltered baseline).")
        total_matching: int = Field(description="DMs matching all applied filters.")
        by_organism: list[dict] = Field(
            description=(
                "Counts per organism (list of {organism_name, count}, "
                "sorted by count desc)."
            ),
        )
        by_value_kind: list[dict] = Field(
            description="Counts per value_kind (list of {value_kind, count}).",
        )
        by_metric_type: list[dict] = Field(
            description="Counts per metric_type (list of {metric_type, count}).",
        )
        by_compartment: list[dict] = Field(
            description="Counts per compartment (list of {compartment, count}).",
        )
        by_omics_type: list[dict] = Field(
            description="Counts per omics_type (list of {omics_type, count}).",
        )
        by_treatment_type: list[dict] = Field(
            description=(
                "Counts per treatment_type (list of {treatment_type, count}; "
                "DM treatment_type lists are flattened before counting)."
            ),
        )
        by_background_factors: list[dict] = Field(
            description=(
                "Counts per background_factor (list of "
                "{background_factor, count}; flattened)."
            ),
        )
        by_growth_phase: list[dict] = Field(
            description=(
                "Counts per growth_phase (list of {growth_phase, count}; "
                "flattened)."
            ),
        )
        score_max: float | None = Field(
            default=None,
            description=(
                "Max relevance score; present only when search_text was provided."
            ),
        )
        score_median: float | None = Field(
            default=None,
            description=(
                "Median relevance score; present only when search_text was "
                "provided."
            ),
        )
        returned: int = Field(description="Number of rows in results.")
        offset: int = Field(description="Pagination offset used for this call.")
        truncated: bool = Field(
            description=(
                "True when total_matching > returned (more rows available — "
                "paginate with offset)."
            ),
        )
        warnings: list[str] = Field(
            default_factory=list,
            description=(
                "A closed-vocabulary filter value (compartment / omics_type "
                "/ treatment_type / background_factors / growth_phases) not "
                "found in the live vocabulary (see list_filter_values), or "
                "an organism that matches no OrganismTaxon. Advisory only — "
                "never changes which rows are returned. Empty when clean."
            ),
        )
        results: list["ListDerivedMetricsResult"] = Field(
            description="Matching DerivedMetric entries. Empty when summary=True.",
        )

    @mcp.tool(
        tags={"derived-metrics", "discovery", "catalog"},
        annotations={"readOnlyHint": True},
    )
    async def list_derived_metrics(
        ctx: Context,
        search_text: Annotated[str | None, Field(
            description=(
                "Full-text search over DM name and field_description. "
                "Examples: 'diel amplitude', 'darkness survival', 'peak time'."
            ),
        )] = None,
        organism: OrganismParam = None,
        metric_types: Annotated[list[str] | None, Field(
            description=(
                "Filter by metric_type tags (e.g. 'diel_amplitude_protein_log2', "
                "'periodic_in_coculture_LD'). The same metric_type may appear "
                "across organisms / publications — use derived_metric_ids to "
                "pin one specific DM when that matters."
            ),
        )] = None,
        value_kind: Annotated[Literal["numeric", "boolean", "categorical"] | None, Field(
            description=(
                "Filter by value kind. Determines which drill-down tool "
                "applies: 'numeric' → genes_by_numeric_metric, 'boolean' → "
                "genes_by_boolean_metric, 'categorical' → "
                "genes_by_categorical_metric."
            ),
        )] = None,
        compartment: CompartmentParam = None,
        omics_type: OmicsTypeParam = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        growth_phases: GrowthPhasesParam = None,
        publication_dois: PublicationDoisParam = None,
        experiment_ids: Annotated[list[str] | None, Field(
            description="Filter by one or more Experiment node ids.",
        )] = None,
        derived_metric_ids: Annotated[list[str] | None, Field(
            description=(
                "Look up specific DMs by their unique id (matches "
                "`derived_metric_id` on each result). Use to pin one DM when "
                "the same metric_type appears across publications or "
                "organisms."
            ),
        )] = None,
        rankable: Annotated[bool | None, Field(
            description=(
                "Filter to DMs that support rank / percentile / bucket "
                "analysis. Set to True before calling `genes_by_numeric_metric` "
                "with `metric_bucket`, `min/max_percentile`, or `max_rank` — those "
                "filters require rankable=True on every selected DM. See "
                "`docs://guide/conventions` (DM family gating)."
            ),
        )] = None,
        has_p_value: Annotated[bool | None, Field(
            description=(
                "Filter to DMs that carry statistical p-values. Set to True "
                "before using `significant_only` / `max_adjusted_p_value` on "
                "drill-downs. No DM in the current KG carries p-values, so "
                "has_p_value=True returns zero rows — kept because drill-down "
                "p-value filters raise when no selected DM supports them."
            ),
        )] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 20,
        offset: OffsetParam = 0,
    ) -> ListDerivedMetricsResponse:
        """Discover DerivedMetric nodes — non-DE, column-level evidence (rhythmicity flags, diel amplitudes, survival classes).

        Use as the DM-family pre-flight: read value_kind, rankable and allowed_categories here, since the drill-downs raise on an unsupported filter; one gene's values are `gene_derived_metrics`.
        Filters: search_text, organism, metric_types, value_kind, rankable, has_p_value, plus compartment / publication / experiment / condition.
        Returns: by_value_kind, by_metric_type, by_organism, by_compartment; one row = one DerivedMetric.
        docs://tools/list_derived_metrics; summary=True first.
        """
        await ctx.info(f"list_derived_metrics search_text={search_text!r} "
                       f"organism={organism} limit={limit}")
        conn = _conn(ctx)
        try:
            data = api.list_derived_metrics(
                search_text=search_text, organism=organism,
                metric_types=metric_types, value_kind=value_kind,
                compartment=compartment, omics_type=omics_type,
                treatment_type=treatment_type,
                background_factors=background_factors,
                growth_phases=growth_phases, publication_dois=publication_dois,
                experiment_ids=experiment_ids,
                derived_metric_ids=derived_metric_ids,
                rankable=rankable, has_p_value=has_p_value,
                summary=summary, verbose=verbose,
                limit=limit, offset=offset,
                conn=conn,
            )
        except ValueError as exc:
            await ctx.warning(f"list_derived_metrics error: {exc}")
            raise ToolError(str(exc)) from exc
        except Exception as exc:
            await ctx.error(f"Error in list_derived_metrics: {exc}")
            raise ToolError(f"Error in list_derived_metrics: {exc}") from exc
        return ListDerivedMetricsResponse(**data)

    # ── gene_clusters_by_gene ──────────────────────────────────────────

    class GeneClusterAnalysisBreakdown(BaseModel):
        analysis_id: str = Field(description="Clustering analysis ID")
        count: int = Field(description="Rows for this analysis")

    class GeneClustersByGeneResult(SparseRow):
        locus_tag: str = Field(description="Gene locus tag (e.g. 'PMM0370')")
        gene_name: str | None = Field(default=None,
            description="Gene name (e.g. 'cynA')")
        cluster_id: str = Field(
            description="Cluster node ID (e.g. 'cluster:msb4100087:med4_kmeans_nstarvation:8')")
        cluster_name: str = Field(
            description="Cluster name (e.g. 'MED4 cluster 1 (up, N transport)')")
        cluster_type: str = Field(
            description="Cluster category (e.g. 'condition_comparison')")
        membership_score: float | None = Field(default=None,
            description="Fuzzy membership score (null for K-means)")
        analysis_id: str = Field(
            description="Clustering analysis ID")
        analysis_name: str = Field(
            description="Clustering analysis name")
        treatment_type: list[str] = Field(
            description="Treatment types for this cluster")
        background_factors: list[str] = Field(default_factory=list,
            description="Background experimental factors")
        # verbose-only
        cluster_method: str | None = Field(default=None,
            description="Clustering method (e.g. 'K-means')")
        member_count: int | None = Field(default=None,
            description="Total genes in this cluster")
        cluster_functional_description: str | None = Field(default=None,
            description="What the cluster genes ARE (cluster-level)")
        cluster_expression_dynamics: str | None = Field(default=None,
            description="Expression dynamics label (e.g. 'periodic in L:D only')")
        cluster_temporal_pattern: str | None = Field(default=None,
            description="Detailed temporal pattern description (cluster-level)")
        treatment: str | None = Field(default=None,
            description="Free-text condition description")
        light_condition: str | None = Field(default=None,
            description="Light regime")
        experimental_context: str | None = Field(default=None,
            description="Full experimental context description")
        p_value: float | None = Field(default=None,
            description="Assignment p-value (null for most methods)")
        organism_name: str | None = Field(default=None,
            description="Organism of the gene (e.g. 'Prochlorococcus MED4'). Verbose only.")

    class GeneClustersByGeneOrganismBreakdown(BaseModel):
        organism_name: str = Field(description="Organism (e.g. 'Prochlorococcus MED4')")
        count: int = Field(description="Gene × cluster rows from this organism")

    class GeneClustersByGeneResponse(BaseModel):
        total_matching: int = Field(
            description="Gene × cluster rows matching filters")
        total_clusters: int = Field(
            description="Distinct clusters matched")
        genes_with_clusters: int = Field(
            description="Input genes with at least one cluster membership")
        genes_without_clusters: int = Field(
            description="Input genes with zero memberships after filters")
        not_found: list[str] = Field(default_factory=list,
            description="Locus tags not found in KG")
        not_matched: list[str] = Field(default_factory=list,
            description="Locus tags in KG but no cluster memberships after filters")
        by_cluster_type: list["GeneClusterTypeBreakdown"] = Field(
            description="Rows per cluster type")
        by_treatment_type: list["GeneClusterTreatmentBreakdown"] = Field(
            description="Rows per treatment type")
        by_background_factors: list["GeneClusterBackgroundFactorBreakdown"] = Field(
            description="Rows per background factor")
        by_analysis: list["GeneClusterAnalysisBreakdown"] = Field(
            description="Rows per clustering analysis")
        by_organism: list["GeneClustersByGeneOrganismBreakdown"] = Field(
            default_factory=list,
            description="Rows per organism, sorted by count desc, then name")
        returned: int = Field(description="Results in this response")
        offset: int = Field(default=0, description="Offset into result set")
        truncated: bool = Field(
            description="True if total_matching > offset + returned")
        warnings: list[str] = Field(default_factory=list, description="A closed-vocabulary filter value (cluster_type / treatment_type / background_factors) not found in the live vocabulary (see list_filter_values), plus a not_found locus_tag differing only by case from a real one (locus_tags are never case-normalised). Advisory only — never changes which rows are returned. Empty when clean.")
        results: list["GeneClustersByGeneResult"] = Field(
            default_factory=list, description="One row per gene × cluster")

    @mcp.tool(
        tags={"clusters", "genes"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                      "idempotentHint": True, "openWorldHint": False},
    )
    async def gene_clusters_by_gene(
        ctx: Context,
        locus_tags: Annotated[list[str], Field(
            description="Gene locus tags (e.g. ['PMM0370', 'PMM0920']).",
        )],
        organism: OrganismFromTagsParam = None,
        cluster_type: Annotated[str | None, Field(
            description="Filter by cluster type. Live vocabulary: "
                        "list_filter_values(filter_type='cluster_type'). Offline examples: "
                        + ", ".join(f"'{v}'" for v in sorted(VALID_CLUSTER_TYPES)) + ".",
        )] = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        publication_dois: PublicationDoisParam = None,
        analysis_ids: Annotated[list[str] | None, Field(
            description="Filter by clustering analysis IDs.",
        )] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 25,
        offset: OffsetParam = 0,
    ) -> GeneClustersByGeneResponse:
        """Cluster memberships for a gene batch (organisms may mix) — one row per gene × cluster with its analysis context.

        Use for which modules a gene sits in; for a cluster's full roster use `genes_in_cluster`, to discover analyses `list_clustering_analyses`.
        Filters: locus_tags, organism, cluster_type, analysis_ids, plus the publication / condition filters.
        Returns: genes_with_clusters, genes_without_clusters, by_cluster_type, by_analysis, by_organism, not_found, not_matched; one row = (locus_tag, cluster_id, analysis_id).
        docs://tools/gene_clusters_by_gene; summary=True first.
        """
        await ctx.info(f"gene_clusters_by_gene locus_tags={locus_tags} "
                       f"organism={organism}")
        try:
            conn = _conn(ctx)
            data = api.gene_clusters_by_gene(
                locus_tags, organism=organism,
                cluster_type=cluster_type, treatment_type=treatment_type,
                background_factors=background_factors,
                publication_dois=publication_dois,
                analysis_ids=analysis_ids,
                summary=summary, verbose=verbose, limit=limit, offset=offset,
                conn=conn,
            )
            by_cluster_type = [GeneClusterTypeBreakdown(**b)
                               for b in data["by_cluster_type"]]
            by_treatment_type = [GeneClusterTreatmentBreakdown(**b)
                                 for b in data["by_treatment_type"]]
            by_background_factors = [GeneClusterBackgroundFactorBreakdown(**b)
                                     for b in data["by_background_factors"]]
            by_analysis = [GeneClusterAnalysisBreakdown(**b)
                           for b in data["by_analysis"]]
            by_organism = [GeneClustersByGeneOrganismBreakdown(**b)
                           for b in data.get("by_organism", [])]
            results = [GeneClustersByGeneResult(**r) for r in data["results"]]
            response = GeneClustersByGeneResponse(
                total_matching=data["total_matching"],
                total_clusters=data["total_clusters"],
                genes_with_clusters=data["genes_with_clusters"],
                genes_without_clusters=data["genes_without_clusters"],
                not_found=data["not_found"],
                not_matched=data["not_matched"],
                by_cluster_type=by_cluster_type,
                by_treatment_type=by_treatment_type,
                by_background_factors=by_background_factors,
                by_analysis=by_analysis,
                by_organism=by_organism,
                returned=data["returned"],
                offset=data.get("offset", 0),
                truncated=data["truncated"],
                warnings=data.get("warnings", []),
                results=results,
            )
            await ctx.info(f"Returning {response.returned} of "
                           f"{response.total_matching} gene×cluster rows")
            return response
        except ValueError as e:
            await ctx.warning(f"gene_clusters_by_gene error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"gene_clusters_by_gene unexpected error: {e}")
            raise ToolError(f"Error in gene_clusters_by_gene: {e}")

    # ── gene_derived_metrics ───────────────────────────────────────────

    @mcp.tool(
        tags={"derived-metrics", "genes", "batch"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False},
    )
    async def gene_derived_metrics(
        ctx: Context,
        locus_tags: Annotated[list[str], Field(
            description="Gene locus tags to look up (e.g. ['PMM1714', "
                        "'PMM0001']). Required, non-empty. May span "
                        "organisms.",
        )],
        organism: OrganismFromTagsParam = None,
        metric_types: Annotated[list[str] | None, Field(
            description="Filter by metric_type tags (e.g. "
                        "'diel_amplitude_protein_log2'). Same metric_type may "
                        "appear across publications — pair with publication_dois "
                        "or use derived_metric_ids to pin one specific DM.",
        )] = None,
        value_kind: Annotated[
            Literal["numeric", "boolean", "categorical"] | None, Field(
                description="Restrict to one DM kind. Each kind has a "
                            "different `value` column type — 'numeric' → "
                            "float, 'boolean' → 'flagged'/'not_flagged', "
                            "'categorical' → category string.",
            )] = None,
        compartment: CompartmentParam = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        publication_dois: PublicationDoisParam = None,
        derived_metric_ids: Annotated[list[str] | None, Field(
            description="Look up specific DMs by their unique id. Use to "
                        "pin one DM when the same metric_type appears across "
                        "publications. Pair with `list_derived_metrics`.",
        )] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
    ) -> GeneDerivedMetricsResponse:
        """DerivedMetric annotations for a gene batch (organisms may mix) — one row per gene × DM with a polymorphic value.

        Use for a gene's whole DM profile; for edge-level filtering pivot to the `genes_by_{numeric,boolean,categorical}_metric` trio.
        Filters: locus_tags, organism, metric_types, value_kind, derived_metric_ids, plus the compartment / publication / condition filters.
        Returns: by_value_kind, by_metric_type, by_metric, by_organism, genes_with_metrics, not_found, not_matched; one row = (locus_tag, derived_metric_id, value).
        docs://tools/gene_derived_metrics; summary=True first.
        """
        await ctx.info(f"gene_derived_metrics locus_tags={locus_tags} "
                       f"organism={organism}")
        try:
            conn = _conn(ctx)
            data = api.gene_derived_metrics(
                locus_tags, organism=organism,
                metric_types=metric_types, value_kind=value_kind,
                compartment=compartment, treatment_type=treatment_type,
                background_factors=background_factors,
                publication_dois=publication_dois,
                derived_metric_ids=derived_metric_ids,
                summary=summary, verbose=verbose,
                limit=limit, offset=offset, conn=conn,
            )
            # Build breakdowns + results into NEW locals (don't mutate data)
            by_value_kind = [GeneDmValueKindBreakdown(**b)
                             for b in data["by_value_kind"]]
            by_metric_type = [GeneDmMetricTypeBreakdown(**b)
                              for b in data["by_metric_type"]]
            by_metric = [GeneDmMetricBreakdown(**b)
                         for b in data["by_metric"]]
            by_compartment = [GeneDmCompartmentBreakdown(**b)
                              for b in data["by_compartment"]]
            by_treatment_type = [GeneDmTreatmentBreakdown(**b)
                                 for b in data["by_treatment_type"]]
            by_background_factors = [GeneDmBackgroundFactorBreakdown(**b)
                                     for b in data["by_background_factors"]]
            by_publication = [GeneDmPublicationBreakdown(**b)
                              for b in data["by_publication"]]
            by_organism = [GeneDmOrganismBreakdown(**b)
                           for b in data.get("by_organism", [])]
            results = [GeneDerivedMetricsResult(**r) for r in data["results"]]
            response = GeneDerivedMetricsResponse(
                total_matching=data["total_matching"],
                total_derived_metrics=data["total_derived_metrics"],
                genes_with_metrics=data["genes_with_metrics"],
                genes_without_metrics=data["genes_without_metrics"],
                not_found=data["not_found"],
                not_matched=data["not_matched"],
                by_value_kind=by_value_kind,
                by_metric_type=by_metric_type,
                by_metric=by_metric,
                by_compartment=by_compartment,
                by_treatment_type=by_treatment_type,
                by_background_factors=by_background_factors,
                by_publication=by_publication,
                by_organism=by_organism,
                returned=data["returned"],
                offset=data.get("offset", 0),
                truncated=data["truncated"],
                warnings=data.get("warnings", []),
                results=results,
            )
            await ctx.info(f"Returning {response.returned} of "
                           f"{response.total_matching} gene×DM rows")
            return response
        except ValueError as e:
            await ctx.warning(f"gene_derived_metrics error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"gene_derived_metrics unexpected error: {e}")
            raise ToolError(f"Error in gene_derived_metrics: {e}")

    # ── genes_in_cluster ───────────────────────────────────────────────

    class GenesInClusterResult(SparseRow):
        locus_tag: str = Field(description="Gene locus tag (e.g. 'PMM0370')")
        gene_name: str | None = Field(default=None,
            description="Gene name (e.g. 'cynA')")
        product: str | None = Field(default=None,
            description="Gene product (e.g. 'cyanate ABC transporter')")
        gene_category: str | None = Field(default=None,
            description="Functional category (e.g. 'N-metabolism')")
        organism_name: str = Field(
            description="Organism (e.g. 'Prochlorococcus MED4')")
        cluster_id: str = Field(
            description="Cluster node ID")
        cluster_name: str = Field(
            description="Cluster name")
        membership_score: float | None = Field(default=None,
            description="Fuzzy membership score (null for K-means)")
        # verbose-only
        gene_function_description: str | None = Field(default=None,
            description="Gene functional description (gene-level)")
        gene_summary: str | None = Field(default=None,
            description="Gene summary text (gene-level)")
        p_value: float | None = Field(default=None,
            description="Assignment p-value (edge-level)")
        cluster_functional_description: str | None = Field(default=None,
            description="What the cluster genes ARE (cluster-level)")
        cluster_expression_dynamics: str | None = Field(default=None,
            description="Expression dynamics label (e.g. 'periodic in L:D only')")
        cluster_temporal_pattern: str | None = Field(default=None,
            description="Detailed temporal pattern description (cluster-level)")

    class GenesInClusterClusterBreakdown(BaseModel):
        cluster_id: str = Field(description="Cluster node ID")
        cluster_name: str = Field(description="Cluster name")
        count: int = Field(description="Member genes in this cluster")

    class GenesInClusterCategoryBreakdown(BaseModel):
        category: str = Field(description="Gene category")
        count: int = Field(description="Genes in this category")

    class GenesInClusterResponse(BaseModel):
        total_matching: int = Field(
            description="Gene × cluster rows")
        analysis_name: str | None = Field(default=None,
            description="Analysis name (when queried by analysis_id)")
        by_organism: list[GeneClusterOrganismBreakdown] = Field(
            description="Members per organism")
        by_cluster: list[GenesInClusterClusterBreakdown] = Field(
            description="Members per cluster")
        top_categories: list[GenesInClusterCategoryBreakdown] = Field(
            description="Top 5 gene categories by count")
        genes_per_cluster_max: int = Field(
            description="Largest cluster's gene count")
        genes_per_cluster_median: float = Field(
            description="Median gene count across clusters")
        not_found_clusters: list[str] = Field(default_factory=list,
            description="Input cluster_ids not found in KG")
        not_matched_clusters: list[str] = Field(default_factory=list,
            description="Clusters found but no members after organism filter")
        not_matched_organism: str | None = Field(default=None,
            description="Organism that didn't match any cluster's organism")
        not_found_analysis: str | None = Field(default=None,
            description="The analysis_id you passed, when no ClusteringAnalysis "
            "node with that id exists in the KG. None otherwise — including "
            "when cluster_ids was used, or when analysis_id exists but has "
            "zero clusters / member genes (that case is a normal empty result, "
            "total_matching=0).")
        warnings: list[str] = Field(default_factory=list,
            description="Diagnostic strings. Currently emitted: a "
            "not_found_analysis pointer at list_clustering_analyses(organism=...).")
        returned: int = Field(description="Results in this response")
        offset: int = Field(default=0, description="Offset into result set")
        truncated: bool = Field(
            description="True if total_matching > offset + returned")
        results: list[GenesInClusterResult] = Field(
            default_factory=list, description="One row per gene × cluster")

    @mcp.tool(
        tags={"clusters", "genes"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                      "idempotentHint": True, "openWorldHint": False},
    )
    async def genes_in_cluster(
        ctx: Context,
        cluster_ids: Annotated[list[str] | None, Field(
            description="GeneCluster node IDs (from list_clustering_analyses "
            "or gene_clusters_by_gene). Provide this OR analysis_id.",
        )] = None,
        analysis_id: Annotated[str | None, Field(
            description="ClusteringAnalysis node ID — returns all genes in "
            "all clusters of this analysis. Provide this OR cluster_ids.",
        )] = None,
        organism: OrganismParam = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 25,
        offset: OffsetParam = 0,
    ) -> GenesInClusterResponse:
        """Cluster members — one row per gene × cluster. Pass cluster_ids OR analysis_id (mutually exclusive); one organism is enforced even though organism is optional.

        Use for a module's full roster; for one gene's memberships use `gene_clusters_by_gene`, to find IDs `list_clustering_analyses`.
        Filters: cluster_ids, analysis_id, organism.
        Returns: analysis_name, by_cluster, top_categories, genes-per-cluster stats, not_found_clusters, not_matched_clusters, not_found_analysis; one row = (locus_tag, cluster_id).
        docs://tools/genes_in_cluster; summary=True first.
        """
        await ctx.info(f"genes_in_cluster cluster_ids={cluster_ids} "
                       f"analysis_id={analysis_id} organism={organism}")
        try:
            conn = _conn(ctx)
            data = api.genes_in_cluster(
                cluster_ids=cluster_ids, analysis_id=analysis_id,
                organism=organism,
                summary=summary, verbose=verbose, limit=limit, offset=offset,
                conn=conn,
            )
            by_organism = [GeneClusterOrganismBreakdown(**b)
                           for b in data["by_organism"]]
            by_cluster = [GenesInClusterClusterBreakdown(**b)
                          for b in data["by_cluster"]]
            top_categories = [GenesInClusterCategoryBreakdown(**b)
                              for b in data["top_categories"]]
            results = [GenesInClusterResult(**r) for r in data["results"]]
            response = GenesInClusterResponse(
                total_matching=data["total_matching"],
                analysis_name=data.get("analysis_name"),
                by_organism=by_organism,
                by_cluster=by_cluster,
                top_categories=top_categories,
                genes_per_cluster_max=data["genes_per_cluster_max"],
                genes_per_cluster_median=data["genes_per_cluster_median"],
                not_found_clusters=data["not_found_clusters"],
                not_matched_clusters=data["not_matched_clusters"],
                not_matched_organism=data.get("not_matched_organism"),
                not_found_analysis=data.get("not_found_analysis"),
                warnings=data.get("warnings", []),
                returned=data["returned"],
                offset=data.get("offset", 0),
                truncated=data["truncated"],
                results=results,
            )
            await ctx.info(f"Returning {response.returned} of "
                           f"{response.total_matching} gene×cluster rows")
            return response
        except ValueError as e:
            await ctx.warning(f"genes_in_cluster error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"genes_in_cluster unexpected error: {e}")
            raise ToolError(f"Error in genes_in_cluster: {e}")

    class ExampleTerm(BaseModel):
        term_id: str = Field(description="Ontology term ID (e.g. 'go:0044238')")
        name: str = Field(description="Ontology term name")
        n_genes: int = Field(description="Genes at this term in this organism")

    class OntologyLandscapeRow(SparseRow):
        ontology_type: str = Field(description="Ontology key (e.g. 'cyanorak_role')")
        level: int = Field(description="Hierarchy level; 0 = broadest")
        tree: str | None = Field(default=None, description="BRITE tree name (sparse: BRITE only)")
        tree_code: str | None = Field(default=None, description="BRITE tree code (sparse: BRITE only)")
        interpro_type: str | None = Field(default=None,
            description="InterPro entry type this stratum covers (sparse: interpro only).")
        module_type: str | None = Field(default=None,
            description="KEGG module type: 'pathway' (a route) or 'signature' (a marker set). kegg_module only.")
        relevance_rank: int = Field(
            description="1 = best stratum: coverage (genome, or median "
                        "experiment coverage with experiment_ids) x a size "
                        "factor favouring median term sizes of 5-50 genes; "
                        "stable under pagination",
        )
        n_terms_with_genes: int = Field(
            description="Terms at this level within min/max_gene_set_size",
        )
        n_genes_at_level: int
        genome_coverage: float = Field(
            description="n_genes_at_level / organism_gene_count",
        )
        min_genes_per_term: int
        q1_genes_per_term: float
        median_genes_per_term: float
        q3_genes_per_term: float
        max_genes_per_term: int
        n_levels_in_ontology: int = Field(
            description="Levels this ontology spans (1 = flat)",
        )
        best_effort_share: float | None = Field(
            default=None,
            description="Fraction of reached terms flagged level_is_best_effort "
                        "(GO only; None for others)",
        )
        example_terms: list[ExampleTerm] | None = Field(
            default=None,
            description="Top 3 terms by gene count (verbose only)",
        )
        min_exp_coverage: float | None = Field(default=None,
            description="Per-experiment share of quantified genes reached at "
                        "this level, minimum (experiment_ids only)")
        median_exp_coverage: float | None = Field(default=None,
            description="Same, median across experiments (experiment_ids only)")
        max_exp_coverage: float | None = Field(default=None,
            description="Same, maximum (experiment_ids only)")
        n_experiments_with_coverage: int | None = Field(default=None,
            description="Experiments contributing to the coverage stats "
                        "(experiment_ids only)")

    class OntologySummary(BaseModel):
        best_level: int
        best_genome_coverage: float
        best_relevance_rank: int
        n_levels: int
        tree: str | None = Field(default=None, description="BRITE tree name (sparse: BRITE only)")
        tree_code: str | None = Field(default=None, description="BRITE tree code (sparse: BRITE only)")
        best_interpro_type: str | None = Field(default=None,
            description="InterPro entry type of the best-ranked stratum (sparse: interpro only).")

    class OntologyLandscapeResponse(BaseModel):
        organism_name: str
        organism_gene_count: int
        n_ontologies: int
        by_ontology: dict[str, OntologySummary] = Field(default_factory=dict)
        not_found: list[str] = Field(default_factory=list, description="experiment_ids absent from the KG")
        not_matched: list[str] = Field(default_factory=list, description="experiment_ids present but not in this organism")
        total_matching: int
        returned: int
        truncated: bool
        offset: int = 0
        filters_applied: dict = Field(default_factory=dict,
            description="Echo of the trust filters that were actually set on this call.")
        trust_axes: dict[str, list[str]] = Field(default_factory=dict,
            description="Trust axes each surveyed ontology carries, keyed by ontology.")
        skipped_ontologies: list[dict] = Field(default_factory=list,
            description="Multi-ontology: [{ontology, reason}] for ontologies dropped "
                        "because a filter/facet only some of the queried ontologies own.")
        warnings: list[str] = Field(default_factory=list,
            description="Auto-warnings, incl. skipped-ontology and trust-filter notices.")
        results: list[OntologyLandscapeRow] = Field(default_factory=list)

    @mcp.tool(
        tags={"ontology", "enrichment"},
        annotations={"readOnlyHint": True},
    )
    async def ontology_landscape(
        ctx: Context,
        organism: OrganismRequiredParam,
        ontology: Annotated[
            list[OntologyKey] | OntologyKey | None,
            Field(description="If None, surveys all 18 ontologies. Accepts a "
                              "list; a facet carried by only some of them "
                              "drops the rest into skipped_ontologies."),
        ] = None,
        tree: Annotated[str | None, Field(
            description="BRITE tree name filter (e.g. 'transporters'). Narrows "
            "brite and leaves any other ontology in the list untouched; raises "
            "when brite is not among them. See docs://guide/conventions for "
            "the BRITE-tree scoping rule.",
        )] = None,
        experiment_ids: Annotated[
            list[str] | None,
            Field(description="Restrict coverage computation to genes "
                              "quantified in these experiments."),
        ] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitOptionalParam = 15,
        offset: OffsetParam = 0,
        min_gene_set_size: Annotated[int, Field(
            description="Exclude terms with fewer genes than this (default 5).",
            ge=1,
        )] = 5,
        max_gene_set_size: Annotated[int, Field(
            description="Exclude terms with more genes than this (default 500).",
            ge=1,
        )] = 500,
        informative_only: InformativeOnlyParam = True,
        call_class: CallClassParam = None,
        tcdb_call: TcdbCallParam = None,
        interpro_type: Annotated[_INTERPRO_TYPES | None, Field(
            description=(
                "Restrict to this InterPro entry type (e.g. 'DOMAIN', 'FAMILY'). InterPro only; required on interpro enrichment/landscape strata - ranking across mixed entry types is not meaningful."
            ),
        )] = None,
        module_type: ModuleTypeParam = None,
    ) -> OntologyLandscapeResponse:
        """Rank (ontology × level) strata by enrichment suitability — term sizes, genome coverage, relevance_rank.

        Use as the pre-flight that picks (ontology, level) for `pathway_enrichment` / `cluster_enrichment`; the terms are `search_ontology`, gene sets `genes_by_ontology`.
        Filters: organism, ontology, tree, experiment_ids, min/max_gene_set_size, informative_only, call_class, tcdb_call, interpro_type.
        Returns: organism_gene_count, n_ontologies, by_ontology, not_found, not_matched, skipped_ontologies; one row = one stratum (BRITE per tree, InterPro per type).
        docs://tools/ontology_landscape.
        """
        await ctx.info(f"ontology_landscape organism={organism} ontology={ontology}")
        try:
            conn = _conn(ctx)
            data = api.ontology_landscape(
                organism=organism, ontology=ontology,
                experiment_ids=experiment_ids,
                summary=summary, verbose=verbose,
                limit=limit, offset=offset,
                min_gene_set_size=min_gene_set_size,
                max_gene_set_size=max_gene_set_size,
                tree=tree,
                informative_only=informative_only,
                call_class=call_class, tcdb_call=tcdb_call, interpro_type=interpro_type,
                module_type=module_type,
                conn=conn,
            )
            response = OntologyLandscapeResponse(**data)
            for w in response.warnings:
                await ctx.warning(w)
            if response.skipped_ontologies:
                await ctx.warning(
                    f"skipped_ontologies: {response.skipped_ontologies}")
            return response
        except ValueError as e:
            await ctx.warning(f"ontology_landscape error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"ontology_landscape unexpected error: {e}")
            raise ToolError(f"Error in ontology_landscape: {e}")

    @mcp.tool(
        tags={"enrichment", "ontology", "expression"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False},
    )
    async def pathway_enrichment(
        ctx: Context,
        organism: OrganismRequiredParam,
        experiment_ids: Annotated[list[str], Field(
            description="Experiments to pull DE from. Get IDs from list_experiments.",
        )],
        ontology: Annotated[OntologyKey, Field(
            description="Ontology for pathway definitions. Run ontology_landscape first to rank by relevance.",
        )],
        tree: Annotated[str | None, Field(
            description="BRITE tree name filter (e.g. 'transporters'). REQUIRED when "
                        "ontology='brite' (12 trees; see list_filter_values(filter_type="
                        "'brite_tree')) — a tree-less BRITE run raises, since it would mix "
                        "taxonomy and function terms. Invalid for any other ontology. See "
                        "docs://guide/conventions for the BRITE-tree scoping rule.",
        )] = None,
        level: Annotated[int | None, Field(
            description="Hierarchy level (0 = root). At least one of `level` or `term_ids` "
                        "required. See docs://guide/conventions.",
            ge=0,
        )] = None,
        term_ids: Annotated[list[str] | None, Field(
            description="Specific term IDs to test. Combines with level to scope rollup. "
                        "Bare ids are accepted (e.g. 'ko00910', 'GO:0006979') and coerced "
                        "to canonical (see `term_validation.resolved_aliases`).",
        )] = None,
        direction: Annotated[Literal["up", "down", "both"], Field(
            description="DE direction(s) to include in gene_sets.",
        )] = "both",
        significant_only: Annotated[bool, Field(
            description="If true, only significant DE rows count as foreground.",
        )] = True,
        background: Annotated[str | list[str], Field(
            description="'auto' (default: a full table's listed genes, else the genome), "
                        "'table_scope' (the table's rows), 'organism', 'annotated' (auto "
                        "genes with >=1 edge in this ontology), or a locus_tag list. "
                        "See docs://analysis/enrichment.",
        )] = "auto",
        p_adjust_across: Annotated[Literal["terms", "tables"], Field(
            description="BH family: 'terms' (default; all terms within one table × "
                        "timepoint × direction) or 'tables' (one term across every "
                        "table × timepoint × direction in this call). See docs://analysis/enrichment.",
        )] = "terms",
        min_gene_set_size: Annotated[int, Field(
            description="Per-cluster M filter: drop pathways with fewer members in the background.",
            ge=0,
        )] = 5,
        max_gene_set_size: Annotated[int | None, Field(
            description="Per-cluster M filter upper bound. None disables.",
            ge=1,
        )] = 500,
        pvalue_cutoff: Annotated[float, Field(
            description="Significance threshold for `p_adjust`.",
            gt=0, lt=1,
        )] = 0.05,
        include_nonsignificant: Annotated[bool, Field(
            description=(
                "Include rows with `p_adjust >= pvalue_cutoff`. Default False — only "
                "significant rows are returned, and `total_matching` counts just that "
                "pageable subset (== `n_significant`); pass True to page through every "
                "tested row, in which case `total_matching` covers all of them. "
                "`n_significant` itself is unaffected either way."
            ),
        )] = False,
        timepoint_filter: Annotated[list[str] | None, Field(
            description="Restrict to these timepoint labels. Useful for 10+ timepoint experiments.",
        )] = None,
        growth_phases: GrowthPhasesParam = None,
        summary: SummaryParam = False,
        limit: LimitParam = 25,
        offset: OffsetParam = 0,
        informative_only: InformativeOnlyParam = True,
        sources: SourcesParam = None,
        evidence: EvidenceParam = None,
        max_tier: MaxTierParam = None,
        min_evidence_score: MinEvidenceScoreParam = None,
        call_class: CallClassParam = None,
        tcdb_call: TcdbCallParam = None,
        interpro_type: Annotated[_INTERPRO_TYPES | None, Field(
            description=(
                "Restrict to this InterPro entry type (e.g. 'DOMAIN', 'FAMILY'). InterPro only; required on interpro enrichment/landscape strata - ranking across mixed entry types is not meaningful."
            ),
        )] = None,
        module_type: ModuleTypeParam = None,
    ) -> PathwayEnrichmentResponse:
        """Over-representation analysis (Fisher + BH) over DE gene sets in ONE organism — one test per experiment × timepoint × direction × term.

        Use when the gene sets come from DE, after an `ontology_landscape` pre-flight; a clustering analysis is `cluster_enrichment`, a custom list Python `fisher_ora`.
        Filters: experiment_ids, organism, ontology, level / term_ids, tree, direction, background, gene-set size, trust filters.
        Returns: n_significant, by_experiment, by_direction, cluster_summary, top_pathways_by_padj; one row = one (cluster, term) test.
        docs://tools/pathway_enrichment; summary=True first.
        """
        await ctx.info(
            f"pathway_enrichment organism={organism} experiments={len(experiment_ids)} "
            f"ontology={ontology} level={level}"
        )
        if ontology == "interpro" and interpro_type is None:
            raise ToolError(
                "pathway_enrichment(ontology='interpro') requires interpro_type "
                "— ranking across mixed InterPro entry types is not meaningful."
            )
        try:
            conn = _conn(ctx)
            result = api.pathway_enrichment(
                organism=organism,
                experiment_ids=experiment_ids,
                ontology=ontology,
                level=level,
                term_ids=term_ids,
                direction=direction,
                significant_only=significant_only,
                background=background,
                p_adjust_across=p_adjust_across,
                min_gene_set_size=min_gene_set_size,
                max_gene_set_size=max_gene_set_size,
                pvalue_cutoff=pvalue_cutoff,
                include_nonsignificant=include_nonsignificant,
                timepoint_filter=timepoint_filter,
                growth_phases=growth_phases,
                tree=tree,
                informative_only=informative_only,
                sources=sources, evidence=evidence,
                max_tier=max_tier, min_evidence_score=min_evidence_score,
                call_class=call_class, tcdb_call=tcdb_call, interpro_type=interpro_type,
                module_type=module_type,
                conn=conn,
            )
        except ValueError as e:
            raise ToolError(str(e)) from e

        envelope = result.to_envelope(summary=summary, limit=limit, offset=offset)

        # Emit warnings on non-empty validation buckets
        warnings = []
        if envelope["not_found"]:
            warnings.append(f"{len(envelope['not_found'])} experiment_ids not_found")
        if envelope["not_matched"]:
            warnings.append(f"{len(envelope['not_matched'])} not_matched (wrong organism)")
        if envelope.get("no_expression"):
            warnings.append(f"{len(envelope['no_expression'])} no_expression (no DE rows)")
        if envelope.get("not_found_experiments"):
            warnings.append(
                f"{len(envelope['not_found_experiments'])} not_found_experiments"
            )
        tv = envelope.get("term_validation", {})
        for key in ("not_found", "wrong_ontology", "wrong_level"):
            if tv.get(key):
                warnings.append(f"{len(tv[key])} term_ids {key}")
        if envelope.get("clusters_skipped"):
            warnings.append(f"{len(envelope['clusters_skipped'])} clusters skipped")
        if warnings:
            await ctx.warning("; ".join(warnings))

        return PathwayEnrichmentResponse(**envelope)

    @mcp.tool(
        tags={"enrichment", "clustering", "ontology"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False},
    )
    async def cluster_enrichment(
        ctx: Context,
        analysis_id: Annotated[str, Field(description="Clustering analysis ID. Get from list_clustering_analyses.")],
        organism: OrganismRequiredParam,
        ontology: Annotated[OntologyKey, Field(description="Ontology for pathway definitions. Run ontology_landscape first.")],
        tree: Annotated[str | None, Field(
            description="BRITE tree name filter. REQUIRED when ontology='brite' (12 trees; "
                        "see list_filter_values(filter_type='brite_tree')) — a tree-less "
                        "BRITE run raises, since it would mix taxonomy and function terms. "
                        "Invalid for any other ontology. See docs://guide/conventions for "
                        "the BRITE-tree scoping rule.")] = None,
        level: Annotated[int | None, Field(
            description="Hierarchy level (0 = root). At least one of `level` or `term_ids` "
                        "required. See docs://guide/conventions.", ge=0)] = None,
        term_ids: Annotated[list[str] | None, Field(
            description="Specific term IDs to test. Bare ids are accepted (e.g. "
                        "'ko00910', 'GO:0006979') and coerced to canonical (see "
                        "`term_validation.resolved_aliases`).")] = None,
        background: Annotated[str | list[str], Field(
            description="'cluster_union' (default — union of all clustered genes; differs "
                        "from `pathway_enrichment`'s 'auto' default), 'organism', "
                        "'annotated' (clustered genes with >=1 edge in this ontology under the same "
                        "filters; pass level=), or explicit locus_tag list. See docs://analysis/enrichment.")] = "cluster_union",
        p_adjust_across: Annotated[Literal["terms", "clusters"], Field(
            description="BH family: 'terms' (default; all terms within one cluster) or "
                        "'clusters' (one term across every cluster in this call). "
                        "See docs://analysis/enrichment.")] = "terms",
        min_gene_set_size: Annotated[int, Field(description="Per-cluster M filter: drop pathways with fewer members.", ge=0)] = 5,
        max_gene_set_size: Annotated[int | None, Field(description="Per-cluster M filter upper bound. None disables.", ge=1)] = 500,
        min_cluster_size: Annotated[int, Field(description="Skip clusters with fewer members than this.", ge=0)] = 3,
        max_cluster_size: Annotated[int | None, Field(description="Skip clusters with more members. None disables.", ge=1)] = None,
        pvalue_cutoff: Annotated[float, Field(description="Significance threshold for p_adjust.", gt=0, lt=1)] = 0.05,
        include_nonsignificant: Annotated[bool, Field(
            description=(
                "Include rows with `p_adjust >= pvalue_cutoff`. Default False — only "
                "significant rows are returned, and `total_matching` counts just that "
                "pageable subset (== `n_significant`); pass True to page through every "
                "tested row, in which case `total_matching` covers all of them. "
                "`n_significant` itself is unaffected either way."
            ),
        )] = False,
        summary: SummaryParam = False,
        limit: LimitParam = 25,
        offset: OffsetParam = 0,
        informative_only: InformativeOnlyParam = True,
        sources: SourcesParam = None,
        evidence: EvidenceParam = None,
        max_tier: MaxTierParam = None,
        min_evidence_score: MinEvidenceScoreParam = None,
        call_class: CallClassParam = None,
        tcdb_call: TcdbCallParam = None,
        interpro_type: Annotated[_INTERPRO_TYPES | None, Field(
            description=(
                "Restrict to this InterPro entry type (e.g. 'DOMAIN', 'FAMILY'). InterPro only; required on interpro enrichment/landscape strata - ranking across mixed entry types is not meaningful."
            ),
        )] = None,
        module_type: ModuleTypeParam = None,
    ) -> ClusterEnrichmentResponse:
        """Over-representation analysis (Fisher + BH) over one clustering analysis in ONE organism — one test per cluster × term.

        Use when the gene sets are published clusters, after an `ontology_landscape` pre-flight; DE gene sets are `pathway_enrichment`, a custom list Python `fisher_ora`.
        Filters: analysis_id, organism, ontology, level / term_ids, tree, background, gene-set size, cluster size, trust filters.
        Returns: n_significant, by_cluster, by_term, clusters_tested, clusters_skipped, term_validation; one row = one (cluster, term) test.
        docs://tools/cluster_enrichment; summary=True first.
        """
        await ctx.info(
            f"cluster_enrichment analysis_id={analysis_id} "
            f"ontology={ontology} level={level}"
        )
        if ontology == "interpro" and interpro_type is None:
            raise ToolError(
                "cluster_enrichment(ontology='interpro') requires interpro_type "
                "— ranking across mixed InterPro entry types is not meaningful."
            )
        try:
            conn = _conn(ctx)
            result = api.cluster_enrichment(
                analysis_id=analysis_id,
                organism=organism,
                ontology=ontology,
                level=level,
                term_ids=term_ids,
                tree=tree,
                background=background,
                p_adjust_across=p_adjust_across,
                min_gene_set_size=min_gene_set_size,
                max_gene_set_size=max_gene_set_size,
                min_cluster_size=min_cluster_size,
                max_cluster_size=max_cluster_size,
                pvalue_cutoff=pvalue_cutoff,
                include_nonsignificant=include_nonsignificant,
                informative_only=informative_only,
                sources=sources, evidence=evidence,
                max_tier=max_tier, min_evidence_score=min_evidence_score,
                call_class=call_class, tcdb_call=tcdb_call, interpro_type=interpro_type,
                module_type=module_type,
                conn=conn,
            )
        except ValueError as e:
            raise ToolError(str(e)) from e

        envelope = result.to_envelope(summary=summary, limit=limit, offset=offset)

        # Emit warnings
        log_warnings = list(envelope.get("warnings") or [])
        if envelope.get("not_found"):
            log_warnings.append(f"{len(envelope['not_found'])} not_found")
        if envelope.get("not_matched"):
            log_warnings.append(f"{len(envelope['not_matched'])} not_matched (wrong organism)")
        tv = envelope.get("term_validation", {})
        for key in ("not_found", "wrong_ontology", "wrong_level"):
            if tv.get(key):
                log_warnings.append(f"{len(tv[key])} term_ids {key}")
        if envelope.get("clusters_skipped"):
            log_warnings.append(f"{len(envelope['clusters_skipped'])} clusters skipped")
        if log_warnings:
            await ctx.warning("; ".join(log_warnings))

        return ClusterEnrichmentResponse(**envelope)

    @mcp.tool(
        tags={"enrichment", "expression"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False},
    )
    async def gene_set_enrichment(
        ctx: Context,
        organism: OrganismRequiredParam,
        experiment_ids: Annotated[list[str], Field(
            description="Experiments to pull DE from. Get IDs from list_experiments "
                        "or de_table_qc.",
        )],
        gene_sets: Annotated[dict[str, list[str]], Field(
            description="Your gene sets to test, {set_name: [locus_tags]} (>= 1 set, "
                        "unique non-empty names). Tags not in the organism land in "
                        "not_found_genes; a set left empty in empty_gene_sets.",
        )],
        direction: Annotated[Literal["up", "down", "both"], Field(
            description="DE direction(s) to test as foreground.",
        )] = "both",
        significant_only: Annotated[bool, Field(
            description="If true, only significant DE rows count as foreground.",
        )] = True,
        background: Annotated[str | list[str], Field(
            description="'auto' (default: a full table's listed genes, else the genome), "
                        "'table_scope' (the table's rows), 'organism', or a locus_tag "
                        "list. See docs://analysis/enrichment.",
        )] = "auto",
        p_adjust_across: Annotated[Literal["tables", "terms"], Field(
            description="BH family: 'tables' (default; one set across every table × "
                        "timepoint × direction in this call) or 'terms' (all sets within "
                        "one table × timepoint × direction). See docs://analysis/enrichment.",
        )] = "tables",
        min_gene_set_size: Annotated[int, Field(
            description="Per-cluster M filter: skip sets with fewer members in the background.",
            ge=0,
        )] = 1,
        max_gene_set_size: Annotated[int | None, Field(
            description="Per-cluster M filter upper bound. None disables.",
            ge=1,
        )] = None,
        pvalue_cutoff: Annotated[float, Field(
            description="Significance threshold for `p_adjust`.",
            gt=0, lt=1,
        )] = 0.05,
        include_nonsignificant: Annotated[bool, Field(
            description=(
                "Include rows with `p_adjust >= pvalue_cutoff`. Default False — only "
                "significant rows are returned and `total_matching` == `n_significant`; "
                "pass True to page through every tested row."
            ),
        )] = False,
        timepoint_filter: Annotated[list[str] | None, Field(
            description="Restrict to these timepoint labels. Useful for 10+ timepoint experiments.",
        )] = None,
        growth_phases: GrowthPhasesParam = None,
        summary: SummaryParam = False,
        limit: LimitParam = 25,
        offset: OffsetParam = 0,
    ) -> GeneSetEnrichmentResponse:
        """Test your own gene sets for over-representation (Fisher + BH) among DE genes in ONE organism, per experiment × timepoint × direction × set.

        Use for sets you supply (a paper list, `genes_by_ontology`, `genes_in_cluster`); KG terms are `pathway_enrichment`. Pick experiment_ids via `de_table_qc` first.
        Filters: experiment_ids, gene_sets, direction, background, p_adjust_across, set size, timepoints.
        Returns: n_significant, by_experiment, by_background_mode, not_found_genes, empty_gene_sets; one row = one test.
        docs://tools/gene_set_enrichment; docs://analysis/enrichment; summary=True first.
        """
        await ctx.info(
            f"gene_set_enrichment organism={organism} experiments={len(experiment_ids)} "
            f"gene_sets={len(gene_sets)} p_adjust_across={p_adjust_across}"
        )
        try:
            conn = _conn(ctx)
            result = api.gene_set_enrichment(
                organism=organism,
                experiment_ids=experiment_ids,
                gene_sets=gene_sets,
                direction=direction,
                significant_only=significant_only,
                background=background,
                p_adjust_across=p_adjust_across,
                min_gene_set_size=min_gene_set_size,
                max_gene_set_size=max_gene_set_size,
                pvalue_cutoff=pvalue_cutoff,
                include_nonsignificant=include_nonsignificant,
                timepoint_filter=timepoint_filter,
                growth_phases=growth_phases,
                conn=conn,
            )
        except ValueError as e:
            await ctx.warning(f"gene_set_enrichment error: {e}")
            raise ToolError(str(e)) from e

        envelope = result.to_envelope(summary=summary, limit=limit, offset=offset)

        log_warnings = []
        if envelope.get("not_found"):
            log_warnings.append(f"{len(envelope['not_found'])} experiment_ids not_found")
        if envelope.get("not_matched"):
            log_warnings.append(f"{len(envelope['not_matched'])} not_matched (wrong organism)")
        if envelope.get("no_expression"):
            log_warnings.append(f"{len(envelope['no_expression'])} no_expression (no DE rows)")
        if envelope.get("not_found_experiments"):
            log_warnings.append(
                f"{len(envelope['not_found_experiments'])} not_found_experiments"
            )
        nfg = envelope.get("not_found_genes") or {}
        n_missing = sum(len(v) for v in nfg.values())
        if n_missing:
            log_warnings.append(f"{n_missing} locus_tags not_found_genes")
        if envelope.get("empty_gene_sets"):
            log_warnings.append(f"{len(envelope['empty_gene_sets'])} empty_gene_sets")
        if envelope.get("clusters_skipped"):
            log_warnings.append(f"{len(envelope['clusters_skipped'])} clusters skipped")
        if log_warnings:
            await ctx.warning("; ".join(log_warnings))

        return GeneSetEnrichmentResponse(**envelope)

    # ── genes_by_numeric_metric breakdowns ─────────────────────────────

    class GenesByNumericMetricOrganismBreakdown(BaseModel):
        organism_name: str = Field(
            description="Organism (e.g. 'Prochlorococcus MED4').")
        count: int = Field(description="Rows from this organism in current result.")

    class GenesByNumericMetricCompartmentBreakdown(BaseModel):
        compartment: str = Field(description="Sample compartment.")
        count: int = Field(description="Rows in this compartment.")

    class GenesByNumericMetricPublicationBreakdown(BaseModel):
        publication_doi: str = Field(description="Parent publication DOI.")
        count: int = Field(description="Rows from this publication.")

    class GenesByNumericMetricExperimentBreakdown(BaseModel):
        experiment_id: str = Field(description="Parent experiment id.")
        count: int = Field(description="Rows from this experiment.")

    class GenesByNumericMetricCategoryBreakdown(BaseModel):
        gene_category: str = Field(description="Gene functional category.")
        count: int = Field(description="Rows in this category.")

    class GenesByNumericMetricBreakdown(BaseModel):
        """Per-DM rollup: filtered-slice value distribution + full-DM context."""
        derived_metric_id: str = Field(description="Unique DM id.")
        name: str = Field(description="DM human label.")
        metric_type: str = Field(description="Category tag.")
        value_kind: Literal["numeric"] = Field(
            description="Always 'numeric' in this tool; kept for cross-tool "
                        "row-shape consistency.")
        count: int = Field(
            description="Rows contributed by this DM after filters.")
        # Filtered slice (query-time)
        value_min: float | None = Field(
            default=None, description="Min `r.value` in filtered slice.")
        value_q1: float | None = Field(
            default=None, description="Q1 of `r.value` in filtered slice.")
        value_median: float | None = Field(
            default=None, description="Median of `r.value` in filtered slice.")
        value_q3: float | None = Field(
            default=None, description="Q3 of `r.value` in filtered slice.")
        value_max: float | None = Field(
            default=None, description="Max `r.value` in filtered slice.")
        # Full DM (precomputed dm.value_*)
        dm_value_min: float | None = Field(
            default=None,
            description="Full-DM min (precomputed `dm.value_min`). Populated "
                        "on every numeric DM.")
        dm_value_q1: float | None = Field(
            default=None,
            description="Full-DM Q1 (precomputed `dm.value_q1`).")
        dm_value_median: float | None = Field(
            default=None,
            description="Full-DM median (precomputed `dm.value_median`).")
        dm_value_q3: float | None = Field(
            default=None,
            description="Full-DM Q3 (precomputed `dm.value_q3`).")
        dm_value_max: float | None = Field(
            default=None,
            description="Full-DM max (precomputed `dm.value_max`).")
        # Rank distribution (filtered, rankable-only)
        rank_min: int | None = Field(
            default=None,
            description="Min rank in filtered slice. Null on non-rankable DMs.")
        rank_max: int | None = Field(
            default=None,
            description="Max rank in filtered slice. Null on non-rankable DMs.")

    class ExcludedDerivedMetric(BaseModel):
        derived_metric_id: str = Field(description="DM id that was excluded.")
        metric_type: str = Field(description="DM metric_type tag.")
        rankable: bool = Field(description="DM `rankable` flag.")
        has_p_value: bool = Field(description="DM `has_p_value` flag.")
        reason: str = Field(
            description="Human-readable explanation, e.g. "
                        "'non-rankable; bucket filter does not apply'.")

    # ── genes_by_numeric_metric per-row result ─────────────────────────

    class GenesByNumericMetricResult(SparseRow):
        # Identity / routing (5)
        locus_tag: str = Field(
            description="Gene locus tag (e.g. 'PMM1545').")
        gene_name: str | None = Field(
            default=None,
            description="Gene name (e.g. 'rpsH'); null when KG has none.")
        product: str | None = Field(
            default=None,
            description="Gene product (e.g. '30S ribosomal protein S8').")
        gene_category: str | None = Field(
            default=None,
            description="Functional category (e.g. 'Translation').")
        organism_name: str | None = Field(
            default=None,
            description="Organism (e.g. 'Prochlorococcus MED4'). Also in "
                        "`by_organism`. Verbose only.")
        # DM identity (2)
        derived_metric_id: str = Field(
            description="Unique parent-DM id.")
        name: str | None = Field(
            default=None,
            description="DM human label. Also in `by_metric`. Verbose only.")
        # Gate echoes (3) — sourced from parent DM, coerced to Python bool
        value_kind: Literal["numeric"] | None = Field(
            default=None,
            description="Always 'numeric' for this tool; kept for cross-tool "
                        "row-shape consistency with `gene_derived_metrics`. "
                        "Also in `by_metric`. Verbose only.")
        rankable: bool | None = Field(
            default=None,
            description="Echoed from parent DM; True iff "
                        "`rank_by_metric`/`metric_percentile`/`metric_bucket` "
                        "carry data. Also in `by_metric`. Verbose only.")
        has_p_value: bool | None = Field(
            default=None,
            description="Echoed from parent DM; True iff "
                        "`adjusted_p_value`/`significant` carry data (none "
                        "in current KG). Also in `by_metric`. Verbose only.")
        # Numeric value (4)
        value: float = Field(description="Measurement value.")
        rank_by_metric: int | None = Field(
            default=None,
            description="Rank by value (1=highest). Populated only when "
                        "rankable=True.")
        metric_percentile: float | None = Field(
            default=None,
            description="Percentile (0-100). Same gate as rank_by_metric.")
        metric_bucket: str | None = Field(
            default=None,
            description="Bucket label (top_decile / top_quartile / mid / "
                        "low). Same gate.")
        # Pydantic-only forward-compat (2; not in current Cypher RETURN)
        adjusted_p_value: float | None = Field(
            default=None,
            description="BH-adjusted p-value. Populated only when "
                        "has_p_value=True. None in current KG.")
        significant: bool | None = Field(
            default=None,
            description="Significance flag. Same gate as adjusted_p_value.")
        # ── Verbose adds (default None / [] when verbose=False) ─────────
        metric_type: str | None = Field(
            default=None,
            description="Category tag. Verbose only.")
        field_description: str | None = Field(
            default=None,
            description="Detailed explanation of what this DM measures. "
                        "Verbose only.")
        unit: str | None = Field(
            default=None,
            description="Measurement unit. Verbose only.")
        compartment: str | None = Field(
            default=None,
            description="Sample compartment. Verbose only.")
        experiment_id: str | None = Field(
            default=None,
            description="Parent experiment id. Verbose only.")
        publication_doi: str | None = Field(
            default=None,
            description="Parent publication DOI. Verbose only.")
        treatment_type: list[str] = Field(
            default_factory=list,
            description="Treatment type(s). Verbose only.")
        background_factors: list[str] = Field(
            default_factory=list,
            description="Background factor(s). Verbose only.")
        treatment: str | None = Field(
            default=None,
            description="Treatment description in plain language. Verbose only.")
        light_condition: str | None = Field(
            default=None,
            description="Light regime. Verbose only.")
        experimental_context: str | None = Field(
            default=None,
            description="Longer experimental setup description. Verbose only.")
        gene_function_description: str | None = Field(
            default=None,
            description="Gene functional description (gene-level). Verbose only.")
        gene_summary: str | None = Field(
            default=None,
            description="Gene summary text (gene-level). Verbose only.")
        p_value: float | None = Field(
            default=None,
            description="Raw p-value; gated on has_p_value=True. Verbose "
                        "only. None in current KG.")

    # ── genes_by_numeric_metric envelope ───────────────────────────────

    class GenesByNumericMetricResponse(BaseModel):
        total_matching: int = Field(
            description="Rows after all filters + gate exclusion.")
        total_derived_metrics: int = Field(
            description="Distinct DMs contributing rows.")
        total_genes: int = Field(description="Distinct genes in results.")
        by_organism: list[GenesByNumericMetricOrganismBreakdown] = Field(
            default_factory=list, description="Rows per organism.")
        by_compartment: list[GenesByNumericMetricCompartmentBreakdown] = Field(
            default_factory=list, description="Rows per compartment.")
        by_publication: list[GenesByNumericMetricPublicationBreakdown] = Field(
            default_factory=list, description="Rows per publication.")
        by_experiment: list[GenesByNumericMetricExperimentBreakdown] = Field(
            default_factory=list, description="Rows per experiment.")
        by_metric: list[GenesByNumericMetricBreakdown] = Field(
            default_factory=list,
            description="Per-DM rollup: filtered-slice value distribution + "
                        "full-DM context. Sorted by count desc.")
        top_categories: list[GenesByNumericMetricCategoryBreakdown] = Field(
            default_factory=list,
            description="Top 5 gene categories by count.")
        genes_per_metric_max: int = Field(
            default=0, description="Largest per-DM gene count.")
        genes_per_metric_median: float = Field(
            default=0.0, description="Median per-DM gene count.")
        not_found_ids: list[str] = Field(
            default_factory=list,
            description="`derived_metric_ids` inputs absent from the KG "
                        "entirely (any kind, any organism).")
        not_matched_ids: list[str] = Field(
            default_factory=list,
            description="`derived_metric_ids` that exist but produced 0 "
                        "rows — either a different `value_kind` (see "
                        "`warnings` for the sibling tool to use) or 0 rows "
                        "after edge-level filters (excludes gate-excluded "
                        "DMs).")
        not_found_metric_types: list[str] = Field(
            default_factory=list,
            description="`metric_types` inputs that match no DM after scoping.")
        not_matched_metric_types: list[str] = Field(
            default_factory=list,
            description="`metric_types` whose DMs produced 0 rows.")
        not_matched_organism: str | None = Field(
            default=None,
            description="`organism` arg that matched no surviving (correct-"
                        "kind) DM — set only when the DM(s) genuinely exist "
                        "elsewhere; `warnings` lists the organisms they "
                        "belong to.")
        excluded_derived_metrics: list[ExcludedDerivedMetric] = Field(
            default_factory=list,
            description="DMs dropped by rankable / has_p_value gate. Always "
                        "present (empty list when no exclusions).")
        warnings: list[str] = Field(
            default_factory=list,
            description="Human-readable summary of excluded_derived_metrics, "
                        "a closed-vocabulary filter value (compartment / "
                        "treatment_type / background_factors / "
                        "growth_phases) not found in the live vocabulary, "
                        "or an `organism` that matches no OrganismTaxon at "
                        "all (distinct from not_matched_organism).")
        returned: int = Field(description="Length of results list.")
        offset: int = Field(default=0, description="Pagination offset used.")
        truncated: bool = Field(
            description="True when total_matching > offset + returned.")
        results: list[GenesByNumericMetricResult] = Field(
            default_factory=list,
            description="One row per gene × DM. Empty when summary=True.")

    @mcp.tool(
        tags={"derived-metrics", "genes", "drill-down", "numeric"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False},
    )
    async def genes_by_numeric_metric(
        ctx: Context,
        # ── Selection (exactly one required, mutually exclusive) ────────
        derived_metric_ids: Annotated[list[str] | None, Field(
            description="DerivedMetric node IDs to drill into. Use when the "
                        "same `metric_type` appears across publications / "
                        "organisms and you need to pin one. Discover IDs via "
                        "`list_derived_metrics`. Mutually exclusive with "
                        "`metric_types`. An id that exists as a different "
                        "kind (boolean / categorical) moves to "
                        "`not_matched_ids` with a `warnings` entry naming "
                        "the sibling tool.",
        )] = None,
        metric_types: Annotated[list[str] | None, Field(
            description="Metric-type tags (e.g. ['damping_ratio', "
                        "'diel_amplitude_protein_log2']). Unions every DM "
                        "carrying that tag, then narrows by scoping filters. "
                        "Same tag can span organisms / publications — pin one "
                        "specific DM via `derived_metric_ids` instead. "
                        "Mutually exclusive with `derived_metric_ids`.",
        )] = None,
        # ── DM-scoping filters (intersected with selection) ─────────────
        organism: OrganismParam = None,
        locus_tags: Annotated[list[str] | None, Field(
            description="Restrict drill-down to a specific gene set (e.g. DE "
                        "hits from `differential_expression_by_gene`). Filter "
                        "on `g.locus_tag IN $locus_tags` post-MATCH. Genes "
                        "with no edge for the selected DM produce no row "
                        "(silent — surfaced via `total_genes` shortfall).",
        )] = None,
        experiment_ids: Annotated[list[str] | None, Field(
            description="Scope to DMs from one or more experiments.",
        )] = None,
        publication_dois: PublicationDoisParam = None,
        compartment: CompartmentParam = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        growth_phases: GrowthPhasesParam = None,
        # ── Edge-level filters: always-available (any numeric DM) ───────
        min_value: Annotated[float | None, Field(
            description="Lower bound on `r.value`. Always applicable — no gate. "
                        "Use for raw-threshold queries on non-rankable DMs "
                        "(e.g. mascot probability >= 99).",
        )] = None,
        max_value: Annotated[float | None, Field(
            description="Upper bound on `r.value`. Always applicable.",
        )] = None,
        # ── Edge-level filters: RANKABLE-GATED ──────────────────────────
        min_percentile: Annotated[float | None, Field(
            description="Lower bound on `r.metric_percentile` (0-100). "
                        "**Rankable-gated** — raises if every selected DM has "
                        "`rankable=False`. Soft-excludes non-rankable DMs from "
                        "mixed input, surfaced in `excluded_derived_metrics`.",
            ge=0, le=100,
        )] = None,
        max_percentile: Annotated[float | None, Field(
            description="Upper bound on `r.metric_percentile`. "
                        "**Rankable-gated.**",
            ge=0, le=100,
        )] = None,
        metric_bucket: Annotated[
            list[Literal["top_decile", "top_quartile", "mid", "low"]] | None,
            Field(
                description="Bucket label(s). **Rankable-gated.** Buckets "
                            "are decile / quartile splits computed at "
                            "import time per DM.",
            ),
        ] = None,
        max_rank: Annotated[int | None, Field(
            description="Cap on `r.rank_by_metric` (1 = highest). Use for "
                        "top-N drill-down. **Rankable-gated.**",
            ge=1,
        )] = None,
        # ── Edge-level filters: HAS_P_VALUE-GATED ───────────────────────
        significant_only: Annotated[bool, Field(
            description="Filter to `r.significant='significant'`. **has_p_value-gated** "
                        "— raises in the current KG (no DM has p-values yet). "
                        "Forward-compat surface; check "
                        "`list_derived_metrics(has_p_value=True)` before using.",
        )] = False,
        max_adjusted_p_value: Annotated[float | None, Field(
            description="Upper bound on `r.adjusted_p_value`. "
                        "**has_p_value-gated**.",
            ge=0, le=1,
        )] = None,
        # ── Result-size controls ────────────────────────────────────────
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 25,
        offset: OffsetParam = 0,
    ) -> GenesByNumericMetricResponse:
        """Numeric DerivedMetric edges — one row per gene × DM with its raw value; cross-organism.

        Use for value, percentile, bucket or rank cutoffs after `list_derived_metrics`; flags `genes_by_boolean_metric`, labels `genes_by_categorical_metric`.
        Filters: derived_metric_ids XOR metric_types, organism, locus_tags, min/max_value, min/max_percentile, metric_bucket, max_rank.
        Returns: by_metric (vs full-DM), by_organism, excluded_derived_metrics, not_found_ids, not_found_metric_types, not_matched_ids, not_matched_metric_types; one row = one edge.
        docs://tools/genes_by_numeric_metric; summary=True first.
        """
        selection_size = (
            len(derived_metric_ids) if derived_metric_ids is not None
            else (len(metric_types) if metric_types is not None else 0)
        )
        gate_filters_present = [
            name for name, val in (
                ("min_percentile", min_percentile),
                ("max_percentile", max_percentile),
                ("metric_bucket", metric_bucket),
                ("max_rank", max_rank),
                ("significant_only", significant_only or None),
                ("max_adjusted_p_value", max_adjusted_p_value),
            ) if val is not None
        ]
        await ctx.info(
            f"genes_by_numeric_metric selection_size={selection_size} "
            f"gate_filters={gate_filters_present}"
        )
        try:
            conn = _conn(ctx)
            data = api.genes_by_numeric_metric(
                derived_metric_ids=derived_metric_ids,
                metric_types=metric_types,
                organism=organism,
                locus_tags=locus_tags,
                experiment_ids=experiment_ids,
                publication_dois=publication_dois,
                compartment=compartment,
                treatment_type=treatment_type,
                background_factors=background_factors,
                growth_phases=growth_phases,
                min_value=min_value,
                max_value=max_value,
                min_percentile=min_percentile,
                max_percentile=max_percentile,
                metric_bucket=metric_bucket,
                max_rank=max_rank,
                significant_only=significant_only,
                max_adjusted_p_value=max_adjusted_p_value,
                summary=summary,
                verbose=verbose,
                limit=limit,
                offset=offset,
                conn=conn,
            )
        except ValueError as e:
            await ctx.warning(f"genes_by_numeric_metric error: {e}")
            raise ToolError(str(e)) from e
        except Exception as e:
            await ctx.error(f"genes_by_numeric_metric unexpected error: {e}")
            raise ToolError(f"Error in genes_by_numeric_metric: {e}")

        if data["excluded_derived_metrics"]:
            await ctx.warning(
                f"{len(data['excluded_derived_metrics'])} DM(s) excluded; "
                "see `excluded_derived_metrics` in envelope"
            )

        # Build response in NEW LOCAL VARIABLES — don't mutate `data`.
        by_organism = [GenesByNumericMetricOrganismBreakdown(**x)
                       for x in data["by_organism"]]
        by_compartment = [GenesByNumericMetricCompartmentBreakdown(**x)
                          for x in data["by_compartment"]]
        by_publication = [GenesByNumericMetricPublicationBreakdown(**x)
                          for x in data["by_publication"]]
        by_experiment = [GenesByNumericMetricExperimentBreakdown(**x)
                         for x in data["by_experiment"]]
        by_metric = [GenesByNumericMetricBreakdown(**x)
                     for x in data["by_metric"]]
        top_categories = [GenesByNumericMetricCategoryBreakdown(**x)
                          for x in data["top_categories"]]
        excluded_derived_metrics = [ExcludedDerivedMetric(**x)
                                    for x in data["excluded_derived_metrics"]]
        results = [GenesByNumericMetricResult(**r) for r in data["results"]]

        response = GenesByNumericMetricResponse(
            total_matching=data["total_matching"],
            total_derived_metrics=data["total_derived_metrics"],
            total_genes=data["total_genes"],
            by_organism=by_organism,
            by_compartment=by_compartment,
            by_publication=by_publication,
            by_experiment=by_experiment,
            by_metric=by_metric,
            top_categories=top_categories,
            genes_per_metric_max=data["genes_per_metric_max"],
            genes_per_metric_median=data["genes_per_metric_median"],
            not_found_ids=data["not_found_ids"],
            not_matched_ids=data["not_matched_ids"],
            not_found_metric_types=data["not_found_metric_types"],
            not_matched_metric_types=data["not_matched_metric_types"],
            not_matched_organism=data.get("not_matched_organism"),
            excluded_derived_metrics=excluded_derived_metrics,
            warnings=data["warnings"],
            returned=data["returned"],
            offset=data.get("offset", 0),
            truncated=data["truncated"],
            results=results,
        )
        await ctx.info(
            f"Returning {response.returned} of {response.total_matching} "
            f"gene×DM rows"
        )
        return response

    # ── genes_by_boolean_metric Pydantic models ────────────────────────

    class GenesByBooleanMetricValueBreakdown(BaseModel):
        value: str = Field(
            description="Edge value: KG literal 'flagged' or 'not_flagged'.")
        count: int = Field(description="Rows with this value.")

    class GenesByBooleanMetricBreakdown(BaseModel):
        """Per-DM rollup: filtered-slice + full-DM positive/negative tallies."""
        derived_metric_id: str = Field(description="Unique DM id.")
        name: str = Field(description="DM human label.")
        metric_type: str = Field(description="Category tag.")
        value_kind: Literal["boolean"] = Field(
            description="Always 'boolean' in this tool.")
        count: int = Field(
            description="Rows contributed by this DM after filters.")
        # Filtered slice (query-time)
        true_count: int = Field(
            description="Rows in filtered slice with r.value='flagged'.")
        false_count: int = Field(
            description="Rows in filtered slice with r.value='not_flagged' "
                        "(tested-absent; populated on 11 of 34 boolean "
                        "DMs, 0 on positive-only DMs).")
        # Full DM (precomputed)
        dm_total_gene_count: int = Field(
            description="Full-DM total gene count (precomputed "
                        "`dm.total_gene_count`).")
        dm_true_count: int = Field(
            description="Full-DM positive tally (precomputed "
                        "`dm.flag_true_count`).")
        dm_false_count: int = Field(
            description="Full-DM negative tally (precomputed "
                        "`dm.flag_false_count` — populated on the boolean "
                        "DMs that store `not_flagged` edges, 0 on "
                        "positive-only DMs).")

    class GenesByBooleanMetricResult(SparseRow):
        # Identity / routing (5)
        locus_tag: str = Field(
            description="Gene locus tag (e.g. 'PMM0090').")
        gene_name: str | None = Field(
            default=None, description="Gene symbol; null when KG has none.")
        product: str | None = Field(
            default=None, description="Gene product.")
        gene_category: str | None = Field(
            default=None, description="Coarse functional category.")
        organism_name: str | None = Field(
            default=None,
            description="Organism (e.g. 'Prochlorococcus MED4'). Also in "
                        "`by_organism`. Verbose only.")
        # DM identity (2)
        derived_metric_id: str = Field(description="Unique parent-DM id.")
        name: str | None = Field(
            default=None,
            description="DM human label. Also in `by_metric`. Verbose only.")
        # Gate echoes (3) — kept for cross-tool row-shape consistency
        value_kind: Literal["boolean"] | None = Field(
            default=None,
            description="Always 'boolean' for this tool; kept for cross-tool "
                        "row-shape consistency with `genes_by_numeric_metric`. "
                        "Also in `by_metric`. Verbose only.")
        rankable: bool | None = Field(
            default=None,
            description="DM-level rankable flag (always False for boolean "
                        "DMs in the current KG). Also in `by_metric`. "
                        "Verbose only.")
        has_p_value: bool | None = Field(
            default=None,
            description="DM-level p-value flag (always False for boolean "
                        "DMs in the current KG). Also in `by_metric`. "
                        "Verbose only.")
        # Edge value (1)
        value: str = Field(
            description="'flagged' or 'not_flagged' (KG two-state literal — see KG-spec "
                        "BioCypher constraint).")
        # ── Verbose adds (default None) ─────────────────────────────────
        metric_type: str | None = Field(
            default=None, description="Category tag. Verbose only.")
        field_description: str | None = Field(
            default=None,
            description="Detailed explanation of what this DM measures. "
                        "Verbose only.")
        unit: str | None = Field(
            default=None,
            description="Measurement unit (typically null for boolean DMs). "
                        "Verbose only.")
        compartment: str | None = Field(
            default=None,
            description="Sample compartment. Verbose only.")
        experiment_id: str | None = Field(
            default=None, description="Parent experiment id. Verbose only.")
        publication_doi: str | None = Field(
            default=None, description="Parent publication DOI. Verbose only.")
        treatment_type: list[str] | None = Field(
            default=None,
            description="Treatment type(s). Verbose only.")
        background_factors: list[str] | None = Field(
            default=None,
            description="Background factor(s). Verbose only.")
        treatment: str | None = Field(
            default=None,
            description="Treatment description in plain language. Verbose only.")
        light_condition: str | None = Field(
            default=None, description="Light regime. Verbose only.")
        experimental_context: str | None = Field(
            default=None,
            description="Longer experimental setup description. Verbose only.")
        gene_function_description: str | None = Field(
            default=None,
            description="Gene functional description (gene-level). Verbose only.")
        gene_summary: str | None = Field(
            default=None,
            description="Gene summary text (gene-level). Verbose only.")

    class GenesByBooleanMetricResponse(BaseModel):
        total_matching: int = Field(
            description="Rows post-filter (gene × DM pairs).")
        total_derived_metrics: int = Field(
            description="Distinct DMs contributing rows.")
        total_genes: int = Field(description="Distinct genes in results.")
        by_organism: list[GenesByNumericMetricOrganismBreakdown] = Field(
            default_factory=list, description="Rows per organism.")
        by_compartment: list[GenesByNumericMetricCompartmentBreakdown] = Field(
            default_factory=list, description="Rows per compartment.")
        by_publication: list[GenesByNumericMetricPublicationBreakdown] = Field(
            default_factory=list, description="Rows per publication.")
        by_experiment: list[GenesByNumericMetricExperimentBreakdown] = Field(
            default_factory=list, description="Rows per experiment.")
        by_value: list[GenesByBooleanMetricValueBreakdown] = Field(
            default_factory=list,
            description="Frequency rollup of `r.value` across surviving rows. "
                        "Values are 'flagged' / 'not_flagged'; not_flagged "
                        "rows exist on 11 of 34 boolean DMs.")
        top_categories: list[GenesByNumericMetricCategoryBreakdown] = Field(
            default_factory=list, description="Top 5 gene categories by count.")
        by_metric: list[GenesByBooleanMetricBreakdown] = Field(
            default_factory=list,
            description="Per-DM rollup: filtered-slice true/false counts + "
                        "full-DM precomputed tallies. Sorted by count desc.")
        genes_per_metric_max: int = Field(
            default=0, description="Largest per-DM gene count.")
        genes_per_metric_median: float = Field(
            default=0.0, description="Median per-DM gene count.")
        not_found_ids: list[str] = Field(
            default_factory=list,
            description="`derived_metric_ids` inputs absent from the KG "
                        "entirely (any kind, any organism), or scoped out "
                        "by compartment / treatment_type / "
                        "background_factors / growth_phases / "
                        "publication_dois / experiment_ids.")
        not_matched_ids: list[str] = Field(
            default_factory=list,
            description="`derived_metric_ids` that exist but produced 0 "
                        "rows — either a different `value_kind` (see "
                        "`warnings` for the sibling tool to use) or 0 rows "
                        "after edge-level filters.")
        not_found_metric_types: list[str] = Field(
            default_factory=list,
            description="`metric_types` inputs that match no DM after scoping.")
        not_matched_metric_types: list[str] = Field(
            default_factory=list,
            description="`metric_types` whose DMs produced 0 rows.")
        not_matched_organism: str | None = Field(
            default=None,
            description="`organism` arg that matched no surviving (correct-"
                        "kind) DM — set only when the DM(s) genuinely exist "
                        "elsewhere; `warnings` lists the organisms they "
                        "belong to.")
        excluded_derived_metrics: list[ExcludedDerivedMetric] = Field(
            default_factory=list,
            description="Always [] for boolean DMs (no rankable / has_p_value "
                        "gates). Kept for cross-tool envelope-shape "
                        "consistency.")
        warnings: list[str] = Field(
            default_factory=list,
            description="No rankable / has_p_value gates exist for boolean "
                        "DMs, so excluded_derived_metrics stays []; warnings "
                        "still carries a closed-vocabulary filter value "
                        "(compartment / treatment_type / background_factors "
                        "/ growth_phases) not found in the live vocabulary, "
                        "or an `organism` that matches no OrganismTaxon at "
                        "all (distinct from not_matched_organism).")
        returned: int = Field(description="Length of results list.")
        offset: int = Field(default=0, description="Pagination offset used.")
        truncated: bool = Field(
            description="True when total_matching > offset + returned.")
        results: list[GenesByBooleanMetricResult] = Field(
            default_factory=list,
            description="One row per gene × DM. Empty when summary=True.")

    @mcp.tool(
        tags={"derived_metric", "boolean", "drill_down"},
        annotations={"readOnlyHint": True},
    )
    async def genes_by_boolean_metric(
        ctx: Context,
        # ── Selection (exactly one required, mutually exclusive) ────────
        derived_metric_ids: Annotated[list[str] | None, Field(
            description="Boolean DerivedMetric node IDs. Use when the same "
                        "`metric_type` appears across organisms / publications "
                        "and you need to pin one. Discover IDs via "
                        "`list_derived_metrics(value_kind='boolean')`. "
                        "Mutually exclusive with `metric_types`. An id that "
                        "exists as a different kind (numeric / categorical) "
                        "moves to `not_matched_ids` with a `warnings` entry "
                        "naming the sibling tool.",
        )] = None,
        metric_types: Annotated[list[str] | None, Field(
            description="Boolean metric-type tags (e.g. "
                        "['vesicle_proteome_member', "
                        "'periodic_in_coculture_LD']). Unions every DM "
                        "carrying that tag, then narrows by scoping filters. "
                        "Same tag can span organisms / publications — pin "
                        "one specific DM via `derived_metric_ids` instead. "
                        "Mutually exclusive with `derived_metric_ids`.",
        )] = None,
        # ── DM-scoping filters (intersected with selection) ─────────────
        organism: OrganismParam = None,
        locus_tags: Annotated[list[str] | None, Field(
            description="Restrict drill-down to a specific gene set (e.g. DE "
                        "hits from `differential_expression_by_gene`). Filter "
                        "on `g.locus_tag IN $locus_tags` post-MATCH. Genes "
                        "with no edge for the selected DM produce no row.",
        )] = None,
        experiment_ids: Annotated[list[str] | None, Field(
            description="Scope to DMs from one or more experiments.",
        )] = None,
        publication_dois: PublicationDoisParam = None,
        compartment: CompartmentParam = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        growth_phases: GrowthPhasesParam = None,
        # ── Edge-level filter (kind-specific) ───────────────────────────
        flag_value: Annotated[bool | None, Field(
            description="Filter on `r.value`: True keeps `'flagged'` edges, "
                        "False keeps `'not_flagged'` edges (tested-absent — "
                        "real biology, stored on 11 of 34 boolean DMs; the "
                        "rest are positive-only and return 0 rows for False). "
                        "Check `by_metric[*].false_count` before reading an "
                        "absent gene as 'not flagged' vs 'not assessed'.",
        )] = None,
        # ── Result-size controls ────────────────────────────────────────
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 25,
        offset: OffsetParam = 0,
    ) -> GenesByBooleanMetricResponse:
        """Boolean DerivedMetric edges — one row per gene × DM × edge value; cross-organism.

        Use for flag membership after `list_derived_metrics`; values `genes_by_numeric_metric`, labels `genes_by_categorical_metric`.
        Filters: derived_metric_ids XOR metric_types, organism, locus_tags, flag_value, plus the publication / experiment / condition filters.
        Returns: by_value, by_metric (vs full-DM, incl. false_count), by_organism, not_found_ids, not_found_metric_types, not_matched_ids, not_matched_metric_types; one row = one edge.
        docs://tools/genes_by_boolean_metric; summary=True first.
        """
        selection_size = (
            len(derived_metric_ids) if derived_metric_ids is not None
            else (len(metric_types) if metric_types is not None else 0)
        )
        await ctx.info(
            f"genes_by_boolean_metric selection_size={selection_size} "
            f"flag_value={flag_value}"
        )
        try:
            conn = _conn(ctx)
            data = api.genes_by_boolean_metric(
                derived_metric_ids=derived_metric_ids,
                metric_types=metric_types,
                organism=organism,
                locus_tags=locus_tags,
                experiment_ids=experiment_ids,
                publication_dois=publication_dois,
                compartment=compartment,
                treatment_type=treatment_type,
                background_factors=background_factors,
                growth_phases=growth_phases,
                flag_value=flag_value,
                summary=summary,
                verbose=verbose,
                limit=limit,
                offset=offset,
                conn=conn,
            )
        except ValueError as e:
            await ctx.warning(f"genes_by_boolean_metric error: {e}")
            raise ToolError(str(e)) from e
        except Exception as e:
            await ctx.error(f"genes_by_boolean_metric unexpected error: {e}")
            raise ToolError(f"Error in genes_by_boolean_metric: {e}")

        # Build response in NEW LOCAL VARIABLES — don't mutate `data`.
        by_organism = [GenesByNumericMetricOrganismBreakdown(**x)
                       for x in data["by_organism"]]
        by_compartment = [GenesByNumericMetricCompartmentBreakdown(**x)
                          for x in data["by_compartment"]]
        by_publication = [GenesByNumericMetricPublicationBreakdown(**x)
                          for x in data["by_publication"]]
        by_experiment = [GenesByNumericMetricExperimentBreakdown(**x)
                         for x in data["by_experiment"]]
        by_value = [GenesByBooleanMetricValueBreakdown(**x)
                    for x in data["by_value"]]
        top_categories = [GenesByNumericMetricCategoryBreakdown(**x)
                          for x in data["top_categories"]]
        by_metric = [GenesByBooleanMetricBreakdown(**x)
                     for x in data["by_metric"]]
        excluded_derived_metrics = [ExcludedDerivedMetric(**x)
                                    for x in data["excluded_derived_metrics"]]
        results = [GenesByBooleanMetricResult(**r) for r in data["results"]]

        response = GenesByBooleanMetricResponse(
            total_matching=data["total_matching"],
            total_derived_metrics=data["total_derived_metrics"],
            total_genes=data["total_genes"],
            by_organism=by_organism,
            by_compartment=by_compartment,
            by_publication=by_publication,
            by_experiment=by_experiment,
            by_value=by_value,
            top_categories=top_categories,
            by_metric=by_metric,
            genes_per_metric_max=data["genes_per_metric_max"],
            genes_per_metric_median=data["genes_per_metric_median"],
            not_found_ids=data["not_found_ids"],
            not_matched_ids=data["not_matched_ids"],
            not_found_metric_types=data["not_found_metric_types"],
            not_matched_metric_types=data["not_matched_metric_types"],
            not_matched_organism=data.get("not_matched_organism"),
            excluded_derived_metrics=excluded_derived_metrics,
            warnings=data["warnings"],
            returned=data["returned"],
            offset=data.get("offset", 0),
            truncated=data["truncated"],
            results=results,
        )
        await ctx.info(
            f"Returning {response.returned} of {response.total_matching} "
            f"gene×DM rows"
        )
        return response

    # ── genes_by_categorical_metric Pydantic models ────────────────────

    class GenesByCategoricalMetricCategoryFreq(BaseModel):
        category: str = Field(description="Category label.")
        count: int = Field(description="Rows with this category.")

    class GenesByCategoricalMetricBreakdown(BaseModel):
        """Per-DM rollup: filtered-slice category histogram + full-DM context."""
        derived_metric_id: str = Field(description="Unique DM id.")
        name: str = Field(description="DM human label.")
        metric_type: str = Field(description="Category tag.")
        value_kind: Literal["categorical"] = Field(
            description="Always 'categorical' in this tool.")
        count: int = Field(
            description="Rows contributed by this DM after filters.")
        # Filtered slice (query-time)
        by_category: list[GenesByCategoricalMetricCategoryFreq] = Field(
            default_factory=list,
            description="Filtered-slice per-DM frequency, computed via "
                        "`apoc.coll.frequencies` on filtered rows.")
        allowed_categories: list[str] = Field(
            default_factory=list,
            description="Schema-declared full set (`dm.allowed_categories`); "
                        "may be a superset of observed categories.")
        # Full DM (precomputed)
        dm_total_gene_count: int = Field(
            description="Full-DM total gene count (precomputed "
                        "`dm.total_gene_count`).")
        dm_by_category: list[GenesByCategoricalMetricCategoryFreq] = Field(
            default_factory=list,
            description="Full-DM histogram, zip of `dm.category_labels` + "
                        "`dm.category_counts`. Includes only observed "
                        "categories (may be a strict subset of "
                        "`allowed_categories`).")

    class GenesByCategoricalMetricResult(SparseRow):
        # Identity / routing (5)
        locus_tag: str = Field(
            description="Gene locus tag (e.g. 'PMM0097').")
        gene_name: str | None = Field(
            default=None, description="Gene symbol; null when KG has none.")
        product: str | None = Field(
            default=None, description="Gene product.")
        gene_category: str | None = Field(
            default=None, description="Coarse functional category.")
        organism_name: str | None = Field(
            default=None,
            description="Organism (e.g. 'Prochlorococcus MED4'). Also in "
                        "`by_organism`. Verbose only.")
        # DM identity (2)
        derived_metric_id: str = Field(description="Unique parent-DM id.")
        name: str | None = Field(
            default=None,
            description="DM human label. Also in `by_metric`. Verbose only.")
        # Gate echoes (3) — kept for cross-tool row-shape consistency
        value_kind: Literal["categorical"] | None = Field(
            default=None,
            description="Always 'categorical' for this tool; kept for "
                        "cross-tool row-shape consistency with "
                        "`genes_by_numeric_metric`. Also in `by_metric`. "
                        "Verbose only.")
        rankable: bool | None = Field(
            default=None,
            description="DM-level rankable flag (always False for categorical "
                        "DMs in the current KG). Also in `by_metric`. "
                        "Verbose only.")
        has_p_value: bool | None = Field(
            default=None,
            description="DM-level p-value flag (always False for categorical "
                        "DMs in the current KG). Also in `by_metric`. "
                        "Verbose only.")
        # Edge value (1)
        value: str = Field(
            description="Category label (one of the parent DM's "
                        "`allowed_categories`).")
        # ── Verbose adds (default None) ─────────────────────────────────
        metric_type: str | None = Field(
            default=None, description="Category tag. Verbose only.")
        field_description: str | None = Field(
            default=None,
            description="Detailed explanation of what this DM measures. "
                        "Verbose only.")
        unit: str | None = Field(
            default=None,
            description="Measurement unit (typically null for categorical "
                        "DMs). Verbose only.")
        compartment: str | None = Field(
            default=None, description="Sample compartment. Verbose only.")
        experiment_id: str | None = Field(
            default=None, description="Parent experiment id. Verbose only.")
        publication_doi: str | None = Field(
            default=None, description="Parent publication DOI. Verbose only.")
        treatment_type: list[str] | None = Field(
            default=None,
            description="Treatment type(s). Verbose only.")
        background_factors: list[str] | None = Field(
            default=None,
            description="Background factor(s). Verbose only.")
        treatment: str | None = Field(
            default=None,
            description="Treatment description in plain language. Verbose only.")
        light_condition: str | None = Field(
            default=None, description="Light regime. Verbose only.")
        experimental_context: str | None = Field(
            default=None,
            description="Longer experimental setup description. Verbose only.")
        gene_function_description: str | None = Field(
            default=None,
            description="Gene functional description (gene-level). Verbose only.")
        gene_summary: str | None = Field(
            default=None,
            description="Gene summary text (gene-level). Verbose only.")
        allowed_categories: list[str] | None = Field(
            default=None,
            description="Schema-declared full set for this row's parent DM. "
                        "Verbose only.")

    class GenesByCategoricalMetricResponse(BaseModel):
        total_matching: int = Field(
            description="Rows post-filter (gene × DM pairs).")
        total_derived_metrics: int = Field(
            description="Distinct DMs contributing rows.")
        total_genes: int = Field(description="Distinct genes in results.")
        by_organism: list[GenesByNumericMetricOrganismBreakdown] = Field(
            default_factory=list, description="Rows per organism.")
        by_compartment: list[GenesByNumericMetricCompartmentBreakdown] = Field(
            default_factory=list, description="Rows per compartment.")
        by_publication: list[GenesByNumericMetricPublicationBreakdown] = Field(
            default_factory=list, description="Rows per publication.")
        by_experiment: list[GenesByNumericMetricExperimentBreakdown] = Field(
            default_factory=list, description="Rows per experiment.")
        by_category: list[GenesByCategoricalMetricCategoryFreq] = Field(
            default_factory=list,
            description="Frequency rollup of `r.value` across surviving rows. "
                        "Cross-DM unioned — a category present in two DMs sums.")
        top_categories: list[GenesByNumericMetricCategoryBreakdown] = Field(
            default_factory=list, description="Top 5 gene categories by count.")
        by_metric: list[GenesByCategoricalMetricBreakdown] = Field(
            default_factory=list,
            description="Per-DM rollup: filtered-slice category histogram + "
                        "full-DM precomputed histogram. Sorted by count desc.")
        genes_per_metric_max: int = Field(
            default=0, description="Largest per-DM gene count.")
        genes_per_metric_median: float = Field(
            default=0.0, description="Median per-DM gene count.")
        not_found_ids: list[str] = Field(
            default_factory=list,
            description="`derived_metric_ids` inputs absent from the KG "
                        "entirely (any kind, any organism), or scoped out "
                        "by compartment / treatment_type / "
                        "background_factors / growth_phases / "
                        "publication_dois / experiment_ids.")
        not_matched_ids: list[str] = Field(
            default_factory=list,
            description="`derived_metric_ids` that exist but produced 0 "
                        "rows — either a different `value_kind` (see "
                        "`warnings` for the sibling tool to use) or 0 rows "
                        "after edge-level filters.")
        not_found_metric_types: list[str] = Field(
            default_factory=list,
            description="`metric_types` inputs that match no DM after scoping.")
        not_matched_metric_types: list[str] = Field(
            default_factory=list,
            description="`metric_types` whose DMs produced 0 rows.")
        not_matched_organism: str | None = Field(
            default=None,
            description="`organism` arg that matched no surviving (correct-"
                        "kind) DM — set only when the DM(s) genuinely exist "
                        "elsewhere; `warnings` lists the organisms they "
                        "belong to.")
        excluded_derived_metrics: list[ExcludedDerivedMetric] = Field(
            default_factory=list,
            description="Always [] for categorical DMs (no rankable / "
                        "has_p_value gates). Kept for cross-tool envelope-shape "
                        "consistency.")
        warnings: list[str] = Field(
            default_factory=list,
            description="No rankable / has_p_value gates exist for "
                        "categorical DMs, so excluded_derived_metrics stays "
                        "[]; warnings still carries a closed-vocabulary "
                        "filter value (compartment / treatment_type / "
                        "background_factors / growth_phases) not found in "
                        "the live vocabulary, or an `organism` that matches "
                        "no OrganismTaxon at all (distinct from "
                        "not_matched_organism).")
        returned: int = Field(description="Length of results list.")
        offset: int = Field(default=0, description="Pagination offset used.")
        truncated: bool = Field(
            description="True when total_matching > offset + returned.")
        results: list[GenesByCategoricalMetricResult] = Field(
            default_factory=list,
            description="One row per gene × DM. Empty when summary=True.")

    @mcp.tool(
        tags={"derived_metric", "categorical", "drill_down"},
        annotations={"readOnlyHint": True},
    )
    async def genes_by_categorical_metric(
        ctx: Context,
        # ── Selection (exactly one required, mutually exclusive) ────────
        derived_metric_ids: Annotated[list[str] | None, Field(
            description="Categorical DerivedMetric node IDs. Use when the "
                        "same `metric_type` appears across organisms / "
                        "publications and you need to pin one. Discover IDs "
                        "via `list_derived_metrics(value_kind='categorical')`."
                        " Mutually exclusive with `metric_types`. An id that "
                        "exists as a different kind (numeric / boolean) "
                        "moves to `not_matched_ids` with a `warnings` entry "
                        "naming the sibling tool.",
        )] = None,
        metric_types: Annotated[list[str] | None, Field(
            description="Categorical metric-type tags (e.g. "
                        "['predicted_subcellular_localization', "
                        "'darkness_survival_class']). Unions every DM "
                        "carrying that tag, then narrows by scoping filters. "
                        "Same tag can span organisms / publications — pin "
                        "one specific DM via `derived_metric_ids` instead. "
                        "Mutually exclusive with `derived_metric_ids`.",
        )] = None,
        # ── DM-scoping filters (intersected with selection) ─────────────
        organism: OrganismParam = None,
        locus_tags: Annotated[list[str] | None, Field(
            description="Restrict drill-down to a specific gene set (e.g. DE "
                        "hits from `differential_expression_by_gene`). Filter "
                        "on `g.locus_tag IN $locus_tags` post-MATCH. Genes "
                        "with no edge for the selected DM produce no row.",
        )] = None,
        experiment_ids: Annotated[list[str] | None, Field(
            description="Scope to DMs from one or more experiments.",
        )] = None,
        publication_dois: PublicationDoisParam = None,
        compartment: CompartmentParam = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        growth_phases: GrowthPhasesParam = None,
        # ── Edge-level filter (kind-specific) ───────────────────────────
        categories: Annotated[list[str] | None, Field(
            description="Filter on `r.value`: keep rows whose value is in "
                        "this set. Validated against the union of the "
                        "selected DMs' `allowed_categories` — unknown "
                        "values raise `ValueError` listing the allowed set. "
                        "E.g. ['Outer Membrane', 'Periplasmic'] for "
                        "`predicted_subcellular_localization`.",
        )] = None,
        # ── Result-size controls ────────────────────────────────────────
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 25,
        offset: OffsetParam = 0,
    ) -> GenesByCategoricalMetricResponse:
        """Categorical DerivedMetric edges — one row per gene × DM × edge value; cross-organism.

        Use to slice genes by a category label after `list_derived_metrics`; values `genes_by_numeric_metric`, flags `genes_by_boolean_metric`.
        Filters: derived_metric_ids XOR metric_types, organism, locus_tags, categories, plus the publication / experiment / condition filters.
        Returns: by_category, by_metric (vs full-DM, allowed_categories), by_organism, not_found_ids, not_found_metric_types, not_matched_ids, not_matched_metric_types; one row = one edge.
        docs://tools/genes_by_categorical_metric; summary=True first.
        """
        selection_size = (
            len(derived_metric_ids) if derived_metric_ids is not None
            else (len(metric_types) if metric_types is not None else 0)
        )
        await ctx.info(
            f"genes_by_categorical_metric selection_size={selection_size} "
            f"categories={categories}"
        )
        try:
            conn = _conn(ctx)
            data = api.genes_by_categorical_metric(
                derived_metric_ids=derived_metric_ids,
                metric_types=metric_types,
                organism=organism,
                locus_tags=locus_tags,
                experiment_ids=experiment_ids,
                publication_dois=publication_dois,
                compartment=compartment,
                treatment_type=treatment_type,
                background_factors=background_factors,
                growth_phases=growth_phases,
                categories=categories,
                summary=summary,
                verbose=verbose,
                limit=limit,
                offset=offset,
                conn=conn,
            )
        except ValueError as e:
            await ctx.warning(f"genes_by_categorical_metric error: {e}")
            raise ToolError(str(e)) from e
        except Exception as e:
            await ctx.error(
                f"genes_by_categorical_metric unexpected error: {e}")
            raise ToolError(f"Error in genes_by_categorical_metric: {e}")

        # Build response in NEW LOCAL VARIABLES — don't mutate `data`.
        by_organism = [GenesByNumericMetricOrganismBreakdown(**x)
                       for x in data["by_organism"]]
        by_compartment = [GenesByNumericMetricCompartmentBreakdown(**x)
                          for x in data["by_compartment"]]
        by_publication = [GenesByNumericMetricPublicationBreakdown(**x)
                          for x in data["by_publication"]]
        by_experiment = [GenesByNumericMetricExperimentBreakdown(**x)
                         for x in data["by_experiment"]]
        by_category = [GenesByCategoricalMetricCategoryFreq(**x)
                       for x in data["by_category"]]
        top_categories = [GenesByNumericMetricCategoryBreakdown(**x)
                          for x in data["top_categories"]]
        by_metric = [GenesByCategoricalMetricBreakdown(**x)
                     for x in data["by_metric"]]
        excluded_derived_metrics = [ExcludedDerivedMetric(**x)
                                    for x in data["excluded_derived_metrics"]]
        results = [GenesByCategoricalMetricResult(**r) for r in data["results"]]

        response = GenesByCategoricalMetricResponse(
            total_matching=data["total_matching"],
            total_derived_metrics=data["total_derived_metrics"],
            total_genes=data["total_genes"],
            by_organism=by_organism,
            by_compartment=by_compartment,
            by_publication=by_publication,
            by_experiment=by_experiment,
            by_category=by_category,
            top_categories=top_categories,
            by_metric=by_metric,
            genes_per_metric_max=data["genes_per_metric_max"],
            genes_per_metric_median=data["genes_per_metric_median"],
            not_found_ids=data["not_found_ids"],
            not_matched_ids=data["not_matched_ids"],
            not_found_metric_types=data["not_found_metric_types"],
            not_matched_metric_types=data["not_matched_metric_types"],
            not_matched_organism=data.get("not_matched_organism"),
            excluded_derived_metrics=excluded_derived_metrics,
            warnings=data["warnings"],
            returned=data["returned"],
            offset=data.get("offset", 0),
            truncated=data["truncated"],
            results=results,
        )
        await ctx.info(
            f"Returning {response.returned} of {response.total_matching} "
            f"gene×DM rows"
        )
        return response

    # --- list_metabolites ---

    @mcp.tool(
        tags={"metabolites", "chemistry", "discovery"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False},
    )
    async def list_metabolites(
        ctx: Context,
        search_text: Annotated[str | None, Field(
            description="Free-text search (Lucene) over metabolite name, formula "
            "and identifiers (KEGG / ChEBI / MNX / HMDB ids, InChIKey). A "
            "formula hit is a token match — for composition use `elements`. "
            "E.g. 'glucose', 'phosphate AND amino'.",
        )] = None,
        metabolite_ids: MetaboliteIdsParam = None,
        exclude_metabolite_ids: ExcludeMetaboliteIdsParam = None,
        kegg_compound_ids: Annotated[list[str] | None, Field(
            description="KEGG compound ids, bare or prefixed (e.g. ['C00031']). "
            "Matches any of the metabolite's identifiers, including "
            "secondary and retired ones, so a merged compound's old KEGG id "
            "still finds it.",
        )] = None,
        chebi_ids: Annotated[list[str] | None, Field(
            description="ChEBI ids, bare digits or 'CHEBI:' form (e.g. "
            "['4167', 'CHEBI:15422']). Matches any of the metabolite's "
            "identifiers, including secondary and retired ones.",
        )] = None,
        hmdb_ids: Annotated[list[str] | None, Field(
            description="HMDB ids (e.g. ['HMDB0000122']; short 'HMDB02878' "
            "is padded). Matches any of the metabolite's identifiers, "
            "including secondary and retired ones.",
        )] = None,
        mnxm_ids: Annotated[list[str] | None, Field(
            description="MetaNetX ids (e.g. ['MNXM1364061']). Matches any of "
            "the metabolite's identifiers, including secondary and retired "
            "ones.",
        )] = None,
        elements: Annotated[list[str] | None, Field(
            description="Element-presence filter (Hill-notation symbols, "
            "e.g. 'Fe', 'N'). AND of presence — ['N', 'P'] matches "
            "metabolites containing BOTH. A case-insensitive symbol ('n', "
            "'fe') or a full element name ('Nitrogen') for one of the 15 "
            "elements this KG's chemistry layer carries (C, H, N, O, P, S, "
            "Fe, Mg, Mn, Zn, Cu, Co, Mo, Ni, Se) is normalized silently; "
            "anything else is dropped from the filter and reported in "
            "`not_found.elements` with a warning. Use this rather than "
            "substring-matching on `formula` (Hill notation has "
            "element-clash footguns: 'Cl' contains 'C', 'Na' contains "
            "'N'). Empty/null formula metabolites never match.",
        )] = None,
        min_mass: Annotated[float | None, Field(
            description="Minimum monoisotopic mass (Da). Excludes metabolites "
            "with null `mass` (~22%). E.g. 60.0.",
        )] = None,
        max_mass: Annotated[float | None, Field(
            description="Maximum monoisotopic mass (Da). E.g. 1000.0.",
        )] = None,
        organism_names: Annotated[list[str] | None, Field(
            description="Metabolites reached by ANY of these organisms "
            "(case-insensitive `preferred_name`), by any route. With "
            "`evidence_sources`, a listed organism must reach it by one of "
            "those routes. E.g. ['Prochlorococcus MED4']. Unknown: "
            "`not_found.organism_names`.",
        )] = None,
        pathway_ids: Annotated[list[str] | None, Field(
            description="Filter by KEGG pathway membership (`KeggTerm.id`). "
            "E.g. ['kegg.pathway:ko00910'] for nitrogen metabolism. Joined via "
            "`Metabolite_in_pathway`. `not_found.pathway_ids` lists unknown IDs.",
        )] = None,
        evidence_sources: Annotated[
            list[Literal["metabolism", "transport", "metabolomics", "go_transport"]] | None,
            Field(
                description="Filter by evidence path (ANY): 'metabolism', "
                "'transport' (TCDB substrate), 'metabolomics' (measured), "
                "'go_transport'. Alone = metabolite-level ('transport' = some "
                "TCDB system lists it); with `organism_names` = that "
                "organism's route.",
            ),
        ] = None,
        structure_kind: Annotated[list[str] | None, Field(
            description="Structure kind(s) (OR): 'defined' (one molecule), "
            "'generic' (a compound class) or 'polymer'. E.g. ['defined'] "
            "drops generic substrates like 'amino acid'. Values: "
            "list_filter_values('structure_kind').",
        )] = None,
        kegg_functional_categories: Annotated[list[str] | None, Field(
            description="KEGG br08001 categories (OR). Hand-curated and "
            "partial: only ~10% of metabolites are listed, so a missing "
            "category means 'KEGG did not list it', not 'not in it' "
            "(fumarate is unclassified). Values: "
            "list_filter_values('kegg_functional_category').",
        )] = None,
        kegg_brite_classes: Annotated[list[str] | None, Field(
            description="Classes from 7 other KEGG compound BRITE trees, as "
            "'Tree: Class' (OR), e.g. 'Lipids: Fatty acyls'. Curated and "
            "partial (~20% of metabolites): unlisted = 'KEGG did not list "
            "it', not 'not in it'. Values: "
            "list_filter_values('kegg_brite_class').",
        )] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
    ) -> ListMetabolitesResponse:
        """Browse the chemistry layer — KEGG metabolism, TCDB transport substrates, GO transport targets, and compounds measured by an assay.

        Use as the compound-side entry point; genes via `genes_by_metabolite`, measurements via `assays_by_metabolite`.
        Filters: search_text, metabolite_ids (+exclude), xref IDs, elements, mass, organism_names, pathway_ids, evidence_sources, structure_kind, kegg_functional_categories, kegg_brite_classes.
        Returns: top_organisms, top pathways, by_evidence_source, by_structure_kind, by_kegg_*; one row = one metabolite.
        docs://tools/list_metabolites; summary=True first.
        """
        await ctx.info(
            f"list_metabolites search_text={search_text} "
            f"metabolite_ids={metabolite_ids} "
            f"exclude_metabolite_ids={exclude_metabolite_ids} "
            f"elements={elements} organism_names={organism_names} "
            f"pathway_ids={pathway_ids} evidence_sources={evidence_sources} "
            f"structure_kind={structure_kind} "
            f"kegg_functional_categories={kegg_functional_categories} "
            f"kegg_brite_classes={kegg_brite_classes} "
            f"summary={summary} verbose={verbose} limit={limit} offset={offset}"
        )
        try:
            conn = _conn(ctx)
            result = api.list_metabolites(
                search_text=search_text,
                metabolite_ids=metabolite_ids,
                exclude_metabolite_ids=exclude_metabolite_ids,
                kegg_compound_ids=kegg_compound_ids,
                chebi_ids=chebi_ids,
                hmdb_ids=hmdb_ids,
                mnxm_ids=mnxm_ids,
                elements=elements,
                min_mass=min_mass,
                max_mass=max_mass,
                organism_names=organism_names,
                pathway_ids=pathway_ids,
                evidence_sources=evidence_sources,
                structure_kind=structure_kind,
                kegg_functional_categories=kegg_functional_categories,
                kegg_brite_classes=kegg_brite_classes,
                summary=summary,
                verbose=verbose,
                limit=limit,
                offset=offset,
                conn=conn,
            )
            results = [MetaboliteResult(**r) for r in result["results"]]
            top_organisms = [MetTopOrganism(**b) for b in result["top_organisms"]]
            top_metabolite_pathways = [
                MetTopPathway(**b) for b in result["top_metabolite_pathways"]
            ]
            by_evidence_source = [
                MetEvidenceSourceBreakdown(**b)
                for b in result["by_evidence_source"]
            ]
            xref_coverage = MetXrefCoverage(**result["xref_coverage"])
            mass_stats = MetMassStats(**result["mass_stats"])
            measurement_coverage_data = result.get("by_measurement_coverage") or {}
            by_measurement_coverage = MetMeasurementCoverage(
                by_paper_count=[
                    MetPaperCountBucket(**b)
                    for b in measurement_coverage_data.get("by_paper_count", [])
                ],
                by_compartment=[
                    MetCompartmentBucket(**b)
                    for b in measurement_coverage_data.get("by_compartment", [])
                ],
            )
            not_found = MetNotFound(**result["not_found"])
            response = ListMetabolitesResponse(
                total_entries=result["total_entries"],
                total_matching=result["total_matching"],
                top_organisms=top_organisms,
                top_metabolite_pathways=top_metabolite_pathways,
                by_evidence_source=by_evidence_source,
                xref_coverage=xref_coverage,
                mass_stats=mass_stats,
                by_measurement_coverage=by_measurement_coverage,
                by_structure_kind=[
                    MetStructureKindBucket(**b)
                    for b in result.get("by_structure_kind", [])
                ],
                by_kegg_functional_category=[
                    MetKeggFunctionalCategoryBucket(**b)
                    for b in result.get("by_kegg_functional_category", [])
                ],
                by_kegg_brite_class=[
                    MetKeggBriteClassBucket(**b)
                    for b in result.get("by_kegg_brite_class", [])
                ],
                score_max=result.get("score_max"),
                score_median=result.get("score_median"),
                returned=result["returned"],
                offset=result.get("offset", 0),
                truncated=result["truncated"],
                not_found=not_found,
                resolved_aliases=result.get("resolved_aliases", {}),
                warnings=result.get("warnings", []),
                no_formula_excluded=result.get("no_formula_excluded"),
                results=results,
            )
            await ctx.info(
                f"Returning {response.returned} of {response.total_matching} "
                f"matching metabolites ({response.total_entries} total in KG)"
            )
            return response
        except ValueError as e:
            await ctx.warning(f"list_metabolites error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"list_metabolites unexpected error: {e}")
            raise ToolError(f"Error in list_metabolites: {e}")

    # --- genes_by_metabolite ---

    @mcp.tool(
        tags={"genes", "metabolites", "chemistry", "drill-down"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False},
    )
    async def genes_by_metabolite(
        ctx: Context,
        metabolite_ids: Annotated[MetaboliteIdsChemistryRequiredParam, Field(min_length=1)],
        organism: Annotated[OrganismRequiredParam, Field(min_length=1)],
        exclude_metabolite_ids: ExcludeMetaboliteIdsParam = None,
        ec_numbers: Annotated[list[str] | None, Field(
            description="Narrow metabolism rows to those whose Reaction carries "
            "any of these EC numbers. **Metabolism arm only — does not affect "
            "TCDB or GO transport rows**, which are returned unchanged. To restrict to "
            "metabolism rows alone, combine with `evidence_sources=['metabolism']`. "
            "E.g. ['6.3.1.2'] for glutamine synthetase.",
        )] = None,
        metabolite_pathway_ids: Annotated[list[str] | None, Field(
            description="Filter to rows where the **metabolite** is in any of "
            "these KEGG pathways (`KeggTerm.id`, e.g. ['kegg.pathway:ko00910'] "
            "for nitrogen metabolism). Anchored on `Metabolite.pathway_ids` "
            "(transport-extended), so applies uniformly to all three arms. "
            "**Not gene-anchored** — for filtering by genes' KEGG-pathway "
            "annotations, route through `genes_by_ontology(ontology=\"kegg\", "
            "term_ids=[pathway_id], organism=...)` first to obtain locus_tags. "
            "`not_found.metabolite_pathway_ids` lists IDs that don't exist as "
            "a KeggTerm.",
        )] = None,
        mass_balance: Annotated[Literal["balanced", "unbalanced"] | None, Field(
            description="Narrow metabolism rows to those whose Reaction has this "
            "mass balance status. **Metabolism arm only — does not affect "
            "TCDB or GO transport rows**. Combine with `evidence_sources=['metabolism']` to "
            "restrict to metabolism rows alone.",
        )] = None,
        gene_categories: Annotated[list[str] | None, Field(
            description="Filter on `Gene.gene_category` (exact match, applies to "
            "all three arms uniformly). Use `list_filter_values(filter_type=\"gene_category\")` "
            "to discover valid values.",
        )] = None,
        evidence_sources: Annotated[
            list[Literal["metabolism", "transport", "go_transport"]] | None,
            Field(
                description="Path selector — restricts which arms execute "
                "(metabolism, transport, go_transport). Default fires all "
                "three. `['metabolism']` skips transport rollup noise. "
                "'metabolomics' is NOT valid here (no gene anchor); see "
                "`list_metabolites`.",
            ),
        ] = None,
        include_tcdb_family_substrates: Annotated[bool, Field(
            description="TCDB arm: also walk from the gene's family / "
            "subfamily calls down to their systems' substrates (tcdb_route="
            "'family'; a recall fallback for genes with no system). Adds "
            "rows only; ignored without the transport arm.",
        )] = False,
        go_include_ancestors: Annotated[bool, Field(
            description="GO route only: also return inherited rows, where a "
            "gene's GO term reaches the target through is_a ancestors "
            "(go_term_depth > 0). Default False = directly annotated terms.",
        )] = False,
        go_namespace: Annotated[
            list[Literal["molecular_function", "biological_process"]] | None,
            Field(
                description="GO arm only: keep GO rows whose gene->GO edge is "
                "in these namespaces. TCDB / KEGG rows untouched. Filtered "
                "result is always a subset of the unfiltered one.",
            ),
        ] = None,
        go_evidence: Annotated[list[str] | None, Field(
            description="GO arm only: keep GO rows whose gene->GO edge "
            "evidence is in this list (e.g. ['curated']; "
            "family_inferred, domain_inferred). Unknown values raise. "
            "TCDB / KEGG rows untouched; result is a subset of the "
            "unfiltered one.",
        )] = None,
        include_stereo_forms: Annotated[bool, Field(
            description="Also query the generic <-> specific stereo forms of "
            "each metabolite_id (e.g. Cysteine <-> L-Cysteine; TCDB lists "
            "generic names, KEGG reactions use specific forms). Added rows "
            "carry via_stereo_form_of. Enantiomers are never added.",
        )] = False,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 10,
        offset: OffsetParam = 0,
    ) -> GenesByMetaboliteResponse:
        """Metabolite / `chebi.role:` IDs to genes in ONE organism via KEGG, TCDB, GO transport (GO rows = term definitions, not gene facts).

        Use for compound → genes; mirror metabolites_by_gene; TCDB rows = direct systems, empty ≠ no transporter (see tcdb_family_substrates_not_shown); docs://analysis/transport.
        Filters: metabolite_ids (+exclude, +stereo), evidence_sources, include_tcdb_family_substrates, go_*.
        Returns: by_metabolite, by_evidence_source(_combination), by_tcdb_route, top_genes/reactions/tcdb_families; row = gene × route × compound.
        docs://tools/genes_by_metabolite; summary=True first.
        """
        await ctx.info(
            f"genes_by_metabolite metabolite_ids={metabolite_ids} "
            f"organism={organism} ec_numbers={ec_numbers} "
            f"metabolite_pathway_ids={metabolite_pathway_ids} "
            f"mass_balance={mass_balance} gene_categories={gene_categories} "
            f"include_tcdb_family_substrates={include_tcdb_family_substrates} "
            f"evidence_sources={evidence_sources} "
            f"go_include_ancestors={go_include_ancestors} "
            f"go_namespace={go_namespace} go_evidence={go_evidence} "
            f"include_stereo_forms={include_stereo_forms} summary={summary} "
            f"verbose={verbose} limit={limit} offset={offset}"
        )
        try:
            conn = _conn(ctx)
            result = api.genes_by_metabolite(
                metabolite_ids=metabolite_ids,
                exclude_metabolite_ids=exclude_metabolite_ids,
                organism=organism,
                ec_numbers=ec_numbers,
                metabolite_pathway_ids=metabolite_pathway_ids,
                mass_balance=mass_balance,
                gene_categories=gene_categories,
                include_tcdb_family_substrates=include_tcdb_family_substrates,
                evidence_sources=evidence_sources,
                go_include_ancestors=go_include_ancestors,
                go_namespace=go_namespace,
                go_evidence=go_evidence,
                include_stereo_forms=include_stereo_forms,
                summary=summary,
                verbose=verbose,
                limit=limit,
                offset=offset,
                conn=conn,
            )
            results = [
                GeneReactionMetaboliteTriplet(**r) for r in result["results"]
            ]
            by_metabolite = [
                GbmByMetabolite(**b) for b in result["by_metabolite"]
            ]
            by_evidence_source = [
                GbmByEvidenceSource(**b) for b in result["by_evidence_source"]
            ]
            by_tcdb_route = [
                GbmByTcdbRoute(**b)
                for b in result.get("by_tcdb_route") or []
            ]
            hint = result.get("tcdb_family_substrates_not_shown")
            tcdb_family_substrates_not_shown = (
                TcdbFamilySubstratesNotShown(**hint) if hint is not None
                else None)
            tcdb_family_substrates_skipped = [
                TcdbFamilySubstrateSkipped(**b)
                for b in result.get("tcdb_family_substrates_skipped") or []
            ]
            top_reactions = [
                GbmTopReaction(**b) for b in result["top_reactions"]
            ]
            top_tcdb_families = [
                GbmTopTcdbFamily(**b) for b in result["top_tcdb_families"]
            ]
            top_gene_categories = [
                GbmTopGeneCategory(**b) for b in result["top_gene_categories"]
            ]
            top_genes = [GbmTopGene(**b) for b in result["top_genes"]]
            not_found = GbmNotFound(**result["not_found"])
            response = GenesByMetaboliteResponse(
                total_matching=result["total_matching"],
                returned=result["returned"],
                offset=result.get("offset", 0),
                truncated=result["truncated"],
                warnings=result.get("warnings", []),
                resolved_aliases=result.get("resolved_aliases", {}),
                not_found=not_found,
                not_matched=result.get("not_matched", []),
                stereo_relatives={
                    k: [StereoRelative(**r) for r in v]
                    for k, v in (result.get("stereo_relatives") or {}).items()
                },
                stereo_forms_added=result.get("stereo_forms_added") or {},
                by_metabolite=by_metabolite,
                by_evidence_source=by_evidence_source,
                by_evidence_source_combination=[
                    EvidenceSourceCombination(**b)
                    for b in result.get("by_evidence_source_combination") or []
                ],
                by_tcdb_route=by_tcdb_route,
                tcdb_family_substrates_not_shown=tcdb_family_substrates_not_shown,
                tcdb_family_substrates_skipped=tcdb_family_substrates_skipped,
                rows_by_go_term_depth=(
                    [RowsByGoTermDepth(**b)
                     for b in result["rows_by_go_term_depth"]]
                    if result.get("rows_by_go_term_depth") is not None
                    else None),
                top_reactions=top_reactions,
                top_reactions_truncated=result.get("top_reactions_truncated"),
                top_tcdb_families=top_tcdb_families,
                top_tcdb_families_truncated=result.get("top_tcdb_families_truncated"),
                top_gene_categories=top_gene_categories,
                top_genes=top_genes,
                top_genes_truncated=result.get("top_genes_truncated"),
                gene_count_total=result["gene_count_total"],
                reaction_count_total=result["reaction_count_total"],
                transporter_count_total=result["transporter_count_total"],
                metabolite_count_total=result["metabolite_count_total"],
                results=results,
            )
            await ctx.info(
                f"Returning {response.returned} of {response.total_matching} "
                f"gene×metabolite rows"
            )
            return response
        except ValueError as e:
            await ctx.warning(f"genes_by_metabolite error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"genes_by_metabolite unexpected error: {e}")
            raise ToolError(f"Error in genes_by_metabolite: {e}")

    # --- metabolites_by_gene ---

    @mcp.tool(
        tags={"genes", "metabolites", "chemistry", "drill-down"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False},
    )
    async def metabolites_by_gene(
        ctx: Context,
        locus_tags: Annotated[list[str], Field(
            description="Gene locus tags to drill into (case-sensitive). "
            "E.g. ['PMM0963', 'PMM0964', 'PMM0965'] for urease α/β/γ "
            "subunits. `not_found.locus_tags` lists tags that don't "
            "resolve to any Gene (every tag when `organism` matches "
            "nothing); "
            "`not_matched` lists tags that DO resolve but have no "
            "chemistry path (no reaction, TCDB or GO transport row).",
            min_length=1,
        )],
        organism: OrganismFromTagsSingleParam = None,
        metabolite_elements: Annotated[list[str] | None, Field(
            description="Keep rows whose metabolite contains ALL these "
            "element symbols (presence, e.g. ['N'], ['N', 'P']); "
            "formula-less metabolites never match (see "
            "no_formula_excluded). Applies to all three arms. "
            "`not_found.metabolite_elements` lists symbols that don't "
            "exist on any KG metabolite.",
        )] = None,
        metabolite_ids: MetaboliteIdsChemistryParam = None,
        exclude_metabolite_ids: ExcludeMetaboliteIdsParam = None,
        ec_numbers: Annotated[list[str] | None, Field(
            description="Narrow metabolism rows to those whose Reaction "
            "carries any of these EC numbers. **Metabolism arm only — "
            "does not affect TCDB or GO transport rows**, which are returned "
            "unchanged. To restrict to metabolism rows alone, combine "
            "with `evidence_sources=['metabolism']`. E.g. ['3.5.1.5'] "
            "for urease.",
        )] = None,
        metabolite_pathway_ids: Annotated[list[str] | None, Field(
            description="Filter to rows where the **metabolite** is in "
            "any of these KEGG pathways (`KeggTerm.id`, e.g. "
            "['kegg.pathway:ko00910'] for nitrogen metabolism). Anchored "
            "on `Metabolite.pathway_ids` (transport-extended), so "
            "applies uniformly to all three arms. **Not gene-anchored** — for "
            "filtering by genes' KEGG-pathway annotations, route through "
            "`genes_by_ontology(ontology=\"kegg\", term_ids=[pathway_id], "
            "organism=...)` first to obtain locus_tags. "
            "`not_found.metabolite_pathway_ids` lists IDs that don't "
            "exist as a KeggTerm.",
        )] = None,
        mass_balance: Annotated[
            Literal["balanced", "unbalanced"] | None, Field(
                description="Narrow metabolism rows to those whose "
                "Reaction has this mass balance status. **Metabolism arm "
                "only — does not affect TCDB or GO transport rows**. Combine with "
                "`evidence_sources=['metabolism']` to restrict to "
                "metabolism rows alone.",
            ),
        ] = None,
        gene_categories: Annotated[list[str] | None, Field(
            description="Filter on `Gene.gene_category` (exact match, "
            "applies to all three arms uniformly). Use "
            "`list_filter_values(filter_type=\"gene_category\")` for "
            "valid values. Note: somewhat redundant with `locus_tags` "
            "input; useful when locus_tags is a broad batch and you want "
            "chemistry from specific functional categories only.",
        )] = None,
        evidence_sources: Annotated[
            list[Literal["metabolism", "transport", "go_transport"]] | None,
            Field(
                description="Path selector — restricts which arms execute "
                "(metabolism, transport, go_transport). Default fires all "
                "three. `['metabolism']` skips transport rollup noise. "
                "'metabolomics' is NOT valid here (no gene anchor); see "
                "`list_metabolites`.",
            ),
        ] = None,
        include_tcdb_family_substrates: Annotated[bool, Field(
            description="TCDB arm: also walk from the gene's family / "
            "subfamily calls down to their systems' substrates (tcdb_route="
            "'family'; a recall fallback for genes with no system). Adds "
            "rows only; ignored without the transport arm.",
        )] = False,
        go_include_ancestors: Annotated[bool, Field(
            description="GO route only: also return inherited rows, where a "
            "gene's GO term reaches the target through is_a ancestors "
            "(go_term_depth > 0). Default False = directly annotated terms.",
        )] = False,
        go_namespace: Annotated[
            list[Literal["molecular_function", "biological_process"]] | None,
            Field(
                description="GO arm only: keep GO rows whose gene->GO edge is "
                "in these namespaces. TCDB / KEGG rows untouched. Filtered "
                "result is always a subset of the unfiltered one.",
            ),
        ] = None,
        go_evidence: Annotated[list[str] | None, Field(
            description="GO arm only: keep GO rows whose gene->GO edge "
            "evidence is in this list (e.g. ['curated']; "
            "family_inferred, domain_inferred). Unknown values raise. "
            "TCDB / KEGG rows untouched; result is a subset of the "
            "unfiltered one.",
        )] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 10,
        offset: OffsetParam = 0,
    ) -> MetabolitesByGeneResponse:
        """Metabolites genes reach in ONE organism via KEGG, TCDB, GO transport (GO rows = term definitions, not gene facts).

        Use for gene → compounds; mirror genes_by_metabolite; TCDB rows = direct systems, empty ≠ no transporter (see tcdb_family_substrates_not_shown); docs://analysis/transport.
        Filters: metabolite_elements, metabolite_ids (+exclude), evidence_sources, include_tcdb_family_substrates, go_*.
        Returns: by_gene, by_element, by_evidence_source(_combination), by_tcdb_route, top_metabolites; row = gene × route × compound.
        docs://tools/metabolites_by_gene; summary=True for 50+ genes.
        """
        await ctx.info(
            f"metabolites_by_gene locus_tags={locus_tags} "
            f"organism={organism} "
            f"metabolite_elements={metabolite_elements} "
            f"metabolite_ids={metabolite_ids} ec_numbers={ec_numbers} "
            f"metabolite_pathway_ids={metabolite_pathway_ids} "
            f"mass_balance={mass_balance} "
            f"gene_categories={gene_categories} "
            f"include_tcdb_family_substrates={include_tcdb_family_substrates} "
            f"evidence_sources={evidence_sources} "
            f"go_include_ancestors={go_include_ancestors} "
            f"go_namespace={go_namespace} go_evidence={go_evidence} "
            f"summary={summary} "
            f"verbose={verbose} limit={limit} offset={offset}"
        )
        try:
            conn = _conn(ctx)
            result = api.metabolites_by_gene(
                locus_tags=locus_tags,
                organism=organism,
                metabolite_elements=metabolite_elements,
                metabolite_ids=metabolite_ids,
                exclude_metabolite_ids=exclude_metabolite_ids,
                ec_numbers=ec_numbers,
                metabolite_pathway_ids=metabolite_pathway_ids,
                mass_balance=mass_balance,
                gene_categories=gene_categories,
                include_tcdb_family_substrates=include_tcdb_family_substrates,
                evidence_sources=evidence_sources,
                go_include_ancestors=go_include_ancestors,
                go_namespace=go_namespace,
                go_evidence=go_evidence,
                summary=summary,
                verbose=verbose,
                limit=limit,
                offset=offset,
                conn=conn,
            )
            results = [
                GeneReactionMetaboliteTriplet(**r) for r in result["results"]
            ]
            by_gene = [MbgByGene(**b) for b in result["by_gene"]]
            by_evidence_source = [
                MbgByEvidenceSource(**b)
                for b in result["by_evidence_source"]
            ]
            by_tcdb_route = [
                MbgByTcdbRoute(**b)
                for b in result.get("by_tcdb_route") or []
            ]
            hint = result.get("tcdb_family_substrates_not_shown")
            tcdb_family_substrates_not_shown = (
                TcdbFamilySubstratesNotShown(**hint) if hint is not None
                else None)
            tcdb_family_substrates_skipped = [
                TcdbFamilySubstrateSkipped(**b)
                for b in result.get("tcdb_family_substrates_skipped") or []
            ]
            by_element = [MbgByElement(**b) for b in result["by_element"]]
            top_metabolites = [
                MbgTopMetabolite(**b) for b in result["top_metabolites"]
            ]
            top_reactions = [
                MbgTopReaction(**b) for b in result["top_reactions"]
            ]
            top_tcdb_families = [
                MbgTopTcdbFamily(**b) for b in result["top_tcdb_families"]
            ]
            top_gene_categories = [
                MbgTopGeneCategory(**b)
                for b in result["top_gene_categories"]
            ]
            top_metabolite_pathways = [
                MbgTopPathway(**b)
                for b in result["top_metabolite_pathways"]
            ]
            not_found = MbgNotFound(**result["not_found"])
            response = MetabolitesByGeneResponse(
                total_matching=result["total_matching"],
                returned=result["returned"],
                offset=result.get("offset", 0),
                truncated=result["truncated"],
                warnings=result.get("warnings", []),
                resolved_aliases=result.get("resolved_aliases", {}),
                not_found=not_found,
                not_matched=result.get("not_matched", []),
                stereo_relatives={
                    k: [StereoRelative(**r) for r in v]
                    for k, v in (result.get("stereo_relatives") or {}).items()
                },
                by_gene=by_gene,
                by_evidence_source=by_evidence_source,
                by_evidence_source_combination=[
                    EvidenceSourceCombination(**b)
                    for b in result.get("by_evidence_source_combination") or []
                ],
                by_tcdb_route=by_tcdb_route,
                tcdb_family_substrates_not_shown=tcdb_family_substrates_not_shown,
                tcdb_family_substrates_skipped=tcdb_family_substrates_skipped,
                rows_by_go_term_depth=(
                    [RowsByGoTermDepth(**b)
                     for b in result["rows_by_go_term_depth"]]
                    if result.get("rows_by_go_term_depth") is not None
                    else None),
                by_element=by_element,
                by_element_truncated=result.get("by_element_truncated"),
                top_metabolites=top_metabolites,
                top_reactions=top_reactions,
                top_tcdb_families=top_tcdb_families,
                top_gene_categories=top_gene_categories,
                top_metabolite_pathways=top_metabolite_pathways,
                top_metabolite_pathways_truncated=result.get("top_metabolite_pathways_truncated"),
                gene_count_total=result["gene_count_total"],
                reaction_count_total=result["reaction_count_total"],
                transporter_count_total=result["transporter_count_total"],
                metabolite_count_total=result["metabolite_count_total"],
                no_formula_excluded=result.get("no_formula_excluded"),
                no_formula_excluded_metabolites=result.get(
                    "no_formula_excluded_metabolites"),
                results=results,
            )
            await ctx.info(
                f"Returning {response.returned} of "
                f"{response.total_matching} gene×metabolite rows"
            )
            return response
        except ValueError as e:
            await ctx.warning(f"metabolites_by_gene error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"metabolites_by_gene unexpected error: {e}")
            raise ToolError(f"Error in metabolites_by_gene: {e}")

    # ------------------------------------------------------------------
    # list_metabolite_assays — metabolomics-assay discovery surface
    # ------------------------------------------------------------------
    class LmaOrganismBreakdown(BaseModel):
        organism_name: str = Field(
            description="Organism (e.g. 'Prochlorococcus MIT9301')")
        count: int = Field(description="Assay count for this organism (e.g. 4)")

    class LmaValueKindBreakdown(BaseModel):
        value_kind: str = Field(description="Value kind ('numeric' or 'boolean')")
        count: int = Field(description="Assay count (e.g. 8)")

    class LmaCompartmentBreakdown(BaseModel):
        compartment: str = Field(
            description="Compartment ('whole_cell' or 'extracellular')")
        count: int = Field(description="Assay count (e.g. 7)")

    class LmaMetricTypeBreakdown(BaseModel):
        metric_type: str = Field(
            description="Metric type (e.g. 'cellular_concentration')")
        count: int = Field(description="Assay count (e.g. 5)")

    class LmaTreatmentTypeBreakdown(BaseModel):
        treatment_type: str = Field(
            description="Treatment type (e.g. 'carbon')")
        count: int = Field(
            description="Assay count for this treatment (e.g. 2)")

    class LmaBackgroundFactorBreakdown(BaseModel):
        background_factor: str = Field(
            description="Background factor (e.g. 'axenic')")
        count: int = Field(description="Assay count (e.g. 10)")

    class LmaGrowthPhaseBreakdown(BaseModel):
        growth_phase: str = Field(
            description="Growth phase (e.g. 'exponential'). Currently "
            "unpopulated — KG-side backfill pending.")
        count: int = Field(description="Assay count for this growth phase")

    class LmaDetectionStatusBreakdown(BaseModel):
        detection_status: str = Field(
            description="Detection status: 'detected', 'sporadic', "
            "'not_detected'. Numeric edges only — `not_detected` is "
            "tested-absent (real biology). See `docs://guide/conventions`.")
        count: int = Field(
            description="Edge count across matching numeric assays.")

    class LmaNotFound(BaseModel):
        """Per-batch-input unknown IDs."""
        assay_ids: list[str] = Field(
            default_factory=list,
            description="Input assay_ids not in the KG")
        metabolite_ids: list[str] = Field(
            default_factory=list,
            description="Input metabolite_ids that yielded no matching assay")
        experiment_ids: list[str] = Field(
            default_factory=list,
            description="Input experiment_ids that yielded no matching assay")
        publication_dois: list[str] = Field(
            default_factory=list,
            description="Input publication DOIs that yielded no matching assay")

    class LmaDetectionStatusCount(BaseModel):
        detection_status: str = Field(
            description="'detected', 'sporadic', or 'not_detected'")
        count: int = Field(
            description="Edge count for this status on the assay")

    class ListMetaboliteAssaysResult(SparseRow):
        assay_id: str = Field(
            description="Unique id (e.g. "
            "'metabolite_assay:msystems.01261-22:metabolites_kegg_export_9301_intracellular:cellular_concentration'). "
            "Pass to drill-downs.")
        name: str = Field(
            description="Human-readable assay name (e.g. 'MIT9301 "
            "intracellular metabolite concentration (mol/cell)')")
        metric_type: str = Field(
            description="Category tag (e.g. 'cellular_concentration', "
            "'extracellular_concentration', "
            "'presence_flag_intracellular')")
        value_kind: Literal["numeric", "boolean"] = Field(
            description="Routes drill-down: 'numeric' → "
            "metabolites_by_quantifies_assay, 'boolean' → "
            "metabolites_by_flags_assay")
        rankable: bool = Field(
            description="True if metric_bucket / metric_percentile / "
            "rank_by_metric filters apply on the numeric drill-down "
            "(rankable=False on boolean assays)")
        unit: str = Field(
            description="Measurement unit (e.g. 'mol/cell', 'fg/cell'); "
            "empty string on boolean assays")
        field_description: str = Field(
            description="Canonical provenance description for the assay "
            "(e.g. 'Intracellular metabolite concentration in fg/cell, "
            "blank-corrected, replicate-aggregated; Capovilla 2023 Table "
            "sd03.')")
        organism_name: str = Field(
            description="Full organism name (e.g. 'Prochlorococcus MIT9313')")
        experiment_id: str = Field(
            description="Parent Experiment node id")
        publication_doi: str = Field(
            description="Parent publication DOI (e.g. "
            "'10.1073/pnas.2213271120')")
        compartment: str = Field(
            description="'whole_cell' or 'extracellular'")
        omics_type: str = Field(
            description="Always 'METABOLOMICS' for assays")
        treatment_type: list[str] = Field(
            default_factory=list,
            description="Treatment type(s) (e.g. ['carbon'])")
        background_factors: list[str] = Field(
            default_factory=list,
            description="Background factor(s) (e.g. ['axenic', 'light'])")
        growth_phases: list[str] = Field(
            default_factory=list,
            description="Growth phases. Currently unpopulated — KG-side "
            "backfill pending.")
        total_metabolite_count: int = Field(
            description="Distinct metabolites measured by this assay "
            "(e.g. 92)")
        aggregation_method: str = Field(
            description="How replicates were aggregated (e.g. "
            "'mean_across_replicates')")
        preferred_id: str = Field(
            description="Xref hint (e.g. 'metabolite_assay_id')")
        value_min: float | None = Field(
            default=None,
            description="Min observed value across all measurements on "
            "this assay (e.g. 0.0)")
        value_q1: float | None = Field(
            default=None,
            description="Q1 of values (e.g. 0.0012)")
        value_median: float | None = Field(
            default=None,
            description="Median (e.g. 0.0056)")
        value_q3: float | None = Field(
            default=None,
            description="Q3 (e.g. 0.012)")
        value_max: float | None = Field(
            default=None,
            description="Max (e.g. 0.16)")
        timepoints: list[str] = Field(
            default_factory=list,
            description="Timepoint labels (e.g. ['4 days', '6 days']). "
            "Empty list when the parent experiment is not time-resolved "
            "(sentinel timepoints stripped).")
        detection_status_counts: list[LmaDetectionStatusCount] = Field(
            default_factory=list,
            description="Per-status counts over outgoing "
            "Assay_quantifies_metabolite edges. Empty list on boolean "
            "assays. Lets the LLM route to detection-status-rich assays "
            "without a drill-down round-trip.")
        score: float | None = Field(
            default=None,
            description="Lucene relevance score (only when search_text "
            "was provided)")
        # Verbose-only:
        treatment: str | None = Field(
            default=None,
            description="Treatment description (verbose only)")
        light_condition: str | None = Field(
            default=None,
            description="Light condition (verbose only, e.g. "
            "'continuous light')")
        experimental_context: str | None = Field(
            default=None,
            description="Long-form context (verbose only)")

    class ListMetaboliteAssaysResponse(BaseModel):
        total_entries: int = Field(
            description="Total MetaboliteAssay nodes in KG.")
        total_matching: int = Field(
            description="Assays matching all filters")
        metabolite_count_total: int = Field(
            description="Cumulative sum of total_metabolite_count across "
            "matching assays — same metabolite measured by N assays counts "
            "N times. For distinct count, use "
            "assays_by_metabolite(metabolite_ids=..., summary=True) or "
            "list_metabolites(metabolite_ids=...).")
        by_organism: list[LmaOrganismBreakdown] = Field(
            default_factory=list,
            description="Counts per organism, sorted desc")
        by_value_kind: list[LmaValueKindBreakdown] = Field(
            default_factory=list,
            description="Counts per value_kind. Routes drill-down: "
            "numeric → metabolites_by_quantifies_assay, boolean → "
            "metabolites_by_flags_assay.")
        by_compartment: list[LmaCompartmentBreakdown] = Field(
            default_factory=list,
            description="Counts per compartment")
        top_metric_types: list[LmaMetricTypeBreakdown] = Field(
            default_factory=list,
            description="Counts per metric_type, sorted desc. Pass to "
            "metabolites_by_quantifies_assay or "
            "metabolites_by_flags_assay (assay-id resolution required "
            "first).")
        by_treatment_type: list[LmaTreatmentTypeBreakdown] = Field(
            default_factory=list)
        by_background_factors: list[LmaBackgroundFactorBreakdown] = Field(
            default_factory=list)
        by_growth_phase: list[LmaGrowthPhaseBreakdown] = Field(
            default_factory=list,
            description="Currently unpopulated — KG-side backfill pending.")
        by_detection_status: list[LmaDetectionStatusBreakdown] = Field(
            default_factory=list,
            description="Envelope-level rollup of detection_status across "
            "all numeric edges of matching assays. Primary qualitative "
            "headline — about 64% of numeric edges are not_detected "
            "(tested-absent: assayed and not found, real biology). See "
            "`docs://guide/conventions`.")
        score_max: float | None = Field(
            default=None,
            description="Max Lucene score (only with search_text)")
        score_median: float | None = Field(
            default=None,
            description="Median Lucene score (only with search_text)")
        returned: int = Field(description="Rows in this response")
        offset: int = Field(default=0, description="Pagination offset used")
        truncated: bool = Field(
            description="True when total_matching > returned")
        not_found: LmaNotFound = Field(
            default_factory=LmaNotFound,
            description="Per-batch-input unknown IDs (4 buckets: "
            "assay_ids, metabolite_ids, experiment_ids, publication_dois).")
        resolved_aliases: dict[str, list[str]] = Field(
            default_factory=dict,
            description="Metabolite inputs resolved to a different canonical ID (bare, xref, secondary or retired ids), `{input: [canonical]}`, across `metabolite_ids` and `exclude_metabolite_ids`. Inputs already canonical are not listed.")
        warnings: list[str] = Field(
            default_factory=list,
            description="Diagnostic strings, e.g. a removed-metabolite or "
            "chemical-role id (kept in not_found, with where to look "
            "instead), a closed-vocabulary filter "
            "value (compartment / treatment_type / background_factors / "
            "growth_phases) not found in the live vocabulary, or an "
            "organism that matches no OrganismTaxon.")
        results: list[ListMetaboliteAssaysResult] = Field(default_factory=list)

    @mcp.tool(
        tags={"metabolomics", "discovery", "catalog"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False},
    )
    async def list_metabolite_assays(
        ctx: Context,
        search_text: Annotated[str | None, Field(
            description="Full-text search over MetaboliteAssay name, "
                        "field_description, treatment, "
                        "experimental_context. E.g. 'chitosan', "
                        "'cellular concentration', 'KEGG export'.",
        )] = None,
        organism: OrganismParam = None,
        metric_types: Annotated[list[str] | None, Field(
            description="Filter by metric_type tag(s). Values: this "
                        "tool's `top_metric_types` (summary=True).",
        )] = None,
        value_kind: Annotated[Literal["numeric", "boolean"] | None, Field(
            description="'numeric' → metabolites_by_quantifies_assay "
                        "drill-down; 'boolean' → "
                        "metabolites_by_flags_assay.",
        )] = None,
        compartment: CompartmentParam = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        growth_phases: GrowthPhasesParam = None,
        publication_dois: PublicationDoisParam = None,
        experiment_ids: Annotated[list[str] | None, Field(
            description="Experiment node id(s).",
        )] = None,
        assay_ids: Annotated[list[str] | None, Field(
            description="MetaboliteAssay id(s). `not_found.assay_ids` "
                        "lists unknowns.",
        )] = None,
        metabolite_ids: MetaboliteIdsParam = None,
        exclude_metabolite_ids: ExcludeMetaboliteIdsParam = None,
        rankable: Annotated[bool | None, Field(
            description="True → assays supporting rank/percentile/bucket "
                        "on metabolites_by_quantifies_assay's "
                        "rankable-gated filters.",
        )] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 20,
        offset: OffsetParam = 0,
    ) -> ListMetaboliteAssaysResponse:
        """Discover MetaboliteAssay nodes — the metabolomics measurement layer, mirroring `list_derived_metrics`.

        Use as the pre-flight that reads value_kind and rankable; drill down with `metabolites_by_quantifies_assay`, `metabolites_by_flags_assay` or `assays_by_metabolite`.
        Filters: search_text, organism, value_kind, compartment, assay_ids, metabolite_ids, rankable, plus publication / experiment / condition.
        Returns: by_organism, by_value_kind, by_compartment, by_detection_status, not_found; one row = one assay with detection_status_counts.
        docs://tools/list_metabolite_assays; summary=True first.
        """
        await ctx.info(
            f"list_metabolite_assays search_text={search_text} "
            f"organism={organism} value_kind={value_kind} "
            f"compartment={compartment} summary={summary} "
            f"verbose={verbose} limit={limit} offset={offset}"
        )
        try:
            conn = _conn(ctx)
            data = api.list_metabolite_assays(
                search_text=search_text, organism=organism,
                metric_types=metric_types, value_kind=value_kind,
                compartment=compartment, treatment_type=treatment_type,
                background_factors=background_factors,
                growth_phases=growth_phases,
                publication_dois=publication_dois,
                experiment_ids=experiment_ids,
                assay_ids=assay_ids, metabolite_ids=metabolite_ids,
                exclude_metabolite_ids=exclude_metabolite_ids,
                rankable=rankable,
                summary=summary, verbose=verbose, limit=limit,
                offset=offset,
                conn=conn,
            )
            results = [ListMetaboliteAssaysResult(
                **{**r, "detection_status_counts": [
                    LmaDetectionStatusCount(
                        detection_status=d["detection_status"],
                        count=d["count"],
                    )
                    for d in r.get("detection_status_counts", [])
                ]}
            ) for r in data["results"]]
            by_organism = [
                LmaOrganismBreakdown(**b) for b in data["by_organism"]
            ]
            by_value_kind = [
                LmaValueKindBreakdown(**b) for b in data["by_value_kind"]
            ]
            by_compartment = [
                LmaCompartmentBreakdown(**b) for b in data["by_compartment"]
            ]
            top_metric_types = [
                LmaMetricTypeBreakdown(**b) for b in data["top_metric_types"]
            ]
            by_treatment_type = [
                LmaTreatmentTypeBreakdown(**b)
                for b in data["by_treatment_type"]
            ]
            by_background_factors = [
                LmaBackgroundFactorBreakdown(**b)
                for b in data["by_background_factors"]
            ]
            by_growth_phase = [
                LmaGrowthPhaseBreakdown(**b) for b in data["by_growth_phase"]
            ]
            by_detection_status = [
                LmaDetectionStatusBreakdown(**b)
                for b in data["by_detection_status"]
            ]
            not_found = LmaNotFound(**data["not_found"])
            return ListMetaboliteAssaysResponse(
                total_entries=data["total_entries"],
                total_matching=data["total_matching"],
                metabolite_count_total=data["metabolite_count_total"],
                by_organism=by_organism, by_value_kind=by_value_kind,
                by_compartment=by_compartment,
                top_metric_types=top_metric_types,
                by_treatment_type=by_treatment_type,
                by_background_factors=by_background_factors,
                by_growth_phase=by_growth_phase,
                by_detection_status=by_detection_status,
                score_max=data.get("score_max"),
                score_median=data.get("score_median"),
                returned=data["returned"], offset=data["offset"],
                truncated=data["truncated"], not_found=not_found,
                resolved_aliases=data.get("resolved_aliases", {}),
                warnings=data.get("warnings", []),
                results=results,
            )
        except ValueError as e:
            await ctx.warning(f"list_metabolite_assays error: {e}")
            raise ToolError(str(e))
        except Exception as e:
            await ctx.error(f"list_metabolite_assays unexpected error: {e}")
            raise ToolError(f"Error in list_metabolite_assays: {e}")

    # ------------------------------------------------------------------
    # metabolites_by_quantifies_assay — numeric drill-down
    # ------------------------------------------------------------------
    class MqaByDetectionStatus(BaseModel):
        """One bucket of the by_detection_status rollup. Primary
        qualitative headline — `not_detected` rows are tested-absent."""
        detection_status: str = Field(
            description="One of 'detected', 'sporadic', 'not_detected'. "
            "'not_detected' = tested-absent (real biology).")
        count: int = Field(
            description="Row count for this status (e.g. 7 not_detected "
            "out of 64 total on the MIT9313 cellular_concentration assay).")

    class MqaByMetricBucket(BaseModel):
        """One bucket of the metric-rank distribution (rankable rows only)."""
        bucket: str = Field(
            description="One of 'top_decile', 'top_quartile', 'mid', 'low'. "
            "Computed at import time per assay.")
        count: int = Field(
            description="Row count in this bucket (e.g. 7 top_decile "
            "rows out of the rankable subset).")

    class MqaByAssay(BaseModel):
        assay_id: str = Field(
            description="Assay id (e.g. "
            "'metabolite_assay:pnas.2213271120:metabolites_intracellular_mit9313:cellular_concentration').")
        count: int = Field(
            description="Row count from this assay in the filtered slice "
            "(e.g. 64).")

    class MqaByCompartment(BaseModel):
        compartment: str = Field(
            description="Sample compartment ('whole_cell' or 'extracellular').")
        count: int = Field(description="Row count in this compartment.")

    class MqaByOrganism(BaseModel):
        organism_name: str = Field(
            description="Full organism name (e.g. 'Prochlorococcus MIT9313').")
        count: int = Field(description="Row count from this organism.")

    class MqaByMetric(BaseModel):
        """Per-assay rollup: filtered-slice min/max alongside full-assay
        precomputed range. Mirrors DM `by_metric`.
        """
        assay_id: str = Field(description="Assay id this row summarizes.")
        name: str = Field(
            default="",
            description="Human-readable assay name (e.g. 'MIT9313 "
            "intracellular metabolite concentration (mol/cell)').")
        metric_type: str = Field(
            default="",
            description="Metric tag (e.g. 'cellular_concentration').")
        count: int = Field(
            description="Filtered-slice row count for this assay.")
        filtered_value_min: float | None = Field(
            default=None,
            description="Min value across rows in the filtered slice.")
        filtered_value_max: float | None = Field(
            default=None,
            description="Max value across rows in the filtered slice.")
        assay_value_min: float | None = Field(
            default=None,
            description="Full-assay precomputed min (echoed from the "
            "assay node, e.g. 0.0).")
        assay_value_q1: float | None = Field(
            default=None,
            description="Full-assay precomputed Q1 (e.g. 0.0012).")
        assay_value_median: float | None = Field(
            default=None,
            description="Full-assay precomputed median.")
        assay_value_q3: float | None = Field(
            default=None,
            description="Full-assay precomputed Q3.")
        assay_value_max: float | None = Field(
            default=None,
            description="Full-assay precomputed max (e.g. 0.16).")
        rankable: bool = Field(
            default=False,
            description="Echoed from parent assay; True iff "
            "metric_bucket / metric_percentile / rank_by_metric carry data.")

    class MqaNotFound(BaseModel):
        """Structured per-batch-input unknown IDs (4 buckets)."""
        assay_ids: list[str] = Field(
            default_factory=list,
            description="Input assay_ids absent from the KG.")
        metabolite_ids: list[str] = Field(
            default_factory=list,
            description="Input metabolite_ids absent from the KG.")
        experiment_ids: list[str] = Field(
            default_factory=list,
            description="Input experiment_ids absent from the KG.")
        publication_dois: list[str] = Field(
            default_factory=list,
            description="Input publication DOIs absent from the KG.")

    class MqaByStereoAssignment(BaseModel):
        stereo_assignment: str = Field(
            description="'as_reported' or 'dominant_form_assumed'.")
        count: int = Field(description="Row count with this stereo assignment.")

    class MetabolitesByQuantifiesAssayResult(SparseRow):
        # Identity / chemistry
        metabolite_id: str = Field(
            description="Metabolite node id (e.g. 'kegg.compound:C00074' "
            "for PEP).")
        name: str = Field(
            description="Canonical metabolite name (e.g. "
            "'Phosphoenolpyruvate').")
        kegg_compound_id: str | None = Field(
            default=None,
            description="KEGG compound id (e.g. 'C00074'); null if no KEGG xref.")
        # Numeric value (always-available)
        value: float | None = Field(
            default=None,
            description="Raw concentration / intensity (e.g. 0.4465 for a "
            "top-decile F6P row). Null only on degenerate edges; "
            "`value=0.0` is *tested-absent*, not missing.")
        value_sd: float | None = Field(
            default=None,
            description="Standard deviation across replicates (when "
            "available).")
        n_replicates: int | None = Field(
            default=None, description="Number of replicates.")
        n_non_zero: int | None = Field(
            default=None,
            description="Number of replicates with non-zero signal. "
            "`n_non_zero=0` is tested-absent.")
        metric_type: str = Field(
            description="Parent assay's metric tag (e.g. "
            "'cellular_concentration').")
        # Rankable-gated (sparse on non-rankable rows)
        metric_bucket: str | None = Field(
            default=None,
            description="Bucket label ('top_decile' / 'top_quartile' / "
            "'mid' / 'low'). Populated only on rankable assays, and null on "
            "tested-absent (`detection_status='not_detected'`) rows even "
            "then — a stored bucket from raw-zero coincidence is not a "
            "ranking signal.")
        metric_percentile: float | None = Field(
            default=None,
            description="Percentile (0-100). Populated only on rankable "
            "assays; null on tested-absent rows (see `metric_bucket`).")
        rank_by_metric: int | None = Field(
            default=None,
            description="Rank by value (1 = highest). Populated only on "
            "rankable assays; null on tested-absent rows (see "
            "`metric_bucket`).")
        # Detection
        detection_status: str | None = Field(
            default=None,
            description="One of 'detected', 'sporadic', 'not_detected'. "
            "'not_detected' = tested-absent (real biology, kept by "
            "default). Numeric edge only.")
        stereo_assignment: str | None = Field(
            default=None,
            description="'as_reported' (the paper named this stereo form) or "
            "'dominant_form_assumed' (it named none; the KG placed the "
            "measurement on the dominant form, e.g. 'Alanine' on L-Alanine).")
        # Timepoint / phase (sentinel-coerced)
        timepoint: str | None = Field(
            default=None,
            description="Timepoint label ('4 days', '6 days'). Null on "
            "non-temporal experiments (sentinel timepoints stripped).")
        timepoint_hours: float | None = Field(
            default=None,
            description="Timepoint in hours. Null on non-temporal "
            "experiments.")
        timepoint_order: int | None = Field(
            default=None,
            description="Timepoint order index. Null on non-temporal "
            "experiments.")
        growth_phase: str | None = Field(
            default=None,
            description="Growth phase. Currently unpopulated — KG-side "
            "backfill pending.")
        condition_label: str | None = Field(
            default=None,
            description="Short condition descriptor (e.g. compartment + "
            "timepoint).")
        # Provenance
        assay_id: str = Field(
            description="Parent MetaboliteAssay id.")
        organism_name: str = Field(description="Source organism.")
        compartment: str = Field(
            description="'whole_cell' or 'extracellular'.")
        # Verbose-only
        assay_name: str | None = Field(
            default=None,
            description="Human-readable assay name. Verbose only.")
        field_description: str | None = Field(
            default=None,
            description="Canonical provenance description for the assay. "
            "Verbose only.")
        experimental_context: str | None = Field(
            default=None,
            description="Long-form context. Verbose only.")
        light_condition: str | None = Field(
            default=None,
            description="Light regime (e.g. 'continuous light'). Verbose only.")
        replicate_values: list[float] | None = Field(
            default=None,
            description="Per-replicate values. Verbose only.")

    class MetabolitesByQuantifiesAssayResponse(BaseModel):
        results: list[MetabolitesByQuantifiesAssayResult] = Field(
            default_factory=list,
            description="One row per metabolite × assay-edge. Empty when "
            "summary=True.")
        total_matching: int = Field(
            description="Row count in the filtered slice.")
        by_detection_status: list[MqaByDetectionStatus] = Field(
            default_factory=list,
            description="Counts per detection_status — primary qualitative "
            "headline. 'not_detected' rows are tested-absent (real "
            "biology, kept by default — about 64% of numeric edges).")
        by_stereo_assignment: list[MqaByStereoAssignment] = Field(
            default_factory=list,
            description="Rows per stereo_assignment over the matched set. "
            "'dominant_form_assumed' rows had no form named by the paper; "
            "filter stereo_assignment=['as_reported'] to drop them.")
        by_metric_bucket: list[MqaByMetricBucket] = Field(
            default_factory=list,
            description="Counts per rank-bucket on rankable rows.")
        by_assay: list[MqaByAssay] = Field(
            default_factory=list,
            description="Counts per assay_id. Pass these `assay_id`s to "
            "`metabolites_by_flags_assay(assay_ids=[...])` for the boolean "
            "complement.")
        by_compartment: list[MqaByCompartment] = Field(
            default_factory=list, description="Counts per compartment.")
        by_organism: list[MqaByOrganism] = Field(
            default_factory=list,
            description="Counts per organism (cross-organism by default).")
        by_metric: list[MqaByMetric] = Field(
            default_factory=list,
            description="Per-assay precomputed-vs-filtered: pairs the "
            "filtered slice min/max with the full-assay precomputed range "
            "so the LLM can read 'top-decile slice 0.012-0.16 out of full "
            "range 0-0.16' inline.")
        excluded_assays: list[str] = Field(
            default_factory=list,
            description="`assay_ids` soft-excluded under rankable-gating "
            "(non-rankable assays dropped when a rankable filter is set).")
        warnings: list[str] = Field(
            default_factory=list,
            description="Human-readable rankable-gating diagnostics, "
            "metabolite-id notes (removed compound, chemical role), a count "
            "of dominant-form-assumed rows, and a sibling-tool notice when a requested "
            "assay_id exists as value_kind='boolean' (genuinely found, "
            "excluded from `not_found.assay_ids` — use "
            "`metabolites_by_flags_assay` instead).")
        resolved_aliases: dict[str, list[str]] = Field(
            default_factory=dict,
            description="Metabolite inputs resolved to a different canonical ID (bare, xref, secondary or retired ids), `{input: [canonical]}`, across `metabolite_ids` and `exclude_metabolite_ids`. Inputs already canonical are not listed.")
        not_found: MqaNotFound = Field(
            default_factory=MqaNotFound,
            description="Per-batch-input unknown IDs (4 buckets: "
            "assay_ids, metabolite_ids, experiment_ids, publication_dois).")
        returned: int = Field(description="Length of `results`.")
        truncated: bool = Field(
            description="True when total_matching > offset + returned.")
        offset: int = Field(default=0, description="Pagination offset used.")

    @mcp.tool(
        tags={"metabolomics", "metabolites", "drill-down", "numeric"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False},
    )
    async def metabolites_by_quantifies_assay(
        ctx: Context,
        assay_ids: Annotated[list[str], Field(
            description="MetaboliteAssay IDs to drill into (full prefixed). "
                        "Discover via `list_metabolite_assays(value_kind='numeric')`. "
                        "E.g. ['metabolite_assay:pnas.2213271120:metabolites_intracellular_mit9313:cellular_concentration']. "
                        "`not_found.assay_ids` lists IDs absent from the KG.",
            min_length=1,
        )],
        organism: OrganismContainsParam = None,
        metabolite_ids: MetaboliteIdsParam = None,
        exclude_metabolite_ids: ExcludeMetaboliteIdsParam = None,
        experiment_ids: Annotated[list[str] | None, Field(
            description="Filter to assays from these experiments.",
        )] = None,
        publication_dois: PublicationDoisParam = None,
        compartment: CompartmentParam = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        growth_phases: GrowthPhasesParam = None,
        min_value: Annotated[float | None, Field(
            description="Lower bound on `value` (raw concentration / intensity). "
                        "**Caution**: `value > 0` strips tested-absent rows "
                        "(`value=0` / `detection_status='not_detected'`) — use "
                        "deliberately, never as default. See "
                        "`docs://guide/conventions`.",
        )] = None,
        max_value: Annotated[float | None, Field(
            description="Upper bound on `value`. Always applicable.",
        )] = None,
        detection_status: Annotated[list[str] | None, Field(
            description="Detection-status filter — primary qualitative "
                        "headline. Values: 'detected', 'sporadic', "
                        "'not_detected'. Excluding 'not_detected' strips "
                        "tested-absent rows; surface as caller choice, "
                        "never default. See `docs://guide/conventions`.",
        )] = None,
        timepoint: Annotated[list[str] | None, Field(
            description="Timepoint label(s) — exact match. E.g. "
                        "['4 days'], ['6 days']. Non-temporal experiments "
                        "expose no timepoint here (rows surface with "
                        "`timepoint=null`).",
        )] = None,
        metric_bucket: Annotated[list[str] | None, Field(
            description="Bucket label(s) — subset of "
                        "{'top_decile','top_quartile','mid','low'}. **Rankable-gated** "
                        "— raises if every selected assay has `rankable=false`. "
                        "Soft-excludes non-rankable assays from mixed input "
                        "(surfaced in envelope `excluded_assays`). Tested-absent "
                        "rows (`detection_status='not_detected'`) never match — "
                        "their `metric_bucket` is nulled for display regardless "
                        "of the stored value.",
        )] = None,
        min_percentile: Annotated[float | None, Field(
            description="Lower bound on `metric_percentile` (0-100). "
                        "**Rankable-gated.** Tested-absent rows "
                        "(`detection_status='not_detected'`) never match — "
                        "their `metric_percentile` is nulled for display.",
            ge=0, le=100,
        )] = None,
        max_percentile: Annotated[float | None, Field(
            description="Upper bound on `metric_percentile`. **Rankable-gated.** "
                        "Tested-absent rows (`detection_status='not_detected'`) "
                        "never match — their `metric_percentile` is nulled for "
                        "display.",
            ge=0, le=100,
        )] = None,
        max_rank: Annotated[int | None, Field(
            description="Cap on `rank_by_metric` (1 = highest). Top-N drill-down. "
                        "**Rankable-gated.** Tested-absent rows "
                        "(`detection_status='not_detected'`) never match — "
                        "their `rank_by_metric` is nulled for display.",
            ge=1,
        )] = None,
        stereo_assignment: Annotated[list[str] | None, Field(
            description="Stereo-form provenance (OR): 'as_reported' = the "
                        "paper named the form; 'dominant_form_assumed' = it "
                        "named none and the KG placed it on the dominant form "
                        "(e.g. 'Alanine' on L-Alanine). ['as_reported'] drops "
                        "assumed rows.",
        )] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
    ) -> MetabolitesByQuantifiesAssayResponse:
        """Numeric MetaboliteAssay edges — one row per metabolite × assay edge with its value; cross-organism.

        Use for values, detection status and rankable cutoffs; pre-flight `list_metabolite_assays`; flags `metabolites_by_flags_assay`, both arms `assays_by_metabolite`.
        Filters: assay_ids, organism, metabolite_ids, value, detection_status, stereo_assignment, timepoint, rankable cutoffs.
        Returns: by_detection_status, by_stereo_assignment, by_metric_bucket, by_assay, by_metric, excluded_assays; one row = one edge. Tested-absent rows kept.
        docs://tools/metabolites_by_quantifies_assay; summary=True first.
        """
        await ctx.info(
            f"metabolites_by_quantifies_assay assay_ids={len(assay_ids)} "
            f"organism={organism} summary={summary} verbose={verbose} "
            f"limit={limit} offset={offset}"
        )
        try:
            conn = _conn(ctx)
            data = api.metabolites_by_quantifies_assay(
                assay_ids=assay_ids,
                organism=organism,
                metabolite_ids=metabolite_ids,
                exclude_metabolite_ids=exclude_metabolite_ids,
                experiment_ids=experiment_ids,
                publication_dois=publication_dois,
                compartment=compartment,
                treatment_type=treatment_type,
                background_factors=background_factors,
                growth_phases=growth_phases,
                min_value=min_value,
                max_value=max_value,
                detection_status=detection_status,
                timepoint=timepoint,
                metric_bucket=metric_bucket,
                min_percentile=min_percentile,
                max_percentile=max_percentile,
                max_rank=max_rank,
                stereo_assignment=stereo_assignment,
                summary=summary,
                verbose=verbose,
                limit=limit,
                offset=offset,
                conn=conn,
            )
        except ValueError as e:
            await ctx.warning(f"metabolites_by_quantifies_assay error: {e}")
            raise ToolError(str(e)) from e
        except Exception as e:
            await ctx.error(
                f"metabolites_by_quantifies_assay unexpected error: {e}")
            raise ToolError(f"Error in metabolites_by_quantifies_assay: {e}")

        if data.get("excluded_assays"):
            await ctx.warning(
                f"{len(data['excluded_assays'])} assay(s) excluded under "
                "rankable-gating; see envelope `excluded_assays` and "
                "`warnings`."
            )

        results = [MetabolitesByQuantifiesAssayResult(**r)
                   for r in data["results"]]
        by_detection_status = [
            MqaByDetectionStatus(**b) for b in data["by_detection_status"]
        ]
        by_metric_bucket = [
            MqaByMetricBucket(**b) for b in data["by_metric_bucket"]
        ]
        by_assay = [MqaByAssay(**b) for b in data["by_assay"]]
        by_compartment = [
            MqaByCompartment(**b) for b in data["by_compartment"]
        ]
        by_organism = [MqaByOrganism(**b) for b in data["by_organism"]]
        by_metric = [MqaByMetric(**b) for b in data["by_metric"]]
        not_found = MqaNotFound(**data["not_found"])
        return MetabolitesByQuantifiesAssayResponse(
            results=results,
            total_matching=data["total_matching"],
            by_detection_status=by_detection_status,
            by_stereo_assignment=[
                MqaByStereoAssignment(**b)
                for b in data.get("by_stereo_assignment", [])
            ],
            by_metric_bucket=by_metric_bucket,
            by_assay=by_assay,
            by_compartment=by_compartment,
            by_organism=by_organism,
            by_metric=by_metric,
            excluded_assays=data["excluded_assays"],
            warnings=data["warnings"],
            resolved_aliases=data.get("resolved_aliases", {}),
            not_found=not_found,
            returned=data["returned"],
            truncated=data["truncated"],
            offset=data["offset"],
        )

    # ------------------------------------------------------------------
    # metabolites_by_flags_assay — boolean drill-down
    # ------------------------------------------------------------------
    class MfaByValue(BaseModel):
        """One bucket of the by_value rollup (true / false counts)."""
        flag_value: bool = Field(
            description="The flag's boolean value. `false` rows are "
            "tested-absent (real biology — about 69% of boolean rows).")
        count: int = Field(
            description="Row count for this flag value (e.g. 58 false / "
            "35 true on the msystems presence_flag_intracellular assay).")

    class MfaByAssay(BaseModel):
        assay_id: str = Field(
            description="Assay id (e.g. "
            "'metabolite_assay:msystems.01261-22:presence_flags_table_s2:presence_flag_intracellular').")
        count: int = Field(description="Row count from this assay.")

    class MfaByCompartment(BaseModel):
        compartment: str = Field(
            description="Sample compartment ('whole_cell' or 'extracellular').")
        count: int = Field(description="Row count in this compartment.")

    class MfaByOrganism(BaseModel):
        organism_name: str = Field(
            description="Full organism name (e.g. 'Prochlorococcus MIT9301').")
        count: int = Field(description="Row count from this organism.")

    class MfaByMetric(BaseModel):
        """Per-assay rollup for boolean drill-down. Mirrors DM `by_metric`
        shape; precomputed dm_true_count / dm_false_count are not currently
        emitted (no diagnostics builder for boolean — best-effort).
        """
        assay_id: str = Field(description="Assay id this row summarizes.")
        count: int = Field(
            description="Filtered-slice row count for this assay.")

    class MfaNotFound(BaseModel):
        """Structured per-batch-input unknown IDs (4 buckets)."""
        assay_ids: list[str] = Field(default_factory=list)
        metabolite_ids: list[str] = Field(default_factory=list)
        experiment_ids: list[str] = Field(default_factory=list)
        publication_dois: list[str] = Field(default_factory=list)

    class MfaByStereoAssignment(BaseModel):
        stereo_assignment: str = Field(
            description="'as_reported' or 'dominant_form_assumed'.")
        count: int = Field(description="Row count with this stereo assignment.")

    class MetabolitesByFlagsAssayResult(SparseRow):
        # Identity / chemistry
        metabolite_id: str = Field(
            description="Metabolite node id.")
        name: str = Field(description="Canonical metabolite name.")
        kegg_compound_id: str | None = Field(
            default=None,
            description="KEGG compound id (e.g. 'C00019'); null if no KEGG xref.")
        # Boolean value (always-available)
        flag_value: bool = Field(
            description="Boolean flag — `false` is *tested-absent* "
            "(real biology, kept by default).")
        n_positive: int | None = Field(
            default=None,
            description="Number of replicates flagged positive.")
        stereo_assignment: str | None = Field(
            default=None,
            description="'as_reported' (the paper named this stereo form) or "
            "'dominant_form_assumed' (it named none; the KG placed the "
            "measurement on the dominant form, e.g. 'Alanine' on L-Alanine).")
        n_replicates: int | None = Field(
            default=None, description="Number of replicates.")
        metric_type: str = Field(
            description="Parent assay's metric tag (e.g. "
            "'presence_flag_intracellular').")
        condition_label: str | None = Field(
            default=None,
            description="Short condition descriptor (e.g. compartment + "
            "experiment).")
        # Provenance
        assay_id: str = Field(description="Parent MetaboliteAssay id.")
        organism_name: str = Field(description="Source organism.")
        compartment: str = Field(
            description="'whole_cell' or 'extracellular'.")
        # Verbose-only
        assay_name: str | None = Field(
            default=None,
            description="Human-readable assay name. Verbose only.")
        field_description: str | None = Field(
            default=None,
            description="Canonical provenance description. Verbose only.")

    class MetabolitesByFlagsAssayResponse(BaseModel):
        results: list[MetabolitesByFlagsAssayResult] = Field(
            default_factory=list,
            description="One row per metabolite × flag-edge. Empty when "
            "summary=True.")
        total_matching: int = Field(
            description="Row count in the filtered slice.")
        by_value: list[MfaByValue] = Field(
            default_factory=list,
            description="Counts per flag value (true / false). `false` rows "
            "are tested-absent (real biology, kept by default). Boolean "
            "arm has no `by_detection_status` — `flag_value` IS the "
            "qualitative-detection signal here.")
        by_stereo_assignment: list[MfaByStereoAssignment] = Field(
            default_factory=list,
            description="Rows per stereo_assignment over the matched set. "
            "'dominant_form_assumed' rows had no form named by the paper; "
            "filter stereo_assignment=['as_reported'] to drop them.")
        by_assay: list[MfaByAssay] = Field(
            default_factory=list,
            description="Counts per assay_id.")
        by_compartment: list[MfaByCompartment] = Field(
            default_factory=list, description="Counts per compartment.")
        by_organism: list[MfaByOrganism] = Field(
            default_factory=list,
            description="Counts per organism (cross-organism by default).")
        by_metric: list[MfaByMetric] = Field(
            default_factory=list,
            description="Per-assay filtered-slice rollup.")
        excluded_assays: list[str] = Field(
            default_factory=list,
            description="Always `[]` here (no gates apply). Kept for "
            "envelope-shape consistency with the numeric drill-down.")
        warnings: list[str] = Field(
            default_factory=list,
            description="No gate diagnostics here (no gates apply); "
            "metabolite-id notes (removed compound, chemical role), a count "
            "of dominant-form-assumed rows, and a sibling-tool notice when a requested "
            "assay_id exists as value_kind='numeric' (genuinely found, "
            "excluded from `not_found.assay_ids` — use "
            "`metabolites_by_quantifies_assay` instead). Otherwise `[]`.")
        resolved_aliases: dict[str, list[str]] = Field(
            default_factory=dict,
            description="Metabolite inputs resolved to a different canonical ID (bare, xref, secondary or retired ids), `{input: [canonical]}`, across `metabolite_ids` and `exclude_metabolite_ids`. Inputs already canonical are not listed.")
        not_found: MfaNotFound = Field(
            default_factory=MfaNotFound,
            description="Per-batch-input unknown IDs (4 buckets: "
            "assay_ids, metabolite_ids, experiment_ids, publication_dois). "
            "assay_ids is a real existence check — an assay_id that "
            "exists as the other value_kind is NOT here (see `warnings`).")
        returned: int = Field(description="Length of `results`.")
        truncated: bool = Field(
            description="True when total_matching > offset + returned.")
        offset: int = Field(default=0, description="Pagination offset used.")

    @mcp.tool(
        tags={"metabolomics", "metabolites", "drill-down", "boolean"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False},
    )
    async def metabolites_by_flags_assay(
        ctx: Context,
        assay_ids: Annotated[list[str], Field(
            description="MetaboliteAssay IDs to drill into. Discover via "
                        "`list_metabolite_assays(value_kind='boolean')`. E.g. "
                        "['metabolite_assay:msystems.01261-22:presence_flags_table_s2:presence_flag_intracellular']. "
                        "`not_found.assay_ids` lists IDs absent from the KG.",
            min_length=1,
        )],
        organism: OrganismContainsParam = None,
        metabolite_ids: MetaboliteIdsParam = None,
        exclude_metabolite_ids: ExcludeMetaboliteIdsParam = None,
        experiment_ids: Annotated[list[str] | None, Field(
            description="Filter to assays from these experiments.",
        )] = None,
        publication_dois: PublicationDoisParam = None,
        compartment: CompartmentParam = None,
        treatment_type: TreatmentTypeParam = None,
        background_factors: BackgroundFactorsParam = None,
        growth_phases: GrowthPhasesParam = None,
        flag_value: Annotated[bool | None, Field(
            description="True / False / None (both). Both states are "
                        "stored: False = tested-absent, real rows (~69% of "
                        "boolean rows).",
        )] = None,
        stereo_assignment: Annotated[list[str] | None, Field(
            description="Stereo-form provenance (OR): 'as_reported' = the "
                        "paper named the form; 'dominant_form_assumed' = it "
                        "named none and the KG placed it on the dominant form "
                        "(e.g. 'Alanine' on L-Alanine). ['as_reported'] drops "
                        "assumed rows.",
        )] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
    ) -> MetabolitesByFlagsAssayResponse:
        """Boolean MetaboliteAssay edges — one row per metabolite × flag edge; cross-organism. flag_value=False rows are tested-absent (both states stored).

        Use for presence / absence calls; pre-flight `list_metabolite_assays`; values `metabolites_by_quantifies_assay`, both arms `assays_by_metabolite`.
        Filters: assay_ids, organism, metabolite_ids, flag_value, stereo_assignment, plus publication / experiment filters.
        Returns: by_value, by_stereo_assignment, by_assay, by_metric, not_found, excluded_assays (always empty); one row = one flag.
        docs://tools/metabolites_by_flags_assay; summary=True first.
        """
        await ctx.info(
            f"metabolites_by_flags_assay assay_ids={len(assay_ids)} "
            f"organism={organism} flag_value={flag_value} summary={summary} "
            f"verbose={verbose} limit={limit} offset={offset}"
        )
        try:
            conn = _conn(ctx)
            data = api.metabolites_by_flags_assay(
                assay_ids=assay_ids,
                organism=organism,
                metabolite_ids=metabolite_ids,
                exclude_metabolite_ids=exclude_metabolite_ids,
                experiment_ids=experiment_ids,
                publication_dois=publication_dois,
                compartment=compartment,
                treatment_type=treatment_type,
                background_factors=background_factors,
                growth_phases=growth_phases,
                flag_value=flag_value,
                stereo_assignment=stereo_assignment,
                summary=summary,
                verbose=verbose,
                limit=limit,
                offset=offset,
                conn=conn,
            )
        except ValueError as e:
            await ctx.warning(f"metabolites_by_flags_assay error: {e}")
            raise ToolError(str(e)) from e
        except Exception as e:
            await ctx.error(
                f"metabolites_by_flags_assay unexpected error: {e}")
            raise ToolError(f"Error in metabolites_by_flags_assay: {e}")

        results = [MetabolitesByFlagsAssayResult(**r)
                   for r in data["results"]]
        by_value = [MfaByValue(**b) for b in data["by_value"]]
        by_assay = [MfaByAssay(**b) for b in data["by_assay"]]
        by_compartment = [
            MfaByCompartment(**b) for b in data["by_compartment"]
        ]
        by_organism = [MfaByOrganism(**b) for b in data["by_organism"]]
        by_metric = [MfaByMetric(**b) for b in data["by_metric"]]
        not_found = MfaNotFound(**data["not_found"])
        return MetabolitesByFlagsAssayResponse(
            results=results,
            total_matching=data["total_matching"],
            by_value=by_value,
            by_stereo_assignment=[
                MfaByStereoAssignment(**b)
                for b in data.get("by_stereo_assignment", [])
            ],
            by_assay=by_assay,
            by_compartment=by_compartment,
            by_organism=by_organism,
            by_metric=by_metric,
            excluded_assays=data["excluded_assays"],
            warnings=data["warnings"],
            resolved_aliases=data.get("resolved_aliases", {}),
            not_found=not_found,
            returned=data["returned"],
            truncated=data["truncated"],
            offset=data["offset"],
        )

    # ------------------------------------------------------------------
    # assays_by_metabolite — polymorphic reverse-lookup
    # ------------------------------------------------------------------
    class AbmByEvidenceKind(BaseModel):
        evidence_kind: Literal["quantifies", "flags"] = Field(
            description="'quantifies' = numeric arm; 'flags' = boolean arm.")
        count: int = Field(
            description="Row count for this arm (e.g. 18 quantifies + 2 "
            "flags = 20 total for PEP).")

    class AbmByDetectionStatus(BaseModel):
        """Numeric-row subset only — empty when `evidence_kind='flags'`."""
        detection_status: str = Field(
            description="'detected', 'sporadic', or 'not_detected'.")
        count: int = Field(description="Row count for this status.")

    class AbmByFlagValue(BaseModel):
        """Boolean-row subset only — empty when `evidence_kind='quantifies'`."""
        flag_value: bool = Field(description="The flag's boolean value.")
        count: int = Field(description="Row count for this flag value.")

    class AbmByOrganism(BaseModel):
        organism_name: str = Field(description="Full organism name.")
        count: int = Field(description="Row count from this organism.")

    class AbmByCompartment(BaseModel):
        compartment: str = Field(
            description="Sample compartment ('whole_cell' or 'extracellular').")
        count: int = Field(description="Row count in this compartment.")

    class AbmByStereoAssignment(BaseModel):
        stereo_assignment: str = Field(
            description="'as_reported' or 'dominant_form_assumed'.")
        count: int = Field(description="Row count with this stereo assignment.")

    class AbmByAssay(BaseModel):
        assay_id: str = Field(description="Assay id.")
        count: int = Field(description="Row count from this assay.")

    # Deliberately NOT a SparseRow (backlog 2b.9 audit): the api layer pads
    # cross-arm fields with explicit None so every row carries identical keys
    # (numeric + boolean arms merged). Keep BaseModel so the wire keeps them.
    class AssaysByMetaboliteResult(BaseModel):
        # Identity (always)
        metabolite_id: str = Field(
            description="Metabolite node id (e.g. 'kegg.compound:C00074').")
        metabolite_name: str = Field(
            description="Canonical metabolite name (e.g. 'Phosphoenolpyruvate').")
        assay_id: str = Field(description="Parent MetaboliteAssay id.")
        assay_name: str = Field(
            description="Human-readable assay name.")
        evidence_kind: Literal["quantifies", "flags"] = Field(
            description="Discriminator: 'quantifies' = numeric arm, "
            "'flags' = boolean arm.")
        n_replicates: int | None = Field(
            default=None, description="Number of replicates.")
        metric_type: str = Field(
            description="Parent assay's metric tag.")
        condition_label: str | None = Field(
            default=None,
            description="Short condition descriptor.")
        organism_name: str = Field(description="Source organism.")
        compartment: str = Field(
            description="'whole_cell' or 'extracellular'.")
        experiment_id: str | None = Field(
            default=None, description="Parent experiment id.")
        publication_doi: str | None = Field(
            default=None, description="Parent publication DOI.")
        stereo_assignment: str | None = Field(
            default=None,
            description="'as_reported' (the paper named this stereo form) or "
            "'dominant_form_assumed' (it named none; the KG placed the "
            "measurement on the dominant form, e.g. 'Alanine' on "
            "L-Alanine). Both arms.")
        # Numeric-only (sparse on flags rows)
        value: float | None = Field(
            default=None,
            description="Raw concentration / intensity. Numeric arm only.")
        value_sd: float | None = Field(
            default=None,
            description="Standard deviation across replicates. Numeric arm only.")
        metric_bucket: str | None = Field(
            default=None,
            description="Bucket label. Numeric, rankable subset only; null "
            "on tested-absent (`detection_status='not_detected'`) rows even "
            "then — a stored bucket from raw-zero coincidence is not a "
            "ranking signal.")
        metric_percentile: float | None = Field(
            default=None,
            description="Percentile (0-100). Numeric, rankable subset only; "
            "null on tested-absent rows (see `metric_bucket`).")
        rank_by_metric: int | None = Field(
            default=None,
            description="Rank by value (1=highest). Numeric, rankable "
            "subset only; null on tested-absent rows (see `metric_bucket`).")
        detection_status: str | None = Field(
            default=None,
            description="'detected'/'sporadic'/'not_detected'. Numeric arm only.")
        timepoint: str | None = Field(
            default=None,
            description="Timepoint label. Numeric arm only.")
        timepoint_hours: float | None = Field(
            default=None,
            description="Timepoint in hours. Numeric arm only.")
        timepoint_order: int | None = Field(
            default=None,
            description="Timepoint order index. Numeric arm only.")
        growth_phase: str | None = Field(
            default=None,
            description="Growth phase. Numeric arm only — currently "
            "unpopulated (KG-side backfill pending).")
        # Boolean-only (sparse on quantifies rows)
        flag_value: bool | None = Field(
            default=None,
            description="Boolean flag. Boolean arm only. `false` is "
            "tested-absent (real biology, kept by default).")
        n_positive: int | None = Field(
            default=None,
            description="Number of replicates flagged positive. Boolean arm only.")
        # Verbose-only
        assay_field_description: str | None = Field(
            default=None,
            description="Canonical provenance description. Verbose only.")
        replicate_values: list[float] | None = Field(
            default=None,
            description="Per-replicate values. Verbose only.")
        experimental_context: str | None = Field(
            default=None,
            description="Long-form context. Verbose only.")

    class AssaysByMetaboliteResponse(BaseModel):
        results: list[AssaysByMetaboliteResult] = Field(
            default_factory=list,
            description="Polymorphic rows: one row per metabolite × assay-edge "
            "across both arms. Cross-arm fields are explicit `None` "
            "(union-shape padding). Empty when summary=True.")
        total_matching: int = Field(
            description="Row count merged across arms (one row per "
            "metabolite × assay-edge). Use `metabolites_matched` for "
            "distinct-metabolite count.")
        by_evidence_kind: list[AbmByEvidenceKind] = Field(
            default_factory=list,
            description="Counts per arm (quantifies / flags).")
        by_organism: list[AbmByOrganism] = Field(
            default_factory=list,
            description="Counts per organism.")
        by_compartment: list[AbmByCompartment] = Field(
            default_factory=list, description="Counts per compartment.")
        by_assay: list[AbmByAssay] = Field(
            default_factory=list, description="Counts per assay_id.")
        by_detection_status: list[AbmByDetectionStatus] = Field(
            default_factory=list,
            description="Numeric-row subset rollup; empty when "
            "`evidence_kind='flags'`.")
        by_flag_value: list[AbmByFlagValue] = Field(
            default_factory=list,
            description="Boolean-row subset rollup; empty when "
            "`evidence_kind='quantifies'`.")
        by_stereo_assignment: list[AbmByStereoAssignment] = Field(
            default_factory=list,
            description="Rows per stereo_assignment over the matched set. "
            "'dominant_form_assumed' rows had no form named by the paper; "
            "filter stereo_assignment=['as_reported'] to drop them.")
        metabolites_with_evidence: list[str] = Field(
            default_factory=list,
            description="Input `metabolite_ids` with at least one row in "
            "the filtered slice (parallel to `gene_derived_metrics`'s "
            "`genes_with_metrics`). Computed from the full filtered match "
            "set, not from the (paginated, possibly empty) `results` page — "
            "populated the same way whether or not `summary=True`.")
        metabolites_without_evidence: list[str] = Field(
            default_factory=list,
            description="Input `metabolite_ids` with no row in the filtered "
            "slice (includes both `not_found` and `not_matched` IDs).")
        metabolites_matched: int = Field(
            description="Distinct-metabolite count — use this for unique "
            "tallies (NOT `total_matching`, which is row-count).")
        not_found: list[str] = Field(
            default_factory=list,
            description="Flat `list[str]` — single-batch reverse-lookup. "
            "Input metabolite IDs absent from the KG.")
        not_matched: list[str] = Field(
            default_factory=list,
            description="Flat `list[str]` — IDs in KG with no edge after "
            "filters (unmeasured for this scope). Distinct from `not_found`. "
            "Computed from the full filtered match set (see "
            "`metabolites_with_evidence`) — correct even with "
            "`summary=True` or a batch larger than `limit`.")
        resolved_aliases: dict[str, list[str]] = Field(
            default_factory=dict,
            description="Metabolite inputs resolved to a different canonical ID (bare, xref, secondary or retired ids), `{input: [canonical]}`, across `metabolite_ids` and `exclude_metabolite_ids`. Inputs already canonical are not listed.")
        warnings: list[str] = Field(
            default_factory=list,
            description="Diagnostic strings, e.g. a removed compound (names "
            "the id now holding its measurements), a chemical role rather "
            "than a metabolite, or a count of dominant-form-assumed rows.")
        returned: int = Field(description="Length of `results`.")
        truncated: bool = Field(
            description="True when total_matching > offset + returned.")
        offset: int = Field(default=0, description="Pagination offset used.")

    @mcp.tool(
        tags={"metabolomics", "metabolites", "batch", "reverse-lookup"},
        annotations={"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False},
    )
    async def assays_by_metabolite(
        ctx: Context,
        metabolite_ids: Annotated[MetaboliteIdsRequiredParam, Field(min_length=1)],
        organism: OrganismContainsParam = None,
        evidence_kind: Annotated[Literal["quantifies", "flags"] | None, Field(
            description="Filter by edge type. `'quantifies'` = numeric arm "
                        "only (rows carry value, detection_status, timepoint*). "
                        "`'flags'` = boolean arm only (rows carry flag_value, "
                        "n_positive). Default `None` = both arms merged "
                        "(polymorphic rows; cross-arm fields explicit `None`).",
        )] = None,
        exclude_metabolite_ids: ExcludeMetaboliteIdsParam = None,
        metric_types: Annotated[list[str] | None, Field(
            description="Filter by metric_type tag(s) on the parent assay, "
                        "e.g. ['cellular_concentration']. Values: "
                        "`list_metabolite_assays(summary=True)` → "
                        "`top_metric_types`.",
        )] = None,
        compartment: CompartmentParam = None,
        stereo_assignment: Annotated[list[str] | None, Field(
            description="Stereo-form provenance (OR): 'as_reported' = the "
                        "paper named the form; 'dominant_form_assumed' = it "
                        "named none and the KG placed it on the dominant form "
                        "(e.g. 'Alanine' on L-Alanine). ['as_reported'] drops "
                        "assumed rows.",
        )] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: LimitParam = 5,
        offset: OffsetParam = 0,
    ) -> AssaysByMetaboliteResponse:
        """Metabolite IDs to every measurement edge, numeric and boolean arms merged into one polymorphic row set; cross-organism.

        Use for the metabolite-anchored reverse view; drill back to one arm with `metabolites_by_quantifies_assay` / `metabolites_by_flags_assay`.
        Filters: metabolite_ids (+exclude), organism, evidence_kind, metric_types, compartment, stereo_assignment.
        Returns: by_evidence_kind, by_detection_status, by_flag_value, by_stereo_assignment, by_assay, metabolites_matched (distinct), not_found; one row = one edge.
        docs://tools/assays_by_metabolite; summary=True first for 50+ IDs.
        """
        await ctx.info(
            f"assays_by_metabolite metabolite_ids={len(metabolite_ids)} "
            f"organism={organism} evidence_kind={evidence_kind} "
            f"summary={summary} verbose={verbose} limit={limit} offset={offset}"
        )
        try:
            conn = _conn(ctx)
            data = api.assays_by_metabolite(
                metabolite_ids=metabolite_ids,
                organism=organism,
                evidence_kind=evidence_kind,
                exclude_metabolite_ids=exclude_metabolite_ids,
                metric_types=metric_types,
                compartment=compartment,
                stereo_assignment=stereo_assignment,
                summary=summary,
                verbose=verbose,
                limit=limit,
                offset=offset,
                conn=conn,
            )
        except ValueError as e:
            await ctx.warning(f"assays_by_metabolite error: {e}")
            raise ToolError(str(e)) from e
        except Exception as e:
            await ctx.error(f"assays_by_metabolite unexpected error: {e}")
            raise ToolError(f"Error in assays_by_metabolite: {e}")

        results = [AssaysByMetaboliteResult(**r) for r in data["results"]]
        by_evidence_kind = [
            AbmByEvidenceKind(**b) for b in data["by_evidence_kind"]
        ]
        by_organism = [AbmByOrganism(**b) for b in data["by_organism"]]
        by_compartment = [
            AbmByCompartment(**b) for b in data["by_compartment"]
        ]
        by_assay = [AbmByAssay(**b) for b in data["by_assay"]]
        by_detection_status = [
            AbmByDetectionStatus(**b) for b in data["by_detection_status"]
        ]
        by_flag_value = [
            AbmByFlagValue(**b) for b in data["by_flag_value"]
        ]
        return AssaysByMetaboliteResponse(
            results=results,
            total_matching=data["total_matching"],
            by_evidence_kind=by_evidence_kind,
            by_organism=by_organism,
            by_compartment=by_compartment,
            by_assay=by_assay,
            by_detection_status=by_detection_status,
            by_flag_value=by_flag_value,
            by_stereo_assignment=[
                AbmByStereoAssignment(**b)
                for b in data.get("by_stereo_assignment", [])
            ],
            metabolites_with_evidence=data["metabolites_with_evidence"],
            metabolites_without_evidence=data["metabolites_without_evidence"],
            metabolites_matched=data["metabolites_matched"],
            not_found=data["not_found"],
            not_matched=data["not_matched"],
            resolved_aliases=data.get("resolved_aliases", {}),
            warnings=data.get("warnings", []),
            returned=data["returned"],
            truncated=data["truncated"],
            offset=data["offset"],
        )

    # -------------------------------------------------------------------
    # gene_aa_sequence
    # -------------------------------------------------------------------
    class SequenceLengthStats(BaseModel):
        count: int = Field(description="Genes with a sequence in the matched set (full match, not just the page). E.g. 2.")
        min: int | None = Field(default=None, description="Shortest amino-acid length in the matched set; None when count=0. E.g. 178.")
        q1: float | None = Field(default=None, description="25th-percentile amino-acid length; None when count=0. E.g. 178.0.")
        median: float | None = Field(default=None, description="Median amino-acid length; None when count=0. E.g. 332.5.")
        q3: float | None = Field(default=None, description="75th-percentile amino-acid length; None when count=0. E.g. 487.0.")
        max: int | None = Field(default=None, description="Longest amino-acid length in the matched set; None when count=0. E.g. 487.")
        mean: float | None = Field(default=None, description="Mean amino-acid length across the matched set; None when count=0. E.g. 332.5.")

    class OrganismCount(BaseModel):
        organism_name: str = Field(description="Organism the matched genes belong to. E.g. 'Alteromonas macleodii HOT1A3'.")
        count: int = Field(description="Number of matched genes from this organism. E.g. 2.")

    class GeneAaSequenceResult(SparseRow):
        locus_tag: str = Field(description="Gene locus tag (globally unique). E.g. 'ACZ81_08860'.")
        organism_name: str = Field(description="Organism the gene belongs to. E.g. 'Alteromonas macleodii HOT1A3'.")
        gene_name: str | None = Field(default=None, description="Short gene name, often null. E.g. 'dnaN'.")
        product: str | None = Field(default=None, description="Protein product description. E.g. 'DNA polymerase III subunit beta'.")
        protein_id: str | None = Field(default=None, description="Protein accession used in the FASTA header. E.g. 'WP_011469022.1'.")
        sequence_length: int = Field(description="Amino-acid length of the sequence. E.g. 487.")
        sequence: str | None = Field(default=None, description="Amino-acid sequence string. Null when fasta=true (carried by the envelope `fasta` blob instead). E.g. 'MKFTI...'.")

    class GeneAaSequenceResponse(BaseModel):
        total_matching: int = Field(description="Input locus_tags resolving to a gene with a sequence. E.g. 2.")
        returned: int = Field(description="Rows in this response (0 when summary=true). E.g. 2.")
        truncated: bool = Field(description="True when more matched rows exist beyond this page (offset + returned < total_matching).")
        by_organism: list["OrganismCount"] = Field(default_factory=list, description="Matched-gene count per organism, sorted desc. E.g. [{'organism_name': 'Alteromonas macleodii HOT1A3', 'count': 2}].")
        sequence_length_stats: "SequenceLengthStats" = Field(description="Amino-acid-length distribution over ALL matched genes (page-independent — stable across limit/offset).")
        not_found: list[str] = Field(default_factory=list, description="Input locus_tags absent from the KG. Distinct from not_matched (those exist but lack a sequence). E.g. ['NOTAREAL'].")
        not_matched: list[str] = Field(default_factory=list, description="Locus_tags whose gene exists but has a null sequence (expression-only, no genome match). Distinct from not_found. E.g. ['SYNW1755'].")
        warnings: list[str] = Field(default_factory=list, description="Advisory diagnostics — e.g. a not_found locus_tag differs only by case from a real one (locus_tags are never case-normalised).")
        fasta: str = Field(default="", description="Multi-FASTA blob covering the returned page (non-empty only when fasta=true; '' otherwise). Header: '>{locus_tag} {organism_name}|{protein_id}|{product}'.")
        results: list["GeneAaSequenceResult"] = Field(default_factory=list, description="One row per matched gene, sorted by organism_name then locus_tag. Empty when summary=true.")

    @mcp.tool(tags={"gene", "sequence"}, annotations={"readOnlyHint": True})
    async def gene_aa_sequence(
        ctx: Context,
        locus_tags: Annotated[list[str], Field(
            description="Gene locus tags. Cross-organism OK (globally unique). E.g. ['ACZ81_08860', 'PMM0001'].")],
        fasta: Annotated[bool, Field(
            description="If true, omit per-row `sequence` and return one multi-FASTA blob in the envelope instead (no duplication).")] = False,
        summary: SummaryParam = False,
        limit: LimitOptionalParam = None,
        offset: OffsetParam = 0,
    ) -> GeneAaSequenceResponse:
        """Amino-acid sequences for a gene batch, export-shaped for BLAST / HMMER / alignment; the KG stores no nucleotide sequence.

        Use as the terminal export step; for annotations use `gene_details`, for genomic context `gene_neighbors`.
        Filters: locus_tags, fasta.
        Returns: by_organism, sequence_length_stats, the fasta blob when fasta=True, not_found, not_matched (gene exists, sequence null); one row = (locus_tag, sequence, protein_id).
        docs://tools/gene_aa_sequence; summary=True first.
        """
        resolved_limit = limit if limit is not None else _resolve_batch_limit(locus_tags)
        await ctx.info(
            f"gene_aa_sequence locus_tags={len(locus_tags)} fasta={fasta} "
            f"summary={summary} limit={resolved_limit} offset={offset}"
        )
        try:
            conn = _conn(ctx)
            data = api.gene_aa_sequence(
                locus_tags,
                fasta=fasta,
                summary=summary,
                limit=resolved_limit,
                offset=offset,
                conn=conn,
            )
        except ValueError as e:
            await ctx.warning(f"gene_aa_sequence error: {e}")
            raise ToolError(str(e)) from e
        except Exception as e:
            await ctx.error(f"gene_aa_sequence unexpected error: {e}")
            raise ToolError(f"Error in gene_aa_sequence: {e}")

        by_organism = [OrganismCount(**b) for b in data["by_organism"]]
        sequence_length_stats = SequenceLengthStats(**data["sequence_length_stats"])
        results = [GeneAaSequenceResult(**r) for r in data["results"]]
        return GeneAaSequenceResponse(
            total_matching=data["total_matching"],
            returned=data["returned"],
            truncated=data["truncated"],
            by_organism=by_organism,
            sequence_length_stats=sequence_length_stats,
            not_found=data["not_found"],
            not_matched=data["not_matched"],
            warnings=data.get("warnings", []),
            fasta=data["fasta"],
            results=results,
        )

    # -------------------------------------------------------------------
    # gene_neighbors
    # -------------------------------------------------------------------
    class GeneNeighborsResult(SparseRow):
        anchor_locus_tag: str = Field(description="Anchor gene the neighbor is reported relative to. E.g. 'ACZ81_08860'.")
        neighbor_locus_tag: str = Field(description="Adjacent gene on the same contig. E.g. 'ACZ81_08850'.")
        rank_offset: int = Field(description="Signed positional offset by start order; negative = upstream, positive = downstream; anchor itself excluded. E.g. -1.")
        bp_gap: int = Field(description="Unsigned intergenic distance (bp) between anchor and neighbor; 0 if their intervals overlap. E.g. 10.")
        strand: str | None = Field(default=None, description="Neighbor strand, '+' or '-' (genes with coordinates carry a strand; rarely null). E.g. '+'.")
        same_strand: bool | None = Field(default=None, description="True if neighbor and anchor share a strand, False if opposite; None when either strand is null. E.g. True.")
        product: str | None = Field(default=None, description="Neighbor protein product. E.g. 'hypothetical protein'.")
        gene_name: str | None = Field(default=None, description="Neighbor short gene name, often null. E.g. 'dnaA'.")
        gene_category: str | None = Field(default=None, description="Neighbor functional category. E.g. 'unknown'.")

    class AnchorBlock(BaseModel):
        locus_tag: str = Field(description="Anchor gene locus tag. E.g. 'ACZ81_08860'.")
        organism_name: str = Field(description="Organism the anchor belongs to (scopes the neighbor window). E.g. 'Alteromonas macleodii HOT1A3'.")
        contig: str = Field(description="Contig the anchor sits on; neighbors are on this same contig. E.g. 'contig1'.")
        start: int = Field(description="Anchor genomic start coordinate. E.g. 1000.")
        end: int = Field(description="Anchor genomic end coordinate. E.g. 1500.")
        strand: str | None = Field(default=None, description="Anchor strand, '+' or '-'; rarely null (would make same_strand unappliable → see warnings). E.g. '+'.")
        product: str | None = Field(default=None, description="Anchor protein product. E.g. 'DNA polymerase III subunit beta'.")
        neighbors_returned: int = Field(description="Neighbor rows kept for this anchor after filters, before the response-level `limit` (so the per-anchor count can exceed rows shown). E.g. 2.")
        dropped_null_strand: int = Field(description="Neighbors dropped because their strand was null while same_strand was set. E.g. 0.")

    class GeneNeighborsResponse(BaseModel):
        total_matching: int = Field(description="Neighbor rows after max_bp_distance + same_strand filters (pre-limit). E.g. 2.")
        returned: int = Field(description="Rows in this response (0 when summary=true). E.g. 2.")
        truncated: bool = Field(description="True when total_matching > returned (more neighbor rows than this page).")
        anchors: list["AnchorBlock"] = Field(default_factory=list, description="One block per anchor that has coordinates, with anchor metadata and per-anchor neighbor counts.")
        by_organism: list["OrganismCount"] = Field(default_factory=list, description="Neighbor-row count per organism, sorted desc. E.g. [{'organism_name': 'Alteromonas macleodii HOT1A3', 'count': 2}].")
        not_found: list[str] = Field(default_factory=list, description="Anchor locus_tags absent from the KG. Distinct from not_matched (those exist but lack coordinates). E.g. ['NOTAREAL'].")
        not_matched: list[str] = Field(default_factory=list, description="Anchors that exist but lack genomic coordinates (null start/contig) → no neighborhood. Distinct from not_found. E.g. ['SYNW1755'].")
        warnings: list[str] = Field(default_factory=list, description="Advisory notes, e.g. same_strand requested but an anchor's own strand is null → its neighbors returned unfiltered; or a not_found locus_tag differs only by case from a real one (locus_tags are never case-normalised).")
        results: list["GeneNeighborsResult"] = Field(default_factory=list, description="One row per anchor × neighbor, sorted by anchor_locus_tag then rank_offset. Empty when summary=true.")

    @mcp.tool(tags={"gene", "genome"}, annotations={"readOnlyHint": True})
    async def gene_neighbors(
        ctx: Context,
        locus_tags: Annotated[list[str], Field(
            description="Anchor gene locus tags. Cross-organism OK. E.g. ['ACZ81_08860'].")],
        window: Annotated[int, Field(
            description="Number of genes upstream AND downstream on the same contig (±N by start order). Max 100; len(locus_tags) × 2 × window must stay ≤ 100,000 rows (batch larger anchor sets).", ge=1, le=100)] = 5,
        max_bp_distance: Annotated[int | None, Field(
            description="Optional cap: drop neighbors whose intergenic gap to the anchor exceeds this many bp.")] = None,
        same_strand: Annotated[bool | None, Field(
            description="None=all neighbors; True=co-oriented only; False=opposite-strand only. Null-strand neighbors dropped when set.")] = None,
        summary: SummaryParam = False,
        limit: LimitOptionalParam = None,
    ) -> GeneNeighborsResponse:
        """Genes flanking each anchor on the same contig and organism, with strand and intergenic gap — positional adjacency only, never co-expression.

        Use for operon or synteny reasoning; for co-regulation use `differential_expression_by_gene`, for the anchor's own annotations `gene_overview`.
        Filters: locus_tags, window, max_bp_distance, same_strand.
        Returns: anchors, by_organism, not_found, not_matched (anchor lacks coordinates); one row = one neighbor with rank_offset, bp_gap, same_strand.
        docs://tools/gene_neighbors; summary=True first.
        """
        resolved_limit = limit if limit is not None else _resolve_batch_limit(
            locus_tags, k=2 * window + 1,
        )
        await ctx.info(
            f"gene_neighbors locus_tags={len(locus_tags)} window={window} "
            f"max_bp_distance={max_bp_distance} same_strand={same_strand} "
            f"summary={summary} limit={resolved_limit}"
        )
        try:
            conn = _conn(ctx)
            data = api.gene_neighbors(
                locus_tags,
                window=window,
                max_bp_distance=max_bp_distance,
                same_strand=same_strand,
                summary=summary,
                limit=resolved_limit,
                conn=conn,
            )
        except ValueError as e:
            await ctx.warning(f"gene_neighbors error: {e}")
            raise ToolError(str(e)) from e
        except Exception as e:
            await ctx.error(f"gene_neighbors unexpected error: {e}")
            raise ToolError(f"Error in gene_neighbors: {e}")

        anchors = [AnchorBlock(**a) for a in data["anchors"]]
        by_organism = [OrganismCount(**b) for b in data["by_organism"]]
        results = [GeneNeighborsResult(**r) for r in data["results"]]
        return GeneNeighborsResponse(
            total_matching=data["total_matching"],
            returned=data["returned"],
            truncated=data["truncated"],
            anchors=anchors,
            by_organism=by_organism,
            not_found=data["not_found"],
            not_matched=data["not_matched"],
            warnings=data["warnings"],
            results=results,
        )

    # -----------------------------------------------------------------
    # discussed_by_publication — literature 'discusses' forward lookup
    # -----------------------------------------------------------------

    # Deliberately NOT a SparseRow (backlog 2b.9 audit): rows are a
    # gene / kegg_pathway union padded with explicit None (`organism` on
    # pathway rows, `evidence` when not verbose) — documented as null on the wire.
    class DiscussedByPublicationResult(BaseModel):
        doi: str = Field(description="Publication DOI that discusses this entity (e.g. '10.1038/ismej.2016.70').")
        entity_kind: Literal["gene", "kegg_pathway"] = Field(description="Discussed entity type: 'gene' or 'kegg_pathway'.")
        entity_id: str = Field(description="Verbatim node id — bare gene locus_tag (e.g. 'PMT1030') or prefixed KEGG pathway id (e.g. 'kegg.pathway:ko00710').")
        entity_name: str = Field(description="Readable entity name — gene gene_name (falls back to product) or KEGG pathway name.")
        organism: str | None = Field(default=None, description="Organism of the gene (e.g. 'Prochlorococcus MED4'); explicit None on kegg_pathway rows (union padding).")
        prominence: Literal["central", "peripheral"] = Field(description="How prominently the paper discusses the entity: 'central' (a focus) or 'peripheral' (a passing mention).")
        evidence: str | None = Field(default=None, description="Extraction quote supporting the mention (verbose-only; None compact).")

    class DiscussedByEntityKindBreakdown(BaseModel):
        entity_kind: str = Field(description="Entity type ('gene' or 'kegg_pathway').")
        count: int = Field(description="Filtered rows of this entity kind.")

    class DiscussedByProminenceBreakdown(BaseModel):
        prominence: str = Field(description="Prominence ('central' or 'peripheral').")
        count: int = Field(description="Filtered rows at this prominence.")

    class DiscussedTopKeggPathway(BaseModel):
        id: str = Field(description="KEGG pathway id, prefixed verbatim (e.g. 'kegg.pathway:ko00710').")
        name: str = Field(description="KEGG pathway name (e.g. 'Carbon fixation').")
        n: int = Field(description="Mention count across the input DOIs (filtered).")

    class DiscussedTopPublication(BaseModel):
        doi: str = Field(description="Input publication DOI.")
        title: str | None = Field(default=None, description="Publication title.")
        n: int = Field(description="Discussed-edge count (gene + pathway) for this DOI — surfaces the densest narrative index in a batch.")

    class DiscussedByPublicationResponse(BaseModel):
        total_entries: int = Field(description="All discusses edges from matched DOIs, BEFORE entity_kind / prominence filters.")
        total_matching: int = Field(description="Rows after entity_kind / prominence filters (full filtered count, not the offset slice).")
        returned: int = Field(description="Detail rows in this response (0 when summary=true).")
        offset: int = Field(default=0, description="Offset into the filtered result set (pagination).")
        truncated: bool = Field(description="True if total_matching > returned.")
        by_entity_kind: list[DiscussedByEntityKindBreakdown] = Field(default_factory=list, description="Row counts per entity kind over the filtered set.")
        by_prominence: list[DiscussedByProminenceBreakdown] = Field(default_factory=list, description="Row counts per prominence over the filtered set.")
        top_kegg_pathways: list[DiscussedTopKeggPathway] = Field(default_factory=list, description="Discussed KEGG pathways across the input DOIs, ranked by mention count. Feed an id into genes_by_ontology(ontology='kegg').")
        top_publications: list[DiscussedTopPublication] = Field(default_factory=list, description="Input DOIs ranked by their discussed-edge count — surfaces the densest narrative index in a batch.")
        not_found: list[str] = Field(default_factory=list, description="Input DOIs absent from the KG.")
        not_matched: list[str] = Field(default_factory=list, description="Input DOIs present but with no discusses edge after filters.")
        warnings: list[str] = Field(default_factory=list, description="Always [] (bad DOIs land in not_found / not_matched) — the field exists for envelope-shape parity with the other tools.")
        results: list[DiscussedByPublicationResult] = Field(default_factory=list, description="One row per discussed entity (gene or KEGG pathway).")

    @mcp.tool(tags={"publications", "literature"}, annotations={"readOnlyHint": True})
    async def discussed_by_publication(
        ctx: Context,
        publication_dois: PublicationDoisRequiredParam,
        entity_kind: Annotated[Literal["gene", "kegg_pathway"] | None, Field(
            description="Restrict to one arm: 'gene' or 'kegg_pathway'. None = both.")] = None,
        prominence: Annotated[Literal["central", "peripheral"] | None, Field(
            description="Filter edges by prominence: 'central' or 'peripheral'.")] = None,
        summary: SummaryParam = False,
        verbose: VerboseParam = False,
        limit: Annotated[LimitParam, Field(ge=0)] = 50,
        offset: OffsetParam = 0,
    ) -> DiscussedByPublicationResponse:
        """Literature index: publication DOIs to the genes and KEGG pathways each paper names in prose, with a prominence label — recall-biased, never DE-table data.

        Use for what a paper names; its DE results come from `list_experiments` then `differential_expression_by_gene`. Pathways return verbatim — chain `genes_by_ontology(ontology='kegg')` for genes.
        Filters: publication_dois, entity_kind, prominence.
        Returns: by_entity_kind, by_prominence, top_kegg_pathways, not_found, not_matched; one row = (doi, entity_kind, entity_id, prominence).
        docs://tools/discussed_by_publication; summary=True first.
        """
        await ctx.info(
            f"discussed_by_publication publication_dois={len(publication_dois)} "
            f"entity_kind={entity_kind} prominence={prominence} "
            f"summary={summary} verbose={verbose} offset={offset}"
        )
        try:
            conn = _conn(ctx)
            data = api.discussed_by_publication(
                publication_dois,
                entity_kind=entity_kind,
                prominence=prominence,
                summary=summary,
                verbose=verbose,
                limit=limit,
                offset=offset,
                conn=conn,
            )
        except ValueError as e:
            await ctx.warning(f"discussed_by_publication error: {e}")
            raise ToolError(str(e)) from e
        except Exception as e:
            await ctx.error(f"discussed_by_publication unexpected error: {e}")
            raise ToolError(f"Error in discussed_by_publication: {e}")

        results = [DiscussedByPublicationResult(**r) for r in data["results"]]
        by_entity_kind = [DiscussedByEntityKindBreakdown(**b) for b in data.get("by_entity_kind", [])]
        by_prominence = [DiscussedByProminenceBreakdown(**b) for b in data.get("by_prominence", [])]
        top_kegg_pathways = [DiscussedTopKeggPathway(**p) for p in data.get("top_kegg_pathways", [])]
        top_publications = [DiscussedTopPublication(**p) for p in data.get("top_publications", [])]
        return DiscussedByPublicationResponse(
            total_entries=data["total_entries"],
            total_matching=data["total_matching"],
            returned=data["returned"],
            offset=data.get("offset", 0),
            truncated=data["truncated"],
            by_entity_kind=by_entity_kind,
            by_prominence=by_prominence,
            top_kegg_pathways=top_kegg_pathways,
            top_publications=top_publications,
            not_found=data.get("not_found", []),
            not_matched=data.get("not_matched", []),
            warnings=data.get("warnings", []),
            results=results,
        )
