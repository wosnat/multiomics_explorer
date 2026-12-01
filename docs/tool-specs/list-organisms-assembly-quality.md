# Tool spec: `list_organisms` assembly quality (Mode A, light)

Status: FROZEN — approved 2026-12-01

## Purpose

KG `0.1.0-alpha.10` puts NCBI assembly quality and CheckM scores on every
genome `OrganismTaxon` (118 of 128 organisms; absent on the 10 gene-less
treatment taxa). Explorer users can reach them only through `run_cypher`.
Surface them on `list_organisms` so an agent can answer "is a gene missing
from strain X truly absent, or could it sit in an assembly gap?" and
restrict a cross-strain comparison to closed genomes.

## Use cases

- "Which strains have closed genomes?" → `list_organisms(assembly_levels=['complete_genome'])`.
- Presence / absence across strains → filter here, pass the names as
  `organism=[...]` to `genes_by_ontology` / `kegg_module_completeness` /
  `genes_by_homolog_group`.
- Triage one strain before an absence call → read `assembly_level` on its row.
- Spot a contaminated or withdrawn assembly → `checkm_contamination`,
  `assembly_status` (`suppressed` = RefSeq removed the record; the genes stay
  valid KG content).

Out of scope: an assembly filter on the cross-strain tools (chain through
`list_organisms` instead); any CheckM-completeness filter (see Special
handling).

## Changes

### Parameter

| Param | Type | Default | Behaviour |
|---|---|---|---|
| `assembly_levels` | `list[str] \| None` | `None` | Keep organisms whose `assembly_level` is in the list. Values: `list_filter_values('assembly_level')` (`complete_genome`, `chromosome`, `scaffold`, `contig`). Organisms with no assembly (treatment taxa) never match a non-null filter. Unknown values → `warnings` entry via `_closed_vocab_warnings` (closed vocab, case-sensitive like the other node vocab params); never raises. Repeats dropped (shared list-param de-dup). Applies to detail, summary and capability builders alike. |

### Row fields

All sparse: omitted when null (treatment taxa; CheckM absent on 6 strains;
suppression / current-accession only where applicable). Same strip mechanism
as `reference_database`.

Compact:

| Field | Type | Source |
|---|---|---|
| `assembly_level` | str | `o.assembly_level` |
| `assembly_status` | str | `o.assembly_status` (`current` / `suppressed` / `previous`) |
| `checkm_completeness` | float | `o.checkm_completeness` (percent) |
| `checkm_contamination` | float | `o.checkm_contamination` (percent; 0.0 = NCBI omitted a zero) |

Verbose adds: `assembly_name`, `assembly_release_date`, `assembly_report_date`,
`assembly_suppression_reason`, `assembly_current_accession`, `genome_length`,
`contig_count`, `contig_n50`, `gc_percent`, `checkm_marker_set`,
`checkm_marker_set_rank`, `checkm_version`.

### Envelope

| Key | Shape | Notes |
|---|---|---|
| `by_assembly_level` | `[{assembly_level, count}]` | Over the matched set; organisms without an assembly are not counted, so it sums to ≤ `total_matching`. Returned with `summary=True` too. |
| `by_assembly_status` | `[{assembly_status, count}]` | Same rules. |

Both via the existing `_rename_freq` (equal-count ties broken by value).

### `list_filter_values`

Add `assembly_level` and `assembly_status` to the node-vocab table
(`("OrganismTaxon", "assembly_level", "node")`, same for status) so they
return values + `value_descriptions` from `ControlledVocabulary`, and add both
to the MCP `filter_type` Literal.

## Verified Cypher (live KG, 2026-12-01)

Detail filter — 71 rows for `['complete_genome']`, 128 unfiltered:

```cypher
MATCH (o:OrganismTaxon)
WHERE ($organism_names_lc IS NULL OR toLower(o.preferred_name) IN $organism_names_lc)
  AND ($assembly_levels IS NULL OR o.assembly_level IN $assembly_levels)
RETURN ...,
       o.assembly_level AS assembly_level,
       o.assembly_status AS assembly_status,
       o.checkm_completeness AS checkm_completeness,
       o.checkm_contamination AS checkm_contamination
       -- verbose: o.assembly_name, o.assembly_release_date, ... o.checkm_version
ORDER BY o.genus, o.preferred_name
```

Summary rollups (collect drops nulls → 118 counted of 128):

```cypher
... collect(o.assembly_level) AS alv, collect(o.assembly_status) AS ast
RETURN apoc.coll.frequencies(alv) AS by_assembly_level,
       apoc.coll.frequencies(ast) AS by_assembly_status
```

All organisms: `complete_genome` 71, `contig` 31, `scaffold` 11,
`chromosome` 5; `current` 107, `suppressed` 10, `previous` 1 (CB0101).
`total_matching` with the filter equals the detail row count (71).

Edge cases checked: `reference_proteome_match` organisms (2, MarRef) carry
the reference assembly's values; treatment taxa have none; Synechococcus
WH7803 / RCC307 / HNLC1 / HNLC2 / CB0101 / Alteromonas (MarRef v6) have no
CheckM.

## Special handling / docs

- **CheckM is not an absence signal.** It under-scores streamlined genomes:
  Cyanobium NS01 is a closed genome at 87.3%. Tool YAML `mistakes`: judge
  absence by `assembly_level`, not `checkm_completeness`; read
  `checkm_contamination` (e.g. WH5701 6.66%) as a mixed-culture warning.
- **`reference_proteome_match` rows** describe the reference assembly the
  proteome match used, not the environmental sample. One YAML line.
- **Suppressed ≠ invalid.** `assembly_status='suppressed'` means RefSeq
  withdrew the record; genes stay valid KG content.
- YAML `chaining`: `list_organisms(assembly_levels=['complete_genome'])` →
  names → `genes_by_ontology(organism=[...], summary=True)`.
- `examples`: one filter call + one summary showing `by_assembly_level`.
- `docs://guide/conventions` or the absence guidance there (if one exists)
  gains one line pointing at `assembly_level`. doc-updater checks.
- CLAUDE.md tool-table row: mention assembly quality + `assembly_levels`.
- CHANGELOG `[Unreleased]` → Added bullet; drop the "not surfaced" caveat.

## Files

| Layer | File | Change |
|---|---|---|
| query | `kg/queries_lib.py` | `assembly_levels` on `build_list_organisms` / `_summary` / `_capability`; compact + verbose columns; two frequencies in summary |
| api | `api/functions.py` | param, `_CLOSED_VOCAB_PARAMS` entry, sparse strip, verbose gate, `by_assembly_*` via `_rename_freq`, `list_filter_values` table entries, docstring |
| mcp | `mcp_server/tools.py` | param + Field description, row model fields (Optional), envelope fields, `filter_type` Literal |
| docs | `inputs/tools/list_organisms.yaml`, `inputs/tools/list_filter_values.yaml`, CLAUDE.md, CHANGELOG | per above; regenerate with `--live-vocab` |
| tests | unit (3 files), edge-case scenarios (`assembly_levels=['nonexistent']` → empty + warning; treatment taxon row has no assembly keys), integration (71 complete genomes; MED4 row values; filter + summary parity), regression goldens regen (additive) |
