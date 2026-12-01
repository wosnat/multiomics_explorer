# list_organisms

## What it does

Every organism with taxonomy, assembly quality (NCBI level / status, CheckM) and per-organism data rollups — genes, publications, experiments, DMs, chemistry, metabolomics, annotation.

Use to pick an organism or check what data it carries before scoping another tool; for gene lookup use `resolve_gene`.
Filters: organism_names, compartment, assembly_levels.
Returns: by_organism_type, by_assembly_level / _status, top_metabolic_capability, top_annotation_capability, not_found; one row = one OrganismTaxon.
docs://tools/list_organisms; summary=True caps rollups at 10.

## Parameters

| Name | Type | Default | Description |
|---|---|---|---|
| organism_names | list[string] \| None | None | Each entry matched by name (exact first, then whole words, then partial) on preferred_name / synonyms ('MED4'; synonym 'Meiothermus taiwanensis' → 'Meiothermus ruber'); a genus word like 'Alteromonas' matches every strain. Unknown names go to not_found. |
| compartment | string \| None | None | Keep rows in this compartment. Values: list_filter_values('compartment'). |
| assembly_levels | list[string] \| None | None | Keep organisms with these NCBI assembly levels (complete_genome, chromosome, scaffold, contig). Values: list_filter_values with filter_type assembly_level. Judge gene absence by assembly level, not CheckM. |
| summary | bool | False | True = envelope breakdowns only, no rows — the cheap first call. |
| verbose | bool | False | True adds the fields listed under verbose_fields on this tool's full page, docs://tools/{tool}/full. |
| limit | int | 5 | Max rows returned (paging). |
| offset | int | 0 | Rows to skip (paging). |

## Response format

### Envelope

```expected-keys
total_entries, total_matching, by_cluster_type, by_organism_type, by_value_kind, by_metric_type, by_compartment, top_metabolic_capability, top_annotation_capability, by_measurement_capability, by_assembly_level, by_assembly_status, returned, offset, truncated, not_found, warnings, results
```

- **total_entries** (int): Total organisms in the KG.
- **total_matching** (int): Organisms matching the filter (= total_entries when no filter).
- **by_cluster_type** (list[OrgClusterTypeBreakdown]): Organism counts per cluster type over the matched set, sorted desc.
- **by_organism_type** (list[OrgTypeBreakdown]): Organism counts per type over the matched set, sorted desc.
- **by_value_kind** (list[OrgValueKindBreakdown]): DM value_kind frequency rollup across matched organisms.
- **by_metric_type** (list[OrgMetricTypeBreakdown]): DM metric_type frequency rollup across matched organisms.
- **by_metric_type_truncated** (bool | None): True when the list was capped at 10 (detail and summary calls alike).
- **by_compartment** (list[OrgCompartmentBreakdown]): Wet-lab compartment frequency rollup across matched organisms.
- **top_metabolic_capability** (list[OrgMetabolicCapabilityBreakdown]): Top 10 organisms by catalyzed_metabolite_count (within matched set), sorted desc. Filter excludes organisms with zero chemistry. [] when no matched organism has chemistry. Use list_metabolites(organism_names=[organism_name]) on top entries to enumerate their metabolites. Capped at 10 in summary mode too; every organism's counts are on its row.
- **top_metabolic_capability_truncated** (bool | None): True when the list was capped at 10 (detail and summary calls alike).
- **top_annotation_capability** (list[OrgAnnotationCapabilityBreakdown]): Top 10 organisms (within matched set) by peptidase_gene_count desc, then preferred_name. Carries all four annotation counts; excludes organisms with all four = 0. [] when none. Coverage ranking for reading, not a filter. Capped at 10 in summary mode too; every organism's counts are on its row.
- **top_annotation_capability_truncated** (bool | None): True when the list was capped at 10 (detail and summary calls alike).
- **by_measurement_capability** (OrgMeasurementCapability): Binary rollup of metabolomics measurement coverage across matched organisms: {has_metabolomics, no_metabolomics} (tool-specific deviation from list_/by_-style frequency rollups elsewhere — exactly two keys).
- **by_assembly_level** (list[OrgAssemblyLevelBreakdown]): Organism counts per NCBI assembly level over the matched set, sorted desc. Organisms without an assembly are not counted (sums to <= total_matching).
- **by_assembly_status** (list[OrgAssemblyStatusBreakdown]): Organism counts per NCBI assembly status over the matched set, sorted desc. Organisms without an assembly are not counted.
- **returned** (int): Number of results returned.
- **offset** (int): Offset into full result set.
- **truncated** (bool): True if total_matching > offset + returned.
- **not_found** (list[string]): organism_names inputs that didn't match any organism (case-insensitive); [] when no filter.
- **warnings** (list[string]): A `compartment` or `assembly_levels` value not found in the live vocabulary (see list_filter_values). Advisory only — never changes which rows are returned. Empty when clean.

### Per-result fields

| Field | Type | Description |
|---|---|---|
| organism_name | string | Display name (e.g. 'Prochlorococcus MED4'). Use for organism filters in other tools. |
| organism_type | string | Classification: 'genome_strain', 'treatment', or 'reference_proteome_match'. |
| genus | string \| None (optional) | Genus (e.g. 'Prochlorococcus', 'Alteromonas'). |
| species | string \| None (optional) | Binomial species name (e.g. 'Prochlorococcus marinus'). |
| strain | string \| None (optional) | Strain identifier (e.g. 'MED4', 'EZ55'). |
| clade | string \| None (optional) | Ecotype clade, Prochlorococcus-specific (e.g. 'HLI', 'LLIV'). |
| ncbi_taxon_id | int \| None (optional) | NCBI Taxonomy ID for cross-referencing external databases. |
| gene_count | int | Number of genes in the KG for this organism. |
| publication_count | int | Number of publications naming this organism, including as a coculture partner. |
| experiment_count | int | Experiments profiling this organism (Experiment.organism_name), including BIOINFORMATIC annotation surveys. Experiments where it is only the coculture partner are counted in partner_experiment_count instead. |
| partner_experiment_count | int (optional) | Experiments in which this organism is the coculture partner (either role), not the profiled organism. Disjoint from experiment_count. List them with list_experiments(coculture_partner=organism_name). |
| treatment_types | list[string] (optional) | Distinct treatment types across this organism's own experiments (e.g. ['coculture', 'nitrogen', 'light']). Live vocabulary: list_filter_values(filter_type='treatment_type') or list_experiments(summary=True). |
| background_factors | list[string] (optional) | Distinct background factors across this organism's own experiments (e.g. ['axenic', 'light', 'diel']). Live vocabulary: list_experiments(summary=True). |
| omics_types | list[string] (optional) | Distinct omics types across this organism's own experiments (e.g. ['RNASEQ', 'PROTEOMICS']; 'BIOINFORMATIC' = annotation-only). |
| clustering_analysis_count | int (optional) | Number of clustering analyses for this organism. |
| cluster_types | list[string] (optional) | Distinct cluster types (e.g. ['condition_comparison', 'diel']). |
| growth_phases | list[string] (optional) | Distinct growth phases across this organism's own experiments (e.g. ['exponential', 'nutrient_limited']). Timepoint-level condition, not gene-specific. |
| derived_metric_count | int (optional) | Total DerivedMetric annotations on this organism's experiments. 0 when none. |
| derived_metric_value_kinds | list[string] (optional) | Subset of {numeric, boolean, categorical} present across this organism's DMs. Use to route to genes_by_{numeric,boolean,categorical}_metric. |
| compartments | list[string] (optional) | Wet-lab compartments measured for this organism (e.g. ['whole_cell', 'vesicle']). |
| reaction_count | int (optional) | Distinct reactions catalyzed by genes in this organism. When > 0, drill in via list_metabolites(organism_names=[organism_name]). |
| catalyzed_metabolite_count | int (optional) | Distinct metabolites this organism's genes can catalyze reactions on (Gene → Reaction → Metabolite; catalysis arm only — transport-reach excluded). Does NOT mean measured. When > 0, drill in via list_metabolites(organism_names=[organism_name]). |
| transported_metabolite_count | int (optional) | Distinct metabolites this organism's genes transport via their direct TCDB systems (tcdb_gate='direct'; precomputed OrganismTaxon.transported_metabolite_count). Pairs with catalyzed_metabolite_count; 0 when no TCDB calls. |
| go_transport_metabolite_count | int (optional) | Distinct metabolites (not roles) this organism's genes reach via direct GO transport terms; same set as list_metabolites go_transport_organism_names. Term-definition count, not a gene fact. |
| measured_metabolite_count | int (optional) | Distinct metabolites measured in this organism via any MetaboliteAssay (precomputed OrganismTaxon.measured_metabolite_count). Different from catalyzed_metabolite_count (catalysis-arm chemistry capability). When > 0, drill in via list_metabolite_assays(organism=organism_name). |
| peptidase_gene_count | int (optional) | Genes in this organism with a MEROPS 'peptidase' call (merops_classes). Precomputed OrganismTaxon.peptidase_gene_count; 0 when none. Drill in via genes_by_ontology(ontology='merops', call_class='peptidase'). |
| nonpeptidase_homolog_gene_count | int (optional) | Genes with a MEROPS 'nonpeptidase_homolog' call (a gene can carry both classes). Precomputed OrganismTaxon.nonpeptidase_homolog_gene_count; 0 when none. |
| interpro_gene_count | int (optional) | Genes with at least one InterPro entry. Precomputed OrganismTaxon.interpro_gene_count; 0 when none. Coverage count for reading, not selecting. |
| ncbifam_gene_count | int (optional) | Genes with at least one NCBIfam family. Precomputed OrganismTaxon.ncbifam_gene_count; 0 when none. Coverage count for reading, not selecting. |
| complete_pathway_module_count | int (optional) | KEGG pathway modules with every step covered in this organism (signature modules not counted); 0 without genes. Equals kegg_module_completeness(organism=X, status=['complete'], summary=True).total_matching. |
| reference_database | string \| None (optional) | Reference database used for matching (e.g. 'MarRef v6'). Only on reference_proteome_match organisms. |
| reference_proteome | string \| None (optional) | Accession of matched reference proteome (e.g. 'GCA_003513035.1'). Only on reference_proteome_match organisms. |
| assembly_level | string \| None (optional) | NCBI assembly level: complete_genome, chromosome, scaffold or contig. Judge gene absence by this, not CheckM. Absent on treatment taxa. |
| assembly_status | string \| None (optional) | NCBI assembly status: current, suppressed or previous. 'suppressed' = RefSeq withdrew the record; the genes stay valid KG content. |
| checkm_completeness | float \| None (optional) | CheckM completeness (percent). Under-scores streamlined genomes (a closed genome can score ~87%); not an absence signal. Absent where NCBI has no CheckM. |
| checkm_contamination | float \| None (optional) | CheckM contamination (percent); high values flag a mixed culture. 0.0 = zero (NCBI omits the field when it is zero). |

**Verbose-only fields** (included when `verbose=True`):

| Field | Type | Description |
|---|---|---|
| family | string \| None (optional) | Taxonomic family (e.g. 'Prochlorococcaceae'). |
| order | string \| None (optional) | Taxonomic order (e.g. 'Synechococcales'). |
| tax_class | string \| None (optional) | Taxonomic class (e.g. 'Cyanophyceae'). |
| phylum | string \| None (optional) | Taxonomic phylum (e.g. 'Cyanobacteriota'). |
| kingdom | string \| None (optional) | Taxonomic kingdom (e.g. 'Bacillati'). |
| superkingdom | string \| None (optional) | Taxonomic superkingdom (e.g. 'Bacteria'). |
| lineage | string \| None (optional) | Full NCBI taxonomy lineage string. |
| cluster_count | int \| None (optional) | Total gene clusters across analyses (verbose-only). |
| derived_metric_gene_count | int \| None (optional) | Total gene-level DM annotation count (verbose-only). |
| derived_metric_types | list[string] \| None (optional) | Distinct metric_type tags observed (verbose-only). |
| assembly_name | string \| None (optional) | NCBI assembly name (verbose-only). |
| assembly_release_date | string \| None (optional) | Assembly release date (verbose-only). |
| assembly_report_date | string \| None (optional) | Date of the assembly report the values come from (verbose-only). |
| assembly_suppression_reason | string \| None (optional) | Why RefSeq suppressed the assembly (verbose-only; only on suppressed assemblies). |
| assembly_current_accession | string \| None (optional) | Accession of the current assembly that replaced this one (verbose-only; only where applicable). |
| genome_length | int \| None (optional) | Total assembly length in bp (verbose-only). |
| contig_count | int \| None (optional) | Number of contigs in the assembly (verbose-only). |
| contig_n50 | int \| None (optional) | Contig N50 in bp (verbose-only). |
| gc_percent | float \| None (optional) | Genome GC content, percent (verbose-only). |
| checkm_marker_set | string \| None (optional) | Taxon whose CheckM marker set was used (verbose-only). |
| checkm_marker_set_rank | string \| None (optional) | Taxonomic rank of the CheckM marker set (verbose-only). |
| checkm_version | string \| None (optional) | CheckM version that produced the scores (verbose-only). |

## Few-shot examples

### Example 1: Browse all organisms

```example-call
list_organisms()
```

```example-response
{
  "total_entries": 128,
  "total_matching": 128,
  "by_cluster_type": [
    {"cluster_type": "genomic_island", "count": 11},
    {"cluster_type": "condition_comparison", "count": 3},
    {"cluster_type": "time_course", "count": 3},
    ...
  ],
  "by_organism_type": [
    {"organism_type": "genome_strain", "count": 116},
    {"organism_type": "treatment", "count": 10},
    {"organism_type": "reference_proteome_match", "count": 2}
  ],
  "by_value_kind": [
    {"value_kind": "categorical", "count": 98},
    {"value_kind": "numeric", "count": 19},
    {"value_kind": "boolean", "count": 9}
  ],
  "by_metric_type": [
    {"metric_type": "sbp_nutrient_class", "count": 95},
    {"metric_type": "sbp_predicted_substrate", "count": 95},
    {"metric_type": "exoproteome_avg_pct_nsaf", "count": 9},
    ...
  ],
  "by_metric_type_truncated": true,
  "by_compartment": [
    {"compartment": "whole_cell", "count": 102},
    {"compartment": "exoproteome", "count": 10},
    {"compartment": "vesicle", "count": 9}
  ],
  "top_metabolic_capability": [
    {
      "organism_name": "Pseudomonas putida KT2440",
      "reaction_count": 1434,
      "catalyzed_metabolite_count": 1489,
      "transported_metabolite_count": 279,
      "go_transport_metabolite_count": 147
    },
    {
      "organism_name": "Ruegeria pomeroyi DSS-3",
      "reaction_count": 1362,
      "catalyzed_metabolite_count": 1464,
      "transported_metabolite_count": 154,
      "go_transport_metabolite_count": 83
    },
    {
      "organism_name": "Alteromonas macleodii EZ55",
      "reaction_count": 1316,
      "catalyzed_metabolite_count": 1424,
      "transported_metabolite_count": 147,
      "go_transport_metabolite_count": 101
    },
    ...
  ],
  "top_metabolic_capability_truncated": true,
  "top_annotation_capability": [
    {
      "preferred_name": "Alteromonas (MarRef v6)",
      "organism_name": "Alteromonas (MarRef v6)",
      "peptidase_gene_count": 148,
      "nonpeptidase_homolog_gene_count": 31,
      "interpro_gene_count": 3791,
      "ncbifam_gene_count": 1385
    },
    {
      "preferred_name": "Alteromonas macleodii AD45",
      "organism_name": "Alteromonas macleodii AD45",
      "peptidase_gene_count": 129,
      "nonpeptidase_homolog_gene_count": 32,
      "interpro_gene_count": 3543,
      "ncbifam_gene_count": 1615
    },
    {
      "preferred_name": "Shewanella sp. W3-18-1",
      "organism_name": "Shewanella sp. W3-18-1",
      "peptidase_gene_count": 128,
      "nonpeptidase_homolog_gene_count": 23,
      "interpro_gene_count": 3698,
      "ncbifam_gene_count": 1859
    },
    ...
  ],
  "top_annotation_capability_truncated": true,
  "by_measurement_capability": {"has_metabolomics": 5, "no_metabolomics": 123},
  "by_assembly_level": [
    {"assembly_level": "complete_genome", "count": 71},
    {"assembly_level": "contig", "count": 31},
    {"assembly_level": "scaffold", "count": 11},
    ...
  ],
  "by_assembly_status": [
    {"assembly_status": "current", "count": 107},
    {"assembly_status": "suppressed", "count": 10},
    {"assembly_status": "previous", "count": 1}
  ],
  "returned": 5,
  "offset": 0,
  "truncated": true,
  "not_found": [],
  "warnings": [],
  "results": [
    {
      "organism_name": "Alteromonas",
      "organism_type": "treatment",
      "genus": "Alteromonas",
      "ncbi_taxon_id": 28108,
      "gene_count": 0,
      "publication_count": 0,
      "experiment_count": 0,
      "partner_experiment_count": 0,
      "treatment_types": [],
      "background_factors": [],
      "omics_types": [],
      "clustering_analysis_count": 0,
      "cluster_types": [],
      "growth_phases": [],
      "derived_metric_count": 0,
      "derived_metric_value_kinds": [],
      "compartments": [],
      "reaction_count": 0,
      "catalyzed_metabolite_count": 0,
      "transported_metabolite_count": 0,
      "go_transport_metabolite_count": 0,
      "measured_metabolite_count": 0,
      "peptidase_gene_count": 0,
      "nonpeptidase_homolog_gene_count": 0,
      "interpro_gene_count": 0,
      "ncbifam_gene_count": 0,
      "complete_pathway_module_count": 0,
      "...": "3 null fields omitted (species, strain, clade)"
    },
    {
      "organism_name": "Alteromonas (MarRef v6)",
      "organism_type": "reference_proteome_match",
      "genus": "Alteromonas",
      "species": null,
      "strain": "Alt_MarRef",
      "clade": null,
      "ncbi_taxon_id": 232,
      "gene_count": 4305,
      "publication_count": 1,
      "experiment_count": 20,
      "partner_experiment_count": 40,
      "treatment_types": ["carbon"],
      "background_factors": ["coculture", "darkness", "light"],
      "omics_types": ["PROTEOMICS"],
      "clustering_analysis_count": 0,
      "cluster_types": [],
      "growth_phases": ["darkness", "exponential"],
      "derived_metric_count": 0,
      "derived_metric_value_kinds": [],
      "compartments": [],
      "reaction_count": 1232,
      "catalyzed_metabolite_count": 1354,
      "transported_metabolite_count": 128,
      "go_transport_metabolite_count": 75,
      "measured_metabolite_count": 0,
      "peptidase_gene_count": 148,
      "nonpeptidase_homolog_gene_count": 31,
      "interpro_gene_count": 3791,
      "ncbifam_gene_count": 1385,
      "complete_pathway_module_count": 61,
      "reference_database": "MarRef v6",
      "reference_proteome": "UP000262181",
      "assembly_level": "scaffold",
      "assembly_status": "current"
    },
    {
      "organism_name": "Alteromonas macleodii 83-1",
      "organism_type": "genome_strain",
      "genus": "Alteromonas",
      "species": "Alteromonas macleodii",
      "strain": "83-1",
      "clade": null,
      "ncbi_taxon_id": 28108,
      "gene_count": 4060,
      "publication_count": 2,
      "experiment_count": 6,
      "partner_experiment_count": 0,
      "treatment_types": ["carbon", "genomic_analysis", "growth_phase"],
      "background_factors": ["axenic"],
      "omics_types": ["BIOINFORMATIC", "PROTEOMICS", "RNASEQ"],
      "clustering_analysis_count": 0,
      "cluster_types": [],
      "growth_phases": ["exponential", "other:no_net_growth", "stationary"],
      "derived_metric_count": 5,
      "derived_metric_value_kinds": ["boolean", "numeric"],
      "compartments": ["whole_cell"],
      "reaction_count": 1243,
      "catalyzed_metabolite_count": 1337,
      "transported_metabolite_count": 151,
      "go_transport_metabolite_count": 96,
      "measured_metabolite_count": 0,
      "peptidase_gene_count": 127,
      "nonpeptidase_homolog_gene_count": 33,
      "interpro_gene_count": 3658,
      "ncbifam_gene_count": 1661,
      "complete_pathway_module_count": 83,
      "assembly_level": "complete_genome",
      "assembly_status": "current",
      "checkm_completeness": 99.16,
      "checkm_contamination": 0.75
    },
    ...
  ]
}
```

### Example 2: Capability rankings: top_metabolic_capability / top_annotation_capability / by_measurement_capability

```example-call
list_organisms(summary=True)
```

```example-response
{
  "total_entries": 128,
  "total_matching": 128,
  "by_cluster_type": [
    {"cluster_type": "genomic_island", "count": 11},
    {"cluster_type": "condition_comparison", "count": 3},
    {"cluster_type": "time_course", "count": 3},
    ...
  ],
  "by_organism_type": [
    {"organism_type": "genome_strain", "count": 116},
    {"organism_type": "treatment", "count": 10},
    {"organism_type": "reference_proteome_match", "count": 2}
  ],
  "by_value_kind": [
    {"value_kind": "categorical", "count": 98},
    {"value_kind": "numeric", "count": 19},
    {"value_kind": "boolean", "count": 9}
  ],
  "by_metric_type": [
    {"metric_type": "sbp_nutrient_class", "count": 95},
    {"metric_type": "sbp_predicted_substrate", "count": 95},
    {"metric_type": "exoproteome_avg_pct_nsaf", "count": 9},
    ...
  ],
  "by_metric_type_truncated": true,
  "by_compartment": [
    {"compartment": "whole_cell", "count": 102},
    {"compartment": "exoproteome", "count": 10},
    {"compartment": "vesicle", "count": 9}
  ],
  "top_metabolic_capability": [
    {
      "organism_name": "Pseudomonas putida KT2440",
      "reaction_count": 1434,
      "catalyzed_metabolite_count": 1489,
      "transported_metabolite_count": 279,
      "go_transport_metabolite_count": 147
    },
    {
      "organism_name": "Ruegeria pomeroyi DSS-3",
      "reaction_count": 1362,
      "catalyzed_metabolite_count": 1464,
      "transported_metabolite_count": 154,
      "go_transport_metabolite_count": 83
    },
    {
      "organism_name": "Alteromonas macleodii EZ55",
      "reaction_count": 1316,
      "catalyzed_metabolite_count": 1424,
      "transported_metabolite_count": 147,
      "go_transport_metabolite_count": 101
    },
    ...
  ],
  "top_metabolic_capability_truncated": true,
  "top_annotation_capability": [
    {
      "preferred_name": "Alteromonas (MarRef v6)",
      "organism_name": "Alteromonas (MarRef v6)",
      "peptidase_gene_count": 148,
      "nonpeptidase_homolog_gene_count": 31,
      "interpro_gene_count": 3791,
      "ncbifam_gene_count": 1385
    },
    {
      "preferred_name": "Alteromonas macleodii AD45",
      "organism_name": "Alteromonas macleodii AD45",
      "peptidase_gene_count": 129,
      "nonpeptidase_homolog_gene_count": 32,
      "interpro_gene_count": 3543,
      "ncbifam_gene_count": 1615
    },
    {
      "preferred_name": "Shewanella sp. W3-18-1",
      "organism_name": "Shewanella sp. W3-18-1",
      "peptidase_gene_count": 128,
      "nonpeptidase_homolog_gene_count": 23,
      "interpro_gene_count": 3698,
      "ncbifam_gene_count": 1859
    },
    ...
  ],
  "top_annotation_capability_truncated": true,
  "by_measurement_capability": {"has_metabolomics": 5, "no_metabolomics": 123},
  "by_assembly_level": [
    {"assembly_level": "complete_genome", "count": 71},
    {"assembly_level": "contig", "count": 31},
    {"assembly_level": "scaffold", "count": 11},
    ...
  ],
  "by_assembly_status": [
    {"assembly_status": "current", "count": 107},
    {"assembly_status": "suppressed", "count": 10},
    {"assembly_status": "previous", "count": 1}
  ],
  "returned": 0,
  "offset": 0,
  "truncated": true,
  "not_found": [],
  "warnings": [],
  "results": []
}
```

### Example 3: Closed genomes only (before a presence / absence comparison)

```example-call
list_organisms(assembly_levels=["complete_genome"])
```

```example-response
{
  "total_entries": 128,
  "total_matching": 71,
  "by_cluster_type": [
    {"cluster_type": "genomic_island", "count": 10},
    {"cluster_type": "time_course", "count": 3},
    {"cluster_type": "condition_comparison", "count": 2},
    ...
  ],
  "by_organism_type": [{"organism_type": "genome_strain", "count": 70}, {"organism_type": "reference_proteome_match", "count": 1}],
  "by_value_kind": [
    {"value_kind": "categorical", "count": 55},
    {"value_kind": "numeric", "count": 14},
    {"value_kind": "boolean", "count": 9}
  ],
  "by_metric_type": [
    {"metric_type": "sbp_nutrient_class", "count": 53},
    {"metric_type": "sbp_predicted_substrate", "count": 53},
    {"metric_type": "log2_mv_cell_enrichment", "count": 6},
    ...
  ],
  "by_metric_type_truncated": true,
  "by_compartment": [
    {"compartment": "whole_cell", "count": 59},
    {"compartment": "vesicle", "count": 9},
    {"compartment": "exoproteome", "count": 5}
  ],
  "top_metabolic_capability": [
    {
      "organism_name": "Pseudomonas putida KT2440",
      "reaction_count": 1434,
      "catalyzed_metabolite_count": 1489,
      "transported_metabolite_count": 279,
      "go_transport_metabolite_count": 147
    },
    {
      "organism_name": "Ruegeria pomeroyi DSS-3",
      "reaction_count": 1362,
      "catalyzed_metabolite_count": 1464,
      "transported_metabolite_count": 154,
      "go_transport_metabolite_count": 83
    },
    {
      "organism_name": "Alteromonas macleodii EZ55",
      "reaction_count": 1316,
      "catalyzed_metabolite_count": 1424,
      "transported_metabolite_count": 147,
      "go_transport_metabolite_count": 101
    },
    ...
  ],
  "top_metabolic_capability_truncated": true,
  "top_annotation_capability": [
    {
      "preferred_name": "Alteromonas macleodii AD45",
      "organism_name": "Alteromonas macleodii AD45",
      "peptidase_gene_count": 129,
      "nonpeptidase_homolog_gene_count": 32,
      "interpro_gene_count": 3543,
      "ncbifam_gene_count": 1615
    },
    {
      "preferred_name": "Shewanella sp. W3-18-1",
      "organism_name": "Shewanella sp. W3-18-1",
      "peptidase_gene_count": 128,
      "nonpeptidase_homolog_gene_count": 23,
      "interpro_gene_count": 3698,
      "ncbifam_gene_count": 1859
    },
    {
      "preferred_name": "Alteromonas macleodii 83-1",
      "organism_name": "Alteromonas macleodii 83-1",
      "peptidase_gene_count": 127,
      "nonpeptidase_homolog_gene_count": 33,
      "interpro_gene_count": 3658,
      "ncbifam_gene_count": 1661
    },
    ...
  ],
  "top_annotation_capability_truncated": true,
  "by_measurement_capability": {"has_metabolomics": 5, "no_metabolomics": 66},
  "by_assembly_level": [{"assembly_level": "complete_genome", "count": 71}],
  "by_assembly_status": [{"assembly_status": "current", "count": 65}, {"assembly_status": "suppressed", "count": 6}],
  "returned": 5,
  "offset": 0,
  "truncated": true,
  "not_found": [],
  "warnings": [],
  "results": [
    {
      "organism_name": "Alteromonas macleodii 83-1",
      "organism_type": "genome_strain",
      "genus": "Alteromonas",
      "species": "Alteromonas macleodii",
      "strain": "83-1",
      "clade": null,
      "ncbi_taxon_id": 28108,
      "gene_count": 4060,
      "publication_count": 2,
      "experiment_count": 6,
      "partner_experiment_count": 0,
      "treatment_types": ["carbon", "genomic_analysis", "growth_phase"],
      "background_factors": ["axenic"],
      "omics_types": ["BIOINFORMATIC", "PROTEOMICS", "RNASEQ"],
      "clustering_analysis_count": 0,
      "cluster_types": [],
      "growth_phases": ["exponential", "other:no_net_growth", "stationary"],
      "derived_metric_count": 5,
      "derived_metric_value_kinds": ["boolean", "numeric"],
      "compartments": ["whole_cell"],
      "reaction_count": 1243,
      "catalyzed_metabolite_count": 1337,
      "transported_metabolite_count": 151,
      "go_transport_metabolite_count": 96,
      "measured_metabolite_count": 0,
      "peptidase_gene_count": 127,
      "nonpeptidase_homolog_gene_count": 33,
      "interpro_gene_count": 3658,
      "ncbifam_gene_count": 1661,
      "complete_pathway_module_count": 83,
      "assembly_level": "complete_genome",
      "assembly_status": "current",
      "checkm_completeness": 99.16,
      "checkm_contamination": 0.75
    },
    {
      "organism_name": "Alteromonas macleodii AD45",
      "organism_type": "genome_strain",
      "genus": "Alteromonas",
      "species": "Alteromonas macleodii",
      "strain": "AD45",
      "clade": null,
      "ncbi_taxon_id": 1004787,
      "gene_count": 3929,
      "publication_count": 2,
      "experiment_count": 2,
      "partner_experiment_count": 0,
      "treatment_types": ["compartment", "genomic_analysis"],
      "background_factors": ["axenic", "darkness"],
      "omics_types": ["BIOINFORMATIC", "VESICLE_PROTEOMICS"],
      "clustering_analysis_count": 0,
      "cluster_types": [],
      "growth_phases": [],
      "derived_metric_count": 4,
      "derived_metric_value_kinds": ["boolean", "numeric"],
      "compartments": ["vesicle", "whole_cell"],
      "reaction_count": 1227,
      "catalyzed_metabolite_count": 1324,
      "transported_metabolite_count": 144,
      "go_transport_metabolite_count": 85,
      "measured_metabolite_count": 0,
      "peptidase_gene_count": 129,
      "nonpeptidase_homolog_gene_count": 32,
      "interpro_gene_count": 3543,
      "ncbifam_gene_count": 1615,
      "complete_pathway_module_count": 81,
      "assembly_level": "complete_genome",
      "assembly_status": "current",
      "checkm_completeness": 99.31,
      "checkm_contamination": 0.17
    },
    {
      "organism_name": "Alteromonas macleodii ATCC27126",
      "organism_type": "genome_strain",
      "genus": "Alteromonas",
      "species": "Alteromonas macleodii",
      "strain": "ATCC27126",
      "clade": null,
      "ncbi_taxon_id": 529120,
      "gene_count": 3834,
      "publication_count": 3,
      "experiment_count": 5,
      "partner_experiment_count": 0,
      "treatment_types": ["carbon", "compartment", "genomic_analysis", ...],
      "background_factors": ["axenic", "darkness"],
      "omics_types": ["BIOINFORMATIC", "RNASEQ", "VESICLE_PROTEOMICS"],
      "clustering_analysis_count": 0,
      "cluster_types": [],
      "growth_phases": ["nutrient_limited"],
      "derived_metric_count": 6,
      "derived_metric_value_kinds": ["boolean", "categorical", "numeric"],
      "compartments": ["vesicle", "whole_cell"],
      "reaction_count": 1219,
      "catalyzed_metabolite_count": 1305,
      "transported_metabolite_count": 153,
      "go_transport_metabolite_count": 89,
      "measured_metabolite_count": 0,
      "peptidase_gene_count": 125,
      "nonpeptidase_homolog_gene_count": 37,
      "interpro_gene_count": 3494,
      "ncbifam_gene_count": 1604,
      "complete_pathway_module_count": 82,
      "assembly_level": "complete_genome",
      "assembly_status": "current",
      "checkm_completeness": 97.75,
      "checkm_contamination": 1.78
    },
    ...
  ]
}
```

### Example 4: Assembly-quality breakdown across all organisms

```example-call
list_organisms(summary=True)
```

*Same call as the capability-rankings example above: read `by_assembly_level` and `by_assembly_status`. Organisms without an assembly (treatment taxa) are not counted, so each rollup sums to less than `total_matching`.*

### Example 5: Compare a few named organisms' annotation coverage

```example-call
list_organisms(organism_names=["Prochlorococcus MED4", "Alteromonas macleodii MIT1002"])
```

```example-response
{
  "total_entries": 128,
  "total_matching": 2,
  "by_cluster_type": [
    {"cluster_type": "decay_pattern", "count": 1},
    {"cluster_type": "diel", "count": 1},
    {"cluster_type": "genomic_island", "count": 1},
    ...
  ],
  "by_organism_type": [{"organism_type": "genome_strain", "count": 2}],
  "by_value_kind": [
    {"value_kind": "boolean", "count": 2},
    {"value_kind": "numeric", "count": 2},
    {"value_kind": "categorical", "count": 1}
  ],
  "by_metric_type": [
    {"metric_type": "antisense_tss_count", "count": 1},
    {"metric_type": "damping_ratio", "count": 1},
    {"metric_type": "diel_amplitude_protein_log2", "count": 1},
    ...
  ],
  "by_metric_type_truncated": true,
  "by_compartment": [{"compartment": "vesicle", "count": 2}, {"compartment": "whole_cell", "count": 2}],
  "top_metabolic_capability": [
    {
      "organism_name": "Alteromonas macleodii MIT1002",
      "reaction_count": 1256,
      "catalyzed_metabolite_count": 1350,
      "transported_metabolite_count": 142,
      "go_transport_metabolite_count": 91
    },
    {
      "organism_name": "Prochlorococcus MED4",
      "reaction_count": 915,
      "catalyzed_metabolite_count": 1037,
      "transported_metabolite_count": 39,
      "go_transport_metabolite_count": 46
    }
  ],
  "...": "3 empty fields omitted (top_metabolic_capability_truncated, top_annotation_capability_truncated, warnings)",
  "top_annotation_capability": [
    {
      "preferred_name": "Alteromonas macleodii MIT1002",
      "organism_name": "Alteromonas macleodii MIT1002",
      "peptidase_gene_count": 120,
      "nonpeptidase_homolog_gene_count": 32,
      "interpro_gene_count": 3636,
      "ncbifam_gene_count": 1704
    },
    {
      "preferred_name": "Prochlorococcus MED4",
      "organism_name": "Prochlorococcus MED4",
      "peptidase_gene_count": 50,
      "nonpeptidase_homolog_gene_count": 8,
      "interpro_gene_count": 1581,
      "ncbifam_gene_count": 745
    }
  ],
  "by_measurement_capability": {"has_metabolomics": 0, "no_metabolomics": 2},
  "by_assembly_level": [{"assembly_level": "complete_genome", "count": 2}],
  "by_assembly_status": [{"assembly_status": "current", "count": 2}],
  "returned": 2,
  "offset": 0,
  "truncated": false,
  "not_found": [],
  "results": [
    {
      "organism_name": "Alteromonas macleodii MIT1002",
      "organism_type": "genome_strain",
      "genus": "Alteromonas",
      "species": "Alteromonas macleodii",
      "strain": "MIT1002",
      "clade": null,
      "ncbi_taxon_id": 28108,
      "gene_count": 4028,
      "publication_count": 5,
      "experiment_count": 6,
      "partner_experiment_count": 3,
      "treatment_types": ["compartment", "darkness", "genomic_analysis", ...],
      "background_factors": ["axenic", "coculture", "darkness", ...],
      "omics_types": ["BIOINFORMATIC", "RNASEQ", "VESICLE_PROTEOMICS"],
      "clustering_analysis_count": 0,
      "cluster_types": [],
      "growth_phases": ["darkness", "diel", "unknown"],
      "derived_metric_count": 6,
      "derived_metric_value_kinds": ["boolean", "numeric"],
      "compartments": ["vesicle", "whole_cell"],
      "reaction_count": 1256,
      "catalyzed_metabolite_count": 1350,
      "transported_metabolite_count": 142,
      "go_transport_metabolite_count": 91,
      "measured_metabolite_count": 0,
      "peptidase_gene_count": 120,
      "nonpeptidase_homolog_gene_count": 32,
      "interpro_gene_count": 3636,
      "ncbifam_gene_count": 1704,
      "complete_pathway_module_count": 85,
      "assembly_level": "complete_genome",
      "assembly_status": "current",
      "checkm_completeness": 98.87,
      "checkm_contamination": 1.45
    },
    {
      "organism_name": "Prochlorococcus MED4",
      "organism_type": "genome_strain",
      "genus": "Prochlorococcus",
      "species": "Prochlorococcus marinus",
      "strain": "MED4",
      "clade": "HLI",
      "ncbi_taxon_id": 59919,
      "gene_count": 1973,
      "publication_count": 21,
      "experiment_count": 45,
      "partner_experiment_count": 11,
      "treatment_types": ["carbon", "coculture", "compartment", ...],
      "background_factors": ["axenic", "chemical", "coculture", ...],
      "omics_types": ["BIOINFORMATIC", "MICROARRAY", "PAIRED_RNASEQ_PROTEOME", ...],
      "clustering_analysis_count": 6,
      "cluster_types": ["genomic_island", "decay_pattern", "diel", ...],
      "growth_phases": ["acclimated_steady_state", "acute_stress", "darkness", ...],
      "derived_metric_count": 28,
      "derived_metric_value_kinds": ["boolean", "categorical", "numeric"],
      "compartments": ["vesicle", "whole_cell"],
      "reaction_count": 915,
      "catalyzed_metabolite_count": 1037,
      "transported_metabolite_count": 39,
      "go_transport_metabolite_count": 46,
      "measured_metabolite_count": 0,
      "peptidase_gene_count": 50,
      "nonpeptidase_homolog_gene_count": 8,
      "interpro_gene_count": 1581,
      "ncbifam_gene_count": 745,
      "complete_pathway_module_count": 51,
      "assembly_level": "complete_genome",
      "assembly_status": "current",
      "checkm_completeness": 99.45,
      "checkm_contamination": 0.0
    }
  ]
}
```

### Example 6: Full taxonomy

```example-call
list_organisms(verbose=True)
```

### Example 7: Look up specific organisms by name

```example-call
list_organisms(organism_names=["Prochlorococcus MED4", "Prochlorococcus MIT9301", "Bogus organism"])
```

```example-response
{
  "total_entries": 128,
  "total_matching": 2,
  "by_cluster_type": [
    {"cluster_type": "genomic_island", "count": 2},
    {"cluster_type": "condition_comparison", "count": 1},
    {"cluster_type": "decay_pattern", "count": 1},
    ...
  ],
  "by_organism_type": [{"organism_type": "genome_strain", "count": 2}],
  "by_value_kind": [
    {"value_kind": "categorical", "count": 2},
    {"value_kind": "boolean", "count": 1},
    {"value_kind": "numeric", "count": 1}
  ],
  "by_metric_type": [
    {"metric_type": "sbp_nutrient_class", "count": 2},
    {"metric_type": "sbp_predicted_substrate", "count": 2},
    {"metric_type": "antisense_tss_count", "count": 1},
    ...
  ],
  "by_metric_type_truncated": true,
  "by_compartment": [{"compartment": "whole_cell", "count": 2}, {"compartment": "vesicle", "count": 1}],
  "top_metabolic_capability": [
    {
      "organism_name": "Prochlorococcus MIT9301",
      "reaction_count": 917,
      "catalyzed_metabolite_count": 1050,
      "transported_metabolite_count": 36,
      "go_transport_metabolite_count": 46
    },
    {
      "organism_name": "Prochlorococcus MED4",
      "reaction_count": 915,
      "catalyzed_metabolite_count": 1037,
      "transported_metabolite_count": 39,
      "go_transport_metabolite_count": 46
    }
  ],
  "...": "3 empty fields omitted (top_metabolic_capability_truncated, top_annotation_capability_truncated, warnings)",
  "top_annotation_capability": [
    {
      "preferred_name": "Prochlorococcus MED4",
      "organism_name": "Prochlorococcus MED4",
      "peptidase_gene_count": 50,
      "nonpeptidase_homolog_gene_count": 8,
      "interpro_gene_count": 1581,
      "ncbifam_gene_count": 745
    },
    {
      "preferred_name": "Prochlorococcus MIT9301",
      "organism_name": "Prochlorococcus MIT9301",
      "peptidase_gene_count": 49,
      "nonpeptidase_homolog_gene_count": 10,
      "interpro_gene_count": 1572,
      "ncbifam_gene_count": 776
    }
  ],
  "by_measurement_capability": {"has_metabolomics": 1, "no_metabolomics": 1},
  "by_assembly_level": [{"assembly_level": "complete_genome", "count": 2}],
  "by_assembly_status": [{"assembly_status": "current", "count": 2}],
  "returned": 2,
  "offset": 0,
  "truncated": false,
  "not_found": ["Bogus organism"],
  "results": [
    {
      "organism_name": "Prochlorococcus MED4",
      "organism_type": "genome_strain",
      "genus": "Prochlorococcus",
      "species": "Prochlorococcus marinus",
      "strain": "MED4",
      "clade": "HLI",
      "ncbi_taxon_id": 59919,
      "gene_count": 1973,
      "publication_count": 21,
      "experiment_count": 45,
      "partner_experiment_count": 11,
      "treatment_types": ["carbon", "coculture", "compartment", ...],
      "background_factors": ["axenic", "chemical", "coculture", ...],
      "omics_types": ["BIOINFORMATIC", "MICROARRAY", "PAIRED_RNASEQ_PROTEOME", ...],
      "clustering_analysis_count": 6,
      "cluster_types": ["genomic_island", "decay_pattern", "diel", ...],
      "growth_phases": ["acclimated_steady_state", "acute_stress", "darkness", ...],
      "derived_metric_count": 28,
      "derived_metric_value_kinds": ["boolean", "categorical", "numeric"],
      "compartments": ["vesicle", "whole_cell"],
      "reaction_count": 915,
      "catalyzed_metabolite_count": 1037,
      "transported_metabolite_count": 39,
      "go_transport_metabolite_count": 46,
      "measured_metabolite_count": 0,
      "peptidase_gene_count": 50,
      "nonpeptidase_homolog_gene_count": 8,
      "interpro_gene_count": 1581,
      "ncbifam_gene_count": 745,
      "complete_pathway_module_count": 51,
      "assembly_level": "complete_genome",
      "assembly_status": "current",
      "checkm_completeness": 99.45,
      "checkm_contamination": 0.0
    },
    {
      "organism_name": "Prochlorococcus MIT9301",
      "organism_type": "genome_strain",
      "genus": "Prochlorococcus",
      "species": "Prochlorococcus marinus",
      "strain": "MIT9301",
      "clade": "HLII",
      "ncbi_taxon_id": 167546,
      "gene_count": 1926,
      "publication_count": 4,
      "experiment_count": 5,
      "partner_experiment_count": 0,
      "treatment_types": ["genomic_analysis", "lifestyle", "phosphorus", ...],
      "background_factors": ["axenic", "diel", "light"],
      "omics_types": ["BIOINFORMATIC", "METABOLOMICS", "RNASEQ"],
      "clustering_analysis_count": 2,
      "cluster_types": ["genomic_island", "condition_comparison"],
      "growth_phases": ["exponential"],
      "derived_metric_count": 2,
      "derived_metric_value_kinds": ["categorical"],
      "compartments": ["whole_cell"],
      "reaction_count": 917,
      "catalyzed_metabolite_count": 1050,
      "transported_metabolite_count": 36,
      "go_transport_metabolite_count": 46,
      "measured_metabolite_count": 96,
      "peptidase_gene_count": 49,
      "nonpeptidase_homolog_gene_count": 10,
      "interpro_gene_count": 1572,
      "ncbifam_gene_count": 776,
      "complete_pathway_module_count": 52,
      "assembly_level": "complete_genome",
      "assembly_status": "current",
      "checkm_completeness": 100.0,
      "checkm_contamination": 0.08
    }
  ]
}
```

### Example 8: Chaining to genes and publications

```
Step 1: list_organisms()
        → discover available organisms and data coverage

Step 2: genes_by_function(search_text="photosystem", organism="MED4")
        → search genes within a specific organism

Step 3: list_publications(organism="MED4")
        → find publications studying that organism
```

### Example 9: Find organisms with vesicle-fraction DM evidence

```example-call
list_organisms(compartment="vesicle")
```

```example-response
{
  "total_entries": 128,
  "total_matching": 9,
  "by_cluster_type": [
    {"cluster_type": "genomic_island", "count": 3},
    {"cluster_type": "time_course", "count": 2},
    {"cluster_type": "decay_pattern", "count": 1},
    ...
  ],
  "by_organism_type": [{"organism_type": "genome_strain", "count": 9}],
  "by_value_kind": [
    {"value_kind": "numeric", "count": 9},
    {"value_kind": "boolean", "count": 6},
    {"value_kind": "categorical", "count": 4}
  ],
  "by_metric_type": [
    {"metric_type": "log2_mv_cell_enrichment", "count": 6},
    {"metric_type": "prop_abund_cells_percent", "count": 6},
    {"metric_type": "prop_abund_mvs_percent", "count": 6},
    ...
  ],
  "by_metric_type_truncated": true,
  "by_compartment": [{"compartment": "vesicle", "count": 9}, {"compartment": "whole_cell", "count": 7}],
  "top_metabolic_capability": [
    {
      "organism_name": "Alteromonas macleodii MIT1002",
      "reaction_count": 1256,
      "catalyzed_metabolite_count": 1350,
      "transported_metabolite_count": 142,
      "go_transport_metabolite_count": 91
    },
    {
      "organism_name": "Alteromonas macleodii BGP6",
      "reaction_count": 1243,
      "catalyzed_metabolite_count": 1337,
      "transported_metabolite_count": 151,
      "go_transport_metabolite_count": 96
    },
    {
      "organism_name": "Alteromonas macleodii HOT1A3",
      "reaction_count": 1234,
      "catalyzed_metabolite_count": 1332,
      "transported_metabolite_count": 142,
      "go_transport_metabolite_count": 88
    },
    ...
  ],
  "...": "3 empty fields omitted (top_metabolic_capability_truncated, top_annotation_capability_truncated, warnings)",
  "top_annotation_capability": [
    {
      "preferred_name": "Alteromonas macleodii AD45",
      "organism_name": "Alteromonas macleodii AD45",
      "peptidase_gene_count": 129,
      "nonpeptidase_homolog_gene_count": 32,
      "interpro_gene_count": 3543,
      "ncbifam_gene_count": 1615
    },
    {
      "preferred_name": "Alteromonas macleodii BGP6",
      "organism_name": "Alteromonas macleodii BGP6",
      "peptidase_gene_count": 127,
      "nonpeptidase_homolog_gene_count": 33,
      "interpro_gene_count": 3661,
      "ncbifam_gene_count": 1661
    },
    {
      "preferred_name": "Alteromonas macleodii ATCC27126",
      "organism_name": "Alteromonas macleodii ATCC27126",
      "peptidase_gene_count": 125,
      "nonpeptidase_homolog_gene_count": 37,
      "interpro_gene_count": 3494,
      "ncbifam_gene_count": 1604
    },
    ...
  ],
  "by_measurement_capability": {"has_metabolomics": 2, "no_metabolomics": 7},
  "by_assembly_level": [{"assembly_level": "complete_genome", "count": 9}],
  "by_assembly_status": [{"assembly_status": "current", "count": 8}, {"assembly_status": "suppressed", "count": 1}],
  "returned": 5,
  "offset": 0,
  "truncated": true,
  "not_found": [],
  "results": [
    {
      "organism_name": "Alteromonas macleodii AD45",
      "organism_type": "genome_strain",
      "genus": "Alteromonas",
      "species": "Alteromonas macleodii",
      "strain": "AD45",
      "clade": null,
      "ncbi_taxon_id": 1004787,
      "gene_count": 3929,
      "publication_count": 2,
      "experiment_count": 2,
      "partner_experiment_count": 0,
      "treatment_types": ["compartment", "genomic_analysis"],
      "background_factors": ["axenic", "darkness"],
      "omics_types": ["BIOINFORMATIC", "VESICLE_PROTEOMICS"],
      "clustering_analysis_count": 0,
      "cluster_types": [],
      "growth_phases": [],
      "derived_metric_count": 4,
      "derived_metric_value_kinds": ["boolean", "numeric"],
      "compartments": ["vesicle", "whole_cell"],
      "reaction_count": 1227,
      "catalyzed_metabolite_count": 1324,
      "transported_metabolite_count": 144,
      "go_transport_metabolite_count": 85,
      "measured_metabolite_count": 0,
      "peptidase_gene_count": 129,
      "nonpeptidase_homolog_gene_count": 32,
      "interpro_gene_count": 3543,
      "ncbifam_gene_count": 1615,
      "complete_pathway_module_count": 81,
      "assembly_level": "complete_genome",
      "assembly_status": "current",
      "checkm_completeness": 99.31,
      "checkm_contamination": 0.17
    },
    {
      "organism_name": "Alteromonas macleodii ATCC27126",
      "organism_type": "genome_strain",
      "genus": "Alteromonas",
      "species": "Alteromonas macleodii",
      "strain": "ATCC27126",
      "clade": null,
      "ncbi_taxon_id": 529120,
      "gene_count": 3834,
      "publication_count": 3,
      "experiment_count": 5,
      "partner_experiment_count": 0,
      "treatment_types": ["carbon", "compartment", "genomic_analysis", ...],
      "background_factors": ["axenic", "darkness"],
      "omics_types": ["BIOINFORMATIC", "RNASEQ", "VESICLE_PROTEOMICS"],
      "clustering_analysis_count": 0,
      "cluster_types": [],
      "growth_phases": ["nutrient_limited"],
      "derived_metric_count": 6,
      "derived_metric_value_kinds": ["boolean", "categorical", "numeric"],
      "compartments": ["vesicle", "whole_cell"],
      "reaction_count": 1219,
      "catalyzed_metabolite_count": 1305,
      "transported_metabolite_count": 153,
      "go_transport_metabolite_count": 89,
      "measured_metabolite_count": 0,
      "peptidase_gene_count": 125,
      "nonpeptidase_homolog_gene_count": 37,
      "interpro_gene_count": 3494,
      "ncbifam_gene_count": 1604,
      "complete_pathway_module_count": 82,
      "assembly_level": "complete_genome",
      "assembly_status": "current",
      "checkm_completeness": 97.75,
      "checkm_contamination": 1.78
    },
    {
      "organism_name": "Alteromonas macleodii BGP6",
      "organism_type": "genome_strain",
      "genus": "Alteromonas",
      "species": "Alteromonas macleodii",
      "strain": "BGP6",
      "clade": null,
      "ncbi_taxon_id": 28108,
      "gene_count": 4063,
      "publication_count": 1,
      "experiment_count": 1,
      "partner_experiment_count": 0,
      "treatment_types": ["compartment"],
      "background_factors": ["axenic", "darkness"],
      "omics_types": ["VESICLE_PROTEOMICS"],
      "clustering_analysis_count": 0,
      "cluster_types": [],
      "growth_phases": [],
      "derived_metric_count": 3,
      "derived_metric_value_kinds": ["numeric"],
      "compartments": ["vesicle"],
      "reaction_count": 1243,
      "catalyzed_metabolite_count": 1337,
      "transported_metabolite_count": 151,
      "go_transport_metabolite_count": 96,
      "measured_metabolite_count": 0,
      "peptidase_gene_count": 127,
      "nonpeptidase_homolog_gene_count": 33,
      "interpro_gene_count": 3661,
      "ncbifam_gene_count": 1661,
      "complete_pathway_module_count": 83,
      "assembly_level": "complete_genome",
      "assembly_status": "current",
      "checkm_completeness": 99.16,
      "checkm_contamination": 0.74
    },
    ...
  ]
}
```

### Example 10: Identify chemistry-rich organisms (capability ranking)

```example-call
list_organisms(summary=True)
```

*Same call as the capability-rankings example above: read `top_metabolic_capability` (sorted by catalyzed_metabolite_count; transported counts carried as columns).*

### Example 11: Survey measurement coverage across organisms

```example-call
list_organisms(summary=True)
```

*Same call as the capability-rankings example above: read the `by_measurement_capability` rollup ({has_metabolomics, no_metabolomics}).*

### Example 12: GO-route reach per organism

```example-call
list_organisms(organism_names=["Prochlorococcus MED4", "Pseudomonas putida KT2440"])
```

*`go_transport_metabolite_count` = metabolites reached by the organism's genes through direct GO transport terms (the same set as `list_metabolites` `go_transport_organism_names`). It rides along in `top_metabolic_capability`, which still ranks by `catalyzed_metabolite_count`.*

```example-response
{
  "total_entries": 128,
  "total_matching": 2,
  "by_cluster_type": [
    {"cluster_type": "decay_pattern", "count": 1},
    {"cluster_type": "diel", "count": 1},
    {"cluster_type": "genomic_island", "count": 1},
    ...
  ],
  "by_organism_type": [{"organism_type": "genome_strain", "count": 2}],
  "by_value_kind": [
    {"value_kind": "boolean", "count": 1},
    {"value_kind": "categorical", "count": 1},
    {"value_kind": "numeric", "count": 1}
  ],
  "by_metric_type": [
    {"metric_type": "antisense_tss_count", "count": 1},
    {"metric_type": "damping_ratio", "count": 1},
    {"metric_type": "diel_amplitude_protein_log2", "count": 1},
    ...
  ],
  "by_metric_type_truncated": true,
  "by_compartment": [{"compartment": "vesicle", "count": 1}, {"compartment": "whole_cell", "count": 1}],
  "top_metabolic_capability": [
    {
      "organism_name": "Pseudomonas putida KT2440",
      "reaction_count": 1434,
      "catalyzed_metabolite_count": 1489,
      "transported_metabolite_count": 279,
      "go_transport_metabolite_count": 147
    },
    {
      "organism_name": "Prochlorococcus MED4",
      "reaction_count": 915,
      "catalyzed_metabolite_count": 1037,
      "transported_metabolite_count": 39,
      "go_transport_metabolite_count": 46
    }
  ],
  "...": "3 empty fields omitted (top_metabolic_capability_truncated, top_annotation_capability_truncated, warnings)",
  "top_annotation_capability": [
    {
      "preferred_name": "Pseudomonas putida KT2440",
      "organism_name": "Pseudomonas putida KT2440",
      "peptidase_gene_count": 125,
      "nonpeptidase_homolog_gene_count": 43,
      "interpro_gene_count": 5047,
      "ncbifam_gene_count": 2290
    },
    {
      "preferred_name": "Prochlorococcus MED4",
      "organism_name": "Prochlorococcus MED4",
      "peptidase_gene_count": 50,
      "nonpeptidase_homolog_gene_count": 8,
      "interpro_gene_count": 1581,
      "ncbifam_gene_count": 745
    }
  ],
  "by_measurement_capability": {"has_metabolomics": 0, "no_metabolomics": 2},
  "by_assembly_level": [{"assembly_level": "complete_genome", "count": 2}],
  "by_assembly_status": [{"assembly_status": "current", "count": 2}],
  "returned": 2,
  "offset": 0,
  "truncated": false,
  "not_found": [],
  "results": [
    {
      "organism_name": "Prochlorococcus MED4",
      "organism_type": "genome_strain",
      "genus": "Prochlorococcus",
      "species": "Prochlorococcus marinus",
      "strain": "MED4",
      "clade": "HLI",
      "ncbi_taxon_id": 59919,
      "gene_count": 1973,
      "publication_count": 21,
      "experiment_count": 45,
      "partner_experiment_count": 11,
      "treatment_types": ["carbon", "coculture", "compartment", ...],
      "background_factors": ["axenic", "chemical", "coculture", ...],
      "omics_types": ["BIOINFORMATIC", "MICROARRAY", "PAIRED_RNASEQ_PROTEOME", ...],
      "clustering_analysis_count": 6,
      "cluster_types": ["genomic_island", "decay_pattern", "diel", ...],
      "growth_phases": ["acclimated_steady_state", "acute_stress", "darkness", ...],
      "derived_metric_count": 28,
      "derived_metric_value_kinds": ["boolean", "categorical", "numeric"],
      "compartments": ["vesicle", "whole_cell"],
      "reaction_count": 915,
      "catalyzed_metabolite_count": 1037,
      "transported_metabolite_count": 39,
      "go_transport_metabolite_count": 46,
      "measured_metabolite_count": 0,
      "peptidase_gene_count": 50,
      "nonpeptidase_homolog_gene_count": 8,
      "interpro_gene_count": 1581,
      "ncbifam_gene_count": 745,
      "complete_pathway_module_count": 51,
      "assembly_level": "complete_genome",
      "assembly_status": "current",
      "checkm_completeness": 99.45,
      "checkm_contamination": 0.0
    },
    {
      "organism_name": "Pseudomonas putida KT2440",
      "organism_type": "genome_strain",
      "genus": "Pseudomonas",
      "species": "Pseudomonas putida",
      "strain": "KT2440",
      "clade": null,
      "ncbi_taxon_id": 160488,
      "gene_count": 5487,
      "publication_count": 1,
      "experiment_count": 2,
      "partner_experiment_count": 2,
      "treatment_types": ["coculture"],
      "background_factors": ["light"],
      "omics_types": ["PROTEOMICS", "RNASEQ"],
      "clustering_analysis_count": 0,
      "cluster_types": [],
      "growth_phases": ["exponential"],
      "derived_metric_count": 0,
      "derived_metric_value_kinds": [],
      "compartments": [],
      "reaction_count": 1434,
      "catalyzed_metabolite_count": 1489,
      "transported_metabolite_count": 279,
      "go_transport_metabolite_count": 147,
      "measured_metabolite_count": 0,
      "peptidase_gene_count": 125,
      "nonpeptidase_homolog_gene_count": 43,
      "interpro_gene_count": 5047,
      "ncbifam_gene_count": 2290,
      "complete_pathway_module_count": 95,
      "assembly_level": "complete_genome",
      "assembly_status": "current",
      "checkm_completeness": 99.65,
      "checkm_contamination": 0.14
    }
  ]
}
```

## Chaining patterns

```
list_organisms → genes_by_function
list_organisms → list_publications
list_organisms → resolve_gene
list_organisms → genes_by_ontology
list_organisms → list_clustering_analyses(organism=...)
list_organisms(compartment=...) → use derived_metric_value_kinds per result row to route to genes_by_{boolean,numeric,categorical}_metric (docs://analysis/derived_metrics)
list_organisms (per-row catalyzed_metabolite_count > 0) → list_metabolites(organism_names=[organism_name]) for chemistry drill-down
list_organisms(summary=True) → top_annotation_capability → genes_by_ontology(ontology='merops', organism=..., call_class=['peptidase']) for the peptidase genes behind peptidase_gene_count
list_organisms → per-row interpro_gene_count / ncbifam_gene_count → ontology_landscape(organism=..., ontology=['interpro', 'ncbifam']) before enrichment on a domain ontology
list_organisms (per-row measured_metabolite_count > 0) → list_metabolite_assays(organism=...) for the metabolomics measurement layer
list_organisms → list_experiments(organism=...) to scope experiments to the chosen organism
list_organisms (per-row partner_experiment_count > 0) → list_experiments(coculture_partner=organism_name) for the experiments in which this organism is the coculture partner
list_organisms(assembly_levels=['complete_genome']) → organism names → genes_by_ontology(organism=[...], summary=True) / kegg_module_completeness(organism=...) / genes_by_homolog_group(organisms=[...]) for presence / absence restricted to closed genomes
list_organisms (per-row complete_pathway_module_count) → kegg_module_completeness(organism=..., status=['complete']) for the modules behind the count, and the near-misses with `status=['one_step_missing']`
```

## Common mistakes

- `experiment_count` counts only experiments that profile this organism. experiment_count=0 on a treatment taxon (e.g. a phage or a coculture helper) does not mean it is absent from the experimental data — experiments where it is the coculture partner (either `coculture_role`) are counted in `partner_experiment_count` and listed via list_experiments(coculture_partner=organism_name). The two counts are disjoint; a profiled strain can carry both.

- `catalyzed_metabolite_count` counts catalysis capability only — distinct metabolites reachable through Gene → Reaction → Metabolite. Transport reach is the separate `transported_metabolite_count` (distinct metabolites curated on the TC systems the organism's genes point at directly, `tcdb_gate='direct'`; family-level calls and weak hits do not count). Measurement-side coverage is `measured_metabolite_count`. catalyzed_metabolite_count=0 means no catalysis path in this organism, not that chemistry is absent from the KG.

- `go_transport_metabolite_count` counts metabolites reached through direct GO transport terms (chemical roles and is_a-inherited targets excluded). It is a separate route from `transported_metabolite_count` (TCDB); the two overlap and do not add up to a total transport reach.

- `complete_pathway_module_count` counts KEGG pathway modules with every step covered by an annotated gene (signature modules are not counted). It is a capability-presence count, not proof the routes run; per-module status and missing KOs come from kegg_module_completeness.

- gene_count and publication_count are counts of data in the KG, not biological totals.

- Organisms with gene_count=0 are the organism_type='treatment' taxa (non-genomic coculture partners / phage; some genus-level like 'Alteromonas', most strain-level).

- reference_database and reference_proteome are sparse — only present on reference_proteome_match organisms, absent from others.

- organism_type values: 'genome_strain' (real genome assembly), 'treatment' (non-genomic coculture partners), 'reference_proteome_match' (identified via reference database matching).

- top_metabolic_capability is sorted by catalyzed_metabolite_count descending (transported_metabolite_count is carried as a column, not a sort key); organisms with zero chemistry are excluded. It is capped to the first 10 on every call, summary=True included (top_metabolic_capability_truncated=true when capped); every organism's counts are on its row. Use it to identify chemistry-rich organisms before drilling in via list_metabolites(organism_names=[...]).

- by_measurement_capability is a binary rollup ({has_metabolomics, no_metabolomics}) — tool-specific shape that deviates from the list[{key,count}] frequency rollups elsewhere. See docs://guide/conventions for the standard envelope shape.

- The four annotation-coverage counts (`peptidase_gene_count`, `nonpeptidase_homolog_gene_count`, `interpro_gene_count`, `ncbifam_gene_count`) are distinct-gene counts per organism, zero-filled (never null). A gene carrying both a `peptidase` and a `nonpeptidase_homolog` MEROPS call counts once in each. They measure coverage, not annotation quality, and scale with genome size — rank Prochlorococcus strains against each other, not against a 4,000-gene heterotroph.

- `top_annotation_capability` ranks the matched set by `peptidase_gene_count` descending, then `preferred_name`; the other three counts are carried as columns, not sort keys. All-zero rows are excluded from the ranking but still appear in `results`. The ranking is capped to the first 10 on every call, `summary=True` included (`top_annotation_capability_truncated=true` when capped); every organism's four counts are on its row. There is no min-count filter — read the ranking, then drill in with genes_by_ontology(ontology='merops', call_class=['peptidase'], organism=...).

- `organism_names=` uses the same case-insensitive name match on preferred_name + name_synonyms as every other tool's organism param (exact first, then whole words, then partial; 'MED4' works, 'PAC1' does not also return EQPAC1); unknown names land in `not_found`.

- `compartment` keeps organisms with at least one experiment in that compartment — it is not a per-organism property.

- Judge a gene's absence by `assembly_level`, not `checkm_completeness`. Only a `complete_genome` assembly is closed; on `chromosome` / `scaffold` / `contig` assemblies a missing gene may sit in a gap. CheckM under-scores streamlined genomes — Cyanobium NS01 is a closed genome at 87.3% completeness — so a low score does not mean genes are missing. Restrict presence / absence comparisons with `assembly_levels=['complete_genome']`.

- `checkm_contamination` is a mixed-culture warning (Synechococcus WH5701 scores 6.66%): extra genes on such a strain may come from a contaminant. 0.0 is a true zero (NCBI omits the field when it is zero).

- `assembly_status='suppressed'` means RefSeq withdrew the assembly record (the reason is in verbose `assembly_suppression_reason`). The genes stay valid KG content — keep the strain.

- On organism_type='reference_proteome_match' organisms the assembly and CheckM fields describe the reference assembly the proteome match used, not the environmental sample.

- Treatment taxa have no assembly: the assembly fields are absent from their rows and they never match `assembly_levels`.

## Package import equivalent

```python
from multiomics_explorer import list_organisms

result = list_organisms()
# returns dict with keys: total_entries, total_matching, by_cluster_type, by_organism_type, by_value_kind, by_metric_type, by_metric_type_truncated, by_compartment, top_metabolic_capability, top_metabolic_capability_truncated, top_annotation_capability, top_annotation_capability_truncated, by_measurement_capability, by_assembly_level, by_assembly_status, returned, offset, truncated, not_found, warnings, results
```

Use package import for bulk data extraction in scripts.
Use MCP for reasoning and interactive exploration.
