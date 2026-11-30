"""P2: Parameter edge-case tests against live Neo4j.

Tests boundary conditions, empty inputs, filter combinations,
summary/verbose interactions, and consistency checks that are
missing from the main integration and contract test suites.

Marked with @pytest.mark.kg — auto-skips if Neo4j is unavailable.
"""

import pytest

from multiomics_explorer.api import functions as api


KNOWN_GENE = "PMM0001"
KNOWN_GROUP = "cyanorak:CK_00000570"


# ---------------------------------------------------------------------------
# API-level input validation
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestAPIInputValidation:
    """Verify that the API layer raises ValueError for bad inputs
    rather than letting them reach Neo4j."""

    def test_genes_by_function_empty(self, conn):
        with pytest.raises(ValueError, match="search_text"):
            api.genes_by_function("", conn=conn)

    def test_genes_by_function_whitespace(self, conn):
        with pytest.raises(ValueError, match="search_text"):
            api.genes_by_function("   ", conn=conn)

    def test_gene_overview_empty_locus_tags(self, conn):
        with pytest.raises(ValueError, match="locus_tags"):
            api.gene_overview([], conn=conn)

    def test_gene_homologs_empty_locus_tags(self, conn):
        with pytest.raises(ValueError, match="locus_tags"):
            api.gene_homologs([], conn=conn)

    def test_search_ontology_invalid_ontology(self, conn):
        with pytest.raises(ValueError, match="Invalid ontology"):
            api.search_ontology("transport", "invalid_ont", conn=conn)

    def test_genes_by_ontology_invalid_ontology(self, conn):
        with pytest.raises(ValueError, match="Invalid ontology"):
            api.genes_by_ontology(
                ontology="invalid_ont",
                organism="Prochlorococcus MED4",
                term_ids=["go:0006260"],
                conn=conn,
            )

    def test_run_cypher_empty_query(self, conn):
        with pytest.raises(ValueError, match="query"):
            api.run_cypher("", conn=conn)

    def test_run_cypher_whitespace_query(self, conn):
        with pytest.raises(ValueError, match="query"):
            api.run_cypher("   ", conn=conn)

    def test_resolve_gene_empty(self, conn):
        with pytest.raises(ValueError, match="identifier"):
            api.resolve_gene("", conn=conn)

    def test_gene_details_empty_locus_tags(self, conn):
        with pytest.raises(ValueError, match="locus_tags"):
            api.gene_details([], conn=conn)

    def test_gene_ontology_terms_empty_locus_tags(self, conn):
        with pytest.raises(ValueError, match="locus_tags"):
            api.gene_ontology_terms([], organism="MED4", conn=conn)

    def test_genes_by_ontology_empty_term_ids(self, conn):
        # With no level and no term_ids, API requires at least one.
        with pytest.raises(ValueError, match="level.*term_ids"):
            api.genes_by_ontology(
                ontology="go_bp",
                organism="Prochlorococcus MED4",
                term_ids=[],
                conn=conn,
            )

    def test_genes_by_homolog_group_empty(self, conn):
        with pytest.raises(ValueError, match="group_ids"):
            api.genes_by_homolog_group([], conn=conn)

    def test_genes_by_homolog_group_bare_id_coerced(self, conn):
        """Bare 'CK_00000570' (llm-review 2b.3) is coerced to the canonical
        'cyanorak:CK_00000570' before the query runs and resolves rows."""
        result = api.genes_by_homolog_group(
            group_ids=["CK_00000570"], conn=conn,
        )
        assert result["resolved_aliases"] == {
            "CK_00000570": ["cyanorak:CK_00000570"]
        }
        assert result["not_found_groups"] == []

    def test_diff_expr_by_ortholog_empty(self, conn):
        with pytest.raises(ValueError, match="group_ids"):
            api.differential_expression_by_ortholog([], conn=conn)

    def test_search_homolog_groups_empty(self, conn):
        with pytest.raises(ValueError, match="search_text"):
            api.search_homolog_groups("", conn=conn)

    def test_diff_expr_by_gene_no_filters(self, conn):
        with pytest.raises(ValueError, match="at least one"):
            api.differential_expression_by_gene(conn=conn)

    def test_diff_expr_by_gene_invalid_direction(self, conn):
        with pytest.raises(ValueError, match="Invalid direction"):
            api.differential_expression_by_gene(
                organism="MED4", direction="sideways", conn=conn,
            )

    def test_search_homolog_groups_invalid_source(self, conn):
        with pytest.raises(ValueError, match="Invalid source"):
            api.search_homolog_groups("kinase", source="invalid", conn=conn)

    def test_gene_ontology_terms_invalid_ontology(self, conn):
        with pytest.raises(ValueError, match="Invalid ontology"):
            api.gene_ontology_terms(["PMM0001"], organism="MED4", ontology="invalid_ont", conn=conn)


# ---------------------------------------------------------------------------
# resolve_gene edge cases
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestResolveGeneEdgeCases:
    def test_empty_identifier_raises(self, conn):
        with pytest.raises(ValueError, match="identifier"):
            api.resolve_gene("", conn=conn)

    def test_whitespace_identifier_raises(self, conn):
        with pytest.raises(ValueError, match="identifier"):
            api.resolve_gene("   ", conn=conn)

    def test_nonexistent_organism_returns_empty(self, conn):
        result = api.resolve_gene("dnaN", organism="ZZZZZ_FAKE", conn=conn)
        assert result["total_matching"] == 0
        assert result["results"] == []

    def test_nonexistent_organism_warns(self, conn):
        result = api.resolve_gene("dnaN", organism="ZZZZZ_FAKE", conn=conn)
        assert result["warnings"] == [
            "organism 'ZZZZZ_FAKE' matched no organism — see list_organisms()"
        ]

    def test_matched_organism_no_warning(self, conn):
        result = api.resolve_gene("dnaN", organism="MED4", conn=conn)
        assert result["total_matching"] >= 1
        assert result["warnings"] == []

    def test_limit_1(self, conn):
        result = api.resolve_gene("dnaN", limit=1, conn=conn)
        assert result["returned"] == 1
        assert result["total_matching"] >= 2
        assert result["truncated"] is True

    def test_by_organism_populated(self, conn):
        """by_organism is a top-10 ranking on this no-summary-param tool:
        its counts sum to total_matching only when the match spans <=10
        organisms; a wider match caps the list to the top 10 and flags it
        via by_organism_truncated (counts then sum to <= total_matching)."""
        result = api.resolve_gene("dnaN", conn=conn)
        assert len(result["by_organism"]) >= 2
        assert len(result["by_organism"]) <= 10
        total = sum(b["count"] for b in result["by_organism"])
        if result.get("by_organism_truncated"):
            assert len(result["by_organism"]) == 10
            assert total <= result["total_matching"]
        else:
            assert total == result["total_matching"]


# ---------------------------------------------------------------------------
# genes_by_function edge cases
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGenesByFunctionEdgeCases:
    def test_empty_search_raises(self, conn):
        """Empty search_text raises ValueError at API level."""
        with pytest.raises(ValueError, match="search_text"):
            api.genes_by_function("", conn=conn)

    def test_summary_mode(self, conn):
        result = api.genes_by_function(
            "photosystem", summary=True, conn=conn,
        )
        assert result["total_matching"] >= 1
        assert result["results"] == []
        assert result["returned"] == 0
        assert len(result["by_organism"]) >= 1
        assert len(result["by_category"]) >= 1

    def test_verbose_adds_fields(self, conn):
        result = api.genes_by_function(
            "photosystem", verbose=True, limit=1, conn=conn,
        )
        row = result["results"][0]
        assert "function_description" in row
        assert "gene_summary" in row

    def test_organism_nonexistent_returns_empty(self, conn):
        result = api.genes_by_function(
            "photosystem", organism="ZZZZZ_FAKE", conn=conn,
        )
        assert result["total_matching"] == 0
        # llm-review 2b.3: an organism matching no OrganismTaxon is a
        # normal empty result (never a raise here), but it does get a
        # warning naming the tool to check valid organisms with.
        assert len(result["warnings"]) == 1
        assert "ZZZZZ_FAKE" in result["warnings"][0]
        assert "list_organisms" in result["warnings"][0]

    def test_category_typo_warns(self, conn):
        """A closed-vocabulary gene_categories typo warns but does not raise
        (llm-review 2b.3)."""
        result = api.genes_by_function(
            "psbA", organism="Bogusmonas", gene_categories=["Photosynthesiss"],
            conn=conn,
        )
        assert len(result["warnings"]) == 2
        cat_warning = next(
            w for w in result["warnings"] if "gene_categories" in w
        )
        assert "Photosynthesiss" in cat_warning
        assert "list_filter_values" in cat_warning
        org_warning = next(
            w for w in result["warnings"] if "organism" in w
        )
        assert "Bogusmonas" in org_warning
        assert "list_organisms" in org_warning

    def test_min_quality_boundaries(self, conn):
        """min_quality=3 returns fewer or equal results than min_quality=0."""
        q0 = api.genes_by_function(
            "polymerase", min_quality=0, summary=True, conn=conn,
        )
        q3 = api.genes_by_function(
            "polymerase", min_quality=3, summary=True, conn=conn,
        )
        assert q0["total_matching"] >= q3["total_matching"]

    def test_category_filter(self, conn):
        """gene_categories filter restricts results to that category."""
        result = api.genes_by_function(
            "reaction", gene_categories=["Photosynthesis"], conn=conn,
        )
        # All results should be Photosynthesis if gene_categories filter works
        for row in result["results"]:
            assert row["gene_category"] == "Photosynthesis"

    def test_score_fields_present(self, conn):
        result = api.genes_by_function("photosystem", conn=conn)
        assert result["score_max"] is not None
        assert result["score_median"] is not None
        assert result["score_max"] >= result["score_median"]

    def test_summary_consistency(self, conn):
        """Summary total_matching matches detail row count."""
        summary = api.genes_by_function(
            "chaperone", summary=True, conn=conn,
        )
        detail = api.genes_by_function(
            "chaperone", limit=500, conn=conn,
        )
        assert summary["total_matching"] == detail["total_matching"]


# ---------------------------------------------------------------------------
# gene_details edge cases
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGeneDetailsEdgeCases:
    def test_not_found(self, conn):
        result = api.gene_details(["FAKE_XYZ"], conn=conn)
        assert "FAKE_XYZ" in result["not_found"]
        assert result["total_matching"] == 0

    def test_mixed_found_not_found(self, conn):
        result = api.gene_details([KNOWN_GENE, "FAKE_XYZ"], conn=conn)
        assert result["total_matching"] == 1
        assert "FAKE_XYZ" in result["not_found"]
        assert result["results"][0]["locus_tag"] == KNOWN_GENE

    def test_limit_1(self, conn):
        result = api.gene_details([KNOWN_GENE], limit=1, conn=conn)
        assert result["returned"] == 1

    def test_summary_mode(self, conn):
        result = api.gene_details([KNOWN_GENE], summary=True, conn=conn)
        assert result["total_matching"] == 1
        assert result["results"] == []
        assert result["returned"] == 0

    def test_locus_tag_case_mismatch_warns(self, conn):
        """A not_found locus_tag differing only by case from a real one
        (llm-review 2b.3) is never silently normalised — instead it lands
        in not_found AND gets a case-mismatch warning."""
        result = api.gene_details([KNOWN_GENE.lower()], conn=conn)
        assert result["total_matching"] == 0
        assert result["not_found"] == [KNOWN_GENE.lower()]
        assert any(
            KNOWN_GENE in w and "differs only by case" in w
            for w in result["warnings"]
        )


# ---------------------------------------------------------------------------
# gene_homologs edge cases
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGeneHomologsEdgeCases:
    def test_verbose_adds_fields(self, conn):
        result = api.gene_homologs(
            [KNOWN_GENE], verbose=True, limit=1, conn=conn,
        )
        if result["results"]:
            row = result["results"][0]
            for key in ("member_count", "organism_count", "genera",
                        "has_cross_genus_members", "description",
                        "functional_description"):
                assert key in row

    def test_taxonomic_level_filter(self, conn):
        """taxonomic_level filter restricts results."""
        result = api.gene_homologs(
            [KNOWN_GENE], taxonomic_level="curated", conn=conn,
        )
        for row in result["results"]:
            assert row["taxonomic_level"] == "curated"

    def test_max_specificity_rank_filter(self, conn):
        """max_specificity_rank caps group breadth."""
        all_groups = api.gene_homologs([KNOWN_GENE], limit=100, conn=conn)
        rank0 = api.gene_homologs(
            [KNOWN_GENE], max_specificity_rank=0, limit=100, conn=conn,
        )
        assert rank0["total_matching"] <= all_groups["total_matching"]
        for row in rank0["results"]:
            assert row["specificity_rank"] <= 0

    def test_summary_mode(self, conn):
        result = api.gene_homologs([KNOWN_GENE], summary=True, conn=conn)
        assert result["total_matching"] >= 1
        assert result["results"] == []
        assert result["returned"] == 0
        assert len(result["by_source"]) >= 1


# ---------------------------------------------------------------------------
# search_ontology edge cases
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestSearchOntologyEdgeCases:
    def test_summary_mode(self, conn):
        result = api.search_ontology(
            "transport", "go_bp", summary=True, conn=conn,
        )
        assert result["total_matching"] >= 1
        assert result["results"] == []
        assert result["returned"] == 0

    def test_limit_1(self, conn):
        result = api.search_ontology(
            "transport", "go_bp", limit=1, conn=conn,
        )
        assert result["returned"] == 1
        assert result["total_matching"] >= 2
        assert result["truncated"] is True


# ---------------------------------------------------------------------------
# ontology_term_details edge cases
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestOntologyTermDetailsEdgeCases:
    def test_bare_go_term_id_coerced(self, conn):
        """Bare 'GO:0006979' (llm-review 2b.3) is coerced to the canonical
        'go:0006979' before the query runs and resolves a real term."""
        result = api.ontology_term_details(term_ids=["GO:0006979"], conn=conn)
        assert result["resolved_aliases"] == {"GO:0006979": ["go:0006979"]}
        assert result["not_found"] == []
        assert result["total_matching"] == 1
        assert result["results"][0]["term_id"] == "go:0006979"


# ---------------------------------------------------------------------------
# genes_by_ontology edge cases
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGenesByOntologyEdgeCases:
    def test_nonexistent_term_goes_to_not_found(self, conn):
        """Unknown term IDs land in not_found, total_matching=0."""
        result = api.genes_by_ontology(
            ontology="go_bp",
            organism="Prochlorococcus MED4",
            term_ids=["go:9999999"],
            conn=conn,
        )
        assert result["total_matching"] == 0
        assert result["not_found"] == ["go:9999999"]

    def test_top_terms_populated(self, conn):
        """top_terms has entries when we have multiple surviving terms."""
        result = api.genes_by_ontology(
            ontology="go_bp",
            organism="Prochlorococcus MED4",
            term_ids=["go:0006260", "go:0006139"],
            summary=True,
            conn=conn,
        )
        assert len(result["top_terms"]) >= 1

    def test_bare_kegg_pathway_term_id_coerced(self, conn):
        """Bare 'ko00910' (llm-review 2b.3) is coerced to the canonical
        'kegg.pathway:ko00910' before the query runs, resolves live rows,
        and is reported in resolved_aliases."""
        result = api.genes_by_ontology(
            ontology="kegg",
            organism="MED4",
            term_ids=["ko00910"],
            conn=conn,
        )
        assert result["total_matching"] > 0
        assert result["resolved_aliases"] == {"ko00910": ["kegg.pathway:ko00910"]}
        assert result["not_found"] == []


# ---------------------------------------------------------------------------
# gene_ontology_terms edge cases
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestGeneOntologyTermsEdgeCases:
    def test_no_terms_field(self, conn):
        """Gene with no terms for a specific ontology appears in no_terms."""
        # Use a gene unlikely to have Pfam annotations
        result = api.gene_ontology_terms(
            locus_tags=["PMT9312_0342"], organism="9312", ontology="pfam", conn=conn,
        )
        if result["total_matching"] == 0:
            assert "PMT9312_0342" in result["no_terms"]

    def test_all_ontology_mode(self, conn):
        result = api.gene_ontology_terms(
            locus_tags=[KNOWN_GENE], organism="MED4", ontology=None, conn=conn,
        )
        assert result["total_matching"] >= 1
        # Multiple ontology types in results
        ontology_types = {r.get("ontology_type") for r in result["results"]}
        assert len(ontology_types) >= 2

    def test_summary_mode(self, conn):
        result = api.gene_ontology_terms(
            locus_tags=[KNOWN_GENE], organism="MED4", ontology="go_bp", summary=True, conn=conn,
        )
        assert result["total_matching"] >= 1
        assert result["results"] == []
        assert result["returned"] == 0
        assert len(result["by_ontology"]) >= 1


# ---------------------------------------------------------------------------
# list_publications edge cases
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestListPublicationsEdgeCases:
    def test_search_text(self, conn):
        """search_text filters publications by content."""
        result = api.list_publications(
            search_text="light", conn=conn,
        )
        assert result["total_matching"] >= 1
        for row in result["results"]:
            assert "score" in row

    def test_combined_filters(self, conn):
        """organism + treatment_type filters stack."""
        org_only = api.list_publications(organism="MED4", conn=conn)
        combined = api.list_publications(
            organism="MED4", treatment_type="coculture", conn=conn,
        )
        assert combined["total_matching"] <= org_only["total_matching"]

    def test_verbose_result_has_abstract(self, conn):
        result = api.list_publications(verbose=True, limit=1, conn=conn)
        row = result["results"][0]
        assert "abstract" in row


# ---------------------------------------------------------------------------
# list_experiments edge cases
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestListExperimentsEdgeCases:
    def test_table_scope_filter(self, conn):
        """table_scope filter restricts experiments."""
        result = api.list_experiments(
            table_scope=["significant_only"], conn=conn,
        )
        for row in result["results"]:
            assert row["table_scope"] == "significant_only"

    def test_combined_organism_treatment(self, conn):
        """organism + treatment_type filters stack."""
        result = api.list_experiments(
            organism="MED4", treatment_type=["coculture"],
            conn=conn,
        )
        assert result["total_matching"] >= 1
        for row in result["results"]:
            assert "MED4" in row["organism_name"] or (
                any("MED4" in p for p in row["coculture_partner"])
            )
            assert "coculture" in row["treatment_type"]

    def test_verbose_adds_treatment_details(self, conn):
        result = api.list_experiments(verbose=True, limit=1, conn=conn)
        row = result["results"][0]
        for key in ("publication_title", "treatment", "control"):
            assert key in row

    def test_by_table_scope_populated(self, conn):
        result = api.list_experiments(summary=True, conn=conn)
        assert len(result["by_table_scope"]) >= 1
        for b in result["by_table_scope"]:
            assert "table_scope" in b
            assert "count" in b

    def test_bogus_treatment_type_warns(self, conn):
        """A valid organism + a closed-vocabulary typo yields exactly one
        warning naming the value and pointing at list_filter_values
        (llm-review 2b.3); the call itself still succeeds (rows unaffected
        by the typo)."""
        result = api.list_experiments(
            organism="MED4", treatment_type=["bogus"], conn=conn,
        )
        assert len(result["warnings"]) == 1
        assert "bogus" in result["warnings"][0]
        assert "list_filter_values" in result["warnings"][0]


# ---------------------------------------------------------------------------
# differential_expression_by_gene edge cases
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestDiffExprByGeneEdgeCases:
    def test_direction_up(self, conn):
        """direction='up' returns only upregulated rows."""
        result = api.differential_expression_by_gene(
            organism="MED4", direction="up", limit=5, conn=conn,
        )
        for row in result["results"]:
            assert row["expression_status"] == "significant_up"
        rbs = result["rows_by_status"]
        assert rbs["significant_down"] == 0
        assert rbs["not_significant"] == 0

    def test_direction_down(self, conn):
        """direction='down' returns only downregulated rows."""
        result = api.differential_expression_by_gene(
            organism="MED4", direction="down", limit=5, conn=conn,
        )
        for row in result["results"]:
            assert row["expression_status"] == "significant_down"
        rbs = result["rows_by_status"]
        assert rbs["significant_up"] == 0
        assert rbs["not_significant"] == 0

    def test_experiment_ids_filter(self, conn):
        """experiment_ids restricts results to those experiments."""
        # First get a valid experiment_id
        full = api.differential_expression_by_gene(
            locus_tags=[KNOWN_GENE], limit=1, conn=conn,
        )
        if not full["results"]:
            pytest.skip("No expression data for known gene")
        exp_id = full["results"][0]["experiment_id"]

        filtered = api.differential_expression_by_gene(
            locus_tags=[KNOWN_GENE], experiment_ids=[exp_id], conn=conn,
        )
        for row in filtered["results"]:
            assert row["experiment_id"] == exp_id

    def test_verbose_adds_product_and_experiment_name(self, conn):
        result = api.differential_expression_by_gene(
            locus_tags=[KNOWN_GENE], verbose=True, limit=1, conn=conn,
        )
        if result["results"]:
            row = result["results"][0]
            for key in ("product", "experiment_name", "treatment",
                        "gene_category", "omics_type"):
                assert key in row

    def test_rows_by_status_sums(self, conn):
        """rows_by_status values sum to total_matching."""
        result = api.differential_expression_by_gene(
            locus_tags=[KNOWN_GENE], summary=True, conn=conn,
        )
        rbs = result["rows_by_status"]
        assert sum(rbs.values()) == result["total_matching"]

    def test_experiments_field_populated(self, conn):
        """experiments list has entries with nested data."""
        result = api.differential_expression_by_gene(
            locus_tags=[KNOWN_GENE], summary=True, conn=conn,
        )
        assert result["experiment_count"] >= 1
        assert result["experiment_count"] == len(result["experiments"])
        exp = result["experiments"][0]
        assert "experiment_id" in exp
        assert "rows_by_status" in exp
        assert "matching_genes" in exp

    def test_not_found_gene(self, conn):
        """Fake gene mixed with real gene: fake appears in not_found."""
        result = api.differential_expression_by_gene(
            locus_tags=[KNOWN_GENE, "FAKE_GENE_XYZ"], conn=conn,
        )
        assert "FAKE_GENE_XYZ" in result["not_found"]

    def test_by_table_scope_populated(self, conn):
        """by_table_scope field is populated."""
        result = api.differential_expression_by_gene(
            organism="MED4", summary=True, conn=conn,
        )
        assert len(result["by_table_scope"]) >= 1


# ---------------------------------------------------------------------------
# pathway_enrichment / cluster_enrichment: raise on all-unknown ids and
# out-of-range level (Task 4, llm-review 2b.1)
# ---------------------------------------------------------------------------
@pytest.mark.kg
class TestEnrichmentRaisesEdgeCases:
    """An unknown experiment_id / analysis_id, or an out-of-range level,
    must raise a ValueError instead of returning a vacuous empty envelope."""

    @staticmethod
    def _a_real_experiment_id(conn):
        de = api.differential_expression_by_gene(
            organism="MED4", limit=1, conn=conn,
        )
        if not de["results"]:
            pytest.skip("No DE rows for MED4")
        return de["results"][0]["experiment_id"]

    def test_pathway_enrichment_all_unknown_experiment_ids_raises(self, conn):
        with pytest.raises(ValueError, match=r"experiment_ids not found: \['does-not-exist'\]"):
            api.pathway_enrichment(
                organism="MED4", experiment_ids=["does-not-exist"],
                ontology="cyanorak_role", level=1, conn=conn,
            )

    def test_pathway_enrichment_partial_unknown_keeps_running(self, conn):
        real_exp = self._a_real_experiment_id(conn)
        result = api.pathway_enrichment(
            organism="MED4", experiment_ids=[real_exp, "does-not-exist"],
            ontology="cyanorak_role", level=1, conn=conn,
        )
        envelope = result.to_envelope()
        assert envelope["not_found_experiments"] == ["does-not-exist"]

    def test_pathway_enrichment_level_out_of_range_raises(self, conn):
        real_exp = self._a_real_experiment_id(conn)
        with pytest.raises(
            ValueError,
            match=r"level 99 is out of range for ontology 'kegg' \(levels 0–\d+; 0 = root\)",
        ):
            api.pathway_enrichment(
                organism="MED4", experiment_ids=[real_exp],
                ontology="kegg", level=99, conn=conn,
            )

    def test_pathway_enrichment_flat_ontology_level_zero_still_works(self, conn):
        """cog_category is flat (max level 0) — level=0 must not raise."""
        real_exp = self._a_real_experiment_id(conn)
        result = api.pathway_enrichment(
            organism="MED4", experiment_ids=[real_exp],
            ontology="cog_category", level=0, conn=conn,
        )
        envelope = result.to_envelope()
        assert envelope["level"] == 0

    def test_pathway_enrichment_flat_ontology_level_one_raises_flat_message(self, conn):
        real_exp = self._a_real_experiment_id(conn)
        with pytest.raises(ValueError, match=r"levels 0 only — this ontology is flat"):
            api.pathway_enrichment(
                organism="MED4", experiment_ids=[real_exp],
                ontology="cog_category", level=1, conn=conn,
            )

    def test_cluster_enrichment_unknown_analysis_id_raises(self, conn):
        with pytest.raises(ValueError, match=r"analysis_id not found: 'ca:does-not-exist'"):
            api.cluster_enrichment(
                analysis_id="ca:does-not-exist", organism="MED4",
                ontology="cyanorak_role", level=1, conn=conn,
            )

    def test_cluster_enrichment_level_out_of_range_raises(self, conn):
        analyses = api.list_clustering_analyses(organism="MED4", limit=1, conn=conn)
        if not analyses["results"]:
            pytest.skip("No clustering analyses for MED4")
        analysis = analyses["results"][0]
        with pytest.raises(
            ValueError,
            match=r"level 99 is out of range for ontology 'kegg' \(levels 0–\d+; 0 = root\)",
        ):
            api.cluster_enrichment(
                analysis_id=analysis["analysis_id"],
                organism=analysis["organism_name"],
                ontology="kegg", level=99, conn=conn,
            )


# ---------------------------------------------------------------------------
# DM drill-down wrong-kind / impossible-filter routing (llm-review 2b.3)
# ---------------------------------------------------------------------------
_NUMERIC_DM_ID = (
    "derived_metric:journal.pone.0043432:"
    "table_s2_waldbauer_diel_metrics:damping_ratio"
)
_BOOLEAN_DM_ID = (
    "derived_metric:science.1243457:"
    "s2_med4_vesicle_proteome:vesicle_proteome_member"
)
_CATEGORICAL_DM_ID = (
    "derived_metric:science.1243457:"
    "s2_med4_vesicle_proteome:predicted_subcellular_localization"
)


@pytest.mark.kg
class TestDMDrillDownKindMismatch:
    """A derived_metric_ids / metric_types entry that exists as a
    DIFFERENT value_kind moves to not_matched_* with a sibling-tool
    warning — never silently into not_found_* (llm-review 2b.3)."""

    def test_numeric_id_into_boolean_tool(self, conn):
        data = api.genes_by_boolean_metric(
            derived_metric_ids=[_NUMERIC_DM_ID], conn=conn)
        assert data["not_found_ids"] == []
        assert data["not_matched_ids"] == [_NUMERIC_DM_ID]
        assert data["total_matching"] == 0
        assert any(
            f"{_NUMERIC_DM_ID} exists as value_kind=numeric" in w
            and "genes_by_numeric_metric" in w
            for w in data["warnings"]
        )

    def test_numeric_id_into_categorical_tool(self, conn):
        data = api.genes_by_categorical_metric(
            derived_metric_ids=[_NUMERIC_DM_ID], conn=conn)
        assert data["not_found_ids"] == []
        assert data["not_matched_ids"] == [_NUMERIC_DM_ID]
        assert any(
            f"{_NUMERIC_DM_ID} exists as value_kind=numeric" in w
            and "genes_by_numeric_metric" in w
            for w in data["warnings"]
        )

    def test_boolean_id_into_numeric_tool(self, conn):
        data = api.genes_by_numeric_metric(
            derived_metric_ids=[_BOOLEAN_DM_ID], conn=conn)
        assert data["not_found_ids"] == []
        assert data["not_matched_ids"] == [_BOOLEAN_DM_ID]
        assert any(
            f"{_BOOLEAN_DM_ID} exists as value_kind=boolean" in w
            and "genes_by_boolean_metric" in w
            for w in data["warnings"]
        )

    def test_categorical_id_into_numeric_tool(self, conn):
        data = api.genes_by_numeric_metric(
            derived_metric_ids=[_CATEGORICAL_DM_ID], conn=conn)
        assert data["not_matched_ids"] == [_CATEGORICAL_DM_ID]
        assert any(
            f"{_CATEGORICAL_DM_ID} exists as value_kind=categorical" in w
            and "genes_by_categorical_metric" in w
            for w in data["warnings"]
        )

    def test_wrong_kind_metric_type(self, conn):
        """metric_types selection: a numeric-only metric_type passed to
        the boolean tool moves to not_matched_metric_types."""
        data = api.genes_by_boolean_metric(
            metric_types=["damping_ratio"], conn=conn)
        assert data["not_found_metric_types"] == []
        assert data["not_matched_metric_types"] == ["damping_ratio"]
        assert any(
            "damping_ratio exists as value_kind=numeric" in w
            and "genes_by_numeric_metric" in w
            for w in data["warnings"]
        )

    def test_truly_absent_id_stays_not_found(self, conn):
        data = api.genes_by_numeric_metric(
            derived_metric_ids=["derived_metric:does-not-exist:foo:bar"],
            conn=conn,
        )
        assert data["not_found_ids"] == ["derived_metric:does-not-exist:foo:bar"]
        assert data["not_matched_ids"] == []

    def test_gene_derived_metrics_sibling_warning(self, conn):
        """gene_derived_metrics: value_kind filter conflicting with the
        actual kind of a requested derived_metric_ids entry warns (the
        row itself already lands in not_matched via the value_kind-gated
        OPTIONAL MATCH)."""
        data = api.gene_derived_metrics(
            ["PMM0090"], derived_metric_ids=[_NUMERIC_DM_ID],
            value_kind="boolean", conn=conn,
        )
        assert any(
            f"{_NUMERIC_DM_ID} exists as value_kind=numeric" in w
            and "genes_by_numeric_metric" in w
            for w in data["warnings"]
        )


@pytest.mark.kg
class TestDMDrillDownOrganismMismatch:
    """A correct-kind DM outside the requested organism surfaces via
    not_matched_organism + a warning listing the DM's real organism(s) —
    distinct from a metric_type/id that doesn't exist at all
    (llm-review 2b.3 bug fix)."""

    def test_damping_ratio_wrong_organism(self, conn):
        """damping_ratio only exists for MED4 — requesting MIT9313
        surfaces not_matched_organism, not a false not_found."""
        data = api.genes_by_numeric_metric(
            metric_types=["damping_ratio"], organism="MIT9313", conn=conn)
        assert data["not_found_metric_types"] == []
        assert data["not_matched_organism"] == "MIT9313"
        assert any("Prochlorococcus MED4" in w for w in data["warnings"])

    def test_absent_metric_type_not_confused_with_organism_mismatch(self, conn):
        """A metric_type that doesn't exist at all (any organism) must
        NOT be misreported as an organism mismatch."""
        data = api.genes_by_numeric_metric(
            metric_types=["totally_fake_metric_xyz"], organism="MED4",
            conn=conn,
        )
        assert data["not_matched_organism"] is None
        assert data["not_found_metric_types"] == ["totally_fake_metric_xyz"]


@pytest.mark.kg
class TestGenesByBooleanMetricPositiveOnlyFlag:
    """flag_value=False against a positive-only boolean DM keeps its by_metric
    row (count/false_count both 0) instead of dropping it, and warns
    (llm-review 2b.3)."""

    def test_positive_only_dm_flag_false(self, conn):
        data = api.genes_by_boolean_metric(
            derived_metric_ids=[_BOOLEAN_DM_ID], flag_value=False, conn=conn)
        assert data["total_matching"] == 0
        assert len(data["by_metric"]) == 1
        bm = data["by_metric"][0]
        assert bm["derived_metric_id"] == _BOOLEAN_DM_ID
        assert bm["count"] == 0
        assert bm["false_count"] == 0
        assert bm["dm_false_count"] == 0
        assert any(
            f"{_BOOLEAN_DM_ID} stores positive flags only" in w
            and "false_count" in w
            for w in data["warnings"]
        )
