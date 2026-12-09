# Annotation trust — reading "why do we believe this"

LLM-facing guide to the trust surface that sits on every gene→ontology-term
annotation across all 18 supported ontologies. Every `Gene_has_*` /
`Gene_involved_in_*` / `Gene_catalyzes_*` edge carries some subset of the
facts below; this page tells you which ontology carries which fact, where it
lives (compact row / verbose row / filter param), and how to use it without
misreading a categorical for a curation grade.

Runnable companion: `docs://examples/annotation_evidence.py` (5 scenarios:
`merops_call_class`, `tcdb_gate`, `interpro_enrichment`,
`trust_filtered_tcdb`, `organism_rollups`).

> **Counts in this doc are an illustrative snapshot** and drift with each KG
> rebuild. Use them for rough scale only; call `list_filter_values`,
> `ontology_landscape`, or `kg_release_info` for current figures.

---

## Three layers, one home each

Every gene→term edge fact belongs to exactly one of three layers. Where a
fact lives (compact column, verbose column, filter param) follows from which
layer it's in — this is the single decision that resolves almost every
question about the trust surface.

### Comparable trust axes

Facts with the *same meaning* wherever they occur:

- `sources[]` — which pipeline made the call (`eggnog`, `interproscan`,
  `uniprot`, `cyanorak`, ...).
- `evidence` — the five-rung ladder, see "The evidence ladder" below.
- `evidence_score` — a `[0, 1]` composite; MEROPS, GO×3, EC, Pfam, CAZy (not TCDB).
- `tier` — 1–3; MEROPS: diamond-truncation depth; TCDB: consensus tier on
  `diamond_tier`, identity band on `diamond_best_hit`, null on eggNOG. Never
  compare across kinds.

Where they live: `evidence` is compact on every row of the 16 functional-edge
ontologies — all but PSORTb / SignalP, which carry no trust axes (brite and
kegg_module share kegg's `Gene_has_kegg_ko` edge, so 14 distinct edge types
serve these 16). `sources`,
`evidence_score`, `tier` are verbose. All four are filterable (`sources=`,
`evidence=`, `max_tier=`, `min_evidence_score=`), default `None` — no filtering
unless you set one.

### Native trust detail

Ontology-specific scalars that must **never** be compared across ontologies —
scale and direction differ (e-value lower-is-better; bit score, confidence,
probability higher-is-better):

- TCDB: `identity`, `qcov`, `evalue` (DIAMOND; `identity` and `qcov` in
  percent), `tcdb_scov`, `tcdb_best_hit_rank`, `tcdb_bitscore`,
  `tcdb_bitscore_ratio` (best-hit edges only).
- MEROPS: `confidence_score`, `pfam_support`, `best_hit_kind`, `identity`,
  `qcov`, `evalue`, `consensus_n`, `best_hit_id`.
- InterPro: `libraries`, `evalue_library`, `evalue`, `match_count`, `start`, `end`.
- NCBIfam: `evalue`, `bit_score`, `start`, `end`.
- PSORTb: `localization_score`. SignalP: `signal_peptide_probability`,
  `signal_peptide_cleavage_site`, `signal_peptide_cleavage_probability`.

Where they live: verbose-only, under their native names. **Never a filter** —
no cutoff exists on any native scalar (InterPro's e-value included); none is
calibrated well enough to threshold safely.

### Materially-important facts

Categoricals whose *absence changes the biological reading*, not just its
confidence:

- MEROPS `call_class` — `peptidase` (a real peptidase call), `inhibitor` (a
  peptidase-inhibitor family), `nonpeptidase_homolog` (catalytically dead but
  sequence-similar). Compact **always**, filterable (`call_class=`), rolled up
  (`by_call_class`), auto-warned when `nonpeptidase_homolog` rows are silently
  included in a census.
- InterPro `interpro_type` — the 8-way FAMILY / DOMAIN / ... split. Same
  "compact always" treatment, though it is a term-character fact rather than an
  edge fact.
- TCDB `tcdb_call` / `tcdb_gate` / `tcdb_calls` — which pipeline made the
  row's call (`diamond_best_hit`, `diamond_tier`, `eggnog`), which KG gate it
  passed (`direct` onto a system, `annotated`, or `below_gate` for weak hits),
  and every call kind on the row's lineage. Compact always; `tcdb_call` is
  filterable and rolled up (`by_tcdb_call`). See scenario `tcdb_gate`.

Why one compact column and not four: rollups already carry the distribution
(`by_evidence`, `by_tier`, `by_sources`), so the per-row payload only needs
the one axis an agent can read on **every** functional-edge row —
`evidence`. `evidence_score` is null on most of the 16 (only MEROPS,
GO×3, EC, Pfam, CAZy carry it), so it is verbose and keeps its role as
the within-ontology sort key and the *only* numeric cutoff in the whole
surface (`min_evidence_score`).

---

## The evidence ladder — one canonical paragraph

`evidence` is one of five rungs, strongest first:

| Rung | Intended meaning |
|---|---|
| `curated` | Asserted by a reference annotation (NCBI / Cyanorak curation). |
| `signature` | A profile-HMM / signature hit from InterProScan on a family-level model (Pfam). |
| `homology` | A sequence-similarity call with an explicit hit (TCDB / MEROPS diamond). |
| `family_inferred` | Transferred from an ortholog family (eggNOG KO / COG / TCDB transfer, NCBIfam equivalog → TIGR role). |
| `domain_inferred` | Inferred from a domain-level match only (InterPro router to EC / CAZy / GO). |

Multi-source edges take the strongest rung. Rank by rung within one ontology;
across ontologies compare only with the live caveat below in mind.

**Live state (current build).** The rung is derived from `sources` at KG
build time, uniformly across every edge type: any curated source (`cyanorak`,
`ncbi`) ⇒ `curated`; `uniprot` is not curated — every loaded UniProt entry is
unreviewed TrEMBL (automatic GO / EC, Pfam xref = InterPro's HMM hit), so a
UniProt-only edge reads `family_inferred` (`signature` on Pfam), though UniProt
still counts toward `evidence_score` agreement; an `eggnog` source with no curated source ⇒
`family_inferred` (an orthology transfer — GO-BP ~776k edges, GO-MF ~311k,
GO-CC ~209k, EC ~23k, Pfam ~52k, CAZy ~2k are eggNOG-only); InterProScan-only
⇒ the recorded signature strength (`signature` on Pfam, `family_inferred` /
`domain_inferred` elsewhere). The one asymmetry is deliberate: an
`['eggnog','interproscan']` pair reads `signature` on Pfam (the HMM hit is the
native rung) but `family_inferred` on GO / EC / CAZy. So `evidence=['curated']`
selects reference assertions everywhere, and `evidence_score` on an eggNOG-only
edge is 0.333 (single source, transferred). The per-ontology pages
(`docs://ontologies/{key}`) link here rather than restating the rungs.

---

## Per-ontology trust profile

| Ontology | Trust axes | `rank_prop` | Materially-important (compact) | Native detail (verbose) | Term facet |
|---|---|---|---|---|---|
| `go_bp`, `go_mf`, `go_cc` | sources, evidence, evidence_score | — | — | — | — |
| `ec` | sources, evidence, evidence_score | — | — | — | — |
| `kegg` | sources, evidence | — | — | — | — |
| `cog_category` | sources, evidence | — | — | — | — |
| `tigr_role` | sources (⊆ `[cyanorak, interproscan]`; an agreeing edge carries both — filter by membership, which the `sources=` filter already does), evidence (`curated` / `family_inferred`) | — | — | — | — |
| `cyanorak_role` | sources, evidence | — | — | — | — |
| `pfam` | sources, evidence, evidence_score | — | — | — | — |
| `brite` | (inherits kegg's — the gene edge is `Gene_has_kegg_ko`) | — | — | — | `tree` |
| `kegg_module` | (inherits kegg's — the gene edge is `Gene_has_kegg_ko`) | — | — | — | `module_type` |
| `tcdb` | sources, evidence, tier | `tcdb_call` (best hit → tier → eggNOG), then identity | `tcdb_call`, `tcdb_gate`, `tcdb_calls` | identity, qcov, evalue, tcdb_scov, tcdb_best_hit_rank, tcdb_bitscore, tcdb_bitscore_ratio | — |
| `cazy` | sources, evidence, evidence_score | — | — | — | — |
| `subcellular_localization` (PSORTb) | *none* | — | — | localization_score | — |
| `signal_peptide_type` (SignalP) | *none* | — | — | signal_peptide_probability, signal_peptide_cleavage_site, signal_peptide_cleavage_probability | — |
| `interpro` | sources, evidence | — | `interpro_type` (8-way, term-side) | libraries, evalue_library, evalue, match_count, start, end | `interpro_type` |
| `ncbifam` | sources, evidence | — | — | evalue, bit_score, start, end | — |
| `merops` | sources, evidence, evidence_score, tier | confidence_score | `call_class` (`peptidase` / `inhibitor` / `nonpeptidase_homolog`) | confidence_score, pfam_support, best_hit_kind, identity, qcov, evalue, consensus_n, best_hit_id | — |

`rank_prop` is what a hierarchical rollup ranks a gene's edges by when
picking the one edge whose trust columns populate an ancestor-term row (see
"One edge per (gene, term)" below). TCDB ranks by call kind in a fixed order,
then by identity. Ontologies without a `rank_prop` are either flat or don't
carry a score at all.

`brite` shares `kegg`'s axes because BRITE gene membership is carried by the
same `Gene_has_kegg_ko` edge KEGG uses — there is no separate BRITE gene
edge to have its own trust facts.

---

## Which sources to cite for an ontology

An ontology key is not a source key. A result built on an ontology rests on two
kinds of source: the one that defines the terms, and the ones that put genes on
them (the gene edge's `sources`). Cite both from `kg_release_info().data_sources`
(`version`, `dois`, `citations`), looking each up by its `source` key.

| Ontology | Terms from | Genes put on terms by (edge `sources`) |
|---|---|---|
| `go_bp`, `go_mf`, `go_cc` | `go` | `eggnog`, `cyanorak`, `interproscan`, `ncbi`, `uniprot` |
| `ec` | `expasy_enzyme` | `eggnog`, `uniprot`, `interproscan`, `cyanorak` |
| `kegg`, `brite`, `kegg_module` | `kegg` | `eggnog` (KOs) |
| `cog_category` | `eggnog` | `eggnog` |
| `cyanorak_role` | `cyanorak` | `cyanorak` |
| `tigr_role` | `cyanorak`, `interproscan` (NCBIfam) | `cyanorak`, `interproscan` |
| `pfam` | `pfam` | `interproscan`, `eggnog`, `cyanorak`, `uniprot` |
| `interpro`, `ncbifam` | `interproscan` | `interproscan` |
| `tcdb` | `tcdb_diamond` | `tcdb_diamond`, `eggnog` |
| `cazy` | `cazy` | `eggnog`, `interproscan` |
| `merops` | `merops_diamond` | `merops_diamond` |
| `subcellular_localization` | `psortb` | `psortb` (edges carry no `sources`) |
| `signal_peptide_type` | `signalp` | `signalp` (edges carry no `sources`) |

To cite only the sources a result actually used, read the edge `sources` on its
rows (`verbose=True`) or the `by_sources` rollup. Chemistry results also rest on
`chebi` and `metanetx` (metabolite identity) and `kegg` (reactions).

---

## One edge per (gene, term)

A hierarchical ontology lets one gene reach the same ancestor term through
several annotations at once. Ask `genes_by_ontology` for TCDB at level 2 and
a transporter annotated to three different subfamilies under the same
superfamily reaches that superfamily three times.

Every gene × term row is still exactly one row. The row's identity columns
(`locus_tag`, `term_id`, `term_name`, `level`) describe the pair, and the
trust columns (`evidence`, `sources`, `evidence_score`, `tier`, plus
`call_class` and the native detail) are read off **one** of those
annotations: the gene's best edge under that term, chosen by the ontology's
ranking key — call kind then identity for TCDB, `confidence_score` (its
`rank_prop`) for MEROPS, and the depth of the attachment itself when the
ontology declares neither. Highest wins.

Three consequences worth holding on to:

- **A rollup row's trust is the gene's best case for that term, not its
  average.** `evidence: curated` on an ancestor row means at least one of
  the gene's annotations under that ancestor is curated; it says nothing
  about the others.
- **Filters win over the tiebreak.** The trust filters apply to the
  candidate edges before the best one is picked, so a `max_tier=1` row can
  never report `tier=2` by way of an edge the filter already removed. The
  gene simply drops out if nothing under that term survives.
- **Leaf mode needs this only for TCDB.** In `gene_ontology_terms(mode=
  'leaf')` the term IS the attachment, so the row's trust columns are that
  edge's own facts — except on TCDB, where one (gene, node) can carry up to
  three edges, one per call kind. The row reports one by precedence and lists
  all kinds in `tcdb_calls`. TCDB leaf rows are also the gene's gate-passing
  targets minus any that is an ancestor of another — see scenario `tcdb_gate`
  below.

To see the individual annotations rather than the best one, drop to leaf
mode (`gene_ontology_terms`), where each attachment is its own row (on TCDB,
read `tcdb_calls`).

---

## Genes with no tool-based annotation

Every protein-level annotator in the KG (eggNOG-mapper and its KOs,
InterProScan, the TCDB and CAZy searches, MEROPS, PSORTb, SignalP) ran on
NCBI's RefSeq proteins and was joined back on `protein_id`. Genes that only
Cyanorak called have no RefSeq protein, so they carry none of these
annotations: no eggNOG seed or ortholog group, no KO, no KEGG pathway or
module membership, no InterPro / TCDB / CAZy / MEROPS edge, no localization
or signal-peptide call. They keep their sequence and Cyanorak's own
annotation: curated product, Cyanorak ortholog groups, Cyanorak and TIGR
roles, and on some genes Pfam, GO and EC terms (`sources = ['cyanorak']`).

How to spot them: `gene_details` reads `sequence_source = 'cyanorak'` and
`protein_id` null. Their `contributing_sources` names no protein-level
tool (MED4 PMM0815 reads `['cyanorak']`; its RefSeq-called neighbour
PMM0816 reads `['cyanorak', 'eggnog', 'ncbi', 'psortb', 'signalp',
'uniprot']`).

What it changes:
- A missing KO, module step, transporter call or localization on such a
  gene is not evidence of absence. `kegg_module_completeness` can report a
  step missing when the strain's only copy of the gene is Cyanorak-called.
- KO- and eggNOG-routed answers (`genes_by_ontology` on `kegg` /
  `kegg_module`, KO-routed `genes_by_metabolite`, KEGG enrichment,
  `gene_homologs` eggNOG groups, `differential_expression_by_ortholog`)
  miss them. Cyanorak ortholog groups still cover them within
  Prochlorococcus / Synechococcus.
- MED4's hli genes PMM0815 (hli19) and PMM1396 (hli9) are examples: they
  share one 42-aa protein and have no eggNOG annotation, while their
  RefSeq-called neighbours PMM0816 and PMM1397 (hli18, hli8) each have an
  eggNOG seed and 4 ortholog groups.

---

## Rank vs. filter — the one rule that matters most

Every numeric trust field in this surface falls into exactly one of two
buckets, and mixing them up is the most common mistake:

- **Rank by it.** `evidence_score` (row), the gene-level rollup
  `merops_evidence_score_max` and TCDB's `tcdb_best_hit_identity` (both on
  `gene_overview`) are meant to be sorted on, not thresholded — except
  through the one sanctioned cutoff below. `0` is a real, uncorroborated hit,
  not an absence signal; absence is `null` (no call at all on that
  gene/edge). The phrase "rank by it, never filter by it" describes the
  *gene-level* rollups specifically.
- **Filter by it — but only through `min_evidence_score`.** The edge-level
  `evidence_score` *does* have exactly one sanctioned cutoff:
  `min_evidence_score=` on `genes_by_ontology`, `gene_ontology_terms`,
  `pathway_enrichment`, `cluster_enrichment`. On `genes_by_ontology` and
  `gene_ontology_terms`, setting it adds `evidence_score_signals` to the
  envelope — the `ControlledVocabulary`-backed list of composite inputs that
  feed the score for that edge type, keyed by edge type (live: GO-BP →
  `multi_source`, `high_trust_assertion`, `not_domain_inferred`), so you can
  see what the
  number is actually made of before trusting a threshold. `identity` / `qcov`
  are native detail, not signals. `pathway_enrichment`
  / `cluster_enrichment` apply the same cutoff to shape the TERM2GENE mapping
  and background but don't carry `evidence_score_signals` themselves — read
  it from a `genes_by_ontology` call with the same filters first if you need
  the signal breakdown.
- **Never filter native detail.** No cutoff exists — or should be
  hand-rolled via `run_cypher` — on `evalue`, `bit_score`, `confidence_score`,
  `tcdb_bitscore`,
  `identity`, `qcov`, or any other native scalar. Different ontologies'
  native scalars aren't just differently scaled, some go the *opposite
  direction* (lower e-value is better; higher bit score is better), so even
  an internally-consistent per-ontology threshold doesn't generalize, and none
  of these fields are calibrated well enough across the KG's contributing
  pipelines to justify a universal default.

Defaults never filter: every trust param (`sources`, `evidence`, `max_tier`,
`min_evidence_score`, `call_class`, `tcdb_call`) is `None` by default, so a
call with no trust filters is unfiltered. TCDB is the one exception at
the edge level: its rows are gated by the KG (`tcdb_gate`), and weak hits
appear only with `include_weak_tcdb_hits=True`.

Passing an axis an ontology doesn't carry raises `ValueError` naming that
ontology's supported axes — check first via
`list_filter_values(filter_type='trust_axes', ontology=...)`.

---

## The sparse row convention

A row only carries the trust columns its ontology owns — `tier` never
appears on a `kegg` row (KEGG has no tier axis); `interpro_type` never
appears on a `tcdb` row. Owned-but-null columns stay (a TCDB edge with only
eggNOG support carries `tier: null`, not an absent field). The rule holds on
the MCP wire as well as in the Python API, and it is the general row
convention: result rows are serialized sparsely — a key that is absent means
"not applicable to this row" (a verbose-only column on a compact call, an
axis this ontology does not carry), a key that is `null` means "applicable,
but this record has no value" (a gene with no MEROPS call carries
`merops_evidence_score_max: null`). Three tools keep a
deliberately None-padded union shape instead, so their rows always carry
every column: `genes_by_metabolite` / `metabolites_by_gene` (cross-arm
fields, see `docs://analysis/metabolites`) and `assays_by_metabolite` /
`discussed_by_publication` (polymorphic rows).

---

## Multi-ontology filter scoping

On `gene_ontology_terms` and `ontology_landscape`, a trust filter carried by
every requested ontology applies normally; carried by some but not all
applies to those and drops the rest into `skipped_ontologies` with a
warning; carried by none raises. A **facet** — `interpro_type` for InterPro,
`tree` for BRITE, `module_type` for KEGG modules — behaves differently: it narrows its own ontology and
leaves the others untouched (nothing is skipped), and raises when its owner
is not in the list at all.

---

## Envelope rollups are full-match

`by_evidence`, `by_tier`, `by_sources`, `by_call_class`, `by_tcdb_call` and
`evidence_score_stats` (null for TCDB) describe every matching row, not the page you are
reading, and they are populated in compact mode — where `tier`, `sources`
and `evidence_score` are not on the row at all, the envelope is the only
place to read their distribution. On `gene_ontology_terms` they are empty
under `summary=true`, which fetches no rows.

---

## Vocabulary values: registered vs. pivoted

Filterable trust values (`evidence`, `sources`, `call_class`,
`interpro_type`, and the other categorical `filter_type`s on
`list_filter_values`) are read from the KG's `ControlledVocabulary` nodes,
never hard-coded. If a `ControlledVocabulary` node is missing for some edge
type, a live pivot query derives the value set instead, flagged `source:
"pivot"` plus a warning — same values, just not pre-registered. The same
rule covers non-trust closed vocabularies such as `cluster_type`.

---

## Vocabulary-hash compatibility

The KG stamps `Schema_info.controlled_vocabularies_hash` (sha256 over every
`ControlledVocabulary` entry's ids, values, closed/sparse flags and score
signals — descriptions excluded). `kg_release_info` compares it with the
hash the explorer was built against; a mismatch, or a KG that predates the
vocabulary contract, yields `verdict: warn` — never worse. What it means:
calls are unaffected (filters validate live, `list_filter_values` reads
live), but the value lists quoted in `docs://ontologies/{key}` pages and in
parameter descriptions were rendered from the pinned vocabulary and may be
stale. When the warn is up, trust `list_filter_values` over any quoted
list.

---

## MEROPS `call_class` — orthogonal to `tier`

`call_class` (`peptidase` / `inhibitor` / `nonpeptidase_homolog`) answers "is
this gene actually catalytically active," not "how confident are we." A
`nonpeptidase_homolog` row can have a high `tier` and a strong
`confidence_score` — the annotation pipeline is very sure the gene resembles
a peptidase family by sequence, and equally sure that the catalytic residues
are degraded (a known evolutionary pattern — pseudo-enzymes retained for a
non-catalytic role). `inhibitor` marks a gene whose best hit lands in a
MEROPS peptidase-inhibitor family rather than a peptidase or homolog family
— a third, distinct type, not a confidence gradient on the other two. Treat
`call_class` as a **type** filter, not a **quality** filter:

- Read `tier` / `confidence_score` / `pfam_support` to judge *how sure* the
  MEROPS call is, for any `call_class`.
- Read `call_class` to judge *whether the gene is predicted to cleave
  peptide bonds, inhibit a peptidase, or neither*.

Omitting `call_class` from a `genes_by_ontology(ontology="merops", ...)` /
`pathway_enrichment(ontology="merops", ...)` call folds
`nonpeptidase_homolog` rows into whatever census or gene set you're
building, and fires an auto-warning naming the affected row count. Pass
`call_class=["peptidase"]` whenever the question is about protease activity
specifically — most questions are.

---

## InterPro `(interpro_type, level)` — why enrichment requires the type

InterPro registers 8 structurally distinct entry types —
`FAMILY`, `DOMAIN`, `HOMOLOGOUS_SUPERFAMILY`, `REPEAT`, `CONSERVED_SITE`,
`ACTIVE_SITE`, `BINDING_SITE`, `PTM` — and they size very differently at the
same hierarchy level (a MED4-scale snapshot at level 0: HOMOLOGOUS_SUPERFAMILY
74 testable terms, DOMAIN 47, FAMILY 5, CONSERVED_SITE 4, REPEAT 1, the
other three none).
Pooling them for enrichment would let the largest type dominate the Fisher
background the way an unscoped BRITE run is dominated by the enzyme tree.

Because of this, `interpro_type` is **required** whenever
`pathway_enrichment` or `cluster_enrichment` is called with
`ontology="interpro"` — omitting it raises. It is optional (a facet, not a
requirement) on `genes_by_ontology`, `gene_ontology_terms`,
`ontology_landscape`, and `search_ontology`, where InterPro rows carry
`interpro_type` as a compact column regardless of whether you scoped the
call.

Workflow: `ontology_landscape(organism=..., ontology="interpro")` to see the
per-type term-size breakdown (InterPro rows break down by `interpro_type` the
way BRITE rows break down by `tree`) → pick a type → pass it as
`interpro_type=` into enrichment.

---

## Bridges — forward-only composition / membership / router edges

Several ontologies carry a forward edge from their own term nodes into
another ontology's terms — TCDB families to Pfam domains and GO terms,
MEROPS families to Pfam domains, Pfam entries to InterPro entries, NCBIfam
families to InterPro entries, InterPro entries to EC numbers and CAZy
families (a **router** — InterPro's function-inference relation is
recall-biased and should never be read as "this gene has this EC/CAZy
function," only "this InterPro entry family clusters with this
EC/CAZy family"), NCBIfam families to TIGR roles
(`Ncbifam_family_has_tigr_role`, 1,865 edges, all from `TIGR*`-prefixed
families — also a router: only the `equivalog` subset licenses a gene-level
`Gene_has_tigr_role` edge (`evidence='family_inferred'`); the other family
types reach a role through the bridge only), and KEGG terms to BRITE
categories. TIGR roles themselves are a two-level hierarchy (21 main roles at
level 0, 115 sub-roles at level 1; `docs://ontologies/tigr_role`). Each bridge carries a
`link_kind` — `composition` (this family is built from these Pfam domains /
GO functions), `membership` (this family is one of that ontology's known
members), or `router` (a computed cross-reference, ambiguous when a source
term maps to multiple targets or isn't a `FAMILY`-type InterPro entry).

Bridges are modeled **forward only** by design — family → what characterizes
it, never the reverse (`links_in` does not exist). Walk them with
`ontology_term_details(term_ids=[...])`: each row carries `links_out[]`
(`{rel, link_kind, target_id, target_ontology, target_name}`; verbose adds the
edge props — `curated_tcids` on TCDB composition links, `member_id_count` on
MEROPS → Pfam, and `router_ambiguous` on InterPro router links — computed: several
targets, or a non-FAMILY entry),
and `link_kinds=[...]` narrows to one kind. A two-hop walk
(`tcdb:3.A.1` → Pfam domains → InterPro entries) is scenario `bridge_walk`
in `docs://examples/ontology_terms.py`. To reach a *source* term from its
target (which TCDB families are built from this Pfam domain?) you still need
`run_cypher` — e.g.
`MATCH (t:TcdbFamily)-[:Tcdb_family_has_pfam_domain]->(p:Pfam {id: $id}) RETURN t`.
`list_filter_values(filter_type="link_kinds")` enumerates the kind vocabulary
and which bridge relationships carry each kind; every ontology's reference
page (`docs://ontologies/{key}`, index `docs://ontologies/index`) lists its
bridges out and in.

---

## Scenario `merops_call_class` — MEROPS peptidase-only clan census

**When:** "how many genes in this organism actually encode peptidases, by
clan?" — not "how many genes resemble a peptidase family by sequence."

```python
with_call_class = genes_by_ontology(
    ontology="merops", organism="MIT1002", level=0,
    call_class=["peptidase"],
)
# MIT1002 level 0, call_class=['peptidase']: 7 clans pass the default
# gene-set-size filter — SC 22, MA 18, MH 8, PB 8, SB 6, MG 5, SK 5.
# No warning fires; nonpeptidase_homolog rows are excluded by the filter.

without_call_class = genes_by_ontology(
    ontology="merops", organism="MIT1002", level=0,
)
# Omitting call_class returns 10 clans and fires a warning naming the
# nonpeptidase_homolog rows folded into the census.
```

Read `by_call_class` on either call to see the split without a second query.
The example script runs the census variant (`min_gene_set_size=1,
max_gene_set_size=None`), which keeps every clan in both calls; there the
difference shows in `total_genes` and the warning, not the clan count.

---

## Scenario `tcdb_gate` — TCDB leaf rows: the gate, the call kinds, the weak hits

**When:** "what is this gene's TCDB call, and how much should I trust it?"

TCDB is the one ontology where each source keeps its own gene → term edge:
`tcdb_call` is `diamond_best_hit` (the DIAMOND top hit, on a system),
`diamond_tier` (the DIAMOND consensus call, truncated by tier to system,
subfamily or family) or `eggnog`. The KG stamps each edge `tcdb_gate` =
`direct` / `annotated` / `below_gate` (definitions: `docs://ontologies/tcdb`,
live `list_filter_values('tcdb_gate')`); default rows read direct +
annotated, and only `direct` edges feed the transport rows
(`docs://analysis/transport`). Never re-derive the gate from `tier`,
`identity` or the call kind; read `tcdb_gate`.

```python
genes = ["PMM0372", "PMM0710", "PMM0125", "PMM0024"]   # cynD, pstS, ecfA1, thiL
gated = gene_ontology_terms(
    locus_tags=genes, organism="MED4", ontology=["tcdb"], mode="leaf",
)
# Leaf rows = gate-passing targets minus any that is an ancestor of another,
# one row per (gene, term). Per gene the count equals tcdb_assignment_count:
#   cynD 2 (two sibling systems, tcdb:3.A.1.16.1 eggNOG / 3.A.1.16.2 best hit),
#   pstS 1 (tcdb:3.A.1.7.6), ecfA1 7 (eggNOG subfamilies tcdb:3.A.1.25 … 3.A.1.33),
#   thiL 0.
# pstS's row reads tcdb_calls=['diamond_best_hit', 'diamond_tier', 'eggnog']:
# the best hit sits on the system, the tier-2 and eggNOG calls on its family
# tcdb:3.A.1.7, and tcdb_calls collects every call kind on the row's lineage.

with_weak = gene_ontology_terms(
    locus_tags=genes, organism="MED4", ontology=["tcdb"], mode="leaf",
    include_weak_tcdb_hits=True,
)
# Only adds rows, tagged tcdb_gate='below_gate'; the default rows are unchanged.
#   thiL gains its one edge: a 28.5% tier-3 hit on tcdb:8.A.159 (thiL is a
#   thiamine-monophosphate kinase — what weak hits on non-transporters look like).
#   ecfA1 gains 3 best-hit systems at 33-35% identity.
#   cynD gains nothing: its weak tier-3 call on tcdb:3.A.1 sits above its
#   direct systems and adds no information.
```

Reading the columns:

- **`tcdb_calls` is the agreement signal.** `diamond_best_hit` and
  `diamond_tier` come from one DIAMOND run, so only eggNOG plus a DIAMOND
  kind is independent agreement. Nothing about agreement is stored as a score.
- **`evidence`** stays the comparable rung: `homology` for DIAMOND calls,
  `family_inferred` for eggNOG.
- **`tier`** (verbose) means different things per call kind: the consensus
  tier on `diamond_tier`, an identity band on `diamond_best_hit`, null on
  eggNOG. Do not compare tiers across kinds.
- **`identity` / `qcov`** (verbose) are percent, from the row's
  representative edge (best hit first, then tier, then eggNOG; highest
  identity breaks ties).
- **`evidence_score` is not a TCDB axis.** `min_evidence_score` with
  `ontology='tcdb'` raises.

`include_weak_tcdb_hits` is TCDB-only; for other ontologies it is a no-op.
In MED4, 159 genes have only `below_gate` TCDB edges, so they have no TCDB
row by default and `tcdb_assignment_count = 0`.

---

## Scenario `interpro_enrichment` — InterPro-scoped enrichment

**When:** "which InterPro homologous superfamilies are enriched in my DE
set?" — a question that only makes sense scoped to one `interpro_type`.

```python
try:
    pathway_enrichment(
        organism="MED4", experiment_ids=[...],
        ontology="interpro", level=0,
    )
except Exception:
    pass  # raises: interpro_type is required when ontology='interpro'

result = pathway_enrichment(
    organism="MED4", experiment_ids=[...],
    ontology="interpro", interpro_type="HOMOLOGOUS_SUPERFAMILY", level=0,
)
```

Check term sizes per type first: `ontology_landscape(organism="MED4",
ontology="interpro")` — MED4 example: `interpro:IPR027417` ("P-loop
containing nucleoside triphosphate hydrolase") reaches 119 genes at
`interpro_type='HOMOLOGOUS_SUPERFAMILY'`, one of the largest single terms in
that stratum.

---

## Scenario `trust_filtered_tcdb` — Trust-filtered TCDB gene set before enrichment

**When:** "restrict a TCDB-based gene set to DIAMOND homology calls before
testing it."

The TCDB TERM2GENE is already gated: it uses `direct` and `annotated` edges,
so its gene sets equal `TcdbFamily.gene_count`. The trust filters narrow it
further.

```python
# Discover the axis set first (skip if already known).
axes = list_filter_values(filter_type="trust_axes", ontology="tcdb")
# ['sources', 'evidence', 'tier'] — no evidence_score on TCDB.

filtered = genes_by_ontology(
    ontology="tcdb", organism="MED4", level=2,
    evidence=["homology"], max_tier=1,
)
# evidence=['homology'] keeps DIAMOND calls only; max_tier=1 keeps tier-1 ones.
# max_tier=2 alone changes nothing: gated TCDB rows are tier 1, 2 or null
# (eggNOG), so it only bites with include_weak_tcdb_hits=True. Tier-null eggNOG
# rows pass any max_tier, hence the evidence filter.

best_hits = genes_by_ontology(
    ontology="tcdb", organism="MED4", level=2,
    tcdb_call=["diamond_best_hit"],
)
# tcdb_call scopes to one pipeline; read best_hits["by_tcdb_call"].

enrichment = pathway_enrichment(
    organism="MED4", experiment_ids=[...],
    ontology="tcdb", level=2,
    evidence=["homology"],
)
# The same filters shape the enrichment TERM2GENE mapping AND the
# background identically, so gene set and background stay apples-to-apples —
# envelope["background_filtered"] confirms this.
```

`include_weak_tcdb_hits` is not offered on the enrichment tools: weak hits
never enter a TERM2GENE.

---

## Scenario `organism_rollups` — coverage per organism

**When:** "which organisms carry the most peptidase / InterPro / NCBIfam
annotation?" — before choosing an organism for a trust-filtered census.

```python
orgs = list_organisms(limit=None)
orgs["top_annotation_capability"][:3]
# top 10 organisms by peptidase_gene_count (then name); columns
# peptidase_gene_count / nonpeptidase_homolog_gene_count / interpro_gene_count /
# ncbifam_gene_count; Alteromonas (MarRef v6) leads. The same four counts sit
# on every list_organisms row (zero-filled).
```

---

## Quick decision tree

```
Question involves "how confident / which pipeline / what type" on an
annotation
├─ "Compare trust across ontologies" → evidence (compact, every functional edge)
├─ "Rank within one ontology by corroboration" → evidence_score (verbose; MEROPS/GO×3/EC/Pfam/CAZy only; TCDB: tcdb_calls + identity)
├─ "One hard cutoff on corroboration" → min_evidence_score (the only numeric filter; not on TCDB; check evidence_score_signals)
├─ "Diamond tier of the call" → tier (TCDB/MEROPS only; meaning differs per TCDB call kind; max_tier keeps tier-null rows)
├─ "Is this actually a peptidase, not just homologous to one" → call_class (MEROPS only, compact always)
├─ "Which InterPro structural type" → interpro_type (compact always; REQUIRED on interpro enrichment)
├─ "Native e-value / bit score / identity / confidence_score" → verbose-only, per-ontology name, never a filter
├─ "Which TCDB pipeline made this call / is it a weak hit" → tcdb_call, tcdb_gate, tcdb_calls (compact; include_weak_tcdb_hits for below_gate)
└─ "What does term X compose from / belong to / route to" → ontology_term_details links_out (forward-only; reverse via run_cypher)
```
