# Explorer backlog

Single list of open work for `multiomics_explorer`. One line per item: what, why, size, origin.
Status was verified against `main` on 2026-11-11 (explorer `0.1.0-alpha.6`, live KG `0.1.0-alpha.9`, checked via MCP). When an item ships, delete it
here and let the CHANGELOG carry the record — this file is only ever the *open* set.

Sizes: **S** ≤ half a day, no spec · **M** a day, one-page spec (Mode B) · **L** multi-day, full
`/add-or-update-tool` cycle · **KG** needs a KG-side change first.

## 1. Now

Empty.

## 2. Next — small, concrete

| # | Item | Size | Origin |
|---|---|---|---|
| 2d.16 | `pytest -m kg tests/integration/ tests/regression/` in one process ran the machine out of memory (~40% in, 31 GB box) on 2026-11-30 — other jobs were likely running on the box at the time, so it may not be ours. First re-run it on a quiet machine and watch RSS; only if it still climbs, find the leak / split the run (e.g. per-directory, or `pytest-xdist` with a worker cap) so the release preflight can run it. Workaround that passed 2026-11-30: one `pytest <file> -m kg` process per integration file. | S | hli re-check fix 2026-11-30 |
| 2e.5 | `DEStats.padj` optional: `de_enrichment_inputs` skips rows with a null `padj` when it builds per-gene `gene_stats`, so genes on the 57,864 expression edges with no p-value get no DE stats on enrichment `GeneRef`s (the ORA itself is unaffected). Make `padj: float \| None`, keep the row. Needed before the KG nulls the 23 placeholder experiments (spock X1, alpha.10). | S | spock X1 2026-12-02 |
| 2e.6 | Surface the KG's new asterisk-edge properties (spock X1 follow-up; live since build 2026-12-02T10:10Z): `significance_mark` (int) and `adjusted_p_value_below` (float, an inequality bound) as `differential_expression_by_gene` row fields, omitted when absent; no `padj_below` filter; descriptions say never sort / combine on the bound; name both in `docs://analysis/expression`. For alpha.7. Pair with 2e.5 (null `padj` now drops DEStats on those 23 experiments). | S | spock X1 2026-12-02 |
| 2e.7 | Release preflight stop on a KG that can't be traced or isn't a release: `git_sha_short` ending `-dirty`, `version` `0.0.0-dev`, or `deployment_role` other than `production` (spock X2). Before the alpha.7 cut. | S | spock X2 2026-12-02 |
| 2d.12 | Lint: extend `LINT_PATTERN` to catch internal review/backlog ids (`llm-review`, `carried-over`, `backlog 2b.x`) in rendered docs and public docstrings; private comments in api/functions.py and tools.py carry them today, so scope the scan or move them first. | S | de_table_qc code review 2026-11-25 |

## 3. Larger — needs a spec / design

| # | Item | Size | Origin |
|---|---|---|---|
| 2b.6 | **Consolidation** (breaking; timing parked as 1.3). Merge `metabolites_by_quantifies_assay` + `metabolites_by_flags_assay` → `metabolites_by_assay`; merge or front the three `genes_by_*_metric`; `SKILL.md` for the skill tree and collapse CLAUDE.md's tool table; delete the research repo's duplicate python guide + fix its dangling `docs://analysis/to_dataframe` link. | L | llm-review 2026-08-29 |
| 3.21 | Eval pass on the annotation-trust surface in `multiomics_research` (protease vs dead-homolog, urea transporter ranking, InterPro superfamily ORA on a dark-survival cluster) — only agent-driven runs show whether routing / warnings / `docs://` pages lead to the right tool. Roadmap "stress test" step. | M | was 1.3 |
| 2c.2 | Genome-coordinate listing: all genes of an organism with contig / start / end / strand / `coordinate_source`, pageable (the N-import analysis swept `gene_neighbors` + `gene_details` instead). Possibly a `gene_details` organism mode. | M | N-import analysis 2026-10-06 |
| 2c.9 | Genome context for transport substrates: per transport row `organism_catalyst_gene_count`, `organism_transporter_gene_count`, `measured_in_organism`, stereo hop folded in ("0 direct, 41 via L-Cysteine"). E.g. MED4 `dppA` lists 29 substrates; MED4 has enzymes for 7. Explorer half of KG ask D3. | L | N-import analysis 2026-10-06 |
| 3.19 | GSEA (signed-`log2fc` ranking, fgsea-style) alongside Fisher ORA in `pathway_enrichment`; needs `all_detected_genes` experiments (table_scope gate), same trust filters / TERM2GENE as ORA, a GSEA section in `docs://analysis/enrichment`. | M | upstream ticket 2026-08 #2 |
| 2d.3 | `genes_by_function`: per-row `matched_fields` (which of `gene_name_synonyms` / `all_identifiers` / `alternate_functional_descriptions` / `gene_summary` the text hit) + `by_matched_field` rollup; attributed post-hoc, since `geneFullText` scores fields together. "By name vs by product" counts need Cypher today. | M | spock hli_light_stress 2026-11-16, spock E4 2026-12-02 |
| 2d.7b | `genes_by_metabolite` across organisms ("which strains make / transport X"). Not a gate relaxation: ATP alone reaches 16,145 genes in 118 organisms through the metabolism arm, and the organism-wide counts, stereo hint and `not_matched` all need per-organism forms. Design first, likely a per-organism summary mode before any row mode. The locus-tag half (2d.7a) shipped; keep the gates on `pathway_enrichment` / `cluster_enrichment` / `ontology_landscape` (per-genome background) and on `differential_expression_by_gene` / `gene_response_profile` (`differential_expression_by_ortholog` covers cross-organism). `genes_by_ontology` already takes a list or `None` (shipped as 2d.4); reuse its `by_organism` / `organisms_without_genes` envelope. | L | organism-gate audit 2026-11-18 |
| 2d.6 | Remainder of the profile / matrix extension (time-point grain and `paralog_aware` shipped): identical-value paralog pairs (de_table_qc's `duplicated` hint) collapsible for set-level counts — `gene_set_compare` / `response_matrix` count each identical pair once, opt-in. Also consider surfacing time-point labels for keys no returned gene has a row for (`response_matrix(group_by='timepoint')` `df.attrs["timepoints"]` leaves their label / hours None). Spock open-items E2 (2026-12-02) asks for it as a mode on `paralog_aware` (e.g. `'identical'`): flag `paralog_reported` only for pairs with identical values and only in significant-only / filtered-array tables, plus an option to collapse each pair to one row, so the skill's hand recode goes away; decide whether it becomes the default. | S–M | spock hli_light_stress 2026-11-16, re-scoped 2026-11-30, spock E2 2026-12-02 |
| 2d.11 | `ontology_landscape`: `best_module_type` on the `kegg_module` ontology summary (module type of the best-ranked stratum), mirroring `best_interpro_type`. | S | KEGG modules Build B 2026-11-19 |
| 2e.1 | **Custom gene-set ORA** against DE tables: a sibling `gene_set_enrichment(organism, gene_sets={name: [locus tags]}, experiment_ids, direction, background, timepoint_filter, …)` on `pathway_enrichment`'s table-scope background code (option B in the spock doc — `pathway_enrichment`'s ontology params don't apply to custom sets). Results per experiment × time point; one BH family per gene set, stated in the output; flags for too few set genes measured, significant-only tables, filtered subsets. hli rebuilt this by hand (`01_score_hli.py`, `03_run_controls.py`). | L | spock open-items E1 2026-12-02 |
| 2e.2 | `fold_change_provenance` surfaced like the caveats: `provenance_descriptions` in the `de_table_qc` envelope and a DE / profile / enrichment `warnings` line for values that change what `significant` means (`significance_rule_differs_from_paper` — 12 experiments — `sign_reversed_by_kg`). Prose pointer already in `docs://analysis/expression`. | M | spock open-items E10 2026-12-02 |
| 2e.3 | Placeholder `adjusted_p_value` (23 experiments, 8 papers; asterisk-marked tables). KG side landed in build 2026-12-02T10:10Z (absorbed): `adjusted_p_value` is null there and the experiments are tagged `fold_change_provenance: adjusted_p_value_is_significance_mark`. Explorer: a `warnings` line on `differential_expression_by_gene` / `gene_response_profile` / enrichment naming tagged experiments ("no p-value; significance from the paper's mark"). Docs paragraph and CHANGELOG lines were done in the absorb. | S | spock open-items E9 / X1 2026-12-02 |
| 2e.4 | "Is this KO valid in KEGG?" — a KO absent from the KG can be a typo or a real KO no genome carries. Answer in `search_ontology` / `not_found` as "valid in KEGG, no gene in the KG". Decide: ship KEGG's KO list with the package, or ask the KG to publish it as a small `Schema_info` artifact (KG offered, spock K4). | M | spock open-items E7 2026-12-02 |
| 3.5 | `kg_schema` property-description enrichment + analysis-doc `field_description` callout. | M | metabolites roadmap Track B |

## 4. Parked — until a request or workflow drives it

| # | Item | Size | Notes |
|---|---|---|---|
| 1.3 | Decide when the 2b.6 consolidation ships (breaking; kept out of alpha.6). Deferred 2026-11-11. | — | decision |
| 2.15b | `compartment` as `str \| list[str]` on the 12 functions taking `compartment: str` (non-breaking later). | M | no request |
| 3.8 | Chemistry slice 2+: `metabolites_by_pathway`, `list_reactions` / `genes_by_reaction`, `organism_metabolite_overlap`, `pathway_chemistry`. | L | chemistry design |
| 3.11 | PyPI publication (install path is the git tag today). | M | release |

## 5. KG asks pending (explorer → KG)

**D — from the Pro N-import coculture analysis 2026-10-06 (not filed KG-side)**
- D3. Genome-context counts for transport substrates (KG half of 2c.9).
- D7. Culture-level measurement node type (cell counts, medium NH₄⁺/NO₃⁻, N biomass, DON): organism, condition, bottle id, time, growth phase, value, unit, measured/derived, extraction method. Medium nutrients can already go in as `spent_medium` metabolite assays. Not urgent.

**E — from the spock analyses 2026-11-03..16 (not filed KG-side)**
- E1. Data defects: Zinser 2009 diel (10.1371/journal.pone.0005135) has 0 expression rows and mixed time origins in phase text. (Steglich title and the 1697 vs 1756 cluster count fixed in the 2026-11-18 KG build.)
- E3. `discusses` edges spread one sentence over more genes than it names (Tolonen 2006 "three hli genes" → 18 genes; Bagby 2015 "six" → 13).
- E4. hli annotation: PMM0815/PMM1396 lack protein_id + seed ortholog; MED4 hli names (`hli`, `hli6`, `hli15`) don't follow paper numbering.
- E6. PCC 7942 psbD (K02706) has no KO annotation, so the strain has no M00161 (photosystem II) edge although the gene is present.
- E5. Genomics survey: 46/110 KEGG-valid KOs in one catalogue have no KG node (KO nodes exist only when a gene carries them).

**F — DE value provenance (2026-11-18, not filed KG-side)** — `docs/superpowers/specs/2026-11-18-kg-side-de-value-provenance-ask.md`
- KG spec `second_multiomics/docs/superpowers/specs/2026-11-18-de-table-quality-design.md` **Decided** 2026-11-19 (frozen; amendments dated). Delivers F1 `fold_change_type`, per-time-point table statistics, `data_caveats` + note + `data_caveats_reviewed_on` (incl. `fold_change_sign_reversed_by_kg`), edge flag `low_signal_reason`. §10 removed `array_design` / `shares_probe_with`: key arrays on `omics_type`; twins stay an explorer inference (2d.6). First delivery has no level columns, so the low-signal fields are absent (= not assessed). F2–F6 deferred. **Delivered** in build 2026-11-25T07:39Z (absorbed): final names split `fold_change_provenance` (`computed_by_kg`, `sign_reversed_by_kg`, `significance_rule_differs_from_paper`) out of `data_caveats` (5 values), and the note is `data_notes`; `low_signal_basis` / `low_signal_reason` absent (not assessed). Explorer surface shipped with `de_table_qc` (`docs/tool-specs/de-table-quality-surface.md`); 2d.6 builds on it.

**C — notes, no action**: `expression_bin` declared but unused (drift test checks in-use ⊆ declared); `direct_gene_count` absent on PfamClan / BriteCategory (documented); 4 publications without `discusses` edges (extraction gaps); no KEGG reactions on di-/tripeptides and KO gaps on transporters (`amt1`, `focA`) — annotation limits.

## 6. Conventions this file relies on

- Absent = not applicable, null = applicable-but-empty (`docs://guide/conventions`); row-level models are `SparseRow`, union-shape rows (`GeneReactionMetaboliteTriplet`, `AssaysByMetaboliteResult`, `DiscussedByPublicationResult`) stay `BaseModel`.
- Every `(edge_or_label, prop)` the explorer filters or rolls up on has a `ControlledVocabulary` node (`-m kg` coverage test); runtime falls back to a pivot query + warning, never a hard-coded list.
- Build flow: `/add-or-update-tool` (spec freeze → worktree, `git reset --hard main` right after `EnterWorktree` → RED → GREEN ×4 file-owned agents, explicit-path staging → VERIFY: `--lint`, code review, unit, `-m kg`, regression `--force-regen` with a classified diff → finishing-a-development-branch).
