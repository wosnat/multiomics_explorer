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

## Response format

### Envelope

```expected-keys
organism_name, total_matching, experiment_count, targets_found, by_data_caveat, by_fold_change_provenance, by_table_scope, by_omics_type, by_absent_gene_means, unreviewed_experiment_count, caveat_descriptions, provenance_descriptions, by_target, targets_never_reported, not_found, not_matched, not_found_experiments, not_matched_experiments, warnings, returned, truncated, offset, results
```

- **organism_name** (string | None): The one organism of the targets (e.g. 'Prochlorococcus MED4'); null when no tag is found.
- **total_matching** (int): Rows (experiment x time point) in scope (e.g. 83).
- **experiment_count** (int): Distinct experiments in scope (e.g. 37).
- **targets_found** (int): Input locus tags that exist as genes (e.g. 6).
- **by_data_caveat** (list[DeTableQcDataCaveatBreakdown]): Experiments in scope per caveat, count desc.
- **by_fold_change_provenance** (list[DeTableQcProvenanceBreakdown]): Experiments in scope per fold_change_provenance value, count desc.
- **by_table_scope** (list[DeTableQcTableScopeBreakdown]): Rows in scope per table_scope, count desc.
- **by_omics_type** (list[DeTableQcOmicsBreakdown]): Rows in scope per omics platform, count desc.
- **by_absent_gene_means** (list[DeTableQcAbsentMeansBreakdown]): Rows in scope per absent_gene_means value, count desc.
- **unreviewed_experiment_count** (int): Experiments in scope with no data_caveats_reviewed_on date.
- **caveat_descriptions** (object): One description per caveat present in scope (e.g. {'comparison_direction_unclear': '...'}); full list: list_filter_values('data_caveats').
- **provenance_descriptions** (object): One description per fold_change_provenance value present in scope (e.g. {'sign_reversed_by_kg': '...'}); full list: list_filter_values('fold_change_provenance').
- **by_target** (list[DeTableQcByTarget]): Every found target (no cap), least covered first: tables_reported asc, then paralog flags desc.
- **targets_never_reported** (list[string]): Found targets no table in scope reports (e.g. ['PMM0958']).
- **not_found** (list[string]): Input locus tags with no gene in the KG.
- **not_matched** (list[string]): Genes that exist, but their organism has no DE experiment in scope (e.g. genome-only strains); zero rows.
- **not_found_experiments** (list[string]): Input experiment_ids unknown to the KG.
- **not_matched_experiments** (list[string]): Input experiment_ids that exist but are not DE experiments of the targets' organism.
- **warnings** (list[string]): Filter values not in the live vocabulary, caveated experiments in scope, experiments whose values the KG changed from the paper, and not_found tags differing only by case. Empty when clean.
- **returned** (int): Rows in results (e.g. 50).
- **truncated** (bool): True if total_matching > offset + returned.
- **offset** (int): Offset into the full row list (e.g. 0).

### Per-result fields

| Field | Type | Description |
|---|---|---|
| experiment_id | string | Experiment ID (e.g. '10.1038/ismej.2016.70_coculture_alteromonas_hot1a3_med4_rnaseq'). |
| experiment_name | string \| None (optional) | Experiment display name (e.g. 'MED4 Coculture with Alteromonas HOT1A3 vs Pro99 medium growth conditions (RNASEQ)'). |
| publication_doi | string \| None (optional) | Publication DOI (e.g. '10.1038/ismej.2016.70'). |
| omics_type | string \| None (optional) | Omics platform ('RNASEQ', 'MICROARRAY', 'PROTEOMICS', 'EXOPROTEOMICS'). |
| table_scope | string \| None (optional) | What genes the source DE table contains (e.g. 'all_detected_genes', 'significant_only'). Sets what a missing gene means; see absent_gene_means. |
| treatment_type | list[string] \| None (optional) | Treatment categories (e.g. ['coculture']). |
| timepoint | string \| None (optional) | Time point label, null if unlabeled (e.g. '24h'). |
| timepoint_order | int | Sort order within the experiment (e.g. 1). One row = one experiment x time point (one 'table'). |
| timepoint_hours | float \| None (optional) | Time in hours, null if unknown. |
| data_caveats | list[string] \| None (optional) | KG-curated problems with this table (e.g. ['fold_change_inflated_at_low_counts']); [] = none found. Meanings in the envelope caveat_descriptions. |
| fold_change_provenance | list[string] \| None (optional) | What the KG did to the published values (e.g. ['computed_by_kg']); not a data problem. |
| fold_change_type | string \| None (optional) | Fold-change form of the source table ('log2' or 'signed_linear'); DE tools always return log2. |
| data_caveats_reviewed_on | string \| None (optional) | ISO date (YYYY-MM-DD) the KG last reviewed this table for caveats; null = not reviewed. |
| reported_gene_count | int \| None (optional) | Genes the table reports at this time point (e.g. 1700). |
| negative_fraction | float \| None (optional) | Fraction of reported genes with log2FC < 0 (e.g. 0.82). Far from 0.5 can mean a direction or normalization problem; read with table_scope. |
| median_log2fc | float \| None (optional) | Median log2FC over all reported genes (e.g. -1.1). Table-wide, not the targets'. |
| max_abs_log2fc | float \| None (optional) | Largest |log2FC| in the table (e.g. 15.4). Table-wide, not the targets'; includes low-signal edges (a capped infinite ratio shows as the cap, e.g. 10.0). |
| large_fc_not_significant_count | int \| None (optional) | Reported genes with |log2FC| > 5 called not significant (e.g. 291). 0 by construction in significant-only tables. |
| extreme_fc_count | int \| None (optional) | Reported genes with |log2FC| > 10 (e.g. 265). Usually near-zero-count genes with inflated fold changes. |
| low_signal_count | int \| None (optional) | Reported genes the KG flags low signal. None = not assessed (no low_signal_basis), not zero. |
| absent_gene_means | string \| None (optional) | What a missing gene means in this table (e.g. 'not_detected', 'not_on_array', 'not_significant_or_not_on_array', 'outside_published_subset'). Derived from table_scope x omics_type. |
| targets_total | int \| None (optional) | Found target genes (e.g. 6); same on every row. |
| targets_reported | int \| None (optional) | Presence only: targets the table reports at this time point (e.g. 5). No values. In a significant-only table this equals targets significant. |
| targets_low_signal | int \| None (optional) | Presence only: reported targets flagged low signal (e.g. 0). None = not assessed (no low_signal_basis). |
| paralog_identical_groups | int \| None (optional) | Table-wide: groups of paralogs reported with identical log2FC and adjusted p-value (zero fold changes ignored; e.g. 4). Hints at collapsed probes or shared reads. |
| absent_genes_with_reported_paralog | int \| None (optional) | Table-wide, all_detected_genes tables only (else None): genes missing here while a paralog is reported (e.g. 12). |
| targets_duplicated_with_paralog | int \| None (optional) | Presence only: reported targets in an identical-value paralog group (e.g. 2). |
| missing_targets_with_reported_paralog | int \| None (optional) | Presence only: missing targets whose paralog is reported here (e.g. 1). Read with absent_gene_means. |

**Verbose-only fields** (included when `verbose=True`):

| Field | Type | Description |
|---|---|---|
| data_notes | string \| None (optional) | Verbose only. Curator note on the table; present only when the KG has one. |
| table_scope_detail | string \| None (optional) | Verbose only. Free-text clarification of table_scope (e.g. 'FDR < 0.05 and |logFC| > 0.8'). |
| low_signal_basis | string \| None (optional) | Verbose only. How the KG assessed low-signal genes here; null = not assessed. |
| missing_targets | list[string] \| None (optional) | Verbose only. Presence only: targets the table does not report at this time point (e.g. ['PMM1396']). |
| target_paralog_flags | list[DeTableQcTargetParalogFlag] (optional) | Verbose only. Per target: a paralog it duplicates or that stands in for it here. |
| paralog_identical_group_members | list[list[string]] \| None (optional) | Verbose only. Locus tags per identical-value paralog group (e.g. [['PMM0816', 'PMM1397']]); first 20 groups. |
| paralog_identical_group_members_truncated | bool \| None (optional) | Verbose only. True when paralog_identical_group_members was capped at 20 groups. |

## Few-shot examples

### Example 1: Check every MED4 DE table against a set of hli target genes (envelope only)

```example-call
de_table_qc(locus_tags=["PMM0815", "PMM1396", "PMM1404", "PMM0817", "PMM1384", "PMM0958"], summary=True)
```

*by_target lists every found target, least-covered first; targets_never_reported names those with no row in any table in scope. Caveat meanings come once, in caveat_descriptions.*

### Example 2: Microarray tables only, with per-target paralog flags (verbose)

```example-call
de_table_qc(locus_tags=["PMM0815", "PMM1396"], omics_type=["MICROARRAY"], publication_dois=["10.1038/nature06130"], verbose=True, limit=3)
```

*In this phage-infection microarray the two hli paralogs carry identical values at each time point: target_paralog_flags marks them `duplicated`, and paralog_identical_group_members lists the table-wide identical groups. A hint that the array may not tell the two genes apart, not a probe map.*

### Example 3: One caveated experiment picked from list_experiments

```example-call
de_table_qc(locus_tags=["PMM0815", "PMM1396", "PMM1404", "PMM0817", "PMM1384", "PMM0958"], experiment_ids=["10.1038/ismej.2016.70_coculture_alteromonas_hot1a3_med4_rnaseq"])
```

*The row carries the experiment's data_caveats and the table statistics (negative_fraction, max_abs_log2fc, extreme_fc_count) without any target value; caveat_descriptions says how each caveat changes the reading; provenance_descriptions does the same for the fold_change_provenance values in scope.*

### Example 4: Plan step: targets → table check → values

```
Step 1: genes_by_function(search_text="high light inducible protein", organism="MED4")
        → locus_tags of the targets

Step 2: de_table_qc(locus_tags=[...])
        → per experiment × time point: data_caveats, table statistics,
          absent_gene_means, targets_reported, paralog flags.
          Drop or set aside caveated tables; note which tables can say
          "not detected" and which only "not reported".

Step 3: differential_expression_by_gene(locus_tags=[...], experiment_ids=[<picked>])
        → the values, read only after the tables are chosen
```

### Example 5: Experiments chosen first, then checked

```
Step 1: list_experiments(organism="MED4", treatment_type=["light"])
        → experiment_ids (rows carry data_caveats and fold_change_provenance)

Step 2: de_table_qc(locus_tags=[...], experiment_ids=[...])
        → presence of the targets and paralog flags in exactly those tables
```

## Chaining patterns

```
genes_by_function / resolve_gene / genes_by_homolog_group → de_table_qc(locus_tags=[...]) → differential_expression_by_gene(experiment_ids=[...]) — check the tables before reading any value
de_table_qc → pathway_enrichment(experiment_ids=[...]) — enrich only over the tables you kept
list_experiments → de_table_qc(locus_tags=[...], experiment_ids=[...]) when the experiments are already chosen
de_table_qc (caveat names) → list_filter_values(filter_type='data_caveats') for every caveat's meaning, including those not in scope
de_table_qc (provenance values) → list_filter_values(filter_type='fold_change_provenance') for every provenance value's meaning, including those not in scope
de_table_qc (experiments kept) → list_derived_metrics(experiment_ids=[...]) — evidence beyond the DE tables on the same experiments (e.g. periodicity or rhythmicity calls), read with genes_by_{boolean,numeric,categorical}_metric
gene_homologs → de_table_qc once per strain — orthologs of the targets in each organism, then one check per organism
See docs://analysis/expression for how caveats, table statistics, absent_gene_means and paralog hints combine
```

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

- Paralog hints are an inference from ortholog-group membership and identical values, not a probe map: `duplicated` = a paralog pair with identical log2FC and adjusted p-value at that time point (may be one shared probe, or coincidence in a rounded table); `collapsed` = the target is missing while a paralog is reported (one feature may stand for both). Confirm against the paper's methods before discarding a target.

```mistake
Dropping experiments because `fold_change_provenance` is non-empty.
```

```correction
`fold_change_provenance` records what the KG did to the published table (recomputed, sign flipped, a different significance rule, asterisk marks in place of p-values) — the values differ from the paper table, but it is not a data problem. Problems with the data are in `data_caveats`. Meanings of the values in scope come in `provenance_descriptions` (like `caveat_descriptions`); see docs://analysis/expression ('Caveats vs provenance').
```

```mistake
de_table_qc(locus_tags=['PMM0815', 'ACZ81_09590'])  # MED4 + HOT1A3 tags in one call
```

```correction
One organism per call (a mixed batch raises). For several strains, map the targets with gene_homologs first and call once per strain.
```

- No thresholds and no verdicts: the tool returns counts and statistics (negative fraction, median and max |log2FC|, large-but-not-significant and extreme fold-change counts) per experiment × time point. What counts as too skewed or too sparse is the analysis's call; read the statistics against `table_scope` — a significant-only table holds no near-zero fold changes, so its statistics describe the significant tail, not the whole transcriptome.

- It never returns a target's log2FC, p-value or expression status — get those from differential_expression_by_gene after picking the tables.

- `experiment_ids` of another organism, or of experiments without a DE table, land in `not_matched_experiments`; unknown ids in `not_found_experiments`. A gene of an organism with no DE experiment in scope lands in `not_matched` (zero rows).

- `by_target` lists every found target with no cap, and is computed from the full scope regardless of `limit` / `offset`; the rows page.

## Package import equivalent

```python
from multiomics_explorer import de_table_qc

result = de_table_qc(locus_tags=...)
# returns dict with keys: organism_name, total_matching, experiment_count, targets_found, by_data_caveat, by_fold_change_provenance, by_table_scope, by_omics_type, by_absent_gene_means, unreviewed_experiment_count, caveat_descriptions, provenance_descriptions, by_target, targets_never_reported, not_found, not_matched, not_found_experiments, not_matched_experiments, warnings, returned, truncated, offset, results
```

Use package import for bulk data extraction in scripts.
Use MCP for reasoning and interactive exploration.
