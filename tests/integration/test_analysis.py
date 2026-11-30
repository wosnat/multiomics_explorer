"""Integration tests for analysis utilities — requires Neo4j."""

import pytest

from multiomics_explorer.analysis import (
    gene_set_compare,
    response_matrix,
    to_dataframe,
)

# De-exposed from the public package API in commit 8d85962 (Python API
# simplification); still callable at the .frames submodule for tests/internal use.
from multiomics_explorer.analysis.frames import (
    experiments_to_dataframe,
    profile_summary_to_dataframe,
)
from multiomics_explorer.api import functions as api

KNOWN_GENE = "PMM0001"
# Two genes known to have expression data in the KG
KNOWN_EXPRESSED_GENES = ["PMM0370", "PMM0920"]


@pytest.mark.kg
class TestResponseMatrixIntegration:
    def test_returns_dataframe_with_correct_shape(self, conn):
        df = response_matrix(genes=KNOWN_EXPRESSED_GENES, conn=conn)

        assert len(df) == len(KNOWN_EXPRESSED_GENES)
        assert df.index.name == "locus_tag"
        for col in ("gene_name", "product", "gene_category"):
            assert col in df.columns

    def test_group_columns_are_treatment_types(self, conn):
        df = response_matrix(genes=KNOWN_EXPRESSED_GENES, conn=conn)

        metadata_cols = {"gene_name", "product", "gene_category"}
        group_cols = [c for c in df.columns if c not in metadata_cols]
        assert len(group_cols) > 0

    def test_cell_values_are_valid(self, conn):
        df = response_matrix(genes=KNOWN_EXPRESSED_GENES, conn=conn)

        valid_values = {"up", "down", "mixed", "not_responded", "not_known"}
        metadata_cols = {"gene_name", "product", "gene_category"}
        group_cols = [c for c in df.columns if c not in metadata_cols]
        for col in group_cols:
            for val in df[col]:
                assert val in valid_values, f"Unexpected value '{val}' in column '{col}'"


@pytest.mark.kg
class TestGeneSetCompareIntegration:
    def test_overlapping_sets(self, conn):
        set_a = [KNOWN_EXPRESSED_GENES[0], KNOWN_GENE]
        set_b = [KNOWN_EXPRESSED_GENES[1], KNOWN_GENE]

        result = gene_set_compare(set_a=set_a, set_b=set_b, conn=conn)

        assert KNOWN_GENE in result["overlap"].index
        assert KNOWN_EXPRESSED_GENES[0] in result["only_a"].index
        assert KNOWN_EXPRESSED_GENES[1] in result["only_b"].index
        assert isinstance(result["shared_groups"], list)
        assert isinstance(result["divergent_groups"], list)
        assert len(result["summary_per_group"]) > 0


@pytest.mark.kg
class TestGeneResponseProfileTestedNotResponded:
    """Validate groups_tested_not_responded with N-stress marker genes."""

    # N-stress markers known to respond only to nitrogen
    N_STRESS_GENES = ["PMM0965"]  # ureA

    def test_urea_tested_not_responded_for_non_nitrogen(self, conn):
        """ureA should be in groups_tested_not_responded for non-nitrogen
        treatment groups with full-coverage scope, not in groups_not_known."""
        result = api.gene_response_profile(
            locus_tags=self.N_STRESS_GENES, conn=conn,
        )
        assert len(result["results"]) >= 1
        gene = result["results"][0]

        # ureA should respond to nitrogen
        assert "nitrogen" in gene["groups_responded"]

        # Non-nitrogen groups with full-coverage scope should be tested_not_responded
        tested_nr = gene.get("groups_tested_not_responded", [])
        not_known = gene.get("groups_not_known", [])

        # At least some non-nitrogen groups should move to tested_not_responded
        assert len(tested_nr) > 0, (
            f"Expected some groups in groups_tested_not_responded, "
            f"got groups_not_known={not_known}"
        )

        # groups_tested_not_responded should not overlap with groups_not_known
        overlap = set(tested_nr) & set(not_known)
        assert not overlap, f"Overlap between tested_not_responded and not_known: {overlap}"

    def test_groups_not_responded_unchanged(self, conn):
        """Genes with all_detected_genes experiments that have not_significant
        edges should remain in groups_not_responded (unchanged)."""
        result = api.gene_response_profile(
            locus_tags=["PMM0370"], conn=conn,  # cynA — responds broadly
        )
        gene = result["results"][0]

        # groups_not_responded should only contain groups where edges exist
        # (not inferred — those go to tested_not_responded)
        for gk in gene["groups_not_responded"]:
            assert gk in gene["response_summary"], (
                f"Group {gk} in groups_not_responded but not in response_summary"
            )


@pytest.mark.kg
class TestToDataFrameIntegration:
    """Round-trip: API call → to_dataframe → verify CSV-safe."""

    def _assert_csv_safe(self, df):
        """Verify no column contains list or dict values."""
        for col in df.columns:
            for val in df[col].dropna():
                assert not isinstance(val, (list, dict)), (
                    f"Column '{col}' has non-scalar value: {type(val).__name__}"
                )

    def test_resolve_gene(self, conn):
        result = api.resolve_gene("PMM0370", conn=conn)
        df = to_dataframe(result)
        assert len(df) >= 1
        self._assert_csv_safe(df)

    def test_genes_by_function(self, conn):
        result = api.genes_by_function("nitrogen", conn=conn)
        df = to_dataframe(result)
        assert len(df) >= 1
        self._assert_csv_safe(df)

    def test_gene_overview(self, conn):
        result = api.gene_overview(locus_tags=["PMM0370", "PMM0920"], conn=conn)
        df = to_dataframe(result)
        assert len(df) >= 1
        self._assert_csv_safe(df)

    def test_list_organisms(self, conn):
        result = api.list_organisms(conn=conn)
        df = to_dataframe(result)
        assert len(df) >= 1
        self._assert_csv_safe(df)

    def test_list_publications(self, conn):
        result = api.list_publications(conn=conn)
        df = to_dataframe(result)
        assert len(df) >= 1
        self._assert_csv_safe(df)

    def test_list_experiments(self, conn):
        result = api.list_experiments(conn=conn)
        df = to_dataframe(result)
        assert len(df) >= 1
        self._assert_csv_safe(df)

    def test_gene_response_profile(self, conn):
        result = api.gene_response_profile(
            locus_tags=["PMM0370", "PMM0920"], conn=conn,
        )
        df = to_dataframe(result)
        assert len(df) >= 1
        self._assert_csv_safe(df)
        assert "response_summary" not in df.columns

    def test_differential_expression_by_gene(self, conn):
        result = api.differential_expression_by_gene(
            organism="MED4", conn=conn,
        )
        df = to_dataframe(result)
        assert len(df) >= 1
        self._assert_csv_safe(df)

    def test_search_ontology(self, conn):
        result = api.search_ontology("nitrogen", ontology="go_bp", conn=conn)
        df = to_dataframe(result)
        assert len(df) >= 1
        self._assert_csv_safe(df)


@pytest.mark.kg
class TestProfileSummaryIntegration:
    def test_round_trip(self, conn):
        result = api.gene_response_profile(
            locus_tags=["PMM0370", "PMM0920"], conn=conn,
        )
        df = profile_summary_to_dataframe(result)
        assert len(df) >= 1
        assert "group" in df.columns
        assert "experiments_up" in df.columns
        for col in df.columns:
            for val in df[col].dropna():
                assert not isinstance(val, (list, dict))


@pytest.mark.kg
class TestExperimentsToDataFrameIntegration:
    def test_round_trip(self, conn):
        result = api.list_experiments(conn=conn)
        df = experiments_to_dataframe(result)
        assert len(df) >= 1
        assert "experiment_id" in df.columns
        for col in df.columns:
            for val in df[col].dropna():
                assert not isinstance(val, (list, dict))


@pytest.mark.kg
class TestEnrichmentIncludeNonsignificantIntegration:
    """llm-review 2b.2 Task 2 (+ follow-up fix), against a real KG:
    `include_nonsignificant` threads from `api.pathway_enrichment` through
    `result.to_envelope()`, filtering rows and narrowing `total_matching`
    to the pageable (significant) subset — while `n_significant` and the
    aggregate breakdowns stay unaffected — same contract the unit tests
    pin with mocks, exercised here over real DE + ontology data.
    """

    @staticmethod
    def _med4_nitrogen_experiment_id(conn):
        experiments = api.list_experiments(
            organism="MED4", search_text="nitrogen", limit=5, conn=conn,
        )
        if not experiments["results"]:
            pytest.skip("No MED4 nitrogen experiment in KG")
        return experiments["results"][0]["experiment_id"]

    def test_false_returns_fewer_or_equal_rows_narrower_total(self, conn):
        exp_id = self._med4_nitrogen_experiment_id(conn)
        common = dict(
            organism="MED4", experiment_ids=[exp_id],
            ontology="kegg", level=1, conn=conn,
        )
        full = api.pathway_enrichment(**common, include_nonsignificant=True)
        sig_only = api.pathway_enrichment(**common, include_nonsignificant=False)

        env_full = full.to_envelope(limit=None)
        env_sig = sig_only.to_envelope(limit=None)

        assert env_full["n_significant"] == env_sig["n_significant"]
        # total_matching narrows to the pageable (significant) subset —
        # controller ruling, llm-review 2b.2 follow-up.
        assert env_full["total_matching"] >= env_sig["total_matching"]
        assert env_sig["total_matching"] == env_sig["n_significant"]
        assert env_sig["returned"] <= env_full["returned"]
        assert env_sig["returned"] == env_sig["n_significant"]
        # An empty results page must never pair with a nonzero total_matching
        # (the repo-wide empty-layer invariant).
        assert (len(env_sig["results"]) == 0) == (env_sig["total_matching"] == 0)
        # Rows returned under significant-only are exactly the significant subset.
        assert all(
            row["p_adjust"] < sig_only.params["pvalue_cutoff"]
            for row in env_sig["results"]
        )
        # by_experiment / by_omics_type aggregates are unaffected by the filter.
        assert env_full["by_experiment"] == env_sig["by_experiment"]
        assert env_full["by_omics_type"] == env_sig["by_omics_type"]
        assert env_full["clusters_skipped"] == env_sig["clusters_skipped"]


# spock hli_light_stress re-check 2026-11-29: PMM0064 / PMM1390 have MED4
# DE edges, none in these three tables.
_HLI_P = "10.1073/pnas.0601301103_phosphorus_phosphate_starvation_med4_microarray"  # filtered_subset
_HLI_L = "10.1038/nature06130_viral_phage_infected_med4_microarray"  # significant_only
_HLI_S = "10.1128/JB.01097-06_light_stress_high_white_light_55_med4_microarray"  # filtered_subset
_HLI_GENES = ["PMM0815", "PMM1396", "PMM0817", "PMM1398", "PMM1390", "PMM0064"]


@pytest.mark.kg
class TestExperimentIdsKeepEveryGene:
    def test_profile_routes_unreported_genes_to_filtered_out(self, conn):
        r = api.gene_response_profile(
            locus_tags=_HLI_GENES, organism="MED4", group_by="experiment",
            experiment_ids=[_HLI_P, _HLI_L, _HLI_S], conn=conn)
        assert sorted(r["filtered_out"]) == ["PMM0064", "PMM1390"]
        assert r["no_expression"] == []
        assert {row["locus_tag"] for row in r["results"]} == set(_HLI_GENES)
        row = next(x for x in r["results"] if x["locus_tag"] == "PMM0064")
        assert row["groups_tested_not_responded"] == [_HLI_L]
        assert sorted(row["groups_not_known"]) == sorted([_HLI_P, _HLI_S])

    def test_response_matrix_one_row_per_gene(self, conn):
        df = response_matrix(
            _HLI_GENES, organism="MED4",
            group_map={_HLI_P: "phosphate", _HLI_L: "phage", _HLI_S: "highlight"},
            conn=conn)
        assert set(df.index) == set(_HLI_GENES)
        for lt in ("PMM0064", "PMM1390"):
            assert df.loc[lt, "phage"] == "not_responded"
            assert df.loc[lt, "phosphate"] == "not_known"
            assert df.loc[lt, "highlight"] == "not_known"

    def test_de_by_gene_routes_unreported_genes_to_filtered_out(self, conn):
        d = api.differential_expression_by_gene(
            locus_tags=_HLI_GENES, organism="MED4",
            experiment_ids=[_HLI_P, _HLI_L, _HLI_S], summary=True, conn=conn)
        assert sorted(d["filtered_out"]) == ["PMM0064", "PMM1390"]
        assert d["no_expression"] == []


# ---------------------------------------------------------------------------
# gene_response_profile — breadth order (2d.13), timepoint grain (2d.6a),
# paralog_aware (2d.6b). spec: docs/tool-specs/gene-response-profile-timepoint-paralog.md
# ---------------------------------------------------------------------------

_GRP_BREADTH_GENES = ["PMM1404", "PMM1390", "PMM0064", "PMM0370"]
_GRP_NDEP = "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray"


@pytest.mark.kg
class TestGeneResponseProfileBreadthOrderKG:
    def test_broadest_first(self, conn):
        r = api.gene_response_profile(
            locus_tags=_GRP_BREADTH_GENES, organism="MED4", conn=conn)
        rows = r["results"]
        assert rows[0]["locus_tag"] == "PMM1404"
        breadth = [len(x["groups_responded"]) for x in rows]
        assert breadth == sorted(breadth, reverse=True), breadth

    def test_experiment_grain_broadest_first(self, conn):
        r = api.gene_response_profile(
            locus_tags=_GRP_BREADTH_GENES, organism="MED4",
            group_by="experiment", conn=conn)
        rows = r["results"]
        assert rows[0]["locus_tag"] == "PMM1404"
        breadth = [len(x["groups_responded"]) for x in rows]
        assert breadth == sorted(breadth, reverse=True), breadth


@pytest.mark.kg
class TestGeneResponseProfileTimepointKG:
    def test_pmm1390_n_deprivation_timepoints(self, conn):
        r = api.gene_response_profile(
            locus_tags=["PMM1390"], organism="MED4", group_by="timepoint",
            experiment_ids=[_GRP_NDEP], conn=conn)
        (row,) = r["results"]
        rs = row["response_summary"]
        keys = set(rs) | set(row["groups_tested_not_responded"]) | set(
            row["groups_not_known"])
        assert keys == {f"{_GRP_NDEP}|{i}" for i in range(1, 7)}
        assert sorted(row["groups_responded"]) == sorted(
            f"{_GRP_NDEP}|{i}" for i in range(3, 7))
        for i in range(3, 7):
            e = rs[f"{_GRP_NDEP}|{i}"]
            assert e["experiments_up"] == 1 and e["timepoints_up"] == 1
            assert e["experiment_id"] == _GRP_NDEP
            assert e["timepoint_order"] == i
            assert "timepoint" in e and "timepoint_hours" in e
        for i in (1, 2):
            e = rs[f"{_GRP_NDEP}|{i}"]
            assert e["experiments_up"] == 0 and e["experiments_down"] == 0

    def test_response_matrix_timepoint_attrs(self, conn):
        df = response_matrix(
            ["PMM1390"], organism="MED4", experiment_ids=[_GRP_NDEP],
            group_by="timepoint", conn=conn)
        tps = df.attrs["timepoints"]
        assert f"{_GRP_NDEP}|3" in tps
        assert tps[f"{_GRP_NDEP}|3"]["timepoint_order"] == 3
        assert df.loc["PMM1390", f"{_GRP_NDEP}|3"] == "up"


@pytest.mark.kg
class TestGeneResponseProfileParalogAwareKG:
    def test_pmm0815_paralog_reported(self, conn):
        r = api.gene_response_profile(
            locus_tags=["PMM0815"], organism="MED4", group_by="experiment",
            paralog_aware=True, conn=conn)
        (row,) = r["results"]
        assert row["groups_paralog_reported"]
        for gk in row["groups_paralog_reported"]:
            assert gk not in row["response_summary"]
            assert gk not in row["groups_tested_not_responded"]
            assert gk not in row["groups_not_known"]
            assert row["paralog_reported"][gk]
        assert set(row["paralog_reported"]) == set(row["groups_paralog_reported"])

    def test_default_off_no_paralog_keys(self, conn):
        r = api.gene_response_profile(
            locus_tags=["PMM0815"], organism="MED4", group_by="experiment",
            conn=conn)
        row = r["results"][0]
        assert "groups_paralog_reported" not in row
        assert "paralog_reported" not in row
