# resolve_gene

## What it does

Resolve a gene identifier (locus tag, gene name, or a RefSeq / UniProt / Cyanorak cross-reference; case-insensitive) to matching Gene nodes.

Use when the input is an exact name, locus tag or alias (no partial matching); for partial / free-text use `genes_by_function`, for what a gene does `gene_overview`.
Filters: identifier, organism.
Returns: total_matching, by_organism, warnings (unmatched organism); one row = one Gene match (locus_tag, gene_name, product, organism_name).
docs://tools/resolve_gene; summary=True returns counts only; by_organism is capped at 10 on every call.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| identifier | string | — | Gene identifier (case-insensitive): locus_tag ('PMM0001'), gene name ('dnaN'), or any cross-reference in gene_details `all_identifiers` — RefSeq locus tag / protein ('WP_011131639.1'), UniProt ('Q7V3R7'), Cyanorak ID. |
| organism | string \| None | None | Organism, matched by name (exact first, then whole words, then partial) on preferred_name / synonyms ('MED4'); a genus word matches every strain. See list_organisms. |
| limit | int | 5 | Max rows returned (paging). |
| offset | int | 0 | Rows to skip (paging). |
| summary | bool | False | True = envelope breakdowns only, no rows — the cheap first call. |

**Discovery:** use `list_organisms` for valid organism names.

## Response format

### Envelope

```expected-keys
total_matching, by_organism, returned, offset, truncated, warnings, results
```

- **total_matching** (int): Total genes matching identifier + organism filter.
- **by_organism** (list[ResolveOrganismBreakdown]): Match counts per organism, sorted desc.
- **by_organism_truncated** (bool | None): True when the list was capped at 10 (detail and summary calls alike) — pass organism= to narrow.
- **returned** (int): Genes in this response (0 when summary=True).
- **offset** (int): Offset into full result set.
- **truncated** (bool): True if total_matching > returned.
- **warnings** (list[string]): An `organism` that matches no organism (see list_organisms()) — read this before taking total_matching=0 as an absent gene. Advisory only. Empty when clean.

### Per-result fields

| Field | Type | Description |
|---|---|---|
| locus_tag | string | Gene locus tag (e.g. 'PMM0001') |
| gene_name | string \| None (optional) | Gene name (e.g. 'dnaN') |
| product | string \| None (optional) | Gene product (e.g. 'DNA polymerase III, beta subunit') |
| organism_name | string | Organism (e.g. 'Prochlorococcus MED4') |

## Few-shot examples

### Example 1: Resolve by locus_tag

```example-call
resolve_gene(identifier="PMM0001")
```

```example-response
{
  "total_matching": 1,
  "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 1}],
  "by_organism_truncated": null,
  "returned": 1,
  "offset": 0,
  "truncated": false,
  "results": [
    {
      "locus_tag": "PMM0001",
      "gene_name": "dnaN",
      "product": "DNA polymerase III, beta subunit",
      "organism_name": "Prochlorococcus MED4"
    }
  ]
}
```

### Example 2: Resolve gene name across organisms

```example-call
resolve_gene(identifier="dnaN")
```

```example-response
{
  "total_matching": 119,
  "by_organism": [
    {"organism_name": "Synechococcus KORDI-100", "count": 2},
    {"organism_name": "Alteromonas (MarRef v6)", "count": 1},
    {"organism_name": "Alteromonas macleodii 83-1", "count": 1},
    ...
  ],
  "by_organism_truncated": true,
  "returned": 5,
  "offset": 0,
  "truncated": true,
  "results": [
    {
      "locus_tag": "DEH24_01275",
      "gene_name": "dnaN",
      "product": "DNA polymerase III subunit beta",
      "organism_name": "Alteromonas (MarRef v6)"
    },
    {
      "locus_tag": "ALT831_00002",
      "gene_name": "dnaN",
      "product": "DNA polymerase III subunit beta",
      "organism_name": "Alteromonas macleodii 83-1"
    },
    {
      "locus_tag": "AMBAS45_00010",
      "gene_name": "dnaN",
      "product": "DNA polymerase III subunit beta",
      "organism_name": "Alteromonas macleodii AD45"
    },
    ...
  ]
}
```

### Example 3: Scoped to one organism

```example-call
resolve_gene(identifier="dnaN", organism="MED4")
```

### Example 4: Chain to gene overview

```
Step 1: resolve_gene(identifier="psbA")
        → collect locus_tags from results

Step 2: gene_overview(locus_tags=["PMM0223", "PMT9312_0225", ...])
        → compare function and data availability across organisms
        (PMM0223 / PMT9312_0225 are the MED4 / MIT9312 psbA copies;
        psbA is multi-copy in many strains, so expect several rows per organism)
```

## Chaining patterns

```
resolve_gene → gene_overview → gene_homologs
resolve_gene → gene_details
resolve_gene → gene_ontology_terms
```

## Common mistakes

- Sibling tools: resolve_gene answers 'which node is this identifier?' (locus_tag / gene_name / alias → gene rows, no annotation payload). For 'what do I know about this gene' use gene_overview(locus_tags=[...]); for 'which genes do X' use genes_by_function(search_text=...).

- Matching is exact and case-insensitive ('pmm0001', 'PMM0001' and 'Pmm0001' all work); a partial identifier ('PMM000') matches nothing — use genes_by_function for partial or free-text input.

- not_found is not reported — an identifier with no match simply yields total_matching=0 and results=[]. See docs://guide/conventions for the not_found / not_matched shapes on batch tools.

```mistake
genes_by_function(search_text='PMM0001')  # wrong tool for ID lookup
```

```correction
resolve_gene(identifier='PMM0001')  # exact identity resolution
```

- The organism filter is matched by name on preferred_name + name_synonyms, case-insensitive (exact first, then whole words, then partial) — 'MED4' works, as does 'Prochlorococcus MED4'. A genus word alone ('Prochlorococcus') matches every strain of that genus — here that just widens the result set (this tool never raises on ambiguity; the single-organism expression tools do).

- `by_organism` is capped at 10 entries on every call, `summary=True` included (`by_organism_truncated: true` when trimmed). On a name shared by many strains, pass `organism=` or page the rows to see the rest.

- An `organism=` value that matches no organism also yields total_matching=0, but `warnings` carries a note ("organism 'X' matched no organism — see list_organisms()"). Read `warnings` before concluding the gene is absent, and call list_organisms() for valid names.

## Package import equivalent

```python
from multiomics_explorer import resolve_gene

result = resolve_gene(identifier=...)
# returns dict with keys: total_matching, by_organism, by_organism_truncated, returned, offset, truncated, warnings, results
```

Use package import for bulk data extraction in scripts.
Use MCP for reasoning and interactive exploration.
