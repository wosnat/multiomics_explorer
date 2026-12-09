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
| 2g.1 | Docs: (a) `include_nonsignificant` default differs by design — Python `True` (every tested row), MCP `False` (significant only, output budget) — say so in `docs://guide/conventions` and the `pathway_enrichment` / `cluster_enrichment` / `gene_set_enrichment` yamls; (b) `docs://analysis/enrichment`: on significant-only / filtered tables `background='auto'` = the organism, an upper bound on the measured universe (no per-platform gene list in the KG; MIT9313 iron vs N tables are different arrays); (c) `docs://analysis/expression`: `not_responded` on a significant-only table assumes every organism gene was on the platform — same assumption as (b); `filtered_subset` / `top_n` / all-detected absence = `not_known`. | S | spock alpha.3 open issues S2 / S6 2026-12-09 |
| 2g.2 | `de_table_qc`: list each experiment's derived metrics (id + `metric_type` + `value_kind`) with a pointer to `genes_by_{boolean,numeric,categorical}_metric`; `list_experiments` docs say what `derived_metric_count` is for. Biller 2018 periodicity (Table S4A) was in the KG as boolean DMs on the NATL2A darkness experiments but the test run never found it. | S | spock alpha.3 open issues S1 2026-12-09 |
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
| 2d.6 | `response_matrix(group_by='timepoint')`: surface time-point labels for keys no returned gene has a row for (`df.attrs["timepoints"]` leaves their label / hours None). (The identical-paralog twin mode was parked 2026-12-02, see §4.) | S | spock hli_light_stress 2026-11-16, re-scoped 2026-12-02 |
| 2d.11 | `ontology_landscape`: `best_module_type` on the `kegg_module` ontology summary (module type of the best-ranked stratum), mirroring `best_interpro_type`. | S | KEGG modules Build B 2026-11-19 |
| 2e.4 | "Is this KO valid in KEGG?" — a KO absent from the KG can be a typo or a real KO no genome carries. Answer in `search_ontology` / `not_found` as "valid in KEGG, no gene in the KG". Decide: ship KEGG's KO list with the package, or ask the KG to publish it as a small `Schema_info` artifact (KG offered, spock K4). | M | spock open-items E7 2026-12-02 |
| 3.5 | `kg_schema` property-description enrichment + analysis-doc `field_description` callout. | M | metabolites roadmap Track B |

## 4. Parked — until a request or workflow drives it

| # | Item | Size | Notes |
|---|---|---|---|
| 2d.6b | **Twin mode on `paralog_aware`** (ex-2d.6, spock E2, withdrawn 2026-12-02). Survey: 42 identical paralog pairs KG-wide; identity is per paper × omics type (30 all-identical paper-pairs, 53 all-different, 18 mixed = chance ties; 26 pairs qualify, 9 on one time point). Rule (agreed with the template, now a manual check in its skill and in `docs://analysis/expression`): a missing twin is undefined only when another table of the same paper and omics type lists both genes identical (log2FC + padj) at every shared time point. Revive if a second analysis needs it: undefined cell with evidence (experiment ids, n identical time points), collapse only where identical in that table, `twins=` override. | M | spock E2 withdrawn |
| 1.3 | Decide when the 2b.6 consolidation ships (breaking; kept out of alpha.6). Deferred 2026-11-11. | — | decision |
| 2.15b | `compartment` as `str \| list[str]` on the 12 functions taking `compartment: str` (non-breaking later). | M | no request |
| 3.8 | Chemistry slice 2+: `metabolites_by_pathway`, `list_reactions` / `genes_by_reaction`, `organism_metabolite_overlap`, `pathway_chemistry`. | L | chemistry design |
| 3.11 | PyPI publication (install path is the git tag today). | M | release |

## 5. KG asks pending (explorer → KG)

**D — from the Pro N-import coculture analysis 2026-10-06 (not filed KG-side)**
- D3. Genome-context counts for transport substrates (KG half of 2c.9).
- D7. Culture-level measurement node type (cell counts, medium NH₄⁺/NO₃⁻, N biomass, DON): organism, condition, bottle id, time, growth phase, value, unit, measured/derived, extraction method. Medium nutrients can already go in as `spent_medium` metabolite assays. Not urgent.

**T — backlog triage 2026-12-03** — `docs/kg-specs/2026-12-03-backlog-triage-kg-asks.md` (old E1/E3/E5/F closed there; E4 → T1, E6 → T2); filed in the spock open-items doc as X8 / X9 (2026-12-03)
- T1. Genes with a Cyanorak-sourced sequence (23,723, 95 genomes) get no protein-level annotation (eggNOG / KO, InterPro, TCDB, PSORTb, SignalP; joined on `protein_id`). KG confirmed 2026-12-04, fix planned for KG alpha.11 (the spurious `ncbi` / `eggnog` in `contributing_sources` was fixed in the 2026-12-05 build). Interim: documented in `docs://analysis/annotation_evidence` + conventions. On absorb: KO / module / ortholog counts rise; reword those docs (incl. the PMM0815 `contributing_sources` example).
- T2. Synechococcus elongatus PCC 7942 draft (GCF_014698905.1, `H6G84_`, chosen for Kratzl 2024's ids) has no psbD. KG confirmed 2026-12-04: alpha.11 loads complete GCF_000012525 (`Synpcc7942_`), Kratzl bridged by protein match. **Breaking for the strain** (gene ids change): on absorb re-point `H6G84_` examples (`genes_by_function` yaml) and ~8 goldens, rewrite the `kegg_module_completeness` PSII no-edge mistake + its kg_claim, CHANGELOG Breaking line.

**L — spock template alpha.3 open issues 2026-12-09** (`spock_osnat/docs/release-0.2.0-alpha.3-open-issues.md`, KG replied in-doc)
- L3. Apostrophe encoding: KG plans a reversible form for `'` (today `^`, irreversible). Explorer asked for every string property, not Publication only (`^` on 8,841 Genes, 821 OrthologGroups), and suggested storing U+2019 (no decode needed); the template backs U+2019 (2026-12-09); KG choice pending. **Explorer half (release alpha.7):** if ’, map `'` → ’ in `search_text` and rewrite the `^` paragraph in conventions; if a private token, decode in the API layer and read the token from `Schema_info`, not a constant.
- L2. Hackl 2023 MIT0604 DNA-damage rows were on neighbouring genes (id-pattern bridge drifted). **Fixed on KG branch `fix/hackl-mit0604-position-bridge`** (position bridge; 1,892 rows moved; lexA/recA/umuC now rise under mitomycin C); no `data_caveats` needed if it ships in alpha.10. **On absorb:** routine regen via `absorb-kg-rebuild` (DE goldens touching MIT0604 Hackl experiments), CHANGELOG KG-data note. KG sweeps other id-pattern bridges (their backlog).
- S1. Light phase of the control arm at each sampled time → free text in `Experiment.control` (74 experiments, KG this release); nothing to do explorer-side unless a structured field arrives. Template now calls `list_derived_metrics` per selected experiment in the Plan; 2g.2 is the explorer complement.
- Order for the release triple (R1): KG fixes → KG alpha.10 → explorer absorb + L3 → tag v0.1.0-alpha.7 → spock pins the tag.

**C — notes, no action**: `expression_bin` declared but unused (drift test checks in-use ⊆ declared); `direct_gene_count` absent on PfamClan / BriteCategory (documented); 4 publications without `discusses` edges (extraction gaps); no KEGG reactions on di-/tripeptides and KO gaps on transporters (`amt1`, `focA`) — annotation limits.

## 6. Conventions this file relies on

- Absent = not applicable, null = applicable-but-empty (`docs://guide/conventions`); row-level models are `SparseRow`, union-shape rows (`GeneReactionMetaboliteTriplet`, `AssaysByMetaboliteResult`, `DiscussedByPublicationResult`) stay `BaseModel`.
- Every `(edge_or_label, prop)` the explorer filters or rolls up on has a `ControlledVocabulary` node (`-m kg` coverage test); runtime falls back to a pivot query + warning, never a hard-coded list.
- Build flow: `/add-or-update-tool` (spec freeze → worktree, `git reset --hard main` right after `EnterWorktree` → RED → GREEN ×4 file-owned agents, explicit-path staging → VERIFY: `--lint`, code review, unit, `-m kg`, regression `--force-regen` with a classified diff → finishing-a-development-branch).
