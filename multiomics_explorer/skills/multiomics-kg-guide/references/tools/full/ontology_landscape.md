# ontology_landscape

## What it does

Rank (ontology × level) strata by enrichment suitability — term sizes, genome coverage, relevance_rank.

Use as the pre-flight that picks (ontology, level) for `pathway_enrichment` / `cluster_enrichment`; terms: `search_ontology`, gene sets: `genes_by_ontology`.
Filters: organism, ontology, tree, experiment_ids, min/max_gene_set_size, informative_only, call_class, tcdb_call, interpro_type, module_type.
Returns: organism_gene_count, n_ontologies, by_ontology, not_found, not_matched, skipped_ontologies; one row = one stratum (BRITE per tree, InterPro per type).
docs://tools/ontology_landscape.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| organism | string | — | Organism, matched by name (exact first, then whole words, then partial) on preferred_name / synonyms ('MED4'). Must resolve to ONE organism — an ambiguous match (e.g. a genus word) raises; see list_organisms. |
| ontology | string ('go_bp', 'go_mf', 'go_cc', 'ec', 'kegg', 'cog_category', 'cyanorak_role', 'tigr_role', 'pfam', 'brite', 'tcdb', 'cazy', 'subcellular_localization', 'signal_peptide_type', 'interpro', 'ncbifam', 'merops', 'kegg_module') \| list[string ('go_bp', 'go_mf', 'go_cc', 'ec', 'kegg', 'cog_category', 'cyanorak_role', 'tigr_role', 'pfam', 'brite', 'tcdb', 'cazy', 'subcellular_localization', 'signal_peptide_type', 'interpro', 'ncbifam', 'merops', 'kegg_module')] \| None | None | If None, surveys all 18 ontologies. Accepts a list; a facet carried by only some of them drops the rest into skipped_ontologies. |
| tree | string \| None | None | BRITE tree name filter (e.g. 'transporters'). Narrows brite and leaves any other ontology in the list untouched; raises when brite is not among them. See docs://guide/conventions for the BRITE-tree scoping rule. |
| experiment_ids | list[string] \| None | None | Add experiment-weighted coverage columns (min/median/max_exp_coverage over these experiments' quantified genes), which then drive relevance_rank; genome_coverage is unchanged. |
| summary | bool | False | True = envelope breakdowns only, no rows — the cheap first call. |
| verbose | bool | False | True adds the fields listed under verbose_fields on this tool's full page, docs://tools/{tool}/full. |
| limit | int \| None | 15 | Max rows returned (paging). |
| offset | int | 0 | Rows to skip (paging). |
| min_gene_set_size | int | 5 | Exclude terms with fewer genes than this in the organism (genome-wide term size, not the per-test background count). |
| max_gene_set_size | int | 500 | Exclude terms with more genes than this in the organism. |
| informative_only | bool | True | True drops terms the KG flags uninformative (roots, catch-alls). |
| call_class | list[string ('peptidase', 'inhibitor', 'nonpeptidase_homolog')] \| None | None | MEROPS peptidase-call filter: keep rows whose call_class is in this list. Merops only; unfiltered mixes in catalytically-dead nonpeptidase_homolog rows. |
| tcdb_call | list[string] \| None | None | TCDB only: keep edges whose tcdb_call is in this list, applied before the representative edge is picked, so an ancestor-term row reports a surviving call kind. Values: list_filter_values('tcdb_call'). |
| interpro_type | string ('FAMILY', 'DOMAIN', 'HOMOLOGOUS_SUPERFAMILY', 'REPEAT', 'CONSERVED_SITE', 'ACTIVE_SITE', 'BINDING_SITE', 'PTM') \| None | None | Restrict to this InterPro entry type (e.g. 'DOMAIN', 'FAMILY'). InterPro only; required on interpro enrichment/landscape strata - ranking across mixed entry types is not meaningful. |
| module_type | string ('pathway', 'signature') \| None | None | KEGG module type (kegg_module only): 'pathway' = routes, 'signature' = marker sets such as drug resistance. Default both. |

**Discovery:** use `list_organisms` for valid organism names.

## Response format

### Envelope

```expected-keys
organism_name, organism_gene_count, n_ontologies, by_ontology, not_found, not_matched, total_matching, returned, truncated, offset, filters_applied, trust_axes, skipped_ontologies, warnings, results
```

- **organism_name** (string)
- **organism_gene_count** (int)
- **n_ontologies** (int)
- **by_ontology** (object)
- **not_found** (list[string]): experiment_ids absent from the KG
- **not_matched** (list[string]): experiment_ids present but not in this organism
- **total_matching** (int)
- **returned** (int)
- **truncated** (bool)
- **offset** (int)
- **filters_applied** (object): Echo of the trust filters that were actually set on this call.
- **trust_axes** (object): Trust axes each surveyed ontology carries, keyed by ontology.
- **skipped_ontologies** (list[object]): Multi-ontology: [{ontology, reason}] for ontologies dropped because a filter/facet only some of the queried ontologies own.
- **warnings** (list[string]): Auto-warnings, incl. skipped-ontology and trust-filter notices.

### Per-result fields

| Field | Type | Description |
|---|---|---|
| ontology_type | string | Ontology key (e.g. 'cyanorak_role') |
| level | int | Hierarchy level; 0 = broadest |
| tree | string \| None (optional) | BRITE tree name (sparse: BRITE only) |
| tree_code | string \| None (optional) | BRITE tree code (sparse: BRITE only) |
| interpro_type | string \| None (optional) | InterPro entry type this stratum covers (sparse: interpro only). |
| module_type | string \| None (optional) | KEGG module type: 'pathway' (a route) or 'signature' (a marker set). kegg_module only. |
| relevance_rank | int | 1 = best stratum: coverage (genome, or median experiment coverage with experiment_ids) x a size factor favouring median term sizes of 5-50 genes; stable under pagination |
| n_terms_with_genes | int | Terms at this level within min/max_gene_set_size |
| n_genes_at_level | int |  |
| genome_coverage | float | n_genes_at_level / organism_gene_count |
| min_genes_per_term | int |  |
| q1_genes_per_term | float |  |
| median_genes_per_term | float |  |
| q3_genes_per_term | float |  |
| max_genes_per_term | int |  |
| n_levels_in_ontology | int | Levels this ontology spans (1 = flat) |
| best_effort_share | float \| None (optional) | Fraction of reached terms flagged level_is_best_effort (GO only; None for others) |
| min_exp_coverage | float \| None (optional) | Per-experiment share of quantified genes reached at this level, minimum (experiment_ids only) |
| median_exp_coverage | float \| None (optional) | Same, median across experiments (experiment_ids only) |
| max_exp_coverage | float \| None (optional) | Same, maximum (experiment_ids only) |
| n_experiments_with_coverage | int \| None (optional) | Experiments contributing to the coverage stats (experiment_ids only) |

**Verbose-only fields** (included when `verbose=True`):

| Field | Type | Description |
|---|---|---|
| example_terms | list[ExampleTerm] \| None (optional) | Top 3 terms by gene count (verbose only) |

## Few-shot examples

### Example 1: Default survey — which ontology/level should I use for MED4?

```example-call
ontology_landscape(organism="MED4")
```

*One row per (ontology × level) — BRITE per tree, InterPro per `interpro_type` — ranked by `relevance_rank`. `by_ontology` is an object keyed by ontology name (`brite:<tree>` for BRITE) with each ontology's best level. Ranks and coverages shift with each KG build; read the live response, not this one. All 18 ontologies are surveyed by default (`n_ontologies`).*

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "organism_gene_count": 1973,
  "n_ontologies": 18,
  "by_ontology": {
    "tigr_role": {
      "best_level": 1,
      "best_genome_coverage": 0.6203750633552965,
      "best_relevance_rank": 1,
      "n_levels": 2,
      "tree": null,
      "tree_code": null,
      "best_interpro_type": null
    },
    "go_mf": {
      "best_level": 2,
      "best_genome_coverage": 0.5798276735935124,
      "best_relevance_rank": 2,
      "n_levels": 7,
      "tree": null,
      "tree_code": null,
      "best_interpro_type": null
    },
    "cyanorak_role": {
      "best_level": 1,
      "best_genome_coverage": 0.5615813482007096,
      "best_relevance_rank": 3,
      "n_levels": 3,
      "tree": null,
      "tree_code": null,
      "best_interpro_type": null
    },
    "go_bp": {
      "best_level": 3,
      "best_genome_coverage": 0.5428281804358844,
      "best_relevance_rank": 5,
      "n_levels": 9,
      "tree": null,
      "tree_code": null,
      "best_interpro_type": null
    },
    "pfam": {
      "best_level": 0,
      "best_genome_coverage": 0.4485554992397364,
      "best_relevance_rank": 8,
      "n_levels": 2,
      "tree": null,
      "tree_code": null,
      "best_interpro_type": null
    },
    "cog_category": {
      "best_level": 0,
      "best_genome_coverage": 0.5641155600608211,
      "best_relevance_rank": 10,
      "n_levels": 1,
      "tree": null,
      "tree_code": null,
      "best_interpro_type": null
    },
    "...": "+22 more"
  },
  "not_found": [],
  "not_matched": [],
  "total_matching": 86,
  "returned": 15,
  "truncated": true,
  "offset": 0,
  "...": "3 empty fields omitted (filters_applied, skipped_ontologies, warnings)",
  "trust_axes": {
    "go_bp": ["sources", "evidence", "evidence_score"],
    "go_mf": ["sources", "evidence", "evidence_score"],
    "go_cc": ["sources", "evidence", "evidence_score"],
    "ec": ["sources", "evidence", "evidence_score"],
    "kegg": ["sources", "evidence"],
    "cog_category": ["sources", "evidence"],
    "...": "+12 more"
  },
  "results": [
    {
      "ontology_type": "tigr_role",
      "level": 1,
      "relevance_rank": 1,
      "n_terms_with_genes": 76,
      "n_genes_at_level": 1224,
      "genome_coverage": 0.6203750633552965,
      "min_genes_per_term": 5,
      "q1_genes_per_term": 7.0,
      "median_genes_per_term": 12.5,
      "q3_genes_per_term": 20.25,
      "max_genes_per_term": 118,
      "n_levels_in_ontology": 2,
      "best_effort_share": null
    },
    {
      "ontology_type": "go_mf",
      "level": 2,
      "relevance_rank": 2,
      "n_terms_with_genes": 34,
      "n_genes_at_level": 1144,
      "genome_coverage": 0.5798276735935124,
      "min_genes_per_term": 5,
      "q1_genes_per_term": 10.0,
      "median_genes_per_term": 27.0,
      "q3_genes_per_term": 94.5,
      "max_genes_per_term": 319,
      "n_levels_in_ontology": 7,
      "best_effort_share": 0.20588235294117646
    },
    {
      "ontology_type": "cyanorak_role",
      "level": 1,
      "relevance_rank": 3,
      "n_terms_with_genes": 67,
      "n_genes_at_level": 1108,
      "genome_coverage": 0.5615813482007096,
      "min_genes_per_term": 5,
      "q1_genes_per_term": 9.0,
      "median_genes_per_term": 14.0,
      "q3_genes_per_term": 23.0,
      "max_genes_per_term": 213,
      "n_levels_in_ontology": 3,
      "best_effort_share": null
    },
    ...
  ]
}
```

### Example 2: Drill into a specific ontology

```example-call
ontology_landscape(organism="MED4", ontology="go_bp", verbose=True)
```

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "organism_gene_count": 1973,
  "n_ontologies": 1,
  "by_ontology": {
    "go_bp": {
      "best_level": 3,
      "best_genome_coverage": 0.5428281804358844,
      "best_relevance_rank": 1,
      "n_levels": 9,
      "tree": null,
      "tree_code": null,
      "best_interpro_type": null
    }
  },
  "not_found": [],
  "not_matched": [],
  "total_matching": 9,
  "returned": 9,
  "truncated": false,
  "offset": 0,
  "...": "3 empty fields omitted (filters_applied, skipped_ontologies, warnings)",
  "trust_axes": {"go_bp": ["sources", "evidence", "evidence_score"]},
  "results": [
    {
      "ontology_type": "go_bp",
      "level": 3,
      "relevance_rank": 1,
      "n_terms_with_genes": 72,
      "n_genes_at_level": 1071,
      "genome_coverage": 0.5428281804358844,
      "min_genes_per_term": 5,
      "q1_genes_per_term": 8.0,
      "median_genes_per_term": 14.5,
      "q3_genes_per_term": 37.5,
      "max_genes_per_term": 404,
      "n_levels_in_ontology": 9,
      "best_effort_share": 0.20833333333333334,
      "example_terms": [
        {"term_id": "go:0043170", "name": "macromolecule metabolic process", "n_genes": 404},
        {"term_id": "go:0044281", "name": "small molecule metabolic process", "n_genes": 324},
        {"term_id": "go:0006793", "name": "phosphorus metabolic process", "n_genes": 143}
      ]
    },
    {
      "ontology_type": "go_bp",
      "level": 4,
      "relevance_rank": 2,
      "n_terms_with_genes": 135,
      "n_genes_at_level": 983,
      "genome_coverage": 0.49822605169792195,
      "min_genes_per_term": 5,
      "q1_genes_per_term": 8.0,
      "median_genes_per_term": 13.0,
      "q3_genes_per_term": 35.0,
      "max_genes_per_term": 292,
      "n_levels_in_ontology": 9,
      "best_effort_share": 0.4074074074074074,
      "example_terms": [
        {"term_id": "go:0006139", "name": "nucleobase-containing compound metabolic process", "n_genes": 292},
        {"term_id": "go:0009059", "name": "macromolecule biosynthetic process", "n_genes": 279},
        {"term_id": "go:0019538", "name": "protein metabolic process", "n_genes": 209}
      ]
    },
    {
      "ontology_type": "go_bp",
      "level": 5,
      "relevance_rank": 3,
      "n_terms_with_genes": 144,
      "n_genes_at_level": 868,
      "genome_coverage": 0.43993917891535733,
      "min_genes_per_term": 5,
      "q1_genes_per_term": 7.75,
      "median_genes_per_term": 11.0,
      "q3_genes_per_term": 23.25,
      "max_genes_per_term": 220,
      "n_levels_in_ontology": 9,
      "best_effort_share": 0.6666666666666666,
      "example_terms": [
        {"term_id": "go:0010467", "name": "gene expression", "n_genes": 220},
        {"term_id": "go:0019752", "name": "carboxylic acid metabolic process", "n_genes": 158},
        {"term_id": "go:0016070", "name": "RNA metabolic process", "n_genes": 121}
      ]
    },
    ...
  ]
}
```

### Example 3: BRITE landscape scoped to a specific tree

```example-call
ontology_landscape(organism="MED4", ontology="brite", tree="transporters")
```

### Example 4: Small hierarchical ontologies — TCDB and CAZy only

```example-call
ontology_landscape(organism="MED4", ontology=["tcdb", "cazy"])
```

*TCDB has 5 levels (`tc_class` … `tc_system`), CAZy 2 (class, family); rows carry only `level`, not a level-kind label — see docs://ontologies/tcdb and docs://ontologies/cazy for what each level means. Both are small and thinly annotated in Prochlorococcus, so few levels pass the default size filter.*

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "organism_gene_count": 1973,
  "n_ontologies": 2,
  "by_ontology": {
    "tcdb": {
      "best_level": 0,
      "best_genome_coverage": 0.10288900152052712,
      "best_relevance_rank": 1,
      "n_levels": 5,
      "tree": null,
      "tree_code": null,
      "best_interpro_type": null
    },
    "cazy": {
      "best_level": 0,
      "best_genome_coverage": 0.016218955904713634,
      "best_relevance_rank": 6,
      "n_levels": 2,
      "tree": null,
      "tree_code": null,
      "best_interpro_type": null
    }
  },
  "not_found": [],
  "not_matched": [],
  "total_matching": 7,
  "returned": 7,
  "truncated": false,
  "offset": 0,
  "...": "3 empty fields omitted (filters_applied, skipped_ontologies, warnings)",
  "trust_axes": {"tcdb": ["sources", "evidence", "tier"], "cazy": ["sources", "evidence", "evidence_score"]},
  "results": [
    {
      "ontology_type": "tcdb",
      "level": 0,
      "relevance_rank": 1,
      "n_terms_with_genes": 7,
      "n_genes_at_level": 203,
      "genome_coverage": 0.10288900152052712,
      "min_genes_per_term": 5,
      "q1_genes_per_term": 7.0,
      "median_genes_per_term": 14.0,
      "q3_genes_per_term": 26.5,
      "max_genes_per_term": 130,
      "n_levels_in_ontology": 5,
      "best_effort_share": null
    },
    {
      "ontology_type": "tcdb",
      "level": 1,
      "relevance_rank": 2,
      "n_terms_with_genes": 10,
      "n_genes_at_level": 192,
      "genome_coverage": 0.09731373542828181,
      "min_genes_per_term": 5,
      "q1_genes_per_term": 7.25,
      "median_genes_per_term": 9.5,
      "q3_genes_per_term": 23.75,
      "max_genes_per_term": 89,
      "n_levels_in_ontology": 5,
      "best_effort_share": null
    },
    {
      "ontology_type": "tcdb",
      "level": 2,
      "relevance_rank": 3,
      "n_terms_with_genes": 8,
      "n_genes_at_level": 123,
      "genome_coverage": 0.06234161175874303,
      "min_genes_per_term": 7,
      "q1_genes_per_term": 8.75,
      "median_genes_per_term": 10.0,
      "q3_genes_per_term": 12.5,
      "max_genes_per_term": 52,
      "n_levels_in_ontology": 5,
      "best_effort_share": null
    },
    ...
  ]
}
```

### Example 5: Restrict the fan-out to specific ontologies

```example-call
ontology_landscape(organism="MED4", ontology=["interpro", "merops"])
```

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "organism_gene_count": 1973,
  "n_ontologies": 2,
  "by_ontology": {
    "interpro": {
      "best_level": 0,
      "best_genome_coverage": 0.3309680689305626,
      "best_relevance_rank": 1,
      "n_levels": 2,
      "tree": null,
      "tree_code": null,
      "best_interpro_type": "HOMOLOGOUS_SUPERFAMILY"
    },
    "merops": {
      "best_level": 0,
      "best_genome_coverage": 0.017232640648758235,
      "best_relevance_rank": 5,
      "n_levels": 2,
      "tree": null,
      "tree_code": null,
      "best_interpro_type": null
    }
  },
  "not_found": [],
  "not_matched": [],
  "total_matching": 8,
  "returned": 8,
  "truncated": false,
  "offset": 0,
  "...": "3 empty fields omitted (filters_applied, skipped_ontologies, warnings)",
  "trust_axes": {"interpro": ["sources", "evidence"], "merops": ["sources", "evidence", "evidence_score", ...]},
  "results": [
    {
      "ontology_type": "interpro",
      "level": 0,
      "interpro_type": "HOMOLOGOUS_SUPERFAMILY",
      "relevance_rank": 1,
      "n_terms_with_genes": 75,
      "n_genes_at_level": 653,
      "genome_coverage": 0.3309680689305626,
      "min_genes_per_term": 5,
      "q1_genes_per_term": 6.0,
      "median_genes_per_term": 7.0,
      "q3_genes_per_term": 11.5,
      "max_genes_per_term": 119,
      "n_levels_in_ontology": 2,
      "best_effort_share": null
    },
    {
      "ontology_type": "interpro",
      "level": 0,
      "interpro_type": "DOMAIN",
      "relevance_rank": 2,
      "n_terms_with_genes": 48,
      "n_genes_at_level": 283,
      "genome_coverage": 0.1434363912823112,
      "min_genes_per_term": 5,
      "q1_genes_per_term": 5.0,
      "median_genes_per_term": 6.0,
      "q3_genes_per_term": 7.0,
      "max_genes_per_term": 49,
      "n_levels_in_ontology": 2,
      "best_effort_share": null
    },
    {
      "ontology_type": "interpro",
      "level": 1,
      "interpro_type": "DOMAIN",
      "relevance_rank": 3,
      "n_terms_with_genes": 5,
      "n_genes_at_level": 50,
      "genome_coverage": 0.025342118601115054,
      "min_genes_per_term": 5,
      "q1_genes_per_term": 5.0,
      "median_genes_per_term": 6.0,
      "q3_genes_per_term": 7.0,
      "max_genes_per_term": 27,
      "n_levels_in_ontology": 2,
      "best_effort_share": null
    },
    ...
  ]
}
```

### Example 6: InterPro rows are broken down per interpro_type

```example-call
ontology_landscape(organism="MED4", ontology="interpro", verbose=True)
```

*Like BRITE's per-tree rows, InterPro rows are broken down per `interpro_type` instead of one pooled row — HOMOLOGOUS_SUPERFAMILY, DOMAIN, FAMILY, REPEAT, CONSERVED_SITE, ACTIVE_SITE, BINDING_SITE, PTM size very differently (at MED4 level 0, HOMOLOGOUS_SUPERFAMILY and DOMAIN hold most testable terms; FAMILY and the other types only a handful). Pass `interpro_type=` to keep one type only.*

### Example 7: MEROPS landscape scoped to peptidase calls (call_class filter)

```example-call
ontology_landscape(organism="MED4", ontology="merops", call_class=["peptidase"])
```

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "organism_gene_count": 1973,
  "n_ontologies": 1,
  "by_ontology": {
    "merops": {
      "best_level": 0,
      "best_genome_coverage": 0.013684744044602128,
      "best_relevance_rank": 1,
      "n_levels": 2,
      "tree": null,
      "tree_code": null,
      "best_interpro_type": null
    }
  },
  "not_found": [],
  "not_matched": [],
  "total_matching": 2,
  "returned": 2,
  "truncated": false,
  "offset": 0,
  "filters_applied": {"call_class": ["peptidase"]},
  "trust_axes": {"merops": ["sources", "evidence", "evidence_score", ...]},
  "skipped_ontologies": [],
  "warnings": [],
  "results": [
    {
      "ontology_type": "merops",
      "level": 0,
      "relevance_rank": 1,
      "n_terms_with_genes": 4,
      "n_genes_at_level": 27,
      "genome_coverage": 0.013684744044602128,
      "min_genes_per_term": 5,
      "q1_genes_per_term": 6.5,
      "median_genes_per_term": 7.0,
      "q3_genes_per_term": 7.25,
      "max_genes_per_term": 8,
      "n_levels_in_ontology": 2,
      "best_effort_share": null
    },
    {
      "ontology_type": "merops",
      "level": 1,
      "relevance_rank": 2,
      "n_terms_with_genes": 1,
      "n_genes_at_level": 6,
      "genome_coverage": 0.0030410542321338066,
      "min_genes_per_term": 6,
      "q1_genes_per_term": 6.0,
      "median_genes_per_term": 6.0,
      "q3_genes_per_term": 6.0,
      "max_genes_per_term": 6,
      "n_levels_in_ontology": 2,
      "best_effort_share": null
    }
  ]
}
```

### Example 8: Opt out of informative-only filtering (browse all terms, including catch-alls)

```example-call
ontology_landscape(organism="MED4", informative_only=False)
```

*`ontology_landscape` defaults to `informative_only=True` (as do the two enrichment tools; `search_ontology` / `genes_by_ontology` / `gene_ontology_terms` default False) — the ranking surface for enrichment should reflect informative terms only. Pass `informative_only=False` for an unfiltered census, e.g. when triaging coverage gaps or comparing unfiltered vs filtered genome_coverage. Term counts and genome_coverage rise slightly (MED4 KEGG level 3: 30 KO terms; at KEGG level 2 the global / overview maps such as ko01100 are flagged and drop out under the default).*

### Example 9: Flat structural ontologies — PSORTb + SignalP have a single level 0

```example-call
ontology_landscape(organism="MED4", ontology=["subcellular_localization", "signal_peptide_type"])
```

*Flat ontologies contribute at most one row each (`level: 0`, `n_levels_in_ontology: 1`). Only categories with at least `min_gene_set_size` genes in the organism count towards `n_terms_with_genes`, so a small N here is expected.*

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "organism_gene_count": 1973,
  "n_ontologies": 2,
  "by_ontology": {
    "subcellular_localization": {
      "best_level": 0,
      "best_genome_coverage": 0.1875316776482514,
      "best_relevance_rank": 1,
      "n_levels": 1,
      "tree": null,
      "tree_code": null,
      "best_interpro_type": null
    },
    "signal_peptide_type": {
      "best_level": 0,
      "best_genome_coverage": 0.05423213380638622,
      "best_relevance_rank": 2,
      "n_levels": 1,
      "tree": null,
      "tree_code": null,
      "best_interpro_type": null
    }
  },
  "not_found": [],
  "not_matched": [],
  "total_matching": 2,
  "returned": 2,
  "truncated": false,
  "offset": 0,
  "...": "3 empty fields omitted (filters_applied, skipped_ontologies, warnings)",
  "trust_axes": {"subcellular_localization": [], "signal_peptide_type": []},
  "results": [
    {
      "ontology_type": "subcellular_localization",
      "level": 0,
      "relevance_rank": 1,
      "n_terms_with_genes": 4,
      "n_genes_at_level": 370,
      "genome_coverage": 0.1875316776482514,
      "min_genes_per_term": 6,
      "q1_genes_per_term": 9.0,
      "median_genes_per_term": 10.5,
      "q3_genes_per_term": 94.0,
      "max_genes_per_term": 343,
      "n_levels_in_ontology": 1,
      "best_effort_share": null
    },
    {
      "ontology_type": "signal_peptide_type",
      "level": 0,
      "relevance_rank": 2,
      "n_terms_with_genes": 2,
      "n_genes_at_level": 107,
      "genome_coverage": 0.05423213380638622,
      "min_genes_per_term": 15,
      "q1_genes_per_term": 34.25,
      "median_genes_per_term": 53.5,
      "q3_genes_per_term": 72.75,
      "max_genes_per_term": 92,
      "n_levels_in_ontology": 1,
      "best_effort_share": null
    }
  ]
}
```

### Example 10: Weight by experiments (coverage of quantified genes)

```
Step 1: list_experiments(organism="MED4", table_scope=["all_detected_genes"])
        -> collect experiment_ids

Step 2: ontology_landscape(
          organism="MED4",
          experiment_ids=[ids from Step 1],
        )
        -> rows ranked by median_exp_coverage x size_factor;
           min_exp_coverage and max_exp_coverage reveal per-experiment spread
```

## Chaining patterns

```
ontology_landscape -> pathway_enrichment(ontology=..., level=N) (it builds the gene sets itself; genes_by_ontology(level=N) only to inspect them)
list_experiments -> ontology_landscape(experiment_ids=...)
ontology_landscape(ontology='interpro', ...) -> pathway_enrichment(ontology='interpro', interpro_type=..., level=...) (interpro_type is required on interpro enrichment)
ontology_landscape(ontology='merops', call_class=['peptidase']) -> pathway_enrichment(ontology='merops', call_class=['peptidase'], ...) (genes_by_ontology with the same call_class to inspect the gene sets)
```

## Common mistakes

- Don't pick a level by term-size stats alone -- always check genome_coverage. An ontology may have appealing median term size at a level that covers only 18% of the genome.

- Flat ontologies (cog_category, ncbifam) can rank well and are valid enrichment surfaces but offer no level choice. For hierarchical drill-down, filter results to rows where n_levels_in_ontology > 1. Rows carry `level` only — the meaning of each level (`tc_class`, `tigr_mainrole`, ...) is documented per ontology at docs://ontologies/{key}; there is no `level_kind` column here.

- KEGG has ~40% orphan KOs lacking pathway membership. If L3 coverage is substantially higher than L0-L2 coverage, the gap is structural -- those genes have KO-level annotations only.

- For GO BP, best_effort_share is typically 30-80% at useful levels (L3-L5). This is normal GO-DAG geometry (min-path != max-path), not a data quality issue.

- Stats reflect only terms with min_gene_set_size <= genes <= max_gene_set_size (default 5-500). If you pass min_gene_set_size=1, coverage and term counts will be higher but include terms too small or large for meaningful enrichment.

```mistake
results[0]['rank']  # AttributeError
```

```correction
results[0]['relevance_rank']
```

- BRITE rows are always broken down per tree — each row carries `tree` / `tree_code`, and `by_ontology` keys them as `brite:<tree>` (never a pooled `brite` entry). `tree=` merely restricts the fan-out to one tree (e.g. `tree='transporters'`). Use `list_filter_values('brite_tree')` to discover available trees.

- Default surveys all 18 ontologies (`go_bp`, `go_mf`, `go_cc`, `ec`, `kegg`, `cog_category`, `cyanorak_role`, `tigr_role`, `pfam`, `brite`, `tcdb`, `cazy`, `subcellular_localization`, `signal_peptide_type`, `interpro`, `ncbifam`, `merops`, `kegg_module`). Pass `ontology=[...]` (str or list) to restrict the fan-out.

- `call_class` (merops-only) and `interpro_type` (interpro-only; scopes to one InterPro type instead of the per-type breakdown) narrow landscape term-size stats the same way they narrow `genes_by_ontology` / enrichment gene sets — pass them here first to check what a trust-filtered enrichment run will actually test.

- InterPro rows break down by `interpro_type` the same way BRITE rows break down by `tree` — without a specific `interpro_type`, `results` mixes all 8 InterPro types (HOMOLOGOUS_SUPERFAMILY, DOMAIN, FAMILY, REPEAT, CONSERVED_SITE, ACTIVE_SITE, BINDING_SITE, PTM), each carrying `interpro_type` per row (`by_ontology` still has a single `interpro` key).

- `kegg_module` rows break down by `module_type` the same way — one row per (level, `module_type`): `pathway` modules are routes, `signature` modules are marker sets. Pass `module_type='pathway'` to survey routes only; `level=3` is the module level (`docs://ontologies/kegg_module`).

- CAZy is a small ontology (6 classes, ~90 families; `docs://ontologies/cazy`). With default `min_gene_set_size=5`, only a handful of CAZy terms ever pass the filter — typically 1–2 rows per organism. This is expected, not a bug. Pass `min_gene_set_size=1` to see all CAZy classes/families.

- TCDB and CAZy use organism-scoped term-size stats just like the other ontologies. TCDB has 5 levels (`tc_class`...`tc_system`); its term sizes and coverage count gated edges only (`tcdb_gate` direct or annotated); CAZy has 2 (`cazy_class`, `cazy_family`).

```mistake
result['total_rows']  # KeyError
```

```correction
result['total_matching']
```

- Default `limit=15` returns the top-ranked rows; pass `limit=None` for every row, or an explicit integer to page — check the response envelope's `truncated` field to know whether more rows exist beyond what was returned.

- PSORTb / SignalP are flat (single `level=0`) — at most one `results` row and one `by_ontology` entry each. If only a few of their categories pass the default `min_gene_set_size=5` filter, the small `n_terms_with_genes` is expected (categories range from tens to tens of thousands of genes KG-wide; per organism it's much smaller).

- `relevance_rank` is the composite score (rank 1 = best): genome coverage times a size factor that peaks at a mid-sized median genes-per-term. Rank the rows against each other; the score is not a probability.

- `informative_only` defaults True here — pass False to survey the full term set, which rebaselines the coverage stats (docs://analysis/enrichment). `call_class` / `interpro_type` are part of the annotation-trust surface: see docs://analysis/annotation_evidence.

## Package import equivalent

```python
from multiomics_explorer import ontology_landscape

result = ontology_landscape(organism=...)
# returns dict with keys: organism_name, organism_gene_count, n_ontologies, by_ontology, not_found, not_matched, total_matching, returned, truncated, offset, filters_applied, trust_axes, skipped_ontologies, warnings, results
```

Use package import for bulk data extraction in scripts.
Use MCP for reasoning and interactive exploration.
