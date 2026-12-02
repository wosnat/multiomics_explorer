# Tool spec: gene_set_enrichment (+ per-table DE background, multitest scope)

Status: FROZEN 2026-12-02 (approved by the user). Origin: spock open-items E1 (2026-12-02), backlog 2e.1.
Mode: one new tool (A) plus a cross-tool change to `pathway_enrichment` and
`cluster_enrichment` (B).

## Purpose

1. **`gene_set_enrichment`** — over-representation of the researcher's own
   gene sets (hli, ntcA targets, control sets) among the significant genes of
   each DE table × time point × direction. A thin sibling of
   `pathway_enrichment`: the same DE inputs, backgrounds, Fisher test, rows,
   envelope and warnings. The only difference is where the tested sets come
   from: the caller passes them instead of `genes_by_ontology`. This replaces
   the hand-built pipeline in hli `methods/hli_scoring.py` + `pipeline.py`
   (`main_background`, `run_fisher`, `bh`).
2. **`background='auto'`** (new default on the DE-based tools) — a per-table
   background:
   - for a full table (`all_detected_genes`), the genes it lists at that
     time point, as `table_scope` does today;
   - for a table selected by a rule (`significant_only`,
     `significant_any_timepoint`, `filtered_subset`), the organism's genes.

   Today `table_scope` takes such a table's rows as the background, so an
   "up" test asks up vs up + down: p = 1 on small tables, and most tests are
   skipped by the size filter without a warning.
3. **`p_adjust_across`** (option on all three tools) — what one BH correction
   runs over:
   - `'terms'` (today): all terms / sets tested against one foreground (one
     DE table × time point × direction, or one cluster);
   - `'tables'` (DE tools) / `'clusters'` (`cluster_enrichment`): one term's
     tests across every table × time point × direction (or cluster) in the
     call.

   With 2–3 custom sets, `'terms'` is nearly no correction, so the choice is
   made explicit.

## Out of scope

- hli-specific pieces: random size-matched sets, the per-experiment
  Bonferroni aggregate, and the `too_few` / `genome_wide_response` thresholds.
  They stay in the analysis.
- Per-set backgrounds that differ by set (one background per test, shared by
  every set — as in `pathway_enrichment`).
- Twin collapse (parked as 2d.6b).
- Changing `cluster_enrichment`'s background modes. It is not DE-based, so it
  gets only the shared names below.

## Use cases

- "Is my set (hli, 23 genes) over-represented among the up genes of each
  light-stress experiment, and in which?":
  `gene_set_enrichment(organism, experiment_ids, gene_sets={'hli': [...],
  'photosystem_II': [...]})`.
- Controls: several reference sets in one call, each with its own BH
  family (`p_adjust_across='tables'`).
- Chain: `list_experiments` / `de_table_qc` → pick `experiment_ids` →
  `gene_set_enrichment` → `differential_expression_by_gene` on the hits.
  Sets come from anywhere: `genes_by_ontology`, `genes_by_homolog_group`,
  `genes_in_cluster`, a paper list.

## KG dependencies

None new. DE rows via `de_enrichment_inputs` (`differential_expression_by_gene`
+ `list_experiments` for `table_scope`); the organism gene list (the query
`pathway_enrichment(background='organism')` already runs); one small builder
for set members' identity:

```cypher
// build_gene_set_members(locus_tags, organism_name) — verified 2026-12-02
MATCH (g:Gene {organism_name: $organism_name})
WHERE g.locus_tag IN $locus_tags
RETURN g.locus_tag AS locus_tag, g.gene_name AS gene_name, g.product AS product
ORDER BY locus_tag
```

Locus tags not returned → `not_found_genes`.

---

## Changes

### A. `background='auto'` (pathway_enrichment, gene_set_enrichment)

- **Rule:** per test, `table_scope` in (`all_detected_genes`) → the table's
  listed genes; otherwise → the organism's genes. A missing or unknown
  `table_scope` → the organism, with a warning naming the experiment.
- **Default:** `pathway_enrichment` default changes `'table_scope'` →
  `'auto'`. Results are unchanged on full tables. CHANGELOG under Changed:
  significant-only and filtered tables now test against the genome, and the
  old behaviour stays available as `background='table_scope'`.
- **`'annotated'`:** intersects with the `'auto'` universe (it intersects with
  the default universe today, so "annotated and quantified" becomes
  "annotated and in the auto background").
- **Mode used, per test:** stored as
  `inputs.cluster_metadata[cluster]["background_mode"]` (`table_scope` |
  `organism` | `annotated` | `explicit`).
  - The existing metadata merge puts it on every result row, and
    `explain().cluster_metadata` carries it.
  - `result.params["background_mode"]` keeps echoing the requested value
    (e.g. `'auto'`).
  - The envelope gains `by_background_mode` (tests per mode used).
- **Implementation:** in `de_enrichment_inputs`, keep the listed genes as
  today. The api function swaps per cluster by `cluster_metadata[...]
  ['table_scope']`. Shared helper `_resolve_de_background(inputs, background,
  conn)` used by both tools.

**Verified against the live KG (2026-12-02, scratch prototype):**
- The `'auto'` rule over hli's 29 MED4 experiments chose the same background
  as hli's `main_background` for all 1,284 matched tests (804 organism, 480
  table).
- With hli's 12 reference sets, `fisher_ora` p-values equal hli's
  `control_tests.csv` except 38 tests, all in Steglich 2006: the five tables
  the KG corrected in the 2026-12-02 paper-table review (X6), after hli ran.
- Today's `table_scope` on Lin 2016 (significant-only) gives backgrounds of
  1–29 genes, and a test of 8/8 vs 8/8 → p = 1.

### B. `p_adjust_across` (all three tools; `fisher_ora`)

- **Values:**
  - `'terms'`: BH across terms within each foreground (today).
  - `'tables'` on the DE tools, `'clusters'` on `cluster_enrichment`: BH
    across foregrounds for each term, over the (foreground, term) pairs that
    passed the size filter in this call. Any other value raises.
- **`fisher_ora`:** the primitive takes `p_adjust_across='terms' |
  'foregrounds'`, because it doesn't know whether its foregrounds are tables
  or clusters. The wrappers map `'tables'` / `'clusters'` → `'foregrounds'`
  and echo the wrapper's own value.
- **Defaults:** `pathway_enrichment` / `cluster_enrichment` = `'terms'`
  (unchanged); `gene_set_enrichment` = `'tables'`.
- **Recorded:** `result.params["p_adjust_across"]` (next to the existing
  `multitest_method: 'fdr_bh'`), echoed in the envelope.
- **`EnrichmentExplanation`:** gains `p_adjust_across`. Its `p_adjust`
  description and the narrative name the correction family; today they say
  "within this cluster's tests", which is wrong under `'tables'`.
- **Doc line:** under `'tables'` the family is the tables and time points of
  this call, so adding experiments changes `p_adjust`.

### C. Shared names on `cluster_enrichment`

- Each row gains `background_mode` (`cluster_union` | `organism` |
  `annotated` | `explicit`), plus `by_background_mode` and
  `p_adjust_across` (`'terms'` default | `'clusters'`).
- Its `background` values are unchanged (no `'auto'`: clusters have no
  table scope).

### D. New tool `gene_set_enrichment`

```python
def gene_set_enrichment(
    organism: str,
    experiment_ids: list[str],
    gene_sets: dict[str, list[str]],      # name -> locus_tags, >= 1 set
    direction: str = "both",
    significant_only: bool = True,
    background: str | list[str] = "auto", # 'auto' | 'table_scope' | 'organism' | list
    p_adjust_across: str = "tables",      # 'tables' | 'terms'
    min_gene_set_size: int = 1,
    max_gene_set_size: int | None = None,
    pvalue_cutoff: float = 0.05,
    include_nonsignificant: bool = True,
    timepoint_filter: list[str] | None = None,
    growth_phases: list[str] | None = None,
    *, conn=None,
) -> EnrichmentResult
```

- **Term table:** `term2gene` = one row per (set name, locus_tag found in
  the organism), with `term_id = term_name = set name`, plus `gene_name` /
  `product` from `build_gene_set_members`. Then the `pathway_enrichment` body
  from `de_enrichment_inputs` on: background, `fisher_ora`, the metadata
  merge, `signed_score`, `clusters_skipped`, and the caveat / provenance
  warnings. Factor the shared body into one private helper used by both,
  not a copy.
- **Validation:**
  - `gene_sets` must be non-empty, with no empty set and string locus tags;
    set names must be unique and non-empty.
  - `_validate_organism_inputs(organism, union_of_tags, experiment_ids)`
    raises on a mixed-organism batch.
  - `'annotated'` is not accepted (no ontology): raise.
  - `p_adjust_across` must be `'tables'` or `'terms'`: raise otherwise.
- **Not found:** `not_found_genes` is `{set_name: [locus_tags]}` for tags
  absent from the organism. A set left empty is listed in
  `empty_gene_sets` and not tested, with a warning.
- **Result:** the same `EnrichmentResult` class with `kind="gene_set"`, and
  `ontology=None`, `level=None`.
  - `EnrichmentResult.kind` and `EnrichmentExplanation.cluster_kind` widen
    to `Literal["pathway", "cluster", "gene_set"]`.
  - The two branches on `kind == "pathway"` treat `"gene_set"` the same
    way, so it gets the same DE envelope keys and narrative: the envelope
    block in `to_envelope` and the narrative in `EnrichmentExplanation`.
  - The accessors work as-is (`overlap_genes`, `background_genes`,
    `explain`, `to_compare_cluster_frame`).
  - The template repo never reads `.kind` (checked), so nothing breaks
    downstream.
- **MCP tool:** same parameters and envelope as `pathway_enrichment`
  (`summary`, `limit` default 25, `offset`; no `verbose`, as there).
  - Rows are `pathway_enrichment`'s row model plus `background_mode`,
    with `term_id` = `term_name` = the set name.
  - Sort: as `fisher_ora` (`p_adjust`, `cluster`, `term_id`). Under
    `'term'` the sort runs after the per-term correction.
  - Envelope adds `not_found_genes`, `empty_gene_sets` and
    `by_background_mode`, and drops the ontology-only keys
    (`term_validation`, trust echo).

## Docs

- `docs://analysis/enrichment` §9:
  - add `auto` as the DE default, with the rule and why;
  - fix the `table_scope` row ("the genes each experiment quantified" holds
    only for full tables);
  - add a short `p_adjust_across` section;
  - "Pathway kind" lines become "pathway and gene-set kinds".
- New tool YAML with one example (hli-style call); `pathway_enrichment` /
  `cluster_enrichment` YAML: param text plus the new row field.
- CLAUDE.md tool table (45 tools).

## Tests (shape)

- **Unit:**
  - the auto rule per `table_scope` value (incl. missing);
  - `p_adjust_across='tables'` BH over a toy 2-term × 3-foreground grid;
  - validation raises;
  - `not_found_genes` / `empty_gene_sets`;
  - `background_mode` present on every row of all three tools and in
    `explain().cluster_metadata`;
  - `params` carries `background_mode` (requested) and `p_adjust_across`;
  - `kind="gene_set"` gives the DE envelope keys and narrative.
- **Integration (live):**
  - a significant-only experiment under `'auto'` has background = genome
    size; a full one has its listed count;
  - the hli parity check on one non-Steglich experiment (p equal to
    `fisher_ora` on hand-built inputs).
- **Regression:** pathway_enrichment goldens on significant-only /
  filtered experiments move (announced); new goldens for the tool.
- **Edge cases:** scenarios for the new tool (empty set, all tags
  not found, experiment with no DE rows).

## Decisions (frozen)

1. `p_adjust_across` defaults: `'tables'` on `gene_set_enrichment`, `'terms'`
   on `pathway_enrichment` / `cluster_enrichment` (unchanged behaviour);
   always echoed.
2. The per-table DE background is named `'auto'` and is the default on both
   DE tools.
