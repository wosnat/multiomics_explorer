# gene_response_profile

## What it does

Cross-experiment rollup for ONE organism (inferred from locus_tags) — one row per gene, responses per treatment, experiment or time point, broadest first.

Use to see which treatments a gene set responds to; for log2FC per timepoint use `differential_expression_by_gene`.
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
| group_by | string ('treatment_type', 'experiment', 'timepoint') | treatment_type | Group response summary by treatment_type (across experiments), experiment (one entry per experiment), or timepoint (one entry per experiment x time point, key '<experiment_id>|<time_point_order>'; pair with experiment_ids — many entries per gene). |
| exclude_low_signal | bool | False | If true, drop expression edges the KG flags low signal before rolling up; dropped edges count as not responded (the group still counts as tested). Ranks are not recomputed. Unflagged = passed or not assessed. |
| paralog_aware | bool | False | Opt-in, labelled inference: a group with no row for the gene where a paralog is reported in the same table moves to groups_paralog_reported (paralogs named in paralog_reported). |
| limit | int | 50 | Max rows returned (paging). |
| offset | int | 0 | Rows to skip (paging). |

**Discovery:** use `list_filter_values` for valid filter values, `list_organisms` for valid organism names.

## Response format

### Envelope

```expected-keys
organism_name, genes_queried, genes_with_response, not_found, no_expression, filtered_out, warnings, low_signal_excluded_count, returned, offset, truncated, results
```

- **organism_name** (string | None): Resolved organism name
- **genes_queried** (int): Count of input locus_tags (e.g. 17)
- **genes_with_response** (int): Genes with at least one significant expression edge (e.g. 15)
- **not_found** (list[string]): Input locus_tags not found in KG
- **no_expression** (list[string]): Gene exists but has NO Changes_expression_of edge at all in the organism
- **filtered_out** (list[string]): Gene has expression edges but none survive the active experiment_ids / treatment_type / background_factors filters — e.g. a treatment_type vocabulary typo, or requested experiments that don't report the gene. Never confuse with no_expression. These genes (and no_expression genes) still get a result row, with empty response_summary and groups triaged by table scope.
- **warnings** (list[string]): Entries for filter values not in the live vocabulary, not_found locus_tags differing only by case, contributing experiments carrying data caveats, and those whose values the KG changed from the paper. Empty when clean.
- **low_signal_excluded_count** (int | None): Expression edges dropped by exclude_low_signal=True (e.g. 0); ranks are not recomputed. Present only when exclude_low_signal is on.
- **returned** (int): Genes in results after pagination (e.g. 15)
- **offset** (int): Offset into paginated gene list (e.g. 0)
- **truncated** (bool): True if more genes available beyond returned + offset

### Per-result fields

| Field | Type | Description |
|---|---|---|
| locus_tag | string | Gene locus tag (e.g. 'PMM0370') |
| gene_name | string \| None | Gene name (e.g. 'cynA'). Null if unannotated. |
| product | string \| None | Gene product description (e.g. 'cyanate transporter') |
| gene_category | string \| None | Functional category (e.g. 'Inorganic ion transport') |
| groups_responded | list[string] | Groups where gene is significant in at least one timepoint |
| groups_not_responded | list[string] | Groups where expression edges exist but none significant |
| groups_tested_not_responded | list[string] | Groups where every experiment is a significant-only table (table_scope significant_only / significant_any_timepoint) and the gene has no row: it missed the paper's cutoff or was not detected — the table cannot tell which. A weaker 'probably not responding', not a tested negative. |
| groups_not_known | list[string] | Groups with no expression edge for this gene where at least one experiment is not a significant-only table — no basis for inference |
| response_summary | object | Per-group detail. Keys are treatment types, experiment IDs, or '<experiment_id>|<time_point_order>' depending on group_by. |
| groups_paralog_reported | list[string] \| None (optional) | Present only with paralog_aware=True. Groups with no row for the gene where a paralog is reported in the same table — maybe a collapsed probe or multi-mapped read. An inference, not a non-response. |
| paralog_reported | object \| None (optional) | Present only with paralog_aware=True. Per groups_paralog_reported key, the paralog locus tags reported there (e.g. {'E|2': ['PMM1396']}). |

## Few-shot examples

### Example 1: Gene response overview

```example-call
gene_response_profile(locus_tags=["PMM0370", "PMM0920"])
```

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "genes_queried": 2,
  "genes_with_response": 2,
  "not_found": [],
  "...": "3 empty fields omitted (no_expression, filtered_out, low_signal_excluded_count)",
  "warnings": ["1 experiment(s) in these results carry data caveats: 10.1038/ismej.2016.70_coculture_alteromonas_..."],
  "returned": 2,
  "offset": 0,
  "truncated": false,
  "results": [
    {
      "locus_tag": "PMM0920",
      "gene_name": "glnA",
      "product": "glutamine synthetase, type I",
      "gene_category": "Amino acid metabolism",
      "groups_responded": ["carbon", "coculture", "darkness", ...],
      "groups_not_responded": ["salt"],
      "groups_tested_not_responded": ["iron", "viral"],
      "groups_not_known": ["phosphorus"],
      "response_summary": {
        "carbon": {
          "experiments_total": 8,
          "experiments_tested": 7,
          "experiments_up": 1,
          "experiments_down": 2,
          "timepoints_total": 8,
          "timepoints_tested": 7,
          "timepoints_up": 1,
          "timepoints_down": 2,
          "up_best_rank": 94,
          "up_median_rank": 94.0,
          "up_max_log2fc": 0.7,
          "down_best_rank": 115,
          "down_median_rank": 153.5,
          "down_max_log2fc": -1.1
        },
        "coculture": {
          "experiments_total": 2,
          "experiments_tested": 2,
          "experiments_up": 1,
          "experiments_down": 1,
          "timepoints_total": 3,
          "timepoints_tested": 3,
          "timepoints_up": 1,
          "timepoints_down": 1,
          "up_best_rank": 19,
          "up_median_rank": 19.0,
          "up_max_log2fc": 2.4390669451712435,
          "down_best_rank": 281,
          "down_median_rank": 281.0,
          "down_max_log2fc": -2.79260227
        },
        "darkness": {
          "experiments_total": 1,
          "experiments_tested": 1,
          "experiments_up": 1,
          "experiments_down": 0,
          "timepoints_total": 2,
          "timepoints_tested": 2,
          "timepoints_up": 1,
          "timepoints_down": 0,
          "up_best_rank": 274,
          "up_median_rank": 274.0,
          "up_max_log2fc": 1.10213906
        },
        "light": {
          "experiments_total": 11,
          "experiments_tested": 4,
          "experiments_up": 0,
          "experiments_down": 1,
          "timepoints_total": 19,
          "timepoints_tested": 5,
          "timepoints_up": 0,
          "timepoints_down": 1,
          "down_best_rank": 20,
          "down_median_rank": 20.0,
          "down_max_log2fc": -1.665
        },
        "nitrogen": {
          "experiments_total": 8,
          "experiments_tested": 8,
          "experiments_up": 6,
          "experiments_down": 1,
          "timepoints_total": 25,
          "timepoints_tested": 25,
          "timepoints_up": 17,
          "timepoints_down": 2,
          "up_best_rank": 2,
          "up_median_rank": 9.0,
          "up_max_log2fc": 5.06051169137151,
          "down_best_rank": 31,
          "down_median_rank": 40.5,
          "down_max_log2fc": -2.173486157594152
        },
        "salt": {
          "experiments_total": 1,
          "experiments_tested": 1,
          "experiments_up": 0,
          "experiments_down": 0,
          "timepoints_total": 1,
          "timepoints_tested": 1,
          "timepoints_up": 0,
          "timepoints_down": 0
        }
      }
    },
    {
      "locus_tag": "PMM0370",
      "gene_name": "cynA",
      "product": "cyanate ABC transporter, substrate-binding protein",
      "gene_category": "Central intermediary metabolism",
      "groups_responded": ["carbon", "coculture", "darkness", ...],
      "groups_not_responded": ["light", "salt"],
      "groups_tested_not_responded": ["viral"],
      "groups_not_known": ["phosphorus"],
      "response_summary": {
        "carbon": {
          "experiments_total": 8,
          "experiments_tested": 2,
          "experiments_up": 0,
          "experiments_down": 2,
          "timepoints_total": 8,
          "timepoints_tested": 2,
          "timepoints_up": 0,
          "timepoints_down": 2,
          "down_best_rank": 121,
          "down_median_rank": 122.5,
          "down_max_log2fc": -1.1
        },
        "coculture": {
          "experiments_total": 2,
          "experiments_tested": 2,
          "experiments_up": 1,
          "experiments_down": 1,
          "timepoints_total": 3,
          "timepoints_tested": 3,
          "timepoints_up": 1,
          "timepoints_down": 1,
          "up_best_rank": 11,
          "up_median_rank": 11.0,
          "up_max_log2fc": 3.1049891422154707,
          "down_best_rank": 61,
          "down_median_rank": 61.0,
          "down_max_log2fc": -2.189091416993404
        },
        "darkness": {
          "experiments_total": 1,
          "experiments_tested": 1,
          "experiments_up": 1,
          "experiments_down": 0,
          "timepoints_total": 2,
          "timepoints_tested": 2,
          "timepoints_up": 1,
          "timepoints_down": 0,
          "up_best_rank": 147,
          "up_median_rank": 147.0,
          "up_max_log2fc": 1.6108981
        },
        "iron": {
          "experiments_total": 2,
          "experiments_tested": 2,
          "experiments_up": 0,
          "experiments_down": 1,
          "timepoints_total": 4,
          "timepoints_tested": 4,
          "timepoints_up": 0,
          "timepoints_down": 1,
          "down_best_rank": 50,
          "down_median_rank": 50.0,
          "down_max_log2fc": -1.1
        },
        "light": {
          "experiments_total": 11,
          "experiments_tested": 1,
          "experiments_up": 0,
          "experiments_down": 0,
          "timepoints_total": 19,
          "timepoints_tested": 2,
          "timepoints_up": 0,
          "timepoints_down": 0
        },
        "nitrogen": {
          "experiments_total": 8,
          "experiments_tested": 8,
          "experiments_up": 5,
          "experiments_down": 0,
          "timepoints_total": 25,
          "timepoints_tested": 25,
          "timepoints_up": 15,
          "timepoints_down": 0,
          "up_best_rank": 1,
          "up_median_rank": 4.0,
          "up_max_log2fc": 5.7284866494887
        },
        "salt": {
          "experiments_total": 1,
          "experiments_tested": 1,
          "experiments_up": 0,
          "experiments_down": 0,
          "timepoints_total": 1,
          "timepoints_tested": 1,
          "timepoints_up": 0,
          "timepoints_down": 0
        }
      }
    }
  ]
}
```

### Example 2: Filter by treatment type

```example-call
gene_response_profile(locus_tags=["PMM0370"], treatment_type=["nitrogen", "coculture"])
```

*treatment_type values come from the live treatment_type vocabulary ('nitrogen', 'light', 'coculture', ...). An unknown value (e.g. 'Fe' instead of 'iron') reports in the envelope `warnings`, and any gene whose edges exist but don't match the requested treatment_type lands in `filtered_out` — never in `no_expression` (reserved for a gene with no expression edges at all).*

### Example 3: Read the four group buckets (incl. groups_tested_not_responded)

```example-call
gene_response_profile(locus_tags=["PMM0370"])
```

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "genes_queried": 1,
  "genes_with_response": 1,
  "not_found": [],
  "...": "3 empty fields omitted (no_expression, filtered_out, low_signal_excluded_count)",
  "warnings": ["1 experiment(s) in these results carry data caveats: 10.1038/ismej.2016.70_coculture_alteromonas_..."],
  "returned": 1,
  "offset": 0,
  "truncated": false,
  "results": [
    {
      "locus_tag": "PMM0370",
      "gene_name": "cynA",
      "product": "cyanate ABC transporter, substrate-binding protein",
      "gene_category": "Central intermediary metabolism",
      "groups_responded": ["carbon", "coculture", "darkness", ...],
      "groups_not_responded": ["light", "salt"],
      "groups_tested_not_responded": ["viral"],
      "groups_not_known": ["phosphorus"],
      "response_summary": {
        "carbon": {
          "experiments_total": 8,
          "experiments_tested": 2,
          "experiments_up": 0,
          "experiments_down": 2,
          "timepoints_total": 8,
          "timepoints_tested": 2,
          "timepoints_up": 0,
          "timepoints_down": 2,
          "down_best_rank": 121,
          "down_median_rank": 122.5,
          "down_max_log2fc": -1.1
        },
        "coculture": {
          "experiments_total": 2,
          "experiments_tested": 2,
          "experiments_up": 1,
          "experiments_down": 1,
          "timepoints_total": 3,
          "timepoints_tested": 3,
          "timepoints_up": 1,
          "timepoints_down": 1,
          "up_best_rank": 11,
          "up_median_rank": 11.0,
          "up_max_log2fc": 3.1049891422154707,
          "down_best_rank": 61,
          "down_median_rank": 61.0,
          "down_max_log2fc": -2.189091416993404
        },
        "darkness": {
          "experiments_total": 1,
          "experiments_tested": 1,
          "experiments_up": 1,
          "experiments_down": 0,
          "timepoints_total": 2,
          "timepoints_tested": 2,
          "timepoints_up": 1,
          "timepoints_down": 0,
          "up_best_rank": 147,
          "up_median_rank": 147.0,
          "up_max_log2fc": 1.6108981
        },
        "iron": {
          "experiments_total": 2,
          "experiments_tested": 2,
          "experiments_up": 0,
          "experiments_down": 1,
          "timepoints_total": 4,
          "timepoints_tested": 4,
          "timepoints_up": 0,
          "timepoints_down": 1,
          "down_best_rank": 50,
          "down_median_rank": 50.0,
          "down_max_log2fc": -1.1
        },
        "light": {
          "experiments_total": 11,
          "experiments_tested": 1,
          "experiments_up": 0,
          "experiments_down": 0,
          "timepoints_total": 19,
          "timepoints_tested": 2,
          "timepoints_up": 0,
          "timepoints_down": 0
        },
        "nitrogen": {
          "experiments_total": 8,
          "experiments_tested": 8,
          "experiments_up": 5,
          "experiments_down": 0,
          "timepoints_total": 25,
          "timepoints_tested": 25,
          "timepoints_up": 15,
          "timepoints_down": 0,
          "up_best_rank": 1,
          "up_median_rank": 4.0,
          "up_max_log2fc": 5.7284866494887
        },
        "salt": {
          "experiments_total": 1,
          "experiments_tested": 1,
          "experiments_up": 0,
          "experiments_down": 0,
          "timepoints_total": 1,
          "timepoints_tested": 1,
          "timepoints_up": 0,
          "timepoints_down": 0
        }
      }
    }
  ]
}
```

### Example 4: Per-experiment breakdown

```example-call
gene_response_profile(locus_tags=["PMM0370"], group_by="experiment")
```

### Example 5: Per-time-point breakdown within one experiment

```example-call
gene_response_profile(locus_tags=["PMM1390"], experiment_ids=["10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray"], group_by="timepoint")
```

*One group per experiment × time point, keyed `<experiment_id>|<time_point_order>`; each entry adds `experiment_id`, `timepoint`, `timepoint_order` and `timepoint_hours` (null when the paper gives no hours). Pair with `experiment_ids` to keep the output small.*

```example-response
{
  "organism_name": "Prochlorococcus MED4",
  "genes_queried": 1,
  "genes_with_response": 1,
  "not_found": [],
  "...": "4 empty fields omitted (no_expression, filtered_out, warnings, low_signal_excluded_count)",
  "returned": 1,
  "offset": 0,
  "truncated": false,
  "results": [
    {
      "locus_tag": "PMM1390",
      "gene_name": "hli",
      "product": "high light inducible protein",
      "gene_category": "Stress response and adaptation",
      "groups_responded": [
        "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray|3",
        "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray|4",
        "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray|5",
        ...
      ],
      "groups_not_responded": [
        "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray|1",
        "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray|2"
      ],
      "groups_tested_not_responded": [],
      "groups_not_known": [],
      "response_summary": {
        "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray|1": {
          "experiments_total": 1,
          "experiments_tested": 1,
          "experiments_up": 0,
          "experiments_down": 0,
          "timepoints_total": 1,
          "timepoints_tested": 1,
          "timepoints_up": 0,
          "timepoints_down": 0,
          "experiment_id": "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray",
          "timepoint": "0h",
          "timepoint_order": 1,
          "timepoint_hours": 0.0
        },
        "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray|2": {
          "experiments_total": 1,
          "experiments_tested": 1,
          "experiments_up": 0,
          "experiments_down": 0,
          "timepoints_total": 1,
          "timepoints_tested": 1,
          "timepoints_up": 0,
          "timepoints_down": 0,
          "experiment_id": "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray",
          "timepoint": "3h",
          "timepoint_order": 2,
          "timepoint_hours": 3.0
        },
        "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray|3": {
          "experiments_total": 1,
          "experiments_tested": 1,
          "experiments_up": 1,
          "experiments_down": 0,
          "timepoints_total": 1,
          "timepoints_tested": 1,
          "timepoints_up": 1,
          "timepoints_down": 0,
          "up_best_rank": 12,
          "up_median_rank": 12.0,
          "up_max_log2fc": 2.62849063223489,
          "experiment_id": "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray",
          "timepoint": "6h",
          "timepoint_order": 3,
          "timepoint_hours": 6.0
        },
        "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray|4": {
          "experiments_total": 1,
          "experiments_tested": 1,
          "experiments_up": 1,
          "experiments_down": 0,
          "timepoints_total": 1,
          "timepoints_tested": 1,
          "timepoints_up": 1,
          "timepoints_down": 0,
          "up_best_rank": 10,
          "up_median_rank": 10.0,
          "up_max_log2fc": 3.11653833759454,
          "experiment_id": "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray",
          "timepoint": "12h",
          "timepoint_order": 4,
          "timepoint_hours": 12.0
        },
        "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray|5": {
          "experiments_total": 1,
          "experiments_tested": 1,
          "experiments_up": 1,
          "experiments_down": 0,
          "timepoints_total": 1,
          "timepoints_tested": 1,
          "timepoints_up": 1,
          "timepoints_down": 0,
          "up_best_rank": 11,
          "up_median_rank": 11.0,
          "up_max_log2fc": 2.64333175101937,
          "experiment_id": "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray",
          "timepoint": "24h",
          "timepoint_order": 5,
          "timepoint_hours": 24.0
        },
        "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray|6": {
          "experiments_total": 1,
          "experiments_tested": 1,
          "experiments_up": 1,
          "experiments_down": 0,
          "timepoints_total": 1,
          "timepoints_tested": 1,
          "timepoints_up": 1,
          "timepoints_down": 0,
          "up_best_rank": 9,
          "up_median_rank": 9.0,
          "up_max_log2fc": 3.19022701968105,
          "experiment_id": "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray",
          "timepoint": "48h",
          "timepoint_order": 6,
          "timepoint_hours": 48.0
        }
      }
    }
  ]
}
```

### Example 6: Chaining — find responsive genes then profile them

```
Step 1: genes_by_function(search_text="nitrogen transport", organism="MED4")
        → collect locus_tags from results

Step 2: gene_response_profile(locus_tags=["PMM0370", ...])
        → see which treatments each gene responds to

Step 3: differential_expression_by_gene(locus_tags=["PMM0370"], experiment_ids=["..."])
        → drill into time course for a specific experiment
```

## Chaining patterns

```
genes_by_function → gene_response_profile
genes_by_ontology → gene_response_profile
gene_overview → gene_response_profile (check expression_edge_count first)
gene_response_profile → differential_expression_by_gene (drill into specific experiment)
gene_response_profile → de_table_qc(locus_tags=[...]) — check the tables behind a response (caveats, what a missing gene means, paralog hints)
gene_response_profile(group_by='experiment') → gene_response_profile(experiment_ids=[...], group_by='timepoint') — see which time points of the experiments that matter responded
```

## Common mistakes

- A treatment group can mix experiments whose control was sampled alongside the treatment (`control_timing='matched'`) with ones compared to an early reference (`baseline` / `mixed`); check `control_timing` via list_experiments(experiment_ids=[...]) before reading a group's direction as one contrast.

- Sibling tools: gene_response_profile is the cross-experiment ROLLUP (one row per gene, responses bucketed per treatment group, timepoints collapsed unless group_by='timepoint'). differential_expression_by_gene is the row-level view (gene × experiment × timepoint with log2fc / padj). Profile first to see which treatments matter, then drill into one experiment with differential_expression_by_gene.

```mistake
Assuming groups_not_known means 'gene does not respond to this treatment'
```

```correction
groups_not_known means no expression data exists — the gene was not profiled or not reported for that treatment. Check experiments_total in the response_summary for coverage. groups_tested_not_responded is the groups where every experiment is a significant-only table (`significant_only` / `significant_any_timepoint`) and the gene has no row: it missed the paper's cutoff or was not detected — the table cannot tell which. A weaker 'probably not responding', not a tested negative.
```

```mistake
Assuming a treatment_type typo silently returns 0 rows with no signal
```

```correction
A treatment_type value not in the live vocabulary lands in the envelope `warnings` (one entry per bad value), and any gene whose expression edges exist but fail to match experiment_ids / treatment_type / background_factors lands in `filtered_out` — never in `no_expression`, which is reserved for a gene with NO Changes_expression_of edge at all in the organism. Live value sets: list_filter_values; semantics: docs://guide/conventions.
```

- `no_expression` is this tool's name for the not_matched bucket — a gene exists but has NO Changes_expression_of edge at all in the organism; `filtered_out` is the DIFFERENT bucket for a gene that DOES have edges but none survive experiment_ids / treatment_type / background_factors (including a vocabulary typo, or requested experiments that don't report the gene); `not_found` = locus_tag absent. Both filtered_out and no_expression genes still get a result row (after the others): empty `response_summary`, each group in `groups_tested_not_responded` (every experiment significant-only) or `groups_not_known`. See docs://guide/conventions for the shared not_found / not_matched semantics.

```mistake
Comparing up_max_log2fc across different organisms or platforms
```

```correction
log2FC magnitudes are not directly comparable across platforms (microarray vs RNA-seq). Ranks are more robust than log2FC but still depend on the table's size and `table_scope`; compare within like-scoped experiments.
```

```mistake
Using this tool to see time course dynamics
```

```correction
By default this tool aggregates across timepoints. group_by='timepoint' (with experiment_ids) shows which time points responded; for log2FC / padj per time point use differential_expression_by_gene with a specific experiment.
```

- `exclude_low_signal=True` drops edges carrying `low_signal_reason` before the rollup, but the precomputed edge ranks behind `up_best_rank` / `up_median_rank` / `down_best_rank` / `down_median_rank` are not recomputed — they still rank each gene against the full table. Experiments without `low_signal_basis` were never assessed, so nothing is dropped there.

```mistake
Reading a group in `groups_tested_not_responded` under `exclude_low_signal=True` as 'the gene was tested and did not respond'
```

```correction
With `exclude_low_signal=True`, a gene whose only edges in a group are low-signal is listed under `groups_tested_not_responded`: excluded edges count as not responded, and ranks are not recomputed. Rerun with `exclude_low_signal=False` (or check `low_signal_reason` in differential_expression_by_gene) to tell a low-signal gene from a non-responder.
```

- A `warnings` entry naming experiments with data caveats means some responses come from tables with a known problem (meanings: list_filter_values(filter_type='data_caveats')); drill into those experiments with de_table_qc or differential_expression_by_gene before trusting a group's direction. A second entry names experiments whose values the KG changed from the paper (`fold_change_provenance`: significance_rule_differs_from_paper, sign_reversed_by_kg, adjusted_p_value_is_significance_mark) — counts or signs there differ from the paper's own table; meanings: de_table_qc `provenance_descriptions`.

- Results are sorted by response breadth — genes responding to more treatments appear first

- Single organism enforced — call once per organism

```mistake
Calling group_by='timepoint' without experiment_ids
```

```correction
group_by='timepoint' returns one entry per experiment × time point the gene's organism was tested at, which can run to hundreds per gene. Narrow with `experiment_ids` (pick them with group_by='experiment' first).
```

```mistake
Reading a group in `groups_paralog_reported` as evidence that the gene responded (or did not)
```

```correction
`paralog_aware=True` moves a group with no row for the gene into `groups_paralog_reported` when a paralog (same ortholog group, same organism) is reported in the same table; `paralog_reported` names those paralogs. It is an inference: one shared probe or multi-mapped reads may stand for both genes, or the gene was simply not reported. It says nothing about whether the gene itself responded — check the paper's methods, or de_table_qc's paralog hints, before using the paralog's value. Off by default.
```

- Two Python wrappers reshape this tool's output into matrix views: `response_matrix(genes, organism)` for a gene × treatment-group pivot, and `gene_set_compare(set_a, set_b)` for two-set overlap / only-A / only-B partitioning. Top-level imports: `from multiomics_explorer import response_matrix, gene_set_compare`. See `docs://analysis/expression`.

- DataFrame conversion: `to_dataframe(result)` auto-dispatches and returns the unwound gene × treatment-group table. See `docs://guide/python_api`.

## Package import equivalent

```python
from multiomics_explorer import gene_response_profile

result = gene_response_profile(locus_tags=...)
# returns dict with keys: organism_name, genes_queried, genes_with_response, not_found, no_expression, filtered_out, warnings, low_signal_excluded_count, returned, offset, truncated, results
```

Use package import for bulk data extraction in scripts.
Use MCP for reasoning and interactive exploration.
