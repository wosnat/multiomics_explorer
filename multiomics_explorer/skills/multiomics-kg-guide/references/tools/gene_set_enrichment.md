# gene_set_enrichment

## What it does

Test your own gene sets for over-representation (Fisher + BH) among DE genes in ONE organism, per experiment × time point × direction × set.

Use for sets you supply (a paper list, `genes_by_ontology`, `genes_in_cluster`); KG terms are `pathway_enrichment`. Pick experiment_ids via `de_table_qc` first.
Filters: experiment_ids, gene_sets, direction, background, set size, timepoint_filter.
Returns: n_significant, by_experiment, by_background_mode, not_found_genes, empty_gene_sets; one row = one test.
docs://tools/gene_set_enrichment; docs://analysis/enrichment; summary=True first.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| organism | string | — | Organism, matched by name (exact first, then whole words, then partial) on preferred_name / synonyms ('MED4'). Must resolve to ONE organism — an ambiguous match (e.g. a genus word) raises; see list_organisms. |
| experiment_ids | list[string] | — | Experiments to pull DE from. Get IDs from list_experiments or de_table_qc. |
| gene_sets | object | — | Your gene sets to test, {set_name: [locus_tags]} (>= 1 set, unique non-empty names). Tags unknown to the KG land in not_found_genes; a tag from another organism raises; a set left empty is listed in empty_gene_sets. |
| direction | string ('up', 'down', 'both') | both | DE direction(s) to test as foreground. |
| significant_only | bool | True | If true, only significant DE rows count as foreground. |
| background | string \| list[string] | auto | 'auto' (default: a full table's listed genes, else the genome), 'table_scope' (the table's rows), 'organism', or a locus_tag list. See docs://analysis/enrichment. |
| p_adjust_across | string ('tables', 'terms') | tables | BH family: 'tables' (default; one set across every table × time point × direction in this call) or 'terms' (all sets within one table × time point × direction). See docs://analysis/enrichment. |
| min_gene_set_size | int | 1 | Skip a set with fewer than this many members in a test's background (per table × time point × direction). |
| max_gene_set_size | int \| None | None | Upper bound on the same count. None disables. |
| pvalue_cutoff | float | 0.05 | Significance threshold for `p_adjust`. |
| include_nonsignificant | bool | False | Include rows with `p_adjust >= pvalue_cutoff`. Default False — only significant rows are returned and `total_matching` == `n_significant`; pass True to page through every tested row. |
| timepoint_filter | list[string] \| None | None | Restrict to these time point labels. Useful for 10+ time point experiments. |
| growth_phases | list[string] \| None | None | Keep rows with ≥1 time point whose growth_phase is in this list. Values: list_filter_values('growth_phase'). |
| summary | bool | False | True = envelope breakdowns only, no rows — the cheap first call. |
| limit | int | 25 | Max rows returned (paging). |
| offset | int | 0 | Rows to skip (paging). |

**Discovery:** use `list_organisms` for valid organism names.

## Example

### Two named sets over a filtered table and a full table, BH across tables

```python
gene_set_enrichment(organism="MED4", experiment_ids=["10.1128/JB.01097-06_light_stress_high_white_light_55_med4_microarray", "10.64898/2026.04.15.718746_extended_light_med4"], gene_sets={"hli": ["PMM0064", "PMM0093", "PMM0471", "PMM0689", "PMM0690", "PMM0815", "PMM0816", "PMM0817", "PMM0818", "PMM1118", "PMM1128", "PMM1135", "PMM1317", "PMM1384", "PMM1385", "PMM1390", "PMM1396", "PMM1397", "PMM1398", "PMM1399", "PMM1404", "PMM1482"], "photosystem_II": ["PMM0223", "PMM0228", "PMM0315", "PMM1157", "PMM1158"]}, p_adjust_across="tables")
```

## Response sketch

```expected-keys
organism_name, total_matching, returned, truncated, offset, n_significant, by_experiment, by_direction, by_omics_type, by_background_mode, cluster_summary, top_clusters_by_min_padj, top_pathways_by_padj, not_found, not_matched, warnings, no_expression, not_found_experiments, not_found_genes, empty_gene_sets, clusters_skipped, enrichment_params, results
```

Result row: `cluster, experiment_id, name, timepoint, timepoint_hours, timepoint_order, direction, omics_type, table_scope, background_mode, treatment_type, background_factors, …`

## Common mistakes

- Under `p_adjust_across='terms'` BH runs over the sets tested against one table × time point × direction. With 2–3 sets that is nearly no correction, which is why the default here is `'tables'`: each set is corrected across every table × time point × direction in the call.

- Under `p_adjust_across='tables'` the correction family is the tables and time points of this call, so adding or dropping experiments changes `p_adjust`. Compare runs only when they passed the same `experiment_ids` (both are echoed in `enrichment_params`).

- Every set's locus tags must belong to `organism`. Tags unknown to the KG are listed per set in `not_found_genes` and dropped; any tag from another organism raises (one call per organism). A set left with no genes is listed in `empty_gene_sets`, not tested, and named in `warnings`.

## Chaining patterns

- list_experiments / de_table_qc → gene_set_enrichment(experiment_ids=[<kept tables>]) → differential_expression_by_gene(locus_tags=[<overlap genes>], experiment_ids=[...]) — pick the DE tables first, test the sets, then read the values behind a hit
- genes_by_ontology / genes_by_homolog_group / genes_in_cluster → gene_set_enrichment(gene_sets={name: [locus_tags]}) — any locus-tag list can be a set (a paper's list too)
- Same DE inputs, backgrounds, Fisher test, rows and envelope as pathway_enrichment; only the tested sets differ (yours instead of ontology terms). See `docs://analysis/enrichment`.

Full reference (all examples, full response format, verbose fields): `docs://tools/gene_set_enrichment/full`
