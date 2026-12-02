"""Unit tests for EnrichmentResult and associated Pydantic models."""
from __future__ import annotations

import pytest


class TestDEStats:
    def test_importable(self):
        from multiomics_explorer import DEStats
        assert DEStats is not None

    def test_construct_with_required_fields(self):
        from multiomics_explorer import DEStats
        stats = DEStats(
            log2fc=1.5,
            padj=0.01,
            direction="up",
            significant=True,
        )
        assert stats.log2fc == 1.5
        assert stats.padj == 0.01
        assert stats.direction == "up"
        assert stats.significant is True
        assert stats.rank is None

    def test_rank_optional(self):
        from multiomics_explorer import DEStats
        stats = DEStats(
            log2fc=1.5, padj=0.01, direction="up", significant=True, rank=3,
        )
        assert stats.rank == 3

    def test_direction_literal_validates(self):
        from multiomics_explorer import DEStats
        with pytest.raises(Exception):  # pydantic ValidationError
            DEStats(log2fc=1.5, padj=0.01, direction="invalid", significant=True)

    def test_field_descriptions_present(self):
        from multiomics_explorer import DEStats
        for name, field in DEStats.model_fields.items():
            assert field.description, f"DEStats.{name} missing description"


class TestGeneRef:
    def test_importable(self):
        from multiomics_explorer import GeneRef
        assert GeneRef is not None

    def test_minimal_construction(self):
        from multiomics_explorer import GeneRef
        ref = GeneRef(locus_tag="PMM0712")
        assert ref.locus_tag == "PMM0712"
        assert ref.gene_name is None
        assert ref.product is None
        assert ref.log2fc is None

    def test_full_construction(self):
        from multiomics_explorer import GeneRef
        ref = GeneRef(
            locus_tag="PMM0712",
            gene_name="pstS",
            product="phosphate ABC transporter",
            log2fc=2.0,
            padj=0.001,
            rank=1,
            direction="up",
            significant=True,
        )
        assert ref.gene_name == "pstS"
        assert ref.rank == 1

    def test_field_descriptions_present(self):
        from multiomics_explorer import GeneRef
        for name, field in GeneRef.model_fields.items():
            assert field.description, f"GeneRef.{name} missing description"


def test_gene_ref_is_hashable():
    """GeneRef instances must be usable in set() and as dict keys (B2 #11)."""
    from multiomics_explorer.analysis.enrichment import GeneRef

    g1 = GeneRef(locus_tag="PMM0712", gene_name="pstS")
    g2 = GeneRef(locus_tag="PMM0712", gene_name="pstS")
    g3 = GeneRef(locus_tag="PMM0001", gene_name=None)

    # Hashable
    assert hash(g1) == hash(g2)
    # Set semantics
    assert {g1, g2, g3} == {g1, g3}
    # Dict keys
    d = {g1: "a"}
    assert d[g2] == "a"


def test_gene_ref_is_immutable():
    """frozen=True prevents accidental mutation."""
    from pydantic import ValidationError
    from multiomics_explorer.analysis.enrichment import GeneRef

    g = GeneRef(locus_tag="PMM0712")
    try:
        g.locus_tag = "PMM0001"
    except (ValidationError, TypeError, AttributeError):
        return
    raise AssertionError("GeneRef should be frozen and reject mutation")


class TestEnrichmentExplanation:
    def test_importable(self):
        from multiomics_explorer import EnrichmentExplanation
        assert EnrichmentExplanation is not None

    def test_minimal_construction(self):
        from multiomics_explorer import EnrichmentExplanation
        exp = EnrichmentExplanation(
            cluster="c1",
            term_id="GO:0006810",
            term_name="transport",
            cluster_kind="pathway",
            cluster_metadata={"experiment_id": "EXP042"},
            count=2,
            n_foreground=10,
            bg_count=20,
            n_background=100,
            gene_ratio="2/10",
            bg_ratio="20/100",
            fold_enrichment=1.0,
            rich_factor=0.1,
            pvalue=0.05,
            p_adjust=0.10,
            rank_in_cluster=3,
            n_terms_in_cluster=50,
            overlap_genes=[],
            background_genes=[],
        )
        assert exp.cluster == "c1"
        assert exp.overlap_preview_n == 10  # default

    def test_cluster_kind_literal_validates(self):
        from multiomics_explorer import EnrichmentExplanation
        with pytest.raises(Exception):
            EnrichmentExplanation(
                cluster="c1", term_id="t", term_name="tn",
                cluster_kind="invalid",  # not in Literal
                cluster_metadata={}, count=0, n_foreground=0,
                bg_count=0, n_background=0,
                gene_ratio="0/0", bg_ratio="0/0",
                fold_enrichment=0.0, rich_factor=0.0,
                pvalue=1.0, p_adjust=1.0,
                rank_in_cluster=1, n_terms_in_cluster=1,
                overlap_genes=[], background_genes=[],
            )

    def test_field_descriptions_present(self):
        from multiomics_explorer import EnrichmentExplanation
        for name, field in EnrichmentExplanation.model_fields.items():
            assert field.description, f"EnrichmentExplanation.{name} missing description"


import pandas as pd


class TestFisherOraReturnsResult:
    def test_returns_enrichment_result(self):
        from multiomics_explorer import (
            EnrichmentInputs, EnrichmentResult, fisher_ora,
        )
        t2g = pd.DataFrame([
            {"term_id": "P", "term_name": "P", "locus_tag": "g1"},
            {"term_id": "P", "term_name": "P", "locus_tag": "g2"},
            {"term_id": "P", "term_name": "P", "locus_tag": "g3"},
        ])
        inputs = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={"c1": ["g1", "g2"]},
            background={"c1": ["g1", "g2", "g3", "g4", "g5"]},
            cluster_metadata={"c1": {}},
        )
        result = fisher_ora(inputs, t2g, min_gene_set_size=0)
        assert isinstance(result, EnrichmentResult)
        assert result.kind == "pathway"
        assert result.organism_name == "MED4"
        assert not result.results.empty
        assert result.inputs is inputs
        assert result.term2gene is t2g


def _build_simple_result():
    """Tiny hand-rolled EnrichmentResult with 2 clusters, 2 terms.

    Clusters:
      c1: foreground = [g1, g2]; background = [g1, g2, g3, g4, g5, g6] (6 genes)
      c2: foreground = [g1];     background = [g1, g2, g3, g4, g5, g6]

    Terms:
      P: members = [g1, g2, g3]  -- enriched in c1 (overlap: g1, g2)
      Q: members = [g4, g5]      -- no overlap with c1 foreground

    gene_name / product populated for g1 (named 'geneA') and g3 (named 'geneC');
    g2, g4, g5, g6 are unnamed.

    gene_stats populated for c1 only (pathway-kind demo).
    """
    from multiomics_explorer import (
        EnrichmentInputs, fisher_ora, DEStats,
    )

    term2gene = pd.DataFrame([
        {"term_id": "P", "term_name": "Pathway P", "locus_tag": "g1",
         "gene_name": "geneA", "product": "productA"},
        {"term_id": "P", "term_name": "Pathway P", "locus_tag": "g2",
         "gene_name": None, "product": None},
        {"term_id": "P", "term_name": "Pathway P", "locus_tag": "g3",
         "gene_name": "geneC", "product": "productC"},
        {"term_id": "Q", "term_name": "Pathway Q", "locus_tag": "g4",
         "gene_name": None, "product": None},
        {"term_id": "Q", "term_name": "Pathway Q", "locus_tag": "g5",
         "gene_name": None, "product": None},
    ])

    inputs = EnrichmentInputs(
        organism_name="MED4",
        gene_sets={"c1": ["g1", "g2"], "c2": ["g1"]},
        background={
            "c1": ["g1", "g2", "g3", "g4", "g5", "g6"],
            "c2": ["g1", "g2", "g3", "g4", "g5", "g6"],
        },
        cluster_metadata={
            "c1": {"experiment_id": "EXP042", "timepoint": "24h", "direction": "up"},
            "c2": {"experiment_id": "EXP042", "timepoint": "48h", "direction": "up"},
        },
        gene_stats={
            "c1": {
                "g1": DEStats(log2fc=2.0, padj=0.001, direction="up",
                              significant=True, rank=1),
                "g2": DEStats(log2fc=1.5, padj=0.01, direction="up",
                              significant=True, rank=2),
                "g3": DEStats(log2fc=0.2, padj=0.8, direction="none",
                              significant=False),
            },
        },
    )

    result = fisher_ora(inputs, term2gene, min_gene_set_size=0)
    return inputs, term2gene, result


class TestOverlapAndBackgroundGenes:
    def test_overlap_genes_intersection_and_content(self):
        inputs, t2g, result = _build_simple_result()
        overlap = result.overlap_genes("c1", "P")
        lts = [g.locus_tag for g in overlap]
        assert set(lts) == {"g1", "g2"}

    def test_overlap_genes_sort_named_first(self):
        inputs, t2g, result = _build_simple_result()
        overlap = result.overlap_genes("c1", "P")
        assert overlap[0].locus_tag == "g1"
        assert overlap[0].gene_name == "geneA"
        assert overlap[1].locus_tag == "g2"
        assert overlap[1].gene_name is None

    def test_background_genes_intersection(self):
        inputs, t2g, result = _build_simple_result()
        bg = result.background_genes("c1", "P")
        lts = [g.locus_tag for g in bg]
        assert set(lts) == {"g1", "g2", "g3"}

    def test_background_genes_sort_named_by_rank(self):
        inputs, t2g, result = _build_simple_result()
        bg = result.background_genes("c1", "P")
        # Named genes: g1 (rank 1), g3 (no rank in gene_stats -> falls back to name)
        named = [g for g in bg if g.gene_name is not None]
        assert named[0].locus_tag == "g1"
        assert named[1].locus_tag == "g3"

    def test_gene_stats_populated_for_measured_gene(self):
        inputs, t2g, result = _build_simple_result()
        overlap = result.overlap_genes("c1", "P")
        g1 = next(g for g in overlap if g.locus_tag == "g1")
        assert g1.log2fc == 2.0
        assert g1.rank == 1
        assert g1.direction == "up"

    def test_gene_stats_none_for_unmeasured_gene(self):
        inputs, t2g, result = _build_simple_result()
        overlap = result.overlap_genes("c2", "P")
        g1 = next(g for g in overlap if g.locus_tag == "g1")
        assert g1.log2fc is None
        assert g1.rank is None

    def test_nonexistent_cluster_raises(self):
        inputs, t2g, result = _build_simple_result()
        with pytest.raises(KeyError, match="nonexistent"):
            result.overlap_genes("nonexistent", "P")

    def test_nonexistent_term_raises(self):
        inputs, t2g, result = _build_simple_result()
        with pytest.raises(KeyError, match="NOTERM"):
            result.overlap_genes("c1", "NOTERM")

    def test_missing_optional_columns(self):
        from multiomics_explorer import EnrichmentInputs, fisher_ora
        minimal = pd.DataFrame([
            {"term_id": "P", "term_name": "P", "locus_tag": "g1"},
            {"term_id": "P", "term_name": "P", "locus_tag": "g2"},
            {"term_id": "P", "term_name": "P", "locus_tag": "g3"},
        ])
        inputs = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={"c1": ["g1", "g2"]},
            background={"c1": ["g1", "g2", "g3", "g4", "g5"]},
            cluster_metadata={"c1": {}},
        )
        result = fisher_ora(inputs, minimal, min_gene_set_size=0)
        overlap = result.overlap_genes("c1", "P")
        assert all(g.gene_name is None for g in overlap)
        assert all(g.product is None for g in overlap)


class TestExplain:
    def test_explain_returns_explanation(self):
        from multiomics_explorer import EnrichmentExplanation
        inputs, t2g, result = _build_simple_result()
        exp = result.explain("c1", "P")
        assert isinstance(exp, EnrichmentExplanation)
        assert exp.cluster == "c1"
        assert exp.term_id == "P"
        assert exp.cluster_kind == "pathway"

    def test_explain_fisher_numbers(self):
        inputs, t2g, result = _build_simple_result()
        exp = result.explain("c1", "P")
        assert exp.count == 2
        assert exp.n_foreground == 2
        assert exp.bg_count == 3
        assert exp.n_background == 6
        assert exp.gene_ratio == "2/2"
        assert exp.bg_ratio == "3/6"

    def test_explain_overlap_gene_lists_populated(self):
        inputs, t2g, result = _build_simple_result()
        exp = result.explain("c1", "P")
        overlap_lts = [g.locus_tag for g in exp.overlap_genes]
        assert set(overlap_lts) == {"g1", "g2"}
        bg_lts = [g.locus_tag for g in exp.background_genes]
        assert set(bg_lts) == {"g1", "g2", "g3"}

    def test_explain_rank_in_cluster(self):
        inputs, t2g, result = _build_simple_result()
        exp_p = result.explain("c1", "P")
        assert exp_p.rank_in_cluster >= 1
        assert exp_p.n_terms_in_cluster >= 1

    def test_explain_missing_pair_raises(self):
        inputs, t2g, result = _build_simple_result()
        with pytest.raises(KeyError):
            result.explain("c1", "NOTERM")

    def test_explain_narrative_pathway_substrings(self):
        inputs, t2g, result = _build_simple_result()
        exp = result.explain("c1", "P")
        md = exp._repr_markdown_()
        assert "P" in md
        assert "Pathway P" in md
        assert "geneA" in md
        assert "2 of 2" in md or "2/2" in md
        assert "experiment EXP042" in md or "EXP042" in md

    def test_explain_narrative_falls_back_to_locus_tag_when_unnamed(self):
        from multiomics_explorer import EnrichmentInputs, fisher_ora
        minimal = pd.DataFrame([
            {"term_id": "P", "term_name": "P", "locus_tag": "g1"},
            {"term_id": "P", "term_name": "P", "locus_tag": "g2"},
            {"term_id": "P", "term_name": "P", "locus_tag": "g3"},
        ])
        inputs = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={"c1": ["g1", "g2"]},
            background={"c1": ["g1", "g2", "g3", "g4", "g5"]},
            cluster_metadata={"c1": {"experiment_id": "EXP01"}},
        )
        result = fisher_ora(inputs, minimal, min_gene_set_size=0)
        exp = result.explain("c1", "P")
        md = exp._repr_markdown_()
        assert "g1" in md


class TestNiceAccessors:
    def test_cluster_context_returns_metadata_plus_counts(self):
        inputs, t2g, result = _build_simple_result()
        ctx = result.cluster_context("c1")
        assert ctx["experiment_id"] == "EXP042"
        assert "n_tests" in ctx
        assert "n_significant" in ctx
        assert ctx["n_tests"] >= 1

    def test_why_skipped_none_for_active_cluster(self):
        inputs, t2g, result = _build_simple_result()
        assert result.why_skipped("c1") is None

    def test_why_skipped_returns_reason_for_skipped(self):
        from multiomics_explorer import (
            EnrichmentInputs, fisher_ora,
        )
        t2g = pd.DataFrame([
            {"term_id": "P", "term_name": "P", "locus_tag": "g1"},
            {"term_id": "P", "term_name": "P", "locus_tag": "g2"},
            {"term_id": "P", "term_name": "P", "locus_tag": "g3"},
        ])
        inputs = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={"c1": ["g1"]},
            background={"c1": ["g1", "g2", "g3"]},
            cluster_metadata={"c1": {}, "c_skipped": {}},
            clusters_skipped=[
                {"cluster_name": "c_skipped", "reason": "below min_cluster_size"},
            ],
        )
        result = fisher_ora(inputs, t2g, min_gene_set_size=0)
        result.clusters_skipped = inputs.clusters_skipped
        assert result.why_skipped("c_skipped") == "below min_cluster_size"

    def test_missing_terms(self):
        inputs, t2g, result = _build_simple_result()
        result.term_validation = {
            "not_found": ["GO:FAKE"],
            "wrong_ontology": [],
            "wrong_level": [],
            "filtered_out": [],
        }
        missing = result.missing_terms()
        assert missing["not_found"] == ["GO:FAKE"]

    def test_to_compare_cluster_frame_columns(self):
        inputs, t2g, result = _build_simple_result()
        df = result.to_compare_cluster_frame()
        expected = {
            "Cluster", "ID", "Description", "GeneRatio", "BgRatio",
            "pvalue", "p.adjust", "geneID",
        }
        assert expected.issubset(set(df.columns))


class TestGenerateSummary:
    def test_summary_pathway_kind_shape(self):
        from multiomics_explorer.analysis.enrichment import EnrichmentInputs, fisher_ora
        import pandas as pd

        t2g = pd.DataFrame([
            {"term_id": "GO:0001", "term_name": "transport", "locus_tag": "g1"},
            {"term_id": "GO:0001", "term_name": "transport", "locus_tag": "g2"},
        ])
        inputs = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={"exp1__up": ["g1"]},
            background={"exp1__up": ["g1", "g2", "g3"]},
            cluster_metadata={"exp1__up": {
                "experiment_id": "exp1",
                "omics_type": "transcriptomics",
                "direction": "up",
                "table_scope": "DE",
                "treatment_type": ["light"],
                "background_factors": None,
                "is_time_course": False,
            }},
        )
        result = fisher_ora(inputs, t2g, min_gene_set_size=0)
        # Merge cluster metadata into results df to simulate what pathway_enrichment does
        if not result.results.empty:
            md_df = pd.DataFrame.from_dict(
                inputs.cluster_metadata, orient="index"
            ).reset_index().rename(columns={"index": "cluster"})
            result.results = result.results.merge(md_df, on="cluster", how="left")
        result.kind = "pathway"
        result.ontology = "go"
        result.level = 1
        result.params = {"pvalue_cutoff": 0.05}
        summary = result.generate_summary()
        assert "organism_name" in summary
        assert "ontology" in summary
        assert "total_matching" in summary
        assert "n_significant" in summary
        assert "by_experiment" in summary
        assert "by_direction" in summary
        assert "cluster_summary" in summary
        assert "top_clusters_by_min_padj" in summary
        assert "top_pathways_by_padj" in summary
        assert "term_validation" in summary
        assert "clusters_skipped" in summary
        assert "enrichment_params" in summary
        assert "results" not in summary
        assert "returned" not in summary
        assert "truncated" not in summary

    def test_summary_cluster_kind_dispatches(self):
        from multiomics_explorer.analysis.enrichment import EnrichmentInputs, fisher_ora
        import pandas as pd

        t2g = pd.DataFrame([
            {"term_id": "GO:0001", "term_name": "transport", "locus_tag": "g1"},
        ])
        inputs = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={"cluster1": ["g1"]},
            background={"cluster1": ["g1", "g2"]},
            cluster_metadata={"cluster1": {}},
            analysis_metadata={"analysis_id": "a1", "analysis_name": "MyAnalysis"},
        )
        result = fisher_ora(inputs, t2g, min_gene_set_size=0)
        result.kind = "cluster"
        result.params = {"pvalue_cutoff": 0.05}
        summary = result.generate_summary()
        assert "by_cluster" in summary
        assert "by_term" in summary
        assert "by_experiment" not in summary


class TestToEnvelope:
    def test_envelope_default_has_results(self):
        from multiomics_explorer.analysis.enrichment import EnrichmentInputs, fisher_ora
        import pandas as pd

        t2g = pd.DataFrame([
            {"term_id": "GO:0001", "term_name": "transport", "locus_tag": "g1"},
            {"term_id": "GO:0001", "term_name": "transport", "locus_tag": "g2"},
        ])
        inputs = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={"exp1__up": ["g1"]},
            background={"exp1__up": ["g1", "g2", "g3"]},
            cluster_metadata={"exp1__up": {
                "experiment_id": "exp1",
                "omics_type": "transcriptomics",
                "direction": "up",
                "table_scope": "DE",
                "treatment_type": ["light"],
                "background_factors": None,
                "is_time_course": False,
            }},
        )
        result = fisher_ora(inputs, t2g, min_gene_set_size=0)
        # Merge cluster metadata into results df to simulate what pathway_enrichment does
        if not result.results.empty:
            md_df = pd.DataFrame.from_dict(
                inputs.cluster_metadata, orient="index"
            ).reset_index().rename(columns={"index": "cluster"})
            result.results = result.results.merge(md_df, on="cluster", how="left")
        result.kind = "pathway"
        result.ontology = "go"
        result.level = 1
        result.params = {"pvalue_cutoff": 0.05}
        env = result.to_envelope()
        assert "results" in env
        assert "returned" in env
        assert "truncated" in env
        assert "offset" in env
        assert env["returned"] == len(env["results"])

    def test_envelope_rows_emit_none_not_nan(self):
        """A cluster whose description text is missing must not leak NaN
        (pandas' str-column hole) into the envelope rows — JSON/Pydantic reject it."""
        import math
        import pandas as pd
        from multiomics_explorer.analysis.enrichment import EnrichmentInputs, fisher_ora

        t2g = pd.DataFrame([
            {"term_id": "GO:0001", "term_name": "transport", "locus_tag": "g1"},
            {"term_id": "GO:0001", "term_name": "transport", "locus_tag": "g2"},
            {"term_id": "GO:0001", "term_name": "transport", "locus_tag": "g4"},
        ])
        inputs = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={"c1": ["g1"], "c2": ["g4"]},
            background={"c1": ["g1", "g2", "g3"], "c2": ["g4", "g2", "g3"]},
            cluster_metadata={
                "c1": {"cluster_functional_description": "described"},
                "c2": {},
            },
        )
        result = fisher_ora(inputs, t2g, min_gene_set_size=0)
        md_df = pd.DataFrame.from_dict(
            inputs.cluster_metadata, orient="index"
        ).reset_index().rename(columns={"index": "cluster"})
        result.results = result.results.merge(md_df, on="cluster", how="left")
        result.kind = "cluster"
        result.ontology = "go"
        result.level = 1
        result.params = {"pvalue_cutoff": 0.05}
        rows = result.to_envelope()["results"]
        assert rows
        for r in rows:
            for v in r.values():
                assert not (isinstance(v, float) and math.isnan(v)), r

    def test_envelope_summary_true(self):
        from multiomics_explorer.analysis.enrichment import EnrichmentInputs, fisher_ora
        import pandas as pd

        t2g = pd.DataFrame([
            {"term_id": "GO:0001", "term_name": "transport", "locus_tag": "g1"},
            {"term_id": "GO:0001", "term_name": "transport", "locus_tag": "g2"},
        ])
        inputs = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={"exp1__up": ["g1"]},
            background={"exp1__up": ["g1", "g2", "g3"]},
            cluster_metadata={"exp1__up": {
                "experiment_id": "exp1",
                "omics_type": "transcriptomics",
                "direction": "up",
                "table_scope": "DE",
                "treatment_type": ["light"],
                "background_factors": None,
                "is_time_course": False,
            }},
        )
        result = fisher_ora(inputs, t2g, min_gene_set_size=0)
        # Merge cluster metadata into results df to simulate what pathway_enrichment does
        if not result.results.empty:
            md_df = pd.DataFrame.from_dict(
                inputs.cluster_metadata, orient="index"
            ).reset_index().rename(columns={"index": "cluster"})
            result.results = result.results.merge(md_df, on="cluster", how="left")
        result.kind = "pathway"
        result.params = {"pvalue_cutoff": 0.05}
        env = result.to_envelope(summary=True)
        assert env["results"] == []
        assert env["returned"] == 0
        assert "by_experiment" in env
        assert "total_matching" in env

    def test_envelope_pagination(self):
        from multiomics_explorer.analysis.enrichment import EnrichmentInputs, fisher_ora
        import pandas as pd

        t2g = pd.DataFrame([
            {"term_id": "GO:0001", "term_name": "transport", "locus_tag": "g1"},
            {"term_id": "GO:0001", "term_name": "transport", "locus_tag": "g2"},
        ])
        inputs = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={"exp1__up": ["g1"]},
            background={"exp1__up": ["g1", "g2", "g3"]},
            cluster_metadata={"exp1__up": {
                "experiment_id": "exp1",
                "omics_type": "transcriptomics",
                "direction": "up",
                "table_scope": "DE",
                "treatment_type": ["light"],
                "background_factors": None,
                "is_time_course": False,
            }},
        )
        result = fisher_ora(inputs, t2g, min_gene_set_size=0)
        # Merge cluster metadata into results df to simulate what pathway_enrichment does
        if not result.results.empty:
            md_df = pd.DataFrame.from_dict(
                inputs.cluster_metadata, orient="index"
            ).reset_index().rename(columns={"index": "cluster"})
            result.results = result.results.merge(md_df, on="cluster", how="left")
        result.kind = "pathway"
        result.params = {"pvalue_cutoff": 0.05}
        total = len(result.results)
        env = result.to_envelope(limit=1, offset=0)
        assert env["returned"] == 1
        assert env["truncated"] is (total > 1)


class TestToEnvelopeIncludeNonsignificant:
    """llm-review 2b.2 Task 2 (+ follow-up fix): `include_nonsignificant=False`
    (the MCP default) filters rows to `p_adjust < pvalue_cutoff` before the
    offset/limit slice, and `total_matching` counts that pageable subset —
    `== n_significant` when False, the full row count when True (default) —
    so an empty `results` page always implies `total_matching == 0` (the
    repo-wide empty-layer invariant `assert_empty_layer_shape` checks).
    `n_significant` and every other `generate_summary()` aggregate always
    read the full, un-mutated `self.results` frame regardless of the flag.
    """

    @staticmethod
    def _build(params):
        from multiomics_explorer.analysis.enrichment import (
            EnrichmentInputs, EnrichmentResult,
        )
        import pandas as pd

        df = pd.DataFrame([
            {"cluster": "c1", "term_id": "T1", "term_name": "Term1", "p_adjust": 0.01},
            {"cluster": "c1", "term_id": "T2", "term_name": "Term2", "p_adjust": 0.04},
            {"cluster": "c1", "term_id": "T3", "term_name": "Term3", "p_adjust": 0.5},
        ])
        inputs = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={"c1": ["g1"], "c2": ["g2"]},
            background={"c1": ["g1", "g2"], "c2": ["g1", "g2"]},
            cluster_metadata={
                "c1": {"cluster_id": "gc:1", "cluster_name": "c1", "member_count": 1},
                "c2": {"cluster_id": "gc:2", "cluster_name": "c2", "member_count": 1},
            },
        )
        return EnrichmentResult(
            kind="cluster", organism_name="MED4", ontology="go", level=1,
            results=df, inputs=inputs, term2gene=pd.DataFrame(),
            params=params,
        )

    def test_false_filters_rows_before_pagination(self):
        result = self._build({"pvalue_cutoff": 0.05, "include_nonsignificant": False})
        env = result.to_envelope()
        assert env["returned"] == 2
        assert len(env["results"]) == 2
        assert {r["term_id"] for r in env["results"]} == {"T1", "T2"}

    def test_false_total_matching_equals_n_significant(self):
        """Controller ruling (llm-review 2b.2 follow-up): total_matching
        counts the pageable rows under the active filter, so when
        include_nonsignificant=False it equals n_significant, not the raw
        3-row test count — an empty results page must never pair with a
        nonzero total_matching."""
        n_tests = 3
        result = self._build({"pvalue_cutoff": 0.05, "include_nonsignificant": False})
        env = result.to_envelope()
        assert env["n_significant"] == 2
        assert env["total_matching"] == env["n_significant"]
        assert env["total_matching"] != n_tests

    def test_default_true_returns_all_rows(self):
        n_tests = 3
        result = self._build({"pvalue_cutoff": 0.05})
        env = result.to_envelope()
        assert env["returned"] == n_tests
        assert env["total_matching"] == n_tests
        assert env["n_significant"] == 2

    def test_false_pagination_uses_filtered_total(self):
        result = self._build({"pvalue_cutoff": 0.05, "include_nonsignificant": False})
        env = result.to_envelope(limit=1, offset=0)
        assert env["returned"] == 1
        assert env["truncated"] is True  # 2 significant rows, only 1 returned

    def test_false_zero_significant_cluster_leaves_by_cluster_unaffected(self):
        """A cluster with zero significant rows contributes no rows to the
        filtered envelope, but `by_cluster` (from generate_summary, computed
        on the unfiltered frame) still reports it with significant_terms=0 —
        it is not silently dropped from the aggregate."""
        from multiomics_explorer.analysis.enrichment import (
            EnrichmentInputs, EnrichmentResult,
        )
        import pandas as pd

        df = pd.DataFrame([
            {"cluster": "c1", "term_id": "T1", "term_name": "Term1", "p_adjust": 0.01},
            {"cluster": "c2", "term_id": "T2", "term_name": "Term2", "p_adjust": 0.9},
        ])
        inputs = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={"c1": ["g1"], "c2": ["g2"]},
            background={"c1": ["g1", "g2"], "c2": ["g1", "g2"]},
            cluster_metadata={
                "c1": {"cluster_id": "gc:1", "cluster_name": "c1", "member_count": 1},
                "c2": {"cluster_id": "gc:2", "cluster_name": "c2", "member_count": 1},
            },
        )
        result = EnrichmentResult(
            kind="cluster", organism_name="MED4", ontology="go", level=1,
            results=df, inputs=inputs, term2gene=pd.DataFrame(),
            params={"pvalue_cutoff": 0.05, "include_nonsignificant": False},
        )
        env = result.to_envelope()
        assert len(env["results"]) == 1
        assert env["results"][0]["cluster"] == "c1"
        by_cluster = {row["cluster_name"]: row for row in env["by_cluster"]}
        assert by_cluster["c2"]["significant_terms"] == 0


class TestToEnvelopeBreakdownCaps:
    """llm-review 2b.2 Task 4: `by_experiment` on the pathway-kind envelope
    is capped to 10 entries on detail calls (with a sparse
    `by_experiment_truncated=True` flag) and returned in full on
    `summary=True`. `top_pathways_by_padj` is different (llm-review 2b final
    review, I1): it is a genuine top-10 in BOTH modes, with no `_truncated`
    companion key — `summary=True` does not expand it.
    `cluster_enrichment` (kind='cluster') doesn't carry either key, so it's
    unaffected — no test needed there."""

    @staticmethod
    def _build_pathway_result(n=12):
        import pandas as pd
        from multiomics_explorer.analysis.enrichment import (
            EnrichmentInputs, EnrichmentResult,
        )

        rows = []
        cluster_metadata = {}
        gene_sets = {}
        background = {}
        for i in range(n):
            cluster = f"exp{i:02d}__up"
            exp_id = f"EXP{i:02d}"
            # First 10 experiments significant (ascending p_adjust so exp00
            # is the most significant / "top" pathway); last 2 are not —
            # exercises both the by_experiment n_significant-desc sort and
            # the top_pathways_by_padj ascending-p_adjust ranking together.
            p_adjust = 0.001 * (i + 1) if i < 10 else 0.9
            rows.append({
                "cluster": cluster, "term_id": f"go:{i:04d}",
                "term_name": f"term{i}", "p_adjust": p_adjust,
                "direction": "up", "omics_type": "transcriptomics",
                "experiment_id": exp_id,
            })
            cluster_metadata[cluster] = {
                "experiment_id": exp_id, "name": f"Experiment {i}",
                "omics_type": "transcriptomics", "table_scope": "DE",
                "treatment_type": ["nitrogen"], "background_factors": None,
                "is_time_course": False,
            }
            gene_sets[cluster] = ["g1"]
            background[cluster] = ["g1", "g2", "g3"]

        df = pd.DataFrame(rows)
        inputs = EnrichmentInputs(
            organism_name="MED4", gene_sets=gene_sets, background=background,
            cluster_metadata=cluster_metadata,
        )
        return EnrichmentResult(
            kind="pathway", organism_name="MED4", ontology="go", level=1,
            results=df, inputs=inputs,
            term2gene=pd.DataFrame(columns=["term_id", "term_name", "locus_tag"]),
            params={"pvalue_cutoff": 0.05},
        )

    def test_top_pathways_by_padj_capped_on_detail_call(self):
        result = self._build_pathway_result(12)
        env = result.to_envelope(limit=0)
        assert len(env["top_pathways_by_padj"]) == 10
        assert "top_pathways_by_padj_truncated" not in env
        # Most significant (lowest p_adjust) survives the cap.
        assert env["top_pathways_by_padj"][0]["term_id"] == "go:0000"

    def test_top_pathways_by_padj_still_capped_on_summary_true(self):
        """I1 (llm-review 2b final review): unlike `by_experiment`,
        `top_pathways_by_padj` is a genuine top-10 in BOTH modes —
        `summary=True` must NOT expand it to the full ranked frame."""
        result = self._build_pathway_result(12)
        env = result.to_envelope(summary=True)
        assert len(env["top_pathways_by_padj"]) <= 10
        assert len(env["top_pathways_by_padj"]) == 10
        assert "top_pathways_by_padj_truncated" not in env
        assert env["top_pathways_by_padj"][0]["term_id"] == "go:0000"

    def test_by_experiment_capped_and_sorted_desc_by_n_significant(self):
        result = self._build_pathway_result(12)
        env = result.to_envelope(limit=0)
        assert len(env["by_experiment"]) == 10
        assert env["by_experiment_truncated"] is True
        # The 10 significant experiments (n_significant=1) survive the cap
        # over the 2 non-significant ones (n_significant=0); tie broken by
        # experiment_id ascending.
        ids = [e["experiment_id"] for e in env["by_experiment"]]
        assert ids == [f"EXP{i:02d}" for i in range(10)]
        assert all(e["n_significant"] == 1 for e in env["by_experiment"])

    def test_by_experiment_full_list_on_summary_true(self):
        result = self._build_pathway_result(12)
        env = result.to_envelope(summary=True)
        assert len(env["by_experiment"]) == 12
        assert "by_experiment_truncated" not in env

    def test_short_lists_untouched_no_truncated_keys(self):
        """5 experiments — under the cap on both keys."""
        result = self._build_pathway_result(5)
        env = result.to_envelope(limit=0)
        assert len(env["by_experiment"]) == 5
        assert len(env["top_pathways_by_padj"]) == 5
        assert "by_experiment_truncated" not in env
        assert "top_pathways_by_padj_truncated" not in env


class TestEnrichmentResultWarnings:
    """`warnings` is the envelope convention (always present, [] when
    clean); EnrichmentResult exposes it as an attribute too."""

    def _build(self, warnings=None):
        from multiomics_explorer.analysis.enrichment import (
            EnrichmentInputs, EnrichmentResult,
        )
        inputs = EnrichmentInputs(
            organism_name="MED4", gene_sets={"c1": ["g1"]},
            background={"c1": ["g1", "g2"]},
            cluster_metadata={"c1": {}},
            warnings=warnings or [],
        )
        return EnrichmentResult(
            kind="cluster", organism_name="MED4", ontology="go", level=1,
            results=pd.DataFrame(), inputs=inputs, term2gene=pd.DataFrame(),
        )

    def test_warnings_attribute_matches_envelope(self):
        r = self._build(["caveat: exp1 has data caveats"])
        assert r.warnings == ["caveat: exp1 has data caveats"]
        assert r.to_envelope()["warnings"] == r.warnings

    def test_warnings_empty_when_clean(self):
        assert self._build().warnings == []


# ---------------------------------------------------------------------------
# gene_set_enrichment spec § A / B / D — kind="gene_set", per-test
# `background_mode`, envelope `by_background_mode`,
# EnrichmentExplanation.p_adjust_across.
# ---------------------------------------------------------------------------

_GSE_DE_KEYS = (
    "no_expression", "not_found_experiments", "by_experiment",
    "by_direction", "by_omics_type", "cluster_summary",
    "top_clusters_by_min_padj", "top_pathways_by_padj",
)


def _gse_result(kind="gene_set", modes=("table_scope", "organism")):
    """Two DE clusters (one per background mode), one custom set 'hli'."""
    from multiomics_explorer.analysis.enrichment import (
        EnrichmentInputs, fisher_ora,
    )
    t2g = pd.DataFrame([
        {"term_id": "hli", "term_name": "hli", "locus_tag": g,
         "gene_name": None, "product": None}
        for g in ("g1", "g2", "g3")
    ])
    clusters = ["exp1|T0|up", "exp2|T0|up"]
    md = {}
    for c, mode in zip(clusters, modes):
        md[c] = {
            "experiment_id": c.split("|")[0], "timepoint": "T0",
            "direction": "up", "omics_type": "RNASEQ",
            "table_scope": ("all_detected_genes" if mode == "table_scope"
                            else "significant_only"),
            "treatment_type": ["light"], "background_factors": [],
            "is_time_course": False, "background_mode": mode,
        }
    inputs = EnrichmentInputs(
        organism_name="MED4",
        gene_sets={c: ["g1", "g2", "g9"] for c in clusters},
        background={c: [f"g{i}" for i in range(1, 11)] for c in clusters},
        cluster_metadata=md,
    )
    result = fisher_ora(inputs, t2g, min_gene_set_size=0)
    md_df = pd.DataFrame.from_dict(
        inputs.cluster_metadata, orient="index"
    ).reset_index().rename(columns={"index": "cluster"})
    result.results = result.results.merge(md_df, on="cluster", how="left")
    result.kind = kind
    result.ontology = None
    result.level = None
    result.params = {"pvalue_cutoff": 0.05, "background_mode": "auto",
                     "p_adjust_across": "tables"}
    return result


class TestGeneSetKind:
    def test_explanation_accepts_gene_set_kind(self):
        from multiomics_explorer import EnrichmentExplanation
        exp = EnrichmentExplanation(
            cluster="exp1|T0|up", term_id="hli", term_name="hli",
            cluster_kind="gene_set",
            cluster_metadata={"experiment_id": "exp1"},
            count=2, n_foreground=3, bg_count=3, n_background=10,
            gene_ratio="2/3", bg_ratio="3/10",
            fold_enrichment=2.2, rich_factor=0.67,
            pvalue=0.05, p_adjust=0.1,
            rank_in_cluster=1, n_terms_in_cluster=1,
            overlap_genes=[], background_genes=[],
        )
        assert exp.cluster_kind == "gene_set"

    def test_explain_on_gene_set_result(self):
        result = _gse_result()
        exp = result.explain("exp1|T0|up", "hli")
        assert exp.cluster_kind == "gene_set"

    def test_gene_set_narrative_matches_pathway_kind(self):
        """The DE narrative (experiment / direction / timepoint) — not the
        clustering-analysis one."""
        exp = _gse_result().explain("exp1|T0|up", "hli")
        md = exp._repr_markdown_()
        assert "experiment exp1" in md
        assert "up-regulated" in md
        assert "at T0" in md

    def test_to_envelope_gene_set_has_de_keys(self):
        env = _gse_result().to_envelope()
        for key in _GSE_DE_KEYS:
            assert key in env, key
        for key in ("by_cluster", "by_term", "analysis_id", "clusters_tested"):
            assert key not in env, key

    def test_generate_summary_gene_set_by_experiment(self):
        summary = _gse_result().generate_summary()
        exps = {e["experiment_id"] for e in summary["by_experiment"]}
        assert exps == {"exp1", "exp2"}

    def test_gene_set_identity(self):
        env = _gse_result().to_envelope()
        assert env["ontology"] is None
        assert env["level"] is None

    def test_accessors_work_on_gene_set(self):
        result = _gse_result()
        assert [g.locus_tag for g in result.overlap_genes("exp1|T0|up", "hli")] \
            == ["g1", "g2"]
        assert len(result.background_genes("exp1|T0|up", "hli")) == 3
        frame = result.to_compare_cluster_frame()
        assert set(frame["ID"]) == {"hli"}


class TestByBackgroundMode:
    """Envelope `by_background_mode` = tests per background mode used."""

    @pytest.mark.parametrize("kind", ["pathway", "gene_set", "cluster"])
    def test_envelope_has_by_background_mode(self, kind):
        env = _gse_result(kind=kind).to_envelope()
        assert "by_background_mode" in env

    def test_by_background_mode_names_modes_used(self):
        env = _gse_result(modes=("table_scope", "organism")).to_envelope()
        text = repr(env["by_background_mode"])
        assert "table_scope" in text
        assert "organism" in text

    def test_by_background_mode_single_mode(self):
        env = _gse_result(modes=("organism", "organism")).to_envelope()
        text = repr(env["by_background_mode"])
        assert "organism" in text
        assert "table_scope" not in text

    def test_by_background_mode_in_summary_mode(self):
        env = _gse_result().to_envelope(summary=True)
        assert "by_background_mode" in env
        assert env["results"] == []


class TestExplanationPAdjustAcross:
    _BASE = dict(
        cluster="exp1|T0|up", term_id="hli", term_name="hli",
        cluster_kind="pathway",
        cluster_metadata={"experiment_id": "exp1", "direction": "up"},
        count=2, n_foreground=3, bg_count=3, n_background=10,
        gene_ratio="2/3", bg_ratio="3/10",
        fold_enrichment=2.2, rich_factor=0.67,
        pvalue=0.05, p_adjust=0.1,
        rank_in_cluster=1, n_terms_in_cluster=1,
        overlap_genes=[], background_genes=[],
    )

    def test_field_declared_with_description(self):
        from multiomics_explorer import EnrichmentExplanation
        assert "p_adjust_across" in EnrichmentExplanation.model_fields
        assert EnrichmentExplanation.model_fields["p_adjust_across"].description

    def test_defaults_to_terms(self):
        from multiomics_explorer import EnrichmentExplanation
        assert EnrichmentExplanation(**self._BASE).p_adjust_across == "terms"

    def test_accepts_tables(self):
        from multiomics_explorer import EnrichmentExplanation
        exp = EnrichmentExplanation(**self._BASE, p_adjust_across="tables")
        assert exp.p_adjust_across == "tables"

    def test_p_adjust_description_not_cluster_only(self):
        """Under 'tables' the family is not 'this cluster's tests'."""
        from multiomics_explorer import EnrichmentExplanation
        desc = EnrichmentExplanation.model_fields["p_adjust"].description
        assert "within this cluster's tests" not in desc

    def test_narrative_names_correction_family(self):
        from multiomics_explorer import EnrichmentExplanation
        md_terms = EnrichmentExplanation(
            **self._BASE, p_adjust_across="terms")._repr_markdown_()
        md_tables = EnrichmentExplanation(
            **self._BASE, p_adjust_across="tables")._repr_markdown_()
        assert md_terms != md_tables

    def test_explain_reads_p_adjust_across_from_params(self):
        result = _gse_result()  # params p_adjust_across='tables'
        assert result.explain("exp1|T0|up", "hli").p_adjust_across == "tables"
