"""Unit tests for the analysis/ layer — no Neo4j needed.

Tests response_matrix pivot logic, direction classification,
group_map re-aggregation, and metadata columns.
"""

from unittest.mock import patch


from multiomics_explorer.analysis import response_matrix, gene_set_compare


# ---------------------------------------------------------------------------
# Mock data helpers
# ---------------------------------------------------------------------------

def _make_api_result(results, organism_name="Test organism", not_found=None, no_expression=None):
    """Build a gene_response_profile-shaped dict for mocking."""
    return {
        "organism_name": organism_name,
        "genes_queried": len(results) + len(not_found or []) + len(no_expression or []),
        "genes_with_response": sum(1 for r in results if r.get("groups_responded")),
        "not_found": not_found or [],
        "no_expression": no_expression or [],
        "returned": len(results),
        "offset": 0,
        "truncated": False,
        "results": results,
    }


GENE_UP_ONLY = {
    "locus_tag": "GENE_A",
    "gene_name": "geneA",
    "product": "product A",
    "gene_category": "Category 1",
    "groups_responded": ["nitrogen_stress"],
    "groups_not_responded": ["light_stress"],
    "groups_not_known": ["iron_stress"],
    "groups_tested_not_responded": ["carbon_stress"],
    "response_summary": {
        "nitrogen_stress": {
            "experiments_total": 4, "experiments_tested": 4,
            "experiments_up": 3, "experiments_down": 0,
            "timepoints_total": 14, "timepoints_tested": 14,
            "timepoints_up": 8, "timepoints_down": 0,
            "up_best_rank": 3, "up_median_rank": 8.0, "up_max_log2fc": 5.7,
        },
        "light_stress": {
            "experiments_total": 2, "experiments_tested": 2,
            "experiments_up": 0, "experiments_down": 0,
            "timepoints_total": 6, "timepoints_tested": 6,
            "timepoints_up": 0, "timepoints_down": 0,
        },
    },
}

GENE_DOWN_ONLY = {
    "locus_tag": "GENE_B",
    "gene_name": "geneB",
    "product": "product B",
    "gene_category": "Category 2",
    "groups_responded": ["nitrogen_stress"],
    "groups_not_responded": [],
    "groups_not_known": ["light_stress", "iron_stress"],
    "groups_tested_not_responded": [],
    "response_summary": {
        "nitrogen_stress": {
            "experiments_total": 4, "experiments_tested": 2,
            "experiments_up": 0, "experiments_down": 2,
            "timepoints_total": 14, "timepoints_tested": 6,
            "timepoints_up": 0, "timepoints_down": 5,
            "down_best_rank": 12, "down_median_rank": 15.0, "down_max_log2fc": -3.0,
        },
    },
}

GENE_MIXED = {
    "locus_tag": "GENE_C",
    "gene_name": None,
    "product": None,
    "gene_category": "Category 1",
    "groups_responded": ["nitrogen_stress"],
    "groups_not_responded": ["light_stress"],
    "groups_not_known": ["iron_stress"],
    "groups_tested_not_responded": ["carbon_stress"],
    "response_summary": {
        "nitrogen_stress": {
            "experiments_total": 4, "experiments_tested": 4,
            "experiments_up": 2, "experiments_down": 1,
            "timepoints_total": 14, "timepoints_tested": 10,
            "timepoints_up": 4, "timepoints_down": 2,
            "up_best_rank": 5, "up_median_rank": 10.0, "up_max_log2fc": 3.1,
            "down_best_rank": 20, "down_median_rank": 20.0, "down_max_log2fc": -1.5,
        },
        "light_stress": {
            "experiments_total": 2, "experiments_tested": 2,
            "experiments_up": 0, "experiments_down": 0,
            "timepoints_total": 6, "timepoints_tested": 6,
            "timepoints_up": 0, "timepoints_down": 0,
        },
    },
}


# ---------------------------------------------------------------------------
# TestResponseMatrix
# ---------------------------------------------------------------------------

class TestResponseMatrix:
    def test_direction_classification(self):
        """Verify all 5 direction values are correctly classified."""
        api_result = _make_api_result([GENE_UP_ONLY, GENE_DOWN_ONLY, GENE_MIXED])

        with patch(
            "multiomics_explorer.analysis.expression.api.gene_response_profile",
            return_value=api_result,
        ):
            df = response_matrix(
                genes=["GENE_A", "GENE_B", "GENE_C"],
            )

        # Index should be keyed by locus_tag
        assert df.index.name == "locus_tag"

        # GENE_A: nitrogen_stress=up, light_stress=not_responded, iron_stress=not_known
        assert df.loc["GENE_A", "nitrogen_stress"] == "up"
        assert df.loc["GENE_A", "light_stress"] == "not_responded"
        assert df.loc["GENE_A", "iron_stress"] == "not_known"

        # GENE_B: nitrogen_stress=down, light_stress=not_known, iron_stress=not_known
        assert df.loc["GENE_B", "nitrogen_stress"] == "down"
        assert df.loc["GENE_B", "light_stress"] == "not_known"
        assert df.loc["GENE_B", "iron_stress"] == "not_known"

        # GENE_C: nitrogen_stress=mixed, light_stress=not_responded, iron_stress=not_known
        assert df.loc["GENE_C", "nitrogen_stress"] == "mixed"
        assert df.loc["GENE_C", "light_stress"] == "not_responded"
        assert df.loc["GENE_C", "iron_stress"] == "not_known"

    def test_metadata_columns(self):
        """Verify gene_name, product, gene_category metadata are in the DataFrame."""
        api_result = _make_api_result([GENE_UP_ONLY])

        with patch(
            "multiomics_explorer.analysis.expression.api.gene_response_profile",
            return_value=api_result,
        ):
            df = response_matrix(genes=["GENE_A"])

        assert df.loc["GENE_A", "gene_name"] == "geneA"
        assert df.loc["GENE_A", "product"] == "product A"
        assert df.loc["GENE_A", "gene_category"] == "Category 1"

    def test_passes_organism_and_experiment_ids(self):
        """Verify organism and experiment_ids are forwarded; group_by='treatment_type'."""
        api_result = _make_api_result([GENE_UP_ONLY])

        with patch(
            "multiomics_explorer.analysis.expression.api.gene_response_profile",
            return_value=api_result,
        ) as mock_fn:
            response_matrix(
                genes=["GENE_A"],
                organism="MED4",
                experiment_ids=["exp_1"],
            )

        mock_fn.assert_called_once()
        call_kwargs = mock_fn.call_args.kwargs
        assert call_kwargs["organism"] == "MED4"
        assert call_kwargs["experiment_ids"] == ["exp_1"]
        assert call_kwargs["group_by"] == "treatment_type"

    def test_group_map_reaggregation(self):
        """Verify group_map causes re-aggregation by summing experiments_up/down."""
        # Gene with per-experiment response_summary
        gene_exp = {
            "locus_tag": "GENE_D",
            "gene_name": "geneD",
            "product": "product D",
            "gene_category": "Category 1",
            "groups_responded": ["exp_1", "exp_2", "exp_3"],
            "groups_not_responded": [],
            "groups_not_known": [],
            "response_summary": {
                "exp_1": {
                    "experiments_total": 1, "experiments_tested": 1,
                    "experiments_up": 1, "experiments_down": 0,
                    "timepoints_total": 3, "timepoints_tested": 3,
                    "timepoints_up": 2, "timepoints_down": 0,
                },
                "exp_2": {
                    "experiments_total": 1, "experiments_tested": 1,
                    "experiments_up": 0, "experiments_down": 1,
                    "timepoints_total": 3, "timepoints_tested": 3,
                    "timepoints_up": 0, "timepoints_down": 2,
                },
                "exp_3": {
                    "experiments_total": 1, "experiments_tested": 1,
                    "experiments_up": 1, "experiments_down": 0,
                    "timepoints_total": 3, "timepoints_tested": 3,
                    "timepoints_up": 1, "timepoints_down": 0,
                },
            },
        }
        api_result = _make_api_result([gene_exp])
        group_map = {"exp_1": "early", "exp_2": "early", "exp_3": "late"}

        with patch(
            "multiomics_explorer.analysis.expression.api.gene_response_profile",
            return_value=api_result,
        ) as mock_fn:
            df = response_matrix(
                genes=["GENE_D"],
                group_map=group_map,
            )

        # API must be called with group_by="experiment"
        call_kwargs = mock_fn.call_args.kwargs
        assert call_kwargs["group_by"] == "experiment"
        assert set(call_kwargs["experiment_ids"]) == {"exp_1", "exp_2", "exp_3"}

        # early: exp_1 (up=1, down=0) + exp_2 (up=0, down=1) → up=1, down=1 → mixed
        assert df.loc["GENE_D", "early"] == "mixed"
        # late: exp_3 (up=1, down=0) → up=1, down=0 → up
        assert df.loc["GENE_D", "late"] == "up"

    def test_groups_tested_not_responded_classified_as_not_responded(self):
        """groups_tested_not_responded should produce 'not_responded' cell values."""
        api_result = _make_api_result([GENE_UP_ONLY])

        with patch(
            "multiomics_explorer.analysis.expression.api.gene_response_profile",
            return_value=api_result,
        ):
            df = response_matrix(genes=["GENE_A"])

        # carbon_stress is in groups_tested_not_responded → "not_responded"
        assert df.loc["GENE_A", "carbon_stress"] == "not_responded"
        # iron_stress is in groups_not_known → "not_known"
        assert df.loc["GENE_A", "iron_stress"] == "not_known"

    def test_group_map_uses_table_scope_triage(self):
        """With group_map, a label whose experiments are all missing for the
        gene follows the profile's triage: every experiment significant-only
        -> not_responded; any filtered / all-detected / top_n -> not_known.
        Genes with no surviving edge keep a row (spock 2026-11-29)."""
        gene_resp = {
            "locus_tag": "GENE_R", "gene_name": "r", "product": "pr",
            "gene_category": "c",
            "groups_responded": ["L"], "groups_not_responded": [],
            "groups_tested_not_responded": [], "groups_not_known": ["P", "S"],
            "response_summary": {"L": {"experiments_up": 1, "experiments_down": 0}},
        }
        gene_absent = {
            "locus_tag": "GENE_Z", "gene_name": "z", "product": "pz",
            "gene_category": "c",
            "groups_responded": [], "groups_not_responded": [],
            "groups_tested_not_responded": ["L"], "groups_not_known": ["P", "S"],
            "response_summary": {},
        }
        api_result = _make_api_result([gene_resp, gene_absent])
        group_map = {"P": "phosphate", "L": "phage", "S": "highlight"}
        with patch(
            "multiomics_explorer.analysis.expression.api.gene_response_profile",
            return_value=api_result,
        ):
            df = response_matrix(genes=["GENE_R", "GENE_Z"], group_map=group_map)
        assert list(df.index) == ["GENE_R", "GENE_Z"]
        assert df.loc["GENE_R", "phage"] == "up"
        assert df.loc["GENE_Z", "phage"] == "not_responded"
        assert df.loc["GENE_Z", "phosphate"] == "not_known"
        assert df.loc["GENE_Z", "highlight"] == "not_known"

    def test_group_map_label_mixing_scopes_is_not_known(self):
        gene = {
            "locus_tag": "GENE_Z", "gene_name": "z", "product": "pz",
            "gene_category": "c",
            "groups_responded": [], "groups_not_responded": [],
            "groups_tested_not_responded": ["L"], "groups_not_known": ["S"],
            "response_summary": {},
        }
        with patch(
            "multiomics_explorer.analysis.expression.api.gene_response_profile",
            return_value=_make_api_result([gene]),
        ):
            df = response_matrix(genes=["GENE_Z"], group_map={"L": "x", "S": "x"})
        assert df.loc["GENE_Z", "x"] == "not_known"

    def test_warnings_and_not_found_in_attrs(self):
        api_result = {**_make_api_result([GENE_UP_ONLY], not_found=["NOPE"]),
                      "warnings": ["caveat w"]}
        with patch(
            "multiomics_explorer.analysis.expression.api.gene_response_profile",
            return_value=api_result,
        ):
            df = response_matrix(genes=["GENE_A", "NOPE"])
        assert df.attrs["warnings"] == ["caveat w"]
        assert df.attrs["not_found"] == ["NOPE"]

    def test_empty_result_still_carries_attrs(self):
        api_result = {**_make_api_result([], not_found=["NOPE"]), "warnings": []}
        with patch(
            "multiomics_explorer.analysis.expression.api.gene_response_profile",
            return_value=api_result,
        ):
            df = response_matrix(genes=["NOPE"])
        assert df.attrs["warnings"] == []
        assert df.attrs["not_found"] == ["NOPE"]

    def test_gene_set_compare_returns_warnings(self):
        api_result = {**_make_api_result([GENE_UP_ONLY, GENE_DOWN_ONLY]),
                      "warnings": ["caveat w"]}
        with patch(
            "multiomics_explorer.analysis.expression.api.gene_response_profile",
            return_value=api_result,
        ):
            out = gene_set_compare(["GENE_A"], ["GENE_B"])
        assert out["warnings"] == ["caveat w"]

    def test_empty_result(self):
        """Verify empty DataFrame returned when no genes found."""
        api_result = _make_api_result([], not_found=["FAKE_GENE"])

        with patch(
            "multiomics_explorer.analysis.expression.api.gene_response_profile",
            return_value=api_result,
        ):
            df = response_matrix(genes=["FAKE_GENE"])

        assert df.empty
        assert df.index.name == "locus_tag"


# ---------------------------------------------------------------------------
# TestGeneSetCompare
# ---------------------------------------------------------------------------

class TestGeneSetCompare:
    def test_partitioning(self):
        """Verify overlap/only_a/only_b partitioning is correct."""
        api_result = _make_api_result([GENE_UP_ONLY, GENE_DOWN_ONLY, GENE_MIXED])

        with patch(
            "multiomics_explorer.analysis.expression.api.gene_response_profile",
            return_value=api_result,
        ):
            result = gene_set_compare(
                set_a=["GENE_A", "GENE_C"],
                set_b=["GENE_B", "GENE_C"],
            )

        overlap = result["overlap"]
        only_a = result["only_a"]
        only_b = result["only_b"]

        assert list(overlap.index) == ["GENE_C"]
        assert list(only_a.index) == ["GENE_A"]
        assert list(only_b.index) == ["GENE_B"]

    def test_summary_per_group(self):
        """Verify summary_per_group columns and counts for nitrogen_stress."""
        api_result = _make_api_result([GENE_UP_ONLY, GENE_DOWN_ONLY, GENE_MIXED])

        with patch(
            "multiomics_explorer.analysis.expression.api.gene_response_profile",
            return_value=api_result,
        ):
            result = gene_set_compare(
                set_a=["GENE_A", "GENE_C"],
                set_b=["GENE_B", "GENE_C"],
                set_a_name="early",
                set_b_name="late",
            )

        summary = result["summary_per_group"]

        # Verify column names reflect set names
        assert "early" in summary.columns
        assert "late" in summary.columns
        assert "overlap" in summary.columns
        assert "shared" in summary.columns

        # nitrogen_stress: early=GENE_A(up)+GENE_C(mixed)=2, late=GENE_B(down)+GENE_C(mixed)=2
        # overlap=GENE_C in both sets and responding=1, shared=True
        row = summary.loc["nitrogen_stress"]
        assert row["early"] == 2
        assert row["late"] == 2
        assert row["overlap"] == 1
        assert row["shared"] == True  # noqa: E712 — np.True_ != True with `is`

    def test_shared_groups(self):
        """Verify shared_groups contains groups where both sets have responding genes."""
        api_result = _make_api_result([GENE_UP_ONLY, GENE_DOWN_ONLY])

        with patch(
            "multiomics_explorer.analysis.expression.api.gene_response_profile",
            return_value=api_result,
        ):
            result = gene_set_compare(
                set_a=["GENE_A"],
                set_b=["GENE_B"],
            )

        shared_groups = result["shared_groups"]
        divergent_groups = result["divergent_groups"]

        # nitrogen_stress: GENE_A=up (set_a responds), GENE_B=down (set_b responds) → shared
        assert "nitrogen_stress" in shared_groups

        # light_stress: GENE_A=not_responded, GENE_B=not_known → neither responds → not shared
        assert "light_stress" not in shared_groups
        assert "light_stress" not in divergent_groups

    def test_passes_params_through(self):
        """Verify organism and experiment_ids are forwarded to the API via response_matrix."""
        api_result = _make_api_result([GENE_UP_ONLY])

        with patch(
            "multiomics_explorer.analysis.expression.api.gene_response_profile",
            return_value=api_result,
        ) as mock_fn:
            gene_set_compare(
                set_a=["GENE_A"],
                set_b=["GENE_A"],
                organism="MED4",
                experiment_ids=["exp_1"],
            )

        mock_fn.assert_called_once()
        call_kwargs = mock_fn.call_args.kwargs
        assert call_kwargs["organism"] == "MED4"
        assert call_kwargs["experiment_ids"] == ["exp_1"]


# ---------------------------------------------------------------------------
# response_matrix / gene_set_compare — group_by, paralog_aware, timepoint grain
# spec: docs/tool-specs/gene-response-profile-timepoint-paralog.md §4
# ---------------------------------------------------------------------------

import pytest  # noqa: E402

_GRP_PATCH = "multiomics_explorer.analysis.expression.api.gene_response_profile"


def _grp_entry(up=0, down=0, **extra):
    return {
        "experiments_total": 1, "experiments_tested": 1,
        "experiments_up": up, "experiments_down": down,
        "timepoints_total": 1, "timepoints_tested": 1,
        "timepoints_up": up, "timepoints_down": down, **extra,
    }


def _grp_gene(lt, summary, responded=(), not_responded=(), tested_nr=(),
              not_known=(), paralog=None):
    g = {
        "locus_tag": lt, "gene_name": f"n_{lt}", "product": f"p_{lt}",
        "gene_category": "c",
        "groups_responded": list(responded),
        "groups_not_responded": list(not_responded),
        "groups_tested_not_responded": list(tested_nr),
        "groups_not_known": list(not_known),
        "response_summary": summary,
    }
    if paralog is not None:
        g["groups_paralog_reported"] = list(paralog)
        g["paralog_reported"] = {k: ["PMM1396"] for k in paralog}
    return g


GENE_PARALOG = _grp_gene(
    "GENE_P",
    {"nitrogen_stress": _grp_entry(up=1)},
    responded=["nitrogen_stress"], tested_nr=["carbon_stress"],
    not_known=["light_stress"], paralog=["iron_stress"])


class TestResponseMatrixGroupByParalog:
    def test_group_by_passthrough(self):
        with patch(_GRP_PATCH, return_value=_make_api_result([GENE_UP_ONLY])) as m:
            response_matrix(genes=["GENE_A"], group_by="experiment")
        assert m.call_args.kwargs["group_by"] == "experiment"

    def test_group_by_default_treatment_type(self):
        with patch(_GRP_PATCH, return_value=_make_api_result([GENE_UP_ONLY])) as m:
            response_matrix(genes=["GENE_A"], paralog_aware=False)
        assert m.call_args.kwargs["group_by"] == "treatment_type"

    def test_paralog_aware_forwarded(self):
        with patch(_GRP_PATCH, return_value=_make_api_result([GENE_PARALOG])) as m:
            response_matrix(genes=["GENE_P"], paralog_aware=True)
        assert m.call_args.kwargs["paralog_aware"] is True

    def test_exclude_low_signal_default_false(self):
        with patch(_GRP_PATCH, return_value=_make_api_result([GENE_UP_ONLY])) as m:
            response_matrix(genes=["GENE_A"])
        assert m.call_args.kwargs["exclude_low_signal"] is False

    def test_exclude_low_signal_forwarded(self):
        with patch(_GRP_PATCH, return_value=_make_api_result([GENE_UP_ONLY])) as m:
            response_matrix(genes=["GENE_A"], exclude_low_signal=True)
        assert m.call_args.kwargs["exclude_low_signal"] is True

    def test_exclude_low_signal_forwarded_with_group_map(self):
        with patch(_GRP_PATCH, return_value=_make_api_result([GENE_UP_ONLY])) as m:
            response_matrix(genes=["GENE_A"], group_map={"e1": "A"},
                            exclude_low_signal=True)
        assert m.call_args.kwargs["exclude_low_signal"] is True

    def test_gene_set_compare_forwards_exclude_low_signal(self):
        with patch(_GRP_PATCH, return_value=_make_api_result([GENE_UP_ONLY])) as m:
            gene_set_compare(set_a=["GENE_A"], set_b=["GENE_A"],
                             exclude_low_signal=True)
        assert m.call_args.kwargs["exclude_low_signal"] is True

    def test_paralog_aware_forwarded_with_group_map(self):
        with patch(_GRP_PATCH, return_value=_make_api_result([GENE_PARALOG])) as m:
            response_matrix(genes=["GENE_P"], group_map={"e1": "A"},
                            paralog_aware=True)
        assert m.call_args.kwargs["paralog_aware"] is True
        assert m.call_args.kwargs["group_by"] == "experiment"

    def test_paralog_reported_cell_no_group_map(self):
        with patch(_GRP_PATCH, return_value=_make_api_result([GENE_PARALOG])):
            df = response_matrix(genes=["GENE_P"], paralog_aware=True)
        assert df.loc["GENE_P", "iron_stress"] == "paralog_reported"
        assert df.loc["GENE_P", "nitrogen_stress"] == "up"
        assert df.loc["GENE_P", "carbon_stress"] == "not_responded"
        assert df.loc["GENE_P", "light_stress"] == "not_known"

    def test_paralog_reported_precedence(self):
        # a group listed in groups_paralog_reported wins over any other list
        gene = _grp_gene("GENE_Q", {}, not_known=["iron_stress"],
                         paralog=["iron_stress"])
        with patch(_GRP_PATCH, return_value=_make_api_result([gene])):
            df = response_matrix(genes=["GENE_Q"], paralog_aware=True)
        assert df.loc["GENE_Q", "iron_stress"] == "paralog_reported"

    def test_paralog_reported_cell_group_map(self):
        gene = _grp_gene(
            "GENE_M", {"e1": _grp_entry(up=1)}, responded=["e1"],
            tested_nr=["e3"], not_known=["e4"], paralog=["e2"])
        gmap = {"e1": "A", "e2": "B", "e3": "B", "e4": "C", "e5": "D"}
        gene["groups_tested_not_responded"].append("e5")
        with patch(_GRP_PATCH, return_value=_make_api_result([gene])):
            df = response_matrix(genes=["GENE_M"], group_map=gmap,
                                 paralog_aware=True)
        assert df.loc["GENE_M", "A"] == "up"
        # any experiment of the label in groups_paralog_reported
        assert df.loc["GENE_M", "B"] == "paralog_reported"
        assert df.loc["GENE_M", "C"] == "not_known"
        assert df.loc["GENE_M", "D"] == "not_responded"

    def test_timepoint_with_group_map_raises(self):
        with patch(_GRP_PATCH, return_value=_make_api_result([])) as m:
            with pytest.raises(ValueError):
                response_matrix(genes=["GENE_A"], group_by="timepoint",
                                group_map={"e1": "A"})
        m.assert_not_called()

    def test_timepoint_columns_and_attrs(self):
        k1, k2 = "E|1", "E|2"
        gene = _grp_gene(
            "GENE_T",
            {k1: _grp_entry(up=1, experiment_id="E", timepoint="3h",
                            timepoint_order=1, timepoint_hours=3.0)},
            responded=[k1], tested_nr=[k2])
        with patch(_GRP_PATCH, return_value=_make_api_result([gene])) as m:
            df = response_matrix(genes=["GENE_T"], group_by="timepoint")
        assert m.call_args.kwargs["group_by"] == "timepoint"
        assert df.loc["GENE_T", k1] == "up"
        assert df.loc["GENE_T", k2] == "not_responded"
        assert df.attrs["timepoints"][k1] == {
            "experiment_id": "E", "timepoint": "3h",
            "timepoint_order": 1, "timepoint_hours": 3.0}


    def test_timepoint_columns_sorted_numerically(self):
        """'E|10' sorts after 'E|2' (numeric order), metadata first."""
        keys = ["E|10", "E|2", "E|1"]
        gene = _grp_gene(
            "GENE_T",
            {k: _grp_entry(up=1, experiment_id="E", timepoint=k[2:] + "h",
                           timepoint_order=int(k[2:]), timepoint_hours=None)
             for k in keys},
            responded=keys)
        with patch(_GRP_PATCH, return_value=_make_api_result([gene])):
            df = response_matrix(genes=["GENE_T"], group_by="timepoint")
        group_cols = [c for c in df.columns
                      if c not in ("gene_name", "product", "gene_category")]
        assert group_cols == ["E|1", "E|2", "E|10"]
        assert list(df.attrs["timepoints"]) == ["E|1", "E|2", "E|10"]
        assert "warnings" in df.attrs and "not_found" in df.attrs


class TestGeneSetCompareGroupByParalog:
    def test_forwards_group_by_and_paralog_aware(self):
        with patch(_GRP_PATCH, return_value=_make_api_result([GENE_UP_ONLY])) as m:
            gene_set_compare(set_a=["GENE_A"], set_b=["GENE_A"],
                             group_by="experiment", paralog_aware=True)
        assert m.call_args.kwargs["group_by"] == "experiment"
        assert m.call_args.kwargs["paralog_aware"] is True

    def test_paralog_reported_not_responding(self):
        other = _grp_gene("GENE_R", {"iron_stress": _grp_entry(up=1)},
                          responded=["iron_stress"])
        with patch(_GRP_PATCH,
                   return_value=_make_api_result([GENE_PARALOG, other])):
            res = gene_set_compare(set_a=["GENE_P"], set_b=["GENE_R"],
                                   paralog_aware=True)
        row = res["summary_per_group"].loc["iron_stress"]
        assert row["set_a"] == 0
        assert row["set_b"] == 1
        assert "iron_stress" not in res["shared_groups"]
        assert "iron_stress" in res["divergent_groups"]
