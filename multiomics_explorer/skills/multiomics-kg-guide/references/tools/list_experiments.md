# list_experiments

## What it does

Differential-expression and characterization experiments with per-timepoint, DM and metabolomics rollups.

Use to pick experiment_ids and read their table_scope before interpreting missing DE rows; for study-level metadata use `list_publications`.
Filters: organism, coculture_partner, coculture_role, table_scope, experiment_ids, search_text, time_course_only, plus publication / condition filters.
Returns: by_organism, by_treatment_type, by_table_scope, by_control_timing, by_omics_type, by_growth_phase, not_found; one row = one experiment.
docs://tools/list_experiments; summary=True first.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| organism | string \| None | None | Organism, matched by name (exact first, then whole words, then partial) on preferred_name / synonyms ('MED4'); a genus word matches every strain. See list_organisms. |
| treatment_type | list[string] \| None | None | Keep experiments with any of these treatment_type values. Values: list_filter_values('treatment_type'). |
| background_factors | list[string] \| None | None | Keep experiments with any of these background_factors. Values: list_filter_values('background_factors'). |
| growth_phases | list[string] \| None | None | Keep timepoints whose growth_phase is in this list. Values: list_filter_values('growth_phase'). |
| omics_type | list[string] \| None | None | Keep experiments whose omics_type is in this list. Values: list_filter_values('omics_type'). |
| publication_dois | list[string] \| None | None | Restrict to these publication DOIs. |
| coculture_partner | string \| None | None | Filter by coculture partner organism (case-insensitive substring match against any entry of the coculture_partner list). Matches treatment AND background partners — do not combine with treatment_type=['coculture'] unless you want coculture-vs-axenic comparisons only. E.g. 'Alteromonas', 'HOT1A3'. |
| coculture_role | string ('treatment', 'background') \| None | None | Keep experiments with a partner of this role: 'treatment' (the partner's presence is the contrast: coculture vs axenic, or phage) or 'background' (contrast is something else). With coculture_partner=, both hold for one partner. |
| search_text | string \| None | None | Free-text search on experiment name, treatment, control, experimental context, light condition and design_notes (Lucene fulltext, case-insensitive). E.g. 'continuous light', 'diel'. |
| time_course_only | bool | False | If true, return only time-course experiments (multiple time points). |
| table_scope | list[string] \| None | None | Filter by table scope — what genes the source DE table contains. Values: 'all_detected_genes', 'significant_any_timepoint', 'significant_only', 'top_n', 'filtered_subset'. E.g. ['all_detected_genes'] for fair cross-experiment comparison. |
| experiment_ids | list[string] \| None | None | Restrict to specific experiments by id (exact match). Combines with other filters via AND. `not_found` in the response lists any provided ids that did not match. Mirrors the filter shape on sibling tools (pathway_enrichment, ontology_landscape). |
| control_timing | list[string] \| None | None | Keep experiments whose control arm timing is one of: 'matched' (same time or growth state), 'baseline' (control sampled at another time), 'mixed'. Experiments without DE never match. Live values: list_filter_values('control_timing'). |
| compartment | string \| None | None | Keep rows in this compartment. Values: list_filter_values('compartment'). |
| data_caveats | list[string] \| None | None | Keep experiments carrying ANY of these caveats (e.g. ['fold_change_inflated_at_low_counts']). Experiments without DE never match. Values: list_filter_values('data_caveats'). |
| exclude_data_caveats | list[string] \| None | None | Drop experiments carrying ANY of these caveats (e.g. ['table_may_be_a_different_comparison']). Experiments without DE always pass. Values: list_filter_values('data_caveats'). |
| fold_change_provenance | list[string] \| None | None | Keep experiments with ANY of these provenance values (e.g. ['sign_reversed_by_kg']). Experiments without DE never match. Values: list_filter_values('fold_change_provenance'). |
| summary | bool | False | True = envelope breakdowns only, no rows — the cheap first call. |
| verbose | bool | False | True adds the fields listed under verbose_fields on this tool's full page, docs://tools/{tool}/full. |
| limit | int | 5 | Max rows returned (paging). |
| offset | int | 0 | Rows to skip (paging). |

**Discovery:** use `list_filter_values` for valid filter values, `list_organisms` for valid organism names.

## Example

### Orient — what experiments exist?

```python
list_experiments(summary=True)
```

## Response sketch

```expected-keys
total_entries, total_matching, returned, offset, truncated, by_organism, by_treatment_type, by_background_factors, by_omics_type, by_publication, by_table_scope, by_control_timing, by_cluster_type, by_growth_phase, by_value_kind, by_metric_type, by_compartment, by_coculture_role, by_data_caveat, by_fold_change_provenance, by_fold_change_type, unreviewed_count, time_course_count, score_max, score_median, not_found, warnings, results
```

Result row: `experiment_id, experiment_name, publication_doi, authors, organism_name, treatment_type, background_factors, coculture_partner, omics_type, is_time_course, table_scope, table_scope_detail, …`

## Common mistakes

- `coculture_partner` lists every organism sharing the culture: treatment partners (their presence is the contrast) AND background partners (the culture was a coculture, the contrast is something else). `treatment_type=['coculture']` keeps only the coculture-vs-axenic contrasts and drops the background cocultures. Use `coculture_role='treatment'` / `'background'` to choose explicitly (values: `list_filter_values(filter_type='partner_role')`); verbose `coculture_partners[].role` shows the role per partner.

## Chaining patterns

- list_organisms → list_experiments
- list_publications → list_experiments
- list_filter_values → list_experiments
- list_experiments(search_text=..., verbose=True) → classify → list_experiments(experiment_ids=[...]) for the picked subset
- list_experiments → differential_expression_by_gene
- list_experiments → de_table_qc(locus_tags=[...], experiment_ids=[...]) — check the chosen tables against your target genes (presence, absent_gene_means, paralog hints) before reading values
- list_filter_values(filter_type='data_caveats') → list_experiments(exclude_data_caveats=[...]) / list_experiments(data_caveats=[...])
- list_experiments → list_clustering_analyses(experiment_ids=[...])
- list_experiments(compartment=...) → use derived_metric_value_kinds per result row to route to genes_by_{boolean,numeric,categorical}_metric (docs://analysis/derived_metrics)
- list_filter_values(filter_type='metric_type') → list_experiments(search_text='<metric_type>') to find experiments with that metric
- list_experiments (per-row `metabolite_count > 0`) → list_metabolite_assays(experiment_ids=[...]) to inspect the experiment's MetaboliteAssay nodes (numeric vs boolean, compartment, detection-status rollup).
- list_experiments → list_derived_metrics(experiment_ids=[...]) for the experiment's non-DE, column-level evidence (rhythmicity flags, amplitudes, trait classes)
- list_experiments → pathway_enrichment(experiment_ids=[...], organism=...) for ORA over that experiment's DE gene sets
- differential_expression_by_gene / differential_expression_by_ortholog row (flat `coculture_partner` list) → list_experiments(experiment_ids=[...], verbose=True) → `coculture_partners[].role` tells treatment from background partners
- list_filter_values(filter_type='partner_role') → list_experiments(coculture_role=...)

Full reference (all examples, full response format, verbose fields): `docs://tools/list_experiments/full`
