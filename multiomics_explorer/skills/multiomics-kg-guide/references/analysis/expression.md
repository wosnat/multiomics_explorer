# Expression Analysis Guide

**Served as:** `docs://analysis/expression`

The differential-expression (DE) tool family and the two analysis utilities
that reshape its output into cross-experiment matrix views. Every Python
block below runs as written against the live KG.

---

## The DE-family tools

Three tools cover DE at different grains — pick by the shape of the question:

| Tool | Role |
|---|---|
| `differential_expression_by_gene` | DE rows for ONE organism (inferred from `locus_tags` / `experiment_ids`) — one row per gene × experiment × time point, sorted by \|log2FC\| |
| `differential_expression_by_ortholog` | DE framed by ortholog group across organisms — one row per group × experiment × time point, values are member gene counts per status |
| `gene_response_profile` | Cross-experiment rollup for ONE organism (inferred from `locus_tags`) — one row per gene, responses bucketed per treatment group (or per experiment / experiment × time point with `group_by`), broadest first |

Use `differential_expression_by_gene` for row-level fold changes and
time-point dynamics — a row's time point and `growth_phase` are the treatment
arm's; check its `control_timing` and the experiment's `design_notes` before
comparing time points (docs://guide/conventions). Use `differential_expression_by_ortholog` to compare a
group's response across strains — per-gene detail still comes from
`differential_expression_by_gene`, membership from `genes_by_homolog_group`.
Both DE tools take `treatment_type=` / `background_factors=` /
`growth_phases=` directly (case-insensitive; a gene whose edges all fail
the filters — `experiment_ids` included — lands in `filtered_out`, never
`no_expression`), so a
treatment-shaped question does not need a `list_experiments` hop.

`significant` / `expression_status` follow each paper's own DE criterion
(its p / q cutoff and its fold cutoff, or none), not a KG-wide threshold — so
a \|log2FC\| of 0.5 can be significant in one paper and not in another.
Filter on `log2fc` yourself when the question needs a common effect size.
An edge with `log2_fold_change = 0` has no direction and reads `not_significant`.
Use `gene_response_profile` to see which treatments a gene set responds to
without per-time-point log2FC; for the numbers behind a response, drop back to
`differential_expression_by_gene`.

`response_matrix` and `gene_set_compare` (below) both wrap
`gene_response_profile` — they are the Python-only entry points for a matrix
view across many genes and treatments at once, something none of the three
MCP tools returns directly.

**Read the experiment's `table_scope` before interpreting missing rows** —
only an `all_detected_genes` table can tell "not affected" from "not
reported"; see "Tested-absent rows are real biology" in
`docs://guide/conventions`.

---

## Before you trust a DE table

Choose the tables before you read any target value. The KG curates known
problems per experiment and precomputes statistics per time point; three
places surface them:

- `de_table_qc(locus_tags=[...])` — the pre-flight check against your
  target genes. One organism per call; every DE table of that organism
  (narrow with `experiment_ids` / `omics_type` / `table_scope` /
  `treatment_type`). One row per experiment × time point with the curation,
  the statistics, what a missing gene means there, how many targets the
  table reports, and paralog hints. It never returns a target's log2FC,
  p-value or status, and it applies no threshold — the counts are yours to
  judge.
- `list_experiments` — the same curation per experiment (`data_caveats`,
  `fold_change_provenance`, `fold_change_type`; verbose `table_stats` per
  time point) for choosing experiments without targets.
  `exclude_data_caveats=[...]` drops caveated experiments; `data_caveats=[...]`
  keeps only them.
- The DE tools, `gene_response_profile`, `pathway_enrichment`,
  `gene_set_enrichment` and `cluster_enrichment` add one warning when an experiment that contributed
  rows or tests carries a caveat. A clustering analysis with no linked
  experiment (the sequence-based genomic-island analyses) has no DE table
  to check.

### Caveats vs provenance

- **`data_caveats`** — a problem visible in the published data that changes
  how its numbers read: fold changes inflated for genes with almost no
  reads, conditions not normalized to each other (most genes shift one
  way), no biological replicates, an unclear comparison direction, a table
  that may report a different comparison than its label. The analysis
  decides: drop the table, compare genes only within it, or ignore
  fold-change size there. Meanings: `caveat_descriptions` in the
  `de_table_qc` envelope, or `list_filter_values(filter_type='data_caveats')`.
  An empty list with `data_caveats_reviewed_on` set means reviewed, nothing
  found; without the date, not reviewed yet (`unreviewed_experiment_count`).
- **`fold_change_provenance`** — what the KG did to the published table:
  recomputed the fold change, reversed the sign so positive means up in the
  treatment, or applied a different significance rule. Stored values then
  differ from the paper's table, but this is not a data problem. Verbose
  `data_notes` says what was done. `significance_rule_differs_from_paper`
  means the KG's significant set is not the paper's: compare a significant
  count or list with the paper's own, not with the KG's.
- **`adjusted_p_value_is_significance_mark`** — the paper marks significance
  with asterisks and prints no p-values (Tolonen 2006, Thompson 2011,
  Steglich 2006, Lindell 2007, Biller 2016, Biller 2018, Coe 2024, Fang 2019;
  23 experiments). Their DE rows have no `padj` (null, not 1.0), so a `padj < 0.05` filter returns nothing
  there: read `significant` / `expression_status`, the paper's own call. The
  mark itself comes on the `differential_expression_by_gene` rows of those
  experiments (`significance_mark`, 0 = unmarked, and
  `adjusted_p_value_below`, the q bound the mark certifies — an inequality,
  never a value to sort or combine; compare marks only within one
  experiment). A `summary=True` call shows them as
  `experiments[].rows_by_significance_mark` (rows per mark). Some marks sit
  below the paper's DE call and read `not_significant`, for different
  reasons. Tolonen `*` is q < 0.05, weaker than its `**` (q < 0.01).
  Thompson `*` is q < 0.01, the same bound as its `**`, but below the
  paper's fold-change cutoff: a q-based comparison counts those genes, an
  effect-size one does not. Check the mark before calling such a gene
  unresponsive. Verbose `data_notes` says what each mark means.
- **`fold_change_type`** — the scale of the source table's fold-change
  column. The stored `log2_fold_change` is log2 on every edge regardless.

Results of `differential_expression_by_gene`,
`differential_expression_by_ortholog`, `gene_response_profile`,
`pathway_enrichment`, `gene_set_enrichment` and `cluster_enrichment` add a
`warnings` line naming
the experiments whose provenance changes what values or significance mean
(`significance_rule_differs_from_paper`, `sign_reversed_by_kg`,
`adjusted_p_value_is_significance_mark`), separate from the caveat line.
`computed_by_kg` is not warned: the value means the same, only its
derivation differs. `de_table_qc` returns `provenance_descriptions` (the
meaning of each provenance value in scope) next to `caveat_descriptions`.

### The statistics, read against `table_scope`

Per time point: `reported_gene_count`, `negative_fraction` (share of
reported genes with log2FC below 0), `median_log2fc`, `max_abs_log2fc`,
`large_fc_not_significant_count` (|log2FC| above 5 but called not
significant) and
`extreme_fc_count` (|log2FC| above 10, beyond what a real response
produces — usually genes with almost no reads in one condition).
`max_abs_log2fc` and `extreme_fc_count` include low-signal edges: a table
that caps infinite ratios at a fixed value (Al-Hosani 2015 writes them as
±10, so `extreme_fc_count` stays 0) shows that cap as its maximum. Those
edges carry `low_signal_reason`; `exclude_low_signal=True` drops them and
`low_signal_count` counts them.

What they describe depends on the table:

- `all_detected_genes` — the whole measured gene set. A `negative_fraction`
  far from one half or a `median_log2fc` far from 0 suggests a global shift
  (normalization, different cell states), not a coordinated response.
- `significant_only` — only the significant tail; near-zero fold changes
  are absent by construction, so the median and the negative fraction
  describe the responders, not the transcriptome.
- `significant_any_timepoint` — genes significant at one time point or
  more, reported at every time point; closer to the responders than to
  the transcriptome, but a time point can hold near-zero values.
- `filtered_subset` — a gene subset the paper chose to publish; statistics
  describe that subset only.

### What a missing gene means: `absent_gene_means`

| Value | Table | A gene missing from the table is… |
|---|---|---|
| `not_detected` | RNA-seq / proteomics, all detected genes | not detected (no reads / no peptides) |
| `not_on_array` | microarray, all detected genes | not on the array |
| `not_significant` | RNA-seq, significant only | below the paper's cutoff |
| `not_significant_or_not_on_array` | microarray, significant only | below the cutoff, or not on the array |
| `not_significant_or_not_detected` | proteomics, significant only | below the cutoff, or not detected |
| `outside_published_subset` | filtered subset | outside the subset the paper published — says nothing about the gene |
| `unknown` | no recognized scope | cannot be read |

Only the first two let a missing target count as "measured and not
changed"; for the others it was not reported, for one of the listed
reasons. `missing_targets` (verbose) names them per row.

### Low signal: not assessed vs passed

Some tables give a basis for flagging genes whose fold change rests on too
little signal to trust its size (`low_signal_basis`; edges so flagged
carry `low_signal_reason`). Only 35 of the 193 DE experiments carry a
basis. On the others, `low_signal_count` and `targets_low_signal` are
None — **not assessed**, which is not the same as 0 (assessed, nothing
flagged). The DE tools, `gene_response_profile`, `response_matrix` and
`gene_set_compare` take `exclude_low_signal=True` to drop flagged edges; an edge without the flag
passed or was never assessed. `gene_response_profile` does not recompute
its precomputed ranks after the drop.

### Paralog hints are an inference

Paralogs here are genes of the same organism in the same ortholog group
(curated Cyanorak groups when the organism has them, eggNOG family level
otherwise). Two hints, per target and table-wide:

- **duplicated** — a target and a paralog carry identical log2FC and
  adjusted p-value at that time point (`targets_duplicated_with_paralog`,
  table-wide `paralog_identical_groups`). Often one shared probe or one
  quantified protein group standing for both genes; in a rounded table it
  can also be a coincidence.
- **collapsed** — the target is missing while a paralog is reported
  (`missing_targets_with_reported_paralog`; table-wide
  `absent_genes_with_reported_paralog`, on all-detected tables only). One
  feature may stand for both genes; read it with `absent_gene_means`.

Neither is a probe map. Verbose `target_paralog_flags` names the pairs;
check the paper's methods before treating two genes' values as one
measurement or discarding a target.

### Presence can reveal significance

In a `significant_only` table a target is reported exactly when it is
significant, so `targets_reported` there equals the number of significant
targets (in a `significant_any_timepoint` table, the number significant at
some time point). Counting presence is usually fine at the planning stage; an
analysis that must stay blind to outcomes until the tables are chosen can
read only the table-level fields for those tables.

### The plan step

1. `genes_by_function(search_text=..., organism=...)` (or `resolve_gene` /
   `genes_by_homolog_group`) — the target locus tags.
2. `de_table_qc(locus_tags=[...])` — drop or set aside caveated tables,
   check `absent_gene_means` and the paralog flags, note the statistics.
3. `differential_expression_by_gene(locus_tags=[...], experiment_ids=[...])`
   (or `pathway_enrichment` / `gene_set_enrichment` on them) on the tables you
   kept.

For several strains, map the targets per strain with `gene_homologs` and
run step 2 once per organism.

---

## Cross-experiment summarization (`response_matrix` + `gene_set_compare`)

Two analysis utilities turn `gene_response_profile` output into matrix
views across treatments. Both group experiments by `treatment_type` by
default; pass `group_by='experiment'` or `group_by='timepoint'` for a finer
grain, or `group_map` for custom groupings. Both share the
"direction classification" cell vocabulary:

| Value | Meaning |
|---|---|
| `"up"` | Only upregulated experiments in this group |
| `"down"` | Only downregulated experiments |
| `"mixed"` | Both up and down experiments |
| `"not_responded"` | Expression edges exist but none significant, OR the gene has no row and every experiment in the group is a significant-only table (`groups_tested_not_responded`: it missed the cutoff or was not detected — a weaker "probably not responding", not a tested negative) |
| `"not_known"` | No expression data for this gene in this group |
| `"paralog_reported"` | Only with `paralog_aware=True`: the gene has no row in this group, but a paralog (same organism, same ortholog group) is reported in the same table (`groups_paralog_reported`). An inference — one shared probe or multi-mapped reads may stand for both genes — not evidence that the gene responded or did not |

A group can mix experiments whose control was sampled alongside the
treatment (`control_timing='matched'`) with ones compared to an early
reference (`baseline` / `mixed`); check `list_experiments(control_timing=...)`
before reading a group's direction as one contrast.

### `response_matrix(genes, organism=None, ...)` — gene × group pivot

Returns a `pandas.DataFrame` indexed by `locus_tag` with one column per
group. Metadata columns `gene_name`, `product`, `gene_category` come
first. One row per found gene, including genes with no edge in the
selected experiments (their cells follow the table scope: absent from an
all-significant-only group → `not_responded`, otherwise `not_known`);
locus tags not in the KG are dropped and listed in `df.attrs["not_found"]`;
the profile's `warnings` are in `df.attrs["warnings"]`.
Reading absence from a significant-only table as `not_responded` assumes the
gene was on the platform. The KG has no per-platform gene list. A microarray
may not carry every gene in the organism, and two studies on one strain may
use different arrays (MIT9313 nitrogen vs iron). Report such a cell as "not
reported as changed". Where a conclusion turns on it, treat it as `not_known`.
A `filtered_subset` or `top_n` table never gives `not_responded` for an absent
gene. The `background='auto'` organism background makes the same assumption
(`docs://analysis/enrichment`).
With `group_map`, a label reads `not_responded` for an absent gene only when
every experiment under it is significant-only; with `paralog_aware=True` it
reads `paralog_reported` when any of its experiments is in the gene's
`groups_paralog_reported`. A paralog counts as reported whether or not its
own edge carries a low-signal flag; with `exclude_low_signal=True`, a group
whose only edges for the gene are low-signal keeps its usual label (the gene
is in that table). Empty DataFrame (with
`index.name="locus_tag"`) when no gene is found.

A `paralog_reported` cell is an inference. Whether a paper can tell two
paralogs apart depends on how it measured them (its probes, its read mapping,
shared peptides), so treat the missing gene as an unresolvable twin only when
another table of the same paper and omics type lists both genes with identical
values (log2FC and padj) at every time point where both have rows. A pair that
matches at some time points and differs at others is a chance tie, not a twin.
Otherwise read the cell as the table's `absent_gene_means` (`de_table_qc`).

With `group_by='timepoint'` the columns are the profile's group keys,
`"<experiment_id>|<time_point_order>"` (one per experiment × time point), and
`df.attrs["timepoints"]` maps each key to `{experiment_id, timepoint,
timepoint_order, timepoint_hours}` for labelling (`timepoint_hours` may be
None). Columns are sorted by experiment, then numeric order. A key that no
returned gene has a row for (every gene `not_responded` / `not_known` /
`paralog_reported` there) carries only `experiment_id` and
`timepoint_order`; `timepoint` and `timepoint_hours` are None — read the
label from `list_experiments` if you need it. Pair it with `experiment_ids` — an unfiltered call has one column per
tested experiment × time point. `group_by='timepoint'` together with
`group_map` raises `ValueError` (a label can span experiments with different
time points).

| Parameter | Type | Default | Description |
|---|---|---|---|
| `genes` | `list[str]` | required | Locus tags to query |
| `organism` | `str \| None` | `None` | Organism filter (matched by name, exact first) |
| `experiment_ids` | `list[str] \| None` | `None` | Experiment filter (ignored when `group_map` is set) |
| `group_map` | `dict[str, str] \| None` | `None` | `experiment_id → group label` for custom grouping |
| `group_by` | `"treatment_type" \| "experiment" \| "timepoint"` | `"treatment_type"` | Column grain when `group_map` is None; `"timepoint"` with `group_map` raises |
| `paralog_aware` | `bool` | `False` | Label groups where the gene is missing but a paralog is reported as `"paralog_reported"` |
| `exclude_low_signal` | `bool` | `False` | Drop expression rows flagged `low_signal_reason` (fold change untrustworthy at low counts) before cells are computed, instead of leaving out the whole experiment |
| `conn` | `GraphConnection \| None` | `None` | Reuse an existing Neo4j connection |

**Basic treatment-type matrix:**

```python
from multiomics_explorer import response_matrix

df = response_matrix(
    genes=["PMM0370", "PMM0920", "PMM0965"],
    organism="MED4",
)
# Columns: "gene_name", "product", "gene_category", then one per
# treatment_type value (e.g. "nitrogen", "light", ...)
print(df[["nitrogen", "light"]])
```

**Custom grouping with `group_map`:**

```python
from multiomics_explorer import response_matrix

group_map = {
    "10.1038/msb4100087_growth_medium_growth_on_cyanate_as_med4_microarray": "early_N",
    "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray": "late_N",
}
df = response_matrix(
    genes=["PMM0370", "PMM0920"],
    group_map=group_map,
)
# Columns: "gene_name", "product", "gene_category", "early_N", "late_N"
```

**Chaining from gene search:**

```python
from multiomics_explorer import genes_by_function, response_matrix

hits = genes_by_function(search_text="nitrogen", organism="MED4")
locus_tags = [r["locus_tag"] for r in hits["results"][:20]]
df = response_matrix(genes=locus_tags, organism="MED4")
```

**Common mistakes**

| Mistake | Fix |
|---|---|
| Passing `experiment_ids` when `group_map` is set | `group_map` overrides — pass experiments via `group_map` for custom grouping |
| Expecting numeric values (log2FC, p-values) in cells | `response_matrix` cells are categorical strings. Use `gene_response_profile` for rank/log2FC, or `differential_expression_by_gene` for per-time-point numerics |
| Calling for a single gene | `gene_response_profile` directly returns richer per-group statistics |
| Assuming `"not_responded"` always means edge-based | Can also come from `groups_tested_not_responded` (no row in a significant-only table — not a tested negative). Use `gene_response_profile` to distinguish |
| Reading `"paralog_reported"` as the paralog's response transferred to the gene | An inference: read it with the table's `absent_gene_means` (`de_table_qc`); a twin only under the same-paper rule above |

### `gene_set_compare(set_a, set_b, ...)` — two-set partition

Compares response profiles for two gene sets. Builds a single response
matrix for the union, partitions by membership, and produces per-group
summary statistics.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `set_a` | `list[str]` | required | First gene set (locus tags) |
| `set_b` | `list[str]` | required | Second gene set |
| `organism` | `str \| None` | `None` | Organism filter |
| `set_a_name` | `str` | `"set_a"` | Label for set A in summary columns |
| `set_b_name` | `str` | `"set_b"` | Label for set B in summary columns |
| `experiment_ids` | `list[str] \| None` | `None` | Experiment filter (ignored when `group_map` is set) |
| `group_map` | `dict[str, str] \| None` | `None` | `experiment_id → group label` for custom grouping |
| `group_by` | `"treatment_type" \| "experiment" \| "timepoint"` | `"treatment_type"` | Forwarded to `response_matrix` |
| `paralog_aware` | `bool` | `False` | Forwarded to `response_matrix` |
| `exclude_low_signal` | `bool` | `False` | Forwarded to `response_matrix` |
| `conn` | `GraphConnection \| None` | `None` | Reuse an existing Neo4j connection |

Returns a `dict`:

| Key | Type | Description |
|---|---|---|
| `overlap` | `DataFrame` | Genes present in both sets (same shape as `response_matrix` output) |
| `only_a` | `DataFrame` | Genes only in `set_a` |
| `only_b` | `DataFrame` | Genes only in `set_b` |
| `shared_groups` | `list[str]` | Groups where both sets have ≥1 responding gene |
| `divergent_groups` | `list[str]` | Groups where exactly one set has responding genes |
| `summary_per_group` | `DataFrame` | Indexed by group, columns: `{set_a_name}`, `{set_b_name}`, `overlap`, `shared` |
| `warnings` | `list[str]` | The profile envelope's `warnings` (e.g. data-caveat notes); `[]` when clean |

`summary_per_group` columns:

| Column | Type | Description |
|---|---|---|
| `{set_a_name}` | `int` | Count of responding genes from `set_a` in this group |
| `{set_b_name}` | `int` | Count of responding genes from `set_b` in this group |
| `overlap` | `int` | Count of responding overlap genes in this group |
| `shared` | `bool` | True if both sets have ≥1 responding gene |

"Responding" means the cell value is `"up"`, `"down"`, or `"mixed"`;
`"paralog_reported"` does not count.

```python
from multiomics_explorer import gene_set_compare

result = gene_set_compare(
    set_a=["PMM0370", "PMM0920", "PMM0965"],
    set_b=["PMM0468", "PMM0552", "PMM0965"],
    organism="MED4",
    set_a_name="early_responders",
    set_b_name="late_responders",
)

print(result["overlap"])              # one row: PMM0965 (ureA)
print(result["summary_per_group"])    # one row per treatment group, e.g.:
#             early_responders  late_responders  overlap  shared
# group
# darkness                   3                3        1    True
# iron                       1                0        0   False
# nitrogen                   3                3        1    True
# ...
print(result["shared_groups"])
# ['carbon', 'coculture', 'darkness', 'light', 'nitrogen']
print(result["divergent_groups"])     # ['iron']
```

**Common mistakes**

| Mistake | Fix |
|---|---|
| Expecting `overlap` to contain only responding shared genes | `overlap` contains genes in both input lists regardless of response. "Shared" in `summary_per_group` is the responding-gene concept |
| Assuming `shared_groups` + `divergent_groups` are exhaustive | Groups where neither set responds appear in neither list |

---

## See also

- `docs://guide/python_api` — import topology, the three return shapes,
  `to_dataframe`, connection management, worked recipes.
- `docs://tools/differential_expression_by_gene`,
  `docs://tools/differential_expression_by_ortholog`,
  `docs://tools/gene_response_profile` — per-tool params and examples.
- `docs://analysis/enrichment` — pathway-level interpretation of a DE gene set.
