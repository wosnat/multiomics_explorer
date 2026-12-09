# Tool spec: kg_release_info — `data_sources` (cite the databases)

## Purpose

An analysis cites the experiment papers (from `list_publications`) but not the
databases its results came from: Cyanorak ortholog groups, eggNOG, KEGG,
InterPro, UniProt. The KG holds one `DataSource` node per source database with
its version, scope, URL, DOIs and citation text, but no tool returns them; the
only route is `run_cypher`, which an analysis has no reason to try.

`kg_release_info` is the recommended first call and the one analyses already
record (spock writes it to each milestone's `versions.json`). Add the source
list there, keyed so it joins to the provenance keys other tools return
(`Gene.contributing_sources`, the trust `sources` on annotation rows).

## Out of scope

- A separate `list_data_sources` tool (17 small, build-stable rows; one more
  call and doc page for no new capability).
- Per-row citations on annotation tools (join on `source` instead).
- (Moved in scope after spock C1/E1: `citations` is returned, see below.)

## Status / Prerequisites

- [x] KG data present (KG `0.1.0-alpha.10`: 17 `DataSource` nodes, all with
      `dois` and `url`)
- [x] Join key verified (below)
- [ ] Scope reviewed with user
- [x] Result-size controls decided: none (always 17-ish rows, no params)
- [ ] Ready for Phase 2 (build)

## Use cases

- Methods section: "Ortholog groups from Cyanorak 2.1 (doi…), functional
  annotation from eggNOG 5.0.2 / eggNOG-mapper 2.1.13 (doi…)".
- Chain: `gene_overview` / `gene_ontology_terms` → read `contributing_sources`
  or row `sources` → look up each key in `kg_release_info().data_sources`.
- Spock: `versions.json` gains source versions with no extra call;
  `build_references.py` can add database DOIs to `references.md`.

## KG dependencies

`DataSource` nodes (no edges used). Properties: `id` (`data_source:<key>`),
`name`, `version` (`''` when unset), `scope` (`global` / `gene_level` /
`organism_restricted`), `url`, `dois` (str[]), `citations` (str[], not used).

**Join key (verified against KG alpha.10, 2026-12-09).** `id` without the
`data_source:` prefix equals the provenance keys:
- `Gene.contributing_sources` values (9): cyanorak, eggnog, interproscan, ncbi,
  psortb, signalp, uniprot, tcdb_diamond, merops_diamond — all 9 are sources.
- Trust `sources` vocabulary (9): chebi, cyanorak, eggnog, interproscan, kegg,
  merops_diamond, ncbi, tcdb_diamond, uniprot — all 9 are sources.
- Sources with no provenance key (reference databases): cazy, expasy_enzyme,
  go, metanetx, ncbi_taxonomy, pfam.

**Version gaps (KG ask, not blocking).** `version` is `''` on 7 sources: cazy,
expasy_enzyme, kegg, ncbi, ncbi_taxonomy, tcdb_diamond, uniprot. KEGG's release
dates are already in `kg.kegg_release`; Expasy was refreshed to its 2026-12
release. Ask the KG to stamp a version or retrieval date on each.

---

## Change

**Return envelope (added):** top-level `data_sources: list[DataSourceInfo]`,
sorted by `source`. `[]` on a KG with no `DataSource` nodes. On
`verdict='unknown'` (no `Schema_info`) it still lists any `DataSource` nodes
present.

**Per entry:**

| Field | Type | Description |
|---|---|---|
| `source` | str | Key, `id` without `data_source:` (e.g. `'cyanorak'`); matches `contributing_sources` / trust `sources` values |
| `name` | str \| None | Display name (e.g. `'EggNOG-mapper'`) |
| `version` | str \| None | Version the KG used (e.g. `'eggNOG 5.0.2 (eggNOG-mapper 2.1.13)'`); None when the KG records none (`''` mapped to None) |
| `scope` | str \| None | `global` (reference database), `gene_level` (per-gene tool or annotation), `organism_restricted` (covers some organisms only, e.g. Cyanorak) |
| `url` | str \| None | Citation or home page URL |
| `dois` | list[str] | DOIs to cite (e.g. `['10.1093/nar/gkaa958']`) |
| `citations` | list[str] | Reference text, one per DOI in the same order (spock C1/E1; verified 17/17 parallel on KG alpha.10) |

**KEGG version (spock C1/E2).** KEGG's DataSource records no version; when
`version` is null and `kg.kegg_release` is stamped, the KEGG entry takes it.
A version the KG stamps later wins.

**Ontology → source (spock C1/E3).** Docs only: a table in
`docs://analysis/annotation_evidence` maps each ontology to the source of its
terms and the sources on its gene edges.

Size: ~3.4k characters for 17 sources. No params, no verbose split (the tool
takes no arguments and is served from the lifespan cache).

`warnings` stays `[]`. The verdict is unaffected (no new assert).

## Query builder

`build_kg_release_info` gains one subquery in the same round-trip
(verified against live KG alpha.10, 17 rows):

```cypher
CALL { OPTIONAL MATCH (d:DataSource)
       WITH d ORDER BY d.id
       RETURN collect(CASE WHEN d IS NULL THEN null ELSE {
         id: d.id, name: d.name, version: d.version, scope: d.scope,
         url: d.url, dois: coalesce(d.dois, []),
         citations: coalesce(d.citations, [])
       } END) AS data_sources }
RETURN schema_info, labels, rel_types, data_sources
```

`collect` drops the null from an empty OPTIONAL MATCH, so a KG without
`DataSource` returns `[]`.

## API function

`kg_release_info` adds `data_sources` to the returned dict: strip the
`data_source:` prefix into `source`, map `version == ''` to None, keep the
order. Present on the `verdict='unknown'` early return too (the mapped list).

## MCP wrapper

New `DataSourceInfo(BaseModel)` with the six fields; `KGReleaseInfoResponse`
gains `data_sources: list[DataSourceInfo] = Field(default_factory=list, ...)`.
Docstring `Returns:` line adds `data_sources (version + DOIs per source
database, keyed like contributing_sources)`; stays ≤ 600 chars.

## Tests

- Query builder: the Cypher contains the `DataSource` subquery and returns
  `data_sources`.
- API: prefix stripped, `''` → None, order kept; missing key in the row →
  `[]`; `verdict='unknown'` path carries `data_sources: []`.
- Wrapper: response validates with and without sources.
- Integration (live): 17 entries; every `contributing_sources` value and every
  trust `sources` vocabulary value is a `source`; every entry has ≥ 1 DOI.
- Edge cases: KG without `DataSource` → `[]` (mocked).
- Regression: `kg_release_info` is not in `TOOL_BUILDERS` (live identity
  values change every build); no golden.

## Docs

- `inputs/tools/kg_release_info.yaml`: chaining line (`gene_overview`
  `contributing_sources` → `kg_release_info().data_sources` for the citation);
  a mistake entry: cite the DOI, version may be null (then cite the retrieval
  as the KG release / `built_at`).
- `docs://guide/concepts`: the `DataSource` line points at
  `kg_release_info.data_sources` instead of `run_cypher`.
- CLAUDE.md tool row: mention `data_sources`.
- CHANGELOG `### Added`: one bullet.
