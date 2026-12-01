"""list_organisms assembly quality against the live KG.

Spec: docs/tool-specs/list-organisms-assembly-quality.md. Counts pinned on
KG 0.1.0-alpha.10 (2026-12-01):
  MATCH (o:OrganismTaxon) RETURN o.assembly_level, count(*)
    -> complete_genome 71, contig 31, scaffold 11, chromosome 5, null 10
  MATCH (o:OrganismTaxon {preferred_name:'Prochlorococcus MED4'})
    -> complete_genome / current / checkm 99.45 / contamination 0.0
Treatment taxa (gene_count 0) carry no assembly; P-SSP7 is the exemplar.
TODO(absorb): these are KG-state pins — re-check after a rebuild.
"""
import pytest

from multiomics_explorer.api import functions as api
from tests.integration.test_mcp_tools import tool_fns, _ctx_with_conn  # noqa: F401

_MED4 = "Prochlorococcus MED4"
_TREATMENT_TAXON = "Prochlorococcus phage P-SSP7"
_ASSEMBLY_KEYS = (
    "assembly_level", "assembly_status",
    "checkm_completeness", "checkm_contamination",
    "assembly_name", "assembly_release_date", "assembly_report_date",
    "assembly_suppression_reason", "assembly_current_accession",
    "genome_length", "contig_count", "contig_n50", "gc_percent",
    "checkm_marker_set", "checkm_marker_set_rank", "checkm_version",
)


@pytest.mark.kg
class TestListOrganismsAssemblyQualityKG:
    def test_complete_genome_filter_count(self, conn):
        out = api.list_organisms(assembly_levels=["complete_genome"], conn=conn)
        assert out["total_matching"] == 71
        assert len(out["results"]) == 71
        assert all(r["assembly_level"] == "complete_genome"
                   for r in out["results"])
        assert out["by_assembly_level"] == [
            {"assembly_level": "complete_genome", "count": 71}]

    def test_filter_and_summary_parity(self, conn):
        detail = api.list_organisms(
            assembly_levels=["complete_genome"], conn=conn)
        summ = api.list_organisms(
            assembly_levels=["complete_genome"], summary=True, conn=conn)
        assert summ["results"] == []
        assert summ["total_matching"] == detail["total_matching"] == 71
        assert summ["by_assembly_level"] == detail["by_assembly_level"]
        assert summ["by_assembly_status"] == detail["by_assembly_status"]

    def test_unfiltered_by_assembly_level(self, conn):
        out = api.list_organisms(summary=True, conn=conn)
        counts = {b["assembly_level"]: b["count"]
                  for b in out["by_assembly_level"]}
        assert counts == {"complete_genome": 71, "contig": 31,
                          "scaffold": 11, "chromosome": 5}
        # treatment taxa are not counted
        assert sum(counts.values()) < out["total_matching"]

    def test_unfiltered_by_assembly_status(self, conn):
        out = api.list_organisms(summary=True, conn=conn)
        counts = {b["assembly_status"]: b["count"]
                  for b in out["by_assembly_status"]}
        assert counts == {"current": 107, "suppressed": 10, "previous": 1}

    def test_med4_compact_row(self, conn):
        out = api.list_organisms(organism_names=[_MED4], conn=conn)
        row = next(r for r in out["results"] if r["organism_name"] == _MED4)
        assert row["assembly_level"] == "complete_genome"
        assert row["assembly_status"] == "current"
        assert row["checkm_completeness"] == pytest.approx(99.45)
        assert row["checkm_contamination"] == 0.0
        assert "genome_length" not in row  # verbose-only

    def test_assembly_without_checkm_keeps_assembly_keys(self, conn):
        # CB0101: superseded assembly version, no CheckM from NCBI.
        name = "Synechococcus CB0101"
        out = api.list_organisms(organism_names=[name], verbose=True, conn=conn)
        row = next(r for r in out["results"] if r["organism_name"] == name)
        assert row["assembly_status"] == "previous"
        assert row["assembly_current_accession"] == "GCF_000179235.2"
        assert "checkm_completeness" not in row
        assert "checkm_contamination" not in row

    def test_suppressed_assembly_row(self, conn):
        name = "Alteromonas macleodii BS11"
        out = api.list_organisms(organism_names=[name], verbose=True, conn=conn)
        row = next(r for r in out["results"] if r["organism_name"] == name)
        assert row["assembly_status"] == "suppressed"
        assert row["assembly_suppression_reason"] == "unverified source organism"

    def test_no_match_measurement_capability_is_zero(self, conn):
        out = api.list_organisms(assembly_levels=["nonexistent"], summary=True, conn=conn)
        assert out["total_matching"] == 0
        assert out["by_measurement_capability"] == {
            "has_metabolomics": 0, "no_metabolomics": 0}

    def test_empty_assembly_levels_is_no_filter(self, conn):
        out = api.list_organisms(assembly_levels=[], summary=True, conn=conn)
        assert out["total_matching"] == out["total_entries"]

    def test_med4_verbose_row(self, conn):
        out = api.list_organisms(organism_names=[_MED4], verbose=True, conn=conn)
        row = next(r for r in out["results"] if r["organism_name"] == _MED4)
        assert row["genome_length"] == 1657990
        assert row["contig_count"] == 1

    def test_treatment_taxon_row_has_no_assembly_keys(self, conn):
        out = api.list_organisms(
            organism_names=[_TREATMENT_TAXON], verbose=True, conn=conn)
        assert len(out["results"]) == 1
        row = out["results"][0]
        for k in _ASSEMBLY_KEYS:
            assert k not in row, k

    def test_nonexistent_level_empty_plus_warning(self, conn):
        out = api.list_organisms(assembly_levels=["nonexistent"], conn=conn)
        assert out["total_matching"] == 0
        assert out["results"] == []
        assert out["by_assembly_level"] == []
        assert any("'nonexistent'" in w and "assembly_level" in w
                   for w in out["warnings"]), out["warnings"]

    @pytest.mark.parametrize("filter_type, expected", [
        ("assembly_level", {"complete_genome", "chromosome", "scaffold",
                            "contig"}),
        ("assembly_status", {"current", "suppressed", "previous"}),
    ])
    def test_list_filter_values(self, conn, filter_type, expected):
        out = api.list_filter_values(filter_type=filter_type, conn=conn)
        assert {r["value"] for r in out["results"]} == expected
        assert all(r["applies_to"] == ["OrganismTaxon"] for r in out["results"])


@pytest.mark.kg
class TestListOrganismsAssemblyQualityMcpKG:
    @pytest.mark.asyncio
    async def test_nonexistent_level_via_mcp(self, tool_fns, conn):  # noqa: F811
        resp = await tool_fns["list_organisms"](
            _ctx_with_conn(conn), assembly_levels=["nonexistent"])
        assert resp.total_matching == 0
        assert resp.results == []
        assert resp.warnings

    @pytest.mark.asyncio
    async def test_treatment_taxon_wire_row_omits_assembly(self, tool_fns, conn):  # noqa: F811
        resp = await tool_fns["list_organisms"](
            _ctx_with_conn(conn), organism_names=[_TREATMENT_TAXON],
            verbose=True)
        row = resp.model_dump()["results"][0]
        for k in _ASSEMBLY_KEYS:
            assert k not in row, k

    @pytest.mark.asyncio
    async def test_med4_wire_row(self, tool_fns, conn):  # noqa: F811
        resp = await tool_fns["list_organisms"](
            _ctx_with_conn(conn), organism_names=[_MED4])
        row = next(r for r in resp.model_dump()["results"]
                   if r["organism_name"] == _MED4)
        assert row["assembly_level"] == "complete_genome"
        assert row["checkm_contamination"] == 0.0
