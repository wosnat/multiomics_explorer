# gene_response_profile

## What it does

Cross-experiment rollup for ONE organism (inferred from locus_tags) — one row per gene, responses per treatment, experiment or time point, broadest first.

Use to see which treatments a gene set responds to; for log2FC per time point use `differential_expression_by_gene`.
Filters: locus_tags, organism, treatment_type, background_factors, experiment_ids, group_by, exclude_low_signal, paralog_aware.
Returns: genes_queried, genes_with_response, not_found, no_expression, filtered_out; one row = one gene with response_summary and groups_tested_not_responded.
docs://tools/gene_response_profile.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| locus_tags | list[string] | — | Gene locus tags. E.g. ['PMM0370', 'PMM0920']. Get these from resolve_gene / gene_overview. |
| organism | string \| None | None | Organism, matched by name (exact first, then whole words, then partial) on preferred_name / synonyms ('MED4'). Must resolve to ONE organism — an ambiguous match (e.g. a genus word) raises; see list_organisms. |
| treatment_type | list[string] \| None | None | Keep experiments with any of these treatment_type values. Values: list_filter_values('treatment_type'). |
| background_factors | list[string] \| None | None | Keep experiments with any of these background_factors. Values: list_filter_values('background_factors'). |
| experiment_ids | list[string] \| None | None | Restrict to specific experiments. Get these from list_experiments. |
| group_by | string ('treatment_type', 'experiment', 'timepoint') | treatment_type | Group response summary by treatment_type (across experiments), experiment (one entry per experiment), or 'timepoint' (one entry per experiment x time point, key '<experiment_id>|<time_point_order>'; pair with experiment_ids — many entries per gene). |
| exclude_low_signal | bool | False | If true, drop expression edges the KG flags low signal before rolling up; dropped edges count as not responded (the group still counts as tested). Ranks are not recomputed. Unflagged = passed or not assessed. |
| paralog_aware | bool | False | Opt-in, labelled inference: a group with no row for the gene where a paralog is reported in the same table moves to groups_paralog_reported (paralogs named in paralog_reported). |
| limit | int | 50 | Max rows returned (paging). |
| offset | int | 0 | Rows to skip (paging). |

**Discovery:** use `list_filter_values` for valid filter values, `list_organisms` for valid organism names.

## Example

### Gene response overview

```python
gene_response_profile(locus_tags=["PMM0370", "PMM0920"])
```

## Response sketch

```expected-keys
organism_name, genes_queried, genes_with_response, not_found, no_expression, filtered_out, warnings, low_signal_excluded_count, returned, offset, truncated, results
```

Result row: `locus_tag, gene_name, product, gene_category, groups_responded, groups_not_responded, groups_tested_not_responded, groups_not_known, response_summary, groups_paralog_reported, paralog_reported`

## Common mistakes

- A treatment group can mix experiments whose control was sampled alongside the treatment (`control_timing='matched'`) with ones compared to an early reference (`baseline` / `mixed`); check `control_timing` via list_experiments(experiment_ids=[...]) before reading a group's direction as one contrast.

- Sibling tools: gene_response_profile is the cross-experiment ROLLUP (one row per gene, responses bucketed per treatment group, time points collapsed unless group_by='timepoint'). differential_expression_by_gene is the row-level view (gene × experiment × time point with log2fc / padj). Profile first to see which treatments matter, then drill into one experiment with differential_expression_by_gene.

```mistake
Assuming groups_not_known means 'gene does not respond to this treatment'
```

```correction
groups_not_known means no expression data exists — the gene was not profiled or not reported for that treatment. Check experiments_total in the response_summary for coverage. groups_tested_not_responded is the groups where every experiment is a significant-only table (`significant_only` / `significant_any_timepoint`) and the gene has no row: it missed the paper's cutoff or was not detected — the table cannot tell which. A weaker 'probably not responding', not a tested negative.
```

## Chaining patterns

- genes_by_function → gene_response_profile
- genes_by_ontology → gene_response_profile
- gene_overview → gene_response_profile (check expression_edge_count first)
- gene_response_profile → differential_expression_by_gene (drill into specific experiment)
- gene_response_profile → de_table_qc(locus_tags=[...]) — check the tables behind a response (caveats, what a missing gene means, paralog hints)
- gene_response_profile(group_by='experiment') → gene_response_profile(experiment_ids=[...], group_by='timepoint') — see which time points of the experiments that matter responded

Full reference (all examples, full response format, verbose fields): `docs://tools/gene_response_profile/full`
