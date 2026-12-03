"""Pathway-enrichment primitives for multiomics_explorer.

Public API:
- EnrichmentInputs: Pydantic model holding gene_sets + backgrounds + metadata + validation buckets.
- de_enrichment_inputs: build EnrichmentInputs from DE results.
- fisher_ora: run Fisher-exact ORA over TERM2GENE for one or more gene sets.
- signed_enrichment_score: collapse up/down cluster pairs into a single signed row per pathway.

See docs://analysis/enrichment for methodology.
"""
from __future__ import annotations

import math as _math
import statistics
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

import pandas as pd
import scipy.stats as _stats
import statsmodels.stats.multitest as _multitest

from multiomics_explorer.kg.queries_lib import ontology_edge_row_columns
from multiomics_explorer.api.envelope import cap_breakdowns


class EnrichmentInputs(BaseModel):
    """Inputs bundle for fisher_ora. Produced by de_enrichment_inputs /
    cluster_enrichment_inputs, or built directly.

    Gene-list-agnostic callers construct this directly; the DE helper is
    convenience. See docs://analysis/enrichment for end-to-end examples.
    """

    organism_name: str = Field(
        description="Single organism for all clusters (single-organism enforced).",
    )
    gene_sets: dict[str, list[str]] = Field(
        description=(
            "Cluster name -> foreground locus_tags (e.g. significant DE genes "
            "for that experiment/timepoint/direction)."
        ),
    )
    background: dict[str, list[str]] = Field(
        description=(
            "Cluster name -> universe locus_tags. Per-cluster because "
            "table_scope backgrounds vary between experiments."
        ),
    )
    cluster_metadata: dict[str, dict] = Field(
        description=(
            "Cluster name -> metadata dict (experiment_id, timepoint, "
            "direction, omics_type, table_scope, treatment_type, "
            "background_factors, is_time_course, etc.)."
        ),
    )
    not_found: list[str] = Field(
        default_factory=list,
        description="experiment_ids absent from the KG.",
    )
    not_matched: list[str] = Field(
        default_factory=list,
        description=(
            "experiment_ids that exist but belong to a different organism."
        ),
    )
    not_found_experiments: list[str] = Field(
        default_factory=list,
        description=(
            "experiment_ids absent from the KG, from differential_expression_by_gene's "
            "own experiment-level diagnostics (distinct from `not_found`, which mirrors "
            "that tool's gene-level bucket and is always empty here since no "
            "locus_tags are passed). pathway_enrichment raises when every "
            "requested experiment_id lands here."
        ),
    )
    warnings: list[str] = Field(
        default_factory=list,
        description=(
            "Diagnostic strings, threaded into the envelope by "
            "generate_summary(). de_enrichment_inputs leaves it []; "
            "the ontology enrichment wrappers append the background='annotated' "
            "term_ids-without-level note; the DE wrappers append a note naming "
            "experiments whose table_scope is missing or unknown under "
            "background='auto', and gene_set_enrichment one naming gene sets "
            "with no gene in the organism. cluster_enrichment_inputs populates it "
            "with, e.g., an analysis that exists but yields zero "
            "cluster->gene rows for the requested organism — a normal "
            "empty result, not the `not_found` raise (llm-review 2b.3 "
            "Task 5 carried-over item)."
        ),
    )
    no_expression: list[str] = Field(
        default_factory=list,
        description=(
            "experiment_ids matching the organism but with no DE rows "
            "(reuses differential_expression_by_gene's bucket name)."
        ),
    )
    clusters_skipped: list[dict] = Field(
        default_factory=list,
        description=(
            "Clusters filtered out by size constraints. Each entry: "
            "{cluster_id, cluster_name, member_count, reason}."
        ),
    )
    analysis_metadata: dict = Field(
        default_factory=dict,
        description="Analysis-level metadata (analysis_id, name, cluster_type, etc.).",
    )
    gene_stats: dict[str, dict[str, DEStats]] = Field(
        default_factory=dict,
        description=(
            "cluster -> locus_tag -> DEStats. Populated by de_enrichment_inputs "
            "for every measured gene (not just foreground/significant). Empty for "
            "cluster_enrichment_inputs. Consumed by GeneRef construction in "
            "EnrichmentResult accessors."
        ),
    )


class DEStats(BaseModel):
    """Differential-expression statistics for one gene in one experiment × timepoint."""

    log2fc: float = Field(
        description="log2 fold change from DE analysis."
    )
    padj: float | None = Field(
        description=(
            "BH-adjusted p-value from the source DE table. None when the "
            "source reports no p-value (e.g. tables that mark significance "
            "with asterisks)."
        ),
    )
    rank: int | None = Field(
        default=None,
        description=(
            "Rank by |log2FC| within the experiment × timepoint. 1 = strongest. "
            "None when the source DE tool didn't emit a rank."
        ),
    )
    direction: Literal["up", "down", "none"] = Field(
        description="'up', 'down', or 'none' (not significant)."
    )
    significant: bool = Field(
        description="Whether the gene meets the experiment's significance threshold."
    )


class GeneRef(BaseModel):
    """A gene referenced in an enrichment result — locus_tag plus optional name/product/DE stats.

    Hashable. Hash includes all fields; for cross-cluster overlap by gene
    identity, project to `g.locus_tag` first
    (e.g. `{g.locus_tag for g in result.overlap_genes(c, t)}`).
    """

    model_config = ConfigDict(frozen=True)

    locus_tag: str = Field(
        description="Primary gene identifier, e.g. 'PMM0712'."
    )
    gene_name: str | None = Field(
        default=None,
        description=(
            "Short gene name (e.g. 'pstS') from term2gene's gene_name column. "
            "None when term2gene lacks the column or the cell is null."
        ),
    )
    product: str | None = Field(
        default=None,
        description=(
            "Gene product description (e.g. 'phosphate ABC transporter'). "
            "None when term2gene lacks the column or the cell is null."
        ),
    )
    log2fc: float | None = Field(
        default=None, description="log2 fold change; None outside the DE path."
    )
    padj: float | None = Field(
        default=None,
        description=(
            "BH-adjusted p-value; None outside the DE path or when the source "
            "reports no p-value (e.g. asterisk-marked tables)."
        ),
    )
    rank: int | None = Field(
        default=None,
        description="Rank by |log2FC| within experiment × timepoint; None outside the DE path.",
    )
    direction: Literal["up", "down", "none"] | None = Field(
        default=None, description="DE direction; None outside the DE path."
    )
    significant: bool | None = Field(
        default=None, description="DE significance flag; None outside the DE path."
    )


class EnrichmentExplanation(BaseModel):
    """Single (cluster, term_id) pair explained: Fisher numbers, ranking, gene lists, narrative."""

    cluster: str = Field(description="Cluster identifier from EnrichmentInputs.gene_sets.")
    term_id: str = Field(description="Ontology term identifier (e.g. 'GO:0006810').")
    term_name: str = Field(description="Human-readable term name (e.g. 'transport').")
    cluster_kind: Literal["pathway", "cluster", "gene_set"] = Field(
        description=(
            "Which enrichment path produced this result — dispatches the narrative "
            "wording. 'pathway' = DE-driven, ontology terms; 'gene_set' = "
            "DE-driven, caller-supplied gene sets; 'cluster' = "
            "clustering-analysis-driven."
        ),
    )
    cluster_metadata: dict = Field(
        description=(
            "Cluster-specific context. For pathway and gene-set kinds: "
            "experiment_id, timepoint, direction, omics_type, table_scope, "
            "treatment_type, background_factors, background_mode. "
            "For cluster kind: analysis_id, analysis_name, cluster_type, treatment, "
            "experimental_context, background_mode."
        ),
    )
    p_adjust_across: Literal["terms", "tables", "clusters", "foregrounds"] = Field(
        default="terms",
        description=(
            "The Benjamini-Hochberg family behind p_adjust. 'terms' = all "
            "terms tested against this cluster; 'tables' / 'clusters' / "
            "'foregrounds' = this term's tests across every DE table x time "
            "point x direction / cluster / foreground of the call."
        ),
    )

    count: int = Field(description="k — genes in foreground ∩ background ∩ term.")
    n_foreground: int = Field(description="n — genes in foreground ∩ background.")
    bg_count: int = Field(description="M — genes in background ∩ term.")
    n_background: int = Field(description="N — total genes in background.")
    gene_ratio: str = Field(description="Pretty 'k/n' string (e.g. '12/87').")
    bg_ratio: str = Field(description="Pretty 'M/N' string (e.g. '210/2340').")
    fold_enrichment: float = Field(description="(k/n) / (M/N) — observed over expected.")
    rich_factor: float = Field(
        description="k / M — fraction of the term's background that landed in foreground."
    )
    pvalue: float = Field(description="Fisher's exact test one-sided p-value (greater).")
    p_adjust: float = Field(
        description=(
            "BH-adjusted p-value over the family named by p_adjust_across "
            "(the terms of this cluster, or this term across the call's "
            "tables / clusters)."
        ),
    )

    rank_in_cluster: int = Field(
        description=(
            "Rank of this term among all terms tested in this cluster, by p_adjust "
            "ascending. 1 = most significant."
        ),
    )
    n_terms_in_cluster: int = Field(
        description="Total terms tested in this cluster (denominator for rank_in_cluster)."
    )

    overlap_genes: list[GeneRef] = Field(
        description=(
            "The k locus_tags (foreground ∩ background ∩ term) as GeneRef objects, "
            "sorted: named genes first (by rank if present, else gene_name), then "
            "unnamed (by rank if present, else locus_tag)."
        ),
    )
    background_genes: list[GeneRef] = Field(
        description=(
            "The M locus_tags (background ∩ term) as GeneRef objects, same sort. "
            "DE fields populated for any locus_tag present in inputs.gene_stats."
        ),
    )
    overlap_preview_n: int = Field(
        default=10,
        description="Max number of overlap genes to inline in the _repr_markdown_ narrative.",
    )

    def _repr_markdown_(self) -> str:
        def _fmt_gene(g: "GeneRef") -> str:
            if g.gene_name:
                return f"{g.gene_name} ({g.locus_tag})"
            return g.locus_tag

        md = self.cluster_metadata or {}
        if self.cluster_kind in ("pathway", "gene_set"):
            parts = []
            if md.get("experiment_id"):
                parts.append(f"experiment {md['experiment_id']}")
            if md.get("direction"):
                parts.append(f"{md['direction']}-regulated")
            if md.get("timepoint"):
                parts.append(f"at {md['timepoint']}")
            context = f" ({', '.join(parts)})" if parts else ""
        else:
            parts = []
            if md.get("analysis_id") or md.get("analysis_name"):
                parts.append(
                    f"analysis {md.get('analysis_name') or md.get('analysis_id')}"
                )
            if md.get("cluster_type"):
                parts.append(f"cluster_type={md['cluster_type']}")
            context = f" ({', '.join(parts)})" if parts else ""

        preview = self.overlap_genes[: self.overlap_preview_n]
        remainder = max(0, len(self.overlap_genes) - self.overlap_preview_n)
        overlap_str = ", ".join(_fmt_gene(g) for g in preview)
        if remainder:
            overlap_str += f", ... (+{remainder} more)"

        family = _P_ADJUST_FAMILY_TEXT.get(
            self.p_adjust_across, _P_ADJUST_FAMILY_TEXT["terms"])
        return (
            f"**{self.term_id}** ({self.term_name}) is enriched in `{self.cluster}`{context}. "
            f"{self.count} of {self.n_foreground} foreground genes hit this term; "
            f"{self.bg_count} of {self.n_background} background genes carry it "
            f"(fold {self.fold_enrichment:.2f}, p.adjust {self.p_adjust:.2e} "
            f"{family}, "
            f"rank {self.rank_in_cluster} of {self.n_terms_in_cluster}). "
            f"Overlap: {overlap_str}."
        )


_P_ADJUST_FAMILY_TEXT = {
    "terms": "(BH across the terms tested here)",
    "tables": "(BH across this term's tests over every table, time point "
              "and direction of the call)",
    "clusters": "(BH across this term's tests over every cluster of the call)",
    "foregrounds": "(BH across this term's tests over every foreground of "
                   "the call)",
}


_REQUIRED_TERM2GENE_COLS = ("term_id", "term_name", "locus_tag")


# term2gene columns that describe one member gene; never passed to result rows.
_GENE_ROW_COLUMNS = frozenset({"gene_name", "product", "gene_category"})


def fisher_ora(
    inputs: "EnrichmentInputs",
    term2gene: pd.DataFrame,
    *,
    min_gene_set_size: int = 5,
    max_gene_set_size: int | None = 500,
    p_adjust_across: str = "terms",
) -> "EnrichmentResult":
    """Run Fisher-exact ORA and return an EnrichmentResult.

    See docs://analysis/enrichment for methodology. Users can construct an
    EnrichmentInputs directly (passing gene_sets, background, organism_name,
    optional gene_stats) — no KG required. Gene name/product for accessors
    comes from term2gene rows.

    Parameters
    ----------
    inputs : EnrichmentInputs
        Gene sets + per-cluster backgrounds + cluster metadata + optional
        gene_stats (DE-specific).
    term2gene : pandas.DataFrame
        Required columns: term_id, term_name, locus_tag.
        Optional: gene_name, product (used by GeneRef accessors).
        Other term-level columns pass through to result rows; gene columns
        (gene_name, product, gene_category) and edge columns do not.
    min_gene_set_size : int, default 5
        Per-cluster M filter: drop (cluster, term) pairs where the pathway
        has fewer than this many members in the cluster's background.
    max_gene_set_size : int or None, default 500
        Per-cluster M filter: drop pairs where M exceeds this. ``None``
        disables the upper bound.
    p_adjust_across : {'terms', 'foregrounds'}, default 'terms'
        The Benjamini-Hochberg family. ``'terms'``: all terms tested
        against one foreground (cluster). ``'foregrounds'``: one term's
        tests across every foreground of the call, over the (foreground,
        term) pairs that passed the size filter — so adding foregrounds
        changes ``p_adjust``. Rows are sorted after the correction.

    Returns
    -------
    EnrichmentResult
        Holds the Fisher DataFrame plus inputs and term2gene for accessor use.
        ``result.params`` holds ``p_adjust_across`` and
        ``multitest_method='fdr_bh'``.

    Raises
    ------
    ValueError
        If ``term2gene`` is missing any of the required columns.
    ValueError
        If ``max_gene_set_size`` is set and less than ``min_gene_set_size``.
    ValueError
        If ``p_adjust_across`` is not ``'terms'`` or ``'foregrounds'``.

    Examples
    --------
    >>> from multiomics_explorer import fisher_ora, EnrichmentInputs
    >>> from multiomics_explorer.api import genes_by_ontology
    >>> from multiomics_explorer.analysis.frames import to_dataframe
    >>> term2gene = to_dataframe(genes_by_ontology(
    ...     ontology="cyanorak_role", organism="MED4", level=1,
    ... ))
    >>> inputs = EnrichmentInputs(
    ...     organism_name="MED4",
    ...     gene_sets={"treatment_up": ["PMM0123", "PMM0456"]},
    ...     background={"treatment_up": ["PMM0001", "PMM0002"]},
    ...     cluster_metadata={"treatment_up": {}},
    ... )
    >>> result = fisher_ora(inputs, term2gene)  # doctest: +SKIP

    See Also
    --------
    de_enrichment_inputs : Build EnrichmentInputs from DE results.
    signed_enrichment_score : Collapse up/down cluster pairs into a signed score.
    multiomics_explorer.api.genes_by_ontology : Canonical TERM2GENE source.
    """
    missing = [c for c in _REQUIRED_TERM2GENE_COLS if c not in term2gene.columns]
    if missing:
        raise ValueError(
            f"term2gene is missing required column(s): {missing}. "
            f"Required: {list(_REQUIRED_TERM2GENE_COLS)}."
        )
    if max_gene_set_size is not None and max_gene_set_size < min_gene_set_size:
        raise ValueError(
            f"max_gene_set_size ({max_gene_set_size}) must be >= "
            f"min_gene_set_size ({min_gene_set_size})."
        )
    if p_adjust_across not in _P_ADJUST_ACROSS_VALUES:
        raise ValueError(
            f"p_adjust_across must be one of {list(_P_ADJUST_ACROSS_VALUES)}; "
            f"got {p_adjust_across!r}."
        )
    df = _fisher_ora_impl(
        gene_sets=inputs.gene_sets,
        background=inputs.background,
        term2gene=term2gene,
        min_gene_set_size=min_gene_set_size,
        max_gene_set_size=max_gene_set_size,
        p_adjust_across=p_adjust_across,
    )
    return EnrichmentResult(
        kind="pathway",
        organism_name=inputs.organism_name,
        ontology=None,
        level=None,
        results=df,
        inputs=inputs,
        term2gene=term2gene,
        params={"p_adjust_across": p_adjust_across,
                "multitest_method": "fdr_bh"},
    )


_P_ADJUST_ACROSS_VALUES = ("terms", "foregrounds")


def _fisher_ora_impl(
    gene_sets, background, term2gene, min_gene_set_size, max_gene_set_size,
    p_adjust_across="terms",
):
    # Build fast lookups: term_id -> frozenset(members), and name/passthrough maps.
    term_members: dict[str, frozenset] = (
        term2gene.groupby("term_id")["locus_tag"].apply(frozenset).to_dict()
    )
    term_name_map: dict[str, str] = dict(
        term2gene.drop_duplicates("term_id").set_index("term_id")["term_name"]
    )
    # Passthrough carries TERM-level context onto the result row, taken from
    # the term's first gene. Gene columns (gene_name, product, gene_category)
    # and edge columns (the trust axes, `call_class`, the per-ontology native
    # detail) are facts about that one gene, not about the term — passing
    # them through would label the whole term with its first member's name
    # or `evidence: curated`. Genes are read via overlap_genes().
    passthrough_cols = [
        c for c in term2gene.columns
        if c not in {"term_id", "term_name", "locus_tag"}
        and c not in _GENE_ROW_COLUMNS
        and c not in ontology_edge_row_columns()
    ]
    passthrough_by_term: dict[str, dict] = {}
    if passthrough_cols:
        first_rows = term2gene.drop_duplicates("term_id").set_index("term_id")
        for tid in first_rows.index:
            passthrough_by_term[tid] = {
                c: first_rows.at[tid, c] for c in passthrough_cols
            }

    rows: list[dict] = []

    for cluster, gene_list in gene_sets.items():
        gene_set = set(gene_list)
        bg = set(background[cluster])
        N = len(bg)
        n = len(gene_set & bg)
        if n == 0 or N == 0:
            continue
        for term_id, members in term_members.items():
            pathway_in_bg = members & bg
            M = len(pathway_in_bg)
            if M < min_gene_set_size:
                continue
            if max_gene_set_size is not None and M > max_gene_set_size:
                continue
            k = len(pathway_in_bg & gene_set)
            a, b, c, d = k, n - k, M - k, N - n - (M - k)
            p = _stats.fisher_exact(
                [[a, b], [c, d]], alternative="greater"
            ).pvalue
            row = {
                "cluster": cluster,
                "term_id": term_id,
                "term_name": term_name_map.get(term_id, ""),
                "gene_ratio": f"{k}/{n}",
                "gene_ratio_numeric": k / n if n else 0.0,
                "bg_ratio": f"{M}/{N}",
                "bg_ratio_numeric": M / N if N else 0.0,
                "rich_factor": k / M if M else 0.0,
                "fold_enrichment": (
                    (k / n) / (M / N)
                    if n and M and N
                    else 0.0
                ),
                "pvalue": p,
                "count": k,
                "bg_count": M,
            }
            row.update(passthrough_by_term.get(term_id, {}))
            rows.append(row)

    # BH family: 'terms' = per foreground (cluster); 'foregrounds' = per
    # term across foregrounds. Only pairs that passed the size filter count.
    family_key = "cluster" if p_adjust_across == "terms" else "term_id"
    families: dict[str, list[dict]] = {}
    for r in rows:
        families.setdefault(r[family_key], []).append(r)
    for fam_rows in families.values():
        padj = _multitest.multipletests(
            [r["pvalue"] for r in fam_rows], method="fdr_bh")[1]
        for r, pa in zip(fam_rows, padj):
            r["p_adjust"] = float(pa)

    if not rows:
        columns = [
            "cluster", "term_id", "term_name",
            "gene_ratio", "gene_ratio_numeric",
            "bg_ratio", "bg_ratio_numeric",
            "rich_factor", "fold_enrichment",
            "pvalue", "p_adjust", "count", "bg_count",
        ] + passthrough_cols
        return pd.DataFrame(columns=columns)
    df = pd.DataFrame(rows)
    return df.sort_values(
        by=["p_adjust", "cluster", "term_id"],
        ascending=[True, True, True],
    ).reset_index(drop=True)


def signed_enrichment_score(
    df: pd.DataFrame,
    direction_col: str = "direction",
    padj_col: str = "p_adjust",
) -> pd.DataFrame:
    """Collapse up/down cluster pairs into one signed row per (stem, term).

    Sign from the direction with the smaller ``p_adjust``; score =
    ``sign * -log10(min_padj)``. Standalone so callers re-derive under
    new cutoffs. Expects a ``direction`` column (or a caller-supplied
    equivalent) plus a cluster-name convention ``{stem}|{direction}``.

    Parameters
    ----------
    df : pandas.DataFrame
        Long-format rows from ``fisher_ora`` with at minimum ``cluster``,
        ``term_id``, the direction column, and the p_adjust column.
    direction_col : str, default 'direction'
        Column to read the direction from. ``"up"`` -> +, ``"down"`` -> -.
    padj_col : str, default 'p_adjust'
        Column to read the BH-adjusted p-value from.

    Returns
    -------
    pandas.DataFrame
        One row per ``(cluster_stem, term_id)``. Columns: ``cluster_stem``,
        ``term_id``, ``direction`` (the dominant one), ``p_adjust`` (the
        smaller of the pair), ``signed_score``. Other columns from the
        winning row are preserved.

    Examples
    --------
    >>> from multiomics_explorer import signed_enrichment_score
    >>> out = signed_enrichment_score(df_from_fisher_ora)  # doctest: +SKIP

    See Also
    --------
    fisher_ora : Produces the input DataFrame.
    """
    needed = {"cluster", "term_id", direction_col, padj_col}
    missing = needed - set(df.columns)
    if missing:
        raise ValueError(
            f"signed_enrichment_score: missing required columns: {sorted(missing)}"
        )
    work = df.copy()
    # Stem = cluster with trailing |direction stripped. Fall back to cluster
    # itself if the suffix isn't present.
    work["cluster_stem"] = work["cluster"].astype(str).where(
        ~work["cluster"].astype(str).str.endswith(("|up", "|down")),
        work["cluster"].astype(str).str.rsplit("|", n=1).str[0],
    )
    winners = (
        work.sort_values(padj_col, ascending=True)
        .drop_duplicates(subset=["cluster_stem", "term_id"], keep="first")
        .copy()
    )
    sign = winners[direction_col].map({"up": 1, "down": -1}).fillna(1)
    winners["signed_score"] = sign * winners[padj_col].apply(
        lambda p: -_math.log10(p) if p > 0 else float("inf")
    )
    return winners.reset_index(drop=True)

_METADATA_FIELDS = (
    "experiment_id", "experiment_name",
    "timepoint", "timepoint_hours", "timepoint_order",
    "direction",
    "omics_type", "table_scope",
    "treatment_type", "background_factors", "growth_phase",
    "is_time_course",
)


def _normalize_timepoint(tp: Any) -> str:
    if tp is None:
        return "NA"
    if isinstance(tp, float) and _math.isnan(tp):
        return "NA"
    return str(tp)


def _call_de(**kwargs):
    """Thin indirection so tests can monkeypatch the DE call.

    Imported inside the function to avoid circular imports at module load.
    """
    from multiomics_explorer.api.functions import (
        differential_expression_by_gene as _de,
    )
    return _de(**kwargs)


def _call_list_experiments(**kwargs):
    """Thin indirection so tests can monkeypatch the list_experiments call.

    Imported inside the function to avoid circular imports at module load.
    """
    from multiomics_explorer.api.functions import (
        list_experiments as _le,
    )
    return _le(**kwargs)


def de_enrichment_inputs(
    experiment_ids: list[str],
    organism: str,
    direction: str = "both",
    significant_only: bool = True,
    timepoint_filter: list[str] | None = None,
    growth_phases: list[str] | None = None,
    *,
    conn=None,
) -> EnrichmentInputs:
    """Build EnrichmentInputs from differential-expression results.

    Calls ``differential_expression_by_gene`` once per call to get both the
    significant-gene foregrounds and the per-cluster universes (table_scope
    backgrounds), partitions rows by ``(experiment_id, timepoint, direction)``
    into clusters named ``"{experiment_id}|{timepoint}|{direction}"``, and
    surfaces partial-failure buckets on the returned ``EnrichmentInputs``.

    Parameters
    ----------
    experiment_ids : list[str]
        Experiment identifiers to pull DE rows for. Must be non-empty.
    organism : str
        Single organism name (fuzzy-matched). Required — single-organism
        enforced via ``_validate_organism_inputs``.
    direction : {'up', 'down', 'both'}, default 'both'
        Which DE directions contribute to ``gene_sets``. ``background`` is
        always the full quantified set regardless of direction.
    significant_only : bool, default True
        If True, ``gene_sets`` include only rows flagged significant.
        ``background`` is always the full set regardless of this flag.
    timepoint_filter : list[str] or None, default None
        If provided, restrict clusters to these timepoint labels. Useful
        for experiments with 10+ timepoints.
    growth_phases : list[str] or None, default None
        If provided, restrict DE rows to those whose edge-level ``growth_phase``
        property matches any of the specified values (case-insensitive). Rows
        with non-matching growth_phase are excluded from both foreground and
        background.
    conn : GraphConnection, optional
        Passed through to the DE call. Default: module default.

    Returns
    -------
    EnrichmentInputs
        Includes ``gene_sets``, ``background`` (per-cluster), and
        ``cluster_metadata`` dicts, plus partial-failure buckets
        (``not_found``, ``not_matched``, ``no_expression``,
        ``not_found_experiments``).

    Raises
    ------
    ValueError
        If ``experiment_ids`` is empty or ``direction`` invalid.
    ValueError
        If ``experiment_ids`` span multiple organisms (propagated from
        ``_validate_organism_inputs``).

    Examples
    --------
    >>> from multiomics_explorer import de_enrichment_inputs, fisher_ora
    >>> inputs = de_enrichment_inputs(
    ...     experiment_ids=["exp1"], organism="MED4",
    ... )  # doctest: +SKIP

    See Also
    --------
    fisher_ora : Primary consumer.
    multiomics_explorer.api.differential_expression_by_gene : Underlying data source.
    """
    if not experiment_ids:
        raise ValueError("at least one experiment_id required")
    if direction not in {"up", "down", "both"}:
        raise ValueError(
            f"direction must be one of 'up', 'down', 'both'; got {direction!r}"
        )

    de_full = _call_de(
        organism=organism,
        experiment_ids=experiment_ids,
        direction=None,
        significant_only=False,
        summary=False,
        limit=None,
        growth_phases=growth_phases,
        conn=conn,
    )

    # Real experiment metadata (name, omics_type, table_scope,
    # background_factors, is_time_course). DE rows are pulled at compact
    # verbosity above and never carry these — list_experiments is the
    # source of truth; DE-row values (when present) are the fallback.
    exp_meta_rows = _call_list_experiments(
        experiment_ids=list(experiment_ids),
        organism=organism,
        limit=len(experiment_ids),
        conn=conn,
    ).get("results", [])
    exp_meta = {
        r["experiment_id"]: r for r in exp_meta_rows if r.get("experiment_id")
    }

    gene_sets: dict[str, list[str]] = {}
    background: dict[str, list[str]] = {}
    cluster_metadata: dict[str, dict] = {}

    allowed_dirs = {"up", "down"} if direction == "both" else {direction}

    _STATUS_TO_DIR = {
        "significant_up": "up",
        "significant_down": "down",
        "up": "up",
        "down": "down",
    }

    _gp_filter = {g.lower() for g in growth_phases} if growth_phases else None

    def _passes_filters(row: dict) -> bool:
        tp = _normalize_timepoint(row.get("timepoint"))
        if timepoint_filter is not None and tp not in set(timepoint_filter):
            return False
        if _gp_filter is not None:
            gp = (row.get("growth_phase") or "").lower()
            if gp not in _gp_filter:
                return False
        return True

    # Pass 1: build per-(experiment, timepoint) quantified universe from ALL rows
    # (including not_significant) so backgrounds reflect the full table_scope.
    quantified_by_ept: dict[tuple[str, str], list[str]] = {}
    sample_row_by_ept: dict[tuple[str, str], dict] = {}
    for row in de_full.get("results", []):
        if not _passes_filters(row):
            continue
        exp_id = row.get("experiment_id")
        locus_tag = row.get("locus_tag")
        if not exp_id or not locus_tag:
            continue
        tp = _normalize_timepoint(row.get("timepoint"))
        key = (exp_id, tp)
        quantified_by_ept.setdefault(key, []).append(locus_tag)
        sample_row_by_ept.setdefault(key, row)

    # Initialize clusters for every (exp, tp) × allowed_dirs combination. Up and
    # down clusters at the same (exp, tp) share the same background.
    for (exp_id, tp), bg_list in quantified_by_ept.items():
        sample_row = sample_row_by_ept[(exp_id, tp)]
        exp_row = exp_meta.get(exp_id, {})
        for d in allowed_dirs:
            cluster = f"{exp_id}|{tp}|{d}"
            background[cluster] = list(bg_list)
            gene_sets.setdefault(cluster, [])
            md: dict = {}
            for md_field in _METADATA_FIELDS:
                md[md_field] = exp_row.get(md_field)
                if md[md_field] is None:
                    md[md_field] = sample_row.get(md_field)
            md["direction"] = d
            md["name"] = (
                exp_row.get("experiment_name")
                or sample_row.get("experiment_name")
                or sample_row.get("name")
            )
            md["timepoint"] = tp
            cluster_metadata[cluster] = md

    # Pass 2: populate foregrounds from significant rows.
    for row in de_full.get("results", []):
        if not _passes_filters(row):
            continue
        row_direction = row.get("direction") or _STATUS_TO_DIR.get(
            row.get("expression_status", ""), None
        )
        if row_direction not in allowed_dirs:
            continue
        exp_id = row.get("experiment_id")
        locus_tag = row.get("locus_tag")
        if not exp_id or not locus_tag:
            continue
        tp = _normalize_timepoint(row.get("timepoint"))
        cluster = f"{exp_id}|{tp}|{row_direction}"
        is_significant = bool(
            row.get("significant")
            or (row.get("expression_status", "") not in ("not_significant", ""))
        )
        if significant_only and not is_significant:
            continue
        gene_sets.setdefault(cluster, []).append(locus_tag)

    # Build gene_stats: cluster -> locus_tag -> DEStats (every measured gene).
    # Every measured gene contributes to every allowed-direction cluster at its
    # (exp, tp), mirroring the shared-background invariant.
    gene_stats: dict[str, dict[str, DEStats]] = {}
    for row in de_full.get("results", []):
        if not _passes_filters(row):
            continue
        exp_id = row.get("experiment_id")
        locus_tag = row.get("locus_tag")
        if not exp_id or not locus_tag:
            continue
        log2fc = row.get("log2fc") if row.get("log2fc") is not None else row.get("log2_fc")
        padj = row.get("padj") if row.get("padj") is not None else row.get("p_adjust")
        # padj may be null (source reports no p-value): keep the gene's
        # stats; only a missing log2fc drops the row.
        if log2fc is None:
            continue
        row_direction = row.get("direction") or _STATUS_TO_DIR.get(
            row.get("expression_status", ""), None
        )
        is_significant = bool(
            row.get("significant")
            or (row.get("expression_status", "") not in ("not_significant", ""))
        )
        de_direction = (
            row_direction if is_significant and row_direction in ("up", "down") else "none"
        )
        stats = DEStats(
            log2fc=float(log2fc),
            padj=float(padj) if padj is not None else None,
            rank=row.get("rank"),
            direction=de_direction,
            significant=is_significant,
        )
        tp = _normalize_timepoint(row.get("timepoint"))
        for d in allowed_dirs:
            cluster = f"{exp_id}|{tp}|{d}"
            if cluster not in background:
                continue
            gene_stats.setdefault(cluster, {})[locus_tag] = stats

    return EnrichmentInputs(
        organism_name=de_full.get("organism_name", organism),
        gene_sets=gene_sets,
        background=background,
        cluster_metadata=cluster_metadata,
        not_found=list(de_full.get("not_found", []) or []),
        not_matched=list(de_full.get("not_matched", []) or []),
        not_found_experiments=list(de_full.get("not_found_experiments", []) or []),
        no_expression=list(de_full.get("no_expression", []) or []),
        gene_stats=gene_stats,
    )


def cluster_enrichment_inputs(
    analysis_id: str,
    organism: str,
    min_cluster_size: int = 3,
    max_cluster_size: int | None = None,
    *,
    conn=None,
) -> EnrichmentInputs:
    """Build EnrichmentInputs from cluster memberships in a clustering analysis.

    Calls ``genes_in_cluster(analysis_id=...)`` to get all cluster members,
    groups them by cluster_name, applies size filters, and builds a
    ``cluster_union`` background from ALL clusters (including filtered ones).

    Parameters
    ----------
    analysis_id : str
        Clustering analysis identifier (e.g. ``"clustering_analysis:msb4100087:med4_kmeans_nstarvation"``) to pull from.
    organism : str
        Single organism name (fuzzy-matched).
    min_cluster_size : int, default 3
        Clusters with fewer members are moved to ``clusters_skipped``.
    max_cluster_size : int or None, default None
        Clusters with more members are moved to ``clusters_skipped``.
    conn : GraphConnection, optional
        Passed through to API calls.

    Returns
    -------
    EnrichmentInputs
        Includes ``gene_sets``, ``background`` (cluster_union per cluster),
        ``cluster_metadata``, ``clusters_skipped``, and ``analysis_metadata``.
    """
    from multiomics_explorer.api.functions import (
        genes_in_cluster as _genes_in_cluster,
        list_clustering_analyses as _list_analyses,
    )

    cluster_result = _genes_in_cluster(
        analysis_id=analysis_id, organism=organism,
        verbose=True, limit=None, conn=conn,
    )

    analysis_meta_result = _list_analyses(
        analysis_ids=[analysis_id], limit=1, conn=conn,
    )
    analysis_meta = (
        analysis_meta_result["results"][0]
        if analysis_meta_result.get("results")
        else {}
    )

    # --- Partial-failure buckets ---
    # `genes_in_cluster`'s own `not_found_analysis` (llm-review 2b.3 Task 5)
    # is now the authoritative "analysis_id doesn't exist anywhere" signal —
    # it replaces the `analysis_meta` heuristic Task 4 (llm-review 2b.1) had
    # to use before that field existed (analysis_id mode never populated
    # not_found_clusters, so not_matched_organism alone couldn't tell
    # "doesn't exist" from "exists, wrong organism"). An analysis that
    # exists, matches the organism, but still yields zero cluster->gene rows
    # is a normal empty result — reported via `warnings`, not `not_found`
    # (carried-over item from the 2b.1 final review, folded in here).
    not_found: list[str] = []
    not_matched: list[str] = []
    warnings: list[str] = []
    if not cluster_result.get("results") and cluster_result.get("total_matching", 0) == 0:
        if cluster_result.get("not_found_analysis"):
            not_found = [analysis_id]
        elif cluster_result.get("not_matched_organism"):
            not_matched = [analysis_id]
        else:
            warnings.append(
                f"analysis '{analysis_id}' exists but has no cluster→gene "
                f"rows for organism '{organism}'"
            )

    # --- Group rows by cluster_name ---
    all_cluster_genes: dict[str, list[str]] = {}
    cluster_ids_map: dict[str, str] = {}
    cluster_verbose: dict[str, dict] = {}
    for row in cluster_result.get("results", []):
        cname = row["cluster_name"]
        all_cluster_genes.setdefault(cname, []).append(row["locus_tag"])
        if cname not in cluster_ids_map:
            cluster_ids_map[cname] = row["cluster_id"]
            cluster_verbose[cname] = {
                k: row.get(k)
                for k in (
                    "cluster_functional_description",
                    "cluster_expression_dynamics",
                    "cluster_temporal_pattern",
                )
            }

    # Union background: ALL genes from ALL clusters (including filtered ones).
    all_genes = sorted({
        lt for genes in all_cluster_genes.values() for lt in genes
    })

    # --- Apply size filters ---
    gene_sets: dict[str, list[str]] = {}
    clusters_skipped: list[dict] = []
    for cname, genes in all_cluster_genes.items():
        count = len(genes)
        if count < min_cluster_size:
            clusters_skipped.append({
                "cluster_id": cluster_ids_map[cname],
                "cluster_name": cname,
                "member_count": count,
                "reason": f"below min_cluster_size ({min_cluster_size})",
            })
            continue
        if max_cluster_size is not None and count > max_cluster_size:
            clusters_skipped.append({
                "cluster_id": cluster_ids_map[cname],
                "cluster_name": cname,
                "member_count": count,
                "reason": f"above max_cluster_size ({max_cluster_size})",
            })
            continue
        gene_sets[cname] = genes

    # Per-cluster background is the full union.
    background = {cname: list(all_genes) for cname in gene_sets}

    # --- Cluster metadata ---
    cluster_metadata: dict[str, dict] = {}
    for cname in gene_sets:
        cluster_metadata[cname] = {
            "cluster_id": cluster_ids_map[cname],
            "cluster_name": cname,
            "member_count": len(gene_sets[cname]),
            **cluster_verbose.get(cname, {}),
        }

    # --- Analysis-level metadata ---
    analysis_md = {
        "analysis_id": analysis_id,
        "analysis_name": analysis_meta.get("name")
            or cluster_result.get("analysis_name"),
        "cluster_method": analysis_meta.get("cluster_method"),
        "cluster_type": analysis_meta.get("cluster_type"),
        "omics_type": analysis_meta.get("omics_type"),
        "treatment_type": analysis_meta.get("treatment_type", []),
        "background_factors": analysis_meta.get("background_factors", []),
        "growth_phases": analysis_meta.get("growth_phases", []),
        "experiment_ids": analysis_meta.get("experiment_ids", []),
    }

    return EnrichmentInputs(
        organism_name=organism,
        gene_sets=gene_sets,
        background=background,
        cluster_metadata=cluster_metadata,
        not_found=not_found,
        not_matched=not_matched,
        warnings=warnings,
        no_expression=[],
        clusters_skipped=clusters_skipped,
        analysis_metadata=analysis_md,
    )


def _gene_ref_from_row(
    locus_tag: str,
    t2g_row: dict | None,
    de_stats: "DEStats | None",
) -> "GeneRef":
    """Build a GeneRef from a term2gene row + optional DE stats."""
    gene_name = None
    product = None
    if t2g_row is not None:
        gn = t2g_row.get("gene_name")
        if gn is not None and not (isinstance(gn, float) and pd.isna(gn)):
            gene_name = gn
        pr = t2g_row.get("product")
        if pr is not None and not (isinstance(pr, float) and pd.isna(pr)):
            product = pr
    kwargs = {"locus_tag": locus_tag, "gene_name": gene_name, "product": product}
    if de_stats is not None:
        kwargs.update({
            "log2fc": de_stats.log2fc,
            "padj": de_stats.padj,
            "rank": de_stats.rank,
            "direction": de_stats.direction,
            "significant": de_stats.significant,
        })
    return GeneRef(**kwargs)


def _sort_gene_refs(refs: list["GeneRef"]) -> list["GeneRef"]:
    """Named genes first; within each group, rank ascending if present, else
    gene_name (named) / locus_tag (unnamed) alphabetical.
    """
    def named_key(r):
        rank = r.rank if r.rank is not None else 10**9
        return (rank, (r.gene_name or "").lower())

    def unnamed_key(r):
        rank = r.rank if r.rank is not None else 10**9
        return (rank, r.locus_tag)

    named = sorted([r for r in refs if r.gene_name], key=named_key)
    unnamed = sorted([r for r in refs if not r.gene_name], key=unnamed_key)
    return named + unnamed


# ---------------------------------------------------------------------------
# Envelope summary helpers — used by EnrichmentResult.generate_summary()
# (Copied from api/functions.py; originals remain there until Tasks 10/11.)
# ---------------------------------------------------------------------------


def _envelope_by_experiment(df, inputs, pvalue_cutoff):
    if df.empty:
        return []
    out = []
    for exp_id, sub in df.groupby("experiment_id", sort=True):
        md_cluster = next(
            (c for c, md in inputs.cluster_metadata.items() if md.get("experiment_id") == exp_id),
            None,
        )
        md = inputs.cluster_metadata.get(md_cluster, {}) if md_cluster else {}
        out.append({
            "experiment_id": exp_id,
            "name": md.get("name"),
            "omics_type": md.get("omics_type"),
            "table_scope": md.get("table_scope"),
            "treatment_type": md.get("treatment_type"),
            "background_factors": md.get("background_factors"),
            "is_time_course": md.get("is_time_course"),
            "n_tests": int(len(sub)),
            "n_significant": int((sub["p_adjust"] < pvalue_cutoff).sum()),
            "n_clusters": int(sub["cluster"].nunique()),
        })
    # Sorted desc by n_significant (the ranking count `cap_breakdowns` caps
    # on in `to_envelope`), then experiment_id for a deterministic order.
    out.sort(key=lambda e: (-e["n_significant"], e["experiment_id"]))
    return out


def _envelope_by_direction(df, pvalue_cutoff):
    if df.empty:
        return []
    return [
        {
            "direction": direction,
            "n_tests": int(len(sub)),
            "n_significant": int((sub["p_adjust"] < pvalue_cutoff).sum()),
        }
        for direction, sub in df.groupby("direction", sort=True)
    ]


def _envelope_by_omics_type(df, pvalue_cutoff):
    if df.empty:
        return []
    return [
        {
            "omics_type": omics_type,
            "n_tests": int(len(sub)),
            "n_significant": int((sub["p_adjust"] < pvalue_cutoff).sum()),
        }
        for omics_type, sub in df.groupby("omics_type", sort=True)
    ]


def _envelope_cluster_summary(df, inputs):
    if df.empty:
        return {
            "n_clusters": 0,
            "n_tests_min": 0, "n_tests_median": 0.0, "n_tests_max": 0,
            "n_significant_min": 0, "n_significant_median": 0.0, "n_significant_max": 0,
            "universe_size_min": 0, "universe_size_median": 0.0, "universe_size_max": 0,
        }
    per_cluster = df.groupby("cluster").agg(n_tests=("term_id", "size"))
    n_tests_vals = per_cluster["n_tests"].tolist()
    universe_sizes = [
        len(inputs.background.get(c, [])) for c in per_cluster.index
    ]
    sig_per_cluster = (
        df[df["p_adjust"] < 0.05]
        .groupby("cluster")
        .size()
        .reindex(per_cluster.index, fill_value=0)
        .tolist()
    )
    return {
        "n_clusters": len(per_cluster),
        "n_tests_min": min(n_tests_vals),
        "n_tests_median": float(statistics.median(n_tests_vals)),
        "n_tests_max": max(n_tests_vals),
        "n_significant_min": min(sig_per_cluster),
        "n_significant_median": float(statistics.median(sig_per_cluster)),
        "n_significant_max": max(sig_per_cluster),
        "universe_size_min": min(universe_sizes) if universe_sizes else 0,
        "universe_size_median": float(statistics.median(universe_sizes)) if universe_sizes else 0.0,
        "universe_size_max": max(universe_sizes) if universe_sizes else 0,
    }


def _envelope_top_clusters(df, inputs, top_n=5):
    if df.empty:
        return []
    per_cluster_min_padj = df.groupby("cluster")["p_adjust"].min()
    top_clusters = (
        per_cluster_min_padj.sort_values(ascending=True).head(top_n).index.tolist()
    )
    out = []
    for cluster in top_clusters:
        sub = df[df["cluster"] == cluster]
        md = inputs.cluster_metadata.get(cluster, {})
        out.append({
            "cluster": cluster,
            "experiment_id": md.get("experiment_id"),
            "name": md.get("name"),
            "timepoint": md.get("timepoint"),
            "timepoint_hours": md.get("timepoint_hours"),
            "timepoint_order": md.get("timepoint_order"),
            "direction": md.get("direction"),
            "omics_type": md.get("omics_type"),
            "table_scope": md.get("table_scope"),
            "treatment_type": md.get("treatment_type"),
            "background_factors": md.get("background_factors"),
            "is_time_course": md.get("is_time_course"),
            "n_tests": int(len(sub)),
            "n_significant": int((sub["p_adjust"] < 0.05).sum()),
            "universe_size": len(inputs.background.get(cluster, [])),
            "min_padj": float(per_cluster_min_padj[cluster]),
        })
    return out


def _envelope_top_pathways(df, top_n=10):
    """Top-N (cluster, term) rows ranked by p_adjust ascending (most
    significant first) — a genuine top-N in both modes; `summary=True` does
    NOT expand this list (unlike `by_experiment`, which does).
    """
    if df.empty:
        return []
    ranked = df.sort_values(
        ["p_adjust", "cluster", "term_id"], ascending=True
    ).head(top_n)
    return [
        {
            "cluster": r["cluster"],
            "term_id": r["term_id"],
            "term_name": r["term_name"],
            "p_adjust": float(r["p_adjust"]),
            "signed_score": float(r["signed_score"]) if "signed_score" in r else 0.0,
        }
        for _, r in ranked.iterrows()
    ]


def _envelope_by_cluster(df, inputs, pvalue_cutoff):
    """Cluster-kind: per-cluster significant-term counts."""
    produced_clusters = set(df["cluster"]) if not df.empty else set()
    out = []
    for cluster_name, md in inputs.cluster_metadata.items():
        if cluster_name not in produced_clusters:
            continue
        sub = df[df["cluster"] == cluster_name]
        out.append({
            "cluster_id": md.get("cluster_id"),
            "cluster_name": cluster_name,
            "member_count": md.get("member_count"),
            "significant_terms": int((sub["p_adjust"] < pvalue_cutoff).sum()),
        })
    return out


def _envelope_by_term(df, pvalue_cutoff):
    """Cluster-kind: top 10 terms by number of clusters they appear in as significant."""
    if df.empty:
        return []
    sig_df = df[df["p_adjust"] < pvalue_cutoff]
    if sig_df.empty:
        return []
    term_counts = (
        sig_df.groupby(["term_id", "term_name"])["cluster"]
        .nunique()
        .reset_index()
        .rename(columns={"cluster": "n_clusters"})
        .sort_values("n_clusters", ascending=False)
        .head(10)
    )
    return term_counts.to_dict(orient="records")


def _envelope_by_background_mode(df, inputs, pvalue_cutoff):
    """All kinds: tests (rows) per background mode used, read from
    ``inputs.cluster_metadata[cluster]["background_mode"]``. ``[]`` when
    nothing was tested or no cluster records a mode."""
    if df.empty or "cluster" not in df.columns:
        return []
    md = inputs.cluster_metadata or {}
    modes = df["cluster"].map(
        lambda c: (md.get(c) or {}).get("background_mode"))
    work = df.assign(_bg_mode=modes)
    work = work[work["_bg_mode"].notna()]
    return [
        {
            "background_mode": mode,
            "n_tests": int(len(sub)),
            "n_significant": int((sub["p_adjust"] < pvalue_cutoff).sum()),
        }
        for mode, sub in work.groupby("_bg_mode", sort=True)
    ]


@dataclass
class EnrichmentResult:
    """Rich wrapper around Fisher ORA output.

    Returned by ``pathway_enrichment``, ``gene_set_enrichment``,
    ``cluster_enrichment``, and ``fisher_ora``. See
    ``docs://analysis/enrichment`` for the full accessor reference.

    Attributes
    ----------
    kind : Literal["pathway", "cluster", "gene_set"]
        Tool family this result came from. ``"pathway"`` and
        ``"gene_set"`` are DE-driven and share the DE envelope keys
        (by_experiment, by_direction, ...); ``"cluster"`` is
        clustering-analysis-driven.
    organism_name, ontology, level
        Identity of the call.
    results : pd.DataFrame
        One row per (cluster × term). Columns include cluster, term_id,
        term_name, count, bg_count, gene_ratio, bg_ratio, fold_enrichment,
        rich_factor, pvalue, p_adjust, ... — see docs://analysis/enrichment
        for the full list. The wrappers (pathway / gene-set / cluster)
        merge context columns (direction, omics_type, ...) and, on DE
        kinds, signed_score; on a bare fisher_ora result use
        signed_enrichment_score().
    inputs : EnrichmentInputs
        Carries gene_sets, background, cluster_metadata, optional gene_stats.
    term2gene : pd.DataFrame
        One row per (term, gene). Required columns: term_id, term_name,
        locus_tag. Optional: gene_name, product. Term-level columns flow
        through from the source — e.g. genes_by_ontology adds level,
        is_informative. See docs://analysis/enrichment for the column
        contract.
    term_validation : dict
        Per-input-term_id buckets: not_found, wrong_ontology, wrong_level,
        filtered_out, resolved_aliases (bare term_ids coerced to canonical
        CURIEs by the underlying genes_by_ontology call). Surfaced by
        missing_terms() accessor.
    clusters_skipped : list[dict]
        Per-cluster skip reasons (e.g. zero foreground).
    params : dict
        ORA parameters echoed for reproducibility, including
        ``background_mode`` (the requested background) and
        ``p_adjust_across`` (the BH family).
    not_found_genes : dict[str, list[str]]
        Gene-set kind only: set name -> input locus tags absent from the
        organism (sets with none missing are omitted).
    empty_gene_sets : list[str]
        Gene-set kind only: set names left with no gene in the organism;
        they are not tested.
    """

    kind: Literal["pathway", "cluster", "gene_set"]
    organism_name: str
    ontology: str | None
    level: int | None

    results: pd.DataFrame
    inputs: EnrichmentInputs
    term2gene: pd.DataFrame

    term_validation: dict = field(default_factory=dict)
    clusters_skipped: list[dict] = field(default_factory=list)
    params: dict = field(default_factory=dict)
    not_found_genes: dict = field(default_factory=dict)
    empty_gene_sets: list = field(default_factory=list)

    @property
    def warnings(self) -> list[str]:
        """Diagnostic strings (data-caveat notes, empty-analysis notes, ...);
        the same list as ``to_envelope()["warnings"]``, ``[]`` when clean."""
        return list(getattr(self.inputs, "warnings", []) or [])

    def _term_row(self, term_id: str) -> dict | None:
        rows = self.term2gene[self.term2gene["term_id"] == term_id]
        if rows.empty:
            return None
        return rows.iloc[0].to_dict()

    def _term_members(self, term_id: str) -> set[str]:
        return set(
            self.term2gene[self.term2gene["term_id"] == term_id]["locus_tag"]
        )

    def _assert_cluster(self, cluster: str) -> None:
        if cluster not in self.inputs.gene_sets:
            raise KeyError(
                f"Cluster {cluster!r} not found. Known: {sorted(self.inputs.gene_sets)}"
            )

    def _assert_term(self, term_id: str) -> None:
        if term_id not in set(self.term2gene["term_id"]):
            raise KeyError(f"Term {term_id!r} not found in term2gene.")

    def overlap_genes(self, cluster: str, term_id: str) -> list["GeneRef"]:
        """Return k genes: foreground ∩ background ∩ term, as GeneRefs, sorted."""
        self._assert_cluster(cluster)
        self._assert_term(term_id)
        fg = set(self.inputs.gene_sets.get(cluster, []))
        bg = set(self.inputs.background.get(cluster, []))
        term_set = self._term_members(term_id)
        locus_tags = fg & bg & term_set
        return self._build_gene_refs(cluster, locus_tags, term_id)

    def background_genes(self, cluster: str, term_id: str) -> list["GeneRef"]:
        """Return M genes: background ∩ term, as GeneRefs, sorted."""
        self._assert_cluster(cluster)
        self._assert_term(term_id)
        bg = set(self.inputs.background.get(cluster, []))
        term_set = self._term_members(term_id)
        locus_tags = bg & term_set
        return self._build_gene_refs(cluster, locus_tags, term_id)

    def explain(self, cluster: str, term_id: str) -> "EnrichmentExplanation":
        """Build a full EnrichmentExplanation for (cluster, term_id)."""
        self._assert_cluster(cluster)
        self._assert_term(term_id)
        rows = self.results[
            (self.results["cluster"] == cluster)
            & (self.results["term_id"] == term_id)
        ]
        if rows.empty:
            raise KeyError(
                f"No enrichment row for cluster={cluster!r}, term_id={term_id!r}."
            )
        row = rows.iloc[0].to_dict()

        cluster_rows = self.results[self.results["cluster"] == cluster]
        sorted_cluster = cluster_rows.sort_values("p_adjust").reset_index(drop=True)
        rank = int(
            sorted_cluster.index[sorted_cluster["term_id"] == term_id][0] + 1
        )
        n_terms = int(len(cluster_rows))

        overlap = self.overlap_genes(cluster, term_id)
        background = self.background_genes(cluster, term_id)

        fg = set(self.inputs.gene_sets.get(cluster, []))
        bg = set(self.inputs.background.get(cluster, []))
        n_fg = len(fg & bg)
        N = len(bg)

        return EnrichmentExplanation(
            cluster=cluster,
            term_id=term_id,
            term_name=row["term_name"],
            cluster_kind=self.kind,
            cluster_metadata=self.inputs.cluster_metadata.get(cluster, {}),
            count=int(row["count"]),
            n_foreground=n_fg,
            bg_count=int(row["bg_count"]),
            n_background=N,
            gene_ratio=row["gene_ratio"],
            bg_ratio=row["bg_ratio"],
            fold_enrichment=float(row["fold_enrichment"]),
            rich_factor=float(row["rich_factor"]),
            pvalue=float(row["pvalue"]),
            p_adjust=float(row["p_adjust"]),
            rank_in_cluster=rank,
            n_terms_in_cluster=n_terms,
            overlap_genes=overlap,
            background_genes=background,
            p_adjust_across=(self.params or {}).get("p_adjust_across", "terms"),
        )

    def _build_gene_refs(
        self, cluster: str, locus_tags: set[str], term_id: str,
    ) -> list["GeneRef"]:
        t2g_sub = self.term2gene[
            (self.term2gene["term_id"] == term_id)
            & (self.term2gene["locus_tag"].isin(locus_tags))
        ]
        row_by_lt = {
            r["locus_tag"]: r.to_dict() for _, r in t2g_sub.iterrows()
        }
        cluster_stats = self.inputs.gene_stats.get(cluster, {})
        refs = [
            _gene_ref_from_row(
                lt,
                row_by_lt.get(lt),
                cluster_stats.get(lt),
            )
            for lt in locus_tags
        ]
        return _sort_gene_refs(refs)

    def cluster_context(self, cluster: str) -> dict:
        """inputs.cluster_metadata[cluster] + n_tests/n_significant from results."""
        self._assert_cluster(cluster)
        md = dict(self.inputs.cluster_metadata.get(cluster, {}))
        sub = self.results[self.results["cluster"] == cluster]
        md["n_tests"] = int(len(sub))
        pvc = self.params.get("pvalue_cutoff", 0.05)
        md["n_significant"] = int((sub["p_adjust"] < pvc).sum()) if not sub.empty else 0
        return md

    def why_skipped(self, cluster: str) -> str | None:
        """Reason from clusters_skipped, or None if cluster produced results."""
        for entry in self.clusters_skipped:
            if (
                entry.get("cluster_name") == cluster
                or entry.get("cluster") == cluster
                or entry.get("cluster_id") == cluster
            ):
                return entry.get("reason")
        return None

    def missing_terms(self) -> dict:
        """Return term_validation buckets (+ resolved_aliases passthrough)."""
        return {
            "not_found": list(self.term_validation.get("not_found", [])),
            "wrong_ontology": list(self.term_validation.get("wrong_ontology", [])),
            "wrong_level": list(self.term_validation.get("wrong_level", [])),
            "filtered_out": list(self.term_validation.get("filtered_out", [])),
            "resolved_aliases": dict(self.term_validation.get("resolved_aliases", {})),
        }

    def to_compare_cluster_frame(self) -> pd.DataFrame:
        """Rename columns to clusterProfiler compareCluster convention.

        Columns: Cluster, ID, Description, GeneRatio, BgRatio, pvalue,
        p.adjust, geneID. geneID is '/'-joined locus_tags of the overlap.
        """
        if self.results.empty:
            return pd.DataFrame(columns=[
                "Cluster", "ID", "Description", "GeneRatio", "BgRatio",
                "pvalue", "p.adjust", "geneID",
            ])

        rows = []
        for _, row in self.results.iterrows():
            overlap_lts = [
                g.locus_tag for g in self.overlap_genes(row["cluster"], row["term_id"])
            ]
            rows.append({
                "Cluster": row["cluster"],
                "ID": row["term_id"],
                "Description": row["term_name"],
                "GeneRatio": row["gene_ratio"],
                "BgRatio": row["bg_ratio"],
                "pvalue": row["pvalue"],
                "p.adjust": row["p_adjust"],
                "geneID": "/".join(overlap_lts),
            })
        return pd.DataFrame(rows)

    def generate_summary(self) -> dict:
        """Aggregate view — no per-row results, no pagination.

        Pathway and gene-set kinds emit by_experiment/by_direction/
        by_omics_type; gene-set kind adds not_found_genes and
        empty_gene_sets; cluster kind emits by_cluster/by_term. Every kind
        emits by_background_mode (tests per background mode used).
        """
        df = self.results
        pvc = self.params.get("pvalue_cutoff", 0.05)
        total_matching = int(len(df))
        n_significant = int((df["p_adjust"] < pvc).sum()) if total_matching else 0

        base = {
            "organism_name": self.organism_name,
            "ontology": self.ontology,
            "level": self.level,
            "total_matching": total_matching,
            "n_significant": n_significant,
            "not_found": list(self.inputs.not_found),
            "not_matched": list(self.inputs.not_matched),
            "warnings": self.warnings,
            "term_validation": self.missing_terms(),
            "clusters_skipped": list(self.clusters_skipped),
            "enrichment_params": dict(self.params),
            "by_background_mode": _envelope_by_background_mode(
                df, self.inputs, pvc),
        }

        if self.kind == "gene_set":
            base["not_found_genes"] = {
                k: list(v) for k, v in (self.not_found_genes or {}).items()}
            base["empty_gene_sets"] = list(self.empty_gene_sets or [])
        if self.kind in ("pathway", "gene_set"):
            base.update({
                "no_expression": list(self.inputs.no_expression),
                "not_found_experiments": list(self.inputs.not_found_experiments),
                "by_experiment": _envelope_by_experiment(df, self.inputs, pvc),
                "by_direction": _envelope_by_direction(df, pvc),
                "by_omics_type": _envelope_by_omics_type(df, pvc),
                "cluster_summary": _envelope_cluster_summary(df, self.inputs),
                "top_clusters_by_min_padj": _envelope_top_clusters(df, self.inputs),
                "top_pathways_by_padj": _envelope_top_pathways(df),
            })
        else:  # cluster kind
            base.update({
                "analysis_id": self.inputs.analysis_metadata.get("analysis_id"),
                "analysis_name": self.inputs.analysis_metadata.get("analysis_name"),
                "cluster_method": self.inputs.analysis_metadata.get("cluster_method"),
                "cluster_type": self.inputs.analysis_metadata.get("cluster_type"),
                "omics_type": self.inputs.analysis_metadata.get("omics_type"),
                "treatment_type": self.inputs.analysis_metadata.get("treatment_type"),
                "background_factors": self.inputs.analysis_metadata.get("background_factors"),
                "growth_phases": self.inputs.analysis_metadata.get("growth_phases", []),
                "experiment_ids": self.inputs.analysis_metadata.get("experiment_ids", []),
                "tree": self.params.get("tree"),
                "by_cluster": _envelope_by_cluster(df, self.inputs, pvc),
                "by_term": _envelope_by_term(df, pvc),
                "clusters_tested": int(df["cluster"].nunique()) if total_matching else 0,
            })
        return base

    def to_envelope(
        self,
        *,
        summary: bool = False,
        limit: int | None = None,
        offset: int = 0,
    ) -> dict:
        """MCP-compatible envelope: summary fields + paginated scalar results rows.

        The annotation-trust block echoes how the gene-to-term mapping was
        shaped: ``filters_applied`` (the trust filters that were set),
        ``trust_axes`` (what this ontology can be filtered on),
        ``background_filtered`` (True when the filters moved the background
        as well as the tested sets), ``interpro_type`` (the stratum an
        InterPro run was scoped to) and ``module_type`` (the KEGG module kind
        a kegg_module run was narrowed to; None when not requested, meaning
        both kinds were tested).

        ``include_nonsignificant`` (read from ``self.params``, default
        True) gates a ``p_adjust < pvalue_cutoff`` filter applied to a
        *local* copy of the sorted frame, before the ``offset``/``limit``
        slice — ``self.results`` itself is never mutated. ``total_matching``
        counts the rows pageable under this filter: the full tested-set size
        when ``include_nonsignificant=True``, or ``n_significant`` when
        False (so an empty ``results`` page always implies
        ``total_matching == 0`` — the repo-wide empty-layer invariant).
        ``n_significant`` and every other ``generate_summary()`` aggregate
        (``by_experiment``/``by_cluster``, ``clusters_skipped``, ...) are
        unaffected by this flag and always reflect the full tested set;
        the all-tested count survives there (e.g. sum ``by_experiment[].
        n_tests``) even when ``total_matching`` itself has been narrowed to
        the significant subset.

        ``by_experiment`` (sorted desc by ``n_significant``) is capped to the
        first 10 entries with a sparse ``by_experiment_truncated=True`` flag
        when it exceeds that; ``summary=True`` returns it in full.
        ``top_pathways_by_padj`` (already ranked by ``p_adjust`` ascending) is
        always a genuine top-10 — in BOTH modes — via ``_envelope_top_pathways``
        itself, so it carries no ``_truncated`` companion key.
        """
        env = self.generate_summary()
        env = cap_breakdowns(
            env, ("by_experiment",), summary=summary,
        )
        params = getattr(self, "params", None) or {}
        env["filters_applied"] = dict(params.get("filters_applied") or {})
        env["trust_axes"] = dict(params.get("trust_axes") or {})
        env["background_filtered"] = bool(params.get("background_filtered"))
        env["interpro_type"] = params.get("interpro_type")
        env["module_type"] = params.get("module_type")

        frame = self.results
        if not params.get("include_nonsignificant", True) and not frame.empty:
            pvc = params.get("pvalue_cutoff", 0.05)
            frame = frame[frame["p_adjust"] < pvc]
        total = int(len(frame))
        env["total_matching"] = total

        if summary:
            env["results"] = []
            env["returned"] = 0
            env["truncated"] = total > 0
            env["offset"] = offset
            return env

        eff_limit = limit if limit is not None else total
        sliced = frame.iloc[offset:offset + eff_limit] if total else frame
        returned_rows = sliced.to_dict(orient="records")
        # Strip sparse tree/tree_code columns for non-BRITE rows and the
        # sparse module_type column for non-kegg_module rows; pandas turns
        # a missing str (e.g. a cluster with no description text) into NaN,
        # which JSON/Pydantic reject — emit None instead.
        for r in returned_rows:
            tv = r.get("tree")
            if tv is None or (isinstance(tv, float) and pd.isna(tv)):
                r.pop("tree", None)
                r.pop("tree_code", None)
            mv = r.get("module_type")
            if mv is None or (isinstance(mv, float) and pd.isna(mv)):
                r.pop("module_type", None)
            for k, v in r.items():
                if isinstance(v, float) and pd.isna(v):
                    r[k] = None

        env["results"] = returned_rows
        env["returned"] = len(returned_rows)
        env["truncated"] = (offset + len(returned_rows)) < total
        env["offset"] = offset
        return env
