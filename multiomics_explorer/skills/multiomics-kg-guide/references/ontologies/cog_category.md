# COG functional categories (`cog_category`)

Generated from `inputs/ontologies/cog_category.yaml`, the `ONTOLOGY_CONFIG` registry and `config/schema_baseline.yaml` — do not edit. Index: `docs://ontologies/index`.

## What it is

COG functional categories — the 26 single-letter classes of the Clusters
of Orthologous Groups system (`cog.category:E` amino acid transport and
metabolism, `cog.category:J` translation, `cog.category:S` function
unknown). The coarsest functional partition in the KG: most genes land
in one or a few letters, which makes it the quickest whole-genome
composition view and the weakest enrichment axis.

## How genes get annotated

Assigned by eggNOG-mapper from the gene's orthologous group
(`sources=['eggnog']`, `evidence='family_inferred'` on every edge). A gene
can carry several letters when its group is multi-category. No curated
rung, no `evidence_score` — the trust surface is uniform, so filters on
`sources`/`evidence` do not separate anything. `min_evidence_score`
raises (no score axis).

## Identifier form

`cog.category:E` — prefix plus the single capital letter; node `code`
holds the bare letter, `name` the category description.

## Hierarchy

Flat: 26 nodes, all `level=0`, no hierarchy edges, nothing to expand.
`gene_count` / `organism_count` are direct (no `direct_gene_count` — it
would equal `gene_count`).

## Graph shape (from the registry)

| | |
|---|---|
| Node label | `CogFunctionalCategory` |
| Gene → term edge | `Gene_in_cog_category` |
| Hierarchy edges | none — flat ontology (`level=0` only, nothing to expand) |
| Fulltext index | `cogCategoryFullText` |
| Trust axes on the gene edge | `sources`, `evidence` |
| Extra compact columns, `ontology_term_details` | `code` |
| Bridges out (`links_out`) | none |

Bridges are forward-only: `ontology_term_details` lists `links_out` on the source term; there is no `links_in`. `composition` = built from these parts; `membership` = one of that ontology's known members; `router` = a computed cross-reference, recall-biased, never a gene-function call.

## Node properties (`CogFunctionalCategory`)

| Property | Type | Meaning |
|---|---|---|
| `code` | string | source-database short code (COG one-letter category, Cyanorak / TIGR numeric role code) — the un-prefixed tail of `id` |
| `gene_count` | int | genes annotated to the term — subtree-inclusive on hierarchical labels, direct on flat ones |
| `id` | string | term ID as used in `term_ids=[...]` (self-prefixed CURIE) |
| `level` | int | hierarchy depth, 0 = root / broadest |
| `name` | string | term name (what `search_ontology` indexes) |
| `organism_count` | int | organisms with at least one gene annotated to the term (subtree-inclusive where `gene_count` is) |
| `preferred_id` | string | same value as `id` |

`ontology_term_details(verbose=True)` returns every property as `properties`; a compact column that is missing on the node is absent, not null (`docs://guide/conventions`).

## Applicable filter types

- `evidence` — `list_filter_values(filter_type="evidence", ontology="cog_category")`
- `sources` — `list_filter_values(filter_type="sources", ontology="cog_category")`

Values are read live from the KG's `ControlledVocabulary` nodes (`list_filter_values`); the list below is a build-time snapshot and may lag the KG. `trust_axes` (`list_filter_values(filter_type="trust_axes", ontology="cog_category")`) lists which comparable axes the gene edge carries.

Vocabulary snapshot (build time):

- `Gene_in_cog_category.evidence`: `family_inferred`
- `Gene_in_cog_category.sources`: `eggnog`

## Interpretation

Use for genome-level composition ("what fraction of the genome is
informational vs metabolic") and for a first-pass enrichment when the
gene set is small and any finer ontology would fail `min_gene_set_size`.
Category `S` (function unknown) is the "we don't know" bin; a gene set
enriched in `S` is a set of poorly annotated genes, not a biological
signal.

## Informativeness rule

`cog.category:S` (function unknown) is flagged uninformative and dropped
by `informative_only=True`. `R` (general function prediction only)
exists as a node but no gene carries it here.

## Pitfalls

- Only 26 terms — an enrichment run over COG gives at most 26 tests and
  nearly every category is a large gene set; expect broad, low-resolution
  results.
- `level` is always 0; passing `level=1` returns nothing.
- Multi-letter genes contribute to several categories, so category
  `gene_count`s overlap.

## Typical questions

- What is the COG category composition of MED4 vs MIT9313? — `genes_by_ontology(ontology='cog_category', organism=['MED4','MIT9313'], level=0, summary=True)` and compare `by_organism` (the list form has no gene-set gate; for one organism pass `min_gene_set_size=1, max_gene_set_size=100000`)
- Which COG categories are over-represented in the darkness-responsive cluster? — `cluster_enrichment(analysis_id=..., organism='MED4', ontology='cog_category', level=0)`
- Which of these genes have no functional category beyond `S`? — `gene_ontology_terms(locus_tags=[...], organism='MED4', ontology=['cog_category'])`, then keep genes whose only term is `cog.category:S`

## Tools

- `search_ontology(ontology=['cog_category'])` — browse (no `search_text`; sorted by `gene_count`, or by `organism_gene_count` when `organism=` is set; filter with `level` / `min_gene_count` / `organism`) or Lucene search over term names.
- `ontology_term_details(term_ids=[...])` — one term or a batch: parents, children, `links_out` bridges, `gene_count` / `organism_count`, and per-organism counts with `verbose=True`.
- `genes_by_ontology(ontology='cog_category', organism=..., term_ids=[...] | level=N)` — term → genes (TERM2GENE for enrichment); `gene_ontology_terms(ontology=['cog_category'], locus_tags=[...])` — genes → terms. For a census of one organism pass `min_gene_set_size=1, max_gene_set_size=100000`: the single-organism defaults (5 / 500 genes) are enrichment gates and drop small and catch-all terms; a list `organism=[...]` has no gate by default.
- `ontology_landscape(ontology=['cog_category'])` then `pathway_enrichment` / `cluster_enrichment(ontology='cog_category', level=N)` — ORA.

## See also

- `docs://ontologies/kegg`
- `docs://ontologies/cyanorak_role`
- `docs://ontologies/tigr_role`
- `docs://analysis/enrichment`
- `docs://tools/genes_by_ontology`
- `docs://tools/ontology_term_details`
