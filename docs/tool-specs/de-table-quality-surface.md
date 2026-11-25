# Tool spec: `de_table_qc` + DE table quality surface (7 tool extensions)

**Status:** FROZEN 2026-11-25 (user-approved). Changes during the build need re-approval.
**Amended 2026-11-25 (user-approved):** low-signal tests keyed on `low_signal_basis` (level-column
build due the same day); statistics arrays may be absent on non-DE; cluster-analysis link count
corrected (11 unlinked = genomic islands). KG gates of Stage 3 run against the next build.

## Purpose

An analysis should learn, **before it reads any target values**, which DE tables it can trust
and for what. In the hli light-stress analysis a 34-gene filtered phosphate table and a
coculture table with 82% negative log2FC (Aharonovich 2016 MED4, which carries 3 caveats and
265 genes with |log2FC| > 10) were caught only late, after the checks had been hand-rolled three
times. The KG now curates caveats and precomputes table statistics. The explorer surfaces them
where experiments are chosen (`list_experiments`), where values are read (warnings on the DE,
enrichment and `gene_response_profile` tools), and in one pre-flight check against the
analysis's target genes (new tool `de_table_qc`).

The explorer commitment in KG spec §6.1 holds: this surface ships with the first KG build that
carries `data_caveats`, because published inflated values stay in the graph (line B) and sort
to the top of DE results.

Mode: **A for `de_table_qc`** (new tool, full KG iteration) **+ B for the 7 extensions**
(`list_experiments`, `list_filter_values`, `differential_expression_by_gene`,
`differential_expression_by_ortholog`, `gene_response_profile`, `pathway_enrichment`,
`cluster_enrichment`). Additive; no `mcp_min_version` bump.

## Out of Scope

- 2d.6 gene × contrast call matrix (up / ns / down / undefined). `de_table_qc` never makes calls.
- `exclude_low_signal` on the enrichment tools (changes the background; separate design).
- Per-array gene universes; probe maps (KG §10).
- KG-side precompute of paralog counts (query time is ≤ 0.5 s per organism; revisit only if it
  grows).
- Any threshold or verdict ("usable" / "bad"); KG §6.7.3.

## Status / Prerequisites

- [x] KG spec complete: `second_multiomics/docs/superpowers/specs/2026-11-18-de-table-quality-design.md`
  (Decided 2026-11-19; explorer commitments §6.1, §6.7, §10, §11)
- [x] KG changes landed: build 2026-11-25T07:39Z (`0d81737f`, KG `main`)
- [x] Scope reviewed with user (design conversation 2026-11-25; decisions D1–D8 below)
- [x] Result-size controls decided
- [x] Cypher verified against live KG (Step 3)
- [ ] KG rebuild absorbed on `main` (separate session, absorb only) — **Phase 2 starts after**
- [x] Spec frozen (user approval 2026-11-25)

### Decisions

| # | Decision | By |
|---|---|---|
| D1 | Ship the whole KG §6.7 surface together with `de_table_qc` (option B); 2d.6 stays separate | user |
| D2 | `de_table_qc` is a **separate tool** taking `locus_tags`; the new KG fields also go on `list_experiments` | user |
| D3 | `exclude_low_signal` on the DE tools and `gene_response_profile` (default off) | user |
| D4 | Paralog hints: **collapsed** (target missing, paralog reported) and **duplicated** (paralog pair with identical values) reported separately, table-wide and per target; counts by default, locus tags under `verbose` | user |
| D5 | Paralog hints cover proteomics as well as microarray; duplication runs on every platform (RNA-seq included, see KG facts) | user + data |
| D6 | No thresholds, no verdicts — raw counts and statistics only | KG §6.7.3 |
| D7 | `de_table_qc` never returns a target gene's log2FC, p-value or status | user (blind Plan step) |
| D8 | Rows stay one per experiment × time point; a per-target rollup `by_target` goes in the envelope with **all** targets, least-covered first, no cap | user |
| D9 | **One organism per call** (`metabolites_by_gene` pattern): inferred from the tags, a mixed batch raises; scope = that organism's DE experiments, narrowed to `experiment_ids` when given (ids of other organisms → `not_matched_experiments`) | user |

**Accepted reveal (D7 note):** in a significant-only table "targets reported" equals "targets
significant". The spock template treats the presence count as free to look at; the docs say so
plainly so a stricter analysis can skip the per-target fields.

### Calls made by the spec author (check while reading)

- C1. Caveat warning scope (§ Extensions 4) = experiments that **contributed rows** (DE,
  `gene_response_profile`) or **tests** (enrichment), not every experiment the filters reach.
- C2. Table-wide collapse count counts **genes** (`absent_genes_with_reported_paralog`), not
  pairs: one MIT9313 family alone gives 300 pairs. Identical values count **groups**
  (connected components of identical pairs).
- C3. Duplication excludes `log2_fold_change = 0` ties; coincidences in rounded tables stay
  visible (no rounding heuristic).
- C4. `list_experiments` carries the statistics as a verbose `table_stats` list (non-time-course
  rows have no `timepoints` list); `de_table_qc` is where they are compact.
- C5. `exclude_low_signal` on `gene_response_profile` drops edges; precomputed ranks are not
  recomputed (docs say so).
- C6. Paralog group level is chosen **per organism**: Cyanorak curated (`specificity_rank` 0)
  when the organism has any rank-0 membership, else eggNOG family level (rank 1). Verified:
  every Prochlorococcus and marine Synechococcus DE organism has Cyanorak; Alteromonas,
  Ruegeria, Pseudomonas, Shewanella, Marinobacter and freshwater Synechococcus do not.
- C7. `de_table_qc` fetches all rows in scope (one organism, ∩ `experiment_ids`; largest
  organism MED4 = 83 rows) and pages in the api layer; the envelope and `by_target` come from
  the full scope, so `total_matching` equals the row count by construction.
- C8. MCP default `limit` = 50 (rows are small, and an organism-wide MED4 check is 83 rows).

## Use cases

- **Plan step of an analysis:** `resolve_gene` / `genes_by_function` / `genes_by_homolog_group` →
  locus tags → **`de_table_qc(locus_tags=…)`** → pick experiments (drop caveated, check
  `absent_gene_means`, check paralog flags) → `differential_expression_by_gene(experiment_ids=…)`
  or `pathway_enrichment(experiment_ids=…)`.
- **After `list_experiments`:** experiments already chosen → `de_table_qc(locus_tags=…,
  experiment_ids=…)`.
- **Cross-strain (part B):** one call per strain (D9); orthologs via `gene_homologs` /
  `genes_by_homolog_group` first.
- **`list_experiments(exclude_data_caveats=[…])`** when choosing experiments without targets.

## KG dependencies

| Element | Use |
|---|---|
| `Experiment.data_caveats` (str[], dense `[]` on the 193 DE experiments, absent elsewhere) | rows, filters, warnings |
| `Experiment.fold_change_provenance` (str[], dense on DE) | rows, filter, `experiments[]` entries |
| `Experiment.fold_change_type` (str), `data_caveats_reviewed_on` (str, ISO), `data_notes` (sparse str), `low_signal_basis` (sparse str) | rows |
| `Experiment.time_point_negative_fractions`, `_median_log2fc`, `_max_abs_log2fc`, `_large_fc_not_significant`, `_extreme_fc_count`, `_low_signal_count` (arrays parallel to `time_point_orders`; `[]` or absent on non-DE — read with `coalesce(…, [])`) | statistics |
| `Experiment.time_point_orders`, `_labels`, `_hours`, `_totals` (existing) | time-point frame |
| `Changes_expression_of.time_point_order`, `log2_fold_change`, `adjusted_p_value`, `low_signal_reason` (sparse; absent everywhere today) | presence, duplication, low-signal |
| `Gene_in_ortholog_group` → `OrthologGroup.specificity_rank` | paralog groups (C6) |
| `ExperimentHasClusteringAnalysis` (Experiment → ClusteringAnalysis; 15 of 26 analyses — the other 11 are the bioinformatic genomic-island analyses, no DE table) | `cluster_enrichment` caveat warning |
| `ControlledVocabulary` nodes for `data_caveats`, `fold_change_provenance`, `fold_change_type`, `low_signal_basis`, `low_signal_reason` (with `value_descriptions` as `"value: text"`) | `list_filter_values`, `caveat_descriptions` |

### KG facts (verified live, build 2026-11-25T07:39Z)

| Fact | Value |
|---|---|
| DE experiments | 193: RNASEQ 74, PROTEOMICS 80, MICROARRAY 31, EXOPROTEOMICS 8 |
| `data_caveats` | 17 caveated: `fold_change_inflated_at_low_counts` 12, `table_may_be_a_different_comparison` 4, `conditions_not_normalized_to_each_other` 2, `comparison_direction_unclear` 1, `no_biological_replicates` 1 |
| `fold_change_provenance` | `significance_rule_differs_from_paper` 12, `computed_by_kg` 11, `sign_reversed_by_kg` 8 |
| `fold_change_type` | `log2` 177, `signed_linear` 16 (CV also lists `linear`). `log2_fold_change` is log2 on every edge; the field describes the source table |
| `data_caveats_reviewed_on` | all 193, `2026-11-19` · `data_notes` on 61 |
| Low signal | `low_signal_basis` and edge `low_signal_reason` absent everywhere; `time_point_low_signal_count` stored as `[0, …]` anyway → read as **not assessed** (`None`) when basis absent |
| Arrays | equal length on all 193 DE experiments (149 single time point); no DE edge points to a gene of another organism (coculture-safe) |
| table_scope × omics | all_detected_genes: PROT 78, RNASEQ 28, MICRO 9, EXOPROT 8 · filtered_subset: MICRO 13, RNASEQ 9 · significant_any_timepoint: MICRO 4, RNASEQ 5 · significant_only: RNASEQ 32, MICRO 5, PROT 2 |
| Paralogs (C6 rule) | MED4: 25 groups / 38 pairs (rank 0) · MIT9313: 58 / 428, one family 300 pairs · HOT1A3: 108 / 215 (rank 1) · 83-1: 113 / 156 (rank 1). hli: PMM0815 ↔ PMM1396 |
| Identical-value pairs | Lindell phage microarray (MED4): PMM0815/1396, 0816/1397, 0817/1398, 0818/1399 identical at all 8 time points; same four pairs identical in the MED4 low-salinity RNA-seq table. Whole KG ≈ 185 pairs (PROT 89, RNASEQ 63, MICRO 33) |

---

## Tool Signature

```python
@mcp.tool(
    tags={"expression", "quality", "batch"},
    annotations={"readOnlyHint": True},
)
async def de_table_qc(
    ctx: Context,
    locus_tags: Annotated[list[str], Field(
        description="Target genes to check the DE tables against (locus tags of ONE "
                    "organism, e.g. ['PMM0815', 'PMM1396']). Only presence is reported, "
                    "never values.",
        min_length=1,
    )],
    organism: OrganismFromTagsSingleParam = None,
    experiment_ids: Annotated[list[str] | None, Field(
        description="Check only these experiments (must be DE experiments of the targets' "
                    "organism; others go to not_matched_experiments). Default: all of them.",
    )] = None,
    treatment_type: TreatmentTypeParam = None,
    background_factors: BackgroundFactorsParam = None,
    omics_type: OmicsTypeParam = None,
    table_scope: Annotated[list[str] | None, Field(
        description="Restrict to these table scopes. Valid values: "
                    "list_filter_values(filter_type='table_scope').",
    )] = None,
    publication_dois: PublicationDoisParam = None,
    summary: SummaryParam = False,
    verbose: VerboseParam = False,
    limit: LimitParam = 50,
    offset: OffsetParam = 0,
) -> DeTableQcResponse:
    """Check DE tables against target genes before reading any values: per experiment × time
    point, the KG's caveats and table statistics, how many targets the table reports, what a
    missing gene means there, and paralog hints (collapsed or duplicated rows). No values, no
    thresholds. Routing: pick experiment_ids from here, then differential_expression_by_gene or
    pathway_enrichment; caveat meanings in caveat_descriptions or
    list_filter_values('data_caveats'); docs://analysis/expression."""
```

(Exact param aliases follow `mcp_server/params.py`; reuse the `table_scope` description used by
`list_experiments` if one exists there.)

## Result-size controls

### Option B: batch input, bounded output

#### Summary mode (envelope; always returned, from the full scope)

| Field | Type | Description |
|---|---|---|
| `organism_name` | str \| None | the one organism (None when no tag is found) |
| `total_matching` | int | experiment × time point rows in scope |
| `experiment_count` | int | distinct experiments in scope |
| `targets_found` | int | input tags that exist as genes |
| `by_data_caveat` | list[{data_caveat, count}] | experiments per caveat, count desc |
| `by_fold_change_provenance` | list[{fold_change_provenance, count}] | experiments per value |
| `by_table_scope`, `by_omics_type`, `by_absent_gene_means` | list[{value, count}] | rows per value |
| `unreviewed_experiment_count` | int | in scope, no `data_caveats_reviewed_on` |
| `caveat_descriptions` | dict[str, str] | one copy of the description of each caveat present in scope (from `ControlledVocabulary.value_descriptions`) |
| `by_target` | list[ByTarget] | **all** found targets, no cap (D8) |
| `targets_never_reported` | list[str] | found, in scope, no edge in any row (= `by_target` with `tables_reported = 0`) |
| `not_found` | list[str] | no Gene with that locus tag |
| `not_matched` | list[str] | gene exists but the organism has no DE experiment in scope (then every found tag, zero rows) |
| `not_found_experiments` / `not_matched_experiments` | list[str] | `experiment_ids` unknown / known but not a DE experiment of the targets' organism |
| `warnings` | list[str] | closed-vocab values; caveated experiments in scope; case-mismatch tags |
| `returned`, `truncated`, `offset` | | standard |

`ByTarget = {locus_tag, tables_in_scope, tables_reported, tables_low_signal,
tables_duplicated_with_paralog, tables_missing_with_reported_paralog}`. A "table" = one row
(experiment × time point). `tables_low_signal` is `None` when no table in scope has
`low_signal_basis`. Sort: `tables_reported` asc, then
`tables_missing_with_reported_paralog + tables_duplicated_with_paralog` desc, then `locus_tag`.

#### Detail mode (rows)

One row per experiment × time point. **Sort:** `experiment_id`, `timepoint_order`.
**Default limit:** 50 (MCP), `None` (api).

**Compact:**

| Field | Rule |
|---|---|
| `experiment_id`, `experiment_name`, `publication_doi`, `omics_type`, `table_scope`, `treatment_type` | Experiment (organism is in the envelope) |
| `timepoint`, `timepoint_order`, `timepoint_hours` | Experiment arrays `[i]`; hours `-1.0 → None` |
| `data_caveats`, `fold_change_provenance`, `fold_change_type`, `data_caveats_reviewed_on` | Experiment (repeated per time point) |
| `reported_gene_count` | `time_point_totals[i]` |
| `negative_fraction`, `median_log2fc`, `max_abs_log2fc`, `large_fc_not_significant_count`, `extreme_fc_count` | statistics arrays `[i]` |
| `low_signal_count` | `time_point_low_signal_count[i]` if `low_signal_basis` present, else `None` |
| `absent_gene_means` | derived (table below) |
| `targets_total` | found targets (same on every row; kept so a row reads on its own) |
| `targets_reported` | targets with an edge at this time point |
| `targets_low_signal` | reported targets whose edge has `low_signal_reason`; `None` when basis absent |
| `paralog_identical_groups` | table-wide: connected groups of paralogs with identical `log2_fold_change` and `adjusted_p_value` (null = null) at this time point, excluding `log2_fold_change = 0` |
| `absent_genes_with_reported_paralog` | table-wide, **`all_detected_genes` tables only** (else `None`): genes with ≥ 1 paralog, absent at this time point, while a paralog is reported |
| `targets_duplicated_with_paralog` | reported targets that are in an identical-value group |
| `missing_targets_with_reported_paralog` | missing targets with a paralog reported at this time point (every platform and scope; read with `absent_gene_means`) |

**Verbose adds:** `data_notes`, `table_scope_detail`, `low_signal_basis`, `missing_targets:
list[str]`, `target_paralog_flags: list[{locus_tag, paralog, kind}]` (`kind` ∈ `duplicated` /
`collapsed`), `paralog_identical_group_members: list[list[str]]` (capped at 20 groups) +
`paralog_identical_group_members_truncated: bool`.

No row carries a target's value, p-value or status (D7).

### `absent_gene_means` (derived, closed set)

| table_scope | RNASEQ | MICROARRAY | PROTEOMICS / EXOPROTEOMICS |
|---|---|---|---|
| `all_detected_genes` | `not_detected` | `not_on_array` | `not_detected` |
| `significant_only`, `significant_any_timepoint` | `not_significant` | `not_significant_or_not_on_array` | `not_significant_or_not_detected` |
| `filtered_subset` | `outside_published_subset` | `outside_published_subset` | `outside_published_subset` |
| other / null | `unknown` | `unknown` | `unknown` |

Dict in the api layer keyed on `(table_scope, omics_type)`; unit test pins it; `-m kg` test
asserts no live DE experiment maps to `unknown`. Value meanings in the tool YAML and
`docs://analysis/expression`.

## Special handling

- **Multi-query orchestration (api):** 1) target resolution (found / not_found / organism per
  tag; more than one organism among found tags → `ValueError` naming each organism and its
  tags), 2) scope + statistics + presence (one row per experiment × time point), 3) identical-value
  pairs over the scoped experiments, 4) target paralogs + their hits in scope, 5) table-wide
  absent-with-paralog counts over scoped `all_detected_genes` experiments, 6) caveat descriptions
  from `ControlledVocabulary` (only when a caveat is present). Api merges by
  `(experiment_id, timepoint_order)`, builds identical groups with union-find over pairs,
  computes `by_target` and the envelope from all rows, then pages (C7). Queries 3–5 are skipped
  when scope is empty.
- **Organism gate (D9, `metabolites_by_gene` pattern):** `organism` given → must resolve to one
  organism, and `_validate_locus_tags_in_organism` raises on a known tag from another organism.
  Omitted → inferred from the found tags; a mixed batch raises. Every tag unknown → zero rows,
  `organism_name = None`, `not_found` = all tags (no raise).
- **Empty data layer:** genome-only organism tags (e.g. `SOI86_RS00005`, MIT1314) → `not_matched`,
  zero rows, well-formed envelope. All tags not found → zero rows, `not_found` filled.
- **Caching:** the paralog map per organism is static per KG build; no cache in v1 (queries are
  ≤ 0.5 s).
- No Lucene; no grouping (one organism per call).

---

## Implementation Order

| Step | Layer | File | What |
|---|---|---|---|
| 1 | Query builder | `kg/queries_lib.py` | `build_de_table_qc_targets`, `build_de_table_qc`, `build_de_table_qc_identical_pairs`, `build_de_table_qc_target_paralogs`, `build_de_table_qc_absent_with_paralog`; extend `build_list_experiments` (+ `_summary`), DE by gene / by ortholog builders (`low_signal_reason`, `exclude_low_signal`, caveat fields on experiment breakdowns), `build_gene_response_profile*` (`exclude_low_signal`), a shared `build_experiment_caveats(experiment_ids)` for warnings |
| 2 | API | `api/functions.py` | `de_table_qc()`; `_ABSENT_GENE_MEANS`; `_caveat_warning(conn, experiment_ids)` shared by the 5 value tools; `list_experiments` / `list_filter_values` / DE / profile / enrichment extensions |
| 3 | Exports | `api/__init__.py`, `multiomics_explorer/__init__.py` | `de_table_qc` |
| 4 | MCP wrapper | `mcp_server/tools.py` | `DeTableQcResult`, `DeTableQcByTarget`, `DeTableQcResponse`, wrapper; new fields on `ExperimentResult`, `ListExperimentsResponse`, `ExpressionRow`, `ExpressionByExperiment`, `DifferentialExpressionByGeneResponse`, `DifferentialExpressionByOrthologTopExperiment`, `DifferentialExpressionByOrthologResponse`, `GeneResponseProfileResponse` |
| 5–7 | Unit tests | `test_query_builders.py`, `test_api_functions.py`, `test_tool_wrappers.py` | `EXPECTED_TOOLS` += `de_table_qc` |
| 8 | Integration | `tests/integration/test_mcp_tools.py` + `edge_cases/scenarios.py` | smoke + `de_table_qc_scenarios()` |
| 9 | Regression | `tests/regression/test_regression.py` | `TOOL_BUILDERS` += `de_table_qc`; regen goldens for the 7 extended tools |
| 10 | Eval cases | `tests/evals/cases.yaml` | below |
| 11 | About content | `inputs/tools/de_table_qc.yaml` (new) + YAMLs of the 7 extended tools | regen with `--live-vocab` |
| 12 | Docs | `CLAUDE.md` tool table + count 43 → 44; `references/analysis/expression.md`; `start_here` routing | |

---

## Query Builder

**File:** `kg/queries_lib.py`. All five `de_table_qc` builders verified against the live KG
(build 2026-11-25T07:39Z).

### `build_de_table_qc_targets(*, locus_tags)` — verified

```cypher
UNWIND $locus_tags AS lt
OPTIONAL MATCH (g:Gene {locus_tag: lt})
WITH collect(DISTINCT g) AS genes, collect(CASE WHEN g IS NULL THEN lt END) AS not_found
RETURN not_found,
       [g IN genes | {locus_tag: g.locus_tag, organism_name: g.organism_name}] AS found
```
Verified: 6 MED4 hli tags + `NOPE_1` + `ACZ81_09590` → `not_found = ['NOPE_1']`, 7 found, 2
organisms. Always one row.

### `build_de_table_qc(*, locus_tags, organism_name, experiment_ids, treatment_type, background_factors, omics_type, table_scope, publication_dois)` — verified

`organism_name` is the single resolved organism (api passes it; the builder never infers).
RETURN keys: `experiment_id, experiment_name, organism_name, publication_doi, omics_type,
table_scope, treatment_type, timepoint, timepoint_order, timepoint_hours, data_caveats,
fold_change_provenance, fold_change_type, data_caveats_reviewed_on, low_signal_basis,
reported_gene_count, negative_fraction, median_log2fc, max_abs_log2fc,
large_fc_not_significant_count, extreme_fc_count, low_signal_count_raw, target_tags,
reported_targets, low_signal_targets, data_notes, table_scope_detail` (always all; api trims for
compact). No `verbose` switch — the heavy fields are two short strings.

```cypher
MATCH (g:Gene) WHERE g.locus_tag IN $locus_tags AND g.organism_name = $organism_name
WITH g.organism_name AS org, collect(g) AS targets
MATCH (p:Publication)-[:Has_experiment]->(e:Experiment)
WHERE e.organism_name = org AND e.data_caveats IS NOT NULL
  AND ($experiment_ids IS NULL OR e.id IN $experiment_ids)
  AND ($omics_type IS NULL OR e.omics_type IN $omics_type)
  AND ($table_scope IS NULL OR e.table_scope IN $table_scope)
  AND ($treatment_type IS NULL OR any(t IN e.treatment_type WHERE t IN $treatment_type))
  AND ($background_factors IS NULL OR any(b IN coalesce(e.background_factors, []) WHERE b IN $background_factors))
  AND ($publication_dois IS NULL OR p.doi IN $publication_dois)
OPTIONAL MATCH (e)-[r:Changes_expression_of]->(t:Gene) WHERE t IN targets
WITH org, p, e, targets,
     collect(CASE WHEN r IS NOT NULL THEN
       {lt: t.locus_tag, tpo: r.time_point_order, ls: r.low_signal_reason} END) AS hits
UNWIND range(0, size(e.time_point_orders) - 1) AS i
WITH org, p, e, targets, i, [h IN hits WHERE h.tpo = e.time_point_orders[i]] AS tp_hits
RETURN e.id AS experiment_id, e.name AS experiment_name, org AS organism_name,
       p.doi AS publication_doi, e.omics_type AS omics_type, e.table_scope AS table_scope,
       e.treatment_type AS treatment_type,
       e.time_point_labels[i] AS timepoint, e.time_point_orders[i] AS timepoint_order,
       CASE WHEN e.time_point_hours[i] = -1.0 THEN null ELSE e.time_point_hours[i] END AS timepoint_hours,
       e.data_caveats AS data_caveats, e.fold_change_provenance AS fold_change_provenance,
       e.fold_change_type AS fold_change_type,
       e.data_caveats_reviewed_on AS data_caveats_reviewed_on,
       e.low_signal_basis AS low_signal_basis,
       e.time_point_totals[i] AS reported_gene_count,
       e.time_point_negative_fractions[i] AS negative_fraction,
       e.time_point_median_log2fc[i] AS median_log2fc,
       e.time_point_max_abs_log2fc[i] AS max_abs_log2fc,
       e.time_point_large_fc_not_significant[i] AS large_fc_not_significant_count,
       e.time_point_extreme_fc_count[i] AS extreme_fc_count,
       e.time_point_low_signal_count[i] AS low_signal_count_raw,
       [x IN targets | x.locus_tag] AS target_tags,
       [h IN tp_hits | h.lt] AS reported_targets,
       [h IN tp_hits WHERE h.ls IS NOT NULL | h.lt] AS low_signal_targets,
       e.data_notes AS data_notes, e.table_scope_detail AS table_scope_detail
ORDER BY organism_name, experiment_id, timepoint_order
```

Verified (0.05–0.11 s; verified with the earlier multi-organism grouping, which the single
`$organism_name` equality only narrows): MED4 hli 6 tags → 83 rows / 37 experiments; HOT1A3
tags → 20 rows; `omics_type=['MICROARRAY']` → 35 rows, all MICROARRAY;
`table_scope=['significant_only']` → 25; `treatment_type=['light']` → 19; one `experiment_ids`
→ 1 row (Aharonovich MED4: neg 0.82, max |log2FC| 15.4, large-ns 291, extreme 265, 3 caveats);
unknown tag only → 0 rows. Filter no-ops: none (each filter reduced rows). `background_factors`
and `publication_dois` follow the `list_experiments` clauses (builder verifies one case each).

### `build_de_table_qc_identical_pairs(*, experiment_ids)` — verified

```cypher
MATCH (e:Experiment) WHERE e.id IN $experiment_ids
WITH e, CASE WHEN EXISTS { MATCH (:Gene {organism_name: e.organism_name})
          -[:Gene_in_ortholog_group]->(:OrthologGroup {specificity_rank: 0}) } THEN 0 ELSE 1 END AS prank
MATCH (e)-[r1:Changes_expression_of]->(g1:Gene)-[:Gene_in_ortholog_group]->
      (og:OrthologGroup {specificity_rank: prank})<-[:Gene_in_ortholog_group]-(g2:Gene)
      <-[r2:Changes_expression_of]-(e)
WHERE g1.locus_tag < g2.locus_tag AND r1.time_point_order = r2.time_point_order
  AND r1.log2_fold_change = r2.log2_fold_change AND r1.log2_fold_change <> 0
  AND coalesce(r1.adjusted_p_value, -1.0) = coalesce(r2.adjusted_p_value, -1.0)
RETURN e.id AS experiment_id, r1.time_point_order AS timepoint_order,
       collect(DISTINCT [g1.locus_tag, g2.locus_tag]) AS identical_pairs
ORDER BY experiment_id, timepoint_order
```
Verified: MED4 (37 experiments) 0.36 s, 10 rows — Lindell phage microarray hli pairs at all 8
time points, MED4 low-salinity RNA-seq the same pairs; MIT9313 0.25 s; HOT1A3 0.47 s.
Rows only where pairs exist; api defaults the rest to 0.

### `build_de_table_qc_target_paralogs(*, locus_tags, experiment_ids)` — verified

```cypher
MATCH (g:Gene) WHERE g.locus_tag IN $locus_tags
WITH g, CASE WHEN EXISTS { MATCH (:Gene {organism_name: g.organism_name})
          -[:Gene_in_ortholog_group]->(:OrthologGroup {specificity_rank: 0}) } THEN 0 ELSE 1 END AS prank
OPTIONAL MATCH (g)-[:Gene_in_ortholog_group]->(og:OrthologGroup {specificity_rank: prank})
               <-[:Gene_in_ortholog_group]-(p:Gene {organism_name: g.organism_name})
WHERE p <> g
WITH g, collect(DISTINCT p) AS paralogs
OPTIONAL MATCH (e:Experiment)-[r:Changes_expression_of]->(p) WHERE p IN paralogs AND e.id IN $experiment_ids
RETURN g.locus_tag AS locus_tag, [x IN paralogs | x.locus_tag] AS paralogs,
       collect(CASE WHEN r IS NOT NULL THEN
         {experiment_id: e.id, timepoint_order: r.time_point_order, paralog: p.locus_tag} END) AS paralog_hits
ORDER BY locus_tag
```
Verified (0.11 s): PMM0815 → [PMM1396]; PMM0817 → [PMM1398, PMM1135]; PMM1384 → [PMM1399,
PMM1118, PMM0818]; PMM0958 → [] (one row per found target, empty lists safe).

### `build_de_table_qc_absent_with_paralog(*, experiment_ids)` — verified

```cypher
MATCH (e:Experiment) WHERE e.id IN $experiment_ids AND e.table_scope = 'all_detected_genes'
WITH e.organism_name AS org, collect(e) AS exps
WITH org, exps, CASE WHEN EXISTS { MATCH (:Gene {organism_name: org})
          -[:Gene_in_ortholog_group]->(:OrthologGroup {specificity_rank: 0}) } THEN 0 ELSE 1 END AS prank
MATCH (g:Gene {organism_name: org})-[:Gene_in_ortholog_group]->(og:OrthologGroup {specificity_rank: prank})
      <-[:Gene_in_ortholog_group]-(p:Gene {organism_name: org})
WHERE p <> g
WITH org, exps, g, collect(DISTINCT p.locus_tag) AS paralogs
WITH org, exps, collect({g: g.locus_tag, ps: paralogs}) AS pmap
UNWIND exps AS e
MATCH (e)-[r:Changes_expression_of]->(x:Gene)
WITH e, pmap, r.time_point_order AS tpo, apoc.coll.toSet(collect(x.locus_tag)) AS rep
RETURN e.id AS experiment_id, tpo AS timepoint_order,
       size([m IN pmap WHERE NOT m.g IN rep AND any(q IN m.ps WHERE q IN rep)]) AS absent_genes_with_reported_paralog
ORDER BY experiment_id, timepoint_order
```
Verified: MED4 0.14 s / 36 rows; MIT9313 0.11 s; HOT1A3 0.11 s (the per-experiment
formulation took 6.4 s — keep this one). An all-detected time point with no edges yields no row;
api defaults to 0.

### `build_experiment_caveats(*, experiment_ids)` (shared, for warnings) — builder verifies

```cypher
MATCH (e:Experiment) WHERE e.id IN $experiment_ids AND size(coalesce(e.data_caveats, [])) > 0
RETURN e.id AS experiment_id, e.data_caveats AS data_caveats ORDER BY experiment_id
```
For `cluster_enrichment`: experiment ids come from
`(e:Experiment)-[:ExperimentHasClusteringAnalysis]->(ca {id: $analysis_id})`; an analysis with no
such edge (the 11 genomic-island analyses, built from no DE table) yields no warning; nothing to check.

**Variable scoping:** `build_de_table_qc` carries `org, p, e, targets` through both `WITH`
clauses and `i` through the last; the absent builder carries `pmap` through the `UNWIND`.

---

## Extensions to existing tools (Mode B)

### 1. `list_experiments`

- **Compact row:** `data_caveats: list[str] | None`, `fold_change_provenance: list[str] | None`,
  `fold_change_type: str | None`, `data_caveats_reviewed_on: str | None` (null without DE, like
  `table_scope`).
- **Verbose row:** `data_notes` (sparse), `low_signal_basis` (sparse), `table_stats:
  list[{timepoint, timepoint_order, timepoint_hours, reported_gene_count, negative_fraction,
  median_log2fc, max_abs_log2fc, large_fc_not_significant_count, extreme_fc_count,
  low_signal_count}]` on DE experiments (`low_signal_count` `None` without basis).
- **Filters:** `data_caveats: list[str] | None` (any of), `exclude_data_caveats: list[str] | None`
  (none of), `fold_change_provenance: list[str] | None` (any of). Closed-vocab warnings via
  `_CLOSED_VOCAB_PARAMS`. Non-DE experiments never match the any-of filters and always pass
  `exclude_data_caveats`.
  ```cypher
  -- verified: 17
  MATCH (e:Experiment) WHERE size(coalesce(e.data_caveats, [])) > 0 RETURN count(e)
  WHERE any(c IN coalesce(e.data_caveats, []) WHERE c IN $data_caveats)
  WHERE none(c IN coalesce(e.data_caveats, []) WHERE c IN $exclude_data_caveats)
  ```
- **Summary:** `by_data_caveat`, `by_fold_change_provenance`, `by_fold_change_type`,
  `unreviewed_count` (DE experiments without a review date).

### 2. `list_filter_values`

New `filter_type`: `data_caveats`, `fold_change_provenance`, `fold_change_type`,
`low_signal_basis` (node, `Experiment`), `low_signal_reason` (edge, `Changes_expression_of`),
from `ControlledVocabulary` with value descriptions; registry entries next to `control_timing`.
`low_signal_*` count 0 today (declared, not yet in use).

### 3. DE tools: fields

- `differential_expression_by_gene`: row `low_signal_reason` (compact, sparse); `experiments[]`
  (`ExpressionByExperiment`) += `data_caveats`, `fold_change_provenance`; envelope
  `low_signal_row_count`.
- `differential_expression_by_ortholog`: `top_experiments[]` += `data_caveats`,
  `fold_change_provenance`; envelope `low_signal_row_count`.

### 4. Caveat warnings (5 value tools)

`differential_expression_by_gene`, `differential_expression_by_ortholog`,
`gene_response_profile`, `pathway_enrichment`, `cluster_enrichment`. One warning per call when
an experiment that contributed rows / tests (C1) has caveats:
`"<n> experiment(s) in these results carry data caveats: <exp_id> (<caveat>, <caveat>); … — see
list_filter_values(filter_type='data_caveats') or de_table_qc."` First 10 experiments, then
`"… and <k> more"`. `fold_change_provenance` is not a warning.

### 5. `exclude_low_signal`

`exclude_low_signal: bool = False` on `differential_expression_by_gene`,
`differential_expression_by_ortholog`, `gene_response_profile`: `AND r.low_signal_reason IS NULL`
on the edge. Envelope `low_signal_excluded_count` when on. On the 2026-11-25T07:39Z build no edge has the flag; the next build adds level-column data, so
the filter is live from then; param doc: "absent flag = passed or not assessed; check the experiment's
`low_signal_basis`". `gene_response_profile` ranks are not recomputed (C5).

---

## API Function

**File:** `api/functions.py`

```python
def de_table_qc(
    locus_tags: list[str],
    organism: str | None = None,
    experiment_ids: list[str] | None = None,
    treatment_type: list[str] | None = None,
    background_factors: list[str] | None = None,
    omics_type: list[str] | None = None,
    table_scope: list[str] | None = None,
    publication_dois: list[str] | None = None,
    summary: bool = False,
    verbose: bool = False,
    limit: int | None = None,
    offset: int = 0,
    *,
    conn: GraphConnection | None = None,
) -> dict:
    """Check DE tables against target genes (presence only, never values).

    Returns dict with keys: organism_name, total_matching, experiment_count, targets_found,
    by_data_caveat, by_fold_change_provenance, by_table_scope, by_omics_type,
    by_absent_gene_means, unreviewed_experiment_count, caveat_descriptions, by_target,
    targets_never_reported, not_found, not_matched, not_found_experiments,
    not_matched_experiments, warnings, returned, truncated, offset, results.
    Raises ValueError: empty locus_tags; organism matches none / several; known tags span
    more than one organism; a known tag belongs to another organism than `organism`.
    """
```

Orchestration per Special handling. `low_signal_count` / `targets_low_signal` → `None` when
`low_signal_basis` is null. `summary=True` → `limit=0`. `_ABSENT_GENE_MEANS` and
`_caveat_warning` are module-level so the extensions share them.

---

## MCP Wrapper

**File:** `mcp_server/tools.py`. Models (all fields with `Field(description=…)` ≤ 250 chars, real
KG examples):

- `DeTableQcResult(SparseRow)` — compact + verbose fields above. Examples:
  `experiment_id` `'10.1038/ismej.2016.70_coculture_alteromonas_hot1a3_med4_rnaseq'`,
  `data_caveats` `['fold_change_inflated_at_low_counts']`, `absent_gene_means`
  `'not_significant_or_not_on_array'`. Presence-only fields say so (rubric).
- `DeTableQcTargetParalogFlag(BaseModel)` — `locus_tag`, `paralog`, `kind: Literal['duplicated', 'collapsed']`.
- `DeTableQcByTarget(BaseModel)` — the `ByTarget` fields.
- `DeTableQcResponse(BaseModel)` — envelope above; `results: list[DeTableQcResult]`.

Wrapper: thin, `ValueError → ToolError`, `await ctx.info(...)` with row and experiment counts.
Docstring as in Tool Signature (action verb, ends with `Routing:`).

---

## Tests

### Unit: query builder (`test_query_builders.py`)

```
TestBuildDeTableQcTargets: test_unwinds_locus_tags, test_returns_found_and_not_found
TestBuildDeTableQc: test_no_filters, test_organism_name_equality,
  test_{experiment_ids,omics_type,table_scope,treatment_type,background_factors,publication_dois}_filter, test_combined_filters,
  test_returns_expected_columns, test_order_by, test_restricts_to_de_experiments,
  test_hours_minus_one_to_null
TestBuildDeTableQcIdenticalPairs: test_rank_fallback_clause, test_excludes_zero_ties,
  test_null_p_equality, test_returns_expected_columns
TestBuildDeTableQcTargetParalogs: test_rank_fallback_clause, test_returns_expected_columns
TestBuildDeTableQcAbsentWithParalog: test_all_detected_only, test_returns_expected_columns
TestBuildExperimentCaveats
Extensions: list_experiments caveat filters (any / none / provenance) + summary keys + verbose
  table_stats columns; DE by gene low_signal_reason column + exclude_low_signal clause;
  by ortholog / profile exclude_low_signal clause
```

### Unit: API (`test_api_functions.py`)

```
TestDeTableQc: test_returns_dict, test_passes_params, test_creates_conn_when_none,
  test_importable_from_package, test_absent_gene_means_table (pins all cells),
  test_low_signal_none_without_basis, test_identical_groups_union_find (3 pairs → 1 group),
  test_by_target_sort_and_all_targets, test_targets_never_reported,
  test_not_found_vs_not_matched, test_organism_gate_raises, test_mixed_batch_raises,
  test_all_unknown_no_raise, test_other_organism_experiment_ids_not_matched, test_paging_after_envelope,
  test_summary_true_limit_zero, test_no_values_in_rows (no log2fc/padj/status keys),
  test_empty_scope_skips_paralog_queries, test_caveat_descriptions_only_present
Extensions: caveat warning (≤ 10 experiments + "and k more"; contributing-only), list_filter_values
  new types, list_experiments low_signal_count None without basis
```

### Unit: MCP wrapper (`test_tool_wrappers.py`)

```
TestDeTableQcWrapper: test_returns_dict_envelope, test_empty_results, test_params_forwarded,
  test_truncation_metadata, test_value_error_to_tool_error, test_verbose_fields_absent_in_compact
EXPECTED_TOOLS += "de_table_qc"
```

### Integration (`test_mcp_tools.py`, `-m kg`)

- MED4 hli tags (`PMM0815, PMM1396, PMM1404, PMM0817, PMM1384, PMM0958`): 83 rows, 37
  experiments; Lindell phage microarray rows have `paralog_identical_groups ≥ 1` and
  `targets_duplicated_with_paralog ≥ 2`; Aharonovich MED4 row has 3 caveats.
- No live DE experiment maps `absent_gene_means` to `unknown`.
- `low_signal_count` / `targets_low_signal` are `None` exactly on rows whose experiment has no
  `low_signal_basis`, and an int otherwise (holds before and after the level-column build).
- Mixed MED4 + HOT1A3 tags → `ToolError`; a MED4 call with a HOT1A3 `experiment_ids` entry →
  that id in `not_matched_experiments`.
- `list_experiments(data_caveats=[…all 5…])` → 17; `exclude_data_caveats` complement.
- `ControlledVocabulary` coverage picks up the 5 new properties.
- **Edge-case scenarios** (`de_table_qc_scenarios()`): all tags not found; genome-only organism
  tag (`SOI86_RS00005`) → `not_matched`; mixed found / not found; `experiment_ids` all not
  matched; filter that empties scope (`omics_type=['EXOPROTEOMICS']` with MED4 tags); `organism`
  mismatch → `ToolError`; mixed-organism batch → `ToolError`.

### Regression (`test_regression.py`)

`TOOL_BUILDERS["de_table_qc"] = build_de_table_qc`. `--force-regen` for the 7 extended tools
(new columns) and classify the diff (expected: added keys only).

### Eval cases (`cases.yaml`)

```yaml
- id: de_table_qc_med4_hli
  tool: de_table_qc
  desc: MED4 hli targets across all MED4 DE tables
  params: {locus_tags: [PMM0815, PMM1396, PMM1404, PMM0817, PMM1384, PMM0958]}
  expect: {min_rows: 50, columns: [experiment_id, timepoint_order, data_caveats, targets_reported, absent_gene_means]}
- id: de_table_qc_microarray_only
  tool: de_table_qc
  params: {locus_tags: [PMM0815, PMM1396], omics_type: [MICROARRAY]}
  expect: {min_rows: 1}
- id: list_experiments_caveated
  tool: list_experiments
  params: {data_caveats: [fold_change_inflated_at_low_counts]}
  expect: {min_rows: 10}
```

---

## About Content

- **New** `inputs/tools/de_table_qc.yaml` (`--skeleton de_table_qc`): examples (MED4 hli
  organism-wide; microarray-only with paralog flags verbose; `experiment_ids` from a prior
  `list_experiments` call), `verbose_fields`,
  chaining (`genes_by_function → de_table_qc → differential_expression_by_gene`), mistakes:
  - "targets_reported in a significant-only table = targets significant" (D7 note)
  - "absence means different things per table — read absent_gene_means"
  - "low_signal_count None = not assessed, not zero"
  - "paralog hints are an inference from ortholog groups and identical values, not a probe map"
  - "fold_change_provenance is what the KG did to the table, not a data problem"
  - "one organism per call — for several strains, call once per strain"
- **Updated** YAMLs: `list_experiments` (caveat filters, `table_stats`), `list_filter_values`,
  the 2 DE tools, `gene_response_profile`, the 2 enrichment tools (caveat warning; cluster
  analyses without an experiment link can't be checked).
- Build: `uv run python scripts/build_about_content.py --live-vocab`; then `--lint`;
  `refresh_examples.py --write de_table_qc` and `--check` for the extended tools.

---

## Documentation Updates

| File | What |
|---|---|
| `CLAUDE.md` | `de_table_qc` row (routing one-liner ≤ 700 chars); tool count 43 → 44 in the overview and MCP server instructions; `list_experiments` row mentions caveat filters |
| `references/analysis/expression.md` | new section "Before you trust a DE table": caveats vs provenance; the statistics and how `table_scope` changes their meaning; `absent_gene_means`; low signal (not assessed vs passed); paralog hints as inference; the D7 note; the Plan-step chain |
| `docs://guide/start_here` | routing line for "can I trust these DE tables for my genes" |
| `inputs/lint/kg_claims.yaml` | any KG number quoted in prose (e.g. caveated-experiment counts) |
| `docs/backlog.md` | delete 2d.5 and the §5 F explorer-surface line when shipped |
| `CHANGELOG.md` | `[Unreleased]` Added: `de_table_qc`; Changed: caveat fields / filters / warnings / `exclude_low_signal` |
