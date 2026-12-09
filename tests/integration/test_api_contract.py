"""Integration tests for api/ layer return contracts against live Neo4j.

Validates that each api function returns the documented type and keys.
Marked with @pytest.mark.kg — auto-skips if Neo4j is unavailable.
"""

import pytest

from multiomics_explorer.api import functions as api


# Use a well-annotated gene for most tests.
KNOWN_GENE = "PMM0001"
KNOWN_ORGANISM = "MED4"


# ---------------------------------------------------------------------------
# kg_schema
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestKgSchemaContract:
    def test_returns_dict_with_nodes_and_relationships(self, conn):
        result = api.kg_schema(conn=conn)
        assert isinstance(result, dict)
        assert "nodes" in result
        assert "relationships" in result

    def test_gene_node_present(self, conn):
        result = api.kg_schema(conn=conn)
        assert "Gene" in result["nodes"]
        assert "properties" in result["nodes"]["Gene"]


# ---------------------------------------------------------------------------
# resolve_gene
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestResolveGeneContract:
    def test_returns_dict_envelope(self, conn):
        result = api.resolve_gene(KNOWN_GENE, conn=conn)
        assert isinstance(result, dict)
        assert "total_matching" in result
        assert "results" in result
        assert result["total_matching"] >= 1

    def test_result_keys(self, conn):
        result = api.resolve_gene(KNOWN_GENE, conn=conn)
        expected_keys = {"locus_tag", "gene_name", "product", "organism_name"}
        assert set(result["results"][0].keys()) == expected_keys

    def test_not_found_returns_empty(self, conn):
        result = api.resolve_gene("NONEXISTENT_GENE_XYZ", conn=conn)
        assert result == {"total_matching": 0, "by_organism": [], "returned": 0, "truncated": False, "offset": 0, "warnings": [], "results": []}


# ---------------------------------------------------------------------------
# genes_by_function
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGenesByFunctionContract:
    def test_returns_dict(self, conn):
        result = api.genes_by_function("DNA polymerase", conn=conn)
        assert isinstance(result, dict)
        assert result["total_matching"] >= 1
        assert len(result["results"]) >= 1

    def test_envelope_keys(self, conn):
        result = api.genes_by_function("DNA polymerase", conn=conn)
        expected_envelope = {
            "total_search_hits", "total_matching", "by_organism", "by_category",
            "score_max", "score_median", "returned", "truncated", "offset",
            "warnings", "results",
        }
        # by_organism_truncated (llm-review 2b.2 `_cap_breakdowns`) is a sparse
        # key, present only when `by_organism` was actually capped at 10 — a
        # common gene search like this one spans enough organisms to trigger it.
        assert set(result.keys()) - {"by_organism_truncated"} == expected_envelope

    def test_result_keys(self, conn):
        result = api.genes_by_function("DNA polymerase", conn=conn)
        expected_keys = {
            "locus_tag", "gene_name", "product", "organism_name",
            "gene_category", "annotation_quality", "score",
        }
        assert set(result["results"][0].keys()) == expected_keys


# ---------------------------------------------------------------------------
# gene_overview
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGeneOverviewContract:
    def test_returns_dict_envelope(self, conn):
        result = api.gene_overview([KNOWN_GENE], conn=conn)
        assert isinstance(result, dict)
        assert "total_matching" in result
        assert "by_organism" in result
        assert "by_category" in result
        assert "by_annotation_type" in result
        assert "has_expression" in result
        assert "has_significant_expression" in result
        assert "has_orthologs" in result
        assert "has_derived_metrics" in result
        assert "has_chemistry" in result
        assert "returned" in result
        assert "truncated" in result
        assert "offset" in result
        assert "not_found" in result
        assert "results" in result
        assert result["total_matching"] >= 1
        assert len(result["results"]) >= 1

    def test_result_keys(self, conn):
        result = api.gene_overview([KNOWN_GENE], conn=conn)
        expected_keys = {
            "locus_tag", "gene_name", "product",
            "gene_category", "annotation_quality", "organism_name",
            "annotation_types", "annotation_state", "informative_annotation_types",
            "expression_edge_count",
            "significant_up_count", "significant_down_count", "closest_ortholog_group_size",
            "closest_ortholog_genera", "cluster_membership_count", "cluster_types",
            "derived_metric_count", "derived_metric_value_kinds",
            "reaction_count", "catalyzed_metabolite_count", "evidence_sources",
            # TCDB cleanup surface (KG 3a): tcdb_evidence_score_max and
            # transport_substrate_resolution removed; tcdb_best_hit_identity
            # added (ungated rank-1 best-hit identity).
            "tcdb_best_hit_identity", "transported_metabolite_count",
            "go_transport_metabolite_count",
            # Literature "discusses" arm (Extension 1): always-present compact count.
            "discussed_in_publication_count",
            # Annotation-trust surface (spec section 3.6 / 6): protease +
            # family-domain routing signals. merops_evidence_score_max is
            # sparse and uncoalesced (null = no MEROPS call at all).
            "merops_classes", "ncbifam_family_count", "merops_evidence_score_max",
            # KG 3a rename tcdb_family_count -> tcdb_assignment_count (gated
            # KG precompute); CAZy family count unchanged.
            "tcdb_assignment_count", "cazy_family_count",
        }
        assert set(result["results"][0].keys()) == expected_keys


# ---------------------------------------------------------------------------
# gene_details
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGeneDetailsContract:
    def test_returns_envelope(self, conn):
        result = api.gene_details([KNOWN_GENE], conn=conn)
        assert isinstance(result, dict)
        assert "total_matching" in result
        assert "results" in result
        assert result["results"][0]["locus_tag"] == KNOWN_GENE

    def test_not_found_in_envelope(self, conn):
        result = api.gene_details(["NONEXISTENT_GENE_XYZ"], conn=conn)
        assert result["total_matching"] == 0
        assert "NONEXISTENT_GENE_XYZ" in result["not_found"]


# ---------------------------------------------------------------------------
# gene_homologs
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGeneHomologsContract:
    def test_returns_dict_with_envelope(self, conn):
        result = api.gene_homologs([KNOWN_GENE], conn=conn)
        assert isinstance(result, dict)
        for key in ("total_matching", "by_organism", "by_source",
                     "returned", "truncated", "offset", "not_found", "no_groups",
                     "top_cyanorak_roles", "top_cog_categories", "results"):
            assert key in result

    def test_result_keys_compact(self, conn):
        result = api.gene_homologs([KNOWN_GENE], conn=conn)
        assert len(result["results"]) >= 1
        expected_keys = {
            "locus_tag", "organism_name", "group_id",
            "consensus_gene_name", "consensus_product",
            "taxonomic_level", "source", "specificity_rank",
        }
        assert set(result["results"][0].keys()) == expected_keys

    def test_not_found(self, conn):
        result = api.gene_homologs(["NONEXISTENT_GENE_XYZ"], conn=conn)
        assert "NONEXISTENT_GENE_XYZ" in result["not_found"]
        assert result["total_matching"] == 0

    def test_summary_has_ontology_keys(self, conn):
        result = api.gene_homologs([KNOWN_GENE], summary=True, conn=conn)
        assert "top_cyanorak_roles" in result
        assert "top_cog_categories" in result
        for item in result["top_cyanorak_roles"]:
            assert "id" in item
            assert "name" in item
            assert "count" in item

    def test_verbose_has_ontology_columns(self, conn):
        result = api.gene_homologs([KNOWN_GENE], verbose=True, limit=1, conn=conn)
        row = result["results"][0]
        assert "cyanorak_roles" in row
        assert "cog_categories" in row
        assert isinstance(row["cyanorak_roles"], list)
        assert isinstance(row["cog_categories"], list)


# ---------------------------------------------------------------------------
# list_filter_values
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestListFilterValuesContract:
    def test_returns_dict_with_keys(self, conn):
        result = api.list_filter_values(conn=conn)
        assert isinstance(result, dict)
        for key in ("filter_type", "total_entries", "returned", "truncated", "results"):
            assert key in result

    def test_filter_type_in_result(self, conn):
        result = api.list_filter_values(conn=conn)
        assert result["filter_type"] == "gene_category"

    def test_results_have_value_count_keys(self, conn):
        result = api.list_filter_values(conn=conn)
        if result["results"]:
            assert "value" in result["results"][0]
            assert "count" in result["results"][0]


# ---------------------------------------------------------------------------
# list_organisms
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestListOrganismsContract:
    def test_returns_dict_with_results(self, conn):
        result = api.list_organisms(conn=conn)
        assert isinstance(result, dict)
        assert "total_entries" in result
        assert "results" in result
        assert len(result["results"]) >= 1

    def test_result_keys(self, conn):
        result = api.list_organisms(conn=conn)
        expected_keys = {
            "organism_name", "organism_type", "genus", "species", "strain",
            "clade", "ncbi_taxon_id", "gene_count", "publication_count",
            "experiment_count", "treatment_types", "omics_types",
            "background_factors", "clustering_analysis_count", "cluster_types",
        }
        # Superset check: sparse fields (reference_database, reference_proteome)
        # may be absent on most organisms
        assert set(result["results"][0].keys()) >= expected_keys


# ---------------------------------------------------------------------------
# search_ontology
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestSearchOntologyContract:
    def test_returns_dict_envelope(self, conn):
        result = api.search_ontology("DNA replication", "go_bp", conn=conn)
        assert isinstance(result, dict)
        assert "total_entries" in result
        assert "total_matching" in result
        assert "score_max" in result
        assert "score_median" in result
        assert "returned" in result
        assert "truncated" in result
        assert "offset" in result
        assert "results" in result
        assert result["total_matching"] >= 1

    def test_result_keys(self, conn):
        result = api.search_ontology("DNA replication", "go_bp", conn=conn)
        # Annotation-trust surface (spec section 6): compact gains gene_count
        # and organism_count. `ontology_type` is on every compact row —
        # single-ontology calls included (spec freeze notes v1.2).
        expected_keys = {
            "id", "name", "score", "level", "is_informative",
            "gene_count", "organism_count", "ontology_type",
        }
        assert len(result["results"]) >= 1
        assert set(result["results"][0].keys()) == expected_keys


# ---------------------------------------------------------------------------
# genes_by_ontology
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGenesByOntologyContract:
    def test_returns_dict_envelope(self, conn):
        result = api.genes_by_ontology(
            ontology="go_bp",
            organism="Prochlorococcus MED4",
            term_ids=["go:0006260"],
            conn=conn,
        )
        assert isinstance(result, dict)
        for key in (
            "ontology", "organism_name",
            "total_matching", "total_genes", "total_terms", "total_categories",
            "by_category", "by_level", "top_terms", "n_best_effort_terms",
            "not_found", "wrong_ontology", "wrong_level", "filtered_out",
            "returned", "truncated", "offset", "results",
            # 2d.4 across organisms
            "by_organism", "organisms_without_genes", "not_found_organisms",
        ):
            assert key in result, f"Missing envelope key: {key}"
        assert result["total_matching"] >= 1
        assert result["returned"] >= 1

    def test_result_keys(self, conn):
        result = api.genes_by_ontology(
            ontology="go_bp",
            organism="Prochlorococcus MED4",
            term_ids=["go:0006260"],
            conn=conn,
        )
        expected_keys = {
            "locus_tag", "gene_name", "product", "gene_category",
            "term_id", "term_name", "level", "is_informative",
            # 2d.4: compact organism_name on every row
            "organism_name",
            # Annotation-trust surface (spec section 0 / 6): `evidence` is the
            # one compact trust column. go_bp owns no other row column, so the
            # strip rule keeps interpro_type / call_class off this row.
            "evidence",
        }
        assert set(result["results"][0].keys()) == expected_keys

    def test_summary_mode(self, conn):
        result = api.genes_by_ontology(
            ontology="go_bp",
            organism="Prochlorococcus MED4",
            term_ids=["go:0006260"],
            summary=True,
            conn=conn,
        )
        assert result["results"] == []
        assert result["returned"] == 0
        assert result["total_matching"] >= 1

    def test_verbose_adds_columns(self, conn):
        result = api.genes_by_ontology(
            ontology="go_bp",
            organism="Prochlorococcus MED4",
            term_ids=["go:0006260"],
            verbose=True,
            limit=1,
            conn=conn,
        )
        row = result["results"][0]
        assert "function_description" in row

    def test_cross_organism_envelope_shape(self, conn):
        """2d.4: list scope -> organism_name None, by_organism rows sum to
        total_matching, top_terms carry organism_count."""
        result = api.genes_by_ontology(
            ontology="interpro",
            organism=["Prochlorococcus MED4", "Prochlorococcus MIT9313"],
            term_ids=["interpro:IPR063966"], interpro_type="FAMILY",
            limit=5, conn=conn,
        )
        assert result["organism_name"] is None
        assert result["not_found_organisms"] == []
        assert result["by_organism"]
        for b in result["by_organism"]:
            assert set(b) == {"organism_name", "gene_count", "term_count",
                              "row_count"}
        assert (sum(b["row_count"] for b in result["by_organism"])
                == result["total_matching"])
        assert all("organism_count" in t for t in result["top_terms"])
        assert all("organism_name" in r for r in result["results"])


# ---------------------------------------------------------------------------
# gene_ontology_terms
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGeneOntologyTermsContract:
    def test_returns_dict_envelope(self, conn):
        result = api.gene_ontology_terms(
            locus_tags=[KNOWN_GENE], organism="MED4", ontology="go_bp", conn=conn,
        )
        assert isinstance(result, dict)
        expected_keys = {
            "total_matching", "total_genes", "total_terms",
            "by_ontology", "by_term",
            "terms_per_gene_min", "terms_per_gene_max",
            "terms_per_gene_median",
            "returned", "truncated", "offset", "not_found", "no_terms",
            "results",
            "by_organism",  # 2d.7a
        }
        assert expected_keys <= set(result.keys())
        assert result["total_matching"] >= 1

    def test_results_have_expected_columns(self, conn):
        result = api.gene_ontology_terms(
            locus_tags=[KNOWN_GENE], organism="MED4", ontology="go_bp", conn=conn,
        )
        assert len(result["results"]) >= 1
        row = result["results"][0]
        for col in ("locus_tag", "term_id", "term_name"):
            assert col in row

    def test_not_found(self, conn):
        result = api.gene_ontology_terms(
            locus_tags=[KNOWN_GENE, "FAKE_GENE_999"], organism="MED4",
            ontology="go_bp", conn=conn,
        )
        assert "FAKE_GENE_999" in result["not_found"]

    def test_all_ontology(self, conn):
        result = api.gene_ontology_terms(
            locus_tags=[KNOWN_GENE], organism="MED4", ontology=None, conn=conn,
        )
        assert isinstance(result, dict)
        assert result["total_matching"] >= 1
        row = result["results"][0]
        assert "ontology_type" in row

    def test_single_ontology_filter(self, conn):
        result = api.gene_ontology_terms(
            locus_tags=[KNOWN_GENE], organism="MED4", ontology="go_bp", conn=conn,
        )
        assert isinstance(result, dict)
        assert result["total_matching"] >= 1


# ---------------------------------------------------------------------------
# run_cypher
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestRunCypherContract:
    def test_returns_envelope(self, conn):
        result = api.run_cypher(
            "MATCH (g:Gene) RETURN count(g) AS count", conn=conn,
        )
        assert isinstance(result, dict)
        assert set(result.keys()) >= {"returned", "truncated", "warnings", "results"}
        assert result["returned"] == 1
        assert "count" in result["results"][0]

    def test_write_blocked(self, conn):
        with pytest.raises(ValueError, match="Write operations"):
            api.run_cypher("CREATE (n:Test)", conn=conn)


# ---------------------------------------------------------------------------
# differential_expression_by_gene
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestDifferentialExpressionByGeneContract:
    def test_returns_dict_envelope(self, conn):
        result = api.differential_expression_by_gene(
            organism=KNOWN_ORGANISM, summary=True, conn=conn,
        )
        assert isinstance(result, dict)
        expected_keys = {
            "organism_name", "matching_genes", "total_matching",
            "rows_by_status", "median_abs_log2fc", "max_abs_log2fc",
            "experiment_count", "rows_by_treatment_type",
            "rows_by_background_factors", "rows_by_growth_phase",
            "by_table_scope",
            "top_categories", "experiments", "not_found", "no_expression",
            "filtered_out", "warnings",
            "not_found_experiments", "not_matched_experiments",
            "low_signal_row_count", "low_signal_excluded_count",
            "returned", "truncated", "offset", "results",
        }
        assert set(result.keys()) == expected_keys

    def test_rows_by_status_keys(self, conn):
        result = api.differential_expression_by_gene(
            organism=KNOWN_ORGANISM, summary=True, conn=conn,
        )
        rbs = result["rows_by_status"]
        assert set(rbs.keys()) == {"significant_up", "significant_down", "not_significant"}
        assert sum(rbs.values()) == result["total_matching"]

    def test_result_row_keys(self, conn):
        result = api.differential_expression_by_gene(
            locus_tags=[KNOWN_GENE], limit=1, conn=conn,
        )
        assert result["returned"] >= 1
        row = result["results"][0]
        expected_compact = {
            "locus_tag", "gene_name", "experiment_id", "treatment_type",
            "timepoint", "timepoint_hours", "timepoint_order",
            "log2fc", "padj", "rank", "rank_up", "rank_down",
            "expression_status",
        }
        assert expected_compact <= set(row.keys())

    def test_verbose_adds_columns(self, conn):
        result = api.differential_expression_by_gene(
            locus_tags=[KNOWN_GENE], verbose=True, limit=1, conn=conn,
        )
        row = result["results"][0]
        for col in ("product", "experiment_name", "treatment",
                     "gene_category", "omics_type"):
            assert col in row

    def test_experiment_summary_shape(self, conn):
        result = api.differential_expression_by_gene(
            organism=KNOWN_ORGANISM, summary=True, conn=conn,
        )
        assert result["experiment_count"] == len(result["experiments"])
        if result["experiments"]:
            exp = result["experiments"][0]
            assert "experiment_id" in exp
            assert "rows_by_status" in exp
            assert "matching_genes" in exp


# ---------------------------------------------------------------------------
# differential_expression_by_ortholog
# ---------------------------------------------------------------------------
KNOWN_GROUP = "cyanorak:CK_00000570"


@pytest.mark.kg
class TestDifferentialExpressionByOrthologContract:
    def test_returns_dict_envelope(self, conn):
        result = api.differential_expression_by_ortholog(
            group_ids=[KNOWN_GROUP], limit=5, conn=conn,
        )
        assert isinstance(result, dict)
        expected_keys = {
            "total_matching", "matching_genes", "matching_groups",
            "experiment_count", "median_abs_log2fc", "max_abs_log2fc",
            "results", "returned", "truncated", "offset",
            "by_organism", "rows_by_status", "rows_by_treatment_type",
            "rows_by_background_factors", "rows_by_growth_phase",
            "by_table_scope", "top_groups", "top_experiments",
            "not_found_groups", "not_matched_groups",
            "not_found_organisms", "not_matched_organisms",
            "not_found_experiments", "not_matched_experiments",
            "resolved_aliases", "warnings",
            "low_signal_row_count", "low_signal_excluded_count",
        }
        assert set(result.keys()) == expected_keys

    def test_rows_by_status_keys(self, conn):
        result = api.differential_expression_by_ortholog(
            group_ids=[KNOWN_GROUP], limit=5, conn=conn,
        )
        rbs = result["rows_by_status"]
        assert set(rbs.keys()) == {"significant_up", "significant_down", "not_significant"}
        assert sum(rbs.values()) == result["total_matching"]

    def test_result_row_keys_compact(self, conn):
        result = api.differential_expression_by_ortholog(
            group_ids=[KNOWN_GROUP], limit=1, conn=conn,
        )
        assert result["returned"] >= 1
        row = result["results"][0]
        expected_compact = {
            "group_id", "consensus_gene_name", "consensus_product",
            "experiment_id", "treatment_type", "organism_name",
            "coculture_partner", "timepoint", "timepoint_hours",
            "timepoint_order", "genes_with_expression", "total_genes",
            "significant_up", "significant_down", "not_significant",
        }
        assert expected_compact <= set(row.keys())

    def test_verbose_adds_columns(self, conn):
        result = api.differential_expression_by_ortholog(
            group_ids=[KNOWN_GROUP], verbose=True, limit=1, conn=conn,
        )
        row = result["results"][0]
        for col in ("experiment_name", "treatment", "omics_type",
                     "table_scope", "table_scope_detail"):
            assert col in row

    def test_top_groups_shape(self, conn):
        result = api.differential_expression_by_ortholog(
            group_ids=[KNOWN_GROUP], limit=1, conn=conn,
        )
        assert isinstance(result["top_groups"], list)
        if result["top_groups"]:
            tg = result["top_groups"][0]
            assert set(tg.keys()) == {
                "group_id", "consensus_gene_name", "consensus_product",
                "significant_genes", "total_genes",
            }

    def test_top_experiments_shape(self, conn):
        result = api.differential_expression_by_ortholog(
            group_ids=[KNOWN_GROUP], limit=1, conn=conn,
        )
        assert isinstance(result["top_experiments"], list)
        if result["top_experiments"]:
            te = result["top_experiments"][0]
            assert set(te.keys()) == {
                "experiment_id", "treatment_type", "organism_name",
                "significant_genes", "background_factors",
                "data_caveats", "fold_change_provenance",
            }

    def test_by_organism_shape(self, conn):
        result = api.differential_expression_by_ortholog(
            group_ids=[KNOWN_GROUP], limit=1, conn=conn,
        )
        assert isinstance(result["by_organism"], list)
        if result["by_organism"]:
            bo = result["by_organism"][0]
            assert "organism_name" in bo
            assert "count" in bo

    def test_diagnostic_fields_present(self, conn):
        result = api.differential_expression_by_ortholog(
            group_ids=[KNOWN_GROUP], conn=conn,
        )
        for field in ("not_found_groups", "not_matched_groups",
                       "not_found_organisms", "not_matched_organisms",
                       "not_found_experiments", "not_matched_experiments"):
            assert isinstance(result[field], list)


# ---------------------------------------------------------------------------
# list_publications
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestListPublicationsContract:
    def test_returns_dict_envelope(self, conn):
        result = api.list_publications(conn=conn)
        assert isinstance(result, dict)
        expected_keys = {
            "total_entries", "total_matching", "by_organism",
            "by_treatment_type", "by_omics_type", "by_cluster_type",
            "returned", "truncated", "offset", "results",
        }
        assert expected_keys <= set(result.keys())
        assert result["total_matching"] >= 15

    def test_result_keys(self, conn):
        result = api.list_publications(conn=conn)
        row = result["results"][0]
        for key in ("doi", "title", "authors", "year",
                     "experiment_count", "organisms",
                     "treatment_types", "omics_types",
                     "clustering_analysis_count", "cluster_types"):
            assert key in row

    def test_verbose_adds_abstract(self, conn):
        result = api.list_publications(verbose=True, limit=1, conn=conn)
        row = result["results"][0]
        assert "abstract" in row
        assert "description" in row
        assert "cluster_count" in row

    def test_organism_filter_narrows(self, conn):
        all_pubs = api.list_publications(conn=conn)
        filtered = api.list_publications(organism="MED4", conn=conn)
        assert filtered["total_matching"] <= all_pubs["total_matching"]
        assert filtered["total_matching"] >= 5


# ---------------------------------------------------------------------------
# list_experiments
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestListExperimentsContract:
    def test_returns_dict_envelope(self, conn):
        result = api.list_experiments(conn=conn)
        assert isinstance(result, dict)
        expected_keys = {
            "total_entries", "total_matching",
            "by_organism", "by_treatment_type", "by_omics_type",
            "by_publication", "by_table_scope", "by_cluster_type",
            "time_course_count",
            "returned", "truncated", "offset", "results",
        }
        assert expected_keys <= set(result.keys())
        assert result["total_matching"] >= 70

    def test_result_keys(self, conn):
        result = api.list_experiments(limit=1, conn=conn)
        row = result["results"][0]
        for key in ("experiment_id", "experiment_name",
                     "publication_doi", "organism_name",
                     "treatment_type", "omics_type",
                     "is_time_course", "table_scope",
                     "gene_count", "genes_by_status",
                     "clustering_analysis_count", "cluster_types"):
            assert key in row

    def test_verbose_adds_fields(self, conn):
        result = api.list_experiments(verbose=True, limit=1, conn=conn)
        row = result["results"][0]
        for key in ("publication_title", "treatment", "control", "cluster_count"):
            assert key in row

    def test_summary_mode(self, conn):
        result = api.list_experiments(summary=True, conn=conn)
        assert result["results"] == []
        assert result["returned"] == 0
        assert result["total_matching"] >= 70
        assert len(result["by_organism"]) >= 8

    def test_table_scope_filter(self, conn):
        result = api.list_experiments(
            table_scope=["significant_only"], conn=conn,
        )
        for row in result["results"]:
            assert row["table_scope"] == "significant_only"


# ---------------------------------------------------------------------------
# search_homolog_groups
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestSearchHomologGroupsContract:
    def test_returns_dict_envelope(self, conn):
        result = api.search_homolog_groups("photosynthesis", conn=conn)
        assert isinstance(result, dict)
        expected_keys = {
            "total_entries", "total_matching", "by_source", "by_level",
            "score_max", "score_median",
            "top_cyanorak_roles", "top_cog_categories",
            "returned", "truncated", "offset", "warnings", "results",
        }
        assert set(result.keys()) == expected_keys
        assert result["total_matching"] >= 5

    def test_facets_count_distinct_groups(self, conn):
        result = api.search_homolog_groups("nitrogen", summary=True, conn=conn)
        n = result["total_matching"]
        assert n > 0
        assert sum(r["count"] for r in result["by_source"]) == n
        assert sum(r["count"] for r in result["by_level"]) == n
        assert all(r["count"] <= n for r in result["top_cyanorak_roles"])
        assert all(r["count"] <= n for r in result["top_cog_categories"])

    def test_result_keys_compact(self, conn):
        result = api.search_homolog_groups("photosynthesis", conn=conn)
        expected_keys = {
            "group_id", "group_name", "consensus_gene_name",
            "consensus_product", "source", "taxonomic_level",
            "specificity_rank", "member_count", "organism_count", "score",
        }
        assert set(result["results"][0].keys()) == expected_keys

    def test_result_keys_verbose(self, conn):
        result = api.search_homolog_groups(
            "nitrogen", verbose=True, limit=1, conn=conn,
        )
        row = result["results"][0]
        for key in ("description", "functional_description",
                     "genera", "has_cross_genus_members"):
            assert key in row

    def test_by_source_shape(self, conn):
        result = api.search_homolog_groups("kinase", conn=conn)
        for b in result["by_source"]:
            assert "source" in b
            assert "count" in b

    def test_by_level_shape(self, conn):
        result = api.search_homolog_groups("kinase", conn=conn)
        for b in result["by_level"]:
            assert "taxonomic_level" in b
            assert "count" in b

    def test_summary_has_ontology_keys(self, conn):
        result = api.search_homolog_groups("photosynthesis", summary=True, conn=conn)
        assert "top_cyanorak_roles" in result
        assert "top_cog_categories" in result

    def test_verbose_has_ontology_columns(self, conn):
        result = api.search_homolog_groups(
            "photosynthesis", verbose=True, limit=1, conn=conn)
        row = result["results"][0]
        assert "cyanorak_roles" in row
        assert "cog_categories" in row
        assert isinstance(row["cyanorak_roles"], list)

    def test_ontology_filter(self, conn):
        result = api.search_homolog_groups(
            "photosystem", cyanorak_roles=["cyanorak.role:J.8"],
            summary=True, conn=conn)
        assert result["total_matching"] >= 1


# ---------------------------------------------------------------------------
# genes_by_homolog_group
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGenesByHomologGroupContract:
    KNOWN_GROUP = "cyanorak:CK_00000570"

    def test_returns_dict_envelope(self, conn):
        result = api.genes_by_homolog_group(
            group_ids=[self.KNOWN_GROUP], conn=conn,
        )
        assert isinstance(result, dict)
        expected_keys = {
            "total_matching", "total_genes", "total_categories",
            "genes_per_group_max", "genes_per_group_median",
            "by_organism", "by_clade", "top_categories", "top_groups",
            "not_found_groups", "not_matched_groups",
            "not_found_organisms", "not_matched_organisms",
            "returned", "truncated", "offset", "results",
            "resolved_aliases", "warnings",
        }
        assert set(result.keys()) == expected_keys

    def test_result_keys_compact(self, conn):
        result = api.genes_by_homolog_group(
            group_ids=[self.KNOWN_GROUP], conn=conn,
        )
        expected_keys = {
            "locus_tag", "gene_name", "product",
            "organism_name", "gene_category", "group_id",
        }
        assert set(result["results"][0].keys()) == expected_keys

    def test_result_keys_verbose(self, conn):
        result = api.genes_by_homolog_group(
            group_ids=[self.KNOWN_GROUP], verbose=True, limit=1, conn=conn,
        )
        row = result["results"][0]
        for key in ("gene_summary", "function_description",
                     "consensus_product", "source"):
            assert key in row

    def test_not_found(self, conn):
        result = api.genes_by_homolog_group(
            group_ids=["FAKE_GROUP_XYZ"], conn=conn,
        )
        assert "FAKE_GROUP_XYZ" in result["not_found_groups"]
        assert result["total_matching"] == 0

    def test_by_organism_shape(self, conn):
        result = api.genes_by_homolog_group(
            group_ids=[self.KNOWN_GROUP], conn=conn,
        )
        assert len(result["by_organism"]) >= 1
        for b in result["by_organism"]:
            assert "organism_name" in b
            assert "count" in b


# ---------------------------------------------------------------------------
# gene_response_profile
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGeneResponseProfileContract:
    def test_returns_dict_envelope(self, conn):
        result = api.gene_response_profile(
            locus_tags=[KNOWN_GENE], conn=conn,
        )
        assert isinstance(result, dict)
        expected_keys = {
            "organism_name", "genes_queried", "genes_with_response",
            "not_found", "no_expression", "filtered_out", "warnings",
            "low_signal_excluded_count",
            "returned", "offset", "truncated", "results",
        }
        assert set(result.keys()) == expected_keys

    def test_result_structure(self, conn):
        result = api.gene_response_profile(
            locus_tags=[KNOWN_GENE], conn=conn,
        )
        assert result["returned"] >= 1
        gene = result["results"][0]
        for key in ("locus_tag", "gene_name", "product", "gene_category",
                     "groups_responded", "groups_not_responded",
                     "groups_not_known", "response_summary"):
            assert key in gene

    def test_response_summary_fields(self, conn):
        result = api.gene_response_profile(
            locus_tags=[KNOWN_GENE], conn=conn,
        )
        gene = result["results"][0]
        if gene["response_summary"]:
            entry = next(iter(gene["response_summary"].values()))
            for key in ("experiments_total", "experiments_tested",
                         "experiments_up", "experiments_down",
                         "timepoints_total", "timepoints_tested",
                         "timepoints_up", "timepoints_down"):
                assert key in entry


# ---------------------------------------------------------------------------
# list_clustering_analyses
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestListClusteringAnalysesContract:
    def test_returns_dict_envelope(self, conn):
        result = api.list_clustering_analyses(conn=conn)
        expected_keys = {
            "total_entries", "total_matching",
            "by_organism", "by_cluster_type", "by_treatment_type",
            "by_background_factors", "by_omics_type",
            "score_max", "score_median",
            "returned", "offset", "truncated", "results",
        }
        assert expected_keys <= set(result.keys())
        assert result["total_entries"] >= 2

    def test_search_text(self, conn):
        result = api.list_clustering_analyses(
            search_text="starvation", conn=conn)
        assert result["total_matching"] >= 1
        assert result["score_max"] is not None

    def test_organism_filter(self, conn):
        result = api.list_clustering_analyses(
            organism="MED4", conn=conn)
        assert result["total_matching"] >= 1

    def test_result_keys_compact(self, conn):
        result = api.list_clustering_analyses(limit=1, conn=conn)
        if result["results"]:
            expected = {
                "analysis_id", "name", "organism_name",
                "cluster_method", "cluster_type", "cluster_count",
                "total_gene_count", "treatment_type",
                "background_factors", "omics_type",
                "experiment_ids", "clusters",
            }
            assert expected <= set(result["results"][0].keys())

    def test_result_keys_verbose(self, conn):
        result = api.list_clustering_analyses(
            verbose=True, limit=1, conn=conn)
        if result["results"]:
            for key in ("treatment", "light_condition",
                        "experimental_context"):
                assert key in result["results"][0]

    def test_inline_clusters_present(self, conn):
        result = api.list_clustering_analyses(limit=1, conn=conn)
        if result["results"]:
            clusters = result["results"][0]["clusters"]
            assert isinstance(clusters, list)
            if clusters:
                expected_cluster_keys = {"cluster_id", "name", "member_count"}
                assert expected_cluster_keys <= set(clusters[0].keys())

    def test_summary_mode(self, conn):
        result = api.list_clustering_analyses(summary=True, conn=conn)
        assert result["results"] == []
        assert result["returned"] == 0
        assert result["total_matching"] >= 2


# ---------------------------------------------------------------------------
# gene_clusters_by_gene
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGeneClustersByGeneContract:
    def test_returns_dict_envelope(self, conn):
        result = api.gene_clusters_by_gene(
            locus_tags=["PMM0370"], conn=conn)
        expected_keys = {
            "total_matching", "total_clusters",
            "genes_with_clusters", "genes_without_clusters",
            "not_found", "not_matched",
            "by_cluster_type", "by_treatment_type",
            "by_background_factors", "by_analysis",
            "returned", "offset", "truncated", "results",
            "by_organism",  # 2d.7a
        }
        assert expected_keys <= set(result.keys())

    def test_known_gene_has_cluster(self, conn):
        result = api.gene_clusters_by_gene(
            locus_tags=["PMM0370"], conn=conn)
        assert result["genes_with_clusters"] >= 1
        assert result["total_clusters"] >= 1

    def test_result_keys_compact(self, conn):
        result = api.gene_clusters_by_gene(
            locus_tags=["PMM0370"], conn=conn)
        if result["results"]:
            expected = {
                "locus_tag", "gene_name", "cluster_id", "cluster_name",
                "cluster_type", "membership_score",
                "analysis_id", "analysis_name",
                "treatment_type", "background_factors",
            }
            assert expected <= set(result["results"][0].keys())

    def test_result_keys_verbose(self, conn):
        result = api.gene_clusters_by_gene(
            locus_tags=["PMM0370"], verbose=True, conn=conn)
        if result["results"]:
            for key in ("cluster_functional_description",
                        "cluster_expression_dynamics",
                        "cluster_temporal_pattern",
                        "cluster_method", "member_count"):
                assert key in result["results"][0]

    def test_by_analysis_in_envelope(self, conn):
        result = api.gene_clusters_by_gene(
            locus_tags=["PMM0370"], conn=conn)
        assert "by_analysis" in result
        assert isinstance(result["by_analysis"], list)

    def test_unknown_gene_in_not_found(self, conn):
        result = api.gene_clusters_by_gene(
            locus_tags=["PMM0370", "FAKE_GENE_XYZ"],
            conn=conn)
        assert "FAKE_GENE_XYZ" in result["not_found"]


# ---------------------------------------------------------------------------
# genes_in_cluster
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGenesInClusterContract:
    def test_returns_dict_envelope(self, conn):
        result = api.genes_in_cluster(
            cluster_ids=["cluster:msb4100087:med4_kmeans_nstarvation:8"],
            conn=conn)
        expected_keys = {
            "total_matching", "by_organism", "by_cluster",
            "top_categories", "genes_per_cluster_max",
            "genes_per_cluster_median",
            "not_found_clusters", "not_matched_clusters",
            "returned", "offset", "truncated", "results",
        }
        assert expected_keys <= set(result.keys())

    def test_known_cluster_has_members(self, conn):
        result = api.genes_in_cluster(
            cluster_ids=["cluster:msb4100087:med4_kmeans_nstarvation:8"],
            conn=conn)
        assert result["total_matching"] == 37

    def test_result_keys_compact(self, conn):
        result = api.genes_in_cluster(
            cluster_ids=["cluster:msb4100087:med4_kmeans_nstarvation:8"],
            limit=1, conn=conn)
        expected = {"locus_tag", "gene_name", "product", "gene_category",
                    "organism_name", "cluster_id", "cluster_name",
                    "membership_score"}
        assert expected <= set(result["results"][0].keys())

    def test_analysis_id_mode(self, conn):
        result = api.genes_in_cluster(
            analysis_id="clustering_analysis:msb4100087:med4_kmeans_nstarvation",
            conn=conn)
        assert result["total_matching"] >= 1
        assert "analysis_name" in result

    def test_verbose_keys(self, conn):
        result = api.genes_in_cluster(
            cluster_ids=["cluster:msb4100087:med4_kmeans_nstarvation:8"],
            verbose=True, limit=1, conn=conn)
        if result["results"]:
            for key in ("gene_function_description",
                        "cluster_functional_description",
                        "cluster_expression_dynamics",
                        "cluster_temporal_pattern"):
                assert key in result["results"][0]

    def test_unknown_cluster_in_not_found(self, conn):
        result = api.genes_in_cluster(
            cluster_ids=["cluster:fake:id"], conn=conn)
        assert "cluster:fake:id" in result["not_found_clusters"]


@pytest.mark.kg
class TestClusterEnrichmentContract:
    """Verify cluster_enrichment return shape against live KG."""

    def test_envelope_keys(self, conn):
        from multiomics_explorer.api import list_clustering_analyses, cluster_enrichment
        analyses = list_clustering_analyses(organism=KNOWN_ORGANISM, limit=1, conn=conn)
        if not analyses["results"]:
            pytest.skip("No clustering analyses in KG")
        analysis = analyses["results"][0]
        result = cluster_enrichment(
            analysis_id=analysis["analysis_id"],
            organism=analysis["organism_name"],
            ontology="cyanorak_role",
            level=1,
            pvalue_cutoff=0.99,
            conn=conn,
        )
        envelope = result.to_envelope()
        assert isinstance(envelope, dict)
        for key in ("analysis_id", "organism_name", "ontology", "total_matching",
                     "returned", "truncated", "not_found", "not_matched",
                     "clusters_skipped", "results", "n_significant"):
            assert key in envelope, f"Missing key: {key}"
        # background_mode moved to enrichment_params
        assert "background_mode" in envelope["enrichment_params"]

    def test_result_row_keys(self, conn):
        from multiomics_explorer.api import list_clustering_analyses, cluster_enrichment
        analyses = list_clustering_analyses(organism=KNOWN_ORGANISM, limit=1, conn=conn)
        if not analyses["results"]:
            pytest.skip("No clustering analyses in KG")
        analysis = analyses["results"][0]
        result = cluster_enrichment(
            analysis_id=analysis["analysis_id"],
            organism=analysis["organism_name"],
            ontology="cyanorak_role",
            level=1,
            pvalue_cutoff=0.99,
            conn=conn,
        )
        envelope = result.to_envelope()
        if not envelope["results"]:
            pytest.skip("No enrichment results (insufficient data)")
        row = envelope["results"][0]
        for key in ("cluster", "cluster_id", "term_id", "term_name",
                     "gene_ratio", "bg_ratio", "pvalue", "p_adjust",
                     "count", "bg_count", "fold_enrichment"):
            assert key in row, f"Missing row key: {key}"


# ---------------------------------------------------------------------------
# gene_derived_metrics
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGeneDerivedMetricsContract:
    """Pin envelope shape + result keys; fail fast on accidental drift."""

    EXPECTED_ENVELOPE_KEYS = {
        "total_matching", "total_derived_metrics",
        "genes_with_metrics", "genes_without_metrics",
        "not_found", "not_matched",
        "by_value_kind", "by_metric_type", "by_metric",
        "by_compartment", "by_treatment_type",
        "by_background_factors", "by_publication", "warnings",
        "returned", "offset", "truncated", "results",
        "by_organism",  # 2d.7a
    }

    EXPECTED_COMPACT_RESULT_KEYS = {
        "locus_tag", "gene_name", "derived_metric_id", "value_kind",
        "name", "value", "rankable", "has_p_value",
        "rank_by_metric", "metric_percentile", "metric_bucket",
        # adjusted_p_value, significant: deferred from Cypher today; not in
        # raw rows (Pydantic default=None fills them at the wrapper layer)
    }

    EXPECTED_VERBOSE_ADD_KEYS = {
        "metric_type", "field_description", "unit", "allowed_categories",
        "compartment", "treatment_type", "background_factors",
        "publication_doi", "treatment", "light_condition",
        "experimental_context",
        "organism_name",  # 2d.7a
        # p_value: deferred — not in raw rows today
    }

    def test_envelope_keys_compact(self, conn):
        data = api.gene_derived_metrics(["PMM1714"], limit=1, conn=conn)
        assert set(data.keys()) == self.EXPECTED_ENVELOPE_KEYS

    def test_compact_result_keys(self, conn):
        data = api.gene_derived_metrics(["PMM1714"], limit=1, conn=conn)
        assert len(data["results"]) >= 1
        assert set(data["results"][0].keys()) == self.EXPECTED_COMPACT_RESULT_KEYS

    def test_verbose_result_keys(self, conn):
        data = api.gene_derived_metrics(["PMM1714"], limit=1, verbose=True, conn=conn)
        expected = self.EXPECTED_COMPACT_RESULT_KEYS | self.EXPECTED_VERBOSE_ADD_KEYS
        assert set(data["results"][0].keys()) == expected


# ---------------------------------------------------------------------------
# genes_by_numeric_metric
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGenesByNumericMetricContract:
    """Pin envelope shape + result keys + per-by_metric entry shape +
    per-excluded_derived_metrics entry shape. Fail fast on accidental drift.
    """

    EXPECTED_ENVELOPE_KEYS = {
        "total_matching", "total_derived_metrics", "total_genes",
        "by_organism", "by_compartment", "by_publication",
        "by_experiment", "by_metric", "top_categories",
        "genes_per_metric_max", "genes_per_metric_median",
        "not_found_ids", "not_matched_ids",
        "not_found_metric_types", "not_matched_metric_types",
        "not_matched_organism",
        "excluded_derived_metrics", "warnings",
        "returned", "offset", "truncated", "results",
    }  # 22 keys

    EXPECTED_COMPACT_RESULT_KEYS = {
        # Identity / routing (4) — organism_name moved to verbose (2b.2 T5)
        "locus_tag", "gene_name", "product", "gene_category",
        # DM identity (1) — name moved to verbose (2b.2 T5)
        "derived_metric_id",
        # Numeric value + rankable extras (4)
        "value", "rank_by_metric", "metric_percentile", "metric_bucket",
        # adjusted_p_value, significant: Pydantic-only forward-compat
        # (default=None at wrapper layer; not in raw rows today)
    }  # 9 raw + 2 forward-compat = 11 surfaced via wrapper

    EXPECTED_VERBOSE_ADD_KEYS = {
        # Gate echoes + name/organism_name (5) — parent-constant, dropped
        # from compact and moved behind verbose (llm-review 2b.2 Task 5);
        # all also live in `by_metric` / `by_organism`.
        "name", "value_kind", "rankable", "has_p_value", "organism_name",
        "metric_type", "field_description", "unit", "compartment",
        "experiment_id", "publication_doi", "treatment_type",
        "background_factors", "treatment", "light_condition",
        "experimental_context", "gene_function_description", "gene_summary",
        # p_value: deferred — not in raw rows today (Pydantic-only)
    }  # 18 verbose adds

    EXPECTED_BY_METRIC_KEYS = {
        "derived_metric_id", "name", "metric_type", "value_kind", "count",
        # Filtered slice
        "value_min", "value_q1", "value_median", "value_q3", "value_max",
        # Full DM (precomputed)
        "dm_value_min", "dm_value_q1", "dm_value_median", "dm_value_q3",
        "dm_value_max",
        # Rank distribution
        "rank_min", "rank_max",
    }  # 17 keys

    EXPECTED_EXCLUDED_DM_KEYS = {
        "derived_metric_id", "metric_type", "rankable", "has_p_value",
        "reason",
    }  # 5 keys

    def test_envelope_keys(self, conn):
        data = api.genes_by_numeric_metric(
            metric_types=["damping_ratio"], limit=1, conn=conn)
        assert set(data.keys()) == self.EXPECTED_ENVELOPE_KEYS

    def test_envelope_keys_summary_only(self, conn):
        """Same envelope keys must surface with summary=True (results=[])."""
        data = api.genes_by_numeric_metric(
            metric_types=["damping_ratio"], summary=True, conn=conn)
        assert set(data.keys()) == self.EXPECTED_ENVELOPE_KEYS

    def test_excluded_and_warnings_always_present(self, conn):
        """Even when no exclusions, envelope carries empty list — never absent."""
        data = api.genes_by_numeric_metric(
            metric_types=["damping_ratio"], limit=1, conn=conn)
        assert data["excluded_derived_metrics"] == []
        assert data["warnings"] == []
        assert isinstance(data["excluded_derived_metrics"], list)
        assert isinstance(data["warnings"], list)

    def test_compact_result_keys(self, conn):
        data = api.genes_by_numeric_metric(
            metric_types=["damping_ratio"], limit=1, conn=conn)
        assert len(data["results"]) >= 1
        assert set(data["results"][0].keys()) == self.EXPECTED_COMPACT_RESULT_KEYS

    def test_verbose_result_keys(self, conn):
        data = api.genes_by_numeric_metric(
            metric_types=["damping_ratio"], limit=1, verbose=True, conn=conn)
        expected = (
            self.EXPECTED_COMPACT_RESULT_KEYS | self.EXPECTED_VERBOSE_ADD_KEYS
        )
        assert set(data["results"][0].keys()) == expected

    def test_by_metric_entry_keys(self, conn):
        data = api.genes_by_numeric_metric(
            metric_types=["damping_ratio"], limit=1, conn=conn)
        assert len(data["by_metric"]) >= 1
        assert set(data["by_metric"][0].keys()) == self.EXPECTED_BY_METRIC_KEYS

    def test_excluded_dm_entry_keys(self, conn):
        """Trigger soft-exclude (mixed rankable + metric_bucket) to populate
        the excluded_derived_metrics list, then pin its per-entry shape."""
        data = api.genes_by_numeric_metric(
            metric_types=["damping_ratio", "peak_time_protein_h"],
            metric_bucket=["top_decile"], limit=1, conn=conn)
        assert len(data["excluded_derived_metrics"]) >= 1
        entry = data["excluded_derived_metrics"][0]
        assert set(entry.keys()) == self.EXPECTED_EXCLUDED_DM_KEYS


# ---------------------------------------------------------------------------
# list_metabolites — chemistry slice-1 Tool #1
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestListMetabolitesContract:
    """Pin the envelope + per-row schema for list_metabolites."""

    def test_empty_match_has_empty_paper_count_facet(self, conn):
        r = api.list_metabolites(
            metabolite_ids=["chebi.role:33229"], summary=True, conn=conn)
        assert r["total_matching"] == 0
        assert r["by_measurement_coverage"]["by_paper_count"] == []

    EXPECTED_ENVELOPE_KEYS = {
        "total_entries", "total_matching",
        "top_organisms", "top_metabolite_pathways", "by_evidence_source",
        "xref_coverage", "mass_stats",
        "score_max", "score_median",
        "returned", "offset", "truncated", "not_found", "results",
    }

    EXPECTED_COMPACT_RESULT_KEYS = {
        "metabolite_id", "name", "formula", "elements", "mass",
        "catalyst_gene_count", "organism_count", "transporter_count",
        "transporter_gene_count",
        "evidence_sources", "pathway_ids", "pathway_count",
    }

    # chebi_id is sparse — present only when not None — so it's not in the
    # required compact set above. Verbose adds the cross-DB IDs + names.
    EXPECTED_VERBOSE_ADD_KEYS = {
        "inchikey", "smiles", "mnxm_id", "hmdb_id", "pathway_names",
    }

    EXPECTED_NOT_FOUND_KEYS = {
        "metabolite_ids", "organism_names", "pathway_ids", "elements",
    }

    EXPECTED_XREF_COVERAGE_KEYS = {"with_chebi", "with_hmdb", "with_mnxm"}
    EXPECTED_MASS_STATS_KEYS = {"mass_min", "mass_median", "mass_max"}

    def test_returns_dict_envelope(self, conn):
        result = api.list_metabolites(conn=conn)
        assert isinstance(result, dict)
        assert self.EXPECTED_ENVELOPE_KEYS <= set(result.keys())
        assert result["total_matching"] >= 1

    def test_envelope_keys_summary_mode(self, conn):
        """Summary mode preserves the full envelope shape (results=[])."""
        result = api.list_metabolites(summary=True, conn=conn)
        assert self.EXPECTED_ENVELOPE_KEYS <= set(result.keys())
        assert result["results"] == []
        assert result["returned"] == 0

    def test_compact_result_keys(self, conn):
        result = api.list_metabolites(limit=1, conn=conn)
        assert len(result["results"]) >= 1
        row_keys = set(result["results"][0].keys())
        # compact set must be present (chebi_id is sparse)
        assert self.EXPECTED_COMPACT_RESULT_KEYS <= row_keys

    def test_verbose_result_keys(self, conn):
        result = api.list_metabolites(limit=1, verbose=True, conn=conn)
        row_keys = set(result["results"][0].keys())
        expected = (
            self.EXPECTED_COMPACT_RESULT_KEYS
            | self.EXPECTED_VERBOSE_ADD_KEYS
        )
        assert expected <= row_keys

    def test_not_found_typed_dict_shape(self, conn):
        """`not_found` is a typed dict with all 3 buckets even when empty."""
        result = api.list_metabolites(conn=conn)
        assert isinstance(result["not_found"], dict)
        assert set(result["not_found"].keys()) == self.EXPECTED_NOT_FOUND_KEYS
        for v in result["not_found"].values():
            assert isinstance(v, list)

    def test_not_found_metabolite_ids_populated(self, conn):
        """Unknown metabolite ID surfaces in not_found.metabolite_ids."""
        result = api.list_metabolites(
            metabolite_ids=["kegg.compound:C99999"], conn=conn,
        )
        assert result["not_found"]["metabolite_ids"] == [
            "kegg.compound:C99999"
        ]

    def test_xref_coverage_shape(self, conn):
        result = api.list_metabolites(conn=conn)
        assert isinstance(result["xref_coverage"], dict)
        assert set(result["xref_coverage"].keys()) == (
            self.EXPECTED_XREF_COVERAGE_KEYS
        )

    def test_mass_stats_shape(self, conn):
        result = api.list_metabolites(conn=conn)
        assert isinstance(result["mass_stats"], dict)
        assert set(result["mass_stats"].keys()) == self.EXPECTED_MASS_STATS_KEYS

    def test_search_populates_score_fields(self, conn):
        """Search mode adds `score` per row + score_max/score_median envelope."""
        result = api.list_metabolites(search_text="glucose", conn=conn)
        assert len(result["results"]) >= 1
        assert "score" in result["results"][0]
        assert result["score_max"] is not None
        assert result["score_median"] is not None

    def test_no_search_score_fields_none(self, conn):
        """Without search, envelope score_* fields are None."""
        result = api.list_metabolites(limit=1, conn=conn)
        assert result["score_max"] is None
        assert result["score_median"] is None

    def test_evidence_sources_filter_narrows(self, conn):
        all_m = api.list_metabolites(conn=conn)
        filtered = api.list_metabolites(
            evidence_sources=["transport"], conn=conn,
        )
        assert filtered["total_matching"] <= all_m["total_matching"]
        assert filtered["total_matching"] >= 1

    def test_invalid_evidence_source_raises(self, conn):
        with pytest.raises(ValueError, match="evidence_sources"):
            api.list_metabolites(
                evidence_sources=["not_a_real_source"], conn=conn,
            )

    def test_empty_search_raises(self, conn):
        with pytest.raises(ValueError, match="search"):
            api.list_metabolites(search_text="   ", conn=conn)

    def test_phase1_per_row_measurement_fields_present(self, conn):
        """Phase 1 §6.6: measurement-rollup pass-through fields are
        emitted on every row (default-empty on unmeasured)."""
        result = api.list_metabolites(limit=5, conn=conn)
        assert len(result["results"]) >= 1
        for row in result["results"]:
            for key in (
                "measured_assay_count", "measured_paper_count",
                "measured_organisms", "measured_compartments",
            ):
                assert key in row, f"missing per-row key: {key}"
            # Defaults: ints are 0, lists are []
            assert isinstance(row["measured_assay_count"], int)
            assert isinstance(row["measured_paper_count"], int)
            assert isinstance(row["measured_organisms"], list)
            assert isinstance(row["measured_compartments"], list)

    def test_phase1_envelope_by_measurement_coverage_pydantic_shape(self, conn):
        """Phase 1 §6.6: by_measurement_coverage envelope conforms to the
        Pydantic boundary contract — sub-rollup rows shaped as
        `{paper_count, count}` and `{compartment, count}` (NOT apoc's
        raw `{item, count}` shape). Going through the MCP Pydantic
        wrapper validates this end-to-end."""
        from multiomics_explorer.mcp_server.tools import (
            ListMetabolitesResponse,
        )

        result = api.list_metabolites(summary=True, conn=conn)
        assert "by_measurement_coverage" in result
        cov = result["by_measurement_coverage"]
        assert "by_paper_count" in cov
        assert "by_compartment" in cov
        # Per-bucket key shape (would fail with raw apoc {item, count}).
        for b in cov["by_paper_count"]:
            assert set(b.keys()) == {"paper_count", "count"}
            assert isinstance(b["paper_count"], int)
            assert isinstance(b["count"], int)
        for b in cov["by_compartment"]:
            assert set(b.keys()) == {"compartment", "count"}
            assert isinstance(b["compartment"], str)
            assert isinstance(b["count"], int)

        # Final round-trip: full envelope passes Pydantic validation.
        # This is the boundary the MCP server crosses on every call.
        validated = ListMetabolitesResponse(**result)
        assert validated.by_measurement_coverage is not None

    def test_phase1_measurement_coverage_live_kg_counts(self, conn):
        """Phase 1 §6.6 verification cases: 3111 unmeasured + 99 single-paper
        + 8 dual-paper = 3218 total metabolites. Live KG sanity-check."""
        result = api.list_metabolites(summary=True, conn=conn)
        cov = result["by_measurement_coverage"]
        buckets = {b["paper_count"]: b["count"] for b in cov["by_paper_count"]}
        # Allow ±50 tolerance — total can drift between rebuilds.
        assert buckets.get(0, 0) >= 2900, "≥2900 unmeasured metabolites expected"
        assert buckets.get(1, 0) >= 50, "≥50 single-paper metabolites expected"
        assert buckets.get(2, 0) >= 1, "≥1 dual-paper metabolites expected"
        # Compartment sub-rollup is non-empty (107 measured metabolites).
        compartments = {b["compartment"] for b in cov["by_compartment"]}
        assert "whole_cell" in compartments
        assert "extracellular" in compartments


@pytest.mark.kg
class TestPhase1PlumbingContract:
    """Cross-tool live-KG verification of Phase 1 P0 plumbing additions
    (spec §6.1 - §6.6). Catches Cypher / api / Pydantic boundary issues
    that mocked unit tests miss."""

    def test_gene_overview_evidence_sources_on_transport_only_gene(self, conn):
        """Spec §6.1: a transport-only gene (reaction_count=0) must NOT have
        'metabolism' in evidence_sources — the path-existence Cypher
        correctly distinguishes from metabolite-level rollup. TCDB cleanup:
        PMM0392 has no direct TCDB system post-3a, so the exemplar is cynD
        PMM0372 (2 direct systems, 3 metabolites)."""
        result = api.gene_overview(["PMM0372"], conn=conn)
        assert result["total_matching"] == 1
        row = result["results"][0]
        assert row["reaction_count"] == 0
        assert "transporter_count" not in row
        assert row["tcdb_assignment_count"] == 2
        assert row["transported_metabolite_count"] == 3
        assert "metabolism" not in row["evidence_sources"], (
            f"PMM0372 has reaction_count=0 but evidence_sources contains "
            f"'metabolism' — path-existence Cypher regression. "
            f"Got: {row['evidence_sources']}"
        )
        assert "transport" in row["evidence_sources"]

    def test_gene_overview_evidence_sources_on_reaction_only_gene(self, conn):
        """Spec §6.1: PMM0001 (housekeeping reaction gene) has
        evidence_sources=['metabolism']."""
        result = api.gene_overview(["PMM0001"], conn=conn)
        row = result["results"][0]
        assert row["reaction_count"] >= 1
        assert "metabolism" in row["evidence_sources"]

    def test_gene_overview_envelope_has_chemistry(self, conn):
        """Spec §6.1: envelope `has_chemistry` counts genes with non-empty
        evidence_sources."""
        result = api.gene_overview(
            ["PMM0372", "PMM0001", "PMM1428"], conn=conn,
        )
        # PMM0372 (direct TCDB) + PMM0001 have chemistry; PMM1428 (EVE
        # domain) does not.
        assert result["has_chemistry"] == 2

    def test_list_filter_values_omics_type_includes_metabolomics(self, conn):
        """Spec §6.5: omics_type filter type returns the full canonical
        enum, including METABOLOMICS."""
        result = api.list_filter_values(filter_type="omics_type", conn=conn)
        assert result["filter_type"] == "omics_type"
        values = {r["value"] for r in result["results"]}
        assert "METABOLOMICS" in values
        assert "RNASEQ" in values
        assert "PROTEOMICS" in values

    def test_list_filter_values_evidence_source_four_values(self, conn):
        """Spec §6.5: evidence_source filter returns metabolism / transport /
        metabolomics with non-zero counts; + go_transport (GO transport
        substrates, KG 2026-10-18T18:40Z)."""
        result = api.list_filter_values(filter_type="evidence_source", conn=conn)
        values = {r["value"] for r in result["results"]}
        assert values == {"metabolism", "transport", "metabolomics", "go_transport"}
        for r in result["results"]:
            assert r["count"] > 0

    def test_list_organisms_envelope_by_measurement_capability(self, conn):
        """Spec §6.4: envelope by_measurement_capability is binary
        {has_metabolomics, no_metabolomics}."""
        result = api.list_organisms(summary=True, conn=conn)
        assert "by_measurement_capability" in result
        cap = result["by_measurement_capability"]
        assert "has_metabolomics" in cap
        assert "no_metabolomics" in cap
        # ≥4 organisms have metabolomics today (MIT9301, MIT9313, MIT0801, MIT9303)
        assert cap["has_metabolomics"] >= 4
        # Sums to total
        assert cap["has_metabolomics"] + cap["no_metabolomics"] == result["total_matching"]


# ---------------------------------------------------------------------------
# Phase 5 metabolites-by-assay slice — Pydantic Response contract validation.
# These tests catch field-name / shape mismatches between the api/ rollup
# and the wrapper-layer Pydantic Response models. The Response models are
# defined inside `register_tools()`, so we obtain them via signature
# introspection on the registered tool functions.
# ---------------------------------------------------------------------------
def _response_class_for(tool_name: str):
    """Return the Pydantic Response class for a tool registered via
    `register_tools()`. Read off the registered tool's return annotation."""
    import asyncio
    import inspect
    from fastmcp import FastMCP
    from multiomics_explorer.mcp_server.tools import register_tools

    mcp = FastMCP("contract-probe")
    register_tools(mcp)
    tool = asyncio.run(mcp.get_tool(tool_name))
    return inspect.signature(tool.fn).return_annotation


_MIT9313_CHITOSAN_ASSAY = (
    "metabolite_assay:pnas.2213271120:"
    "metabolites_intracellular_mit9313:cellular_concentration"
)
_MSYSTEMS_PRESENCE_FLAGS_ASSAY = (
    "metabolite_assay:msystems.01261-22:"
    "presence_flags_table_s2:presence_flag_intracellular"
)
_PEP_ID = "kegg.compound:C00074"


@pytest.mark.kg
class TestMetabolitesByQuantifiesAssayContract:
    """Pin the api/ envelope shape + verify the wrapper Pydantic Response
    accepts live-KG output. Catches field-name / sub-model misalignment."""

    EXPECTED_ENVELOPE_KEYS = {
        "results", "total_matching",
        "by_detection_status", "by_metric_bucket", "by_assay", "by_stereo_assignment",
        "by_compartment", "by_organism", "by_metric",
        "excluded_assays", "warnings", "not_found",
        "returned", "offset", "truncated", "resolved_aliases",
    }  # 15 keys

    def test_envelope_keys(self, conn):
        result = api.metabolites_by_quantifies_assay(
            assay_ids=[_MIT9313_CHITOSAN_ASSAY], limit=1, conn=conn)
        assert set(result.keys()) == self.EXPECTED_ENVELOPE_KEYS

    def test_response_validates_against_live_kg(self, conn):
        """Full Pydantic Response model accepts live-KG api/ output.
        Fails if any sub-model field name / type mismatches the api rollup
        (e.g. the recent `metric_bucket → bucket` rename in MqaByMetricBucket).
        """
        ResponseCls = _response_class_for("metabolites_by_quantifies_assay")
        result = api.metabolites_by_quantifies_assay(
            assay_ids=[_MIT9313_CHITOSAN_ASSAY], limit=5, conn=conn)
        validated = ResponseCls(**result)
        assert validated.total_matching == 64
        assert validated.returned == 5
        assert len(validated.by_detection_status) == 3
        assert len(validated.by_metric_bucket) == 4
        # by_metric pairs full-assay precomputed range with filtered slice.
        assert len(validated.by_metric) >= 1
        bm = validated.by_metric[0]
        assert bm.assay_id == _MIT9313_CHITOSAN_ASSAY
        assert bm.assay_value_max == pytest.approx(0.4465, abs=0.01)
        assert bm.rankable is True
        # Structured not_found per parent §13.6.
        assert validated.not_found.assay_ids == []
        assert validated.not_found.metabolite_ids == []


@pytest.mark.kg
class TestMetabolitesByFlagsAssayContract:
    """Pin the api/ envelope shape + verify the wrapper Pydantic Response
    accepts live-KG output (boolean arm)."""

    EXPECTED_ENVELOPE_KEYS = {
        "results", "total_matching",
        "by_value", "by_assay", "by_stereo_assignment", "by_compartment", "by_organism", "by_metric",
        "excluded_assays", "warnings", "not_found",
        "returned", "offset", "truncated", "resolved_aliases",
    }  # 14 keys — note: NO `by_detection_status` (boolean arm has no
    #              `detection_status` field per slice spec §5.3)

    def test_envelope_keys(self, conn):
        result = api.metabolites_by_flags_assay(
            assay_ids=[_MSYSTEMS_PRESENCE_FLAGS_ASSAY], limit=1, conn=conn)
        assert set(result.keys()) == self.EXPECTED_ENVELOPE_KEYS

    def test_envelope_omits_by_detection_status(self, conn):
        """Slice spec §5.3 — boolean arm must not surface
        `by_detection_status` (only the numeric edge has detection_status)."""
        result = api.metabolites_by_flags_assay(
            assay_ids=[_MSYSTEMS_PRESENCE_FLAGS_ASSAY],
            summary=True, conn=conn)
        assert "by_detection_status" not in result

    def test_response_validates_against_live_kg(self, conn):
        """Full Pydantic Response model accepts live-KG api/ output.
        Catches `flag_value: bool` validator coercion failure on the
        api-layer string `'true'`/`'false'` (V2 default coerces; if a
        Strict mode lands, this regresses)."""
        ResponseCls = _response_class_for("metabolites_by_flags_assay")
        result = api.metabolites_by_flags_assay(
            assay_ids=[_MSYSTEMS_PRESENCE_FLAGS_ASSAY], limit=5, conn=conn)
        validated = ResponseCls(**result)
        # 93 -> 92 (2026-12-02 rebuild: oxidized glutathione no longer "not detected")
        assert validated.total_matching == 92
        assert validated.returned == 5
        # by_value: 2 buckets (true / false). Pydantic coerces str→bool.
        assert len(validated.by_value) == 2
        bv = {b.flag_value: b.count for b in validated.by_value}
        assert bv[True] == 35
        assert bv[False] == 57  # 58 -> 57 2026-12-02: glutathione no longer "not detected"
        # excluded_assays always [] on boolean arm (§5.3).
        assert validated.excluded_assays == []
        # warnings carries only the dominant-form stereo warning (metabolite-
        # identity-surface spec D): 28 of the 92 msystems presence-flag rows
        # (21 → 23 2026-10-24T17:33Z: stereo rule change; 23 → 29 2026-10-31T12:27Z: KEGG-filed stereo rule + 6 msystems names;
        # 29/93 → 28/92 2026-12-02: oxidized glutathione flag dropped).
        assert len(validated.warnings) == 1
        assert validated.warnings[0].startswith("28 of 92 rows assume the dominant stereo form")
        # Detail rows surface flag_value as Python bool.
        for r in validated.results:
            assert isinstance(r.flag_value, bool)


@pytest.mark.kg
class TestAssaysByMetaboliteContract:
    """Pin the api/ envelope shape + verify the wrapper Pydantic Response
    accepts live-KG output (polymorphic reverse-lookup)."""

    EXPECTED_ENVELOPE_KEYS = {
        "results", "total_matching",
        "by_evidence_kind", "by_organism", "by_compartment", "by_assay", "by_stereo_assignment",
        "by_detection_status", "by_flag_value",
        "metabolites_matched",
        "metabolites_with_evidence", "metabolites_without_evidence",
        "not_found", "not_matched",
        "returned", "offset", "truncated", "resolved_aliases", "warnings",
    }  # 18 keys

    def test_envelope_keys(self, conn):
        result = api.assays_by_metabolite(
            metabolite_ids=[_PEP_ID], limit=1, conn=conn)
        assert set(result.keys()) == self.EXPECTED_ENVELOPE_KEYS

    def test_not_found_is_flat_list(self, conn):
        """Slice spec §6.3 / parent §13.6 — not_found is flat list[str]
        (single batch input). Distinguishes from the structured
        `not_found.{assay_ids,...}` shape on the drill-down tools."""
        result = api.assays_by_metabolite(
            metabolite_ids=[_PEP_ID, "fake.id:DOESNOTEXIST"],
            summary=True, conn=conn)
        assert isinstance(result["not_found"], list)
        assert result["not_found"] == ["fake.id:DOESNOTEXIST"]
        assert isinstance(result["not_matched"], list)

    def test_response_validates_against_live_kg(self, conn):
        """Full Pydantic Response model accepts live-KG api/ output.
        Catches polymorphic-row sub-model failures (cross-arm-None
        union-shape padding from UNION ALL)."""
        ResponseCls = _response_class_for("assays_by_metabolite")
        result = api.assays_by_metabolite(
            metabolite_ids=[_PEP_ID], limit=5, conn=conn)
        validated = ResponseCls(**result)
        # 20 -> 14 (2026-12-02 rebuild: Kujawinski extracellular values < 1% efficiency withheld)
        assert validated.total_matching == 14
        assert validated.metabolites_matched == 1
        assert validated.returned == 5
        # by_evidence_kind: quantifies 12 + flags 2 (18 -> 12 2026-12-02: Kujawinski extracellular withheld).
        ek = {b.evidence_kind: b.count for b in validated.by_evidence_kind}
        assert ek == {"quantifies": 12, "flags": 2}
        # by_detection_status populated (numeric subset).
        assert len(validated.by_detection_status) == 3
        # by_flag_value populated (boolean subset).
        assert len(validated.by_flag_value) == 1
        # metabolites_with_evidence partition (detail mode).
        assert validated.metabolites_with_evidence == [_PEP_ID]
        # not_found / not_matched: flat list[str] (single batch input).
        assert validated.not_found == []
        assert validated.not_matched == []


# ---------------------------------------------------------------------------
# kg_release_info — live-KG smoke
# ---------------------------------------------------------------------------


@pytest.mark.kg
class TestKGReleaseInfoLive:
    """Live-KG smoke for api/functions.kg_release_info."""

    def test_returns_ok_verdict_against_dev_kg(self, conn):
        """The configured test KG (NEO4J_URI) should always satisfy the
        installed explorer's compatibility check. If this fails,
        EITHER:
          1. The dev KG floated past the explorer's installed version.
          2. EXPECTED_KG_SHAPE drifted from the dev KG schema
             (the drift tests in test_kg_constants_drift.py will tell
             you which assert failed).
        """
        from multiomics_explorer import kg_release_info

        report = kg_release_info(conn=conn)

        if report["verdict"] != "ok":
            pytest.fail(
                f"Expected verdict='ok' against dev KG; got "
                f"verdict={report['verdict']!r}, summary={report['summary']!r}.\n"
                f"Failed asserts: "
                f"{[a['name'] for a in report['asserts'] if not a['passed']]}"
            )

    def test_explorer_version_matches_importlib(self, conn):
        """The reported explorer_version mirrors importlib.metadata exactly."""
        from importlib.metadata import version
        from multiomics_explorer import kg_release_info

        report = kg_release_info(conn=conn)
        assert report["explorer_version"] == version("multiomics-explorer")

    def test_kg_identity_has_real_counts(self, conn):
        """The KG identity carries plausible counts (catches 'connected to empty DB')."""
        from multiomics_explorer import kg_release_info

        report = kg_release_info(conn=conn)
        assert report["kg"]["gene_count"] > 0
        assert report["kg"]["experiment_count"] > 0
        assert report["kg"]["version"]  # any non-empty string

    def test_kg_identity_carries_deployment_role(self, conn):
        """The KG self-declares deployment_role; the tool echoes it verbatim.

        Key is always present in kg{} (it's in _KG_IDENTITY_FIELDS); the value
        is None only on KGs built before the property existed (unknown).
        Not pinned to a specific role: the value depends on which build is
        deployed at the configured NEO4J_URI (dev builds stamp 'local-dev'; the
        alpha.7 release cut stamps 'staging') — the contract is verbatim
        passthrough of the live Schema_info value, never host/port inference.
        """
        from multiomics_explorer import kg_release_info

        report = kg_release_info(conn=conn)
        assert "deployment_role" in report["kg"]
        live = conn.execute_query(
            "MATCH (s:Schema_info) RETURN s.deployment_role AS role"
        )[0]["role"]
        assert report["kg"]["deployment_role"] == live
        if live is not None:
            assert report["kg"]["deployment_role"] in (
                "local-dev", "staging", "production"
            )


@pytest.mark.kg
class TestKGReleaseInfoDataSourcesLive:
    """Live contract for kg_release_info `data_sources`
    (docs/tool-specs/kg-release-info-data-sources.md)."""

    def _sources(self, conn):
        from multiomics_explorer import kg_release_info
        report = kg_release_info(conn=conn)
        assert "data_sources" in report
        return report["data_sources"]

    def test_has_data_sources(self, conn):
        sources = self._sources(conn)
        assert len(sources) >= 1
        n_nodes = conn.execute_query(
            "MATCH (d:DataSource) RETURN count(d) AS n")[0]["n"]
        assert len(sources) == n_nodes

    def test_entry_shape(self, conn):
        for d in self._sources(conn):
            assert set(d) == {"source", "name", "version", "scope", "url", "dois",
                              "citations"}
            assert not d["source"].startswith("data_source:")
            assert d["version"] != ""  # '' mapped to None

    def test_every_entry_has_doi_and_url(self, conn):
        for d in self._sources(conn):
            assert isinstance(d["dois"], list) and len(d["dois"]) >= 1, d["source"]
            assert d["url"], d["source"]

    def test_citations_parallel_to_dois(self, conn):
        for d in self._sources(conn):
            assert len(d["citations"]) == len(d["dois"]), d["source"]
            assert all(c for c in d["citations"]), d["source"]

    def test_sorted_by_source(self, conn):
        keys = [d["source"] for d in self._sources(conn)]
        assert keys == sorted(keys)

    def test_contributing_sources_all_join(self, conn):
        keys = {d["source"] for d in self._sources(conn)}
        contributing = conn.execute_query(
            "MATCH (g:Gene) UNWIND coalesce(g.contributing_sources, []) AS s "
            "RETURN collect(DISTINCT s) AS s")[0]["s"]
        assert contributing, "expected Gene.contributing_sources values"
        assert set(contributing) <= keys, set(contributing) - keys

    def test_trust_sources_vocabulary_all_join(self, conn):
        keys = {d["source"] for d in self._sources(conn)}
        vocab = conn.execute_query(
            "MATCH (v:ControlledVocabulary) WHERE v.property = 'sources' "
            "UNWIND coalesce(v.values, []) AS s "
            "RETURN collect(DISTINCT s) AS s")[0]["s"]
        assert vocab, "expected ControlledVocabulary 'sources' values"
        assert set(vocab) <= keys, set(vocab) - keys



# ---------------------------------------------------------------------------
# PR 3b — term side: ontology_term_details + search_ontology browse / multi
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestOntologyTermDetailsContract:
    _IDS = ["tcdb:3.A.1", "go:0006979", "bogus:xyz"]

    def test_returns_dict_envelope(self, conn):
        result = api.ontology_term_details(term_ids=self._IDS, conn=conn)
        assert isinstance(result, dict)
        for key in ("total_matching", "returned", "offset", "truncated",
                    "not_found", "by_ontology", "links_out_total",
                    "by_link_kind", "warnings", "results"):
            assert key in result, key
        assert result["not_found"] == ["bogus:xyz"]
        assert result["total_matching"] == 2

    def test_compact_row_keys(self, conn):
        result = api.ontology_term_details(term_ids=self._IDS, conn=conn)
        row = result["results"][0]
        base = {
            "term_id", "ontology", "label", "name", "description", "level",
            "level_kind", "is_informative", "gene_count", "organism_count",
            "direct_gene_count", "parents", "children", "children_total",
            "children_truncated", "links_out",
        }
        assert base <= set(row)
        assert "properties" not in row
        assert "genes_by_organism" not in row
        assert set(row["links_out"][0]) == {
            "rel", "link_kind", "target_id", "target_ontology", "target_name"}

    def test_verbose_row_keys(self, conn):
        result = api.ontology_term_details(
            term_ids=self._IDS, verbose=True, conn=conn)
        row = result["results"][0]
        assert isinstance(row["properties"], dict)
        assert isinstance(row["genes_by_organism"], list)
        assert set(row["genes_by_organism"][0]) == {"organism", "gene_count"}
        assert "props" in row["links_out"][0]

    def test_all_missing_returns_empty(self, conn):
        result = api.ontology_term_details(term_ids=["nope:1"], conn=conn)
        assert result["results"] == []
        assert result["not_found"] == ["nope:1"]
        assert result["total_matching"] == 0
        assert result["by_ontology"] == []


@pytest.mark.kg
class TestSearchOntologyBrowseContract:
    def test_browse_envelope_keys(self, conn):
        result = api.search_ontology(ontology="merops", level=1, conn=conn)
        for key in ("total_entries", "total_matching", "score_max",
                    "score_median", "returned", "offset", "truncated",
                    "mode", "by_ontology", "by_level", "skipped_ontologies",
                    "warnings", "results"):
            assert key in result, key
        assert result["mode"] == "browse"

    def test_browse_row_keys(self, conn):
        result = api.search_ontology(ontology="merops", level=1, conn=conn)
        expected_keys = {
            "id", "name", "ontology_type", "score", "level", "is_informative",
            "gene_count", "organism_count",
        }
        assert set(result["results"][0].keys()) == expected_keys
        assert result["results"][0]["score"] is None

    def test_organism_scope_row_keys(self, conn):
        result = api.search_ontology(
            ontology="merops", organism="Prochlorococcus MED4",
            min_gene_count=1, conn=conn)
        assert "organism_gene_count" in result["results"][0]

    def test_multi_by_ontology_entry_keys(self, conn):
        result = api.search_ontology(
            "transport", ["go_bp", "tcdb"], limit=2, conn=conn)
        assert result["mode"] == "search"
        for entry in result["by_ontology"]:
            assert set(entry) == {
                "ontology", "total_entries", "total_matching", "score_max",
                "returned", "truncated"}


# ---------------------------------------------------------------------------
# Paging stability (backlog 2c.1): concatenated pages == one big call.
# PMM0331 has many reactions / TCDB families per (gene, metabolite);
# list_experiments has (organism, name) collisions (axenic vs coculture arms).
# ---------------------------------------------------------------------------
def _collect_pages(fn, page, **kw):
    rows, offset = [], 0
    while True:
        out = fn(limit=page, offset=offset, **kw)
        rows += out["results"]
        offset += page
        if offset >= out["total_matching"]:
            return rows


def _row_keys(rows):
    import json
    return sorted(json.dumps(r, sort_keys=True, default=str) for r in rows)


@pytest.mark.kg
class TestPagingStability:
    @pytest.mark.parametrize("fn_name, page, kwargs", [
        ("metabolites_by_gene", 10,
         dict(locus_tags=["PMM0331"], organism="Prochlorococcus MED4")),
        ("list_experiments", 13, {}),
    ])
    def test_pages_match_single_call(self, conn, fn_name, page, kwargs):
        fn = getattr(api, fn_name)
        single = fn(limit=100000, conn=conn, **kwargs)["results"]
        paged = _collect_pages(fn, page, conn=conn, **kwargs)
        assert _row_keys(paged) == _row_keys(single)


# ---------------------------------------------------------------------------
# Silent-drop warnings (spec docs/tool-specs/2026-10-13-silent-drop-warnings.md)
# Numbers verified live 2026-10-13: BRITE transporters level=2 MED4 → 3 terms /
# 16 genes at default sizes vs 23 / 57 unfiltered; PMM0913 (salY, ABC) reaches
# 159 no-formula metabolites (159 rows) via transport; 374 metabolites KG-wide
# have empty `elements`.
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGenesByOntologySizeFilteredContract:
    _KW = dict(ontology="brite", organism="MED4", level=2, tree="transporters")

    def test_default_sizes_report_dropped_terms(self, conn):
        r = api.genes_by_ontology(**self._KW, summary=True, conn=conn)
        assert r["size_filtered_terms"] == 20
        assert r["size_filtered_genes"] == 41
        assert r["warnings"], r
        assert any(
            "min_gene_set_size=1 and a large max_gene_set_size" in w
            for w in r["warnings"]
        ), r["warnings"]

    def test_noop_sizes_report_zero(self, conn):
        r = api.genes_by_ontology(
            **self._KW, min_gene_set_size=1, max_gene_set_size=None,
            summary=True, conn=conn,
        )
        assert r["size_filtered_terms"] == 0
        assert r["size_filtered_genes"] == 0
        assert not any(
            "min_gene_set_size=1 and a large max_gene_set_size" in w
            for w in r["warnings"]
        )

    def test_differences_match_unfiltered_totals(self, conn):
        sized = api.genes_by_ontology(**self._KW, summary=True, conn=conn)
        full = api.genes_by_ontology(
            **self._KW, min_gene_set_size=1, max_gene_set_size=None,
            summary=True, conn=conn,
        )
        assert (sized["total_terms"] + sized["size_filtered_terms"]
                == full["total_terms"])
        assert (sized["total_genes"] + sized["size_filtered_genes"]
                == full["total_genes"])


@pytest.mark.kg
class TestListMetabolitesNoFormulaContract:
    def test_elements_filter_reports_no_formula(self, conn):
        r = api.list_metabolites(elements=["N"], summary=True, conn=conn)
        assert isinstance(r["no_formula_excluded"], int)
        assert r["no_formula_excluded"] > 0
        assert any("have no formula" in w for w in r["warnings"]), r["warnings"]

    def test_key_absent_without_elements(self, conn):
        r = api.list_metabolites(summary=True, conn=conn)
        assert "no_formula_excluded" not in r


@pytest.mark.kg
class TestMetabolitesByGeneNoFormulaContract:
    _ORG = "Prochlorococcus MED4"

    def test_transporter_gene_reports_no_formula(self, conn):
        r = api.metabolites_by_gene(
            # PMM0709 replaces PMM0203 (2026-10-26T04:21Z: its direct system's only
            # substrate was a placeholder the TCDB substrate filter drops);
            # PMM0709 reaches formula-less Fe(III)-complexed siderophore.
            locus_tags=["PMM0709", "PMM0331", "PMM1590"], organism=self._ORG,
            metabolite_elements=["N"], summary=True, conn=conn,
        )
        assert isinstance(r["no_formula_excluded"], int)
        assert isinstance(r["no_formula_excluded_metabolites"], int)
        assert r["no_formula_excluded"] > 0
        assert 0 < r["no_formula_excluded_metabolites"] <= r["no_formula_excluded"]
        assert any("have no formula" in w for w in r["warnings"]), r["warnings"]

    def test_zero_when_no_formula_free_reach(self, conn):
        """PMM0331 / PMM1590 reach no formula-less metabolites (live)."""
        r = api.metabolites_by_gene(
            locus_tags=["PMM0331", "PMM1590"], organism=self._ORG,
            metabolite_elements=["N"], summary=True, conn=conn,
        )
        assert r["no_formula_excluded"] == 0
        assert not any("have no formula" in w for w in r["warnings"])

    def test_key_absent_without_elements(self, conn):
        r = api.metabolites_by_gene(
            locus_tags=["PMM0913"], organism=self._ORG,
            summary=True, conn=conn,
        )
        assert "no_formula_excluded" not in r
        assert "no_formula_excluded_metabolites" not in r


# ---------------------------------------------------------------------------
# GO transport surface (RED) — docs/tool-specs/go-transport-surface.md §4.2
# ---------------------------------------------------------------------------
_GO_COMPACT_ROW_KEYS = {
    "go_term_id", "go_term_name", "go_namespace", "go_evidence",
    "go_sources", "go_term_depth", "go_axiom_term_id",
    "go_axiom_term_name", "target_kind",
}


@pytest.mark.kg
class TestGoTransportContract:
    _ORG = "Prochlorococcus MED4"

    def test_gbm_every_row_carries_the_nine_go_keys(self, conn):
        """Cross-arm fields stay explicit None (Phase 3 Item 6.1): every
        row of every arm carries all nine compact go_* / target_kind keys."""
        r = api.genes_by_metabolite(
            ["kegg.compound:C00086"], self._ORG, limit=100, conn=conn)
        assert {x["evidence_source"] for x in r["results"]} == {
            "metabolism", "transport", "go_transport"}
        for row in r["results"]:
            assert _GO_COMPACT_ROW_KEYS <= set(row), row["evidence_source"]
            assert "go_chebi_ids" not in row  # verbose-only
            if row["evidence_source"] == "go_transport":
                assert row["go_term_depth"] == 0
                assert row["target_kind"] == "metabolite"
            else:
                assert row["go_term_id"] is None
                assert row["go_term_depth"] is None
                assert row["go_namespace"] is None

    def test_gbm_verbose_go_chebi_ids_only_on_go_rows(self, conn):
        r = api.genes_by_metabolite(
            ["kegg.compound:C00086"], self._ORG, limit=100, verbose=True,
            conn=conn)
        assert any(x["evidence_source"] == "go_transport" for x in r["results"])
        for row in r["results"]:
            if row["evidence_source"] == "go_transport":
                assert row["go_chebi_ids"] == ["CHEBI:16199"]
            else:
                assert "go_chebi_ids" not in row  # sparse-stripped (D7)

    def test_gbm_envelope_keys(self, conn):
        r = api.genes_by_metabolite(
            ["kegg.compound:C00086"], self._ORG, summary=True, conn=conn)
        assert "rows_by_go_term_depth" in r
        for entry in r["rows_by_go_term_depth"]:
            assert set(entry) == {"go_term_depth", "count"}
        for e in r["by_metabolite"]:
            assert "go_transport_rows" in e
        for g in r["top_genes"]:
            assert "go_transport_rows" in g

    def test_gbm_envelope_omits_depth_rollup_without_go_arm(self, conn):
        r = api.genes_by_metabolite(
            ["kegg.compound:C00086"], self._ORG, summary=True,
            evidence_sources=["metabolism", "transport"], conn=conn)
        assert "rows_by_go_term_depth" not in r

    def test_mbg_every_row_carries_the_nine_go_keys(self, conn):
        r = api.metabolites_by_gene(
            ["PMM0970"], self._ORG, limit=50, conn=conn)
        for row in r["results"]:
            assert _GO_COMPACT_ROW_KEYS <= set(row)
        assert "rows_by_go_term_depth" in r
        for g in r["by_gene"]:
            assert "go_transport_rows" in g
        for m in r["top_metabolites"]:
            assert "go_transport_rows" in m

    def test_gbm_rejects_unknown_evidence_source(self, conn):
        with pytest.raises(ValueError, match="go_transport"):
            api.genes_by_metabolite(
                ["kegg.compound:C00086"], self._ORG,
                evidence_sources=["bogus"], conn=conn)

    def test_list_metabolites_rows_have_go_organism_keys(self, conn):
        r = api.list_metabolites(
            metabolite_ids=["kegg.compound:C00086"], conn=conn)
        row = r["results"][0]
        assert "go_transport_organism_names" in row
        assert "go_transport_organism_count" in row

    def test_gene_overview_evidence_sources_value_set(self, conn):
        r = api.gene_overview(["PMM0970"], conn=conn)
        assert set(r["results"][0]["evidence_sources"]) <= {
            "metabolism", "transport", "metabolomics", "go_transport"}
        assert "go_transport" in r["results"][0]["evidence_sources"]

    def test_kg_release_info_kg_block_has_excluded_targets(self, conn):
        r = api.kg_release_info(conn=conn)
        assert isinstance(r["kg"]["go_transport_excluded_targets"], list)
        assert isinstance(r["kg"]["tcdb_substrate_excluded_targets"], list)


# ---------------------------------------------------------------------------
# kegg_module_completeness
# ---------------------------------------------------------------------------
_KMC_ENVELOPE_KEYS = {
    "total_entries", "total_matching", "returned", "truncated", "offset",
    "organism_name", "organisms_in_scope", "modules_in_scope", "by_status",
    "no_edge_count", "by_class", "top_organisms", "top_modules",
    "not_found_modules", "not_matched_modules", "not_found_organisms",
    "warnings", "results",
}
_KMC_COMPACT_ROW_KEYS = {
    "organism_name", "module_id", "module_name", "module_type", "module_class",
    "status", "steps_total", "steps_present", "steps_present_via_ec",
    "missing_step_indices", "missing_kos",
}
_KMC_VERBOSE_ROW_KEYS = _KMC_COMPACT_ROW_KEYS | {
    "module_subclass", "definition", "missing_step_definitions",
    "ec_filled_step_indices", "ec_genes",
}


@pytest.mark.kg
class TestKeggModuleCompletenessContract:
    def test_envelope_keys(self, conn):
        r = api.kegg_module_completeness(
            organism="Prochlorococcus MED4", conn=conn)
        assert set(r) == _KMC_ENVELOPE_KEYS
        assert [b["status"] for b in r["by_status"]] == [
            "complete", "one_step_missing", "two_steps_missing", "partial"]
        assert sum(b["count"] for b in r["by_status"]) == r["total_matching"]

    def test_compact_row_keys(self, conn):
        r = api.kegg_module_completeness(
            organism="Prochlorococcus MED4", limit=5, conn=conn)
        assert r["results"]
        for row in r["results"]:
            assert set(row) == _KMC_COMPACT_ROW_KEYS

    def test_verbose_row_keys(self, conn):
        r = api.kegg_module_completeness(
            organism="Prochlorococcus MED4", limit=5, verbose=True, conn=conn)
        for row in r["results"]:
            assert set(row) == _KMC_VERBOSE_ROW_KEYS
            assert isinstance(row["ec_genes"], list)
            assert len(row["ec_genes"]) == len(row["ec_filled_step_indices"])

    def test_summary_matches_detail_count(self, conn):
        kw = dict(module_ids=["kegg.module:pathway_modules.energy_metabolism"],
                  organism=["Prochlorococcus MED4", "Synechococcus WH8102"])
        s = api.kegg_module_completeness(summary=True, conn=conn, **kw)
        d = api.kegg_module_completeness(limit=None, conn=conn, **kw)
        assert s["results"] == []
        assert s["total_matching"] == len(d["results"]) == d["total_matching"]

    def test_organisms_without_edge_only_for_small_scope(self, conn):
        small = api.kegg_module_completeness(
            module_ids=["M00531"], summary=True, conn=conn)
        assert "organisms_without_edge" in small["top_modules"][0]
        big = api.kegg_module_completeness(
            module_ids=["kegg.module:pathway_modules.energy_metabolism"],
            summary=True, conn=conn)
        assert big["modules_in_scope"] > 3
        assert all("organisms_without_edge" not in m for m in big["top_modules"])
        assert len(big["top_modules"]) <= 20
