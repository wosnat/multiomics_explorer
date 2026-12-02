"""DE asterisk marks + provenance surface against the live KG.

Spec: docs/tool-specs/2026-12-02-de-marks-provenance-surface.md.
Exemplar: MED4 ntcA (PMM0246) in Tolonen 2006 N-deprivation, an
asterisk-marked microarray table (fold_change_provenance
adjusted_p_value_is_significance_mark). Verified live on the KG build of
2026-12-02: 6h / 12h / 24h significant_up with significance_mark 2 and
adjusted_p_value_below 0.01; 0h / 3h / 48h mark 0, no bound; padj null.
TODO(absorb): KG-state pins — re-check after a rebuild.
"""
import pytest

from multiomics_explorer.api import functions as api
from tests.integration.test_mcp_tools import tool_fns, _ctx_with_conn  # noqa: F401

_MED4 = "Prochlorococcus MED4"
_NTCA = "PMM0246"
_TOLONEN_N = "10.1038/msb4100087_nitrogen_nitrogen_deprivation_med4_med4_microarray"
_MARK_TAG = "adjusted_p_value_is_significance_mark"
_PROV_PREFIX = "experiment(s) in these results carry values the KG changed from the paper"


def _provenance_lines(warnings):
    return [w for w in warnings if _PROV_PREFIX in w]


@pytest.mark.kg
class TestDeMarksProvenanceKG:
    def test_tolonen_rows_carry_mark_and_bound(self, conn):
        out = api.differential_expression_by_gene(
            locus_tags=[_NTCA], organism=_MED4, experiment_ids=[_TOLONEN_N],
            conn=conn)
        rows = out["results"]
        assert rows
        for r in rows:
            assert r["padj"] is None
            assert "significance_mark" in r
            if r["significance_mark"] >= 1:
                assert r["adjusted_p_value_below"] is not None
                assert r["expression_status"] != "not_significant" or (
                    r["adjusted_p_value_below"] > 0.01)
            else:
                assert "adjusted_p_value_below" not in r
        marked = {r["timepoint"] for r in rows if r["significance_mark"] == 2}
        assert {"6h", "12h", "24h"} <= marked

    def test_experiments_rollup_only_on_tagged(self, conn):
        out = api.differential_expression_by_gene(
            locus_tags=[_NTCA], organism=_MED4, summary=True, conn=conn)
        exps = {e["experiment_id"]: e for e in out["experiments"]}
        tol = exps[_TOLONEN_N]
        assert _MARK_TAG in tol["fold_change_provenance"]
        rbm = tol["rows_by_significance_mark"]
        assert set(rbm) <= {"0", "1", "2", "3"}
        assert sum(rbm.values()) == sum(tol["rows_by_status"].values())
        untagged = [e for e in exps.values()
                    if _MARK_TAG not in e["fold_change_provenance"]]
        assert untagged
        assert all("rows_by_significance_mark" not in e for e in untagged)

    def test_untagged_rows_have_no_mark_fields(self, conn):
        out = api.differential_expression_by_gene(
            locus_tags=[_NTCA], organism=_MED4, conn=conn)
        # experiments[] is capped; read the tagged set from the KG itself.
        tagged = {r["id"] for r in conn.execute_query(
            "MATCH (e:Experiment) WHERE $tag IN coalesce("
            "e.fold_change_provenance, []) RETURN e.id AS id", tag=_MARK_TAG)}
        assert any(r["experiment_id"] not in tagged for r in out["results"])
        for r in out["results"]:
            if r["experiment_id"] not in tagged:
                assert "significance_mark" not in r
                assert "adjusted_p_value_below" not in r

    def test_de_warning_names_tagged_experiment(self, conn):
        out = api.differential_expression_by_gene(
            locus_tags=[_NTCA], organism=_MED4, experiment_ids=[_TOLONEN_N],
            conn=conn)
        lines = _provenance_lines(out["warnings"])
        assert len(lines) == 1
        assert _TOLONEN_N in lines[0] and _MARK_TAG in lines[0]

    def test_profile_warning_names_tagged_experiment(self, conn):
        out = api.gene_response_profile(
            locus_tags=[_NTCA], organism=_MED4, experiment_ids=[_TOLONEN_N],
            conn=conn)
        lines = _provenance_lines(out["warnings"])
        assert len(lines) == 1 and _TOLONEN_N in lines[0]

    def test_de_table_qc_provenance_descriptions(self, conn):
        out = api.de_table_qc(
            locus_tags=[_NTCA], organism=_MED4, experiment_ids=[_TOLONEN_N],
            conn=conn)
        descs = out["provenance_descriptions"]
        assert _MARK_TAG in descs and descs[_MARK_TAG]
        lines = _provenance_lines(out["warnings"])
        assert len(lines) == 1
        assert lines[0].endswith("see provenance_descriptions.")

    @pytest.mark.asyncio
    async def test_wire_row_keeps_mark_zero(self, tool_fns, conn):  # noqa: F811
        resp = await tool_fns["differential_expression_by_gene"](
            _ctx_with_conn(conn), locus_tags=[_NTCA], organism=_MED4,
            experiment_ids=[_TOLONEN_N])
        rows = resp.model_dump(exclude_unset=True)["results"]
        zero = [r for r in rows if r.get("significance_mark") == 0]
        assert zero, "mark 0 must survive SparseRow serialization"
        assert all("adjusted_p_value_below" not in r for r in zero)
