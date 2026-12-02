# DE asterisk marks + provenance surface (Mode B)

Status: FROZEN 2026-12-02 (D1–D4 as recommended). Backlog 2e.2, 2e.3, 2e.5, 2e.6.
Origin: spock open-items doc (`spock_osnat/docs/superpowers/specs/2026-12-01-open-items-synced-release.md`),
items E9 / E10 / X1. KG side live since build 2026-12-02T10:10Z (absorbed fd5561c7).
Target: explorer alpha.7. No KG change needed.

## Why

- 23 experiments (8 papers) print asterisks, not p-values. Their DE rows now have `padj = null`;
  the KG keeps the mark on the edge (`significance_mark`, `adjusted_p_value_below`) but the
  explorer does not return it, and nothing in a DE result says why `padj` is null.
- `fold_change_provenance` (the KG changed the paper's values / call) is on experiment rows, but
  unlike `data_caveats` it gets no `warnings` line and no descriptions in `de_table_qc`. 12
  experiments call significance by a different rule than the paper; a reader comparing counts
  with the paper is misled.
- `de_enrichment_inputs` skips null-`padj` rows when building per-gene `DEStats`, so genes in
  those 23 experiments (and on the 57,864 edges with no p-value at all) lose their DE stats on
  enrichment `GeneRef`s. The ORA itself is unaffected.

## Changes (4 tools + 1 analysis utility)

### 1. `differential_expression_by_gene` — two sparse row fields (2e.6)

- Detail query (compact, both modes): `r.significance_mark AS significance_mark`,
  `r.adjusted_p_value_below AS adjusted_p_value_below`.
- API pops each when null (as `low_signal_reason`), so they appear only on the 23 experiments.
  `significance_mark` 0 is kept (0 = unmarked, distinct from "not an asterisk table").
- Pydantic row fields, `int | None` / `float | None`, descriptions (≤ 250 chars):
  - `significance_mark`: "Asterisks the source table printed (0 = unmarked); only on experiments whose paper marks
    significance instead of printing p-values. Compare marks within one experiment."
  - `adjusted_p_value_below`: "q bound the gene's mark certifies (the paper reports q below it). An inequality, not a
    p-value: filter with <=, never sort or combine. Only on marked rows."
  - `padj` description: "Null if not computed" → "Null when the source reports no p-value
    (e.g. asterisk-marked tables: see significance_mark)."
- No new filter (agreed in X1: no `padj_below`).
- **Envelope (D4):** each `experiments[]` entry gains sparse `rows_by_significance_mark:
  {"0": n, "1": n, …}` (string keys, ascending mark), only on tagged experiments, absent
  elsewhere, in compact and verbose. It is what a `summary=True` caller sees of the marks, e.g.
  Tolonen N-deprivation: `{"0": 9308, "1": 249, "2": 619}` against 619 significant rows, so the
  249 `*` rows sit inside `not_significant`. Per experiment only: marks are not comparable across
  papers (Biller 2018's only mark `***` = q < 0.1), so there is no top-level rollup and no
  per-time-point one.
  Builder `build_differential_expression_by_gene_summary_by_experiment`: per time point
  `collect(r.significance_mark) AS tp_marks` (nulls drop out), per experiment
  `apoc.coll.frequencies(apoc.coll.flatten(collect(tp_marks))) AS rows_by_significance_mark`;
  API converts to the dict and drops it when empty. Counts respect the call's filters (like
  `rows_by_status`).

### 2. Provenance warning on the DE family + enrichment (2e.3 + 2e.2 warning half)

- Shared helper: `build_experiment_caveats` also returns `e.fold_change_provenance` and matches
  experiments with a caveat **or** a warned provenance value. `_caveat_warning` /
  `_format_caveat_warning` callers get a second, separate string:
  `"N experiment(s) in these results carry values the KG changed from the paper: <eid> (<values>); … — see list_filter_values(filter_type='fold_change_provenance') or de_table_qc."`
  Same 10-id cap and "… and N more" as the caveat warning; caveat wording unchanged.
- Warned values (**D1**): `adjusted_p_value_is_significance_mark`,
  `significance_rule_differs_from_paper`, `sign_reversed_by_kg`. Not `computed_by_kg` (11 experiments; the
  stored value's meaning is unchanged, only its derivation) — it stays in rows and descriptions.
- Tools that already emit the caveat warning get it automatically:
  `differential_expression_by_gene`, `differential_expression_by_ortholog`, `gene_response_profile`,
  `pathway_enrichment`, `cluster_enrichment` (+ their analysis-utility carriers).
- Verified live: 55 experiments match the extended WHERE (15 caveated, 43 with a warned
  provenance value).

### 3. `de_table_qc` — `provenance_descriptions` (2e.2)

- Envelope key `provenance_descriptions: {value: text}` for provenance values present in scope
  (all four values, incl. `computed_by_kg`), read from `ControlledVocabulary` `value_descriptions`
  exactly as `caveat_descriptions`. `{}` when none.
- Its own provenance warning points at `provenance_descriptions` (as the caveat one points at
  `caveat_descriptions`).

### 4. `de_enrichment_inputs` — keep null-`padj` rows (2e.5)

- `DEStats.padj: float | None`; drop the `padj is None` skip (keep the `log2fc is None` skip).
  `GeneRef.padj` is already optional; `_sort_gene_refs` sorts by rank, not padj.

## Decisions (taken 2026-12-02)

- **D1** warned provenance set = the three above (not `computed_by_kg`).
- **D2** mark fields in compact rows, sparse (tiny, needed exactly where padj is null).
- **D3** separate provenance warning line (a KG transformation is not a data problem); caveat
  wording unchanged.
- **D4** envelope: `experiments[].rows_by_significance_mark` on `differential_expression_by_gene`
  (sparse, per experiment). No other envelope key except `de_table_qc` `provenance_descriptions`;
  `warnings` gains a line on the five DE / profile / enrichment tools and `de_table_qc`.

## Verified against live KG (2026-12-02T10:10Z)

- PMM0246 (ntcA) in Tolonen N-deprivation: 12h / 24h / 6h `significant_up`, mark 2, bound 0.01;
  others mark 0, no bound; `padj` null on all.
- Mark × bound × status over the 93,015 tagged edges: every mark ≥ 1 has a bound; mark 0 never
  does; Biller 2018 / Coe 2024 use mark 3 as their only mark (bounds 0.1 / 0.01).
- Mark rollup (MED4, unfiltered): marks on all 12 tagged experiments, on none of the 25 untagged;
  Thompson iron starvation `{"0": 119, "1": 118, "2": 99}` vs 99 significant.
- Provenance counts: significance_mark 23, significance_rule_differs 12, computed_by_kg 11,
  sign_reversed 8.

## Docs / tests

- YAML: `differential_expression_by_gene` (fields, a mistake: "padj null ≠ not significant"),
  `de_table_qc` (`provenance_descriptions`). `docs://analysis/expression`: drop "the explorer
  does not return them yet"; name the warning. CHANGELOG Added lines. CLAUDE.md `de_table_qc` row
  mentions `provenance_descriptions`.
- Unit: builder columns + WHERE, API sparse pop + warning strings, wrapper fields, DEStats with
  null padj, mark rollup dict conversion + drop-when-empty. Integration: Tolonen exemplar row
  carries mark/bound; its `experiments[]` entry carries `rows_by_significance_mark` and an
  untagged experiment's doesn't; warning names a tagged experiment; `de_table_qc` `provenance_descriptions` non-empty. Regression goldens for
  `de_by_gene_*`, `de_table_qc_*`, enrichment move by the new fields / warning only.
- Edge cases: existing DE scenarios cover empty / not-found; no new degenerate input.
