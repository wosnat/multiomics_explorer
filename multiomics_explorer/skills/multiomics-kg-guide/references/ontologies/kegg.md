# KEGG (categories, pathways, KOs) (`kegg`)

Generated from `inputs/ontologies/kegg.yaml`, the `ONTOLOGY_CONFIG` registry and `config/schema_baseline.yaml` — do not edit. Index: `docs://ontologies/index`.

## What it is

KEGG orthology and pathway maps — the most common "which pathway is this
gene in" vocabulary. One `KeggTerm` label holds four kinds of node
(`level_kind`): `category` (Metabolism, Genetic Information Processing,
...), `subcategory` (Carbohydrate metabolism, ...), `pathway`
(`kegg.pathway:ko00910` Nitrogen metabolism) and `ko` (KEGG Orthology
groups, `kegg.orthology:K02575` NRT nitrate/nitrite transporter). Genes
attach to KOs; pathways and categories are reached by rollup.

## How genes get annotated

Every gene → KO edge comes from eggNOG-mapper (`sources=['eggnog']`,
`evidence='family_inferred'`): the gene was placed in an orthologous group
whose members carry that KO. There is no curated rung and no
`evidence_score` — all KEGG edges sit on one rung, so trust filters on
`kegg` do nothing useful; use `informative_only` and term size instead.
Pathway membership is a rollup from KO → pathway → subcategory → category
(`Kegg_term_is_a_kegg_term`). Pathway nodes also carry chemistry counts
(`reaction_count`, `metabolite_count`) tying them to the reaction /
metabolite layer, and a literature index: `search_ontology` computes
`discussed_by_n_publications` per pathway row from the
`Publication_discusses_kegg_pathway` edges (it is a tool-side count, not
a node property).

## Identifier form

Four prefixes on one label — `kegg.category:09100`,
`kegg.subcategory:09102`, `kegg.pathway:ko00910`, and
`kegg.orthology:K02575` for KOs. The `ko` pathway prefix (not `map`) is
the KG's canonical form. `list_metabolites(pathway_ids=[...])` and
`genes_by_ontology(ontology='kegg', term_ids=[...])` both take the
`kegg.pathway:` form; `discussed_by_publication` returns it. KO ids on
`Gene_has_kegg_ko` are the `kegg.orthology:` form — pass that form to
`term_ids` when anchoring on a KO.

## Hierarchy

Four levels, `level` 0-3 = `category` → `subcategory` →
`pathway` → `ko` (a few hundred pathways, a few thousand KOs). It is a DAG in practice: one KO belongs
to many pathways (a glycolysis enzyme is also in several biosynthesis
maps), so `gene_count` on a pathway is the union of its KOs' genes and
sibling pathways overlap heavily. `direct_gene_count` is present on KO
nodes only (genes attach to KOs); on a pathway, subcategory or category
node it is absent, so read `gene_count` there. The thirteen global / overview maps
(`kegg.pathway:ko01100` Metabolic pathways, `ko01110`, `ko01120`, the
`ko012xx` block, `ko01310`, `ko01320`) have no parent subcategory in
this KG — they are level-2 nodes with no `parents[]`. BRITE hierarchies
are a *separate* view over the same KOs, reached through the
`Kegg_term_in_brite_category` bridge. KEGG modules are a separate
ontology too (`kegg_module`), linked KO → module through
`Kegg_term_in_kegg_module`.

## Graph shape (from the registry)

| | |
|---|---|
| Node label | `KeggTerm` |
| Gene → term edge | `Gene_has_kegg_ko` |
| Hierarchy edges (child → parent) | `Kegg_term_is_a_kegg_term` |
| Fulltext index | `keggFullText` |
| Trust axes on the gene edge | `sources`, `evidence` |
| Extra compact columns, `ontology_term_details` | `direct_gene_count`, `reaction_count`, `metabolite_count` |
| Literature index | `Publication_discusses_kegg_pathway` (`discussed_by_n_publications`) |
| Bridges out (`links_out`) | `Kegg_term_in_brite_category` → `brite` (*membership*); `Kegg_term_in_kegg_module` → `kegg_module` (*membership*) |
| Bridges in (read from the source term) | `Kegg_module_in_kegg_pathway` from `kegg_module` (*membership*) |

Bridges are forward-only: `ontology_term_details` lists `links_out` on the source term; there is no `links_in`. `composition` = built from these parts; `membership` = one of that ontology's known members; `router` = a computed cross-reference, recall-biased, never a gene-function call.

## Node properties (`KeggTerm`)

| Property | Type | Meaning |
|---|---|---|
| `direct_gene_count` | int | genes attached to this exact node (not descendants); absent where it would be vacuous |
| `gene_count` | int | genes annotated to the term — subtree-inclusive on hierarchical labels, direct on flat ones |
| `id` | string | term ID as used in `term_ids=[...]` (self-prefixed CURIE) |
| `level` | int | hierarchy depth, 0 = root / broadest |
| `level_kind` | string | what a level means in this ontology (e.g. `tc_family`, `pathway`) — read values via `list_filter_values` |
| `name` | string | term name (what `search_ontology` indexes) |
| `organism_count` | int | organisms with at least one gene annotated to the term (subtree-inclusive where `gene_count` is) |
| `preferred_id` | string | same value as `id` |

`ontology_term_details(verbose=True)` returns every property as `properties`; a compact column that is missing on the node is absent, not null (`docs://guide/conventions`).

## Applicable filter types

- `evidence` — `list_filter_values(filter_type="evidence", ontology="kegg")`
- `sources` — `list_filter_values(filter_type="sources", ontology="kegg")`
- `link_kinds` — `list_filter_values(filter_type="link_kinds")`

Values are read live from the KG's `ControlledVocabulary` nodes (`list_filter_values`); the list below is a build-time snapshot and may lag the KG. `trust_axes` (`list_filter_values(filter_type="trust_axes", ontology="kegg")`) lists which comparable axes the gene edge carries.

Vocabulary snapshot (build time):

- `Gene_has_kegg_ko.evidence`: `family_inferred`
- `Gene_has_kegg_ko.sources`: `eggnog`
- `Kegg_term_in_kegg_module.component`: `required`, `optional`

## Interpretation

Pathway level (`level=2`) is the interpretable enrichment unit — it maps
directly onto the KEGG map images and onto `list_metabolites(pathway_ids=)`.
KO level (`level=3`) is the gene-family unit for "does this organism have
a nitrate transporter" questions. Because every edge is `family_inferred`,
KEGG annotation coverage is uniform across organisms, which makes it the
best axis for cross-organism comparisons that do not need curated depth.
For a pathway's *metabolites* (as opposed to its genes) go through the
chemistry layer — the two memberships differ (see
`docs://analysis/metabolites`).

## Informativeness rule

Two kinds of term are flagged. At KO level, the ~200 KOs named
"uncharacterized protein" (`K00243; uncharacterized protein` and kin).
At pathway level, 11 of the 13 parentless global / overview maps —
`kegg.pathway:ko01100` Metabolic pathways (about a quarter of the MED4
genome), `ko01110`, `ko01120` and the
`ko012xx` block — so `informative_only=True` drops them from an
enrichment. `ko01310` Nitrogen cycle and `ko01320` Sulfur cycle are
parentless too but stay informative: they are narrow, class-bearing
subsets (16 and 22 KOs), not unions. Category and subcategory nodes are
never flagged ("Carbohydrate metabolism" carries a class signal); gate
those with `level` — they are not `level=2` ORA targets. The flag is term-side only; the genes stay
in the background.

## Pitfalls

- Pathway `gene_count`s overlap — a gene in three maps is counted three
  times across siblings. Never sum them.
- `kegg` and `brite` share the same gene edge (`Gene_has_kegg_ko`): a
  BRITE enrichment is a re-partitioning of the same KOs, not independent
  evidence.
- No trust ladder to filter on: `sources`/`evidence` are constant. Passing
  `min_evidence_score` raises (KEGG carries no score axis).
- `informative_only` removes the global / overview maps but not
  category or subcategory nodes — gate those with `level`.
- Pathway-anchored metabolite lists and KO-anchored gene lists for the
  same map are different sets; name the anchor when answering.
- Publication counts are a prose literature index, not expression — see
  `discussed_by_publication`.

## Typical questions

- Which KEGG pathways are enriched among genes down under phosphorus limitation in MED4? — `pathway_enrichment(organism='MED4', experiment_ids=[...], ontology='kegg', level=2, direction='down', max_gene_set_size=300)`
- Does Synechococcus CC9311 carry the nitrate/nitrite transporter KO, and which genes? — `genes_by_ontology(ontology='kegg', organism='CC9311', term_ids=['kegg.orthology:K02575'], min_gene_set_size=1)` (sync_2887; a one-gene set needs the gate lowered)
- Which pathway maps are most discussed in the literature? — `search_ontology(ontology=['kegg'], level=2, limit=300)` and sort by `discussed_by_n_publications` (browse order is `gene_count`)
- What are the KO children of `kegg.pathway:ko00910`, and which BRITE categories do they reach? — `ontology_term_details(term_ids=['kegg.pathway:ko00910'])` and read `children[]` for the KOs; BRITE links leave KOs, not pathways: `ontology_term_details(term_ids=['kegg.orthology:K02575'])` → `links_out[]`

## Tools

- `search_ontology(ontology=['kegg'])` — browse (no `search_text`; sorted by `gene_count`, or by `organism_gene_count` when `organism=` is set; filter with `level` / `min_gene_count` / `organism`) or Lucene search over term names.
- `ontology_term_details(term_ids=[...])` — one term or a batch: parents, children, `links_out` bridges, `gene_count` / `organism_count`, and per-organism counts with `verbose=True`.
- `genes_by_ontology(ontology='kegg', organism=..., term_ids=[...] | level=N)` — term → genes (TERM2GENE for enrichment); `gene_ontology_terms(ontology=['kegg'], locus_tags=[...])` — genes → terms. For a census of one organism pass `min_gene_set_size=1, max_gene_set_size=100000`: the single-organism defaults (5 / 500 genes) are enrichment gates and drop small and catch-all terms; a list `organism=[...]` has no gate by default.
- `ontology_landscape(ontology=['kegg'])` then `pathway_enrichment` / `cluster_enrichment(ontology='kegg', level=N)` — ORA.

## See also

- `docs://ontologies/brite`
- `docs://ontologies/kegg_module`
- `docs://ontologies/ec`
- `docs://analysis/enrichment`
- `docs://analysis/metabolites`
- `docs://tools/discussed_by_publication`
- `docs://tools/list_metabolites`
- `docs://tools/ontology_term_details`
