"""Unit tests for query builder functions — no Neo4j needed.

Verifies Cypher structure and parameter correctness.
"""

import re

import pytest

from multiomics_explorer.kg.constants import ALL_ONTOLOGIES, GO_ONTOLOGIES
from multiomics_explorer.kg.queries_lib import (
    ONTOLOGY_CONFIG,
    build_gene_aa_sequence,
    build_gene_aa_sequence_summary,
    build_gene_existence_check,
    build_locus_tag_case_matches,
    build_gene_homologs,
    build_gene_homologs_summary,
    build_gene_neighbors,
    build_gene_neighbors_summary,
    build_gene_ontology_terms,
    build_gene_ontology_terms_summary,
    build_gene_overview,
    build_gene_overview_summary,
    build_gene_stub,
    build_genes_by_function,
    build_genes_by_function_summary,
    build_gene_details,
    build_gene_details_summary,
    build_list_gene_categories,
    build_list_growth_phases,
    build_list_organisms,
    build_list_organisms_summary,
    build_list_publications,
    build_list_publications_summary,
    build_list_experiments,
    build_list_experiments_summary,
    build_resolve_gene,
    build_search_homolog_groups,
    build_search_homolog_groups_summary,
    build_genes_by_homolog_group,
    build_genes_by_homolog_group_diagnostics,
    build_genes_by_homolog_group_summary,
    build_search_ontology,
    build_search_ontology_summary,
    build_differential_expression_by_gene,
    build_differential_expression_by_gene_summary_global,
    build_differential_expression_by_gene_summary_by_experiment,
    build_differential_expression_by_gene_summary_diagnostics,
    build_differential_expression_by_ortholog_group_check,
    build_differential_expression_by_ortholog_summary_global,
    build_differential_expression_by_ortholog_top_groups,
    build_differential_expression_by_ortholog_top_experiments,
    build_differential_expression_by_ortholog_results,
    build_differential_expression_by_ortholog_membership_counts,
    build_differential_expression_by_ortholog_diagnostics,
    build_resolve_organism_for_organism,
    build_resolve_organism_for_locus_tags,
    build_resolve_organism_for_experiments,
    build_gene_response_profile_envelope,
    build_gene_response_profile,
    build_ontology_landscape,
    build_ontology_max_level,
    build_ontology_expcov,
    build_ontology_experiment_check,
    build_ontology_organism_gene_count,
    build_gene_derived_metrics_summary,
    build_gene_derived_metrics,
    build_derived_metric_kind_lookup,
    build_genes_by_numeric_metric_diagnostics,
    build_genes_by_numeric_metric_summary,
    build_genes_by_numeric_metric,
    build_genes_by_boolean_metric_diagnostics,
    build_genes_by_boolean_metric_summary,
    build_genes_by_boolean_metric,
    build_genes_by_categorical_metric_diagnostics,
    build_genes_by_categorical_metric_summary,
    build_genes_by_categorical_metric,
)
from multiomics_explorer.kg.queries_lib import _hierarchy_walk


# 2d.4 (docs/tool-specs/2d4-genes-by-ontology-cross-organism.md, C6): the
# detail builder is driven by the page's buckets — `buckets=[{organism_name,
# term_id}]` replaces `organism` / `term_ids`, and it takes no size bounds
# (Query A already sized the buckets). Pre-2d.4 call sites keep their
# kwargs and go through this adapter.
_DETAIL_PLACEHOLDER_TERM = "term:placeholder"


def _detail_kw(**kw):
    org = kw.pop("organism", "Prochlorococcus MED4")
    term_ids = kw.pop("term_ids", None)
    kw.pop("min_gene_set_size", None)
    kw.pop("max_gene_set_size", None)
    kw["buckets"] = [
        {"organism_name": org, "term_id": tid}
        for tid in (term_ids or [_DETAIL_PLACEHOLDER_TERM])
    ]
    return kw


class TestHierarchyWalk:
    def test_go_bp_up(self):
        frag = _hierarchy_walk("go_bp", direction="up")
        assert frag["leaf_label"] == "BiologicalProcess"
        assert frag["gene_rel"] == "Gene_involved_in_biological_process"
        assert "Biological_process_is_a_biological_process" in frag["rel_union"]
        assert "Biological_process_part_of_biological_process" in frag["rel_union"]
        # Up walk binds gene → leaf, then leaf → ancestor
        assert "(g:Gene {organism_name: $org})-[r:Gene_involved_in_biological_process]->(leaf:BiologicalProcess)" in frag["bind_up"]
        assert "(leaf)-[:" in frag["walk_up"]
        assert "]->(t:BiologicalProcess)" in frag["walk_up"]

    def test_go_bp_down(self):
        frag = _hierarchy_walk("go_bp", direction="down")
        # Down walk: root matched first, then walk to descendants/leaves
        assert "(t:BiologicalProcess)<-[:" in frag["walk_down"]
        assert "]-(leaf:BiologicalProcess)" in frag["walk_down"]

    def test_flat_ontology_has_no_walk(self):
        frag = _hierarchy_walk("cog_category", direction="up")
        # Flat: t = leaf; walk_up is empty; bind goes directly to t
        assert frag["rel_union"] == ""
        assert frag["walk_up"] == ""
        assert "(g:Gene {organism_name: $org})-[r:Gene_in_cog_category]->(t:CogFunctionalCategory)" in frag["bind_up"]

    def test_tigr_role_two_level(self):
        """TigrRole is a two-level ontology (subrole -> mainrole) since the
        2026-08-29 KG rebuild: the up walk must traverse Tigr_role_is_a_tigr_role."""
        frag = _hierarchy_walk("tigr_role", direction="up")
        assert frag["leaf_label"] == "TigrRole"
        assert "Tigr_role_is_a_tigr_role" in frag["rel_union"]
        assert "Tigr_role_is_a_tigr_role" in frag["walk_up"]
        assert "(t:TigrRole)" in frag["walk_up"]

    def test_tigr_role_down(self):
        frag = _hierarchy_walk("tigr_role", direction="down")
        assert "(t:TigrRole)<-[:Tigr_role_is_a_tigr_role*0..]-(leaf:TigrRole)" in frag["walk_down"]

    def test_pfam_up_crosses_to_clan(self):
        frag = _hierarchy_walk("pfam", direction="up")
        # Pfam up: leaf=Pfam, walk via Pfam_in_pfam_clan *0..1, t can be Pfam or PfamClan
        assert "(leaf:Pfam)" in frag["bind_up"]
        assert "Pfam_in_pfam_clan" in frag["walk_up"]
        assert "*0..1" in frag["walk_up"]
        # target can be either label
        assert "t:Pfam OR t:PfamClan" in frag["walk_up"] or "t:PfamClan OR t:Pfam" in frag["walk_up"]

    def test_pfam_down_pfam_root(self):
        """Pfam root (level 1): no walk — t is the leaf."""
        frag = _hierarchy_walk("pfam", direction="down", root_label="Pfam")
        assert frag["walk_down"] == ""  # Pfam root has no Pfam descendants

    def test_pfam_down_pfamclan_root(self):
        """PfamClan root (level 0): walk down via Pfam_in_pfam_clan."""
        frag = _hierarchy_walk("pfam", direction="down", root_label="PfamClan")
        assert "(t:PfamClan)<-[:Pfam_in_pfam_clan]-(leaf:Pfam)" in frag["walk_down"]

    def test_kegg_single_label(self):
        frag = _hierarchy_walk("kegg", direction="up")
        assert frag["leaf_label"] == "KeggTerm"
        assert "Kegg_term_is_a_kegg_term" in frag["rel_union"]

    def test_unknown_ontology_raises(self):
        import pytest
        with pytest.raises(ValueError, match="Invalid ontology"):
            _hierarchy_walk("not_a_real_ontology", direction="up")

    def test_direction_required(self):
        import pytest
        with pytest.raises(ValueError, match="direction"):
            _hierarchy_walk("go_bp", direction="sideways")

    def test_brite_up_uses_bridge(self):
        frag = _hierarchy_walk("brite", direction="up")
        assert frag["leaf_label"] == "BriteCategory"
        assert frag["gene_rel"] == "Gene_has_kegg_ko"
        assert "Brite_category_is_a_brite_category" in frag["rel_union"]
        # 2-hop bind: Gene → KeggTerm → BriteCategory
        assert ":Gene_has_kegg_ko" in frag["bind_up"]
        assert ":KeggTerm" in frag["bind_up"]
        assert ":Kegg_term_in_brite_category" in frag["bind_up"]
        assert "(leaf:BriteCategory)" in frag["bind_up"]
        # Walk up within BriteCategory hierarchy
        assert "Brite_category_is_a_brite_category*0.." in frag["walk_up"]
        assert "(t:BriteCategory)" in frag["walk_up"]

    def test_brite_down_uses_bridge(self):
        frag = _hierarchy_walk("brite", direction="down")
        # Walk down: root → descendants within BriteCategory
        assert "(t:BriteCategory)<-[:Brite_category_is_a_brite_category*0..]-(leaf:BriteCategory)" in frag["walk_down"]

    def test_brite_bind_up_starts_with_standard_prefix(self):
        """bind_up must start with standard Gene prefix for expcov prefix-stripping."""
        frag = _hierarchy_walk("brite", direction="up")
        assert frag["bind_up"].startswith(
            "MATCH (g:Gene {organism_name: $org})"
        )


class TestOntologyConfigBrite:
    def test_brite_in_ontology_config(self):
        from multiomics_explorer.kg.queries_lib import ONTOLOGY_CONFIG
        assert "brite" in ONTOLOGY_CONFIG
        cfg = ONTOLOGY_CONFIG["brite"]
        assert cfg["label"] == "BriteCategory"
        assert cfg["gene_rel"] == "Gene_has_kegg_ko"
        assert cfg["hierarchy_rels"] == ["Brite_category_is_a_brite_category"]
        assert cfg["fulltext_index"] == "briteCategoryFullText"
        assert cfg["bridge"] == {
            "node_label": "KeggTerm",
            "edge": "Kegg_term_in_brite_category",
        }

    def test_brite_in_all_ontologies(self):
        from multiomics_explorer.kg.constants import ALL_ONTOLOGIES
        assert "brite" in ALL_ONTOLOGIES


class TestOntologyConfigTcdb:
    """TCDB ontology added to ONTOLOGY_CONFIG (Phase 2)."""

    def test_tcdb_in_ontology_config(self):
        from multiomics_explorer.kg.queries_lib import ONTOLOGY_CONFIG
        assert "tcdb" in ONTOLOGY_CONFIG
        cfg = ONTOLOGY_CONFIG["tcdb"]
        assert cfg["label"] == "TcdbFamily"
        assert cfg["gene_rel"] == "Gene_has_tcdb_family"
        assert cfg["hierarchy_rels"] == ["Tcdb_family_is_a_tcdb_family"]
        assert cfg["fulltext_index"] == "tcdbFamilyFullText"
        # No bridge (single-label tree ontology, like GO/EC/KEGG/CyanoRak)
        assert "bridge" not in cfg
        # No parent fields (only pfam has those)
        assert "parent_label" not in cfg
        assert "parent_fulltext_index" not in cfg

    def test_tcdb_in_all_ontologies(self):
        from multiomics_explorer.kg.constants import ALL_ONTOLOGIES
        assert "tcdb" in ALL_ONTOLOGIES

    def test_tcdb_appended_after_brite(self):
        """Order is load-bearing for regression-fixture determinism: tcdb
        must come after the existing 10 ontologies (after 'brite')."""
        from multiomics_explorer.kg.constants import ALL_ONTOLOGIES
        assert ALL_ONTOLOGIES.index("tcdb") > ALL_ONTOLOGIES.index("brite")


class TestOntologyConfigCazy:
    """CAZy ontology added to ONTOLOGY_CONFIG (Phase 2)."""

    def test_cazy_in_ontology_config(self):
        from multiomics_explorer.kg.queries_lib import ONTOLOGY_CONFIG
        assert "cazy" in ONTOLOGY_CONFIG
        cfg = ONTOLOGY_CONFIG["cazy"]
        assert cfg["label"] == "CazyFamily"
        assert cfg["gene_rel"] == "Gene_has_cazy_family"
        assert cfg["hierarchy_rels"] == ["Cazy_family_is_a_cazy_family"]
        assert cfg["fulltext_index"] == "cazyFamilyFullText"
        # No bridge (single-label tree ontology)
        assert "bridge" not in cfg
        # No parent fields
        assert "parent_label" not in cfg
        assert "parent_fulltext_index" not in cfg

    def test_cazy_in_all_ontologies(self):
        from multiomics_explorer.kg.constants import ALL_ONTOLOGIES
        assert "cazy" in ALL_ONTOLOGIES

    def test_cazy_appended_after_tcdb(self):
        """Order is load-bearing: cazy follows tcdb at the end of the list."""
        from multiomics_explorer.kg.constants import ALL_ONTOLOGIES
        assert ALL_ONTOLOGIES.index("cazy") > ALL_ONTOLOGIES.index("tcdb")


class TestHierarchyWalkTcdb:
    """_hierarchy_walk for tcdb routes through the single-label tree branch
    (the same branch GO/EC/KEGG/CyanoRak follow)."""

    def test_tcdb_up(self):
        frag = _hierarchy_walk("tcdb", direction="up")
        assert frag["leaf_label"] == "TcdbFamily"
        assert frag["gene_rel"] == "Gene_has_tcdb_family"
        assert frag["rel_union"] == "Tcdb_family_is_a_tcdb_family"
        # Bind: gene → leaf
        assert (
            "(g:Gene {organism_name: $org})-[r:Gene_has_tcdb_family]->(leaf:TcdbFamily)"
            in frag["bind_up"]
        )
        # Walk up: leaf → ancestor at any level via *0..
        assert "Tcdb_family_is_a_tcdb_family*0.." in frag["walk_up"]
        assert "(t:TcdbFamily)" in frag["walk_up"]

    def test_tcdb_down(self):
        frag = _hierarchy_walk("tcdb", direction="down")
        assert frag["leaf_label"] == "TcdbFamily"
        assert frag["gene_rel"] == "Gene_has_tcdb_family"
        # Walk down: root → leaf
        assert (
            "(t:TcdbFamily)<-[:Tcdb_family_is_a_tcdb_family*0..]-(leaf:TcdbFamily)"
            in frag["walk_down"]
        )

    def test_tcdb_bind_up_starts_with_standard_prefix(self):
        """bind_up must start with standard Gene prefix (no bridge ontology)."""
        frag = _hierarchy_walk("tcdb", direction="up")
        assert frag["bind_up"].startswith(
            "MATCH (g:Gene {organism_name: $org})"
        )


class TestHierarchyWalkCazy:
    """_hierarchy_walk for cazy: same single-label tree branch."""

    def test_cazy_up(self):
        frag = _hierarchy_walk("cazy", direction="up")
        assert frag["leaf_label"] == "CazyFamily"
        assert frag["gene_rel"] == "Gene_has_cazy_family"
        assert frag["rel_union"] == "Cazy_family_is_a_cazy_family"
        assert (
            "(g:Gene {organism_name: $org})-[r:Gene_has_cazy_family]->(leaf:CazyFamily)"
            in frag["bind_up"]
        )
        assert "Cazy_family_is_a_cazy_family*0.." in frag["walk_up"]
        assert "(t:CazyFamily)" in frag["walk_up"]

    def test_cazy_down(self):
        frag = _hierarchy_walk("cazy", direction="down")
        assert frag["leaf_label"] == "CazyFamily"
        assert (
            "(t:CazyFamily)<-[:Cazy_family_is_a_cazy_family*0..]-(leaf:CazyFamily)"
            in frag["walk_down"]
        )

    def test_cazy_bind_up_starts_with_standard_prefix(self):
        frag = _hierarchy_walk("cazy", direction="up")
        assert frag["bind_up"].startswith(
            "MATCH (g:Gene {organism_name: $org})"
        )


class TestOntologyConfigSubcellularLocalization:
    """subcellular_localization (PSORTb) ontology added to ONTOLOGY_CONFIG."""

    def test_subcellular_localization_in_ontology_config(self):
        from multiomics_explorer.kg.queries_lib import ONTOLOGY_CONFIG
        assert "subcellular_localization" in ONTOLOGY_CONFIG
        cfg = ONTOLOGY_CONFIG["subcellular_localization"]
        assert cfg["label"] == "SubcellularLocalization"
        assert cfg["gene_rel"] == "Gene_has_subcellular_localization"
        assert cfg["hierarchy_rels"] == []  # flat — no hierarchy
        assert cfg["fulltext_index"] == "subcellularLocalizationFullText"
        assert "bridge" not in cfg
        assert "parent_label" not in cfg
        # Annotation-trust surface: the PSORTb-era `edge_props` key is
        # superseded by `verbose_edge` (native detail, verbose-only).
        # `score` keeps its `localization_score` output-column name.
        assert "edge_props" not in cfg
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns(
            "subcellular_localization", verbose=False) == []
        assert ontology_row_columns(
            "subcellular_localization", verbose=True) == ["localization_score"]

    def test_subcellular_localization_in_all_ontologies(self):
        from multiomics_explorer.kg.constants import ALL_ONTOLOGIES
        assert "subcellular_localization" in ALL_ONTOLOGIES

    def test_subcellular_localization_appended_after_cazy(self):
        """Order is load-bearing for regression-fixture determinism."""
        from multiomics_explorer.kg.constants import ALL_ONTOLOGIES
        assert ALL_ONTOLOGIES.index("subcellular_localization") > \
               ALL_ONTOLOGIES.index("cazy")


class TestOntologyConfigSignalPeptideType:
    """signal_peptide_type (SignalP) ontology added to ONTOLOGY_CONFIG."""

    def test_signal_peptide_type_in_ontology_config(self):
        from multiomics_explorer.kg.queries_lib import ONTOLOGY_CONFIG
        assert "signal_peptide_type" in ONTOLOGY_CONFIG
        cfg = ONTOLOGY_CONFIG["signal_peptide_type"]
        assert cfg["label"] == "SignalPeptideType"
        assert cfg["gene_rel"] == "Gene_has_signal_peptide_type"
        assert cfg["hierarchy_rels"] == []  # flat
        assert cfg["fulltext_index"] == "signalPeptideTypeFullText"
        assert "bridge" not in cfg
        assert "parent_label" not in cfg
        # Annotation-trust surface: `edge_props` superseded by `verbose_edge`
        # (native detail, verbose-only). The three SignalP output columns keep
        # their existing names.
        assert "edge_props" not in cfg
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns("signal_peptide_type", verbose=False) == []
        assert ontology_row_columns("signal_peptide_type", verbose=True) == [
            "signal_peptide_probability",
            "signal_peptide_cleavage_site",
            "signal_peptide_cleavage_probability",
        ]

    def test_signal_peptide_type_in_all_ontologies(self):
        from multiomics_explorer.kg.constants import ALL_ONTOLOGIES
        assert "signal_peptide_type" in ALL_ONTOLOGIES

    def test_signal_peptide_type_appended_after_subcellular_localization(self):
        """Order is load-bearing."""
        from multiomics_explorer.kg.constants import ALL_ONTOLOGIES
        assert ALL_ONTOLOGIES.index("signal_peptide_type") > \
               ALL_ONTOLOGIES.index("subcellular_localization")


class TestEdgePropsAbsentOnOtherOntologies:
    """The PSORTb-era `edge_props` key is gone registry-wide (superseded by
    `trust` / `compact_edge` / `verbose_edge`). Native detail is declared
    only where the KG carries it."""

    @pytest.mark.parametrize("ontology", [
        "go_bp", "go_mf", "go_cc", "ec", "kegg",
        "cog_category", "cyanorak_role", "tigr_role", "pfam",
        "brite", "cazy",
    ])
    def test_no_native_detail_on_axes_only_ontologies(self, ontology):
        from multiomics_explorer.kg.queries_lib import ONTOLOGY_CONFIG
        cfg = ONTOLOGY_CONFIG[ontology]
        assert "edge_props" not in cfg
        assert cfg.get("verbose_edge", []) in (None, []), (
            f"{ontology!r} declares native detail it does not carry"
        )

    @pytest.mark.parametrize("ontology", ["tcdb", "merops", "interpro", "ncbifam"])
    def test_native_detail_ontologies_use_verbose_edge_not_edge_props(
        self, ontology
    ):
        from multiomics_explorer.kg.queries_lib import ONTOLOGY_CONFIG
        cfg = ONTOLOGY_CONFIG[ontology]
        assert "edge_props" not in cfg
        assert cfg["verbose_edge"]


class TestBuildResolveGene:
    def test_basic(self):
        cypher, params = build_resolve_gene(identifier="PMM0001")
        assert "MATCH (g:Gene)" in cypher
        assert params["identifier"] == "PMM0001"
        assert params["organism_names"] is None

    def test_with_organism(self):
        cypher, params = build_resolve_gene(identifier="dnaN", organism_names=["MED4"])
        assert params["organism_names"] == ["MED4"]
        assert "IN $organism_names" in cypher
        assert "g.organism_name IN $organism_names" in cypher

    def test_organism_case_insensitive(self):
        """Organism filter uses toLower for case-insensitive matching."""
        cypher, params = build_resolve_gene(identifier="recF", organism_names=["prochlorococcus"])
        assert params["organism_names"] == ["prochlorococcus"]
        assert "IN $organism_names" in cypher

    def test_organism_multi_word_partial(self):
        """2.8: multi-word names arrive resolved; exact IN match, no word split."""
        cypher, params = build_resolve_gene(identifier="recF", organism_names=["Alteromonas EZ55"])
        assert params["organism_names"] == ["Alteromonas EZ55"]
        assert "g.organism_name IN $organism_names" in cypher
        assert "ALL(word IN split(" not in cypher

    def test_returns_expected_columns(self):
        cypher, _ = build_resolve_gene(identifier="x")
        for col in ["locus_tag", "gene_name", "product", "organism_name"]:
            assert col in cypher

    def test_matches_all_identifiers(self):
        """Query checks all_identifiers list for alternate IDs (old locus tags, RefSeq IDs)."""
        cypher, _ = build_resolve_gene(identifier="x")
        assert "ANY(id IN g.all_identifiers WHERE toLower(id) = toLower($identifier))" in cypher

    def test_order_by_organism_then_locus_tag(self):
        cypher, _ = build_resolve_gene(identifier="x")
        assert "ORDER BY g.organism_name, g.locus_tag" in cypher

    def test_identifier_uses_tolower(self):
        """All three identifier match conditions use toLower for case-insensitive matching."""
        cypher, _ = build_resolve_gene(identifier="PMM0001")
        assert "toLower(g.locus_tag) = toLower($identifier)" in cypher
        assert "toLower(g.gene_name) = toLower($identifier)" in cypher
        assert "ANY(id IN g.all_identifiers WHERE toLower(id) = toLower($identifier))" in cypher


class TestBuildGenesByFunction:
    def test_no_filters(self):
        cypher, params = build_genes_by_function(search_text="DNA repair")
        assert "fulltext" in cypher.lower() or "geneFullText" in cypher
        assert params["search_text"] == "DNA repair"
        assert params["organism_names"] is None
        assert params["gene_categories"] is None
        assert params["min_quality"] == 0

    def test_organism_filter(self):
        """Organism filter uses toLower for case-insensitive matching."""
        cypher, params = build_genes_by_function(search_text="x", organism_names=["prochlorococcus"])
        assert params["organism_names"] == ["prochlorococcus"]
        assert "IN $organism_names" in cypher

    def test_gene_categories_filter(self):
        """When gene_categories is provided, it is passed as $gene_categories."""
        cypher, params = build_genes_by_function(
            search_text="x", gene_categories=["Photosynthesis"],
        )
        assert params["gene_categories"] == ["Photosynthesis"]
        assert "gene_category" in cypher
        assert "$gene_categories" in cypher

    def test_gene_categories_list_multiple(self):
        """`R4` — g.gene_category IN $gene_categories (multi-value list)."""
        cypher, params = build_genes_by_function(
            search_text="urea", gene_categories=["transport", "metabolism"],
        )
        assert "g.gene_category IN $gene_categories" in cypher
        assert params["gene_categories"] == ["transport", "metabolism"]

    def test_min_quality_filter(self):
        _, params = build_genes_by_function(search_text="x", min_quality=2)
        assert params["min_quality"] == 2

    def test_combined_filters(self):
        """All three filters (organism, gene_categories, min_quality) in WHERE."""
        cypher, params = build_genes_by_function(
            search_text="x", organism_names=["MED4"], gene_categories=["Photosynthesis"],
            min_quality=2,
        )
        assert "IN $organism_names" in cypher
        assert "$gene_categories" in cypher
        assert "$min_quality" in cypher
        assert params["organism_names"] == ["MED4"]
        assert params["gene_categories"] == ["Photosynthesis"]
        assert params["min_quality"] == 2

    def test_returns_expected_columns(self):
        """RETURN clause includes all compact columns."""
        cypher, _ = build_genes_by_function(search_text="x")
        for col in ["locus_tag", "gene_name", "product", "organism_name",
                     "gene_category", "annotation_quality", "score"]:
            assert col in cypher

    def test_order_by(self):
        """ORDER BY score DESC, g.locus_tag."""
        cypher, _ = build_genes_by_function(search_text="x")
        assert "ORDER BY score DESC, g.locus_tag" in cypher

    def test_verbose_false(self):
        """Compact mode excludes function_description and gene_summary."""
        cypher, _ = build_genes_by_function(search_text="x", verbose=False)
        assert "function_description" not in cypher
        assert "gene_summary" not in cypher

    def test_verbose_true(self):
        """Verbose mode includes function_description and gene_summary."""
        cypher, _ = build_genes_by_function(search_text="x", verbose=True)
        assert "function_description" in cypher
        assert "gene_summary" in cypher

    def test_limit_clause(self):
        """LIMIT is added when limit is provided."""
        cypher, params = build_genes_by_function(search_text="x", limit=50)
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 50

    def test_limit_none(self):
        """No LIMIT when limit is None."""
        cypher, _ = build_genes_by_function(search_text="x", limit=None)
        assert "LIMIT" not in cypher

    def test_offset_emits_skip(self):
        cypher, params = build_genes_by_function(
            search_text="x", limit=10, offset=5,
        )
        assert "SKIP $offset" in cypher
        assert params["offset"] == 5
        # SKIP must come before LIMIT
        assert cypher.index("SKIP") < cypher.index("LIMIT")

    def test_offset_zero_no_skip(self):
        cypher, params = build_genes_by_function(
            search_text="x", limit=10, offset=0,
        )
        assert "SKIP" not in cypher
        assert "offset" not in params


class TestBuildGenesByFunctionSummary:
    def test_no_filters(self):
        cypher, params = build_genes_by_function_summary(search_text="DNA repair")
        assert "geneFullText" in cypher
        assert params["search_text"] == "DNA repair"
        assert params["organism_names"] is None
        assert params["gene_categories"] is None

    def test_with_filters(self):
        """Filters are applied to the summary query."""
        cypher, params = build_genes_by_function_summary(
            search_text="x", organism_names=["MED4"], gene_categories=["Photosynthesis"],
            min_quality=2,
        )
        assert "IN $organism_names" in cypher
        assert params["organism_names"] == ["MED4"]
        assert params["gene_categories"] == ["Photosynthesis"]
        assert params["min_quality"] == 2

    def test_returns_total_search_hits_and_total_matching(self):
        """RETURN clause includes both total_search_hits and total_matching."""
        cypher, _ = build_genes_by_function_summary(search_text="x")
        assert "total_search_hits" in cypher
        assert "total_matching" in cypher

    def test_returns_breakdowns(self):
        """RETURN clause includes by_organism and by_category."""
        cypher, _ = build_genes_by_function_summary(search_text="x")
        assert "by_organism" in cypher
        assert "by_category" in cypher

    def test_returns_score_stats(self):
        """RETURN clause includes score_max and score_median."""
        cypher, _ = build_genes_by_function_summary(search_text="x")
        assert "score_max" in cypher
        assert "score_median" in cypher



class TestBuildGeneOverview:
    def test_returns_expected_columns(self):
        """UNWIND + MATCH, returns 11 compact columns, $locus_tags in params."""
        cypher, params = build_gene_overview(locus_tags=["PMM1428"])
        assert "UNWIND" in cypher
        assert "MATCH (g:Gene" in cypher
        assert params["locus_tags"] == ["PMM1428"]
        expected_columns = [
            "locus_tag", "gene_name", "product", "gene_category",
            "annotation_quality", "organism_name", "annotation_types",
            "expression_edge_count", "significant_up_count", "significant_down_count",
            "closest_ortholog_group_size", "closest_ortholog_genera",
            "cluster_membership_count", "cluster_types",
        ]
        for col in expected_columns:
            assert col in cypher, f"Missing column '{col}' in RETURN clause"

    def test_verbose_false(self):
        """Compact mode omits gene_summary, function_description, all_identifiers."""
        cypher, _ = build_gene_overview(locus_tags=["PMM1428"], verbose=False)
        assert "gene_summary" not in cypher
        assert "function_description" not in cypher
        assert "all_identifiers" not in cypher

    def test_verbose_true(self):
        """Verbose mode includes gene_summary, function_description, all_identifiers."""
        cypher, _ = build_gene_overview(locus_tags=["PMM1428"], verbose=True)
        assert "gene_summary" in cypher
        assert "function_description" in cypher
        assert "all_identifiers" in cypher

    def test_limit_clause(self):
        """limit=10 adds LIMIT $limit to Cypher."""
        cypher, params = build_gene_overview(locus_tags=["PMM1428"], limit=10)
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10

    def test_limit_none(self):
        """limit=None omits LIMIT clause."""
        cypher, params = build_gene_overview(locus_tags=["PMM1428"], limit=None)
        assert "LIMIT" not in cypher
        assert "limit" not in params

    def test_order_by(self):
        """Results ordered by locus_tag."""
        cypher, _ = build_gene_overview(locus_tags=["PMM1428"])
        assert "ORDER BY g.locus_tag" in cypher

    def test_offset_emits_skip(self):
        cypher, params = build_gene_overview(
            locus_tags=["PMM1428"], limit=10, offset=5,
        )
        assert "SKIP $offset" in cypher
        assert params["offset"] == 5
        assert cypher.index("SKIP") < cypher.index("LIMIT")

    def test_offset_zero_no_skip(self):
        cypher, params = build_gene_overview(
            locus_tags=["PMM1428"], limit=10, offset=0,
        )
        assert "SKIP" not in cypher
        assert "offset" not in params

    def test_compact_includes_per_kind_dm_counts(self):
        """Compact mode always includes per-kind DM count columns."""
        cypher, _ = build_gene_overview(locus_tags=["PMM1428"], verbose=False)
        assert "boolean_metric_count" in cypher
        assert "numeric_metric_count" in cypher
        assert "categorical_metric_count" in cypher

    def test_compact_omits_types_observed_and_compartments(self):
        """Compact mode omits per-kind types lists and compartments_observed."""
        cypher, _ = build_gene_overview(locus_tags=["PMM1428"], verbose=False)
        assert "numeric_metric_types_observed" not in cypher
        assert "boolean_metric_types_observed" not in cypher
        assert "categorical_metric_types_observed" not in cypher
        assert "compartments_observed" not in cypher

    def test_verbose_includes_types_observed_and_compartments(self):
        """Verbose mode adds per-kind types lists and compartments_observed."""
        cypher, _ = build_gene_overview(locus_tags=["PMM1428"], verbose=True)
        assert "numeric_metric_types_observed" in cypher
        assert "boolean_metric_types_observed" in cypher
        assert "categorical_metric_types_observed" in cypher
        assert "compartments_observed" in cypher

    def test_uses_post_d8_prop_names(self):
        """Uses post-D8 KG names (boolean_metric_count, not classifier_flag_count)."""
        cypher, _ = build_gene_overview(locus_tags=["PMM1428"])
        assert "classifier_flag" not in cypher
        assert "classifier_label" not in cypher


class TestBuildGeneOverviewSummary:
    def test_returns_summary_keys(self):
        """Summary query uses OPTIONAL MATCH, frequencies, flatten."""
        cypher, params = build_gene_overview_summary(locus_tags=["PMM1428"])
        assert "OPTIONAL MATCH" in cypher
        assert "apoc.coll.frequencies" in cypher
        assert "apoc.coll.flatten" in cypher
        assert "total_matching" in cypher
        assert "by_organism" in cypher
        assert "by_category" in cypher
        assert "by_annotation_type" in cypher
        assert "has_expression" in cypher
        assert "has_significant_expression" in cypher
        assert "has_orthologs" in cypher
        assert "has_clusters" in cypher
        assert "not_found" in cypher
        assert params["locus_tags"] == ["PMM1428"]

    def test_not_found_logic(self):
        """Summary query detects not_found via OPTIONAL MATCH + CASE WHEN g IS NULL."""
        cypher, _ = build_gene_overview_summary(locus_tags=["PMM1428", "FAKE"])
        assert "OPTIONAL MATCH" in cypher
        assert "CASE WHEN g IS NULL" in cypher

    def test_has_derived_metrics_in_summary(self):
        """Summary emits has_derived_metrics using post-D8 arithmetic."""
        cypher, _ = build_gene_overview_summary(locus_tags=["PMM1428"])
        assert "has_derived_metrics" in cypher
        assert "boolean_metric_count" in cypher
        assert "numeric_metric_count" in cypher
        assert "categorical_metric_count" in cypher

    def test_summary_uses_post_d8_prop_names(self):
        """Summary uses post-D8 prop names (no classifier_* references)."""
        cypher, _ = build_gene_overview_summary(locus_tags=["PMM1428"])
        assert "classifier_flag" not in cypher
        assert "classifier_label" not in cypher


class TestBuildGeneDetails:
    def test_batch_locus_tags(self):
        """Batch query with locus_tags list, g {.*} in RETURN."""
        cypher, params = build_gene_details(locus_tags=["PMM0001", "PMM0002"])
        assert params["locus_tags"] == ["PMM0001", "PMM0002"]
        assert "UNWIND $locus_tags" in cypher
        assert "g {.*}" in cypher
        assert "ORDER BY" in cypher

    def test_limit(self):
        cypher, params = build_gene_details(locus_tags=["PMM0001"], limit=10)
        assert params["limit"] == 10
        assert "LIMIT $limit" in cypher

    def test_no_limit(self):
        cypher, params = build_gene_details(locus_tags=["PMM0001"])
        assert "LIMIT" not in cypher

    def test_build_get_gene_details_retired(self):
        """build_get_gene_details no longer importable from queries_lib."""
        import multiomics_explorer.kg.queries_lib as ql
        assert not hasattr(ql, "build_get_gene_details")

    def test_build_get_gene_details_homologs_deleted(self):
        """build_get_gene_details_homologs no longer importable from queries_lib."""
        import multiomics_explorer.kg.queries_lib as ql
        assert not hasattr(ql, "build_get_gene_details_homologs")

    def test_offset_emits_skip(self):
        cypher, params = build_gene_details(
            locus_tags=["PMM0001"], limit=10, offset=5,
        )
        assert "SKIP $offset" in cypher
        assert params["offset"] == 5
        assert cypher.index("SKIP") < cypher.index("LIMIT")

    def test_offset_zero_no_skip(self):
        cypher, params = build_gene_details(
            locus_tags=["PMM0001"], limit=10, offset=0,
        )
        assert "SKIP" not in cypher
        assert "offset" not in params


class TestBuildGeneDetailsSummary:
    def test_summary_returns_total_and_not_found(self):
        cypher, params = build_gene_details_summary(locus_tags=["PMM0001"])
        assert params["locus_tags"] == ["PMM0001"]
        assert "total_matching" in cypher
        assert "not_found" in cypher
        assert "OPTIONAL MATCH" in cypher


class TestRemovedExpressionBuilders:
    """Verify old expression builders are removed (schema migration B1)."""

    def test_build_query_expression_removed(self):
        import multiomics_explorer.kg.queries_lib as ql
        assert not hasattr(ql, "build_query_expression")

    def test_build_compare_conditions_removed(self):
        import multiomics_explorer.kg.queries_lib as ql
        assert not hasattr(ql, "build_compare_conditions")

    def test_build_list_condition_types_removed(self):
        import multiomics_explorer.kg.queries_lib as ql
        assert not hasattr(ql, "build_list_condition_types")

    def test_direct_expr_rels_constant_removed(self):
        import multiomics_explorer.kg.queries_lib as ql
        assert not hasattr(ql, "DIRECT_EXPR_RELS")


class TestBuildGeneHomologs:
    def test_no_filters(self):
        """No filters: UNWIND + MATCH pattern, no WHERE clause."""
        cypher, params = build_gene_homologs(locus_tags=["PMM0845"])
        assert "UNWIND $locus_tags" in cypher
        assert "MATCH (g:Gene {locus_tag: lt})-[:Gene_in_ortholog_group]->(og:OrthologGroup)" in cypher
        assert "WHERE" not in cypher
        assert params["locus_tags"] == ["PMM0845"]

    def test_returns_compact_columns(self):
        """Compact mode (verbose=False) returns 8 columns."""
        cypher, _ = build_gene_homologs(locus_tags=["PMM0845"])
        for col in [
            "locus_tag", "organism_name", "group_id",
            "consensus_gene_name", "consensus_product",
            "taxonomic_level", "source", "specificity_rank",
        ]:
            assert col in cypher

    def test_order_by(self):
        """ORDER BY locus_tag, specificity_rank, source."""
        cypher, _ = build_gene_homologs(locus_tags=["x"])
        assert "ORDER BY g.locus_tag, og.specificity_rank, og.source" in cypher

    def test_source_filter(self):
        cypher, params = build_gene_homologs(locus_tags=["x"], source="cyanorak")
        assert "og.source = $source" in cypher
        assert params["source"] == "cyanorak"

    def test_taxonomic_level_filter(self):
        cypher, params = build_gene_homologs(locus_tags=["x"], taxonomic_level="Bacteria")
        assert "og.taxonomic_level = $level" in cypher
        assert params["level"] == "Bacteria"

    def test_max_specificity_rank_filter(self):
        cypher, params = build_gene_homologs(locus_tags=["x"], max_specificity_rank=1)
        assert "og.specificity_rank <= $max_rank" in cypher
        assert params["max_rank"] == 1

    def test_combined_filters(self):
        """All three filters (source, taxonomic_level, max_specificity_rank) in WHERE."""
        cypher, params = build_gene_homologs(
            locus_tags=["x"], source="eggnog", taxonomic_level="Bacteria",
            max_specificity_rank=3,
        )
        assert "og.source = $source" in cypher
        assert "og.taxonomic_level = $level" in cypher
        assert "og.specificity_rank <= $max_rank" in cypher
        assert params["source"] == "eggnog"
        assert params["level"] == "Bacteria"
        assert params["max_rank"] == 3

    def test_no_filter_when_all_none(self):
        """No WHERE clause when all filters are None."""
        cypher, params = build_gene_homologs(locus_tags=["x"])
        assert "WHERE" not in cypher
        assert params == {"locus_tags": ["x"]}

    def test_verbose_false_no_extra_columns(self):
        """Compact mode excludes verbose-only columns."""
        cypher, _ = build_gene_homologs(locus_tags=["x"], verbose=False)
        assert "member_count" not in cypher
        assert "organism_count" not in cypher
        assert "genera" not in cypher
        assert "has_cross_genus_members" not in cypher
        assert "description" not in cypher
        assert "functional_description" not in cypher

    def test_verbose_true_includes_extra_columns(self):
        """Verbose mode adds member_count, organism_count, genera, has_cross_genus_members, description, functional_description."""
        cypher, _ = build_gene_homologs(locus_tags=["x"], verbose=True)
        assert "og.member_count AS member_count" in cypher
        assert "og.organism_count AS organism_count" in cypher
        assert "og.genera AS genera" in cypher
        assert "og.has_cross_genus_members AS has_cross_genus_members" in cypher
        assert "og.description AS description" in cypher
        assert "og.functional_description AS functional_description" in cypher

    def test_specificity_rank_always_in_compact(self):
        """specificity_rank is returned in compact mode (not verbose-only)."""
        cypher, _ = build_gene_homologs(locus_tags=["x"], verbose=False)
        assert "og.specificity_rank AS specificity_rank" in cypher

    def test_group_id_uses_og_id(self):
        """group_id maps to og.id (prefixed), not og.name."""
        cypher, _ = build_gene_homologs(locus_tags=["x"])
        assert "og.id AS group_id" in cypher

    def test_limit_clause(self):
        """LIMIT is added when limit is provided."""
        cypher, params = build_gene_homologs(locus_tags=["x"], limit=50)
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 50

    def test_limit_none(self):
        """No LIMIT when limit is None."""
        cypher, _ = build_gene_homologs(locus_tags=["x"], limit=None)
        assert "LIMIT" not in cypher

    def test_gene_in_ortholog_group(self):
        """Uses Gene_in_ortholog_group relationship and OrthologGroup label."""
        cypher, _ = build_gene_homologs(locus_tags=["x"])
        assert "Gene_in_ortholog_group" in cypher
        assert "OrthologGroup" in cypher

    @pytest.mark.parametrize("rank", [0, 1, 2, 3])
    def test_max_specificity_rank_boundary_values(self, rank):
        """Each valid rank value (0-3) produces correct WHERE clause."""
        cypher, params = build_gene_homologs(locus_tags=["x"], max_specificity_rank=rank)
        assert "og.specificity_rank <= $max_rank" in cypher
        assert params["max_rank"] == rank

    def test_multiple_locus_tags(self):
        """Accepts multiple locus tags."""
        cypher, params = build_gene_homologs(locus_tags=["PMM0845", "PMM1428"])
        assert params["locus_tags"] == ["PMM0845", "PMM1428"]

    def test_offset_emits_skip(self):
        cypher, params = build_gene_homologs(
            locus_tags=["PMM0845"], limit=10, offset=5,
        )
        assert "SKIP $offset" in cypher
        assert params["offset"] == 5
        assert cypher.index("SKIP") < cypher.index("LIMIT")

    def test_offset_zero_no_skip(self):
        cypher, params = build_gene_homologs(
            locus_tags=["PMM0845"], limit=10, offset=0,
        )
        assert "SKIP" not in cypher
        assert "offset" not in params

    def test_cyanorak_roles_filter(self):
        cypher, params = build_gene_homologs(
            locus_tags=["PMM0845"], cyanorak_roles=["cyanorak.role:G.3"])
        assert "Og_has_cyanorak_role" in cypher
        assert "CyanorakRole" in cypher
        assert "$cyanorak_roles" in cypher
        assert params["cyanorak_roles"] == ["cyanorak.role:G.3"]

    def test_cog_categories_filter(self):
        cypher, params = build_gene_homologs(
            locus_tags=["PMM0845"], cog_categories=["cog.category:J"])
        assert "Og_in_cog_category" in cypher
        assert "CogFunctionalCategory" in cypher
        assert "$cog_categories" in cypher
        assert params["cog_categories"] == ["cog.category:J"]

    def test_both_ontology_filters(self):
        cypher, params = build_gene_homologs(
            locus_tags=["PMM0845"],
            cyanorak_roles=["cyanorak.role:G.3"],
            cog_categories=["cog.category:J"],
        )
        assert "Og_has_cyanorak_role" in cypher
        assert "Og_in_cog_category" in cypher
        assert params["cyanorak_roles"] == ["cyanorak.role:G.3"]
        assert params["cog_categories"] == ["cog.category:J"]

    def test_ontology_filter_none_no_clause(self):
        cypher, params = build_gene_homologs(locus_tags=["PMM0845"])
        assert "Og_has_cyanorak_role" not in cypher
        assert "Og_in_cog_category" not in cypher
        assert "cyanorak_roles" not in params
        assert "cog_categories" not in params

    def test_verbose_includes_ontology_columns(self):
        cypher, _ = build_gene_homologs(locus_tags=["PMM0845"], verbose=True)
        assert "cyanorak_roles" in cypher
        assert "cog_categories" in cypher
        assert "Og_has_cyanorak_role" in cypher
        assert "Og_in_cog_category" in cypher
        assert "OPTIONAL MATCH" in cypher

    def test_verbose_false_excludes_ontology_columns(self):
        cypher, _ = build_gene_homologs(locus_tags=["PMM0845"], verbose=False)
        assert "cyanorak_roles" not in cypher
        assert "cog_categories" not in cypher


class TestBuildGeneHomologsSummary:
    def test_returns_summary_columns(self):
        """Returns total_matching, by_organism, by_source, not_found, no_groups."""
        cypher, params = build_gene_homologs_summary(locus_tags=["PMM0845"])
        for col in ["total_matching", "by_organism", "by_source", "not_found", "no_groups"]:
            assert col in cypher
        assert params["locus_tags"] == ["PMM0845"]

    def test_uses_optional_match(self):
        """Summary uses OPTIONAL MATCH for gene and OG lookups."""
        cypher, _ = build_gene_homologs_summary(locus_tags=["x"])
        assert "OPTIONAL MATCH" in cypher

    def test_has_unwind(self):
        """Has UNWIND $locus_tags."""
        cypher, _ = build_gene_homologs_summary(locus_tags=["x"])
        assert "UNWIND $locus_tags" in cypher

    def test_source_filter_forwarded(self):
        """Source filter is forwarded to WHERE clause."""
        cypher, params = build_gene_homologs_summary(locus_tags=["x"], source="cyanorak")
        assert "og.source = $source" in cypher
        assert params["source"] == "cyanorak"

    def test_taxonomic_level_filter_forwarded(self):
        """Taxonomic level filter is forwarded to WHERE clause."""
        cypher, params = build_gene_homologs_summary(locus_tags=["x"], taxonomic_level="Bacteria")
        assert "og.taxonomic_level = $level" in cypher
        assert params["level"] == "Bacteria"

    def test_max_specificity_rank_filter_forwarded(self):
        """Max specificity rank filter is forwarded to WHERE clause."""
        cypher, params = build_gene_homologs_summary(locus_tags=["x"], max_specificity_rank=2)
        assert "og.specificity_rank <= $max_rank" in cypher
        assert params["max_rank"] == 2

    def test_no_filter_when_all_none(self):
        """No OG filter WHERE clause when all filters are None."""
        cypher, params = build_gene_homologs_summary(locus_tags=["x"])
        # No og.source / og.taxonomic_level / og.specificity_rank conditions
        assert "og.source" not in cypher
        assert "og.taxonomic_level" not in cypher
        assert "og.specificity_rank" not in cypher
        assert params == {"locus_tags": ["x"]}

    def test_cyanorak_roles_filter_forwarded(self):
        cypher, params = build_gene_homologs_summary(
            locus_tags=["x"], cyanorak_roles=["cyanorak.role:G.3"])
        assert "Og_has_cyanorak_role" in cypher
        assert params["cyanorak_roles"] == ["cyanorak.role:G.3"]

    def test_cog_categories_filter_forwarded(self):
        cypher, params = build_gene_homologs_summary(
            locus_tags=["x"], cog_categories=["cog.category:J"])
        assert "Og_in_cog_category" in cypher
        assert params["cog_categories"] == ["cog.category:J"]

    def test_combined_filters(self):
        """All three filters appear in WHERE."""
        cypher, params = build_gene_homologs_summary(
            locus_tags=["x"], source="eggnog", taxonomic_level="Bacteria",
            max_specificity_rank=3,
        )
        assert "og.source = $source" in cypher
        assert "og.taxonomic_level = $level" in cypher
        assert "og.specificity_rank <= $max_rank" in cypher

    def test_summary_includes_top_ontology_breakdowns(self):
        cypher, _ = build_gene_homologs_summary(locus_tags=["PMM0845"])
        assert "top_cyanorak_roles" in cypher
        assert "top_cog_categories" in cypher
        assert "Og_has_cyanorak_role" in cypher
        assert "Og_in_cog_category" in cypher


class TestBuildGetHomologsOldRemoved:
    def test_old_build_get_homologs_no_longer_exists(self):
        """Old build_get_homologs function should not exist in queries_lib."""
        import multiomics_explorer.kg.queries_lib as ql
        assert not hasattr(ql, "build_get_homologs")

    def test_old_build_homolog_expression_no_longer_exists(self):
        """Old build_homolog_expression function should not exist in queries_lib."""
        import multiomics_explorer.kg.queries_lib as ql
        assert not hasattr(ql, "build_homolog_expression")

    def test_old_build_get_homologs_groups_no_longer_exists(self):
        """Old build_get_homologs_groups function should not exist in queries_lib."""
        import multiomics_explorer.kg.queries_lib as ql
        assert not hasattr(ql, "build_get_homologs_groups")

    def test_old_build_get_homologs_members_no_longer_exists(self):
        """Old build_get_homologs_members function should not exist in queries_lib."""
        import multiomics_explorer.kg.queries_lib as ql
        assert not hasattr(ql, "build_get_homologs_members")


class TestBuildListGeneCategories:
    def test_cypher_structure(self):
        cypher, params = build_list_gene_categories()
        assert "MATCH (g:Gene)" in cypher
        assert "gene_category" in cypher
        assert "category" in cypher
        assert "gene_count" in cypher
        assert "ORDER BY gene_count DESC" in cypher

    def test_no_params(self):
        _, params = build_list_gene_categories()
        assert params == {}


class TestBuildListBriteTrees:
    def test_returns_tree_and_tree_code_columns(self):
        from multiomics_explorer.kg.queries_lib import build_list_brite_trees
        cypher, params = build_list_brite_trees()
        assert "b.tree AS tree" in cypher
        assert "b.tree_code AS tree_code" in cypher
        assert "count(*) AS term_count" in cypher
        assert "ORDER BY b.tree" in cypher
        assert params == {}


class TestBuildListMetricTypes:
    def test_returns_value_and_count(self):
        from multiomics_explorer.kg.queries_lib import build_list_metric_types
        cypher, params = build_list_metric_types()
        assert "MATCH (dm:DerivedMetric)" in cypher
        assert "dm.metric_type AS value" in cypher
        assert "count(*) AS count" in cypher
        assert "ORDER BY count DESC" in cypher
        assert params == {}


class TestBuildListValueKinds:
    def test_returns_value_and_count(self):
        from multiomics_explorer.kg.queries_lib import build_list_value_kinds
        cypher, params = build_list_value_kinds()
        assert "dm.value_kind AS value" in cypher
        assert "count(*) AS count" in cypher
        assert params == {}


class TestBuildListCompartments:
    def test_sources_from_experiment_not_derived_metric(self):
        """D7: Experiment.compartment is the source-of-truth (wet-lab fraction)."""
        from multiomics_explorer.kg.queries_lib import build_list_compartments
        cypher, params = build_list_compartments()
        assert "MATCH (e:Experiment)" in cypher
        assert "e.compartment AS value" in cypher
        assert "DerivedMetric" not in cypher
        assert params == {}


class TestBuildListOrganisms:
    def test_cypher_structure(self):
        cypher, params = build_list_organisms()
        assert "MATCH (o:OrganismTaxon)" in cypher
        # Precomputed stats — no joins
        assert "OPTIONAL MATCH" not in cypher

    def test_returns_expected_columns(self):
        """Compact mode returns 11 columns from precomputed properties."""
        cypher, _ = build_list_organisms()
        for col in [
            "organism_name", "genus", "species", "strain", "clade",
            "ncbi_taxon_id", "gene_count", "publication_count",
            "experiment_count", "treatment_types", "omics_types",
        ]:
            assert col in cypher

    def test_reads_precomputed_props(self):
        """All stats read from node properties, no joins."""
        cypher, _ = build_list_organisms()
        assert "o.gene_count AS gene_count" in cypher
        assert "o.publication_count AS publication_count" in cypher
        assert "o.experiment_count AS experiment_count" in cypher

    def test_verbose_false(self):
        """Compact mode excludes taxonomy hierarchy columns."""
        cypher, _ = build_list_organisms(verbose=False)
        for col in ["family", "order", "tax_class", "phylum", "kingdom",
                     "superkingdom", "lineage"]:
            assert col not in cypher

    def test_verbose_true(self):
        """Verbose mode adds taxonomy hierarchy columns."""
        cypher, _ = build_list_organisms(verbose=True)
        for col in ["family", "order", "tax_class", "phylum", "kingdom",
                     "superkingdom", "lineage"]:
            assert col in cypher

    def test_default_params(self):
        _, params = build_list_organisms()
        assert params == {"organism_names_lc": None}

    def test_ordered_by_genus_and_name(self):
        cypher, _ = build_list_organisms()
        assert "ORDER BY o.genus, o.preferred_name" in cypher

    def test_returns_organism_type(self):
        cypher, _ = build_list_organisms()
        assert "o.organism_type AS organism_type" in cypher

    def test_returns_reference_fields(self):
        cypher, _ = build_list_organisms()
        assert "o.reference_database AS reference_database" in cypher
        assert "o.reference_proteome AS reference_proteome" in cypher

    def test_filter_clause_present(self):
        """WHERE gates the filter via $organism_names_lc IS NULL OR ..."""
        cypher, _ = build_list_organisms()
        assert "$organism_names_lc IS NULL" in cypher
        assert "toLower(o.preferred_name) IN $organism_names_lc" in cypher

    def test_filter_param_passthrough(self):
        """Lowercased input list is forwarded verbatim as a Cypher param."""
        names = ["prochlorococcus med4", "prochlorococcus mit9301"]
        _, params = build_list_organisms(organism_names_lc=names)
        assert params == {"organism_names_lc": names}

    def test_compact_returns_dm_rollup_fields(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms
        cypher, _ = build_list_organisms()
        assert "coalesce(o.derived_metric_count, 0) AS derived_metric_count" in cypher
        assert "coalesce(o.derived_metric_value_kinds, []) AS derived_metric_value_kinds" in cypher
        assert "coalesce(o.compartments, []) AS compartments" in cypher

    def test_verbose_adds_dm_extras(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms
        cypher, _ = build_list_organisms(verbose=True)
        assert "coalesce(o.derived_metric_gene_count, 0) AS derived_metric_gene_count" in cypher
        assert "coalesce(o.derived_metric_types, []) AS derived_metric_types" in cypher

    def test_compartment_filter_param(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms
        cypher, params = build_list_organisms(compartment="vesicle")
        assert "$compartment IN coalesce(o.compartments, [])" in cypher
        assert params["compartment"] == "vesicle"

    def test_compact_returns_chemistry_rollups(self):
        """Chemistry rollups (reaction_count, catalyzed_metabolite_count) are
        surfaced as compact RETURN columns, coalesced to 0 for organisms
        without chemistry coverage. Catalysis-arm rename (KG-SYNC-001):
        o.metabolite_count → o.catalyzed_metabolite_count."""
        from multiomics_explorer.kg.queries_lib import build_list_organisms
        cypher, _ = build_list_organisms()
        assert "coalesce(o.reaction_count, 0) AS reaction_count" in cypher
        assert ("coalesce(o.catalyzed_metabolite_count, 0) "
                "AS catalyzed_metabolite_count") in cypher


class TestBuildListOrganismsPartnerExperimentCount:
    """list_organisms surfaces OrganismTaxon.partner_experiment_count
    (experiments where the organism is the coculture partner, either role)
    as a compact column right after experiment_count, coalesced to 0."""

    _COL = "coalesce(o.partner_experiment_count, 0) AS partner_experiment_count"

    def test_compact_returns_coalesced_column(self):
        cypher, _ = build_list_organisms()
        assert self._COL in cypher

    def test_verbose_returns_coalesced_column(self):
        cypher, _ = build_list_organisms(verbose=True)
        assert self._COL in cypher

    def test_column_follows_experiment_count(self):
        cypher, _ = build_list_organisms()
        exp_idx = cypher.index("o.experiment_count AS experiment_count")
        partner_idx = cypher.index(self._COL)
        assert partner_idx > exp_idx
        # Immediately after: nothing but separator whitespace in between.
        between = cypher[exp_idx + len("o.experiment_count AS experiment_count"):partner_idx]
        assert between.strip() == ","

    def test_summary_builder_untouched(self):
        cypher, _ = build_list_organisms_summary()
        assert "partner_experiment_count" not in cypher

    def test_capability_builder_untouched(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms_capability
        cypher, _ = build_list_organisms_capability()
        assert "partner_experiment_count" not in cypher


class TestBuildListOrganismsCapability:
    """Small-projection builder used by api/list_organisms in summary mode
    so the top_metabolic_capability rollup doesn't drag the full detail
    builder along."""

    def test_returns_only_three_columns(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms_capability
        cypher, _ = build_list_organisms_capability()
        assert "o.preferred_name AS organism_name" in cypher
        assert "coalesce(o.reaction_count, 0) AS reaction_count" in cypher
        assert ("coalesce(o.catalyzed_metabolite_count, 0) "
                "AS catalyzed_metabolite_count") in cypher
        # substrate_depth migration: top_metabolic_capability[] entries carry
        # transported_metabolite_count (ranking unchanged)
        assert ("coalesce(o.transported_metabolite_count, 0) "
                "AS transported_metabolite_count") in cypher
        # Stays small — no verbose / DM / cluster / reference columns
        for absent in ("lineage", "derived_metric_count", "cluster_count",
                        "reference_database", "treatment_types"):
            assert absent not in cypher

    def test_organism_names_filter_clause(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms_capability
        cypher, params = build_list_organisms_capability(
            organism_names_lc=["prochlorococcus med4"],
        )
        assert "$organism_names_lc IS NULL" in cypher
        assert "toLower(o.preferred_name) IN $organism_names_lc" in cypher
        assert params["organism_names_lc"] == ["prochlorococcus med4"]

    def test_compartment_filter_param(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms_capability
        cypher, params = build_list_organisms_capability(compartment="vesicle")
        assert "$compartment IN coalesce(o.compartments, [])" in cypher
        assert params["compartment"] == "vesicle"

    def test_ordered_by_genus_and_name(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms_capability
        cypher, _ = build_list_organisms_capability()
        assert "ORDER BY o.genus, o.preferred_name" in cypher


class TestBuildListOrganismsSummary:
    def test_returns_count(self):
        cypher, params = build_list_organisms_summary()
        assert "MATCH (o:OrganismTaxon)" in cypher
        assert "total_entries" in cypher
        # No-filter call — organism_names_lc=None is still a param.
        assert params == {"organism_names_lc": None}

    def test_summary_returns_rollup_keys(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms_summary
        cypher, _ = build_list_organisms_summary()
        assert "by_value_kind" in cypher
        assert "by_metric_type" in cypher
        assert "by_compartment" in cypher

    def test_summary_compartment_filter(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms_summary
        cypher, params = build_list_organisms_summary(compartment="vesicle")
        assert "$compartment IN coalesce(o.compartments, [])" in cypher
        assert params["compartment"] == "vesicle"

    def test_summary_total_matching(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms_summary
        cypher, _ = build_list_organisms_summary()
        assert "total_matching" in cypher


class TestOntologyConfig:
    def test_all_keys_present(self):
        assert set(ONTOLOGY_CONFIG.keys()) == {
            "go_bp", "go_mf", "go_cc", "ec", "kegg",
            "cog_category", "cyanorak_role", "tigr_role", "pfam",
            "brite", "tcdb", "cazy",
            "subcellular_localization", "signal_peptide_type",
            "interpro", "ncbifam", "merops",
            "kegg_module",  # 18th ontology (kegg-module-ontology spec)
        }

    def test_required_fields_present(self):
        for key, cfg in ONTOLOGY_CONFIG.items():
            assert "label" in cfg, f"{key} missing 'label'"
            assert "gene_rel" in cfg, f"{key} missing 'gene_rel'"
            assert "hierarchy_rels" in cfg, f"{key} missing 'hierarchy_rels'"
            assert "fulltext_index" in cfg, f"{key} missing 'fulltext_index'"

    def test_no_gene_connects_to_level(self):
        """gene_connects_to_level was removed — graph structure enforces KEGG's ko-leaf rule."""
        for key, cfg in ONTOLOGY_CONFIG.items():
            assert "gene_connects_to_level" not in cfg, (
                f"{key} should not have 'gene_connects_to_level' (removed)"
            )

    def test_pfam_has_parent_fields(self):
        """Pfam config has parent_label and parent_fulltext_index."""
        cfg = ONTOLOGY_CONFIG["pfam"]
        assert cfg["label"] == "Pfam"
        assert cfg["gene_rel"] == "Gene_has_pfam"
        assert cfg["hierarchy_rels"] == ["Pfam_in_pfam_clan"]
        assert cfg["fulltext_index"] == "pfamFullText"
        assert cfg["parent_label"] == "PfamClan"
        assert cfg["parent_fulltext_index"] == "pfamClanFullText"

    def test_only_pfam_has_parent_fields(self):
        """Only pfam has parent_label and parent_fulltext_index."""
        for key, cfg in ONTOLOGY_CONFIG.items():
            if key == "pfam":
                assert "parent_label" in cfg
                assert "parent_fulltext_index" in cfg
            else:
                assert "parent_label" not in cfg, (
                    f"{key} should not have 'parent_label'"
                )
                assert "parent_fulltext_index" not in cfg, (
                    f"{key} should not have 'parent_fulltext_index'"
                )


class TestBuildSearchOntology:
    @pytest.mark.parametrize("ontology,expected_index", [
        ("go_bp", "biologicalProcessFullText"),
        ("go_mf", "molecularFunctionFullText"),
        ("go_cc", "cellularComponentFullText"),
        ("ec", "ecNumberFullText"),
        ("kegg", "keggFullText"),
        ("cog_category", "cogCategoryFullText"),
        ("cyanorak_role", "cyanorakRoleFullText"),
        ("tigr_role", "tigrRoleFullText"),
        ("pfam", "pfamFullText"),
        ("tcdb", "tcdbFamilyFullText"),
        ("cazy", "cazyFamilyFullText"),
    ])
    def test_correct_fulltext_index(self, ontology, expected_index):
        cypher, _ = build_search_ontology(ontology=ontology, search_text="test")
        assert f"'{expected_index}'" in cypher

    def test_returns_id_name_score_columns(self):
        cypher, _ = build_search_ontology(ontology="go_bp", search_text="test")
        for col in ["id", "name", "score"]:
            assert col in cypher

    def test_invalid_ontology_raises_valueerror(self):
        with pytest.raises(ValueError, match="Invalid ontology"):
            build_search_ontology(ontology="invalid", search_text="test")

    def test_search_text_passed_as_parameter(self):
        cypher, params = build_search_ontology(ontology="go_bp", search_text="replication")
        assert params["search_text"] == "replication"
        assert "$search_text" in cypher
        assert "replication" not in cypher

    def test_pfam_union_query(self):
        cypher, _ = build_search_ontology(ontology="pfam", search_text="polymerase")
        assert "CALL {" in cypher
        assert "UNION ALL" in cypher
        assert "'pfamFullText'" in cypher
        assert "'pfamClanFullText'" in cypher

    def test_non_pfam_no_union(self):
        for ontology in ["go_bp", "go_mf", "go_cc", "ec", "kegg",
                         "cog_category", "cyanorak_role", "tigr_role",
                         "tcdb", "cazy"]:
            cypher, _ = build_search_ontology(ontology=ontology, search_text="test")
            assert "UNION ALL" not in cypher

    def test_limit_clause(self):
        cypher, params = build_search_ontology(ontology="go_bp", search_text="test", limit=10)
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10

    def test_limit_none(self):
        cypher, params = build_search_ontology(ontology="go_bp", search_text="test")
        assert "LIMIT" not in cypher
        assert "limit" not in params

    def test_order_by_score_desc(self):
        cypher, _ = build_search_ontology(ontology="go_bp", search_text="test")
        assert "ORDER BY score DESC" in cypher

    def test_offset_emits_skip(self):
        cypher, params = build_search_ontology(
            ontology="go_bp", search_text="test", limit=10, offset=5,
        )
        assert "SKIP $offset" in cypher
        assert params["offset"] == 5
        assert cypher.index("SKIP") < cypher.index("LIMIT")

    def test_offset_zero_no_skip(self):
        cypher, params = build_search_ontology(
            ontology="go_bp", search_text="test", limit=10, offset=0,
        )
        assert "SKIP" not in cypher
        assert "offset" not in params

    def test_returns_level_column(self):
        cypher, _ = build_search_ontology(ontology="go_bp", search_text="test")
        assert "t.level AS level" in cypher

    def test_returns_tree_columns(self):
        cypher, _ = build_search_ontology(ontology="brite", search_text="test")
        assert "t.tree AS tree" in cypher
        assert "t.tree_code AS tree_code" in cypher

    def test_level_filter_adds_where_clause(self):
        cypher, params = build_search_ontology(
            ontology="go_bp", search_text="test", level=2,
        )
        assert "t.level = $level" in cypher
        assert params["level"] == 2

    def test_tree_filter_adds_where_clause(self):
        cypher, params = build_search_ontology(
            ontology="brite", search_text="test", tree="transporters",
        )
        assert "t.tree = $tree" in cypher
        assert params["tree"] == "transporters"

    def test_tree_filter_with_non_brite_raises(self):
        with pytest.raises(ValueError, match="tree filter is only valid"):
            build_search_ontology(
                ontology="go_bp", search_text="test", tree="transporters",
            )

    def test_pfam_union_level_filter_inside_branches(self):
        cypher, params = build_search_ontology(
            ontology="pfam", search_text="test", level=1,
        )
        # Level filter must appear inside each UNION branch
        assert cypher.count("t.level = $level") == 2
        assert params["level"] == 1


class TestBuildSearchOntologySummaryLevelTree:
    def test_level_filter(self):
        cypher, params = build_search_ontology_summary(
            ontology="go_bp", search_text="test", level=2,
        )
        assert "t.level = $level" in cypher
        assert params["level"] == 2

    def test_tree_filter(self):
        cypher, params = build_search_ontology_summary(
            ontology="brite", search_text="test", tree="transporters",
        )
        assert "t.tree = $tree" in cypher
        assert params["tree"] == "transporters"

    def test_tree_non_brite_raises(self):
        with pytest.raises(ValueError, match="tree filter is only valid"):
            build_search_ontology_summary(
                ontology="go_bp", search_text="test", tree="x",
            )


class TestBuildSearchOntologySummary:
    def test_returns_summary_keys(self):
        cypher, _ = build_search_ontology_summary(ontology="go_bp", search_text="test")
        assert "total_entries" in cypher
        assert "total_matching" in cypher
        assert "score_max" in cypher
        assert "score_median" in cypher

    @pytest.mark.parametrize("ontology,expected_index", [
        ("go_bp", "biologicalProcessFullText"),
        ("kegg", "keggFullText"),
        ("pfam", "pfamFullText"),
    ])
    def test_correct_fulltext_index(self, ontology, expected_index):
        cypher, _ = build_search_ontology_summary(ontology=ontology, search_text="test")
        assert f"'{expected_index}'" in cypher

    def test_pfam_union_query(self):
        cypher, _ = build_search_ontology_summary(ontology="pfam", search_text="test")
        assert "UNION ALL" in cypher
        assert "pfam_count" in cypher
        assert "clan_count" in cypher

    def test_label_count_for_total_entries(self):
        cypher, _ = build_search_ontology_summary(ontology="go_bp", search_text="test")
        assert "BiologicalProcess" in cypher
        assert "total_entries" in cypher

    def test_invalid_ontology_raises_valueerror(self):
        with pytest.raises(ValueError, match="Invalid ontology"):
            build_search_ontology_summary(ontology="invalid", search_text="test")

    def test_search_text_passed_as_parameter(self):
        cypher, params = build_search_ontology_summary(ontology="go_bp", search_text="replication")
        assert params["search_text"] == "replication"
        assert "$search_text" in cypher


class TestBuildGenesByOntologyValidate:
    def test_single_label_ontology(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_validate,
        )
        cypher, params = build_genes_by_ontology_validate(
            term_ids=["go:0006260", "go:0006412"],
            ontology="go_bp",
            level=3,
        )
        assert params == {
            "term_ids": ["go:0006260", "go:0006412"],
            "expected_labels": ["BiologicalProcess"],
            "level": 3,
        }
        assert "UNWIND $term_ids AS tid" in cypher
        assert "OPTIONAL MATCH (t {id: tid})" in cypher
        # Guards all 10 label options
        assert "t:BiologicalProcess" in cypher
        assert "t:PfamClan" in cypher
        assert "ANY(L IN $expected_labels WHERE L IN labels(t))" in cypher
        assert "matched_label" in cypher

    def test_pfam_accepts_both_labels(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_validate,
        )
        _, params = build_genes_by_ontology_validate(
            term_ids=["pfam:PF00005", "pfam.clan:CL0023"],
            ontology="pfam",
            level=None,
        )
        assert params["expected_labels"] == ["Pfam", "PfamClan"]
        assert params["level"] is None

    def test_no_level_means_level_filter_skipped(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_validate,
        )
        cypher, params = build_genes_by_ontology_validate(
            term_ids=["go:0006260"],
            ontology="go_bp",
            level=None,
        )
        # Level check is conditional on $level — expression must guard on NULL
        assert "$level IS NOT NULL AND t.level <> $level" in cypher
        assert params["level"] is None

    def test_unknown_ontology_raises(self):
        import pytest
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_validate,
        )
        with pytest.raises(ValueError, match="Invalid ontology"):
            build_genes_by_ontology_validate(
                term_ids=["x"], ontology="nope", level=0,
            )


class TestBuildGenesByOntologyDetail:
    def test_mode1_term_ids_only_walks_down(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, params = build_genes_by_ontology_detail(**_detail_kw(
            ontology="go_bp",
            organism="Prochlorococcus MED4",
            term_ids=["go:0006260"],
            level=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
        ))
        assert params["term_ids"] == ["go:0006260"]
        # 2d.4 C6: organism scope = the page's organisms ($orgs), no size
        # bounds (Query A already sized the buckets).
        assert params["orgs"] == ["Prochlorococcus MED4"]
        assert "org" not in params
        assert "min_gene_set_size" not in params
        assert "max_gene_set_size" not in params
        # Mode 1: walk DOWN from each input term
        assert "UNWIND $term_ids AS input_tid" in cypher
        assert "(t:BiologicalProcess {id: input_tid})" in cypher
        assert "<-[:" in cypher  # walk direction
        assert "(leaf:BiologicalProcess)" in cypher
        # No size filter in the bucket-driven detail query
        assert "$min_gene_set_size" not in cypher
        assert "$max_gene_set_size" not in cypher
        # Row return
        assert "g.locus_tag AS locus_tag" in cypher
        assert "t.id AS term_id" in cypher
        assert "t.level AS level" in cypher
        # Verbose fields omitted by default
        assert "function_description" not in cypher
        assert "level_is_best_effort" not in cypher

    def test_mode2_level_only_walks_up(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, params = build_genes_by_ontology_detail(**_detail_kw(
            ontology="go_bp",
            organism="Prochlorococcus MED4",
            level=1,
            term_ids=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
        ))
        assert params["level"] == 1
        # 2d.4 C6: level-only mode runs as Mode 3 for the page (level + the
        # page's distinct term_ids).
        assert "t.id IN $term_ids" in cypher
        assert params["term_ids"] == [_DETAIL_PLACEHOLDER_TERM]
        # Mode 2: bind gene → leaf, walk leaf → ancestor
        assert "(g:Gene)-[r:Gene_involved_in_biological_process]->(leaf:BiologicalProcess)" in cypher
        assert "(leaf)-[:" in cypher
        assert "]->(t:BiologicalProcess)" in cypher
        assert "WHERE t.level = $level" in cypher

    def test_mode3_level_and_term_ids(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="cyanorak_role",
            organism="Prochlorococcus MED4",
            level=1,
            term_ids=["cyanorak.role:A.1"],
            min_gene_set_size=5,
            max_gene_set_size=500,
        ))
        # Mode 3: same as Mode 2 but with term_ids scope
        assert "WHERE t.level = $level AND t.id IN $term_ids" in cypher

    def test_verbose_adds_columns(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="go_bp",
            organism="Prochlorococcus MED4",
            level=1,
            term_ids=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
            verbose=True,
        ))
        assert "g.function_description AS function_description" in cypher
        assert "t.level_is_best_effort IS NOT NULL AS level_is_best_effort" in cypher

    def test_limit_and_offset(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, params = build_genes_by_ontology_detail(**_detail_kw(
            ontology="go_bp",
            organism="Prochlorococcus MED4",
            level=1,
            term_ids=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
            limit=100,
            offset=50,
        ))
        assert "SKIP $offset" in cypher
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 100
        assert params["offset"] == 50

    def test_order_by_stable(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="go_bp",
            organism="Prochlorococcus MED4",
            level=1,
            term_ids=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
        ))
        # 2d.4: total order across organisms (locus tags are KG-unique).
        assert "ORDER BY organism_name, term_id, locus_tag" in cypher

    def test_no_mode_raises(self):
        """2d.4 C6: the page's buckets ARE the mode input; an empty page is
        a caller error (the api never runs Query D without buckets)."""
        import pytest
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        with pytest.raises(ValueError):
            build_genes_by_ontology_detail(
                ontology="go_bp", level=None, buckets=[],
            )

    def test_flat_ontology_mode2(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="cog_category",
            organism="Prochlorococcus MED4",
            level=0,
            term_ids=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
        ))
        # Flat: t = leaf; no walk between leaf and t (2d.4 C6: (g:Gene)
        # scoped by the page's $orgs, not the single-organism property map)
        assert "(g:Gene)-[r:Gene_in_cog_category]->(t:CogFunctionalCategory)" in cypher
        # No explicit leaf→t walk
        assert "(leaf)-[:" not in cypher

    def test_returns_tree_columns(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="brite", organism="Test Org",
            level=1, min_gene_set_size=5, max_gene_set_size=500,
        ))
        assert "t.tree AS tree" in cypher
        assert "t.tree_code AS tree_code" in cypher

    def test_tree_filter(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, params = build_genes_by_ontology_detail(**_detail_kw(
            ontology="brite", organism="Test Org",
            level=1, min_gene_set_size=5, max_gene_set_size=500,
            tree="transporters",
        ))
        assert "t.tree = $tree" in cypher
        assert params["tree"] == "transporters"

    def test_tree_non_brite_raises(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        with pytest.raises(ValueError, match="tree filter is only valid"):
            build_genes_by_ontology_detail(**_detail_kw(
                ontology="go_bp", organism="Test Org",
                level=2, min_gene_set_size=5, max_gene_set_size=500,
                tree="x",
            ))


class TestBuildGenesByOntologyPerTerm:
    def test_mode2_returns_per_term_aggregate(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_term,
        )
        cypher, params = build_genes_by_ontology_per_term(
            ontology="go_bp",
            organism="Prochlorococcus MED4",
            level=1,
            term_ids=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
        )
        assert params["level"] == 1
        assert params["org"] == "Prochlorococcus MED4"
        # Returns per-term aggregate
        assert "t.id AS term_id" in cypher
        assert "t.name AS term_name" in cypher
        assert "t.level AS level" in cypher
        assert "t.level_is_best_effort IS NOT NULL AS best_effort" in cypher
        assert "size(gene_rows) AS n_genes" in cypher
        assert "apoc.coll.frequencies" in cypher
        assert "AS cat_freqs" in cypher
        # 2d.4 C3: one row per (organism, term) bucket
        assert "ORDER BY organism_name, term_id" in cypher
        # Pagination NOT applied to summary queries
        assert "SKIP" not in cypher
        assert "LIMIT" not in cypher

    def test_mode1_term_ids(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_term,
        )
        cypher, params = build_genes_by_ontology_per_term(
            ontology="go_bp",
            organism="Prochlorococcus MED4",
            level=None,
            term_ids=["go:0006260"],
            min_gene_set_size=5,
            max_gene_set_size=500,
        )
        assert params["term_ids"] == ["go:0006260"]
        assert "UNWIND $term_ids AS input_tid" in cypher

    def test_mode3_level_and_term_ids(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_term,
        )
        cypher, _ = build_genes_by_ontology_per_term(
            ontology="cyanorak_role",
            organism="MED4",
            level=1,
            term_ids=["cyanorak.role:A.1"],
            min_gene_set_size=5,
            max_gene_set_size=500,
        )
        assert "t.level = $level" in cypher
        assert "t.id IN $term_ids" in cypher

    def test_pfam_mode1(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_term,
        )
        cypher, _ = build_genes_by_ontology_per_term(
            ontology="pfam",
            organism="Prochlorococcus MED4",
            level=None,
            term_ids=["pfam:PF00005"],
            min_gene_set_size=5,
            max_gene_set_size=500,
        )
        assert "(tp:Pfam {id: input_tid})" in cypher
        assert "coalesce(tp, tc) AS t" in cypher

    def test_flat_ontology_mode2(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_term,
        )
        cypher, _ = build_genes_by_ontology_per_term(
            ontology="cog_category",
            organism="Prochlorococcus MED4",
            level=0,
            term_ids=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
        )
        # Flat ontology: t = leaf, no walk
        assert "(g:Gene {organism_name: $org})-[r:Gene_in_cog_category]->(t:CogFunctionalCategory)" in cypher
        assert "(leaf)-[:" not in cypher


class TestBuildGenesByOntologyPerGene:
    def test_mode2_per_gene_shape(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_gene,
        )
        cypher, _ = build_genes_by_ontology_per_gene(
            ontology="go_bp",
            organism="Prochlorococcus MED4",
            level=1,
            term_ids=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
        )
        assert "g.locus_tag AS locus_tag" in cypher
        assert "coalesce(g.gene_category, 'Unknown') AS gene_category" in cypher
        assert "size(gene_terms) AS n_terms" in cypher
        assert "gene_levels AS levels_hit" in cypher
        assert "ORDER BY g.locus_tag" in cypher

    def test_mode1_per_gene(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_gene,
        )
        _, params = build_genes_by_ontology_per_gene(
            ontology="go_bp",
            organism="MED4",
            level=None,
            term_ids=["go:0006260"],
            min_gene_set_size=5,
            max_gene_set_size=500,
        )
        assert params["term_ids"] == ["go:0006260"]

    def test_pfam_mode1(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_gene,
        )
        cypher, _ = build_genes_by_ontology_per_gene(
            ontology="pfam",
            organism="Prochlorococcus MED4",
            level=None,
            term_ids=["pfam:PF00005", "pfam.clan:CL0023"],
            min_gene_set_size=5,
            max_gene_set_size=500,
        )
        # Pfam Mode-1 dual-label coalesce path
        assert "(tp:Pfam {id: input_tid})" in cypher
        assert "(tc:PfamClan {id: input_tid})" in cypher
        assert "coalesce(tp, tc) AS t" in cypher
        assert "Pfam_in_pfam_clan*0..1" in cypher

    def test_flat_ontology_mode2(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_gene,
        )
        cypher, _ = build_genes_by_ontology_per_gene(
            ontology="cog_category",
            organism="Prochlorococcus MED4",
            level=0,
            term_ids=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
        )
        # Flat: t = leaf, no walk
        assert "(g:Gene {organism_name: $org})-[r:Gene_in_cog_category]->(t:CogFunctionalCategory)" in cypher
        assert "(leaf)-[:" not in cypher


class TestBuildGeneOntologyTerms:
    def test_single_ontology_returns_expected_columns(self):
        """go_bp returns locus_tag, term_id, term_name in RETURN."""
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
        )
        assert "locus_tag" in cypher
        assert "term_id" in cypher
        assert "term_name" in cypher

    def test_leaf_filter_hierarchical(self):
        """go_bp has hierarchy_rels, so NOT EXISTS clause is present."""
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
        )
        assert "NOT EXISTS" in cypher
        assert "Biological_process_is_a_biological_process" in cypher
        assert "Biological_process_part_of_biological_process" in cypher

    def test_leaf_filter_flat_ontology(self):
        """cog_category is flat (no hierarchy_rels), so NO NOT EXISTS clause."""
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="cog_category", organism_name="Test Org",
        )
        assert "NOT EXISTS" not in cypher
        assert "CogFunctionalCategory" in cypher

    def test_leaf_filter_pfam(self):
        """pfam has cross-label hierarchy (parent_label), so NO NOT EXISTS."""
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="pfam", organism_name="Test Org",
        )
        assert "NOT EXISTS" not in cypher
        assert "Pfam" in cypher

    def test_leaf_filter_kegg(self):
        """kegg now emits NOT EXISTS like other hierarchical ontologies.

        With gene_connects_to_level removed, the leaf filter is emitted
        for KEGG too; it is a graph-structure no-op (genes only connect
        at ko leaves) but kept for consistency with other ontologies.
        """
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="kegg", organism_name="Test Org",
        )
        assert "NOT EXISTS" in cypher
        assert "KeggTerm" in cypher

    def test_verbose_false(self):
        """Compact mode does not include organism_name AS organism_name in RETURN."""
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org", verbose=False,
        )
        assert "AS organism_name" not in cypher

    def test_verbose_true(self):
        """Verbose mode includes organism_name AS organism_name in RETURN."""
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org", verbose=True,
        )
        assert "AS organism_name" in cypher

    def test_limit_clause(self):
        """LIMIT is added when limit is provided."""
        cypher, params = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org", limit=10,
        )
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10

    def test_limit_none(self):
        """No LIMIT when limit is None."""
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org", limit=None,
        )
        assert "LIMIT" not in cypher

    def test_order_by(self):
        """Results are ordered by locus_tag then term id."""
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
        )
        assert "ORDER BY g.locus_tag, t.id" in cypher

    def test_invalid_ontology_raises(self):
        """Invalid ontology raises ValueError."""
        with pytest.raises(ValueError, match="Invalid ontology"):
            build_gene_ontology_terms(locus_tags=["x"], ontology="bad", organism_name="Test Org")

    def test_params_include_locus_tags(self):
        """params dict has locus_tags key."""
        _, params = build_gene_ontology_terms(
            locus_tags=["PMM0001", "PMM0002"], ontology="go_bp", organism_name="Test Org",
        )
        assert params["locus_tags"] == ["PMM0001", "PMM0002"]

    def test_offset_emits_skip(self):
        cypher, params = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org", limit=10, offset=5,
        )
        assert "SKIP $offset" in cypher
        assert params["offset"] == 5
        assert cypher.index("SKIP") < cypher.index("LIMIT")

    def test_offset_zero_no_skip(self):
        cypher, params = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org", limit=10, offset=0,
        )
        assert "SKIP" not in cypher
        assert "offset" not in params


class TestBuildGeneOntologyTermsSummary:
    def test_returns_cypher_and_params(self):
        """Basic call returns cypher and params."""
        cypher, params = build_gene_ontology_terms_summary(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
        )
        assert "gene_count" in cypher
        assert "term_count" in cypher
        assert "by_term" in cypher
        assert "gene_term_counts" in cypher

    def test_params_include_locus_tags(self):
        """params dict has locus_tags key."""
        _, params = build_gene_ontology_terms_summary(
            locus_tags=["PMM0001", "PMM0002"], ontology="go_bp", organism_name="Test Org",
        )
        assert params["locus_tags"] == ["PMM0001", "PMM0002"]

    def test_invalid_ontology_raises(self):
        """Invalid ontology raises ValueError."""
        with pytest.raises(ValueError, match="Invalid ontology"):
            build_gene_ontology_terms_summary(locus_tags=["x"], ontology="bad", organism_name="Test Org")


class TestGeneOntologyTermsLeafFilter:
    def test_bridge_ontology_skips_leaf_filter(self):
        from multiomics_explorer.kg.queries_lib import _gene_ontology_terms_leaf_filter, ONTOLOGY_CONFIG
        result = _gene_ontology_terms_leaf_filter(ONTOLOGY_CONFIG["brite"])
        assert result == "", "Bridge ontologies must skip leaf filter"

    def test_parent_label_ontology_still_skips(self):
        from multiomics_explorer.kg.queries_lib import _gene_ontology_terms_leaf_filter, ONTOLOGY_CONFIG
        result = _gene_ontology_terms_leaf_filter(ONTOLOGY_CONFIG["pfam"])
        assert result == ""

    def test_hierarchical_ontology_emits_filter(self):
        from multiomics_explorer.kg.queries_lib import _gene_ontology_terms_leaf_filter, ONTOLOGY_CONFIG
        result = _gene_ontology_terms_leaf_filter(ONTOLOGY_CONFIG["go_bp"])
        assert "NOT EXISTS" in result


class TestBuildGeneOntologyTermsBrite:
    def test_summary_uses_2hop_match(self):
        cypher, params = build_gene_ontology_terms_summary(
            locus_tags=["PMM0001"], ontology="brite", organism_name="Test Org",
        )
        assert params["locus_tags"] == ["PMM0001"]
        assert params["org"] == "Test Org"
        # Must have 2-hop: Gene → KeggTerm → BriteCategory
        assert ":Gene_has_kegg_ko" in cypher
        assert ":Kegg_term_in_brite_category" in cypher
        assert ":BriteCategory" in cypher
        # Must NOT have direct Gene→BriteCategory (which would be wrong)
        assert "Gene_has_kegg_ko]->(t:BriteCategory)" not in cypher

    def test_detail_uses_2hop_match(self):
        cypher, params = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="brite", organism_name="Test Org",
        )
        assert ":Gene_has_kegg_ko" in cypher
        assert ":Kegg_term_in_brite_category" in cypher
        assert ":BriteCategory" in cypher

    def test_detail_returns_expected_columns(self):
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="brite", organism_name="Test Org",
        )
        for col in ["locus_tag", "term_id", "term_name"]:
            assert col in cypher


class TestBuildGeneOntologyTermsLevelTree:
    """Tests for organism, mode, level, tree parameters."""

    def test_leaf_mode_returns_level_column(self):
        """Leaf mode returns t.level AS level in RETURN."""
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
        )
        assert "t.level AS level" in cypher

    def test_leaf_mode_with_level_filter(self):
        """Leaf mode with level adds t.level = $level."""
        cypher, params = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
            level=2,
        )
        assert "t.level = $level" in cypher
        assert params["level"] == 2

    def test_leaf_mode_returns_tree_columns_brite(self):
        """Leaf mode for BRITE returns tree/tree_code columns."""
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="brite", organism_name="Test Org",
        )
        assert "t.tree AS tree" in cypher
        assert "t.tree_code AS tree_code" in cypher

    def test_tree_filter_adds_clause(self):
        """tree filter adds t.tree = $tree."""
        cypher, params = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="brite", organism_name="Test Org",
            tree="Enzymes",
        )
        assert "t.tree = $tree" in cypher
        assert params["tree"] == "Enzymes"

    def test_tree_with_non_brite_raises(self):
        """tree filter with non-brite ontology raises ValueError."""
        with pytest.raises(ValueError, match="tree filter is only valid"):
            build_gene_ontology_terms(
                locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
                tree="Enzymes",
            )

    def test_organism_scoped_match(self):
        """MATCH uses the $org guard and locus_tag IN $locus_tags (2d.7a:
        `{organism_name: $org}` became `($org IS NULL OR g.organism_name = $org)`)."""
        cypher, params = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
        )
        assert "($org IS NULL OR g.organism_name = $org)" in cypher
        assert "locus_tag IN $locus_tags" in cypher
        assert params["org"] == "Test Org"

    def test_rollup_mode_uses_hierarchy_walk(self):
        """Rollup mode uses *0.., t.level = $level, DISTINCT, no NOT EXISTS."""
        cypher, params = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
            mode="rollup", level=1,
        )
        assert "*0.." in cypher
        assert "t.level = $level" in cypher
        assert "DISTINCT" in cypher
        assert "NOT EXISTS" not in cypher
        assert params["level"] == 1

    def test_rollup_without_level_raises(self):
        """Rollup mode without level raises ValueError."""
        with pytest.raises(ValueError, match="level is required"):
            build_gene_ontology_terms(
                locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
                mode="rollup",
            )

    def test_rollup_brite_bridge(self):
        """Rollup with BRITE uses 2-hop bridge pattern."""
        cypher, params = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="brite", organism_name="Test Org",
            mode="rollup", level=0,
        )
        assert ":Gene_has_kegg_ko" in cypher
        assert "KeggTerm" in cypher
        assert ":Kegg_term_in_brite_category" in cypher
        assert ":Brite_category_is_a_brite_category*0.." in cypher
        assert "t.level = $level" in cypher
        assert params["level"] == 0


class TestBuildGeneOntologyTermsSummaryLevelTree:
    """Tests for organism, mode, level, tree in summary builder."""

    def test_leaf_mode_collects_level_tree(self):
        """Leaf mode collects level/tree/tree_code in term objects."""
        cypher, _ = build_gene_ontology_terms_summary(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
        )
        assert "t.level" in cypher
        assert "t.tree" in cypher

    def test_rollup_mode_walks_hierarchy(self):
        """Rollup mode uses hierarchy walk with *0.. and level filter."""
        cypher, params = build_gene_ontology_terms_summary(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
            mode="rollup", level=1,
        )
        assert "*0.." in cypher
        assert "t.level = $level" in cypher
        assert params["level"] == 1

    def test_rollup_without_level_raises(self):
        """Rollup mode without level raises ValueError."""
        with pytest.raises(ValueError, match="level is required"):
            build_gene_ontology_terms_summary(
                locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
                mode="rollup",
            )


class TestBuildSearchOntologyTcdbCazy:
    """search_ontology emits the right fulltext-index name + label for tcdb/cazy."""

    def test_search_tcdb_uses_fulltext_index(self):
        cypher, _ = build_search_ontology(ontology="tcdb", search_text="sucrose")
        assert "'tcdbFamilyFullText'" in cypher

    def test_search_cazy_uses_fulltext_index(self):
        cypher, _ = build_search_ontology(ontology="cazy", search_text="GH13")
        assert "'cazyFamilyFullText'" in cypher

    def test_tcdb_summary_uses_fulltext_index_and_label(self):
        cypher, _ = build_search_ontology_summary(
            ontology="tcdb", search_text="sucrose",
        )
        assert "'tcdbFamilyFullText'" in cypher
        assert "TcdbFamily" in cypher

    def test_cazy_summary_uses_fulltext_index_and_label(self):
        cypher, _ = build_search_ontology_summary(
            ontology="cazy", search_text="GH13",
        )
        assert "'cazyFamilyFullText'" in cypher
        assert "CazyFamily" in cypher

    def test_tcdb_no_union(self):
        """tcdb is a single-label ontology — no UNION ALL like pfam."""
        cypher, _ = build_search_ontology(ontology="tcdb", search_text="x")
        assert "UNION ALL" not in cypher

    def test_cazy_no_union(self):
        cypher, _ = build_search_ontology(ontology="cazy", search_text="x")
        assert "UNION ALL" not in cypher

    def test_tcdb_tree_filter_raises(self):
        """tree filter is BRITE-only; raises for tcdb."""
        with pytest.raises(ValueError, match="tree filter is only valid"):
            build_search_ontology(
                ontology="tcdb", search_text="x", tree="transporters",
            )

    def test_cazy_tree_filter_raises(self):
        with pytest.raises(ValueError, match="tree filter is only valid"):
            build_search_ontology(
                ontology="cazy", search_text="x", tree="transporters",
            )

    def test_tcdb_summary_tree_filter_raises(self):
        with pytest.raises(ValueError, match="tree filter is only valid"):
            build_search_ontology_summary(
                ontology="tcdb", search_text="x", tree="transporters",
            )

    def test_cazy_summary_tree_filter_raises(self):
        with pytest.raises(ValueError, match="tree filter is only valid"):
            build_search_ontology_summary(
                ontology="cazy", search_text="x", tree="transporters",
            )


class TestBuildGenesByOntologyTcdbCazy:
    """genes_by_ontology builders emit the right label/edge for tcdb/cazy."""

    def test_validate_tcdb_label(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_validate,
        )
        _, params = build_genes_by_ontology_validate(
            term_ids=["tcdb:1.A.1"], ontology="tcdb", level=None,
        )
        assert params["expected_labels"] == ["TcdbFamily"]

    def test_validate_cazy_label(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_validate,
        )
        _, params = build_genes_by_ontology_validate(
            term_ids=["cazy:GH13"], ontology="cazy", level=None,
        )
        assert params["expected_labels"] == ["CazyFamily"]

    def test_detail_tcdb_mode1_walks_down(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="tcdb",
            organism="Prochlorococcus MED4",
            term_ids=["tcdb:1.A.1"],
            level=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
        ))
        # Mode 1: walk DOWN from input term
        assert "(t:TcdbFamily {id: input_tid})" in cypher
        assert "(leaf:TcdbFamily)" in cypher
        # Walks via tcdb hierarchy edge
        assert "Tcdb_family_is_a_tcdb_family" in cypher

    def test_detail_cazy_mode2_walks_up(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="cazy",
            organism="Prochlorococcus MED4",
            level=0,
            term_ids=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
        ))
        # Mode 2: gene → leaf, walk leaf → ancestor (2d.4 C6: (g:Gene)
        # scoped by the page's $orgs)
        assert (
            "(g:Gene)-[r:Gene_has_cazy_family]->(leaf:CazyFamily)"
            in cypher
        )
        assert "(leaf)-[:" in cypher
        assert "]->(t:CazyFamily)" in cypher
        assert "WHERE t.level = $level" in cypher

    def test_detail_tcdb_tree_filter_raises(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        with pytest.raises(ValueError, match="tree filter is only valid"):
            build_genes_by_ontology_detail(**_detail_kw(
                ontology="tcdb", organism="Test Org",
                level=1, min_gene_set_size=5, max_gene_set_size=500,
                tree="transporters",
            ))

    def test_detail_cazy_tree_filter_raises(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        with pytest.raises(ValueError, match="tree filter is only valid"):
            build_genes_by_ontology_detail(**_detail_kw(
                ontology="cazy", organism="Test Org",
                level=0, min_gene_set_size=5, max_gene_set_size=500,
                tree="transporters",
            ))

    def test_per_term_tcdb(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_term,
        )
        cypher, _ = build_genes_by_ontology_per_term(
            ontology="tcdb",
            organism="Prochlorococcus MED4",
            level=2,
            term_ids=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
        )
        assert "TcdbFamily" in cypher
        assert ":Gene_has_tcdb_family" in cypher
        assert "Tcdb_family_is_a_tcdb_family" in cypher

    def test_per_term_cazy(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_term,
        )
        cypher, _ = build_genes_by_ontology_per_term(
            ontology="cazy",
            organism="Prochlorococcus MED4",
            level=0,
            term_ids=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
        )
        assert "CazyFamily" in cypher
        assert ":Gene_has_cazy_family" in cypher
        assert "Cazy_family_is_a_cazy_family" in cypher

    def test_per_gene_tcdb(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_gene,
        )
        cypher, _ = build_genes_by_ontology_per_gene(
            ontology="tcdb",
            organism="Prochlorococcus MED4",
            level=1,
            term_ids=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
        )
        assert (
            "(g:Gene {organism_name: $org})-[r:Gene_has_tcdb_family]->(leaf:TcdbFamily)"
            in cypher
        )

    def test_per_gene_cazy(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_gene,
        )
        cypher, _ = build_genes_by_ontology_per_gene(
            ontology="cazy",
            organism="Prochlorococcus MED4",
            level=0,
            term_ids=None,
            min_gene_set_size=5,
            max_gene_set_size=500,
        )
        assert (
            "(g:Gene {organism_name: $org})-[r:Gene_has_cazy_family]->(leaf:CazyFamily)"
            in cypher
        )


class TestBuildGeneOntologyTermsTcdbCazy:
    """gene_ontology_terms (reverse lookup) for tcdb/cazy."""

    def test_tcdb_leaf_mode_uses_label_and_edge(self):
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="tcdb", organism_name="Test Org",
        )
        assert ":Gene_has_tcdb_family" in cypher
        assert "TcdbFamily" in cypher

    def test_cazy_leaf_mode_uses_label_and_edge(self):
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="cazy", organism_name="Test Org",
        )
        assert ":Gene_has_cazy_family" in cypher
        assert "CazyFamily" in cypher

    def test_tcdb_leaf_filter_emits_not_exists(self):
        """tcdb is a single-label hierarchical ontology → leaf filter active."""
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="tcdb", organism_name="Test Org",
        )
        assert "NOT EXISTS" in cypher
        assert "Tcdb_family_is_a_tcdb_family" in cypher

    def test_cazy_leaf_filter_emits_not_exists(self):
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="cazy", organism_name="Test Org",
        )
        assert "NOT EXISTS" in cypher
        assert "Cazy_family_is_a_cazy_family" in cypher

    def test_tcdb_rollup_mode(self):
        cypher, params = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="tcdb", organism_name="Test Org",
            mode="rollup", level=0,
        )
        assert "Tcdb_family_is_a_tcdb_family*0.." in cypher
        assert "t.level = $level" in cypher
        assert params["level"] == 0

    def test_cazy_rollup_mode(self):
        cypher, params = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="cazy", organism_name="Test Org",
            mode="rollup", level=0,
        )
        assert "Cazy_family_is_a_cazy_family*0.." in cypher
        assert "t.level = $level" in cypher
        assert params["level"] == 0

    def test_tcdb_tree_filter_raises(self):
        with pytest.raises(ValueError, match="tree filter is only valid"):
            build_gene_ontology_terms(
                locus_tags=["PMM0001"], ontology="tcdb", organism_name="Test Org",
                tree="transporters",
            )

    def test_cazy_tree_filter_raises(self):
        with pytest.raises(ValueError, match="tree filter is only valid"):
            build_gene_ontology_terms(
                locus_tags=["PMM0001"], ontology="cazy", organism_name="Test Org",
                tree="Enzymes",
            )

    def test_tcdb_summary_uses_label_and_edge(self):
        cypher, _ = build_gene_ontology_terms_summary(
            locus_tags=["PMM0001"], ontology="tcdb", organism_name="Test Org",
        )
        assert ":Gene_has_tcdb_family" in cypher
        assert "TcdbFamily" in cypher

    def test_cazy_summary_uses_label_and_edge(self):
        cypher, _ = build_gene_ontology_terms_summary(
            locus_tags=["PMM0001"], ontology="cazy", organism_name="Test Org",
        )
        assert ":Gene_has_cazy_family" in cypher
        assert "CazyFamily" in cypher


class TestBuildGeneExistenceCheck:
    def test_returns_cypher(self):
        """Cypher uses OPTIONAL MATCH pattern."""
        cypher, _ = build_gene_existence_check(locus_tags=["PMM0001"])
        assert "OPTIONAL MATCH" in cypher
        assert "lt" in cypher
        assert "found" in cypher

    def test_params_include_locus_tags(self):
        """params dict includes locus_tags."""
        _, params = build_gene_existence_check(locus_tags=["PMM0001", "PMM0002"])
        assert params == {"locus_tags": ["PMM0001", "PMM0002"]}


class TestBuildLocusTagCaseMatches:
    def test_returns_cypher(self):
        cypher, _ = build_locus_tag_case_matches(not_found=["pmm0001"])
        assert "toUpper(g.locus_tag) IN $upper" in cypher
        assert "locus_tag" in cypher

    def test_params_upper_cased(self):
        _, params = build_locus_tag_case_matches(not_found=["pmm0001", "Sync_0002"])
        assert params == {"upper": ["PMM0001", "SYNC_0002"]}


# ---------------------------------------------------------------------------
# gene_aa_sequence
# ---------------------------------------------------------------------------
class TestBuildGeneAaSequence:
    def test_offset_without_limit_skips(self):
        """limit=None (the package default) must still honour offset."""
        cypher, params = build_gene_aa_sequence(locus_tags=["a"], offset=10)
        assert "SKIP $offset" in cypher and "LIMIT" not in cypher
        assert params["offset"] == 10

    def test_returns_expected_columns(self):
        """Detail RETURN exposes the export columns."""
        cypher, _ = build_gene_aa_sequence(locus_tags=["ACZ81_08860"])
        for col in [
            "locus_tag",
            "organism_name",
            "gene_name",
            "product",
            "protein_id",
            "sequence_length",
            "sequence",
        ]:
            assert col in cypher

    def test_sequence_not_null_filter(self):
        """Only genes with a non-null sequence are returned."""
        cypher, _ = build_gene_aa_sequence(locus_tags=["ACZ81_08860"])
        assert "g.sequence IS NOT NULL" in cypher

    def test_matches_locus_tags_in_list(self):
        """WHERE filters on the locus_tags param."""
        cypher, params = build_gene_aa_sequence(locus_tags=["ACZ81_08860", "PMM0001"])
        assert "g.locus_tag IN $locus_tags" in cypher
        assert params["locus_tags"] == ["ACZ81_08860", "PMM0001"]

    def test_sequence_length_uses_size(self):
        """sequence_length derived from size(g.sequence)."""
        cypher, _ = build_gene_aa_sequence(locus_tags=["ACZ81_08860"])
        assert "size(g.sequence)" in cypher

    def test_order_by(self):
        """Deterministic sort by organism_name then locus_tag."""
        cypher, _ = build_gene_aa_sequence(locus_tags=["ACZ81_08860"])
        assert "ORDER BY g.organism_name, g.locus_tag" in cypher

    def test_limit_clause(self):
        """LIMIT $limit appended when limit set."""
        cypher, params = build_gene_aa_sequence(locus_tags=["ACZ81_08860"], limit=25)
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 25

    def test_offset_emits_skip_before_limit(self):
        """offset > 0 emits SKIP $offset before LIMIT — push the cut into Cypher."""
        cypher, params = build_gene_aa_sequence(
            locus_tags=["ACZ81_08860"], limit=25, offset=10,
        )
        assert "SKIP $offset" in cypher
        assert params["offset"] == 10
        assert cypher.index("SKIP") < cypher.index("LIMIT")

    def test_offset_zero_no_skip(self):
        """offset == 0 emits no SKIP clause."""
        cypher, params = build_gene_aa_sequence(
            locus_tags=["ACZ81_08860"], limit=25, offset=0,
        )
        assert "SKIP" not in cypher
        assert "offset" not in params


class TestBuildGeneAaSequenceSummary:
    def test_single_row_aggregate_columns(self):
        """Summary RETURN exposes the aggregate keys (single summary row)."""
        cypher, _ = build_gene_aa_sequence_summary(locus_tags=["ACZ81_08860"])
        for col in [
            "total_matching",
            "matched_tags",
            "by_organism",
            "len_min",
            "len_max",
            "len_mean",
            "len_pcts",
        ]:
            assert col in cypher

    def test_sequence_not_null_filter(self):
        """Summary also gates on non-null sequence."""
        cypher, _ = build_gene_aa_sequence_summary(locus_tags=["ACZ81_08860"])
        assert "g.sequence IS NOT NULL" in cypher

    def test_uses_apoc_aggregates(self):
        """Percentiles + organism frequencies computed in Cypher via apoc."""
        cypher, _ = build_gene_aa_sequence_summary(locus_tags=["ACZ81_08860"])
        assert "apoc.agg.percentiles(" in cypher
        assert "apoc.coll.frequencies(" in cypher

    def test_order_by_before_collect(self):
        """ORDER BY precedes collect() so matched_tags is deterministic."""
        cypher, _ = build_gene_aa_sequence_summary(locus_tags=["ACZ81_08860"])
        assert "ORDER BY" in cypher
        assert "collect(" in cypher
        assert cypher.index("ORDER BY") < cypher.index("collect(")

    def test_params_include_locus_tags(self):
        _, params = build_gene_aa_sequence_summary(
            locus_tags=["ACZ81_08860", "PMM0001"],
        )
        assert params["locus_tags"] == ["ACZ81_08860", "PMM0001"]


# ---------------------------------------------------------------------------
# gene_neighbors
# ---------------------------------------------------------------------------
class TestBuildGeneNeighbors:
    def test_returns_expected_columns(self):
        """Detail RETURN exposes the flat-long neighbor columns."""
        cypher, _ = build_gene_neighbors(locus_tags=["ACZ81_08860"], window=5)
        for col in [
            "anchor_locus_tag",
            "neighbor_locus_tag",
            "rank_offset",
            "bp_gap",
            "strand",
            "same_strand",
            "product",
            "gene_name",
            "gene_category",
        ]:
            assert col in cypher

    def test_two_correlated_subqueries_with_inner_collect(self):
        """Two CALL {} subqueries each with collect() INSIDE (boundary-safe)."""
        cypher, _ = build_gene_neighbors(locus_tags=["ACZ81_08860"], window=5)
        assert cypher.count("CALL {") == 2
        # collect() inside each subquery → empty list (not dropped anchor) at contig edges.
        assert "collect(u)" in cypher
        assert "collect(d)" in cypher

    def test_upstream_downstream_ordered_limit_window(self):
        """Upstream ORDER BY start DESC, downstream ASC, each LIMIT $window."""
        cypher, params = build_gene_neighbors(locus_tags=["ACZ81_08860"], window=3)
        assert "ORDER BY u.start DESC LIMIT $window" in cypher
        assert "ORDER BY d.start ASC LIMIT $window" in cypher
        assert params["window"] == 3

    def test_rank_offset_signed(self):
        """rank_offset is signed: negative upstream, positive downstream."""
        cypher, _ = build_gene_neighbors(locus_tags=["ACZ81_08860"], window=5)
        # upstream offsets negative, downstream positive
        assert "-(i+1)" in cypher
        assert "(i+1)" in cypher

    def test_bp_gap_case_expression(self):
        """bp_gap computed via CASE on overlap/up/downstream intervals."""
        cypher, _ = build_gene_neighbors(locus_tags=["ACZ81_08860"], window=5)
        assert "CASE" in cypher
        assert "bp_gap" in cypher

    def test_same_strand_expression(self):
        """same_strand = (nb.strand = a.strand)."""
        cypher, _ = build_gene_neighbors(locus_tags=["ACZ81_08860"], window=5)
        assert "(nb.strand = a.strand)" in cypher

    def test_window_filter_anchor_has_coords(self):
        """Anchors gated on non-null contig + start before windowing."""
        cypher, _ = build_gene_neighbors(locus_tags=["ACZ81_08860"], window=5)
        assert "a.contig IS NOT NULL" in cypher
        assert "a.start IS NOT NULL" in cypher

    def test_order_by(self):
        """Deterministic sort by anchor then signed rank_offset."""
        cypher, _ = build_gene_neighbors(locus_tags=["ACZ81_08860"], window=5)
        assert "ORDER BY anchor_locus_tag, rank_offset" in cypher

    def test_no_max_bp_distance_clause_when_none(self):
        """max_bp_distance=None → no bp_gap WHERE filter, no param."""
        cypher, params = build_gene_neighbors(
            locus_tags=["ACZ81_08860"], window=5, max_bp_distance=None,
        )
        assert "bp_gap <= $max_bp_distance" not in cypher
        assert "max_bp_distance" not in params

    def test_max_bp_distance_appends_where(self):
        """max_bp_distance set → bp_gap <= $max_bp_distance filter + param."""
        cypher, params = build_gene_neighbors(
            locus_tags=["ACZ81_08860"], window=5, max_bp_distance=400,
        )
        assert "bp_gap <= $max_bp_distance" in cypher
        assert params["max_bp_distance"] == 400

    def test_params_include_locus_tags(self):
        _, params = build_gene_neighbors(
            locus_tags=["ACZ81_08860", "ACZ81_00010"], window=2,
        )
        assert params["locus_tags"] == ["ACZ81_08860", "ACZ81_00010"]


class TestBuildGeneNeighborsSummary:
    def test_returns_expected_columns(self):
        """Anchor-metadata RETURN exposes identity + has_coords."""
        cypher, _ = build_gene_neighbors_summary(locus_tags=["ACZ81_08860"])
        for col in [
            "anchor_locus_tag",
            "organism_name",
            "contig",
            "start",
            "end",
            "strand",
            "product",
            "has_coords",
        ]:
            assert col in cypher

    def test_uses_match_not_optional_match(self):
        """MATCH (not OPTIONAL MATCH) → only existing anchors return rows."""
        cypher, _ = build_gene_neighbors_summary(locus_tags=["ACZ81_08860"])
        assert "MATCH" in cypher
        assert "OPTIONAL MATCH" not in cypher

    def test_has_coords_expression(self):
        """has_coords derived from non-null contig + start."""
        cypher, _ = build_gene_neighbors_summary(locus_tags=["ACZ81_08860"])
        assert "a.contig IS NOT NULL" in cypher
        assert "a.start IS NOT NULL" in cypher
        assert "has_coords" in cypher

    def test_order_by(self):
        cypher, _ = build_gene_neighbors_summary(locus_tags=["ACZ81_08860"])
        assert "ORDER BY anchor_locus_tag" in cypher

    def test_params_include_locus_tags(self):
        _, params = build_gene_neighbors_summary(
            locus_tags=["ACZ81_08860", "SYNW1755"],
        )
        assert params["locus_tags"] == ["ACZ81_08860", "SYNW1755"]


# ---------------------------------------------------------------------------
# list_publications
# ---------------------------------------------------------------------------
class TestBuildListPublications:
    def test_no_filters(self):
        """No filters produces MATCH with no WHERE, no fulltext CALL."""
        cypher, params = build_list_publications()
        assert "MATCH (p:Publication)" in cypher
        assert "WHERE" not in cypher
        assert "fulltext" not in cypher
        assert params == {}

    def test_organism_filter(self):
        """Organism filter uses ANY on p.organisms with toLower CONTAINS."""
        cypher, params = build_list_publications(organism_names=["MED4"])
        assert "ANY(o IN p.organisms WHERE o IN $organism_names)" in cypher
        assert params["organism_names"] == ["MED4"]

    def test_treatment_type_filter(self):
        """Treatment type filter uses ANY on p.treatment_types with a lowercased
        IN — same fragment as _list_experiments_where's treatment_type."""
        cypher, params = build_list_publications(treatment_type=["coculture"])
        assert "ANY(t IN p.treatment_types WHERE toLower(t) IN $treatment_types)" in cypher
        assert params["treatment_types"] == ["coculture"]

    def test_treatment_type_filter_lowercases_multiple_values(self):
        """Multiple treatment_type values are lowercased into one list param."""
        cypher, params = build_list_publications(treatment_type=["Coculture", "Nitrogen"])
        assert "ANY(t IN p.treatment_types WHERE toLower(t) IN $treatment_types)" in cypher
        assert params["treatment_types"] == ["coculture", "nitrogen"]

    def test_background_factors_filter(self):
        """background_factors filter uses ANY on p.background_factors with a
        lowercased IN — same fragment as _list_experiments_where's
        background_factors."""
        cypher, params = build_list_publications(background_factors=["axenic"])
        assert (
            "ANY(bf IN coalesce(p.background_factors, [])"
            " WHERE toLower(bf) IN $background_factors)"
        ) in cypher
        assert params["background_factors"] == ["axenic"]

    def test_growth_phases_filter(self):
        """growth_phases filter uses ANY on p.growth_phases with a lowercased
        IN — same fragment as _list_experiments_where's growth_phases."""
        cypher, params = build_list_publications(growth_phases=["exponential"])
        assert (
            "ANY(gp IN coalesce(p.growth_phases, [])"
            " WHERE toLower(gp) IN $growth_phases)"
        ) in cypher
        assert params["growth_phases"] == ["exponential"]

    def test_search_text(self):
        """search_text uses fulltext CALL and orders by score DESC."""
        cypher, params = build_list_publications(search_text="nitrogen")
        assert "publicationFullText" in cypher
        assert "YIELD node AS p, score" in cypher
        assert "score DESC" in cypher
        assert "score" in cypher  # in RETURN
        assert params["search_text"] == "nitrogen"

    def test_search_text_none(self):
        """No fulltext CALL when search_text is None."""
        cypher, _ = build_list_publications(search_text=None)
        assert "fulltext" not in cypher
        assert "score" not in cypher

    def test_author_filter(self):
        """Author filter uses ANY on p.authors with toLower CONTAINS."""
        cypher, params = build_list_publications(author="Sher")
        assert "ANY(a IN p.authors WHERE toLower(a) CONTAINS toLower($author))" in cypher
        assert params["author"] == "Sher"

    def test_combined_filters(self):
        """All filters produce AND-joined WHERE."""
        cypher, params = build_list_publications(
            organism_names=["MED4"], treatment_type=["coculture"], author="Sher",
        )
        assert "WHERE" in cypher
        assert " AND " in cypher
        assert params["organism_names"] == ["MED4"]
        assert params["treatment_types"] == ["coculture"]
        assert params["author"] == "Sher"

    def test_returns_expected_columns(self):
        """RETURN clause has all expected compact columns."""
        cypher, _ = build_list_publications()
        for col in [
            "doi", "title", "authors", "year", "journal",
            "study_type", "organisms", "experiment_count",
            "treatment_types", "omics_types",
        ]:
            assert col in cypher

    def test_order_by(self):
        """Without search_text, orders by year DESC then title."""
        cypher, _ = build_list_publications()
        assert "ORDER BY p.publication_year DESC, p.title" in cypher

    def test_verbose_false(self):
        """Compact mode does not include abstract or description."""
        cypher, _ = build_list_publications(verbose=False)
        assert "abstract" not in cypher
        assert "description" not in cypher

    def test_verbose_true(self):
        """Verbose mode includes abstract and description in RETURN."""
        cypher, _ = build_list_publications(verbose=True)
        assert "p.abstract AS abstract" in cypher
        assert "p.description AS description" in cypher

    def test_limit_clause(self):
        """LIMIT is added when limit is provided."""
        cypher, params = build_list_publications(limit=10)
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10

    def test_limit_none(self):
        """No LIMIT when limit is None."""
        cypher, _ = build_list_publications(limit=None)
        assert "LIMIT" not in cypher

    def test_compact_returns_dm_rollup_fields(self):
        """Compact mode includes derived_metric_count, derived_metric_value_kinds,
        and compartments columns."""
        cypher, _ = build_list_publications()
        assert "coalesce(p.derived_metric_count, 0) AS derived_metric_count" in cypher
        assert "coalesce(p.derived_metric_value_kinds, []) AS derived_metric_value_kinds" in cypher
        assert "coalesce(p.compartments, []) AS compartments" in cypher

    def test_verbose_adds_dm_extras(self):
        """Verbose mode adds derived_metric_gene_count and derived_metric_types."""
        cypher, _ = build_list_publications(verbose=True)
        assert "coalesce(p.derived_metric_gene_count, 0) AS derived_metric_gene_count" in cypher
        assert "coalesce(p.derived_metric_types, []) AS derived_metric_types" in cypher

    def test_compartment_filter_in_where(self):
        """compartment param adds '$compartment IN coalesce(p.compartments, [])' to WHERE."""
        cypher, params = build_list_publications(compartment="vesicle")
        assert "$compartment IN coalesce(p.compartments, [])" in cypher
        assert params["compartment"] == "vesicle"

    def test_compact_dm_fields_in_search_branch(self):
        """DM rollup fields also present in the search_text (fulltext) branch."""
        cypher, _ = build_list_publications(search_text="nitrogen")
        assert "coalesce(p.derived_metric_count, 0) AS derived_metric_count" in cypher
        assert "coalesce(p.compartments, []) AS compartments" in cypher


class TestBuildListPublicationsSummary:
    def test_no_filters(self):
        """Returns total_entries and total_matching."""
        cypher, params = build_list_publications_summary()
        assert "total_entries" in cypher
        assert "total_matching" in cypher
        assert params == {}

    def test_with_filters(self):
        """Filters are applied to the matching count."""
        cypher, params = build_list_publications_summary(organism_names=["MED4"])
        assert "IN $organism_names" in cypher
        assert params["organism_names"] == ["MED4"]

    def test_search_text_uses_fulltext(self):
        """search_text uses fulltext CALL in summary query."""
        cypher, params = build_list_publications_summary(search_text="nitrogen")
        assert "publicationFullText" in cypher
        assert params["search_text"] == "nitrogen"

    def test_shares_where_clause(self):
        """Same filter logic as data builder — author filter works."""
        cypher, params = build_list_publications_summary(author="Chisholm")
        assert "ANY(a IN p.authors WHERE toLower(a) CONTAINS toLower($author))" in cypher
        assert params["author"] == "Chisholm"

    def test_uses_optional_match_for_filtered_count(self):
        """The filtered count uses OPTIONAL MATCH so an empty intersection
        still emits one row with total_matching=0 (otherwise the caller
        IndexErrors on summary[0])."""
        cypher, _ = build_list_publications_summary(organism_names=["MED4"])
        assert "OPTIONAL MATCH (p:Publication)" in cypher

    def test_summary_returns_dm_rollup_envelope_keys(self):
        """Summary RETURN includes by_value_kind, by_metric_type, by_compartment."""
        cypher, _ = build_list_publications_summary()
        assert "by_value_kind" in cypher
        assert "by_metric_type" in cypher
        assert "by_compartment" in cypher

    def test_summary_returns_by_cluster_type(self):
        """Summary RETURN includes by_cluster_type (migrated from in-memory)."""
        cypher, _ = build_list_publications_summary()
        assert "by_cluster_type" in cypher

    def test_summary_compartment_filter(self):
        """compartment param wired through to summary WHERE clause."""
        cypher, params = build_list_publications_summary(compartment="vesicle")
        assert "$compartment IN coalesce(p.compartments, [])" in cypher
        assert params["compartment"] == "vesicle"

    def test_summary_uses_apoc_frequencies(self):
        """apoc.coll.frequencies used for DM envelope keys."""
        cypher, _ = build_list_publications_summary()
        assert "apoc.coll.frequencies" in cypher
        assert "apoc.coll.flatten" in cypher


class TestBuildListPublicationsPublicationDoisFilter:
    """Coverage for the publication_dois filter shared across detail + summary
    builders. Mirrors the experiment_ids pattern on list_experiments."""

    def test_filter_in_cypher(self):
        cypher, params = build_list_publications(
            publication_dois=["10.1038/ismej.2016.70", "10.1101/foo"],
        )
        assert "toLower(p.doi) IN $publication_dois" in cypher
        assert params["publication_dois"] == [
            "10.1038/ismej.2016.70", "10.1101/foo",
        ]

    def test_case_insensitive(self):
        """Input DOIs are lowercased to match the toLower() comparison."""
        _, params = build_list_publications(
            publication_dois=["10.1038/ISMEJ.2016.70"],
        )
        assert params["publication_dois"] == ["10.1038/ismej.2016.70"]

    def test_combines_with_organism(self):
        cypher, params = build_list_publications(
            organism_names=["MED4"], publication_dois=["10.1038/ismej.2016.70"],
        )
        assert "toLower(p.doi) IN $publication_dois" in cypher
        assert "$organism" in cypher
        assert params["publication_dois"] == ["10.1038/ismej.2016.70"]

    def test_none_omits_clause(self):
        cypher, params = build_list_publications()
        assert "publication_dois" not in params
        assert "$publication_dois" not in cypher

    def test_empty_list_omits_clause(self):
        # `if publication_dois:` is false for empty lists — no clause.
        cypher, params = build_list_publications(publication_dois=[])
        assert "publication_dois" not in params
        assert "$publication_dois" not in cypher

    def test_summary_filter_in_cypher(self):
        cypher, params = build_list_publications_summary(
            publication_dois=["10.1038/ismej.2016.70"],
        )
        assert "toLower(p.doi) IN $publication_dois" in cypher
        assert params["publication_dois"] == ["10.1038/ismej.2016.70"]


class TestBuildListExperiments:
    def test_no_filters(self):
        """No filters produces MATCH with no WHERE, no fulltext CALL."""
        cypher, params = build_list_experiments()
        assert "MATCH (p:Publication)-[:Has_experiment]->(e:Experiment)" in cypher
        assert "WHERE" not in cypher
        assert "fulltext" not in cypher
        assert params == {}

    def test_returns_authors_column(self):
        """RETURN columns include authors sourced from Publication.authors (null-safe)."""
        cypher, _ = build_list_experiments()
        assert "coalesce(p.authors, []) AS authors" in cypher

    def test_organism_filter(self):
        """Organism filter matches profiled organism only (no OR against coculture_partner)."""
        cypher, params = build_list_experiments(organism_names=["MED4"])
        assert "IN $organism_names" in cypher
        assert "e.organism_name IN $organism_names" in cypher
        # No OR against coculture_partner — that footgun is gone.
        assert "toLower(e.coculture_partner) CONTAINS word" not in cypher
        assert params["organism_names"] == ["MED4"]

    def test_organism_and_coculture_partner_compose_with_and(self):
        """organism= and coculture_partner= compose with AND, not OR."""
        cypher, params = build_list_experiments(
            organism_names=["MED4"], coculture_partner="Alteromonas",
        )
        assert "e.organism_name IN $organism_names" in cypher
        assert (
            "ANY(cp IN e.coculture_partner"
            " WHERE toLower(cp) CONTAINS toLower($partner))"
        ) in cypher
        # Two clauses joined by AND, not OR.
        assert " AND " in cypher
        # No OR anywhere — the organism predicate must not be re-OR'd, and the
        # partner predicate composes via outer AND. See spec F2.
        assert " OR " not in cypher
        assert params["organism_names"] == ["MED4"]
        assert params["partner"] == "Alteromonas"

    def test_treatment_type_filter(self):
        """Treatment type filter uses ANY() for array property."""
        cypher, params = build_list_experiments(treatment_type=["coculture", "nitrogen_stress"])
        assert "ANY(t IN e.treatment_type WHERE toLower(t) IN $treatment_types)" in cypher
        assert params["treatment_types"] == ["coculture", "nitrogen_stress"]

    def test_treatment_type_case_insensitive(self):
        """Treatment type list values are lowercased."""
        _, params = build_list_experiments(treatment_type=["COCULTURE"])
        assert params["treatment_types"] == ["coculture"]

    def test_omics_type_filter(self):
        """Omics type filter uses toUpper IN with list param."""
        cypher, params = build_list_experiments(omics_type=["rnaseq", "proteomics"])
        assert "toUpper(e.omics_type) IN $omics_types" in cypher
        assert params["omics_types"] == ["RNASEQ", "PROTEOMICS"]

    def test_publication_doi_filter(self):
        """Publication DOI filter uses toLower IN with list param."""
        cypher, params = build_list_experiments(publication_doi=["10.1038/ismej.2016.70"])
        assert "toLower(p.doi) IN $dois" in cypher
        assert params["dois"] == ["10.1038/ismej.2016.70"]

    def test_coculture_partner_filter(self):
        """Coculture partner filter uses toLower CONTAINS."""
        cypher, params = build_list_experiments(coculture_partner="Alteromonas")
        assert (
            "ANY(cp IN e.coculture_partner"
            " WHERE toLower(cp) CONTAINS toLower($partner))"
        ) in cypher
        assert params["partner"] == "Alteromonas"

    def test_search_text_fulltext(self):
        """search_text uses experimentFullText index and orders by score DESC."""
        cypher, params = build_list_experiments(search_text="continuous light")
        assert "experimentFullText" in cypher
        assert "YIELD node AS e, score" in cypher
        assert "score DESC" in cypher
        assert "score" in cypher
        assert params["search_text"] == "continuous light"

    def test_search_text_none(self):
        """No fulltext CALL when search_text is None."""
        cypher, _ = build_list_experiments(search_text=None)
        assert "fulltext" not in cypher
        assert "score" not in cypher

    def test_time_course_only(self):
        """time_course_only adds WHERE is_time_course = 'time_course'."""
        cypher, _ = build_list_experiments(time_course_only=True)
        assert "e.is_time_course = 'time_course'" in cypher

    def test_combined_filters(self):
        """Multiple filters produce AND-joined WHERE."""
        cypher, params = build_list_experiments(
            organism_names=["MED4"], treatment_type=["coculture"], omics_type=["RNASEQ"],
        )
        assert "WHERE" in cypher
        assert " AND " in cypher
        assert params["organism_names"] == ["MED4"]
        assert params["treatment_types"] == ["coculture"]
        assert params["omics_types"] == ["RNASEQ"]

    def test_returns_expected_columns(self):
        """RETURN clause has all expected compact columns."""
        cypher, _ = build_list_experiments()
        for col in [
            "experiment_id", "experiment_name", "publication_doi",
            "organism_name", "treatment_type", "coculture_partner",
            "omics_type", "is_time_course",
            "table_scope", "table_scope_detail",
            "gene_count", "significant_up_count",
            "significant_down_count",
            "time_point_count", "time_point_labels", "time_point_orders",
            "time_point_hours", "time_point_totals",
            "time_point_significant_up", "time_point_significant_down",
        ]:
            assert col in cypher

    def test_verbose_false(self):
        """Compact mode does not include verbose columns."""
        cypher, _ = build_list_experiments(verbose=False)
        assert "publication_title" not in cypher
        assert "e.treatment AS treatment" not in cypher
        assert "light_condition" not in cypher

    def test_verbose_true(self):
        """Verbose mode includes publication_title, treatment, etc."""
        cypher, _ = build_list_experiments(verbose=True)
        assert "p.title AS publication_title" in cypher
        assert "e.treatment AS treatment" in cypher
        assert "e.control AS control" in cypher
        assert "e.light_condition AS light_condition" in cypher
        assert "e.medium AS medium" in cypher
        assert "e.temperature AS temperature" in cypher
        assert "e.statistical_test AS statistical_test" in cypher
        assert "e.experimental_context AS experimental_context" in cypher

    def test_order_by(self):
        """Without search_text, orders by year DESC, organism, name."""
        cypher, _ = build_list_experiments()
        assert "ORDER BY p.publication_year DESC, e.organism_name, e.name" in cypher

    def test_limit_clause(self):
        """LIMIT is added when limit is provided."""
        cypher, params = build_list_experiments(limit=10)
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10

    def test_limit_none(self):
        """No LIMIT when limit is None."""
        cypher, _ = build_list_experiments(limit=None)
        assert "LIMIT" not in cypher

    def test_offset_emits_skip(self):
        cypher, params = build_list_experiments(
            limit=10, offset=5,
        )
        assert "SKIP $offset" in cypher
        assert params["offset"] == 5
        assert cypher.index("SKIP") < cypher.index("LIMIT")

    def test_offset_zero_no_skip(self):
        cypher, params = build_list_experiments(
            limit=10, offset=0,
        )
        assert "SKIP" not in cypher
        assert "offset" not in params

    def test_table_scope_filter(self):
        """table_scope filter uses IN with list param."""
        cypher, params = build_list_experiments(table_scope=["all_detected_genes"])
        assert "e.table_scope IN $table_scopes" in cypher
        assert params["table_scopes"] == ["all_detected_genes"]

    def test_table_scope_multiple_values(self):
        """table_scope with multiple values produces a list param."""
        cypher, params = build_list_experiments(
            table_scope=["all_detected_genes", "significant_only"],
        )
        assert "e.table_scope IN $table_scopes" in cypher
        assert params["table_scopes"] == ["all_detected_genes", "significant_only"]

    def test_table_scope_none_no_filter(self):
        """table_scope=None does not add filter."""
        cypher, _ = build_list_experiments(table_scope=None)
        assert "table_scopes" not in cypher

    def test_table_scope_combined_with_organism(self):
        """table_scope + organism produces AND-joined WHERE."""
        cypher, params = build_list_experiments(
            organism_names=["MED4"], table_scope=["all_detected_genes"],
        )
        assert "e.table_scope IN $table_scopes" in cypher
        assert "IN $organism_names" in cypher
        assert " AND " in cypher

    def test_growth_phases_filter(self):
        """growth_phases filter adds ANY-match condition with lowercased params."""
        cypher, params = build_list_experiments(growth_phases=["exponential", "nutrient_limited"])
        assert "growth_phases" in cypher
        assert "toLower(gp) IN $growth_phases" in cypher
        assert params["growth_phases"] == ["exponential", "nutrient_limited"]

    def test_growth_phases_case_insensitive(self):
        """growth_phases values are lowercased for case-insensitive matching."""
        _, params = build_list_experiments(growth_phases=["Exponential"])
        assert params["growth_phases"] == ["exponential"]

    def test_growth_phases_none_no_filter(self):
        """growth_phases=None does not add filter."""
        cypher, _ = build_list_experiments(growth_phases=None)
        assert "$growth_phases" not in cypher

    def test_returns_growth_phases(self):
        """Returns growth_phases and time_point_growth_phases columns."""
        cypher, _ = build_list_experiments()
        assert "growth_phases" in cypher
        assert "time_point_growth_phases" in cypher


class TestBuildGeneStub:
    def test_returns_cypher_and_params(self):
        cypher, params = build_gene_stub(gene_id="PMM0001")
        assert "MATCH (g:Gene {locus_tag: $lt})" in cypher
        assert params["lt"] == "PMM0001"

    def test_returns_expected_columns(self):
        cypher, _ = build_gene_stub(gene_id="PMM0001")
        for col in ["locus_tag", "gene_name", "product", "organism_name"]:
            assert col in cypher

    def test_no_limit_or_order(self):
        """gene_stub is a simple single-gene lookup — no LIMIT or ORDER BY."""
        cypher, _ = build_gene_stub(gene_id="PMM0001")
        assert "LIMIT" not in cypher
        assert "ORDER BY" not in cypher

    def test_param_name_is_lt(self):
        """Parameter key is 'lt' (matching the Cypher $lt variable)."""
        _, params = build_gene_stub(gene_id="SYNW0305")
        assert params == {"lt": "SYNW0305"}


class TestBuildListExperimentsExperimentIdsFilter:
    """Coverage for the experiment_ids filter shared across detail + summary
    builders (B2 #1)."""

    def test_filter_in_cypher(self):
        cypher, params = build_list_experiments(experiment_ids=["exp_a", "exp_b"])
        assert "e.id IN $experiment_ids" in cypher
        assert params["experiment_ids"] == ["exp_a", "exp_b"]

    def test_combines_with_organism(self):
        cypher, params = build_list_experiments(
            organism_names=["MED4"], experiment_ids=["exp_a"],
        )
        assert "e.id IN $experiment_ids" in cypher
        assert "$organism" in cypher
        assert params["experiment_ids"] == ["exp_a"]

    def test_none_omits_clause(self):
        cypher, params = build_list_experiments()
        assert "experiment_ids" not in params
        assert "$experiment_ids" not in cypher

    def test_empty_list_omits_clause(self):
        # `if experiment_ids:` is false for empty lists — no clause.
        cypher, params = build_list_experiments(experiment_ids=[])
        assert "experiment_ids" not in params
        assert "$experiment_ids" not in cypher

    def test_summary_filter_in_cypher(self):
        cypher, params = build_list_experiments_summary(
            experiment_ids=["exp_a", "exp_b"],
        )
        assert "e.id IN $experiment_ids" in cypher
        assert params["experiment_ids"] == ["exp_a", "exp_b"]


class TestBuildListExperimentsDistinctGeneCount:
    """Coverage for the precomputed distinct_gene_count RETURN column (B2 #2)."""

    def test_returns_distinct_gene_count(self):
        cypher, _ = build_list_experiments()
        assert "e.distinct_gene_count AS distinct_gene_count" in cypher

    def test_distinct_gene_count_returned_with_filters(self):
        # Column should still be in RETURN when filters narrow the result.
        cypher, _ = build_list_experiments(organism_names=["MED4"], verbose=True)
        assert "distinct_gene_count" in cypher


class TestBuildListExperimentsSummary:
    def test_no_filters(self):
        """Returns aggregation columns via apoc.coll.frequencies."""
        cypher, params = build_list_experiments_summary()
        assert "total_matching" in cypher
        assert "time_course_count" in cypher
        assert "apoc.coll.frequencies" in cypher
        assert "by_organism" in cypher
        assert "by_treatment_type" in cypher
        assert "by_omics_type" in cypher
        assert "by_publication" in cypher
        assert params == {}

    def test_with_filters(self):
        """Filters are applied to the summary query."""
        cypher, params = build_list_experiments_summary(organism_names=["MED4"])
        assert "IN $organism_names" in cypher
        assert params["organism_names"] == ["MED4"]

    def test_search_text_fulltext(self):
        """search_text uses experimentFullText index and includes score distribution."""
        cypher, params = build_list_experiments_summary(search_text="nitrogen")
        assert "experimentFullText" in cypher
        assert "score_max" in cypher
        assert "score_median" in cypher
        assert params["search_text"] == "nitrogen"

    def test_search_text_none_no_scores(self):
        """No score distribution when search_text is None."""
        cypher, _ = build_list_experiments_summary()
        assert "score_max" not in cypher
        assert "score_median" not in cypher

    def test_shares_where_clause(self):
        """Same filter logic as detail builder — treatment_type array filter."""
        cypher, params = build_list_experiments_summary(
            treatment_type=["coculture", "nitrogen_stress"]
        )
        assert "ANY(t IN e.treatment_type WHERE toLower(t) IN $treatment_types)" in cypher
        assert params["treatment_types"] == ["coculture", "nitrogen_stress"]

    def test_returns_aggregation_keys(self):
        """RETURN has all expected aggregation keys."""
        cypher, _ = build_list_experiments_summary()
        for key in [
            "total_matching", "time_course_count",
            "by_organism", "by_treatment_type", "by_omics_type",
            "by_publication", "by_table_scope",
        ]:
            assert key in cypher

    def test_table_scope_filter(self):
        """table_scope filter applied to summary query."""
        cypher, params = build_list_experiments_summary(
            table_scope=["all_detected_genes"],
        )
        assert "e.table_scope IN $table_scopes" in cypher
        assert params["table_scopes"] == ["all_detected_genes"]

    def test_table_scope_none_no_filter(self):
        """table_scope=None does not add filter to summary."""
        cypher, _ = build_list_experiments_summary(table_scope=None)
        assert "table_scopes" not in cypher

    def test_summary_returns_by_growth_phase(self):
        """Summary includes by_growth_phase frequency breakdown."""
        cypher, _ = build_list_experiments_summary()
        assert "by_growth_phase" in cypher


class TestBuildListExperimentsDmRollup:
    """Task 4 — DM rollup per-row fields + compartment filter + summary rollups."""

    # --- Compact per-row DM fields ---
    def test_compact_includes_derived_metric_count(self):
        cypher, _ = build_list_experiments()
        assert "derived_metric_count" in cypher

    def test_compact_includes_derived_metric_value_kinds(self):
        cypher, _ = build_list_experiments()
        assert "derived_metric_value_kinds" in cypher

    def test_compact_includes_compartment_scalar(self):
        """Compact RETURN has singular 'compartment' (scalar, not list)."""
        cypher, _ = build_list_experiments()
        assert "e.compartment AS compartment" in cypher

    def test_compact_search_branch_also_has_dm_fields(self):
        """Both search and non-search branches include DM fields."""
        cypher, _ = build_list_experiments(search_text="diel")
        assert "derived_metric_count" in cypher
        assert "derived_metric_value_kinds" in cypher
        assert "e.compartment AS compartment" in cypher

    # --- Verbose-only DM fields ---
    def test_verbose_false_no_dm_extra(self):
        cypher, _ = build_list_experiments(verbose=False)
        assert "derived_metric_gene_count" not in cypher
        assert "derived_metric_types" not in cypher
        assert "reports_derived_metric_types" not in cypher

    def test_verbose_true_includes_dm_gene_count(self):
        cypher, _ = build_list_experiments(verbose=True)
        assert "derived_metric_gene_count" in cypher

    def test_verbose_true_includes_derived_metric_types(self):
        cypher, _ = build_list_experiments(verbose=True)
        assert "derived_metric_types" in cypher

    def test_verbose_true_includes_reports_derived_metric_types(self):
        cypher, _ = build_list_experiments(verbose=True)
        assert "reports_derived_metric_types" in cypher

    def test_verbose_search_branch_also_has_dm_extras(self):
        """Verbose DM fields present in search-text branch too."""
        cypher, _ = build_list_experiments(search_text="diel", verbose=True)
        assert "derived_metric_gene_count" in cypher
        assert "derived_metric_types" in cypher
        assert "reports_derived_metric_types" in cypher

    # --- compartment filter ---
    def test_compartment_filter_emits_scalar_equality(self):
        """e.compartment = $compartment (NOT IN-on-list)."""
        cypher, params = build_list_experiments(compartment="vesicle")
        assert "e.compartment = $compartment" in cypher
        assert params["compartment"] == "vesicle"

    def test_compartment_none_no_clause(self):
        cypher, params = build_list_experiments(compartment=None)
        assert "$compartment" not in cypher
        assert "compartment" not in params

    def test_compartment_combines_with_organism(self):
        cypher, params = build_list_experiments(organism_names=["MED4"], compartment="vesicle")
        assert "e.compartment = $compartment" in cypher
        assert "organism_names" in params
        assert " AND " in cypher

    def test_compartment_filter_summary_builder(self):
        cypher, params = build_list_experiments_summary(compartment="vesicle")
        assert "e.compartment = $compartment" in cypher
        assert params["compartment"] == "vesicle"

    # --- Summary DM rollup keys ---
    def test_summary_includes_by_value_kind(self):
        cypher, _ = build_list_experiments_summary()
        assert "by_value_kind" in cypher

    def test_summary_includes_by_metric_type(self):
        cypher, _ = build_list_experiments_summary()
        assert "by_metric_type" in cypher

    def test_summary_includes_by_compartment(self):
        cypher, _ = build_list_experiments_summary()
        assert "by_compartment" in cypher

    def test_summary_compartment_uses_collect_not_flatten(self):
        """e.compartment is scalar — collect(e.compartment), not flatten(collect(...))."""
        cypher, _ = build_list_experiments_summary()
        # collect(e.compartment) should be present
        assert "collect(e.compartment)" in cypher
        # Should not try to flatten compartment (it's a scalar)
        assert "flatten(\n       collect(coalesce(e.compartment" not in cypher
        assert "flatten(collect(e.compartment" not in cypher

    def test_summary_search_branch_includes_dm_rollups(self):
        """DM rollup keys present in search-text summary branch too."""
        cypher, _ = build_list_experiments_summary(search_text="diel")
        assert "by_value_kind" in cypher
        assert "by_metric_type" in cypher
        assert "by_compartment" in cypher


# ---------------------------------------------------------------------------
# Organism pre-validation builders
# ---------------------------------------------------------------------------


class TestBuildResolveOrganismForOrganism:
    def test_basic(self):
        cypher, params = build_resolve_organism_for_organism(organism="MED4")
        assert "(o:OrganismTaxon)" in cypher
        assert "o.preferred_name" in cypher
        assert "organisms" in cypher
        assert params["organism"] == "MED4"

    def test_gates_on_genomic_presence_not_expression(self):
        # Resolving an organism is a genomic-identity question: gate on the
        # presence of GENES (gene_count > 0), never on expression EXPERIMENTS.
        # Genome-only / metabolomics-only strains have genes but no
        # Changes_expression_of edges, so they must still resolve; gene-less
        # higher-rank taxonomy nodes (genus/phage/non-target species) must not.
        cypher, _ = build_resolve_organism_for_organism(organism="MIT9515")
        assert "Experiment" not in cypher
        assert "gene_count" in cypher
        assert "> 0" in cypher

    def test_matches_name_synonyms(self):
        # HO-002: sparse OrganismTaxon.name_synonyms participates in the
        # word scan so 'Meiothermus taiwanensis' resolves the ruber strain.
        cypher, _ = build_resolve_organism_for_organism(
            organism="Meiothermus taiwanensis")
        assert "coalesce(o.name_synonyms, [])" in cypher
        # 2.8: synonyms join preferred_name in one lower-cased alias list.
        assert "[o.preferred_name] + coalesce(o.name_synonyms, [])" in cypher

    def test_fuzzy_match(self):
        cypher, _ = build_resolve_organism_for_organism(organism="MED4")
        assert "toLower(trim($organism))" in cypher
        assert "CONTAINS" in cypher


class TestBuildResolveOrganismForLocusTags:
    def test_basic(self):
        cypher, params = build_resolve_organism_for_locus_tags(
            locus_tags=["PMM0001"]
        )
        assert "Gene {locus_tag: lt}" in cypher
        assert "organisms" in cypher
        assert params["locus_tags"] == ["PMM0001"]


class TestBuildResolveOrganismForExperiments:
    def test_basic(self):
        cypher, params = build_resolve_organism_for_experiments(
            experiment_ids=["exp1"]
        )
        assert "Experiment {id: eid}" in cypher
        assert "organisms" in cypher
        assert params["experiment_ids"] == ["exp1"]


# ---------------------------------------------------------------------------
# Differential expression summary builders
# ---------------------------------------------------------------------------


class TestBuildDifferentialExpressionByGeneSummaryGlobal:
    def test_no_filters(self):
        cypher, params = (
            build_differential_expression_by_gene_summary_global()
        )
        assert "MATCH (e:Experiment)-[r:Changes_expression_of]->(g:Gene)" in cypher
        assert "WHERE" not in cypher
        assert params == {}

    def test_organism_filter(self):
        cypher, params = (
            build_differential_expression_by_gene_summary_global(
                organism_names=["MED4"]
            )
        )
        assert "IN $organism_names" in cypher
        assert params["organism_names"] == ["MED4"]

    def test_locus_tags_filter(self):
        cypher, params = (
            build_differential_expression_by_gene_summary_global(
                locus_tags=["PMM0001"]
            )
        )
        assert "g.locus_tag IN $locus_tags" in cypher
        assert params["locus_tags"] == ["PMM0001"]

    def test_experiment_ids_filter(self):
        cypher, params = (
            build_differential_expression_by_gene_summary_global(
                experiment_ids=["exp1"]
            )
        )
        assert "e.id IN $experiment_ids" in cypher
        assert params["experiment_ids"] == ["exp1"]

    def test_direction_up(self):
        cypher, _ = build_differential_expression_by_gene_summary_global(
            direction="up"
        )
        assert "r.expression_status = 'significant_up'" in cypher

    def test_direction_down(self):
        cypher, _ = build_differential_expression_by_gene_summary_global(
            direction="down"
        )
        assert "r.expression_status = 'significant_down'" in cypher

    def test_significant_only(self):
        cypher, _ = build_differential_expression_by_gene_summary_global(
            significant_only=True
        )
        assert "r.expression_status <> 'not_significant'" in cypher

    def test_direction_overrides_significant_only(self):
        cypher, _ = build_differential_expression_by_gene_summary_global(
            direction="up", significant_only=True
        )
        assert "r.expression_status = 'significant_up'" in cypher
        # The <> "not_significant" appears in CASE expressions (for median/max),
        # but should NOT appear in the WHERE clause when direction is set.
        where_part = cypher.split("RETURN")[0]
        assert "r.expression_status <> 'not_significant'" not in where_part

    def test_returns_expected_keys(self):
        cypher, _ = build_differential_expression_by_gene_summary_global()
        for key in [
            "total_matching", "matching_genes", "rows_by_status",
            "rows_by_treatment_type", "median_abs_log2fc", "max_abs_log2fc",
        ]:
            assert key in cypher

    def test_combined_filters(self):
        cypher, params = (
            build_differential_expression_by_gene_summary_global(
                organism_names=["MED4"],
                locus_tags=["PMM0001"],
                experiment_ids=["exp1"],
                significant_only=True,
            )
        )
        assert "WHERE" in cypher
        assert "AND" in cypher
        assert params["organism_names"] == ["MED4"]
        assert params["locus_tags"] == ["PMM0001"]
        assert params["experiment_ids"] == ["exp1"]


class TestBuildDifferentialExpressionByGeneSummaryByExperiment:
    def test_no_filters(self):
        cypher, params = (
            build_differential_expression_by_gene_summary_by_experiment()
        )
        assert "Changes_expression_of" in cypher
        assert "organism_name" in cypher
        assert "experiments" in cypher
        assert params == {}

    def test_returns_nested_timepoints(self):
        cypher, _ = (
            build_differential_expression_by_gene_summary_by_experiment()
        )
        assert "timepoint" in cypher
        assert "timepoint_hours" in cypher
        assert "timepoint_order" in cypher

    def test_returns_experiment_metadata(self):
        cypher, _ = (
            build_differential_expression_by_gene_summary_by_experiment()
        )
        for key in [
            "experiment_id", "experiment_name", "treatment_type",
            "omics_type", "is_time_course",
        ]:
            assert key in cypher

    def test_organism_filter(self):
        cypher, params = (
            build_differential_expression_by_gene_summary_by_experiment(
                organism_names=["HOT1A3"]
            )
        )
        assert "IN $organism_names" in cypher
        assert params["organism_names"] == ["HOT1A3"]


class TestBuildDifferentialExpressionByGeneSummaryDiagnostics:
    def test_no_locus_tags(self):
        """Without locus_tags, returns empty not_found/no_expression."""
        cypher, params = (
            build_differential_expression_by_gene_summary_diagnostics(
                organism_names=["MED4"]
            )
        )
        assert "[] AS not_found" in cypher
        assert "[] AS no_expression" in cypher
        assert "top_categories" in cypher
        assert "UNWIND $locus_tags" not in cypher
        # Null gene_category rows must never reach the non-nullable
        # ExpressionTopCategory.category model.
        assert "WHERE c.category IS NOT NULL" in cypher

    def test_with_locus_tags(self):
        """With locus_tags, uses UNWIND for batch diagnostics."""
        cypher, params = (
            build_differential_expression_by_gene_summary_diagnostics(
                locus_tags=["PMM0001", "FAKE_TAG"]
            )
        )
        assert "UNWIND $locus_tags AS lt" in cypher
        assert "not_found" in cypher
        assert "no_expression" in cypher
        assert "top_categories" in cypher
        assert params["locus_tags"] == ["PMM0001", "FAKE_TAG"]
        # Synthetic null-category row (emitted when no input gene has DE
        # edges) must be filtered out — non-nullable model contract.
        assert "WHERE c.category IS NOT NULL" in cypher

    def test_with_locus_tags_and_experiment_ids(self):
        """Experiment filter is in where_block_no_lt."""
        cypher, params = (
            build_differential_expression_by_gene_summary_diagnostics(
                locus_tags=["PMM0001"],
                experiment_ids=["exp1"],
            )
        )
        assert "e.id IN $experiment_ids" in cypher
        assert params["experiment_ids"] == ["exp1"]
        # locus_tags NOT in WHERE (applied via UNWIND)
        assert "g.locus_tag IN $locus_tags" not in cypher

    def test_top_categories_limited_to_5(self):
        cypher, _ = (
            build_differential_expression_by_gene_summary_diagnostics()
        )
        assert "[0..5]" in cypher

    def test_uses_count_r_not_count_star(self):
        """count(r) correctly handles OPTIONAL MATCH nulls."""
        cypher, _ = (
            build_differential_expression_by_gene_summary_diagnostics(
                locus_tags=["PMM0001"]
            )
        )
        assert "count(r)" in cypher
        assert "count(*)" not in cypher


# ---------------------------------------------------------------------------
# Differential expression detail builder
# ---------------------------------------------------------------------------


class TestBuildDifferentialExpressionByGene:
    def test_no_filters(self):
        cypher, params = build_differential_expression_by_gene()
        assert "MATCH (e:Experiment)-[r:Changes_expression_of]->(g:Gene)" in cypher
        assert "WHERE" not in cypher
        assert params == {}

    def test_returns_compact_columns(self):
        cypher, _ = build_differential_expression_by_gene()
        for col in [
            "locus_tag", "gene_name", "experiment_id", "treatment_type",
            "timepoint", "timepoint_hours", "timepoint_order",
            "log2fc", "padj", "rank", "expression_status",
        ]:
            assert col in cypher

    def test_verbose_false_no_extra_columns(self):
        cypher, _ = build_differential_expression_by_gene(verbose=False)
        # backlog 2d.1: product moved to compact (see
        # TestBuildDifferentialExpressionByGeneCompactProduct).
        assert "experiment_name" not in cypher
        assert "gene_category" not in cypher

    def test_verbose_true_adds_columns(self):
        cypher, _ = build_differential_expression_by_gene(verbose=True)
        for col in [
            "product", "experiment_name", "treatment",
            "gene_category", "omics_type", "coculture_partner",
        ]:
            assert col in cypher

    def test_limit(self):
        cypher, params = build_differential_expression_by_gene(limit=10)
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10

    def test_limit_none(self):
        cypher, params = build_differential_expression_by_gene(limit=None)
        assert "LIMIT" not in cypher
        assert "limit" not in params

    def test_order_by(self):
        cypher, _ = build_differential_expression_by_gene()
        assert "ORDER BY ABS(r.log2_fold_change) DESC" in cypher
        assert "g.locus_tag ASC" in cypher

    def test_organism_filter(self):
        cypher, params = build_differential_expression_by_gene(
            organism_names=["MED4"]
        )
        assert "IN $organism_names" in cypher
        assert params["organism_names"] == ["MED4"]

    def test_combined_filters(self):
        cypher, params = build_differential_expression_by_gene(
            organism_names=["MED4"],
            locus_tags=["PMM0001"],
            experiment_ids=["exp1"],
            direction="up",
            verbose=True,
            limit=20,
        )
        assert "WHERE" in cypher
        assert params["organism_names"] == ["MED4"]
        assert params["locus_tags"] == ["PMM0001"]
        assert params["experiment_ids"] == ["exp1"]
        assert params["limit"] == 20
        assert "r.expression_status = 'significant_up'" in cypher
        assert "product" in cypher

    def test_offset_emits_skip(self):
        cypher, params = build_differential_expression_by_gene(
            limit=10, offset=5,
        )
        assert "SKIP $offset" in cypher
        assert params["offset"] == 5
        assert cypher.index("SKIP") < cypher.index("LIMIT")

    def test_offset_zero_no_skip(self):
        cypher, params = build_differential_expression_by_gene(
            limit=10, offset=0,
        )
        assert "SKIP" not in cypher
        assert "offset" not in params

    def test_returns_rank_up_rank_down(self):
        """Detail query includes directional rank columns."""
        cypher, _ = build_differential_expression_by_gene()
        assert "rank_up" in cypher
        assert "rank_down" in cypher


class TestBuildSearchHomologGroups:
    """Tests for build_search_homolog_groups."""

    def test_no_filters(self):
        cypher, params = build_search_homolog_groups(search_text="photosynthesis")
        assert "orthologGroupFullText" in cypher
        assert "$search_text" in cypher
        assert params["search_text"] == "photosynthesis"
        assert "WHERE" not in cypher

    def test_source_filter(self):
        cypher, params = build_search_homolog_groups(
            search_text="kinase", source="cyanorak")
        assert "og.source = $source" in cypher
        assert params["source"] == "cyanorak"

    def test_taxonomic_level_filter(self):
        cypher, params = build_search_homolog_groups(
            search_text="kinase", taxonomic_level="curated")
        assert "og.taxonomic_level = $level" in cypher
        assert params["level"] == "curated"

    def test_max_specificity_rank_filter(self):
        cypher, params = build_search_homolog_groups(
            search_text="kinase", max_specificity_rank=1)
        assert "og.specificity_rank <= $max_rank" in cypher
        assert params["max_rank"] == 1

    def test_combined_filters(self):
        cypher, params = build_search_homolog_groups(
            search_text="kinase", source="cyanorak", max_specificity_rank=0)
        assert "og.source = $source" in cypher
        assert "og.specificity_rank <= $max_rank" in cypher
        assert "AND" in cypher

    def test_returns_expected_columns(self):
        cypher, _ = build_search_homolog_groups(search_text="test")
        for col in ["group_id", "group_name", "consensus_gene_name",
                     "consensus_product", "source", "taxonomic_level",
                     "specificity_rank", "member_count", "organism_count"]:
            assert f"AS {col}" in cypher
        # score is returned directly from YIELD, not aliased
        assert "score" in cypher

    def test_verbose_columns(self):
        cypher, _ = build_search_homolog_groups(search_text="test", verbose=True)
        for col in ["description", "functional_description", "genera",
                     "has_cross_genus_members"]:
            assert f"AS {col}" in cypher

    def test_verbose_false_excludes_columns(self):
        cypher, _ = build_search_homolog_groups(search_text="test", verbose=False)
        assert "AS description" not in cypher
        assert "AS functional_description" not in cypher

    def test_order_by(self):
        cypher, _ = build_search_homolog_groups(search_text="test")
        assert "ORDER BY score DESC" in cypher

    def test_limit_clause(self):
        cypher, params = build_search_homolog_groups(search_text="test", limit=10)
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10

    def test_limit_none(self):
        cypher, params = build_search_homolog_groups(search_text="test")
        assert "LIMIT" not in cypher
        assert "limit" not in params

    def test_offset_emits_skip(self):
        cypher, params = build_search_homolog_groups(
            search_text="test", limit=10, offset=5,
        )
        assert "SKIP $offset" in cypher
        assert params["offset"] == 5
        assert cypher.index("SKIP") < cypher.index("LIMIT")

    def test_offset_zero_no_skip(self):
        cypher, params = build_search_homolog_groups(
            search_text="test", limit=10, offset=0,
        )
        assert "SKIP" not in cypher
        assert "offset" not in params

    def test_cyanorak_roles_filter(self):
        cypher, params = build_search_homolog_groups(
            search_text="test", cyanorak_roles=["cyanorak.role:G.3"])
        assert "Og_has_cyanorak_role" in cypher
        assert "$cyanorak_roles" in cypher
        assert params["cyanorak_roles"] == ["cyanorak.role:G.3"]

    def test_cog_categories_filter(self):
        cypher, params = build_search_homolog_groups(
            search_text="test", cog_categories=["cog.category:J"])
        assert "Og_in_cog_category" in cypher
        assert "$cog_categories" in cypher
        assert params["cog_categories"] == ["cog.category:J"]

    def test_ontology_filter_none_no_clause(self):
        cypher, params = build_search_homolog_groups(search_text="test")
        assert "Og_has_cyanorak_role" not in cypher
        assert "Og_in_cog_category" not in cypher

    def test_verbose_includes_ontology_columns(self):
        cypher, _ = build_search_homolog_groups(search_text="test", verbose=True)
        assert "cyanorak_roles" in cypher
        assert "cog_categories" in cypher
        assert "Og_has_cyanorak_role" in cypher
        assert "Og_in_cog_category" in cypher

    def test_verbose_false_excludes_ontology_columns(self):
        cypher, _ = build_search_homolog_groups(search_text="test", verbose=False)
        assert "cyanorak_roles" not in cypher
        assert "cog_categories" not in cypher


class TestBuildSearchHomologGroupsSummary:
    """Tests for build_search_homolog_groups_summary."""

    def test_no_filters(self):
        cypher, params = build_search_homolog_groups_summary(search_text="test")
        assert "orthologGroupFullText" in cypher
        assert "total_matching" in cypher
        assert "score_max" in cypher
        assert "score_median" in cypher
        assert "by_source" in cypher
        assert "by_level" in cypher
        assert "total_entries" in cypher

    def test_facets_count_each_group_once(self):
        """Role / COG joins are aggregated per group before the envelope
        facets, so by_source / by_level / scores see one entry per group
        (no role x COG cross product)."""
        cypher, _ = build_search_homolog_groups_summary(search_text="test")
        cr_at = cypher.index("Og_has_cyanorak_role")
        cc_at = cypher.index("Og_in_cog_category")
        between = cypher[cr_at:cc_at]
        assert "collect(DISTINCT" in between, "roles must collapse per group first"
        assert "collect(og.source)" in cypher
        assert "collect(og.taxonomic_level)" in cypher

    def test_with_source_filter(self):
        cypher, params = build_search_homolog_groups_summary(
            search_text="test", source="cyanorak")
        assert "og.source = $source" in cypher

    def test_shares_where_clause(self):
        """Summary and detail should produce the same WHERE for same filters."""
        _, sum_params = build_search_homolog_groups_summary(
            search_text="test", source="cyanorak", max_specificity_rank=1)
        _, det_params = build_search_homolog_groups(
            search_text="test", source="cyanorak", max_specificity_rank=1)
        # Same filter params (detail has extra verbose/limit keys)
        assert sum_params["source"] == det_params["source"]
        assert sum_params["max_rank"] == det_params["max_rank"]

    def test_cyanorak_roles_filter_forwarded(self):
        cypher, params = build_search_homolog_groups_summary(
            search_text="test", cyanorak_roles=["cyanorak.role:G.3"])
        assert "Og_has_cyanorak_role" in cypher
        assert params["cyanorak_roles"] == ["cyanorak.role:G.3"]

    def test_cog_categories_filter_forwarded(self):
        cypher, params = build_search_homolog_groups_summary(
            search_text="test", cog_categories=["cog.category:J"])
        assert "Og_in_cog_category" in cypher
        assert params["cog_categories"] == ["cog.category:J"]

    def test_summary_includes_top_ontology_breakdowns(self):
        cypher, _ = build_search_homolog_groups_summary(search_text="test")
        assert "top_cyanorak_roles" in cypher
        assert "top_cog_categories" in cypher
        assert "Og_has_cyanorak_role" in cypher
        assert "Og_in_cog_category" in cypher


class TestBuildGenesByHomologGroup:
    """Tests for build_genes_by_homolog_group."""

    def test_single_group_id(self):
        cypher, params = build_genes_by_homolog_group(
            group_ids=["cyanorak:CK_00000570"])
        assert "Gene_in_ortholog_group" in cypher
        assert "$group_ids" in cypher
        assert params["group_ids"] == ["cyanorak:CK_00000570"]

    def test_multiple_group_ids(self):
        cypher, params = build_genes_by_homolog_group(
            group_ids=["cyanorak:CK_00000570", "eggnog:COG0592@2"])
        assert len(params["group_ids"]) == 2

    def test_organisms_filter_clause(self):
        cypher, params = build_genes_by_homolog_group(
            group_ids=["cyanorak:CK_1"], organism_names=["MED4"])
        assert "$organism_names IS NULL" in cypher
        assert params["organism_names"] == ["MED4"]

    def test_no_organisms_filter(self):
        cypher, params = build_genes_by_homolog_group(
            group_ids=["cyanorak:CK_1"])
        assert params["organism_names"] is None

    def test_returns_expected_columns(self):
        cypher, _ = build_genes_by_homolog_group(
            group_ids=["cyanorak:CK_1"])
        for col in ["locus_tag", "gene_name", "product",
                     "organism_name", "gene_category", "group_id"]:
            assert f"AS {col}" in cypher

    def test_verbose_columns(self):
        cypher, _ = build_genes_by_homolog_group(
            group_ids=["cyanorak:CK_1"], verbose=True)
        for col in ["gene_summary", "function_description",
                     "consensus_product", "source"]:
            assert f"AS {col}" in cypher

    def test_verbose_false_excludes_columns(self):
        cypher, _ = build_genes_by_homolog_group(
            group_ids=["cyanorak:CK_1"], verbose=False)
        assert "AS gene_summary" not in cypher
        assert "AS function_description" not in cypher

    def test_order_by(self):
        cypher, _ = build_genes_by_homolog_group(
            group_ids=["cyanorak:CK_1"])
        assert "ORDER BY" in cypher

    def test_limit_clause(self):
        cypher, params = build_genes_by_homolog_group(
            group_ids=["cyanorak:CK_1"], limit=10)
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10

    def test_limit_none(self):
        cypher, params = build_genes_by_homolog_group(
            group_ids=["cyanorak:CK_1"])
        assert "LIMIT" not in cypher
        assert "limit" not in params

    def test_offset_emits_skip(self):
        cypher, params = build_genes_by_homolog_group(
            group_ids=["cyanorak:CK_1"], limit=10, offset=5,
        )
        assert "SKIP $offset" in cypher
        assert params["offset"] == 5
        assert cypher.index("SKIP") < cypher.index("LIMIT")

    def test_offset_zero_no_skip(self):
        cypher, params = build_genes_by_homolog_group(
            group_ids=["cyanorak:CK_1"], limit=10, offset=0,
        )
        assert "SKIP" not in cypher
        assert "offset" not in params


class TestBuildDifferentialExpressionByGeneCompactProduct:
    """backlog 2d.1: `product` is a compact column, right after gene_name."""

    def test_compact_returns_product(self):
        cypher, _ = build_differential_expression_by_gene(verbose=False)
        assert "g.product AS product" in cypher

    def test_compact_product_after_gene_name(self):
        cypher, _ = build_differential_expression_by_gene(verbose=False)
        assert (
            cypher.index("g.gene_name AS gene_name")
            < cypher.index("g.product AS product")
            < cypher.index("e.id AS experiment_id")
        )

    def test_verbose_returns_product_once(self):
        cypher, _ = build_differential_expression_by_gene(verbose=True)
        assert cypher.count("g.product AS product") == 1

    def test_compact_has_19_return_keys(self):
        # 16 -> 17: low_signal_reason (DE table quality surface)
        # 17 -> 19: significance_mark, adjusted_p_value_below (asterisk marks)
        cypher, _ = build_differential_expression_by_gene(verbose=False)
        ret = cypher.split("RETURN", 1)[1].split("ORDER BY", 1)[0]
        aliases = re.findall(r"\bAS (\w+)", ret)
        assert aliases == [
            "locus_tag", "gene_name", "product", "experiment_id",
            "treatment_type", "timepoint", "timepoint_hours",
            "timepoint_order", "log2fc", "padj", "rank", "rank_up",
            "rank_down", "expression_status", "growth_phase",
            "control_timing", "low_signal_reason",
            "significance_mark", "adjusted_p_value_below",
        ]


class TestBuildGenesByHomologGroupByClade:
    """backlog 2d.2: build_genes_by_homolog_group_by_clade (by_clade rollup)."""

    @staticmethod
    def _build(**kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_homolog_group_by_clade,
        )
        return build_genes_by_homolog_group_by_clade(**kwargs)

    def test_returns_tuple(self):
        out = self._build(group_ids=["cyanorak:CK_1"])
        assert isinstance(out, tuple) and len(out) == 2
        cypher, params = out
        assert isinstance(cypher, str)
        assert isinstance(params, dict)

    def test_params_group_ids_and_organisms_default_none(self):
        _, params = self._build(group_ids=["cyanorak:CK_1", "eggnog:COG0592@2"])
        assert params["group_ids"] == ["cyanorak:CK_1", "eggnog:COG0592@2"]
        assert params["organism_names"] is None

    def test_params_organisms(self):
        _, params = self._build(group_ids=["cyanorak:CK_1"], organism_names=["MED4"])
        assert params["organism_names"] == ["MED4"]

    def test_keyword_only(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_homolog_group_by_clade,
        )
        with pytest.raises(TypeError):
            build_genes_by_homolog_group_by_clade(["cyanorak:CK_1"])  # type: ignore[misc]

    def test_unwinds_group_ids_and_joins_organism(self):
        cypher, _ = self._build(group_ids=["cyanorak:CK_1"])
        assert "UNWIND $group_ids AS gid" in cypher
        assert "Gene_in_ortholog_group" in cypher
        assert "Gene_belongs_to_organism" in cypher
        assert "OrganismTaxon" in cypher

    def test_organism_word_match_clause(self):
        """Same exact-name organism filter as the summary builder (2.8)."""
        cypher, _ = self._build(group_ids=["cyanorak:CK_1"], organism_names=["MED4"])
        assert "$organism_names IS NULL" in cypher
        assert "g.organism_name IN $organism_names" in cypher
        assert "org_input" not in cypher
        assert "CONTAINS word" not in cypher

    def test_groups_by_genus_and_clade(self):
        cypher, _ = self._build(group_ids=["cyanorak:CK_1"])
        assert "o.genus AS genus" in cypher
        assert "o.clade AS clade" in cypher
        assert "count(DISTINCT o) AS organism_count" in cypher
        assert "count(g) AS gene_count" in cypher

    def test_denominator_subquery_imports_with_with(self):
        """KG Neo4j rejects `CALL (x) { }` — import via `WITH` instead."""
        cypher, _ = self._build(group_ids=["cyanorak:CK_1"])
        assert "CALL {" in cypher
        assert "CALL (" not in cypher
        call_body = cypher.split("CALL {", 1)[1]
        assert call_body.lstrip().startswith("WITH genus, clade")

    def test_denominator_counts_populated_organisms(self):
        cypher, _ = self._build(group_ids=["cyanorak:CK_1"])
        assert "t.gene_count > 0" in cypher
        assert "t.genus = genus" in cypher
        assert "t.clade IS NULL" in cypher
        assert "t.clade = clade" in cypher
        assert "AS organisms_in_clade" in cypher

    def test_denominator_ignores_organisms_filter(self):
        """organisms narrows numerators only — not inside the CALL subquery."""
        cypher, _ = self._build(group_ids=["cyanorak:CK_1"], organism_names=["MED4"])
        call_body = cypher.split("CALL {", 1)[1].split("}", 1)[0]
        assert "$organism_names" not in call_body

    def test_return_columns(self):
        cypher, _ = self._build(group_ids=["cyanorak:CK_1"])
        final_return = cypher.rsplit("RETURN", 1)[1]
        assert re.search(
            r"genus,\s*clade,\s*organism_count,\s*organisms_in_clade,"
            r"\s*gene_count",
            final_return,
        )

    def test_order_by_genus_clade(self):
        cypher, _ = self._build(group_ids=["cyanorak:CK_1"])
        assert "ORDER BY genus, clade" in cypher


class TestBuildGenesByHomologGroupSummary:
    """Tests for build_genes_by_homolog_group_summary."""

    def test_returns_summary_keys(self):
        cypher, params = build_genes_by_homolog_group_summary(
            group_ids=["cyanorak:CK_1"])
        assert "total_matching" in cypher
        assert "total_genes" in cypher
        assert "total_categories" in cypher
        assert "not_found_groups" in cypher
        assert "not_matched_groups" in cypher
        assert "by_organism" in cypher
        assert "by_category_raw" in cypher
        assert "by_group_raw" in cypher

    def test_organisms_filter(self):
        cypher, params = build_genes_by_homolog_group_summary(
            group_ids=["cyanorak:CK_1"], organism_names=["MED4"])
        assert "$organism_names IS NULL" in cypher
        assert params["organism_names"] == ["MED4"]

    def test_not_found_groups_detection(self):
        cypher, _ = build_genes_by_homolog_group_summary(
            group_ids=["cyanorak:CK_1"])
        assert "OPTIONAL MATCH" in cypher
        assert "not_found_groups" in cypher
        assert "not_matched_groups" in cypher


class TestBuildGenesByHomologGroupDiagnostics:
    """Tests for build_genes_by_homolog_group_diagnostics."""

    def test_returns_expected_keys(self):
        cypher, _ = build_genes_by_homolog_group_diagnostics(
            group_ids=["cyanorak:CK_1"],
            organism_inputs=[{"input": "MED4", "names": ["Prochlorococcus MED4"]}])
        assert "not_found_organisms" in cypher
        assert "not_matched_organisms" in cypher

    def test_organisms_list_in_params(self):
        oi = [{"input": "MED4", "names": ["Prochlorococcus MED4"]}]
        cypher, params = build_genes_by_homolog_group_diagnostics(
            group_ids=["cyanorak:CK_1"], organism_inputs=oi)
        assert params["organism_inputs"] == oi
        assert params["group_ids"] == ["cyanorak:CK_1"]

    def test_organisms_none_in_params(self):
        cypher, params = build_genes_by_homolog_group_diagnostics(
            group_ids=["cyanorak:CK_1"], organism_inputs=None)
        assert params["organism_inputs"] is None
        assert "not_found_organisms" in cypher


class TestBuildDifferentialExpressionByOrthologGroupCheck:
    """Tests for build_differential_expression_by_ortholog_group_check."""

    def test_returns_not_found(self):
        cypher, params = build_differential_expression_by_ortholog_group_check(
            group_ids=["g1", "g2"],
        )
        assert "OPTIONAL MATCH" in cypher
        assert "not_found" in cypher
        assert params["group_ids"] == ["g1", "g2"]


class TestBuildDifferentialExpressionByOrthologSummaryGlobal:
    """Tests for build_differential_expression_by_ortholog_summary_global."""

    def test_single_group(self):
        cypher, params = build_differential_expression_by_ortholog_summary_global(
            group_ids=["cyanorak:CK_00000570"],
        )
        assert "$group_ids" in cypher
        assert params["group_ids"] == ["cyanorak:CK_00000570"]

    def test_uses_match_not_optional(self):
        cypher, _ = build_differential_expression_by_ortholog_summary_global(
            group_ids=["g1"],
        )
        assert "OPTIONAL MATCH" not in cypher
        assert "MATCH (og:OrthologGroup" in cypher

    def test_total_matching_counts_result_rows(self):
        """total_matching counts the detail query's rows (group × experiment ×
        time point × growth phase), not gene edges, so `truncated` is right."""
        cypher, _ = build_differential_expression_by_ortholog_summary_global(
            group_ids=["g1"],
        )
        assert "[r.gid, r.eid, r.tp, r.gp]])) AS total_matching" in cypher
        assert "size(rows) AS total_gene_rows" in cypher

    def test_multiple_groups(self):
        cypher, params = build_differential_expression_by_ortholog_summary_global(
            group_ids=["cyanorak:CK_00000570", "eggnog:COG0592@2"],
        )
        assert len(params["group_ids"]) == 2

    def test_organisms_filter(self):
        cypher, params = build_differential_expression_by_ortholog_summary_global(
            group_ids=["cyanorak:CK_00000570"],
            organism_names=["MED4", "MIT9313"],
        )
        assert "$organism_names" in cypher
        assert params["organism_names"] == ["MED4", "MIT9313"]

    def test_experiment_ids_filter(self):
        cypher, params = build_differential_expression_by_ortholog_summary_global(
            group_ids=["cyanorak:CK_00000570"],
            experiment_ids=["EXP001"],
        )
        assert "$experiment_ids" in cypher
        assert "e.id IN $experiment_ids" in cypher

    def test_direction_filter(self):
        cypher, _ = build_differential_expression_by_ortholog_summary_global(
            group_ids=["cyanorak:CK_00000570"],
            direction="up",
        )
        assert "r.expression_status = 'significant_up'" in cypher

    def test_significant_only(self):
        cypher, _ = build_differential_expression_by_ortholog_summary_global(
            group_ids=["cyanorak:CK_00000570"],
            significant_only=True,
        )
        assert "r.expression_status <> 'not_significant'" in cypher

    def test_direction_takes_precedence(self):
        cypher, _ = build_differential_expression_by_ortholog_summary_global(
            group_ids=["g1"], direction="down", significant_only=True,
        )
        assert "r.expression_status = 'significant_down'" in cypher
        # Direction takes precedence: significant_only's WHERE clause is NOT added
        assert "r.expression_status <> 'not_significant'" not in cypher

    def test_direction_both_filter(self):
        cypher, _ = build_differential_expression_by_ortholog_summary_global(
            group_ids=["g1"], direction="both",
        )
        assert (
            "r.expression_status IN ['significant_up', 'significant_down']"
            in cypher
        )

    def test_direction_both_no_single_status_clause(self):
        """direction='both' must NOT emit a single-status equality clause —
        only the IN-list (mirrors differential_expression_by_gene's 'both')."""
        cypher, _ = build_differential_expression_by_ortholog_summary_global(
            group_ids=["g1"], direction="both",
        )
        assert "r.expression_status = 'significant_up'" not in cypher
        assert "r.expression_status = 'significant_down'" not in cypher

    def test_returns_expected_keys(self):
        cypher, _ = build_differential_expression_by_ortholog_summary_global(
            group_ids=["g1"],
        )
        for key in ["total_matching", "matching_genes", "matching_groups",
                     "experiment_count", "by_organism", "rows_by_status",
                     "rows_by_treatment_type", "by_table_scope",
                     "sig_log2fcs", "matched_group_ids"]:
            assert key in cypher, f"Missing RETURN key: {key}"


class TestBuildDifferentialExpressionByOrthologTopGroups:
    """Tests for build_differential_expression_by_ortholog_top_groups."""

    def test_returns_top_groups(self):
        cypher, params = build_differential_expression_by_ortholog_top_groups(
            group_ids=["g1", "g2"],
        )
        assert "top_groups" in cypher
        assert "LIMIT 5" in cypher
        assert "ORDER BY significant_genes DESC" in cypher

    def test_filters_applied(self):
        cypher, params = build_differential_expression_by_ortholog_top_groups(
            group_ids=["g1"], direction="up",
        )
        assert "r.expression_status = 'significant_up'" in cypher


class TestBuildDifferentialExpressionByOrthologTopExperiments:
    """Tests for build_differential_expression_by_ortholog_top_experiments."""

    def test_returns_top_experiments(self):
        cypher, params = build_differential_expression_by_ortholog_top_experiments(
            group_ids=["g1"],
        )
        assert "top_experiments" in cypher
        assert "LIMIT 5" in cypher

    def test_filters_applied(self):
        cypher, params = build_differential_expression_by_ortholog_top_experiments(
            group_ids=["g1"], organism_names=["MED4"],
        )
        assert "$organism_names" in cypher


class TestBuildDifferentialExpressionByOrthologResults:
    """Tests for build_differential_expression_by_ortholog_results."""

    def test_group_x_experiment_x_timepoint_rows(self):
        cypher, params = build_differential_expression_by_ortholog_results(
            group_ids=["g1"],
        )
        for key in ["group_id", "consensus_gene_name", "consensus_product",
                     "experiment_id", "treatment_type", "organism_name",
                     "coculture_partner", "timepoint", "timepoint_hours",
                     "timepoint_order", "genes_with_expression",
                     "significant_up", "significant_down", "not_significant"]:
            assert key in cypher, f"Missing RETURN key: {key}"

    def test_verbose_fields(self):
        cypher, _ = build_differential_expression_by_ortholog_results(
            group_ids=["g1"], verbose=True,
        )
        for key in ["experiment_name", "treatment", "omics_type",
                     "table_scope", "table_scope_detail"]:
            assert key in cypher, f"Missing verbose key: {key}"

    def test_verbose_false_excludes(self):
        cypher, _ = build_differential_expression_by_ortholog_results(
            group_ids=["g1"], verbose=False,
        )
        assert "experiment_name" not in cypher

    def test_direction_both_filter(self):
        cypher, _ = build_differential_expression_by_ortholog_results(
            group_ids=["g1"], direction="both",
        )
        assert (
            "r.expression_status IN ['significant_up', 'significant_down']"
            in cypher
        )

    def test_limit(self):
        cypher, params = build_differential_expression_by_ortholog_results(
            group_ids=["g1"], limit=10,
        )
        assert "$limit" in cypher
        assert params["limit"] == 10

    def test_limit_none(self):
        cypher, params = build_differential_expression_by_ortholog_results(
            group_ids=["g1"], limit=None,
        )
        assert "LIMIT" not in cypher
        assert "limit" not in params

    def test_order_by(self):
        cypher, _ = build_differential_expression_by_ortholog_results(
            group_ids=["g1"],
        )
        assert "ORDER BY" in cypher

    def test_offset_emits_skip(self):
        cypher, params = build_differential_expression_by_ortholog_results(
            group_ids=["g1"], limit=10, offset=5,
        )
        assert "SKIP $offset" in cypher
        assert params["offset"] == 5
        assert cypher.index("SKIP") < cypher.index("LIMIT")

    def test_offset_zero_no_skip(self):
        cypher, params = build_differential_expression_by_ortholog_results(
            group_ids=["g1"], limit=10, offset=0,
        )
        assert "SKIP" not in cypher
        assert "offset" not in params


class TestBuildDifferentialExpressionByOrthologMembershipCounts:
    """Tests for build_differential_expression_by_ortholog_membership_counts."""

    def test_returns_expected_keys(self):
        cypher, params = build_differential_expression_by_ortholog_membership_counts(
            group_ids=["g1"],
        )
        for key in ["group_id", "organism_name", "total_genes"]:
            assert key in cypher

    def test_organism_filter(self):
        cypher, params = build_differential_expression_by_ortholog_membership_counts(
            group_ids=["g1"], organism_names=["MED4"],
        )
        assert "$organism_names" in cypher
        assert params["organism_names"] == ["MED4"]

    def test_no_expression_edges(self):
        """Membership counts should not reference expression edges."""
        cypher, _ = build_differential_expression_by_ortholog_membership_counts(
            group_ids=["g1"],
        )
        assert "Changes_expression_of" not in cypher
        assert "Experiment" not in cypher


class TestBuildDifferentialExpressionByOrthologDiagnostics:
    """Tests for build_differential_expression_by_ortholog_diagnostics."""

    def test_none_returns_none(self):
        result = build_differential_expression_by_ortholog_diagnostics(
            group_ids=["g1"],
        )
        assert result is None

    def test_organisms_returns_queries(self):
        result = build_differential_expression_by_ortholog_diagnostics(
            group_ids=["g1"], organism_inputs=[{"input": "MED4", "names": ["Prochlorococcus MED4"]}],
        )
        assert result is not None
        assert isinstance(result, list)
        assert len(result) >= 1

    def test_experiment_ids_returns_queries(self):
        result = build_differential_expression_by_ortholog_diagnostics(
            group_ids=["g1"], experiment_ids=["EXP001"],
        )
        assert result is not None
        assert isinstance(result, list)

    def test_combined_filters_no_double_where(self):
        """Combined organisms + experiment_ids must not produce double WHERE."""
        result = build_differential_expression_by_ortholog_diagnostics(
            group_ids=["g1"],
            organism_inputs=[{"input": "MED4", "names": ["Prochlorococcus MED4"]}],
            experiment_ids=["EXP001"],
            direction="up",
        )
        assert result is not None
        for cypher, _ in result:
            # Each WHERE keyword should be followed by conditions, not another WHERE
            parts = cypher.split("WHERE")
            for i, part in enumerate(parts):
                if i == 0:
                    continue
                stripped = part.strip()
                assert not stripped.startswith("WHERE"), (
                    f"Double WHERE found in diagnostic query:\n{cypher}"
                )

    def test_direction_forwarded_to_diagnostics(self):
        """Direction filter must appear in diagnostic Cypher."""
        result = build_differential_expression_by_ortholog_diagnostics(
            group_ids=["g1"], organism_inputs=[{"input": "MED4", "names": ["Prochlorococcus MED4"]}], direction="up",
        )
        assert result is not None
        cypher, _ = result[0]
        assert "r.expression_status = 'significant_up'" in cypher

    def test_significant_only_forwarded_to_diagnostics(self):
        """significant_only filter must appear in diagnostic Cypher."""
        result = build_differential_expression_by_ortholog_diagnostics(
            group_ids=["g1"], experiment_ids=["EXP001"],
            significant_only=True,
        )
        assert result is not None
        cypher, _ = result[0]
        assert "r.expression_status <> 'not_significant'" in cypher


class TestBuildGeneResponseProfileEnvelope:
    def test_basic(self):
        cypher, params = build_gene_response_profile_envelope(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
        )
        assert "MATCH" in cypher
        assert params["locus_tags"] == ["PMM0370"]
        assert params["organism_name"] == "Prochlorococcus MED4"

    def test_returns_expected_columns(self):
        cypher, _ = build_gene_response_profile_envelope(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
        )
        for col in ["found_genes", "has_expression", "has_significant"]:
            assert col in cypher

    def test_organism_exact_match(self):
        cypher, params = build_gene_response_profile_envelope(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
        )
        assert "$organism_name" in cypher

    def test_treatment_types_filter(self):
        cypher, params = build_gene_response_profile_envelope(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
            treatment_types=["nitrogen_stress"],
        )
        assert "$treatment_types" in cypher
        assert params["treatment_types"] == ["nitrogen_stress"]

    def test_experiment_ids_filter(self):
        cypher, params = build_gene_response_profile_envelope(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
            experiment_ids=["exp1"],
        )
        assert "$experiment_ids" in cypher
        assert params["experiment_ids"] == ["exp1"]

    def test_group_by_treatment_type(self):
        cypher, _ = build_gene_response_profile_envelope(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
            group_by="treatment_type",
        )
        assert "treatment_type" in cypher

    def test_group_by_experiment(self):
        cypher, _ = build_gene_response_profile_envelope(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
            group_by="experiment",
        )
        assert ".id" in cypher

    def test_invalid_group_by_raises(self):
        with pytest.raises(ValueError, match="group_by"):
            build_gene_response_profile_envelope(
                locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
                group_by="invalid",
            )

    def test_group_totals_include_table_scopes(self):
        cypher, _ = build_gene_response_profile_envelope(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
        )
        assert "table_scopes" in cypher


class TestBuildGeneResponseProfile:
    def test_basic(self):
        cypher, params = build_gene_response_profile(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
        )
        assert "MATCH" in cypher
        assert params["locus_tags"] == ["PMM0370"]
        assert params["organism_name"] == "Prochlorococcus MED4"

    def test_returns_expected_columns(self):
        cypher, _ = build_gene_response_profile(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
        )
        for col in [
            "locus_tag", "gene_name", "product", "gene_category",
            "group_key", "experiments_tested", "experiments_up",
            "experiments_down", "timepoints_tested", "timepoints_up",
            "timepoints_down", "rank_ups", "rank_downs",
            "log2fcs_up", "log2fcs_down",
        ]:
            assert col in cypher

    def test_order_by(self):
        cypher, _ = build_gene_response_profile(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
        )
        assert "ORDER BY" in cypher
        assert "groups_responded DESC" in cypher

    def test_skip_limit(self):
        cypher, params = build_gene_response_profile(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
            limit=10, offset=5,
        )
        assert "SKIP $offset" in cypher
        assert "LIMIT $limit" in cypher
        assert params["offset"] == 5
        assert params["limit"] == 10

    def test_group_by_treatment_type(self):
        cypher, _ = build_gene_response_profile(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
            group_by="treatment_type",
        )
        assert "treatment_type" in cypher

    def test_group_by_experiment(self):
        cypher, _ = build_gene_response_profile(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
            group_by="experiment",
        )
        assert ".id AS group_key" in cypher or ".id" in cypher

    def test_treatment_types_filter(self):
        cypher, params = build_gene_response_profile(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
            treatment_types=["nitrogen_stress"],
        )
        assert "$treatment_types" in cypher
        assert params["treatment_types"] == ["nitrogen_stress"]

    def test_experiment_ids_filter(self):
        cypher, params = build_gene_response_profile(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
            experiment_ids=["exp1"],
        )
        assert "$experiment_ids" in cypher
        assert params["experiment_ids"] == ["exp1"]

    def test_invalid_group_by_raises(self):
        with pytest.raises(ValueError, match="group_by"):
            build_gene_response_profile(
                locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
                group_by="invalid",
            )

    def test_no_limit_no_skip(self):
        cypher, params = build_gene_response_profile(
            locus_tags=["PMM0370"], organism_name="Prochlorococcus MED4",
        )
        assert "SKIP" not in cypher
        assert "LIMIT" not in cypher


# ---------------------------------------------------------------------------
# ClusteringAnalysis helpers
# ---------------------------------------------------------------------------


class TestClusteringAnalysisWhere:
    """Tests for _clustering_analysis_where shared helper."""

    def test_no_filters(self):
        from multiomics_explorer.kg.queries_lib import _clustering_analysis_where
        conditions, params = _clustering_analysis_where()
        assert conditions == []
        assert params == {}

    def test_organism_filter(self):
        from multiomics_explorer.kg.queries_lib import _clustering_analysis_where
        conditions, params = _clustering_analysis_where(organism_names=["MED4"])
        assert len(conditions) == 1
        assert "organism_name" in conditions[0].lower()
        assert params["organism_names"] == ["MED4"]

    def test_cluster_type_filter(self):
        from multiomics_explorer.kg.queries_lib import _clustering_analysis_where
        conditions, params = _clustering_analysis_where(cluster_type="condition_comparison")
        assert len(conditions) == 1
        assert "$cluster_type" in conditions[0]
        assert params["cluster_type"] == "condition_comparison"

    def test_treatment_type_filter(self):
        from multiomics_explorer.kg.queries_lib import _clustering_analysis_where
        conditions, params = _clustering_analysis_where(treatment_type=["nitrogen_stress"])
        assert len(conditions) == 1
        assert "ANY(" in conditions[0]
        assert "$treatment_type" in conditions[0]
        assert params["treatment_type"] == ["nitrogen_stress"]

    def test_omics_type_filter(self):
        """omics_type filter uses toUpper(ca.omics_type) IN $omics_types — same
        fragment as _list_experiments_where's omics_type."""
        from multiomics_explorer.kg.queries_lib import _clustering_analysis_where
        conditions, params = _clustering_analysis_where(omics_type=["microarray"])
        assert len(conditions) == 1
        assert "toUpper(ca.omics_type) IN $omics_types" in conditions[0]
        assert params["omics_types"] == ["MICROARRAY"]

    def test_omics_type_filter_uppercases_multiple_values(self):
        from multiomics_explorer.kg.queries_lib import _clustering_analysis_where
        conditions, params = _clustering_analysis_where(
            omics_type=["microarray", "rnaseq"])
        assert params["omics_types"] == ["MICROARRAY", "RNASEQ"]

    def test_background_factors_filter(self):
        from multiomics_explorer.kg.queries_lib import _clustering_analysis_where
        conditions, params = _clustering_analysis_where(
            background_factors=["axenic"])
        assert len(conditions) == 1
        assert "ANY(" in conditions[0]
        assert "background_factors" in conditions[0]
        assert params["background_factors"] == ["axenic"]

    def test_treatment_and_background_case_insensitive(self):
        from multiomics_explorer.kg.queries_lib import _clustering_analysis_where
        conditions, params = _clustering_analysis_where(
            treatment_type=["Nitrogen"], background_factors=["Axenic"])
        assert "toLower(tt) IN $treatment_type" in conditions[0]
        assert "toLower(bf) IN $background_factors" in conditions[1]
        assert params["treatment_type"] == ["nitrogen"]
        assert params["background_factors"] == ["axenic"]

    def test_combined_filters(self):
        from multiomics_explorer.kg.queries_lib import _clustering_analysis_where
        conditions, params = _clustering_analysis_where(
            organism_names=["MED4"], cluster_type="condition_comparison",
            treatment_type=["nitrogen_stress"], omics_type=["MICROARRAY"],
            background_factors=["axenic"],
        )
        assert len(conditions) == 5
        assert len(params) == 5


class TestBuildListClusteringAnalysesSummary:
    """Tests for build_list_clustering_analyses_summary."""

    def test_no_search_no_filters(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses_summary
        cypher, params = build_list_clustering_analyses_summary()
        assert "ClusteringAnalysis" in cypher
        assert "total_entries" in cypher
        assert "total_matching" in cypher
        assert "by_organism" in cypher
        assert "by_cluster_type" in cypher
        assert "by_treatment_type" in cypher
        assert "by_background_factors" in cypher
        assert "by_omics_type" in cypher
        assert "WHERE" not in cypher

    def test_with_search_text(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses_summary
        cypher, params = build_list_clustering_analyses_summary(search_text="nitrogen")
        assert "clusteringAnalysisFullText" in cypher
        assert params["search_text"] == "nitrogen"
        assert "score_max" in cypher
        assert "score_median" in cypher

    def test_with_organism_filter(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses_summary
        cypher, params = build_list_clustering_analyses_summary(organism_names=["MED4"])
        assert "WHERE" in cypher
        assert params["organism_names"] == ["MED4"]

    def test_with_publication_doi_filter(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses_summary
        cypher, params = build_list_clustering_analyses_summary(
            publication_doi=["10.1038/msb4100087"])
        assert "PublicationHasClusteringAnalysis" in cypher
        assert params["publication_doi"] == ["10.1038/msb4100087"]

    def test_with_experiment_ids_filter(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses_summary
        cypher, params = build_list_clustering_analyses_summary(
            experiment_ids=["10.1038/msb4100087_n_starvation_med4"])
        assert "ExperimentHasClusteringAnalysis" in cypher
        assert params["experiment_ids"] == ["10.1038/msb4100087_n_starvation_med4"]

    def test_with_analysis_ids_filter(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses_summary
        cypher, params = build_list_clustering_analyses_summary(
            analysis_ids=["clustering_analysis:msb4100087:med4_kmeans_nstarvation"])
        assert "$analysis_ids" in cypher
        assert params["analysis_ids"] == ["clustering_analysis:msb4100087:med4_kmeans_nstarvation"]


class TestBuildListClusteringAnalyses:
    """Tests for build_list_clustering_analyses (detail builder)."""

    def test_no_search_returns_expected_columns(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses
        cypher, params = build_list_clustering_analyses()
        for col in ["analysis_id", "name", "organism_name", "cluster_method",
                     "cluster_type", "cluster_count", "total_gene_count",
                     "treatment_type", "background_factors", "omics_type"]:
            assert f"AS {col}" in cypher, f"Missing column: {col}"
        assert "score" not in cypher
        # Inline clusters via subquery
        assert "ClusteringAnalysisHasGeneCluster" in cypher

    def test_with_search_text(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses
        cypher, params = build_list_clustering_analyses(search_text="nitrogen")
        assert "clusteringAnalysisFullText" in cypher
        assert "score" in cypher
        assert params["search_text"] == "nitrogen"

    def test_verbose_adds_analysis_columns(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses
        cypher, params = build_list_clustering_analyses(verbose=True)
        for col in ["treatment", "light_condition", "experimental_context"]:
            assert f"AS {col}" in cypher, f"Missing verbose column: {col}"

    def test_verbose_false_omits_columns(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses
        cypher, params = build_list_clustering_analyses(verbose=False)
        assert "ca.treatment AS treatment" not in cypher
        assert "AS light_condition" not in cypher

    def test_verbose_adds_cluster_descriptions(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses
        cypher, params = build_list_clustering_analyses(verbose=True)
        assert "functional_description" in cypher
        assert "expression_dynamics" in cypher
        assert "temporal_pattern" in cypher

    def test_inline_clusters_compact(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses
        cypher, params = build_list_clustering_analyses(verbose=False)
        # Compact clusters: id, name, member_count
        assert "cluster_id" in cypher or "gc.id" in cypher
        assert "member_count" in cypher

    def test_experiment_ids_optional_match(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses
        cypher, params = build_list_clustering_analyses()
        # Experiment IDs should be OPTIONAL MATCH (may not exist)
        assert "OPTIONAL MATCH" in cypher
        assert "ExperimentHasClusteringAnalysis" in cypher

    def test_publication_doi_filter(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses
        cypher, params = build_list_clustering_analyses(
            publication_doi=["10.1038/msb4100087"])
        assert "PublicationHasClusteringAnalysis" in cypher
        assert params["publication_doi"] == ["10.1038/msb4100087"]

    def test_offset_emits_skip(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses
        cypher, params = build_list_clustering_analyses(limit=10, offset=5)
        assert "SKIP $offset" in cypher
        assert params["offset"] == 5

    def test_offset_zero_no_skip(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses
        cypher, params = build_list_clustering_analyses(limit=10, offset=0)
        assert "SKIP" not in cypher
        assert "offset" not in params

    def test_has_order_by(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses
        cypher, _ = build_list_clustering_analyses()
        assert "ORDER BY" in cypher


# ---------------------------------------------------------------------------
# gene_clusters_by_gene (via ClusteringAnalysis)
# ---------------------------------------------------------------------------
class TestBuildGeneClustersByGeneSummary:
    """Tests for build_gene_clusters_by_gene_summary."""

    def test_basic_structure(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene_summary
        cypher, params = build_gene_clusters_by_gene_summary(
            locus_tags=["PMM0370", "PMM0920"])
        assert "Gene_in_gene_cluster" in cypher
        assert "GeneCluster" in cypher
        assert "ClusteringAnalysisHasGeneCluster" in cypher
        assert "ClusteringAnalysis" in cypher
        assert "total_matching" in cypher
        assert "total_clusters" in cypher
        assert "not_found" in cypher or "nf" in cypher
        assert "by_analysis" in cypher
        assert params["locus_tags"] == ["PMM0370", "PMM0920"]

    def test_no_publication_has_gene_cluster(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene_summary
        cypher, _ = build_gene_clusters_by_gene_summary(
            locus_tags=["PMM0370"])
        assert "Publication_has_gene_cluster" not in cypher

    def test_with_cluster_type_filter_on_ca(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene_summary
        cypher, params = build_gene_clusters_by_gene_summary(
            locus_tags=["PMM0370"], cluster_type="stress_response")
        assert "$cluster_type" in cypher
        assert "ca.cluster_type" in cypher
        assert params["cluster_type"] == "stress_response"

    def test_with_treatment_type_filter_on_ca(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene_summary
        cypher, params = build_gene_clusters_by_gene_summary(
            locus_tags=["PMM0370"], treatment_type=["nitrogen_stress"])
        assert "$treatment_type" in cypher
        assert "ca.treatment_type" in cypher
        assert params["treatment_type"] == ["nitrogen_stress"]

    def test_with_background_factors_filter_on_ca(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene_summary
        cypher, params = build_gene_clusters_by_gene_summary(
            locus_tags=["PMM0370"], background_factors=["axenic"])
        assert "$background_factors" in cypher
        assert "ca.background_factors" in cypher
        assert params["background_factors"] == ["axenic"]

    def test_treatment_and_background_case_insensitive(self):
        from multiomics_explorer.kg.queries_lib import (
            build_gene_clusters_by_gene, build_gene_clusters_by_gene_summary)
        for builder in (build_gene_clusters_by_gene_summary,
                        build_gene_clusters_by_gene):
            cypher, params = builder(
                locus_tags=["PMM0370"], treatment_type=["Nitrogen"],
                background_factors=["Axenic"])
            assert "toLower(tt) IN $treatment_type" in cypher
            assert "toLower(bf) IN $background_factors" in cypher
            assert params["treatment_type"] == ["nitrogen"]
            assert params["background_factors"] == ["axenic"]

    def test_with_analysis_ids_filter(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene_summary
        cypher, params = build_gene_clusters_by_gene_summary(
            locus_tags=["PMM0370"],
            analysis_ids=["clustering_analysis:msb4100087:med4_kmeans"])
        assert "$analysis_ids" in cypher
        assert "ca.id IN $analysis_ids" in cypher
        assert params["analysis_ids"] == ["clustering_analysis:msb4100087:med4_kmeans"]

    def test_with_publication_doi_filter_via_ca(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene_summary
        cypher, params = build_gene_clusters_by_gene_summary(
            locus_tags=["PMM0370"],
            publication_doi=["10.1038/msb4100087"])
        assert "PublicationHasClusteringAnalysis" in cypher
        assert "Publication_has_gene_cluster" not in cypher
        assert params["publication_doi"] == ["10.1038/msb4100087"]


class TestBuildGeneClustersByGene:
    """Tests for build_gene_clusters_by_gene (detail builder)."""

    def test_returns_expected_compact_columns(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene
        cypher, params = build_gene_clusters_by_gene(
            locus_tags=["PMM0370"])
        for col in ["locus_tag", "gene_name", "cluster_id",
                     "cluster_name", "cluster_type",
                     "membership_score", "analysis_id", "analysis_name",
                     "treatment_type", "background_factors"]:
            assert f"AS {col}" in cypher, f"Missing compact column: {col}"

    def test_compact_cluster_type_from_ca(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene
        cypher, _ = build_gene_clusters_by_gene(
            locus_tags=["PMM0370"])
        assert "ca.cluster_type AS cluster_type" in cypher

    def test_no_source_paper(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene
        cypher, _ = build_gene_clusters_by_gene(
            locus_tags=["PMM0370"], verbose=True)
        assert "source_paper" not in cypher

    def test_uses_clustering_analysis_join(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene
        cypher, _ = build_gene_clusters_by_gene(
            locus_tags=["PMM0370"])
        assert "ClusteringAnalysisHasGeneCluster" in cypher
        assert "Publication_has_gene_cluster" not in cypher

    def test_verbose_adds_columns(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene
        cypher, _ = build_gene_clusters_by_gene(
            locus_tags=["PMM0370"], verbose=True)
        for col in ["cluster_functional_description",
                     "cluster_expression_dynamics",
                     "cluster_temporal_pattern",
                     "cluster_method", "member_count",
                     "treatment", "light_condition",
                     "experimental_context", "p_value"]:
            assert f"AS {col}" in cypher, f"Missing verbose column: {col}"

    def test_verbose_false_omits_verbose_columns(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene
        cypher, _ = build_gene_clusters_by_gene(
            locus_tags=["PMM0370"], verbose=False)
        assert "cluster_functional_description" not in cypher
        assert "cluster_expression_dynamics" not in cypher
        assert "cluster_method" not in cypher

    def test_analysis_ids_filter(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene
        cypher, params = build_gene_clusters_by_gene(
            locus_tags=["PMM0370"],
            analysis_ids=["clustering_analysis:msb4100087:med4_kmeans"])
        assert "ca.id IN $analysis_ids" in cypher
        assert params["analysis_ids"] == ["clustering_analysis:msb4100087:med4_kmeans"]

    def test_publication_doi_filter_via_ca(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene
        cypher, params = build_gene_clusters_by_gene(
            locus_tags=["PMM0370"],
            publication_doi=["10.1038/msb4100087"])
        assert "PublicationHasClusteringAnalysis" in cypher
        assert "Publication_has_gene_cluster" not in cypher
        assert params["publication_doi"] == ["10.1038/msb4100087"]

    def test_offset_emits_skip(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene
        cypher, params = build_gene_clusters_by_gene(
            locus_tags=["PMM0370"], limit=10, offset=5)
        assert "SKIP $offset" in cypher
        assert params["offset"] == 5

    def test_has_order_by(self):
        from multiomics_explorer.kg.queries_lib import build_gene_clusters_by_gene
        cypher, _ = build_gene_clusters_by_gene(locus_tags=["PMM0370"])
        assert "ORDER BY" in cypher


# ---------------------------------------------------------------------------
# genes_in_cluster (with analysis_id support)
# ---------------------------------------------------------------------------
class TestBuildGenesInClusterSummary:
    """Tests for build_genes_in_cluster_summary."""

    def test_basic_structure_cluster_ids(self):
        from multiomics_explorer.kg.queries_lib import build_genes_in_cluster_summary
        cypher, params = build_genes_in_cluster_summary(
            cluster_ids=["cluster:msb4100087:med4:up_n_transport"])
        assert "Gene_in_gene_cluster" in cypher
        assert "total_matching" in cypher
        assert "not_found_clusters" in cypher or "nf" in cypher
        assert params["cluster_ids"] == ["cluster:msb4100087:med4:up_n_transport"]

    def test_with_organism_filter(self):
        from multiomics_explorer.kg.queries_lib import build_genes_in_cluster_summary
        cypher, params = build_genes_in_cluster_summary(
            cluster_ids=["cluster:msb4100087:med4:up_n_transport"],
            organism_names=["MED4"])
        assert "organism" in cypher.lower()
        assert params["organism_names"] == ["MED4"]

    def test_analysis_id_mode(self):
        from multiomics_explorer.kg.queries_lib import build_genes_in_cluster_summary
        cypher, params = build_genes_in_cluster_summary(
            analysis_id="clustering_analysis:msb4100087:med4_kmeans")
        assert "ClusteringAnalysis" in cypher
        assert "ClusteringAnalysisHasGeneCluster" in cypher
        assert "$analysis_id" in cypher
        assert "analysis_name" in cypher
        assert params["analysis_id"] == "clustering_analysis:msb4100087:med4_kmeans"


class TestBuildGenesInCluster:
    """Tests for build_genes_in_cluster (detail builder)."""

    def test_returns_expected_columns(self):
        from multiomics_explorer.kg.queries_lib import build_genes_in_cluster
        cypher, _ = build_genes_in_cluster(
            cluster_ids=["cluster:msb4100087:med4:up_n_transport"])
        for col in ["locus_tag", "gene_name", "product", "gene_category",
                     "organism_name", "cluster_id", "cluster_name",
                     "membership_score"]:
            assert f"AS {col}" in cypher

    def test_verbose_renamed_columns(self):
        from multiomics_explorer.kg.queries_lib import build_genes_in_cluster
        cypher, _ = build_genes_in_cluster(
            cluster_ids=["cluster:msb4100087:med4:up_n_transport"],
            verbose=True)
        for col in ["gene_function_description", "gene_summary",
                     "p_value", "cluster_functional_description",
                     "cluster_expression_dynamics",
                     "cluster_temporal_pattern"]:
            assert f"AS {col}" in cypher, f"Missing verbose column: {col}"
        # Old column names must NOT appear
        assert "AS function_description" not in cypher
        assert "AS functional_description" not in cypher.replace(
            "cluster_functional_description", "")
        assert "AS expression_dynamics" not in cypher.replace(
            "cluster_expression_dynamics", "")

    def test_analysis_id_mode(self):
        from multiomics_explorer.kg.queries_lib import build_genes_in_cluster
        cypher, params = build_genes_in_cluster(
            analysis_id="clustering_analysis:msb4100087:med4_kmeans")
        assert "ClusteringAnalysis" in cypher
        assert "ClusteringAnalysisHasGeneCluster" in cypher
        assert "$analysis_id" in cypher
        assert params["analysis_id"] == "clustering_analysis:msb4100087:med4_kmeans"

    def test_has_order_by(self):
        from multiomics_explorer.kg.queries_lib import build_genes_in_cluster
        cypher, _ = build_genes_in_cluster(
            cluster_ids=["cluster:msb4100087:med4:up_n_transport"])
        assert "ORDER BY" in cypher

    def test_offset_emits_skip(self):
        from multiomics_explorer.kg.queries_lib import build_genes_in_cluster
        cypher, params = build_genes_in_cluster(
            cluster_ids=["cluster:msb4100087:med4:up_n_transport"],
            limit=10, offset=5)
        assert "SKIP $offset" in cypher
        assert params["offset"] == 5


class TestTreatmentTypeArrayFilter:
    """treatment_type is now an array property — filters must use ANY()."""

    def test_list_experiments_uses_any_for_treatment_type(self):
        """treatment_type is now an array — filter must use ANY()."""
        cypher, params = build_list_experiments(
            treatment_type=["coculture", "nitrogen_stress"]
        )
        assert "ANY(t IN e.treatment_type WHERE toLower(t) IN $treatment_types)" in cypher
        assert "toLower(e.treatment_type) IN" not in cypher
        assert params["treatment_types"] == ["coculture", "nitrogen_stress"]

    def test_list_experiments_summary_uses_any_for_treatment_type(self):
        cypher, params = build_list_experiments_summary(
            treatment_type=["coculture"]
        )
        assert "ANY(t IN e.treatment_type WHERE toLower(t) IN $treatment_types)" in cypher
        assert params["treatment_types"] == ["coculture"]

    def test_gene_response_profile_uses_any_for_treatment_types(self):
        """gene_response_profile filter must also use ANY() for array treatment_type."""
        cypher, params = build_gene_response_profile(
            locus_tags=["PMM0001"],
            organism_name="Prochlorococcus MED4",
            treatment_types=["nitrogen_stress"],
        )
        assert "ANY(t IN e.treatment_type WHERE toLower(t) IN $treatment_types)" in cypher
        assert params["treatment_types"] == ["nitrogen_stress"]

    def test_list_experiments_summary_flattens_treatment_type(self):
        """Summary must flatten array treatment_type before frequencies."""
        cypher, _ = build_list_experiments_summary()
        assert "apoc.coll.flatten(collect(coalesce(e.treatment_type, [])))" in cypher
        assert "collect(e.treatment_type) AS tts" not in cypher

    def test_de_by_gene_summary_flattens_treatment_type(self):
        """DE summary must flatten array treatment_type."""
        cypher, _ = build_differential_expression_by_gene_summary_global()
        assert "apoc.coll.flatten(collect(coalesce(e.treatment_type, [])))" in cypher

    def test_de_by_ortholog_summary_flattens_treatment_type(self):
        """DE by ortholog summary must flatten array treatment_type."""
        cypher, _ = build_differential_expression_by_ortholog_summary_global(
            group_ids=["OG_test"],
        )
        assert "apoc.coll.flatten(" in cypher
        assert "rows_by_treatment_type" in cypher

    def test_gene_response_profile_group_by_treatment_type_unwinds(self):
        """group_by=treatment_type must UNWIND array to produce one row per value."""
        cypher, _ = build_gene_response_profile(
            locus_tags=["PMM0001"],
            organism_name="Prochlorococcus MED4",
            group_by="treatment_type",
        )
        assert "UNWIND" in cypher
        assert "_tt AS group_key" in cypher

    def test_gene_response_profile_group_by_experiment_no_unwind(self):
        """group_by=experiment should NOT add UNWIND."""
        cypher, _ = build_gene_response_profile(
            locus_tags=["PMM0001"],
            organism_name="Prochlorococcus MED4",
            group_by="experiment",
        )
        assert "UNWIND" not in cypher
        assert "e.id AS group_key" in cypher

    def test_gene_response_profile_envelope_unwinds_for_treatment_type(self):
        """Envelope query should UNWIND for treatment_type group_by."""
        cypher, _ = build_gene_response_profile_envelope(
            locus_tags=["PMM0001"],
            organism_name="Prochlorococcus MED4",
            group_by="treatment_type",
        )
        assert "UNWIND" in cypher
        assert "_tt AS group_key" in cypher


class TestBackgroundFactors:
    """Tests for background_factors filter, return, and aggregation across builders."""

    def test_list_experiments_returns_background_factors(self):
        cypher, _ = build_list_experiments()
        assert "background_factors" in cypher

    def test_list_experiments_filter(self):
        cypher, params = build_list_experiments(background_factors=["axenic"])
        assert "ANY(bf IN coalesce(e.background_factors, []) WHERE toLower(bf) IN $background_factors)" in cypher
        assert params["background_factors"] == ["axenic"]

    def test_list_experiments_summary_has_by_background_factors(self):
        cypher, _ = build_list_experiments_summary()
        assert "by_background_factors" in cypher

    def test_list_organisms_returns_background_factors(self):
        cypher, _ = build_list_organisms()
        assert "background_factors" in cypher

    def test_list_publications_returns_background_factors(self):
        cypher, _ = build_list_publications()
        assert "background_factors" in cypher

    def test_list_publications_search_returns_background_factors(self):
        cypher, _ = build_list_publications(search_text="light")
        assert "background_factors" in cypher

    def test_list_clustering_analyses_returns_background_factors(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses
        cypher, _ = build_list_clustering_analyses()
        assert "background_factors" in cypher

    def test_list_clustering_analyses_summary_has_by_background_factors(self):
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses_summary
        cypher, _ = build_list_clustering_analyses_summary()
        assert "by_background_factors" in cypher

    def test_differential_expression_by_gene_verbose_has_background_factors(self):
        cypher, _ = build_differential_expression_by_gene(verbose=True)
        assert "background_factors" in cypher

    def test_differential_expression_by_gene_compact_no_background_factors(self):
        cypher, _ = build_differential_expression_by_gene(verbose=False)
        assert "background_factors" not in cypher

    def test_differential_expression_by_gene_summary_by_experiment_has_background_factors(self):
        cypher, _ = build_differential_expression_by_gene_summary_by_experiment()
        assert "background_factors" in cypher

    def test_differential_expression_by_ortholog_top_experiments_has_background_factors(self):
        cypher, _ = build_differential_expression_by_ortholog_top_experiments(
            group_ids=["OG_1"]
        )
        assert "background_factors" in cypher

    def test_differential_expression_by_ortholog_results_has_background_factors(self):
        cypher, _ = build_differential_expression_by_ortholog_results(
            group_ids=["OG_1"]
        )
        assert "background_factors" in cypher


class TestGrowthPhases:
    """Tests for growth_phases filter, return, and aggregation across builders."""

    # --- Publications ---

    def test_list_publications_returns_growth_phases(self):
        """Returns growth_phases column."""
        cypher, _ = build_list_publications()
        assert "growth_phases" in cypher

    def test_list_publications_search_returns_growth_phases(self):
        """search_text variant also returns growth_phases."""
        cypher, _ = build_list_publications(search_text="light")
        assert "growth_phases" in cypher

    def test_list_publications_growth_phases_filter(self):
        """growth_phases filter adds ANY-match condition."""
        cypher, params = build_list_publications(growth_phases=["exponential"])
        assert "growth_phases" in cypher
        assert "growth_phases" in params

    def test_list_publications_growth_phases_filter_cypher(self):
        """growth_phases filter uses ANY on coalesce(p.growth_phases, []) with a
        lowercased IN — same fragment as _list_experiments_where's
        growth_phases."""
        cypher, params = build_list_publications(growth_phases=["exponential"])
        assert "ANY(gp IN coalesce(p.growth_phases, [])" in cypher
        assert "toLower(gp) IN $growth_phases" in cypher
        assert params["growth_phases"] == ["exponential"]

    def test_list_publications_growth_phases_none_no_filter(self):
        """growth_phases=None does not add filter."""
        cypher, _ = build_list_publications(growth_phases=None)
        assert "$growth_phases" not in cypher

    def test_list_publications_summary_accepts_growth_phases(self):
        """Summary builder threads growth_phases through to where clause."""
        cypher, params = build_list_publications_summary(growth_phases=["exponential"])
        assert "growth_phases" in cypher
        assert params["growth_phases"] == ["exponential"]

    # --- Organisms ---

    def test_list_organisms_returns_growth_phases(self):
        """Returns growth_phases column."""
        cypher, _ = build_list_organisms()
        assert "growth_phases" in cypher

    # --- Clustering ---

    def test_list_clustering_analyses_returns_growth_phases(self):
        """Returns growth_phases column."""
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses
        cypher, _ = build_list_clustering_analyses()
        assert "growth_phases" in cypher

    def test_list_clustering_analyses_growth_phases_filter(self):
        """growth_phases filter adds ANY-match condition."""
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses
        cypher, params = build_list_clustering_analyses(growth_phases=["diel"])
        assert "growth_phases" in cypher
        assert "growth_phases" in params

    def test_list_clustering_analyses_growth_phases_filter_cypher(self):
        """growth_phases filter uses ANY on coalesce(ca.growth_phases, []) with lowercased list."""
        from multiomics_explorer.kg.queries_lib import _clustering_analysis_where
        conditions, params = _clustering_analysis_where(growth_phases=["Diel", "Exponential"])
        assert any("growth_phases" in c for c in conditions)
        assert params["growth_phases"] == ["diel", "exponential"]

    def test_list_clustering_analyses_growth_phases_none_no_filter(self):
        """growth_phases=None does not add filter."""
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses
        cypher, _ = build_list_clustering_analyses(growth_phases=None)
        assert "$growth_phases" not in cypher

    def test_list_clustering_analyses_summary_returns_by_growth_phase(self):
        """Summary includes by_growth_phase breakdown."""
        from multiomics_explorer.kg.queries_lib import build_list_clustering_analyses_summary
        cypher, _ = build_list_clustering_analyses_summary()
        assert "by_growth_phase" in cypher

    # --- list_filter_values: growth_phase ---

    def test_build_list_growth_phases(self):
        """build_list_growth_phases returns phase and experiment_count."""
        cypher, params = build_list_growth_phases()
        assert "r.growth_phase" in cypher
        assert "experiment_count" in cypher
        assert params == {}


# ---------------------------------------------------------------------------
# Constants sanity checks
# ---------------------------------------------------------------------------


def test_all_ontologies_matches_config_keys():
    assert set(ALL_ONTOLOGIES) == set(ONTOLOGY_CONFIG.keys())
    assert ALL_ONTOLOGIES == [
        "go_bp", "go_mf", "go_cc", "ec", "kegg",
        "cog_category", "cyanorak_role", "tigr_role", "pfam",
        "brite", "tcdb", "cazy",
        "subcellular_localization", "signal_peptide_type",
        "interpro", "ncbifam", "merops",
        "kegg_module",  # appended, never inserted (kegg-module-ontology spec)
    ]


def test_go_ontologies_subset_of_all():
    assert GO_ONTOLOGIES <= set(ALL_ONTOLOGIES)
    assert GO_ONTOLOGIES == {"go_bp", "go_mf", "go_cc"}


# ---------------------------------------------------------------------------
# build_ontology_landscape
# ---------------------------------------------------------------------------


class TestBuildOntologyLandscape:
    def test_non_verbose_returns_stats_columns_only(self):
        cypher, params = build_ontology_landscape(
            ontology="cyanorak_role", organism_name="Prochlorococcus MED4",
        )
        assert params == {
            "org": "Prochlorococcus MED4",
            "min_gene_set_size": 5,
            "max_gene_set_size": 500,
        }
        # RETURN columns
        for col in [
            "level", "n_terms_with_genes", "n_genes_at_level",
            "min_genes_per_term", "q1_genes_per_term",
            "median_genes_per_term", "q3_genes_per_term",
            "max_genes_per_term", "n_best_effort",
        ]:
            assert col in cypher, f"missing RETURN column: {col}"
        # Not verbose → no example_terms
        assert "example_terms" not in cypher
        assert "ORDER BY n_g_per_term DESC" not in cypher
        assert "ORDER BY level" in cypher
        # Filter clause present
        assert "$min_gene_set_size" in cypher
        assert "$max_gene_set_size" in cypher

    def test_uses_ontology_config_edge_and_label(self):
        cypher, _ = build_ontology_landscape(
            ontology="go_bp", organism_name="Prochlorococcus MED4",
        )
        assert ":Gene_involved_in_biological_process" in cypher
        assert ":BiologicalProcess" in cypher
        assert "Biological_process_is_a_biological_process" in cypher
        assert "Biological_process_part_of_biological_process" in cypher

    def test_flat_ontology_omits_hierarchy_walk(self):
        """cog_category has empty hierarchy_rels — only one MATCH."""
        cypher, _ = build_ontology_landscape(
            ontology="cog_category", organism_name="Prochlorococcus MED4",
        )
        # No hierarchy-walk MATCH (the second MATCH line is absent)
        assert cypher.count("MATCH") == 1
        assert "*0.." not in cypher

    def test_pfam_walks_cross_label_hierarchy_via_helper(self):
        """pfam is 2-level: Pfam leaf (level=1) + PfamClan parent (level=0).

        Post-helper refactor, landscape walks Pfam_in_pfam_clan *0..1 so
        stats surface both levels.
        """
        cypher, _ = build_ontology_landscape(
            ontology="pfam", organism_name="Prochlorococcus MED4",
        )
        assert ":Gene_has_pfam" in cypher
        assert "(leaf:Pfam)" in cypher
        assert "Pfam_in_pfam_clan*0..1" in cypher
        assert "(t:Pfam OR t:PfamClan)" in cypher

    def test_invalid_ontology_raises(self):
        with pytest.raises(ValueError, match="Invalid ontology"):
            build_ontology_landscape(
                ontology="NOT_REAL", organism_name="Prochlorococcus MED4",
            )

    def test_brite_uses_2hop_bridge(self):
        cypher, _ = build_ontology_landscape(
            ontology="brite", organism_name="Prochlorococcus MED4",
        )
        # 2-hop bind
        assert ":Gene_has_kegg_ko" in cypher
        assert ":KeggTerm" in cypher
        assert ":Kegg_term_in_brite_category" in cypher
        assert "(leaf:BriteCategory)" in cypher
        # Hierarchy walk
        assert "Brite_category_is_a_brite_category*0.." in cypher
        assert "(t:BriteCategory)" in cypher
        # Two MATCH clauses (bind + walk)
        assert cypher.count("MATCH") == 2

    def test_verbose_adds_example_terms_and_pre_sort(self):
        cypher, _ = build_ontology_landscape(
            ontology="go_bp", organism_name="Prochlorococcus MED4",
            verbose=True,
        )
        assert "ORDER BY n_g_per_term DESC" in cypher
        assert "[0..3] AS example_terms" in cypher
        assert "example_terms" in cypher.split("RETURN", 1)[1]  # in RETURN

    def test_returns_tree_columns(self):
        cypher, _ = build_ontology_landscape(
            ontology="brite", organism_name="Test Org",
        )
        assert "t.tree AS tree" in cypher
        assert "t.tree_code AS tree_code" in cypher

    def test_groups_by_tree(self):
        cypher, _ = build_ontology_landscape(
            ontology="brite", organism_name="Test Org",
        )
        # Tree should be in grouping WITH clause
        assert "tree" in cypher

    def test_tree_filter(self):
        cypher, params = build_ontology_landscape(
            ontology="brite", organism_name="Test Org",
            tree="transporters",
        )
        assert "t.tree = $tree" in cypher
        assert params["tree"] == "transporters"

    def test_tree_non_brite_raises(self):
        with pytest.raises(ValueError, match="tree filter is only valid"):
            build_ontology_landscape(
                ontology="go_bp", organism_name="Test Org",
                tree="transporters",
            )

    def test_tcdb_uses_label_and_edge(self):
        cypher, _ = build_ontology_landscape(
            ontology="tcdb", organism_name="Prochlorococcus MED4",
        )
        assert ":Gene_has_tcdb_family" in cypher
        assert ":TcdbFamily" in cypher
        assert "Tcdb_family_is_a_tcdb_family" in cypher

    def test_cazy_uses_label_and_edge(self):
        cypher, _ = build_ontology_landscape(
            ontology="cazy", organism_name="Prochlorococcus MED4",
        )
        assert ":Gene_has_cazy_family" in cypher
        assert ":CazyFamily" in cypher
        assert "Cazy_family_is_a_cazy_family" in cypher

    def test_tcdb_tree_filter_raises(self):
        with pytest.raises(ValueError, match="tree filter is only valid"):
            build_ontology_landscape(
                ontology="tcdb", organism_name="Test Org",
                tree="transporters",
            )

    def test_cazy_tree_filter_raises(self):
        with pytest.raises(ValueError, match="tree filter is only valid"):
            build_ontology_landscape(
                ontology="cazy", organism_name="Test Org",
                tree="Enzymes",
            )


# ---------------------------------------------------------------------------
# build_ontology_max_level (Task 4, llm-review 2b.1)
# ---------------------------------------------------------------------------


class TestBuildOntologyMaxLevel:
    def test_returns_max_level_query_for_label(self):
        cypher, params = build_ontology_max_level("kegg")
        assert params == {}
        assert "MATCH (t:`KeggTerm`)" in cypher
        assert "RETURN max(t.level) AS max_level" in cypher

    def test_uses_ontology_config_label(self):
        for ontology, cfg in ONTOLOGY_CONFIG.items():
            cypher, params = build_ontology_max_level(ontology)
            assert f"`{cfg['label']}`" in cypher
            assert params == {}

    def test_flat_ontology_same_shape(self):
        """Flat ontologies (no hierarchy_rels) use the same query — max_level
        resolves to null/0 at read time, not a different Cypher shape."""
        cypher, _ = build_ontology_max_level("cog_category")
        assert "MATCH (t:`CogFunctionalCategory`)" in cypher


# ---------------------------------------------------------------------------
# build_ontology_expcov
# ---------------------------------------------------------------------------


class TestBuildOntologyExpcov:
    def test_returns_per_eid_level_coverage(self):
        cypher, params = build_ontology_expcov(
            ontology="cyanorak_role",
            organism_name="Prochlorococcus MED4",
            experiment_ids=["e1", "e2"],
        )
        assert params == {
            "org": "Prochlorococcus MED4",
            "experiment_ids": ["e1", "e2"],
            "min_gene_set_size": 5,
            "max_gene_set_size": 500,
        }
        assert "UNWIND $experiment_ids AS eid" in cypher
        assert "Changes_expression_of" in cypher
        for col in ["eid", "n_total", "level", "n_at_level"]:
            assert col in cypher
        assert "ORDER BY eid, level" in cypher
        # Filter clause present (same filter as Q_landscape for consistency)
        assert "$min_gene_set_size" in cypher
        assert "$max_gene_set_size" in cypher

    def test_flat_ontology_omits_hierarchy_walk(self):
        cypher, _ = build_ontology_expcov(
            ontology="cog_category",
            organism_name="Prochlorococcus MED4",
            experiment_ids=["e1"],
        )
        assert "*0.." not in cypher

    def test_invalid_ontology_raises(self):
        with pytest.raises(ValueError, match="Invalid ontology"):
            build_ontology_expcov(
                ontology="bogus",
                organism_name="Prochlorococcus MED4",
                experiment_ids=["e1"],
            )

    def test_brite_uses_2hop_bridge(self):
        cypher, _ = build_ontology_expcov(
            ontology="brite",
            organism_name="Prochlorococcus MED4",
            experiment_ids=["e1"],
        )
        assert ":Gene_has_kegg_ko" in cypher
        assert ":Kegg_term_in_brite_category" in cypher
        assert "(leaf:BriteCategory)" in cypher
        assert "Brite_category_is_a_brite_category*0.." in cypher

    def test_asserts_when_hierarchy_walk_prefix_changes(self, monkeypatch):
        from multiomics_explorer.kg import queries_lib

        monkeypatch.setattr(
            queries_lib, "_hierarchy_walk",
            lambda *a, **kw: {"bind_up": "MATCH (g:Gene)", "walk_up": ""},
        )
        with pytest.raises(AssertionError, match="_hierarchy_walk bind_up format"):
            build_ontology_expcov(
                ontology="pfam",
                organism_name="MED4",
                experiment_ids=["e1"],
            )


# ---------------------------------------------------------------------------
# build_ontology_experiment_check
# ---------------------------------------------------------------------------


class TestBuildOntologyExperimentCheck:
    def test_returns_exists_and_exp_organism_per_eid(self):
        cypher, params = build_ontology_experiment_check(
            experiment_ids=["a", "b"],
        )
        assert params == {"experiment_ids": ["a", "b"]}
        assert "UNWIND $experiment_ids AS eid" in cypher
        assert "OPTIONAL MATCH (e:Experiment {id: eid})" in cypher
        for col in ["eid", "exists", "exp_organism"]:
            assert col in cypher


# ---------------------------------------------------------------------------
# build_ontology_organism_gene_count
# ---------------------------------------------------------------------------


class TestBuildOntologyOrganismGeneCount:
    def test_returns_single_count(self):
        cypher, params = build_ontology_organism_gene_count(
            organism_name="Prochlorococcus MED4",
        )
        assert params == {"org": "Prochlorococcus MED4"}
        assert "MATCH (g:Gene {organism_name:$org})" in cypher
        assert "count(g)" in cypher
        assert "AS total_genes" in cypher


# ---------------------------------------------------------------------------
# TestDEGrowthPhases
# ---------------------------------------------------------------------------


class TestDEGrowthPhases:
    """growth_phase integration across DE builders."""

    def test_de_by_gene_growth_phases_filter(self):
        """Edge-level growth_phases filter on r.growth_phase."""
        cypher, params = build_differential_expression_by_gene(
            organism_names=["MED4"], growth_phases=["exponential"]
        )
        assert "r.growth_phase" in cypher
        assert params["growth_phases"] == ["exponential"]

    def test_de_by_gene_returns_growth_phase(self):
        """Returns growth_phase column from edge."""
        cypher, _ = build_differential_expression_by_gene(organism_names=["MED4"])
        assert "r.growth_phase AS growth_phase" in cypher

    def test_de_by_gene_summary_global_rows_by_growth_phase(self):
        """Summary includes rows_by_growth_phase."""
        cypher, _ = build_differential_expression_by_gene_summary_global(
            organism_names=["MED4"]
        )
        assert "rows_by_growth_phase" in cypher

    def test_de_by_gene_summary_by_experiment_growth_phase(self):
        """Per-experiment summary includes growth_phase at timepoint level."""
        cypher, _ = build_differential_expression_by_gene_summary_by_experiment(
            organism_names=["MED4"]
        )
        assert "growth_phase" in cypher

    def test_de_by_ortholog_growth_phases_filter(self):
        """Edge-level growth_phases filter in ortholog DE."""
        cypher, params = build_differential_expression_by_ortholog_results(
            group_ids=["OG1"], growth_phases=["diel"]
        )
        assert "r.growth_phase" in cypher
        assert params["growth_phases"] == ["diel"]

    def test_de_by_ortholog_results_returns_growth_phase(self):
        """Ortholog results include growth_phase column."""
        cypher, _ = build_differential_expression_by_ortholog_results(
            group_ids=["OG1"]
        )
        assert "growth_phase" in cypher

    def test_de_by_ortholog_summary_global_rows_by_growth_phase(self):
        """Ortholog summary includes rows_by_growth_phase."""
        cypher, _ = build_differential_expression_by_ortholog_summary_global(
            group_ids=["OG1"]
        )
        assert "rows_by_growth_phase" in cypher


class TestDETreatmentBackgroundFilters:
    """treatment_type / background_factors filters across DE builders (2b.6a).

    Same Cypher fragments as _list_experiments_where /
    _gene_response_profile_where: ANY over the experiment's array property,
    lowercased on both sides; background_factors null-safe via coalesce.
    """

    # --- shared WHERE helpers ---

    def test_de_by_gene_where_treatment_type_fragment(self):
        from multiomics_explorer.kg.queries_lib import (
            _differential_expression_where,
        )
        conditions, params = _differential_expression_where(
            treatment_type=["Diel", "DARKNESS"]
        )
        assert len(conditions) == 1
        assert (
            "ANY(t IN e.treatment_type WHERE toLower(t) IN $treatment_types)"
            in conditions[0]
        )
        assert params == {"treatment_types": ["diel", "darkness"]}

    def test_de_by_gene_where_background_factors_fragment(self):
        from multiomics_explorer.kg.queries_lib import (
            _differential_expression_where,
        )
        conditions, params = _differential_expression_where(
            background_factors=["Axenic"]
        )
        assert len(conditions) == 1
        assert "ANY(bf IN coalesce(e.background_factors, [])" in conditions[0]
        assert "toLower(bf) IN $background_factors" in conditions[0]
        assert params == {"background_factors": ["axenic"]}

    def test_de_by_ortholog_where_treatment_type_fragment(self):
        from multiomics_explorer.kg.queries_lib import (
            _differential_expression_by_ortholog_where,
        )
        conditions, params = _differential_expression_by_ortholog_where(
            treatment_type=["Diel"]
        )
        assert len(conditions) == 1
        assert (
            "ANY(t IN e.treatment_type WHERE toLower(t) IN $treatment_types)"
            in conditions[0]
        )
        assert params == {"treatment_types": ["diel"]}

    def test_de_by_ortholog_where_background_factors_fragment(self):
        from multiomics_explorer.kg.queries_lib import (
            _differential_expression_by_ortholog_where,
        )
        conditions, params = _differential_expression_by_ortholog_where(
            background_factors=["Axenic"]
        )
        assert len(conditions) == 1
        assert "ANY(bf IN coalesce(e.background_factors, [])" in conditions[0]
        assert params == {"background_factors": ["axenic"]}

    # --- by-gene builders thread both filters ---

    def test_de_by_gene_detail_treatment_type_filter(self):
        cypher, params = build_differential_expression_by_gene(
            organism_names=["MED4"], treatment_type=["diel"]
        )
        assert "toLower(t) IN $treatment_types" in cypher
        assert params["treatment_types"] == ["diel"]

    def test_de_by_gene_detail_background_factors_filter(self):
        cypher, params = build_differential_expression_by_gene(
            organism_names=["MED4"], background_factors=["axenic"]
        )
        assert "toLower(bf) IN $background_factors" in cypher
        assert params["background_factors"] == ["axenic"]

    def test_de_by_gene_detail_none_no_filter(self):
        cypher, _ = build_differential_expression_by_gene(organism_names=["MED4"])
        assert "$treatment_types" not in cypher
        assert "$background_factors" not in cypher

    def test_de_by_gene_summary_global_threads_filters(self):
        cypher, params = build_differential_expression_by_gene_summary_global(
            treatment_type=["diel"], background_factors=["axenic"]
        )
        assert "toLower(t) IN $treatment_types" in cypher
        assert "toLower(bf) IN $background_factors" in cypher
        assert params["treatment_types"] == ["diel"]
        assert params["background_factors"] == ["axenic"]

    def test_de_by_gene_summary_by_experiment_threads_filters(self):
        cypher, params = (
            build_differential_expression_by_gene_summary_by_experiment(
                treatment_type=["diel"], background_factors=["axenic"]
            )
        )
        assert "toLower(t) IN $treatment_types" in cypher
        assert "toLower(bf) IN $background_factors" in cypher

    def test_de_by_gene_summary_diagnostics_threads_filters(self):
        """Batch diagnostics apply the filters in the filtered edge count but
        NOT in the edge-existence (edge_count_any) check — a treatment_type
        mismatch must land genes in filtered_out, never no_expression."""
        cypher, params = (
            build_differential_expression_by_gene_summary_diagnostics(
                locus_tags=["PMM0001"], treatment_type=["diel"]
            )
        )
        assert params["treatment_types"] == ["diel"]
        # where_block_no_lt is spliced twice (filtered edge count + category
        # rollup); the edge_count_any block must stay structural-only.
        assert cypher.count("toLower(t) IN $treatment_types") == 2

    def test_de_by_gene_experiment_diagnostics_threads_filters(self):
        from multiomics_explorer.kg.queries_lib import (
            build_differential_expression_by_gene_experiment_diagnostics,
        )
        cypher, params = (
            build_differential_expression_by_gene_experiment_diagnostics(
                experiment_ids=["exp1"],
                treatment_type=["diel"],
                background_factors=["axenic"],
            )
        )
        assert "toLower(t) IN $treatment_types" in cypher
        assert "toLower(bf) IN $background_factors" in cypher
        assert params["treatment_types"] == ["diel"]
        assert params["background_factors"] == ["axenic"]

    # --- by-ortholog builders thread both filters ---

    def test_de_by_ortholog_results_treatment_type_filter(self):
        cypher, params = build_differential_expression_by_ortholog_results(
            group_ids=["OG1"], treatment_type=["diel"]
        )
        assert "toLower(t) IN $treatment_types" in cypher
        assert params["treatment_types"] == ["diel"]

    def test_de_by_ortholog_results_background_factors_filter(self):
        cypher, params = build_differential_expression_by_ortholog_results(
            group_ids=["OG1"], background_factors=["axenic"]
        )
        assert "toLower(bf) IN $background_factors" in cypher
        assert params["background_factors"] == ["axenic"]

    def test_de_by_ortholog_summary_global_threads_filters(self):
        cypher, params = build_differential_expression_by_ortholog_summary_global(
            group_ids=["OG1"], treatment_type=["diel"],
            background_factors=["axenic"],
        )
        assert "toLower(t) IN $treatment_types" in cypher
        assert "toLower(bf) IN $background_factors" in cypher

    def test_de_by_ortholog_top_groups_threads_filters(self):
        cypher, params = build_differential_expression_by_ortholog_top_groups(
            group_ids=["OG1"], treatment_type=["diel"],
            background_factors=["axenic"],
        )
        assert "toLower(t) IN $treatment_types" in cypher
        assert "toLower(bf) IN $background_factors" in cypher

    def test_de_by_ortholog_top_experiments_threads_filters(self):
        cypher, params = build_differential_expression_by_ortholog_top_experiments(
            group_ids=["OG1"], treatment_type=["diel"],
            background_factors=["axenic"],
        )
        assert "toLower(t) IN $treatment_types" in cypher
        assert "toLower(bf) IN $background_factors" in cypher

    def test_de_by_ortholog_diagnostics_threads_filters(self):
        queries = build_differential_expression_by_ortholog_diagnostics(
            group_ids=["OG1"], organism_inputs=[{"input": "MED4", "names": ["Prochlorococcus MED4"]}], experiment_ids=["exp1"],
            treatment_type=["diel"], background_factors=["axenic"],
        )
        assert queries is not None and len(queries) == 2
        for cypher, params in queries:
            assert "toLower(t) IN $treatment_types" in cypher
            assert "toLower(bf) IN $background_factors" in cypher
            assert params["treatment_types"] == ["diel"]
            assert params["background_factors"] == ["axenic"]


class TestListDerivedMetricsWhere:
    """Tests for the shared WHERE-clause helper."""

    def test_no_filters_returns_empty(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where()
        assert conditions == []
        assert params == {}

    def test_organism_space_split_contains(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where(organism_names=["MED4"])
        assert len(conditions) == 1
        assert "IN $organism_names" in conditions[0]
        assert "dm.organism_name IN $organism_names" in conditions[0]
        assert params == {"organism_names": ["MED4"]}

    def test_metric_types_list(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where(
            metric_types=["damping_ratio", "peak_time_protein_h"])
        assert conditions == ["dm.metric_type IN $metric_types"]
        assert params == {"metric_types": ["damping_ratio", "peak_time_protein_h"]}

    def test_value_kind(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where(value_kind="numeric")
        assert conditions == ["dm.value_kind = $value_kind"]
        assert params == {"value_kind": "numeric"}

    def test_compartment(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where(compartment="whole_cell")
        assert conditions == ["dm.compartment = $compartment"]
        assert params == {"compartment": "whole_cell"}

    def test_omics_type_upper(self):
        """omics_type filter uses toUpper(dm.omics_type) IN $omics_type_upper —
        same fragment as _list_experiments_where's omics_type."""
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where(omics_type=["rnaseq"])
        assert conditions == ["toUpper(dm.omics_type) IN $omics_type_upper"]
        assert params == {"omics_type_upper": ["RNASEQ"]}

    def test_omics_type_upper_multiple_values(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where(
            omics_type=["rnaseq", "proteome"])
        assert params == {"omics_type_upper": ["RNASEQ", "PROTEOME"]}

    def test_treatment_type_any_lowered(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where(treatment_type=["Diel", "DARKNESS"])
        assert len(conditions) == 1
        assert "ANY(t IN coalesce(dm.treatment_type, [])" in conditions[0]
        assert "toLower(t) IN $treatment_types_lower" in conditions[0]
        assert params == {"treatment_types_lower": ["diel", "darkness"]}

    def test_background_factors_any_lowered_null_safe(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where(background_factors=["Axenic"])
        assert len(conditions) == 1
        assert "ANY(bf IN coalesce(dm.background_factors, [])" in conditions[0]
        assert params == {"background_factors_lower": ["axenic"]}

    def test_growth_phases_any_lowered(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where(growth_phases=["Darkness"])
        assert len(conditions) == 1
        assert "ANY(gp IN coalesce(dm.growth_phases, [])" in conditions[0]
        assert params == {"growth_phases_lower": ["darkness"]}

    def test_publication_doi_list(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where(
            publication_doi=["10.1128/mSystems.00040-18"])
        assert conditions == ["dm.publication_doi IN $publication_doi"]
        assert params == {"publication_doi": ["10.1128/mSystems.00040-18"]}

    def test_experiment_ids_list(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where(experiment_ids=["exp_1"])
        assert conditions == ["dm.experiment_id IN $experiment_ids"]
        assert params == {"experiment_ids": ["exp_1"]}

    def test_derived_metric_ids_list(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where(derived_metric_ids=["dm:1", "dm:2"])
        assert conditions == ["dm.id IN $derived_metric_ids"]
        assert params == {"derived_metric_ids": ["dm:1", "dm:2"]}

    def test_rankable_true_coerces_to_string(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where(rankable=True)
        assert conditions == ["dm.rankable = $rankable_str"]
        assert params == {"rankable_str": "rankable"}

    def test_rankable_false_coerces_to_string(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where(rankable=False)
        assert conditions == ["dm.rankable = $rankable_str"]
        assert params == {"rankable_str": "not_rankable"}

    def test_has_p_value_coerces_to_string(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        _, params_true = _list_derived_metrics_where(has_p_value=True)
        _, params_false = _list_derived_metrics_where(has_p_value=False)
        assert params_true == {"has_p_value_str": "p_value"}
        assert params_false == {"has_p_value_str": "no_p_value"}

    def test_combined_filters(self):
        from multiomics_explorer.kg.queries_lib import _list_derived_metrics_where
        conditions, params = _list_derived_metrics_where(
            organism_names=["NATL2A"], value_kind="boolean", rankable=False)
        assert len(conditions) == 3
        assert params.keys() == {"organism_names", "value_kind", "rankable_str"}


class TestBuildListDerivedMetricsSummary:
    """Tests for build_list_derived_metrics_summary."""

    def test_no_filters_no_search(self):
        from multiomics_explorer.kg.queries_lib import build_list_derived_metrics_summary
        cypher, params = build_list_derived_metrics_summary()
        assert "MATCH (dm:DerivedMetric)" in cypher
        assert "CALL db.index.fulltext.queryNodes" not in cypher
        assert "WHERE" not in cypher
        assert "count(dm) AS total_matching" in cypher
        assert "apoc.coll.frequencies(organisms) AS by_organism" in cypher
        assert "apoc.coll.frequencies(value_kinds) AS by_value_kind" in cypher
        assert "apoc.coll.frequencies(metric_types) AS by_metric_type" in cypher
        assert "apoc.coll.frequencies(compartments) AS by_compartment" in cypher
        assert "apoc.coll.frequencies(omics_types) AS by_omics_type" in cypher
        assert (
            "apoc.coll.frequencies(treatment_types_flat) AS by_treatment_type"
            in cypher
        )
        assert (
            "apoc.coll.frequencies(background_factors_flat) AS by_background_factors"
            in cypher
        )
        assert (
            "apoc.coll.frequencies(growth_phases_flat) AS by_growth_phase"
            in cypher
        )
        assert "MATCH (all_dm:DerivedMetric) RETURN count(all_dm) AS total_entries" in cypher
        assert params == {}
        assert "score_max" not in cypher
        assert "score_median" not in cypher

    def test_search_text_uses_fulltext_index(self):
        from multiomics_explorer.kg.queries_lib import build_list_derived_metrics_summary
        cypher, params = build_list_derived_metrics_summary(search_text="diel")
        assert (
            "CALL db.index.fulltext.queryNodes('derivedMetricFullText', $search_text)"
            in cypher
        )
        assert "YIELD node AS dm, score" in cypher
        assert "max(score) AS score_max" in cypher
        assert "percentileDisc(score, 0.5) AS score_median" in cypher
        assert params == {"search_text": "diel"}

    def test_shares_where_clause(self):
        from multiomics_explorer.kg.queries_lib import build_list_derived_metrics_summary
        cypher, params = build_list_derived_metrics_summary(
            organism_names=["MED4"], value_kind="numeric", rankable=True)
        assert "WHERE" in cypher
        assert "dm.value_kind = $value_kind" in cypher
        assert "dm.rankable = $rankable_str" in cypher
        assert params == {
            "organism_names": ["MED4"],
            "value_kind": "numeric",
            "rankable_str": "rankable",
        }

    def test_null_safe_flatten(self):
        from multiomics_explorer.kg.queries_lib import build_list_derived_metrics_summary
        cypher, _ = build_list_derived_metrics_summary()
        # All three list-typed aggregations must tolerate null via coalesce(..., [])
        assert "apoc.coll.flatten(collect(coalesce(dm.treatment_type, [])))" in cypher
        assert "apoc.coll.flatten(collect(coalesce(dm.background_factors, [])))" in cypher
        assert "apoc.coll.flatten(collect(coalesce(dm.growth_phases, [])))" in cypher

    def test_search_text_with_filters(self):
        from multiomics_explorer.kg.queries_lib import build_list_derived_metrics_summary
        cypher, params = build_list_derived_metrics_summary(
            search_text="diel", organism_names=["MED4"], value_kind="numeric")
        # Both fulltext MATCH and WHERE present
        assert (
            "CALL db.index.fulltext.queryNodes('derivedMetricFullText', $search_text)"
            in cypher
        )
        assert "WHERE" in cypher
        assert "dm.value_kind = $value_kind" in cypher
        # WHERE clause must come AFTER the YIELD line
        assert cypher.index("YIELD node AS dm, score") < cypher.index("WHERE")
        # Score columns only when search_text — present here
        assert "score_max" in cypher
        assert "score_median" in cypher
        assert params == {"search_text": "diel", "organism_names": ["MED4"], "value_kind": "numeric"}


class TestBuildGeneDerivedMetricsSummary:
    """Unit tests for build_gene_derived_metrics_summary (no Neo4j)."""

    def test_no_filters(self):
        cypher, params = build_gene_derived_metrics_summary(
            locus_tags=["PMM1714", "PMM0001"])
        assert "UNWIND $locus_tags AS lt" in cypher
        assert "OPTIONAL MATCH (g:Gene {locus_tag: lt})" in cypher
        assert ("Derived_metric_quantifies_gene\n"
                "                    |Derived_metric_flags_gene\n"
                "                    |Derived_metric_classifies_gene") in cypher
        assert "WHERE dm IS NULL OR" not in cypher  # no DM filters
        assert params == {"locus_tags": ["PMM1714", "PMM0001"]}

    def test_metric_types_filter(self):
        cypher, params = build_gene_derived_metrics_summary(
            locus_tags=["PMM1714"], metric_types=["damping_ratio"])
        assert "WHERE dm IS NULL OR ( dm.metric_type IN $metric_types" in cypher
        assert params["metric_types"] == ["damping_ratio"]

    def test_value_kind_filter(self):
        cypher, params = build_gene_derived_metrics_summary(
            locus_tags=["PMM1714"], value_kind="numeric")
        assert "dm.value_kind = $value_kind" in cypher
        assert params["value_kind"] == "numeric"

    def test_compartment_filter(self):
        cypher, params = build_gene_derived_metrics_summary(
            locus_tags=["PMM1714"], compartment="vesicle")
        assert "dm.compartment = $compartment" in cypher
        assert params["compartment"] == "vesicle"

    def test_treatment_type_lowercased(self):
        cypher, params = build_gene_derived_metrics_summary(
            locus_tags=["PMM1714"], treatment_type=["DIEL", "Darkness"])
        assert "ANY(t IN coalesce(dm.treatment_type, [])" in cypher
        assert "toLower(t) IN $treatment_types_lower" in cypher
        assert params["treatment_types_lower"] == ["diel", "darkness"]

    def test_background_factors_lowercased(self):
        cypher, params = build_gene_derived_metrics_summary(
            locus_tags=["PMM1714"], background_factors=["AXENIC"])
        assert "ANY(bf IN coalesce(dm.background_factors, [])" in cypher
        assert "toLower(bf) IN $bfs_lower" in cypher
        assert params["bfs_lower"] == ["axenic"]

    def test_publication_doi_filter(self):
        cypher, params = build_gene_derived_metrics_summary(
            locus_tags=["PMM1714"],
            publication_doi=["10.1371/journal.pone.0043432"])
        assert "dm.publication_doi IN $publication_doi" in cypher
        assert params["publication_doi"] == ["10.1371/journal.pone.0043432"]

    def test_derived_metric_ids_filter(self):
        cypher, params = build_gene_derived_metrics_summary(
            locus_tags=["PMM1714"],
            derived_metric_ids=["derived_metric:journal.pone.0043432:..."])
        assert "dm.id IN $derived_metric_ids" in cypher

    def test_combined_filters_anded(self):
        cypher, params = build_gene_derived_metrics_summary(
            locus_tags=["PMM1714"],
            value_kind="numeric", compartment="vesicle")
        # Both conditions inside the same `dm IS NULL OR (... AND ...)` group
        assert ("dm.value_kind = $value_kind AND dm.compartment = "
                "$compartment") in cypher

    def test_optional_match_cascade(self):
        cypher, _ = build_gene_derived_metrics_summary(
            locus_tags=["PMM1714"], value_kind="numeric")
        # Cascade emits g IS NULL → not_found, dm IS NULL → not_matched
        assert ("collect(DISTINCT CASE WHEN g IS NULL THEN lt END)"
                " AS nf_raw") in cypher
        assert ("collect(DISTINCT CASE WHEN g IS NOT NULL AND dm IS NULL"
                " THEN lt END) AS nm_raw") in cypher

    def test_rows_map_includes_name(self):
        cypher, _ = build_gene_derived_metrics_summary(locus_tags=["X"])
        # Required for by_metric self-describing entries
        assert "name: dm.name" in cypher

    def test_returns_all_envelope_keys(self):
        cypher, _ = build_gene_derived_metrics_summary(locus_tags=["X"])
        for key in [
            "total_matching", "total_derived_metrics",
            "genes_with_metrics", "genes_without_metrics",
            "not_found", "not_matched",
            "by_value_kind", "by_metric_type",
            "by_metric", "by_compartment",
            "by_treatment_type", "by_background_factors", "by_publication",
        ]:
            assert key in cypher, f"missing envelope key: {key}"

    def test_by_metric_self_describing_shape(self):
        cypher, _ = build_gene_derived_metrics_summary(locus_tags=["X"])
        # by_metric carries derived_metric_id, name, metric_type, value_kind, count
        assert "[dm_id IN apoc.coll.toSet([r IN rows | r.dm_id])" in cypher
        assert "derived_metric_id: dm_id" in cypher
        assert "name: head([r IN rows WHERE r.dm_id = dm_id | r.name])" in cypher
        assert "value_kind: head([r IN rows WHERE r.dm_id = dm_id | r.vk])" in cypher

    def test_total_derived_metrics_distinct(self):
        cypher, _ = build_gene_derived_metrics_summary(locus_tags=["X"])
        assert ("size(apoc.coll.toSet([r IN rows | r.dm_id]))"
                " AS total_derived_metrics") in cypher

    def test_genes_without_metrics_arithmetic(self):
        cypher, _ = build_gene_derived_metrics_summary(locus_tags=["X"])
        assert ("size(input_tags) - size(apoc.coll.toSet([r IN rows | r.lt]))"
                "\n         - size(not_found) AS genes_without_metrics") in cypher

    def test_locus_tags_param(self):
        _, params = build_gene_derived_metrics_summary(
            locus_tags=["A", "B"])
        assert params["locus_tags"] == ["A", "B"]


class TestBuildGeneDerivedMetrics:
    """Unit tests for build_gene_derived_metrics (detail)."""

    def test_no_filters(self):
        cypher, params = build_gene_derived_metrics(locus_tags=["PMM1714"])
        assert "UNWIND $locus_tags AS lt" in cypher
        assert "MATCH (g:Gene {locus_tag: lt})" in cypher
        assert ("MATCH (dm:DerivedMetric)-"
                "[r:Derived_metric_quantifies_gene\n"
                "                          |Derived_metric_flags_gene\n"
                "                          |Derived_metric_classifies_gene]"
                "->(g)") in cypher
        assert "WHERE" not in cypher.split("RETURN")[0]  # no filters
        assert params == {"locus_tags": ["PMM1714"]}

    def test_value_is_direct_r_access(self):
        # Post-rebuild: r.value, no CASE-on-value_kind, no properties(r)
        cypher, _ = build_gene_derived_metrics(locus_tags=["X"])
        assert "r.value AS value" in cypher
        assert "CASE dm.value_kind" not in cypher
        assert "properties(r)" not in cypher

    def test_returns_compact_columns(self):
        cypher, _ = build_gene_derived_metrics(locus_tags=["X"])
        # 11 compact RETURN columns (13 Pydantic minus deferred adjusted_p_value, significant)
        for col in [
            "g.locus_tag AS locus_tag",
            "g.gene_name AS gene_name",
            "dm.id AS derived_metric_id",
            "dm.value_kind AS value_kind",
            "dm.name AS name",
            "r.value AS value",
            "dm.rankable = 'rankable' AS rankable",
            "dm.has_p_value = 'p_value' AS has_p_value",
        ]:
            assert col in cypher, f"missing compact column: {col}"

    def test_rankable_case_gates(self):
        cypher, _ = build_gene_derived_metrics(locus_tags=["X"])
        for col in ["rank_by_metric", "metric_percentile", "metric_bucket"]:
            assert (f"CASE WHEN dm.rankable = 'rankable' THEN r.{col} "
                    f"ELSE null END AS {col}") in cypher

    def test_has_p_value_columns_deferred(self):
        # adjusted_p_value, significant: declared in Pydantic; absent from Cypher
        cypher, _ = build_gene_derived_metrics(locus_tags=["X"])
        assert "AS adjusted_p_value" not in cypher
        assert "AS significant" not in cypher

    def test_p_value_deferred_in_verbose(self):
        # Same forward-compat treatment; verbose RETURN omits r.p_value today
        cypher, _ = build_gene_derived_metrics(locus_tags=["X"], verbose=True)
        assert "r.p_value" not in cypher

    def test_metric_types_filter(self):
        cypher, params = build_gene_derived_metrics(
            locus_tags=["X"], metric_types=["damping_ratio"])
        assert "WHERE dm.metric_type IN $metric_types" in cypher
        assert params["metric_types"] == ["damping_ratio"]

    def test_value_kind_filter(self):
        cypher, params = build_gene_derived_metrics(
            locus_tags=["X"], value_kind="numeric")
        assert "dm.value_kind = $value_kind" in cypher

    def test_compartment_filter(self):
        cypher, params = build_gene_derived_metrics(
            locus_tags=["X"], compartment="vesicle")
        assert "dm.compartment = $compartment" in cypher

    def test_treatment_type_lowercased(self):
        cypher, params = build_gene_derived_metrics(
            locus_tags=["X"], treatment_type=["DIEL"])
        assert "ANY(t IN coalesce(dm.treatment_type, [])" in cypher
        assert params["treatment_types_lower"] == ["diel"]

    def test_background_factors_lowercased(self):
        cypher, params = build_gene_derived_metrics(
            locus_tags=["X"], background_factors=["Axenic"])
        assert params["bfs_lower"] == ["axenic"]

    def test_publication_doi_filter(self):
        cypher, params = build_gene_derived_metrics(
            locus_tags=["X"], publication_doi=["10.X/Y"])
        assert "dm.publication_doi IN $publication_doi" in cypher

    def test_derived_metric_ids_filter(self):
        cypher, params = build_gene_derived_metrics(
            locus_tags=["X"], derived_metric_ids=["a"])
        assert "dm.id IN $derived_metric_ids" in cypher

    def test_combined_filters_anded(self):
        cypher, _ = build_gene_derived_metrics(
            locus_tags=["X"], value_kind="numeric", compartment="vesicle")
        assert ("WHERE dm.value_kind = $value_kind AND "
                "dm.compartment = $compartment") in cypher

    def test_verbose_adds_columns(self):
        cypher, _ = build_gene_derived_metrics(locus_tags=["X"], verbose=True)
        for col in [
            "dm.metric_type AS metric_type",
            "dm.field_description AS field_description",
            "dm.unit AS unit",
            "dm.compartment AS compartment",
            "coalesce(dm.treatment_type, []) AS treatment_type",
            "coalesce(dm.background_factors, []) AS background_factors",
            "dm.publication_doi AS publication_doi",
            "dm.treatment AS treatment",
            "dm.light_condition AS light_condition",
            "dm.experimental_context AS experimental_context",
        ]:
            assert col in cypher, f"missing verbose column: {col}"

    def test_allowed_categories_case_gated_in_verbose(self):
        cypher, _ = build_gene_derived_metrics(locus_tags=["X"], verbose=True)
        assert ("CASE WHEN dm.value_kind = 'categorical'\n"
                "            THEN dm.allowed_categories ELSE null END "
                "AS allowed_categories") in cypher

    def test_compact_omits_verbose_fields(self):
        cypher, _ = build_gene_derived_metrics(locus_tags=["X"], verbose=False)
        for col in ["AS metric_type", "AS field_description", "AS unit",
                    "AS allowed_categories", "AS compartment",
                    "AS treatment_type", "AS background_factors",
                    "AS publication_doi", "AS treatment",
                    "AS light_condition", "AS experimental_context"]:
            assert col not in cypher, f"{col} should be verbose-only"

    def test_order_by(self):
        cypher, _ = build_gene_derived_metrics(locus_tags=["X"])
        assert ("ORDER BY g.locus_tag ASC, dm.value_kind ASC, "
                "dm.id ASC") in cypher

    def test_limit_offset(self):
        cypher, params = build_gene_derived_metrics(
            locus_tags=["X"], limit=10, offset=5)
        assert "SKIP $offset" in cypher
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10
        assert params["offset"] == 5

    def test_no_skip_when_offset_zero(self):
        cypher, params = build_gene_derived_metrics(
            locus_tags=["X"], limit=10)
        assert "SKIP" not in cypher
        assert "offset" not in params

    def test_no_limit_when_none(self):
        cypher, params = build_gene_derived_metrics(locus_tags=["X"])
        assert "LIMIT" not in cypher
        assert "limit" not in params


class TestBuildListDerivedMetrics:
    """Tests for build_list_derived_metrics (detail)."""

    def test_no_filters_compact_columns(self):
        from multiomics_explorer.kg.queries_lib import build_list_derived_metrics
        cypher, params = build_list_derived_metrics()
        # Compact RETURN — all 18 columns present with aliases
        assert "dm.id AS derived_metric_id" in cypher
        assert "dm.name AS name" in cypher
        assert "dm.metric_type AS metric_type" in cypher
        assert "dm.value_kind AS value_kind" in cypher
        assert "dm.rankable = 'rankable' AS rankable" in cypher
        assert "dm.has_p_value = 'p_value' AS has_p_value" in cypher
        assert "dm.unit AS unit" in cypher
        assert "CASE WHEN dm.value_kind = 'categorical'" in cypher
        assert "THEN dm.allowed_categories ELSE null END AS allowed_categories" in cypher
        assert "dm.field_description AS field_description" in cypher
        assert "dm.organism_name AS organism_name" in cypher
        assert "dm.experiment_id AS experiment_id" in cypher
        assert "dm.publication_doi AS publication_doi" in cypher
        assert "dm.compartment AS compartment" in cypher
        assert "dm.omics_type AS omics_type" in cypher
        assert "coalesce(dm.treatment_type, []) AS treatment_type" in cypher
        assert "coalesce(dm.background_factors, []) AS background_factors" in cypher
        assert "dm.total_gene_count AS total_gene_count" in cypher
        assert "coalesce(dm.growth_phases, []) AS growth_phases" in cypher
        # p_value_threshold is intentionally absent (property doesn't exist)
        assert "p_value_threshold" not in cypher
        assert params == {}

    def test_order_by_default(self):
        from multiomics_explorer.kg.queries_lib import build_list_derived_metrics
        cypher, _ = build_list_derived_metrics()
        assert (
            "ORDER BY dm.organism_name ASC, dm.value_kind ASC, dm.id ASC"
            in cypher
        )

    def test_search_text_adds_score_and_sort(self):
        from multiomics_explorer.kg.queries_lib import build_list_derived_metrics
        cypher, params = build_list_derived_metrics(search_text="diel")
        assert (
            "CALL db.index.fulltext.queryNodes('derivedMetricFullText', $search_text)"
            in cypher
        )
        assert "       score" in cypher
        assert (
            "ORDER BY score DESC, dm.organism_name ASC, dm.value_kind ASC, dm.id ASC"
            in cypher
        )
        assert params == {"search_text": "diel"}

    def test_verbose_adds_three_columns(self):
        from multiomics_explorer.kg.queries_lib import build_list_derived_metrics
        cypher, _ = build_list_derived_metrics(verbose=True)
        assert "dm.treatment AS treatment" in cypher
        assert "dm.light_condition AS light_condition" in cypher
        assert "dm.experimental_context AS experimental_context" in cypher
        # p_value_threshold still NOT in Cypher — see spec §Verbose adds
        assert "p_value_threshold" not in cypher

    def test_verbose_false_omits_columns(self):
        from multiomics_explorer.kg.queries_lib import build_list_derived_metrics
        cypher, _ = build_list_derived_metrics(verbose=False)
        assert "dm.treatment AS treatment" not in cypher
        assert "dm.light_condition" not in cypher
        assert "dm.experimental_context" not in cypher

    def test_limit_and_offset(self):
        from multiomics_explorer.kg.queries_lib import build_list_derived_metrics
        cypher, params = build_list_derived_metrics(limit=5, offset=10)
        assert "SKIP $offset" in cypher
        assert "LIMIT $limit" in cypher
        assert params == {"limit": 5, "offset": 10}

    def test_limit_none_omits_clause(self):
        from multiomics_explorer.kg.queries_lib import build_list_derived_metrics
        cypher, params = build_list_derived_metrics(limit=None, offset=0)
        assert "LIMIT" not in cypher
        assert "SKIP" not in cypher
        assert params == {}

    def test_combined_filters(self):
        from multiomics_explorer.kg.queries_lib import build_list_derived_metrics
        cypher, params = build_list_derived_metrics(
            organism_names=["NATL2A"], value_kind="boolean", rankable=False, limit=10)
        assert "WHERE" in cypher
        assert "dm.value_kind = $value_kind" in cypher
        assert "dm.rankable = $rankable_str" in cypher
        assert params == {
            "organism_names": ["NATL2A"],
            "value_kind": "boolean",
            "rankable_str": "not_rankable",
            "limit": 10,
        }

    def test_allowed_categories_case_gated(self):
        """Defensive CASE-gating: allowed_categories null unless value_kind='categorical'."""
        from multiomics_explorer.kg.queries_lib import build_list_derived_metrics
        cypher, _ = build_list_derived_metrics()
        # Must use CASE, not raw dm.allowed_categories
        assert "dm.allowed_categories AS allowed_categories" not in cypher
        assert (
            "CASE WHEN dm.value_kind = 'categorical'"
            "\n            THEN dm.allowed_categories ELSE null END AS allowed_categories"
            in cypher
        )


class TestBuildDerivedMetricKindLookup:
    """Unit tests for build_derived_metric_kind_lookup (no Neo4j)."""

    def test_derived_metric_ids_only(self):
        cypher, params = build_derived_metric_kind_lookup(
            derived_metric_ids=["dm:abc", "dm:def"])
        assert "dm.id IN $derived_metric_ids" in cypher
        assert "OR" not in cypher.split("RETURN")[0]
        assert params == {"derived_metric_ids": ["dm:abc", "dm:def"]}

    def test_metric_types_only(self):
        cypher, params = build_derived_metric_kind_lookup(
            metric_types=["damping_ratio"])
        assert "dm.metric_type IN $metric_types" in cypher
        assert params == {"metric_types": ["damping_ratio"]}

    def test_both_or_joined(self):
        cypher, params = build_derived_metric_kind_lookup(
            derived_metric_ids=["dm:abc"], metric_types=["damping_ratio"])
        where_block = cypher.split("RETURN")[0]
        assert "dm.id IN $derived_metric_ids" in where_block
        assert "dm.metric_type IN $metric_types" in where_block
        assert " OR " in where_block
        assert params["derived_metric_ids"] == ["dm:abc"]
        assert params["metric_types"] == ["damping_ratio"]

    def test_no_value_kind_predicate(self):
        cypher, _ = build_derived_metric_kind_lookup(
            derived_metric_ids=["dm:abc"])
        assert "value_kind =" not in cypher

    def test_returns_expected_columns(self):
        cypher, _ = build_derived_metric_kind_lookup(
            derived_metric_ids=["dm:abc"])
        for col in [
            "dm.id AS derived_metric_id",
            "dm.metric_type AS metric_type",
            "dm.value_kind AS value_kind",
        ]:
            assert col in cypher, f"missing canonical column: {col}"


class TestBuildGenesByNumericMetricDiagnostics:
    """Unit tests for build_genes_by_numeric_metric_diagnostics (no Neo4j)."""

    def test_metric_types_filter(self):
        cypher, params = build_genes_by_numeric_metric_diagnostics(
            metric_types=["damping_ratio"])
        assert "dm.metric_type IN $metric_types" in cypher
        assert params["metric_types"] == ["damping_ratio"]

    def test_derived_metric_ids_filter(self):
        cypher, params = build_genes_by_numeric_metric_diagnostics(
            derived_metric_ids=["dm:abc"])
        assert "dm.id IN $derived_metric_ids" in cypher
        assert params["derived_metric_ids"] == ["dm:abc"]

    def test_value_kind_not_a_query_predicate(self):
        # (llm-review 2b.3) value_kind is no longer hardcoded into the
        # WHERE clause — api/ partitions by the returned value_kind column
        # so wrong-kind ids can be classified as not_matched (sibling
        # warning) instead of vanishing into not_found.
        cypher, params = build_genes_by_numeric_metric_diagnostics(
            metric_types=["damping_ratio"])
        assert "dm.value_kind = $value_kind" not in cypher
        assert "value_kind" not in params

    def test_organism_not_a_query_predicate(self):
        # (llm-review 2b.3) organism is no longer a builder param — moved
        # to Python so a correct-kind DM outside the requested organism
        # can be reported (not_matched_organism) instead of silently
        # vanishing.
        import pytest
        with pytest.raises(TypeError):
            build_genes_by_numeric_metric_diagnostics(
                metric_types=["damping_ratio"], organism="MED4")

    def test_returns_canonical_columns(self):
        cypher, _ = build_genes_by_numeric_metric_diagnostics(
            metric_types=["damping_ratio"])
        for col in [
            "dm.id AS derived_metric_id",
            "dm.metric_type AS metric_type",
            "dm.value_kind AS value_kind",
            "dm.name AS name",
            "dm.rankable = 'rankable' AS rankable",
            "dm.has_p_value = 'p_value' AS has_p_value",
            "dm.total_gene_count AS total_gene_count",
            "dm.organism_name AS organism_name",
        ]:
            assert col in cypher, f"missing canonical column: {col}"

    def test_compartment_filter(self):
        cypher, params = build_genes_by_numeric_metric_diagnostics(
            metric_types=["damping_ratio"], compartment="vesicle")
        assert "dm.compartment = $compartment" in cypher
        assert params["compartment"] == "vesicle"

    def test_treatment_type_lower(self):
        cypher, params = build_genes_by_numeric_metric_diagnostics(
            metric_types=["damping_ratio"], treatment_type=["DIEL"])
        assert "ANY(t IN coalesce(dm.treatment_type, [])" in cypher
        assert "toLower(t) IN $treatment_types_lower" in cypher
        assert params["treatment_types_lower"] == ["diel"]

    def test_background_factors_lower(self):
        cypher, params = build_genes_by_numeric_metric_diagnostics(
            metric_types=["damping_ratio"], background_factors=["AXENIC"])
        assert "ANY(bf IN coalesce(dm.background_factors, [])" in cypher
        assert "toLower(bf) IN $background_factors_lower" in cypher
        assert params["background_factors_lower"] == ["axenic"]

    def test_combined_filters(self):
        cypher, _ = build_genes_by_numeric_metric_diagnostics(
            metric_types=["damping_ratio"], compartment="vesicle")
        # Conditions AND-joined
        assert " AND " in cypher.split("RETURN")[0]
        assert "dm.metric_type IN $metric_types" in cypher
        assert "dm.compartment = $compartment" in cypher

    def test_order_by(self):
        cypher, _ = build_genes_by_numeric_metric_diagnostics(
            metric_types=["damping_ratio"])
        assert "ORDER BY dm.id ASC" in cypher


class TestBuildGenesByNumericMetricSummary:
    """Unit tests for build_genes_by_numeric_metric_summary (no Neo4j)."""

    def test_minimal_call(self):
        cypher, params = build_genes_by_numeric_metric_summary(
            derived_metric_ids=["dm:abc"])
        assert ("MATCH (dm:DerivedMetric)-[r:Derived_metric_quantifies_gene]->"
                "(g:Gene)") in cypher
        assert "WHERE dm.id IN $derived_metric_ids" in cypher
        assert params == {"derived_metric_ids": ["dm:abc"]}

    def test_locus_tags_filter(self):
        cypher, params = build_genes_by_numeric_metric_summary(
            derived_metric_ids=["dm:abc"], locus_tags=["PMM1545"])
        assert "g.locus_tag IN $locus_tags" in cypher
        assert params["locus_tags"] == ["PMM1545"]

    def test_min_max_value(self):
        cypher, params = build_genes_by_numeric_metric_summary(
            derived_metric_ids=["dm:abc"], min_value=1.5, max_value=10.0)
        assert "r.value >= $min_value" in cypher
        assert "r.value <= $max_value" in cypher
        assert params["min_value"] == 1.5
        assert params["max_value"] == 10.0

    def test_min_max_percentile(self):
        cypher, params = build_genes_by_numeric_metric_summary(
            derived_metric_ids=["dm:abc"],
            min_percentile=90.0, max_percentile=99.0)
        assert "r.metric_percentile >= $min_percentile" in cypher
        assert "r.metric_percentile <= $max_percentile" in cypher
        assert params["min_percentile"] == 90.0
        assert params["max_percentile"] == 99.0

    def test_bucket_filter(self):
        cypher, params = build_genes_by_numeric_metric_summary(
            derived_metric_ids=["dm:abc"], bucket=["top_decile"])
        assert "r.metric_bucket IN $bucket" in cypher
        assert params["bucket"] == ["top_decile"]

    def test_max_rank(self):
        cypher, params = build_genes_by_numeric_metric_summary(
            derived_metric_ids=["dm:abc"], max_rank=5)
        assert "r.rank_by_metric <= $max_rank" in cypher
        assert params["max_rank"] == 5

    def test_combined_edge_filters(self):
        cypher, _ = build_genes_by_numeric_metric_summary(
            derived_metric_ids=["dm:abc"],
            min_value=1.0, bucket=["top_decile"], max_rank=10)
        # All clauses AND-joined in a single WHERE
        where_block = cypher.split("RETURN")[0]
        assert "dm.id IN $derived_metric_ids" in where_block
        assert "r.value >= $min_value" in where_block
        assert "r.metric_bucket IN $bucket" in where_block
        assert "r.rank_by_metric <= $max_rank" in where_block
        assert " AND " in where_block

    def test_returns_expected_envelope_columns(self):
        cypher, _ = build_genes_by_numeric_metric_summary(
            derived_metric_ids=["dm:abc"])
        for col in [
            "AS total_matching",
            "AS total_derived_metrics",
            "AS total_genes",
            "AS by_organism",
            "AS by_compartment",
            "AS by_publication",
            "AS by_experiment",
            "AS by_metric",
            "AS top_categories_raw",
            "AS genes_per_metric_max",
            "AS genes_per_metric_median",
        ]:
            assert col in cypher, f"missing envelope column: {col}"

    def test_by_metric_shape(self):
        cypher, _ = build_genes_by_numeric_metric_summary(
            derived_metric_ids=["dm:abc"])
        # Each by_metric entry has these 17 keys
        for key in [
            "derived_metric_id: dm_id",
            "name:        head([x IN rows WHERE x.dm_id = dm_id | x.dm_name])",
            "metric_type: head([x IN rows WHERE x.dm_id = dm_id | x.mt])",
            "value_kind:  head([x IN rows WHERE x.dm_id = dm_id | x.vk])",
            "count:       size([x IN rows WHERE x.dm_id = dm_id])",
            "value_min:",
            "value_max:",
            "value_median:",
            "value_q1:",
            "value_q3:",
            "dm_value_min:",
            "dm_value_q1:",
            "dm_value_median:",
            "dm_value_q3:",
            "dm_value_max:",
            "rank_min:",
            "rank_max:",
        ]:
            assert key in cypher, f"missing by_metric key: {key}"

    def test_dm_value_props_in_return(self):
        # All 5 precomputed DM-distribution props read in WITH/collect
        cypher, _ = build_genes_by_numeric_metric_summary(
            derived_metric_ids=["dm:abc"])
        for prop in ["dm.value_min", "dm.value_q1", "dm.value_median",
                     "dm.value_q3", "dm.value_max"]:
            assert prop in cypher, f"missing precomputed DM prop: {prop}"

    def test_value_median_via_sorted_index(self):
        cypher, _ = build_genes_by_numeric_metric_summary(
            derived_metric_ids=["dm:abc"])
        # Median computed via sort + size/2 index, not percentileCont
        assert "apoc.coll.sort([x IN rows WHERE x.dm_id = dm_id | x.value])" in cypher
        assert "percentileCont" not in cypher

    def test_rank_min_max_filter_nulls(self):
        cypher, _ = build_genes_by_numeric_metric_summary(
            derived_metric_ids=["dm:abc"])
        # Rank list comprehension filters non-null ranks
        assert ("[x IN rows WHERE x.dm_id = dm_id AND x.rank IS NOT NULL"
                " | x.rank]") in cypher


class TestBuildGenesByNumericMetric:
    """Unit tests for build_genes_by_numeric_metric (detail)."""

    def test_minimal_call(self):
        cypher, params = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"])
        assert ("MATCH (dm:DerivedMetric)-[r:Derived_metric_quantifies_gene]->"
                "(g:Gene)") in cypher
        assert "WHERE dm.id IN $derived_metric_ids" in cypher
        assert params == {"derived_metric_ids": ["dm:abc"]}

    def test_returns_expected_compact_columns(self):
        # Exactly 14 compact RETURN columns
        cypher, _ = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"])
        for col in [
            "g.locus_tag AS locus_tag",
            "g.gene_name AS gene_name",
            "g.product AS product",
            "g.gene_category AS gene_category",
            "g.organism_name AS organism_name",
            "dm.id AS derived_metric_id",
            "dm.name AS name",
            "dm.value_kind AS value_kind",
            "dm.rankable = 'rankable' AS rankable",
            "dm.has_p_value = 'p_value' AS has_p_value",
            "r.value AS value",
            "AS rank_by_metric",
            "AS metric_percentile",
            "AS metric_bucket",
        ]:
            assert col in cypher, f"missing compact column: {col}"

    def test_compact_omits_verbose_moved_fields(self):
        # 6 fields verbose-moved; 2 forward-compat absent
        cypher, _ = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"], verbose=False)
        for col in [
            "AS metric_type",
            "AS compartment",
            "AS experiment_id",
            "AS publication_doi",
            "AS treatment_type",
            "AS background_factors",
        ]:
            assert col not in cypher, f"{col} should be verbose-only"
        # Forward-compat (Pydantic-only)
        assert "AS adjusted_p_value" not in cypher
        assert "AS significant" not in cypher

    def test_value_is_direct_r_access(self):
        cypher, _ = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"])
        assert "r.value AS value" in cypher
        assert "CASE dm.value_kind" not in cypher
        assert "properties(r)" not in cypher

    def test_rankable_case_gates(self):
        cypher, _ = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"])
        for col in ["rank_by_metric", "metric_percentile", "metric_bucket"]:
            assert (f"CASE WHEN dm.rankable = 'rankable' THEN r.{col}"
                    f" ELSE null END AS {col}") in cypher

    def test_has_p_value_columns_deferred(self):
        cypher, _ = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"])
        assert "AS adjusted_p_value" not in cypher
        assert "AS significant" not in cypher

    def test_p_value_deferred_in_verbose(self):
        # verbose RETURN does NOT contain r.p_value today
        cypher, _ = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"], verbose=True)
        assert "r.p_value" not in cypher

    def test_rankable_has_p_value_coerced(self):
        cypher, _ = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"])
        assert "dm.rankable = 'rankable' AS rankable" in cypher
        assert "dm.has_p_value = 'p_value' AS has_p_value" in cypher

    def test_locus_tags_filter(self):
        cypher, params = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"], locus_tags=["PMM1545"])
        assert "g.locus_tag IN $locus_tags" in cypher
        assert params["locus_tags"] == ["PMM1545"]

    def test_min_max_value(self):
        cypher, params = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"], min_value=1.5, max_value=10.0)
        assert "r.value >= $min_value" in cypher
        assert "r.value <= $max_value" in cypher
        assert params["min_value"] == 1.5
        assert params["max_value"] == 10.0

    def test_min_max_percentile(self):
        cypher, params = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"],
            min_percentile=90.0, max_percentile=99.0)
        assert "r.metric_percentile >= $min_percentile" in cypher
        assert "r.metric_percentile <= $max_percentile" in cypher

    def test_bucket_filter(self):
        cypher, params = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"], bucket=["top_decile"])
        assert "r.metric_bucket IN $bucket" in cypher
        assert params["bucket"] == ["top_decile"]

    def test_max_rank_filter(self):
        cypher, params = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"], max_rank=5)
        assert "r.rank_by_metric <= $max_rank" in cypher
        assert params["max_rank"] == 5

    def test_verbose_adds_columns(self):
        cypher, _ = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"], verbose=True)
        for col in [
            "dm.metric_type AS metric_type",
            "dm.field_description AS field_description",
            "dm.unit AS unit",
            "dm.compartment AS compartment",
            "dm.experiment_id AS experiment_id",
            "dm.publication_doi AS publication_doi",
            "coalesce(dm.treatment_type, []) AS treatment_type",
            "coalesce(dm.background_factors, []) AS background_factors",
            "dm.treatment AS treatment",
            "dm.light_condition AS light_condition",
            "dm.experimental_context AS experimental_context",
            "g.function_description AS gene_function_description",
            "g.gene_summary AS gene_summary",
        ]:
            assert col in cypher, f"missing verbose column: {col}"

    def test_order_by(self):
        cypher, _ = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"])
        assert ("ORDER BY r.rank_by_metric ASC, r.value DESC, "
                "dm.id ASC, g.locus_tag ASC") in cypher

    def test_limit_offset(self):
        cypher, params = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"], limit=10, offset=5)
        assert "SKIP $offset" in cypher
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10
        assert params["offset"] == 5

    def test_no_skip_when_offset_zero(self):
        cypher, params = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"], limit=10)
        assert "SKIP" not in cypher
        assert "offset" not in params

    def test_no_limit_when_none(self):
        cypher, params = build_genes_by_numeric_metric(
            derived_metric_ids=["dm:abc"])
        assert "LIMIT" not in cypher
        assert "limit" not in params


class TestBuildGenesByBooleanMetricDiagnostics:
    """Unit tests for build_genes_by_boolean_metric_diagnostics (no Neo4j)."""

    def test_no_filters(self):
        # (llm-review 2b.3) no hardcoded value_kind guard — kind is
        # classified in Python from the returned value_kind column.
        # (api/ always passes a selection — derived_metric_ids or
        # metric_types — so an empty WHERE never actually occurs in
        # practice; this exercises the "no extra scoping" case.)
        cypher, params = build_genes_by_boolean_metric_diagnostics(
            metric_types=["vesicle_proteome_member"])
        assert "MATCH (dm:DerivedMetric)" in cypher
        assert "dm.value_kind = $value_kind" not in cypher
        assert "value_kind" not in params

    def test_metric_types_filter(self):
        cypher, params = build_genes_by_boolean_metric_diagnostics(
            metric_types=["vesicle_proteome_member"])
        assert "dm.metric_type IN $metric_types" in cypher
        assert params["metric_types"] == ["vesicle_proteome_member"]

    def test_derived_metric_ids_filter(self):
        cypher, params = build_genes_by_boolean_metric_diagnostics(
            derived_metric_ids=["dm:abc"])
        assert "dm.id IN $derived_metric_ids" in cypher
        assert params["derived_metric_ids"] == ["dm:abc"]

    def test_organism_not_a_query_predicate(self):
        # (llm-review 2b.3) organism is no longer a builder param.
        import pytest
        with pytest.raises(TypeError):
            build_genes_by_boolean_metric_diagnostics(
                metric_types=["vesicle_proteome_member"], organism="MED4")

    def test_scoping_filters_combine(self):
        cypher, params = build_genes_by_boolean_metric_diagnostics(
            metric_types=["vesicle_proteome_member"],
            compartment="vesicle",
            treatment_type=["DIEL"],
            background_factors=["AXENIC"],
            growth_phases=["EXPONENTIAL"],
            publication_doi=["10.1/foo"],
            experiment_ids=["exp:1"],
        )
        where_block = cypher.split("RETURN")[0]
        assert "dm.metric_type IN $metric_types" in where_block
        assert "dm.compartment = $compartment" in where_block
        assert "ANY(t IN coalesce(dm.treatment_type, [])" in where_block
        assert "ANY(bf IN coalesce(dm.background_factors, [])" in where_block
        assert "ANY(gp IN coalesce(dm.growth_phases, [])" in where_block
        assert "dm.publication_doi IN $publication_doi" in where_block
        assert "dm.experiment_id IN $experiment_ids" in where_block
        assert " AND " in where_block
        assert params["compartment"] == "vesicle"
        assert params["treatment_types_lower"] == ["diel"]
        assert params["background_factors_lower"] == ["axenic"]
        assert params["growth_phases_lower"] == ["exponential"]
        assert params["publication_doi"] == ["10.1/foo"]
        assert params["experiment_ids"] == ["exp:1"]

    def test_value_kind_not_a_query_predicate(self):
        cypher, params = build_genes_by_boolean_metric_diagnostics(
            metric_types=["vesicle_proteome_member"])
        assert "dm.value_kind = $value_kind" not in cypher
        assert "value_kind" not in params

    def test_returns_expected_columns(self):
        cypher, _ = build_genes_by_boolean_metric_diagnostics(
            metric_types=["vesicle_proteome_member"])
        for col in [
            "dm.id AS derived_metric_id",
            "dm.metric_type AS metric_type",
            "dm.value_kind AS value_kind",
            "dm.name AS name",
            "dm.total_gene_count AS total_gene_count",
            "dm.organism_name AS organism_name",
        ]:
            assert col in cypher, f"missing canonical column: {col}"
        # Boolean diagnostics has NO rankable / has_p_value / allowed_categories
        assert "AS rankable" not in cypher
        assert "AS has_p_value" not in cypher
        assert "AS allowed_categories" not in cypher
        assert "ORDER BY dm.id ASC" in cypher


class TestBuildGenesByBooleanMetricSummary:
    """Unit tests for build_genes_by_boolean_metric_summary (no Neo4j)."""

    def test_no_filters(self):
        cypher, params = build_genes_by_boolean_metric_summary(
            derived_metric_ids=["dm:abc"])
        assert ("MATCH (dm:DerivedMetric)-[r:Derived_metric_flags_gene]->"
                "(g:Gene)") in cypher
        assert "WHERE dm.id IN $derived_metric_ids" in cypher
        assert params == {"derived_metric_ids": ["dm:abc"]}

    def test_locus_tags_filter(self):
        cypher, params = build_genes_by_boolean_metric_summary(
            derived_metric_ids=["dm:abc"], locus_tags=["PMM0090"])
        assert "g.locus_tag IN $locus_tags" in cypher
        assert params["locus_tags"] == ["PMM0090"]

    def test_flag_true_filter(self):
        cypher, params = build_genes_by_boolean_metric_summary(
            derived_metric_ids=["dm:abc"], flag=True)
        assert "r.value = $flag_str" in cypher
        assert params["flag_str"] == "flagged"

    def test_flag_false_filter(self):
        cypher, params = build_genes_by_boolean_metric_summary(
            derived_metric_ids=["dm:abc"], flag=False)
        assert "r.value = $flag_str" in cypher
        assert params["flag_str"] == "not_flagged"

    def test_returns_expected_columns(self):
        cypher, _ = build_genes_by_boolean_metric_summary(
            derived_metric_ids=["dm:abc"])
        for col in [
            "AS total_matching",
            "AS total_derived_metrics",
            "AS total_genes",
            "AS by_organism",
            "AS by_compartment",
            "AS by_publication",
            "AS by_experiment",
            "AS by_value",
            "AS top_categories_raw",
            "AS by_metric",
            "AS genes_per_metric_max",
            "AS genes_per_metric_median",
        ]:
            assert col in cypher, f"missing envelope column: {col}"

    def test_by_metric_carries_dm_precomputed_stats(self):
        cypher, _ = build_genes_by_boolean_metric_summary(
            derived_metric_ids=["dm:abc"])
        # Per-DM filtered counts
        for key in [
            "derived_metric_id: dm_id",
            "name:        head([x IN rows WHERE x.dm_id = dm_id | x.dm_name])",
            "metric_type: head([x IN rows WHERE x.dm_id = dm_id | x.mt])",
            "value_kind:  head([x IN rows WHERE x.dm_id = dm_id | x.vk])",
            "count:       size([x IN filtered WHERE x.dm_id = dm_id])",
            "true_count:  size([x IN rows WHERE x.dm_id = dm_id AND x.value = 'flagged'])",
            "false_count: size([x IN rows WHERE x.dm_id = dm_id AND x.value = 'not_flagged'])",
            "dm_total_gene_count: head([x IN rows WHERE x.dm_id = dm_id | x.dm_total])",
            "dm_true_count:  head([x IN rows WHERE x.dm_id = dm_id | x.dm_true])",
            "dm_false_count: head([x IN rows WHERE x.dm_id = dm_id | x.dm_false])",
        ]:
            assert key in cypher, f"missing by_metric key: {key}"
        # Precomputed DM-distribution props read in WITH/collect
        for prop in ["dm.total_gene_count", "dm.flag_true_count",
                     "dm.flag_false_count"]:
            assert prop in cypher, f"missing precomputed DM prop: {prop}"

    def test_by_metric_lists_every_selected_dm_not_just_filtered(self):
        # (llm-review 2b.3) by_metric iterates apoc.coll.toSet over `rows`
        # (all edges for selected DMs), not `filtered` (post-flag subset)
        # — a positive-only DM under flag=False keeps its row (count=0)
        # instead of vanishing from the envelope.
        cypher, _ = build_genes_by_boolean_metric_summary(
            derived_metric_ids=["dm:abc"], flag=False)
        assert (
            "[dm_id IN apoc.coll.toSet([x IN rows | x.dm_id]) |"
        ) in cypher

    def test_flag_match_computed_not_hard_filtered(self):
        # flag is no longer a hard MATCH-time WHERE predicate — it's a
        # per-row `flag_match` field, applied only to the `filtered`
        # collection that feeds total_matching / by_organism / etc.
        cypher, params = build_genes_by_boolean_metric_summary(
            derived_metric_ids=["dm:abc"], flag=False)
        assert "flag_match: r.value = $flag_str" in cypher
        assert "[x IN rows WHERE x.flag_match] AS filtered" in cypher
        assert params["flag_str"] == "not_flagged"

    def test_no_flag_filter_matches_everything(self):
        cypher, params = build_genes_by_boolean_metric_summary(
            derived_metric_ids=["dm:abc"])
        assert "flag_match: true," in cypher
        assert "flag_str" not in params


class TestBuildGenesByBooleanMetric:
    """Unit tests for build_genes_by_boolean_metric (detail)."""

    def test_no_filters(self):
        cypher, params = build_genes_by_boolean_metric(
            derived_metric_ids=["dm:abc"])
        assert ("MATCH (dm:DerivedMetric)-[r:Derived_metric_flags_gene]->"
                "(g:Gene)") in cypher
        assert "WHERE dm.id IN $derived_metric_ids" in cypher
        assert params == {"derived_metric_ids": ["dm:abc"]}

    def test_locus_tags_filter(self):
        cypher, params = build_genes_by_boolean_metric(
            derived_metric_ids=["dm:abc"], locus_tags=["PMM0090"])
        assert "g.locus_tag IN $locus_tags" in cypher
        assert params["locus_tags"] == ["PMM0090"]

    def test_flag_filter(self):
        cypher, params = build_genes_by_boolean_metric(
            derived_metric_ids=["dm:abc"], flag=True)
        assert "r.value = $flag_str" in cypher
        assert params["flag_str"] == "flagged"
        cypher, params = build_genes_by_boolean_metric(
            derived_metric_ids=["dm:abc"], flag=False)
        assert params["flag_str"] == "not_flagged"

    def test_returns_expected_columns_compact(self):
        cypher, _ = build_genes_by_boolean_metric(
            derived_metric_ids=["dm:abc"])
        for col in [
            "g.locus_tag AS locus_tag",
            "g.gene_name AS gene_name",
            "g.product AS product",
            "g.gene_category AS gene_category",
            "g.organism_name AS organism_name",
            "dm.id AS derived_metric_id",
            "dm.name AS name",
            "dm.value_kind AS value_kind",
            "dm.rankable = 'rankable' AS rankable",
            "dm.has_p_value = 'p_value' AS has_p_value",
            "r.value AS value",
        ]:
            assert col in cypher, f"missing compact column: {col}"
        # Verbose columns are absent in compact mode
        for col in [
            "AS metric_type",
            "AS compartment",
            "AS experiment_id",
            "AS publication_doi",
            "AS treatment_type",
            "AS background_factors",
            "AS gene_function_description",
            "AS gene_summary",
        ]:
            assert col not in cypher, f"{col} should be verbose-only"

    def test_returns_expected_columns_verbose(self):
        cypher, _ = build_genes_by_boolean_metric(
            derived_metric_ids=["dm:abc"], verbose=True)
        for col in [
            "dm.metric_type AS metric_type",
            "dm.field_description AS field_description",
            "dm.unit AS unit",
            "dm.compartment AS compartment",
            "dm.experiment_id AS experiment_id",
            "dm.publication_doi AS publication_doi",
            "coalesce(dm.treatment_type, []) AS treatment_type",
            "coalesce(dm.background_factors, []) AS background_factors",
            "dm.treatment AS treatment",
            "dm.light_condition AS light_condition",
            "dm.experimental_context AS experimental_context",
            "g.function_description AS gene_function_description",
            "g.gene_summary AS gene_summary",
        ]:
            assert col in cypher, f"missing verbose column: {col}"
        # Categorical-only verbose addition is absent here
        assert "AS allowed_categories" not in cypher

    def test_order_by(self):
        cypher, _ = build_genes_by_boolean_metric(
            derived_metric_ids=["dm:abc"])
        assert "ORDER BY dm.id ASC, g.locus_tag ASC" in cypher

    def test_limit_clause(self):
        cypher, params = build_genes_by_boolean_metric(
            derived_metric_ids=["dm:abc"], limit=10, offset=5)
        assert "SKIP $offset" in cypher
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10
        assert params["offset"] == 5

    def test_limit_none(self):
        cypher, params = build_genes_by_boolean_metric(
            derived_metric_ids=["dm:abc"])
        assert "LIMIT" not in cypher
        assert "SKIP" not in cypher
        assert "limit" not in params
        assert "offset" not in params


class TestBuildGenesByCategoricalMetricDiagnostics:
    """Unit tests for build_genes_by_categorical_metric_diagnostics (no Neo4j)."""

    def test_no_filters(self):
        # (llm-review 2b.3) no hardcoded value_kind guard.
        cypher, params = build_genes_by_categorical_metric_diagnostics(
            metric_types=["predicted_subcellular_localization"])
        assert "MATCH (dm:DerivedMetric)" in cypher
        assert "dm.value_kind = $value_kind" not in cypher
        assert "value_kind" not in params

    def test_metric_types_filter(self):
        cypher, params = build_genes_by_categorical_metric_diagnostics(
            metric_types=["predicted_subcellular_localization"])
        assert "dm.metric_type IN $metric_types" in cypher
        assert params["metric_types"] == ["predicted_subcellular_localization"]

    def test_derived_metric_ids_filter(self):
        cypher, params = build_genes_by_categorical_metric_diagnostics(
            derived_metric_ids=["dm:abc"])
        assert "dm.id IN $derived_metric_ids" in cypher
        assert params["derived_metric_ids"] == ["dm:abc"]

    def test_organism_not_a_query_predicate(self):
        # (llm-review 2b.3) organism is no longer a builder param.
        import pytest
        with pytest.raises(TypeError):
            build_genes_by_categorical_metric_diagnostics(
                metric_types=["predicted_subcellular_localization"],
                organism="MED4")

    def test_scoping_filters_combine(self):
        cypher, params = build_genes_by_categorical_metric_diagnostics(
            metric_types=["predicted_subcellular_localization"],
            compartment="cell",
            treatment_type=["DIEL"],
            background_factors=["AXENIC"],
            growth_phases=["EXPONENTIAL"],
            publication_doi=["10.1/foo"],
            experiment_ids=["exp:1"],
        )
        where_block = cypher.split("RETURN")[0]
        assert "dm.metric_type IN $metric_types" in where_block
        assert "dm.compartment = $compartment" in where_block
        assert "ANY(t IN coalesce(dm.treatment_type, [])" in where_block
        assert "ANY(bf IN coalesce(dm.background_factors, [])" in where_block
        assert "ANY(gp IN coalesce(dm.growth_phases, [])" in where_block
        assert "dm.publication_doi IN $publication_doi" in where_block
        assert "dm.experiment_id IN $experiment_ids" in where_block
        assert " AND " in where_block
        assert params["compartment"] == "cell"

    def test_value_kind_not_a_query_predicate(self):
        cypher, params = build_genes_by_categorical_metric_diagnostics(
            metric_types=["predicted_subcellular_localization"])
        assert "dm.value_kind = $value_kind" not in cypher
        assert "value_kind" not in params

    def test_returns_expected_columns(self):
        cypher, _ = build_genes_by_categorical_metric_diagnostics(
            metric_types=["predicted_subcellular_localization"])
        for col in [
            "dm.id AS derived_metric_id",
            "dm.metric_type AS metric_type",
            "dm.value_kind AS value_kind",
            "dm.name AS name",
            "dm.total_gene_count AS total_gene_count",
            "dm.organism_name AS organism_name",
            "dm.allowed_categories AS allowed_categories",
        ]:
            assert col in cypher, f"missing canonical column: {col}"
        # Categorical diagnostics has NO rankable / has_p_value
        assert "AS rankable" not in cypher
        assert "AS has_p_value" not in cypher
        assert "ORDER BY dm.id ASC" in cypher


class TestBuildGenesByCategoricalMetricSummary:
    """Unit tests for build_genes_by_categorical_metric_summary (no Neo4j)."""

    def test_no_filters(self):
        cypher, params = build_genes_by_categorical_metric_summary(
            derived_metric_ids=["dm:abc"])
        assert ("MATCH (dm:DerivedMetric)-[r:Derived_metric_classifies_gene]->"
                "(g:Gene)") in cypher
        assert "WHERE dm.id IN $derived_metric_ids" in cypher
        assert params == {"derived_metric_ids": ["dm:abc"]}

    def test_locus_tags_filter(self):
        cypher, params = build_genes_by_categorical_metric_summary(
            derived_metric_ids=["dm:abc"], locus_tags=["PMM0097"])
        assert "g.locus_tag IN $locus_tags" in cypher
        assert params["locus_tags"] == ["PMM0097"]

    def test_categories_filter(self):
        cypher, params = build_genes_by_categorical_metric_summary(
            derived_metric_ids=["dm:abc"],
            categories=["Outer Membrane", "Periplasmic"])
        assert "r.value IN $categories" in cypher
        assert params["categories"] == ["Outer Membrane", "Periplasmic"]

    def test_returns_expected_columns(self):
        cypher, _ = build_genes_by_categorical_metric_summary(
            derived_metric_ids=["dm:abc"])
        for col in [
            "AS total_matching",
            "AS total_derived_metrics",
            "AS total_genes",
            "AS by_organism",
            "AS by_compartment",
            "AS by_publication",
            "AS by_experiment",
            "AS by_category",
            "AS top_categories_raw",
            "AS by_metric",
            "AS genes_per_metric_max",
            "AS genes_per_metric_median",
        ]:
            assert col in cypher, f"missing envelope column: {col}"

    def test_by_metric_carries_dm_precomputed_histogram(self):
        cypher, _ = build_genes_by_categorical_metric_summary(
            derived_metric_ids=["dm:abc"])
        # Filtered slice histogram for the matching rows
        assert ("by_category: apoc.coll.frequencies("
                "[x IN rows WHERE x.dm_id = dm_id | x.value])") in cypher
        # Full-DM precomputed histogram via zipped category_labels / category_counts
        assert "dm_by_category:" in cypher
        assert ("[i IN range(0,\n"
                "            size(head([x IN rows WHERE x.dm_id = dm_id "
                "| x.dm_labels])) - 1)") in cypher
        assert ("{item:  head([x IN rows WHERE x.dm_id = dm_id | x.dm_labels])[i],"
                "\n           count: head([x IN rows WHERE x.dm_id = dm_id "
                "| x.dm_counts])[i]}") in cypher
        # WITH/collect reads the precomputed DM props
        for prop in ["dm.total_gene_count", "dm.category_labels",
                     "dm.category_counts", "dm.allowed_categories"]:
            assert prop in cypher, f"missing precomputed DM prop: {prop}"

    def test_by_metric_includes_allowed_categories(self):
        cypher, _ = build_genes_by_categorical_metric_summary(
            derived_metric_ids=["dm:abc"])
        # Per-DM dict carries allowed_categories (passed through from collect)
        assert ("allowed_categories:  head([x IN rows WHERE x.dm_id = dm_id "
                "| x.dm_allowed])") in cypher
        # And dm_total_gene_count
        assert ("dm_total_gene_count: head([x IN rows WHERE x.dm_id = dm_id "
                "| x.dm_total])") in cypher


class TestBuildGenesByCategoricalMetric:
    """Unit tests for build_genes_by_categorical_metric (detail)."""

    def test_no_filters(self):
        cypher, params = build_genes_by_categorical_metric(
            derived_metric_ids=["dm:abc"])
        assert ("MATCH (dm:DerivedMetric)-[r:Derived_metric_classifies_gene]->"
                "(g:Gene)") in cypher
        assert "WHERE dm.id IN $derived_metric_ids" in cypher
        assert params == {"derived_metric_ids": ["dm:abc"]}

    def test_locus_tags_filter(self):
        cypher, params = build_genes_by_categorical_metric(
            derived_metric_ids=["dm:abc"], locus_tags=["PMM0097"])
        assert "g.locus_tag IN $locus_tags" in cypher
        assert params["locus_tags"] == ["PMM0097"]

    def test_categories_filter(self):
        cypher, params = build_genes_by_categorical_metric(
            derived_metric_ids=["dm:abc"],
            categories=["Outer Membrane", "Periplasmic"])
        assert "r.value IN $categories" in cypher
        assert params["categories"] == ["Outer Membrane", "Periplasmic"]

    def test_returns_expected_columns_compact(self):
        cypher, _ = build_genes_by_categorical_metric(
            derived_metric_ids=["dm:abc"])
        for col in [
            "g.locus_tag AS locus_tag",
            "g.gene_name AS gene_name",
            "g.product AS product",
            "g.gene_category AS gene_category",
            "g.organism_name AS organism_name",
            "dm.id AS derived_metric_id",
            "dm.name AS name",
            "dm.value_kind AS value_kind",
            "dm.rankable = 'rankable' AS rankable",
            "dm.has_p_value = 'p_value' AS has_p_value",
            "r.value AS value",
        ]:
            assert col in cypher, f"missing compact column: {col}"
        # Verbose columns are absent in compact mode
        for col in [
            "AS metric_type",
            "AS compartment",
            "AS experiment_id",
            "AS publication_doi",
            "AS treatment_type",
            "AS background_factors",
            "AS gene_function_description",
            "AS gene_summary",
            "AS allowed_categories",
        ]:
            assert col not in cypher, f"{col} should be verbose-only"

    def test_returns_expected_columns_verbose(self):
        cypher, _ = build_genes_by_categorical_metric(
            derived_metric_ids=["dm:abc"], verbose=True)
        for col in [
            "dm.metric_type AS metric_type",
            "dm.field_description AS field_description",
            "dm.unit AS unit",
            "dm.compartment AS compartment",
            "dm.experiment_id AS experiment_id",
            "dm.publication_doi AS publication_doi",
            "coalesce(dm.treatment_type, []) AS treatment_type",
            "coalesce(dm.background_factors, []) AS background_factors",
            "dm.treatment AS treatment",
            "dm.light_condition AS light_condition",
            "dm.experimental_context AS experimental_context",
            "g.function_description AS gene_function_description",
            "g.gene_summary AS gene_summary",
            "dm.allowed_categories AS allowed_categories",
        ]:
            assert col in cypher, f"missing verbose column: {col}"

    def test_order_by(self):
        cypher, _ = build_genes_by_categorical_metric(
            derived_metric_ids=["dm:abc"])
        assert "ORDER BY r.value ASC, dm.id ASC, g.locus_tag ASC" in cypher

    def test_limit_clause(self):
        cypher, params = build_genes_by_categorical_metric(
            derived_metric_ids=["dm:abc"], limit=10, offset=5)
        assert "SKIP $offset" in cypher
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10
        assert params["offset"] == 5

    def test_limit_none(self):
        cypher, params = build_genes_by_categorical_metric(
            derived_metric_ids=["dm:abc"])
        assert "LIMIT" not in cypher
        assert "SKIP" not in cypher
        assert "limit" not in params
        assert "offset" not in params


# ---------------------------------------------------------------------------
# list_metabolites — Phase 1 (Stage 1 RED)
# ---------------------------------------------------------------------------


_ALL_IDENTIFIERS_ANY = re.compile(
    r"ANY\(x IN \$(\w+) WHERE x IN coalesce\(m\.all_identifiers, \[\]\)\)"
)


class TestBuildListMetabolites:
    """Detail-builder tests for list_metabolites.

    Imports happen inside each test so pre-impl test collection still passes.
    """

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import build_list_metabolites
        return build_list_metabolites(**kwargs)

    def test_no_filters(self):
        """No filters: MATCH (m:Metabolite) with no WHERE / no fulltext."""
        cypher, params = self._build()
        assert "MATCH (m:Metabolite)" in cypher
        assert "WHERE" not in cypher
        assert "fulltext" not in cypher
        assert "score" not in cypher
        assert params == {}

    def test_metabolite_ids_filter(self):
        cypher, params = self._build(
            metabolite_ids=["kegg.compound:C00031", "kegg.compound:C00002"])
        assert "m.id IN $metabolite_ids" in cypher
        assert params["metabolite_ids"] == [
            "kegg.compound:C00031", "kegg.compound:C00002"]

    # metabolite-identity surface §B: the four xref filters now match ANY of
    # the metabolite's identifiers (`m.all_identifiers`, CURIE-only). The api
    # layer normalises values to CURIEs; the builder receives CURIE lists
    # (supersedes the exact `m.<xref>_id IN $...` clauses).
    @pytest.mark.parametrize("kwarg, curies", [
        ("kegg_compound_ids", ["kegg.compound:C00031"]),
        ("chebi_ids", ["chebi:4167", "chebi:15422"]),
        ("hmdb_ids", ["hmdb:HMDB0000122"]),
        ("mnxm_ids", ["mnx:MNXM1364061"]),
    ])
    def test_xref_filter_matches_all_identifiers(self, kwarg, curies):
        cypher, params = self._build(**{kwarg: curies})
        m = _ALL_IDENTIFIERS_ANY.search(cypher)
        assert m, f"{kwarg}: no all_identifiers ANY clause in {cypher!r}"
        assert params[m.group(1)] == curies
        legacy = {
            "kegg_compound_ids": "m.kegg_compound_id IN",
            "chebi_ids": "m.chebi_id IN",
            "hmdb_ids": "m.hmdb_id IN",
            "mnxm_ids": "m.mnxm_id IN",
        }[kwarg]
        assert legacy not in cypher

    def test_elements_filter_single(self):
        """elements filter uses ALL(... IN coalesce(m.elements, []))."""
        cypher, params = self._build(elements=["N"])
        assert (
            "ALL(e IN $elements WHERE e IN coalesce(m.elements, []))"
            in cypher
        )
        assert params["elements"] == ["N"]

    def test_elements_filter_multi(self):
        """Two-element AND-of-presence — single ALL(...) clause covers both."""
        cypher, params = self._build(elements=["N", "P"])
        assert (
            "ALL(e IN $elements WHERE e IN coalesce(m.elements, []))"
            in cypher
        )
        assert params["elements"] == ["N", "P"]

    def test_mass_min_filter(self):
        cypher, params = self._build(mass_min=60.0)
        assert "m.mass >= $mass_min" in cypher
        assert params["mass_min"] == 60.0

    def test_mass_max_filter(self):
        cypher, params = self._build(mass_max=1000.0)
        assert "m.mass <= $mass_max" in cypher
        assert params["mass_max"] == 1000.0

    def test_mass_range_combined(self):
        cypher, params = self._build(mass_min=60.0, mass_max=1000.0)
        assert "m.mass >= $mass_min" in cypher
        assert "m.mass <= $mass_max" in cypher
        assert params["mass_min"] == 60.0
        assert params["mass_max"] == 1000.0

    def test_organism_names_filter(self):
        # re-pinned: GO transport surface (spec §6.6) — union clause.
        """organism_names_lc filter uses ANY(... toLower(o) IN $organism_names_lc)."""
        cypher, params = self._build(
            organism_names_lc=["prochlorococcus med4"])
        assert (
            "ANY(o IN coalesce(m.organism_names, [])"
            " + coalesce(m.go_transport_organism_names, []) "
            "WHERE toLower(o) IN $organism_names_lc)"
            in cypher
        )
        assert params["organism_names_lc"] == ["prochlorococcus med4"]

    def test_pathway_ids_filter(self):
        """pathway_ids filter uses ANY against m.pathway_ids."""
        cypher, params = self._build(
            pathway_ids=["kegg.pathway:ko00910"])
        assert (
            "ANY(p IN coalesce(m.pathway_ids, []) WHERE p IN $pathway_ids)"
            in cypher
        )
        assert params["pathway_ids"] == ["kegg.pathway:ko00910"]

    def test_evidence_sources_filter(self):
        """evidence_sources filter uses ANY against m.evidence_sources."""
        cypher, params = self._build(evidence_sources=["transport"])
        assert (
            "ANY(s IN $evidence_sources "
            "WHERE s IN coalesce(m.evidence_sources, []))"
            in cypher
        )
        assert params["evidence_sources"] == ["transport"]

    def test_combined_filters(self):
        """Multiple filters AND-joined in one WHERE block."""
        cypher, params = self._build(
            elements=["N"],
            organism_names_lc=["prochlorococcus med4"],
            mass_min=60.0,
        )
        assert "WHERE" in cypher
        assert " AND " in cypher
        assert params["elements"] == ["N"]
        assert params["organism_names_lc"] == ["prochlorococcus med4"]
        assert params["mass_min"] == 60.0

    def test_search_uses_fulltext_entrypoint(self):
        """Search variant uses the metaboliteFullText index."""
        cypher, params = self._build(search_text="glucose")
        assert "metaboliteFullText" in cypher
        assert "YIELD node AS m, score" in cypher
        assert params["search"] == "glucose"

    def test_returns_compact_columns(self):
        """Compact RETURN list matches spec exactly."""
        cypher, _ = self._build()
        for col in [
            "m.id AS metabolite_id",
            "m.name AS name",
            "m.formula AS formula",
            "coalesce(m.elements, []) AS elements",
            "m.mass AS mass",
            "coalesce(m.catalyst_gene_count, 0) AS catalyst_gene_count",
            "coalesce(m.organism_count, 0) AS organism_count",
            "coalesce(m.transporter_count, 0) AS transporter_count",
            # substrate_depth migration: deepest-attachment transporter genes
            # (closes the trap loop: catalyst_gene_count=0,
            # transporter_gene_count>0 = transport-only)
            "coalesce(m.transporter_gene_count, 0) AS transporter_gene_count",
            "coalesce(m.evidence_sources, []) AS evidence_sources",
            "m.chebi_id AS chebi_id",
            "coalesce(m.pathway_ids, []) AS pathway_ids",
            "coalesce(m.pathway_count, 0) AS pathway_count",
        ]:
            assert col in cypher, f"missing compact column: {col}"
        # verbose-only columns should NOT appear in compact mode
        assert "inchikey" not in cypher
        assert "smiles" not in cypher
        assert "pathway_names" not in cypher

    def test_returns_verbose_columns(self):
        """Verbose adds inchikey, smiles, mnxm_id, hmdb_id, pathway_names —
        all direct property reads on m."""
        cypher, _ = self._build(verbose=True)
        for col in [
            "m.inchikey AS inchikey",
            "m.smiles AS smiles",
            "m.mnxm_id AS mnxm_id",
            "m.hmdb_id AS hmdb_id",
            "coalesce(m.pathway_names, []) AS pathway_names",
        ]:
            assert col in cypher, f"missing verbose column: {col}"

    def test_verbose_has_no_call_subqueries(self):
        """Guard: verbose mode must NOT introduce per-row CALL subqueries.
        Verbose stays 100% property reads (no edge traversal)."""
        cypher, _ = self._build(verbose=True)
        # No CALL { } subqueries in detail builder
        assert "CALL {" not in cypher
        assert "CALL{" not in cypher

    def test_order_by(self):
        """No-search ORDER BY: organism_count DESC, catalyst_gene_count DESC,
        m.id. Catalysis-arm rename (KG-SYNC-001): the tiebreaker reads
        m.catalyst_gene_count."""
        cypher, _ = self._build()
        assert (
            "ORDER BY m.organism_count DESC, m.catalyst_gene_count DESC, m.id"
            in cypher
        )

    def test_order_by_with_search(self):
        """Search variant ORDER BY: score DESC, organism_count DESC, m.id."""
        cypher, _ = self._build(search_text="glucose")
        assert "ORDER BY score DESC, m.organism_count DESC, m.id" in cypher

    def test_limit_and_offset_clauses(self):
        cypher, params = self._build(limit=10, offset=5)
        assert "SKIP $offset" in cypher
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10
        assert params["offset"] == 5

    def test_per_row_pathway_count_is_property_read(self):
        """pathway_count comes from coalesce(m.pathway_count, 0) — not size()."""
        cypher, _ = self._build()
        assert "coalesce(m.pathway_count, 0) AS pathway_count" in cypher

    def test_no_edge_traversal_in_filters(self):
        """Guard against regressing to pre-KG-A5..A8 form: no per-row
        EXISTS{ MATCH ... } against Metabolite_in_pathway or
        Organism_has_metabolite. All filters operate on flattened
        denormalized array properties on the Metabolite node."""
        cypher, _ = self._build(
            organism_names_lc=["prochlorococcus med4"],
            pathway_ids=["kegg.pathway:ko00910"],
        )
        assert "Metabolite_in_pathway" not in cypher
        assert "Organism_has_metabolite" not in cypher
        # No EXISTS subquery patterns either
        assert "EXISTS {" not in cypher
        assert "EXISTS{" not in cypher


class TestBuildListMetabolitesSummary:
    """Envelope-builder tests for list_metabolites."""

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_list_metabolites_summary,
        )
        return build_list_metabolites_summary(**kwargs)

    def test_no_filters(self):
        cypher, params = self._build()
        assert "MATCH (m:Metabolite)" in cypher
        assert "total_entries" in cypher
        assert "total_matching" in cypher
        assert params == {}

    def test_with_filters(self):
        """Filters propagate into params + WHERE clause."""
        cypher, params = self._build(elements=["N"])
        assert (
            "ALL(e IN $elements WHERE e IN coalesce(m.elements, []))"
            in cypher
        )
        assert params["elements"] == ["N"]

    def test_shares_where_clause(self):
        # re-pinned: GO transport surface (spec §6.6) — union clause.
        """Same _list_metabolites_where() helper as detail builder —
        organism_names_lc filter renders identically."""
        cypher, params = self._build(
            organism_names_lc=["prochlorococcus med4"])
        assert (
            "ANY(o IN coalesce(m.organism_names, [])"
            " + coalesce(m.go_transport_organism_names, []) "
            "WHERE toLower(o) IN $organism_names_lc)"
            in cypher
        )
        assert params["organism_names_lc"] == ["prochlorococcus med4"]

    def test_returns_envelope_columns(self):
        """Summary RETURN includes envelope keys: total_entries,
        total_matching, top_organisms, top_metabolite_pathways,
        by_evidence_source, with_chebi/with_hmdb/with_mnxm,
        mass_min/median/max."""
        cypher, _ = self._build()
        for key in [
            "total_entries",
            "total_matching",
            "top_organisms",
            "top_metabolite_pathways",
            "by_evidence_source",
            "with_chebi",
            "with_hmdb",
            "with_mnxm",
            "mass_min",
            "mass_median",
            "mass_max",
        ]:
            assert key in cypher, f"missing envelope column: {key}"

    def test_does_not_collect_metabolite_nodes(self):
        """Memory-friendly guard: never `collect(m) AS matched`. Should
        flatten `m.organism_names` / `m.pathway_ids` instead."""
        cypher, _ = self._build()
        assert "collect(m) AS matched" not in cypher
        assert "collect(m)AS matched" not in cypher

    def test_top_organisms_uses_apoc_frequencies(self):
        """top_organisms uses apoc.coll.frequencies + UNWIND + ORDER BY DESC + LIMIT 10."""
        cypher, _ = self._build()
        assert "apoc.coll.frequencies(all_orgs)" in cypher
        # The top-10 in-Cypher trim
        assert "UNWIND" in cypher
        assert "ORDER BY count DESC" in cypher
        assert "LIMIT 10" in cypher

    def test_top_pathways_uses_keggterm_lookup(self):
        """top_pathways block does an OPTIONAL MATCH (p:KeggTerm) inside
        a CALL to look up pathway_name."""
        cypher, _ = self._build()
        assert "OPTIONAL MATCH (p:KeggTerm" in cypher
        assert "pathway_name" in cypher
        assert "CALL {" in cypher or "CALL{" in cypher

    def test_search_adds_score_columns(self):
        """Search variant adds score_max + score_median to the envelope
        via apoc.coll.max + apoc.coll.sort + median index."""
        cypher, params = self._build(search_text="glucose")
        assert "metaboliteFullText" in cypher
        assert "score_max" in cypher
        assert "score_median" in cypher
        assert "apoc.coll.max(scores)" in cypher
        assert "apoc.coll.sort(scores)" in cypher
        assert params["search"] == "glucose"


# ---------------------------------------------------------------------------
# genes_by_metabolite — Phase 1 (Stage 1 RED)
# ---------------------------------------------------------------------------



# ---------------------------------------------------------------------------
# TCDB substrate_depth migration (frozen spec
# docs/tool-specs/2026-08-20-tcdb-substrate-depth-migration.md, decisions 1–5).
# Shared helpers: whitespace-normalised deepest-attachment predicate
# (decision 4) that every transport-arm traversal must carry.
# ---------------------------------------------------------------------------

def _norm_ws(s: str) -> str:
    return " ".join(s.split())


_DEEPEST_PREDICATE = _norm_ws(
    "NOT EXISTS { MATCH (g)-[:Gene_has_tcdb_family]->(d:TcdbFamily) "
    "WHERE (d)-[:Tcdb_family_is_a_tcdb_family*1..4]->(tf) }"
)

# re-pinned: GO transport surface (spec §6.3) — the transport arm also walks
# the TCDB role edge and lands on ChemicalRole targets.
_TRANSPORT_ARM_PATTERN = (
    "-[gt:Gene_has_tcdb_family]->(tf:TcdbFamily)"
    "-[r:Tcdb_family_transports_metabolite"
    "|Tcdb_family_transports_chemical_role]->(m:Metabolite|ChemicalRole)"
)


def _assert_deepest_predicate(cypher: str, min_count: int = 1) -> None:
    n = _norm_ws(cypher).count(_DEEPEST_PREDICATE)
    assert n >= min_count, (
        f"expected >= {min_count} deepest-attachment predicate(s), got {n}"
    )


class TestBuildGenesByMetaboliteMetabolism:
    """Detail-builder tests for the metabolism arm of genes_by_metabolite.

    Imports happen inside each test so pre-impl test collection still passes.
    """

    _METS = ["kegg.compound:C00086"]
    _ORG = "Prochlorococcus MED4"

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_metabolite_metabolism,
        )
        kwargs.setdefault("metabolite_ids", self._METS)
        kwargs.setdefault("organism_names", [self._ORG])
        return build_genes_by_metabolite_metabolism(**kwargs)

    def test_match_path_metabolism_arm(self):
        """Metabolism arm: Gene → Reaction → Metabolite."""
        cypher, _ = self._build()
        assert (
            "(g:Gene)-[:Gene_catalyzes_reaction]->"
            "(r:Reaction)-[:Reaction_has_metabolite]->(m:Metabolite)"
            in cypher
        )

    def test_metabolite_ids_in_where(self):
        cypher, params = self._build()
        assert "m.id IN $metabolite_ids" in cypher
        assert params["metabolite_ids"] == self._METS

    def test_organism_fuzzy_word_match_in_where(self):
        """Mirrors the differential_expression_by_gene fuzzy organism match."""
        cypher, params = self._build()
        assert "split(toLower($organism)" not in cypher
        assert "g.organism_name IN $organism_names" in cypher
        # Wrapped in ALL(...) so all input words must be present
        assert "ALL(word IN split" not in cypher
        assert params["organism_names"] == [self._ORG]

    def test_ec_numbers_filter(self):
        cypher, params = self._build(ec_numbers=["6.3.1.2"])
        assert (
            "ANY(ec IN $ec_numbers WHERE ec IN coalesce(r.ec_numbers, []))"
            in cypher
        )
        assert params["ec_numbers"] == ["6.3.1.2"]

    def test_mass_balance_filter(self):
        cypher, params = self._build(mass_balance="balanced")
        assert "r.mass_balance = $mass_balance" in cypher
        assert params["mass_balance"] == "balanced"

    def test_metabolite_pathway_ids_filter(self):
        cypher, params = self._build(
            metabolite_pathway_ids=["kegg.pathway:ko00910"],
        )
        assert (
            "ANY(p IN $metabolite_pathway_ids "
            "WHERE p IN coalesce(m.pathway_ids, []))"
            in cypher
        )
        assert params["metabolite_pathway_ids"] == ["kegg.pathway:ko00910"]

    def test_gene_categories_filter(self):
        cypher, params = self._build(gene_categories=["Transport"])
        assert "g.gene_category IN $gene_categories" in cypher
        assert params["gene_categories"] == ["Transport"]

    def test_compact_return_columns(self):
        """Compact RETURN list per spec — 13 entries plus the two
        per-arm-null padding columns (substrate_depth, tcdb_evidence_score, tcdb_*)."""
        cypher, _ = self._build()
        for col in [
            "g.locus_tag AS locus_tag",
            "g.gene_name AS gene_name",
            "g.product AS product",
            "'metabolism' AS evidence_source",
            "r.id AS reaction_id",
            "r.name AS reaction_name",
            "coalesce(r.ec_numbers, []) AS ec_numbers",
            "r.mass_balance AS mass_balance",
            "null AS tcdb_family_id",
            "null AS tcdb_family_name",
            "m.id AS metabolite_id",
            "m.name AS metabolite_name",
            "m.formula AS metabolite_formula",
            "m.mass AS metabolite_mass",
            "m.chebi_id AS metabolite_chebi_id",
        ]:
            assert col in cypher, f"missing compact column: {col}"
        # verbose-only columns absent in compact mode
        assert "metabolite_inchikey" not in cypher
        assert "reaction_mnxr_id" not in cypher
        assert "tcdb_level_kind" not in cypher

    def test_verbose_return_columns(self):
        cypher, _ = self._build(verbose=True)
        for col in [
            "g.gene_category AS gene_category",
            "m.inchikey AS metabolite_inchikey",
            "m.smiles AS metabolite_smiles",
            "m.mnxm_id AS metabolite_mnxm_id",
            "m.hmdb_id AS metabolite_hmdb_id",
            "r.mnxr_id AS reaction_mnxr_id",
            "r.rhea_ids AS reaction_rhea_ids",
            "null AS tcdb_level_kind",
            "null AS tc_class_id",
        ]:
            assert col in cypher, f"missing verbose column: {col}"

    def test_order_by(self):
        """Per spec: ORDER BY metabolite_id, reaction_id, locus_tag."""
        cypher, _ = self._build()
        assert "ORDER BY metabolite_id, reaction_id, locus_tag" in cypher

    def test_limit_and_offset_clauses(self):
        cypher, params = self._build(limit=10, offset=5)
        assert "SKIP $offset" in cypher
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10
        assert params["offset"] == 5

    def test_no_substrate_depth_param(self):
        """Metabolism arm must not accept substrate_depth — that is
        a transport-arm-only filter per the per-arm filter scope rule."""
        with pytest.raises(TypeError):
            self._build(substrate_depth=["most_specific"])

    def test_no_old_transport_confidence_column(self):
        """Decision 1: the explorer-invented vocabulary is gone from the
        metabolism arm too (no `transport_confidence` padding column)."""
        cypher, _ = self._build()
        assert "transport_confidence" not in cypher


class TestBuildGenesByMetaboliteTransport:
    """Detail-builder tests for the transport arm of genes_by_metabolite."""

    _METS = ["kegg.compound:C00086"]
    _ORG = "Prochlorococcus MED4"

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_metabolite_transport,
        )
        kwargs.setdefault("metabolite_ids", self._METS)
        kwargs.setdefault("organism_names", [self._ORG])
        return build_genes_by_metabolite_transport(**kwargs)

    def test_match_path_transport_arm(self):
        """Transport arm: Gene → TcdbFamily → Metabolite (single-hop,
        post-rollup). Both edges are bound: `gt` (evidence_score) and `r`
        (substrate_depth)."""
        cypher, _ = self._build()
        # re-pinned: GO transport surface (spec §6.3)
        assert "(g:Gene)" + _TRANSPORT_ARM_PATTERN in cypher

    def test_metabolite_ids_in_where(self):
        cypher, params = self._build()
        assert "m.id IN $metabolite_ids" in cypher
        assert params["metabolite_ids"] == self._METS

    def test_organism_fuzzy_word_match_in_where(self):
        cypher, params = self._build()
        assert "split(toLower($organism)" not in cypher
        assert "g.organism_name IN $organism_names" in cypher
        assert params["organism_names"] == [self._ORG]

    def test_metabolite_pathway_ids_filter(self):
        cypher, params = self._build(
            metabolite_pathway_ids=["kegg.pathway:ko00910"],
        )
        assert (
            "ANY(p IN $metabolite_pathway_ids "
            "WHERE p IN coalesce(m.pathway_ids, []))"
            in cypher
        )
        assert params["metabolite_pathway_ids"] == ["kegg.pathway:ko00910"]

    def test_gene_categories_filter(self):
        cypher, params = self._build(gene_categories=["Transport"])
        assert "g.gene_category IN $gene_categories" in cypher
        assert params["gene_categories"] == ["Transport"]

    def test_no_tc_specificity_predicate_anywhere(self):
        """Grep acceptance: `level_kind = 'tc_specificity'` no longer drives
        any filter or derivation. Bare `tf.level_kind AS tcdb_level_kind`
        projections are the only level_kind reference allowed."""
        cypher, _ = self._build(verbose=True)
        assert "tc_specificity" not in cypher
        assert "tf.level_kind AS tcdb_level_kind" in cypher

    def test_no_metabolism_filters(self):
        """Transport arm must not accept metabolism-arm-only filters."""
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_metabolite_transport,
        )
        with pytest.raises(TypeError):
            build_genes_by_metabolite_transport(
                metabolite_ids=self._METS,
                organism_names=[self._ORG],
                ec_numbers=["6.3.1.2"],
            )
        with pytest.raises(TypeError):
            build_genes_by_metabolite_transport(
                metabolite_ids=self._METS,
                organism_names=[self._ORG],
                mass_balance="balanced",
            )

    def test_compact_return_columns(self):
        cypher, _ = self._build()
        for col in [
            "g.locus_tag AS locus_tag",
            "g.gene_name AS gene_name",
            "g.product AS product",
            "'transport' AS evidence_source",
            "tf.id AS tcdb_family_id",
            "coalesce(tf.display_name, tf.name) AS tcdb_family_name",
            "null AS reaction_id",
            "null AS reaction_name",
            "null AS ec_numbers",
            "null AS mass_balance",
            "m.id AS metabolite_id",
            "m.name AS metabolite_name",
            "m.formula AS metabolite_formula",
            "m.mass AS metabolite_mass",
            "m.chebi_id AS metabolite_chebi_id",
        ]:
            assert col in cypher, f"missing compact column: {col}"
        # verbose-only absent
        assert "metabolite_inchikey" not in cypher
        assert "tcdb_level_kind" not in cypher

    def test_verbose_return_columns(self):
        cypher, _ = self._build(verbose=True)
        for col in [
            "g.gene_category AS gene_category",
            "m.inchikey AS metabolite_inchikey",
            "m.smiles AS metabolite_smiles",
            "m.mnxm_id AS metabolite_mnxm_id",
            "m.hmdb_id AS metabolite_hmdb_id",
            "tf.level_kind AS tcdb_level_kind",
            "tf.tc_class_id AS tc_class_id",
            "null AS reaction_mnxr_id",
            "null AS reaction_rhea_ids",
        ]:
            assert col in cypher, f"missing verbose column: {col}"

    def test_old_vocabulary_absent(self):
        """Decision 1: no `transport_confidence` column and none of the
        explorer-invented tier strings anywhere in the Cypher."""
        cypher, _ = self._build(verbose=True)
        assert "transport_confidence" not in cypher
        assert "substrate_confirmed" not in cypher
        assert "family_inferred" not in cypher

    def test_limit_and_offset_clauses(self):
        cypher, params = self._build(limit=10, offset=5)
        assert "SKIP $offset" in cypher
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10
        assert params["offset"] == 5


class TestBuildGenesByMetaboliteSummary:
    """Single-pass envelope-builder tests for genes_by_metabolite."""

    _METS = ["kegg.compound:C00086"]
    _ORG = "Prochlorococcus MED4"

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_metabolite_summary,
        )
        kwargs.setdefault("metabolite_ids", self._METS)
        kwargs.setdefault("organism_names", [self._ORG])
        return build_genes_by_metabolite_summary(**kwargs)

    def test_unioned_match_paths_present(self):
        """Both arms appear inside a CALL{...UNION...} subquery —
        the only place a UNION is allowed (detail uses two arms api-side)."""
        cypher, _ = self._build()
        # Both MATCH paths
        assert (
            "(g:Gene)-[:Gene_catalyzes_reaction]->"
            "(r:Reaction)-[:Reaction_has_metabolite]->(m:Metabolite)"
            in cypher
        )
        assert "(g:Gene)-[gt:Gene_has_tcdb_family]->(tf:TcdbFamily)" in cypher
        assert "UNION" in cypher

    def test_returns_envelope_keys(self):
        """Per spec § build_genes_by_metabolite_summary."""
        cypher, _ = self._build()
        for key in [
            "total_matching",
            "gene_count_total",
            "reaction_count_total",
            "transporter_count_total",
            "metabolite_count_total",
            "rows_by_evidence_source",
            "rows_by_tcdb_route",
            "by_metabolite",
            "top_reactions",
            "top_tcdb_families",
            "top_gene_categories",
            "top_genes",
        ]:
            assert key in cypher, f"missing envelope key: {key}"

    def test_metabolite_ids_in_params(self):
        cypher, params = self._build()
        assert "m.id IN $metabolite_ids" in cypher
        assert params["metabolite_ids"] == self._METS

    def test_organism_fuzzy_match_in_params(self):
        cypher, params = self._build()
        assert "split(toLower($organism)" not in cypher
        assert "g.organism_name IN $organism_names" in cypher
        assert params["organism_names"] == [self._ORG]

    def test_metabolism_only_filters_propagate_to_metabolism_arm(self):
        """ec_numbers / mass_balance reach the WHERE block — and only the
        metabolism side of the UNION carries them (transport arm runs unfiltered)."""
        cypher, params = self._build(
            ec_numbers=["6.3.1.2"], mass_balance="balanced",
        )
        assert "$ec_numbers" in cypher
        assert "$mass_balance" in cypher
        assert params["ec_numbers"] == ["6.3.1.2"]
        assert params["mass_balance"] == "balanced"

    def test_uniform_filters_propagate_to_both_arms(self):
        """metabolite_pathway_ids and gene_categories narrow both arms."""
        cypher, params = self._build(
            metabolite_pathway_ids=["kegg.pathway:ko00910"],
            gene_categories=["Transport"],
        )
        assert "$metabolite_pathway_ids" in cypher
        assert "$gene_categories" in cypher
        assert params["metabolite_pathway_ids"] == ["kegg.pathway:ko00910"]
        assert params["gene_categories"] == ["Transport"]

    def test_arms_filter_skips_metabolism_arm(self):
        """arms=('transport',) suppresses the metabolism arm of the UNION."""
        cypher, _ = self._build(arms=("transport",))
        # Transport arm present
        assert "Gene_has_tcdb_family" in cypher
        # Metabolism arm path absent
        assert "Gene_catalyzes_reaction" not in cypher

    def test_arms_filter_skips_transport_arm(self):
        """arms=('metabolism',) suppresses the transport arm of the UNION."""
        cypher, _ = self._build(arms=("metabolism",))
        assert "Gene_catalyzes_reaction" in cypher
        assert "Gene_has_tcdb_family" not in cypher


# ---------------------------------------------------------------------------
# metabolites_by_gene (MBG) — Tool 3 of the chemistry slice-1 symmetric set
#
# Mirrors the GBM test classes (above), with these MBG-specific changes:
#   - anchor flips to locus_tags + organism (single-organism enforced)
#   - new metabolite_elements filter (uniform across both arms)
#   - per-arm filter scope identical to GBM (ec_numbers / mass_balance →
#     metabolism only; substrate_depth → transport only;
#     metabolite_pathway_ids / gene_categories / metabolite_ids /
#     metabolite_elements → uniform across both arms)
#   - sort uses **global precision-tier** (metabolism → most_specific →
#     inherited; tcdb_evidence_score desc within a transport tier), then
#     input-gene order, then locus_tag, then metabolite_id
#   - summary builder gains two new envelope keys: by_element + top_pathways
#
# Spec: docs/tool-specs/metabolites_by_gene.md
# ---------------------------------------------------------------------------


class TestBuildMetabolitesByGeneMetabolism:
    """Detail-builder tests for the metabolism arm of metabolites_by_gene.

    Imports happen inside each test so pre-impl test collection still passes.
    """

    _LOCUS = ["PMM0963", "PMM0964", "PMM0965"]
    _ORG = "Prochlorococcus MED4"

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_metabolism,
        )
        kwargs.setdefault("locus_tags", self._LOCUS)
        kwargs.setdefault("organism_names", [self._ORG])
        return build_metabolites_by_gene_metabolism(**kwargs)

    def test_match_path_metabolism_arm(self):
        """Metabolism arm: Gene → Reaction → Metabolite (mirror GBM)."""
        cypher, _ = self._build()
        assert (
            "(g:Gene)-[:Gene_catalyzes_reaction]->"
            "(r:Reaction)-[:Reaction_has_metabolite]->(m:Metabolite)"
            in cypher
        )

    def test_locus_tags_in_where(self):
        """Anchor: g.locus_tag IN $locus_tags."""
        cypher, params = self._build()
        assert "g.locus_tag IN $locus_tags" in cypher
        assert params["locus_tags"] == self._LOCUS

    def test_organism_fuzzy_word_match_in_where(self):
        """Mirrors the differential_expression_by_gene + GBM fuzzy organism match."""
        cypher, params = self._build()
        assert "split(toLower($organism)" not in cypher
        assert "g.organism_name IN $organism_names" in cypher
        # All input words must match
        assert "ALL(word IN split" not in cypher
        assert params["organism_names"] == [self._ORG]

    def test_ec_numbers_filter(self):
        cypher, params = self._build(ec_numbers=["3.5.1.5"])
        assert (
            "ANY(ec IN $ec_numbers WHERE ec IN coalesce(r.ec_numbers, []))"
            in cypher
        )
        assert params["ec_numbers"] == ["3.5.1.5"]

    def test_mass_balance_filter(self):
        cypher, params = self._build(mass_balance="balanced")
        assert "r.mass_balance = $mass_balance" in cypher
        assert params["mass_balance"] == "balanced"

    def test_metabolite_pathway_ids_filter(self):
        """Anchored on m.pathway_ids (KG-A5 denorm); applies uniformly."""
        cypher, params = self._build(
            metabolite_pathway_ids=["kegg.pathway:ko00910"],
        )
        assert (
            "ANY(p IN $metabolite_pathway_ids "
            "WHERE p IN coalesce(m.pathway_ids, []))"
            in cypher
        )
        assert params["metabolite_pathway_ids"] == ["kegg.pathway:ko00910"]

    def test_gene_categories_filter(self):
        cypher, params = self._build(gene_categories=["Transport"])
        assert "g.gene_category IN $gene_categories" in cypher
        assert params["gene_categories"] == ["Transport"]

    def test_metabolite_ids_filter_uniform(self):
        """metabolite_ids applies to BOTH arms uniformly (per-arm scope)."""
        cypher, params = self._build(
            metabolite_ids=["kegg.compound:C00086"],
        )
        assert "m.id IN $metabolite_ids" in cypher
        assert params["metabolite_ids"] == ["kegg.compound:C00086"]

    def test_metabolite_elements_filter_uniform(self):
        """NEW MBG filter: metabolite_elements (AND-of-presence on m.elements)."""
        cypher, params = self._build(metabolite_elements=["N"])
        assert (
            "ALL(elem IN $metabolite_elements "
            "WHERE elem IN coalesce(m.elements, []))"
            in cypher
        )
        assert params["metabolite_elements"] == ["N"]

    def test_metabolite_elements_filter_multi(self):
        """`['N', 'P']` requires both elements present (AND semantics)."""
        cypher, params = self._build(metabolite_elements=["N", "P"])
        assert (
            "ALL(elem IN $metabolite_elements "
            "WHERE elem IN coalesce(m.elements, []))"
            in cypher
        )
        assert params["metabolite_elements"] == ["N", "P"]

    def test_compact_return_columns(self):
        """Compact RETURN list — same shape as GBM compact mode (15 fields
        + per-arm-null padding columns to align with the transport arm)."""
        cypher, _ = self._build()
        for col in [
            "g.locus_tag AS locus_tag",
            "g.gene_name AS gene_name",
            "g.product AS product",
            "'metabolism' AS evidence_source",
            "r.id AS reaction_id",
            "r.name AS reaction_name",
            "coalesce(r.ec_numbers, []) AS ec_numbers",
            "r.mass_balance AS mass_balance",
            "null AS tcdb_family_id",
            "null AS tcdb_family_name",
            "m.id AS metabolite_id",
            "m.name AS metabolite_name",
            "m.formula AS metabolite_formula",
            "m.mass AS metabolite_mass",
            "m.chebi_id AS metabolite_chebi_id",
        ]:
            assert col in cypher, f"missing compact column: {col}"
        # verbose-only columns absent in compact mode
        assert "metabolite_inchikey" not in cypher
        assert "reaction_mnxr_id" not in cypher
        assert "tcdb_level_kind" not in cypher

    def test_verbose_return_columns(self):
        cypher, _ = self._build(verbose=True)
        for col in [
            "g.gene_category AS gene_category",
            "m.inchikey AS metabolite_inchikey",
            "m.smiles AS metabolite_smiles",
            "m.mnxm_id AS metabolite_mnxm_id",
            "m.hmdb_id AS metabolite_hmdb_id",
            "r.mnxr_id AS reaction_mnxr_id",
            "r.rhea_ids AS reaction_rhea_ids",
            "null AS tcdb_level_kind",
            "null AS tc_class_id",
        ]:
            assert col in cypher, f"missing verbose column: {col}"

    def test_order_by_precision_tier_then_input_index(self):
        """Per spec § Sort order: detail rows sorted by precision_tier
        (metabolism = 0), then by input gene order via apoc.coll.indexOf,
        then locus_tag, then metabolite_id.

        Metabolism arm precision_tier is constant 0 (substrate-confirmed by
        definition), so the metabolism-arm builder should still emit the
        precision-tier expression for sort consistency with the transport
        arm — or at minimum, sort by input gene index then locus_tag /
        metabolite_id. We pin the input-index expression as load-bearing.
        """
        cypher, _ = self._build()
        # Input-gene-order term — spec § Sort order step 2
        assert "apoc.coll.indexOf($locus_tags" in cypher
        # Stable secondary / tertiary order
        assert "locus_tag" in cypher
        assert "metabolite_id" in cypher

    def test_limit_and_offset_clauses(self):
        cypher, params = self._build(limit=10, offset=5)
        assert "SKIP $offset" in cypher
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10
        assert params["offset"] == 5

    def test_no_substrate_depth_param(self):
        """Per per-arm filter scope rule: metabolism arm does NOT accept
        substrate_depth — that's a transport-arm-only filter."""
        with pytest.raises(TypeError):
            self._build(substrate_depth=["most_specific"])

    def test_no_old_transport_confidence_column(self):
        cypher, _ = self._build()
        assert "transport_confidence" not in cypher


class TestBuildMetabolitesByGeneTransport:
    """Detail-builder tests for the transport arm of metabolites_by_gene."""

    _LOCUS = ["PMM0963", "PMM0964", "PMM0965"]
    _ORG = "Prochlorococcus MED4"

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_transport,
        )
        kwargs.setdefault("locus_tags", self._LOCUS)
        kwargs.setdefault("organism_names", [self._ORG])
        return build_metabolites_by_gene_transport(**kwargs)

    def test_match_path_transport_arm(self):
        """Transport arm: Gene → TcdbFamily → Metabolite (single-hop,
        post-rollup). Both edges bound: `gt` (evidence_score) + `r`
        (substrate_depth). Mirrors GBM."""
        cypher, _ = self._build()
        # re-pinned: GO transport surface (spec §6.3)
        assert "(g:Gene)" + _TRANSPORT_ARM_PATTERN in cypher

    def test_locus_tags_in_where(self):
        cypher, params = self._build()
        assert "g.locus_tag IN $locus_tags" in cypher
        assert params["locus_tags"] == self._LOCUS

    def test_organism_fuzzy_word_match_in_where(self):
        cypher, params = self._build()
        assert "split(toLower($organism)" not in cypher
        assert "g.organism_name IN $organism_names" in cypher
        assert params["organism_names"] == [self._ORG]

    def test_metabolite_pathway_ids_filter(self):
        cypher, params = self._build(
            metabolite_pathway_ids=["kegg.pathway:ko00910"],
        )
        assert (
            "ANY(p IN $metabolite_pathway_ids "
            "WHERE p IN coalesce(m.pathway_ids, []))"
            in cypher
        )
        assert params["metabolite_pathway_ids"] == ["kegg.pathway:ko00910"]

    def test_gene_categories_filter(self):
        cypher, params = self._build(gene_categories=["Transport"])
        assert "g.gene_category IN $gene_categories" in cypher
        assert params["gene_categories"] == ["Transport"]

    def test_metabolite_ids_filter_uniform(self):
        cypher, params = self._build(
            metabolite_ids=["kegg.compound:C00086"],
        )
        assert "m.id IN $metabolite_ids" in cypher
        assert params["metabolite_ids"] == ["kegg.compound:C00086"]

    def test_metabolite_elements_filter_uniform(self):
        """metabolite_elements applies uniformly to BOTH arms."""
        cypher, params = self._build(metabolite_elements=["N"])
        assert (
            "ALL(elem IN $metabolite_elements "
            "WHERE elem IN coalesce(m.elements, []))"
            in cypher
        )
        assert params["metabolite_elements"] == ["N"]

    def test_no_tc_specificity_predicate_anywhere(self):
        cypher, _ = self._build(verbose=True)
        assert "tc_specificity" not in cypher
        assert "tf.level_kind AS tcdb_level_kind" in cypher

    def test_no_metabolism_filters(self):
        """Per per-arm filter scope: transport arm rejects ec_numbers /
        mass_balance with TypeError."""
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_transport,
        )
        with pytest.raises(TypeError):
            build_metabolites_by_gene_transport(
                locus_tags=self._LOCUS,
                organism_names=[self._ORG],
                ec_numbers=["3.5.1.5"],
            )
        with pytest.raises(TypeError):
            build_metabolites_by_gene_transport(
                locus_tags=self._LOCUS,
                organism_names=[self._ORG],
                mass_balance="balanced",
            )

    def test_compact_return_columns(self):
        cypher, _ = self._build()
        for col in [
            "g.locus_tag AS locus_tag",
            "g.gene_name AS gene_name",
            "g.product AS product",
            "'transport' AS evidence_source",
            "tf.id AS tcdb_family_id",
            "coalesce(tf.display_name, tf.name) AS tcdb_family_name",
            "null AS reaction_id",
            "null AS reaction_name",
            "null AS ec_numbers",
            "null AS mass_balance",
            "m.id AS metabolite_id",
            "m.name AS metabolite_name",
            "m.formula AS metabolite_formula",
            "m.mass AS metabolite_mass",
            "m.chebi_id AS metabolite_chebi_id",
        ]:
            assert col in cypher, f"missing compact column: {col}"
        # verbose-only absent
        assert "metabolite_inchikey" not in cypher
        assert "tcdb_level_kind" not in cypher

    def test_verbose_return_columns(self):
        cypher, _ = self._build(verbose=True)
        for col in [
            "g.gene_category AS gene_category",
            "m.inchikey AS metabolite_inchikey",
            "m.smiles AS metabolite_smiles",
            "m.mnxm_id AS metabolite_mnxm_id",
            "m.hmdb_id AS metabolite_hmdb_id",
            "tf.level_kind AS tcdb_level_kind",
            "tf.tc_class_id AS tc_class_id",
            "null AS reaction_mnxr_id",
            "null AS reaction_rhea_ids",
        ]:
            assert col in cypher, f"missing verbose column: {col}"

    def test_old_vocabulary_absent(self):
        cypher, _ = self._build(verbose=True)
        assert "transport_confidence" not in cypher
        assert "substrate_confirmed" not in cypher
        assert "family_inferred" not in cypher

    def test_limit_and_offset_clauses(self):
        cypher, params = self._build(limit=10, offset=5)
        assert "SKIP $offset" in cypher
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10
        assert params["offset"] == 5


class TestBuildMetabolitesByGeneSummary:
    """Single-pass envelope-builder tests for metabolites_by_gene.

    Mirrors GBM's summary-builder contract, plus two new envelope keys:
    by_element and top_pathways.
    """

    _LOCUS = ["PMM0963", "PMM0964", "PMM0965"]
    _ORG = "Prochlorococcus MED4"

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_summary,
        )
        kwargs.setdefault("locus_tags", self._LOCUS)
        kwargs.setdefault("organism_names", [self._ORG])
        return build_metabolites_by_gene_summary(**kwargs)

    def test_unioned_match_paths_present(self):
        """Both arms appear inside a CALL{...UNION...} subquery."""
        cypher, _ = self._build()
        assert (
            "(g:Gene)-[:Gene_catalyzes_reaction]->"
            "(r:Reaction)-[:Reaction_has_metabolite]->(m:Metabolite)"
            in cypher
        )
        assert "(g:Gene)-[gt:Gene_has_tcdb_family]->(tf:TcdbFamily)" in cypher
        assert "UNION" in cypher

    def test_returns_envelope_keys(self):
        """Per spec § build_metabolites_by_gene_summary RETURN keys.

        MBG envelope mirrors GBM but flips per-entity rollups (by_gene
        instead of by_metabolite, top_metabolites instead of top_genes)
        and adds two new keys: top_metabolite_pathways + by_element.
        """
        cypher, _ = self._build()
        for key in [
            "total_matching",
            "gene_count_total",
            "reaction_count_total",
            "transporter_count_total",
            "metabolite_count_total",
            "rows_by_evidence_source",
            "rows_by_tcdb_route",
            "by_gene",
            "top_reactions",
            "top_tcdb_families",
            "top_gene_categories",
            "top_metabolites",
            "top_metabolite_pathways",
            "by_element",
        ]:
            assert key in cypher, f"missing envelope key: {key}"

    def test_locus_tags_in_params(self):
        cypher, params = self._build()
        assert "g.locus_tag IN $locus_tags" in cypher
        assert params["locus_tags"] == self._LOCUS

    def test_organism_fuzzy_match_in_params(self):
        cypher, params = self._build()
        assert "split(toLower($organism)" not in cypher
        assert "g.organism_name IN $organism_names" in cypher
        assert params["organism_names"] == [self._ORG]

    def test_metabolism_only_filters_propagate_to_metabolism_arm(self):
        """ec_numbers / mass_balance reach only the metabolism arm WHERE."""
        cypher, params = self._build(
            ec_numbers=["3.5.1.5"], mass_balance="balanced",
        )
        assert "$ec_numbers" in cypher
        assert "$mass_balance" in cypher
        assert params["ec_numbers"] == ["3.5.1.5"]
        assert params["mass_balance"] == "balanced"

    def test_uniform_filters_propagate_to_both_arms(self):
        """metabolite_pathway_ids, gene_categories, metabolite_ids,
        metabolite_elements all narrow both arms uniformly."""
        cypher, params = self._build(
            metabolite_pathway_ids=["kegg.pathway:ko00910"],
            gene_categories=["Transport"],
            metabolite_ids=["kegg.compound:C00086"],
            metabolite_elements=["N"],
        )
        assert "$metabolite_pathway_ids" in cypher
        assert "$gene_categories" in cypher
        assert "$metabolite_ids" in cypher
        assert "$metabolite_elements" in cypher
        assert params["metabolite_pathway_ids"] == ["kegg.pathway:ko00910"]
        assert params["gene_categories"] == ["Transport"]
        assert params["metabolite_ids"] == ["kegg.compound:C00086"]
        assert params["metabolite_elements"] == ["N"]

    def test_arms_filter_skips_metabolism_arm(self):
        """arms=('transport',) suppresses the metabolism arm of the UNION."""
        cypher, _ = self._build(arms=("transport",))
        assert "Gene_has_tcdb_family" in cypher
        assert "Gene_catalyzes_reaction" not in cypher

    def test_arms_filter_skips_transport_arm(self):
        """arms=('metabolism',) suppresses the transport arm of the UNION."""
        cypher, _ = self._build(arms=("metabolism",))
        assert "Gene_catalyzes_reaction" in cypher
        assert "Gene_has_tcdb_family" not in cypher

    def test_top_pathways_chemistry_filter(self):
        """top_pathways must apply the `p.reaction_count >= 3` chemistry
        filter (spec § verified Cypher example 5). Without this,
        signaling/disease pathways with 1-2 reactions would dominate."""
        cypher, _ = self._build()
        assert "p.reaction_count" in cypher
        assert ">= 3" in cypher

    def test_by_element_uses_metabolite_elements_field(self):
        """by_element rollup unwinds m.elements (KG-A3 Hill-parsed
        presence list). Per spec § verified Cypher example 6."""
        cypher, _ = self._build()
        assert "m.elements" in cypher


# ===========================================================================
# Cluster A — F1 informativeness surface (frozen spec 2026-05-04)
# ===========================================================================
# These tests pin the new behaviors from cluster-a-f1-surface.md:
# A2 surface additions across 5 builders (gene_overview + 4 ontology tools).
#
# - gene_overview (gene side): RETURN adds annotation_state +
#   informative_annotation_types; summary builder gets `by_annotation_state`.
# - gene_ontology_terms (term side, template): adds informative_only param +
#   `is_informative` row column.
# - genes_by_ontology (term side, per-builder split per spec table).
# - search_ontology (term side): adds informative_only + `is_informative`.
# - ontology_landscape (term side, default-on filter, no row column).


class TestBuildGeneOverviewF1Surface:
    """gene_overview detail: adds annotation_state + informative_annotation_types."""

    def test_compact_return_includes_annotation_state(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM1428"])
        assert "g.annotation_state AS annotation_state" in cypher

    def test_compact_return_includes_informative_annotation_types(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM1428"])
        # Coalesced to [] since the prop is sparse-default-empty per KG.
        assert "informative_annotation_types" in cypher
        assert "coalesce(g.informative_annotation_types, [])" in cypher

    def test_verbose_still_has_new_columns(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM1428"], verbose=True)
        assert "g.annotation_state AS annotation_state" in cypher
        assert "informative_annotation_types" in cypher


class TestBuildGeneOverviewSummaryF1Surface:
    """gene_overview_summary: adds by_annotation_state envelope rollup."""

    def test_summary_returns_by_annotation_state(self):
        cypher, _ = build_gene_overview_summary(locus_tags=["PMM1428"])
        assert "by_annotation_state" in cypher

    def test_summary_uses_apoc_frequencies_on_annotation_state(self):
        """Spec § Cypher: WITH ..., [g IN found | g.annotation_state] AS states
        RETURN ..., apoc.coll.frequencies(states) AS by_annotation_state."""
        cypher, _ = build_gene_overview_summary(locus_tags=["PMM1428"])
        assert "annotation_state" in cypher
        # frequencies of the annotation_state list expression
        assert "apoc.coll.frequencies" in cypher


class TestBuildGeneOntologyTermsF1Surface:
    """gene_ontology_terms (leaf + rollup builders): informative_only
    filter + is_informative row column."""

    def test_default_is_informative_in_return(self):
        """is_informative column in RETURN — always present (positive framing)."""
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
        )
        assert "is_informative" in cypher
        # Coalesce-from-sparse: 'true'/null on KG → bool via <> 'true'.
        assert "coalesce(t.is_uninformative, '') <> 'true'" in cypher

    def test_informative_only_default_false_skips_filter(self):
        """Default behavior: informative_only=False ⇒ filter NOT in WHERE."""
        cypher, params = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
        )
        # The filter predicate (used as a WHERE condition) should NOT be
        # present when informative_only is False — only the RETURN coercion.
        # Search for the WHERE-side predicate (it won't have AS is_informative).
        # We assert no filter line emits the predicate as an AND-clause.
        assert "AND coalesce(t.is_uninformative, '') <> 'true'" not in cypher
        # default param value
        assert params.get("informative_only") in (None, False)

    def test_informative_only_true_adds_where(self):
        cypher, params = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
            informative_only=True,
        )
        # Spec § filter pattern: AND coalesce(t.is_uninformative, '') <> 'true'.
        assert "AND coalesce(t.is_uninformative, '') <> 'true'" in cypher

    def test_rollup_mode_also_supports_informative_only(self):
        """Rollup mode (walk to ancestors) must thread the same filter."""
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
            mode="rollup", level=1, informative_only=True,
        )
        assert "AND coalesce(t.is_uninformative, '') <> 'true'" in cypher

    def test_rollup_mode_returns_is_informative(self):
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
            mode="rollup", level=1,
        )
        assert "is_informative" in cypher


class TestBuildGeneOntologyTermsSummaryF1Surface:
    """gene_ontology_terms_summary: informative_only filter (no row column)."""

    def test_default_does_not_filter(self):
        cypher, params = build_gene_ontology_terms_summary(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
        )
        assert "AND coalesce(t.is_uninformative, '') <> 'true'" not in cypher

    def test_informative_only_true_adds_where(self):
        cypher, _ = build_gene_ontology_terms_summary(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
            informative_only=True,
        )
        assert "AND coalesce(t.is_uninformative, '') <> 'true'" in cypher

    def test_rollup_summary_supports_informative_only(self):
        cypher, _ = build_gene_ontology_terms_summary(
            locus_tags=["PMM0001"], ontology="go_bp", organism_name="Test Org",
            mode="rollup", level=1, informative_only=True,
        )
        assert "AND coalesce(t.is_uninformative, '') <> 'true'" in cypher


class TestBuildSearchOntologyF1Surface:
    """search_ontology: informative_only filter + is_informative row column."""

    def test_default_returns_is_informative_column(self):
        cypher, _ = build_search_ontology(ontology="go_bp", search_text="test")
        assert "is_informative" in cypher
        assert "coalesce(t.is_uninformative, '') <> 'true'" in cypher

    def test_default_does_not_filter(self):
        """informative_only=False (default) ⇒ no filter in WHERE."""
        cypher, _ = build_search_ontology(ontology="go_bp", search_text="test")
        # No predicate-side filter (only the RETURN coercion as `is_informative`).
        # The where-side filter clause must be absent.
        assert "t.is_uninformative" in cypher  # only in RETURN coalesce
        # Confirm there's no standalone WHERE-side filter clause; the only
        # appearance is the RETURN-side coalesce.
        assert cypher.count("coalesce(t.is_uninformative, '') <> 'true'") == 1

    def test_informative_only_true_adds_where_clause(self):
        cypher, _ = build_search_ontology(
            ontology="go_bp", search_text="test", informative_only=True,
        )
        # Now appears at least twice: once in WHERE-side filter, once in RETURN.
        assert cypher.count("coalesce(t.is_uninformative, '') <> 'true'") >= 2

    def test_pfam_union_threads_filter_into_both_branches(self):
        """Pfam uses CALL { ... UNION ALL ... } structure; filter must apply
        in both UNION branches when informative_only=True."""
        cypher, _ = build_search_ontology(
            ontology="pfam", search_text="test", informative_only=True,
        )
        # The filter must appear in both UNION branches AND in the
        # outer RETURN coalesce — so total ≥ 3.
        assert cypher.count("coalesce(t.is_uninformative, '') <> 'true'") >= 3


class TestBuildSearchOntologySummaryF1Surface:
    """search_ontology_summary: informative_only filter (no row column)."""

    def test_default_does_not_filter(self):
        cypher, _ = build_search_ontology_summary(
            ontology="go_bp", search_text="test",
        )
        assert "coalesce(t.is_uninformative, '') <> 'true'" not in cypher

    def test_informative_only_true_adds_where(self):
        cypher, _ = build_search_ontology_summary(
            ontology="go_bp", search_text="test", informative_only=True,
        )
        assert "coalesce(t.is_uninformative, '') <> 'true'" in cypher


class TestBuildGenesByOntologyF1Surface:
    """genes_by_ontology: split per-builder per spec table.

    | Builder | filter | row column |
    |---|---|---|
    | validate | No | No |
    | match-stage helper | Yes (shared) | n/a |
    | detail | inherited | Yes |
    | per_term | inherited | Yes |
    | per_gene | inherited | No |
    """

    # ---- validate: no filter, no row column ---------------------------------
    def test_validate_does_not_emit_filter(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_validate,
        )
        cypher, _ = build_genes_by_ontology_validate(
            term_ids=["go:0006260"], ontology="go_bp", level=1,
        )
        # Validate reports input IDs as-is regardless of informativeness.
        assert "is_uninformative" not in cypher
        assert "is_informative" not in cypher

    # ---- match-stage helper: filter when informative_only=True --------------
    def test_match_stage_default_omits_filter(self):
        from multiomics_explorer.kg.queries_lib import (
            _genes_by_ontology_match_stage,
        )
        cypher, _ = _genes_by_ontology_match_stage(
            ontology="go_bp", organisms="Test Org",
            level=1, term_ids=None,
        )
        assert "coalesce(t.is_uninformative, '') <> 'true'" not in cypher

    def test_match_stage_appends_filter_when_informative_only(self):
        """Spec § per-builder table: shared helper appends
        `AND ($informative_only = false OR coalesce(t.is_uninformative, '') <> 'true')`
        before the size_filter WITH (term-level filter must apply before
        size collapse)."""
        from multiomics_explorer.kg.queries_lib import (
            _genes_by_ontology_match_stage,
        )
        cypher, _ = _genes_by_ontology_match_stage(
            ontology="go_bp", organisms="Test Org",
            level=1, term_ids=None, informative_only=True,
        )
        assert "coalesce(t.is_uninformative, '') <> 'true'" in cypher

    def test_match_stage_filter_before_size_collapse(self):
        """Filter must apply BEFORE the `WITH t, collect(DISTINCT g) AS term_genes`
        size-collapse stage (otherwise it would filter on collapsed nodes)."""
        from multiomics_explorer.kg.queries_lib import (
            _genes_by_ontology_match_stage,
        )
        cypher, _ = _genes_by_ontology_match_stage(
            ontology="go_bp", organisms="Test Org",
            level=1, term_ids=None, informative_only=True,
        )
        idx_filter = cypher.find("coalesce(t.is_uninformative, '') <> 'true'")
        idx_collapse = cypher.find("collect(DISTINCT g) AS term_genes")
        assert idx_filter != -1 and idx_collapse != -1
        assert idx_filter < idx_collapse

    # ---- detail: inherits filter, adds is_informative row column ------------
    def test_detail_default_is_informative_in_return(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="go_bp", organism="Test Org",
            level=1, min_gene_set_size=5, max_gene_set_size=500,
        ))
        assert "is_informative" in cypher
        assert "coalesce(t.is_uninformative, '') <> 'true'" in cypher

    def test_detail_default_omits_filter(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="go_bp", organism="Test Org",
            level=1, min_gene_set_size=5, max_gene_set_size=500,
        ))
        # Only the RETURN-side coalesce appears once; no WHERE-side filter.
        assert cypher.count("coalesce(t.is_uninformative, '') <> 'true'") == 1

    def test_detail_threads_informative_only(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="go_bp", organism="Test Org",
            level=1, min_gene_set_size=5, max_gene_set_size=500,
            informative_only=True,
        ))
        # Now we expect ≥2 — once in WHERE filter, once in RETURN coalesce.
        assert cypher.count("coalesce(t.is_uninformative, '') <> 'true'") >= 2

    # ---- per_term: inherits filter, adds is_informative row column ----------
    def test_per_term_default_is_informative_in_return(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_term,
        )
        cypher, _ = build_genes_by_ontology_per_term(
            ontology="go_bp", organism="Test Org",
            level=1, min_gene_set_size=5, max_gene_set_size=500,
        )
        assert "is_informative" in cypher

    def test_per_term_threads_informative_only(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_term,
        )
        cypher, _ = build_genes_by_ontology_per_term(
            ontology="go_bp", organism="Test Org",
            level=1, min_gene_set_size=5, max_gene_set_size=500,
            informative_only=True,
        )
        assert cypher.count("coalesce(t.is_uninformative, '') <> 'true'") >= 2

    # ---- per_gene: inherits filter, NO row column ---------------------------
    def test_per_gene_does_not_emit_is_informative_column(self):
        """Per-gene rows are per gene, not per term — `is_informative` is
        a per-term flag, so the row column does NOT belong here."""
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_gene,
        )
        cypher, _ = build_genes_by_ontology_per_gene(
            ontology="go_bp", organism="Test Org",
            level=1, min_gene_set_size=5, max_gene_set_size=500,
        )
        assert "is_informative" not in cypher

    def test_per_gene_threads_informative_only_filter(self):
        """Filter still threads through (via shared helper) even though no
        row column — narrows which terms count toward this gene."""
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_gene,
        )
        cypher, _ = build_genes_by_ontology_per_gene(
            ontology="go_bp", organism="Test Org",
            level=1, min_gene_set_size=5, max_gene_set_size=500,
            informative_only=True,
        )
        assert "coalesce(t.is_uninformative, '') <> 'true'" in cypher


class TestBuildOntologyLandscapeF1Surface:
    """ontology_landscape: informative_only filter, default-on (True).

    Spec decision 3: ontology_landscape opts OUT (default True), opt-in via
    informative_only=False.
    No row-level `is_informative` (landscape is aggregated per ontology x level).
    """

    def test_default_filters_uninformative_terms(self):
        """Default `informative_only=True` ⇒ filter present in WHERE."""
        cypher, _ = build_ontology_landscape(
            ontology="cyanorak_role", organism_name="Prochlorococcus MED4",
        )
        assert "coalesce(t.is_uninformative, '') <> 'true'" in cypher

    def test_opt_out_omits_filter(self):
        cypher, _ = build_ontology_landscape(
            ontology="cyanorak_role", organism_name="Prochlorococcus MED4",
            informative_only=False,
        )
        assert "coalesce(t.is_uninformative, '') <> 'true'" not in cypher

    def test_no_is_informative_row_column(self):
        """ontology_landscape returns aggregated stats — no per-term rows.
        is_informative does NOT appear in RETURN."""
        cypher, _ = build_ontology_landscape(
            ontology="cyanorak_role", organism_name="Prochlorococcus MED4",
        )
        assert " AS is_informative" not in cypher


# ===========================================================================
# A3 — Enrichment defaults: pathway_enrichment + cluster_enrichment thread
# `informative_only` through to genes_by_ontology (frozen spec 2026-05-04).
# ===========================================================================
# The query builders themselves are unchanged for A3 — the existing
# build_genes_by_ontology_* helpers already support `informative_only` (covered
# by TestBuildGenesByOntologyF1Surface above). These tests pin the api-layer
# threading: when api.pathway_enrichment / api.cluster_enrichment invoke
# genes_by_ontology, the `informative_only` kwarg must flow through verbatim,
# defaulting to True per spec.


def _patch_enrichment_preflight(monkeypatch):
    """Stub the live-KG preflight calls that pathway_enrichment /
    cluster_enrichment make before their (already-mocked) DE / cluster
    inputs builders run — organism resolution, ontology level-range lookup,
    and (inside de_enrichment_inputs) experiment-metadata lookup — so these
    unit tests never touch Neo4j (llm-review 2b.1 finding I1; same helper
    as tests/unit/test_api_functions.py, duplicated here because these two
    classes mock pathway_enrichment / cluster_enrichment the same way but
    live in a separate test module).
    """
    import multiomics_explorer.api.functions as api
    import multiomics_explorer.analysis.enrichment as enr
    monkeypatch.setattr(
        api, "_validate_organism_inputs",
        lambda *a, **k: "Prochlorococcus MED4",
    )
    monkeypatch.setattr(api, "_ontology_max_level", lambda ontology, conn: 3)
    monkeypatch.setattr(enr, "_call_list_experiments", lambda **k: {})


class TestPathwayEnrichmentBuilderInformativeOnly:
    """api.pathway_enrichment threads `informative_only` to genes_by_ontology.

    The query-builder layer is untouched (genes_by_ontology builders already
    accept the param via TestBuildGenesByOntologyF1Surface). These mock-based
    tests pin the orchestration: every internal genes_by_ontology call must
    receive the caller's `informative_only` value.
    """

    @pytest.fixture(autouse=True)
    def _enrichment_preflight(self, monkeypatch):
        _patch_enrichment_preflight(monkeypatch)

    @staticmethod
    def _stub_de_result(rows=()):
        return {
            "organism_name": "MED4",
            "results": list(rows),
            "not_found": [], "not_matched": [], "no_expression": [],
        }

    @staticmethod
    def _stub_gbo_result(rows=()):
        return {
            "ontology": "cyanorak_role", "organism_name": "MED4",
            "results": list(rows),
            "not_found": [], "wrong_ontology": [],
            "wrong_level": [], "filtered_out": [],
        }

    def test_default_threads_informative_only_true(self, monkeypatch):
        """Spec § Default value: `informative_only: bool = True` on both tools.
        The internal genes_by_ontology call must receive informative_only=True
        when the caller passes nothing (the new default)."""
        from multiomics_explorer.api import pathway_enrichment
        import multiomics_explorer.api.functions as f

        captured: dict = {}

        def _gbo(**kwargs):
            captured.update(kwargs)
            return self._stub_gbo_result()

        monkeypatch.setattr(
            f, "differential_expression_by_gene",
            lambda **_: self._stub_de_result(),
        )
        monkeypatch.setattr(f, "genes_by_ontology", _gbo)

        pathway_enrichment(
            organism="MED4", experiment_ids=["exp1"],
            ontology="cyanorak_role", level=1,
        )
        assert "informative_only" in captured, (
            "pathway_enrichment must thread informative_only to genes_by_ontology"
        )
        assert captured["informative_only"] is True, (
            "Default informative_only must be True (spec § Default value)"
        )

    def test_explicit_false_threads_through(self, monkeypatch):
        """Caller opt-out (`informative_only=False`) must reach genes_by_ontology
        unchanged."""
        from multiomics_explorer.api import pathway_enrichment
        import multiomics_explorer.api.functions as f

        captured: dict = {}

        def _gbo(**kwargs):
            captured.update(kwargs)
            return self._stub_gbo_result()

        monkeypatch.setattr(
            f, "differential_expression_by_gene",
            lambda **_: self._stub_de_result(),
        )
        monkeypatch.setattr(f, "genes_by_ontology", _gbo)

        pathway_enrichment(
            organism="MED4", experiment_ids=["exp1"],
            ontology="cyanorak_role", level=1,
            informative_only=False,
        )
        assert captured.get("informative_only") is False

    def test_explicit_true_threads_through(self, monkeypatch):
        from multiomics_explorer.api import pathway_enrichment
        import multiomics_explorer.api.functions as f

        captured: dict = {}

        def _gbo(**kwargs):
            captured.update(kwargs)
            return self._stub_gbo_result()

        monkeypatch.setattr(
            f, "differential_expression_by_gene",
            lambda **_: self._stub_de_result(),
        )
        monkeypatch.setattr(f, "genes_by_ontology", _gbo)

        pathway_enrichment(
            organism="MED4", experiment_ids=["exp1"],
            ontology="cyanorak_role", level=1,
            informative_only=True,
        )
        assert captured.get("informative_only") is True


class TestClusterEnrichmentBuilderInformativeOnly:
    """api.cluster_enrichment threads `informative_only` to genes_by_ontology.

    Parallel to TestPathwayEnrichmentBuilderInformativeOnly — same param,
    same threading pattern. Builders themselves unchanged.
    """

    @pytest.fixture(autouse=True)
    def _enrichment_preflight(self, monkeypatch):
        _patch_enrichment_preflight(monkeypatch)

    @staticmethod
    def _stub_inputs(gene_sets=None, not_found=(), not_matched=()):
        from multiomics_explorer.analysis.enrichment import EnrichmentInputs
        if gene_sets is None:
            gene_sets = {"Cluster A": ["PMM0001", "PMM0002"]}
        return EnrichmentInputs(
            organism_name="MED4",
            gene_sets=gene_sets,
            background={"Cluster A": ["PMM0001", "PMM0002", "PMM0003"]},
            cluster_metadata={"Cluster A": {
                "cluster_id": "gc:1", "cluster_name": "Cluster A",
                "member_count": 2,
            }},
            not_found=list(not_found),
            not_matched=list(not_matched),
            no_expression=[],
            clusters_skipped=[],
            analysis_metadata={
                "analysis_id": "ca:test", "analysis_name": "Test",
                "cluster_method": "kmeans", "cluster_type": "diel_cycle",
                "omics_type": "transcriptomics",
                "treatment_type": ["light_dark"],
                "background_factors": [], "growth_phases": [],
                "experiment_ids": ["exp:1"],
            },
        )

    @staticmethod
    def _stub_gbo_result(rows=()):
        return {
            "ontology": "cyanorak_role", "organism_name": "MED4",
            "results": list(rows),
            "not_found": [], "wrong_ontology": [],
            "wrong_level": [], "filtered_out": [],
        }

    def test_default_threads_informative_only_true(self, monkeypatch):
        from multiomics_explorer.api import cluster_enrichment
        import multiomics_explorer.api.functions as f
        import multiomics_explorer.analysis.enrichment as enr

        captured: dict = {}

        def _gbo(**kwargs):
            captured.update(kwargs)
            return self._stub_gbo_result()

        monkeypatch.setattr(
            enr, "cluster_enrichment_inputs",
            lambda **_: self._stub_inputs(),
        )
        monkeypatch.setattr(f, "genes_by_ontology", _gbo)

        cluster_enrichment(
            analysis_id="ca:test", organism="MED4",
            ontology="cyanorak_role", level=1,
            pvalue_cutoff=0.99,
        )
        assert "informative_only" in captured, (
            "cluster_enrichment must thread informative_only to genes_by_ontology"
        )
        assert captured["informative_only"] is True, (
            "Default informative_only must be True (spec § Default value)"
        )

    def test_explicit_false_threads_through(self, monkeypatch):
        from multiomics_explorer.api import cluster_enrichment
        import multiomics_explorer.api.functions as f
        import multiomics_explorer.analysis.enrichment as enr

        captured: dict = {}

        def _gbo(**kwargs):
            captured.update(kwargs)
            return self._stub_gbo_result()

        monkeypatch.setattr(
            enr, "cluster_enrichment_inputs",
            lambda **_: self._stub_inputs(),
        )
        monkeypatch.setattr(f, "genes_by_ontology", _gbo)

        cluster_enrichment(
            analysis_id="ca:test", organism="MED4",
            ontology="cyanorak_role", level=1,
            informative_only=False, pvalue_cutoff=0.99,
        )
        assert captured.get("informative_only") is False

    def test_explicit_true_threads_through(self, monkeypatch):
        from multiomics_explorer.api import cluster_enrichment
        import multiomics_explorer.api.functions as f
        import multiomics_explorer.analysis.enrichment as enr

        captured: dict = {}

        def _gbo(**kwargs):
            captured.update(kwargs)
            return self._stub_gbo_result()

        monkeypatch.setattr(
            enr, "cluster_enrichment_inputs",
            lambda **_: self._stub_inputs(),
        )
        monkeypatch.setattr(f, "genes_by_ontology", _gbo)

        cluster_enrichment(
            analysis_id="ca:test", organism="MED4",
            ontology="cyanorak_role", level=1,
            informative_only=True, pvalue_cutoff=0.99,
        )
        assert captured.get("informative_only") is True


# ===========================================================================
# Phase 1 — P0 pass-through plumbing (metabolites surface refresh)
# Spec: docs/tool-specs/2026-05-05-phase1-pass-through-plumbing.md
# 6 tools, all additive. Imports happen inside each test so collection
# still passes pre-impl.
# ===========================================================================


class TestBuildGeneOverviewPhase1Plumbing:
    """gene_overview detail: adds reaction_count + catalyzed_metabolite_count +
    evidence_sources per row, plus the TCDB gene-level surface
    (tcdb_evidence_score_max / transported_metabolite_count /
    transport_substrate_resolution — substrate_depth migration 2026-08). Path-existence subqueries
    derive evidence_sources (NOT a metabolite-level rollup) — see spec §6.1.
    Catalysis-arm rename (2026-08-19): metabolite_count →
    catalyzed_metabolite_count (KG-SYNC-001; catalysis-arm-only count)."""

    def test_compact_returns_reaction_count(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM0001"])
        assert "coalesce(g.reaction_count, 0) AS reaction_count" in cypher

    def test_compact_returns_catalyzed_metabolite_count(self):
        """catalyzed_metabolite_count is catalysis-arm-only (reaction path),
        sourced from precomputed Gene.catalyzed_metabolite_count."""
        cypher, _ = build_gene_overview(locus_tags=["PMM0001"])
        assert ("coalesce(g.catalyzed_metabolite_count, 0) "
                "AS catalyzed_metabolite_count") in cypher

    def test_transporter_count_removed(self):
        """substrate_depth migration: `transporter_count` (= all TCDB
        attachments incl. superseded ancestors) is the wrong multiplicity
        under the deepest-attachment rule and is removed."""
        cypher, _ = build_gene_overview(locus_tags=["PMM0001"], verbose=True)
        assert "transporter_count" not in cypher
        # `tcdb_family_count` (deepest-attachment precompute) is the
        # replacement column; only the old name must stay gone.

    def test_compact_returns_transported_metabolite_count(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM0001"])
        assert ("coalesce(g.transported_metabolite_count, 0) "
                "AS transported_metabolite_count") in cypher

    def test_compact_returns_evidence_sources(self):
        """evidence_sources column present in RETURN."""
        cypher, _ = build_gene_overview(locus_tags=["PMM0001"])
        assert "evidence_sources" in cypher

    def test_evidence_sources_uses_path_existence(self):
        """Spec §6.1: path-existence subqueries (EXISTS { MATCH ... }) — NOT a
        rollup over m.evidence_sources. Without this, transport-only genes
        falsely tag as 'metabolism'."""
        cypher, _ = build_gene_overview(locus_tags=["PMM0001"])
        assert "EXISTS" in cypher
        # Both edges must be referenced for the path-existence subqueries
        assert "Gene_catalyzes_reaction" in cypher
        assert "Reaction_has_metabolite" in cypher
        assert "Gene_has_tcdb_family" in cypher
        assert "Tcdb_family_transports_metabolite" in cypher

    def test_evidence_sources_metabolomics_gated_by_measured(self):
        """metabolomics evidence requires reachable metabolite with
        measured_assay_count > 0 (path-existence + measurement gate)."""
        cypher, _ = build_gene_overview(locus_tags=["PMM0001"])
        assert "measured_assay_count" in cypher

    def test_verbose_still_has_chemistry_columns(self):
        """Verbose mode keeps all the chemistry columns (TCDB cleanup: the
        score / resolution columns are gone, see TestTcdbCleanupGeneOverview)."""
        cypher, _ = build_gene_overview(locus_tags=["PMM0001"], verbose=True)
        assert "reaction_count" in cypher
        assert "catalyzed_metabolite_count" in cypher
        assert "transported_metabolite_count" in cypher
        assert "evidence_sources" in cypher

class TestBuildGeneOverviewSummaryPhase1Plumbing:
    """gene_overview_summary: adds has_chemistry envelope key."""

    def test_summary_returns_has_chemistry(self):
        cypher, _ = build_gene_overview_summary(locus_tags=["PMM0001"])
        assert "has_chemistry" in cypher

class TestBuildListPublicationsPhase1Plumbing:
    """list_publications detail: pass-through additions for measurement
    rollup fields on Publication node (spec §6.2)."""

    def test_compact_returns_metabolite_count(self):
        cypher, _ = build_list_publications()
        assert "coalesce(p.metabolite_count, 0) AS metabolite_count" in cypher

    def test_compact_returns_metabolite_assay_count(self):
        cypher, _ = build_list_publications()
        assert (
            "coalesce(p.metabolite_assay_count, 0) AS metabolite_assay_count"
            in cypher
        )

    def test_compact_returns_metabolite_compartments(self):
        """List sparse-default convention — coalesce to []."""
        cypher, _ = build_list_publications()
        assert (
            "coalesce(p.metabolite_compartments, []) AS metabolite_compartments"
            in cypher
        )

    def test_search_branch_also_has_metabolite_fields(self):
        """Both no-search and fulltext branches surface the new pass-throughs."""
        cypher, _ = build_list_publications(search_text="metabolite")
        assert "metabolite_count" in cypher
        assert "metabolite_assay_count" in cypher
        assert "metabolite_compartments" in cypher


class TestBuildListExperimentsPhase1Plumbing:
    """list_experiments detail: same shape as 6.2, pass-through from
    Experiment node properties (spec §6.3)."""

    def test_compact_returns_metabolite_count(self):
        cypher, _ = build_list_experiments()
        assert "coalesce(e.metabolite_count, 0) AS metabolite_count" in cypher

    def test_compact_returns_metabolite_assay_count(self):
        cypher, _ = build_list_experiments()
        assert (
            "coalesce(e.metabolite_assay_count, 0) AS metabolite_assay_count"
            in cypher
        )

    def test_compact_returns_metabolite_compartments(self):
        cypher, _ = build_list_experiments()
        assert (
            "coalesce(e.metabolite_compartments, []) AS metabolite_compartments"
            in cypher
        )

    def test_search_branch_also_has_metabolite_fields(self):
        cypher, _ = build_list_experiments(search_text="metabolite")
        assert "metabolite_count" in cypher
        assert "metabolite_assay_count" in cypher
        assert "metabolite_compartments" in cypher


class TestBuildListOrganismsPhase1Plumbing:
    """list_organisms detail: adds measured_metabolite_count per row.
    Summary: adds by_measurement_capability binary envelope rollup
    (spec §6.4)."""

    def test_detail_returns_measured_metabolite_count(self):
        cypher, _ = build_list_organisms()
        assert (
            "coalesce(o.measured_metabolite_count, 0) AS measured_metabolite_count"
            in cypher
        )

    def test_detail_returns_transported_metabolite_count(self):
        """substrate_depth migration: per-row transported_metabolite_count
        (deepest-attachment transport breadth; pairs with
        catalyzed_metabolite_count)."""
        cypher, _ = build_list_organisms()
        assert (
            "coalesce(o.transported_metabolite_count, 0) AS transported_metabolite_count"
            in cypher
        )

    def test_summary_returns_by_measurement_capability(self):
        cypher, _ = build_list_organisms_summary()
        assert "by_measurement_capability" in cypher

    def test_summary_capability_uses_binary_buckets(self):
        """Spec §6.4: binary 2-bucket count {has_metabolomics, no_metabolomics}.
        Summary builder must reference both bucket names."""
        cypher, _ = build_list_organisms_summary()
        assert "has_metabolomics" in cypher
        assert "no_metabolomics" in cypher

    def test_summary_capability_thresholds_on_measured_count(self):
        """Both buckets gate on measured_metabolite_count > 0 / = 0."""
        cypher, _ = build_list_organisms_summary()
        # Either form is acceptable; both must reference the prop.
        assert "measured_metabolite_count" in cypher


class TestBuildListMetabolitesPhase1Plumbing:
    """list_metabolites detail: pass-through additions for 4 measurement
    fields. Summary: adds by_measurement_coverage envelope (spec §6.6)."""

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import build_list_metabolites
        return build_list_metabolites(**kwargs)

    def _build_summary(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_list_metabolites_summary,
        )
        return build_list_metabolites_summary(**kwargs)

    def test_detail_returns_measured_assay_count(self):
        cypher, _ = self._build()
        assert (
            "coalesce(m.measured_assay_count, 0) AS measured_assay_count"
            in cypher
        )

    def test_detail_returns_measured_paper_count(self):
        cypher, _ = self._build()
        assert (
            "coalesce(m.measured_paper_count, 0) AS measured_paper_count"
            in cypher
        )

    def test_detail_returns_measured_organisms(self):
        """Sparse-default convention — coalesce to []."""
        cypher, _ = self._build()
        assert (
            "coalesce(m.measured_organisms, []) AS measured_organisms"
            in cypher
        )

    def test_detail_returns_measured_compartments(self):
        """KG-MET-016 closed; populated on all 107 measured metabolites,
        defaults to [] on the 3111 unmeasured (spec §6.6)."""
        cypher, _ = self._build()
        assert (
            "coalesce(m.measured_compartments, []) AS measured_compartments"
            in cypher
        )

    def test_search_branch_also_has_measurement_fields(self):
        """Search variant of detail builder threads the 4 measurement
        fields just like the no-search branch."""
        cypher, _ = self._build(search_text="glucose")
        assert "measured_assay_count" in cypher
        assert "measured_paper_count" in cypher
        assert "measured_organisms" in cypher
        assert "measured_compartments" in cypher

    def test_summary_paper_counts_skip_optional_null_row(self):
        """An empty filter leaves one null `m` from OPTIONAL MATCH; it must
        not land in by_paper_count as a phantom paper_count=0 metabolite."""
        for kw in ({}, {"search_text": "glucose"}):
            cypher, _ = self._build_summary(**kw)
            assert ("collect(CASE WHEN m IS NOT NULL THEN "
                    "coalesce(m.measured_paper_count, 0) END) AS paper_counts"
                    ) in cypher
            assert "collect(coalesce(m.measured_paper_count, 0))" not in cypher

    def test_summary_returns_by_measurement_coverage(self):
        cypher, _ = self._build_summary()
        assert "by_measurement_coverage" in cypher

    def test_summary_coverage_has_paper_count_subkey(self):
        """Spec §6.6: by_measurement_coverage envelope = {by_paper_count, by_compartment}."""
        cypher, _ = self._build_summary()
        # The Cypher must surface both sub-rollup keys somewhere.
        assert "by_paper_count" in cypher

    def test_summary_coverage_has_compartment_subkey(self):
        cypher, _ = self._build_summary()
        # by_compartment from the measurement rollup (distinct from any DM
        # by_compartment elsewhere in the codebase — list_metabolites doesn't
        # carry DM rollups). The literal substring must appear.
        assert "by_compartment" in cypher


class TestBuildListOmicsTypes:
    """New filter_values branch: omics_type. Returns canonical OMICS_TYPE
    enum incl. METABOLOMICS (spec §6.5)."""

    def test_builder_function_exists(self):
        """build_list_omics_types must be importable from queries_lib."""
        from multiomics_explorer.kg.queries_lib import build_list_omics_types
        assert callable(build_list_omics_types)

    def test_returns_value_and_count_columns(self):
        from multiomics_explorer.kg.queries_lib import build_list_omics_types
        cypher, params = build_list_omics_types()
        # Conventional value/count return shape (matches sibling builders).
        assert "value" in cypher
        assert "count" in cypher
        assert params == {}

    def test_sources_from_experiment(self):
        """omics_type counts come from Experiment.omics_type."""
        from multiomics_explorer.kg.queries_lib import build_list_omics_types
        cypher, _ = build_list_omics_types()
        assert "Experiment" in cypher
        assert "omics_type" in cypher


class TestBuildListEvidenceSources:
    """New filter_values branch: evidence_source. Returns metabolism /
    transport / metabolomics with counts (spec §6.5)."""

    def test_builder_function_exists(self):
        from multiomics_explorer.kg.queries_lib import (
            build_list_evidence_sources,
        )
        assert callable(build_list_evidence_sources)

    def test_returns_value_and_count_columns(self):
        from multiomics_explorer.kg.queries_lib import (
            build_list_evidence_sources,
        )
        cypher, params = build_list_evidence_sources()
        assert "value" in cypher
        assert "count" in cypher
        assert params == {}

    def test_sources_from_metabolite_evidence_sources(self):
        """Counts derive from Metabolite.evidence_sources array."""
        from multiomics_explorer.kg.queries_lib import (
            build_list_evidence_sources,
        )
        cypher, _ = build_list_evidence_sources()
        assert "Metabolite" in cypher
        assert "evidence_sources" in cypher


# ===========================================================================
# Phase 2 — Cross-cutting renames + filter additions (frozen spec
# 2026-05-05-phase2-cross-cutting-renames.md). Stage 1 RED — failing tests.
# ===========================================================================
# 4 items:
#   1. list_metabolites: rename `search` Python kwarg → `search_text`
#      (Cypher param `$search` stays — internal fulltext-index arg).
#   2. list_metabolites + metabolites_by_gene: rename envelope
#      `top_pathways` → `top_metabolite_pathways`; per-element keys
#      `pathway_id`/`pathway_name` → `metabolite_pathway_id`/
#      `metabolite_pathway_name`. Other element keys unchanged.
#   3. list_metabolites + genes_by_metabolite + metabolites_by_gene:
#      add `exclude_metabolite_ids: list[str] | None = None` filter.
#      Cypher fragment: `(NOT (m.id IN $exclude_metabolite_ids))` —
#      parens are LOAD-BEARING (CyVer false-positive on unparenthesized
#      form when combined with another `IN` clause; spec §6.3 verified
#      against live KG 2026-05-05).
#   4. differential_expression_by_gene: add `direction='both'` branch
#      emitting `r.expression_status IN ['significant_up',
#      'significant_down']`.
# ===========================================================================


# --- Item 1 — search_text rename on list_metabolites detail builder ---


class TestBuildListMetabolitesPhase2SearchText:
    """Phase 2 Item 1 — `search` Python kwarg renames to `search_text`.

    The Cypher param name `$search` (passed to
    `db.index.fulltext.queryNodes('metaboliteFullText', $search)`) is
    internal and stays unchanged — only the Python kwarg renames.
    """

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import build_list_metabolites
        return build_list_metabolites(**kwargs)

    def test_search_text_param_threads(self):
        """Builder accepts `search_text=` kwarg and produces fulltext Cypher."""
        cypher, params = self._build(search_text="glucose")
        # Fulltext-index entrypoint preserved
        assert "metaboliteFullText" in cypher
        assert "YIELD node AS m, score" in cypher
        # Internal Cypher param name `$search` stays unchanged
        assert "$search" in cypher
        # Param value flows under the same Cypher key
        assert params["search"] == "glucose"

    def test_search_text_kwarg_only(self):
        """The old `search=` kwarg is gone — TypeError on unexpected kwarg."""
        with pytest.raises(TypeError):
            self._build(search="glucose")


class TestBuildListMetabolitesSummaryPhase2SearchText:
    """Phase 2 Item 1 — same rename on the summary builder."""

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_list_metabolites_summary,
        )
        return build_list_metabolites_summary(**kwargs)

    def test_search_text_param_threads(self):
        cypher, params = self._build(search_text="glucose")
        assert "metaboliteFullText" in cypher
        assert "$search" in cypher
        assert params["search"] == "glucose"


# --- Item 2 — top_metabolite_pathways rename ---


class TestBuildListMetabolitesSummaryPhase2TopMetabolitePathways:
    """Phase 2 Item 2 — RETURN aliases rename for list_metabolites summary.

    Spec §6.2: rename envelope key `top_pathways` →
    `top_metabolite_pathways`; rename per-element keys `pathway_id` /
    `pathway_name` → `metabolite_pathway_id` / `metabolite_pathway_name`.
    Other element keys (`count`) unchanged.
    """

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_list_metabolites_summary,
        )
        return build_list_metabolites_summary(**kwargs)

    def test_top_metabolite_pathways_alias(self):
        """RETURN aliases use the renamed envelope key + element keys."""
        cypher, _ = self._build()
        assert "top_metabolite_pathways" in cypher
        assert "metabolite_pathway_id" in cypher
        assert "metabolite_pathway_name" in cypher

    def test_old_aliases_absent(self):
        """Old `top_pathways` envelope alias and `pathway_id`/`pathway_name`
        per-element aliases must not appear in the renamed Cypher."""
        cypher, _ = self._build()
        # Pin the absence of the old element-key aliases (`AS pathway_id`,
        # `AS pathway_name`). A bare `pathway_id` substring would over-match
        # legitimate property reads on the metabolite (e.g. `m.pathway_ids`).
        assert "AS pathway_id" not in cypher
        assert "AS pathway_name" not in cypher
        # Old envelope-list alias absent.
        assert "AS top_pathways" not in cypher

    def test_top_metabolite_pathways_alias_with_search(self):
        """Search variant of the summary builder also emits the renamed
        aliases (search and non-search variants must agree per spec §6.2
        files-touched table)."""
        cypher, _ = self._build(search_text="glucose")
        assert "top_metabolite_pathways" in cypher
        assert "metabolite_pathway_id" in cypher
        assert "metabolite_pathway_name" in cypher


class TestBuildMetabolitesByGeneSummaryPhase2TopMetabolitePathways:
    """Phase 2 Item 2 — same rename for metabolites_by_gene summary."""

    _LOCUS = ["PMM0963", "PMM0964", "PMM0965"]
    _ORG = "Prochlorococcus MED4"

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_summary,
        )
        kwargs.setdefault("locus_tags", self._LOCUS)
        kwargs.setdefault("organism_names", [self._ORG])
        return build_metabolites_by_gene_summary(**kwargs)

    def test_top_metabolite_pathways_alias(self):
        cypher, _ = self._build()
        assert "top_metabolite_pathways" in cypher
        assert "metabolite_pathway_id" in cypher
        assert "metabolite_pathway_name" in cypher

    def test_old_aliases_absent(self):
        cypher, _ = self._build()
        assert "AS pathway_id" not in cypher
        assert "AS pathway_name" not in cypher
        assert "AS top_pathways" not in cypher


# --- Item 3 — exclude_metabolite_ids filter (3 tools, 5 WHERE helpers) ---


class TestBuildListMetabolitesPhase2ExcludeMetaboliteIds:
    """Phase 2 Item 3 — exclude_metabolite_ids filter on detail builder.

    Cypher pattern: `(NOT (m.id IN $exclude_metabolite_ids))`. Parens
    are LOAD-BEARING per spec §6.3 (CyVer false-positive on
    unparenthesized form when combined with another `IN` clause).
    """

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import build_list_metabolites
        return build_list_metabolites(**kwargs)

    def test_exclude_metabolite_ids_filter(self):
        cypher, params = self._build(
            exclude_metabolite_ids=[
                "kegg.compound:C00002", "kegg.compound:C00008",
            ]
        )
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher
        assert params["exclude_metabolite_ids"] == [
            "kegg.compound:C00002", "kegg.compound:C00008",
        ]

    def test_exclude_combined_with_include(self):
        """Both `metabolite_ids` (include) and `exclude_metabolite_ids`
        (exclude) clauses appear AND-joined per set-difference semantics."""
        cypher, params = self._build(
            metabolite_ids=["kegg.compound:C00031"],
            exclude_metabolite_ids=["kegg.compound:C00002"],
        )
        assert "m.id IN $metabolite_ids" in cypher
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher
        assert " AND " in cypher
        assert params["metabolite_ids"] == ["kegg.compound:C00031"]
        assert params["exclude_metabolite_ids"] == ["kegg.compound:C00002"]

    def test_exclude_none_no_filter(self):
        """Default (no exclude) produces no `exclude_metabolite_ids` clause."""
        cypher, params = self._build()
        assert "exclude_metabolite_ids" not in cypher
        assert "exclude_metabolite_ids" not in params

    def test_exclude_empty_list_no_filter(self):
        """Empty list is treated as None (no-op) per spec §6.3 truthy check."""
        cypher, params = self._build(exclude_metabolite_ids=[])
        assert "exclude_metabolite_ids" not in cypher
        assert "exclude_metabolite_ids" not in params


class TestBuildListMetabolitesSummaryPhase2ExcludeMetaboliteIds:
    """Phase 2 Item 3 — same filter on the summary builder."""

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_list_metabolites_summary,
        )
        return build_list_metabolites_summary(**kwargs)

    def test_exclude_metabolite_ids_filter(self):
        cypher, params = self._build(
            exclude_metabolite_ids=["kegg.compound:C00002"]
        )
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher
        assert params["exclude_metabolite_ids"] == ["kegg.compound:C00002"]

    def test_exclude_combined_with_include(self):
        cypher, params = self._build(
            metabolite_ids=["kegg.compound:C00031"],
            exclude_metabolite_ids=["kegg.compound:C00002"],
        )
        assert "m.id IN $metabolite_ids" in cypher
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher
        assert " AND " in cypher


class TestBuildGenesByMetaboliteMetabolismPhase2ExcludeMetaboliteIds:
    """Phase 2 Item 3 — exclude on the metabolism arm WHERE helper of
    genes_by_metabolite. Per-arm scope: exclude applies on BOTH arms."""

    _METS = ["kegg.compound:C00086"]
    _ORG = "Prochlorococcus MED4"

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_metabolite_metabolism,
        )
        kwargs.setdefault("metabolite_ids", self._METS)
        kwargs.setdefault("organism_names", [self._ORG])
        return build_genes_by_metabolite_metabolism(**kwargs)

    def test_exclude_metabolite_ids_filter(self):
        cypher, params = self._build(
            exclude_metabolite_ids=["kegg.compound:C00002"]
        )
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher
        assert params["exclude_metabolite_ids"] == ["kegg.compound:C00002"]

    def test_exclude_combined_with_include(self):
        cypher, params = self._build(
            metabolite_ids=["kegg.compound:C00086", "kegg.compound:C00031"],
            exclude_metabolite_ids=["kegg.compound:C00002"],
        )
        assert "m.id IN $metabolite_ids" in cypher
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher


class TestBuildGenesByMetaboliteTransportPhase2ExcludeMetaboliteIds:
    """Phase 2 Item 3 — exclude on the transport arm WHERE helper."""

    _METS = ["kegg.compound:C00086"]
    _ORG = "Prochlorococcus MED4"

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_metabolite_transport,
        )
        kwargs.setdefault("metabolite_ids", self._METS)
        kwargs.setdefault("organism_names", [self._ORG])
        return build_genes_by_metabolite_transport(**kwargs)

    def test_exclude_metabolite_ids_filter(self):
        cypher, params = self._build(
            exclude_metabolite_ids=["kegg.compound:C00002"]
        )
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher
        assert params["exclude_metabolite_ids"] == ["kegg.compound:C00002"]

    def test_exclude_combined_with_include(self):
        cypher, params = self._build(
            metabolite_ids=["kegg.compound:C00086"],
            exclude_metabolite_ids=["kegg.compound:C00002"],
        )
        assert "m.id IN $metabolite_ids" in cypher
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher


class TestBuildGenesByMetaboliteSummaryPhase2ExcludeMetaboliteIds:
    """Phase 2 Item 3 — exclude on the summary (UNION) builder. The exclude
    clause must appear (in both UNION arms — verified via param presence)."""

    _METS = ["kegg.compound:C00086"]
    _ORG = "Prochlorococcus MED4"

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_metabolite_summary,
        )
        kwargs.setdefault("metabolite_ids", self._METS)
        kwargs.setdefault("organism_names", [self._ORG])
        return build_genes_by_metabolite_summary(**kwargs)

    def test_exclude_metabolite_ids_filter(self):
        cypher, params = self._build(
            exclude_metabolite_ids=["kegg.compound:C00002"]
        )
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher
        assert params["exclude_metabolite_ids"] == ["kegg.compound:C00002"]

    def test_exclude_appears_in_both_union_arms(self):
        """Per-arm scope: exclude applies on BOTH metabolism + transport arms.
        Since the summary builder UNIONs both, the exclude clause should
        appear at least twice in the generated Cypher (once per arm)."""
        cypher, _ = self._build(
            exclude_metabolite_ids=["kegg.compound:C00002"]
        )
        assert (
            cypher.count("(NOT (m.id IN $exclude_metabolite_ids))") >= 2
        )


class TestBuildMetabolitesByGeneMetabolismPhase2ExcludeMetaboliteIds:
    """Phase 2 Item 3 — exclude on the metabolism arm of metabolites_by_gene."""

    _LOCUS = ["PMM0963", "PMM0964", "PMM0965"]
    _ORG = "Prochlorococcus MED4"

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_metabolism,
        )
        kwargs.setdefault("locus_tags", self._LOCUS)
        kwargs.setdefault("organism_names", [self._ORG])
        return build_metabolites_by_gene_metabolism(**kwargs)

    def test_exclude_metabolite_ids_filter(self):
        cypher, params = self._build(
            exclude_metabolite_ids=["kegg.compound:C00002"]
        )
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher
        assert params["exclude_metabolite_ids"] == ["kegg.compound:C00002"]

    def test_exclude_combined_with_include(self):
        cypher, params = self._build(
            metabolite_ids=["kegg.compound:C00086"],
            exclude_metabolite_ids=["kegg.compound:C00002"],
        )
        assert "m.id IN $metabolite_ids" in cypher
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher


class TestBuildMetabolitesByGeneTransportPhase2ExcludeMetaboliteIds:
    """Phase 2 Item 3 — exclude on the transport arm of metabolites_by_gene."""

    _LOCUS = ["PMM0963", "PMM0964", "PMM0965"]
    _ORG = "Prochlorococcus MED4"

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_transport,
        )
        kwargs.setdefault("locus_tags", self._LOCUS)
        kwargs.setdefault("organism_names", [self._ORG])
        return build_metabolites_by_gene_transport(**kwargs)

    def test_exclude_metabolite_ids_filter(self):
        cypher, params = self._build(
            exclude_metabolite_ids=["kegg.compound:C00002"]
        )
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher
        assert params["exclude_metabolite_ids"] == ["kegg.compound:C00002"]

    def test_exclude_combined_with_include(self):
        cypher, params = self._build(
            metabolite_ids=["kegg.compound:C00086"],
            exclude_metabolite_ids=["kegg.compound:C00002"],
        )
        assert "m.id IN $metabolite_ids" in cypher
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher


class TestBuildMetabolitesByGeneSummaryPhase2ExcludeMetaboliteIds:
    """Phase 2 Item 3 — exclude on the summary builder of metabolites_by_gene
    (UNION across both arms)."""

    _LOCUS = ["PMM0963", "PMM0964", "PMM0965"]
    _ORG = "Prochlorococcus MED4"

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_summary,
        )
        kwargs.setdefault("locus_tags", self._LOCUS)
        kwargs.setdefault("organism_names", [self._ORG])
        return build_metabolites_by_gene_summary(**kwargs)

    def test_exclude_metabolite_ids_filter(self):
        cypher, params = self._build(
            exclude_metabolite_ids=["kegg.compound:C00002"]
        )
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher
        assert params["exclude_metabolite_ids"] == ["kegg.compound:C00002"]

    def test_exclude_appears_in_both_union_arms(self):
        cypher, _ = self._build(
            exclude_metabolite_ids=["kegg.compound:C00002"]
        )
        assert (
            cypher.count("(NOT (m.id IN $exclude_metabolite_ids))") >= 2
        )


# --- Item 4 — direction='both' branch on differential_expression_by_gene ---


class TestBuildDifferentialExpressionByGenePhase2DirectionBoth:
    """Phase 2 Item 4 — `direction='both'` emits IN-list Cypher.

    Spec §6.4: `r.expression_status IN ['significant_up',
    'significant_down']` — explicit positive form (robust to future
    status-vocabulary additions, vs. `<> 'not_significant'`).
    Functionally equivalent to `direction=None, significant_only=True`
    on the current 3-status universe (verified live KG 2026-05-05:
    51169 rows in both forms).
    """

    def test_direction_both_filter(self):
        cypher, _ = build_differential_expression_by_gene(direction="both")
        assert (
            "r.expression_status IN ['significant_up', 'significant_down']"
            in cypher
        )

    def test_direction_both_no_single_status_clause(self):
        """direction='both' must NOT emit a single-status equality clause
        (= 'significant_up' or = 'significant_down') — only the IN-list."""
        cypher, _ = build_differential_expression_by_gene(direction="both")
        # The new branch supersedes the up/down branches when
        # direction='both' — neither single-status clause should appear.
        assert "r.expression_status = 'significant_up'" not in cypher
        assert "r.expression_status = 'significant_down'" not in cypher

    def test_direction_up_unchanged(self):
        """Existing direction='up' branch is unchanged."""
        cypher, _ = build_differential_expression_by_gene(direction="up")
        assert "r.expression_status = 'significant_up'" in cypher
        assert (
            "r.expression_status IN ['significant_up', 'significant_down']"
            not in cypher
        )

    def test_direction_down_unchanged(self):
        """Existing direction='down' branch is unchanged."""
        cypher, _ = build_differential_expression_by_gene(direction="down")
        assert "r.expression_status = 'significant_down'" in cypher
        assert (
            "r.expression_status IN ['significant_up', 'significant_down']"
            not in cypher
        )


# ---------------------------------------------------------------------------
# list_metabolite_assays — Phase 5 (RED stage; impl lands in GREEN)
# Plan: docs/superpowers/plans/2026-05-06-list-metabolite-assays.md
# Tasks 1, 3, 5
# ---------------------------------------------------------------------------


class TestListMetaboliteAssaysWhere:
    """Tests for the shared WHERE-clause helper (mirrors _list_derived_metrics_where)."""

    def test_no_filters_returns_empty(self):
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where()
        assert conditions == []
        assert params == {}

    def test_organism_space_split_contains(self):
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(organism_names=["MIT9301"])
        assert len(conditions) == 1
        assert "IN $organism_names" in conditions[0]
        assert "a.organism_name IN $organism_names" in conditions[0]
        assert params == {"organism_names": ["MIT9301"]}

    def test_metric_types_list(self):
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(
            metric_types=["cellular_concentration", "extracellular_concentration"])
        assert conditions == ["a.metric_type IN $metric_types"]
        assert params == {"metric_types": ["cellular_concentration", "extracellular_concentration"]}

    def test_value_kind_numeric(self):
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(value_kind="numeric")
        assert conditions == ["a.value_kind = $value_kind"]
        assert params == {"value_kind": "numeric"}

    def test_value_kind_boolean(self):
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(value_kind="boolean")
        assert conditions == ["a.value_kind = $value_kind"]
        assert params == {"value_kind": "boolean"}

    def test_compartment(self):
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(compartment="whole_cell")
        assert conditions == ["a.compartment = $compartment"]
        assert params == {"compartment": "whole_cell"}

    def test_treatment_type_any_lowered(self):
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(treatment_type=["Carbon", "PHOSPHORUS"])
        assert len(conditions) == 1
        assert "ANY(t IN coalesce(a.treatment_type, [])" in conditions[0]
        assert "toLower(t) IN $treatment_types_lower" in conditions[0]
        assert params == {"treatment_types_lower": ["carbon", "phosphorus"]}

    def test_background_factors_any_lowered_null_safe(self):
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(background_factors=["Axenic"])
        assert len(conditions) == 1
        assert "ANY(bf IN coalesce(a.background_factors, [])" in conditions[0]
        assert params == {"background_factors_lower": ["axenic"]}

    def test_growth_phases_any_lowered(self):
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(growth_phases=["Exponential"])
        assert len(conditions) == 1
        assert "ANY(gp IN coalesce(a.growth_phases, [])" in conditions[0]
        assert params == {"growth_phases_lower": ["exponential"]}

    def test_publication_doi_list(self):
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(
            publication_doi=["10.1073/pnas.2213271120", "10.1128/msystems.01261-22"])
        assert conditions == ["a.publication_doi IN $publication_doi"]
        assert params == {
            "publication_doi": ["10.1073/pnas.2213271120", "10.1128/msystems.01261-22"]}

    def test_experiment_ids_list(self):
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(experiment_ids=["exp_1"])
        assert conditions == ["a.experiment_id IN $experiment_ids"]
        assert params == {"experiment_ids": ["exp_1"]}

    def test_assay_ids_list(self):
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(
            assay_ids=["metabolite_assay:msystems.01261-22:metabolites_kegg_export_9301_intracellular:cellular_concentration"])
        assert conditions == ["a.id IN $assay_ids"]
        assert "assay_ids" in params

    def test_metabolite_ids_uses_exists_clause(self):
        """metabolite_ids filter traverses both arms via EXISTS, not IN-list on a.*."""
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(
            metabolite_ids=["kegg.compound:C00074"])
        assert len(conditions) == 1
        assert "EXISTS {" in conditions[0]
        assert "Assay_quantifies_metabolite" in conditions[0]
        assert "Assay_flags_metabolite" in conditions[0]
        assert "m.id IN $metabolite_ids" in conditions[0]
        assert params == {"metabolite_ids": ["kegg.compound:C00074"]}

    def test_exclude_metabolite_ids_uses_not_exists(self):
        """exclude_metabolite_ids is set-difference on the same EXISTS shape."""
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(
            exclude_metabolite_ids=["kegg.compound:C00031"])
        assert len(conditions) == 1
        assert "NOT EXISTS {" in conditions[0]
        assert "m.id IN $exclude_metabolite_ids" in conditions[0]
        assert params == {"exclude_metabolite_ids": ["kegg.compound:C00031"]}

    def test_rankable_true_coerces_to_string(self):
        """Phase 5 D4: API takes bool, Cypher compares to string 'true'."""
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(rankable=True)
        assert conditions == ["a.rankable = $rankable_str"]
        assert params == {"rankable_str": "rankable"}

    def test_rankable_false_coerces_to_string(self):
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(rankable=False)
        assert conditions == ["a.rankable = $rankable_str"]
        assert params == {"rankable_str": "not_rankable"}

    def test_combined_filters(self):
        from multiomics_explorer.kg.queries_lib import _list_metabolite_assays_where
        conditions, params = _list_metabolite_assays_where(
            organism_names=["MIT9301"], value_kind="boolean", rankable=False)
        assert len(conditions) == 3
        assert params.keys() == {"organism_names", "value_kind", "rankable_str"}


class TestBuildListMetaboliteAssaysSummary:
    """Tests for the summary-mode Cypher builder."""

    def test_no_filters_no_search(self):
        from multiomics_explorer.kg.queries_lib import build_list_metabolite_assays_summary
        cypher, params = build_list_metabolite_assays_summary()
        assert "MATCH (a:MetaboliteAssay)" in cypher
        assert "CALL { MATCH (all_a:MetaboliteAssay) RETURN count(all_a) AS total_entries }" in cypher
        assert "OPTIONAL MATCH (a)-[r:Assay_quantifies_metabolite]->(:Metabolite)" in cypher
        assert "[s IN collect(r.detection_status) WHERE s IS NOT NULL]" in cypher
        assert "apoc.coll.frequencies(orgs) AS by_organism" in cypher
        assert "apoc.coll.frequencies(vks) AS by_value_kind" in cypher
        assert "apoc.coll.frequencies(comps) AS by_compartment" in cypher
        assert "apoc.coll.frequencies(mts) AS top_metric_types" in cypher
        assert "apoc.coll.frequencies(tts) AS by_treatment_type" in cypher
        assert "apoc.coll.frequencies(bfs) AS by_background_factors" in cypher
        assert "apoc.coll.frequencies(gps) AS by_growth_phase" in cypher
        assert "apoc.coll.frequencies(all_det) AS by_detection_status" in cypher
        assert "sum(a.total_metabolite_count) AS metabolite_count_total" in cypher
        # Scope assertion: no user-filter WHERE block. (NULL-safe inner WHEREs
        # like `WHERE s IS NOT NULL` per parent §13.7 are mandated, so the
        # too-broad `assert "WHERE" not in cypher` would conflict with the
        # NULL-safety convention. Check the param-placeholders that
        # _list_metabolite_assays_where would inject — no filter ⇒ none.)
        assert "$organism" not in cypher
        assert "$value_kind" not in cypher
        assert "$compartment" not in cypher
        assert "$rankable_str" not in cypher
        assert "$metric_types" not in cypher
        assert params == {}

    def test_with_organism_adds_where(self):
        from multiomics_explorer.kg.queries_lib import build_list_metabolite_assays_summary
        cypher, params = build_list_metabolite_assays_summary(organism_names=["MIT9313"])
        assert "ALL(word IN split(" not in cypher
        assert "a.organism_name IN $organism_names" in cypher
        assert params == {"organism_names": ["MIT9313"]}

    def test_search_text_uses_fulltext_index(self):
        from multiomics_explorer.kg.queries_lib import build_list_metabolite_assays_summary
        cypher, params = build_list_metabolite_assays_summary(search_text="chitosan")
        assert "CALL db.index.fulltext.queryNodes('metaboliteAssayFullText'" in cypher
        assert "YIELD node AS a, score" in cypher
        assert "max(score) AS score_max" in cypher
        assert "percentileDisc(score, 0.5) AS score_median" in cypher
        assert params == {"search_text": "chitosan"}

    def test_search_text_combined_with_filter(self):
        from multiomics_explorer.kg.queries_lib import build_list_metabolite_assays_summary
        cypher, params = build_list_metabolite_assays_summary(
            search_text="cellular concentration", value_kind="numeric")
        assert "metaboliteAssayFullText" in cypher
        assert "WHERE a.value_kind = $value_kind" in cypher
        assert params == {"search_text": "cellular concentration", "value_kind": "numeric"}

    def test_shares_where_clause_with_helper(self):
        """Filters from _list_metabolite_assays_where flow through unchanged."""
        from multiomics_explorer.kg.queries_lib import (
            build_list_metabolite_assays_summary,
            _list_metabolite_assays_where,
        )
        cypher, params = build_list_metabolite_assays_summary(
            organism_names=["MIT9301"], rankable=True, value_kind="numeric")
        helper_conds, helper_params = _list_metabolite_assays_where(
            organism_names=["MIT9301"], rankable=True, value_kind="numeric")
        for cond in helper_conds:
            assert cond in cypher
        assert params == helper_params

    def test_metabolite_count_total_summed(self):
        """metabolite_count_total is sum across matching assays (cumulative, not distinct)."""
        from multiomics_explorer.kg.queries_lib import build_list_metabolite_assays_summary
        cypher, _ = build_list_metabolite_assays_summary()
        assert "sum(a.total_metabolite_count) AS metabolite_count_total" in cypher


class TestBuildListMetaboliteAssays:
    """Tests for the detail-mode Cypher builder."""

    def test_no_filters_compact(self):
        from multiomics_explorer.kg.queries_lib import build_list_metabolite_assays
        cypher, params = build_list_metabolite_assays()
        assert "MATCH (a:MetaboliteAssay)" in cypher
        # Compact RETURN columns
        assert "a.id AS assay_id" in cypher
        assert "a.name AS name" in cypher
        assert "a.metric_type AS metric_type" in cypher
        assert "a.value_kind AS value_kind" in cypher
        assert "(a.rankable = \"rankable\") AS rankable" in cypher  # bool coercion
        assert "a.unit AS unit" in cypher
        assert "a.field_description AS field_description" in cypher
        assert "a.organism_name AS organism_name" in cypher
        assert "a.experiment_id AS experiment_id" in cypher
        assert "a.publication_doi AS publication_doi" in cypher
        assert "a.compartment AS compartment" in cypher
        assert "a.omics_type AS omics_type" in cypher
        assert "coalesce(a.treatment_type, []) AS treatment_type" in cypher
        assert "coalesce(a.background_factors, []) AS background_factors" in cypher
        assert "coalesce(a.growth_phases, []) AS growth_phases" in cypher
        assert "a.total_metabolite_count AS total_metabolite_count" in cypher
        assert "a.aggregation_method AS aggregation_method" in cypher
        assert "a.preferred_id AS preferred_id" in cypher
        assert "a.value_min AS value_min" in cypher
        assert "a.value_q1 AS value_q1" in cypher
        assert "a.value_median AS value_median" in cypher
        assert "a.value_q3 AS value_q3" in cypher
        assert "a.value_max AS value_max" in cypher
        # timepoints rollup with sentinel-stripping
        assert (
            "[label IN collect(DISTINCT r.time_point) "
            "WHERE label IS NOT NULL AND label <> \"\" | label]"
        ) in cypher
        assert "AS timepoints" in cypher
        # detection_status_counts rollup
        assert "apoc.coll.frequencies(detection_statuses)" in cypher
        assert "AS detection_status_counts" in cypher
        # Verbose-only fields not present in compact
        assert "a.treatment AS treatment" not in cypher
        assert "a.light_condition AS light_condition" not in cypher
        # Sort key
        assert "ORDER BY a.organism_name ASC, a.value_kind ASC, a.id ASC" in cypher
        assert params == {}

    def test_verbose_adds_text_columns(self):
        from multiomics_explorer.kg.queries_lib import build_list_metabolite_assays
        cypher, _ = build_list_metabolite_assays(verbose=True)
        assert "a.treatment AS treatment" in cypher
        assert "a.light_condition AS light_condition" in cypher
        assert "a.experimental_context AS experimental_context" in cypher

    def test_search_text_uses_fulltext_and_score(self):
        from multiomics_explorer.kg.queries_lib import build_list_metabolite_assays
        cypher, params = build_list_metabolite_assays(search_text="chitosan")
        assert "CALL db.index.fulltext.queryNodes('metaboliteAssayFullText'" in cypher
        assert "YIELD node AS a, score" in cypher
        assert "score AS score" in cypher
        # Score-DESC must be the leading sort key when searching
        assert "ORDER BY score DESC, a.organism_name ASC" in cypher
        assert params == {"search_text": "chitosan"}

    def test_limit_offset_clauses(self):
        from multiomics_explorer.kg.queries_lib import build_list_metabolite_assays
        cypher, params = build_list_metabolite_assays(limit=20, offset=5)
        assert "SKIP $offset" in cypher
        assert "LIMIT $limit" in cypher
        assert params == {"limit": 20, "offset": 5}

    def test_limit_none_omits_clauses(self):
        from multiomics_explorer.kg.queries_lib import build_list_metabolite_assays
        cypher, params = build_list_metabolite_assays(limit=None, offset=0)
        assert "LIMIT" not in cypher
        assert "SKIP" not in cypher
        assert params == {}

    def test_filters_through_helper(self):
        from multiomics_explorer.kg.queries_lib import build_list_metabolite_assays
        cypher, params = build_list_metabolite_assays(
            organism_names=["MIT9313"], value_kind="numeric", rankable=True)
        assert "WHERE" in cypher
        assert "a.value_kind = $value_kind" in cypher
        assert "a.rankable = $rankable_str" in cypher
        assert params["value_kind"] == "numeric"
        assert params["rankable_str"] == "rankable"
        assert params["organism_names"] == ["MIT9313"]

    def test_rankable_returned_as_bool_via_string_compare(self):
        """Per Phase 5 D4: per-row rankable is bool, derived from string compare."""
        from multiomics_explorer.kg.queries_lib import build_list_metabolite_assays
        cypher, _ = build_list_metabolite_assays()
        assert "(a.rankable = \"rankable\") AS rankable" in cypher

    def test_metabolite_ids_filter_appears(self):
        from multiomics_explorer.kg.queries_lib import build_list_metabolite_assays
        cypher, params = build_list_metabolite_assays(
            metabolite_ids=["kegg.compound:C00074"])
        assert "EXISTS {" in cypher
        assert "Assay_quantifies_metabolite|Assay_flags_metabolite" in cypher
        assert params == {"metabolite_ids": ["kegg.compound:C00074"]}


# ---------------------------------------------------------------------------
# Phase 5 metabolites-by-assay slice — 3 tools
# Tool 1: metabolites_by_quantifies_assay (numeric drill-down)
# Tool 2: metabolites_by_flags_assay (boolean drill-down)
# Tool 3: assays_by_metabolite (polymorphic reverse-lookup)
# ---------------------------------------------------------------------------
class TestMetabolitesByQuantifiesAssayWhere:
    """Unit tests for the shared WHERE-clause helper for metabolites_by_quantifies_assay."""

    def test_no_filters_returns_only_required(self):
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, params = _metabolites_by_quantifies_assay_where()
        assert conditions == []
        assert params == {}

    def test_organism_contains_lowercased(self):
        """2.8: exact canonical names (no lowering, no CONTAINS)."""
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, params = _metabolites_by_quantifies_assay_where(organism_names=["MIT9313"])
        assert any("a.organism_name IN $organism_names" in c for c in conditions)
        assert not any("CONTAINS" in c for c in conditions)
        assert params == {"organism_names": ["MIT9313"]}

    def test_metabolite_ids_in_list(self):
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, params = _metabolites_by_quantifies_assay_where(
            metabolite_ids=["kegg.compound:C00074"])
        assert "m.id IN $metabolite_ids" in conditions
        assert params["metabolite_ids"] == ["kegg.compound:C00074"]

    def test_exclude_metabolite_ids_set_difference(self):
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, params = _metabolites_by_quantifies_assay_where(
            exclude_metabolite_ids=["kegg.compound:C00002"])
        assert "NOT m.id IN $exclude_metabolite_ids" in conditions
        assert params["exclude_metabolite_ids"] == ["kegg.compound:C00002"]

    def test_value_min_strips_tested_absent_warning(self):
        # Sanity: builder must accept value_min and emit raw threshold.
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, params = _metabolites_by_quantifies_assay_where(value_min=0.01)
        assert "r.value >= $value_min" in conditions
        assert params["value_min"] == 0.01

    def test_value_max(self):
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, params = _metabolites_by_quantifies_assay_where(value_max=10.0)
        assert "r.value <= $value_max" in conditions

    def test_detection_status_in_list(self):
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, params = _metabolites_by_quantifies_assay_where(
            detection_status=["detected", "sporadic"])
        assert "r.detection_status IN $detection_status" in conditions
        assert params["detection_status"] == ["detected", "sporadic"]

    def test_metric_bucket_in_list(self):
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, params = _metabolites_by_quantifies_assay_where(
            metric_bucket=["top_decile", "top_quartile"])
        assert "r.metric_bucket IN $metric_bucket" in conditions

    def test_metric_percentile_min_max(self):
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, params = _metabolites_by_quantifies_assay_where(
            metric_percentile_min=10.0, metric_percentile_max=90.0)
        assert "r.metric_percentile >= $metric_percentile_min" in conditions
        assert "r.metric_percentile <= $metric_percentile_max" in conditions

    def test_rank_by_metric_max(self):
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, params = _metabolites_by_quantifies_assay_where(rank_by_metric_max=10)
        assert "r.rank_by_metric <= $rank_by_metric_max" in conditions
        assert params["rank_by_metric_max"] == 10

    def test_no_rank_filter_omits_not_detected_guard(self):
        # No rankable-gated filter set → no reason to exclude not_detected.
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, _ = _metabolites_by_quantifies_assay_where()
        assert "r.detection_status <> 'not_detected'" not in conditions

    @pytest.mark.parametrize("kwargs", [
        {"metric_bucket": ["top_decile"]},
        {"metric_percentile_min": 10.0},
        {"metric_percentile_max": 90.0},
        {"rank_by_metric_max": 10},
    ])
    def test_rank_filters_exclude_tested_absent_rows(self, kwargs):
        # Filter and display must agree: a rank-gated filter must never
        # select a not_detected row, since its rank fields are nulled for
        # display at the api layer regardless of what the KG stored.
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, _ = _metabolites_by_quantifies_assay_where(**kwargs)
        assert "r.detection_status <> 'not_detected'" in conditions

    def test_timepoint_in_list(self):
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, params = _metabolites_by_quantifies_assay_where(timepoint=["4 days", "6 days"])
        assert "r.time_point IN $timepoint" in conditions
        assert params["timepoint"] == ["4 days", "6 days"]

    def test_compartment_exact(self):
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, params = _metabolites_by_quantifies_assay_where(compartment="whole_cell")
        assert "a.compartment = $compartment" in conditions

    def test_treatment_type_lowercased_overlap(self):
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, params = _metabolites_by_quantifies_assay_where(treatment_type=["Light", "Dark"])
        assert any("ANY(t IN coalesce(a.treatment_type, [])" in c for c in conditions)
        assert any("toLower(t) IN $treatment_types_lower" in c for c in conditions)
        assert params["treatment_types_lower"] == ["light", "dark"]

    def test_publication_doi_in_list(self):
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, params = _metabolites_by_quantifies_assay_where(
            publication_doi=["10.1073/pnas.2213271120"])
        assert "a.publication_doi IN $publication_doi" in conditions

    def test_experiment_ids_in_list(self):
        from multiomics_explorer.kg.queries_lib import _metabolites_by_quantifies_assay_where
        conditions, params = _metabolites_by_quantifies_assay_where(experiment_ids=["EXP_1"])
        assert "a.experiment_id IN $experiment_ids" in conditions


class TestBuildMetabolitesByQuantifiesAssayDiagnostics:
    """Unit tests for build_metabolites_by_quantifies_assay_diagnostics."""

    def test_returns_rankable_per_assay(self):
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_quantifies_assay_diagnostics
        cypher, params = build_metabolites_by_quantifies_assay_diagnostics(
            assay_ids=["metabolite_assay:pnas.2213271120:metabolites_intracellular_mit9313:cellular_concentration"])
        assert "MATCH (a:MetaboliteAssay)" in cypher
        assert "a.id IN $assay_ids" in cypher
        # No value_kind predicate (llm-review 2b.3 Task 5) — api/
        # classifies numeric vs wrong-kind (boolean) in Python so a
        # boolean assay_id can be reported as not_matched (via warning)
        # instead of not_found. value_kind is still a returned column.
        assert "a.value_kind = 'numeric'" not in cypher
        assert "a.value_kind AS value_kind" in cypher
        assert "(a.rankable = 'rankable') AS rankable" in cypher       # D4 string→bool
        assert "a.value_min" in cypher and "a.value_max" in cypher  # so api/ can echo full-DM range
        assert params["assay_ids"] == [
            "metabolite_assay:pnas.2213271120:metabolites_intracellular_mit9313:cellular_concentration"]

    def test_organism_filter_passes_through(self):
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_quantifies_assay_diagnostics
        cypher, params = build_metabolites_by_quantifies_assay_diagnostics(
            assay_ids=["a1"], organism_names=["MIT9313"])
        assert "a.organism_name IN $organism_names" in cypher
        assert params["organism_names"] == ["MIT9313"]


class TestBuildMetaboliteAssayKindLookup:
    """Unit tests for build_metabolite_assay_kind_lookup (llm-review 2b.3
    Task 5) — kind-agnostic existence + value_kind probe shared by
    metabolites_by_flags_assay's not_found / wrong-kind classification."""

    def test_basic_shape(self):
        from multiomics_explorer.kg.queries_lib import build_metabolite_assay_kind_lookup
        cypher, params = build_metabolite_assay_kind_lookup(["a1", "a2"])
        assert "MATCH (a:MetaboliteAssay)" in cypher
        assert "a.id IN $assay_ids" in cypher
        assert "a.id AS assay_id" in cypher
        assert "a.value_kind AS value_kind" in cypher
        # No scoping filters — pure id/kind lookup.
        assert "organism" not in cypher.lower()
        assert params == {"assay_ids": ["a1", "a2"]}


class TestBuildMetabolitesByQuantifiesAssaySummary:
    """Unit tests for build_metabolites_by_quantifies_assay_summary (parent §12.2)."""

    def test_match_pattern(self):
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_quantifies_assay_summary
        cypher, params = build_metabolites_by_quantifies_assay_summary(
            assay_ids=["a1"])
        assert "MATCH (a:MetaboliteAssay)-[r:Assay_quantifies_metabolite]->(m:Metabolite)" in cypher
        assert "a.id IN $assay_ids" in cypher

    def test_envelope_keys(self):
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_quantifies_assay_summary
        cypher, _ = build_metabolites_by_quantifies_assay_summary(assay_ids=["a1"])
        for key in ("by_detection_status", "by_metric_bucket", "by_assay",
                    "by_compartment", "by_organism",
                    "filtered_value_min", "filtered_value_max", "total_matching"):
            assert key in cypher

    def test_detection_status_filter_passthrough(self):
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_quantifies_assay_summary
        cypher, params = build_metabolites_by_quantifies_assay_summary(
            assay_ids=["a1"], detection_status=["detected", "sporadic"])
        assert "r.detection_status IN $detection_status" in cypher
        assert params["detection_status"] == ["detected", "sporadic"]

    def test_value_min_passthrough(self):
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_quantifies_assay_summary
        cypher, params = build_metabolites_by_quantifies_assay_summary(
            assay_ids=["a1"], value_min=0.01)
        assert "r.value >= $value_min" in cypher


class TestBuildMetabolitesByQuantifiesAssay:
    """Unit tests for build_metabolites_by_quantifies_assay (detail, parent §12.2)."""

    def test_match_and_optional_experiment_join(self):
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_quantifies_assay
        cypher, _ = build_metabolites_by_quantifies_assay(assay_ids=["a1"])
        assert "MATCH (a:MetaboliteAssay)-[r:Assay_quantifies_metabolite]->(m:Metabolite)" in cypher
        assert "OPTIONAL MATCH (a)<-[:ExperimentHasMetaboliteAssay]-(e:Experiment)" in cypher

    def test_sentinel_coercions(self):
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_quantifies_assay
        cypher, _ = build_metabolites_by_quantifies_assay(assay_ids=["a1"])
        # D3: empty-string / -1.0 / 0 → null
        assert "CASE WHEN r.time_point = '' THEN null ELSE r.time_point END AS timepoint" in cypher
        assert "CASE WHEN r.time_point_hours = -1.0 THEN null ELSE r.time_point_hours END" in cypher
        assert "CASE WHEN r.time_point_order = 0 THEN null ELSE r.time_point_order END" in cypher

    def test_growth_phase_lookup_guarded(self):
        # KG-MET-017: time_point_growth_phases[] is empty today; lookup must coalesce safely.
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_quantifies_assay
        cypher, _ = build_metabolites_by_quantifies_assay(assay_ids=["a1"])
        assert "size(coalesce(e.time_point_growth_phases, []))" in cypher
        assert "AS growth_phase" in cypher

    def test_order_by_rank(self):
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_quantifies_assay
        cypher, _ = build_metabolites_by_quantifies_assay(assay_ids=["a1"])
        assert "ORDER BY r.rank_by_metric ASC" in cypher
        assert "m.id ASC" in cypher

    def test_verbose_adds_heavy_text(self):
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_quantifies_assay
        cypher_default, _ = build_metabolites_by_quantifies_assay(assay_ids=["a1"])
        cypher_verbose, _ = build_metabolites_by_quantifies_assay(assay_ids=["a1"], verbose=True)
        for f in ("a.name AS assay_name", "a.field_description AS field_description",
                  "a.experimental_context", "a.light_condition", "r.replicate_values"):
            assert f not in cypher_default
            assert f in cypher_verbose

    def test_limit_offset(self):
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_quantifies_assay
        cypher, params = build_metabolites_by_quantifies_assay(assay_ids=["a1"], limit=20, offset=5)
        assert "SKIP $offset LIMIT $limit" in cypher
        assert params["limit"] == 20 and params["offset"] == 5


class TestBuildMetabolitesByFlagsAssaySummary:
    """Unit tests for build_metabolites_by_flags_assay_summary (parent §12.3)."""

    def test_match_and_envelope(self):
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_flags_assay_summary
        cypher, params = build_metabolites_by_flags_assay_summary(assay_ids=["a1"])
        assert "MATCH (a:MetaboliteAssay)-[r:Assay_flags_metabolite]->(m:Metabolite)" in cypher
        assert "a.id IN $assay_ids" in cypher
        for key in ("by_value", "by_assay", "by_compartment", "by_organism", "total_matching"):
            assert key in cypher

    def test_no_detection_status_envelope(self):
        # Boolean arm has no detection_status; document via test.
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_flags_assay_summary
        cypher, _ = build_metabolites_by_flags_assay_summary(assay_ids=["a1"])
        assert "by_detection_status" not in cypher

    def test_flag_value_filter_string_form(self):
        # D4: API coerces bool → string before passing to Cypher.
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_flags_assay_summary
        cypher, params = build_metabolites_by_flags_assay_summary(assay_ids=["a1"], flag_value="detected")
        assert "r.flag_value = $flag_value" in cypher
        assert params["flag_value"] == "detected"


class TestBuildMetabolitesByFlagsAssay:
    """Unit tests for build_metabolites_by_flags_assay (detail, parent §12.3)."""

    def test_string_to_bool_coercion_in_return(self):
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_flags_assay
        cypher, _ = build_metabolites_by_flags_assay(assay_ids=["a1"])
        assert "(r.flag_value = 'detected') AS flag_value" in cypher

    def test_order_by_flag_desc(self):
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_flags_assay
        cypher, _ = build_metabolites_by_flags_assay(assay_ids=["a1"])
        assert "ORDER BY flag_value DESC" in cypher
        assert "m.id ASC" in cypher

    def test_verbose_adds_minimal(self):
        from multiomics_explorer.kg.queries_lib import build_metabolites_by_flags_assay
        cypher_def, _ = build_metabolites_by_flags_assay(assay_ids=["a1"])
        cypher_v, _ = build_metabolites_by_flags_assay(assay_ids=["a1"], verbose=True)
        for f in ("a.name AS assay_name", "a.field_description AS field_description"):
            assert f not in cypher_def
            assert f in cypher_v


class TestBuildAssaysByMetaboliteSummary:
    """Unit tests for build_assays_by_metabolite_summary (parent §12.4 UNION ALL)."""

    def test_union_all_with_distinct_rel_vars(self):
        # Parent §12.4 caveat: production builder MUST use UNION ALL with rq/rf rel-vars.
        from multiomics_explorer.kg.queries_lib import build_assays_by_metabolite_summary
        cypher, _ = build_assays_by_metabolite_summary(metabolite_ids=["kegg.compound:C00074"])
        assert "UNION ALL" in cypher
        assert "[rq:Assay_quantifies_metabolite]" in cypher
        assert "[rf:Assay_flags_metabolite]" in cypher
        # Anti-pattern guard: the polymorphic merged form must NOT appear.
        assert "[r:Assay_quantifies_metabolite|Assay_flags_metabolite]" not in cypher

    def test_envelope_keys(self):
        from multiomics_explorer.kg.queries_lib import build_assays_by_metabolite_summary
        cypher, _ = build_assays_by_metabolite_summary(metabolite_ids=["kegg.compound:C00074"])
        for key in ("by_evidence_kind", "by_organism", "by_compartment", "by_assay",
                    "by_detection_status", "by_flag_value", "metabolites_matched",
                    "matched_metabolite_ids", "total_matching"):
            assert key in cypher

    def test_null_filter_on_collected_arrays(self):
        # Parent §13.7: collect() drops NULLs; explicit guard for cross-arm boundary.
        from multiomics_explorer.kg.queries_lib import build_assays_by_metabolite_summary
        cypher, _ = build_assays_by_metabolite_summary(metabolite_ids=["kegg.compound:C00074"])
        assert "[d IN collect(det) WHERE d IS NOT NULL]" in cypher
        assert "[f IN collect(flag) WHERE f IS NOT NULL]" in cypher

    def test_evidence_kind_quantifies_only(self):
        from multiomics_explorer.kg.queries_lib import build_assays_by_metabolite_summary
        cypher, _ = build_assays_by_metabolite_summary(
            metabolite_ids=["kegg.compound:C00074"], evidence_kind="quantifies")
        # When quantifies-only, the flags branch MUST NOT contribute rows.
        # Implementation detail: builder either (a) emits only the quantifies branch, or
        # (b) emits both branches with a guard that empties the flags branch. Either is OK
        # so long as result-row evidence_kind is constant.
        assert "rq:Assay_quantifies_metabolite" in cypher


class TestBuildAssaysByMetabolite:
    """Unit tests for build_assays_by_metabolite (detail, parent §12.4 UNION ALL)."""

    def test_union_all_skeleton(self):
        from multiomics_explorer.kg.queries_lib import build_assays_by_metabolite
        cypher, _ = build_assays_by_metabolite(metabolite_ids=["kegg.compound:C00074"])
        assert "UNION ALL" in cypher
        assert "[rq:Assay_quantifies_metabolite]" in cypher
        assert "[rf:Assay_flags_metabolite]" in cypher
        # Both branches MUST emit the same column list (UNION ALL constraint).
        # Cross-arm fields padded with explicit nulls per §6.2.
        assert "null AS flag_value" in cypher        # from quantifies branch
        assert "null AS value" in cypher              # from flags branch
        assert "null AS metric_bucket" in cypher      # from flags branch (rankable-only)
        assert "null AS detection_status" in cypher   # from flags branch
        assert "null AS timepoint" in cypher          # from flags branch
        assert "'quantifies' AS evidence_kind" in cypher
        assert "'flags' AS evidence_kind" in cypher

    def test_optional_match_experiment_only_in_quantifies_branch(self):
        # Quantifies branch needs e.time_point_growth_phases for growth_phase lookup.
        # Flags branch has no temporal fields; experiment join is unnecessary.
        from multiomics_explorer.kg.queries_lib import build_assays_by_metabolite
        cypher, _ = build_assays_by_metabolite(metabolite_ids=["kegg.compound:C00074"])
        assert "OPTIONAL MATCH (a)<-[:ExperimentHasMetaboliteAssay]-(e:Experiment)" in cypher

    def test_order_by(self):
        from multiomics_explorer.kg.queries_lib import build_assays_by_metabolite
        cypher, _ = build_assays_by_metabolite(metabolite_ids=["kegg.compound:C00074"])
        assert "ORDER BY metabolite_id ASC, evidence_kind DESC" in cypher
        assert "coalesce(timepoint_order, 999999) ASC" in cypher

    def test_organism_filter(self):
        from multiomics_explorer.kg.queries_lib import build_assays_by_metabolite
        cypher, params = build_assays_by_metabolite(
            metabolite_ids=["kegg.compound:C00074"], organism_names=["MIT9313"])
        assert params.get("organism_names") == ["MIT9313"]


class TestEdgePropColumnHelper:
    """The uniform null-padded edge-prop row schema is superseded.

    `_edge_prop_return_columns()` / `_edge_prop_return_cypher()` emitted the
    union of every ontology's edge-prop columns on every row (`null AS <col>`
    for non-owners). The annotation-trust surface replaces that with
    strip-non-applicable: `ontology_row_columns(ontology, verbose)` names the
    columns a row of that ontology OWNS, and nothing else is projected.
    """

    def test_union_column_helper_is_gone(self):
        import multiomics_explorer.kg.queries_lib as ql
        assert not hasattr(ql, "_edge_prop_return_columns")

    def test_union_cypher_helper_is_gone(self):
        import multiomics_explorer.kg.queries_lib as ql
        assert not hasattr(ql, "_edge_prop_return_cypher")

    def test_owner_columns_come_from_ontology_row_columns(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns(
            "subcellular_localization", verbose=True) == ["localization_score"]
        assert ontology_row_columns("signal_peptide_type", verbose=True) == [
            "signal_peptide_probability",
            "signal_peptide_cleavage_site",
            "signal_peptide_cleavage_probability",
        ]

    def test_non_owner_ontology_owns_none_of_them(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        cols = ontology_row_columns("pfam", verbose=True)
        assert "localization_score" not in cols
        assert "signal_peptide_probability" not in cols


class TestHierarchyWalkRelBinding:
    """`_hierarchy_walk`'s `bind_up` fragment must bind the gene→leaf
    relationship as `r` so consumers can project edge properties.
    Applies to all variants: single-label, flat, bridge, pfam."""

    def test_single_label_binds_r(self):
        """e.g. tcdb (single-label tree)."""
        frag = _hierarchy_walk("tcdb", direction="up")
        assert "[r:Gene_has_tcdb_family]" in frag["bind_up"], (
            f"Expected [r:Gene_has_tcdb_family] in bind_up; "
            f"got: {frag['bind_up']!r}"
        )

    def test_flat_ontology_binds_r(self):
        """e.g. cog_category (flat) — also covers the new
        subcellular_localization and signal_peptide_type."""
        frag = _hierarchy_walk("cog_category", direction="up")
        assert "[r:Gene_in_cog_category]" in frag["bind_up"]

    def test_subcellular_localization_binds_r(self):
        frag = _hierarchy_walk("subcellular_localization", direction="up")
        assert "[r:Gene_has_subcellular_localization]" in frag["bind_up"]

    def test_signal_peptide_type_binds_r(self):
        frag = _hierarchy_walk("signal_peptide_type", direction="up")
        assert "[r:Gene_has_signal_peptide_type]" in frag["bind_up"]

    def test_bridge_binds_r_on_first_hop(self):
        """BRITE (bridge: gene→KeggTerm→BriteCategory). Bind r on the
        gene→kegg-term edge (the gene_rel), not the bridge edge."""
        frag = _hierarchy_walk("brite", direction="up")
        assert "[r:Gene_has_kegg_ko]" in frag["bind_up"], (
            f"Expected [r:Gene_has_kegg_ko] (the gene_rel) bound in bridge "
            f"bind_up; got: {frag['bind_up']!r}"
        )

    def test_pfam_binds_r(self):
        frag = _hierarchy_walk("pfam", direction="up")
        assert "[r:Gene_has_pfam]" in frag["bind_up"]


class TestMatchStageRelBinding:
    """`_genes_by_ontology_match_stage` must bind `r` in BOTH mode-1
    walk-down (where bind happens inside the helper) and modes 2/3
    walk-up (where bind comes from `_hierarchy_walk.bind_up`). The
    final collect uses bare `g` (not records) so multi-edge ontologies
    don't inflate term-size counts."""

    def test_mode_1_walk_down_binds_r_for_flat_ontology(self):
        """Mode 1 (term_ids only) for subcellular_localization."""
        from multiomics_explorer.kg.queries_lib import _genes_by_ontology_match_stage
        cypher, _ = _genes_by_ontology_match_stage(
            ontology="subcellular_localization",
            level=None, term_ids=["psortb_OuterMembrane"],
            organisms="MED4",
        )
        assert "[r:Gene_has_subcellular_localization]" in cypher

    def test_mode_1_walk_down_binds_r_for_single_label_tree(self):
        """Mode 1 for tcdb (single-label tree)."""
        from multiomics_explorer.kg.queries_lib import _genes_by_ontology_match_stage
        cypher, _ = _genes_by_ontology_match_stage(
            ontology="tcdb",
            level=None, term_ids=["tcdb:1.A.1"],
            organisms="MED4",
        )
        assert "[r:Gene_has_tcdb_family]" in cypher

    def test_mode_2_walk_up_binds_r_via_bind_up(self):
        """Mode 2 (level only) — bind_up from _hierarchy_walk carries r."""
        from multiomics_explorer.kg.queries_lib import _genes_by_ontology_match_stage
        cypher, _ = _genes_by_ontology_match_stage(
            ontology="signal_peptide_type",
            level=0, term_ids=None,
            organisms="MED4",
        )
        assert "[r:Gene_has_signal_peptide_type]" in cypher

    def test_collect_emits_bare_g(self):
        """The collect step produces distinct genes (not records),
        so multi-edge ontologies don't inflate the term-size."""
        from multiomics_explorer.kg.queries_lib import _genes_by_ontology_match_stage
        cypher, _ = _genes_by_ontology_match_stage(
            ontology="tcdb",
            level=None, term_ids=["tcdb:1.A.1"],
            organisms="MED4",
        )
        assert "collect(DISTINCT g) AS term_genes" in cypher
        # Guard the broken {g, r} shape doesn't return
        assert "collect(DISTINCT {g: g, r: r})" not in cypher


class TestPerTermPerGeneUnwindShape:
    """After the fix, per_term and per_gene UNWIND bare `g` (not records)."""

    def test_per_term_unwinds_bare_g(self):
        from multiomics_explorer.kg.queries_lib import build_genes_by_ontology_per_term
        cypher, _ = build_genes_by_ontology_per_term(
            ontology="tcdb", organism="MED4",
            level=None, term_ids=["tcdb:1.A.1"],
        )
        assert "UNWIND term_genes AS g" in cypher
        # Guard the pair/alias pattern is gone
        assert "UNWIND term_genes AS pair" not in cypher

    def test_per_gene_unwinds_bare_g(self):
        from multiomics_explorer.kg.queries_lib import build_genes_by_ontology_per_gene
        cypher, _ = build_genes_by_ontology_per_gene(
            ontology="cog_category", organism="MED4",
            level=0, term_ids=None,
        )
        assert "UNWIND term_genes AS g" in cypher
        assert "UNWIND term_genes AS pair" not in cypher


class TestGenesByOntologyDetailEdgeProps:
    """build_genes_by_ontology_detail projects exactly the columns the row's
    ontology owns. PSORTb / SignalP native scalars moved compact -> verbose;
    no cross-ontology null padding is emitted any more."""

    def test_subcellular_localization_emits_localization_score_in_verbose(self):
        from multiomics_explorer.kg.queries_lib import build_genes_by_ontology_detail
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="subcellular_localization",
            organism="MED4",
            term_ids=["psortb_OuterMembrane"],
            verbose=True,
        ))
        assert "r.score AS localization_score" in cypher
        # No foreign-ontology padding
        assert "null AS signal_peptide_probability" not in cypher
        assert "AS signal_peptide_cleavage_site" not in cypher

    def test_subcellular_localization_compact_omits_localization_score(self):
        from multiomics_explorer.kg.queries_lib import build_genes_by_ontology_detail
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="subcellular_localization",
            organism="MED4",
            term_ids=["psortb_OuterMembrane"],
        ))
        assert "AS localization_score" not in cypher

    def test_signal_peptide_type_emits_three_signalp_cols_in_verbose(self):
        from multiomics_explorer.kg.queries_lib import build_genes_by_ontology_detail
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="signal_peptide_type",
            organism="MED4",
            term_ids=["signalp_LIPO"],
            verbose=True,
        ))
        assert "r.probability AS signal_peptide_probability" in cypher
        assert "r.cleavage_site AS signal_peptide_cleavage_site" in cypher
        assert "r.cleavage_probability AS signal_peptide_cleavage_probability" in cypher
        assert "AS localization_score" not in cypher

    def test_signal_peptide_type_compact_omits_signalp_cols(self):
        from multiomics_explorer.kg.queries_lib import build_genes_by_ontology_detail
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="signal_peptide_type",
            organism="MED4",
            term_ids=["signalp_LIPO"],
        ))
        assert "AS signal_peptide_probability" not in cypher

    def test_pfam_emits_no_foreign_columns(self):
        """Non-owner ontology — the four PSORTb / SignalP columns are simply
        not part of a Pfam row."""
        from multiomics_explorer.kg.queries_lib import build_genes_by_ontology_detail
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="pfam",
            organism="MED4",
            term_ids=["pfam:PF00001"],
            verbose=True,
        ))
        assert "localization_score" not in cypher
        assert "signal_peptide_probability" not in cypher
        assert "signal_peptide_cleavage_site" not in cypher
        assert "signal_peptide_cleavage_probability" not in cypher
        # Pfam owns the three trust axes instead
        assert "AS evidence" in cypher
        assert "AS evidence_score" in cypher

    def test_detail_unwinds_bare_g(self):
        """2d.4 C6: the detail query no longer collects / unwinds a per-term
        gene list (quadratic memory) — it reads `WITH DISTINCT t, g` filtered
        to the page's buckets. Re-bind r still happens per (g, t)."""
        from multiomics_explorer.kg.queries_lib import build_genes_by_ontology_detail
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="tcdb",
            organism="MED4",
            term_ids=["tcdb:1.A.1"],
        ))
        assert "UNWIND term_genes" not in cypher
        assert "collect(DISTINCT g)" not in cypher
        assert "WITH DISTINCT t, g" in cypher

    def test_detail_owner_ontology_optional_match_rebinds_r(self):
        """PSORTb is flat — the detail builder re-binds `r` for the (g, t)
        pair with a direct OPTIONAL MATCH (no hierarchy, so no best-edge
        list comprehension)."""
        from multiomics_explorer.kg.queries_lib import build_genes_by_ontology_detail
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="subcellular_localization",
            organism="MED4",
            term_ids=["psortb_OuterMembrane"],
            verbose=True,
        ))
        assert "OPTIONAL MATCH (g)-[r:Gene_has_subcellular_localization]->(t)" in cypher
        assert "r.score AS localization_score" in cypher

    def test_detail_ontology_with_no_owned_columns_skips_the_rebind(self):
        """PSORTb compact owns no row columns, so `r` is never projected."""
        from multiomics_explorer.kg.queries_lib import build_genes_by_ontology_detail
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="subcellular_localization",
            organism="MED4",
            term_ids=["psortb_OuterMembrane"],
        ))
        assert "OPTIONAL MATCH (g)-[r:" not in cypher
        assert "localization_score" not in cypher


class TestGeneOntologyTermsRelBindingAndEdgeProps:
    """build_gene_ontology_terms binds r and emits edge-prop columns in
    BOTH leaf and rollup modes."""

    # --- leaf mode ---

    def test_leaf_mode_binds_r(self):
        from multiomics_explorer.kg.queries_lib import build_gene_ontology_terms
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="subcellular_localization",
            organism_name="MED4", mode="leaf",
        )
        assert "[r:Gene_has_subcellular_localization]" in cypher

    def test_leaf_mode_emits_owner_edge_prop(self):
        from multiomics_explorer.kg.queries_lib import build_gene_ontology_terms
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="signal_peptide_type",
            organism_name="MED4", mode="leaf", verbose=True,
        )
        assert "r.probability AS signal_peptide_probability" in cypher
        assert "r.cleavage_site AS signal_peptide_cleavage_site" in cypher
        assert "r.cleavage_probability AS signal_peptide_cleavage_probability" in cypher
        assert "AS localization_score" not in cypher

    def test_leaf_mode_non_owner_emits_no_foreign_columns(self):
        from multiomics_explorer.kg.queries_lib import build_gene_ontology_terms
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="pfam",
            organism_name="MED4", mode="leaf", verbose=True,
        )
        assert "localization_score" not in cypher
        assert "signal_peptide_probability" not in cypher
        assert "signal_peptide_cleavage_site" not in cypher
        assert "signal_peptide_cleavage_probability" not in cypher

    # --- rollup mode ---

    def test_rollup_mode_binds_r(self):
        from multiomics_explorer.kg.queries_lib import build_gene_ontology_terms
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="subcellular_localization",
            organism_name="MED4", mode="rollup", level=0,
        )
        assert "[r:Gene_has_subcellular_localization]" in cypher

    def test_rollup_mode_emits_owner_edge_prop(self):
        from multiomics_explorer.kg.queries_lib import build_gene_ontology_terms
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="subcellular_localization",
            organism_name="MED4", mode="rollup", level=0, verbose=True,
        )
        assert "r.score AS localization_score" in cypher

    def test_rollup_mode_flat_keeps_r_in_with_scope(self):
        """The flat-branch rollup `walk` includes a WITH stage; r must
        be preserved through it so the RETURN can project r.score."""
        from multiomics_explorer.kg.queries_lib import build_gene_ontology_terms
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="subcellular_localization",
            organism_name="MED4", mode="rollup", level=0, verbose=True,
        )
        # Must keep r through the WITH stage (otherwise RETURN r.score crashes)
        assert "WITH g, t, r" in cypher
        # Guard the legacy 2-var WITH doesn't linger
        assert "WITH g, t\nWHERE" not in cypher

    def test_rollup_mode_non_owner_emits_no_foreign_columns(self):
        from multiomics_explorer.kg.queries_lib import build_gene_ontology_terms
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="tcdb",
            organism_name="MED4", mode="rollup", level=0, verbose=True,
        )
        assert "localization_score" not in cypher
        assert "signal_peptide_probability" not in cypher


class TestBuildKGReleaseInfoQuery:
    """Layer-1 builder for the kg_release_info compatibility check."""

    def test_returns_cypher_and_empty_params(self):
        from multiomics_explorer.kg.queries_lib import build_kg_release_info

        cypher, params = build_kg_release_info()
        assert isinstance(cypher, str)
        assert params == {}

    def test_cypher_pulls_schema_info_optional_match(self):
        from multiomics_explorer.kg.queries_lib import build_kg_release_info

        cypher, _ = build_kg_release_info()
        # OPTIONAL MATCH is load-bearing: pre-2026-05-31 KGs have no
        # Schema_info node and we want a null row, not an empty result.
        assert "OPTIONAL MATCH (s:Schema_info" in cypher
        assert "id: 'schema_info'" in cypher

    def test_cypher_collects_labels_and_relationship_types(self):
        from multiomics_explorer.kg.queries_lib import build_kg_release_info

        cypher, _ = build_kg_release_info()
        assert "CALL db.labels()" in cypher
        assert "CALL db.relationshipTypes()" in cypher

    def test_cypher_returns_three_aliases(self):
        from multiomics_explorer.kg.queries_lib import build_kg_release_info

        cypher, _ = build_kg_release_info()
        # Three top-level RETURN aliases that api/functions.kg_release_info
        # destructures: schema_info, labels, rel_types.
        assert "AS schema_info" in cypher
        assert "AS labels" in cypher
        assert "AS rel_types" in cypher


class TestBuildKGReleaseInfoDataSources:
    """kg_release_info data_sources subquery
    (docs/tool-specs/kg-release-info-data-sources.md)."""

    def _cypher(self):
        from multiomics_explorer.kg.queries_lib import build_kg_release_info

        cypher, params = build_kg_release_info()
        assert params == {}
        return cypher

    def test_cypher_has_datasource_subquery(self):
        cypher = self._cypher()
        # Optional so a KG without DataSource nodes still returns one row.
        assert "OPTIONAL MATCH (d:DataSource)" in cypher
        assert "AS data_sources" in cypher

    def test_return_includes_data_sources_column(self):
        cypher = self._cypher()
        final_return = cypher.strip().splitlines()[-1]
        assert final_return.startswith("RETURN")
        for col in ("schema_info", "labels", "rel_types", "data_sources"):
            assert col in final_return

    def test_data_sources_ordered_by_id(self):
        cypher = self._cypher()
        assert "ORDER BY d.id" in cypher

    def test_data_sources_dois_coalesced(self):
        cypher = self._cypher()
        assert "coalesce(d.dois, [])" in cypher

    def test_data_sources_projects_fields(self):
        cypher = self._cypher()
        for field in ("d.id", "d.name", "d.version", "d.scope", "d.url"):
            assert field in cypher

    def test_data_sources_citations_coalesced(self):
        cypher = self._cypher()
        assert "citations: coalesce(d.citations, [])" in cypher


# ===========================================================================
# Publication "discusses" literature-index surface
# (docs/tool-specs/publication-discusses-surface.md)
# ===========================================================================


class TestBuildDiscussedByPublication:
    """New forward tool: discussed_by_publication detail builder.

    UNION ALL over Publication_discusses_gene + Publication_discusses_kegg_pathway,
    distinct edge vars (rg / rk). Per spec § 'Verified Cypher'.
    """

    def _build(self, **kw):
        from multiomics_explorer.kg.queries_lib import build_discussed_by_publication
        kw.setdefault("publication_dois", ["10.1038/ismej.2016.70"])
        return build_discussed_by_publication(**kw)

    def test_basic_matches_both_arms(self):
        cypher, params = self._build()
        assert "Publication_discusses_gene" in cypher
        assert "Publication_discusses_kegg_pathway" in cypher
        assert "UNION ALL" in cypher
        assert params["publication_dois"] == ["10.1038/ismej.2016.70"]

    def test_distinct_edge_vars(self):
        """Distinct edge variables rg / rk — reusing one var raises a CyVer
        conflicting-labels error (spec note)."""
        cypher, _ = self._build()
        assert "rg:Publication_discusses_gene" in cypher
        assert "rk:Publication_discusses_kegg_pathway" in cypher

    def test_case_insensitive_doi_match(self):
        cypher, _ = self._build()
        assert "toLower(p.doi) IN $publication_dois" in cypher

    def test_returns_compact_columns(self):
        cypher, _ = self._build()
        for col in ["doi", "entity_kind", "entity_id", "entity_name",
                    "organism", "prominence"]:
            assert f"AS {col}" in cypher, f"Missing compact column '{col}'"

    def test_gene_entity_name_coalesces_gene_name_product(self):
        cypher, _ = self._build()
        assert "coalesce(g.gene_name, g.product) AS entity_name" in cypher

    def test_pathway_organism_is_null_padding(self):
        """Pathway arm pads organism with explicit NULL (union shape)."""
        cypher, _ = self._build()
        assert "NULL AS organism_name" in cypher

    def test_pathway_entity_id_is_kegg_term_id(self):
        cypher, _ = self._build()
        assert "k.id AS entity_id" in cypher
        assert "'kegg_pathway' AS entity_kind" in cypher

    def test_gene_arm_literal_entity_kind(self):
        cypher, _ = self._build()
        assert "'gene' AS entity_kind" in cypher

    def test_compact_omits_evidence(self):
        cypher, _ = self._build(verbose=False)
        assert "evidence" not in cypher

    def test_verbose_adds_evidence(self):
        cypher, _ = self._build(verbose=True)
        assert "rg.evidence AS evidence" in cypher
        assert "rk.evidence AS evidence" in cypher

    def test_entity_kind_gene_drops_pathway_arm(self):
        """entity_kind='gene' emits only the gene UNION branch."""
        cypher, _ = self._build(entity_kind="gene")
        assert "Publication_discusses_gene" in cypher
        assert "Publication_discusses_kegg_pathway" not in cypher
        assert "UNION ALL" not in cypher

    def test_entity_kind_kegg_drops_gene_arm(self):
        cypher, _ = self._build(entity_kind="kegg_pathway")
        assert "Publication_discusses_kegg_pathway" in cypher
        assert "Publication_discusses_gene" not in cypher
        assert "UNION ALL" not in cypher

    def test_entity_kind_none_keeps_both(self):
        cypher, _ = self._build(entity_kind=None)
        assert "UNION ALL" in cypher

    def test_prominence_filter_in_params_and_where(self):
        cypher, params = self._build(prominence="central")
        assert params["prominence"] == "central"
        assert "$prominence" in cypher

    def test_prominence_none_no_param(self):
        cypher, params = self._build(prominence=None)
        # Filter is null-tolerant; builder may still emit the predicate guarded
        # by ($prominence IS NULL OR ...). Param is None when unset.
        assert params.get("prominence") in (None,)

    def test_order_by_deterministic(self):
        """Sort key: doi, entity_kind, prominence (central first), entity_id."""
        cypher, _ = self._build()
        assert "ORDER BY" in cypher
        order_tail = cypher[cypher.rindex("ORDER BY"):]
        assert "doi" in order_tail
        assert "entity_kind" in order_tail
        assert "prominence" in order_tail
        assert "entity_id" in order_tail

    def test_limit_clause(self):
        cypher, params = self._build(limit=50)
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 50

    def test_offset_emits_skip(self):
        cypher, params = self._build(limit=50, offset=10)
        assert "SKIP $offset" in cypher
        assert params["offset"] == 10
        assert cypher.index("SKIP") < cypher.index("LIMIT")

    def test_offset_zero_no_skip(self):
        cypher, params = self._build(limit=50, offset=0)
        assert "SKIP" not in cypher
        assert "offset" not in params

    def test_invalid_entity_kind_raises(self):
        with pytest.raises(ValueError):
            self._build(entity_kind="bogus")

    def test_invalid_prominence_raises(self):
        with pytest.raises(ValueError):
            self._build(prominence="loud")


class TestBuildDiscussedByPublicationSummary:
    """Summary builder: total_entries is UNFILTERED (sum of precomputed
    Publication.discussed_gene_count + discussed_pathway_count); every other
    rollup reflects the filtered set. Per spec § Summary fields."""

    def _build(self, **kw):
        from multiomics_explorer.kg.queries_lib import (
            build_discussed_by_publication_summary,
        )
        kw.setdefault("publication_dois", ["10.1038/ismej.2016.70"])
        return build_discussed_by_publication_summary(**kw)

    def test_returns_summary_keys(self):
        cypher, params = self._build()
        for key in ["total_entries", "total_matching", "by_entity_kind",
                    "by_prominence", "top_kegg_pathways", "top_publications"]:
            assert key in cypher, f"Missing summary key '{key}'"
        assert params["publication_dois"] == ["10.1038/ismej.2016.70"]

    def test_total_entries_uses_precomputed_node_counts(self):
        """total_entries sums discussed_gene_count + discussed_pathway_count —
        NOT re-running the detail query (spec § total_entries is unfiltered)."""
        cypher, _ = self._build()
        assert "discussed_gene_count" in cypher
        assert "discussed_pathway_count" in cypher

    def test_total_entries_unaffected_by_prominence_filter(self):
        """total_entries derivation must not apply prominence — only the
        filtered rollups do."""
        cypher_plain, _ = self._build()
        cypher_filt, params = self._build(prominence="central")
        # the prominence filter param flows for the filtered rollups
        assert params["prominence"] == "central"
        # precomputed-count expression present in both
        assert "discussed_gene_count" in cypher_filt

    def test_case_insensitive_doi_match(self):
        cypher, _ = self._build()
        assert "toLower(p.doi) IN $publication_dois" in cypher

    def test_invalid_entity_kind_raises(self):
        with pytest.raises(ValueError):
            self._build(entity_kind="bogus")

    def test_invalid_prominence_raises(self):
        with pytest.raises(ValueError):
            self._build(prominence="loud")


class TestBuildGeneOverviewDiscusses:
    """Extension 1: gene_overview gains per-row discussed_in_publication_count
    (compact, precomputed) + discussed_in_publications (verbose, {doi,
    prominence, evidence} list). Per spec § Extension 1."""

    def test_compact_includes_discussed_count(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM1428"], verbose=False)
        assert "discussed_in_publication_count" in cypher

    def test_compact_omits_verbose_discussed_list(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM1428"], verbose=False)
        assert "discussed_in_publications" not in cypher

    def test_verbose_adds_discussed_publications_list(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM1428"], verbose=True)
        assert "discussed_in_publications" in cypher

    def test_verbose_collects_doi_prominence_evidence(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM1428"], verbose=True)
        assert "Publication_discusses_gene" in cypher
        assert "prominence" in cypher
        assert "evidence" in cypher


class TestBuildGeneOverviewTopDiscussingPublications:
    """gene_overview envelope rollup builder: top_discussing_publications ranks
    publications by distinct queried-gene count. Per spec § Extension 1
    'Verified envelope Cypher'."""

    def _build(self, **kw):
        from multiomics_explorer.kg.queries_lib import (
            build_gene_overview_top_discussing_publications,
        )
        kw.setdefault("locus_tags", ["PMM1428"])
        return build_gene_overview_top_discussing_publications(**kw)

    def test_ranks_by_distinct_gene_count(self):
        cypher, params = self._build()
        assert "Publication_discusses_gene" in cypher
        assert "count(DISTINCT g)" in cypher
        assert "n_genes" in cypher
        assert params["locus_tags"] == ["PMM1428"]

    def test_returns_doi_title_n_genes(self):
        cypher, _ = self._build()
        assert "doi" in cypher
        assert "title" in cypher
        assert "n_genes" in cypher

    def test_order_by_n_genes_desc(self):
        cypher, _ = self._build()
        assert "ORDER BY n_genes DESC" in cypher


class TestBuildSearchOntologyDiscusses:
    """Extension 2: search_ontology gains discussed_by_n_publications
    (pattern-count, KEGG-only via ONTOLOGY_CONFIG discusses_rel gate) +
    verbose param + discussed_in_publications list. Per spec § Extension 2."""

    def test_kegg_config_declares_discusses_rel(self):
        """Gate driver: ONTOLOGY_CONFIG['kegg'] declares discusses_rel."""
        assert ONTOLOGY_CONFIG["kegg"].get("discusses_rel") == (
            "Publication_discusses_kegg_pathway"
        )

    def test_kegg_emits_pattern_count_column(self):
        cypher, _ = build_search_ontology(ontology="kegg", search_text="photosynthesis")
        assert "discussed_by_n_publications" in cypher
        assert "Publication_discusses_kegg_pathway" in cypher

    def test_pattern_count_reads_rel_from_config_not_inlined(self):
        """The builder reads the rel-type from config — non-kegg ontologies
        whose config lacks discusses_rel must NOT emit the column."""
        cypher, _ = build_search_ontology(ontology="go_bp", search_text="test")
        assert "discussed_by_n_publications" not in cypher
        assert "Publication_discusses_kegg_pathway" not in cypher

    def test_ec_does_not_emit_column(self):
        cypher, _ = build_search_ontology(ontology="ec", search_text="kinase")
        assert "discussed_by_n_publications" not in cypher

    def test_verbose_default_false_omits_discussed_list(self):
        cypher, _ = build_search_ontology(ontology="kegg", search_text="x")
        assert "discussed_in_publications" not in cypher

    def test_verbose_true_adds_discussed_list_on_kegg(self):
        cypher, _ = build_search_ontology(
            ontology="kegg", search_text="x", verbose=True,
        )
        assert "discussed_in_publications" in cypher

    def test_verbose_true_non_kegg_no_discussed_list(self):
        """verbose carries the DOI list only where the discusses gate fires."""
        cypher, _ = build_search_ontology(
            ontology="go_bp", search_text="x", verbose=True,
        )
        assert "discussed_in_publications" not in cypher


class TestBuildListPublicationsDiscusses:
    """Extension 3: list_publications gains per-row discussed_gene_count +
    discussed_pathway_count (precomputed node props). Per spec § Extension 3."""

    def test_row_includes_discussed_counts(self):
        cypher, _ = build_list_publications()
        assert "discussed_gene_count" in cypher
        assert "discussed_pathway_count" in cypher


class TestBuildListPublicationsSummaryDiscusses:
    """list_publications summary envelope gains by_discusses_coverage
    {has_discusses, no_discusses}. Per spec § Extension 3."""

    def test_summary_has_by_discusses_coverage(self):
        cypher, _ = build_list_publications_summary()
        assert "by_discusses_coverage" in cypher

    def test_coverage_splits_on_discussed_counts(self):
        cypher, _ = build_list_publications_summary()
        assert "has_discusses" in cypher
        assert "no_discusses" in cypher


# ===========================================================================
# Annotation-trust surface (PR 3a)
#
# One normalized trust vocabulary across 17 ontologies: a compact `evidence`
# column, verbose trust axes + native detail, generic config-validated trust
# filters, and three newly registered ontologies (interpro / ncbifam / merops).
# ===========================================================================


TRUST_ONTOLOGIES = [
    "go_bp", "go_mf", "go_cc", "ec", "kegg",
    "cog_category", "cyanorak_role", "tigr_role", "pfam", "brite",
    "tcdb", "cazy", "interpro", "ncbifam", "merops",
]

NO_TRUST_ONTOLOGIES = ["subcellular_localization", "signal_peptide_type"]


class TestOntologyRowColumns:
    """`ontology_row_columns(ontology, verbose)` — the columns a gene x term
    row of that ontology OWNS. Compact = comparable (evidence + the two
    materially-important categoricals); verbose = remaining trust axes then
    native detail. The api layer strips every owned-column-universe column
    the row's ontology does not own."""

    def test_compact_trust_ontology_owns_evidence_only(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns("go_bp", verbose=False) == ["evidence"]

    @pytest.mark.parametrize("ontology", TRUST_ONTOLOGIES)
    def test_every_trust_ontology_owns_evidence_in_compact(self, ontology):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert "evidence" in ontology_row_columns(ontology, verbose=False)

    @pytest.mark.parametrize("ontology", NO_TRUST_ONTOLOGIES)
    def test_psortb_signalp_own_no_compact_columns(self, ontology):
        """PSORTb / SignalP carry no trust axes — their native scalars move
        compact -> verbose."""
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns(ontology, verbose=False) == []

    def test_go_bp_verbose_adds_sources_and_score(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns("go_bp", verbose=True) == [
            "evidence", "sources", "evidence_score"]

    def test_kegg_verbose_has_no_evidence_score(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns("kegg", verbose=True) == [
            "evidence", "sources"]

    def test_brite_inherits_kegg_edge_axes(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns("brite", verbose=True) == [
            "evidence", "sources"]

    def test_tcdb_verbose_is_axes_then_native_detail(self):
        """TCDB cleanup: compact edge categoricals first, then the remaining
        axes (no evidence_score), then the renamed native detail."""
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        cols = ontology_row_columns("tcdb", verbose=True)
        assert cols[:3] == ["evidence", "tcdb_call", "tcdb_gate"]
        for col in ("sources", "tier", "identity", "qcov", "evalue",
                    "tcdb_scov", "tcdb_best_hit_rank", "tcdb_bitscore",
                    "tcdb_bitscore_ratio"):
            assert col in cols, col
        for gone in ("evidence_score", "confidence_score", "source_agreement",
                     "pfam_support", "go_support", "consensus_n",
                     "attachment_depth"):
            assert gone not in cols, gone

    def test_merops_compact_carries_call_class(self):
        """`call_class` is materially important — absence changes the
        biological reading, so it is compact, filterable and warned on."""
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns("merops", verbose=False) == [
            "evidence", "call_class"]

    def test_merops_verbose_is_compact_then_axes_then_native(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns("merops", verbose=True) == [
            "evidence", "call_class", "sources", "evidence_score", "tier",
            "confidence_score", "pfam_support", "best_hit_kind", "identity",
            "qcov", "evalue", "consensus_n", "best_hit_id",
        ]

    def test_interpro_compact_carries_interpro_type(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns("interpro", verbose=False) == [
            "evidence", "interpro_type"]

    def test_interpro_verbose(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns("interpro", verbose=True) == [
            "evidence", "interpro_type", "sources",
            "libraries", "evalue_library", "evalue", "match_count",
            "start", "end",
        ]

    def test_ncbifam_verbose(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns("ncbifam", verbose=True) == [
            "evidence", "sources", "evalue", "bit_score", "start", "end"]

    def test_psortb_verbose_keeps_localization_score_name(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns(
            "subcellular_localization", verbose=True) == ["localization_score"]

    def test_signalp_verbose_keeps_prefixed_column_names(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns("signal_peptide_type", verbose=True) == [
            "signal_peptide_probability",
            "signal_peptide_cleavage_site",
            "signal_peptide_cleavage_probability",
        ]

    def test_call_class_is_merops_only(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        for ontology in ALL_ONTOLOGIES:
            if ontology == "merops":
                continue
            assert "call_class" not in ontology_row_columns(
                ontology, verbose=True), ontology

    def test_interpro_type_is_interpro_only(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        for ontology in ALL_ONTOLOGIES:
            if ontology == "interpro":
                continue
            assert "interpro_type" not in ontology_row_columns(
                ontology, verbose=True), ontology

    def test_verbose_is_superset_of_compact(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        for ontology in ALL_ONTOLOGIES:
            compact = ontology_row_columns(ontology, verbose=False)
            verbose = ontology_row_columns(ontology, verbose=True)
            assert verbose[:len(compact)] == compact, ontology

    def test_unknown_ontology_raises(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        with pytest.raises(ValueError, match="not_an_ontology"):
            ontology_row_columns("not_an_ontology", verbose=False)


class TestOntologyTrustAxes:
    """`ontology_trust_axes(ontology)` — the comparable axes the ontology's
    gene edge carries. Drives the envelope `trust_axes` key and the
    unsupported-axis validation message."""

    def test_tcdb_has_three_axes(self):
        """TCDB cleanup G3: the evidence_score axis is retired for TCDB."""
        from multiomics_explorer.kg.queries_lib import ontology_trust_axes
        assert ontology_trust_axes("tcdb") == ["sources", "evidence", "tier"]

    def test_kegg_has_two_axes(self):
        from multiomics_explorer.kg.queries_lib import ontology_trust_axes
        assert ontology_trust_axes("kegg") == ["sources", "evidence"]

    def test_psortb_has_no_axes(self):
        from multiomics_explorer.kg.queries_lib import ontology_trust_axes
        assert ontology_trust_axes("subcellular_localization") == []

    def test_rank_prop_never_leaks_into_axes(self):
        from multiomics_explorer.kg.queries_lib import ontology_trust_axes
        for ontology in ALL_ONTOLOGIES:
            assert "rank_prop" not in ontology_trust_axes(ontology), ontology

    def test_unknown_ontology_raises(self):
        from multiomics_explorer.kg.queries_lib import ontology_trust_axes
        with pytest.raises(ValueError, match="not_an_ontology"):
            ontology_trust_axes("not_an_ontology")


class TestBuildTrustFilterClause:
    """`build_trust_filter_clause` — WHERE fragment on rel var `r`, plus its
    params. Generic names, config-validated per ontology. Defaults never
    filter on trust."""

    def test_no_filters_returns_empty_fragment_and_params(self):
        from multiomics_explorer.kg.queries_lib import build_trust_filter_clause
        frag, params = build_trust_filter_clause("tcdb")
        assert frag == ""
        assert params == {}

    def test_evidence_clause(self):
        from multiomics_explorer.kg.queries_lib import build_trust_filter_clause
        frag, params = build_trust_filter_clause(
            "go_bp", evidence=["curated", "signature"])
        assert "r.evidence IN $evidence" in frag
        assert params["evidence"] == ["curated", "signature"]

    def test_sources_clause_uses_any_over_list_prop(self):
        """`sources` is a list property — membership, not equality."""
        from multiomics_explorer.kg.queries_lib import build_trust_filter_clause
        frag, params = build_trust_filter_clause("tcdb", sources=["eggnog"])
        assert "any(s IN $sources WHERE s IN r.sources)" in frag
        assert params["sources"] == ["eggnog"]

    def test_max_tier_keeps_tier_null_rows(self):
        """Ground rule: eggNOG-only TCDB edges carry no tier and are kept."""
        from multiomics_explorer.kg.queries_lib import build_trust_filter_clause
        frag, params = build_trust_filter_clause("tcdb", max_tier=2)
        assert "(r.tier <= $max_tier OR r.tier IS NULL)" in frag
        assert params["max_tier"] == 2

    def test_min_evidence_score_clause(self):
        from multiomics_explorer.kg.queries_lib import build_trust_filter_clause
        frag, params = build_trust_filter_clause("merops", min_evidence_score=0.6)
        assert "r.evidence_score >= $min_evidence_score" in frag
        assert params["min_evidence_score"] == 0.6

    def test_call_class_clause(self):
        from multiomics_explorer.kg.queries_lib import build_trust_filter_clause
        frag, params = build_trust_filter_clause(
            "merops", call_class=["peptidase"])
        assert "r.call_class IN $call_class" in frag
        assert params["call_class"] == ["peptidase"]

    def test_fragment_is_a_bare_conjunction(self):
        """Callers splice the fragment into an existing WHERE — it must not
        open its own WHERE nor lead with AND."""
        from multiomics_explorer.kg.queries_lib import build_trust_filter_clause
        frag, _ = build_trust_filter_clause(
            "merops", call_class=["peptidase"], evidence=["curated"])
        assert not frag.strip().startswith("WHERE")
        assert not frag.strip().startswith("AND")
        assert " AND " in frag

    def test_unsupported_axis_raises_naming_the_ontology_axes(self):
        from multiomics_explorer.kg.queries_lib import build_trust_filter_clause
        with pytest.raises(ValueError) as excinfo:
            build_trust_filter_clause("kegg", max_tier=2)
        msg = str(excinfo.value)
        assert "max_tier" in msg
        assert "kegg" in msg
        # names the axes the ontology DOES carry, and routes to discovery
        assert "evidence" in msg
        assert "sources" in msg
        assert "trust_axes" in msg

    def test_call_class_on_non_merops_raises(self):
        from multiomics_explorer.kg.queries_lib import build_trust_filter_clause
        with pytest.raises(ValueError, match="call_class"):
            build_trust_filter_clause("tcdb", call_class=["peptidase"])

    def test_min_evidence_score_on_kegg_raises(self):
        """KEGG edges carry no evidence_score (null on 9 of 17)."""
        from multiomics_explorer.kg.queries_lib import build_trust_filter_clause
        with pytest.raises(ValueError, match="min_evidence_score"):
            build_trust_filter_clause("kegg", min_evidence_score=0.5)

    def test_any_trust_filter_on_psortb_raises(self):
        from multiomics_explorer.kg.queries_lib import build_trust_filter_clause
        with pytest.raises(ValueError, match="evidence"):
            build_trust_filter_clause(
                "subcellular_localization", evidence=["curated"])

    def test_max_tier_supported_on_merops(self):
        from multiomics_explorer.kg.queries_lib import build_trust_filter_clause
        frag, params = build_trust_filter_clause("merops", max_tier=1)
        assert "r.tier" in frag
        assert params["max_tier"] == 1


class TestTrustPredicatePlacement:
    """Spec section 7.1 — trust predicates bind at the gene -> leaf MATCH,
    BEFORE the hierarchy walk and BEFORE the collect(DISTINCT g) size
    collapse, so per-term gene-set sizes reflect the filtered edges."""

    def _merops_match_stage(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            _genes_by_ontology_match_stage,
        )
        return _genes_by_ontology_match_stage(
            ontology="merops", level=0, term_ids=None,
            organisms="Alteromonas macleodii MIT1002", **kwargs,
        )

    def test_call_class_predicate_precedes_hierarchy_walk(self):
        cypher, _ = self._merops_match_stage(call_class=["peptidase"])
        pred = cypher.index("r.call_class IN $call_class")
        walk = cypher.index("Merops_family_is_a_merops_family")
        assert pred < walk, cypher

    def test_call_class_predicate_precedes_size_collapse(self):
        cypher, _ = self._merops_match_stage(call_class=["peptidase"])
        pred = cypher.index("r.call_class IN $call_class")
        collapse = cypher.index("collect(DISTINCT g) AS term_genes")
        assert pred < collapse, cypher

    def test_predicate_binds_on_the_gene_leaf_rel_var(self):
        cypher, _ = self._merops_match_stage(call_class=["peptidase"])
        bind = cypher.index("[r:Gene_has_merops_family]")
        pred = cypher.index("r.call_class IN $call_class")
        assert bind < pred, cypher

    def test_params_carry_the_filter_values(self):
        _cypher, params = self._merops_match_stage(
            call_class=["peptidase"], evidence=["curated"], max_tier=2)
        assert params["call_class"] == ["peptidase"]
        assert params["evidence"] == ["curated"]
        assert params["max_tier"] == 2

    def test_no_filters_emits_no_trust_predicate(self):
        cypher, params = self._merops_match_stage()
        assert "r.call_class" not in cypher
        assert "r.evidence" not in cypher
        assert "call_class" not in params

    def test_walk_down_mode_also_binds_trust_predicate_before_collapse(self):
        from multiomics_explorer.kg.queries_lib import (
            _genes_by_ontology_match_stage,
        )
        cypher, _ = _genes_by_ontology_match_stage(
            ontology="tcdb", level=None, term_ids=["tcdb:3.A.1"],
            organisms="Prochlorococcus MED4", max_tier=2,
        )
        pred = cypher.index("r.tier <= $max_tier")
        collapse = cypher.index("collect(DISTINCT g) AS term_genes")
        assert pred < collapse, cypher

    @pytest.mark.parametrize("builder_name", [
        "build_genes_by_ontology_detail",
        "build_genes_by_ontology_per_term",
        "build_genes_by_ontology_per_gene",
    ])
    def test_all_three_gbo_builders_thread_trust_filters(self, builder_name):
        import multiomics_explorer.kg.queries_lib as ql
        builder = getattr(ql, builder_name)
        kw = dict(
            ontology="merops", organism="Alteromonas macleodii MIT1002",
            level=0, call_class=["peptidase"],
        )
        if builder_name == "build_genes_by_ontology_detail":
            kw = _detail_kw(**kw)  # 2d.4 C6 bucket-driven signature
        cypher, params = builder(**kw)
        assert "r.call_class IN $call_class" in cypher
        assert params["call_class"] == ["peptidase"]

    def test_gene_ontology_terms_threads_trust_filters(self):
        from multiomics_explorer.kg.queries_lib import build_gene_ontology_terms
        cypher, params = build_gene_ontology_terms(
            locus_tags=["MIT1002_03660"], ontology="merops",
            organism_name="Alteromonas macleodii MIT1002",
            mode="leaf", call_class=["peptidase"],
        )
        assert "r.call_class IN $call_class" in cypher
        assert params["call_class"] == ["peptidase"]

    def test_gene_ontology_terms_summary_threads_trust_filters(self):
        from multiomics_explorer.kg.queries_lib import (
            build_gene_ontology_terms_summary,
        )
        cypher, params = build_gene_ontology_terms_summary(
            locus_tags=["MIT1002_03660"], ontology="merops",
            organism_name="Alteromonas macleodii MIT1002",
            mode="leaf", call_class=["peptidase"],
        )
        assert "r.call_class IN $call_class" in cypher
        assert params["call_class"] == ["peptidase"]

    def test_ontology_landscape_threads_trust_filters(self):
        from multiomics_explorer.kg.queries_lib import build_ontology_landscape
        cypher, params = build_ontology_landscape(
            ontology="merops", organism_name="Alteromonas macleodii MIT1002",
            call_class=["peptidase"],
        )
        assert "r.call_class IN $call_class" in cypher
        assert params["call_class"] == ["peptidase"]

    def test_landscape_predicate_precedes_per_term_aggregation(self):
        from multiomics_explorer.kg.queries_lib import build_ontology_landscape
        cypher, _ = build_ontology_landscape(
            ontology="merops", organism_name="Alteromonas macleodii MIT1002",
            call_class=["peptidase"],
        )
        pred = cypher.index("r.call_class IN $call_class")
        agg = cypher.index("count(DISTINCT g) AS n_g_per_term")
        assert pred < agg, cypher

    def test_unsupported_axis_raises_from_the_builder(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        with pytest.raises(ValueError, match="call_class"):
            build_genes_by_ontology_detail(**_detail_kw(
                ontology="tcdb", organism="Prochlorococcus MED4",
                level=1, call_class=["peptidase"],
            ))


class TestOneEdgePerGeneTermRebind:
    """Spec section 7.2 — on hierarchical trust ontologies a rollup row's `t`
    is an ancestor reachable by several gene edges. Trust columns come from
    the gene's best edge under `t` (rank_prop desc), rebound via a
    list-comprehension + apoc.coll.sortMulti, so there is exactly one row per
    (gene, term)."""

    def test_merops_rollup_sorts_edges_by_confidence_score(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="merops", organism="Alteromonas macleodii MIT1002", level=0,
        ))
        assert "apoc.coll.sortMulti(" in cypher
        assert "'confidence_score'" in cypher

    def test_rebind_breaks_ties_deterministically(self):
        """KG ask A6 (2026-10-28): edges tied on rank key and attachment level
        fell back to storage order, so `sources` flipped between imports.
        The last sort keys are the leaf term id, then the joined sources —
        both ascending (`^`)."""
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="go_bp", organism="Prochlorococcus MED4", level=3,
        ))
        assert "attachment_id: l2.id" in cypher
        assert "'attachment_level', '^attachment_id', '^sources_key']" in cypher

    def test_hierarchical_trust_ontology_uses_the_rebind(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="go_bp", organism="Prochlorococcus MED4", level=3,
        ))
        assert "apoc.coll.sortMulti(" in cypher

    def test_flat_ontology_keeps_the_direct_optional_match(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="cog_category", organism="Prochlorococcus MED4", level=0,
        ))
        assert "OPTIONAL MATCH (g)-[r:Gene_in_cog_category]->(t)" in cypher
        assert "apoc.coll.sortMulti(" not in cypher

    def test_no_duplicate_gene_term_rows_from_distinct_plus_rel(self):
        """Guard the PSORTb-era `RETURN DISTINCT ... r.*` duplication."""
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="tcdb", organism="Prochlorococcus MED4", level=2,
        ))
        assert "WITH DISTINCT t, g" in cypher

    def test_psortb_has_no_rebind_and_no_trust_columns_in_compact(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="subcellular_localization",
            organism="Prochlorococcus MED4",
            term_ids=["psortb_OuterMembrane"],
        ))
        assert "apoc.coll.sortMulti(" not in cypher
        assert "AS localization_score" not in cypher


class TestOntologyRowColumnsInCypher:
    """The projected RETURN columns are exactly `ontology_row_columns`.
    No cross-ontology null padding survives (the api layer no longer strips
    a fixed `_EDGE_PROP_COLS` union)."""

    def test_tcdb_compact_projects_the_trust_axes_but_no_native_detail(self):
        """The trust axes ride along in compact so the envelope rollups and
        the tier-null warning have rows to read; the api layer strips them
        back off the rows. Native `verbose_edge` detail stays verbose-only."""
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="tcdb", organism="Prochlorococcus MED4", level=2,
        ))
        for col in ("evidence", "sources", "tier", "tcdb_call", "tcdb_gate"):
            assert f"AS {col}" in cypher, col
        assert "AS evidence_score" not in cypher
        assert "AS tcdb_scov" not in cypher
        assert "AS tcdb_bitscore" not in cypher

    def test_compact_row_columns_still_exclude_the_extra_axes(self):
        """`ontology_row_columns` — what the api layer keeps — is unchanged:
        the forced projection is a query-side concern only."""
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        compact = ontology_row_columns("tcdb", verbose=False)
        assert compact[:3] == ["evidence", "tcdb_call", "tcdb_gate"]
        assert "sources" not in compact and "tier" not in compact
        forced = ontology_row_columns(
            "tcdb", verbose=False, force_trust_axes=True)
        assert "sources" in forced and "tier" in forced
        assert "evidence_score" not in forced

    def test_tcdb_verbose_projects_axes_and_native_detail(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="tcdb", organism="Prochlorococcus MED4", level=2,
            verbose=True,
        ))
        for col in ("evidence", "sources", "tier", "tcdb_call", "tcdb_gate",
                    "identity", "qcov", "evalue", "tcdb_scov",
                    "tcdb_best_hit_rank", "tcdb_bitscore",
                    "tcdb_bitscore_ratio"):
            assert f"AS {col}" in cypher, col
        for gone in ("attachment_depth", "source_agreement", "evidence_score"):
            assert f"AS {gone}" not in cypher, gone

    def test_merops_compact_projects_call_class(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="merops", organism="Alteromonas macleodii MIT1002", level=0,
        ))
        assert "AS call_class" in cypher

    def test_interpro_compact_projects_interpro_type_from_the_term(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="interpro", organism="Prochlorococcus MED4", level=0,
        ))
        assert "t.interpro_type AS interpro_type" in cypher

    def test_no_foreign_ontology_null_padding(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="tcdb", organism="Prochlorococcus MED4", level=2,
            verbose=True,
        ))
        assert "null AS localization_score" not in cypher
        assert "null AS signal_peptide_probability" not in cypher
        assert "null AS call_class" not in cypher

    def test_gene_ontology_terms_verbose_projects_native_detail(self):
        from multiomics_explorer.kg.queries_lib import build_gene_ontology_terms
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0392"], ontology="tcdb",
            organism_name="Prochlorococcus MED4", mode="leaf", verbose=True,
        )
        assert "AS tcdb_scov" in cypher
        assert "AS tcdb_best_hit_rank" in cypher
        assert "AS attachment_depth" not in cypher
        assert "AS evidence_score" not in cypher

    def test_gene_ontology_terms_compact_omits_native_detail(self):
        from multiomics_explorer.kg.queries_lib import build_gene_ontology_terms
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0392"], ontology="tcdb",
            organism_name="Prochlorococcus MED4", mode="leaf",
        )
        assert "AS attachment_depth" not in cypher
        assert "AS evidence" in cypher


class TestLeafFilterMostSpecificAttachment:
    """Spec section 7.3 — the leaf filter walks the whole ancestor chain
    (`*1..`, was one hop). TCDB additionally restricts to
    `attachment_depth = 'most_specific'` unless `include_superseded`."""

    def test_tcdb_leaf_filter_uses_transitive_star_one(self):
        from multiomics_explorer.kg.queries_lib import build_gene_ontology_terms
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0392"], ontology="tcdb",
            organism_name="Prochlorococcus MED4", mode="leaf",
        )
        assert re.search(r"Tcdb_family_is_a_tcdb_family\*1\.\.\d*\]", cypher)

    def test_merops_leaf_filter_uses_transitive_star_one(self):
        from multiomics_explorer.kg.queries_lib import build_gene_ontology_terms
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["MIT1002_03660"], ontology="merops",
            organism_name="Alteromonas macleodii MIT1002", mode="leaf",
        )
        assert "Merops_family_is_a_merops_family*1..]->(t)" in cypher

    def test_leaf_filter_is_not_single_hop_anymore(self):
        from multiomics_explorer.kg.queries_lib import build_gene_ontology_terms
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0392"], ontology="tcdb",
            organism_name="Prochlorococcus MED4", mode="leaf",
        )
        assert "-[:Tcdb_family_is_a_tcdb_family]->(t)" not in cypher

    def test_attachment_depth_predicate_is_tcdb_only(self):
        from multiomics_explorer.kg.queries_lib import build_gene_ontology_terms
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["MIT1002_03660"], ontology="merops",
            organism_name="Alteromonas macleodii MIT1002", mode="leaf",
        )
        assert "attachment_depth" not in cypher

    def test_summary_builder_applies_the_same_leaf_predicate(self):
        """TCDB cleanup: the summary's leaf mode is gated like the detail."""
        from multiomics_explorer.kg.queries_lib import (
            build_gene_ontology_terms_summary,
        )
        cypher, params = build_gene_ontology_terms_summary(
            locus_tags=["PMM0392"], ontology="tcdb",
            organism_name="Prochlorococcus MED4", mode="leaf",
        )
        assert "attachment_depth" not in cypher
        assert re.search(r"Tcdb_family_is_a_tcdb_family\*1\.\.\d*\]", cypher)
        _assert_tcdb_gate_pass(cypher, params)

class TestFacetGeneralization:
    """`tree` keeps its name and behaviour; the facet mechanism generalizes
    so InterPro's `interpro_type` binds on `t` after the walk."""

    # Byte-identical BRITE goldens captured before the facet generalization
    # (2026-08-27, worktree slice3a-annotation-trust). `tree` output must not
    # move when the facet mechanism is introduced.
    # 2d.4 (C2/C3) regrouped the size collapse and the RETURN per
    # (organism, term) bucket; the facet-bearing head (MATCH .. WHERE) is
    # what this golden guards and it stays byte-identical.
    BRITE_PER_TERM_GOLDEN = (
        "MATCH (g:Gene {organism_name: $org})-[r:Gene_has_kegg_ko]->(ko:KeggTerm)"
        "-[:Kegg_term_in_brite_category]->(leaf:BriteCategory)\n"
        "MATCH (leaf)-[:Brite_category_is_a_brite_category*0..]->(t:BriteCategory)\n"
        "WHERE t.level = $level AND t.tree = $tree\n"
        "\n"
    )

    def test_brite_per_term_cypher_is_byte_identical(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_term,
        )
        cypher, params = build_genes_by_ontology_per_term(
            ontology="brite", organism="MED4", level=1, tree="transporters",
        )
        assert cypher.startswith(self.BRITE_PER_TERM_GOLDEN), cypher
        assert ("WITH t, g.organism_name AS org, collect(DISTINCT g) AS term_genes"
                in cypher)
        assert "ORDER BY organism_name, term_id" in cypher
        assert params["tree"] == "transporters"

    def test_brite_landscape_still_filters_on_tree(self):
        from multiomics_explorer.kg.queries_lib import build_ontology_landscape
        cypher, params = build_ontology_landscape(
            ontology="brite", organism_name="MED4", tree="transporters",
        )
        assert "WHERE t.tree = $tree" in cypher
        assert params["tree"] == "transporters"

    def test_tree_on_non_brite_still_raises(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        with pytest.raises(ValueError, match="tree"):
            build_genes_by_ontology_detail(**_detail_kw(
                ontology="kegg", organism="MED4", level=1, tree="transporters",
            ))

    def test_interpro_type_binds_on_the_term(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, params = build_genes_by_ontology_detail(**_detail_kw(
            ontology="interpro", organism="Prochlorococcus MED4", level=0,
            interpro_type="HOMOLOGOUS_SUPERFAMILY",
        ))
        assert "t.interpro_type = $interpro_type" in cypher
        assert params["interpro_type"] == "HOMOLOGOUS_SUPERFAMILY"

    def test_interpro_type_binds_after_the_hierarchy_walk(self):
        from multiomics_explorer.kg.queries_lib import (
            _genes_by_ontology_match_stage,
        )
        cypher, _ = _genes_by_ontology_match_stage(
            ontology="interpro", level=0, term_ids=None,
            organisms="Prochlorococcus MED4", interpro_type="FAMILY",
        )
        walk = cypher.index("Interpro_entry_is_a_interpro_entry")
        facet = cypher.index("t.interpro_type = $interpro_type")
        assert walk < facet, cypher

    def test_interpro_type_on_non_interpro_raises(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        with pytest.raises(ValueError, match="interpro_type"):
            build_genes_by_ontology_detail(**_detail_kw(
                ontology="tcdb", organism="MED4", level=1,
                interpro_type="FAMILY",
            ))

    def test_interpro_type_applies_in_term_ids_mode(self):
        """Mode 1 (walk DOWN) must honour the facet too — enrichment forces
        the caller to name a stratum, so it cannot be a no-op there."""
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, params = build_genes_by_ontology_detail(**_detail_kw(
            ontology="interpro", organism="Prochlorococcus MED4",
            term_ids=["interpro:IPR027417"], interpro_type="DOMAIN",
        ))
        assert "t.interpro_type = $interpro_type" in cypher
        assert params["interpro_type"] == "DOMAIN"

    def test_term_ids_facet_binds_on_the_input_term_before_the_walk(self):
        from multiomics_explorer.kg.queries_lib import (
            _genes_by_ontology_match_stage,
        )
        cypher, _ = _genes_by_ontology_match_stage(
            ontology="interpro", level=None,
            term_ids=["interpro:IPR027417"],
            organisms="Prochlorococcus MED4", interpro_type="FAMILY",
        )
        facet = cypher.index("t.interpro_type = $interpro_type")
        walk = cypher.index("Interpro_entry_is_a_interpro_entry")
        assert facet < walk, cypher

    def test_tree_applies_in_term_ids_mode(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_term,
        )
        cypher, params = build_genes_by_ontology_per_term(
            ontology="brite", organism="MED4",
            term_ids=["br:ko02000"], tree="transporters",
        )
        assert "t.tree = $tree" in cypher
        assert params["tree"] == "transporters"

    def test_term_ids_mode_without_a_facet_is_unchanged(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, params = build_genes_by_ontology_detail(**_detail_kw(
            ontology="interpro", organism="Prochlorococcus MED4",
            term_ids=["interpro:IPR027417"],
        ))
        assert "interpro_type = $" not in cypher
        assert "interpro_type" not in params

    def test_gene_ontology_terms_accepts_interpro_type(self):
        from multiomics_explorer.kg.queries_lib import build_gene_ontology_terms
        cypher, params = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="interpro",
            organism_name="Prochlorococcus MED4", mode="leaf",
            interpro_type="DOMAIN",
        )
        assert "t.interpro_type = $interpro_type" in cypher
        assert params["interpro_type"] == "DOMAIN"

    def test_landscape_accepts_interpro_type(self):
        from multiomics_explorer.kg.queries_lib import build_ontology_landscape
        cypher, params = build_ontology_landscape(
            ontology="interpro", organism_name="Prochlorococcus MED4",
            interpro_type="FAMILY",
        )
        assert "t.interpro_type = $interpro_type" in cypher
        assert params["interpro_type"] == "FAMILY"


class TestLandscapeInterproStratum:
    """Spec section 7.7 — InterPro landscape rows group by
    (interpro_type, level), so an ORA stratum is a testable unit."""

    def test_interpro_type_is_in_the_grouping_key(self):
        from multiomics_explorer.kg.queries_lib import build_ontology_landscape
        cypher, _ = build_ontology_landscape(
            ontology="interpro", organism_name="Prochlorococcus MED4",
        )
        assert "t.interpro_type AS interpro_type" in cypher

    def test_interpro_type_is_returned(self):
        from multiomics_explorer.kg.queries_lib import build_ontology_landscape
        cypher, _ = build_ontology_landscape(
            ontology="interpro", organism_name="Prochlorococcus MED4",
        )
        assert "RETURN" in cypher
        tail = cypher[cypher.index("RETURN"):]
        assert "interpro_type" in tail

    def test_non_interpro_landscape_has_no_interpro_type_column(self):
        from multiomics_explorer.kg.queries_lib import build_ontology_landscape
        cypher, _ = build_ontology_landscape(
            ontology="kegg", organism_name="Prochlorococcus MED4",
        )
        assert "interpro_type" not in cypher

    def test_merops_landscape_accepts_call_class(self):
        """Landscape sizes must match the enrichment tested sets."""
        from multiomics_explorer.kg.queries_lib import build_ontology_landscape
        cypher, params = build_ontology_landscape(
            ontology="merops", organism_name="Alteromonas macleodii MIT1002",
            call_class=["peptidase"],
        )
        assert "r.call_class IN $call_class" in cypher
        assert params["call_class"] == ["peptidase"]


class TestSearchOntologyTrustSurface:
    """PR 3a adds the `interpro_type` facet plus compact `gene_count` /
    `organism_count` to search_ontology. Browse mode and multi-ontology are
    PR 3b."""

    def test_compact_returns_gene_count_and_organism_count(self):
        cypher, _ = build_search_ontology(
            ontology="merops", search_text="protease",
        )
        assert "t.gene_count AS gene_count" in cypher
        assert "t.organism_count AS organism_count" in cypher

    def test_interpro_type_facet_filters_the_search(self):
        cypher, params = build_search_ontology(
            ontology="interpro", search_text="kinase",
            interpro_type="DOMAIN",
        )
        assert "t.interpro_type = $interpro_type" in cypher
        assert params["interpro_type"] == "DOMAIN"

    def test_interpro_type_on_non_interpro_raises(self):
        with pytest.raises(ValueError, match="interpro_type"):
            build_search_ontology(
                ontology="kegg", search_text="transport",
                interpro_type="DOMAIN",
            )

    def test_summary_builder_accepts_interpro_type(self):
        cypher, params = build_search_ontology_summary(
            ontology="interpro", search_text="kinase", interpro_type="FAMILY",
        )
        assert "t.interpro_type = $interpro_type" in cypher
        assert params["interpro_type"] == "FAMILY"

    def test_new_ontologies_use_their_fulltext_index(self):
        for ontology, index in [
            ("interpro", "interproEntryFullText"),
            ("ncbifam", "ncbifamFamilyFullText"),
            ("merops", "meropsFamilyFullText"),
        ]:
            cypher, _ = build_search_ontology(
                ontology=ontology, search_text="x")
            assert index in cypher, ontology


class TestVocabularyQueryBuilders:
    """Spec section 7.6 — `ControlledVocabulary` owns values / descriptions /
    signals; the pivot query is the fallback when the node is missing."""

    def test_build_vocab_values_reads_the_vocabulary_node(self):
        from multiomics_explorer.kg.queries_lib import build_vocab_values
        cypher, params = build_vocab_values(
            applies_to="Gene_has_merops_family", prop="call_class")
        assert "ControlledVocabulary" in cypher
        assert "$applies_to" in cypher
        assert "$prop" in cypher
        assert params["applies_to"] == "Gene_has_merops_family"
        assert params["prop"] == "call_class"

    def test_build_vocab_values_returns_values_and_description(self):
        from multiomics_explorer.kg.queries_lib import build_vocab_values
        cypher, _ = build_vocab_values(
            applies_to="Gene_has_merops_family", prop="call_class")
        assert "v.values" in cypher
        assert "v.description" in cypher
        assert "v.sparse" in cypher

    def test_build_vocab_values_returns_value_descriptions(self):
        """Backlog 2.3: KG B1 added `value_descriptions` (list parallel to
        `values`) — the per-value text `list_filter_values` puts on rows."""
        from multiomics_explorer.kg.queries_lib import build_vocab_values
        cypher, _ = build_vocab_values(
            applies_to="Gene_has_merops_family", prop="call_class")
        assert "v.value_descriptions AS value_descriptions" in cypher

    def test_pivot_over_an_edge_property(self):
        from multiomics_explorer.kg.queries_lib import build_vocab_pivot_values
        cypher, _ = build_vocab_pivot_values(
            applies_to="Gene_has_merops_family", prop="call_class", kind="edge")
        assert "[r:Gene_has_merops_family]" in cypher
        assert "DISTINCT r.call_class AS value" in cypher
        assert "ORDER BY value" in cypher

    def test_pivot_over_a_node_property(self):
        from multiomics_explorer.kg.queries_lib import build_vocab_pivot_values
        cypher, _ = build_vocab_pivot_values(
            applies_to="InterproEntry", prop="interpro_type", kind="node")
        assert ":InterproEntry" in cypher
        assert ".interpro_type AS value" in cypher
        assert "ORDER BY value" in cypher

    def test_pivot_rejects_unknown_kind(self):
        from multiomics_explorer.kg.queries_lib import build_vocab_pivot_values
        with pytest.raises(ValueError, match="kind"):
            build_vocab_pivot_values(
                applies_to="InterproEntry", prop="interpro_type", kind="bogus")

    def test_evidence_score_signals_builder(self):
        from multiomics_explorer.kg.queries_lib import (
            build_evidence_score_signals,
        )
        cypher, params = build_evidence_score_signals(
            edge_types=["Gene_has_tcdb_family", "Gene_has_merops_family"])
        assert "ControlledVocabulary" in cypher
        assert "'evidence_score'" in cypher
        assert "signals" in cypher
        assert params["edge_types"] == [
            "Gene_has_tcdb_family", "Gene_has_merops_family"]


class TestNewOntologyCypherNames:
    """Every label / edge / index the three new ontologies use is read from
    the registry, never inlined by hand."""

    @pytest.mark.parametrize("ontology,label,rel", [
        ("interpro", "InterproEntry", "Gene_has_interpro_entry"),
        ("ncbifam", "NcbifamFamily", "Gene_has_ncbifam_family"),
        ("merops", "MeropsFamily", "Gene_has_merops_family"),
    ])
    def test_hierarchy_walk_binds_label_and_rel(self, ontology, label, rel):
        frag = _hierarchy_walk(ontology, direction="up")
        assert frag["leaf_label"] == label
        assert f"[r:{rel}]" in frag["bind_up"]

    def test_interpro_walks_its_is_a_hierarchy(self):
        frag = _hierarchy_walk("interpro", direction="up")
        assert "Interpro_entry_is_a_interpro_entry*0.." in frag["walk_up"]

    def test_merops_walks_its_is_a_hierarchy(self):
        frag = _hierarchy_walk("merops", direction="up")
        assert "Merops_family_is_a_merops_family*0.." in frag["walk_up"]

    def test_ncbifam_is_flat(self):
        frag = _hierarchy_walk("ncbifam", direction="up")
        assert frag["walk_up"] == ""
        assert "(t:NcbifamFamily)" in frag["bind_up"]

    @pytest.mark.parametrize("ontology", ["interpro", "ncbifam", "merops"])
    def test_detail_builder_works_for_the_new_ontologies(self, ontology):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, params = build_genes_by_ontology_detail(**_detail_kw(
            ontology=ontology, organism="Prochlorococcus MED4", level=0,
        ))
        assert ONTOLOGY_CONFIG[ontology]["gene_rel"] in cypher
        # 2d.4 C6: organism scope = the page's organisms
        assert params["orgs"] == ["Prochlorococcus MED4"]


class TestGeneOverviewMeropsNcbifamColumns:
    """Spec section 7.8 — gene_overview surfaces the protease / family-domain
    routing signals from precomputed Gene properties."""

    def test_detail_projects_merops_classes_defaulted_to_empty(self):
        cypher, _ = build_gene_overview(locus_tags=["MIT1002_03660"])
        assert "coalesce(g.merops_classes, []) AS merops_classes" in cypher

    def test_detail_projects_ncbifam_family_count_defaulted_to_zero(self):
        cypher, _ = build_gene_overview(locus_tags=["MIT1002_03660"])
        assert (
            "coalesce(g.ncbifam_family_count, 0) AS ncbifam_family_count"
            in cypher
        )

    def test_merops_evidence_score_max_is_not_coalesced(self):
        """Twin of tcdb_evidence_score_max — null means no MEROPS call."""
        cypher, _ = build_gene_overview(locus_tags=["MIT1002_03660"])
        assert (
            "g.merops_evidence_score_max AS merops_evidence_score_max" in cypher
        )
        assert "coalesce(g.merops_evidence_score_max" not in cypher

    def test_summary_emits_by_merops_class(self):
        cypher, _ = build_gene_overview_summary(locus_tags=["MIT1002_03660"])
        assert "by_merops_class" in cypher

    def test_summary_emits_has_ncbifam(self):
        cypher, _ = build_gene_overview_summary(locus_tags=["MIT1002_03660"])
        assert "has_ncbifam" in cypher


class TestGeneOverviewFamilyCountColumns:
    """Backlog 3.4 — gene_overview surfaces tcdb_family_count and
    cazy_family_count (both KG precomputes: tcdb = attachment_depth=
    'most_specific' edges only since the 2026-08-29 rebuild),
    plus the has_tcdb / has_cazy envelope counts."""

    def test_detail_projects_tcdb_assignment_count_from_the_precompute(self):
        """TCDB cleanup: Gene.tcdb_family_count -> Gene.tcdb_assignment_count
        (KG rename, no alias); read the precompute zero-filled."""
        cypher, _ = build_gene_overview(locus_tags=["PMM0392"])
        assert re.search(
            r"coalesce\(g\.tcdb_assignment_count, 0\) AS tcdb_assignment_count",
            cypher)
        assert "tcdb_family_count" not in cypher

    def test_detail_projects_cazy_family_count_defaulted_to_zero(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM0392"])
        assert "coalesce(g.cazy_family_count, 0) AS cazy_family_count" in cypher

    def test_summary_emits_has_tcdb_from_the_precompute(self):
        cypher, _ = build_gene_overview_summary(locus_tags=["PMM0392"])
        assert "tcdb_assignment_count" in cypher
        assert "AS has_tcdb" in cypher
        assert "tcdb_family_count" not in cypher

    def test_summary_emits_has_cazy(self):
        cypher, _ = build_gene_overview_summary(locus_tags=["PMM0392"])
        assert "AS has_cazy" in cypher
        head = cypher[: cypher.index("AS has_cazy")]
        assert "cazy_family_count" in head[head.rfind("size(") :]


# ===========================================================================
# PR 3b — annotation-trust surface, term side (RED)
#
# `ontology_term_details` (spec §7.5, design §6), `search_ontology` browse
# mode (spec §7.4, design §7), the aggregate-only trust-rollup projection for
# `genes_by_ontology` (spec §13) and the public `TRUST_FILTER_AXIS` /
# `verbose_edge_pairs` names.
# ===========================================================================

import re as _re3b

from multiomics_explorer.kg import queries_lib as _ql3b
from multiomics_explorer.kg.queries_lib import ONTOLOGY_CONFIG as _CFG3B

_ORG3B = "Prochlorococcus MED4"

# Every term-node label the registry knows: 17 `label`s + PfamClan (18).
_ALL_TERM_LABELS_3B = sorted(
    {cfg["label"] for cfg in _CFG3B.values()}
    | {cfg["parent_label"] for cfg in _CFG3B.values() if "parent_label" in cfg}
)
_ALL_HIERARCHY_RELS_3B = sorted(
    {rel for cfg in _CFG3B.values() for rel in cfg["hierarchy_rels"]}
)
_ALL_BRIDGES_3B = [
    (rel, target, kind)
    for cfg in _CFG3B.values()
    for (rel, target, kind) in (cfg.get("bridges_out") or [])
]
_ALL_GENE_RELS_3B = sorted({cfg["gene_rel"] for cfg in _CFG3B.values()})

_BATCH6_3B = [
    "tcdb:3.A.1", "merops.family:S14", "interpro:IPR000362",
    "ncbifam:NF000812", "go:0006979", "bogus:xyz",
]


def _otd3b(**kwargs):
    kwargs.setdefault("term_ids", list(_BATCH6_3B))
    return _ql3b.build_ontology_term_details(**kwargs)


class TestTrustPublicNames:
    """Spec §13 (ii): `_TRUST_FILTER_AXIS` / `_verbose_edge_pairs` get public
    names; the old names stay as aliases for one release."""

    def test_trust_filter_axis_is_public(self):
        assert _ql3b.TRUST_FILTER_AXIS is _ql3b._TRUST_FILTER_AXIS

    def test_trust_filter_axis_shape(self):
        assert _ql3b.TRUST_FILTER_AXIS == {
            "sources": "sources", "evidence": "evidence",
            "max_tier": "tier", "min_evidence_score": "evidence_score",
        }

    def test_verbose_edge_pairs_is_public(self):
        assert _ql3b.verbose_edge_pairs is _ql3b._verbose_edge_pairs

    def test_verbose_edge_pairs_normalizes_entries(self):
        pairs = _ql3b.verbose_edge_pairs(
            {"verbose_edge": ["evalue", ("score", "localization_score")]})
        assert pairs == [("evalue", "evalue"), ("score", "localization_score")]

    def test_api_layer_imports_the_public_names(self):
        from multiomics_explorer.api import functions as api
        assert api.TRUST_FILTER_AXIS is _ql3b.TRUST_FILTER_AXIS
        assert api.verbose_edge_pairs is _ql3b.verbose_edge_pairs


class TestBuildOntologyTermDetails:
    """Spec §7.5: one UNWIND batch, label guard over all 18 labels, null-safe
    collects, is-a union + bridge union generated from config."""

    def test_returns_tuple(self):
        cypher, params = _otd3b()
        assert isinstance(cypher, str)
        assert isinstance(params, dict)

    def test_unwinds_term_ids_param(self):
        cypher, params = _otd3b()
        assert "UNWIND $term_ids AS tid" in cypher
        assert params["term_ids"] == _BATCH6_3B
        assert "tcdb:3.A.1" not in cypher

    def test_empty_term_ids_raises(self):
        with pytest.raises(ValueError, match="term_ids"):
            _otd3b(term_ids=[])

    @pytest.mark.parametrize("label", _ALL_TERM_LABELS_3B)
    def test_label_guard_names_every_registry_label(self, label):
        cypher, _ = _otd3b()
        assert f"t:{label}" in cypher

    def test_label_guard_covers_exactly_19_labels(self):
        cypher, _ = _otd3b()
        guarded = set(_re3b.findall(r"\bt:([A-Za-z]+)", cypher))
        assert set(_ALL_TERM_LABELS_3B) <= guarded
        # 18 ontology labels + PfamClan; 18 -> 19 with KeggModule (kegg-module-ontology spec)
        assert len(_ALL_TERM_LABELS_3B) == 19

    def test_lookup_is_optional_so_missing_ids_survive(self):
        cypher, _ = _otd3b()
        assert "OPTIONAL MATCH (t {id: tid})" in cypher

    def test_not_found_is_t_is_null(self):
        cypher, _ = _otd3b()
        assert "t IS NULL AS not_found" in cypher

    @pytest.mark.parametrize("rel", _ALL_HIERARCHY_RELS_3B)
    def test_hierarchy_union_covers_every_config_rel(self, rel):
        cypher, _ = _otd3b()
        assert rel in cypher

    def test_parents_walk_outgoing_children_walk_incoming(self):
        """(t)-[:is_a]->(p) = parent; (t)<-[:is_a]-(c) = child."""
        cypher, _ = _otd3b()
        assert _re3b.search(r"\(t\)-\[:[A-Za-z_|]+\]->\(p\)", cypher), (
            "parents must be the outgoing is-a hop")
        assert _re3b.search(r"\(t\)<-\[:[A-Za-z_|]+\]-\(c\)", cypher), (
            "children must be the incoming is-a hop")

    def test_children_capped_at_50_with_total(self):
        cypher, _ = _otd3b()
        assert "[0..50]" in cypher
        assert "count(DISTINCT c) AS children_total" in cypher

    def test_collects_are_null_safe(self):
        cypher, _ = _otd3b()
        assert "CASE WHEN p IS NULL THEN null" in cypher
        assert "CASE WHEN c IS NULL THEN null" in cypher
        assert "CASE WHEN b IS NULL THEN null" in cypher
        assert "WHERE x IS NOT NULL" in cypher

    @pytest.mark.parametrize("rel,target,kind", _ALL_BRIDGES_3B,
                             ids=[b[0] for b in _ALL_BRIDGES_3B])
    def test_bridge_union_covers_every_config_bridge(self, rel, target, kind):
        cypher, _ = _otd3b()
        assert rel in cypher

    def test_bridge_rows_carry_rel_type_and_props(self):
        cypher, _ = _otd3b()
        assert "type(b)" in cypher
        assert "properties(b)" in cypher
        assert "count(b) AS links_total" in cypher

    @pytest.mark.parametrize("col", [
        "term_id", "not_found", "name", "description", "level", "level_kind",
        "is_informative", "gene_count", "organism_count", "direct_gene_count",
        "parents", "children_total", "children", "links_total", "links_out",
    ])
    def test_return_column(self, col):
        cypher, _ = _otd3b()
        assert _re3b.search(rf"(AS|,|\s){col}\b", cypher.split("RETURN")[-1])

    def test_row_carries_node_labels_for_ontology_derivation(self):
        """`ontology` per row is derived from labels(t) via the registry."""
        cypher, _ = _otd3b()
        assert "labels(t)" in cypher

    @pytest.mark.parametrize("prop", [
        "tcdb_id", "family_class", "interpro_type", "short_name", "tree_code",
        "ncbifam_id", "cazy_id",
    ])
    def test_term_details_compact_props_are_reachable(self, prop):
        """Each registry `term_details_compact` prop is either projected
        flat or reachable through a `t{.*}` map."""
        cypher, _ = _otd3b()
        assert f"t.{prop}" in cypher or "t{.*}" in cypher

    def test_router_ambiguous_not_projected_by_builder(self):
        """`router_ambiguous` is derived api-side (out-degree + interpro_type);
        the builder never projects it (polish-alpha5: dead column removed)."""
        for kwargs in ({}, {"verbose": True}, {"link_kinds": ["router"]}):
            cypher, _ = _otd3b(**kwargs)
            assert "router_ambiguous" not in cypher

    # --- link_kinds filter (applies on the bridge block) ---

    def test_link_kinds_none_keeps_every_bridge(self):
        cypher, _ = _otd3b(link_kinds=None)
        for rel, _t, _k in _ALL_BRIDGES_3B:
            assert rel in cypher

    def test_link_kinds_router_drops_composition_and_membership(self):
        cypher, _ = _otd3b(link_kinds=["router"])
        for rel, _t, kind in _ALL_BRIDGES_3B:
            if kind == "router":
                assert rel in cypher, rel
            else:
                assert rel not in cypher, rel

    def test_link_kinds_composition_and_membership_keep_both(self):
        cypher, _ = _otd3b(link_kinds=["composition", "membership"])
        for rel, _t, kind in _ALL_BRIDGES_3B:
            assert (rel in cypher) == (kind in ("composition", "membership")), rel

    def test_unknown_link_kind_raises(self):
        with pytest.raises(ValueError, match="link_kind"):
            _otd3b(link_kinds=["sideways"])

    # --- verbose: properties + genes_by_organism ---

    def test_compact_has_no_genes_by_organism(self):
        cypher, _ = _otd3b(verbose=False)
        assert "genes_by_organism" not in cypher

    def test_verbose_projects_full_property_map(self):
        cypher, _ = _otd3b(verbose=True)
        assert "t{.*} AS properties" in cypher

    def test_verbose_genes_by_organism_walks_subtree_then_gene_rel(self):
        cypher, _ = _otd3b(verbose=True)
        assert "genes_by_organism" in cypher
        assert "*0.." in cypher
        assert "organism_name" in cypher
        assert "count(DISTINCT g)" in cypher

    @pytest.mark.parametrize("gene_rel", _ALL_GENE_RELS_3B)
    def test_verbose_genes_by_organism_union_covers_every_gene_rel(self, gene_rel):
        cypher, _ = _otd3b(verbose=True)
        assert gene_rel in cypher

    # --- organism scope ---

    def test_no_organism_no_organism_gene_count(self):
        cypher, params = _otd3b()
        assert "organism_gene_count" not in cypher
        assert _ORG3B not in params.values()

    def test_organism_is_a_parameter(self):
        cypher, params = _otd3b(organism=_ORG3B)
        assert _ORG3B in params.values()
        assert _ORG3B not in cypher

    def test_organism_adds_compact_organism_gene_count(self):
        cypher, _ = _otd3b(organism=_ORG3B)
        assert "AS organism_gene_count" in cypher

    def test_organism_scopes_verbose_genes_by_organism(self):
        cypher, params = _otd3b(organism=_ORG3B, verbose=True)
        assert "genes_by_organism" in cypher
        assert "AS organism_gene_count" in cypher
        assert _ORG3B in params.values()

    def test_regression_harness_can_reach_the_builder(self):
        """`TOOL_BUILDERS` pins the builder by import; keep it importable."""
        from multiomics_explorer.kg.queries_lib import build_ontology_term_details
        assert callable(build_ontology_term_details)


class TestBuildSearchOntologyBrowse:
    """Spec §7.4: `search_text` None / '' -> browse (plain label MATCH, sort
    gene_count DESC, id; score null)."""

    def _browse(self, ontology="merops", **kw):
        kw.setdefault("search_text", None)
        return build_search_ontology(ontology=ontology, **kw)

    def test_none_search_text_has_no_fulltext_call(self):
        cypher, params = self._browse()
        assert "db.index.fulltext" not in cypher
        assert "search_text" not in params

    def test_empty_string_is_browse_too(self):
        cypher, params = self._browse(search_text="")
        assert "db.index.fulltext" not in cypher
        assert "search_text" not in params

    def test_matches_the_config_label(self):
        cypher, _ = self._browse()
        assert "MATCH (t:MeropsFamily)" in cypher

    @pytest.mark.parametrize("ontology", [k for k in _CFG3B if k != "pfam"])
    def test_every_single_label_ontology_browses_its_label(self, ontology):
        cypher, _ = self._browse(ontology=ontology)
        assert f"(t:{_CFG3B[ontology]['label']})" in cypher
        assert "db.index.fulltext" not in cypher

    def test_pfam_browse_is_dual_label(self):
        cypher, _ = self._browse(ontology="pfam")
        assert "t:Pfam" in cypher
        assert "t:PfamClan" in cypher
        assert "db.index.fulltext" not in cypher

    def test_sort_is_gene_count_desc_then_id(self):
        cypher, _ = self._browse()
        assert _re3b.search(
            r"ORDER BY\s+(t\.)?gene_count DESC,\s*(t\.)?id\b", cypher), cypher

    def test_score_is_null(self):
        cypher, _ = self._browse()
        assert _re3b.search(r"\bnull AS score\b", cypher, _re3b.IGNORECASE)

    def test_no_score_desc_sort_in_browse(self):
        cypher, _ = self._browse()
        assert "ORDER BY score DESC" not in cypher

    def test_level_filter(self):
        cypher, params = self._browse(level=1)
        assert "t.level = $level" in cypher
        assert params["level"] == 1

    def test_informative_only_predicate_is_null_safe(self):
        cypher, _ = self._browse(informative_only=True)
        assert "coalesce(t.is_uninformative, '') <> 'true'" in cypher

    def test_min_gene_count_filter(self):
        cypher, params = self._browse(min_gene_count=5)
        assert "gene_count >= $min_gene_count" in cypher
        assert params["min_gene_count"] == 5

    def test_min_gene_count_absent_by_default(self):
        cypher, params = self._browse()
        assert "$min_gene_count" not in cypher
        assert "min_gene_count" not in params

    def test_interpro_facet_in_browse(self):
        cypher, params = self._browse(
            ontology="interpro", interpro_type="HOMOLOGOUS_SUPERFAMILY")
        assert "t.interpro_type = $interpro_type" in cypher
        assert params["interpro_type"] == "HOMOLOGOUS_SUPERFAMILY"

    def test_brite_tree_facet_in_browse(self):
        cypher, params = self._browse(ontology="brite", tree="transporters")
        assert "t.tree = $tree" in cypher
        assert params["tree"] == "transporters"

    def test_pagination_in_browse(self):
        cypher, params = self._browse(limit=10, offset=20)
        assert "SKIP $offset" in cypher
        assert "LIMIT $limit" in cypher
        assert params["limit"] == 10
        assert params["offset"] == 20
        assert cypher.index("SKIP") < cypher.index("LIMIT")

    @pytest.mark.parametrize("col", [
        "id", "name", "level", "gene_count", "organism_count",
        "is_informative", "tree", "tree_code",
    ])
    def test_browse_keeps_the_compact_columns(self, col):
        cypher, _ = self._browse()
        assert f"AS {col}" in cypher

    def test_browse_facet_column_on_interpro(self):
        cypher, _ = self._browse(ontology="interpro")
        assert "t.interpro_type AS interpro_type" in cypher

    def test_kegg_browse_keeps_discusses_count(self):
        cypher, _ = self._browse(ontology="kegg")
        assert "discussed_by_n_publications" in cypher

    # --- organism scope ---

    def test_organism_scope_counts_per_organism_genes(self):
        cypher, params = self._browse(
            ontology="interpro", organism=_ORG3B, min_gene_count=5,
            interpro_type="HOMOLOGOUS_SUPERFAMILY")
        assert "Gene_has_interpro_entry" in cypher
        assert "organism_name" in cypher
        assert "count(DISTINCT g) AS org_gene_count" in cypher
        assert "org_gene_count >= $min_gene_count" in cypher
        assert _ORG3B in params.values()
        assert _ORG3B not in cypher

    def test_organism_scope_sorts_by_org_gene_count(self):
        cypher, _ = self._browse(organism=_ORG3B)
        assert _re3b.search(r"ORDER BY\s+org_gene_count DESC,\s*(t\.)?id\b", cypher)

    def test_organism_scope_emits_organism_gene_count_column(self):
        cypher, _ = self._browse(organism=_ORG3B)
        assert "AS organism_gene_count" in cypher

    def test_no_organism_no_organism_gene_count(self):
        cypher, _ = self._browse()
        assert "organism_gene_count" not in cypher

    def test_organism_scope_uses_the_ontology_gene_rel(self):
        cypher, _ = self._browse(ontology="merops", organism=_ORG3B)
        assert "Gene_has_merops_family" in cypher

    # --- search mode is unchanged ---

    def test_search_mode_still_uses_fulltext(self):
        cypher, params = build_search_ontology(
            ontology="merops", search_text="protease")
        assert "db.index.fulltext.queryNodes('meropsFamilyFullText'" in cypher
        assert "ORDER BY score DESC" in cypher
        assert params["search_text"] == "protease"

    def test_search_mode_accepts_min_gene_count(self):
        cypher, params = build_search_ontology(
            ontology="merops", search_text="protease", min_gene_count=3)
        assert "gene_count >= $min_gene_count" in cypher
        assert params["min_gene_count"] == 3

    def test_search_mode_accepts_organism_scope(self):
        cypher, params = build_search_ontology(
            ontology="merops", search_text="protease", organism=_ORG3B)
        assert "org_gene_count" in cypher
        assert _ORG3B in params.values()


class TestBuildSearchOntologySummaryBrowse:
    def _summary(self, ontology="merops", **kw):
        kw.setdefault("search_text", None)
        return build_search_ontology_summary(ontology=ontology, **kw)

    def test_browse_summary_has_no_fulltext_call(self):
        cypher, params = self._summary()
        assert "db.index.fulltext" not in cypher
        assert "search_text" not in params

    def test_empty_string_is_browse(self):
        cypher, _ = self._summary(search_text="")
        assert "db.index.fulltext" not in cypher

    @pytest.mark.parametrize("col", [
        "total_entries", "total_matching", "score_max", "score_median",
    ])
    def test_browse_summary_keeps_flat_keys(self, col):
        cypher, _ = self._summary()
        assert col in cypher

    def test_browse_summary_rolls_up_by_level_over_the_full_match(self):
        cypher, _ = self._summary()
        assert "by_level" in cypher

    def test_browse_summary_level_filter(self):
        cypher, params = self._summary(level=1)
        assert "t.level = $level" in cypher
        assert params["level"] == 1

    def test_browse_summary_min_gene_count(self):
        cypher, params = self._summary(min_gene_count=5)
        assert "$min_gene_count" in cypher
        assert params["min_gene_count"] == 5

    def test_browse_summary_organism_scope(self):
        cypher, params = self._summary(organism=_ORG3B, min_gene_count=5)
        assert "org_gene_count" in cypher
        assert _ORG3B in params.values()

    def test_pfam_browse_summary_dual_label(self):
        cypher, _ = self._summary(ontology="pfam")
        assert "t:Pfam" in cypher
        assert "t:PfamClan" in cypher
        assert "db.index.fulltext" not in cypher

    def test_search_summary_unchanged(self):
        cypher, params = build_search_ontology_summary(
            ontology="merops", search_text="protease")
        assert "db.index.fulltext.queryNodes('meropsFamilyFullText'" in cypher
        assert params["search_text"] == "protease"


class TestBuildSearchOntologyVerboseColumns:
    """Design §3.4 verbose: description, level_kind, direct_gene_count
    (hierarchical labels only), config `term_verbose` union."""

    def test_compact_has_no_description(self):
        cypher, _ = build_search_ontology(
            ontology="tcdb", search_text="transport", verbose=False)
        assert "AS description" not in cypher
        assert "AS level_kind" not in cypher

    def test_verbose_adds_description_and_level_kind(self):
        cypher, _ = build_search_ontology(
            ontology="tcdb", search_text="transport", verbose=True)
        assert "t.description AS description" in cypher
        assert "t.level_kind AS level_kind" in cypher

    @pytest.mark.parametrize("ontology", ["tcdb", "tigr_role"])
    def test_verbose_direct_gene_count_on_hierarchical_label(self, ontology):
        cypher, _ = build_search_ontology(
            ontology=ontology, search_text="transport", verbose=True)
        assert "t.direct_gene_count AS direct_gene_count" in cypher

    @pytest.mark.parametrize("ontology", ["ncbifam", "cog_category"])
    def test_verbose_no_direct_gene_count_on_flat_label(self, ontology):
        cypher, _ = build_search_ontology(
            ontology=ontology, search_text="x", verbose=True)
        assert "direct_gene_count" not in cypher

    @pytest.mark.parametrize("ontology,props", [
        ("tcdb", ["superfamily", "tcdb_substrate_count", "direction",
                  "proteins"]),
        ("ncbifam", ["family_type", "gene_symbol"]),
        ("merops", ["family_class", "catalytic_type", "peptidase_gene_count"]),
    ])
    def test_verbose_term_verbose_union(self, ontology, props):
        cypher, _ = build_search_ontology(
            ontology=ontology, search_text="x", verbose=True)
        for prop in props:
            assert f"t.{prop} AS {prop}" in cypher, prop

    @pytest.mark.parametrize("ontology,props", [
        ("tcdb", ["superfamily", "tcdb_substrate_count", "direction",
                  "proteins"]),
        ("merops", ["family_class", "catalytic_type", "peptidase_gene_count"]),
    ])
    def test_compact_never_projects_term_verbose(self, ontology, props):
        cypher, _ = build_search_ontology(
            ontology=ontology, search_text="x", verbose=False)
        for prop in props:
            assert f"AS {prop}" not in cypher, prop

    def test_verbose_columns_in_browse_mode(self):
        cypher, _ = build_search_ontology(
            ontology="merops", search_text=None, verbose=True)
        assert "t.description AS description" in cypher
        assert "t.family_class AS family_class" in cypher

    def test_kegg_verbose_keeps_discussed_list(self):
        cypher, _ = build_search_ontology(
            ontology="kegg", search_text="x", verbose=True)
        assert "discussed_in_publications" in cypher
        assert "t.description AS description" in cypher

    def test_pfam_verbose_projects_in_both_union_arms(self):
        cypher, _ = build_search_ontology(
            ontology="pfam", search_text="x", verbose=True)
        assert cypher.count("t.description AS description") == 2


class TestBuildGenesByOntologyTrustRollups:
    """Spec §13 (i): the full-match trust rollups come from Cypher
    aggregations — never a second per-row scan."""

    def _build(self, **kw):
        kw.setdefault("ontology", "tcdb")
        kw.setdefault("organism", _ORG3B)
        if "term_ids" not in kw:
            kw.setdefault("level", 2)
        return _ql3b.build_genes_by_ontology_trust_rollups(**kw)

    def test_returns_tuple(self):
        cypher, params = self._build()
        assert isinstance(cypher, str) and isinstance(params, dict)

    @pytest.mark.parametrize("fragment", [
        "AS locus_tag", "AS term_id", "AS gene_name", "AS product",
        "AS term_name",
    ])
    def test_no_per_row_projection(self, fragment):
        cypher, _ = self._build()
        assert fragment not in cypher

    def test_no_pagination(self):
        cypher, params = self._build()
        assert "LIMIT" not in cypher
        assert "SKIP" not in cypher
        assert "limit" not in params and "offset" not in params

    def test_is_an_aggregation(self):
        cypher, _ = self._build()
        assert "count(" in cypher or "apoc.coll.frequencies" in cypher

    @pytest.mark.parametrize("key", [
        "by_evidence", "by_tier", "by_sources",
    ])
    def test_returns_the_envelope_rollup(self, key):
        cypher, _ = self._build()
        assert key in cypher

    def test_scored_ontology_returns_evidence_score_stats(self):
        # TCDB carries no evidence_score after the 3a cleanup (spec G3);
        # MEROPS still does.
        cypher, _ = self._build(ontology="merops", level=1)
        assert "evidence_score_stats" in cypher

    def test_tcdb_has_no_evidence_score_stats(self):
        cypher, _ = self._build()
        assert "evidence_score_stats" not in cypher

    def test_merops_returns_by_call_class(self):
        cypher, _ = self._build(ontology="merops", level=1)
        assert "by_call_class" in cypher
        assert "call_class" in cypher

    def test_tier_null_bucket_is_explicit(self):
        cypher, _ = self._build()
        assert "'null'" in cypher

    def test_trust_filters_bind_before_the_rollup(self):
        cypher, params = self._build(sources=["eggnog"], max_tier=2)
        assert "$sources" in cypher
        assert params["sources"] == ["eggnog"]
        assert "$max_tier" in cypher
        assert params["max_tier"] == 2
        assert "r.tier IS NULL" in cypher

    def test_size_filters_are_parameters(self):
        """2d.4 C5: on a best-edge-rebind ontology the size bounds act
        through `$bucket_set` (Query A's surviving buckets), not a re-sized
        collect."""
        cypher, params = self._build(
            min_gene_set_size=5, max_gene_set_size=500,
            buckets=[{"organism_name": _ORG3B, "term_id": "tcdb:3.A.1"}])
        assert "$bucket_set" in cypher
        assert params["bucket_set"] == {f"{_ORG3B}|tcdb:3.A.1": True}

    def test_organism_is_a_parameter(self):
        cypher, params = self._build()
        assert _ORG3B in params.values()
        assert _ORG3B not in cypher

    def test_term_ids_mode(self):
        _, params = self._build(term_ids=["tcdb:3.A.1"])
        assert ["tcdb:3.A.1"] in params.values()

    def test_facet_binds_on_the_term(self):
        cypher, params = self._build(
            ontology="interpro", level=0, interpro_type="FAMILY")
        assert "t.interpro_type = $interpro_type" in cypher
        assert params["interpro_type"] == "FAMILY"

    def test_missing_level_and_term_ids_raises(self):
        with pytest.raises(ValueError, match="level.*term_ids"):
            _ql3b.build_genes_by_ontology_trust_rollups(
                ontology="tcdb", organism=_ORG3B)


# ===========================================================================
# Slice 4 — light surface + paper-batch absorption (spec
# docs/tool-specs/2026-08-27-slice4-light-surface.md). Stage 1 RED.
# ===========================================================================


class TestBuildListOrganismsAnnotationRollups:
    """Spec §3.3 / §7.1: the four ORG-001 organism-level annotation counts are
    `coalesce(o.<prop>, 0)` compact columns on the detail builder, and the
    summary builder emits the `top_annotation_capability` rollup."""

    _COLS = (
        "peptidase_gene_count",
        "nonpeptidase_homolog_gene_count",
        "interpro_gene_count",
        "ncbifam_gene_count",
    )

    @pytest.mark.parametrize("col", _COLS)
    def test_detail_builder_projects_coalesced_count(self, col):
        from multiomics_explorer.kg.queries_lib import build_list_organisms
        cypher, _ = build_list_organisms()
        assert f"coalesce(o.{col}, 0) AS {col}" in cypher

    def test_detail_columns_sit_after_measured_metabolite_count(self):
        """Spec §3.3: compact, after `measured_metabolite_count`."""
        from multiomics_explorer.kg.queries_lib import build_list_organisms
        cypher, _ = build_list_organisms()
        anchor = cypher.index("AS measured_metabolite_count")
        for col in self._COLS:
            assert cypher.index(f"AS {col}") > anchor, col

    def test_verbose_keeps_the_four_columns(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms
        cypher, _ = build_list_organisms(verbose=True)
        for col in self._COLS:
            assert f"coalesce(o.{col}, 0) AS {col}" in cypher

    def test_summary_builder_emits_top_annotation_capability(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms_summary
        cypher, _ = build_list_organisms_summary()
        assert "top_annotation_capability" in cypher
        for col in self._COLS:
            assert col in cypher, col

    def test_summary_builder_keeps_existing_rollups(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms_summary
        cypher, _ = build_list_organisms_summary()
        for key in ("by_value_kind", "by_metric_type", "by_compartment",
                    "by_cluster_type", "by_organism_type",
                    "by_measurement_capability"):
            assert key in cypher, key

    def test_no_new_filter_param(self):
        """Decided 2026-08-27: no `min_peptidase_gene_count` — counts are for
        reading, not selecting."""
        import inspect
        from multiomics_explorer.kg.queries_lib import (
            build_list_organisms, build_list_organisms_summary,
        )
        for fn in (build_list_organisms, build_list_organisms_summary):
            assert "min_peptidase_gene_count" not in inspect.signature(fn).parameters


class TestClusterTypeVocabulary:
    """Spec §3.4 / §7.4: `cluster_type` values come from the
    `ControlledVocabulary {applies_to:'ClusteringAnalysis',
    property:'cluster_type'}` node; the constant is the offline fallback."""

    _SIX = {
        "condition_comparison", "diel", "time_course",
        "expression_bin", "decay_pattern", "genomic_island",
    }

    def test_vocab_read_targets_the_clustering_analysis_node(self):
        from multiomics_explorer.kg.queries_lib import build_vocab_values
        cypher, params = build_vocab_values(
            applies_to="ClusteringAnalysis", prop="cluster_type")
        assert "ControlledVocabulary" in cypher
        assert params == {"applies_to": "ClusteringAnalysis",
                          "prop": "cluster_type"}
        assert "v.values AS values" in cypher
        assert "v.description AS description" in cypher

    def test_pivot_fallback_is_a_node_pivot(self):
        from multiomics_explorer.kg.queries_lib import build_vocab_pivot_values
        cypher, _ = build_vocab_pivot_values(
            applies_to="ClusteringAnalysis", prop="cluster_type", kind="node")
        assert "MATCH (n:ClusteringAnalysis)" in cypher
        assert "DISTINCT n.cluster_type AS value" in cypher

    def test_valid_cluster_types_is_the_six_value_set(self):
        from multiomics_explorer.kg.constants import VALID_CLUSTER_TYPES
        assert VALID_CLUSTER_TYPES == self._SIX


# ---------------------------------------------------------------------------
# Metabolite CURIE resolver (metabolite-identity surface §A; supersedes the
# backlog 3.2 bare-alias resolver builder)
# ---------------------------------------------------------------------------


class TestBuildResolveMetaboliteCuries:
    """`build_resolve_metabolite_curies(curies)` — metabolite-identity surface
    (spec docs/tool-specs/metabolite-identity-surface.md §A). Replaces
    `build_resolve_metabolite_aliases`: one UNWIND round-trip over CURIEs
    already normalised in the api layer; index path (`Metabolite.id`) first,
    `all_identifiers` scan only on a miss, then the `recurated_from_ids` and
    `ChemicalRole` diagnostics branches.

    Imports happen inside each test so pre-impl collection still passes.
    """

    def _build(self, curies):
        from multiomics_explorer.kg.queries_lib import (
            build_resolve_metabolite_curies,
        )
        return build_resolve_metabolite_curies(curies)

    def test_returns_cypher_and_params(self):
        out = self._build(["kegg.compound:C00244"])
        assert isinstance(out, tuple) and len(out) == 2
        cypher, params = out
        assert isinstance(cypher, str)
        assert isinstance(params, dict)

    def test_params_is_exactly_curies(self):
        curies = ["kegg.compound:C00244", "chebi:14654", "hmdb:HMDB0000122"]
        _, params = self._build(curies)
        assert params == {"curies": curies}

    def test_unwinds_curies(self):
        cypher, _ = self._build(["chebi:14654"])
        assert "UNWIND $curies AS c" in cypher

    def test_index_first_match_on_metabolite_id(self):
        cypher, _ = self._build(["chebi:14654"])
        assert "MATCH (m:Metabolite {id: c})" in cypher

    def test_all_identifiers_fallback_only_on_miss(self):
        cypher, _ = self._build(["chebi:14654"])
        assert "c IN m.all_identifiers" in cypher
        assert "size(direct) = 0" in cypher
        # Index path precedes the list-membership scan.
        assert cypher.index("{id: c}") < cypher.index("all_identifiers")

    def test_recurated_branch(self):
        cypher, _ = self._build(["kegg.compound:C00525"])
        assert "recurated_from_ids" in cypher
        assert "AS recurated_to" in cypher

    def test_chemical_role_branch(self):
        cypher, _ = self._build(["chebi:10004"])
        assert "(r:ChemicalRole)" in cypher
        assert "AS roles" in cypher
        # Role match on own id OR any of its chebi: identifiers.
        assert "r.id = c" in cypher
        assert "c IN r.all_identifiers" in cypher

    def test_removed_stereo_xref_branch(self):
        """An id removed from a generic node because it names a more
        specific stereo form (`Metabolite.removed_stereo_xrefs`) is a
        diagnostic, never a resolution."""
        cypher, _ = self._build(["chebi:41582"])
        assert "removed_stereo_xrefs" in cypher
        assert "AS stereo_removed_from" in cypher
        return_clause = cypher[cypher.rfind("RETURN"):]
        assert "stereo_removed_from" in return_clause
        # Gated like the other diagnostics.
        assert cypher.count("size(canonical) = 0") >= 3

    def test_diagnostic_branches_gated_on_no_canonical(self):
        cypher, _ = self._build(["kegg.compound:C00525"])
        assert cypher.count("size(canonical) = 0") >= 2

    def test_return_columns(self):
        cypher, _ = self._build(["chebi:14654"])
        return_clause = cypher[cypher.rfind("RETURN"):]
        for col in ("c AS curie", "canonical", "recurated_to", "AS roles"):
            assert col in return_clause, f"missing {col!r} in final RETURN"

    def test_misses_still_produce_a_row(self):
        """Unresolved CURIEs must still yield a row (OPTIONAL MATCH)."""
        cypher, _ = self._build(["kegg.compound:C99999"])
        assert "OPTIONAL MATCH" in cypher

    def test_no_legacy_xref_property_matching(self):
        cypher, _ = self._build(["chebi:14654"])
        for legacy in ("m.kegg_compound_id =", "m.chebi_id =",
                       "m.hmdb_id =", "m.mnxm_id ="):
            assert legacy not in cypher

    def test_legacy_alias_builder_removed(self):
        import multiomics_explorer.kg.queries_lib as ql
        assert not hasattr(ql, "build_resolve_metabolite_aliases")


# ---------------------------------------------------------------------------
# Paged builders: ORDER BY must end in a key unique for the row grain, or
# SKIP/LIMIT pages overlap (duplicates + silently dropped rows) — backlog 2c.1.
# ---------------------------------------------------------------------------


def _order_by_clause(cypher: str) -> str:
    """Return the final ORDER BY clause text (up to SKIP/LIMIT/end)."""
    tail = cypher.rsplit("ORDER BY", 1)[1]
    tail = re.split(r"\bSKIP\b|\bLIMIT\b", tail, maxsplit=1)[0]
    return " ".join(tail.split())


class TestPagedOrderByUniqueKey:
    _MBG = dict(locus_tags=["PMM0331"], organism_names=["Prochlorococcus MED4"],
                limit=10, offset=10)

    @pytest.mark.parametrize(
        "builder, kwargs, unique_tail",
        [
            ("build_metabolites_by_gene_metabolism", _MBG,
             "locus_tag, metabolite_id, reaction_id"),
            ("build_metabolites_by_gene_transport", _MBG,
             "locus_tag, metabolite_id, tcdb_family_id"),
            ("build_metabolites_by_quantifies_assay",
             dict(assay_ids=["a1"], limit=10, offset=10), "r.id ASC"),
            ("build_metabolites_by_flags_assay",
             dict(assay_ids=["a1"], limit=10, offset=10), "r.id ASC"),
            ("build_assays_by_metabolite",
             dict(metabolite_ids=["kegg.compound:C00074"], limit=10, offset=10),
             "edge_id ASC"),
            ("build_list_experiments", dict(limit=10, offset=10), "e.id"),
            ("build_list_experiments",
             dict(search_text="coculture", limit=10, offset=10), "e.id"),
        ],
    )
    def test_order_by_ends_in_unique_key(self, builder, kwargs, unique_tail):
        import multiomics_explorer.kg.queries_lib as ql
        cypher, _ = getattr(ql, builder)(**kwargs)
        assert _order_by_clause(cypher).endswith(unique_tail), _order_by_clause(cypher)


# ---------------------------------------------------------------------------
# Silent-drop warnings (spec docs/tool-specs/2026-10-13-silent-drop-warnings.md,
# backlog 2c.4): no-formula count builders for the element filters.
# Imports inside each test so pre-impl collection still passes.
# ---------------------------------------------------------------------------

_EMPTY_ELEMENTS_COND = "size(coalesce(m.elements, [])) = 0"


class TestBuildMetabolitesByGeneNoFormulaCount:
    """`build_metabolites_by_gene_no_formula_count`: same signature as
    `build_metabolites_by_gene_summary`; ignores `metabolite_elements`;
    requires empty `m.elements` in BOTH arms; RETURN rows + metabolites."""

    _LOCUS = ["PMM0913", "PMM0331"]
    _ORG = "Prochlorococcus MED4"

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_no_formula_count,
        )
        kwargs.setdefault("locus_tags", self._LOCUS)
        kwargs.setdefault("organism_names", [self._ORG])
        return build_metabolites_by_gene_no_formula_count(**kwargs)

    def test_both_arms_present_by_default(self):
        cypher, _ = self._build(metabolite_elements=["N"])
        assert (
            "(g:Gene)-[:Gene_catalyzes_reaction]->"
            "(r:Reaction)-[:Reaction_has_metabolite]->(m:Metabolite)"
            in cypher
        )
        assert "(g:Gene)-[gt:Gene_has_tcdb_family]->(tf:TcdbFamily)" in cypher
        assert "UNION" in cypher

    def test_empty_elements_condition_in_both_arms(self):
        cypher, _ = self._build(metabolite_elements=["N"])
        assert _norm_ws(cypher).count(_EMPTY_ELEMENTS_COND) >= 2, cypher

    def test_element_filter_condition_absent(self):
        """The element condition is swapped out, not ANDed in."""
        cypher, params = self._build(metabolite_elements=["N", "P"])
        assert "$metabolite_elements" not in cypher
        assert "metabolite_elements" not in params

    def test_element_filter_absent_without_elements_too(self):
        cypher, params = self._build()
        assert "$metabolite_elements" not in cypher
        assert _EMPTY_ELEMENTS_COND in _norm_ws(cypher)

    def test_returns_rows_and_metabolites(self):
        cypher, _ = self._build(metabolite_elements=["N"])
        assert re.search(r"\bAS rows\b", cypher), cypher
        assert re.search(r"count\(DISTINCT m\)\s+AS metabolites\b", cypher), cypher

    def test_locus_and_organism_forwarded(self):
        cypher, params = self._build(metabolite_elements=["N"])
        assert "g.locus_tag IN $locus_tags" in cypher
        assert "split(toLower($organism)" not in cypher
        assert "g.organism_name IN $organism_names" in cypher
        assert params["locus_tags"] == self._LOCUS
        assert params["organism_names"] == [self._ORG]

    def test_shared_filters_forwarded(self):
        cypher, params = self._build(
            metabolite_elements=["N"],
            metabolite_ids=["kegg.compound:C00086"],
            exclude_metabolite_ids=["kegg.compound:C00002"],
            metabolite_pathway_ids=["kegg.pathway:ko00910"],
            gene_categories=["Transport"],
        )
        assert "m.id IN $metabolite_ids" in cypher
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher
        assert "$metabolite_pathway_ids" in cypher
        assert "g.gene_category IN $gene_categories" in cypher
        assert params["metabolite_ids"] == ["kegg.compound:C00086"]
        assert params["exclude_metabolite_ids"] == ["kegg.compound:C00002"]
        assert params["metabolite_pathway_ids"] == ["kegg.pathway:ko00910"]
        assert params["gene_categories"] == ["Transport"]

    def test_metabolism_only_filters_stay_in_metabolism_arm(self):
        cypher, params = self._build(
            metabolite_elements=["N"],
            ec_numbers=["3.5.1.5"], mass_balance="balanced",
        )
        assert params["ec_numbers"] == ["3.5.1.5"]
        assert params["mass_balance"] == "balanced"
        transport_arm = cypher.split("Gene_has_tcdb_family", 1)[1]
        assert "$ec_numbers" not in transport_arm
        assert "$mass_balance" not in transport_arm

    def test_arms_metabolism_only(self):
        cypher, _ = self._build(
            metabolite_elements=["N"], arms=("metabolism",))
        assert "Gene_catalyzes_reaction" in cypher
        assert "Gene_has_tcdb_family]->(tf:TcdbFamily)" not in cypher
        assert "UNION" not in cypher
        assert _EMPTY_ELEMENTS_COND in _norm_ws(cypher)

    def test_arms_transport_only(self):
        cypher, _ = self._build(
            metabolite_elements=["N"], arms=("transport",))
        assert "Gene_catalyzes_reaction" not in cypher
        assert "Gene_has_tcdb_family" in cypher
        assert "UNION" not in cypher
        assert _EMPTY_ELEMENTS_COND in _norm_ws(cypher)

    def test_no_detail_rollups(self):
        """A count query: no by_gene / top_* aggregation payload."""
        cypher, _ = self._build(metabolite_elements=["N"])
        assert "by_gene" not in cypher
        assert "top_metabolites" not in cypher
        assert "LIMIT" not in cypher


class TestBuildListMetabolitesNoFormulaCount:
    """`build_list_metabolites_no_formula_count`: same filters as
    `build_list_metabolites_summary`; reuses `_list_metabolites_where` with
    `elements=None` + the empty-elements condition; RETURN metabolites."""

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_list_metabolites_no_formula_count,
        )
        return build_list_metabolites_no_formula_count(**kwargs)

    def test_matches_metabolites(self):
        cypher, _ = self._build(elements=["N"])
        assert "(m:Metabolite)" in cypher

    def test_empty_elements_condition_present(self):
        cypher, _ = self._build(elements=["N"])
        assert _EMPTY_ELEMENTS_COND in _norm_ws(cypher)

    def test_element_condition_absent(self):
        cypher, params = self._build(elements=["N", "P"])
        assert "$elements" not in cypher
        assert "elements" not in params

    def test_no_other_filters_only_empty_elements_condition(self):
        cypher, params = self._build(elements=["N"])
        assert params == {}
        assert _EMPTY_ELEMENTS_COND in _norm_ws(cypher)

    def test_returns_metabolites(self):
        cypher, _ = self._build(elements=["N"])
        assert re.search(r"\bAS metabolites\b", cypher), cypher

    def test_other_filters_forwarded(self):
        cypher, params = self._build(
            elements=["N"],
            metabolite_ids=["kegg.compound:C00086"],
            exclude_metabolite_ids=["kegg.compound:C00002"],
            kegg_compound_ids=["kegg.compound:C00086"],
            chebi_ids=["chebi:16199"],
            hmdb_ids=["hmdb:HMDB0000294"],
            mnxm_ids=["mnx:MNXM731"],
            mass_min=10.0,
            mass_max=500.0,
            organism_names_lc=["prochlorococcus med4"],
            pathway_ids=["kegg.pathway:ko00910"],
            evidence_sources=["transport"],
        )
        # xref filters take CURIE lists and match any identifier
        # (metabolite-identity-surface spec B).
        for frag in (
            "m.id IN $metabolite_ids",
            "(NOT (m.id IN $exclude_metabolite_ids))",
            "ANY(x IN $kegg_compound_ids WHERE x IN coalesce(m.all_identifiers, []))",
            "ANY(x IN $chebi_ids WHERE x IN coalesce(m.all_identifiers, []))",
            "ANY(x IN $hmdb_ids WHERE x IN coalesce(m.all_identifiers, []))",
            "ANY(x IN $mnxm_ids WHERE x IN coalesce(m.all_identifiers, []))",
            "m.mass >= $mass_min",
            "m.mass <= $mass_max",
            "WHERE toLower(o) IN $organism_names_lc)",
            "ANY(p IN coalesce(m.pathway_ids, []) WHERE p IN $pathway_ids)",
            # organism + evidence together → route-scoped on the organism
            # edge (release-prep spec 4.1), not metabolite-level.
            "WHERE s IN $edge_sources) }",
        ):
            assert frag in cypher, f"missing filter fragment: {frag}"
        assert params["metabolite_ids"] == ["kegg.compound:C00086"]
        assert params["exclude_metabolite_ids"] == ["kegg.compound:C00002"]
        assert params["kegg_compound_ids"] == ["kegg.compound:C00086"]
        assert params["chebi_ids"] == ["chebi:16199"]
        assert params["hmdb_ids"] == ["hmdb:HMDB0000294"]
        assert params["mnxm_ids"] == ["mnx:MNXM731"]
        assert params["mass_min"] == 10.0
        assert params["mass_max"] == 500.0
        assert params["organism_names_lc"] == ["prochlorococcus med4"]
        assert params["pathway_ids"] == ["kegg.pathway:ko00910"]
        assert params["evidence_sources"] == ["transport"]
        assert "$elements" not in cypher

    def test_search_text_uses_fulltext_entry(self):
        """search_text is a filter like any other: the count must honour it
        (same fulltext entry point as the summary builder)."""
        cypher, params = self._build(elements=["N"], search_text="amino")
        assert "metaboliteFullText" in cypher
        assert params["search"] == "amino"
        assert _EMPTY_ELEMENTS_COND in _norm_ws(cypher)

    def test_no_fulltext_without_search_text(self):
        cypher, _ = self._build(elements=["N"])
        assert "metaboliteFullText" not in cypher

    def test_single_row_even_when_empty(self):
        """A bare count(m) aggregation always yields one row; no
        collect / LIMIT payload."""
        cypher, _ = self._build(elements=["N"])
        assert re.search(r"count\((DISTINCT )?m\)", cypher), cypher
        assert "LIMIT" not in cypher


class TestBuildListExperimentsCocultureRole:
    """Backlog 2c.6 — coculture_role filter (Tests_coculture_with.partner_role),
    verbose coculture_partners column, summary by_coculture_role rollup.
    Spec: docs/tool-specs/list_experiments-coculture-role.md."""

    ROLE_AND_NAME = (
        "EXISTS { (e)-[r:Tests_coculture_with]->(o:OrganismTaxon)"
        " WHERE r.partner_role = $coculture_role"
        " AND toLower(o.preferred_name) CONTAINS toLower($partner) }"
    )
    ROLE_ONLY = (
        "EXISTS { (e)-[r:Tests_coculture_with]->(:OrganismTaxon)"
        " WHERE r.partner_role = $coculture_role }"
    )
    PARTNER_ONLY = (
        "ANY(cp IN e.coculture_partner"
        " WHERE toLower(cp) CONTAINS toLower($partner))"
    )

    # --- _list_experiments_where branches ---
    def test_where_role_and_partner_same_partner_exists(self):
        from multiomics_explorer.kg.queries_lib import _list_experiments_where
        where, params = _list_experiments_where(
            coculture_partner="Alteromonas", coculture_role="background",
        )
        assert self.ROLE_AND_NAME in where
        # role + partner must not ALSO emit the list predicate
        assert "ANY(cp IN e.coculture_partner" not in where
        assert params["coculture_role"] == "background"
        assert params["partner"] == "Alteromonas"

    def test_where_role_only_exists_without_name(self):
        from multiomics_explorer.kg.queries_lib import _list_experiments_where
        where, params = _list_experiments_where(coculture_role="treatment")
        assert self.ROLE_ONLY in where
        assert "preferred_name" not in where
        assert "ANY(cp IN e.coculture_partner" not in where
        assert params["coculture_role"] == "treatment"
        assert "partner" not in params

    def test_where_partner_only_uses_cp_list_predicate(self):
        from multiomics_explorer.kg.queries_lib import _list_experiments_where
        where, params = _list_experiments_where(coculture_partner="Alteromonas")
        assert self.PARTNER_ONLY in where
        assert "Tests_coculture_with" not in where
        # p is the Publication variable — must not be shadowed
        assert "ANY(p IN" not in where
        assert params["partner"] == "Alteromonas"
        assert "coculture_role" not in params

    def test_where_no_role_no_param(self):
        from multiomics_explorer.kg.queries_lib import _list_experiments_where
        where, params = _list_experiments_where(organism_names=["MED4"])
        assert "coculture_role" not in params
        assert "$coculture_role" not in where
        assert "Tests_coculture_with" not in where

    def test_where_role_none_explicit_no_param(self):
        from multiomics_explorer.kg.queries_lib import _list_experiments_where
        where, params = _list_experiments_where(
            coculture_partner="Alteromonas", coculture_role=None,
        )
        assert "coculture_role" not in params
        assert self.PARTNER_ONLY in where

    # --- build_list_experiments ---
    def test_detail_role_and_partner(self):
        cypher, params = build_list_experiments(
            coculture_partner="Alteromonas", coculture_role="treatment",
        )
        assert self.ROLE_AND_NAME in cypher
        assert params["coculture_role"] == "treatment"
        assert params["partner"] == "Alteromonas"

    def test_detail_role_only(self):
        cypher, params = build_list_experiments(coculture_role="background")
        assert self.ROLE_ONLY in cypher
        assert params["coculture_role"] == "background"

    def test_detail_role_with_search_text(self):
        cypher, params = build_list_experiments(
            coculture_role="treatment", search_text="coculture",
        )
        assert self.ROLE_ONLY in cypher
        assert params["coculture_role"] == "treatment"

    def test_detail_no_role_no_param(self):
        cypher, params = build_list_experiments(coculture_partner="Alteromonas")
        assert "coculture_role" not in params
        assert "$coculture_role" not in cypher

    def test_verbose_adds_coculture_partners_column(self):
        cypher, _ = build_list_experiments(verbose=True)
        assert (
            "COLLECT { MATCH (e)-[r:Tests_coculture_with]->(o:OrganismTaxon)"
        ) in cypher
        assert "AS coculture_partners" in cypher
        for frag in (
            "name: o.preferred_name",
            "role: r.partner_role",
            "organism_id: o.id",
            "organism_type: o.organism_type",
            "ORDER BY o.preferred_name",
        ):
            assert frag in cypher, frag

    def test_verbose_search_branch_has_coculture_partners(self):
        cypher, _ = build_list_experiments(verbose=True, search_text="phage")
        assert "AS coculture_partners" in cypher

    def test_compact_has_no_coculture_partners_column(self):
        cypher, _ = build_list_experiments(verbose=False)
        assert "coculture_partners" not in cypher
        assert "Tests_coculture_with" not in cypher
        # compact list column unchanged
        assert "e.coculture_partner AS coculture_partner" in cypher

    # --- build_list_experiments_summary ---
    def test_summary_role_and_partner(self):
        cypher, params = build_list_experiments_summary(
            coculture_partner="Alteromonas", coculture_role="background",
        )
        assert self.ROLE_AND_NAME in cypher
        assert params["coculture_role"] == "background"
        assert params["partner"] == "Alteromonas"

    def test_summary_role_only(self):
        cypher, params = build_list_experiments_summary(coculture_role="treatment")
        assert self.ROLE_ONLY in cypher
        assert params["coculture_role"] == "treatment"

    def test_summary_no_role_no_param(self):
        _, params = build_list_experiments_summary()
        assert "coculture_role" not in params

    def test_summary_returns_by_coculture_role(self):
        cypher, _ = build_list_experiments_summary()
        assert (
            "COLLECT { MATCH (e)-[r:Tests_coculture_with]->(:OrganismTaxon)"
        ) in cypher
        assert "RETURN DISTINCT r.partner_role" in cypher
        assert "AS roles" in cypher
        assert "apoc.coll.frequencies(roles) AS by_coculture_role" in cypher

    def test_summary_search_branch_returns_by_coculture_role(self):
        cypher, _ = build_list_experiments_summary(search_text="coculture")
        assert "apoc.coll.frequencies(roles) AS by_coculture_role" in cypher
        assert "score_max" in cypher


# ---------------------------------------------------------------------------
# Metabolite identity surface (spec docs/tool-specs/metabolite-identity-surface.md)
# §B xref filters → all_identifiers, §C/§C2 structure_kind + KEGG classes on
# list_metabolites, §D stereo_assignment on the 3 assay tools.
# ---------------------------------------------------------------------------

_MIS_XREF_KWARGS = {
    "kegg_compound_ids": ["kegg.compound:C00085"],
    "chebi_ids": ["chebi:14654"],
    "hmdb_ids": ["hmdb:HMDB0000122"],
    "mnxm_ids": ["mnx:MNXM732398"],
}
_MIS_STRUCTURE_KIND = "m.structure_kind IN $structure_kind"
_MIS_KFC = (
    "ANY(c IN coalesce(m.kegg_functional_categories, []) "
    "WHERE c IN $kegg_functional_categories)"
)
_MIS_KBC = (
    "ANY(x IN coalesce(m.kegg_brite_classes, []) "
    "WHERE x IN $kegg_brite_classes)"
)


def _mis_final_return(cypher: str) -> str:
    return cypher[cypher.rfind("RETURN"):]


class TestListMetabolitesWhereIdentitySurface:
    """`_list_metabolites_where` — §B xref clause + §C/§C2 filter clauses."""

    def _where(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import _list_metabolites_where
        return _list_metabolites_where(**kwargs)

    @pytest.mark.parametrize("kwarg", sorted(_MIS_XREF_KWARGS))
    def test_xref_filter_emits_all_identifiers_any(self, kwarg):
        where, params = self._where(**{kwarg: _MIS_XREF_KWARGS[kwarg]})
        m = _ALL_IDENTIFIERS_ANY.search(where)
        assert m, f"{kwarg}: missing all_identifiers ANY clause: {where!r}"
        assert params[m.group(1)] == _MIS_XREF_KWARGS[kwarg]

    def test_each_xref_filter_is_its_own_condition_and_joined(self):
        where, params = self._where(**_MIS_XREF_KWARGS)
        matches = _ALL_IDENTIFIERS_ANY.findall(where)
        assert len(matches) == 4, where
        assert len(set(matches)) == 4, "each filter needs its own $param"
        for name in matches:
            assert params[name] in _MIS_XREF_KWARGS.values()
        assert where.count(" AND ") >= 3

    def test_no_legacy_xref_property_clauses(self):
        where, _ = self._where(**_MIS_XREF_KWARGS)
        for legacy in ("m.kegg_compound_id IN", "m.chebi_id IN",
                       "m.hmdb_id IN", "m.mnxm_id IN"):
            assert legacy not in where

    def test_structure_kind_clause(self):
        where, params = self._where(structure_kind=["generic", "polymer"])
        assert _MIS_STRUCTURE_KIND in where
        assert params["structure_kind"] == ["generic", "polymer"]

    def test_kegg_functional_categories_clause(self):
        where, params = self._where(kegg_functional_categories=["Peptides"])
        assert _MIS_KFC in where
        assert params["kegg_functional_categories"] == ["Peptides"]

    def test_kegg_brite_classes_clause(self):
        where, params = self._where(kegg_brite_classes=["Lipids: Fatty acyls"])
        assert _MIS_KBC in where
        assert params["kegg_brite_classes"] == ["Lipids: Fatty acyls"]

    @pytest.mark.parametrize("kwarg", [
        "structure_kind", "kegg_functional_categories", "kegg_brite_classes",
    ])
    def test_new_filters_absent_when_none(self, kwarg):
        where, params = self._where(**{kwarg: None})
        assert kwarg not in params
        assert where == ""

    def test_new_filters_and_joined_with_existing(self):
        where, params = self._where(
            elements=["N"], structure_kind=["defined"],
            kegg_functional_categories=["Peptides"],
            kegg_brite_classes=["Lipids: Fatty acyls"],
        )
        for clause in (_MIS_STRUCTURE_KIND, _MIS_KFC, _MIS_KBC,
                       "ALL(e IN $elements WHERE e IN coalesce(m.elements, []))"):
            assert clause in where
        assert where.count(" AND ") >= 3


class TestBuildListMetabolitesIdentitySurface:
    """Detail builder: new compact columns (both variants) + filter passthrough."""

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import build_list_metabolites
        return build_list_metabolites(**kwargs)

    @pytest.mark.parametrize("search_text", [None, "glucose"])
    @pytest.mark.parametrize("col", [
        "structure_kind", "kegg_functional_categories", "kegg_brite_classes",
    ])
    def test_compact_column_present(self, search_text, col):
        cypher, _ = self._build(search_text=search_text)
        ret = _mis_final_return(cypher)
        assert f"m.{col}" in ret, f"{col} not read from m in RETURN"
        assert f"AS {col}" in ret

    @pytest.mark.parametrize("search_text", [None, "glucose"])
    def test_filters_passthrough(self, search_text):
        cypher, params = self._build(
            search_text=search_text,
            structure_kind=["generic"],
            kegg_functional_categories=["Peptides"],
            kegg_brite_classes=["Lipids: Fatty acyls"],
            kegg_compound_ids=["kegg.compound:C00085"],
        )
        assert _MIS_STRUCTURE_KIND in cypher
        assert _MIS_KFC in cypher
        assert _MIS_KBC in cypher
        assert _ALL_IDENTIFIERS_ANY.search(cypher)
        assert params["structure_kind"] == ["generic"]
        assert params["kegg_functional_categories"] == ["Peptides"]
        assert params["kegg_brite_classes"] == ["Lipids: Fatty acyls"]


class TestBuildListMetabolitesSummaryIdentitySurface:
    """Summary builder: by_structure_kind / by_kegg_functional_category /
    kegg_functional_unclassified / by_kegg_brite_class / kegg_brite_unclassified
    on both the search and non-search variants."""

    _KEYS = (
        "by_structure_kind",
        "by_kegg_functional_category",
        "kegg_functional_unclassified",
        "by_kegg_brite_class",
        "kegg_brite_unclassified",
    )

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_list_metabolites_summary,
        )
        return build_list_metabolites_summary(**kwargs)

    @pytest.mark.parametrize("search_text", [None, "glucose"])
    def test_envelope_keys_in_final_return(self, search_text):
        cypher, _ = self._build(search_text=search_text)
        ret = _mis_final_return(cypher)
        for key in self._KEYS:
            assert key in ret, f"missing {key} (search_text={search_text!r})"

    @pytest.mark.parametrize("search_text", [None, "glucose"])
    def test_reads_the_three_properties(self, search_text):
        cypher, _ = self._build(search_text=search_text)
        for prop in ("m.structure_kind", "m.kegg_functional_categories",
                     "m.kegg_brite_classes"):
            assert prop in cypher

    @pytest.mark.parametrize("search_text", [None, "glucose"])
    def test_frequencies_and_flatten(self, search_text):
        cypher, _ = self._build(search_text=search_text)
        assert "collect(coalesce(m.kegg_functional_categories, []))" in cypher
        assert "collect(coalesce(m.kegg_brite_classes, []))" in cypher
        # 5 pre-existing (evidence, organisms, pathways, paper_count, compartment)
        assert cypher.count("apoc.coll.frequencies(") >= 5 + 3

    @pytest.mark.parametrize("search_text", [None, "glucose"])
    def test_unclassified_counts_use_empty_size(self, search_text):
        cypher, _ = self._build(search_text=search_text)
        assert (
            "size(coalesce(m.kegg_functional_categories, [])) = 0" in cypher
        )
        assert "size(coalesce(m.kegg_brite_classes, [])) = 0" in cypher

    @pytest.mark.parametrize("search_text", [None, "glucose"])
    def test_filters_passthrough(self, search_text):
        cypher, params = self._build(
            search_text=search_text,
            structure_kind=["generic", "polymer"],
            kegg_functional_categories=["Peptides"],
            kegg_brite_classes=["Lipids: Fatty acyls"],
            chebi_ids=["chebi:14654"],
        )
        assert _MIS_STRUCTURE_KIND in cypher
        assert _MIS_KFC in cypher
        assert _MIS_KBC in cypher
        assert _ALL_IDENTIFIERS_ANY.search(cypher)
        assert params["structure_kind"] == ["generic", "polymer"]

    def test_no_formula_count_builder_accepts_new_filters(self):
        from multiomics_explorer.kg.queries_lib import (
            build_list_metabolites_no_formula_count,
        )
        cypher, params = build_list_metabolites_no_formula_count(
            elements=["N"],
            structure_kind=["generic"],
            kegg_functional_categories=["Peptides"],
            kegg_brite_classes=["Lipids: Fatty acyls"],
            hmdb_ids=["hmdb:HMDB0000122"],
        )
        assert _MIS_STRUCTURE_KIND in cypher
        assert _MIS_KFC in cypher
        assert _MIS_KBC in cypher
        assert _ALL_IDENTIFIERS_ANY.search(cypher)


_MIS_STEREO_CLAUSE = "r.stereo_assignment IN $stereo_assignment"


class TestAssayWhereStereoAssignment:
    """§D: `stereo_assignment` filter on the quantifies / flags `_where` builders."""

    @pytest.mark.parametrize("helper", [
        "_metabolites_by_quantifies_assay_where",
        "_metabolites_by_flags_assay_where",
    ])
    def test_clause_and_param(self, helper):
        import multiomics_explorer.kg.queries_lib as ql
        conditions, params = getattr(ql, helper)(stereo_assignment=["as_reported"])
        assert _MIS_STEREO_CLAUSE in conditions
        assert params["stereo_assignment"] == ["as_reported"]

    @pytest.mark.parametrize("helper", [
        "_metabolites_by_quantifies_assay_where",
        "_metabolites_by_flags_assay_where",
    ])
    def test_absent_when_none(self, helper):
        import multiomics_explorer.kg.queries_lib as ql
        conditions, params = getattr(ql, helper)(stereo_assignment=None)
        assert conditions == []
        assert "stereo_assignment" not in params


class TestAssayBuildersStereoAssignment:
    """§D: compact `stereo_assignment` column, filter passthrough and
    `by_stereo_assignment` summary rollup on the quantifies / flags builders."""

    @pytest.mark.parametrize("builder", [
        "build_metabolites_by_quantifies_assay",
        "build_metabolites_by_flags_assay",
    ])
    def test_detail_compact_column(self, builder):
        import multiomics_explorer.kg.queries_lib as ql
        cypher, _ = getattr(ql, builder)(assay_ids=["a1"])
        assert "r.stereo_assignment AS stereo_assignment" in cypher

    @pytest.mark.parametrize("builder", [
        "build_metabolites_by_quantifies_assay",
        "build_metabolites_by_flags_assay",
        "build_metabolites_by_quantifies_assay_summary",
        "build_metabolites_by_flags_assay_summary",
    ])
    def test_filter_passthrough(self, builder):
        import multiomics_explorer.kg.queries_lib as ql
        cypher, params = getattr(ql, builder)(
            assay_ids=["a1"], stereo_assignment=["as_reported"])
        assert _MIS_STEREO_CLAUSE in cypher
        assert params["stereo_assignment"] == ["as_reported"]

    @pytest.mark.parametrize("builder", [
        "build_metabolites_by_quantifies_assay_summary",
        "build_metabolites_by_flags_assay_summary",
    ])
    def test_summary_by_stereo_assignment(self, builder):
        import multiomics_explorer.kg.queries_lib as ql
        cypher, _ = getattr(ql, builder)(assay_ids=["a1"])
        assert "r.stereo_assignment" in cypher
        assert "by_stereo_assignment" in _mis_final_return(cypher)
        assert "apoc.coll.frequencies" in cypher


class TestAssaysByMetaboliteStereoAssignment:
    """§D on the polymorphic UNION builders — `stereo_assignment` is shared
    by both arms (rq / rf), never null-padded."""

    _MID = ["kegg.compound:C00041"]

    def test_detail_both_arms_project_column(self):
        from multiomics_explorer.kg.queries_lib import build_assays_by_metabolite
        cypher, _ = build_assays_by_metabolite(metabolite_ids=self._MID)
        assert "rq.stereo_assignment AS stereo_assignment" in cypher
        assert "rf.stereo_assignment AS stereo_assignment" in cypher
        assert "null AS stereo_assignment" not in cypher
        assert "stereo_assignment" in _mis_final_return(cypher)

    @pytest.mark.parametrize("builder", [
        "build_assays_by_metabolite", "build_assays_by_metabolite_summary",
    ])
    def test_filter_on_both_arms(self, builder):
        import multiomics_explorer.kg.queries_lib as ql
        cypher, params = getattr(ql, builder)(
            metabolite_ids=self._MID, stereo_assignment=["as_reported"])
        assert "rq.stereo_assignment IN $stereo_assignment" in cypher
        assert "rf.stereo_assignment IN $stereo_assignment" in cypher
        assert params["stereo_assignment"] == ["as_reported"]

    @pytest.mark.parametrize("builder", [
        "build_assays_by_metabolite", "build_assays_by_metabolite_summary",
    ])
    def test_no_filter_when_none(self, builder):
        import multiomics_explorer.kg.queries_lib as ql
        cypher, params = getattr(ql, builder)(metabolite_ids=self._MID)
        assert "IN $stereo_assignment" not in cypher
        assert "stereo_assignment" not in params

    def test_summary_rolls_up_both_arms(self):
        from multiomics_explorer.kg.queries_lib import (
            build_assays_by_metabolite_summary,
        )
        cypher, _ = build_assays_by_metabolite_summary(metabolite_ids=self._MID)
        assert "rq.stereo_assignment" in cypher
        assert "rf.stereo_assignment" in cypher
        assert "by_stereo_assignment" in _mis_final_return(cypher)


# ===========================================================================
# Metabolite stereo-form hint (backlog 2c.8 part 3) —
# docs/tool-specs/metabolite-stereo-hint.md
#
# New-symbol imports happen inside each test so pre-impl collection passes.
# ===========================================================================


def _msh_stereo_column_block(cypher: str) -> str:
    """The `COLLECT { ... } AS stereo_relatives` block (or '' if absent)."""
    end = cypher.find("AS stereo_relatives")
    if end == -1:
        return ""
    start = cypher.rfind("COLLECT", 0, end)
    return cypher[start:end] if start != -1 else ""


class TestBuildListMetabolitesStereoRelatives:
    """`build_list_metabolites`: per-row `stereo_relatives` COLLECT column in
    BOTH branches (plain MATCH + fulltext search), KG-wide, all relations
    (stereo form + enantiomer), from `_METABOLITE_STEREO_RELATIVES_COLUMN`.
    Not in the summary builder."""

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import build_list_metabolites
        return build_list_metabolites(**kwargs)

    @pytest.mark.parametrize("search_text", [None, "cysteine"])
    @pytest.mark.parametrize("verbose", [False, True])
    def test_column_present_in_both_branches(self, search_text, verbose):
        cypher, params = self._build(search_text=search_text, verbose=verbose)
        assert "AS stereo_relatives" in cypher, (
            f"stereo_relatives missing (search_text={search_text!r}, "
            f"verbose={verbose})")
        # A pure 1-hop read: no new query params.
        assert not any("stereo" in k for k in params)

    @pytest.mark.parametrize("search_text", [None, "cysteine"])
    def test_traverses_both_stereo_edges(self, search_text):
        cypher, _ = self._build(search_text=search_text)
        block = _msh_stereo_column_block(cypher)
        assert block, "no COLLECT {...} AS stereo_relatives block"
        assert "Metabolite_is_stereo_form_of" in block
        assert "Metabolite_is_enantiomer_of" in block

    @pytest.mark.parametrize("search_text", [None, "cysteine"])
    def test_relation_labels(self, search_text):
        cypher, _ = self._build(search_text=search_text)
        block = _msh_stereo_column_block(cypher)
        for label in ("'enantiomer'", "'unspecified_form'", "'specific_form'"):
            assert label in block, f"{label} missing from stereo COLLECT"
        assert "startNode(r) = m" in block

    @pytest.mark.parametrize("search_text", [None, "cysteine"])
    def test_entry_keys(self, search_text):
        cypher, _ = self._build(search_text=search_text)
        block = _msh_stereo_column_block(cypher)
        for key in ("metabolite_id:", "name:", "relation:",
                    "catalyst_gene_count:", "transporter_gene_count:"):
            assert key in block, f"{key} missing from stereo entry map"
        assert "coalesce(o.catalyst_gene_count, 0)" in block
        assert "coalesce(o.transporter_gene_count, 0)" in block

    @pytest.mark.parametrize("search_text", [None, "cysteine"])
    def test_entries_ordered_by_relation_then_id(self, search_text):
        cypher, _ = self._build(search_text=search_text)
        block = _msh_stereo_column_block(cypher)
        assert "ORDER BY relation, o.id" in block

    def test_module_constant_used_by_both_branches_not_summary(self):
        from multiomics_explorer.kg import queries_lib as ql
        col = ql._METABOLITE_STEREO_RELATIVES_COLUMN
        assert "AS stereo_relatives" in col
        for st in (None, "cysteine"):
            cypher, _ = self._build(search_text=st)
            assert col.strip() in cypher
            sum_cypher, _ = ql.build_list_metabolites_summary(search_text=st)
            assert "stereo_relatives" not in sum_cypher

    def test_docstring_mentions_bounded_collect(self):
        from multiomics_explorer.kg.queries_lib import build_list_metabolites
        doc = build_list_metabolites.__doc__ or ""
        assert "stereo_relatives" in doc
        assert "COLLECT" in doc


class TestBuildMetaboliteStereoRelatives:
    """`build_metabolite_stereo_relatives(*, metabolite_ids, exclude_ids=None)`
    — 1-hop over Metabolite_is_stereo_form_of only (both directions)."""

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolite_stereo_relatives,
        )
        return build_metabolite_stereo_relatives(**kwargs)

    def test_returns_cypher_and_params(self):
        out = self._build(metabolite_ids=["kegg.compound:C00736"])
        assert isinstance(out, tuple) and len(out) == 2
        cypher, params = out
        assert isinstance(cypher, str)
        assert isinstance(params, dict)

    def test_keyword_only(self):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolite_stereo_relatives,
        )
        with pytest.raises(TypeError):
            build_metabolite_stereo_relatives(["kegg.compound:C00736"])

    def test_params_default_exclude_is_empty_list(self):
        """`NOT o.id IN $exclude_ids` needs a list — None would null-filter
        every row."""
        _, params = self._build(metabolite_ids=["kegg.compound:C00736"])
        assert params == {
            "metabolite_ids": ["kegg.compound:C00736"],
            "exclude_ids": [],
        }

    def test_params_exclude_ids_passthrough(self):
        _, params = self._build(
            metabolite_ids=["kegg.compound:C00736"],
            exclude_ids=["kegg.compound:C00097", "kegg.compound:C00736"],
        )
        assert params["metabolite_ids"] == ["kegg.compound:C00736"]
        assert params["exclude_ids"] == [
            "kegg.compound:C00097", "kegg.compound:C00736"]

    def test_unwinds_metabolite_ids(self):
        cypher, _ = self._build(metabolite_ids=["x"])
        assert "UNWIND $metabolite_ids AS mid" in cypher
        assert "(m:Metabolite {id: mid})" in cypher

    def test_traverses_only_stereo_form_edge_undirected(self):
        cypher, _ = self._build(metabolite_ids=["x"])
        assert "-[r:Metabolite_is_stereo_form_of]-(o:Metabolite)" in cypher
        assert "Metabolite_is_enantiomer_of" not in cypher
        assert "'enantiomer'" not in cypher

    def test_exclude_clause(self):
        cypher, _ = self._build(metabolite_ids=["x"], exclude_ids=["y"])
        assert "NOT o.id IN $exclude_ids" in cypher

    def test_relation_from_edge_direction(self):
        cypher, _ = self._build(metabolite_ids=["x"])
        assert "startNode(r) = m" in cypher
        assert "'unspecified_form'" in cypher
        assert "'specific_form'" in cypher

    def test_return_keys(self):
        cypher, _ = self._build(metabolite_ids=["x"])
        ret = cypher[cypher.rfind("RETURN"):]
        assert "m.id AS metabolite_id" in ret
        assert "o.id AS relative_id" in ret
        assert "o.name AS relative_name" in ret
        assert "AS relation" in ret

    def test_order_by(self):
        cypher, _ = self._build(metabolite_ids=["x"])
        assert "ORDER BY metabolite_id, relation, relative_id" in cypher


class TestBuildMetabolitesByGeneSummaryStereoLinked:
    """`build_metabolites_by_gene_summary` RETURNs
    `stereo_linked_metabolite_ids` — slice metabolites with a stereo edge
    (Metabolite_is_stereo_form_of only; no new params)."""

    def _build(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_summary,
        )
        kwargs.setdefault("locus_tags", ["PMM0963"])
        kwargs.setdefault("organism_names", ["Prochlorococcus MED4"])
        return build_metabolites_by_gene_summary(**kwargs)

    @pytest.mark.parametrize("arms", [
        ("metabolism", "transport"), ("metabolism",), ("transport",),
    ])
    def test_column_in_final_return(self, arms):
        cypher, params = self._build(arms=arms)
        ret = cypher[cypher.rfind("RETURN"):]
        assert "stereo_linked_metabolite_ids" in ret
        assert set(params) == {"locus_tags", "organism_names"}

    def test_exists_stereo_form_edge(self):
        cypher, _ = self._build()
        assert "AS stereo_linked_metabolite_ids" in cypher
        assert "Metabolite_is_stereo_form_of" in cypher
        assert "Metabolite_is_enantiomer_of" not in cypher


# ---------------------------------------------------------------------------
# Control-timing surface (docs/tool-specs/control-timing-surface.md)
# ---------------------------------------------------------------------------
class TestBuildListExperimentsControlTiming:
    """list_experiments: compact control_timing + sparse design_notes
    columns, control_timing filter, by_control_timing summary key."""

    def test_returns_control_timing_column(self):
        cypher, _ = build_list_experiments()
        assert "e.control_timing AS control_timing" in cypher

    def test_returns_design_notes_column_compact(self):
        cypher, _ = build_list_experiments(verbose=False)
        assert "e.design_notes AS design_notes" in cypher

    def test_search_branch_also_returns_columns(self):
        cypher, _ = build_list_experiments(search_text="viability")
        assert "e.control_timing AS control_timing" in cypher
        assert "e.design_notes AS design_notes" in cypher

    def test_control_timing_filter(self):
        cypher, params = build_list_experiments(
            control_timing=["baseline", "mixed"],
        )
        assert "e.control_timing IN $control_timings" in cypher
        assert params["control_timings"] == ["baseline", "mixed"]

    def test_control_timing_none_no_filter(self):
        cypher, params = build_list_experiments(control_timing=None)
        assert "$control_timings" not in cypher
        assert "control_timings" not in params

    def test_control_timing_combined_with_organism(self):
        cypher, params = build_list_experiments(
            organism_names=["MED4"], control_timing=["matched"],
        )
        assert "e.control_timing IN $control_timings" in cypher
        assert "IN $organism_names" in cypher
        assert " AND " in cypher
        assert params["control_timings"] == ["matched"]

    def test_summary_control_timing_filter(self):
        cypher, params = build_list_experiments_summary(
            control_timing=["baseline"],
        )
        assert "e.control_timing IN $control_timings" in cypher
        assert params["control_timings"] == ["baseline"]

    def test_summary_control_timing_none_no_filter(self):
        cypher, params = build_list_experiments_summary(control_timing=None)
        assert "$control_timings" not in cypher
        assert "control_timings" not in params

    def test_summary_returns_by_control_timing(self):
        cypher, _ = build_list_experiments_summary()
        assert "e.control_timing" in cypher
        assert "AS by_control_timing" in cypher
        assert "apoc.coll.frequencies" in cypher

    def test_summary_by_control_timing_with_search_text(self):
        cypher, _ = build_list_experiments_summary(search_text="viability")
        assert "AS by_control_timing" in cypher


class TestBuildDifferentialExpressionByGeneControlTiming:
    """differential_expression_by_gene: control_timing on every detail row
    (compact) + control_timing / design_notes in the per-experiment map."""

    def test_detail_compact_returns_control_timing(self):
        cypher, _ = build_differential_expression_by_gene(organism_names=["MED4"])
        assert "e.control_timing AS control_timing" in cypher

    def test_detail_verbose_returns_control_timing_once(self):
        cypher, _ = build_differential_expression_by_gene(
            organism_names=["MED4"], verbose=True,
        )
        assert cypher.count("e.control_timing AS control_timing") == 1

    def test_detail_does_not_return_design_notes(self):
        """design_notes lives on the experiments[] envelope, not per row."""
        cypher, _ = build_differential_expression_by_gene(
            organism_names=["MED4"], verbose=True,
        )
        assert "design_notes" not in cypher

    def test_summary_by_experiment_map_has_control_timing(self):
        cypher, _ = build_differential_expression_by_gene_summary_by_experiment(
            organism_names=["MED4"],
        )
        assert "control_timing: e.control_timing" in cypher

    def test_summary_by_experiment_map_has_design_notes(self):
        cypher, _ = build_differential_expression_by_gene_summary_by_experiment(
            organism_names=["MED4"],
        )
        assert "design_notes: e.design_notes" in cypher


class TestBuildDifferentialExpressionByOrthologResultsControlTiming:
    """differential_expression_by_ortholog: compact control_timing per row;
    no design_notes (drill via list_experiments)."""

    def test_compact_returns_control_timing(self):
        cypher, _ = build_differential_expression_by_ortholog_results(
            group_ids=["cyanorak:CK_00000364"],
        )
        assert "e.control_timing AS control_timing" in cypher

    def test_verbose_returns_control_timing_once(self):
        cypher, _ = build_differential_expression_by_ortholog_results(
            group_ids=["cyanorak:CK_00000364"], verbose=True,
        )
        assert cypher.count("e.control_timing AS control_timing") == 1

    def test_no_design_notes(self):
        cypher, _ = build_differential_expression_by_ortholog_results(
            group_ids=["cyanorak:CK_00000364"], verbose=True,
        )
        assert "design_notes" not in cypher


# ---------------------------------------------------------------------------
# GO transport surface (RED) — docs/tool-specs/go-transport-surface.md
# ---------------------------------------------------------------------------

_GO_TARGET_EDGES = (
    "Molecular_function_transports_metabolite|"
    "Biological_process_transports_metabolite|"
    "Molecular_function_transports_chemical_role|"
    "Biological_process_transports_chemical_role"
)
_GO_ISA_WALK = (
    "Molecular_function_is_a_molecular_function|"
    "Biological_process_is_a_biological_process*1.."
)


class TestBuildGoTransportArm:
    """GO arm detail builders for genes_by_metabolite / metabolites_by_gene."""

    def _gbm(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_metabolite_go_transport,
        )
        kwargs.setdefault("metabolite_ids", ["kegg.compound:C00086"])
        kwargs.setdefault("organism_names", ["Prochlorococcus MED4"])
        return build_genes_by_metabolite_go_transport(**kwargs)

    def _mbg(self, **kwargs):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_go_transport,
        )
        kwargs.setdefault("locus_tags", ["PMM0970"])
        kwargs.setdefault("organism_names", ["Prochlorococcus MED4"])
        return build_metabolites_by_gene_go_transport(**kwargs)

    def test_gbm_go_transport_builder_walks_both_edge_types(self):
        cypher, _ = self._gbm()
        assert _GO_TARGET_EDGES in cypher
        assert (
            "Gene_enables_molecular_function|"
            "Gene_involved_in_biological_process" in cypher
        )
        assert "'go_transport' AS evidence_source" in cypher
        assert "(m:Metabolite|ChemicalRole)" in cypher

    def test_gbm_go_transport_namespace_from_edge_type(self):
        cypher, _ = self._gbm()
        assert "type(t)" in cypher
        assert "labels(go)[0]" not in cypher
        assert "AS go_namespace" in cypher

    def test_gbm_go_transport_include_ancestors_adds_isa_walk(self):
        on, _ = self._gbm(include_ancestors=True)
        off, _ = self._gbm(include_ancestors=False)
        assert _GO_ISA_WALK in on
        assert "UNION ALL" in on
        assert "is_a" not in off
        assert "UNION ALL" not in off

    def test_gbm_go_transport_row_keys(self):
        cypher, _ = self._gbm()
        for key in (
            "go_term_id", "go_term_name", "go_namespace", "go_evidence",
            "go_sources", "go_term_depth", "go_axiom_term_id",
            "go_axiom_term_name", "target_kind",
        ):
            assert f"AS {key}" in cypher or key in cypher
        assert "AS target_kind" in cypher
        assert "go_chebi_ids" not in cypher

    def test_gbm_go_transport_verbose_adds_go_chebi_ids(self):
        cypher, _ = self._gbm(verbose=True)
        assert "t.go_chebi_ids AS go_chebi_ids" in cypher

    def test_gbm_go_transport_order_by(self):
        cypher, _ = self._gbm()
        assert re.search(
            r"ORDER BY go_term_depth, metabolite_id, CASE go_namespace", cypher
        )
        assert "go_term_id, locus_tag" in cypher

    def test_gbm_go_transport_filters_params(self):
        cypher, params = self._gbm(
            exclude_metabolite_ids=["kegg.compound:C00002"],
            metabolite_pathway_ids=["kegg.pathway:ko02010"],
            gene_categories=["Transport"],
            limit=5, offset=2,
        )
        assert "(NOT (m.id IN $exclude_metabolite_ids))" in cypher
        assert "m.pathway_ids" in cypher
        assert "g.gene_category IN $gene_categories" in cypher
        assert "SKIP $offset" in cypher
        assert "LIMIT $limit" in cypher
        assert params["gene_categories"] == ["Transport"]
        assert params["limit"] == 5

    def test_gbm_go_transport_filters_apply_to_inherited_branch(self):
        cypher, _ = self._gbm(
            include_ancestors=True,
            exclude_metabolite_ids=["kegg.compound:C00002"],
        )
        assert cypher.count("(NOT (m.id IN $exclude_metabolite_ids))") >= 2

    def test_gbm_go_transport_rejects_arm_scoped_filters(self):
        with pytest.raises(TypeError):
            self._gbm(ec_numbers=["1.1.1.1"])
        with pytest.raises(TypeError):
            self._gbm(substrate_depth=["most_specific"])

    def test_mbg_go_transport_builder_walks_both_edge_types(self):
        cypher, _ = self._mbg()
        assert _GO_TARGET_EDGES in cypher
        assert "'go_transport' AS evidence_source" in cypher
        assert "type(t)" in cypher
        assert "labels(go)[0]" not in cypher

    def test_mbg_go_transport_include_ancestors_adds_isa_walk(self):
        on, _ = self._mbg(include_ancestors=True)
        off, _ = self._mbg()
        assert _GO_ISA_WALK in on
        assert "is_a" not in off

    def test_mbg_go_transport_takes_metabolite_ids_and_gene_categories(self):
        cypher, params = self._mbg(
            metabolite_ids=["kegg.compound:C00086"],
            gene_categories=["Transport"],
            metabolite_elements=["N"],
        )
        assert "m.id IN $metabolite_ids" in cypher
        assert "g.gene_category IN $gene_categories" in cypher
        assert (
            "ALL(elem IN $metabolite_elements WHERE elem IN "
            "coalesce(m.elements, []))" in cypher
        )
        assert params["metabolite_ids"] == ["kegg.compound:C00086"]

    def test_mbg_go_transport_order_by_input_order(self):
        cypher, _ = self._mbg()
        assert (
            "ORDER BY go_term_depth, "
            "apoc.coll.indexOf($locus_tags, locus_tag), locus_tag" in cypher
        )


class TestBuildTransportArmRoleEdge:
    """TCDB transport arms also walk Tcdb_family_transports_chemical_role."""

    def test_gbm_transport_arm_walks_tcdb_role_edge(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_metabolite_transport,
        )
        cypher, _ = build_genes_by_metabolite_transport(
            metabolite_ids=["chebi.role:26672"], organism_names=["Prochlorococcus MED4"]
        )
        assert "Tcdb_family_transports_chemical_role" in cypher
        assert "(m:Metabolite|ChemicalRole)" in cypher
        assert "AS target_kind" in cypher
        assert "null AS go_term_id" in cypher

    def test_mbg_transport_arm_walks_tcdb_role_edge(self):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_transport,
        )
        cypher, _ = build_metabolites_by_gene_transport(
            locus_tags=["PMM0097"], organism_names=["Prochlorococcus MED4"]
        )
        assert "Tcdb_family_transports_chemical_role" in cypher
        assert "(m:Metabolite|ChemicalRole)" in cypher
        assert "AS target_kind" in cypher

    def test_metabolism_arms_carry_null_go_columns(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_metabolite_metabolism,
            build_metabolites_by_gene_metabolism,
        )
        c1, _ = build_genes_by_metabolite_metabolism(
            metabolite_ids=["kegg.compound:C00086"],
            organism_names=["Prochlorococcus MED4"],
        )
        c2, _ = build_metabolites_by_gene_metabolism(
            locus_tags=["PMM0970"], organism_names=["Prochlorococcus MED4"]
        )
        for c in (c1, c2):
            assert "null AS go_term_id" in c
            assert "null AS go_term_depth" in c
            assert "'metabolite' AS target_kind" in c


class TestBuildGoTransportSummaries:
    def test_gbm_summary_go_arm_and_depth_rollup(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_metabolite_summary,
        )
        cypher, _ = build_genes_by_metabolite_summary(
            metabolite_ids=["kegg.compound:C00086"],
            organism_names=["Prochlorococcus MED4"],
            arms=("metabolism", "transport", "go_transport"),
            include_ancestors=True,
        )
        assert _GO_TARGET_EDGES in cypher
        assert "'go_transport' AS es" in cypher
        assert "rows_by_go_term_depth" in cypher
        assert "go_transport_rows" in cypher
        assert _GO_ISA_WALK in cypher
        assert "Tcdb_family_transports_chemical_role" in cypher

    def test_gbm_summary_without_go_arm_has_no_go_edges(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_metabolite_summary,
        )
        cypher, _ = build_genes_by_metabolite_summary(
            metabolite_ids=["kegg.compound:C00086"],
            organism_names=["Prochlorococcus MED4"],
        )
        assert "Molecular_function_transports_metabolite" not in cypher
        assert "rows_by_go_term_depth" in cypher

    def test_mbg_summary_go_arm_and_depth_rollup(self):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_summary,
        )
        cypher, _ = build_metabolites_by_gene_summary(
            locus_tags=["PMM0970"],
            organism_names=["Prochlorococcus MED4"],
            arms=("metabolism", "transport", "go_transport"),
            include_ancestors=True,
        )
        assert _GO_TARGET_EDGES in cypher
        assert "rows_by_go_term_depth" in cypher
        assert "go_transport_rows" in cypher
        assert _GO_ISA_WALK in cypher

    def test_mbg_no_formula_count_accepts_go_arm(self):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_no_formula_count,
        )
        cypher, _ = build_metabolites_by_gene_no_formula_count(
            locus_tags=["PMM0970"],
            organism_names=["Prochlorococcus MED4"],
            arms=("metabolism", "transport", "go_transport"),
            include_ancestors=True,
        )
        assert _GO_TARGET_EDGES in cypher
        assert _GO_ISA_WALK in cypher


class TestBuildGeneOverviewGoTransport:
    def test_gene_overview_evidence_sources_includes_go_transport(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM0970"])
        assert "'go_transport'" in cypher
        assert _GO_TARGET_EDGES in cypher
        assert (
            "Gene_enables_molecular_function|"
            "Gene_involved_in_biological_process" in cypher
        )

    def test_gene_overview_has_chemistry_includes_go_route(self):
        cypher, _ = build_gene_overview_summary(locus_tags=["PMM0970"])
        assert "has_chemistry" in cypher
        assert _GO_TARGET_EDGES in cypher


class TestBuildListMetabolitesGoTransport:
    def test_list_metabolites_organism_filter_unions_go_reach(self):
        from multiomics_explorer.kg.queries_lib import build_list_metabolites
        cypher, params = build_list_metabolites(
            organism_names_lc=["prochlorococcus med4"]
        )
        assert "m.organism_names" in cypher
        assert "m.go_transport_organism_names" in cypher
        assert "organism_names_lc" in cypher

    def test_list_metabolites_detail_returns_go_organism_fields(self):
        from multiomics_explorer.kg.queries_lib import build_list_metabolites
        cypher, _ = build_list_metabolites()
        assert "m.go_transport_organism_names AS go_transport_organism_names" in cypher
        assert "m.go_transport_organism_count AS go_transport_organism_count" in cypher

    def test_list_metabolites_summary_top_organisms_union(self):
        from multiomics_explorer.kg.queries_lib import (
            build_list_metabolites_summary,
        )
        cypher, _ = build_list_metabolites_summary()
        assert "m.go_transport_organism_names" in cypher
        assert "apoc.coll.toSet" in cypher


# ---------------------------------------------------------------------------
# GO transport follow-ups (RED) — docs/tool-specs/go-transport-followups.md
# 2c.14 gene_overview GO count · 2c.16 list_organisms GO count ·
# 2c.15 GO-arm filters (go_namespace / go_evidence) · 2c.17 route agreement
# ---------------------------------------------------------------------------

_GO_MET_ONLY_TARGET_EDGES = (
    "Molecular_function_transports_metabolite|"
    "Biological_process_transports_metabolite"
)
_GO_NS_COND = "type(r) IN $go_gene_edge_types"
_GO_EV_COND = "r.evidence IN $go_evidence"


def _count_segment(cypher: str, alias: str) -> str:
    """Text of the COUNT { ... } expression that ends in `AS <alias>`."""
    idx = cypher.index(f"AS {alias}")
    start = cypher.rfind("COUNT", 0, idx)
    assert start != -1, f"no COUNT {{...}} before AS {alias}"
    return cypher[start:idx]


class TestBuildGeneOverviewGoTransportMetaboliteCount:
    """2c.14 — per-gene GO metabolite count (direct, Metabolite targets)."""

    def test_returns_go_transport_metabolite_count(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM0974"])
        assert "AS go_transport_metabolite_count" in cypher

    def test_count_walks_gene_go_edges_and_metabolite_only_targets(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM0974"])
        seg = _count_segment(cypher, "go_transport_metabolite_count")
        assert (
            "Gene_enables_molecular_function|"
            "Gene_involved_in_biological_process" in seg
        )
        assert _GO_MET_ONLY_TARGET_EDGES in seg
        assert "(m:Metabolite)" in seg

    def test_count_excludes_roles_and_isa_ancestors(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM0974"])
        seg = _count_segment(cypher, "go_transport_metabolite_count")
        assert "chemical_role" not in seg
        assert "ChemicalRole" not in seg
        assert "is_a" not in seg

    def test_count_is_distinct_metabolites(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM0974"])
        seg = _count_segment(cypher, "go_transport_metabolite_count")
        assert "DISTINCT m" in seg

    def test_column_placed_after_transported_metabolite_count(self):
        cypher, _ = build_gene_overview(locus_tags=["PMM0974"])
        assert (
            cypher.rfind("go_transport_metabolite_count")
            > cypher.index("AS transported_metabolite_count")
        )


class TestBuildListOrganismsGoTransportMetaboliteCount:
    """2c.16 — per-organism GO metabolite count via
    Metabolite.go_transport_organism_names (detail + capability builders)."""

    @pytest.mark.parametrize("verbose", [False, True])
    def test_detail_builder_returns_count(self, verbose):
        cypher, _ = build_list_organisms(verbose=verbose)
        assert "AS go_transport_metabolite_count" in cypher
        seg = _count_segment(cypher, "go_transport_metabolite_count")
        assert ":Metabolite" in seg
        assert "o.preferred_name" in seg
        assert "m.go_transport_organism_names" in seg

    def test_detail_column_after_transported_metabolite_count(self):
        cypher, _ = build_list_organisms()
        assert (
            cypher.index("AS go_transport_metabolite_count")
            > cypher.index("AS transported_metabolite_count")
        )

    def test_capability_builder_returns_count(self):
        from multiomics_explorer.kg.queries_lib import (
            build_list_organisms_capability,
        )
        cypher, _ = build_list_organisms_capability()
        assert "AS go_transport_metabolite_count" in cypher
        seg = _count_segment(cypher, "go_transport_metabolite_count")
        assert "m.go_transport_organism_names" in seg
        assert "o.preferred_name" in seg

    def test_capability_builder_with_filters_keeps_count(self):
        from multiomics_explorer.kg.queries_lib import (
            build_list_organisms_capability,
        )
        cypher, _ = build_list_organisms_capability(
            organism_names_lc=["prochlorococcus med4"],
        )
        assert "AS go_transport_metabolite_count" in cypher


class TestGoTransportWhereGoFilters:
    """2c.15 — GO where helpers take go_namespace / go_evidence; conditions
    bind `r` (gene→GO edge); namespace mapped to edge types builder-side."""

    def _gbm_where(self, **kw):
        from multiomics_explorer.kg.queries_lib import (
            _genes_by_metabolite_go_transport_where,
        )
        kw.setdefault("metabolite_ids", ["kegg.compound:C00086"])
        kw.setdefault("organism_names", ["Prochlorococcus MED4"])
        return _genes_by_metabolite_go_transport_where(**kw)

    def _mbg_where(self, **kw):
        from multiomics_explorer.kg.queries_lib import (
            _metabolites_by_gene_go_transport_where,
        )
        kw.setdefault("locus_tags", ["PMM0970"])
        kw.setdefault("organism_names", ["Prochlorococcus MED4"])
        return _metabolites_by_gene_go_transport_where(**kw)

    @pytest.mark.parametrize("helper", ["_gbm_where", "_mbg_where"])
    def test_namespace_mf_maps_to_enables_edge(self, helper):
        conds, params = getattr(self, helper)(
            go_namespace=["molecular_function"])
        assert _GO_NS_COND in conds
        assert params["go_gene_edge_types"] == [
            "Gene_enables_molecular_function"]
        assert "go_namespace" not in params

    @pytest.mark.parametrize("helper", ["_gbm_where", "_mbg_where"])
    def test_namespace_bp_maps_to_involved_in_edge(self, helper):
        conds, params = getattr(self, helper)(
            go_namespace=["biological_process"])
        assert _GO_NS_COND in conds
        assert params["go_gene_edge_types"] == [
            "Gene_involved_in_biological_process"]

    @pytest.mark.parametrize("helper", ["_gbm_where", "_mbg_where"])
    def test_namespace_both_maps_to_both_edges(self, helper):
        _, params = getattr(self, helper)(
            go_namespace=["biological_process", "molecular_function"])
        assert set(params["go_gene_edge_types"]) == {
            "Gene_enables_molecular_function",
            "Gene_involved_in_biological_process",
        }

    @pytest.mark.parametrize("helper", ["_gbm_where", "_mbg_where"])
    def test_evidence_condition_and_param(self, helper):
        conds, params = getattr(self, helper)(go_evidence=["curated"])
        assert _GO_EV_COND in conds
        assert params["go_evidence"] == ["curated"]

    @pytest.mark.parametrize("helper", ["_gbm_where", "_mbg_where"])
    def test_filters_absent_when_not_set(self, helper):
        conds, params = getattr(self, helper)(
            go_namespace=None, go_evidence=None)
        assert _GO_NS_COND not in conds
        assert _GO_EV_COND not in conds
        assert "go_gene_edge_types" not in params
        assert "go_evidence" not in params


def _not_exists_blocks(cypher: str) -> list[str]:
    return re.findall(r"NOT EXISTS \{[^}]*\}", cypher)


class TestBuildGoTransportDetailGoFilters:
    """2c.15 — GO detail builders apply the filters in both branches; the
    inherited-branch dedup NOT EXISTS stays unfiltered."""

    def _gbm(self, **kw):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_metabolite_go_transport,
        )
        kw.setdefault("metabolite_ids", ["kegg.compound:C00086"])
        kw.setdefault("organism_names", ["Prochlorococcus MED4"])
        return build_genes_by_metabolite_go_transport(**kw)

    def _mbg(self, **kw):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_go_transport,
        )
        kw.setdefault("locus_tags", ["PMM0970"])
        kw.setdefault("organism_names", ["Prochlorococcus MED4"])
        return build_metabolites_by_gene_go_transport(**kw)

    @pytest.mark.parametrize("builder", ["_gbm", "_mbg"])
    def test_direct_only_has_filters_once(self, builder):
        cypher, params = getattr(self, builder)(
            go_namespace=["molecular_function"], go_evidence=["curated"])
        assert cypher.count(_GO_NS_COND) == 1
        assert cypher.count(_GO_EV_COND) == 1
        assert params["go_gene_edge_types"] == [
            "Gene_enables_molecular_function"]
        assert params["go_evidence"] == ["curated"]

    @pytest.mark.parametrize("builder", ["_gbm", "_mbg"])
    def test_include_ancestors_filters_in_both_branches(self, builder):
        cypher, _ = getattr(self, builder)(
            include_ancestors=True,
            go_namespace=["biological_process"], go_evidence=["curated"])
        assert "UNION ALL" in cypher
        direct, inherited = cypher.split("UNION ALL", 1)
        assert _GO_NS_COND in direct and _GO_NS_COND in inherited
        assert _GO_EV_COND in direct and _GO_EV_COND in inherited

    @pytest.mark.parametrize("builder", ["_gbm", "_mbg"])
    def test_ancestor_dedup_not_exists_stays_unfiltered(self, builder):
        cypher, _ = getattr(self, builder)(
            include_ancestors=True,
            go_namespace=["molecular_function"], go_evidence=["curated"])
        blocks = _not_exists_blocks(cypher)
        assert blocks
        for b in blocks:
            assert "go_gene_edge_types" not in b
            assert "go_evidence" not in b

    @pytest.mark.parametrize("builder", ["_gbm", "_mbg"])
    def test_absent_when_not_set(self, builder):
        cypher, params = getattr(self, builder)(include_ancestors=True)
        assert "go_gene_edge_types" not in cypher
        assert "$go_evidence" not in cypher
        assert "go_gene_edge_types" not in params
        assert "go_evidence" not in params


class TestBuildGoTransportSummaryGoFilters:
    """2c.15 — both summaries + mbg no-formula count thread the GO filters
    into the GO arm (both branches with include_ancestors)."""

    _ARMS = ("metabolism", "transport", "go_transport")

    def _gbm_summary(self, **kw):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_metabolite_summary,
        )
        kw.setdefault("metabolite_ids", ["kegg.compound:C00086"])
        kw.setdefault("organism_names", ["Prochlorococcus MED4"])
        return build_genes_by_metabolite_summary(**kw)

    def _mbg_summary(self, **kw):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_summary,
        )
        kw.setdefault("locus_tags", ["PMM0970"])
        kw.setdefault("organism_names", ["Prochlorococcus MED4"])
        return build_metabolites_by_gene_summary(**kw)

    def _mbg_no_formula(self, **kw):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_no_formula_count,
        )
        kw.setdefault("locus_tags", ["PMM0970"])
        kw.setdefault("organism_names", ["Prochlorococcus MED4"])
        kw.setdefault("metabolite_elements", ["N"])
        return build_metabolites_by_gene_no_formula_count(**kw)

    @pytest.mark.parametrize(
        "builder", ["_gbm_summary", "_mbg_summary", "_mbg_no_formula"])
    def test_go_filters_in_go_arm(self, builder):
        cypher, params = getattr(self, builder)(
            arms=self._ARMS,
            go_namespace=["molecular_function"], go_evidence=["curated"])
        assert _GO_NS_COND in cypher
        assert _GO_EV_COND in cypher
        assert params["go_gene_edge_types"] == [
            "Gene_enables_molecular_function"]
        assert params["go_evidence"] == ["curated"]

    @pytest.mark.parametrize(
        "builder", ["_gbm_summary", "_mbg_summary", "_mbg_no_formula"])
    def test_go_filters_in_both_branches_with_ancestors(self, builder):
        cypher, _ = getattr(self, builder)(
            arms=self._ARMS, include_ancestors=True,
            go_namespace=["biological_process"], go_evidence=["curated"])
        assert cypher.count(_GO_NS_COND) >= 2
        assert cypher.count(_GO_EV_COND) >= 2
        for b in _not_exists_blocks(cypher):
            assert "go_gene_edge_types" not in b
            assert "go_evidence" not in b

    @pytest.mark.parametrize(
        "builder", ["_gbm_summary", "_mbg_summary", "_mbg_no_formula"])
    def test_go_filters_absent_when_not_set(self, builder):
        cypher, params = getattr(self, builder)(
            arms=self._ARMS, include_ancestors=True)
        assert "go_gene_edge_types" not in cypher
        assert "$go_evidence" not in cypher
        assert "go_gene_edge_types" not in params
        assert "go_evidence" not in params

    @pytest.mark.parametrize(
        "builder", ["_gbm_summary", "_mbg_summary", "_mbg_no_formula"])
    def test_go_filters_not_emitted_without_go_arm(self, builder):
        cypher, _ = getattr(self, builder)(
            arms=("metabolism", "transport"),
            go_namespace=["molecular_function"], go_evidence=["curated"])
        assert _GO_NS_COND not in cypher
        assert _GO_EV_COND not in cypher

    @pytest.mark.parametrize(
        "builder", ["_gbm_summary", "_mbg_summary", "_mbg_no_formula"])
    def test_go_filters_do_not_touch_non_go_arms(self, builder):
        cypher, _ = getattr(self, builder)(
            arms=("metabolism", "transport", "go_transport"),
            go_namespace=["molecular_function"], go_evidence=["curated"])
        # Only the GO arm carries the gene->GO edge filters; the
        # metabolism / TCDB arm blocks are separated by the UNION.
        non_go_blocks = [
            b for b in cypher.split("UNION\n")
            if "Gene_catalyzes_reaction" in b or "Gene_has_tcdb_family" in b
        ]
        assert non_go_blocks
        for b in non_go_blocks:
            assert "Gene_enables_molecular_function" not in b
            assert _GO_NS_COND not in b
            assert _GO_EV_COND not in b


class TestBuildChemistrySummaryRouteAgreement:
    """2c.17 — pair-grouping pass + by_evidence_source_combination +
    per-entity multi_source_* counts in both summary builders."""

    def _gbm(self, **kw):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_metabolite_summary,
        )
        kw.setdefault("metabolite_ids", ["kegg.compound:C00086"])
        kw.setdefault("organism_names", ["Prochlorococcus MED4"])
        kw.setdefault("arms", ("metabolism", "transport", "go_transport"))
        return build_genes_by_metabolite_summary(**kw)

    def _mbg(self, **kw):
        from multiomics_explorer.kg.queries_lib import (
            build_metabolites_by_gene_summary,
        )
        kw.setdefault("locus_tags", ["PMM0970"])
        kw.setdefault("organism_names", ["Prochlorococcus MED4"])
        kw.setdefault("arms", ("metabolism", "transport", "go_transport"))
        return build_metabolites_by_gene_summary(**kw)

    @pytest.mark.parametrize("builder", ["_gbm", "_mbg"])
    def test_pair_grouping_pass_groups_by_gene_and_metabolite(self, builder):
        cypher, _ = getattr(self, builder)()
        assert re.search(r"WITH g, m, collect\(", cypher)
        assert "arm_rows" in cypher
        assert "AS pair_sources" in cypher
        assert "apoc.coll.sort(" in cypher

    @pytest.mark.parametrize("builder", ["_gbm", "_mbg"])
    def test_pair_sources_carried_into_rows_collect(self, builder):
        cypher, _ = getattr(self, builder)()
        assert "pair_sources: pair_sources" in cypher

    @pytest.mark.parametrize("builder", ["_gbm", "_mbg"])
    def test_returns_by_evidence_source_combination(self, builder):
        cypher, _ = getattr(self, builder)()
        assert "AS by_evidence_source_combination" in cypher
        assert "pair_count" in cypher
        tail = cypher[cypher.rindex("RETURN"):]
        assert "by_evidence_source_combination" in tail

    @pytest.mark.parametrize("builder", ["_gbm", "_mbg"])
    def test_pair_count_counts_distinct_gene_metabolite_pairs(self, builder):
        cypher, _ = getattr(self, builder)()
        assert "row.locus_tag + '|' + row.metabolite_id" in cypher

    @pytest.mark.parametrize("builder", ["_gbm", "_mbg"])
    @pytest.mark.parametrize(
        "arms", [("metabolism",), ("transport",), ("go_transport",),
                 ("metabolism", "transport")])
    def test_combination_present_for_any_arm_set(self, builder, arms):
        cypher, _ = getattr(self, builder)(arms=arms)
        assert "AS by_evidence_source_combination" in cypher
        assert "pair_sources" in cypher

    def test_gbm_by_metabolite_carries_multi_source_gene_count(self):
        cypher, _ = self._gbm()
        end = cypher.index("AS by_metabolite")
        start = cypher.rfind("[mid IN", 0, end)
        assert "multi_source_gene_count" in cypher[start:end]
        assert "size(row.pair_sources) > 1" in cypher[start:end]

    def test_gbm_top_genes_carry_multi_source_metabolite_count(self):
        cypher, _ = self._gbm()
        end = cypher.index("AS top_genes")
        start = cypher.rfind("[lt IN", 0, end)
        assert "multi_source_metabolite_count" in cypher[start:end]
        assert "size(row.pair_sources) > 1" in cypher[start:end]

    def test_mbg_by_gene_carries_multi_source_metabolite_count(self):
        cypher, _ = self._mbg()
        end = cypher.index("AS by_gene")
        start = cypher.rfind("[lt IN", 0, end)
        assert start != -1
        assert "multi_source_metabolite_count" in cypher[start:end]
        assert "size(row.pair_sources) > 1" in cypher[start:end]

    def test_mbg_top_metabolites_carry_multi_source_gene_count(self):
        cypher, _ = self._mbg()
        end = cypher.index("AS top_metabolites")
        start = cypher.rfind("[mid IN", 0, end)
        assert start != -1
        assert "multi_source_gene_count" in cypher[start:end]
        assert "size(row.pair_sources) > 1" in cypher[start:end]

    @pytest.mark.parametrize("builder", ["_gbm", "_mbg"])
    def test_total_matching_still_counts_arm_rows(self, builder):
        """Pair-grouping UNWINDs arm_rows back, so total_matching stays a
        row count (verified unchanged live)."""
        cypher, _ = getattr(self, builder)()
        assert "UNWIND arm_rows AS x" in cypher
        assert "count(*) AS total_matching" in cypher


# ===========================================================================
# TCDB cleanup surface (docs/tool-specs/tcdb-cleanup-surface.md)
#
# KG project 3a: one Gene_has_tcdb_family edge per (gene, node, tcdb_call),
# stamped with an ordered `tcdb_gate` in {direct, annotated, below_gate};
# substrate edges leave `tc_system` nodes only; every scored / rolled-up
# TCDB property is gone. Stage-1 RED: these tests encode the spec contract
# (G1 gate, G2 one row per (gene, node), G3 removals, G4 weak-hit opt-in,
# G5 tcdb_call filter, the opt-in family substrate walk and its hint).
# New builders are looked up by name inside the tests so a missing builder
# fails only its own tests.
# ===========================================================================

import multiomics_explorer.kg.queries_lib as _qltc

_TC_ORG = "Prochlorococcus MED4"
_TC_METS = ["kegg.compound:C00009"]  # orthophosphate (phnD family-walk case)
_TC_LOCI = ["PMM0710", "PMM0372"]    # pstS, cynD
_TC_PASS = ["direct", "annotated"]
_TC_CALL_ORDER = ["diamond_best_hit", "diamond_tier", "eggnog"]


def _tc_builder(name):
    fn = getattr(_qltc, name, None)
    assert fn is not None, f"queries_lib.{name} is missing (TCDB cleanup)"
    if name == "build_genes_by_ontology_detail":
        # 2d.4 C6: bucket-driven signature; adapt the shared _gbo_kw kwargs.
        import functools

        @functools.wraps(fn)
        def _detail(**kw):
            return fn(**_detail_kw(**kw))
        return _detail
    return fn


def _assert_tcdb_gate_pass(cypher: str, params: dict) -> None:
    """G1 annotation / ontology gate: tcdb_gate IN ['direct','annotated']
    (literal list or a param carrying exactly that list)."""
    assert "tcdb_gate" in cypher, "no tcdb_gate predicate (G1)"
    literal = "'direct'" in cypher and "'annotated'" in cypher
    as_param = any(
        isinstance(v, (list, tuple)) and list(v) == _TC_PASS
        for v in (params or {}).values()
    )
    assert literal or as_param, "gate-passing set ['direct','annotated'] absent"


# Gate predicates may be written `r.tcdb_gate = 'x'` or as a map pattern
# `-[r:Gene_has_tcdb_family {tcdb_gate: 'x'}]->` (spec "Verified Cypher").
_GATE_DIRECT_RE = re.compile(r"tcdb_gate\s*(=|:)\s*'direct'")
_GATE_ANNOTATED_RE = re.compile(r"tcdb_gate\s*(=|:)\s*'annotated'")


def _assert_tcdb_gate_direct(cypher: str, params: dict) -> None:
    """G1 transport-arm gate: tcdb_gate = 'direct' (literal or param)."""
    literal = _GATE_DIRECT_RE.search(cypher)
    as_param = re.search(r"tcdb_gate\s*(=|IN)\s*\$\w+", cypher) and any(
        v == "direct" or (isinstance(v, (list, tuple)) and list(v) == ["direct"])
        for v in (params or {}).values()
    )
    assert literal or as_param, "no tcdb_gate = 'direct' predicate (G1)"


# G1 "never re-derive the gate from tcdb_call, tier or rank".
_REDERIVE_PATTERNS = [
    r"\brank\s*=\s*1\b",
    r"\btier\s*(<=|<|=)\s*\d",
    r"tcdb_call\s*=\s*'",
]


def _assert_gate_not_rederived(cypher: str) -> None:
    for pat in _REDERIVE_PATTERNS:
        assert not re.search(pat, cypher), (
            f"gate re-derived from edge props ({pat}) — read tcdb_gate")


# G3 / KG removals: no TCDB-touching builder may reference these.
_TC_REMOVED_TOKENS = [
    "attachment_depth", "substrate_depth", "transport_substrate_resolution",
    "tcdb_evidence_score", "substrate_breadth", "tc_specificity",
    "tcdb_family_count", "include_superseded", "leaf_attachment",
    "transport_most_specific_rows", "transport_inherited_rows",
]


def _gbm_kw(**kw):
    kw.setdefault("metabolite_ids", _TC_METS)
    kw.setdefault("organism_names", [_TC_ORG])
    return kw


def _mbg_kw(**kw):
    kw.setdefault("locus_tags", _TC_LOCI)
    kw.setdefault("organism_names", [_TC_ORG])
    return kw


def _got_kw(**kw):
    kw.setdefault("locus_tags", _TC_LOCI)
    kw.setdefault("ontology", "tcdb")
    kw.setdefault("organism_name", _TC_ORG)
    return kw


def _gbo_kw(**kw):
    kw.setdefault("ontology", "tcdb")
    kw.setdefault("organism", _TC_ORG)
    kw.setdefault("level", 2)
    return kw


# (case id, builder name, kwargs, is-a-tcdb-ontology-query)
_TC_SWEEP_CASES = [
    ("gbm_transport", "build_genes_by_metabolite_transport", _gbm_kw(), False),
    ("gbm_transport_verbose", "build_genes_by_metabolite_transport",
     _gbm_kw(verbose=True), False),
    ("gbm_metabolism", "build_genes_by_metabolite_metabolism", _gbm_kw(), False),
    ("gbm_go", "build_genes_by_metabolite_go_transport", _gbm_kw(), False),
    ("gbm_summary", "build_genes_by_metabolite_summary", _gbm_kw(), False),
    ("gbm_summary_walk", "build_genes_by_metabolite_summary",
     _gbm_kw(include_tcdb_family_substrates=True), False),
    ("gbm_walk", "build_genes_by_metabolite_tcdb_family",
     _gbm_kw(verbose=True), False),
    ("gbm_hint", "build_genes_by_metabolite_tcdb_family_hint", _gbm_kw(), False),
    ("mbg_transport", "build_metabolites_by_gene_transport",
     _mbg_kw(verbose=True), False),
    ("mbg_metabolism", "build_metabolites_by_gene_metabolism", _mbg_kw(), False),
    ("mbg_go", "build_metabolites_by_gene_go_transport", _mbg_kw(), False),
    ("mbg_summary", "build_metabolites_by_gene_summary", _mbg_kw(), False),
    ("mbg_summary_walk", "build_metabolites_by_gene_summary",
     _mbg_kw(include_tcdb_family_substrates=True), False),
    ("mbg_no_formula", "build_metabolites_by_gene_no_formula_count",
     _mbg_kw(metabolite_elements=["N"]), False),
    ("mbg_walk", "build_metabolites_by_gene_tcdb_family",
     _mbg_kw(verbose=True), False),
    ("mbg_hint", "build_metabolites_by_gene_tcdb_family_hint", _mbg_kw(), False),
    ("gene_overview", "build_gene_overview",
     {"locus_tags": _TC_LOCI, "verbose": True}, False),
    ("gene_overview_summary", "build_gene_overview_summary",
     {"locus_tags": _TC_LOCI}, False),
    ("got_leaf", "build_gene_ontology_terms", _got_kw(verbose=True), True),
    ("got_rollup", "build_gene_ontology_terms",
     _got_kw(mode="rollup", level=2, verbose=True), True),
    ("got_summary", "build_gene_ontology_terms_summary", _got_kw(), True),
    ("gbo_detail", "build_genes_by_ontology_detail", _gbo_kw(verbose=True), True),
    ("gbo_per_term", "build_genes_by_ontology_per_term", _gbo_kw(), True),
    ("gbo_per_gene", "build_genes_by_ontology_per_gene", _gbo_kw(), True),
    ("gbo_trust_rollups", "build_genes_by_ontology_trust_rollups",
     _gbo_kw(), True),
    ("landscape", "build_ontology_landscape",
     {"ontology": "tcdb", "organism_name": _TC_ORG, "verbose": True}, True),
    ("search_ontology", "build_search_ontology",
     {"ontology": "tcdb", "search_text": "phosphate", "verbose": True,
      "organism": _TC_ORG}, True),
    ("search_ontology_browse", "build_search_ontology",
     {"ontology": "tcdb", "verbose": True, "organism": _TC_ORG}, True),
    ("search_ontology_summary", "build_search_ontology_summary",
     {"ontology": "tcdb", "search_text": "phosphate", "organism": _TC_ORG},
     True),
]


class TestTcdbRemovedPropSweep:
    """G3: no TCDB-touching builder references a removed KG property or a
    retired explorer-side name."""

    @pytest.mark.parametrize(
        "builder_name,kwargs,is_tcdb_ontology",
        [c[1:] for c in _TC_SWEEP_CASES], ids=[c[0] for c in _TC_SWEEP_CASES])
    def test_no_removed_tokens(self, builder_name, kwargs, is_tcdb_ontology):
        cypher, _ = _tc_builder(builder_name)(**kwargs)
        for token in _TC_REMOVED_TOKENS:
            assert token not in cypher, f"{builder_name}: {token}"
        # TcdbFamily.metabolite_count -> tcdb_substrate_count.
        assert not re.search(r"\btf?\.metabolite_count\b", cypher)
        # TCDB edges carry no evidence_score any more.
        assert not re.search(r"\bgt\.evidence_score\b", cypher)
        if is_tcdb_ontology:
            assert "evidence_score" not in cypher, builder_name

    def test_term_details_tcdb_has_no_removed_tokens(self):
        cypher, _ = _qltc.build_ontology_term_details(
            term_ids=["tcdb:3.A.1", "tcdb:3.A.1.7.6"], verbose=True,
            organism=_TC_ORG)
        for token in _TC_REMOVED_TOKENS:
            assert token not in cypher, token

    def test_deepest_attachment_predicate_absent(self):
        assert not hasattr(_qltc, "TCDB_DEEPEST_ATTACHMENT_PREDICATE"), (
            "the ungated deepest-attachment predicate must go (G3)")

    def test_leaf_filter_has_no_include_superseded(self):
        import inspect
        fn = _qltc._gene_ontology_terms_leaf_filter
        assert "include_superseded" not in inspect.signature(fn).parameters

    def test_queries_fewshots_have_no_retired_tcdb_props(self):
        """The `substrate_breadth` few-shot is rewritten as a walk to systems."""
        import inspect
        from multiomics_explorer.kg import queries
        src = inspect.getsource(queries)
        for token in ("substrate_breadth", "substrate_depth",
                      "attachment_depth", "tc_specificity",
                      "transport_substrate_resolution",
                      "tcdb_evidence_score_max"):
            assert token not in src, token


class TestTcdbGateOnOntologyTraversals:
    """G1: annotation / ontology traversals filter
    tcdb_gate IN ['direct','annotated'] by default; non-TCDB queries never
    mention the gate."""

    _GATED = [c for c in _TC_SWEEP_CASES if c[3]]

    @pytest.mark.parametrize(
        "builder_name,kwargs", [c[1:3] for c in _GATED],
        ids=[c[0] for c in _GATED])
    def test_tcdb_query_is_gated(self, builder_name, kwargs):
        cypher, params = _tc_builder(builder_name)(**kwargs)
        _assert_tcdb_gate_pass(cypher, params)
        _assert_gate_not_rederived(cypher)
        assert "below_gate" not in cypher

    @pytest.mark.parametrize("builder_name,kwargs", [
        ("build_gene_ontology_terms", _got_kw(ontology="go_bp")),
        ("build_gene_ontology_terms",
         _got_kw(ontology="merops", mode="rollup", level=0)),
        ("build_genes_by_ontology_detail", _gbo_kw(ontology="go_bp")),
        ("build_ontology_landscape",
         {"ontology": "merops", "organism_name": _TC_ORG}),
    ])
    def test_non_tcdb_query_has_no_gate(self, builder_name, kwargs):
        cypher, _ = _tc_builder(builder_name)(**kwargs)
        assert "tcdb_gate" not in cypher
        assert "tcdb_calls" not in cypher

    def test_genes_by_ontology_walk_down_mode_is_gated(self):
        cypher, params = _qltc.build_genes_by_ontology_detail(**_detail_kw(
            ontology="tcdb", organism=_TC_ORG, term_ids=["tcdb:3.A.1"]))
        _assert_tcdb_gate_pass(cypher, params)

    def test_match_stage_gate_precedes_size_collapse(self):
        """Gene sets are gated before collect(DISTINCT g), so TERM2GENE sizes
        equal TcdbFamily.gene_count (spec: 0 mismatches)."""
        cypher, _ = _qltc._genes_by_ontology_match_stage(
            ontology="tcdb", level=2, term_ids=None, organisms=_TC_ORG)
        gate = cypher.index("tcdb_gate")
        collapse = cypher.index("collect(DISTINCT g) AS term_genes")
        assert gate < collapse, cypher

    def test_landscape_gate_precedes_per_term_aggregation(self):
        cypher, _ = _qltc.build_ontology_landscape(
            ontology="tcdb", organism_name=_TC_ORG)
        assert cypher.index("tcdb_gate") < cypher.index(
            "count(DISTINCT g) AS n_g_per_term")

    def test_landscape_experiment_coverage_is_gated(self):
        cypher, params = _qltc.build_ontology_expcov(
            ontology="tcdb", organism_name=_TC_ORG, experiment_ids=["e1"])
        _assert_tcdb_gate_pass(cypher, params)

    def test_term_details_organism_gene_count_is_gated(self):
        """organism_gene_count is a live count -> gated (G1)."""
        cypher, params = _qltc.build_ontology_term_details(
            term_ids=["tcdb:3.A.1"], organism=_TC_ORG)
        _assert_tcdb_gate_pass(cypher, params)

    def test_term_details_verbose_genes_by_organism_is_gated(self):
        cypher, params = _qltc.build_ontology_term_details(
            term_ids=["tcdb:3.A.1"], verbose=True)
        _assert_tcdb_gate_pass(cypher, params)

    def test_search_ontology_without_organism_needs_no_gene_walk(self):
        """Without organism the counts are KG precomputes (already gated)."""
        cypher, _ = _qltc.build_search_ontology(
            ontology="tcdb", search_text="phosphate")
        assert "Gene_has_tcdb_family" not in cypher


class TestTcdbRepresentativeEdge:
    """G2: one row per (gene, node); the reported edge is chosen by
    tcdb_call precedence (best hit, tier, eggNOG) then identity DESC, and
    every row carries `tcdb_calls`."""

    @staticmethod
    def _assert_precedence(cypher, params):
        blob = cypher + repr(params)
        positions = [blob.find(v) for v in _TC_CALL_ORDER]
        assert all(p >= 0 for p in positions), (
            f"call-kind precedence values missing: {_TC_CALL_ORDER}")
        assert positions == sorted(positions), "precedence order wrong"
        assert "identity" in cypher

    def test_rank_key_is_no_longer_evidence_score(self):
        key = _qltc._best_edge_rank_key(_qltc.ONTOLOGY_CONFIG["tcdb"])
        assert "evidence_score" not in repr(key)
        assert "tcdb_call" in repr(key) or "identity" in repr(key)

    def test_merops_rank_key_unchanged(self):
        assert _qltc._best_edge_rank_key(
            _qltc.ONTOLOGY_CONFIG["merops"]) == "confidence_score"

    def test_rollup_rebind_uses_call_precedence(self):
        cypher, params = _qltc.build_genes_by_ontology_detail(**_detail_kw(**_gbo_kw()))
        assert "evidence_score" not in cypher
        self._assert_precedence(cypher, params)

    def test_leaf_mode_is_one_row_per_gene_term(self):
        """Today's leaf path emits one row per edge (PMM0970 3.A.1.4.4 and
        PMM0710 3.A.1.7 appear twice) — leaf mode needs the rebind too."""
        cypher, params = _qltc.build_gene_ontology_terms(**_got_kw())
        assert ("sortMulti" in cypher or "collect(" in cypher), (
            "leaf mode must collapse a (gene, term) pair's edges")
        self._assert_precedence(cypher, params)

    def test_leaf_not_exists_is_gated(self):
        """Leaf = gated targets minus any ancestor of another gated target
        of the same gene: the descendant probe is gated too."""
        cypher, _ = _qltc.build_gene_ontology_terms(**_got_kw())
        start = cypher.index("NOT EXISTS")
        block = cypher[start:cypher.index("}", start)]
        assert "tcdb_gate" in block, block

    @pytest.mark.parametrize("builder_name,kwargs", [
        ("build_gene_ontology_terms", _got_kw()),
        ("build_gene_ontology_terms", _got_kw(mode="rollup", level=2)),
        ("build_genes_by_ontology_detail", _gbo_kw()),
        ("build_genes_by_ontology_detail",
         _gbo_kw(level=None, term_ids=["tcdb:3.A.1"])),
    ])
    def test_rows_carry_compact_tcdb_columns(self, builder_name, kwargs):
        cypher, _ = _tc_builder(builder_name)(**kwargs)
        for col in ("evidence", "tcdb_call", "tcdb_gate", "tcdb_calls"):
            assert f"AS {col}" in cypher, col

    def test_tcdb_calls_walks_the_lineage(self):
        """tcdb_calls = call kinds on the row's node, its ancestors or its
        descendants — the hierarchy rel appears in both directions."""
        cypher, _ = _qltc.build_gene_ontology_terms(**_got_kw())
        tail = cypher[:cypher.index("AS tcdb_calls")]
        assert "Tcdb_family_is_a_tcdb_family" in tail
        assert "<-[:Tcdb_family_is_a_tcdb_family" in cypher or (
            "]-(" in cypher and "-[:Tcdb_family_is_a_tcdb_family" in cypher)


class TestTcdbIncludeWeakHits:
    """G4: include_weak_tcdb_hits replaces include_superseded; TCDB-only;
    only adds rows (the default branch stays gated)."""

    _CASES = [
        ("build_gene_ontology_terms", _got_kw()),
        ("build_gene_ontology_terms", _got_kw(mode="rollup", level=2)),
        ("build_gene_ontology_terms_summary", _got_kw()),
        ("build_genes_by_ontology_detail", _gbo_kw()),
        ("build_genes_by_ontology_per_term", _gbo_kw()),
        ("build_genes_by_ontology_per_gene", _gbo_kw()),
        ("build_genes_by_ontology_trust_rollups", _gbo_kw()),
    ]

    @pytest.mark.parametrize("builder_name", sorted({c[0] for c in _CASES}))
    def test_param_defaults_to_false(self, builder_name):
        import inspect
        sig = inspect.signature(_tc_builder(builder_name))
        assert sig.parameters["include_weak_tcdb_hits"].default is False

    @pytest.mark.parametrize("builder_name", [
        "build_gene_ontology_terms", "build_gene_ontology_terms_summary"])
    def test_include_superseded_is_gone(self, builder_name):
        with pytest.raises(TypeError):
            _tc_builder(builder_name)(**_got_kw(include_superseded=True))

    @pytest.mark.parametrize("builder_name,kwargs", _CASES)
    def test_switch_changes_tcdb_query(self, builder_name, kwargs):
        """The switch changes the TCDB query (Cypher text or a param such as
        the spec's `$include_weak`); the default query never names
        below_gate."""
        fn = _tc_builder(builder_name)
        default = fn(**kwargs)
        weak = fn(**kwargs, include_weak_tcdb_hits=True)
        assert "below_gate" not in default[0]
        assert weak != default

    def test_leaf_mode_keeps_the_gated_default_branch(self):
        """Only adds rows: with the switch on, leaf mode still computes the
        gate-passing set (default rows, ancestor-drop against gated targets)."""
        cypher, params = _qltc.build_gene_ontology_terms(
            **_got_kw(include_weak_tcdb_hits=True))
        _assert_tcdb_gate_pass(cypher, params)
        assert "NOT EXISTS" in cypher

    @pytest.mark.parametrize("builder_name,kwargs", [
        ("build_gene_ontology_terms", _got_kw(ontology="go_bp")),
        ("build_gene_ontology_terms",
         _got_kw(ontology="merops", mode="rollup", level=0)),
        ("build_gene_ontology_terms_summary", _got_kw(ontology="cazy")),
        ("build_genes_by_ontology_detail", _gbo_kw(ontology="go_bp", level=3)),
        ("build_genes_by_ontology_per_term", _gbo_kw(ontology="merops", level=0)),
    ])
    def test_noop_on_non_tcdb_ontology(self, builder_name, kwargs):
        fn = _tc_builder(builder_name)
        assert fn(**kwargs, include_weak_tcdb_hits=True) == fn(**kwargs)


class TestTcdbCallFilter:
    """G5: tcdb_call is wired through compact_edge like MEROPS call_class and
    inherits its scoping (raises on a non-TCDB ontology)."""

    def test_trust_clause_emits_tcdb_call(self):
        frag, params = _qltc.build_trust_filter_clause(
            "tcdb", tcdb_call=["eggnog"])
        assert "r.tcdb_call IN $tcdb_call" in frag
        assert params["tcdb_call"] == ["eggnog"]

    def test_trust_clause_honours_rel_var(self):
        frag, _ = _qltc.build_trust_filter_clause(
            "tcdb", tcdb_call=["diamond_tier"], rel_var="r2")
        assert "r2.tcdb_call IN $tcdb_call" in frag

    def test_trust_clause_combines_with_axes(self):
        frag, params = _qltc.build_trust_filter_clause(
            "tcdb", tcdb_call=["eggnog"], evidence=["family_inferred"])
        assert " AND " in frag
        assert params["evidence"] == ["family_inferred"]

    @pytest.mark.parametrize("ontology", ["merops", "go_bp", "cazy"])
    def test_tcdb_call_on_non_tcdb_raises(self, ontology):
        with pytest.raises(ValueError, match="tcdb_call"):
            _qltc.build_trust_filter_clause(ontology, tcdb_call=["eggnog"])

    def test_call_class_on_tcdb_still_raises(self):
        with pytest.raises(ValueError, match="call_class"):
            _qltc.build_trust_filter_clause("tcdb", call_class=["peptidase"])

    def test_min_evidence_score_on_tcdb_raises_unsupported_axis(self):
        with pytest.raises(ValueError, match="min_evidence_score"):
            _qltc.build_trust_filter_clause("tcdb", min_evidence_score=0.5)

    def test_tcdb_gate_is_not_a_filter_param(self):
        with pytest.raises(TypeError):
            _qltc.build_trust_filter_clause("tcdb", tcdb_gate=["direct"])

    def test_no_filter_emits_no_tcdb_call_predicate(self):
        frag, params = _qltc.build_trust_filter_clause("tcdb")
        assert frag == ""
        assert params == {}

    @pytest.mark.parametrize("builder_name,kwargs", [
        ("build_genes_by_ontology_detail", _gbo_kw()),
        ("build_genes_by_ontology_per_term", _gbo_kw()),
        ("build_genes_by_ontology_per_gene", _gbo_kw()),
        ("build_genes_by_ontology_trust_rollups", _gbo_kw()),
        ("build_gene_ontology_terms", _got_kw()),
        ("build_gene_ontology_terms", _got_kw(mode="rollup", level=2)),
        ("build_gene_ontology_terms_summary", _got_kw()),
        ("build_ontology_landscape",
         {"ontology": "tcdb", "organism_name": _TC_ORG}),
    ])
    def test_builders_thread_tcdb_call(self, builder_name, kwargs):
        cypher, params = _tc_builder(builder_name)(
            **kwargs, tcdb_call=["diamond_best_hit"])
        assert re.search(r"\br2?\.tcdb_call IN \$tcdb_call", cypher)
        assert params["tcdb_call"] == ["diamond_best_hit"]

    @pytest.mark.parametrize("builder_name,kwargs", [
        ("build_genes_by_ontology_detail", _gbo_kw(ontology="merops", level=0)),
        ("build_gene_ontology_terms", _got_kw(ontology="go_bp")),
        ("build_ontology_landscape",
         {"ontology": "merops", "organism_name": _TC_ORG}),
    ])
    def test_builders_raise_on_non_tcdb(self, builder_name, kwargs):
        with pytest.raises(ValueError, match="tcdb_call"):
            _tc_builder(builder_name)(**kwargs, tcdb_call=["eggnog"])

    def test_predicate_precedes_hierarchy_walk(self):
        cypher, _ = _qltc._genes_by_ontology_match_stage(
            ontology="tcdb", level=2, term_ids=None, organisms=_TC_ORG,
            tcdb_call=["eggnog"])
        pred = cypher.index("r.tcdb_call IN $tcdb_call")
        assert pred < cypher.index("collect(DISTINCT g) AS term_genes")


class TestTcdbTermColumns:
    """search_ontology / ontology_term_details: metabolite_count ->
    tcdb_substrate_count + direction (+ direction_basis on details)."""

    def test_search_ontology_verbose_projects_new_term_columns(self):
        cypher, _ = _qltc.build_search_ontology(
            ontology="tcdb", search_text="phosphate", verbose=True)
        assert "t.tcdb_substrate_count AS tcdb_substrate_count" in cypher
        assert "t.direction AS direction" in cypher
        assert "t.superfamily AS superfamily" in cypher
        assert "metabolite_count" not in cypher

    def test_search_ontology_compact_keeps_counts_only(self):
        cypher, _ = _qltc.build_search_ontology(
            ontology="tcdb", search_text="phosphate")
        assert "AS gene_count" in cypher
        assert "tcdb_substrate_count" not in cypher

    def test_search_ontology_no_default_gene_count_floor(self):
        """Range-only nodes (gene_count = 0) stay discoverable by default."""
        _, params = _qltc.build_search_ontology(ontology="tcdb")
        assert "min_gene_count" not in params

    def test_term_details_projects_new_compact_columns(self):
        cypher, _ = _qltc.build_ontology_term_details(term_ids=["tcdb:3.A.1"])
        for col in ("tcdb_substrate_count", "direction", "direction_basis"):
            assert f"t.{col} AS {col}" in cypher, col


class TestTcdbTransportDirectArm:
    """gbm / mbg transport arm (default rows): tcdb_gate='direct' edges only,
    one row per (gene, system, metabolite), new TCDB row fields."""

    _BUILDERS = [
        ("build_genes_by_metabolite_transport", _gbm_kw),
        ("build_metabolites_by_gene_transport", _mbg_kw),
    ]

    @pytest.mark.parametrize("name,kw", _BUILDERS)
    @pytest.mark.parametrize("verbose", [False, True])
    def test_direct_gate_only(self, name, kw, verbose):
        cypher, params = _tc_builder(name)(**kw(verbose=verbose))
        _assert_tcdb_gate_direct(cypher, params)
        assert not _GATE_ANNOTATED_RE.search(cypher)
        assert "below_gate" not in cypher
        _assert_gate_not_rederived(cypher)

    @pytest.mark.parametrize("name,kw", _BUILDERS)
    def test_substrate_depth_param_removed(self, name, kw):
        with pytest.raises(TypeError):
            _tc_builder(name)(**kw(substrate_depth=["most_specific"]))

    @pytest.mark.parametrize("name,kw", _BUILDERS)
    def test_compact_tcdb_row_fields(self, name, kw):
        cypher, _ = _tc_builder(name)(**kw())
        assert "'direct' AS tcdb_route" in cypher
        assert "null AS tcdb_substrate_system_count" in cypher
        for col in ("tcdb_calls", "tcdb_identity", "tcdb_direction",
                    "attached_tcdb_id", "tcdb_family_id", "tcdb_family_name"):
            assert f"AS {col}" in cypher, col
        assert re.search(r"\.direction AS tcdb_direction", cypher)
        assert "'transport' AS evidence_source" in cypher

    @pytest.mark.parametrize("name,kw", _BUILDERS)
    def test_one_row_per_gene_system_metabolite(self, name, kw):
        """A (gene, system) pair can carry 2 direct edges (eggNOG + best hit,
        tier + best hit): the arm collapses them (G2)."""
        cypher, params = _tc_builder(name)(**kw())
        assert ("collect(" in cypher or "sortMulti" in cypher
                or "WITH DISTINCT" in cypher)
        blob = cypher + repr(params)
        assert all(v in blob for v in _TC_CALL_ORDER)

    @pytest.mark.parametrize("name,kw", _BUILDERS)
    def test_verbose_keeps_level_kind_and_class(self, name, kw):
        cypher, _ = _tc_builder(name)(**kw(verbose=True))
        assert "AS tcdb_level_kind" in cypher
        assert "AS tc_class_id" in cypher

    def test_gbm_order_by_identity_desc_then_family_then_locus(self):
        cypher, _ = _qltc.build_genes_by_metabolite_transport(**_gbm_kw())
        order_by = cypher.split("ORDER BY", 1)[1]
        m = re.search(r"tcdb_identity\b[^,]*\bDESC", order_by)
        assert m, order_by
        assert m.start() < order_by.index("tcdb_family_id")
        assert order_by.index("tcdb_family_id") < order_by.rindex("locus_tag")

    def test_mbg_order_by_identity_desc(self):
        cypher, _ = _qltc.build_metabolites_by_gene_transport(**_mbg_kw())
        order_by = cypher.split("ORDER BY", 1)[1]
        assert re.search(r"tcdb_identity\b[^,]*\bDESC", order_by), order_by

    def test_mbg_no_formula_count_transport_arm_is_direct(self):
        cypher, params = _qltc.build_metabolites_by_gene_no_formula_count(
            **_mbg_kw(metabolite_elements=["N"]))
        _assert_tcdb_gate_direct(cypher, params)
        assert not _GATE_ANNOTATED_RE.search(cypher)

    def test_mbg_no_formula_count_drops_substrate_depth(self):
        with pytest.raises(TypeError):
            _qltc.build_metabolites_by_gene_no_formula_count(
                **_mbg_kw(substrate_depth=["most_specific"]))


class TestTcdbRowFieldPaddingOnOtherArms:
    """Metabolism / GO rows carry the new TCDB fields as explicit null
    (polymorphic row shape)."""

    _COLS = ("tcdb_route", "tcdb_calls", "tcdb_identity", "tcdb_direction",
             "attached_tcdb_id", "tcdb_substrate_system_count")

    @pytest.mark.parametrize("name,kw", [
        ("build_genes_by_metabolite_metabolism", _gbm_kw),
        ("build_metabolites_by_gene_metabolism", _mbg_kw),
        ("build_genes_by_metabolite_go_transport", _gbm_kw),
        ("build_metabolites_by_gene_go_transport", _mbg_kw),
    ])
    def test_null_padding(self, name, kw):
        cypher, _ = _tc_builder(name)(**kw())
        for col in self._COLS:
            assert f"null AS {col}" in cypher, col
        for gone in ("substrate_depth", "tcdb_evidence_score",
                     "transport_substrate_resolution"):
            assert gone not in cypher, gone


class TestTcdbTransportSummaries:
    """Summary builders: direct gate by default, by_tcdb_route rollup,
    per-route row counts, tcdb_assignment_count; the walk arm joins only with
    include_tcdb_family_substrates=True; the hint stays its own query."""

    _BUILDERS = [
        ("build_genes_by_metabolite_summary", _gbm_kw),
        ("build_metabolites_by_gene_summary", _mbg_kw),
    ]

    @pytest.mark.parametrize("name,kw", _BUILDERS)
    def test_switch_defaults_to_false(self, name, kw):
        import inspect
        sig = inspect.signature(_tc_builder(name))
        assert sig.parameters["include_tcdb_family_substrates"].default is False
        assert "substrate_depth" not in sig.parameters

    @pytest.mark.parametrize("name,kw", _BUILDERS)
    def test_default_is_direct_only(self, name, kw):
        cypher, params = _tc_builder(name)(**kw())
        _assert_tcdb_gate_direct(cypher, params)
        assert not _GATE_ANNOTATED_RE.search(cypher)
        assert "AS tcdb_family_substrates_skipped" not in cypher

    @pytest.mark.parametrize("name,kw", _BUILDERS)
    def test_route_rollups(self, name, kw):
        cypher, _ = _tc_builder(name)(**kw())
        assert "rows_by_tcdb_route" in cypher
        assert "rows_by_substrate_depth" not in cypher
        for key in ("tcdb_direct_rows", "tcdb_family_rows",
                    "tcdb_assignment_count", "tcdb_route", "direction"):
            assert key in cypher, key
        assert "g.tcdb_assignment_count" in cypher

    @pytest.mark.parametrize("name,kw", _BUILDERS)
    def test_walk_arm_joins_only_when_on(self, name, kw):
        fn = _tc_builder(name)
        cypher, params = fn(**kw(include_tcdb_family_substrates=True))
        assert _GATE_ANNOTATED_RE.search(cypher)
        assert "Tcdb_family_is_a_tcdb_family*1..4" in cypher
        assert "AS tcdb_family_substrates_skipped" not in cypher
        _assert_tcdb_gate_direct(cypher, params)

    @pytest.mark.parametrize("name,kw", _BUILDERS)
    def test_walk_switch_ignored_without_transport_arm(self, name, kw):
        fn = _tc_builder(name)
        on, _ = fn(**kw(arms=("metabolism",),
                        include_tcdb_family_substrates=True))
        assert "Gene_has_tcdb_family" not in on

    @pytest.mark.parametrize("name,kw", _BUILDERS)
    def test_substrate_depth_param_removed(self, name, kw):
        with pytest.raises(TypeError):
            _tc_builder(name)(**kw(substrate_depth=["most_specific"]))


_TC_WALK = [
    ("build_genes_by_metabolite_tcdb_family", _gbm_kw),
    ("build_metabolites_by_gene_tcdb_family", _mbg_kw),
]
_TC_HINT = [
    ("build_genes_by_metabolite_tcdb_family_hint", _gbm_kw),
    ("build_metabolites_by_gene_tcdb_family_hint", _mbg_kw),
]


def _assert_walk_rules(cypher: str, params: dict) -> None:
    # start: annotated edges only; below_gate never starts a walk
    assert _GATE_ANNOTATED_RE.search(cypher)
    assert "below_gate" not in cypher
    # rule 1: family / subfamily starts only
    assert (("tc_family" in cypher and "tc_subfamily" in cypher)
            or re.search(r"level\s+IN\s+\[\s*2\s*,\s*3\s*\]", cypher)), (
        "walk start not restricted to family / subfamily")
    # rule 2: deepest annotated node per lineage (a second annotated probe)
    assert cypher.count("'annotated'") >= 2
    # rule 3: breadth cap on tcdb_substrate_count (200)
    assert "tcdb_substrate_count" in cypher
    assert (re.search(r"tcdb_substrate_count\s*(<=|>)\s*200\b", cypher)
            or 200 in (params or {}).values())
    # walk to descendant systems, both substrate edge types
    assert "Tcdb_family_is_a_tcdb_family*1..4" in cypher
    assert "tc_system" in cypher
    assert "Tcdb_family_transports_metabolite" in cypher
    assert "Tcdb_family_transports_chemical_role" in cypher


def _not_exists_blocks(cypher: str) -> list[str]:
    """Bodies of every `NOT EXISTS { ... }` subquery (brace-balanced, so map
    patterns like `{tcdb_gate: 'direct'}` inside the body are kept)."""
    out: list[str] = []
    for m in re.finditer(r"NOT\s+EXISTS\s*\{", cypher):
        depth, i = 1, m.end()
        while i < len(cypher) and depth:
            depth += {"{": 1, "}": -1}.get(cypher[i], 0)
            i += 1
        out.append(cypher[m.end():i - 1])
    return out


def _assert_no_walk_above_direct_system(cypher: str) -> None:
    """Start rule 3: skip a start node when the gene has a direct edge to a
    system under it — a NOT EXISTS over a `tcdb_gate` direct edge whose target
    walks UP the is_a hierarchy (`*1..4`) to a bound node (the start), with no
    substrate edge in the block (that one is the dedupe-vs-direct block).
    Variable names are not pinned."""
    hits = [
        b for b in _not_exists_blocks(cypher)
        if _GATE_DIRECT_RE.search(b)
        and re.search(r"Tcdb_family_is_a_tcdb_family\*1\.\.4\]->\(\w+\)", b)
        and "Tcdb_family_transports_" not in b
    ]
    assert hits, (
        "no 'no walk above a direct system' exclusion (start rule 3): expected "
        "NOT EXISTS { (g)-[:Gene_has_tcdb_family {tcdb_gate: 'direct'}]->(ds) "
        "WHERE (ds)-[:Tcdb_family_is_a_tcdb_family*1..4]->(start) }")


class TestTcdbFamilyWalkBuilders:
    """Opt-in family substrate walk detail rows (include_tcdb_family_substrates)."""

    def test_cap_constant(self):
        assert getattr(_qltc, "TCDB_FAMILY_WALK_MAX_SUBSTRATES", None) == 200

    @pytest.mark.parametrize("name,kw", _TC_WALK)
    def test_walk_rules(self, name, kw):
        cypher, params = _tc_builder(name)(**kw())
        _assert_walk_rules(cypher, params)
        _assert_gate_not_rederived(cypher)

    @pytest.mark.parametrize("name,kw", _TC_WALK)
    def test_no_walk_above_a_direct_system(self, name, kw):
        """Start rule 3: urtA (direct 3.A.1.4.4 / .5) never walks 3.A.1.4;
        pstS (direct 3.A.1.7.6) never walks 3.A.1.7."""
        cypher, _ = _tc_builder(name)(**kw())
        _assert_no_walk_above_direct_system(cypher)

    @pytest.mark.parametrize("name,kw", _TC_WALK)
    def test_dedupes_against_direct_rows(self, name, kw):
        """Drop a family row when the (gene, metabolite) has a direct row."""
        cypher, _ = _tc_builder(name)(**kw())
        assert _GATE_DIRECT_RE.search(cypher)
        assert "NOT EXISTS" in cypher

    @pytest.mark.parametrize("name,kw", _TC_WALK)
    def test_row_columns(self, name, kw):
        cypher, _ = _tc_builder(name)(**kw())
        assert "'family' AS tcdb_route" in cypher
        assert "'transport' AS evidence_source" in cypher
        for col in ("tcdb_substrate_system_count", "attached_tcdb_id",
                    "tcdb_family_id", "tcdb_family_name", "tcdb_direction",
                    "tcdb_identity", "tcdb_calls", "metabolite_id",
                    "locus_tag", "target_kind"):
            assert f"AS {col}" in cypher, col
        assert "AS total_matching" not in cypher

    @pytest.mark.parametrize("name,kw", _TC_WALK)
    def test_verbose_columns(self, name, kw):
        cypher, _ = _tc_builder(name)(**kw(verbose=True))
        assert "AS tcdb_level_kind" in cypher
        assert "AS metabolite_inchikey" in cypher

    @pytest.mark.parametrize("name,kw", _TC_WALK)
    def test_paging_and_order(self, name, kw):
        cypher, params = _tc_builder(name)(**kw(limit=7, offset=3))
        assert "ORDER BY" in cypher
        assert "LIMIT $limit" in cypher and "SKIP $offset" in cypher
        assert params["limit"] == 7 and params["offset"] == 3

    @pytest.mark.parametrize("name,kw", _TC_WALK)
    def test_arm_scoped_filters_rejected(self, name, kw):
        fn = _tc_builder(name)
        with pytest.raises(TypeError):
            fn(**kw(substrate_depth=["most_specific"]))
        with pytest.raises(TypeError):
            fn(**kw(ec_numbers=["3.5.1.5"]))

    def test_gbm_walk_threads_shared_filters(self):
        cypher, params = _qltc.build_genes_by_metabolite_tcdb_family(
            **_gbm_kw(exclude_metabolite_ids=["kegg.compound:C00002"],
                      metabolite_pathway_ids=["kegg.pathway:ko00910"],
                      gene_categories=["Transport"]))
        assert re.search(r"\w+\.id IN \$metabolite_ids", cypher)
        assert "$exclude_metabolite_ids" in cypher
        assert "$metabolite_pathway_ids" in cypher
        assert re.search(r"\w+\.gene_category IN \$gene_categories", cypher)
        assert [_TC_ORG] in (params or {}).values()
        assert params["metabolite_ids"] == _TC_METS
        assert params["gene_categories"] == ["Transport"]

    def test_mbg_walk_threads_shared_filters(self):
        cypher, params = _qltc.build_metabolites_by_gene_tcdb_family(
            **_mbg_kw(metabolite_elements=["P"],
                      metabolite_ids=["kegg.compound:C00009"],
                      exclude_metabolite_ids=["kegg.compound:C00002"],
                      metabolite_pathway_ids=["kegg.pathway:ko00910"],
                      gene_categories=["Transport"]))
        assert "$locus_tags" in cypher
        assert "$metabolite_elements" in cypher
        assert re.search(r"\w+\.id IN \$metabolite_ids", cypher)
        assert "$exclude_metabolite_ids" in cypher
        assert "$metabolite_pathway_ids" in cypher
        assert "$gene_categories" in cypher
        assert params["locus_tags"] == _TC_LOCI
        assert params["metabolite_elements"] == ["P"]


class TestTcdbFamilyWalkHintBuilders:
    """tcdb_family_substrates_not_shown / _skipped: what the walk would add,
    after the start rules, the cap and the dedupe; always its own query."""

    @pytest.mark.parametrize("name,kw", _TC_HINT)
    def test_hint_shape(self, name, kw):
        cypher, params = _tc_builder(name)(**kw())
        assert "AS tcdb_family_substrates_not_shown" in cypher
        assert "AS tcdb_family_substrates_skipped" in cypher
        for key in ("genes:", "metabolites:", "rows:",
                    "locus_tag:", "tcdb_id:", "tcdb_substrate_count:"):
            assert key in cypher, key
        assert "AS total_matching" not in cypher

    @pytest.mark.parametrize("name,kw", _TC_HINT)
    def test_hint_applies_the_walk_rules_and_dedupe(self, name, kw):
        cypher, params = _tc_builder(name)(**kw())
        _assert_walk_rules(cypher, params)
        assert _GATE_DIRECT_RE.search(cypher)

    @pytest.mark.parametrize("name,kw", _TC_HINT)
    def test_hint_applies_no_walk_above_direct_system(self, name, kw):
        """Start rule 3 shapes the hint too: not_shown (orthophosphate in
        MED4 = phnC/D/E + PMM0717, pstA/B/C/S excluded) AND the breadth-cap
        skipped list (a gene with a direct system under 3.A.1 is not
        "superfamily, substrate unknown")."""
        cypher, _ = _tc_builder(name)(**kw())
        _assert_no_walk_above_direct_system(cypher)

    def test_gbm_hint_threads_shared_filters(self):
        cypher, params = _qltc.build_genes_by_metabolite_tcdb_family_hint(
            **_gbm_kw(gene_categories=["Transport"],
                      exclude_metabolite_ids=["kegg.compound:C00002"]))
        assert re.search(r"\w+\.id IN \$metabolite_ids", cypher)
        assert "$gene_categories" in cypher
        assert "$exclude_metabolite_ids" in cypher
        assert [_TC_ORG] in params.values()

    def test_mbg_hint_reports_genes_without_direct_edges(self):
        """Per requested gene with gate-passing edges but no direct edge:
        `walkable` False = every walk start is capped (superfamily call)."""
        cypher, params = _qltc.build_metabolites_by_gene_tcdb_family_hint(
            **_mbg_kw(metabolite_elements=["P"]))
        assert "AS tcdb_no_direct_genes" in cypher
        assert "walkable" in cypher
        assert "$locus_tags" in cypher
        assert params["metabolite_elements"] == ["P"]

    @staticmethod
    def _mbg_skipped_block(cypher):
        return cypher.split("AS skipped")[0].rsplit("CALL {", 1)[1]

    @pytest.mark.parametrize("mfilter", [
        {"metabolite_ids": ["kegg.compound:C00009"]},
        {"metabolite_elements": ["P"]},
        {"metabolite_pathway_ids": ["kegg.pathway:map00190"]},
    ])
    def test_mbg_skipped_scoped_to_metabolite_filters(self, mfilter):
        """backlog 2d.6: with a metabolite filter, a capped start is listed
        only when its descendant systems carry a matching metabolite the gene
        has no direct row for (same rule as the gbm hint)."""
        cypher, _ = _qltc.build_metabolites_by_gene_tcdb_family_hint(
            **_mbg_kw(**mfilter))
        block = self._mbg_skipped_block(cypher)
        assert "level_kind: 'tc_system'" in block
        assert re.search(r"\bm\.", block), block
        assert "gx.tcdb_gate = 'direct'" in block

    def test_mbg_no_direct_genes_carry_capped_flag(self):
        """backlog 2d.6: `capped` per no-direct gene (unscoped by metabolite
        filters) so the api warning does not depend on the scoped list."""
        cypher, _ = _qltc.build_metabolites_by_gene_tcdb_family_hint(
            **_mbg_kw(metabolite_ids=["kegg.compound:C00009"]))
        assert "capped: capped}" in cypher
        assert "AS capped" in cypher

    def test_mbg_skipped_unscoped_without_metabolite_filters(self):
        """No metabolite filter: every capped start of the input genes is
        listed (no substrate walk)."""
        cypher, _ = _qltc.build_metabolites_by_gene_tcdb_family_hint(
            **_mbg_kw())
        block = self._mbg_skipped_block(cypher)
        assert "tc_system" not in block


class TestTcdbCleanupReviewFixes:
    """Stage-3 code-review regressions (tcdb-cleanup-surface)."""

    # --- 1. summary arms dedupe on their own (transport-only, no UNION) ---
    @pytest.mark.parametrize("name,kw", [
        ("build_genes_by_metabolite_summary", _gbm_kw),
        ("build_metabolites_by_gene_summary", _mbg_kw),
        ("build_metabolites_by_gene_no_formula_count", _mbg_kw),
    ])
    @pytest.mark.parametrize("walk", [False, True])
    def test_transport_only_summary_arms_return_distinct(self, name, kw, walk):
        """A (gene, system, metabolite) triple with 2 direct edges must count
        once even when transport is the only arm (no UNION to collapse)."""
        cypher, _ = _tc_builder(name)(
            **kw(arms=("transport",), include_tcdb_family_substrates=walk))
        if not walk:
            assert "UNION" not in cypher
        returns = re.findall(r"RETURN\s+(DISTINCT\s+)?g, null AS r", cypher)
        assert returns and all(d for d in returns), returns
        assert len(returns) == (2 if walk else 1)

    # --- 2. include_weak_tcdb_hits sizes gated terms on gated genes ---
    # 2d.4 C6: the detail query no longer sizes (Query A's buckets are
    # already sized), so only the sizing builders are parametrized here.
    @pytest.mark.parametrize("builder_name", [
        "build_genes_by_ontology_per_term",
        "build_genes_by_ontology_per_gene",
    ])
    @pytest.mark.parametrize("kwargs", [
        _gbo_kw(), _gbo_kw(level=None, term_ids=["tcdb:3.A"]),
        _gbo_kw(informative_only=True),
    ])
    def test_weak_switch_sizes_on_gated_genes(self, builder_name, kwargs):
        """G4: the switch only adds rows -- a term with any gate-passing gene
        is sized on those genes for min/max_gene_set_size."""
        cypher, _ = _tc_builder(builder_name)(
            **kwargs, include_weak_tcdb_hits=True)
        assert re.search(
            r"collect\(DISTINCT CASE WHEN r\.tcdb_gate IN "
            r"\['direct', 'annotated'\] THEN g END\) AS gated_genes", cypher)
        assert ("CASE WHEN size(gated_genes) > 0 THEN size(gated_genes)"
                " ELSE size(term_genes) END AS set_size") in cypher
        assert "set_size >= $min_gene_set_size" in cypher
        assert "set_size <= $max_gene_set_size" in cypher
        assert "size(term_genes) >= $min_gene_set_size" not in cypher

    def test_default_sizing_unchanged(self):
        # 2d.4 C6: sizing lives in Query A (per-term), not the detail query.
        cypher, _ = _qltc.build_genes_by_ontology_per_term(**_gbo_kw())
        assert "gated_genes" not in cypher
        assert "size(term_genes) >= $min_gene_set_size" in cypher

    def test_weak_sizing_noop_on_ungated_ontology(self):
        kw = _gbo_kw(ontology="go_bp", level=3)
        assert (_qltc.build_genes_by_ontology_per_term(
            **kw, include_weak_tcdb_hits=True)
            == _qltc.build_genes_by_ontology_per_term(**kw))

    # --- 3. the hint returns example_genes ---
    @pytest.mark.parametrize("name,kw", _TC_HINT)
    def test_hint_returns_example_genes(self, name, kw):
        cypher, _ = _tc_builder(name)(**kw())
        assert ("collect(DISTINCT coalesce(g.gene_name, g.locus_tag))[0..8]"
                " AS example_genes") in cypher
        assert re.search(r"RETURN[\s\S]*\bexample_genes\b[\s\S]*$", cypher)

    # --- 4. walk starts / walkable need a non-empty substrate set ---
    def test_walk_start_requires_substrates(self):
        start = _qltc._tcdb_walk_start_where()
        assert "a.tcdb_substrate_count > 0" in start
        capped = _qltc._tcdb_walk_start_where(cap_op=">")
        assert "> 0" not in capped

    @pytest.mark.parametrize("name,kw", _TC_HINT + _TC_WALK)
    def test_walk_builders_require_substrates(self, name, kw):
        cypher, _ = _tc_builder(name)(**kw())
        assert "a.tcdb_substrate_count > 0" in cypher

    def test_mbg_walkable_requires_substrates(self):
        cypher, _ = _qltc.build_metabolites_by_gene_tcdb_family_hint(
            **_mbg_kw())
        walkable = cypher.split("AS walkable")[0].split("WITH g, EXISTS {")[1]
        assert "a.tcdb_substrate_count > 0" in walkable

    # --- 5. the back-compat alias is gone ---
    def test_deepest_attachment_alias_removed(self):
        assert not hasattr(_qltc, "TCDB_DEEPEST_ATTACHMENT_PREDICATE")
        assert _qltc.TCDB_DIRECT_GATE_PREDICATE == "gt.tcdb_gate = 'direct'"


class TestTcdbCleanupGeneOverview:
    """gene_overview: tcdb_assignment_count (KG precompute),
    tcdb_best_hit_identity (rank-1 best hit, NOT gated); evidence_sources /
    has_chemistry 'transport' follows the direct set."""

    def test_detail_projects_new_columns(self):
        cypher, _ = build_gene_overview(locus_tags=_TC_LOCI)
        assert "AS tcdb_assignment_count" in cypher
        assert "AS tcdb_best_hit_identity" in cypher
        for gone in ("tcdb_family_count", "tcdb_evidence_score_max",
                     "transport_substrate_resolution"):
            assert gone not in cypher, gone

    def test_best_hit_identity_reads_rank_one_best_hit_ungated(self):
        """Read from the rank-1 diamond_best_hit edge (pattern comprehension
        or OPTIONAL MATCH, `rank = 1` or `{rank: 1}`), with no gate on that
        edge: a below_gate (< 40%) hit is still reported."""
        cypher, _ = build_gene_overview(locus_tags=_TC_LOCI)
        assert "AS tcdb_best_hit_identity" in cypher
        m = re.search(r"diamond_best_hit", cypher)
        assert m, "best-hit identity must read the diamond_best_hit edge"
        window = cypher[max(0, m.start() - 160):m.end() + 160]
        assert re.search(r"\brank\s*(=|:)\s*1\b", window), window
        assert not re.search(r"tcdb_gate\s*(=|:|IN)", window), (
            "best-hit identity is not gated")
        assert ".identity" in cypher

    def test_evidence_sources_transport_arm_is_direct(self):
        cypher, params = build_gene_overview(locus_tags=_TC_LOCI)
        _assert_tcdb_gate_direct(cypher, params)
        assert not _GATE_ANNOTATED_RE.search(cypher)

    def test_has_chemistry_transport_arm_is_direct(self):
        cypher, params = build_gene_overview_summary(locus_tags=_TC_LOCI)
        _assert_tcdb_gate_direct(cypher, params)
        assert not _GATE_ANNOTATED_RE.search(cypher)

    def test_summary_has_tcdb_reads_assignment_count(self):
        cypher, _ = build_gene_overview_summary(locus_tags=_TC_LOCI)
        m = re.search(r"tcdb_assignment_count[^\n]*AS has_tcdb", cypher)
        assert m, "has_tcdb must read Gene.tcdb_assignment_count > 0"


# ===========================================================================
# TCDB display names + metabolite structure_kind (RED) —
# docs/tool-specs/tcdb-display-name-and-structure-kind.md (backlog 2c.20/2c.21)
#
# D1: every ontology-builder site that projects a term name goes through
# `_term_name_cypher(cfg, var)` → `coalesce(<var>.display_name, <var>.name)`
# for TCDB (the only ontology declaring `display_name_prop`), plain
# `<var>.name` elsewhere. Output column names are unchanged.
# D1 chemistry: `coalesce(tf.display_name, tf.name)` for tcdb_family_name.
# D2: gbm / mbg row builders project `m.structure_kind` as
# `metabolite_structure_kind` next to `metabolite_formula`.
# ===========================================================================

import multiomics_explorer.kg.queries_lib as _qldn


def _dn_coalesce_re(var: str) -> str:
    """Regex for `coalesce(<var>.display_name, <var>.name)`, whitespace-tolerant."""
    return (
        rf"coalesce\(\s*{var}\.display_name\s*,\s*{var}\.name\s*\)"
    )


def _dn_as(cypher: str, var: str, alias: str) -> bool:
    """`coalesce(<var>.display_name, <var>.name) AS <alias>`."""
    return re.search(_dn_coalesce_re(var) + rf"\s+AS\s+{alias}\b", cypher) is not None


def _dn_map(cypher: str, var: str, key: str) -> bool:
    """Map projection `<key>: coalesce(<var>.display_name, <var>.name)`."""
    return re.search(rf"\b{key}\s*:\s*" + _dn_coalesce_re(var), cypher) is not None


_DN_TCDB_TERM = "tcdb:3.A.1"
_DN_ORG = "Prochlorococcus MED4"


class TestTermNameCypherHelper:
    """D1: config key + `_term_name_cypher` helper."""

    def test_tcdb_declares_display_name_prop(self):
        assert _qldn.ONTOLOGY_CONFIG["tcdb"]["display_name_prop"] == "display_name"

    def test_only_tcdb_declares_display_name_prop(self):
        declaring = sorted(
            k for k, cfg in _qldn.ONTOLOGY_CONFIG.items()
            if cfg.get("display_name_prop")
        )
        assert declaring == ["tcdb"]

    def test_helper_tcdb_default_var(self):
        assert _qldn._term_name_cypher(_qldn.ONTOLOGY_CONFIG["tcdb"]) == (
            "coalesce(t.display_name, t.name)"
        )

    @pytest.mark.parametrize("var", ["t", "p", "c"])
    def test_helper_tcdb_custom_var(self, var):
        assert _qldn._term_name_cypher(_qldn.ONTOLOGY_CONFIG["tcdb"], var) == (
            f"coalesce({var}.display_name, {var}.name)"
        )

    @pytest.mark.parametrize("ontology", ["go_bp", "pfam", "kegg", "cazy"])
    def test_helper_non_tcdb_plain_name(self, ontology):
        cfg = _qldn.ONTOLOGY_CONFIG[ontology]
        assert _qldn._term_name_cypher(cfg) == "t.name"
        assert _qldn._term_name_cypher(cfg, "p") == "p.name"


class TestSearchOntologyTcdbDisplayName:
    """D1: search_ontology (browse + search) name column."""

    def test_tcdb_search_projects_display_name_as_name(self):
        cypher, _ = build_search_ontology(ontology="tcdb", search_text="ABC")
        assert _dn_as(cypher, "t", "name"), cypher
        assert "t.name AS name" not in cypher

    def test_tcdb_browse_projects_display_name_as_name(self):
        cypher, _ = build_search_ontology(ontology="tcdb", search_text=None)
        assert _dn_as(cypher, "t", "name"), cypher
        assert "t.name AS name" not in cypher

    def test_tcdb_browse_with_organism_projects_display_name(self):
        cypher, _ = build_search_ontology(
            ontology="tcdb", search_text=None, organism=_DN_ORG)
        assert _dn_as(cypher, "t", "name"), cypher

    @pytest.mark.parametrize("ontology", ["go_bp", "pfam"])
    @pytest.mark.parametrize("search_text", [None, "transport"])
    def test_non_tcdb_has_no_display_name(self, ontology, search_text):
        cypher, _ = build_search_ontology(
            ontology=ontology, search_text=search_text)
        assert "display_name" not in cypher
        assert "t.name AS name" in cypher


class TestGenesByOntologyDetailTcdbDisplayName:
    """D1: genes_by_ontology detail term_name."""

    def test_tcdb_term_name_is_display_name(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology="tcdb", organism=_DN_ORG, term_ids=[_DN_TCDB_TERM],
            level=None, min_gene_set_size=5, max_gene_set_size=500,
        ))
        assert _dn_as(cypher, "t", "term_name"), cypher
        assert "t.name AS term_name" not in cypher

    @pytest.mark.parametrize("ontology,term", [
        ("go_bp", "go:0006260"), ("pfam", "pfam:PF00005"),
    ])
    def test_non_tcdb_has_no_display_name(self, ontology, term):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_detail,
        )
        cypher, _ = build_genes_by_ontology_detail(**_detail_kw(
            ontology=ontology, organism=_DN_ORG, term_ids=[term],
            level=None, min_gene_set_size=5, max_gene_set_size=500,
        ))
        assert "display_name" not in cypher
        assert "t.name AS term_name" in cypher


class TestGenesByOntologyPerTermTcdbDisplayName:
    """D1: genes_by_ontology per-term envelope (and enrichment TERM2GENE)."""

    def test_tcdb_term_name_is_display_name(self):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_term,
        )
        cypher, _ = build_genes_by_ontology_per_term(
            ontology="tcdb", organism=_DN_ORG, level=1, term_ids=None,
            min_gene_set_size=5, max_gene_set_size=500,
        )
        assert _dn_as(cypher, "t", "term_name"), cypher
        assert "t.name AS term_name" not in cypher

    @pytest.mark.parametrize("ontology", ["go_bp", "pfam"])
    def test_non_tcdb_has_no_display_name(self, ontology):
        from multiomics_explorer.kg.queries_lib import (
            build_genes_by_ontology_per_term,
        )
        cypher, _ = build_genes_by_ontology_per_term(
            ontology=ontology, organism=_DN_ORG,
            level=1 if ontology == "go_bp" else None,
            term_ids=None if ontology == "go_bp" else ["pfam:PF00005"],
            min_gene_set_size=5, max_gene_set_size=500,
        )
        assert "display_name" not in cypher
        assert "t.name AS term_name" in cypher


class TestOntologyTermDetailsTcdbDisplayName:
    """D1: ontology_term_details name, parents[].name, children[].name."""

    def _cypher(self, **kw):
        kw.setdefault("term_ids", [_DN_TCDB_TERM, "go:0006979"])
        cypher, _ = _qldn.build_ontology_term_details(**kw)
        return cypher

    def test_name_column_uses_display_name(self):
        cypher = self._cypher()
        assert re.search(_dn_coalesce_re("t"), cypher), cypher
        assert re.search(r"\bAS name\b", cypher)
        assert "t.name AS name" not in cypher

    def test_parents_name_uses_display_name(self):
        cypher = self._cypher()
        assert re.search(_dn_coalesce_re("p"), cypher), cypher
        assert not re.search(r"\bname\s*:\s*p\.name\b", cypher)

    def test_children_name_uses_display_name(self):
        cypher = self._cypher()
        assert re.search(_dn_coalesce_re("c"), cypher), cypher
        assert not re.search(r"\bname\s*:\s*c\.name\b", cypher)

    def test_verbose_properties_keep_raw_props(self):
        cypher = self._cypher(verbose=True)
        assert "t{.*} AS properties" in cypher
        assert re.search(_dn_coalesce_re("t"), cypher)


class TestGeneOntologyTermsTcdbDisplayName:
    """D1: gene_ontology_terms leaf + rollup term_name."""

    @pytest.mark.parametrize("mode,level", [("leaf", None), ("rollup", 1)])
    def test_tcdb_term_name_is_display_name(self, mode, level):
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0010"], ontology="tcdb", organism_name=_DN_ORG,
            mode=mode, level=level,
        )
        assert _dn_as(cypher, "t", "term_name"), cypher
        assert "t.name AS term_name" not in cypher

    @pytest.mark.parametrize("ontology,mode", [
        ("go_bp", "leaf"), ("go_bp", "rollup"), ("pfam", "leaf"),
    ])
    def test_non_tcdb_has_no_display_name(self, ontology, mode):
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["PMM0010"], ontology=ontology, organism_name=_DN_ORG,
            mode=mode, level=1 if mode == "rollup" else None,
        )
        assert "display_name" not in cypher
        assert "t.name AS term_name" in cypher


class TestGeneOntologyTermsSummaryTcdbDisplayName:
    """D1: gene_ontology_terms summary `by_term` name (leaf + rollup)."""

    @pytest.mark.parametrize("mode,level", [("leaf", None), ("rollup", 1)])
    def test_tcdb_by_term_name_is_display_name(self, mode, level):
        cypher, _ = build_gene_ontology_terms_summary(
            locus_tags=["PMM0010"], ontology="tcdb", organism_name=_DN_ORG,
            mode=mode, level=level,
        )
        assert _dn_map(cypher, "t", "name"), cypher
        assert _dn_as(cypher, "t", "tname"), cypher
        assert not re.search(r"\bname\s*:\s*t\.name\b", cypher)
        assert "t.name AS tname" not in cypher

    @pytest.mark.parametrize("ontology", ["go_bp", "pfam"])
    def test_non_tcdb_has_no_display_name(self, ontology):
        cypher, _ = build_gene_ontology_terms_summary(
            locus_tags=["PMM0010"], ontology=ontology, organism_name=_DN_ORG,
        )
        assert "display_name" not in cypher
        assert "t.name AS tname" in cypher


class TestOntologyLandscapeTcdbDisplayName:
    """D1: ontology_landscape verbose example-term names."""

    def test_tcdb_example_terms_use_display_name(self):
        cypher, _ = build_ontology_landscape(
            ontology="tcdb", organism_name=_DN_ORG, verbose=True)
        assert "example_terms" in cypher
        assert _dn_map(cypher, "t", "name"), cypher
        assert not re.search(r"\bname\s*:\s*t\.name\b", cypher)

    @pytest.mark.parametrize("ontology", ["go_bp", "pfam"])
    def test_non_tcdb_has_no_display_name(self, ontology):
        cypher, _ = build_ontology_landscape(
            ontology=ontology, organism_name=_DN_ORG, verbose=True)
        assert "display_name" not in cypher
        assert re.search(r"\bname\s*:\s*t\.name\b", cypher)


# --- chemistry: tcdb_family_name (D1) + metabolite_structure_kind (D2) ------

_DN_METS = ["kegg.compound:C00086"]
_DN_LOCI = ["PMM0974"]

_DN_GBM_ROW_BUILDERS = [
    "build_genes_by_metabolite_metabolism",
    "build_genes_by_metabolite_transport",
    "build_genes_by_metabolite_tcdb_family",
    "build_genes_by_metabolite_go_transport",
]
_DN_MBG_ROW_BUILDERS = [
    "build_metabolites_by_gene_metabolism",
    "build_metabolites_by_gene_transport",
    "build_metabolites_by_gene_tcdb_family",
    "build_metabolites_by_gene_go_transport",
]
_DN_TCDB_ROW_BUILDERS = [
    "build_genes_by_metabolite_transport",
    "build_genes_by_metabolite_tcdb_family",
    "build_metabolites_by_gene_transport",
    "build_metabolites_by_gene_tcdb_family",
]
_DN_ALL_ARMS = ("metabolism", "transport", "go_transport")


def _dn_chem(name: str, **kw):
    fn = getattr(_qldn, name)
    if "genes_by_metabolite" in name:
        kw.setdefault("metabolite_ids", list(_DN_METS))
    else:
        kw.setdefault("locus_tags", list(_DN_LOCI))
    kw.setdefault("organism_names", [_DN_ORG])
    cypher, _ = fn(**kw)
    return cypher


def _dn_summary(name: str):
    return _dn_chem(
        name, arms=_DN_ALL_ARMS, include_tcdb_family_substrates=True)


class TestChemistryTcdbFamilyDisplayName:
    """D1 chemistry: tcdb_family_name reads display_name."""

    @pytest.mark.parametrize("name", _DN_TCDB_ROW_BUILDERS)
    @pytest.mark.parametrize("verbose", [False, True])
    def test_row_builder_tcdb_family_name(self, name, verbose):
        cypher = _dn_chem(name, verbose=verbose)
        assert _dn_as(cypher, "tf", "tcdb_family_name"), cypher
        assert "tf.name AS tcdb_family_name" not in cypher

    @pytest.mark.parametrize("name", [
        "build_genes_by_metabolite_summary",
        "build_metabolites_by_gene_summary",
    ])
    def test_summary_row_map_tcdb_family_name(self, name):
        cypher = _dn_summary(name)
        assert _dn_map(cypher, "tf", "tcdb_family_name"), cypher
        assert not re.search(r"tcdb_family_name\s*:\s*tf\.name\b", cypher)

    @pytest.mark.parametrize(
        "name", _DN_GBM_ROW_BUILDERS + _DN_MBG_ROW_BUILDERS + [
            "build_genes_by_metabolite_summary",
            "build_metabolites_by_gene_summary",
        ])
    def test_no_bare_tf_name_as_tcdb_family_name(self, name):
        if name.endswith("_summary"):
            cypher = _dn_summary(name)
        else:
            cypher = _dn_chem(name)
        assert "tf.name AS tcdb_family_name" not in cypher
        assert not re.search(r"tcdb_family_name\s*:\s*tf\.name\b", cypher)


class TestChemistryMetaboliteStructureKind:
    """D2: metabolite_structure_kind on every gbm / mbg row builder."""

    @pytest.mark.parametrize("name", _DN_GBM_ROW_BUILDERS + _DN_MBG_ROW_BUILDERS)
    @pytest.mark.parametrize("verbose", [False, True])
    def test_row_builder_projects_structure_kind(self, name, verbose):
        cypher = _dn_chem(name, verbose=verbose)
        assert "metabolite_formula" in cypher
        assert re.search(
            r"m\.structure_kind\s+AS\s+metabolite_structure_kind\b", cypher
        ), cypher

    @pytest.mark.parametrize("name", _DN_GBM_ROW_BUILDERS + _DN_MBG_ROW_BUILDERS)
    def test_structure_kind_follows_chebi_id(self, name):
        cypher = _dn_chem(name)
        chebi = cypher.index("AS metabolite_chebi_id")
        sk = cypher.index("AS metabolite_structure_kind")
        assert sk > chebi

    @pytest.mark.parametrize("name", [
        "build_genes_by_metabolite_summary",
        "build_metabolites_by_gene_summary",
    ])
    def test_summary_row_map_projects_structure_kind(self, name):
        cypher = _dn_summary(name)
        assert "metabolite_formula: m.formula" in cypher
        assert re.search(
            r"metabolite_structure_kind\s*:\s*m\.structure_kind\b", cypher
        ), cypher



# ===========================================================================
# Release prep (RED) —
# docs/tool-specs/release-prep-transport-reach-and-alpha6-cleanup.md
#
# 2c.5  list_metabolites: organism_names + evidence_sources together → an
#       edge-scoped EXISTS over (o:OrganismTaxon)-[r:Organism_has_metabolite]->(m)
#       on r.evidence_sources ∈ $edge_sources (metabolism→metabolism,
#       transport→transport, metabolomics→measured), OR'd with
#       m.go_transport_organism_names only when $want_go. Either filter alone
#       is unchanged. top_organisms counts by matching-route edges when
#       evidence_sources is set.
# 2c.19 gene_overview: the TCDB transport EXISTS (evidence_sources detail +
#       has_chemistry summary) traverses both TCDB substrate rels to
#       (:Metabolite|ChemicalRole); the metabolomics EXISTS stays
#       metabolite-only.
# ===========================================================================

from multiomics_explorer.kg import queries_lib as _qlrp

_RP_MED4_LC = ["prochlorococcus med4"]
_RP_TCDB_ROLE_RELS = (
    "Tcdb_family_transports_metabolite|Tcdb_family_transports_chemical_role"
)
_RP_MET_OR_ROLE_RE = re.compile(r"\(\w*:Metabolite\|ChemicalRole\)")


def _rp_where(**kw):
    return _qlrp._list_metabolites_where(**kw)


class TestListMetabolitesWhereRouteScopedOrganism:
    """2c.5 — `_list_metabolites_where` with both organism + evidence."""

    def test_both_filters_use_edge_scoped_exists(self):
        where, params = _rp_where(
            organism_names_lc=_RP_MED4_LC, evidence_sources=["transport"])
        assert "Organism_has_metabolite" in where
        assert re.search(
            r"\(o:OrganismTaxon\)-\[r:Organism_has_metabolite\]->\(m\)", where
        ), where
        assert "r.evidence_sources" in where
        assert "$edge_sources" in where
        assert "$organism_names_lc" in where
        assert params["organism_names_lc"] == _RP_MED4_LC

    def test_both_filters_drop_metabolite_level_conditions(self):
        """The old any-route organism condition (m.organism_names) and the
        metabolite-level evidence condition (m.evidence_sources) must NOT
        apply — combining them is the 2c.5 bug."""
        where, _ = _rp_where(
            organism_names_lc=_RP_MED4_LC, evidence_sources=["transport"])
        assert "m.organism_names" not in where
        assert "m.evidence_sources" not in where

    def test_transport_maps_to_transport_edge_source(self):
        _, params = _rp_where(
            organism_names_lc=_RP_MED4_LC, evidence_sources=["transport"])
        assert list(params["edge_sources"]) == ["transport"]
        assert params["want_go"] is False

    def test_route_map_metabolomics_is_measured(self):
        _, params = _rp_where(
            organism_names_lc=_RP_MED4_LC,
            evidence_sources=["metabolism", "transport", "metabolomics"])
        assert set(params["edge_sources"]) == {
            "metabolism", "transport", "measured"}
        assert "metabolomics" not in params["edge_sources"]
        assert params["want_go"] is False

    def test_go_transport_only_sets_want_go(self):
        where, params = _rp_where(
            organism_names_lc=_RP_MED4_LC, evidence_sources=["go_transport"])
        assert params["want_go"] is True
        assert list(params["edge_sources"]) == []
        assert "$want_go" in where
        assert "m.go_transport_organism_names" in where

    def test_transport_plus_go_transport(self):
        where, params = _rp_where(
            organism_names_lc=_RP_MED4_LC,
            evidence_sources=["transport", "go_transport"])
        assert list(params["edge_sources"]) == ["transport"]
        assert params["want_go"] is True
        assert "Organism_has_metabolite" in where
        assert "m.go_transport_organism_names" in where

    def test_organism_only_unchanged(self):
        where, params = _rp_where(organism_names_lc=_RP_MED4_LC)
        assert "Organism_has_metabolite" not in where
        assert "m.organism_names" in where
        assert "m.go_transport_organism_names" in where
        assert "edge_sources" not in params
        assert "want_go" not in params

    def test_evidence_only_unchanged(self):
        where, params = _rp_where(evidence_sources=["transport"])
        assert "Organism_has_metabolite" not in where
        assert "m.evidence_sources" in where
        assert params["evidence_sources"] == ["transport"]

    def test_both_filters_compose_with_other_filters(self):
        where, params = _rp_where(
            organism_names_lc=_RP_MED4_LC, evidence_sources=["transport"],
            elements=["N"])
        assert "Organism_has_metabolite" in where
        assert "$elements" in where
        assert params["elements"] == ["N"]


class TestBuildListMetabolitesRouteScopedOrganism:
    """2c.5 — the three builders sharing `_list_metabolites_where`."""

    @pytest.mark.parametrize("search_text", [None, "glucose"])
    def test_detail_both_filters_edge_scoped(self, search_text):
        cypher, params = _qlrp.build_list_metabolites(
            search_text=search_text, organism_names_lc=_RP_MED4_LC,
            evidence_sources=["transport"])
        assert "Organism_has_metabolite" in cypher
        assert "$edge_sources" in cypher
        assert list(params["edge_sources"]) == ["transport"]
        assert params["want_go"] is False

    def test_detail_organism_only_has_no_edge_traversal(self):
        cypher, params = _qlrp.build_list_metabolites(
            organism_names_lc=_RP_MED4_LC)
        assert "Organism_has_metabolite" not in cypher
        assert "edge_sources" not in params

    def test_no_formula_count_both_filters_edge_scoped(self):
        cypher, params = _qlrp.build_list_metabolites_no_formula_count(
            organism_names_lc=_RP_MED4_LC, evidence_sources=["transport"],
            elements=["N"])
        assert "Organism_has_metabolite" in cypher
        assert list(params["edge_sources"]) == ["transport"]

    def test_no_formula_count_organism_only_unchanged(self):
        cypher, _ = _qlrp.build_list_metabolites_no_formula_count(
            organism_names_lc=_RP_MED4_LC, elements=["N"])
        assert "Organism_has_metabolite" not in cypher

    @pytest.mark.parametrize("search_text", [None, "glucose"])
    def test_summary_both_filters_edge_scoped(self, search_text):
        cypher, params = _qlrp.build_list_metabolites_summary(
            search_text=search_text, organism_names_lc=_RP_MED4_LC,
            evidence_sources=["transport"])
        assert "Organism_has_metabolite" in cypher
        assert "r.evidence_sources" in cypher
        assert list(params["edge_sources"]) == ["transport"]


class TestBuildListMetabolitesSummaryRouteScopedTopOrganisms:
    """2c.5 — top_organisms counts by the listed routes when
    evidence_sources is set (with or without an organism filter)."""

    @pytest.mark.parametrize("search_text", [None, "glucose"])
    def test_evidence_sources_scopes_top_organisms(self, search_text):
        cypher, params = _qlrp.build_list_metabolites_summary(
            search_text=search_text, evidence_sources=["transport"])
        assert "Organism_has_metabolite" in cypher
        assert "r.evidence_sources" in cypher
        assert list(params["edge_sources"]) == ["transport"]
        assert params["want_go"] is False

    def test_evidence_sources_alone_keeps_metabolite_level_filter(self):
        """The WHERE (catalogue sense) is unchanged when no organism is
        given: matching still reads m.evidence_sources."""
        cypher, _ = _qlrp.build_list_metabolites_summary(
            evidence_sources=["transport"])
        assert "m.evidence_sources" in cypher

    def test_go_transport_top_organisms_includes_go_names(self):
        cypher, params = _qlrp.build_list_metabolites_summary(
            evidence_sources=["go_transport"])
        assert params["want_go"] is True
        assert "m.go_transport_organism_names" in cypher

    def test_metabolomics_maps_to_measured_in_summary(self):
        _, params = _qlrp.build_list_metabolites_summary(
            evidence_sources=["metabolomics"])
        assert list(params["edge_sources"]) == ["measured"]

    @pytest.mark.parametrize("search_text", [None, "glucose"])
    def test_no_evidence_sources_top_organisms_unchanged(self, search_text):
        cypher, params = _qlrp.build_list_metabolites_summary(
            search_text=search_text, organism_names_lc=_RP_MED4_LC)
        assert "Organism_has_metabolite" not in cypher
        assert "r.evidence_sources" not in cypher
        assert "edge_sources" not in params

    def test_unfiltered_summary_unchanged(self):
        cypher, params = _qlrp.build_list_metabolites_summary()
        assert "Organism_has_metabolite" not in cypher
        assert "edge_sources" not in params


def _rp_transport_segment(cypher: str) -> str:
    """The gene_overview detail CASE block that yields ['transport']."""
    end = cypher.index("THEN ['transport']")
    start = cypher.rindex("THEN ['metabolism']", 0, end)
    return cypher[start:end]


def _rp_metabolomics_segment(cypher: str) -> str:
    end = cypher.index("THEN ['metabolomics']")
    start = cypher.index("THEN ['transport']")
    return cypher[start:end]


def _rp_has_chemistry_tcdb_segment(cypher: str) -> str:
    """The has_chemistry TCDB EXISTS text in the gene_overview summary."""
    end = cypher.index("AS has_chemistry")
    start = cypher.rindex("Gene_has_tcdb_family", 0, end)
    seg_end = cypher.index("}", start)
    return cypher[start:seg_end]


class TestBuildGeneOverviewTcdbRoleSubstrates:
    """2c.19 — role-only TCDB systems count as `transport` chemistry."""

    def test_detail_transport_exists_traverses_role_rel(self):
        cypher, _ = build_gene_overview(locus_tags=["SynWH7803_0604"])
        seg = _rp_transport_segment(cypher)
        assert _RP_TCDB_ROLE_RELS in seg, seg
        assert _RP_MET_OR_ROLE_RE.search(seg), seg

    def test_detail_transport_exists_still_direct_gate(self):
        cypher, _ = build_gene_overview(locus_tags=["SynWH7803_0604"])
        seg = _rp_transport_segment(cypher)
        assert _qlrp.TCDB_DIRECT_GATE_PREDICATE in seg, seg

    def test_detail_metabolomics_exists_stays_metabolite_only(self):
        cypher, _ = build_gene_overview(locus_tags=["SynWH7803_0604"])
        seg = _rp_metabolomics_segment(cypher)
        assert "ChemicalRole" not in seg, seg
        assert "Tcdb_family_transports_chemical_role" not in seg, seg
        assert "measured_assay_count" in seg

    def test_summary_has_chemistry_traverses_role_rel(self):
        cypher, _ = build_gene_overview_summary(locus_tags=["SynWH7803_0604"])
        seg = _rp_has_chemistry_tcdb_segment(cypher)
        assert _RP_TCDB_ROLE_RELS in seg, seg
        assert _RP_MET_OR_ROLE_RE.search(seg), seg



# ---------------------------------------------------------------------------
# 2d.7a — relax single-organism gates on locus-tag tools (RED).
# Spec: docs/tool-specs/2d7-single-organism-gates.md ("Per tool" +
# "Degenerate inputs" Cypher guards). `MATCH (g:Gene {organism_name: $org})`
# becomes `MATCH (g:Gene)` + `AND ($org IS NULL OR g.organism_name = $org)` on
# the existing `WHERE g.locus_tag IN $locus_tags`, in both GO-terms builders,
# every branch. `$org` always present in params (None when unscoped).
# ---------------------------------------------------------------------------

from multiomics_explorer.kg import queries_lib as _ql2d7

_2D7_ORG = "Prochlorococcus MED4"

# (ontology, mode, extra kwargs). Covers every bind branch of both builders:
# bridge (brite), flat (cog_category, subcellular_localization), pfam
# (cross-label parent), hierarchical (go_bp, kegg, cyanorak_role), the
# facet ontologies (brite `tree`, interpro `interpro_type`), the gated /
# rank_order ontology (tcdb, with and without the weak switch) and a trust
# filter on the bind WHERE (`trust_and` is spliced after the locus-tag
# predicate).
_2D7_BRANCHES = [
    ("go_bp", "leaf", {}),
    ("go_bp", "rollup", {"level": 2}),
    ("go_bp", "leaf", {"evidence": ["curated"]}),
    ("go_bp", "rollup", {"level": 2, "evidence": ["curated"]}),
    ("kegg", "leaf", {}),
    ("kegg", "rollup", {"level": 1}),
    ("cyanorak_role", "leaf", {}),
    ("cyanorak_role", "rollup", {"level": 1}),
    ("cog_category", "leaf", {}),
    ("cog_category", "rollup", {"level": 0}),
    ("subcellular_localization", "leaf", {}),
    ("subcellular_localization", "rollup", {"level": 0}),
    ("pfam", "leaf", {}),
    ("pfam", "rollup", {"level": 0}),
    ("brite", "leaf", {}),
    ("brite", "leaf", {"tree": "transporters"}),
    ("brite", "rollup", {"level": 1}),
    ("brite", "rollup", {"level": 1, "tree": "transporters"}),
    ("interpro", "leaf", {"interpro_type": "DOMAIN"}),
    ("interpro", "rollup", {"level": 0, "interpro_type": "DOMAIN"}),
    ("tcdb", "leaf", {}),
    ("tcdb", "rollup", {"level": 2}),
    ("tcdb", "leaf", {"include_weak_tcdb_hits": True}),
    ("tcdb", "rollup", {"level": 2, "include_weak_tcdb_hits": True}),
    ("tcdb", "leaf", {"max_tier": 2}),
    ("tcdb", "rollup", {"level": 2, "max_tier": 2}),
]


def _2d7_ids():
    out = []
    for o, m, kw in _2D7_BRANCHES:
        extra = sorted(k for k in kw if k != "level")
        out.append("-".join([o, m, *extra]))
    return out


def _2d7_build(which, ontology, mode, extra, organism_name, verbose=False):
    if which == "detail":
        return _ql2d7.build_gene_ontology_terms(
            locus_tags=["PMM0001", "PMT0419"], ontology=ontology,
            organism_name=organism_name, mode=mode, verbose=verbose, **extra,
        )
    return _ql2d7.build_gene_ontology_terms_summary(
        locus_tags=["PMM0001", "PMT0419"], ontology=ontology,
        organism_name=organism_name, mode=mode, **extra,
    )


# The gene MATCH line, then the WHERE line that must open with the locus-tag
# predicate and carry the parenthesised org guard on the SAME clause.
_2D7_GENE_MATCH_RE = re.compile(
    r"MATCH \(g:Gene\)[^\n]*\nWHERE g\.locus_tag IN \$locus_tags([^\n]*)"
)
_2D7_ORG_GUARD = "($org IS NULL OR g.organism_name = $org)"


class TestBuildGeneOntologyTermsOrganismOptional:
    """2d.7a: GO-terms builders run with or without an organism scope."""

    @pytest.mark.parametrize("which", ["detail", "summary"])
    @pytest.mark.parametrize("organism_name", [None, _2D7_ORG])
    @pytest.mark.parametrize("ontology,mode,extra", _2D7_BRANCHES, ids=_2d7_ids())
    def test_no_inline_organism_map(self, which, organism_name, ontology, mode, extra):
        cypher, _ = _2d7_build(which, ontology, mode, extra, organism_name)
        assert "{organism_name: $org}" not in cypher, cypher
        assert "MATCH (g:Gene {" not in cypher, cypher

    @pytest.mark.parametrize("which", ["detail", "summary"])
    @pytest.mark.parametrize("organism_name", [None, _2D7_ORG])
    @pytest.mark.parametrize("ontology,mode,extra", _2D7_BRANCHES, ids=_2d7_ids())
    def test_every_gene_match_bound_by_tags_and_org_guard(
        self, which, organism_name, ontology, mode, extra,
    ):
        cypher, _ = _2d7_build(which, ontology, mode, extra, organism_name)
        n_gene_matches = cypher.count("MATCH (g:Gene")
        assert n_gene_matches >= 1, cypher
        clauses = _2D7_GENE_MATCH_RE.findall(cypher)
        # Every `MATCH (g:Gene` is bare `(g:Gene)` and is immediately followed
        # by a WHERE opening with the locus-tag predicate ...
        assert len(clauses) == n_gene_matches, cypher
        # ... whose same clause carries the parenthesised org guard (parens
        # matter: an unparenthesised OR would swallow the trust AND-chain).
        for rest in clauses:
            assert _2D7_ORG_GUARD in rest, cypher

    @pytest.mark.parametrize("which", ["detail", "summary"])
    @pytest.mark.parametrize("ontology,mode,extra", _2D7_BRANCHES, ids=_2d7_ids())
    def test_org_guard_follows_locus_tag_predicate(self, which, ontology, mode, extra):
        """`g.locus_tag IN $locus_tags` stays the FIRST predicate, so a null
        `$org` can never widen the query beyond the tag list."""
        cypher, _ = _2d7_build(which, ontology, mode, extra, None)
        guarded = [ln for ln in cypher.splitlines() if _2D7_ORG_GUARD in ln]
        assert guarded, cypher
        for line in guarded:
            assert line.startswith(
                "WHERE g.locus_tag IN $locus_tags AND " + _2D7_ORG_GUARD
            ), line

    @pytest.mark.parametrize("which", ["detail", "summary"])
    @pytest.mark.parametrize("ontology,mode,extra", _2D7_BRANCHES, ids=_2d7_ids())
    def test_org_param_none_when_unscoped(self, which, ontology, mode, extra):
        _, params = _2d7_build(which, ontology, mode, extra, None)
        assert "org" in params
        assert params["org"] is None
        assert params["locus_tags"] == ["PMM0001", "PMT0419"]

    @pytest.mark.parametrize("which", ["detail", "summary"])
    @pytest.mark.parametrize("ontology,mode,extra", _2D7_BRANCHES, ids=_2d7_ids())
    def test_org_param_set_when_scoped(self, which, ontology, mode, extra):
        _, params = _2d7_build(which, ontology, mode, extra, _2D7_ORG)
        assert params["org"] == _2D7_ORG

    @pytest.mark.parametrize("ontology,mode,extra", _2D7_BRANCHES, ids=_2d7_ids())
    def test_detail_verbose_branch_also_guarded(self, ontology, mode, extra):
        """Verbose rollup takes the best-edge rebind on hierarchical
        ontologies — the rebind must not add an unguarded gene MATCH."""
        cypher, _ = _2d7_build("detail", ontology, mode, extra, None, verbose=True)
        assert "{organism_name: $org}" not in cypher
        n = cypher.count("MATCH (g:Gene")
        assert n >= 1
        assert len(_2D7_GENE_MATCH_RE.findall(cypher)) == n, cypher
        assert "g.organism_name AS organism_name" in cypher


class TestGeneOntologyTermsGeneMatchGuard:
    """Generic guard (spec "Degenerate inputs"): in both GO-terms builders,
    every gene MATCH carries `g.locus_tag IN $locus_tags` — over EVERY
    registered ontology, both modes, both scopes."""

    @staticmethod
    def _cases():
        out = []
        for ont in _ql2d7.ONTOLOGY_CONFIG:
            facet = {"interpro_type": "DOMAIN"} if ont == "interpro" else {}
            out.append((ont, "leaf", facet))
            out.append((ont, "rollup", {"level": 1, **facet}))
        return out

    @pytest.mark.parametrize("which", ["detail", "summary"])
    @pytest.mark.parametrize("organism_name", [None, _2D7_ORG])
    def test_gene_match_count_equals_locus_tag_predicate_count(
        self, which, organism_name,
    ):
        for ont, mode, extra in self._cases():
            for verbose in ([False, True] if which == "detail" else [False]):
                cypher, params = _2d7_build(
                    which, ont, mode, extra, organism_name, verbose=verbose,
                )
                n_match = cypher.count("MATCH (g:Gene")
                n_pred = cypher.count("g.locus_tag IN $locus_tags")
                assert n_match >= 1, (ont, mode)
                assert n_match == n_pred, (ont, mode, verbose, cypher)
                assert _2D7_ORG_GUARD in cypher, (ont, mode, verbose)
                assert "{organism_name: $org}" not in cypher, (ont, mode)
                assert "org" in params and params["org"] == organism_name


class TestBuildGeneClustersByGeneOrganismColumn:
    """2d.7a: verbose row column `organism_name` + `by_organism` summary."""

    def test_verbose_adds_organism_name(self):
        cypher, _ = _ql2d7.build_gene_clusters_by_gene(
            locus_tags=["PMM0370"], verbose=True,
        )
        assert "g.organism_name AS organism_name" in cypher

    def test_compact_has_no_organism_name(self):
        cypher, _ = _ql2d7.build_gene_clusters_by_gene(
            locus_tags=["PMM0370"], verbose=False,
        )
        assert "AS organism_name" not in cypher

    def test_summary_returns_by_organism(self):
        """by_organism (rows per organism) comes from the summary query, so
        summary=True carries it; APOC frequencies over g.organism_name like
        the sibling by_* rollups (`[{item, count}]`, renamed api-side)."""
        cypher, _ = _ql2d7.build_gene_clusters_by_gene_summary(
            locus_tags=["PMM0370", "PMT0856"],
        )
        assert "AS by_organism" in cypher
        assert "g.organism_name" in cypher

    def test_no_organism_filter_added(self):
        cypher, params = _ql2d7.build_gene_clusters_by_gene(
            locus_tags=["PMM0370"], verbose=True,
        )
        assert "$org" not in cypher
        assert "org" not in params


class TestBuildGeneDerivedMetricsOrganismColumn:
    """2d.7a: verbose row column `organism_name` + `by_organism` summary."""

    def test_verbose_adds_organism_name(self):
        cypher, _ = _ql2d7.build_gene_derived_metrics(
            locus_tags=["PMM1714"], verbose=True,
        )
        assert "g.organism_name AS organism_name" in cypher

    def test_compact_has_no_organism_name(self):
        cypher, _ = _ql2d7.build_gene_derived_metrics(
            locus_tags=["PMM1714"], verbose=False,
        )
        assert "AS organism_name" not in cypher

    def test_summary_returns_by_organism(self):
        cypher, _ = _ql2d7.build_gene_derived_metrics_summary(
            locus_tags=["PMM1714", "PMT0419"],
        )
        assert "AS by_organism" in cypher
        assert "g.organism_name" in cypher

    def test_no_organism_filter_added(self):
        cypher, params = _ql2d7.build_gene_derived_metrics(
            locus_tags=["PMM1714"], verbose=True,
        )
        assert "$org" not in cypher
        assert "org" not in params


# ===========================================================================
# 2d.4 — genes_by_ontology across organisms + bucket paging (Stage 1 RED).
# Spec: docs/tool-specs/2d4-genes-by-ontology-cross-organism.md (C1-C6).
#
# Builder kwarg names (pinned here for the implementers):
#   * `_genes_by_ontology_match_stage(organisms=...)`: str | list[str] | None
#     (the spec's C1 name).
#   * `build_genes_by_ontology_{per_term,per_gene,trust_rollups}(organism=...)`:
#     same three forms, forwarded to the match stage.
#   * `build_genes_by_ontology_trust_rollups(buckets=...)`: list of
#     {organism_name, term_id} (Query A's surviving buckets); turned into the
#     `$bucket_set` map {"<org>|<term_id>": True} only when size bounds are
#     active (min_gene_set_size > 1 or max_gene_set_size is not None).
#   * `build_genes_by_ontology_detail(buckets=..., level=..., offset=,
#     limit=, ...)`: no `organism`, `term_ids` or size bounds; the page's
#     distinct organisms -> `$orgs`, distinct term_ids -> `$term_ids`,
#     "<org>|<term_id>" keys -> `$bucket_keys`.
# ===========================================================================

from multiomics_explorer.kg import queries_lib as _ql2d4

_2D4_MED4 = "Prochlorococcus MED4"
_2D4_EZ55 = "Alteromonas macleodii EZ55"
_2D4_ORGS = [_2D4_MED4, _2D4_EZ55]

_2D4_REBIND = [
    o for o in ONTOLOGY_CONFIG
    if _ql2d4._uses_best_edge_rebind(o, False, force_trust_axes=True)
]
_2D4_FLAT = [o for o in ONTOLOGY_CONFIG if o not in _2D4_REBIND]
_2D4_FACET = {"brite": {"tree": "transporters"},
              "interpro": {"interpro_type": "FAMILY"}}

# (case id, match-stage kwargs) covering every head branch: hierarchical
# walk-down (term_ids), walk-up (level), Mode 3, pfam dual-label walk-down,
# pfam walk-up, BRITE bridge, flat level, flat term_ids, TCDB gated, TCDB
# weak sizing, trust-filtered, informative_only, InterPro facet.
_2D4_BRANCHES = [
    ("go_bp_term_ids", dict(ontology="go_bp", level=None,
                            term_ids=["go:0006260"])),
    ("go_bp_level", dict(ontology="go_bp", level=3, term_ids=None)),
    ("kegg_mode3", dict(ontology="kegg", level=2,
                        term_ids=["kegg.pathway:ko00195"])),
    ("pfam_term_ids", dict(ontology="pfam", level=None,
                           term_ids=["pfam:PF00005"])),
    ("pfam_level", dict(ontology="pfam", level=0, term_ids=None)),
    ("brite_level", dict(ontology="brite", level=1, term_ids=None,
                         tree="transporters")),
    ("cog_level", dict(ontology="cog_category", level=0, term_ids=None)),
    ("psortb_term_ids", dict(ontology="subcellular_localization", level=None,
                             term_ids=["psortb_OuterMembrane"])),
    ("tcdb_level", dict(ontology="tcdb", level=1, term_ids=None)),
    ("tcdb_weak", dict(ontology="tcdb", level=1, term_ids=None,
                       include_weak_tcdb_hits=True)),
    ("tcdb_weak_informative", dict(ontology="tcdb", level=1, term_ids=None,
                                   include_weak_tcdb_hits=True,
                                   informative_only=True)),
    ("go_bp_evidence", dict(ontology="go_bp", level=1, term_ids=None,
                            evidence=["curated"])),
    ("interpro_term_ids", dict(ontology="interpro", level=None,
                               term_ids=["interpro:IPR063966"],
                               interpro_type="FAMILY")),
]
_2D4_BRANCH_IDS = [c[0] for c in _2D4_BRANCHES]
_2D4_BRANCH_KW = [c[1] for c in _2D4_BRANCHES]

_2D4_GROUPING = (
    "WITH t, g.organism_name AS org, collect(DISTINCT g) AS term_genes")


def _2d4_stage(kw, organisms):
    return _ql2d4._genes_by_ontology_match_stage(organisms=organisms, **kw)


class TestGbo2d4OrganismScopeC1:
    """C1: str unchanged; list -> `(g:Gene)` + `g.organism_name IN $orgs` in
    the gene->leaf WHERE; None -> `(g:Gene)`, no predicate."""

    @pytest.mark.parametrize("kw", _2D4_BRANCH_KW, ids=_2D4_BRANCH_IDS)
    def test_str_scope_is_the_single_organism_property_map(self, kw):
        cypher, params = _2d4_stage(kw, _2D4_MED4)
        assert "(g:Gene {organism_name: $org})" in cypher
        assert params["org"] == _2D4_MED4
        assert "orgs" not in params
        assert "$orgs" not in cypher

    @pytest.mark.parametrize("kw", _2D4_BRANCH_KW, ids=_2D4_BRANCH_IDS)
    def test_list_scope_uses_in_orgs(self, kw):
        cypher, params = _2d4_stage(kw, list(_2D4_ORGS))
        assert "{organism_name: $org}" not in cypher
        assert not re.search(r"\$org\b", cypher), cypher
        assert "(g:Gene)" in cypher
        assert "g.organism_name IN $orgs" in cypher
        assert params["orgs"] == _2D4_ORGS
        assert "org" not in params

    @pytest.mark.parametrize("kw", _2D4_BRANCH_KW, ids=_2D4_BRANCH_IDS)
    def test_list_predicate_binds_after_gene_match_before_collapse(self, kw):
        cypher, _ = _2d4_stage(kw, list(_2D4_ORGS))
        pred = cypher.index("g.organism_name IN $orgs")
        assert cypher.index("(g:Gene") < pred, cypher
        assert pred < cypher.index("collect(DISTINCT g)"), cypher

    @pytest.mark.parametrize("ontology,walk_rel", [
        ("go_bp", "Biological_process_is_a_biological_process"),
        ("tcdb", "Tcdb_family_is_a_tcdb_family"),
        ("merops", "Merops_family_is_a_merops_family"),
    ])
    def test_list_predicate_rides_the_gene_leaf_where_in_level_mode(
            self, ontology, walk_rel):
        """Spec C1: and-joined into the gene->leaf WHERE that carries the
        trust / gate predicates — ahead of the hierarchy walk."""
        cypher, _ = _2d4_stage(
            dict(ontology=ontology, level=0, term_ids=None), list(_2D4_ORGS))
        assert cypher.index("g.organism_name IN $orgs") < cypher.index(walk_rel)

    def test_list_predicate_and_joined_with_the_tcdb_gate(self):
        cypher, _ = _2d4_stage(
            dict(ontology="tcdb", level=1, term_ids=None), list(_2D4_ORGS))
        gate = cypher.index("tcdb_gate")
        pred = cypher.index("g.organism_name IN $orgs")
        # one WHERE carries both (no second WHERE opened between them)
        lo, hi = sorted((gate, pred))
        assert "WHERE" not in cypher[lo:hi], cypher

    def test_list_predicate_and_joined_with_trust_filters(self):
        cypher, params = _2d4_stage(
            dict(ontology="go_bp", level=1, term_ids=None,
                 evidence=["curated"]), list(_2D4_ORGS))
        ev = cypher.index("r.evidence IN $evidence")
        pred = cypher.index("g.organism_name IN $orgs")
        lo, hi = sorted((ev, pred))
        assert "WHERE" not in cypher[lo:hi], cypher
        assert params["evidence"] == ["curated"]

    @pytest.mark.parametrize("kw", _2D4_BRANCH_KW, ids=_2D4_BRANCH_IDS)
    def test_none_scope_has_no_organism_predicate(self, kw):
        cypher, params = _2d4_stage(kw, None)
        assert "(g:Gene)" in cypher
        assert "{organism_name:" not in cypher
        assert "g.organism_name IN" not in cypher
        assert "org" not in params and "orgs" not in params

    def test_str_scope_head_is_byte_identical_to_pre_2d4(self):
        """The single-string head (everything before the size collapse) is
        unchanged."""
        cypher, _ = _2d4_stage(
            dict(ontology="go_bp", level=3, term_ids=None), _2D4_MED4)
        assert cypher.startswith(
            "MATCH (g:Gene {organism_name: $org})"
            "-[r:Gene_involved_in_biological_process]->(leaf:BiologicalProcess)\n"
            "MATCH (leaf)-[:Biological_process_is_a_biological_process"
            "|Biological_process_part_of_biological_process*0..]"
            "->(t:BiologicalProcess)\n"
            "WHERE t.level = $level\n"
        ), cypher

    @pytest.mark.parametrize("builder", [
        "build_genes_by_ontology_per_term",
        "build_genes_by_ontology_per_gene",
        "build_genes_by_ontology_trust_rollups",
    ])
    @pytest.mark.parametrize("organism,expect", [
        (_2D4_MED4, "str"), (list(_2D4_ORGS), "list"), (None, "none"),
    ], ids=["str", "list", "none"])
    def test_public_builders_forward_the_scope(self, builder, organism, expect):
        fn = getattr(_ql2d4, builder)
        cypher, params = fn(ontology="go_bp", organism=organism, level=1,
                            min_gene_set_size=1, max_gene_set_size=None)
        if expect == "str":
            assert "(g:Gene {organism_name: $org})" in cypher
            assert params["org"] == _2D4_MED4
        elif expect == "list":
            assert "g.organism_name IN $orgs" in cypher
            assert params["orgs"] == _2D4_ORGS
            assert "{organism_name: $org}" not in cypher
        else:
            assert "{organism_name: $org}" not in cypher
            assert "$orgs" not in cypher
            assert "org" not in params and "orgs" not in params


class TestGbo2d4BucketGroupingC2:
    """C2: the size collapse groups per (term, organism) in every branch."""

    @pytest.mark.parametrize("organisms", [_2D4_MED4, list(_2D4_ORGS), None],
                             ids=["str", "list", "none"])
    @pytest.mark.parametrize("kw", _2D4_BRANCH_KW, ids=_2D4_BRANCH_IDS)
    def test_grouping_key_carries_organism(self, kw, organisms):
        cypher, _ = _2d4_stage(kw, organisms)
        assert _2D4_GROUPING in cypher, cypher
        assert "WITH t, collect(DISTINCT g) AS term_genes" not in cypher

    @pytest.mark.parametrize("organisms", [_2D4_MED4, list(_2D4_ORGS), None],
                             ids=["str", "list", "none"])
    def test_tcdb_weak_sizing_carries_org_through_its_withs(self, organisms):
        cypher, _ = _2d4_stage(
            dict(ontology="tcdb", level=1, term_ids=None,
                 include_weak_tcdb_hits=True), organisms)
        assert _2D4_GROUPING in cypher
        assert "gated_genes" in cypher
        assert "WITH t, org, term_genes, CASE" in cypher
        assert cypher.rstrip().endswith("WITH t, org, term_genes"), cypher
        assert not re.search(r"WITH t, term_genes\b", cypher), cypher

    def test_size_bounds_still_parameters_of_the_bucket_collapse(self):
        cypher, _ = _2d4_stage(
            dict(ontology="go_bp", level=3, term_ids=None), list(_2D4_ORGS))
        assert "size(term_genes) >= $min_gene_set_size" in cypher
        assert cypher.index(_2D4_GROUPING) < cypher.index("$min_gene_set_size")


class TestGbo2d4PerTermBucketsC3:
    """C3: Query A returns one row per (organism, term) bucket."""

    _KEYS = ("organism_name", "term_id", "term_name", "level", "tree",
             "tree_code", "best_effort", "n_genes", "cat_freqs",
             "is_informative")

    @pytest.mark.parametrize("organism", [_2D4_MED4, list(_2D4_ORGS), None],
                             ids=["str", "list", "none"])
    @pytest.mark.parametrize("kw", [
        dict(ontology="go_bp", level=3),
        dict(ontology="kegg", term_ids=["kegg.pathway:ko00195"]),
        dict(ontology="cog_category", level=0),
        dict(ontology="tcdb", level=1, include_weak_tcdb_hits=True),
    ], ids=["go_level", "kegg_term", "cog_flat", "tcdb_weak"])
    def test_returns_bucket_keys_and_orders_by_bucket(self, kw, organism):
        cypher, _ = _ql2d4.build_genes_by_ontology_per_term(
            organism=organism, **kw)
        ret = cypher[cypher.index("RETURN"):]
        for key in self._KEYS:
            assert f"AS {key}" in ret, key
        # organism_name leads the row
        assert ret.index("AS organism_name") < ret.index("AS term_id")
        assert "ORDER BY organism_name, term_id" in cypher
        assert "ORDER BY t.id" not in cypher

    def test_gene_rows_are_collected_per_bucket(self):
        cypher, _ = _ql2d4.build_genes_by_ontology_per_term(
            ontology="go_bp", organism=list(_2D4_ORGS), level=3)
        tail = cypher[cypher.index("UNWIND term_genes AS g"):]
        assert re.search(r"WITH t, org, collect\(\{lt:", tail), tail

    def test_no_pagination(self):
        cypher, _ = _ql2d4.build_genes_by_ontology_per_term(
            ontology="go_bp", organism=None, level=3)
        assert "LIMIT" not in cypher and "SKIP" not in cypher


class TestGbo2d4PerGeneOrganismC4:
    """C4: Query B carries the gene's organism (feeds by_organism.gene_count)."""

    @pytest.mark.parametrize("organism", [_2D4_MED4, list(_2D4_ORGS), None],
                             ids=["str", "list", "none"])
    def test_returns_organism_name(self, organism):
        cypher, _ = _ql2d4.build_genes_by_ontology_per_gene(
            ontology="go_bp", organism=organism, level=3)
        ret = cypher[cypher.index("RETURN"):]
        assert "g.organism_name AS organism_name" in ret
        for key in ("locus_tag", "gene_category", "n_terms", "levels_hit"):
            assert f"AS {key}" in ret, key


class TestGbo2d4TrustRollupsC5:
    """C5: rollups read the head's own (g, r, leaf) edges — no re-walk
    pattern comprehension, no gene-list collect; `$bucket_set` only when
    size bounds are active."""

    _BUCKETS = [{"organism_name": _2D4_MED4, "term_id": "go:0006260"},
                {"organism_name": _2D4_EZ55, "term_id": "go:0006260"}]

    def _build(self, ontology, *, bounds=True, organism=None, **kw):
        kw = {**_2D4_FACET.get(ontology, {}), **kw}
        if "term_ids" not in kw:
            kw.setdefault("level", 1)
        if bounds:
            kw.update(min_gene_set_size=5, max_gene_set_size=500,
                      buckets=self._BUCKETS)
        else:
            kw.update(min_gene_set_size=1, max_gene_set_size=None)
        return _ql2d4.build_genes_by_ontology_trust_rollups(
            ontology=ontology, organism=organism, **kw)

    @pytest.mark.parametrize("bounds", [True, False], ids=["bounds", "nobounds"])
    @pytest.mark.parametrize("ontology", _2D4_REBIND)
    def test_no_rewalk_pattern_comprehension(self, ontology, bounds):
        cypher, _ = self._build(ontology, bounds=bounds)
        assert "[(g)-[r2" not in cypher, cypher
        assert "r2." not in cypher
        assert "l2." not in cypher

    @pytest.mark.parametrize("ontology", _2D4_REBIND)
    def test_no_gene_list_collect(self, ontology):
        cypher, _ = self._build(ontology)
        assert "collect(DISTINCT g)" not in cypher
        assert "UNWIND term_genes" not in cypher

    @pytest.mark.parametrize("ontology", _2D4_REBIND)
    def test_edges_come_from_the_head_binding(self, ontology):
        cypher, _ = self._build(ontology)
        assert "WITH DISTINCT t, g, r, leaf" in cypher
        assert "attachment_level: leaf.level" in cypher
        assert "attachment_id: leaf.id" in cypher
        assert "apoc.coll.sortMulti(edges" in cypher

    def test_rank_keys_unchanged(self):
        cypher, _ = self._build("go_bp")
        assert ("'evidence_score', 'attachment_level', '^attachment_id', "
                "'^sources_key']") in cypher

    @pytest.mark.parametrize("ontology", _2D4_REBIND)
    def test_bucket_set_when_bounds_active(self, ontology):
        cypher, params = self._build(ontology, bounds=True)
        assert "$bucket_set[g.organism_name + '|' + t.id]" in cypher
        assert params["bucket_set"] == {
            f"{_2D4_MED4}|go:0006260": True,
            f"{_2D4_EZ55}|go:0006260": True,
        }
        # sizing is the bucket set's job — no re-sized collect
        assert "$min_gene_set_size" not in cypher
        assert "$max_gene_set_size" not in cypher

    @pytest.mark.parametrize("ontology", _2D4_REBIND)
    def test_no_bucket_set_when_bounds_off(self, ontology):
        cypher, params = self._build(ontology, bounds=False)
        assert "$bucket_set" not in cypher
        assert "bucket_set" not in params

    def test_bucket_filter_precedes_the_edge_collect(self):
        cypher, _ = self._build("go_bp")
        assert cypher.index("$bucket_set") < cypher.index("AS edges")

    @pytest.mark.parametrize("organism,needle", [
        (_2D4_MED4, "(g:Gene {organism_name: $org})"),
        (list(_2D4_ORGS), "g.organism_name IN $orgs"),
    ], ids=["str", "list"])
    def test_organism_scope_threads(self, organism, needle):
        cypher, _ = self._build("go_bp", organism=organism)
        assert needle in cypher

    def test_aggregation_tail_unchanged(self):
        cypher, _ = self._build("tcdb")
        for key in ("total_rows", "by_evidence", "by_tier", "by_sources",
                    "by_call_class", "by_tcdb_call"):
            assert key in cypher
        assert "AS locus_tag" not in cypher and "LIMIT" not in cypher

    def test_trust_filter_binds_on_the_head_edge(self):
        cypher, params = self._build("tcdb", sources=["eggnog"], max_tier=2)
        assert "$sources" in cypher and params["sources"] == ["eggnog"]
        assert "r.tier IS NULL" in cypher

    @pytest.mark.parametrize("ontology", _2D4_FLAT)
    def test_flat_ontologies_keep_the_direct_optional_match(self, ontology):
        cypher, _ = self._build(ontology, level=0)
        assert "$bucket_set" not in cypher
        assert _2D4_GROUPING in cypher
        if _ql2d4.ontology_row_columns(ontology, False, force_trust_axes=True):
            gene_rel = ONTOLOGY_CONFIG[ontology]["gene_rel"]
            assert f"OPTIONAL MATCH (g)-[r:{gene_rel}]->(t)" in cypher


class TestGbo2d4DetailC6:
    """C6: Query D is driven by the page's buckets."""

    _PAGE = [
        {"organism_name": _2D4_EZ55, "term_id": "go:0006260"},
        {"organism_name": _2D4_MED4, "term_id": "go:0006260"},
        {"organism_name": _2D4_MED4, "term_id": "go:0006412"},
    ]

    def _build(self, **kw):
        kw.setdefault("ontology", "go_bp")
        kw.setdefault("buckets", self._PAGE)
        kw.setdefault("level", 3)
        return _ql2d4.build_genes_by_ontology_detail(**kw)

    def test_signature_has_buckets_and_no_size_bounds_or_organism(self):
        import inspect
        params = inspect.signature(
            _ql2d4.build_genes_by_ontology_detail).parameters
        assert "buckets" in params
        for gone in ("organism", "term_ids", "min_gene_set_size",
                     "max_gene_set_size"):
            assert gone not in params, gone
        for kept in ("offset", "limit", "level", "verbose"):
            assert kept in params, kept

    @pytest.mark.parametrize("level", [3, None], ids=["level", "term_ids"])
    def test_no_gene_list_collect(self, level):
        cypher, _ = self._build(level=level)
        assert "collect(DISTINCT g)" not in cypher
        assert "UNWIND term_genes" not in cypher
        assert "AS term_genes" not in cypher

    @pytest.mark.parametrize("level", [3, None], ids=["level", "term_ids"])
    def test_bucket_keys_filter(self, level):
        cypher, params = self._build(level=level)
        assert "WITH DISTINCT t, g" in cypher
        assert "g.organism_name + '|' + t.id IN $bucket_keys" in cypher
        assert sorted(params["bucket_keys"]) == sorted(
            f"{b['organism_name']}|{b['term_id']}" for b in self._PAGE)

    def test_page_organisms_and_terms_scope_the_head(self):
        cypher, params = self._build()
        assert sorted(params["orgs"]) == sorted(_2D4_ORGS)
        assert len(params["orgs"]) == len(set(params["orgs"]))
        assert sorted(params["term_ids"]) == ["go:0006260", "go:0006412"]
        assert len(params["term_ids"]) == len(set(params["term_ids"]))
        assert "g.organism_name IN $orgs" in cypher
        assert "{organism_name: $org}" not in cypher
        assert "org" not in params

    def test_level_only_mode_runs_as_mode3_for_the_page(self):
        cypher, params = self._build(level=3)
        assert "t.level = $level AND t.id IN $term_ids" in cypher
        assert params["level"] == 3

    def test_term_ids_mode_walks_down_from_the_page_terms(self):
        cypher, params = self._build(level=None)
        assert "UNWIND $term_ids AS input_tid" in cypher
        assert sorted(params["term_ids"]) == ["go:0006260", "go:0006412"]

    def test_no_size_bounds(self):
        cypher, params = self._build()
        assert "$min_gene_set_size" not in cypher
        assert "$max_gene_set_size" not in cypher
        assert "min_gene_set_size" not in params
        assert "max_gene_set_size" not in params

    def test_orders_by_organism_term_locus(self):
        cypher, _ = self._build()
        assert "ORDER BY organism_name, term_id, locus_tag" in cypher
        assert "ORDER BY t.id" not in cypher

    def test_returns_organism_name_after_locus_tag(self):
        cypher, _ = self._build()
        ret = cypher[cypher.index("RETURN"):]
        assert "g.organism_name AS organism_name" in ret
        assert (ret.index("AS locus_tag") < ret.index("AS organism_name")
                < ret.index("AS term_id"))

    def test_inner_offset_and_limit(self):
        cypher, params = self._build(offset=7, limit=100)
        assert "SKIP $offset" in cypher and params["offset"] == 7
        assert "LIMIT $limit" in cypher and params["limit"] == 100
        assert cypher.index("ORDER BY") < cypher.index("SKIP $offset")

    def test_no_limit_means_no_limit_clause(self):
        cypher, params = self._build(limit=None)
        assert "LIMIT" not in cypher and "limit" not in params

    def test_best_edge_rebind_kept(self):
        """The detail rows keep today's one-edge-per-(gene, term) rebind."""
        cypher, _ = self._build()
        assert "apoc.coll.sortMulti(" in cypher
        assert "attachment_id: l2.id" in cypher

    def test_flat_ontology_page(self):
        cypher, params = self._build(
            ontology="cog_category", level=0,
            buckets=[{"organism_name": _2D4_MED4, "term_id": "cog.category:J"}])
        assert ("(g:Gene)-[r:Gene_in_cog_category]->(t:CogFunctionalCategory)"
                in cypher)
        assert params["bucket_keys"] == [f"{_2D4_MED4}|cog.category:J"]

    def test_tcdb_weak_page_keeps_the_weak_branch(self):
        page = [{"organism_name": _2D4_MED4, "term_id": "tcdb:3"}]
        default, _ = self._build(ontology="tcdb", level=1, buckets=page)
        weak, _ = self._build(ontology="tcdb", level=1, buckets=page,
                              include_weak_tcdb_hits=True)
        assert weak != default
        assert "below_gate" not in default

    def test_trust_filters_still_thread(self):
        cypher, params = self._build(evidence=["curated"])
        assert "r.evidence IN $evidence" in cypher
        assert params["evidence"] == ["curated"]

    def test_empty_page_raises(self):
        with pytest.raises(ValueError):
            self._build(buckets=[])


class TestGbo2d4PfamGuardPrecedence:
    """Pfam term_ids mode: the label guard is parenthesized on every organism
    scope, so a trust filter binds on Pfam inputs too (it used to read
    `t:Pfam OR t:PfamClan AND <trust>`, skipping the filter for a Pfam term)."""

    @pytest.mark.parametrize("organisms", [
        "Prochlorococcus MED4", ["Prochlorococcus MED4"], None,
    ])
    def test_guard_parenthesized_before_trust(self, organisms):
        from multiomics_explorer.kg.queries_lib import (
            _genes_by_ontology_match_stage,
        )
        cypher, _ = _genes_by_ontology_match_stage(
            ontology="pfam", level=None, term_ids=["pfam:PF00005"],
            organisms=organisms, evidence=["curated"],
        )
        assert "WHERE (t:Pfam OR t:PfamClan)" in cypher
        assert "WHERE t:Pfam OR t:PfamClan" not in cypher


# ===========================================================================
# kegg_module ontology + 2d.10 bridged walk-down fix
# (docs/tool-specs/kegg-module-ontology.md)
# ===========================================================================

import multiomics_explorer.kg.queries_lib as _qlkm  # noqa: E402

_KM_MED4 = "Prochlorococcus MED4"
_KM_WH8102 = "Synechococcus WH8102"
_KM_MODULE = "kegg.module:M00531"
_KM_SUBCLASS = "kegg.module:pathway_modules.energy_metabolism.nitrogen_metabolism"
_KM_BRITE_TERM = "kegg.brite:ko02000.A1.B2"

# The bridge hop the term_ids (walk-down) head must cross: gene -> KO ->
# leaf. The KeggTerm variable name is free; the leaf binding is not.
_BRITE_HOP = re.compile(
    r"-\[r:Gene_has_kegg_ko\]->\(\w*:KeggTerm\)"
    r"-\[:Kegg_term_in_brite_category\]->\(leaf\)")
_MODULE_HOP = re.compile(
    r"-\[r:Gene_has_kegg_ko\]->\(\w*:KeggTerm\)"
    r"-\[:Kegg_term_in_kegg_module\]->\(leaf\)")


class TestKeggModuleHierarchyWalk:
    """kegg_module walk fragments mirror BRITE's (gene -> KO -> module)."""

    def test_up_uses_the_ko_bridge(self):
        frag = _hierarchy_walk("kegg_module", direction="up")
        assert frag["leaf_label"] == "KeggModule"
        assert frag["gene_rel"] == "Gene_has_kegg_ko"
        assert "Kegg_module_is_a_kegg_module" in frag["rel_union"]
        assert ":Gene_has_kegg_ko" in frag["bind_up"]
        assert ":KeggTerm" in frag["bind_up"]
        assert ":Kegg_term_in_kegg_module" in frag["bind_up"]
        assert "(leaf:KeggModule)" in frag["bind_up"]
        assert "Kegg_module_is_a_kegg_module*0.." in frag["walk_up"]
        assert "(t:KeggModule)" in frag["walk_up"]

    def test_down_walks_the_module_class_tree(self):
        frag = _hierarchy_walk("kegg_module", direction="down")
        assert (
            "(t:KeggModule)<-[:Kegg_module_is_a_kegg_module*0..]-(leaf:KeggModule)"
            in frag["walk_down"])

    def test_bind_up_starts_with_standard_prefix(self):
        frag = _hierarchy_walk("kegg_module", direction="up")
        assert frag["bind_up"].startswith("MATCH (g:Gene {organism_name: $org})")


class TestBridgedTermIdsHead2d10:
    """Backlog 2d.10: in term_ids (walk-down) mode a bridged ontology's gene
    join must cross the bridge hop. Before the fix the head read
    `(g)-[r:Gene_has_kegg_ko]->(leaf)` with `leaf` a BriteCategory, which
    matches nothing, so BRITE term_ids returned no genes."""

    @pytest.mark.parametrize("ontology,term,hop", [
        ("brite", _KM_BRITE_TERM, _BRITE_HOP),
        ("kegg_module", _KM_MODULE, _MODULE_HOP),
    ], ids=["brite", "kegg_module"])
    @pytest.mark.parametrize("organisms", [
        _KM_MED4, [_KM_MED4, _KM_WH8102], None], ids=["str", "list", "none"])
    def test_match_stage_term_ids_head_crosses_the_bridge(
            self, ontology, term, hop, organisms):
        cypher, params = _qlkm._genes_by_ontology_match_stage(
            ontology=ontology, level=None, term_ids=[term],
            organisms=organisms,
        )
        assert hop.search(cypher), cypher
        assert params["term_ids"] == [term]

    @pytest.mark.parametrize("ontology,term,hop", [
        ("brite", _KM_BRITE_TERM, _BRITE_HOP),
        ("kegg_module", _KM_MODULE, _MODULE_HOP),
    ], ids=["brite", "kegg_module"])
    def test_head_has_no_direct_gene_to_leaf_join(self, ontology, term, hop):
        cypher, _ = _qlkm._genes_by_ontology_match_stage(
            ontology=ontology, level=None, term_ids=[term], organisms=_KM_MED4,
        )
        assert "-[r:Gene_has_kegg_ko]->(leaf)" not in cypher, cypher

    def test_trust_predicate_still_binds_on_r(self):
        cypher, params = _qlkm._genes_by_ontology_match_stage(
            ontology="kegg_module", level=None, term_ids=[_KM_MODULE],
            organisms=_KM_MED4, evidence=["curated"],
        )
        assert _MODULE_HOP.search(cypher), cypher
        assert re.search(r"r\.evidence\b", cypher), cypher
        hop_at = _MODULE_HOP.search(cypher).start()
        assert cypher.index("collect(DISTINCT g)") > hop_at

    def test_organism_list_predicate_rides_the_bridged_match(self):
        cypher, params = _qlkm._genes_by_ontology_match_stage(
            ontology="brite", level=None, term_ids=[_KM_BRITE_TERM],
            organisms=[_KM_MED4, _KM_WH8102],
        )
        assert "g.organism_name IN $orgs" in cypher
        assert _BRITE_HOP.search(cypher).start() < cypher.index(
            "g.organism_name IN $orgs")

    def test_walk_down_precedes_the_gene_join(self):
        cypher, _ = _qlkm._genes_by_ontology_match_stage(
            ontology="kegg_module", level=None, term_ids=[_KM_SUBCLASS],
            organisms=_KM_MED4,
        )
        walk = cypher.index("Kegg_module_is_a_kegg_module*0..")
        assert walk < _MODULE_HOP.search(cypher).start(), cypher

    @pytest.mark.parametrize("builder", [
        "build_genes_by_ontology_per_term",
        "build_genes_by_ontology_per_gene",
        "build_genes_by_ontology_trust_rollups",
    ])
    @pytest.mark.parametrize("ontology,term,hop", [
        ("brite", _KM_BRITE_TERM, _BRITE_HOP),
        ("kegg_module", _KM_MODULE, _MODULE_HOP),
    ], ids=["brite", "kegg_module"])
    def test_term2gene_builders_cross_the_bridge(
            self, builder, ontology, term, hop):
        """Enrichment's term_ids-scoped TERM2GENE runs through these
        builders (via genes_by_ontology), so the hop must be in each."""
        cypher, _ = getattr(_qlkm, builder)(
            ontology=ontology, organism=_KM_MED4, term_ids=[term])
        assert hop.search(cypher), cypher

    @pytest.mark.parametrize("ontology,term,hop", [
        ("brite", _KM_BRITE_TERM, _BRITE_HOP),
        ("kegg_module", _KM_MODULE, _MODULE_HOP),
    ], ids=["brite", "kegg_module"])
    def test_detail_builder_term_ids_mode_crosses_the_bridge(
            self, ontology, term, hop):
        cypher, _ = _qlkm.build_genes_by_ontology_detail(**_detail_kw(
            ontology=ontology, organism=_KM_MED4, term_ids=[term]))
        assert hop.search(cypher), cypher

    def test_brite_term_ids_with_tree_keeps_the_facet(self):
        cypher, params = _qlkm.build_genes_by_ontology_per_term(
            ontology="brite", organism=_KM_MED4,
            term_ids=["br:ko02000"], tree="transporters",
        )
        assert "t.tree = $tree" in cypher
        assert _BRITE_HOP.search(cypher), cypher

    def test_unbridged_hierarchical_term_ids_head_unchanged(self):
        """Non-bridged ontologies keep the direct gene -> leaf join."""
        cypher, _ = _qlkm._genes_by_ontology_match_stage(
            ontology="kegg", level=None, term_ids=["kegg.pathway:ko00910"],
            organisms=_KM_MED4,
        )
        assert "-[r:Gene_has_kegg_ko]->(leaf)" in cypher
        assert "Kegg_term_in_kegg_module" not in cypher


class TestKeggModuleLevelMode:
    """Mode 2 / 3 already cross the bridge via `bind_up`."""

    def test_level_mode_binds_through_the_bridge(self):
        cypher, params = _qlkm._genes_by_ontology_match_stage(
            ontology="kegg_module", level=3, term_ids=None, organisms=_KM_MED4,
        )
        assert ":Kegg_term_in_kegg_module" in cypher
        assert "(leaf:KeggModule)" in cypher
        assert "Kegg_module_is_a_kegg_module*0.." in cypher
        assert "t.level = $level" in cypher
        assert params["level"] == 3

    def test_mode3_scopes_to_term_ids(self):
        cypher, params = _qlkm._genes_by_ontology_match_stage(
            ontology="kegg_module", level=2, term_ids=[_KM_SUBCLASS],
            organisms=_KM_MED4,
        )
        assert "t.id IN $term_ids" in cypher
        assert params["term_ids"] == [_KM_SUBCLASS]


class TestKeggModuleFacet:
    """`module_type` — the third facet (after BRITE `tree`, InterPro
    `interpro_type`). Binds on `t`; kegg_module only (else ValueError)."""

    def test_facet_params_registry_carries_module_type(self):
        assert _qlkm._FACET_PARAMS["module_type"] == ("kegg_module", "module_type")

    def test_resolve_facet_accepts_module_type(self):
        assert _qlkm._resolve_facet("kegg_module", module_type="signature") == (
            "module_type", "module_type", "signature")

    def test_resolve_facet_rejects_module_type_elsewhere(self):
        with pytest.raises(ValueError, match="module_type"):
            _qlkm._resolve_facet("kegg", module_type="pathway")

    def test_level_mode_binds_on_t_after_the_walk(self):
        cypher, params = _qlkm._genes_by_ontology_match_stage(
            ontology="kegg_module", level=3, term_ids=None,
            organisms=_KM_MED4, module_type="signature",
        )
        assert "t.module_type = $module_type" in cypher
        assert params["module_type"] == "signature"
        walk = cypher.index("Kegg_module_is_a_kegg_module")
        assert walk < cypher.index("t.module_type = $module_type"), cypher

    def test_term_ids_mode_binds_on_the_input_term(self):
        cypher, params = _qlkm._genes_by_ontology_match_stage(
            ontology="kegg_module", level=None, term_ids=[_KM_MODULE],
            organisms=_KM_MED4, module_type="pathway",
        )
        assert "t.module_type = $module_type" in cypher
        assert params["module_type"] == "pathway"
        facet = cypher.index("t.module_type = $module_type")
        assert facet < cypher.index("Kegg_module_is_a_kegg_module"), cypher

    def test_no_facet_no_predicate(self):
        cypher, params = _qlkm._genes_by_ontology_match_stage(
            ontology="kegg_module", level=3, term_ids=None, organisms=_KM_MED4,
        )
        assert "module_type = $" not in cypher
        assert "module_type" not in params

    @pytest.mark.parametrize("ontology", ["kegg", "brite", "interpro", "go_bp"])
    def test_detail_builder_rejects_module_type_elsewhere(self, ontology):
        with pytest.raises(ValueError, match="module_type"):
            _qlkm.build_genes_by_ontology_detail(**_detail_kw(
                ontology=ontology, organism=_KM_MED4, level=1,
                module_type="pathway",
            ))

    @pytest.mark.parametrize("builder", [
        "build_genes_by_ontology_per_term",
        "build_genes_by_ontology_per_gene",
        "build_genes_by_ontology_trust_rollups",
    ])
    def test_gene_set_builders_bind_module_type(self, builder):
        cypher, params = getattr(_qlkm, builder)(
            ontology="kegg_module", organism=_KM_MED4, level=3,
            module_type="signature")
        assert "t.module_type = $module_type" in cypher
        assert params["module_type"] == "signature"

    def test_detail_builder_binds_module_type(self):
        cypher, params = _qlkm.build_genes_by_ontology_detail(**_detail_kw(
            ontology="kegg_module", organism=_KM_MED4, level=3,
            module_type="signature"))
        assert "t.module_type = $module_type" in cypher
        assert params["module_type"] == "signature"

    def test_search_ontology_binds_module_type(self):
        cypher, params = build_search_ontology(
            ontology="kegg_module", search_text="nitrate",
            module_type="pathway")
        assert "t.module_type = $module_type" in cypher
        assert params["module_type"] == "pathway"

    def test_search_ontology_browse_binds_module_type(self):
        cypher, params = build_search_ontology(
            ontology="kegg_module", level=3, module_type="signature")
        assert "t.module_type = $module_type" in cypher
        assert params["module_type"] == "signature"

    def test_search_ontology_summary_binds_module_type(self):
        cypher, params = build_search_ontology_summary(
            ontology="kegg_module", search_text="nitrate",
            module_type="pathway")
        assert "t.module_type = $module_type" in cypher
        assert params["module_type"] == "pathway"

    @pytest.mark.parametrize("fn", ["build_search_ontology",
                                    "build_search_ontology_summary"])
    def test_search_ontology_rejects_module_type_elsewhere(self, fn):
        with pytest.raises(ValueError, match="module_type"):
            getattr(_qlkm, fn)(ontology="kegg", search_text="nitrate",
                               module_type="pathway")

    def test_gene_ontology_terms_binds_module_type(self):
        cypher, params = build_gene_ontology_terms(
            locus_tags=["PMM0001"], ontology="kegg_module",
            organism_name=_KM_MED4, mode="leaf", module_type="pathway",
        )
        assert "t.module_type = $module_type" in cypher
        assert params["module_type"] == "pathway"

    def test_gene_ontology_terms_summary_binds_module_type(self):
        cypher, params = build_gene_ontology_terms_summary(
            locus_tags=["PMM0001"], ontology="kegg_module",
            organism_name=_KM_MED4, mode="leaf", module_type="pathway",
        )
        assert "t.module_type = $module_type" in cypher
        assert params["module_type"] == "pathway"

    def test_gene_ontology_terms_rejects_module_type_elsewhere(self):
        with pytest.raises(ValueError, match="module_type"):
            build_gene_ontology_terms(
                locus_tags=["PMM0001"], ontology="kegg",
                organism_name=_KM_MED4, mode="leaf", module_type="pathway",
            )

    def test_landscape_binds_module_type(self):
        cypher, params = _qlkm.build_ontology_landscape(
            ontology="kegg_module", organism_name=_KM_MED4,
            module_type="signature")
        assert "t.module_type = $module_type" in cypher
        assert params["module_type"] == "signature"

    def test_landscape_rejects_module_type_elsewhere(self):
        with pytest.raises(ValueError, match="module_type"):
            _qlkm.build_ontology_landscape(
                ontology="interpro", organism_name=_KM_MED4,
                module_type="pathway")

    def test_interpro_type_on_kegg_module_raises(self):
        with pytest.raises(ValueError, match="interpro_type"):
            _qlkm._genes_by_ontology_match_stage(
                ontology="kegg_module", level=3, term_ids=None,
                organisms=_KM_MED4, interpro_type="FAMILY",
            )


class TestKeggModuleLandscapeStratum:
    """Landscape rows for kegg_module group by (module_type, level) — the
    facet is in the grouping key, like `interpro_type`."""

    def test_module_type_is_in_the_grouping_key(self):
        cypher, _ = _qlkm.build_ontology_landscape(
            ontology="kegg_module", organism_name=_KM_MED4)
        assert "t.module_type AS module_type" in cypher

    def test_module_type_is_returned(self):
        cypher, _ = _qlkm.build_ontology_landscape(
            ontology="kegg_module", organism_name=_KM_MED4)
        tail = cypher[cypher.index("RETURN"):]
        assert "module_type" in tail

    def test_landscape_crosses_the_bridge(self):
        cypher, _ = _qlkm.build_ontology_landscape(
            ontology="kegg_module", organism_name=_KM_MED4)
        assert ":Kegg_term_in_kegg_module" in cypher

    @pytest.mark.parametrize("ontology", ["kegg", "brite", "interpro"])
    def test_other_landscapes_have_no_module_type_column(self, ontology):
        cypher, _ = _qlkm.build_ontology_landscape(
            ontology=ontology, organism_name=_KM_MED4)
        assert "module_type" not in cypher


class TestKeggModuleRowColumns:
    """The facet machinery adds a `module_type` column to gene x term rows."""

    def test_compact_carries_module_type(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns("kegg_module", verbose=False) == [
            "evidence", "module_type"]

    def test_verbose(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        assert ontology_row_columns("kegg_module", verbose=True) == [
            "evidence", "module_type", "sources"]

    def test_module_type_is_kegg_module_only(self):
        from multiomics_explorer.kg.queries_lib import ontology_row_columns
        for ontology in ONTOLOGY_CONFIG:
            if ontology == "kegg_module":
                continue
            assert "module_type" not in ontology_row_columns(
                ontology, verbose=True), ontology

    def test_detail_projects_module_type_from_the_term(self):
        cypher, _ = _qlkm.build_genes_by_ontology_detail(**_detail_kw(
            ontology="kegg_module", organism=_KM_MED4, level=3))
        assert "t.module_type AS module_type" in cypher

    def test_gene_ontology_terms_projects_module_type(self):
        cypher, _ = build_gene_ontology_terms(
            locus_tags=["SYNW2464"], ontology="kegg_module",
            organism_name=_KM_WH8102, mode="leaf",
        )
        assert "AS module_type" in cypher
        assert ":Kegg_term_in_kegg_module" in cypher

    def test_gene_ontology_terms_rollup_walks_the_class_tree(self):
        cypher, params = build_gene_ontology_terms(
            locus_tags=["SYNW2464"], ontology="kegg_module",
            organism_name=_KM_WH8102, mode="rollup", level=2,
        )
        assert "Kegg_module_is_a_kegg_module" in cypher
        assert params["level"] == 2

    def test_search_ontology_projects_module_type(self):
        cypher, _ = build_search_ontology(
            ontology="kegg_module", search_text="nitrate")
        assert "module_type" in cypher

    def test_search_ontology_uses_the_module_fulltext_index(self):
        cypher, _ = build_search_ontology(
            ontology="kegg_module", search_text="nitrate")
        assert "keggModuleFullText" in cypher

    def test_search_ontology_browse_matches_the_label(self):
        cypher, _ = build_search_ontology(ontology="kegg_module", level=3)
        assert "db.index.fulltext" not in cypher
        assert "KeggModule" in cypher

    def test_search_ontology_organism_scope_crosses_the_bridge(self):
        cypher, params = build_search_ontology(
            ontology="kegg_module", search_text="nitrate",
            organism=_KM_WH8102)
        assert "Kegg_term_in_kegg_module" in cypher
        assert params["organism"] == _KM_WH8102


class TestKeggModuleTermDetails:
    """ontology_term_details routes `kegg.module:*` ids through the registry:
    label guard, is-a union, bridge union, compact props."""

    def test_label_guard_includes_keggmodule(self):
        cypher, _ = _qlkm.build_ontology_term_details(term_ids=[_KM_MODULE])
        assert "t:KeggModule" in cypher

    def test_hierarchy_union_includes_the_module_is_a(self):
        cypher, _ = _qlkm.build_ontology_term_details(term_ids=[_KM_MODULE])
        assert "Kegg_module_is_a_kegg_module" in cypher

    @pytest.mark.parametrize("rel", [
        "Kegg_term_in_kegg_module", "Kegg_module_in_kegg_pathway"])
    def test_bridge_union_includes_the_module_links(self, rel):
        cypher, _ = _qlkm.build_ontology_term_details(term_ids=[_KM_MODULE])
        bridge_line = [ln for ln in cypher.splitlines()
                       if "OPTIONAL MATCH (t)-[b:" in ln]
        assert bridge_line and rel in bridge_line[0], cypher

    def test_router_only_link_kinds_drop_the_membership_bridges(self):
        cypher, _ = _qlkm.build_ontology_term_details(
            term_ids=[_KM_MODULE], link_kinds=["router"])
        assert "Kegg_module_in_kegg_pathway" not in cypher
        assert "Kegg_term_in_kegg_module|" not in cypher

    @pytest.mark.parametrize("prop", [
        "module_type", "module_id", "step_count", "definition",
        "complete_organism_count"])
    def test_compact_props_projected(self, prop):
        cypher, _ = _qlkm.build_ontology_term_details(term_ids=[_KM_MODULE])
        assert f"t.{prop} AS {prop}" in cypher

    def test_gene_walk_crosses_the_ko_module_bridge(self):
        cypher, params = _qlkm.build_ontology_term_details(
            term_ids=[_KM_MODULE], organism=_KM_WH8102)
        walk = [ln for ln in cypher.splitlines() if "<-[gr:" in ln]
        assert walk and "Kegg_term_in_kegg_module" in walk[0], cypher
        assert params["organism"] == _KM_WH8102

    def test_gene_walk_does_not_follow_module_to_map_links(self):
        """`Kegg_module_in_kegg_pathway` is a link-out, not a gene path: a
        KEGG map's gene walk must not pull genes in through its modules."""
        cypher, _ = _qlkm.build_ontology_term_details(
            term_ids=["kegg.pathway:ko00910"], verbose=True)
        walk = [ln for ln in cypher.splitlines() if "<-[gr:" in ln]
        assert walk and "Kegg_module_in_kegg_pathway" not in walk[0], cypher


# ===========================================================================
# kegg_module_completeness + module rollups (Build B)
# (docs/tool-specs/kegg-module-completeness.md)
# ===========================================================================

import multiomics_explorer.kg.queries_lib as _qlkmc  # noqa: E402

_KMC_MED4 = "Prochlorococcus MED4"
_KMC_WH8102 = "Synechococcus WH8102"
_KMC_M00531 = "kegg.module:M00531"
_KMC_SUBCLASS = (
    "kegg.module:pathway_modules.energy_metabolism.nitrogen_metabolism")


def _kmc_builder(name):
    fn = getattr(_qlkmc, name, None)
    assert fn is not None, f"queries_lib.{name} missing"
    return fn


def _kmc_norm(cypher):
    """Whitespace-collapsed Cypher, so assertions ignore line layout."""
    return " ".join(cypher.split())


def _kmc_detail(**kw):
    kw.setdefault("organisms", None)
    kw.setdefault("module_ids", None)
    kw.setdefault("module_type", "pathway")
    kw.setdefault("status", None)
    return _kmc_builder("build_kegg_module_completeness")(**kw)


def _kmc_summary(**kw):
    kw.setdefault("organisms", None)
    kw.setdefault("module_ids", None)
    kw.setdefault("module_type", "pathway")
    kw.setdefault("status", None)
    return _kmc_builder("build_kegg_module_completeness_summary")(**kw)


def _kmc_scope(**kw):
    kw.setdefault("organisms", None)
    kw.setdefault("module_ids", None)
    kw.setdefault("module_type", "pathway")
    return _kmc_builder("build_kegg_module_completeness_scope")(**kw)


_KMC_COMPACT = [
    "organism_name", "module_id", "module_name", "module_type",
    "module_class", "status", "steps_total", "steps_present",
    "steps_present_via_ec", "missing_step_indices", "missing_kos",
]
_KMC_VERBOSE = [
    "module_subclass", "definition", "missing_step_definitions",
    "ec_filled_step_indices", "ec_genes",
]

# The four shared WHERE pieces (spec "Shared WHERE (_kmc_where)").
_KMC_WHERE_ORGANISMS = "$organisms IS NULL OR o.preferred_name IN $organisms"
_KMC_WHERE_MODULE_TYPE = "$module_type IS NULL OR m.module_type = $module_type"
_KMC_WHERE_STATUS = "$status IS NULL OR r.status IN $status"
_KMC_EXPANSION = re.compile(
    r"\$module_ids IS NULL OR EXISTS \{ MATCH \(m\)-\[:Kegg_module_is_a_kegg_module\*0\.\.3\]->"
    r"\(a:KeggModule\) WHERE a\.id IN \$module_ids \}")


class TestBuildKeggModuleCompleteness:
    """Detail builder: one row per Organism_has_kegg_module edge."""

    def test_matches_the_organism_module_edge(self):
        cypher, _ = _kmc_detail()
        n = _kmc_norm(cypher)
        assert ("(o:OrganismTaxon)-[r:Organism_has_kegg_module]->"
                "(m:KeggModule {level: 3})") in n

    @pytest.mark.parametrize("col", _KMC_COMPACT)
    def test_compact_columns(self, col):
        cypher, _ = _kmc_detail()
        assert f"AS {col}" in cypher

    @pytest.mark.parametrize("col", _KMC_VERBOSE)
    def test_verbose_columns_absent_in_compact(self, col):
        cypher, _ = _kmc_detail()
        assert f"AS {col}" not in cypher

    @pytest.mark.parametrize("col", _KMC_VERBOSE)
    def test_verbose_columns_present_in_verbose(self, col):
        cypher, _ = _kmc_detail(verbose=True)
        assert f"AS {col}" in cypher

    def test_module_class_is_the_level1_class_name(self):
        cypher, _ = _kmc_detail()
        n = _kmc_norm(cypher)
        assert "cls.name AS module_class" in n
        # module -> subclass -> class: two single hops of the is-a rel.
        assert re.search(
            r"\(m\)-\[:Kegg_module_is_a_kegg_module\]->\(sub:KeggModule\)\s*"
            r"-\[:Kegg_module_is_a_kegg_module\]->\(cls:KeggModule\)", n), n

    def test_verbose_subclass_name(self):
        cypher, _ = _kmc_detail(verbose=True)
        assert "sub.name AS module_subclass" in _kmc_norm(cypher)

    def test_ec_fields_are_coalesced_to_empty_lists(self):
        cypher, _ = _kmc_detail(verbose=True)
        n = _kmc_norm(cypher)
        assert "coalesce(r.ec_filled_step_indices, []) AS ec_filled_step_indices" in n
        assert "coalesce(r.ec_genes, []) AS ec_genes" in n

    def test_missing_kos_read_from_the_edge(self):
        cypher, _ = _kmc_detail()
        assert "r.missing_kos AS missing_kos" in _kmc_norm(cypher)

    def test_status_rank_bands(self):
        cypher, _ = _kmc_detail()
        n = _kmc_norm(cypher)
        assert "AS status_rank" in n
        assert re.search(
            r"CASE r\.status WHEN 'complete' THEN 0 WHEN 'one_step_missing' THEN 1 "
            r"WHEN 'two_steps_missing' THEN 2 ELSE 3 END", n), n

    def test_order_by_module_band_organism(self):
        cypher, _ = _kmc_detail()
        assert "ORDER BY module_id, status_rank, organism_name" in _kmc_norm(cypher)

    def test_skip_limit_paging(self):
        cypher, params = _kmc_detail(limit=10, offset=5)
        n = _kmc_norm(cypher)
        assert "SKIP $offset" in n
        assert "LIMIT $limit" in n
        assert params["limit"] == 10
        assert params["offset"] == 5
        assert n.index("ORDER BY") < n.index("SKIP $offset") < n.index("LIMIT $limit")

    def test_no_limit_clause_when_limit_is_none(self):
        # Repo convention: LIMIT only when a limit is given (api limit=None
        # means every row; `LIMIT null` is a Cypher error).
        cypher, params = _kmc_detail(limit=None)
        assert "LIMIT" not in _kmc_norm(cypher)
        assert params.get("limit") is None

    def test_shared_where_pieces(self):
        cypher, _ = _kmc_detail()
        n = _kmc_norm(cypher)
        assert _KMC_WHERE_ORGANISMS in n
        assert _KMC_WHERE_MODULE_TYPE in n
        assert _KMC_WHERE_STATUS in n
        assert _KMC_EXPANSION.search(n), n

    def test_params_default_to_null(self):
        _, params = _kmc_detail(module_type=None)
        assert params["organisms"] is None
        assert params["module_ids"] is None
        assert params["module_type"] is None
        assert params["status"] is None

    def test_params_forwarded(self):
        _, params = _kmc_detail(
            organisms=[_KMC_MED4, _KMC_WH8102], module_ids=[_KMC_SUBCLASS],
            module_type="signature", status=["complete", "partial"])
        assert params["organisms"] == [_KMC_MED4, _KMC_WH8102]
        assert params["module_ids"] == [_KMC_SUBCLASS]
        assert params["module_type"] == "signature"
        assert params["status"] == ["complete", "partial"]

    def test_expansion_walks_up_to_three_hops(self):
        cypher, _ = _kmc_detail(module_ids=[_KMC_SUBCLASS])
        assert "Kegg_module_is_a_kegg_module*0..3" in cypher

    def test_returns_tuple(self):
        out = _kmc_detail()
        assert isinstance(out, tuple) and len(out) == 2
        assert isinstance(out[0], str) and isinstance(out[1], dict)


class TestBuildKeggModuleCompletenessSummary:
    """Summary builder: one aggregate row; the api pivots it."""

    @pytest.mark.parametrize("key", [
        "total_entries", "total_matching", "by_status",
        "by_organism_status", "by_module_status", "by_class_status"])
    def test_return_keys(self, key):
        cypher, _ = _kmc_summary()
        assert f"AS {key}" in cypher

    def test_total_entries_counts_every_edge(self):
        cypher, _ = _kmc_summary()
        n = _kmc_norm(cypher)
        assert re.search(r"\(\)-\[\w*:Organism_has_kegg_module\]->\(\)", n), n

    def test_same_where_as_detail(self):
        cypher, _ = _kmc_summary()
        n = _kmc_norm(cypher)
        assert _KMC_WHERE_ORGANISMS in n
        assert _KMC_WHERE_MODULE_TYPE in n
        assert _KMC_WHERE_STATUS in n
        assert _KMC_EXPANSION.search(n), n

    def test_class_hop_present(self):
        cypher, _ = _kmc_summary()
        assert "cls" in cypher
        assert "Kegg_module_is_a_kegg_module" in cypher

    def test_no_paging(self):
        cypher, params = _kmc_summary()
        n = _kmc_norm(cypher)
        assert "SKIP" not in n
        assert "LIMIT $limit" not in n
        assert "limit" not in params
        assert "offset" not in params

    def test_status_param_forwarded(self):
        _, params = _kmc_summary(status=["complete"])
        assert params["status"] == ["complete"]

    def test_class_status_carries_class_id_and_name(self):
        cypher, _ = _kmc_summary()
        n = _kmc_norm(cypher)
        assert "class_id" in n and "class_name" in n

    def test_aggregates(self):
        cypher, _ = _kmc_summary()
        assert "count(" in cypher


class TestBuildKeggModuleCompletenessScope:
    """Status-independent scope: one row per level-3 module in scope."""

    @pytest.mark.parametrize("col", [
        "module_id", "module_name", "module_type", "class_id", "class_name",
        "organisms_with_edge"])
    def test_return_columns(self, col):
        cypher, _ = _kmc_scope()
        assert f"AS {col}" in cypher

    def test_starts_from_level3_modules(self):
        cypher, _ = _kmc_scope()
        assert "(m:KeggModule {level: 3})" in _kmc_norm(cypher)

    def test_edge_is_optional(self):
        cypher, _ = _kmc_scope()
        n = _kmc_norm(cypher)
        assert "OPTIONAL MATCH (o:OrganismTaxon)-[:Organism_has_kegg_module]->(m)" in n

    def test_never_filters_on_status(self):
        cypher, params = _kmc_scope()
        assert "$status" not in cypher
        assert "status" not in params

    def test_organism_module_type_and_expansion_filters(self):
        cypher, _ = _kmc_scope()
        n = _kmc_norm(cypher)
        assert _KMC_WHERE_ORGANISMS in n
        assert _KMC_WHERE_MODULE_TYPE in n
        assert _KMC_EXPANSION.search(n), n

    def test_null_safe_organism_collect(self):
        cypher, _ = _kmc_scope()
        n = _kmc_norm(cypher)
        assert "collect(o.preferred_name)" in n
        assert "IS NOT NULL" in n

    def test_order_by_module_id(self):
        cypher, _ = _kmc_scope()
        assert "ORDER BY module_id" in _kmc_norm(cypher)

    def test_params(self):
        _, params = _kmc_scope(
            organisms=[_KMC_MED4], module_ids=[_KMC_M00531], module_type=None)
        assert params["organisms"] == [_KMC_MED4]
        assert params["module_ids"] == [_KMC_M00531]
        assert params["module_type"] is None


class TestBuildKeggModuleCompletenessResolve:
    """Input module ids -> found / matched under module_type.

    Row contract (one row per input id, in input order):
    ``module_id`` (the input id), ``found`` (a KeggModule node exists),
    ``matched`` (at least one level-3 module at or under it passes
    ``module_type``).
    """

    def _build(self, **kw):
        kw.setdefault("module_ids", [_KMC_M00531, "kegg.module:M99999"])
        kw.setdefault("module_type", "pathway")
        return _kmc_builder("build_kegg_module_completeness_resolve")(**kw)

    def test_unwinds_the_input_ids(self):
        cypher, params = self._build()
        assert "UNWIND $module_ids AS" in cypher
        assert params["module_ids"] == [_KMC_M00531, "kegg.module:M99999"]

    def test_lookup_is_optional(self):
        cypher, _ = self._build()
        assert "OPTIONAL MATCH" in cypher
        assert "KeggModule" in cypher

    @pytest.mark.parametrize("col", ["module_id", "found", "matched"])
    def test_return_columns(self, col):
        cypher, _ = self._build()
        assert f"AS {col}" in cypher

    def test_module_type_param(self):
        cypher, params = self._build(module_type="signature")
        assert params["module_type"] == "signature"
        assert "$module_type" in cypher

    def test_module_type_none_is_passed_as_null(self):
        _, params = self._build(module_type=None)
        assert params["module_type"] is None

    def test_matched_walks_down_to_level3(self):
        cypher, _ = self._build()
        assert "Kegg_module_is_a_kegg_module" in cypher
        assert "level" in cypher


class TestBuildListOrganismsCompletePathwayModuleCount:
    """list_organisms gains compact `complete_pathway_module_count`."""

    def test_column_in_compact(self):
        cypher, _ = build_list_organisms()
        assert "AS complete_pathway_module_count" in cypher

    def test_column_in_verbose(self):
        cypher, _ = build_list_organisms(verbose=True)
        assert "AS complete_pathway_module_count" in cypher

    def test_counts_complete_pathway_module_edges(self):
        cypher, _ = build_list_organisms()
        full = _kmc_norm(cypher)
        end = full.index("AS complete_pathway_module_count")
        start = full.rfind(" AS ", 0, end)
        n = full[start:end]
        assert "Organism_has_kegg_module" in n
        assert "'complete'" in n
        assert "'pathway'" in n
        assert "COUNT {" in n or "count(" in n


class TestBuildOntologyTermDetailsOrganismModuleStatus:
    """ontology_term_details(organism=...) projects the organism's
    Organism_has_kegg_module edge onto the row."""

    def test_organism_projects_status_and_steps(self):
        cypher, params = _qlkmc.build_ontology_term_details(
            term_ids=[_KMC_M00531], organism=_KMC_WH8102)
        n = _kmc_norm(cypher)
        assert "AS organism_module_status" in n
        assert "AS organism_steps_present" in n
        assert params["organism"] == _KMC_WH8102

    def test_edge_is_optional_and_organism_scoped(self):
        cypher, _ = _qlkmc.build_ontology_term_details(
            term_ids=[_KMC_M00531], organism=_KMC_WH8102)
        n = _kmc_norm(cypher)
        assert re.search(
            r"OPTIONAL MATCH \(:OrganismTaxon \{preferred_name: \$organism\}\)"
            r"-\[(\w+):Organism_has_kegg_module\]->\(t\)", n), n

    def test_status_and_steps_come_from_the_edge(self):
        cypher, _ = _qlkmc.build_ontology_term_details(
            term_ids=[_KMC_M00531], organism=_KMC_WH8102)
        n = _kmc_norm(cypher)
        m = re.search(r"-\[(\w+):Organism_has_kegg_module\]->", n)
        assert m, n
        var = m.group(1)
        assert f"{var}.status AS organism_module_status" in n
        assert f"{var}.steps_present AS organism_steps_present" in n

    @pytest.mark.parametrize("verbose", [False, True])
    def test_absent_without_organism(self, verbose):
        cypher, _ = _qlkmc.build_ontology_term_details(
            term_ids=[_KMC_M00531], verbose=verbose)
        assert "organism_module_status" not in cypher
        assert "organism_steps_present" not in cypher
        assert "Organism_has_kegg_module" not in cypher


# ---------------------------------------------------------------------------
# Backlog 2.8 — organism resolver exact-first + builders match exact names
# (docs/tool-specs/organism-resolver-exact-first.md §1, §4)
# ---------------------------------------------------------------------------


import multiomics_explorer.kg.queries_lib as _ql28  # noqa: E402

_ORG28_ALT = ["Alteromonas mediterranea AltDE"]
_ORG28_M = ["kegg.compound:C00086"]
_ORG28_L = ["PMM0001"]

# (builder / where-helper name, required kwargs, expected exact-name clause)
_ORG28_G = "g.organism_name IN $organism_names"
_ORG28_E = "e.organism_name IN $organism_names"
_ORG28_A = "a.organism_name IN $organism_names"
_ORG28_PUB = "ANY(o IN p.organisms WHERE o IN $organism_names)"
_ORG28_CASES = [
    ("build_resolve_gene", {"identifier": "dnaN"}, _ORG28_G),
    ("build_genes_by_function", {"search_text": "x"}, _ORG28_G),
    ("build_genes_by_function_summary", {"search_text": "x"}, _ORG28_G),
    ("_list_publications_where", {}, _ORG28_PUB),
    ("build_list_publications", {}, _ORG28_PUB),
    ("build_list_publications_summary", {}, _ORG28_PUB),
    ("_list_experiments_where", {}, _ORG28_E),
    ("build_list_experiments", {}, _ORG28_E),
    ("build_list_experiments_summary", {}, _ORG28_E),
    ("_differential_expression_where", {}, _ORG28_E),
    ("build_differential_expression_by_gene", {}, _ORG28_E),
    ("build_differential_expression_by_gene_summary_global", {}, _ORG28_E),
    ("build_differential_expression_by_gene_summary_by_experiment", {},
     _ORG28_E),
    ("build_differential_expression_by_gene_summary_diagnostics", {},
     _ORG28_E),
    ("build_differential_expression_by_gene_experiment_diagnostics",
     {"experiment_ids": ["e1"]}, _ORG28_E),
    ("build_genes_by_homolog_group", {"group_ids": ["cyanorak:CK_1"]},
     _ORG28_G),
    ("build_genes_by_homolog_group_summary", {"group_ids": ["cyanorak:CK_1"]},
     _ORG28_G),
    ("build_genes_by_homolog_group_by_clade",
     {"group_ids": ["cyanorak:CK_1"]}, _ORG28_G),
    ("_differential_expression_by_ortholog_where", {}, _ORG28_E),
    ("build_differential_expression_by_ortholog_summary_global",
     {"group_ids": ["g1"]}, _ORG28_E),
    ("build_differential_expression_by_ortholog_top_groups",
     {"group_ids": ["g1"]}, _ORG28_E),
    ("build_differential_expression_by_ortholog_top_experiments",
     {"group_ids": ["g1"]}, _ORG28_E),
    ("build_differential_expression_by_ortholog_results",
     {"group_ids": ["g1"]}, _ORG28_E),
    ("build_differential_expression_by_ortholog_membership_counts",
     {"group_ids": ["g1"]}, _ORG28_G),
    ("_build_de_by_ortholog_experiment_diagnostics",
     {"group_ids": ["g1"], "experiment_ids": ["e1"]}, _ORG28_E),
    ("_clustering_analysis_where", {}, "ca.organism_name IN $organism_names"),
    ("build_list_clustering_analyses", {},
     "ca.organism_name IN $organism_names"),
    ("build_list_clustering_analyses_summary", {},
     "ca.organism_name IN $organism_names"),
    ("build_genes_in_cluster", {"cluster_ids": ["c1"]}, _ORG28_G),
    ("build_genes_in_cluster_summary", {"cluster_ids": ["c1"]}, _ORG28_G),
    ("_list_derived_metrics_where", {}, "dm.organism_name IN $organism_names"),
    ("build_list_derived_metrics", {}, "dm.organism_name IN $organism_names"),
    ("build_list_derived_metrics_summary", {},
     "dm.organism_name IN $organism_names"),
    ("_genes_by_metabolite_metabolism_where", {"metabolite_ids": _ORG28_M},
     _ORG28_G),
    ("_genes_by_metabolite_shared_where", {"metabolite_ids": _ORG28_M},
     _ORG28_G),
    ("_genes_by_metabolite_transport_where", {"metabolite_ids": _ORG28_M},
     _ORG28_G),
    ("_genes_by_metabolite_go_transport_where", {"metabolite_ids": _ORG28_M},
     _ORG28_G),
    ("build_genes_by_metabolite_metabolism", {"metabolite_ids": _ORG28_M},
     _ORG28_G),
    ("build_genes_by_metabolite_transport", {"metabolite_ids": _ORG28_M},
     _ORG28_G),
    ("build_genes_by_metabolite_tcdb_family", {"metabolite_ids": _ORG28_M},
     _ORG28_G),
    ("build_genes_by_metabolite_tcdb_family_hint",
     {"metabolite_ids": _ORG28_M}, _ORG28_G),
    ("build_genes_by_metabolite_go_transport", {"metabolite_ids": _ORG28_M},
     _ORG28_G),
    ("build_genes_by_metabolite_summary", {"metabolite_ids": _ORG28_M},
     _ORG28_G),
    ("_metabolites_by_gene_metabolism_where", {"locus_tags": _ORG28_L},
     _ORG28_G),
    ("_metabolites_by_gene_shared_where", {"locus_tags": _ORG28_L}, _ORG28_G),
    ("_metabolites_by_gene_transport_where", {"locus_tags": _ORG28_L},
     _ORG28_G),
    ("_metabolites_by_gene_go_transport_where", {"locus_tags": _ORG28_L},
     _ORG28_G),
    ("build_metabolites_by_gene_metabolism", {"locus_tags": _ORG28_L},
     _ORG28_G),
    ("build_metabolites_by_gene_transport", {"locus_tags": _ORG28_L},
     _ORG28_G),
    ("build_metabolites_by_gene_tcdb_family", {"locus_tags": _ORG28_L},
     _ORG28_G),
    ("build_metabolites_by_gene_tcdb_family_hint", {"locus_tags": _ORG28_L},
     _ORG28_G),
    ("build_metabolites_by_gene_go_transport", {"locus_tags": _ORG28_L},
     _ORG28_G),
    ("build_metabolites_by_gene_summary", {"locus_tags": _ORG28_L}, _ORG28_G),
    ("build_metabolites_by_gene_no_formula_count", {"locus_tags": _ORG28_L},
     _ORG28_G),
    ("_list_metabolite_assays_where", {}, _ORG28_A),
    ("build_list_metabolite_assays", {}, _ORG28_A),
    ("build_list_metabolite_assays_summary", {}, _ORG28_A),
    ("_metabolites_by_quantifies_assay_where", {}, _ORG28_A),
    ("build_metabolites_by_quantifies_assay", {"assay_ids": ["a1"]},
     _ORG28_A),
    ("build_metabolites_by_quantifies_assay_summary", {"assay_ids": ["a1"]},
     _ORG28_A),
    ("build_metabolites_by_quantifies_assay_diagnostics",
     {"assay_ids": ["a1"]}, _ORG28_A),
    ("_metabolites_by_flags_assay_where", {}, _ORG28_A),
    ("build_metabolites_by_flags_assay", {"assay_ids": ["a1"]}, _ORG28_A),
    ("build_metabolites_by_flags_assay_summary", {"assay_ids": ["a1"]},
     _ORG28_A),
    ("_assays_by_metabolite_branch_conditions", {"rel_alias": "rq"},
     _ORG28_A),
    ("build_assays_by_metabolite", {"metabolite_ids": _ORG28_M}, _ORG28_A),
    ("build_assays_by_metabolite_summary", {"metabolite_ids": _ORG28_M},
     _ORG28_A),
]
# Single-organism chemistry builders: the api always passes the resolved
# name, so `organism_names=None` is not a supported call for them.
_ORG28_REQUIRED = {
    name for name, _, _ in _ORG28_CASES
    if "genes_by_metabolite" in name or "metabolites_by_gene" in name
}
_ORG28_IDS = [c[0] for c in _ORG28_CASES]


def _org28_text(out) -> tuple[str, dict]:
    """Normalize builder / where-helper output to (text, params)."""
    if isinstance(out, str):
        return out, {}
    cypher_or_conds, params = out
    if isinstance(cypher_or_conds, list):
        cypher_or_conds = "\n AND ".join(cypher_or_conds)
    return cypher_or_conds, params


def _org28_assert_no_word_match(text: str, params: dict) -> None:
    assert "organism_name) CONTAINS" not in text
    assert "CONTAINS word" not in text
    assert "split(toLower($organism" not in text
    assert "split(toLower(org_input" not in text
    assert "org_input" not in text
    assert "CONTAINS toLower($organism)" not in text
    assert "CONTAINS $organism" not in text
    assert not re.search(r"\$organism\b", text), text
    assert not re.search(r"\$organisms\b", text), text
    assert "organism" not in params
    assert "organisms" not in params


class TestOrganismResolverExactFirst28:
    """§1: three tiers (exact → whole word → substring), best tier only,
    gene-bearing gate, geneless_matches + match_tier, one row always."""

    def _cypher(self, organism="Prochlorococcus PAC1"):
        return build_resolve_organism_for_organism(organism=organism)

    def test_params_unchanged(self):
        _, params = self._cypher("Alteromonas mediterranea AltDE")
        assert params == {"organism": "Alteromonas mediterranea AltDE"}

    def test_returns_three_columns(self):
        cypher, _ = self._cypher()
        ret = cypher.rsplit("RETURN", 1)[1]
        assert re.search(r"AS organisms\b", ret)
        assert re.search(r"AS match_tier\b", ret)
        assert re.search(r"AS geneless_matches\b", ret)

    def test_input_trimmed_and_lowercased(self):
        cypher, _ = self._cypher()
        assert "toLower(trim($organism))" in cypher

    def test_aliases_are_preferred_name_plus_synonyms(self):
        cypher, _ = self._cypher()
        assert "[o.preferred_name] + coalesce(o.name_synonyms, [])" in cypher

    def test_tier1_exact_alias(self):
        """Tier 1: whole input equals a lower-cased name / synonym."""
        cypher, _ = self._cypher()
        assert re.search(r"WHEN\s+ql\s+IN\s+aliases\s+THEN\s+1", cypher)

    def test_tier2_whole_word(self):
        """Tier 2: each input word equals a space-split word of an alias."""
        cypher, _ = self._cypher()
        assert "split(a, ' ')" in cypher
        assert re.search(r"THEN\s+2", cypher)

    def test_tier3_substring_kept(self):
        """Tier 3: today's substring rule (so '9312' still resolves)."""
        cypher, _ = self._cypher()
        assert "a CONTAINS w" in cypher
        assert re.search(r"THEN\s+3", cypher)

    def test_gene_gate(self):
        cypher, _ = self._cypher()
        assert "gene_count" in cypher
        assert "> 0" in cypher
        assert "Experiment" not in cypher

    def test_no_grouping_key_one_row_always(self):
        """Aggregates without a grouping key — a no-match input still
        returns one row (organisms=[], match_tier=null)."""
        cypher, _ = self._cypher()
        # the candidate aggregation is a pure aggregate WITH (no `o,` key)
        assert re.search(r"WITH\s+collect\(", cypher), cypher
        assert "collect(DISTINCT o.preferred_name) AS organisms" not in cypher

    def test_best_tier_only(self):
        cypher, _ = self._cypher()
        assert "reduce(" in cypher
        assert "c.t = best" in cypher

    def test_geneless_matches_are_non_gene_candidates(self):
        cypher, _ = self._cypher()
        assert re.search(r"WHERE\s+NOT\s+c\.g", cypher)

    def test_outputs_sorted(self):
        cypher, _ = self._cypher()
        assert cypher.count("apoc.coll.sort(") >= 2


class TestBuildersMatchExactOrganismNames28:
    """§4: every word-matching builder / where helper takes
    `organism_names: list[str] | None` and emits `IN $organism_names`."""

    @pytest.mark.parametrize("name,kwargs,clause", _ORG28_CASES,
                             ids=_ORG28_IDS)
    def test_emits_exact_name_clause(self, name, kwargs, clause):
        out = getattr(_ql28, name)(**kwargs, organism_names=_ORG28_ALT)
        text, params = _org28_text(out)
        assert clause in text, text
        assert params["organism_names"] == _ORG28_ALT

    @pytest.mark.parametrize("name,kwargs,clause", _ORG28_CASES,
                             ids=_ORG28_IDS)
    def test_no_word_match_left(self, name, kwargs, clause):
        out = getattr(_ql28, name)(**kwargs, organism_names=_ORG28_ALT)
        text, params = _org28_text(out)
        _org28_assert_no_word_match(text, params)

    @pytest.mark.parametrize("name,kwargs,clause", _ORG28_CASES,
                             ids=_ORG28_IDS)
    def test_empty_list_still_filters(self, name, kwargs, clause):
        """`[]` = the text resolved to nothing → 0 rows (as today), never
        'no filter'."""
        out = getattr(_ql28, name)(**kwargs, organism_names=[])
        text, params = _org28_text(out)
        assert clause in text, text
        assert params["organism_names"] == []

    @pytest.mark.parametrize(
        "name,kwargs,clause",
        [c for c in _ORG28_CASES if c[0] not in _ORG28_REQUIRED],
        ids=[c[0] for c in _ORG28_CASES if c[0] not in _ORG28_REQUIRED])
    def test_none_means_no_filter(self, name, kwargs, clause):
        out = getattr(_ql28, name)(**kwargs, organism_names=None)
        text, params = _org28_text(out)
        assert clause not in text or "$organism_names IS NULL" in text, text
        _org28_assert_no_word_match(text, params)

    @pytest.mark.parametrize("name,kwargs,clause", _ORG28_CASES,
                             ids=_ORG28_IDS)
    def test_old_organism_kwarg_gone(self, name, kwargs, clause):
        old = "organisms" if (
            "homolog_group" in name or "ortholog" in name) else "organism"
        with pytest.raises(TypeError):
            getattr(_ql28, name)(**kwargs, **{old: "Prochlorococcus MED4"})

    def test_genes_by_function_filter_clause(self):
        clause = _ql28._genes_by_function_filter_clause()
        assert _ORG28_G in clause
        _org28_assert_no_word_match(clause, {})

    def test_genes_by_function_params(self):
        params = _ql28._genes_by_function_params(
            search_text="x", organism_names=_ORG28_ALT)
        assert params["organism_names"] == _ORG28_ALT
        assert "organism" not in params

    def test_list_publications_names_match_whole_entries(self):
        """p.organisms entries compared whole (incl. gene-less taxa like
        'Phage'), not lower-cased substrings."""
        text, params = _ql28._list_publications_where(
            organism_names=["Phage"])
        assert _ORG28_PUB in text
        assert "toLower(o)" not in text
        assert params["organism_names"] == ["Phage"]

    def test_list_experiments_partner_filter_untouched(self):
        """coculture_partner keeps its own matching (out of scope)."""
        cypher, params = build_list_experiments(
            organism_names=_ORG28_ALT, coculture_partner="Alteromonas")
        assert _ORG28_E in cypher
        assert "$partner" in cypher
        assert params["partner"] == "Alteromonas"


_ORG28_INPUTS = [
    {"input": "Alteromonas mediterranea AltDE",
     "names": ["Alteromonas mediterranea AltDE"]},
    {"input": "Bogus", "names": []},
]


class TestOrganismDiagnosticsPerInput28:
    """List-param diagnostics keep per-input not_found / not_matched; each
    input arrives pre-resolved as {"input": <raw entry>, "names": [...]}
    (kwarg `organism_inputs`; None = no organisms filter)."""

    def test_homolog_diagnostics_takes_organism_inputs(self):
        cypher, params = build_genes_by_homolog_group_diagnostics(
            group_ids=["cyanorak:CK_1"], organism_inputs=_ORG28_INPUTS)
        assert params["organism_inputs"] == _ORG28_INPUTS
        assert "$organism_inputs" in cypher
        assert "AS not_found_organisms" in cypher
        assert "AS not_matched_organisms" in cypher
        _org28_assert_no_word_match(cypher, params)

    def test_homolog_diagnostics_none(self):
        cypher, params = build_genes_by_homolog_group_diagnostics(
            group_ids=["cyanorak:CK_1"], organism_inputs=None)
        assert params["organism_inputs"] is None
        assert "AS not_found_organisms" in cypher

    def test_homolog_diagnostics_matches_by_names_not_words(self):
        cypher, _ = build_genes_by_homolog_group_diagnostics(
            group_ids=["cyanorak:CK_1"], organism_inputs=_ORG28_INPUTS)
        assert "organism_name IN " in cypher
        assert ".names" in cypher

    def test_de_by_ortholog_organism_diagnostics(self):
        cypher, params = _ql28._build_de_by_ortholog_organism_diagnostics(
            group_ids=["g1"], organism_inputs=_ORG28_INPUTS)
        assert params["organism_inputs"] == _ORG28_INPUTS
        assert "$organism_inputs" in cypher
        assert "organism_name IN " in cypher
        assert "AS not_found_organisms" in cypher
        assert "AS not_matched_organisms" in cypher
        _org28_assert_no_word_match(cypher, params)

    def test_de_by_ortholog_diagnostics_dispatch(self):
        queries = build_differential_expression_by_ortholog_diagnostics(
            group_ids=["g1"], organism_inputs=_ORG28_INPUTS,
            experiment_ids=["e1"])
        assert queries is not None and len(queries) == 2
        (org_c, org_p), (exp_c, exp_p) = queries
        assert org_p["organism_inputs"] == _ORG28_INPUTS
        # experiment diagnostics filter on the union of resolved names
        assert exp_p["organism_names"] == ["Alteromonas mediterranea AltDE"]
        assert _ORG28_E in exp_c
        for c, p in queries:
            _org28_assert_no_word_match(c, p)

    def test_de_by_ortholog_diagnostics_none_when_no_inputs(self):
        assert build_differential_expression_by_ortholog_diagnostics(
            group_ids=["g1"], organism_inputs=None) is None

    def test_de_by_ortholog_diagnostics_union_first_seen_dedup(self):
        inputs = [
            {"input": "Alteromonas", "names": [
                "Alteromonas macleodii EZ55",
                "Alteromonas mediterranea AltDE"]},
            {"input": "AltDE", "names": ["Alteromonas mediterranea AltDE"]},
        ]
        queries = build_differential_expression_by_ortholog_diagnostics(
            group_ids=["g1"], organism_inputs=inputs, experiment_ids=["e1"])
        _, exp_p = queries[1]
        assert exp_p["organism_names"] == [
            "Alteromonas macleodii EZ55", "Alteromonas mediterranea AltDE"]


# ===========================================================================
# de_table_qc + DE table quality surface (RED)
# docs/tool-specs/de-table-quality-surface.md
# ===========================================================================

import multiomics_explorer.kg.queries_lib as _qlqc  # noqa: E402

_QC_MED4 = "Prochlorococcus MED4"
_QC_HLI = ["PMM0815", "PMM1396", "PMM1404", "PMM0817", "PMM1384", "PMM0958"]
_QC_AHARONOVICH = "10.1038/ismej.2016.70_coculture_alteromonas_hot1a3_med4_rnaseq"


def _qc_builder(name):
    fn = getattr(_qlqc, name, None)
    assert fn is not None, f"queries_lib.{name} missing"
    return fn


def _qc_norm(cypher):
    return " ".join(cypher.split())


def _qc_main(**kw):
    kw.setdefault("locus_tags", _QC_HLI)
    kw.setdefault("organism_name", _QC_MED4)
    for k in ("experiment_ids", "treatment_type", "background_factors",
              "omics_type", "table_scope", "publication_dois"):
        kw.setdefault(k, None)
    return _qc_builder("build_de_table_qc")(**kw)


_QC_MAIN_COLUMNS = [
    "experiment_id", "experiment_name", "organism_name", "publication_doi",
    "omics_type", "table_scope", "treatment_type", "timepoint",
    "timepoint_order", "timepoint_hours", "data_caveats",
    "fold_change_provenance", "fold_change_type", "data_caveats_reviewed_on",
    "low_signal_basis", "reported_gene_count", "negative_fraction",
    "median_log2fc", "max_abs_log2fc", "large_fc_not_significant_count",
    "extreme_fc_count", "low_signal_count_raw", "target_tags",
    "reported_targets", "low_signal_targets", "data_notes",
    "table_scope_detail",
]


class TestBuildDeTableQcTargets:
    def test_unwinds_locus_tags(self):
        cypher, params = _qc_builder("build_de_table_qc_targets")(
            locus_tags=["PMM0815", "NOPE_1"])
        assert "UNWIND $locus_tags AS lt" in cypher
        assert params["locus_tags"] == ["PMM0815", "NOPE_1"]
        assert "OPTIONAL MATCH (g:Gene {locus_tag: lt})" in cypher

    def test_returns_found_and_not_found(self):
        cypher, _ = _qc_builder("build_de_table_qc_targets")(
            locus_tags=["PMM0815"])
        n = _qc_norm(cypher)
        assert "AS not_found" in n
        assert "AS found" in n
        assert "organism_name" in n
        assert "locus_tag" in n


class TestBuildDeTableQc:
    def test_no_filters(self):
        cypher, params = _qc_main()
        assert params["locus_tags"] == _QC_HLI
        assert params["organism_name"] == _QC_MED4
        for k in ("experiment_ids", "omics_type", "table_scope",
                  "treatment_type", "background_factors", "publication_dois"):
            assert params[k] is None
        assert "Changes_expression_of" in cypher
        assert "Has_experiment" in cypher

    def test_organism_name_equality(self):
        cypher, _ = _qc_main()
        n = _qc_norm(cypher)
        assert "g.organism_name = $organism_name" in n
        assert "g.locus_tag IN $locus_tags" in n
        # the builder never infers / word-matches the organism
        assert "CONTAINS" not in n

    def test_experiment_ids_filter(self):
        cypher, params = _qc_main(experiment_ids=[_QC_AHARONOVICH])
        assert params["experiment_ids"] == [_QC_AHARONOVICH]
        assert "e.id IN $experiment_ids" in _qc_norm(cypher)

    def test_omics_type_filter(self):
        cypher, params = _qc_main(omics_type=["MICROARRAY"])
        assert params["omics_type"] == ["MICROARRAY"]
        assert "toUpper(e.omics_type) IN $omics_type" in _qc_norm(cypher)

    def test_table_scope_filter(self):
        cypher, params = _qc_main(table_scope=["significant_only"])
        assert params["table_scope"] == ["significant_only"]
        assert "e.table_scope IN $table_scope" in _qc_norm(cypher)

    def test_treatment_type_filter(self):
        cypher, params = _qc_main(treatment_type=["light"])
        assert params["treatment_type"] == ["light"]
        n = _qc_norm(cypher)
        assert "e.treatment_type" in n and "$treatment_type" in n

    def test_background_factors_filter(self):
        cypher, params = _qc_main(background_factors=["axenic"])
        assert params["background_factors"] == ["axenic"]
        n = _qc_norm(cypher)
        assert "coalesce(e.background_factors, [])" in n
        assert "$background_factors" in n

    def test_publication_dois_filter(self):
        cypher, params = _qc_main(publication_dois=["10.1038/ismej.2016.70"])
        assert params["publication_dois"] == ["10.1038/ismej.2016.70"]
        assert "toLower(p.doi) IN $publication_dois" in _qc_norm(cypher)

    def test_combined_filters(self):
        cypher, params = _qc_main(
            experiment_ids=[_QC_AHARONOVICH], omics_type=["RNASEQ"],
            table_scope=["all_detected_genes"], treatment_type=["coculture"],
            background_factors=["axenic"],
            publication_dois=["10.1038/ismej.2016.70"])
        n = _qc_norm(cypher)
        for frag in ("$experiment_ids", "$omics_type", "$table_scope",
                     "$treatment_type", "$background_factors",
                     "$publication_dois"):
            assert frag in n
        # no double WHERE
        for part in n.split("WHERE")[1:]:
            assert not part.strip().startswith("WHERE")

    def test_returns_expected_columns(self):
        cypher, _ = _qc_main()
        n = _qc_norm(cypher)
        for col in _QC_MAIN_COLUMNS:
            assert f"AS {col}" in n, col

    def test_order_by(self):
        cypher, _ = _qc_main()
        n = _qc_norm(cypher)
        assert "ORDER BY" in n
        order = n[n.rindex("ORDER BY"):]
        assert order.index("experiment_id") < order.index("timepoint_order")

    def test_restricts_to_de_experiments(self):
        cypher, _ = _qc_main()
        assert "e.data_caveats IS NOT NULL" in _qc_norm(cypher)

    def test_hours_minus_one_to_null(self):
        cypher, _ = _qc_main()
        n = _qc_norm(cypher)
        assert "-1.0" in n
        assert "null" in n.lower()
        assert "AS timepoint_hours" in n

    def test_one_row_per_timepoint(self):
        cypher, _ = _qc_main()
        n = _qc_norm(cypher)
        assert "UNWIND range(0, size(coalesce(e.time_point_orders, [])) - 1) AS i" in n

    def test_no_target_values_returned(self):
        """D7: the builder never returns a target's log2FC / p-value / status."""
        cypher, _ = _qc_main()
        n = _qc_norm(cypher)
        assert "r.log2_fold_change" not in n
        assert "r.adjusted_p_value" not in n
        assert "expression_status" not in n


class TestBuildDeTableQcIdenticalPairs:
    def _b(self, **kw):
        kw.setdefault("experiment_ids", [_QC_AHARONOVICH])
        return _qc_builder("build_de_table_qc_identical_pairs")(**kw)

    def test_rank_fallback_clause(self):
        cypher, params = self._b()
        n = _qc_norm(cypher)
        assert params["experiment_ids"] == [_QC_AHARONOVICH]
        assert "specificity_rank: 0" in n
        assert "THEN 0 ELSE 1 END" in n

    def test_excludes_zero_ties(self):
        cypher, _ = self._b()
        n = _qc_norm(cypher)
        assert "r1.log2_fold_change = r2.log2_fold_change" in n
        assert "r1.log2_fold_change <> 0" in n

    def test_null_p_equality(self):
        cypher, _ = self._b()
        n = _qc_norm(cypher)
        assert ("coalesce(r1.adjusted_p_value, -1.0) = "
                "coalesce(r2.adjusted_p_value, -1.0)") in n

    def test_same_timepoint_and_ordered_pair(self):
        cypher, _ = self._b()
        n = _qc_norm(cypher)
        assert "r1.time_point_order = r2.time_point_order" in n
        assert "g1.locus_tag < g2.locus_tag" in n

    def test_returns_expected_columns(self):
        cypher, _ = self._b()
        n = _qc_norm(cypher)
        for col in ("experiment_id", "timepoint_order", "identical_pairs"):
            assert f"AS {col}" in n


class TestBuildDeTableQcTargetParalogs:
    def _b(self, **kw):
        kw.setdefault("locus_tags", ["PMM0815"])
        kw.setdefault("experiment_ids", [_QC_AHARONOVICH])
        return _qc_builder("build_de_table_qc_target_paralogs")(**kw)

    def test_rank_fallback_clause(self):
        cypher, params = self._b()
        n = _qc_norm(cypher)
        assert params["locus_tags"] == ["PMM0815"]
        assert params["experiment_ids"] == [_QC_AHARONOVICH]
        assert "specificity_rank: 0" in n
        assert "THEN 0 ELSE 1 END" in n
        # paralogs stay within the target's organism
        assert "organism_name: g.organism_name" in n

    def test_returns_expected_columns(self):
        cypher, _ = self._b()
        n = _qc_norm(cypher)
        for col in ("locus_tag", "paralogs", "paralog_hits"):
            assert f"AS {col}" in n
        assert "OPTIONAL MATCH" in n  # one row per found target, empty lists safe


class TestBuildDeTableQcAbsentWithParalog:
    def _b(self, **kw):
        kw.setdefault("experiment_ids", [_QC_AHARONOVICH])
        return _qc_builder("build_de_table_qc_absent_with_paralog")(**kw)

    def test_all_detected_only(self):
        cypher, params = self._b()
        assert params["experiment_ids"] == [_QC_AHARONOVICH]
        assert "e.table_scope = 'all_detected_genes'" in _qc_norm(cypher)

    def test_rank_fallback_clause(self):
        cypher, _ = self._b()
        n = _qc_norm(cypher)
        assert "specificity_rank: 0" in n
        assert "THEN 0 ELSE 1 END" in n

    def test_returns_expected_columns(self):
        cypher, _ = self._b()
        n = _qc_norm(cypher)
        for col in ("experiment_id", "timepoint_order",
                    "absent_genes_with_reported_paralog"):
            assert f"AS {col}" in n


class TestBuildExperimentCaveats:
    def test_filters_caveated_experiments(self):
        cypher, params = _qc_builder("build_experiment_caveats")(
            experiment_ids=["e1", "e2"])
        n = _qc_norm(cypher)
        assert params["experiment_ids"] == ["e1", "e2"]
        assert "e.id IN $experiment_ids" in n
        assert "size(coalesce(e.data_caveats, [])) > 0" in n

    def test_returns_expected_columns(self):
        cypher, _ = _qc_builder("build_experiment_caveats")(experiment_ids=["e1"])
        n = _qc_norm(cypher)
        assert "AS experiment_id" in n
        assert "AS data_caveats" in n
        assert "ORDER BY experiment_id" in n


class TestBuildListExperimentsDataCaveats:
    """list_experiments: caveat filters, compact caveat columns, verbose
    table_stats arrays, summary breakdowns."""

    def test_compact_caveat_columns(self):
        cypher, _ = build_list_experiments()
        n = _qc_norm(cypher)
        for col in ("data_caveats", "fold_change_provenance",
                    "fold_change_type", "data_caveats_reviewed_on"):
            assert f"AS {col}" in n, col

    def test_search_branch_also_returns_caveat_columns(self):
        cypher, _ = build_list_experiments(search_text="coculture")
        assert "AS data_caveats" in _qc_norm(cypher)

    def test_data_caveats_any_of_filter(self):
        cypher, params = build_list_experiments(
            data_caveats=["fold_change_inflated_at_low_counts"])
        n = _qc_norm(cypher)
        assert params["data_caveats"] == ["fold_change_inflated_at_low_counts"]
        assert ("any(c IN coalesce(e.data_caveats, []) "
                "WHERE c IN $data_caveats)") in n

    def test_exclude_data_caveats_none_of_filter(self):
        cypher, params = build_list_experiments(
            exclude_data_caveats=["no_biological_replicates"])
        n = _qc_norm(cypher)
        assert params["exclude_data_caveats"] == ["no_biological_replicates"]
        assert ("none(c IN coalesce(e.data_caveats, []) "
                "WHERE c IN $exclude_data_caveats)") in n

    def test_fold_change_provenance_any_of_filter(self):
        cypher, params = build_list_experiments(
            fold_change_provenance=["computed_by_kg"])
        n = _qc_norm(cypher)
        assert params["fold_change_provenance"] == ["computed_by_kg"]
        assert "coalesce(e.fold_change_provenance, [])" in n
        assert "$fold_change_provenance" in n

    def test_no_caveat_filters_by_default(self):
        cypher, params = build_list_experiments()
        for k in ("data_caveats", "exclude_data_caveats",
                  "fold_change_provenance"):
            assert k not in params
        assert "$exclude_data_caveats" not in cypher

    def test_caveat_filters_combined_with_organism(self):
        cypher, params = build_list_experiments(
            organism_names=[_QC_MED4], data_caveats=["no_biological_replicates"],
            exclude_data_caveats=["comparison_direction_unclear"])
        n = _qc_norm(cypher)
        assert "IN $organism_names" in n
        assert "$data_caveats" in n and "$exclude_data_caveats" in n
        for part in n.split("WHERE")[1:]:
            assert not part.strip().startswith("WHERE")

    def test_verbose_table_stats_arrays(self):
        cypher_v, _ = build_list_experiments(verbose=True)
        cypher_c, _ = build_list_experiments(verbose=False)
        for prop in ("time_point_negative_fractions", "time_point_median_log2fc",
                     "time_point_max_abs_log2fc",
                     "time_point_large_fc_not_significant",
                     "time_point_extreme_fc_count",
                     "time_point_low_signal_count", "data_notes",
                     "low_signal_basis"):
            assert f"e.{prop}" in cypher_v, prop
            assert f"AS {prop}" in _qc_norm(cypher_v), prop
            assert f"e.{prop}" not in cypher_c, prop

    def test_summary_caveat_filters(self):
        cypher, params = build_list_experiments_summary(
            data_caveats=["no_biological_replicates"],
            exclude_data_caveats=["comparison_direction_unclear"],
            fold_change_provenance=["sign_reversed_by_kg"])
        n = _qc_norm(cypher)
        assert params["data_caveats"] == ["no_biological_replicates"]
        assert params["exclude_data_caveats"] == ["comparison_direction_unclear"]
        assert params["fold_change_provenance"] == ["sign_reversed_by_kg"]
        assert "$data_caveats" in n and "$exclude_data_caveats" in n

    def test_summary_returns_caveat_breakdowns(self):
        cypher, _ = build_list_experiments_summary()
        n = _qc_norm(cypher)
        for key in ("by_data_caveat", "by_fold_change_provenance",
                    "by_fold_change_type", "unreviewed_count"):
            assert f"AS {key}" in n, key

    def test_summary_breakdowns_with_search_text(self):
        cypher, _ = build_list_experiments_summary(search_text="coculture")
        assert "AS by_data_caveat" in _qc_norm(cypher)


class TestBuildDifferentialExpressionByGeneLowSignal:
    def test_detail_returns_low_signal_reason_compact(self):
        cypher, _ = build_differential_expression_by_gene(organism_names=[_QC_MED4])
        assert "r.low_signal_reason AS low_signal_reason" in cypher

    def test_detail_low_signal_reason_once_in_verbose(self):
        cypher, _ = build_differential_expression_by_gene(
            organism_names=[_QC_MED4], verbose=True)
        assert cypher.count("AS low_signal_reason") == 1

    def test_exclude_low_signal_clause(self):
        cypher, _ = build_differential_expression_by_gene(
            organism_names=[_QC_MED4], exclude_low_signal=True)
        assert "r.low_signal_reason IS NULL" in cypher

    def test_exclude_low_signal_default_off(self):
        cypher, _ = build_differential_expression_by_gene(organism_names=[_QC_MED4])
        assert "r.low_signal_reason IS NULL" not in cypher

    def test_summary_global_exclude_low_signal_clause(self):
        cypher, _ = build_differential_expression_by_gene_summary_global(
            organism_names=[_QC_MED4], exclude_low_signal=True)
        assert "r.low_signal_reason IS NULL" in cypher

    def test_summary_by_experiment_exclude_low_signal_clause(self):
        cypher, _ = build_differential_expression_by_gene_summary_by_experiment(
            organism_names=[_QC_MED4], exclude_low_signal=True)
        assert "r.low_signal_reason IS NULL" in cypher

    def test_experiments_breakdown_carries_caveat_fields(self):
        cypher, _ = build_differential_expression_by_gene_summary_by_experiment(
            organism_names=[_QC_MED4])
        assert "data_caveats" in cypher
        assert "fold_change_provenance" in cypher


class TestBuildDifferentialExpressionByOrthologLowSignal:
    def test_results_exclude_low_signal_clause(self):
        cypher, _ = build_differential_expression_by_ortholog_results(
            group_ids=["g1"], exclude_low_signal=True)
        assert "r.low_signal_reason IS NULL" in cypher

    def test_summary_global_exclude_low_signal_clause(self):
        cypher, _ = build_differential_expression_by_ortholog_summary_global(
            group_ids=["g1"], exclude_low_signal=True)
        assert "r.low_signal_reason IS NULL" in cypher

    def test_exclude_low_signal_default_off(self):
        cypher, _ = build_differential_expression_by_ortholog_results(
            group_ids=["g1"])
        assert "r.low_signal_reason IS NULL" not in cypher

    def test_top_experiments_carry_caveat_fields(self):
        cypher, _ = build_differential_expression_by_ortholog_top_experiments(
            group_ids=["g1"])
        assert "data_caveats" in cypher
        assert "fold_change_provenance" in cypher


class TestBuildGeneResponseProfileLowSignal:
    def test_profile_exclude_low_signal_clause(self):
        cypher, _ = build_gene_response_profile(
            locus_tags=["PMM0815"], organism_name=_QC_MED4,
            exclude_low_signal=True)
        # both passes drop flagged edges
        assert cypher.count("r.low_signal_reason IS NULL") >= 2

    def test_envelope_exclude_low_signal_clause(self):
        cypher, _ = build_gene_response_profile_envelope(
            locus_tags=["PMM0815"], organism_name=_QC_MED4,
            exclude_low_signal=True)
        assert "low_signal_reason IS NULL" in cypher

    def test_exclude_low_signal_default_off(self):
        cypher, _ = build_gene_response_profile(
            locus_tags=["PMM0815"], organism_name=_QC_MED4)
        assert "low_signal_reason IS NULL" not in cypher


class TestBuildDeTableQcCaseInsensitive:
    """Filters match _list_experiments_where's case handling."""

    def test_omics_type_uppercased_both_sides(self):
        cypher, params = _qc_main(omics_type=["rnaseq"])
        assert params["omics_type"] == ["RNASEQ"]
        assert "toUpper(e.omics_type) IN $omics_type" in _qc_norm(cypher)

    def test_treatment_type_lowercased_both_sides(self):
        cypher, params = _qc_main(treatment_type=["Light"])
        assert params["treatment_type"] == ["light"]
        assert "toLower(t) IN $treatment_type" in _qc_norm(cypher)

    def test_background_factors_lowercased_both_sides(self):
        cypher, params = _qc_main(background_factors=["Axenic"])
        assert params["background_factors"] == ["axenic"]
        assert "toLower(b) IN $background_factors" in _qc_norm(cypher)

    def test_publication_dois_lowercased_both_sides(self):
        cypher, params = _qc_main(publication_dois=["10.1038/ISMEJ.2016.70"])
        assert params["publication_dois"] == ["10.1038/ismej.2016.70"]
        assert "toLower(p.doi) IN $publication_dois" in _qc_norm(cypher)

    def test_none_filters_stay_none(self):
        _, params = _qc_main()
        for k in ("treatment_type", "background_factors", "omics_type",
                  "publication_dois"):
            assert params[k] is None


class TestBuildDeTableQcNullSafeArrays:
    def test_time_point_arrays_coalesced(self):
        cypher, _ = _qc_main()
        n = _qc_norm(cypher)
        for prop in ("time_point_orders", "time_point_labels",
                     "time_point_hours", "time_point_totals"):
            assert f"coalesce(e.{prop}, [])" in n, prop


class TestBuildDeTableQcExperimentDiagnostics:
    def _build(self, **kw):
        kw.setdefault("experiment_ids", ["E1", "E2"])
        kw.setdefault("organism_name", _QC_MED4)
        return _qc_builder("build_de_table_qc_experiment_diagnostics")(**kw)

    def test_params(self):
        _, params = self._build()
        assert params == {"experiment_ids": ["E1", "E2"],
                          "organism_name": _QC_MED4}

    def test_unwind_optional_match(self):
        cypher, _ = self._build()
        n = _qc_norm(cypher)
        assert "UNWIND $experiment_ids AS eid" in n
        assert "OPTIONAL MATCH (e:Experiment {id: eid})" in n

    def test_return_keys_aggregate_only(self):
        """Pure aggregate RETURN -> exactly one row even for [] input."""
        cypher, _ = self._build(experiment_ids=[])
        n = _qc_norm(cypher)
        ret = n[n.rindex("RETURN"):]
        assert "AS not_found_experiments" in ret
        assert "AS not_matched_experiments" in ret
        assert "AS found" not in ret
        assert ret.count("collect(") == 2
        assert "ORDER BY" not in ret

    def test_not_matched_conditions(self):
        n = _qc_norm(self._build()[0])
        assert "e.organism_name <> $organism_name" in n
        assert "e.data_caveats IS NULL" in n


class TestBuildClusteringAnalysisExperiments:
    def _build(self, analysis_id="ca:1"):
        return _qc_builder("build_clustering_analysis_experiments")(
            analysis_id=analysis_id)

    def test_params(self):
        _, params = self._build("ca:x")
        assert params == {"analysis_id": "ca:x"}

    def test_edge_pattern(self):
        n = _qc_norm(self._build()[0])
        assert ("(e:Experiment)-[:ExperimentHasClusteringAnalysis]->"
                "(:ClusteringAnalysis {id: $analysis_id})") in n

    def test_one_row_aggregate(self):
        """OPTIONAL MATCH + collect -> one row, [] when no edge."""
        n = _qc_norm(self._build()[0])
        assert n.startswith("OPTIONAL MATCH")
        ret = n[n.rindex("RETURN"):]
        assert "collect(" in ret
        assert "AS experiment_ids" in ret


class TestExpressionEdgeExistenceIgnoresExperimentIds:
    """no_expression means NO edge at all in the organism; experiment_ids is
    a filter like any other, so a gene with edges only outside the requested
    experiments is filtered_out (spock hli_light_stress re-check 2026-11-29)."""

    def test_profile_envelope_has_any_edge_not_scoped_by_experiment_ids(self):
        cypher, params = build_gene_response_profile_envelope(
            locus_tags=["PMM0064"], organism_name="Prochlorococcus MED4",
            experiment_ids=["exp1"],
        )
        assert "e3.organism_name = $organism_name" in cypher
        assert "e3.id IN $experiment_ids" not in cypher
        # Still applied to the filtered edge check and the group totals.
        assert "e.id IN $experiment_ids" in cypher
        assert "e2.id IN $experiment_ids" in cypher

    def test_profile_envelope_returns_gene_metadata(self):
        cypher, _ = build_gene_response_profile_envelope(
            locus_tags=["PMM0064"], organism_name="Prochlorococcus MED4",
        )
        assert "found_gene_meta" in cypher

    def test_de_by_gene_edge_count_any_not_scoped_by_experiment_ids(self):
        cypher, params = (
            build_differential_expression_by_gene_summary_diagnostics(
                locus_tags=["PMM0064"], experiment_ids=["exp1"],
            )
        )
        any_block = cypher.split("count(r) AS edge_count\n", 1)[1].split(
            "AS edge_count_any", 1)[0]
        assert "$experiment_ids" not in any_block
        assert params["experiment_ids"] == ["exp1"]


# ---------------------------------------------------------------------------
# gene_response_profile — breadth order (2d.13), timepoint grain (2d.6a)
# spec: docs/tool-specs/gene-response-profile-timepoint-paralog.md
# ---------------------------------------------------------------------------

from multiomics_explorer.kg.queries_lib import _group_key_expr  # noqa: E402

_GRP_MED4 = "Prochlorococcus MED4"
_GRP_TP_KEY = "e.id + '|' + coalesce(toString(r.time_point_order), 'na')"
_GRP_ORDER = (
    "ORDER BY groups_responded DESC, experiments_responded DESC, "
    "timepoints_responded DESC, locus_tag ASC, group_key ASC"
)


def _grp_nospace(s: str) -> str:
    return re.sub(r"\s+", "", s)


def _grp_onespace(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _grp_return_block(cypher: str) -> str:
    """Text of the final RETURN clause (up to end)."""
    return cypher.rsplit("RETURN", 1)[1]


class TestGroupKeyExprTimepoint:
    def test_timepoint_key_expr(self):
        _, gk = _group_key_expr("timepoint")
        assert _grp_nospace(_GRP_TP_KEY) in _grp_nospace(gk)

    def test_timepoint_key_coalesces_null_order_to_na(self):
        _, gk = _group_key_expr("timepoint")
        assert "coalesce(toString(r.time_point_order), 'na')" in _grp_onespace(gk)

    def test_timepoint_has_no_unwind(self):
        unwind, _ = _group_key_expr("timepoint")
        assert "UNWIND" not in unwind

    def test_invalid_group_by_message_lists_three_values(self):
        with pytest.raises(ValueError) as exc:
            _group_key_expr("bad")
        msg = str(exc.value)
        for v in ("treatment_type", "experiment", "timepoint"):
            assert v in msg


class TestBuildGeneResponseProfileEnvelopeTimepoint:
    def _cy(self, **kw):
        cypher, _ = build_gene_response_profile_envelope(
            locus_tags=["PMM1390"], organism_name=_GRP_MED4, **kw)
        return cypher

    def test_timepoint_group_by_accepted(self):
        assert "group_totals" in self._cy(group_by="timepoint")

    def test_timepoint_unwinds_time_point_orders(self):
        cy = self._cy(group_by="timepoint")
        # orders list (null / empty -> [null]) bound first, then UNWIND its range
        assert re.search(r"e2\.time_point_orders\s+END\s+AS\s+_tpos", cy), cy
        assert re.search(
            r"UNWIND\s+range\(\s*0\s*,\s*size\(_tpos\)\s*-\s*1\s*\)", cy), cy

    def test_timepoint_empty_orders_fallback_to_na(self):
        """[] orders must not drop the experiment (range(0, -1) is empty)."""
        cy = self._cy(group_by="timepoint")
        assert re.search(
            r"CASE WHEN size\(coalesce\(e2\.time_point_orders,\s*\[\]\)\)\s*=\s*0"
            r"\s+THEN\s+\[null\]", cy), cy

    def test_timepoint_null_orders_fallback_to_na(self):
        cy = self._cy(group_by="timepoint")
        # an experiment with null time_point_orders still emits one
        # `<experiment_id>|na` total — needs a coalesce + 'na' key part
        assert "'na'" in cy
        assert re.search(r"coalesce\([^)]*time_point_orders", cy), cy

    def test_timepoint_group_totals_carry_timepoint_fields(self):
        ns = _grp_nospace(self._cy(group_by="timepoint"))
        for key in ("timepoint:", "timepoint_hours:", "experiment_id:",
                    "experiment_ids:"):
            assert key in ns, key

    def test_timepoint_group_totals_key_uses_experiment_and_order(self):
        ns = _grp_nospace(self._cy(group_by="timepoint"))
        assert "e2.id+'|'+" in ns

    @pytest.mark.parametrize("gb", ["treatment_type", "experiment", "timepoint"])
    def test_group_totals_carry_experiment_ids_every_grain(self, gb):
        cy = self._cy(group_by=gb)
        totals = cy.split("AS group_totals", 1)[0]
        assert "experiment_ids:" in _grp_nospace(totals)

    def test_invalid_group_by_message_lists_three_values(self):
        with pytest.raises(ValueError) as exc:
            self._cy(group_by="invalid")
        for v in ("treatment_type", "experiment", "timepoint"):
            assert v in str(exc.value)


class TestBuildGeneResponseProfileBreadthOrder:
    def _cy(self, **kw):
        cypher, _ = build_gene_response_profile(
            locus_tags=["PMM1390"], organism_name=_GRP_MED4, **kw)
        return cypher

    @pytest.mark.parametrize("gb", ["treatment_type", "experiment", "timepoint"])
    def test_final_order_by_is_breadth_then_locus_then_group(self, gb):
        cy = _grp_onespace(self._cy(group_by=gb))
        assert cy.endswith(_GRP_ORDER), cy[-200:]

    @pytest.mark.parametrize("kw", [{}, {"limit": 5, "offset": 2}])
    def test_pass2_carries_breadth_keys(self, kw):
        cy = self._cy(**kw)
        parts = cy.split("MATCH")
        assert len(parts) >= 3
        # text between pass 1's ORDER BY / paging and pass 2's MATCH
        bridge = parts[1].rsplit("g.locus_tag ASC", 1)[1]
        for key in ("groups_responded", "experiments_responded",
                    "timepoints_responded"):
            assert key in bridge, (key, bridge)
        # every WITH of pass 2 must carry the keys, or the final ORDER BY breaks
        pass2 = "MATCH".join(parts[2:]).split("RETURN")[0]
        withs = pass2.split("WITH")[1:]
        assert withs
        for w in withs:
            for key in ("groups_responded", "experiments_responded",
                        "timepoints_responded"):
                assert key in w, (key, w)


class TestBuildGeneResponseProfileEdgeKeys:
    def test_shape(self):
        from multiomics_explorer.kg.queries_lib import (
            build_gene_response_profile_edge_keys)
        cy, params = build_gene_response_profile_edge_keys(
            locus_tags=["PMM0815"], experiment_ids=["E1"])
        assert "g.locus_tag IN $locus_tags" in cy
        assert "e.id IN $experiment_ids" in cy
        assert "low_signal_reason" not in cy  # low-signal edges count
        assert "timepoint_order: r.time_point_order" in cy
        assert "ORDER BY locus_tag" in cy
        assert params == {"locus_tags": ["PMM0815"], "experiment_ids": ["E1"]}


class TestBuildGeneResponseProfileTimepoint:
    def _cy(self, **kw):
        cypher, _ = build_gene_response_profile(
            locus_tags=["PMM1390"], organism_name=_GRP_MED4, **kw)
        return cypher

    def test_timepoint_group_key_in_both_passes(self):
        ns = _grp_nospace(self._cy(group_by="timepoint"))
        assert ns.count(_grp_nospace(_GRP_TP_KEY)) >= 2

    @pytest.mark.parametrize("col", [
        "timepoint", "timepoint_order", "timepoint_hours", "experiment_id"])
    def test_timepoint_return_adds_columns(self, col):
        ret = _grp_return_block(self._cy(group_by="timepoint"))
        assert re.search(rf"\b{col}\b", ret), (col, ret)

    @pytest.mark.parametrize("gb", ["treatment_type", "experiment"])
    def test_other_grains_return_no_timepoint_columns(self, gb):
        ret = _grp_return_block(self._cy(group_by=gb))
        for col in ("timepoint", "timepoint_order", "timepoint_hours",
                    "experiment_id"):
            assert not re.search(rf"\b{col}\b", ret), (gb, col)

    def test_timepoint_keeps_existing_columns(self):
        cy = self._cy(group_by="timepoint")
        for col in ["group_key", "experiments_tested", "experiments_up",
                    "timepoints_tested", "rank_ups", "log2fcs_down",
                    "experiment_ids"]:
            assert col in cy

    def test_invalid_group_by_message_lists_three_values(self):
        with pytest.raises(ValueError) as exc:
            self._cy(group_by="invalid")
        for v in ("treatment_type", "experiment", "timepoint"):
            assert v in str(exc.value)


# ---------------------------------------------------------------------------
# list_organisms assembly quality
# (docs/tool-specs/list-organisms-assembly-quality.md)
# ---------------------------------------------------------------------------
_LOAQ_COMPACT_COLS = (
    "assembly_level", "assembly_status",
    "checkm_completeness", "checkm_contamination",
)
_LOAQ_VERBOSE_COLS = (
    "assembly_name", "assembly_release_date", "assembly_report_date",
    "assembly_suppression_reason", "assembly_current_accession",
    "genome_length", "contig_count", "contig_n50", "gc_percent",
    "checkm_marker_set", "checkm_marker_set_rank", "checkm_version",
)


def _loaq_builders():
    from multiomics_explorer.kg.queries_lib import (
        build_list_organisms, build_list_organisms_capability,
        build_list_organisms_summary,
    )
    return {
        "detail": build_list_organisms,
        "summary": build_list_organisms_summary,
        "capability": build_list_organisms_capability,
    }


class TestBuildListOrganismsAssemblyQuality:
    @pytest.mark.parametrize("which", ["detail", "summary", "capability"])
    def test_assembly_levels_filter_in_where(self, which):
        builder = _loaq_builders()[which]
        cypher, params = builder(assembly_levels=["complete_genome"])
        assert "o.assembly_level IN $assembly_levels" in cypher
        assert params["assembly_levels"] == ["complete_genome"]

    @pytest.mark.parametrize("which", ["detail", "summary", "capability"])
    def test_assembly_levels_default_none(self, which):
        import inspect
        builder = _loaq_builders()[which]
        sig = inspect.signature(builder)
        assert "assembly_levels" in sig.parameters
        assert sig.parameters["assembly_levels"].default is None
        _, params = builder()
        assert params.get("assembly_levels") is None

    @pytest.mark.parametrize("which", ["detail", "summary", "capability"])
    def test_empty_assembly_levels_is_no_filter(self, which):
        builder = _loaq_builders()[which]
        cypher, params = builder(assembly_levels=[])
        assert "$assembly_levels" not in cypher
        assert "assembly_levels" not in params

    @pytest.mark.parametrize("which", ["detail", "summary", "capability"])
    def test_assembly_filter_combines_with_other_filters(self, which):
        builder = _loaq_builders()[which]
        cypher, params = builder(
            organism_names_lc=["prochlorococcus med4"],
            compartment="whole_cell",
            assembly_levels=["contig", "scaffold"],
        )
        assert "o.assembly_level IN $assembly_levels" in cypher
        assert "$compartment IN coalesce(o.compartments, [])" in cypher
        assert params["assembly_levels"] == ["contig", "scaffold"]
        assert params["organism_names_lc"] == ["prochlorococcus med4"]

    def test_detail_compact_columns(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms
        cypher, _ = build_list_organisms()
        for col in _LOAQ_COMPACT_COLS:
            assert f"o.{col} AS {col}" in cypher, col

    def test_detail_compact_excludes_verbose_columns(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms
        cypher, _ = build_list_organisms(verbose=False)
        for col in _LOAQ_VERBOSE_COLS:
            assert f"AS {col}" not in cypher, col

    def test_detail_verbose_adds_columns(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms
        cypher, _ = build_list_organisms(verbose=True)
        for col in _LOAQ_VERBOSE_COLS:
            assert f"o.{col} AS {col}" in cypher, col
        # compact columns stay in verbose mode too
        for col in _LOAQ_COMPACT_COLS:
            assert f"o.{col} AS {col}" in cypher, col

    def test_detail_compact_columns_not_coalesced(self):
        """Sparse fields: null must survive to the api strip, not become 0/''."""
        from multiomics_explorer.kg.queries_lib import build_list_organisms
        cypher, _ = build_list_organisms(verbose=True)
        for col in (*_LOAQ_COMPACT_COLS, *_LOAQ_VERBOSE_COLS):
            assert f"coalesce(o.{col}" not in cypher, col

    def test_summary_returns_assembly_frequencies(self):
        from multiomics_explorer.kg.queries_lib import build_list_organisms_summary
        cypher, _ = build_list_organisms_summary()
        assert "collect(o.assembly_level)" in cypher
        assert "collect(o.assembly_status)" in cypher
        assert "AS by_assembly_level" in cypher
        assert "AS by_assembly_status" in cypher
        assert "apoc.coll.frequencies" in cypher

    def test_capability_does_not_project_assembly_columns(self):
        """Capability projection stays minimal — filter only."""
        from multiomics_explorer.kg.queries_lib import build_list_organisms_capability
        cypher, _ = build_list_organisms_capability(
            assembly_levels=["complete_genome"])
        for col in _LOAQ_VERBOSE_COLS:
            assert f"AS {col}" not in cypher, col


# ---------------------------------------------------------------------------
# DE asterisk marks + provenance surface (RED) —
# docs/tool-specs/2026-12-02-de-marks-provenance-surface.md
# ---------------------------------------------------------------------------

import multiomics_explorer.kg.queries_lib as _qlmk  # noqa: E402

_MK_WARNED_PROVENANCE = {
    "adjusted_p_value_is_significance_mark",
    "significance_rule_differs_from_paper",
    "sign_reversed_by_kg",
}


def _mk_norm(cypher):
    return " ".join(cypher.split())


class TestBuildDifferentialExpressionByGeneSignificanceMark:
    """Detail rows carry the asterisk mark + its q bound (compact and verbose)."""

    @pytest.mark.parametrize("verbose", [False, True])
    def test_detail_returns_mark_columns(self, verbose):
        cypher, _ = _qlmk.build_differential_expression_by_gene(
            organism_names=["MED4"], verbose=verbose)
        n = _mk_norm(cypher)
        assert "r.significance_mark AS significance_mark" in n
        assert "r.adjusted_p_value_below AS adjusted_p_value_below" in n

    @pytest.mark.parametrize("verbose", [False, True])
    def test_detail_mark_columns_once_and_not_coalesced(self, verbose):
        """Sparse: null must reach the api pop, not become 0."""
        cypher, _ = _qlmk.build_differential_expression_by_gene(
            organism_names=["MED4"], verbose=verbose)
        n = _mk_norm(cypher)
        assert n.count("AS significance_mark") == 1
        assert n.count("AS adjusted_p_value_below") == 1
        assert "coalesce(r.significance_mark" not in n
        assert "coalesce(r.adjusted_p_value_below" not in n

    def test_padj_column_unchanged(self):
        cypher, _ = _qlmk.build_differential_expression_by_gene(
            organism_names=["MED4"])
        assert "r.adjusted_p_value AS padj" in _mk_norm(cypher)


class TestBuildDifferentialExpressionByGeneSummaryByExperimentMarks:
    """Per-experiment rows_by_significance_mark (APOC frequencies of the
    per-time-point mark lists; nulls drop out of collect)."""

    def _cypher(self, **kw):
        kw.setdefault("organism_names", ["MED4"])
        cypher, _ = (
            _qlmk.build_differential_expression_by_gene_summary_by_experiment(**kw))
        return _mk_norm(cypher)

    def test_collects_marks_per_timepoint(self):
        n = self._cypher()
        assert "collect(r.significance_mark) AS tp_marks" in n

    def test_experiment_map_has_rows_by_significance_mark(self):
        n = self._cypher()
        assert "rows_by_significance_mark" in n
        assert re.search(
            r"apoc\.coll\.frequencies\(\s*apoc\.coll\.flatten\(\s*"
            r"collect\(\s*tp_marks\s*\)\s*\)\s*\)", n), n
        assert re.search(
            r"rows_by_significance_mark\s*:\s*rows_by_significance_mark", n) or (
            "AS rows_by_significance_mark" in n), n

    def test_no_per_timepoint_mark_rollup(self):
        """Per experiment only: timepoint maps do not carry marks."""
        n = self._cypher()
        m = re.search(r"collect\(\{timepoint:.*?\}\)\s*AS timepoints", n)
        assert m, n
        assert "mark" not in m.group(0)

    def test_marks_respect_filters(self):
        """Same WHERE as rows_by_status: the significant_only filter applies."""
        cypher, params = (
            _qlmk.build_differential_expression_by_gene_summary_by_experiment(
                organism_names=["MED4"], significant_only=True))
        n = _mk_norm(cypher)
        assert "collect(r.significance_mark) AS tp_marks" in n
        assert "expression_status" in n.split("collect(r.significance_mark)")[0]

    def test_existing_rows_by_status_kept(self):
        n = self._cypher()
        assert "rows_by_status" in n


class TestBuildExperimentCaveatsProvenance:
    """build_experiment_caveats: also returns fold_change_provenance and
    matches a caveat OR a warned provenance value (D1)."""

    def _build(self, ids=("e1", "e2")):
        return _qlmk.build_experiment_caveats(experiment_ids=list(ids))

    def test_returns_fold_change_provenance(self):
        cypher, _ = self._build()
        n = _mk_norm(cypher)
        assert "AS fold_change_provenance" in n
        assert "AS data_caveats" in n
        assert "AS experiment_id" in n

    def test_warned_values_passed_as_param(self):
        cypher, params = self._build()
        hits = [k for k, v in params.items()
                if k != "experiment_ids" and isinstance(v, (list, tuple, set))
                and set(v) == _MK_WARNED_PROVENANCE]
        assert len(hits) == 1, params
        assert f"${hits[0]}" in cypher

    def test_computed_by_kg_not_warned(self):
        cypher, params = self._build()
        assert "computed_by_kg" not in cypher
        for v in params.values():
            if isinstance(v, (list, tuple, set)):
                assert "computed_by_kg" not in v
        for value in _MK_WARNED_PROVENANCE:
            # values come from the param, not inlined literals
            assert value not in cypher

    def test_where_caveat_or_provenance(self):
        cypher, params = self._build()
        n = _mk_norm(cypher)
        assert "e.id IN $experiment_ids" in n
        assert "size(coalesce(e.data_caveats, [])) > 0" in n
        assert "coalesce(e.fold_change_provenance, [])" in n
        assert " OR " in n
        # the OR is inside the experiment_ids conjunction, not around it
        where = n.split("WHERE", 1)[1].split("RETURN", 1)[0]
        assert re.search(r"AND\s*\(", where), where
        assert params["experiment_ids"] == ["e1", "e2"]

    def test_order_by_experiment_id(self):
        cypher, _ = self._build()
        assert "ORDER BY experiment_id" in _mk_norm(cypher)


# ---------------------------------------------------------------------------
# gene_set_enrichment (docs/tool-specs/gene-set-enrichment.md, KG
# dependencies): identity of the caller's set members in one organism.
# Locus tags the builder does not return -> api `not_found_genes`.
# Imported inside each test so the module imports before the builder exists.
# ---------------------------------------------------------------------------


class TestBuildGeneSetMembers:
    _TAGS = ["PMM0001", "PMM1375", "FAKE_TAG"]
    _ORG = "Prochlorococcus MED4"

    def _build(self, **kw):
        from multiomics_explorer.kg.queries_lib import build_gene_set_members
        kw.setdefault("locus_tags", list(self._TAGS))
        kw.setdefault("organism_name", self._ORG)
        return build_gene_set_members(**kw)

    def test_returns_cypher_and_params(self):
        cypher, params = self._build()
        assert isinstance(cypher, str)
        assert isinstance(params, dict)

    def test_params_carry_both_inputs(self):
        _, params = self._build()
        assert params["locus_tags"] == self._TAGS
        assert params["organism_name"] == self._ORG

    def test_inputs_are_parameters_not_literals(self):
        cypher, _ = self._build()
        assert self._ORG not in cypher
        assert "PMM1375" not in cypher
        assert "$locus_tags" in cypher
        assert "$organism_name" in cypher

    def test_matches_gene_in_organism(self):
        cypher, _ = self._build()
        assert "MATCH (g:Gene" in cypher
        assert "organism_name" in cypher
        assert "g.locus_tag IN $locus_tags" in cypher

    def test_return_columns(self):
        cypher, _ = self._build()
        ret = cypher.split("RETURN", 1)[1]
        for col in ("AS locus_tag", "AS gene_name", "AS product"):
            assert col in ret, col

    def test_order_by_locus_tag(self):
        cypher, _ = self._build()
        assert re.search(r"ORDER BY\s+locus_tag", cypher), cypher

    def test_read_only(self):
        cypher, _ = self._build()
        for kw in ("CREATE", "MERGE", "SET ", "DELETE"):
            assert kw not in cypher.upper().replace("OFFSET", ""), kw
