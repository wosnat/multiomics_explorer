"""Per-tool degenerate-input scenarios for the corner-case matrix.

Each builder returns a list of Scenario tuples. A tool's baseline call is the
minimal valid invocation; each scenario substitutes ONE degenerate value.
"""
from dataclasses import dataclass, field
from fastmcp.exceptions import ToolError
from tests.integration.edge_cases import fixtures as fx


# TCDB cleanup surface exemplars (docs/tool-specs/tcdb-cleanup-surface.md),
# verified on the target build (KG feat/post-3a-fixes) 2026-10-24:
#   MATCH (g:Gene {organism_name:'Prochlorococcus MED4'})-[r:Gene_has_tcdb_family
#     {tcdb_gate:'annotated'}]->(a:TcdbFamily)
#   WHERE a.level_kind IN ['tc_family','tc_subfamily'] AND NOT EXISTS {
#     MATCH (g)-[:Gene_has_tcdb_family {tcdb_gate:'annotated'}]->(d)
#     WHERE (d)-[:Tcdb_family_is_a_tcdb_family*1..4]->(a) }
#   WITH g, collect(DISTINCT a.id) AS starts WHERE starts = ['tcdb:3.A.1']
#     AND NOT EXISTS { MATCH (g)-[:Gene_has_tcdb_family {tcdb_gate:'direct'}]->() }
#   RETURN g.locus_tag  -> PMM0449 ccmA, PMM0450, PMM0913, PMM0977.
# TODO(absorb): re-check these four pins with the fixture guards when the
# rebuild is absorbed (they are KG-state, not code).
_ORTHOPHOSPHATE_ID = "kegg.compound:C00009"   # 0 direct MED4 genes; hint > 0
_PSTS_LOCUS = "PMM0710"                       # direct 3.A.1.7.6 under 3.A.1.7 -> no walk (rule 3)
_URTA_LOCUS = "PMM0970"                       # direct 3.A.1.4.4/.5 under 3.A.1.4 -> no walk (rule 3)
_PHND_LOCUS = "PMM0673"                       # family-only: walks tcdb:3.A.1.9 -> orthophosphate
_ABC_ONLY_WALK_START_LOCUS = "PMM0449"        # only walk start = tcdb:3.A.1 (capped)
_BELOW_GATE_ONLY_LOCUS = "PMM0024"            # thiL: one below_gate tier-3 edge
_WEAK_ON_TOP_LOCUS = "PMM0125"                # ecfA1: 8 annotated + 4 below_gate edges

# 2d.7a single-organism gates (docs/tool-specs/2d7-single-organism-gates.md).
# Locus tags are KG-unique, so a mixed-organism batch without `organism` is a
# plain union of per-gene rows on gene_ontology_terms / gene_clusters_by_gene
# / gene_derived_metrics, and a ToolError on metabolites_by_gene. Pinned on
# the release KG alpha.9 (2026-11-18):
#   MATCH (g:Gene {locus_tag:$lt}) RETURN g.organism_name
#   PMM0001, PMM0370 -> Prochlorococcus MED4; PMT0419, PMT0856 -> MIT9313.
#   PMM0001 / PMT0419 carry GO terms + DM rows; PMM0370 (5) / PMT0856 (3)
#   carry Gene_in_gene_cluster edges (PMT0419 has none).
_2D7_MIXED_ORG_BATCH = ["PMM0001", "PMT0419"]
_2D7_MIXED_ORG_CLUSTER_BATCH = ["PMM0370", "PMT0856"]
_2D7_ALL_UNKNOWN = [fx.UNKNOWN_LOCUS, ""]

# 2d.4 genes_by_ontology across organisms
# (docs/tool-specs/2d4-genes-by-ontology-cross-organism.md, "Degenerate
# inputs"). Pinned on the release KG alpha.9 (2026-11-18):
#   MATCH (t:KeggTerm {id:'kegg.pathway:ko00140'})
#   OPTIONAL MATCH (t)<-[:Kegg_term_is_a_kegg_term*0..]-()<-[:Gene_has_kegg_ko]-(g:Gene)
#   RETURN count(DISTINCT g)  -> 0 (Steroid hormone biosynthesis, no genome)
#   MATCH (t:InterproEntry) WHERE t.id IN $hli
#   RETURN t.id, t.interpro_type, t.gene_count, t.organism_count
#     -> IPR063966 FAMILY 500 genes / 102 strains; IPR054650 FAMILY 100 / 100
_2D4_GENELESS_KEGG_TERM = "kegg.pathway:ko00140"
_2D4_HLI_TERMS = ["interpro:IPR063966", "interpro:IPR054650"]
_2D4_UNKNOWN_ORG = "nope_2d4_organism"

# 2d.14 warnings envelope (docs/tool-specs/warnings-envelope-2d14.md):
# resolve_gene with an organism that resolves to no OrganismTaxon.
_2D14_UNKNOWN_ORG = "nope_2d14_organism"

# kegg_module ontology (docs/tool-specs/kegg-module-ontology.md). Pinned on
# the dev KG built_at 2026-11-18T22:37:52Z:
#   MATCH (t:KeggModule {id:$id})
#   OPTIONAL MATCH (t)<-[:Kegg_module_is_a_kegg_module*0..]-(:KeggModule)
#     <-[:Kegg_term_in_kegg_module]-(:KeggTerm)<-[:Gene_has_kegg_ko]-
#     (g:Gene {organism_name:'Prochlorococcus MED4'})
#   RETURN count(DISTINCT g)  -> 0 (subclass gene_count 185 KG-wide)
_KM_CLASS_NO_MED4_GENES = (
    "kegg.module:pathway_modules.energy_metabolism.nitrogen_metabolism")

# Backlog 2.8 organism resolver exact-first
# (docs/tool-specs/organism-resolver-exact-first.md). Two gene-bearing strain
# names are substrings of others; an exact canonical name must now select
# exactly one strain (no ambiguity raise, no pooling). Dev KG 2026-11-19:
#   MATCH (o:OrganismTaxon) WHERE o.preferred_name IN [$PAC1, 'Prochlorococcus
#     EQPAC1', $ALTDE, 'Alteromonas mediterranea AltDE1'] RETURN
#     o.preferred_name, o.gene_count  -> 2317 / 1990 / 3817 / 4238
#   'Escherichia coli' is an OrganismTaxon with gene_count 0 (gene-less).
#   eggnog:46530@72275 has members in AltDE and AltDE1.
_28_PAC1 = "Prochlorococcus PAC1"
_28_ALTDE = "Alteromonas mediterranea AltDE"
_28_GENELESS = "Escherichia coli"
_28_ALT_GROUP = "eggnog:46530@72275"


@dataclass
class Scenario:
    label: str
    kwargs: dict
    expects_error: type | None = None
    input_ids: list = field(default_factory=list)


def genes_by_ontology_scenarios():
    return [
        # 2.8: exact colliding strain name resolves (no ambiguity raise).
        Scenario(
            "colliding_name_exact_pac1",
            dict(ontology="kegg", level=1, organism=_28_PAC1)),
        Scenario(
            "genome_only_organism",
            dict(ontology="cyanorak_role",
                 term_ids=["cyanorak.role:D.1.5"],
                 organism=fx.GENOME_ONLY_ORGANISM)),
        Scenario(
            "expression_layer_empty_organism",
            dict(ontology="cyanorak_role",
                 term_ids=["cyanorak.role:D.1.5"],
                 organism=fx.EXPRESSION_LAYER_EMPTY_ORGANISM)),
        Scenario(
            # 'go' is not a valid ontology key — split into go_bp/go_mf/go_cc
            # (scenario fix). go:9999999 is an unknown term within go_bp.
            "unknown_term",
            dict(ontology="go_bp", term_ids=[fx.UNKNOWN_ONTOLOGY_TERM],
                 organism=fx.CONTROL_ORGANISM),
            input_ids=[fx.UNKNOWN_ONTOLOGY_TERM]),
        # --- annotation-trust surface (PR 3a) ---
        Scenario(
            # KEGG edges carry sources + evidence only — max_tier is not one
            # of its axes, so validation must raise before any query runs.
            "unsupported_trust_axis",
            dict(ontology="kegg", organism=fx.CONTROL_ORGANISM, level=1,
                 max_tier=2),
            expects_error=ToolError),
        Scenario(
            "call_class_on_non_merops",
            dict(ontology="tcdb", organism=fx.CONTROL_ORGANISM, level=2,
                 call_class=["peptidase"]),
            expects_error=ToolError),
        Scenario(
            "interpro_type_on_non_interpro",
            dict(ontology="tcdb", organism=fx.CONTROL_ORGANISM, level=2,
                 interpro_type="FAMILY"),
            expects_error=ToolError),
        Scenario(
            # tier is null on eggNOG-only TCDB edges; max_tier keeps them and
            # the envelope must show the explicit "null" bucket + a warning.
            "max_tier_keeps_tier_null_rows",
            dict(ontology="tcdb", organism=fx.CONTROL_ORGANISM, level=2,
                 max_tier=3)),
        Scenario(
            # every MEROPS row in a cyanobacterium is a dead homolog at most —
            # filtering to peptidase can legitimately empty the result.
            "call_class_zero_rows",
            dict(ontology="merops", organism=fx.GENOME_ONLY_ORGANISM, level=0,
                 call_class=["peptidase"])),
        Scenario(
            "interpro_stratum_with_no_terms",
            dict(ontology="interpro", organism=fx.GENOME_ONLY_ORGANISM,
                 level=0, interpro_type="PTM")),
        Scenario(
            # TCDB cleanup G3: TCDB no longer carries evidence_score, so the
            # filter is an unsupported axis (documented raise).
            "min_evidence_score_on_tcdb_unsupported",
            dict(ontology="tcdb", organism=fx.CONTROL_ORGANISM, level=2,
                 min_evidence_score=0.5),
            expects_error=ToolError),
        Scenario(
            "include_weak_tcdb_hits",
            dict(ontology="tcdb", organism=fx.CONTROL_ORGANISM, level=2,
                 include_weak_tcdb_hits=True)),
        Scenario(
            # The switch is a documented no-op off TCDB.
            "include_weak_tcdb_hits_non_tcdb_noop",
            dict(ontology="cyanorak_role", organism=fx.CONTROL_ORGANISM,
                 level=1, include_weak_tcdb_hits=True)),
        Scenario(
            # tcdb:8.A.159 carries only below_gate diamond_tier edges in MED4
            # (verified 2026-10-24), so an eggnog filter matches nothing ->
            # empty envelope, never a raise.
            "tcdb_call_matches_nothing",
            dict(ontology="tcdb", organism=fx.CONTROL_ORGANISM,
                 term_ids=["tcdb:8.A.159"], tcdb_call=["eggnog"],
                 min_gene_set_size=0)),
        Scenario(
            "tcdb_call_on_non_tcdb_ontology",
            dict(ontology="kegg", organism=fx.CONTROL_ORGANISM, level=1,
                 tcdb_call=["eggnog"]),
            expects_error=ToolError),
        Scenario(
            "ncbifam_genome_only_organism",
            dict(ontology="ncbifam", organism=fx.GENOME_ONLY_ORGANISM,
                 level=0)),
        Scenario(
            # A facet must narrow term_ids mode too — enrichment forces the
            # caller to name an InterPro stratum, so it cannot be a no-op
            # here. A stratum that matches none of the input terms is an
            # empty envelope, not an error.
            "term_ids_with_a_facet_that_matches_nothing",
            dict(ontology="interpro", organism=fx.CONTROL_ORGANISM,
                 term_ids=["interpro:IPR027417"], interpro_type="PTM",
                 min_gene_set_size=0)),
        Scenario(
            "term_ids_with_a_facet_the_ontology_does_not_own",
            dict(ontology="interpro", organism=fx.CONTROL_ORGANISM,
                 term_ids=["interpro:IPR027417"], tree="transporters"),
            expects_error=ToolError),
        Scenario(
            # Compact (default) mode must still carry the trust envelope:
            # by_tier's null bucket and the tier-null auto-warning are the
            # only place a compact reader meets tier at all.
            "tier_null_bucket_visible_in_compact",
            dict(ontology="tcdb", organism=fx.CONTROL_ORGANISM, level=2,
                 max_tier=3, verbose=False)),
        # --- 2d.4 across organisms: the spec's "Degenerate inputs" table ---
        Scenario(
            "organism_empty_list",
            dict(ontology="kegg", organism=[], level=1),
            expects_error=ToolError),
        Scenario(
            # every list entry unknown -> empty envelope, no raise
            "organism_list_all_unknown",
            dict(ontology="kegg", organism=[_2D4_UNKNOWN_ORG], level=1)),
        Scenario(
            "organism_list_known_plus_unknown",
            dict(ontology="interpro", organism=["MED4", _2D4_UNKNOWN_ORG],
                 term_ids=_2D4_HLI_TERMS, interpro_type="FAMILY")),
        Scenario(
            "organism_list_duplicate_spellings",
            dict(ontology="interpro",
                 organism=["MED4", fx.CONTROL_ORGANISM],
                 term_ids=_2D4_HLI_TERMS, interpro_type="FAMILY")),
        Scenario(
            # ALL organisms, a term no genome carries -> empty envelope,
            # organisms_without_genes = every organism with genes.
            "all_organisms_term_with_no_genes",
            dict(ontology="kegg", term_ids=[_2D4_GENELESS_KEGG_TERM],
                 summary=True)),
        Scenario(
            "organism_str_unknown",
            dict(ontology="kegg", organism=_2D4_UNKNOWN_ORG, level=1),
            expects_error=ToolError),
        Scenario(
            # a single string must name ONE organism (matches 11 here)
            "organism_str_matches_several",
            dict(ontology="kegg", organism="Alteromonas", level=1),
            expects_error=ToolError),
        Scenario(
            "cross_organism_offset_past_end",
            dict(ontology="interpro", organism=["Prochlorococcus"],
                 term_ids=_2D4_HLI_TERMS, interpro_type="FAMILY",
                 offset=fx.OFFSET_PAST_END)),
        Scenario(
            # presence answer across every strain (the 2d.4 origin); a small
            # detail page, not summary=True: the harness reads empty results
            # as an empty match (summary coverage: test_gbo_cross_organism_live)
            "all_organisms_hli_presence_page",
            dict(ontology="interpro", term_ids=_2D4_HLI_TERMS,
                 interpro_type="FAMILY", limit=5)),
        # --- kegg_module ontology + 2d.10 bridged walk-down ---
        Scenario(
            # A module class with genes KG-wide but none in MED4: the
            # bridged walk-down head yields no rows -> empty envelope.
            "kegg_module_class_with_no_genes_in_organism",
            dict(ontology="kegg_module", organism=fx.CONTROL_ORGANISM,
                 term_ids=[_KM_CLASS_NO_MED4_GENES], min_gene_set_size=0)),
        Scenario(
            # module_type narrows term_ids mode on the input term: a
            # 'pathway' class filtered to 'signature' matches nothing.
            "kegg_module_term_ids_with_a_facet_that_matches_nothing",
            dict(ontology="kegg_module", organism=fx.CONTROL_ORGANISM,
                 term_ids=[_KM_CLASS_NO_MED4_GENES], module_type="signature",
                 min_gene_set_size=0)),
        Scenario(
            "module_type_on_non_kegg_module_ontology",
            dict(ontology="kegg", organism=fx.CONTROL_ORGANISM, level=1,
                 module_type="pathway"),
            expects_error=ToolError),
    ]


def gene_overview_scenarios():
    # gene_overview is gene-only: locus_tags are globally unique, no `organism`
    # param (scenario fix — see Task 3.1 triage).
    return [
        Scenario(
            "unknown_locus",
            dict(locus_tags=[fx.UNKNOWN_LOCUS]),
            input_ids=[fx.UNKNOWN_LOCUS]),
        Scenario(
            "mixed_batch",
            dict(locus_tags=fx.MIXED_LOCUS_BATCH),
            input_ids=fx.MIXED_LOCUS_BATCH),
        Scenario(
            "gene_no_de",
            dict(locus_tags=[fx.GENE_NO_DE]),
            input_ids=[fx.GENE_NO_DE]),
        # --- annotation-trust surface (PR 3a) ---
        Scenario(
            # Cyanobacterial gene with no MEROPS / NCBIfam signal: the new
            # columns must default ([] / 0) and merops_evidence_score_max
            # must stay null rather than coalescing to 0.
            "gene_without_protease_or_family_signal",
            dict(locus_tags=[fx.GENE_NO_DE]),
            input_ids=[fx.GENE_NO_DE]),
        Scenario(
            "gene_with_merops_call",
            dict(locus_tags=["MIT1002_03660"]),
            input_ids=["MIT1002_03660"]),
        # --- backlog 3.4: TCDB / CAZy family counts ---
        Scenario(
            # Alteromonas gene with CAZy calls but no TCDB call:
            # cazy_family_count=4, tcdb_family_count=0.
            "gene_with_cazy_only",
            dict(locus_tags=["HP15_1897"]),
            input_ids=["HP15_1897"]),
    ]


def differential_expression_by_gene_scenarios():
    return [
        # 2.8: exact colliding strain name (no DE edges -> empty layer);
        # a gene-less taxon raises the gene-less message.
        Scenario(
            "colliding_name_exact_pac1",
            dict(organism=_28_PAC1)),
        Scenario(
            "geneless_taxon_organism",
            dict(organism=_28_GENELESS),
            expects_error=ToolError),
        Scenario(
            "genome_only_organism",
            dict(organism=fx.GENOME_ONLY_ORGANISM)),
        Scenario(
            "expression_layer_empty_organism",
            dict(organism=fx.EXPRESSION_LAYER_EMPTY_ORGANISM)),
        Scenario(
            "gene_no_de",
            dict(organism=fx.CONTROL_ORGANISM, locus_tags=[fx.GENE_NO_DE]),
            input_ids=[fx.GENE_NO_DE]),
        Scenario(
            "offset_past_end",
            dict(organism=fx.CONTROL_ORGANISM, offset=fx.OFFSET_PAST_END)),
        # 2b.6a: unknown treatment_type -> zero rows + advisory warning,
        # never a crash; a gene with edges lands in filtered_out.
        Scenario(
            "treatment_type_filter_empty",
            dict(organism=fx.CONTROL_ORGANISM,
                 treatment_type=["no_such_treatment"])),
    ]


# --- Slice 4 (2026-08-27) fixtures ------------------------------------------
# OrganismTaxon whose four annotation rollups are all 0 (treatment taxon,
# 0 genes) -> must be EXCLUDED from list_organisms.top_annotation_capability.
# MATCH (o:OrganismTaxon) WHERE coalesce(o.peptidase_gene_count,0)=0
#   AND coalesce(o.nonpeptidase_homolog_gene_count,0)=0
#   AND coalesce(o.interpro_gene_count,0)=0 AND coalesce(o.ncbifam_gene_count,0)=0
#   RETURN o.preferred_name
# Was "Phage" until the 2026-11-29T07:02Z rebuild named the cyanophages
# (all six are gene-less treatment taxa with zero rollups).
_ALL_ZERO_ROLLUP_ORGANISM = "Prochlorococcus phage P-SSP7"
# The Steglich 2010 mRNA-decay analysis: a characterization experiment with
# `treatment_type == ['rna_decay']` (KG contract v2: dense, non-empty) — must be a
# well-formed row on both cluster tools, never a ToolError.
# MATCH (ca:ClusteringAnalysis) WHERE ca.cluster_type = 'decay_pattern' RETURN ca.id
_DECAY_ANALYSIS_ID = "clustering_analysis:gb-2010-11-5-r54:decay_clusters"
_DECAY_ANALYSIS_GENE = "PMM2072"    # MED4 gene inside one of its clusters


def list_organisms_scenarios():
    return [
        # 2.8: exact colliding name selects one strain.
        Scenario(
            "colliding_name_exact_pac1",
            dict(organism_names=[_28_PAC1]),
            input_ids=[_28_PAC1]),
        Scenario(
            "unknown_organism_name",
            dict(organism_names=["Nonexistus fakeii"]),
            input_ids=["Nonexistus fakeii"]),
        # Slice 4 (spec §8): a subset whose only member has all-zero
        # annotation rollups -> top_annotation_capability == [] but the row
        # itself is still returned (coverage counts are for reading).
        Scenario(
            "all_zero_annotation_rollups_subset",
            dict(organism_names=[_ALL_ZERO_ROLLUP_ORGANISM]),
            input_ids=[_ALL_ZERO_ROLLUP_ORGANISM]),
        # Assembly quality (docs/tool-specs/list-organisms-assembly-quality.md):
        # an unknown closed-vocab level -> empty result + warning (asserted
        # in test_list_organisms_assembly_quality.py), never a raise.
        Scenario(
            "assembly_levels_nonexistent",
            dict(assembly_levels=["nonexistent"])),
        # A gene-less treatment taxon carries no assembly -> its row omits
        # every assembly / CheckM key (sparse strip).
        Scenario(
            "treatment_taxon_no_assembly",
            dict(organism_names=[_ALL_ZERO_ROLLUP_ORGANISM], verbose=True),
            input_ids=[_ALL_ZERO_ROLLUP_ORGANISM]),
        # The filter cannot match a treatment taxon (no assembly_level).
        Scenario(
            "assembly_levels_on_treatment_taxon",
            dict(organism_names=[_ALL_ZERO_ROLLUP_ORGANISM],
                 assembly_levels=["complete_genome"]),
            input_ids=[_ALL_ZERO_ROLLUP_ORGANISM]),
    ]


# --- Batch A (Task 4.2): gene-centric tools -------------------------------

def gene_ontology_terms_scenarios():
    # Single-organism enforced; locus_tags batch. PMM1720 is a valid MED4
    # gene with no DE — still has ontology annotations (different layer), so
    # it's a benign baseline gene here. The interesting degenerate axes are
    # unknown / mixed batch (not_found) and a genome-only-organism gene set.
    return [
        Scenario(
            "unknown_locus",
            dict(locus_tags=[fx.UNKNOWN_LOCUS], organism=fx.CONTROL_ORGANISM),
            input_ids=[fx.UNKNOWN_LOCUS]),
        Scenario(
            "mixed_batch",
            dict(locus_tags=fx.MIXED_LOCUS_BATCH, organism=fx.CONTROL_ORGANISM),
            input_ids=fx.MIXED_LOCUS_BATCH),
        Scenario(
            "offset_past_end",
            dict(locus_tags=["PMM0001"], organism=fx.CONTROL_ORGANISM,
                 offset=fx.OFFSET_PAST_END)),
        # --- annotation-trust surface (PR 3a) ---
        Scenario(
            # No ontology in the set carries max_tier -> hard raise.
            "multi_ontology_all_skipped",
            dict(locus_tags=["PMM0001"], organism=fx.CONTROL_ORGANISM,
                 ontology=["kegg", "go_bp"], max_tier=2),
            expects_error=ToolError),
        Scenario(
            # Some carry it -> apply where possible, skip the rest + warn.
            "multi_ontology_partial_skip",
            dict(locus_tags=["PMM0001"], organism=fx.CONTROL_ORGANISM,
                 ontology=["tcdb", "kegg"], max_tier=2)),
        Scenario(
            "facet_owner_absent_from_set",
            dict(locus_tags=["PMM0001"], organism=fx.CONTROL_ORGANISM,
                 ontology=["kegg", "tcdb"], interpro_type="FAMILY"),
            expects_error=ToolError),
        Scenario(
            "unknown_ontology_in_list",
            dict(locus_tags=["PMM0001"], organism=fx.CONTROL_ORGANISM,
                 ontology=["not_an_ontology"]),
            expects_error=ToolError),
        # --- TCDB cleanup surface (include_superseded retired, no alias) ---
        Scenario(
            # PMM0125 ecfA1: 7 gated eggNOG subfamily rows by default; the
            # switch only ADDS its 3 below_gate best-hit system rows.
            "include_weak_tcdb_hits_tcdb_leaf",
            dict(locus_tags=[_WEAK_ON_TOP_LOCUS], organism=fx.CONTROL_ORGANISM,
                 ontology=["tcdb"], mode="leaf", include_weak_tcdb_hits=True)),
        Scenario(
            # Only below_gate edges (PMM0024 thiL, one 28.5% tier-3 hit):
            # default leaf mode returns no TCDB rows (tcdb_assignment_count=0).
            "below_gate_only_gene_default",
            dict(locus_tags=[_BELOW_GATE_ONLY_LOCUS],
                 organism=fx.CONTROL_ORGANISM, ontology=["tcdb"])),
        Scenario(
            "below_gate_only_gene_with_weak_hits",
            dict(locus_tags=[_BELOW_GATE_ONLY_LOCUS],
                 organism=fx.CONTROL_ORGANISM, ontology=["tcdb"],
                 include_weak_tcdb_hits=True)),
        Scenario(
            # thiL's only TCDB edge is diamond_tier, so an eggnog filter
            # matches nothing -> empty envelope, never a raise.
            "tcdb_call_matches_nothing",
            dict(locus_tags=[_BELOW_GATE_ONLY_LOCUS],
                 organism=fx.CONTROL_ORGANISM, ontology=["tcdb"],
                 tcdb_call=["eggnog"], include_weak_tcdb_hits=True)),
        Scenario(
            # G5 mirrors call_class: tcdb_call on a single non-TCDB ontology
            # raises.
            "tcdb_call_on_non_tcdb_ontology",
            dict(locus_tags=["PMM0001"], organism=fx.CONTROL_ORGANISM,
                 ontology=["kegg"], tcdb_call=["eggnog"]),
            expects_error=ToolError),
        Scenario(
            "merops_call_class_zero_rows",
            dict(locus_tags=["PMM0001"], organism=fx.CONTROL_ORGANISM,
                 ontology=["merops"], call_class=["peptidase"])),
        # --- 2d.7a single-organism gates ---
        Scenario(
            "mixed_organism_batch_no_organism",
            dict(locus_tags=_2D7_MIXED_ORG_BATCH),
            input_ids=_2D7_MIXED_ORG_BATCH),
        Scenario(
            "all_unknown_no_organism",
            dict(locus_tags=_2D7_ALL_UNKNOWN),
            input_ids=_2D7_ALL_UNKNOWN),
        Scenario(
            "empty_locus_tags_no_organism",
            dict(locus_tags=[]),
            expects_error=ToolError),
        Scenario(
            # rule 2: organism given + a tag from another organism raises.
            "organism_with_foreign_tag",
            dict(locus_tags=_2D7_MIXED_ORG_BATCH, organism=fx.CONTROL_ORGANISM),
            expects_error=ToolError),
        Scenario(
            "mixed_organism_batch_no_organism_rollup",
            dict(locus_tags=_2D7_MIXED_ORG_BATCH, ontology="cyanorak_role",
                 mode="rollup", level=1),
            input_ids=_2D7_MIXED_ORG_BATCH),
    ]


def gene_details_scenarios():
    # gene-only (globally-unique locus_tags), no organism param. Paginates.
    return [
        Scenario(
            "unknown_locus",
            dict(locus_tags=[fx.UNKNOWN_LOCUS]),
            input_ids=[fx.UNKNOWN_LOCUS]),
        Scenario(
            "mixed_batch",
            dict(locus_tags=fx.MIXED_LOCUS_BATCH),
            input_ids=fx.MIXED_LOCUS_BATCH),
        Scenario(
            "offset_past_end",
            dict(locus_tags=["PMM0001"], offset=fx.OFFSET_PAST_END)),
    ]


def gene_homologs_scenarios():
    # gene-only batch (no organism). not_found is the flat diagnostic; genes
    # that exist but lack OGs land in `no_groups` (not `not_matched`), so it
    # is not asserted by the batch oracle. Paginates.
    return [
        Scenario(
            "unknown_locus",
            dict(locus_tags=[fx.UNKNOWN_LOCUS]),
            input_ids=[fx.UNKNOWN_LOCUS]),
        Scenario(
            "mixed_batch",
            dict(locus_tags=fx.MIXED_LOCUS_BATCH),
            input_ids=fx.MIXED_LOCUS_BATCH),
        Scenario(
            "offset_past_end",
            dict(locus_tags=["PMM0001"], offset=fx.OFFSET_PAST_END)),
    ]


def gene_aa_sequence_scenarios():
    # Cross-organism gene batch. not_found = absent; not_matched = exists but
    # sequence null. Paginates.
    return [
        Scenario(
            "unknown_locus",
            dict(locus_tags=[fx.UNKNOWN_LOCUS]),
            input_ids=[fx.UNKNOWN_LOCUS]),
        Scenario(
            "mixed_batch",
            dict(locus_tags=fx.MIXED_LOCUS_BATCH),
            input_ids=fx.MIXED_LOCUS_BATCH),
        Scenario(
            "offset_past_end",
            dict(locus_tags=["PMM0001"], offset=fx.OFFSET_PAST_END)),
    ]


def gene_neighbors_scenarios():
    # Cross-organism anchor batch. not_found = absent; not_matched = exists
    # but lacks coordinates. No offset param (window-bounded).
    return [
        Scenario(
            "unknown_locus",
            dict(locus_tags=[fx.UNKNOWN_LOCUS]),
            input_ids=[fx.UNKNOWN_LOCUS]),
        Scenario(
            "mixed_batch",
            dict(locus_tags=fx.MIXED_LOCUS_BATCH),
            input_ids=fx.MIXED_LOCUS_BATCH),
    ]


def gene_derived_metrics_scenarios():
    # Single-organism enforced gene batch. not_found = absent; not_matched =
    # exists but no DM rows after filters. PMM1720 (no-DE gene) is a plausible
    # no-DM gene too — exercises the not_matched path on a real gene.
    return [
        Scenario(
            "unknown_locus",
            dict(locus_tags=[fx.UNKNOWN_LOCUS], organism=fx.CONTROL_ORGANISM),
            input_ids=[fx.UNKNOWN_LOCUS]),
        Scenario(
            "mixed_batch",
            dict(locus_tags=fx.MIXED_LOCUS_BATCH, organism=fx.CONTROL_ORGANISM),
            input_ids=fx.MIXED_LOCUS_BATCH),
        Scenario(
            "offset_past_end",
            dict(locus_tags=["PMM0001"], organism=fx.CONTROL_ORGANISM,
                 offset=fx.OFFSET_PAST_END)),
        # --- 2d.7a single-organism gates ---
        Scenario(
            "mixed_organism_batch_no_organism",
            dict(locus_tags=_2D7_MIXED_ORG_BATCH),
            input_ids=_2D7_MIXED_ORG_BATCH),
        Scenario(
            "all_unknown_no_organism",
            dict(locus_tags=_2D7_ALL_UNKNOWN),
            input_ids=_2D7_ALL_UNKNOWN),
        Scenario(
            "empty_locus_tags_no_organism",
            dict(locus_tags=[]),
            expects_error=ToolError),
        Scenario(
            # rule 2: organism given + a tag from another organism raises.
            "organism_with_foreign_tag",
            dict(locus_tags=_2D7_MIXED_ORG_BATCH, organism=fx.CONTROL_ORGANISM),
            expects_error=ToolError),
    ]


def gene_clusters_by_gene_scenarios():
    # Single-organism enforced gene batch. not_found = absent; not_matched =
    # exists but no cluster memberships after filters.
    return [
        Scenario(
            "unknown_locus",
            dict(locus_tags=[fx.UNKNOWN_LOCUS], organism=fx.CONTROL_ORGANISM),
            input_ids=[fx.UNKNOWN_LOCUS]),
        Scenario(
            "mixed_batch",
            dict(locus_tags=fx.MIXED_LOCUS_BATCH, organism=fx.CONTROL_ORGANISM),
            input_ids=fx.MIXED_LOCUS_BATCH),
        Scenario(
            "offset_past_end",
            dict(locus_tags=["PMM0001"], organism=fx.CONTROL_ORGANISM,
                 offset=fx.OFFSET_PAST_END)),
        # Slice 4 (spec §3.4 v1.2): the treatment-less characterization
        # analysis (treatment_type == ['rna_decay']) — was a ToolError on the
        # first KG-SYNC-006 build (null list); now a well-formed row.
        Scenario(
            "characterization_analysis_no_treatment",
            dict(locus_tags=[_DECAY_ANALYSIS_GENE], organism=fx.CONTROL_ORGANISM,
                 analysis_ids=[_DECAY_ANALYSIS_ID]),
            input_ids=[_DECAY_ANALYSIS_GENE]),
        # --- 2d.7a single-organism gates ---
        Scenario(
            "mixed_organism_batch_no_organism",
            dict(locus_tags=_2D7_MIXED_ORG_CLUSTER_BATCH),
            input_ids=_2D7_MIXED_ORG_CLUSTER_BATCH),
        Scenario(
            "all_unknown_no_organism",
            dict(locus_tags=_2D7_ALL_UNKNOWN),
            input_ids=_2D7_ALL_UNKNOWN),
        Scenario(
            "empty_locus_tags_no_organism",
            dict(locus_tags=[]),
            expects_error=ToolError),
        Scenario(
            # rule 2: organism given + a tag from another organism raises.
            "organism_with_foreign_tag",
            dict(locus_tags=_2D7_MIXED_ORG_CLUSTER_BATCH, organism=fx.CONTROL_ORGANISM),
            expects_error=ToolError),
    ]


def gene_response_profile_scenarios():
    # Gene batch summarized across DE experiments. not_found = absent;
    # genes with no expression land in `no_expression` (not `not_matched`).
    # GENE_NO_DE is the canonical no-expression gene; genome-only-organism
    # genes have no DE layer at all. Has no `total_matching` field — the
    # empty-layer oracle is shape-skipped, crash-freedom is the real check.
    return [
        Scenario(
            "unknown_locus",
            dict(locus_tags=[fx.UNKNOWN_LOCUS], organism=fx.CONTROL_ORGANISM),
            input_ids=[fx.UNKNOWN_LOCUS]),
        Scenario(
            "gene_no_de",
            dict(locus_tags=[fx.GENE_NO_DE], organism=fx.CONTROL_ORGANISM),
            input_ids=[fx.GENE_NO_DE]),
        Scenario(
            "mixed_batch",
            dict(locus_tags=fx.MIXED_LOCUS_BATCH, organism=fx.CONTROL_ORGANISM),
            input_ids=fx.MIXED_LOCUS_BATCH),
        Scenario(
            "offset_past_end",
            dict(locus_tags=["PMM0001"], organism=fx.CONTROL_ORGANISM,
                 offset=fx.OFFSET_PAST_END)),
        # spec gene-response-profile-timepoint-paralog: time-point grain on a
        # gene with no DE edge (empty response_summary, every key triaged).
        Scenario(
            "timepoint_grain_gene_no_de",
            dict(locus_tags=[fx.GENE_NO_DE], organism=fx.CONTROL_ORGANISM,
                 group_by="timepoint"),
            input_ids=[fx.GENE_NO_DE]),
        # paralog_aware on a gene with no paralog (PMM0001: build_de_table_qc_
        # target_paralogs returns paralogs=[] live 2026-11-30) — no error.
        Scenario(
            "paralog_aware_gene_without_paralogs",
            dict(locus_tags=["PMM0001"], organism=fx.CONTROL_ORGANISM,
                 group_by="experiment", paralog_aware=True)),
    ]


def resolve_gene_scenarios():
    # Single-identifier (not a batch); no not_found list — an unmatched
    # identifier yields empty results / total_matching=0. Paginates.
    return [
        Scenario(
            "unknown_identifier",
            dict(identifier=fx.UNKNOWN_LOCUS)),
        Scenario(
            "offset_past_end",
            dict(identifier="PMM0001", offset=fx.OFFSET_PAST_END)),
        # 2d.14: an organism that resolves to nothing is an empty result,
        # not an error — the envelope's `warnings` carries the signal.
        Scenario(
            "unmatched_organism",
            dict(identifier="dnaN", organism=_2D14_UNKNOWN_ORG)),
    ]


def genes_by_function_scenarios():
    # Free-text Lucene search; no batch ID input. Degenerate axes: a query
    # term that matches nothing (empty-layer shape) and offset past end.
    return [
        # 2.8: exact colliding strain name (PAC1 vs EQPAC1).
        Scenario(
            "colliding_name_exact_pac1",
            dict(search_text="photosystem", organism=_28_PAC1)),
        Scenario(
            "no_hits_search",
            dict(search_text="zzzznonexistentfunctionzzz")),
        Scenario(
            "genome_only_organism",
            dict(search_text="transport",
                 organism=fx.GENOME_ONLY_ORGANISM)),
        Scenario(
            "offset_past_end",
            dict(search_text="transport", offset=fx.OFFSET_PAST_END)),
    ]


# --- Batch B (Task 4.2): enrichment + ortholog/cluster tools --------------
#
# Real IDs discovered against the live KG (2026-06-15, branch
# fix/organism-resolver-genome-only):
#   MIT0801 metabolomics experiment (no DE layer):
#     10.1128/msystems.01261-22_kujawinski_metabolomics_0801_whole_cell
#   MED4 DE experiment:
#     10.1038/ismej.2015.36_carbon_air_0036_co2_21_med4_microarray
#   MED4 clustering analysis / cluster:
#     clustering_analysis:ismej.2011.49:med4_iron_response_clusters
#     cluster:ismej.2011.49:med4_iron_response_clusters:19
#   Homolog groups:
#     cyanorak:CK_00000364  (dnaN — core, present in many organisms)
#     cyanorak:CK_00057053  (members ONLY in MIT9515 — genome-only, no DE)

_MIT0801_METAB_EXP = (
    "10.1128/msystems.01261-22_kujawinski_metabolomics_0801_whole_cell")
_MED4_DE_EXP = (
    "10.1038/ismej.2015.36_carbon_air_0036_co2_21_med4_microarray")
_MED4_ANALYSIS = "clustering_analysis:ismej.2011.49:med4_iron_response_clusters"
_MED4_CLUSTER = "cluster:ismej.2011.49:med4_iron_response_clusters:19"
_GROUP_CORE = "cyanorak:CK_00000364"          # dnaN, broadly present
_GROUP_MIT9515_ONLY = "cyanorak:CK_00057053"  # members only in no-DE organism


def pathway_enrichment_scenarios():
    # Requires organism + experiment_ids + ontology + (level | term_ids).
    # Highest-risk empty-DE probe: MIT0801's experiment is METABOLOMICS-only,
    # so the DE foreground is empty — the enrichment must yield a well-formed
    # empty envelope, not crash on empty category/term rollups. unknown +
    # genome-only experiment both raise ValueError/ToolError (Task 4,
    # llm-review 2b.1): every requested experiment_id is unknown, so the
    # batch can't produce a well-formed envelope at all.
    return [
        Scenario(
            "expression_layer_empty_organism",
            dict(organism=fx.EXPRESSION_LAYER_EMPTY_ORGANISM,
                 experiment_ids=[_MIT0801_METAB_EXP],
                 ontology="kegg", level=1)),
        Scenario(
            "unknown_experiment",
            dict(organism=fx.CONTROL_ORGANISM,
                 experiment_ids=[fx.UNKNOWN_EXPERIMENT_ID],
                 ontology="kegg", level=1),
            expects_error=ToolError),
        Scenario(
            "genome_only_organism",
            dict(organism=fx.GENOME_ONLY_ORGANISM,
                 experiment_ids=[fx.UNKNOWN_EXPERIMENT_ID],
                 ontology="kegg", level=1),
            expects_error=ToolError),
        Scenario(
            "offset_past_end",
            dict(organism=fx.CONTROL_ORGANISM,
                 experiment_ids=[_MED4_DE_EXP],
                 ontology="kegg", level=1, offset=fx.OFFSET_PAST_END)),
        # --- annotation-trust surface (PR 3a) ---
        Scenario(
            # InterPro mixes 8 non-comparable strata; ORA over the union is
            # meaningless, so the stratum is required.
            "interpro_without_stratum",
            dict(organism=fx.CONTROL_ORGANISM,
                 experiment_ids=[_MED4_DE_EXP], ontology="interpro", level=0),
            expects_error=ToolError),
        Scenario(
            "interpro_stratum_with_no_testable_terms",
            dict(organism=fx.CONTROL_ORGANISM,
                 experiment_ids=[_MED4_DE_EXP], ontology="interpro", level=0,
                 interpro_type="PTM")),
        Scenario(
            "unsupported_trust_axis",
            dict(organism=fx.CONTROL_ORGANISM,
                 experiment_ids=[_MED4_DE_EXP], ontology="kegg", level=1,
                 max_tier=2),
            expects_error=ToolError),
        Scenario(
            # Filters shape the tested sets AND the background identically.
            "trust_filtered_background",
            dict(organism=fx.CONTROL_ORGANISM,
                 experiment_ids=[_MED4_DE_EXP], ontology="tcdb", level=2,
                 max_tier=2)),
    ]


def cluster_enrichment_scenarios():
    # Requires analysis_id + organism + ontology + (level | term_ids). An
    # analysis_id absent from the KG entirely now raises ValueError/ToolError
    # (Task 4, llm-review 2b.1). A real MED4 analysis passed under the wrong
    # organism (genome-only) is a DIFFERENT case — it exists, just not for
    # this organism — and still lands in not_matched, yielding an empty,
    # well-formed envelope (no raise).
    return [
        Scenario(
            "unknown_analysis",
            dict(analysis_id=fx.UNKNOWN_CLUSTER_ID,
                 organism=fx.CONTROL_ORGANISM, ontology="kegg", level=1),
            expects_error=ToolError),
        Scenario(
            "analysis_wrong_organism",
            dict(analysis_id=_MED4_ANALYSIS,
                 organism=fx.GENOME_ONLY_ORGANISM, ontology="kegg", level=1),
            input_ids=[_MED4_ANALYSIS]),
        # --- annotation-trust surface (PR 3a) ---
        Scenario(
            "interpro_without_stratum",
            dict(analysis_id=_MED4_ANALYSIS, organism=fx.CONTROL_ORGANISM,
                 ontology="interpro", level=0),
            expects_error=ToolError),
        Scenario(
            "unsupported_trust_axis",
            dict(analysis_id=_MED4_ANALYSIS, organism=fx.CONTROL_ORGANISM,
                 ontology="kegg", level=1, max_tier=2),
            expects_error=ToolError),
        Scenario(
            "merops_call_class_zero_rows",
            dict(analysis_id=_MED4_ANALYSIS, organism=fx.CONTROL_ORGANISM,
                 ontology="merops", level=0, call_class=["peptidase"])),
    ]


def differential_expression_by_ortholog_scenarios():
    # group_ids batch, cross-organism by design. Nested not_found_groups /
    # not_matched_groups (no flat not_found) — the oracle's batch-diagnostic
    # auto-skips, so input_ids is omitted; the real check is crash-freedom and
    # a well-formed empty envelope. The MIT9515-only group is the cross-
    # organism empty-DE probe (all members live in a genome-only strain with
    # no DE layer). unknown group + mixed batch round out the axes.
    return [
        Scenario(
            "group_members_no_de_organism",
            dict(group_ids=[_GROUP_MIT9515_ONLY])),
        Scenario(
            "unknown_group",
            dict(group_ids=[fx.UNKNOWN_HOMOLOG_GROUP])),
        Scenario(
            "mixed_batch",
            dict(group_ids=[_GROUP_CORE, fx.UNKNOWN_HOMOLOG_GROUP])),
        Scenario(
            "offset_past_end",
            dict(group_ids=[_GROUP_CORE], offset=fx.OFFSET_PAST_END)),
        # 2b.6a: unknown treatment_type -> zero rows + advisory warning.
        Scenario(
            "treatment_type_filter_empty",
            dict(group_ids=[_GROUP_CORE],
                 treatment_type=["no_such_treatment"])),
    ]


def genes_by_homolog_group_scenarios():
    # group_ids batch. Nested not_found_groups / not_matched_groups (no flat
    # not_found) — oracle batch-diagnostic auto-skips, input_ids omitted.
    # unknown group -> empty layer; mixed batch -> partial; offset past end.
    return [
        # 2.8: exact colliding strain name in the organisms list, plus an
        # entry that resolves to nothing (-> not_found_organisms).
        Scenario(
            "colliding_name_exact_altde",
            dict(group_ids=[_28_ALT_GROUP], organisms=[_28_ALTDE])),
        Scenario(
            "colliding_name_exact_altde_plus_unknown",
            dict(group_ids=[_28_ALT_GROUP],
                 organisms=[_28_ALTDE, "nope_28_organism"])),
        Scenario(
            "unknown_group",
            dict(group_ids=[fx.UNKNOWN_HOMOLOG_GROUP])),
        Scenario(
            "mixed_batch",
            dict(group_ids=[_GROUP_CORE, fx.UNKNOWN_HOMOLOG_GROUP])),
        Scenario(
            "offset_past_end",
            dict(group_ids=[_GROUP_CORE], offset=fx.OFFSET_PAST_END)),
    ]


def genes_in_cluster_scenarios():
    # cluster_ids OR analysis_id (mutually exclusive — supplying both is a
    # documented ValueError -> ToolError). Nested not_found_clusters (no flat
    # not_found) — oracle batch-diagnostic auto-skips, input_ids omitted.
    return [
        Scenario(
            "unknown_cluster",
            dict(cluster_ids=[fx.UNKNOWN_CLUSTER_ID])),
        Scenario(
            "mixed_batch",
            dict(cluster_ids=[_MED4_CLUSTER, fx.UNKNOWN_CLUSTER_ID])),
        Scenario(
            "both_inputs_raises",
            dict(cluster_ids=[_MED4_CLUSTER], analysis_id=_MED4_ANALYSIS),
            expects_error=ToolError),
        Scenario(
            "offset_past_end",
            dict(analysis_id=_MED4_ANALYSIS, offset=fx.OFFSET_PAST_END)),
        # llm-review 2b.3 Task 5: unknown analysis_id -> a well-formed
        # empty envelope with not_found_analysis set (no raise) — a scalar
        # field, not a batch list, so no input_ids here (oracle checks
        # crash-freedom + schema validity, not the batch-diagnostic path).
        Scenario(
            "unknown_analysis",
            dict(analysis_id=fx.UNKNOWN_CLUSTER_ID)),
    ]


def search_homolog_groups_scenarios():
    # Free-text Lucene search; no batch ID input. Degenerate axes: a query
    # that matches no group (empty-layer shape, total_entries>0 but
    # total_matching=0) and offset past end of a populated result set.
    return [
        Scenario(
            "no_hits_search",
            dict(search_text="zzzznonexistentorthologzzz")),
        Scenario(
            "offset_past_end",
            dict(search_text="photosynthesis", offset=fx.OFFSET_PAST_END)),
    ]


# --- Batch C (Task 4.2): discovery / list / search tools ------------------
#
# Cross-organism discovery surfaces with optional filters. Degenerate axes:
# filter-yields-empty (genome-only organism with no pubs/exps/clusters/DMs/
# metabolites), unknown-id filter, pagination past end, and (for the search
# surfaces) a no-hit Lucene query. The empty-data-layer probe stresses the
# envelope rollups (by_organism, by_value_kind, top_*) — these must build a
# well-formed empty envelope, never crash or malform on the filtered-empty set.


def list_publications_scenarios():
    # Cross-organism. FLAT not_found on publication_dois -> input_ids set.
    # genome-only organism has 0 publications -> empty layer, rollups empty.
    return [
        Scenario(
            "genome_only_organism",
            dict(organism=fx.GENOME_ONLY_ORGANISM)),
        Scenario(
            "unknown_publication_doi",
            dict(publication_dois=[fx.UNKNOWN_PUBLICATION_DOI]),
            input_ids=[fx.UNKNOWN_PUBLICATION_DOI]),
        Scenario(
            "offset_past_end",
            dict(offset=fx.OFFSET_PAST_END)),
    ]


def list_experiments_scenarios():
    # Cross-organism. FLAT not_found on experiment_ids -> input_ids set.
    # genome-only organism has 0 experiments -> empty layer. summary path also
    # builds breakdowns from an empty set; probe it too.
    return [
        # 2.8: exact colliding strain name (PAC1 vs EQPAC1).
        Scenario(
            "colliding_name_exact_pac1",
            dict(organism=_28_PAC1)),
        Scenario(
            "genome_only_organism",
            dict(organism=fx.GENOME_ONLY_ORGANISM)),
        Scenario(
            "genome_only_organism_summary",
            dict(organism=fx.GENOME_ONLY_ORGANISM, summary=True)),
        Scenario(
            "unknown_experiment_id",
            dict(experiment_ids=[fx.UNKNOWN_EXPERIMENT_ID]),
            input_ids=[fx.UNKNOWN_EXPERIMENT_ID]),
        Scenario(
            "offset_past_end",
            dict(offset=fx.OFFSET_PAST_END)),
        # Backlog 2c.6: coculture_role filter-empty combos (live 2026-10-13
        # 13:51Z build, both -> 0 rows, by_coculture_role []). Marinobacter
        # is only ever a background partner; treatment_type=['coculture']
        # experiments only carry treatment-role partners.
        Scenario(
            "role_partner_never_in_role",
            dict(coculture_partner="Marinobacter", coculture_role="treatment")),
        Scenario(
            "role_partner_never_in_role_summary",
            dict(coculture_partner="Marinobacter", coculture_role="treatment",
                 summary=True)),
        Scenario(
            "coculture_treatment_type_background_role",
            dict(treatment_type=["coculture"], coculture_role="background")),
        # Control-timing surface (docs/tool-specs/control-timing-surface.md).
        # Live 2026-10-18T07:51Z: the 4 'mixed' experiments are MED4 / NATL2A
        # / MIT9313; EZ55 carries only 'matched' (10) + null (2) ->
        # filter-empty, no crash. `MATCH (e:Experiment) WHERE
        # e.control_timing='mixed' RETURN e.organism_name`.
        Scenario(
            "control_timing_mixed_organism_without_mixed",
            dict(control_timing=["mixed"],
                 organism="Alteromonas macleodii EZ55")),
        Scenario(
            "control_timing_mixed_organism_without_mixed_summary",
            dict(control_timing=["mixed"],
                 organism="Alteromonas macleodii EZ55", summary=True)),
        # Unknown closed-vocab value -> warning, empty result, never a raise.
        Scenario(
            "control_timing_unknown_value",
            dict(control_timing=["bogus"])),
    ]


def list_clustering_analyses_scenarios():
    # Cross-organism. NO not_found/not_matched on this response model -> no
    # input_ids; empty-layer shape + crash-freedom are the checks. genome-only
    # organism (MIT9515) has 0 clustering analyses (verified). analysis_ids
    # filter on an unknown id also bottoms out at total_matching=0.
    return [
        Scenario(
            "genome_only_organism",
            dict(organism=fx.GENOME_ONLY_ORGANISM)),
        Scenario(
            "unknown_analysis_id",
            dict(analysis_ids=[fx.UNKNOWN_CLUSTER_ID])),
        Scenario(
            "offset_past_end",
            dict(offset=fx.OFFSET_PAST_END)),
        # Slice 4 (spec §3.4 v1.2): characterization analysis with
        # treatment_type == ['rna_decay'] -> well-formed row, never a raise.
        Scenario(
            "characterization_analysis_no_treatment",
            dict(analysis_ids=[_DECAY_ANALYSIS_ID])),
    ]


def list_derived_metrics_scenarios():
    # Cross-organism. NO flat not_found (derived_metric_ids filter just yields
    # empty) -> no input_ids. genome-only organism has no DMs (no expression
    # layer). The DM-rich rollups (by_value_kind, by_metric_type, by_compartment)
    # must build empty on the filtered-empty set.
    return [
        # 2.8: exact colliding strain name (PAC1 vs EQPAC1).
        Scenario(
            "colliding_name_exact_pac1",
            dict(organism=_28_PAC1)),
        Scenario(
            "genome_only_organism",
            dict(organism=fx.GENOME_ONLY_ORGANISM)),
        Scenario(
            "unknown_derived_metric_id",
            dict(derived_metric_ids=[fx.UNKNOWN_DERIVED_METRIC_ID])),
        Scenario(
            "offset_past_end",
            dict(offset=fx.OFFSET_PAST_END)),
    ]


def list_metabolites_scenarios():
    # Cross-organism. Structured not_found (MetNotFound buckets) -> oracle
    # batch-diagnostic auto-skips, input_ids omitted. unknown metabolite_ids
    # -> empty layer; organism_names filter on genome-only organism (no
    # metabolomics) -> empty; search_text no-hit; offset past end.
    return [
        Scenario(
            "unknown_metabolite_id",
            dict(metabolite_ids=[fx.UNKNOWN_METABOLITE_ID])),
        Scenario(
            "genome_only_organism",
            dict(organism_names=[fx.GENOME_ONLY_ORGANISM])),
        Scenario(
            "no_hits_search",
            dict(search_text="zzzznonexistentmetabolitezzz")),
        Scenario(
            # backlog 3.2: bare KEGG C-number coerced to kegg.compound:C00064
            # via xrefs before the builder runs; must not land in not_found.
            "bare_metabolite_id",
            dict(metabolite_ids=[_BARE_KEGG_ID])),
        # llm-review 2b.3 Task 5: a name-shaped metabolite_ids entry (no
        # recognized id pattern) warns and lands in not_found.metabolite_ids
        # verbatim; an unrecognized `elements` entry warns and lands in
        # not_found.elements, dropped from the filter (no impossible AND).
        Scenario(
            "name_shaped_metabolite_id",
            dict(metabolite_ids=["glutamate"])),
        Scenario(
            "unrecognized_element",
            dict(elements=["Xx"])),
        # metabolite-identity surface §A (build 2026-10-15T19:17Z): a retired
        # id resolves via all_identifiers (chebi:14654 -> nitrate C00244); a
        # role id and a recurated (dropped) id stay verbatim in not_found with
        # a warning; a mixed batch exercises all branches in one round-trip.
        Scenario(
            "retired_metabolite_id",
            dict(metabolite_ids=[_RETIRED_NITRATE_ID])),
        Scenario(
            "role_metabolite_id",
            dict(metabolite_ids=[_ROLE_VITAMIN_ID])),
        Scenario(
            "recurated_metabolite_id",
            dict(metabolite_ids=[_RECURATED_D_TRP_ID])),
        Scenario(
            "mixed_identity_batch",
            dict(metabolite_ids=[_NITRATE_ID, _RETIRED_NITRATE_ID,
                                 _UNKNOWN_KEGG_ID])),
    ]


def list_metabolite_assays_scenarios():
    # Cross-organism. Structured not_found (LmaNotFound buckets) -> oracle
    # batch-diagnostic auto-skips, input_ids omitted. genome-only organism has
    # no MetaboliteAssay nodes -> empty layer; the rich rollups (by_organism,
    # by_value_kind, by_detection_status) must build empty. unknown assay_ids
    # and offset round out the axes.
    return [
        Scenario(
            "genome_only_organism",
            dict(organism=fx.GENOME_ONLY_ORGANISM)),
        Scenario(
            "unknown_assay_id",
            dict(assay_ids=["assay_does_not_exist"])),
        Scenario(
            "offset_past_end",
            dict(offset=fx.OFFSET_PAST_END)),
        Scenario(
            # backlog 3.2: bare metabolite id coerced before the builder runs.
            "bare_metabolite_id",
            dict(metabolite_ids=[_BARE_PEP_ID])),
    ]


def search_ontology_scenarios():
    # Free-text Lucene search; no batch ID input. Degenerate axes: a query
    # that matches no term (empty-layer shape: total_entries>0 but
    # total_matching=0) and offset past end of a populated result set.
    return [
        Scenario(
            "no_hits_search",
            dict(search_text="zzzznonexistentontologytermzzz", ontology="kegg")),
        Scenario(
            "offset_past_end",
            dict(search_text="transport", ontology="kegg",
                 offset=fx.OFFSET_PAST_END)),
        # --- annotation-trust surface (PR 3a) ---
        Scenario(
            "no_hits_new_ontology",
            dict(search_text="zzzznonexistentontologytermzzz",
                 ontology="merops")),
        Scenario(
            "interpro_type_facet",
            dict(search_text="kinase", ontology="interpro",
                 interpro_type="DOMAIN")),
        Scenario(
            "interpro_type_on_non_interpro",
            dict(search_text="transport", ontology="kegg",
                 interpro_type="DOMAIN"),
            expects_error=ToolError),
        # --- kegg_module ontology ---
        Scenario(
            "no_hits_kegg_module",
            dict(search_text="zzzznonexistentontologytermzzz",
                 ontology="kegg_module")),
        Scenario(
            "module_type_on_non_kegg_module",
            dict(search_text="nitrate", ontology="kegg",
                 module_type="pathway"),
            expects_error=ToolError),
        Scenario(
            "ncbifam_search",
            dict(search_text="protein", ontology="ncbifam")),
        # --- PR 3b: browse mode + multi-ontology ---
        Scenario(
            # No search_text = browse; a level no MEROPS term reaches gives
            # the empty-layer shape (total_entries>0, total_matching=0).
            "browse_level_with_no_terms",
            dict(ontology="merops", level=99)),
        Scenario(
            "browse_offset_past_end",
            dict(ontology="merops", level=1, offset=fx.OFFSET_PAST_END)),
        Scenario(
            "browse_min_gene_count_above_max",
            dict(ontology="tcdb", min_gene_count=10_000_000)),
        Scenario(
            # Genome-only organism scope: every org_gene_count is 0.
            "browse_genome_only_organism_scope",
            dict(ontology="merops", organism=fx.GENOME_ONLY_ORGANISM,
                 min_gene_count=1)),
        Scenario(
            "browse_empty_string_search_text",
            dict(search_text="", ontology="merops", level=1)),
        Scenario(
            # ontology=None fans out to all 17 registry keys in browse mode;
            # limit=1 keeps one row per ontology (lockstep paging) so the
            # envelope is populated, not a summary=True empty results list.
            "browse_all_ontologies_fanout",
            dict(ontology=None, limit=1)),
        Scenario(
            "multi_no_hits",
            dict(search_text="zzzznonexistentontologytermzzz",
                 ontology=["go_bp", "tcdb", "merops"])),
        Scenario(
            "multi_unknown_ontology_name",
            dict(search_text="transport", ontology=["go_bp", "nope"]),
            expects_error=ToolError),
        Scenario(
            "multi_facet_owner_absent",
            dict(search_text="kinase", ontology=["kegg", "tcdb"],
                 interpro_type="DOMAIN"),
            expects_error=ToolError),
        Scenario(
            "multi_tree_owner_absent",
            dict(search_text="transport", ontology=["kegg", "tcdb"],
                 tree="transporters"),
            expects_error=ToolError),
        Scenario(
            "multi_offset_past_end",
            dict(search_text="transport", ontology=["go_bp", "tcdb"],
                 offset=fx.OFFSET_PAST_END)),
    ]


def list_filter_values_scenarios():
    # No entity input; the degenerate axes are the vocabulary-backed filter
    # types (ControlledVocabulary read -> pivot fallback -> warning) and the
    # `ontology` scope. An unknown filter_type is a documented raise.
    return [
        Scenario("evidence", dict(filter_type="evidence")),
        Scenario("sources", dict(filter_type="sources")),
        Scenario("call_class", dict(filter_type="call_class")),
        Scenario("interpro_type", dict(filter_type="interpro_type")),
        # TCDB cleanup surface: `attachment_depth` is no longer a filter
        # type (retired with the TCDB scored edge props); the gate and call
        # kind vocabularies replace it.
        Scenario("tcdb_gate", dict(filter_type="tcdb_gate")),
        Scenario("tcdb_call", dict(filter_type="tcdb_call")),
        Scenario("tcdb_direction", dict(filter_type="direction")),
        Scenario("retired_attachment_depth",
                 dict(filter_type="attachment_depth"),
                 expects_error=ToolError),
        Scenario("trust_axes_scoped",
                 dict(filter_type="trust_axes", ontology="kegg")),
        Scenario("link_kinds", dict(filter_type="link_kinds")),
        Scenario("unknown_filter_type",
                 dict(filter_type="not_a_filter_type"),
                 expects_error=ToolError),
    ]


def ontology_landscape_scenarios():
    # organism is REQUIRED. genome-only organism (genome present, no
    # expression layer) is the key probe: experiment-weighted coverage paths
    # must not crash when there are no quantified genes. unknown experiment_ids
    # weighting on a control organism also bottoms out at empty weighting.
    return [
        Scenario(
            "genome_only_organism",
            dict(organism=fx.GENOME_ONLY_ORGANISM, ontology="kegg")),
        Scenario(
            "genome_only_organism_experiment_weighted",
            dict(organism=fx.GENOME_ONLY_ORGANISM, ontology="kegg",
                 experiment_ids=[fx.UNKNOWN_EXPERIMENT_ID])),
        Scenario(
            "unknown_experiment_weighting",
            dict(organism=fx.CONTROL_ORGANISM, ontology="kegg",
                 experiment_ids=[fx.UNKNOWN_EXPERIMENT_ID])),
        # --- annotation-trust surface (PR 3a) ---
        Scenario(
            "interpro_stratum_rows",
            dict(organism=fx.CONTROL_ORGANISM, ontology="interpro")),
        Scenario(
            # kegg_module rows group by (module_type, level), levels 0-3.
            "kegg_module_genome_only_organism",
            dict(organism=fx.GENOME_ONLY_ORGANISM, ontology="kegg_module")),
        Scenario(
            "multi_ontology_list",
            dict(organism=fx.CONTROL_ORGANISM,
                 ontology=["tcdb", "merops", "ncbifam"])),
        Scenario(
            "unknown_ontology_in_list",
            dict(organism=fx.CONTROL_ORGANISM, ontology=["not_an_ontology"]),
            expects_error=ToolError),
        Scenario(
            "call_class_on_non_merops",
            dict(organism=fx.CONTROL_ORGANISM, ontology="tcdb",
                 call_class=["peptidase"]),
            expects_error=ToolError),
        Scenario(
            "merops_call_class_genome_only",
            dict(organism=fx.GENOME_ONLY_ORGANISM, ontology="merops",
                 call_class=["peptidase"])),
    ]


# --- Batch D (Task 4.2): metabolite/assay drill-downs + discusses ---------
#
# Real IDs discovered against the live KG (2026-06-15, branch
# fix/organism-resolver-genome-only):
#   Metabolites:
#     kegg.compound:C00086  urea — gene catalysts + transporters in MED4
#     kegg.compound:C00074  PEP — measured (18 quantifies + 2 flags edges)
#     kegg.compound:C00001  H2O — EXISTS as Metabolite, ZERO assay edges
#                                  (assays_by_metabolite not_matched probe)
#   Assays (from test_mcp_tools.py §7 baselines):
#     metabolite_assay:pnas.2213271120:metabolites_intracellular_mit9313:
#       cellular_concentration                       (numeric, 64 edges)
#     metabolite_assay:msystems.01261-22:presence_flags_table_s2:
#       presence_flag_intracellular                  (boolean, 93 edges)
#   Publications:
#     10.1038/ismej.2016.70  discusses genes + pathways (baseline)
#     10.1126/science.1243457 / 10.1128/mbio.03425-22 /
#       10.1128/mSystems.00008-17  present but NO discusses edge (not_matched)
#
# Chemistry is genome-derived and present in every organism with genes (even
# the genome-only MIT9515 has 1222 catalyzing genes), so an "empty chemistry
# layer via organism" probe is not achievable — the empty-shape probes here
# lean on unknown/unlinked metabolite IDs and offset-past-end instead. The
# genome-only-organism probe still exercises the single-organism drill-down
# path on a no-DE strain (crash-freedom).

_UREA_ID = "kegg.compound:C00086"          # gene catalysts + transporters (MED4)
_PEP_ID = "kegg.compound:C00074"           # measured: 18 quantifies + 2 flags
_H2O_NO_ASSAY_ID = "kegg.compound:C00001"  # Metabolite node, zero assay edges
_NUMERIC_ASSAY = (
    "metabolite_assay:pnas.2213271120:"
    "metabolites_intracellular_mit9313:cellular_concentration")
_BOOLEAN_ASSAY = (
    "metabolite_assay:msystems.01261-22:"
    "presence_flags_table_s2:presence_flag_intracellular")
_DISCUSSES_DOI = "10.1038/ismej.2016.70"          # discusses genes + pathways
_NO_DISCUSSES_DOI = "10.1126/science.1243457"     # present, no discusses edge
_UNKNOWN_ASSAY_ID = "metabolite_assay:does_not_exist"
# backlog 3.2 (bare metabolite-ID coercion): un-prefixed forms of ids above.
_BARE_UREA_ID = "C00086"   # -> _UREA_ID
# 3-Phospho-D-glycerate: stereo-linked (Metabolite_is_stereo_form_of ->
# Glycerate 3-phosphate C00597); C00597 has no MED4 gene rows.
_STEREO_LINKED_NO_RELATIVE_ROWS_ID = "kegg.compound:C00197"
_BARE_PEP_ID = "C00074"    # -> _PEP_ID
_BARE_KEGG_ID = "C00064"   # L-glutamate, kegg.compound:C00064
# metabolite-identity surface (live build 2026-10-15T19:17Z, spec §A table).
_NITRATE_ID = "kegg.compound:C00244"
_RETIRED_NITRATE_ID = "chebi:14654"         # retired -> kegg.compound:C00244
_ROLE_VITAMIN_ID = "chebi:10004"            # ChemicalRole chebi.role:33229
_RECURATED_D_TRP_ID = "kegg.compound:C00525"  # dropped; rows on L-Trp C00078
_UNKNOWN_KEGG_ID = "kegg.compound:C99999"
_L_ALA_ID = "kegg.compound:C00041"          # all assay edges dominant_form_assumed


def genes_by_metabolite_scenarios():
    # metabolite IDs -> gene catalysts/transporters. SINGLE-ORGANISM enforced
    # (organism required). Structured not_found (GbmNotFound) + flat
    # not_matched — the oracle's batch-diagnostic only handles flat not_found,
    # so input_ids is omitted (structured not_found auto-skips); crash-freedom
    # + empty-shape are the real checks. Urea on the genome-only (no-DE) strain
    # exercises the drill-down path on a strain that still has chemistry.
    return [
        # 2.8: exact colliding strain name resolves (no ambiguity raise).
        Scenario(
            "colliding_name_exact_altde",
            dict(metabolite_ids=[_UREA_ID], organism=_28_ALTDE)),
        Scenario(
            "unknown_metabolite",
            dict(metabolite_ids=[fx.UNKNOWN_METABOLITE_ID],
                 organism=fx.CONTROL_ORGANISM)),
        Scenario(
            "genome_only_organism",
            dict(metabolite_ids=[_UREA_ID],
                 organism=fx.GENOME_ONLY_ORGANISM)),
        Scenario(
            "offset_past_end",
            dict(metabolite_ids=[_UREA_ID], organism=fx.CONTROL_ORGANISM,
                 offset=fx.OFFSET_PAST_END)),
        # TCDB cleanup surface (docs/tool-specs/tcdb-cleanup-surface.md):
        # `substrate_depth` is retired with no alias (the wrapper rejects the
        # kwarg; no scenario needed). The opt-in family walk replaces it.
        Scenario(
            # Orthophosphate in MED4: 0 direct-route genes (pstS reaches only
            # 3.A.1.7.6, curated with triphosphate), so the default envelope
            # carries a non-zero tcdb_family_substrates_not_shown hint:
            # {genes: 4, metabolites: 1, rows: 4} (phnC/D/E, PMM0717) on the
            # target build. pstA/B/C/S are excluded by start rule 3 (direct
            # system under 3.A.1.7 -> no walk above it).
            "orthophosphate_no_direct_genes_hint",
            dict(metabolite_ids=[_ORTHOPHOSPHATE_ID],
                 organism=fx.CONTROL_ORGANISM)),
        Scenario(
            # Walk on: family rows added (tcdb_route='family'), hint null.
            "include_tcdb_family_substrates",
            dict(metabolite_ids=[_ORTHOPHOSPHATE_ID],
                 organism=fx.CONTROL_ORGANISM,
                 include_tcdb_family_substrates=True)),
        Scenario(
            # Walk on with the TCDB arm excluded: switch ignored + warning,
            # never a raise.
            "include_tcdb_family_substrates_transport_excluded",
            dict(metabolite_ids=[_UREA_ID], organism=fx.CONTROL_ORGANISM,
                 evidence_sources=["metabolism"],
                 include_tcdb_family_substrates=True)),
        Scenario(
            # Walk on the genome-only strain (empty non-chemistry layers).
            "include_tcdb_family_substrates_genome_only_organism",
            dict(metabolite_ids=[_ORTHOPHOSPHATE_ID],
                 organism=fx.GENOME_ONLY_ORGANISM,
                 include_tcdb_family_substrates=True)),
        Scenario(
            # backlog 3.2: bare urea C-number resolves to _UREA_ID (same rows).
            "bare_metabolite_id",
            dict(metabolite_ids=[_BARE_UREA_ID], organism=fx.CONTROL_ORGANISM)),
        # metabolite stereo-form hint (backlog 2c.8 part 3): a stereo-linked
        # input whose only relative (Glycerate 3-phosphate C00597) has no
        # MED4 rows -> valid envelope, empty stereo_relatives (verified
        # 2026-10-16: C00197 has 13 MED4 rows, C00597 none).
        Scenario(
            "stereo_linked_relative_without_rows",
            dict(metabolite_ids=[_STEREO_LINKED_NO_RELATIVE_ROWS_ID],
                 organism=fx.CONTROL_ORGANISM)),
        Scenario(
            # include_stereo_forms=True on an input with no stereo relatives
            # (urea) -> unchanged rows, stereo_forms_added == {}.
            "include_stereo_forms_no_relatives",
            dict(metabolite_ids=[_UREA_ID], organism=fx.CONTROL_ORGANISM,
                 include_stereo_forms=True)),
        Scenario(
            # include_stereo_forms=True on the genome-only strain (empty
            # data layers elsewhere; chemistry present).
            "include_stereo_forms_genome_only_organism",
            dict(metabolite_ids=[_STEREO_LINKED_NO_RELATIVE_ROWS_ID],
                 organism=fx.GENOME_ONLY_ORGANISM,
                 include_stereo_forms=True)),
    ]


def go_transport_gbm_scenarios():
    """GO transport surface (spec docs/tool-specs/go-transport-surface.md
    D12/D13/§7.9). Added to genes_by_metabolite_scenarios() below."""
    return [
        Scenario(
            # D13: no organism lacks GO-route genes (discovery Cypher:
            #   MATCH (g:Gene)-[:Gene_enables_molecular_function|
            #     Gene_involved_in_biological_process]->()-[:Molecular_function_
            #     transports_metabolite|...]->() RETURN g.organism_name,
            #     count(DISTINCT g) -> every organism with genes has >= 1).
            # The empty GO arm is the siderophore role in MED4: GO 0 rows,
            # TCDB 25 rows (all inherited); envelope keys must be present.
            "gbm_go_arm_empty_organism",
            dict(metabolite_ids=["chebi.role:26672"],
                 organism=fx.CONTROL_ORGANISM,
                 evidence_sources=["transport", "go_transport"])),
        Scenario(
            # 54 ChemicalRole nodes carry no TCDB/GO edges (e.g. 23357):
            # 0 rows, not_matched (D8), never a crash.
            "gbm_role_id_no_edges",
            dict(metabolite_ids=["chebi.role:23357"],
                 organism=fx.CONTROL_ORGANISM,
                 evidence_sources=["go_transport"])),
        Scenario(
            # Curation-excluded target with no node (chebi:23906): lands in
            # not_found AND carries the curation warning.
            "gbm_excluded_target_no_node",
            dict(metabolite_ids=["chebi:23906"],
                 organism=fx.CONTROL_ORGANISM,
                 evidence_sources=["go_transport"])),
        # GO transport follow-ups (docs/tool-specs/go-transport-followups.md
        # §4.3). MED4 urea GO rows are all `curated` (BP 7 + MF 4, verified
        # 2026-10-19) -> a domain_inferred filter empties the GO arm while
        # the TCDB / KEGG arms still answer.
        Scenario(
            "gbm_go_filters_empty_go_arm",
            dict(metabolite_ids=[_UREA_ID], organism=fx.CONTROL_ORGANISM,
                 go_namespace=["molecular_function"],
                 go_evidence=["domain_inferred"])),
        Scenario(
            # GO-only call whose filters empty the whole result.
            "gbm_go_filters_empty_go_only_call",
            dict(metabolite_ids=[_UREA_ID], organism=fx.CONTROL_ORGANISM,
                 evidence_sources=["go_transport"],
                 go_evidence=["domain_inferred"])),
        Scenario(
            # GO arm off: filters ignored with a warning, never a raise.
            "gbm_go_filters_with_go_arm_off",
            dict(metabolite_ids=[_UREA_ID], organism=fx.CONTROL_ORGANISM,
                 evidence_sources=["metabolism", "transport"],
                 go_namespace=["biological_process"],
                 go_evidence=["curated"])),
        Scenario(
            "gbm_unknown_go_namespace",
            dict(metabolite_ids=[_UREA_ID], organism=fx.CONTROL_ORGANISM,
                 go_namespace=["cellular_component"]),
            expects_error=ToolError),
        Scenario(
            "gbm_unknown_go_evidence",
            dict(metabolite_ids=[_UREA_ID], organism=fx.CONTROL_ORGANISM,
                 go_evidence=["bogus"]),
            expects_error=ToolError),
    ]


def go_transport_mbg_scenarios():
    return [
        Scenario(
            # PMM0085 (ktrA, MED4): ancestors add nothing -> identical rows.
            "mbg_ancestors_gene_without_ancestors",
            dict(locus_tags=["PMM0085"], organism=fx.CONTROL_ORGANISM,
                 go_include_ancestors=True)),
        # GO transport follow-ups (§4.3): urtA (PMM0970) GO rows are curated
        # -> domain_inferred + ancestors empties the GO arm (both branches).
        Scenario(
            "mbg_go_filters_empty_go_arm",
            dict(locus_tags=["PMM0970"], organism=fx.CONTROL_ORGANISM,
                 go_include_ancestors=True,
                 go_evidence=["domain_inferred"])),
        Scenario(
            "mbg_go_filters_with_go_arm_off",
            dict(locus_tags=["PMM0970"], organism=fx.CONTROL_ORGANISM,
                 evidence_sources=["transport"],
                 go_namespace=["molecular_function"])),
        Scenario(
            "mbg_unknown_go_namespace",
            dict(locus_tags=["PMM0970"], organism=fx.CONTROL_ORGANISM,
                 go_namespace=["bogus"]),
            expects_error=ToolError),
    ]


def metabolites_by_gene_scenarios():
    # gene locus_tags -> metabolites. SINGLE-ORGANISM enforced. Structured
    # not_found (MbgNotFound) -> input_ids omitted. PMM1720 (the no-DE gene)
    # has zero chemistry edges (verified) -> not_matched probe on a real gene.
    return [
        Scenario(
            "unknown_locus",
            dict(locus_tags=[fx.UNKNOWN_LOCUS], organism=fx.CONTROL_ORGANISM)),
        Scenario(
            "gene_no_chemistry",
            dict(locus_tags=[fx.GENE_NO_DE], organism=fx.CONTROL_ORGANISM)),
        # 2d.7a: the tag must belong to the organism (a MED4 tag under
        # RSP50 now raises; that case is the `organism_with_foreign_tag`
        # scenario). BSR22_05140 is an RSP50 gene.
        Scenario(
            "genome_only_organism",
            dict(locus_tags=["BSR22_05140"], organism=fx.GENOME_ONLY_ORGANISM)),
        Scenario(
            "offset_past_end",
            dict(locus_tags=["PMM0963"], organism=fx.CONTROL_ORGANISM,
                 offset=fx.OFFSET_PAST_END)),
        # TCDB cleanup surface: `substrate_depth` retired (no alias); the
        # family walk and the breadth cap replace it.
        Scenario(
            # PMM0673 phnD: family-only call; the walk from tcdb:3.A.1.9 adds
            # orthophosphate as tcdb_route='family' rows.
            "include_tcdb_family_substrates",
            dict(locus_tags=[_PHND_LOCUS], organism=fx.CONTROL_ORGANISM,
                 include_tcdb_family_substrates=True)),
        Scenario(
            # Start rule 3 (no walk above a direct system): PMM0710 pstS has
            # direct 3.A.1.7.6 under its annotated 3.A.1.7 start -> no
            # tcdb_route='family' rows, only its direct rows.
            "include_tcdb_family_substrates_direct_below_pstS",
            dict(locus_tags=[_PSTS_LOCUS], organism=fx.CONTROL_ORGANISM,
                 include_tcdb_family_substrates=True)),
        Scenario(
            # Start rule 3: PMM0970 urtA has direct 3.A.1.4.4 / 3.A.1.4.5 under
            # its annotated 3.A.1.4 start -> no tcdb_route='family' rows (the
            # 22 sibling-system amino / keto acids never appear).
            "include_tcdb_family_substrates_direct_below_urtA",
            dict(locus_tags=[_URTA_LOCUS], organism=fx.CONTROL_ORGANISM,
                 include_tcdb_family_substrates=True)),
        Scenario(
            # A gene whose only walk start is ABC tcdb:3.A.1 (551 substrates >
            # cap 200): no walk rows, tcdb_family_substrates_skipped names
            # it, and the breadth-cap ("superfamily-level, substrate
            # unknown") warning fires. Walk on and off must both be valid.
            "abc_superfamily_only_walk_start_capped",
            dict(locus_tags=[_ABC_ONLY_WALK_START_LOCUS],
                 organism=fx.CONTROL_ORGANISM,
                 include_tcdb_family_substrates=True)),
        Scenario(
            "abc_superfamily_only_walk_start_default",
            dict(locus_tags=[_ABC_ONLY_WALK_START_LOCUS],
                 organism=fx.CONTROL_ORGANISM)),
        Scenario(
            # Only below_gate TCDB edges: no transport rows, no walk start,
            # not reported in the hint -> empty-but-valid transport arm.
            "below_gate_only_gene",
            dict(locus_tags=[_BELOW_GATE_ONLY_LOCUS],
                 organism=fx.CONTROL_ORGANISM,
                 include_tcdb_family_substrates=True)),
        Scenario(
            # backlog 3.2: bare metabolite id as a filter is coerced first.
            "bare_metabolite_id_filter",
            dict(locus_tags=["PMM0963"], organism=fx.CONTROL_ORGANISM,
                 metabolite_ids=[_BARE_UREA_ID])),
        # --- 2d.7a single-organism gates (structured not_found -> no
        # input_ids) ---
        Scenario(
            # organism-scoped counts + stereo hint: mixed batches still raise.
            "mixed_organism_batch_no_organism",
            dict(locus_tags=_2D7_MIXED_ORG_BATCH),
            expects_error=ToolError),
        Scenario(
            "single_organism_no_organism",
            dict(locus_tags=["PMM0963"])),
        Scenario(
            "all_unknown_no_organism",
            dict(locus_tags=_2D7_ALL_UNKNOWN)),
        Scenario(
            "empty_locus_tags",
            dict(locus_tags=[], organism=fx.CONTROL_ORGANISM),
            expects_error=ToolError),
        Scenario(
            "empty_locus_tags_no_organism",
            dict(locus_tags=[]),
            expects_error=ToolError),
        Scenario(
            "organism_with_foreign_tag",
            dict(locus_tags=_2D7_MIXED_ORG_BATCH, organism=fx.CONTROL_ORGANISM),
            expects_error=ToolError),
    ]


def metabolites_by_quantifies_assay_scenarios():
    # Numeric drill-down on Assay_quantifies_metabolite. Cross-organism;
    # needs assay_ids or metabolite_ids. Structured not_found (MqaNotFound) ->
    # input_ids omitted. Unknown assay -> empty layer; unknown metabolite is a
    # filter on a real assay that strips every row -> empty filtered set
    # (assay_ids is required at the wrapper layer, so metabolite-only is not a
    # valid call — scenario fix); offset past end of a populated assay.
    return [
        Scenario(
            "unknown_assay",
            dict(assay_ids=[_UNKNOWN_ASSAY_ID])),
        Scenario(
            "unknown_metabolite_filter",
            dict(assay_ids=[_NUMERIC_ASSAY],
                 metabolite_ids=[fx.UNKNOWN_METABOLITE_ID])),
        Scenario(
            "offset_past_end",
            dict(assay_ids=[_NUMERIC_ASSAY], offset=fx.OFFSET_PAST_END)),
        Scenario(
            # backlog 3.2: bare PEP C-number coerced before the edge filter.
            "bare_metabolite_id_filter",
            dict(assay_ids=[_NUMERIC_ASSAY], metabolite_ids=[_BARE_PEP_ID])),
        # llm-review 2b.3 Task 5: a boolean assay_id passed to this
        # numeric-only tool is genuinely found (not in not_found.assay_ids)
        # but reported via a sibling-tool warning — empty result, no crash.
        Scenario(
            "wrong_kind_assay",
            dict(assay_ids=[_BOOLEAN_ASSAY])),
        # metabolite-identity surface §D: every L-Ala edge is
        # dominant_form_assumed -> as_reported filter empties the slice.
        Scenario(
            "empty_stereo_assignment_intersection",
            dict(assay_ids=[_NUMERIC_ASSAY], metabolite_ids=[_L_ALA_ID],
                 stereo_assignment=["as_reported"])),
    ]


def metabolites_by_flags_assay_scenarios():
    # Boolean drill-down on Assay_flags_metabolite. Cross-organism. Structured
    # not_found (MfaNotFound) -> input_ids omitted. Unknown assay -> empty;
    # unknown metabolite is a filter on a real assay that strips every row
    # (assay_ids required at the wrapper layer -> metabolite-only not a valid
    # call, scenario fix); offset past end of a populated boolean assay.
    return [
        Scenario(
            "unknown_assay",
            dict(assay_ids=[_UNKNOWN_ASSAY_ID])),
        Scenario(
            "unknown_metabolite_filter",
            dict(assay_ids=[_BOOLEAN_ASSAY],
                 metabolite_ids=[fx.UNKNOWN_METABOLITE_ID])),
        Scenario(
            "offset_past_end",
            dict(assay_ids=[_BOOLEAN_ASSAY], offset=fx.OFFSET_PAST_END)),
        Scenario(
            # backlog 3.2: bare PEP C-number coerced before the edge filter.
            "bare_metabolite_id_filter",
            dict(assay_ids=[_BOOLEAN_ASSAY], metabolite_ids=[_BARE_PEP_ID])),
        # llm-review 2b.3 Task 5: a numeric assay_id passed to this
        # boolean-only tool is genuinely found (not in not_found.assay_ids)
        # but reported via a sibling-tool warning — empty result, no crash.
        Scenario(
            "wrong_kind_assay",
            dict(assay_ids=[_NUMERIC_ASSAY])),
        # metabolite-identity surface §D: L-Ala flags edges are all
        # dominant_form_assumed -> as_reported filter empties the slice.
        Scenario(
            "empty_stereo_assignment_intersection",
            dict(assay_ids=[_BOOLEAN_ASSAY], metabolite_ids=[_L_ALA_ID],
                 stereo_assignment=["as_reported"])),
    ]


def assays_by_metabolite_scenarios():
    # metabolite IDs -> all measurement evidence (both arms). Cross-organism.
    # FLAT not_found (list[str]) + flat not_matched -> input_ids SET. H2O
    # (C00001) exists as a Metabolite but has zero assay edges -> not_matched
    # (the empty-after-filter probe). Unknown id -> not_found.
    return [
        Scenario(
            "unknown_metabolite",
            dict(metabolite_ids=[fx.UNKNOWN_METABOLITE_ID]),
            input_ids=[fx.UNKNOWN_METABOLITE_ID]),
        Scenario(
            "metabolite_no_measurement",
            dict(metabolite_ids=[_H2O_NO_ASSAY_ID]),
            input_ids=[_H2O_NO_ASSAY_ID]),
        Scenario(
            "offset_past_end",
            dict(metabolite_ids=[_PEP_ID], offset=fx.OFFSET_PAST_END)),
        Scenario(
            # backlog 3.2: bare PEP C-number coerced to _PEP_ID; resolved input
            # never appears in the flat not_found, so input_ids is omitted.
            "bare_metabolite_id",
            dict(metabolite_ids=[_BARE_PEP_ID])),
        # llm-review 2b.3 Task 5: organism resolves genomically but has
        # zero MetaboliteAssay nodes -> warning naming which organisms do.
        Scenario(
            "genome_only_organism",
            dict(metabolite_ids=[_PEP_ID], organism=fx.GENOME_ONLY_ORGANISM)),
        # metabolite-identity surface §D: L-Ala exists and is measured, but
        # only with dominant_form_assumed edges -> not_matched (flat).
        Scenario(
            "empty_stereo_assignment_intersection",
            dict(metabolite_ids=[_L_ALA_ID], stereo_assignment=["as_reported"]),
            input_ids=[_L_ALA_ID]),
        # §A: a role id is not a metabolite -> flat not_found + warning.
        Scenario(
            "role_metabolite_id",
            dict(metabolite_ids=[_ROLE_VITAMIN_ID]),
            input_ids=[_ROLE_VITAMIN_ID]),
        # §A: mixed batch — canonical + retired (resolves) + unknown.
        Scenario(
            "mixed_identity_batch",
            dict(metabolite_ids=[_PEP_ID, _RETIRED_NITRATE_ID, _UNKNOWN_KEGG_ID])),
    ]


def discussed_by_publication_scenarios():
    # publication DOIs -> discussed genes/pathways. Cross-organism. FLAT
    # not_found + not_matched (list[str]) -> input_ids SET. Three real pubs
    # have no discusses edge (not_matched); unknown DOI -> not_found; offset
    # past end of a discussing pub.
    return [
        Scenario(
            "unknown_doi",
            dict(publication_dois=[fx.UNKNOWN_PUBLICATION_DOI]),
            input_ids=[fx.UNKNOWN_PUBLICATION_DOI]),
        Scenario(
            "doi_no_discusses_edge",
            dict(publication_dois=[_NO_DISCUSSES_DOI]),
            input_ids=[_NO_DISCUSSES_DOI]),
        Scenario(
            "offset_past_end",
            dict(publication_dois=[_DISCUSSES_DOI], offset=fx.OFFSET_PAST_END)),
    ]


# --- Batch E (Task 4.2): DerivedMetric drill-downs ------------------------
#
# DM gate properties discovered against the live KG (2026-06-15, branch
# fix/organism-resolver-genome-only):
#   genes_by_numeric_metric:
#     damping_ratio        rankable=True,  has_p_value=False, value_max=25.3
#     peak_time_protein_h  rankable=False, has_p_value=False (metric_bucket -> raise)
#     (NO DM in the KG carries p-values -> significant_only=True -> raise)
#   genes_by_boolean_metric:
#     vesicle_proteome_member  (positive-only storage; flag_value=False -> 0 rows)
#   genes_by_categorical_metric:
#     predicted_subcellular_localization
#       allowed_categories incl. 'Outer Membrane','Periplasmic','Cytoplasmic',
#       'Unknown', ... ; an unknown category -> ValueError -> ToolError.
#
# All three tools surface unknown / wrong-kind DM IDs as `not_found_ids`
# (NOT a flat not_found/not_matched the batch oracle understands), so
# input_ids is left empty on every scenario. Gated-filter raises
# (rankable metric_bucket on non-rankable DM, significant_only with no
# p-value DM, unknown category) are DOCUMENTED contract -> expects_error=ToolError.
# Impossible value thresholds / flag_value=False are CORRECT empty results,
# not raises — they stress the by_metric / by_value rollups on an empty slice.

_DM_RANKABLE_NUMERIC = "damping_ratio"        # rankable=True, value_max=25.3
_DM_NONRANKABLE_NUMERIC = "peak_time_protein_h"  # rankable=False -> metric_bucket raises
_DM_BOOLEAN = "vesicle_proteome_member"       # positive-only storage
_DM_CATEGORICAL = "predicted_subcellular_localization"


def genes_by_numeric_metric_scenarios():
    return [
        Scenario(
            # Unknown DM id -> not_found_ids (no raise), empty results.
            "unknown_derived_metric_id",
            dict(derived_metric_ids=[fx.UNKNOWN_DERIVED_METRIC_ID])),
        Scenario(
            # Valid rankable DM, impossible value threshold -> empty slice,
            # well-formed envelope (by_metric rollup on zero rows). NOT a raise.
            "impossible_value_threshold",
            dict(metric_types=[_DM_RANKABLE_NUMERIC], min_value=1.0e9)),
        Scenario(
            # rankable-GATED metric_bucket on an all-non-rankable DM -> documented raise.
            "rankable_filter_non_rankable_dm",
            dict(metric_types=[_DM_NONRANKABLE_NUMERIC], metric_bucket=["top_decile"]),
            expects_error=ToolError),
        Scenario(
            # has_p_value-GATED significance filter, no DM carries p-values ->
            # documented raise ("raises today").
            "p_value_filter_unsupported",
            dict(metric_types=[_DM_RANKABLE_NUMERIC], significant_only=True),
            expects_error=ToolError),
        Scenario(
            "offset_past_end",
            dict(metric_types=[_DM_RANKABLE_NUMERIC], offset=fx.OFFSET_PAST_END)),
    ]


def genes_by_boolean_metric_scenarios():
    return [
        Scenario(
            # Unknown DM id -> not_found_ids, empty results (no raise).
            "unknown_derived_metric_id",
            dict(derived_metric_ids=[fx.UNKNOWN_DERIVED_METRIC_ID])),
        Scenario(
            # flag_value=False -> 0 rows (positive-only KG storage today).
            # CORRECT empty result, stresses by_value rollup on an empty slice.
            "flag_false_empty",
            dict(metric_types=[_DM_BOOLEAN], flag_value=False)),
        Scenario(
            "offset_past_end",
            dict(metric_types=[_DM_BOOLEAN], offset=fx.OFFSET_PAST_END)),
    ]


def genes_by_categorical_metric_scenarios():
    return [
        Scenario(
            # Unknown DM id -> not_found_ids, empty results (no raise).
            "unknown_derived_metric_id",
            dict(derived_metric_ids=[fx.UNKNOWN_DERIVED_METRIC_ID])),
        Scenario(
            # Unknown category -> ValueError -> ToolError (documented; message
            # lists the allowed-category union).
            "unknown_category_raises",
            dict(metric_types=[_DM_CATEGORICAL], categories=["nonsense_category"]),
            expects_error=ToolError),
        Scenario(
            # Valid DM + valid category + a locus_tag set with no membership ->
            # empty slice, well-formed by_category rollup. NOT a raise.
            "valid_category_empty_slice",
            dict(metric_types=[_DM_CATEGORICAL],
                 categories=["Outer Membrane"],
                 locus_tags=[fx.UNKNOWN_LOCUS])),
        Scenario(
            "offset_past_end",
            dict(metric_types=[_DM_CATEGORICAL],
                 categories=["Outer Membrane", "Periplasmic"],
                 offset=fx.OFFSET_PAST_END)),
    ]


# Registry: tool name -> builder. Phase 4 fills the rest.

def ontology_term_details_scenarios():
    # Batch, cross-ontology term drill-down. Degenerate axes: missing / mixed
    # batch (flat not_found), empty input (documented ToolError), a
    # link_kinds filter that removes every bridge, offset beyond the found
    # rows, and verbose on a flat-ontology term (no hierarchy, no bridges).
    return [
        Scenario(
            "unknown_term",
            dict(term_ids=[fx.UNKNOWN_ONTOLOGY_TERM]),
            input_ids=[fx.UNKNOWN_ONTOLOGY_TERM]),
        Scenario(
            "mixed_batch",
            dict(term_ids=["tcdb:3.A.1", fx.UNKNOWN_ONTOLOGY_TERM]),
            input_ids=["tcdb:3.A.1", fx.UNKNOWN_ONTOLOGY_TERM]),
        Scenario(
            "empty_term_ids",
            dict(term_ids=[]),
            expects_error=ToolError),
        Scenario(
            # go:0006979 has no bridges; a router-only filter on a TCDB family
            # strips its composition links -> links_out=[] on every row.
            "link_kinds_filters_everything_out",
            dict(term_ids=["go:0006979", "tcdb:3.A.1"], link_kinds=["router"]),
            input_ids=["go:0006979", "tcdb:3.A.1"]),
        Scenario(
            "offset_past_end",
            dict(term_ids=["tcdb:3.A.1", "go:0006979"],
                 offset=fx.OFFSET_PAST_END),
            input_ids=["tcdb:3.A.1", "go:0006979"]),
        Scenario(
            "verbose_flat_ontology_term",
            dict(term_ids=["ncbifam:NF000812"], verbose=True),
            input_ids=["ncbifam:NF000812"]),
        Scenario(
            # Genome-only organism: every term has 0 genes there; the scoped
            # count is 0, never a crash.
            "genome_only_organism_scope",
            dict(term_ids=["tcdb:3.A.1"], organism=fx.GENOME_ONLY_ORGANISM,
                 verbose=True),
            input_ids=["tcdb:3.A.1"]),
        Scenario(
            "unknown_link_kind",
            dict(term_ids=["tcdb:3.A.1"], link_kinds=["sideways"]),
            expects_error=ToolError),
    ]


# kegg_module_completeness (docs/tool-specs/kegg-module-completeness.md).
# Pinned on the dev KG built_at 2026-11-18T22:37:52Z:
#   MATCH (o:OrganismTaxon {preferred_name:'Synechococcus elongatus PCC 7942'})
#   OPTIONAL MATCH (o)-[r:Organism_has_kegg_module]->
#     (:KeggModule {id:'kegg.module:M00161'}) RETURN r  -> null (no edge:
#     psbD K02706 unannotated)
#   'Prochlorococcus phage P-SSP7' (was 'Phage' before 2026-11-29) is a gene-less OrganismTaxon: the resolver (gene_count > 0)
#     matches nothing -> not_found_organisms.
#   M00531 x MED4: no edge (no nitrate / nitrite reductase).
_KMC_PCC7942 = "Synechococcus elongatus PCC 7942"
_KMC_PSII = "kegg.module:M00161"
_KMC_GENELESS_ORGANISM = "Prochlorococcus phage P-SSP7"
_KMC_UNKNOWN_MODULE = "kegg.module:M99999"


def kegg_module_completeness_scenarios():
    # Organism x module completeness edges. not_found_modules /
    # not_matched_modules / not_found_organisms are named lists (not a flat
    # not_found), so input_ids stays empty.
    return [
        # 2.8: exact colliding strain name resolves (no ambiguity raise).
        Scenario(
            "colliding_name_exact_altde",
            dict(organism=_28_ALTDE)),
        Scenario(
            "unknown_module_id",
            dict(organism=fx.CONTROL_ORGANISM,
                 module_ids=[_KMC_UNKNOWN_MODULE])),
        Scenario(
            "empty_module_ids",
            dict(module_ids=[]),
            expects_error=ToolError),
        Scenario(
            # gene-less taxon in a list -> not_found_organisms, empty
            # well-formed envelope (short-circuit), never a crash.
            "organism_without_genes_in_list",
            dict(organism=[_KMC_GENELESS_ORGANISM])),
        Scenario(
            # a single string must resolve to an organism with genes.
            "organism_without_genes_str",
            dict(organism=_KMC_GENELESS_ORGANISM),
            expects_error=ToolError),
        Scenario(
            "genome_only_organism",
            dict(organism=fx.GENOME_ONLY_ORGANISM)),
        Scenario(
            # MIT9313 x M00531 is one_step_missing: status=['complete']
            # filters the only row away; absence counts are unchanged.
            "status_filter_empties_rows",
            dict(organism="Prochlorococcus MIT9313",
                 module_ids=["kegg.module:M00531"], status=["complete"])),
        Scenario(
            "status_band_with_no_edges_in_scope",
            dict(organism=fx.CONTROL_ORGANISM, status=["two_steps_missing"],
                 module_ids=["kegg.module:M00001"])),
        Scenario(
            # limit=0 on a pair with no edge: summary-only envelope with
            # top_modules[*].organisms_without_edge populated, 0 matches.
            "limit_zero_no_edge_pair",
            dict(organism=[_KMC_PCC7942], module_ids=[_KMC_PSII], limit=0)),
        Scenario(
            "offset_past_end",
            dict(module_ids=["kegg.module:M00531"],
                 offset=fx.OFFSET_PAST_END)),
        Scenario(
            "signature_module_under_default_module_type",
            dict(organism=fx.CONTROL_ORGANISM,
                 module_ids=["kegg.module:M00851"])),
        Scenario(
            "invalid_status",
            dict(organism=fx.CONTROL_ORGANISM, status=["bogus"]),
            expects_error=ToolError),
    ]


# de_table_qc (docs/tool-specs/de-table-quality-surface.md). Pinned on the
# KG build 2026-11-25T07:39Z:
#   MATCH (g:Gene {locus_tag:$lt}) RETURN g.organism_name
#   PMM0815 / PMM1396 -> Prochlorococcus MED4 (hli; 37 MED4 DE experiments);
#   ACZ81_09590 -> Alteromonas macleodii HOT1A3;
#   SOI86_RS00005 -> Prochlorococcus MIT1314 (genome-only, no DE experiment).
#   MED4 has no EXOPROTEOMICS DE experiment (filter empties scope).
_QC_MED4_TAGS = ["PMM0815", "PMM1396"]
_QC_HOT1A3_TAG = "ACZ81_09590"
_QC_GENOME_ONLY_TAG = "SOI86_RS00005"
_QC_HOT1A3_EXPERIMENT = (
    "10.1101/2025.11.24.690089_coculture_prochlorococcus_med4_hot1a3_rnaseq")


def de_table_qc_scenarios():
    # One organism per call (D9); flat not_found / not_matched of locus tags.
    return [
        Scenario(
            "all_tags_not_found",
            dict(locus_tags=[fx.UNKNOWN_LOCUS, "NOPE_QC_2"]),
            input_ids=[fx.UNKNOWN_LOCUS, "NOPE_QC_2"]),
        Scenario(
            # genome-only organism: gene exists, no DE experiment -> not_matched
            "genome_only_organism_tag",
            dict(locus_tags=[_QC_GENOME_ONLY_TAG]),
            input_ids=[_QC_GENOME_ONLY_TAG]),
        Scenario(
            "mixed_found_not_found",
            dict(locus_tags=fx.MIXED_LOCUS_BATCH),
            input_ids=fx.MIXED_LOCUS_BATCH),
        Scenario(
            # experiment_ids all not matched (other organism + unknown id)
            "experiment_ids_all_not_matched",
            dict(locus_tags=_QC_MED4_TAGS,
                 experiment_ids=[_QC_HOT1A3_EXPERIMENT,
                                 fx.UNKNOWN_EXPERIMENT_ID]),
            input_ids=_QC_MED4_TAGS),
        Scenario(
            "filter_empties_scope",
            dict(locus_tags=_QC_MED4_TAGS, omics_type=["EXOPROTEOMICS"]),
            input_ids=_QC_MED4_TAGS),
        Scenario(
            "offset_past_end",
            dict(locus_tags=_QC_MED4_TAGS, offset=fx.OFFSET_PAST_END),
            input_ids=_QC_MED4_TAGS),
        Scenario(
            # small detail page, not summary=True: the harness reads empty
            # results as an empty match (summary coverage: TestDeTableQcLive)
            "small_page",
            dict(locus_tags=_QC_MED4_TAGS, limit=5),
            input_ids=_QC_MED4_TAGS),
        Scenario(
            "organism_mismatch",
            dict(locus_tags=_QC_MED4_TAGS,
                 organism="Alteromonas macleodii HOT1A3"),
            expects_error=ToolError),
        Scenario(
            "mixed_organism_batch",
            dict(locus_tags=[_QC_MED4_TAGS[0], _QC_HOT1A3_TAG]),
            expects_error=ToolError),
    ]



# gene_set_enrichment (docs/tool-specs/gene-set-enrichment.md). Same DE
# inputs as pathway_enrichment; the tested sets are the caller's. A set whose
# tags are all absent from the organism is listed in `empty_gene_sets` and
# not tested (warning, no raise); an empty set / empty dict / 'annotated'
# background / mixed-organism batch raise. `not_found_genes` is a per-set
# dict, not a flat list, so no `input_ids`.
# EW15_0002..4 are MIT0801 genes (verified 2026-12-02:
#   MATCH (g:Gene {organism_name:'Prochlorococcus MIT0801'})
#   RETURN g.locus_tag ORDER BY g.locus_tag LIMIT 3).
_GSE_MIT0801_TAGS = ["EW15_0002", "EW15_0003", "EW15_0004"]
_GSE_MED4_SET = ["PMM0001", "PMM0002", "PMM1375"]


def gene_set_enrichment_scenarios():
    return [
        Scenario(
            "experiment_with_no_de_rows",
            dict(organism=fx.EXPRESSION_LAYER_EMPTY_ORGANISM,
                 experiment_ids=[_MIT0801_METAB_EXP],
                 gene_sets={"s": _GSE_MIT0801_TAGS})),
        Scenario(
            "set_all_tags_not_found",
            dict(organism=fx.CONTROL_ORGANISM,
                 experiment_ids=[_MED4_DE_EXP],
                 gene_sets={"ghost": [fx.UNKNOWN_LOCUS]})),
        Scenario(
            "one_set_all_not_found_one_real",
            dict(organism=fx.CONTROL_ORGANISM,
                 experiment_ids=[_MED4_DE_EXP],
                 gene_sets={"ghost": [fx.UNKNOWN_LOCUS],
                            "real": _GSE_MED4_SET})),
        Scenario(
            "mixed_found_and_missing_tags",
            dict(organism=fx.CONTROL_ORGANISM,
                 experiment_ids=[_MED4_DE_EXP],
                 gene_sets={"s": list(fx.MIXED_LOCUS_BATCH)})),
        Scenario(
            "empty_set",
            dict(organism=fx.CONTROL_ORGANISM,
                 experiment_ids=[_MED4_DE_EXP],
                 gene_sets={"s": []}),
            expects_error=ToolError),
        Scenario(
            "empty_gene_sets",
            dict(organism=fx.CONTROL_ORGANISM,
                 experiment_ids=[_MED4_DE_EXP], gene_sets={}),
            expects_error=ToolError),
        Scenario(
            "unknown_experiment",
            dict(organism=fx.CONTROL_ORGANISM,
                 experiment_ids=[fx.UNKNOWN_EXPERIMENT_ID],
                 gene_sets={"s": _GSE_MED4_SET}),
            expects_error=ToolError),
        Scenario(
            "annotated_background",
            dict(organism=fx.CONTROL_ORGANISM,
                 experiment_ids=[_MED4_DE_EXP],
                 gene_sets={"s": _GSE_MED4_SET}, background="annotated"),
            expects_error=ToolError),
        Scenario(
            "mixed_organism_batch",
            dict(organism=fx.CONTROL_ORGANISM,
                 experiment_ids=[_MED4_DE_EXP],
                 gene_sets={"s": list(_2D7_MIXED_ORG_BATCH)}),
            expects_error=ToolError),
        Scenario(
            "offset_past_end",
            dict(organism=fx.CONTROL_ORGANISM,
                 experiment_ids=[_MED4_DE_EXP],
                 gene_sets={"s": _GSE_MED4_SET},
                 offset=fx.OFFSET_PAST_END)),
    ]

SCENARIO_BUILDERS = {
    "genes_by_ontology": genes_by_ontology_scenarios,
    "gene_overview": gene_overview_scenarios,
    "differential_expression_by_gene": differential_expression_by_gene_scenarios,
    "list_organisms": list_organisms_scenarios,
    # Batch A
    "gene_ontology_terms": gene_ontology_terms_scenarios,
    "gene_details": gene_details_scenarios,
    "gene_homologs": gene_homologs_scenarios,
    "gene_aa_sequence": gene_aa_sequence_scenarios,
    "gene_neighbors": gene_neighbors_scenarios,
    "gene_derived_metrics": gene_derived_metrics_scenarios,
    "gene_clusters_by_gene": gene_clusters_by_gene_scenarios,
    "gene_response_profile": gene_response_profile_scenarios,
    "resolve_gene": resolve_gene_scenarios,
    "genes_by_function": genes_by_function_scenarios,
    # Batch B
    "pathway_enrichment": pathway_enrichment_scenarios,
    "cluster_enrichment": cluster_enrichment_scenarios,
    "differential_expression_by_ortholog": differential_expression_by_ortholog_scenarios,
    "genes_by_homolog_group": genes_by_homolog_group_scenarios,
    "genes_in_cluster": genes_in_cluster_scenarios,
    "search_homolog_groups": search_homolog_groups_scenarios,
    # Batch C
    "list_publications": list_publications_scenarios,
    "list_experiments": list_experiments_scenarios,
    "list_clustering_analyses": list_clustering_analyses_scenarios,
    "list_derived_metrics": list_derived_metrics_scenarios,
    "list_metabolites": list_metabolites_scenarios,
    "list_metabolite_assays": list_metabolite_assays_scenarios,
    "search_ontology": search_ontology_scenarios,
    "ontology_landscape": ontology_landscape_scenarios,
    # Annotation-trust surface (PR 3a): the vocabulary-backed filter types
    # give list_filter_values real degenerate axes (vocab -> pivot -> warning).
    "list_filter_values": list_filter_values_scenarios,
    # Batch D
    "genes_by_metabolite": (
        lambda: genes_by_metabolite_scenarios() + go_transport_gbm_scenarios()),
    "metabolites_by_gene": (
        lambda: metabolites_by_gene_scenarios() + go_transport_mbg_scenarios()),
    "metabolites_by_quantifies_assay": metabolites_by_quantifies_assay_scenarios,
    "metabolites_by_flags_assay": metabolites_by_flags_assay_scenarios,
    "assays_by_metabolite": assays_by_metabolite_scenarios,
    "discussed_by_publication": discussed_by_publication_scenarios,
    # Batch E
    "genes_by_numeric_metric": genes_by_numeric_metric_scenarios,
    "genes_by_boolean_metric": genes_by_boolean_metric_scenarios,
    "genes_by_categorical_metric": genes_by_categorical_metric_scenarios,
    # Annotation-trust surface (PR 3b): term-side drill-down.
    "ontology_term_details": ontology_term_details_scenarios,
    # KEGG module completeness (Build B).
    "kegg_module_completeness": kegg_module_completeness_scenarios,
    # DE table quality surface: pre-flight check against target genes.
    "de_table_qc": de_table_qc_scenarios,
    # Custom gene-set ORA over DE tables (sibling of pathway_enrichment).
    "gene_set_enrichment": gene_set_enrichment_scenarios,
}
