# genes_by_boolean_metric

## What it does

Boolean DerivedMetric edges — one row per gene × DM × edge value; cross-organism.

Use for flag membership after `list_derived_metrics`; values `genes_by_numeric_metric`, labels `genes_by_categorical_metric`.
Filters: derived_metric_ids XOR metric_types, organism, locus_tags, flag_value, plus the publication / experiment / condition filters.
Returns: by_value, by_metric (vs full-DM, incl. dm_false_count), by_organism, not_found_ids, not_found_metric_types, not_matched_ids, not_matched_metric_types; one row = one edge.
docs://tools/genes_by_boolean_metric; summary=True first.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| derived_metric_ids | list[string] \| None | None | Boolean DerivedMetric IDs — pins one DM when a metric_type spans organisms / papers (find via `list_derived_metrics(value_kind='boolean')`). Exclusive with metric_types; a different-kind id lands in not_matched_ids with a warning. |
| metric_types | list[string] \| None | None | Boolean metric-type tags (e.g. ['vesicle_proteome_member']). Unions every DM with the tag, then applies the scoping filters; pin one DM with derived_metric_ids. Exclusive with derived_metric_ids. |
| organism | string \| None | None | Organism, matched by name (exact first, then whole words, then partial) on preferred_name / synonyms ('MED4'); a genus word matches every strain. See list_organisms. |
| locus_tags | list[string] \| None | None | Restrict rows to these genes (e.g. DE hits from `differential_expression_by_gene`); genes with no edge for the selected DM produce no row (see total_genes). |
| experiment_ids | list[string] \| None | None | Scope to DMs from one or more experiments. |
| publication_dois | list[string] \| None | None | Restrict to these publication DOIs. |
| compartment | string \| None | None | Keep rows in this compartment. Values: list_filter_values('compartment'). |
| treatment_type | list[string] \| None | None | Keep experiments with any of these treatment_type values. Values: list_filter_values('treatment_type'). |
| background_factors | list[string] \| None | None | Keep experiments with any of these background_factors. Values: list_filter_values('background_factors'). |
| growth_phases | list[string] \| None | None | Keep rows with ≥1 time point whose growth_phase is in this list. Values: list_filter_values('growth_phase'). |
| flag_value | bool \| None | None | True keeps 'flagged' edges; False keeps 'not_flagged' (tested-absent) edges, which only some DMs store — positive-only DMs return 0 rows. Check `by_metric[*].dm_false_count` before reading absence. |
| summary | bool | False | True = envelope breakdowns only, no rows — the cheap first call. |
| verbose | bool | False | True adds the fields listed under verbose_fields on this tool's full page, docs://tools/{tool}/full. |
| limit | int | 25 | Max rows returned (paging). |
| offset | int | 0 | Rows to skip (paging). |

**Discovery:** use `list_filter_values` for valid filter values, `list_organisms` for valid organism names.

## Example

### Vesicle proteome cross-organism — same metric_type spans two strains

```python
genes_by_boolean_metric(metric_types=['vesicle_proteome_member'])
```

## Response sketch

```expected-keys
total_matching, total_derived_metrics, total_genes, by_organism, by_compartment, by_publication, by_experiment, by_value, top_categories, by_metric, genes_per_metric_max, genes_per_metric_median, not_found_ids, not_matched_ids, not_found_metric_types, not_matched_metric_types, not_matched_organism, excluded_derived_metrics, warnings, returned, offset, truncated, results
```

Result row: `locus_tag, gene_name, product, gene_category, derived_metric_id, value`

## Common mistakes

- Two storage conventions coexist. Some boolean DMs store `not_flagged` edges, so `flag_value=False` returns tested-absent rows there; the rest are positive-only and return 0 rows for `flag_value=False`. Read `by_metric[*].dm_false_count` (full DM; 0 on positive-only DMs) before reading an absent gene as "not flagged" rather than "not assessed". Contrast `metabolites_by_flags_assay`, whose edges always store both states.

```mistake
genes_by_boolean_metric(derived_metric_ids=['derived_metric:...:damping_ratio'])
```

```correction
genes_by_boolean_metric(metric_types=['vesicle_proteome_member'])
```

- See `docs://analysis/derived_metrics` for the DM family overview. Note: `flag_value=False` returns rows only on DMs that store `not_flagged` edges (`dm_false_count > 0`); metabolomics `metabolites_by_flags_assay` always stores both states.

## Chaining patterns

- list_derived_metrics(value_kind='boolean') → genes_by_boolean_metric(metric_types=[...]) → gene_overview / genes_by_function
- differential_expression_by_gene → top hits → genes_by_boolean_metric(metric_types=[...], locus_tags=hits)
- genes_by_boolean_metric (no organism filter) → split via envelope by_organism for cross-strain comparison

Full reference (all examples, full response format, verbose fields): `docs://tools/genes_by_boolean_metric/full`
