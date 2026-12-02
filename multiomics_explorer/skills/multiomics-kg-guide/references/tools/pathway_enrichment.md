# pathway_enrichment

## What it does

Over-representation analysis (Fisher + BH) over DE gene sets in ONE organism — one test per experiment × timepoint × direction × term.

Use when the gene sets come from DE, after an `ontology_landscape` pre-flight; a clustering analysis is `cluster_enrichment`, a custom list Python `fisher_ora`.
Filters: experiment_ids, organism, ontology, level / term_ids, tree, direction, background, gene-set size, trust filters.
Returns: n_significant, by_experiment, by_direction, cluster_summary, top_pathways_by_padj; one row = one (cluster, term) test.
docs://tools/pathway_enrichment; summary=True first.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| organism | string | — | Organism, matched by name (exact first, then whole words, then partial) on preferred_name / synonyms ('MED4'). Must resolve to ONE organism — an ambiguous match (e.g. a genus word) raises; see list_organisms. |
| experiment_ids | list[string] | — | Experiments to pull DE from. Get IDs from list_experiments. |
| ontology | string ('go_bp', 'go_mf', 'go_cc', 'ec', 'kegg', 'cog_category', 'cyanorak_role', 'tigr_role', 'pfam', 'brite', 'tcdb', 'cazy', 'subcellular_localization', 'signal_peptide_type', 'interpro', 'ncbifam', 'merops', 'kegg_module') | — | Ontology for pathway definitions. Run ontology_landscape first to rank by relevance. |
| tree | string \| None | None | BRITE tree name filter (e.g. 'transporters'). REQUIRED when ontology='brite' (12 trees; see list_filter_values(filter_type='brite_tree')) — a tree-less BRITE run raises, since it would mix taxonomy and function terms. Invalid for any other ontology. See docs://guide/conventions for the BRITE-tree scoping rule. |
| level | int \| None | None | Hierarchy level (0 = root). At least one of `level` or `term_ids` required. See docs://guide/conventions. |
| term_ids | list[string] \| None | None | Specific term IDs to test. Combines with level to scope rollup. Bare ids are accepted (e.g. 'ko00910', 'GO:0006979') and coerced to canonical (see `term_validation.resolved_aliases`). |
| direction | string ('up', 'down', 'both') | both | DE direction(s) to include in gene_sets. |
| significant_only | bool | True | If true, only significant DE rows count as foreground. |
| background | string \| list[string] | auto | 'auto' (default: a full table's listed genes, else the genome), 'table_scope' (the table's rows), 'organism', 'annotated' (auto genes with >=1 edge in this ontology), or a locus_tag list. See docs://analysis/enrichment. |
| p_adjust_across | string ('terms', 'tables') | terms | BH family: 'terms' (default; all terms within one table × timepoint × direction) or 'tables' (one term across every table × timepoint × direction in this call). See docs://analysis/enrichment. |
| min_gene_set_size | int | 5 | Per-cluster M filter: drop pathways with fewer members in the background. |
| max_gene_set_size | int \| None | 500 | Per-cluster M filter upper bound. None disables. |
| pvalue_cutoff | float | 0.05 | Significance threshold for `p_adjust`. |
| include_nonsignificant | bool | False | Include rows with `p_adjust >= pvalue_cutoff`. Default False — only significant rows are returned, and `total_matching` counts just that pageable subset (== `n_significant`); pass True to page through every tested row, in which case `total_matching` covers all of them. `n_significant` itself is unaffected either way. |
| timepoint_filter | list[string] \| None | None | Restrict to these timepoint labels. Useful for 10+ timepoint experiments. |
| growth_phases | list[string] \| None | None | Keep timepoints whose growth_phase is in this list. Values: list_filter_values('growth_phase'). |
| summary | bool | False | True = envelope breakdowns only, no rows — the cheap first call. |
| limit | int | 25 | Max rows returned (paging). |
| offset | int | 0 | Rows to skip (paging). |
| informative_only | bool | True | True drops terms the KG flags uninformative (roots, catch-alls). |
| sources | list[string] \| None | None | Keep rows whose edge sources[] contains any of these values. Valid on the 15 functional-edge ontologies (all but PSORTb/SignalP; brite shares kegg's edge). See list_filter_values('sources'). |
| evidence | list[string] \| None | None | Keep rows whose compact evidence-ladder value is in this list. Valid on the 15 functional-edge ontologies (all but PSORTb/SignalP; brite shares kegg's edge). See docs://analysis/annotation_evidence. |
| max_tier | int \| None | None | Keep rows with tier <= this OR tier null (1-3; e.g. TCDB eggnog). tcdb, merops only. TCDB: consensus tier on diamond_tier, identity band on diamond_best_hit; gated rows are never tier 3. Never compare tiers across kinds or ontologies. |
| min_evidence_score | float \| None | None | Keep rows with edge evidence_score >= this cutoff (0-1; the only native-scalar cutoff allowed). Valid on go_bp/mf/cc, ec, pfam, cazy, merops; TCDB carries no evidence_score (raises). |
| call_class | list[string ('peptidase', 'inhibitor', 'nonpeptidase_homolog')] \| None | None | MEROPS peptidase-call filter: keep rows whose call_class is in this list. Merops only; unfiltered mixes in catalytically-dead nonpeptidase_homolog rows. |
| tcdb_call | list[string] \| None | None | TCDB only: keep edges whose tcdb_call is in this list, applied before the representative edge is picked, so an ancestor-term row reports a surviving call kind. Values: list_filter_values('tcdb_call'). |
| interpro_type | string ('FAMILY', 'DOMAIN', 'HOMOLOGOUS_SUPERFAMILY', 'REPEAT', 'CONSERVED_SITE', 'ACTIVE_SITE', 'BINDING_SITE', 'PTM') \| None | None | Restrict to this InterPro entry type (e.g. 'DOMAIN', 'FAMILY'). InterPro only; required on interpro enrichment/landscape strata - ranking across mixed entry types is not meaningful. |
| module_type | string ('pathway', 'signature') \| None | None | KEGG module type (kegg_module only): 'pathway' = routes, 'signature' = marker sets such as drug resistance. Default both. |

**Discovery:** use `list_organisms` for valid organism names.

## Example

### Single experiment, default direction=both

```python
pathway_enrichment(organism="MED4", experiment_ids=["10.1101/2025.11.24.690089_growth_state_pro99lown_nutrient_starvation_med4_rnaseq_axenic"], ontology="cyanorak_role", level=1)
```

## Response sketch

```expected-keys
organism_name, ontology, level, total_matching, returned, truncated, offset, n_significant, by_experiment, by_direction, by_omics_type, by_background_mode, cluster_summary, top_clusters_by_min_padj, top_pathways_by_padj, not_found, not_matched, warnings, no_expression, not_found_experiments, term_validation, clusters_skipped, enrichment_params, filters_applied, trust_axes, background_filtered, interpro_type, module_type, results
```

Result row: `cluster, experiment_id, name, timepoint, timepoint_hours, timepoint_order, direction, omics_type, table_scope, background_mode, treatment_type, background_factors, …`

## Common mistakes

- pathway_enrichment is DE-anchored (needs `experiment_ids`); for a clustering analysis use `cluster_enrichment(analysis_id=...)`, for your own gene sets against DE tables use `gene_set_enrichment(gene_sets=...)`; for ortholog groups / other custom lists use the Python `fisher_ora` primitive.

Chaining patterns: see `docs://tools/pathway_enrichment/full`.

Full reference (all examples, full response format, verbose fields): `docs://tools/pathway_enrichment/full`
