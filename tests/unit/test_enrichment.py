"""Unit tests for multiomics_explorer.analysis.enrichment."""
from __future__ import annotations

import pytest


class TestEnrichmentInputs:
    def test_importable_from_top_level(self):
        from multiomics_explorer import EnrichmentInputs
        assert EnrichmentInputs is not None

    def test_construct_with_required_fields(self):
        from multiomics_explorer import EnrichmentInputs
        obj = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={"exp1|T0|up": ["PMM0001"]},
            background={"exp1|T0|up": ["PMM0001", "PMM0002"]},
            cluster_metadata={"exp1|T0|up": {"experiment_id": "exp1"}},
        )
        assert obj.organism_name == "MED4"
        assert obj.not_found == []
        assert obj.not_matched == []
        assert obj.no_expression == []

    def test_buckets_accept_explicit_values(self):
        from multiomics_explorer import EnrichmentInputs
        obj = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={},
            background={},
            cluster_metadata={},
            not_found=["missing_exp"],
            not_matched=["wrong_org_exp"],
            no_expression=["empty_de_exp"],
        )
        assert obj.not_found == ["missing_exp"]
        assert obj.not_matched == ["wrong_org_exp"]
        assert obj.no_expression == ["empty_de_exp"]

    def test_gene_stats_default_empty(self):
        from multiomics_explorer import EnrichmentInputs
        obj = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={}, background={}, cluster_metadata={},
        )
        assert obj.gene_stats == {}

    def test_gene_stats_populated(self):
        from multiomics_explorer import EnrichmentInputs, DEStats
        inputs = EnrichmentInputs(
            organism_name="MED4",
            gene_sets={"c1": ["PMM0001"]},
            background={"c1": ["PMM0001"]},
            cluster_metadata={"c1": {}},
            gene_stats={
                "c1": {
                    "PMM0001": DEStats(
                        log2fc=1.5, padj=0.01, direction="up", significant=True,
                    ),
                },
            },
        )
        assert inputs.gene_stats["c1"]["PMM0001"].log2fc == 1.5


import math
import pandas as pd


class TestFisherOra:
    @staticmethod
    def _term2gene_simple():
        """One pathway P with 3 members, one pathway Q with 6 members."""
        rows = [
            {"term_id": "P", "term_name": "Pathway P", "locus_tag": "g1"},
            {"term_id": "P", "term_name": "Pathway P", "locus_tag": "g2"},
            {"term_id": "P", "term_name": "Pathway P", "locus_tag": "g3"},
            {"term_id": "Q", "term_name": "Pathway Q", "locus_tag": "g4"},
            {"term_id": "Q", "term_name": "Pathway Q", "locus_tag": "g5"},
            {"term_id": "Q", "term_name": "Pathway Q", "locus_tag": "g6"},
            {"term_id": "Q", "term_name": "Pathway Q", "locus_tag": "g7"},
            {"term_id": "Q", "term_name": "Pathway Q", "locus_tag": "g8"},
            {"term_id": "Q", "term_name": "Pathway Q", "locus_tag": "g9"},
        ]
        return pd.DataFrame(rows)

    def test_missing_required_columns_raises(self):
        from multiomics_explorer import fisher_ora, EnrichmentInputs
        bad = pd.DataFrame([{"term_id": "P", "locus_tag": "g1"}])  # no term_name
        inputs = EnrichmentInputs(
            organism_name="test",
            gene_sets={"c1": ["g1"]},
            background={"c1": ["g1", "g2"]},
            cluster_metadata={"c1": {}},
        )
        with pytest.raises(ValueError, match="term_name"):
            fisher_ora(inputs, bad)

    def test_extra_columns_pass_through(self):
        from multiomics_explorer import fisher_ora, EnrichmentInputs
        t2g = self._term2gene_simple().assign(level=1, extra="x")
        inputs = EnrichmentInputs(
            organism_name="test",
            gene_sets={"c1": ["g1", "g2"]},
            background={"c1": ["g1", "g2", "g3", "g4", "g5", "g6", "g7", "g8", "g9", "g10"]},
            cluster_metadata={"c1": {}},
        )
        result = fisher_ora(inputs, t2g)
        df = result.results
        assert "level" in df.columns
        assert "extra" in df.columns

    def test_edge_columns_do_not_pass_through(self):
        """Passthrough takes the term's FIRST gene row. An edge fact (the
        trust axes, call_class, native detail) belongs to that one gene's
        annotation, so labelling the whole term with it would be a lie."""
        from multiomics_explorer import fisher_ora, EnrichmentInputs
        t2g = self._term2gene_simple().assign(
            gene_category="Transport", evidence="curated", tier=1,
            sources=[["tcdb"]] * 9, evidence_score=1.0,
            call_class="peptidase", tcdb_gate="direct", tcdb_calls=[["eggnog"]] * 9,
            localization_score=9.9, interpro_type="DOMAIN",
        )
        inputs = EnrichmentInputs(
            organism_name="test",
            gene_sets={"c1": ["g1", "g2"]},
            background={"c1": [f"g{i}" for i in range(1, 10)] + ["g10"]},
            cluster_metadata={"c1": {}},
        )
        df = fisher_ora(inputs, t2g).results
        for col in ("evidence", "sources", "evidence_score", "tier",
                    "call_class", "tcdb_gate", "tcdb_calls",
                    "localization_score"):
            assert col not in df.columns, col
        # Term-side context still flows: interpro_type is a property of the
        # term itself.
        assert "interpro_type" in df.columns

    def test_gene_columns_do_not_pass_through(self):
        """gene_name / product / gene_category describe the term's first
        member gene, not the term (backlog 2e.5)."""
        from multiomics_explorer import fisher_ora, EnrichmentInputs
        t2g = self._term2gene_simple().assign(
            gene_name="psbA", product="D1 protein", gene_category="Photosynthesis",
            level=1,
        )
        inputs = EnrichmentInputs(
            organism_name="test",
            gene_sets={"c1": ["g1", "g2"]},
            background={"c1": [f"g{i}" for i in range(1, 10)] + ["g10"]},
            cluster_metadata={"c1": {}},
        )
        result = fisher_ora(inputs, t2g)
        for col in ("gene_name", "product", "gene_category"):
            assert col not in result.results.columns, col
        assert "level" in result.results.columns
        # still available to the gene accessors via term2gene
        assert "gene_name" in result.term2gene.columns

    def test_basic_enrichment_math(self):
        """A pathway enriched with 2/2 DE hits out of 3 members in a 10-gene background."""
        from multiomics_explorer import fisher_ora, EnrichmentInputs
        t2g = self._term2gene_simple()
        # Background has all 9 pathway members + 11 others = 20 genes.
        bg = ["g1", "g2", "g3", "g4", "g5", "g6", "g7", "g8", "g9"] + [f"x{i}" for i in range(11)]
        inputs = EnrichmentInputs(
            organism_name="test",
            gene_sets={"c1": ["g1", "g2"]},
            background={"c1": bg},
            cluster_metadata={"c1": {}},
        )
        result = fisher_ora(inputs, t2g, min_gene_set_size=0)
        df = result.results
        # Two pathways: P (size 3, 2 hits); Q (size 6, 0 hits).
        assert set(df["term_id"]) == {"P", "Q"}
        p_row = df[df["term_id"] == "P"].iloc[0]
        assert p_row["count"] == 2
        assert p_row["bg_count"] == 3
        assert p_row["gene_ratio"] == "2/2"
        assert p_row["bg_ratio"] == "3/20"
        assert p_row["cluster"] == "c1"
        # Fisher's exact one-sided reference for [[2, 0], [1, 17]]:
        # scipy.stats.fisher_exact(..., alternative='greater')
        import scipy.stats as stats
        expected_p = stats.fisher_exact([[2, 0], [1, 17]], alternative="greater").pvalue
        assert math.isclose(p_row["pvalue"], expected_p, rel_tol=1e-9)

    def test_per_cluster_M_filter(self):
        """A pathway is tested in cluster A (M=3 >= min=3) but filtered in cluster B (M=1)."""
        from multiomics_explorer import fisher_ora, EnrichmentInputs
        t2g = self._term2gene_simple()
        bg_a = ["g1", "g2", "g3"] + [f"x{i}" for i in range(10)]
        bg_b = ["g1"] + [f"y{i}" for i in range(10)]  # only g1 is a P member in bg_b
        inputs = EnrichmentInputs(
            organism_name="test",
            gene_sets={"A": ["g1"], "B": ["g1"]},
            background={"A": bg_a, "B": bg_b},
            cluster_metadata={"A": {}, "B": {}},
        )
        result = fisher_ora(inputs, t2g, min_gene_set_size=3, max_gene_set_size=None)
        df = result.results
        p_clusters = set(df[df["term_id"] == "P"]["cluster"])
        assert "A" in p_clusters
        assert "B" not in p_clusters  # M=1 < min=3 for cluster B

    def test_bh_per_cluster(self):
        """BH correction is within cluster, not across clusters."""
        from multiomics_explorer import fisher_ora, EnrichmentInputs
        import statsmodels.stats.multitest as mt
        t2g = self._term2gene_simple()
        bg = ["g1", "g2", "g3", "g4", "g5", "g6", "g7", "g8", "g9"] + [f"x{i}" for i in range(11)]
        inputs = EnrichmentInputs(
            organism_name="test",
            gene_sets={"c1": ["g1", "g2"], "c2": ["g5", "g6"]},
            background={"c1": bg, "c2": bg},
            cluster_metadata={"c1": {}, "c2": {}},
        )
        result = fisher_ora(inputs, t2g, min_gene_set_size=0)
        df = result.results
        for cluster in ("c1", "c2"):
            sub = df[df["cluster"] == cluster].sort_values("term_id")
            pvals = sub["pvalue"].tolist()
            expected = mt.multipletests(pvals, method="fdr_bh")[1]
            assert list(sub["p_adjust"]) == pytest.approx(list(expected))

    def test_global_sort_by_padj(self):
        """Output rows globally sorted by p_adjust asc, tie-break cluster then term_id."""
        from multiomics_explorer import fisher_ora, EnrichmentInputs
        t2g = self._term2gene_simple()
        bg = ["g1", "g2", "g3", "g4", "g5", "g6", "g7", "g8", "g9"] + [f"x{i}" for i in range(11)]
        inputs = EnrichmentInputs(
            organism_name="test",
            gene_sets={"c2": ["g1"], "c1": ["g4", "g5", "g6", "g7"]},
            background={"c2": bg, "c1": bg},
            cluster_metadata={"c2": {}, "c1": {}},
        )
        result = fisher_ora(inputs, t2g, min_gene_set_size=0)
        df = result.results
        padjs = df["p_adjust"].tolist()
        assert padjs == sorted(padjs)

    def test_max_gene_set_size_none_disables_upper_bound(self):
        from multiomics_explorer import fisher_ora, EnrichmentInputs
        t2g = self._term2gene_simple()
        bg = ["g1", "g2", "g3", "g4", "g5", "g6", "g7", "g8", "g9"]
        inputs = EnrichmentInputs(
            organism_name="test",
            gene_sets={"c1": ["g4"]},
            background={"c1": bg},
            cluster_metadata={"c1": {}},
        )
        result = fisher_ora(inputs, t2g, min_gene_set_size=0, max_gene_set_size=None)
        df = result.results
        assert "Q" in set(df["term_id"])

    def test_fold_enrichment_rich_factor_computed(self):
        from multiomics_explorer import fisher_ora, EnrichmentInputs
        t2g = self._term2gene_simple()
        bg = ["g1", "g2", "g3"] + [f"x{i}" for i in range(17)]
        inputs = EnrichmentInputs(
            organism_name="test",
            gene_sets={"c1": ["g1", "g2"]},
            background={"c1": bg},
            cluster_metadata={"c1": {}},
        )
        result = fisher_ora(inputs, t2g, min_gene_set_size=0)
        df = result.results
        p_row = df[df["term_id"] == "P"].iloc[0]
        assert math.isclose(p_row["rich_factor"], 2 / 3, rel_tol=1e-9)
        assert math.isclose(p_row["fold_enrichment"], (2 / 2) / (3 / 20), rel_tol=1e-9)




class TestSignedEnrichmentScore:
    def test_importable_from_top_level(self):
        from multiomics_explorer import signed_enrichment_score
        assert signed_enrichment_score is not None

    def test_both_directions_dominant_wins(self):
        """Up and down both significant — sign from smaller p_adjust wins."""
        from multiomics_explorer import signed_enrichment_score
        df = pd.DataFrame([
            {"cluster": "exp1|T0|up",   "direction": "up",   "term_id": "P", "p_adjust": 1e-8},
            {"cluster": "exp1|T0|down", "direction": "down", "term_id": "P", "p_adjust": 1e-3},
        ])
        out = signed_enrichment_score(df)
        assert len(out) == 1
        row = out.iloc[0]
        assert row["signed_score"] == pytest.approx(-math.log10(1e-8))
        assert row["term_id"] == "P"

    def test_down_only(self):
        from multiomics_explorer import signed_enrichment_score
        df = pd.DataFrame([
            {"cluster": "exp1|T0|down", "direction": "down", "term_id": "Q", "p_adjust": 1e-4},
        ])
        out = signed_enrichment_score(df)
        assert len(out) == 1
        assert out.iloc[0]["signed_score"] == pytest.approx(math.log10(1e-4))

    def test_up_only(self):
        from multiomics_explorer import signed_enrichment_score
        df = pd.DataFrame([
            {"cluster": "exp1|T0|up", "direction": "up", "term_id": "R", "p_adjust": 1e-5},
        ])
        out = signed_enrichment_score(df)
        assert out.iloc[0]["signed_score"] == pytest.approx(-math.log10(1e-5))

    def test_multiple_clusters_preserved(self):
        """Different (exp, tp) pairs stay as separate rows per pathway."""
        from multiomics_explorer import signed_enrichment_score
        df = pd.DataFrame([
            {"cluster": "exp1|T0|up", "direction": "up", "term_id": "P", "p_adjust": 1e-2},
            {"cluster": "exp2|T0|up", "direction": "up", "term_id": "P", "p_adjust": 1e-3},
        ])
        out = signed_enrichment_score(df)
        assert len(out) == 2
        assert set(out["cluster_stem"]) == {"exp1|T0", "exp2|T0"}




class TestDeEnrichmentInputs:
    @pytest.fixture(autouse=True)
    def _stub_list_experiments(self, monkeypatch):
        """Default stub: no experiment-metadata rows.

        DE-row fallback values (already supplied inline by most tests in
        this class) still populate cluster_metadata in that case. Tests
        that care about the merge override this stub explicitly.
        """
        import multiomics_explorer.analysis.enrichment as enr
        monkeypatch.setattr(enr, "_call_list_experiments", lambda **_: {"results": []})

    def test_importable_from_top_level(self):
        from multiomics_explorer import de_enrichment_inputs
        assert de_enrichment_inputs is not None

    def test_metadata_merged_from_list_experiments(self, monkeypatch):
        """The five metadata columns (name, omics_type, table_scope,
        background_factors, is_time_course) come from list_experiments, not
        the DE rows (which — at compact verbosity — never carry them)."""
        from multiomics_explorer import de_enrichment_inputs
        de_result = {
            "organism_name": "MED4",
            "results": [
                {"locus_tag": "PMM0001", "experiment_id": "exp1",
                 "timepoint": "T0", "direction": "up", "significant": True},
            ],
            "not_found": [], "no_expression": [],
        }
        exp_meta_result = {
            "results": [
                {"experiment_id": "exp1", "experiment_name": "X",
                 "omics_type": "proteomics",
                 "table_scope": "all_detected_genes",
                 "background_factors": ["axenic"],
                 "is_time_course": False},
            ],
        }
        import multiomics_explorer.analysis.enrichment as enr
        monkeypatch.setattr(enr, "_call_de", lambda **_: de_result)
        monkeypatch.setattr(enr, "_call_list_experiments", lambda **_: exp_meta_result)

        out = de_enrichment_inputs(experiment_ids=["exp1"], organism="MED4")
        cluster = next(c for c in out.cluster_metadata if c.startswith("exp1|"))
        md = out.cluster_metadata[cluster]
        assert md["name"] == "X"
        assert md["omics_type"] == "proteomics"
        assert md["table_scope"] == "all_detected_genes"
        assert md["background_factors"] == ["axenic"]
        assert md["is_time_course"] is False

    def test_partition_into_clusters(self, monkeypatch):
        from multiomics_explorer import de_enrichment_inputs
        de_result = {
            "organism_name": "MED4",
            "results": [
                {"locus_tag": "PMM0001", "experiment_id": "exp1",
                 "timepoint": "T0", "timepoint_hours": 24.0, "timepoint_order": 1,
                 "direction": "up", "significant": True,
                 "omics_type": "transcriptomics",
                 "table_scope": "rna_all",
                 "treatment_type": ["N_stress"],
                 "background_factors": None,
                 "is_time_course": True,
                 "experiment_name": "exp1_name"},
                {"locus_tag": "PMM0002", "experiment_id": "exp1",
                 "timepoint": "T0", "timepoint_hours": 24.0, "timepoint_order": 1,
                 "direction": "down", "significant": True,
                 "omics_type": "transcriptomics",
                 "table_scope": "rna_all",
                 "treatment_type": ["N_stress"],
                 "background_factors": None,
                 "is_time_course": True,
                 "experiment_name": "exp1_name"},
            ],
            "not_found": [],
            "no_expression": [],
        }
        import multiomics_explorer.analysis.enrichment as enr
        monkeypatch.setattr(enr, "_call_de", lambda **_: de_result)

        out = de_enrichment_inputs(
            experiment_ids=["exp1"],
            organism="MED4",
            direction="both",
            significant_only=True,
        )
        assert out.organism_name == "MED4"
        assert set(out.gene_sets.keys()) == {"exp1|T0|up", "exp1|T0|down"}
        assert out.gene_sets["exp1|T0|up"] == ["PMM0001"]
        assert out.gene_sets["exp1|T0|down"] == ["PMM0002"]
        md = out.cluster_metadata["exp1|T0|up"]
        assert md["experiment_id"] == "exp1"
        assert md["timepoint_hours"] == 24.0
        assert md["omics_type"] == "transcriptomics"
        assert md["treatment_type"] == ["N_stress"]

    def test_nan_timepoint_bucketed_as_NA(self, monkeypatch):
        from multiomics_explorer import de_enrichment_inputs
        de_result = {
            "organism_name": "MED4",
            "results": [
                {"locus_tag": "PMM0001", "experiment_id": "exp1",
                 "timepoint": None, "timepoint_hours": math.nan, "timepoint_order": None,
                 "direction": "up", "significant": True,
                 "omics_type": "transcriptomics", "table_scope": "rna_all",
                 "treatment_type": ["cyanate"], "background_factors": None,
                 "is_time_course": False, "experiment_name": "steglich"},
            ],
            "not_found": [], "no_expression": [],
        }
        import multiomics_explorer.analysis.enrichment as enr
        monkeypatch.setattr(enr, "_call_de", lambda **_: de_result)
        out = de_enrichment_inputs(
            experiment_ids=["exp1"], organism="MED4",
        )
        assert "exp1|NA|up" in out.gene_sets

    def test_buckets_populated_from_de(self, monkeypatch):
        from multiomics_explorer import de_enrichment_inputs
        de_result = {
            "organism_name": "MED4",
            "results": [],
            "not_found": ["missing_exp"],
            "no_expression": ["empty_de_exp"],
        }
        import multiomics_explorer.analysis.enrichment as enr
        monkeypatch.setattr(enr, "_call_de", lambda **_: de_result)
        out = de_enrichment_inputs(
            experiment_ids=["missing_exp", "empty_de_exp"], organism="MED4",
        )
        assert out.not_found == ["missing_exp"]
        assert out.no_expression == ["empty_de_exp"]

    def test_timepoint_filter_applied(self, monkeypatch):
        from multiomics_explorer import de_enrichment_inputs
        de_result = {
            "organism_name": "MED4",
            "results": [
                {"locus_tag": "PMM0001", "experiment_id": "exp1",
                 "timepoint": "T0", "timepoint_hours": 0.0, "timepoint_order": 0,
                 "direction": "up", "significant": True,
                 "omics_type": "transcriptomics", "table_scope": "rna_all",
                 "treatment_type": None, "background_factors": None,
                 "is_time_course": True, "experiment_name": "exp1_name"},
                {"locus_tag": "PMM0002", "experiment_id": "exp1",
                 "timepoint": "T4", "timepoint_hours": 24.0, "timepoint_order": 4,
                 "direction": "up", "significant": True,
                 "omics_type": "transcriptomics", "table_scope": "rna_all",
                 "treatment_type": None, "background_factors": None,
                 "is_time_course": True, "experiment_name": "exp1_name"},
            ],
            "not_found": [], "no_expression": [],
        }
        import multiomics_explorer.analysis.enrichment as enr
        monkeypatch.setattr(enr, "_call_de", lambda **_: de_result)
        out = de_enrichment_inputs(
            experiment_ids=["exp1"], organism="MED4",
            timepoint_filter=["T4"],
        )
        # direction="both" (default) creates clusters for both directions at T4.
        assert set(out.gene_sets.keys()) == {"exp1|T4|up", "exp1|T4|down"}
        assert out.gene_sets["exp1|T4|up"] == ["PMM0002"]
        assert out.gene_sets["exp1|T4|down"] == []

    def test_background_includes_not_significant_rows(self, monkeypatch):
        """Background is the full quantified set — must include not_significant rows."""
        from multiomics_explorer import de_enrichment_inputs
        de_result = {
            "organism_name": "MED4",
            "results": [
                {"locus_tag": "g_up", "experiment_id": "exp1", "timepoint": "T0",
                 "direction": None, "expression_status": "significant_up",
                 "log2fc": 2.0, "padj": 0.001,
                 "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
                 "treatment_type": ["N_stress"], "background_factors": None,
                 "is_time_course": True, "experiment_name": "n1"},
                {"locus_tag": "g_down", "experiment_id": "exp1", "timepoint": "T0",
                 "direction": None, "expression_status": "significant_down",
                 "log2fc": -2.0, "padj": 0.002,
                 "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
                 "treatment_type": ["N_stress"], "background_factors": None,
                 "is_time_course": True, "experiment_name": "n1"},
                {"locus_tag": "g_ns", "experiment_id": "exp1", "timepoint": "T0",
                 "direction": None, "expression_status": "not_significant",
                 "log2fc": 0.1, "padj": 0.9,
                 "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
                 "treatment_type": ["N_stress"], "background_factors": None,
                 "is_time_course": True, "experiment_name": "n1"},
            ],
            "not_found": [], "no_expression": [],
        }
        import multiomics_explorer.analysis.enrichment as enr
        monkeypatch.setattr(enr, "_call_de", lambda **_: de_result)
        out = de_enrichment_inputs(
            experiment_ids=["exp1"], organism="MED4",
            direction="both", significant_only=True,
        )
        for cluster in ("exp1|T0|up", "exp1|T0|down"):
            assert "g_ns" in out.background[cluster], (
                f"not_significant gene missing from background[{cluster}]"
            )

    def test_up_and_down_share_background(self, monkeypatch):
        """At same (exp, tp), up and down cluster backgrounds must be identical."""
        from multiomics_explorer import de_enrichment_inputs
        de_result = {
            "organism_name": "MED4",
            "results": [
                {"locus_tag": "g_up", "experiment_id": "exp1", "timepoint": "T0",
                 "direction": None, "expression_status": "significant_up",
                 "log2fc": 2.0, "padj": 0.001,
                 "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
                 "treatment_type": ["N_stress"], "background_factors": None,
                 "is_time_course": True, "experiment_name": "n1"},
                {"locus_tag": "g_down", "experiment_id": "exp1", "timepoint": "T0",
                 "direction": None, "expression_status": "significant_down",
                 "log2fc": -2.0, "padj": 0.002,
                 "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
                 "treatment_type": ["N_stress"], "background_factors": None,
                 "is_time_course": True, "experiment_name": "n1"},
                {"locus_tag": "g_ns1", "experiment_id": "exp1", "timepoint": "T0",
                 "direction": None, "expression_status": "not_significant",
                 "log2fc": 0.1, "padj": 0.9,
                 "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
                 "treatment_type": ["N_stress"], "background_factors": None,
                 "is_time_course": True, "experiment_name": "n1"},
                {"locus_tag": "g_ns2", "experiment_id": "exp1", "timepoint": "T0",
                 "direction": None, "expression_status": "not_significant",
                 "log2fc": -0.1, "padj": 0.8,
                 "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
                 "treatment_type": ["N_stress"], "background_factors": None,
                 "is_time_course": True, "experiment_name": "n1"},
            ],
            "not_found": [], "no_expression": [],
        }
        import multiomics_explorer.analysis.enrichment as enr
        monkeypatch.setattr(enr, "_call_de", lambda **_: de_result)
        out = de_enrichment_inputs(
            experiment_ids=["exp1"], organism="MED4",
            direction="both", significant_only=True,
        )
        assert set(out.background["exp1|T0|up"]) == set(out.background["exp1|T0|down"])
        assert set(out.background["exp1|T0|up"]) == {"g_up", "g_down", "g_ns1", "g_ns2"}

    def test_background_invariant_bg_ge_fg(self, monkeypatch):
        """For every cluster, |background| >= |gene_set|."""
        from multiomics_explorer import de_enrichment_inputs
        de_result = {
            "organism_name": "MED4",
            "results": [
                {"locus_tag": f"g_sig_{i}", "experiment_id": "exp1", "timepoint": "T0",
                 "direction": None, "expression_status": "significant_up",
                 "log2fc": 2.0, "padj": 0.001,
                 "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
                 "treatment_type": ["N"], "background_factors": None,
                 "is_time_course": True, "experiment_name": "n1"}
                for i in range(5)
            ] + [
                {"locus_tag": f"g_ns_{i}", "experiment_id": "exp1", "timepoint": "T0",
                 "direction": None, "expression_status": "not_significant",
                 "log2fc": 0.1, "padj": 0.9,
                 "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
                 "treatment_type": ["N"], "background_factors": None,
                 "is_time_course": True, "experiment_name": "n1"}
                for i in range(20)
            ],
            "not_found": [], "no_expression": [],
        }
        import multiomics_explorer.analysis.enrichment as enr
        monkeypatch.setattr(enr, "_call_de", lambda **_: de_result)
        out = de_enrichment_inputs(
            experiment_ids=["exp1"], organism="MED4",
            direction="both", significant_only=True,
        )
        for cluster, genes in out.gene_sets.items():
            bg = out.background.get(cluster, [])
            assert len(bg) >= len(genes), (
                f"{cluster}: bg={len(bg)} < fg={len(genes)}"
            )
            assert len(bg) == 25  # all 25 measured genes

    def test_background_unchanged_by_significant_only(self, monkeypatch):
        """Toggling significant_only must NOT change background."""
        from multiomics_explorer import de_enrichment_inputs
        de_result = {
            "organism_name": "MED4",
            "results": [
                {"locus_tag": "g_up", "experiment_id": "exp1", "timepoint": "T0",
                 "direction": None, "expression_status": "significant_up",
                 "log2fc": 2.0, "padj": 0.001,
                 "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
                 "treatment_type": ["N"], "background_factors": None,
                 "is_time_course": True, "experiment_name": "n1"},
                {"locus_tag": "g_ns", "experiment_id": "exp1", "timepoint": "T0",
                 "direction": None, "expression_status": "not_significant",
                 "log2fc": 0.1, "padj": 0.9,
                 "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
                 "treatment_type": ["N"], "background_factors": None,
                 "is_time_course": True, "experiment_name": "n1"},
            ],
            "not_found": [], "no_expression": [],
        }
        import multiomics_explorer.analysis.enrichment as enr
        monkeypatch.setattr(enr, "_call_de", lambda **_: de_result)
        out_true = de_enrichment_inputs(
            experiment_ids=["exp1"], organism="MED4",
            direction="both", significant_only=True,
        )
        out_false = de_enrichment_inputs(
            experiment_ids=["exp1"], organism="MED4",
            direction="both", significant_only=False,
        )
        for cluster in set(out_true.background) | set(out_false.background):
            assert set(out_true.background[cluster]) == set(out_false.background[cluster])

    def test_empty_direction_cluster_has_background(self, monkeypatch):
        """When one direction has zero significant genes, the cluster still exists with full bg."""
        from multiomics_explorer import de_enrichment_inputs
        de_result = {
            "organism_name": "MED4",
            "results": [
                {"locus_tag": "g_up", "experiment_id": "exp1", "timepoint": "T0",
                 "direction": None, "expression_status": "significant_up",
                 "log2fc": 2.0, "padj": 0.001,
                 "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
                 "treatment_type": ["N"], "background_factors": None,
                 "is_time_course": True, "experiment_name": "n1"},
                {"locus_tag": "g_ns", "experiment_id": "exp1", "timepoint": "T0",
                 "direction": None, "expression_status": "not_significant",
                 "log2fc": 0.1, "padj": 0.9,
                 "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
                 "treatment_type": ["N"], "background_factors": None,
                 "is_time_course": True, "experiment_name": "n1"},
            ],
            "not_found": [], "no_expression": [],
        }
        import multiomics_explorer.analysis.enrichment as enr
        monkeypatch.setattr(enr, "_call_de", lambda **_: de_result)
        out = de_enrichment_inputs(
            experiment_ids=["exp1"], organism="MED4",
            direction="both", significant_only=True,
        )
        # `down` has no significant genes, but the cluster should exist with empty fg and full bg.
        assert "exp1|T0|down" in out.background
        assert set(out.background["exp1|T0|down"]) == {"g_up", "g_ns"}
        assert out.gene_sets.get("exp1|T0|down", []) == []

    def test_gene_stats_includes_not_significant_rows(self, monkeypatch):
        """gene_stats must include not_significant genes (docstring says 'every measured gene')."""
        from multiomics_explorer import de_enrichment_inputs
        de_result = {
            "organism_name": "MED4",
            "results": [
                {"locus_tag": "g_up", "experiment_id": "exp1", "timepoint": "T0",
                 "direction": None, "expression_status": "significant_up",
                 "log2fc": 2.0, "padj": 0.001, "rank": 1,
                 "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
                 "treatment_type": ["N"], "background_factors": None,
                 "is_time_course": True, "experiment_name": "n1"},
                {"locus_tag": "g_ns", "experiment_id": "exp1", "timepoint": "T0",
                 "direction": None, "expression_status": "not_significant",
                 "log2fc": 0.1, "padj": 0.9, "rank": 500,
                 "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
                 "treatment_type": ["N"], "background_factors": None,
                 "is_time_course": True, "experiment_name": "n1"},
            ],
            "not_found": [], "no_expression": [],
        }
        import multiomics_explorer.analysis.enrichment as enr
        monkeypatch.setattr(enr, "_call_de", lambda **_: de_result)
        out = de_enrichment_inputs(
            experiment_ids=["exp1"], organism="MED4",
            direction="both", significant_only=True,
        )
        # g_ns must appear in gene_stats — at minimum for one of the clusters at (exp1, T0).
        found_in = [c for c, m in out.gene_stats.items() if "g_ns" in m]
        assert found_in, "g_ns missing from every cluster's gene_stats"
        # Its direction should be 'none' and significant=False.
        cluster = found_in[0]
        assert out.gene_stats[cluster]["g_ns"].significant is False
        assert out.gene_stats[cluster]["g_ns"].direction == "none"

    def test_gene_stats_populated_for_all_measured_genes(self, monkeypatch):
        """gene_stats includes measured genes regardless of significance."""
        from multiomics_explorer import de_enrichment_inputs
        from multiomics_explorer.analysis import enrichment as _mod

        fake_rows = [
            {"locus_tag": "g1", "experiment_id": "E1", "timepoint": "T0",
             "direction": "up", "significant": True,
             "log2fc": 2.0, "padj": 0.001, "rank": 1,
             "organism_name": "MED4"},
            {"locus_tag": "g2", "experiment_id": "E1", "timepoint": "T0",
             "direction": "up", "significant": False,
             "log2fc": 0.5, "padj": 0.8, "rank": 50,
             "organism_name": "MED4"},
        ]
        monkeypatch.setattr(_mod, "_call_de", lambda **_: {
            "organism_name": "MED4", "results": fake_rows,
            "not_found": [], "not_matched": [], "no_expression": [],
        })
        out = de_enrichment_inputs(
            experiment_ids=["E1"],
            organism="MED4",
            direction="both",
            significant_only=True,
        )
        cluster = "E1|T0|up"
        assert cluster in out.gene_stats
        assert "g1" in out.gene_stats[cluster]
        assert "g2" in out.gene_stats[cluster]
        assert out.gene_stats[cluster]["g1"].log2fc == 2.0
        assert out.gene_stats[cluster]["g1"].significant is True
        assert out.gene_stats[cluster]["g2"].significant is False


import inspect
import re


class TestDocstringCoverage:
    """Public enrichment API must carry NumPy-style docstrings."""

    PUBLIC_NAMES = [
        "EnrichmentInputs",
        "de_enrichment_inputs",
        "fisher_ora",
        "signed_enrichment_score",
    ]

    REQUIRED_SECTIONS = {
        "EnrichmentInputs": [],  # Pydantic model - per-field descriptions checked elsewhere
        "de_enrichment_inputs": ["Parameters", "Returns", "Raises", "Examples", "See Also"],
        "fisher_ora": ["Parameters", "Returns", "Raises", "Examples", "See Also"],
        "signed_enrichment_score": ["Parameters", "Returns", "Examples", "See Also"],
    }

    def test_every_public_name_has_docstring(self):
        import multiomics_explorer as me
        for name in self.PUBLIC_NAMES:
            obj = getattr(me, name)
            assert obj.__doc__ is not None, f"{name} missing docstring"
            assert len(obj.__doc__.strip()) > 20, (
                f"{name} docstring too short: {obj.__doc__!r}"
            )

    def test_required_sections_present(self):
        import multiomics_explorer as me
        for name, sections in self.REQUIRED_SECTIONS.items():
            obj = getattr(me, name)
            # Dedent via getdoc so anchored section headers (``^Parameters``)
            # match indented numpydoc docstrings.
            doc = inspect.getdoc(obj) or ""
            for section in sections:
                pattern = rf"^{re.escape(section)}\s*$\s*^-+\s*$"
                assert re.search(pattern, doc, re.MULTILINE), (
                    f"{name} docstring missing section '{section}'"
                )

    def test_every_parameter_documented_for_functions(self):
        import multiomics_explorer as me
        for name in ["de_enrichment_inputs", "fisher_ora", "signed_enrichment_score"]:
            fn = getattr(me, name)
            sig = inspect.signature(fn)
            doc = fn.__doc__ or ""
            for param in sig.parameters:
                if param in {"self", "cls"} or param.startswith("_"):
                    continue
                assert re.search(rf"\b{re.escape(param)}\b", doc), (
                    f"{name} signature parameter '{param}' not documented in docstring"
                )


# ---------------------------------------------------------------------------
# DE asterisk marks + provenance surface (RED) — 2e.5: keep null-padj rows
# docs/tool-specs/2026-12-02-de-marks-provenance-surface.md §4
# ---------------------------------------------------------------------------


class TestDeEnrichmentInputsNullPadj:
    @pytest.fixture(autouse=True)
    def _stub_list_experiments(self, monkeypatch):
        import multiomics_explorer.analysis.enrichment as enr
        monkeypatch.setattr(enr, "_call_list_experiments", lambda **_: {"results": []})

    @staticmethod
    def _row(locus_tag, **kw):
        row = {"locus_tag": locus_tag, "experiment_id": "exp1", "timepoint": "T0",
               "direction": None, "expression_status": "significant_up",
               "log2fc": 2.0, "padj": None, "rank": 1,
               "omics_type": "transcriptomics", "table_scope": "all_detected_genes",
               "treatment_type": ["N"], "background_factors": None,
               "is_time_course": True, "experiment_name": "n1"}
        row.update(kw)
        return row

    def _run(self, monkeypatch, rows):
        from multiomics_explorer import de_enrichment_inputs
        import multiomics_explorer.analysis.enrichment as enr
        de_result = {"organism_name": "MED4", "results": rows,
                     "not_found": [], "no_expression": []}
        monkeypatch.setattr(enr, "_call_de", lambda **_: de_result)
        return de_enrichment_inputs(
            experiment_ids=["exp1"], organism="MED4",
            direction="both", significant_only=True)

    def test_destats_accepts_null_padj(self):
        from multiomics_explorer.analysis.enrichment import DEStats
        s = DEStats(log2fc=1.0, padj=None, rank=None, direction="up",
                    significant=True)
        assert s.padj is None

    def test_null_padj_row_kept_in_gene_stats(self, monkeypatch):
        out = self._run(monkeypatch, [
            self._row("g_mark", padj=None, log2fc=2.5),
            self._row("g_ns", padj=None, log2fc=0.1,
                      expression_status="not_significant", rank=50),
        ])
        found = [c for c, m in out.gene_stats.items() if "g_mark" in m]
        assert found, out.gene_stats
        stats = out.gene_stats[found[0]]["g_mark"]
        assert stats.padj is None
        assert stats.log2fc == 2.5
        assert stats.direction == "up"
        assert stats.significant is True
        # not_significant null-padj genes keep stats too (every measured gene)
        assert any("g_ns" in m for m in out.gene_stats.values())

    def test_null_log2fc_row_still_skipped(self, monkeypatch):
        out = self._run(monkeypatch, [
            self._row("g_ok", padj=None, log2fc=1.5),
            self._row("g_nofc", padj=0.01, log2fc=None),
        ])
        assert any("g_ok" in m for m in out.gene_stats.values())
        assert not any("g_nofc" in m for m in out.gene_stats.values())

    def test_present_padj_unchanged(self, monkeypatch):
        out = self._run(monkeypatch, [self._row("g1", padj=0.002, log2fc=3.0)])
        found = [c for c, m in out.gene_stats.items() if "g1" in m]
        assert found
        assert out.gene_stats[found[0]]["g1"].padj == pytest.approx(0.002)


# ---------------------------------------------------------------------------
# gene_set_enrichment spec § B — fisher_ora(p_adjust_across=...).
# 'terms' (default, today): BH across terms within each foreground.
# 'foregrounds': BH across foregrounds for each term, over the
# (foreground, term) pairs that passed the size filter.
# ---------------------------------------------------------------------------


class TestFisherOraPAdjustAcross:
    _BG = [f"g{i}" for i in range(1, 21)]

    @staticmethod
    def _t2g():
        rows = [{"term_id": "A", "term_name": "Term A", "locus_tag": f"g{i}"}
                for i in range(1, 6)]
        rows += [{"term_id": "B", "term_name": "Term B", "locus_tag": f"g{i}"}
                 for i in range(6, 13)]
        return pd.DataFrame(rows)

    def _inputs(self):
        from multiomics_explorer import EnrichmentInputs
        gene_sets = {
            "f1": ["g1", "g2", "g3", "g6"],
            "f2": ["g1", "g6", "g7", "g8", "g13"],
            "f3": ["g2", "g14", "g15"],
        }
        return EnrichmentInputs(
            organism_name="test",
            gene_sets=gene_sets,
            background={c: list(self._BG) for c in gene_sets},
            cluster_metadata={c: {} for c in gene_sets},
        )

    def _run(self, **kw):
        from multiomics_explorer import fisher_ora
        return fisher_ora(self._inputs(), self._t2g(),
                          min_gene_set_size=0, **kw).results

    def test_default_is_terms_and_unchanged(self):
        default = self._run()
        explicit = self._run(p_adjust_across="terms")
        pd.testing.assert_frame_equal(
            default.reset_index(drop=True), explicit.reset_index(drop=True))

    def test_terms_is_bh_within_each_foreground(self):
        import statsmodels.stats.multitest as mt
        df = self._run(p_adjust_across="terms")
        for cluster, sub in df.groupby("cluster"):
            expected = mt.multipletests(list(sub["pvalue"]), method="fdr_bh")[1]
            assert list(sub["p_adjust"]) == pytest.approx(list(expected))

    def test_foregrounds_is_bh_per_term_across_foregrounds(self):
        import statsmodels.stats.multitest as mt
        df = self._run(p_adjust_across="foregrounds")
        # 2 terms x 3 foregrounds, every pair passes the size filter.
        assert len(df) == 6
        assert set(df["term_id"]) == {"A", "B"}
        assert set(df["cluster"]) == {"f1", "f2", "f3"}
        for term_id, sub in df.groupby("term_id"):
            assert len(sub) == 3
            expected = mt.multipletests(list(sub["pvalue"]), method="fdr_bh")[1]
            assert list(sub["p_adjust"]) == pytest.approx(list(expected)), term_id

    def test_foregrounds_keeps_raw_pvalues(self):
        terms = self._run(p_adjust_across="terms")
        fg = self._run(p_adjust_across="foregrounds")
        key = ["cluster", "term_id"]
        a = terms.sort_values(key).reset_index(drop=True)
        b = fg.sort_values(key).reset_index(drop=True)
        assert list(a["pvalue"]) == pytest.approx(list(b["pvalue"]))

    def test_foregrounds_differs_from_terms_on_toy_grid(self):
        """Sanity: the toy grid separates the two families."""
        key = ["cluster", "term_id"]
        a = self._run(p_adjust_across="terms").sort_values(key)
        b = self._run(p_adjust_across="foregrounds").sort_values(key)
        assert list(a["p_adjust"]) != pytest.approx(list(b["p_adjust"]))

    def test_foregrounds_sorted_after_correction(self):
        df = self._run(p_adjust_across="foregrounds").reset_index(drop=True)
        expected = df.sort_values(
            ["p_adjust", "cluster", "term_id"]).reset_index(drop=True)
        pd.testing.assert_frame_equal(df, expected)

    def test_foregrounds_only_over_pairs_passing_size_filter(self):
        """A term dropped by the size filter in one foreground is not part
        of that term's family there."""
        import statsmodels.stats.multitest as mt
        from multiomics_explorer import EnrichmentInputs, fisher_ora
        gene_sets = {"f1": ["g1", "g2"], "f2": ["g1", "g6"], "f3": ["g2", "g7"]}
        bg = {c: list(self._BG) for c in gene_sets}
        # f3's background keeps only 2 members of A -> A dropped at min 3.
        bg["f3"] = ["g1", "g2"] + [f"g{i}" for i in range(6, 21)]
        inputs = EnrichmentInputs(
            organism_name="test", gene_sets=gene_sets, background=bg,
            cluster_metadata={c: {} for c in gene_sets},
        )
        df = fisher_ora(inputs, self._t2g(), min_gene_set_size=3,
                        p_adjust_across="foregrounds").results
        a = df[df["term_id"] == "A"]
        assert set(a["cluster"]) == {"f1", "f2"}
        expected = mt.multipletests(list(a["pvalue"]), method="fdr_bh")[1]
        assert list(a["p_adjust"]) == pytest.approx(list(expected))

    @pytest.mark.parametrize("bad", ["tables", "clusters", "all", ""])
    def test_invalid_value_raises(self, bad):
        with pytest.raises(ValueError, match="p_adjust_across"):
            self._run(p_adjust_across=bad)
