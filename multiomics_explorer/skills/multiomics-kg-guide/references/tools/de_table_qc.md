# de_table_qc

## What it does

Check DE tables against ONE organism's target genes: per experiment × time point, caveats, table stats, targets reported, meaning of a missing gene, paralog hints. No values.

Use before reading DE values. Routing: pick experiment_ids, then differential_expression_by_gene or pathway_enrichment; caveats: list_filter_values('data_caveats').
Filters: locus_tags, organism, experiment_ids, omics_type, table_scope, publication / condition filters.
Returns: by_target, by_data_caveat, caveat_descriptions, targets_never_reported, not_matched.
docs://tools/de_table_qc; docs://analysis/expression

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| locus_tags | list[string] | — | Target genes to check the DE tables against (locus tags of ONE organism, e.g. ['PMM0815', 'PMM1396']). Only presence is reported, never values. |
| organism | string \| None | None | Organism, optional: inferred from locus_tags, which must share one organism (a mixed batch raises). When given it must resolve to ONE organism ('MED4'); a tag from another organism raises. |
| experiment_ids | list[string] \| None | None | Check only these experiments. Default: all DE experiments of the targets' organism. Unknown ids go to not_found_experiments; ids of another organism or of non-DE experiments go to not_matched_experiments. |
| treatment_type | list[string] \| None | None | Keep experiments with any of these treatment_type values. Values: list_filter_values('treatment_type'). |
| background_factors | list[string] \| None | None | Keep experiments with any of these background_factors. Values: list_filter_values('background_factors'). |
| omics_type | list[string] \| None | None | Keep experiments whose omics_type is in this list. Values: list_filter_values('omics_type'). |
| table_scope | list[string] \| None | None | Restrict to these table scopes (e.g. ['all_detected_genes']). Valid values: list_filter_values(filter_type='table_scope'). |
| publication_dois | list[string] \| None | None | Restrict to these publication DOIs. |
| summary | bool | False | True = envelope breakdowns only, no rows — the cheap first call. |
| verbose | bool | False | True adds the fields listed under verbose_fields on this tool's full page, docs://tools/{tool}/full. |
| limit | int | 50 | Max rows returned (paging). |
| offset | int | 0 | Rows to skip (paging). |

**Discovery:** use `list_filter_values` for valid filter values, `list_organisms` for valid organism names.

## Example

### Check every MED4 DE table against a set of hli target genes (envelope only)

```python
de_table_qc(locus_tags=["PMM0815", "PMM1396", "PMM1404", "PMM0817", "PMM1384", "PMM0958"], summary=True)
```

## Response sketch

```expected-keys
organism_name, total_matching, experiment_count, targets_found, by_data_caveat, by_fold_change_provenance, by_table_scope, by_omics_type, by_absent_gene_means, unreviewed_experiment_count, caveat_descriptions, provenance_descriptions, by_target, targets_never_reported, not_found, not_matched, not_found_experiments, not_matched_experiments, warnings, returned, truncated, offset, results
```

Result row: `experiment_id, experiment_name, publication_doi, omics_type, table_scope, treatment_type, timepoint, timepoint_order, timepoint_hours, data_caveats, fold_change_provenance, fold_change_type, …`

## Common mistakes

```mistake
Treating `targets_reported` as a neutral presence count on every table.
```

```correction
In a table that lists only significant genes (`table_scope` = `significant_only`), a target is reported exactly when it is significant, so `targets_reported` there is the number of significant targets. A stricter, blind analysis can skip the per-target fields for those tables and read only the table-level ones.
```

```mistake
Reading a target missing from a table as 'not changed'.
```

```correction
Absence means a different thing per table — read `absent_gene_means` on the row: not detected, not on the array, below the paper's cutoff, or outside a published gene subset. Only `all_detected_genes` tables can say a gene was measured and did not change. Per-value meanings: docs://analysis/expression.
```

```mistake
Reading `low_signal_count` = None as zero low-signal genes.
```

```correction
None means the table was not assessed for low signal (the experiment has no `low_signal_basis`); 0 means it was assessed and no gene was flagged. The same holds for `targets_low_signal` and `by_target[].tables_low_signal`.
```

## Chaining patterns

- genes_by_function / resolve_gene / genes_by_homolog_group → de_table_qc(locus_tags=[...]) → differential_expression_by_gene(experiment_ids=[...]) — check the tables before reading any value
- de_table_qc → pathway_enrichment(experiment_ids=[...]) — enrich only over the tables you kept
- list_experiments → de_table_qc(locus_tags=[...], experiment_ids=[...]) when the experiments are already chosen
- de_table_qc (caveat names) → list_filter_values(filter_type='data_caveats') for every caveat's meaning, including those not in scope
- de_table_qc (provenance values) → list_filter_values(filter_type='fold_change_provenance') for every provenance value's meaning, including those not in scope
- de_table_qc (experiments kept) → list_derived_metrics(experiment_ids=[...]) — evidence beyond the DE tables on the same experiments (e.g. periodicity or rhythmicity calls), read with genes_by_{boolean,numeric,categorical}_metric
- gene_homologs → de_table_qc once per strain — orthologs of the targets in each organism, then one check per organism
- See docs://analysis/expression for how caveats, table statistics, absent_gene_means and paralog hints combine

Full reference (all examples, full response format, verbose fields): `docs://tools/de_table_qc/full`
