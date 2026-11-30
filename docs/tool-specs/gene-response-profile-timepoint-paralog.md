# Spec: `gene_response_profile` / `response_matrix` — breadth sort, time-point grain, paralog option (backlog 2d.13 + 2d.6)

Mode A (one MCP tool + its analysis utility). No KG change.

## Purpose

1. **2d.13 — breadth order.** Docs (tool docstring "broadest first", yaml,
   CLAUDE.md) promise rows sorted by response breadth; pass 1 sorts and pages
   by breadth but pass 2 ends `ORDER BY locus_tag`, so rows come back in
   locus-tag order. Fix the code, not the docs.
2. **2d.6a — time-point grain.** The profile collapses time points
   (`timepoints_up` / `timepoints_down` are counts); there is no way to see
   *which* time points responded, or to triage an untested time point.
3. **2d.6b — paralog option.** A target missing from a table while a paralog
   is reported there may be a collapsed probe / multi-mapped read, not a
   non-response. Opt-in, labelled inference, never the default.

Deferred (stays in backlog as the remainder of 2d.6): identical-value paralog
pairs collapsible for set-level counts in `gene_set_compare`.

## Use cases

- hli light-stress re-check: which time points of each light experiment did
  each hli respond at; which hli "non-responses" are really a paralog reported
  in its place (PMM0815 is missing from 10 microarray tables where its paralog
  is reported).
- `response_matrix(group_by='timepoint')` → gene × (experiment, time point)
  heatmap input.

## 1. Breadth order (2d.13)

Pass 1 already computes `groups_responded`, `experiments_responded`,
`timepoints_responded` and pages on them. Carry the three keys through pass 2
and end with
`ORDER BY groups_responded DESC, experiments_responded DESC, timepoints_responded DESC, locus_tag ASC, group_key ASC`.
The API pivot keeps first-seen gene order (dict insertion), so result order =
Cypher order (rows of one gene are contiguous because locus_tag precedes
group_key in the ORDER BY; the final ORDER BY is what guarantees order —
Cypher does not carry pass 1's ORDER BY through the second MATCH). Ties break
on locus_tag, so order and paging are deterministic across calls. No param
change.

**Zero-edge tail fix.** Genes with no surviving edge (filtered_out /
no_expression) come after all edge genes, in **input** order. Today the tail
iterates the envelope's `found_genes`, a `collect()` with no ORDER BY (index
order, not guaranteed), so `offset` paging over the tail can repeat or skip a
gene. Build the tail from the input `locus_tags` (first occurrence, filtered
to found genes) instead.

Verified against live KG: PMM1404 / PMM1390 / PMM0064 / PMM0370 come back
PMM1404 (26 responding experiment×time-point groups) first.

## 2. `group_by='timepoint'` (2d.6a)

New third value of the existing `group_by` param
(`'treatment_type' | 'experiment' | 'timepoint'`), api + MCP `Literal`.

- **Group key:** `"<experiment_id>|<time_point_order>"` (e.g.
  `"10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray|4"`).
  Order, not label: 3 experiments repeat a label at two orders
  (`acclimated`/`acclimated`, `mid-log phase` ×2, `4 days` ×2) — verified live.
- **Pass 1 / pass 2 key expr:**
  `e.id + '|' + coalesce(toString(r.time_point_order), 'na')`
  (`_group_key_expr` gains the `timepoint` branch; needs the edge alias).
  Without the coalesce a null order makes the whole key null and the envelope
  silently drops the group.
- **Null time points:** the live KG has none (0 null labels / orders over 355
  experiment × time-point pairs; every experiment lists its time points), but
  the code must not lose data if one appears: a null order keys as
  `<experiment_id>|na`; an experiment with null `time_point_orders` emits one
  total keyed `<experiment_id>|na`. `timepoint_hours` is often null today
  ("steady state", "acclimated") and is Optional. A fixture guard
  (`tests/integration/edge_cases/test_fixture_guards.py`) asserts 0 null
  edge orders and 0 edge orders missing from `time_point_orders`, so a
  rebuild that introduces them fails loudly instead of degrading.
- **Envelope `group_totals`:** per experiment, `UNWIND range(0, size(e2.time_point_orders)-1)`
  → one total per (experiment, order) with `experiments: 1`, `timepoints: 1`,
  `table_scopes: [e2.table_scope]`, plus `timepoint` (label),
  `timepoint_hours`, `experiment_id`. Verified live: all 355 experiment ×
  time-point pairs on edges have their label and order listed on the
  Experiment node (0 nulls, 0 unlisted).
- **Entry fields (timepoint grain only, sparse):** `experiment_id`,
  `timepoint`, `timepoint_order`, `timepoint_hours` (None when the KG has
  none) added to each `response_summary` entry. Existing count fields keep
  their meaning (`experiments_*` are 0/1, `timepoints_*` 0/1).
- **Triage** works unchanged per key: a time point with no edge for the gene →
  `groups_tested_not_responded` when its experiment is `significant_only` /
  `significant_any_timepoint`, else `groups_not_known`.
- **Size:** entries per gene = tested experiment × time points (up to ~350 in
  MED4). Docstring / yaml tell callers to pair it with `experiment_ids`.

All `group_by` validation messages list the three values.

## 3. `paralog_aware` (2d.6b)

New `paralog_aware: bool = False` on api + MCP (and `response_matrix`).

- **Paralog definition:** `de_table_qc`'s rule C6 — same organism, same
  ortholog group at the organism's paralog rank (`_qc_paralog_rank_expr`:
  Cyanorak rank 0 when the organism has any rank-0 membership, else rank 1).
  Reuse `build_de_table_qc_target_paralogs(locus_tags, experiment_ids)`; it
  returns per-target `paralog_hits` keyed by (experiment_id, timepoint_order).
- **Rule:** for each found gene, a group with no edge for the gene (one that
  would land in `groups_tested_not_responded` or `groups_not_known`) moves to a
  new `groups_paralog_reported` list when a paralog of the gene is reported in
  at least one of the group's experiments (timepoint grain: at that experiment
  × time point). All omics types and all table scopes (user decision; a
  missing gene with a reported paralog is ambiguous in any table).
- Groups where the gene has edges are untouched (a gene tested in some of a
  treatment group's experiments but missing from another is not re-labelled —
  use `group_by='experiment'` for that).
- **Output:** `groups_paralog_reported: list[str]` on each row and
  `paralog_reported: {group_key: [paralog locus_tags]}` naming who was
  reported — both present only when `paralog_aware=True` (sparse, like
  `low_signal_excluded_count`). Off = output byte-identical to today.
- **Needs** each group's experiment ids: `group_totals` entries gain
  `experiment_ids` (all three grains; internal, not surfaced).
- Extra query only when `paralog_aware=True` and some gene has a missing group.

Verified live: 11 MED4 hli genes are missing from 1–12 significant-only /
filtered tables in which a paralog is reported (MICROARRAY and RNASEQ).

## 4. `response_matrix`

- New `group_by: Literal['treatment_type','experiment','timepoint'] = 'treatment_type'`
  (used when `group_map` is None; today it is hard-wired to treatment_type) and
  `paralog_aware: bool = False`, both forwarded to the profile.
- Cell vocabulary gains `'paralog_reported'` (only with `paralog_aware=True`).
  Precedence: a group in `groups_paralog_reported` → `'paralog_reported'`.
- With `group_map`: a label whose experiments have no edge for the gene →
  `'paralog_reported'` when any of them is in the gene's
  `groups_paralog_reported`, else today's not_responded / not_known rule.
- `group_by='timepoint'` with `group_map` → `ValueError` (labels span
  experiments with different time points).
- `group_by='timepoint'`: columns are the group keys;
  `df.attrs["timepoints"] = {key: {experiment_id, timepoint, timepoint_order, timepoint_hours}}`.
- `gene_set_compare` forwards `group_by` / `paralog_aware`;
  `'paralog_reported'` is not a responding value.

## Layers

| Layer | Change |
|---|---|
| `kg/queries_lib.py` | `_group_key_expr` timepoint branch; pass-2 carries sort keys + new ORDER BY; envelope group_totals timepoint UNWIND + `experiment_ids` / `timepoint` / `timepoint_hours` / `experiment_id`; detail RETURN adds `timepoint`, `timepoint_order`, `timepoint_hours`, `experiment_id` for timepoint grain. |
| `api/functions.py` | `group_by` validation; timepoint entry fields; `paralog_aware` rule via `build_de_table_qc_target_paralogs`; docstring. |
| `analysis/expression.py` | `response_matrix` / `gene_set_compare` params + cell + attrs. |
| `mcp_server/tools.py` | `group_by` Literal + description; `paralog_aware` param; `GeneResponseGroupSummary` optional timepoint fields; `GeneResponseProfileResult` optional `groups_paralog_reported`, `paralog_reported`. |
| docs | `inputs/tools/gene_response_profile.yaml` (example with `group_by='timepoint'` + `experiment_ids`, mistake about paralog_reported being an inference), `references/analysis/expression.md` (matrix grain + new cell), CLAUDE.md row (time-point grain, paralog option), CHANGELOG. |

## Tests

- Builders: timepoint key expr (incl. the `'na'` coalesce) + group_totals UNWIND (incl. null `time_point_orders`); pass-2 ORDER BY keys;
  `experiment_ids` in group_totals; invalid group_by raises.
- API: breadth order preserved through the pivot (mock rows out of
  locus-tag order); zero-edge tail follows input order when the mocked
  `found_genes` comes back shuffled, and offset paging over the tail neither
  repeats nor skips; timepoint entry fields; triage per time point;
  paralog rule (missing group + paralog hit → moved; hit in a group with edges
  → untouched; flag off → no new keys, no extra query).
- Matrix: `group_by` passthrough; `'paralog_reported'` cell incl. group_map
  path; timepoint + group_map raises; `attrs["timepoints"]`.
- Wrapper: Literal accepts 'timepoint'; new optional fields serialize.
- KG integration: live breadth order on the 4-gene set; `group_by='timepoint'`
  on PMM1390 + the msb4100087 N-deprivation experiment → 6 keys, orders 1..6,
  up at 3..6; `paralog_aware` on PMM0815 → at least one
  `groups_paralog_reported` under `group_by='experiment'`.
- Edge-case scenarios: timepoint grain on a gene with no edges; paralog_aware
  on a gene with no paralogs.
- Regression: goldens for gene_response_profile (row order changes — 2d.13 is
  a declared order change; diff must be order-only).
