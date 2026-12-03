# list_filter_values

## What it does

Valid values for one closed vocabulary, with counts where the KG pivots them and descriptions where it stores them.

Use whenever a filter takes a controlled value you would otherwise guess; for organism names use `list_organisms`, for ontology terms `search_ontology`.
Filters: filter_type, ontology.
Returns: filter_type, description, total_entries, warnings; one row = (value, count, description, applies_to).
docs://tools/list_filter_values.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| filter_type | string ('gene_category', 'brite_tree', 'growth_phase', 'metric_type', 'value_kind', 'compartment', 'omics_type', 'evidence_source', 'evidence', 'sources', 'call_class', 'interpro_type', 'ncbifam_family_type', 'merops_catalytic_type', 'merops_family_class', 'best_hit_kind', 'pfam_support', 'tcdb_call', 'tcdb_gate', 'direction', 'trust_axes', 'link_kinds', 'cluster_type', 'treatment_type', 'background_factors', 'table_scope', 'detection_status', 'expression_status', 'partner_role', 'structure_kind', 'kegg_functional_category', 'kegg_brite_class', 'stereo_assignment', 'control_timing', 'kegg_module_status', 'module_type', 'data_caveats', 'fold_change_provenance', 'fold_change_type', 'low_signal_basis', 'low_signal_reason', 'assembly_level', 'assembly_status') | gene_category | Vocabulary to enumerate: gene / expression (incl. cluster_type, low_signal_reason), DerivedMetric, chemistry, experiment (partner_role, control_timing, data_caveats, fold_change_*, low_signal_basis), organism assembly_*, KEGG modules, trust. |
| ontology | string ('go_bp', 'go_mf', 'go_cc', 'ec', 'kegg', 'cog_category', 'cyanorak_role', 'tigr_role', 'pfam', 'brite', 'tcdb', 'cazy', 'subcellular_localization', 'signal_peptide_type', 'interpro', 'ncbifam', 'merops', 'kegg_module') \| None | None | Scope a trust filter_type (e.g. 'trust_axes') to one ontology key. Ignored on non-trust filter types. |

## Response format

### Envelope

```expected-keys
filter_type, description, total_entries, returned, truncated, warnings, results
```

- **filter_type** (string): The filter type returned (e.g. 'gene_category').
- **description** (string | None): Vocabulary-level description of the property behind this filter (ControlledVocabulary text; cluster_type and the trust types — first owner's text when a value spans several edge types). Emitted once here, not per row. None elsewhere.
- **total_entries** (int): Total distinct values for this filter.
- **returned** (int): Number of results returned.
- **truncated** (bool): True if total_entries > returned.
- **warnings** (list[string]): E.g. a notice that the KG has no vocabulary entry for this filter_type and values were derived from the graph (source='pivot').

### Per-result fields

| Field | Type | Description |
|---|---|---|
| value | string | Filter value (e.g. 'Photosynthesis', 'Transport', 'Unknown'). |
| count | int \| None (optional) | Items carrying this value — only on the pivoted / precomputed types (gene_category, brite_tree, growth_phase, metric_type, value_kind, compartment, omics_type, evidence_source). None on every vocabulary-backed type. |
| tree_code | string \| None (optional) | BRITE tree code (sparse: only for brite_tree filter, e.g. 'ko01000'). |
| source | string \| None (optional) | Provenance of this value (sparse: vocabulary-backed filter types only): 'vocabulary' (from ControlledVocabulary), 'config' (explorer-defined, e.g. trust_axes) or 'pivot' (derived from the graph, see envelope warnings). |
| applies_to | list[string] \| None (optional) | Edge/node type(s) this value is scoped to (sparse: vocabulary-backed filter types only), e.g. ['Gene_has_merops_family']. |
| description | string \| None (optional) | Meaning of THIS value (sparse: vocabulary-backed filter types only, from ControlledVocabulary.value_descriptions). Absent when the KG carries no per-value text (e.g. cluster_type, interpro_type). |

### Filter-type families

`filter_type` values fall into these families. Gene / expression:
`gene_category` (Gene.category, counts summed across organisms),
`brite_tree` (BRITE tree names + `tree_code`; count = terms, not
genes), `growth_phase` (timepoint-level culture state), `omics_type`
(the full canonical enum incl. METABOLOMICS), `cluster_type`
(ClusteringAnalysis.cluster_type from ControlledVocabulary, pivot
fallback + warning), `expression_status` (the `Changes_expression_of`
edge). Experiment: `table_scope`, `control_timing` (whether the
control arm was sampled at the treatment arm's time or growth state),
the DE-table curation `data_caveats` (known problems in the published
table), `fold_change_provenance` (what the KG did to it),
`fold_change_type` (scale of the source column) and
`low_signal_basis`, with its edge twin `low_signal_reason`
(`Changes_expression_of`),
`partner_role` (`Tests_coculture_with` edge; feeds
`list_experiments(coculture_role=...)`), and `treatment_type` /
`background_factors`, which span four labels (Experiment,
DerivedMetric, MetaboliteAssay, ClusteringAnalysis) — each row's
`applies_to` lists only the labels that carry that value.
DerivedMetric: `metric_type`, `value_kind` (`numeric` / `boolean` /
`categorical`), `compartment` (wet-lab fraction). Chemistry:
`evidence_source` (Metabolite.evidence_sources values),
`structure_kind`, `kegg_functional_category` (KEGG br08001) and
`kegg_brite_class` (the 7 other KEGG compound trees; no per-value
descriptions, tree codes in the envelope `description`) on Metabolite,
`detection_status` (the `Assay_quantifies_metabolite` edge) and
`stereo_assignment` (both metabolomics assay edges). KEGG modules:
`kegg_module_status` (the completeness bands on the
organism-to-module edge) and `module_type` (`pathway` / `signature`).
Organism: `assembly_level` (NCBI assembly completeness, `complete_genome`
down to `contig`) and `assembly_status` (RefSeq record status) on
OrganismTaxon; they feed `list_organisms(assembly_levels=[...])`.
Annotation-trust: `evidence`, `sources`, `call_class`,
`interpro_type`, `ncbifam_family_type`, `merops_catalytic_type`,
`merops_family_class`, `best_hit_kind`, `pfam_support` (MEROPS),
`tcdb_call`, `tcdb_gate` (`Gene_has_tcdb_family` edge) and `direction`
(TcdbFamily) read ControlledVocabulary (pivot fallback + warning
when the node is missing); `trust_axes` / `link_kinds` are
config-derived and accept `ontology=` to scope. See
docs://analysis/annotation_evidence.


## Few-shot examples

### Example 1: List gene categories

```example-call
list_filter_values(filter_type="gene_category")
```

```example-response
{
  "filter_type": "gene_category",
  "description": null,
  "total_entries": 26,
  "returned": 26,
  "truncated": false,
  "warnings": [],
  "results": [
    {"value": "Unknown", "count": 115163},
    {"value": "Stress response and adaptation", "count": 23297},
    {"value": "Coenzyme metabolism", "count": 21311},
    ...
  ]
}
```

### Example 2: List BRITE trees

```example-call
list_filter_values(filter_type="brite_tree")
```

```example-response
{
  "filter_type": "brite_tree",
  "description": null,
  "total_entries": 12,
  "returned": 12,
  "truncated": false,
  "warnings": [],
  "results": [
    {"value": "chaperones", "count": 27, "tree_code": "ko03110"},
    {"value": "defense", "count": 44, "tree_code": "ko02048"},
    {"value": "dna_replication", "count": 23, "tree_code": "ko03032"},
    ...
  ]
}
```

### Example 3: Find genes in a category

```
Step 1: list_filter_values(filter_type="gene_category")
        → extract value strings from results

Step 2: genes_by_function(search_text="photosystem", gene_categories=["Photosynthesis"])
        → get photosynthesis genes matching "photosystem"
```

### Example 4: Discover BRITE trees, then scope enrichment

```
Step 1: list_filter_values(filter_type="brite_tree")
        → discover available trees (e.g. "transporters", "enzymes")

Step 2: ontology_landscape(organism="MED4", ontology="brite", tree="transporters")
        → check coverage and pick level

Step 3: pathway_enrichment(organism="MED4", experiment_ids=[...], ontology="brite", tree="transporters", level=1)
        → run enrichment scoped to transporter categories
```

### Example 5: Discover available DerivedMetric tags

```example-call
list_filter_values(filter_type="metric_type")
```

```example-response
{
  "filter_type": "metric_type",
  "description": null,
  "total_entries": 63,
  "returned": 63,
  "truncated": false,
  "warnings": [],
  "results": [
    {"value": "sbp_nutrient_class", "count": 95},
    {"value": "sbp_predicted_substrate", "count": 95},
    {"value": "exoproteome_avg_pct_nsaf", "count": 10},
    ...
  ]
}
```

### Example 6: Enumerate DerivedMetric value kinds

```example-call
list_filter_values(filter_type="value_kind")
```

```example-response
{
  "filter_type": "value_kind",
  "description": null,
  "total_entries": 3,
  "returned": 3,
  "truncated": false,
  "warnings": [],
  "results": [
    {"value": "categorical", "count": 210},
    {"value": "numeric", "count": 58},
    {"value": "boolean", "count": 34}
  ]
}
```

### Example 7: List wet-lab compartments (for compartment filter)

```example-call
list_filter_values(filter_type="compartment")
```

```example-response
{
  "filter_type": "compartment",
  "description": null,
  "total_entries": 4,
  "returned": 4,
  "truncated": false,
  "warnings": [],
  "results": [
    {"value": "whole_cell", "count": 305},
    {"value": "exoproteome", "count": 19},
    {"value": "vesicle", "count": 13},
    ...
  ]
}
```

### Example 8: Enumerate omics types (for experiment / publication filtering)

```example-call
list_filter_values(filter_type="omics_type")
```

```example-response
{
  "filter_type": "omics_type",
  "description": null,
  "total_entries": 10,
  "returned": 10,
  "truncated": false,
  "warnings": [],
  "results": [
    {"value": "BIOINFORMATIC", "count": 102},
    {"value": "DNASEQ", "count": 1},
    {"value": "EXOPROTEOMICS", "count": 19},
    ...
  ]
}
```

### Example 9: Enumerate growth phases (timepoint-level culture state, for growth_phases filters)

```example-call
list_filter_values(filter_type="growth_phase")
```

```example-response
{
  "filter_type": "growth_phase",
  "description": null,
  "total_entries": 13,
  "returned": 13,
  "truncated": false,
  "warnings": [],
  "results": [
    {"value": "exponential", "count": 79},
    {"value": "darkness", "count": 34},
    {"value": "acute_stress", "count": 26},
    ...
  ]
}
```

### Example 10: Enumerate metabolite evidence sources

```example-call
list_filter_values(filter_type="evidence_source")
```

```example-response
{
  "filter_type": "evidence_source",
  "description": null,
  "total_entries": 4,
  "returned": 4,
  "truncated": false,
  "warnings": [],
  "results": [
    {"value": "metabolism", "count": 2285},
    {"value": "transport", "count": 1313},
    {"value": "go_transport", "count": 218},
    ...
  ]
}
```

### Example 11: Metabolite structure kinds (molecule vs class vs polymer, for list_metabolites(structure_kind=...))

```example-call
list_filter_values(filter_type="structure_kind")
```

```example-response
{
  "filter_type": "structure_kind",
  "description": "What kind of chemical structure this metabolite is.",
  "total_entries": 3,
  "returned": 3,
  "truncated": false,
  "warnings": [],
  "results": [
    {
      "value": "defined",
      "source": "vocabulary",
      "applies_to": ["Metabolite"],
      "description": "one concrete structure"
    },
    {
      "value": "generic",
      "source": "vocabulary",
      "applies_to": ["Metabolite"],
      "description": "a class or a structure with R groups; no single formula mass"
    },
    {
      "value": "polymer",
      "source": "vocabulary",
      "applies_to": ["Metabolite"],
      "description": "a repeat-unit polymer; formula is the repeat unit"
    }
  ]
}
```

### Example 12: KEGG functional categories (br08001, partial — for list_metabolites(kegg_functional_categories=...))

```example-call
list_filter_values(filter_type="kegg_functional_category")
```

```example-response
{
  "filter_type": "kegg_functional_category",
  "description": "Level-0 categories of KEGG compound BRITE br08001 (compounds with biological roles) that list thi...",
  "total_entries": 9,
  "returned": 9,
  "truncated": false,
  "warnings": [],
  "results": [
    {"value": "Antibiotics", "source": "vocabulary", "applies_to": ["Metabolite"]},
    {"value": "Carbohydrates", "source": "vocabulary", "applies_to": ["Metabolite"]},
    {"value": "Hormones and transmitters", "source": "vocabulary", "applies_to": ["Metabolite"]},
    ...
  ]
}
```

### Example 13: KEGG compound BRITE classes ('Tree: Class', tree codes in the envelope description)

```example-call
list_filter_values(filter_type="kegg_brite_class")
```

```example-response
{
  "filter_type": "kegg_brite_class",
  "description": "Top-level classes of the seven KEGG compound BRITE trees other than br08001 that contain this met...",
  "total_entries": 28,
  "returned": 28,
  "truncated": false,
  "warnings": [],
  "results": [
    {
      "value": "Bioactive peptides: Cardiovascular peptides",
      "source": "vocabulary",
      "applies_to": ["Metabolite"]
    },
    {"value": "Bioactive peptides: Neuropeptides", "source": "vocabulary", "applies_to": ["Metabolite"]},
    {
      "value": "Endocrine disrupting compounds: Pesticides and herbicides",
      "source": "vocabulary",
      "applies_to": ["Metabolite"]
    },
    ...
  ]
}
```

### Example 14: Stereo assignment on metabolomics edges (for the assay drill-downs' stereo_assignment filter)

```example-call
list_filter_values(filter_type="stereo_assignment")
```

```example-response
{
  "filter_type": "stereo_assignment",
  "description": "Whether the stereo form of the measured metabolite was stated by the paper or chosen by the KG.",
  "total_entries": 2,
  "returned": 2,
  "truncated": false,
  "warnings": [],
  "results": [
    {
      "value": "as_reported",
      "source": "vocabulary",
      "applies_to": ["Assay_flags_metabolite", "Assay_quantifies_metabolite"],
      "description": "the paper named the form, or the metabolite has no stereo variant other than anomers"
    },
    {
      "value": "dominant_form_assumed",
      "source": "vocabulary",
      "applies_to": ["Assay_flags_metabolite", "Assay_quantifies_metabolite"],
      "description": "the name in the paper gives no stereo form, but the metabolite node is one specific stereo form, ..."
    }
  ]
}
```

### Example 15: Enumerate the trust ladder (annotation-trust `evidence` axis)

```example-call
list_filter_values(filter_type="evidence")
```

```example-response
{
  "filter_type": "evidence",
  "description": "Inference strength on the shared ladder curated > signature > homology > family_inferred > domain...",
  "total_entries": 5,
  "returned": 5,
  "truncated": false,
  "warnings": [],
  "results": [
    {
      "value": "curated",
      "source": "vocabulary",
      "applies_to": [
        "Gene_involved_in_biological_process",
        "Gene_enables_molecular_function",
        "Gene_located_in_cellular_component",
        ...
      ],
      "description": "assigned by a human curator or a curated reference annotation (Cyanorak, NCBI); strongest rung"
    },
    {
      "value": "family_inferred",
      "source": "vocabulary",
      "applies_to": [
        "Gene_involved_in_biological_process",
        "Gene_enables_molecular_function",
        "Gene_located_in_cellular_component",
        ...
      ],
      "description": "transferred from an ortholog family or a single-function protein family (eggNOG orthology transfe..."
    },
    {
      "value": "domain_inferred",
      "source": "vocabulary",
      "applies_to": [
        "Gene_involved_in_biological_process",
        "Gene_enables_molecular_function",
        "Gene_located_in_cellular_component",
        ...
      ],
      "description": "transferred from a shared domain (InterPro DOMAIN entry); weakest rung, since a domain can occur ..."
    },
    ...
  ]
}
```

### Example 16: Discover which trust axes an ontology supports

```example-call
list_filter_values(filter_type="trust_axes", ontology="tcdb")
```

*TCDB's trust axes are `sources`, `evidence` and `tier`; it has no evidence score, so `min_evidence_score` raises on tcdb. The call-kind filter `tcdb_call` is listed under its own filter_type.*

```example-response
{
  "filter_type": "trust_axes",
  "description": null,
  "total_entries": 3,
  "returned": 3,
  "truncated": false,
  "warnings": [],
  "results": [
    {
      "value": "sources",
      "source": "config",
      "applies_to": ["tcdb"],
      "description": "Which pipelines asserted the annotation (membership list)."
    },
    {
      "value": "evidence",
      "source": "config",
      "applies_to": ["tcdb"],
      "description": "Strength ladder: curated > signature > homology > family_inferred > domain_inferred."
    },
    {
      "value": "tier",
      "source": "config",
      "applies_to": ["tcdb"],
      "description": "Confidence band 1..3. TCDB: consensus tier on diamond_tier edges, identity band on diamond_best_h..."
    }
  ]
}
```

### Example 17: Enumerate MEROPS call_class values

```example-call
list_filter_values(filter_type="call_class")
```

```example-response
{
  "filter_type": "call_class",
  "description": "Read-first verdict for one MEROPS candidate: inhibitor when the family is an I-family, nonpeptida...",
  "total_entries": 3,
  "returned": 3,
  "truncated": false,
  "warnings": [],
  "results": [
    {
      "value": "peptidase",
      "source": "vocabulary",
      "applies_to": ["Gene_has_merops_family"],
      "description": "best hit is a characterized or putative active peptidase; protease evidence"
    },
    {
      "value": "inhibitor",
      "source": "vocabulary",
      "applies_to": ["Gene_has_merops_family"],
      "description": "family is a MEROPS I-family; the product is a peptidase inhibitor, not a protease"
    },
    {
      "value": "nonpeptidase_homolog",
      "source": "vocabulary",
      "applies_to": ["Gene_has_merops_family"],
      "description": "best hit is a catalytically dead .9xx relative; fold evidence only, NOT protease evidence"
    }
  ]
}
```

### Example 18: Enumerate InterPro types (for the interpro_type facet/filter)

```example-call
list_filter_values(filter_type="interpro_type")
```

```example-response
{
  "filter_type": "interpro_type",
  "description": "InterPro entry class (FAMILY, DOMAIN, HOMOLOGOUS_SUPERFAMILY, CONSERVED_SITE, ACTIVE_SITE, REPEAT...",
  "total_entries": 8,
  "returned": 8,
  "truncated": false,
  "warnings": [],
  "results": [
    {"value": "FAMILY", "source": "vocabulary", "applies_to": ["InterproEntry"]},
    {"value": "DOMAIN", "source": "vocabulary", "applies_to": ["InterproEntry"]},
    {"value": "HOMOLOGOUS_SUPERFAMILY", "source": "vocabulary", "applies_to": ["InterproEntry"]},
    ...
  ]
}
```

### Example 19: Enumerate MEROPS / NCBIfam term-side categoricals

```example-call
list_filter_values(filter_type="merops_catalytic_type")
```

```example-response
{
  "filter_type": "merops_catalytic_type",
  "description": "Catalytic mechanism of a peptidase family, the MEROPS single-letter code spelled out (S = serine,...",
  "total_entries": 9,
  "returned": 9,
  "truncated": false,
  "warnings": [],
  "results": [
    {"value": "serine", "source": "vocabulary", "applies_to": ["MeropsFamily"]},
    {"value": "cysteine", "source": "vocabulary", "applies_to": ["MeropsFamily"]},
    {"value": "metallo", "source": "vocabulary", "applies_to": ["MeropsFamily"]},
    ...
  ]
}
```

### Example 20: Enumerate clustering-analysis types (for the cluster_type filter)

```example-call
list_filter_values(filter_type="cluster_type")
```

```example-response
{
  "filter_type": "cluster_type",
  "description": "What kind of gene grouping the analysis is: time_course, diel, condition_comparison, expression_b...",
  "total_entries": 6,
  "returned": 6,
  "truncated": false,
  "warnings": [],
  "results": [
    {"value": "time_course", "source": "vocabulary", "applies_to": ["ClusteringAnalysis"]},
    {"value": "diel", "source": "vocabulary", "applies_to": ["ClusteringAnalysis"]},
    {"value": "condition_comparison", "source": "vocabulary", "applies_to": ["ClusteringAnalysis"]},
    ...
  ]
}
```

### Example 21: Enumerate treatment types (spans Experiment, DerivedMetric, MetaboliteAssay, ClusteringAnalysis)

```example-call
list_filter_values(filter_type="treatment_type")
```

```example-response
{
  "filter_type": "treatment_type",
  "description": "The manipulated variable(s) of the experiment — nitrogen, phosphorus, iron, carbon, salt, light, ...",
  "total_entries": 22,
  "returned": 22,
  "truncated": false,
  "warnings": [],
  "results": [
    {
      "value": "carbon",
      "source": "vocabulary",
      "applies_to": ["ClusteringAnalysis", "DerivedMetric", "Experiment", ...]
    },
    {
      "value": "chemical",
      "source": "vocabulary",
      "applies_to": ["ClusteringAnalysis", "DerivedMetric", "Experiment", ...]
    },
    {
      "value": "coculture",
      "source": "vocabulary",
      "applies_to": ["ClusteringAnalysis", "DerivedMetric", "Experiment", ...]
    },
    ...
  ]
}
```

### Example 22: Coculture partner roles (edge vocabulary for list_experiments(coculture_role=...))

```example-call
list_filter_values(filter_type="partner_role")
```

### Example 23: DE-table caveats curated by the KG (for list_experiments(data_caveats=... / exclude_data_caveats=...))

```example-call
list_filter_values(filter_type="data_caveats")
```

*Each row's description says how the caveat changes the reading of the table; de_table_qc repeats the descriptions of the caveats in scope as caveat_descriptions.*

### Example 24: What the KG did to a published DE table (fold_change_provenance)

```example-call
list_filter_values(filter_type="fold_change_provenance")
```

### Example 25: Low-signal flags (experiment basis and edge reason)

```example-call
list_filter_values(filter_type="low_signal_reason")
```

*low_signal_reason is the edge-side twin of low_signal_basis (filter_type='low_signal_basis'): an edge carrying it has a fold change resting on too little signal to trust its size.*

## Chaining patterns

```
list_filter_values → genes_by_function(gene_categories=...)
list_filter_values(filter_type='cluster_type') → list_clustering_analyses(cluster_type=...) / gene_clusters_by_gene(cluster_type=...)
list_filter_values('brite_tree') → ontology_landscape(tree=...) → pathway_enrichment(tree=...)
list_filter_values(filter_type='metric_type') → list_derived_metrics(metric_types=[...]) → genes_by_{kind}_metric
list_filter_values(filter_type='compartment') → list_experiments(compartment=...) / list_organisms(compartment=...) / list_publications(compartment=...)
list_filter_values(filter_type='evidence_source') → list_metabolites(evidence_sources=[...]) for slicing by evidence type.
list_filter_values(filter_type='structure_kind' / 'kegg_functional_category' / 'kegg_brite_class') → list_metabolites(structure_kind=[...] / kegg_functional_categories=[...] / kegg_brite_classes=[...]) — the KEGG values are partial, curated lists (docs://analysis/metabolites)
list_filter_values(filter_type='stereo_assignment') → metabolites_by_quantifies_assay / metabolites_by_flags_assay / assays_by_metabolite(stereo_assignment=[...])
list_filter_values(filter_type='omics_type') → list_experiments(omics_type=...) for filtering by experiment type.
list_filter_values(filter_type='trust_axes', ontology=...) → genes_by_ontology / gene_ontology_terms / pathway_enrichment / cluster_enrichment(sources=..., evidence=..., max_tier=..., min_evidence_score=..., call_class=...) — see docs://analysis/annotation_evidence for the full per-ontology profile.
list_filter_values(filter_type='interpro_type') → genes_by_ontology(ontology='interpro', ...) / search_ontology(ontology='interpro', interpro_type=...) / pathway_enrichment(ontology='interpro', interpro_type=...).
list_filter_values(filter_type='call_class') → genes_by_ontology(ontology='merops', call_class=[...]).
list_filter_values(filter_type='treatment_type') → list_experiments(treatment_type=[...]) / list_derived_metrics(treatment_type=[...]) / list_metabolite_assays(treatment_type=[...]) / list_clustering_analyses(treatment_type=[...]); same routing for filter_type='background_factors'.
list_filter_values(filter_type='growth_phase') → list_experiments(growth_phases=[...]) / list_derived_metrics(growth_phases=[...]) / differential_expression_by_gene(growth_phases=[...])
list_filter_values(filter_type='partner_role') → list_experiments(coculture_role=...) to separate coculture-vs-axenic (treatment) partners from background partners
list_filter_values(filter_type='table_scope') → list_experiments(table_scope=[...]) to keep only experiments whose DE table reports every detected gene
list_filter_values(filter_type='data_caveats') → list_experiments(exclude_data_caveats=[...]) to drop caveated DE tables, or list_experiments(data_caveats=[...]) to inspect them; filter_type='fold_change_provenance' → list_experiments(fold_change_provenance=[...])
list_filter_values(filter_type='low_signal_reason') → differential_expression_by_gene / differential_expression_by_ortholog / gene_response_profile(exclude_low_signal=True)
list_filter_values(filter_type='control_timing') → list_experiments(control_timing=[...]) to find experiments whose control was sampled at another time, then read their design_notes
list_filter_values(filter_type='value_kind') → list_derived_metrics(value_kind=...) / list_metabolite_assays(value_kind=...) → the matching genes_by_{kind}_metric or metabolites_by_{quantifies,flags}_assay drill-down
list_filter_values(filter_type='kegg_module_status') → kegg_module_completeness(status=[...]); filter_type='module_type' → kegg_module_completeness / genes_by_ontology / pathway_enrichment(module_type=...)
list_filter_values(filter_type='assembly_level') → list_organisms(assembly_levels=['complete_genome']) to restrict a presence / absence comparison to closed genomes
list_filter_values(filter_type='evidence_source') → pick 'go_transport' → list_metabolites(evidence_sources=['go_transport']) or genes_by_metabolite(evidence_sources=['go_transport'])
```

## Common mistakes

- Use filter_type='metric_type' to discover DerivedMetric tags before passing them to genes_by_{kind}_metric or list_derived_metrics. filter_type='value_kind' enumerates {numeric, boolean, categorical}. filter_type='compartment' enumerates wet-lab fractions (whole_cell, vesicle, exoproteome, ...).

- count is summed across all organisms — a category with count=770 may cover genes in 10+ organisms

- `count` is None on every ControlledVocabulary-backed row: the trust filter types (`evidence`, `sources`, `call_class`, `interpro_type`, ...), the experiment types (`treatment_type`, `background_factors`, `table_scope`, `control_timing`, `partner_role`, `data_caveats`, `fold_change_provenance`, `fold_change_type`, `low_signal_basis`, `low_signal_reason`), the chemistry types (`structure_kind`, `kegg_*`, `detection_status`, `stereo_assignment`), the organism types (`assembly_level`, `assembly_status`), `expression_status` and `cluster_type`. Only the pivoted / precomputed types (`gene_category`, `brite_tree`, `growth_phase`, `metric_type`, `value_kind`, `compartment`, `omics_type`, `evidence_source`) carry a count. Read `applies_to` / `description` on the count-less rows instead.

- treatment_type and background_factors are closed vocabularies on four labels (Experiment, DerivedMetric, MetaboliteAssay, ClusteringAnalysis) — read them here rather than from the by_treatment_type / by_background_factors rollups of list_experiments(summary=True); an unknown value passed to a filter returns 0 rows with a warning listing the valid values, not an error.

- For brite_tree: count is the number of ontology terms in the tree, not genes. Use ontology_landscape to check gene coverage.

```mistake
list_filter_values(category='Photosynthesis')  # no such param
```

```correction
list_filter_values(filter_type='gene_category')  # then pass value to genes_by_function
```

- growth_phase is a timepoint-level condition describing the culture's physiological state at sampling — NOT a gene-specific property

- Trust-related filter_type values (`evidence`, `sources`, `call_class`, `interpro_type`, `ncbifam_family_type`, `merops_catalytic_type`, `merops_family_class`, `best_hit_kind`, `pfam_support`, `tcdb_call`, `tcdb_gate`, `direction`) are read from the KG's ControlledVocabulary nodes (or a live pivot-query fallback, flagged via `source: "pivot"` and a warning, if that node is missing). They are never hard-coded — a KG rebuild that adds a new value shows up here automatically.

- `cluster_type` follows the same vocabulary-or-pivot rule (ControlledVocabulary for ClusteringAnalysis.cluster_type; six values). The value lists quoted in the `cluster_type` parameter descriptions of list_clustering_analyses / gene_clusters_by_gene are documentation only — this call is the live source, and a `warn` from kg_release_info on the vocabulary hash is the cue to prefer it over any quoted list.

- Two `description` fields, two scopes: the envelope `description` is the property's vocabulary text (what `evidence` / `call_class` / `cluster_type` means as a whole), emitted once; a row's `description` is the meaning of that one value. Rows without per-value text simply omit the key — read the envelope, don't treat the absence as a missing vocabulary.

- `kegg_functional_category` and `kegg_brite_class` list KEGG's curated classes, which cover only a minority of metabolites — a metabolite outside every value is unlisted, not classified as 'none'. The `"not classified"` entry in list_metabolites' `by_kegg_*` rollups is an envelope label, not a value here, and the filters reject it. `kegg_brite_class` rows carry no per-value `description` (the values contain ': '); the envelope `description` names each tree's code.

- `trust_axes` and `link_kinds` are config-derived (not KG-vocabulary reads) — they answer 'which filter params work on this ontology', not 'what values exist'. Pass `ontology=...` to scope either to one ontology; omit it to see all.

```mistake
genes_by_ontology(ontology='go_bp', call_class=['peptidase'])  # go_bp has no call_class axis
```

```correction
list_filter_values(filter_type='trust_axes', ontology='go_bp')  # check axes first — go_bp supports sources/evidence/evidence_score only
```

- `filter_type='evidence_source'` lists the values stored on `Metabolite.evidence_sources`, which include `go_transport` (a GO transport term names the compound). The tool-level `evidence_sources` parameter of `genes_by_metabolite` / `metabolites_by_gene` accepts `metabolism`, `transport` and `go_transport` (not `metabolomics`), while `list_metabolites` also accepts `metabolomics`. Read the tool page before reusing a value.

## Package import equivalent

```python
from multiomics_explorer import list_filter_values

result = list_filter_values()
# returns dict with keys: filter_type, description, total_entries, returned, truncated, warnings, results
```

Use package import for bulk data extraction in scripts.
Use MCP for reasoning and interactive exploration.
