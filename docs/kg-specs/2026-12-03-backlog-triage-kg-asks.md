# KG asks from the explorer backlog triage (2026-12-03)

Origin: triage of explorer `docs/backlog.md` §5 (asks collected from the
N-import analysis and the spock analyses, never filed KG-side) against the
dev build `built_at 2026-12-02T16:09:52Z`. Most of them were already fixed or
explained by recent builds (see "Closed in triage" below). Two remain, and
one of them turned out to be wider than first reported.

## T1 — Genes called only by Cyanorak get no eggNOG annotation (P1)

**What.** Every gene whose protein sequence comes from Cyanorak
(`sequence_source = 'cyanorak'`, no RefSeq `protein_id`) has no
`seed_ortholog` and no KO:

| | genes | with `seed_ortholog` | with a KO |
|---|---|---|---|
| `sequence_source = 'cyanorak'` (95 genomes) | 23,723 | 0 | 0 |
| with a RefSeq protein (sample of 50,000) | — | — | 27,383 (55%) |

They do carry a sequence and Cyanorak ortholog groups, so the gap is the
eggNOG pass, not the gene. In MED4 that is 96 genes, among them the hli genes
PMM0815 (hli19) and PMM1396 (hli9), which share one 42-aa protein; their
RefSeq-called neighbours PMM0816 / PMM1397 (hli18 / hli8, a different
86-aa protein) have a seed and 4 ortholog groups each. (Corrected
2026-12-05: an earlier version called them identical-protein twins.)

The K5 reply in the spock open-items doc explains the missing `protein_id`
("expected … among the 3,837 Cyanorak-only genes") but not the missing eggNOG
annotation, and its 3,837 doesn't match the 23,723 above (21,434 of them list
`contributing_sources = ['cyanorak', 'ncbi']`). Please say which definition
3,837 uses.

**Effect for users.** These genes are invisible to every KO-based answer:
KEGG pathways and modules, `kegg_module_completeness`, KO-routed metabolism in
`genes_by_metabolite`, KEGG / module enrichment, and eggNOG ortholog groups
in `gene_homologs` / `differential_expression_by_ortholog`. A strain can read
"module step missing" when its only copy of the gene is Cyanorak-called.

**Ask.** Run eggNOG-mapper (and whichever other protein-level annotators skip
these genes — please check InterProScan / TCDB / CAZy too) on the Cyanorak-only
protein sequences the KG already holds, keyed by locus tag. If that is not
possible soon, document the gap on the Gene node (e.g. an `annotation_state`
note) so the explorer can warn.

**Check after the fix.**
```cypher
MATCH (g:Gene) WHERE g.coordinate_source = 'cyanorak' AND g.protein_id IS NULL
RETURN count(g) AS n,
       sum(CASE WHEN g.seed_ortholog IS NULL THEN 1 ELSE 0 END) AS no_seed,
       sum(CASE WHEN EXISTS {(g)-[:Gene_has_kegg_ko]->()} THEN 1 ELSE 0 END) AS with_ko
```
Expect `no_seed` near the RefSeq-gene rate (a few %), `with_ko` well above 0.

## T2 — Synechococcus elongatus PCC 7942 uses a draft genome missing psbD (P2)

**What.** PCC 7942 is loaded from `ASM1469890v1` (assembly level `contig`,
9 contigs, `H6G84_` locus tags, 2,717 genes). It has no psbD gene at all and a
single psbA, where the strain has psbD1 / psbD2 and psbA1–3: near-identical
copies that short-read drafts collapse. So the strain has no photosystem II
module (M00161) edge, and any presence / absence call on multi-copy genes is
unreliable. (Reported first as "psbD has no KO"; the gene itself is missing.)

**Ask.** Load the complete reference assembly for PCC 7942 (RefSeq
GCF_000012525, `Synpcc7942_` locus tags), or explain why the draft was chosen
(e.g. the papers' locus tags). The strain carries 3 experiments from 2
publications, so the DE mapping has to follow.

**Check after the fix.** `list_organisms(organism_names=['Synechococcus
elongatus PCC 7942'])` reads `assembly_level = 'complete_genome'`; a psbD gene
with K02706 exists; `kegg_module_completeness(module_ids=['M00161'])` has a
row for the strain.

## Closed in triage (no KG action)

- **Zinser 2009 diel has 0 expression rows** — intended: the paper publishes
  expression values and a periodicity test, not a contrast. The experiment's
  `data_notes` say so and its 18 diel clusters carry the data (cluster counts
  answered in the open-items doc, K7).
- **`discusses` edges spread one sentence over many genes** — fixed by the
  2026-11-29 re-extraction: Tolonen 2006 now links 6 hli genes (was 18),
  Bagby 2015 links 1 (was 13).
- **MED4 hli names / `protein_id`** — answered in the open-items doc (K5):
  paper numbers are in `gene_name_synonyms` / `all_identifiers`
  (`resolve_gene('hli19')` → PMM0815); no `protein_id` is expected for
  Cyanorak-only genes. The missing eggNOG annotation is T1.
- **KEGG-valid KOs with no KG node** — answered in the open-items doc (K4):
  by design; the KG offers its KO list as a `Schema_info` artifact on request
  (explorer backlog 2e.4, KG X4 / X5).
- **DE value provenance** — delivered in the 2026-11-25 build and surfaced
  with `de_table_qc`.

## KG reply (2026-12-04)

Both confirmed on the 2026-12-02 dev build. Neither is in alpha.10; both are planned for
alpha.11 and tracked in the KG `plans/backlog.md` (KG semantics).

- **T1 — confirmed, and wider than eggNOG.** The 23,723 `sequence_source = 'cyanorak'` genes
  (95 genomes) have no RefSeq `protein_id`, and every per-strain tool runs on NCBI's
  `protein.faa` and is joined back on `protein_id`. So they have no eggNOG seed / KO, and also
  0 InterPro, 0 TCDB, 0 PSORTb, 0 SignalP (MEROPS / CAZy follow the same path). **The K5 figure
  3,837** was the count on 2026-10-13, over the 21 Cyanorak strains then loaded; the 74 Ford 2021
  genomes bring it to 23,723 (23,407 of them also take Cyanorak coordinates). The K5 reply should
  read 23,723. Their `contributing_sources` was wrong too: the merge added `ncbi` to every gene,
  and `eggnog` whenever `eggnog_ogs` was set, a field that also carries the eggNOG v4 ids in
  Cyanorak's own GFF (the 2,242 with no seed). Fixed in alpha.10: `ncbi` only with an NCBI
  record, `eggnog` only with an eggNOG-mapper hit, so these genes read `['cyanorak']`. Fix: run all protein-level tools
  on the Cyanorak translations keyed by locus tag, join on locus tag, rebuild; your check query
  is the acceptance test. Until then, treat `sequence_source = 'cyanorak'` as "no tool-based
  annotation": a missing KO or module step on such a gene is not evidence of absence.
- **T2 — confirmed.** The draft (`GCF_014698905.1`) was chosen because Kratzl 2024 reports
  `H6G84_` ids; it has one psbA, psbC, and no psbD. We will load the complete genome
  `GCF_000012525` (`Synpcc7942_`) and bridge Kratzl's ids by protein match; Rubin 2015 uses
  `Synpcc7942_` tags already. **Breaking for this strain:** its gene ids change. Your check
  (complete_genome, psbD with K02706, an M00161 row) is the acceptance test.
