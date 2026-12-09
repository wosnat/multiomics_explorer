# Changelog

All notable changes to `multiomics_explorer` are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions follow the scheme `X.Y.Z[-(alpha|beta|rc).N]` (mirrors the KG repo)
and are tagged `vX.Y.Z…`.

**Process (accumulate-then-cut):** log notable changes under `[Unreleased]` as
they land. At release time, `/release-explorer` *cuts* `[Unreleased]` into a
dated version section, stamps the same version onto `pyproject.toml`, and
renders the GitHub Release notes from that section. The changelog is the
source of truth; the GitHub Release is a rendering of one section. See
`.claude/skills/release-explorer/SKILL.md`.

**Entries are for users.** Each release section opens with the KG it
targets (linked to the KG release notes) and `### Highlights` (~5 bullets),
then `### Breaking` / `### Added` / `### Changed` / `### Fixed` as details.
Log only what changes for users since the last release; rebuild absorbs,
test counts and internal ids belong in commit messages.

**Cross-repo contract:** the KG declares its minimum-compatible explorer
version via `Schema_info.mcp_min_version`. When a release here changes the
contract (new MCP tools, breaking arg shape, return-shape changes), bump
the version accordingly and coordinate with the KG-side `mcp_min_version`
ahead of the KG release.

## [Unreleased]

### Added

### Changed

### Fixed

## [0.1.0-alpha.7] - 2026-12-09

**KG requirement:** KG `0.1.0-alpha.10` ([release notes](https://github.com/wosnat/multiomics_biocypher_kg/releases/tag/kg-0.1.0-alpha.10)). It adds KEGG modules, DE table quality data (caveats, table statistics, low-signal flags), genome assembly quality and named cyanophages. Against KG `0.1.0-alpha.9` the KEGG-module tools, the DE table quality fields and the assembly fields have no data.

### Highlights
- **Check a DE table before you read it.** `de_table_qc` tells you, for your target genes, whether each table can answer your question: known data problems, table statistics per time point, what a missing gene means in that table, and paralogs that may share a probe. Experiments and DE rows now carry those caveats too, and low-signal fold changes are flagged.
- **Complete pathways per strain.** KEGG modules are a new ontology, and `kegg_module_completeness` says which strains have every step of a module (e.g. nitrate assimilation) and which KOs are missing where a step is absent.
- **One call across strains.** `genes_by_ontology` answers "which strains carry this term, and how many copies" across organisms; `genes_by_homolog_group` shows a group's spread across clades; the locus-tag tools take genes from several organisms at once; and `list_organisms` says which genomes are closed, so an absence can be trusted.
- **Response over time.** `gene_response_profile` and `response_matrix` can group by experiment × time point, and can mark a gene whose paralog was reported in place of it.
- **Test your own gene sets against DE tables.** `gene_set_enrichment` runs the pathway enrichment test on gene lists you supply (an hli set, a paper's regulon). All DE enrichment now picks the background per table, the genes a full table lists or the whole genome for a table of selected genes, and you choose what the multiple-testing correction runs over.
- **Cite the databases behind a result.** `kg_release_info` lists every source database with its version, DOIs and reference text, keyed like the `contributing_sources` and `sources` your results carry.
- **Fewer silent wrong answers.** Exact strain names select one strain, a repeated id no longer doubles results, `experiment_ids` no longer hides genes from response profiles, and every tool returns `warnings`.

Upgrading from alpha.6: read **Breaking** (a locus tag from another organism now raises; cyanophages are named; a short list of changes that may alter a script's output, including `pathway_enrichment`'s default background).

### Breaking
- **A locus tag from another organism raises.** When `organism` is given on `gene_ontology_terms`, `gene_clusters_by_gene`, `gene_derived_metrics` or `metabolites_by_gene`, a tag from a different organism raises `ValueError` naming it. `gene_ontology_terms` used to list it in `no_terms` and `metabolites_by_gene` in `not_found`, both wrong, since the gene exists. `metabolites_by_gene(locus_tags=[])` raises like the other three instead of returning an empty result.
- **Cyanophages are named.** The generic `Phage` organism is replaced by the six phages the papers used (P-SSP7, P-HM2, P-SSM2, S-RSM4, S-SBP1, syn9), so coculture partners and publication organisms read e.g. `Prochlorococcus phage P-SSP7` instead of `Phage`.
- **`discussed_by_publication` rows say `organism_name`**, like every other tool (was `organism`).
- **MCP `list_experiments` rows are about a quarter smaller** (~1,000 characters each, so a 50-row page fits in one response; page with `limit` / `offset` beyond that). They carry `first_author` instead of the full `authors` list (`verbose=True` adds it back) and leave out fields that don't apply instead of sending `0` / `[]`: coculture partners, background factors, and the clustering, derived-metric and metabolomics counts and lists. The Python function is unchanged.
- **May change your script's output** (details under Changed / Fixed):
  - `pathway_enrichment` on a significant-only or filtered table tests against the organism's genes by default (`background='auto'`), so its p-values change there; full tables are unaffected.
  - Python enrichment result rows no longer have `gene_name`, `product` or `gene_category` columns.
  - `gene_response_profile` rows are sorted by response breadth, not locus tag.
  - An exact strain name selects only that strain (`AltDE` no longer also matches AltDE1).
  - MCP `gene_response_profile` rows omit rank / log2FC fields that don't apply instead of sending `null`.
  - `evidence=['curated']` returns fewer annotations: UniProt is no longer a curated source (KG alpha.10).
  - `padj` is null on the 23 asterisk-marked experiments (Tolonen 2006, Thompson 2011, Biller 2016 / 2018, …), so a `padj < 0.05` filter drops their genes; use `significant` / `expression_status` (KG alpha.10).
  - Text that held an apostrophe reads ’ (U+2019) instead of `^` ("5’-nucleotidase"), so a script matching names or titles on `^` needs ’ (KG alpha.10).
  - The three Hackl 2023 MIT0604 DNA-damage experiments have their rows on the right genes; most were on a neighbouring gene before (KG alpha.10).
  - Significant gene sets change for a few papers the KG re-read against their original tables: Steglich 2006 (all six conditions), Oleza 2017, the Aharonovich 2016 HOT1A3 tables, Martiny 2006 (pstS1 in MIT9313 is no longer significant), Thompson 2011, Al-Hosani 2015 (17 genes added). Kujawinski 2023 extracellular metabolite values below 1% extraction efficiency are withheld (KG alpha.10).

### Added
- **`gene_set_enrichment`**: test your own gene sets (`gene_sets={name: [locus_tags]}`) for over-representation among the significant genes of each DE table × time point × direction. Same backgrounds, test, rows, envelope and warnings as `pathway_enrichment`; tags not in the organism are listed per set in `not_found_genes`. By default each set is corrected across all the tables you pass (`p_adjust_across='tables'`). In Python it returns the same `EnrichmentResult` (`kind="gene_set"`).
- **Choose the multiple-testing family: `p_adjust_across`** on all three enrichment tools. `'terms'` (default on `pathway_enrichment` and `cluster_enrichment`) corrects over all terms tested against one table × time point × direction, or one cluster; `'tables'` / `'clusters'` corrects one term across every table or cluster in the call. The value used is echoed in the results.
- **Each enrichment test says which background it used.** Rows of the three enrichment tools carry `background_mode` (`table_scope`, `organism`, `annotated`, `explicit`, or `cluster_union` on `cluster_enrichment`); the envelope counts tests per mode in `by_background_mode`.
- **`de_table_qc`**: check DE tables against your target genes before reading values. For each experiment and time point it reports the table's data caveats and statistics (reported genes, fraction negative, largest fold changes, large fold changes called not significant, low-signal rows), how many of your targets it reports, what a missing target means there (by `table_scope` and platform), and paralog hints: a missing target whose paralog is reported, or paralogs with identical values (possibly one probe or one collapsed row). `by_target` lists every target, least covered first. One organism per call. It returns no values, p-values or calls; read those afterwards with `differential_expression_by_gene`.
- **Known data problems show where you read values.**
  - `list_experiments` rows carry `data_caveats`, `fold_change_provenance` (values the KG computed, sign-reversed or re-thresholded), `fold_change_type` and `data_caveats_reviewed_on`; verbose adds `data_notes`, `low_signal_basis` and per-time-point `table_stats`. New filters `data_caveats`, `exclude_data_caveats` and `fold_change_provenance`; the summary adds `by_data_caveat`, `by_fold_change_provenance`, `by_fold_change_type` and `unreviewed_count`.
  - `differential_expression_by_gene` rows carry `low_signal_reason` when the gene's expression was too low to trust its fold change. `exclude_low_signal=True` drops those rows on `differential_expression_by_gene`, `differential_expression_by_ortholog` and `gene_response_profile`. No flag means passed or not assessed (check the experiment's `low_signal_basis`).
  - The DE tools, `gene_response_profile`, `pathway_enrichment` and `cluster_enrichment` add a `warnings` entry naming the caveated experiments in their results.
  - The same tools add a second `warnings` entry naming experiments whose `fold_change_provenance` changes what a value or a significance call means: the KG's significance rule differs from the paper's, the sign was reversed, or the paper marks significance with asterisks instead of p-values. `de_table_qc` adds `provenance_descriptions`, the meaning of each provenance value in scope, next to `caveat_descriptions`.
  - On experiments whose paper marks significance with asterisks, `differential_expression_by_gene` rows carry the paper's mark: `significance_mark` (number of asterisks, 0 = unmarked) and `adjusted_p_value_below` (the q bound the mark certifies — an inequality, not a p-value). Each of those experiments' `experiments[]` entry adds `rows_by_significance_mark`, so a `summary=True` call shows how many rows carry each mark.
  - `list_filter_values` gains `data_caveats`, `fold_change_provenance`, `fold_change_type`, `low_signal_basis` and `low_signal_reason`, with descriptions.
- **KEGG modules as an ontology (`kegg_module`).** Modules ("assimilatory nitrate reduction, nitrate => ammonia") and their class tree work in `search_ontology`, `genes_by_ontology`, `gene_ontology_terms`, `ontology_term_details`, `ontology_landscape` and module enrichment (`pathway_enrichment` / `cluster_enrichment` with `ontology='kegg_module', level=3`). A `module_type` filter (`pathway` / `signature`) works on all six. `kg_release_info` reports `kegg_release`. Reference: `docs://ontologies/kegg_module`.
- **`kegg_module_completeness`**: how complete each KEGG module is in each strain, in KEGG Mapper's bands (`complete`, `one_step_missing`, `two_steps_missing`, `partial`), with `missing_kos` naming the KOs to look for next. Strains with no covered step are counted in the envelope, and named when the call covers at most 3 modules. `module_ids` takes modules or class ids. Example: nitrate assimilation (M00531) is complete in 56 genomes and one step short in 26; MIT9313 has nitrite reductase but no nitrate reductase. Related rollups: `list_organisms` reports `complete_pathway_module_count`, `ontology_term_details(organism=...)` reports `organism_module_status` on a module, and `list_filter_values` gains `kegg_module_status` and `module_type`.
- **`genes_by_ontology` across organisms.** `organism` takes one name, a list (each entry can match several strains, so `['Prochlorococcus']` covers every Prochlorococcus strain) or `None` for all. Rows carry `organism_name`; the envelope adds `by_organism`, `organisms_without_genes` and `not_found_organisms`, and `top_terms` entries add `organism_count`. With more than one organism in scope, gene-set size bounds are off unless passed and count each genome separately, so single-copy families survive; one-organism calls keep the 5 / 500 defaults. `summary=True` answers "which strains carry InterPro X, and how many copies" in one call. `pathway_enrichment` / `cluster_enrichment` Python results also carry `organism_name`.
- **`genes_by_homolog_group` reports `by_clade`**: per genus and clade, how many organisms carry the input groups and how many the KG holds, with gene counts. One call shows a group's spread across ecotypes (e.g. an hli group in 18 of 19 HLII genomes).
- **Response by time point.** `gene_response_profile(group_by='timepoint')` gives one group per experiment × time point, with the label and hours in each entry; pair it with `experiment_ids`. `response_matrix` takes `group_by` (`treatment_type`, `experiment` or `timepoint`; it was always by treatment type), with time-point columns labelled in `df.attrs["timepoints"]`. `response_matrix` and `gene_set_compare` also take `exclude_low_signal=True` (as `gene_response_profile` does), dropping low-signal rows instead of whole experiments.
- **`paralog_aware=True`** on `gene_response_profile`, `response_matrix` and `gene_set_compare`: when a gene has no row in a table but its paralog does, that group moves to `groups_paralog_reported` (matrix cell `paralog_reported`), naming the paralogs, instead of reading as not responded or not known. An inference (a shared probe or multi-mapped reads can stand for both genes), so off by default.
- **`list_organisms` shows genome assembly quality.** Rows carry `assembly_level`, `assembly_status`, `checkm_completeness` and `checkm_contamination`; verbose adds the assembly name and dates, genome length, contig count and N50, GC %, and the CheckM marker set. An `assembly_levels` filter (e.g. `['complete_genome']`) restricts a presence / absence comparison to closed genomes, and the envelope adds `by_assembly_level` and `by_assembly_status`. `list_filter_values` gains `assembly_level` and `assembly_status`. Judge absence by `assembly_level`, not CheckM, which under-scores streamlined genomes.
- **Cite the databases behind a result: `kg_release_info` lists `data_sources`.** One entry per source database (Cyanorak, eggNOG, InterProScan, UniProt, NCBI, KEGG, ...) with `name`, `version`, `scope`, `url`, `dois` and `citations` (the reference text for each DOI). Its `source` key is the same value as `contributing_sources` on `gene_overview` / `gene_details` and the `sources` on verbose annotation rows, so you can look up what to cite for the sources your results came from; `docs://analysis/annotation_evidence` lists the sources behind each ontology. KEGG's `version` is its release dates; where `version` is null, cite the KG release and its `built_at` instead.
- **`docs://analysis/metabolite_ids`**: metabolite id forms and resolution, stereo forms (Cysteine vs L-Cysteine) and compound classes. Read it when an id lands in `not_found`, a `stereo_relatives` hint appears, or a row is a class.

### Changed
- **`pathway_enrichment` default background is now `'auto'`.** A full table (`all_detected_genes`) still tests against the genes it lists; a significant-only, filtered or top-N table now tests against the organism's genes. Such a table lists only the selected genes, so testing against its own rows asked "up vs up + down" and skipped most tests. Results on full tables are unchanged; pass `background='table_scope'` for the previous behaviour.
- **`organism` is optional on the locus-tag tools.** `gene_ontology_terms`, `gene_clusters_by_gene` and `gene_derived_metrics` accept genes from several organisms in one call and report `by_organism`; `metabolites_by_gene` infers its organism from the tags.
- **Every tool returns `warnings`.** `resolve_gene`, `search_homolog_groups`, `discussed_by_publication`, `kg_schema` and `kg_release_info` gained the list (`[]` when clean); `resolve_gene` now warns when `organism` matches nothing instead of silently returning 0 genes. In Python, results that aren't dicts carry them too: `result.warnings` on enrichment results, `df.attrs["warnings"]` on DataFrames from `response_matrix`, `to_dataframe` and the dedicated converters, and a `"warnings"` key from `gene_set_compare`.
- **`gene_response_profile` rows are sorted by response breadth**, as documented (they came in locus-tag order). Genes with no data under the filters come last, in input order. MCP rows leave out rank / log2FC fields that don't apply rather than sending `null`.
- **`gene_ontology_terms(mode='rollup')` without `level` explains itself.** It still raises (there is no default level), and the error now names the ontology's level range (e.g. `kegg` 0–3, flat ontologies 0) or, for several ontologies, where to look them up, and points at `mode='leaf'`.
- **Python `gene_aa_sequence` and `gene_neighbors` return the whole batch by default** (`limit=None`, was 25), like the other gene-batch functions and like their MCP tools.
- **`differential_expression_by_gene` returns `product` without `verbose=True`**, like the other gene-row tools.
- **The docs say which genes carry no tool-based annotation.** Genes only Cyanorak called (`gene_details` `sequence_source = 'cyanorak'`, no RefSeq protein) have no eggNOG / KO, InterPro, TCDB, CAZy, MEROPS, PSORTb or SignalP calls, so a missing KO or module step on them is not evidence of absence (`docs://analysis/annotation_evidence`). The KG plans to annotate them in a later release.
- **The docs state what absence and the `auto` background assume.** A gene missing from a significant-only table reads `not_responded` only if the platform measured it, and the organism background on such a table is an upper bound; the KG has no per-platform gene list (`docs://analysis/expression`, `docs://analysis/enrichment`).
- **`docs://analysis/metabolites` is about a third shorter**: the decision tree comes first, id and stereo detail moved to `docs://analysis/metabolite_ids`, TCDB direct-vs-family detail to `docs://analysis/transport`.
- **New data in KG `0.1.0-alpha.10`** (details in the [KG release notes](https://github.com/wosnat/multiomics_biocypher_kg/releases/tag/kg-0.1.0-alpha.10)), so some counts differ from alpha.6:
  - KEGG modules (414) with per-genome completeness, and DE table caveats, statistics and low-signal flags.
  - Genome assembly quality (NCBI assembly level and status, CheckM) on every genome strain.
  - MED4 hli genes carry the papers' numbering hli1–hli22, one number per gene, as synonyms (`resolve_gene('hli19')` finds PMM0815).
  - EC numbers that Expasy split now map to the successors' common class (e.g. `1.11.1.15` → `1.11.1.-`); 803 genes change EC sets.
  - Clustering analyses count only genes loaded into their clusters, lower on 12 of 26 analyses.
  - UniProt is no longer a curated annotation source: every loaded UniProt entry is unreviewed (TrEMBL), so GO / EC / Pfam calls backed only by UniProt read `family_inferred` (Pfam: `signature`) and `evidence_score` drops on them; `curated` now means NCBI or Cyanorak. No Swiss-Prot entry is loaded yet.
  - 23 experiments from 8 papers that mark significance with asterisks and print no p-values have no `padj` on their DE rows (earlier builds stored a stand-in: the threshold on marked genes, 1.0 on the rest). They carry `fold_change_provenance` `adjusted_p_value_is_significance_mark`; filter on `significant` / `expression_status` there (`docs://analysis/expression`).
  - Hackl 2023 MIT0604 DNA damage (mitomycin C, UV): the authors' gene ids were matched to the wrong genes, so most rows sat on a neighbouring gene. They are now matched by genome position; lexA, recA and umuC rise under mitomycin C as the paper reports.
  - Experiments that change the light regime or run under a light–dark cycle (74) say in their `control` text (verbose `list_experiments`) which light phase the control arm was in at each sampled time.
  - Apostrophes in all text are stored as ’ (U+2019) instead of `^`; a `^` left in the graph is a real caret.
  - `contributing_sources` lists `ncbi` only for genes with an NCBI record and `eggnog` only for genes with an eggNOG hit.
  - Expasy ENZYME 2026-12 (98 new EC numbers; 1.2.8.1 now on 10 pyruvate:flavodoxin oxidoreductase genes).
  - Publication "discusses" edges re-extracted; InterPro 111.0 re-scan; reference refresh (2026-11-11); corrections to several papers' experiment metadata.

### Fixed
- **A typed apostrophe in `search_text` finds matches.** The fulltext tools convert `'` to ’, the form the KG stores, so `list_publications(search_text="ocean's")` finds the titles it missed. In `run_cypher`, write ’ in string literals.
- **`cluster_enrichment(background='organism')` with a short organism name tested nothing.** `organism='MED4'` skipped every cluster as `empty_background`; only the full name worked. Short names now resolve as on the other tools.
- **`differential_expression_by_ortholog` reported `truncated=True` on complete results.** `total_matching` counted gene-level edges while rows are group × experiment × time point, so a call that returned every row could still read as truncated. `total_matching` now counts rows.
- **Enrichment gene lists lost DE stats on tables without p-values.** In `pathway_enrichment` Python results (and `de_enrichment_inputs`), genes from such tables, including the asterisk-marked experiments, now keep their log2FC and rank, with `padj` empty. The enrichment test itself is unchanged.
- **Enrichment result rows no longer carry one gene's `gene_name`, `product` and `gene_category`.** In Python, `pathway_enrichment` and `cluster_enrichment` rows showed these for the term's first member gene, as if the term were that gene. They are dropped from `result.results`; read the genes with `overlap_genes()`. MCP rows never had them.
- **`experiment_ids` no longer hides genes from `gene_response_profile` and `response_matrix`.** A gene with expression data, but none in the requested experiments, was reported as `no_expression` and dropped, so `response_matrix` returned fewer rows than genes without a warning. Such genes now land in `filtered_out` (in `differential_expression_by_gene` too), every found gene gets a row, and absence is read from each table's scope: missing from a significant-only table → `not_responded`, otherwise `not_known`. `response_matrix` with `group_map` applies the same rule (it read every absent label as `not_known`).
- **Exact strain names select one strain.** `AltDE` no longer also matches AltDE1, `PAC1` no longer matches EQPAC1, and `Synechococcus` no longer matches Thermosynechococcus. Single-organism tools raised "matches multiple organisms" on such names, and filter tools returned both strains. Names now match exactly first, then by whole word, then by partial word, using only the best tier; a genus still covers all its strains on filter tools. A taxon without genes (`Escherichia coli`) gets a clear error pointing at `list_organisms`.
- **A repeated id no longer doubles results.** Passing the same locus tag, group, cluster or experiment id twice, or a group id both bare and prefixed (`CK_00000570`, `cyanorak:CK_00000570`), doubled rows and counts on the gene, cluster and homolog-group tools. Every list parameter now drops repeats, keeping first-seen order.
- **`genes_by_ontology` with `term_ids` on BRITE returned no genes** (also BRITE enrichment scoped by `term_ids`). `kegg.brite:ko02000.A1.B2` in MED4 now returns 6.
- **`genes_by_ontology` ran out of memory on large terms**: a detail page on a term with several thousand genes failed even with a small `limit`. Trust rollups are also about 50× faster (GO BP level 3, one organism: 8–16 s → under a second). `pathway_enrichment` and `cluster_enrichment` get the same fixes.
- **Trust filters were skipped on Pfam `term_ids`** in `genes_by_ontology` and Pfam enrichment: with a Pfam (not clan) term and e.g. `evidence=['curated']`, every annotated gene came back.
- **`list_organisms` counted a phantom organism when nothing matched**: `by_measurement_capability` read `no_metabolomics: 1` on an empty match; it now reads 0.
- **`to_dataframe(list_experiments(...))` dropped time points** when the first experiment was not a time course (most Synechococcus calls): `timepoints` was dropped with a warning instead of being unwound into one row per experiment × time point. It now unwinds whenever any row has time points.
- **`by_*` rollups keep a stable order**: entries with equal counts are ordered by value, so their order no longer shifts between KG builds.

## [0.1.0-alpha.6] - 2026-11-01

**KG requirement:** KG `0.1.0-alpha.8` ([release notes](https://github.com/wosnat/multiomics_biocypher_kg/releases/tag/kg-0.1.0-alpha.8); its
`mcp_min_version` is `0.1.0a6`, this release). It adds the coculture partner list, the TCDB cleanup, GO
transport edges, metabolite identity and control timing. Against an older KG,
`list_experiments` and both DE tools fail on `coculture_partner`.

### Highlights
- **Transport, three ways.** `genes_by_metabolite` / `metabolites_by_gene` answer "which genes move compound X" through TCDB, KEGG and a new GO transport route, showing where the routes agree. TCDB reads the way TCDB curates it: each gene shows the specific system it best matches, with that system's own substrates.
- **Metabolites by any id.** KEGG, ChEBI, MetaNetX, HMDB or InChIKey, including retired ids; new compound classes and stereo-form hints.
- **Experiment design you can filter on.** Every coculture partner and its role, and whether a DE contrast's control was sampled at the same time as the treatment.
- **New data from KG `0.1.0-alpha.8`:** 75 genome strains and 11 papers.
- **Smaller, faster answers.** `summary=True` stays small on the list tools, `kg_schema` returns in about a second, and the docs are shorter.

Upgrading from alpha.5: read **Breaking** first (`coculture_partner` is a list; TCDB fields changed; Python keyword aliases removed).

### Breaking
- **`coculture_partner` is a list.** It names every organism sharing the culture, sorted, and is `[]` when axenic. It now includes partners that were the culture background rather than the treatment, so `list_experiments(coculture_partner="Alteromonas")` returns 53 experiments, not 5. Add `treatment_type=['coculture']` to keep only coculture-vs-axenic contrasts. Affects `list_experiments`, `differential_expression_by_gene` (verbose) and `differential_expression_by_ortholog`.
- **TCDB follows the KG's TCDB cleanup.** A gene's TCDB substrates come only from a specific transport system it was placed on, so an ABC-superfamily call no longer lists ~550 substrates. MED4 transport rows drop from ~1,200 to 136.
  - Removed: `substrate_depth` and its envelope counts, `tcdb_evidence_score` / `tcdb_evidence_score_max`, `transport_substrate_resolution`, `include_superseded` (`gene_ontology_terms`), TCDB's `evidence_score` trust axis (`min_evidence_score` with `ontology='tcdb'` raises), the TCDB edge columns `confidence_score` / `source_agreement` / `pfam_support` / `go_support` / `consensus_n` / `attachment_depth`, and the term column `metabolite_count`. `level_kind` `tc_specificity` is now `tc_system`.
  - Renamed: `gene_overview.tcdb_family_count` → `tcdb_assignment_count`.
  - New row fields on the transport arm: `tcdb_route`, `tcdb_calls`, `tcdb_identity`, `tcdb_direction`, `attached_tcdb_id`, `tcdb_substrate_system_count`; envelope `by_tcdb_route`.
  - Ontology tools return one TCDB row per gene × term with `tcdb_call` / `tcdb_gate` / `tcdb_calls`. The `tier` description is corrected: consensus tier on `diamond_tier` calls, identity band on `diamond_best_hit` calls (never compare the two), null on eggNOG calls.
- **Python API: the alpha.5 keyword aliases are removed** and now raise `TypeError`. MCP never accepted them. `publication_doi` → `publication_dois` (11 functions); `mass_min` / `mass_max` → `min_mass` / `max_mass`; `value_min` / `value_max` → `min_value` / `max_value`, `metric_percentile_min` / `_max` → `min_percentile` / `max_percentile`, `rank_by_metric_max` → `max_rank`; `bucket` → `metric_bucket`; `flag` → `flag_value`; `category` → `gene_categories`; `treatment_types` → `treatment_type`.
- **`not_found.publication_doi` → `not_found.publication_dois`** on `list_metabolite_assays`, `metabolites_by_quantifies_assay` and `metabolites_by_flags_assay`.
- **`kg_release_info(conn=…)`**: `conn` is keyword-only, like every other function.

### Added
- **GO transport route on `genes_by_metabolite` / `metabolites_by_gene`.** A third evidence source, `go_transport`, on by default: genes annotated to a GO term defined as moving the compound (e.g. siderophore transport). These are term definitions, not gene-level substrate calls. Filters `go_namespace` and `go_evidence`; opt-in `go_include_ancestors`. Route agreement: envelope `by_evidence_source_combination` and per-gene / per-metabolite `multi_source_*` counts. `gene_overview` and `list_organisms` gain `go_transport_metabolite_count`; `gene_overview.evidence_sources` can include `go_transport`.
- **TCDB reads as TCDB curates it.**
  - **Best-hit calls are new.** Besides the eggNOG and tier-truncated diamond calls, each transporter gene now records the specific TCDB systems its protein best matches (`tcdb_call='diamond_best_hit'`), so you can tell the cyanate from the nitrate ABC system on the gene itself. Ontology rows carry `tcdb_call` (and `tcdb_calls` for all the kinds behind a row), verbose rows add the alignment (`tcdb_best_hit_rank`, `tcdb_bitscore`, `tcdb_bitscore_ratio`, `tcdb_scov`), transport rows add `tcdb_identity`, and `gene_overview` adds `tcdb_best_hit_identity`. `genes_by_function` finds a gene by its best-hit system's name or substrate ("urea porter", "cyanate").
  - Unnamed subfamilies / systems show a readable `display_name` everywhere a TCDB name appears ("The General Secretory Pathway (Sec) Family — subfamily 3.A.5.7"), not a bare TCID.
  - `TcdbFamily.proteins` (e.g. `UrtA (R); UrtB (M)`) is searchable and shown on `ontology_term_details` / verbose `search_ontology`.
  - Term columns `tcdb_substrate_count`, `direction`, `direction_basis`; `tcdb_call` filter and `by_tcdb_call` envelope on the ontology tools.
  - Opt-ins: `include_tcdb_family_substrates` adds rows from a gene's family call to its systems' substrates (skipped above 200 substrates, reported in `tcdb_family_substrates_skipped`; `tcdb_family_substrates_not_shown` says what the default leaves out). `include_weak_tcdb_hits` adds below-threshold hits to `gene_ontology_terms` / `genes_by_ontology`.
  - `kg_release_info` lists the targets TCDB and GO drop by curation (`tcdb_substrate_excluded_targets`, `go_transport_excluded_targets`); `genes_by_metabolite` warns when a requested compound is one of them.
- **Metabolite identity.**
  - The 7 metabolite-id tools accept ids in any form (bare or prefixed KEGG / ChEBI / MNX / HMDB / InChIKey, including retired ids, reported in `resolved_aliases`).
  - `chebi.role:` ids reach GO and TCDB role edges on the gene tools.
  - `list_metabolites` gains `structure_kind` (`defined` / `generic` / `polymer`), `kegg_functional_categories`, `kegg_brite_classes` and `stereo_relatives`, as row fields, filters and envelope breakdowns. `metabolite_structure_kind` is also on `genes_by_metabolite` / `metabolites_by_gene` rows.
  - Stereo forms are separate nodes, so TCDB transport (on the unspecified form) and KEGG catalysis (on the specific form) can land on different nodes. `genes_by_metabolite` / `metabolites_by_gene` report relatives with genes in the organism. `include_stereo_forms=True` (`genes_by_metabolite`) adds them to the query.
  - The assay tools gain `stereo_assignment` (`as_reported` / `dominant_form_assumed`) as a row field, filter and envelope breakdown.
- **Control timing on experiments.** `control_timing` (`matched` / `baseline` / `mixed`) says whether a DE contrast's control was sampled at the same time as the treatment; `design_notes` says how. On `list_experiments` (with a filter and `by_control_timing`) and on every DE row.
- **Coculture partner roles.** `list_experiments(coculture_role='treatment' | 'background')`, verbose `coculture_partners` with each partner's role, and envelope `by_coculture_role`.
- **`background='annotated'` on `pathway_enrichment` / `cluster_enrichment`.** The universe is the genes the ontology annotates, within the default background, which matters for ontologies that cover only part of a genome (TIGR roles: 1,252 of 1,973 MED4 genes).
- **Filters say what they drop.** `genes_by_ontology` reports `size_filtered_terms` / `size_filtered_genes` and warns while a gene-set size bound is at its default (`min_gene_set_size=5` / `max_gene_set_size=500` had silently dropped 41 of 57 genes in one MED4 BRITE query). Element filters on `list_metabolites` / `metabolites_by_gene` report `no_formula_excluded` (compound classes have no formula and never match).
- **`docs://analysis/transport`**, a recipe page for transport questions across the KEGG, TCDB and GO routes.

### Changed
- **`summary=True` is smaller than a default page** on `resolve_gene`, `list_organisms`, `list_publications` and `list_experiments` (`list_organisms`: 51k → 6k chars). Long breakdowns there are capped at 10 with a `<key>_truncated` flag.
- **`list_metabolites(organism_names=…, evidence_sources=…)`** now means "this organism reaches the metabolite by that route". It used to mean "reaches it by any route, and some organism has evidence S", which made every strain look alike under `transport` (MED4 + `transport` + N: 147 → 20 rows).
- **`kg_schema` is fast and smaller.** It reads properties, types and relationship endpoints from the schema the KG publishes instead of sampling the graph: a full dump takes about 1 s (was 10–18 s) and ~35 KB (was ~46 KB). `source_labels` / `target_labels` name concrete labels only (no BioCypher parents such as `NamedThing`), and those parent labels are listed with no properties. Relationship descriptions carry reading caveats.
- **Docs are shorter.** Example responses show at most 3 rows (full tool pages 277k → 234k tokens), `docs://index` rows say when to read each page, and a review pass corrected stale counts and wording across all served docs.
- **New data in KG `0.1.0-alpha.8`** (details in the [KG release notes](https://github.com/wosnat/multiomics_biocypher_kg/releases/tag/kg-0.1.0-alpha.8)), so many counts differ from alpha.5:
  - 75 genome strains: 74 *Prochlorococcus* / *Synechococcus* / *Cyanobium* genomes from the Ford 2021 substrate-binding-protein survey, plus *Alteromonas macleodii* 83-1.
  - 11 papers, including the first knockout and gene-essentiality studies, *Alteromonas* TonB-dependent transporters and *Ruegeria pomeroyi* with a diatom partner.
  - Expression significance follows each paper's own criterion (significant DE edges ~102.6K → ~113.7K), and fold changes on six papers are corrected.
  - KEGG and TCDB refreshed (2026-11-01), InterPro 110.0, GO 2026-07-26; 182 KEGG pathways irrelevant to bacteria are dropped, so enrichment backgrounds shrink.

### Fixed
- **`kg_release_info` never showed a release's breaking changes.** The KG stamps them as `Schema_info.release_breaking`; the explorer read `breaking_changes`. `kg.breaking_changes` now carries them. KG `0.1.0-alpha.8` does not stamp its release notes yet (a KG-side fix), so both fields read null against it.
- **`ontology_term_details` dropped `ncbifam_family_count` on TIGR roles over MCP** (the Python API returned it). It is now a row field.
- **`kg_schema` omitted sparse properties** (e.g. `rank_up` / `rank_down` on expression edges) when its sample missed them.
- **Paging could repeat and skip rows** on `metabolites_by_gene`, `metabolites_by_quantifies_assay`, `metabolites_by_flags_assay`, `assays_by_metabolite` and `list_experiments` (e.g. `metabolites_by_gene(['PMM0331'])`: 229 rows paged, 44 never returned). Sort orders are now unique.
- **`gene_neighbors` could run Neo4j out of memory.** `window` is capped at 100, and very large detail requests are rejected with a "split into batches" error.
- **Ontology trust rows (`sources`) changed between identical KG builds** when edges tied; ties now break deterministically.
- **`search_homolog_groups` counted groups several times** in its envelope breakdowns (`'nitrogen'`: facets summed to 808 for 350 groups).
- **`ontology_landscape` hid `skipped_ontologies` and `warnings`** over MCP, so an ontology removed by a trust filter vanished silently.
- **Vocabulary warnings ignored case inconsistently** (`treatment_type=['Nitrogen']` returned rows and warned "matched nothing"); `list_clustering_analyses` / `gene_clusters_by_gene` matched treatment values case-sensitively.
- **`list_metabolites` reported a phantom `by_measurement_coverage` entry** on an empty match.
- **Python API:** `limit=None` on `genes_by_metabolite` / `metabolites_by_gene` raised `TypeError`; a bare string passed to a list parameter matched per character. Both now behave like the other functions.

## [0.1.0-alpha.5] - 2026-09-15
**KG requirement:** this release targets KG `0.1.0-alpha.7` (the
KG-side sync that adds the organism annotation rollups, the
`ControlledVocabulary` hash, and the paper batch below). It adds a new MCP
tool (`ontology_term_details`) and changes row shapes, so the explorer
version becomes `0.1.0-alpha.5` and the KG's `mcp_min_version` must be
coordinated to `0.1.0a5` ahead of the KG release.

### Added
- Docs review 2026-09-15 (release Phase 1b, six-surface reviewer pass): 33 findings (3 P1), 32 fixed — highlights: the shared `organism` param description now states the real matching contract per tool family (widening word-match vs single-organism raise vs substring CONTAINS on the assay drill-downs); stale "never flagged pathway maps" / "must be prefixed" / "always 0" claims corrected; `python_api.md` limit-default and `kg_release_info(conn)` exceptions documented (source-side alignment → backlog 2.15); DE-tool response-model field texts caught up with the 2b.6a filters.
- `treatment_type` / `background_factors` filters on both DE tools (`differential_expression_by_gene`, `differential_expression_by_ortholog`) — same array-containment, case-insensitive semantics as `list_experiments`; genes whose edges all fail the filters land in `filtered_out` (by-gene), unknown values add envelope `warnings` on both tools (backlog 2b.6a). `differential_expression_by_ortholog` now also warns on unknown `growth_phases` values (previously `warnings` was always `[]`).
- `docs://index` — directory of every `docs://` page with per-entry approximate token size and read-when guidance, registered first so it is the natural discovery entry point.
- `docs://tools/{name}/full` — full tool pages (every example, verbose fields, complete chaining/mistakes lists), split out from the now-brief default `docs://tools/{name}` page.
- `docs://analysis/expression` — DE-tooling reference page (`differential_expression_by_gene` / `differential_expression_by_ortholog` / `gene_response_profile`, plus the `response_matrix` / `gene_set_compare` Python wrappers), moved out of `docs://guide/python_api` (closes backlog 3.14).
- `examples/*.py` scenario `# CONTENTS` TOC comment blocks (`pathway_enrichment.py`, `metabolites.py`, `ontology_terms.py`, `annotation_evidence.py`) naming each scenario function and its rough line number.
- Docs lint suite `tests/unit/test_docs_lint.py` (link integrity, stale identifiers from `inputs/lint/stale_identifiers.yaml`, quoted vocabulary values vs `inputs/lint/vocab_snapshot.yaml`, CLAUDE.md table shape, tool-inventory coherence incl. `start_here` routing) + `tests/integration/test_docs_kg_claims.py` (`-m kg`: every KG number the docs quote, from `inputs/lint/kg_claims.yaml`; vocab snapshot == live).
- `scripts/refresh_examples.py` — executes every YAML example `call` through an in-memory MCP client and rewrites (`--write`) or checks (`--check`) the `response:` block against the live KG; `tests/integration/test_about_examples.py::test_example_response_values_match_live` fails on drift. Example entries accept `illustrative: true` + `note:`.
- `scripts/snapshot_vocab.py` — regenerates the offline vocabulary snapshot after a KG rebuild.
- `docs://examples/annotation_evidence.py` registered (was referenced but not served); `examples/pathway_enrichment.py` rebuilt with the `--scenario landscape|de|cluster|ortholog|custom` interface.
- KG handoff `docs/kg-specs/2026-08-29-docs-review-kg-asks.md` (DOC-001..008).

- **Silent-zero warnings, shared helper.** New
  `_closed_vocab_warnings` / `_organism_zero_match_warning` helpers replace
  2b.1's per-field version; wired into `genes_by_function`, `list_experiments`,
  `list_publications`, `list_organisms`, `list_derived_metrics`,
  `list_clustering_analyses`, `gene_derived_metrics`, `gene_clusters_by_gene`,
  `genes_by_numeric_metric`, `genes_by_boolean_metric`,
  `genes_by_categorical_metric`, `genes_by_metabolite`, `metabolites_by_gene`,
  `list_metabolite_assays`, `differential_expression_by_gene`,
  `gene_response_profile`. New `warnings: list[str]` envelope key on 8
  response models that lacked it (`ListOrganismsResponse`,
  `GenesByFunctionResponse`, `ListPublicationsResponse`,
  `ListExperimentsResponse`, `ListClusteringAnalysesResponse`,
  `GeneDerivedMetricsResponse`, `ListDerivedMetricsResponse`,
  `GeneClustersByGeneResponse`). Warning text: `"<param> value '<v>' matched
  nothing — valid values: ... (list_filter_values(filter_type='<type>'))"` /
  `"organism '<v>' matched no organism — see list_organisms()"`.
- **Bare ontology/ortholog-group ID coercion + locus-tag case warning.**
  `genes_by_ontology`, `ontology_term_details`,
  `genes_by_homolog_group`, `differential_expression_by_ortholog`,
  `pathway_enrichment`, `cluster_enrichment` accept bare term / group ids
  (e.g. `ko00910` → `kegg.pathway:ko00910`, `GO:0006979` → `go:0006979`,
  `CK_00000570` → `cyanorak:CK_00000570`) and report the mapping in new
  `resolved_aliases: dict[str, list[str]]` (top-level on the first four,
  nested under `term_validation` on the two enrichment tools). 11 tools
  (`gene_overview`, `gene_details`, `gene_homologs`, `gene_aa_sequence`,
  `gene_neighbors`, `gene_ontology_terms`, `differential_expression_by_gene`,
  `gene_response_profile`, `gene_derived_metrics`, `gene_clusters_by_gene`,
  `metabolites_by_gene`) warn `"<input> not found; '<existing>' differs only
  by case"` on a locus_tag that differs only by case from a real
  `Gene.locus_tag` (locus tags are never normalised).
- **DM drill-down wrong-kind / impossible-filter routing.**
  `genes_by_numeric_metric` / `genes_by_boolean_metric` /
  `genes_by_categorical_metric` now classify a wrong-kind
  `derived_metric_ids` / `metric_types` entry as `not_matched_*` (not
  silently empty) with a `warnings` entry naming the sibling tool (`"<id>
  exists as value_kind=<kind> — use <tool>"`); an organism with no edges for
  the selected DM(s) sets `not_matched_organism` and names the DM's real
  organisms (previously misfired even on a wholly-absent `metric_type`).
  `genes_by_numeric_metric.bucket` is now `list[Literal['top_decile',
  'top_quartile', 'mid', 'low']]` — an unlisted value now raises a
  validation error instead of silently matching nothing.
  `genes_by_boolean_metric(flag=False)` on a positive-only DM warns `"<id>
  stores positive flags only — flag=False cannot match; read
  by_metric[*].false_count"`. `gene_derived_metrics` gained the same
  sibling-tool warning for a wrong-kind id.
- **BRITE requires `tree`; Lucene errors are readable.**
  `pathway_enrichment` / `cluster_enrichment` raise
  `ValueError("ontology='brite' needs tree= (12 trees; see
  list_filter_values(filter_type='brite_tree')) — a tree-less run mixes
  taxonomy and function terms.")` before any query when `ontology='brite'`
  and `tree` is omitted. Every fulltext-search tool's final retry
  (`genes_by_function`, `search_ontology`, `search_homolog_groups`,
  `list_publications`, `list_experiments`, `list_metabolites`,
  `list_clustering_analyses`, `list_derived_metrics`,
  `list_metabolite_assays`) now raises a readable `ValueError("search_text
  ... is not valid Lucene syntax: ...")` instead of the raw Neo4j driver
  exception on a persistent parse failure. `search_ontology` appends
  `"search_text was sanitised to '<q>'"` to `warnings` when its
  escape-and-retry changed the query.
- **Remaining silent paths on assays, clusters, metabolite IDs.**
  `list_metabolite_assays` / `assays_by_metabolite` warn
  `"organism '<name>' has no metabolomics assays — organisms with assays:
  ..."` when the organism resolves genomically but has zero
  `MetaboliteAssay` nodes. `genes_in_cluster(analysis_id=)` gains
  `not_found_analysis: str | None` (an unknown `analysis_id` no longer
  looks identical to "exists, zero clusters") plus a `warnings` entry.
  `genes_by_metabolite` /
  `list_metabolites` warn `"'<v>' is not a metabolite id — resolve names
  with list_metabolites(search_text=...)"` on a `metabolite_ids` entry
  matching no recognized id shape at all. `list_metabolites(elements=...)`
  silently normalises case / full-name element inputs and reports
  genuinely unrecognized ones in new `not_found.elements`.
  `metabolites_by_quantifies_assay` / `metabolites_by_flags_assay` classify
  a wrong-kind `assay_id` as found-but-wrong-kind with a sibling-tool
  warning instead of `not_found`.

- **Bare / xref metabolite-ID coercion** (closes KG-MET-014 explorer-side).
  Every `metabolite_ids` / `exclude_metabolite_ids`
  parameter on the 7 chemistry + metabolomics tools (`list_metabolites`,
  `genes_by_metabolite`, `metabolites_by_gene`, `list_metabolite_assays`,
  `metabolites_by_quantifies_assay`, `metabolites_by_flags_assay`,
  `assays_by_metabolite`) now accepts bare `C00064`, `CHEBI:17234` / `17234`,
  `HMDB…` and `MNXM…` and resolves them to the canonical `Metabolite.id`
  via the node xrefs before the query runs (previously a silent
  `not_found`). Canonical `kegg.compound:` / `chebi:` / `mnx:` inputs pass
  through with zero extra round-trips. Ambiguous CHEBI / HMDB / MNXM aliases
  expand to every matching node and append a `warnings` entry; unresolved
  inputs stay verbatim in `not_found`. New envelope key `resolved_aliases`
  (`{input: [canonical, ...]}`) on all 7; `warnings` added to
  `list_metabolites`, `list_metabolite_assays`, `assays_by_metabolite`.
  Exclude-wins-on-overlap is evaluated on canonical IDs. Outfacing lint
  gained release-note framing patterns (`previously`, `are now resolved`).

- `list_filter_values` description parity: every
  vocabulary-backed filter type now puts the property-level
  `ControlledVocabulary` text once on the envelope `description`, and rows
  carry the per-value meaning from the KG's new `value_descriptions` (B1,
  2026-08-29 rebuild — 39 nodes, the whole trust surface) with the
  redundant `"<value>: "` prefix stripped. Rows without per-value text
  (`cluster_type`, `interpro_type`, …) omit the key. Before, the trust
  types repeated the property paragraph on every row and left the
  envelope null.
- **Annotation-trust surface** on the ontology tools. Every gene→term edge
  across the 14 functional-edge ontologies carries a compact `evidence`
  column (five-rung ladder `curated > signature > homology >
  family_inferred > domain_inferred`); `sources[]`, `evidence_score`
  (`[0, 1]` composite) and `tier` are verbose. New filters on
  `genes_by_ontology`, `gene_ontology_terms`, `pathway_enrichment`,
  `cluster_enrichment` and `ontology_landscape`: `sources`, `evidence`,
  `max_tier`, `min_evidence_score` (the only numeric cutoff in the surface),
  `call_class` (MEROPS) and `interpro_type` (InterPro; required on InterPro
  enrichment). All default to `None` and never narrow a result unless set.
  Full-match envelope rollups `by_evidence` / `by_tier` / `by_sources` /
  `by_call_class` / `evidence_score_stats`, plus `evidence_score_signals`
  whenever `min_evidence_score` is set. Rows carry only the trust columns
  their ontology owns (strip rule). See `docs://analysis/annotation_evidence`.
- **InterPro, NCBIfam and MEROPS** registered as ontologies 15–17 across the
  ontology tools and both enrichment tools. `ontology_landscape` breaks
  InterPro rows down per `interpro_type` and reports `best_interpro_type`.
- `ontology_term_details` MCP tool — batch term lookup across all 17
  ontologies: parents, children, bridge links (`links_out`), direct and
  subtree gene / organism counts, per-ontology native detail; `not_found`
  for unknown IDs.
- `search_ontology` **browse mode**: omit `search_text` to list an
  ontology's terms ranked by `gene_count` (`mode: 'browse'`, `by_level`
  rollup). `ontology` now accepts a list (or `None` for all 17) with
  lockstep paging (`limit` / `offset` apply per ontology; `by_ontology`
  carries per-ontology truncation). New params `min_gene_count`, `organism`
  (adds `organism_gene_count`), `interpro_type`, `verbose` (term
  `description`). Every row carries `gene_count`, `organism_count` and
  `ontology_type`.
- `gene_overview` rows: `merops_classes` (list — a gene can carry both a
  `peptidase` and a `nonpeptidase_homolog` call), `ncbifam_family_count`,
  `merops_evidence_score_max` (sparse, uncoalesced — rank, don't filter);
  envelope `by_merops_class`, `has_ncbifam`.
- `list_filter_values` trust types (`evidence`, `sources`, `call_class`,
  `interpro_type`, `ncbifam_family_type`, `merops_catalytic_type`,
  `merops_family_class`, `best_hit_kind`, `pfam_support`,
  `attachment_depth`) read from the KG's `ControlledVocabulary` nodes with a
  live pivot-query fallback (`source: 'pivot'` + warning), and the
  config-derived `trust_axes` / `link_kinds` (scoped by `ontology=`).
- Per-ontology reference pages `docs://ontologies/{key}` (17 pages + index)
  generated from `inputs/ontologies/*.yaml`; `docs://analysis/annotation_evidence`
  methodology guide; runnable examples `examples/annotation_evidence.py`
  and `examples/ontology_terms.py`.
- `kg_release_info` **vocabulary-set assert**: a sixth assert bucket
  (`controlled_vocabularies_hash`) compares the KG's
  `Schema_info.controlled_vocabularies_hash` with the hash the explorer was
  built against. A mismatch, or a KG that predates the vocabulary contract,
  yields `warn` (never worse) with a summary sentence explaining that
  filters still validate live and `list_filter_values` reads live, but
  quoted value lists in `docs://ontologies` pages and parameter descriptions
  may be stale. `kg.controlled_vocabularies_hash` is surfaced. The pin is
  re-set at explorer release time to equal the live KG's hash.
- `genes_by_metabolite` / `metabolites_by_gene` detail rows carry
  `transport_substrate_resolution` on the transport arm (`resolved` |
  `family_inferred`; `None` on metabolism rows). It is the gene's
  KG-authoritative value repeated on each of that gene's transport rows —
  not a per-substrate fact (`substrate_depth` is) — so a batch scan can drop
  `family_inferred` rows without a join back to `top_genes[]` / `by_gene[]`.
- `list_organisms` rows: annotation-coverage counts `peptidase_gene_count`,
  `nonpeptidase_homolog_gene_count`, `interpro_gene_count`,
  `ncbifam_gene_count` (distinct genes, zero-filled); envelope
  `by_annotation_capability` (top 10 of the matched set by
  `peptidase_gene_count` desc then `preferred_name`, all four columns,
  all-zero rows excluded). No count filter by design — read the ranking.
- `list_filter_values(filter_type='cluster_type')` — the six
  `ClusteringAnalysis.cluster_type` values from `ControlledVocabulary`
  (`time_course`, `diel`, `condition_comparison`, `expression_bin`,
  `decay_pattern`, `genomic_island`), pivot fallback + warning if the node is
  missing. The `cluster_type` parameter descriptions on
  `list_clustering_analyses` / `gene_clusters_by_gene` now point here;
  `VALID_CLUSTER_TYPES` is the offline fallback (updated to 6 values).

- `genes_by_metabolite` / `metabolites_by_gene` transport rows carry
  `tcdb_evidence_score` (the KG's 5-signal composite on the gene × family
  edge, float in [0, 1]); rows rank by it within a depth tier. No score
  filter param by design — rank, don't filter. Envelope per-gene entries
  (`top_genes[]` / `by_gene[]`) gain `transport_substrate_resolution` and
  `tcdb_evidence_score_max`.
- `gene_overview` rows: `tcdb_evidence_score_max` (float | null; null = no
  TCDB call, never coalesced), `transported_metabolite_count` (int) and
  `transport_substrate_resolution` (`resolved` | `family_inferred` | null).
- `gene_overview` rows: `tcdb_family_count` (TCDB families at the deepest
  attachment only — the corrected successor of the removed
  `transporter_count`, which counted superseded ancestors) and
  `cazy_family_count`; envelope `has_tcdb` / `has_cazy`. Both read KG
  precomputes: the KG redefined `Gene.tcdb_family_count` to the
  deepest-attachment count in the 2026-08-29 rebuild
  (`docs/kg-specs/2026-08-29-gene-overview-family-counts-asks.md`), and a
  `-m kg` invariant test keeps it equal to the live edge count. Spec
  `docs/tool-specs/2026-08-29-gene-overview-family-counts.md`.
- Regression goldens regenerated for the 2026-08-29 gene-mapping rebuild
  (KG `fix(gene-mapping)`: NCBI↔Cyanorak position fallback by stop codon +
  frame; 423 shadow gene ids vanished, 359 paper rows re-homed; 127,458 →
  127,035 genes). 41 goldens moved: tied-score reordering, gene counts a
  few lower, shadow locus_tags gone.
- `list_metabolites` rows: `transporter_gene_count` (distinct genes over
  deepest TCDB attachments, all organisms) — pairs with `catalyst_gene_count`
  so transport-only reads `0 / >0`.
- `list_organisms` rows and `by_metabolic_capability[]` entries:
  `transported_metabolite_count`.
- Spec: `docs/tool-specs/2026-08-20-tcdb-substrate-depth-migration.md`.

### Breaking
- `mass_min` / `mass_max` → `min_mass` / `max_mass` (`list_metabolites`)
- `value_min` / `value_max` → `min_value` / `max_value` (`metabolites_by_quantifies_assay`)
- `metric_percentile_min` / `metric_percentile_max` → `min_percentile` / `max_percentile` (`metabolites_by_quantifies_assay`)
- `rank_by_metric_max` → `max_rank` (`metabolites_by_quantifies_assay`)
- `publication_doi` → `publication_dois` (`list_experiments`, `list_clustering_analyses`, `list_derived_metrics`, `gene_clusters_by_gene`, `gene_derived_metrics`, `genes_by_numeric_metric`, `genes_by_boolean_metric`, `genes_by_categorical_metric`, `list_metabolite_assays`, `metabolites_by_quantifies_assay`, `metabolites_by_flags_assay`)
- `bucket` → `metric_bucket` (`genes_by_numeric_metric`)
- `flag` → `flag_value` (`genes_by_boolean_metric`)
- `category` (`str`) → `gene_categories` (`list[str]`) (`genes_by_function`)
- `treatment_types` → `treatment_type` (`gene_response_profile`)
- `treatment_type` / `background_factors` / `growth_phases`: `str` → `list[str]` (`list_publications`)
- `omics_type`: `str` → `list[str]` (`list_clustering_analyses`, `list_derived_metrics`)
- `outputSchema` no longer emitted on `tools/list`

### Changed
- Generated tool pages default to a brief summary (params + one worked example); the full page (all examples, verbose fields) moved to `docs://tools/{name}/full`.
- `docs://guide/conventions` cut to its cross-tool core (~7k tokens); the chemistry sections (transport trust ladder, direction-agnosticism, metabolite ID forms) now live on `docs://analysis/metabolites` and the trust-surface sections on `docs://analysis/annotation_evidence`, with one-paragraph pointers left behind (closes backlog 3.15).
- `docs://guide/start_here` trimmed to the family table + response shapes, with cross-feeding and DE-by-functional-class recipes and an enrichment "step 0" added.
- MCP server instructions are size-aware — name `docs://index` first and carry its approximate resource sizes so agents pick brief vs. full pages deliberately.
- `differential_expression_by_ortholog` accepts `direction='both'` (runs up and down per group × experiment × timepoint, matching `differential_expression_by_gene`).
- `search_ontology.ontology` and `list_filter_values.ontology` typed to the closed 17-key ontology enum instead of a bare `str`.
- `list_clustering_analyses` matches `omics_type` case-insensitively.
- Tool descriptions rewritten to a five-slot template (what / when / params / returns / see-also), each ≤ 600 chars; shared parameter descriptions (`organism`, `limit`, `summary`, trust filters, the ontology key, …) centralized in `mcp_server/params.py` instead of re-described per tool.
- Python-API deprecation aliases for the renames above (`api/_compat.deprecated_alias`: `publication_doi`, `bucket`, `flag`, `category`, `treatment_types`, `mass_min`/`mass_max`, `value_min`/`value_max`, `metric_percentile_min`/`metric_percentile_max`, `rank_by_metric_max`, and the bare-`str` vocab filters) keep working one release and will be removed in `0.1.0-alpha.6`.
- `differential_expression_by_gene` envelope drops `n_experiments` (an exact duplicate of `experiment_count`; the ortholog twin only ever had `experiment_count`). Read `experiment_count`. (llm-review 2b.8)
- `resolve_gene` and `list_publications` gain `summary: bool = False` (envelope only, rollups uncapped) — the last two capped-rollup tools without it, so `by_organism` can always be read in full (on `resolve_gene` its counts then sum to `total_matching`). 36 of 42 tools now accept `summary=True`. (llm-review 2b.7)
- **LLM-consumer response diet.** Six related trims, each
  measured on a live call through `fastmcp.Client` (`len(json)//4`):
  - `differential_expression_by_gene`: `experiments[]` rows go compact by
    default — `experiment_id`, `treatment_type`, `table_scope`,
    `is_time_course`, `matching_genes`, `rows_by_status`, `omics_type`
    only; `experiment_name`, `background_factors`, `coculture_partner`,
    `table_scope_detail`, `timepoints` move behind `verbose=True`. New
    envelope key `n_experiments` (full count, computed before any
    trimming). `differential_expression_by_gene(locus_tags=['PMM1171'],
    summary=True)`: 22,095 chars / ~5,523 tokens → 12,586 chars / ~3,146
    tokens.
  - `pathway_enrichment` / `cluster_enrichment` gain `include_nonsignificant:
    bool` (MCP default `False` — only rows with `p_adjust < pvalue_cutoff`
    are returned; package default stays `True`, unchanged for existing
    scripts). MCP `limit` default 100→25 (`pathway_enrichment`) / 5→25
    (`cluster_enrichment`). `total_matching` now counts the pageable
    subset under the active filter (the significant-only count when
    `include_nonsignificant=False`); `n_significant` and the summary
    breakdowns (`by_experiment`, `by_cluster`, `cluster_summary`, …)
    always read the full tested set regardless of the flag.
    `pathway_enrichment(organism='MED4', experiment_ids=[<first MED4
    nitrogen experiment>], ontology='kegg', level=1)`: 105,614 chars /
    ~26,403 tokens → 19,817 chars / ~4,954 tokens.
  - MCP-side `limit` defaults resized for a context window (Python-package
    defaults unchanged): `genes_by_ontology` 500→50, `gene_ontology_terms`
    5→50, `genes_in_cluster` / `gene_clusters_by_gene` /
    `genes_by_numeric_metric` / `genes_by_boolean_metric` /
    `genes_by_categorical_metric` 5→25, `ontology_landscape` unlimited→15
    (`limit=None` still returns every row). Batch tools (`gene_overview`,
    `gene_details`, `gene_aa_sequence`, `gene_homologs`, `gene_neighbors`)
    move to `limit: int | None = None`, resolved to `max(25,
    len(locus_tags) * k)` (k = fan-out per tool, e.g. 1 for `gene_overview`
    / `gene_details` / `gene_aa_sequence`, 5 for `gene_homologs`,
    `2*window+1` for `gene_neighbors`) whenever the caller doesn't pass an
    explicit `limit`.
  - Detail calls (`summary=False`, the default, or tools without a
    `summary` param) cap every ranked `by_*` / `top_*` breakdown to its
    first 10 entries, sorted desc by its ranking count, with a sparse
    `<key>_truncated: true` sibling key added only when a list was
    actually capped; `summary=True` returns each list in full. Applies to
    `list_experiments` (`by_publication`, `by_metric_type`, `by_organism`,
    `by_treatment_type`, `by_background_factors`), `list_organisms`
    (`by_metric_type`, `top_annotation_capability`,
    `top_metabolic_capability` — previously hard-capped at 10 even in
    `summary=True`), `list_publications` (`by_metric_type`, `by_organism`),
    `resolve_gene` (`by_organism`), `genes_by_function` (`by_organism`),
    `metabolites_by_gene` (`top_metabolite_pathways`, `by_element`),
    `genes_by_metabolite` (`top_genes`, `top_reactions`,
    `top_tcdb_families` — previously hard-capped unconditionally),
    `differential_expression_by_gene` (`experiments`), and
    `pathway_enrichment` (`by_experiment`, now sorted desc by
    `n_significant`; `top_pathways_by_padj` is a genuine top-10 in both
    modes, sorted by `p_adjust` ascending, with no `_truncated`
    companion).
    `list_experiments(organism='MED4')`: 13,600 chars / ~3,400 tokens →
    12,132 chars / ~3,033 tokens.
  - Compact rows drop parent-constant / verbose-only fields that were
    previously serialized as `null` on the wire: `genes_by_metabolite` /
    `metabolites_by_gene` (`GeneReactionMetaboliteTriplet` moved onto the
    `SparseRow` base so its 9 already-verbose-only keys —
    `gene_category`, `metabolite_inchikey`, `metabolite_smiles`,
    `metabolite_mnxm_id`, `metabolite_hmdb_id`, `reaction_mnxr_id`,
    `reaction_rhea_ids`, `tcdb_level_kind`, `tc_class_id` — are genuinely
    absent, not `null`, in compact mode); `genes_by_numeric_metric` /
    `genes_by_boolean_metric` / `genes_by_categorical_metric` drop
    `name`, `value_kind`, `rankable`, `has_p_value`, `organism_name` from
    each row in compact mode (all present in `by_metric`); `list_derived_metrics`
    drops `has_p_value`, `field_description`, `experiment_id`,
    `publication_doi`, `compartment`, `omics_type`, `treatment_type`,
    `background_factors`, `growth_phases` in compact mode (`unit` stays
    compact — a numeric DM's `value` is unreadable without it).
    `metabolites_by_gene(['PMM0913'], 'MED4')`: 34,580 chars / ~8,645
    tokens → 12,319 chars / ~3,079 tokens.
  - `kg_schema` accepts `labels: list[str] | None`, `relationship_types:
    list[str] | None`, and `section: Literal['nodes', 'relationships',
    'both'] = 'both'` to scope the introspection instead of always
    dumping the whole graph; unknown values land in the new
    `not_found_labels` / `not_found_relationship_types` envelope keys
    (always present, `[]` when clean) rather than a silent empty entry.
    Property-sample queries are now deterministically ordered
    (`ORDER BY coalesce(n.id, elementId(n))` / `ORDER BY elementId(r)`)
    so repeated calls return byte-identical results. `kg_schema()` (full,
    unscoped dump — the only call shape available before this change):
    39,690 chars / ~9,922 tokens → `kg_schema(labels=['Gene'])`: 21,475
    chars / ~5,368 tokens.
- **KG rebuild 2026-08-29T18:29Z absorbed** (docs-review asks DOC-001/002/004/006, `docs/kg-specs/2026-08-29-docs-review-kg-asks.md` §4). Gene count unchanged (127,035). `controlled_vocabularies_hash` re-pinned `a7c97e00…` → `1f671eae…` (`Gene_has_pfam.evidence` gains `family_inferred`; `compartment` loses the never-used `spent_medium` / `lysate`). 10 goldens regenerated (9 from the eggNOG rung flip / KEGG global-map flag, 1 from the earlier NaN→None enrichment fix); 27 YAML example responses refreshed; 0 test pins moved. Prose rewritten wherever it described the old behaviour: eggNOG-only GO / EC / Pfam / CAZy edges now read `family_inferred` (score 0.333), never `curated`; `informative_only=True` now drops 11 of the 13 KEGG global / overview maps (`ko01100` …; `ko01310` / `ko01320` stay informative); `KeggTerm.direct_gene_count` is KO-only; compartment vocabulary is four values. Two behavioural `kg_claims` (eggNOG rung, KEGG map flags) guard the flips. `-m kg`: integration 2,753 / regression 176 green.
- **Docs review sweep (2026-08-29):** every served doc surface re-verified against code and the live KG. Highlights: treatment / background vocabulary values quoted in ~40 sites replaced with live values; organism-matching described uniformly (word-based on `preferred_name` + `name_synonyms`); `not_found` shapes documented as the three real forms; `organism_gene_count` subtree scope on both tools; `informative_only` defaults and KEGG informativeness described as live (KO-level only — `ko01100` is not flagged; `map00001` never existed); evidence-rung glosses replaced by one canonical section in `docs://analysis/annotation_evidence` (eggNOG-only GO/EC/Pfam/CAZy edges read `curated` today — KG ask DOC-001); TIGR two-level hierarchy + NCBIfam→TigrRole router surfaced in concepts / `ontology_term_details` / annotation_evidence; `enrichment.md` rewritten with runnable recipes (773 → 532 lines); `concepts.md` inline node counts dropped; CLAUDE.md tool table trimmed to routing one-liners (≤ ~620 chars/row) and the removed CLI struck from CLAUDE.md / README; every YAML example response regenerated from the live KG (`scripts/refresh_examples.py --write`) and fabricated example inputs replaced with real IDs.
- Generator: `## Common mistakes` heading always; union param types render every arm (`string | list[string] | None`); package-import key list no longer drops `returned` / `truncated`; ontology pages carry an "Applicable filter types" section instead of empty vocabulary boilerplate; `index.md` gains Levels / Hierarchy / Trust columns; `_NODE_PROP_NOTES` filled for every ontology label prop.

- `search_ontology.organism_gene_count` (and the `min_gene_count` floor when
  `organism` is set) is now SUBTREE-scoped — term + descendants, the same
  scope as `gene_count` and as `ontology_term_details.organism_gene_count`.
  Was: the term's direct edge only. Leaf terms are unchanged; ancestor rows
  gain the descendants' genes (GO `go:0008150` MED4: 1134).
- `docs://ontologies/{key}` pages no longer embed a build-time snapshot of
  `ControlledVocabulary` values (the build output depended on whether a KG
  was reachable); they point at `list_filter_values(..., ontology=key)`,
  which reads live. `scripts/build_about_content.py --live-vocab` opts back in.
- `list_organisms(organism_names=)` now resolves through the shared organism
  resolver (case-insensitive word match on `preferred_name` + `name_synonyms`,
  gene-bearing taxa) — `'MED4'` works here like in every other tool. An exact
  `preferred_name` still matches gene-less treatment taxa. Was: exact
  `preferred_name` only.
- Unit lint: user-facing text (tool docstrings, field descriptions, about
  yaml, skill docs) may not contain internal build shorthand (`PR 3b`,
  `slice 4`) — `tests/unit/test_no_internal_shorthand_in_docs.py`.
- `search_ontology.by_level` is emitted only for a single-ontology browse
  (`[]` when `ontology` spans several) — level scales differ per ontology,
  so summing them was meaningless.
- `ontology_term_details`: dropped a redundant api-side `link_kinds`
  re-filter (the query already narrows the bridge union). No behaviour change.
- One-edge-per-(gene, term) rebind tie-break: when two edges reaching a
  rollup term share the primary rank key (`evidence_score` /
  `confidence_score`), the deepest attachment (highest `level`) wins
  (`apoc.coll.sortMulti([rank_key, 'attachment_level'])`). A rollup row
  no longer reports a `superseded` ancestor edge over an equal-scored
  most-specific descendant (PMM0392 @ `tcdb:3.A.1`). Trust columns move
  on a few multi-edge rollup rows.
- **Breaking envelope keys:** `list_organisms.by_metabolic_capability` →
  `top_metabolic_capability` and `by_annotation_capability` →
  `top_annotation_capability` (project rule: `top_*` = hard-coded top-N,
  `by_*` = full frequency; both are top-10 rankings).
- **Two-state strings (KG hand-off 2026-08-28, HO-001).** The eight
  boolean-like KG properties are now named string pairs instead of
  `'true'` / `'false'` (`is_time_course`: `time_course` /
  `single_time_point`; `reports_fold_change`: `fold_change` /
  `no_fold_change`; `rankable`: `rankable` / `not_rankable`; `has_p_value`:
  `p_value` / `no_p_value`; `Derived_metric_quantifies_gene.significant`;
  `Derived_metric_flags_gene.value`: `flagged` / `not_flagged`;
  `Assay_flags_metabolite.flag_value`: `detected` / `not_detected`). Tool
  parameters and `bool` output columns are unchanged (one `two_state()`
  coercion helper in `kg/constants.py`); the surfaces that echo the KG
  literal change value: `differential_expression_by_ortholog`
  `experiments[*].is_time_course` (`list_experiments` coerces to bool) and
  `genes_by_boolean_metric.by_value[*].value`. `metabolites_by_flags_assay`
  / `assays_by_metabolite` `by_value` / `by_flag_value` rollups are now
  coerced to `bool` in Cypher (previously relied on pydantic parsing
  `'true'`). Pinned `EXPECTED_CONTROLLED_VOCABULARIES_HASH` re-pinned to
  the 2026-08-28 build (`sha256:d7191e2a…`); 8 new closed vocabularies.
- **Meiothermus taxid correction (HO-002).** The Bernstein 2017 treatment
  taxon is `ncbitaxon:277` (was `ncbitaxon:1299`, which is *Deinococcus
  radiodurans*). `OrganismTaxon` gains sparse `name_synonyms` /
  `taxonomy_note`; the shared organism resolver now also matches words
  against `name_synonyms` (`'Meiothermus taiwanensis'` resolves).
- `genes_by_boolean_metric` docs corrected: `flag=False` returns
  tested-absent rows on the 11 of 27 boolean DMs that store `not_flagged`
  edges (Biller 2022, Voigt 2014, Hennon 2015, Steglich 2010); only the
  rest are positive-only. Read `by_metric[*].false_count` (filtered slice)
  or `dm_false_count` (full DM; the KG precompute was 0 until the
  2026-08-28 rebuild — KG ask R6, fixed). The earlier "returns 0 rows on
  every DM" statement was wrong.
- `list_filter_values(filter_type='cluster_type')` carries the vocabulary
  description once, on the new envelope `description` key; per-row
  `description` is absent (trust filter types keep the per-row text and
  also populate the envelope key when every row agrees).
- `ontology_term_details` compact `links_out[]` rows omit `props` entirely
  (verbose-only) instead of emitting `props: null`.

- **Breaking:** PSORTb / SignalP native columns `localization_score` and
  `signal_peptide_*` on ontology rows moved from compact to verbose — they
  are ontology-specific scalars, now under the same verbose-only rule as
  every other native trust detail (`confidence_score`, `evalue`,
  `bit_score`, ...). Pass `verbose=True` to read them.
- **Breaking:** row-level result models serialize **sparsely** on the MCP
  wire: a key that was never set is omitted, an explicit `null` is kept.
  Absent means "not applicable to this row" (a verbose-only column on a
  compact call, a trust axis this ontology does not carry); `null` means
  "applicable, but this record has no value". `genes_by_metabolite` /
  `metabolites_by_gene`, `assays_by_metabolite` and
  `discussed_by_publication` keep their None-padded union shape. See
  `docs://guide/conventions`.
- `search_ontology` with an empty `search_text` no longer raises — it
  browses (see browse mode above).
- `gene_ontology_terms.ontology` accepts a list (or `None`); a trust filter
  carried by only some of the requested ontologies applies to those and
  drops the rest into `skipped_ontologies` with a warning, one carried by
  none raises.
- TCDB leaf rows (`gene_ontology_terms(mode='leaf')`) exclude
  `attachment_depth='superseded'` ancestor attachments unless
  `include_superseded=True`.
- `Experiment.table_scope` is now sparse: absent (never `""`) on
  experiments with no differential-expression table. `list_experiments`
  loses the `""` bucket in `by_table_scope`; `table_scope=[...]` filters
  simply never match those experiments.
- `treatment_type` is dense and non-empty on `Experiment`,
  `ClusteringAnalysis`, `DerivedMetric` and `MetaboliteAssay`; a
  characterization study with no perturbation carries a measurement-type
  value such as `rna_decay` / `tss_mapping` / `genomic_analysis`.
  `background_factors` is dense, `[]` only on sequence-only clustering
  analyses. `treatment_type` gains the values `chemical`, `oxygen`,
  `rna_decay`, `tss_mapping`, `genomic_analysis`; `growth_phases` stays an
  open vocabulary.
- KG paper batch absorbed: 48 organisms (adds *Synechococcus* WH8109),
  49 publications, 209 experiments; new `DerivedMetric` metric types
  (mRNA half-life / decay time, TSS and promoter features) are discoverable
  via `list_derived_metrics`. Schema baseline and regression goldens
  refreshed accordingly.

- **Breaking:** `genes_by_metabolite` / `metabolites_by_gene` param
  `transport_confidence` renamed to `substrate_depth`
  (`list['most_specific' | 'inherited']`, transport arm only). The retired
  values `substrate_confirmed` / `family_inferred` raise `ValueError` with a
  rename pointer. Row field `transport_confidence` → `substrate_depth`
  (straight from the KG edge). Envelope renames: `by_transport_confidence`
  → `by_substrate_depth` (key `substrate_depth`),
  `transport_substrate_confirmed_rows` / `transport_family_inferred_rows` →
  `transport_most_specific_rows` / `transport_inherited_rows`. Detail sort is
  now metabolism → `most_specific` → `inherited`, then `tcdb_evidence_score`
  descending. The old explorer-derived vocabulary (from
  `level_kind = 'tc_specificity'`) no longer matched the KG's substrate
  edges; see the spec above.
- **Breaking:** `gene_overview` row field `transporter_count` removed. It
  counted every TCDB attachment including ancestors superseded by a more
  specific call on the same gene — the wrong multiplicity under the
  deepest-attachment rule. Use `tcdb_evidence_score_max` (any call, how
  corroborated) + `transport_substrate_resolution` + `transported_metabolite_count`.
- Transport-arm rows in `genes_by_metabolite` / `metabolites_by_gene`, and
  the traversal behind `gene_overview.evidence_sources` / `has_chemistry`,
  are now deepest-attachment projections: an attachment to a TCDB family is
  skipped when the same gene is also attached to one of its descendants.
  Rows and the KG's precomputed counts (`transported_metabolite_count`,
  `transporter_gene_count`) are projections of one (gene, metabolite) set
  and agree by construction (PMM0392: 13 metabolites in both places, not
  554). Superseded ancestor rows are intentionally absent; ancestor
  membership remains visible via `gene_ontology_terms(ontology='tcdb')`.
  Rationale and live verification:
  `docs/kg-specs/2026-08-26-review-tcdb-substrate-depth-migration.md`.

- **Breaking:** `gene_overview` row field `metabolite_count` renamed to
  `catalyzed_metabolite_count`. Driven by KG-SYNC-001
  (`docs/kg-specs/2026-08-19-presync-kg-asks.md`): the KG retired the union
  (reaction OR transport) `Gene.metabolite_count` in favor of a
  catalysis-arm-only count (`Gene → Reaction → Metabolite`). A transport-only
  gene now reads 0 here with `'transport'` in `evidence_sources` (and, as of
  the TCDB substrate-depth migration below, `transported_metabolite_count > 0`).
- **Breaking:** `list_organisms` row field `metabolite_count` and the
  `by_metabolic_capability[].metabolite_count` envelope key renamed to
  `catalyzed_metabolite_count` (KG-SYNC-001). Semantics unchanged in spirit
  (this count was already catalysis-only) — the name now says so and matches
  the KG property 1:1.
- **Breaking:** `list_metabolites` row field `gene_count` renamed to
  `catalyst_gene_count` (KG-SYNC-001), now counting the catalysis arm only.
  The old guidance "`gene_count = 0` means metabolomics-only" no longer holds:
  transport-only metabolites also read 0. Discriminate via `evidence_sources`
  (`['metabolomics']`-only means no gene path at all) or, as of the TCDB
  substrate-depth migration below, `transporter_gene_count > 0`.

### Fixed
- `genes_by_homolog_group` / `differential_expression_by_ortholog` gain the `warnings: list[str]` envelope key every other coercing tool already had (empty when clean). `_run_fulltext` now reports a missing / unavailable fulltext index as "fulltext index unavailable … check kg_release_info" instead of mislabelling it a Lucene syntax error; only a real `ParseException` gets the Lucene message. (llm-review 2b.12)
- `genes_by_function`: a fulltext hit count with `total_matching=0` after `organism` / `category` / `min_quality` now reports an empty-intersection warning naming the active filters (was a bare zero that read as "no such genes in this organism"; `category` is an exact `Gene.gene_category` match and `'Transport'` is a small category — most transporters sit under `'Inorganic ion transport'`). New `mistakes` entry. (upstream ticket 2026-08 #1)
- `differential_expression_by_gene` docs: `rank` is the KG property `rank_by_effect` (direction-blind, on every reported edge); `rank_up` / `rank_down` are explicitly NOT genome-wide directional ranks — populated on the significant subset only, unusable as a GSEA ranking. Field descriptions + `mistakes` entry; GSEA itself queued as backlog 3.19. (upstream ticket 2026-08 #2)
- `genes_by_boolean_metric(flag=False)` always reported `true_count: 0` regardless of the DM's real flagged-edge count; it now reads the actual count.
- `genes_in_cluster` set `not_matched_organism` on any zero-row result, not just a genuine organism mismatch, which also made `cluster_enrichment`'s exists-but-empty warning path unreachable (it raised `"analysis_id not found"` instead); the check now only fires on a real mismatch.
- `pathway_enrichment`'s compact `experiments[]` rows (`ExpressionByExperiment`) serialized their verbose-only fields as explicit `null` on the wire instead of omitting them; the row class now inherits `SparseRow` so compact mode only carries the keys the API layer actually set. `top_pathways_by_padj` is a genuine top-10 in both `summary` modes (the `_truncated` companion key it never needed is removed). `resolve_gene`'s and `list_publications`'s `*_truncated` field descriptions pointed callers at `summary=True` to get the full list, which doesn't apply to those breakdowns; they now point at pagination / the right full-breakdown tool instead.
- `cluster_enrichment` / `pathway_enrichment` envelope rows emitted NaN for clusters with no description text (pandas str-column hole), which the MCP layer rejected; rows now carry `None`.
- Outfacing-doc lint no longer scans inside ```example-response fences (live KG payloads are data, not prose).

- `docs://ontologies/index` summary column no longer truncates at the
  YAML line wrap: summaries end at the first sentence (or a word boundary
  with `…`).

- One-edge-per-(gene, term) rebind on the ontology tools picked the
  **lowest**-ranked edge: the rebind reversed the output of
  `apoc.coll.sortMaps`, which already sorts descending, so multi-edge
  (gene, term) pairs reported the least-supported edge's trust columns.
  Rows now carry the best edge (highest `evidence_score` /
  `confidence_score` / deepest attachment). Row counts are unchanged; only
  the trust columns of multi-edge rollup rows move.
- `genes_by_ontology` full-match trust rollups no longer re-scan the detail
  rows on every paged call (aggregate-only projection).
- `search_ontology` / `ontology_term_details` resolve organism shorthand
  (`'MED4'`) the way the other single-organism tools do, and strip a null
  `direct_gene_count` instead of returning it as an applicable-but-empty
  key.

- `list_filter_values` now serves `treatment_type`, `background_factors`,
  `table_scope`, `detection_status` and `expression_status` (previously
  raised `Unknown filter_type` for all five); rows correctly union
  `applies_to` across the labels/edges each vocabulary spans, and
  per-value `source` (`vocabulary` vs pivot fallback) is tracked per value
  instead of one flag shared across every row.
- `genes_by_metabolite` / `metabolites_by_gene` now resolve `organism`
  once and enforce single-organism: an ambiguous genus word (e.g.
  `'Prochlorococcus'`) raises instead of silently blending rows from every
  matching strain, and `metabolites_by_gene`'s existence probe uses the
  resolved canonical organism name instead of the raw input, fixing a
  false-positive `not_found.locus_tags` for genes that actually exist.
- `pathway_enrichment` rows carry real experiment metadata again —
  `omics_type`, `table_scope`, `background_factors`, `is_time_course` and
  `name` (from `experiment_name`) were always null and `by_omics_type` was
  always empty, because the metadata was copied from compact-verbosity DE
  rows that never carry those columns; now merged in from `list_experiments`.
- `pathway_enrichment` raises on all-unknown `experiment_ids` and on an
  out-of-range `level` for the chosen ontology instead of returning a
  vacuous empty envelope; a partial batch of ids surfaces the unknown ones
  in the new `not_found_experiments` envelope key. `cluster_enrichment`
  raises the same way on an unknown `analysis_id` and an out-of-range
  `level`.
- Tested-absent (`detection_status='not_detected'`) rows on
  `metabolites_by_quantifies_assay` and `assays_by_metabolite` no longer
  carry a `metric_bucket` / `metric_percentile` / `rank_by_metric` — those
  were statistical artifacts of ranking over raw values including zeros,
  not a real signal on an untested/absent measurement; rank-gated filters
  now also exclude tested-absent rows so filtering and display agree.
  `assays_by_metabolite(summary=True)` computed `not_matched` /
  `metabolites_with_evidence` / `metabolites_without_evidence` from the
  (empty, in summary mode) `results` list, so metabolites with real
  evidence were wrongly reported as unmatched; the summary buckets now
  derive from the full filtered match set.
- `differential_expression_by_gene` and `gene_response_profile` used to
  fold a typo'd or unknown `growth_phases` / `treatment_types` value into
  `no_expression`, which is documented to mean "no expression edges at
  all" — misleading a caller into thinking a gene has no data instead of
  telling them their filter value doesn't exist. Both tools now
  distinguish the two cases (`filtered_out` for "has expression, just not
  matching this filter" vs `no_expression` for "no edges at all") and add
  a `warnings` entry naming the unrecognized value and pointing at
  `list_filter_values`.
- `genes_by_homolog_group`'s `by_organism` breakdown reordered between KG
  rebuilds whenever two organisms tied on count (no defined tie order from
  the underlying aggregation); now sorted count DESC, then
  `organism_name` ASC for a stable order across rebuilds.
- Documentation corrections: DM rankable-filter param names on the row
  fields they populate, real (not fabricated) experiment IDs in the
  Python-API worked example, `genes_by_function`'s `category` param name
  (was documented as `gene_categories`), the `table_scope` collapse
  sentence on the DE tools, and PSORTb/SignalP referred to by their actual
  ontology keys (`subcellular_localization` / `signal_peptide_type`)
  instead of implying they're informal names only.

## [0.1.0-alpha.4] - 2026-06-17
### Fixed
- `to_dataframe()` no longer drops the polymorphic `value` column from
  `gene_derived_metrics` results when a query mixes metric kinds (e.g. numeric
  + boolean + categorical). Such columns hold mixed scalar Python types, which
  pandas types as `object`; the flattener previously treated any non-list/dict
  `object` column as unflattenable and dropped it with a warning. Mixed-scalar
  columns are now kept as-is. Columns with genuine nesting still drop as before.

## [0.1.0-alpha.3] - 2026-06-15
### Added
- Corner-case verification harness (`tests/integration/edge_cases/` +
  `tests/integration/test_edge_case_contracts.py`): every MCP tool is exercised
  against degenerate-but-valid inputs (genome-only / expression-empty
  organisms, missing & mixed batches, pagination/filter-empty boundaries,
  null-valued properties such as coordinate-less genes) and
  checked against structural invariants (no crash, schema validity, count
  consistency, batch-diagnostic subsetting, empty-layer shape). A self-validating
  fixture bank re-pins after KG rebuilds, and a coverage gate fails if a
  registered tool has no edge-case scenarios.

### Changed

### Fixed
- `differential_expression_by_gene` no longer crashes on genes with zero
  differential-expression edges. The batch `top_categories` builder leaked a
  synthetic `{category: null, …}` row that violated the non-nullable
  `ExpressionTopCategory.category` model (raising a `ToolError`); null
  categories are now filtered out in both the batch and global builders.
  Surfaced by the new corner-case harness.
- Organism resolution no longer requires expression data. The shared
  `_validate_organism_inputs` resolver matched `Experiment` nodes with
  `gene_count > 0`, so genome-only (`experiment_count=0`) and
  metabolomics-only strains were unresolvable — every single-organism
  genomic tool (`genes_by_ontology`, `gene_ontology_terms`, …) raised
  `no organism matching '<name>' found` for them. Now matches
  `OrganismTaxon` with `gene_count > 0` (genomic presence, not expression),
  so any real organism — including genome-only / metabolomics-only strains —
  resolves, while gene-less higher-rank taxonomy nodes (genus / phage /
  non-target species) still raise a clear not-found instead of silently
  returning empty results.

## [0.1.0-alpha.2] - 2026-06-13
### Added
- `discussed_by_publication` MCP tool — forward literature-index lookup
  (publication DOIs → genes + KEGG pathways the paper names in prose).
  `UNION ALL` over `Publication_discusses_gene` +
  `Publication_discusses_kegg_pathway`; polymorphic rows
  (`entity_kind` / `entity_id` / `entity_name` / `prominence`, union-padded
  organism), summary rollups (`by_entity_kind`, `by_prominence`,
  `top_kegg_pathways`, `top_publications`), case-insensitive DOI matching,
  `not_found` / `not_matched`, offset pagination. Recall-biased narrative
  router — NOT exhaustive, NOT DE-table expression.
- Discusses literature-index surfaced across 3 existing discovery tools:
  `gene_overview` (per-gene `discussed_in_publication_count`, envelope
  `has_discussed` + `top_discussing_publications`; verbose
  `discussed_in_publications`), `list_publications` (per-row
  `discussed_gene_count` / `discussed_pathway_count`, envelope
  `by_discusses_coverage`), `search_ontology` (KEGG-only
  `discussed_by_n_publications`; verbose per-term `discussed_in_publications`).
- `kg_release_info` surfaces `Schema_info.release_highlights` +
  `breaking_changes` — passthrough of two optional properties the KG stamps
  on official (non-dev) releases. `KGIdentity` gains both fields (`str | None`,
  `None` on dev/legacy builds); `summary` appends short pointers when present.
  Kept passive by design (no recurring `ctx.warning`).
- `kg_release_info` surfaces `Schema_info.deployment_role`
  (`local-dev` | `staging` | `production`), stamped by the KG at build time.
  Flows through `_KG_IDENTITY_FIELDS` + `KGIdentity` like other identity
  fields; `null` → rendered as unknown on legacy KGs.

### Changed
- Correctness pass on the LLM-facing doc surface (guides, analysis docs, tool
  YAMLs, `CLAUDE.md`, server instructions) reconciled with the current
  41-tool set and live KG: tool count normalized to 41, stale `query=` alias
  removed from 5 example calls, missing `kg_release_info` row + summary stats
  added, enrichment/metabolites/concepts/conventions doc fixes.
- Anti-drift guards added (`tests/unit/test_about_content.py`): validate every
  example/steps/chaining kwarg against the live tool schema; assert every
  registered tool has a YAML + doc + `CLAUDE.md` row; assert hard-coded
  "N tools" claims match the live registry. Removed the stale
  experiment-characterization skill.

### Fixed
- `discussed_by_publication`: rename APOC frequency keys
  (`by_entity_kind` / `by_prominence`) to the semantic keys the Pydantic
  breakdown models require — a mock-invisible Pydantic validation error that
  only surfaced on live MCP calls.

### Tests / Internal
- Reconcile counts + regression goldens for the 2026-06-13 KG rebuild
  (+2 genome-only organisms, 45→47: Prochlorococcus MIT1314 / MIT1327): 5
  hard-coded integration assertions updated, 43 regression goldens
  regenerated (verified pure data drift, no structural changes).

## [0.1.0-alpha.1] - 2026-06-09
### Added
- `kg_release_info` MCP tool: returns the KG's release identity
  (`Schema_info` properties — version, built_at, counts, git identity)
  and a three-valued compatibility verdict (`ok` / `warn` / `unknown`)
  against the installed explorer version. Run by the MCP server lifespan
  at startup; cached on `KGContext`; tool reads from cache. PEP 440
  version comparison via `packaging.version.Version` (catches the
  pre-release-vs-release coordination case). 16 asserts in the v1
  EXPECTED_KG_SHAPE check (5 Schema_info properties + 5 node labels +
  3 relationship types + 2 non-zero counts + 1 version compat). See
  `docs/superpowers/specs/2026-06-02-kg-compatibility-check-design.md`.
- MCP server `instructions` updated to point agents at `kg_release_info`
  as a first call in any new session.
- Read-only Python toolkit for the Prochlorococcus/Alteromonas multi-omics
  knowledge graph (Neo4j). Two surfaces shipped:
  - **Python API** (`multiomics_explorer.api.functions`) — programmatic
    access for scripting and notebook use.
  - **MCP server** (`multiomics-kg-mcp`) — ~39 domain-specific tools for
    Claude Code: gene resolution, expression lookups, ontology enrichment,
    metabolite searches, derived-metric drill-downs, clustering, sequence /
    neighborhood lookup, ortholog navigation, and a `run_cypher` escape
    hatch (writes blocked).
- Neo4j env-var hygiene: `NEO4J_USERNAME` canonical (matches Neo4j BKM —
  Aura "Connect" credential file, Cypher Shell), `NEO4J_USER` accepted as
  back-compat alias via pydantic `AliasChoices`. `NEO4J_DATABASE` plumbed
  through to `driver.session(database=...)` (default `"neo4j"`).
- PyPI-readiness metadata in `pyproject.toml`: `[project.urls]`, keywords,
  classifiers, License-File. Wheel build excludes dev-only `inputs/`
  (consumed by `scripts/build_about_content.py`); LICENSE + generated
  skills/MD ship.
- `CHANGELOG.md` (this file) and the `/release-explorer` skill (`.claude/skills/release-explorer/`).

### Changed
- Tag scheme finalized as `v<version>` matching the KG's pre-release suffix
  discipline (`-(alpha|beta|rc).N`). First release is `v0.1.0-alpha.1`,
  not bare `v0.1.0`, to support the alpha cycle cleanly.

### Removed
- The `multiomics-explorer` CLI surface (only `multiomics-kg-mcp` console
  script remains). `typer` and `rich` dropped from runtime dependencies.
- Unused LangChain-agent fields from `Settings` (`model`, `model_provider`,
  `model_temperature`, `anthropic_api_key`, `openai_api_key`).
- Committed `mcpServers` block in `.claude/settings.json` (was hardcoded to
  one machine's path); simplified `.mcp.json` to drop the
  `${MULTIOMICS_EXPLORER_DIR}` indirection.

### Fixed
- `NEO4J_DATABASE` was previously a silent no-op (env var was documented in
  the KG MCP guide but ignored by the explorer). Driver session now honors
  it; forward-compatible for future non-default-DB releases.
