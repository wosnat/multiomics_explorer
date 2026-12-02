"""gene_set_enrichment and background='auto' against the live KG.

Spec: docs/tool-specs/gene-set-enrichment.md. A significant-only table tests
against the organism's genes under 'auto'; a full (all_detected_genes) table
tests against the genes it lists. TODO(absorb): KG-state exemplars — re-check
after a rebuild.
"""
import pytest

from multiomics_explorer.api import gene_set_enrichment, pathway_enrichment

_MED4 = "Prochlorococcus MED4"
# significant_only RNA-seq table (Lin 2016, infected, constant dark)
_SIG_ONLY = "10.1371/journal.pone.0165375_light_stress_constant_dark_med4_rnaseq_infected"
# all_detected_genes RNA-seq table
_FULL = "10.64898/2026.04.15.718746_extended_light_med4"
_PS2 = ["PMM0223", "PMM0228", "PMM0315", "PMM1157", "PMM1158"]


def _n_background(row) -> int:
    return int(str(row["bg_ratio"]).split("/")[1])


def _organism_gene_count(conn) -> int:
    return conn.execute_query(
        "MATCH (g:Gene {organism_name: $o}) RETURN count(g) AS n", o=_MED4)[0]["n"]


@pytest.mark.kg
class TestGeneSetEnrichmentLive:
    def test_auto_on_significant_only_uses_organism(self, conn):
        res = gene_set_enrichment(
            organism=_MED4, experiment_ids=[_SIG_ONLY],
            gene_sets={"ps2": _PS2}, conn=conn)
        assert res.kind == "gene_set"
        assert not res.results.empty
        n_org = _organism_gene_count(conn)
        assert set(res.results["background_mode"]) == {"organism"}
        assert {_n_background(r) for _, r in res.results.iterrows()} == {n_org}
        assert res.params["p_adjust_across"] == "tables"
        assert "gene_name" not in res.results.columns

    def test_auto_on_full_table_uses_listed_genes(self, conn):
        res = gene_set_enrichment(
            organism=_MED4, experiment_ids=[_FULL],
            gene_sets={"ps2": _PS2}, conn=conn)
        assert not res.results.empty
        assert set(res.results["background_mode"]) == {"table_scope"}
        listed = {c: len(bg) for c, bg in res.inputs.background.items()}
        for _, r in res.results.iterrows():
            assert _n_background(r) == listed[r["cluster"]]
            assert _n_background(r) < _organism_gene_count(conn)

    def test_not_found_genes_and_empty_set(self, conn):
        res = gene_set_enrichment(
            organism=_MED4, experiment_ids=[_FULL],
            gene_sets={"ps2": _PS2 + ["NOPE_1"], "bogus": ["NOPE_2"]}, conn=conn)
        env = res.to_envelope()
        assert env["not_found_genes"] == {"ps2": ["NOPE_1"], "bogus": ["NOPE_2"]}
        assert env["empty_gene_sets"] == ["bogus"]
        assert set(res.results["term_id"]) == {"ps2"}

    def test_pathway_auto_vs_table_scope_on_significant_only(self, conn):
        kw = dict(organism=_MED4, experiment_ids=[_SIG_ONLY],
                  ontology="cyanorak_role", level=1, conn=conn)
        old = pathway_enrichment(background="table_scope", **kw)
        new = pathway_enrichment(**kw)
        assert new.params["background_mode"] == "auto"
        assert set(new.results["background_mode"]) == {"organism"}
        if not old.results.empty:
            assert set(old.results["background_mode"]) == {"table_scope"}
        # the listed-genes background is too small for the size filter on most
        # foregrounds; the organism background tests every foreground
        assert len(new.results) > len(old.results)
