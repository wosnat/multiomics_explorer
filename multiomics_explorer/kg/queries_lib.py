"""Shared query builders for MCP tools, CLI, and tests.

Each builder returns a (cypher, params) tuple. The caller is responsible
for executing the query via GraphConnection.execute_query(cypher, **params).
"""

import re
from typing import Literal

from multiomics_explorer.kg.constants import two_state

# Ontology type configuration — the single registry driving every ontology
# builder: labels, edges, indexes, hierarchy walks, trust axes, row columns,
# term-side projections, facets and forward bridges.
#
# Per-entry keys (annotation-trust surface, 2026-08):
#   label / gene_rel / hierarchy_rels / fulltext_index  — graph names.
#   trust        — comparable trust axes: normalized axis name -> edge prop.
#                  Absent key = axis not carried. `rank_prop` is NOT an axis:
#                  it is the sort key for the one-edge-per-(gene, term) rebind.
#   compact_edge — materially-important edge categoricals: compact column,
#                  filterable, rolled up, auto-warned on `warn_values`.
#   verbose_edge — native trust detail, verbose only, never a filter. Entries
#                  are either a bare prop name (column == prop) or a
#                  (edge_prop, output_column) pair.
#   facet        — term-side facet ({prop, param}) bound on `t` after the walk.
#   term_compact / term_verbose         — search_ontology term columns.
#   term_details_compact / _verbose     — ontology_term_details (PR 3b).
#   rank_order   — ordered-categorical representative-edge key (TCDB):
#                  {prop, order, then}; replaces `rank_prop` there.
#   lineage_calls_column — computed per-row column listing the call kinds on
#                  the row's lineage (TCDB `tcdb_calls`).
#   gate         — gene-edge gate ({prop, pass, override_param}, TCDB): every
#                  annotation traversal keeps `pass` edges by default.
#   bridges_out  — forward-only (rel, target_ontology, link_kind) triples.
#
# The registry declares SHAPE only. Values / descriptions / ranges / signals
# come from `ControlledVocabulary` at runtime (see build_vocab_values).
_TRUST_AXES_ORDER: tuple[str, ...] = ("sources", "evidence", "evidence_score", "tier")

# Trust-axis sets shared by several ontologies (Layer-B `sources` + `evidence`
# landed on all 14 functional gene-edge types in KG-SYNC-005).
_TRUST_SOURCES_EVIDENCE = {"sources": "sources", "evidence": "evidence"}
_TRUST_SOURCES_EVIDENCE_SCORE = {
    "sources": "sources", "evidence": "evidence",
    "evidence_score": "evidence_score",
}

ONTOLOGY_CONFIG = {
    "go_bp": {
        "label": "BiologicalProcess",
        "gene_rel": "Gene_involved_in_biological_process",
        "hierarchy_rels": [
            "Biological_process_is_a_biological_process",
            "Biological_process_part_of_biological_process",
        ],
        "fulltext_index": "biologicalProcessFullText",
        "trust": dict(_TRUST_SOURCES_EVIDENCE_SCORE),
        "term_compact": ["gene_count", "organism_count"],
        "term_details_compact": ["direct_gene_count"],
        "term_details_verbose": "*",
    },
    "go_mf": {
        "label": "MolecularFunction",
        "gene_rel": "Gene_enables_molecular_function",
        "hierarchy_rels": [
            "Molecular_function_is_a_molecular_function",
            "Molecular_function_part_of_molecular_function",
        ],
        "fulltext_index": "molecularFunctionFullText",
        "trust": dict(_TRUST_SOURCES_EVIDENCE_SCORE),
        "term_compact": ["gene_count", "organism_count"],
        "term_details_compact": ["direct_gene_count"],
        "term_details_verbose": "*",
    },
    "go_cc": {
        "label": "CellularComponent",
        "gene_rel": "Gene_located_in_cellular_component",
        "hierarchy_rels": [
            "Cellular_component_is_a_cellular_component",
            "Cellular_component_part_of_cellular_component",
        ],
        "fulltext_index": "cellularComponentFullText",
        "trust": dict(_TRUST_SOURCES_EVIDENCE_SCORE),
        "term_compact": ["gene_count", "organism_count"],
        "term_details_compact": ["direct_gene_count"],
        "term_details_verbose": "*",
    },
    "ec": {
        "label": "EcNumber",
        "gene_rel": "Gene_catalyzes_ec_number",
        "hierarchy_rels": ["Ec_number_is_a_ec_number"],
        "fulltext_index": "ecNumberFullText",
        "trust": dict(_TRUST_SOURCES_EVIDENCE_SCORE),
        "term_compact": ["gene_count", "organism_count"],
        "term_details_compact": ["direct_gene_count"],
        "term_details_verbose": "*",
    },
    "kegg": {
        "label": "KeggTerm",
        "gene_rel": "Gene_has_kegg_ko",
        "hierarchy_rels": ["Kegg_term_is_a_kegg_term"],
        "fulltext_index": "keggFullText",
        "discusses_rel": "Publication_discusses_kegg_pathway",
        "trust": dict(_TRUST_SOURCES_EVIDENCE),
        "term_compact": ["gene_count", "organism_count"],
        # reaction_count / metabolite_count live on pathway terms only
        # (strip rule: absent on KO / module rows).
        "term_details_compact": [
            "direct_gene_count", "reaction_count", "metabolite_count",
        ],
        "term_details_verbose": "*",
        "bridges_out": [
            ("Kegg_term_in_brite_category", "brite", "membership"),
            ("Kegg_term_in_kegg_module", "kegg_module", "membership"),
        ],
    },
    "cog_category": {
        "label": "CogFunctionalCategory",
        "gene_rel": "Gene_in_cog_category",
        "hierarchy_rels": [],
        "fulltext_index": "cogCategoryFullText",
        "trust": dict(_TRUST_SOURCES_EVIDENCE),
        "term_compact": ["gene_count", "organism_count"],
        "term_details_compact": ["code"],
        "term_details_verbose": "*",
    },
    "cyanorak_role": {
        "label": "CyanorakRole",
        "gene_rel": "Gene_has_cyanorak_role",
        "hierarchy_rels": ["Cyanorak_role_is_a_cyanorak_role"],
        "fulltext_index": "cyanorakRoleFullText",
        "trust": dict(_TRUST_SOURCES_EVIDENCE),
        "term_compact": ["gene_count", "organism_count"],
        "term_details_compact": ["code", "direct_gene_count"],
        "term_details_verbose": "*",
    },
    "tigr_role": {
        # Two-level since the 2026-08-29 KG (subrole -> mainrole); mainroles
        # are slug ids (`tigr.role:energy_metabolism`), subroles numeric.
        "label": "TigrRole",
        "gene_rel": "Gene_has_tigr_role",
        "hierarchy_rels": ["Tigr_role_is_a_tigr_role"],
        "fulltext_index": "tigrRoleFullText",
        "trust": dict(_TRUST_SOURCES_EVIDENCE),
        "term_compact": ["gene_count", "organism_count"],
        "term_details_compact": ["code", "direct_gene_count", "ncbifam_family_count"],
        "term_details_verbose": "*",
    },
    "pfam": {
        "label": "Pfam",
        "gene_rel": "Gene_has_pfam",
        "hierarchy_rels": ["Pfam_in_pfam_clan"],
        "fulltext_index": "pfamFullText",
        "parent_label": "PfamClan",
        "parent_fulltext_index": "pfamClanFullText",
        "trust": dict(_TRUST_SOURCES_EVIDENCE_SCORE),
        "term_compact": ["gene_count", "organism_count"],
        # `pfam_id` (spec §4) is not a Pfam node property in the KG-SYNC-005
        # baseline; `short_name` is the accession-side prop that exists.
        "term_details_compact": ["short_name"],
        "term_details_verbose": "*",
        "bridges_out": [
            ("Pfam_in_interpro_entry", "interpro", "membership"),
        ],
    },
    "brite": {
        "label": "BriteCategory",
        "gene_rel": "Gene_has_kegg_ko",
        "hierarchy_rels": ["Brite_category_is_a_brite_category"],
        "fulltext_index": "briteCategoryFullText",
        "bridge": {
            "node_label": "KeggTerm",
            "edge": "Kegg_term_in_brite_category",
        },
        # BRITE binds `r` on the Gene_has_kegg_ko edge, so it carries KEGG's
        # axes (spec §4: "(kegg's)").
        "trust": dict(_TRUST_SOURCES_EVIDENCE),
        "facet": {"prop": "tree", "param": "tree"},
        "term_compact": ["gene_count", "organism_count"],
        "term_details_compact": ["tree", "tree_code"],
        "term_details_verbose": "*",
    },
    "tcdb": {
        "label": "TcdbFamily",
        "gene_rel": "Gene_has_tcdb_family",
        "hierarchy_rels": ["Tcdb_family_is_a_tcdb_family"],
        "fulltext_index": "tcdbFamilyFullText",
        # Name shown for a term: unnamed subfamilies / systems carry
        # "<named ancestor> — subfamily <id>" here (see _term_name_cypher).
        "display_name_prop": "display_name",
        # KG 3a: one edge per (gene, node, tcdb_call); no evidence_score.
        "trust": {"sources": "sources", "evidence": "evidence", "tier": "tier"},
        # Representative edge of a (gene, node) pair (G2): ordered
        # categorical on `prop`, then `then` DESC.
        "rank_order": {
            "prop": "tcdb_call",
            "order": ["diamond_best_hit", "diamond_tier", "eggnog"],
            "then": "identity",
        },
        # Per-row call kinds on the row's lineage (node, ancestors,
        # descendants) — computed, not an edge prop (G2).
        "lineage_calls_column": "tcdb_calls",
        "compact_edge": {
            "tcdb_call": {"prop": "tcdb_call"},
            "tcdb_gate": {"prop": "tcdb_gate"},
        },
        "verbose_edge": [
            "identity", "qcov", "evalue",
            ("scov", "tcdb_scov"),
            ("rank", "tcdb_best_hit_rank"),
            ("bitscore", "tcdb_bitscore"),
            ("bitscore_ratio", "tcdb_bitscore_ratio"),
        ],
        # G1 gate: every gene -> TCDB annotation traversal keeps `pass`
        # edges; `override_param` (G4) adds the below-gate rows.
        "gate": {
            "prop": "tcdb_gate",
            "pass": ["direct", "annotated"],
            "override_param": "include_weak_tcdb_hits",
        },
        "term_compact": ["gene_count", "organism_count"],
        "term_verbose": [
            "superfamily", "tcdb_substrate_count", "direction", "proteins",
        ],
        "term_details_compact": [
            "tcdb_id", "tc_class_id", "direct_gene_count", "member_count",
            "superfamily", "tcdb_substrate_count", "direction",
            "direction_basis", "proteins",
        ],
        "term_details_verbose": "*",
        "bridges_out": [
            ("Tcdb_family_has_pfam_domain", "pfam", "composition"),
            ("Tcdb_family_involved_in_biological_process", "go_bp", "composition"),
            ("Tcdb_family_enables_molecular_function", "go_mf", "composition"),
            ("Tcdb_family_located_in_cellular_component", "go_cc", "composition"),
        ],
    },
    "cazy": {
        "label": "CazyFamily",
        "gene_rel": "Gene_has_cazy_family",
        "hierarchy_rels": ["Cazy_family_is_a_cazy_family"],
        "fulltext_index": "cazyFamilyFullText",
        "trust": dict(_TRUST_SOURCES_EVIDENCE_SCORE),
        "term_compact": ["gene_count", "organism_count"],
        "term_details_compact": ["cazy_id", "direct_gene_count"],
        "term_details_verbose": "*",
    },
    "subcellular_localization": {
        "label": "SubcellularLocalization",
        "gene_rel": "Gene_has_subcellular_localization",
        "hierarchy_rels": [],
        "fulltext_index": "subcellularLocalizationFullText",
        # No trust axes — PSORTb carries a native scalar only.
        "verbose_edge": [("score", "localization_score")],
        "term_compact": ["gene_count", "organism_count"],
        "term_details_compact": ["psortb_id"],
        "term_details_verbose": "*",
    },
    "signal_peptide_type": {
        "label": "SignalPeptideType",
        "gene_rel": "Gene_has_signal_peptide_type",
        "hierarchy_rels": [],
        "fulltext_index": "signalPeptideTypeFullText",
        "verbose_edge": [
            ("probability", "signal_peptide_probability"),
            ("cleavage_site", "signal_peptide_cleavage_site"),
            ("cleavage_probability", "signal_peptide_cleavage_probability"),
        ],
        "term_compact": ["gene_count", "organism_count"],
        "term_details_compact": ["signalp_id"],
        "term_details_verbose": "*",
    },
    "interpro": {
        "label": "InterproEntry",
        "gene_rel": "Gene_has_interpro_entry",
        "hierarchy_rels": ["Interpro_entry_is_a_interpro_entry"],
        "fulltext_index": "interproEntryFullText",
        "trust": dict(_TRUST_SOURCES_EVIDENCE),
        "verbose_edge": [
            "libraries", "evalue_library", "evalue", "match_count",
            "start", "end",
        ],
        "facet": {"prop": "interpro_type", "param": "interpro_type"},
        "term_compact": ["gene_count", "organism_count"],
        "term_details_compact": [
            "interpro_id", "interpro_type", "direct_gene_count", "member_count",
        ],
        "term_details_verbose": "*",
        "bridges_out": [
            ("Interpro_entry_related_to_ec_number", "ec", "router"),
            ("Interpro_entry_related_to_cazy_family", "cazy", "router"),
        ],
    },
    "ncbifam": {
        "label": "NcbifamFamily",
        "gene_rel": "Gene_has_ncbifam_family",
        "hierarchy_rels": [],
        "fulltext_index": "ncbifamFamilyFullText",
        "trust": dict(_TRUST_SOURCES_EVIDENCE),
        "verbose_edge": ["evalue", "bit_score", "start", "end"],
        "term_compact": ["gene_count", "organism_count"],
        "term_verbose": ["family_type", "gene_symbol"],
        "term_details_compact": ["ncbifam_id", "family_type", "gene_symbol"],
        "term_details_verbose": "*",
        "bridges_out": [
            ("Ncbifam_family_in_interpro_entry", "interpro", "membership"),
            # JCVI TIGRFAMs 15.0 role archive, family -> role; read outward
            # only -- the KG asserts a gene role from it solely for
            # equivalog families.
            ("Ncbifam_family_has_tigr_role", "tigr_role", "router"),
        ],
    },
    "merops": {
        "label": "MeropsFamily",
        "gene_rel": "Gene_has_merops_family",
        "hierarchy_rels": ["Merops_family_is_a_merops_family"],
        "fulltext_index": "meropsFamilyFullText",
        "trust": {
            "sources": "sources", "evidence": "evidence",
            "evidence_score": "evidence_score", "tier": "tier",
            "rank_prop": "confidence_score",
        },
        "compact_edge": {
            "call_class": {
                "prop": "call_class",
                "warn_values": ["nonpeptidase_homolog"],
            },
        },
        "verbose_edge": [
            "confidence_score", "pfam_support", "best_hit_kind", "identity",
            "qcov", "evalue", "consensus_n", "best_hit_id",
        ],
        "term_compact": ["gene_count", "organism_count"],
        "term_verbose": ["family_class", "catalytic_type", "peptidase_gene_count"],
        "term_details_compact": [
            "merops_id", "family_class", "catalytic_type", "peptidase_gene_count",
            "peptidase_organism_count", "direct_gene_count", "member_count",
            "cleavage_summary", "cleavage_p1_residues", "known_cleavage_count",
        ],
        "term_details_verbose": "*",
        "bridges_out": [
            ("Merops_family_has_pfam_domain", "pfam", "composition"),
        ],
    },
    "kegg_module": {
        "label": "KeggModule",
        "gene_rel": "Gene_has_kegg_ko",
        "hierarchy_rels": ["Kegg_module_is_a_kegg_module"],
        "fulltext_index": "keggModuleFullText",
        "bridge": {"node_label": "KeggTerm", "edge": "Kegg_term_in_kegg_module"},
        # binds `r` on Gene_has_kegg_ko, so it carries KEGG's trust axes (as BRITE)
        "trust": dict(_TRUST_SOURCES_EVIDENCE),
        # Third facet (after BRITE `tree`, InterPro `interpro_type`). Dense on
        # every level in the KG, so binding on `t` works at any level. The facet
        # machinery adds the `module_type` column to term / gene / landscape rows.
        "facet": {"prop": "module_type", "param": "module_type"},
        "term_compact": ["gene_count", "organism_count"],
        # module_id / step_count / definition / direct_gene_count live on
        # level-3 modules only (strip rule: absent on class rows).
        "term_details_compact": [
            "module_type", "module_id", "step_count", "definition",
            "direct_gene_count", "complete_organism_count",
        ],
        "term_details_verbose": "*",
        "bridges_out": [
            ("Kegg_module_in_kegg_pathway", "kegg", "membership"),
        ],
    },
}

# Term-side columns every ontology row already projects from `t`. A facet whose
# prop is one of these does not become an extra owned row column (BRITE's
# `tree` is already a first-class row column; InterPro's `interpro_type` is not).
_STANDARD_TERM_ROW_COLUMNS: frozenset[str] = frozenset({"tree", "tree_code"})

# param name -> (owning ontology key, node prop). Generated from the registry so
# a new facet is one config entry (spec §7, design §7).
_FACET_PARAMS: dict[str, tuple[str, str]] = {
    cfg["facet"]["param"]: (key, cfg["facet"]["prop"])
    for key, cfg in ONTOLOGY_CONFIG.items()
    if cfg.get("facet")
}

# Trust filter params -> the config axis they need. `call_class` is not an
# axis: it is declared per-ontology under `compact_edge`.
TRUST_FILTER_AXIS: dict[str, str] = {
    "sources": "sources",
    "evidence": "evidence",
    "max_tier": "tier",
    "min_evidence_score": "evidence_score",
}
# Pre-3b private name — kept as an alias for one release (spec §13 ii).
_TRUST_FILTER_AXIS = TRUST_FILTER_AXIS

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _safe_identifier(value: str, what: str) -> str:
    """Guard a graph identifier that cannot be passed as a `$param`.

    Labels, relationship types and property names are structural in Cypher.
    Every caller sources them from ONTOLOGY_CONFIG or ControlledVocabulary,
    but the guard keeps an unexpected value from reaching the query text.
    """
    if not _IDENTIFIER_RE.match(value or ""):
        raise ValueError(f"Invalid {what} '{value}'.")
    return value


def verbose_edge_pairs(cfg: dict) -> list[tuple[str, str]]:
    """Normalize `verbose_edge` entries to (edge_prop, output_column) pairs.

    A bare string means column == prop; a 2-tuple means (prop, column) —
    needed for PSORTb `score -> localization_score` and the three SignalP
    columns, which keep their existing prefixed names (design §1).
    """
    pairs: list[tuple[str, str]] = []
    for entry in cfg.get("verbose_edge") or []:
        if isinstance(entry, str):
            pairs.append((entry, entry))
        else:
            prop, column = entry
            pairs.append((prop, column))
    return pairs


# Pre-3b private name — kept as an alias for one release (spec §13 ii).
_verbose_edge_pairs = verbose_edge_pairs


def _ontology_cfg(ontology: str) -> dict:
    """Look up an ONTOLOGY_CONFIG entry, raising the standard ValueError."""
    if ontology not in ONTOLOGY_CONFIG:
        raise ValueError(
            f"Invalid ontology '{ontology}'. Valid: {sorted(ONTOLOGY_CONFIG)}"
        )
    return ONTOLOGY_CONFIG[ontology]


def _term_name_cypher(cfg: dict, var: str = "t") -> str:
    """Cypher for a term's display name.

    `coalesce(<var>.<display_name_prop>, <var>.name)` when the ontology
    declares a `display_name_prop` (TCDB), else plain `<var>.name`.
    `build_ontology_term_details` is the one exception: its batch mixes
    ontologies in a single query, so it writes the coalesce directly.
    """
    prop = cfg.get("display_name_prop")
    if prop:
        return f"coalesce({var}.{prop}, {var}.name)"
    return f"{var}.name"


def ontology_trust_axes(ontology: str) -> list[str]:
    """Comparable trust axes the ontology's gene edge carries.

    Returns a subset of ('sources', 'evidence', 'evidence_score', 'tier') in
    that canonical order — never `rank_prop`, which is a sort key, not an axis.
    Drives the envelope `trust_axes` key and the unsupported-axis message.
    """
    cfg = _ontology_cfg(ontology)
    trust = cfg.get("trust") or {}
    return [axis for axis in _TRUST_AXES_ORDER if axis in trust]


def ontology_row_columns(
    ontology: str, verbose: bool, *, force_trust_axes: bool = False,
) -> list[str]:
    """Row columns a gene × term row of `ontology` OWNS.

    Compact = comparable + materially-important: `evidence` (the single
    compact trust column, spec §0), the ontology's facet column when it is not
    already a standard term column (InterPro `interpro_type`), and every
    `compact_edge` categorical (MEROPS `call_class`).

    Verbose appends the remaining trust axes (`sources`, `evidence_score`,
    `tier` — whichever the edge carries) and then the native detail from
    `verbose_edge`, under its output-column names.

    `force_trust_axes` adds the remaining trust axes to a *compact* column
    set without the native detail. The gene×term detail builders project
    that set unconditionally so the envelope rollups (`by_tier`,
    `by_sources`, `evidence_score_stats`) and the tier-null auto-warning
    have something to read; the api layer then strips the extra axes off
    compact rows, which stay byte-identical.

    The api layer strips every column an ontology does not own; owned-but-null
    columns stay (there `null` is information — design §3).
    """
    cfg = _ontology_cfg(ontology)
    trust = cfg.get("trust") or {}

    columns: list[str] = []
    if "evidence" in trust:
        columns.append("evidence")
    facet = cfg.get("facet")
    if facet and facet["prop"] not in _STANDARD_TERM_ROW_COLUMNS:
        columns.append(facet["prop"])
    columns.extend(cfg.get("compact_edge") or {})
    if cfg.get("lineage_calls_column"):
        columns.append(cfg["lineage_calls_column"])
    if not verbose and not force_trust_axes:
        return columns

    for axis in ("sources", "evidence_score", "tier"):
        if axis in trust:
            columns.append(axis)
    if not verbose:
        return columns
    columns.extend(column for _prop, column in _verbose_edge_pairs(cfg))
    return columns


def ontology_edge_row_columns() -> frozenset[str]:
    """Every gene×term row column sourced from the gene→term *edge*.

    Trust axes, `compact_edge` categoricals and `verbose_edge` native
    detail — but never a facet, which is a term-node property. Consumers
    that treat a row as a *term* fact (enrichment's TERM2GENE passthrough)
    must drop these: the first gene's edge is not a property of the term.
    """
    columns: set[str] = set()
    for cfg in ONTOLOGY_CONFIG.values():
        columns.update(cfg.get("trust") or {})
        columns.update(cfg.get("compact_edge") or {})
        columns.update(column for _prop, column in _verbose_edge_pairs(cfg))
        if cfg.get("lineage_calls_column"):
            columns.add(cfg["lineage_calls_column"])
    columns.discard("rank_prop")
    return frozenset(columns)


def build_trust_filter_clause(
    ontology: str,
    *,
    sources: list[str] | None = None,
    evidence: list[str] | None = None,
    max_tier: int | None = None,
    min_evidence_score: float | None = None,
    call_class: list[str] | None = None,
    tcdb_call: list[str] | None = None,
    rel_var: str = "r",
) -> tuple[str, dict]:
    """Build the trust WHERE fragment bound on the gene→leaf rel var.

    Returns a bare conjunction (no leading `WHERE` / `AND`) plus its params, so
    callers splice it into whichever WHERE the gene→leaf MATCH already has.
    Empty string + empty params when nothing is filtered — defaults never
    filter on trust (design §1 ground rule 1).

    Clause forms (spec §7.1):
      sources            any(s IN $sources WHERE s IN r.sources)
      evidence           r.evidence IN $evidence
      max_tier           (r.tier <= $max_tier OR r.tier IS NULL)   — keeps the
                         tier-null bucket (TCDB eggNOG-only edges)
      min_evidence_score r.evidence_score >= $min_evidence_score
      call_class         r.call_class IN $call_class
      tcdb_call          r.tcdb_call IN $tcdb_call   (TCDB compact_edge)

    Raises ValueError naming the ontology's axes when an axis the ontology does
    not carry is filtered on.
    """
    cfg = _ontology_cfg(ontology)
    trust = cfg.get("trust") or {}
    compact_edge = cfg.get("compact_edge") or {}
    axes = ontology_trust_axes(ontology)

    def _unsupported(param: str) -> ValueError:
        carried = ", ".join(axes + sorted(compact_edge)) or "none"
        return ValueError(
            f"Filter '{param}' is not supported for ontology '{ontology}'. "
            f"{ontology} carries: {carried}. "
            f"Discover the per-ontology axes with "
            f"list_filter_values(filter_type='trust_axes')."
        )

    parts: list[str] = []
    params: dict = {}

    requested = {
        "sources": sources, "evidence": evidence, "max_tier": max_tier,
        "min_evidence_score": min_evidence_score,
    }
    for param, value in requested.items():
        if value is None:
            continue
        axis = _TRUST_FILTER_AXIS[param]
        if axis not in trust:
            raise _unsupported(param)
        prop = _safe_identifier(trust[axis], "trust property")
        if param == "sources":
            parts.append(f"any(s IN $sources WHERE s IN {rel_var}.{prop})")
        elif param == "evidence":
            parts.append(f"{rel_var}.{prop} IN $evidence")
        elif param == "max_tier":
            parts.append(
                f"({rel_var}.{prop} <= $max_tier OR {rel_var}.{prop} IS NULL)"
            )
        else:
            parts.append(f"{rel_var}.{prop} >= $min_evidence_score")
        params[param] = value

    if call_class is not None:
        if "call_class" not in compact_edge:
            raise _unsupported("call_class")
        prop = _safe_identifier(
            compact_edge["call_class"]["prop"], "compact_edge property"
        )
        parts.append(f"{rel_var}.{prop} IN $call_class")
        params["call_class"] = call_class

    if tcdb_call is not None:
        if "tcdb_call" not in compact_edge:
            raise _unsupported("tcdb_call")
        prop = _safe_identifier(
            compact_edge["tcdb_call"]["prop"], "compact_edge property"
        )
        parts.append(f"{rel_var}.{prop} IN $tcdb_call")
        params["tcdb_call"] = tcdb_call

    return " AND ".join(parts), params


def ontology_gate_clause(
    ontology: str, *, rel_var: str = "r", include_weak: bool = False,
) -> str:
    """Gate predicate on the gene→term edge, or "" (G1).

    TCDB declares `gate`: every annotation / ontology traversal keeps the
    `pass` edges (`tcdb_gate IN ['direct','annotated']`). `include_weak`
    (the gate's `override_param`, G4) drops the predicate. Ontologies with no
    gate return "" whatever `include_weak` says (documented no-op).
    """
    gate = _ontology_cfg(ontology).get("gate")
    if not gate or include_weak:
        return ""
    return _gate_pass_predicate(gate, rel_var)


def _gate_pass_predicate(gate: dict, rel_var: str) -> str:
    prop = _safe_identifier(gate["prop"], "gate property")
    values = ", ".join(f"'{v}'" for v in gate["pass"])
    return f"{rel_var}.{prop} IN [{values}]"


def _and_join(*parts: str) -> str:
    return " AND ".join(p for p in parts if p)


def _rank_order_case(rank_order: dict, rel_var: str) -> str:
    """`CASE r.<prop> WHEN v0 THEN n-1 ... ELSE -1 END` (higher = better)."""
    prop = _safe_identifier(rank_order["prop"], "rank_order property")
    order = rank_order["order"]
    whens = " ".join(
        f"WHEN '{v}' THEN {len(order) - 1 - i}" for i, v in enumerate(order)
    )
    return f"CASE {rel_var}.{prop} {whens} ELSE -1 END"


def _lineage_calls_cypher(
    cfg: dict, *, g: str = "g", t: str = "t", weak_expr: str | None = None,
) -> str:
    """`tcdb_calls` expression for a (gene, node) row (G2).

    The call kinds on the gene's gate-passing edges to the row's node, its
    ancestors or its descendants, in precedence order. `weak_expr` (a boolean
    Cypher expression, true on a row only `include_weak_tcdb_hits` adds) lets
    below-gate calls count on those rows.
    """
    rank_order = cfg["rank_order"]
    prop = _safe_identifier(rank_order["prop"], "rank_order property")
    hier = "|".join(cfg["hierarchy_rels"])
    gate = cfg.get("gate")
    gate_pred = _gate_pass_predicate(gate, "rl") if gate else ""
    if gate_pred and weak_expr:
        gate_pred = f"({gate_pred} OR {weak_expr})"
    # ancestors: (t)-[:is_a*]->(l); descendants: (t)<-[:is_a*]-(l)
    lineage = (
        f"(l = {t} OR ({t})-[:{hier}*1..4]->(l)"
        f" OR ({t})<-[:{hier}*1..4]-(l))"
    )
    where = _and_join(gate_pred, lineage)
    order = ", ".join(f"'{v}'" for v in rank_order["order"])
    return (
        f"[k IN [{order}] WHERE k IN "
        f"[({g})-[rl:{cfg['gene_rel']}]->(l:{cfg['label']}) WHERE {where}"
        f" | rl.{prop}]]"
    )


def _resolve_facet(
    ontology: str,
    *,
    tree: str | None = None,
    interpro_type: str | None = None,
    module_type: str | None = None,
) -> tuple[str, str, str] | None:
    """Validate the facet params and return (prop, param, value) or None.

    Facets are term-side node properties declared per ontology under `facet`
    and bound on `t` AFTER the hierarchy walk. Passing a facet param to an
    ontology that does not own it raises ValueError.
    """
    requested = {
        "tree": tree, "interpro_type": interpro_type, "module_type": module_type,
    }
    resolved: tuple[str, str, str] | None = None
    for param, value in requested.items():
        if value is None:
            continue
        owner, prop = _FACET_PARAMS[param]
        if ontology != owner:
            raise ValueError(
                f"{param} filter is only valid for ontology='{owner}'"
            )
        resolved = (prop, param, value)
    return resolved


def _ontology_row_return_cypher(
    ontology: str, verbose: bool, *, rel_var: str = "r",
    force_trust_axes: bool = False, include_weak: bool = False,
) -> str:
    """Comma-prefixed RETURN fragment projecting `ontology_row_columns`.

    Trust axes / compact_edge / verbose_edge columns come from the gene→leaf
    relationship (or, on the one-edge rebind, from the best-edge map — the
    `r.<prop>` access syntax is identical for both). The facet column comes
    from the term (`t.interpro_type`). Empty string when the ontology owns no
    row columns in this mode.
    """
    cfg = _ontology_cfg(ontology)
    trust = cfg.get("trust") or {}
    columns = ontology_row_columns(
        ontology, verbose, force_trust_axes=force_trust_axes,
    )
    if not columns:
        return ""

    facet = cfg.get("facet")
    facet_prop = facet["prop"] if facet else None
    compact_edge = cfg.get("compact_edge") or {}
    verbose_props = {column: prop for prop, column in _verbose_edge_pairs(cfg)}

    lineage_col = cfg.get("lineage_calls_column")
    gate = cfg.get("gate")
    weak_expr = (
        f"NOT ({_gate_pass_predicate(gate, rel_var)})"
        if gate and include_weak else None
    )

    parts: list[str] = []
    for column in columns:
        if column == facet_prop:
            parts.append(f"t.{column} AS {column}")
        elif lineage_col and column == lineage_col:
            parts.append(
                f"{_lineage_calls_cypher(cfg, weak_expr=weak_expr)} AS {column}"
            )
        elif column in trust:
            parts.append(f"{rel_var}.{trust[column]} AS {column}")
        elif column in compact_edge:
            parts.append(f"{rel_var}.{compact_edge[column]['prop']} AS {column}")
        else:
            parts.append(f"{rel_var}.{verbose_props[column]} AS {column}")
    return ",\n       " + ",\n       ".join(parts)


def _ontology_row_edge_props(
    ontology: str, verbose: bool, *, force_trust_axes: bool = False,
) -> list[str]:
    """Edge props the row columns need, for the best-edge rebind map."""
    cfg = _ontology_cfg(ontology)
    trust = cfg.get("trust") or {}
    compact_edge = cfg.get("compact_edge") or {}
    verbose_props = {column: prop for prop, column in _verbose_edge_pairs(cfg)}
    facet = cfg.get("facet")
    facet_prop = facet["prop"] if facet else None

    lineage_col = cfg.get("lineage_calls_column")
    props: list[str] = []
    for column in ontology_row_columns(
        ontology, verbose, force_trust_axes=force_trust_axes,
    ):
        if column == facet_prop or column == lineage_col:
            continue
        if column in trust:
            props.append(trust[column])
        elif column in compact_edge:
            props.append(compact_edge[column]["prop"])
        else:
            props.append(verbose_props[column])
    return props


def _best_edge_rank_key(cfg: dict) -> str | dict:
    """Sort key for the one-edge-per-(gene, term) rebind.

    `rank_order` (TCDB: an ordered categorical on `tcdb_call`, then
    `identity` DESC — returned as the config dict); else `rank_prop` when the
    ontology declares one (MEROPS `confidence_score`); else `evidence_score`
    when the edge carries it; else the attachment's own level, i.e. spec
    §3.1's "most specific attachment" tiebreak. Never an e-value or bit score
    — those are native scalars whose direction differs (design §1).
    """
    if cfg.get("rank_order"):
        return cfg["rank_order"]
    trust = cfg.get("trust") or {}
    if trust.get("rank_prop"):
        return trust["rank_prop"]
    if "evidence_score" in trust:
        return trust["evidence_score"]
    return "attachment_level"


def _uses_best_edge_rebind(
    ontology: str, verbose: bool, *, force_trust_axes: bool = False,
) -> bool:
    """True when a rollup row needs the one-edge-per-(gene, term) rebind.

    Hierarchical ontologies only: a rollup row's `t` is an ancestor reachable
    through several gene edges, so `RETURN DISTINCT ... r.*` would emit one row
    per edge (the latent PSORTb-era duplication). Flat ontologies have exactly
    one (gene, term) edge and keep the direct OPTIONAL MATCH.
    """
    cfg = _ontology_cfg(ontology)
    return bool(cfg["hierarchy_rels"]) and bool(
        ontology_row_columns(ontology, verbose, force_trust_axes=force_trust_axes)
    )


def _best_edge_rebind_cypher(
    ontology: str,
    verbose: bool,
    *,
    trust_frag: str = "",
    distinct_head: str = "WITH DISTINCT t, g",
    force_trust_axes: bool = False,
    include_weak: bool = False,
) -> str:
    """Cypher for the one-edge-per-(gene, term) rebind (spec §7.2).

    Collects every gene edge that reaches `t` (leaf or ancestor), keeps the
    best one by the ontology's rank key (ties → deepest attachment), and
    rebinds it as `r` — a map whose
    `r.<prop>` accesses read exactly like the relationship's.

    `trust_frag` is the same trust conjunction the gene→leaf MATCH carries,
    rebuilt on `r2`: an edge the filter removed must not come back as the
    row's "best" one (a `max_tier=2` row may never report `tier=3`).

    A gated ontology (TCDB) also gates `r2` unless `include_weak`; with it,
    gate-passing edges still sort first so a row the default call returns
    keeps its default representative edge (G4: the switch only adds rows).
    An ordered-categorical `rank_order` sorts by the category rank, then the
    `then` prop DESC (G2).
    """
    cfg = _ontology_cfg(ontology)
    label = cfg["label"]
    gene_rel = cfg["gene_rel"]
    gate = cfg.get("gate")

    bridge = cfg.get("bridge")
    if bridge:
        edge_pattern = (
            f"(g)-[r2:{gene_rel}]->(:{bridge['node_label']})"
            f"-[:{bridge['edge']}]->(l2:{label})"
        )
    else:
        edge_pattern = f"(g)-[r2:{gene_rel}]->(l2:{label})"

    rel_union = "|".join(cfg["hierarchy_rels"])
    depth = "*0..1" if cfg.get("parent_label") else "*0.."
    walk_pattern = f"-[:{rel_union}{depth}]->(t)"

    edge_map, sort_list = _best_edge_map_and_sort(
        ontology, verbose, rel_var="r2", leaf_var="l2",
        force_trust_axes=force_trust_axes, include_weak=include_weak,
    )
    edge_where = _and_join(
        "" if include_weak or not gate else _gate_pass_predicate(gate, "r2"),
        trust_frag,
    )
    trust_where = f"            WHERE {edge_where}\n" if edge_where else ""

    return (
        f"{distinct_head}\n"
        f"WITH t, g, [{edge_pattern}{walk_pattern}\n"
        f"{trust_where}"
        f"            | {edge_map}] AS edges\n"
        f"WITH t, g, head(apoc.coll.sortMulti(edges, {sort_list})) AS r\n"
    )


def _best_edge_map_and_sort(
    ontology: str,
    verbose: bool,
    *,
    rel_var: str,
    leaf_var: str,
    force_trust_axes: bool = False,
    include_weak: bool = False,
) -> tuple[str, str]:
    """(edge map, sortMulti key list) for the one-edge-per-(gene, term) pick.

    Shared by the re-walk rebind (`_best_edge_rebind_cypher`, `r2` / `l2`)
    and the head-edge rollup (2d.4 C5, `r` / `leaf`), so both rank edges
    with exactly the same map entries and keys.
    """
    cfg = _ontology_cfg(ontology)
    rank_key = _best_edge_rank_key(cfg)
    gate = cfg.get("gate")
    r = rel_var

    row_props = _ontology_row_edge_props(
        ontology, verbose, force_trust_axes=force_trust_axes,
    )
    entries = [f"{prop}: {r}.{prop}" for prop in row_props]
    sort_keys: list[str] = []
    if gate and include_weak:
        entries.append(
            f"gate_rank: CASE WHEN {_gate_pass_predicate(gate, r)}"
            " THEN 1 ELSE 0 END"
        )
        sort_keys.append("gate_rank")
    if isinstance(rank_key, dict):
        then = _safe_identifier(rank_key["then"], "rank_order property")
        entries.append(f"call_rank: {_rank_order_case(rank_key, r)}")
        entries.append(f"then_rank: coalesce({r}.{then}, -1.0)")
        sort_keys.extend(["call_rank", "then_rank"])
    elif rank_key != "attachment_level":
        if rank_key not in row_props:
            entries.append(f"{rank_key}: {r}.{rank_key}")
        sort_keys.append(rank_key)
    # Secondary key (backlog 2.1): equal primary scores pick the deepest
    # attachment (higher `level` = more specific), so a rollup row never
    # reports a `superseded` ancestor edge over a most-specific descendant
    # with the same score. Levels are always in the map.
    entries.append(f"attachment_level: {leaf_var}.level")
    sort_keys.append("attachment_level")
    # Final tie-break (KG ask A6, 2026-10-28): edges still tied fell back to
    # storage order, which changes per import, so `sources` flipped between
    # builds. Leaf id, then sources, both ascending.
    entries.append(f"attachment_id: {leaf_var}.id")
    entries.append(
        f"sources_key: apoc.text.join(coalesce({r}.sources, []), ',')"
    )
    sort_keys.extend(["^attachment_id", "^sources_key"])
    edge_map = "{" + ", ".join(entries) + "}"
    sort_list = "[" + ", ".join(f"'{k}'" for k in sort_keys) + "]"
    return edge_map, sort_list


def build_vocab_values(*, applies_to: str, prop: str) -> tuple[str, dict]:
    """Read one `ControlledVocabulary` node (spec §7.6).

    `ControlledVocabulary` owns values / descriptions / ranges; the registry
    owns shape. Callers cache per process and fall back to
    `build_vocab_pivot_values` (plus a warning) when the node is missing.

    `value_descriptions` (KG B1, 2026-08-29) is a list parallel to `values`
    carrying per-value text; absent on nodes that predate it.

    RETURN keys: values, value_descriptions, description, value_type, sparse,
    min_value, max_value.
    """
    cypher = (
        "MATCH (v:ControlledVocabulary "
        "{applies_to: $applies_to, property: $prop})\n"
        "RETURN v.values AS values,\n"
        "       v.value_descriptions AS value_descriptions,\n"
        "       v.description AS description,\n"
        "       v.value_type AS value_type, v.sparse AS sparse,\n"
        "       v.min_value AS min_value, v.max_value AS max_value"
    )
    return cypher, {"applies_to": applies_to, "prop": prop}


def build_vocab_pivot_values(
    *, applies_to: str, prop: str, kind: Literal["edge", "node"],
) -> tuple[str, dict]:
    """Derive a value set from the graph when the vocabulary node is missing.

    `applies_to` is a relationship type (`kind='edge'`) or a node label
    (`kind='node'`); both are structural in Cypher and cannot be `$param`s, so
    they are identifier-guarded instead.

    RETURN keys: value.
    """
    prop = _safe_identifier(prop, "property name")
    if kind == "edge":
        rel_type = _safe_identifier(applies_to, "relationship type")
        cypher = (
            f"MATCH ()-[r:{rel_type}]->()\n"
            f"RETURN DISTINCT r.{prop} AS value\n"
            "ORDER BY value"
        )
    elif kind == "node":
        label = _safe_identifier(applies_to, "node label")
        cypher = (
            f"MATCH (n:{label})\n"
            f"RETURN DISTINCT n.{prop} AS value\n"
            "ORDER BY value"
        )
    else:
        raise ValueError(f"kind must be 'edge' or 'node', got {kind!r}")
    return cypher, {}


def build_evidence_score_signals(
    *, edge_types: list[str],
) -> tuple[str, dict]:
    """Read the `evidence_score` signal list per edge type (spec §7.6).

    Surfaced as the envelope `evidence_score_signals` whenever
    `min_evidence_score` is applied, so a cutoff says which signals it fired on.

    RETURN keys: edge_type, signals, signal_count.
    """
    cypher = (
        "MATCH (v:ControlledVocabulary)\n"
        "WHERE v.applies_to IN $edge_types AND v.property = 'evidence_score'\n"
        "RETURN v.applies_to AS edge_type, v.signals AS signals,\n"
        "       v.signal_count AS signal_count\n"
        "ORDER BY edge_type"
    )
    return cypher, {"edge_types": edge_types}


def _hierarchy_walk(
    ontology: str,
    direction: Literal["up", "down"],
    root_label: str | None = None,
) -> dict:
    """Return Cypher fragments for ontology hierarchy walks.

    Consumed by genes_by_ontology builders and (post-refactor)
    ontology_landscape. Dispatches on ONTOLOGY_CONFIG + known special
    cases (Pfam cross-label, flat ontologies).

    Args:
        ontology: one of ALL_ONTOLOGIES.
        direction: 'up' = gene → leaf → ancestor at target level.
                   'down' = root-at-input → descendants → genes.
        root_label: used only when ontology='pfam' + direction='down';
                    distinguishes Pfam root (no walk) vs PfamClan root
                    (walk down via Pfam_in_pfam_clan).

    Returns:
        dict with keys:
          - leaf_label: str — label for the gene-bound node.
          - gene_rel: str — relationship from Gene to leaf.
          - rel_union: str — '|'.join(hierarchy_rels) (empty for flat).
          - bind_up: str — Cypher for gene→leaf binding (direction=up).
          - walk_up: str — Cypher for leaf→ancestor walk (direction=up).
          - walk_down: str — Cypher for root→leaf walk (direction=down).
    """
    if direction not in ("up", "down"):
        raise ValueError(
            f"direction must be 'up' or 'down', got '{direction}'"
        )
    if ontology not in ONTOLOGY_CONFIG:
        raise ValueError(
            f"Invalid ontology '{ontology}'. "
            f"Valid: {sorted(ONTOLOGY_CONFIG)}"
        )

    cfg = ONTOLOGY_CONFIG[ontology]
    leaf_label = cfg["label"]
    gene_rel = cfg["gene_rel"]
    hierarchy_rels = cfg["hierarchy_rels"]
    rel_union = "|".join(hierarchy_rels)

    # --- Pfam: cross-label two-level ontology ---
    if ontology == "pfam":
        bind_up = (
            f"MATCH (g:Gene {{organism_name: $org}})"
            f"-[r:{gene_rel}]->(leaf:Pfam)"
        )
        # *0..1 because Pfam.level=1 (t=leaf) OR PfamClan.level=0 (t=clan)
        walk_up = (
            "MATCH (leaf)-[:Pfam_in_pfam_clan*0..1]->(t)\n"
            "WHERE t:Pfam OR t:PfamClan"
        )
        if direction == "up":
            # Parenthesize the label guard so downstream callers can safely
            # append `AND ...` without altering operator precedence.
            walk_up_safe = (
                "MATCH (leaf)-[:Pfam_in_pfam_clan*0..1]->(t)\n"
                "WHERE (t:Pfam OR t:PfamClan)"
            )
            return {
                "leaf_label": leaf_label,
                "gene_rel": gene_rel,
                "rel_union": "Pfam_in_pfam_clan",
                "bind_up": bind_up,
                "walk_up": walk_up_safe,
                "walk_down": "",
            }
        # direction == "down"
        if root_label == "PfamClan":
            walk_down = (
                "MATCH (t:PfamClan)<-[:Pfam_in_pfam_clan]-(leaf:Pfam)"
            )
        elif root_label == "Pfam":
            # Pfam root has no descendants in this 2-level ontology
            walk_down = ""
        else:
            raise ValueError(
                f"For ontology='pfam' direction='down', root_label must "
                f"be 'Pfam' or 'PfamClan', got {root_label!r}"
            )
        return {
            "leaf_label": leaf_label,
            "gene_rel": gene_rel,
            "rel_union": "Pfam_in_pfam_clan",
            "bind_up": bind_up,
            "walk_up": walk_up,
            "walk_down": walk_down,
        }

    # --- Bridge ontologies (2-hop gene → intermediate → leaf) ---
    bridge = cfg.get("bridge")
    if bridge:
        bridge_edge = bridge["edge"]
        bridge_node = bridge["node_label"]
        bind_up = (
            f"MATCH (g:Gene {{organism_name: $org}})"
            f"-[r:{gene_rel}]->(ko:{bridge_node})"
            f"-[:{bridge_edge}]->(leaf:{leaf_label})"
        )
        walk_up = f"MATCH (leaf)-[:{rel_union}*0..]->(t:{leaf_label})"
        walk_down = (
            f"MATCH (t:{leaf_label})<-[:{rel_union}*0..]-(leaf:{leaf_label})"
        )
        return {
            "leaf_label": leaf_label,
            "gene_rel": gene_rel,
            "rel_union": rel_union,
            "bind_up": bind_up,
            "walk_up": walk_up,
            "walk_down": walk_down,
        }

    # --- Flat ontologies (no hierarchy_rels): t = leaf ---
    if not hierarchy_rels:
        bind_up = (
            f"MATCH (g:Gene {{organism_name: $org}})"
            f"-[r:{gene_rel}]->(t:{leaf_label})"
        )
        return {
            "leaf_label": leaf_label,
            "gene_rel": gene_rel,
            "rel_union": "",
            "bind_up": bind_up,
            "walk_up": "",
            "walk_down": "",
        }

    # --- Single-label tree ontologies (GO BP/MF/CC, EC, KEGG, CyanoRak) ---
    bind_up = (
        f"MATCH (g:Gene {{organism_name: $org}})"
        f"-[r:{gene_rel}]->(leaf:{leaf_label})"
    )
    walk_up = f"MATCH (leaf)-[:{rel_union}*0..]->(t:{leaf_label})"
    walk_down = (
        f"MATCH (t:{leaf_label})<-[:{rel_union}*0..]-(leaf:{leaf_label})"
    )
    return {
        "leaf_label": leaf_label,
        "gene_rel": gene_rel,
        "rel_union": rel_union,
        "bind_up": bind_up,
        "walk_up": walk_up,
        "walk_down": walk_down,
    }


def build_resolve_gene(
    *, identifier: str, organism_names: list[str] | None = None
) -> tuple[str, dict]:
    """Resolve an identifier to Gene nodes.

    ``organism_names``: exact canonical organism names (pre-resolved by
    the api layer); ``None`` = no filter, ``[]`` = 0 rows.
    """
    cypher = (
        "MATCH (g:Gene)\n"
        "WHERE (\n"
        "    toLower(g.locus_tag) = toLower($identifier)\n"
        "    OR toLower(g.gene_name) = toLower($identifier)\n"
        "    OR ANY(id IN g.all_identifiers WHERE toLower(id) = toLower($identifier))\n"
        "  )\n"
        "  AND ($organism_names IS NULL OR g.organism_name IN $organism_names)\n"
        "RETURN g.locus_tag AS locus_tag, g.gene_name AS gene_name,\n"
        "       g.product AS product, g.organism_name AS organism_name\n"
        "ORDER BY g.organism_name, g.locus_tag"
    )
    return cypher, {"identifier": identifier, "organism_names": organism_names}


def _genes_by_function_filter_clause() -> str:
    """Return the shared WHERE filter expression for genes_by_function builders."""
    return (
        "($organism_names IS NULL OR g.organism_name IN $organism_names)\n"
        "  AND ($min_quality = 0 OR g.annotation_quality >= $min_quality)\n"
        "  AND ($gene_categories IS NULL OR g.gene_category IN $gene_categories)"
    )


def _genes_by_function_params(
    *,
    search_text: str,
    organism_names: list[str] | None = None,
    gene_categories: list[str] | None = None,
    min_quality: int = 0,
) -> dict:
    return {
        "search_text": search_text, "organism_names": organism_names,
        "gene_categories": gene_categories, "min_quality": min_quality,
    }


def build_genes_by_function_summary(
    *,
    search_text: str,
    organism_names: list[str] | None = None,
    gene_categories: list[str] | None = None,
    min_quality: int = 0,
) -> tuple[str, dict]:
    """Build summary Cypher for genes_by_function.

    Uses conditional counting to compute total_search_hits (fulltext hits
    before post-filters) and total_matching (after filters) in a single pass.

    RETURN keys: total_search_hits, total_matching, by_organism, by_category,
    score_max, score_median.
    """
    filt = _genes_by_function_filter_clause()
    cypher = (
        "CALL db.index.fulltext.queryNodes('geneFullText', $search_text)\n"
        "YIELD node AS g, score\n"
        f"WITH g, score,\n"
        f"     CASE WHEN {filt}\n"
        "     THEN 1 ELSE 0 END AS matches\n"
        "WITH count(g) AS total_search_hits,\n"
        "     sum(matches) AS total_matching,\n"
        "     max(CASE WHEN matches = 1 THEN score END) AS score_max,\n"
        "     percentileDisc(\n"
        "       CASE WHEN matches = 1 THEN score END, 0.5\n"
        "     ) AS score_median,\n"
        "     [x IN collect(\n"
        "       CASE WHEN matches = 1 THEN g.organism_name END\n"
        "     ) WHERE x IS NOT NULL] AS organisms,\n"
        "     [x IN collect(\n"
        "       CASE WHEN matches = 1 THEN g.gene_category END\n"
        "     ) WHERE x IS NOT NULL] AS categories\n"
        "RETURN total_search_hits, total_matching, score_max, score_median,\n"
        "       apoc.coll.frequencies(organisms) AS by_organism,\n"
        "       apoc.coll.frequencies(categories) AS by_category"
    )
    return cypher, _genes_by_function_params(
        search_text=search_text, organism_names=organism_names,
        gene_categories=gene_categories, min_quality=min_quality,
    )


def build_genes_by_function(
    *,
    search_text: str,
    organism_names: list[str] | None = None,
    gene_categories: list[str] | None = None,
    min_quality: int = 0,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for genes_by_function.

    RETURN keys (compact): locus_tag, gene_name, product,
    organism_name, gene_category, annotation_quality, score.
    RETURN keys (verbose): adds function_description, gene_summary.
    """
    params = _genes_by_function_params(
        search_text=search_text, organism_names=organism_names,
        gene_categories=gene_categories, min_quality=min_quality,
    )

    verbose_cols = (
        ",\n       g.function_description AS function_description"
        ",\n       g.gene_summary AS gene_summary"
        if verbose else ""
    )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    filt = _genes_by_function_filter_clause()
    cypher = (
        "CALL db.index.fulltext.queryNodes('geneFullText', $search_text)\n"
        "YIELD node AS g, score\n"
        f"WHERE {filt}\n"
        "RETURN g.locus_tag AS locus_tag, g.gene_name AS gene_name,\n"
        "       g.product AS product, g.organism_name AS organism_name,\n"
        "       g.gene_category AS gene_category,\n"
        f"       g.annotation_quality AS annotation_quality, score{verbose_cols}\n"
        f"ORDER BY score DESC, g.locus_tag{skip_clause}{limit_clause}"
    )
    return cypher, params


# TCDB transport arm (spec docs/tool-specs/tcdb-cleanup-surface.md, G1).
# Every transport-arm traversal (rows, envelope counts, evidence_sources /
# has_chemistry) walks `tcdb_gate = 'direct'` edges only — a direct edge
# always points at a `tc_system` — so all TCDB transport surfaces project the
# one (gene, system, metabolite) set the KG's transport precomputes
# (`Gene.transported_metabolite_count`, `Metabolite.transporter_gene_count`)
# are built over. Binds the gene→TCDB edge as `gt`. Never re-derive the gate
# from tcdb_call / tier / rank (KG note).
TCDB_DIRECT_GATE_PREDICATE = "gt.tcdb_gate = 'direct'"

# Opt-in family substrate walk (include_tcdb_family_substrates): a start node
# with more curated substrates than this is skipped and reported instead —
# a superfamily call says nothing about substrate (start rule 4). Removes
# exactly ABC 3.A.1 (546) and MFS 2.A.1 (468); the next-broadest start is
# 2.A.7 at 134. A constant, not a param.
TCDB_FAMILY_WALK_MAX_SUBSTRATES = 200

_TCDB_SUBSTRATE_RELS = (
    "Tcdb_family_transports_metabolite|Tcdb_family_transports_chemical_role"
)
_TCDB_ISA = "Tcdb_family_is_a_tcdb_family"
_TCDB_TRANSPORT_MATCH = (
    "MATCH (g:Gene)-[gt:Gene_has_tcdb_family]->"
    f"(tf:TcdbFamily)-[r:{_TCDB_SUBSTRATE_RELS}]->(m:Metabolite|ChemicalRole)"
)


def _tcdb_walk_start_where(*, cap_op: str = "<=") -> str:
    """Start rules 1-4 for the family walk, binding `g`, `gt`, `a` (G1).

    1. family / subfamily nodes only (never class / subclass);
    2. the deepest `annotated` node per lineage (skip `a` when the gene also
       has an annotated call on a node below it);
    3. no walk above a direct system (skip `a` when the gene has a `direct`
       edge to a system under it);
    4. the breadth cap on `tcdb_substrate_count` (`cap_op` `<=` keeps the
       walkable starts, `>` selects the capped ones the hint reports); a
       walkable start also needs `tcdb_substrate_count > 0` (a node with no
       curated substrate below it yields no rows, so it is not a start).
    `below_gate` edges never start a walk: only `annotated` edges do.
    """
    cap = TCDB_FAMILY_WALK_MAX_SUBSTRATES
    nonempty = "a.tcdb_substrate_count > 0 AND " if cap_op == "<=" else ""
    return (
        "gt.tcdb_gate = 'annotated'\n"
        "  AND a.level_kind IN ['tc_family', 'tc_subfamily']\n"
        f"  AND {nonempty}a.tcdb_substrate_count {cap_op} {cap}\n"
        "  AND NOT EXISTS { MATCH (g)-[ga:Gene_has_tcdb_family]->"
        "(d:TcdbFamily) WHERE ga.tcdb_gate = 'annotated'"
        f" AND (d)-[:{_TCDB_ISA}*1..4]->(a) }}\n"
        "  AND NOT EXISTS { MATCH (g)-[gd:Gene_has_tcdb_family]->"
        "(ds:TcdbFamily) WHERE gd.tcdb_gate = 'direct'"
        f" AND (ds)-[:{_TCDB_ISA}*1..4]->(a) }}"
    )


# Dedupe vs direct rows: a family row is dropped when the same (gene,
# metabolite) already has a direct row. Binds `g`, `m`.
_TCDB_NOT_DIRECT_TARGET = (
    "NOT EXISTS { MATCH (g)-[gx:Gene_has_tcdb_family]->(:TcdbFamily)"
    f"-[:{_TCDB_SUBSTRATE_RELS}]->(m) WHERE gx.tcdb_gate = 'direct' }}"
)


def _split_gene_metabolite_conditions(
    conditions: list[str],
) -> tuple[list[str], list[str]]:
    """Split shared filters into those binding only `g` and those on `m`."""
    m_conds = [c for c in conditions if re.search(r"\bm\.", c)]
    g_conds = [c for c in conditions if c not in m_conds]
    return g_conds, m_conds


def _tcdb_walk_match(
    conditions: list[str], *, anchor: Literal["gene", "metabolite"],
    indent: str = "", cap_op: str = "<=", dedupe: bool = True,
) -> str:
    """Family-walk MATCH (start rules 1-4 + walk + dedupe), binding
    `g`, `gt`, `a` (the attached start node), `m` (a substrate of one of its
    descendant systems) and `nsys` (how many of `a`'s descendant systems are
    curated with `m` — a property of (a, m) only). `conditions` are the
    shared filters on `g` / `m`.

    `anchor` picks the planning start — the input genes (mbg) or the input
    metabolites (gbm); a `WITH` between the two halves keeps the planner from
    scanning every metabolite / gene first. `cap_op='>'` selects the starts
    the breadth cap removes (the hint's skipped list).
    """
    g_conds, m_conds = _split_gene_metabolite_conditions(conditions)
    start = _tcdb_walk_start_where(cap_op=cap_op)
    tail = [_TCDB_NOT_DIRECT_TARGET] if dedupe else []
    gene_match = "MATCH (g:Gene)-[gt:Gene_has_tcdb_family]->(a:TcdbFamily)"
    sub_match = (
        f"MATCH (s:TcdbFamily {{level_kind: 'tc_system'}})"
        f"-[:{_TCDB_SUBSTRATE_RELS}]->(m:Metabolite|ChemicalRole)"
    )
    if anchor == "gene":
        lines = [
            gene_match,
            "WHERE " + " AND ".join(g_conds + [start]),
            "WITH DISTINCT g, gt, a",
            f"MATCH (s:TcdbFamily {{level_kind: 'tc_system'}})"
            f"-[:{_TCDB_ISA}*1..4]->(a)",
            f"MATCH (s)-[:{_TCDB_SUBSTRATE_RELS}]->(m:Metabolite|ChemicalRole)",
        ]
        last = m_conds + tail
        if last:
            lines.append("WHERE " + " AND ".join(last))
        lines.append("WITH g, gt, a, m, count(DISTINCT s) AS nsys")
    else:
        cap = TCDB_FAMILY_WALK_MAX_SUBSTRATES
        lines = [sub_match]
        if m_conds:
            lines.append("WHERE " + " AND ".join(m_conds))
        lines += [
            f"MATCH (s)-[:{_TCDB_ISA}*1..4]->(a:TcdbFamily)",
            "WHERE a.level_kind IN ['tc_family', 'tc_subfamily']"
            + (" AND a.tcdb_substrate_count > 0" if cap_op == "<=" else "")
            + f" AND a.tcdb_substrate_count {cap_op} {cap}",
            "WITH m, a, count(DISTINCT s) AS nsys",
            gene_match.replace("(a:TcdbFamily)", "(a)"),
            "WHERE " + " AND ".join(g_conds + [start] + tail),
        ]
    text = "\n".join(lines)
    return "\n".join(indent + line for line in text.split("\n")) + "\n"


def _tcdb_rep_edge(edges: str) -> str:
    """G2 representative edge of a collected edge list: call-kind precedence
    (best hit, tier, eggNOG), then identity DESC. Returns a map with
    `identity` / `tcdb_call` / `tcdb_gate`."""
    rank_order = ONTOLOGY_CONFIG["tcdb"]["rank_order"]
    return (
        "head(apoc.coll.sortMulti("
        f"[e IN {edges} | {{identity: e.identity, tcdb_call: e.tcdb_call,"
        f" tcdb_gate: e.tcdb_gate, call_rank: {_rank_order_case(rank_order, 'e')},"
        " then_rank: coalesce(e.identity, -1.0)}],"
        " ['call_rank', 'then_rank']))"
    )


def _tcdb_transport_return(
    *, route: str, verbose: bool, system_count: str = "null",
) -> str:
    """RETURN column list (no ORDER BY) for both TCDB transport arms.

    Binds `g`, `tf` (the row's TCDB node: the system on direct rows, the
    attached start node on family rows), `m`, `rep` (G2 representative
    edge map) and, on family rows, the descendant-system count.
    """
    calls = _lineage_calls_cypher(ONTOLOGY_CONFIG["tcdb"], g="g", t="tf")
    verbose_cols = (
        ",\n       g.gene_category AS gene_category"
        ",\n       m.inchikey AS metabolite_inchikey"
        ",\n       m.smiles AS metabolite_smiles"
        ",\n       m.mnxm_id AS metabolite_mnxm_id"
        ",\n       m.hmdb_id AS metabolite_hmdb_id"
        ",\n       null AS reaction_mnxr_id"
        ",\n       null AS reaction_rhea_ids"
        ",\n       tf.level_kind AS tcdb_level_kind"
        ",\n       tf.tc_class_id AS tc_class_id"
        ",\n       null AS go_chebi_ids"
        if verbose else ""
    )
    return (
        "RETURN g.locus_tag AS locus_tag,\n"
        "       g.gene_name AS gene_name,\n"
        "       g.product AS product,\n"
        "       'transport' AS evidence_source,\n"
        f"       '{route}' AS tcdb_route,\n"
        "       null AS reaction_id,\n"
        "       null AS reaction_name,\n"
        "       null AS ec_numbers,\n"
        "       null AS mass_balance,\n"
        "       tf.id AS tcdb_family_id,\n"
        "       coalesce(tf.display_name, tf.name) AS tcdb_family_name,\n"
        "       tf.id AS attached_tcdb_id,\n"
        "       tf.direction AS tcdb_direction,\n"
        "       rep.identity AS tcdb_identity,\n"
        f"       {calls} AS tcdb_calls,\n"
        f"       {system_count} AS tcdb_substrate_system_count,\n"
        "       m.id AS metabolite_id,\n"
        "       m.name AS metabolite_name,\n"
        "       m.formula AS metabolite_formula,\n"
        "       m.mass AS metabolite_mass,\n"
        "       m.chebi_id AS metabolite_chebi_id,\n"
        "       m.structure_kind AS metabolite_structure_kind,\n"
        f"{_GO_NULL_COLUMNS},\n"
        "       CASE WHEN m:ChemicalRole THEN 'chemical_role'"
        " ELSE 'metabolite' END AS target_kind"
        f"{verbose_cols}\n"
    )


# Cross-arm null padding for metabolism / GO rows (polymorphic row shape).
_TCDB_NULL_COLUMNS = (
    "       null AS tcdb_route,\n"
    "       null AS attached_tcdb_id, null AS tcdb_direction,"
    " null AS tcdb_identity,\n"
    "       null AS tcdb_calls, null AS tcdb_substrate_system_count,\n"
)

# Identity DESC with nulls (eggNOG representative edges) last.
_TCDB_IDENTITY_ORDER = (
    "CASE WHEN tcdb_identity IS NULL THEN 1 ELSE 0 END, tcdb_identity DESC"
)


def _tcdb_paging(params: dict, limit: int | None, offset: int) -> str:
    out = ""
    if offset:
        out += "\nSKIP $offset"
        params["offset"] = offset
    if limit is not None:
        out += "\nLIMIT $limit"
        params["limit"] = limit
    return out


# GO transport route (spec docs/tool-specs/go-transport-surface.md).
# Gene -> GO term (MF / BP) -> has-primary-input target (Metabolite or
# ChemicalRole). Namespace always derives from type(t) — MF term nodes lack
# the GeneOntology label, so labels(go) is unreliable.
GO_GENE_EDGES = (
    "Gene_enables_molecular_function|Gene_involved_in_biological_process"
)
GO_TARGET_EDGES = (
    "Molecular_function_transports_metabolite|"
    "Biological_process_transports_metabolite|"
    "Molecular_function_transports_chemical_role|"
    "Biological_process_transports_chemical_role"
)
GO_ISA_EDGES = (
    "Molecular_function_is_a_molecular_function|"
    "Biological_process_is_a_biological_process"
)
# Path-existence probe: gene has >=1 direct GO transport target.
GO_TRANSPORT_EXISTS = (
    "EXISTS {\n"
    f"    MATCH (g)-[:{GO_GENE_EDGES}]->()-[:{GO_TARGET_EDGES}]->()\n"
    "  }"
)

# Metabolite-only GO target edges (no ChemicalRole targets) — used by the
# per-gene / per-organism GO metabolite counts (go-transport-followups §4.1).
GO_METABOLITE_TARGET_EDGES = (
    "Molecular_function_transports_metabolite|"
    "Biological_process_transports_metabolite"
)
# Distinct Metabolite targets reached through the gene's own GO terms
# (direct only; roles and is_a-inherited targets not counted). Binds `g`.
GO_TRANSPORT_METABOLITE_COUNT = (
    "COUNT {\n"
    f"    MATCH (g)-[:{GO_GENE_EDGES}]->()"
    f"-[:{GO_METABOLITE_TARGET_EDGES}]->(m:Metabolite)\n"
    "    RETURN DISTINCT m\n"
    "  }"
)

# Metabolites reached by an organism's genes through GO transport terms
# (direct, Metabolite targets) — read from the KG denorm
# Metabolite.go_transport_organism_names (same set as list_metabolites'
# go_transport_organism_names). Binds `o` (OrganismTaxon).
GO_TRANSPORT_ORGANISM_METABOLITE_COUNT = (
    "COUNT { MATCH (m:Metabolite)"
    " WHERE o.preferred_name IN coalesce(m.go_transport_organism_names, []) }"
)

# GO namespace -> gene→GO edge type (the namespace is fixed by the edge
# type; is_a never crosses namespace).
GO_NAMESPACE_GENE_EDGE = {
    "molecular_function": "Gene_enables_molecular_function",
    "biological_process": "Gene_involved_in_biological_process",
}


def _go_gene_edge_filters(
    go_namespace: list[str] | None,
    go_evidence: list[str] | None,
) -> tuple[list[str], dict]:
    """GO-arm filter conditions on the gene→GO edge `r` (spec §4.3).

    `go_namespace` is mapped to gene→GO edge types (`$go_gene_edge_types`);
    `go_evidence` matches `r.evidence`. Validation is the api layer's job.
    """
    conditions: list[str] = []
    params: dict = {}
    if go_namespace:
        conditions.append("type(r) IN $go_gene_edge_types")
        params["go_gene_edge_types"] = [
            GO_NAMESPACE_GENE_EDGE[ns] for ns in go_namespace
        ]
    if go_evidence:
        conditions.append("r.evidence IN $go_evidence")
        params["go_evidence"] = go_evidence
    return conditions, params

# Cross-arm null padding for metabolism / transport rows of
# genes_by_metabolite / metabolites_by_gene (spec §4.2, §6.3).
_GO_NULL_COLUMNS = (
    "       null AS go_term_id, null AS go_term_name,"
    " null AS go_namespace, null AS go_evidence,\n"
    "       null AS go_sources, null AS go_term_depth,"
    " null AS go_axiom_term_id, null AS go_axiom_term_name"
)


def _go_transport_call(
    conditions: list[str],
    *,
    include_ancestors: bool,
    indent: str = "",
) -> str:
    """Inner ``CALL { ... }`` yielding GO-route bindings (spec §6.1).

    Yields ``g, r, go, t, m, a, go_term_depth`` where ``r`` is the gene→GO
    edge, ``go`` the gene's own term, ``a`` the axiom term naming the target
    via edge ``t`` (``a = go`` at depth 0) and ``m`` the target
    (Metabolite | ChemicalRole).

    ``include_ancestors=True`` adds a ``UNION ALL`` branch walking GO is_a
    ancestors of the gene's own term: only (gene, target) pairs the gene does
    NOT reach directly through any own term (dedup, design §3.3); one row per
    (gene, own term, target) at the minimum hop count, ties → lowest
    ``a.id`` (D4). ``conditions`` bind ``g`` / ``m`` / ``r`` (the gene→GO
    edge, e.g. the ``go_namespace`` / ``go_evidence`` filters) and apply to
    both branches; the inherited branch's ``NOT EXISTS`` dedup stays
    unfiltered, so a filtered result is a subset of the unfiltered one.
    """
    where = " AND ".join(conditions)
    lines = [
        "CALL {",
        f"  MATCH (g:Gene)-[r:{GO_GENE_EDGES}]->(go)"
        f"-[t:{GO_TARGET_EDGES}]->(m:Metabolite|ChemicalRole)",
        f"  WHERE {where}",
        "  RETURN g, r, go, t, m, go AS a, 0 AS go_term_depth",
    ]
    if include_ancestors:
        lines += [
            "  UNION ALL",
            f"  MATCH (g:Gene)-[r:{GO_GENE_EDGES}]->(go),",
            f"        p = (go)-[:{GO_ISA_EDGES}*1..]->(a),",
            f"        (a)-[t:{GO_TARGET_EDGES}]->(m:Metabolite|ChemicalRole)",
            f"  WHERE {where}",
            f"    AND NOT EXISTS {{ MATCH (g)-[:{GO_GENE_EDGES}]->()"
            f"-[:{GO_TARGET_EDGES}]->(m) }}",
            "  WITH g, r, go, m, a, t, length(p) AS d",
            "  ORDER BY d, a.id",
            "  WITH g, r, go, m, collect({a: a, t: t, d: d})[0] AS best",
            "  RETURN g, r, go, best.t AS t, m, best.a AS a,"
            " best.d AS go_term_depth",
        ]
    lines.append("}")
    return "\n".join(indent + line for line in lines)


def _go_transport_summary_block(
    conditions: list[str], *, include_ancestors: bool,
) -> str:
    """GO arm body for the gbm / mbg summary UNION (spec §6.4 item 3)."""
    return (
        _go_transport_call(
            conditions, include_ancestors=include_ancestors, indent="  ",
        )
        + "\n  RETURN g, null AS r, null AS tf, m, 'go_transport' AS es,\n"
        "         null AS troute,\n"
        "         go, go_term_depth AS gdepth"
    )


# Route-agreement pair-grouping pass for the gbm / mbg summaries
# (go-transport-followups §4.4): groups arm rows by (gene, target), tags
# each row with the pair's sorted evidence-source set, then UNWINDs back so
# row counts (total_matching etc.) are unchanged.
_PAIR_GROUPING_PASS = (
    "WITH g, m, collect({r: r, tf: tf, es: es, troute: troute,"
    " go: go, gdepth: gdepth}) AS arm_rows\n"
    "WITH g, m, arm_rows,"
    " apoc.coll.sort(apoc.coll.toSet([x IN arm_rows | x.es]))"
    " AS pair_sources\n"
    "UNWIND arm_rows AS x\n"
    "WITH g, x.r AS r, x.tf AS tf, m, x.es AS es, x.troute AS troute,\n"
    "     x.go AS go, x.gdepth AS gdepth, pair_sources\n"
)

# [{evidence_sources, pair_count}] over the collected summary `rows`
# (unsorted; the api layer sorts pair_count desc, then evidence_sources).
_BY_EVIDENCE_SOURCE_COMBINATION = (
    "[cc IN apoc.coll.toSet([row IN rows | row.pair_sources]) |\n"
    "          {evidence_sources: cc,\n"
    "           pair_count: size(apoc.coll.toSet("
    "[row IN rows WHERE row.pair_sources = cc"
    " | row.locus_tag + '|' + row.metabolite_id]))}]"
    " AS by_evidence_source_combination"
)


def _go_transport_detail_return(verbose: bool) -> str:
    """Shared RETURN column list (no ORDER BY) for both GO detail builders."""
    verbose_cols = (
        ",\n       g.gene_category AS gene_category"
        ",\n       m.inchikey AS metabolite_inchikey"
        ",\n       m.smiles AS metabolite_smiles"
        ",\n       m.mnxm_id AS metabolite_mnxm_id"
        ",\n       m.hmdb_id AS metabolite_hmdb_id"
        ",\n       null AS reaction_mnxr_id"
        ",\n       null AS reaction_rhea_ids"
        ",\n       null AS tcdb_level_kind"
        ",\n       null AS tc_class_id"
        ",\n       t.go_chebi_ids AS go_chebi_ids"
        if verbose else ""
    )
    return (
        "RETURN g.locus_tag AS locus_tag,\n"
        "       g.gene_name AS gene_name,\n"
        "       g.product AS product,\n"
        "       'go_transport' AS evidence_source,\n"
        f"{_TCDB_NULL_COLUMNS}"
        "       null AS reaction_id,\n"
        "       null AS reaction_name,\n"
        "       null AS ec_numbers,\n"
        "       null AS mass_balance,\n"
        "       null AS tcdb_family_id,\n"
        "       null AS tcdb_family_name,\n"
        "       m.id AS metabolite_id,\n"
        "       m.name AS metabolite_name,\n"
        "       m.formula AS metabolite_formula,\n"
        "       m.mass AS metabolite_mass,\n"
        "       m.chebi_id AS metabolite_chebi_id,\n"
        "       m.structure_kind AS metabolite_structure_kind,\n"
        "       go.id AS go_term_id,\n"
        "       go.name AS go_term_name,\n"
        "       CASE WHEN type(t) STARTS WITH 'Molecular_function'"
        " THEN 'molecular_function' ELSE 'biological_process' END"
        " AS go_namespace,\n"
        "       r.evidence AS go_evidence,\n"
        "       r.sources AS go_sources,\n"
        "       go_term_depth,\n"
        "       a.id AS go_axiom_term_id,\n"
        "       a.name AS go_axiom_term_name,\n"
        "       CASE WHEN m:ChemicalRole THEN 'chemical_role'"
        " ELSE 'metabolite' END AS target_kind"
        f"{verbose_cols}\n"
    )


_GO_NS_RANK_CYPHER = (
    "CASE go_namespace WHEN 'molecular_function' THEN 0 ELSE 1 END"
)
_GO_EVIDENCE_RANK_CYPHER = (
    "CASE go_evidence WHEN 'curated' THEN 0 WHEN 'family_inferred' THEN 1"
    " WHEN 'domain_inferred' THEN 2 ELSE 3 END"
)


def build_gene_overview_summary(
    *,
    locus_tags: list[str],
) -> tuple[str, dict]:
    """Build summary + not_found for gene_overview.

    RETURN keys: total_matching, by_organism, by_category,
    by_annotation_type, has_expression, has_significant_expression,
    has_orthologs, has_clusters, has_derived_metrics, has_chemistry,
    has_discussed, by_merops_class, has_ncbifam, has_tcdb, has_cazy,
    not_found.
    """
    cypher = (
        "UNWIND $locus_tags AS lt\n"
        "OPTIONAL MATCH (g:Gene {locus_tag: lt})\n"
        "WITH collect(lt) AS all_tags,\n"
        "     collect(g) AS genes,\n"
        "     collect(CASE WHEN g IS NULL THEN lt END) AS not_found_raw\n"
        "WITH [x IN not_found_raw WHERE x IS NOT NULL] AS not_found,\n"
        "     [g IN genes WHERE g IS NOT NULL] AS found\n"
        "WITH not_found, found,\n"
        "     size(found) AS total_matching,\n"
        "     [g IN found | g.organism_name] AS orgs,\n"
        "     [g IN found | g.gene_category] AS cats,\n"
        "     [g IN found | g.annotation_state] AS states,\n"
        "     apoc.coll.flatten([g IN found | g.annotation_types]) AS all_atypes\n"
        "RETURN total_matching,\n"
        "       apoc.coll.frequencies(orgs) AS by_organism,\n"
        "       apoc.coll.frequencies(cats) AS by_category,\n"
        "       apoc.coll.frequencies(all_atypes) AS by_annotation_type,\n"
        "       apoc.coll.frequencies(states) AS by_annotation_state,\n"
        "       size([g IN found WHERE g.expression_edge_count > 0]) AS has_expression,\n"
        "       size([g IN found WHERE (g.significant_up_count + g.significant_down_count) > 0]) AS has_significant_expression,\n"
        "       size([g IN found WHERE g.closest_ortholog_group_size > 0]) AS has_orthologs,\n"
        "       size([g IN found WHERE g.cluster_membership_count > 0]) AS has_clusters,\n"
        "       size([g IN found WHERE\n"
        "           coalesce(g.numeric_metric_count, 0)\n"
        "         + coalesce(g.boolean_metric_count, 0)\n"
        "         + coalesce(g.categorical_metric_count, 0) > 0]) AS has_derived_metrics,\n"
        # has_chemistry: metabolism arm OR direct-gate transport arm (G1 —
        # same predicate as the detail evidence_sources traversal). The
        # transport arm counts metabolite AND chemical-role substrates
        # (backlog 2c.19: role-only systems are transport chemistry too).
        "       size([g IN found WHERE EXISTS {\n"
        "         MATCH (g)-[:Gene_catalyzes_reaction]->(:Reaction)"
        "-[:Reaction_has_metabolite]->(:Metabolite)\n"
        "       } OR EXISTS {\n"
        "         MATCH (g)-[gt:Gene_has_tcdb_family]->(tf:TcdbFamily)"
        f"-[:{_TCDB_SUBSTRATE_RELS}]->(:Metabolite|ChemicalRole)\n"
        f"         WHERE {TCDB_DIRECT_GATE_PREDICATE}\n"
        # GO transport route (go-transport-surface §6.5).
        "       } OR EXISTS {\n"
        f"         MATCH (g)-[:{GO_GENE_EDGES}]->()-[:{GO_TARGET_EDGES}]->()\n"
        "       }]) AS has_chemistry,\n"
        # Literature "discusses" arm (Extension 1): count of input genes with
        # >=1 discussing publication. Drives the top_discussing_publications
        # envelope rollup gate in the api layer.
        "       size([g IN found WHERE\n"
        "           coalesce(g.discussed_in_publication_count, 0) > 0]) AS has_discussed,\n"
        # Annotation-trust rollups (design §8): protease-call classes across the
        # batch, and how many input genes carry any NCBIfam family call.
        "       apoc.coll.frequencies(apoc.coll.flatten(\n"
        "         [g IN found | coalesce(g.merops_classes, [])])) AS by_merops_class,\n"
        "       size([g IN found WHERE\n"
        "           coalesce(g.ncbifam_family_count, 0) > 0]) AS has_ncbifam,\n"
        # Family-count rollups (backlog 3.4): both read the KG precomputes
        # (tcdb_assignment_count = distinct gated TCDB targets minus
        # ancestors of another; cazy is flat).
        "       size([g IN found WHERE coalesce(g.tcdb_assignment_count, 0) > 0]) AS has_tcdb,\n"
        "       size([g IN found WHERE coalesce(g.cazy_family_count, 0) > 0]) AS has_cazy,\n"
        "       not_found"
    )
    return cypher, {"locus_tags": locus_tags}


def build_gene_overview(
    *,
    locus_tags: list[str],
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for gene_overview.

    RETURN keys (compact): locus_tag, gene_name, product, gene_category,
    annotation_quality, annotation_state, informative_annotation_types,
    organism_name, annotation_types,
    expression_edge_count, significant_up_count, significant_down_count,
    closest_ortholog_group_size, closest_ortholog_genera,
    cluster_membership_count, cluster_types,
    numeric_metric_count, boolean_metric_count, categorical_metric_count,
    reaction_count, catalyzed_metabolite_count,
    transported_metabolite_count (KG precompute over direct-gate systems),
    go_transport_metabolite_count (int — distinct Metabolite targets via the
    gene's own GO transport terms; direct only, roles not counted),
    tcdb_best_hit_identity (float | null — `identity` of the gene's rank-1
    `diamond_best_hit` edge, read live and NOT gated: a below-gate best hit
    is still reported; null = no best hit), discussed_in_publication_count,
    merops_classes (list, [] default — the protease call classes this gene
    carries), ncbifam_family_count (int, 0 default),
    tcdb_assignment_count (int, 0 default — KG precompute: distinct gated
    TCDB targets minus any that is an ancestor of another),
    cazy_family_count (int, 0 default),
    merops_evidence_score_max (float | null — sparse KG prop, NOT coalesced:
    null = no MEROPS call), evidence_sources ('transport' follows the
    direct-gate set).
    RETURN keys (verbose): adds gene_summary, function_description,
    all_identifiers, numeric_metric_types_observed,
    boolean_metric_types_observed, categorical_metric_types_observed,
    compartments_observed.
    """
    params: dict = {"locus_tags": locus_tags}

    verbose_cols = (
        ",\n       g.gene_summary AS gene_summary"
        ",\n       g.function_description AS function_description"
        ",\n       g.all_identifiers AS all_identifiers"
        ",\n       coalesce(g.numeric_metric_types_observed, []) AS numeric_metric_types_observed"
        ",\n       coalesce(g.boolean_metric_types_observed, []) AS boolean_metric_types_observed"
        ",\n       coalesce(g.categorical_metric_types_observed, []) AS categorical_metric_types_observed"
        ",\n       coalesce(g.compartments_observed, []) AS compartments_observed"
        # Publication "discusses" verbose list — pattern comprehension yields []
        # for a gene with no discussing publication (no CASE-NULL row needed).
        ",\n       [(g)<-[rdp:Publication_discusses_gene]-(pdp:Publication)"
        " | {doi: pdp.doi, prominence: rdp.prominence, evidence: rdp.evidence}]"
        " AS discussed_in_publications"
        if verbose else ""
    )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    # Phase 1 plumbing (spec §6.1): per-row chemistry counts +
    # path-existence-derived evidence_sources. The CASE/EXISTS form
    # avoids the false-positive 'metabolism' tag that a metabolite-level
    # rollup would produce on transport-only genes (e.g. cynD PMM0372).
    # 'transport' = a direct-gate TCDB system with a metabolite OR
    # chemical-role substrate (backlog 2c.19); 'metabolomics' stays
    # metabolite-only (roles have no assays). transported_metabolite_count
    # stays metabolites-only, so a gene can be 'transport' with count 0.
    chemistry_with = (
        "WITH g,\n"
        "  CASE WHEN EXISTS {\n"
        "    MATCH (g)-[:Gene_catalyzes_reaction]->(:Reaction)"
        "-[:Reaction_has_metabolite]->(:Metabolite)\n"
        "  } THEN ['metabolism'] ELSE [] END +\n"
        "  CASE WHEN EXISTS {\n"
        "    MATCH (g)-[gt:Gene_has_tcdb_family]->(tf:TcdbFamily)"
        f"-[:{_TCDB_SUBSTRATE_RELS}]->(:Metabolite|ChemicalRole)\n"
        f"    WHERE {TCDB_DIRECT_GATE_PREDICATE}\n"
        "  } THEN ['transport'] ELSE [] END +\n"
        "  CASE WHEN EXISTS {\n"
        "    MATCH (g)-[:Gene_catalyzes_reaction]->(:Reaction)"
        "-[:Reaction_has_metabolite]->(m:Metabolite)\n"
        "    WHERE coalesce(m.measured_assay_count, 0) > 0\n"
        "  } OR EXISTS {\n"
        "    MATCH (g)-[gt:Gene_has_tcdb_family]->(tf:TcdbFamily)"
        "-[:Tcdb_family_transports_metabolite]->(m:Metabolite)\n"
        "    WHERE coalesce(m.measured_assay_count, 0) > 0\n"
        f"      AND {TCDB_DIRECT_GATE_PREDICATE}\n"
        "  } THEN ['metabolomics'] ELSE [] END +\n"
        f"  CASE WHEN {GO_TRANSPORT_EXISTS}"
        " THEN ['go_transport'] ELSE [] END AS evidence_sources\n"
    )

    cypher = (
        "UNWIND $locus_tags AS lt\n"
        "MATCH (g:Gene {locus_tag: lt})\n"
        f"{chemistry_with}"
        "RETURN g.locus_tag AS locus_tag, g.gene_name AS gene_name,\n"
        "       g.product AS product, g.gene_category AS gene_category,\n"
        "       g.annotation_quality AS annotation_quality,\n"
        "       g.annotation_state AS annotation_state,\n"
        "       coalesce(g.informative_annotation_types, []) AS informative_annotation_types,\n"
        "       g.organism_name AS organism_name,\n"
        "       g.annotation_types AS annotation_types,\n"
        "       g.expression_edge_count AS expression_edge_count,\n"
        "       g.significant_up_count AS significant_up_count,\n"
        "       g.significant_down_count AS significant_down_count,\n"
        "       g.closest_ortholog_group_size AS closest_ortholog_group_size,\n"
        "       g.closest_ortholog_genera AS closest_ortholog_genera,\n"
        "       coalesce(g.cluster_membership_count, 0) AS cluster_membership_count,\n"
        "       coalesce(g.cluster_types, []) AS cluster_types,\n"
        "       coalesce(g.numeric_metric_count, 0) AS numeric_metric_count,\n"
        "       coalesce(g.boolean_metric_count, 0) AS boolean_metric_count,\n"
        "       coalesce(g.categorical_metric_count, 0) AS categorical_metric_count,\n"
        "       coalesce(g.reaction_count, 0) AS reaction_count,\n"
        "       coalesce(g.catalyzed_metabolite_count, 0) AS catalyzed_metabolite_count,\n"
        "       coalesce(g.transported_metabolite_count, 0) AS transported_metabolite_count,\n"
        # GO-route mirror of transported_metabolite_count (direct own-term
        # paths, Metabolite targets only; roles / is_a-inherited excluded).
        f"       {GO_TRANSPORT_METABOLITE_COUNT} AS go_transport_metabolite_count,\n"
        # Nearest characterised system: the rank-1 best hit's identity, read
        # live and deliberately NOT gated (rank, don't filter).
        "       head([(g)-[bh:Gene_has_tcdb_family"
        " {tcdb_call: 'diamond_best_hit', rank: 1}]->() | bh.identity])"
        " AS tcdb_best_hit_identity,\n"
        "       coalesce(g.discussed_in_publication_count, 0) AS discussed_in_publication_count,\n"
        # Annotation-trust routing signals (spec §7.8). merops_classes and
        # ncbifam_family_count are safe to default; merops_evidence_score_max
        # is surfaced uncoalesced — null
        # means "no MEROPS call", which is not the same as a weak one.
        "       coalesce(g.merops_classes, []) AS merops_classes,\n"
        "       coalesce(g.ncbifam_family_count, 0) AS ncbifam_family_count,\n"
        # Distinct gated TCDB targets minus any ancestor of another (KG
        # precompute, renamed from tcdb_family_count in 3a; test
        # invariants guard it against the gated leaf rows).
        "       coalesce(g.tcdb_assignment_count, 0) AS tcdb_assignment_count,\n"
        "       coalesce(g.cazy_family_count, 0) AS cazy_family_count,\n"
        "       g.merops_evidence_score_max AS merops_evidence_score_max,\n"
        f"       evidence_sources{verbose_cols}\n"
        f"ORDER BY g.locus_tag{skip_clause}{limit_clause}"
    )
    return cypher, params


def build_gene_details(
    *, locus_tags: list[str], limit: int | None = None, offset: int = 0,
) -> tuple[str, dict]:
    """Build query for full gene node properties (batch)."""
    params: dict = {"locus_tags": locus_tags}
    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    limit_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    cypher = (
        "UNWIND $locus_tags AS lt\n"
        "MATCH (g:Gene {locus_tag: lt})\n"
        f"RETURN g {{.*}} AS gene\nORDER BY g.locus_tag{skip_clause}{limit_clause}"
    )
    return cypher, params


def build_gene_details_summary(
    *, locus_tags: list[str],
) -> tuple[str, dict]:
    """Build summary query for gene details: total + not_found."""
    cypher = (
        "UNWIND $locus_tags AS lt\n"
        "OPTIONAL MATCH (g:Gene {locus_tag: lt})\n"
        "WITH collect(CASE WHEN g IS NOT NULL THEN lt END) AS found,\n"
        "     collect(CASE WHEN g IS NULL THEN lt END) AS not_found\n"
        "RETURN size(found) AS total_matching, not_found"
    )
    return cypher, {"locus_tags": locus_tags}



def build_gene_stub(*, gene_id: str) -> tuple[str, dict]:
    cypher = (
        "MATCH (g:Gene {locus_tag: $lt})\n"
        "RETURN g.locus_tag AS locus_tag, g.gene_name AS gene_name,\n"
        "       g.product AS product, g.organism_name AS organism_name"
    )
    return cypher, {"lt": gene_id}


def _gene_homologs_og_where(
    *,
    source: str | None = None,
    taxonomic_level: str | None = None,
    max_specificity_rank: int | None = None,
    cyanorak_roles: list[str] | None = None,
    cog_categories: list[str] | None = None,
) -> tuple[list[str], dict]:
    """Build OG filter conditions + params shared by gene_homologs builders."""
    conditions: list[str] = []
    params: dict = {}
    if source is not None:
        conditions.append("og.source = $source")
        params["source"] = source
    if taxonomic_level is not None:
        conditions.append("og.taxonomic_level = $level")
        params["level"] = taxonomic_level
    if max_specificity_rank is not None:
        conditions.append("og.specificity_rank <= $max_rank")
        params["max_rank"] = max_specificity_rank
    if cyanorak_roles is not None:
        conditions.append(
            "EXISTS { (og)-[:Og_has_cyanorak_role]->(cr:CyanorakRole)"
            " WHERE cr.id IN $cyanorak_roles }"
        )
        params["cyanorak_roles"] = cyanorak_roles
    if cog_categories is not None:
        conditions.append(
            "EXISTS { (og)-[:Og_in_cog_category]->(cc:CogFunctionalCategory)"
            " WHERE cc.id IN $cog_categories }"
        )
        params["cog_categories"] = cog_categories
    return conditions, params


def build_gene_homologs_summary(
    *,
    locus_tags: list[str],
    source: str | None = None,
    taxonomic_level: str | None = None,
    max_specificity_rank: int | None = None,
    cyanorak_roles: list[str] | None = None,
    cog_categories: list[str] | None = None,
) -> tuple[str, dict]:
    """Build summary + not_found/no_groups for gene_homologs.

    RETURN keys: total_matching, by_organism, by_source, not_found, no_groups,
    top_cyanorak_roles, top_cog_categories.
    """
    conditions, params = _gene_homologs_og_where(
        source=source, taxonomic_level=taxonomic_level,
        max_specificity_rank=max_specificity_rank,
        cyanorak_roles=cyanorak_roles,
        cog_categories=cog_categories,
    )
    params["locus_tags"] = locus_tags

    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""

    cypher = (
        "UNWIND $locus_tags AS lt\n"
        "OPTIONAL MATCH (g:Gene {locus_tag: lt})\n"
        "OPTIONAL MATCH (g)-[:Gene_in_ortholog_group]->(og:OrthologGroup)\n"
        f"{where_block}"
        "WITH lt, g, collect(og) AS groups\n"
        "WITH\n"
        "  collect(CASE WHEN g IS NULL THEN lt END) AS nf_raw,\n"
        "  collect(CASE WHEN g IS NOT NULL AND size(groups) = 0 THEN lt END) AS ng_raw,\n"
        "  [row IN collect({org: CASE WHEN size(groups) > 0 THEN g.organism_name END,\n"
        "                    srcs: [x IN groups | x.source],\n"
        "                    og_ids: [x IN groups | x.id]})\n"
        "   WHERE row.org IS NOT NULL] AS matched\n"
        "UNWIND CASE WHEN size(matched) = 0 THEN [null] ELSE matched END AS m\n"
        "WITH nf_raw, ng_raw,\n"
        "     [x IN collect(m.org) WHERE x IS NOT NULL] AS orgs,\n"
        "     apoc.coll.flatten([x IN collect(m.srcs) WHERE x IS NOT NULL]) AS sources,\n"
        "     apoc.coll.toSet(apoc.coll.flatten(\n"
        "       [x IN collect(m.og_ids) WHERE x IS NOT NULL])) AS all_og_ids\n"
        "UNWIND CASE WHEN size(all_og_ids) = 0 THEN [null] ELSE all_og_ids END AS og_id\n"
        "OPTIONAL MATCH (og_node:OrthologGroup {id: og_id})-[:Og_has_cyanorak_role]->(cr:CyanorakRole)\n"
        "OPTIONAL MATCH (og_node)-[:Og_in_cog_category]->(cc:CogFunctionalCategory)\n"
        "WITH nf_raw, ng_raw, orgs, sources,\n"
        "     collect(DISTINCT {id: cr.id, name: cr.name}) AS cr_pairs,\n"
        "     collect(DISTINCT {id: cc.id, name: cc.name}) AS cc_pairs\n"
        "WITH nf_raw, ng_raw, orgs, sources,\n"
        "     [p IN cr_pairs WHERE p.id IS NOT NULL | p.id + ' | ' + p.name] AS cr_items,\n"
        "     [p IN cc_pairs WHERE p.id IS NOT NULL | p.id + ' | ' + p.name] AS cc_items\n"
        "WITH *,\n"
        "     apoc.coll.frequencies(cr_items) AS cr_freq,\n"
        "     apoc.coll.frequencies(cc_items) AS cc_freq\n"
        "RETURN size(sources) AS total_matching,\n"
        "       apoc.coll.frequencies(orgs) AS by_organism,\n"
        "       apoc.coll.frequencies(sources) AS by_source,\n"
        "       [x IN nf_raw WHERE x IS NOT NULL] AS not_found,\n"
        "       [x IN ng_raw WHERE x IS NOT NULL] AS no_groups,\n"
        "       apoc.coll.sortMaps(\n"
        "         [x IN cr_freq | {id: split(x.item, ' | ')[0],\n"
        "                          name: split(x.item, ' | ')[1],\n"
        "                          count: x.count}],\n"
        "         'count')[0..5] AS top_cyanorak_roles,\n"
        "       apoc.coll.sortMaps(\n"
        "         [x IN cc_freq | {id: split(x.item, ' | ')[0],\n"
        "                          name: split(x.item, ' | ')[1],\n"
        "                          count: x.count}],\n"
        "         'count')[0..5] AS top_cog_categories"
    )
    return cypher, params


def build_gene_homologs(
    *,
    locus_tags: list[str],
    source: str | None = None,
    taxonomic_level: str | None = None,
    max_specificity_rank: int | None = None,
    cyanorak_roles: list[str] | None = None,
    cog_categories: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for gene_homologs.

    RETURN keys (compact): locus_tag, organism_name, group_id,
    consensus_gene_name, consensus_product, taxonomic_level, source,
    specificity_rank.
    RETURN keys (verbose): adds member_count, organism_count, genera,
    has_cross_genus_members, description, functional_description,
    cyanorak_roles, cog_categories.
    """
    conditions, params = _gene_homologs_og_where(
        source=source, taxonomic_level=taxonomic_level,
        max_specificity_rank=max_specificity_rank,
        cyanorak_roles=cyanorak_roles,
        cog_categories=cog_categories,
    )
    params["locus_tags"] = locus_tags

    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    if verbose:
        cypher = (
            "UNWIND $locus_tags AS lt\n"
            "MATCH (g:Gene {locus_tag: lt})-[:Gene_in_ortholog_group]->(og:OrthologGroup)\n"
            f"{where_block}"
            "OPTIONAL MATCH (og)-[:Og_has_cyanorak_role]->(cr:CyanorakRole)\n"
            "OPTIONAL MATCH (og)-[:Og_in_cog_category]->(cc:CogFunctionalCategory)\n"
            "WITH g, og,\n"
            "     [x IN collect(DISTINCT {id: cr.id, name: cr.name}) WHERE x.id IS NOT NULL] AS cyanorak_roles,\n"
            "     [x IN collect(DISTINCT {id: cc.id, name: cc.name}) WHERE x.id IS NOT NULL] AS cog_categories\n"
            "RETURN g.locus_tag AS locus_tag, g.organism_name AS organism_name,\n"
            "       og.id AS group_id,\n"
            "       og.consensus_gene_name AS consensus_gene_name,\n"
            "       og.consensus_product AS consensus_product,\n"
            "       og.taxonomic_level AS taxonomic_level, og.source AS source,\n"
            "       og.specificity_rank AS specificity_rank,\n"
            "       og.member_count AS member_count,\n"
            "       og.organism_count AS organism_count,\n"
            "       og.genera AS genera,\n"
            "       og.has_cross_genus_members AS has_cross_genus_members,\n"
            "       og.description AS description,\n"
            "       og.functional_description AS functional_description,\n"
            "       cyanorak_roles, cog_categories\n"
            f"ORDER BY g.locus_tag, og.specificity_rank, og.source{skip_clause}{limit_clause}"
        )
    else:
        cypher = (
            "UNWIND $locus_tags AS lt\n"
            "MATCH (g:Gene {locus_tag: lt})-[:Gene_in_ortholog_group]->(og:OrthologGroup)\n"
            f"{where_block}"
            "RETURN g.locus_tag AS locus_tag, g.organism_name AS organism_name,\n"
            "       og.id AS group_id,\n"
            "       og.consensus_gene_name AS consensus_gene_name,\n"
            "       og.consensus_product AS consensus_product,\n"
            "       og.taxonomic_level AS taxonomic_level, og.source AS source,\n"
            f"       og.specificity_rank AS specificity_rank\n"
            f"ORDER BY g.locus_tag, og.specificity_rank, og.source{skip_clause}{limit_clause}"
        )
    return cypher, params


def _list_publications_where(
    *,
    organism_names: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    search_text: str | None = None,
    author: str | None = None,
    publication_dois: list[str] | None = None,
    compartment: str | None = None,
) -> tuple[str, dict]:
    """Build WHERE clause and params for publication queries.

    Shared between build_list_publications and build_list_publications_summary.
    treatment_type / background_factors / growth_phases mirror the fragments
    _list_experiments_where uses for the same three filters (ANY(...) IN a
    lowercased list param), scoped to p.treatment_types / p.background_factors
    / p.growth_phases instead of the Experiment-node properties.
    """
    conditions: list[str] = []
    params: dict = {}

    if search_text:
        params["search_text"] = search_text

    if organism_names is not None:
        # Exact canonical names (pre-resolved by the api layer; may include
        # gene-less taxa such as 'Phage'). [] still filters → 0 rows.
        conditions.append(
            "ANY(o IN p.organisms WHERE o IN $organism_names)"
        )
        params["organism_names"] = organism_names

    if treatment_type:
        conditions.append(
            "ANY(t IN p.treatment_types WHERE toLower(t) IN $treatment_types)"
        )
        params["treatment_types"] = [t.lower() for t in treatment_type]

    if background_factors:
        conditions.append(
            "ANY(bf IN coalesce(p.background_factors, [])"
            " WHERE toLower(bf) IN $background_factors)"
        )
        params["background_factors"] = [bf.lower() for bf in background_factors]

    if growth_phases:
        conditions.append(
            "ANY(gp IN coalesce(p.growth_phases, [])"
            " WHERE toLower(gp) IN $growth_phases)"
        )
        params["growth_phases"] = [gp.lower() for gp in growth_phases]

    if author:
        conditions.append(
            "ANY(a IN p.authors WHERE toLower(a) CONTAINS toLower($author))"
        )
        params["author"] = author

    if publication_dois:
        conditions.append("toLower(p.doi) IN $publication_dois")
        params["publication_dois"] = [d.lower() for d in publication_dois]

    if compartment is not None:
        conditions.append("$compartment IN coalesce(p.compartments, [])")
        params["compartment"] = compartment

    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""
    return where_block, params


def build_list_publications(
    *,
    organism_names: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    search_text: str | None = None,
    author: str | None = None,
    publication_dois: list[str] | None = None,
    compartment: str | None = None,
    verbose: bool = False,
    limit: int | None = None,
) -> tuple[str, dict]:
    """Build Cypher for listing publications with experiment summaries.

    RETURN keys (compact): doi, title, authors, year, journal, study_type,
    organisms, experiment_count, treatment_types, background_factors, omics_types,
    clustering_analysis_count, cluster_types, growth_phases,
    derived_metric_count, derived_metric_value_kinds, compartments.
    When search_text is provided, also: score.
    RETURN keys (verbose): adds abstract, description, cluster_count,
    derived_metric_gene_count, derived_metric_types.
    compartment: when provided, restricts to publications with at least one
    experiment in that wet-lab compartment.
    """
    where_block, params = _list_publications_where(
        organism_names=organism_names, treatment_type=treatment_type,
        background_factors=background_factors, growth_phases=growth_phases,
        search_text=search_text, author=author,
        publication_dois=publication_dois, compartment=compartment,
    )

    verbose_cols = (
        ",\n       p.abstract AS abstract, p.description AS description,"
        "\n       p.cluster_count AS cluster_count,"
        "\n       coalesce(p.derived_metric_gene_count, 0) AS derived_metric_gene_count,"
        "\n       coalesce(p.derived_metric_types, []) AS derived_metric_types"
        if verbose else ""
    )
    if limit is not None:
        limit_clause = "LIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    if search_text:
        cypher = (
            "CALL db.index.fulltext.queryNodes('publicationFullText', $search_text)\n"
            "YIELD node AS p, score\n"
            f"{where_block}"
            "RETURN p.doi AS doi,\n"
            "       p.title AS title,\n"
            "       p.authors AS authors,\n"
            "       p.publication_year AS year,\n"
            "       p.journal AS journal,\n"
            "       p.study_type AS study_type,\n"
            "       p.organisms AS organisms,\n"
            "       p.experiment_count AS experiment_count,\n"
            "       p.treatment_types AS treatment_types,\n"
            "       coalesce(p.background_factors, []) AS background_factors,\n"
            "       p.omics_types AS omics_types,\n"
            "       coalesce(p.clustering_analysis_count, 0) AS clustering_analysis_count,\n"
            "       coalesce(p.cluster_types, []) AS cluster_types,\n"
            "       coalesce(p.growth_phases, []) AS growth_phases,\n"
            "       coalesce(p.derived_metric_count, 0) AS derived_metric_count,\n"
            "       coalesce(p.derived_metric_value_kinds, []) AS derived_metric_value_kinds,\n"
            "       coalesce(p.compartments, []) AS compartments,\n"
            "       coalesce(p.metabolite_count, 0) AS metabolite_count,\n"
            "       coalesce(p.metabolite_assay_count, 0) AS metabolite_assay_count,\n"
            "       coalesce(p.metabolite_compartments, []) AS metabolite_compartments,\n"
            "       coalesce(p.discussed_gene_count, 0) AS discussed_gene_count,\n"
            "       coalesce(p.discussed_pathway_count, 0) AS discussed_pathway_count,\n"
            f"       score{verbose_cols}\n"
            f"ORDER BY score DESC, p.publication_year DESC, p.title\n"
            f"{limit_clause}"
        )
    else:
        cypher = (
            "MATCH (p:Publication)\n"
            f"{where_block}"
            "RETURN p.doi AS doi,\n"
            "       p.title AS title,\n"
            "       p.authors AS authors,\n"
            "       p.publication_year AS year,\n"
            "       p.journal AS journal,\n"
            "       p.study_type AS study_type,\n"
            "       p.organisms AS organisms,\n"
            "       p.experiment_count AS experiment_count,\n"
            "       p.treatment_types AS treatment_types,\n"
            "       coalesce(p.background_factors, []) AS background_factors,\n"
            "       p.omics_types AS omics_types,\n"
            "       coalesce(p.clustering_analysis_count, 0) AS clustering_analysis_count,\n"
            "       coalesce(p.cluster_types, []) AS cluster_types,\n"
            "       coalesce(p.growth_phases, []) AS growth_phases,\n"
            "       coalesce(p.derived_metric_count, 0) AS derived_metric_count,\n"
            "       coalesce(p.derived_metric_value_kinds, []) AS derived_metric_value_kinds,\n"
            "       coalesce(p.compartments, []) AS compartments,\n"
            "       coalesce(p.metabolite_count, 0) AS metabolite_count,\n"
            "       coalesce(p.metabolite_assay_count, 0) AS metabolite_assay_count,\n"
            "       coalesce(p.metabolite_compartments, []) AS metabolite_compartments,\n"
            "       coalesce(p.discussed_gene_count, 0) AS discussed_gene_count,\n"
            f"       coalesce(p.discussed_pathway_count, 0) AS discussed_pathway_count{verbose_cols}\n"
            f"ORDER BY p.publication_year DESC, p.title\n"
            f"{limit_clause}"
        )

    return cypher, params


def build_list_publications_summary(
    *,
    organism_names: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    search_text: str | None = None,
    author: str | None = None,
    publication_dois: list[str] | None = None,
    compartment: str | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for matching publications.

    RETURN keys: total_entries, total_matching, by_organism,
    by_treatment_type, by_background_factors, by_omics_type,
    by_cluster_type, by_value_kind, by_metric_type, by_compartment.
    total_entries is the unfiltered count of all publications.
    total_matching is the count after applying filters.
    The rollup envelope keys use apoc.coll.flatten + apoc.coll.frequencies over
    the precomputed list properties on each Publication node.
    """
    where_block, params = _list_publications_where(
        organism_names=organism_names, treatment_type=treatment_type,
        background_factors=background_factors, growth_phases=growth_phases,
        search_text=search_text, author=author,
        publication_dois=publication_dois, compartment=compartment,
    )

    collect_cols = (
        "     apoc.coll.flatten(\n"
        "       collect(coalesce(p.organisms, []))) AS orgs,\n"
        "     apoc.coll.flatten(\n"
        "       collect(coalesce(p.treatment_types, []))) AS tts,\n"
        "     apoc.coll.flatten(\n"
        "       collect(coalesce(p.background_factors, []))) AS bfs,\n"
        "     apoc.coll.flatten(\n"
        "       collect(coalesce(p.omics_types, []))) AS omics,\n"
        "     apoc.coll.flatten(\n"
        "       collect(coalesce(p.derived_metric_value_kinds, []))) AS vks,\n"
        "     apoc.coll.flatten(\n"
        "       collect(coalesce(p.derived_metric_types, []))) AS mtypes,\n"
        "     apoc.coll.flatten(\n"
        "       collect(coalesce(p.compartments, []))) AS comps,\n"
        "     apoc.coll.flatten(\n"
        "       collect(coalesce(p.cluster_types, []))) AS ctypes,\n"
        # Binary discusses-coverage split: a publication has a narrative
        # literature index when either precomputed discussed count is > 0.
        "     collect(CASE WHEN coalesce(p.discussed_gene_count, 0)\n"
        "                       + coalesce(p.discussed_pathway_count, 0) > 0\n"
        "                  THEN 'has_discusses' ELSE 'no_discusses' END) AS disc_cov"
    )
    return_cols = (
        "       apoc.coll.frequencies(orgs) AS by_organism,\n"
        "       apoc.coll.frequencies(tts) AS by_treatment_type,\n"
        "       apoc.coll.frequencies(bfs) AS by_background_factors,\n"
        "       apoc.coll.frequencies(omics) AS by_omics_type,\n"
        "       apoc.coll.frequencies(vks) AS by_value_kind,\n"
        "       apoc.coll.frequencies(mtypes) AS by_metric_type,\n"
        "       apoc.coll.frequencies(comps) AS by_compartment,\n"
        "       apoc.coll.frequencies(ctypes) AS by_cluster_type,\n"
        "       {has_discusses: size([x IN disc_cov WHERE x = 'has_discusses']),\n"
        "        no_discusses: size([x IN disc_cov WHERE x = 'no_discusses'])}\n"
        "         AS by_discusses_coverage"
    )

    if search_text:
        cypher = (
            "CALL db.index.fulltext.queryNodes('publicationFullText', $search_text)\n"
            "YIELD node AS p, score\n"
            f"{where_block}"
            "WITH count(p) AS total_matching,\n"
            f"{collect_cols}\n"
            "MATCH (p2:Publication)\n"
            "RETURN count(p2) AS total_entries, total_matching,\n"
            f"{return_cols}"
        )
    else:
        # OPTIONAL MATCH preserves the total_entries row when the filtered
        # MATCH returns zero rows — without it, an empty filter intersection
        # collapses to 0 result rows and callers IndexError on summary[0].
        cypher = (
            "MATCH (p:Publication)\n"
            "WITH count(p) AS total_entries\n"
            "OPTIONAL MATCH (p:Publication)\n"
            f"{where_block}"
            "WITH total_entries,\n"
            "     count(p) AS total_matching,\n"
            f"{collect_cols}\n"
            "RETURN total_entries, total_matching,\n"
            f"{return_cols}"
        )

    return cypher, params


# --- Publication "discusses" literature-index surface -----------------------

_DISCUSSES_ENTITY_KINDS = ("gene", "kegg_pathway")
_DISCUSSES_PROMINENCE = ("central", "peripheral")


def _validate_discusses_filters(
    entity_kind: str | None, prominence: str | None,
) -> None:
    """Validate the closed-Literal filters shared by the discusses builders."""
    if entity_kind is not None and entity_kind not in _DISCUSSES_ENTITY_KINDS:
        raise ValueError(
            f"Invalid entity_kind '{entity_kind}'. "
            f"Valid: {list(_DISCUSSES_ENTITY_KINDS)}"
        )
    if prominence is not None and prominence not in _DISCUSSES_PROMINENCE:
        raise ValueError(
            f"Invalid prominence '{prominence}'. "
            f"Valid: {list(_DISCUSSES_PROMINENCE)}"
        )


def build_discussed_by_publication(
    *,
    publication_dois: list[str],
    entity_kind: str | None = None,
    prominence: str | None = None,
    verbose: bool = False,
    limit: int | None = 50,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for discussed_by_publication (forward lookup).

    UNION ALL over Publication_discusses_gene + Publication_discusses_kegg_pathway
    with distinct edge variables (rg / rk) — reusing one variable across both
    rel types raises a CyVer conflicting-labels error.

    RETURN keys (compact): doi, entity_kind, entity_id, entity_name, organism_name,
    prominence. Verbose adds: evidence.

    `entity_kind` drops the unwanted UNION branch (conditional assembly).
    `prominence` filters edges inline in each arm. DOI match is case-insensitive
    (`toLower(p.doi) IN $publication_dois` — caller lowercases the param).
    Global ORDER BY doi, entity_kind, prominence (central first), entity_id;
    SKIP $offset; LIMIT $limit.
    """
    _validate_discusses_filters(entity_kind, prominence)

    # `prominence` is bound unconditionally (even when None): the Cypher always
    # references `$prominence` via `($prominence IS NULL OR ...)`, and Neo4j
    # raises ParameterMissing if a referenced param is absent from the dict.
    params: dict = {"publication_dois": publication_dois, "prominence": prominence}

    gene_evidence = ",\n       rg.evidence AS evidence" if verbose else ""
    pathway_evidence = ",\n       rk.evidence AS evidence" if verbose else ""

    gene_arm = (
        "MATCH (p:Publication)-[rg:Publication_discusses_gene]->(g:Gene)\n"
        "WHERE toLower(p.doi) IN $publication_dois\n"
        "  AND ($prominence IS NULL OR rg.prominence = $prominence)\n"
        "RETURN p.doi AS doi, 'gene' AS entity_kind, g.locus_tag AS entity_id,\n"
        "       coalesce(g.gene_name, g.product) AS entity_name,\n"
        "       g.organism_name AS organism_name,\n"
        f"       rg.prominence AS prominence{gene_evidence}"
    )
    pathway_arm = (
        "MATCH (p:Publication)-[rk:Publication_discusses_kegg_pathway]->(k:KeggTerm)\n"
        "WHERE toLower(p.doi) IN $publication_dois\n"
        "  AND ($prominence IS NULL OR rk.prominence = $prominence)\n"
        "RETURN p.doi AS doi, 'kegg_pathway' AS entity_kind, k.id AS entity_id,\n"
        "       k.name AS entity_name, NULL AS organism_name,\n"
        f"       rk.prominence AS prominence{pathway_evidence}"
    )

    if entity_kind == "gene":
        body = gene_arm
    elif entity_kind == "kegg_pathway":
        body = pathway_arm
    else:
        body = gene_arm + "\nUNION ALL\n" + pathway_arm

    # Wrap so the ORDER BY / SKIP / LIMIT apply globally across the union.
    # central-first via a CASE ordinal on prominence.
    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    cypher = (
        "CALL {\n"
        f"{body}\n"
        "}\n"
        "RETURN *\n"
        "ORDER BY doi, entity_kind,\n"
        "         CASE prominence WHEN 'central' THEN 0 ELSE 1 END,\n"
        f"         entity_id{skip_clause}{limit_clause}"
    )
    return cypher, params


def build_discussed_by_publication_summary(
    *,
    publication_dois: list[str],
    entity_kind: str | None = None,
    prominence: str | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for discussed_by_publication.

    RETURN keys: total_entries, total_matching, by_entity_kind, by_prominence,
    top_kegg_pathways, top_publications, resolved_dois, matched_dois.

    total_entries is UNFILTERED — sums the precomputed
    Publication.discussed_gene_count + discussed_pathway_count over the matched
    DOIs (NOT a re-count of the filtered detail query). Every other rollup
    reflects the FILTERED (entity_kind / prominence) set.

    `resolved_dois` (input DOIs that resolve to a Publication) and `matched_dois`
    (input DOIs with >=1 edge after filters), both lowercased, let the api layer
    diff them into not_found / not_matched. Filtered rows are built via pattern
    comprehensions (which always yield a list, possibly empty) rather than a
    correlated `CALL {}` subquery, so the summary returns exactly one row even
    when zero input DOIs have any edge (all-edgeless / all-garbage input).
    """
    _validate_discusses_filters(entity_kind, prominence)

    # `prominence` bound unconditionally — the pattern-comprehension predicates
    # always reference `$prominence` (see C1 note on the detail builder).
    params: dict = {"publication_dois": publication_dois, "prominence": prominence}

    gene_rows = (
        "[ (p:Publication)-[rg:Publication_discusses_gene]->(g:Gene)\n"
        "  WHERE toLower(p.doi) IN $publication_dois\n"
        "    AND ($prominence IS NULL OR rg.prominence = $prominence)\n"
        "  | {doi: p.doi, entity_kind: 'gene', entity_id: g.locus_tag,\n"
        "     entity_name: coalesce(g.gene_name, g.product),\n"
        "     prominence: rg.prominence} ]"
    )
    pathway_rows = (
        "[ (p:Publication)-[rk:Publication_discusses_kegg_pathway]->(k:KeggTerm)\n"
        "  WHERE toLower(p.doi) IN $publication_dois\n"
        "    AND ($prominence IS NULL OR rk.prominence = $prominence)\n"
        "  | {doi: p.doi, entity_kind: 'kegg_pathway', entity_id: k.id,\n"
        "     entity_name: k.name, prominence: rk.prominence} ]"
    )
    if entity_kind == "gene":
        rows_expr = gene_rows
    elif entity_kind == "kegg_pathway":
        rows_expr = pathway_rows
    else:
        rows_expr = f"{gene_rows}\n     + {pathway_rows}"

    cypher = (
        # resolved DOIs + total_entries (unfiltered, precomputed counts) + a
        # doi->title map for top_publications. Aggregations yield one row even
        # when no Publication matches (resolved_dois -> [], total_entries -> 0).
        "MATCH (p0:Publication)\n"
        "WHERE toLower(p0.doi) IN $publication_dois\n"
        "WITH collect(DISTINCT toLower(p0.doi)) AS resolved_dois,\n"
        "     apoc.map.fromPairs(collect([p0.doi, p0.title])) AS title_by_doi,\n"
        "     sum(coalesce(p0.discussed_gene_count, 0)\n"
        "         + coalesce(p0.discussed_pathway_count, 0)) AS total_entries\n"
        f"WITH resolved_dois, title_by_doi, total_entries,\n     {rows_expr} AS rows\n"
        "RETURN total_entries,\n"
        "       resolved_dois,\n"
        "       apoc.coll.toSet([r IN rows | toLower(r.doi)]) AS matched_dois,\n"
        "       size(rows) AS total_matching,\n"
        "       apoc.coll.frequencies([r IN rows | r.entity_kind]) AS by_entity_kind,\n"
        "       apoc.coll.frequencies([r IN rows | r.prominence]) AS by_prominence,\n"
        "       apoc.coll.sortMaps(\n"
        "         [f IN apoc.coll.frequencies(\n"
        "            [r IN rows WHERE r.entity_kind = 'kegg_pathway'\n"
        "             | r.entity_id + ' | ' + coalesce(r.entity_name, '')])\n"
        "          | {id: split(f.item, ' | ')[0],\n"
        "             name: split(f.item, ' | ')[1], n: f.count}],\n"
        "         'n')[0..10] AS top_kegg_pathways,\n"
        "       apoc.coll.sortMaps(\n"
        "         [f IN apoc.coll.frequencies([r IN rows | r.doi])\n"
        "          | {doi: f.item, title: title_by_doi[f.item], n: f.count}],\n"
        "         'n')[0..10] AS top_publications"
    )
    return cypher, params


def build_gene_overview_top_discussing_publications(
    *, locus_tags: list[str],
) -> tuple[str, dict]:
    """Build the gene_overview envelope rollup `top_discussing_publications`.

    Ranks publications by how many of the QUERIED genes they discuss (distinct
    gene count) — the batch set-coverage signal the per-gene rows cannot yield.

    RETURN keys: doi, title, n_genes.
    """
    cypher = (
        "MATCH (g:Gene)<-[:Publication_discusses_gene]-(p:Publication)\n"
        "WHERE g.locus_tag IN $locus_tags\n"
        "WITH p, count(DISTINCT g) AS n_genes\n"
        "RETURN p.doi AS doi, p.title AS title, n_genes\n"
        "ORDER BY n_genes DESC, p.doi\n"
        "LIMIT 10"
    )
    return cypher, {"locus_tags": locus_tags}


_LIST_METABOLITES_EDGE_ROUTE = {
    "metabolism": "metabolism",
    "transport": "transport",
    "metabolomics": "measured",
}
"""Metabolite-level ``evidence_sources`` value -> ``Organism_has_metabolite``
edge ``evidence_sources`` value (backlog 2c.5). ``go_transport`` has no
edge route; it reads ``m.go_transport_organism_names`` instead."""


def _list_metabolites_route_params(
    evidence_sources: list[str],
) -> dict:
    """``edge_sources`` / ``want_go`` params for route-scoped organism logic.

    ``edge_sources`` keeps request order (may be ``[]``, e.g. only
    ``go_transport`` requested); ``want_go`` is True iff ``go_transport``
    is listed.
    """
    edge_sources: list[str] = []
    for s in evidence_sources:
        mapped = _LIST_METABOLITES_EDGE_ROUTE.get(s)
        if mapped is not None and mapped not in edge_sources:
            edge_sources.append(mapped)
    return {
        "edge_sources": edge_sources,
        "want_go": "go_transport" in evidence_sources,
    }


def _list_metabolites_where(
    *,
    search_text: str | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    kegg_compound_ids: list[str] | None = None,
    chebi_ids: list[str] | None = None,
    hmdb_ids: list[str] | None = None,
    mnxm_ids: list[str] | None = None,
    elements: list[str] | None = None,
    mass_min: float | None = None,
    mass_max: float | None = None,
    organism_names_lc: list[str] | None = None,
    pathway_ids: list[str] | None = None,
    evidence_sources: list[str] | None = None,
    structure_kind: list[str] | None = None,
    kegg_functional_categories: list[str] | None = None,
    kegg_brite_classes: list[str] | None = None,
) -> tuple[str, dict]:
    """Build WHERE clause and params for metabolite queries.

    Shared between build_list_metabolites and build_list_metabolites_summary.
    `search_text` is not added to WHERE — it controls which Cypher variant
    is used (fulltext entry point vs MATCH). The Cypher param name `$search`
    stays unchanged (it's the second arg to
    `db.index.fulltext.queryNodes('metaboliteFullText', $search)`); only
    the Python kwarg renamed.

    The xref filters (`kegg_compound_ids` / `chebi_ids` / `hmdb_ids` /
    `mnxm_ids`) take CURIE lists already normalised by the api layer
    (`kegg.compound:C00085`, `chebi:14654`, `hmdb:HMDB0000122`,
    `mnx:MNXM732398`) and match any entry of `m.all_identifiers`
    (primary, secondary and merged-member ids).
    """
    conditions: list[str] = []
    params: dict = {}

    if search_text:
        params["search"] = search_text

    if metabolite_ids:
        conditions.append("m.id IN $metabolite_ids")
        params["metabolite_ids"] = metabolite_ids

    if exclude_metabolite_ids:
        conditions.append("(NOT (m.id IN $exclude_metabolite_ids))")
        params["exclude_metabolite_ids"] = exclude_metabolite_ids

    for xref_param, xref_curies in (
        ("kegg_compound_ids", kegg_compound_ids),
        ("chebi_ids", chebi_ids),
        ("hmdb_ids", hmdb_ids),
        ("mnxm_ids", mnxm_ids),
    ):
        if xref_curies:
            conditions.append(
                f"ANY(x IN ${xref_param} "
                "WHERE x IN coalesce(m.all_identifiers, []))"
            )
            params[xref_param] = xref_curies

    if elements:
        conditions.append(
            "ALL(e IN $elements WHERE e IN coalesce(m.elements, []))"
        )
        params["elements"] = elements

    if mass_min is not None:
        conditions.append("m.mass >= $mass_min")
        params["mass_min"] = mass_min

    if mass_max is not None:
        conditions.append("m.mass <= $mass_max")
        params["mass_max"] = mass_max

    if organism_names_lc and evidence_sources:
        # Both filters: a listed organism must reach the metabolite by one
        # of the listed routes (backlog 2c.5). Replaces the metabolite-level
        # organism + evidence conditions, which combined independently
        # ("organism reaches it somehow" AND "some organism reaches it by
        # route X") and over-matched.
        conditions.append(
            "(EXISTS { MATCH (o:OrganismTaxon)-[r:Organism_has_metabolite]->(m)\n"
            "          WHERE toLower(o.preferred_name) IN $organism_names_lc\n"
            "            AND ANY(s IN coalesce(r.evidence_sources, [])"
            " WHERE s IN $edge_sources) }\n"
            "  OR ($want_go AND ANY(o IN coalesce(m.go_transport_organism_names, [])"
            " WHERE toLower(o) IN $organism_names_lc)))"
        )
        params["organism_names_lc"] = organism_names_lc
        params["evidence_sources"] = evidence_sources  # echoed; unused here
        params.update(_list_metabolites_route_params(evidence_sources))
    elif organism_names_lc:
        conditions.append(
            "ANY(o IN coalesce(m.organism_names, [])"
            " + coalesce(m.go_transport_organism_names, []) "
            "WHERE toLower(o) IN $organism_names_lc)"
        )
        params["organism_names_lc"] = organism_names_lc

    if pathway_ids:
        conditions.append(
            "ANY(p IN coalesce(m.pathway_ids, []) WHERE p IN $pathway_ids)"
        )
        params["pathway_ids"] = pathway_ids

    if evidence_sources and not organism_names_lc:
        # Alone: catalogue sense (metabolite-level; `transport` = some TCDB
        # system lists it). With organism_names see the edge-scoped branch.
        conditions.append(
            "ANY(s IN $evidence_sources "
            "WHERE s IN coalesce(m.evidence_sources, []))"
        )
        params["evidence_sources"] = evidence_sources

    if structure_kind:
        conditions.append("m.structure_kind IN $structure_kind")
        params["structure_kind"] = structure_kind

    if kegg_functional_categories:
        conditions.append(
            "ANY(c IN coalesce(m.kegg_functional_categories, []) "
            "WHERE c IN $kegg_functional_categories)"
        )
        params["kegg_functional_categories"] = kegg_functional_categories

    if kegg_brite_classes:
        conditions.append(
            "ANY(x IN coalesce(m.kegg_brite_classes, []) "
            "WHERE x IN $kegg_brite_classes)"
        )
        params["kegg_brite_classes"] = kegg_brite_classes

    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""
    return where_block, params


def build_resolve_metabolite_curies(curies: list[str]) -> tuple[str, dict]:
    """Resolve normalised metabolite CURIEs to canonical ``Metabolite.id``.

    One ``UNWIND $curies`` round-trip (spec
    ``docs/tool-specs/metabolite-identity-surface.md`` §A). The api layer
    normalises each raw input to a CURIE first (``kegg.compound:C00244``,
    ``chebi:14654``, ``hmdb:HMDB0000122``, ``mnx:MNXM732398``,
    ``inchikey:...``, ``chebi.role:33229``). Lookup order per CURIE:

    1. index path — ``(m:Metabolite {id: c})``;
    2. on a miss only, ``c IN m.all_identifiers`` (secondary / merged ids;
       every entry lives on exactly one node);
    3. on no canonical hit, diagnostics: ``recurated_from_ids`` (a dropped
       node whose paper rows now live on another, *different* compound —
       never an identity), ``removed_stereo_xrefs`` (an id that names a more
       specific stereo form than the node it was removed from; that form has
       no node) and ``ChemicalRole`` (own id or its ``chebi:`` identifiers).

    Returns one row per input (``OPTIONAL MATCH``; misses yield empty lists),
    columns ``curie``, ``canonical`` (list of ids), ``recurated_to``,
    ``stereo_removed_from`` and ``roles`` (lists of ``{id, name}``). One row per *distinct* CURIE
    (duplicates collapse in the aggregation); row order is not guaranteed —
    key by ``curie``.

    Args:
        curies: Normalised CURIEs to resolve.

    Returns:
        ``(cypher, {"curies": curies})``.
    """
    cypher = (
        "UNWIND $curies AS c\n"
        "OPTIONAL MATCH (m:Metabolite {id: c})\n"
        "WITH c, collect(DISTINCT m.id) AS direct\n"
        "CALL {\n"
        "  WITH c, direct\n"
        "  OPTIONAL MATCH (m:Metabolite)\n"
        "  WHERE size(direct) = 0 AND c IN m.all_identifiers\n"
        "  RETURN collect(m.id) AS via_alias\n"
        "}\n"
        "WITH c, direct + via_alias AS canonical\n"
        "OPTIONAL MATCH (t:Metabolite)\n"
        "WHERE size(canonical) = 0 AND c IN coalesce(t.recurated_from_ids, [])\n"
        "WITH c, canonical,\n"
        "     [x IN collect({id: t.id, name: t.name}) WHERE x.id IS NOT NULL]"
        " AS recurated_to\n"
        "OPTIONAL MATCH (sg:Metabolite)\n"
        "WHERE size(canonical) = 0\n"
        "  AND c IN coalesce(sg.removed_stereo_xrefs, [])\n"
        "WITH c, canonical, recurated_to,\n"
        "     [x IN collect({id: sg.id, name: sg.name}) WHERE x.id IS NOT NULL]"
        " AS stereo_removed_from\n"
        "OPTIONAL MATCH (r:ChemicalRole)\n"
        "WHERE size(canonical) = 0 AND (r.id = c OR c IN r.all_identifiers)\n"
        "RETURN c AS curie, canonical, recurated_to, stereo_removed_from,\n"
        "       [x IN collect({id: r.id, name: r.name}) WHERE x.id IS NOT NULL]"
        " AS roles"
    )
    return cypher, {"curies": curies}


_METABOLITE_STEREO_RELATIVES_COLUMN = (
    "COLLECT {\n"
    "  MATCH (m)-[r:Metabolite_is_stereo_form_of|Metabolite_is_enantiomer_of]-"
    "(o:Metabolite)\n"
    "  WITH o, CASE WHEN type(r) = 'Metabolite_is_enantiomer_of' THEN 'enantiomer'\n"
    "               WHEN startNode(r) = m THEN 'unspecified_form'\n"
    "               ELSE 'specific_form' END AS relation\n"
    "  ORDER BY relation, o.id\n"
    "  RETURN {metabolite_id: o.id, name: o.name, relation: relation,\n"
    "          catalyst_gene_count: coalesce(o.catalyst_gene_count, 0),\n"
    "          transporter_gene_count: coalesce(o.transporter_gene_count, 0)}\n"
    "} AS stereo_relatives"
)
"""Per-row 1-hop stereo relatives (stereo form + enantiomer edges, KG-wide).

Shared by both branches of ``build_list_metabolites``. ``relation`` is what the
relative is to ``m``: ``unspecified_form`` / ``specific_form`` (direction of
``Metabolite_is_stereo_form_of``, specific -> unspecified) or ``enantiomer``.
Counts never combine across stereo forms. Bounded (<= 3 relatives per node).
"""


def build_list_metabolites(
    *,
    search_text: str | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    kegg_compound_ids: list[str] | None = None,
    chebi_ids: list[str] | None = None,
    hmdb_ids: list[str] | None = None,
    mnxm_ids: list[str] | None = None,
    elements: list[str] | None = None,
    mass_min: float | None = None,
    mass_max: float | None = None,
    organism_names_lc: list[str] | None = None,
    pathway_ids: list[str] | None = None,
    evidence_sources: list[str] | None = None,
    structure_kind: list[str] | None = None,
    kegg_functional_categories: list[str] | None = None,
    kegg_brite_classes: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build Cypher for listing metabolites.

    RETURN keys (compact): metabolite_id, name, formula, elements, mass,
    catalyst_gene_count, organism_count, transporter_count,
    transporter_gene_count (deepest-attachment transporter genes;
    catalyst_gene_count=0 + transporter_gene_count>0 = transport-only),
    evidence_sources, chebi_id, pathway_ids, pathway_count,
    measured_assay_count, measured_paper_count, measured_organisms,
    measured_compartments, structure_kind, kegg_functional_categories,
    kegg_brite_classes (the two KEGG lists are null when KEGG doesn't list
    the metabolite — sparse; the api layer drops them),
    stereo_relatives (list of {metabolite_id, name, relation,
    catalyst_gene_count, transporter_gene_count} over 1-hop
    Metabolite_is_stereo_form_of / Metabolite_is_enantiomer_of edges,
    ordered by relation then id; empty list when none — the api layer
    strips it).
    When search_text is provided, also: score.
    RETURN keys (verbose): adds inchikey, smiles, mnxm_id, hmdb_id,
    pathway_names.
    Traversal: one bounded 1-hop COLLECT (stereo relatives, via
    `_METABOLITE_STEREO_RELATIVES_COLUMN`, computed in a WITH before the
    final RETURN); everything else is direct property reads on m, in both
    compact and verbose mode.
    """
    where_block, params = _list_metabolites_where(
        search_text=search_text,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        kegg_compound_ids=kegg_compound_ids,
        chebi_ids=chebi_ids,
        hmdb_ids=hmdb_ids,
        mnxm_ids=mnxm_ids,
        elements=elements,
        mass_min=mass_min,
        mass_max=mass_max,
        organism_names_lc=organism_names_lc,
        pathway_ids=pathway_ids,
        evidence_sources=evidence_sources,
        structure_kind=structure_kind,
        kegg_functional_categories=kegg_functional_categories,
        kegg_brite_classes=kegg_brite_classes,
    )

    verbose_cols = (
        ",\n       m.inchikey AS inchikey,"
        "\n       m.smiles AS smiles,"
        "\n       m.mnxm_id AS mnxm_id,"
        "\n       m.hmdb_id AS hmdb_id,"
        "\n       coalesce(m.pathway_names, []) AS pathway_names"
        if verbose else ""
    )

    pagination_parts: list[str] = []
    if offset:
        pagination_parts.append("SKIP $offset")
        params["offset"] = offset
    if limit is not None:
        pagination_parts.append("LIMIT $limit")
        params["limit"] = limit
    limit_clause = " ".join(pagination_parts)

    if search_text:
        cypher = (
            "CALL db.index.fulltext.queryNodes('metaboliteFullText', $search)\n"
            "YIELD node AS m, score\n"
            f"{where_block}"
            f"WITH m, score,\n     {_METABOLITE_STEREO_RELATIVES_COLUMN}\n"
            "RETURN m.id AS metabolite_id,\n"
            "       m.name AS name,\n"
            "       m.formula AS formula,\n"
            "       coalesce(m.elements, []) AS elements,\n"
            "       m.mass AS mass,\n"
            "       coalesce(m.catalyst_gene_count, 0) AS catalyst_gene_count,\n"
            "       coalesce(m.organism_count, 0) AS organism_count,\n"
            "       m.go_transport_organism_names AS go_transport_organism_names,\n"
            "       m.go_transport_organism_count AS go_transport_organism_count,\n"
            "       coalesce(m.transporter_count, 0) AS transporter_count,\n"
            "       coalesce(m.transporter_gene_count, 0) AS transporter_gene_count,\n"
            "       coalesce(m.evidence_sources, []) AS evidence_sources,\n"
            "       m.chebi_id AS chebi_id,\n"
            "       coalesce(m.pathway_ids, []) AS pathway_ids,\n"
            "       coalesce(m.pathway_count, 0) AS pathway_count,\n"
            "       coalesce(m.measured_assay_count, 0) AS measured_assay_count,\n"
            "       coalesce(m.measured_paper_count, 0) AS measured_paper_count,\n"
            "       coalesce(m.measured_organisms, []) AS measured_organisms,\n"
            "       coalesce(m.measured_compartments, []) AS measured_compartments,\n"
            "       m.structure_kind AS structure_kind,\n"
            "       m.kegg_functional_categories AS kegg_functional_categories,\n"
            "       m.kegg_brite_classes AS kegg_brite_classes,\n"
            "       score,\n"
            f"       stereo_relatives{verbose_cols}\n"
            "ORDER BY score DESC, m.organism_count DESC, m.id\n"
            f"{limit_clause}"
        )
    else:
        cypher = (
            "MATCH (m:Metabolite)\n"
            f"{where_block}"
            f"WITH m,\n     {_METABOLITE_STEREO_RELATIVES_COLUMN}\n"
            "RETURN m.id AS metabolite_id,\n"
            "       m.name AS name,\n"
            "       m.formula AS formula,\n"
            "       coalesce(m.elements, []) AS elements,\n"
            "       m.mass AS mass,\n"
            "       coalesce(m.catalyst_gene_count, 0) AS catalyst_gene_count,\n"
            "       coalesce(m.organism_count, 0) AS organism_count,\n"
            "       m.go_transport_organism_names AS go_transport_organism_names,\n"
            "       m.go_transport_organism_count AS go_transport_organism_count,\n"
            "       coalesce(m.transporter_count, 0) AS transporter_count,\n"
            "       coalesce(m.transporter_gene_count, 0) AS transporter_gene_count,\n"
            "       coalesce(m.evidence_sources, []) AS evidence_sources,\n"
            "       m.chebi_id AS chebi_id,\n"
            "       coalesce(m.pathway_ids, []) AS pathway_ids,\n"
            "       coalesce(m.pathway_count, 0) AS pathway_count,\n"
            "       coalesce(m.measured_assay_count, 0) AS measured_assay_count,\n"
            "       coalesce(m.measured_paper_count, 0) AS measured_paper_count,\n"
            "       coalesce(m.measured_organisms, []) AS measured_organisms,\n"
            "       coalesce(m.measured_compartments, []) AS measured_compartments,\n"
            "       m.structure_kind AS structure_kind,\n"
            "       m.kegg_functional_categories AS kegg_functional_categories,\n"
            "       m.kegg_brite_classes AS kegg_brite_classes,\n"
            f"       stereo_relatives{verbose_cols}\n"
            "ORDER BY m.organism_count DESC, m.catalyst_gene_count DESC, m.id\n"
            f"{limit_clause}"
        )

    return cypher, params


def build_metabolite_stereo_relatives(
    *,
    metabolite_ids: list[str],
    exclude_ids: list[str] | None = None,
) -> tuple[str, dict]:
    """Build Cypher for the 1-hop stereo relatives of metabolites.

    Traverses ``Metabolite_is_stereo_form_of`` only, in both directions
    (enantiomer edges are deliberately out of scope — different compounds).
    Spec: ``docs/tool-specs/metabolite-stereo-hint.md`` (shared pieces).

    ``relation`` is what the relative is to the input metabolite:
    ``unspecified_form`` when the input is the edge's start node (the input is
    the stereo-specified form), else ``specific_form``.

    RETURN keys: metabolite_id, metabolite_name, relative_id, relative_name,
    relation.
    One row per (input, relative); inputs with no edge yield no rows.

    Args:
        metabolite_ids: Canonical ``Metabolite.id`` values.
        exclude_ids: Relative ids never to return (e.g. ids the caller already
            passed or excluded). ``None`` -> ``[]`` (a null list would
            null-filter every row).
    """
    cypher = (
        "UNWIND $metabolite_ids AS mid\n"
        "MATCH (m:Metabolite {id: mid})-[r:Metabolite_is_stereo_form_of]-"
        "(o:Metabolite)\n"
        "WHERE NOT o.id IN $exclude_ids\n"
        "RETURN m.id AS metabolite_id, m.name AS metabolite_name,\n"
        "       o.id AS relative_id,"
        " o.name AS relative_name,\n"
        "       CASE WHEN startNode(r) = m THEN 'unspecified_form'"
        " ELSE 'specific_form' END AS relation\n"
        "ORDER BY metabolite_id, relation, relative_id"
    )
    return cypher, {
        "metabolite_ids": metabolite_ids,
        "exclude_ids": list(exclude_ids) if exclude_ids else [],
    }


def build_list_metabolites_summary(
    *,
    search_text: str | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    kegg_compound_ids: list[str] | None = None,
    chebi_ids: list[str] | None = None,
    hmdb_ids: list[str] | None = None,
    mnxm_ids: list[str] | None = None,
    elements: list[str] | None = None,
    mass_min: float | None = None,
    mass_max: float | None = None,
    organism_names_lc: list[str] | None = None,
    pathway_ids: list[str] | None = None,
    evidence_sources: list[str] | None = None,
    structure_kind: list[str] | None = None,
    kegg_functional_categories: list[str] | None = None,
    kegg_brite_classes: list[str] | None = None,
) -> tuple[str, dict]:
    """Build summary aggregation Cypher for list_metabolites.

    RETURN keys: total_entries, total_matching, top_organisms,
    top_metabolite_pathways, by_evidence_source, with_chebi, with_hmdb,
    with_mnxm, mass_min, mass_median, mass_max, by_measurement_coverage,
    by_structure_kind, by_kegg_functional_category ([{item, count}]
    frequency rows), kegg_functional_unclassified (int: matched metabolites
    with no br08001 category), by_kegg_brite_class ([{item, count}]),
    kegg_brite_unclassified (int).
    When search_text is provided, also: score_max, score_median.

    Critical: never `collect(m) AS matched`. Instead flatten denormalized
    list properties (KG-A5..A8) via apoc.coll.flatten over cheap collects.
    """
    where_block, params = _list_metabolites_where(
        search_text=search_text,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        kegg_compound_ids=kegg_compound_ids,
        chebi_ids=chebi_ids,
        hmdb_ids=hmdb_ids,
        mnxm_ids=mnxm_ids,
        elements=elements,
        mass_min=mass_min,
        mass_max=mass_max,
        organism_names_lc=organism_names_lc,
        pathway_ids=pathway_ids,
        evidence_sources=evidence_sources,
        structure_kind=structure_kind,
        kegg_functional_categories=kegg_functional_categories,
        kegg_brite_classes=kegg_brite_classes,
    )

    # top_organisms: with evidence_sources set, count an organism only by
    # the listed routes (backlog 2c.5) — per-metabolite CALL collecting the
    # names on matching Organism_has_metabolite edges, plus GO-route names
    # when go_transport is listed. Without evidence_sources: any route.
    if evidence_sources:
        params.update(_list_metabolites_route_params(evidence_sources))
        route_orgs_call = (
            "CALL {\n"
            "  WITH m\n"
            "  OPTIONAL MATCH (o:OrganismTaxon)-[r:Organism_has_metabolite]->(m)\n"
            "  WHERE ANY(s IN coalesce(r.evidence_sources, [])"
            " WHERE s IN $edge_sources)\n"
            "  RETURN collect(DISTINCT o.preferred_name) AS route_orgs\n"
            "}\n"
        )
        orgs_expr = (
            "route_orgs + CASE WHEN $want_go"
            " THEN coalesce(m.go_transport_organism_names, []) ELSE [] END"
        )
    else:
        route_orgs_call = ""
        orgs_expr = (
            "coalesce(m.organism_names, [])"
            " + coalesce(m.go_transport_organism_names, [])"
        )
    all_orgs_line = (
        "     apoc.coll.flatten(\n"
        f"       collect(apoc.coll.toSet({orgs_expr}))) AS all_orgs,\n"
    )

    top_organisms_block = (
        "CALL {\n"
        "  WITH all_orgs\n"
        "  UNWIND apoc.coll.frequencies(all_orgs) AS f\n"
        "  WITH f.item AS organism_name, f.count AS count\n"
        "  ORDER BY count DESC LIMIT 10\n"
        "  RETURN collect({organism_name: organism_name, count: count}) "
        "AS top_organisms\n"
        "}\n"
    )
    top_pathways_block = (
        "CALL {\n"
        "  WITH all_pwys\n"
        "  UNWIND apoc.coll.frequencies(all_pwys) AS f\n"
        "  WITH f.item AS metabolite_pathway_id, f.count AS count\n"
        "  ORDER BY count DESC LIMIT 10\n"
        "  OPTIONAL MATCH (p:KeggTerm {id: metabolite_pathway_id})\n"
        "  RETURN collect({\n"
        "    metabolite_pathway_id: metabolite_pathway_id,\n"
        "    metabolite_pathway_name: p.name,\n"
        "    count: count\n"
        "  }) AS top_metabolite_pathways\n"
        "}\n"
    )

    if search_text:
        # Search variant: fulltext entry point + score collection. Pull
        # total_entries from a small unfiltered Metabolite count after
        # the filtered aggregation.
        cypher = (
            "CALL db.index.fulltext.queryNodes('metaboliteFullText', $search)\n"
            "YIELD node AS m, score\n"
            f"{where_block}"
            f"{route_orgs_call}"
            "WITH count(m) AS total_matching,\n"
            "     apoc.coll.flatten(\n"
            "       collect(coalesce(m.evidence_sources, []))) AS es,\n"
            f"{all_orgs_line}"
            "     apoc.coll.flatten(\n"
            "       collect(coalesce(m.pathway_ids, []))) AS all_pwys,\n"
            "     count(m.chebi_id) AS with_chebi,\n"
            "     count(m.hmdb_id) AS with_hmdb,\n"
            "     count(m.mnxm_id) AS with_mnxm,\n"
            "     collect(m.mass) AS masses,\n"
            "     collect(score) AS scores,\n"
            "     collect(CASE WHEN m IS NOT NULL THEN "
            "coalesce(m.measured_paper_count, 0) END) AS paper_counts,\n"
            "     apoc.coll.flatten(\n"
            "       collect(coalesce(m.measured_compartments, []))) AS m_comps,\n"
            "     collect(m.structure_kind) AS sks,\n"
            "     apoc.coll.flatten(\n"
            "       collect(coalesce(m.kegg_functional_categories, []))) AS kfcs,\n"
            "     sum(CASE WHEN m IS NOT NULL\n"
            "              AND size(coalesce(m.kegg_functional_categories, [])) = 0 "
            "THEN 1 ELSE 0 END) AS kegg_functional_unclassified,\n"
            "     apoc.coll.flatten(\n"
            "       collect(coalesce(m.kegg_brite_classes, []))) AS kbcs,\n"
            "     sum(CASE WHEN m IS NOT NULL\n"
            "              AND size(coalesce(m.kegg_brite_classes, [])) = 0 "
            "THEN 1 ELSE 0 END) AS kegg_brite_unclassified\n"
            "MATCH (m2:Metabolite)\n"
            "WITH count(m2) AS total_entries, total_matching, es, all_orgs, "
            "all_pwys, with_chebi, with_hmdb, with_mnxm, masses, scores, "
            "paper_counts, m_comps, sks, kfcs, kegg_functional_unclassified, "
            "kbcs, kegg_brite_unclassified\n"
            f"{top_organisms_block}"
            f"{top_pathways_block}"
            "RETURN total_entries, total_matching,\n"
            "       apoc.coll.frequencies(es) AS by_evidence_source,\n"
            "       with_chebi, with_hmdb, with_mnxm,\n"
            "       apoc.coll.min(masses) AS mass_min,\n"
            "       apoc.coll.sort(masses)[size(masses)/2] AS mass_median,\n"
            "       apoc.coll.max(masses) AS mass_max,\n"
            "       apoc.coll.max(scores) AS score_max,\n"
            "       apoc.coll.sort(scores)[size(scores)/2] AS score_median,\n"
            "       top_organisms, top_metabolite_pathways,\n"
            "       {\n"
            "         by_paper_count: apoc.coll.frequencies(paper_counts),\n"
            "         by_compartment: apoc.coll.frequencies(m_comps)\n"
            "       } AS by_measurement_coverage,\n"
            "       apoc.coll.frequencies(sks) AS by_structure_kind,\n"
            "       apoc.coll.frequencies(kfcs) AS by_kegg_functional_category,\n"
            "       kegg_functional_unclassified,\n"
            "       apoc.coll.frequencies(kbcs) AS by_kegg_brite_class,\n"
            "       kegg_brite_unclassified"
        )
    else:
        # OPTIONAL MATCH preserves the total_entries row when the filtered
        # MATCH returns zero rows — without it, an empty filter intersection
        # collapses to 0 result rows and callers IndexError on summary[0].
        cypher = (
            "MATCH (m:Metabolite)\n"
            "WITH count(m) AS total_entries\n"
            "OPTIONAL MATCH (m:Metabolite)\n"
            f"{where_block}"
            f"{route_orgs_call}"
            "WITH total_entries,\n"
            "     count(m) AS total_matching,\n"
            "     apoc.coll.flatten(\n"
            "       collect(coalesce(m.evidence_sources, []))) AS es,\n"
            f"{all_orgs_line}"
            "     apoc.coll.flatten(\n"
            "       collect(coalesce(m.pathway_ids, []))) AS all_pwys,\n"
            "     count(m.chebi_id) AS with_chebi,\n"
            "     count(m.hmdb_id) AS with_hmdb,\n"
            "     count(m.mnxm_id) AS with_mnxm,\n"
            "     collect(m.mass) AS masses,\n"
            "     collect(CASE WHEN m IS NOT NULL THEN "
            "coalesce(m.measured_paper_count, 0) END) AS paper_counts,\n"
            "     apoc.coll.flatten(\n"
            "       collect(coalesce(m.measured_compartments, []))) AS m_comps,\n"
            "     collect(m.structure_kind) AS sks,\n"
            "     apoc.coll.flatten(\n"
            "       collect(coalesce(m.kegg_functional_categories, []))) AS kfcs,\n"
            "     sum(CASE WHEN m IS NOT NULL\n"
            "              AND size(coalesce(m.kegg_functional_categories, [])) = 0 "
            "THEN 1 ELSE 0 END) AS kegg_functional_unclassified,\n"
            "     apoc.coll.flatten(\n"
            "       collect(coalesce(m.kegg_brite_classes, []))) AS kbcs,\n"
            "     sum(CASE WHEN m IS NOT NULL\n"
            "              AND size(coalesce(m.kegg_brite_classes, [])) = 0 "
            "THEN 1 ELSE 0 END) AS kegg_brite_unclassified\n"
            f"{top_organisms_block}"
            f"{top_pathways_block}"
            "RETURN total_entries, total_matching,\n"
            "       apoc.coll.frequencies(es) AS by_evidence_source,\n"
            "       with_chebi, with_hmdb, with_mnxm,\n"
            "       apoc.coll.min(masses) AS mass_min,\n"
            "       apoc.coll.sort(masses)[size(masses)/2] AS mass_median,\n"
            "       apoc.coll.max(masses) AS mass_max,\n"
            "       top_organisms, top_metabolite_pathways,\n"
            "       {\n"
            "         by_paper_count: apoc.coll.frequencies(paper_counts),\n"
            "         by_compartment: apoc.coll.frequencies(m_comps)\n"
            "       } AS by_measurement_coverage,\n"
            "       apoc.coll.frequencies(sks) AS by_structure_kind,\n"
            "       apoc.coll.frequencies(kfcs) AS by_kegg_functional_category,\n"
            "       kegg_functional_unclassified,\n"
            "       apoc.coll.frequencies(kbcs) AS by_kegg_brite_class,\n"
            "       kegg_brite_unclassified"
        )

    return cypher, params


def build_list_metabolites_no_formula_count(
    *,
    search_text: str | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    kegg_compound_ids: list[str] | None = None,
    chebi_ids: list[str] | None = None,
    hmdb_ids: list[str] | None = None,
    mnxm_ids: list[str] | None = None,
    elements: list[str] | None = None,
    mass_min: float | None = None,
    mass_max: float | None = None,
    organism_names_lc: list[str] | None = None,
    pathway_ids: list[str] | None = None,
    evidence_sources: list[str] | None = None,
    structure_kind: list[str] | None = None,
    kegg_functional_categories: list[str] | None = None,
    kegg_brite_classes: list[str] | None = None,
) -> tuple[str, dict]:
    """Count metabolites the `elements` filter drops because they have no
    formula (empty `m.elements`) but pass every other filter.

    Same filters as `build_list_metabolites_summary` (search_text via the
    `metaboliteFullText` entry point). `elements` is accepted for signature
    parity but ignored: `_list_metabolites_where(elements=None)` plus
    `size(coalesce(m.elements, [])) = 0`.

    RETURN keys: metabolites. Always one row (bare count aggregation).
    """
    del elements  # swapped for the empty-elements condition
    where_block, params = _list_metabolites_where(
        search_text=search_text,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        kegg_compound_ids=kegg_compound_ids,
        chebi_ids=chebi_ids,
        hmdb_ids=hmdb_ids,
        mnxm_ids=mnxm_ids,
        elements=None,
        mass_min=mass_min,
        mass_max=mass_max,
        organism_names_lc=organism_names_lc,
        pathway_ids=pathway_ids,
        evidence_sources=evidence_sources,
        structure_kind=structure_kind,
        kegg_functional_categories=kegg_functional_categories,
        kegg_brite_classes=kegg_brite_classes,
    )
    empty_cond = _EMPTY_METABOLITE_ELEMENTS_CONDITION
    if where_block:
        where_block = where_block.rstrip("\n") + f" AND {empty_cond}\n"
    else:
        where_block = f"WHERE {empty_cond}\n"

    if search_text:
        entry = (
            "CALL db.index.fulltext.queryNodes('metaboliteFullText', $search)\n"
            "YIELD node AS m\n"
        )
    else:
        entry = "MATCH (m:Metabolite)\n"

    cypher = f"{entry}{where_block}RETURN count(m) AS metabolites"
    return cypher, params


def build_list_gene_categories() -> tuple[str, dict]:
    cypher = (
        "MATCH (g:Gene) WHERE g.gene_category IS NOT NULL\n"
        "RETURN g.gene_category AS category, count(*) AS gene_count\n"
        "ORDER BY gene_count DESC"
    )
    return cypher, {}


def build_list_brite_trees() -> tuple[str, dict]:
    """List BRITE trees with term counts.

    RETURN keys: tree, tree_code, term_count.
    """
    cypher = (
        "MATCH (b:BriteCategory)\n"
        "RETURN b.tree AS tree, b.tree_code AS tree_code, "
        "count(*) AS term_count\n"
        "ORDER BY b.tree"
    )
    return cypher, {}


def build_list_growth_phases() -> tuple[str, dict]:
    """List distinct growth_phase values with experiment counts.

    RETURN keys: phase, experiment_count.
    """
    cypher = (
        "MATCH (e:Experiment)-[r:Changes_expression_of]->(:Gene)\n"
        "WITH r.growth_phase AS phase, e.id AS eid\n"
        "WITH phase, count(DISTINCT eid) AS experiment_count\n"
        "WHERE phase IS NOT NULL\n"
        "RETURN phase, experiment_count\n"
        "ORDER BY experiment_count DESC, phase"
    )
    return cypher, {}


def build_list_metric_types() -> tuple[str, dict]:
    """List distinct DerivedMetric.metric_type values with DM counts.

    RETURN keys: value, count.
    """
    cypher = (
        "MATCH (dm:DerivedMetric) WHERE dm.metric_type IS NOT NULL\n"
        "RETURN dm.metric_type AS value, count(*) AS count\n"
        "ORDER BY count DESC, value"
    )
    return cypher, {}


def build_list_value_kinds() -> tuple[str, dict]:
    """List DerivedMetric.value_kind enum values with DM counts per kind.

    RETURN keys: value, count. Today's KG: {numeric, boolean, categorical}.
    """
    cypher = (
        "MATCH (dm:DerivedMetric) WHERE dm.value_kind IS NOT NULL\n"
        "RETURN dm.value_kind AS value, count(*) AS count\n"
        "ORDER BY count DESC, value"
    )
    return cypher, {}


def build_list_compartments() -> tuple[str, dict]:
    """List distinct Experiment.compartment values with experiment counts.

    Sourced from Experiment.compartment (wet-lab fraction), per slice-2 D7.

    RETURN keys: value, count.
    """
    cypher = (
        "MATCH (e:Experiment) WHERE e.compartment IS NOT NULL\n"
        "RETURN e.compartment AS value, count(*) AS count\n"
        "ORDER BY count DESC, value"
    )
    return cypher, {}


def build_list_omics_types() -> tuple[str, dict]:
    """List distinct Experiment.omics_type values with experiment counts.

    Sourced from Experiment.omics_type (per spec §6.5). Live distinct
    values: 8 categories. The Python wrapper layer is expected to merge
    this with the canonical OMICS_TYPE enum so values like METABOLOMICS
    appear with count=0 when no experiments of that type exist yet.

    RETURN keys: value, count.
    """
    cypher = (
        "MATCH (e:Experiment) WHERE e.omics_type IS NOT NULL\n"
        "RETURN e.omics_type AS value, count(*) AS count\n"
        "ORDER BY count DESC, value"
    )
    return cypher, {}


def build_list_evidence_sources() -> tuple[str, dict]:
    """List Metabolite.evidence_sources buckets with metabolite counts.

    Sourced from Metabolite.evidence_sources array (per spec §6.5).
    Live distribution: metabolism=2188, transport=1355, metabolomics=107.

    RETURN keys: value, count.
    """
    cypher = (
        "MATCH (m:Metabolite)\n"
        "UNWIND coalesce(m.evidence_sources, []) AS src\n"
        "RETURN src AS value, count(*) AS count\n"
        "ORDER BY count DESC, value"
    )
    return cypher, {}


def build_list_organisms(
    *,
    organism_names_lc: list[str] | None = None,
    compartment: str | None = None,
    assembly_levels: list[str] | None = None,
    verbose: bool = False,
) -> tuple[str, dict]:
    """Build Cypher for listing organisms with data-availability signals.

    organism_names_lc: optional list of lowercased preferred_names. When
        None, returns all organisms. When non-None, restricts to organisms
        whose preferred_name (lowercased) is in the list.
    compartment: optional Experiment.compartment value (e.g. 'vesicle')
        to restrict to organisms whose compartments list includes it.
    assembly_levels: optional list of OrganismTaxon.assembly_level values
        (complete_genome / chromosome / scaffold / contig). Organisms with
        no assembly (treatment taxa) never match. None or [] = no filter
        (the param is only added when non-empty).

    RETURN keys (compact): organism_name, organism_type, genus, species,
    strain, clade, ncbi_taxon_id, gene_count, publication_count,
    experiment_count, partner_experiment_count, treatment_types,
    background_factors, omics_types,
    clustering_analysis_count, cluster_types, derived_metric_count,
    derived_metric_value_kinds, compartments, reaction_count,
    catalyzed_metabolite_count, transported_metabolite_count,
    go_transport_metabolite_count, measured_metabolite_count,
    peptidase_gene_count, nonpeptidase_homolog_gene_count,
    interpro_gene_count, ncbifam_gene_count, complete_pathway_module_count
    (pathway modules with a `complete` Organism_has_kegg_module edge; 0 for
    organisms without genes), reference_database, reference_proteome,
    growth_phases, assembly_level, assembly_status, checkm_completeness,
    checkm_contamination (assembly / CheckM fields uncoalesced: null on
    treatment taxa and where absent; the api strips them sparsely).
    RETURN keys (verbose): adds family, order, tax_class, phylum, kingdom,
    superkingdom, lineage, cluster_count, derived_metric_gene_count,
    derived_metric_types, assembly_name, assembly_release_date,
    assembly_report_date, assembly_suppression_reason,
    assembly_current_accession, genome_length, contig_count, contig_n50,
    gc_percent, checkm_marker_set, checkm_marker_set_rank, checkm_version.
    """
    verbose_cols = (
        ",\n       o.family AS family,"
        "\n       o.order AS order,"
        "\n       o.tax_class AS tax_class,"
        "\n       o.phylum AS phylum,"
        "\n       o.kingdom AS kingdom,"
        "\n       o.superkingdom AS superkingdom,"
        "\n       o.lineage AS lineage,"
        "\n       coalesce(o.cluster_count, 0) AS cluster_count,"
        "\n       coalesce(o.derived_metric_gene_count, 0) AS derived_metric_gene_count,"
        "\n       coalesce(o.derived_metric_types, []) AS derived_metric_types,"
        "\n       o.assembly_name AS assembly_name,"
        "\n       o.assembly_release_date AS assembly_release_date,"
        "\n       o.assembly_report_date AS assembly_report_date,"
        "\n       o.assembly_suppression_reason AS assembly_suppression_reason,"
        "\n       o.assembly_current_accession AS assembly_current_accession,"
        "\n       o.genome_length AS genome_length,"
        "\n       o.contig_count AS contig_count,"
        "\n       o.contig_n50 AS contig_n50,"
        "\n       o.gc_percent AS gc_percent,"
        "\n       o.checkm_marker_set AS checkm_marker_set,"
        "\n       o.checkm_marker_set_rank AS checkm_marker_set_rank,"
        "\n       o.checkm_version AS checkm_version"
        if verbose else ""
    )

    conditions = [
        "($organism_names_lc IS NULL"
        " OR toLower(o.preferred_name) IN $organism_names_lc)"
    ]
    params: dict = {"organism_names_lc": organism_names_lc}
    if compartment is not None:
        conditions.append("$compartment IN coalesce(o.compartments, [])")
        params["compartment"] = compartment
    if assembly_levels:
        conditions.append("o.assembly_level IN $assembly_levels")
        params["assembly_levels"] = assembly_levels

    where_block = "WHERE " + "\n  AND ".join(conditions) + "\n"

    cypher = (
        "MATCH (o:OrganismTaxon)\n"
        f"{where_block}"
        "RETURN o.preferred_name AS organism_name,\n"
        "       o.organism_type AS organism_type,\n"
        "       o.genus AS genus,\n"
        "       o.species AS species,\n"
        "       o.strain_name AS strain,\n"
        "       o.clade AS clade,\n"
        "       o.ncbi_taxon_id AS ncbi_taxon_id,\n"
        "       o.gene_count AS gene_count,\n"
        "       o.publication_count AS publication_count,\n"
        "       o.experiment_count AS experiment_count,\n"
        "       coalesce(o.partner_experiment_count, 0) AS partner_experiment_count,\n"
        "       o.treatment_types AS treatment_types,\n"
        "       coalesce(o.background_factors, []) AS background_factors,\n"
        "       o.omics_types AS omics_types,\n"
        "       coalesce(o.clustering_analysis_count, 0) AS clustering_analysis_count,\n"
        "       coalesce(o.cluster_types, []) AS cluster_types,\n"
        "       coalesce(o.derived_metric_count, 0) AS derived_metric_count,\n"
        "       coalesce(o.derived_metric_value_kinds, []) AS derived_metric_value_kinds,\n"
        "       coalesce(o.compartments, []) AS compartments,\n"
        "       coalesce(o.reaction_count, 0) AS reaction_count,\n"
        "       coalesce(o.catalyzed_metabolite_count, 0) AS catalyzed_metabolite_count,\n"
        "       coalesce(o.transported_metabolite_count, 0) AS transported_metabolite_count,\n"
        f"       {GO_TRANSPORT_ORGANISM_METABOLITE_COUNT}"
        " AS go_transport_metabolite_count,\n"
        "       coalesce(o.measured_metabolite_count, 0) AS measured_metabolite_count,\n"
        "       coalesce(o.peptidase_gene_count, 0) AS peptidase_gene_count,\n"
        "       coalesce(o.nonpeptidase_homolog_gene_count, 0) AS nonpeptidase_homolog_gene_count,\n"
        "       coalesce(o.interpro_gene_count, 0) AS interpro_gene_count,\n"
        "       coalesce(o.ncbifam_gene_count, 0) AS ncbifam_gene_count,\n"
        "       COUNT { (o)-[:Organism_has_kegg_module {status: 'complete'}]->"
        "(:KeggModule {module_type: 'pathway'}) }"
        " AS complete_pathway_module_count,\n"
        "       o.reference_database AS reference_database,\n"
        "       o.reference_proteome AS reference_proteome,\n"
        "       coalesce(o.growth_phases, []) AS growth_phases,\n"
        "       o.assembly_level AS assembly_level,\n"
        "       o.assembly_status AS assembly_status,\n"
        "       o.checkm_completeness AS checkm_completeness,\n"
        "       o.checkm_contamination AS checkm_contamination"
        f"{verbose_cols}\n"
        "ORDER BY o.genus, o.preferred_name"
    )
    return cypher, params


def build_list_organisms_summary(
    *,
    organism_names_lc: list[str] | None = None,
    compartment: str | None = None,
    assembly_levels: list[str] | None = None,
) -> tuple[str, dict]:
    """Summary count + DM/compartment/cluster/organism-type rollups across matched organisms.

    RETURN keys: total_entries, total_matching, by_value_kind,
    by_metric_type, by_compartment, by_cluster_type, by_organism_type,
    by_assembly_level, by_assembly_status (collect drops nulls, so organisms
    without an assembly are not counted), by_measurement_capability, top_annotation_capability (top-10 by
    peptidase_gene_count desc then preferred_name; entries carry
    preferred_name, organism_name + the four ORG-001 counts; all-four-zero
    organisms excluded).
    """
    conditions = [
        "($organism_names_lc IS NULL"
        " OR toLower(o.preferred_name) IN $organism_names_lc)"
    ]
    params: dict = {"organism_names_lc": organism_names_lc}
    if compartment is not None:
        conditions.append("$compartment IN coalesce(o.compartments, [])")
        params["compartment"] = compartment
    if assembly_levels:
        conditions.append("o.assembly_level IN $assembly_levels")
        params["assembly_levels"] = assembly_levels
    where_block = "WHERE " + "\n  AND ".join(conditions) + "\n"

    cypher = (
        "MATCH (o:OrganismTaxon)\n"
        "WITH count(o) AS total_entries\n"
        "OPTIONAL MATCH (o:OrganismTaxon)\n"
        f"{where_block}"
        "WITH total_entries,\n"
        "     count(o) AS total_matching,\n"
        "     apoc.coll.flatten(\n"
        "       collect(coalesce(o.derived_metric_value_kinds, []))) AS vks,\n"
        "     apoc.coll.flatten(\n"
        "       collect(coalesce(o.derived_metric_types, []))) AS mtypes,\n"
        "     apoc.coll.flatten(\n"
        "       collect(coalesce(o.compartments, []))) AS comps,\n"
        "     apoc.coll.flatten(\n"
        "       collect(coalesce(o.cluster_types, []))) AS ctypes,\n"
        "     collect(o.organism_type) AS otypes,\n"
        "     collect(o.assembly_level) AS alv,\n"
        "     collect(o.assembly_status) AS ast,\n"
        # CASE keeps the OPTIONAL MATCH null row (no organism matched) out of
        # the count; collect() drops the null.
        "     collect(CASE WHEN o IS NULL THEN null\n"
        "                  ELSE coalesce(o.measured_metabolite_count, 0) END)"
        " AS mmc,\n"
        "     collect({\n"
        "       preferred_name: o.preferred_name,\n"
        "       organism_name: o.preferred_name,\n"
        "       peptidase_gene_count: coalesce(o.peptidase_gene_count, 0),\n"
        "       nonpeptidase_homolog_gene_count:\n"
        "         coalesce(o.nonpeptidase_homolog_gene_count, 0),\n"
        "       interpro_gene_count: coalesce(o.interpro_gene_count, 0),\n"
        "       ncbifam_gene_count: coalesce(o.ncbifam_gene_count, 0)\n"
        "     }) AS ann\n"
        "RETURN total_entries, total_matching,\n"
        "       apoc.coll.frequencies(vks) AS by_value_kind,\n"
        "       apoc.coll.frequencies(mtypes) AS by_metric_type,\n"
        "       apoc.coll.frequencies(comps) AS by_compartment,\n"
        "       apoc.coll.frequencies(ctypes) AS by_cluster_type,\n"
        "       apoc.coll.frequencies(otypes) AS by_organism_type,\n"
        "       apoc.coll.frequencies(alv) AS by_assembly_level,\n"
        "       apoc.coll.frequencies(ast) AS by_assembly_status,\n"
        "       {\n"
        "         has_metabolomics: size([c IN mmc WHERE c > 0]),\n"
        "         no_metabolomics: size([c IN mmc WHERE c = 0])\n"
        "       } AS by_measurement_capability,\n"
        "       apoc.coll.sortMulti(\n"
        "         [a IN ann WHERE a.peptidase_gene_count > 0\n"
        "            OR a.nonpeptidase_homolog_gene_count > 0\n"
        "            OR a.interpro_gene_count > 0\n"
        "            OR a.ncbifam_gene_count > 0],\n"
        "         ['peptidase_gene_count', '^preferred_name'])[0..10]\n"
        "       AS top_annotation_capability"
    )
    return cypher, params


def build_list_organisms_capability(
    *,
    organism_names_lc: list[str] | None = None,
    compartment: str | None = None,
    assembly_levels: list[str] | None = None,
) -> tuple[str, dict]:
    """Build Cypher for the small chemistry-capability projection used by
    list_organisms's top_metabolic_capability envelope rollup in summary mode.

    Returns only (organism_name, reaction_count, catalyzed_metabolite_count,
    transported_metabolite_count, measured_metabolite_count) per matched
    organism — the minimum needed to compute the rollup without pulling the
    full detail row set. Used when limit=0 so the summary fast path stays
    cheap; detail-mode callers (limit>0) source the same data from the
    regular detail builder rows already in flight.

    Same WHERE clause as build_list_organisms / build_list_organisms_summary
    so the matched set is identical (incl. the assembly_levels filter; no
    assembly columns are projected here).

    RETURN keys: organism_name, reaction_count, catalyzed_metabolite_count,
    transported_metabolite_count, go_transport_metabolite_count
    (ride-along on top_metabolic_capability), measured_metabolite_count,
    peptidase_gene_count, nonpeptidase_homolog_gene_count, interpro_gene_count,
    ncbifam_gene_count (feeds top_annotation_capability api-side).
    """
    conditions = [
        "($organism_names_lc IS NULL"
        " OR toLower(o.preferred_name) IN $organism_names_lc)"
    ]
    params: dict = {"organism_names_lc": organism_names_lc}
    if compartment is not None:
        conditions.append("$compartment IN coalesce(o.compartments, [])")
        params["compartment"] = compartment
    if assembly_levels:
        conditions.append("o.assembly_level IN $assembly_levels")
        params["assembly_levels"] = assembly_levels

    where_block = "WHERE " + "\n  AND ".join(conditions) + "\n"

    cypher = (
        "MATCH (o:OrganismTaxon)\n"
        f"{where_block}"
        "RETURN o.preferred_name AS organism_name,\n"
        "       coalesce(o.reaction_count, 0) AS reaction_count,\n"
        "       coalesce(o.catalyzed_metabolite_count, 0) AS catalyzed_metabolite_count,\n"
        "       coalesce(o.transported_metabolite_count, 0) AS transported_metabolite_count,\n"
        f"       {GO_TRANSPORT_ORGANISM_METABOLITE_COUNT}"
        " AS go_transport_metabolite_count,\n"
        "       coalesce(o.measured_metabolite_count, 0) AS measured_metabolite_count,\n"
        "       coalesce(o.peptidase_gene_count, 0) AS peptidase_gene_count,\n"
        "       coalesce(o.nonpeptidase_homolog_gene_count, 0) AS nonpeptidase_homolog_gene_count,\n"
        "       coalesce(o.interpro_gene_count, 0) AS interpro_gene_count,\n"
        "       coalesce(o.ncbifam_gene_count, 0) AS ncbifam_gene_count\n"
        "ORDER BY o.genus, o.preferred_name"
    )
    return cypher, params


def _list_experiments_where(
    *,
    organism_names: list[str] | None = None,
    treatment_type: list[str] | None = None,
    omics_type: list[str] | None = None,
    publication_doi: list[str] | None = None,
    coculture_partner: str | None = None,
    coculture_role: str | None = None,
    search_text: str | None = None,
    time_course_only: bool = False,
    table_scope: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    compartment: str | None = None,
    control_timing: list[str] | None = None,
    data_caveats: list[str] | None = None,
    exclude_data_caveats: list[str] | None = None,
    fold_change_provenance: list[str] | None = None,
) -> tuple[str, dict]:
    """Build WHERE clause and params for experiment queries.

    Shared between build_list_experiments and build_list_experiments_summary.
    search_text is not added to WHERE — it controls which Cypher variant
    is used (fulltext entry point vs MATCH). The $search_text param is
    added to params when search_text is provided.
    """
    conditions: list[str] = []
    params: dict = {}

    if search_text:
        params["search_text"] = search_text

    if organism_names is not None:
        # Exact canonical names, pre-resolved by the api layer ([] → 0 rows).
        conditions.append("e.organism_name IN $organism_names")
        params["organism_names"] = organism_names

    if treatment_type:
        conditions.append(
            "ANY(t IN e.treatment_type WHERE toLower(t) IN $treatment_types)"
        )
        params["treatment_types"] = [t.lower() for t in treatment_type]

    if background_factors:
        conditions.append(
            "ANY(bf IN coalesce(e.background_factors, [])"
            " WHERE toLower(bf) IN $background_factors)"
        )
        params["background_factors"] = [bf.lower() for bf in background_factors]

    if growth_phases:
        conditions.append(
            "ANY(gp IN coalesce(e.growth_phases, [])"
            " WHERE toLower(gp) IN $growth_phases)"
        )
        params["growth_phases"] = [gp.lower() for gp in growth_phases]

    if omics_type:
        conditions.append("toUpper(e.omics_type) IN $omics_types")
        params["omics_types"] = [t.upper() for t in omics_type]

    if publication_doi:
        conditions.append("toLower(p.doi) IN $dois")
        params["dois"] = [d.lower() for d in publication_doi]

    if coculture_role:
        # Role and name are tested on the SAME partner (one edge).
        params["coculture_role"] = coculture_role
        if coculture_partner:
            conditions.append(
                "EXISTS { (e)-[r:Tests_coculture_with]->(o:OrganismTaxon)"
                " WHERE r.partner_role = $coculture_role"
                " AND toLower(o.preferred_name) CONTAINS toLower($partner) }"
            )
            params["partner"] = coculture_partner
        else:
            conditions.append(
                "EXISTS { (e)-[r:Tests_coculture_with]->(:OrganismTaxon)"
                " WHERE r.partner_role = $coculture_role }"
            )
    elif coculture_partner:
        # `cp`, not `p` — `p` is the Publication variable in the MATCH.
        conditions.append(
            "ANY(cp IN e.coculture_partner"
            " WHERE toLower(cp) CONTAINS toLower($partner))"
        )
        params["partner"] = coculture_partner

    if time_course_only:
        conditions.append("e.is_time_course = 'time_course'")

    if table_scope:
        conditions.append("e.table_scope IN $table_scopes")
        params["table_scopes"] = table_scope

    if experiment_ids:
        conditions.append("e.id IN $experiment_ids")
        params["experiment_ids"] = experiment_ids

    if compartment is not None:
        conditions.append("e.compartment = $compartment")
        params["compartment"] = compartment

    if control_timing:
        conditions.append("e.control_timing IN $control_timings")
        params["control_timings"] = control_timing

    # Caveat filters. data_caveats / fold_change_provenance are absent on
    # experiments with no DE table: they never match the any-of filters
    # and always pass exclude_data_caveats.
    if data_caveats:
        conditions.append(
            "any(c IN coalesce(e.data_caveats, []) WHERE c IN $data_caveats)"
        )
        params["data_caveats"] = data_caveats

    if exclude_data_caveats:
        conditions.append(
            "none(c IN coalesce(e.data_caveats, [])"
            " WHERE c IN $exclude_data_caveats)"
        )
        params["exclude_data_caveats"] = exclude_data_caveats

    if fold_change_provenance:
        conditions.append(
            "any(fp IN coalesce(e.fold_change_provenance, [])"
            " WHERE fp IN $fold_change_provenance)"
        )
        params["fold_change_provenance"] = fold_change_provenance

    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""
    return where_block, params


def build_list_experiments(
    *,
    organism_names: list[str] | None = None,
    treatment_type: list[str] | None = None,
    omics_type: list[str] | None = None,
    publication_doi: list[str] | None = None,
    coculture_partner: str | None = None,
    coculture_role: str | None = None,
    search_text: str | None = None,
    time_course_only: bool = False,
    table_scope: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    compartment: str | None = None,
    control_timing: list[str] | None = None,
    data_caveats: list[str] | None = None,
    exclude_data_caveats: list[str] | None = None,
    fold_change_provenance: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build Cypher for listing experiments with precomputed gene count stats.

    RETURN keys (compact): experiment_id, experiment_name, publication_doi,
    authors, organism_name, treatment_type, coculture_partner, omics_type,
    is_time_course, table_scope, table_scope_detail, control_timing
    (null on experiments with no DE contrast), design_notes (sparse,
    null when absent), gene_count, distinct_gene_count, significant_up_count,
    significant_down_count, time_point_count, time_point_labels,
    time_point_orders, time_point_hours, time_point_totals,
    time_point_significant_up, time_point_significant_down,
    clustering_analysis_count, cluster_types, growth_phases,
    time_point_growth_phases, derived_metric_count,
    derived_metric_value_kinds, compartment, metabolite_count,
    metabolite_assay_count, metabolite_compartments, data_caveats,
    fold_change_provenance, fold_change_type, data_caveats_reviewed_on
    (the last four null on experiments with no DE table).
    RETURN keys (verbose): adds publication_title, treatment,
    control, light_condition, light_intensity, medium, temperature,
    statistical_test, experimental_context, cluster_count,
    derived_metric_gene_count, derived_metric_types,
    reports_derived_metric_types, coculture_partners
    (list of {name, role, organism_id, organism_type} from
    Tests_coculture_with edges, sorted by name; [] when axenic),
    data_notes, low_signal_basis (sparse), and the per-time-point
    statistics arrays parallel to time_point_orders —
    time_point_negative_fractions, time_point_median_log2fc,
    time_point_max_abs_log2fc, time_point_large_fc_not_significant,
    time_point_extreme_fc_count, time_point_low_signal_count ([] on
    non-DE; low_signal_count is stored as 0 even without a basis).
    RETURN keys (search_text): adds score.
    data_caveats (any of) / exclude_data_caveats (none of) /
    fold_change_provenance (any of): non-DE experiments never match the
    any-of filters and always pass exclude_data_caveats.
    coculture_role: 'treatment' | 'background' — keep experiments with a
    Tests_coculture_with partner of that partner_role; with
    coculture_partner, role and name must hold for the same partner.
    compartment: when provided, restricts to experiments in that wet-lab
    compartment (scalar equality: e.compartment = $compartment).
    control_timing: when provided, keep experiments whose control_timing
    is in the list (e.control_timing IN $control_timings); experiments with
    no DE contrast (null control_timing) never match.

    Note on derived_metric_types vs reports_derived_metric_types:
    Both fields are sourced from ``e.reports_derived_metric_types`` today —
    the KG only stores a single report-side rollup on the Experiment node.
    They are identical in current data and are both surfaced for
    forward-compat with a future KG distinction between "DMs reported by
    this experiment" and "DMs associated with this experiment" (per
    slice-2 design D5).
    """
    where_block, params = _list_experiments_where(
        organism_names=organism_names, treatment_type=treatment_type,
        omics_type=omics_type, publication_doi=publication_doi,
        coculture_partner=coculture_partner, coculture_role=coculture_role,
        search_text=search_text,
        time_course_only=time_course_only, table_scope=table_scope,
        background_factors=background_factors, growth_phases=growth_phases,
        experiment_ids=experiment_ids, compartment=compartment,
        control_timing=control_timing, data_caveats=data_caveats,
        exclude_data_caveats=exclude_data_caveats,
        fold_change_provenance=fold_change_provenance,
    )

    verbose_cols = (
        ",\n       p.title AS publication_title,"
        "\n       e.treatment AS treatment,"
        "\n       e.control AS control,"
        "\n       e.light_condition AS light_condition,"
        "\n       e.light_intensity AS light_intensity,"
        "\n       e.medium AS medium,"
        "\n       e.temperature AS temperature,"
        "\n       e.statistical_test AS statistical_test,"
        "\n       e.experimental_context AS experimental_context,"
        "\n       coalesce(e.cluster_count, 0) AS cluster_count,"
        "\n       coalesce(e.derived_metric_gene_count, 0) AS derived_metric_gene_count,"
        "\n       coalesce(e.reports_derived_metric_types, []) AS derived_metric_types,"
        "\n       coalesce(e.reports_derived_metric_types, []) AS reports_derived_metric_types,"
        "\n       COLLECT { MATCH (e)-[r:Tests_coculture_with]->(o:OrganismTaxon)"
        "\n                 RETURN {name: o.preferred_name, role: r.partner_role,"
        "\n                         organism_id: o.id, organism_type: o.organism_type}"
        "\n                 ORDER BY o.preferred_name } AS coculture_partners"
        ",\n       e.data_notes AS data_notes"
        ",\n       e.low_signal_basis AS low_signal_basis"
        ",\n       coalesce(e.time_point_negative_fractions, []) AS time_point_negative_fractions"
        ",\n       coalesce(e.time_point_median_log2fc, []) AS time_point_median_log2fc"
        ",\n       coalesce(e.time_point_max_abs_log2fc, []) AS time_point_max_abs_log2fc"
        ",\n       coalesce(e.time_point_large_fc_not_significant, []) AS time_point_large_fc_not_significant"
        ",\n       coalesce(e.time_point_extreme_fc_count, []) AS time_point_extreme_fc_count"
        ",\n       coalesce(e.time_point_low_signal_count, []) AS time_point_low_signal_count"
        if verbose else ""
    )

    if offset:
        skip_clause = "SKIP $offset\n"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "LIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    return_cols = (
        "e.id AS experiment_id,\n"
        "       e.name AS experiment_name,\n"
        "       p.doi AS publication_doi,\n"
        "       coalesce(p.authors, []) AS authors,\n"
        "       e.organism_name AS organism_name,\n"
        "       e.treatment_type AS treatment_type,\n"
        "       coalesce(e.background_factors, []) AS background_factors,\n"
        "       e.coculture_partner AS coculture_partner,\n"
        "       e.omics_type AS omics_type,\n"
        "       e.is_time_course AS is_time_course,\n"
        "       e.table_scope AS table_scope,\n"
        "       e.table_scope_detail AS table_scope_detail,\n"
        "       e.control_timing AS control_timing,\n"
        "       e.design_notes AS design_notes,\n"
        "       e.gene_count AS gene_count,\n"
        "       e.distinct_gene_count AS distinct_gene_count,\n"
        "       e.significant_up_count AS significant_up_count,\n"
        "       e.significant_down_count AS significant_down_count,\n"
        "       e.time_point_count AS time_point_count,\n"
        "       e.time_point_labels AS time_point_labels,\n"
        "       e.time_point_orders AS time_point_orders,\n"
        "       e.time_point_hours AS time_point_hours,\n"
        "       e.time_point_totals AS time_point_totals,\n"
        "       e.time_point_significant_up AS time_point_significant_up,\n"
        "       e.time_point_significant_down AS time_point_significant_down,\n"
        "       coalesce(e.clustering_analysis_count, 0) AS clustering_analysis_count,\n"
        "       coalesce(e.cluster_types, []) AS cluster_types"
        ",\n       coalesce(e.growth_phases, []) AS growth_phases"
        ",\n       coalesce(e.time_point_growth_phases, []) AS time_point_growth_phases"
        ",\n       coalesce(e.derived_metric_count, 0) AS derived_metric_count"
        ",\n       coalesce(e.derived_metric_value_kinds, []) AS derived_metric_value_kinds"
        ",\n       e.compartment AS compartment"
        ",\n       coalesce(e.metabolite_count, 0) AS metabolite_count"
        ",\n       coalesce(e.metabolite_assay_count, 0) AS metabolite_assay_count"
        ",\n       coalesce(e.metabolite_compartments, []) AS metabolite_compartments"
        ",\n       e.data_caveats AS data_caveats"
        ",\n       e.fold_change_provenance AS fold_change_provenance"
        ",\n       e.fold_change_type AS fold_change_type"
        ",\n       e.data_caveats_reviewed_on AS data_caveats_reviewed_on"
    )

    if search_text:
        cypher = (
            "CALL db.index.fulltext.queryNodes('experimentFullText', $search_text)\n"
            "YIELD node AS e, score\n"
            "MATCH (p:Publication)-[:Has_experiment]->(e)\n"
            f"{where_block}"
            f"RETURN {return_cols},\n"
            f"       score{verbose_cols}\n"
            f"ORDER BY score DESC, e.organism_name, e.name, e.id\n"
            f"{skip_clause}{limit_clause}"
        )
    else:
        cypher = (
            "MATCH (p:Publication)-[:Has_experiment]->(e:Experiment)\n"
            f"{where_block}"
            f"RETURN {return_cols}{verbose_cols}\n"
            f"ORDER BY p.publication_year DESC, e.organism_name, e.name, e.id\n"
            f"{skip_clause}{limit_clause}"
        )

    return cypher, params


def build_list_experiments_summary(
    *,
    organism_names: list[str] | None = None,
    treatment_type: list[str] | None = None,
    omics_type: list[str] | None = None,
    publication_doi: list[str] | None = None,
    coculture_partner: str | None = None,
    coculture_role: str | None = None,
    search_text: str | None = None,
    time_course_only: bool = False,
    table_scope: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    compartment: str | None = None,
    control_timing: list[str] | None = None,
    data_caveats: list[str] | None = None,
    exclude_data_caveats: list[str] | None = None,
    fold_change_provenance: list[str] | None = None,
) -> tuple[str, dict]:
    """Build summary aggregation Cypher for list_experiments.

    Returns breakdowns by organism, treatment type, omics type,
    publication, table_scope, background_factors, cluster_type,
    growth_phase, and DM rollups using apoc.coll.frequencies.

    RETURN keys: total_matching, time_course_count, by_organism,
    by_treatment_type, by_background_factors, by_omics_type, by_publication,
    by_table_scope, by_control_timing (no-DE experiments not counted),
    by_cluster_type, by_growth_phase, by_value_kind, by_metric_type, by_compartment, by_coculture_role
    (frequencies of distinct Tests_coculture_with.partner_role per
    experiment; axenic experiments count in none), by_data_caveat,
    by_fold_change_provenance, by_fold_change_type, unreviewed_count (DE
    experiments — data_caveats present — without data_caveats_reviewed_on).
    RETURN keys (search_text): adds score_max, score_median.
    coculture_role: same semantics as build_list_experiments.

    Note: e.compartment is a scalar string, so we use collect(e.compartment)
    directly (no apoc.coll.flatten) for the by_compartment rollup.
    """
    where_block, params = _list_experiments_where(
        organism_names=organism_names, treatment_type=treatment_type,
        omics_type=omics_type, publication_doi=publication_doi,
        coculture_partner=coculture_partner, coculture_role=coculture_role,
        search_text=search_text,
        time_course_only=time_course_only, table_scope=table_scope,
        background_factors=background_factors, growth_phases=growth_phases,
        experiment_ids=experiment_ids, compartment=compartment,
        control_timing=control_timing, data_caveats=data_caveats,
        exclude_data_caveats=exclude_data_caveats,
        fold_change_provenance=fold_change_provenance,
    )

    collect_cols = (
        "collect(e.organism_name) AS orgs,\n"
        "     apoc.coll.flatten(collect(coalesce(e.treatment_type, []))) AS tts,\n"
        "     apoc.coll.flatten(collect(coalesce(e.background_factors, []))) AS bfs,\n"
        "     collect(e.omics_type) AS omics,\n"
        "     collect(p.doi) AS dois,\n"
        "     collect(e.is_time_course) AS tc,\n"
        "     collect(e.table_scope) AS scopes,\n"
        "     collect(e.control_timing) AS cts,\n"
        "     apoc.coll.flatten(collect(coalesce(e.cluster_types, []))) AS ctypes"
        ",\n     apoc.coll.flatten(collect(coalesce(e.growth_phases, []))) AS gps"
        ",\n     apoc.coll.flatten(\n"
        "       collect(coalesce(e.derived_metric_value_kinds, []))) AS vks"
        ",\n     apoc.coll.flatten(\n"
        "       collect(coalesce(e.reports_derived_metric_types, []))) AS mtypes"
        ",\n     collect(e.compartment) AS comps"
        ",\n     apoc.coll.flatten(collect(COLLECT { MATCH (e)-[r:Tests_coculture_with]->(:OrganismTaxon)\n"
        "                                         RETURN DISTINCT r.partner_role })) AS roles"
        ",\n     apoc.coll.flatten(collect(coalesce(e.data_caveats, []))) AS dcs"
        ",\n     apoc.coll.flatten(collect(coalesce(e.fold_change_provenance, []))) AS fcps"
        ",\n     collect(e.fold_change_type) AS fcts"
        ",\n     collect(CASE WHEN e.data_caveats IS NOT NULL"
        " AND e.data_caveats_reviewed_on IS NULL THEN e.id END) AS unrev"
    )

    return_cols = (
        "size(orgs) AS total_matching,\n"
        "       size([x IN tc WHERE x = 'time_course']) AS time_course_count,\n"
        "       apoc.coll.frequencies(orgs) AS by_organism,\n"
        "       apoc.coll.frequencies(tts) AS by_treatment_type,\n"
        "       apoc.coll.frequencies(bfs) AS by_background_factors,\n"
        "       apoc.coll.frequencies(omics) AS by_omics_type,\n"
        "       apoc.coll.frequencies(dois) AS by_publication,\n"
        "       apoc.coll.frequencies(scopes) AS by_table_scope,\n"
        "       apoc.coll.frequencies(cts) AS by_control_timing,\n"
        "       apoc.coll.frequencies(ctypes) AS by_cluster_type"
        ",\n       apoc.coll.frequencies(gps) AS by_growth_phase"
        ",\n       apoc.coll.frequencies(vks) AS by_value_kind"
        ",\n       apoc.coll.frequencies(mtypes) AS by_metric_type"
        ",\n       apoc.coll.frequencies(comps) AS by_compartment"
        ",\n       apoc.coll.frequencies(roles) AS by_coculture_role"
        ",\n       apoc.coll.frequencies(dcs) AS by_data_caveat"
        ",\n       apoc.coll.frequencies(fcps) AS by_fold_change_provenance"
        ",\n       apoc.coll.frequencies(fcts) AS by_fold_change_type"
        ",\n       size(unrev) AS unreviewed_count"
    )

    if search_text:
        cypher = (
            "CALL db.index.fulltext.queryNodes('experimentFullText', $search_text)\n"
            "YIELD node AS e, score\n"
            "MATCH (p:Publication)-[:Has_experiment]->(e)\n"
            f"{where_block}"
            f"WITH {collect_cols},\n"
            "     max(score) AS score_max,\n"
            "     percentileDisc(score, 0.5) AS score_median\n"
            f"RETURN {return_cols},\n"
            "       score_max, score_median"
        )
    else:
        cypher = (
            "MATCH (p:Publication)-[:Has_experiment]->(e:Experiment)\n"
            f"{where_block}"
            f"WITH {collect_cols}\n"
            f"RETURN {return_cols}"
        )

    # total_entries: unfiltered count appended as a subquery
    # API layer runs this separately or uses UNION — implementation detail
    return cypher, params


def _is_browse(search_text: str | None) -> bool:
    """`search_text` None / '' / whitespace selects browse mode (spec §7.4)."""
    return search_text is None or not search_text.strip()


def _search_ontology_term_verbose_props(cfg: dict) -> list[str]:
    """Term-side verbose columns for search_ontology (design §3.4).

    `description`, `level_kind`, `direct_gene_count` (hierarchical labels
    only — flat ontologies have no rollup so the prop does not exist), then
    the registry `term_verbose` union.
    """
    props = ["description", "level_kind"]
    if cfg["hierarchy_rels"]:
        props.append("direct_gene_count")
    for prop in cfg.get("term_verbose") or []:
        if prop not in props:
            props.append(prop)
    return props


def _search_ontology_org_scope(cfg: dict, *, indent: str) -> str:
    """OPTIONAL MATCH counting one organism's genes in `t`'s SUBTREE.

    Same scope as the term's `gene_count` and as
    `ontology_term_details.organism_gene_count` (backlog 2.2 — was the
    direct edge only): hierarchical ontologies walk `hierarchy_rels*0..`
    down to descendants before the registry `gene_rel`; BRITE additionally
    crosses its `bridge` (KEGG term); Pfam walks `*0..1` so a clan row
    counts its member domains' genes; flat ontologies read the direct edge.
    """
    gene_rel = cfg["gene_rel"]
    bridge = cfg.get("bridge")
    org_gene = "(g:Gene {organism_name: $organism})"
    hier = cfg.get("hierarchy_rels") or []
    # G1: a gated ontology (TCDB) counts gate-passing edges only, the same
    # set its precomputed `gene_count` is built over.
    gate = cfg.get("gate")
    if gate and not bridge and not cfg.get("parent_label"):
        gate_where = f"\n{indent}WHERE {_gate_pass_predicate(gate, 'og')}"
        gene_edge = f"<-[og:{gene_rel}]-"
    else:
        gate_where = ""
        gene_edge = f"<-[:{gene_rel}]-"
    if bridge:
        walk = f"<-[:{'|'.join(hier)}*0..]-(:{cfg['label']})" if hier else ""
        pattern = (
            f"(t){walk}<-[:{bridge['edge']}]-(:{bridge['node_label']})"
            f"<-[:{gene_rel}]-{org_gene}"
        )
    elif cfg.get("parent_label"):
        rel_union = "|".join(hier)
        pattern = (
            f"(t)<-[:{rel_union}*0..1]-(:{cfg['label']})"
            f"<-[:{gene_rel}]-{org_gene}"
        )
    elif hier:
        pattern = (
            f"(t)<-[:{'|'.join(hier)}*0..]-(:{cfg['label']})"
            f"{gene_edge}{org_gene}"
        )
    else:
        pattern = f"(t){gene_edge}{org_gene}"
    return f"{indent}OPTIONAL MATCH {pattern}{gate_where}\n"


def _search_ontology_predicates(
    *, level, facet, informative_only, min_gene_count, organism, params,
) -> tuple[list[str], str]:
    """Shared term-side WHERE parts + the organism-scope post-filter."""
    where_parts: list[str] = []
    if level is not None:
        where_parts.append("t.level = $level")
        params["level"] = level
    if facet is not None:
        facet_prop, facet_param, facet_value = facet
        where_parts.append(f"t.{facet_prop} = ${facet_param}")
        params[facet_param] = facet_value
    if informative_only:
        where_parts.append("coalesce(t.is_uninformative, '') <> 'true'")
    org_where = ""
    if min_gene_count is not None:
        params["min_gene_count"] = min_gene_count
        if organism is None:
            where_parts.append("t.gene_count >= $min_gene_count")
        else:
            org_where = "WHERE org_gene_count >= $min_gene_count\n"
    if organism is not None:
        params["organism"] = organism
    return where_parts, org_where


def build_search_ontology_summary(
    *, ontology: str, search_text: str | None = None,
    level: int | None = None,
    tree: str | None = None,
    informative_only: bool = False,
    interpro_type: str | None = None,
    module_type: str | None = None,
    min_gene_count: int | None = None,
    organism: str | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for search_ontology.

    `search_text` None / empty selects browse mode (spec §7.4): a plain
    label MATCH with no fulltext CALL; `score_max` / `score_median` are null
    and `by_level` ([{level, count}]) rolls up the FULL match. Search mode
    keeps its existing Cypher.

    `interpro_type` is the InterPro term facet (spec §7.4) — the same
    `facet` config entry BRITE's `tree` uses. `min_gene_count` filters on the
    node `gene_count` (or, with `organism`, on the per-organism count).

    RETURN keys: total_entries, total_matching, score_max, score_median;
    browse adds by_level.
    """
    if ontology not in ONTOLOGY_CONFIG:
        raise ValueError(f"Invalid ontology '{ontology}'. Valid: {sorted(ONTOLOGY_CONFIG)}")
    facet = _resolve_facet(
        ontology, tree=tree, interpro_type=interpro_type, module_type=module_type,
    )
    cfg = ONTOLOGY_CONFIG[ontology]
    index_name = cfg["fulltext_index"]
    parent_index = cfg.get("parent_fulltext_index")
    browse = _is_browse(search_text)

    params: dict = {} if browse else {"search_text": search_text}
    where_parts, org_where = _search_ontology_predicates(
        level=level, facet=facet, informative_only=informative_only,
        min_gene_count=min_gene_count, organism=organism, params=params,
    )
    label = cfg["label"]

    if browse:
        if parent_index:
            where_parts.insert(0, f"(t:{label} OR t:{cfg['parent_label']})")
            match = "MATCH (t)\n"
            total_entries = (
                f"CALL {{ MATCH (all_t:{label}) RETURN count(all_t) AS pfam_count }}\n"
                f"CALL {{ MATCH (all_c:{cfg['parent_label']}) "
                "RETURN count(all_c) AS clan_count }\n"
                "RETURN pfam_count + clan_count AS total_entries,\n"
            )
        else:
            match = f"MATCH (t:{label})\n"
            total_entries = (
                f"CALL {{ MATCH (all_t:{label}) RETURN count(all_t) AS total_entries }}\n"
                "RETURN total_entries,\n"
            )
        where_clause = (
            "WHERE " + " AND ".join(where_parts) + "\n" if where_parts else ""
        )
        org_block = ""
        if organism is not None:
            org_block = (
                _search_ontology_org_scope(cfg, indent="")
                + "WITH t, count(DISTINCT g) AS org_gene_count\n"
                + org_where
            )
        cypher = (
            match
            + where_clause
            + org_block
            + "WITH count(t) AS total_matching,\n"
            "     [x IN apoc.coll.frequencies(collect(t.level))"
            " | {level: x.item, count: x.count}] AS by_level\n"
            + total_entries
            + "       total_matching, null AS score_max, null AS score_median,\n"
            "       by_level"
        )
        return cypher, params

    where_clause = "  WHERE " + " AND ".join(where_parts) + "\n" if where_parts else ""
    # Organism scope in search mode: count the organism's genes per term and
    # apply the per-organism floor after the fulltext YIELD.
    org_inner = ""
    org_flat = ""
    if organism is not None:
        org_inner = (
            _search_ontology_org_scope(cfg, indent="  ")
            + "  WITH t, score, count(DISTINCT g) AS org_gene_count\n"
            + ("  " + org_where if org_where else "")
        )
        org_flat = (
            _search_ontology_org_scope(cfg, indent="")
            + "WITH t, score, count(DISTINCT g) AS org_gene_count\n"
            + org_where
        )

    if parent_index:
        cypher = (
            "CALL {\n"
            f"  CALL db.index.fulltext.queryNodes('{index_name}', $search_text)\n"
            "  YIELD node AS t, score\n"
            + where_clause
            + org_inner
            + "  RETURN score\n"
            "  UNION ALL\n"
            f"  CALL db.index.fulltext.queryNodes('{parent_index}', $search_text)\n"
            "  YIELD node AS t, score\n"
            + where_clause
            + org_inner
            + "  RETURN score\n"
            "}\n"
            "WITH count(score) AS total_matching,\n"
            "     max(score) AS score_max,\n"
            "     percentileDisc(score, 0.5) AS score_median\n"
            "CALL { MATCH (all_t:Pfam) RETURN count(all_t) AS pfam_count }\n"
            "CALL { MATCH (all_c:PfamClan) RETURN count(all_c) AS clan_count }\n"
            "RETURN pfam_count + clan_count AS total_entries,\n"
            "       total_matching, score_max, score_median"
        )
    else:
        cypher = (
            f"CALL db.index.fulltext.queryNodes('{index_name}', $search_text)\n"
            "YIELD node AS t, score\n"
            + where_clause
            + org_flat
            + "WITH count(t) AS total_matching,\n"
            "     max(score) AS score_max,\n"
            "     percentileDisc(score, 0.5) AS score_median\n"
            f"CALL {{ MATCH (all_t:{label}) RETURN count(all_t) AS total_entries }}\n"
            "RETURN total_entries, total_matching, score_max, score_median"
        )
    return cypher, params


def build_search_ontology(
    *, ontology: str, search_text: str | None = None,
    limit: int | None = None,
    offset: int = 0,
    level: int | None = None,
    tree: str | None = None,
    informative_only: bool = False,
    verbose: bool = False,
    interpro_type: str | None = None,
    module_type: str | None = None,
    min_gene_count: int | None = None,
    organism: str | None = None,
) -> tuple[str, dict]:
    """Build Cypher for search_ontology.

    Two modes (spec §7.4):

    * search — `search_text` given: fulltext CALL, `ORDER BY score DESC, id`
      (existing Cypher, unchanged).
    * browse — `search_text` None / empty / whitespace: plain label MATCH
      (`MATCH (t:<label>)`; Pfam `MATCH (t) WHERE t:Pfam OR t:PfamClan`),
      no fulltext CALL, `null AS score`, `ORDER BY gene_count DESC, id`.

    `min_gene_count` filters on the node `gene_count`. With `organism`, the
    per-organism gene count is computed (`org_gene_count`, projected as
    `organism_gene_count`), the floor applies to it, and browse rows sort by
    `org_gene_count DESC, id` (search mode keeps `score DESC`).

    RETURN keys (compact): id, name, score, level, tree, tree_code,
    is_informative, gene_count, organism_count (`term_compact`), the facet
    column where owned (InterPro `interpro_type`), `organism_gene_count`
    when `organism` is set.
    Verbose adds description, level_kind, direct_gene_count (hierarchical
    labels only) and the registry `term_verbose` union.

    When the selected ontology's ONTOLOGY_CONFIG entry declares `discusses_rel`
    (KEGG only today), an extra per-row `discussed_by_n_publications`
    pattern-count column is emitted, and verbose adds the
    `discussed_in_publications` list of {doi, prominence, evidence}. Other
    ontologies pay no per-row subquery — the columns are simply absent.
    """
    if ontology not in ONTOLOGY_CONFIG:
        raise ValueError(f"Invalid ontology '{ontology}'. Valid: {sorted(ONTOLOGY_CONFIG)}")
    facet = _resolve_facet(
        ontology, tree=tree, interpro_type=interpro_type, module_type=module_type,
    )
    cfg = ONTOLOGY_CONFIG[ontology]
    term_name = _term_name_cypher(cfg)
    index_name = cfg["fulltext_index"]
    parent_index = cfg.get("parent_fulltext_index")
    browse = _is_browse(search_text)

    # Term-side compact counts (registry `term_compact`) plus the facet column
    # where the ontology owns one that is not already a first-class column.
    term_props = list(cfg["term_compact"])
    cfg_facet = cfg.get("facet")
    if cfg_facet and cfg_facet["prop"] not in _STANDARD_TERM_ROW_COLUMNS:
        term_props.append(cfg_facet["prop"])
    if verbose:
        term_props.extend(
            p for p in _search_ontology_term_verbose_props(cfg)
            if p not in term_props
        )
    # Inner projection is indented one level deeper inside the UNION subquery.
    term_cols = "".join(f",\n         t.{prop} AS {prop}" for prop in term_props)
    term_cols_flat = "".join(f",\n       t.{prop} AS {prop}" for prop in term_props)
    term_outer = "".join(f",\n       {prop}" for prop in term_props)
    if organism is not None:
        term_cols += ",\n         org_gene_count AS organism_gene_count"
        term_cols_flat += ",\n       org_gene_count AS organism_gene_count"
        term_outer += ",\n       organism_gene_count"

    # Publication "discusses" columns — config-gated (only ontologies whose
    # config declares `discusses_rel`, i.e. KEGG). Rel-type read from config,
    # never inlined as a literal, mirroring gene_rel / fulltext_index plumbing.
    discusses_rel = cfg.get("discusses_rel")
    if discusses_rel:
        discusses_count_col = (
            ",\n         size([(t)<-[:" + discusses_rel + "]-() | 1])"
            " AS discussed_by_n_publications"
        )
        discusses_verbose_col = (
            ",\n         [(t)<-[rdp:" + discusses_rel + "]-(pdp:Publication)"
            " | {doi: pdp.doi, prominence: rdp.prominence, evidence: rdp.evidence}]"
            " AS discussed_in_publications"
            if verbose else ""
        )
        discusses_outer = ",\n       discussed_by_n_publications" + (
            ", discussed_in_publications" if verbose else ""
        )
    else:
        discusses_count_col = ""
        discusses_verbose_col = ""
        discusses_outer = ""

    params: dict = {} if browse else {"search_text": search_text}
    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    limit_clause = "\nLIMIT $limit" if limit is not None else ""
    if limit is not None:
        params["limit"] = limit

    where_parts, org_where = _search_ontology_predicates(
        level=level, facet=facet, informative_only=informative_only,
        min_gene_count=min_gene_count, organism=organism, params=params,
    )
    inner_discusses = discusses_count_col + discusses_verbose_col

    if browse:
        label = cfg["label"]
        if parent_index:
            where_parts.insert(0, f"(t:{label} OR t:{cfg['parent_label']})")
            match = "MATCH (t)\n"
        else:
            match = f"MATCH (t:{label})\n"
        where_clause = (
            "WHERE " + " AND ".join(where_parts) + "\n" if where_parts else ""
        )
        if organism is not None:
            org_block = (
                _search_ontology_org_scope(cfg, indent="")
                + "WITH t, count(DISTINCT g) AS org_gene_count\n"
                + org_where
                + "WITH t, org_gene_count\n"
                "ORDER BY org_gene_count DESC, t.id"
            )
        else:
            org_block = "WITH t\nORDER BY t.gene_count DESC, t.id"
        cypher = (
            match
            + where_clause
            + org_block
            + skip_clause + limit_clause + "\n"
            f"RETURN t.id AS id, {term_name} AS name, null AS score,\n"
            "       t.level AS level, t.tree AS tree, t.tree_code AS tree_code,\n"
            "       coalesce(t.is_uninformative, '') <> 'true' AS is_informative"
            + term_cols_flat
            + inner_discusses
        )
        return cypher, params

    where_clause = "  WHERE " + " AND ".join(where_parts) + "\n" if where_parts else ""
    org_inner = ""
    org_flat = ""
    if organism is not None:
        org_inner = (
            _search_ontology_org_scope(cfg, indent="  ")
            + "  WITH t, score, count(DISTINCT g) AS org_gene_count\n"
            + ("  " + org_where if org_where else "")
        )
        org_flat = (
            _search_ontology_org_scope(cfg, indent="")
            + "WITH t, score, count(DISTINCT g) AS org_gene_count\n"
            + org_where
        )

    if parent_index:
        # UNION search across both indexes (e.g. Pfam domain + clan)
        cypher = (
            "CALL {\n"
            f"  CALL db.index.fulltext.queryNodes('{index_name}', $search_text)\n"
            "  YIELD node AS t, score\n"
            + where_clause
            + org_inner
            + f"  RETURN t.id AS id, {term_name} AS name, score,\n"
            "         t.level AS level, t.tree AS tree, t.tree_code AS tree_code,\n"
            "         coalesce(t.is_uninformative, '') <> 'true' AS is_informative"
            + term_cols + inner_discusses + "\n"
            "  UNION ALL\n"
            f"  CALL db.index.fulltext.queryNodes('{parent_index}', $search_text)\n"
            "  YIELD node AS t, score\n"
            + where_clause
            + org_inner
            + f"  RETURN t.id AS id, {term_name} AS name, score,\n"
            "         t.level AS level, t.tree AS tree, t.tree_code AS tree_code,\n"
            "         coalesce(t.is_uninformative, '') <> 'true' AS is_informative"
            + term_cols + inner_discusses + "\n"
            "}\n"
            "RETURN id, name, score, level, tree, tree_code, is_informative"
            + term_outer + discusses_outer + "\n"
            "ORDER BY score DESC, id" + skip_clause + limit_clause
        )
    else:
        cypher = (
            f"CALL db.index.fulltext.queryNodes('{index_name}', $search_text)\n"
            "YIELD node AS t, score\n"
            + where_clause
            + org_flat
            + f"RETURN t.id AS id, {term_name} AS name, score,\n"
            "       t.level AS level, t.tree AS tree, t.tree_code AS tree_code,\n"
            "       coalesce(t.is_uninformative, '') <> 'true' AS is_informative"
            + term_cols_flat
            + inner_discusses + "\n"
            "ORDER BY score DESC, id" + skip_clause + limit_clause
        )
    return cypher, params


# Ontology key → expected node label(s). Single-label ontologies get a
# one-element list; pfam accepts both Pfam (level 1) and PfamClan (level 0).
# Derived from ONTOLOGY_CONFIG so adding a new ontology is one-place.
_ONTOLOGY_LABELS: dict[str, list[str]] = {
    key: (
        [cfg["label"], cfg["parent_label"]]
        if "parent_label" in cfg else [cfg["label"]]
    )
    for key, cfg in ONTOLOGY_CONFIG.items()
}

_ALL_ONTOLOGY_LABELS: list[str] = sorted({
    label for labels in _ONTOLOGY_LABELS.values() for label in labels
})
_ONTOLOGY_LABEL_GUARD: str = " OR ".join(f"t:{L}" for L in _ALL_ONTOLOGY_LABELS)


def build_genes_by_ontology_validate(
    *,
    term_ids: list[str],
    ontology: str,
    level: int | None,
) -> tuple[str, dict]:
    """Classify input term_ids into ok / not_found / wrong_ontology / wrong_level.

    RETURN keys per row: tid, status, matched_label.
    status ∈ {'ok','not_found','wrong_ontology','wrong_level'}.
    matched_label is the expected-label the term carries when the term exists
    and belongs to the requested ontology (status='ok' or 'wrong_level').
    NULL when status='not_found' or 'wrong_ontology'.
    """
    if ontology not in _ONTOLOGY_LABELS:
        raise ValueError(
            f"Invalid ontology '{ontology}'. "
            f"Valid: {sorted(_ONTOLOGY_LABELS)}"
        )
    expected_labels = _ONTOLOGY_LABELS[ontology]
    cypher = (
        "UNWIND $term_ids AS tid\n"
        "OPTIONAL MATCH (t {id: tid})\n"
        f"  WHERE {_ONTOLOGY_LABEL_GUARD}\n"
        "WITH tid, head(collect(t)) AS t\n"
        "RETURN tid,\n"
        "  CASE\n"
        "    WHEN t IS NULL THEN 'not_found'\n"
        "    WHEN NOT ANY(L IN $expected_labels WHERE L IN labels(t)) "
        "THEN 'wrong_ontology'\n"
        "    WHEN $level IS NOT NULL AND t.level <> $level "
        "THEN 'wrong_level'\n"
        "    ELSE 'ok'\n"
        "  END AS status,\n"
        "  CASE WHEN t IS NOT NULL "
        "THEN [L IN labels(t) WHERE L IN $expected_labels][0] "
        "ELSE NULL END AS matched_label"
    )
    return cypher, {
        "term_ids": term_ids,
        "expected_labels": expected_labels,
        "level": level,
    }


_GBO_SINGLE_ORG_GENE = "(g:Gene {organism_name: $org})"


def _genes_by_ontology_match_stage(
    *,
    ontology: str,
    level: int | None,
    term_ids: list[str] | None,
    organisms: str | list[str] | None,
    tree: str | None = None,
    informative_only: bool = False,
    sources: list[str] | None = None,
    evidence: list[str] | None = None,
    max_tier: int | None = None,
    min_evidence_score: float | None = None,
    call_class: list[str] | None = None,
    tcdb_call: list[str] | None = None,
    interpro_type: str | None = None,
    module_type: str | None = None,
    include_weak_tcdb_hits: bool = False,
    collapse: bool = True,
    carry_edges: bool = False,
) -> tuple[str, dict]:
    """Shared MATCH + size-filter-WITH for detail/per_term/per_gene builders.

    Returns the Cypher fragment through
    `WITH t, g.organism_name AS org, collect(DISTINCT g) AS term_genes`
    (one bucket per (term, organism), 2d.4 C2) with the
    $min_gene_set_size / $max_gene_set_size filter applied, plus the common
    params dict (org / orgs, term_ids / level as applicable).

    Organism scope (2d.4 C1): a `str` keeps the single-organism property map
    `(g:Gene {organism_name: $org})`; a `list` matches `(g:Gene)` and
    and-joins `g.organism_name IN $orgs` into the gene→leaf WHERE (next to
    the trust and gate predicates, ahead of the walk); `None` matches every
    organism with no predicate.

    `collapse=False` stops after the head (and the informative filter): no
    gene collect and no size filter, so the caller reads the head's
    `(t, g, r, leaf)` bindings directly (2d.4 C5 rollups / C6 detail).
    `carry_edges=True` carries `r, leaf` through the informative filter's
    WITH for such a caller.

    When `informative_only=True`, an extra term-level filter
    `AND coalesce(t.is_uninformative, '') <> 'true'` is applied BEFORE the
    size collapse so per-term gene counts reflect informative terms only.

    Trust filters (`sources` / `evidence` / `max_tier` / `min_evidence_score` /
    `call_class`) bind on the gene→leaf relationship `r`, BEFORE the hierarchy
    walk and BEFORE `collect(DISTINCT g)`, so per-term gene-set sizes reflect
    the filtered edges (spec §7.1). Facets (`tree`, `interpro_type`, `module_type`) bind on
    `t`: after the walk UP in level mode, and on the input term itself in
    term_ids mode (where the facet narrows the caller's own list rather than
    the walk). Enrichment reaches the same filters through this stage.

    A gated ontology (TCDB, G1) folds its gate predicate
    (`r.tcdb_gate IN ['direct','annotated']`) into the same gene→leaf WHERE,
    so TERM2GENE sizes equal the KG's gated `gene_count`;
    `include_weak_tcdb_hits` drops it (G4, no-op elsewhere).

    Consumers are responsible for adding $min_gene_set_size / $max_gene_set_size
    into params, and for appending their own UNWIND/RETURN tail.
    """
    facet = _resolve_facet(
        ontology, tree=tree, interpro_type=interpro_type, module_type=module_type,
    )
    trust_frag, trust_params = build_trust_filter_clause(
        ontology, sources=sources, evidence=evidence, max_tier=max_tier,
        min_evidence_score=min_evidence_score, call_class=call_class, tcdb_call=tcdb_call,
    )
    params: dict = {}
    single_org = isinstance(organisms, str)
    if single_org:
        gene_node = _GBO_SINGLE_ORG_GENE
        org_pred = ""
        params["org"] = organisms
    else:
        gene_node = "(g:Gene)"
        org_pred = ""
        if organisms is not None:
            org_pred = "g.organism_name IN $orgs"
            params["orgs"] = list(organisms)
    # Organism scope, gate, then trust: one conjunction on the gene→leaf edge.
    trust_frag = _and_join(
        org_pred,
        ontology_gate_clause(ontology, include_weak=include_weak_tcdb_hits),
        trust_frag,
    )
    params.update(trust_params)

    if level is None:
        # Mode 1 — walk DOWN from each input term.
        params["term_ids"] = term_ids
        # The facet narrows the caller's own term list here: it binds on `t`
        # right after the input MATCH and before the walk down, so a mixed
        # `term_ids` batch cannot pool two InterPro strata (or two BRITE
        # trees) into one gene set (spec §7.7).
        facet_where = ""
        facet_and = ""
        if facet is not None:
            facet_prop, facet_param, facet_value = facet
            facet_where = f"WHERE t.{facet_prop} = ${facet_param}\n"
            facet_and = f" AND t.{facet_prop} = ${facet_param}"
            params[facet_param] = facet_value
        # Pfam needs special handling because input may be Pfam OR PfamClan;
        # caller-side validation (Query V) tells the apex label, but the
        # builder must work without that. Use coalesce over both label MATCHes.
        if ontology == "pfam":
            cypher_head = (
                "UNWIND $term_ids AS input_tid\n"
                "OPTIONAL MATCH (tp:Pfam {id: input_tid})\n"
                "OPTIONAL MATCH (tc:PfamClan {id: input_tid})\n"
                "WITH input_tid, coalesce(tp, tc) AS t\n"
                "OPTIONAL MATCH (t)<-[:Pfam_in_pfam_clan*0..1]-(leaf:Pfam)\n"
                "WITH t, coalesce(leaf, t) AS leaf\n"
                f"MATCH {gene_node}-[r:Gene_has_pfam]->(leaf)\n"
                # Parenthesized so the appended facet / trust / organism
                # `AND` predicates bind on both labels. Unparenthesized, AND
                # bound tighter than OR and a Pfam (non-clan) input skipped
                # the trust filter.
                + "WHERE (t:Pfam OR t:PfamClan)"
                + facet_and
                + (f" AND {trust_frag}" if trust_frag else "")
                + "\n"
            )
        else:
            frag = _hierarchy_walk(ontology, direction="down")
            leaf = frag["leaf_label"]
            walk = frag["walk_down"]
            # Single-label: walk DOWN from root to leaf to gene.
            # Flat ontologies: no walk, leaf = t.
            trust_where = f"WHERE {trust_frag}\n" if trust_frag else ""
            # A bridged ontology (BRITE, kegg_module) reaches its leaf through
            # the bridge node (gene -> KO -> leaf); `r` stays the gene edge
            # so trust / gate / organism predicates bind unchanged (2d.10).
            bridge = _ontology_cfg(ontology).get("bridge")
            bridge_hop = (
                f"->(:{bridge['node_label']})-[:{bridge['edge']}]"
                if bridge else ""
            )
            if walk:
                cypher_head = (
                    "UNWIND $term_ids AS input_tid\n"
                    f"MATCH (t:{leaf} {{id: input_tid}})\n"
                    f"{facet_where}"
                    f"{walk}\n"
                    f"MATCH {gene_node}"
                    f"-[r:{frag['gene_rel']}]{bridge_hop}->(leaf)\n"
                    f"{trust_where}"
                )
            else:
                # Flat: t = leaf; still the "input term's genes"
                cypher_head = (
                    "UNWIND $term_ids AS input_tid\n"
                    f"MATCH (t:{leaf} {{id: input_tid}})\n"
                    f"{facet_where}"
                    f"MATCH {gene_node}"
                    f"-[r:{frag['gene_rel']}]->(t)\n"
                    f"{trust_where}"
                )
    else:
        # Mode 2/3 — walk UP, filter on level (and optionally term_ids).
        params["level"] = level
        frag = _hierarchy_walk(ontology, direction="up")
        bind = frag["bind_up"].replace(_GBO_SINGLE_ORG_GENE, gene_node)
        walk = frag["walk_up"]
        # Pfam's walk_up already carries a `WHERE t:Pfam OR t:PfamClan` guard
        # — merge the level filter in via AND instead of opening a new WHERE.
        walk_has_where = bool(walk) and "WHERE" in walk
        level_keyword = "AND" if walk_has_where else "WHERE"
        level_clause = f"{level_keyword} t.level = $level"
        if term_ids is not None:
            level_clause += " AND t.id IN $term_ids"
            params["term_ids"] = term_ids
        if facet is not None:
            facet_prop, facet_param, facet_value = facet
            level_clause += f" AND t.{facet_prop} = ${facet_param}"
            params[facet_param] = facet_value
        if walk:
            # Trust predicate rides the gene→leaf MATCH, ahead of the walk.
            bind_block = bind + (f"\nWHERE {trust_frag}" if trust_frag else "")
            cypher_head = f"{bind_block}\n{walk}\n{level_clause}\n"
        else:
            # Flat ontology: t = leaf; no walk; one WHERE carries both the
            # trust predicate and the level filter.
            if trust_frag:
                level_clause = (
                    f"WHERE {trust_frag} AND " + level_clause[len("WHERE "):]
                )
            cypher_head = f"{bind}\n{level_clause}\n"

    # Term-level informative filter: must apply BEFORE size collapse so
    # per-term gene counts reflect informative-only terms.
    # G4 "only adds rows": with the gate dropped (include_weak_tcdb_hits on a
    # gated ontology) a term is still SIZED on its gate-passing genes when it
    # has any, so the size bounds keep exactly the default terms; only a
    # weak-only term is sized on its weak gene count.
    gate = _ontology_cfg(ontology).get("gate")
    weak_sizing = bool(gate) and include_weak_tcdb_hits
    carry = ", r, leaf" if carry_edges else (", r" if weak_sizing else "")
    informative_filter = (
        f"WITH t, g{carry} WHERE coalesce(t.is_uninformative, '') <> 'true'\n"
        if informative_only else ""
    )

    # Size filter (common to all modes). Caller must add
    # $min_gene_set_size and $max_gene_set_size to params.
    # Collect DISTINCT g (not records) so multi-edge ontologies don't
    # inflate term-size counts — r is re-bound via OPTIONAL MATCH in
    # the detail builder when needed.
    if not collapse:
        return f"{cypher_head}\n{informative_filter}".rstrip("\n"), params
    if weak_sizing:
        gated = _gate_pass_predicate(gate, "r")
        size_filter = (
            "WITH t, g.organism_name AS org, collect(DISTINCT g) AS term_genes,\n"
            f"     collect(DISTINCT CASE WHEN {gated} THEN g END)"
            " AS gated_genes\n"
            "WITH t, org, term_genes, CASE WHEN size(gated_genes) > 0"
            " THEN size(gated_genes) ELSE size(term_genes) END AS set_size\n"
            "WHERE set_size >= $min_gene_set_size\n"
            "  AND ($max_gene_set_size IS NULL OR "
            "set_size <= $max_gene_set_size)\n"
            "WITH t, org, term_genes"
        )
    else:
        size_filter = (
            "WITH t, g.organism_name AS org, collect(DISTINCT g) AS term_genes\n"
            "WHERE size(term_genes) >= $min_gene_set_size\n"
            "  AND ($max_gene_set_size IS NULL OR "
            "size(term_genes) <= $max_gene_set_size)"
        )
    return f"{cypher_head}\n{informative_filter}{size_filter}", params


def build_genes_by_ontology_detail(
    *,
    ontology: str,
    buckets: list[dict],
    level: int | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    tree: str | None = None,
    informative_only: bool = False,
    sources: list[str] | None = None,
    evidence: list[str] | None = None,
    max_tier: int | None = None,
    min_evidence_score: float | None = None,
    call_class: list[str] | None = None,
    tcdb_call: list[str] | None = None,
    interpro_type: str | None = None,
    module_type: str | None = None,
    include_weak_tcdb_hits: bool = False,
) -> tuple[str, dict]:
    """Build the (gene × term) detail query for one page of buckets (2d.4 C6).

    `buckets` is the page's slice of Query A (`build_genes_by_ontology_per_term`)
    rows: `[{organism_name, term_id}, ...]`, already sized there, so this query
    takes no size bounds and collects no gene lists. The head runs in the
    caller's mode with `term_ids` := the page's distinct terms and organism
    scope := the page's distinct organisms (`$orgs`):

    Mode 1: `level=None` — walk DOWN from the page's terms.
    Mode 3: `level` given — walk UP, filter on level AND the page's terms
    (level-only callers run as Mode 3 for the page).

    `WITH DISTINCT t, g` then keeps only the page's exact
    `"<organism>|<term_id>"` pairs (`$bucket_keys`), dropping the
    cross-product pairs the org × term narrowing admits. `offset` / `limit`
    are the inner page bounds within those buckets.

    Trust filters (`sources` / `evidence` / `max_tier` / `min_evidence_score` /
    `call_class` / `tcdb_call`) bind on the gene→leaf relationship `r`.
    Facets (`tree`, `interpro_type`, `module_type`) bind on `t`. On a hierarchical ontology
    the trust columns come from the gene's best edge under `t` via the
    one-edge-per-(gene, term) rebind (spec §7.2).

    RETURN keys (compact): locus_tag, organism_name, gene_name, product,
    gene_category, term_id, term_name, level, tree, tree_code,
    is_informative, plus the ontology's compact trust columns — `evidence`,
    and `interpro_type` / `call_class` where owned.
    RETURN keys (verbose): adds function_description, level_is_best_effort
    and the ontology's native detail. See
    `ontology_row_columns(ontology, verbose)` for the exact owned set; the
    api layer strips everything else.
    ORDER BY organism_name, term_id, locus_tag (a total order across
    organisms).

    The remaining trust axes (`sources`, `evidence_score`, `tier`) are
    projected in BOTH modes (`force_trust_axes`) so the envelope rollups and
    the tier-null warning have rows to read; the api layer strips them back
    off compact rows.
    """
    if not buckets:
        raise ValueError(
            "buckets must be a non-empty list of {organism_name, term_id}."
        )
    page_orgs = list(dict.fromkeys(b["organism_name"] for b in buckets))
    page_terms = list(dict.fromkeys(b["term_id"] for b in buckets))
    bucket_keys = list(dict.fromkeys(
        f"{b['organism_name']}|{b['term_id']}" for b in buckets
    ))

    head, params = _genes_by_ontology_match_stage(
        ontology=ontology, level=level, term_ids=page_terms,
        organisms=page_orgs,
        tree=tree, informative_only=informative_only,
        sources=sources, evidence=evidence, max_tier=max_tier,
        min_evidence_score=min_evidence_score, call_class=call_class, tcdb_call=tcdb_call,
        interpro_type=interpro_type,
        module_type=module_type,
        include_weak_tcdb_hits=include_weak_tcdb_hits,
        collapse=False,
    )
    params["bucket_keys"] = bucket_keys

    # Row return
    verbose_cols = (
        ",\n       g.function_description AS function_description,\n"
        "       t.level_is_best_effort IS NOT NULL AS level_is_best_effort"
        if verbose else ""
    )
    edge_prop_cols = _ontology_row_return_cypher(
        ontology, verbose, force_trust_axes=True,
        include_weak=include_weak_tcdb_hits,
    )
    return_block = (
        "RETURN g.locus_tag AS locus_tag, g.organism_name AS organism_name,\n"
        "       g.gene_name AS gene_name,\n"
        "       g.product AS product, g.gene_category AS gene_category,\n"
        f"       t.id AS term_id, {_term_name_cypher(ONTOLOGY_CONFIG[ontology])} AS term_name,"
        " t.level AS level,\n"
        "       t.tree AS tree, t.tree_code AS tree_code,\n"
        "       coalesce(t.is_uninformative, '') <> 'true' AS is_informative"
        f"{verbose_cols}{edge_prop_cols}\n"
        "ORDER BY organism_name, term_id, locus_tag"
    )

    # Pagination
    skip_clause = ""
    limit_clause = ""
    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit

    # One row per (gene, term) of the page's buckets.
    bucket_head = (
        "WITH DISTINCT t, g\n"
        "WHERE g.organism_name IN $orgs"
        " AND g.organism_name + '|' + t.id IN $bucket_keys"
    )

    # Re-bind `r` for the (gene, term) pair. Emitted only when the ontology
    # owns row columns in this mode — skipping it avoids multi-edge fan-out.
    #
    # Hierarchical ontologies take the one-edge-per-(gene, term) rebind
    # (spec §7.2): `t` is an ancestor reachable through several gene edges, so
    # the best one by the ontology's rank key wins and exactly one row per
    # (gene, term) survives. Flat ontologies keep the direct OPTIONAL MATCH.
    cfg = ONTOLOGY_CONFIG[ontology]
    if _uses_best_edge_rebind(ontology, verbose, force_trust_axes=True):
        rebind_trust, _ = build_trust_filter_clause(
            ontology, sources=sources, evidence=evidence, max_tier=max_tier,
            min_evidence_score=min_evidence_score, call_class=call_class, tcdb_call=tcdb_call,
            rel_var="r2",
        )
        edge_rebind = _best_edge_rebind_cypher(
            ontology, verbose, trust_frag=rebind_trust,
            distinct_head=bucket_head, force_trust_axes=True,
            include_weak=include_weak_tcdb_hits,
        )
    elif ontology_row_columns(ontology, verbose, force_trust_axes=True):
        edge_rebind = (
            f"{bucket_head}\n"
            f"OPTIONAL MATCH (g)-[r:{cfg['gene_rel']}]->(t)\n"
        )
    else:
        edge_rebind = f"{bucket_head}\n"

    cypher = (
        f"{head}\n"
        f"{edge_rebind}"
        f"{return_block}{skip_clause}{limit_clause}"
    )
    return cypher, params


# --- ontology_term_details (spec §7.5, design §6) -----------------------------

LINK_KINDS: tuple[str, ...] = ("composition", "membership", "router")

# Every (rel, target_ontology, link_kind) bridge the registry declares, in
# config order. `ontology_term_details` derives `link_kind` / `target_ontology`
# per row from `rel` through this table.
BRIDGES_OUT: list[tuple[str, str, str, str]] = [
    (rel, key, target, kind)
    for key, cfg in ONTOLOGY_CONFIG.items()
    for (rel, target, kind) in (cfg.get("bridges_out") or [])
]

_ALL_HIERARCHY_RELS: list[str] = sorted({
    rel for cfg in ONTOLOGY_CONFIG.values() for rel in cfg["hierarchy_rels"]
})
_ALL_GENE_RELS: list[str] = sorted({
    cfg["gene_rel"] for cfg in ONTOLOGY_CONFIG.values()
})
# Membership edges a term reaches genes through indirectly (BRITE → KEGG
# term → gene). Joined into the subtree walk so a bridged ontology's
# per-organism gene count is not 0 by construction.
_ALL_BRIDGE_WALK_RELS: list[str] = sorted({
    cfg["bridge"]["edge"] for cfg in ONTOLOGY_CONFIG.values() if cfg.get("bridge")
})

# Columns every term-details row already projects from `t`; a
# `term_details_compact` prop with one of these names is not re-projected.
_TERM_DETAILS_STANDARD_COLUMNS: frozenset[str] = frozenset({
    "id", "name", "description", "level", "level_kind", "gene_count",
    "organism_count", "direct_gene_count",
})


def _term_details_compact_props() -> list[str]:
    """Union of the registry `term_details_compact` props, config order."""
    props: list[str] = []
    for cfg in ONTOLOGY_CONFIG.values():
        for prop in cfg.get("term_details_compact") or []:
            if prop not in props and prop not in _TERM_DETAILS_STANDARD_COLUMNS:
                props.append(prop)
    return props


def build_ontology_term_details(
    *,
    term_ids: list[str],
    link_kinds: list[str] | None = None,
    verbose: bool = False,
    organism: str | None = None,
) -> tuple[str, dict]:
    """Build the batch term-details query (spec §7.5).

    One `UNWIND $term_ids` over a cross-ontology batch; the lookup is an
    OPTIONAL MATCH guarded by an OR over every registry label (18 `label`s +
    `PfamClan`) so an unknown id survives as `not_found = true`. Rows come
    back in input order.

    Hierarchy: parents = `(t)-[:<is-a union>]->(p)`, children =
    `(t)<-[:<is-a union>]-(c)` over the union of ALL `hierarchy_rels`;
    children are capped at 50 (`children_total` carries the full count).
    Bridges: `(t)-[b:<bridges_out union>]->(tgt)` generated from the registry
    `bridges_out` triples; `link_kinds` narrows the union IN CYPHER (a
    de-selected rel type is absent from the query text). Every collect is
    null-safe (`CASE WHEN x IS NULL THEN null ... WHERE x IS NOT NULL`).

    Term-side props: the flat `t.<prop> AS <prop>` union of every
    `term_details_compact` entry — a prop the node lacks comes back null and
    the api layer strips it (docs://guide/conventions). `labels(t)` is
    projected so the api derives `ontology` from the registry (`PfamClan` →
    `pfam`), and `links_out[].rel` so it derives `link_kind` /
    `target_ontology` via `BRIDGES_OUT`.

    `router_ambiguous` is NOT projected — the api layer derives it per
    router link from the row's router out-degree and `interpro_type`.

    `organism` scopes the gene walk to `$organism` and adds
    `organism_gene_count`. Verbose adds `t{.*} AS properties` and
    `genes_by_organism` ([{organism, gene_count}], gene_count DESC) via
    `(t)<-[:<is-a union>*0..]-(d)<-[:<gene_rel union>]-(g:Gene)`.

    RETURN keys: term_id, not_found, labels, name, description, level,
    level_kind, is_informative, gene_count, organism_count,
    direct_gene_count, <term_details_compact union>, parents,
    children_total, children, links_total, links_out;
    + organism_gene_count, organism_module_status, organism_steps_present
    (organism; the latter two null except on level-3 kegg_module rows with
    an Organism_has_kegg_module edge); + properties, genes_by_organism
    (verbose).
    """
    if not term_ids:
        raise ValueError("term_ids must be a non-empty list.")
    if link_kinds is not None:
        unknown = sorted(set(link_kinds) - set(LINK_KINDS))
        if unknown:
            raise ValueError(
                f"Unknown link_kind value(s) {unknown}. "
                f"Valid link_kinds: {list(LINK_KINDS)}."
            )
    selected_kinds = set(link_kinds) if link_kinds is not None else set(LINK_KINDS)
    bridges = [b for b in BRIDGES_OUT if b[3] in selected_kinds]
    bridge_rels = "|".join(rel for rel, _o, _t, _k in bridges)

    params: dict = {"term_ids": list(term_ids)}
    label_guard = _ONTOLOGY_LABEL_GUARD
    hier_union = "|".join(_ALL_HIERARCHY_RELS)

    # --- bridges (union generated from config; empty when link_kinds
    # de-selects every kind that exists) ---
    if bridges:
        bridge_block = (
            f"OPTIONAL MATCH (t)-[b:{bridge_rels}]->(tgt)\n"
            "WITH tid, t, parents, children_total, children, b, tgt\n"
            "ORDER BY tgt.id\n"
            "WITH tid, t, parents, children_total, children,\n"
            "     count(b) AS links_total,\n"
            "     [x IN collect(CASE WHEN b IS NULL THEN null ELSE {\n"
            "         rel: type(b), target_id: tgt.id, target_name: tgt.name,\n"
            "         target_labels: labels(tgt), props: properties(b)}\n"
            "     END) WHERE x IS NOT NULL] AS links_out\n"
        )
    else:
        bridge_block = (
            "WITH tid, t, parents, children_total, children,\n"
            "     0 AS links_total, [] AS links_out\n"
        )

    # --- gene walk: organism scope and/or verbose genes_by_organism ---
    gene_block = ""
    gene_cols = ""
    if organism is not None or verbose:
        walk_union = "|".join(_ALL_HIERARCHY_RELS + _ALL_BRIDGE_WALK_RELS)
        gene_union = "|".join(_ALL_GENE_RELS)
        if organism is not None:
            params["organism"] = organism
            gene_node = "(g:Gene {organism_name: $organism})"
        else:
            gene_node = "(g:Gene)"
        # G1: gated ontologies (TCDB) count gate-passing edges only — the
        # live counts match the KG's gated precomputes.
        gate_parts = [
            f"(type(gr) <> '{cfg['gene_rel']}'"
            f" OR {_gate_pass_predicate(cfg['gate'], 'gr')})"
            for cfg in ONTOLOGY_CONFIG.values() if cfg.get("gate")
        ]
        gate_where = (
            "WHERE " + " AND ".join(gate_parts) + "\n" if gate_parts else ""
        )
        gene_block = (
            f"OPTIONAL MATCH (t)<-[:{walk_union}*0..]-(d)"
            f"<-[gr:{gene_union}]-{gene_node}\n"
            f"{gate_where}"
            "WITH tid, t, parents, children_total, children, links_total, links_out,\n"
            "     g.organism_name AS organism_name, count(DISTINCT g) AS n_genes\n"
            "ORDER BY n_genes DESC, organism_name\n"
            "WITH tid, t, parents, children_total, children, links_total, links_out,\n"
            "     [x IN collect(CASE WHEN organism_name IS NULL THEN null\n"
            "         ELSE {organism: organism_name, gene_count: n_genes} END)\n"
            "      WHERE x IS NOT NULL] AS genes_by_organism\n"
        )
        if organism is not None:
            gene_cols += (
                ",\n       reduce(acc = 0, x IN genes_by_organism | acc + x.gene_count)"
                " AS organism_gene_count"
            )
        if verbose:
            gene_cols += ",\n       genes_by_organism"
        if organism is not None:
            # Level-3 kegg_module rows: the organism's completeness edge
            # (null = no step covered). Edges are unique per (organism,
            # module); head(collect()) keeps one row per tid regardless.
            gene_block += (
                "OPTIONAL MATCH (:OrganismTaxon {preferred_name: $organism})"
                "-[om:Organism_has_kegg_module]->(t)\n"
                "WITH tid, t, parents, children_total, children, links_total, links_out,\n"
                "     genes_by_organism, head(collect(om)) AS om\n"
            )
            gene_cols += (
                ",\n       om.status AS organism_module_status"
                ",\n       om.steps_present AS organism_steps_present"
            )

    compact_cols = "".join(
        f",\n       t.{prop} AS {prop}" for prop in _term_details_compact_props()
    )
    verbose_cols = ",\n       t{.*} AS properties" if verbose else ""

    cypher = (
        "UNWIND $term_ids AS tid\n"
        f"OPTIONAL MATCH (t {{id: tid}}) WHERE {label_guard}\n"
        "WITH tid, t\n"
        # Mixed-ontology batch, so no per-ontology `_term_name_cypher`: the
        # coalesce falls back to `name` on every label without display_name.
        f"OPTIONAL MATCH (t)-[:{hier_union}]->(p)\n"
        "WITH tid, t, p ORDER BY p.id\n"
        "WITH tid, t,\n"
        "     [x IN collect(DISTINCT CASE WHEN p IS NULL THEN null\n"
        "         ELSE {id: p.id, name: coalesce(p.display_name, p.name), level: p.level} END)\n"
        "      WHERE x IS NOT NULL] AS parents\n"
        f"OPTIONAL MATCH (t)<-[:{hier_union}]-(c)\n"
        "WITH tid, t, parents, c ORDER BY c.id\n"
        "WITH tid, t, parents, count(DISTINCT c) AS children_total,\n"
        "     [x IN collect(DISTINCT CASE WHEN c IS NULL THEN null\n"
        "         ELSE {id: c.id, name: coalesce(c.display_name, c.name), level: c.level} END)\n"
        "      WHERE x IS NOT NULL][0..50] AS children\n"
        + bridge_block
        + gene_block
        + "RETURN tid AS term_id, t IS NULL AS not_found, labels(t) AS labels,\n"
        "       coalesce(t.display_name, t.name) AS name, t.description AS description,\n"
        "       t.level AS level, t.level_kind AS level_kind,\n"
        "       CASE WHEN t IS NULL THEN null\n"
        "            ELSE coalesce(t.is_uninformative, '') <> 'true' END AS is_informative,\n"
        "       t.gene_count AS gene_count, t.organism_count AS organism_count,\n"
        "       t.direct_gene_count AS direct_gene_count"
        + compact_cols
        + ",\n       parents, children_total, children, links_total, links_out"
        + gene_cols
        + verbose_cols
        + "\nORDER BY apoc.coll.indexOf($term_ids, tid)"
    )
    return cypher, params


# --- genes_by_ontology aggregate trust rollups (spec §13 i) ------------------

def build_genes_by_ontology_trust_rollups(
    *,
    ontology: str,
    organism: str | list[str] | None,
    level: int | None = None,
    term_ids: list[str] | None = None,
    min_gene_set_size: int = 5,
    max_gene_set_size: int | None = 500,
    tree: str | None = None,
    informative_only: bool = False,
    sources: list[str] | None = None,
    evidence: list[str] | None = None,
    max_tier: int | None = None,
    min_evidence_score: float | None = None,
    call_class: list[str] | None = None,
    tcdb_call: list[str] | None = None,
    interpro_type: str | None = None,
    module_type: str | None = None,
    include_weak_tcdb_hits: bool = False,
    buckets: list[dict] | None = None,
) -> tuple[str, dict]:
    """Aggregate-only full-match trust projection for genes_by_ontology.

    Same MATCH stage, filters and one-edge-per-(gene, term) pick as
    `build_genes_by_ontology_detail`, but the tail is a single aggregation
    over the (gene, term) edges — no per-row id / locus_tag, no pagination —
    so the envelope rollups describe the whole match without a second row
    scan (spec §13 i).

    `organism` is a str, a list (`$orgs`) or None (all organisms); see
    `_genes_by_ontology_match_stage`.

    Hierarchical (best-edge) ontologies (2d.4 C5) read the edges the head
    already bound: `WITH DISTINCT t, g, r, leaf`, then one edge map per
    (gene, term) with exactly the rebind's entries and rank keys (`r` /
    `leaf` in place of `r2` / `l2`), so no gene list is collected and no
    hierarchy is re-walked. Size bounds act through `buckets` (Query A's
    surviving `[{organism_name, term_id}]`), passed as the `$bucket_set` map
    `{"<org>|<term_id>": true}`, only when the bounds are active
    (`min_gene_set_size > 1` or `max_gene_set_size` set). Bounds active with
    `buckets=None` falls back to the head's own size collapse and the
    re-walk rebind (correct, but slow and memory-heavy across organisms).
    Flat ontologies keep the head's size collapse and their direct
    `OPTIONAL MATCH`.

    Rollups follow the api's row-derived shapes: `by_evidence`
    [{evidence, count}], `by_tier` [{tier, count}] with a string `'null'`
    bucket for tier-less edges, `by_sources` [{source, count}] (one count per
    source membership), `by_call_class` [{call_class, count}] (MEROPS),
    `evidence_score_stats` {min, median, max, n_null}. An axis the ontology
    does not carry yields `[]` / null stats with `n_null = 0`. Rollup lists
    are sorted count DESC in Cypher (`apoc.coll.sortMulti`); `total_rows` is
    the full (gene, term) row count the per-row warnings are phrased against.

    RETURN keys: total_rows, by_evidence, by_tier, by_sources,
    by_call_class, by_tcdb_call (TCDB; `[]` elsewhere), evidence_score_stats.
    """
    if level is None and not term_ids:
        raise ValueError(
            "At least one of `level` or `term_ids` must be provided."
        )
    if max_gene_set_size is not None and max_gene_set_size < min_gene_set_size:
        raise ValueError(
            "max_gene_set_size must be >= min_gene_set_size."
        )

    cfg = ONTOLOGY_CONFIG[ontology]
    trust = cfg.get("trust") or {}
    compact_edge = cfg.get("compact_edge") or {}
    has_edge_cols = bool(
        ontology_row_columns(ontology, False, force_trust_axes=True)
    )
    bounds_active = min_gene_set_size > 1 or max_gene_set_size is not None
    best_edge = _uses_best_edge_rebind(ontology, False, force_trust_axes=True)
    head_edges = best_edge and (buckets is not None or not bounds_active)

    head, params = _genes_by_ontology_match_stage(
        ontology=ontology, level=level, term_ids=term_ids, organisms=organism,
        tree=tree, informative_only=informative_only,
        sources=sources, evidence=evidence, max_tier=max_tier,
        min_evidence_score=min_evidence_score, call_class=call_class, tcdb_call=tcdb_call,
        interpro_type=interpro_type,
        module_type=module_type,
        include_weak_tcdb_hits=include_weak_tcdb_hits,
        collapse=not head_edges, carry_edges=head_edges,
    )

    if head_edges:
        # C5: the head already filtered r by trust / gate / organism, so its
        # (g, r, leaf) bindings are exactly the edges the re-walk rebind
        # would enumerate for (t, g).
        edge_map, sort_list = _best_edge_map_and_sort(
            ontology, False, rel_var="r", leaf_var="leaf",
            force_trust_axes=True, include_weak=include_weak_tcdb_hits,
        )
        bucket_where = ""
        if bounds_active:
            bucket_where = "WHERE $bucket_set[g.organism_name + '|' + t.id]\n"
            params["bucket_set"] = {
                f"{b['organism_name']}|{b['term_id']}": True for b in buckets
            }
        edge_rebind = (
            "WITH DISTINCT t, g, r, leaf\n"
            f"{bucket_where}"
            f"WITH t, g, collect({edge_map}) AS edges\n"
            f"WITH t, g, head(apoc.coll.sortMulti(edges, {sort_list})) AS r\n"
        )
    else:
        params["min_gene_set_size"] = min_gene_set_size
        params["max_gene_set_size"] = max_gene_set_size
        if best_edge:
            rebind_trust, _ = build_trust_filter_clause(
                ontology, sources=sources, evidence=evidence, max_tier=max_tier,
                min_evidence_score=min_evidence_score, call_class=call_class, tcdb_call=tcdb_call,
                rel_var="r2",
            )
            rebind = _best_edge_rebind_cypher(
                ontology, False, trust_frag=rebind_trust, force_trust_axes=True,
                include_weak=include_weak_tcdb_hits,
            )
        elif has_edge_cols:
            rebind = f"OPTIONAL MATCH (g)-[r:{cfg['gene_rel']}]->(t)\n"
        else:
            rebind = ""
        edge_rebind = f"UNWIND term_genes AS g\n{rebind}"

    def _freq(values: str, key: str) -> str:
        return (
            f"[x IN apoc.coll.sortMulti(apoc.coll.frequencies({values}), "
            f"['count']) | {{{key}: x.item, count: x.count}}]"
        )

    agg_parts = ["count(*) AS total_rows"]
    ret_parts = ["total_rows"]

    if "evidence" in trust:
        prop = _safe_identifier(trust["evidence"], "trust property")
        agg_parts.append(f"collect(r.{prop}) AS evidence_values")
        ret_parts.append(_freq("evidence_values", "evidence") + " AS by_evidence")
    else:
        ret_parts.append("[] AS by_evidence")

    if "tier" in trust:
        prop = _safe_identifier(trust["tier"], "trust property")
        agg_parts.append(
            f"collect(CASE WHEN r.{prop} IS NULL THEN 'null' ELSE r.{prop} END)"
            " AS tier_values"
        )
        ret_parts.append(_freq("tier_values", "tier") + " AS by_tier")
    else:
        ret_parts.append("[] AS by_tier")

    if "sources" in trust:
        prop = _safe_identifier(trust["sources"], "trust property")
        agg_parts.append(
            f"apoc.coll.flatten(collect(coalesce(r.{prop}, []))) AS source_values"
        )
        ret_parts.append(_freq("source_values", "source") + " AS by_sources")
    else:
        ret_parts.append("[] AS by_sources")

    if "call_class" in compact_edge:
        prop = _safe_identifier(
            compact_edge["call_class"]["prop"], "compact_edge property"
        )
        agg_parts.append(f"collect(r.{prop}) AS call_class_values")
        ret_parts.append(
            _freq("call_class_values", "call_class") + " AS by_call_class"
        )
    else:
        ret_parts.append("[] AS by_call_class")

    if "tcdb_call" in compact_edge:
        prop = _safe_identifier(
            compact_edge["tcdb_call"]["prop"], "compact_edge property"
        )
        agg_parts.append(f"collect(r.{prop}) AS tcdb_call_values")
        ret_parts.append(
            _freq("tcdb_call_values", "tcdb_call") + " AS by_tcdb_call"
        )
    else:
        ret_parts.append("[] AS by_tcdb_call")

    if cfg.get("gate") and "evidence_score" not in trust:
        # TCDB retired its evidence_score axis (G3): no stats key at all —
        # the api reads the absent key as `evidence_score_stats = None`.
        pass
    elif "evidence_score" in trust:
        prop = _safe_identifier(trust["evidence_score"], "trust property")
        agg_parts.extend([
            f"min(r.{prop}) AS score_min",
            f"percentileCont(r.{prop}, 0.5) AS score_median",
            f"max(r.{prop}) AS score_max",
            f"sum(CASE WHEN r.{prop} IS NULL THEN 1 ELSE 0 END) AS score_n_null",
        ])
        ret_parts.append(
            "{min: score_min, median: score_median, max: score_max,"
            " n_null: score_n_null} AS evidence_score_stats"
        )
    else:
        ret_parts.append(
            "{min: null, median: null, max: null, n_null: 0}"
            " AS evidence_score_stats"
        )

    cypher = (
        f"{head}\n"
        f"{edge_rebind}"
        "WITH " + ",\n     ".join(agg_parts) + "\n"
        "RETURN " + ",\n       ".join(ret_parts)
    )
    return cypher, params


def build_genes_by_ontology_per_term(
    *,
    ontology: str,
    organism: str | list[str] | None,
    level: int | None = None,
    term_ids: list[str] | None = None,
    min_gene_set_size: int = 5,
    max_gene_set_size: int | None = 500,
    tree: str | None = None,
    informative_only: bool = False,
    sources: list[str] | None = None,
    evidence: list[str] | None = None,
    max_tier: int | None = None,
    min_evidence_score: float | None = None,
    call_class: list[str] | None = None,
    tcdb_call: list[str] | None = None,
    interpro_type: str | None = None,
    module_type: str | None = None,
    include_weak_tcdb_hits: bool = False,
) -> tuple[str, dict]:
    """Per-bucket aggregate (Query A). One row per surviving (organism, term).

    `organism` is a str, a list (`$orgs`) or None (all organisms); see
    `_genes_by_ontology_match_stage`. Size bounds apply per bucket (2d.4 C2).
    Feeds summary fields such as `top_terms`, `by_level.n_terms`,
    `by_level.row_count`, `n_best_effort_terms`, `filtered_out` detection —
    the api sums buckets per term — and the detail page planner.

    Mode 1: term_ids only — walk DOWN.
    Mode 2: level only — walk UP, filter on level.
    Mode 3: level + term_ids — walk UP, filter on level AND input_tids.

    Trust filters and facets thread through `_genes_by_ontology_match_stage`,
    so the per-bucket sizes here match the detail rows for the same filters.

    RETURN keys: organism_name, term_id, term_name, level, tree, tree_code,
    best_effort, n_genes, cat_freqs, is_informative.
    ORDER BY organism_name, term_id.
    """
    head, params = _genes_by_ontology_match_stage(
        ontology=ontology, level=level, term_ids=term_ids, organisms=organism,
        tree=tree, informative_only=informative_only,
        sources=sources, evidence=evidence, max_tier=max_tier,
        min_evidence_score=min_evidence_score, call_class=call_class, tcdb_call=tcdb_call,
        interpro_type=interpro_type,
        module_type=module_type,
        include_weak_tcdb_hits=include_weak_tcdb_hits,
    )
    params["min_gene_set_size"] = min_gene_set_size
    params["max_gene_set_size"] = max_gene_set_size

    tail = (
        "UNWIND term_genes AS g\n"
        "WITH t, org, collect({lt: g.locus_tag, "
        "cat: coalesce(g.gene_category, 'Unknown')}) AS gene_rows\n"
        "RETURN org AS organism_name,\n"
        f"       t.id AS term_id, {_term_name_cypher(ONTOLOGY_CONFIG[ontology])} AS term_name,"
        " t.level AS level,\n"
        "       t.tree AS tree, t.tree_code AS tree_code,\n"
        "       t.level_is_best_effort IS NOT NULL AS best_effort,\n"
        "       size(gene_rows) AS n_genes,\n"
        "       apoc.coll.frequencies("
        "[r IN gene_rows | r.cat]) AS cat_freqs,\n"
        "       coalesce(t.is_uninformative, '') <> 'true' AS is_informative\n"
        "ORDER BY organism_name, term_id"
    )
    return f"{head}\n{tail}", params


def build_genes_by_ontology_per_gene(
    *,
    ontology: str,
    organism: str | list[str] | None,
    level: int | None = None,
    term_ids: list[str] | None = None,
    min_gene_set_size: int = 5,
    max_gene_set_size: int | None = 500,
    tree: str | None = None,
    informative_only: bool = False,
    sources: list[str] | None = None,
    evidence: list[str] | None = None,
    max_tier: int | None = None,
    min_evidence_score: float | None = None,
    call_class: list[str] | None = None,
    tcdb_call: list[str] | None = None,
    interpro_type: str | None = None,
    module_type: str | None = None,
    include_weak_tcdb_hits: bool = False,
) -> tuple[str, dict]:
    """Per-gene aggregate. One row per surviving gene.

    RETURN keys: locus_tag, organism_name, gene_category, n_terms,
    levels_hit. `levels_hit` is the distinct set of term levels each gene was
    reached via — used by L2 to compute by_level.n_genes via set-union;
    `organism_name` feeds `by_organism.gene_count` (2d.4 C4).

    `organism` is a str, a list (`$orgs`) or None (all organisms); see
    `_genes_by_ontology_match_stage`.

    Per-gene rows do not carry per-term flags; `informative_only` threads
    through the helper so only informative terms count toward each gene's
    aggregate, but `is_informative` is NOT a row column here. Trust filters
    and facets thread through the same helper — a gene only counts through
    edges that survive them.
    """
    head, params = _genes_by_ontology_match_stage(
        ontology=ontology, level=level, term_ids=term_ids, organisms=organism,
        tree=tree, informative_only=informative_only,
        sources=sources, evidence=evidence, max_tier=max_tier,
        min_evidence_score=min_evidence_score, call_class=call_class, tcdb_call=tcdb_call,
        interpro_type=interpro_type,
        module_type=module_type,
        include_weak_tcdb_hits=include_weak_tcdb_hits,
    )
    params["min_gene_set_size"] = min_gene_set_size
    params["max_gene_set_size"] = max_gene_set_size
    tail = (
        "UNWIND term_genes AS g\n"
        "WITH g, collect(DISTINCT t.id) AS gene_terms, "
        "collect(DISTINCT t.level) AS gene_levels\n"
        "RETURN g.locus_tag AS locus_tag,\n"
        "       g.organism_name AS organism_name,\n"
        "       coalesce(g.gene_category, 'Unknown') AS gene_category,\n"
        "       size(gene_terms) AS n_terms,\n"
        "       gene_levels AS levels_hit\n"
        "ORDER BY g.locus_tag"
    )
    return f"{head}\n{tail}", params


def build_gene_set_members(
    *,
    locus_tags: list[str],
    organism_name: str,
) -> tuple[str, dict]:
    """Build identity lookup for gene_set_enrichment's input set members.

    One row per input locus tag that exists in `organism_name`; tags not
    returned are reported by the caller as `not_found_genes`.

    RETURN keys: locus_tag, gene_name, product.
    """
    cypher = (
        "MATCH (g:Gene {organism_name: $organism_name})\n"
        "WHERE g.locus_tag IN $locus_tags\n"
        "RETURN g.locus_tag AS locus_tag,\n"
        "       g.gene_name AS gene_name,\n"
        "       g.product AS product\n"
        "ORDER BY locus_tag"
    )
    return cypher, {"locus_tags": locus_tags, "organism_name": organism_name}


def _gene_ontology_terms_leaf_filter(
    cfg: dict, *, include_weak_tcdb_hits: bool = False,
) -> str:
    """Return a WHERE clause pinning leaf mode to most-specific rows, or "".

    The *transitive* leaf filter (spec §7.3) — `NOT EXISTS { (g)-[:gene_rel]->
    (child)-[:is_a*1..]->(t) }`. `*1..` (was a single hop) so an annotation two
    or more levels below `t` also supersedes it. Meaningful only when genes
    can be annotated to both a child and its ancestor within the same label,
    so skipped for flat ontologies (cog_category, ncbifam, psortb),
    cross-label hierarchies (pfam: Pfam→PfamClan) and bridges (brite).

    A gated ontology (TCDB, G1) gates the descendant probe: a leaf is a
    gate-passing target minus any ancestor of another gate-passing target of
    the same gene — the set `Gene.tcdb_assignment_count` counts. With
    `include_weak_tcdb_hits` (G4) the default branch stays and a second
    branch adds below-gate targets that are neither a gate-passing target
    nor an ancestor of one (a weak call above a gated row adds nothing).
    The caller binds `r` (the gene→term edge) for the weak branch.

    For KEGG, gene→KeggTerm edges only terminate at ko leaves (enforced by
    graph structure), so the NOT EXISTS clause is a no-op but still emitted
    — the query optimizer handles it cheaply.
    """
    hierarchy_rels = cfg["hierarchy_rels"]
    if (
        not hierarchy_rels
        or cfg.get("parent_label")
        or cfg.get("bridge")
    ):
        return ""
    gene_rel = cfg["gene_rel"]
    label = cfg["label"]
    hierarchy = "|".join(hierarchy_rels)
    gate = cfg.get("gate")
    if not gate:
        return (
            "WHERE NOT EXISTS {\n"
            f"  MATCH (g)-[:{gene_rel}]->(child:{label})\n"
            f"        -[:{hierarchy}*1..]->(t)\n"
            "}\n"
        )
    child_gate = _gate_pass_predicate(gate, "r2")
    gated_branch = (
        "NOT EXISTS {\n"
        f"  MATCH (g)-[r2:{gene_rel}]->(child:{label})\n"
        f"        -[:{hierarchy}*1..]->(t)\n"
        f"  WHERE {child_gate}\n"
        "}"
    )
    if not include_weak_tcdb_hits:
        return f"WHERE {gated_branch}\n"
    row_gate = _gate_pass_predicate(gate, "r")
    weak_branch = (
        "NOT EXISTS {\n"
        f"  MATCH (g)-[r2:{gene_rel}]->(child:{label})\n"
        f"  WHERE {child_gate}\n"
        f"    AND (child = t OR (child)-[:{hierarchy}*1..]->(t))\n"
        "}"
    )
    return (
        f"WHERE (({row_gate} AND {gated_branch})\n"
        f"   OR (NOT ({row_gate}) AND {weak_branch}))\n"
    )


def _gene_ontology_terms_leaf_collapse(
    cfg: dict, *, include_weak_tcdb_hits: bool = False,
) -> str:
    """One row per (gene, term) in leaf mode for a `rank_order` ontology.

    TCDB carries one edge per (gene, node, tcdb_call), so a leaf (gene, term)
    pair can hold up to three edges; the G2 representative edge (call-kind
    precedence, then `then` DESC) is rebound as `r`. With the weak switch,
    gate-passing edges sort first so default rows keep their edge. "" for
    every other ontology.
    """
    rank_order = cfg.get("rank_order")
    if not rank_order:
        return ""
    then = _safe_identifier(rank_order["then"], "rank_order property")
    keys: list[str] = []
    gate = cfg.get("gate")
    if gate and include_weak_tcdb_hits:
        keys.append(
            f"CASE WHEN {_gate_pass_predicate(gate, 'r')} THEN 1 ELSE 0 END DESC"
        )
    keys.append(f"{_rank_order_case(rank_order, 'r')} DESC")
    keys.append(f"coalesce(r.{then}, -1.0) DESC")
    return (
        "WITH g, t, r ORDER BY " + ", ".join(keys) + "\n"
        "WITH g, t, head(collect(r)) AS r\n"
    )


def build_gene_ontology_terms_summary(
    *,
    locus_tags: list[str],
    ontology: str,
    organism_name: str | None = None,
    mode: str = "leaf",
    level: int | None = None,
    tree: str | None = None,
    informative_only: bool = False,
    sources: list[str] | None = None,
    evidence: list[str] | None = None,
    max_tier: int | None = None,
    min_evidence_score: float | None = None,
    call_class: list[str] | None = None,
    tcdb_call: list[str] | None = None,
    interpro_type: str | None = None,
    module_type: str | None = None,
    include_weak_tcdb_hits: bool = False,
) -> tuple[str, dict]:
    """Build summary for gene_ontology_terms for ONE ontology.

    Called once per ontology by api/ layer (which merges results
    and adds not_found, no_terms, totals).

    Trust filters bind on the gene→leaf relationship `r` before the hierarchy
    walk, so the summary counts and the detail rows describe the same filtered
    edge set (spec §7.1). Leaf mode honours the most-specific-attachment
    predicate (spec §7.3). TCDB is gated (G1) in both modes unless
    `include_weak_tcdb_hits` (G4; no-op for other ontologies), and its leaf
    terms are collected DISTINCT so a (gene, term) pair with several
    per-source edges counts once.

    RETURN keys: gene_count, term_count, by_term, gene_term_counts.
    gene_term_counts is [{locus_tag, term_count}] — has per-gene identity
    so api/ can merge across ontologies for cross-ontology stats.

    `organism_name` is optional: None = no organism scope (the
    `locus_tags` list bounds the query); a name adds
    `g.organism_name = $org`. `$org` is always set in params.
    """
    if ontology not in ONTOLOGY_CONFIG:
        raise ValueError(f"Invalid ontology '{ontology}'. Valid: {sorted(ONTOLOGY_CONFIG)}")
    if mode == "rollup" and level is None:
        raise ValueError("level is required when mode='rollup'")
    facet = _resolve_facet(
        ontology, tree=tree, interpro_type=interpro_type, module_type=module_type,
    )
    trust_frag, trust_params = build_trust_filter_clause(
        ontology, sources=sources, evidence=evidence, max_tier=max_tier,
        min_evidence_score=min_evidence_score, call_class=call_class, tcdb_call=tcdb_call,
    )
    cfg = ONTOLOGY_CONFIG[ontology]
    term_name = _term_name_cypher(cfg)
    gene_rel = cfg["gene_rel"]
    label = cfg["label"]

    params: dict = {"locus_tags": locus_tags, "org": organism_name}
    params.update(trust_params)
    trust_frag = _and_join(
        ontology_gate_clause(ontology, include_weak=include_weak_tcdb_hits),
        trust_frag,
    )
    trust_and = f" AND {trust_frag}" if trust_frag else ""

    bridge = cfg.get("bridge")

    if mode == "rollup":
        # --- rollup: walk leaf → ancestor at target level ---
        if bridge:
            bridge_edge = bridge["edge"]
            bridge_node = bridge["node_label"]
            bind = (
                f"MATCH (g:Gene)"
                f"-[r:{gene_rel}]->(ko:{bridge_node})"
                f"-[:{bridge_edge}]->(leaf:{label})\n"
                f"WHERE g.locus_tag IN $locus_tags AND ($org IS NULL OR g.organism_name = $org){trust_and}\n"
            )
            rel_union = "|".join(cfg["hierarchy_rels"])
            walk = (
                f"MATCH (leaf)-[:{rel_union}*0..]->(t:{label})\n"
                "WHERE t.level = $level\n"
            )
        elif not cfg["hierarchy_rels"]:
            # flat: leaf = term, walk is identity
            bind = (
                f"MATCH (g:Gene)"
                f"-[r:{gene_rel}]->(t:{label})\n"
                f"WHERE g.locus_tag IN $locus_tags AND ($org IS NULL OR g.organism_name = $org){trust_and}\n"
            )
            walk = "WITH g, t\nWHERE t.level = $level\n"
        elif ontology == "pfam":
            bind = (
                f"MATCH (g:Gene)"
                f"-[r:{gene_rel}]->(leaf:Pfam)\n"
                f"WHERE g.locus_tag IN $locus_tags AND ($org IS NULL OR g.organism_name = $org){trust_and}\n"
            )
            walk = (
                "MATCH (leaf)-[:Pfam_in_pfam_clan*0..1]->(t)\n"
                "WHERE (t:Pfam OR t:PfamClan) AND t.level = $level\n"
            )
        else:
            rel_union = "|".join(cfg["hierarchy_rels"])
            bind = (
                f"MATCH (g:Gene)"
                f"-[r:{gene_rel}]->(leaf:{label})\n"
                f"WHERE g.locus_tag IN $locus_tags AND ($org IS NULL OR g.organism_name = $org){trust_and}\n"
            )
            walk = (
                f"MATCH (leaf)-[:{rel_union}*0..]->(t:{label})\n"
                "WHERE t.level = $level\n"
            )
        params["level"] = level
        facet_filter = ""
        if facet is not None:
            facet_prop, facet_param, facet_value = facet
            facet_filter = f"AND t.{facet_prop} = ${facet_param}\n"
            params[facet_param] = facet_value
        informative_filter = (
            "AND coalesce(t.is_uninformative, '') <> 'true'\n"
            if informative_only else ""
        )
        cypher = (
            f"{bind}"
            f"{walk}"
            f"{facet_filter}"
            f"{informative_filter}"
            f"WITH g.locus_tag AS lt, collect(DISTINCT {{id: t.id, name: {term_name}, level: t.level, tree: t.tree, tree_code: t.tree_code}}) AS terms\n"
            "WITH collect({lt: lt, cnt: size(terms), terms: terms}) AS genes\n"
            "WITH genes,\n"
            "     apoc.coll.flatten([g IN genes | g.terms]) AS all_terms,\n"
            "     [g IN genes | {locus_tag: g.lt, term_count: g.cnt}] AS gene_term_counts\n"
            "UNWIND all_terms AS t\n"
            f"WITH genes, gene_term_counts, t.id AS tid, {term_name} AS tname, t.level AS tlevel, t.tree AS ttree, t.tree_code AS ttree_code, count(*) AS cnt\n"
            "WITH genes, gene_term_counts,\n"
            "     collect({term_id: tid, term_name: tname, level: tlevel, tree: ttree, tree_code: ttree_code, count: cnt}) AS by_term\n"
            "RETURN size(genes) AS gene_count,\n"
            "       size(apoc.coll.flatten([g IN genes | g.terms])) AS term_count,\n"
            "       by_term,\n"
            "       gene_term_counts"
        )
    else:
        # --- leaf mode ---
        leaf_filter = _gene_ontology_terms_leaf_filter(
            cfg, include_weak_tcdb_hits=include_weak_tcdb_hits,
        )

        if bridge:
            match_line = (
                f"MATCH (g:Gene)"
                f"-[r:{gene_rel}]->(:{bridge['node_label']})"
                f"-[:{bridge['edge']}]->(t:{label})\n"
                f"WHERE g.locus_tag IN $locus_tags AND ($org IS NULL OR g.organism_name = $org){trust_and}\n"
            )
        else:
            match_line = (
                f"MATCH (g:Gene)-[r:{gene_rel}]->(t:{label})\n"
                f"WHERE g.locus_tag IN $locus_tags AND ($org IS NULL OR g.organism_name = $org){trust_and}\n"
            )

        # Convert leaf_filter "WHERE NOT EXISTS ..." to "AND NOT EXISTS ..."
        if leaf_filter:
            leaf_filter = "AND " + leaf_filter.replace("WHERE ", "", 1)

        level_filter = ""
        if level is not None:
            level_filter = "AND t.level = $level\n"
            params["level"] = level
        facet_filter = ""
        if facet is not None:
            facet_prop, facet_param, facet_value = facet
            facet_filter = f"AND t.{facet_prop} = ${facet_param}\n"
            params[facet_param] = facet_value
        informative_filter = (
            "AND coalesce(t.is_uninformative, '') <> 'true'\n"
            if informative_only else ""
        )
        leaf_distinct = "DISTINCT " if cfg.get("rank_order") else ""

        cypher = (
            f"{match_line}"
            f"{leaf_filter}"
            f"{level_filter}"
            f"{facet_filter}"
            f"{informative_filter}"
            f"WITH g.locus_tag AS lt, collect({leaf_distinct}{{id: t.id, name: {term_name}, level: t.level, tree: t.tree, tree_code: t.tree_code}}) AS terms\n"
            "WITH collect({lt: lt, cnt: size(terms), terms: terms}) AS genes\n"
            "WITH genes,\n"
            "     apoc.coll.flatten([g IN genes | g.terms]) AS all_terms,\n"
            "     [g IN genes | {locus_tag: g.lt, term_count: g.cnt}] AS gene_term_counts\n"
            "UNWIND all_terms AS t\n"
            f"WITH genes, gene_term_counts, t.id AS tid, {term_name} AS tname, t.level AS tlevel, t.tree AS ttree, t.tree_code AS ttree_code, count(*) AS cnt\n"
            "WITH genes, gene_term_counts,\n"
            "     collect({term_id: tid, term_name: tname, level: tlevel, tree: ttree, tree_code: ttree_code, count: cnt}) AS by_term\n"
            "RETURN size(genes) AS gene_count,\n"
            "       size(apoc.coll.flatten([g IN genes | g.terms])) AS term_count,\n"
            "       by_term,\n"
            "       gene_term_counts"
        )
    return cypher, params


def build_gene_ontology_terms(
    *,
    locus_tags: list[str],
    ontology: str,
    organism_name: str | None = None,
    mode: str = "leaf",
    level: int | None = None,
    tree: str | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    informative_only: bool = False,
    sources: list[str] | None = None,
    evidence: list[str] | None = None,
    max_tier: int | None = None,
    min_evidence_score: float | None = None,
    call_class: list[str] | None = None,
    tcdb_call: list[str] | None = None,
    interpro_type: str | None = None,
    module_type: str | None = None,
    include_weak_tcdb_hits: bool = False,
) -> tuple[str, dict]:
    """Build detail Cypher for gene_ontology_terms for ONE ontology.

    Trust filters (`sources` / `evidence` / `max_tier` / `min_evidence_score` /
    `call_class`) bind on the gene→leaf relationship `r`; facets (`tree`,
    `interpro_type`) bind on `t`. In rollup mode a hierarchical ontology takes
    the one-edge-per-(gene, term) rebind (spec §7.2) so the trust columns come
    from the gene's best edge under `t` and no (gene, term) pair repeats. Leaf
    mode pins rows to the most specific attachment (spec §7.3).

    TCDB (G1-G4): every traversal keeps gate-passing edges
    (`tcdb_gate IN ['direct','annotated']`); leaf mode drops a gated target
    that is an ancestor of another gated target and collapses a (gene, term)
    pair's per-source edges onto the G2 representative edge; rows carry
    `tcdb_call`, `tcdb_gate` and `tcdb_calls` (lineage call kinds).
    `include_weak_tcdb_hits=True` only adds below-gate rows (no-op for other
    ontologies).

    `organism_name` is optional: None = no organism scope (the
    `locus_tags` list bounds the query); a name adds
    `g.organism_name = $org`. `$org` is always set in params.

    RETURN keys (compact): locus_tag, term_id, term_name, level, tree,
    tree_code, is_informative, plus the ontology's compact trust columns —
    `evidence`, and `interpro_type` / `call_class` where owned.
    RETURN keys (verbose): adds organism_name and the ontology's native
    detail. See `ontology_row_columns(ontology, verbose)` for the exact
    owned set. The remaining trust axes (`sources`, `evidence_score`,
    `tier`) are projected in BOTH modes (`force_trust_axes`) so the
    envelope rollups and the tier-null warning have rows to read; the api
    layer strips them back off compact rows.

    Called by api/ — which adds ontology_type column, strips the columns this
    ontology does not own, and merges across ontologies when ontology=None.
    """
    if ontology not in ONTOLOGY_CONFIG:
        raise ValueError(f"Invalid ontology '{ontology}'. Valid: {sorted(ONTOLOGY_CONFIG)}")
    if mode == "rollup" and level is None:
        raise ValueError("level is required when mode='rollup'")
    facet = _resolve_facet(
        ontology, tree=tree, interpro_type=interpro_type, module_type=module_type,
    )
    trust_frag, trust_params = build_trust_filter_clause(
        ontology, sources=sources, evidence=evidence, max_tier=max_tier,
        min_evidence_score=min_evidence_score, call_class=call_class, tcdb_call=tcdb_call,
    )
    cfg = ONTOLOGY_CONFIG[ontology]
    term_name = _term_name_cypher(cfg)
    gene_rel = cfg["gene_rel"]
    label = cfg["label"]

    params: dict = {"locus_tags": locus_tags, "org": organism_name}
    params.update(trust_params)
    trust_frag = _and_join(
        ontology_gate_clause(ontology, include_weak=include_weak_tcdb_hits),
        trust_frag,
    )
    trust_and = f" AND {trust_frag}" if trust_frag else ""

    verbose_cols = (
        ",\n       g.organism_name AS organism_name"
        if verbose else ""
    )
    edge_prop_cols = _ontology_row_return_cypher(
        ontology, verbose, force_trust_axes=True,
        include_weak=include_weak_tcdb_hits,
    )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    bridge = cfg.get("bridge")

    if mode == "rollup":
        # --- rollup: walk leaf → ancestor at target level ---
        params["level"] = level
        if bridge:
            bridge_edge = bridge["edge"]
            bridge_node = bridge["node_label"]
            bind = (
                f"MATCH (g:Gene)"
                f"-[r:{gene_rel}]->(ko:{bridge_node})"
                f"-[:{bridge_edge}]->(leaf:{label})\n"
                f"WHERE g.locus_tag IN $locus_tags AND ($org IS NULL OR g.organism_name = $org){trust_and}\n"
            )
            rel_union = "|".join(cfg["hierarchy_rels"])
            walk = (
                f"MATCH (leaf)-[:{rel_union}*0..]->(t:{label})\n"
                "WHERE t.level = $level\n"
            )
        elif not cfg["hierarchy_rels"]:
            # flat: leaf = term
            bind = (
                f"MATCH (g:Gene)"
                f"-[r:{gene_rel}]->(t:{label})\n"
                f"WHERE g.locus_tag IN $locus_tags AND ($org IS NULL OR g.organism_name = $org){trust_and}\n"
            )
            walk = "WITH g, t, r\nWHERE t.level = $level\n"
        elif ontology == "pfam":
            bind = (
                f"MATCH (g:Gene)"
                f"-[r:{gene_rel}]->(leaf:Pfam)\n"
                f"WHERE g.locus_tag IN $locus_tags AND ($org IS NULL OR g.organism_name = $org){trust_and}\n"
            )
            walk = (
                "MATCH (leaf)-[:Pfam_in_pfam_clan*0..1]->(t)\n"
                "WHERE (t:Pfam OR t:PfamClan) AND t.level = $level\n"
            )
        else:
            rel_union = "|".join(cfg["hierarchy_rels"])
            bind = (
                f"MATCH (g:Gene)"
                f"-[r:{gene_rel}]->(leaf:{label})\n"
                f"WHERE g.locus_tag IN $locus_tags AND ($org IS NULL OR g.organism_name = $org){trust_and}\n"
            )
            walk = (
                f"MATCH (leaf)-[:{rel_union}*0..]->(t:{label})\n"
                "WHERE t.level = $level\n"
            )
        facet_filter = ""
        if facet is not None:
            facet_prop, facet_param, facet_value = facet
            facet_filter = f"AND t.{facet_prop} = ${facet_param}\n"
            params[facet_param] = facet_value
        informative_filter = (
            "AND coalesce(t.is_uninformative, '') <> 'true'\n"
            if informative_only else ""
        )
        # One edge per (gene, term): on a hierarchical rollup `t` is an
        # ancestor several gene edges can reach, so keep the best one
        # (spec section 7.2) instead of emitting one row per edge.
        if _uses_best_edge_rebind(ontology, verbose, force_trust_axes=True):
            rebind_trust, _ = build_trust_filter_clause(
                ontology, sources=sources, evidence=evidence,
                max_tier=max_tier, min_evidence_score=min_evidence_score,
                call_class=call_class, tcdb_call=tcdb_call, rel_var="r2",
            )
            rebind = _best_edge_rebind_cypher(
                ontology, verbose, trust_frag=rebind_trust,
                force_trust_axes=True, include_weak=include_weak_tcdb_hits,
            )
            row_head = "RETURN g.locus_tag AS locus_tag, t.id AS term_id,\n"
        else:
            rebind = ""
            row_head = (
                "RETURN DISTINCT g.locus_tag AS locus_tag, t.id AS term_id,\n"
            )
        cypher = (
            f"{bind}"
            f"{walk}"
            f"{facet_filter}"
            f"{informative_filter}"
            f"{rebind}"
            f"{row_head}"
            f"       {term_name} AS term_name, t.level AS level, t.tree AS tree, t.tree_code AS tree_code,\n"
            f"       coalesce(t.is_uninformative, '') <> 'true' AS is_informative{verbose_cols}{edge_prop_cols}\n"
            f"ORDER BY g.locus_tag, t.id{skip_clause}{limit_clause}"
        )
    else:
        # --- leaf mode ---
        leaf_filter = _gene_ontology_terms_leaf_filter(
            cfg, include_weak_tcdb_hits=include_weak_tcdb_hits,
        )
        leaf_collapse = _gene_ontology_terms_leaf_collapse(
            cfg, include_weak_tcdb_hits=include_weak_tcdb_hits,
        )

        if bridge:
            match_line = (
                f"MATCH (g:Gene)"
                f"-[r:{gene_rel}]->(:{bridge['node_label']})"
                f"-[:{bridge['edge']}]->(t:{label})\n"
                f"WHERE g.locus_tag IN $locus_tags AND ($org IS NULL OR g.organism_name = $org){trust_and}\n"
            )
        else:
            match_line = (
                f"MATCH (g:Gene)-[r:{gene_rel}]->(t:{label})\n"
                f"WHERE g.locus_tag IN $locus_tags AND ($org IS NULL OR g.organism_name = $org){trust_and}\n"
            )

        # Convert leaf_filter "WHERE NOT EXISTS ..." to "AND NOT EXISTS ..."
        if leaf_filter:
            leaf_filter = "AND " + leaf_filter.replace("WHERE ", "", 1)

        level_filter = ""
        if level is not None:
            level_filter = "AND t.level = $level\n"
            params["level"] = level
        facet_filter = ""
        if facet is not None:
            facet_prop, facet_param, facet_value = facet
            facet_filter = f"AND t.{facet_prop} = ${facet_param}\n"
            params[facet_param] = facet_value
        informative_filter = (
            "AND coalesce(t.is_uninformative, '') <> 'true'\n"
            if informative_only else ""
        )

        cypher = (
            f"{match_line}"
            f"{leaf_filter}"
            f"{level_filter}"
            f"{facet_filter}"
            f"{informative_filter}"
            f"{leaf_collapse}"
            "RETURN g.locus_tag AS locus_tag, t.id AS term_id,\n"
            f"       {term_name} AS term_name, t.level AS level, t.tree AS tree, t.tree_code AS tree_code,\n"
            f"       coalesce(t.is_uninformative, '') <> 'true' AS is_informative{verbose_cols}{edge_prop_cols}\n"
            f"ORDER BY g.locus_tag, t.id{skip_clause}{limit_clause}"
        )
    return cypher, params


def build_gene_existence_check(
    *, locus_tags: list[str],
) -> tuple[str, dict]:
    """Build query to check which locus_tags exist in the KG.

    RETURN keys: lt, found, organism_name (null when not found).
    """
    cypher = (
        "UNWIND $locus_tags AS lt\n"
        "OPTIONAL MATCH (g:Gene {locus_tag: lt})\n"
        "RETURN lt, g IS NOT NULL AS found, g.organism_name AS organism_name"
    )
    return cypher, {"locus_tags": locus_tags}


def build_locus_tag_case_matches(
    *, not_found: list[str],
) -> tuple[str, dict]:
    """Find genes whose locus_tag differs only by case from a not_found tag.

    No uppercase normalisation of locus_tags: real `Gene.locus_tag` values
    are case-mixed KG-wide (e.g. 'A9601_pseudoVIMSS1362517'), so this is
    advisory-only — one extra lookup over the not_found batch, never a
    silent rewrite of the input.

    RETURN keys: locus_tag (the existing, correctly-cased tag).
    """
    cypher = (
        "MATCH (g:Gene) WHERE toUpper(g.locus_tag) IN $upper "
        "RETURN g.locus_tag AS locus_tag"
    )
    return cypher, {"upper": [t.upper() for t in not_found]}


# ---------------------------------------------------------------------------
# gene_aa_sequence
# ---------------------------------------------------------------------------


def build_gene_aa_sequence(
    *,
    locus_tags: list[str],
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail query for gene_aa_sequence (amino-acid export).

    Only genes with a non-null `sequence` are returned. Pagination is
    pushed into Cypher (`SKIP $offset LIMIT $limit`) so sequences for
    off-page rows are never transferred.

    RETURN keys: locus_tag, organism_name, gene_name, product, protein_id,
    sequence_length, sequence.
    """
    cypher = (
        "MATCH (g:Gene)\n"
        "WHERE g.locus_tag IN $locus_tags AND g.sequence IS NOT NULL\n"
        "RETURN g.locus_tag AS locus_tag,\n"
        "       g.organism_name AS organism_name,\n"
        "       g.gene_name AS gene_name,\n"
        "       g.product AS product,\n"
        "       g.protein_id AS protein_id,\n"
        "       size(g.sequence) AS sequence_length,\n"
        "       g.sequence AS sequence\n"
        "ORDER BY g.organism_name, g.locus_tag"
    )
    params: dict = {"locus_tags": locus_tags}
    if offset:
        cypher += "\nSKIP $offset"
        params["offset"] = offset
    if limit is not None:
        cypher += "\nLIMIT $limit"
        params["limit"] = limit
    return cypher, params


def build_gene_aa_sequence_summary(
    *,
    locus_tags: list[str],
) -> tuple[str, dict]:
    """Build single-row aggregate summary for gene_aa_sequence.

    Stats are computed in Cypher (no sequences transferred). `ORDER BY`
    precedes `collect()` so `matched_tags` is deterministic for snapshots.

    RETURN keys: total_matching, matched_tags, by_organism, len_min,
    len_max, len_mean, len_pcts.
    """
    cypher = (
        "MATCH (g:Gene)\n"
        "WHERE g.locus_tag IN $locus_tags AND g.sequence IS NOT NULL\n"
        "WITH g ORDER BY g.organism_name, g.locus_tag\n"
        "WITH g.organism_name AS org, size(g.sequence) AS len, g.locus_tag AS lt\n"
        "WITH collect(lt) AS matched_tags, collect(org) AS orgs, count(*) AS total_matching,\n"
        "     min(len) AS len_min, max(len) AS len_max, avg(len) AS len_mean,\n"
        "     apoc.agg.percentiles(len, [0.25, 0.5, 0.75]) AS len_pcts\n"
        "RETURN total_matching,\n"
        "       matched_tags,\n"
        "       apoc.coll.frequencies(orgs) AS by_organism,\n"
        "       len_min, len_max, len_mean, len_pcts"
    )
    return cypher, {"locus_tags": locus_tags}


# ---------------------------------------------------------------------------
# gene_neighbors
# ---------------------------------------------------------------------------


def build_gene_neighbors(
    *,
    locus_tags: list[str],
    window: int = 5,
    max_bp_distance: int | None = None,
) -> tuple[str, dict]:
    """Build detail (bounded-window) query for gene_neighbors.

    Two correlated `CALL {}` subqueries each fetch the closest <= `$window`
    genes on the same contig/organism (upstream by descending start,
    downstream by ascending start). `collect()` is INSIDE each subquery so a
    contig-edge anchor (no upstream/downstream) yields an empty list rather
    than being dropped (5.15 has no OPTIONAL CALL). The `max_bp_distance`
    filter is appended as a Cypher WHERE on the computed `bp_gap` only when set.

    RETURN keys: anchor_locus_tag, neighbor_locus_tag, rank_offset, bp_gap,
    strand, same_strand, product, gene_name, gene_category.
    """
    bp_where = (
        "WHERE bp_gap <= $max_bp_distance\n"
        if max_bp_distance is not None
        else ""
    )
    cypher = (
        "UNWIND $locus_tags AS lt\n"
        "MATCH (a:Gene {locus_tag: lt})\n"
        "WHERE a.contig IS NOT NULL AND a.start IS NOT NULL\n"
        "CALL {\n"
        "  WITH a\n"
        "  MATCH (u:Gene)\n"
        "  WHERE u.organism_name = a.organism_name AND u.contig = a.contig"
        " AND u.start < a.start\n"
        "  WITH u ORDER BY u.start DESC LIMIT $window\n"
        "  RETURN collect(u) AS ups\n"
        "}\n"
        "CALL {\n"
        "  WITH a\n"
        "  MATCH (d:Gene)\n"
        "  WHERE d.organism_name = a.organism_name AND d.contig = a.contig"
        " AND d.start > a.start\n"
        "  WITH d ORDER BY d.start ASC LIMIT $window\n"
        "  RETURN collect(d) AS downs\n"
        "}\n"
        "WITH a, [i IN range(0, size(ups)-1)   | {nb: ups[i],   ro: -(i+1)}]\n"
        "      + [i IN range(0, size(downs)-1) | {nb: downs[i], ro:  (i+1)}] AS pairs\n"
        "UNWIND pairs AS p\n"
        "WITH a, p.nb AS nb, p.ro AS rank_offset,\n"
        "     CASE WHEN p.nb.end  < a.start THEN a.start  - p.nb.end  - 1\n"
        "          WHEN p.nb.start > a.end  THEN p.nb.start - a.end   - 1\n"
        "          ELSE 0 END AS bp_gap\n"
        f"{bp_where}"
        "RETURN a.locus_tag AS anchor_locus_tag,\n"
        "       nb.locus_tag AS neighbor_locus_tag,\n"
        "       rank_offset, bp_gap,\n"
        "       nb.strand AS strand,\n"
        "       (nb.strand = a.strand) AS same_strand,\n"
        "       nb.product AS product,\n"
        "       nb.gene_name AS gene_name,\n"
        "       nb.gene_category AS gene_category\n"
        "ORDER BY anchor_locus_tag, rank_offset"
    )
    params: dict = {"locus_tags": locus_tags, "window": window}
    if max_bp_distance is not None:
        params["max_bp_distance"] = max_bp_distance
    return cypher, params


def build_gene_neighbors_summary(
    *,
    locus_tags: list[str],
) -> tuple[str, dict]:
    """Build anchor-metadata query for gene_neighbors.

    `MATCH` (not `OPTIONAL MATCH`) → only existing anchors return rows;
    existence/`not_found` is handled by the reused `build_gene_existence_check`.
    API derives `not_matched` from `has_coords=false` rows and builds the
    `anchors` envelope blocks.

    RETURN keys: anchor_locus_tag, organism_name, contig, start, end, strand,
    product, has_coords.
    """
    cypher = (
        "UNWIND $locus_tags AS lt\n"
        "MATCH (a:Gene {locus_tag: lt})\n"
        "RETURN lt AS anchor_locus_tag,\n"
        "       a.organism_name AS organism_name,\n"
        "       a.contig AS contig, a.start AS start, a.end AS end,\n"
        "       a.strand AS strand, a.product AS product,\n"
        "       (a.contig IS NOT NULL AND a.start IS NOT NULL) AS has_coords\n"
        "ORDER BY anchor_locus_tag"
    )
    return cypher, {"locus_tags": locus_tags}


# ---------------------------------------------------------------------------
# Differential expression helpers
# ---------------------------------------------------------------------------


def _differential_expression_where(
    *,
    organism_names: list[str] | None = None,
    locus_tags: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
) -> tuple[list[str], dict]:
    """Build WHERE conditions + params shared by all de_by_gene builders.

    direction takes precedence over significant_only (direction implies
    significance). organism_names is the exact canonical-name list the
    api resolved (same as list_experiments). growth_phases filters on the edge-level r.growth_phase
    property (case-insensitive). treatment_type / background_factors filter
    on the experiment's array properties (same fragments as
    _list_experiments_where; case-insensitive, background_factors null-safe).
    exclude_low_signal drops edges the KG flagged with low_signal_reason
    (absent flag = passed or not assessed).
    """
    conditions: list[str] = []
    params: dict = {}
    if organism_names is not None:
        # Exact canonical names, pre-resolved by the api layer ([] → 0 rows).
        conditions.append("e.organism_name IN $organism_names")
        params["organism_names"] = organism_names
    if locus_tags:
        conditions.append("g.locus_tag IN $locus_tags")
        params["locus_tags"] = locus_tags
    if experiment_ids:
        conditions.append("e.id IN $experiment_ids")
        params["experiment_ids"] = experiment_ids
    if direction == "up":
        conditions.append("r.expression_status = 'significant_up'")
    elif direction == "down":
        conditions.append("r.expression_status = 'significant_down'")
    elif direction == "both":
        conditions.append(
            "r.expression_status IN ['significant_up', 'significant_down']"
        )
    elif significant_only:
        conditions.append("r.expression_status <> 'not_significant'")
    if growth_phases:
        conditions.append("toLower(r.growth_phase) IN $growth_phases")
        params["growth_phases"] = [gp.lower() for gp in growth_phases]
    if treatment_type:
        conditions.append(
            "ANY(t IN e.treatment_type WHERE toLower(t) IN $treatment_types)"
        )
        params["treatment_types"] = [t.lower() for t in treatment_type]
    if background_factors:
        conditions.append(
            "ANY(bf IN coalesce(e.background_factors, [])"
            " WHERE toLower(bf) IN $background_factors)"
        )
        params["background_factors"] = [bf.lower() for bf in background_factors]
    if exclude_low_signal:
        conditions.append("r.low_signal_reason IS NULL")
    return conditions, params


# ---------------------------------------------------------------------------
# Organism pre-validation builders (differential expression)
# ---------------------------------------------------------------------------


def build_resolve_organism_for_organism(
    *, organism: str,
) -> tuple[str, dict]:
    """Resolve an organism text to canonical organism names, exact name first.

    RETURN keys (always exactly one row — the candidates aggregate without a
    grouping key, so a no-match input still returns one row):

    - organisms (list[str], sorted): gene-bearing organisms at the best
      match tier; ``[]`` when nothing gene-bearing matches.
    - match_tier (int | null): the best tier reached by a gene-bearing
      organism (1 = exact, 2 = whole word, 3 = substring); null when none.
    - geneless_matches (list[str], sorted): gene-less taxa (coculture
      partners, treatment taxa, higher-rank nodes) the input matched at any
      tier — used for a clearer error; never resolved.

    Candidates are matched against ``[preferred_name] + name_synonyms``,
    lower-cased, input trimmed and lower-cased; only the best tier is kept:

    1. exact — the whole input equals a name or synonym
       ('Prochlorococcus PAC1' → PAC1 only, not EQPAC1);
    2. whole word — every input word equals a space-separated word of a
       name / synonym ('PAC1', 'AltDE', 'MED4');
    3. substring — every input word is a substring of a name / synonym
       ('9312' → MIT9312).

    ``OrganismTaxon.preferred_name`` equals ``Gene.organism_name``.
    Resolving an organism is a genomic-identity question, so only organisms
    with genes (``gene_count > 0``) resolve — never gated on expression
    experiments (genome-only and metabolomics-only strains still resolve).
    Synonyms count at every tier (HO-002: 'Meiothermus taiwanensis'
    resolves the 'Meiothermus ruber' genome strain).
    """
    cypher = (
        "MATCH (o:OrganismTaxon)\n"
        "WITH o, toLower(trim($organism)) AS ql,\n"
        "     [x IN split(toLower(trim($organism)), ' ') WHERE x <> ''] AS words,\n"
        "     [a IN [o.preferred_name] + coalesce(o.name_synonyms, []) | toLower(a)] AS aliases\n"
        "WITH o, CASE WHEN ql IN aliases THEN 1\n"
        "             WHEN ALL(w IN words WHERE ANY(a IN aliases WHERE w IN split(a, ' '))) THEN 2\n"
        "             WHEN ALL(w IN words WHERE ANY(a IN aliases WHERE a CONTAINS w)) THEN 3 END AS tier\n"
        "WITH collect(CASE WHEN tier IS NOT NULL\n"
        "                  THEN {n: o.preferred_name, t: tier, g: coalesce(o.gene_count, 0) > 0} END) AS cands\n"
        "WITH cands, reduce(b = null, c IN cands | CASE WHEN c.g AND (b IS NULL OR c.t < b) THEN c.t ELSE b END) AS best\n"
        "RETURN apoc.coll.sort([c IN cands WHERE c.g AND c.t = best | c.n]) AS organisms,\n"
        "       best AS match_tier,\n"
        "       apoc.coll.sort([c IN cands WHERE NOT c.g | c.n]) AS geneless_matches"
    )
    return cypher, {"organism": organism}


def build_resolve_organism_for_locus_tags(
    *, locus_tags: list[str],
) -> tuple[str, dict]:
    """Resolve distinct organism_name values for a list of locus_tags.

    RETURN keys: organisms (list[str]).
    """
    cypher = (
        "UNWIND $locus_tags AS lt\n"
        "MATCH (g:Gene {locus_tag: lt})\n"
        "RETURN collect(DISTINCT g.organism_name) AS organisms"
    )
    return cypher, {"locus_tags": locus_tags}


def build_resolve_organism_for_experiments(
    *, experiment_ids: list[str],
) -> tuple[str, dict]:
    """Resolve distinct organism_name values for a list of experiment IDs.

    RETURN keys: organisms (list[str]).
    """
    cypher = (
        "UNWIND $experiment_ids AS eid\n"
        "MATCH (e:Experiment {id: eid})\n"
        "RETURN collect(DISTINCT e.organism_name) AS organisms"
    )
    return cypher, {"experiment_ids": experiment_ids}


# ---------------------------------------------------------------------------
# Differential expression summary builders
# ---------------------------------------------------------------------------


def build_differential_expression_by_gene_summary_global(
    *,
    organism_names: list[str] | None = None,
    locus_tags: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
) -> tuple[str, dict]:
    """Global aggregate stats for differential_expression_by_gene.

    RETURN keys: total_matching, matching_genes, rows_by_status,
    rows_by_treatment_type, rows_by_background_factors,
    by_table_scope, rows_by_growth_phase, median_abs_log2fc, max_abs_log2fc,
    low_signal_row_count; + low_signal_excluded_count when exclude_low_signal.
    rows_by_status = apoc list [{item, count}] — api/ converts to dict.
    rows_by_treatment_type = apoc list [{item, count}] — api/ converts to dict.
    rows_by_background_factors = apoc list [{item, count}] — api/ converts to dict.
    by_table_scope = apoc list [{item, count}] — api/ converts to dict.
    rows_by_growth_phase = apoc list [{item, count}] — api/ converts to dict.
    low_signal_row_count = matching rows whose edge carries low_signal_reason
    (0 when exclude_low_signal drops them).
    low_signal_excluded_count (only when exclude_low_signal=True) = rows the
    other filters match that the low-signal exclusion dropped.
    """
    conditions, params = _differential_expression_where(
        organism_names=organism_names, locus_tags=locus_tags,
        experiment_ids=experiment_ids, direction=direction,
        significant_only=significant_only, growth_phases=growth_phases,
        treatment_type=treatment_type, background_factors=background_factors,
        exclude_low_signal=exclude_low_signal,
    )
    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""

    if exclude_low_signal:
        base_conditions, _ = _differential_expression_where(
            organism_names=organism_names, locus_tags=locus_tags,
            experiment_ids=experiment_ids, direction=direction,
            significant_only=significant_only, growth_phases=growth_phases,
            treatment_type=treatment_type,
            background_factors=background_factors,
        )
        excl_where = " AND ".join(
            base_conditions + ["r.low_signal_reason IS NOT NULL"])
        excluded_call = (
            "\nCALL {\n"
            "  MATCH (e:Experiment)-[r:Changes_expression_of]->(g:Gene)\n"
            f"  WHERE {excl_where}\n"
            "  RETURN count(*) AS low_signal_excluded_count\n"
            "}"
        )
        # Aggregate in a WITH (one row even on an empty match), then add
        # the uncorrelated excluded-count subquery.
        agg_kw = "WITH"
        excluded_tail = (
            f"{excluded_call}\n"
            "RETURN total_matching, matching_genes, rows_by_status,\n"
            "       rows_by_treatment_type, rows_by_background_factors,\n"
            "       by_table_scope, rows_by_growth_phase, median_abs_log2fc,\n"
            "       max_abs_log2fc, low_signal_row_count,\n"
            "       low_signal_excluded_count"
        )
    else:
        agg_kw = "RETURN"
        excluded_tail = ""

    cypher = (
        "MATCH (e:Experiment)-[r:Changes_expression_of]->(g:Gene)\n"
        f"{where_block}"
        f"{agg_kw} count(*) AS total_matching,\n"
        "       count(DISTINCT g.locus_tag) AS matching_genes,\n"
        "       apoc.coll.frequencies(collect(r.expression_status)) AS rows_by_status,\n"
        "       apoc.coll.frequencies(apoc.coll.flatten(collect(coalesce(e.treatment_type, [])))) AS rows_by_treatment_type,\n"
        "       apoc.coll.frequencies(apoc.coll.flatten(collect(coalesce(e.background_factors, [])))) AS rows_by_background_factors,\n"
        "       apoc.coll.frequencies(collect(e.table_scope)) AS by_table_scope,\n"
        "       apoc.coll.frequencies(collect(r.growth_phase)) AS rows_by_growth_phase,\n"
        "       percentileCont(\n"
        "           CASE WHEN r.expression_status <> 'not_significant'\n"
        "                THEN abs(r.log2_fold_change) ELSE null END, 0.5\n"
        "       ) AS median_abs_log2fc,\n"
        "       max(CASE WHEN r.expression_status <> 'not_significant'\n"
        "               THEN abs(r.log2_fold_change) END) AS max_abs_log2fc,\n"
        "       count(r.low_signal_reason) AS low_signal_row_count"
        f"{excluded_tail}"
    )
    return cypher, params


def build_differential_expression_by_gene_summary_by_experiment(
    *,
    organism_names: list[str] | None = None,
    locus_tags: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
) -> tuple[str, dict]:
    """Per-experiment breakdown with nested timepoints (single organism enforced).

    RETURN keys: organism_name, experiments.
    experiments: list of dicts, each with nested timepoints.
    rows_by_status at both experiment and timepoint level (APOC list format).
    is_time_course included per experiment so api/ can null-out timepoints.
    timepoints include growth_phase from the edge.
    Each experiment dict also carries control_timing and design_notes
    (sparse; null when absent — api/ drops the key), data_caveats and
    fold_change_provenance (lists; [] when none), and
    rows_by_significance_mark (APOC frequencies list of the edges'
    significance_mark values under the same filters; nulls drop out of
    collect, so [] on experiments without marks — api/ drops it). Per
    experiment only; timepoint maps carry no marks.
    """
    conditions, params = _differential_expression_where(
        organism_names=organism_names, locus_tags=locus_tags,
        experiment_ids=experiment_ids, direction=direction,
        significant_only=significant_only, growth_phases=growth_phases,
        treatment_type=treatment_type, background_factors=background_factors,
        exclude_low_signal=exclude_low_signal,
    )
    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""

    cypher = (
        "MATCH (e:Experiment)-[r:Changes_expression_of]->(g:Gene)\n"
        f"{where_block}"
        "WITH e, r.time_point AS tp, r.time_point_order AS tpo,"
        " r.time_point_hours AS tph, r.growth_phase AS gp,\n"
        "     collect(DISTINCT g.locus_tag) AS tp_genes,\n"
        "     collect(r.expression_status) AS tp_calls,\n"
        "     collect(r.significance_mark) AS tp_marks\n"
        "WITH e,\n"
        "     size(apoc.coll.toSet(apoc.coll.flatten(collect(tp_genes))))"
        " AS matching_genes,\n"
        "     apoc.coll.frequencies(apoc.coll.flatten(collect(tp_calls)))"
        " AS rows_by_status,\n"
        "     apoc.coll.frequencies(apoc.coll.flatten(collect(tp_marks)))"
        " AS rows_by_significance_mark,\n"
        "     collect({timepoint: tp, timepoint_hours: tph,"
        " timepoint_order: tpo, growth_phase: gp,\n"
        "              matching_genes: size(tp_genes),\n"
        "              rows_by_status: apoc.coll.frequencies(tp_calls)})"
        " AS timepoints\n"
        "WITH collect({experiment_id: e.id, experiment_name: e.name,\n"
        "              treatment_type: e.treatment_type,"
        " omics_type: e.omics_type,\n"
        "              background_factors: coalesce(e.background_factors, []),\n"
        "              coculture_partner: e.coculture_partner,\n"
        "              is_time_course: e.is_time_course,\n"
        "              table_scope: e.table_scope,\n"
        "              table_scope_detail: e.table_scope_detail,\n"
        "              control_timing: e.control_timing,\n"
        "              design_notes: e.design_notes,\n"
        "              data_caveats: coalesce(e.data_caveats, []),\n"
        "              fold_change_provenance:"
        " coalesce(e.fold_change_provenance, []),\n"
        "              matching_genes: matching_genes,\n"
        "              rows_by_status: rows_by_status,\n"
        "              rows_by_significance_mark: rows_by_significance_mark,\n"
        "              timepoints: timepoints}) AS experiments,\n"
        "     e.organism_name AS organism_name\n"
        "RETURN organism_name, experiments"
    )
    return cypher, params


def build_differential_expression_by_gene_summary_diagnostics(
    *,
    organism_names: list[str] | None = None,
    locus_tags: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
) -> tuple[str, dict]:
    """Top categories + batch diagnostics for differential_expression_by_gene.

    RETURN keys: top_categories, not_found, no_expression, filtered_out.
    not_found, no_expression, filtered_out are empty lists when locus_tags
    is None. Constructs different Cypher depending on whether locus_tags is
    provided.

    `no_expression` keeps its exact meaning — a gene has NO
    `Changes_expression_of` edge at all in the organism. `filtered_out`
    covers a gene that DOES have edges but none survive the active
    `direction` / `significant_only` / `growth_phases` /
    `treatment_type` / `background_factors` filters (e.g. a
    growth_phases vocabulary typo) — those genes must never land in
    `no_expression`; so does a gene whose edges all sit outside
    `experiment_ids`. The edge-existence check (`edge_count_any`) therefore
    applies only the organism; the edge_count check keeps the full filter
    set.
    """
    if locus_tags is None:
        # Simple: no batch diagnostics needed
        conditions, params = _differential_expression_where(
            organism_names=organism_names, locus_tags=None,
            experiment_ids=experiment_ids, direction=direction,
            significant_only=significant_only, growth_phases=growth_phases,
            treatment_type=treatment_type,
            background_factors=background_factors,
            exclude_low_signal=exclude_low_signal,
        )
        where_block = (
            "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""
        )
        # Intermediate `WITH collect(...) AS top_categories` (pure aggregation,
        # no grouping key) guarantees one row even when the MATCH is empty —
        # without it, RETURN with literal grouping keys (`[] AS not_found`)
        # collapses to zero rows when the experiment has no DE edges and
        # callers IndexError on diag_raw[0].
        cypher = (
            "MATCH (e:Experiment)-[r:Changes_expression_of]->(g:Gene)\n"
            f"{where_block}"
            "WITH g.gene_category AS category,\n"
            "     count(DISTINCT g.locus_tag) AS total_genes,\n"
            "     count(DISTINCT CASE WHEN r.expression_status <> 'not_significant'\n"
            "                         THEN g.locus_tag END) AS significant_genes\n"
            "ORDER BY significant_genes DESC\n"
            "WITH [c IN collect({category: category, total_genes: total_genes,\n"
            "                    significant_genes: significant_genes})\n"
            "      WHERE c.category IS NOT NULL][0..5]"
            " AS top_categories\n"
            "RETURN [] AS not_found, [] AS no_expression,"
            " [] AS filtered_out, top_categories"
        )
        return cypher, params

    # Batch diagnostics: UNWIND locus_tags for not_found/no_expression/filtered_out
    # Use where_block WITHOUT locus_tags condition (already applied via UNWIND)
    conditions_no_lt, params = _differential_expression_where(
        organism_names=organism_names, locus_tags=None,
        experiment_ids=experiment_ids, direction=direction,
        significant_only=significant_only, growth_phases=growth_phases,
        treatment_type=treatment_type, background_factors=background_factors,
        exclude_low_signal=exclude_low_signal,
    )
    params["locus_tags"] = locus_tags
    where_block_no_lt = (
        "\nWHERE " + " AND ".join(conditions_no_lt)
        if conditions_no_lt else ""
    )

    # Unfiltered edge-existence check: organism only, so an experiment_ids /
    # direction / significant_only / growth_phases / treatment_type /
    # background_factors mismatch never masquerades
    # as "no expression data at all" (see docstring).
    conditions_any, params_any = _differential_expression_where(
        organism_names=organism_names, locus_tags=None,
        experiment_ids=None, direction=None,
        significant_only=False, growth_phases=None,
    )
    params.update(params_any)
    where_block_any = (
        "\nWHERE " + " AND ".join(conditions_any)
        if conditions_any else ""
    )

    cypher = (
        "UNWIND $locus_tags AS lt\n"
        "OPTIONAL MATCH (g:Gene {locus_tag: lt})\n"
        "OPTIONAL MATCH (e:Experiment)-[r:Changes_expression_of]->(g)"
        f"{where_block_no_lt}\n"
        "WITH lt, g, count(r) AS edge_count\n"
        "OPTIONAL MATCH (e:Experiment)-[r:Changes_expression_of]->(g)"
        f"{where_block_any}\n"
        "WITH lt, g, edge_count, count(r) AS edge_count_any\n"
        "WITH collect(CASE WHEN g IS NULL THEN lt END)"
        " AS not_found_raw,\n"
        "     collect(CASE WHEN g IS NOT NULL AND edge_count_any = 0"
        " THEN lt END) AS no_expr_raw,\n"
        "     collect(CASE WHEN g IS NOT NULL AND edge_count_any > 0"
        " AND edge_count = 0 THEN lt END) AS filtered_out_raw,\n"
        "     collect(CASE WHEN g IS NOT NULL AND edge_count > 0"
        " THEN g  END) AS matched_genes\n"
        "UNWIND CASE WHEN size(matched_genes) > 0"
        " THEN matched_genes ELSE [null] END AS g\n"
        "OPTIONAL MATCH (e:Experiment)-[r:Changes_expression_of]->(g)"
        f"{where_block_no_lt}\n"
        "WITH [x IN not_found_raw WHERE x IS NOT NULL] AS not_found,\n"
        "     [x IN no_expr_raw  WHERE x IS NOT NULL] AS no_expression,\n"
        "     [x IN filtered_out_raw WHERE x IS NOT NULL] AS filtered_out,\n"
        "     g.gene_category AS category,\n"
        "     count(DISTINCT g.locus_tag) AS total_genes,\n"
        "     count(DISTINCT CASE WHEN r.expression_status <> 'not_significant'\n"
        "                         THEN g.locus_tag END) AS significant_genes\n"
        "ORDER BY significant_genes DESC\n"
        "RETURN not_found, no_expression, filtered_out,\n"
        "       [c IN collect({category: category, total_genes: total_genes,\n"
        "                      significant_genes: significant_genes})\n"
        "        WHERE c.category IS NOT NULL][0..5]"
        " AS top_categories"
    )
    return cypher, params


# ---------------------------------------------------------------------------
# Differential expression by gene — experiment diagnostics
# ---------------------------------------------------------------------------


def build_differential_expression_by_gene_experiment_diagnostics(
    *,
    experiment_ids: list[str],
    organism_names: list[str] | None = None,
    locus_tags: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
) -> tuple[str, dict]:
    """Validate experiment IDs against KG + expression edges for DE-by-gene.

    Mirrors `_build_de_by_ortholog_experiment_diagnostics` without the
    ortholog-group join. RETURN keys: not_found_experiments,
    not_matched_experiments. `not_matched` applies the other active
    filters (organism, locus_tags, direction, significant_only,
    growth_phases, treatment_type, background_factors) so it reflects
    "no DE edges satisfy the user's query on this experiment" rather
    than just "no edges at all".
    """
    # WHERE conditions WITHOUT experiment_ids filter (already via UNWIND)
    conditions_no_eid, params = _differential_expression_where(
        organism_names=organism_names, locus_tags=locus_tags,
        experiment_ids=None, direction=direction,
        significant_only=significant_only, growth_phases=growth_phases,
        treatment_type=treatment_type, background_factors=background_factors,
        exclude_low_signal=exclude_low_signal,
    )
    params["experiment_ids"] = experiment_ids

    extra_and = (
        " AND " + " AND ".join(conditions_no_eid)
        if conditions_no_eid else ""
    )

    cypher = (
        "UNWIND $experiment_ids AS eid\n"
        "OPTIONAL MATCH (e:Experiment {id: eid})\n"
        "WITH eid, e, CASE WHEN e IS NULL THEN true ELSE false END AS missing\n"
        "OPTIONAL MATCH (e)-[r:Changes_expression_of]->(g:Gene)\n"
        f"WHERE NOT missing{extra_and}\n"
        "WITH eid, missing, count(r) AS matched_count\n"
        "WITH collect(CASE WHEN missing THEN eid END) AS nf_raw,\n"
        "     collect(CASE WHEN NOT missing AND matched_count = 0\n"
        "             THEN eid END) AS nm_raw\n"
        "RETURN [x IN nf_raw WHERE x IS NOT NULL] AS not_found_experiments,\n"
        "       [x IN nm_raw WHERE x IS NOT NULL] AS not_matched_experiments"
    )
    return cypher, params


# ---------------------------------------------------------------------------
# Differential expression detail builder
# ---------------------------------------------------------------------------


def build_differential_expression_by_gene(
    *,
    organism_names: list[str] | None = None,
    locus_tags: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for differential_expression_by_gene.

    RETURN keys (compact — 19): locus_tag, gene_name, product,
    experiment_id, treatment_type, timepoint, timepoint_hours, timepoint_order,
    log2fc, padj, rank, rank_up, rank_down, expression_status, growth_phase,
    control_timing, low_signal_reason (sparse; null = passed or not assessed),
    significance_mark (sparse int; asterisks the source table printed, 0 =
    unmarked; null on unmarked experiments), adjusted_p_value_below (sparse
    float; q bound the mark certifies; null off marked rows). Both are
    returned raw (never coalesced) so api/ can drop them when null.
    exclude_low_signal: drop edges carrying low_signal_reason.
    RETURN keys (verbose): adds experiment_name, treatment,
    gene_category, omics_type, coculture_partner, table_scope,
    table_scope_detail, background_factors.
    """
    conditions, params = _differential_expression_where(
        organism_names=organism_names, locus_tags=locus_tags,
        experiment_ids=experiment_ids, direction=direction,
        significant_only=significant_only, growth_phases=growth_phases,
        treatment_type=treatment_type, background_factors=background_factors,
        exclude_low_signal=exclude_low_signal,
    )
    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""

    verbose_cols = (
        ",\n       e.name AS experiment_name"
        ",\n       e.treatment AS treatment"
        ",\n       g.gene_category AS gene_category"
        ",\n       e.omics_type AS omics_type"
        ",\n       e.coculture_partner AS coculture_partner"
        ",\n       e.table_scope AS table_scope"
        ",\n       e.table_scope_detail AS table_scope_detail"
        ",\n       coalesce(e.background_factors, []) AS background_factors"
        if verbose else ""
    )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    cypher = (
        "MATCH (e:Experiment)-[r:Changes_expression_of]->(g:Gene)\n"
        f"{where_block}"
        "RETURN g.locus_tag AS locus_tag,\n"
        "       g.gene_name AS gene_name,\n"
        "       g.product AS product,\n"
        "       e.id AS experiment_id,\n"
        "       e.treatment_type AS treatment_type,\n"
        "       r.time_point AS timepoint,\n"
        "       r.time_point_hours AS timepoint_hours,\n"
        "       r.time_point_order AS timepoint_order,\n"
        "       r.log2_fold_change AS log2fc,\n"
        "       r.adjusted_p_value AS padj,\n"
        "       r.rank_by_effect AS rank,\n"
        "       r.rank_up AS rank_up,\n"
        "       r.rank_down AS rank_down,\n"
        "       r.expression_status AS expression_status"
        ",\n       r.growth_phase AS growth_phase"
        ",\n       e.control_timing AS control_timing"
        ",\n       r.low_signal_reason AS low_signal_reason"
        ",\n       r.significance_mark AS significance_mark"
        ",\n       r.adjusted_p_value_below AS adjusted_p_value_below"
        f"{verbose_cols}\n"
        "ORDER BY ABS(r.log2_fold_change) DESC, g.locus_tag ASC,"
        " e.id ASC, r.time_point_order ASC"
        f"{skip_clause}{limit_clause}"
    )
    return cypher, params


# ---------------------------------------------------------------------------
# de_table_qc builders (DE table quality pre-flight; presence only, never values)
# ---------------------------------------------------------------------------


def _qc_paralog_rank_expr(org_expr: str) -> str:
    """Paralog group level per organism (spec C6).

    Cyanorak curated groups (specificity_rank 0) when the organism has any
    rank-0 membership, else the eggNOG family level (rank 1).
    """
    return (
        "CASE WHEN EXISTS { MATCH (:Gene {organism_name: "
        f"{org_expr}"
        "})\n"
        "          -[:Gene_in_ortholog_group]->"
        "(:OrthologGroup {specificity_rank: 0}) }"
        " THEN 0 ELSE 1 END"
    )


def build_de_table_qc_targets(
    *,
    locus_tags: list[str],
) -> tuple[str, dict]:
    """Resolve de_table_qc target tags (always exactly one row).

    RETURN keys: not_found (list[str] — tags with no Gene), found (list of
    {locus_tag, organism_name}, one per distinct found gene).
    """
    cypher = (
        "UNWIND $locus_tags AS lt\n"
        "OPTIONAL MATCH (g:Gene {locus_tag: lt})\n"
        "WITH collect(DISTINCT g) AS genes,"
        " collect(CASE WHEN g IS NULL THEN lt END) AS not_found\n"
        "RETURN not_found,\n"
        "       [g IN genes | {locus_tag: g.locus_tag,"
        " organism_name: g.organism_name}] AS found"
    )
    return cypher, {"locus_tags": locus_tags}


def build_de_table_qc_experiment_diagnostics(
    *,
    experiment_ids: list[str],
    organism_name: str,
) -> tuple[str, dict]:
    """Diagnose de_table_qc experiment_ids (always exactly one row).

    RETURN keys: not_found_experiments (ids with no Experiment node),
    not_matched_experiments (Experiment exists but is not a DE experiment
    of organism_name: organism differs or data_caveats IS NULL). Both lists
    keep input order (collect over the UNWIND); [] when none.
    """
    cypher = (
        "UNWIND $experiment_ids AS eid\n"
        "OPTIONAL MATCH (e:Experiment {id: eid})\n"
        "RETURN collect(CASE WHEN e IS NULL THEN eid END)"
        " AS not_found_experiments,\n"
        "       collect(CASE WHEN e IS NOT NULL AND ($organism_name IS NULL"
        " OR e.organism_name <> $organism_name"
        " OR e.data_caveats IS NULL) THEN eid END)"
        " AS not_matched_experiments"
    )
    return cypher, {
        "experiment_ids": experiment_ids, "organism_name": organism_name,
    }


def build_de_table_qc(
    *,
    locus_tags: list[str],
    organism_name: str,
    experiment_ids: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    omics_type: list[str] | None = None,
    table_scope: list[str] | None = None,
    publication_dois: list[str] | None = None,
) -> tuple[str, dict]:
    """One row per DE experiment x time point of one organism.

    Carries the experiment's caveats, the per-time-point table statistics
    and which target genes the table reports there. Never returns a
    target's value, p-value or status (spec D7).

    organism_name is the single organism the api resolved (no inference).
    Scope = DE experiments (data_caveats IS NOT NULL) of that organism,
    narrowed by the optional filters (None = no filter). Statistics arrays
    are read with coalesce(..., []) (absent on non-DE experiments).

    RETURN keys: experiment_id, experiment_name, organism_name,
    publication_doi, omics_type, table_scope, treatment_type, timepoint,
    timepoint_order, timepoint_hours (-1.0 -> null), data_caveats,
    fold_change_provenance, fold_change_type, data_caveats_reviewed_on,
    low_signal_basis, reported_gene_count, negative_fraction, median_log2fc,
    max_abs_log2fc, large_fc_not_significant_count, extreme_fc_count,
    low_signal_count_raw (stored even without a basis — api reads it as
    None then), target_tags (found targets), reported_targets (targets with
    an edge at this time point), low_signal_targets (reported targets whose
    edge has low_signal_reason), data_notes, table_scope_detail.
    Sort: organism_name, experiment_id, timepoint_order.
    """
    params = {
        "locus_tags": locus_tags,
        "organism_name": organism_name,
        "experiment_ids": experiment_ids,
        # Case handling mirrors _list_experiments_where: treatment /
        # background / DOI lowercased, omics_type uppercased (both sides).
        "treatment_type": (
            [t.lower() for t in treatment_type]
            if treatment_type is not None else None),
        "background_factors": (
            [b.lower() for b in background_factors]
            if background_factors is not None else None),
        "omics_type": (
            [o.upper() for o in omics_type]
            if omics_type is not None else None),
        "table_scope": table_scope,
        "publication_dois": (
            [d.lower() for d in publication_dois]
            if publication_dois is not None else None),
    }
    cypher = (
        "MATCH (g:Gene)\n"
        "WHERE g.locus_tag IN $locus_tags AND g.organism_name = $organism_name\n"
        "WITH g.organism_name AS org, collect(g) AS targets\n"
        "MATCH (p:Publication)-[:Has_experiment]->(e:Experiment)\n"
        "WHERE e.organism_name = org AND e.data_caveats IS NOT NULL\n"
        "  AND ($experiment_ids IS NULL OR e.id IN $experiment_ids)\n"
        "  AND ($omics_type IS NULL OR toUpper(e.omics_type) IN $omics_type)\n"
        "  AND ($table_scope IS NULL OR e.table_scope IN $table_scope)\n"
        "  AND ($treatment_type IS NULL"
        " OR any(t IN coalesce(e.treatment_type, [])"
        " WHERE toLower(t) IN $treatment_type))\n"
        "  AND ($background_factors IS NULL"
        " OR any(b IN coalesce(e.background_factors, [])"
        " WHERE toLower(b) IN $background_factors))\n"
        "  AND ($publication_dois IS NULL OR toLower(p.doi) IN $publication_dois)\n"
        "OPTIONAL MATCH (e)-[r:Changes_expression_of]->(t:Gene)"
        " WHERE t IN targets\n"
        "WITH org, p, e, targets,\n"
        "     collect(CASE WHEN r IS NOT NULL THEN\n"
        "       {lt: t.locus_tag, tpo: r.time_point_order,"
        " ls: r.low_signal_reason} END) AS hits\n"
        "UNWIND range(0, size(coalesce(e.time_point_orders, [])) - 1) AS i\n"
        "WITH org, p, e, targets, i,"
        " [h IN hits WHERE h.tpo = e.time_point_orders[i]] AS tp_hits\n"
        "RETURN e.id AS experiment_id, e.name AS experiment_name,"
        " org AS organism_name,\n"
        "       p.doi AS publication_doi, e.omics_type AS omics_type,"
        " e.table_scope AS table_scope,\n"
        "       e.treatment_type AS treatment_type,\n"
        "       coalesce(e.time_point_labels, [])[i] AS timepoint,"
        " e.time_point_orders[i] AS timepoint_order,\n"
        "       CASE WHEN coalesce(e.time_point_hours, [])[i] = -1.0"
        " THEN null ELSE coalesce(e.time_point_hours, [])[i] END"
        " AS timepoint_hours,\n"
        "       e.data_caveats AS data_caveats,"
        " e.fold_change_provenance AS fold_change_provenance,\n"
        "       e.fold_change_type AS fold_change_type,\n"
        "       e.data_caveats_reviewed_on AS data_caveats_reviewed_on,\n"
        "       e.low_signal_basis AS low_signal_basis,\n"
        "       coalesce(e.time_point_totals, [])[i] AS reported_gene_count,\n"
        "       coalesce(e.time_point_negative_fractions, [])[i]"
        " AS negative_fraction,\n"
        "       coalesce(e.time_point_median_log2fc, [])[i] AS median_log2fc,\n"
        "       coalesce(e.time_point_max_abs_log2fc, [])[i] AS max_abs_log2fc,\n"
        "       coalesce(e.time_point_large_fc_not_significant, [])[i]"
        " AS large_fc_not_significant_count,\n"
        "       coalesce(e.time_point_extreme_fc_count, [])[i]"
        " AS extreme_fc_count,\n"
        "       coalesce(e.time_point_low_signal_count, [])[i]"
        " AS low_signal_count_raw,\n"
        "       [x IN targets | x.locus_tag] AS target_tags,\n"
        "       [h IN tp_hits | h.lt] AS reported_targets,\n"
        "       [h IN tp_hits WHERE h.ls IS NOT NULL | h.lt]"
        " AS low_signal_targets,\n"
        "       e.data_notes AS data_notes,"
        " e.table_scope_detail AS table_scope_detail\n"
        "ORDER BY organism_name, experiment_id, timepoint_order"
    )
    return cypher, params


def build_de_table_qc_identical_pairs(
    *,
    experiment_ids: list[str],
) -> tuple[str, dict]:
    """Paralog pairs with identical values per experiment x time point.

    A pair = two genes of one paralog group (rank per organism, spec C6)
    whose edges at the same time point carry the same log2_fold_change and
    the same adjusted_p_value (null = null). Zero-fold-change ties are
    excluded (spec C3). Rows only where at least one pair exists.

    RETURN keys: experiment_id, timepoint_order, identical_pairs (list of
    [locus_tag_a, locus_tag_b], a < b).
    """
    cypher = (
        "MATCH (e:Experiment) WHERE e.id IN $experiment_ids\n"
        f"WITH e, {_qc_paralog_rank_expr('e.organism_name')} AS prank\n"
        "MATCH (e)-[r1:Changes_expression_of]->(g1:Gene)"
        "-[:Gene_in_ortholog_group]->\n"
        "      (og:OrthologGroup {specificity_rank: prank})"
        "<-[:Gene_in_ortholog_group]-(g2:Gene)\n"
        "      <-[r2:Changes_expression_of]-(e)\n"
        "WHERE g1.locus_tag < g2.locus_tag"
        " AND r1.time_point_order = r2.time_point_order\n"
        "  AND r1.log2_fold_change = r2.log2_fold_change"
        " AND r1.log2_fold_change <> 0\n"
        "  AND coalesce(r1.adjusted_p_value, -1.0) = "
        "coalesce(r2.adjusted_p_value, -1.0)\n"
        "RETURN e.id AS experiment_id, r1.time_point_order AS timepoint_order,\n"
        "       collect(DISTINCT [g1.locus_tag, g2.locus_tag]) AS identical_pairs\n"
        "ORDER BY experiment_id, timepoint_order"
    )
    return cypher, {"experiment_ids": experiment_ids}


def build_de_table_qc_target_paralogs(
    *,
    locus_tags: list[str],
    experiment_ids: list[str],
) -> tuple[str, dict]:
    """Paralogs of each target and where they are reported in scope.

    Paralogs = same organism, same paralog group (rank per spec C6).
    One row per found target (empty lists when it has no paralog).

    RETURN keys: locus_tag, paralogs (list[str]), paralog_hits (list of
    {experiment_id, timepoint_order, paralog}).
    """
    cypher = (
        "MATCH (g:Gene) WHERE g.locus_tag IN $locus_tags\n"
        f"WITH g, {_qc_paralog_rank_expr('g.organism_name')} AS prank\n"
        "OPTIONAL MATCH (g)-[:Gene_in_ortholog_group]->"
        "(og:OrthologGroup {specificity_rank: prank})\n"
        "               <-[:Gene_in_ortholog_group]-"
        "(p:Gene {organism_name: g.organism_name})\n"
        "WHERE p <> g\n"
        "WITH g, collect(DISTINCT p) AS paralogs\n"
        "OPTIONAL MATCH (e:Experiment)-[r:Changes_expression_of]->(p)"
        " WHERE p IN paralogs AND e.id IN $experiment_ids\n"
        "RETURN g.locus_tag AS locus_tag,"
        " [x IN paralogs | x.locus_tag] AS paralogs,\n"
        "       collect(CASE WHEN r IS NOT NULL THEN\n"
        "         {experiment_id: e.id, timepoint_order: r.time_point_order,"
        " paralog: p.locus_tag} END) AS paralog_hits\n"
        "ORDER BY locus_tag"
    )
    return cypher, {"locus_tags": locus_tags, "experiment_ids": experiment_ids}


def build_de_table_qc_absent_with_paralog(
    *,
    experiment_ids: list[str],
) -> tuple[str, dict]:
    """Table-wide collapse hint over all_detected_genes experiments only.

    Per experiment x time point: genes with >= 1 paralog (rank per spec C6)
    that are absent while a paralog is reported. Time points with no edges
    yield no row (api defaults to 0).

    RETURN keys: experiment_id, timepoint_order,
    absent_genes_with_reported_paralog.
    """
    cypher = (
        "MATCH (e:Experiment) WHERE e.id IN $experiment_ids"
        " AND e.table_scope = 'all_detected_genes'\n"
        "WITH e.organism_name AS org, collect(e) AS exps\n"
        f"WITH org, exps, {_qc_paralog_rank_expr('org')} AS prank\n"
        "MATCH (g:Gene {organism_name: org})-[:Gene_in_ortholog_group]->"
        "(og:OrthologGroup {specificity_rank: prank})\n"
        "      <-[:Gene_in_ortholog_group]-(p:Gene {organism_name: org})\n"
        "WHERE p <> g\n"
        "WITH org, exps, g, collect(DISTINCT p.locus_tag) AS paralogs\n"
        "WITH org, exps, collect({g: g.locus_tag, ps: paralogs}) AS pmap\n"
        "UNWIND exps AS e\n"
        "MATCH (e)-[r:Changes_expression_of]->(x:Gene)\n"
        "WITH e, pmap, r.time_point_order AS tpo,"
        " apoc.coll.toSet(collect(x.locus_tag)) AS rep\n"
        "RETURN e.id AS experiment_id, tpo AS timepoint_order,\n"
        "       size([m IN pmap WHERE NOT m.g IN rep"
        " AND any(q IN m.ps WHERE q IN rep)])"
        " AS absent_genes_with_reported_paralog\n"
        "ORDER BY experiment_id, timepoint_order"
    )
    return cypher, {"experiment_ids": experiment_ids}


# fold_change_provenance values that change a stored value's meaning relative
# to the paper (D1, docs/tool-specs/2026-12-02-de-marks-provenance-surface.md).
# computed_by_kg is deliberately absent: only the derivation differs.
WARNED_FOLD_CHANGE_PROVENANCE: tuple[str, ...] = (
    "adjusted_p_value_is_significance_mark",
    "significance_rule_differs_from_paper",
    "sign_reversed_by_kg",
)


def build_experiment_caveats(
    *,
    experiment_ids: list[str],
) -> tuple[str, dict]:
    """Caveated or provenance-warned experiments among experiment_ids.

    Shared by the caveat and provenance warnings of the DE, profile and
    enrichment tools. Rows only for experiments with a non-empty data_caveats
    list OR at least one fold_change_provenance value in
    WARNED_FOLD_CHANGE_PROVENANCE (passed as $warned_provenance).

    RETURN keys: experiment_id, data_caveats (raw; may be null),
    fold_change_provenance (raw full list; may be null — api/ filters to the
    warned values).
    """
    cypher = (
        "MATCH (e:Experiment)\n"
        "WHERE e.id IN $experiment_ids"
        " AND (size(coalesce(e.data_caveats, [])) > 0"
        " OR any(fp IN coalesce(e.fold_change_provenance, [])"
        " WHERE fp IN $warned_provenance))\n"
        "RETURN e.id AS experiment_id, e.data_caveats AS data_caveats,"
        " e.fold_change_provenance AS fold_change_provenance\n"
        "ORDER BY experiment_id"
    )
    return cypher, {
        "experiment_ids": experiment_ids,
        "warned_provenance": list(WARNED_FOLD_CHANGE_PROVENANCE),
    }


def build_search_homolog_groups_summary(
    *,
    search_text: str,
    source: str | None = None,
    taxonomic_level: str | None = None,
    max_specificity_rank: int | None = None,
    cyanorak_roles: list[str] | None = None,
    cog_categories: list[str] | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for search_homolog_groups.

    RETURN keys: total_entries, total_matching, score_max, score_median,
    by_source, by_level, top_cyanorak_roles, top_cog_categories.
    """
    conditions, params = _gene_homologs_og_where(
        source=source, taxonomic_level=taxonomic_level,
        max_specificity_rank=max_specificity_rank,
        cyanorak_roles=cyanorak_roles,
        cog_categories=cog_categories,
    )
    params["search_text"] = search_text

    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""

    cypher = (
        "CALL db.index.fulltext.queryNodes('orthologGroupFullText', $search_text)\n"
        "YIELD node AS og, score\n"
        f"{where_block}"
        # Collapse the role and COG joins per group before aggregating, so
        # every facet (by_source / by_level / score stats / top_* counts)
        # sees each matching group exactly once — no role x COG product.
        "OPTIONAL MATCH (og)-[:Og_has_cyanorak_role]->(cr:CyanorakRole)\n"
        "WITH og, score, collect(DISTINCT cr.id + ' | ' + cr.name) AS og_cr\n"
        "OPTIONAL MATCH (og)-[:Og_in_cog_category]->(cc:CogFunctionalCategory)\n"
        "WITH og, score, og_cr,\n"
        "     collect(DISTINCT cc.id + ' | ' + cc.name) AS og_cc\n"
        "WITH collect(og.source) AS sources,\n"
        "     collect(og.taxonomic_level) AS levels,\n"
        "     apoc.coll.flatten(collect(og_cr)) AS cr_items,\n"
        "     apoc.coll.flatten(collect(og_cc)) AS cc_items,\n"
        "     count(DISTINCT og) AS total_matching,\n"
        "     max(score) AS score_max,\n"
        "     percentileDisc(score, 0.5) AS score_median\n"
        "CALL { MATCH (all_og:OrthologGroup) RETURN count(all_og) AS total_entries }\n"
        "WITH total_entries, total_matching, score_max, score_median,\n"
        "     apoc.coll.frequencies(sources) AS by_source,\n"
        "     apoc.coll.frequencies(levels) AS by_level,\n"
        "     apoc.coll.frequencies(cr_items) AS cr_freq,\n"
        "     apoc.coll.frequencies(cc_items) AS cc_freq\n"
        "RETURN total_entries, total_matching, score_max, score_median,\n"
        "       by_source, by_level,\n"
        "       apoc.coll.sortMaps(\n"
        "         [x IN cr_freq | {id: split(x.item, ' | ')[0],\n"
        "                          name: split(x.item, ' | ')[1],\n"
        "                          count: x.count}],\n"
        "         'count')[0..5] AS top_cyanorak_roles,\n"
        "       apoc.coll.sortMaps(\n"
        "         [x IN cc_freq | {id: split(x.item, ' | ')[0],\n"
        "                          name: split(x.item, ' | ')[1],\n"
        "                          count: x.count}],\n"
        "         'count')[0..5] AS top_cog_categories"
    )
    return cypher, params


def build_search_homolog_groups(
    *,
    search_text: str,
    source: str | None = None,
    taxonomic_level: str | None = None,
    max_specificity_rank: int | None = None,
    cyanorak_roles: list[str] | None = None,
    cog_categories: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build Cypher for search_homolog_groups.

    RETURN keys (compact): group_id, group_name, consensus_gene_name,
    consensus_product, source, taxonomic_level, specificity_rank,
    member_count, organism_count, score.
    RETURN keys (verbose): adds description, functional_description,
    genera, has_cross_genus_members, cyanorak_roles, cog_categories.
    """
    conditions, params = _gene_homologs_og_where(
        source=source, taxonomic_level=taxonomic_level,
        max_specificity_rank=max_specificity_rank,
        cyanorak_roles=cyanorak_roles,
        cog_categories=cog_categories,
    )
    params["search_text"] = search_text

    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    if verbose:
        cypher = (
            "CALL db.index.fulltext.queryNodes('orthologGroupFullText', $search_text)\n"
            "YIELD node AS og, score\n"
            f"{where_block}"
            "OPTIONAL MATCH (og)-[:Og_has_cyanorak_role]->(cr:CyanorakRole)\n"
            "OPTIONAL MATCH (og)-[:Og_in_cog_category]->(cc:CogFunctionalCategory)\n"
            "WITH og, score,\n"
            "     [x IN collect(DISTINCT {id: cr.id, name: cr.name}) WHERE x.id IS NOT NULL] AS cyanorak_roles,\n"
            "     [x IN collect(DISTINCT {id: cc.id, name: cc.name}) WHERE x.id IS NOT NULL] AS cog_categories\n"
            "RETURN og.id AS group_id, og.name AS group_name,\n"
            "       og.consensus_gene_name AS consensus_gene_name,\n"
            "       og.consensus_product AS consensus_product,\n"
            "       og.source AS source, og.taxonomic_level AS taxonomic_level,\n"
            "       og.specificity_rank AS specificity_rank,\n"
            "       og.member_count AS member_count, og.organism_count AS organism_count,\n"
            "       score,\n"
            "       og.description AS description,\n"
            "       og.functional_description AS functional_description,\n"
            "       og.genera AS genera,\n"
            "       og.has_cross_genus_members AS has_cross_genus_members,\n"
            "       cyanorak_roles, cog_categories\n"
            f"ORDER BY score DESC, og.specificity_rank, og.source, og.id{skip_clause}{limit_clause}"
        )
    else:
        cypher = (
            "CALL db.index.fulltext.queryNodes('orthologGroupFullText', $search_text)\n"
            "YIELD node AS og, score\n"
            f"{where_block}"
            "RETURN og.id AS group_id, og.name AS group_name,\n"
            "       og.consensus_gene_name AS consensus_gene_name,\n"
            "       og.consensus_product AS consensus_product,\n"
            "       og.source AS source, og.taxonomic_level AS taxonomic_level,\n"
            "       og.specificity_rank AS specificity_rank,\n"
            "       og.member_count AS member_count, og.organism_count AS organism_count,\n"
            f"       score\n"
            f"ORDER BY score DESC, og.specificity_rank, og.source, og.id{skip_clause}{limit_clause}"
        )
    return cypher, params


def build_genes_by_homolog_group_summary(
    *,
    group_ids: list[str],
    organism_names: list[str] | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for genes_by_homolog_group.

    RETURN keys: total_matching, total_genes, total_categories,
    by_organism, by_category_raw, by_group_raw,
    not_found_groups, not_matched_groups.
    """
    params: dict = {"group_ids": group_ids, "organism_names": organism_names}

    cypher = (
        "UNWIND $group_ids AS gid\n"
        "OPTIONAL MATCH (og:OrthologGroup {id: gid})\n"
        "OPTIONAL MATCH (g:Gene)-[:Gene_in_ortholog_group]->(og)\n"
        "WHERE ($organism_names IS NULL OR g.organism_name IN $organism_names)\n"
        "WITH gid, og, g\n"
        "WITH collect(DISTINCT CASE WHEN og IS NULL THEN gid END) AS nf_groups_raw,\n"
        "     collect(DISTINCT CASE WHEN og IS NOT NULL AND g IS NULL\n"
        "             THEN gid END) AS nm_groups_raw,\n"
        "     collect(CASE WHEN g IS NOT NULL THEN\n"
        "       {lt: g.locus_tag, org: g.organism_name,\n"
        "        cat: coalesce(g.gene_category, 'Unknown'), gid: gid} END) AS rows\n"
        "WITH [x IN nf_groups_raw WHERE x IS NOT NULL] AS not_found_groups,\n"
        "     [x IN nm_groups_raw WHERE x IS NOT NULL] AS not_matched_groups,\n"
        "     rows\n"
        "WITH not_found_groups, not_matched_groups,\n"
        "     size(rows) AS total_matching,\n"
        "     size(apoc.coll.toSet([r IN rows | r.lt])) AS total_genes,\n"
        "     size(apoc.coll.toSet([r IN rows | r.cat])) AS total_categories,\n"
        "     apoc.coll.frequencies([r IN rows | r.org]) AS by_organism,\n"
        "     apoc.coll.frequencies([r IN rows | r.cat]) AS by_category_raw,\n"
        "     apoc.coll.frequencies([r IN rows | r.gid]) AS by_group_raw\n"
        "RETURN total_matching, total_genes, total_categories,\n"
        "       not_found_groups, not_matched_groups,\n"
        "       by_organism, by_category_raw, by_group_raw"
    )
    return cypher, params


def build_genes_by_homolog_group_by_clade(
    *,
    group_ids: list[str],
    organism_names: list[str] | None = None,
) -> tuple[str, dict]:
    """Build the by_clade envelope rollup for genes_by_homolog_group.

    One row per (genus, clade) among matched genes, union across all
    input groups. ``organism_names`` narrows the numerators only; the
    denominator (``organisms_in_clade``) counts every KG organism with
    ``gene_count > 0`` in that genus + clade. Zero rows when nothing
    matched.

    RETURN keys: genus, clade, organism_count, organisms_in_clade,
    gene_count. Ordered by genus, then clade.
    """
    params: dict = {"group_ids": group_ids, "organism_names": organism_names}

    # The KG's Neo4j rejects `CALL (x) { }`, so the subquery imports via WITH.
    cypher = (
        "UNWIND $group_ids AS gid\n"
        "MATCH (og:OrthologGroup {id: gid})<-[:Gene_in_ortholog_group]-(g:Gene)\n"
        "      -[:Gene_belongs_to_organism]->(o:OrganismTaxon)\n"
        "WHERE ($organism_names IS NULL OR g.organism_name IN $organism_names)\n"
        "WITH o.genus AS genus, o.clade AS clade,\n"
        "     count(DISTINCT o) AS organism_count, count(g) AS gene_count\n"
        "CALL {\n"
        "  WITH genus, clade\n"
        "  MATCH (t:OrganismTaxon)\n"
        "  WHERE t.gene_count > 0\n"
        "    AND ((genus IS NULL AND t.genus IS NULL) OR t.genus = genus)\n"
        "    AND ((clade IS NULL AND t.clade IS NULL) OR t.clade = clade)\n"
        "  RETURN count(t) AS organisms_in_clade\n"
        "}\n"
        "RETURN genus, clade, organism_count, organisms_in_clade, gene_count\n"
        "ORDER BY genus, clade"
    )
    return cypher, params


def build_genes_by_homolog_group_diagnostics(
    *,
    group_ids: list[str],
    organism_inputs: list[dict] | None = None,
) -> tuple[str, dict]:
    """Per-input organism diagnostics for genes_by_homolog_group.

    ``organism_inputs``: one entry per raw ``organisms`` input, in input
    order, pre-resolved by the api layer as
    ``{"input": <raw entry>, "names": [<canonical organism_name>, ...]}``.
    ``None`` = no organisms filter (both lists empty).

    - not_found_organisms: inputs whose ``names`` is empty (resolved to no
      gene-bearing organism).
    - not_matched_organisms: inputs with names, but no gene of those
      organisms is in any of ``group_ids``.

    RETURN keys: not_found_organisms, not_matched_organisms (input order).
    """
    params: dict = {
        "group_ids": group_ids, "organism_inputs": organism_inputs,
    }

    cypher = (
        "UNWIND range(0, size(coalesce($organism_inputs, [])) - 1) AS i\n"
        "WITH i, $organism_inputs[i] AS oi\n"
        "OPTIONAL MATCH (og:OrthologGroup)<-[:Gene_in_ortholog_group]-(g:Gene)\n"
        "WHERE size(oi.names) > 0\n"
        "  AND og.id IN $group_ids\n"
        "  AND g.organism_name IN oi.names\n"
        "WITH i, oi, count(g) AS matched_count\n"
        "ORDER BY i\n"
        "WITH collect(CASE WHEN size(oi.names) = 0\n"
        "             THEN oi.input END) AS nf_raw,\n"
        "     collect(CASE WHEN size(oi.names) > 0 AND matched_count = 0\n"
        "             THEN oi.input END) AS nm_raw\n"
        "RETURN [x IN nf_raw WHERE x IS NOT NULL] AS not_found_organisms,\n"
        "       [x IN nm_raw WHERE x IS NOT NULL] AS not_matched_organisms"
    )
    return cypher, params


def build_genes_by_homolog_group(
    *,
    group_ids: list[str],
    organism_names: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for genes_by_homolog_group.

    RETURN keys (compact): locus_tag, gene_name, product,
    organism_name, gene_category, group_id.
    RETURN keys (verbose): adds gene_summary, function_description,
    consensus_product, source.
    """
    params: dict = {"group_ids": group_ids, "organism_names": organism_names}

    verbose_cols = (
        ",\n       g.gene_summary AS gene_summary"
        ",\n       g.function_description AS function_description"
        ",\n       og.consensus_product AS consensus_product"
        ",\n       og.source AS source"
        if verbose else ""
    )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    cypher = (
        "UNWIND $group_ids AS gid\n"
        "MATCH (g:Gene)-[:Gene_in_ortholog_group]->(og:OrthologGroup {id: gid})\n"
        "WHERE ($organism_names IS NULL OR g.organism_name IN $organism_names)\n"
        "RETURN g.locus_tag AS locus_tag, g.gene_name AS gene_name,\n"
        "       g.product AS product, g.organism_name AS organism_name,\n"
        f"       g.gene_category AS gene_category, og.id AS group_id{verbose_cols}\n"
        f"ORDER BY og.id, g.organism_name, g.locus_tag{skip_clause}{limit_clause}"
    )
    return cypher, params


# ---------------------------------------------------------------------------
# Differential expression by ortholog — shared WHERE helper
# ---------------------------------------------------------------------------


def _differential_expression_by_ortholog_where(
    *,
    organism_names: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
) -> tuple[list[str], dict]:
    """Build WHERE conditions + params shared by de_by_ortholog builders.

    organism_names: exact canonical organism names (pre-resolved by the api
    layer; union over the raw ``organisms`` inputs). None = no filter,
    [] = 0 rows.
    direction takes precedence over significant_only. growth_phases filters
    on the edge-level r.growth_phase property (case-insensitive).
    treatment_type / background_factors filter on the experiment's array
    properties (same fragments as _list_experiments_where; case-insensitive,
    background_factors null-safe).
    exclude_low_signal drops edges carrying low_signal_reason.
    """
    conditions: list[str] = []
    params: dict = {}
    if organism_names is not None:
        conditions.append("e.organism_name IN $organism_names")
        params["organism_names"] = organism_names
    if experiment_ids:
        conditions.append("e.id IN $experiment_ids")
        params["experiment_ids"] = experiment_ids
    if direction == "up":
        conditions.append("r.expression_status = 'significant_up'")
    elif direction == "down":
        conditions.append("r.expression_status = 'significant_down'")
    elif direction == "both":
        conditions.append(
            "r.expression_status IN ['significant_up', 'significant_down']"
        )
    elif significant_only:
        conditions.append("r.expression_status <> 'not_significant'")
    if growth_phases:
        conditions.append("toLower(r.growth_phase) IN $growth_phases")
        params["growth_phases"] = [gp.lower() for gp in growth_phases]
    if treatment_type:
        conditions.append(
            "ANY(t IN e.treatment_type WHERE toLower(t) IN $treatment_types)"
        )
        params["treatment_types"] = [t.lower() for t in treatment_type]
    if background_factors:
        conditions.append(
            "ANY(bf IN coalesce(e.background_factors, [])"
            " WHERE toLower(bf) IN $background_factors)"
        )
        params["background_factors"] = [bf.lower() for bf in background_factors]
    if exclude_low_signal:
        conditions.append("r.low_signal_reason IS NULL")
    return conditions, params


# ---------------------------------------------------------------------------
# Differential expression by ortholog — summary builders
# ---------------------------------------------------------------------------


def build_differential_expression_by_ortholog_group_check(
    *,
    group_ids: list[str],
) -> tuple[str, dict]:
    """Check which group_ids exist as OrthologGroup nodes.

    RETURN keys: not_found (list[str]).
    """
    cypher = (
        "UNWIND $group_ids AS gid\n"
        "OPTIONAL MATCH (og:OrthologGroup {id: gid})\n"
        "WITH collect(CASE WHEN og IS NULL THEN gid END) AS nf_raw\n"
        "RETURN [x IN nf_raw WHERE x IS NOT NULL] AS not_found"
    )
    return cypher, {"group_ids": group_ids}


def build_differential_expression_by_ortholog_summary_global(
    *,
    group_ids: list[str],
    organism_names: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
) -> tuple[str, dict]:
    """Global aggregate stats for differential_expression_by_ortholog.

    Uses MATCH (not OPTIONAL) — caller should pass only found group_ids.

    RETURN keys: total_matching (result rows: group × experiment × time
    point × growth phase, as the detail query groups them), total_gene_rows
    (gene-level edges behind them), matching_genes, matching_groups,
    experiment_count, by_organism, rows_by_status, rows_by_treatment_type,
    rows_by_background_factors, by_table_scope, rows_by_growth_phase,
    sig_log2fcs, matched_group_ids, experiment_ids (distinct contributing
    experiments), low_signal_row_count (rows whose edge carries
    low_signal_reason); + low_signal_excluded_count when exclude_low_signal
    (rows the other filters match that the exclusion dropped).
    """
    conditions, params = _differential_expression_by_ortholog_where(
        organism_names=organism_names, experiment_ids=experiment_ids,
        direction=direction, significant_only=significant_only,
        growth_phases=growth_phases,
        treatment_type=treatment_type, background_factors=background_factors,
        exclude_low_signal=exclude_low_signal,
    )
    params["group_ids"] = group_ids

    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""

    if exclude_low_signal:
        base_conditions, _ = _differential_expression_by_ortholog_where(
            organism_names=organism_names, experiment_ids=experiment_ids,
            direction=direction, significant_only=significant_only,
            growth_phases=growth_phases,
            treatment_type=treatment_type,
            background_factors=background_factors,
        )
        excl_where = " AND ".join(
            base_conditions + ["r.low_signal_reason IS NOT NULL"])
        excluded_call = (
            "CALL {\n"
            "  UNWIND $group_ids AS gid\n"
            "  MATCH (g:Gene)-[:Gene_in_ortholog_group]->"
            "(:OrthologGroup {id: gid})\n"
            "  MATCH (e:Experiment)-[r:Changes_expression_of]->(g)\n"
            f"  WHERE {excl_where}\n"
            "  RETURN count(*) AS low_signal_excluded_count\n"
            "}\n"
        )
        excluded_col = ",\n       low_signal_excluded_count"
    else:
        excluded_call = ""
        excluded_col = ""

    cypher = (
        "UNWIND $group_ids AS gid\n"
        "MATCH (og:OrthologGroup {id: gid})\n"
        "MATCH (g:Gene)-[:Gene_in_ortholog_group]->(og)\n"
        "MATCH (e:Experiment)-[r:Changes_expression_of]->(g)\n"
        f"{where_block}"
        "WITH gid, g.locus_tag AS lt, e.organism_name AS org,\n"
        "     r.expression_status AS status, e.treatment_type AS tt,\n"
        "     e.background_factors AS bfs, e.table_scope AS ts, e.id AS eid,\n"
        "     r.log2_fold_change AS log2fc, r.growth_phase AS gp,\n"
        "     r.low_signal_reason AS ls, r.time_point AS tp\n"
        "WITH collect({gid: gid, lt: lt, org: org,\n"
        "              status: status, tt: tt, bfs: bfs, ts: ts,\n"
        "              eid: eid, log2fc: log2fc, gp: gp, ls: ls,\n"
        "              tp: tp}) AS rows\n"
        f"{excluded_call}"
        "RETURN size(apoc.coll.toSet([r IN rows | [r.gid, r.eid, r.tp, r.gp]]))"
        " AS total_matching,\n"
        "       size(rows) AS total_gene_rows,\n"
        "       size(apoc.coll.toSet([r IN rows | r.lt])) AS matching_genes,\n"
        "       size(apoc.coll.toSet([r IN rows | r.gid])) AS matching_groups,\n"
        "       size(apoc.coll.toSet([r IN rows | r.eid])) AS experiment_count,\n"
        "       apoc.coll.frequencies([r IN rows | r.org]) AS by_organism,\n"
        "       apoc.coll.frequencies([r IN rows | r.status]) AS rows_by_status,\n"
        "       apoc.coll.frequencies(apoc.coll.flatten([r IN rows | coalesce(r.tt, [])])) AS rows_by_treatment_type,\n"
        "       apoc.coll.frequencies(apoc.coll.flatten([r IN rows | coalesce(r.bfs, [])])) AS rows_by_background_factors,\n"
        "       apoc.coll.frequencies([r IN rows | r.ts]) AS by_table_scope,\n"
        "       apoc.coll.frequencies([r IN rows | r.gp]) AS rows_by_growth_phase,\n"
        "       apoc.coll.toSet([r IN rows | r.gid]) AS matched_group_ids,\n"
        "       [r IN rows WHERE r.status <> 'not_significant' | abs(r.log2fc)]"
        " AS sig_log2fcs,\n"
        "       apoc.coll.toSet([r IN rows | r.eid]) AS experiment_ids,\n"
        "       size([r IN rows WHERE r.ls IS NOT NULL]) AS low_signal_row_count"
        f"{excluded_col}"
    )
    return cypher, params


def build_differential_expression_by_ortholog_top_groups(
    *,
    group_ids: list[str],
    organism_names: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
) -> tuple[str, dict]:
    """Top ortholog groups by significant gene count.

    RETURN keys: top_groups (list of dicts with group_id,
    consensus_gene_name, consensus_product, significant_genes, total_genes).
    """
    conditions, params = _differential_expression_by_ortholog_where(
        organism_names=organism_names, experiment_ids=experiment_ids,
        direction=direction, significant_only=significant_only,
        growth_phases=growth_phases,
        treatment_type=treatment_type, background_factors=background_factors,
        exclude_low_signal=exclude_low_signal,
    )
    params["group_ids"] = group_ids

    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""

    cypher = (
        "UNWIND $group_ids AS gid\n"
        "MATCH (g:Gene)-[:Gene_in_ortholog_group]->(og:OrthologGroup {id: gid})\n"
        "MATCH (e:Experiment)-[r:Changes_expression_of]->(g)\n"
        f"{where_block}"
        "WITH og,\n"
        "     count(DISTINCT g.locus_tag) AS total_genes,\n"
        "     count(DISTINCT CASE WHEN r.expression_status <> 'not_significant'\n"
        "                         THEN g.locus_tag END) AS significant_genes\n"
        "ORDER BY significant_genes DESC, og.id ASC\n"
        "LIMIT 5\n"
        "RETURN collect({\n"
        "  group_id: og.id,\n"
        "  consensus_gene_name: og.consensus_gene_name,\n"
        "  consensus_product: og.consensus_product,\n"
        "  significant_genes: significant_genes,\n"
        "  total_genes: total_genes\n"
        "}) AS top_groups"
    )
    return cypher, params


def build_differential_expression_by_ortholog_top_experiments(
    *,
    group_ids: list[str],
    organism_names: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
) -> tuple[str, dict]:
    """Top experiments by significant gene count across ortholog groups.

    RETURN keys: top_experiments (list of dicts with experiment_id,
    treatment_type, background_factors, organism_name, significant_genes,
    data_caveats, fold_change_provenance — the last two [] when none).
    """
    conditions, params = _differential_expression_by_ortholog_where(
        organism_names=organism_names, experiment_ids=experiment_ids,
        direction=direction, significant_only=significant_only,
        growth_phases=growth_phases,
        treatment_type=treatment_type, background_factors=background_factors,
        exclude_low_signal=exclude_low_signal,
    )
    params["group_ids"] = group_ids

    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""

    cypher = (
        "UNWIND $group_ids AS gid\n"
        "MATCH (g:Gene)-[:Gene_in_ortholog_group]->(og:OrthologGroup {id: gid})\n"
        "MATCH (e:Experiment)-[r:Changes_expression_of]->(g)\n"
        f"{where_block}"
        "WITH e,\n"
        "     count(DISTINCT CASE WHEN r.expression_status <> 'not_significant'\n"
        "                         THEN g.locus_tag END) AS significant_genes\n"
        "ORDER BY significant_genes DESC, e.id ASC\n"
        "LIMIT 5\n"
        "RETURN collect({\n"
        "  experiment_id: e.id,\n"
        "  treatment_type: e.treatment_type,\n"
        "  background_factors: coalesce(e.background_factors, []),\n"
        "  organism_name: e.organism_name,\n"
        "  significant_genes: significant_genes,\n"
        "  data_caveats: coalesce(e.data_caveats, []),\n"
        "  fold_change_provenance: coalesce(e.fold_change_provenance, [])\n"
        "}) AS top_experiments"
    )
    return cypher, params


# ---------------------------------------------------------------------------
# Differential expression by ortholog — detail builder
# ---------------------------------------------------------------------------


def build_differential_expression_by_ortholog_results(
    *,
    group_ids: list[str],
    organism_names: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for differential_expression_by_ortholog.

    RETURN keys (compact — 15): group_id, consensus_gene_name,
    consensus_product, experiment_id, treatment_type, organism_name,
    coculture_partner, control_timing, timepoint, timepoint_hours, timepoint_order,
    growth_phase, genes_with_expression, significant_up, significant_down,
    not_significant.
    RETURN keys (verbose): adds experiment_name, treatment, omics_type,
    table_scope, table_scope_detail.
    exclude_low_signal: drop edges carrying low_signal_reason before
    counting.
    """
    conditions, params = _differential_expression_by_ortholog_where(
        organism_names=organism_names, experiment_ids=experiment_ids,
        direction=direction, significant_only=significant_only,
        growth_phases=growth_phases,
        treatment_type=treatment_type, background_factors=background_factors,
        exclude_low_signal=exclude_low_signal,
    )
    params["group_ids"] = group_ids

    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""

    verbose_cols = (
        ",\n       e.name AS experiment_name"
        ",\n       e.treatment AS treatment"
        ",\n       e.omics_type AS omics_type"
        ",\n       e.table_scope AS table_scope"
        ",\n       e.table_scope_detail AS table_scope_detail"
        if verbose else ""
    )

    if offset:
        params["offset"] = offset
    if limit is not None:
        params["limit"] = limit

    cypher = (
        "UNWIND $group_ids AS gid\n"
        "MATCH (g:Gene)-[:Gene_in_ortholog_group]->(og:OrthologGroup {id: gid})\n"
        "MATCH (e:Experiment)-[r:Changes_expression_of]->(g)\n"
        f"{where_block}"
        "WITH og, e,\n"
        "     r.time_point AS tp,\n"
        "     r.time_point_hours AS tph,\n"
        "     r.time_point_order AS tpo,\n"
        "     r.growth_phase AS gp,\n"
        "     collect(DISTINCT g.locus_tag) AS genes,\n"
        "     collect(r.expression_status) AS statuses\n"
        "RETURN og.id AS group_id,\n"
        "       og.consensus_gene_name AS consensus_gene_name,\n"
        "       og.consensus_product AS consensus_product,\n"
        "       e.id AS experiment_id,\n"
        "       e.treatment_type AS treatment_type,\n"
        "       coalesce(e.background_factors, []) AS background_factors,\n"
        "       e.organism_name AS organism_name,\n"
        "       e.coculture_partner AS coculture_partner,\n"
        "       e.control_timing AS control_timing,\n"
        "       tp AS timepoint,\n"
        "       tph AS timepoint_hours,\n"
        "       tpo AS timepoint_order,\n"
        "       gp AS growth_phase,\n"
        "       size(genes) AS genes_with_expression,\n"
        "       size([s IN statuses WHERE s = 'significant_up']) AS significant_up,\n"
        "       size([s IN statuses WHERE s = 'significant_down']) AS significant_down,\n"
        "       size([s IN statuses WHERE s = 'not_significant']) AS not_significant"
        f"{verbose_cols}\n"
        "ORDER BY og.id ASC, e.id ASC, tpo ASC\n"
    )
    if offset:
        cypher += "SKIP $offset\n"
    if limit is not None:
        cypher += "LIMIT $limit"
    return cypher, params


# ---------------------------------------------------------------------------
# Differential expression by ortholog — membership counts
# ---------------------------------------------------------------------------


def build_differential_expression_by_ortholog_membership_counts(
    *,
    group_ids: list[str],
    organism_names: list[str] | None = None,
) -> tuple[str, dict]:
    """Gene counts per ortholog group per organism (no expression filter).

    RETURN keys: group_id, organism_name, total_genes.
    """
    params: dict = {"group_ids": group_ids, "organism_names": organism_names}

    cypher = (
        "UNWIND $group_ids AS gid\n"
        "MATCH (g:Gene)-[:Gene_in_ortholog_group]->(og:OrthologGroup {id: gid})\n"
        "WHERE ($organism_names IS NULL OR g.organism_name IN $organism_names)\n"
        "RETURN og.id AS group_id,\n"
        "       g.organism_name AS organism_name,\n"
        "       count(g) AS total_genes\n"
        "ORDER BY og.id ASC, g.organism_name ASC"
    )
    return cypher, params


# ---------------------------------------------------------------------------
# Differential expression by ortholog — diagnostics
# ---------------------------------------------------------------------------


def _build_de_by_ortholog_organism_diagnostics(
    *,
    group_ids: list[str],
    organism_inputs: list[dict] | None,
    experiment_ids: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
) -> tuple[str, dict]:
    """Per-input organism diagnostics for differential_expression_by_ortholog.

    ``organism_inputs``: one entry per raw ``organisms`` input, in input
    order, pre-resolved by the api layer as
    ``{"input": <raw entry>, "names": [<canonical organism_name>, ...]}``.

    - not_found_organisms: inputs whose ``names`` is empty.
    - not_matched_organisms: inputs with names but no expression edge (under
      the other filters) on a gene of those organisms in ``group_ids``.

    RETURN keys: not_found_organisms, not_matched_organisms (input order).
    """
    # Build expression WHERE conditions WITHOUT organism filter
    conditions_no_org, params = _differential_expression_by_ortholog_where(
        organism_names=None, experiment_ids=experiment_ids,
        direction=direction, significant_only=significant_only,
        growth_phases=growth_phases,
        treatment_type=treatment_type, background_factors=background_factors,
        exclude_low_signal=exclude_low_signal,
    )
    params["group_ids"] = group_ids
    params["organism_inputs"] = organism_inputs

    expression_where = (
        "\nWHERE " + " AND ".join(conditions_no_org)
        if conditions_no_org else ""
    )

    cypher = (
        "UNWIND range(0, size(coalesce($organism_inputs, [])) - 1) AS i\n"
        "WITH i, $organism_inputs[i] AS oi\n"
        "OPTIONAL MATCH (og:OrthologGroup)<-[:Gene_in_ortholog_group]-(g:Gene)\n"
        "WHERE size(oi.names) > 0\n"
        "  AND og.id IN $group_ids\n"
        "  AND g.organism_name IN oi.names\n"
        "OPTIONAL MATCH (e:Experiment)-[r:Changes_expression_of]->(g)"
        f"{expression_where}\n"
        "WITH i, oi, count(r) AS matched_count\n"
        "ORDER BY i\n"
        "WITH collect(CASE WHEN size(oi.names) = 0\n"
        "             THEN oi.input END) AS nf_raw,\n"
        "     collect(CASE WHEN size(oi.names) > 0 AND matched_count = 0\n"
        "             THEN oi.input END) AS nm_raw\n"
        "RETURN [x IN nf_raw WHERE x IS NOT NULL] AS not_found_organisms,\n"
        "       [x IN nm_raw WHERE x IS NOT NULL] AS not_matched_organisms"
    )
    return cypher, params


def _build_de_by_ortholog_experiment_diagnostics(
    *,
    group_ids: list[str],
    experiment_ids: list[str],
    organism_names: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
) -> tuple[str, dict]:
    """Validate experiment IDs against KG + expression in ortholog groups.

    RETURN keys: not_found_experiments, not_matched_experiments.
    """
    # Build WHERE conditions WITHOUT experiment_ids filter (already via UNWIND)
    conditions_no_eid, params = _differential_expression_by_ortholog_where(
        organism_names=organism_names, experiment_ids=None,
        direction=direction, significant_only=significant_only,
        growth_phases=growth_phases,
        treatment_type=treatment_type, background_factors=background_factors,
        exclude_low_signal=exclude_low_signal,
    )
    params["group_ids"] = group_ids
    params["experiment_ids"] = experiment_ids

    # Additional AND conditions for organism + expression filters
    extra_and = (
        " AND " + " AND ".join(conditions_no_eid)
        if conditions_no_eid else ""
    )

    cypher = (
        "WITH $experiment_ids AS eid_inputs\n"
        "UNWIND CASE WHEN eid_inputs IS NULL THEN [null]\n"
        "       ELSE eid_inputs END AS eid\n"
        "OPTIONAL MATCH (e:Experiment {id: eid})\n"
        "WITH eid, e, CASE WHEN e IS NULL THEN true ELSE false END AS missing\n"
        "OPTIONAL MATCH (e)-[r:Changes_expression_of]->(g:Gene)"
        "-[:Gene_in_ortholog_group]->(og:OrthologGroup)\n"
        "WHERE NOT missing AND og.id IN $group_ids"
        f"{extra_and}\n"
        "WITH eid, missing, count(r) AS matched_count\n"
        "WITH collect(CASE WHEN missing THEN eid END) AS nf_raw,\n"
        "     collect(CASE WHEN NOT missing AND matched_count = 0\n"
        "             THEN eid END) AS nm_raw\n"
        "RETURN [x IN nf_raw WHERE x IS NOT NULL] AS not_found_experiments,\n"
        "       [x IN nm_raw WHERE x IS NOT NULL] AS not_matched_experiments"
    )
    return cypher, params


def build_differential_expression_by_ortholog_diagnostics(
    *,
    group_ids: list[str],
    organism_inputs: list[dict] | None = None,
    experiment_ids: list[str] | None = None,
    direction: str | None = None,
    significant_only: bool = False,
    growth_phases: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    exclude_low_signal: bool = False,
) -> list[tuple[str, dict]] | None:
    """Build diagnostic queries for differential_expression_by_ortholog.

    ``organism_inputs``: per raw ``organisms`` input, ``{"input": raw,
    "names": [canonical...]}`` in input order (pre-resolved by the api
    layer); None = no organisms filter.

    Returns None when both organism_inputs and experiment_ids are None.
    Otherwise returns a list of (cypher, params) tuples — one per
    diagnostic sub-query that needs to run. The experiment sub-query
    filters on the first-seen union of all resolved names.
    """
    if organism_inputs is None and experiment_ids is None:
        return None

    organism_names: list[str] | None = None
    if organism_inputs is not None:
        organism_names = []
        for entry in organism_inputs:
            for name in entry.get("names") or []:
                if name not in organism_names:
                    organism_names.append(name)

    queries: list[tuple[str, dict]] = []
    if organism_inputs is not None:
        queries.append(_build_de_by_ortholog_organism_diagnostics(
            group_ids=group_ids, organism_inputs=organism_inputs,
            experiment_ids=experiment_ids, direction=direction,
            significant_only=significant_only, growth_phases=growth_phases,
            treatment_type=treatment_type,
            background_factors=background_factors,
            exclude_low_signal=exclude_low_signal,
        ))
    if experiment_ids is not None:
        queries.append(_build_de_by_ortholog_experiment_diagnostics(
            group_ids=group_ids, experiment_ids=experiment_ids,
            organism_names=organism_names, direction=direction,
            significant_only=significant_only, growth_phases=growth_phases,
            treatment_type=treatment_type,
            background_factors=background_factors,
            exclude_low_signal=exclude_low_signal,
        ))
    return queries


# ---------------------------------------------------------------------------
# gene_response_profile helpers
# ---------------------------------------------------------------------------

def _gene_response_profile_where(
    *,
    organism_name: str | None = None,
    treatment_types: list[str] | None = None,
    background_factors: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    experiment_alias: str = "e",
) -> tuple[list[str], dict]:
    """Build WHERE conditions + params shared by gene_response_profile builders."""
    conditions: list[str] = []
    params: dict = {}
    if organism_name:
        conditions.append(f"{experiment_alias}.organism_name = $organism_name")
        params["organism_name"] = organism_name
    if treatment_types:
        conditions.append(
            f"ANY(t IN {experiment_alias}.treatment_type"
            f" WHERE toLower(t) IN $treatment_types)"
        )
        params["treatment_types"] = [t.lower() for t in treatment_types]
    if background_factors:
        conditions.append(
            f"ANY(bf IN coalesce({experiment_alias}.background_factors, [])"
            f" WHERE toLower(bf) IN $background_factors)"
        )
        params["background_factors"] = [bf.lower() for bf in background_factors]
    if experiment_ids:
        conditions.append(f"{experiment_alias}.id IN $experiment_ids")
        params["experiment_ids"] = experiment_ids
    return conditions, params


def _group_key_expr(
    group_by: str, alias: str = "e", edge_alias: str = "r",
) -> tuple[str, str]:
    """Return (unwind_clause, group_key_expr) for the group key.

    When group_by='treatment_type', returns an UNWIND clause because
    treatment_type is an array property. The UNWIND must be inserted
    after the MATCH that introduces the experiment alias.

    group_by='timepoint' keys on `<experiment_id>|<time_point_order>` read
    from the Changes_expression_of edge (`edge_alias`); a null order keys
    as `<experiment_id>|na` so the group is never silently dropped.
    """
    if group_by == "treatment_type":
        return (
            f"UNWIND coalesce({alias}.treatment_type, ['unknown']) AS _tt\n",
            "_tt",
        )
    elif group_by == "experiment":
        return ("", f"{alias}.id")
    elif group_by == "timepoint":
        return (
            "",
            f"{alias}.id + '|' + coalesce(toString({edge_alias}.time_point_order), 'na')",
        )
    else:
        raise ValueError(
            "group_by must be one of 'treatment_type', 'experiment', "
            f"'timepoint', got '{group_by}'"
        )


def build_gene_response_profile_envelope(
    *,
    locus_tags: list[str],
    organism_name: str,
    treatment_types: list[str] | None = None,
    background_factors: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    group_by: str = "treatment_type",
    exclude_low_signal: bool = False,
) -> tuple[str, dict]:
    """Build envelope query for gene_response_profile.

    organism_name is required (resolved by API before calling).

    RETURN keys: found_genes (list), has_expression (list), has_significant (list),
    has_any_edge (list), group_totals (list of {group_key, experiments, timepoints,
    table_scopes, experiment_ids}; group_by='timepoint' entries — one per
    experiment x listed time point, `<experiment_id>|<order>`, or
    `<experiment_id>|na` when the experiment lists no time_point_orders —
    also carry experiment_id, timepoint, timepoint_order, timepoint_hours,
    with experiments = timepoints = 1).

    `has_any_edge` reports Changes_expression_of edge existence scoped only to
    organism_name — NOT experiment_ids / treatment_types /
    background_factors. A gene with edges that the filters exclude (a
    vocabulary typo, or experiments that don't report it) is `filtered_out`,
    never `no_expression` ("no edge at all in the organism").

    found_gene_meta: one {locus_tag, gene_name, product, gene_category} per
    found gene, so genes without surviving edges still get a result row.

    Also returns experiment_ids (distinct experiments with a matching edge on
    a found gene — the experiments that contribute rows).
    exclude_low_signal: has_expression / has_significant / experiment_ids
    skip edges carrying low_signal_reason; adds low_signal_excluded_count
    (edges on found genes under the filters that the exclusion dropped).
    has_any_edge and group_totals stay structural.
    """
    unwind2, gk2 = _group_key_expr(group_by, alias="e2")

    conditions_e, params = _gene_response_profile_where(
        organism_name=organism_name, treatment_types=treatment_types,
        background_factors=background_factors,
        experiment_ids=experiment_ids, experiment_alias="e",
    )
    params["locus_tags"] = locus_tags
    where_e = " AND " + " AND ".join(conditions_e) if conditions_e else ""
    if exclude_low_signal:
        where_e_ls = where_e + " AND r.low_signal_reason IS NULL"
        conditions_e5, _ = _gene_response_profile_where(
            organism_name=organism_name, treatment_types=treatment_types,
            background_factors=background_factors,
            experiment_ids=experiment_ids, experiment_alias="e5",
        )
        where_e5 = "".join(" AND " + c for c in conditions_e5)
        excluded_block = (
            "OPTIONAL MATCH (e5:Experiment)-[r5:Changes_expression_of]->(g5:Gene)\n"
            f"WHERE g5.locus_tag IN found_genes{where_e5}"
            " AND r5.low_signal_reason IS NOT NULL\n"
            "WITH found_genes, found_gene_meta, has_expression, has_significant, experiment_ids,\n"
            "     count(r5) AS low_signal_excluded_count\n"
            "\n"
        )
        excl_carry = ", low_signal_excluded_count"
    else:
        where_e_ls = where_e
        excluded_block = ""
        excl_carry = ""

    conditions_any, params_any = _gene_response_profile_where(
        organism_name=organism_name, treatment_types=None,
        background_factors=None,
        experiment_ids=None, experiment_alias="e3",
    )
    params.update(params_any)
    where_any = " AND " + " AND ".join(conditions_any) if conditions_any else ""

    conditions_e2, _ = _gene_response_profile_where(
        organism_name=organism_name, treatment_types=treatment_types,
        background_factors=background_factors,
        experiment_ids=experiment_ids, experiment_alias="e2",
    )
    where_e2 = "WHERE " + " AND ".join(conditions_e2)

    carry = (
        "found_genes, found_gene_meta, has_expression, has_significant,"
        f" has_any_edge,\n     experiment_ids{excl_carry}"
    )
    if group_by == "timepoint":
        # One total per (experiment, listed time point). An experiment with
        # null or empty time_point_orders emits one `<id>|na` total; [null] keeps the
        # row alive when no experiment matches (CASE drops it from collect).
        totals_block = (
            f"WITH {carry},\n"
            "     collect(DISTINCT e2) AS tp_experiments\n"
            "UNWIND CASE WHEN size(tp_experiments) = 0 THEN [null]"
            " ELSE tp_experiments END AS e2\n"
            f"WITH {carry}, e2, CASE WHEN size(coalesce(e2.time_point_orders, []))"
            " = 0 THEN [null] ELSE e2.time_point_orders END AS _tpos\n"
            "UNWIND range(0, size(_tpos) - 1) AS _tpi\n"
            f"WITH {carry}, e2, _tpi,"
            " _tpos[_tpi] AS _tpo,"
            " coalesce(e2.time_point_hours, [])[_tpi] AS _tph\n"
            f"WITH {carry},\n"
            "     collect(CASE WHEN e2 IS NULL THEN null ELSE"
            " {group_key: e2.id + '|' + coalesce(toString(_tpo), 'na'),"
            " experiments: 1, timepoints: 1,"
            " table_scopes: [e2.table_scope],"
            " experiment_ids: [e2.id],"
            " experiment_id: e2.id,"
            " timepoint: coalesce(e2.time_point_labels, [])[_tpi],"
            " timepoint_order: _tpo,"
            " timepoint_hours: CASE WHEN _tph = -1.0 THEN null ELSE _tph END}"
            " END) AS group_totals\n"
        )
    else:
        totals_block = (
            f"{unwind2}"
            f"WITH {carry},\n"
            f"     {gk2} AS group_key,\n"
            "     collect(DISTINCT e2) AS group_experiments\n"
            f"WITH {carry},\n"
            "     collect({group_key: group_key,"
            " experiments: size(group_experiments),"
            " timepoints: reduce(s = 0, exp IN group_experiments |"
            " s + COALESCE(exp.time_point_count, 1)),"
            " table_scopes: apoc.coll.toSet([exp IN group_experiments |"
            " exp.table_scope]),"
            " experiment_ids: [exp IN group_experiments | exp.id]})"
            " AS group_totals\n"
        )

    cypher = (
        "MATCH (g:Gene)\n"
        "WHERE g.locus_tag IN $locus_tags\n"
        "WITH collect(g.locus_tag) AS found_genes,\n"
        "     collect({locus_tag: g.locus_tag, gene_name: g.gene_name,"
        " product: g.product, gene_category: g.gene_category})"
        " AS found_gene_meta\n"
        "\n"
        "OPTIONAL MATCH (e:Experiment)-[r:Changes_expression_of]->(g2:Gene)\n"
        f"WHERE g2.locus_tag IN found_genes{where_e_ls}\n"
        "WITH found_genes, found_gene_meta,\n"
        "     collect(DISTINCT g2.locus_tag) AS has_expression,\n"
        "     collect(DISTINCT CASE WHEN r.expression_status IN"
        " ['significant_up', 'significant_down']"
        " THEN g2.locus_tag END) AS has_significant,\n"
        "     collect(DISTINCT e.id) AS experiment_ids\n"
        "\n"
        f"{excluded_block}"
        "OPTIONAL MATCH (e3:Experiment)-[:Changes_expression_of]->(g4:Gene)\n"
        f"WHERE g4.locus_tag IN found_genes{where_any}\n"
        f"WITH found_genes, found_gene_meta, has_expression, has_significant, experiment_ids{excl_carry},\n"
        "     collect(DISTINCT g4.locus_tag) AS has_any_edge\n"
        "\n"
        "OPTIONAL MATCH (e2:Experiment)-[:Changes_expression_of]->(:Gene)\n"
        f"{where_e2}\n"
        f"{totals_block}"
        "RETURN found_genes, found_gene_meta,"
        " has_expression, has_significant, has_any_edge, group_totals,"
        f" experiment_ids{excl_carry}"
    )
    return cypher, params


def build_gene_response_profile_edge_keys(
    *,
    locus_tags: list[str],
    experiment_ids: list[str],
) -> tuple[str, dict]:
    """Every (experiment, time point) where each gene has an expression edge,
    low-signal edges included.

    Used by paralog_aware when exclude_low_signal=True: a group whose only
    edges for the gene are low-signal is missing from the profile but the
    gene is in that table, so it must not be relabelled paralog_reported.

    RETURN keys: locus_tag, edge_keys (list of {experiment_id,
    timepoint_order}).
    """
    cypher = (
        "MATCH (e:Experiment)-[r:Changes_expression_of]->(g:Gene)\n"
        "WHERE g.locus_tag IN $locus_tags AND e.id IN $experiment_ids\n"
        "RETURN g.locus_tag AS locus_tag,\n"
        "       collect(DISTINCT {experiment_id: e.id,"
        " timepoint_order: r.time_point_order}) AS edge_keys\n"
        "ORDER BY locus_tag"
    )
    return cypher, {"locus_tags": locus_tags, "experiment_ids": experiment_ids}


def build_gene_response_profile(
    *,
    locus_tags: list[str],
    organism_name: str,
    treatment_types: list[str] | None = None,
    background_factors: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    group_by: str = "treatment_type",
    exclude_low_signal: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build two-pass aggregation query for gene_response_profile.

    Pass 1: compute per-gene sort keys (breadth/depth/timepoints), sort and paginate.
    Pass 2: group by experiment first (experiments_up/down), then flatten for rank/log2fc.

    RETURN keys: locus_tag, gene_name, product, gene_category, group_key,
    experiments_tested, experiments_up, experiments_down, timepoints_tested,
    timepoints_up, timepoints_down, rank_ups (list), rank_downs (list),
    log2fcs_up (list), log2fcs_down (list), experiment_ids (list — the
    experiments behind this gene x group row). group_by='timepoint' adds
    experiment_id, timepoint, timepoint_order, timepoint_hours (the group's
    single experiment x time point; hours None when the KG has none).
    Rows are ordered by pass 1's breadth keys (groups_responded,
    experiments_responded, timepoints_responded DESC), then locus_tag,
    group_key — so each gene's rows are contiguous, broadest gene first.
    exclude_low_signal: both passes drop edges carrying low_signal_reason;
    precomputed ranks are read as stored (not recomputed).
    """
    unwind, gk = _group_key_expr(group_by)

    conditions, params = _gene_response_profile_where(
        organism_name=organism_name, treatment_types=treatment_types,
        background_factors=background_factors,
        experiment_ids=experiment_ids,
    )
    params["locus_tags"] = locus_tags
    conditions.append("g.locus_tag IN $locus_tags")

    pass2_conditions, _ = _gene_response_profile_where(
        organism_name=organism_name, treatment_types=treatment_types,
        background_factors=background_factors,
        experiment_ids=experiment_ids,
    )
    if exclude_low_signal:
        conditions.append("r.low_signal_reason IS NULL")
        pass2_conditions.append("r.low_signal_reason IS NULL")
    where_block = "WHERE " + " AND ".join(conditions) + "\n"
    pass2_where = (
        "WHERE " + " AND ".join(pass2_conditions) + "\n"
        if pass2_conditions else ""
    )

    pagination = ""
    if offset:
        pagination += "\nSKIP $offset"
        params["offset"] = offset
    if limit is not None:
        pagination += "\nLIMIT $limit"
        params["limit"] = limit

    breadth = (
        "g, groups_responded, experiments_responded, timepoints_responded"
    )
    if group_by == "timepoint":
        # one experiment x time point per group: read its fields off the
        # first edge (all edges of the group share them)
        tp_return = (
            ",\n"
            "       experiment_ids[0] AS experiment_id,\n"
            "       all_edges[0].time_point AS timepoint,\n"
            "       all_edges[0].time_point_order AS timepoint_order,\n"
            "       CASE WHEN all_edges[0].time_point_hours = -1.0 THEN null"
            " ELSE all_edges[0].time_point_hours END AS timepoint_hours"
        )
    else:
        tp_return = ""

    cypher = (
        "MATCH (e:Experiment)-[r:Changes_expression_of]->(g:Gene)\n"
        f"{where_block}"
        f"{unwind}"
        "WITH g,\n"
        "     count(DISTINCT CASE"
        " WHEN r.expression_status IN ['significant_up', 'significant_down']"
        f" THEN {gk} END) AS groups_responded,\n"
        "     count(DISTINCT CASE"
        " WHEN r.expression_status IN ['significant_up', 'significant_down']"
        " THEN e.id END) AS experiments_responded,\n"
        "     sum(CASE"
        " WHEN r.expression_status IN ['significant_up', 'significant_down']"
        " THEN 1 ELSE 0 END) AS timepoints_responded\n"
        "ORDER BY groups_responded DESC,"
        " experiments_responded DESC,"
        " timepoints_responded DESC,"
        " g.locus_tag ASC"
        f"{pagination}\n"
        "\n"
        f"WITH {breadth}\n"
        "MATCH (e:Experiment)-[r:Changes_expression_of]->(g)\n"
        f"{pass2_where}"
        f"{unwind}"
        f"WITH {breadth}, {gk} AS group_key, e.id AS eid,"
        " collect(r) AS exp_edges\n"
        f"WITH {breadth}, group_key,\n"
        "     count(eid) AS experiments_tested,\n"
        "     count(CASE WHEN ANY(x IN exp_edges"
        " WHERE x.expression_status = 'significant_up')"
        " THEN 1 END) AS experiments_up,\n"
        "     count(CASE WHEN ANY(x IN exp_edges"
        " WHERE x.expression_status = 'significant_down')"
        " THEN 1 END) AS experiments_down,\n"
        "     reduce(acc = [], edges IN collect(exp_edges)"
        " | acc + edges) AS all_edges,\n"
        "     collect(eid) AS experiment_ids\n"
        "RETURN g.locus_tag AS locus_tag,\n"
        "       g.gene_name AS gene_name,\n"
        "       g.product AS product,\n"
        "       g.gene_category AS gene_category,\n"
        "       group_key,\n"
        "       experiments_tested,\n"
        "       experiments_up,\n"
        "       experiments_down,\n"
        "       size(all_edges) AS timepoints_tested,\n"
        "       size([x IN all_edges"
        " WHERE x.expression_status = 'significant_up'])"
        " AS timepoints_up,\n"
        "       size([x IN all_edges"
        " WHERE x.expression_status = 'significant_down'])"
        " AS timepoints_down,\n"
        "       [x IN all_edges"
        " WHERE x.expression_status = 'significant_up'"
        " | x.rank_up] AS rank_ups,\n"
        "       [x IN all_edges"
        " WHERE x.expression_status = 'significant_down'"
        " | x.rank_down] AS rank_downs,\n"
        "       [x IN all_edges"
        " WHERE x.expression_status = 'significant_up'"
        " | x.log2_fold_change] AS log2fcs_up,\n"
        "       [x IN all_edges"
        " WHERE x.expression_status = 'significant_down'"
        " | x.log2_fold_change] AS log2fcs_down,\n"
        f"       experiment_ids{tp_return}\n"
        "ORDER BY groups_responded DESC, experiments_responded DESC,"
        " timepoints_responded DESC, locus_tag ASC, group_key ASC"
    )
    return cypher, params


# ---------------------------------------------------------------------------
# Gene cluster builders
# ---------------------------------------------------------------------------



# ---------------------------------------------------------------------------
# ClusteringAnalysis builders
# ---------------------------------------------------------------------------


def _clustering_analysis_where(
    *,
    organism_names: list[str] | None = None,
    cluster_type: str | None = None,
    treatment_type: list[str] | None = None,
    omics_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
) -> tuple[list[str], dict]:
    """Build ClusteringAnalysis filter conditions + params.

    omics_type mirrors the fragment _list_experiments_where uses for the
    same filter (toUpper(...) IN an uppercased list param).
    """
    conditions: list[str] = []
    params: dict = {}
    if organism_names is not None:
        # Exact canonical names, pre-resolved by the api layer ([] → 0 rows).
        conditions.append("ca.organism_name IN $organism_names")
        params["organism_names"] = organism_names
    if cluster_type is not None:
        conditions.append("ca.cluster_type = $cluster_type")
        params["cluster_type"] = cluster_type
    if treatment_type is not None:
        conditions.append(
            "ANY(tt IN ca.treatment_type WHERE toLower(tt) IN $treatment_type)"
        )
        params["treatment_type"] = [t.lower() for t in treatment_type]
    if omics_type:
        conditions.append("toUpper(ca.omics_type) IN $omics_types")
        params["omics_types"] = [t.upper() for t in omics_type]
    if background_factors is not None:
        conditions.append(
            "ANY(bf IN coalesce(ca.background_factors, [])"
            " WHERE toLower(bf) IN $background_factors)"
        )
        params["background_factors"] = [bf.lower() for bf in background_factors]
    if growth_phases is not None:
        conditions.append(
            "ANY(gp IN coalesce(ca.growth_phases, [])"
            " WHERE toLower(gp) IN $growth_phases)"
        )
        params["growth_phases"] = [gp.lower() for gp in growth_phases]
    return conditions, params


def build_clustering_analysis_experiments(
    *,
    analysis_id: str,
) -> tuple[str, dict]:
    """Experiments a clustering analysis was built from (always one row).

    RETURN keys: experiment_ids (list[str], sorted; [] when the analysis
    has no ExperimentHasClusteringAnalysis edge or does not exist).
    """
    cypher = (
        "OPTIONAL MATCH (e:Experiment)-[:ExperimentHasClusteringAnalysis]->"
        "(:ClusteringAnalysis {id: $analysis_id})\n"
        "WITH e ORDER BY e.id\n"
        "RETURN collect(DISTINCT e.id) AS experiment_ids"
    )
    return cypher, {"analysis_id": analysis_id}


def build_list_clustering_analyses_summary(
    *,
    search_text: str | None = None,
    organism_names: list[str] | None = None,
    cluster_type: str | None = None,
    treatment_type: list[str] | None = None,
    omics_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    publication_doi: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    analysis_ids: list[str] | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for list_clustering_analyses.

    RETURN keys: total_entries, total_matching, by_organism,
    by_cluster_type, by_treatment_type, by_background_factors,
    by_omics_type, by_growth_phase.
    When search_text: adds score_max, score_median.
    """
    conditions, params = _clustering_analysis_where(
        organism_names=organism_names, cluster_type=cluster_type,
        treatment_type=treatment_type, omics_type=omics_type,
        background_factors=background_factors, growth_phases=growth_phases,
    )

    if search_text is not None:
        params["search_text"] = search_text
        match_block = (
            "CALL db.index.fulltext.queryNodes('clusteringAnalysisFullText', $search_text)\n"
            "YIELD node AS ca, score\n"
        )
        score_cols = (
            ",\n     max(score) AS score_max"
            ",\n     percentileDisc(score, 0.5) AS score_median"
        )
        score_return = ", score_max, score_median"
    else:
        match_block = "MATCH (ca:ClusteringAnalysis)\n"
        score_cols = ""
        score_return = ""

    if publication_doi is not None:
        match_block += "MATCH (pub:Publication)-[:PublicationHasClusteringAnalysis]->(ca)\n"
        conditions.append("pub.doi IN $publication_doi")
        params["publication_doi"] = publication_doi

    if experiment_ids is not None:
        match_block += "MATCH (exp:Experiment)-[:ExperimentHasClusteringAnalysis]->(ca)\n"
        conditions.append("exp.id IN $experiment_ids")
        params["experiment_ids"] = experiment_ids

    if analysis_ids is not None:
        conditions.append("ca.id IN $analysis_ids")
        params["analysis_ids"] = analysis_ids

    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""

    cypher = (
        f"{match_block}"
        f"{where_block}"
        "WITH collect(ca.organism_name) AS organisms,\n"
        "     collect(ca.cluster_type) AS cluster_types,\n"
        "     apoc.coll.flatten(collect(coalesce(ca.treatment_type, []))) AS treatment_types,\n"
        "     apoc.coll.flatten(collect(coalesce(ca.background_factors, []))) AS background_factors_flat,\n"
        "     collect(ca.omics_type) AS omics_types,\n"
        "     apoc.coll.flatten(collect(coalesce(ca.growth_phases, []))) AS growth_phases_flat,\n"
        f"     count(ca) AS total_matching{score_cols}\n"
        "CALL { MATCH (all_ca:ClusteringAnalysis) RETURN count(all_ca) AS total_entries }\n"
        "RETURN total_entries, total_matching,\n"
        "       apoc.coll.frequencies(organisms) AS by_organism,\n"
        "       apoc.coll.frequencies(cluster_types) AS by_cluster_type,\n"
        "       apoc.coll.frequencies(treatment_types) AS by_treatment_type,\n"
        "       apoc.coll.frequencies(background_factors_flat) AS by_background_factors,\n"
        "       apoc.coll.frequencies(omics_types) AS by_omics_type,\n"
        f"       apoc.coll.frequencies(growth_phases_flat) AS by_growth_phase{score_return}"
    )
    return cypher, params


def build_list_clustering_analyses(
    *,
    search_text: str | None = None,
    organism_names: list[str] | None = None,
    cluster_type: str | None = None,
    treatment_type: list[str] | None = None,
    omics_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    publication_doi: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    analysis_ids: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for list_clustering_analyses.

    RETURN keys (compact): analysis_id, name, organism_name, cluster_method,
    cluster_type, cluster_count, total_gene_count, treatment_type,
    background_factors, growth_phases, omics_type, experiment_ids, clusters.
    When search_text: adds score.
    RETURN keys (verbose): adds treatment, light_condition, experimental_context.
    Inline clusters (compact): cluster_id, name, member_count.
    Inline clusters (verbose): adds functional_description, expression_dynamics,
    temporal_pattern.
    """
    conditions, params = _clustering_analysis_where(
        organism_names=organism_names, cluster_type=cluster_type,
        treatment_type=treatment_type, omics_type=omics_type,
        background_factors=background_factors, growth_phases=growth_phases,
    )

    if search_text is not None:
        params["search_text"] = search_text
        match_block = (
            "CALL db.index.fulltext.queryNodes('clusteringAnalysisFullText', $search_text)\n"
            "YIELD node AS ca, score\n"
        )
        score_col = ",\n       score"
        order_prefix = "score DESC, "
    else:
        match_block = "MATCH (ca:ClusteringAnalysis)\n"
        score_col = ""
        order_prefix = ""

    if publication_doi is not None:
        match_block += "MATCH (pub:Publication)-[:PublicationHasClusteringAnalysis]->(ca)\n"
        conditions.append("pub.doi IN $publication_doi")
        params["publication_doi"] = publication_doi

    if experiment_ids is not None:
        match_block += "MATCH (exp:Experiment)-[:ExperimentHasClusteringAnalysis]->(ca)\n"
        conditions.append("exp.id IN $experiment_ids")
        params["experiment_ids"] = experiment_ids

    if analysis_ids is not None:
        conditions.append("ca.id IN $analysis_ids")
        params["analysis_ids"] = analysis_ids

    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""

    verbose_cols = ""
    if verbose:
        verbose_cols = (
            ",\n       ca.treatment AS treatment"
            ",\n       ca.light_condition AS light_condition"
            ",\n       ca.experimental_context AS experimental_context"
        )

    # Inline cluster subquery — compact or verbose
    if verbose:
        cluster_collect = (
            "collect({cluster_id: gc.id, name: gc.name,"
            " member_count: gc.member_count,"
            " functional_description: gc.functional_description,"
            " expression_dynamics: gc.expression_dynamics,"
            " temporal_pattern: gc.temporal_pattern}) AS clusters"
        )
    else:
        cluster_collect = (
            "collect({cluster_id: gc.id, name: gc.name,"
            " member_count: gc.member_count}) AS clusters"
        )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    score_with = ", score" if search_text is not None else ""

    cypher = (
        f"{match_block}"
        f"{where_block}"
        # Collect experiment IDs (OPTIONAL — edge may not exist)
        "OPTIONAL MATCH (exp_link:Experiment)-[:ExperimentHasClusteringAnalysis]->(ca)\n"
        f"WITH ca{score_with},\n"
        "     collect(DISTINCT exp_link.id) AS experiment_ids\n"
        # Collect inline clusters
        "OPTIONAL MATCH (ca)-[:ClusteringAnalysisHasGeneCluster]->(gc:GeneCluster)\n"
        f"WITH ca{score_with}, experiment_ids,\n"
        f"     {cluster_collect}\n"
        "RETURN ca.id AS analysis_id, ca.name AS name,\n"
        "       ca.organism_name AS organism_name,\n"
        "       ca.cluster_method AS cluster_method,\n"
        "       ca.cluster_type AS cluster_type,\n"
        "       ca.cluster_count AS cluster_count,\n"
        "       ca.total_gene_count AS total_gene_count,\n"
        "       ca.treatment_type AS treatment_type,\n"
        "       coalesce(ca.background_factors, []) AS background_factors,\n"
        "       coalesce(ca.growth_phases, []) AS growth_phases,\n"
        "       ca.omics_type AS omics_type,\n"
        f"       experiment_ids, clusters{score_col}{verbose_cols}\n"
        f"ORDER BY {order_prefix}ca.organism_name, ca.name{skip_clause}{limit_clause}"
    )
    return cypher, params


def build_gene_clusters_by_gene_summary(
    *,
    locus_tags: list[str],
    cluster_type: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    publication_doi: list[str] | None = None,
    analysis_ids: list[str] | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for gene_clusters_by_gene.

    Joins through ClusteringAnalysis for analysis fields and filters.

    RETURN keys: total_matching, total_clusters,
    genes_with_clusters, genes_without_clusters,
    not_found, not_matched,
    by_cluster_type, by_treatment_type, by_background_factors,
    by_analysis, by_organism (row counts per g.organism_name).
    """
    params: dict = {"locus_tags": locus_tags}

    ca_conditions: list[str] = []
    if cluster_type is not None:
        ca_conditions.append("ca.cluster_type = $cluster_type")
        params["cluster_type"] = cluster_type
    if treatment_type is not None:
        ca_conditions.append(
            "ANY(tt IN ca.treatment_type WHERE toLower(tt) IN $treatment_type)")
        params["treatment_type"] = [t.lower() for t in treatment_type]
    if background_factors is not None:
        ca_conditions.append(
            "ANY(bf IN coalesce(ca.background_factors, [])"
            " WHERE toLower(bf) IN $background_factors)")
        params["background_factors"] = [bf.lower() for bf in background_factors]
    if analysis_ids is not None:
        ca_conditions.append("ca.id IN $analysis_ids")
        params["analysis_ids"] = analysis_ids

    pub_match = ""
    if publication_doi is not None:
        pub_match = "MATCH (pub:Publication)-[:PublicationHasClusteringAnalysis]->(ca)\n"
        ca_conditions.append("pub.doi IN $publication_doi")
        params["publication_doi"] = publication_doi

    ca_where = "WHERE " + " AND ".join(ca_conditions) + "\n" if ca_conditions else ""

    cypher = (
        "UNWIND $locus_tags AS lt\n"
        "OPTIONAL MATCH (g:Gene {locus_tag: lt})\n"
        "OPTIONAL MATCH (ca:ClusteringAnalysis)-[:ClusteringAnalysisHasGeneCluster]->"
        "(gc:GeneCluster)-[:Gene_in_gene_cluster]->(g)\n"
        f"{pub_match}"
        f"{ca_where}"
        "WITH lt, g, gc, ca\n"
        "WITH collect(DISTINCT CASE WHEN g IS NULL THEN lt END) AS nf_raw,\n"
        "     collect(DISTINCT CASE WHEN g IS NOT NULL AND gc IS NULL\n"
        "             THEN lt END) AS nm_raw,\n"
        "     collect(CASE WHEN gc IS NOT NULL THEN\n"
        "       {lt: lt, cid: gc.id, ct: ca.cluster_type,\n"
        "        tt: ca.treatment_type, bfs: ca.background_factors,\n"
        "        aid: ca.id, aname: ca.name, org: g.organism_name} END) AS rows\n"
        "WITH [x IN nf_raw WHERE x IS NOT NULL] AS not_found,\n"
        "     [x IN nm_raw WHERE x IS NOT NULL] AS not_matched,\n"
        "     rows\n"
        "WITH not_found, not_matched,\n"
        "     size(rows) AS total_matching,\n"
        "     size(apoc.coll.toSet([r IN rows | r.cid])) AS total_clusters,\n"
        "     size(apoc.coll.toSet([r IN rows | r.lt])) AS genes_with_clusters,\n"
        "     size($locus_tags) - size(apoc.coll.toSet([r IN rows | r.lt]))\n"
        "       - size([x IN not_found WHERE x IS NOT NULL]) AS genes_without_clusters,\n"
        "     apoc.coll.frequencies([r IN rows | r.ct]) AS by_cluster_type,\n"
        "     apoc.coll.frequencies(\n"
        "       apoc.coll.flatten([r IN rows | coalesce(r.tt, [])])) AS by_treatment_type,\n"
        "     apoc.coll.frequencies(\n"
        "       apoc.coll.flatten([r IN rows | coalesce(r.bfs, [])])) AS by_background_factors,\n"
        "     apoc.coll.frequencies([r IN rows | r.aid]) AS by_analysis,\n"
        "     apoc.coll.frequencies([r IN rows | r.org]) AS by_organism\n"
        "RETURN total_matching, total_clusters,\n"
        "       genes_with_clusters, genes_without_clusters,\n"
        "       not_found, not_matched,\n"
        "       by_cluster_type, by_treatment_type, by_background_factors,\n"
        "       by_analysis, by_organism"
    )
    return cypher, params


def build_gene_clusters_by_gene(
    *,
    locus_tags: list[str],
    cluster_type: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    publication_doi: list[str] | None = None,
    analysis_ids: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for gene_clusters_by_gene.

    Joins through ClusteringAnalysis for analysis fields and filters.

    RETURN keys (compact): locus_tag, gene_name, cluster_id, cluster_name,
    cluster_type, membership_score, analysis_id, analysis_name,
    treatment_type, background_factors.
    RETURN keys (verbose): adds organism_name, cluster_method, member_count,
    cluster_functional_description, cluster_expression_dynamics,
    cluster_temporal_pattern, treatment, light_condition,
    experimental_context, p_value.
    """
    params: dict = {"locus_tags": locus_tags}

    ca_conditions: list[str] = []
    if cluster_type is not None:
        ca_conditions.append("ca.cluster_type = $cluster_type")
        params["cluster_type"] = cluster_type
    if treatment_type is not None:
        ca_conditions.append(
            "ANY(tt IN ca.treatment_type WHERE toLower(tt) IN $treatment_type)")
        params["treatment_type"] = [t.lower() for t in treatment_type]
    if background_factors is not None:
        ca_conditions.append(
            "ANY(bf IN coalesce(ca.background_factors, [])"
            " WHERE toLower(bf) IN $background_factors)")
        params["background_factors"] = [bf.lower() for bf in background_factors]
    if analysis_ids is not None:
        ca_conditions.append("ca.id IN $analysis_ids")
        params["analysis_ids"] = analysis_ids

    pub_match = ""
    if publication_doi is not None:
        pub_match = "MATCH (pub:Publication)-[:PublicationHasClusteringAnalysis]->(ca)\n"
        ca_conditions.append("pub.doi IN $publication_doi")
        params["publication_doi"] = publication_doi

    ca_where = ""
    if ca_conditions:
        ca_where = "WHERE " + " AND ".join(ca_conditions) + "\n"

    verbose_cols = ""
    if verbose:
        verbose_cols = (
            ",\n       g.organism_name AS organism_name"
            ",\n       ca.cluster_method AS cluster_method"
            ",\n       gc.member_count AS member_count"
            ",\n       gc.functional_description AS cluster_functional_description"
            ",\n       gc.expression_dynamics AS cluster_expression_dynamics"
            ",\n       gc.temporal_pattern AS cluster_temporal_pattern"
            ",\n       ca.treatment AS treatment"
            ",\n       ca.light_condition AS light_condition"
            ",\n       ca.experimental_context AS experimental_context"
            ",\n       r.p_value AS p_value"
        )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    cypher = (
        "UNWIND $locus_tags AS lt\n"
        "MATCH (ca:ClusteringAnalysis)-[:ClusteringAnalysisHasGeneCluster]->"
        "(gc:GeneCluster)-[r:Gene_in_gene_cluster]->(g:Gene {locus_tag: lt})\n"
        f"{pub_match}"
        f"{ca_where}"
        "RETURN g.locus_tag AS locus_tag, g.gene_name AS gene_name,\n"
        "       gc.id AS cluster_id, gc.name AS cluster_name,\n"
        "       ca.cluster_type AS cluster_type,\n"
        "       r.membership_score AS membership_score,\n"
        "       ca.id AS analysis_id, ca.name AS analysis_name,\n"
        "       ca.treatment_type AS treatment_type,\n"
        f"       coalesce(ca.background_factors, []) AS background_factors{verbose_cols}\n"
        f"ORDER BY g.locus_tag, gc.id{skip_clause}{limit_clause}"
    )
    return cypher, params


def build_genes_in_cluster_summary(
    *,
    cluster_ids: list[str] | None = None,
    analysis_id: str | None = None,
    organism_names: list[str] | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for genes_in_cluster.

    Two entry modes:
    - cluster_ids: UNWIND specific cluster IDs (original mode)
    - analysis_id: match all clusters belonging to a ClusteringAnalysis

    RETURN keys: total_matching, by_organism, by_cluster,
    by_category_raw, not_found_clusters, not_matched_clusters.
    When analysis_id: also returns analysis_name, analysis_exists (bool —
    True iff a ClusteringAnalysis node with this id exists in the KG,
    independent of whether it has any GeneCluster / member genes; api/
    reports an unknown id as `not_found_analysis`, llm-review 2b.3 Task 5),
    ca_organism_name (the analysis's own `ClusteringAnalysis.organism_name`
    property — same convention `_clustering_analysis_where` filters on;
    api/ compares this against the resolved `organism_names` to
    decide `not_matched_organism`, rather than assuming any zero-row
    result means a mismatch, llm-review 2b.3 Task 5 controller fix).
    """
    params: dict = {"organism_names": organism_names}

    # Exact canonical names, pre-resolved by the api layer ([] → 0 rows).
    organism_filter = (
        "AND g.organism_name IN $organism_names\n"
        if organism_names is not None else ""
    )

    if analysis_id is not None:
        params["analysis_id"] = analysis_id
        # OPTIONAL MATCH split into two stages (rather than one MATCH with
        # a chained relationship pattern) so an unknown analysis_id and a
        # real analysis with zero GeneClusters remain distinguishable —
        # a plain MATCH on the whole path returns zero rows for BOTH cases,
        # losing the `ca IS NOT NULL` existence signal `not_found_analysis`
        # needs (llm-review 2b.3 Task 5). OPTIONAL MATCH on the bare
        # ClusteringAnalysis lookup always yields >=1 row even when nothing
        # matches, so `ca` (and therefore `analysis_exists`) survives the
        # aggregation below.
        match_block = (
            "OPTIONAL MATCH (ca:ClusteringAnalysis {id: $analysis_id})\n"
            "OPTIONAL MATCH (ca)-[:ClusteringAnalysisHasGeneCluster]->(gc:GeneCluster)\n"
            "WITH ca, gc, gc.id AS cid, ca.name AS analysis_name,\n"
            "     ca.organism_name AS ca_organism_name\n"
            "OPTIONAL MATCH (gc)-[r:Gene_in_gene_cluster]->(g:Gene)\n"
            f"WHERE g IS NOT NULL {organism_filter}"
            "WITH ca, cid, gc, g, analysis_name, ca_organism_name\n"
        )
        nf_nm_block = (
            "WITH ca, collect(CASE WHEN g IS NOT NULL THEN\n"
            "       {lt: g.locus_tag, org: g.organism_name,\n"
            "        cat: coalesce(g.gene_category, 'Unknown'),\n"
            "        cid: cid, cname: gc.name} END) AS rows,\n"
            "     head(collect(DISTINCT analysis_name)) AS analysis_name,\n"
            "     head(collect(DISTINCT ca_organism_name)) AS ca_organism_name\n"
        )
        return_suffix = (
            ",\n       analysis_name,\n       analysis_exists,"
            "\n       ca_organism_name"
        )
        not_found_block = (
            "WITH rows, analysis_name, ca_organism_name,\n"
            "     (ca IS NOT NULL) AS analysis_exists,\n"
            "     [] AS not_found_clusters, [] AS not_matched_clusters\n"
        )
    else:
        params["cluster_ids"] = cluster_ids
        match_block = (
            "UNWIND $cluster_ids AS cid\n"
            "OPTIONAL MATCH (gc:GeneCluster {id: cid})\n"
            "OPTIONAL MATCH (gc)-[r:Gene_in_gene_cluster]->(g:Gene)\n"
            f"WHERE g IS NOT NULL {organism_filter}"
            "WITH cid, gc, g\n"
        )
        nf_nm_block = (
            "WITH collect(DISTINCT CASE WHEN gc IS NULL THEN cid END) AS nf_raw,\n"
            "     collect(DISTINCT CASE WHEN gc IS NOT NULL AND g IS NULL\n"
            "             THEN cid END) AS nm_raw,\n"
            "     collect(CASE WHEN g IS NOT NULL THEN\n"
            "       {lt: g.locus_tag, org: g.organism_name,\n"
            "        cat: coalesce(g.gene_category, 'Unknown'),\n"
            "        cid: cid, cname: gc.name} END) AS rows\n"
        )
        return_suffix = ""
        not_found_block = (
            "WITH [x IN nf_raw WHERE x IS NOT NULL] AS not_found_clusters,\n"
            "     [x IN nm_raw WHERE x IS NOT NULL] AS not_matched_clusters,\n"
            "     rows\n"
        )

    cypher = (
        f"{match_block}"
        f"{nf_nm_block}"
        f"{not_found_block}"
        "WITH not_found_clusters, not_matched_clusters,\n"
        "     size(rows) AS total_matching,\n"
        "     apoc.coll.frequencies([r IN rows | r.org]) AS by_organism,\n"
        "     apoc.coll.frequencies([r IN rows | r.cat]) AS by_category_raw,\n"
        "     [cid IN apoc.coll.toSet([r IN rows | r.cid]) |\n"
        "       {cluster_id: cid,\n"
        "        cluster_name: head([r IN rows WHERE r.cid = cid | r.cname]),\n"
        "        count: size([r IN rows WHERE r.cid = cid])}] AS by_cluster"
        + (",\n     analysis_name,\n     analysis_exists,"
           "\n     ca_organism_name\n"
           if analysis_id is not None else "\n")
        + "RETURN total_matching, by_organism, by_cluster, by_category_raw,\n"
        f"       not_found_clusters, not_matched_clusters{return_suffix}"
    )
    return cypher, params


def build_genes_in_cluster(
    *,
    cluster_ids: list[str] | None = None,
    analysis_id: str | None = None,
    organism_names: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for genes_in_cluster.

    Two entry modes:
    - cluster_ids: UNWIND specific cluster IDs (original mode)
    - analysis_id: match through CA → GC → Gene

    RETURN keys (compact): locus_tag, gene_name, product, gene_category,
    organism_name, cluster_id, cluster_name, membership_score.
    RETURN keys (verbose): adds gene_function_description, gene_summary,
    p_value, cluster_functional_description, cluster_expression_dynamics,
    cluster_temporal_pattern.
    """
    params: dict = {}

    verbose_cols = ""
    if verbose:
        verbose_cols = (
            ",\n       g.function_description AS gene_function_description"
            ",\n       g.gene_summary AS gene_summary"
            ",\n       r.p_value AS p_value"
            ",\n       gc.functional_description AS cluster_functional_description"
            ",\n       gc.expression_dynamics AS cluster_expression_dynamics"
            ",\n       gc.temporal_pattern AS cluster_temporal_pattern"
        )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    # Build match block based on entry mode
    if analysis_id is not None:
        params["analysis_id"] = analysis_id
        match_base = (
            "MATCH (ca:ClusteringAnalysis {id: $analysis_id})"
            "-[:ClusteringAnalysisHasGeneCluster]->"
            "(gc:GeneCluster)-[r:Gene_in_gene_cluster]->(g:Gene)\n"
        )
    else:
        params["cluster_ids"] = cluster_ids
        match_base = (
            "UNWIND $cluster_ids AS cid\n"
            "MATCH (gc:GeneCluster {id: cid})-[r:Gene_in_gene_cluster]->(g:Gene)\n"
        )

    # Conditional WHERE for organism filter
    if organism_names is not None:
        params["organism_names"] = organism_names
        cypher = (
            f"{match_base}"
            "WHERE g.organism_name IN $organism_names\n"
        )
    else:
        cypher = match_base

    cypher += (
        "RETURN g.locus_tag AS locus_tag, g.gene_name AS gene_name,\n"
        "       g.product AS product, g.gene_category AS gene_category,\n"
        "       g.organism_name AS organism_name,\n"
        "       gc.id AS cluster_id, gc.name AS cluster_name,\n"
        f"       r.membership_score AS membership_score{verbose_cols}\n"
        f"ORDER BY gc.id, g.organism_name, g.locus_tag{skip_clause}{limit_clause}"
    )
    return cypher, params


# ---------------------------------------------------------------------------
# Ontology landscape builders (Child 1 of KG enrichment surface)
# ---------------------------------------------------------------------------


def build_ontology_landscape(
    *,
    ontology: str,
    organism_name: str,
    verbose: bool = False,
    min_gene_set_size: int = 5,
    max_gene_set_size: int = 500,
    tree: str | None = None,
    informative_only: bool = True,
    sources: list[str] | None = None,
    evidence: list[str] | None = None,
    max_tier: int | None = None,
    min_evidence_score: float | None = None,
    call_class: list[str] | None = None,
    tcdb_call: list[str] | None = None,
    interpro_type: str | None = None,
    module_type: str | None = None,
) -> tuple[str, dict]:
    """Per-(ontology, level[, facet]) aggregated landscape stats for one ontology.

    Returns one row per level reached by the organism's genes. Aggregates
    happen server-side — percentiles via percentileCont, distinct-gene
    coverage via apoc.coll.toSet(apoc.coll.flatten(...)), best_effort
    counts via CASE-sum. The min_gene_set_size/max_gene_set_size filter is
    applied after per-term aggregation so the per-level stats describe only
    terms that would be valid for pathway enrichment. Verbose adds top-3
    example terms in the same scan via pre-aggregation ORDER BY + collect[0..3].

    Trust filters bind on the gene→leaf relationship `r` ahead of the per-term
    aggregation, so landscape sizes match the enrichment tested sets for the
    same filters (spec §7.1). InterPro rows carry `interpro_type` in the
    grouping key — an ORA stratum is `(interpro_type, level)`, not `level`
    alone (spec §7.7).

    RETURN keys: level, tree, tree_code, n_terms_with_genes, n_genes_at_level,
    min_genes_per_term, q1_genes_per_term, median_genes_per_term,
    q3_genes_per_term, max_genes_per_term, n_best_effort.
    InterPro adds: interpro_type; kegg_module adds: module_type.
    Verbose adds: example_terms (list of {term_id, name, n_genes}).
    """
    if ontology not in ONTOLOGY_CONFIG:
        raise ValueError(
            f"Invalid ontology '{ontology}'. Valid: {sorted(ONTOLOGY_CONFIG)}"
        )
    facet = _resolve_facet(
        ontology, tree=tree, interpro_type=interpro_type, module_type=module_type,
    )
    trust_frag, trust_params = build_trust_filter_clause(
        ontology, sources=sources, evidence=evidence, max_tier=max_tier,
        min_evidence_score=min_evidence_score, call_class=call_class, tcdb_call=tcdb_call,
    )
    # G1: TCDB term sizes / coverage count gate-passing edges only, so the
    # landscape describes the gene sets enrichment tests.
    trust_frag = _and_join(ontology_gate_clause(ontology), trust_frag)

    # Unified hierarchy walk via _hierarchy_walk helper.
    # This corrects the previous flat-Pfam treatment: Pfam is actually 2-level
    # (Pfam leaf + PfamClan parent), and the helper walks Pfam_in_pfam_clan.
    frag = _hierarchy_walk(ontology, direction="up")
    walk = frag["walk_up"] + "\n" if frag["walk_up"] else ""

    # Trust predicate: rides the gene→leaf MATCH, ahead of the walk and of the
    # per-term aggregation.
    bind_up = frag["bind_up"] + (f"\nWHERE {trust_frag}" if trust_frag else "")

    # Facet filter (BRITE `tree`, InterPro `interpro_type`, kegg_module
    # `module_type`): applied after the
    # hierarchy walk, before per-term aggregation. Flat ontologies own no
    # facet, so this never collides with the trust WHERE on the same MATCH.
    facet_filter = ""
    if facet is not None:
        facet_prop, facet_param, _facet_value = facet
        facet_filter = f"WHERE t.{facet_prop} = ${facet_param}\n"

    # Facet column in the level-rollup grouping key. Only for facets that are
    # not already first-class row columns (BRITE's `tree` / `tree_code` are).
    cfg_facet = ONTOLOGY_CONFIG[ontology].get("facet")
    if cfg_facet and cfg_facet["prop"] not in _STANDARD_TERM_ROW_COLUMNS:
        facet_col = cfg_facet["prop"]
        facet_group = f"t.{facet_col} AS {facet_col}, "
        facet_ret = f"{facet_col}, "
        facet_order = f"{facet_col}, "
    else:
        facet_group = facet_ret = facet_order = ""

    # Informative-only filter (default-on per spec § decision 3 for
    # ontology_landscape). Filters terms by per-term flag in the level-rollup.
    informative_filter = (
        "WITH t, g WHERE coalesce(t.is_uninformative, '') <> 'true'\n"
        if informative_only else ""
    )

    # Verbose clauses — Python string composition so compute is
    # short-circuited when verbose=False (see scoping D4).
    # pre_sort is an intermediate WITH..ORDER BY to pre-sort rows by gene count
    # before the final aggregation; collect()[0..3] then captures top-3.
    pre_sort = (
        "WITH t, n_g_per_term, term_genes ORDER BY n_g_per_term DESC\n"
        if verbose else ""
    )
    verbose_agg = (
        ",\n"
        f"     collect({{term_id:t.id, name:{_term_name_cypher(ONTOLOGY_CONFIG[ontology])}, "
        "n_genes:n_g_per_term})[0..3] AS example_terms"
        if verbose else ""
    )
    verbose_ret = ",\n       example_terms" if verbose else ""

    cypher = (
        f"{bind_up}\n"
        f"{walk}"
        f"{facet_filter}"
        f"{informative_filter}"
        "WITH t, count(DISTINCT g) AS n_g_per_term, "
        "collect(DISTINCT g) AS term_genes\n"
        "WHERE n_g_per_term >= $min_gene_set_size "
        "AND n_g_per_term <= $max_gene_set_size\n"
        f"{pre_sort}"
        f"WITH {facet_group}t.level AS level, t.tree AS tree, "
        "t.tree_code AS tree_code,\n"
        "     count(t) AS n_terms_with_genes,\n"
        "     min(n_g_per_term) AS min_genes_per_term,\n"
        "     percentileCont(toFloat(n_g_per_term), 0.25) AS q1_genes_per_term,\n"
        "     percentileCont(toFloat(n_g_per_term), 0.5)  AS median_genes_per_term,\n"
        "     percentileCont(toFloat(n_g_per_term), 0.75) AS q3_genes_per_term,\n"
        "     max(n_g_per_term) AS max_genes_per_term,\n"
        "     apoc.coll.toSet(apoc.coll.flatten(collect(term_genes))) AS all_genes,\n"
        "     sum(CASE WHEN t.level_is_best_effort IS NOT NULL "
        "THEN 1 ELSE 0 END) AS n_best_effort"
        f"{verbose_agg}\n"
        f"RETURN {facet_ret}level, tree, tree_code, n_terms_with_genes,\n"
        "       size(all_genes) AS n_genes_at_level,\n"
        "       min_genes_per_term, q1_genes_per_term, median_genes_per_term,\n"
        "       q3_genes_per_term, max_genes_per_term,\n"
        f"       n_best_effort{verbose_ret}\n"
        f"ORDER BY {facet_order}level"
    )
    params = {
        "org": organism_name,
        "min_gene_set_size": min_gene_set_size,
        "max_gene_set_size": max_gene_set_size,
    }
    params.update(trust_params)
    if facet is not None:
        params[facet[1]] = facet[2]
    return cypher, params


def build_ontology_max_level(ontology: str) -> tuple[str, dict]:
    """Loosest-bound max hierarchy level for one ontology label.

    Used to validate a caller-supplied `level` before running enrichment.
    Flat ontologies (no hierarchy_rels) return `max_level=null` when no term
    carries a `level` property — callers treat that as 0. BRITE levels are
    per `tree`; `max(t.level)` over the whole label is a looser bound (fine
    for range-checking, not for per-tree precision).
    """
    label = ONTOLOGY_CONFIG[ontology]["label"]
    cypher = f"MATCH (t:`{label}`) RETURN max(t.level) AS max_level"
    return cypher, {}


def build_ontology_expcov(
    *,
    ontology: str,
    organism_name: str,
    experiment_ids: list[str],
    min_gene_set_size: int = 5,
    max_gene_set_size: int = 500,
) -> tuple[str, dict]:
    """Per-(experiment, level) coverage rows for ontology_landscape.

    For each experiment, count distinct genes that (a) are quantified
    in that experiment AND (b) reach any term at each level. The same
    min_gene_set_size/max_gene_set_size filter as Q_landscape is applied
    so coverage is computed over the same term population. Returns one row
    per (eid, level, facet_value). L2 applies zero-fill + min/median/max
    aggregation.

    `facet_value` carries the ontology's facet property (BRITE `tree`,
    InterPro `interpro_type`) and is null on the ontologies that own no
    facet. It is part of the key because a facet marks a separate stratum:
    without it every InterPro type at one level would report the same
    experiment coverage.

    RETURN keys: eid, n_total, level, facet_value, n_at_level.
    """
    if ontology not in ONTOLOGY_CONFIG:
        raise ValueError(
            f"Invalid ontology '{ontology}'. Valid: {sorted(ONTOLOGY_CONFIG)}"
        )

    # Unified hierarchy walk via _hierarchy_walk helper (shared with
    # build_ontology_landscape). For expcov we strip the Gene-Match prefix
    # from bind_up because `g` is already bound by the outer Experiment match.
    frag = _hierarchy_walk(ontology, direction="up")
    prefix = "MATCH (g:Gene {organism_name: $org})"
    assert frag["bind_up"].startswith(prefix), (
        f"_hierarchy_walk bind_up format changed; "
        f"expcov prefix-stripping needs update. Got: {frag['bind_up']!r}"
    )
    bind_tail = frag["bind_up"][len(prefix):]
    # G1: TCDB coverage counts gate-passing edges only.
    gate = ontology_gate_clause(ontology)
    if gate:
        bind_tail += f"\nWHERE {gate}"
    walk = frag["walk_up"] + "\n" if frag["walk_up"] else ""

    # Facet column in the stratum key — see docstring. `null` keeps the
    # RETURN shape uniform for the ontologies that own no facet.
    cfg_facet = ONTOLOGY_CONFIG[ontology].get("facet")
    if cfg_facet:
        facet_expr = f"t.{cfg_facet['prop']} AS facet_value"
    else:
        facet_expr = "null AS facet_value"

    cypher = (
        "UNWIND $experiment_ids AS eid\n"
        "MATCH (e:Experiment {id:eid})-[:Changes_expression_of]->"
        "(g:Gene {organism_name:$org})\n"
        "WITH eid, collect(DISTINCT g) AS quantified\n"
        "WITH eid, quantified, size(quantified) AS n_total\n"
        "UNWIND quantified AS g\n"
        f"MATCH (g){bind_tail}\n"
        f"{walk}"
        "WITH eid, n_total, t, count(DISTINCT g) AS n_g_per_term_exp, "
        "collect(DISTINCT g) AS term_genes_exp\n"
        "WHERE n_g_per_term_exp >= $min_gene_set_size "
        "AND n_g_per_term_exp <= $max_gene_set_size\n"
        f"WITH eid, n_total, t.level AS level, {facet_expr},\n"
        "     apoc.coll.toSet(apoc.coll.flatten("
        "collect(term_genes_exp))) AS level_genes\n"
        "RETURN eid, n_total, level, facet_value, "
        "size(level_genes) AS n_at_level\n"
        "ORDER BY eid, level, facet_value"
    )
    return cypher, {
        "org": organism_name,
        "experiment_ids": experiment_ids,
        "min_gene_set_size": min_gene_set_size,
        "max_gene_set_size": max_gene_set_size,
    }


def build_ontology_experiment_check(
    *,
    experiment_ids: list[str],
) -> tuple[str, dict]:
    """Classify experiment_ids — does each exist, which organism?

    Consumers (ontology_landscape) compare exp_organism to the
    canonical organism to decide found / not_found / not_matched.
    Returns one row per input eid, preserving order.

    RETURN keys: eid, exists (bool), exp_organism (str; '' if absent).
    """
    cypher = (
        "UNWIND $experiment_ids AS eid\n"
        "OPTIONAL MATCH (e:Experiment {id: eid})\n"
        "RETURN eid,\n"
        "       e IS NOT NULL AS exists,\n"
        "       coalesce(e.organism_name, '') AS exp_organism"
    )
    return cypher, {"experiment_ids": experiment_ids}


def build_ontology_organism_gene_count(
    *, organism_name: str,
) -> tuple[str, dict]:
    """Total gene count for one organism — denominator for genome_coverage.

    RETURN keys: total_genes (int).
    """
    cypher = "MATCH (g:Gene {organism_name:$org}) RETURN count(g) AS total_genes"
    return cypher, {"org": organism_name}


def _list_derived_metrics_where(
    *,
    organism_names: list[str] | None = None,
    metric_types: list[str] | None = None,
    value_kind: str | None = None,
    compartment: str | None = None,
    omics_type: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    publication_doi: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    derived_metric_ids: list[str] | None = None,
    rankable: bool | None = None,
    has_p_value: bool | None = None,
) -> tuple[list[str], dict]:
    """Shared WHERE builder for build_list_derived_metrics{,_summary}.

    Returns (conditions, params). All filters are AND-joined at the caller.
    Organism uses space-split CONTAINS (mirrors _list_experiments_where).
    rankable / has_p_value bool params are coerced to the KG two-state literals
    for comparison against KG-stored strings.
    omics_type is a scalar property on DerivedMetric; the filter accepts a
    list of allowed values matched via toUpper(...) IN — same fragment as
    _list_experiments_where's omics_type filter on the equally-scalar
    Experiment.omics_type property.
    treatment_type / background_factors / growth_phases are wrapped in
    coalesce(..., []) defensively — the KG convention guarantees non-null
    lists, but the coalesce keeps the ANY() filter null-safe against
    schema drift.
    """
    conditions: list[str] = []
    params: dict = {}

    if organism_names is not None:
        # Exact canonical names, pre-resolved by the api layer ([] → 0 rows).
        conditions.append("dm.organism_name IN $organism_names")
        params["organism_names"] = organism_names

    if metric_types:
        conditions.append("dm.metric_type IN $metric_types")
        params["metric_types"] = metric_types

    if value_kind:
        conditions.append("dm.value_kind = $value_kind")
        params["value_kind"] = value_kind

    if compartment:
        conditions.append("dm.compartment = $compartment")
        params["compartment"] = compartment

    if omics_type:
        conditions.append("toUpper(dm.omics_type) IN $omics_type_upper")
        params["omics_type_upper"] = [t.upper() for t in omics_type]

    if treatment_type:
        conditions.append(
            "ANY(t IN coalesce(dm.treatment_type, [])"
            " WHERE toLower(t) IN $treatment_types_lower)"
        )
        params["treatment_types_lower"] = [t.lower() for t in treatment_type]

    if background_factors:
        conditions.append(
            "ANY(bf IN coalesce(dm.background_factors, [])"
            " WHERE toLower(bf) IN $background_factors_lower)"
        )
        params["background_factors_lower"] = [bf.lower() for bf in background_factors]

    if growth_phases:
        conditions.append(
            "ANY(gp IN coalesce(dm.growth_phases, [])"
            " WHERE toLower(gp) IN $growth_phases_lower)"
        )
        params["growth_phases_lower"] = [gp.lower() for gp in growth_phases]

    if publication_doi:
        conditions.append("dm.publication_doi IN $publication_doi")
        params["publication_doi"] = publication_doi

    if experiment_ids:
        conditions.append("dm.experiment_id IN $experiment_ids")
        params["experiment_ids"] = experiment_ids

    if derived_metric_ids:
        conditions.append("dm.id IN $derived_metric_ids")
        params["derived_metric_ids"] = derived_metric_ids

    if rankable is not None:
        conditions.append("dm.rankable = $rankable_str")
        params["rankable_str"] = two_state("rankable", rankable)

    if has_p_value is not None:
        conditions.append("dm.has_p_value = $has_p_value_str")
        params["has_p_value_str"] = two_state("has_p_value", has_p_value)

    return conditions, params


def build_list_derived_metrics_summary(
    *,
    search_text: str | None = None,
    organism_names: list[str] | None = None,
    metric_types: list[str] | None = None,
    value_kind: str | None = None,
    compartment: str | None = None,
    omics_type: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    publication_doi: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    derived_metric_ids: list[str] | None = None,
    rankable: bool | None = None,
    has_p_value: bool | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for list_derived_metrics.

    RETURN keys: total_entries, total_matching, by_organism, by_value_kind,
    by_metric_type, by_compartment, by_omics_type, by_treatment_type,
    by_background_factors, by_growth_phase.
    When search_text: adds score_max, score_median.
    """
    conditions, params = _list_derived_metrics_where(
        organism_names=organism_names, metric_types=metric_types, value_kind=value_kind,
        compartment=compartment, omics_type=omics_type,
        treatment_type=treatment_type, background_factors=background_factors,
        growth_phases=growth_phases, publication_doi=publication_doi,
        experiment_ids=experiment_ids, derived_metric_ids=derived_metric_ids,
        rankable=rankable, has_p_value=has_p_value,
    )

    if search_text is not None:
        params["search_text"] = search_text
        match_block = (
            "CALL db.index.fulltext.queryNodes('derivedMetricFullText', $search_text)\n"
            "YIELD node AS dm, score\n"
        )
        score_cols = (
            ",\n     max(score) AS score_max"
            ",\n     percentileDisc(score, 0.5) AS score_median"
        )
        score_return = ", score_max, score_median"
    else:
        match_block = "MATCH (dm:DerivedMetric)\n"
        score_cols = ""
        score_return = ""

    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""

    cypher = (
        f"{match_block}"
        f"{where_block}"
        "WITH collect(dm.organism_name) AS organisms,\n"
        "     collect(dm.value_kind) AS value_kinds,\n"
        "     collect(dm.metric_type) AS metric_types,\n"
        "     collect(dm.compartment) AS compartments,\n"
        "     collect(dm.omics_type) AS omics_types,\n"
        "     apoc.coll.flatten(collect(coalesce(dm.treatment_type, []))) AS treatment_types_flat,\n"
        "     apoc.coll.flatten(collect(coalesce(dm.background_factors, []))) AS background_factors_flat,\n"
        "     apoc.coll.flatten(collect(coalesce(dm.growth_phases, []))) AS growth_phases_flat,\n"
        f"     count(dm) AS total_matching{score_cols}\n"
        "CALL { MATCH (all_dm:DerivedMetric) RETURN count(all_dm) AS total_entries }\n"
        "RETURN total_entries, total_matching,\n"
        "       apoc.coll.frequencies(organisms) AS by_organism,\n"
        "       apoc.coll.frequencies(value_kinds) AS by_value_kind,\n"
        "       apoc.coll.frequencies(metric_types) AS by_metric_type,\n"
        "       apoc.coll.frequencies(compartments) AS by_compartment,\n"
        "       apoc.coll.frequencies(omics_types) AS by_omics_type,\n"
        "       apoc.coll.frequencies(treatment_types_flat) AS by_treatment_type,\n"
        "       apoc.coll.frequencies(background_factors_flat) AS by_background_factors,\n"
        f"       apoc.coll.frequencies(growth_phases_flat) AS by_growth_phase{score_return}"
    )
    return cypher, params


def build_list_derived_metrics(
    *,
    search_text: str | None = None,
    organism_names: list[str] | None = None,
    metric_types: list[str] | None = None,
    value_kind: str | None = None,
    compartment: str | None = None,
    omics_type: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    publication_doi: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    derived_metric_ids: list[str] | None = None,
    rankable: bool | None = None,
    has_p_value: bool | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for list_derived_metrics.

    RETURN keys (compact): derived_metric_id, name, metric_type, value_kind,
    rankable, has_p_value, unit, allowed_categories (CASE-gated on
    value_kind='categorical'), field_description, organism_name,
    experiment_id, publication_doi, compartment, omics_type,
    treatment_type, background_factors, total_gene_count, growth_phases.
    When search_text: adds score.
    When verbose: adds treatment, light_condition, experimental_context.

    NOTE: p_value_threshold is intentionally absent from the RETURN — the
    property does not exist on any DerivedMetric in the current KG. See
    docs/tool-specs/list_derived_metrics.md §Verbose adds for the
    reinstatement rule (CASE-gated on dm.has_p_value='p_value').
    """
    conditions, params = _list_derived_metrics_where(
        organism_names=organism_names, metric_types=metric_types, value_kind=value_kind,
        compartment=compartment, omics_type=omics_type,
        treatment_type=treatment_type, background_factors=background_factors,
        growth_phases=growth_phases, publication_doi=publication_doi,
        experiment_ids=experiment_ids, derived_metric_ids=derived_metric_ids,
        rankable=rankable, has_p_value=has_p_value,
    )

    if search_text is not None:
        params["search_text"] = search_text
        match_block = (
            "CALL db.index.fulltext.queryNodes('derivedMetricFullText', $search_text)\n"
            "YIELD node AS dm, score\n"
        )
        score_col = ",\n       score"
        order_prefix = "score DESC, "
    else:
        match_block = "MATCH (dm:DerivedMetric)\n"
        score_col = ""
        order_prefix = ""

    where_block = "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""

    verbose_cols = ""
    if verbose:
        verbose_cols = (
            ",\n       dm.treatment AS treatment"
            ",\n       dm.light_condition AS light_condition"
            ",\n       dm.experimental_context AS experimental_context"
        )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    cypher = (
        f"{match_block}"
        f"{where_block}"
        "RETURN dm.id AS derived_metric_id,\n"
        "       dm.name AS name,\n"
        "       dm.metric_type AS metric_type,\n"
        "       dm.value_kind AS value_kind,\n"
        "       dm.rankable = 'rankable' AS rankable,\n"
        "       dm.has_p_value = 'p_value' AS has_p_value,\n"
        "       dm.unit AS unit,\n"
        "       CASE WHEN dm.value_kind = 'categorical'\n"
        "            THEN dm.allowed_categories ELSE null END AS allowed_categories,\n"
        "       dm.field_description AS field_description,\n"
        "       dm.organism_name AS organism_name,\n"
        "       dm.experiment_id AS experiment_id,\n"
        "       dm.publication_doi AS publication_doi,\n"
        "       dm.compartment AS compartment,\n"
        "       dm.omics_type AS omics_type,\n"
        "       coalesce(dm.treatment_type, []) AS treatment_type,\n"
        "       coalesce(dm.background_factors, []) AS background_factors,\n"
        "       dm.total_gene_count AS total_gene_count,\n"
        f"       coalesce(dm.growth_phases, []) AS growth_phases{score_col}{verbose_cols}\n"
        f"ORDER BY {order_prefix}dm.organism_name ASC, dm.value_kind ASC, dm.id ASC"
        f"{skip_clause}{limit_clause}"
    )
    return cypher, params


def build_gene_derived_metrics_summary(
    *,
    locus_tags: list[str],
    metric_types: list[str] | None = None,
    value_kind: str | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    publication_doi: list[str] | None = None,
    derived_metric_ids: list[str] | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for gene_derived_metrics.

    OPTIONAL MATCH cascade tracks not_found (no Gene) / not_matched
    (Gene present but no DM rows after filters, including kind-mismatch).
    DM-level filters wrapped inside `dm IS NULL OR (...)` so the OPTIONAL
    MATCH still emits a "no edge" row for not_matched bookkeeping.

    RETURN keys: total_matching, total_derived_metrics, genes_with_metrics,
    genes_without_metrics, not_found, not_matched, by_value_kind,
    by_metric_type, by_metric, by_compartment, by_treatment_type,
    by_background_factors, by_publication, by_organism (row counts per
    g.organism_name).
    """
    params: dict = {"locus_tags": locus_tags}

    dm_conditions: list[str] = []
    if metric_types is not None:
        dm_conditions.append("dm.metric_type IN $metric_types")
        params["metric_types"] = metric_types
    if value_kind is not None:
        dm_conditions.append("dm.value_kind = $value_kind")
        params["value_kind"] = value_kind
    if compartment is not None:
        dm_conditions.append("dm.compartment = $compartment")
        params["compartment"] = compartment
    if treatment_type is not None:
        dm_conditions.append(
            "ANY(t IN coalesce(dm.treatment_type, [])"
            " WHERE toLower(t) IN $treatment_types_lower)"
        )
        params["treatment_types_lower"] = [t.lower() for t in treatment_type]
    if background_factors is not None:
        dm_conditions.append(
            "ANY(bf IN coalesce(dm.background_factors, [])"
            " WHERE toLower(bf) IN $bfs_lower)"
        )
        params["bfs_lower"] = [bf.lower() for bf in background_factors]
    if publication_doi is not None:
        dm_conditions.append("dm.publication_doi IN $publication_doi")
        params["publication_doi"] = publication_doi
    if derived_metric_ids is not None:
        dm_conditions.append("dm.id IN $derived_metric_ids")
        params["derived_metric_ids"] = derived_metric_ids

    where_block = ""
    if dm_conditions:
        where_block = (
            "WHERE dm IS NULL OR ( "
            + " AND ".join(dm_conditions)
            + " )\n"
        )

    cypher = (
        "UNWIND $locus_tags AS lt\n"
        "OPTIONAL MATCH (g:Gene {locus_tag: lt})\n"
        "OPTIONAL MATCH (g)<-[r:Derived_metric_quantifies_gene\n"
        "                    |Derived_metric_flags_gene\n"
        "                    |Derived_metric_classifies_gene]-(dm:DerivedMetric)\n"
        f"{where_block}"
        "WITH lt, g, dm, $locus_tags AS input_tags\n"
        "WITH input_tags,\n"
        "     collect(DISTINCT CASE WHEN g IS NULL THEN lt END) AS nf_raw,\n"
        "     collect(DISTINCT CASE WHEN g IS NOT NULL AND dm IS NULL THEN lt END) AS nm_raw,\n"
        "     collect(CASE WHEN dm IS NOT NULL THEN\n"
        "       {lt: lt, dm_id: dm.id, name: dm.name,\n"
        "        mt: dm.metric_type, vk: dm.value_kind,\n"
        "        comp: dm.compartment, doi: dm.publication_doi,\n"
        "        tt: dm.treatment_type, bfs: dm.background_factors,\n"
        "        org: g.organism_name} END) AS rows\n"
        "WITH input_tags,\n"
        "     [x IN nf_raw WHERE x IS NOT NULL] AS not_found,\n"
        "     [x IN nm_raw WHERE x IS NOT NULL] AS not_matched,\n"
        "     rows\n"
        "RETURN size(rows) AS total_matching,\n"
        "       size(apoc.coll.toSet([r IN rows | r.dm_id])) AS total_derived_metrics,\n"
        "       size(apoc.coll.toSet([r IN rows | r.lt])) AS genes_with_metrics,\n"
        "       size(input_tags) - size(apoc.coll.toSet([r IN rows | r.lt]))\n"
        "         - size(not_found) AS genes_without_metrics,\n"
        "       not_found, not_matched,\n"
        "       apoc.coll.frequencies([r IN rows | r.vk]) AS by_value_kind,\n"
        "       apoc.coll.frequencies([r IN rows | r.mt]) AS by_metric_type,\n"
        "       [dm_id IN apoc.coll.toSet([r IN rows | r.dm_id]) |\n"
        "         {derived_metric_id: dm_id,\n"
        "          name: head([r IN rows WHERE r.dm_id = dm_id | r.name]),\n"
        "          metric_type: head([r IN rows WHERE r.dm_id = dm_id | r.mt]),\n"
        "          value_kind: head([r IN rows WHERE r.dm_id = dm_id | r.vk]),\n"
        "          count: size([r IN rows WHERE r.dm_id = dm_id])}] AS by_metric,\n"
        "       apoc.coll.frequencies([r IN rows | r.comp]) AS by_compartment,\n"
        "       apoc.coll.frequencies(\n"
        "         apoc.coll.flatten([r IN rows | coalesce(r.tt, [])])) AS by_treatment_type,\n"
        "       apoc.coll.frequencies(\n"
        "         apoc.coll.flatten([r IN rows | coalesce(r.bfs, [])])) AS by_background_factors,\n"
        "       apoc.coll.frequencies([r IN rows | r.doi]) AS by_publication,\n"
        "       apoc.coll.frequencies([r IN rows | r.org]) AS by_organism"
    )
    return cypher, params


def build_gene_derived_metrics(
    *,
    locus_tags: list[str],
    metric_types: list[str] | None = None,
    value_kind: str | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    publication_doi: list[str] | None = None,
    derived_metric_ids: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for gene_derived_metrics.

    One row per gene × DM. `r.value` is polymorphic across edge types
    (float / 'flagged'/'not_flagged' string / category string) — branch on
    value_kind in the consumer.

    RETURN keys (compact, 11 columns today): locus_tag, gene_name,
    derived_metric_id, value_kind, name, value, rankable, has_p_value,
    rank_by_metric, metric_percentile, metric_bucket.

    NOTE: adjusted_p_value, significant are declared in the Pydantic
    Result model with default=None but NOT in the current Cypher RETURN
    — no edge in today's KG carries those props (no DM has
    has_p_value='p_value') and including them produces CyVer schema
    warnings. Mirrors p_value_threshold deferral in
    build_list_derived_metrics. Re-add CASE-gated RETURN columns
    (`CASE WHEN dm.has_p_value = 'p_value' THEN r.<col> ELSE null END`)
    when a has_p_value='p_value' DM lands.

    RETURN keys (verbose, 12 added today): organism_name, metric_type,
    field_description, unit, allowed_categories, compartment,
    treatment_type, background_factors, publication_doi, treatment,
    light_condition, experimental_context. p_value (raw, edge-side)
    is also deferred until has_p_value DM lands.
    """
    params: dict = {"locus_tags": locus_tags}

    conditions: list[str] = []
    if metric_types is not None:
        conditions.append("dm.metric_type IN $metric_types")
        params["metric_types"] = metric_types
    if value_kind is not None:
        conditions.append("dm.value_kind = $value_kind")
        params["value_kind"] = value_kind
    if compartment is not None:
        conditions.append("dm.compartment = $compartment")
        params["compartment"] = compartment
    if treatment_type is not None:
        conditions.append(
            "ANY(t IN coalesce(dm.treatment_type, [])"
            " WHERE toLower(t) IN $treatment_types_lower)"
        )
        params["treatment_types_lower"] = [t.lower() for t in treatment_type]
    if background_factors is not None:
        conditions.append(
            "ANY(bf IN coalesce(dm.background_factors, [])"
            " WHERE toLower(bf) IN $bfs_lower)"
        )
        params["bfs_lower"] = [bf.lower() for bf in background_factors]
    if publication_doi is not None:
        conditions.append("dm.publication_doi IN $publication_doi")
        params["publication_doi"] = publication_doi
    if derived_metric_ids is not None:
        conditions.append("dm.id IN $derived_metric_ids")
        params["derived_metric_ids"] = derived_metric_ids

    where_block = ""
    if conditions:
        where_block = "WHERE " + " AND ".join(conditions) + "\n"

    verbose_cols = ""
    if verbose:
        verbose_cols = (
            ",\n       g.organism_name AS organism_name"
            ",\n       dm.metric_type AS metric_type"
            ",\n       dm.field_description AS field_description"
            ",\n       dm.unit AS unit"
            ",\n       CASE WHEN dm.value_kind = 'categorical'\n"
            "            THEN dm.allowed_categories ELSE null END "
            "AS allowed_categories"
            ",\n       dm.compartment AS compartment"
            ",\n       coalesce(dm.treatment_type, []) AS treatment_type"
            ",\n       coalesce(dm.background_factors, []) AS background_factors"
            ",\n       dm.publication_doi AS publication_doi"
            ",\n       dm.treatment AS treatment"
            ",\n       dm.light_condition AS light_condition"
            ",\n       dm.experimental_context AS experimental_context"
        )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    cypher = (
        "UNWIND $locus_tags AS lt\n"
        "MATCH (g:Gene {locus_tag: lt})\n"
        "MATCH (dm:DerivedMetric)-[r:Derived_metric_quantifies_gene\n"
        "                          |Derived_metric_flags_gene\n"
        "                          |Derived_metric_classifies_gene]->(g)\n"
        f"{where_block}"
        "RETURN g.locus_tag AS locus_tag,\n"
        "       g.gene_name AS gene_name,\n"
        "       dm.id AS derived_metric_id,\n"
        "       dm.value_kind AS value_kind,\n"
        "       dm.name AS name,\n"
        "       r.value AS value,\n"
        "       dm.rankable = 'rankable' AS rankable,\n"
        "       dm.has_p_value = 'p_value' AS has_p_value,\n"
        "       CASE WHEN dm.rankable = 'rankable' THEN r.rank_by_metric ELSE null END AS rank_by_metric,\n"
        "       CASE WHEN dm.rankable = 'rankable' THEN r.metric_percentile ELSE null END AS metric_percentile,\n"
        "       CASE WHEN dm.rankable = 'rankable' THEN r.metric_bucket ELSE null END AS metric_bucket"
        f"{verbose_cols}\n"
        "ORDER BY g.locus_tag ASC, dm.value_kind ASC, dm.id ASC"
        f"{skip_clause}{limit_clause}"
    )
    return cypher, params


def build_derived_metric_kind_lookup(
    *,
    derived_metric_ids: list[str] | None = None,
    metric_types: list[str] | None = None,
) -> tuple[str, dict]:
    """Kind-agnostic DM existence probe for gene_derived_metrics.

    Looks up every DM matching `derived_metric_ids` OR `metric_types`
    (no `value_kind` predicate) so api/ can tell whether a caller-supplied
    `value_kind` filter conflicts with the id/metric_type's actual kind —
    the not_matched rows that produces get a sibling-tool warning
    (`"<id> exists as value_kind=<kind> — use genes_by_<kind>_metric"`).
    At least one of the two params must be non-empty.

    RETURN keys (one row per matching DM): derived_metric_id, metric_type,
    value_kind.
    """
    params: dict = {}
    or_conditions: list[str] = []
    if derived_metric_ids:
        or_conditions.append("dm.id IN $derived_metric_ids")
        params["derived_metric_ids"] = derived_metric_ids
    if metric_types:
        or_conditions.append("dm.metric_type IN $metric_types")
        params["metric_types"] = metric_types

    where_block = "WHERE " + " OR ".join(or_conditions) + "\n"

    cypher = (
        "MATCH (dm:DerivedMetric)\n"
        f"{where_block}"
        "RETURN dm.id AS derived_metric_id,\n"
        "       dm.metric_type AS metric_type,\n"
        "       dm.value_kind AS value_kind"
    )
    return cypher, params


def build_genes_by_numeric_metric_diagnostics(
    *,
    derived_metric_ids: list[str] | None = None,
    metric_types: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    publication_doi: list[str] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
) -> tuple[str, dict]:
    """Pre-flight DM selection + gate-state probe for genes_by_numeric_metric.

    api/ runs this BEFORE summary/detail so it can:
      1. Partition every selected DM by its actual `value_kind` (a
         mismatch — e.g. a boolean id passed here — is not a query-level
         predicate; api/ classifies it into `not_matched_*` with a
         sibling-tool warning instead of silently dropping it).
      2. Partition surviving (correct-kind) DMs by `organism_name` against
         a requested `organism` (also not a query-level predicate — a
         kind-correct DM outside the requested organism becomes
         `not_matched_organism`, not a silent empty result).
      3. Compute `excluded_derived_metrics` for rankable-/p-value-gated
         filters that don't apply to some/all selected DMs.
      4. Pass the surviving DM ID list to summary/detail.

    Deliberately omits `organism` and `value_kind` from the WHERE clause
    (unlike `_list_derived_metrics_where`'s other callers) — both are
    returned as plain columns (`organism_name`, `value_kind`) so api/ can
    tell "doesn't exist at all" (not_found) apart from "exists as a
    different kind" / "exists but not in this organism" (not_matched /
    not_matched_organism). Every other scoping filter (compartment,
    treatment_type, background_factors, growth_phases, publication_doi,
    experiment_ids, the derived_metric_ids/metric_types selection itself)
    still applies here — only organism and value_kind moved to Python.

    RETURN keys (one row per DM matching selection + non-kind/organism
    scoping, any kind, any organism, 8 columns): derived_metric_id,
    metric_type, value_kind, name, rankable, has_p_value,
    total_gene_count, organism_name.
    """
    conditions, params = _list_derived_metrics_where(
        metric_types=metric_types,
        compartment=compartment,
        treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases,
        publication_doi=publication_doi,
        experiment_ids=experiment_ids,
        derived_metric_ids=derived_metric_ids,
    )

    where_block = "WHERE " + " AND ".join(conditions) + "\n"

    cypher = (
        "MATCH (dm:DerivedMetric)\n"
        f"{where_block}"
        "RETURN dm.id AS derived_metric_id,\n"
        "       dm.metric_type AS metric_type,\n"
        "       dm.value_kind AS value_kind,\n"
        "       dm.name AS name,\n"
        "       dm.rankable = 'rankable' AS rankable,\n"
        "       dm.has_p_value = 'p_value' AS has_p_value,\n"
        "       dm.total_gene_count AS total_gene_count,\n"
        "       dm.organism_name AS organism_name\n"
        "ORDER BY dm.id ASC"
    )
    return cypher, params


def build_genes_by_numeric_metric_summary(
    *,
    derived_metric_ids: list[str],
    locus_tags: list[str] | None = None,
    min_value: float | None = None,
    max_value: float | None = None,
    min_percentile: float | None = None,
    max_percentile: float | None = None,
    bucket: list[str] | None = None,
    max_rank: int | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for genes_by_numeric_metric.

    Takes the gate-validated `derived_metric_ids` list (api/ has already
    resolved metric_types and excluded incompatible DMs), plus all
    edge-level filters that survived gate validation. Produces the
    envelope rollups in one query.

    `significant_only` / `max_adjusted_p_value` are NOT parameters —
    they would never reach this builder against today's KG (api/ raises
    on the all-fail branch). When a has_p_value DM lands, add the
    corresponding edge-level WHERE conditions here.

    RETURN keys: total_matching, total_derived_metrics, total_genes,
    by_organism, by_compartment, by_publication, by_experiment,
    by_metric, top_categories_raw, genes_per_metric_max,
    genes_per_metric_median.
    """
    params: dict = {"derived_metric_ids": derived_metric_ids}

    conditions: list[str] = ["dm.id IN $derived_metric_ids"]
    if locus_tags is not None:
        conditions.append("g.locus_tag IN $locus_tags")
        params["locus_tags"] = locus_tags
    if min_value is not None:
        conditions.append("r.value >= $min_value")
        params["min_value"] = min_value
    if max_value is not None:
        conditions.append("r.value <= $max_value")
        params["max_value"] = max_value
    if min_percentile is not None:
        conditions.append("r.metric_percentile >= $min_percentile")
        params["min_percentile"] = min_percentile
    if max_percentile is not None:
        conditions.append("r.metric_percentile <= $max_percentile")
        params["max_percentile"] = max_percentile
    if bucket is not None:
        conditions.append("r.metric_bucket IN $bucket")
        params["bucket"] = bucket
    if max_rank is not None:
        conditions.append("r.rank_by_metric <= $max_rank")
        params["max_rank"] = max_rank

    where_block = "WHERE " + " AND ".join(conditions) + "\n"

    cypher = (
        "MATCH (dm:DerivedMetric)-[r:Derived_metric_quantifies_gene]->(g:Gene)\n"
        f"{where_block}"
        "WITH collect({\n"
        "  dm_id: dm.id, dm_name: dm.name, mt: dm.metric_type, vk: dm.value_kind,\n"
        "  org: g.organism_name, cat: coalesce(g.gene_category, 'Unknown'),\n"
        "  comp: dm.compartment, doi: dm.publication_doi, exp: dm.experiment_id,\n"
        "  lt: g.locus_tag,\n"
        "  value: r.value, rank: r.rank_by_metric,\n"
        "  dm_vmin: dm.value_min, dm_vq1: dm.value_q1, dm_vmed: dm.value_median,\n"
        "  dm_vq3: dm.value_q3, dm_vmax: dm.value_max\n"
        "}) AS rows\n"
        "RETURN\n"
        "  size(rows) AS total_matching,\n"
        "  size(apoc.coll.toSet([x IN rows | x.dm_id])) AS total_derived_metrics,\n"
        "  size(apoc.coll.toSet([x IN rows | x.lt])) AS total_genes,\n"
        "  apoc.coll.frequencies([x IN rows | x.org]) AS by_organism,\n"
        "  apoc.coll.frequencies([x IN rows | x.comp]) AS by_compartment,\n"
        "  apoc.coll.frequencies([x IN rows | x.doi]) AS by_publication,\n"
        "  apoc.coll.frequencies([x IN rows | x.exp]) AS by_experiment,\n"
        "  apoc.coll.frequencies([x IN rows | x.cat]) AS top_categories_raw,\n"
        "  [dm_id IN apoc.coll.toSet([x IN rows | x.dm_id]) |\n"
        "    {derived_metric_id: dm_id,\n"
        "     name:        head([x IN rows WHERE x.dm_id = dm_id | x.dm_name]),\n"
        "     metric_type: head([x IN rows WHERE x.dm_id = dm_id | x.mt]),\n"
        "     value_kind:  head([x IN rows WHERE x.dm_id = dm_id | x.vk]),\n"
        "     count:       size([x IN rows WHERE x.dm_id = dm_id]),\n"
        "     value_min:    apoc.coll.min([x IN rows WHERE x.dm_id = dm_id | x.value]),\n"
        "     value_max:    apoc.coll.max([x IN rows WHERE x.dm_id = dm_id | x.value]),\n"
        "     value_median: apoc.coll.sort([x IN rows WHERE x.dm_id = dm_id | x.value])\n"
        "                     [toInteger(size([x IN rows WHERE x.dm_id = dm_id]) / 2)],\n"
        "     value_q1: apoc.coll.sort([x IN rows WHERE x.dm_id = dm_id | x.value])\n"
        "                 [toInteger(size([x IN rows WHERE x.dm_id = dm_id]) * 0.25)],\n"
        "     value_q3: apoc.coll.sort([x IN rows WHERE x.dm_id = dm_id | x.value])\n"
        "                 [toInteger(size([x IN rows WHERE x.dm_id = dm_id]) * 0.75)],\n"
        "     dm_value_min:    head([x IN rows WHERE x.dm_id = dm_id | x.dm_vmin]),\n"
        "     dm_value_q1:     head([x IN rows WHERE x.dm_id = dm_id | x.dm_vq1]),\n"
        "     dm_value_median: head([x IN rows WHERE x.dm_id = dm_id | x.dm_vmed]),\n"
        "     dm_value_q3:     head([x IN rows WHERE x.dm_id = dm_id | x.dm_vq3]),\n"
        "     dm_value_max:    head([x IN rows WHERE x.dm_id = dm_id | x.dm_vmax]),\n"
        "     rank_min: apoc.coll.min(\n"
        "       [x IN rows WHERE x.dm_id = dm_id AND x.rank IS NOT NULL | x.rank]),\n"
        "     rank_max: apoc.coll.max(\n"
        "       [x IN rows WHERE x.dm_id = dm_id AND x.rank IS NOT NULL | x.rank])\n"
        "    }] AS by_metric,\n"
        "  apoc.coll.max([dm_id IN apoc.coll.toSet([x IN rows | x.dm_id]) |\n"
        "                 size([x IN rows WHERE x.dm_id = dm_id])]) AS genes_per_metric_max,\n"
        "  toFloat(apoc.coll.sort([dm_id IN apoc.coll.toSet([x IN rows | x.dm_id]) |\n"
        "                          size([x IN rows WHERE x.dm_id = dm_id])])\n"
        "          [toInteger(size(apoc.coll.toSet([x IN rows | x.dm_id])) / 2)])\n"
        "    AS genes_per_metric_median"
    )
    return cypher, params


def build_genes_by_numeric_metric(
    *,
    derived_metric_ids: list[str],
    locus_tags: list[str] | None = None,
    min_value: float | None = None,
    max_value: float | None = None,
    min_percentile: float | None = None,
    max_percentile: float | None = None,
    bucket: list[str] | None = None,
    max_rank: int | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for genes_by_numeric_metric.

    Takes the gate-validated `derived_metric_ids` list. Same edge-level
    filter set as the summary builder. Returns 14 compact columns
    (per-row gene + DM identity + gate echoes + value extras), plus 13
    verbose columns when verbose=True.

    NOTE: adjusted_p_value, significant declared in Pydantic Result with
    default=None, NOT in current Cypher RETURN — no edge in today's KG
    carries those props (no DM has has_p_value='p_value') and including them
    produces CyVer schema warnings. p_value (raw, edge-side) is also
    deferred for the same reason. Re-add CASE-gated RETURN columns
    (`CASE WHEN dm.has_p_value = 'p_value' THEN r.<col> ELSE null END`)
    when a has_p_value='p_value' DM lands.

    RETURN keys (compact, 14 columns): locus_tag, gene_name, product,
    gene_category, organism_name, derived_metric_id, name, value_kind,
    rankable, has_p_value, value, rank_by_metric, metric_percentile,
    metric_bucket.

    RETURN keys (verbose adds, 13 columns): metric_type,
    field_description, unit, compartment, experiment_id, publication_doi,
    treatment_type, background_factors, treatment, light_condition,
    experimental_context, gene_function_description, gene_summary.
    """
    params: dict = {"derived_metric_ids": derived_metric_ids}

    conditions: list[str] = ["dm.id IN $derived_metric_ids"]
    if locus_tags is not None:
        conditions.append("g.locus_tag IN $locus_tags")
        params["locus_tags"] = locus_tags
    if min_value is not None:
        conditions.append("r.value >= $min_value")
        params["min_value"] = min_value
    if max_value is not None:
        conditions.append("r.value <= $max_value")
        params["max_value"] = max_value
    if min_percentile is not None:
        conditions.append("r.metric_percentile >= $min_percentile")
        params["min_percentile"] = min_percentile
    if max_percentile is not None:
        conditions.append("r.metric_percentile <= $max_percentile")
        params["max_percentile"] = max_percentile
    if bucket is not None:
        conditions.append("r.metric_bucket IN $bucket")
        params["bucket"] = bucket
    if max_rank is not None:
        conditions.append("r.rank_by_metric <= $max_rank")
        params["max_rank"] = max_rank

    where_block = "WHERE " + " AND ".join(conditions) + "\n"

    verbose_cols = ""
    if verbose:
        verbose_cols = (
            ",\n       dm.metric_type AS metric_type"
            ",\n       dm.field_description AS field_description"
            ",\n       dm.unit AS unit"
            ",\n       dm.compartment AS compartment"
            ",\n       dm.experiment_id AS experiment_id"
            ",\n       dm.publication_doi AS publication_doi"
            ",\n       coalesce(dm.treatment_type, []) AS treatment_type"
            ",\n       coalesce(dm.background_factors, []) AS background_factors"
            ",\n       dm.treatment AS treatment"
            ",\n       dm.light_condition AS light_condition"
            ",\n       dm.experimental_context AS experimental_context"
            ",\n       g.function_description AS gene_function_description"
            ",\n       g.gene_summary AS gene_summary"
        )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    cypher = (
        "MATCH (dm:DerivedMetric)-[r:Derived_metric_quantifies_gene]->(g:Gene)\n"
        f"{where_block}"
        "RETURN g.locus_tag AS locus_tag,\n"
        "       g.gene_name AS gene_name,\n"
        "       g.product AS product,\n"
        "       g.gene_category AS gene_category,\n"
        "       g.organism_name AS organism_name,\n"
        "       dm.id AS derived_metric_id,\n"
        "       dm.name AS name,\n"
        "       dm.value_kind AS value_kind,\n"
        "       dm.rankable = 'rankable' AS rankable,\n"
        "       dm.has_p_value = 'p_value' AS has_p_value,\n"
        "       r.value AS value,\n"
        "       CASE WHEN dm.rankable = 'rankable' THEN r.rank_by_metric ELSE null END AS rank_by_metric,\n"
        "       CASE WHEN dm.rankable = 'rankable' THEN r.metric_percentile ELSE null END AS metric_percentile,\n"
        "       CASE WHEN dm.rankable = 'rankable' THEN r.metric_bucket ELSE null END AS metric_bucket"
        f"{verbose_cols}\n"
        "ORDER BY r.rank_by_metric ASC, r.value DESC, dm.id ASC, g.locus_tag ASC"
        f"{skip_clause}{limit_clause}"
    )
    return cypher, params


def build_genes_by_boolean_metric_diagnostics(
    *,
    derived_metric_ids: list[str] | None = None,
    metric_types: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    publication_doi: list[str] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
) -> tuple[str, dict]:
    """Pre-flight DM selection probe for boolean drill-down.

    Deliberately omits `organism` and `value_kind` from the WHERE clause
    — both are returned as plain columns (`organism_name`, `value_kind`)
    so api/ can classify a mismatched id/metric_type into `not_matched_*`
    (wrong kind — sibling-tool warning) or `not_matched_organism` (right
    kind, wrong organism) instead of it silently disappearing into
    `not_found_*`. Every other scoping filter still applies here.

    RETURN keys (one row per DM matching selection + non-kind/organism
    scoping, any kind, any organism, 6 columns): derived_metric_id,
    metric_type, value_kind, name, total_gene_count, organism_name.
    """
    conditions, params = _list_derived_metrics_where(
        metric_types=metric_types,
        compartment=compartment,
        treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases,
        publication_doi=publication_doi,
        experiment_ids=experiment_ids,
        derived_metric_ids=derived_metric_ids,
    )

    where_block = "WHERE " + " AND ".join(conditions) + "\n"

    cypher = (
        "MATCH (dm:DerivedMetric)\n"
        f"{where_block}"
        "RETURN dm.id AS derived_metric_id,\n"
        "       dm.metric_type AS metric_type,\n"
        "       dm.value_kind AS value_kind,\n"
        "       dm.name AS name,\n"
        "       dm.total_gene_count AS total_gene_count,\n"
        "       dm.organism_name AS organism_name\n"
        "ORDER BY dm.id ASC"
    )
    return cypher, params


def build_genes_by_boolean_metric_summary(
    *,
    derived_metric_ids: list[str],
    locus_tags: list[str] | None = None,
    flag: bool | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for genes_by_boolean_metric.

    Takes the diagnostics-validated `derived_metric_ids` list plus the
    edge-level `flag` filter. Boolean DMs have no rankable / has_p_value
    gates so no gate-resolution step is needed.

    `flag` is NOT a hard MATCH-time predicate — it is computed per-row as
    `flag_match` and applied only to the top-level `filtered` collection
    (total_matching / by_organism / .../ genes_per_metric_*). This keeps
    `rows` (all edges for the selected DMs) intact so `by_metric` always
    carries an entry for every selected DM — including a positive-only DM
    under `flag=False`, where `count`/`false_count` correctly read 0
    instead of the DM vanishing from the envelope entirely (llm-review
    2b.3).

    RETURN keys: total_matching, total_derived_metrics, total_genes,
    by_organism, by_compartment, by_publication, by_experiment,
    by_value, top_categories_raw, by_metric (per-DM filtered + full-DM
    precomputed counts), genes_per_metric_max, genes_per_metric_median.
    """
    params: dict = {"derived_metric_ids": derived_metric_ids}

    conditions: list[str] = ["dm.id IN $derived_metric_ids"]
    if locus_tags is not None:
        conditions.append("g.locus_tag IN $locus_tags")
        params["locus_tags"] = locus_tags

    where_block = "WHERE " + " AND ".join(conditions) + "\n"

    if flag is not None:
        # Edge property `value` is a two-state string ('flagged' / 'not_flagged').
        params["flag_str"] = two_state("value", flag)
        flag_match_expr = "r.value = $flag_str"
    else:
        flag_match_expr = "true"

    cypher = (
        "MATCH (dm:DerivedMetric)-[r:Derived_metric_flags_gene]->(g:Gene)\n"
        f"{where_block}"
        "WITH collect({\n"
        "  dm_id: dm.id, dm_name: dm.name, mt: dm.metric_type, vk: dm.value_kind,\n"
        "  org: g.organism_name, cat: coalesce(g.gene_category, 'Unknown'),\n"
        "  comp: dm.compartment, doi: dm.publication_doi, exp: dm.experiment_id,\n"
        "  lt: g.locus_tag,\n"
        "  value: r.value,\n"
        f"  flag_match: {flag_match_expr},\n"
        "  dm_total: dm.total_gene_count,\n"
        "  dm_true: dm.flag_true_count,\n"
        "  dm_false: dm.flag_false_count\n"
        "}) AS rows\n"
        "WITH rows, [x IN rows WHERE x.flag_match] AS filtered\n"
        "RETURN\n"
        "  size(filtered) AS total_matching,\n"
        "  size(apoc.coll.toSet([x IN filtered | x.dm_id])) AS total_derived_metrics,\n"
        "  size(apoc.coll.toSet([x IN filtered | x.lt])) AS total_genes,\n"
        "  apoc.coll.frequencies([x IN filtered | x.org]) AS by_organism,\n"
        "  apoc.coll.frequencies([x IN filtered | x.comp]) AS by_compartment,\n"
        "  apoc.coll.frequencies([x IN filtered | x.doi]) AS by_publication,\n"
        "  apoc.coll.frequencies([x IN filtered | x.exp]) AS by_experiment,\n"
        "  apoc.coll.frequencies([x IN filtered | x.value]) AS by_value,\n"
        "  apoc.coll.frequencies([x IN filtered | x.cat]) AS top_categories_raw,\n"
        "  [dm_id IN apoc.coll.toSet([x IN rows | x.dm_id]) |\n"
        "    {derived_metric_id: dm_id,\n"
        "     name:        head([x IN rows WHERE x.dm_id = dm_id | x.dm_name]),\n"
        "     metric_type: head([x IN rows WHERE x.dm_id = dm_id | x.mt]),\n"
        "     value_kind:  head([x IN rows WHERE x.dm_id = dm_id | x.vk]),\n"
        "     count:       size([x IN filtered WHERE x.dm_id = dm_id]),\n"
        "     true_count:  size([x IN rows WHERE x.dm_id = dm_id AND x.value = 'flagged']),\n"
        "     false_count: size([x IN rows WHERE x.dm_id = dm_id AND x.value = 'not_flagged']),\n"
        "     dm_total_gene_count: head([x IN rows WHERE x.dm_id = dm_id | x.dm_total]),\n"
        "     dm_true_count:  head([x IN rows WHERE x.dm_id = dm_id | x.dm_true]),\n"
        "     dm_false_count: head([x IN rows WHERE x.dm_id = dm_id | x.dm_false])\n"
        "    }] AS by_metric,\n"
        "  apoc.coll.max([dm_id IN apoc.coll.toSet([x IN filtered | x.dm_id]) |\n"
        "                 size([x IN filtered WHERE x.dm_id = dm_id])]) AS genes_per_metric_max,\n"
        "  toFloat(apoc.coll.sort([dm_id IN apoc.coll.toSet([x IN filtered | x.dm_id]) |\n"
        "                          size([x IN filtered WHERE x.dm_id = dm_id])])\n"
        "          [toInteger(size(apoc.coll.toSet([x IN filtered | x.dm_id])) / 2)])\n"
        "    AS genes_per_metric_median"
    )
    return cypher, params


def build_genes_by_boolean_metric(
    *,
    derived_metric_ids: list[str],
    locus_tags: list[str] | None = None,
    flag: bool | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for genes_by_boolean_metric.

    11 compact RETURN columns (per-row gene + DM identity + value),
    plus 13 verbose columns. No CASE-gate wrappers: boolean edges have
    no rankable / has_p_value extras.

    RETURN keys (compact, 11): locus_tag, gene_name, product, gene_category,
    organism_name, derived_metric_id, name, value_kind, rankable,
    has_p_value, value.

    RETURN keys (verbose adds, 13): metric_type, field_description, unit,
    compartment, experiment_id, publication_doi, treatment_type,
    background_factors, treatment, light_condition, experimental_context,
    gene_function_description, gene_summary.
    """
    params: dict = {"derived_metric_ids": derived_metric_ids}

    conditions: list[str] = ["dm.id IN $derived_metric_ids"]
    if locus_tags is not None:
        conditions.append("g.locus_tag IN $locus_tags")
        params["locus_tags"] = locus_tags
    if flag is not None:
        # Edge property `value` is a two-state string ('flagged' / 'not_flagged').
        conditions.append("r.value = $flag_str")
        params["flag_str"] = two_state("value", flag)

    where_block = "WHERE " + " AND ".join(conditions) + "\n"

    verbose_cols = ""
    if verbose:
        verbose_cols = (
            ",\n       dm.metric_type AS metric_type"
            ",\n       dm.field_description AS field_description"
            ",\n       dm.unit AS unit"
            ",\n       dm.compartment AS compartment"
            ",\n       dm.experiment_id AS experiment_id"
            ",\n       dm.publication_doi AS publication_doi"
            ",\n       coalesce(dm.treatment_type, []) AS treatment_type"
            ",\n       coalesce(dm.background_factors, []) AS background_factors"
            ",\n       dm.treatment AS treatment"
            ",\n       dm.light_condition AS light_condition"
            ",\n       dm.experimental_context AS experimental_context"
            ",\n       g.function_description AS gene_function_description"
            ",\n       g.gene_summary AS gene_summary"
        )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    cypher = (
        "MATCH (dm:DerivedMetric)-[r:Derived_metric_flags_gene]->(g:Gene)\n"
        f"{where_block}"
        "RETURN g.locus_tag AS locus_tag,\n"
        "       g.gene_name AS gene_name,\n"
        "       g.product AS product,\n"
        "       g.gene_category AS gene_category,\n"
        "       g.organism_name AS organism_name,\n"
        "       dm.id AS derived_metric_id,\n"
        "       dm.name AS name,\n"
        "       dm.value_kind AS value_kind,\n"
        "       dm.rankable = 'rankable' AS rankable,\n"
        "       dm.has_p_value = 'p_value' AS has_p_value,\n"
        "       r.value AS value"
        f"{verbose_cols}\n"
        "ORDER BY dm.id ASC, g.locus_tag ASC"
        f"{skip_clause}{limit_clause}"
    )
    return cypher, params


def build_genes_by_categorical_metric_diagnostics(
    *,
    derived_metric_ids: list[str] | None = None,
    metric_types: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    publication_doi: list[str] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
) -> tuple[str, dict]:
    """Pre-flight DM selection probe for categorical drill-down.

    Deliberately omits `organism` and `value_kind` from the WHERE clause
    — both are returned as plain columns (`organism_name`, `value_kind`)
    so api/ can classify a mismatched id/metric_type into `not_matched_*`
    (wrong kind — sibling-tool warning) or `not_matched_organism` (right
    kind, wrong organism) instead of it silently disappearing into
    `not_found_*`. Every other scoping filter still applies here.

    RETURN keys (one row per DM matching selection + non-kind/organism
    scoping, any kind, any organism, 7 columns): derived_metric_id,
    metric_type, value_kind, name, total_gene_count, organism_name,
    allowed_categories.
    """
    conditions, params = _list_derived_metrics_where(
        metric_types=metric_types,
        compartment=compartment,
        treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases,
        publication_doi=publication_doi,
        experiment_ids=experiment_ids,
        derived_metric_ids=derived_metric_ids,
    )

    where_block = "WHERE " + " AND ".join(conditions) + "\n"

    cypher = (
        "MATCH (dm:DerivedMetric)\n"
        f"{where_block}"
        "RETURN dm.id AS derived_metric_id,\n"
        "       dm.metric_type AS metric_type,\n"
        "       dm.value_kind AS value_kind,\n"
        "       dm.name AS name,\n"
        "       dm.total_gene_count AS total_gene_count,\n"
        "       dm.organism_name AS organism_name,\n"
        "       dm.allowed_categories AS allowed_categories\n"
        "ORDER BY dm.id ASC"
    )
    return cypher, params


def build_genes_by_categorical_metric_summary(
    *,
    derived_metric_ids: list[str],
    locus_tags: list[str] | None = None,
    categories: list[str] | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for genes_by_categorical_metric.

    Takes the diagnostics-validated `derived_metric_ids` list plus the
    edge-level `categories` filter (api/ has already validated each
    category against the union of allowed_categories per DM).

    RETURN keys: total_matching, total_derived_metrics, total_genes,
    by_organism, by_compartment, by_publication, by_experiment,
    by_category, top_categories_raw, by_metric (per-DM filtered slice +
    full-DM precomputed histogram via dm.category_labels /
    dm.category_counts), genes_per_metric_max, genes_per_metric_median.
    """
    params: dict = {"derived_metric_ids": derived_metric_ids}

    conditions: list[str] = ["dm.id IN $derived_metric_ids"]
    if locus_tags is not None:
        conditions.append("g.locus_tag IN $locus_tags")
        params["locus_tags"] = locus_tags
    if categories is not None:
        conditions.append("r.value IN $categories")
        params["categories"] = categories

    where_block = "WHERE " + " AND ".join(conditions) + "\n"

    cypher = (
        "MATCH (dm:DerivedMetric)-[r:Derived_metric_classifies_gene]->(g:Gene)\n"
        f"{where_block}"
        "WITH collect({\n"
        "  dm_id: dm.id, dm_name: dm.name, mt: dm.metric_type, vk: dm.value_kind,\n"
        "  org: g.organism_name, cat: coalesce(g.gene_category, 'Unknown'),\n"
        "  comp: dm.compartment, doi: dm.publication_doi, exp: dm.experiment_id,\n"
        "  lt: g.locus_tag,\n"
        "  value: r.value,\n"
        "  dm_total: dm.total_gene_count,\n"
        "  dm_labels: dm.category_labels,\n"
        "  dm_counts: dm.category_counts,\n"
        "  dm_allowed: dm.allowed_categories\n"
        "}) AS rows\n"
        "RETURN\n"
        "  size(rows) AS total_matching,\n"
        "  size(apoc.coll.toSet([x IN rows | x.dm_id])) AS total_derived_metrics,\n"
        "  size(apoc.coll.toSet([x IN rows | x.lt])) AS total_genes,\n"
        "  apoc.coll.frequencies([x IN rows | x.org]) AS by_organism,\n"
        "  apoc.coll.frequencies([x IN rows | x.comp]) AS by_compartment,\n"
        "  apoc.coll.frequencies([x IN rows | x.doi]) AS by_publication,\n"
        "  apoc.coll.frequencies([x IN rows | x.exp]) AS by_experiment,\n"
        "  apoc.coll.frequencies([x IN rows | x.value]) AS by_category,\n"
        "  apoc.coll.frequencies([x IN rows | x.cat]) AS top_categories_raw,\n"
        "  [dm_id IN apoc.coll.toSet([x IN rows | x.dm_id]) |\n"
        "    {derived_metric_id: dm_id,\n"
        "     name:        head([x IN rows WHERE x.dm_id = dm_id | x.dm_name]),\n"
        "     metric_type: head([x IN rows WHERE x.dm_id = dm_id | x.mt]),\n"
        "     value_kind:  head([x IN rows WHERE x.dm_id = dm_id | x.vk]),\n"
        "     count:       size([x IN rows WHERE x.dm_id = dm_id]),\n"
        "     by_category: apoc.coll.frequencies([x IN rows WHERE x.dm_id = dm_id | x.value]),\n"
        "     allowed_categories:  head([x IN rows WHERE x.dm_id = dm_id | x.dm_allowed]),\n"
        "     dm_total_gene_count: head([x IN rows WHERE x.dm_id = dm_id | x.dm_total]),\n"
        "     dm_by_category:\n"
        "       [i IN range(0,\n"
        "            size(head([x IN rows WHERE x.dm_id = dm_id | x.dm_labels])) - 1)\n"
        "        | {item:  head([x IN rows WHERE x.dm_id = dm_id | x.dm_labels])[i],\n"
        "           count: head([x IN rows WHERE x.dm_id = dm_id | x.dm_counts])[i]}]\n"
        "    }] AS by_metric,\n"
        "  apoc.coll.max([dm_id IN apoc.coll.toSet([x IN rows | x.dm_id]) |\n"
        "                 size([x IN rows WHERE x.dm_id = dm_id])]) AS genes_per_metric_max,\n"
        "  toFloat(apoc.coll.sort([dm_id IN apoc.coll.toSet([x IN rows | x.dm_id]) |\n"
        "                          size([x IN rows WHERE x.dm_id = dm_id])])\n"
        "          [toInteger(size(apoc.coll.toSet([x IN rows | x.dm_id])) / 2)])\n"
        "    AS genes_per_metric_median"
    )
    return cypher, params


def build_genes_by_categorical_metric(
    *,
    derived_metric_ids: list[str],
    locus_tags: list[str] | None = None,
    categories: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for genes_by_categorical_metric.

    11 compact RETURN columns (per-row gene + DM identity + value),
    plus 14 verbose columns (= boolean's 13 verbose + allowed_categories).
    No CASE-gate wrappers: categorical edges have no rankable / has_p_value
    extras.

    RETURN keys (compact, 11): locus_tag, gene_name, product, gene_category,
    organism_name, derived_metric_id, name, value_kind, rankable,
    has_p_value, value.

    RETURN keys (verbose adds, 14): metric_type, field_description, unit,
    compartment, experiment_id, publication_doi, treatment_type,
    background_factors, treatment, light_condition, experimental_context,
    gene_function_description, gene_summary, allowed_categories.
    """
    params: dict = {"derived_metric_ids": derived_metric_ids}

    conditions: list[str] = ["dm.id IN $derived_metric_ids"]
    if locus_tags is not None:
        conditions.append("g.locus_tag IN $locus_tags")
        params["locus_tags"] = locus_tags
    if categories is not None:
        conditions.append("r.value IN $categories")
        params["categories"] = categories

    where_block = "WHERE " + " AND ".join(conditions) + "\n"

    verbose_cols = ""
    if verbose:
        verbose_cols = (
            ",\n       dm.metric_type AS metric_type"
            ",\n       dm.field_description AS field_description"
            ",\n       dm.unit AS unit"
            ",\n       dm.compartment AS compartment"
            ",\n       dm.experiment_id AS experiment_id"
            ",\n       dm.publication_doi AS publication_doi"
            ",\n       coalesce(dm.treatment_type, []) AS treatment_type"
            ",\n       coalesce(dm.background_factors, []) AS background_factors"
            ",\n       dm.treatment AS treatment"
            ",\n       dm.light_condition AS light_condition"
            ",\n       dm.experimental_context AS experimental_context"
            ",\n       g.function_description AS gene_function_description"
            ",\n       g.gene_summary AS gene_summary"
            ",\n       dm.allowed_categories AS allowed_categories"
        )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    cypher = (
        "MATCH (dm:DerivedMetric)-[r:Derived_metric_classifies_gene]->(g:Gene)\n"
        f"{where_block}"
        "RETURN g.locus_tag AS locus_tag,\n"
        "       g.gene_name AS gene_name,\n"
        "       g.product AS product,\n"
        "       g.gene_category AS gene_category,\n"
        "       g.organism_name AS organism_name,\n"
        "       dm.id AS derived_metric_id,\n"
        "       dm.name AS name,\n"
        "       dm.value_kind AS value_kind,\n"
        "       dm.rankable = 'rankable' AS rankable,\n"
        "       dm.has_p_value = 'p_value' AS has_p_value,\n"
        "       r.value AS value"
        f"{verbose_cols}\n"
        "ORDER BY r.value ASC, dm.id ASC, g.locus_tag ASC"
        f"{skip_clause}{limit_clause}"
    )
    return cypher, params


# ---------------------------------------------------------------------------
# genes_by_metabolite — two-arm metabolism + transport detail builders + summary
# ---------------------------------------------------------------------------


def _genes_by_metabolite_metabolism_where(
    *,
    metabolite_ids: list[str],
    organism_names: list[str],
    exclude_metabolite_ids: list[str] | None = None,
    ec_numbers: list[str] | None = None,
    mass_balance: str | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
) -> tuple[list[str], dict]:
    """Build WHERE conditions + params for the metabolism arm."""
    conditions: list[str] = [
        "m.id IN $metabolite_ids",
        "g.organism_name IN $organism_names",
    ]
    params: dict = {
        "metabolite_ids": metabolite_ids,
        "organism_names": organism_names,
    }
    if exclude_metabolite_ids:
        conditions.append("(NOT (m.id IN $exclude_metabolite_ids))")
        params["exclude_metabolite_ids"] = exclude_metabolite_ids
    if ec_numbers:
        conditions.append(
            "ANY(ec IN $ec_numbers WHERE ec IN coalesce(r.ec_numbers, []))"
        )
        params["ec_numbers"] = ec_numbers
    if mass_balance is not None:
        conditions.append("r.mass_balance = $mass_balance")
        params["mass_balance"] = mass_balance
    if metabolite_pathway_ids:
        conditions.append(
            "ANY(p IN $metabolite_pathway_ids "
            "WHERE p IN coalesce(m.pathway_ids, []))"
        )
        params["metabolite_pathway_ids"] = metabolite_pathway_ids
    if gene_categories:
        conditions.append("g.gene_category IN $gene_categories")
        params["gene_categories"] = gene_categories
    return conditions, params


def _genes_by_metabolite_shared_where(
    *,
    metabolite_ids: list[str],
    organism_names: list[str],
    exclude_metabolite_ids: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
) -> tuple[list[str], dict]:
    """Shared gbm filters on `g` / `m` (both TCDB routes take exactly these)."""
    conditions: list[str] = [
        "m.id IN $metabolite_ids",
        "g.organism_name IN $organism_names",
    ]
    params: dict = {
        "metabolite_ids": metabolite_ids,
        "organism_names": organism_names,
    }
    if exclude_metabolite_ids:
        conditions.append("(NOT (m.id IN $exclude_metabolite_ids))")
        params["exclude_metabolite_ids"] = exclude_metabolite_ids
    if metabolite_pathway_ids:
        conditions.append(
            "ANY(p IN $metabolite_pathway_ids "
            "WHERE p IN coalesce(m.pathway_ids, []))"
        )
        params["metabolite_pathway_ids"] = metabolite_pathway_ids
    if gene_categories:
        conditions.append("g.gene_category IN $gene_categories")
        params["gene_categories"] = gene_categories
    return conditions, params


def _genes_by_metabolite_transport_where(
    *,
    metabolite_ids: list[str],
    organism_names: list[str],
    exclude_metabolite_ids: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
) -> tuple[list[str], dict]:
    """Build WHERE conditions + params for the transport arm (direct rows).

    Always carries the direct gate (`gt.tcdb_gate = 'direct'`, G1).

    `ec_numbers` / `mass_balance` are not accepted here — they are
    metabolism-arm filters and the transport arm is unaffected by them.
    """
    conditions, params = _genes_by_metabolite_shared_where(
        metabolite_ids=metabolite_ids, organism_names=organism_names,
        exclude_metabolite_ids=exclude_metabolite_ids,
        metabolite_pathway_ids=metabolite_pathway_ids,
        gene_categories=gene_categories,
    )
    conditions.insert(2, TCDB_DIRECT_GATE_PREDICATE)
    return conditions, params


def build_genes_by_metabolite_metabolism(
    *,
    metabolite_ids: list[str],
    organism_names: list[str],
    exclude_metabolite_ids: list[str] | None = None,
    ec_numbers: list[str] | None = None,
    mass_balance: str | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build Cypher for the metabolism arm of genes_by_metabolite.

    RETURN keys (compact, 13 + 2 null-padding columns to align with the
    transport arm): locus_tag, gene_name, product, evidence_source
    ('metabolism'), the TCDB columns tcdb_route / attached_tcdb_id /
    tcdb_direction / tcdb_identity / tcdb_calls /
    tcdb_substrate_system_count (all null), reaction_id,
    reaction_name, ec_numbers, mass_balance, tcdb_family_id (null),
    tcdb_family_name (null), metabolite_id, metabolite_name,
    metabolite_formula, metabolite_mass, metabolite_chebi_id,
    metabolite_structure_kind.

    Verbose adds: gene_category, metabolite_inchikey, metabolite_smiles,
    metabolite_mnxm_id, metabolite_hmdb_id, reaction_mnxr_id,
    reaction_rhea_ids, tcdb_level_kind (null), tc_class_id (null).
    """
    conditions, params = _genes_by_metabolite_metabolism_where(
        metabolite_ids=metabolite_ids,
        organism_names=organism_names,
        exclude_metabolite_ids=exclude_metabolite_ids,
        ec_numbers=ec_numbers,
        mass_balance=mass_balance,
        metabolite_pathway_ids=metabolite_pathway_ids,
        gene_categories=gene_categories,
    )
    where_block = "WHERE " + " AND ".join(conditions) + "\n"

    verbose_cols = (
        ",\n       g.gene_category AS gene_category"
        ",\n       m.inchikey AS metabolite_inchikey"
        ",\n       m.smiles AS metabolite_smiles"
        ",\n       m.mnxm_id AS metabolite_mnxm_id"
        ",\n       m.hmdb_id AS metabolite_hmdb_id"
        ",\n       r.mnxr_id AS reaction_mnxr_id"
        ",\n       r.rhea_ids AS reaction_rhea_ids"
        ",\n       null AS tcdb_level_kind"
        ",\n       null AS tc_class_id"
        ",\n       null AS go_chebi_ids"
        if verbose else ""
    )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    cypher = (
        "MATCH (g:Gene)-[:Gene_catalyzes_reaction]->"
        "(r:Reaction)-[:Reaction_has_metabolite]->(m:Metabolite)\n"
        f"{where_block}"
        "RETURN g.locus_tag AS locus_tag,\n"
        "       g.gene_name AS gene_name,\n"
        "       g.product AS product,\n"
        "       'metabolism' AS evidence_source,\n"
        f"{_TCDB_NULL_COLUMNS}"
        "       r.id AS reaction_id,\n"
        "       r.name AS reaction_name,\n"
        "       coalesce(r.ec_numbers, []) AS ec_numbers,\n"
        "       r.mass_balance AS mass_balance,\n"
        "       null AS tcdb_family_id,\n"
        "       null AS tcdb_family_name,\n"
        "       m.id AS metabolite_id,\n"
        "       m.name AS metabolite_name,\n"
        "       m.formula AS metabolite_formula,\n"
        "       m.mass AS metabolite_mass,\n"
        "       m.chebi_id AS metabolite_chebi_id,\n"
        "       m.structure_kind AS metabolite_structure_kind,\n"
        f"{_GO_NULL_COLUMNS},\n"
        "       'metabolite' AS target_kind"
        f"{verbose_cols}\n"
        "ORDER BY metabolite_id, reaction_id, locus_tag"
        f"{skip_clause}{limit_clause}"
    )
    return cypher, params


def build_genes_by_metabolite_transport(
    *,
    metabolite_ids: list[str],
    organism_names: list[str],
    exclude_metabolite_ids: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build Cypher for the transport arm (direct rows) of genes_by_metabolite.

    `tcdb_gate = 'direct'` edges only (G1) — the gene's edge points at a
    `tc_system` curated with the metabolite. One row per (gene, system,
    metabolite): a pair carrying two direct edges (eggNOG + best hit, tier +
    best hit) collapses onto the G2 representative edge.

    RETURN keys (compact): locus_tag, gene_name, product,
    evidence_source ('transport'), tcdb_route ('direct'), reaction_id
    (null), reaction_name (null), ec_numbers (null), mass_balance (null),
    tcdb_family_id (the system), tcdb_family_name, attached_tcdb_id (=
    tcdb_family_id), tcdb_direction (system `direction`), tcdb_identity
    (representative edge `identity`; null on eggNOG), tcdb_calls (lineage
    call kinds, precedence order), tcdb_substrate_system_count (null),
    metabolite_id, metabolite_name, metabolite_formula, metabolite_mass,
    metabolite_chebi_id, metabolite_structure_kind, the GO null columns, target_kind.

    Sort: metabolite_id, tcdb_identity DESC (nulls last), tcdb_family_id,
    locus_tag.

    Verbose adds: gene_category, metabolite_inchikey, metabolite_smiles,
    metabolite_mnxm_id, metabolite_hmdb_id, reaction_mnxr_id (null),
    reaction_rhea_ids (null), tcdb_level_kind, tc_class_id.

    `ec_numbers` / `mass_balance` are not accepted (per per-arm filter
    scope rule); passing them raises `TypeError`.
    """
    conditions, params = _genes_by_metabolite_transport_where(
        metabolite_ids=metabolite_ids,
        organism_names=organism_names,
        exclude_metabolite_ids=exclude_metabolite_ids,
        metabolite_pathway_ids=metabolite_pathway_ids,
        gene_categories=gene_categories,
    )
    paging = _tcdb_paging(params, limit, offset)
    cypher = (
        f"{_TCDB_TRANSPORT_MATCH}\n"
        "WHERE " + " AND ".join(conditions) + "\n"
        "WITH g, tf, m, collect(gt) AS gts\n"
        f"WITH g, tf, m, {_tcdb_rep_edge('gts')} AS rep\n"
        + _tcdb_transport_return(route="direct", verbose=verbose)
        + f"ORDER BY metabolite_id, {_TCDB_IDENTITY_ORDER},"
        " tcdb_family_id, locus_tag"
        f"{paging}"
    )
    return cypher, params


def build_genes_by_metabolite_tcdb_family(
    *,
    metabolite_ids: list[str],
    organism_names: list[str],
    exclude_metabolite_ids: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Family-walk rows of genes_by_metabolite (include_tcdb_family_substrates).

    A fallback for genes TCDB could not place in a system: starts from the
    gene's `tcdb_gate = 'annotated'` edges onto a family / subfamily node
    that passes start rules 1-4 (`_tcdb_walk_start_where`), walks
    `Tcdb_family_is_a_tcdb_family*1..4` down to descendant `tc_system`
    nodes and on to their substrates (both substrate edge types). A row
    whose (gene, metabolite) already has a direct row is dropped.

    Grain: one row per (gene, attached node, metabolite). RETURN keys are
    the direct arm's, with tcdb_route 'family', tcdb_family_id =
    attached_tcdb_id = the attached node, tcdb_direction = the attached
    node's direction, tcdb_identity from the gene's edge to it, and
    tcdb_substrate_system_count = the number of descendant systems curated
    with the metabolite. Sort as the direct arm.

    Arm-scoped filters (`ec_numbers`, `mass_balance`) are not accepted.
    """
    conditions, params = _genes_by_metabolite_shared_where(
        metabolite_ids=metabolite_ids, organism_names=organism_names,
        exclude_metabolite_ids=exclude_metabolite_ids,
        metabolite_pathway_ids=metabolite_pathway_ids,
        gene_categories=gene_categories,
    )
    paging = _tcdb_paging(params, limit, offset)
    cypher = (
        _tcdb_walk_match(conditions, anchor="metabolite")
        + "WITH g, a AS tf, m, max(nsys) AS nsys,"
        " collect(DISTINCT gt) AS gts\n"
        f"WITH g, tf, m, nsys, {_tcdb_rep_edge('gts')} AS rep\n"
        + _tcdb_transport_return(
            route="family", verbose=verbose, system_count="nsys",
        )
        + f"ORDER BY metabolite_id, {_TCDB_IDENTITY_ORDER},"
        " tcdb_family_id, locus_tag"
        f"{paging}"
    )
    return cypher, params


def _tcdb_family_hint_cypher(
    *, walk_conditions: list[str], skipped_block: str,
    anchor: Literal["gene", "metabolite"],
    extra_calls: str = "", extra_return: str = "",
) -> str:
    """Shared one-row hint: what the walk would add + the capped starts."""
    return (
        "CALL {\n"
        + _tcdb_walk_match(walk_conditions, anchor=anchor, indent="  ")
        + "  RETURN count(DISTINCT g) AS hint_genes,"
        " count(DISTINCT m) AS hint_metabolites,\n"
        "         count(DISTINCT [g.locus_tag, a.id, m.id]) AS hint_rows,\n"
        "         collect(DISTINCT coalesce(g.gene_name, g.locus_tag))[0..8]"
        " AS example_genes\n"
        "}\n"
        "CALL {\n"
        + skipped_block
        + "  WITH DISTINCT g, a\n"
        "  ORDER BY g.locus_tag, a.id\n"
        "  RETURN collect({locus_tag: g.locus_tag, tcdb_id: a.id,"
        " tcdb_substrate_count: a.tcdb_substrate_count}) AS skipped\n"
        "}\n"
        + extra_calls
        + "RETURN {genes: hint_genes, metabolites: hint_metabolites,"
        " rows: hint_rows} AS tcdb_family_substrates_not_shown,\n"
        "       skipped AS tcdb_family_substrates_skipped,\n"
        f"       example_genes{extra_return}"
    )


def build_genes_by_metabolite_tcdb_family_hint(
    *,
    metabolite_ids: list[str],
    organism_names: list[str],
    exclude_metabolite_ids: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
) -> tuple[str, dict]:
    """Family-substrates hint for genes_by_metabolite (always one row).

    `tcdb_family_substrates_not_shown` {genes, metabolites, rows}: what
    `include_tcdb_family_substrates=True` would add (start rules 1-4, the
    cap and the dedupe vs direct rows applied). `tcdb_family_substrates_skipped`
    [{locus_tag, tcdb_id, tcdb_substrate_count}]: genes whose walk start
    (rules 1-3) is over the breadth cap but whose start node's systems carry
    a requested metabolite the gene has no direct row for — the
    "superfamily call, substrate unknown" genes for this query.
    """
    conditions, params = _genes_by_metabolite_shared_where(
        metabolite_ids=metabolite_ids, organism_names=organism_names,
        exclude_metabolite_ids=exclude_metabolite_ids,
        metabolite_pathway_ids=metabolite_pathway_ids,
        gene_categories=gene_categories,
    )
    skipped_block = _tcdb_walk_match(
        conditions, anchor="metabolite", indent="  ", cap_op=">",
    )
    cypher = _tcdb_family_hint_cypher(
        walk_conditions=conditions, skipped_block=skipped_block,
        anchor="metabolite",
    )
    return cypher, params


def _genes_by_metabolite_go_transport_where(
    *,
    metabolite_ids: list[str],
    organism_names: list[str],
    exclude_metabolite_ids: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
    go_namespace: list[str] | None = None,
    go_evidence: list[str] | None = None,
) -> tuple[list[str], dict]:
    """WHERE conditions + params for the gbm GO transport arm.

    Shared filters (bind `g` / `m`) plus the GO-arm-only `go_namespace`
    (mapped to `$go_gene_edge_types`) / `go_evidence` filters on the
    gene→GO edge `r`; arm-scoped `ec_numbers` / `mass_balance` are not
    accepted.
    """
    conditions: list[str] = [
        "m.id IN $metabolite_ids",
        "g.organism_name IN $organism_names",
    ]
    params: dict = {
        "metabolite_ids": metabolite_ids,
        "organism_names": organism_names,
    }
    if exclude_metabolite_ids:
        conditions.append("(NOT (m.id IN $exclude_metabolite_ids))")
        params["exclude_metabolite_ids"] = exclude_metabolite_ids
    if metabolite_pathway_ids:
        conditions.append(
            "ANY(p IN $metabolite_pathway_ids "
            "WHERE p IN coalesce(m.pathway_ids, []))"
        )
        params["metabolite_pathway_ids"] = metabolite_pathway_ids
    if gene_categories:
        conditions.append("g.gene_category IN $gene_categories")
        params["gene_categories"] = gene_categories
    go_conds, go_params = _go_gene_edge_filters(go_namespace, go_evidence)
    conditions.extend(go_conds)
    params.update(go_params)
    return conditions, params


def build_genes_by_metabolite_go_transport(
    *,
    metabolite_ids: list[str],
    organism_names: list[str],
    exclude_metabolite_ids: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
    include_ancestors: bool = False,
    go_namespace: list[str] | None = None,
    go_evidence: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build Cypher for the GO transport arm of genes_by_metabolite.

    Gene -> own GO term (MF / BP) -> has-primary-input target
    (Metabolite | ChemicalRole). `include_ancestors=True` adds inherited
    rows via GO is_a ancestors (dedup + min-depth grain, spec §6.1).
    `go_namespace` / `go_evidence` filter the gene→GO edge in both
    branches (the inherited branch's dedup NOT EXISTS stays unfiltered).

    RETURN keys (compact): the 18 shared gbm columns (TCDB / reaction
    columns null; evidence_source 'go_transport'), then go_term_id,
    go_term_name, go_namespace ('molecular_function' |
    'biological_process', from type(t)), go_evidence, go_sources,
    go_term_depth (0 direct; n is_a hops), go_axiom_term_id,
    go_axiom_term_name, target_kind ('metabolite' | 'chemical_role').

    Verbose adds: gene_category, metabolite_inchikey, metabolite_smiles,
    metabolite_mnxm_id, metabolite_hmdb_id, reaction_mnxr_id (null),
    reaction_rhea_ids (null), tcdb_level_kind (null), tc_class_id (null),
    go_chebi_ids.

    Sort: go_term_depth, metabolite_id, MF before BP, evidence
    (curated < family_inferred < domain_inferred), go_term_id, locus_tag.

    `ec_numbers` / `mass_balance` are not accepted (per-arm filter scope
    rule); passing them raises `TypeError`.
    """
    conditions, params = _genes_by_metabolite_go_transport_where(
        metabolite_ids=metabolite_ids,
        organism_names=organism_names,
        exclude_metabolite_ids=exclude_metabolite_ids,
        metabolite_pathway_ids=metabolite_pathway_ids,
        gene_categories=gene_categories,
        go_namespace=go_namespace,
        go_evidence=go_evidence,
    )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    cypher = (
        _go_transport_call(conditions, include_ancestors=include_ancestors)
        + "\n"
        + _go_transport_detail_return(verbose)
        + "ORDER BY go_term_depth, metabolite_id, "
        f"{_GO_NS_RANK_CYPHER}, {_GO_EVIDENCE_RANK_CYPHER}, "
        "go_term_id, locus_tag"
        f"{skip_clause}{limit_clause}"
    )
    return cypher, params


def _tcdb_direct_summary_block(conditions: list[str]) -> str:
    """Direct transport arm body for the gbm / mbg summary UNION.

    The arm row carries no per-edge value; `RETURN DISTINCT` collapses a
    (gene, system, metabolite) triple's several direct edges into one row
    (G2 grain) even when this arm is alone (no UNION to dedupe).
    """
    return (
        f"  {_TCDB_TRANSPORT_MATCH}\n"
        "  WHERE " + " AND ".join(conditions) + "\n"
        "  RETURN DISTINCT g, null AS r, tf, m, 'transport' AS es,\n"
        "         'direct' AS troute, null AS go, null AS gdepth"
    )


def _tcdb_family_summary_block(
    conditions: list[str], *, anchor: Literal["gene", "metabolite"],
) -> str:
    """Family-walk arm body for the gbm / mbg summary UNION (opt-in).

    `tf` is the attached start node; `RETURN DISTINCT` collapses to the walk
    grain (gene, attached node, metabolite) even without a UNION.
    """
    return (
        _tcdb_walk_match(conditions, anchor=anchor, indent="  ")
        + "  RETURN DISTINCT g, null AS r, a AS tf, m, 'transport' AS es,\n"
        "         'family' AS troute, null AS go, null AS gdepth"
    )


def build_genes_by_metabolite_summary(
    *,
    metabolite_ids: list[str],
    organism_names: list[str],
    exclude_metabolite_ids: list[str] | None = None,
    ec_numbers: list[str] | None = None,
    mass_balance: str | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
    arms: tuple[str, ...] = ("metabolism", "transport"),
    include_ancestors: bool = False,
    go_namespace: list[str] | None = None,
    go_evidence: list[str] | None = None,
    include_tcdb_family_substrates: bool = False,
) -> tuple[str, dict]:
    """Build single-pass aggregation Cypher for genes_by_metabolite.

    Per-arm filter scope (matches detail builders): `ec_numbers` and
    `mass_balance` apply only to the metabolism arm of the UNION;
    `metabolite_pathway_ids` and `gene_categories` apply to every arm. The
    transport arm walks `tcdb_gate = 'direct'` edges only (G1);
    `include_tcdb_family_substrates=True` adds the family-walk arm (rows
    tagged `tcdb_route = 'family'`, grain gene × attached node ×
    metabolite) to the UNION — ignored when the transport arm is not
    selected. The family-substrates hint is its own query
    (`build_genes_by_metabolite_tcdb_family_hint`).

    `arms` selects which arm bodies are emitted in the inner CALL{...}
    subquery ("metabolism", "transport", "go_transport"; the GO arm takes
    the shared filters only, and `include_ancestors` adds its inherited
    is_a branch). The transport arm also walks
    `Tcdb_family_transports_chemical_role`. Per-entity rollups carry
    `go_transport_rows`; RETURN also carries `rows_by_go_term_depth`
    (`[{go_term_depth, count}]`, `[]` when the GO arm is absent). When only one arm is selected, the other's MATCH path is
    omitted entirely.

    RETURN keys: total_matching, gene_count_total, reaction_count_total,
    transporter_count_total, metabolite_count_total,
    rows_by_evidence_source (long-format list of {evidence_source, count}),
    rows_by_tcdb_route (long-format list of {tcdb_route, count},
       transport rows only),
    by_metabolite (per-metabolite rollup with metabolism_rows /
       tcdb_direct_rows / tcdb_family_rows),
    top_reactions, top_tcdb_families (entries carry level_kind, tcdb_route
       and the node's direction),
    top_gene_categories, top_genes (entries carry tcdb_direct_rows,
       tcdb_family_rows and the KG precompute tcdb_assignment_count).

    Route agreement (go-transport-followups §4.4): after the arm UNION a
    pair-grouping pass tags every row with `pair_sources` (sorted distinct
    evidence sources of its (gene, metabolite_id) pair) and UNWINDs back,
    so row counts are unchanged. RETURN also carries
    by_evidence_source_combination (`[{evidence_sources, pair_count}]`,
    unsorted — api sorts; `[]` on an empty result); by_metabolite entries carry multi_source_gene_count and top_genes
    entries multi_source_metabolite_count (≥2 sources).
    `go_namespace` / `go_evidence` filter the GO arm only (both branches;
    the inherited dedup NOT EXISTS stays unfiltered).

    The api/ layer post-processes some apoc.coll outputs into the
    documented top-N shape; the contract here is the RETURN keys and
    their semantics.
    """
    params: dict = {
        "metabolite_ids": metabolite_ids,
        "organism_names": organism_names,
    }

    arm_blocks: list[str] = []

    if "metabolism" in arms:
        m_conditions, m_params = _genes_by_metabolite_metabolism_where(
            metabolite_ids=metabolite_ids,
            organism_names=organism_names,
            exclude_metabolite_ids=exclude_metabolite_ids,
            ec_numbers=ec_numbers,
            mass_balance=mass_balance,
            metabolite_pathway_ids=metabolite_pathway_ids,
            gene_categories=gene_categories,
        )
        params.update(m_params)
        m_where = "  WHERE " + " AND ".join(m_conditions) + "\n"
        arm_blocks.append(
            "  MATCH (g:Gene)-[:Gene_catalyzes_reaction]->"
            "(r:Reaction)-[:Reaction_has_metabolite]->(m:Metabolite)\n"
            f"{m_where}"
            "  RETURN g, r, null AS tf, m, 'metabolism' AS es,"
            " null AS troute, null AS go, null AS gdepth"
        )

    if "transport" in arms:
        t_conditions, t_params = _genes_by_metabolite_transport_where(
            metabolite_ids=metabolite_ids,
            organism_names=organism_names,
            exclude_metabolite_ids=exclude_metabolite_ids,
            metabolite_pathway_ids=metabolite_pathway_ids,
            gene_categories=gene_categories,
        )
        params.update(t_params)
        arm_blocks.append(_tcdb_direct_summary_block(t_conditions))
        if include_tcdb_family_substrates:
            w_conditions, _ = _genes_by_metabolite_shared_where(
                metabolite_ids=metabolite_ids,
                organism_names=organism_names,
                exclude_metabolite_ids=exclude_metabolite_ids,
                metabolite_pathway_ids=metabolite_pathway_ids,
                gene_categories=gene_categories,
            )
            arm_blocks.append(_tcdb_family_summary_block(
                w_conditions, anchor="metabolite"))

    if "go_transport" in arms:
        g_conditions, g_params = _genes_by_metabolite_go_transport_where(
            metabolite_ids=metabolite_ids,
            organism_names=organism_names,
            exclude_metabolite_ids=exclude_metabolite_ids,
            metabolite_pathway_ids=metabolite_pathway_ids,
            gene_categories=gene_categories,
            go_namespace=go_namespace,
            go_evidence=go_evidence,
        )
        params.update(g_params)
        arm_blocks.append(_go_transport_summary_block(
            g_conditions, include_ancestors=include_ancestors,
        ))

    union_body = "\n  UNION\n".join(arm_blocks)

    cypher = (
        "CALL {\n"
        f"{union_body}\n"
        "}\n"
        + _PAIR_GROUPING_PASS
        +         "WITH count(*) AS total_matching,\n"
        "     count(DISTINCT g) AS gene_count_total,\n"
        "     count(DISTINCT r) AS reaction_count_total,\n"
        "     count(DISTINCT tf) AS transporter_count_total,\n"
        "     count(DISTINCT m) AS metabolite_count_total,\n"
        "     collect({\n"
        "       locus_tag: g.locus_tag,\n"
        "       gene_name: g.gene_name,\n"
        "       gene_category: g.gene_category,\n"
        "       tcdb_assignment_count: coalesce(g.tcdb_assignment_count, 0),\n"
        "       reaction_id: r.id,\n"
        "       reaction_name: r.name,\n"
        "       reaction_ec_numbers: coalesce(r.ec_numbers, []),\n"
        "       tcdb_family_id: tf.id,\n"
        "       tcdb_family_name: coalesce(tf.display_name, tf.name),\n"
        "       tcdb_family_level_kind: tf.level_kind,\n"
        "       tcdb_family_direction: tf.direction,\n"
        "       metabolite_id: m.id,\n"
        "       metabolite_name: m.name,\n"
        "       metabolite_formula: m.formula,\n"
        "       metabolite_structure_kind: m.structure_kind,\n"
        "       es: es,\n"
        "       tcdb_route: troute,\n"
        "       go_term_depth: gdepth,\n"
        "       pair_sources: pair_sources\n"
        "     }) AS rows\n"
        "WITH total_matching, gene_count_total, reaction_count_total,\n"
        "     transporter_count_total, metabolite_count_total, rows,\n"
        "     [es IN apoc.coll.toSet([row IN rows | row.es]) |\n"
        "        {evidence_source: es,\n"
        "         count: size([row IN rows WHERE row.es = es])}]"
        " AS rows_by_evidence_source,\n"
        "     [tr IN apoc.coll.toSet("
        "[row IN rows WHERE row.tcdb_route IS NOT NULL"
        " | row.tcdb_route]) |\n"
        "        {tcdb_route: tr,\n"
        "         count: size([row IN rows WHERE row.tcdb_route = tr])}]"
        " AS rows_by_tcdb_route\n"
        "// Per-metabolite rollup with per-evidence row breakdowns\n"
        "WITH total_matching, gene_count_total, reaction_count_total,\n"
        "     transporter_count_total, metabolite_count_total, rows,\n"
        "     rows_by_evidence_source, rows_by_tcdb_route,\n"
        "     [mid IN apoc.coll.toSet([row IN rows | row.metabolite_id]) |\n"
        "        {metabolite_id: mid,\n"
        "         name: head([row IN rows WHERE row.metabolite_id = mid"
        " | row.metabolite_name]),\n"
        "         formula: head([row IN rows WHERE row.metabolite_id = mid"
        " | row.metabolite_formula]),\n"
        "         rows: size([row IN rows WHERE row.metabolite_id = mid]),\n"
        "         gene_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.metabolite_id = mid | row.locus_tag])),\n"
        "         reaction_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.metabolite_id = mid AND row.reaction_id"
        " IS NOT NULL | row.reaction_id])),\n"
        "         transporter_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.metabolite_id = mid AND row.tcdb_family_id"
        " IS NOT NULL | row.tcdb_family_id])),\n"
        "         metabolism_rows: size("
        "[row IN rows WHERE row.metabolite_id = mid"
        " AND row.es = 'metabolism']),\n"
        "         tcdb_direct_rows: size("
        "[row IN rows WHERE row.metabolite_id = mid"
        " AND row.tcdb_route = 'direct']),\n"
        "         tcdb_family_rows: size("
        "[row IN rows WHERE row.metabolite_id = mid"
        " AND row.tcdb_route = 'family']),\n"
        "         go_transport_rows: size("
        "[row IN rows WHERE row.metabolite_id = mid"
        " AND row.es = 'go_transport']),\n"
        "         multi_source_gene_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.metabolite_id = mid"
        " AND size(row.pair_sources) > 1 | row.locus_tag]))}]"
        " AS by_metabolite\n"
        "// Top-N rollups: api/ layer trims to top 10 by gene_count\n"
        "WITH total_matching, gene_count_total, reaction_count_total,\n"
        "     transporter_count_total, metabolite_count_total,\n"
        "     rows_by_evidence_source, rows_by_tcdb_route,\n"
        "     by_metabolite, rows,\n"
        "     [rid IN apoc.coll.toSet("
        "[row IN rows WHERE row.reaction_id IS NOT NULL | row.reaction_id]) |\n"
        "        {reaction_id: rid,\n"
        "         name: head("
        "[row IN rows WHERE row.reaction_id = rid | row.reaction_name]),\n"
        "         ec_numbers: head("
        "[row IN rows WHERE row.reaction_id = rid"
        " | row.reaction_ec_numbers]),\n"
        "         gene_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.reaction_id = rid | row.locus_tag])),\n"
        "         metabolite_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.reaction_id = rid"
        " | row.metabolite_id]))}] AS top_reactions,\n"
        "     [tfid IN apoc.coll.toSet("
        "[row IN rows WHERE row.tcdb_family_id IS NOT NULL"
        " | row.tcdb_family_id]) |\n"
        "        {tcdb_family_id: tfid,\n"
        "         tcdb_family_name: head("
        "[row IN rows WHERE row.tcdb_family_id = tfid"
        " | row.tcdb_family_name]),\n"
        "         level_kind: head("
        "[row IN rows WHERE row.tcdb_family_id = tfid"
        " | row.tcdb_family_level_kind]),\n"
        "         tcdb_route: head("
        "[row IN rows WHERE row.tcdb_family_id = tfid"
        " | row.tcdb_route]),\n"
        "         direction: head("
        "[row IN rows WHERE row.tcdb_family_id = tfid"
        " | row.tcdb_family_direction]),\n"
        "         gene_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.tcdb_family_id = tfid | row.locus_tag])),\n"
        "         metabolite_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.tcdb_family_id = tfid"
        " | row.metabolite_id]))}]"
        " AS top_tcdb_families,\n"
        "     [cat IN apoc.coll.toSet("
        "[row IN rows WHERE row.gene_category IS NOT NULL"
        " | row.gene_category]) |\n"
        "        {category: cat,\n"
        "         gene_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.gene_category = cat | row.locus_tag]))}]"
        " AS top_gene_categories,\n"
        "     [lt IN apoc.coll.toSet([row IN rows | row.locus_tag]) |\n"
        "        {locus_tag: lt,\n"
        "         gene_name: head("
        "[row IN rows WHERE row.locus_tag = lt | row.gene_name]),\n"
        "         tcdb_assignment_count: head("
        "[row IN rows WHERE row.locus_tag = lt"
        " | row.tcdb_assignment_count]),\n"
        "         reaction_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.locus_tag = lt AND row.reaction_id"
        " IS NOT NULL | row.reaction_id])),\n"
        "         transporter_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.locus_tag = lt AND row.tcdb_family_id"
        " IS NOT NULL | row.tcdb_family_id])),\n"
        "         metabolite_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.locus_tag = lt | row.metabolite_id])),\n"
        "         metabolism_rows: size("
        "[row IN rows WHERE row.locus_tag = lt"
        " AND row.es = 'metabolism']),\n"
        "         tcdb_direct_rows: size("
        "[row IN rows WHERE row.locus_tag = lt"
        " AND row.tcdb_route = 'direct']),\n"
        "         tcdb_family_rows: size("
        "[row IN rows WHERE row.locus_tag = lt"
        " AND row.tcdb_route = 'family']),\n"
        "         go_transport_rows: size("
        "[row IN rows WHERE row.locus_tag = lt"
        " AND row.es = 'go_transport']),\n"
        "         multi_source_metabolite_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.locus_tag = lt"
        " AND size(row.pair_sources) > 1 | row.metabolite_id]))}] AS top_genes\n"
        "RETURN total_matching, gene_count_total, reaction_count_total,\n"
        "       transporter_count_total, metabolite_count_total,\n"
        "       rows_by_evidence_source, rows_by_tcdb_route,\n"
        "       by_metabolite, top_reactions, top_tcdb_families,\n"
        "       top_gene_categories, top_genes,\n"
        "       [d IN apoc.coll.toSet([row IN rows WHERE row.es = 'go_transport' | row.go_term_depth]) |\n"
        "          {go_term_depth: d, count: size([row IN rows WHERE row.es = 'go_transport' AND row.go_term_depth = d])}]"
        " AS rows_by_go_term_depth,\n"
        "       " + _BY_EVIDENCE_SOURCE_COMBINATION
    )
    return cypher, params


# ---------------------------------------------------------------------------
# metabolites_by_gene (MBG) — Tool 3 of the chemistry slice-1 symmetric set.
#
# Mirrors genes_by_metabolite (GBM) with these MBG-specific differences:
#   - anchor flips to locus_tags + organism (single-organism enforced)
#   - new metabolite_elements filter (uniform across both arms)
#   - per-arm filter scope identical to GBM (ec_numbers / mass_balance →
#     metabolism only; include_tcdb_family_substrates → transport only;
#     metabolite_pathway_ids / gene_categories / metabolite_ids /
#     metabolite_elements → uniform)
#   - transport sort: tcdb_identity desc (nulls last) then
#     input-gene order via
#     apoc.coll.indexOf($locus_tags, locus_tag), then locus_tag, then
#     metabolite_id
#   - summary builder gains two new envelope keys: by_element +
#     top_metabolite_pathways
#
# Spec: docs/tool-specs/metabolites_by_gene.md
# ---------------------------------------------------------------------------


def _metabolites_by_gene_metabolism_where(
    *,
    locus_tags: list[str],
    organism_names: list[str],
    metabolite_elements: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    ec_numbers: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    mass_balance: str | None = None,
    gene_categories: list[str] | None = None,
) -> tuple[list[str], dict]:
    """Build WHERE conditions + params for the MBG metabolism arm."""
    conditions: list[str] = [
        "g.locus_tag IN $locus_tags",
        "g.organism_name IN $organism_names",
    ]
    params: dict = {
        "locus_tags": locus_tags,
        "organism_names": organism_names,
    }
    if metabolite_ids:
        conditions.append("m.id IN $metabolite_ids")
        params["metabolite_ids"] = metabolite_ids
    if exclude_metabolite_ids:
        conditions.append("(NOT (m.id IN $exclude_metabolite_ids))")
        params["exclude_metabolite_ids"] = exclude_metabolite_ids
    if metabolite_elements:
        conditions.append(
            "ALL(elem IN $metabolite_elements "
            "WHERE elem IN coalesce(m.elements, []))"
        )
        params["metabolite_elements"] = metabolite_elements
    if ec_numbers:
        conditions.append(
            "ANY(ec IN $ec_numbers WHERE ec IN coalesce(r.ec_numbers, []))"
        )
        params["ec_numbers"] = ec_numbers
    if mass_balance is not None:
        conditions.append("r.mass_balance = $mass_balance")
        params["mass_balance"] = mass_balance
    if metabolite_pathway_ids:
        conditions.append(
            "ANY(p IN $metabolite_pathway_ids "
            "WHERE p IN coalesce(m.pathway_ids, []))"
        )
        params["metabolite_pathway_ids"] = metabolite_pathway_ids
    if gene_categories:
        conditions.append("g.gene_category IN $gene_categories")
        params["gene_categories"] = gene_categories
    return conditions, params


def _metabolites_by_gene_shared_where(
    *,
    locus_tags: list[str],
    organism_names: list[str],
    metabolite_elements: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
) -> tuple[list[str], dict]:
    """Shared mbg filters on `g` / `m` (both TCDB routes take exactly these)."""
    conditions: list[str] = [
        "g.locus_tag IN $locus_tags",
        "g.organism_name IN $organism_names",
    ]
    params: dict = {
        "locus_tags": locus_tags,
        "organism_names": organism_names,
    }
    if metabolite_ids:
        conditions.append("m.id IN $metabolite_ids")
        params["metabolite_ids"] = metabolite_ids
    if exclude_metabolite_ids:
        conditions.append("(NOT (m.id IN $exclude_metabolite_ids))")
        params["exclude_metabolite_ids"] = exclude_metabolite_ids
    if metabolite_elements:
        conditions.append(
            "ALL(elem IN $metabolite_elements "
            "WHERE elem IN coalesce(m.elements, []))"
        )
        params["metabolite_elements"] = metabolite_elements
    if metabolite_pathway_ids:
        conditions.append(
            "ANY(p IN $metabolite_pathway_ids "
            "WHERE p IN coalesce(m.pathway_ids, []))"
        )
        params["metabolite_pathway_ids"] = metabolite_pathway_ids
    if gene_categories:
        conditions.append("g.gene_category IN $gene_categories")
        params["gene_categories"] = gene_categories
    return conditions, params


def _metabolites_by_gene_transport_where(
    *,
    locus_tags: list[str],
    organism_names: list[str],
    metabolite_elements: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
) -> tuple[list[str], dict]:
    """Build WHERE conditions + params for the MBG transport arm (direct).

    Always carries the direct gate (`gt.tcdb_gate = 'direct'`, G1).

    `ec_numbers` / `mass_balance` are not accepted here — they are
    metabolism-arm filters and the transport arm is unaffected by them.
    """
    conditions, params = _metabolites_by_gene_shared_where(
        locus_tags=locus_tags, organism_names=organism_names,
        metabolite_elements=metabolite_elements,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        metabolite_pathway_ids=metabolite_pathway_ids,
        gene_categories=gene_categories,
    )
    conditions.insert(2, TCDB_DIRECT_GATE_PREDICATE)
    return conditions, params


def build_metabolites_by_gene_metabolism(
    *,
    locus_tags: list[str],
    organism_names: list[str],
    metabolite_elements: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    ec_numbers: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    mass_balance: str | None = None,
    gene_categories: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build Cypher for the metabolism arm of metabolites_by_gene.

    RETURN keys (compact, 16 columns aligned with the transport arm):
    locus_tag, gene_name, product, evidence_source ('metabolism'),
    the TCDB transport columns (all null), reaction_id, reaction_name,
    ec_numbers, mass_balance, tcdb_family_id (null), tcdb_family_name
    (null), metabolite_id, metabolite_name, metabolite_formula,
    metabolite_mass, metabolite_chebi_id, metabolite_structure_kind.

    Verbose adds: gene_category, metabolite_inchikey, metabolite_smiles,
    metabolite_mnxm_id, metabolite_hmdb_id, reaction_mnxr_id,
    reaction_rhea_ids, tcdb_level_kind (null), tc_class_id (null).

    Transport-only switches (`include_tcdb_family_substrates`) are not
    accepted (per-arm filter scope rule).

    Sort: precision_tier (constant 0 for metabolism), then input-gene
    order via apoc.coll.indexOf($locus_tags, locus_tag), then locus_tag,
    then metabolite_id. Surfaces metabolism rows first when api/
    layer concatenates per-arm results into a globally sorted slice.
    """
    conditions, params = _metabolites_by_gene_metabolism_where(
        locus_tags=locus_tags,
        organism_names=organism_names,
        metabolite_elements=metabolite_elements,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        ec_numbers=ec_numbers,
        metabolite_pathway_ids=metabolite_pathway_ids,
        mass_balance=mass_balance,
        gene_categories=gene_categories,
    )
    where_block = "WHERE " + " AND ".join(conditions) + "\n"

    verbose_cols = (
        ",\n       g.gene_category AS gene_category"
        ",\n       m.inchikey AS metabolite_inchikey"
        ",\n       m.smiles AS metabolite_smiles"
        ",\n       m.mnxm_id AS metabolite_mnxm_id"
        ",\n       m.hmdb_id AS metabolite_hmdb_id"
        ",\n       r.mnxr_id AS reaction_mnxr_id"
        ",\n       r.rhea_ids AS reaction_rhea_ids"
        ",\n       null AS tcdb_level_kind"
        ",\n       null AS tc_class_id"
        ",\n       null AS go_chebi_ids"
        if verbose else ""
    )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    cypher = (
        "MATCH (g:Gene)-[:Gene_catalyzes_reaction]->"
        "(r:Reaction)-[:Reaction_has_metabolite]->(m:Metabolite)\n"
        f"{where_block}"
        "RETURN g.locus_tag AS locus_tag,\n"
        "       g.gene_name AS gene_name,\n"
        "       g.product AS product,\n"
        "       'metabolism' AS evidence_source,\n"
        f"{_TCDB_NULL_COLUMNS}"
        "       r.id AS reaction_id,\n"
        "       r.name AS reaction_name,\n"
        "       coalesce(r.ec_numbers, []) AS ec_numbers,\n"
        "       r.mass_balance AS mass_balance,\n"
        "       null AS tcdb_family_id,\n"
        "       null AS tcdb_family_name,\n"
        "       m.id AS metabolite_id,\n"
        "       m.name AS metabolite_name,\n"
        "       m.formula AS metabolite_formula,\n"
        "       m.mass AS metabolite_mass,\n"
        "       m.chebi_id AS metabolite_chebi_id,\n"
        "       m.structure_kind AS metabolite_structure_kind,\n"
        f"{_GO_NULL_COLUMNS},\n"
        "       'metabolite' AS target_kind"
        f"{verbose_cols}\n"
        "ORDER BY 0,"
        " apoc.coll.indexOf($locus_tags, locus_tag),"
        " locus_tag, metabolite_id, reaction_id"
        f"{skip_clause}{limit_clause}"
    )
    return cypher, params


def build_metabolites_by_gene_transport(
    *,
    locus_tags: list[str],
    organism_names: list[str],
    metabolite_elements: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build Cypher for the transport arm (direct rows) of metabolites_by_gene.

    `tcdb_gate = 'direct'` edges only (G1), one row per (gene, system,
    metabolite) on the G2 representative edge, so the distinct Metabolite
    targets per gene equal the gene's precomputed
    `transported_metabolite_count`.

    RETURN keys: as `build_genes_by_metabolite_transport` (tcdb_route
    'direct', tcdb_family_id = attached_tcdb_id = the system,
    tcdb_direction, tcdb_identity, tcdb_calls,
    tcdb_substrate_system_count null).

    `ec_numbers` / `mass_balance` are not accepted (per-arm filter
    scope rule); passing them raises `TypeError`.

    Sort: tcdb_identity DESC (nulls last), then input-gene order via
    apoc.coll.indexOf($locus_tags, locus_tag), then locus_tag,
    metabolite_id, tcdb_family_id.
    """
    conditions, params = _metabolites_by_gene_transport_where(
        locus_tags=locus_tags,
        organism_names=organism_names,
        metabolite_elements=metabolite_elements,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        metabolite_pathway_ids=metabolite_pathway_ids,
        gene_categories=gene_categories,
    )
    paging = _tcdb_paging(params, limit, offset)
    cypher = (
        f"{_TCDB_TRANSPORT_MATCH}\n"
        "WHERE " + " AND ".join(conditions) + "\n"
        "WITH g, tf, m, collect(gt) AS gts\n"
        f"WITH g, tf, m, {_tcdb_rep_edge('gts')} AS rep\n"
        + _tcdb_transport_return(route="direct", verbose=verbose)
        + f"ORDER BY {_TCDB_IDENTITY_ORDER},"
        " apoc.coll.indexOf($locus_tags, locus_tag),"
        " locus_tag, metabolite_id, tcdb_family_id"
        f"{paging}"
    )
    return cypher, params


def build_metabolites_by_gene_tcdb_family(
    *,
    locus_tags: list[str],
    organism_names: list[str],
    metabolite_elements: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Family-walk rows of metabolites_by_gene (include_tcdb_family_substrates).

    Same walk, start rules, grain, dedupe and RETURN keys as
    `build_genes_by_metabolite_tcdb_family`, anchored on the input genes.
    Sort as the mbg direct arm.
    """
    conditions, params = _metabolites_by_gene_shared_where(
        locus_tags=locus_tags, organism_names=organism_names,
        metabolite_elements=metabolite_elements,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        metabolite_pathway_ids=metabolite_pathway_ids,
        gene_categories=gene_categories,
    )
    paging = _tcdb_paging(params, limit, offset)
    cypher = (
        _tcdb_walk_match(conditions, anchor="gene")
        + "WITH g, a AS tf, m, max(nsys) AS nsys,"
        " collect(DISTINCT gt) AS gts\n"
        f"WITH g, tf, m, nsys, {_tcdb_rep_edge('gts')} AS rep\n"
        + _tcdb_transport_return(
            route="family", verbose=verbose, system_count="nsys",
        )
        + f"ORDER BY {_TCDB_IDENTITY_ORDER},"
        " apoc.coll.indexOf($locus_tags, locus_tag),"
        " locus_tag, metabolite_id, tcdb_family_id"
        f"{paging}"
    )
    return cypher, params


def build_metabolites_by_gene_tcdb_family_hint(
    *,
    locus_tags: list[str],
    organism_names: list[str],
    metabolite_elements: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
) -> tuple[str, dict]:
    """Family-substrates hint for metabolites_by_gene (always one row).

    `tcdb_family_substrates_not_shown` {genes, metabolites, rows}: what
    `include_tcdb_family_substrates=True` would add for the input genes
    (shared metabolite filters, start rules 1-4, dedupe vs direct).
    `tcdb_family_substrates_skipped` [{locus_tag, tcdb_id,
    tcdb_substrate_count}]: input genes' walk starts (rules 1-3) over the
    breadth cap; with a metabolite filter (metabolite_ids /
    metabolite_elements / metabolite_pathway_ids / exclude_metabolite_ids)
    only starts whose descendant systems carry a matching metabolite the
    gene has no direct row for. `tcdb_no_direct_genes` [{locus_tag, walkable, capped}] (input
    order): input genes with gate-passing TCDB edges but no direct edge;
    `walkable` is false when no start survives the cap; `capped` is true
    when a start is over the cap (a superfamily-level call, substrate
    unknown) -- independent of the metabolite filters.
    """
    conditions, params = _metabolites_by_gene_shared_where(
        locus_tags=locus_tags, organism_names=organism_names,
        metabolite_elements=metabolite_elements,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        metabolite_pathway_ids=metabolite_pathway_ids,
        gene_categories=gene_categories,
    )
    gene_conditions, metabolite_conditions = _split_gene_metabolite_conditions(
        conditions)
    gene_where = " AND ".join(gene_conditions)
    capped = _tcdb_walk_start_where(cap_op=">").replace("\n", "\n  ")
    if metabolite_conditions:
        # backlog 2d.6: a metabolite filter scopes the skipped list like the
        # gbm hint — a capped start counts only when its descendant systems
        # carry a matching metabolite the gene has no direct row for.
        skipped_block = _tcdb_walk_match(
            conditions, anchor="gene", indent="  ", cap_op=">",
        )
    else:
        skipped_block = (
            "  MATCH (g:Gene)-[gt:Gene_has_tcdb_family]->(a:TcdbFamily)\n"
            f"  WHERE {gene_where}\n"
            f"    AND {capped}\n"
        )
    walkable = _tcdb_walk_start_where().replace("\n", "\n    ")
    # unscoped by metabolite filters: the api's superfamily warning needs it
    capped_inner = _tcdb_walk_start_where(cap_op=">").replace("\n", "\n    ")
    gate_pass = _gate_pass_predicate(ONTOLOGY_CONFIG["tcdb"]["gate"], "gp")
    extra_calls = (
        "CALL {\n"
        "  MATCH (g:Gene)\n"
        f"  WHERE {gene_where}\n"
        "    AND EXISTS { MATCH (g)-[gp:Gene_has_tcdb_family]->()"
        f" WHERE {gate_pass} }}\n"
        "    AND NOT EXISTS { MATCH (g)-[gn:Gene_has_tcdb_family]->()"
        " WHERE gn.tcdb_gate = 'direct' }\n"
        "  WITH g, EXISTS {\n"
        "    MATCH (g)-[gt:Gene_has_tcdb_family]->(a:TcdbFamily)\n"
        f"    WHERE {walkable}\n"
        "  } AS walkable, EXISTS {\n"
        "    MATCH (g)-[gt:Gene_has_tcdb_family]->(a:TcdbFamily)\n"
        f"    WHERE {capped_inner}\n"
        "  } AS capped\n"
        "  ORDER BY apoc.coll.indexOf($locus_tags, g.locus_tag)\n"
        "  RETURN collect({locus_tag: g.locus_tag, walkable: walkable,"
        " capped: capped}) AS no_direct\n"
        "}\n"
    )
    cypher = _tcdb_family_hint_cypher(
        walk_conditions=conditions, skipped_block=skipped_block,
        anchor="gene", extra_calls=extra_calls,
        extra_return=",\n       no_direct AS tcdb_no_direct_genes",
    )
    return cypher, params


def _metabolites_by_gene_go_transport_where(
    *,
    locus_tags: list[str],
    organism_names: list[str],
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    metabolite_elements: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    gene_categories: list[str] | None = None,
    go_namespace: list[str] | None = None,
    go_evidence: list[str] | None = None,
) -> tuple[list[str], dict]:
    """WHERE conditions + params for the mbg GO transport arm.

    Shared filters (bind `g` / `m`) plus the GO-arm-only `go_namespace`
    (mapped to `$go_gene_edge_types`) / `go_evidence` filters on the
    gene→GO edge `r`; arm-scoped `ec_numbers` / `mass_balance` are not
    accepted.
    """
    conditions: list[str] = [
        "g.locus_tag IN $locus_tags",
        "g.organism_name IN $organism_names",
    ]
    params: dict = {
        "locus_tags": locus_tags,
        "organism_names": organism_names,
    }
    if metabolite_ids:
        conditions.append("m.id IN $metabolite_ids")
        params["metabolite_ids"] = metabolite_ids
    if exclude_metabolite_ids:
        conditions.append("(NOT (m.id IN $exclude_metabolite_ids))")
        params["exclude_metabolite_ids"] = exclude_metabolite_ids
    if metabolite_elements:
        conditions.append(
            "ALL(elem IN $metabolite_elements "
            "WHERE elem IN coalesce(m.elements, []))"
        )
        params["metabolite_elements"] = metabolite_elements
    if metabolite_pathway_ids:
        conditions.append(
            "ANY(p IN $metabolite_pathway_ids "
            "WHERE p IN coalesce(m.pathway_ids, []))"
        )
        params["metabolite_pathway_ids"] = metabolite_pathway_ids
    if gene_categories:
        conditions.append("g.gene_category IN $gene_categories")
        params["gene_categories"] = gene_categories
    go_conds, go_params = _go_gene_edge_filters(go_namespace, go_evidence)
    conditions.extend(go_conds)
    params.update(go_params)
    return conditions, params


def build_metabolites_by_gene_go_transport(
    *,
    locus_tags: list[str],
    organism_names: list[str],
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    metabolite_elements: list[str] | None = None,
    gene_categories: list[str] | None = None,
    include_ancestors: bool = False,
    go_namespace: list[str] | None = None,
    go_evidence: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build Cypher for the GO transport arm of metabolites_by_gene.

    Same body and RETURN keys as `build_genes_by_metabolite_go_transport`
    with the anchor flipped to locus_tags (spec §6.2).
    `metabolite_elements` drops role rows and formula-less targets.
    `go_namespace` / `go_evidence` filter the gene→GO edge in both
    branches (the inherited branch's dedup NOT EXISTS stays unfiltered).

    Sort: go_term_depth, input-gene order via
    apoc.coll.indexOf($locus_tags, locus_tag), locus_tag, MF before BP,
    evidence (curated < family_inferred < domain_inferred), go_term_id,
    metabolite_id.

    `ec_numbers` / `mass_balance` are not accepted (per-arm filter scope
    rule); passing them raises `TypeError`.
    """
    conditions, params = _metabolites_by_gene_go_transport_where(
        locus_tags=locus_tags,
        organism_names=organism_names,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        metabolite_elements=metabolite_elements,
        metabolite_pathway_ids=metabolite_pathway_ids,
        gene_categories=gene_categories,
        go_namespace=go_namespace,
        go_evidence=go_evidence,
    )

    if offset:
        skip_clause = "\nSKIP $offset"
        params["offset"] = offset
    else:
        skip_clause = ""
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    cypher = (
        _go_transport_call(conditions, include_ancestors=include_ancestors)
        + "\n"
        + _go_transport_detail_return(verbose)
        + "ORDER BY go_term_depth, "
        "apoc.coll.indexOf($locus_tags, locus_tag), locus_tag, "
        f"{_GO_NS_RANK_CYPHER}, {_GO_EVIDENCE_RANK_CYPHER}, "
        "go_term_id, metabolite_id"
        f"{skip_clause}{limit_clause}"
    )
    return cypher, params


def build_metabolites_by_gene_summary(
    *,
    locus_tags: list[str],
    organism_names: list[str],
    metabolite_elements: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    ec_numbers: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    mass_balance: str | None = None,
    gene_categories: list[str] | None = None,
    arms: tuple[str, ...] = ("metabolism", "transport"),
    include_ancestors: bool = False,
    go_namespace: list[str] | None = None,
    go_evidence: list[str] | None = None,
    include_tcdb_family_substrates: bool = False,
) -> tuple[str, dict]:
    """Build single-pass aggregation Cypher for metabolites_by_gene.

    Per-arm filter scope (matches detail builders): `ec_numbers` and
    `mass_balance` apply only to the metabolism arm of the UNION;
    `metabolite_pathway_ids`, `gene_categories`, `metabolite_ids`, and
    `metabolite_elements` apply to every arm uniformly. The transport arm
    walks `tcdb_gate = 'direct'` edges only (G1);
    `include_tcdb_family_substrates=True` adds the family-walk arm
    (`tcdb_route = 'family'` rows) — ignored without the transport arm.
    The family-substrates hint is its own query
    (`build_metabolites_by_gene_tcdb_family_hint`).

    `arms` selects which arm bodies are emitted in the inner CALL{...}
    subquery ("metabolism", "transport", "go_transport"; the GO arm takes
    the shared filters only, and `include_ancestors` adds its inherited
    is_a branch). The transport arm also walks
    `Tcdb_family_transports_chemical_role`. Per-entity rollups carry
    `go_transport_rows`; RETURN also carries `rows_by_go_term_depth`
    (`[{go_term_depth, count}]`, `[]` when the GO arm is absent). When only one arm is selected, the other's MATCH path is
    omitted entirely (cheap api/-side `evidence_sources` skip).

    RETURN keys: total_matching, gene_count_total, reaction_count_total,
    transporter_count_total, metabolite_count_total,
    rows_by_evidence_source (long-format list of {evidence_source, count}),
    rows_by_tcdb_route (long-format list of {tcdb_route, count},
       transport rows only),
    by_gene (per-input-gene rollup with metabolism_rows /
       tcdb_direct_rows / tcdb_family_rows, plus the KG precompute
       tcdb_assignment_count),
    top_metabolites, top_reactions, top_tcdb_families,
    top_gene_categories, top_metabolite_pathways (NEW — chemistry-filtered
    to p.reaction_count >= 3), by_element (NEW — periodic-table-bounded
    rollup over m.elements), stereo_linked_metabolite_ids (distinct slice
    metabolite ids with a Metabolite_is_stereo_form_of edge in either
    direction — sources for the api-side stereo-form hint).

    Route agreement (go-transport-followups §4.4): after the arm UNION a
    pair-grouping pass tags every row with `pair_sources` (sorted distinct
    evidence sources of its (gene, metabolite_id) pair) and UNWINDs back,
    so row counts are unchanged. RETURN also carries
    by_evidence_source_combination (`[{evidence_sources, pair_count}]`,
    unsorted — api sorts; `[]` on an empty result); by_gene entries carry multi_source_metabolite_count and
    top_metabolites entries multi_source_gene_count (≥2 sources).
    `go_namespace` / `go_evidence` filter the GO arm only (both branches;
    the inherited dedup NOT EXISTS stays unfiltered).

    The api/ layer post-processes some apoc.coll outputs into the
    documented top-N shape; the contract here is the RETURN keys and
    their semantics.
    """
    params: dict = {
        "locus_tags": locus_tags,
        "organism_names": organism_names,
    }

    arm_blocks: list[str] = []

    if "metabolism" in arms:
        m_conditions, m_params = _metabolites_by_gene_metabolism_where(
            locus_tags=locus_tags,
            organism_names=organism_names,
            metabolite_elements=metabolite_elements,
            metabolite_ids=metabolite_ids,
            exclude_metabolite_ids=exclude_metabolite_ids,
            ec_numbers=ec_numbers,
            metabolite_pathway_ids=metabolite_pathway_ids,
            mass_balance=mass_balance,
            gene_categories=gene_categories,
        )
        params.update(m_params)
        m_where = "  WHERE " + " AND ".join(m_conditions) + "\n"
        arm_blocks.append(
            "  MATCH (g:Gene)-[:Gene_catalyzes_reaction]->"
            "(r:Reaction)-[:Reaction_has_metabolite]->(m:Metabolite)\n"
            f"{m_where}"
            "  RETURN g, r, null AS tf, m, 'metabolism' AS es,"
            " null AS troute, null AS go, null AS gdepth"
        )

    if "transport" in arms:
        t_conditions, t_params = _metabolites_by_gene_transport_where(
            locus_tags=locus_tags,
            organism_names=organism_names,
            metabolite_elements=metabolite_elements,
            metabolite_ids=metabolite_ids,
            exclude_metabolite_ids=exclude_metabolite_ids,
            metabolite_pathway_ids=metabolite_pathway_ids,
            gene_categories=gene_categories,
        )
        params.update(t_params)
        arm_blocks.append(_tcdb_direct_summary_block(t_conditions))
        if include_tcdb_family_substrates:
            w_conditions, _ = _metabolites_by_gene_shared_where(
                locus_tags=locus_tags,
                organism_names=organism_names,
                metabolite_elements=metabolite_elements,
                metabolite_ids=metabolite_ids,
                exclude_metabolite_ids=exclude_metabolite_ids,
                metabolite_pathway_ids=metabolite_pathway_ids,
                gene_categories=gene_categories,
            )
            arm_blocks.append(_tcdb_family_summary_block(
                w_conditions, anchor="gene"))

    if "go_transport" in arms:
        g_conditions, g_params = _metabolites_by_gene_go_transport_where(
            locus_tags=locus_tags,
            organism_names=organism_names,
            metabolite_ids=metabolite_ids,
            exclude_metabolite_ids=exclude_metabolite_ids,
            metabolite_elements=metabolite_elements,
            metabolite_pathway_ids=metabolite_pathway_ids,
            gene_categories=gene_categories,
            go_namespace=go_namespace,
            go_evidence=go_evidence,
        )
        params.update(g_params)
        arm_blocks.append(_go_transport_summary_block(
            g_conditions, include_ancestors=include_ancestors,
        ))

    union_body = "\n  UNION\n".join(arm_blocks)

    cypher = (
        "CALL {\n"
        f"{union_body}\n"
        "}\n"
        + _PAIR_GROUPING_PASS
        +         "WITH count(*) AS total_matching,\n"
        "     count(DISTINCT g) AS gene_count_total,\n"
        "     count(DISTINCT r) AS reaction_count_total,\n"
        "     count(DISTINCT tf) AS transporter_count_total,\n"
        "     count(DISTINCT m) AS metabolite_count_total,\n"
        "     collect(DISTINCT CASE WHEN EXISTS {"
        " (m)-[:Metabolite_is_stereo_form_of]-() } THEN m.id END)"
        " AS stereo_linked_metabolite_ids,\n"
        "     collect({\n"
        "       locus_tag: g.locus_tag,\n"
        "       gene_name: g.gene_name,\n"
        "       product: g.product,\n"
        "       gene_category: g.gene_category,\n"
        "       tcdb_assignment_count: coalesce(g.tcdb_assignment_count, 0),\n"
        "       reaction_id: r.id,\n"
        "       reaction_name: r.name,\n"
        "       reaction_ec_numbers: coalesce(r.ec_numbers, []),\n"
        "       tcdb_family_id: tf.id,\n"
        "       tcdb_family_name: coalesce(tf.display_name, tf.name),\n"
        "       tcdb_family_level_kind: tf.level_kind,\n"
        "       tcdb_family_direction: tf.direction,\n"
        "       metabolite_id: m.id,\n"
        "       metabolite_name: m.name,\n"
        "       metabolite_formula: m.formula,\n"
        "       metabolite_structure_kind: m.structure_kind,\n"
        "       metabolite_elements: coalesce(m.elements, []),\n"
        "       metabolite_pathway_ids: coalesce(m.pathway_ids, []),\n"
        "       es: es,\n"
        "       tcdb_route: troute,\n"
        "       go_term_depth: gdepth,\n"
        "       pair_sources: pair_sources\n"
        "     }) AS rows\n"
        "WITH total_matching, gene_count_total, reaction_count_total,\n"
        "     transporter_count_total, metabolite_count_total,"
        " stereo_linked_metabolite_ids, rows,\n"
        "     [es IN apoc.coll.toSet([row IN rows | row.es]) |\n"
        "        {evidence_source: es,\n"
        "         count: size([row IN rows WHERE row.es = es])}]"
        " AS rows_by_evidence_source,\n"
        "     [tr IN apoc.coll.toSet("
        "[row IN rows WHERE row.tcdb_route IS NOT NULL"
        " | row.tcdb_route]) |\n"
        "        {tcdb_route: tr,\n"
        "         count: size([row IN rows WHERE row.tcdb_route = tr])}]"
        " AS rows_by_tcdb_route\n"
        "// Per-input-gene rollup (the gene-anchored mirror of GBM by_metabolite)\n"
        "WITH total_matching, gene_count_total, reaction_count_total,\n"
        "     transporter_count_total, metabolite_count_total,"
        " stereo_linked_metabolite_ids, rows,\n"
        "     rows_by_evidence_source, rows_by_tcdb_route,\n"
        "     [lt IN apoc.coll.toSet([row IN rows | row.locus_tag]) |\n"
        "        {locus_tag: lt,\n"
        "         gene_name: head([row IN rows WHERE row.locus_tag = lt"
        " | row.gene_name]),\n"
        "         product: head([row IN rows WHERE row.locus_tag = lt"
        " | row.product]),\n"
        "         tcdb_assignment_count: head("
        "[row IN rows WHERE row.locus_tag = lt"
        " | row.tcdb_assignment_count]),\n"
        "         rows: size([row IN rows WHERE row.locus_tag = lt]),\n"
        "         metabolite_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.locus_tag = lt | row.metabolite_id])),\n"
        "         reaction_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.locus_tag = lt AND row.reaction_id"
        " IS NOT NULL | row.reaction_id])),\n"
        "         transporter_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.locus_tag = lt AND row.tcdb_family_id"
        " IS NOT NULL | row.tcdb_family_id])),\n"
        "         metabolism_rows: size("
        "[row IN rows WHERE row.locus_tag = lt"
        " AND row.es = 'metabolism']),\n"
        "         tcdb_direct_rows: size("
        "[row IN rows WHERE row.locus_tag = lt"
        " AND row.tcdb_route = 'direct']),\n"
        "         tcdb_family_rows: size("
        "[row IN rows WHERE row.locus_tag = lt"
        " AND row.tcdb_route = 'family']),\n"
        "         go_transport_rows: size("
        "[row IN rows WHERE row.locus_tag = lt"
        " AND row.es = 'go_transport']),\n"
        "         multi_source_metabolite_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.locus_tag = lt"
        " AND size(row.pair_sources) > 1 | row.metabolite_id]))}] AS by_gene\n"
        "// Top-N rollups: api/ layer trims to top 10 by gene_count\n"
        "WITH total_matching, gene_count_total, reaction_count_total,\n"
        "     transporter_count_total, metabolite_count_total,"
        " stereo_linked_metabolite_ids,\n"
        "     rows_by_evidence_source, rows_by_tcdb_route,\n"
        "     by_gene, rows,\n"
        "     [rid IN apoc.coll.toSet("
        "[row IN rows WHERE row.reaction_id IS NOT NULL | row.reaction_id]) |\n"
        "        {reaction_id: rid,\n"
        "         name: head("
        "[row IN rows WHERE row.reaction_id = rid | row.reaction_name]),\n"
        "         ec_numbers: head("
        "[row IN rows WHERE row.reaction_id = rid"
        " | row.reaction_ec_numbers]),\n"
        "         gene_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.reaction_id = rid | row.locus_tag])),\n"
        "         metabolite_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.reaction_id = rid"
        " | row.metabolite_id]))}] AS top_reactions,\n"
        "     [tfid IN apoc.coll.toSet("
        "[row IN rows WHERE row.tcdb_family_id IS NOT NULL"
        " | row.tcdb_family_id]) |\n"
        "        {tcdb_family_id: tfid,\n"
        "         tcdb_family_name: head("
        "[row IN rows WHERE row.tcdb_family_id = tfid"
        " | row.tcdb_family_name]),\n"
        "         level_kind: head("
        "[row IN rows WHERE row.tcdb_family_id = tfid"
        " | row.tcdb_family_level_kind]),\n"
        "         tcdb_route: head("
        "[row IN rows WHERE row.tcdb_family_id = tfid"
        " | row.tcdb_route]),\n"
        "         direction: head("
        "[row IN rows WHERE row.tcdb_family_id = tfid"
        " | row.tcdb_family_direction]),\n"
        "         gene_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.tcdb_family_id = tfid | row.locus_tag])),\n"
        "         metabolite_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.tcdb_family_id = tfid"
        " | row.metabolite_id]))}]"
        " AS top_tcdb_families,\n"
        "     [cat IN apoc.coll.toSet("
        "[row IN rows WHERE row.gene_category IS NOT NULL"
        " | row.gene_category]) |\n"
        "        {category: cat,\n"
        "         gene_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.gene_category = cat | row.locus_tag]))}]"
        " AS top_gene_categories,\n"
        "     [mid IN apoc.coll.toSet([row IN rows | row.metabolite_id]) |\n"
        "        {metabolite_id: mid,\n"
        "         name: head([row IN rows WHERE row.metabolite_id = mid"
        " | row.metabolite_name]),\n"
        "         formula: head([row IN rows WHERE row.metabolite_id = mid"
        " | row.metabolite_formula]),\n"
        "         gene_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.metabolite_id = mid | row.locus_tag])),\n"
        "         reaction_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.metabolite_id = mid AND row.reaction_id"
        " IS NOT NULL | row.reaction_id])),\n"
        "         transporter_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.metabolite_id = mid AND row.tcdb_family_id"
        " IS NOT NULL | row.tcdb_family_id])),\n"
        "         metabolism_rows: size("
        "[row IN rows WHERE row.metabolite_id = mid"
        " AND row.es = 'metabolism']),\n"
        "         tcdb_direct_rows: size("
        "[row IN rows WHERE row.metabolite_id = mid"
        " AND row.tcdb_route = 'direct']),\n"
        "         tcdb_family_rows: size("
        "[row IN rows WHERE row.metabolite_id = mid"
        " AND row.tcdb_route = 'family']),\n"
        "         go_transport_rows: size("
        "[row IN rows WHERE row.metabolite_id = mid"
        " AND row.es = 'go_transport']),\n"
        "         multi_source_gene_count: size(apoc.coll.toSet("
        "[row IN rows WHERE row.metabolite_id = mid"
        " AND size(row.pair_sources) > 1 | row.locus_tag]))}]"
        " AS top_metabolites\n"
        "// by_element rollup: distinct metabolites that carry each element.\n"
        "// Uses m.elements (KG-A3 Hill-parsed presence list); empty\n"
        "// formulas (~31 metabolites) gracefully drop out.\n"
        "WITH total_matching, gene_count_total, reaction_count_total,\n"
        "     transporter_count_total, metabolite_count_total,"
        " stereo_linked_metabolite_ids,\n"
        "     rows_by_evidence_source, rows_by_tcdb_route,\n"
        "     by_gene, top_reactions, top_tcdb_families,\n"
        "     top_gene_categories, top_metabolites, rows,\n"
        "     apoc.coll.toSet([row IN rows | row.metabolite_id])"
        " AS distinct_mids,\n"
        "     [elem IN apoc.coll.toSet("
        "apoc.coll.flatten("
        "[row IN rows | row.metabolite_elements])) |\n"
        "        {element: elem,\n"
        "         metabolite_count: size(apoc.coll.toSet("
        "[row IN rows WHERE elem IN row.metabolite_elements"
        " | row.metabolite_id]))}] AS by_element\n"
        "// top_metabolite_pathways rollup: metabolite-side KEGG pathways\n"
        "// the gene set reaches, filtered to chemistry pathways\n"
        "// (p.reaction_count >= 3) to drop signaling/disease pathways with\n"
        "// no chemistry breadth. Pathway IDs sourced from m.pathway_ids\n"
        "// (KG-A5 denorm, transport-extended), so coverage is uniform\n"
        "// across both arms.\n"
        "WITH total_matching, gene_count_total, reaction_count_total,\n"
        "     transporter_count_total, metabolite_count_total,"
        " stereo_linked_metabolite_ids,\n"
        "     rows_by_evidence_source, rows_by_tcdb_route,\n"
        "     by_gene, top_reactions, top_tcdb_families,\n"
        "     top_gene_categories, top_metabolites, by_element, rows,\n"
        "     apoc.coll.toSet("
        "apoc.coll.flatten("
        "[row IN rows | row.metabolite_pathway_ids])) AS distinct_pids\n"
        "CALL {\n"
        "  WITH rows, distinct_pids\n"
        "  UNWIND distinct_pids AS pid\n"
        "  MATCH (p:KeggTerm {id: pid})\n"
        "  WHERE p.reaction_count >= 3\n"
        "  RETURN collect({\n"
        "    metabolite_pathway_id: p.id,\n"
        "    metabolite_pathway_name: p.name,\n"
        "    gene_count: size(apoc.coll.toSet("
        "[row IN rows WHERE p.id IN row.metabolite_pathway_ids"
        " | row.locus_tag])),\n"
        "    pathway_reaction_count: p.reaction_count,\n"
        "    pathway_metabolite_count: p.metabolite_count\n"
        "  }) AS top_metabolite_pathways\n"
        "}\n"
        "RETURN total_matching, gene_count_total, reaction_count_total,\n"
        "       transporter_count_total, metabolite_count_total,\n"
        "       rows_by_evidence_source, rows_by_tcdb_route,\n"
        "       by_gene, top_reactions, top_tcdb_families,\n"
        "       top_gene_categories, top_metabolites, by_element,\n"
        "       top_metabolite_pathways, stereo_linked_metabolite_ids,\n"
        "       [d IN apoc.coll.toSet([row IN rows WHERE row.es = 'go_transport' | row.go_term_depth]) |\n"
        "          {go_term_depth: d, count: size([row IN rows WHERE row.es = 'go_transport' AND row.go_term_depth = d])}]"
        " AS rows_by_go_term_depth,\n"
        "       " + _BY_EVIDENCE_SOURCE_COMBINATION
    )
    return cypher, params


_EMPTY_METABOLITE_ELEMENTS_CONDITION = "size(coalesce(m.elements, [])) = 0"


def build_metabolites_by_gene_no_formula_count(
    *,
    locus_tags: list[str],
    organism_names: list[str],
    metabolite_elements: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    ec_numbers: list[str] | None = None,
    metabolite_pathway_ids: list[str] | None = None,
    mass_balance: str | None = None,
    gene_categories: list[str] | None = None,
    arms: tuple[str, ...] = ("metabolism", "transport"),
    include_ancestors: bool = False,
    go_namespace: list[str] | None = None,
    go_evidence: list[str] | None = None,
    include_tcdb_family_substrates: bool = False,
) -> tuple[str, dict]:
    """Count rows / metabolites the `metabolite_elements` filter drops
    because the metabolite has no formula (empty `m.elements`).

    Same signature and per-arm filter scoping as
    `build_metabolites_by_gene_summary` (`ec_numbers` / `mass_balance`
    metabolism-only; transport arm on `tcdb_gate = 'direct'` edges, plus
    the family-walk arm when `include_tcdb_family_substrates`).
    `metabolite_elements` is accepted for signature
    parity but ignored: the element condition is swapped for
    `size(coalesce(m.elements, [])) = 0` in every emitted arm.

    RETURN keys: rows (count(*) over the UNION — same row identity as the
    summary's total_matching), metabolites (count DISTINCT m). Always one
    row.
    """
    del metabolite_elements  # swapped for the empty-elements condition
    params: dict = {
        "locus_tags": locus_tags,
        "organism_names": organism_names,
    }

    arm_blocks: list[str] = []

    if "metabolism" in arms:
        m_conditions, m_params = _metabolites_by_gene_metabolism_where(
            locus_tags=locus_tags,
            organism_names=organism_names,
            metabolite_ids=metabolite_ids,
            exclude_metabolite_ids=exclude_metabolite_ids,
            ec_numbers=ec_numbers,
            metabolite_pathway_ids=metabolite_pathway_ids,
            mass_balance=mass_balance,
            gene_categories=gene_categories,
        )
        m_conditions.append(_EMPTY_METABOLITE_ELEMENTS_CONDITION)
        params.update(m_params)
        arm_blocks.append(
            "  MATCH (g:Gene)-[:Gene_catalyzes_reaction]->"
            "(r:Reaction)-[:Reaction_has_metabolite]->(m:Metabolite)\n"
            "  WHERE " + " AND ".join(m_conditions) + "\n"
            "  RETURN g, r, null AS tf, m, 'metabolism' AS es,"
            " null AS troute, null AS go, null AS gdepth"
        )

    if "transport" in arms:
        t_conditions, t_params = _metabolites_by_gene_transport_where(
            locus_tags=locus_tags,
            organism_names=organism_names,
            metabolite_ids=metabolite_ids,
            exclude_metabolite_ids=exclude_metabolite_ids,
            metabolite_pathway_ids=metabolite_pathway_ids,
            gene_categories=gene_categories,
        )
        t_conditions.append(_EMPTY_METABOLITE_ELEMENTS_CONDITION)
        params.update(t_params)
        arm_blocks.append(_tcdb_direct_summary_block(t_conditions))
        if include_tcdb_family_substrates:
            w_conditions, _ = _metabolites_by_gene_shared_where(
                locus_tags=locus_tags,
                organism_names=organism_names,
                metabolite_ids=metabolite_ids,
                exclude_metabolite_ids=exclude_metabolite_ids,
                metabolite_pathway_ids=metabolite_pathway_ids,
                gene_categories=gene_categories,
            )
            w_conditions.append(_EMPTY_METABOLITE_ELEMENTS_CONDITION)
            arm_blocks.append(_tcdb_family_summary_block(
                w_conditions, anchor="gene"))

    if "go_transport" in arms:
        g_conditions, g_params = _metabolites_by_gene_go_transport_where(
            locus_tags=locus_tags,
            organism_names=organism_names,
            metabolite_ids=metabolite_ids,
            exclude_metabolite_ids=exclude_metabolite_ids,
            metabolite_pathway_ids=metabolite_pathway_ids,
            gene_categories=gene_categories,
            go_namespace=go_namespace,
            go_evidence=go_evidence,
        )
        g_conditions.append(_EMPTY_METABOLITE_ELEMENTS_CONDITION)
        params.update(g_params)
        arm_blocks.append(_go_transport_summary_block(
            g_conditions, include_ancestors=include_ancestors,
        ))

    union_body = "\n  UNION\n".join(arm_blocks)

    cypher = (
        "CALL {\n"
        f"{union_body}\n"
        "}\n"
        "RETURN count(*) AS rows, count(DISTINCT m) AS metabolites"
    )
    return cypher, params


# ---------------------------------------------------------------------------
# list_metabolite_assays — Phase 5 greenfield assay-discovery surface
# ---------------------------------------------------------------------------

def _list_metabolite_assays_where(
    *,
    organism_names: list[str] | None = None,
    metric_types: list[str] | None = None,
    value_kind: str | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    publication_doi: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    assay_ids: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    rankable: bool | None = None,
) -> tuple[list[str], dict]:
    """Shared WHERE-clause builder for build_list_metabolite_assays{,_summary}.

    Mirrors `_list_derived_metrics_where` but on `a:MetaboliteAssay` instead of
    `dm:DerivedMetric`. Adds two Phase-5-specific filters that DM lacks:
    - `metabolite_ids` / `exclude_metabolite_ids` — EXISTS / NOT EXISTS clauses
      traversing `Assay_quantifies_metabolite | Assay_flags_metabolite` to find
      assays that measure (or skip) specific compounds.

    Returns:
        (conditions, params): list of WHERE-clause snippets joined by AND in
        the caller, plus the parameters dict.
    """
    conditions: list[str] = []
    params: dict = {}

    if organism_names is not None:
        # Exact canonical names, pre-resolved by the api layer ([] → 0 rows).
        conditions.append("a.organism_name IN $organism_names")
        params["organism_names"] = organism_names
    if metric_types:
        conditions.append("a.metric_type IN $metric_types")
        params["metric_types"] = metric_types
    if value_kind is not None:
        conditions.append("a.value_kind = $value_kind")
        params["value_kind"] = value_kind
    if compartment is not None:
        conditions.append("a.compartment = $compartment")
        params["compartment"] = compartment
    if treatment_type:
        conditions.append(
            "ANY(t IN coalesce(a.treatment_type, []) "
            "WHERE toLower(t) IN $treatment_types_lower)"
        )
        params["treatment_types_lower"] = [t.lower() for t in treatment_type]
    if background_factors:
        conditions.append(
            "ANY(bf IN coalesce(a.background_factors, []) "
            "WHERE toLower(bf) IN $background_factors_lower)"
        )
        params["background_factors_lower"] = [bf.lower() for bf in background_factors]
    if growth_phases:
        conditions.append(
            "ANY(gp IN coalesce(a.growth_phases, []) "
            "WHERE toLower(gp) IN $growth_phases_lower)"
        )
        params["growth_phases_lower"] = [gp.lower() for gp in growth_phases]
    if publication_doi:
        conditions.append("a.publication_doi IN $publication_doi")
        params["publication_doi"] = publication_doi
    if experiment_ids:
        conditions.append("a.experiment_id IN $experiment_ids")
        params["experiment_ids"] = experiment_ids
    if assay_ids:
        conditions.append("a.id IN $assay_ids")
        params["assay_ids"] = assay_ids
    if metabolite_ids:
        conditions.append(
            "EXISTS { MATCH (a)-[:Assay_quantifies_metabolite|Assay_flags_metabolite]"
            "->(m:Metabolite) WHERE m.id IN $metabolite_ids }"
        )
        params["metabolite_ids"] = metabolite_ids
    if exclude_metabolite_ids:
        conditions.append(
            "NOT EXISTS { MATCH (a)-[:Assay_quantifies_metabolite|Assay_flags_metabolite]"
            "->(m:Metabolite) WHERE m.id IN $exclude_metabolite_ids }"
        )
        params["exclude_metabolite_ids"] = exclude_metabolite_ids
    if rankable is not None:
        conditions.append("a.rankable = $rankable_str")
        params["rankable_str"] = two_state("rankable", rankable)

    return conditions, params


def build_list_metabolite_assays_summary(
    *,
    search_text: str | None = None,
    organism_names: list[str] | None = None,
    metric_types: list[str] | None = None,
    value_kind: str | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    publication_doi: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    assay_ids: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    rankable: bool | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for list_metabolite_assays.

    RETURN keys:
      total_entries, total_matching, metabolite_count_total,
      by_organism, by_value_kind, by_compartment, top_metric_types,
      by_treatment_type, by_background_factors, by_growth_phase,
      by_detection_status.
    When `search_text` is set, also returns: score_max, score_median.
    """
    conditions, params = _list_metabolite_assays_where(
        organism_names=organism_names, metric_types=metric_types, value_kind=value_kind,
        compartment=compartment, treatment_type=treatment_type,
        background_factors=background_factors, growth_phases=growth_phases,
        publication_doi=publication_doi, experiment_ids=experiment_ids,
        assay_ids=assay_ids, metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids, rankable=rankable,
    )

    if search_text is not None:
        match_block = (
            "CALL db.index.fulltext.queryNodes('metaboliteAssayFullText', $search_text) "
            "YIELD node AS a, score\n"
        )
        params["search_text"] = search_text
        score_carry = ", score"
        score_extras = (
            ",\n     max(score) AS score_max,\n"
            "     percentileDisc(score, 0.5) AS score_median"
        )
        score_return = ",\n       score_max,\n       score_median"
    else:
        match_block = "MATCH (a:MetaboliteAssay)\n"
        score_carry = ""
        score_extras = ""
        score_return = ""

    where_block = (
        "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""
    )

    cypher = (
        "CALL { MATCH (all_a:MetaboliteAssay) RETURN count(all_a) AS total_entries }\n"
        f"{match_block}"
        f"{where_block}"
        "OPTIONAL MATCH (a)-[r:Assay_quantifies_metabolite]->(:Metabolite)\n"
        "WITH total_entries, a, [s IN collect(r.detection_status) WHERE s IS NOT NULL] AS det"
        f"{score_carry}\n"
        "WITH total_entries,\n"
        "     collect(a.organism_name) AS orgs,\n"
        "     collect(a.value_kind) AS vks,\n"
        "     collect(a.compartment) AS comps,\n"
        "     collect(a.metric_type) AS mts,\n"
        "     apoc.coll.flatten(collect(coalesce(a.treatment_type, []))) AS tts,\n"
        "     apoc.coll.flatten(collect(coalesce(a.background_factors, []))) AS bfs,\n"
        "     apoc.coll.flatten(collect(coalesce(a.growth_phases, []))) AS gps,\n"
        "     apoc.coll.flatten(collect(det)) AS all_det,\n"
        "     count(a) AS total_matching,\n"
        "     sum(a.total_metabolite_count) AS metabolite_count_total"
        f"{score_extras}\n"
        "RETURN total_entries, total_matching, metabolite_count_total,\n"
        "       apoc.coll.frequencies(orgs) AS by_organism,\n"
        "       apoc.coll.frequencies(vks) AS by_value_kind,\n"
        "       apoc.coll.frequencies(comps) AS by_compartment,\n"
        "       apoc.coll.frequencies(mts) AS top_metric_types,\n"
        "       apoc.coll.frequencies(tts) AS by_treatment_type,\n"
        "       apoc.coll.frequencies(bfs) AS by_background_factors,\n"
        "       apoc.coll.frequencies(gps) AS by_growth_phase,\n"
        "       apoc.coll.frequencies(all_det) AS by_detection_status"
        f"{score_return}"
    )
    return cypher, params


def build_list_metabolite_assays(
    *,
    search_text: str | None = None,
    organism_names: list[str] | None = None,
    metric_types: list[str] | None = None,
    value_kind: str | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    publication_doi: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    assay_ids: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    rankable: bool | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for list_metabolite_assays.

    RETURN keys (compact):
      assay_id, name, metric_type, value_kind, rankable, unit,
      field_description, organism_name, experiment_id, publication_doi,
      compartment, omics_type, treatment_type, background_factors,
      growth_phases, total_metabolite_count, aggregation_method,
      preferred_id, value_min, value_q1, value_median, value_q3, value_max,
      timepoints, detection_status_counts.
    When `search_text` set: + `score`.
    Verbose adds: treatment, light_condition, experimental_context.
    """
    conditions, params = _list_metabolite_assays_where(
        organism_names=organism_names, metric_types=metric_types, value_kind=value_kind,
        compartment=compartment, treatment_type=treatment_type,
        background_factors=background_factors, growth_phases=growth_phases,
        publication_doi=publication_doi, experiment_ids=experiment_ids,
        assay_ids=assay_ids, metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids, rankable=rankable,
    )

    if search_text is not None:
        match_block = (
            "CALL db.index.fulltext.queryNodes('metaboliteAssayFullText', $search_text) "
            "YIELD node AS a, score\n"
        )
        params["search_text"] = search_text
        score_col = ",\n       score AS score"
        order_by = (
            "ORDER BY score DESC, a.organism_name ASC, a.value_kind ASC, a.id ASC"
        )
    else:
        match_block = "MATCH (a:MetaboliteAssay)\n"
        score_col = ""
        order_by = "ORDER BY a.organism_name ASC, a.value_kind ASC, a.id ASC"

    where_block = (
        "WHERE " + " AND ".join(conditions) + "\n" if conditions else ""
    )

    if verbose:
        verbose_cols = (
            ",\n       a.treatment AS treatment,\n"
            "       a.light_condition AS light_condition,\n"
            "       a.experimental_context AS experimental_context"
        )
    else:
        verbose_cols = ""

    pagination = ""
    if limit is not None:
        params["limit"] = limit
        params["offset"] = offset
        pagination = "\nSKIP $offset\nLIMIT $limit"

    cypher = (
        f"{match_block}"
        f"{where_block}"
        "OPTIONAL MATCH (a)-[r:Assay_quantifies_metabolite]->(:Metabolite)\n"
        "WITH a, "
        "[label IN collect(DISTINCT r.time_point) "
        "WHERE label IS NOT NULL AND label <> \"\" | label] AS timepoints,\n"
        "     [s IN collect(r.detection_status) WHERE s IS NOT NULL] AS detection_statuses"
        + (",\n     score" if search_text is not None else "")
        + "\n"
        "WITH a, timepoints,\n"
        "     CASE WHEN size(detection_statuses) = 0 THEN [] "
        "ELSE [x IN apoc.coll.frequencies(detection_statuses) "
        "| {detection_status: x.item, count: x.count}] END AS detection_status_counts"
        + (",\n     score" if search_text is not None else "")
        + "\n"
        "RETURN\n"
        "       a.id AS assay_id,\n"
        "       a.name AS name,\n"
        "       a.metric_type AS metric_type,\n"
        "       a.value_kind AS value_kind,\n"
        "       (a.rankable = \"rankable\") AS rankable,\n"
        "       a.unit AS unit,\n"
        "       a.field_description AS field_description,\n"
        "       a.organism_name AS organism_name,\n"
        "       a.experiment_id AS experiment_id,\n"
        "       a.publication_doi AS publication_doi,\n"
        "       a.compartment AS compartment,\n"
        "       a.omics_type AS omics_type,\n"
        "       coalesce(a.treatment_type, []) AS treatment_type,\n"
        "       coalesce(a.background_factors, []) AS background_factors,\n"
        "       coalesce(a.growth_phases, []) AS growth_phases,\n"
        "       a.total_metabolite_count AS total_metabolite_count,\n"
        "       a.aggregation_method AS aggregation_method,\n"
        "       a.preferred_id AS preferred_id,\n"
        "       a.value_min AS value_min,\n"
        "       a.value_q1 AS value_q1,\n"
        "       a.value_median AS value_median,\n"
        "       a.value_q3 AS value_q3,\n"
        "       a.value_max AS value_max,\n"
        "       timepoints,\n"
        "       detection_status_counts"
        f"{score_col}{verbose_cols}\n"
        f"{order_by}"
        f"{pagination}"
    )
    return cypher, params


# ---------------------------------------------------------------------------
# Phase 5 metabolites-by-assay slice — 3 tools
# Tool 1: metabolites_by_quantifies_assay (numeric drill-down)
# Tool 2: metabolites_by_flags_assay (boolean drill-down)
# Tool 3: assays_by_metabolite (polymorphic reverse-lookup, UNION ALL)
# Source: parent §12.2 / §12.3 / §12.4 verbatim Cypher (verified live 2026-05-06).
# ---------------------------------------------------------------------------

def _metabolites_by_quantifies_assay_where(
    *,
    organism_names: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    publication_doi: list[str] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    value_min: float | None = None,
    value_max: float | None = None,
    detection_status: list[str] | None = None,
    timepoint: list[str] | None = None,
    metric_bucket: list[str] | None = None,
    metric_percentile_min: float | None = None,
    metric_percentile_max: float | None = None,
    rank_by_metric_max: int | None = None,
    stereo_assignment: list[str] | None = None,
) -> tuple[list[str], dict]:
    """Shared WHERE-conditions builder for metabolites_by_quantifies_assay.

    Mirrors `_list_derived_metrics_where` / `_list_metabolite_assays_where`
    style. Scoping params target `a:MetaboliteAssay` and `m:Metabolite`;
    edge filters target `r:Assay_quantifies_metabolite`.

    Per parent §11 Conv A, `exclude_metabolite_ids` uses set-difference
    semantics — exclude wins on overlap with `metabolite_ids`.

    Returns:
        (conditions, params): list of WHERE-clause snippets joined by AND in
        the caller, plus the parameters dict.
    """
    conditions: list[str] = []
    params: dict = {}

    if organism_names is not None:
        # Exact canonical names, pre-resolved by the api layer ([] → 0 rows).
        conditions.append("a.organism_name IN $organism_names")
        params["organism_names"] = organism_names
    if metabolite_ids is not None:
        conditions.append("m.id IN $metabolite_ids")
        params["metabolite_ids"] = metabolite_ids
    if exclude_metabolite_ids is not None:
        conditions.append("NOT m.id IN $exclude_metabolite_ids")
        params["exclude_metabolite_ids"] = exclude_metabolite_ids
    if experiment_ids:
        conditions.append("a.experiment_id IN $experiment_ids")
        params["experiment_ids"] = experiment_ids
    if publication_doi:
        conditions.append("a.publication_doi IN $publication_doi")
        params["publication_doi"] = publication_doi
    if compartment is not None:
        conditions.append("a.compartment = $compartment")
        params["compartment"] = compartment
    if treatment_type:
        conditions.append(
            "ANY(t IN coalesce(a.treatment_type, []) "
            "WHERE toLower(t) IN $treatment_types_lower)"
        )
        params["treatment_types_lower"] = [t.lower() for t in treatment_type]
    if background_factors:
        conditions.append(
            "ANY(bf IN coalesce(a.background_factors, []) "
            "WHERE toLower(bf) IN $background_factors_lower)"
        )
        params["background_factors_lower"] = [bf.lower() for bf in background_factors]
    if growth_phases:
        conditions.append(
            "ANY(gp IN coalesce(a.growth_phases, []) "
            "WHERE toLower(gp) IN $growth_phases_lower)"
        )
        params["growth_phases_lower"] = [gp.lower() for gp in growth_phases]
    if value_min is not None:
        conditions.append("r.value >= $value_min")
        params["value_min"] = value_min
    if value_max is not None:
        conditions.append("r.value <= $value_max")
        params["value_max"] = value_max
    if detection_status:
        conditions.append("r.detection_status IN $detection_status")
        params["detection_status"] = detection_status
    if timepoint:
        conditions.append("r.time_point IN $timepoint")
        params["timepoint"] = timepoint
    if metric_bucket:
        conditions.append("r.metric_bucket IN $metric_bucket")
        params["metric_bucket"] = metric_bucket
    if metric_percentile_min is not None:
        conditions.append("r.metric_percentile >= $metric_percentile_min")
        params["metric_percentile_min"] = metric_percentile_min
    if metric_percentile_max is not None:
        conditions.append("r.metric_percentile <= $metric_percentile_max")
        params["metric_percentile_max"] = metric_percentile_max
    if rank_by_metric_max is not None:
        conditions.append("r.rank_by_metric <= $rank_by_metric_max")
        params["rank_by_metric_max"] = rank_by_metric_max
    if stereo_assignment:
        conditions.append("r.stereo_assignment IN $stereo_assignment")
        params["stereo_assignment"] = stereo_assignment
    # Rank filters and display agree: a tested-absent row's rank fields are
    # nulled at the api layer regardless of what the KG stored (many raw
    # zeros tie into a high percentile/bucket), so a rank-gated filter must
    # never select a not_detected row in the first place.
    if any([
        metric_bucket,
        metric_percentile_min is not None,
        metric_percentile_max is not None,
        rank_by_metric_max is not None,
    ]):
        conditions.append("r.detection_status <> 'not_detected'")

    return conditions, params


def build_metabolites_by_quantifies_assay_diagnostics(
    *,
    assay_ids: list[str],
    organism_names: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    publication_doi: list[str] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
) -> tuple[str, dict]:
    """Pre-flight rankable-gating probe for metabolites_by_quantifies_assay.

    Mirrors `build_genes_by_numeric_metric_diagnostics` (parent §13.1).
    api/ runs this BEFORE summary/detail to:
      1. Classify every selected assay_id by `value_kind` in Python — a
         wrong-kind (boolean) assay_id is genuinely found (excluded from
         `not_found_assay_ids`) but reported via a sibling-tool warning
         naming `metabolites_by_flags_assay`, instead of being hardcoded
         out of this query and silently landing in `not_found`
         (llm-review 2b.3 Task 5, mirrors the DM diagnostics builders'
         Task 3 fix — no `value_kind` predicate at the query level).
      2. Compute `excluded_assays` for rankable-gated filters that don't
         apply to some/all selected assays (numeric-kind rows only).
      3. Echo full-assay value range into envelope `by_metric`.

    RETURN keys (one row per assay, ANY value_kind — api/ filters to
    'numeric' before using this for rankable-gating / by_metric):
    assay_id, name, value_kind, rankable (bool, D4-coerced), organism_name,
    compartment, value_min, value_q1, value_median, value_q3, value_max.
    """
    # Reuse WHERE-helper for organism/metabolite/scoping conditions
    # (no edge filters — diagnostics is node-level only).
    conditions, params = _metabolites_by_quantifies_assay_where(
        organism_names=organism_names,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        experiment_ids=experiment_ids,
        publication_doi=publication_doi,
        compartment=compartment,
        treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases,
    )
    params["assay_ids"] = assay_ids

    # No value_kind predicate here (llm-review 2b.3 Task 5) — api/
    # classifies numeric vs wrong-kind in Python so a boolean assay_id
    # can be reported as not_matched (via warning) instead of not_found.
    extra = ["a.id IN $assay_ids"]
    all_conditions = extra + conditions

    # If metabolite_ids / exclude_metabolite_ids in scope, we need an EXISTS
    # traversal on the quantifies relationship. Otherwise the assay-only
    # MATCH suffices.
    if metabolite_ids is not None or exclude_metabolite_ids is not None:
        # Replace m.id-based conditions with EXISTS-style traversals.
        # Easier: re-derive node-only conditions, then add EXISTS for metabolite scope.
        node_conditions = [c for c in all_conditions if "m.id" not in c]
        if metabolite_ids is not None:
            node_conditions.append(
                "EXISTS { MATCH (a)-[:Assay_quantifies_metabolite]->"
                "(m:Metabolite) WHERE m.id IN $metabolite_ids }"
            )
        if exclude_metabolite_ids is not None:
            node_conditions.append(
                "NOT EXISTS { MATCH (a)-[:Assay_quantifies_metabolite]->"
                "(m:Metabolite) WHERE m.id IN $exclude_metabolite_ids }"
            )
        all_conditions = node_conditions

    where_block = "WHERE " + " AND ".join(all_conditions) + "\n"

    cypher = (
        "MATCH (a:MetaboliteAssay)\n"
        f"{where_block}"
        "RETURN a.id AS assay_id,\n"
        "       a.name AS name,\n"
        "       a.value_kind AS value_kind,\n"
        "       (a.rankable = 'rankable') AS rankable,\n"
        "       a.organism_name AS organism_name,\n"
        "       a.compartment AS compartment,\n"
        "       a.value_min AS value_min,\n"
        "       a.value_q1 AS value_q1,\n"
        "       a.value_median AS value_median,\n"
        "       a.value_q3 AS value_q3,\n"
        "       a.value_max AS value_max\n"
        "ORDER BY a.id ASC"
    )
    return cypher, params


def build_metabolites_by_quantifies_assay_summary(
    *,
    assay_ids: list[str],
    organism_names: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    publication_doi: list[str] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    value_min: float | None = None,
    value_max: float | None = None,
    detection_status: list[str] | None = None,
    timepoint: list[str] | None = None,
    metric_bucket: list[str] | None = None,
    metric_percentile_min: float | None = None,
    metric_percentile_max: float | None = None,
    rank_by_metric_max: int | None = None,
    stereo_assignment: list[str] | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for metabolites_by_quantifies_assay (parent §12.2).

    RETURN keys: total_matching, by_detection_status (audit §4.3.3 primary
    headline), by_metric_bucket, by_assay, by_compartment, by_organism,
    filtered_value_min, filtered_value_max, by_stereo_assignment
    ([{item, count}] over `r.stereo_assignment`).

    `by_metric` envelope (per-assay precomputed-vs-filtered) is computed in
    api/ layer by enriching with diagnostics result.
    """
    conditions, params = _metabolites_by_quantifies_assay_where(
        organism_names=organism_names,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        experiment_ids=experiment_ids,
        publication_doi=publication_doi,
        compartment=compartment,
        treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases,
        value_min=value_min,
        value_max=value_max,
        detection_status=detection_status,
        timepoint=timepoint,
        metric_bucket=metric_bucket,
        metric_percentile_min=metric_percentile_min,
        metric_percentile_max=metric_percentile_max,
        rank_by_metric_max=rank_by_metric_max,
        stereo_assignment=stereo_assignment,
    )
    params["assay_ids"] = assay_ids
    all_conditions = ["a.id IN $assay_ids"] + conditions
    where_block = "WHERE " + " AND ".join(all_conditions) + "\n"

    cypher = (
        "MATCH (a:MetaboliteAssay)-[r:Assay_quantifies_metabolite]->(m:Metabolite)\n"
        f"{where_block}"
        "WITH [s IN collect(r.detection_status) WHERE s IS NOT NULL] AS dets,\n"
        "     [b IN collect(r.metric_bucket) WHERE b IS NOT NULL] AS buckets,\n"
        "     collect(a.id) AS assay_ids_collected,\n"
        "     collect(a.compartment) AS comps,\n"
        "     collect(a.organism_name) AS orgs,\n"
        "     [v IN collect(r.value) WHERE v IS NOT NULL] AS vals,\n"
        "     [x IN collect(r.stereo_assignment) WHERE x IS NOT NULL] AS stereos,\n"
        "     count(*) AS total_matching\n"
        "RETURN total_matching,\n"
        "       apoc.coll.frequencies(dets) AS by_detection_status,\n"
        "       apoc.coll.frequencies(buckets) AS by_metric_bucket,\n"
        "       apoc.coll.frequencies(assay_ids_collected) AS by_assay,\n"
        "       apoc.coll.frequencies(comps) AS by_compartment,\n"
        "       apoc.coll.frequencies(orgs) AS by_organism,\n"
        "       apoc.coll.min(vals) AS filtered_value_min,\n"
        "       apoc.coll.max(vals) AS filtered_value_max,\n"
        "       apoc.coll.frequencies(stereos) AS by_stereo_assignment"
    )
    return cypher, params


def build_metabolites_by_quantifies_assay(
    *,
    assay_ids: list[str],
    organism_names: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    publication_doi: list[str] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    value_min: float | None = None,
    value_max: float | None = None,
    detection_status: list[str] | None = None,
    timepoint: list[str] | None = None,
    metric_bucket: list[str] | None = None,
    metric_percentile_min: float | None = None,
    metric_percentile_max: float | None = None,
    rank_by_metric_max: int | None = None,
    stereo_assignment: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for metabolites_by_quantifies_assay (parent §12.2).

    Per-row schema (compact):
      metabolite_id, name, kegg_compound_id, value, value_sd, n_replicates,
      n_non_zero, metric_type, metric_bucket, metric_percentile,
      rank_by_metric, detection_status, timepoint, timepoint_hours,
      timepoint_order, growth_phase (KG-MET-017 null today), condition_label,
      stereo_assignment, assay_id, organism_name, compartment.

    Verbose adds: assay_name, field_description, experimental_context,
    light_condition, replicate_values.

    D3 sentinel coercion: `time_point=''` / `time_point_hours=-1.0` /
    `time_point_order=0` → null. KG-MET-017: growth_phase via
    e.time_point_growth_phases[time_point_order - 1] is null today
    (size-guarded, so it's safe).

    Sort key (slice spec §4.4): r.rank_by_metric ASC, m.id ASC, a.id ASC,
    r.time_point_order ASC.
    """
    conditions, params = _metabolites_by_quantifies_assay_where(
        organism_names=organism_names,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        experiment_ids=experiment_ids,
        publication_doi=publication_doi,
        compartment=compartment,
        treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases,
        value_min=value_min,
        value_max=value_max,
        detection_status=detection_status,
        timepoint=timepoint,
        metric_bucket=metric_bucket,
        metric_percentile_min=metric_percentile_min,
        metric_percentile_max=metric_percentile_max,
        rank_by_metric_max=rank_by_metric_max,
        stereo_assignment=stereo_assignment,
    )
    params["assay_ids"] = assay_ids
    all_conditions = ["a.id IN $assay_ids"] + conditions
    where_block = "WHERE " + " AND ".join(all_conditions) + "\n"

    verbose_cols = ""
    if verbose:
        verbose_cols = (
            ",\n       a.name AS assay_name"
            ",\n       a.field_description AS field_description"
            ",\n       a.experimental_context AS experimental_context"
            ",\n       a.light_condition AS light_condition"
            ",\n       r.replicate_values AS replicate_values"
        )

    pagination = ""
    if limit is not None:
        params["limit"] = limit
        params["offset"] = offset
        pagination = "\nSKIP $offset LIMIT $limit"

    cypher = (
        "MATCH (a:MetaboliteAssay)-[r:Assay_quantifies_metabolite]->(m:Metabolite)\n"
        f"{where_block}"
        "OPTIONAL MATCH (a)<-[:ExperimentHasMetaboliteAssay]-(e:Experiment)\n"
        "RETURN m.id AS metabolite_id,\n"
        "       m.name AS name,\n"
        "       m.kegg_compound_id AS kegg_compound_id,\n"
        "       r.value AS value,\n"
        "       r.value_sd AS value_sd,\n"
        "       r.n_replicates AS n_replicates,\n"
        "       r.n_non_zero AS n_non_zero,\n"
        "       r.metric_type AS metric_type,\n"
        "       r.metric_bucket AS metric_bucket,\n"
        "       r.metric_percentile AS metric_percentile,\n"
        "       r.rank_by_metric AS rank_by_metric,\n"
        "       r.detection_status AS detection_status,\n"
        "       CASE WHEN r.time_point = '' THEN null ELSE r.time_point END AS timepoint,\n"
        "       CASE WHEN r.time_point_hours = -1.0 THEN null ELSE r.time_point_hours END AS timepoint_hours,\n"
        "       CASE WHEN r.time_point_order = 0 THEN null ELSE r.time_point_order END AS timepoint_order,\n"
        "       CASE WHEN r.time_point_order > 0\n"
        "                 AND size(coalesce(e.time_point_growth_phases, [])) >= r.time_point_order\n"
        "            THEN e.time_point_growth_phases[r.time_point_order - 1]\n"
        "            ELSE null END AS growth_phase,\n"
        "       r.condition_label AS condition_label,\n"
        "       r.stereo_assignment AS stereo_assignment,\n"
        "       a.id AS assay_id,\n"
        "       a.organism_name AS organism_name,\n"
        "       a.compartment AS compartment"
        f"{verbose_cols}\n"
        "ORDER BY r.rank_by_metric ASC, m.id ASC, a.id ASC, r.time_point_order ASC, r.id ASC"
        f"{pagination}"
    )
    return cypher, params


# ---------------------------------------------------------------------------
# Tool 2: metabolites_by_flags_assay (boolean drill-down, parent §12.3)
# ---------------------------------------------------------------------------

def _metabolites_by_flags_assay_where(
    *,
    organism_names: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    publication_doi: list[str] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    flag_value: str | None = None,
    stereo_assignment: list[str] | None = None,
) -> tuple[list[str], dict]:
    """WHERE-conditions builder for metabolites_by_flags_assay.

    Same scoping params as the quantifies helper — only the edge-level
    filter differs (`flag_value` string-form per parent §11 Conv K / D4;
    api/ coerces bool → 'detected'/'not_detected' before passing here).
    """
    conditions: list[str] = []
    params: dict = {}

    if organism_names is not None:
        # Exact canonical names, pre-resolved by the api layer ([] → 0 rows).
        conditions.append("a.organism_name IN $organism_names")
        params["organism_names"] = organism_names
    if metabolite_ids is not None:
        conditions.append("m.id IN $metabolite_ids")
        params["metabolite_ids"] = metabolite_ids
    if exclude_metabolite_ids is not None:
        conditions.append("NOT m.id IN $exclude_metabolite_ids")
        params["exclude_metabolite_ids"] = exclude_metabolite_ids
    if experiment_ids:
        conditions.append("a.experiment_id IN $experiment_ids")
        params["experiment_ids"] = experiment_ids
    if publication_doi:
        conditions.append("a.publication_doi IN $publication_doi")
        params["publication_doi"] = publication_doi
    if compartment is not None:
        conditions.append("a.compartment = $compartment")
        params["compartment"] = compartment
    if treatment_type:
        conditions.append(
            "ANY(t IN coalesce(a.treatment_type, []) "
            "WHERE toLower(t) IN $treatment_types_lower)"
        )
        params["treatment_types_lower"] = [t.lower() for t in treatment_type]
    if background_factors:
        conditions.append(
            "ANY(bf IN coalesce(a.background_factors, []) "
            "WHERE toLower(bf) IN $background_factors_lower)"
        )
        params["background_factors_lower"] = [bf.lower() for bf in background_factors]
    if growth_phases:
        conditions.append(
            "ANY(gp IN coalesce(a.growth_phases, []) "
            "WHERE toLower(gp) IN $growth_phases_lower)"
        )
        params["growth_phases_lower"] = [gp.lower() for gp in growth_phases]
    if flag_value is not None:
        # D4: API coerces bool → 'detected'/'not_detected' string before this layer.
        conditions.append("r.flag_value = $flag_value")
        params["flag_value"] = flag_value
    if stereo_assignment:
        conditions.append("r.stereo_assignment IN $stereo_assignment")
        params["stereo_assignment"] = stereo_assignment

    return conditions, params


def build_metabolite_assay_kind_lookup(
    assay_ids: list[str],
) -> tuple[str, dict]:
    """Kind-agnostic MetaboliteAssay existence + value_kind probe.

    Used by `metabolites_by_flags_assay` to distinguish an assay_id that
    genuinely doesn't exist (not_found) from one that exists as the OTHER
    value_kind (numeric — reported via a sibling-tool warning naming
    `metabolites_by_quantifies_assay` instead of silently vanishing).
    Mirrors `build_derived_metric_kind_lookup`'s role for the DM drill-downs
    (llm-review 2b.3 Task 5). No scoping filters — pure id/kind lookup, run
    once per call regardless of organism / compartment / etc.

    RETURN keys (one row per matching assay): assay_id, value_kind.
    """
    return (
        "MATCH (a:MetaboliteAssay) WHERE a.id IN $assay_ids\n"
        "RETURN a.id AS assay_id, a.value_kind AS value_kind",
        {"assay_ids": assay_ids},
    )


def build_metabolites_by_flags_assay_summary(
    *,
    assay_ids: list[str],
    organism_names: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    publication_doi: list[str] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    flag_value: str | None = None,
    stereo_assignment: list[str] | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for metabolites_by_flags_assay (parent §12.3).

    RETURN keys: total_matching, by_value (apoc on flag_value),
    by_assay, by_compartment, by_organism, by_stereo_assignment.

    No `by_detection_status` — boolean arm has no `detection_status` field.
    """
    conditions, params = _metabolites_by_flags_assay_where(
        organism_names=organism_names,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        experiment_ids=experiment_ids,
        publication_doi=publication_doi,
        compartment=compartment,
        treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases,
        flag_value=flag_value,
        stereo_assignment=stereo_assignment,
    )
    params["assay_ids"] = assay_ids
    all_conditions = ["a.id IN $assay_ids"] + conditions
    where_block = "WHERE " + " AND ".join(all_conditions) + "\n"

    cypher = (
        "MATCH (a:MetaboliteAssay)-[r:Assay_flags_metabolite]->(m:Metabolite)\n"
        f"{where_block}"
        "WITH [f IN collect(r.flag_value = 'detected') WHERE f IS NOT NULL] AS flags,\n"
        "     collect(a.id) AS assay_ids_collected,\n"
        "     collect(a.compartment) AS comps,\n"
        "     collect(a.organism_name) AS orgs,\n"
        "     [x IN collect(r.stereo_assignment) WHERE x IS NOT NULL] AS stereos,\n"
        "     count(*) AS total_matching\n"
        "RETURN total_matching,\n"
        "       apoc.coll.frequencies(flags) AS by_value,\n"
        "       apoc.coll.frequencies(assay_ids_collected) AS by_assay,\n"
        "       apoc.coll.frequencies(comps) AS by_compartment,\n"
        "       apoc.coll.frequencies(orgs) AS by_organism,\n"
        "       apoc.coll.frequencies(stereos) AS by_stereo_assignment"
    )
    return cypher, params


def build_metabolites_by_flags_assay(
    *,
    assay_ids: list[str],
    organism_names: list[str] | None = None,
    metabolite_ids: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    experiment_ids: list[str] | None = None,
    publication_doi: list[str] | None = None,
    compartment: str | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    growth_phases: list[str] | None = None,
    flag_value: str | None = None,
    stereo_assignment: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for metabolites_by_flags_assay (parent §12.3).

    Per-row schema (compact):
      metabolite_id, name, kegg_compound_id, flag_value (bool, D4 coerced),
      n_positive, n_replicates, metric_type, condition_label,
      stereo_assignment, assay_id, organism_name, compartment.

    Verbose adds: assay_name, field_description.

    D4: `r.flag_value = 'detected'` boolean coercion at Cypher boundary.

    Sort key (slice spec §5.4): flag_value DESC (coerced bool, detected first), m.id ASC, a.id ASC.
    """
    conditions, params = _metabolites_by_flags_assay_where(
        organism_names=organism_names,
        metabolite_ids=metabolite_ids,
        exclude_metabolite_ids=exclude_metabolite_ids,
        experiment_ids=experiment_ids,
        publication_doi=publication_doi,
        compartment=compartment,
        treatment_type=treatment_type,
        background_factors=background_factors,
        growth_phases=growth_phases,
        flag_value=flag_value,
        stereo_assignment=stereo_assignment,
    )
    params["assay_ids"] = assay_ids
    all_conditions = ["a.id IN $assay_ids"] + conditions
    where_block = "WHERE " + " AND ".join(all_conditions) + "\n"

    verbose_cols = ""
    if verbose:
        verbose_cols = (
            ",\n       a.name AS assay_name"
            ",\n       a.field_description AS field_description"
        )

    pagination = ""
    if limit is not None:
        params["limit"] = limit
        params["offset"] = offset
        pagination = "\nSKIP $offset LIMIT $limit"

    cypher = (
        "MATCH (a:MetaboliteAssay)-[r:Assay_flags_metabolite]->(m:Metabolite)\n"
        f"{where_block}"
        "RETURN m.id AS metabolite_id,\n"
        "       m.name AS name,\n"
        "       m.kegg_compound_id AS kegg_compound_id,\n"
        "       (r.flag_value = 'detected') AS flag_value,\n"
        "       r.n_positive AS n_positive,\n"
        "       r.n_replicates AS n_replicates,\n"
        "       r.metric_type AS metric_type,\n"
        "       r.condition_label AS condition_label,\n"
        "       r.stereo_assignment AS stereo_assignment,\n"
        "       a.id AS assay_id,\n"
        "       a.organism_name AS organism_name,\n"
        "       a.compartment AS compartment"
        f"{verbose_cols}\n"
        "ORDER BY flag_value DESC, m.id ASC, a.id ASC, r.id ASC"
        f"{pagination}"
    )
    return cypher, params


# ---------------------------------------------------------------------------
# Tool 3: assays_by_metabolite (polymorphic reverse-lookup, parent §12.4)
# UNION ALL with distinct rel-vars rq/rf (CyVer caveat — see §12.4).
# ---------------------------------------------------------------------------

def _assays_by_metabolite_branch_conditions(
    *,
    rel_alias: str,  # 'rq' or 'rf'
    organism_names: list[str] | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    metric_types: list[str] | None = None,
    compartment: str | None = None,
    stereo_assignment: list[str] | None = None,
) -> tuple[list[str], dict]:
    """Per-branch WHERE-conditions for build_assays_by_metabolite[_summary].

    `rel_alias` names the arm's edge variable (`rq` / `rf`); edge-level
    filters (`stereo_assignment`, shared by both arms) are written against it,
    so callers build one condition list per arm.

    Each UNION ALL branch is scoped independently. Required input
    `metabolite_ids` is added by the caller (since both branches share the
    `m.id IN $metabolite_ids` predicate verbatim). Param keys are shared
    across branches because Cypher params live in a single namespace.
    """
    conditions: list[str] = []
    params: dict = {}
    if organism_names is not None:
        # Exact canonical names, pre-resolved by the api layer ([] → 0 rows).
        conditions.append("a.organism_name IN $organism_names")
        params["organism_names"] = organism_names
    if exclude_metabolite_ids is not None:
        conditions.append("NOT m.id IN $exclude_metabolite_ids")
        params["exclude_metabolite_ids"] = exclude_metabolite_ids
    if metric_types:
        conditions.append("a.metric_type IN $metric_types")
        params["metric_types"] = metric_types
    if compartment is not None:
        conditions.append("a.compartment = $compartment")
        params["compartment"] = compartment
    if stereo_assignment:
        conditions.append(f"{rel_alias}.stereo_assignment IN $stereo_assignment")
        params["stereo_assignment"] = stereo_assignment
    return conditions, params


def build_assays_by_metabolite_summary(
    *,
    metabolite_ids: list[str],
    organism_names: list[str] | None = None,
    evidence_kind: str | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    metric_types: list[str] | None = None,
    compartment: str | None = None,
    stereo_assignment: list[str] | None = None,
) -> tuple[str, dict]:
    """Build summary Cypher for assays_by_metabolite (parent §12.4 UNION ALL).

    Polymorphic over both edge types via UNION ALL with distinct rel-vars
    (`rq` for quantifies, `rf` for flags) — the merged
    `[r:Assay_quantifies_metabolite|Assay_flags_metabolite]` form parses
    but trips a CyVer schema warning when CASE expressions read cross-arm
    props (parent §12.4 caveat).

    When `evidence_kind='quantifies'`, only the quantifies branch contributes.
    When `evidence_kind='flags'`, only the flags branch contributes.

    RETURN keys: total_matching, by_evidence_kind, by_organism,
    by_compartment, by_assay, by_detection_status (numeric subset),
    by_flag_value (boolean subset), by_stereo_assignment (both arms
    combined, [{item, count}]), metabolites_matched,
    matched_metabolite_ids (distinct metabolite IDs with at least one
    edge in the unpaged filtered slice — the authoritative source for
    api/'s not_matched / metabolites_with_evidence partition; `results`
    is paginated and empty in summary mode, so it must never be used
    for that partition).

    Per parent §13.7, the cross-arm collected fields use
    `[d IN collect(det) WHERE d IS NOT NULL]` /
    `[f IN collect(flag) WHERE f IS NOT NULL]` to preserve
    union-shape NULL boundaries.
    """
    arm_where: dict[str, str] = {}
    params: dict = {}
    for rel_alias in ("rq", "rf"):
        branch_conds, arm_params = _assays_by_metabolite_branch_conditions(
            rel_alias=rel_alias,
            organism_names=organism_names,
            exclude_metabolite_ids=exclude_metabolite_ids,
            metric_types=metric_types,
            compartment=compartment,
            stereo_assignment=stereo_assignment,
        )
        params.update(arm_params)
        base_where = ["m.id IN $metabolite_ids"] + branch_conds
        arm_where[rel_alias] = "WHERE " + " AND ".join(base_where) + "\n"
    params["metabolite_ids"] = metabolite_ids
    where_q, where_f = arm_where["rq"], arm_where["rf"]

    branches = []
    if evidence_kind in (None, "quantifies"):
        branches.append(
            "  MATCH (a:MetaboliteAssay)-[rq:Assay_quantifies_metabolite]->(m:Metabolite)\n"
            f"  {where_q}"
            "  RETURN m.id AS metabolite_id, a.id AS assay_id,\n"
            "         a.organism_name AS organism_name,\n"
            "         a.compartment AS compartment,\n"
            "         'quantifies' AS evidence_kind,\n"
            "         rq.detection_status AS det, null AS flag,\n"
            "         rq.stereo_assignment AS stereo"
        )
    if evidence_kind in (None, "flags"):
        branches.append(
            "  MATCH (a:MetaboliteAssay)-[rf:Assay_flags_metabolite]->(m:Metabolite)\n"
            f"  {where_f}"
            "  RETURN m.id AS metabolite_id, a.id AS assay_id,\n"
            "         a.organism_name AS organism_name,\n"
            "         a.compartment AS compartment,\n"
            "         'flags' AS evidence_kind,\n"
            "         null AS det, (rf.flag_value = 'detected') AS flag,\n"
            "         rf.stereo_assignment AS stereo"
        )

    # Always emit both rel-aliases in cypher text so anti-pattern guards
    # in tests can verify both shapes are present even when one branch is
    # filtered out via evidence_kind.
    union_body = "\n  UNION ALL\n".join(branches)
    if evidence_kind == "quantifies":
        # Append a guarded zero-row flags branch so test guards see [rf:...].
        union_body += (
            "\n  UNION ALL\n"
            "  MATCH (a:MetaboliteAssay)-[rf:Assay_flags_metabolite]->(m:Metabolite)\n"
            "  WHERE false AND m.id IN $metabolite_ids\n"
            "  RETURN m.id AS metabolite_id, a.id AS assay_id,\n"
            "         a.organism_name AS organism_name,\n"
            "         a.compartment AS compartment,\n"
            "         'flags' AS evidence_kind,\n"
            "         null AS det, (rf.flag_value = 'detected') AS flag,\n"
            "         rf.stereo_assignment AS stereo"
        )
    elif evidence_kind == "flags":
        union_body = (
            "  MATCH (a:MetaboliteAssay)-[rq:Assay_quantifies_metabolite]->(m:Metabolite)\n"
            "  WHERE false AND m.id IN $metabolite_ids\n"
            "  RETURN m.id AS metabolite_id, a.id AS assay_id,\n"
            "         a.organism_name AS organism_name,\n"
            "         a.compartment AS compartment,\n"
            "         'quantifies' AS evidence_kind,\n"
            "         rq.detection_status AS det, null AS flag,\n"
            "         rq.stereo_assignment AS stereo\n"
            "  UNION ALL\n"
        ) + union_body

    cypher = (
        "CALL {\n"
        f"{union_body}\n"
        "}\n"
        "WITH collect(metabolite_id) AS m_ids,\n"
        "     collect(assay_id) AS assay_ids_collected,\n"
        "     collect(organism_name) AS orgs,\n"
        "     collect(compartment) AS comps,\n"
        "     collect(evidence_kind) AS evks,\n"
        "     [d IN collect(det) WHERE d IS NOT NULL] AS dets,\n"
        "     [f IN collect(flag) WHERE f IS NOT NULL] AS flags,\n"
        "     [x IN collect(stereo) WHERE x IS NOT NULL] AS stereos,\n"
        "     count(*) AS total_matching\n"
        "RETURN total_matching,\n"
        "       apoc.coll.frequencies(evks) AS by_evidence_kind,\n"
        "       apoc.coll.frequencies(orgs) AS by_organism,\n"
        "       apoc.coll.frequencies(comps) AS by_compartment,\n"
        "       apoc.coll.frequencies(assay_ids_collected) AS by_assay,\n"
        "       apoc.coll.frequencies(dets) AS by_detection_status,\n"
        "       apoc.coll.frequencies(flags) AS by_flag_value,\n"
        "       apoc.coll.frequencies(stereos) AS by_stereo_assignment,\n"
        "       size(apoc.coll.toSet(m_ids)) AS metabolites_matched,\n"
        "       apoc.coll.toSet(m_ids) AS matched_metabolite_ids"
    )
    return cypher, params


def build_assays_by_metabolite(
    *,
    metabolite_ids: list[str],
    organism_names: list[str] | None = None,
    evidence_kind: str | None = None,
    exclude_metabolite_ids: list[str] | None = None,
    metric_types: list[str] | None = None,
    compartment: str | None = None,
    stereo_assignment: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Build detail Cypher for assays_by_metabolite (parent §12.4 UNION ALL).

    Per-row schema (polymorphic — slice spec §6.2):
      metabolite_id, metabolite_name, assay_id, assay_name, evidence_kind,
      value, value_sd, flag_value, n_positive, n_replicates, metric_type,
      metric_bucket, metric_percentile, detection_status, timepoint,
      timepoint_hours, timepoint_order, growth_phase, condition_label,
      stereo_assignment (shared by both arms, never null-padded),
      organism_name, compartment, experiment_id, publication_doi.

    Cross-arm fields padded with explicit nulls (UNION ALL constraint —
    both branches must emit the same column list). The `OPTIONAL MATCH`
    for Experiment lives only in the quantifies branch (flags branch has
    no temporal fields).

    Sort key (slice spec §6.4): metabolite_id ASC, evidence_kind DESC,
    assay_id ASC, coalesce(timepoint_order, 999999) ASC.
    """
    arm_where: dict[str, str] = {}
    params: dict = {}
    for rel_alias in ("rq", "rf"):
        branch_conds, arm_params = _assays_by_metabolite_branch_conditions(
            rel_alias=rel_alias,
            organism_names=organism_names,
            exclude_metabolite_ids=exclude_metabolite_ids,
            metric_types=metric_types,
            compartment=compartment,
            stereo_assignment=stereo_assignment,
        )
        params.update(arm_params)
        base_where = ["m.id IN $metabolite_ids"] + branch_conds
        arm_where[rel_alias] = "WHERE " + " AND ".join(base_where) + "\n"
    params["metabolite_ids"] = metabolite_ids
    where_q, where_f = arm_where["rq"], arm_where["rf"]

    verbose_q = ""
    verbose_f = ""
    if verbose:
        # Verbose adds (slice spec §6.2): assay_field_description,
        # replicate_values, experimental_context.
        verbose_q = (
            ",\n    a.field_description AS assay_field_description,\n"
            "    rq.replicate_values AS replicate_values,\n"
            "    a.experimental_context AS experimental_context"
        )
        verbose_f = (
            ",\n    a.field_description AS assay_field_description,\n"
            "    null AS replicate_values,\n"
            "    a.experimental_context AS experimental_context"
        )

    quantifies_branch = (
        "  MATCH (a:MetaboliteAssay)-[rq:Assay_quantifies_metabolite]->(m:Metabolite)\n"
        f"  {where_q}"
        "  OPTIONAL MATCH (a)<-[:ExperimentHasMetaboliteAssay]-(e:Experiment)\n"
        "  RETURN\n"
        "    m.id AS metabolite_id, m.name AS metabolite_name,\n"
        "    a.id AS assay_id, a.name AS assay_name,\n"
        "    'quantifies' AS evidence_kind, rq.id AS edge_id,\n"
        "    rq.value AS value, rq.value_sd AS value_sd,\n"
        "    null AS flag_value, null AS n_positive,\n"
        "    rq.n_replicates AS n_replicates, rq.metric_type AS metric_type,\n"
        "    rq.metric_bucket AS metric_bucket, rq.metric_percentile AS metric_percentile,\n"
        "    rq.detection_status AS detection_status,\n"
        "    CASE WHEN rq.time_point = '' THEN null ELSE rq.time_point END AS timepoint,\n"
        "    CASE WHEN rq.time_point_hours = -1.0 THEN null ELSE rq.time_point_hours END AS timepoint_hours,\n"
        "    CASE WHEN rq.time_point_order = 0 THEN null ELSE rq.time_point_order END AS timepoint_order,\n"
        "    CASE WHEN rq.time_point_order > 0\n"
        "              AND size(coalesce(e.time_point_growth_phases, [])) >= rq.time_point_order\n"
        "         THEN e.time_point_growth_phases[rq.time_point_order - 1]\n"
        "         ELSE null END AS growth_phase,\n"
        "    rq.condition_label AS condition_label,\n"
        "    rq.stereo_assignment AS stereo_assignment,\n"
        "    a.organism_name AS organism_name, a.compartment AS compartment,\n"
        "    a.experiment_id AS experiment_id, a.publication_doi AS publication_doi"
        f"{verbose_q}"
    )
    flags_branch = (
        "  MATCH (a:MetaboliteAssay)-[rf:Assay_flags_metabolite]->(m:Metabolite)\n"
        f"  {where_f}"
        "  RETURN\n"
        "    m.id AS metabolite_id, m.name AS metabolite_name,\n"
        "    a.id AS assay_id, a.name AS assay_name,\n"
        "    'flags' AS evidence_kind, rf.id AS edge_id,\n"
        "    null AS value, null AS value_sd,\n"
        "    (rf.flag_value = 'detected') AS flag_value,\n"
        "    rf.n_positive AS n_positive,\n"
        "    rf.n_replicates AS n_replicates, rf.metric_type AS metric_type,\n"
        "    null AS metric_bucket, null AS metric_percentile, null AS detection_status,\n"
        "    null AS timepoint, null AS timepoint_hours, null AS timepoint_order,\n"
        "    null AS growth_phase,\n"
        "    rf.condition_label AS condition_label,\n"
        "    rf.stereo_assignment AS stereo_assignment,\n"
        "    a.organism_name AS organism_name, a.compartment AS compartment,\n"
        "    a.experiment_id AS experiment_id, a.publication_doi AS publication_doi"
        f"{verbose_f}"
    )

    # Both rel-aliases must appear in cypher text for anti-pattern guards
    # in tests, even when evidence_kind filters one branch out.
    if evidence_kind == "quantifies":
        # Active quantifies branch + zero-row flags branch (identical column shape).
        flags_zero = flags_branch.replace(
            "  MATCH (a:MetaboliteAssay)-[rf:Assay_flags_metabolite]->(m:Metabolite)\n"
            f"  {where_f}",
            "  MATCH (a:MetaboliteAssay)-[rf:Assay_flags_metabolite]->(m:Metabolite)\n"
            "  WHERE false AND m.id IN $metabolite_ids\n",
            1,
        )
        union_body = quantifies_branch + "\n  UNION ALL\n" + flags_zero
    elif evidence_kind == "flags":
        quant_zero = quantifies_branch.replace(
            "  MATCH (a:MetaboliteAssay)-[rq:Assay_quantifies_metabolite]->(m:Metabolite)\n"
            f"  {where_q}"
            "  OPTIONAL MATCH (a)<-[:ExperimentHasMetaboliteAssay]-(e:Experiment)\n",
            "  MATCH (a:MetaboliteAssay)-[rq:Assay_quantifies_metabolite]->(m:Metabolite)\n"
            "  WHERE false AND m.id IN $metabolite_ids\n"
            "  OPTIONAL MATCH (a)<-[:ExperimentHasMetaboliteAssay]-(e:Experiment)\n",
            1,
        )
        union_body = quant_zero + "\n  UNION ALL\n" + flags_branch
    else:
        union_body = quantifies_branch + "\n  UNION ALL\n" + flags_branch

    pagination = ""
    if limit is not None:
        params["limit"] = limit
        params["offset"] = offset
        pagination = "\nSKIP $offset LIMIT $limit"

    cypher = (
        "CALL {\n"
        f"{union_body}\n"
        "}\n"
        "RETURN metabolite_id, metabolite_name, assay_id, assay_name, evidence_kind,\n"
        "       value, value_sd, flag_value, n_positive,\n"
        "       n_replicates, metric_type, metric_bucket, metric_percentile,\n"
        "       detection_status, timepoint, timepoint_hours, timepoint_order,\n"
        "       growth_phase, condition_label, stereo_assignment,\n"
        "       organism_name, compartment, experiment_id, publication_doi"
        + (",\n       assay_field_description, replicate_values, experimental_context"
           if verbose else "")
        + "\n"
        "ORDER BY metabolite_id ASC, evidence_kind DESC, assay_id ASC,\n"
        "         coalesce(timepoint_order, 999999) ASC, edge_id ASC"
        f"{pagination}"
    )
    return cypher, params


def build_kg_release_info() -> tuple[str, dict]:
    """Cypher for the KG release identity + schema-shape compat check.

    Single round-trip; OPTIONAL MATCH on Schema_info so pre-2026-05-31
    KGs (no Schema_info node) return a null `schema_info` rather than
    zero rows. The api-layer caller treats null as verdict='unknown'.

    RETURN columns: ``schema_info`` (map or null), ``labels``,
    ``rel_types``, ``data_sources``. ``data_sources`` is one map per
    DataSource node (id, name, version, scope, url, dois, citations), ordered by
    ``d.id``; it is ``[]`` on a KG without DataSource nodes (the OPTIONAL
    MATCH yields a single null that the CASE drops from the collect).

    See docs/superpowers/specs/2026-06-02-kg-compatibility-check-design.md §6
    and docs/tool-specs/kg-release-info-data-sources.md.
    """
    cypher = """CALL {
  OPTIONAL MATCH (s:Schema_info {id: 'schema_info'})
  RETURN s { .* } AS schema_info
}
CALL { CALL db.labels() YIELD label
       RETURN collect(label) AS labels }
CALL { CALL db.relationshipTypes() YIELD relationshipType
       RETURN collect(relationshipType) AS rel_types }
CALL { OPTIONAL MATCH (d:DataSource)
       WITH d ORDER BY d.id
       RETURN collect(CASE WHEN d IS NULL THEN null ELSE {
         id: d.id, name: d.name, version: d.version, scope: d.scope,
         url: d.url, dois: coalesce(d.dois, []),
         citations: coalesce(d.citations, [])
       } END) AS data_sources }
RETURN schema_info, labels, rel_types, data_sources"""
    return cypher.strip(), {}


# --- kegg_module_completeness (docs/tool-specs/kegg-module-completeness.md) --

# Expansion: an input id at any KeggModule level (3 = the module itself,
# 0-2 = type / class / subclass) selects every level-3 module under it.
_KMC_MODULE_IDS_EXPANSION = (
    "($module_ids IS NULL OR EXISTS {\n"
    "        MATCH (m)-[:Kegg_module_is_a_kegg_module*0..3]->(a:KeggModule)\n"
    "        WHERE a.id IN $module_ids })"
)

# module -> subclass -> class (every module has exactly one chain).
_KMC_CLASS_HOP = (
    "MATCH (m)-[:Kegg_module_is_a_kegg_module]->(sub:KeggModule)\n"
    "      -[:Kegg_module_is_a_kegg_module]->(cls:KeggModule)\n"
)


def _kmc_where() -> str:
    """Shared WHERE for the edge-anchored kegg_module_completeness builders.

    Binds `o` (OrganismTaxon), `r` (Organism_has_kegg_module), `m` (level-3
    KeggModule). Params: `$organisms` (canonical names or null = all),
    `$module_type` (str or null = both), `$module_ids` (normalised ids or
    null), `$status` (bands or null).
    """
    return (
        "WHERE ($organisms IS NULL OR o.preferred_name IN $organisms)\n"
        "  AND ($module_type IS NULL OR m.module_type = $module_type)\n"
        f"  AND {_KMC_MODULE_IDS_EXPANSION}\n"
        "  AND ($status IS NULL OR r.status IN $status)\n"
    )


def _kmc_edge_match() -> str:
    """MATCH + shared WHERE + class hop over Organism_has_kegg_module."""
    return (
        "MATCH (o:OrganismTaxon)-[r:Organism_has_kegg_module]->"
        "(m:KeggModule {level: 3})\n"
        + _kmc_where()
        + _KMC_CLASS_HOP
    )


def _kmc_params(
    organisms: list[str] | None,
    module_ids: list[str] | None,
    module_type: str | None,
    status: list[str] | None,
) -> dict:
    return {
        "organisms": list(organisms) if organisms is not None else None,
        "module_ids": list(module_ids) if module_ids is not None else None,
        "module_type": module_type,
        "status": list(status) if status is not None else None,
    }


def build_kegg_module_completeness(
    *,
    organisms: list[str] | None = None,
    module_ids: list[str] | None = None,
    module_type: str | None = "pathway",
    status: list[str] | None = None,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[str, dict]:
    """Detail rows: one per Organism_has_kegg_module edge in scope.

    `organisms` None = every organism (edges exist only on organisms with
    genes). `module_ids` are already normalised (`kegg.module:` prefix) and
    may name a class / subclass / type (expanded to its level-3 modules).

    Sort: module_id, status band (complete -> one_step_missing ->
    two_steps_missing -> partial), organism_name. `LIMIT` only when `limit`
    is given.

    RETURN keys (compact): organism_name, module_id, module_name,
    module_type, module_class, status, steps_total, steps_present,
    steps_present_via_ec, missing_step_indices, missing_kos.
    RETURN keys (verbose): adds module_subclass, definition,
    missing_step_definitions, ec_filled_step_indices, ec_genes (the two ec_*
    lists coalesced to []).
    """
    params = _kmc_params(organisms, module_ids, module_type, status)
    params["offset"] = offset

    verbose_cols = (
        ",\n       sub.name AS module_subclass,"
        "\n       m.definition AS definition,"
        "\n       r.missing_step_definitions AS missing_step_definitions,"
        "\n       coalesce(r.ec_filled_step_indices, []) AS ec_filled_step_indices,"
        "\n       coalesce(r.ec_genes, []) AS ec_genes"
        if verbose else ""
    )
    if limit is not None:
        limit_clause = "\nLIMIT $limit"
        params["limit"] = limit
    else:
        limit_clause = ""

    cypher = (
        _kmc_edge_match()
        + "WITH o, r, m, sub, cls,\n"
        "     CASE r.status WHEN 'complete' THEN 0 WHEN 'one_step_missing' THEN 1\n"
        "                   WHEN 'two_steps_missing' THEN 2 ELSE 3 END AS status_rank\n"
        "RETURN o.preferred_name AS organism_name, m.id AS module_id,\n"
        "       m.name AS module_name, m.module_type AS module_type,\n"
        "       cls.name AS module_class, r.status AS status,\n"
        "       r.steps_total AS steps_total, r.steps_present AS steps_present,\n"
        "       r.steps_present_via_ec AS steps_present_via_ec,\n"
        "       r.missing_step_indices AS missing_step_indices,\n"
        "       r.missing_kos AS missing_kos"
        f"{verbose_cols}\n"
        "ORDER BY module_id, status_rank, organism_name\n"
        "SKIP $offset"
        f"{limit_clause}"
    )
    return cypher, params


def build_kegg_module_completeness_summary(
    *,
    organisms: list[str] | None = None,
    module_ids: list[str] | None = None,
    module_type: str | None = "pathway",
    status: list[str] | None = None,
) -> tuple[str, dict]:
    """Aggregate row for the kegg_module_completeness envelope.

    Same MATCH / WHERE / class hop as the detail builder, aggregated per
    axis in separate CALL subqueries; the api pivots the (axis, status,
    count) lists into the envelope shapes. Each list is <= 4 x axis size.

    RETURN keys: total_entries (every Organism_has_kegg_module edge in the
    KG), total_matching, by_status [{status, count}],
    by_organism_status [{organism_name, status, count}],
    by_module_status [{module_id, status, count}],
    by_class_status [{class_id, class_name, status, count}].
    """
    params = _kmc_params(organisms, module_ids, module_type, status)
    match = _kmc_edge_match()

    def _sub(body: str) -> str:
        indented = "".join(f"  {line}\n" for line in (match + body).splitlines())
        return "CALL {\n" + indented + "}\n"

    cypher = (
        "CALL {\n"
        "  MATCH ()-[e:Organism_has_kegg_module]->()\n"
        "  RETURN count(e) AS total_entries\n"
        "}\n"
        + _sub(
            "WITH r.status AS status, count(*) AS n\n"
            "ORDER BY status\n"
            "RETURN sum(n) AS total_matching,\n"
            "       collect({status: status, count: n}) AS by_status"
        )
        + _sub(
            "WITH o.preferred_name AS organism_name, r.status AS status,\n"
            "     count(*) AS n\n"
            "ORDER BY organism_name, status\n"
            "RETURN collect({organism_name: organism_name, status: status,\n"
            "                count: n}) AS by_organism_status"
        )
        + _sub(
            "WITH m.id AS module_id, r.status AS status, count(*) AS n\n"
            "ORDER BY module_id, status\n"
            "RETURN collect({module_id: module_id, status: status,\n"
            "                count: n}) AS by_module_status"
        )
        + _sub(
            "WITH cls.id AS class_id, cls.name AS class_name, r.status AS status,\n"
            "     count(*) AS n\n"
            "ORDER BY class_id, status\n"
            "RETURN collect({class_id: class_id, class_name: class_name,\n"
            "                status: status, count: n}) AS by_class_status"
        )
        + "RETURN total_entries, total_matching, by_status, by_organism_status,\n"
        "       by_module_status, by_class_status"
    )
    return cypher, params


def build_kegg_module_completeness_scope(
    *,
    organisms: list[str] | None = None,
    module_ids: list[str] | None = None,
    module_type: str | None = "pathway",
) -> tuple[str, dict]:
    """Status-independent scope: one row per level-3 module in scope.

    `organisms_with_edge` lists (sorted) the in-scope organisms holding an
    Organism_has_kegg_module edge to the module, whatever its status; the
    api derives modules_in_scope, the `no_edge` counts and
    `organisms_without_edge` from it.

    RETURN keys: module_id, module_name, module_type, class_id, class_name,
    organisms_with_edge.
    """
    params = {
        "organisms": list(organisms) if organisms is not None else None,
        "module_ids": list(module_ids) if module_ids is not None else None,
        "module_type": module_type,
    }
    cypher = (
        "MATCH (m:KeggModule {level: 3})\n"
        "WHERE ($module_type IS NULL OR m.module_type = $module_type)\n"
        f"  AND {_KMC_MODULE_IDS_EXPANSION}\n"
        "MATCH (m)-[:Kegg_module_is_a_kegg_module]->(:KeggModule)\n"
        "      -[:Kegg_module_is_a_kegg_module]->(cls:KeggModule)\n"
        "OPTIONAL MATCH (o:OrganismTaxon)-[:Organism_has_kegg_module]->(m)\n"
        "WHERE ($organisms IS NULL OR o.preferred_name IN $organisms)\n"
        "WITH m, cls, o ORDER BY o.preferred_name\n"
        "WITH m, cls,\n"
        "     [x IN collect(o.preferred_name) WHERE x IS NOT NULL]"
        " AS organisms_with_edge\n"
        "RETURN m.id AS module_id, m.name AS module_name,\n"
        "       m.module_type AS module_type, cls.id AS class_id,\n"
        "       cls.name AS class_name, organisms_with_edge AS organisms_with_edge\n"
        "ORDER BY module_id"
    )
    return cypher, params


def build_kegg_module_completeness_resolve(
    *,
    module_ids: list[str],
    module_type: str | None = "pathway",
) -> tuple[str, dict]:
    """Classify input module ids (already normalised) for the envelope.

    One row per input id, in input order. `found` = a KeggModule node with
    that id exists; `matched` = at least one level-3 module at or under it
    passes `module_type` (null = both). api: not found -> not_found_modules;
    found and not matched -> not_matched_modules.

    RETURN keys: module_id, found, matched.
    """
    params = {"module_ids": list(module_ids), "module_type": module_type}
    cypher = (
        "UNWIND $module_ids AS mid\n"
        "OPTIONAL MATCH (k:KeggModule {id: mid})\n"
        "WITH mid, k\n"
        "RETURN mid AS module_id, k IS NOT NULL AS found,\n"
        "       CASE WHEN k IS NULL THEN false ELSE EXISTS {\n"
        "         MATCH (m:KeggModule {level: 3})"
        "-[:Kegg_module_is_a_kegg_module*0..3]->(k)\n"
        "         WHERE $module_type IS NULL OR m.module_type = $module_type\n"
        "       } END AS matched\n"
        "ORDER BY apoc.coll.indexOf($module_ids, mid)"
    )
    return cypher, params
