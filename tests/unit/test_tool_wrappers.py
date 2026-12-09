"""Unit tests for MCP tool wrapper logic — no Neo4j needed.

Tests the tool-level behavior (input validation, response formatting,
error messages, LIMIT injection) by mocking the Neo4j connection.
"""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from multiomics_explorer.mcp_server.tools import register_tools


@pytest.fixture(scope="module")
def tool_fns():
    """Register tools on a fresh FastMCP and return a dict of {name: fn}."""
    import asyncio
    mcp = FastMCP("test")
    register_tools(mcp)
    tools = asyncio.run(mcp.list_tools())
    return {t.name: asyncio.run(mcp.get_tool(t.name)).fn for t in tools}


@pytest.fixture()
def mock_ctx():
    """MCP Context mock whose .conn returns a MagicMock GraphConnection.

    Also mocks async logging methods (info, warning, error, debug)
    for async tools.
    """
    ctx = MagicMock()
    ctx.request_context.lifespan_context.conn = MagicMock()
    # Mock async context logging methods
    ctx.info = AsyncMock()
    ctx.warning = AsyncMock()
    ctx.error = AsyncMock()
    ctx.debug = AsyncMock()
    return ctx


def _conn_from(ctx):
    return ctx.request_context.lifespan_context.conn


EXPECTED_TOOLS = [
    "kg_schema", "kg_release_info", "list_filter_values", "list_organisms", "resolve_gene",
    "genes_by_function", "gene_overview", "gene_details",
    "gene_homologs", "run_cypher",
    "search_ontology", "search_homolog_groups", "genes_by_homolog_group",
    "genes_by_ontology", "gene_ontology_terms",
    "list_publications",
    "list_experiments",
    "differential_expression_by_gene",
    "differential_expression_by_ortholog",
    "gene_response_profile",
    "list_clustering_analyses",
    "list_derived_metrics",
    "gene_clusters_by_gene",
    "gene_derived_metrics",
    "genes_by_numeric_metric",
    "genes_by_boolean_metric",
    "genes_by_categorical_metric",
    "genes_in_cluster",
    "ontology_landscape",
    "pathway_enrichment",
    "cluster_enrichment",
    "list_metabolites",
    "genes_by_metabolite",
    "metabolites_by_gene",
    "list_metabolite_assays",
    "metabolites_by_quantifies_assay",
    "metabolites_by_flags_assay",
    "assays_by_metabolite",
    "gene_aa_sequence",
    "gene_neighbors",
    "discussed_by_publication",
    "ontology_term_details",
    "kegg_module_completeness",
    "de_table_qc",
    "gene_set_enrichment",
]


# ---------------------------------------------------------------------------
# Tool registration
# ---------------------------------------------------------------------------
class TestToolRegistration:
    def test_all_tools_registered(self, tool_fns):
        assert sorted(tool_fns.keys()) == sorted(EXPECTED_TOOLS)

    def test_no_extra_tools(self, tool_fns):
        assert len(tool_fns) == len(EXPECTED_TOOLS)


# ---------------------------------------------------------------------------
# kg_schema
# ---------------------------------------------------------------------------
class TestKgSchemaWrapper:
    _SAMPLE_API_RETURN = {
        "nodes": {"Gene": {"properties": {"locus_tag": "STRING"}}},
        "relationships": {
            "Has_function": {
                "source_labels": ["Gene"],
                "target_labels": ["GOTerm"],
                "properties": {},
            }
        },
        "not_found_labels": [],
        "not_found_relationship_types": [],
    }

    @pytest.mark.asyncio
    async def test_returns_schema(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.kg_schema",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["kg_schema"](mock_ctx)
        assert "Gene" in result.nodes
        assert "Has_function" in result.relationships
        assert result.not_found_labels == []
        assert result.not_found_relationship_types == []

    @pytest.mark.asyncio
    async def test_nodes_have_properties(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.kg_schema",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["kg_schema"](mock_ctx)
        assert "properties" in result.nodes["Gene"]
        assert result.nodes["Gene"]["properties"]["locus_tag"] == "STRING"

    @pytest.mark.asyncio
    async def test_passes_labels_relationship_types_section_through(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.kg_schema",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["kg_schema"](
                mock_ctx,
                labels=["Gene"],
                relationship_types=["Has_function"],
                section="nodes",
            )
        mock_api.assert_called_once()
        _, kwargs = mock_api.call_args
        assert kwargs["labels"] == ["Gene"]
        assert kwargs["relationship_types"] == ["Has_function"]
        assert kwargs["section"] == "nodes"

    @pytest.mark.asyncio
    async def test_surfaces_not_found_labels(self, tool_fns, mock_ctx):
        api_return = dict(self._SAMPLE_API_RETURN)
        api_return["not_found_labels"] = ["Bogus"]
        with patch(
            "multiomics_explorer.api.functions.kg_schema",
            return_value=api_return,
        ):
            result = await tool_fns["kg_schema"](mock_ctx, labels=["Gene", "Bogus"])
        assert result.not_found_labels == ["Bogus"]

    @pytest.mark.asyncio
    async def test_missing_not_found_keys_default_empty(self, tool_fns, mock_ctx):
        """Response model tolerates an api/ payload without the new keys
        (defensive shape parity — should not happen in practice)."""
        legacy_return = {
            "nodes": {"Gene": {"properties": {"locus_tag": "STRING"}}},
            "relationships": {},
        }
        with patch(
            "multiomics_explorer.api.functions.kg_schema",
            return_value=legacy_return,
        ):
            result = await tool_fns["kg_schema"](mock_ctx)
        assert result.not_found_labels == []
        assert result.not_found_relationship_types == []


# ---------------------------------------------------------------------------
# list_filter_values
# ---------------------------------------------------------------------------
class TestListFilterValuesWrapper:
    _SAMPLE_API_RETURN = {
        "filter_type": "gene_category",
        "total_entries": 2,
        "returned": 2,
        "truncated": False,
        "results": [
            {"value": "Photosynthesis", "count": 770},
            {"value": "Transport", "count": 500},
        ],
    }

    @pytest.mark.asyncio
    async def test_returns_response_envelope(self, tool_fns, mock_ctx):
        """Response has filter_type, total_entries, returned, truncated, results."""
        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["list_filter_values"](mock_ctx)
        assert result.filter_type == "gene_category"
        assert result.total_entries == 2
        assert result.returned == 2
        assert result.truncated is False
        assert len(result.results) == 2

    @pytest.mark.asyncio
    async def test_result_fields(self, tool_fns, mock_ctx):
        """Each result has value and count fields."""
        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["list_filter_values"](mock_ctx)
        entry = result.results[0]
        assert hasattr(entry, "value")
        assert hasattr(entry, "count")
        assert entry.value == "Photosynthesis"
        assert entry.count == 770

    @pytest.mark.asyncio
    async def test_filter_type_forwarded(self, tool_fns, mock_ctx):
        """filter_type param is passed through to api.list_filter_values."""
        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            return_value={**self._SAMPLE_API_RETURN, "filter_type": "gene_category"},
        ) as mock_fn:
            await tool_fns["list_filter_values"](mock_ctx, filter_type="gene_category")
        mock_fn.assert_called_once()
        assert mock_fn.call_args.kwargs.get("filter_type") == "gene_category" or \
               mock_fn.call_args.args[0] == "gene_category"

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, mock_ctx):
        """total_entries=0, results=[]."""
        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            return_value={
                "filter_type": "gene_category",
                "total_entries": 0,
                "returned": 0,
                "truncated": False,
                "results": [],
            },
        ):
            result = await tool_fns["list_filter_values"](mock_ctx)
        assert result.total_entries == 0
        assert result.results == []

    @pytest.mark.asyncio
    async def test_truncated_always_false(self, tool_fns, mock_ctx):
        """truncated is always False."""
        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["list_filter_values"](mock_ctx)
        assert result.truncated is False

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        """ValueError from api raises ToolError."""
        from fastmcp.exceptions import ToolError

        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            side_effect=ValueError("Unknown filter_type: 'bogus'"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["list_filter_values"](mock_ctx, filter_type="gene_category")

    @pytest.mark.asyncio
    async def test_generic_error(self, tool_fns, mock_ctx):
        """Unexpected exception raises ToolError."""
        from fastmcp.exceptions import ToolError

        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            side_effect=RuntimeError("unexpected"),
        ):
            with pytest.raises(ToolError, match="Error in list_filter_values"):
                await tool_fns["list_filter_values"](mock_ctx)

    @pytest.mark.asyncio
    async def test_no_caching(self, tool_fns, mock_ctx):
        """api.list_filter_values is called on every invocation (no caching)."""
        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_fn:
            await tool_fns["list_filter_values"](mock_ctx)
        assert mock_fn.call_count == 1

    def test_filter_type_literal_includes_dm_types(self, tool_fns):
        """Verify the filter_type Literal includes the 3 DM-awareness values added in Task 1.

        Calling tool_fns[...] invokes the raw function and bypasses FastMCP's
        Pydantic validation layer, so we cannot trigger a ToolError here.
        Instead we introspect the type hint — FastMCP uses it to build the JSON
        schema that enforces the constraint at the MCP protocol boundary.
        """
        import typing
        fn = tool_fns["list_filter_values"]
        hints = typing.get_type_hints(fn, include_extras=True)
        ft_hint = hints.get("filter_type")
        assert ft_hint is not None, "filter_type parameter not found in type hints"
        hint_str = str(ft_hint)
        assert "Literal" in hint_str, f"Expected Literal in filter_type hint, got: {hint_str}"
        for valid in ("gene_category", "brite_tree", "growth_phase", "metric_type", "value_kind", "compartment"):
            assert valid in hint_str, (
                f"Expected '{valid}' in filter_type Literal, got: {hint_str}"
            )


# ---------------------------------------------------------------------------
# list_organisms
# ---------------------------------------------------------------------------
class TestListOrganismsWrapper:
    _SAMPLE_ORG = {
        "organism_name": "Prochlorococcus MED4", "organism_type": "genome_strain",
        "genus": "Prochlorococcus",
        "species": "Prochlorococcus marinus", "strain": "MED4", "clade": "HLI",
        "ncbi_taxon_id": 59919, "gene_count": 1976, "publication_count": 11,
        "experiment_count": 46,
        "treatment_types": ["coculture", "light_stress"],
        "omics_types": ["RNASEQ", "PROTEOMICS"],
    }

    @pytest.mark.asyncio
    async def test_warnings_default_empty_when_missing(self, tool_fns, mock_ctx):
        """api envelope without a `warnings` key -> response.warnings == []
        (llm-review 2b.3)."""
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 1, "total_matching": 1,
                "returned": 1, "truncated": False,
                "not_found": [], "results": [self._SAMPLE_ORG],
            },
        ):
            result = await tool_fns["list_organisms"](mock_ctx)
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_warnings_forwarded_when_present(self, tool_fns, mock_ctx):
        """api envelope with warnings=["x"] -> response.warnings == ["x"]
        (proves the constructor wiring, not just the Pydantic default;
        llm-review 2b.3)."""
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 1, "total_matching": 1,
                "returned": 1, "truncated": False,
                "not_found": [], "results": [self._SAMPLE_ORG],
                "warnings": ["x"],
            },
        ):
            result = await tool_fns["list_organisms"](mock_ctx)
        assert result.warnings == ["x"]

    @pytest.mark.asyncio
    async def test_returns_response_envelope(self, tool_fns, mock_ctx):
        """Response has total_entries, total_matching, returned, truncated, not_found, results."""
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 15, "total_matching": 15,
                "returned": 1, "truncated": True,
                "not_found": [], "results": [self._SAMPLE_ORG],
            },
        ):
            result = await tool_fns["list_organisms"](mock_ctx)
        assert result.total_entries == 15
        assert result.total_matching == 15
        assert result.returned == 1
        assert result.truncated is True
        assert result.not_found == []
        assert len(result.results) == 1

    @pytest.mark.asyncio
    async def test_expected_columns_compact(self, tool_fns, mock_ctx):
        """Compact result has 11 fields, no taxonomy hierarchy."""
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 1, "total_matching": 1,
                "returned": 1, "truncated": False,
                "not_found": [], "results": [self._SAMPLE_ORG],
            },
        ):
            result = await tool_fns["list_organisms"](mock_ctx)
        org = result.results[0]
        for col in ["organism_name", "genus", "species", "strain", "clade",
                     "ncbi_taxon_id", "gene_count", "publication_count",
                     "experiment_count", "treatment_types", "omics_types"]:
            assert hasattr(org, col)

    @pytest.mark.asyncio
    async def test_expected_columns_verbose(self, tool_fns, mock_ctx):
        """Verbose result includes taxonomy hierarchy fields."""
        verbose_org = {**self._SAMPLE_ORG,
                       "family": "Prochlorococcaceae", "order": "Synechococcales",
                       "tax_class": "Cyanophyceae", "phylum": "Cyanobacteriota",
                       "kingdom": "Bacillati", "superkingdom": "Bacteria",
                       "lineage": "cellular organisms; Bacteria; ..."}
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 1, "total_matching": 1,
                "returned": 1, "truncated": False,
                "not_found": [], "results": [verbose_org],
            },
        ):
            result = await tool_fns["list_organisms"](mock_ctx, verbose=True)
        org = result.results[0]
        assert org.family == "Prochlorococcaceae"
        assert org.lineage == "cellular organisms; Bacteria; ..."

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, mock_ctx):
        """Empty results return envelope with total_entries=0."""
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 0, "total_matching": 0,
                "returned": 0, "truncated": False,
                "not_found": [], "results": [],
            },
        ):
            result = await tool_fns["list_organisms"](mock_ctx)
        assert result.total_entries == 0
        assert result.total_matching == 0
        assert result.returned == 0
        assert result.truncated is False
        assert result.results == []

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, mock_ctx):
        """returned == len(results), truncated == (total > returned)."""
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 2, "total_matching": 2,
                "returned": 2, "truncated": False,
                "not_found": [],
                "results": [self._SAMPLE_ORG, self._SAMPLE_ORG],
            },
        ):
            result = await tool_fns["list_organisms"](mock_ctx)
        assert result.returned == 2
        assert result.truncated is False  # 2 == 2

    @pytest.mark.asyncio
    async def test_offset_passed_to_api(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 10, "total_matching": 10, "returned": 2,
                "truncated": True, "offset": 5, "not_found": [], "results": [],
            },
        ) as mock_api:
            await tool_fns["list_organisms"](mock_ctx, offset=5)
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args.kwargs if mock_api.call_args.kwargs else {}
        assert call_kwargs.get("offset") == 5

    @pytest.mark.asyncio
    async def test_organism_names_forwarded(self, tool_fns, mock_ctx):
        """organism_names is forwarded to the api call verbatim."""
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 32, "total_matching": 1, "returned": 1,
                "truncated": False, "not_found": [],
                "results": [self._SAMPLE_ORG],
            },
        ) as mock_api:
            await tool_fns["list_organisms"](
                mock_ctx, organism_names=["Prochlorococcus MED4"],
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs.get("organism_names") == ["Prochlorococcus MED4"]

    @pytest.mark.asyncio
    async def test_summary_forwarded(self, tool_fns, mock_ctx):
        """summary flag is forwarded to the api call."""
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 32, "total_matching": 32, "returned": 0,
                "truncated": True, "not_found": [], "results": [],
            },
        ) as mock_api:
            await tool_fns["list_organisms"](mock_ctx, summary=True)
        kwargs = mock_api.call_args.kwargs
        assert kwargs.get("summary") is True

    @pytest.mark.asyncio
    async def test_unknown_input_populates_not_found(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 32, "total_matching": 1, "returned": 1,
                "truncated": False, "not_found": ["Bogus Org"],
                "results": [self._SAMPLE_ORG],
            },
        ):
            result = await tool_fns["list_organisms"](
                mock_ctx,
                organism_names=["Prochlorococcus MED4", "Bogus Org"],
            )
        assert result.not_found == ["Bogus Org"]
        assert result.total_matching == 1
        assert result.total_entries == 32

    @pytest.mark.asyncio
    async def test_compartment_forwarded(self, tool_fns, mock_ctx):
        """compartment param is forwarded to the api call."""
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 5, "total_matching": 3, "returned": 3,
                "truncated": False, "not_found": [], "results": [],
                "by_value_kind": [], "by_metric_type": [], "by_compartment": [],
            },
        ) as mock_api:
            await tool_fns["list_organisms"](mock_ctx, compartment="vesicle")
        kwargs = mock_api.call_args.kwargs
        assert kwargs.get("compartment") == "vesicle"

    @pytest.mark.asyncio
    async def test_dm_rollup_envelope_keys_present(self, tool_fns, mock_ctx):
        """Response model includes by_value_kind, by_metric_type, by_compartment."""
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 2, "total_matching": 2, "returned": 0,
                "truncated": True, "not_found": [], "results": [],
                "by_value_kind": [{"value_kind": "numeric", "count": 5}],
                "by_metric_type": [{"metric_type": "damping_ratio", "count": 3}],
                "by_compartment": [{"compartment": "whole_cell", "count": 2}],
            },
        ):
            result = await tool_fns["list_organisms"](mock_ctx, summary=True)
        assert len(result.by_value_kind) == 1
        assert result.by_value_kind[0].value_kind == "numeric"
        assert result.by_value_kind[0].count == 5
        assert len(result.by_metric_type) == 1
        assert result.by_metric_type[0].metric_type == "damping_ratio"
        assert result.by_metric_type[0].count == 3
        assert len(result.by_compartment) == 1
        assert result.by_compartment[0].compartment == "whole_cell"
        assert result.by_compartment[0].count == 2

    @pytest.mark.asyncio
    async def test_per_row_dm_fields_present(self, tool_fns, mock_ctx):
        """Each result row includes derived_metric_count, derived_metric_value_kinds, compartments."""
        sample_org_with_dm = {
            **self._SAMPLE_ORG,
            "derived_metric_count": 7,
            "derived_metric_value_kinds": ["numeric", "boolean"],
            "compartments": ["whole_cell"],
        }
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 1, "total_matching": 1, "returned": 1,
                "truncated": False, "not_found": [], "results": [sample_org_with_dm],
                "by_value_kind": [], "by_metric_type": [], "by_compartment": [],
            },
        ):
            result = await tool_fns["list_organisms"](mock_ctx)
        org = result.results[0]
        assert org.derived_metric_count == 7
        assert org.derived_metric_value_kinds == ["numeric", "boolean"]
        assert org.compartments == ["whole_cell"]

    @pytest.mark.asyncio
    async def test_per_row_chemistry_fields_present(self, tool_fns, mock_ctx):
        """Each result row includes reaction_count and
        catalyzed_metabolite_count (catalysis-arm rename, KG-SYNC-001)."""
        sample_org_with_chem = {
            **self._SAMPLE_ORG,
            "reaction_count": 943,
            "catalyzed_metabolite_count": 1039,
        }
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 1, "total_matching": 1, "returned": 1,
                "truncated": False, "not_found": [], "results": [sample_org_with_chem],
                "by_value_kind": [], "by_metric_type": [], "by_compartment": [],
                "top_metabolic_capability": [],
            },
        ):
            result = await tool_fns["list_organisms"](mock_ctx)
        org = result.results[0]
        assert org.reaction_count == 943
        assert org.catalyzed_metabolite_count == 1039

    @pytest.mark.asyncio
    async def test_top_metabolic_capability_envelope(self, tool_fns, mock_ctx):
        """Response includes top_metabolic_capability rollup with typed entries."""
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 2, "total_matching": 2, "returned": 0,
                "truncated": True, "not_found": [], "results": [],
                "by_value_kind": [], "by_metric_type": [], "by_compartment": [],
                "top_metabolic_capability": [
                    {"organism_name": "Alteromonas macleodii EZ55",
                     "reaction_count": 1348,
                     "catalyzed_metabolite_count": 1428,
                     "transported_metabolite_count": 95},
                    {"organism_name": "Prochlorococcus MED4",
                     "reaction_count": 943,
                     "catalyzed_metabolite_count": 1039,
                     "transported_metabolite_count": 120},
                ],
            },
        ):
            result = await tool_fns["list_organisms"](mock_ctx, summary=True)
        assert len(result.top_metabolic_capability) == 2
        top = result.top_metabolic_capability[0]
        assert top.organism_name == "Alteromonas macleodii EZ55"
        assert top.reaction_count == 1348
        assert top.catalyzed_metabolite_count == 1428
        # substrate_depth migration: entries carry transported_metabolite_count
        # (ranking unchanged — EZ55 leads on catalyzed_metabolite_count)
        assert top.transported_metabolite_count == 95
        assert result.top_metabolic_capability[1].transported_metabolite_count == 120

    @pytest.mark.asyncio
    async def test_row_transported_metabolite_count(self, tool_fns, mock_ctx):
        """substrate_depth migration: OrganismResult gains
        transported_metabolite_count (deepest-attachment transport breadth)."""
        sample = {
            **self._SAMPLE_ORG,
            "reaction_count": 943,
            "catalyzed_metabolite_count": 1039,
            "transported_metabolite_count": 120,
        }
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 1, "total_matching": 1, "returned": 1,
                "truncated": False, "not_found": [], "results": [sample],
                "by_value_kind": [], "by_metric_type": [], "by_compartment": [],
                "top_metabolic_capability": [],
            },
        ):
            result = await tool_fns["list_organisms"](mock_ctx)
        assert result.results[0].transported_metabolite_count == 120


# ---------------------------------------------------------------------------
# resolve_gene
# ---------------------------------------------------------------------------
class TestResolveGeneWrapper:
    @pytest.mark.asyncio
    async def test_single_match_returns_response(self, tool_fns, mock_ctx):
        """Mock API returns single result, verify response model fields."""
        with patch(
            "multiomics_explorer.api.functions.resolve_gene",
            return_value={
                "total_matching": 1, "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 1}], "returned": 1, "truncated": False,
                "results": [
                    {"locus_tag": "PMM0001", "gene_name": "dnaN",
                     "product": "DNA pol III beta",
                     "organism_name": "Prochlorococcus MED4"},
                ],
            },
        ):
            result = await tool_fns["resolve_gene"](mock_ctx, identifier="PMM0001")

        assert result.total_matching == 1
        assert result.returned == 1
        assert result.truncated is False
        assert len(result.results) == 1
        r = result.results[0]
        assert r.locus_tag == "PMM0001"
        assert r.gene_name == "dnaN"
        assert r.product == "DNA pol III beta"
        assert r.organism_name == "Prochlorococcus MED4"

    @pytest.mark.asyncio
    async def test_not_found_empty_results(self, tool_fns, mock_ctx):
        """Mock API returns no results, verify empty response."""
        with patch(
            "multiomics_explorer.api.functions.resolve_gene",
            return_value={"total_matching": 0, "by_organism": [], "returned": 0, "truncated": False, "results": []},
        ):
            result = await tool_fns["resolve_gene"](mock_ctx, identifier="FAKE_GENE")

        assert result.total_matching == 0
        assert result.returned == 0
        assert result.results == []

    @pytest.mark.asyncio
    async def test_summary_param_forwarded(self, tool_fns, mock_ctx):
        """backlog 2b.7: resolve_gene accepts summary= and threads it to the api."""
        with patch(
            "multiomics_explorer.api.functions.resolve_gene",
            return_value={"total_matching": 3, "by_organism": [], "returned": 0,
                          "offset": 0, "truncated": True, "results": []},
        ) as m:
            result = await tool_fns["resolve_gene"](
                mock_ctx, identifier="dnaN", summary=True,
            )
        assert m.call_args.kwargs["summary"] is True
        assert result.results == [] and result.truncated is True

    @pytest.mark.asyncio
    async def test_multi_match_flat_list(self, tool_fns, mock_ctx):
        """Multiple results from different organisms are a flat list, not grouped."""
        with patch(
            "multiomics_explorer.api.functions.resolve_gene",
            return_value={
                "total_matching": 3, "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 1}, {"organism_name": "Prochlorococcus MIT9312", "count": 1}, {"organism_name": "Synechococcus WH8102", "count": 1}], "returned": 3, "truncated": False,
                "results": [
                    {"locus_tag": "PMM0001", "gene_name": "dnaN",
                     "product": "p1", "organism_name": "Prochlorococcus MED4"},
                    {"locus_tag": "PMT9312_0001", "gene_name": "dnaN",
                     "product": "p2", "organism_name": "Prochlorococcus MIT9312"},
                    {"locus_tag": "SYNW0305", "gene_name": None,
                     "product": "p3", "organism_name": "Synechococcus WH8102"},
                ],
            },
        ):
            result = await tool_fns["resolve_gene"](mock_ctx, identifier="dnaN")

        assert result.total_matching == 3
        assert result.returned == 3
        assert len(result.results) == 3
        # Flat list — each entry has organism_name as an attribute
        organisms = {r.organism_name for r in result.results}
        assert organisms == {"Prochlorococcus MED4", "Prochlorococcus MIT9312", "Synechococcus WH8102"}

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        """Verify identifier, organism, limit are all passed through to API."""
        with patch(
            "multiomics_explorer.api.functions.resolve_gene",
            return_value={"total_matching": 0, "by_organism": [], "returned": 0, "truncated": False, "results": []},
        ) as mock_api:
            await tool_fns["resolve_gene"](
                mock_ctx, identifier="dnaN", organism="MED4", limit=10,
            )

        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args
        assert call_kwargs.args[0] == "dnaN" or call_kwargs.kwargs.get("identifier") == "dnaN"
        assert call_kwargs.kwargs["organism"] == "MED4"
        assert call_kwargs.kwargs["limit"] == 10

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, mock_ctx):
        """When total_matching > returned, truncated=True."""
        with patch(
            "multiomics_explorer.api.functions.resolve_gene",
            return_value={
                "total_matching": 5, "by_organism": [{"organism_name": "Org1", "count": 3}, {"organism_name": "Org2", "count": 2}], "returned": 2, "truncated": True,
                "results": [
                    {"locus_tag": "PMM0001", "gene_name": "a",
                     "product": "p1", "organism_name": "Org1"},
                    {"locus_tag": "PMM0002", "gene_name": "b",
                     "product": "p2", "organism_name": "Org2"},
                ],
            },
        ):
            result = await tool_fns["resolve_gene"](mock_ctx, identifier="dnaN")

        assert result.total_matching == 5
        assert result.returned == 2
        assert result.truncated is True

    @pytest.mark.asyncio
    async def test_empty_identifier_raises_tool_error(self, tool_fns, mock_ctx):
        """ValueError from API is converted to ToolError."""
        from fastmcp.exceptions import ToolError

        with patch(
            "multiomics_explorer.api.functions.resolve_gene",
            side_effect=ValueError("identifier must not be empty."),
        ):
            with pytest.raises(ToolError):
                await tool_fns["resolve_gene"](mock_ctx, identifier="")

    @pytest.mark.asyncio
    async def test_generic_error_raises_tool_error(self, tool_fns, mock_ctx):
        """RuntimeError from API is converted to ToolError."""
        from fastmcp.exceptions import ToolError

        with patch(
            "multiomics_explorer.api.functions.resolve_gene",
            side_effect=RuntimeError("timeout"),
        ):
            with pytest.raises(ToolError, match="Error in resolve_gene"):
                await tool_fns["resolve_gene"](mock_ctx, identifier="PMM0001")

    @pytest.mark.asyncio
    async def test_offset_passed_to_api(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.resolve_gene",
            return_value={
                "total_matching": 10, "by_organism": [], "returned": 2,
                "truncated": True, "offset": 5, "results": [],
            },
        ) as mock_api:
            await tool_fns["resolve_gene"](mock_ctx, identifier="x", offset=5)
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args.kwargs if mock_api.call_args.kwargs else {}
        assert call_kwargs.get("offset") == 5 or (len(mock_api.call_args.args) > 3 and mock_api.call_args.args[3] == 5)


# ---------------------------------------------------------------------------
# genes_by_function
# ---------------------------------------------------------------------------
class TestGenesByFunctionWrapper:
    _SAMPLE_API_RETURN = {
        "total_search_hits": 100,
        "total_matching": 5,
        "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 3},
                        {"organism_name": "Synechococcus WH8102", "count": 2}],
        "by_category": [{"category": "DNA replication", "count": 3},
                        {"category": "Photosynthesis", "count": 2}],
        "score_max": 8.5,
        "score_median": 4.2,
        "returned": 2,
        "truncated": True,
        "results": [
            {"locus_tag": "PMM0001", "gene_name": "dnaN",
             "product": "DNA polymerase III subunit beta",
             "organism_name": "Prochlorococcus MED4",
             "gene_category": "DNA replication",
             "annotation_quality": 3, "score": 5.0},
            {"locus_tag": "SYNW0305", "gene_name": "ftsH1",
             "product": "ATP-dependent metalloprotease FtsH",
             "organism_name": "Synechococcus WH8102",
             "gene_category": None,
             "annotation_quality": 2, "score": 3.5},
        ],
    }

    @pytest.mark.asyncio
    async def test_warnings_default_empty_when_missing(self, tool_fns, mock_ctx):
        """api envelope without a `warnings` key -> response.warnings == []
        (llm-review 2b.3)."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_function",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ):
            result = await tool_fns["genes_by_function"](
                mock_ctx, search_text="DNA polymerase")
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_warnings_forwarded_when_present(self, tool_fns, mock_ctx):
        """api envelope with warnings=["x"] -> response.warnings == ["x"]
        (proves the constructor wiring, not just the Pydantic default;
        llm-review 2b.3)."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_function",
            return_value={
                **self._SAMPLE_API_RETURN, "results": [], "returned": 0,
                "warnings": ["x"],
            },
        ):
            result = await tool_fns["genes_by_function"](
                mock_ctx, search_text="DNA polymerase")
        assert result.warnings == ["x"]

    @pytest.mark.asyncio
    async def test_returns_pydantic_envelope(self, tool_fns, mock_ctx):
        """Response has total_search_hits, total_matching, by_organism, by_category, score_max, score_median, returned, truncated, results."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_function",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["genes_by_function"](
                mock_ctx, search_text="DNA polymerase",
            )
        assert result.total_search_hits == 100
        assert result.total_matching == 5
        assert result.returned == 2
        assert result.truncated is True
        assert result.score_max == 8.5
        assert result.score_median == 4.2
        assert len(result.by_organism) == 2
        assert result.by_organism[0].organism_name == "Prochlorococcus MED4"
        assert len(result.by_category) == 2
        assert len(result.results) == 2
        r = result.results[0]
        assert r.locus_tag == "PMM0001"
        assert r.gene_name == "dnaN"
        assert r.gene_category == "DNA replication"

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, mock_ctx):
        """When api returns no matches."""
        empty_return = {
            **self._SAMPLE_API_RETURN,
            "total_search_hits": 50,
            "total_matching": 0,
            "by_organism": [],
            "by_category": [],
            "score_max": None,
            "score_median": None,
            "returned": 0,
            "truncated": False,
            "results": [],
        }
        with patch(
            "multiomics_explorer.api.functions.genes_by_function",
            return_value=empty_return,
        ):
            result = await tool_fns["genes_by_function"](
                mock_ctx, search_text="nonexistent",
            )
        assert result.total_matching == 0
        assert result.returned == 0
        assert result.results == []

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        """All params passed through to api."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_function",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["genes_by_function"](
                mock_ctx,
                search_text="photosystem",
                organism="MED4",
                gene_categories=["Photosynthesis"],
                min_quality=2,
                summary=True,
                verbose=True,
                limit=10,
            )
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args
        assert call_kwargs.args[0] == "photosystem"
        assert call_kwargs.kwargs["organism"] == "MED4"
        assert call_kwargs.kwargs["gene_categories"] == ["Photosynthesis"]
        assert call_kwargs.kwargs["min_quality"] == 2
        assert call_kwargs.kwargs["summary"] is True
        assert call_kwargs.kwargs["verbose"] is True
        assert call_kwargs.kwargs["limit"] == 10

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, mock_ctx):
        """returned/truncated from api are preserved when total_matching > returned."""
        truncated_return = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 50,
            "returned": 5,
            "truncated": True,
        }
        with patch(
            "multiomics_explorer.api.functions.genes_by_function",
            return_value=truncated_return,
        ):
            result = await tool_fns["genes_by_function"](
                mock_ctx, search_text="photosystem",
            )
        assert result.total_matching == 50
        assert result.returned == 5
        assert result.truncated is True

    @pytest.mark.asyncio
    async def test_error_raises_tool_error(self, tool_fns, mock_ctx):
        """Exception from API is converted to ToolError."""
        from fastmcp.exceptions import ToolError

        with patch(
            "multiomics_explorer.api.functions.genes_by_function",
            side_effect=Exception("something broke"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["genes_by_function"](
                    mock_ctx, search_text="test",
                )

    @pytest.mark.asyncio
    async def test_offset_passed_to_api(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_function",
            return_value={**self._SAMPLE_API_RETURN, "offset": 5},
        ) as mock_api:
            await tool_fns["genes_by_function"](mock_ctx, search_text="dna", offset=5)
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args.kwargs if mock_api.call_args.kwargs else {}
        assert call_kwargs.get("offset") == 5


# ---------------------------------------------------------------------------
# gene_overview
# ---------------------------------------------------------------------------
class TestGeneOverviewWrapper:
    _SAMPLE_API_RETURN = {
        "total_matching": 2,
        "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 1},
                        {"organism_name": "Alteromonas EZ55", "count": 1}],
        "by_category": [{"category": "DNA replication", "count": 1},
                        {"category": "Unknown", "count": 1}],
        "by_annotation_type": [{"annotation_type": "go_bp", "count": 1}],
        "by_annotation_state": [
            {"annotation_state": "informative_multi", "count": 1},
            {"annotation_state": "no_evidence", "count": 1},
        ],
        "has_expression": 1,
        "has_significant_expression": 1,
        "has_orthologs": 2,
        "has_clusters": 1,
        "has_derived_metrics": 1,
        "returned": 2,
        "truncated": False,
        "not_found": [],
        "results": [
            {"locus_tag": "PMM1428", "gene_name": "test", "product": "test product",
             "gene_category": "DNA replication", "annotation_quality": 3,
             "organism_name": "Prochlorococcus MED4",
             "annotation_types": ["go_bp"],
             "annotation_state": "informative_multi",
             "informative_annotation_types": ["go_mf", "pfam"],
             "expression_edge_count": 36,
             "significant_up_count": 3, "significant_down_count": 2, "closest_ortholog_group_size": 9,
             "closest_ortholog_genera": ["Prochlorococcus", "Synechococcus"],
             "cluster_membership_count": 2, "cluster_types": ["condition_comparison"],
             "derived_metric_count": 4, "derived_metric_value_kinds": ["boolean"]},
            {"locus_tag": "EZ55_00275", "gene_name": None, "product": "hypothetical",
             "gene_category": "Unknown", "annotation_quality": 0,
             "organism_name": "Alteromonas EZ55",
             "annotation_types": [],
             "annotation_state": "no_evidence",
             "informative_annotation_types": [],
             "expression_edge_count": 0,
             "significant_up_count": 0, "significant_down_count": 0, "closest_ortholog_group_size": 1,
             "closest_ortholog_genera": [],
             "cluster_membership_count": 0, "cluster_types": [],
             "derived_metric_count": 0, "derived_metric_value_kinds": []},
        ],
    }

    @pytest.mark.asyncio
    async def test_returns_pydantic_response(self, tool_fns, mock_ctx):
        """Response is a Pydantic model with envelope fields."""
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["PMM1428", "EZ55_00275"],
            )
        assert result.total_matching == 2
        assert result.returned == 2
        assert result.truncated is False
        assert len(result.results) == 2
        r = result.results[0]
        assert r.locus_tag == "PMM1428"
        assert r.expression_edge_count == 36
        assert len(result.by_organism) == 2
        assert result.by_organism[0].organism_name == "Prochlorococcus MED4"
        assert len(result.by_category) == 2
        assert len(result.by_annotation_type) == 1
        assert result.has_expression == 1
        assert result.has_orthologs == 2

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, mock_ctx):
        """When no genes found, not_found populated."""
        empty_return = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 0,
            "by_organism": [],
            "by_category": [],
            "by_annotation_type": [],
            "has_expression": 0,
            "has_significant_expression": 0,
            "has_orthologs": 0,
            "returned": 0,
            "truncated": False,
            "not_found": ["FAKE0001"],
            "results": [],
        }
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=empty_return,
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["FAKE0001"],
            )
        assert result.total_matching == 0
        assert result.returned == 0
        assert result.results == []
        assert result.not_found == ["FAKE0001"]

    @pytest.mark.asyncio
    async def test_case_mismatch_warning_passed_through(self, tool_fns, mock_ctx):
        """A not_found tag differing only by case (llm-review 2b.3) surfaces
        via `warnings`, not a second key."""
        case_mismatch_return = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 0,
            "by_organism": [], "by_category": [], "by_annotation_type": [],
            "has_expression": 0, "has_significant_expression": 0,
            "has_orthologs": 0, "returned": 0, "truncated": False,
            "not_found": ["pmm1428"],
            "warnings": ["pmm1428 not found; 'PMM1428' differs only by case"],
            "results": [],
        }
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=case_mismatch_return,
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["pmm1428"],
            )
        assert result.not_found == ["pmm1428"]
        assert result.warnings == [
            "pmm1428 not found; 'PMM1428' differs only by case"
        ]

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        """All params passed through to api."""
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["gene_overview"](
                mock_ctx,
                locus_tags=["PMM1428", "EZ55_00275"],
                summary=True,
                verbose=True,
                limit=10,
            )
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args
        assert call_kwargs.args[0] == ["PMM1428", "EZ55_00275"]
        assert call_kwargs.kwargs["summary"] is True
        assert call_kwargs.kwargs["verbose"] is True
        assert call_kwargs.kwargs["limit"] == 10

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, mock_ctx):
        """returned/truncated from api are preserved."""
        truncated_return = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 10,
            "returned": 2,
            "truncated": True,
        }
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=truncated_return,
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["PMM1428"],
            )
        assert result.total_matching == 10
        assert result.returned == 2
        assert result.truncated is True

    @pytest.mark.asyncio
    async def test_offset_passed_to_api(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value={**self._SAMPLE_API_RETURN, "offset": 5},
        ) as mock_api:
            await tool_fns["gene_overview"](mock_ctx, locus_tags=["PMM1428"], offset=5)
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args.kwargs if mock_api.call_args.kwargs else {}
        assert call_kwargs.get("offset") == 5

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "locus_tags, expected_limit",
        [
            (["PMM1428"], 25),  # single gene: floor of 25 applies
            (["PMM1428", "EZ55_00275"], 25),  # 2 genes: still under the floor
            ([f"PMM{i:04d}" for i in range(30)], 30),  # 30 genes: batch size wins
        ],
    )
    async def test_default_limit_resolved_from_batch_size(
        self, tool_fns, mock_ctx, locus_tags, expected_limit,
    ):
        """limit=None (default) resolves to max(25, len(locus_tags)) — the
        whole batch is returned unless it is smaller than the 25-row floor
        (llm-review 2b.2)."""
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["gene_overview"](mock_ctx, locus_tags=locus_tags)
        mock_api.assert_called_once()
        assert mock_api.call_args.kwargs["limit"] == expected_limit

    @pytest.mark.asyncio
    async def test_explicit_limit_overrides_batch_resolution(self, tool_fns, mock_ctx):
        """An explicit limit is forwarded as-is, not recomputed from batch size."""
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["gene_overview"](
                mock_ctx, locus_tags=[f"PMM{i:04d}" for i in range(30)], limit=3,
            )
        mock_api.assert_called_once()
        assert mock_api.call_args.kwargs["limit"] == 3


class TestGeneDetailsWrapper:
    @pytest.mark.asyncio
    async def test_returns_pydantic_model(self, tool_fns, mock_ctx):
        """V3: returns GeneDetailResponse Pydantic model."""
        gene_data = {"locus_tag": "PMM0001", "product": "test", "organism_name": "Prochlorococcus MED4"}
        with patch(
            "multiomics_explorer.api.functions.gene_details",
            return_value={
                "total_matching": 1, "returned": 1, "truncated": False,
                "not_found": [], "results": [gene_data],
            },
        ):
            result = await tool_fns["gene_details"](mock_ctx, locus_tags=["PMM0001"])
        assert hasattr(result, "total_matching")
        assert result.total_matching == 1
        assert result.results[0]["locus_tag"] == "PMM0001"

    @pytest.mark.asyncio
    async def test_not_found_in_envelope(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_details",
            return_value={
                "total_matching": 0, "returned": 0, "truncated": False,
                "not_found": ["FAKE"], "results": [],
            },
        ):
            result = await tool_fns["gene_details"](mock_ctx, locus_tags=["FAKE"])
        assert result.not_found == ["FAKE"]
        assert result.results == []

    @pytest.mark.asyncio
    async def test_offset_passed_to_api(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_details",
            return_value={
                "total_matching": 1, "returned": 1, "truncated": False,
                "offset": 5, "not_found": [], "results": [],
            },
        ) as mock_api:
            await tool_fns["gene_details"](mock_ctx, locus_tags=["PMM0001"], offset=5)
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args.kwargs if mock_api.call_args.kwargs else {}
        assert call_kwargs.get("offset") == 5

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "locus_tags, expected_limit",
        [
            (["PMM0001"], 25),
            (["PMM0001", "PMM0002"], 25),
            ([f"PMM{i:04d}" for i in range(30)], 30),
        ],
    )
    async def test_default_limit_resolved_from_batch_size(
        self, tool_fns, mock_ctx, locus_tags, expected_limit,
    ):
        """limit=None (default) resolves to max(25, len(locus_tags))
        (llm-review 2b.2)."""
        with patch(
            "multiomics_explorer.api.functions.gene_details",
            return_value={
                "total_matching": 0, "returned": 0, "truncated": False,
                "not_found": [], "results": [],
            },
        ) as mock_api:
            await tool_fns["gene_details"](mock_ctx, locus_tags=locus_tags)
        mock_api.assert_called_once()
        assert mock_api.call_args.kwargs["limit"] == expected_limit


# ---------------------------------------------------------------------------
# gene_homologs
# ---------------------------------------------------------------------------
class TestGeneHomologsWrapper:
    _SAMPLE_API_RETURN = {
        "total_matching": 2,
        "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 1},
                        {"organism_name": "Synechococcus WH8102", "count": 1}],
        "by_source": [{"source": "cyanorak", "count": 2}],
        "returned": 2,
        "truncated": False,
        "not_found": [],
        "no_groups": [],
        "top_cyanorak_roles": [],
        "top_cog_categories": [],
        "results": [
            {"locus_tag": "PMM0001", "organism_name": "Prochlorococcus MED4",
             "group_id": "cyanorak:CK_00000364", "consensus_gene_name": "dnaN",
             "consensus_product": "DNA polymerase III subunit beta",
             "taxonomic_level": "curated", "source": "cyanorak",
             "specificity_rank": 0},
            {"locus_tag": "SYNW0305", "organism_name": "Synechococcus WH8102",
             "group_id": "cyanorak:CK_00000364", "consensus_gene_name": "dnaN",
             "consensus_product": "DNA polymerase III subunit beta",
             "taxonomic_level": "curated", "source": "cyanorak",
             "specificity_rank": 0},
        ],
    }

    @pytest.mark.asyncio
    async def test_returns_response_envelope(self, tool_fns, mock_ctx):
        """Response has total_matching, by_organism, by_source, returned, truncated, results."""
        with patch(
            "multiomics_explorer.api.functions.gene_homologs",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["gene_homologs"](
                mock_ctx, locus_tags=["PMM0001"],
            )
        assert result.total_matching == 2
        assert result.returned == 2
        assert result.truncated is False
        assert len(result.results) == 2
        r = result.results[0]
        assert r.locus_tag == "PMM0001"
        assert r.group_id == "cyanorak:CK_00000364"
        assert r.consensus_gene_name == "dnaN"
        assert r.source == "cyanorak"

    @pytest.mark.asyncio
    async def test_summary_mode(self, tool_fns, mock_ctx):
        """summary=True returns results=[]."""
        summary_return = {
            **self._SAMPLE_API_RETURN,
            "returned": 0,
            "truncated": True,
            "results": [],
        }
        with patch(
            "multiomics_explorer.api.functions.gene_homologs",
            return_value=summary_return,
        ):
            result = await tool_fns["gene_homologs"](
                mock_ctx, locus_tags=["PMM0001"], summary=True,
            )
        assert result.returned == 0
        assert result.truncated is True
        assert result.results == []

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        """All params passed through to api."""
        with patch(
            "multiomics_explorer.api.functions.gene_homologs",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["gene_homologs"](
                mock_ctx,
                locus_tags=["PMM0001", "PMM0845"],
                source="cyanorak",
                taxonomic_level="curated",
                max_specificity_rank=0,
                summary=False,
                verbose=True,
                limit=10,
            )
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args
        assert call_kwargs.args[0] == ["PMM0001", "PMM0845"]
        assert call_kwargs.kwargs["source"] == "cyanorak"
        assert call_kwargs.kwargs["taxonomic_level"] == "curated"
        assert call_kwargs.kwargs["max_specificity_rank"] == 0
        assert call_kwargs.kwargs["summary"] is False
        assert call_kwargs.kwargs["verbose"] is True
        assert call_kwargs.kwargs["limit"] == 10

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, mock_ctx):
        """returned/truncated from api are preserved."""
        truncated_return = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 10,
            "returned": 2,
            "truncated": True,
        }
        with patch(
            "multiomics_explorer.api.functions.gene_homologs",
            return_value=truncated_return,
        ):
            result = await tool_fns["gene_homologs"](
                mock_ctx, locus_tags=["PMM0001"],
            )
        assert result.total_matching == 10
        assert result.returned == 2
        assert result.truncated is True

    @pytest.mark.asyncio
    async def test_not_found_and_no_groups(self, tool_fns, mock_ctx):
        """not_found and no_groups fields present in response."""
        data = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 0,
            "returned": 0,
            "truncated": False,
            "not_found": ["FAKE0001"],
            "no_groups": ["PMM9999"],
            "results": [],
        }
        with patch(
            "multiomics_explorer.api.functions.gene_homologs",
            return_value=data,
        ):
            result = await tool_fns["gene_homologs"](
                mock_ctx, locus_tags=["FAKE0001", "PMM9999"],
            )
        assert "FAKE0001" in result.not_found
        assert "PMM9999" in result.no_groups

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        """ValueError from API is converted to ToolError."""
        from fastmcp.exceptions import ToolError

        with patch(
            "multiomics_explorer.api.functions.gene_homologs",
            side_effect=ValueError("Invalid source 'bad'. Valid: ['cyanorak', 'eggnog']"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["gene_homologs"](
                    mock_ctx, locus_tags=["PMM0001"], source="bad",
                )

    @pytest.mark.asyncio
    async def test_offset_passed_to_api(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_homologs",
            return_value={**self._SAMPLE_API_RETURN, "offset": 5},
        ) as mock_api:
            await tool_fns["gene_homologs"](mock_ctx, locus_tags=["PMM0001"], offset=5)
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args.kwargs if mock_api.call_args.kwargs else {}
        assert call_kwargs.get("offset") == 5

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "locus_tags, expected_limit",
        [
            (["PMM0001"], 25),  # 1 gene * 5 groups/gene = 5, floor of 25 wins
            (["PMM0001", "PMM0002"], 25),  # 2 * 5 = 10, still under the floor
            ([f"PMM{i:04d}" for i in range(10)], 50),  # 10 * 5 = 50, batch wins
        ],
    )
    async def test_default_limit_resolved_from_batch_size(
        self, tool_fns, mock_ctx, locus_tags, expected_limit,
    ):
        """limit=None (default) resolves to max(25, len(locus_tags) * 5) —
        the K=5 fan-out models a gene typically belonging to 1-3 groups per
        source, with headroom (llm-review 2b.2)."""
        with patch(
            "multiomics_explorer.api.functions.gene_homologs",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["gene_homologs"](mock_ctx, locus_tags=locus_tags)
        mock_api.assert_called_once()
        assert mock_api.call_args.kwargs["limit"] == expected_limit

    @pytest.mark.asyncio
    async def test_ontology_summary_in_response(self, tool_fns, mock_ctx):
        api_return = {
            "total_matching": 3,
            "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 3}],
            "by_source": [{"source": "cyanorak", "count": 2}],
            "returned": 0,
            "truncated": True,
            "not_found": [],
            "no_groups": [],
            "top_cyanorak_roles": [{"id": "cyanorak.role:G.3", "name": "Energy", "count": 2}],
            "top_cog_categories": [],
            "results": [],
        }
        with patch(
            "multiomics_explorer.api.functions.gene_homologs",
            return_value=api_return,
        ):
            result = await tool_fns["gene_homologs"](
                mock_ctx, locus_tags=["PMM0845"], summary=True,
            )
        assert len(result.top_cyanorak_roles) == 1
        assert result.top_cyanorak_roles[0].id == "cyanorak.role:G.3"


# ---------------------------------------------------------------------------
# run_cypher
# ---------------------------------------------------------------------------

_CYPHER_MOD = "multiomics_explorer.api.functions"


def _patch_cyver_valid(sv_cls, schv_cls, pv_cls):
    sv_cls.return_value.validate.return_value = (True, [])
    schv_cls.return_value.validate.return_value = (1.0, [])
    pv_cls.return_value.validate.return_value = (1.0, [])


class TestRunCypherWrapper:
    @pytest.mark.asyncio
    async def test_returns_response_envelope(self, tool_fns, mock_ctx):
        _conn_from(mock_ctx).execute_query.return_value = [{"n": 1}]
        with patch(f"{_CYPHER_MOD}.SyntaxValidator") as sv, \
             patch(f"{_CYPHER_MOD}.SchemaValidator") as schv, \
             patch(f"{_CYPHER_MOD}.PropertiesValidator") as pv:
            _patch_cyver_valid(sv, schv, pv)
            response = await tool_fns["run_cypher"](mock_ctx, query="MATCH (n) RETURN n")
        assert hasattr(response, "returned")
        assert hasattr(response, "truncated")
        assert hasattr(response, "warnings")
        assert hasattr(response, "results")

    @pytest.mark.asyncio
    async def test_write_blocked_raises_tool_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        with pytest.raises(ToolError, match="Write operations"):
            await tool_fns["run_cypher"](mock_ctx, query="CREATE (n:Gene {name: 'x'})")
        _conn_from(mock_ctx).execute_query.assert_not_called()

    @pytest.mark.asyncio
    async def test_syntax_error_raises_tool_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        with patch(f"{_CYPHER_MOD}.SyntaxValidator") as sv:
            sv.return_value.validate.return_value = (False, [{"description": "Invalid input 'MATC'"}])
            with pytest.raises(ToolError, match="Syntax error"):
                await tool_fns["run_cypher"](mock_ctx, query="MATC (n) RETURNN n")

    @pytest.mark.asyncio
    async def test_cyver_exception_raises_tool_error(self, tool_fns, mock_ctx):
        """CyVer validator throwing an unexpected exception surfaces as ToolError."""
        from fastmcp.exceptions import ToolError
        with patch(f"{_CYPHER_MOD}.SyntaxValidator") as sv:
            sv.return_value.validate.side_effect = RuntimeError("CyVer internal error")
            with pytest.raises(ToolError):
                await tool_fns["run_cypher"](mock_ctx, query="MATCH (n) RETURN n")

    @pytest.mark.asyncio
    async def test_limit_forwarded(self, tool_fns, mock_ctx):
        _conn_from(mock_ctx).execute_query.return_value = []
        with patch(f"{_CYPHER_MOD}.SyntaxValidator") as sv, \
             patch(f"{_CYPHER_MOD}.SchemaValidator") as schv, \
             patch(f"{_CYPHER_MOD}.PropertiesValidator") as pv:
            _patch_cyver_valid(sv, schv, pv)
            await tool_fns["run_cypher"](mock_ctx, query="MATCH (n) RETURN n", limit=10)
        called_query = _conn_from(mock_ctx).execute_query.call_args[0][0]
        assert "LIMIT 10" in called_query

    @pytest.mark.asyncio
    async def test_warnings_in_response(self, tool_fns, mock_ctx):
        _conn_from(mock_ctx).execute_query.return_value = []
        with patch(f"{_CYPHER_MOD}.SyntaxValidator") as sv, \
             patch(f"{_CYPHER_MOD}.SchemaValidator") as schv, \
             patch(f"{_CYPHER_MOD}.PropertiesValidator") as pv:
            sv.return_value.validate.return_value = (True, [])
            schv.return_value.validate.return_value = (0.5, [{"description": "Label Foo not in database"}])
            pv.return_value.validate.return_value = (1.0, [])
            response = await tool_fns["run_cypher"](mock_ctx, query="MATCH (n:Foo) RETURN n")
        assert response.warnings == ["Label Foo not in database"]

    @pytest.mark.asyncio
    async def test_empty_warnings_when_valid(self, tool_fns, mock_ctx):
        _conn_from(mock_ctx).execute_query.return_value = [{"n": 1}]
        with patch(f"{_CYPHER_MOD}.SyntaxValidator") as sv, \
             patch(f"{_CYPHER_MOD}.SchemaValidator") as schv, \
             patch(f"{_CYPHER_MOD}.PropertiesValidator") as pv:
            _patch_cyver_valid(sv, schv, pv)
            response = await tool_fns["run_cypher"](mock_ctx, query="MATCH (n) RETURN n")
        assert response.warnings == []

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, mock_ctx):
        _conn_from(mock_ctx).execute_query.return_value = []
        with patch(f"{_CYPHER_MOD}.SyntaxValidator") as sv, \
             patch(f"{_CYPHER_MOD}.SchemaValidator") as schv, \
             patch(f"{_CYPHER_MOD}.PropertiesValidator") as pv:
            _patch_cyver_valid(sv, schv, pv)
            response = await tool_fns["run_cypher"](mock_ctx, query="MATCH (n:Fake) RETURN n")
        assert response.returned == 0
        assert response.results == []

    @pytest.mark.asyncio
    async def test_generic_error_raises_tool_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        with patch(f"{_CYPHER_MOD}.SyntaxValidator") as sv, \
             patch(f"{_CYPHER_MOD}.SchemaValidator") as schv, \
             patch(f"{_CYPHER_MOD}.PropertiesValidator") as pv:
            _patch_cyver_valid(sv, schv, pv)
            _conn_from(mock_ctx).execute_query.side_effect = RuntimeError("timeout")
            with pytest.raises(ToolError, match="Error in run_cypher"):
                await tool_fns["run_cypher"](mock_ctx, query="MATCH (n) RETURN n")


# ---------------------------------------------------------------------------
# search_ontology
# ---------------------------------------------------------------------------
class TestSearchOntologyWrapper:
    _SAMPLE_API_RETURN = {
        "total_entries": 847,
        "total_matching": 2,
        "score_max": 5.0,
        "score_median": 3.2,
        "returned": 2,
        "truncated": False,
        "results": [
            {"id": "go:0006260", "name": "DNA replication", "score": 5.0, "level": 5,
             "is_informative": True},
            {"id": "go:0006261", "name": "DNA-templated DNA replication", "score": 3.2, "level": 6,
             "is_informative": True},
        ],
    }

    @pytest.mark.asyncio
    async def test_returns_dict_envelope(self, tool_fns, mock_ctx):
        """Response has total_entries, total_matching, score_max, score_median, returned, truncated, results."""
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["search_ontology"](
                mock_ctx, search_text="replication", ontology="go_bp",
            )
        assert result.total_entries == 847
        assert result.total_matching == 2
        assert result.returned == 2
        assert result.truncated is False
        assert result.score_max == 5.0
        assert result.score_median == 3.2
        assert len(result.results) == 2
        r = result.results[0]
        assert r.id == "go:0006260"
        assert r.name == "DNA replication"
        assert r.score == 5.0

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, mock_ctx):
        """When api returns no matches."""
        empty_return = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 0,
            "score_max": None,
            "score_median": None,
            "returned": 0,
            "truncated": False,
            "results": [],
        }
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value=empty_return,
        ):
            result = await tool_fns["search_ontology"](
                mock_ctx, search_text="nonexistent", ontology="go_bp",
            )
        assert result.total_matching == 0
        assert result.returned == 0
        assert result.results == []

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        """All params passed through to api."""
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["search_ontology"](
                mock_ctx,
                search_text="replication",
                ontology="go_bp",
                summary=True,
                limit=10,
            )
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args
        assert call_kwargs.args[0] == "replication"
        assert call_kwargs.args[1] == "go_bp"
        assert call_kwargs.kwargs["summary"] is True
        assert call_kwargs.kwargs["limit"] == 10

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, mock_ctx):
        """returned/truncated from api are preserved when total_matching > returned."""
        truncated_return = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 50,
            "returned": 2,
            "truncated": True,
        }
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value=truncated_return,
        ):
            result = await tool_fns["search_ontology"](
                mock_ctx, search_text="replication", ontology="go_bp",
            )
        assert result.total_matching == 50
        assert result.returned == 2
        assert result.truncated is True

    @pytest.mark.asyncio
    async def test_invalid_ontology_raises_toolerror(self, tool_fns, mock_ctx):
        """ValueError from API is converted to ToolError."""
        from fastmcp.exceptions import ToolError

        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            side_effect=ValueError("Invalid ontology 'bad'"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["search_ontology"](
                    mock_ctx, search_text="test", ontology="bad",
                )

    @pytest.mark.asyncio
    async def test_offset_passed_to_api(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value={**self._SAMPLE_API_RETURN, "offset": 5},
        ) as mock_api:
            await tool_fns["search_ontology"](
                mock_ctx, search_text="replication", ontology="go_bp", offset=5,
            )
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args.kwargs if mock_api.call_args.kwargs else {}
        assert call_kwargs.get("offset") == 5


# ---------------------------------------------------------------------------
# genes_by_ontology
# ---------------------------------------------------------------------------
class TestGenesByOntologyWrapper:
    _SAMPLE_API_RETURN = {
        "ontology": "go_bp",
        "organism_name": "Prochlorococcus MED4",
        "total_matching": 410,
        "total_genes": 332,
        "total_terms": 8,
        "total_categories": 22,
        "genes_per_term_min": 5,
        "genes_per_term_median": 15.0,
        "genes_per_term_max": 152,
        "terms_per_gene_min": 1,
        "terms_per_gene_median": 1.0,
        "terms_per_gene_max": 4,
        "by_category": [{"category": "Stress", "count": 101}],
        "by_level": [
            {"level": 1, "n_terms": 8, "n_genes": 332, "row_count": 410}
        ],
        "top_terms": [
            {"term_id": "go:0050896",
             "term_name": "response to stimulus", "count": 152,
             "is_informative": True}
        ],
        "n_best_effort_terms": 1,
        "not_found": [],
        "wrong_ontology": [],
        "wrong_level": [],
        "filtered_out": [],
        "returned": 2,
        "offset": 0,
        "truncated": True,
        "results": [
            {"locus_tag": "PMM0001", "gene_name": "dnaN",
             "product": "DNA pol", "gene_category": "Replication",
             "term_id": "go:0050896",
             "term_name": "response to stimulus", "level": 1,
             "is_informative": True},
            {"locus_tag": "PMM0002", "gene_name": None,
             "product": None, "gene_category": None,
             "term_id": "go:0050896",
             "term_name": "response to stimulus", "level": 1,
             "is_informative": True},
        ],
    }

    @pytest.mark.asyncio
    async def test_wraps_api_result(self, tool_fns, mock_ctx):
        """Full envelope conversion to Pydantic, including by_level entries."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["genes_by_ontology"](
                mock_ctx,
                ontology="go_bp",
                organism="Prochlorococcus MED4",
                level=1,
            )
        assert result.ontology == "go_bp"
        assert result.organism_name == "Prochlorococcus MED4"
        assert result.total_matching == 410
        assert result.total_genes == 332
        assert result.total_terms == 8
        assert result.total_categories == 22
        assert result.genes_per_term_median == 15.0
        assert result.terms_per_gene_max == 4
        assert len(result.by_category) == 1
        assert result.by_category[0].category == "Stress"
        assert len(result.by_level) == 1
        assert result.by_level[0].level == 1
        assert result.by_level[0].n_terms == 8
        assert result.by_level[0].n_genes == 332
        assert result.by_level[0].row_count == 410
        assert len(result.top_terms) == 1
        assert result.top_terms[0].term_id == "go:0050896"
        assert result.top_terms[0].term_name == "response to stimulus"
        assert result.n_best_effort_terms == 1
        assert result.returned == 2
        assert result.truncated is True
        assert len(result.results) == 2

    @pytest.mark.asyncio
    async def test_resolved_aliases_passed_through(self, tool_fns, mock_ctx):
        """A coerced bare term_id (llm-review 2b.3) surfaces unchanged."""
        api_return = {
            **self._SAMPLE_API_RETURN,
            "resolved_aliases": {"ko00910": ["kegg.pathway:ko00910"]},
        }
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            return_value=api_return,
        ):
            result = await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="kegg", organism="Prochlorococcus MED4",
                term_ids=["ko00910"],
            )
        assert result.resolved_aliases == {"ko00910": ["kegg.pathway:ko00910"]}
        r0 = result.results[0]
        assert r0.locus_tag == "PMM0001"
        assert r0.gene_name == "dnaN"
        assert r0.term_id == "go:0050896"
        assert r0.level == 1

    @pytest.mark.asyncio
    async def test_default_limit_is_50(self, tool_fns, mock_ctx):
        """MCP default limit is 50 (llm-review 2b.2) — sized for a context
        window; the Python package defaults to unbounded (every row), which
        pathway_enrichment / cluster_enrichment rely on for TERM2GENE."""
        empty_return = {
            "ontology": "go_bp", "organism_name": "MED4",
            "total_matching": 0, "total_genes": 0, "total_terms": 0,
            "total_categories": 0,
            "genes_per_term_min": 0, "genes_per_term_median": 0.0,
            "genes_per_term_max": 0,
            "terms_per_gene_min": 0, "terms_per_gene_median": 0.0,
            "terms_per_gene_max": 0,
            "by_category": [], "by_level": [], "top_terms": [],
            "n_best_effort_terms": 0,
            "not_found": [], "wrong_ontology": [],
            "wrong_level": [], "filtered_out": [],
            "returned": 0, "offset": 0, "truncated": False, "results": [],
        }
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            return_value=empty_return,
        ) as mock_api:
            await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="go_bp", organism="MED4", level=1,
            )
        mock_api.assert_called_once()
        assert mock_api.call_args.kwargs["limit"] == 50

    @pytest.mark.asyncio
    async def test_sparse_level_is_best_effort(self, tool_fns, mock_ctx):
        """Verbose mode: True passes through; absent (None) acceptable."""
        resp = {
            "ontology": "go_bp", "organism_name": "MED4",
            "total_matching": 2, "total_genes": 2, "total_terms": 1,
            "total_categories": 1,
            "genes_per_term_min": 2, "genes_per_term_median": 2.0,
            "genes_per_term_max": 2,
            "terms_per_gene_min": 1, "terms_per_gene_median": 1.0,
            "terms_per_gene_max": 1,
            "by_category": [], "by_level": [], "top_terms": [],
            "n_best_effort_terms": 1,
            "not_found": [], "wrong_ontology": [], "wrong_level": [],
            "filtered_out": [],
            "returned": 2, "offset": 0, "truncated": False,
            "results": [
                {
                    "locus_tag": "PMM0001", "gene_name": None, "product": None,
                    "gene_category": None, "term_id": "go:0098754",
                    "term_name": "detoxification", "level": 1,
                    "is_informative": True,
                    "level_is_best_effort": True,  # sparse — only set when True
                },
                {
                    # Absent level_is_best_effort (None) is acceptable.
                    "locus_tag": "PMM0002", "gene_name": None, "product": None,
                    "gene_category": None, "term_id": "go:0098754",
                    "term_name": "detoxification", "level": 1,
                    "is_informative": True,
                },
            ],
        }
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            return_value=resp,
        ):
            result = await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="go_bp", organism="MED4", level=1,
                verbose=True,
            )
        assert result.results[0].level_is_best_effort is True
        assert result.results[1].level_is_best_effort is None

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        """All params passed through to api as kwargs."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["genes_by_ontology"](
                mock_ctx,
                ontology="go_bp",
                organism="MED4",
                level=2,
                term_ids=["go:0006260"],
                min_gene_set_size=3,
                max_gene_set_size=200,
                summary=True,
                verbose=True,
                limit=10,
                offset=5,
            )
        mock_api.assert_called_once()
        kwargs = mock_api.call_args.kwargs
        assert kwargs["ontology"] == "go_bp"
        assert kwargs["organism"] == "MED4"
        assert kwargs["level"] == 2
        assert kwargs["term_ids"] == ["go:0006260"]
        assert kwargs["min_gene_set_size"] == 3
        assert kwargs["max_gene_set_size"] == 200
        assert kwargs["summary"] is True
        assert kwargs["verbose"] is True
        assert kwargs["limit"] == 10
        assert kwargs["offset"] == 5

    @pytest.mark.asyncio
    async def test_invalid_ontology_raises_toolerror(self, tool_fns, mock_ctx):
        """ValueError from API is converted to ToolError."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            side_effect=ValueError("Invalid ontology 'bad'"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["genes_by_ontology"](
                    mock_ctx, ontology="go_bp", organism="MED4", level=1,
                )

    @pytest.mark.asyncio
    async def test_warning_emitted_on_validation_buckets(self, tool_fns, mock_ctx):
        """ctx.warning is emitted when wrong_ontology or wrong_level are non-empty."""
        resp = {
            **self._SAMPLE_API_RETURN,
            "wrong_ontology": ["ec:1.1.1.1"],
            "wrong_level": ["go:0050896"],
            "results": [],
            "returned": 0,
        }
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            return_value=resp,
        ):
            await tool_fns["genes_by_ontology"](
                mock_ctx,
                ontology="go_bp",
                organism="MED4",
                level=1,
                term_ids=["ec:1.1.1.1", "go:0050896"],
            )
        # Both warnings should have been emitted.
        warning_calls = [str(c) for c in mock_ctx.warning.call_args_list]
        assert any("wrong ontology" in c for c in warning_calls)
        assert any("wrong level" in c for c in warning_calls)

    def test_expected_tools_registration(self):
        assert "genes_by_ontology" in EXPECTED_TOOLS


# ---------------------------------------------------------------------------
# gene_ontology_terms
# ---------------------------------------------------------------------------
class TestGeneOntologyTermsWrapper:
    _SAMPLE_API_RETURN = {
        "total_matching": 2,
        "total_genes": 1,
        "total_terms": 2,
        "by_ontology": [{"ontology_type": "go_bp", "term_count": 2, "gene_count": 1}],
        "by_term": [{"term_id": "go:0006260", "term_name": "DNA replication",
                     "level": 5, "ontology_type": "go_bp", "count": 1}],
        "terms_per_gene_min": 2,
        "terms_per_gene_max": 2,
        "terms_per_gene_median": 2.0,
        "returned": 2,
        "truncated": False,
        "not_found": [],
        "no_terms": [],
        "results": [
            {"locus_tag": "PMM0001", "term_id": "go:0006260",
             "term_name": "DNA replication", "level": 5,
             "is_informative": True},
            {"locus_tag": "PMM0001", "term_id": "go:0006271",
             "term_name": "DNA strand elongation", "level": 6,
             "is_informative": True},
        ],
    }

    @pytest.mark.asyncio
    async def test_returns_pydantic_response(self, tool_fns, mock_ctx):
        """Response is a GeneOntologyTermsResponse Pydantic model."""
        with patch(
            "multiomics_explorer.api.functions.gene_ontology_terms",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["gene_ontology_terms"](
                mock_ctx, locus_tags=["PMM0001"], organism="MED4",
            )
        assert type(result).__name__ == "GeneOntologyTermsResponse"

    @pytest.mark.asyncio
    async def test_has_expected_fields(self, tool_fns, mock_ctx):
        """Response has total_matching, by_ontology, results, etc."""
        with patch(
            "multiomics_explorer.api.functions.gene_ontology_terms",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["gene_ontology_terms"](
                mock_ctx, locus_tags=["PMM0001"], organism="MED4",
            )
        assert result.total_matching == 2
        assert result.total_genes == 1
        assert result.total_terms == 2
        assert result.returned == 2
        assert result.truncated is False
        assert len(result.by_ontology) == 1
        assert result.by_ontology[0].ontology_type == "go_bp"
        assert result.by_ontology[0].term_count == 2
        assert result.by_ontology[0].gene_count == 1
        assert len(result.by_term) == 1
        assert result.by_term[0].term_id == "go:0006260"
        assert result.by_term[0].term_name == "DNA replication"
        assert result.by_term[0].level == 5
        assert result.terms_per_gene_min == 2
        assert result.terms_per_gene_max == 2
        assert result.terms_per_gene_median == 2.0
        assert result.not_found == []
        assert result.no_terms == []
        assert len(result.results) == 2
        r = result.results[0]
        assert r.locus_tag == "PMM0001"
        assert r.term_id == "go:0006260"
        assert r.term_name == "DNA replication"
        assert r.level == 5

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        """All params passed through to api."""
        with patch(
            "multiomics_explorer.api.functions.gene_ontology_terms",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["gene_ontology_terms"](
                mock_ctx,
                locus_tags=["PMM0001"],
                organism="MED4",
                ontology="go_bp",
                mode="leaf",
                level=3,
                tree=None,
                summary=True,
                verbose=True,
                limit=10,
            )
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args
        assert call_kwargs.args[0] == ["PMM0001"]
        assert call_kwargs.kwargs["organism"] == "MED4"
        assert call_kwargs.kwargs["ontology"] == "go_bp"
        assert call_kwargs.kwargs["mode"] == "leaf"
        assert call_kwargs.kwargs["level"] == 3
        assert call_kwargs.kwargs["summary"] is True
        assert call_kwargs.kwargs["verbose"] is True
        assert call_kwargs.kwargs["limit"] == 10

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, mock_ctx):
        """When no genes found, not_found populated."""
        empty_return = {
            "total_matching": 0,
            "total_genes": 0,
            "total_terms": 0,
            "by_ontology": [],
            "by_term": [],
            "terms_per_gene_min": 0,
            "terms_per_gene_max": 0,
            "terms_per_gene_median": 0.0,
            "returned": 0,
            "truncated": False,
            "not_found": ["FAKE0001"],
            "no_terms": [],
            "results": [],
        }
        with patch(
            "multiomics_explorer.api.functions.gene_ontology_terms",
            return_value=empty_return,
        ):
            result = await tool_fns["gene_ontology_terms"](
                mock_ctx, locus_tags=["FAKE0001"], organism="MED4",
            )
        assert result.total_matching == 0
        assert result.returned == 0
        assert result.results == []
        assert result.not_found == ["FAKE0001"]

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, mock_ctx):
        """returned < total_matching means truncated=True."""
        truncated_return = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 50,
            "returned": 2,
            "truncated": True,
        }
        with patch(
            "multiomics_explorer.api.functions.gene_ontology_terms",
            return_value=truncated_return,
        ):
            result = await tool_fns["gene_ontology_terms"](
                mock_ctx, locus_tags=["PMM0001"], organism="MED4",
            )
        assert result.total_matching == 50
        assert result.returned == 2
        assert result.truncated is True

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        """ValueError from API is converted to ToolError."""
        from fastmcp.exceptions import ToolError

        with patch(
            "multiomics_explorer.api.functions.gene_ontology_terms",
            side_effect=ValueError("Invalid ontology 'bad'"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["gene_ontology_terms"](
                    mock_ctx, locus_tags=["PMM0001"], organism="MED4", ontology="go_bp",
                )

    @pytest.mark.asyncio
    async def test_generic_error_raises_tool_error(self, tool_fns, mock_ctx):
        """Generic Exception from API is converted to ToolError."""
        from fastmcp.exceptions import ToolError

        with patch(
            "multiomics_explorer.api.functions.gene_ontology_terms",
            side_effect=RuntimeError("timeout"),
        ):
            with pytest.raises(ToolError, match="Error in gene_ontology_terms"):
                await tool_fns["gene_ontology_terms"](
                    mock_ctx, locus_tags=["PMM0001"], organism="MED4",
                )

    @pytest.mark.asyncio
    async def test_offset_passed_to_api(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_ontology_terms",
            return_value={**self._SAMPLE_API_RETURN, "offset": 5},
        ) as mock_api:
            await tool_fns["gene_ontology_terms"](mock_ctx, locus_tags=["PMM0001"], organism="MED4", offset=5)
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args.kwargs if mock_api.call_args.kwargs else {}
        assert call_kwargs.get("offset") == 5

    @pytest.mark.asyncio
    async def test_default_limit_is_50(self, tool_fns, mock_ctx):
        """MCP default limit is 50 (llm-review 2b.2), up from 5."""
        with patch(
            "multiomics_explorer.api.functions.gene_ontology_terms",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["gene_ontology_terms"](
                mock_ctx, locus_tags=["PMM0001"], organism="MED4",
            )
        mock_api.assert_called_once()
        assert mock_api.call_args.kwargs["limit"] == 50


# ---------------------------------------------------------------------------
# Error handling — all tools catch exceptions and return error strings
# ---------------------------------------------------------------------------
class TestErrorHandling:
    """Every MCP tool must catch ValueError and Exception, returning an error string."""

    @pytest.mark.asyncio
    async def test_list_filter_values_generic_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            side_effect=RuntimeError("connection lost"),
        ):
            with pytest.raises(ToolError, match="Error in list_filter_values"):
                await tool_fns["list_filter_values"](mock_ctx)

    @pytest.mark.asyncio
    async def test_list_organisms_generic_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            side_effect=RuntimeError("timeout"),
        ):
            with pytest.raises(ToolError, match="Error in list_organisms"):
                await tool_fns["list_organisms"](mock_ctx)

    @pytest.mark.asyncio
    async def test_resolve_gene_value_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.resolve_gene",
            side_effect=ValueError("identifier must not be empty."),
        ):
            with pytest.raises(ToolError):
                await tool_fns["resolve_gene"](mock_ctx, identifier="")

    @pytest.mark.asyncio
    async def test_resolve_gene_generic_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.resolve_gene",
            side_effect=RuntimeError("timeout"),
        ):
            with pytest.raises(ToolError, match="Error in resolve_gene"):
                await tool_fns["resolve_gene"](mock_ctx, identifier="PMM0001")

    @pytest.mark.asyncio
    async def test_genes_by_function_value_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.genes_by_function",
            side_effect=ValueError("bad input"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["genes_by_function"](mock_ctx, search_text="test")

    @pytest.mark.asyncio
    async def test_genes_by_function_generic_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.genes_by_function",
            side_effect=RuntimeError("timeout"),
        ):
            with pytest.raises(ToolError, match="Error in genes_by_function"):
                await tool_fns["genes_by_function"](mock_ctx, search_text="test")

    @pytest.mark.asyncio
    async def test_gene_overview_generic_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            side_effect=RuntimeError("timeout"),
        ):
            with pytest.raises(ToolError, match="Error in gene_overview"):
                await tool_fns["gene_overview"](mock_ctx, locus_tags=["PMM0001"])

    @pytest.mark.asyncio
    async def test_gene_details_generic_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.gene_details",
            side_effect=RuntimeError("timeout"),
        ):
            with pytest.raises(ToolError, match="Error in gene_details"):
                await tool_fns["gene_details"](mock_ctx, locus_tags=["PMM0001"])

    @pytest.mark.asyncio
    async def test_gene_homologs_generic_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.gene_homologs",
            side_effect=RuntimeError("timeout"),
        ):
            with pytest.raises(ToolError, match="Error in gene_homologs"):
                await tool_fns["gene_homologs"](mock_ctx, locus_tags=["PMM0001"])

    @pytest.mark.asyncio
    async def test_gene_homologs_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        """gene_homologs ValueError is converted to ToolError."""
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.gene_homologs",
            side_effect=ValueError("Invalid source 'bad'. Valid: ['cyanorak', 'eggnog']"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["gene_homologs"](mock_ctx, locus_tags=["PMM0001"])

    @pytest.mark.asyncio
    async def test_search_ontology_value_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError

        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            side_effect=ValueError("Invalid ontology 'bad'"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["search_ontology"](
                    mock_ctx, search_text="test", ontology="bad",
                )

    @pytest.mark.asyncio
    async def test_genes_by_ontology_generic_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            side_effect=RuntimeError("timeout"),
        ):
            with pytest.raises(ToolError, match="Error in genes_by_ontology"):
                await tool_fns["genes_by_ontology"](
                    mock_ctx, ontology="go_bp", organism="MED4",
                    term_ids=["go:0006260"],
                )

    @pytest.mark.asyncio
    async def test_gene_ontology_terms_generic_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.gene_ontology_terms",
            side_effect=RuntimeError("timeout"),
        ):
            with pytest.raises(ToolError, match="Error in gene_ontology_terms"):
                await tool_fns["gene_ontology_terms"](
                    mock_ctx, locus_tags=["PMM0001"], organism="MED4",
                )


# ---------------------------------------------------------------------------
# list_publications
# ---------------------------------------------------------------------------
class TestListPublicationsWrapper:
    _SAMPLE_PUB = {
        "doi": "10.1234/a", "title": "Paper A",
        "authors": ["Author One"], "year": 2025,
        "journal": "J Test", "study_type": "RNA-seq",
        "organisms": ["Prochlorococcus MED4"],
        "experiment_count": 3, "treatment_types": ["coculture"],
        "omics_types": ["RNASEQ"],
    }

    @pytest.mark.asyncio
    async def test_warnings_default_empty_when_missing(self, tool_fns, mock_ctx):
        """api envelope without a `warnings` key -> response.warnings == []
        (llm-review 2b.3)."""
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={
                "total_entries": 1, "total_matching": 1,
                "by_organism": [], "by_treatment_type": [],
                "by_background_factors": [], "by_omics_type": [],
                "returned": 1, "truncated": False,
                "results": [self._SAMPLE_PUB],
            },
        ):
            result = await tool_fns["list_publications"](mock_ctx)
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_warnings_forwarded_when_present(self, tool_fns, mock_ctx):
        """api envelope with warnings=["x"] -> response.warnings == ["x"]
        (proves the constructor wiring, not just the Pydantic default;
        llm-review 2b.3)."""
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={
                "total_entries": 1, "total_matching": 1,
                "by_organism": [], "by_treatment_type": [],
                "by_background_factors": [], "by_omics_type": [],
                "returned": 1, "truncated": False,
                "results": [self._SAMPLE_PUB],
                "warnings": ["x"],
            },
        ):
            result = await tool_fns["list_publications"](mock_ctx)
        assert result.warnings == ["x"]

    @pytest.mark.asyncio
    async def test_summary_param_forwarded(self, tool_fns, mock_ctx):
        """backlog 2b.7: list_publications accepts summary= and threads it."""
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={
                "total_entries": 1, "total_matching": 1,
                "by_organism": [], "by_treatment_type": [],
                "by_background_factors": [], "by_omics_type": [],
                "returned": 0, "truncated": True, "results": [],
            },
        ) as m:
            result = await tool_fns["list_publications"](mock_ctx, summary=True)
        assert m.call_args.kwargs["summary"] is True
        assert result.results == [] and result.truncated is True

    @pytest.mark.asyncio
    async def test_returns_dict_envelope(self, tool_fns, mock_ctx):
        """Response has total_entries, total_matching, returned, truncated, results."""
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={
                "total_entries": 21,
                "total_matching": 21,
                "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 1}],
                "by_treatment_type": [{"treatment_type": "coculture", "count": 1}],
                "by_background_factors": [],
                "by_omics_type": [{"omics_type": "RNASEQ", "count": 1}],
                "returned": 1,
                "truncated": True,
                "results": [self._SAMPLE_PUB],
            },
        ):
            result = await tool_fns["list_publications"](mock_ctx)
        assert result.total_entries == 21
        assert result.total_matching == 21
        assert result.returned == 1
        assert result.truncated is True  # 21 > 1
        assert len(result.results) == 1

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, mock_ctx):
        """Empty results return envelope with returned=0."""
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={
                "total_entries": 21,
                "total_matching": 0,
                "by_organism": [], "by_treatment_type": [], "by_background_factors": [], "by_omics_type": [],
                "returned": 0,
                "truncated": False,
                "results": [],
            },
        ):
            result = await tool_fns["list_publications"](mock_ctx)
        assert result.returned == 0
        assert result.truncated is False
        assert result.results == []

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        """All params passed through to api."""
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={"total_entries": 0, "total_matching": 0, "by_organism": [], "by_treatment_type": [], "by_background_factors": [], "by_omics_type": [], "returned": 0, "truncated": False, "results": []},
        ) as mock_api:
            await tool_fns["list_publications"](
                mock_ctx,
                organism="MED4",
                treatment_type="coculture",
                search_text="nitrogen",
                author="Sher",
                verbose=True,
                limit=10,
            )
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args
        assert call_kwargs.kwargs["organism"] == "MED4"
        assert call_kwargs.kwargs["treatment_type"] == "coculture"
        assert call_kwargs.kwargs["search_text"] == "nitrogen"
        assert call_kwargs.kwargs["author"] == "Sher"
        assert call_kwargs.kwargs["verbose"] is True
        assert call_kwargs.kwargs["limit"] == 10

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, mock_ctx):
        """returned == len(results), truncated == (total_matching > returned)."""
        pubs = [{**self._SAMPLE_PUB, "doi": f"10.1234/{i}"} for i in range(8)]
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={
                "total_entries": 50,
                "total_matching": 8,
                "by_organism": [], "by_treatment_type": [], "by_background_factors": [], "by_omics_type": [],
                "returned": 8,
                "truncated": False,
                "results": pubs,
            },
        ):
            result = await tool_fns["list_publications"](mock_ctx)
        assert result.returned == 8
        assert result.returned == len(result.results)
        assert result.truncated is False  # 8 == 8
        assert result.total_entries == 50

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        """ValueError from api raises ToolError."""
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            side_effect=ValueError("bad param"),
        ):
            with pytest.raises(ToolError, match="bad param"):
                await tool_fns["list_publications"](mock_ctx)

    @pytest.mark.asyncio
    async def test_offset_passed_to_api(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={
                "total_entries": 20, "total_matching": 10,
                "by_organism": [], "by_treatment_type": [], "by_background_factors": [], "by_omics_type": [],
                "returned": 2, "truncated": True, "offset": 5, "results": [],
            },
        ) as mock_api:
            await tool_fns["list_publications"](mock_ctx, offset=5)
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args.kwargs if mock_api.call_args.kwargs else {}
        assert call_kwargs.get("offset") == 5

    @pytest.mark.asyncio
    async def test_publication_dois_passed_to_api(self, tool_fns, mock_ctx):
        """publication_dois flows from MCP wrapper into api.list_publications."""
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={
                "total_entries": 21, "total_matching": 0,
                "by_organism": [], "by_treatment_type": [],
                "by_background_factors": [], "by_omics_type": [],
                "returned": 0, "truncated": False, "results": [],
                "not_found": [],
            },
        ) as mock_api:
            await tool_fns["list_publications"](
                mock_ctx, publication_dois=["10.1234/a", "10.1234/b"],
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs.get("publication_dois") == ["10.1234/a", "10.1234/b"]

    @pytest.mark.asyncio
    async def test_not_found_surfaced_in_response(self, tool_fns, mock_ctx):
        """not_found from api dict appears on the Pydantic response."""
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={
                "total_entries": 21, "total_matching": 0,
                "by_organism": [], "by_treatment_type": [],
                "by_background_factors": [], "by_omics_type": [],
                "returned": 0, "truncated": False, "results": [],
                "not_found": ["10.1234/zzz"],
            },
        ):
            result = await tool_fns["list_publications"](
                mock_ctx, publication_dois=["10.1234/zzz"],
            )
        assert result.not_found == ["10.1234/zzz"]

    @pytest.mark.asyncio
    async def test_not_found_default_empty(self, tool_fns, mock_ctx):
        """When api dict omits not_found, response defaults to empty list."""
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={
                "total_entries": 21, "total_matching": 21,
                "by_organism": [], "by_treatment_type": [],
                "by_background_factors": [], "by_omics_type": [],
                "returned": 0, "truncated": True, "results": [],
            },
        ):
            result = await tool_fns["list_publications"](mock_ctx)
        assert result.not_found == []

    @pytest.mark.asyncio
    async def test_dm_envelope_keys_in_response(self, tool_fns, mock_ctx):
        """by_value_kind, by_metric_type, by_compartment are in the response."""
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={
                "total_entries": 5, "total_matching": 5,
                "by_organism": [], "by_treatment_type": [],
                "by_background_factors": [], "by_omics_type": [],
                "by_value_kind": [{"value_kind": "numeric", "count": 3}],
                "by_metric_type": [{"metric_type": "diel_rhythmicity", "count": 2}],
                "by_compartment": [{"compartment": "whole_cell", "count": 4}],
                "returned": 0, "truncated": False, "results": [],
            },
        ):
            result = await tool_fns["list_publications"](mock_ctx)
        assert len(result.by_value_kind) == 1
        assert result.by_value_kind[0].value_kind == "numeric"
        assert result.by_value_kind[0].count == 3
        assert len(result.by_metric_type) == 1
        assert result.by_metric_type[0].metric_type == "diel_rhythmicity"
        assert len(result.by_compartment) == 1
        assert result.by_compartment[0].compartment == "whole_cell"

    @pytest.mark.asyncio
    async def test_compartment_param_forwarded(self, tool_fns, mock_ctx):
        """compartment param is forwarded to api.list_publications."""
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={
                "total_entries": 5, "total_matching": 2,
                "by_organism": [], "by_treatment_type": [],
                "by_background_factors": [], "by_omics_type": [],
                "by_value_kind": [], "by_metric_type": [], "by_compartment": [],
                "returned": 0, "truncated": False, "results": [],
            },
        ) as mock_api:
            await tool_fns["list_publications"](mock_ctx, compartment="vesicle")
        kwargs = mock_api.call_args.kwargs
        assert kwargs.get("compartment") == "vesicle"

    @pytest.mark.asyncio
    async def test_per_row_dm_fields_in_result(self, tool_fns, mock_ctx):
        """Per-row derived_metric_count, derived_metric_value_kinds, compartments present."""
        pub_with_dm = {
            **self._SAMPLE_PUB,
            "derived_metric_count": 2,
            "derived_metric_value_kinds": ["boolean"],
            "compartments": ["whole_cell"],
        }
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={
                "total_entries": 1, "total_matching": 1,
                "by_organism": [], "by_treatment_type": [],
                "by_background_factors": [], "by_omics_type": [],
                "by_value_kind": [], "by_metric_type": [], "by_compartment": [],
                "returned": 1, "truncated": False, "results": [pub_with_dm],
            },
        ):
            result = await tool_fns["list_publications"](mock_ctx)
        r = result.results[0]
        assert r.derived_metric_count == 2
        assert r.derived_metric_value_kinds == ["boolean"]
        assert r.compartments == ["whole_cell"]


class TestListExperimentsWrapper:
    _SAMPLE_SUMMARY = {
        "total_entries": 76,
        "total_matching": 76,
        "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 30}],
        "by_treatment_type": [{"treatment_type": "coculture", "count": 16}],
        "by_background_factors": [],
        "by_omics_type": [{"omics_type": "RNASEQ", "count": 48}],
        "by_publication": [{"publication_doi": "10.1038/ismej.2016.70", "count": 5}],
        "by_table_scope": [{"table_scope": "all_detected_genes", "count": 22}],
        "time_course_count": 29,
        "score_max": None,
        "score_median": None,
        "returned": 0,
        "truncated": True,
        "results": [],
    }

    _SAMPLE_EXP = {
        "experiment_id": "test_exp_1",
        "experiment_name": "MED4 Coculture with Alteromonas HOT1A3 (RNASEQ)",
        "publication_doi": "10.1234/test",
        "authors": ["Smith J", "Jones K"],
        "organism_name": "Prochlorococcus MED4",
        "treatment_type": ["coculture"],
        "background_factors": [],
        "coculture_partner": ["Alteromonas macleodii HOT1A3"],
        "omics_type": "RNASEQ",
        "is_time_course": False,
        "table_scope": "all_detected_genes",
        "table_scope_detail": None,
        "gene_count": 1696,
        "distinct_gene_count": 1696,
        "genes_by_status": {"significant_up": 245, "significant_down": 178, "not_significant": 1273},
    }

    @classmethod
    def _make_detail(cls, results=None):
        """Return a fresh detail dict (wrapper mutates via .pop)."""
        import copy
        if results is None:
            results = [copy.deepcopy(cls._SAMPLE_EXP)]
        return {**cls._SAMPLE_SUMMARY, "returned": len(results),
                "truncated": True, "results": results}

    @pytest.mark.asyncio
    async def test_warnings_default_empty_when_missing(self, tool_fns, mock_ctx):
        """api envelope without a `warnings` key -> response.warnings == []
        (llm-review 2b.3)."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._SAMPLE_SUMMARY,
        ):
            result = await tool_fns["list_experiments"](mock_ctx, summary=True)
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_warnings_forwarded_when_present(self, tool_fns, mock_ctx):
        """api envelope with warnings=["x"] -> response.warnings == ["x"]
        (proves the constructor wiring, not just the Pydantic default;
        llm-review 2b.3)."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value={**self._SAMPLE_SUMMARY, "warnings": ["x"]},
        ):
            result = await tool_fns["list_experiments"](mock_ctx, summary=True)
        assert result.warnings == ["x"]

    @pytest.mark.asyncio
    async def test_summary_mode_empty_results(self, tool_fns, mock_ctx):
        """Summary mode returns breakdowns + results=[]."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._SAMPLE_SUMMARY,
        ):
            result = await tool_fns["list_experiments"](mock_ctx, summary=True)
        assert result.returned == 0
        assert result.truncated is True
        assert result.results == []
        assert len(result.by_organism) == 1
        assert result.by_organism[0].organism_name == "Prochlorococcus MED4"
        assert result.by_organism[0].count == 30
        assert result.time_course_count == 29

    @pytest.mark.asyncio
    async def test_detail_mode_has_results(self, tool_fns, mock_ctx):
        """Detail mode returns breakdowns + results."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._make_detail(),
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        assert result.returned == 1
        assert len(result.results) == 1
        assert result.results[0].experiment_id == "test_exp_1"
        # Breakdowns also present
        assert len(result.by_organism) == 1

    @pytest.mark.asyncio
    async def test_authors_propagates_to_response(self, tool_fns, mock_ctx):
        """authors field from api dict reaches the Pydantic ExperimentResult."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._make_detail(),
        ):
            result = await tool_fns["list_experiments"](mock_ctx, verbose=True)
        assert result.results[0].authors == ["Smith J", "Jones K"]

    @pytest.mark.asyncio
    async def test_compact_row_has_first_author_not_authors(self, tool_fns, mock_ctx):
        """Compact rows carry first_author; the full list is verbose-only."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._make_detail(),
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        row = result.results[0].model_dump()
        assert row["first_author"] == "Smith J"
        assert "authors" not in row

    @pytest.mark.asyncio
    async def test_verbose_row_has_both_author_fields(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._make_detail(),
        ):
            result = await tool_fns["list_experiments"](mock_ctx, verbose=True)
        row = result.results[0].model_dump()
        assert row["first_author"] == "Smith J"
        assert row["authors"] == ["Smith J", "Jones K"]

    @pytest.mark.asyncio
    async def test_no_authors_gives_null_first_author(self, tool_fns, mock_ctx):
        import copy
        exp = {**copy.deepcopy(self._SAMPLE_EXP), "authors": []}
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._make_detail([exp]),
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        assert result.results[0].model_dump()["first_author"] is None

    @pytest.mark.asyncio
    async def test_compact_row_omits_not_applicable_fields(self, tool_fns, mock_ctx):
        """Zero / empty rollups and absent timepoints are left out of the row."""
        import copy
        exp = {**copy.deepcopy(self._SAMPLE_EXP),
               "coculture_partner": [], "table_scope_detail": "",
               "clustering_analysis_count": 0, "cluster_types": [],
               "derived_metric_count": 0, "derived_metric_value_kinds": [],
               "metabolite_count": 0, "metabolite_assay_count": 0,
               "metabolite_compartments": [], "data_caveats": [],
               "fold_change_provenance": []}
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._make_detail([exp]),
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        row = result.results[0].model_dump()
        for k in ("background_factors", "coculture_partner", "table_scope_detail",
                  "clustering_analysis_count", "cluster_types",
                  "derived_metric_count", "derived_metric_value_kinds",
                  "metabolite_count", "metabolite_assay_count",
                  "metabolite_compartments", "timepoints"):
            assert k not in row, k
        # data_caveats [] means "reviewed, none found" — kept.
        assert row["data_caveats"] == []
        assert row["fold_change_provenance"] == []
        assert row["gene_count"] == 1696

    @pytest.mark.asyncio
    async def test_compact_row_keeps_nonempty_rollups(self, tool_fns, mock_ctx):
        import copy
        exp = {**copy.deepcopy(self._SAMPLE_EXP),
               "metabolite_count": 12, "metabolite_compartments": ["whole_cell"],
               "background_factors": ["axenic"]}
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._make_detail([exp]),
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        row = result.results[0].model_dump()
        assert row["metabolite_count"] == 12
        assert row["metabolite_compartments"] == ["whole_cell"]
        assert row["background_factors"] == ["axenic"]
        assert row["coculture_partner"] == ["Alteromonas macleodii HOT1A3"]

    @pytest.mark.asyncio
    async def test_default_is_detail(self, tool_fns, mock_ctx):
        """No summary param defaults to detail (summary=False)."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._make_detail(),
        ) as mock_api:
            await tool_fns["list_experiments"](mock_ctx)
        call_kwargs = mock_api.call_args[1]
        assert call_kwargs["summary"] is False

    @pytest.mark.asyncio
    async def test_both_modes_have_breakdowns(self, tool_fns, mock_ctx):
        """Breakdowns populated in both summary and detail."""
        for summary_val, api_result in [
            (True, self._SAMPLE_SUMMARY),
            (False, self._make_detail()),
        ]:
            with patch(
                "multiomics_explorer.api.functions.list_experiments",
                return_value=api_result,
            ):
                result = await tool_fns["list_experiments"](mock_ctx, summary=summary_val)
            assert len(result.by_organism) > 0
            assert len(result.by_treatment_type) > 0
            assert len(result.by_omics_type) > 0
            assert len(result.by_publication) > 0
            assert len(result.by_table_scope) > 0

    @pytest.mark.asyncio
    async def test_detail_empty_results(self, tool_fns, mock_ctx):
        """Detail mode with no matches returns empty results."""
        empty = {**self._SAMPLE_SUMMARY,
                 "total_matching": 0, "returned": 0, "truncated": False,
                 "by_organism": [], "by_treatment_type": [], "by_background_factors": [], "by_omics_type": [],
                 "by_publication": [], "by_table_scope": [],
                 "time_course_count": 0, "results": []}
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=empty,
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        assert result.returned == 0
        assert result.results == []

    @pytest.mark.asyncio
    async def test_detail_params_forwarded(self, tool_fns, mock_ctx):
        """All params passed through to api."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._make_detail(),
        ) as mock_api:
            await tool_fns["list_experiments"](
                mock_ctx,
                organism="MED4",
                treatment_type=["coculture"],
                omics_type=["RNASEQ"],
                publication_dois=["10.1234/test"],
                coculture_partner="Alteromonas",
                search_text="light",
                time_course_only=True,
                table_scope=["all_detected_genes"],
                verbose=True,
                limit=10,
            )
        kw = mock_api.call_args[1]
        assert kw["organism"] == "MED4"
        assert kw["treatment_type"] == ["coculture"]
        assert kw["omics_type"] == ["RNASEQ"]
        assert kw["publication_dois"] == ["10.1234/test"]
        assert kw["coculture_partner"] == "Alteromonas"
        assert kw["search_text"] == "light"
        assert kw["time_course_only"] is True
        assert kw["table_scope"] == ["all_detected_genes"]
        assert kw["summary"] is False
        assert kw["verbose"] is True
        assert kw["limit"] == 10

    @pytest.mark.asyncio
    async def test_detail_truncation_metadata(self, tool_fns, mock_ctx):
        """returned == len(results), truncated reflects total_matching."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._make_detail(),
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        assert result.returned == len(result.results)
        assert result.truncated is True  # 76 > 1

    @pytest.mark.asyncio
    async def test_detail_verbose_fields_present(self, tool_fns, mock_ctx):
        """verbose=True includes publication_title, treatment, etc. when present in api result."""
        import copy
        verbose_exp = {**copy.deepcopy(self._SAMPLE_EXP),
                       "publication_title": "Test paper",
                       "treatment": "Coculture", "control": "Axenic",
                       "light_condition": "continuous light"}
        detail = {**self._SAMPLE_SUMMARY, "returned": 1, "truncated": False,
                  "results": [verbose_exp]}
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=detail,
        ):
            result = await tool_fns["list_experiments"](mock_ctx, verbose=True)
        r = result.results[0]
        assert r.experiment_name == "MED4 Coculture with Alteromonas HOT1A3 (RNASEQ)"
        assert r.publication_title == "Test paper"
        assert r.light_condition == "continuous light"

    @pytest.mark.asyncio
    async def test_detail_verbose_fields_absent(self, tool_fns, mock_ctx):
        """verbose=False: verbose-only fields are None."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._make_detail(),
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        r = result.results[0]
        assert r.publication_title is None
        assert r.light_condition is None

    @pytest.mark.asyncio
    async def test_summary_with_filters(self, tool_fns, mock_ctx):
        """Filters applied to summary breakdowns."""
        filtered = {**self._SAMPLE_SUMMARY, "total_matching": 30}
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=filtered,
        ):
            result = await tool_fns["list_experiments"](mock_ctx, organism="MED4")
        assert result.total_matching == 30

    @pytest.mark.asyncio
    async def test_timepoints_model(self, tool_fns, mock_ctx):
        """timepoints assembled into TimePoint models."""
        import copy
        tc_exp = {
            **copy.deepcopy(self._SAMPLE_EXP),
            "is_time_course": True,
            "timepoints": [
                {"timepoint": "2h", "timepoint_order": 1, "timepoint_hours": 2.0,
                 "gene_count": 353, "genes_by_status": {"significant_up": 0, "significant_down": 0, "not_significant": 353}},
                {"timepoint": "24h", "timepoint_order": 2, "timepoint_hours": 24.0,
                 "gene_count": 353, "genes_by_status": {"significant_up": 150, "significant_down": 108, "not_significant": 95}},
            ],
        }
        detail = {**self._SAMPLE_SUMMARY, "returned": 1, "truncated": False,
                  "results": [tc_exp]}
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=detail,
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        r = result.results[0]
        assert r.is_time_course is True
        assert len(r.timepoints) == 2
        assert r.timepoints[0].timepoint == "2h"
        assert r.timepoints[0].timepoint_hours == 2.0
        assert r.timepoints[1].genes_by_status.significant_up == 150
        assert r.timepoints[1].genes_by_status.significant_down == 108

    @pytest.mark.asyncio
    async def test_table_scope_filter_forwarded(self, tool_fns, mock_ctx):
        """table_scope filter passed through to api."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._make_detail(),
        ) as mock_api:
            await tool_fns["list_experiments"](
                mock_ctx, table_scope=["all_detected_genes", "significant_only"],
            )
        kw = mock_api.call_args[1]
        assert kw["table_scope"] == ["all_detected_genes", "significant_only"]

    @pytest.mark.asyncio
    async def test_by_table_scope_in_response(self, tool_fns, mock_ctx):
        """by_table_scope breakdown populated in response."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._SAMPLE_SUMMARY,
        ):
            result = await tool_fns["list_experiments"](mock_ctx, summary=True)
        assert len(result.by_table_scope) == 1
        assert result.by_table_scope[0].table_scope == "all_detected_genes"
        assert result.by_table_scope[0].count == 22

    @pytest.mark.asyncio
    async def test_genes_by_status_in_experiment(self, tool_fns, mock_ctx):
        """genes_by_status breakdown populated in experiment results."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._make_detail(),
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        r = result.results[0]
        assert r.genes_by_status.significant_up == 245
        assert r.genes_by_status.significant_down == 178
        assert r.genes_by_status.not_significant == 1273

    @pytest.mark.asyncio
    async def test_experiment_name_always_present(self, tool_fns, mock_ctx):
        """experiment_name is always present (compact field)."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._make_detail(),
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        r = result.results[0]
        assert r.experiment_name == "MED4 Coculture with Alteromonas HOT1A3 (RNASEQ)"

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        """ValueError from api raises ToolError."""
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            side_effect=ValueError("bad param"),
        ):
            with pytest.raises(ToolError, match="bad param"):
                await tool_fns["list_experiments"](mock_ctx)

    @pytest.mark.asyncio
    async def test_offset_passed_to_api(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value={**self._SAMPLE_SUMMARY, "offset": 5},
        ) as mock_api:
            await tool_fns["list_experiments"](mock_ctx, offset=5)
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args.kwargs if mock_api.call_args.kwargs else {}
        assert call_kwargs.get("offset") == 5

    @pytest.mark.asyncio
    async def test_experiment_ids_passed_to_api(self, tool_fns, mock_ctx):
        """experiment_ids flows from MCP wrapper into api.list_experiments. B2 #1."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value={**self._SAMPLE_SUMMARY, "not_found": []},
        ) as mock_api:
            await tool_fns["list_experiments"](
                mock_ctx, experiment_ids=["exp_a", "exp_b"],
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs.get("experiment_ids") == ["exp_a", "exp_b"]

    @pytest.mark.asyncio
    async def test_not_found_surfaced_in_response(self, tool_fns, mock_ctx):
        """not_found from api dict appears on the Pydantic response."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value={**self._SAMPLE_SUMMARY, "not_found": ["exp_zzz"]},
        ):
            result = await tool_fns["list_experiments"](
                mock_ctx, experiment_ids=["exp_zzz"],
            )
        assert result.not_found == ["exp_zzz"]

    @pytest.mark.asyncio
    async def test_not_found_default_empty(self, tool_fns, mock_ctx):
        """When api dict omits not_found, response defaults to empty list."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._SAMPLE_SUMMARY,
        ):
            result = await tool_fns["list_experiments"](mock_ctx, summary=True)
        assert result.not_found == []

    @pytest.mark.asyncio
    async def test_distinct_gene_count_in_pydantic_result(self, tool_fns, mock_ctx):
        """Per-experiment distinct_gene_count is a real Pydantic field
        and flows through. B2 #2."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._make_detail(),
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        row = result.results[0]
        assert row.distinct_gene_count == 1696
        assert row.gene_count == 1696
        assert row.distinct_gene_count <= row.gene_count

    # --- Task 4: DM rollups + compartment filter ---

    _SAMPLE_SUMMARY_DM = {
        **{k: v for k, v in _SAMPLE_SUMMARY.items()},
        "by_value_kind": [
            {"value_kind": "numeric", "count": 15},
            {"value_kind": "boolean", "count": 14},
        ],
        "by_metric_type": [
            {"metric_type": "damping_ratio", "count": 4},
        ],
        "by_compartment": [
            {"compartment": "whole_cell", "count": 160},
            {"compartment": "vesicle", "count": 5},
        ],
        "by_cluster_type": [{"cluster_type": "condition_comparison", "count": 7}],
        "by_growth_phase": [{"growth_phase": "exponential", "count": 20}],
        "not_found": [],
        "offset": 0,
    }

    @pytest.mark.asyncio
    async def test_dm_envelope_keys_in_response(self, tool_fns, mock_ctx):
        """by_value_kind, by_metric_type, by_compartment present in response."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._SAMPLE_SUMMARY_DM,
        ):
            result = await tool_fns["list_experiments"](mock_ctx, summary=True)
        assert len(result.by_value_kind) == 2
        assert result.by_value_kind[0].value_kind == "numeric"
        assert result.by_value_kind[0].count == 15
        assert len(result.by_metric_type) == 1
        assert result.by_metric_type[0].metric_type == "damping_ratio"
        assert len(result.by_compartment) == 2
        assert result.by_compartment[0].compartment == "whole_cell"
        assert result.by_compartment[0].count == 160

    @pytest.mark.asyncio
    async def test_compartment_param_forwarded(self, tool_fns, mock_ctx):
        """compartment filter parameter is forwarded to api.list_experiments."""
        import copy
        summary_with_dm = copy.deepcopy(self._SAMPLE_SUMMARY_DM)
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=summary_with_dm,
        ) as mock_api:
            await tool_fns["list_experiments"](mock_ctx, compartment="vesicle", summary=True)
        call_kwargs = mock_api.call_args.kwargs
        assert call_kwargs.get("compartment") == "vesicle"

    @pytest.mark.asyncio
    async def test_per_row_compartment_and_dm_fields(self, tool_fns, mock_ctx):
        """Per-row compartment, derived_metric_count, derived_metric_value_kinds present."""
        import copy
        exp = copy.deepcopy(self._SAMPLE_EXP)
        exp.update({
            "compartment": "whole_cell",
            "derived_metric_count": 3,
            "derived_metric_value_kinds": ["numeric", "boolean"],
        })
        detail = {**self._SAMPLE_SUMMARY_DM, "returned": 1, "results": [exp]}
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=detail,
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        row = result.results[0]
        assert row.compartment == "whole_cell"
        assert row.derived_metric_count == 3
        assert row.derived_metric_value_kinds == ["numeric", "boolean"]

    @pytest.mark.asyncio
    async def test_verbose_dm_fields_in_pydantic(self, tool_fns, mock_ctx):
        """Verbose DM fields map to Pydantic ExperimentResult."""
        import copy
        exp = copy.deepcopy(self._SAMPLE_EXP)
        exp.update({
            "compartment": "vesicle",
            "derived_metric_count": 2,
            "derived_metric_value_kinds": ["numeric"],
            "derived_metric_gene_count": 300,
            "derived_metric_types": ["damping_ratio"],
            "reports_derived_metric_types": ["rhythmicity"],
        })
        detail = {**self._SAMPLE_SUMMARY_DM, "returned": 1, "results": [exp]}
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=detail,
        ):
            result = await tool_fns["list_experiments"](mock_ctx, verbose=True)
        row = result.results[0]
        assert row.derived_metric_gene_count == 300
        assert row.derived_metric_types == ["damping_ratio"]
        assert row.reports_derived_metric_types == ["rhythmicity"]

    @pytest.mark.asyncio
    async def test_per_tp_growth_phase_in_response_model(self, tool_fns, mock_ctx):
        """Per-timepoint growth_phase round-trips through TimePoint; experiment-level
        time_point_growth_phases field is gone from ExperimentResult."""
        import copy
        tc_exp = {
            **copy.deepcopy(self._SAMPLE_EXP),
            "is_time_course": True,
            "timepoints": [
                {"timepoint": "2h", "timepoint_order": 1, "timepoint_hours": 2.0,
                 "growth_phase": "exponential",
                 "gene_count": 353,
                 "genes_by_status": {"significant_up": 0, "significant_down": 0, "not_significant": 353}},
                {"timepoint": "24h", "timepoint_order": 2, "timepoint_hours": 24.0,
                 "growth_phase": "nutrient_limited",
                 "gene_count": 353,
                 "genes_by_status": {"significant_up": 150, "significant_down": 108, "not_significant": 95}},
            ],
        }
        detail = {**self._SAMPLE_SUMMARY, "returned": 1, "truncated": False,
                  "results": [tc_exp]}
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=detail,
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        r = result.results[0]
        assert r.timepoints[0].growth_phase == "exponential"
        assert r.timepoints[1].growth_phase == "nutrient_limited"
        assert not hasattr(r, "time_point_growth_phases")


# ---------------------------------------------------------------------------
# differential_expression_by_gene
# ---------------------------------------------------------------------------
class TestDifferentialExpressionByGeneWrapper:
    _SAMPLE_API_RETURN = {
        "organism_name": "Prochlorococcus MED4",
        "matching_genes": 5,
        "total_matching": 15,
        "rows_by_status": {
            "significant_up": 3,
            "significant_down": 0,
            "not_significant": 12,
        },
        "median_abs_log2fc": 1.978,
        "max_abs_log2fc": 3.591,
        "experiment_count": 1,
        "rows_by_treatment_type": {"nitrogen_stress": 15},
        "rows_by_background_factors": {},
        "by_table_scope": {"all_detected_genes": 15},
        "top_categories": [
            {"category": "Signal transduction",
             "total_genes": 2, "significant_genes": 2},
        ],
        "experiments": [
            {
                "experiment_id": "exp1",
                "experiment_name": "Test experiment",
                "treatment_type": ["nitrogen_stress"],
                "background_factors": [],
                "omics_type": "RNASEQ",
                "coculture_partner": [],
                "is_time_course": "time_course",
                "table_scope": "all_detected_genes",
                "table_scope_detail": None,
                "matching_genes": 5,
                "rows_by_status": {
                    "significant_up": 3,
                    "significant_down": 0,
                    "not_significant": 12,
                },
                "timepoints": [
                    {
                        "timepoint": "day 18",
                        "timepoint_hours": 432.0,
                        "timepoint_order": 1,
                        "matching_genes": 5,
                        "rows_by_status": {
                            "significant_up": 0,
                            "significant_down": 0,
                            "not_significant": 5,
                        },
                    },
                ],
            },
        ],
        "not_found": [],
        "no_expression": [],
        "filtered_out": [],
        "warnings": [],
        "not_found_experiments": [],
        "not_matched_experiments": [],
        "returned": 1,
        "truncated": True,
        "results": [
            {
                "locus_tag": "PMM0001",
                "gene_name": "dnaN",
                "experiment_id": "exp1",
                "treatment_type": ["nitrogen_stress"],
                "timepoint": "day 18",
                "timepoint_hours": 432.0,
                "timepoint_order": 1,
                "log2fc": 3.591,
                "padj": 1.13e-12,
                "rank": 77,
                "expression_status": "significant_up",
            },
        ],
    }

    @pytest.mark.asyncio
    async def test_returns_response_model(self, tool_fns, mock_ctx):
        """API dict is converted to Pydantic response model."""
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4",
            )
        assert result.organism_name == "Prochlorococcus MED4"
        assert result.total_matching == 15
        assert result.matching_genes == 5
        assert result.returned == 1
        assert result.truncated is True
        assert len(result.results) == 1
        assert result.results[0].locus_tag == "PMM0001"
        assert result.results[0].expression_status == "significant_up"
        assert result.filtered_out == []
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_rows_by_status_model(self, tool_fns, mock_ctx):
        """rows_by_status converted to ExpressionStatusBreakdown."""
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4",
            )
        rbs = result.rows_by_status
        assert rbs.significant_up == 3
        assert rbs.significant_down == 0
        assert rbs.not_significant == 12

    @pytest.mark.asyncio
    async def test_treatment_background_filters_forwarded(
        self, tool_fns, mock_ctx,
    ):
        """treatment_type / background_factors pass through to api (2b.6a)."""
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4",
                treatment_type=["diel"], background_factors=["axenic"],
            )
        call_kwargs = mock_api.call_args.kwargs
        assert call_kwargs["treatment_type"] == ["diel"]
        assert call_kwargs["background_factors"] == ["axenic"]

    @pytest.mark.asyncio
    async def test_experiments_with_timepoints(self, tool_fns, mock_ctx):
        """Experiment with nested timepoints rendered correctly."""
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4",
            )
        exp = result.experiments[0]
        assert exp.experiment_id == "exp1"
        assert exp.is_time_course == "time_course"
        assert exp.timepoints is not None
        assert len(exp.timepoints) == 1
        assert exp.timepoints[0].timepoint == "day 18"
        assert exp.timepoints[0].matching_genes == 5

    @pytest.mark.asyncio
    async def test_non_time_course_null_timepoints(self, tool_fns, mock_ctx):
        """Non-time-course experiment has timepoints=None."""
        data = {
            **self._SAMPLE_API_RETURN,
            "experiments": [
                {
                    **self._SAMPLE_API_RETURN["experiments"][0],
                    "is_time_course": "single_time_point",
                    "timepoints": None,
                },
            ],
        }
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=data,
        ):
            result = await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4",
            )
        assert result.experiments[0].timepoints is None

    @pytest.mark.asyncio
    async def test_summary_true_empty_results(self, tool_fns, mock_ctx):
        """summary=True returns results=[], returned=0."""
        data = {**self._SAMPLE_API_RETURN, "results": [], "returned": 0}
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=data,
        ):
            result = await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4", summary=True,
            )
        assert result.results == []
        assert result.returned == 0

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        """ValueError from API is converted to ToolError."""
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            side_effect=ValueError("at least one"),
        ):
            with pytest.raises(ToolError, match="at least one"):
                await tool_fns["differential_expression_by_gene"](
                    mock_ctx, organism="ZZZZZ",
                )

    @pytest.mark.asyncio
    async def test_no_filters_raises_tool_error(self, tool_fns, mock_ctx):
        """No organism/locus_tags/experiment_ids → ValueError → ToolError."""
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            side_effect=ValueError("at least one of organism, locus_tags, experiment_ids"),
        ):
            with pytest.raises(ToolError, match="at least one"):
                await tool_fns["differential_expression_by_gene"](mock_ctx)

    @pytest.mark.asyncio
    async def test_multi_organism_raises_tool_error(self, tool_fns, mock_ctx):
        """Multi-organism locus_tags → ValueError → ToolError."""
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            side_effect=ValueError("organism.*matches multiple"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["differential_expression_by_gene"](
                    mock_ctx, locus_tags=["PMM0001", "SYNW0305"],
                )

    @pytest.mark.asyncio
    async def test_invalid_direction_raises_tool_error(self, tool_fns, mock_ctx):
        """Invalid direction → ValueError → ToolError."""
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            side_effect=ValueError("Invalid direction"),
        ):
            with pytest.raises(ToolError, match="Invalid direction"):
                await tool_fns["differential_expression_by_gene"](
                    mock_ctx, organism="MED4", direction="up",
                )

    @pytest.mark.asyncio
    async def test_generic_error_raises_tool_error(self, tool_fns, mock_ctx):
        """RuntimeError caught and converted to ToolError."""
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            side_effect=RuntimeError("timeout"),
        ):
            with pytest.raises(ToolError, match="Error in differential_expression"):
                await tool_fns["differential_expression_by_gene"](
                    mock_ctx, organism="MED4",
                )

    @pytest.mark.asyncio
    async def test_offset_passed_to_api(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value={**self._SAMPLE_API_RETURN, "offset": 5},
        ) as mock_api:
            await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4", offset=5,
            )
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args.kwargs if mock_api.call_args.kwargs else {}
        assert call_kwargs.get("offset") == 5

    @pytest.mark.asyncio
    async def test_n_experiments_dropped(self, tool_fns, mock_ctx):
        """backlog 2b.8: experiment_count is the only experiment tally
        (n_experiments duplicated it; differential_expression_by_ortholog
        never had it)."""
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4",
            )
        assert result.experiment_count == 1
        assert "n_experiments" not in type(result).model_fields

    @pytest.mark.asyncio
    async def test_compact_experiment_validates_without_dropped_fields(
        self, tool_fns, mock_ctx,
    ):
        """(llm-review 2b.2, controller ruling) A compact api-layer
        experiment dict (as produced with verbose=False — no
        experiment_name / background_factors / coculture_partner /
        table_scope_detail / timepoints keys, but omics_type present —
        the compact set is 7 keys) still validates against
        ExpressionByExperiment, and the dropped fields render as None
        while omics_type carries its real value."""
        data = {
            **self._SAMPLE_API_RETURN,
            "experiments": [
                {
                    "experiment_id": "exp1",
                    "treatment_type": ["nitrogen_stress"],
                    "table_scope": "all_detected_genes",
                    "is_time_course": "time_course",
                    "matching_genes": 5,
                    "rows_by_status": {
                        "significant_up": 3,
                        "significant_down": 0,
                        "not_significant": 12,
                    },
                    "omics_type": "RNASEQ",
                },
            ],
        }
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=data,
        ):
            result = await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4",
            )
        exp = result.experiments[0]
        assert exp.experiment_id == "exp1"
        assert exp.omics_type == "RNASEQ"
        assert exp.timepoints is None
        assert exp.experiment_name is None
        assert exp.background_factors is None
        assert exp.coculture_partner == []
        assert exp.table_scope_detail is None


# ---------------------------------------------------------------------------
# search_homolog_groups
# ---------------------------------------------------------------------------
class TestSearchHomologGroupsWrapper:
    """Tests for search_homolog_groups MCP wrapper."""

    _SAMPLE_API_RETURN = {
        "total_entries": 21122,
        "total_matching": 884,
        "by_source": [{"source": "eggnog", "count": 647}, {"source": "cyanorak", "count": 237}],
        "by_level": [{"taxonomic_level": "Bacteria", "count": 218}, {"taxonomic_level": "curated", "count": 237}],
        "score_max": 6.128,
        "score_median": 1.057,
        "top_cyanorak_roles": [],
        "top_cog_categories": [],
        "returned": 2,
        "truncated": True,
        "results": [
            {"group_id": "eggnog:30SSF@2", "group_name": "30SSF@2",
             "consensus_gene_name": "psbJ", "consensus_product": "photosystem II reaction center protein PsbJ",
             "source": "eggnog", "taxonomic_level": "Bacteria",
             "specificity_rank": 3, "member_count": 13, "organism_count": 13,
             "score": 6.128},
            {"group_id": "cyanorak:CK_00000570", "group_name": "CK_00000570",
             "consensus_gene_name": "psbB", "consensus_product": "photosystem II chlorophyll-binding protein CP47",
             "source": "cyanorak", "taxonomic_level": "curated",
             "specificity_rank": 0, "member_count": 9, "organism_count": 9,
             "score": 5.5},
        ],
    }

    @pytest.mark.asyncio
    async def test_returns_response_envelope(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_homolog_groups",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["search_homolog_groups"](
                mock_ctx, search_text="photosynthesis",
            )
        assert result.total_entries == 21122
        assert result.total_matching == 884
        assert result.returned == 2
        assert result.truncated is True
        assert len(result.results) == 2
        assert len(result.by_source) == 2
        assert len(result.by_level) == 2

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, mock_ctx):
        empty_return = {
            "total_entries": 21122,
            "total_matching": 0,
            "by_source": [],
            "by_level": [],
            "score_max": None,
            "score_median": None,
            "returned": 0,
            "truncated": False,
            "results": [],
        }
        with patch(
            "multiomics_explorer.api.functions.search_homolog_groups",
            return_value=empty_return,
        ):
            result = await tool_fns["search_homolog_groups"](
                mock_ctx, search_text="xyznonexistent",
            )
        assert result.total_matching == 0
        assert result.returned == 0
        assert result.results == []
        assert result.score_max is None

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_homolog_groups",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["search_homolog_groups"](
                mock_ctx, search_text="kinase", source="cyanorak",
                taxonomic_level="curated", max_specificity_rank=0,
                summary=True, verbose=True, limit=10,
            )
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args
        assert call_kwargs.args[0] == "kinase"
        assert call_kwargs.kwargs["source"] == "cyanorak"
        assert call_kwargs.kwargs["taxonomic_level"] == "curated"
        assert call_kwargs.kwargs["max_specificity_rank"] == 0
        assert call_kwargs.kwargs["summary"] is True
        assert call_kwargs.kwargs["verbose"] is True
        assert call_kwargs.kwargs["limit"] == 10

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, mock_ctx):
        truncated_return = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 884, "returned": 5, "truncated": True,
        }
        with patch(
            "multiomics_explorer.api.functions.search_homolog_groups",
            return_value=truncated_return,
        ):
            result = await tool_fns["search_homolog_groups"](
                mock_ctx, search_text="photosynthesis",
            )
        assert result.truncated is True
        assert result.total_matching == 884

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        """ValueError from API is converted to ToolError."""
        from fastmcp.exceptions import ToolError

        with patch(
            "multiomics_explorer.api.functions.search_homolog_groups",
            side_effect=ValueError("Invalid source 'bad'"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["search_homolog_groups"](
                    mock_ctx, search_text="test", source="bad",
                )

    @pytest.mark.asyncio
    async def test_offset_passed_to_api(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_homolog_groups",
            return_value={**self._SAMPLE_API_RETURN, "offset": 5},
        ) as mock_api:
            await tool_fns["search_homolog_groups"](
                mock_ctx, search_text="photosynthesis", offset=5,
            )
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args.kwargs if mock_api.call_args.kwargs else {}
        assert call_kwargs.get("offset") == 5

    @pytest.mark.asyncio
    async def test_ontology_filters_forwarded(self, tool_fns, mock_ctx):
        api_return = {
            **self._SAMPLE_API_RETURN,
            "top_cyanorak_roles": [{"id": "cyanorak.role:G.3", "name": "Energy", "count": 3}],
            "top_cog_categories": [],
        }
        with patch(
            "multiomics_explorer.api.functions.search_homolog_groups",
            return_value=api_return,
        ) as mock_api:
            await tool_fns["search_homolog_groups"](
                mock_ctx, search_text="photosynthesis",
                cyanorak_roles=["cyanorak.role:G.3"],
                cog_categories=["cog.category:J"],
            )
        call_kwargs = mock_api.call_args.kwargs
        assert call_kwargs["cyanorak_roles"] == ["cyanorak.role:G.3"]
        assert call_kwargs["cog_categories"] == ["cog.category:J"]

    @pytest.mark.asyncio
    async def test_ontology_summary_in_response(self, tool_fns, mock_ctx):
        api_return = {
            **self._SAMPLE_API_RETURN,
            "top_cyanorak_roles": [{"id": "cyanorak.role:G.3", "name": "Energy", "count": 3}],
            "top_cog_categories": [{"id": "cog.category:C", "name": "Energy prod", "count": 2}],
        }
        with patch(
            "multiomics_explorer.api.functions.search_homolog_groups",
            return_value=api_return,
        ):
            result = await tool_fns["search_homolog_groups"](
                mock_ctx, search_text="photosynthesis",
            )
        assert len(result.top_cyanorak_roles) == 1
        assert result.top_cyanorak_roles[0].id == "cyanorak.role:G.3"
        assert len(result.top_cog_categories) == 1


# ---------------------------------------------------------------------------
# genes_by_homolog_group
# ---------------------------------------------------------------------------
class TestGenesByHomologGroupWrapper:
    """Tests for genes_by_homolog_group MCP wrapper."""

    _SAMPLE_API_RETURN = {
        "total_matching": 9,
        "total_genes": 9,
        "total_categories": 1,
        "genes_per_group_max": 9,
        "genes_per_group_median": 9.0,
        "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 1},
                        {"organism_name": "Prochlorococcus AS9601", "count": 1}],
        "top_categories": [{"category": "Photosynthesis", "count": 9}],
        "top_groups": [{"group_id": "cyanorak:CK_00000570", "count": 9}],
        "not_found_groups": [],
        "not_matched_groups": [],
        "not_found_organisms": [],
        "not_matched_organisms": [],
        "returned": 2,
        "truncated": True,
        "results": [
            {"locus_tag": "A9601_03391", "gene_name": "psbB",
             "product": "photosystem II chlorophyll-binding protein CP47",
             "organism_name": "Prochlorococcus AS9601",
             "gene_category": "Photosynthesis",
             "group_id": "cyanorak:CK_00000570"},
            {"locus_tag": "PMM0315", "gene_name": "psbB",
             "product": "photosystem II chlorophyll-binding protein CP47",
             "organism_name": "Prochlorococcus MED4",
             "gene_category": "Photosynthesis",
             "group_id": "cyanorak:CK_00000570"},
        ],
    }

    @pytest.mark.asyncio
    async def test_returns_response_envelope(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_homolog_group",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["genes_by_homolog_group"](
                mock_ctx, group_ids=["cyanorak:CK_00000570"],
            )
        assert result.total_matching == 9
        assert result.total_genes == 9
        assert result.total_categories == 1
        assert result.genes_per_group_max == 9
        assert result.genes_per_group_median == 9.0
        assert result.returned == 2
        assert result.truncated is True
        assert len(result.results) == 2
        assert len(result.by_organism) == 2
        assert len(result.top_groups) == 1
        assert result.not_found_groups == []
        assert result.not_matched_groups == []
        assert result.not_found_organisms == []
        assert result.not_matched_organisms == []

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, mock_ctx):
        empty_return = {
            "total_matching": 0,
            "total_genes": 0,
            "total_categories": 0,
            "genes_per_group_max": 0,
            "genes_per_group_median": 0,
            "by_organism": [],
            "top_categories": [],
            "top_groups": [],
            "not_found_groups": ["FAKE_GROUP"],
            "not_matched_groups": [],
            "not_found_organisms": [],
            "not_matched_organisms": [],
            "returned": 0,
            "truncated": False,
            "results": [],
        }
        with patch(
            "multiomics_explorer.api.functions.genes_by_homolog_group",
            return_value=empty_return,
        ):
            result = await tool_fns["genes_by_homolog_group"](
                mock_ctx, group_ids=["FAKE_GROUP"],
            )
        assert result.total_matching == 0
        assert result.returned == 0
        assert result.results == []
        assert result.not_found_groups == ["FAKE_GROUP"]

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_homolog_group",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["genes_by_homolog_group"](
                mock_ctx, group_ids=["cyanorak:CK_1"],
                organisms=["MED4"], summary=True, verbose=True, limit=10,
            )
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args
        assert call_kwargs.args[0] == ["cyanorak:CK_1"]
        assert call_kwargs.kwargs["organisms"] == ["MED4"]
        assert call_kwargs.kwargs["summary"] is True
        assert call_kwargs.kwargs["verbose"] is True
        assert call_kwargs.kwargs["limit"] == 10

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, mock_ctx):
        truncated_return = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 33, "returned": 5, "truncated": True,
        }
        with patch(
            "multiomics_explorer.api.functions.genes_by_homolog_group",
            return_value=truncated_return,
        ):
            result = await tool_fns["genes_by_homolog_group"](
                mock_ctx, group_ids=["cyanorak:CK_00000570"],
            )
        assert result.truncated is True
        assert result.total_matching == 33

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        """ValueError from API is converted to ToolError."""
        from fastmcp.exceptions import ToolError

        with patch(
            "multiomics_explorer.api.functions.genes_by_homolog_group",
            side_effect=ValueError("group_ids must not be empty."),
        ):
            with pytest.raises(ToolError):
                await tool_fns["genes_by_homolog_group"](
                    mock_ctx, group_ids=[],
                )

    @pytest.mark.asyncio
    async def test_offset_passed_to_api(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_homolog_group",
            return_value={**self._SAMPLE_API_RETURN, "offset": 5},
        ) as mock_api:
            await tool_fns["genes_by_homolog_group"](
                mock_ctx, group_ids=["cyanorak:CK_00000570"], offset=5,
            )
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args.kwargs if mock_api.call_args.kwargs else {}
        assert call_kwargs.get("offset") == 5


# ---------------------------------------------------------------------------
# backlog 2d.2 — genes_by_homolog_group by_clade envelope rollup
# ---------------------------------------------------------------------------
class TestGenesByHomologGroupByCladeWrapper:
    """`by_clade: list[HomologGroupCladeBreakdown]` on the response model."""

    _BY_CLADE = [
        {"genus": "Prochlorococcus", "clade": "HLII", "organism_count": 18,
         "organisms_in_clade": 19, "gene_count": 30},
        {"genus": "Alteromonas", "clade": None, "organism_count": 1,
         "organisms_in_clade": 5, "gene_count": 1},
        {"genus": None, "clade": None, "organism_count": 1,
         "organisms_in_clade": 1, "gene_count": 2},
    ]

    @staticmethod
    def _models(tool_fns):
        import typing
        resp = typing.get_type_hints(tool_fns["genes_by_homolog_group"])["return"]
        ann = resp.model_fields["by_clade"].annotation
        assert typing.get_origin(ann) is list
        (item,) = typing.get_args(ann)
        return resp, item

    def test_response_has_by_clade_list(self, tool_fns):
        resp, item = self._models(tool_fns)
        assert "by_clade" in resp.model_fields
        assert item.__name__ == "HomologGroupCladeBreakdown"
        assert resp.model_fields["by_clade"].description

    def test_breakdown_fields_and_types(self, tool_fns):
        _, item = self._models(tool_fns)
        fields = item.model_fields
        assert set(fields) == {"genus", "clade", "organism_count",
                               "organisms_in_clade", "gene_count"}
        assert fields["genus"].annotation == (str | None)
        assert fields["clade"].annotation == (str | None)
        for name in ("organism_count", "organisms_in_clade", "gene_count"):
            assert fields[name].annotation is int, name
        for name, f in fields.items():
            assert f.description, f"HomologGroupCladeBreakdown.{name} needs a description"

    @pytest.mark.asyncio
    async def test_by_clade_passed_through(self, tool_fns, mock_ctx):
        api_return = {**TestGenesByHomologGroupWrapper._SAMPLE_API_RETURN,
                      "by_clade": self._BY_CLADE}
        with patch(
            "multiomics_explorer.api.functions.genes_by_homolog_group",
            return_value=api_return,
        ):
            result = await tool_fns["genes_by_homolog_group"](
                mock_ctx, group_ids=["cyanorak:CK_00000570"],
            )
        assert len(result.by_clade) == 3
        first = result.by_clade[0]
        assert first.genus == "Prochlorococcus"
        assert first.clade == "HLII"
        assert first.organism_count == 18
        assert first.organisms_in_clade == 19
        assert first.gene_count == 30
        assert result.by_clade[1].clade is None
        assert result.by_clade[2].genus is None
        dumped = result.model_dump()
        assert dumped["by_clade"] == self._BY_CLADE

    @pytest.mark.asyncio
    async def test_by_clade_empty(self, tool_fns, mock_ctx):
        api_return = {**TestGenesByHomologGroupWrapper._SAMPLE_API_RETURN,
                      "by_clade": []}
        with patch(
            "multiomics_explorer.api.functions.genes_by_homolog_group",
            return_value=api_return,
        ):
            result = await tool_fns["genes_by_homolog_group"](
                mock_ctx, group_ids=["cyanorak:CK_00000570"], summary=True,
            )
        assert result.by_clade == []
        assert result.model_dump()["by_clade"] == []


# ---------------------------------------------------------------------------
# backlog 2d.1 — differential_expression_by_gene compact `product`
# ---------------------------------------------------------------------------
class TestDifferentialExpressionByGeneCompactProductWrapper:
    """ExpressionRow.product is a compact column (no longer verbose-only)."""

    @staticmethod
    def _row_model(tool_fns):
        import typing
        resp = typing.get_type_hints(
            tool_fns["differential_expression_by_gene"])["return"]
        ann = resp.model_fields["results"].annotation
        return typing.get_args(ann)[0]

    def test_product_field_declared_with_compact_columns(self, tool_fns):
        """Declared after gene_name, before experiment_id (compact order)."""
        names = list(self._row_model(tool_fns).model_fields)
        assert names.index("gene_name") < names.index("product") < (
            names.index("experiment_id"))

    def test_product_field_nullable_with_description(self, tool_fns):
        f = self._row_model(tool_fns).model_fields["product"]
        assert f.annotation == (str | None)
        assert f.description
        assert "verbose" not in f.description.lower()

    @pytest.mark.asyncio
    async def test_compact_row_serializes_product(self, tool_fns, mock_ctx):
        import copy
        data = copy.deepcopy(TestDifferentialExpressionByGeneWrapper._SAMPLE_API_RETURN)
        data["results"][0]["product"] = "DNA polymerase III, beta subunit"
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=data,
        ):
            result = await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4",
            )
        assert result.results[0].product == "DNA polymerase III, beta subunit"
        dumped = result.model_dump()
        assert dumped["results"][0]["product"] == (
            "DNA polymerase III, beta subunit")

    @pytest.mark.asyncio
    async def test_compact_row_null_product_kept(self, tool_fns, mock_ctx):
        """A gene with no product serializes product: null on compact rows."""
        import copy
        data = copy.deepcopy(TestDifferentialExpressionByGeneWrapper._SAMPLE_API_RETURN)
        data["results"][0]["product"] = None
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=data,
        ):
            result = await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4",
            )
        dumped = result.model_dump()
        assert "product" in dumped["results"][0]
        assert dumped["results"][0]["product"] is None


# ---------------------------------------------------------------------------
# differential_expression_by_ortholog
# ---------------------------------------------------------------------------
class TestDifferentialExpressionByOrthologWrapper:
    """Tests for differential_expression_by_ortholog MCP wrapper."""

    _SAMPLE_API_RETURN = {
        "total_matching": 10,
        "matching_genes": 3,
        "matching_groups": 1,
        "experiment_count": 2,
        "median_abs_log2fc": 1.5,
        "max_abs_log2fc": 3.0,
        "by_organism": [{"organism_name": "MED4", "count": 10}],
        "rows_by_status": {"significant_up": 5, "significant_down": 3,
                           "not_significant": 2},
        "rows_by_treatment_type": {"nitrogen_limitation": 10},
        "rows_by_background_factors": {},
        "by_table_scope": {"all_detected_genes": 10},
        "top_groups": [{"group_id": "g1", "consensus_gene_name": "psbB",
                        "consensus_product": "CP47",
                        "significant_genes": 3, "total_genes": 5}],
        "top_experiments": [{"experiment_id": "EXP001",
                             "treatment_type": ["nitrogen_limitation"],
                             "background_factors": [],
                             "organism_name": "MED4",
                             "significant_genes": 3}],
        "not_found_groups": [],
        "not_matched_groups": [],
        "not_found_organisms": [],
        "not_matched_organisms": [],
        "not_found_experiments": [],
        "not_matched_experiments": [],
        "returned": 1,
        "truncated": False,
        "results": [
            {"group_id": "g1", "consensus_gene_name": "psbB",
             "consensus_product": "CP47", "experiment_id": "EXP001",
             "treatment_type": ["nitrogen_limitation"],
             "background_factors": [],
             "organism_name": "MED4", "coculture_partner": [],
             "timepoint": "24h", "timepoint_hours": 24.0,
             "timepoint_order": 3, "genes_with_expression": 3,
             "total_genes": 5, "significant_up": 2,
             "significant_down": 1, "not_significant": 0},
        ],
    }

    @pytest.mark.asyncio
    async def test_returns_response_model(self, tool_fns, mock_ctx):
        """API dict is converted to Pydantic response model."""
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_ortholog",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["differential_expression_by_ortholog"](
                mock_ctx, group_ids=["g1"],
            )
        assert result.total_matching == 10
        assert result.returned == 1
        assert len(result.results) == 1

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_ortholog",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["differential_expression_by_ortholog"](
                mock_ctx, group_ids=["g1"],
                organisms=["MED4"], direction="up",
                significant_only=True, verbose=True, limit=10,
                summary=True,
            )
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args.kwargs
        assert call_kwargs["group_ids"] == ["g1"]
        assert call_kwargs["organisms"] == ["MED4"]
        assert call_kwargs["direction"] == "up"
        assert call_kwargs["significant_only"] is True
        assert call_kwargs["verbose"] is True
        assert call_kwargs["limit"] == 10
        assert call_kwargs["summary"] is True

    @pytest.mark.asyncio
    async def test_treatment_background_filters_forwarded(
        self, tool_fns, mock_ctx,
    ):
        """treatment_type / background_factors pass through to api (2b.6a)."""
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_ortholog",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["differential_expression_by_ortholog"](
                mock_ctx, group_ids=["g1"],
                treatment_type=["diel"], background_factors=["axenic"],
            )
        call_kwargs = mock_api.call_args.kwargs
        assert call_kwargs["treatment_type"] == ["diel"]
        assert call_kwargs["background_factors"] == ["axenic"]

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, mock_ctx):
        empty_return = {
            "total_matching": 0, "matching_genes": 0, "matching_groups": 0,
            "experiment_count": 0, "median_abs_log2fc": None,
            "max_abs_log2fc": None, "results": [], "returned": 0,
            "truncated": False,
            "by_organism": [], "rows_by_status": {},
            "rows_by_treatment_type": {}, "rows_by_background_factors": {},
            "by_table_scope": {},
            "top_groups": [], "top_experiments": [],
            "not_found_groups": ["g1"], "not_matched_groups": [],
            "not_found_organisms": [], "not_matched_organisms": [],
            "not_found_experiments": [], "not_matched_experiments": [],
        }
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_ortholog",
            return_value=empty_return,
        ):
            result = await tool_fns["differential_expression_by_ortholog"](
                mock_ctx, group_ids=["g1"],
            )
        assert result.returned == 0
        assert result.not_found_groups == ["g1"]

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        """ValueError from API is converted to ToolError."""
        from fastmcp.exceptions import ToolError

        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_ortholog",
            side_effect=ValueError("group_ids must not be empty."),
        ):
            with pytest.raises(ToolError):
                await tool_fns["differential_expression_by_ortholog"](
                    mock_ctx, group_ids=[],
                )

    @pytest.mark.asyncio
    async def test_offset_passed_to_api(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_ortholog",
            return_value={**self._SAMPLE_API_RETURN, "offset": 5},
        ) as mock_api:
            await tool_fns["differential_expression_by_ortholog"](
                mock_ctx, group_ids=["g1"], offset=5,
            )
        mock_api.assert_called_once()
        call_kwargs = mock_api.call_args.kwargs if mock_api.call_args.kwargs else {}
        assert call_kwargs.get("offset") == 5


# ---------------------------------------------------------------------------
# gene_response_profile
# ---------------------------------------------------------------------------
class TestGeneResponseProfileWrapper:
    @pytest.mark.asyncio
    async def test_returns_response_model(self, tool_fns, mock_ctx):
        _conn_from(mock_ctx).execute_query.side_effect = [
            [{"organisms": ["Prochlorococcus MED4"]}],
            [{
                "found_genes": ["PMM0370"],
                "has_expression": ["PMM0370"],
                "has_significant": ["PMM0370"],
                "has_any_edge": ["PMM0370"],
                "group_totals": [
                    {"group_key": "nitrogen_stress", "experiments": 4, "timepoints": 14},
                ],
            }],
            [{
                "locus_tag": "PMM0370", "gene_name": "cynA",
                "product": "cyanate transporter", "gene_category": "Inorganic ion transport",
                "group_key": "nitrogen_stress", "experiments_tested": 3,
                "timepoints_tested": 8, "timepoints_up": 8, "timepoints_down": 0,
                "rank_ups": [3, 5, 8], "rank_downs": [],
                "log2fcs_up": [5.7, 4.2, 3.1], "log2fcs_down": [],
                "experiments_up": 3, "experiments_down": 0,
            }],
        ]
        result = await tool_fns["gene_response_profile"](mock_ctx, locus_tags=["PMM0370"])
        assert hasattr(result, "results")
        assert hasattr(result, "genes_queried")
        assert hasattr(result, "returned")
        assert hasattr(result, "truncated")
        assert hasattr(result, "organism_name")

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, mock_ctx):
        _conn_from(mock_ctx).execute_query.side_effect = [
            [{"organisms": ["Prochlorococcus MED4"]}],
            [{"found_genes": [], "has_expression": [], "has_significant": [], "has_any_edge": [], "group_totals": []}],
            [],
        ]
        result = await tool_fns["gene_response_profile"](mock_ctx, locus_tags=["FAKE999"])
        assert result.results == []
        assert result.returned == 0

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        _conn_from(mock_ctx).execute_query.side_effect = ValueError("bad")
        with pytest.raises(ToolError):
            await tool_fns["gene_response_profile"](mock_ctx, locus_tags=["PMM0370"])


# ---------------------------------------------------------------------------
# list_clustering_analyses
# ---------------------------------------------------------------------------
class TestListClusteringAnalysesWrapper:
    """Tests for list_clustering_analyses MCP wrapper."""

    _SAMPLE_API_RETURN = {
        "total_entries": 4,
        "total_matching": 2,
        "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 2}],
        "by_cluster_type": [{"cluster_type": "stress_response", "count": 2}],
        "by_treatment_type": [{"treatment_type": "nitrogen_stress", "count": 2}],
        "by_background_factors": [],
        "by_omics_type": [{"omics_type": "MICROARRAY", "count": 2}],
        "score_max": None,
        "score_median": None,
        "returned": 1,
        "offset": 0,
        "truncated": True,
        "results": [
            {"analysis_id": "ca:msb4100087:med4:nitrogen",
             "name": "MED4 nitrogen stress response clustering",
             "organism_name": "Prochlorococcus MED4",
             "cluster_method": "K-means",
             "cluster_type": "stress_response",
             "cluster_count": 9,
             "total_gene_count": 45,
             "treatment_type": ["nitrogen_stress"],
             "background_factors": [],
             "omics_type": "MICROARRAY",
             "experiment_ids": ["exp:msb4100087:1"],
             "clusters": [
                 {"cluster_id": "cluster:msb4100087:med4:up_n_transport",
                  "name": "MED4 cluster 1 (up, N transport)",
                  "member_count": 5},
             ]},
        ],
    }

    @pytest.mark.asyncio
    async def test_warnings_default_empty_when_missing(self, tool_fns, mock_ctx):
        """api envelope without a `warnings` key -> response.warnings == []
        (llm-review 2b.3)."""
        with patch(
            "multiomics_explorer.api.functions.list_clustering_analyses",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["list_clustering_analyses"](mock_ctx)
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_warnings_forwarded_when_present(self, tool_fns, mock_ctx):
        """api envelope with warnings=["x"] -> response.warnings == ["x"]
        (proves the constructor wiring, not just the Pydantic default;
        llm-review 2b.3)."""
        with patch(
            "multiomics_explorer.api.functions.list_clustering_analyses",
            return_value={**self._SAMPLE_API_RETURN, "warnings": ["x"]},
        ):
            result = await tool_fns["list_clustering_analyses"](mock_ctx)
        assert result.warnings == ["x"]

    @pytest.mark.asyncio
    async def test_returns_response_model(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_clustering_analyses",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["list_clustering_analyses"](mock_ctx)
        assert result.total_entries == 4
        assert result.total_matching == 2
        assert result.returned == 1
        assert len(result.results) == 1
        r = result.results[0]
        assert r.analysis_id == "ca:msb4100087:med4:nitrogen"
        assert r.cluster_count == 9
        assert len(r.clusters) == 1
        assert r.clusters[0].cluster_id == "cluster:msb4100087:med4:up_n_transport"
        assert r.clusters[0].member_count == 5

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_clustering_analyses",
            side_effect=ValueError("search_text must not be empty"),
        ):
            with pytest.raises(ToolError, match="search_text must not be empty"):
                await tool_fns["list_clustering_analyses"](
                    mock_ctx, search_text="")

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_clustering_analyses",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["list_clustering_analyses"](
                mock_ctx, search_text="nitrogen",
                organism="MED4", cluster_type="stress_response",
                summary=True, verbose=True, limit=10,
            )
        mock_api.assert_called_once()
        kwargs = mock_api.call_args.kwargs
        assert kwargs["search_text"] == "nitrogen"
        assert kwargs["organism"] == "MED4"
        assert kwargs["cluster_type"] == "stress_response"
        assert kwargs["summary"] is True


# ---------------------------------------------------------------------------
# gene_clusters_by_gene
# ---------------------------------------------------------------------------
class TestGeneClustersByGeneWrapper:
    """Tests for gene_clusters_by_gene MCP wrapper."""

    _SAMPLE_API_RETURN = {
        "total_matching": 2, "total_clusters": 2,
        "genes_with_clusters": 2, "genes_without_clusters": 0,
        "not_found": [], "not_matched": [],
        "by_cluster_type": [{"cluster_type": "stress_response", "count": 2}],
        "by_treatment_type": [{"treatment_type": "nitrogen_stress", "count": 2}],
        "by_background_factors": [],
        "by_analysis": [{"analysis_id": "ca:msb4100087:med4:nitrogen", "count": 2}],
        "returned": 1, "offset": 0, "truncated": True,
        "results": [
            {"locus_tag": "PMM0370", "gene_name": "cynA",
             "cluster_id": "cluster:msb4100087:med4:up_n_transport",
             "cluster_name": "MED4 cluster 1 (up, N transport)",
             "cluster_type": "stress_response",
             "membership_score": None,
             "analysis_id": "ca:msb4100087:med4:nitrogen",
             "analysis_name": "MED4 nitrogen stress response clustering",
             "treatment_type": ["nitrogen_stress"],
             "background_factors": []},
        ],
    }

    @pytest.mark.asyncio
    async def test_warnings_default_empty_when_missing(self, tool_fns, mock_ctx):
        """api envelope without a `warnings` key -> response.warnings == []
        (llm-review 2b.3)."""
        with patch(
            "multiomics_explorer.api.functions.gene_clusters_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["gene_clusters_by_gene"](
                mock_ctx, locus_tags=["PMM0370"])
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_warnings_forwarded_when_present(self, tool_fns, mock_ctx):
        """api envelope with warnings=["x"] -> response.warnings == ["x"]
        (proves the constructor wiring, not just the Pydantic default;
        llm-review 2b.3)."""
        with patch(
            "multiomics_explorer.api.functions.gene_clusters_by_gene",
            return_value={**self._SAMPLE_API_RETURN, "warnings": ["x"]},
        ):
            result = await tool_fns["gene_clusters_by_gene"](
                mock_ctx, locus_tags=["PMM0370"])
        assert result.warnings == ["x"]

    @pytest.mark.asyncio
    async def test_returns_response_model(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_clusters_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["gene_clusters_by_gene"](
                mock_ctx, locus_tags=["PMM0370"])
        assert result.total_matching == 2
        assert result.genes_with_clusters == 2
        assert len(result.results) == 1
        r = result.results[0]
        assert r.analysis_id == "ca:msb4100087:med4:nitrogen"
        assert r.treatment_type == ["nitrogen_stress"]
        assert r.background_factors == []

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_clusters_by_gene",
            side_effect=ValueError("locus_tags must not be empty"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["gene_clusters_by_gene"](
                    mock_ctx, locus_tags=[])

    @pytest.mark.asyncio
    async def test_default_limit_is_25(self, tool_fns, mock_ctx):
        """MCP default limit is 25 (llm-review 2b.2), up from 5."""
        with patch(
            "multiomics_explorer.api.functions.gene_clusters_by_gene",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["gene_clusters_by_gene"](
                mock_ctx, locus_tags=["PMM0370"])
        mock_api.assert_called_once()
        assert mock_api.call_args.kwargs["limit"] == 25


class TestGenesInClusterWrapper:
    """Tests for genes_in_cluster MCP wrapper."""

    _SAMPLE_API_RETURN = {
        "total_matching": 5,
        "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 5}],
        "by_cluster": [{"cluster_id": "cluster:msb4100087:med4:up_n_transport",
                         "cluster_name": "MED4 cluster 1", "count": 5}],
        "top_categories": [{"category": "N-metabolism", "count": 3}],
        "genes_per_cluster_max": 5,
        "genes_per_cluster_median": 5.0,
        "not_found_clusters": [],
        "not_matched_clusters": [],
        "not_matched_organism": None,
        "returned": 1, "offset": 0, "truncated": True,
        "results": [
            {"locus_tag": "PMM0370", "gene_name": "cynA",
             "product": "cyanate ABC transporter",
             "gene_category": "N-metabolism",
             "organism_name": "Prochlorococcus MED4",
             "cluster_id": "cluster:msb4100087:med4:up_n_transport",
             "cluster_name": "MED4 cluster 1 (up, N transport)",
             "membership_score": None},
        ],
    }

    _SAMPLE_ANALYSIS_API_RETURN = {
        "total_matching": 5,
        "analysis_name": "MED4 nitrogen stress response clustering",
        "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 5}],
        "by_cluster": [{"cluster_id": "cluster:msb4100087:med4:up_n_transport",
                         "cluster_name": "MED4 cluster 1", "count": 5}],
        "top_categories": [{"category": "N-metabolism", "count": 3}],
        "genes_per_cluster_max": 5,
        "genes_per_cluster_median": 5.0,
        "not_found_clusters": [],
        "not_matched_clusters": [],
        "not_matched_organism": None,
        "returned": 1, "offset": 0, "truncated": True,
        "results": [
            {"locus_tag": "PMM0370", "gene_name": "cynA",
             "product": "cyanate ABC transporter",
             "gene_category": "N-metabolism",
             "organism_name": "Prochlorococcus MED4",
             "cluster_id": "cluster:msb4100087:med4:up_n_transport",
             "cluster_name": "MED4 cluster 1 (up, N transport)",
             "membership_score": None},
        ],
    }

    @pytest.mark.asyncio
    async def test_returns_response_model(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_in_cluster",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["genes_in_cluster"](
                mock_ctx,
                cluster_ids=["cluster:msb4100087:med4:up_n_transport"])
        assert result.total_matching == 5
        assert result.genes_per_cluster_max == 5
        assert len(result.results) == 1
        assert result.analysis_name is None

    @pytest.mark.asyncio
    async def test_analysis_id_returns_analysis_name(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_in_cluster",
            return_value=self._SAMPLE_ANALYSIS_API_RETURN,
        ):
            result = await tool_fns["genes_in_cluster"](
                mock_ctx,
                analysis_id="ca:msb4100087:med4:nitrogen")
        assert result.analysis_name == "MED4 nitrogen stress response clustering"
        assert result.total_matching == 5

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_in_cluster",
            side_effect=ValueError("Must provide cluster_ids or analysis_id."),
        ):
            with pytest.raises(ToolError):
                await tool_fns["genes_in_cluster"](mock_ctx)

    @pytest.mark.asyncio
    async def test_default_limit_is_25(self, tool_fns, mock_ctx):
        """MCP default limit is 25 (llm-review 2b.2), up from 5."""
        with patch(
            "multiomics_explorer.api.functions.genes_in_cluster",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["genes_in_cluster"](
                mock_ctx,
                cluster_ids=["cluster:msb4100087:med4:up_n_transport"])
        mock_api.assert_called_once()
        assert mock_api.call_args.kwargs["limit"] == 25

    @pytest.mark.asyncio
    async def test_not_found_analysis_wired_through(self, tool_fns, mock_ctx):
        """llm-review 2b.3 Task 5: not_found_analysis + warnings pass through."""
        with patch(
            "multiomics_explorer.api.functions.genes_in_cluster",
            return_value={
                **self._SAMPLE_API_RETURN,
                "not_found_analysis": "nope",
                "warnings": [
                    "analysis_id 'nope' not found — see "
                    "list_clustering_analyses(organism=...)"
                ],
            },
        ):
            result = await tool_fns["genes_in_cluster"](
                mock_ctx, analysis_id="nope")
        assert result.not_found_analysis == "nope"
        assert result.warnings == [
            "analysis_id 'nope' not found — see "
            "list_clustering_analyses(organism=...)"
        ]

    @pytest.mark.asyncio
    async def test_not_found_analysis_defaults_none(self, tool_fns, mock_ctx):
        """Missing key (older api shape) defaults to None / []."""
        with patch(
            "multiomics_explorer.api.functions.genes_in_cluster",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["genes_in_cluster"](
                mock_ctx,
                cluster_ids=["cluster:msb4100087:med4:up_n_transport"])
        assert result.not_found_analysis is None
        assert result.warnings == []


# ---------------------------------------------------------------------------
# ontology_landscape
# ---------------------------------------------------------------------------

class TestOntologyLandscapeWrapper:
    _SAMPLE_API_RETURN = {
        "organism_name": "Prochlorococcus MED4",
        "organism_gene_count": 1976,
        "n_ontologies": 1,
        "by_ontology": {
            "cyanorak_role": {
                "best_level": 1, "best_genome_coverage": 0.75,
                "best_relevance_rank": 1, "n_levels": 3,
            },
        },
        "not_found": [],
        "not_matched": [],
        "results": [{
            "ontology_type": "cyanorak_role", "level": 1,
            "relevance_rank": 1,
            "n_terms_with_genes": 110, "n_genes_at_level": 1491,
            "genome_coverage": 0.755,
            "min_genes_per_term": 5, "q1_genes_per_term": 9.0,
            "median_genes_per_term": 14.0, "q3_genes_per_term": 23.0,
            "max_genes_per_term": 340,
            "n_levels_in_ontology": 3,
            "best_effort_share": None,
        }],
        "returned": 1, "total_matching": 3, "truncated": True, "offset": 0,
    }

    @pytest.mark.asyncio
    async def test_returns_pydantic_response(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.ontology_landscape",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["ontology_landscape"](
                mock_ctx, organism="MED4",
            )
        assert type(result).__name__ == "OntologyLandscapeResponse"

    @pytest.mark.asyncio
    async def test_has_expected_fields(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.ontology_landscape",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["ontology_landscape"](
                mock_ctx, organism="MED4",
            )
        assert result.total_matching == 3
        assert result.returned == 1
        assert result.truncated is True
        assert result.organism_gene_count == 1976
        assert len(result.results) == 1
        assert result.results[0].ontology_type == "cyanorak_role"
        assert result.results[0].relevance_rank == 1
        assert "cyanorak_role" in result.by_ontology
        assert result.by_ontology["cyanorak_role"].best_relevance_rank == 1

    @pytest.mark.asyncio
    async def test_passes_through_skipped_ontologies_and_warnings(
            self, tool_fns, mock_ctx):
        data = {
            **self._SAMPLE_API_RETURN,
            "filters_applied": {"call_class": ["peptidase"]},
            "trust_axes": {"merops": ["sources", "evidence"]},
            "skipped_ontologies": [
                {"ontology": "go_bp", "reason": "call_class is MEROPS-only"}],
            "warnings": ["call_class applies to merops only; skipped go_bp"],
        }
        with patch(
            "multiomics_explorer.api.functions.ontology_landscape",
            return_value=data,
        ):
            result = await tool_fns["ontology_landscape"](
                mock_ctx, organism="MED4", ontology=["merops", "go_bp"],
                call_class=["peptidase"],
            )
        assert result.skipped_ontologies == data["skipped_ontologies"]
        assert result.warnings == data["warnings"]
        assert result.filters_applied == data["filters_applied"]
        assert result.trust_axes == data["trust_axes"]

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.ontology_landscape",
            side_effect=ValueError("no organism matching 'BOGUS'"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["ontology_landscape"](mock_ctx, organism="BOGUS")

    @pytest.mark.asyncio
    async def test_default_limit_is_15(self, mock_ctx, tool_fns):
        """MCP default limit is 15 (llm-review 2b.2) — a pre-flight ranking
        table read by an LLM doesn't need every (ontology x level) row by
        default. Explicit None still returns everything."""
        with patch(
            "multiomics_explorer.api.functions.ontology_landscape",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["ontology_landscape"](mock_ctx, organism="MED4")
            kwargs = mock_api.call_args.kwargs
            assert kwargs["limit"] == 15, (
                f"Expected default limit=15, got {kwargs['limit']}"
            )

    @pytest.mark.asyncio
    async def test_explicit_none_still_returns_all_rows(self, mock_ctx, tool_fns):
        """Passing limit=None explicitly is still honored (unbounded)."""
        with patch(
            "multiomics_explorer.api.functions.ontology_landscape",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["ontology_landscape"](
                mock_ctx, organism="MED4", limit=None,
            )
            assert mock_api.call_args.kwargs["limit"] is None


class TestPathwayEnrichmentWrapper:
    def test_response_model_imports(self):
        from multiomics_explorer.mcp_server.tools import (
            PathwayEnrichmentResult,
            PathwayEnrichmentResponse,
        )
        assert PathwayEnrichmentResult is not None
        assert PathwayEnrichmentResponse is not None

    def test_every_result_field_has_description(self):
        from multiomics_explorer.mcp_server.tools import PathwayEnrichmentResult
        for name, field in PathwayEnrichmentResult.model_fields.items():
            assert field.description, (
                f"PathwayEnrichmentResult.{name} missing Field(description=...)"
            )

    def test_every_envelope_field_has_description(self):
        from multiomics_explorer.mcp_server.tools import PathwayEnrichmentResponse
        for name, field in PathwayEnrichmentResponse.model_fields.items():
            assert field.description, (
                f"PathwayEnrichmentResponse.{name} missing Field(description=...)"
            )

    def test_clusterprofiler_names_mention_equivalent(self):
        """clusterProfiler-named fields must document the mapping."""
        from multiomics_explorer.mcp_server.tools import PathwayEnrichmentResult
        expected_mentions = {
            "gene_ratio": "GeneRatio",
            "bg_ratio": "BgRatio",
            "rich_factor": "RichFactor",
            "fold_enrichment": "FoldEnrichment",
            "count": "Count",
        }
        for field_name, cp_name in expected_mentions.items():
            field = PathwayEnrichmentResult.model_fields[field_name]
            assert cp_name in field.description, (
                f"{field_name} description should mention clusterProfiler name {cp_name}"
            )

    # Default limit=25 / include_nonsignificant=False (llm-review 2b.2) are
    # asserted via calling behavior in TestEnrichmentDefaults below —
    # introspecting FastMCP's tool registry for signature defaults is brittle.


class TestClusterEnrichmentWrapper:
    def test_response_model_imports(self):
        from multiomics_explorer.mcp_server.tools import (
            ClusterEnrichmentResult,
            ClusterEnrichmentResponse,
        )
        assert ClusterEnrichmentResult is not None
        assert ClusterEnrichmentResponse is not None

    def test_every_result_field_has_description(self):
        from multiomics_explorer.mcp_server.tools import ClusterEnrichmentResult
        for name, field in ClusterEnrichmentResult.model_fields.items():
            assert field.description, (
                f"ClusterEnrichmentResult.{name} missing Field(description=...)"
            )

    def test_every_envelope_field_has_description(self):
        from multiomics_explorer.mcp_server.tools import ClusterEnrichmentResponse
        for name, field in ClusterEnrichmentResponse.model_fields.items():
            assert field.description, (
                f"ClusterEnrichmentResponse.{name} missing Field(description=...)"
            )

    def test_clusterprofiler_names_mention_equivalent(self):
        from multiomics_explorer.mcp_server.tools import ClusterEnrichmentResult
        expected_mentions = {
            "gene_ratio": "GeneRatio",
            "bg_ratio": "BgRatio",
            "rich_factor": "RichFactor",
            "fold_enrichment": "FoldEnrichment",
            "count": "Count",
        }
        for field_name, cp_name in expected_mentions.items():
            field = ClusterEnrichmentResult.model_fields[field_name]
            assert cp_name in field.description, (
                f"{field_name} description should mention clusterProfiler name {cp_name}"
            )


class TestEnrichmentDefaults:
    """llm-review 2b.2 Task 2: MCP defaults are significant-only rows,
    limit=25 — verified by calling behavior (the wrapper forwards
    `include_nonsignificant` to api.* and `limit` to `result.to_envelope`),
    not by introspecting FastMCP's registered signature.
    """

    @staticmethod
    def _bare_result(kind):
        from multiomics_explorer.analysis.enrichment import (
            EnrichmentInputs, EnrichmentResult,
        )
        import pandas as pd

        inputs = EnrichmentInputs(
            organism_name="MED4", gene_sets={}, background={}, cluster_metadata={},
            analysis_metadata=(
                {
                    "analysis_id": "ca:1", "analysis_name": "Test",
                    "cluster_method": "kmeans", "cluster_type": "diel_cycle",
                    "omics_type": "transcriptomics",
                    "treatment_type": [], "background_factors": [],
                    "growth_phases": [], "experiment_ids": [],
                }
                if kind == "cluster" else {}
            ),
        )
        return EnrichmentResult(
            kind=kind, organism_name="MED4", ontology="cyanorak_role", level=1,
            results=pd.DataFrame(), inputs=inputs, term2gene=pd.DataFrame(),
            params={"pvalue_cutoff": 0.05},
        )

    @pytest.mark.asyncio
    async def test_pathway_enrichment_default_forwards_significant_only_and_limit_25(
        self, tool_fns, mock_ctx
    ):
        result = self._bare_result("pathway")
        result.to_envelope = MagicMock(wraps=result.to_envelope)
        captured = {}

        def fake_pathway_enrichment(**kwargs):
            captured.update(kwargs)
            return result

        with patch(
            "multiomics_explorer.mcp_server.tools.api.pathway_enrichment",
            side_effect=fake_pathway_enrichment,
        ):
            await tool_fns["pathway_enrichment"](
                mock_ctx, organism="MED4", experiment_ids=["exp1"],
                ontology="cyanorak_role", level=1,
            )

        assert captured["include_nonsignificant"] is False
        _, to_envelope_kwargs = result.to_envelope.call_args
        assert to_envelope_kwargs["limit"] == 25

    @pytest.mark.asyncio
    async def test_cluster_enrichment_default_forwards_significant_only_and_limit_25(
        self, tool_fns, mock_ctx
    ):
        result = self._bare_result("cluster")
        result.to_envelope = MagicMock(wraps=result.to_envelope)
        captured = {}

        def fake_cluster_enrichment(**kwargs):
            captured.update(kwargs)
            return result

        with patch(
            "multiomics_explorer.mcp_server.tools.api.cluster_enrichment",
            side_effect=fake_cluster_enrichment,
        ):
            await tool_fns["cluster_enrichment"](
                mock_ctx, analysis_id="ca:1", organism="MED4",
                ontology="cyanorak_role", level=1,
            )

        assert captured["include_nonsignificant"] is False
        _, to_envelope_kwargs = result.to_envelope.call_args
        assert to_envelope_kwargs["limit"] == 25


class TestListDerivedMetricsWrapper:
    """Tests for list_derived_metrics MCP wrapper."""

    _SAMPLE_API_RETURN = {
        "total_entries": 13,
        "total_matching": 2,
        "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 2}],
        "by_value_kind": [{"value_kind": "numeric", "count": 2}],
        "by_metric_type": [{"metric_type": "diel_amplitude_protein_log2", "count": 2}],
        "by_compartment": [{"compartment": "whole_cell", "count": 2}],
        "by_omics_type": [{"omics_type": "PAIRED_RNASEQ_PROTEOME", "count": 2}],
        "by_treatment_type": [{"treatment_type": "diel", "count": 2}],
        "by_background_factors": [],
        "by_growth_phase": [],
        "score_max": None,
        "score_median": None,
        "returned": 1,
        "offset": 0,
        "truncated": True,
        "results": [
            {
                "derived_metric_id": "dm:10.1038/s41396-020-0597-6:med4:diel_amplitude_protein_log2",
                "name": "Protein diel amplitude (log2)",
                "metric_type": "diel_amplitude_protein_log2",
                "value_kind": "numeric",
                "rankable": True,
                "has_p_value": False,
                "unit": "log2",
                "allowed_categories": None,
                "field_description": "Log2 amplitude of the diel protein oscillation.",
                "organism_name": "Prochlorococcus MED4",
                "experiment_id": "exp:10.1038/s41396-020-0597-6:diel_med4",
                "publication_doi": "10.1038/s41396-020-0597-6",
                "compartment": "whole_cell",
                "omics_type": "PAIRED_RNASEQ_PROTEOME",
                "treatment_type": ["diel"],
                "background_factors": [],
                "total_gene_count": 1200,
                "growth_phases": [],
            },
        ],
    }

    @pytest.mark.asyncio
    async def test_warnings_default_empty_when_missing(self, tool_fns, mock_ctx):
        """api envelope without a `warnings` key -> response.warnings == []
        (llm-review 2b.3)."""
        with patch(
            "multiomics_explorer.api.functions.list_derived_metrics",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["list_derived_metrics"](mock_ctx)
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_warnings_forwarded_when_present(self, tool_fns, mock_ctx):
        """api envelope with warnings=["x"] -> response.warnings == ["x"]
        (proves the constructor wiring, not just the Pydantic default;
        llm-review 2b.3)."""
        with patch(
            "multiomics_explorer.api.functions.list_derived_metrics",
            return_value={**self._SAMPLE_API_RETURN, "warnings": ["x"]},
        ):
            result = await tool_fns["list_derived_metrics"](mock_ctx)
        assert result.warnings == ["x"]

    @pytest.mark.asyncio
    async def test_returns_response_model(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_derived_metrics",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["list_derived_metrics"](mock_ctx)
        assert result.total_entries == 13
        assert result.total_matching == 2
        assert result.returned == 1
        assert len(result.results) == 1
        r = result.results[0]
        assert r.derived_metric_id == (
            "dm:10.1038/s41396-020-0597-6:med4:diel_amplitude_protein_log2"
        )
        assert r.value_kind == "numeric"
        assert r.rankable is True
        assert r.has_p_value is False

    @pytest.mark.asyncio
    async def test_summary_mode(self, tool_fns, mock_ctx):
        summary_return = {**self._SAMPLE_API_RETURN, "results": [], "truncated": True}
        with patch(
            "multiomics_explorer.api.functions.list_derived_metrics",
            return_value=summary_return,
        ):
            result = await tool_fns["list_derived_metrics"](mock_ctx, summary=True)
        assert result.results == []
        assert result.truncated is True
        assert result.total_matching > 0

    @pytest.mark.asyncio
    async def test_bool_params_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_derived_metrics",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["list_derived_metrics"](
                mock_ctx, rankable=True, has_p_value=False,
            )
        mock_api.assert_called_once()
        kwargs = mock_api.call_args.kwargs
        assert kwargs["rankable"] is True
        assert kwargs["has_p_value"] is False

    def test_value_kind_literal_enforced(self, tool_fns):
        """Verify the Literal['numeric','boolean','categorical'] annotation is present.

        Calling tool_fns[...] invokes the raw function and bypasses FastMCP's
        Pydantic validation layer, so we cannot trigger a ToolError here.
        Instead we introspect the type hint — FastMCP uses it to build the JSON
        schema that enforces the constraint at the MCP protocol boundary.
        """
        import typing
        fn = tool_fns["list_derived_metrics"]
        hints = typing.get_type_hints(fn, include_extras=True)
        vk_hint = hints.get("value_kind")
        assert vk_hint is not None, "value_kind parameter not found in type hints"
        hint_str = str(vk_hint)
        assert "Literal" in hint_str, f"Expected Literal in value_kind hint, got: {hint_str}"
        for valid in ("numeric", "boolean", "categorical"):
            assert valid in hint_str, (
                f"Expected '{valid}' in value_kind Literal, got: {hint_str}"
            )

    @pytest.mark.asyncio
    async def test_value_error_becomes_tool_error(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_derived_metrics",
            side_effect=ValueError("search_text must not be empty."),
        ):
            with pytest.raises(ToolError, match="search_text must not be empty"):
                await tool_fns["list_derived_metrics"](mock_ctx, search_text="")
        mock_ctx.warning.assert_awaited()

    @pytest.mark.asyncio
    async def test_generic_exception_becomes_tool_error(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_derived_metrics",
            side_effect=RuntimeError("unexpected db failure"),
        ):
            with pytest.raises(ToolError, match="Error in list_derived_metrics"):
                await tool_fns["list_derived_metrics"](mock_ctx)
        mock_ctx.error.assert_awaited()


class TestGeneDerivedMetricsWrapper:
    """Unit tests for gene_derived_metrics MCP wrapper."""

    @pytest.fixture
    def envelope_data(self):
        return {
            "total_matching": 9, "total_derived_metrics": 9,
            "genes_with_metrics": 1, "genes_without_metrics": 0,
            "not_found": [], "not_matched": [],
            "by_value_kind": [{"value_kind": "numeric", "count": 7}],
            "by_metric_type": [{"metric_type": "damping_ratio", "count": 1}],
            "by_metric": [{"derived_metric_id": "dm:foo", "name": "Foo",
                           "metric_type": "damping_ratio",
                           "value_kind": "numeric", "count": 1}],
            "by_compartment": [{"compartment": "whole_cell", "count": 7}],
            "by_treatment_type": [{"treatment_type": "diel", "count": 6}],
            "by_background_factors": [{"background_factor": "axenic", "count": 9}],
            "by_publication": [{"publication_doi": "10.X/Y", "count": 9}],
            "returned": 1, "offset": 0, "truncated": True,
            "results": [{
                "locus_tag": "PMM1714",
                "gene_name": "dnaN",
                "derived_metric_id": "dm:foo",
                "value_kind": "numeric",
                "name": "Foo",
                "value": 1.3,
                "rankable": True,
                "has_p_value": False,
                "rank_by_metric": 286,
                "metric_percentile": 8.36,
                "metric_bucket": "low",
                # adjusted_p_value, significant: missing in dict; Pydantic fills None
            }],
        }

    @pytest.mark.asyncio
    async def test_warnings_default_empty_when_missing(self, tool_fns, envelope_data):
        """api envelope without a `warnings` key -> response.warnings == []
        (llm-review 2b.3)."""
        from unittest.mock import patch, AsyncMock
        assert "warnings" not in envelope_data
        with patch("multiomics_explorer.mcp_server.tools.api.gene_derived_metrics",
                   return_value=envelope_data):
            ctx = AsyncMock()
            response = await tool_fns["gene_derived_metrics"](
                ctx, locus_tags=["PMM1714"])
        assert response.warnings == []

    @pytest.mark.asyncio
    async def test_warnings_forwarded_when_present(self, tool_fns, envelope_data):
        """api envelope with warnings=["x"] -> response.warnings == ["x"]
        (proves the constructor wiring, not just the Pydantic default;
        llm-review 2b.3)."""
        from unittest.mock import patch, AsyncMock
        envelope_data = {**envelope_data, "warnings": ["x"]}
        with patch("multiomics_explorer.mcp_server.tools.api.gene_derived_metrics",
                   return_value=envelope_data):
            ctx = AsyncMock()
            response = await tool_fns["gene_derived_metrics"](
                ctx, locus_tags=["PMM1714"])
        assert response.warnings == ["x"]

    @pytest.mark.asyncio
    async def test_returns_response_envelope(self, tool_fns, envelope_data):
        from unittest.mock import patch, AsyncMock
        with patch("multiomics_explorer.mcp_server.tools.api.gene_derived_metrics",
                   return_value=envelope_data):
            ctx = AsyncMock()
            response = await tool_fns["gene_derived_metrics"](
                ctx, locus_tags=["PMM1714"])
        assert response.total_matching == 9
        assert response.returned == 1
        assert len(response.by_metric) == 1

    @pytest.mark.asyncio
    async def test_polymorphic_value_field(self, tool_fns):
        """Pydantic value: float | str accepts both."""
        from unittest.mock import patch, AsyncMock
        for val in [1.3, "true", "Cytoplasmic Membrane"]:
            envelope = {
                "total_matching": 1, "total_derived_metrics": 1,
                "genes_with_metrics": 1, "genes_without_metrics": 0,
                "not_found": [], "not_matched": [],
                "by_value_kind": [], "by_metric_type": [], "by_metric": [],
                "by_compartment": [], "by_treatment_type": [],
                "by_background_factors": [], "by_publication": [],
                "returned": 1, "offset": 0, "truncated": False,
                "results": [{
                    "locus_tag": "X", "gene_name": None,
                    "derived_metric_id": "dm:1",
                    "value_kind": "numeric" if isinstance(val, float) else "boolean",
                    "name": "n", "value": val,
                    "rankable": False, "has_p_value": False,
                }],
            }
            with patch("multiomics_explorer.mcp_server.tools.api.gene_derived_metrics",
                       return_value=envelope):
                ctx = AsyncMock()
                response = await tool_fns["gene_derived_metrics"](
                    ctx, locus_tags=["X"])
            assert response.results[0].value == val

    @pytest.mark.asyncio
    async def test_sparse_extras_default_none(self, tool_fns, envelope_data):
        """Result accepts row dicts with adjusted_p_value/significant absent."""
        from unittest.mock import patch, AsyncMock
        with patch("multiomics_explorer.mcp_server.tools.api.gene_derived_metrics",
                   return_value=envelope_data):
            ctx = AsyncMock()
            response = await tool_fns["gene_derived_metrics"](
                ctx, locus_tags=["X"])
        row = response.results[0]
        assert row.adjusted_p_value is None
        assert row.significant is None
        assert row.p_value is None  # verbose-only, also default None

    @pytest.mark.asyncio
    async def test_summary_empty_results(self, tool_fns, envelope_data):
        from unittest.mock import patch, AsyncMock
        envelope_data["results"] = []
        envelope_data["returned"] = 0
        envelope_data["truncated"] = True
        with patch("multiomics_explorer.mcp_server.tools.api.gene_derived_metrics",
                   return_value=envelope_data):
            ctx = AsyncMock()
            response = await tool_fns["gene_derived_metrics"](
                ctx, locus_tags=["X"], summary=True)
        assert response.results == []
        assert response.truncated is True

    @pytest.mark.asyncio
    async def test_value_error_to_tool_error(self, tool_fns):
        from unittest.mock import patch, AsyncMock
        from fastmcp.exceptions import ToolError
        with patch("multiomics_explorer.mcp_server.tools.api.gene_derived_metrics",
                   side_effect=ValueError("locus_tags must not be empty.")):
            ctx = AsyncMock()
            with pytest.raises(ToolError, match="locus_tags must not be empty"):
                await tool_fns["gene_derived_metrics"](ctx, locus_tags=[])


class TestGenesByNumericMetricWrapper:
    """Unit tests for genes_by_numeric_metric MCP wrapper."""

    @pytest.fixture
    def envelope_data(self):
        return {
            "total_matching": 32,
            "total_derived_metrics": 1,
            "total_genes": 32,
            "by_organism": [
                {"organism_name": "Prochlorococcus MED4", "count": 32},
            ],
            "by_compartment": [{"compartment": "whole_cell", "count": 32}],
            "by_publication": [{"publication_doi": "10.X/Y", "count": 32}],
            "by_experiment": [{"experiment_id": "exp:foo", "count": 32}],
            "by_metric": [{
                "derived_metric_id": "dm:damping_ratio",
                "name": "Damping ratio",
                "metric_type": "damping_ratio",
                "value_kind": "numeric",
                "count": 32,
                "value_min": 12.2, "value_q1": 13.5,
                "value_median": 15.9, "value_q3": 18.0, "value_max": 25.3,
                "dm_value_min": 0.0, "dm_value_q1": 3.0,
                "dm_value_median": 6.0, "dm_value_q3": 10.0,
                "dm_value_max": 28.0,
                "rank_min": 1, "rank_max": 32,
            }],
            "top_categories": [
                {"gene_category": "Translation", "count": 6},
                {"gene_category": "Photosynthesis", "count": 5},
            ],
            "genes_per_metric_max": 32,
            "genes_per_metric_median": 32.0,
            "not_found_ids": [],
            "not_matched_ids": [],
            "not_found_metric_types": [],
            "not_matched_metric_types": [],
            "not_matched_organism": None,
            "excluded_derived_metrics": [],
            "warnings": [],
            "returned": 1,
            "offset": 0,
            "truncated": True,
            "results": [{
                "locus_tag": "PMM1545",
                "gene_name": "rpsH",
                "product": "30S ribosomal protein S8",
                "gene_category": "Translation",
                "organism_name": "Prochlorococcus MED4",
                "derived_metric_id": "dm:damping_ratio",
                "name": "Damping ratio",
                "value_kind": "numeric",
                "rankable": True,
                "has_p_value": False,
                "value": 25.3,
                "rank_by_metric": 1,
                "metric_percentile": 100.0,
                "metric_bucket": "top_decile",
            }],
        }

    @pytest.mark.asyncio
    async def test_returns_response_envelope(self, tool_fns, envelope_data):
        with patch(
            "multiomics_explorer.mcp_server.tools.api.genes_by_numeric_metric",
            return_value=envelope_data,
        ):
            ctx = AsyncMock()
            response = await tool_fns["genes_by_numeric_metric"](
                ctx, metric_types=["damping_ratio"], metric_bucket=["top_decile"])
        assert response.total_matching == 32
        assert response.total_derived_metrics == 1
        assert response.total_genes == 32
        assert response.returned == 1
        assert response.truncated is True
        assert len(response.by_metric) == 1
        assert response.by_metric[0].value_kind == "numeric"
        assert response.by_metric[0].dm_value_max == 28.0
        assert response.by_metric[0].rank_min == 1
        assert response.results[0].locus_tag == "PMM1545"
        assert response.results[0].value == 25.3
        assert response.results[0].metric_bucket == "top_decile"

    @pytest.mark.asyncio
    async def test_excluded_dm_envelope_field(self, tool_fns, envelope_data):
        """Pydantic accepts list[ExcludedDerivedMetric] including empty list."""
        # Empty list (default)
        with patch(
            "multiomics_explorer.mcp_server.tools.api.genes_by_numeric_metric",
            return_value=envelope_data,
        ):
            ctx = AsyncMock()
            response = await tool_fns["genes_by_numeric_metric"](
                ctx, metric_types=["damping_ratio"])
        assert response.excluded_derived_metrics == []

        # Single-entry list
        envelope_data["excluded_derived_metrics"] = [{
            "derived_metric_id": "dm:peak_time_protein_h",
            "metric_type": "peak_time_protein_h",
            "rankable": False,
            "has_p_value": False,
            "reason": "non-rankable; metric_bucket filter does not apply",
        }]
        envelope_data["warnings"] = [
            "1 non-rankable DM excluded by `metric_bucket` filter "
            "(peak_time_protein_h)",
        ]
        with patch(
            "multiomics_explorer.mcp_server.tools.api.genes_by_numeric_metric",
            return_value=envelope_data,
        ):
            ctx = AsyncMock()
            response = await tool_fns["genes_by_numeric_metric"](
                ctx, metric_types=["damping_ratio", "peak_time_protein_h"],
                metric_bucket=["top_decile"])
        assert len(response.excluded_derived_metrics) == 1
        excl = response.excluded_derived_metrics[0]
        assert excl.derived_metric_id == "dm:peak_time_protein_h"
        assert excl.rankable is False
        assert excl.has_p_value is False
        assert "non-rankable" in excl.reason
        assert len(response.warnings) == 1

    @pytest.mark.asyncio
    async def test_warnings_default_empty(self, tool_fns, envelope_data):
        """Empty warnings list parses cleanly."""
        envelope_data["warnings"] = []
        with patch(
            "multiomics_explorer.mcp_server.tools.api.genes_by_numeric_metric",
            return_value=envelope_data,
        ):
            ctx = AsyncMock()
            response = await tool_fns["genes_by_numeric_metric"](
                ctx, metric_types=["damping_ratio"])
        assert response.warnings == []

    @pytest.mark.asyncio
    async def test_summary_empty_results(self, tool_fns, envelope_data):
        """summary=True → results=[] + populated envelope."""
        envelope_data["results"] = []
        envelope_data["returned"] = 0
        envelope_data["truncated"] = True
        with patch(
            "multiomics_explorer.mcp_server.tools.api.genes_by_numeric_metric",
            return_value=envelope_data,
        ):
            ctx = AsyncMock()
            response = await tool_fns["genes_by_numeric_metric"](
                ctx, metric_types=["damping_ratio"], summary=True)
        assert response.results == []
        assert response.returned == 0
        assert response.truncated is True
        assert response.total_matching == 32
        assert len(response.by_metric) == 1

    @pytest.mark.asyncio
    async def test_value_error_to_tool_error(self, tool_fns):
        """When api/ raises ValueError, wrapper raises ToolError."""
        with patch(
            "multiomics_explorer.mcp_server.tools.api.genes_by_numeric_metric",
            side_effect=ValueError(
                "must provide one of derived_metric_ids or metric_types"),
        ):
            ctx = AsyncMock()
            with pytest.raises(
                ToolError,
                match="must provide one of derived_metric_ids or metric_types",
            ):
                await tool_fns["genes_by_numeric_metric"](ctx)

    @pytest.mark.asyncio
    async def test_default_limit_is_25(self, tool_fns, envelope_data):
        """MCP default limit is 25 (llm-review 2b.2), up from 5."""
        with patch(
            "multiomics_explorer.mcp_server.tools.api.genes_by_numeric_metric",
            return_value={**envelope_data, "results": [], "returned": 0},
        ) as mock_api:
            ctx = AsyncMock()
            await tool_fns["genes_by_numeric_metric"](
                ctx, metric_types=["damping_ratio"])
        mock_api.assert_called_once()
        assert mock_api.call_args.kwargs["limit"] == 25


# ---------------------------------------------------------------------------
# genes_by_boolean_metric
# ---------------------------------------------------------------------------
class TestGenesByBooleanMetricWrapper:
    """Unit tests for genes_by_boolean_metric MCP wrapper."""

    @pytest.fixture
    def envelope_data(self):
        return {
            "total_matching": 58,
            "total_derived_metrics": 2,
            "total_genes": 58,
            "by_organism": [
                {"organism_name": "Prochlorococcus MED4", "count": 32},
                {"organism_name": "Prochlorococcus MIT9313", "count": 26},
            ],
            "by_compartment": [{"compartment": "vesicle", "count": 58}],
            "by_publication": [
                {"publication_doi": "10.1111/1462-2920.12187", "count": 58},
            ],
            "by_experiment": [
                {"experiment_id": "exp:biller2014:med4_vesicle", "count": 32},
                {"experiment_id": "exp:biller2014:mit9313_vesicle", "count": 26},
            ],
            "by_value": [{"value": "true", "count": 58}],
            "by_metric": [
                {
                    "derived_metric_id": "dm:vesicle_proteome_member:med4",
                    "name": "MED4 vesicle proteome",
                    "metric_type": "vesicle_proteome_member",
                    "value_kind": "boolean",
                    "count": 32,
                    "true_count": 32,
                    "false_count": 0,
                    "dm_total_gene_count": 32,
                    "dm_true_count": 32,
                    "dm_false_count": 0,
                },
                {
                    "derived_metric_id": "dm:vesicle_proteome_member:mit9313",
                    "name": "MIT9313 vesicle proteome",
                    "metric_type": "vesicle_proteome_member",
                    "value_kind": "boolean",
                    "count": 26,
                    "true_count": 26,
                    "false_count": 0,
                    "dm_total_gene_count": 26,
                    "dm_true_count": 26,
                    "dm_false_count": 0,
                },
            ],
            "top_categories": [
                {"gene_category": "Membrane/wall", "count": 12},
                {"gene_category": "Unknown", "count": 6},
            ],
            "genes_per_metric_max": 32,
            "genes_per_metric_median": 29.0,
            "not_found_ids": [],
            "not_matched_ids": [],
            "not_found_metric_types": [],
            "not_matched_metric_types": [],
            "not_matched_organism": None,
            "excluded_derived_metrics": [],
            "warnings": [],
            "returned": 1,
            "offset": 0,
            "truncated": True,
            "results": [{
                "locus_tag": "PMM0090",
                "gene_name": None,
                "product": "Hypothetical protein",
                "gene_category": "Unknown",
                "organism_name": "Prochlorococcus MED4",
                "derived_metric_id": "dm:vesicle_proteome_member:med4",
                "name": "MED4 vesicle proteome",
                "value_kind": "boolean",
                "rankable": False,
                "has_p_value": False,
                "value": "true",
            }],
        }

    @pytest.mark.asyncio
    async def test_returns_response_model(self, tool_fns, envelope_data):
        with patch(
            "multiomics_explorer.mcp_server.tools.api.genes_by_boolean_metric",
            return_value=envelope_data,
        ) as mock_api:
            ctx = AsyncMock()
            response = await tool_fns["genes_by_boolean_metric"](
                ctx, metric_types=["vesicle_proteome_member"])
        assert mock_api.called
        assert response.total_matching == 58
        assert response.total_derived_metrics == 2
        assert response.total_genes == 58
        assert response.returned == 1
        assert response.truncated is True
        assert len(response.by_organism) == 2
        assert len(response.by_value) == 1
        assert response.by_value[0].value == "true"
        assert response.by_value[0].count == 58
        assert len(response.by_metric) == 2
        assert response.by_metric[0].value_kind == "boolean"
        assert response.by_metric[0].true_count == 32
        assert response.by_metric[0].false_count == 0
        assert response.by_metric[0].dm_true_count == 32
        assert response.by_metric[0].dm_false_count == 0
        assert response.results[0].locus_tag == "PMM0090"
        assert response.results[0].value == "true"
        assert response.results[0].value_kind == "boolean"
        assert response.results[0].rankable is False
        assert response.results[0].has_p_value is False
        # Always-empty cross-tool envelope keys
        assert response.excluded_derived_metrics == []
        assert response.warnings == []

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, envelope_data):
        """summary=True → results=[] + populated summary envelope."""
        envelope_data["results"] = []
        envelope_data["returned"] = 0
        envelope_data["truncated"] = True
        with patch(
            "multiomics_explorer.mcp_server.tools.api.genes_by_boolean_metric",
            return_value=envelope_data,
        ):
            ctx = AsyncMock()
            response = await tool_fns["genes_by_boolean_metric"](
                ctx, metric_types=["vesicle_proteome_member"], summary=True)
        assert response.results == []
        assert response.returned == 0
        assert response.truncated is True
        assert response.total_matching == 58
        assert len(response.by_metric) == 2

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, envelope_data):
        """All params are forwarded through to api.genes_by_boolean_metric."""
        with patch(
            "multiomics_explorer.mcp_server.tools.api.genes_by_boolean_metric",
            return_value=envelope_data,
        ) as mock_api:
            ctx = AsyncMock()
            await tool_fns["genes_by_boolean_metric"](
                ctx,
                metric_types=["vesicle_proteome_member"],
                organism="MED4",
                locus_tags=["PMM0090", "PMM0097"],
                experiment_ids=["exp:biller2014:med4_vesicle"],
                publication_dois=["10.1111/1462-2920.12187"],
                compartment="vesicle",
                treatment_type=["compartment"],
                background_factors=["axenic"],
                growth_phases=["exponential"],
                flag_value=True,
                summary=False,
                verbose=True,
                limit=10,
                offset=5,
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs["metric_types"] == ["vesicle_proteome_member"]
        assert kwargs["derived_metric_ids"] is None
        assert kwargs["organism"] == "MED4"
        assert kwargs["locus_tags"] == ["PMM0090", "PMM0097"]
        assert kwargs["experiment_ids"] == ["exp:biller2014:med4_vesicle"]
        assert kwargs["publication_dois"] == ["10.1111/1462-2920.12187"]
        assert kwargs["compartment"] == "vesicle"
        assert kwargs["treatment_type"] == ["compartment"]
        assert kwargs["background_factors"] == ["axenic"]
        assert kwargs["growth_phases"] == ["exponential"]
        assert kwargs["flag_value"] is True
        assert kwargs["summary"] is False
        assert kwargs["verbose"] is True
        assert kwargs["limit"] == 10
        assert kwargs["offset"] == 5

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, envelope_data):
        """Wrapper preserves api/'s truncated + offset bookkeeping."""
        envelope_data["returned"] = 5
        envelope_data["offset"] = 5
        envelope_data["truncated"] = True
        with patch(
            "multiomics_explorer.mcp_server.tools.api.genes_by_boolean_metric",
            return_value=envelope_data,
        ):
            ctx = AsyncMock()
            response = await tool_fns["genes_by_boolean_metric"](
                ctx, metric_types=["vesicle_proteome_member"],
                offset=5, limit=5)
        assert response.offset == 5
        assert response.truncated is True
        assert response.total_matching == 58

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns):
        """When api/ raises ValueError, wrapper raises ToolError."""
        with patch(
            "multiomics_explorer.mcp_server.tools.api.genes_by_boolean_metric",
            side_effect=ValueError(
                "must provide one of derived_metric_ids or metric_types"),
        ):
            ctx = AsyncMock()
            with pytest.raises(
                ToolError,
                match="must provide one of derived_metric_ids or metric_types",
            ):
                await tool_fns["genes_by_boolean_metric"](ctx)

    @pytest.mark.asyncio
    async def test_default_limit_is_25(self, tool_fns, envelope_data):
        """MCP default limit is 25 (llm-review 2b.2), up from 5."""
        with patch(
            "multiomics_explorer.mcp_server.tools.api.genes_by_boolean_metric",
            return_value={**envelope_data, "results": [], "returned": 0},
        ) as mock_api:
            ctx = AsyncMock()
            await tool_fns["genes_by_boolean_metric"](
                ctx, metric_types=["vesicle_proteome_member"])
        mock_api.assert_called_once()
        assert mock_api.call_args.kwargs["limit"] == 25


# ---------------------------------------------------------------------------
# genes_by_categorical_metric
# ---------------------------------------------------------------------------
class TestGenesByCategoricalMetricWrapper:
    """Unit tests for genes_by_categorical_metric MCP wrapper."""

    @pytest.fixture
    def envelope_data(self):
        return {
            "total_matching": 14,
            "total_derived_metrics": 2,
            "total_genes": 14,
            "by_organism": [
                {"organism_name": "Prochlorococcus MED4", "count": 8},
                {"organism_name": "Prochlorococcus MIT9313", "count": 6},
            ],
            "by_compartment": [{"compartment": "vesicle", "count": 14}],
            "by_publication": [
                {"publication_doi": "10.1111/1462-2920.12187", "count": 14},
            ],
            "by_experiment": [
                {"experiment_id": "exp:biller2014:med4_vesicle", "count": 8},
                {"experiment_id": "exp:biller2014:mit9313_vesicle", "count": 6},
            ],
            "by_category": [
                {"category": "Outer Membrane", "count": 8},
                {"category": "Periplasmic", "count": 6},
            ],
            "by_metric": [
                {
                    "derived_metric_id": (
                        "dm:predicted_subcellular_localization:med4"),
                    "name": "MED4 PSORTb localization",
                    "metric_type": "predicted_subcellular_localization",
                    "value_kind": "categorical",
                    "count": 8,
                    "by_category": [
                        {"category": "Outer Membrane", "count": 5},
                        {"category": "Periplasmic", "count": 3},
                    ],
                    "allowed_categories": [
                        "Cytoplasmic", "Cytoplasmic Membrane", "Periplasmic",
                        "Outer Membrane", "Extracellular", "Unknown",
                    ],
                    "dm_total_gene_count": 32,
                    "dm_by_category": [
                        {"category": "Cytoplasmic", "count": 11},
                        {"category": "Cytoplasmic Membrane", "count": 6},
                        {"category": "Outer Membrane", "count": 5},
                        {"category": "Periplasmic", "count": 3},
                        {"category": "Unknown", "count": 7},
                    ],
                },
            ],
            "top_categories": [
                {"gene_category": "Membrane/wall", "count": 8},
                {"gene_category": "Unknown", "count": 4},
            ],
            "genes_per_metric_max": 8,
            "genes_per_metric_median": 7.0,
            "not_found_ids": [],
            "not_matched_ids": [],
            "not_found_metric_types": [],
            "not_matched_metric_types": [],
            "not_matched_organism": None,
            "excluded_derived_metrics": [],
            "warnings": [],
            "returned": 1,
            "offset": 0,
            "truncated": True,
            "results": [{
                "locus_tag": "PMM0097",
                "gene_name": None,
                "product": "Hypothetical protein",
                "gene_category": "Membrane/wall",
                "organism_name": "Prochlorococcus MED4",
                "derived_metric_id": (
                    "dm:predicted_subcellular_localization:med4"),
                "name": "MED4 PSORTb localization",
                "value_kind": "categorical",
                "rankable": False,
                "has_p_value": False,
                "value": "Outer Membrane",
            }],
        }

    @pytest.mark.asyncio
    async def test_returns_response_model(self, tool_fns, envelope_data):
        with patch(
            "multiomics_explorer.mcp_server.tools.api"
            ".genes_by_categorical_metric",
            return_value=envelope_data,
        ) as mock_api:
            ctx = AsyncMock()
            response = await tool_fns["genes_by_categorical_metric"](
                ctx,
                metric_types=["predicted_subcellular_localization"],
                categories=["Outer Membrane", "Periplasmic"])
        assert mock_api.called
        assert response.total_matching == 14
        assert response.total_derived_metrics == 2
        assert response.total_genes == 14
        assert response.returned == 1
        assert response.truncated is True
        assert len(response.by_organism) == 2
        # Envelope-level by_category uses the kind-specific freq class
        assert len(response.by_category) == 2
        assert response.by_category[0].category == "Outer Membrane"
        assert response.by_category[0].count == 8
        # by_metric carries nested by_category + dm_by_category + allowed
        assert len(response.by_metric) == 1
        bm = response.by_metric[0]
        assert bm.value_kind == "categorical"
        assert bm.count == 8
        assert len(bm.by_category) == 2
        assert bm.by_category[0].category == "Outer Membrane"
        assert "Extracellular" in bm.allowed_categories
        assert bm.dm_total_gene_count == 32
        assert len(bm.dm_by_category) == 5
        assert bm.dm_by_category[0].category == "Cytoplasmic"
        # Result row
        assert response.results[0].locus_tag == "PMM0097"
        assert response.results[0].value == "Outer Membrane"
        assert response.results[0].value_kind == "categorical"
        assert response.results[0].rankable is False
        assert response.results[0].has_p_value is False
        # Always-empty cross-tool envelope keys
        assert response.excluded_derived_metrics == []
        assert response.warnings == []

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, envelope_data):
        """summary=True → results=[] + populated summary envelope."""
        envelope_data["results"] = []
        envelope_data["returned"] = 0
        envelope_data["truncated"] = True
        with patch(
            "multiomics_explorer.mcp_server.tools.api"
            ".genes_by_categorical_metric",
            return_value=envelope_data,
        ):
            ctx = AsyncMock()
            response = await tool_fns["genes_by_categorical_metric"](
                ctx,
                metric_types=["predicted_subcellular_localization"],
                summary=True)
        assert response.results == []
        assert response.returned == 0
        assert response.truncated is True
        assert response.total_matching == 14
        assert len(response.by_metric) == 1

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, envelope_data):
        """All params are forwarded through to api.genes_by_categorical_metric."""
        with patch(
            "multiomics_explorer.mcp_server.tools.api"
            ".genes_by_categorical_metric",
            return_value=envelope_data,
        ) as mock_api:
            ctx = AsyncMock()
            await tool_fns["genes_by_categorical_metric"](
                ctx,
                metric_types=["predicted_subcellular_localization"],
                organism="MED4",
                locus_tags=["PMM0097"],
                experiment_ids=["exp:biller2014:med4_vesicle"],
                publication_dois=["10.1111/1462-2920.12187"],
                compartment="vesicle",
                treatment_type=["compartment"],
                background_factors=["axenic"],
                growth_phases=["exponential"],
                categories=["Outer Membrane", "Periplasmic"],
                summary=False,
                verbose=True,
                limit=10,
                offset=5,
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs["metric_types"] == [
            "predicted_subcellular_localization"]
        assert kwargs["derived_metric_ids"] is None
        assert kwargs["organism"] == "MED4"
        assert kwargs["locus_tags"] == ["PMM0097"]
        assert kwargs["experiment_ids"] == ["exp:biller2014:med4_vesicle"]
        assert kwargs["publication_dois"] == ["10.1111/1462-2920.12187"]
        assert kwargs["compartment"] == "vesicle"
        assert kwargs["treatment_type"] == ["compartment"]
        assert kwargs["background_factors"] == ["axenic"]
        assert kwargs["growth_phases"] == ["exponential"]
        assert kwargs["categories"] == ["Outer Membrane", "Periplasmic"]
        assert kwargs["summary"] is False
        assert kwargs["verbose"] is True
        assert kwargs["limit"] == 10
        assert kwargs["offset"] == 5

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, envelope_data):
        """Wrapper preserves api/'s truncated + offset bookkeeping."""
        envelope_data["returned"] = 5
        envelope_data["offset"] = 5
        envelope_data["truncated"] = True
        with patch(
            "multiomics_explorer.mcp_server.tools.api"
            ".genes_by_categorical_metric",
            return_value=envelope_data,
        ):
            ctx = AsyncMock()
            response = await tool_fns["genes_by_categorical_metric"](
                ctx,
                metric_types=["predicted_subcellular_localization"],
                offset=5, limit=5)
        assert response.offset == 5
        assert response.truncated is True
        assert response.total_matching == 14

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns):
        """When api/ raises ValueError (e.g. unknown category), wrapper
        raises ToolError."""
        with patch(
            "multiomics_explorer.mcp_server.tools.api"
            ".genes_by_categorical_metric",
            side_effect=ValueError(
                "categories includes unknown values: ['Foo']; allowed "
                "values across selected DMs: ['Cytoplasmic', "
                "'Outer Membrane', 'Periplasmic']"),
        ):
            ctx = AsyncMock()
            with pytest.raises(
                ToolError,
                match="categories includes unknown values",
            ):
                await tool_fns["genes_by_categorical_metric"](
                    ctx,
                    metric_types=["predicted_subcellular_localization"],
                    categories=["Foo"])

    @pytest.mark.asyncio
    async def test_default_limit_is_25(self, tool_fns, envelope_data):
        """MCP default limit is 25 (llm-review 2b.2), up from 5."""
        with patch(
            "multiomics_explorer.mcp_server.tools.api"
            ".genes_by_categorical_metric",
            return_value={**envelope_data, "results": [], "returned": 0},
        ) as mock_api:
            ctx = AsyncMock()
            await tool_fns["genes_by_categorical_metric"](
                ctx, metric_types=["predicted_subcellular_localization"])
        mock_api.assert_called_once()
        assert mock_api.call_args.kwargs["limit"] == 25


# ---------------------------------------------------------------------------
# list_metabolites — Phase 1 (Stage 1 RED)
# ---------------------------------------------------------------------------


_LM_SAMPLE_RESULT = {
    "metabolite_id": "kegg.compound:C00031",
    "name": "D-Glucose",
    "formula": "C6H12O6",
    "elements": ["C", "H", "O"],
    "mass": 180.156,
    "catalyst_gene_count": 320,
    "organism_count": 31,
    "transporter_count": 17,
    "transporter_gene_count": 3051,
    "evidence_sources": ["metabolism", "transport"],
    "chebi_id": "4167",
    "pathway_ids": ["kegg.pathway:ko00010"],
    "pathway_count": 1,
}

_LM_SAMPLE_API_RETURN = {
    "total_entries": 3025,
    "total_matching": 1,
    "top_organisms": [
        {"organism_name": "Prochlorococcus MED4", "count": 1},
    ],
    # Phase 2 Item 2: rename top_pathways → top_metabolite_pathways and
    # element keys pathway_id/pathway_name → metabolite_pathway_id/
    # metabolite_pathway_name.
    "top_metabolite_pathways": [
        {
            "metabolite_pathway_id": "kegg.pathway:ko01100",
            "metabolite_pathway_name": "Metabolic pathways",
            "count": 1,
        },
    ],
    "by_evidence_source": [
        {"evidence_source": "metabolism", "count": 1},
    ],
    "xref_coverage": {"with_chebi": 1, "with_hmdb": 0, "with_mnxm": 1},
    "mass_stats": {
        "mass_min": 180.156, "mass_median": 180.156, "mass_max": 180.156,
    },
    "score_max": None,
    "score_median": None,
    "returned": 1,
    "offset": 0,
    "truncated": False,
    "not_found": {
        "metabolite_ids": [], "organism_names": [], "pathway_ids": [],
    },
    "results": [_LM_SAMPLE_RESULT],
}


class TestListMetabolitesWrapper:
    """MCP-wrapper tests for list_metabolites."""

    _SAMPLE_RESULT = _LM_SAMPLE_RESULT
    _SAMPLE_API_RETURN = _LM_SAMPLE_API_RETURN

    @pytest.mark.asyncio
    async def test_returns_response_type(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["list_metabolites"](mock_ctx)
        assert result.total_entries == 3025
        assert result.total_matching == 1
        assert result.returned == 1
        assert result.truncated is False
        assert len(result.results) == 1

    @pytest.mark.asyncio
    async def test_compact_fields_present(self, tool_fns, mock_ctx):
        """Compact per-row fields surface on the Pydantic model."""
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["list_metabolites"](mock_ctx)
        r = result.results[0]
        assert r.metabolite_id == "kegg.compound:C00031"
        assert r.name == "D-Glucose"
        assert r.formula == "C6H12O6"
        assert r.elements == ["C", "H", "O"]
        assert r.catalyst_gene_count == 320
        assert r.organism_count == 31
        assert r.transporter_count == 17
        # substrate_depth migration: deepest-attachment transporter genes
        # (closes the transport-only trap loop: catalyst 0 / transporter > 0)
        assert r.transporter_gene_count == 3051
        assert r.evidence_sources == ["metabolism", "transport"]
        assert r.pathway_ids == ["kegg.pathway:ko00010"]
        assert r.pathway_count == 1

    @pytest.mark.asyncio
    async def test_verbose_fields_optional(self, tool_fns, mock_ctx):
        """Verbose-only fields default to None / are present when populated."""
        verbose_row = {
            **self._SAMPLE_RESULT,
            "inchikey": "WQZGKKKJIJFFOK-GASJEMHNSA-N",
            "smiles": "OC[C@H]1OC(O)[C@H](O)[C@@H](O)[C@@H]1O",
            "mnxm_id": "MNXM1364061",
            "hmdb_id": "HMDB0000122",
            "pathway_names": ["Glycolysis / Gluconeogenesis"],
        }
        api_return = {**self._SAMPLE_API_RETURN, "results": [verbose_row]}
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=api_return,
        ):
            result = await tool_fns["list_metabolites"](mock_ctx, verbose=True)
        r = result.results[0]
        assert r.inchikey == "WQZGKKKJIJFFOK-GASJEMHNSA-N"
        assert r.smiles == "OC[C@H]1OC(O)[C@H](O)[C@@H](O)[C@@H]1O"
        assert r.mnxm_id == "MNXM1364061"
        assert r.hmdb_id == "HMDB0000122"
        assert r.pathway_names == ["Glycolysis / Gluconeogenesis"]

    @pytest.mark.asyncio
    async def test_not_found_structure(self, tool_fns, mock_ctx):
        """not_found is a typed dict with all 3 buckets."""
        api_return = {
            **self._SAMPLE_API_RETURN,
            "not_found": {
                "metabolite_ids": ["kegg.compound:C99999"],
                "organism_names": ["Bogus organism"],
                "pathway_ids": ["kegg.pathway:bogus"],
            },
        }
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=api_return,
        ):
            result = await tool_fns["list_metabolites"](mock_ctx)
        assert result.not_found.metabolite_ids == ["kegg.compound:C99999"]
        assert result.not_found.organism_names == ["Bogus organism"]
        assert result.not_found.pathway_ids == ["kegg.pathway:bogus"]

    @pytest.mark.asyncio
    async def test_envelope_breakdowns_present(self, tool_fns, mock_ctx):
        """top_organisms, top_metabolite_pathways, by_evidence_source,
        xref_coverage, mass_stats are surfaced on the Pydantic envelope.

        Phase 2 Item 2: envelope key renamed from `top_pathways` to
        `top_metabolite_pathways`; per-element keys renamed from
        `pathway_id`/`pathway_name` to `metabolite_pathway_id`/
        `metabolite_pathway_name`.
        """
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["list_metabolites"](mock_ctx)
        assert len(result.top_organisms) == 1
        assert result.top_organisms[0].organism_name == "Prochlorococcus MED4"
        assert result.top_organisms[0].count == 1
        assert len(result.top_metabolite_pathways) == 1
        assert (
            result.top_metabolite_pathways[0].metabolite_pathway_id
            == "kegg.pathway:ko01100"
        )
        assert (
            result.top_metabolite_pathways[0].metabolite_pathway_name
            == "Metabolic pathways"
        )
        assert len(result.by_evidence_source) == 1
        assert result.by_evidence_source[0].evidence_source == "metabolism"
        assert result.xref_coverage.with_chebi == 1
        assert result.xref_coverage.with_hmdb == 0
        assert result.xref_coverage.with_mnxm == 1
        assert result.mass_stats.mass_min == 180.156
        assert result.mass_stats.mass_max == 180.156

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        """All filter params flow from MCP wrapper into api.list_metabolites.

        Phase 2 Item 1: `search` kwarg renamed to `search_text`.
        """
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["list_metabolites"](
                mock_ctx,
                search_text="glucose",
                metabolite_ids=["kegg.compound:C00031"],
                kegg_compound_ids=["C00031"],
                chebi_ids=["4167"],
                hmdb_ids=["HMDB0000122"],
                mnxm_ids=["MNXM1364061"],
                elements=["N"],
                min_mass=60.0,
                max_mass=1000.0,
                organism_names=["Prochlorococcus MED4"],
                pathway_ids=["kegg.pathway:ko00910"],
                evidence_sources=["transport"],
                summary=False,
                verbose=True,
                limit=10,
                offset=5,
            )
        mock_api.assert_called_once()
        kwargs = mock_api.call_args.kwargs
        assert kwargs["search_text"] == "glucose"
        assert kwargs["metabolite_ids"] == ["kegg.compound:C00031"]
        assert kwargs["kegg_compound_ids"] == ["C00031"]
        assert kwargs["chebi_ids"] == ["4167"]
        assert kwargs["hmdb_ids"] == ["HMDB0000122"]
        assert kwargs["mnxm_ids"] == ["MNXM1364061"]
        assert kwargs["elements"] == ["N"]
        assert kwargs["min_mass"] == 60.0
        assert kwargs["max_mass"] == 1000.0
        assert kwargs["organism_names"] == ["Prochlorococcus MED4"]
        assert kwargs["pathway_ids"] == ["kegg.pathway:ko00910"]
        assert kwargs["evidence_sources"] == ["transport"]
        assert kwargs["verbose"] is True
        assert kwargs["limit"] == 10
        assert kwargs["offset"] == 5

    @pytest.mark.asyncio
    async def test_validation_error_raises_tool_error(self, tool_fns, mock_ctx):
        """ValueError from api.list_metabolites becomes a ToolError.

        Phase 2 Item 1: `search` kwarg renamed to `search_text`.
        """
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            side_effect=ValueError("search must not be empty."),
        ):
            with pytest.raises(ToolError, match="search must not be empty"):
                await tool_fns["list_metabolites"](mock_ctx, search_text="")


# ---------------------------------------------------------------------------
# genes_by_metabolite — Phase 1 (Stage 1 RED)
# ---------------------------------------------------------------------------


_GBM_METAB_ROW = {
    "locus_tag": "PMM0944",
    "gene_name": "ureC",
    "product": "urease",
    "evidence_source": "metabolism",
    # TCDB cleanup: transport-arm fields explicit None on other arms
    "tcdb_route": None,
    "tcdb_calls": None,
    "tcdb_identity": None,
    "tcdb_direction": None,
    "attached_tcdb_id": None,
    "tcdb_substrate_system_count": None,
    # Sparse-stripped at api/ — surface as None by Pydantic default
    "reaction_id": "kegg.reaction:R00131",
    "reaction_name": "Urea + 2H2O => CO2 + 2NH3",
    "ec_numbers": ["3.5.1.5"],
    "mass_balance": "balanced",
    "metabolite_id": "kegg.compound:C00086",
    "metabolite_name": "Urea",
    "metabolite_formula": "CH4N2O",
    "metabolite_mass": 60.032,
    "metabolite_chebi_id": "16199",
}

_GBM_TRANS_ROW = {
    "locus_tag": "PMM0974",
    "gene_name": "urtE",
    "product": "ABC-type urea transporter",
    "evidence_source": "transport",
    # TCDB cleanup surface: direct-route row (gene -> tc_system, gate 'direct')
    "tcdb_route": "direct",
    "tcdb_calls": ["diamond_best_hit", "eggnog"],
    "tcdb_identity": 71.3,
    "tcdb_direction": "uptake",
    "attached_tcdb_id": "tcdb:3.A.1.4.5",
    "tcdb_substrate_system_count": None,
    "tcdb_family_id": "tcdb:3.A.1.4.5",
    "tcdb_family_name": "tcdb:3.A.1.4.5",
    "metabolite_id": "kegg.compound:C00086",
    "metabolite_name": "Urea",
    "metabolite_formula": "CH4N2O",
    "metabolite_mass": 60.032,
    "metabolite_chebi_id": "16199",
}

_GBM_SAMPLE_API_RETURN = {
    "total_matching": 23,
    "returned": 2,
    "offset": 0,
    "truncated": True,
    "warnings": [],
    "not_found": {
        "metabolite_ids": [],
        "organism": None,
        "metabolite_pathway_ids": [],
    },
    "not_matched": [],
    "by_metabolite": [
        {
            "metabolite_id": "kegg.compound:C00086",
            "name": "Urea",
            "formula": "CH4N2O",
            "rows": 23,
            "gene_count": 18,
            "reaction_count": 4,
            "transporter_count": 14,
            "metabolism_rows": 4,
            "tcdb_direct_rows": 19,
            "tcdb_family_rows": 0,
        },
    ],
    "by_evidence_source": [
        {"evidence_source": "metabolism", "count": 4},
        {"evidence_source": "transport", "count": 19},
    ],
    "by_tcdb_route": [
        {"tcdb_route": "direct", "count": 19},
    ],
    # Default call (walk off): what include_tcdb_family_substrates=True adds.
    "tcdb_family_substrates_not_shown": {"genes": 2, "metabolites": 1, "rows": 2},
    "tcdb_family_substrates_skipped": [
        {"locus_tag": "PMM0234", "tcdb_id": "tcdb:3.A.1",
         "tcdb_substrate_count": 551},
    ],
    "top_reactions": [
        {
            "reaction_id": "kegg.reaction:R00131",
            "name": "Urea + 2H2O => CO2 + 2NH3",
            "ec_numbers": ["3.5.1.5"],
            "gene_count": 4,
            "metabolite_count": 1,
        },
    ],
    "top_tcdb_families": [
        {
            "tcdb_family_id": "tcdb:3.A.1.4.5",
            "tcdb_family_name": "tcdb:3.A.1.4.5",
            "level_kind": "tc_system",
            "tcdb_route": "direct",
            "direction": "uptake",
            "gene_count": 5,
            "metabolite_count": 1,
        },
    ],
    "top_gene_categories": [
        {"category": "Transport", "gene_count": 14},
    ],
    "top_genes": [
        {
            "locus_tag": "PMM0974",
            "gene_name": "urtE",
            "reaction_count": 0,
            "transporter_count": 1,
            "metabolite_count": 1,
            "metabolism_rows": 0,
            "tcdb_direct_rows": 2,
            "tcdb_family_rows": 0,
            "tcdb_assignment_count": 1,
        },
    ],
    "gene_count_total": 18,
    "reaction_count_total": 4,
    "transporter_count_total": 14,
    "metabolite_count_total": 1,
    "results": [_GBM_METAB_ROW, _GBM_TRANS_ROW],
}


class TestGenesByMetaboliteWrapper:
    """MCP-wrapper tests for genes_by_metabolite."""

    _SAMPLE_API_RETURN = _GBM_SAMPLE_API_RETURN

    @pytest.mark.asyncio
    async def test_returns_response_type(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )
        assert result.total_matching == 23
        assert result.returned == 2
        assert result.truncated is True
        assert len(result.results) == 2

    @pytest.mark.asyncio
    async def test_compact_metabolism_row_fields(self, tool_fns, mock_ctx):
        """Metabolism row populates reaction_*, ec_numbers, mass_balance;
        per-arm-specific transport fields are None (sparse-strip behavior)."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )
        metab = next(
            r for r in result.results if r.evidence_source == "metabolism"
        )
        assert metab.locus_tag == "PMM0944"
        assert metab.gene_name == "ureC"
        assert metab.reaction_id == "kegg.reaction:R00131"
        assert metab.ec_numbers == ["3.5.1.5"]
        assert metab.mass_balance == "balanced"
        assert metab.metabolite_id == "kegg.compound:C00086"
        # Sparse: per-arm-specific fields on the OTHER arm are None
        assert metab.tcdb_family_id is None
        assert metab.tcdb_family_name is None
        # TCDB cleanup: the new transport-arm fields are None on metabolism rows
        for f in ("tcdb_route", "tcdb_calls", "tcdb_identity", "tcdb_direction",
                  "attached_tcdb_id", "tcdb_substrate_system_count"):
            assert getattr(metab, f) is None, f
        for retired in ("substrate_depth", "tcdb_evidence_score",
                        "transport_substrate_resolution", "transport_confidence"):
            assert not hasattr(metab, retired), retired

    @pytest.mark.asyncio
    async def test_compact_transport_row_fields(self, tool_fns, mock_ctx):
        """Transport row populates tcdb_* (direct route); metabolism
        per-arm-specific fields are None."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )
        trans = next(
            r for r in result.results if r.evidence_source == "transport"
        )
        assert trans.locus_tag == "PMM0974"
        assert trans.tcdb_family_id == "tcdb:3.A.1.4.5"
        # TCDB cleanup: direct-route row fields
        assert trans.tcdb_route == "direct"
        assert trans.tcdb_calls == ["diamond_best_hit", "eggnog"]
        assert trans.tcdb_identity == 71.3
        assert trans.tcdb_direction == "uptake"
        assert trans.attached_tcdb_id == trans.tcdb_family_id
        assert trans.tcdb_substrate_system_count is None
        assert not hasattr(trans, "substrate_depth")
        assert not hasattr(trans, "tcdb_evidence_score")
        # Sparse: metabolism-specific fields are None on transport rows
        assert trans.reaction_id is None
        assert trans.reaction_name is None
        assert trans.ec_numbers is None
        assert trans.mass_balance is None

    @pytest.mark.asyncio
    async def test_verbose_fields_optional(self, tool_fns, mock_ctx):
        """Verbose-only fields default to None / surface when populated."""
        verbose_metab = {
            **_GBM_METAB_ROW,
            "gene_category": "Amino acid metabolism",
            "metabolite_inchikey": "XSQUKJJJFZCRTK-UHFFFAOYSA-N",
            "metabolite_smiles": "NC(N)=O",
            "metabolite_mnxm_id": "MNXM731",
            "metabolite_hmdb_id": "HMDB0000294",
            "reaction_mnxr_id": "MNXR104471",
            "reaction_rhea_ids": ["20557"],
        }
        verbose_trans = {
            **_GBM_TRANS_ROW,
            "gene_category": "Transport",
            "metabolite_inchikey": "XSQUKJJJFZCRTK-UHFFFAOYSA-N",
            "metabolite_smiles": "NC(N)=O",
            "metabolite_mnxm_id": "MNXM731",
            "metabolite_hmdb_id": "HMDB0000294",
            "tcdb_level_kind": "tc_system",
            "tc_class_id": "tcdb:3",
        }
        api_return = {
            **self._SAMPLE_API_RETURN,
            "results": [verbose_metab, verbose_trans],
        }
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=api_return,
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
                verbose=True,
            )
        m = next(
            r for r in result.results if r.evidence_source == "metabolism"
        )
        t = next(
            r for r in result.results if r.evidence_source == "transport"
        )
        assert m.gene_category == "Amino acid metabolism"
        assert m.metabolite_inchikey == "XSQUKJJJFZCRTK-UHFFFAOYSA-N"
        assert m.metabolite_mnxm_id == "MNXM731"
        assert m.reaction_mnxr_id == "MNXR104471"
        assert m.reaction_rhea_ids == ["20557"]
        # Sparse: TCDB verbose fields stay None on metabolism row
        assert m.tcdb_level_kind is None
        assert m.tc_class_id is None

        assert t.gene_category == "Transport"
        assert t.tcdb_level_kind == "tc_system"
        assert t.tc_class_id == "tcdb:3"
        # Sparse: reaction verbose fields stay None on transport row
        assert t.reaction_mnxr_id is None
        assert t.reaction_rhea_ids is None

    @pytest.mark.asyncio
    async def test_compact_wire_dump_drops_verbose_only_keys(
            self, tool_fns, mock_ctx):
        """llm-review 2b.2 Task 5: GeneReactionMetaboliteTriplet is a
        SparseRow — the 9 verbose-only keys are genuinely ABSENT from
        model_dump() in compact mode (not merely null), since the api
        layer never puts them in the row dict when verbose=False."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )
        verbose_only = {
            "gene_category", "metabolite_inchikey", "metabolite_smiles",
            "metabolite_mnxm_id", "metabolite_hmdb_id", "reaction_mnxr_id",
            "reaction_rhea_ids", "tcdb_level_kind", "tc_class_id",
        }
        for row in result.results:
            dumped = row.model_dump()
            assert not (verbose_only & dumped.keys()), (
                f"compact row leaked verbose-only keys: "
                f"{verbose_only & dumped.keys()}"
            )

    @pytest.mark.asyncio
    async def test_not_found_structure(self, tool_fns, mock_ctx):
        """not_found is a typed dict with metabolite_ids / organism /
        metabolite_pathway_ids buckets."""
        api_return = {
            **self._SAMPLE_API_RETURN,
            "not_found": {
                "metabolite_ids": ["kegg.compound:C99999"],
                "organism": "Bogus organism",
                "metabolite_pathway_ids": ["kegg.pathway:bogus"],
            },
        }
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=api_return,
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )
        assert result.not_found.metabolite_ids == ["kegg.compound:C99999"]
        assert result.not_found.organism == "Bogus organism"
        assert (
            result.not_found.metabolite_pathway_ids == ["kegg.pathway:bogus"]
        )

    @pytest.mark.asyncio
    async def test_not_matched_top_level(self, tool_fns, mock_ctx):
        """not_matched is a top-level list[str] (distinct from not_found)."""
        api_return = {
            **self._SAMPLE_API_RETURN,
            "not_matched": ["kegg.compound:C00001"],
        }
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=api_return,
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )
        assert result.not_matched == ["kegg.compound:C00001"]

    @pytest.mark.asyncio
    async def test_envelope_breakdowns_present(self, tool_fns, mock_ctx):
        """All envelope rollups surface on the Pydantic envelope."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )
        assert len(result.by_metabolite) == 1
        assert result.by_metabolite[0].metabolite_id == "kegg.compound:C00086"
        assert result.by_metabolite[0].metabolism_rows == 4
        assert result.by_metabolite[0].tcdb_direct_rows == 19
        assert result.by_metabolite[0].tcdb_family_rows == 0
        for retired in ("transport_most_specific_rows", "transport_inherited_rows",
                        "transport_substrate_confirmed_rows"):
            assert not hasattr(result.by_metabolite[0], retired), retired

        assert len(result.by_evidence_source) == 2
        es_set = {e.evidence_source for e in result.by_evidence_source}
        assert es_set == {"metabolism", "transport"}

        assert [(e.tcdb_route, e.count) for e in result.by_tcdb_route] == [
            ("direct", 19)]
        assert not hasattr(result, "by_substrate_depth")
        hint = result.tcdb_family_substrates_not_shown
        assert (hint.genes, hint.metabolites, hint.rows) == (2, 1, 2)
        skipped = result.tcdb_family_substrates_skipped
        assert [(s.locus_tag, s.tcdb_id, s.tcdb_substrate_count)
                for s in skipped] == [("PMM0234", "tcdb:3.A.1", 551)]

        assert len(result.top_reactions) == 1
        assert result.top_reactions[0].reaction_id == "kegg.reaction:R00131"

        assert len(result.top_tcdb_families) == 1
        assert (
            result.top_tcdb_families[0].tcdb_family_id == "tcdb:3.A.1.4.5"
        )
        fam = result.top_tcdb_families[0]
        assert fam.level_kind == "tc_system"
        assert fam.tcdb_route == "direct"
        assert fam.direction == "uptake"
        assert not hasattr(fam, "substrate_depth")

        assert len(result.top_gene_categories) == 1
        assert result.top_gene_categories[0].category == "Transport"

        assert len(result.top_genes) == 1
        tg = result.top_genes[0]
        assert tg.locus_tag == "PMM0974"
        assert (tg.tcdb_direct_rows, tg.tcdb_family_rows) == (2, 0)
        assert tg.tcdb_assignment_count == 1
        for retired in ("transport_substrate_resolution",
                        "tcdb_evidence_score_max"):
            assert not hasattr(tg, retired), retired

    @pytest.mark.asyncio
    async def test_total_count_fields(self, tool_fns, mock_ctx):
        """gene_count_total / reaction_count_total / transporter_count_total /
        metabolite_count_total surface on the envelope."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )
        assert result.gene_count_total == 18
        assert result.reaction_count_total == 4
        assert result.transporter_count_total == 14
        assert result.metabolite_count_total == 1

    @pytest.mark.asyncio
    async def test_warnings_field_default_empty(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_warnings_field_carries_family_substrates_string(
        self, tool_fns, mock_ctx,
    ):
        api_return = {
            **self._SAMPLE_API_RETURN,
            "warnings": [
                "2 more genes reach these metabolites only through a family "
                "or subfamily call (e.g. phnC, phnD); pass "
                "include_tcdb_family_substrates=True"
            ],
        }
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=api_return,
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00088"],
                organism="Prochlorococcus MED4",
            )
        assert any("include_tcdb_family_substrates=True" in w
                   for w in result.warnings)

    # ---- TCDB cleanup surface: substrate_depth retired, family walk opt-in ----

    @pytest.mark.asyncio
    async def test_include_tcdb_family_substrates_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00009"],
                organism="Prochlorococcus MED4",
                include_tcdb_family_substrates=True,
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs["include_tcdb_family_substrates"] is True
        assert "substrate_depth" not in kwargs

    @pytest.mark.asyncio
    async def test_include_tcdb_family_substrates_defaults_false_on_the_call(
        self, tool_fns, mock_ctx,
    ):
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )
        assert mock_api.call_args.kwargs["include_tcdb_family_substrates"] is False

    @pytest.mark.asyncio
    @pytest.mark.parametrize("retired", ["substrate_depth", "transport_confidence"])
    async def test_retired_kwargs_rejected(self, tool_fns, mock_ctx, retired):
        """No alias: the retired params are gone from the wrapper signature."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=self._SAMPLE_API_RETURN,
        ):
            with pytest.raises(TypeError):
                await tool_fns["genes_by_metabolite"](
                    mock_ctx,
                    metabolite_ids=["kegg.compound:C00086"],
                    organism="Prochlorococcus MED4",
                    **{retired: ["most_specific"]},
                )

    def test_signature_params(self, tool_fns):
        import inspect
        sig = inspect.signature(tool_fns["genes_by_metabolite"])
        assert "substrate_depth" not in sig.parameters
        assert "transport_confidence" not in sig.parameters
        assert sig.parameters["include_tcdb_family_substrates"].default is False

    @pytest.mark.asyncio
    async def test_walk_on_envelope_hint_is_null(self, tool_fns, mock_ctx):
        """With the walk on, family rows are in `results`, so the hint is
        None; family rows validate as `tcdb_route='family'` rows."""
        family_row = {
            **_GBM_TRANS_ROW,
            "locus_tag": "PMM0673", "gene_name": "phnD",
            "metabolite_id": "kegg.compound:C00009",
            "metabolite_name": "Orthophosphate",
            "tcdb_route": "family",
            "tcdb_family_id": "tcdb:3.A.1.9",
            "tcdb_family_name": "The Phosphonate Uptake Transporter (PhnCDE) Family",
            "attached_tcdb_id": "tcdb:3.A.1.9",
            "tcdb_substrate_system_count": 5,
            "tcdb_calls": ["diamond_best_hit", "diamond_tier", "eggnog"],
            "tcdb_identity": None,
        }
        ret = {
            **self._SAMPLE_API_RETURN,
            "by_tcdb_route": [{"tcdb_route": "direct", "count": 19},
                              {"tcdb_route": "family", "count": 1}],
            "tcdb_family_substrates_not_shown": None,
            "results": [family_row],
        }
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=ret,
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx, metabolite_ids=["kegg.compound:C00009"],
                organism="Prochlorococcus MED4",
                include_tcdb_family_substrates=True,
            )
        assert result.tcdb_family_substrates_not_shown is None
        assert [b.tcdb_route for b in result.by_tcdb_route] == ["direct", "family"]
        row = result.results[0]
        assert row.evidence_source == "transport"
        assert row.tcdb_route == "family"
        assert row.tcdb_family_id == row.attached_tcdb_id == "tcdb:3.A.1.9"
        assert row.tcdb_substrate_system_count == 5
        assert row.tcdb_identity is None

    def test_row_model_fields(self):
        """GeneReactionMetaboliteTriplet: substrate_depth / tcdb_evidence_score
        / transport_substrate_resolution gone; the six TCDB-cleanup fields
        present, defaulting to None (metabolism rows)."""
        from multiomics_explorer.mcp_server.tools import (
            GeneReactionMetaboliteTriplet,
        )
        fields = GeneReactionMetaboliteTriplet.model_fields
        for retired in ("transport_confidence", "substrate_depth",
                        "tcdb_evidence_score", "transport_substrate_resolution"):
            assert retired not in fields, retired
        for new in ("tcdb_route", "tcdb_calls", "tcdb_identity",
                    "tcdb_direction", "attached_tcdb_id",
                    "tcdb_substrate_system_count"):
            assert new in fields, new
            assert fields[new].default is None, new
            assert fields[new].description, new
        row = GeneReactionMetaboliteTriplet(
            locus_tag="PMM0001", evidence_source="metabolism",
            metabolite_id="kegg.compound:C00086", metabolite_name="Urea",
            tcdb_route=None, tcdb_identity=None,
        )
        assert "tcdb_route" in row.model_dump()
        assert row.model_dump()["tcdb_route"] is None

    @pytest.mark.parametrize("route", ["direct", "family"])
    def test_tcdb_route_literal_accepts(self, route):
        from multiomics_explorer.mcp_server.tools import (
            GeneReactionMetaboliteTriplet,
        )
        row = GeneReactionMetaboliteTriplet(
            locus_tag="PMM0001", evidence_source="transport",
            metabolite_id="kegg.compound:C00086", metabolite_name="Urea",
            tcdb_route=route,
        )
        assert row.tcdb_route == route

    @pytest.mark.parametrize("bad", ["most_specific", "inherited", "bogus"])
    def test_tcdb_route_literal_rejects(self, bad):
        from pydantic import ValidationError
        from multiomics_explorer.mcp_server.tools import (
            GeneReactionMetaboliteTriplet,
        )
        with pytest.raises(ValidationError):
            GeneReactionMetaboliteTriplet(
                locus_tag="PMM0001", evidence_source="transport",
                metabolite_id="kegg.compound:C00086", metabolite_name="Urea",
                tcdb_route=bad,
            )

    def test_gbm_envelope_models(self):
        """GbmByTcdbRoute replaces GbmBySubstrateDepth; GbmByMetabolite /
        GbmTopGene carry tcdb_direct_rows / tcdb_family_rows; GbmTopGene
        carries tcdb_assignment_count and drops the resolution / score;
        GbmTopTcdbFamily carries tcdb_route + direction."""
        import multiomics_explorer.mcp_server.tools as tools_mod
        assert not hasattr(tools_mod, "GbmByTransportConfidence")
        assert not hasattr(tools_mod, "GbmBySubstrateDepth")
        assert set(tools_mod.GbmByTcdbRoute.model_fields) == {"tcdb_route", "count"}
        resp = tools_mod.GenesByMetaboliteResponse.model_fields
        for f in ("by_tcdb_route", "tcdb_family_substrates_not_shown",
                  "tcdb_family_substrates_skipped"):
            assert f in resp, f
        assert "by_substrate_depth" not in resp
        for model in (tools_mod.GbmByMetabolite, tools_mod.GbmTopGene):
            f = model.model_fields
            assert "tcdb_direct_rows" in f and "tcdb_family_rows" in f
            assert "transport_most_specific_rows" not in f
            assert "transport_inherited_rows" not in f
        tg = tools_mod.GbmTopGene.model_fields
        assert "tcdb_assignment_count" in tg
        assert "transport_substrate_resolution" not in tg
        assert "tcdb_evidence_score_max" not in tg
        tf = tools_mod.GbmTopTcdbFamily.model_fields
        assert "tcdb_route" in tf and "direction" in tf
        assert "substrate_depth" not in tf

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        """All filter params flow from MCP wrapper into api.genes_by_metabolite."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
                ec_numbers=["6.3.1.2"],
                metabolite_pathway_ids=["kegg.pathway:ko00910"],
                mass_balance="balanced",
                gene_categories=["Transport"],
                include_tcdb_family_substrates=True,
                evidence_sources=["transport"],
                summary=False,
                verbose=True,
                limit=10,
                offset=5,
            )
        mock_api.assert_called_once()
        kwargs = mock_api.call_args.kwargs
        assert kwargs["metabolite_ids"] == ["kegg.compound:C00086"]
        assert kwargs["organism"] == "Prochlorococcus MED4"
        assert kwargs["ec_numbers"] == ["6.3.1.2"]
        assert (
            kwargs["metabolite_pathway_ids"] == ["kegg.pathway:ko00910"]
        )
        assert kwargs["mass_balance"] == "balanced"
        assert kwargs["gene_categories"] == ["Transport"]
        assert kwargs["include_tcdb_family_substrates"] is True
        assert "substrate_depth" not in kwargs
        assert kwargs["evidence_sources"] == ["transport"]
        assert kwargs["verbose"] is True
        assert kwargs["limit"] == 10
        assert kwargs["offset"] == 5

    @pytest.mark.asyncio
    async def test_validation_error_raises_tool_error(
        self, tool_fns, mock_ctx,
    ):
        """ValueError from api.genes_by_metabolite becomes a ToolError."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            side_effect=ValueError(
                "evidence_sources contains invalid value(s)"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["genes_by_metabolite"](
                    mock_ctx,
                    metabolite_ids=["kegg.compound:C00086"],
                    organism="Prochlorococcus MED4",
                    evidence_sources=["bogus"],
                )

    def test_in_expected_tools(self):
        assert "genes_by_metabolite" in EXPECTED_TOOLS

    # ---- Phase 3 Item 6.1 — None-padding lock-in on the wrapper path ----

    @pytest.mark.asyncio
    async def test_envelope_serializes_none_cross_arm_fields(
        self, tool_fns, mock_ctx,
    ):
        """After Item 6.1: model_dump() of the response must NOT strip
        None values from cross-arm fields. Default Pydantic v2 behavior
        preserves None on Optional fields — verify no `exclude_none=True`
        is added on the wrapper response path.

        This test exists to LOCK the behavior — it should pass green
        today (Pydantic v2 default) and catch a future regression where
        someone might accidentally add exclude_none=True on the response
        path.
        """
        # Construct a synthetic raw API response with one metabolism +
        # one transport row, with cross-arm fields explicitly None
        # (mirroring the post-Item-6.1 api/-layer output).
        raw = {
            "total_matching": 2,
            "returned": 2,
            "offset": 0,
            "truncated": False,
            "warnings": [],
            "not_found": {
                "metabolite_ids": [],
                "organism": None,
                "metabolite_pathway_ids": [],
            },
            "not_matched": [],
            "by_metabolite": [],
            "by_evidence_source": [],
            "by_tcdb_route": [],
            "tcdb_family_substrates_not_shown": {"genes": 0, "metabolites": 0, "rows": 0},
            "tcdb_family_substrates_skipped": [],
            "top_reactions": [],
            "top_tcdb_families": [],
            "top_gene_categories": [],
            "top_genes": [],
            "gene_count_total": 1,
            "reaction_count_total": 1,
            "transporter_count_total": 1,
            "metabolite_count_total": 1,
            "results": [
                {
                    "locus_tag": "PMM0001",
                    "evidence_source": "metabolism",
                    "tcdb_route": None,      # None preserved
                    "tcdb_identity": None,   # None preserved
                    "reaction_id": "kegg.reaction:R00131",
                    "reaction_name": "test reaction",
                    "ec_numbers": ["3.5.1.5"],
                    "mass_balance": "balanced",
                    "tcdb_family_id": None,           # None preserved
                    "tcdb_family_name": None,          # None preserved
                    "metabolite_id": "kegg.compound:C00086",
                    "metabolite_name": "Urea",
                },
                {
                    "locus_tag": "PMM0392",
                    "evidence_source": "transport",
                    "tcdb_route": "direct",
                    "tcdb_identity": 45.0,
                    "reaction_id": None,                # None preserved
                    "reaction_name": None,               # None preserved
                    "ec_numbers": None,                   # None preserved
                    "mass_balance": None,                  # None preserved
                    "tcdb_family_id": "tcdb:3.A.1.4.5",
                    "tcdb_family_name": "urea porter",
                    "metabolite_id": "kegg.compound:C00086",
                    "metabolite_name": "Urea",
                },
            ],
        }

        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=raw,
        ):
            response = await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )

        dumped = response.model_dump()

        metab_row = next(
            r for r in dumped["results"] if r["evidence_source"] == "metabolism"
        )
        transp_row = next(
            r for r in dumped["results"] if r["evidence_source"] == "transport"
        )

        # Cross-arm None values must be present, not stripped
        assert "tcdb_route" in metab_row
        assert metab_row["tcdb_route"] is None
        assert "tcdb_identity" in metab_row
        assert metab_row["tcdb_identity"] is None
        assert "substrate_depth" not in metab_row
        assert "transport_confidence" not in metab_row
        assert "tcdb_family_id" in metab_row
        assert metab_row["tcdb_family_id"] is None
        assert "tcdb_family_name" in metab_row
        assert metab_row["tcdb_family_name"] is None

        assert "reaction_id" in transp_row
        assert transp_row["reaction_id"] is None
        assert "reaction_name" in transp_row
        assert transp_row["reaction_name"] is None
        assert "ec_numbers" in transp_row
        assert transp_row["ec_numbers"] is None
        assert "mass_balance" in transp_row
        assert transp_row["mass_balance"] is None


# ---------------------------------------------------------------------------
# metabolites_by_gene (MBG) — Tool 3 of chemistry slice 1
#
# Mirrors TestGenesByMetaboliteWrapper. Anchor flips from metabolite_ids
# → locus_tags + organism. Reuses GeneReactionMetaboliteTriplet verbatim.
# Adds two new envelope rollups (top_pathways, by_element) plus by_gene
# (gene-anchored mirror of GBM's by_metabolite).
#
# Spec: docs/tool-specs/metabolites_by_gene.md
# ---------------------------------------------------------------------------


_MBG_METAB_ROW = {
    "locus_tag": "PMM0963",
    "gene_name": "ureA",
    "product": "urease gamma subunit",
    "evidence_source": "metabolism",
    # TCDB cleanup: transport-arm fields explicit None on other arms
    "tcdb_route": None,
    "tcdb_calls": None,
    "tcdb_identity": None,
    "tcdb_direction": None,
    "attached_tcdb_id": None,
    "tcdb_substrate_system_count": None,
    "reaction_id": "kegg.reaction:R00131",
    "reaction_name": "Urea + 2H2O => CO2 + 2NH3",
    "ec_numbers": ["3.5.1.5"],
    "mass_balance": "balanced",
    "metabolite_id": "kegg.compound:C00086",
    "metabolite_name": "Urea",
    "metabolite_formula": "CH4N2O",
    "metabolite_mass": 60.032,
    "metabolite_chebi_id": "16199",
}

_MBG_TRANS_ROW = {
    "locus_tag": "PMM0974",
    "gene_name": "urtE",
    "product": "ABC-type urea transporter",
    "evidence_source": "transport",
    # TCDB cleanup surface: direct-route row (gene -> tc_system, gate 'direct')
    "tcdb_route": "direct",
    "tcdb_calls": ["diamond_best_hit", "eggnog"],
    "tcdb_identity": 71.3,
    "tcdb_direction": "uptake",
    "attached_tcdb_id": "tcdb:3.A.1.4.5",
    "tcdb_substrate_system_count": None,
    "tcdb_family_id": "tcdb:3.A.1.4.5",
    "tcdb_family_name": "tcdb:3.A.1.4.5",
    "metabolite_id": "kegg.compound:C00086",
    "metabolite_name": "Urea",
    "metabolite_formula": "CH4N2O",
    "metabolite_mass": 60.032,
    "metabolite_chebi_id": "16199",
}

_MBG_SAMPLE_API_RETURN = {
    "total_matching": 15,
    "returned": 2,
    "offset": 0,
    "truncated": True,
    "warnings": [],
    "not_found": {
        "locus_tags": [],
        "organism": None,
        "metabolite_ids": [],
        "metabolite_pathway_ids": [],
        "metabolite_elements": [],
    },
    "not_matched": [],
    "by_gene": [
        {
            "locus_tag": "PMM0963",
            "gene_name": "ureA",
            "product": "urease gamma subunit",
            "rows": 5,
            "metabolite_count": 4,
            "reaction_count": 1,
            "transporter_count": 1,
            "metabolism_rows": 4,
            "tcdb_direct_rows": 1,
            "tcdb_family_rows": 0,
            "tcdb_assignment_count": 1,
        },
    ],
    "by_evidence_source": [
        {"evidence_source": "metabolism", "count": 12},
        {"evidence_source": "transport", "count": 3},
    ],
    "by_tcdb_route": [
        {"tcdb_route": "direct", "count": 3},
    ],
    "tcdb_family_substrates_not_shown": {"genes": 1, "metabolites": 2, "rows": 2},
    "tcdb_family_substrates_skipped": [],
    "by_element": [
        {"element": "H", "metabolite_count": 3},
        {"element": "O", "metabolite_count": 3},
        {"element": "C", "metabolite_count": 2},
        {"element": "N", "metabolite_count": 2},
    ],
    "top_metabolites": [
        {
            "metabolite_id": "kegg.compound:C00086",
            "name": "Urea",
            "formula": "CH4N2O",
            "gene_count": 3,
            "reaction_count": 1,
            "transporter_count": 1,
            "metabolism_rows": 12,
            "tcdb_direct_rows": 3,
            "tcdb_family_rows": 0,
        },
    ],
    "top_reactions": [
        {
            "reaction_id": "kegg.reaction:R00131",
            "name": "Urea + 2H2O => CO2 + 2NH3",
            "ec_numbers": ["3.5.1.5"],
            "gene_count": 3,
            "metabolite_count": 4,
        },
    ],
    "top_tcdb_families": [
        {
            "tcdb_family_id": "tcdb:3.A.1.4.5",
            "tcdb_family_name": "tcdb:3.A.1.4.5",
            "level_kind": "tc_system",
            "tcdb_route": "direct",
            "direction": "uptake",
            "gene_count": 1,
            "metabolite_count": 1,
        },
    ],
    "top_gene_categories": [
        {"category": "Amino acid metabolism", "gene_count": 3},
    ],
    # Phase 2 Item 2: rename top_pathways → top_metabolite_pathways and
    # element keys pathway_id/pathway_name → metabolite_pathway_id/
    # metabolite_pathway_name. Other element keys unchanged.
    "top_metabolite_pathways": [
        {
            "metabolite_pathway_id": "kegg.pathway:ko00910",
            "metabolite_pathway_name": "Nitrogen metabolism",
            "gene_count": 3,
            "pathway_reaction_count": 23,
            "pathway_metabolite_count": 35,
        },
    ],
    "gene_count_total": 3,
    "reaction_count_total": 1,
    "transporter_count_total": 3,
    "metabolite_count_total": 4,
    "results": [_MBG_METAB_ROW, _MBG_TRANS_ROW],
}


class TestMetabolitesByGeneWrapper:
    """MCP-wrapper tests for metabolites_by_gene."""

    _SAMPLE_API_RETURN = _MBG_SAMPLE_API_RETURN

    @pytest.mark.asyncio
    async def test_returns_response_type(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963", "PMM0964", "PMM0965"],
                organism="Prochlorococcus MED4",
            )
        assert result.total_matching == 15
        assert result.returned == 2
        assert result.truncated is True
        assert len(result.results) == 2

    @pytest.mark.asyncio
    async def test_compact_metabolism_row_fields(self, tool_fns, mock_ctx):
        """Metabolism row populates reaction_*, ec_numbers, mass_balance;
        per-arm-specific transport fields are None (sparse-strip)."""
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963", "PMM0964", "PMM0965"],
                organism="Prochlorococcus MED4",
            )
        metab = next(
            r for r in result.results if r.evidence_source == "metabolism"
        )
        assert metab.locus_tag == "PMM0963"
        assert metab.gene_name == "ureA"
        assert metab.reaction_id == "kegg.reaction:R00131"
        assert metab.ec_numbers == ["3.5.1.5"]
        assert metab.mass_balance == "balanced"
        assert metab.metabolite_id == "kegg.compound:C00086"
        # Sparse: per-arm-specific transport fields are None
        assert metab.tcdb_family_id is None
        assert metab.tcdb_family_name is None
        # TCDB cleanup: the new transport-arm fields are None on metabolism rows
        for f in ("tcdb_route", "tcdb_calls", "tcdb_identity", "tcdb_direction",
                  "attached_tcdb_id", "tcdb_substrate_system_count"):
            assert getattr(metab, f) is None, f
        for retired in ("substrate_depth", "tcdb_evidence_score",
                        "transport_substrate_resolution", "transport_confidence"):
            assert not hasattr(metab, retired), retired

    @pytest.mark.asyncio
    async def test_compact_transport_row_fields(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963", "PMM0964", "PMM0965"],
                organism="Prochlorococcus MED4",
            )
        trans = next(
            r for r in result.results if r.evidence_source == "transport"
        )
        assert trans.locus_tag == "PMM0974"
        assert trans.tcdb_family_id == "tcdb:3.A.1.4.5"
        # TCDB cleanup: direct-route row fields
        assert trans.tcdb_route == "direct"
        assert trans.tcdb_calls == ["diamond_best_hit", "eggnog"]
        assert trans.tcdb_identity == 71.3
        assert trans.tcdb_direction == "uptake"
        assert trans.attached_tcdb_id == trans.tcdb_family_id
        assert trans.tcdb_substrate_system_count is None
        assert not hasattr(trans, "substrate_depth")
        assert not hasattr(trans, "tcdb_evidence_score")
        # Sparse: metabolism-specific fields are None on transport rows
        assert trans.reaction_id is None
        assert trans.reaction_name is None
        assert trans.ec_numbers is None
        assert trans.mass_balance is None

    @pytest.mark.asyncio
    async def test_verbose_fields_optional(self, tool_fns, mock_ctx):
        verbose_metab = {
            **_MBG_METAB_ROW,
            "gene_category": "Amino acid metabolism",
            "metabolite_inchikey": "XSQUKJJJFZCRTK-UHFFFAOYSA-N",
            "metabolite_smiles": "NC(N)=O",
            "metabolite_mnxm_id": "MNXM731",
            "metabolite_hmdb_id": "HMDB0000294",
            "reaction_mnxr_id": "MNXR104471",
            "reaction_rhea_ids": ["20557"],
        }
        verbose_trans = {
            **_MBG_TRANS_ROW,
            "gene_category": "Transport",
            "metabolite_inchikey": "XSQUKJJJFZCRTK-UHFFFAOYSA-N",
            "metabolite_smiles": "NC(N)=O",
            "metabolite_mnxm_id": "MNXM731",
            "metabolite_hmdb_id": "HMDB0000294",
            "tcdb_level_kind": "tc_system",
            "tc_class_id": "tcdb:3",
        }
        api_return = {
            **self._SAMPLE_API_RETURN,
            "results": [verbose_metab, verbose_trans],
        }
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=api_return,
        ):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963", "PMM0964", "PMM0965"],
                organism="Prochlorococcus MED4",
                verbose=True,
            )
        m = next(
            r for r in result.results if r.evidence_source == "metabolism"
        )
        t = next(
            r for r in result.results if r.evidence_source == "transport"
        )
        assert m.gene_category == "Amino acid metabolism"
        assert m.metabolite_inchikey == "XSQUKJJJFZCRTK-UHFFFAOYSA-N"
        assert m.reaction_mnxr_id == "MNXR104471"
        # Sparse: TCDB verbose fields stay None on metabolism row
        assert m.tcdb_level_kind is None
        assert m.tc_class_id is None

        assert t.gene_category == "Transport"
        assert t.tcdb_level_kind == "tc_system"
        assert t.tc_class_id == "tcdb:3"
        # Sparse: reaction verbose fields stay None on transport row
        assert t.reaction_mnxr_id is None
        assert t.reaction_rhea_ids is None

    @pytest.mark.asyncio
    async def test_compact_wire_dump_drops_verbose_only_keys(
            self, tool_fns, mock_ctx):
        """llm-review 2b.2 Task 5: same SparseRow-backed shared row class
        as genes_by_metabolite — verbose-only keys are absent in compact
        mode's model_dump(), not merely null."""
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963", "PMM0964", "PMM0965"],
                organism="Prochlorococcus MED4",
            )
        verbose_only = {
            "gene_category", "metabolite_inchikey", "metabolite_smiles",
            "metabolite_mnxm_id", "metabolite_hmdb_id", "reaction_mnxr_id",
            "reaction_rhea_ids", "tcdb_level_kind", "tc_class_id",
        }
        for row in result.results:
            dumped = row.model_dump()
            assert not (verbose_only & dumped.keys()), (
                f"compact row leaked verbose-only keys: "
                f"{verbose_only & dumped.keys()}"
            )

    @pytest.mark.asyncio
    async def test_not_found_structure(self, tool_fns, mock_ctx):
        """not_found is a typed dict with locus_tags / organism /
        metabolite_ids / metabolite_pathway_ids / metabolite_elements buckets."""
        api_return = {
            **self._SAMPLE_API_RETURN,
            "not_found": {
                "locus_tags": ["PMM9999"],
                "organism": "Bogus organism",
                "metabolite_ids": ["kegg.compound:C99999"],
                "metabolite_pathway_ids": ["kegg.pathway:bogus"],
                "metabolite_elements": ["Nx"],
            },
        }
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=api_return,
        ):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963"],
                organism="Prochlorococcus MED4",
            )
        assert result.not_found.locus_tags == ["PMM9999"]
        assert result.not_found.organism == "Bogus organism"
        assert result.not_found.metabolite_ids == ["kegg.compound:C99999"]
        assert (
            result.not_found.metabolite_pathway_ids
            == ["kegg.pathway:bogus"]
        )
        assert result.not_found.metabolite_elements == ["Nx"]

    @pytest.mark.asyncio
    async def test_not_matched_top_level(self, tool_fns, mock_ctx):
        """not_matched is a top-level list[str] (locus_tags that resolve in
        organism but have zero chemistry edges)."""
        api_return = {
            **self._SAMPLE_API_RETURN,
            "not_matched": ["PMM0005"],
        }
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=api_return,
        ):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963", "PMM0005"],
                organism="Prochlorococcus MED4",
            )
        assert result.not_matched == ["PMM0005"]

    @pytest.mark.asyncio
    async def test_envelope_breakdowns_present(self, tool_fns, mock_ctx):
        """All envelope rollups surface on the Pydantic envelope, including
        the new MBG-specific by_element + top_pathways."""
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963", "PMM0964", "PMM0965"],
                organism="Prochlorococcus MED4",
            )
        # by_gene — input-bounded gene rollup
        assert len(result.by_gene) == 1
        assert result.by_gene[0].locus_tag == "PMM0963"
        bg = result.by_gene[0]
        assert bg.metabolism_rows == 4
        assert (bg.tcdb_direct_rows, bg.tcdb_family_rows) == (1, 0)
        assert bg.tcdb_assignment_count == 1
        for retired in ("transport_most_specific_rows", "transport_inherited_rows",
                        "transport_substrate_resolution", "tcdb_evidence_score_max"):
            assert not hasattr(bg, retired), retired

        assert len(result.by_evidence_source) == 2
        es_set = {e.evidence_source for e in result.by_evidence_source}
        assert es_set == {"metabolism", "transport"}

        assert [(e.tcdb_route, e.count) for e in result.by_tcdb_route] == [
            ("direct", 3)]
        assert not hasattr(result, "by_substrate_depth")
        hint = result.tcdb_family_substrates_not_shown
        assert (hint.genes, hint.metabolites, hint.rows) == (1, 2, 2)
        assert result.tcdb_family_substrates_skipped == []

        # NEW MBG: by_element rollup
        assert len(result.by_element) == 4
        elements = {b.element for b in result.by_element}
        assert elements == {"H", "O", "C", "N"}

        # top_metabolites — data-driven top-10
        assert len(result.top_metabolites) == 1
        assert (
            result.top_metabolites[0].metabolite_id
            == "kegg.compound:C00086"
        )
        assert result.top_metabolites[0].gene_count == 3
        assert result.top_metabolites[0].tcdb_direct_rows == 3
        assert result.top_metabolites[0].tcdb_family_rows == 0

        assert len(result.top_reactions) == 1
        assert result.top_reactions[0].reaction_id == "kegg.reaction:R00131"

        assert len(result.top_tcdb_families) == 1
        assert (
            result.top_tcdb_families[0].tcdb_family_id == "tcdb:3.A.1.4.5"
        )
        fam = result.top_tcdb_families[0]
        assert fam.level_kind == "tc_system"
        assert fam.tcdb_route == "direct"
        assert fam.direction == "uptake"
        assert not hasattr(fam, "substrate_depth")

        assert len(result.top_gene_categories) == 1
        assert result.top_gene_categories[0].category == "Amino acid metabolism"

        # NEW MBG: top_metabolite_pathways rollup (Phase 2 Item 2: renamed
        # from top_pathways; per-element keys also renamed).
        assert len(result.top_metabolite_pathways) == 1
        p = result.top_metabolite_pathways[0]
        assert p.metabolite_pathway_id == "kegg.pathway:ko00910"
        assert p.metabolite_pathway_name == "Nitrogen metabolism"
        assert p.gene_count == 3
        assert p.pathway_reaction_count == 23
        assert p.pathway_metabolite_count == 35

    @pytest.mark.asyncio
    async def test_total_count_fields(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963", "PMM0964", "PMM0965"],
                organism="Prochlorococcus MED4",
            )
        assert result.gene_count_total == 3
        assert result.reaction_count_total == 1
        assert result.transporter_count_total == 3
        assert result.metabolite_count_total == 4

    @pytest.mark.asyncio
    async def test_warnings_field_default_empty(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963", "PMM0964", "PMM0965"],
                organism="Prochlorococcus MED4",
            )
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_warnings_field_carries_family_substrates_string(
        self, tool_fns, mock_ctx,
    ):
        api_return = {
            **self._SAMPLE_API_RETURN,
            "warnings": [
                "PMM0913: transport arm empty (no direct TCDB system); "
                "pass include_tcdb_family_substrates=True to see its "
                "family's substrates."
            ],
        }
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=api_return,
        ):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0913"],
                organism="Prochlorococcus MED4",
            )
        assert any("include_tcdb_family_substrates=True" in w
                   for w in result.warnings)

    # ---- TCDB cleanup surface: substrate_depth retired, family walk opt-in ----

    @pytest.mark.asyncio
    async def test_include_tcdb_family_substrates_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0710"],
                organism="Prochlorococcus MED4",
                include_tcdb_family_substrates=True,
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs["include_tcdb_family_substrates"] is True
        assert "substrate_depth" not in kwargs

    @pytest.mark.asyncio
    async def test_include_tcdb_family_substrates_defaults_false_on_the_call(
        self, tool_fns, mock_ctx,
    ):
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963"],
                organism="Prochlorococcus MED4",
            )
        assert mock_api.call_args.kwargs["include_tcdb_family_substrates"] is False

    @pytest.mark.asyncio
    @pytest.mark.parametrize("retired", ["substrate_depth", "transport_confidence"])
    async def test_retired_kwargs_rejected(self, tool_fns, mock_ctx, retired):
        """No alias: the retired params are gone from the wrapper signature."""
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ):
            with pytest.raises(TypeError):
                await tool_fns["metabolites_by_gene"](
                    mock_ctx,
                    locus_tags=["PMM0963"],
                    organism="Prochlorococcus MED4",
                    **{retired: ["most_specific"]},
                )

    def test_signature_params(self, tool_fns):
        import inspect
        sig = inspect.signature(tool_fns["metabolites_by_gene"])
        assert "substrate_depth" not in sig.parameters
        assert "transport_confidence" not in sig.parameters
        assert sig.parameters["include_tcdb_family_substrates"].default is False

    @pytest.mark.asyncio
    async def test_walk_on_envelope_hint_is_null(self, tool_fns, mock_ctx):
        """With the walk on, family rows are in `results`, so the hint is
        None; family rows validate as `tcdb_route='family'` rows."""
        family_row = {
            **_MBG_TRANS_ROW,
            "locus_tag": "PMM0673", "gene_name": "phnD",
            "metabolite_id": "kegg.compound:C00009",
            "metabolite_name": "Orthophosphate",
            "tcdb_route": "family",
            "tcdb_family_id": "tcdb:3.A.1.9",
            "tcdb_family_name": "The Phosphonate Uptake Transporter (PhnCDE) Family",
            "attached_tcdb_id": "tcdb:3.A.1.9",
            "tcdb_substrate_system_count": 5,
            "tcdb_calls": ["diamond_best_hit", "diamond_tier", "eggnog"],
            "tcdb_identity": None,
        }
        ret = {
            **self._SAMPLE_API_RETURN,
            "by_tcdb_route": [{"tcdb_route": "direct", "count": 19},
                              {"tcdb_route": "family", "count": 1}],
            "tcdb_family_substrates_not_shown": None,
            "results": [family_row],
        }
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=ret,
        ):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx, locus_tags=["PMM0673"],
                organism="Prochlorococcus MED4",
                include_tcdb_family_substrates=True,
            )
        assert result.tcdb_family_substrates_not_shown is None
        assert [b.tcdb_route for b in result.by_tcdb_route] == ["direct", "family"]
        row = result.results[0]
        assert row.evidence_source == "transport"
        assert row.tcdb_route == "family"
        assert row.tcdb_family_id == row.attached_tcdb_id == "tcdb:3.A.1.9"
        assert row.tcdb_substrate_system_count == 5
        assert row.tcdb_identity is None

    def test_mbg_envelope_models(self):
        """MbgByTcdbRoute replaces MbgBySubstrateDepth; MbgByGene carries
        tcdb_direct_rows / tcdb_family_rows / tcdb_assignment_count and drops
        the resolution / score; MbgTopMetabolite carries the route counters;
        MbgTopTcdbFamily carries tcdb_route + direction."""
        import multiomics_explorer.mcp_server.tools as tools_mod
        assert not hasattr(tools_mod, "MbgByTransportConfidence")
        assert not hasattr(tools_mod, "MbgBySubstrateDepth")
        assert set(tools_mod.MbgByTcdbRoute.model_fields) == {"tcdb_route", "count"}
        resp = tools_mod.MetabolitesByGeneResponse.model_fields
        for f in ("by_tcdb_route", "tcdb_family_substrates_not_shown",
                  "tcdb_family_substrates_skipped"):
            assert f in resp, f
        assert "by_substrate_depth" not in resp
        for model in (tools_mod.MbgByGene, tools_mod.MbgTopMetabolite):
            f = model.model_fields
            assert "tcdb_direct_rows" in f and "tcdb_family_rows" in f
            assert "transport_most_specific_rows" not in f
            assert "transport_inherited_rows" not in f
        bg = tools_mod.MbgByGene.model_fields
        assert "tcdb_assignment_count" in bg
        assert "transport_substrate_resolution" not in bg
        assert "tcdb_evidence_score_max" not in bg
        tf = tools_mod.MbgTopTcdbFamily.model_fields
        assert "tcdb_route" in tf and "direction" in tf
        assert "substrate_depth" not in tf

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        """All filter params flow from MCP wrapper into api.metabolites_by_gene."""
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963", "PMM0964", "PMM0965"],
                organism="Prochlorococcus MED4",
                metabolite_elements=["N"],
                metabolite_ids=["kegg.compound:C00086"],
                ec_numbers=["3.5.1.5"],
                metabolite_pathway_ids=["kegg.pathway:ko00910"],
                mass_balance="balanced",
                gene_categories=["Amino acid metabolism"],
                include_tcdb_family_substrates=True,
                evidence_sources=["transport"],
                summary=False,
                verbose=True,
                limit=10,
                offset=5,
            )
        mock_api.assert_called_once()
        kwargs = mock_api.call_args.kwargs
        assert kwargs["locus_tags"] == ["PMM0963", "PMM0964", "PMM0965"]
        assert kwargs["organism"] == "Prochlorococcus MED4"
        assert kwargs["metabolite_elements"] == ["N"]
        assert kwargs["metabolite_ids"] == ["kegg.compound:C00086"]
        assert kwargs["ec_numbers"] == ["3.5.1.5"]
        assert (
            kwargs["metabolite_pathway_ids"] == ["kegg.pathway:ko00910"]
        )
        assert kwargs["mass_balance"] == "balanced"
        assert kwargs["gene_categories"] == ["Amino acid metabolism"]
        assert kwargs["include_tcdb_family_substrates"] is True
        assert "substrate_depth" not in kwargs
        assert kwargs["evidence_sources"] == ["transport"]
        assert kwargs["verbose"] is True
        assert kwargs["limit"] == 10
        assert kwargs["offset"] == 5

    @pytest.mark.asyncio
    async def test_validation_error_raises_tool_error(
        self, tool_fns, mock_ctx,
    ):
        """ValueError from api.metabolites_by_gene becomes a ToolError."""
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            side_effect=ValueError(
                "evidence_sources contains invalid value(s)"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["metabolites_by_gene"](
                    mock_ctx,
                    locus_tags=["PMM0963"],
                    organism="Prochlorococcus MED4",
                    evidence_sources=["bogus"],
                )

    def test_in_expected_tools(self):
        assert "metabolites_by_gene" in EXPECTED_TOOLS

    def test_response_envelope_field_presence(self):
        """MetabolitesByGeneResponse class exists with all spec'd envelope
        fields. This pins the Pydantic envelope shape independent of any
        api invocation."""
        from multiomics_explorer.mcp_server.tools import (
            MetabolitesByGeneResponse,
        )
        fields = set(MetabolitesByGeneResponse.model_fields.keys())
        for required in [
            "total_matching", "returned", "offset", "truncated",
            "warnings", "not_found", "not_matched",
            "by_gene", "by_evidence_source", "by_tcdb_route",
            "tcdb_family_substrates_not_shown",
            "tcdb_family_substrates_skipped",
            "by_element",          # NEW vs GBM
            "top_metabolites", "top_reactions", "top_tcdb_families",
            "top_gene_categories",
            # Phase 2 Item 2: renamed from top_pathways.
            "top_metabolite_pathways",
            "gene_count_total", "reaction_count_total",
            "transporter_count_total", "metabolite_count_total",
            "results",
        ]:
            assert required in fields, f"missing envelope field: {required}"

    def test_mbg_pydantic_classes_exist(self):
        """All Mbg* row classes exist with the spec'd names."""
        import multiomics_explorer.mcp_server.tools as tools_mod
        for name in [
            "MbgByGene",
            "MbgByEvidenceSource",
            "MbgByTcdbRoute",
            "MbgByElement",            # NEW vs GBM
            "MbgTopMetabolite",
            "MbgTopReaction",
            "MbgTopTcdbFamily",
            "MbgTopGeneCategory",
            "MbgTopPathway",           # NEW vs GBM
            "MbgNotFound",
            "MetabolitesByGeneResponse",
        ]:
            assert hasattr(tools_mod, name), f"missing class: {name}"

    def test_mbg_top_pathway_fields(self):
        """MbgTopPathway has the spec'd fields. Phase 2 Item 2:
        pathway_id/pathway_name renamed to metabolite_pathway_id /
        metabolite_pathway_name. Other fields unchanged."""
        from multiomics_explorer.mcp_server.tools import MbgTopPathway
        fields = set(MbgTopPathway.model_fields.keys())
        for required in [
            "metabolite_pathway_id",
            "metabolite_pathway_name",
            "gene_count",
            "pathway_reaction_count",
            "pathway_metabolite_count",
        ]:
            assert required in fields, f"missing MbgTopPathway field: {required}"

    def test_mbg_by_element_fields(self):
        """MbgByElement has element + metabolite_count."""
        from multiomics_explorer.mcp_server.tools import MbgByElement
        fields = set(MbgByElement.model_fields.keys())
        assert fields == {"element", "metabolite_count"}

    def test_mbg_by_gene_fields(self):
        """MbgByGene mirrors GBM's GbmByMetabolite shape, gene-anchored."""
        from multiomics_explorer.mcp_server.tools import MbgByGene
        fields = set(MbgByGene.model_fields.keys())
        for required in [
            "locus_tag", "gene_name", "product",
            "rows", "metabolite_count", "reaction_count",
            "transporter_count", "metabolism_rows",
            "tcdb_direct_rows",
            "tcdb_family_rows",
            "tcdb_assignment_count",
        ]:
            assert required in fields, f"missing MbgByGene field: {required}"
        for retired in [
            "transport_substrate_confirmed_rows",
            "transport_family_inferred_rows",
            "transport_most_specific_rows",
            "transport_inherited_rows",
            "transport_substrate_resolution",
            "tcdb_evidence_score_max",
        ]:
            assert retired not in fields, f"retired MbgByGene field: {retired}"

    def test_mbg_not_found_fields(self):
        """MbgNotFound has all five buckets per spec."""
        from multiomics_explorer.mcp_server.tools import MbgNotFound
        fields = set(MbgNotFound.model_fields.keys())
        for required in [
            "locus_tags",
            "organism",
            "metabolite_ids",
            "metabolite_pathway_ids",
            "metabolite_elements",     # NEW vs GBM
        ]:
            assert required in fields, f"missing MbgNotFound field: {required}"

    def test_gene_reaction_metabolite_triplet_shared_with_gbm(self):
        """MBG REUSES GeneReactionMetaboliteTriplet verbatim — same class
        object as the one referenced by GenesByMetaboliteResponse.results."""
        from multiomics_explorer.mcp_server.tools import (
            GeneReactionMetaboliteTriplet,
            GenesByMetaboliteResponse,
            MetabolitesByGeneResponse,
        )
        # Pull the inner type from the `results: list[...]` annotation
        gbm_results_type = (
            GenesByMetaboliteResponse.model_fields["results"].annotation
        )
        mbg_results_type = (
            MetabolitesByGeneResponse.model_fields["results"].annotation
        )
        assert gbm_results_type == mbg_results_type
        # And both reference the canonical class
        # `list[GeneReactionMetaboliteTriplet]`
        assert "GeneReactionMetaboliteTriplet" in str(mbg_results_type)
        assert GeneReactionMetaboliteTriplet is not None

    # ---- Phase 3 Item 6.1 — None-padding lock-in on the wrapper path ----

    @pytest.mark.asyncio
    async def test_envelope_serializes_none_cross_arm_fields(
        self, tool_fns, mock_ctx,
    ):
        """After Item 6.1: model_dump() of the response must NOT strip
        None values from cross-arm fields. The MBG row class is shared
        with GBM (GeneReactionMetaboliteTriplet) — this test mirrors
        the GBM equivalent.

        This test exists to LOCK the behavior — it should pass green
        today (Pydantic v2 default) and catch a future regression where
        someone might accidentally add exclude_none=True on the response
        path.
        """
        raw = {
            "total_matching": 2,
            "returned": 2,
            "offset": 0,
            "truncated": False,
            "warnings": [],
            "not_found": {
                "locus_tags": [],
                "organism": None,
                "metabolite_ids": [],
                "metabolite_pathway_ids": [],
                "metabolite_elements": [],
            },
            "not_matched": [],
            "by_gene": [],
            "by_evidence_source": [],
            "by_tcdb_route": [],
            "tcdb_family_substrates_not_shown": {"genes": 0, "metabolites": 0, "rows": 0},
            "tcdb_family_substrates_skipped": [],
            "by_element": [],
            "top_metabolites": [],
            "top_reactions": [],
            "top_tcdb_families": [],
            "top_gene_categories": [],
            "top_metabolite_pathways": [],
            "gene_count_total": 1,
            "reaction_count_total": 1,
            "transporter_count_total": 1,
            "metabolite_count_total": 1,
            "results": [
                {
                    "locus_tag": "PMM0963",
                    "evidence_source": "metabolism",
                    "tcdb_route": None,      # None preserved
                    "tcdb_identity": None,   # None preserved
                    "reaction_id": "kegg.reaction:R00131",
                    "reaction_name": "test reaction",
                    "ec_numbers": ["3.5.1.5"],
                    "mass_balance": "balanced",
                    "tcdb_family_id": None,           # None preserved
                    "tcdb_family_name": None,          # None preserved
                    "metabolite_id": "kegg.compound:C00086",
                    "metabolite_name": "Urea",
                },
                {
                    "locus_tag": "PMM0913",
                    "evidence_source": "transport",
                    "tcdb_route": "direct",
                    "tcdb_identity": 45.0,
                    "reaction_id": None,                # None preserved
                    "reaction_name": None,               # None preserved
                    "ec_numbers": None,                   # None preserved
                    "mass_balance": None,                  # None preserved
                    "tcdb_family_id": "tcdb:3.A.1.4.5",
                    "tcdb_family_name": "urea porter",
                    "metabolite_id": "kegg.compound:C00086",
                    "metabolite_name": "Urea",
                },
            ],
        }

        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=raw,
        ):
            response = await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963", "PMM0913"],
                organism="Prochlorococcus MED4",
            )

        dumped = response.model_dump()

        metab_row = next(
            r for r in dumped["results"] if r["evidence_source"] == "metabolism"
        )
        transp_row = next(
            r for r in dumped["results"] if r["evidence_source"] == "transport"
        )

        # Cross-arm None values must be present, not stripped
        assert "tcdb_route" in metab_row
        assert metab_row["tcdb_route"] is None
        assert "tcdb_identity" in metab_row
        assert metab_row["tcdb_identity"] is None
        assert "substrate_depth" not in metab_row
        assert "transport_confidence" not in metab_row
        assert "tcdb_family_id" in metab_row
        assert metab_row["tcdb_family_id"] is None
        assert "tcdb_family_name" in metab_row
        assert metab_row["tcdb_family_name"] is None

        assert "reaction_id" in transp_row
        assert transp_row["reaction_id"] is None
        assert "reaction_name" in transp_row
        assert transp_row["reaction_name"] is None
        assert "ec_numbers" in transp_row
        assert transp_row["ec_numbers"] is None
        assert "mass_balance" in transp_row
        assert transp_row["mass_balance"] is None


# ---------------------------------------------------------------------------
# tcdb / cazy: Literal enum acceptance on the 5 ontology wrappers
# ---------------------------------------------------------------------------
class TestOntologyLiteralAcceptsTcdbCazy:
    """The closed Literal[...] enums on the 6 ontology wrappers must accept
    'tcdb' and 'cazy'. We introspect the type hints (FastMCP uses these to
    build the JSON schema enforced at the MCP protocol boundary) — calling
    tool_fns[...] bypasses Pydantic validation, so the introspection test
    is the right enforcement point. search_ontology's `ontology` is the
    shared OntologyKey enum (llm-review 2b.5 R2) nested under
    list[...] | ... | None, same as the other 5.
    """

    @staticmethod
    def _ontology_hint_str(tool_fns, tool_name: str) -> str:
        import typing
        fn = tool_fns[tool_name]
        hints = typing.get_type_hints(fn, include_extras=True)
        ontology_hint = hints.get("ontology")
        assert ontology_hint is not None, (
            f"ontology parameter not found in type hints for {tool_name}"
        )
        return str(ontology_hint)

    def test_genes_by_ontology_literal_includes_tcdb_cazy(self, tool_fns):
        hint_str = self._ontology_hint_str(tool_fns, "genes_by_ontology")
        assert "Literal" in hint_str, (
            f"Expected Literal in genes_by_ontology ontology hint, got: {hint_str}"
        )
        assert "'tcdb'" in hint_str, (
            f"Expected 'tcdb' in genes_by_ontology ontology Literal, got: {hint_str}"
        )
        assert "'cazy'" in hint_str, (
            f"Expected 'cazy' in genes_by_ontology ontology Literal, got: {hint_str}"
        )

    def test_gene_ontology_terms_literal_includes_tcdb_cazy(self, tool_fns):
        hint_str = self._ontology_hint_str(tool_fns, "gene_ontology_terms")
        assert "Literal" in hint_str, (
            f"Expected Literal in gene_ontology_terms ontology hint, got: {hint_str}"
        )
        assert "'tcdb'" in hint_str
        assert "'cazy'" in hint_str

    def test_ontology_landscape_literal_includes_tcdb_cazy(self, tool_fns):
        hint_str = self._ontology_hint_str(tool_fns, "ontology_landscape")
        assert "Literal" in hint_str, (
            f"Expected Literal in ontology_landscape ontology hint, got: {hint_str}"
        )
        assert "'tcdb'" in hint_str
        assert "'cazy'" in hint_str

    def test_pathway_enrichment_literal_includes_tcdb_cazy(self, tool_fns):
        hint_str = self._ontology_hint_str(tool_fns, "pathway_enrichment")
        assert "Literal" in hint_str, (
            f"Expected Literal in pathway_enrichment ontology hint, got: {hint_str}"
        )
        assert "'tcdb'" in hint_str
        assert "'cazy'" in hint_str

    def test_cluster_enrichment_literal_includes_tcdb_cazy(self, tool_fns):
        hint_str = self._ontology_hint_str(tool_fns, "cluster_enrichment")
        assert "Literal" in hint_str, (
            f"Expected Literal in cluster_enrichment ontology hint, got: {hint_str}"
        )
        assert "'tcdb'" in hint_str
        assert "'cazy'" in hint_str

    def test_search_ontology_literal_includes_tcdb_cazy(self, tool_fns):
        hint_str = self._ontology_hint_str(tool_fns, "search_ontology")
        assert "Literal" in hint_str, (
            f"Expected Literal in search_ontology ontology hint, got: {hint_str}"
        )
        assert "'tcdb'" in hint_str
        assert "'cazy'" in hint_str


class TestExpectedToolsUnchangedForTcdbCazy:
    """Adding tcdb/cazy as ontology dimensions does NOT add new tool entries.
    EXPECTED_TOOLS must NOT grow."""

    def test_no_new_tools_added(self, tool_fns):
        # Sanity guardrail — implementer must not register any new tool.
        assert "tcdb" not in tool_fns, (
            "No tool should be named 'tcdb' — tcdb is a new ontology key, "
            "not a new tool"
        )
        assert "cazy" not in tool_fns

    def test_expected_tools_size_unchanged(self):
        # Brittle but cheap check: tcdb/cazy add NO rows to EXPECTED_TOOLS.
        # If this fails, someone added a new tool when the spec said no
        # new tools should be added.
        # Bumped 32 → 33 by chemistry slice-1 Tool 3 (metabolites_by_gene),
        # which is a legitimate new MCP tool — separate spec, lands
        # alongside this in the merge into main.
        # Bumped 33 → 34 by Phase 5 list_metabolite_assays — likewise a
        # legitimate new MCP tool (metabolomics-assay discovery surface),
        # separate spec, parallel addition.
        # Bumped 34 → 37 by Phase 5 metabolites-by-assay 3-tool slice
        # (metabolites_by_quantifies_assay + metabolites_by_flags_assay +
        # assays_by_metabolite — all legitimate new MCP tools, separate
        # spec, parallel addition).
        # Bumped 37 → 39 by the gene-sequence-neighbors slice
        # (gene_aa_sequence + gene_neighbors — both legitimate new MCP tools,
        # separate spec, parallel addition).
        # Bumped 39 → 40 by kg_release_info (KG compatibility check tool).
        # Bumped 40 → 41 by discussed_by_publication (literature-index forward
        # tool; the 3 sibling extensions add fields only, no new tool).
        # Bumped 41 → 42 by ontology_term_details (annotation-trust surface
        # PR 3b — term-side drill-down, legitimate new MCP tool).
        # Bumped 42 → 43 by kegg_module_completeness (KEGG module
        # completeness per organism, legitimate new MCP tool).
        assert len(EXPECTED_TOOLS) == 45, (  # 44 -> 45: gene_set_enrichment (43 -> 44: de_table_qc)
            f"EXPECTED_TOOLS unexpectedly has {len(EXPECTED_TOOLS)} entries; "
            "tcdb/cazy adds NO new tools (it's a Mode-B ontology surface "
            "refresh); MBG legitimately adds one; "
            "list_metabolite_assays legitimately adds one; "
            "metabolites-by-assay 3-tool slice legitimately adds three; "
            "gene_aa_sequence + gene_neighbors legitimately add two; "
            "discussed_by_publication legitimately adds one."
        )


# ===========================================================================
# Cluster A — F1 informativeness surface (frozen spec 2026-05-04)
# ===========================================================================
# MCP wrapper layer: Pydantic models gain new fields, wrappers accept new
# `informative_only` param and forward it to the api/ layer.


class TestGeneOverviewF1SurfaceWrapper:
    """gene_overview Pydantic models add annotation_state +
    informative_annotation_types + by_annotation_state."""

    @pytest.mark.asyncio
    async def test_response_includes_by_annotation_state(self, tool_fns, mock_ctx):
        api_return = {
            "total_matching": 1,
            "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 1}],
            "by_category": [{"category": "DNA replication", "count": 1}],
            "by_annotation_type": [{"annotation_type": "go_mf", "count": 1}],
            "by_annotation_state": [
                {"annotation_state": "informative_multi", "count": 1},
            ],
            "has_expression": 0,
            "has_significant_expression": 0,
            "has_orthologs": 1,
            "has_clusters": 0,
            "has_derived_metrics": 0,
            "returned": 1,
            "truncated": False,
            "not_found": [],
            "results": [{
                "locus_tag": "PMM1428", "gene_name": "test",
                "product": "DNA polymerase III subunit beta",
                "gene_category": "DNA replication", "annotation_quality": 3,
                "organism_name": "Prochlorococcus MED4",
                "annotation_types": ["go_mf", "pfam"],
                "expression_edge_count": 0,
                "significant_up_count": 0, "significant_down_count": 0,
                "closest_ortholog_group_size": 9,
                "closest_ortholog_genera": ["Prochlorococcus"],
                "cluster_membership_count": 0, "cluster_types": [],
                "derived_metric_count": 0, "derived_metric_value_kinds": [],
                "annotation_state": "informative_multi",
                "informative_annotation_types": ["go_mf", "pfam"],
            }],
        }
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=api_return,
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["PMM1428"],
            )
        # New envelope rollup
        assert hasattr(result, "by_annotation_state")
        assert len(result.by_annotation_state) == 1
        # New per-row fields
        r = result.results[0]
        assert r.annotation_state == "informative_multi"
        assert r.informative_annotation_types == ["go_mf", "pfam"]


class TestGeneOntologyTermsF1SurfaceWrapper:
    """gene_ontology_terms wrapper accepts informative_only;
    response model has is_informative."""

    _SAMPLE_API_RETURN = {
        "total_matching": 1,
        "total_genes": 1,
        "total_terms": 1,
        "by_ontology": [{"ontology_type": "go_bp", "term_count": 1, "gene_count": 1}],
        "by_term": [{"term_id": "go:0006260", "term_name": "DNA replication",
                     "level": 5, "ontology_type": "go_bp", "count": 1}],
        "terms_per_gene_min": 1,
        "terms_per_gene_max": 1,
        "terms_per_gene_median": 1.0,
        "returned": 1,
        "truncated": False,
        "not_found": [],
        "no_terms": [],
        "results": [
            {"locus_tag": "PMM0001", "term_id": "go:0006260",
             "term_name": "DNA replication", "level": 5,
             "is_informative": True},
        ],
    }

    @pytest.mark.asyncio
    async def test_informative_only_param_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_ontology_terms",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["gene_ontology_terms"](
                mock_ctx, locus_tags=["PMM0001"], organism="MED4",
                informative_only=True,
            )
        assert mock_api.call_args.kwargs["informative_only"] is True

    @pytest.mark.asyncio
    async def test_informative_only_default_false(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_ontology_terms",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["gene_ontology_terms"](
                mock_ctx, locus_tags=["PMM0001"], organism="MED4",
            )
        # Default must be False for opt-in.
        assert mock_api.call_args.kwargs.get("informative_only") is False

    @pytest.mark.asyncio
    async def test_is_informative_in_result_row(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_ontology_terms",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["gene_ontology_terms"](
                mock_ctx, locus_tags=["PMM0001"], organism="MED4",
            )
        assert result.results[0].is_informative is True


class TestSearchOntologyF1SurfaceWrapper:
    """search_ontology wrapper accepts informative_only; result has is_informative."""

    _SAMPLE_API_RETURN = {
        "total_entries": 847,
        "total_matching": 1,
        "score_max": 5.0,
        "score_median": 5.0,
        "returned": 1,
        "truncated": False,
        "results": [
            {"id": "go:0006260", "name": "DNA replication", "score": 5.0,
             "level": 5, "is_informative": True},
        ],
    }

    @pytest.mark.asyncio
    async def test_informative_only_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["search_ontology"](
                mock_ctx, search_text="replication", ontology="go_bp",
                informative_only=True,
            )
        assert mock_api.call_args.kwargs["informative_only"] is True

    @pytest.mark.asyncio
    async def test_informative_only_default_false(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["search_ontology"](
                mock_ctx, search_text="replication", ontology="go_bp",
            )
        assert mock_api.call_args.kwargs.get("informative_only") is False

    @pytest.mark.asyncio
    async def test_is_informative_in_result_row(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["search_ontology"](
                mock_ctx, search_text="replication", ontology="go_bp",
            )
        assert result.results[0].is_informative is True


class TestGenesByOntologyF1SurfaceWrapper:
    """genes_by_ontology wrapper accepts informative_only; detail row has is_informative."""

    _SAMPLE_API_RETURN = {
        "ontology": "go_bp",
        "organism_name": "Prochlorococcus MED4",
        "total_matching": 7,
        "total_genes": 7,
        "total_terms": 1,
        "total_categories": 1,
        "genes_per_term_min": 7, "genes_per_term_median": 7.0,
        "genes_per_term_max": 7,
        "terms_per_gene_min": 1, "terms_per_gene_median": 1.0,
        "terms_per_gene_max": 1,
        "by_category": [{"category": "Stress", "count": 7}],
        "by_level": [{"level": 1, "n_terms": 1, "n_genes": 7, "row_count": 7}],
        "top_terms": [{"term_id": "go:0050896",
                       "term_name": "response to stimulus", "count": 7,
                       "is_informative": True}],
        "n_best_effort_terms": 0,
        "not_found": [], "wrong_ontology": [],
        "wrong_level": [], "filtered_out": [],
        "returned": 1, "offset": 0, "truncated": False,
        "results": [
            {"locus_tag": "PMM0001", "gene_name": "x", "product": "y",
             "gene_category": "Stress", "term_id": "go:0050896",
             "term_name": "response to stimulus", "level": 1,
             "is_informative": True},
        ],
    }

    @pytest.mark.asyncio
    async def test_informative_only_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="go_bp", organism="MED4", level=1,
                informative_only=True,
            )
        assert mock_api.call_args.kwargs["informative_only"] is True

    @pytest.mark.asyncio
    async def test_informative_only_default_false(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="go_bp", organism="MED4", level=1,
            )
        assert mock_api.call_args.kwargs.get("informative_only") is False

    @pytest.mark.asyncio
    async def test_is_informative_in_result_row(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="go_bp", organism="MED4", level=1,
            )
        assert result.results[0].is_informative is True


class TestOntologyLandscapeF1SurfaceWrapper:
    """ontology_landscape wrapper accepts informative_only with default True."""

    _SAMPLE_API_RETURN = {
        "organism_name": "Prochlorococcus MED4",
        "organism_gene_count": 1976,
        "n_ontologies": 1,
        "by_ontology": {
            "cyanorak_role": {
                "best_level": 1, "best_genome_coverage": 0.75,
                "best_relevance_rank": 1, "n_levels": 3,
            },
        },
        "not_found": [],
        "not_matched": [],
        "results": [{
            "ontology_type": "cyanorak_role", "level": 1,
            "relevance_rank": 1,
            "n_terms_with_genes": 110, "n_genes_at_level": 1491,
            "genome_coverage": 0.755,
            "min_genes_per_term": 5, "q1_genes_per_term": 9.0,
            "median_genes_per_term": 14.0, "q3_genes_per_term": 23.0,
            "max_genes_per_term": 340,
            "n_levels_in_ontology": 3,
            "best_effort_share": None,
        }],
        "returned": 1, "total_matching": 3, "truncated": True, "offset": 0,
    }

    @pytest.mark.asyncio
    async def test_informative_only_default_true(self, tool_fns, mock_ctx):
        """Spec decision 3: default True for ontology_landscape."""
        with patch(
            "multiomics_explorer.api.functions.ontology_landscape",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["ontology_landscape"](
                mock_ctx, organism="MED4",
            )
        assert mock_api.call_args.kwargs.get("informative_only") is True

    @pytest.mark.asyncio
    async def test_informative_only_opt_out_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.ontology_landscape",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["ontology_landscape"](
                mock_ctx, organism="MED4", informative_only=False,
            )
        assert mock_api.call_args.kwargs["informative_only"] is False


# ===========================================================================
# A3 — Enrichment defaults wrapper layer (frozen spec 2026-05-04)
# ===========================================================================
# pathway_enrichment + cluster_enrichment MCP wrappers add `informative_only`
# (default True per spec § Decisions locked) and the per-row `is_informative`
# field on PathwayEnrichmentResult / ClusterEnrichmentResult.
#
# The two existing top-level introspection tests
# (TestPathwayEnrichmentWrapper.test_every_result_field_has_description and
# TestClusterEnrichmentWrapper.test_every_result_field_has_description) already
# loop over .model_fields, so once `is_informative: bool = Field(description=...)`
# is added by the api-updater, those tests automatically cover the new field's
# Field(description=...) contract — no new test required for that.


class TestPathwayEnrichmentInformativeOnlyWrapper:
    """pathway_enrichment MCP wrapper threads `informative_only` (default True)
    and surfaces `is_informative` on per-row Pydantic models."""

    _SAMPLE_API_ENVELOPE = {
        "organism_name": "MED4",
        "ontology": "cyanorak_role",
        "level": 1,
        "total_matching": 1,
        "returned": 1, "truncated": False, "offset": 0,
        "n_significant": 1,
        "by_experiment": [],
        "by_direction": [],
        "by_omics_type": [],
        "cluster_summary": {
            "n_clusters": 1,
            "n_tests_min": 1, "n_tests_median": 1.0, "n_tests_max": 1,
            "n_significant_min": 1, "n_significant_median": 1.0, "n_significant_max": 1,
            "universe_size_min": 3, "universe_size_median": 3.0, "universe_size_max": 3,
        },
        "top_clusters_by_min_padj": [],
        "top_pathways_by_padj": [],
        "not_found": [], "not_matched": [], "no_expression": [],
        "term_validation": {
            "not_found": [], "wrong_ontology": [],
            "wrong_level": [], "filtered_out": [],
        },
        "clusters_skipped": [],
        "results": [
            {
                "cluster": "exp1|T0|up",
                "experiment_id": "exp1",
                "name": "exp1",
                "timepoint": "T0",
                "timepoint_hours": 0.0,
                "timepoint_order": 0,
                "direction": "up",
                "omics_type": "transcriptomics",
                "table_scope": "rnaseq",
                "treatment_type": ["light_dark"],
                "background_factors": [],
                "is_time_course": False,
                "growth_phase": None,
                "term_id": "CR:OK",
                "term_name": "Real Pathway",
                "level": 1,
                "is_informative": True,
                "gene_ratio": "2/2",
                "gene_ratio_numeric": 1.0,
                "bg_ratio": "2/3",
                "bg_ratio_numeric": 0.6667,
                "rich_factor": 1.0,
                "fold_enrichment": 1.5,
                "pvalue": 0.001,
                "p_adjust": 0.001,
                "count": 2,
                "bg_count": 2,
                "signed_score": 3.0,
            },
        ],
    }

    @staticmethod
    def _api_result_double():
        """Mock api.pathway_enrichment return — the wrapper calls
        `result.to_envelope(...)`, so we need an object with that method."""
        envelope = TestPathwayEnrichmentInformativeOnlyWrapper._SAMPLE_API_ENVELOPE

        class _Result:
            @staticmethod
            def to_envelope(*, summary=False, limit=None, offset=0):
                return dict(envelope)
        return _Result()

    @pytest.mark.asyncio
    async def test_informative_only_default_true(self, tool_fns, mock_ctx):
        """Spec § Default value: pathway_enrichment defaults informative_only=True."""
        with patch(
            "multiomics_explorer.mcp_server.tools.api.pathway_enrichment",
            return_value=self._api_result_double(),
        ) as mock_api:
            await tool_fns["pathway_enrichment"](
                mock_ctx, organism="MED4", experiment_ids=["exp1"],
                ontology="cyanorak_role", level=1,
            )
        assert mock_api.call_args.kwargs.get("informative_only") is True, (
            "Wrapper default must be informative_only=True (spec § Decisions locked)"
        )

    @pytest.mark.asyncio
    async def test_informative_only_explicit_false_threaded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.mcp_server.tools.api.pathway_enrichment",
            return_value=self._api_result_double(),
        ) as mock_api:
            await tool_fns["pathway_enrichment"](
                mock_ctx, organism="MED4", experiment_ids=["exp1"],
                ontology="cyanorak_role", level=1,
                informative_only=False,
            )
        assert mock_api.call_args.kwargs["informative_only"] is False

    @pytest.mark.asyncio
    async def test_informative_only_explicit_true_threaded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.mcp_server.tools.api.pathway_enrichment",
            return_value=self._api_result_double(),
        ) as mock_api:
            await tool_fns["pathway_enrichment"](
                mock_ctx, organism="MED4", experiment_ids=["exp1"],
                ontology="cyanorak_role", level=1,
                informative_only=True,
            )
        assert mock_api.call_args.kwargs["informative_only"] is True

    @pytest.mark.asyncio
    async def test_is_informative_present_on_per_row_model(self, tool_fns, mock_ctx):
        """Spec § Pydantic field shape: is_informative on PathwayEnrichmentResult."""
        with patch(
            "multiomics_explorer.mcp_server.tools.api.pathway_enrichment",
            return_value=self._api_result_double(),
        ):
            response = await tool_fns["pathway_enrichment"](
                mock_ctx, organism="MED4", experiment_ids=["exp1"],
                ontology="cyanorak_role", level=1,
            )
        assert hasattr(response.results[0], "is_informative"), (
            "PathwayEnrichmentResult must expose `is_informative` per-row"
        )
        assert response.results[0].is_informative is True

    def test_is_informative_field_required(self):
        """Spec § Pydantic field shape: required field, not Optional.
        Pydantic must reject a row dict missing `is_informative`."""
        from pydantic import ValidationError
        from multiomics_explorer.mcp_server.tools import PathwayEnrichmentResult

        # Build a minimum-viable row WITHOUT is_informative; expect ValidationError.
        row_without = dict(self._SAMPLE_API_ENVELOPE["results"][0])
        row_without.pop("is_informative", None)
        with pytest.raises(ValidationError) as excinfo:
            PathwayEnrichmentResult(**row_without)
        assert "is_informative" in str(excinfo.value)

    def test_is_informative_field_in_model_fields(self):
        """The new field must appear on model_fields with a description."""
        from multiomics_explorer.mcp_server.tools import PathwayEnrichmentResult

        assert "is_informative" in PathwayEnrichmentResult.model_fields
        field = PathwayEnrichmentResult.model_fields["is_informative"]
        # Required field — Pydantic v2: PydanticUndefined as default sentinel.
        assert field.is_required(), (
            "is_informative must be required (spec § Pydantic field shape)"
        )
        assert field.description, "is_informative must have a Field(description=...)"


class TestClusterEnrichmentInformativeOnlyWrapper:
    """cluster_enrichment MCP wrapper — parallel of
    TestPathwayEnrichmentInformativeOnlyWrapper (Mode-B template-and-extend)."""

    _SAMPLE_API_ENVELOPE = {
        "analysis_id": "ca:test",
        "analysis_name": "Test Analysis",
        "organism_name": "MED4",
        "cluster_method": "kmeans",
        "cluster_type": "diel_cycle",
        "omics_type": "transcriptomics",
        "treatment_type": ["light_dark"],
        "background_factors": [],
        "growth_phases": [],
        "experiment_ids": ["exp:1"],
        "ontology": "cyanorak_role",
        "level": 1,
        "tree": None,
        "total_matching": 1,
        "returned": 1, "truncated": False, "offset": 0,
        "n_significant": 1,
        "by_cluster": [],
        "by_term": [],
        "clusters_tested": 1,
        "not_found": [], "not_matched": [],
        "clusters_skipped": [],
        "term_validation": {
            "not_found": [], "wrong_ontology": [],
            "wrong_level": [], "filtered_out": [],
        },
        "results": [
            {
                "cluster": "Cluster A",
                "cluster_id": "gc:1",
                "term_id": "CR:OK",
                "term_name": "Real Pathway",
                "level": 1,
                "is_informative": True,
                "gene_ratio": "2/2",
                "gene_ratio_numeric": 1.0,
                "bg_ratio": "2/3",
                "bg_ratio_numeric": 0.6667,
                "rich_factor": 1.0,
                "fold_enrichment": 1.5,
                "pvalue": 0.001,
                "p_adjust": 0.001,
                "count": 2,
                "bg_count": 2,
            },
        ],
    }

    @staticmethod
    def _api_result_double():
        envelope = TestClusterEnrichmentInformativeOnlyWrapper._SAMPLE_API_ENVELOPE

        class _Result:
            @staticmethod
            def to_envelope(*, summary=False, limit=None, offset=0):
                return dict(envelope)
        return _Result()

    @pytest.mark.asyncio
    async def test_informative_only_default_true(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.mcp_server.tools.api.cluster_enrichment",
            return_value=self._api_result_double(),
        ) as mock_api:
            await tool_fns["cluster_enrichment"](
                mock_ctx, analysis_id="ca:test", organism="MED4",
                ontology="cyanorak_role", level=1,
            )
        assert mock_api.call_args.kwargs.get("informative_only") is True

    @pytest.mark.asyncio
    async def test_informative_only_explicit_false_threaded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.mcp_server.tools.api.cluster_enrichment",
            return_value=self._api_result_double(),
        ) as mock_api:
            await tool_fns["cluster_enrichment"](
                mock_ctx, analysis_id="ca:test", organism="MED4",
                ontology="cyanorak_role", level=1,
                informative_only=False,
            )
        assert mock_api.call_args.kwargs["informative_only"] is False

    @pytest.mark.asyncio
    async def test_informative_only_explicit_true_threaded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.mcp_server.tools.api.cluster_enrichment",
            return_value=self._api_result_double(),
        ) as mock_api:
            await tool_fns["cluster_enrichment"](
                mock_ctx, analysis_id="ca:test", organism="MED4",
                ontology="cyanorak_role", level=1,
                informative_only=True,
            )
        assert mock_api.call_args.kwargs["informative_only"] is True

    @pytest.mark.asyncio
    async def test_is_informative_present_on_per_row_model(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.mcp_server.tools.api.cluster_enrichment",
            return_value=self._api_result_double(),
        ):
            response = await tool_fns["cluster_enrichment"](
                mock_ctx, analysis_id="ca:test", organism="MED4",
                ontology="cyanorak_role", level=1,
            )
        assert hasattr(response.results[0], "is_informative")
        assert response.results[0].is_informative is True

    def test_is_informative_field_required(self):
        from pydantic import ValidationError
        from multiomics_explorer.mcp_server.tools import ClusterEnrichmentResult

        row_without = dict(self._SAMPLE_API_ENVELOPE["results"][0])
        row_without.pop("is_informative", None)
        with pytest.raises(ValidationError) as excinfo:
            ClusterEnrichmentResult(**row_without)
        assert "is_informative" in str(excinfo.value)

    def test_is_informative_field_in_model_fields(self):
        from multiomics_explorer.mcp_server.tools import ClusterEnrichmentResult

        assert "is_informative" in ClusterEnrichmentResult.model_fields
        field = ClusterEnrichmentResult.model_fields["is_informative"]
        assert field.is_required(), (
            "is_informative must be required (spec § Pydantic field shape)"
        )
        assert field.description, "is_informative must have a Field(description=...)"


# ===========================================================================
# Phase 1 — P0 pass-through plumbing (metabolites surface refresh)
# Spec: docs/tool-specs/2026-05-05-phase1-pass-through-plumbing.md
# 6 tools, all additive — no new MCP tools registered (EXPECTED_TOOLS
# unchanged), only Pydantic models extended.
# ===========================================================================


class TestExpectedToolsUnchangedForPhase1Plumbing:
    """Phase 1 plumbing: 6 existing tools gain pass-through fields.
    No new tool gets registered."""

    def test_expected_tools_size_unchanged(self):
        # Phase 1 plumbing must NOT register a new MCP tool — all 6 tools
        # touched are existing surfaces (gene_overview, list_publications,
        # list_experiments, list_organisms, list_filter_values, list_metabolites).
        # Bumped 33 → 34 by Phase 5 list_metabolite_assays (legitimate new
        # MCP tool — metabolomics-assay discovery surface, separate spec).
        # Bumped 34 → 37 by Phase 5 metabolites-by-assay 3-tool slice
        # (metabolites_by_quantifies_assay + metabolites_by_flags_assay +
        # assays_by_metabolite — all legitimate new MCP tools, separate spec).
        # Bumped 37 → 39 by the gene-sequence-neighbors slice
        # (gene_aa_sequence + gene_neighbors — both legitimate new MCP tools,
        # separate spec).
        # Bumped 39 → 40 by kg_release_info (KG compatibility check tool).
        # Bumped 40 → 41 by discussed_by_publication (literature-index forward
        # tool; its 3 sibling extensions add fields only, no new tool).
        # Bumped 41 → 42 by ontology_term_details (annotation-trust surface
        # PR 3b — term-side drill-down, legitimate new MCP tool).
        # Bumped 42 → 43 by kegg_module_completeness (KEGG module
        # completeness per organism, legitimate new MCP tool).
        assert len(EXPECTED_TOOLS) == 45, (  # 44 -> 45: gene_set_enrichment (43 -> 44: de_table_qc)
            f"EXPECTED_TOOLS unexpectedly has {len(EXPECTED_TOOLS)} entries; "
            "Phase 1 plumbing adds no new tools — only field additions; "
            "Phase 5 list_metabolite_assays legitimately adds one; "
            "metabolites-by-assay 3-tool slice legitimately adds three; "
            "gene_aa_sequence + gene_neighbors legitimately add two."
        )


class TestGeneOverviewPhase1PlumbingWrapper:
    """Pydantic GeneOverviewResult adds reaction_count,
    catalyzed_metabolite_count, evidence_sources, transported_metabolite_count
    and (TCDB cleanup surface) tcdb_best_hit_identity — the retired
    tcdb_evidence_score_max / transport_substrate_resolution are gone.
    GeneOverviewResponse adds has_chemistry envelope key (spec §6.1).
    Catalysis-arm rename (KG-SYNC-001): metabolite_count →
    catalyzed_metabolite_count — catalysis-only count; transport-only
    genes carry 0 (discriminate via transported_metabolite_count / evidence_sources)."""

    def _api_return_with_chem(self, locus_tag, **chem):
        defaults = {
            "reaction_count": 0, "catalyzed_metabolite_count": 0,
            "tcdb_best_hit_identity": None,
            "transported_metabolite_count": 0,
            "evidence_sources": [],
        }
        defaults.update(chem)
        return {
            "total_matching": 1,
            "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 1}],
            "by_category": [],
            "by_annotation_type": [],
            "by_annotation_state": [],
            "has_expression": 0,
            "has_significant_expression": 0,
            "has_orthologs": 0,
            "has_clusters": 0,
            "has_derived_metrics": 0,
            "has_chemistry": 1 if defaults["evidence_sources"] else 0,
            "returned": 1,
            "truncated": False,
            "not_found": [],
            "results": [{
                "locus_tag": locus_tag, "gene_name": None,
                "product": "test", "gene_category": "Unknown",
                "annotation_quality": 0,
                "organism_name": "Prochlorococcus MED4",
                "annotation_types": [],
                "annotation_state": "no_evidence",
                "informative_annotation_types": [],
                "expression_edge_count": 0,
                "significant_up_count": 0, "significant_down_count": 0,
                "closest_ortholog_group_size": 0,
                "closest_ortholog_genera": [],
                "cluster_membership_count": 0, "cluster_types": [],
                "derived_metric_count": 0, "derived_metric_value_kinds": [],
                **defaults,
            }],
        }

    @pytest.mark.asyncio
    async def test_pmm0392_transport_metabolomics_validates(self, tool_fns, mock_ctx):
        """PMM0392 → 0 / 0 catalyzed / tcdb_best_hit_identity /
        transported_metabolite_count / [transport, metabolomics]
        (values illustrative — mocked)."""
        api_return = self._api_return_with_chem(
            "PMM0392",
            reaction_count=0, catalyzed_metabolite_count=0,
            tcdb_best_hit_identity=64.2,
            transported_metabolite_count=13,
            evidence_sources=["transport", "metabolomics"],
        )
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=api_return,
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["PMM0392"],
            )
        r = result.results[0]
        assert r.reaction_count == 0
        assert r.catalyzed_metabolite_count == 0
        assert not hasattr(r, "transporter_count")
        assert r.tcdb_best_hit_identity == 64.2
        assert r.transported_metabolite_count == 13
        assert not hasattr(r, "tcdb_evidence_score_max")
        assert not hasattr(r, "transport_substrate_resolution")
        assert r.evidence_sources == ["transport", "metabolomics"]

    @pytest.mark.asyncio
    async def test_pmm1428_no_chemistry_validates(self, tool_fns, mock_ctx):
        """Spec §6.1 verification: PMM1428 → all-zero / empty list."""
        api_return = self._api_return_with_chem("PMM1428")
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=api_return,
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["PMM1428"],
            )
        r = result.results[0]
        assert r.reaction_count == 0
        assert r.catalyzed_metabolite_count == 0
        assert not hasattr(r, "transporter_count")
        assert r.tcdb_best_hit_identity is None
        assert r.transported_metabolite_count == 0
        assert r.evidence_sources == []

    @pytest.mark.asyncio
    async def test_pmm0001_metabolism_only_validates(self, tool_fns, mock_ctx):
        """Spec §6.1 verification: PMM0001 → 4 / 6 catalyzed / no TCDB call
        (null / 0 / null, live-verified 2026-08-20) / ['metabolism']."""
        api_return = self._api_return_with_chem(
            "PMM0001",
            reaction_count=4, catalyzed_metabolite_count=6,
            evidence_sources=["metabolism"],
        )
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=api_return,
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["PMM0001"],
            )
        r = result.results[0]
        assert r.reaction_count == 4
        assert r.catalyzed_metabolite_count == 6
        # no TCDB call: null best-hit identity / 0 transported
        assert not hasattr(r, "transporter_count")
        assert r.tcdb_best_hit_identity is None
        assert r.transported_metabolite_count == 0
        assert r.evidence_sources == ["metabolism"]

    @pytest.mark.asyncio
    async def test_envelope_has_chemistry_field(self, tool_fns, mock_ctx):
        api_return = self._api_return_with_chem(
            "PMM0001", reaction_count=4, evidence_sources=["metabolism"],
        )
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=api_return,
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["PMM0001"],
            )
        assert hasattr(result, "has_chemistry")
        assert result.has_chemistry == 1

    @pytest.mark.asyncio
    async def test_gene_overview_result_model_fields(self, tool_fns, mock_ctx):
        """GeneOverviewResult (nested in register_tools): transporter_count,
        tcdb_evidence_score_max and transport_substrate_resolution removed;
        tcdb_best_hit_identity (nullable) + transported_metabolite_count."""
        api_return = self._api_return_with_chem("PMM0001")
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=api_return,
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["PMM0001"],
            )
        row = result.results[0]
        fields = type(row).model_fields
        for retired in ("transporter_count", "tcdb_evidence_score_max",
                        "transport_substrate_resolution", "tcdb_family_count"):
            assert retired not in fields, retired
        for name in ("tcdb_best_hit_identity", "transported_metabolite_count",
                     "tcdb_assignment_count"):
            assert name in fields, f"missing GeneOverviewResult field: {name}"
        dumped = row.model_dump()
        assert "transporter_count" not in dumped
        assert dumped["tcdb_best_hit_identity"] is None
        assert dumped["transported_metabolite_count"] == 0


class TestListPublicationsPhase1PlumbingWrapper:
    """PublicationResult adds metabolite_count + metabolite_assay_count +
    metabolite_compartments per row (spec §6.2)."""

    @pytest.mark.asyncio
    async def test_metabolite_fields_per_row(self, tool_fns, mock_ctx):
        pub_with_metab = {
            "doi": "10.1234/cap2023", "title": "Capovilla 2023",
            "authors": ["Capovilla G"], "year": 2023, "journal": "ISME",
            "study_type": "metabolomics", "organisms": ["MIT9301"],
            "experiment_count": 4, "treatment_types": [],
            "background_factors": [], "omics_types": ["METABOLOMICS"],
            "metabolite_count": 92, "metabolite_assay_count": 92,
            "metabolite_compartments": ["extracellular", "whole_cell"],
        }
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={
                "total_entries": 1, "total_matching": 1,
                "by_organism": [], "by_treatment_type": [],
                "by_background_factors": [], "by_omics_type": [],
                "by_value_kind": [], "by_metric_type": [],
                "by_compartment": [], "by_cluster_type": [],
                "returned": 1, "truncated": False, "not_found": [],
                "results": [pub_with_metab],
            },
        ):
            result = await tool_fns["list_publications"](mock_ctx)
        r = result.results[0]
        assert r.metabolite_count == 92
        assert r.metabolite_assay_count == 92
        assert r.metabolite_compartments == ["extracellular", "whole_cell"]

    @pytest.mark.asyncio
    async def test_zero_when_no_metabolomics_data(self, tool_fns, mock_ctx):
        """Most publications have metabolite_count=0 — fields are not optional."""
        pub_no_metab = {
            "doi": "10.1234/test", "title": "T", "authors": [],
            "year": 2024, "journal": "J", "study_type": "S",
            "organisms": [], "experiment_count": 0,
            "treatment_types": [], "background_factors": [],
            "omics_types": [], "metabolite_count": 0,
            "metabolite_assay_count": 0, "metabolite_compartments": [],
        }
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value={
                "total_entries": 1, "total_matching": 1,
                "by_organism": [], "by_treatment_type": [],
                "by_background_factors": [], "by_omics_type": [],
                "by_value_kind": [], "by_metric_type": [],
                "by_compartment": [], "by_cluster_type": [],
                "returned": 1, "truncated": False, "not_found": [],
                "results": [pub_no_metab],
            },
        ):
            result = await tool_fns["list_publications"](mock_ctx)
        r = result.results[0]
        assert r.metabolite_count == 0
        assert r.metabolite_assay_count == 0
        assert r.metabolite_compartments == []


class TestListExperimentsPhase1PlumbingWrapper:
    """ExperimentResult adds the same 3 metabolite fields per row (spec §6.3)."""

    _SUMMARY = {
        "total_entries": 1, "total_matching": 1,
        "by_organism": [], "by_treatment_type": [],
        "by_background_factors": [], "by_omics_type": [],
        "by_publication": [], "by_table_scope": [],
        "time_course_count": 0, "score_max": None, "score_median": None,
        "returned": 0, "truncated": True, "results": [],
    }

    _EXP_BASE = {
        "experiment_id": "exp_metab", "experiment_name": "Metab",
        "publication_doi": "10.1234/m", "authors": [],
        "organism_name": "MIT9301",
        "treatment_type": ["control"], "background_factors": [],
        "coculture_partner": [], "omics_type": "METABOLOMICS",
        "is_time_course": False, "table_scope": "all_detected_genes",
        "table_scope_detail": None, "gene_count": 0,
        "distinct_gene_count": 0,
        "genes_by_status": {
            "significant_up": 0, "significant_down": 0, "not_significant": 0,
        },
    }

    @pytest.mark.asyncio
    async def test_metabolite_fields_per_row(self, tool_fns, mock_ctx):
        exp = {
            **self._EXP_BASE,
            "metabolite_count": 30,
            "metabolite_assay_count": 30,
            "metabolite_compartments": ["extracellular"],
        }
        detail = {**self._SUMMARY, "returned": 1, "truncated": False,
                  "results": [exp]}
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=detail,
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        r = result.results[0]
        assert r.metabolite_count == 30
        assert r.metabolite_assay_count == 30
        assert r.metabolite_compartments == ["extracellular"]

    @pytest.mark.asyncio
    async def test_zero_when_no_metabolomics_data(self, tool_fns, mock_ctx):
        exp = {**self._EXP_BASE, "metabolite_count": 0,
               "metabolite_assay_count": 0, "metabolite_compartments": []}
        detail = {**self._SUMMARY, "returned": 1, "truncated": False,
                  "results": [exp]}
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=detail,
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        r = result.results[0]
        assert r.metabolite_count == 0
        assert r.metabolite_assay_count == 0
        assert r.metabolite_compartments == []


class TestListOrganismsPartnerExperimentCountWrapper:
    """OrganismResult carries partner_experiment_count (int, default 0),
    compact, placed right after experiment_count."""

    _SAMPLE_ORG = {
        "organism_name": "Phage", "organism_type": "treatment",
        "genus": None, "species": None, "strain": None, "clade": None,
        "ncbi_taxon_id": None, "gene_count": 0, "publication_count": 1,
        "experiment_count": 0,
        "treatment_types": [], "omics_types": [],
    }

    @staticmethod
    def _envelope(row):
        return {
            "total_entries": 1, "total_matching": 1,
            "returned": 1, "truncated": False,
            "not_found": [], "results": [row],
        }

    @pytest.mark.asyncio
    async def test_partner_experiment_count_forwarded(self, tool_fns, mock_ctx):
        row = {**self._SAMPLE_ORG, "partner_experiment_count": 7}
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value=self._envelope(row),
        ):
            result = await tool_fns["list_organisms"](mock_ctx)
        org = result.results[0]
        assert org.partner_experiment_count == 7
        assert org.model_dump()["partner_experiment_count"] == 7

    @pytest.mark.asyncio
    async def test_partner_experiment_count_defaults_to_zero(
        self, tool_fns, mock_ctx,
    ):
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value=self._envelope(dict(self._SAMPLE_ORG)),
        ):
            result = await tool_fns["list_organisms"](mock_ctx)
        assert result.results[0].partner_experiment_count == 0

    @pytest.mark.asyncio
    async def test_zero_partner_count_on_wire(self, tool_fns, mock_ctx):
        """Explicit 0 from the api is kept on the serialized row."""
        row = {**self._SAMPLE_ORG, "partner_experiment_count": 0}
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value=self._envelope(row),
        ):
            result = await tool_fns["list_organisms"](mock_ctx)
        dumped = result.results[0].model_dump()
        assert "partner_experiment_count" in dumped
        assert dumped["partner_experiment_count"] == 0

    @pytest.mark.asyncio
    async def test_model_field_int_default_zero_after_experiment_count(
        self, tool_fns, mock_ctx,
    ):
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value=self._envelope(dict(self._SAMPLE_ORG)),
        ):
            result = await tool_fns["list_organisms"](mock_ctx)
        fields = type(result.results[0]).model_fields
        assert "partner_experiment_count" in fields
        field = fields["partner_experiment_count"]
        assert field.annotation is int
        assert field.default == 0
        names = list(fields)
        assert names.index("partner_experiment_count") == (
            names.index("experiment_count") + 1
        )


class TestListOrganismsPhase1PlumbingWrapper:
    """OrganismResult adds measured_metabolite_count per row;
    response adds by_measurement_capability binary envelope (spec §6.4)."""

    _ORG = {
        "organism_name": "Prochlorococcus MIT9301",
        "organism_type": "genome_strain",
        "genus": "Prochlorococcus", "species": "P. marinus",
        "strain": "MIT9301", "clade": "HLII", "ncbi_taxon_id": 167546,
        "gene_count": 1900, "publication_count": 5, "experiment_count": 12,
        "treatment_types": [], "omics_types": [],
        "measured_metabolite_count": 4,
    }

    @pytest.mark.asyncio
    async def test_measured_metabolite_count_per_row(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 1, "total_matching": 1,
                "returned": 1, "truncated": False, "not_found": [],
                "results": [self._ORG],
            },
        ):
            result = await tool_fns["list_organisms"](mock_ctx)
        org = result.results[0]
        assert org.measured_metabolite_count == 4

    @pytest.mark.asyncio
    async def test_envelope_has_by_measurement_capability(self, tool_fns, mock_ctx):
        """Spec §6.4: dict shape {has_metabolomics, no_metabolomics}."""
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 37, "total_matching": 37,
                "returned": 0, "truncated": True, "not_found": [],
                "by_measurement_capability": {
                    "has_metabolomics": 4, "no_metabolomics": 33,
                },
                "results": [],
            },
        ):
            result = await tool_fns["list_organisms"](
                mock_ctx, summary=True,
            )
        # The Pydantic model must surface the new envelope key.
        assert hasattr(result, "by_measurement_capability")
        cap = result.by_measurement_capability
        # Acceptable shapes: dict-like or Pydantic submodel — both expose
        # has/no_metabolomics.
        if isinstance(cap, dict):
            assert cap["has_metabolomics"] == 4
            assert cap["no_metabolomics"] == 33
        else:
            assert cap.has_metabolomics == 4
            assert cap.no_metabolomics == 33


class TestListFilterValuesPhase1PlumbingWrapper:
    """list_filter_values gains 2 new filter_type values: omics_type +
    evidence_source (spec §6.5)."""

    @pytest.mark.asyncio
    async def test_omics_type_branch_returns_8_values(self, tool_fns, mock_ctx):
        """Canonical OMICS_TYPE enum has 8 values incl. METABOLOMICS."""
        api_return = {
            "filter_type": "omics_type",
            "total_entries": 8, "returned": 8, "truncated": False,
            "results": [
                {"value": "RNASEQ", "count": 80},
                {"value": "PROTEOMICS", "count": 30},
                {"value": "METABOLOMICS", "count": 1},
                {"value": "MICROARRAY", "count": 12},
                {"value": "EXOPROTEOMICS", "count": 5},
                {"value": "VESICLE_DNASEQ", "count": 4},
                {"value": "VESICLE_PROTEOMICS", "count": 4},
                {"value": "PAIRED_RNASEQ_PROTEOME", "count": 2},
            ],
        }
        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            return_value=api_return,
        ):
            result = await tool_fns["list_filter_values"](
                mock_ctx, filter_type="omics_type",
            )
        assert result.filter_type == "omics_type"
        values = {r.value for r in result.results}
        assert "METABOLOMICS" in values
        assert len(values) == 8

    @pytest.mark.asyncio
    async def test_evidence_source_branch_returns_3_values(self, tool_fns, mock_ctx):
        api_return = {
            "filter_type": "evidence_source",
            "total_entries": 3, "returned": 3, "truncated": False,
            "results": [
                {"value": "metabolism", "count": 2188},
                {"value": "transport", "count": 1355},
                {"value": "metabolomics", "count": 107},
            ],
        }
        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            return_value=api_return,
        ):
            result = await tool_fns["list_filter_values"](
                mock_ctx, filter_type="evidence_source",
            )
        assert result.filter_type == "evidence_source"
        assert len(result.results) == 3
        values = {r.value for r in result.results}
        assert values == {"metabolism", "transport", "metabolomics"}

    def test_filter_type_literal_includes_phase1_values(self, tool_fns):
        """The Literal annotation on filter_type must enumerate the 2 new
        values (omics_type + evidence_source) so the JSON schema gates
        them at the MCP boundary (spec §6.5)."""
        import typing
        fn = tool_fns["list_filter_values"]
        hints = typing.get_type_hints(fn, include_extras=True)
        ft_hint = hints.get("filter_type")
        assert ft_hint is not None
        hint_str = str(ft_hint)
        assert "omics_type" in hint_str, (
            f"Phase 1 must add 'omics_type' to filter_type Literal; got: {hint_str}"
        )
        assert "evidence_source" in hint_str, (
            f"Phase 1 must add 'evidence_source' to filter_type Literal; got: {hint_str}"
        )


class TestListFilterValuesMultiLabelVocabsWrapper:
    """llm-review 2b.1: list_filter_values gains 5 new filter_type values —
    treatment_type, background_factors, table_scope, detection_status,
    expression_status — closed vocabularies read via _read_vocab_values."""

    @pytest.mark.asyncio
    async def test_treatment_type_branch_passes_through_applies_to(self, tool_fns, mock_ctx):
        api_return = {
            "filter_type": "treatment_type",
            "description": None, "total_entries": 3, "returned": 3, "truncated": False,
            "warnings": [],
            "results": [
                {"value": "diel", "applies_to": ["ClusteringAnalysis", "DerivedMetric"], "source": "vocabulary"},
                {"value": "iron", "applies_to": ["Experiment"], "source": "vocabulary"},
                {"value": "nitrogen", "applies_to": ["Experiment", "MetaboliteAssay"], "source": "vocabulary"},
            ],
        }
        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            return_value=api_return,
        ):
            result = await tool_fns["list_filter_values"](
                mock_ctx, filter_type="treatment_type",
            )
        assert result.filter_type == "treatment_type"
        by_value = {r.value: r for r in result.results}
        assert by_value["nitrogen"].applies_to == ["Experiment", "MetaboliteAssay"]

    @pytest.mark.asyncio
    async def test_detection_status_branch_is_edge_scoped(self, tool_fns, mock_ctx):
        api_return = {
            "filter_type": "detection_status",
            "description": None, "total_entries": 3, "returned": 3, "truncated": False,
            "warnings": [],
            "results": [
                {"value": "detected", "applies_to": ["Assay_quantifies_metabolite"], "source": "vocabulary"},
                {"value": "not_detected", "applies_to": ["Assay_quantifies_metabolite"], "source": "vocabulary"},
                {"value": "sporadic", "applies_to": ["Assay_quantifies_metabolite"], "source": "vocabulary"},
            ],
        }
        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            return_value=api_return,
        ):
            result = await tool_fns["list_filter_values"](
                mock_ctx, filter_type="detection_status",
            )
        assert result.filter_type == "detection_status"
        assert all(r.applies_to == ["Assay_quantifies_metabolite"] for r in result.results)

    def test_filter_type_literal_includes_the_five_new_values(self, tool_fns):
        """The Literal annotation on filter_type must enumerate the 5 new
        values so the JSON schema gates them at the MCP boundary."""
        import typing
        fn = tool_fns["list_filter_values"]
        hints = typing.get_type_hints(fn, include_extras=True)
        ft_hint = hints.get("filter_type")
        assert ft_hint is not None
        hint_str = str(ft_hint)
        for name in ("treatment_type", "background_factors", "table_scope",
                     "detection_status", "expression_status"):
            assert name in hint_str, (
                f"llm-review 2b.1 must add {name!r} to filter_type Literal; "
                f"got: {hint_str}"
            )


class TestListMetabolitesPhase1PlumbingWrapper:
    """MetaboliteResult adds 4 measurement pass-through fields per row;
    list_metabolites response gains by_measurement_coverage envelope (spec §6.6)."""

    _DETAIL_ROW = {
        "metabolite_id": "kegg.compound:C00031",
        "name": "D-Glucose",
        "formula": "C6H12O6",
        "elements": ["C", "H", "O"],
        "mass": 180.156,
        "catalyst_gene_count": 320,
        "organism_count": 31,
        "transporter_count": 17,
        "evidence_sources": ["metabolism", "metabolomics"],
        "chebi_id": "4167",
        "pathway_ids": ["kegg.pathway:ko00010"],
        "pathway_count": 1,
        "measured_assay_count": 4,
        "measured_paper_count": 1,
        "measured_organisms": ["Prochlorococcus MIT9301"],
        "measured_compartments": ["whole_cell"],
    }

    _API_RETURN = {
        "total_entries": 3218, "total_matching": 1,
        "top_organisms": [], "top_metabolite_pathways": [],
        "by_evidence_source": [],
        "xref_coverage": {
            "with_chebi": 0, "with_hmdb": 0, "with_mnxm": 0,
        },
        "mass_stats": {
            "mass_min": None, "mass_median": None, "mass_max": None,
        },
        "score_max": None, "score_median": None,
        # Post-api-transform shape (the api layer renames apoc.coll.frequencies
        # `{item, count}` to `{paper_count, count}` / `{compartment, count}`
        # before this dict reaches the MCP wrapper).
        "by_measurement_coverage": {
            "by_paper_count": [
                {"paper_count": 0, "count": 3111},
                {"paper_count": 1, "count": 99},
                {"paper_count": 2, "count": 8},
            ],
            "by_compartment": [
                {"compartment": "whole_cell", "count": 107},
                {"compartment": "extracellular", "count": 92},
            ],
        },
        "returned": 1, "offset": 0, "truncated": True,
        "not_found": {
            "metabolite_ids": [], "organism_names": [], "pathway_ids": [],
        },
        "results": [_DETAIL_ROW],
    }

    @pytest.mark.asyncio
    async def test_measurement_fields_per_row(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=self._API_RETURN,
        ):
            result = await tool_fns["list_metabolites"](mock_ctx)
        r = result.results[0]
        assert r.measured_assay_count == 4
        assert r.measured_paper_count == 1
        assert r.measured_organisms == ["Prochlorococcus MIT9301"]
        assert r.measured_compartments == ["whole_cell"]

    @pytest.mark.asyncio
    async def test_envelope_has_by_measurement_coverage(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=self._API_RETURN,
        ):
            result = await tool_fns["list_metabolites"](mock_ctx)
        # Pydantic-side surface: must expose the new envelope key.
        assert hasattr(result, "by_measurement_coverage")

    @pytest.mark.asyncio
    async def test_envelope_coverage_subkeys_present(self, tool_fns, mock_ctx):
        """Sub-keys: by_paper_count + by_compartment (spec §6.6)."""
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=self._API_RETURN,
        ):
            result = await tool_fns["list_metabolites"](mock_ctx)
        cov = result.by_measurement_coverage
        # Accept either dict shape or Pydantic submodel.
        if isinstance(cov, dict):
            assert "by_paper_count" in cov
            assert "by_compartment" in cov
        else:
            assert hasattr(cov, "by_paper_count")
            assert hasattr(cov, "by_compartment")


# ===========================================================================
# Phase 2 — Cross-cutting renames + filter additions (frozen spec
# 2026-05-05-phase2-cross-cutting-renames.md). Stage 1 RED — failing tests.
# ===========================================================================
# Wrapper-layer tests:
#   - Item 2: Pydantic envelope reflects renamed fields (top_metabolite_pathways
#     + per-element renames).
#   - Item 3: exclude_metabolite_ids parameter accepted on 3 wrappers (forwarded
#     to api).
#   - Item 4: direction Literal accepts 'both' on the DE wrapper.
# ===========================================================================


class TestListMetabolitesWrapperPhase2:
    """Phase 2 items 2 + 3 on list_metabolites wrapper."""

    _SAMPLE_API_RETURN = _LM_SAMPLE_API_RETURN

    @pytest.mark.asyncio
    async def test_top_metabolite_pathways_field(self, tool_fns, mock_ctx):
        """Phase 2 Item 2: ListMetabolitesResponse parses envelope with
        the renamed `top_metabolite_pathways` key + per-element renames."""
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["list_metabolites"](mock_ctx)
        # Renamed envelope field surfaces on the Pydantic model.
        assert hasattr(result, "top_metabolite_pathways")
        # Old envelope name no longer exists.
        assert not hasattr(result, "top_pathways")
        # Per-element key renames.
        entry = result.top_metabolite_pathways[0]
        assert entry.metabolite_pathway_id == "kegg.pathway:ko01100"
        assert entry.metabolite_pathway_name == "Metabolic pathways"
        # Other element keys unchanged.
        assert entry.count == 1

    @pytest.mark.asyncio
    async def test_exclude_metabolite_ids_param_forwarded(
        self, tool_fns, mock_ctx,
    ):
        """Phase 2 Item 3: wrapper forwards exclude_metabolite_ids to api."""
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["list_metabolites"](
                mock_ctx,
                exclude_metabolite_ids=[
                    "kegg.compound:C00002", "kegg.compound:C00008",
                ],
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs["exclude_metabolite_ids"] == [
            "kegg.compound:C00002", "kegg.compound:C00008",
        ]

    @pytest.mark.asyncio
    async def test_exclude_metabolite_ids_accepts_none(
        self, tool_fns, mock_ctx,
    ):
        """exclude_metabolite_ids defaults to None (no error, not forwarded
        as a positional)."""
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["list_metabolites"](mock_ctx)
        kwargs = mock_api.call_args.kwargs
        # Default forwarded as None or absent — both acceptable.
        assert kwargs.get("exclude_metabolite_ids") in (None, [])

    def test_exclude_metabolite_ids_typed_as_optional_list(self, tool_fns):
        """The wrapper signature's `exclude_metabolite_ids` annotation is
        `list[str] | None`.

        Direct call-time Pydantic validation isn't reliably enforced
        through `tool_fns` dispatch (FastMCP's `mcp.get_tool(name).fn`
        returns the raw Python function and bypasses Pydantic at
        raw-Python-dispatch time). So we pin the signature itself —
        `list[str] | None` — which is what FastMCP exposes to remote
        callers as the contract and what Pydantic enforces at the MCP
        boundary.
        """
        import types
        import typing
        fn = tool_fns["list_metabolites"]
        hints = typing.get_type_hints(fn, include_extras=True)
        annotation = hints["exclude_metabolite_ids"]
        # Annotated[list[str] | None, Field(...)] — strip Annotated.
        inner = (
            typing.get_args(annotation)[0]
            if hasattr(annotation, "__metadata__")
            else annotation
        )
        # Inner is `list[str] | None`; origin is types.UnionType (PEP 604)
        # or typing.Union for older typing.Optional forms.
        assert typing.get_origin(inner) in {types.UnionType, typing.Union}
        args = set(typing.get_args(inner))
        assert list[str] in args
        assert type(None) in args


class TestGenesByMetaboliteWrapperPhase2:
    """Phase 2 item 3 on genes_by_metabolite wrapper."""

    _SAMPLE_API_RETURN = _GBM_SAMPLE_API_RETURN

    @pytest.mark.asyncio
    async def test_exclude_metabolite_ids_param_forwarded(
        self, tool_fns, mock_ctx,
    ):
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
                exclude_metabolite_ids=["kegg.compound:C00002"],
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs["exclude_metabolite_ids"] == ["kegg.compound:C00002"]

    @pytest.mark.asyncio
    async def test_exclude_metabolite_ids_accepts_none(
        self, tool_fns, mock_ctx,
    ):
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["genes_by_metabolite"](
                mock_ctx,
                metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs.get("exclude_metabolite_ids") in (None, [])

    def test_exclude_metabolite_ids_typed_as_optional_list(self, tool_fns):
        """The wrapper signature's `exclude_metabolite_ids` annotation is
        `list[str] | None`. (Same FastMCP raw-dispatch caveat as
        list_metabolites.)
        """
        import types
        import typing
        fn = tool_fns["genes_by_metabolite"]
        hints = typing.get_type_hints(fn, include_extras=True)
        annotation = hints["exclude_metabolite_ids"]
        inner = (
            typing.get_args(annotation)[0]
            if hasattr(annotation, "__metadata__")
            else annotation
        )
        assert typing.get_origin(inner) in {types.UnionType, typing.Union}
        args = set(typing.get_args(inner))
        assert list[str] in args
        assert type(None) in args


class TestMetabolitesByGeneWrapperPhase2:
    """Phase 2 items 2 + 3 on metabolites_by_gene wrapper."""

    _SAMPLE_API_RETURN = _MBG_SAMPLE_API_RETURN

    @pytest.mark.asyncio
    async def test_top_metabolite_pathways_field(self, tool_fns, mock_ctx):
        """Phase 2 Item 2: MetabolitesByGeneResponse parses envelope with
        the renamed `top_metabolite_pathways` key + per-element renames."""
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963", "PMM0964", "PMM0965"],
                organism="Prochlorococcus MED4",
            )
        assert hasattr(result, "top_metabolite_pathways")
        assert not hasattr(result, "top_pathways")
        entry = result.top_metabolite_pathways[0]
        assert entry.metabolite_pathway_id == "kegg.pathway:ko00910"
        assert entry.metabolite_pathway_name == "Nitrogen metabolism"
        # Other element keys unchanged.
        assert entry.gene_count == 3
        assert entry.pathway_reaction_count == 23
        assert entry.pathway_metabolite_count == 35

    @pytest.mark.asyncio
    async def test_exclude_metabolite_ids_param_forwarded(
        self, tool_fns, mock_ctx,
    ):
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963"],
                organism="Prochlorococcus MED4",
                exclude_metabolite_ids=["kegg.compound:C00002"],
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs["exclude_metabolite_ids"] == ["kegg.compound:C00002"]

    @pytest.mark.asyncio
    async def test_exclude_metabolite_ids_accepts_none(
        self, tool_fns, mock_ctx,
    ):
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=["PMM0963"],
                organism="Prochlorococcus MED4",
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs.get("exclude_metabolite_ids") in (None, [])

    def test_exclude_metabolite_ids_typed_as_optional_list(self, tool_fns):
        """The wrapper signature's `exclude_metabolite_ids` annotation is
        `list[str] | None`. (Same FastMCP raw-dispatch caveat as
        list_metabolites.)
        """
        import types
        import typing
        fn = tool_fns["metabolites_by_gene"]
        hints = typing.get_type_hints(fn, include_extras=True)
        annotation = hints["exclude_metabolite_ids"]
        inner = (
            typing.get_args(annotation)[0]
            if hasattr(annotation, "__metadata__")
            else annotation
        )
        assert typing.get_origin(inner) in {types.UnionType, typing.Union}
        args = set(typing.get_args(inner))
        assert list[str] in args
        assert type(None) in args


class TestDifferentialExpressionByGeneWrapperPhase2:
    """Phase 2 item 4 on differential_expression_by_gene wrapper.

    Expand the `direction` Literal from `Literal["up", "down"] | None`
    to `Literal["up", "down", "both"] | None`.
    """

    _SAMPLE_API_RETURN = {
        "organism_name": "Prochlorococcus MED4",
        "matching_genes": 4,
        "total_matching": 6,
        "rows_by_status": {
            "significant_up": 3,
            "significant_down": 3,
            "not_significant": 0,
        },
        "median_abs_log2fc": 1.5,
        "max_abs_log2fc": 3.5,
        "experiment_count": 1,
        "rows_by_treatment_type": {"nitrogen_stress": 6},
        "rows_by_background_factors": {},
        "by_table_scope": {"all_detected_genes": 6},
        "top_categories": [],
        "experiments": [],
        "not_found": [],
        "no_expression": [],
        "filtered_out": [],
        "warnings": [],
        "not_found_experiments": [],
        "not_matched_experiments": [],
        "returned": 0,
        "truncated": True,
        "results": [],
    }

    @pytest.mark.asyncio
    async def test_direction_both_accepted(self, tool_fns, mock_ctx):
        """direction='both' is accepted by Pydantic Literal validation."""
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            result = await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4", direction="both",
            )
        # direction='both' must reach the api layer
        kwargs = mock_api.call_args.kwargs
        assert kwargs.get("direction") == "both"
        # Response model still builds
        assert result.organism_name == "Prochlorococcus MED4"

    def test_direction_literal_includes_both(self, tool_fns):
        """The wrapper signature's `direction` Literal includes 'both'.

        Inspects the FastMCP-registered function annotation: the Literal
        for the `direction` param must contain {'up', 'down', 'both'}
        after Phase 2 Item 4 lands. (Direct call-time Pydantic
        validation isn't reliably enforced through tool_fns dispatch,
        so we pin the signature itself.)
        """
        import typing
        fn = tool_fns["differential_expression_by_gene"]
        hints = typing.get_type_hints(fn, include_extras=True)
        direction_hint = hints.get("direction")
        assert direction_hint is not None
        # Walk the Annotated wrapper to extract the Literal args.
        # `direction_hint` looks like Annotated[Literal[...] | None, Field(...)].
        # Strip Annotated/Union; collect Literal arg sets.
        def _literal_values(tp):
            o = typing.get_origin(tp)
            if o is typing.Literal:
                return set(typing.get_args(tp))
            vals: set = set()
            for arg in typing.get_args(tp):
                vals.update(_literal_values(arg))
            return vals
        literal_vals = _literal_values(direction_hint)
        # Phase 2 Item 4: 'both' must be one of the accepted values.
        assert "both" in literal_vals
        # Existing values still present (no regression).
        assert "up" in literal_vals
        assert "down" in literal_vals
        # 'invalid' is NOT a Literal value.
        assert "invalid" not in literal_vals

    @pytest.mark.asyncio
    async def test_direction_up_still_accepted(self, tool_fns, mock_ctx):
        """Existing 'up' value still accepted (no regression)."""
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4", direction="up",
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs.get("direction") == "up"

    @pytest.mark.asyncio
    async def test_direction_down_still_accepted(self, tool_fns, mock_ctx):
        """Existing 'down' value still accepted (no regression)."""
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4", direction="down",
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs.get("direction") == "down"


# ---------------------------------------------------------------------------
# list_metabolite_assays — Phase 5 (RED stage; wrapper + Pydantic models
# land in GREEN stage Task 11). Mirrors TestListDerivedMetricsWrapper.
# Plan: docs/superpowers/plans/2026-05-06-list-metabolite-assays.md Task 10
# ---------------------------------------------------------------------------


class TestListMetaboliteAssaysWrapper:
    """MCP wrapper tests — calls api.list_metabolite_assays."""

    _SAMPLE_API_RETURN = {
        "total_entries": 10,
        "total_matching": 10,
        "metabolite_count_total": 768,
        "by_organism": [{"organism_name": "Prochlorococcus MIT9301", "count": 4}],
        "by_value_kind": [{"value_kind": "numeric", "count": 8}],
        "by_compartment": [{"compartment": "whole_cell", "count": 7}],
        "top_metric_types": [{"metric_type": "cellular_concentration", "count": 5}],
        "by_treatment_type": [{"treatment_type": "carbon", "count": 2}],
        "by_background_factors": [{"background_factor": "axenic", "count": 10}],
        "by_growth_phase": [],
        "by_detection_status": [
            {"detection_status": "not_detected", "count": 902},
            {"detection_status": "detected", "count": 247},
            {"detection_status": "sporadic", "count": 51},
        ],
        "score_max": None, "score_median": None,
        "returned": 0, "offset": 0, "truncated": True,
        "not_found": {
            "assay_ids": [], "metabolite_ids": [],
            "experiment_ids": [], "publication_dois": [],
        },
        "results": [],
    }

    @pytest.mark.asyncio
    async def test_summary_returns_response_envelope(self, tool_fns, mock_ctx):
        """Wrapper returns Pydantic ListMetaboliteAssaysResponse envelope."""
        with patch(
            "multiomics_explorer.api.functions.list_metabolite_assays",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["list_metabolite_assays"](mock_ctx, summary=True)
        assert result.total_entries == 10
        assert result.total_matching == 10
        assert result.metabolite_count_total == 768
        assert len(result.by_organism) == 1
        assert result.by_organism[0].organism_name == "Prochlorococcus MIT9301"
        assert result.by_organism[0].count == 4
        assert len(result.by_value_kind) == 1
        assert result.by_value_kind[0].value_kind == "numeric"
        assert len(result.by_detection_status) == 3
        # detected / sporadic / not_detected all surface on envelope
        statuses = {b.detection_status for b in result.by_detection_status}
        assert statuses == {"detected", "sporadic", "not_detected"}
        assert result.results == []

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, mock_ctx):
        """When total_matching > returned → truncated=True."""
        api_return = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 10,
            "returned": 2,
            "truncated": True,
            "results": [
                {
                    "assay_id": "metabolite_assay:msystems.01261-22:metabolites_kegg_export_9301_intracellular:cellular_concentration",
                    "name": "MIT9301 intracellular metabolite concentration",
                    "metric_type": "cellular_concentration",
                    "value_kind": "numeric",
                    "rankable": True,
                    "unit": "mol/cell",
                    "field_description": "Intracellular metabolite concentration.",
                    "organism_name": "Prochlorococcus MIT9301",
                    "experiment_id": "exp:foo",
                    "publication_doi": "10.1128/msystems.01261-22",
                    "compartment": "whole_cell",
                    "omics_type": "METABOLOMICS",
                    "treatment_type": ["carbon"],
                    "background_factors": ["axenic"],
                    "growth_phases": [],
                    "total_metabolite_count": 92,
                    "aggregation_method": "mean_across_replicates",
                    "preferred_id": "metabolite_assay_id",
                    "value_min": 0.0, "value_q1": 0.001, "value_median": 0.005,
                    "value_q3": 0.012, "value_max": 0.16,
                    "timepoints": [],
                    "detection_status_counts": [
                        {"detection_status": "detected", "count": 47},
                        {"detection_status": "not_detected", "count": 45},
                    ],
                },
                {
                    "assay_id": "metabolite_assay:pnas.2213271120:metabolites_intracellular_mit9313:cellular_concentration",
                    "name": "MIT9313 chitosan intracellular concentration",
                    "metric_type": "cellular_concentration",
                    "value_kind": "numeric",
                    "rankable": True,
                    "unit": "fg/cell",
                    "field_description": "Capovilla 2023 chitosan paper.",
                    "organism_name": "Prochlorococcus MIT9313",
                    "experiment_id": "exp:bar",
                    "publication_doi": "10.1073/pnas.2213271120",
                    "compartment": "whole_cell",
                    "omics_type": "METABOLOMICS",
                    "treatment_type": ["carbon"],
                    "background_factors": ["axenic"],
                    "growth_phases": [],
                    "total_metabolite_count": 64,
                    "aggregation_method": "mean_across_replicates",
                    "preferred_id": "metabolite_assay_id",
                    "value_min": 0.0, "value_q1": 0.0, "value_median": 0.001,
                    "value_q3": 0.01, "value_max": 0.5,
                    "timepoints": ["4 days", "6 days"],
                    "detection_status_counts": [
                        {"detection_status": "detected", "count": 27},
                        {"detection_status": "sporadic", "count": 30},
                        {"detection_status": "not_detected", "count": 7},
                    ],
                },
            ],
        }
        with patch(
            "multiomics_explorer.api.functions.list_metabolite_assays",
            return_value=api_return,
        ):
            result = await tool_fns["list_metabolite_assays"](mock_ctx, limit=2)
        assert result.returned == 2
        assert result.total_matching == 10
        assert result.truncated is True
        assert len(result.results) == 2
        # First row: detection_status_counts surfaces as typed sub-models
        first = result.results[0]
        assert first.value_kind == "numeric"
        assert first.rankable is True
        assert first.compartment == "whole_cell"
        assert len(first.detection_status_counts) == 2
        assert first.timepoints == []

    @pytest.mark.asyncio
    async def test_value_error_becomes_tool_error(self, tool_fns, mock_ctx):
        """api raises ValueError → wrapper raises ToolError."""
        with patch(
            "multiomics_explorer.api.functions.list_metabolite_assays",
            side_effect=ValueError("search_text must not be empty if provided."),
        ):
            with pytest.raises(ToolError, match="search_text must not be empty"):
                await tool_fns["list_metabolite_assays"](mock_ctx, search_text="")
        mock_ctx.warning.assert_awaited()

    @pytest.mark.asyncio
    async def test_rankable_bool_param(self, tool_fns, mock_ctx):
        """Tool accepts Python True/False for rankable; api receives same."""
        with patch(
            "multiomics_explorer.api.functions.list_metabolite_assays",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["list_metabolite_assays"](
                mock_ctx, rankable=True,
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs.get("rankable") is True

        # rankable=False also forwarded
        with patch(
            "multiomics_explorer.api.functions.list_metabolite_assays",
            return_value=self._SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["list_metabolite_assays"](
                mock_ctx, rankable=False,
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs.get("rankable") is False

    @pytest.mark.asyncio
    async def test_structured_not_found(self, tool_fns, mock_ctx):
        """not_found in response is the structured Pydantic model
        with all 4 batch-input buckets (assay_ids, metabolite_ids,
        experiment_ids, publication_dois) — parent §11 Conv B / §13.6."""
        api_return = {
            **self._SAMPLE_API_RETURN,
            "not_found": {
                "assay_ids": ["nonexistent_assay_id"],
                "metabolite_ids": ["kegg.compound:C99999"],
                "experiment_ids": ["bogus_exp"],
                "publication_dois": ["10.x/bogus"],
            },
        }
        with patch(
            "multiomics_explorer.api.functions.list_metabolite_assays",
            return_value=api_return,
        ):
            result = await tool_fns["list_metabolite_assays"](mock_ctx)
        assert result.not_found.assay_ids == ["nonexistent_assay_id"]
        assert result.not_found.metabolite_ids == ["kegg.compound:C99999"]
        assert result.not_found.experiment_ids == ["bogus_exp"]
        assert result.not_found.publication_dois == ["10.x/bogus"]


# ---------------------------------------------------------------------------
# Phase 5 metabolites-by-assay slice — 3 tools
# Tool 1: metabolites_by_quantifies_assay (numeric drill-down)
# Tool 2: metabolites_by_flags_assay (boolean drill-down)
# Tool 3: assays_by_metabolite (polymorphic reverse-lookup)
# ---------------------------------------------------------------------------
class TestMetabolitesByQuantifiesAssayWrapper:
    """MCP wrapper tests — calls api.metabolites_by_quantifies_assay (slice spec §4)."""

    _SAMPLE_API_RETURN = {
        "results": [],
        "total_matching": 64,
        "by_detection_status": [
            {"detection_status": "not_detected", "count": 48},
            {"detection_status": "detected", "count": 16},
        ],
        "by_metric_bucket": [{"bucket": "low", "count": 32}],
        "by_assay": [{"assay_id": "a1", "count": 64}],
        "by_compartment": [{"compartment": "whole_cell", "count": 64}],
        "by_organism": [{"organism_name": "Prochlorococcus MIT9313", "count": 64}],
        "by_metric": [],
        "excluded_assays": [],
        "warnings": [],
        "not_found": {
            "assay_ids": [],
            "metabolite_ids": [],
            "experiment_ids": [],
            "publication_dois": [],
        },
        "returned": 0,
        "truncated": True,
        "offset": 0,
    }

    def test_registered(self, tool_fns):
        assert "metabolites_by_quantifies_assay" in tool_fns

    @pytest.mark.asyncio
    async def test_empty_assay_ids_raises_tool_error(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_quantifies_assay",
            side_effect=ValueError("assay_ids must not be empty"),
        ):
            with pytest.raises(ToolError, match="assay_ids"):
                await tool_fns["metabolites_by_quantifies_assay"](
                    mock_ctx, assay_ids=[])

    @pytest.mark.asyncio
    async def test_response_model_validates_typical_envelope(
            self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_quantifies_assay",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["metabolites_by_quantifies_assay"](
                mock_ctx, assay_ids=["a1"], summary=True)
        assert result.total_matching == 64
        assert len(result.by_detection_status) == 2
        assert result.by_detection_status[0].detection_status == "not_detected"
        assert result.results == []


class TestMetabolitesByFlagsAssayWrapper:
    """MCP wrapper tests — calls api.metabolites_by_flags_assay (slice spec §5)."""

    _SAMPLE_API_RETURN = {
        "results": [],
        "total_matching": 93,
        "by_value": [
            {"flag_value": False, "count": 58},
            {"flag_value": True, "count": 35},
        ],
        "by_assay": [{"assay_id": "a1", "count": 93}],
        "by_compartment": [{"compartment": "whole_cell", "count": 93}],
        "by_organism": [{"organism_name": "Prochlorococcus MIT9301", "count": 93}],
        "by_metric": [],
        "excluded_assays": [],
        "warnings": [],
        "not_found": {
            "assay_ids": [],
            "metabolite_ids": [],
            "experiment_ids": [],
            "publication_dois": [],
        },
        "returned": 0,
        "truncated": True,
        "offset": 0,
    }

    def test_registered(self, tool_fns):
        assert "metabolites_by_flags_assay" in tool_fns

    @pytest.mark.asyncio
    async def test_empty_assay_ids_raises_tool_error(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_flags_assay",
            side_effect=ValueError("assay_ids must not be empty"),
        ):
            with pytest.raises(ToolError, match="assay_ids"):
                await tool_fns["metabolites_by_flags_assay"](
                    mock_ctx, assay_ids=[])

    @pytest.mark.asyncio
    async def test_response_model_validates_typical_envelope(
            self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_flags_assay",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["metabolites_by_flags_assay"](
                mock_ctx, assay_ids=["a1"], summary=True)
        assert result.total_matching == 93
        assert len(result.by_value) == 2
        assert result.results == []


class TestAssaysByMetaboliteWrapper:
    """MCP wrapper tests — calls api.assays_by_metabolite (slice spec §6)."""

    _SAMPLE_API_RETURN = {
        "results": [],
        "total_matching": 20,
        "by_evidence_kind": [
            {"evidence_kind": "quantifies", "count": 18},
            {"evidence_kind": "flags", "count": 2},
        ],
        "by_organism": [{"organism_name": "Prochlorococcus MIT9313", "count": 18}],
        "by_compartment": [{"compartment": "whole_cell", "count": 20}],
        "by_assay": [{"assay_id": "a1", "count": 18}],
        "by_detection_status": [{"detection_status": "detected", "count": 12}],
        "by_flag_value": [{"flag_value": True, "count": 2}],
        "metabolites_with_evidence": ["kegg.compound:C00074"],
        "metabolites_without_evidence": [],
        "metabolites_matched": 1,
        "not_found": [],
        "not_matched": [],
        "returned": 0,
        "truncated": True,
        "offset": 0,
    }

    def test_registered(self, tool_fns):
        assert "assays_by_metabolite" in tool_fns

    @pytest.mark.asyncio
    async def test_empty_metabolite_ids_raises_tool_error(
            self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.assays_by_metabolite",
            side_effect=ValueError("metabolite_ids must not be empty"),
        ):
            with pytest.raises(ToolError, match="metabolite_ids"):
                await tool_fns["assays_by_metabolite"](
                    mock_ctx, metabolite_ids=[])

    @pytest.mark.asyncio
    async def test_response_model_validates_typical_envelope(
            self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.assays_by_metabolite",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["assays_by_metabolite"](
                mock_ctx, metabolite_ids=["kegg.compound:C00074"], summary=True)
        assert result.total_matching == 20
        # Flat not_found per parent §13.6 (single-batch reverse-lookup)
        assert isinstance(result.not_found, list)
        assert result.metabolites_matched == 1


# ---------------------------------------------------------------------------
# gene_aa_sequence
# ---------------------------------------------------------------------------
class TestGeneAaSequenceWrapper:
    _SAMPLE_API_RETURN = {
        "total_matching": 2,
        "returned": 2,
        "truncated": False,
        "by_organism": [{"organism_name": "Alteromonas macleodii HOT1A3", "count": 2}],
        "sequence_length_stats": {
            "count": 2, "min": 178, "q1": 178.0, "median": 178.0,
            "q3": 487.0, "max": 487, "mean": 332.5,
        },
        "not_found": [],
        "not_matched": [],
        "fasta": "",
        "results": [
            {"locus_tag": "ACZ81_08855", "organism_name": "Alteromonas macleodii HOT1A3",
             "gene_name": None, "product": "hypothetical protein",
             "protein_id": "WP_001", "sequence_length": 178, "sequence": "M" * 178},
            {"locus_tag": "ACZ81_08860", "organism_name": "Alteromonas macleodii HOT1A3",
             "gene_name": "dnaN", "product": "DNA polymerase III subunit beta",
             "protein_id": "WP_002", "sequence_length": 487, "sequence": "M" * 487},
        ],
    }

    @pytest.mark.asyncio
    async def test_returns_response_envelope(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_aa_sequence",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["gene_aa_sequence"](
                mock_ctx, locus_tags=["ACZ81_08855", "ACZ81_08860"],
            )
        assert result.total_matching == 2
        assert result.returned == 2
        assert result.truncated is False
        assert len(result.results) == 2
        r = result.results[0]
        assert r.locus_tag == "ACZ81_08855"
        assert r.sequence_length == 178

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, mock_ctx):
        data = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 0,
            "returned": 0,
            "by_organism": [],
            "not_found": ["NOTAREAL"],
            "results": [],
        }
        with patch(
            "multiomics_explorer.api.functions.gene_aa_sequence",
            return_value=data,
        ):
            result = await tool_fns["gene_aa_sequence"](
                mock_ctx, locus_tags=["NOTAREAL"],
            )
        assert result.results == []
        assert result.returned == 0
        assert "NOTAREAL" in result.not_found

    @pytest.mark.asyncio
    async def test_zero_match_none_stats_no_crash(self, tool_fns, mock_ctx):
        """Zero-match all-None sequence_length_stats must validate (nullable fields),
        not raise ToolError. Regression guard for the empty-batch BLOCKER."""
        data = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 0, "returned": 0, "by_organism": [],
            "sequence_length_stats": {
                "count": 0, "min": None, "q1": None, "median": None,
                "q3": None, "max": None, "mean": None,
            },
            "not_found": ["NOTAREAL"], "results": [],
        }
        with patch(
            "multiomics_explorer.api.functions.gene_aa_sequence",
            return_value=data,
        ):
            result = await tool_fns["gene_aa_sequence"](
                mock_ctx, locus_tags=["NOTAREAL"],
            )
        assert result.sequence_length_stats.count == 0
        assert result.sequence_length_stats.min is None
        assert result.sequence_length_stats.median is None
        assert result.results == []

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_aa_sequence",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["gene_aa_sequence"](
                mock_ctx,
                locus_tags=["ACZ81_08860"],
                fasta=True,
                summary=False,
                limit=10,
                offset=5,
            )
        mock_api.assert_called_once()
        call = mock_api.call_args
        assert call.args[0] == ["ACZ81_08860"]
        assert call.kwargs["fasta"] is True
        assert call.kwargs["summary"] is False
        assert call.kwargs["limit"] == 10
        assert call.kwargs["offset"] == 5

    @pytest.mark.asyncio
    async def test_fasta_blob_surfaced(self, tool_fns, mock_ctx):
        data = {
            **self._SAMPLE_API_RETURN,
            "fasta": ">ACZ81_08860 Alteromonas macleodii HOT1A3|WP_002|DNA polymerase III subunit beta\nMMM",
            "results": [
                {**self._SAMPLE_API_RETURN["results"][0], "sequence": None},
                {**self._SAMPLE_API_RETURN["results"][1], "sequence": None},
            ],
        }
        with patch(
            "multiomics_explorer.api.functions.gene_aa_sequence",
            return_value=data,
        ):
            result = await tool_fns["gene_aa_sequence"](
                mock_ctx, locus_tags=["ACZ81_08855", "ACZ81_08860"], fasta=True,
            )
        assert result.fasta.startswith(">ACZ81_08860")
        for r in result.results:
            assert r.sequence is None

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, mock_ctx):
        data = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 10,
            "returned": 2,
            "truncated": True,
        }
        with patch(
            "multiomics_explorer.api.functions.gene_aa_sequence",
            return_value=data,
        ):
            result = await tool_fns["gene_aa_sequence"](
                mock_ctx, locus_tags=["ACZ81_08860"],
            )
        assert result.total_matching == 10
        assert result.returned == 2
        assert result.truncated is True

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_aa_sequence",
            side_effect=ValueError("locus_tags must not be empty"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["gene_aa_sequence"](mock_ctx, locus_tags=[])

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "locus_tags, expected_limit",
        [
            (["ACZ81_08860"], 25),
            (["ACZ81_08860", "ACZ81_08855"], 25),
            ([f"ACZ81_{i:05d}" for i in range(30)], 30),
        ],
    )
    async def test_default_limit_resolved_from_batch_size(
        self, tool_fns, mock_ctx, locus_tags, expected_limit,
    ):
        """limit=None (default) resolves to max(25, len(locus_tags))
        (llm-review 2b.2)."""
        with patch(
            "multiomics_explorer.api.functions.gene_aa_sequence",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["gene_aa_sequence"](mock_ctx, locus_tags=locus_tags)
        mock_api.assert_called_once()
        assert mock_api.call_args.kwargs["limit"] == expected_limit


# ---------------------------------------------------------------------------
# gene_neighbors
# ---------------------------------------------------------------------------
class TestGeneNeighborsWrapper:
    _SAMPLE_API_RETURN = {
        "total_matching": 2,
        "returned": 2,
        "truncated": False,
        "anchors": [
            {"locus_tag": "ACZ81_08860", "organism_name": "Alteromonas macleodii HOT1A3",
             "contig": "contig1", "start": 1000, "end": 1500, "strand": "+",
             "product": "DNA polymerase III subunit beta",
             "neighbors_returned": 2, "dropped_null_strand": 0},
        ],
        "by_organism": [{"organism_name": "Alteromonas macleodii HOT1A3", "count": 2}],
        "not_found": [],
        "not_matched": [],
        "warnings": [],
        "results": [
            {"anchor_locus_tag": "ACZ81_08860", "neighbor_locus_tag": "ACZ81_08850",
             "rank_offset": -1, "bp_gap": 10, "strand": "+", "same_strand": True,
             "product": "hypothetical protein", "gene_name": None, "gene_category": "unknown"},
            {"anchor_locus_tag": "ACZ81_08860", "neighbor_locus_tag": "ACZ81_08870",
             "rank_offset": 1, "bp_gap": 335, "strand": "-", "same_strand": False,
             "product": "hypothetical protein", "gene_name": None, "gene_category": "unknown"},
        ],
    }

    @pytest.mark.asyncio
    async def test_returns_response_envelope(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_neighbors",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["gene_neighbors"](
                mock_ctx, locus_tags=["ACZ81_08860"],
            )
        assert result.total_matching == 2
        assert result.returned == 2
        assert result.truncated is False
        assert len(result.results) == 2
        r = result.results[0]
        assert r.anchor_locus_tag == "ACZ81_08860"
        assert r.neighbor_locus_tag == "ACZ81_08850"
        assert r.rank_offset == -1
        assert r.bp_gap == 10
        assert r.same_strand is True
        assert len(result.anchors) == 1
        assert result.anchors[0].locus_tag == "ACZ81_08860"

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, mock_ctx):
        data = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 0,
            "returned": 0,
            "anchors": [],
            "by_organism": [],
            "not_found": ["NOTAREAL"],
            "results": [],
        }
        with patch(
            "multiomics_explorer.api.functions.gene_neighbors",
            return_value=data,
        ):
            result = await tool_fns["gene_neighbors"](
                mock_ctx, locus_tags=["NOTAREAL"],
            )
        assert result.results == []
        assert result.returned == 0
        assert "NOTAREAL" in result.not_found

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_neighbors",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["gene_neighbors"](
                mock_ctx,
                locus_tags=["ACZ81_08860"],
                window=3,
                max_bp_distance=400,
                same_strand=True,
                summary=False,
                limit=10,
            )
        mock_api.assert_called_once()
        call = mock_api.call_args
        assert call.args[0] == ["ACZ81_08860"]
        assert call.kwargs["window"] == 3
        assert call.kwargs["max_bp_distance"] == 400
        assert call.kwargs["same_strand"] is True
        assert call.kwargs["summary"] is False
        assert call.kwargs["limit"] == 10

    @pytest.mark.asyncio
    async def test_not_matched_and_warnings_surfaced(self, tool_fns, mock_ctx):
        data = {
            **self._SAMPLE_API_RETURN,
            "not_matched": ["SYNW1755"],
            "warnings": ["same_strand requested but anchor ACZ81_08865 has null strand; returned unfiltered"],
        }
        with patch(
            "multiomics_explorer.api.functions.gene_neighbors",
            return_value=data,
        ):
            result = await tool_fns["gene_neighbors"](
                mock_ctx, locus_tags=["ACZ81_08860", "SYNW1755"], same_strand=True,
            )
        assert "SYNW1755" in result.not_matched
        assert len(result.warnings) == 1

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, mock_ctx):
        data = {
            **self._SAMPLE_API_RETURN,
            "total_matching": 10,
            "returned": 2,
            "truncated": True,
        }
        with patch(
            "multiomics_explorer.api.functions.gene_neighbors",
            return_value=data,
        ):
            result = await tool_fns["gene_neighbors"](
                mock_ctx, locus_tags=["ACZ81_08860"],
            )
        assert result.total_matching == 10
        assert result.returned == 2
        assert result.truncated is True

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_neighbors",
            side_effect=ValueError("locus_tags must not be empty"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["gene_neighbors"](mock_ctx, locus_tags=[])

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "locus_tags, window, expected_limit",
        [
            (["ACZ81_08860"], 5, 25),  # 1 anchor * (2*5+1)=11, floor of 25 wins
            (["ACZ81_08860", "ACZ81_08855"], 5, 25),  # 2*11=22, still under floor
            ([f"ACZ81_{i:05d}" for i in range(5)], 5, 55),  # 5*11=55, batch wins
            (["ACZ81_08860"], 1, 25),  # window=1 -> K=3, floor still wins
        ],
    )
    async def test_default_limit_resolved_from_batch_size_and_window(
        self, tool_fns, mock_ctx, locus_tags, window, expected_limit,
    ):
        """limit=None (default) resolves to
        max(25, len(locus_tags) * (2*window + 1)) — the natural neighbor
        fan-out per anchor (llm-review 2b.2)."""
        with patch(
            "multiomics_explorer.api.functions.gene_neighbors",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["gene_neighbors"](
                mock_ctx, locus_tags=locus_tags, window=window,
            )
        mock_api.assert_called_once()
        assert mock_api.call_args.kwargs["limit"] == expected_limit


class TestOntologyLiteralAcceptsPsortbSignalp:
    """The closed Literal[...] enums on the 5 ontology wrappers must accept
    'subcellular_localization' and 'signal_peptide_type'. Mirrors
    TestOntologyLiteralAcceptsTcdbCazy."""

    @staticmethod
    def _ontology_hint_str(tool_fns, tool_name: str) -> str:
        import typing
        fn = tool_fns[tool_name]
        hints = typing.get_type_hints(fn, include_extras=True)
        ontology_hint = hints.get("ontology")
        assert ontology_hint is not None, (
            f"ontology parameter not found in type hints for {tool_name}"
        )
        return str(ontology_hint)

    def test_genes_by_ontology_literal_includes_new_keys(self, tool_fns):
        hint_str = self._ontology_hint_str(tool_fns, "genes_by_ontology")
        assert "'subcellular_localization'" in hint_str
        assert "'signal_peptide_type'" in hint_str

    def test_gene_ontology_terms_literal_includes_new_keys(self, tool_fns):
        hint_str = self._ontology_hint_str(tool_fns, "gene_ontology_terms")
        assert "'subcellular_localization'" in hint_str
        assert "'signal_peptide_type'" in hint_str

    def test_ontology_landscape_literal_includes_new_keys(self, tool_fns):
        hint_str = self._ontology_hint_str(tool_fns, "ontology_landscape")
        assert "'subcellular_localization'" in hint_str
        assert "'signal_peptide_type'" in hint_str

    def test_pathway_enrichment_literal_includes_new_keys(self, tool_fns):
        hint_str = self._ontology_hint_str(tool_fns, "pathway_enrichment")
        assert "'subcellular_localization'" in hint_str
        assert "'signal_peptide_type'" in hint_str

    def test_cluster_enrichment_literal_includes_new_keys(self, tool_fns):
        hint_str = self._ontology_hint_str(tool_fns, "cluster_enrichment")
        assert "'subcellular_localization'" in hint_str
        assert "'signal_peptide_type'" in hint_str

    def test_search_ontology_literal_includes_new_keys(self, tool_fns):
        hint_str = self._ontology_hint_str(tool_fns, "search_ontology")
        assert "'subcellular_localization'" in hint_str
        assert "'signal_peptide_type'" in hint_str


class TestEdgePropFieldsOnRowModels:
    """The GenesByOntologyResult and OntologyTermRow Pydantic classes
    must carry the 4 optional edge-prop fields (default=None, sparse)."""

    def test_genes_by_ontology_result_has_edge_prop_fields(self):
        from multiomics_explorer.mcp_server.tools import register_tools
        import inspect
        src = inspect.getsource(register_tools)
        idx = src.index("class GenesByOntologyResult(SparseRow):")
        end_idx = src.index("class OntologyCategoryBreakdown(BaseModel):", idx)
        section = src[idx:end_idx]
        assert "localization_score:" in section, (
            "localization_score must be a field on GenesByOntologyResult"
        )
        assert "signal_peptide_probability:" in section
        assert "signal_peptide_cleavage_site:" in section
        assert "signal_peptide_cleavage_probability:" in section

    def test_ontology_term_row_has_edge_prop_fields(self):
        from multiomics_explorer.mcp_server.tools import register_tools
        import inspect
        src = inspect.getsource(register_tools)
        idx = src.index("class OntologyTermRow(SparseRow):")
        end_idx = src.index("class OntologyTypeBreakdown(BaseModel):", idx)
        section = src[idx:end_idx]
        assert "localization_score:" in section
        assert "signal_peptide_probability:" in section
        assert "signal_peptide_cleavage_site:" in section
        assert "signal_peptide_cleavage_probability:" in section


class TestExpectedToolsUnchangedForPsortbSignalp:
    """Adding subcellular_localization/signal_peptide_type as ontology
    dimensions does NOT add new tool entries."""

    def test_no_new_tools_added(self, tool_fns):
        assert "subcellular_localization" not in tool_fns
        assert "signal_peptide_type" not in tool_fns
        assert "psortb" not in tool_fns
        assert "signalp" not in tool_fns

    def test_expected_tools_size_unchanged_at_40(self):
        # No new tool — only ontology surface refresh.
        # Bumped 39 → 40 by kg_release_info (KG compatibility check tool).
        # Bumped 40 → 41 by discussed_by_publication (literature-index forward
        # tool; its 3 sibling extensions add fields only, no new tool).
        # Bumped 41 → 42 by ontology_term_details (annotation-trust surface
        # PR 3b — term-side drill-down, legitimate new MCP tool).
        # Bumped 42 → 43 by kegg_module_completeness (KEGG module
        # completeness per organism, legitimate new MCP tool).
        assert len(EXPECTED_TOOLS) == 45, (  # 44 -> 45: gene_set_enrichment (43 -> 44: de_table_qc)
            f"EXPECTED_TOOLS unexpectedly has {len(EXPECTED_TOOLS)} entries; "
            "psortb/signalp adds NO new tools (Mode-B ontology surface refresh); "
            "kg_release_info legitimately adds one."
        )


class TestKGReleaseInfoTool:
    """Layer-3 wrapper for kg_release_info — Pydantic shape validation."""

    def _ok_report(self):
        return {
            "verdict": "ok",
            "explorer_version": "0.1.0a1",
            "kg": {
                "version": "0.1.0",
                "built_at": "2026-06-02T00:00:00Z",
                "mcp_min_version": "0.0.1",
                "git_sha_short": "deadbee",
                "git_branch": "main",
                "gene_count": 100,
                "experiment_count": 5,
                "paper_count": 3,
                "organism_count": 2,
                "expression_edge_count": 500,
                "release_notes_url": None,
            },
            "asserts": [
                {"name": "version_compat", "kind": "version_compat", "passed": True, "detail": None},
            ],
            "summary": "OK: explorer 0.1.0a1 satisfies KG mcp_min_version 0.0.1; 1/1 asserts pass.",
        }

    def test_response_validates_ok_shape(self):
        from multiomics_explorer.mcp_server.tools import KGReleaseInfoResponse
        response = KGReleaseInfoResponse(**self._ok_report())
        assert response.verdict == "ok"
        assert response.kg.version == "0.1.0"
        assert len(response.asserts) == 1

    def test_response_validates_warn_shape(self):
        from multiomics_explorer.mcp_server.tools import KGReleaseInfoResponse
        report = self._ok_report()
        report["verdict"] = "warn"
        report["asserts"] = [
            {"name": "version_compat", "kind": "version_compat", "passed": False,
             "detail": "Explorer 0.1.0a1 < KG mcp_min_version 99.99.99 (PEP 440)."},
        ]
        response = KGReleaseInfoResponse(**report)
        assert response.verdict == "warn"
        assert response.asserts[0].passed is False

    def test_response_validates_unknown_shape(self):
        from multiomics_explorer.mcp_server.tools import KGReleaseInfoResponse
        unknown = {
            "verdict": "unknown",
            "explorer_version": "0.1.0a1",
            "kg": {},  # all defaults to None
            "asserts": [],
            "summary": "UNKNOWN: Schema_info node not found.",
        }
        response = KGReleaseInfoResponse(**unknown)
        assert response.verdict == "unknown"
        assert response.kg.version is None
        assert response.asserts == []

    def test_response_rejects_unknown_verdict(self):
        from pydantic import ValidationError
        from multiomics_explorer.mcp_server.tools import KGReleaseInfoResponse
        bad = self._ok_report()
        bad["verdict"] = "bogus"
        with pytest.raises(ValidationError):
            KGReleaseInfoResponse(**bad)

    def test_kg_identity_carries_change_list_fields(self):
        """KGIdentity accepts the optional preflight change-list strings."""
        from multiomics_explorer.mcp_server.tools import KGReleaseInfoResponse
        report = self._ok_report()
        report["kg"]["release_highlights"] = "- Publication discusses-edges"
        report["kg"]["breaking_changes"] = "- annotation_quality redefined"
        response = KGReleaseInfoResponse(**report)
        assert response.kg.release_highlights == "- Publication discusses-edges"
        assert response.kg.breaking_changes == "- annotation_quality redefined"

    def test_kg_identity_change_list_fields_default_none(self):
        """Absent on dev builds -> default None, no validation error."""
        from multiomics_explorer.mcp_server.tools import KGReleaseInfoResponse
        response = KGReleaseInfoResponse(**self._ok_report())
        assert response.kg.release_highlights is None
        assert response.kg.breaking_changes is None

    def test_kg_identity_carries_deployment_role(self):
        """KGIdentity echoes the KG's self-declared deployment_role."""
        from multiomics_explorer.mcp_server.tools import KGReleaseInfoResponse
        report = self._ok_report()
        report["kg"]["deployment_role"] = "local-dev"
        response = KGReleaseInfoResponse(**report)
        assert response.kg.deployment_role == "local-dev"

    def test_kg_identity_deployment_role_defaults_none(self):
        """Absent (legacy KG) -> default None, rendered as unknown, no error."""
        from multiomics_explorer.mcp_server.tools import KGReleaseInfoResponse
        response = KGReleaseInfoResponse(**self._ok_report())
        assert response.kg.deployment_role is None


class TestKGReleaseInfoDataSourcesWrapper:
    """kg_release_info `data_sources` on the response model
    (docs/tool-specs/kg-release-info-data-sources.md)."""

    _SOURCES = [
        {"source": "cyanorak", "name": "Cyanorak", "version": "2.1",
         "scope": "organism_restricted", "url": "https://cyanorak.sb-roscoff.fr",
         "dois": ["10.1093/nar/gkaa958"]},
        {"source": "kegg", "name": "KEGG", "version": None, "scope": "global",
         "url": "https://www.kegg.jp", "dois": ["10.1093/nar/gkae909"]},
    ]

    def test_data_source_info_fields(self):
        from multiomics_explorer.mcp_server.tools import DataSourceInfo
        assert set(DataSourceInfo.model_fields) == {
            "source", "name", "version", "scope", "url", "dois", "citations"}

    def test_response_validates_with_data_sources(self):
        from multiomics_explorer.mcp_server.tools import (
            DataSourceInfo, KGReleaseInfoResponse,
        )
        report = TestKGReleaseInfoTool()._ok_report()
        report["data_sources"] = [dict(s) for s in self._SOURCES]
        response = KGReleaseInfoResponse(**report)
        assert len(response.data_sources) == 2
        assert all(isinstance(d, DataSourceInfo) for d in response.data_sources)
        assert response.data_sources[0].source == "cyanorak"
        assert response.data_sources[0].dois == ["10.1093/nar/gkaa958"]
        assert response.data_sources[1].version is None
        assert response.data_sources[0].citations == []

    def test_source_without_name_validates(self):
        from multiomics_explorer.mcp_server.tools import KGReleaseInfoResponse
        report = TestKGReleaseInfoTool()._ok_report()
        report["data_sources"] = [{"source": "x", "name": None, "version": None,
                                   "scope": None, "url": None, "dois": []}]
        assert KGReleaseInfoResponse(**report).data_sources[0].name is None

    def test_response_data_sources_default_empty(self):
        from multiomics_explorer.mcp_server.tools import KGReleaseInfoResponse
        response = KGReleaseInfoResponse(**TestKGReleaseInfoTool()._ok_report())
        assert response.data_sources == []

    def test_response_validates_empty_data_sources(self):
        from multiomics_explorer.mcp_server.tools import KGReleaseInfoResponse
        report = TestKGReleaseInfoTool()._ok_report()
        report["data_sources"] = []
        assert KGReleaseInfoResponse(**report).data_sources == []

    def test_data_sources_in_dump(self):
        from multiomics_explorer.mcp_server.tools import KGReleaseInfoResponse
        report = TestKGReleaseInfoTool()._ok_report()
        report["data_sources"] = [dict(s) for s in self._SOURCES]
        dumped = KGReleaseInfoResponse(**report).model_dump()
        assert [d["source"] for d in dumped["data_sources"]] == ["cyanorak", "kegg"]


# ===========================================================================
# Publication "discusses" literature-index surface
# (docs/tool-specs/publication-discusses-surface.md)
# ===========================================================================


class TestDiscussedByPublicationWrapper:
    """New tool wrapper: discussed_by_publication. Polymorphic rows (gene +
    kegg_pathway via union padding). Pydantic response model
    DiscussedByPublicationResponse."""

    _SAMPLE_API_RETURN = {
        "total_entries": 4,
        "total_matching": 4,
        "returned": 2,
        "offset": 0,
        "truncated": True,
        "by_entity_kind": [{"entity_kind": "gene", "count": 3},
                           {"entity_kind": "kegg_pathway", "count": 1}],
        "by_prominence": [{"prominence": "central", "count": 2},
                          {"prominence": "peripheral", "count": 2}],
        "top_kegg_pathways": [
            {"id": "kegg.pathway:ko00710", "name": "Carbon fixation", "n": 1}],
        "top_publications": [
            {"doi": "10.1038/ismej.2016.70", "title": "Paper A", "n": 4}],
        "not_found": [],
        "not_matched": [],
        "results": [
            {"doi": "10.1038/ismej.2016.70", "entity_kind": "gene",
             "entity_id": "PMT1030", "entity_name": "psbA",
             "organism_name": "Prochlorococcus MED4", "prominence": "central"},
            {"doi": "10.1038/ismej.2016.70", "entity_kind": "kegg_pathway",
             "entity_id": "kegg.pathway:ko00710", "entity_name": "Carbon fixation",
             "organism_name": None, "prominence": "peripheral"},
        ],
    }

    @pytest.mark.asyncio
    async def test_returns_response_model(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.discussed_by_publication",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["discussed_by_publication"](
                mock_ctx, publication_dois=["10.1038/ismej.2016.70"],
            )
        assert result.total_entries == 4
        assert result.total_matching == 4
        assert result.returned == 2
        assert result.truncated is True
        assert len(result.results) == 2
        r = result.results[0]
        assert r.doi == "10.1038/ismej.2016.70"
        assert r.entity_kind == "gene"
        assert r.entity_id == "PMT1030"
        assert r.prominence == "central"

    @pytest.mark.asyncio
    async def test_pathway_row_organism_none(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.discussed_by_publication",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["discussed_by_publication"](
                mock_ctx, publication_dois=["10.1038/ismej.2016.70"],
            )
        pathway = [r for r in result.results if r.entity_kind == "kegg_pathway"][0]
        assert pathway.organism_name is None

    @pytest.mark.asyncio
    async def test_envelope_rollups(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.discussed_by_publication",
            return_value=self._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["discussed_by_publication"](
                mock_ctx, publication_dois=["10.1038/ismej.2016.70"],
            )
        assert result.by_entity_kind is not None
        assert result.by_prominence is not None
        assert result.top_kegg_pathways is not None
        assert result.top_publications is not None

    @pytest.mark.asyncio
    async def test_not_found_and_not_matched(self, tool_fns, mock_ctx):
        data = {**self._SAMPLE_API_RETURN,
                "not_found": ["10.0/missing"], "not_matched": ["10.1/empty"]}
        with patch(
            "multiomics_explorer.api.functions.discussed_by_publication",
            return_value=data,
        ):
            result = await tool_fns["discussed_by_publication"](
                mock_ctx, publication_dois=["10.1038/ismej.2016.70"],
            )
        assert "10.0/missing" in result.not_found
        assert "10.1/empty" in result.not_matched

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.discussed_by_publication",
            return_value={**self._SAMPLE_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["discussed_by_publication"](
                mock_ctx,
                publication_dois=["10.1038/ismej.2016.70"],
                entity_kind="gene",
                prominence="central",
                summary=False,
                verbose=True,
                limit=10,
                offset=5,
            )
        mock_api.assert_called_once()
        call = mock_api.call_args
        assert call.kwargs["entity_kind"] == "gene"
        assert call.kwargs["prominence"] == "central"
        assert call.kwargs["verbose"] is True
        assert call.kwargs["limit"] == 10
        assert call.kwargs["offset"] == 5

    @pytest.mark.asyncio
    async def test_verbose_row_carries_evidence(self, tool_fns, mock_ctx):
        data = {
            **self._SAMPLE_API_RETURN,
            "results": [
                {"doi": "10.1038/ismej.2016.70", "entity_kind": "gene",
                 "entity_id": "PMT1030", "entity_name": "psbA",
                 "organism_name": "Prochlorococcus MED4", "prominence": "central",
                 "evidence": "psbA is the model gene"},
            ],
            "returned": 1,
        }
        with patch(
            "multiomics_explorer.api.functions.discussed_by_publication",
            return_value=data,
        ):
            result = await tool_fns["discussed_by_publication"](
                mock_ctx, publication_dois=["10.1038/ismej.2016.70"], verbose=True,
            )
        assert result.results[0].evidence == "psbA is the model gene"

    @pytest.mark.asyncio
    async def test_value_error_raises_tool_error(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.discussed_by_publication",
            side_effect=ValueError("publication_dois must not be empty"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["discussed_by_publication"](
                    mock_ctx, publication_dois=[],
                )

    @pytest.mark.asyncio
    async def test_unexpected_error_raises_tool_error(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.discussed_by_publication",
            side_effect=RuntimeError("boom"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["discussed_by_publication"](
                    mock_ctx, publication_dois=["10.1/x"],
                )


class TestDiscussedPublicationRefModel:
    """Shared submodel DiscussedPublicationRef (doi, prominence, evidence),
    reused by gene_overview + search_ontology verbose discussed lists."""

    def test_model_importable_and_shape(self):
        from multiomics_explorer.mcp_server.tools import DiscussedPublicationRef
        ref = DiscussedPublicationRef(
            doi="10.1038/ismej.2016.70", prominence="central",
            evidence="psbA is the model gene",
        )
        assert ref.doi == "10.1038/ismej.2016.70"
        assert ref.prominence == "central"
        assert ref.evidence == "psbA is the model gene"


class TestGeneOverviewWrapperDiscusses:
    """Extension 1: gene_overview response gains per-row
    discussed_in_publication_count + discussed_in_publications, envelope
    has_discussed + top_discussing_publications."""

    def _api_return(self, verbose=False):
        row = {
            "locus_tag": "PMT1030", "gene_name": "psbA", "product": "PSII",
            "gene_category": "Photosynthesis", "annotation_quality": 3,
            "organism_name": "Prochlorococcus MED4",
            "annotation_types": [], "annotation_state": "informative_multi",
            "informative_annotation_types": [],
            "expression_edge_count": 0,
            "significant_up_count": 0, "significant_down_count": 0,
            "closest_ortholog_group_size": 1, "closest_ortholog_genera": [],
            "cluster_membership_count": 0, "cluster_types": [],
            "derived_metric_count": 0, "derived_metric_value_kinds": [],
            "discussed_in_publication_count": 2,
        }
        if verbose:
            row["discussed_in_publications"] = [
                {"doi": "10.1038/ismej.2016.70", "prominence": "central",
                 "evidence": "psbA is the model gene"},
            ]
        return {
            "total_matching": 1,
            "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 1}],
            "by_category": [], "by_annotation_type": [], "by_annotation_state": [],
            "has_expression": 0, "has_significant_expression": 0,
            "has_orthologs": 0, "has_clusters": 0, "has_derived_metrics": 0,
            "has_chemistry": 0,
            "has_discussed": 1,
            "top_discussing_publications": [
                {"doi": "10.1038/ismej.2016.70", "title": "Paper A", "n_genes": 1}],
            "returned": 1, "offset": 0, "truncated": False,
            "not_found": [],
            "results": [row],
        }

    @pytest.mark.asyncio
    async def test_compact_row_has_discussed_count(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=self._api_return(),
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["PMT1030"],
            )
        assert result.results[0].discussed_in_publication_count == 2

    @pytest.mark.asyncio
    async def test_envelope_has_discussed(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=self._api_return(),
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["PMT1030"],
            )
        assert result.has_discussed == 1

    @pytest.mark.asyncio
    async def test_envelope_top_discussing_publications(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=self._api_return(),
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["PMT1030"],
            )
        assert result.top_discussing_publications[0].doi == "10.1038/ismej.2016.70"
        assert result.top_discussing_publications[0].n_genes == 1

    @pytest.mark.asyncio
    async def test_verbose_row_discussed_publications(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=self._api_return(verbose=True),
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["PMT1030"], verbose=True,
            )
        refs = result.results[0].discussed_in_publications
        assert refs[0].doi == "10.1038/ismej.2016.70"
        assert refs[0].prominence == "central"
        assert refs[0].evidence == "psbA is the model gene"


class TestSearchOntologyWrapperDiscusses:
    """Extension 2: search_ontology wrapper gains a verbose param + per-KEGG-row
    discussed_by_n_publications + discussed_in_publications."""

    def _api_return(self, verbose=False):
        row = {
            "id": "kegg.pathway:ko00710", "name": "Carbon fixation",
            "score": 5.0, "level": 2, "is_informative": True,
            "discussed_by_n_publications": 19,
        }
        if verbose:
            row["discussed_in_publications"] = [
                {"doi": "10.1038/ismej.2016.70", "prominence": "central",
                 "evidence": "carbon fixation is discussed"},
            ]
        return {
            "total_entries": 1, "total_matching": 1,
            "score_max": 5.0, "score_median": 5.0,
            "returned": 1, "truncated": False, "results": [row],
        }

    @pytest.mark.asyncio
    async def test_wrapper_accepts_verbose_param(self, tool_fns, mock_ctx):
        """search_ontology wrapper must accept the new verbose kwarg and forward
        it to the api function."""
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value=self._api_return(),
        ) as mock_api:
            await tool_fns["search_ontology"](
                mock_ctx, search_text="carbon", ontology="kegg", verbose=True,
            )
        assert mock_api.call_args.kwargs.get("verbose") is True

    @pytest.mark.asyncio
    async def test_kegg_row_has_discussed_count(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value=self._api_return(),
        ):
            result = await tool_fns["search_ontology"](
                mock_ctx, search_text="carbon", ontology="kegg",
            )
        assert result.results[0].discussed_by_n_publications == 19

    @pytest.mark.asyncio
    async def test_kegg_verbose_row_has_discussed_list(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value=self._api_return(verbose=True),
        ):
            result = await tool_fns["search_ontology"](
                mock_ctx, search_text="carbon", ontology="kegg", verbose=True,
            )
        refs = result.results[0].discussed_in_publications
        assert refs[0].doi == "10.1038/ismej.2016.70"
        assert refs[0].evidence == "carbon fixation is discussed"


class TestListPublicationsWrapperDiscusses:
    """Extension 3: list_publications response gains per-row discussed_gene_count
    + discussed_pathway_count and envelope by_discusses_coverage."""

    def _api_return(self):
        return {
            "total_entries": 1, "total_matching": 1,
            "by_organism": [], "by_treatment_type": [], "by_background_factors": [],
            "by_omics_type": [], "by_cluster_type": [], "by_value_kind": [],
            "by_metric_type": [], "by_compartment": [],
            "by_discusses_coverage": {"has_discusses": 1, "no_discusses": 0},
            "returned": 1, "offset": 0, "truncated": False, "not_found": [],
            "results": [
                {"doi": "10.1038/ismej.2016.70", "title": "Paper A", "authors": ["A"],
                 "year": 2016, "journal": "ISMEJ", "study_type": "S",
                 "organisms": ["MED4"], "experiment_count": 1,
                 "treatment_types": ["coculture"], "background_factors": [],
                 "omics_types": ["RNASEQ"],
                 "clustering_analysis_count": 0, "cluster_types": [],
                 "growth_phases": [],
                 "derived_metric_count": 0, "derived_metric_value_kinds": [],
                 "compartments": [],
                 "metabolite_count": 0, "metabolite_assay_count": 0,
                 "metabolite_compartments": [],
                 "discussed_gene_count": 25, "discussed_pathway_count": 4},
            ],
        }

    @pytest.mark.asyncio
    async def test_row_has_discussed_counts(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value=self._api_return(),
        ):
            result = await tool_fns["list_publications"](mock_ctx)
        r = result.results[0]
        assert r.discussed_gene_count == 25
        assert r.discussed_pathway_count == 4

    @pytest.mark.asyncio
    async def test_envelope_by_discusses_coverage(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_publications",
            return_value=self._api_return(),
        ):
            result = await tool_fns["list_publications"](mock_ctx)
        assert result.by_discusses_coverage.has_discusses == 1
        assert result.by_discusses_coverage.no_discusses == 0


# ---------------------------------------------------------------------------
# Annotation-trust surface (PR 3a) — MCP wrapper layer
# ---------------------------------------------------------------------------


def _hint_str(tool_fns, tool_name, param):
    import typing
    hints = typing.get_type_hints(tool_fns[tool_name], include_extras=True)
    hint = hints.get(param)
    assert hint is not None, f"{tool_name} has no {param} parameter"
    return str(hint)


def _field_descriptions(tool_fns, tool_name, param):
    import typing
    hints = typing.get_type_hints(tool_fns[tool_name], include_extras=True)
    hint = hints.get(param)
    assert hint is not None, f"{tool_name} has no {param} parameter"
    return [
        getattr(meta, "description", None)
        for meta in getattr(hint, "__metadata__", ())
    ]


_TRUST_TOOLS = [
    "genes_by_ontology", "gene_ontology_terms",
    "pathway_enrichment", "cluster_enrichment",
]

_ONTOLOGY_LITERAL_TOOLS = [
    "genes_by_ontology", "gene_ontology_terms", "ontology_landscape",
    "pathway_enrichment", "cluster_enrichment", "search_ontology",
]


class TestOntologyLiteralAcceptsNewThree:
    """The closed Literal enums on the 5 ontology wrappers must accept
    'interpro', 'ncbifam' and 'merops'."""

    @pytest.mark.parametrize("tool_name", _ONTOLOGY_LITERAL_TOOLS)
    @pytest.mark.parametrize("key", ["interpro", "ncbifam", "merops"])
    def test_literal_includes_new_key(self, tool_fns, tool_name, key):
        assert f"'{key}'" in _hint_str(tool_fns, tool_name, "ontology")

    @pytest.mark.parametrize("tool_name", _ONTOLOGY_LITERAL_TOOLS)
    def test_literal_still_carries_the_existing_14(self, tool_fns, tool_name):
        hint_str = _hint_str(tool_fns, tool_name, "ontology")
        for key in ("go_bp", "kegg", "tcdb", "cazy",
                    "subcellular_localization", "signal_peptide_type"):
            assert f"'{key}'" in hint_str, key

    def test_search_ontology_literal_includes_new_keys(self, tool_fns):
        hint_str = _hint_str(tool_fns, "search_ontology", "ontology")
        assert "'interpro'" in hint_str
        assert "'ncbifam'" in hint_str
        assert "'merops'" in hint_str


class TestMultiOntologyParamShape:
    """`gene_ontology_terms`, `ontology_landscape`, and `search_ontology`
    accept a list."""

    @pytest.mark.parametrize(
        "tool_name",
        ["gene_ontology_terms", "ontology_landscape", "search_ontology"])
    def test_ontology_param_accepts_a_list(self, tool_fns, tool_name):
        hint_str = _hint_str(tool_fns, tool_name, "ontology")
        assert "list" in hint_str.lower()

    @pytest.mark.parametrize(
        "tool_name", ["genes_by_ontology", "pathway_enrichment",
                      "cluster_enrichment"])
    def test_single_ontology_tools_stay_single(self, tool_fns, tool_name):
        hint_str = _hint_str(tool_fns, tool_name, "ontology")
        assert "list[" not in hint_str


class TestTrustFilterParamsOnWrappers:
    """Every trust filter is exposed on the four gene-set tools; the two
    categorical facets also on ontology_landscape."""

    @pytest.mark.parametrize("tool_name", _TRUST_TOOLS)
    @pytest.mark.parametrize("param", [
        "sources", "evidence", "max_tier", "min_evidence_score",
        "call_class", "interpro_type",
    ])
    def test_param_present(self, tool_fns, tool_name, param):
        import inspect
        sig = inspect.signature(tool_fns[tool_name])
        assert param in sig.parameters, f"{tool_name}.{param}"

    @pytest.mark.parametrize("tool_name", _TRUST_TOOLS)
    @pytest.mark.parametrize("param", [
        "sources", "evidence", "max_tier", "min_evidence_score",
        "call_class", "interpro_type",
    ])
    def test_param_defaults_to_none(self, tool_fns, tool_name, param):
        import inspect
        sig = inspect.signature(tool_fns[tool_name])
        assert sig.parameters[param].default is None, f"{tool_name}.{param}"

    @pytest.mark.parametrize("param", ["call_class", "interpro_type"])
    def test_landscape_carries_the_categorical_facets(self, tool_fns, param):
        import inspect
        sig = inspect.signature(tool_fns["ontology_landscape"])
        assert param in sig.parameters

    @pytest.mark.parametrize("tool_name", ["gene_ontology_terms", "genes_by_ontology"])
    def test_has_include_weak_tcdb_hits(self, tool_fns, tool_name):
        import inspect
        sig = inspect.signature(tool_fns[tool_name])
        assert "include_superseded" not in sig.parameters
        assert sig.parameters["include_weak_tcdb_hits"].default is False

    def test_search_ontology_has_interpro_type(self, tool_fns):
        import inspect
        sig = inspect.signature(tool_fns["search_ontology"])
        assert sig.parameters["interpro_type"].default is None

    @pytest.mark.parametrize("tool_name", _TRUST_TOOLS + ["ontology_landscape"])
    @pytest.mark.parametrize("param", ["sources", "evidence", "call_class",
                                       "interpro_type", "max_tier",
                                       "min_evidence_score"])
    def test_field_description_within_250_chars(self, tool_fns, tool_name, param):
        import inspect
        sig = inspect.signature(tool_fns[tool_name])
        if param not in sig.parameters:
            pytest.skip(f"{tool_name} does not expose {param}")
        for desc in _field_descriptions(tool_fns, tool_name, param):
            if desc is None:
                continue
            assert len(desc) <= 250, (
                f"{tool_name}.{param} Field description is {len(desc)} chars")

    @pytest.mark.parametrize("tool_name", _TRUST_TOOLS + ["ontology_landscape"])
    @pytest.mark.parametrize("param", ["sources", "evidence", "call_class",
                                       "interpro_type", "max_tier",
                                       "min_evidence_score"])
    def test_field_description_is_present(self, tool_fns, tool_name, param):
        import inspect
        sig = inspect.signature(tool_fns[tool_name])
        if param not in sig.parameters:
            pytest.skip(f"{tool_name} does not expose {param}")
        descs = [d for d in _field_descriptions(tool_fns, tool_name, param) if d]
        assert descs, f"{tool_name}.{param} has no Field description"


class TestInterproTypeLiteral:
    """`interpro_type` is a closed 8-value Literal — the InterPro entry
    types. Values come from ControlledVocabulary; the enum pins the shape."""

    def test_literal_has_eight_options(self, tool_fns):
        import re
        hint_str = _hint_str(tool_fns, "genes_by_ontology", "interpro_type")
        assert "Literal[" in hint_str
        literal_part = hint_str[hint_str.index("Literal["):]
        options = set(re.findall(r"'([A-Z_]+)'", literal_part))
        assert len(options) == 8, sorted(options)

    @pytest.mark.parametrize("value", [
        "FAMILY", "DOMAIN", "HOMOLOGOUS_SUPERFAMILY"])
    def test_literal_includes_the_verified_strata(self, tool_fns, value):
        assert f"'{value}'" in _hint_str(
            tool_fns, "genes_by_ontology", "interpro_type")


class TestInterproEnrichmentRequiresStratum:
    """Section 10 acceptance 5: interpro enrichment without a stratum raises."""

    @pytest.mark.asyncio
    async def test_pathway_enrichment_raises_without_interpro_type(
        self, tool_fns, mock_ctx
    ):
        with pytest.raises(ToolError):
            await tool_fns["pathway_enrichment"](
                mock_ctx, organism="MED4", experiment_ids=["EXP1"],
                ontology="interpro", level=0,
            )

    @pytest.mark.asyncio
    async def test_cluster_enrichment_raises_without_interpro_type(
        self, tool_fns, mock_ctx
    ):
        with pytest.raises(ToolError):
            await tool_fns["cluster_enrichment"](
                mock_ctx, analysis_id="A1", organism="MED4",
                ontology="interpro", level=0,
            )

    @pytest.mark.asyncio
    async def test_unsupported_axis_becomes_tool_error(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            side_effect=ValueError("max_tier is not a trust axis of 'kegg'"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["genes_by_ontology"](
                    mock_ctx, ontology="kegg", organism="MED4", level=1,
                    max_tier=2,
                )


class TestTrustFieldsOnRowModels:
    """Row models carry the compact trust column and the verbose axes /
    native detail as optional sparse fields."""

    @staticmethod
    def _model_section(class_name, next_class_name):
        from multiomics_explorer.mcp_server.tools import register_tools
        import inspect
        src = inspect.getsource(register_tools)
        import re
        m = re.search(rf"class {class_name}\((BaseModel|SparseRow)\):", src)
        idx = m.start()
        end_idx = src.index(f"class {next_class_name}(BaseModel):", idx)
        return src[idx:end_idx]

    @pytest.mark.parametrize("field", [
        "evidence", "sources", "evidence_score", "tier",
        "call_class", "interpro_type",
    ])
    def test_genes_by_ontology_result_has_trust_fields(self, field):
        section = self._model_section(
            "GenesByOntologyResult", "OntologyCategoryBreakdown")
        assert f"{field}:" in section

    @pytest.mark.parametrize("field", [
        "evidence", "sources", "evidence_score", "tier",
        "call_class", "interpro_type",
    ])
    def test_ontology_term_row_has_trust_fields(self, field):
        section = self._model_section("OntologyTermRow", "OntologyTypeBreakdown")
        assert f"{field}:" in section

    @pytest.mark.parametrize("field", [
        "confidence_score", "pfam_support",
        "best_hit_kind", "libraries", "bit_score",
        "tcdb_scov", "tcdb_best_hit_rank", "tcdb_bitscore", "tcdb_bitscore_ratio",
    ])
    def test_native_detail_fields_on_the_gene_term_row(self, field):
        section = self._model_section(
            "GenesByOntologyResult", "OntologyCategoryBreakdown")
        assert f"{field}:" in section


class TestTrustEnvelopeFieldsOnResponses:
    """Envelope keys are declared on the response models, not just passed
    through as dict keys."""

    @staticmethod
    def _response_src(class_name):
        from multiomics_explorer.mcp_server.tools import register_tools
        import inspect
        src = inspect.getsource(register_tools)
        idx = src.index(f"class {class_name}(BaseModel):")
        return src[idx:idx + 6000]

    @pytest.mark.parametrize("field", [
        "trust_axes", "by_evidence", "by_tier", "by_sources", "by_call_class",
        "evidence_score_stats", "filters_applied", "skipped_ontologies",
        "warnings",
    ])
    def test_genes_by_ontology_response_declares_envelope_field(self, field):
        assert f"{field}:" in self._response_src("GenesByOntologyResponse")

    @pytest.mark.parametrize("field", [
        "merops_classes", "ncbifam_family_count", "merops_evidence_score_max",
    ])
    def test_gene_overview_row_declares_the_new_columns(self, field):
        from multiomics_explorer.mcp_server.tools import register_tools
        import inspect
        src = inspect.getsource(register_tools)
        idx = src.index("class GeneOverviewResult(SparseRow):")
        assert f"{field}:" in src[idx:idx + 8000]


class TestGeneOverviewWrapperFamilyCounts:
    """Backlog 3.4 + TCDB cleanup: GeneOverviewResult declares
    tcdb_assignment_count (renamed from tcdb_family_count, no alias) /
    cazy_family_count (int, default 0); GeneOverviewResponse declares
    has_tcdb / has_cazy; the wrapper forwards the api values verbatim."""

    @staticmethod
    def _src(class_name):
        from multiomics_explorer.mcp_server.tools import register_tools
        import inspect
        src = inspect.getsource(register_tools)
        idx = src.index(f"class {class_name}(")
        return src[idx:idx + 8000]

    @pytest.mark.parametrize("field", ["tcdb_assignment_count", "cazy_family_count"])
    def test_row_declares_family_count_with_zero_default(self, field):
        import re as _re
        src = self._src("GeneOverviewResult")
        assert (
            _re.search(rf"{field}:\s*int\s*=\s*Field\(\s*0\b", src)
            or _re.search(rf"{field}:\s*int\s*=\s*0\b", src)
        ), field

    @pytest.mark.parametrize("field", ["has_tcdb", "has_cazy"])
    def test_response_declares_envelope_field(self, field):
        assert f"{field}:" in self._src("GeneOverviewResponse")

    def _api_return(self):
        row = {
            "locus_tag": "PMM0392", "gene_name": None, "product": "ABC transporter",
            "gene_category": "Transport", "annotation_quality": 3,
            "organism_name": "Prochlorococcus MED4",
            "annotation_types": [], "annotation_state": "informative_multi",
            "informative_annotation_types": [],
            "expression_edge_count": 0,
            "significant_up_count": 0, "significant_down_count": 0,
            "closest_ortholog_group_size": 1, "closest_ortholog_genera": [],
            "cluster_membership_count": 0, "cluster_types": [],
            "derived_metric_count": 0, "derived_metric_value_kinds": [],
            "discussed_in_publication_count": 0,
            "ncbifam_family_count": 0, "merops_classes": [],
            "tcdb_assignment_count": 7, "cazy_family_count": 4,
        }
        return {
            "total_matching": 1,
            "by_organism": [{"organism_name": "Prochlorococcus MED4", "count": 1}],
            "by_category": [], "by_annotation_type": [], "by_annotation_state": [],
            "has_expression": 0, "has_significant_expression": 0,
            "has_orthologs": 0, "has_clusters": 0, "has_derived_metrics": 0,
            "has_chemistry": 0, "has_discussed": 0,
            "top_discussing_publications": [],
            "has_ncbifam": 0, "by_merops_class": [],
            "has_tcdb": 1, "has_cazy": 1,
            "returned": 1, "offset": 0, "truncated": False,
            "not_found": [], "results": [row],
        }

    @pytest.mark.asyncio
    async def test_wrapper_forwards_family_counts(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=self._api_return(),
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["PMM0392"],
            )
        assert result.results[0].tcdb_assignment_count == 7
        assert result.results[0].cazy_family_count == 4
        assert result.has_tcdb == 1
        assert result.has_cazy == 1

    @pytest.mark.asyncio
    async def test_wrapper_defaults_family_counts_to_zero(self, tool_fns, mock_ctx):
        ret = self._api_return()
        for k in ("tcdb_assignment_count", "cazy_family_count"):
            del ret["results"][0][k]
        for k in ("has_tcdb", "has_cazy"):
            del ret[k]
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=ret,
        ):
            result = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["PMM0392"],
            )
        assert result.results[0].tcdb_assignment_count == 0
        assert result.results[0].cazy_family_count == 0
        assert result.has_tcdb == 0
        assert result.has_cazy == 0


class TestListFilterValuesTrustTypes:
    """`filter_type` grows the trust / facet / config-derived enumerations."""

    NEW_FILTER_TYPES = [
        "evidence", "sources", "call_class", "interpro_type",
        "ncbifam_family_type", "merops_catalytic_type", "merops_family_class",
        "best_hit_kind", "pfam_support",
        "tcdb_call", "tcdb_gate", "direction",
        "trust_axes", "link_kinds",
    ]

    @pytest.mark.parametrize("value", NEW_FILTER_TYPES)
    def test_literal_includes_new_filter_type(self, tool_fns, value):
        assert f"'{value}'" in _hint_str(
            tool_fns, "list_filter_values", "filter_type")

    def test_attachment_depth_filter_type_retired(self, tool_fns):
        assert "'attachment_depth'" not in _hint_str(
            tool_fns, "list_filter_values", "filter_type")

    def test_ontology_scope_param_present(self, tool_fns):
        import inspect
        sig = inspect.signature(tool_fns["list_filter_values"])
        assert sig.parameters["ontology"].default is None

    def test_existing_filter_types_survive(self, tool_fns):
        hint_str = _hint_str(tool_fns, "list_filter_values", "filter_type")
        for value in ("gene_category", "brite_tree", "omics_type",
                      "evidence_source"):
            assert f"'{value}'" in hint_str, value


class TestExpectedToolsUnchangedForAnnotationTrust:
    """PR 3a registers three ontologies and a trust surface — no new tool.
    PR 3b adds exactly one: `ontology_term_details` (41 → 42)."""

    def test_expected_tools_size_is_42(self):
        assert len(EXPECTED_TOOLS) == 45, (  # 44 -> 45: gene_set_enrichment (43 -> 44: de_table_qc)
            f"EXPECTED_TOOLS unexpectedly has {len(EXPECTED_TOOLS)} entries; "
            "the annotation-trust surface adds exactly one tool "
            "(ontology_term_details, PR 3b)"
        )

    def test_no_ontology_keys_leaked_in_as_tools(self, tool_fns):
        for key in ("interpro", "ncbifam", "merops"):
            assert key not in tool_fns


class TestSparseRowAudit:
    """backlog 2b.9: every `results: list[X]` row model is a SparseRow,
    except the polymorphic-row models whose api layer pads every key with
    an explicit None (identical keys on every row is their contract)."""

    EXPLICIT_NONE_ROW_MODELS = {"AssaysByMetaboliteResult", "DiscussedByPublicationResult"}

    def test_results_row_models_are_sparse(self):
        import inspect, re
        import multiomics_explorer.mcp_server.tools as tools_mod
        src = inspect.getsource(tools_mod)
        row_models = set(re.findall(r"results: list\[(\w+)\]", src))
        assert row_models, "regex found no results row models — file layout changed?"
        non_sparse = {
            name for name in row_models
            if re.search(rf"class {name}\(BaseModel\):", src)
        }
        assert non_sparse == self.EXPLICIT_NONE_ROW_MODELS

    @pytest.mark.parametrize("name", sorted(EXPLICIT_NONE_ROW_MODELS))
    def test_explicit_none_models_say_why(self, name):
        import inspect
        import multiomics_explorer.mcp_server.tools as tools_mod
        src = inspect.getsource(tools_mod)
        idx = src.index(f"class {name}(BaseModel):")
        preceding = src[max(0, idx - 400):idx]
        assert "SparseRow" in preceding and "explicit None" in preceding


class TestSparseRowWireShape:
    """Trust row models serialize only the fields the api layer set:
    a non-applicable column (never provided) is omitted from the wire,
    an owned-but-absent column (provided as None) is kept as null.
    Mirrors the api strip rule (design §3) at the MCP boundary."""

    def test_unset_fields_are_omitted_and_explicit_none_is_kept(self):
        from pydantic import Field
        from pydantic_core import to_json
        from multiomics_explorer.mcp_server.tools import SparseRow

        class Row(SparseRow):
            locus_tag: str
            evidence: str | None = Field(default=None)
            tier: int | None = Field(default=None)
            bit_score: float | None = Field(default=None)

        row = Row(locus_tag="PMM0392", evidence="family_inferred", tier=None)
        dumped = row.model_dump()
        assert dumped == {"locus_tag": "PMM0392", "evidence": "family_inferred", "tier": None}
        assert json.loads(to_json(row)) == dumped

    @pytest.mark.parametrize("class_name", ["GenesByOntologyResult", "OntologyTermRow"])
    def test_gene_term_row_models_are_sparse(self, class_name):
        import inspect
        from multiomics_explorer.mcp_server.tools import register_tools
        src = inspect.getsource(register_tools)
        assert f"class {class_name}(SparseRow):" in src


# ===========================================================================
# PR 3b — annotation-trust surface, term side (RED)
#
# New `ontology_term_details` tool (Mode A) + `search_ontology` browse /
# multi-ontology signature and envelope changes (design §3.4, §3.5, §6;
# spec §13).
# ===========================================================================

import inspect as _inspect3b
import typing as _typing3b

from multiomics_explorer.mcp_server.tools import SparseRow as _SparseRow3b


def _response_model(tool_fns, tool_name):
    hints = _typing3b.get_type_hints(tool_fns[tool_name])
    return hints["return"]


def _row_model(tool_fns, tool_name):
    resp = _response_model(tool_fns, tool_name)
    ann = resp.model_fields["results"].annotation
    return _typing3b.get_args(ann)[0]


_OTD_API_RETURN = {
    "total_matching": 2,
    "returned": 2,
    "offset": 0,
    "truncated": False,
    "not_found": ["bogus:xyz"],
    "by_ontology": [{"ontology": "tcdb", "count": 1},
                    {"ontology": "go_bp", "count": 1}],
    "links_out_total": 2,
    "by_link_kind": [{"link_kind": "composition", "count": 2}],
    "warnings": [],
    "results": [
        {
            "term_id": "tcdb:3.A.1", "ontology": "tcdb", "label": "TcdbFamily",
            "name": "ABC superfamily", "description": None, "level": 2,
            "level_kind": "tc_family", "is_informative": True,
            "gene_count": 900, "organism_count": 45, "direct_gene_count": 120,
            "tcdb_id": "3.A.1", "tc_class_id": "3.A", "member_count": 55,
            "superfamily": "ABC", "tcdb_substrate_count": 551,
            "direction": "unknown",
            "parents": [{"id": "tcdb:3.A", "name": "P-P-bond", "level": 1}],
            "children": [{"id": "tcdb:3.A.1.1", "name": "fam", "level": 3}],
            "children_total": 55, "children_truncated": True,
            "links_out": [
                {"rel": "Tcdb_family_has_pfam_domain", "link_kind": "composition",
                 "target_id": "pfam:PF00005", "target_ontology": "pfam",
                 "target_name": "ABC_tran"},
                {"rel": "Tcdb_family_involved_in_biological_process",
                 "link_kind": "composition", "target_id": "go:0055085",
                 "target_ontology": "go_bp", "target_name": "transmembrane transport"},
            ],
        },
        {
            "term_id": "go:0006979", "ontology": "go_bp",
            "label": "BiologicalProcess", "name": "response to oxidative stress",
            "description": None, "level": 3, "level_kind": "depth",
            "is_informative": True, "gene_count": 1050, "organism_count": 42,
            "direct_gene_count": 860,
            "parents": [{"id": "go:0006950", "name": "response to stress", "level": 2}],
            "children": [], "children_total": 0, "children_truncated": False,
            "links_out": [],
        },
    ],
}


class TestOntologyTermDetailsWrapper:
    def test_registered(self, tool_fns):
        assert "ontology_term_details" in tool_fns

    def test_in_expected_tools(self):
        assert "ontology_term_details" in EXPECTED_TOOLS

    @pytest.mark.parametrize("param,default", [
        ("organism", None), ("link_kinds", None), ("verbose", False),
        ("limit", 50), ("offset", 0),
    ])
    def test_signature_defaults(self, tool_fns, param, default):
        sig = _inspect3b.signature(tool_fns["ontology_term_details"])
        assert sig.parameters[param].default == default

    def test_term_ids_is_required(self, tool_fns):
        sig = _inspect3b.signature(tool_fns["ontology_term_details"])
        assert sig.parameters["term_ids"].default is _inspect3b.Parameter.empty

    def test_no_summary_param(self, tool_fns):
        sig = _inspect3b.signature(tool_fns["ontology_term_details"])
        assert "summary" not in sig.parameters

    def test_link_kinds_is_a_closed_literal(self, tool_fns):
        hint = _hint_str(tool_fns, "ontology_term_details", "link_kinds")
        for kind in ("composition", "membership", "router"):
            assert f"'{kind}'" in hint

    @pytest.mark.parametrize("param", [
        "term_ids", "organism", "link_kinds", "verbose", "limit", "offset",
    ])
    def test_field_description_present_and_within_250(self, tool_fns, param):
        descs = [d for d in _field_descriptions(
            tool_fns, "ontology_term_details", param) if d]
        assert descs, f"{param} has no Field description"
        for d in descs:
            assert len(d) <= 250, f"{param}: {len(d)} chars"

    @pytest.mark.parametrize("needle", [
        "genes_by_ontology", "search_ontology", "docs://ontologies",
    ])
    def test_docstring_routes(self, tool_fns, needle):
        doc = _inspect3b.getdoc(tool_fns["ontology_term_details"]) or ""
        assert needle in doc

    @pytest.mark.parametrize("needle", ["composition", "router", "recall"])
    def test_docstring_carries_the_bridge_direction_contract(self, tool_fns, needle):
        doc = _inspect3b.getdoc(tool_fns["ontology_term_details"]) or ""
        assert needle in doc.lower()

    def test_row_model_is_sparse(self, tool_fns):
        row_model = _row_model(tool_fns, "ontology_term_details")
        assert issubclass(row_model, _SparseRow3b)

    @pytest.mark.parametrize("field", [
        "term_id", "ontology", "label", "name", "description", "level",
        "level_kind", "is_informative", "gene_count", "organism_count",
        "direct_gene_count", "parents", "children", "children_total",
        "children_truncated", "links_out", "properties", "genes_by_organism",
        "organism_gene_count",
    ])
    def test_row_model_field(self, tool_fns, field):
        assert field in _row_model(tool_fns, "ontology_term_details").model_fields

    def test_ontology_field_routes_to_the_reference(self, tool_fns):
        row_model = _row_model(tool_fns, "ontology_term_details")
        assert "docs://ontologies" in (
            row_model.model_fields["ontology"].description or "")

    @pytest.mark.parametrize("field", [
        "total_matching", "returned", "offset", "truncated", "not_found",
        "by_ontology", "links_out_total", "by_link_kind", "warnings", "results",
    ])
    def test_response_model_field(self, tool_fns, field):
        assert field in _response_model(
            tool_fns, "ontology_term_details").model_fields

    def test_row_field_descriptions_within_250(self, tool_fns):
        row_model = _row_model(tool_fns, "ontology_term_details")
        for name, field in row_model.model_fields.items():
            assert field.description, name
            assert len(field.description) <= 250, name

    @pytest.mark.asyncio
    async def test_returns_envelope(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.ontology_term_details",
            return_value=_OTD_API_RETURN,
        ):
            result = await tool_fns["ontology_term_details"](
                mock_ctx, term_ids=["tcdb:3.A.1", "go:0006979", "bogus:xyz"])
        assert result.total_matching == 2
        assert result.returned == 2
        assert result.not_found == ["bogus:xyz"]
        assert result.links_out_total == 2
        assert [b.ontology for b in result.by_ontology] == ["tcdb", "go_bp"]
        assert result.by_link_kind[0].link_kind == "composition"
        assert result.results[0].term_id == "tcdb:3.A.1"
        assert result.results[0].children_truncated is True
        assert result.results[0].links_out[0].target_ontology == "pfam"

    @pytest.mark.asyncio
    async def test_rows_serialize_sparse(self, tool_fns, mock_ctx):
        """A GO row never carries tcdb_id; a TCDB row does."""
        with patch(
            "multiomics_explorer.api.functions.ontology_term_details",
            return_value=_OTD_API_RETURN,
        ):
            result = await tool_fns["ontology_term_details"](
                mock_ctx, term_ids=["tcdb:3.A.1", "go:0006979"])
        go = result.results[1].model_dump()
        tcdb = result.results[0].model_dump()
        assert "tcdb_id" not in go
        assert "properties" not in go
        assert "genes_by_organism" not in go
        assert tcdb["tcdb_id"] == "3.A.1"

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.ontology_term_details",
            return_value={**_OTD_API_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["ontology_term_details"](
                mock_ctx, term_ids=["tcdb:3.A.1"],
                organism="Prochlorococcus MED4", link_kinds=["router"],
                verbose=True, limit=10, offset=5)
        kwargs = mock_api.call_args.kwargs
        args = mock_api.call_args.args
        assert kwargs.get("term_ids", args[0] if args else None) == ["tcdb:3.A.1"]
        assert kwargs["organism"] == "Prochlorococcus MED4"
        assert kwargs["link_kinds"] == ["router"]
        assert kwargs["verbose"] is True
        assert kwargs["limit"] == 10
        assert kwargs["offset"] == 5

    @pytest.mark.asyncio
    async def test_empty_term_ids_raises_toolerror(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.ontology_term_details",
            side_effect=ValueError("term_ids must not be empty"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["ontology_term_details"](mock_ctx, term_ids=[])

    @pytest.mark.asyncio
    async def test_value_error_becomes_toolerror(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.ontology_term_details",
            side_effect=ValueError("Unknown link_kind"),
        ):
            with pytest.raises(ToolError, match="link_kind"):
                await tool_fns["ontology_term_details"](
                    mock_ctx, term_ids=["tcdb:3.A.1"], link_kinds=["router"])

    @pytest.mark.asyncio
    async def test_verbose_rows_carry_properties_and_genes_by_organism(
            self, tool_fns, mock_ctx):
        rows = [dict(_OTD_API_RETURN["results"][0])]
        rows[0]["properties"] = {"id": "tcdb:3.A.1", "name": "ABC superfamily"}
        rows[0]["genes_by_organism"] = [
            {"organism": "Prochlorococcus MED4", "gene_count": 3}]
        rows[0]["links_out"] = [dict(rows[0]["links_out"][0],
                                     props={"curated_tcids": ["3.A.1.1.1"]})]
        with patch(
            "multiomics_explorer.api.functions.ontology_term_details",
            return_value={**_OTD_API_RETURN, "results": rows, "returned": 1},
        ):
            result = await tool_fns["ontology_term_details"](
                mock_ctx, term_ids=["tcdb:3.A.1"], verbose=True)
        row = result.results[0]
        assert row.properties["id"] == "tcdb:3.A.1"
        assert row.genes_by_organism[0].organism == "Prochlorococcus MED4"
        assert row.links_out[0].props["curated_tcids"] == ["3.A.1.1.1"]

    def test_compact_link_rows_omit_props_key_on_the_wire(self, tool_fns):
        """Compact `links_out[]` rows carry no `props` key at all (sparse) —
        the wrapper must not re-add `props: null`."""
        row_model = _response_model(tool_fns, "ontology_term_details").model_fields[
            "results"].annotation.__args__[0]
        link_model = row_model.model_fields["links_out"].annotation.__args__[0]
        compact = link_model(rel="Tcdb_family_has_pfam_domain", link_kind="composition",
                             target_id="pfam:PF00005", target_ontology="pfam")
        assert "props" not in compact.model_dump()
        verbose = link_model(rel="Tcdb_family_has_pfam_domain", link_kind="composition",
                             target_id="pfam:PF00005", target_ontology="pfam",
                             props={"curated_tcids": ["3.A.1.1.1"]})
        assert verbose.model_dump()["props"] == {"curated_tcids": ["3.A.1.1.1"]}

    @pytest.mark.asyncio
    async def test_all_not_found_is_an_empty_envelope(self, tool_fns, mock_ctx):
        empty = {**_OTD_API_RETURN, "total_matching": 0, "returned": 0,
                 "truncated": False, "not_found": ["a:1"], "by_ontology": [],
                 "links_out_total": 0, "by_link_kind": [], "results": []}
        with patch(
            "multiomics_explorer.api.functions.ontology_term_details",
            return_value=empty,
        ):
            result = await tool_fns["ontology_term_details"](
                mock_ctx, term_ids=["a:1"])
        assert result.results == []
        assert result.not_found == ["a:1"]


class TestSearchOntologyWrapper3b:
    """`search_text` optional (browse), `ontology: list | str | None`,
    `min_gene_count`, `organism`; rows gain `ontology_type`; envelope gains
    `mode` / `by_ontology` / `by_level` / `skipped_ontologies` / `warnings`."""

    _BROWSE_RETURN = {
        "total_entries": 300, "total_matching": 60,
        "score_max": None, "score_median": None,
        "returned": 2, "offset": 0, "truncated": True,
        "mode": "browse",
        "by_ontology": [{"ontology": "merops", "total_entries": 300,
                         "total_matching": 60, "score_max": None,
                         "returned": 2, "truncated": True}],
        "by_level": [{"level": 1, "count": 60}],
        "skipped_ontologies": [],
        "warnings": ["browse mode truncated; narrow with level / min_gene_count"],
        "results": [
            {"id": "merops.family:S33", "name": "S33", "ontology_type": "merops",
             "score": None, "level": 1, "is_informative": True,
             "gene_count": 412, "organism_count": 41},
            {"id": "merops.family:S09", "name": "S09", "ontology_type": "merops",
             "score": None, "level": 1, "is_informative": True,
             "gene_count": 298, "organism_count": 40},
        ],
    }

    @pytest.mark.parametrize("param,default", [
        ("search_text", None), ("ontology", None),
        ("min_gene_count", None), ("organism", None),
    ])
    def test_signature_defaults(self, tool_fns, param, default):
        sig = _inspect3b.signature(tool_fns["search_ontology"])
        assert sig.parameters[param].default == default

    def test_ontology_accepts_a_list(self, tool_fns):
        assert "list" in _hint_str(tool_fns, "search_ontology", "ontology").lower()

    @pytest.mark.parametrize("param", [
        "search_text", "ontology", "min_gene_count", "organism",
    ])
    def test_field_description_present_and_within_250(self, tool_fns, param):
        descs = [d for d in _field_descriptions(
            tool_fns, "search_ontology", param) if d]
        assert descs, f"{param} has no Field description"
        for d in descs:
            assert len(d) <= 250, f"{param}: {len(d)} chars"

    def test_search_text_description_mentions_browse(self, tool_fns):
        joined = " ".join(
            d for d in _field_descriptions(tool_fns, "search_ontology", "search_text") if d)
        assert "browse" in joined.lower()

    def test_docstring_routes_to_the_reference(self, tool_fns):
        doc = _inspect3b.getdoc(tool_fns["search_ontology"]) or ""
        assert "docs://ontologies" in doc
        assert "ontology_term_details" in doc

    @pytest.mark.parametrize("field", [
        "ontology_type", "description", "level_kind", "direct_gene_count",
        "superfamily", "tcdb_substrate_count", "direction", "proteins",
        "family_type", "gene_symbol",
        "family_class", "catalytic_type", "peptidase_gene_count",
        "interpro_type", "organism_gene_count",
    ])
    def test_row_model_field(self, tool_fns, field):
        assert field in _row_model(tool_fns, "search_ontology").model_fields

    def test_row_score_is_optional(self, tool_fns):
        row_model = _row_model(tool_fns, "search_ontology")
        assert row_model.model_fields["score"].is_required() is False

    @pytest.mark.parametrize("field", [
        "mode", "by_ontology", "by_level", "by_interpro_type",
        "by_family_type", "skipped_ontologies", "warnings",
    ])
    def test_response_model_field(self, tool_fns, field):
        assert field in _response_model(tool_fns, "search_ontology").model_fields

    @pytest.mark.asyncio
    async def test_browse_call_without_search_text(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value=self._BROWSE_RETURN,
        ) as mock_api:
            result = await tool_fns["search_ontology"](
                mock_ctx, ontology="merops", level=1)
        assert result.mode == "browse"
        assert result.results[0].id == "merops.family:S33"
        assert result.results[0].gene_count == 412
        assert result.results[0].score is None
        assert result.results[0].ontology_type == "merops"
        assert result.by_level[0].level == 1
        assert result.by_ontology[0].ontology == "merops"
        assert result.by_ontology[0].truncated is True
        assert result.warnings
        call = mock_api.call_args
        text = call.kwargs.get("search_text", call.args[0] if call.args else "MISSING")
        assert text is None

    @pytest.mark.asyncio
    async def test_list_ontology_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value={**self._BROWSE_RETURN, "results": [], "returned": 0,
                          "mode": "search"},
        ) as mock_api:
            await tool_fns["search_ontology"](
                mock_ctx, search_text="transport", ontology=["go_bp", "tcdb"],
                limit=5)
        call = mock_api.call_args
        ont = call.kwargs.get(
            "ontology", call.args[1] if len(call.args) > 1 else None)
        assert ont == ["go_bp", "tcdb"]

    @pytest.mark.asyncio
    async def test_new_params_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value={**self._BROWSE_RETURN, "results": [], "returned": 0},
        ) as mock_api:
            await tool_fns["search_ontology"](
                mock_ctx, ontology="interpro",
                interpro_type="HOMOLOGOUS_SUPERFAMILY",
                organism="Prochlorococcus MED4", min_gene_count=5)
        kwargs = mock_api.call_args.kwargs
        assert kwargs["organism"] == "Prochlorococcus MED4"
        assert kwargs["min_gene_count"] == 5
        assert kwargs["interpro_type"] == "HOMOLOGOUS_SUPERFAMILY"

    @pytest.mark.asyncio
    async def test_rows_with_organism_gene_count(self, tool_fns, mock_ctx):
        rows = [dict(self._BROWSE_RETURN["results"][0], organism_gene_count=9)]
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value={**self._BROWSE_RETURN, "results": rows, "returned": 1},
        ):
            result = await tool_fns["search_ontology"](
                mock_ctx, ontology="merops", organism="Prochlorococcus MED4")
        assert result.results[0].organism_gene_count == 9

    @pytest.mark.asyncio
    async def test_compact_rows_serialize_sparse(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value=self._BROWSE_RETURN,
        ):
            result = await tool_fns["search_ontology"](
                mock_ctx, ontology="merops", level=1)
        dumped = result.results[0].model_dump()
        assert "description" not in dumped
        assert "family_class" not in dumped
        assert "organism_gene_count" not in dumped
        assert dumped["score"] is None

    @pytest.mark.asyncio
    async def test_multi_response_carries_skipped_and_by_ontology(
            self, tool_fns, mock_ctx):
        multi = {
            **self._BROWSE_RETURN, "mode": "search", "score_max": 9.0,
            "score_median": 4.0, "warnings": [],
            "by_ontology": [
                {"ontology": "go_bp", "total_entries": 1000, "total_matching": 40,
                 "score_max": 9.0, "returned": 5, "truncated": True},
                {"ontology": "tcdb", "total_entries": 500, "total_matching": 3,
                 "score_max": 6.0, "returned": 3, "truncated": False},
            ],
            "by_level": [],
            "results": [
                {"id": "go:0055085", "name": "transmembrane transport",
                 "ontology_type": "go_bp", "score": 9.0, "level": 3,
                 "is_informative": True, "gene_count": 10, "organism_count": 4},
                {"id": "tcdb:3.A.1", "name": "ABC", "ontology_type": "tcdb",
                 "score": 6.0, "level": 2, "is_informative": True,
                 "gene_count": 10, "organism_count": 4},
            ],
        }
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value=multi,
        ):
            result = await tool_fns["search_ontology"](
                mock_ctx, search_text="transport", ontology=["go_bp", "tcdb"],
                limit=5)
        assert [b.ontology for b in result.by_ontology] == ["go_bp", "tcdb"]
        assert result.by_ontology[0].truncated is True
        assert result.by_ontology[1].truncated is False
        assert result.skipped_ontologies == []
        assert [r.ontology_type for r in result.results] == ["go_bp", "tcdb"]

    @pytest.mark.asyncio
    async def test_facet_owner_absent_becomes_toolerror(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            side_effect=ValueError("interpro_type is only carried by 'interpro'"),
        ):
            with pytest.raises(ToolError, match="interpro_type"):
                await tool_fns["search_ontology"](
                    mock_ctx, search_text="kinase", ontology=["kegg", "tcdb"],
                    interpro_type="DOMAIN")

    @pytest.mark.asyncio
    async def test_verbose_rows_carry_term_verbose_columns(self, tool_fns, mock_ctx):
        rows = [dict(self._BROWSE_RETURN["results"][0],
                     description="serine peptidase", level_kind="family",
                     direct_gene_count=400, family_class="S",
                     catalytic_type="Serine", peptidase_gene_count=380)]
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value={**self._BROWSE_RETURN, "results": rows, "returned": 1},
        ):
            result = await tool_fns["search_ontology"](
                mock_ctx, ontology="merops", verbose=True)
        row = result.results[0]
        assert row.description == "serine peptidase"
        assert row.family_class == "S"
        assert row.peptidase_gene_count == 380
        assert row.direct_gene_count == 400


class TestSearchOntologyReviewFixes3b:
    """PR 3b code-review fix wave: `skipped_ontologies` is `[{ontology,
    reason}]` (matches `_resolve_multi_ontology` and the other multi-ontology
    wrappers); every Field description on search_ontology and
    ontology_term_details is within 250 chars (incl. `verbose`)."""

    @pytest.mark.asyncio
    async def test_skipped_ontologies_accepts_dict_entries(self, tool_fns, mock_ctx):
        data = dict(TestSearchOntologyWrapper3b._BROWSE_RETURN)
        data["skipped_ontologies"] = [
            {"ontology": "tcdb", "reason": "interpro_type applies to interpro only"}]
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            return_value=data,
        ):
            result = await tool_fns["search_ontology"](
                mock_ctx, ontology=["merops", "tcdb"], level=1,
                interpro_type="FAMILY")
        assert result.skipped_ontologies == [
            {"ontology": "tcdb", "reason": "interpro_type applies to interpro only"}]

    def test_skipped_ontologies_is_a_list_of_dicts(self, tool_fns):
        ann = _response_model(tool_fns, "search_ontology").model_fields[
            "skipped_ontologies"].annotation
        assert ann == list[dict]

    @pytest.mark.parametrize("tool_name", [
        "search_ontology", "ontology_term_details",
        "list_filter_values", "kg_release_info",
    ])
    def test_every_param_field_description_within_250(self, tool_fns, tool_name):
        sig = _inspect3b.signature(tool_fns[tool_name])
        for param in sig.parameters:
            if param == "ctx":
                continue
            for d in _field_descriptions(tool_fns, tool_name, param):
                if d is not None:
                    assert len(d) <= 250, f"{tool_name}.{param}: {len(d)} chars"

    def test_search_ontology_verbose_within_250(self, tool_fns):
        descs = [d for d in _field_descriptions(
            tool_fns, "search_ontology", "verbose") if d]
        assert descs
        assert all(len(d) <= 250 for d in descs)

    @pytest.mark.parametrize("tool_name", ["search_ontology", "ontology_term_details"])
    def test_every_response_field_description_within_250(self, tool_fns, tool_name):
        seen = set()

        def walk(model):
            if model in seen:
                return
            seen.add(model)
            for name, info in model.model_fields.items():
                if info.description is not None:
                    assert len(info.description) <= 250, (
                        f"{model.__name__}.{name}: {len(info.description)} chars")
                for sub in (info.annotation, *_typing3b.get_args(info.annotation)):
                    if hasattr(sub, "model_fields"):
                        walk(sub)

        walk(_response_model(tool_fns, tool_name))
        assert len(seen) >= 2

    def test_organism_gene_count_semantics_are_stated(self, tool_fns):
        so = _row_model(tool_fns, "search_ontology").model_fields[
            "organism_gene_count"].description
        otd = _row_model(tool_fns, "ontology_term_details").model_fields[
            "organism_gene_count"].description
        # Both are subtree-scoped since backlog 2.2 and say so, cross-referencing
        # each other.
        assert "SUBTREE" in so and "DIRECT" not in so
        assert "ontology_term_details" in so
        assert "SUBTREE" in otd
        assert "search_ontology" in otd

    def test_score_median_states_page_vs_full_match(self, tool_fns):
        desc = _response_model(tool_fns, "search_ontology").model_fields[
            "score_median"].description
        assert "page" in desc.lower()
        assert "full match" in desc.lower()

    def test_term_details_warnings_is_reserved(self, tool_fns):
        desc = _response_model(tool_fns, "ontology_term_details").model_fields[
            "warnings"].description
        assert "router_ambiguous" not in desc
        assert "reserved" in desc.lower()


# ===========================================================================
# Slice 4 — light surface + paper-batch absorption (spec
# docs/tool-specs/2026-08-27-slice4-light-surface.md). Stage 1 RED.
# ===========================================================================


def _param_description(tool_fns, tool_name, param):
    """Joined Field(description=...) text of one wrapper parameter."""
    import typing
    fn = tool_fns[tool_name]
    hints = typing.get_type_hints(fn, include_extras=True)
    hint = hints[param]
    descriptions = [
        getattr(meta, "description", None)
        for meta in getattr(hint, "__metadata__", ())
    ]
    return " ".join(d for d in descriptions if d)


def _param_literal_values(tool_fns, tool_name, param):
    import typing
    fn = tool_fns[tool_name]
    hints = typing.get_type_hints(fn, include_extras=True)
    hint = hints[param]
    inner = typing.get_args(hint)[0] if hasattr(hint, "__metadata__") else hint
    assert typing.get_origin(inner) is typing.Literal, inner
    return set(typing.get_args(inner))


class TestGeneReactionMetaboliteTripletTcdbFields:
    """TCDB cleanup surface (replaces the transport_substrate_resolution
    triplet class): the shared gbm/mbg row model carries tcdb_route /
    tcdb_calls / tcdb_identity / tcdb_direction / attached_tcdb_id /
    tcdb_substrate_system_count, explicit None on non-transport rows
    (union padding survives serialization)."""

    _BASE = {
        "locus_tag": "PMM0974", "gene_name": "urtE",
        "product": "ABC-type urea transporter, ATPase component",
        "evidence_source": "transport",
        "tcdb_family_id": "tcdb:3.A.1.4.5", "tcdb_family_name": "urea porter",
        "metabolite_id": "kegg.compound:C00086", "metabolite_name": "Urea",
    }

    _NEW_FIELDS = ("tcdb_route", "tcdb_calls", "tcdb_identity",
                   "tcdb_direction", "attached_tcdb_id",
                   "tcdb_substrate_system_count")

    def test_retired_fields_gone(self):
        from multiomics_explorer.mcp_server.tools import GeneReactionMetaboliteTriplet
        fields = GeneReactionMetaboliteTriplet.model_fields
        for retired in ("substrate_depth", "tcdb_evidence_score",
                        "transport_substrate_resolution"):
            assert retired not in fields, retired

    @pytest.mark.parametrize("field", _NEW_FIELDS)
    def test_new_field_description_present_and_bounded(self, field):
        from multiomics_explorer.mcp_server.tools import GeneReactionMetaboliteTriplet
        f = GeneReactionMetaboliteTriplet.model_fields[field]
        assert f.description, field
        assert len(f.description) <= 250, field

    def test_field_types(self):
        import typing
        from multiomics_explorer.mcp_server.tools import GeneReactionMetaboliteTriplet
        fields = GeneReactionMetaboliteTriplet.model_fields
        assert "list[str]" in str(fields["tcdb_calls"].annotation)
        assert "float" in str(fields["tcdb_identity"].annotation)
        assert "int" in str(fields["tcdb_substrate_system_count"].annotation)
        route = str(fields["tcdb_route"].annotation)
        assert "'direct'" in route and "'family'" in route

    @pytest.mark.parametrize("direction", ["uptake", "export", "unknown"])
    def test_direction_values_accepted(self, direction):
        from multiomics_explorer.mcp_server.tools import GeneReactionMetaboliteTriplet
        row = GeneReactionMetaboliteTriplet(**self._BASE, tcdb_direction=direction)
        assert row.tcdb_direction == direction

    def test_tcdb_level_kind_literal_has_tc_system(self):
        from pydantic import ValidationError
        from multiomics_explorer.mcp_server.tools import GeneReactionMetaboliteTriplet
        row = GeneReactionMetaboliteTriplet(**self._BASE, tcdb_level_kind="tc_system")
        assert row.tcdb_level_kind == "tc_system"
        with pytest.raises(ValidationError):
            GeneReactionMetaboliteTriplet(
                **self._BASE, tcdb_level_kind="tc_specificity")

    def test_metabolism_row_explicit_none_is_kept_on_the_wire(self):
        from multiomics_explorer.mcp_server.tools import GeneReactionMetaboliteTriplet
        row = GeneReactionMetaboliteTriplet(
            locus_tag="PMM0944", gene_name="ureC", product="urease",
            evidence_source="metabolism",
            reaction_id="kegg.reaction:R00131",
            metabolite_id="kegg.compound:C00086", metabolite_name="Urea",
            **{f: None for f in self._NEW_FIELDS},
        )
        dumped = row.model_dump()
        for f in self._NEW_FIELDS:
            assert f in dumped and dumped[f] is None, f

    def test_descriptions_carry_no_retired_vocabulary(self):
        """Row-field prose must not point at removed TCDB concepts."""
        from multiomics_explorer.mcp_server.tools import GeneReactionMetaboliteTriplet
        joined = " ".join(
            (f.description or "")
            for f in GeneReactionMetaboliteTriplet.model_fields.values())
        joined += " " + (GeneReactionMetaboliteTriplet.__doc__ or "")
        for stale in ("substrate_depth", "tcdb_evidence_score",
                      "substrate_breadth", "tc_specificity",
                      "deepest TCDB attachment"):
            assert stale not in joined, stale

    @pytest.mark.asyncio
    async def test_gbm_wrapper_surfaces_the_columns(self, tool_fns, mock_ctx):
        payload = {
            **_GBM_SAMPLE_API_RETURN,
            "results": [
                {**self._BASE, "tcdb_route": "direct",
                 "tcdb_calls": ["diamond_best_hit", "eggnog"],
                 "tcdb_identity": 71.3, "tcdb_direction": "uptake",
                 "attached_tcdb_id": "tcdb:3.A.1.4.5",
                 "tcdb_substrate_system_count": None},
                {
                    "locus_tag": "PMM0944", "gene_name": "ureC",
                    "product": "urease", "evidence_source": "metabolism",
                    "reaction_id": "kegg.reaction:R00131",
                    "metabolite_id": "kegg.compound:C00086",
                    "metabolite_name": "Urea",
                    **{f: None for f in self._NEW_FIELDS},
                },
            ],
        }
        with patch("multiomics_explorer.api.functions.genes_by_metabolite",
                   return_value=payload):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx, metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4")
        by_src = {r.evidence_source: r for r in result.results}
        assert by_src["transport"].tcdb_calls == ["diamond_best_hit", "eggnog"]
        assert by_src["transport"].tcdb_identity == 71.3
        assert by_src["metabolism"].tcdb_route is None

    @pytest.mark.asyncio
    async def test_mbg_wrapper_surfaces_family_rows(self, tool_fns, mock_ctx):
        payload = {
            **_MBG_SAMPLE_API_RETURN,
            "tcdb_family_substrates_not_shown": None,
            "results": [
                {**self._BASE, "locus_tag": "PMM0673", "gene_name": "phnD",
                 "tcdb_route": "family", "tcdb_family_id": "tcdb:3.A.1.9",
                 "attached_tcdb_id": "tcdb:3.A.1.9",
                 "tcdb_substrate_system_count": 5,
                 "tcdb_calls": ["diamond_best_hit", "diamond_tier", "eggnog"],
                 "tcdb_identity": None, "tcdb_direction": "uptake",
                 "metabolite_id": "kegg.compound:C00009",
                 "metabolite_name": "Orthophosphate"},
            ],
        }
        with patch("multiomics_explorer.api.functions.metabolites_by_gene",
                   return_value=payload):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx, locus_tags=["PMM0673"],
                organism="Prochlorococcus MED4",
                include_tcdb_family_substrates=True)
        row = result.results[0]
        assert row.tcdb_route == "family"
        assert row.tcdb_substrate_system_count == 5
        assert result.tcdb_family_substrates_not_shown is None


class TestListOrganismsAnnotationCapabilityWrapper:
    """Spec §3.3 / §6: `ListOrganismsResult` carries the four ints (default 0)
    and `ListOrganismsResponse.top_annotation_capability` is a typed list of
    `{preferred_name, organism_name, <four counts>}` entries."""

    _COLS = (
        "peptidase_gene_count", "nonpeptidase_homolog_gene_count",
        "interpro_gene_count", "ncbifam_gene_count",
    )

    _ORG = {
        "organism_name": "Alteromonas (MarRef v6)",
        "organism_type": "reference_proteome_match",
        "genus": "Alteromonas", "species": None, "strain": None, "clade": None,
        "ncbi_taxon_id": None, "gene_count": 4200, "publication_count": 1,
        "experiment_count": 2, "treatment_types": [], "omics_types": [],
        "peptidase_gene_count": 148,
        "nonpeptidase_homolog_gene_count": 31,
        "interpro_gene_count": 3746,
        "ncbifam_gene_count": 1379,
    }

    _CAP = [
        {"preferred_name": "Alteromonas (MarRef v6)",
         "organism_name": "Alteromonas (MarRef v6)",
         "peptidase_gene_count": 148, "nonpeptidase_homolog_gene_count": 31,
         "interpro_gene_count": 3746, "ncbifam_gene_count": 1379},
        {"preferred_name": "Prochlorococcus MED4",
         "organism_name": "Prochlorococcus MED4",
         "peptidase_gene_count": 50, "nonpeptidase_homolog_gene_count": 8,
         "interpro_gene_count": 1545, "ncbifam_gene_count": 744},
    ]

    def _envelope(self, **extra):
        return {
            "total_entries": 48, "total_matching": 48,
            "returned": 1, "truncated": True, "not_found": [],
            "results": [self._ORG],
            "top_annotation_capability": self._CAP,
            **extra,
        }

    @pytest.mark.asyncio
    async def test_rows_carry_the_four_counts(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.list_organisms",
                   return_value=self._envelope()):
            result = await tool_fns["list_organisms"](mock_ctx)
        org = result.results[0]
        assert org.peptidase_gene_count == 148
        assert org.nonpeptidase_homolog_gene_count == 31
        assert org.interpro_gene_count == 3746
        assert org.ncbifam_gene_count == 1379

    @pytest.mark.asyncio
    async def test_row_counts_default_to_zero(self, tool_fns, mock_ctx):
        bare = {k: v for k, v in self._ORG.items() if k not in self._COLS}
        with patch("multiomics_explorer.api.functions.list_organisms",
                   return_value=self._envelope(results=[bare])):
            result = await tool_fns["list_organisms"](mock_ctx)
        org = result.results[0]
        for col in self._COLS:
            assert getattr(org, col) == 0, col

    @pytest.mark.asyncio
    async def test_row_field_descriptions_present(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.list_organisms",
                   return_value=self._envelope()):
            result = await tool_fns["list_organisms"](mock_ctx)
        row_model = type(result.results[0])
        names = list(row_model.model_fields)
        for col in self._COLS:
            field = row_model.model_fields[col]
            assert field.description, col
            assert field.annotation is int, col
            # compact, after measured_metabolite_count (spec §3.3)
            assert names.index(col) > names.index("measured_metabolite_count"), col

    @pytest.mark.asyncio
    async def test_envelope_top_annotation_capability_is_typed(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.list_organisms",
                   return_value=self._envelope()):
            result = await tool_fns["list_organisms"](mock_ctx)
        cap = result.top_annotation_capability
        assert len(cap) == 2
        first = cap[0]
        assert not isinstance(first, dict), "entries must be a Pydantic sub-model"
        assert first.preferred_name == "Alteromonas (MarRef v6)"
        assert first.organism_name == "Alteromonas (MarRef v6)"
        assert first.peptidase_gene_count == 148
        assert first.nonpeptidase_homolog_gene_count == 31
        assert first.interpro_gene_count == 3746
        assert first.ncbifam_gene_count == 1379
        entry_model = type(first)
        assert set(entry_model.model_fields) == {
            "preferred_name", "organism_name", *self._COLS}
        for name, field in entry_model.model_fields.items():
            assert field.description, name

    @pytest.mark.asyncio
    async def test_envelope_field_description_names_the_ranking(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.list_organisms",
                   return_value=self._envelope()):
            result = await tool_fns["list_organisms"](mock_ctx)
        field = type(result).model_fields["top_annotation_capability"]
        assert field.description
        assert "peptidase_gene_count" in field.description
        assert "10" in field.description

    @pytest.mark.asyncio
    async def test_envelope_defaults_to_empty_list(self, tool_fns, mock_ctx):
        env = self._envelope()
        env.pop("top_annotation_capability")
        with patch("multiomics_explorer.api.functions.list_organisms",
                   return_value=env):
            result = await tool_fns["list_organisms"](mock_ctx)
        assert result.top_annotation_capability == []

    def test_no_new_filter_param(self, tool_fns):
        import inspect
        params = inspect.signature(tool_fns["list_organisms"]).parameters
        assert "min_peptidase_gene_count" not in params


class TestKGAssertVocabularyBucket:
    """Spec §3.1 / §6: bucket 6 entry shape on the KGAssert model —
    `{name/kind: 'controlled_vocabularies_hash', passed, expected, actual,
    detail}`; older kinds validate without expected/actual."""

    def _bucket(self, passed=True):
        pin = "sha256:" + "6" * 64
        return {
            "name": "controlled_vocabularies_hash",
            "kind": "controlled_vocabularies_hash",
            "passed": passed,
            "expected": pin,
            "actual": pin if passed else "sha256:" + "0" * 64,
            "detail": None if passed else "Vocabulary set differs.",
        }

    def test_kind_literal_accepts_the_new_bucket(self):
        from multiomics_explorer.mcp_server.tools import KGAssert
        a = KGAssert(**self._bucket())
        assert a.kind == "controlled_vocabularies_hash"
        assert a.passed is True
        assert a.expected.startswith("sha256:")
        assert a.actual == a.expected

    def test_failed_bucket_carries_both_hashes(self):
        from multiomics_explorer.mcp_server.tools import KGAssert
        a = KGAssert(**self._bucket(passed=False))
        assert a.passed is False
        assert a.expected != a.actual
        assert a.detail

    def test_absent_hash_is_null_actual(self):
        from multiomics_explorer.mcp_server.tools import KGAssert
        b = self._bucket(passed=False)
        b["actual"] = None
        b["detail"] = "KG predates the vocabulary contract."
        a = KGAssert(**b)
        assert a.actual is None

    def test_expected_actual_optional_on_older_kinds(self):
        from multiomics_explorer.mcp_server.tools import KGAssert
        a = KGAssert(name="node_label:Gene", kind="node_label",
                     passed=True, detail=None)
        assert a.expected is None and a.actual is None

    def test_expected_actual_fields_documented(self):
        from multiomics_explorer.mcp_server.tools import KGAssert
        for name in ("expected", "actual"):
            assert KGAssert.model_fields[name].description, name
        assert "controlled_vocabularies_hash" in KGAssert.model_fields["kind"].description

    def test_kg_identity_surfaces_controlled_vocabularies_hash(self):
        from multiomics_explorer.mcp_server.tools import KGIdentity
        pin = "sha256:" + "6" * 64
        assert "controlled_vocabularies_hash" in KGIdentity.model_fields
        assert KGIdentity.model_fields["controlled_vocabularies_hash"].description
        assert KGIdentity(controlled_vocabularies_hash=pin).controlled_vocabularies_hash == pin
        assert KGIdentity().controlled_vocabularies_hash is None

    def test_full_response_with_bucket_six(self):
        from multiomics_explorer.mcp_server.tools import KGReleaseInfoResponse
        report = TestKGReleaseInfoTool()._ok_report()
        report["kg"]["controlled_vocabularies_hash"] = "sha256:" + "6" * 64
        report["asserts"].append(self._bucket())
        resp = KGReleaseInfoResponse(**report)
        assert resp.asserts[-1].kind == "controlled_vocabularies_hash"
        assert resp.kg.controlled_vocabularies_hash == "sha256:" + "6" * 64


class TestClusterTypeDescriptionsAndFilterType:
    """Spec §3.4: `VALID_CLUSTER_TYPES` is description-only — the two
    `cluster_type` Field descriptions point at `list_filter_values`, and
    `list_filter_values` accepts `filter_type='cluster_type'`."""

    @pytest.mark.parametrize("tool", ["list_clustering_analyses", "gene_clusters_by_gene"])
    def test_cluster_type_description_points_at_list_filter_values(self, tool_fns, tool):
        desc = _param_description(tool_fns, tool, "cluster_type")
        assert "list_filter_values" in desc, desc
        assert "cluster_type" in desc, desc

    @pytest.mark.parametrize("tool", ["list_clustering_analyses", "gene_clusters_by_gene"])
    def test_cluster_type_description_lists_the_six_offline_values(self, tool_fns, tool):
        desc = _param_description(tool_fns, tool, "cluster_type")
        for v in ("condition_comparison", "diel", "time_course",
                  "expression_bin", "decay_pattern", "genomic_island"):
            assert v in desc, (tool, v)

    def test_filter_type_literal_accepts_cluster_type(self, tool_fns):
        values = _param_literal_values(tool_fns, "list_filter_values", "filter_type")
        assert "cluster_type" in values

    def test_filter_type_description_mentions_cluster_type(self, tool_fns):
        desc = _param_description(tool_fns, "list_filter_values", "filter_type")
        assert "cluster_type" in desc

    @pytest.mark.asyncio
    async def test_wrapper_forwards_cluster_type_rows(self, tool_fns, mock_ctx):
        payload = {
            "filter_type": "cluster_type", "total_entries": 6, "returned": 6,
            "truncated": False, "warnings": [],
            "results": [
                {"value": v, "applies_to": ["ClusteringAnalysis"],
                 "description": "How the analysis grouped genes",
                 "source": "vocabulary"}
                for v in ("time_course", "diel", "condition_comparison",
                          "expression_bin", "decay_pattern", "genomic_island")
            ],
        }
        with patch("multiomics_explorer.api.functions.list_filter_values",
                   return_value=payload) as mock_api:
            result = await tool_fns["list_filter_values"](
                mock_ctx, filter_type="cluster_type")
        assert mock_api.call_args.kwargs["filter_type"] == "cluster_type"
        assert result.filter_type == "cluster_type"
        assert result.returned == 6
        assert {r.value for r in result.results} == {
            "time_course", "diel", "condition_comparison",
            "expression_bin", "decay_pattern", "genomic_island"}
        assert all(r.source == "vocabulary" for r in result.results)
        assert all(r.applies_to == ["ClusteringAnalysis"] for r in result.results)


class TestSlice4NoNewTool:
    """Slice 4 is Mode B — no new tool; EXPECTED_TOOLS stays at 42."""

    def test_expected_tools_unchanged(self, tool_fns):
        assert len(EXPECTED_TOOLS) == 45  # 44 -> 45: gene_set_enrichment (43 -> 44: de_table_qc)
        assert sorted(tool_fns) == sorted(EXPECTED_TOOLS)


# ---------------------------------------------------------------------------
# Bare metabolite-ID coercion (backlog 3.2, Mode B) — envelope keys + docs
# ---------------------------------------------------------------------------

_METABOLITE_ID_TOOLS = [
    "list_metabolites", "genes_by_metabolite", "metabolites_by_gene",
    "list_metabolite_assays", "metabolites_by_quantifies_assay",
    "metabolites_by_flags_assay", "assays_by_metabolite",
]


def _response_model(tool_fns, name):
    import inspect
    return inspect.signature(tool_fns[name]).return_annotation


def _param_description(tool_fns, name, param):
    import typing
    hints = typing.get_type_hints(tool_fns[name], include_extras=True)
    ann = hints[param]
    for meta in getattr(ann, "__metadata__", ()):
        if getattr(meta, "description", None):
            return meta.description
    raise AssertionError(f"{name}.{param} has no Field(description=...)")


class TestMetaboliteIdCoercionWrappers:
    """Mode B — no new tool; every metabolite-ID tool's response model gains
    `resolved_aliases` + `warnings` and its two ID params document bare IDs."""

    def test_expected_tools_unchanged(self, tool_fns):
        assert len(EXPECTED_TOOLS) == 45  # 44 -> 45: gene_set_enrichment (43 -> 44: de_table_qc)
        assert sorted(tool_fns) == sorted(EXPECTED_TOOLS)

    @pytest.mark.parametrize("name", _METABOLITE_ID_TOOLS)
    def test_resolved_aliases_field(self, tool_fns, name):
        model = _response_model(tool_fns, name)
        field = model.model_fields["resolved_aliases"]
        assert field.annotation == dict[str, list[str]]
        assert field.get_default(call_default_factory=True) == {}
        assert field.description, f"{name}: resolved_aliases needs a description"

    @pytest.mark.parametrize("name", _METABOLITE_ID_TOOLS)
    def test_warnings_field(self, tool_fns, name):
        model = _response_model(tool_fns, name)
        field = model.model_fields["warnings"]
        assert field.annotation == list[str]
        assert field.get_default(call_default_factory=True) == []
        assert field.description, f"{name}: warnings needs a description"

    @pytest.mark.parametrize("name", _METABOLITE_ID_TOOLS)
    @pytest.mark.parametrize("param", ["metabolite_ids", "exclude_metabolite_ids"])
    def test_param_description_mentions_bare_ids(self, tool_fns, name, param):
        desc = _param_description(tool_fns, name, param)
        assert "bare" in desc.lower(), f"{name}.{param}: {desc!r}"
        assert "resolved_aliases" in desc, f"{name}.{param}: {desc!r}"
        assert len(desc) <= 250, f"{name}.{param} is {len(desc)} chars"


# ---------------------------------------------------------------------------
# Bare term / group ID coercion + locus-tag case-mismatch warning
# (llm-review 2b.3 Task 2) — no new tool; response models gain
# `resolved_aliases` (term/group tools) and `warnings` (locus-tag batch
# tools that lacked it); term_ids / group_ids Field text documents bare IDs.
# ---------------------------------------------------------------------------

_TERM_ID_TOOLS = ["genes_by_ontology", "ontology_term_details"]
_GROUP_ID_TOOLS = ["genes_by_homolog_group", "differential_expression_by_ortholog"]
_ENRICHMENT_TERM_ID_TOOLS = ["pathway_enrichment", "cluster_enrichment"]

# Locus-tag batch tools that gained the case-mismatch warning branch. Every
# one of these already carries (or now carries) a `warnings: list[str]`
# response field appended with `_case_mismatch_warnings`.
_LOCUS_TAG_WARNING_TOOLS = [
    "gene_overview", "gene_details", "gene_homologs", "gene_aa_sequence",
    "gene_neighbors", "gene_ontology_terms", "differential_expression_by_gene",
    "gene_response_profile", "gene_derived_metrics", "gene_clusters_by_gene",
    "metabolites_by_gene",
]


class TestBareTermGroupIdCoercionWrappers:
    """`resolved_aliases: dict[str, list[str]]` on the term/group-ID tools."""

    def test_expected_tools_unchanged(self, tool_fns):
        assert len(EXPECTED_TOOLS) == 45  # 44 -> 45: gene_set_enrichment (43 -> 44: de_table_qc)
        assert sorted(tool_fns) == sorted(EXPECTED_TOOLS)

    @pytest.mark.parametrize("name", _TERM_ID_TOOLS + _GROUP_ID_TOOLS)
    def test_resolved_aliases_field(self, tool_fns, name):
        model = _response_model(tool_fns, name)
        field = model.model_fields["resolved_aliases"]
        assert field.annotation == dict[str, list[str]]
        assert field.get_default(call_default_factory=True) == {}
        assert field.description, f"{name}: resolved_aliases needs a description"

    @pytest.mark.parametrize("name", _TERM_ID_TOOLS)
    def test_term_ids_param_mentions_bare_ids(self, tool_fns, name):
        desc = _param_description(tool_fns, name, "term_ids")
        assert "bare" in desc.lower(), f"{name}.term_ids: {desc!r}"
        assert "resolved_aliases" in desc, f"{name}.term_ids: {desc!r}"
        assert len(desc) <= 250, f"{name}.term_ids is {len(desc)} chars"

    @pytest.mark.parametrize("name", _GROUP_ID_TOOLS)
    def test_group_ids_param_mentions_bare_ids(self, tool_fns, name):
        desc = _param_description(tool_fns, name, "group_ids")
        assert "bare" in desc.lower(), f"{name}.group_ids: {desc!r}"
        assert "resolved_aliases" in desc, f"{name}.group_ids: {desc!r}"
        assert len(desc) <= 250, f"{name}.group_ids is {len(desc)} chars"

    @pytest.mark.parametrize("name", _ENRICHMENT_TERM_ID_TOOLS)
    def test_enrichment_term_ids_param_mentions_bare_ids(self, tool_fns, name):
        desc = _param_description(tool_fns, name, "term_ids")
        assert "bare" in desc.lower(), f"{name}.term_ids: {desc!r}"
        assert len(desc) <= 250, f"{name}.term_ids is {len(desc)} chars"

    @pytest.mark.parametrize("name", _ENRICHMENT_TERM_ID_TOOLS)
    def test_term_validation_carries_resolved_aliases(self, tool_fns, name):
        """pathway_enrichment / cluster_enrichment nest resolved_aliases
        inside `term_validation` (a passthrough of genes_by_ontology's
        validation buckets), not as a top-level response field."""
        model = _response_model(tool_fns, name)
        tv_model = model.model_fields["term_validation"].annotation
        field = tv_model.model_fields["resolved_aliases"]
        assert field.annotation == dict[str, list[str]]
        assert field.get_default(call_default_factory=True) == {}

class TestGroupIdToolsWarnings:
    """backlog 2b.12: the two group-ID coercing tools carry `warnings` like
    every other coercing tool (list_metabolites, genes_by_ontology, …)."""

    @pytest.mark.parametrize("name", _GROUP_ID_TOOLS)
    def test_warnings_field_present(self, tool_fns, name):
        model = _response_model(tool_fns, name)
        field = model.model_fields["warnings"]
        assert field.annotation == list[str]
        assert field.get_default(call_default_factory=True) == []
        assert "advisory" in field.description.lower()


class TestLocusTagCaseMismatchWarningWrappers:
    """`warnings: list[str]` present on every locus-tag batch tool named in
    the 2b.3 Task 2 brief (append-only; never a second key)."""

    def test_expected_tools_unchanged(self, tool_fns):
        assert len(EXPECTED_TOOLS) == 45  # 44 -> 45: gene_set_enrichment (43 -> 44: de_table_qc)
        assert sorted(tool_fns) == sorted(EXPECTED_TOOLS)

    @pytest.mark.parametrize("name", _LOCUS_TAG_WARNING_TOOLS)
    def test_warnings_field_present(self, tool_fns, name):
        model = _response_model(tool_fns, name)
        field = model.model_fields["warnings"]
        assert field.annotation == list[str]
        assert field.get_default(call_default_factory=True) == []
        assert field.description, f"{name}: warnings needs a description"


def test_no_tool_emits_output_schema():
    """Spec D1: outputSchema is never sent on tools/list (the host never passes it to the model)."""
    import asyncio
    from fastmcp import FastMCP
    from multiomics_explorer.mcp_server.tools import register_tools

    mcp = FastMCP("t")
    register_tools(mcp)

    async def _run():
        return [(t.name, t.to_mcp_tool().outputSchema) for t in await mcp.list_tools()]

    leaking = [name for name, schema in asyncio.run(_run()) if schema]
    assert leaking == [], f"tools still emitting outputSchema: {leaking}"


def _all_tool_input_schemas() -> dict[str, dict]:
    """{tool_name: inputSchema} from a fresh FastMCP with register_tools (no Neo4j)."""
    import asyncio
    from fastmcp import FastMCP
    from multiomics_explorer.mcp_server.tools import register_tools

    mcp = FastMCP("t")
    register_tools(mcp)

    async def _run():
        return {t.name: t.to_mcp_tool().inputSchema for t in await mcp.list_tools()}

    return asyncio.run(_run())


@pytest.mark.parametrize("tool,expected,forbidden", [
    ("metabolites_by_quantifies_assay",
     {"min_value", "max_value", "min_percentile", "max_percentile", "max_rank"},
     {"value_min", "value_max", "metric_percentile_min", "metric_percentile_max", "rank_by_metric_max"}),
    ("list_metabolites", {"min_mass", "max_mass"}, {"mass_min", "mass_max"}),
])
def test_r1_range_param_names(tool, expected, forbidden):
    props = set(_all_tool_input_schemas()[tool]["properties"])
    assert expected <= props
    assert not (forbidden & props)


def test_r3_publication_dois_everywhere():
    """R3: ID batches are plural — no tool exposes the singular list-typed
    name. 11 tools had `publication_doi` renamed to `publication_dois`;
    `list_publications` and `discussed_by_publication` already used the
    plural — 13 tools carry `publication_dois` in total (14 with
    de_table_qc)."""
    schemas = _all_tool_input_schemas()
    singular = [n for n, s in schemas.items() if "publication_doi" in s["properties"]]
    assert singular == [], singular
    plural = [n for n, s in schemas.items() if "publication_dois" in s["properties"]]
    assert len(plural) == 14, plural  # 13 -> 14: de_table_qc


def _enum_choices(schema_prop: dict) -> set:
    """String-enum choices from a `Literal[...] | None` JSON schema property."""
    if "enum" in schema_prop:
        return set(schema_prop["enum"])
    return {
        v for branch in schema_prop.get("anyOf", [])
        for v in branch.get("enum", [])
    }


def test_r4_row_field_named_filters():
    """R4: filter params named after the row field they filter.
    genes_by_numeric_metric.bucket -> metric_bucket,
    genes_by_boolean_metric.flag -> flag_value,
    genes_by_function.category (str) -> gene_categories (list[str]),
    differential_expression_by_ortholog.direction gains 'both'."""
    schemas = _all_tool_input_schemas()

    numeric_props = schemas["genes_by_numeric_metric"]["properties"]
    assert "metric_bucket" in numeric_props
    assert "bucket" not in numeric_props

    boolean_props = schemas["genes_by_boolean_metric"]["properties"]
    assert "flag_value" in boolean_props
    assert "flag" not in boolean_props
    assert _enum_choices(boolean_props["flag_value"]) == set()  # bool, not enum

    function_props = schemas["genes_by_function"]["properties"]
    assert "gene_categories" in function_props
    assert "category" not in function_props
    gc_branches = function_props["gene_categories"].get("anyOf", [])
    assert any(b.get("type") == "array" for b in gc_branches), gc_branches

    direction_prop = schemas["differential_expression_by_ortholog"]["properties"]["direction"]
    assert _enum_choices(direction_prop) == {"up", "down", "both"}


# ---------------------------------------------------------------------------
# R2 (llm-review 2b.5): vocabulary filters are list[str] under the KG
# property name; shared OntologyKey enum.
# ---------------------------------------------------------------------------

def _is_string_array(prop: dict) -> bool:
    """True if a JSON-schema property is list[str] (optionally nullable):
    either `{"type": "array", "items": {"type": "string"}}` directly, or
    that same shape as one branch of an `anyOf` (the nullable-Optional
    encoding FastMCP/Pydantic emits for `list[str] | None`)."""
    def _is_array_of_strings(branch: dict) -> bool:
        return (
            branch.get("type") == "array"
            and branch.get("items", {}).get("type") == "string"
        )
    if _is_array_of_strings(prop):
        return True
    return any(_is_array_of_strings(b) for b in prop.get("anyOf", []))


def _enum_values(prop: dict) -> set:
    """Every enum choice reachable from a JSON-schema property — collects
    every `enum` list found under `anyOf` / `items`, at any nesting depth
    (covers a flat `Literal[...]`, `Literal[...] | None`, and the
    `list[Literal[...]] | Literal[...] | None` shape FastMCP/Pydantic emits
    for a "one ontology or a list of them" param)."""
    values: set = set()

    def _collect(node: dict) -> None:
        if "enum" in node:
            values.update(node["enum"])
        if "items" in node:
            _collect(node["items"])
        for branch in node.get("anyOf", []):
            _collect(branch)

    _collect(prop)
    return values


# compartment stays scalar (str | None) on every tool — this task's list[str]
# conversion is scoped to treatment_type / background_factors / growth_phases
# (list_publications) and omics_type (list_clustering_analyses,
# list_derived_metrics) only. Left out of _VOCAB deliberately: asserting
# _is_string_array on a param this task never touches would be a permanent
# false failure, not a regression guard.
_VOCAB = ("treatment_type", "background_factors", "growth_phases", "omics_type")


def test_r2_vocab_filters_are_lists_everywhere():
    for name, s in _all_tool_input_schemas().items():
        for p in _VOCAB:
            if p in s["properties"]:
                assert _is_string_array(s["properties"][p]), f"{name}.{p} is not list[str]"
        assert "treatment_types" not in s["properties"], name


def test_ontology_param_is_enum_everywhere():
    from typing import get_args
    from multiomics_explorer.mcp_server.params import OntologyKey

    keys = set(get_args(OntologyKey))
    for name, s in _all_tool_input_schemas().items():
        if "ontology" in s["properties"]:
            assert _enum_values(s["properties"]["ontology"]) == keys, name


def _all_tool_descriptions() -> dict[str, str]:
    """{tool_name: description} from a fresh FastMCP with register_tools (no Neo4j).

    The docstring IS the MCP description — FastMCP passes it through verbatim
    (cleandoc'd), so this is exactly what an agent reads at tool-listing time.
    """
    import asyncio

    from fastmcp import FastMCP

    from multiomics_explorer.mcp_server.tools import register_tools

    mcp = FastMCP("t")
    register_tools(mcp)

    async def _run():
        return {t.name: t.description or "" for t in await mcp.list_tools()}

    return asyncio.run(_run())


@pytest.mark.parametrize("tool_name", sorted(_all_tool_descriptions()))
def test_description_follows_five_slot_template(tool_name):
    """Every tool description is the five-slot template, within budget.

    Slots, one per line with a single blank line after the first:
    Does / Use when-not when / Filters / Returns / docs://tools/{name}.
    Split on "\\n" (not "\\n\\n") so a stray internal blank line fails loudly.
    See `.claude/skills/layer-rules/references/layer-boundaries.md` rule 10.
    """
    from scripts.build_about_content import DESCRIPTION_MAX_CHARS

    desc = _all_tool_descriptions()[tool_name]
    assert len(desc) <= DESCRIPTION_MAX_CHARS, f"{tool_name}: {len(desc)} chars"

    lines = desc.split("\n")
    assert len(lines) == 6, f"{tool_name}: {len(lines)} lines, expected 6"

    does = lines[0]
    assert does.strip(), f"{tool_name}: empty first slot"
    assert does[0].isupper(), f"{tool_name}: {does[:30]!r}"
    assert does.split()[0] not in ("This", "The", "A", "An", "Tool"), tool_name
    assert lines[1] == "", f"{tool_name}: expected one blank line after slot 1"
    assert lines[2].startswith("Use "), f"{tool_name}: {lines[2][:40]!r}"
    assert lines[3].startswith("Filters: "), f"{tool_name}: {lines[3][:40]!r}"
    assert lines[4].startswith("Returns: "), f"{tool_name}: {lines[4][:40]!r}"
    assert lines[5].startswith(f"docs://tools/{tool_name}"), f"{tool_name}: {lines[5][:60]!r}"


# ---------------------------------------------------------------------------
# Silent-drop warnings (spec docs/tool-specs/2026-10-13-silent-drop-warnings.md)
# ---------------------------------------------------------------------------

class TestGenesByOntologySizeFilteredWrapper:
    """2c.3: GenesByOntologyResponse exposes size_filtered_terms /
    size_filtered_genes (int, default 0)."""

    _BASE = TestGenesByOntologyWrapper._SAMPLE_API_RETURN

    async def _call(self, tool_fns, mock_ctx, api_return, **kw):
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            return_value=api_return,
        ):
            return await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="go_bp",
                organism="Prochlorococcus MED4", level=1, **kw,
            )

    @pytest.mark.asyncio
    async def test_fields_passed_through(self, tool_fns, mock_ctx):
        api_return = {
            **self._BASE,
            "size_filtered_terms": 20,
            "size_filtered_genes": 41,
            "warnings": ["20 terms (41 genes not otherwise covered) fell "
                         "outside ..."],
        }
        result = await self._call(tool_fns, mock_ctx, api_return)
        assert result.size_filtered_terms == 20
        assert result.size_filtered_genes == 41
        dumped = result.model_dump()
        assert dumped["size_filtered_terms"] == 20
        assert dumped["size_filtered_genes"] == 41

    @pytest.mark.asyncio
    async def test_fields_default_zero(self, tool_fns, mock_ctx):
        result = await self._call(tool_fns, mock_ctx, dict(self._BASE))
        assert result.size_filtered_terms == 0
        assert result.size_filtered_genes == 0

    @pytest.mark.asyncio
    async def test_omitted_bounds_reach_api_as_defaults(self, tool_fns, mock_ctx):
        """backlog 2d.8: omitted size bounds reach the api as its default
        markers (so it can warn); explicit ones as plain ints."""
        from multiomics_explorer.api.functions import _is_default_size
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            return_value=dict(self._BASE),
        ) as m:
            await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="go_bp",
                organism="Prochlorococcus MED4", level=1,
            )
            kw = m.call_args.kwargs
            assert kw["min_gene_set_size"] == 5
            assert kw["max_gene_set_size"] == 500
            assert _is_default_size(kw["min_gene_set_size"])
            assert _is_default_size(kw["max_gene_set_size"])
            await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="go_bp",
                organism="Prochlorococcus MED4", level=1,
                min_gene_set_size=5, max_gene_set_size=500,
            )
            kw = m.call_args.kwargs
            assert not _is_default_size(kw["min_gene_set_size"])
            assert not _is_default_size(kw["max_gene_set_size"])

    @pytest.mark.asyncio
    async def test_no_ctx_warning_without_api_size_warning(
            self, tool_fns, mock_ctx):
        """Both bounds explicit: size_filtered_terms > 0 but no warning is
        due (api._size_warning_due), so the wrapper logs none."""
        api_return = {**self._BASE, "size_filtered_terms": 3,
                      "size_filtered_genes": 1, "warnings": []}
        await self._call(tool_fns, mock_ctx, api_return,
                         min_gene_set_size=5, max_gene_set_size=500)
        msgs = [c.args[0] for c in mock_ctx.warning.call_args_list]
        assert not any("gene_set_size" in m for m in msgs), msgs

    def test_model_declares_int_fields(self, tool_fns):
        import typing
        fn = tool_fns["genes_by_ontology"]
        model = typing.get_type_hints(fn)["return"]
        for name in ("size_filtered_terms", "size_filtered_genes"):
            assert name in model.model_fields, name
            f = model.model_fields[name]
            assert f.annotation is int
            assert f.default == 0
            assert f.description


class TestMetabolitesByGeneNoFormulaWrapper:
    """2c.4: MetabolitesByGeneResponse exposes no_formula_excluded +
    no_formula_excluded_metabolites (int | None, None when the element
    filter is unset)."""

    _BASE = _MBG_SAMPLE_API_RETURN

    async def _call(self, tool_fns, mock_ctx, api_return, **kw):
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=api_return,
        ):
            return await tool_fns["metabolites_by_gene"](
                mock_ctx, locus_tags=["PMM0913"],
                organism="Prochlorococcus MED4", **kw,
            )

    @pytest.mark.asyncio
    async def test_fields_passed_through(self, tool_fns, mock_ctx):
        api_return = {
            **self._BASE,
            "no_formula_excluded": 159,
            "no_formula_excluded_metabolites": 158,
        }
        result = await self._call(
            tool_fns, mock_ctx, api_return, metabolite_elements=["N"])
        assert result.no_formula_excluded == 159
        assert result.no_formula_excluded_metabolites == 158

    @pytest.mark.asyncio
    async def test_fields_none_when_absent(self, tool_fns, mock_ctx):
        api_return = {
            k: v for k, v in self._BASE.items()
            if k not in ("no_formula_excluded",
                         "no_formula_excluded_metabolites")
        }
        result = await self._call(tool_fns, mock_ctx, api_return)
        assert result.no_formula_excluded is None
        assert result.no_formula_excluded_metabolites is None

    @pytest.mark.asyncio
    async def test_zero_is_kept_not_nulled(self, tool_fns, mock_ctx):
        api_return = {
            **self._BASE,
            "no_formula_excluded": 0,
            "no_formula_excluded_metabolites": 0,
        }
        result = await self._call(
            tool_fns, mock_ctx, api_return, metabolite_elements=["N"])
        assert result.no_formula_excluded == 0
        assert result.no_formula_excluded_metabolites == 0

    def test_model_declares_optional_int_fields(self):
        from multiomics_explorer.mcp_server.tools import (
            MetabolitesByGeneResponse,
        )
        for name in ("no_formula_excluded",
                     "no_formula_excluded_metabolites"):
            assert name in MetabolitesByGeneResponse.model_fields, name
            f = MetabolitesByGeneResponse.model_fields[name]
            assert f.default is None
            assert f.description


class TestListMetabolitesNoFormulaWrapper:
    """2c.4: ListMetabolitesResponse exposes no_formula_excluded
    (int | None, None when `elements` is unset)."""

    _BASE = _LM_SAMPLE_API_RETURN

    async def _call(self, tool_fns, mock_ctx, api_return, **kw):
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=api_return,
        ):
            return await tool_fns["list_metabolites"](mock_ctx, **kw)

    @pytest.mark.asyncio
    async def test_field_passed_through(self, tool_fns, mock_ctx):
        api_return = {**self._BASE, "no_formula_excluded": 374}
        result = await self._call(
            tool_fns, mock_ctx, api_return, elements=["N"])
        assert result.no_formula_excluded == 374

    @pytest.mark.asyncio
    async def test_field_none_when_absent(self, tool_fns, mock_ctx):
        api_return = {
            k: v for k, v in self._BASE.items()
            if k != "no_formula_excluded"
        }
        result = await self._call(tool_fns, mock_ctx, api_return)
        assert result.no_formula_excluded is None

    @pytest.mark.asyncio
    async def test_zero_is_kept_not_nulled(self, tool_fns, mock_ctx):
        api_return = {**self._BASE, "no_formula_excluded": 0}
        result = await self._call(
            tool_fns, mock_ctx, api_return, elements=["N"])
        assert result.no_formula_excluded == 0

    def test_model_declares_optional_int_field(self):
        from multiomics_explorer.mcp_server.tools import (
            ListMetabolitesResponse,
        )
        assert "no_formula_excluded" in ListMetabolitesResponse.model_fields
        f = ListMetabolitesResponse.model_fields["no_formula_excluded"]
        assert f.default is None
        assert f.description


class TestListExperimentsCocultureRoleWrapper:
    """Backlog 2c.6 — list_experiments `coculture_role` param, verbose
    `coculture_partners` (CoculturePartner rows), `by_coculture_role`
    envelope. Spec: docs/tool-specs/list_experiments-coculture-role.md."""

    _SUMMARY = {
        "total_entries": 209, "total_matching": 53,
        "by_organism": [], "by_treatment_type": [], "by_background_factors": [],
        "by_omics_type": [], "by_publication": [], "by_table_scope": [],
        "by_coculture_role": [
            {"coculture_role": "background", "count": 48},
            {"coculture_role": "treatment", "count": 5},
        ],
        "time_course_count": 0, "score_max": None, "score_median": None,
        "returned": 0, "truncated": True, "results": [],
    }

    _EXP = {
        "experiment_id": "exp_marinobacter",
        "experiment_name": "Marinobacter side",
        "publication_doi": "10.1234/x",
        "authors": [],
        "organism_name": "Marinobacter adhaerens HP15",
        "treatment_type": ["nitrogen"],
        "background_factors": ["coculture"],
        "coculture_partner": ["Alteromonas (MarRef v6)", "Synechococcus sp. BL107"],
        "omics_type": "RNASEQ",
        "is_time_course": False,
        "table_scope": "all_detected_genes",
        "table_scope_detail": None,
        "gene_count": 10, "distinct_gene_count": 10,
        "genes_by_status": {"significant_up": 1, "significant_down": 1,
                            "not_significant": 8},
    }

    _PARTNERS = [
        {"name": "Alteromonas (MarRef v6)", "role": "background",
         "organism_id": "insdc.gcf:GCF_000000000.1",
         "organism_type": "reference_proteome_match"},
        {"name": "Synechococcus sp. BL107", "role": "background",
         "organism_id": "insdc.gcf:GCF_000153805.1",
         "organism_type": "genome_strain"},
    ]

    def _detail(self, **row_overrides):
        import copy
        row = copy.deepcopy(self._EXP)
        row.update(copy.deepcopy(row_overrides))
        return {**self._SUMMARY, "returned": 1, "truncated": True,
                "results": [row]}

    # --- param surface ---
    def test_coculture_role_param_in_schema_as_enum(self):
        props = _all_tool_input_schemas()["list_experiments"]["properties"]
        assert "coculture_role" in props
        sig = json.dumps(props["coculture_role"])
        assert '"treatment"' in sig and '"background"' in sig
        branches = props["coculture_role"].get("anyOf", [])
        enums = [b.get("enum") for b in branches if "enum" in b]
        assert enums and set(enums[0]) == {"treatment", "background"}
        assert any(b.get("type") == "null" for b in branches)
        assert props["coculture_role"].get("default") is None
        assert props["coculture_role"].get("description")

    def test_coculture_role_type_hint_literal(self, tool_fns):
        import typing
        hints = typing.get_type_hints(tool_fns["list_experiments"],
                                      include_extras=True)
        hint = str(hints.get("coculture_role"))
        assert "Literal" in hint
        assert "'treatment'" in hint and "'background'" in hint
        assert "None" in hint

    def test_coculture_role_placed_after_coculture_partner(self, tool_fns):
        import inspect
        names = list(inspect.signature(tool_fns["list_experiments"]).parameters)
        assert names.index("coculture_role") == names.index("coculture_partner") + 1

    @pytest.mark.asyncio
    async def test_coculture_role_forwarded_to_api(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._SUMMARY,
        ) as mock_api:
            await tool_fns["list_experiments"](
                mock_ctx, coculture_partner="Alteromonas",
                coculture_role="background", summary=True,
            )
        kw = mock_api.call_args[1]
        assert kw["coculture_role"] == "background"
        assert kw["coculture_partner"] == "Alteromonas"

    @pytest.mark.asyncio
    async def test_coculture_role_default_none_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._SUMMARY,
        ) as mock_api:
            await tool_fns["list_experiments"](mock_ctx, summary=True)
        assert mock_api.call_args[1]["coculture_role"] is None

    @pytest.mark.asyncio
    async def test_api_value_error_becomes_tool_error(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            side_effect=ValueError(
                "coculture_role must be one of 'treatment', 'background'"),
        ):
            with pytest.raises(ToolError, match="treatment"):
                await tool_fns["list_experiments"](mock_ctx, coculture_role="x")

    # --- envelope ---
    @pytest.mark.asyncio
    async def test_by_coculture_role_on_response(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._SUMMARY,
        ):
            result = await tool_fns["list_experiments"](mock_ctx, summary=True)
        roles = {b.coculture_role: b.count for b in result.by_coculture_role}
        assert roles == {"background": 48, "treatment": 5}

    @pytest.mark.asyncio
    async def test_by_coculture_role_on_detail_response(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._detail(),
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        assert len(result.by_coculture_role) == 2

    @pytest.mark.asyncio
    async def test_by_coculture_role_defaults_empty(self, tool_fns, mock_ctx):
        api_ret = {k: v for k, v in self._SUMMARY.items()
                   if k != "by_coculture_role"}
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=api_ret,
        ):
            result = await tool_fns["list_experiments"](mock_ctx, summary=True)
        assert result.by_coculture_role == []

    def test_by_coculture_role_in_response_model_dump(self, tool_fns):
        import asyncio
        ctx = MagicMock()
        ctx.request_context.lifespan_context.conn = MagicMock()
        ctx.info = AsyncMock()
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._SUMMARY,
        ):
            result = asyncio.run(tool_fns["list_experiments"](ctx, summary=True))
        dumped = result.model_dump()
        assert dumped["by_coculture_role"][0] == {
            "coculture_role": "background", "count": 48}

    # --- verbose rows ---
    @pytest.mark.asyncio
    async def test_verbose_coculture_partners_validate(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._detail(coculture_partners=self._PARTNERS),
        ):
            result = await tool_fns["list_experiments"](mock_ctx, verbose=True)
        cps = result.results[0].coculture_partners
        assert [c.name for c in cps] == result.results[0].coculture_partner
        assert cps[0].role == "background"
        assert cps[0].organism_id == "insdc.gcf:GCF_000000000.1"
        assert cps[0].organism_type == "reference_proteome_match"
        assert cps[1].organism_type == "genome_strain"

    @pytest.mark.asyncio
    async def test_verbose_coculture_partners_serialize(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._detail(coculture_partners=self._PARTNERS),
        ):
            result = await tool_fns["list_experiments"](mock_ctx, verbose=True)
        row = result.results[0].model_dump()
        assert row["coculture_partners"] == self._PARTNERS

    @pytest.mark.asyncio
    async def test_phage_partner_validates(self, tool_fns, mock_ctx):
        phage = [{"name": "Phage", "role": "treatment",
                  "organism_id": "ncbitaxon:10239", "organism_type": "treatment"}]
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._detail(coculture_partner=["Phage"],
                                      treatment_type=["viral"],
                                      coculture_partners=phage),
        ):
            result = await tool_fns["list_experiments"](mock_ctx, verbose=True)
        cp = result.results[0].coculture_partners[0]
        assert (cp.name, cp.role, cp.organism_id, cp.organism_type) == (
            "Phage", "treatment", "ncbitaxon:10239", "treatment")

    @pytest.mark.asyncio
    async def test_coculture_partners_default_empty(self, tool_fns, mock_ctx):
        """Compact rows (no key from api) -> default []."""
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._detail(),
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        assert result.results[0].coculture_partners == []

    @pytest.mark.asyncio
    async def test_coculture_partner_missing_field_rejected(self, tool_fns, mock_ctx):
        """CoculturePartner requires name/role/organism_id/organism_type."""
        bad = [{"name": "Phage", "role": "treatment"}]
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._detail(coculture_partners=bad),
        ):
            with pytest.raises(Exception):
                await tool_fns["list_experiments"](mock_ctx, verbose=True)


class TestListFilterValuesPartnerRoleWrapper:
    """Backlog 2c.6 — list_filter_values filter_type='partner_role'."""

    def test_filter_type_literal_includes_partner_role(self, tool_fns):
        import typing
        hints = typing.get_type_hints(tool_fns["list_filter_values"],
                                      include_extras=True)
        assert "partner_role" in str(hints.get("filter_type"))

    def test_filter_type_schema_enum_includes_partner_role(self):
        props = _all_tool_input_schemas()["list_filter_values"]["properties"]
        assert "partner_role" in props["filter_type"]["enum"]
        assert "partner_role" in props["filter_type"].get("description", "")

    @pytest.mark.asyncio
    async def test_partner_role_branch_is_edge_scoped(self, tool_fns, mock_ctx):
        api_return = {
            "filter_type": "partner_role",
            "description": "Role of a coculture partner",
            "total_entries": 2, "returned": 2, "truncated": False,
            "warnings": [],
            "results": [
                {"value": "background", "applies_to": ["Tests_coculture_with"],
                 "source": "vocabulary", "description": "culture context"},
                {"value": "treatment", "applies_to": ["Tests_coculture_with"],
                 "source": "vocabulary", "description": "the contrast"},
            ],
        }
        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            return_value=api_return,
        ) as mock_api:
            result = await tool_fns["list_filter_values"](
                mock_ctx, filter_type="partner_role",
            )
        assert mock_api.call_args[1]["filter_type"] == "partner_role"
        assert result.filter_type == "partner_role"
        assert {r.value for r in result.results} == {"treatment", "background"}
        assert all(r.applies_to == ["Tests_coculture_with"] for r in result.results)


# ---------------------------------------------------------------------------
# Metabolite identity surface (spec docs/tool-specs/metabolite-identity-surface.md)
# §B/§C/§C2 list_metabolites, §D assay stereo_assignment, §E filter types.
# No new tool — EXPECTED_TOOLS unchanged.
# ---------------------------------------------------------------------------

# Frozen Pydantic wording (spec §C / §C2) — exact match.
_MIS_KFC_PARAM_DESC = (
    "KEGG br08001 categories (OR). Hand-curated and partial: only a small minority of "
    "metabolites are listed, so a missing category means 'KEGG did not list "
    "it', not 'not in it' (fumarate is unclassified). Values: "
    "list_filter_values('kegg_functional_category')."
)
_MIS_KFC_FIELD_DESC = (
    "KEGG br08001 categories this metabolite is listed under. Absent = KEGG "
    "did not list it (most metabolites), not 'none apply'. Curated, "
    "functional headings (amines sit under Peptides)."
)
_MIS_KBC_PARAM_DESC = (
    "Classes from 7 other KEGG compound BRITE trees, as 'Tree: Class' (OR), "
    "e.g. 'Lipids: Fatty acyls'. Curated and partial (a minority of metabolites): "
    "unlisted = 'KEGG did not list it', not 'not in it'. Values: "
    "list_filter_values('kegg_brite_class')."
)
_MIS_KBC_FIELD_DESC = (
    "'Tree: Class' from 7 KEGG compound BRITE trees (lipids, phytochemicals, "
    "glycosides, pesticides, toxins, endocrine disruptors, bioactive "
    "peptides). Absent = KEGG did not list it (most metabolites)."
)


def _mis_param_description(tool_fns, name, param):
    import typing
    hints = typing.get_type_hints(tool_fns[name], include_extras=True)
    ann = hints[param]
    for meta in getattr(ann, "__metadata__", ()):
        if getattr(meta, "description", None):
            return meta.description
    raise AssertionError(f"{name}.{param} has no Field(description=...)")


def _mis_row_model(tool_fns, name):
    import typing
    resp = typing.get_type_hints(tool_fns[name])["return"]
    return typing.get_args(resp.model_fields["results"].annotation)[0]


def _mis_response_model(tool_fns, name):
    import typing
    return typing.get_type_hints(tool_fns[name])["return"]


_MIS_LM_API_RETURN = {
    **_LM_SAMPLE_API_RETURN,
    "by_structure_kind": [
        {"structure_kind": "defined", "count": 606},
        {"structure_kind": "generic", "count": 62},
        {"structure_kind": "polymer", "count": 4},
    ],
    "by_kegg_functional_category": [
        {"kegg_functional_category": "Peptides", "count": 47},
        {"kegg_functional_category": "not classified", "count": 533},
    ],
    "by_kegg_brite_class": [
        {"kegg_brite_class": "Lipids: Fatty acyls", "count": 12},
        {"kegg_brite_class": "not classified", "count": 600},
    ],
}


class TestListMetabolitesIdentitySurfaceWrapper:
    """§B/§C/§C2 at the MCP boundary."""

    def test_expected_tools_unchanged(self, tool_fns):
        assert len(EXPECTED_TOOLS) == 45  # 44 -> 45: gene_set_enrichment (43 -> 44: de_table_qc)
        assert sorted(tool_fns) == sorted(EXPECTED_TOOLS)

    @pytest.mark.asyncio
    async def test_new_params_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=_MIS_LM_API_RETURN,
        ) as mock_api:
            await tool_fns["list_metabolites"](
                mock_ctx,
                structure_kind=["generic", "polymer"],
                kegg_functional_categories=["Peptides"],
                kegg_brite_classes=["Lipids: Fatty acyls"],
            )
        kwargs = mock_api.call_args.kwargs
        assert kwargs["structure_kind"] == ["generic", "polymer"]
        assert kwargs["kegg_functional_categories"] == ["Peptides"]
        assert kwargs["kegg_brite_classes"] == ["Lipids: Fatty acyls"]

    @pytest.mark.parametrize("param", [
        "structure_kind", "kegg_functional_categories", "kegg_brite_classes",
    ])
    def test_new_params_default_none(self, tool_fns, param):
        import inspect
        sig = inspect.signature(tool_fns["list_metabolites"])
        assert sig.parameters[param].default is None

    def test_kegg_functional_categories_param_description_frozen(self, tool_fns):
        assert _mis_param_description(
            tool_fns, "list_metabolites", "kegg_functional_categories",
        ) == _MIS_KFC_PARAM_DESC

    def test_kegg_brite_classes_param_description_frozen(self, tool_fns):
        assert _mis_param_description(
            tool_fns, "list_metabolites", "kegg_brite_classes",
        ) == _MIS_KBC_PARAM_DESC

    @pytest.mark.parametrize("param", ["kegg_compound_ids", "chebi_ids",
                                       "hmdb_ids", "mnxm_ids"])
    def test_xref_param_docs_any_identifier(self, tool_fns, param):
        """§B: values match any of the metabolite's identifiers, including
        secondary and retired ones — the param text must say so."""
        desc = _mis_param_description(tool_fns, "list_metabolites", param).lower()
        assert "identifier" in desc, desc
        assert "retired" in desc, desc

    def test_row_fields_and_frozen_descriptions(self):
        from multiomics_explorer.mcp_server.tools import MetaboliteResult
        fields = MetaboliteResult.model_fields
        assert "structure_kind" in fields
        assert fields["kegg_functional_categories"].description == _MIS_KFC_FIELD_DESC
        assert fields["kegg_brite_classes"].description == _MIS_KBC_FIELD_DESC

    def test_envelope_fields_on_response_model(self):
        from multiomics_explorer.mcp_server.tools import ListMetabolitesResponse
        for key in ("by_structure_kind", "by_kegg_functional_category",
                    "by_kegg_brite_class"):
            assert key in ListMetabolitesResponse.model_fields
        for raw in ("kegg_functional_unclassified", "kegg_brite_unclassified"):
            assert raw not in ListMetabolitesResponse.model_fields

    @pytest.mark.asyncio
    async def test_envelope_parses(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=_MIS_LM_API_RETURN,
        ):
            result = await tool_fns["list_metabolites"](mock_ctx, summary=True)
        assert [(b.structure_kind, b.count) for b in result.by_structure_kind] == [
            ("defined", 606), ("generic", 62), ("polymer", 4)]
        assert result.by_kegg_functional_category[-1].kegg_functional_category \
            == "not classified"
        assert result.by_kegg_functional_category[-1].count == 533
        assert result.by_kegg_brite_class[0].kegg_brite_class == "Lipids: Fatty acyls"
        assert result.by_kegg_brite_class[-1].count == 600

    @pytest.mark.asyncio
    async def test_rows_sparse_kegg_fields(self, tool_fns, mock_ctx):
        unlisted = {**_LM_SAMPLE_RESULT, "metabolite_id": "kegg.compound:C00122",
                    "name": "Fumarate", "structure_kind": "defined"}
        listed = {**_LM_SAMPLE_RESULT, "metabolite_id": "kegg.compound:C01443",
                  "name": "Ouabain", "structure_kind": "defined",
                  "kegg_functional_categories": ["Steroids"],
                  "kegg_brite_classes": ["Glycosides: O-glycosides",
                                         "Lipids: Sterol lipids"]}
        api_return = {**_MIS_LM_API_RETURN, "results": [unlisted, listed],
                      "returned": 2, "total_matching": 2}
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=api_return,
        ):
            result = await tool_fns["list_metabolites"](mock_ctx)
        fum = result.results[0].model_dump()
        oua = result.results[1].model_dump()
        assert fum["structure_kind"] == "defined"
        assert "kegg_functional_categories" not in fum
        assert "kegg_brite_classes" not in fum
        assert oua["kegg_functional_categories"] == ["Steroids"]
        assert oua["kegg_brite_classes"] == [
            "Glycosides: O-glycosides", "Lipids: Sterol lipids"]


_MIS_ASSAY_TOOL_RETURNS = {
    "metabolites_by_quantifies_assay": (
        TestMetabolitesByQuantifiesAssayWrapper._SAMPLE_API_RETURN,
        dict(assay_ids=["a1"]),
        {"metabolite_id": "kegg.compound:C00041", "name": "L-Alanine",
         "assay_id": "a1", "metric_type": "cellular_concentration",
         "organism_name": "Prochlorococcus MIT9313", "compartment": "whole_cell",
         "stereo_assignment": "dominant_form_assumed"},
    ),
    "metabolites_by_flags_assay": (
        TestMetabolitesByFlagsAssayWrapper._SAMPLE_API_RETURN,
        dict(assay_ids=["a1"]),
        {"metabolite_id": "kegg.compound:C00041", "name": "L-Alanine",
         "assay_id": "a1", "flag_value": True, "metric_type": "presence_flag",
         "organism_name": "Prochlorococcus MIT9313", "compartment": "whole_cell",
         "stereo_assignment": "dominant_form_assumed"},
    ),
    "assays_by_metabolite": (
        TestAssaysByMetaboliteWrapper._SAMPLE_API_RETURN,
        dict(metabolite_ids=["kegg.compound:C00041"]),
        {"metabolite_id": "kegg.compound:C00041", "metabolite_name": "L-Alanine",
         "assay_id": "a1", "assay_name": "Assay a1",
         "evidence_kind": "flags", "metric_type": "presence_flag",
         "flag_value": True, "organism_name": "Prochlorococcus MIT9313",
         "compartment": "whole_cell", "stereo_assignment": "dominant_form_assumed"},
    ),
}


class TestAssayStereoAssignmentWrappers:
    """§D at the MCP boundary for the 3 assay tools."""

    @pytest.mark.parametrize("name", sorted(_MIS_ASSAY_TOOL_RETURNS))
    def test_param_default_none(self, tool_fns, name):
        import inspect
        sig = inspect.signature(tool_fns[name])
        assert sig.parameters["stereo_assignment"].default is None

    @pytest.mark.parametrize("name", sorted(_MIS_ASSAY_TOOL_RETURNS))
    def test_param_description_mentions_as_reported(self, tool_fns, name):
        desc = _mis_param_description(tool_fns, name, "stereo_assignment")
        assert "as_reported" in desc
        assert len(desc) <= 250

    @pytest.mark.asyncio
    @pytest.mark.parametrize("name", sorted(_MIS_ASSAY_TOOL_RETURNS))
    async def test_param_forwarded(self, tool_fns, mock_ctx, name):
        api_return, base_kwargs, _ = _MIS_ASSAY_TOOL_RETURNS[name]
        with patch(
            f"multiomics_explorer.api.functions.{name}",
            return_value={**api_return, "by_stereo_assignment": []},
        ) as mock_api:
            await tool_fns[name](
                mock_ctx, **base_kwargs, stereo_assignment=["as_reported"])
        assert mock_api.call_args.kwargs["stereo_assignment"] == ["as_reported"]

    @pytest.mark.parametrize("name", sorted(_MIS_ASSAY_TOOL_RETURNS))
    def test_row_model_has_stereo_assignment(self, tool_fns, name):
        row_model = _mis_row_model(tool_fns, name)
        field = row_model.model_fields["stereo_assignment"]
        assert field.description

    @pytest.mark.parametrize("name", sorted(_MIS_ASSAY_TOOL_RETURNS))
    def test_response_model_has_by_stereo_assignment(self, tool_fns, name):
        resp = _mis_response_model(tool_fns, name)
        field = resp.model_fields["by_stereo_assignment"]
        assert field.get_default(call_default_factory=True) == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize("name", sorted(_MIS_ASSAY_TOOL_RETURNS))
    async def test_envelope_and_row_parse(self, tool_fns, mock_ctx, name):
        api_return, base_kwargs, row = _MIS_ASSAY_TOOL_RETURNS[name]
        payload = {
            **api_return,
            "results": [row], "returned": 1,
            "by_stereo_assignment": [
                {"stereo_assignment": "as_reported", "count": 49},
                {"stereo_assignment": "dominant_form_assumed", "count": 21},
            ],
        }
        with patch(
            f"multiomics_explorer.api.functions.{name}",
            return_value=payload,
        ):
            result = await tool_fns[name](mock_ctx, **base_kwargs)
        assert [(b.stereo_assignment, b.count)
                for b in result.by_stereo_assignment] == [
            ("as_reported", 49), ("dominant_form_assumed", 21)]
        assert result.results[0].stereo_assignment == "dominant_form_assumed"


class TestListFilterValuesIdentitySurfaceWrapper:
    """§E: the four new filter_type values are accepted at the MCP boundary."""

    _NEW = ("structure_kind", "kegg_functional_category",
            "kegg_brite_class", "stereo_assignment")

    def test_filter_type_schema_enum_includes_new_types(self):
        props = _all_tool_input_schemas()["list_filter_values"]["properties"]
        for name in self._NEW:
            assert name in props["filter_type"]["enum"], name

    @pytest.mark.asyncio
    @pytest.mark.parametrize("filter_type, values, applies_to", [
        ("structure_kind", ["defined", "generic", "polymer"], ["Metabolite"]),
        ("kegg_functional_category", ["Peptides", "Lipids"], ["Metabolite"]),
        ("kegg_brite_class", ["Lipids: Fatty acyls"], ["Metabolite"]),
        ("stereo_assignment", ["as_reported", "dominant_form_assumed"],
         ["Assay_flags_metabolite", "Assay_quantifies_metabolite"]),
    ])
    async def test_branch_passes_through(self, tool_fns, mock_ctx,
                                         filter_type, values, applies_to):
        api_return = {
            "filter_type": filter_type, "description": "d",
            "total_entries": len(values), "returned": len(values),
            "truncated": False, "warnings": [],
            "results": [{"value": v, "applies_to": applies_to,
                         "source": "vocabulary"} for v in values],
        }
        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            return_value=api_return,
        ) as mock_api:
            result = await tool_fns["list_filter_values"](
                mock_ctx, filter_type=filter_type)
        assert mock_api.call_args[1]["filter_type"] == filter_type
        assert result.filter_type == filter_type
        assert [r.value for r in result.results] == values


# ===========================================================================
# Metabolite stereo-form hint (backlog 2c.8 part 3) —
# docs/tool-specs/metabolite-stereo-hint.md
# New models are imported inside each test so pre-impl collection passes.
# ===========================================================================

_MSH_CYS = "kegg.compound:C00736"
_MSH_LCYS = "kegg.compound:C00097"
_MSH_DCYS = "kegg.compound:C00793"

_MSH_STEREO_RELATIVE = {
    "metabolite_id": _MSH_LCYS, "name": "L-Cysteine",
    "relation": "specific_form", "reaction_count": 13,
    "transporter_count": 3, "gene_count": 38,
}

_MSH_LM_REL = [
    {"metabolite_id": _MSH_LCYS, "name": "L-Cysteine",
     "relation": "specific_form", "catalyst_gene_count": 652,
     "transporter_gene_count": 2554},
    {"metabolite_id": _MSH_DCYS, "name": "D-Cysteine",
     "relation": "specific_form", "catalyst_gene_count": 12,
     "transporter_gene_count": 0},
]


def _msh_gbm_return(**overrides):
    import copy
    out = copy.deepcopy(_GBM_SAMPLE_API_RETURN)
    out.update(overrides)
    return out


def _msh_mbg_return(**overrides):
    import copy
    out = copy.deepcopy(_MBG_SAMPLE_API_RETURN)
    out.update(overrides)
    return out


def _msh_field_desc(model, field):
    return model.model_fields[field].description or ""


class TestStereoRelativeModels:
    """New Pydantic models: StereoRelative (organism-scoped, gene-side tools)
    and MetaboliteStereoRelative (KG-wide, list_metabolites rows)."""

    def test_stereo_relative_fields(self):
        from multiomics_explorer.mcp_server.tools import StereoRelative
        assert set(StereoRelative.model_fields) == {
            "metabolite_id", "name", "relation", "reaction_count",
            "transporter_count", "gene_count",
        }
        m = StereoRelative(**_MSH_STEREO_RELATIVE)
        assert m.metabolite_id == _MSH_LCYS
        assert m.gene_count == 38
        for f in StereoRelative.model_fields:
            assert _msh_field_desc(StereoRelative, f), f"{f} undocumented"

    def test_metabolite_stereo_relative_fields(self):
        from multiomics_explorer.mcp_server.tools import MetaboliteStereoRelative
        assert set(MetaboliteStereoRelative.model_fields) == {
            "metabolite_id", "name", "relation", "catalyst_gene_count",
            "transporter_gene_count",
        }
        for row in _MSH_LM_REL:
            MetaboliteStereoRelative(**row)
        MetaboliteStereoRelative(**{**_MSH_LM_REL[0], "relation": "enantiomer"})
        MetaboliteStereoRelative(
            **{**_MSH_LM_REL[0], "relation": "unspecified_form"})


class TestListMetabolitesStereoRelativesWrapper:

    def test_row_field(self):
        from multiomics_explorer.mcp_server.tools import MetaboliteResult
        f = MetaboliteResult.model_fields["stereo_relatives"]
        assert f.default is None
        assert "Counts never combine across stereo forms" in f.description
        assert "Absent when none" in f.description

    @pytest.mark.asyncio
    async def test_populated_rows_validate_and_sparse(self, tool_fns, mock_ctx):
        from multiomics_explorer.mcp_server.tools import MetaboliteStereoRelative
        cys = {**_LM_SAMPLE_RESULT, "metabolite_id": _MSH_CYS,
               "name": "Cysteine", "stereo_relatives": _MSH_LM_REL}
        urea = {**_LM_SAMPLE_RESULT, "metabolite_id": "kegg.compound:C00086",
                "name": "Urea"}
        api_return = {**_LM_SAMPLE_API_RETURN, "total_matching": 2,
                      "returned": 2, "results": [cys, urea]}
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=api_return,
        ):
            result = await tool_fns["list_metabolites"](
                mock_ctx, metabolite_ids=[_MSH_CYS, "kegg.compound:C00086"])
        rels = result.results[0].stereo_relatives
        assert all(isinstance(r, MetaboliteStereoRelative) for r in rels)
        assert [r.metabolite_id for r in rels] == [_MSH_LCYS, _MSH_DCYS]
        dumped = result.model_dump()
        assert dumped["results"][0]["stereo_relatives"][0]["catalyst_gene_count"] == 652
        assert "stereo_relatives" not in dumped["results"][1]


class TestGenesByMetaboliteStereoWrapper:

    def test_include_stereo_forms_param(self, tool_fns):
        import inspect
        sig = inspect.signature(tool_fns["genes_by_metabolite"])
        assert sig.parameters["include_stereo_forms"].default is False

    def test_include_stereo_forms_description(self, tool_fns):
        import typing
        hints = typing.get_type_hints(
            tool_fns["genes_by_metabolite"], include_extras=True)
        desc = " ".join(
            getattr(m, "description", "") or ""
            for m in getattr(hints["include_stereo_forms"], "__metadata__", ()))
        assert "via_stereo_form_of" in desc
        assert "Enantiomers are never added" in desc

    @pytest.mark.asyncio
    @pytest.mark.parametrize("value", [True, False])
    async def test_include_stereo_forms_forwarded(
            self, tool_fns, mock_ctx, value):
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=_msh_gbm_return(
                stereo_relatives={}, stereo_forms_added={}),
        ) as mock_api:
            await tool_fns["genes_by_metabolite"](
                mock_ctx, metabolite_ids=[_MSH_CYS],
                organism="Prochlorococcus MED4", include_stereo_forms=value)
        assert mock_api.call_args.kwargs["include_stereo_forms"] is value

    def test_response_model_fields(self):
        from multiomics_explorer.mcp_server.tools import (
            GbmByMetabolite, GeneReactionMetaboliteTriplet,
            GenesByMetaboliteResponse,
        )
        resp = GenesByMetaboliteResponse.model_fields
        assert "stereo_relatives" in resp
        assert "stereo_forms_added" in resp
        assert resp["stereo_relatives"].default_factory() == {}
        assert resp["stereo_forms_added"].default_factory() == {}
        for f in ("stereo_relative_ids", "via_stereo_form_of"):
            assert GbmByMetabolite.model_fields[f].default is None
        assert GeneReactionMetaboliteTriplet.model_fields[
            "via_stereo_form_of"].default is None

    def test_warnings_description_mentions_stereo(self):
        from multiomics_explorer.mcp_server.tools import (
            GenesByMetaboliteResponse,
        )
        desc = GenesByMetaboliteResponse.model_fields["warnings"].description
        assert "stereo" in desc.lower()

    @pytest.mark.asyncio
    async def test_hint_envelope_validates(self, tool_fns, mock_ctx):
        from multiomics_explorer.mcp_server.tools import StereoRelative
        base = _msh_gbm_return()
        bm = [{**base["by_metabolite"][0], "metabolite_id": _MSH_CYS,
               "name": "Cysteine", "stereo_relative_ids": [_MSH_LCYS]}]
        api_return = _msh_gbm_return(
            by_metabolite=bm,
            stereo_relatives={_MSH_CYS: [_MSH_STEREO_RELATIVE]},
            stereo_forms_added={},
            warnings=["Stereo forms hold more rows: ..."],
        )
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=api_return,
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx, metabolite_ids=[_MSH_CYS],
                organism="Prochlorococcus MED4")
        (rel,) = result.stereo_relatives[_MSH_CYS]
        assert isinstance(rel, StereoRelative)
        assert rel.reaction_count == 13
        assert result.stereo_forms_added == {}
        assert result.by_metabolite[0].stereo_relative_ids == [_MSH_LCYS]

    @pytest.mark.asyncio
    async def test_expansion_envelope_validates(self, tool_fns, mock_ctx):
        base = _msh_gbm_return()
        metab = {**base["results"][0], "metabolite_id": _MSH_LCYS,
                 "via_stereo_form_of": _MSH_CYS}
        trans = {**base["results"][1], "metabolite_id": _MSH_CYS}
        bm = [{**base["by_metabolite"][0], "metabolite_id": _MSH_LCYS,
               "name": "L-Cysteine", "via_stereo_form_of": _MSH_CYS}]
        api_return = _msh_gbm_return(
            results=[metab, trans], by_metabolite=bm,
            stereo_relatives={},
            stereo_forms_added={_MSH_CYS: [_MSH_LCYS, _MSH_DCYS]},
        )
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=api_return,
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx, metabolite_ids=[_MSH_CYS],
                organism="Prochlorococcus MED4", include_stereo_forms=True)
        assert result.stereo_forms_added == {_MSH_CYS: [_MSH_LCYS, _MSH_DCYS]}
        assert result.results[0].via_stereo_form_of == _MSH_CYS
        assert result.by_metabolite[0].via_stereo_form_of == _MSH_CYS
        dumped = result.model_dump()
        assert dumped["results"][0]["via_stereo_form_of"] == _MSH_CYS
        assert "via_stereo_form_of" not in dumped["results"][1]


class TestMetabolitesByGeneStereoWrapper:

    def test_response_model_fields(self):
        from multiomics_explorer.mcp_server.tools import (
            GeneReactionMetaboliteTriplet, MetabolitesByGeneResponse,
        )
        resp = MetabolitesByGeneResponse.model_fields
        assert "stereo_relatives" in resp
        assert resp["stereo_relatives"].default_factory() == {}
        assert "stereo_forms_added" not in resp
        assert GeneReactionMetaboliteTriplet.model_fields[
            "stereo_relative_ids"].default is None
        assert "stereo" in resp["warnings"].description.lower()

    def test_no_include_stereo_forms_param(self, tool_fns):
        """Out of scope on metabolites_by_gene (spec 'Out of scope') —
        paired with the envelope-key check so it is red pre-impl."""
        import inspect
        from multiomics_explorer.mcp_server.tools import (
            MetabolitesByGeneResponse,
        )
        assert "stereo_relatives" in MetabolitesByGeneResponse.model_fields
        sig = inspect.signature(tool_fns["metabolites_by_gene"])
        assert "include_stereo_forms" not in sig.parameters

    @pytest.mark.asyncio
    async def test_hint_envelope_validates(self, tool_fns, mock_ctx):
        from multiomics_explorer.mcp_server.tools import StereoRelative
        base = _msh_mbg_return()
        row0 = {**base["results"][0], "metabolite_id": _MSH_CYS,
                "stereo_relative_ids": [_MSH_LCYS]}
        rows = [row0] + [dict(r) for r in base["results"][1:]]
        api_return = _msh_mbg_return(
            results=rows,
            stereo_relatives={_MSH_CYS: [_MSH_STEREO_RELATIVE]},
            warnings=["Stereo forms hold more rows: ..."],
        )
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=api_return,
        ):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx, locus_tags=["PMM0963"],
                organism="Prochlorococcus MED4")
        (rel,) = result.stereo_relatives[_MSH_CYS]
        assert isinstance(rel, StereoRelative)
        assert result.results[0].stereo_relative_ids == [_MSH_LCYS]
        dumped = result.model_dump()
        assert dumped["results"][0]["stereo_relative_ids"] == [_MSH_LCYS]
        for r in dumped["results"][1:]:
            assert "stereo_relative_ids" not in r


# ---------------------------------------------------------------------------
# Control-timing surface (docs/tool-specs/control-timing-surface.md)
# ---------------------------------------------------------------------------
class TestListExperimentsControlTimingWrapper:
    """list_experiments wrapper: control_timing param forwarded,
    by_control_timing breakdown, ExperimentResult.control_timing (compact)
    and sparse design_notes (omitted on the wire when the api row lacks it)."""

    _SUMMARY = {
        **TestListExperimentsWrapper._SAMPLE_SUMMARY,
        "by_control_timing": [
            {"control_timing": "matched", "count": 151},
            {"control_timing": "baseline", "count": 18},
            {"control_timing": "mixed", "count": 4},
        ],
    }

    @classmethod
    def _detail(cls):
        import copy
        with_notes = copy.deepcopy(TestListExperimentsWrapper._SAMPLE_EXP)
        with_notes["control_timing"] = "matched"
        with_notes["design_notes"] = "Coculture d18 vs axenic d14."
        without_notes = copy.deepcopy(TestListExperimentsWrapper._SAMPLE_EXP)
        without_notes["experiment_id"] = "no_de_exp"
        without_notes["control_timing"] = None
        return {**cls._SUMMARY, "returned": 2, "truncated": True,
                "results": [with_notes, without_notes]}

    @pytest.mark.asyncio
    async def test_control_timing_param_forwarded(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._detail(),
        ) as mock_api:
            await tool_fns["list_experiments"](
                mock_ctx, control_timing=["baseline", "mixed"],
            )
        assert mock_api.call_args[1]["control_timing"] == ["baseline", "mixed"]

    @pytest.mark.asyncio
    async def test_control_timing_default_none(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._detail(),
        ) as mock_api:
            await tool_fns["list_experiments"](mock_ctx)
        assert mock_api.call_args[1]["control_timing"] is None

    @pytest.mark.asyncio
    async def test_by_control_timing_in_response(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._SUMMARY,
        ):
            result = await tool_fns["list_experiments"](mock_ctx, summary=True)
        assert [(b.control_timing, b.count) for b in result.by_control_timing] == [
            ("matched", 151), ("baseline", 18), ("mixed", 4)]
        assert type(result.by_control_timing[0]).__name__ == "ControlTimingBreakdown"

    @pytest.mark.asyncio
    async def test_by_control_timing_defaults_empty(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=TestListExperimentsWrapper._SAMPLE_SUMMARY,
        ):
            result = await tool_fns["list_experiments"](mock_ctx, summary=True)
        assert result.by_control_timing == []

    @pytest.mark.asyncio
    async def test_row_fields_and_sparse_design_notes_on_wire(
        self, tool_fns, mock_ctx,
    ):
        with patch(
            "multiomics_explorer.api.functions.list_experiments",
            return_value=self._detail(),
        ):
            result = await tool_fns["list_experiments"](mock_ctx)
        with_notes, without_notes = result.results
        assert with_notes.control_timing == "matched"
        assert with_notes.design_notes == "Coculture d18 vs axenic d14."
        assert without_notes.control_timing is None
        dumped = result.model_dump()
        assert dumped["results"][0]["design_notes"] == "Coculture d18 vs axenic d14."
        assert dumped["results"][0]["control_timing"] == "matched"
        assert "design_notes" not in dumped["results"][1]

    def test_model_fields_declared(self, tool_fns):
        import typing
        fn = tool_fns["list_experiments"]
        resp = typing.get_type_hints(fn)["return"]
        assert "by_control_timing" in resp.model_fields
        row_model = typing.get_args(resp.model_fields["results"].annotation)[0]
        assert "control_timing" in row_model.model_fields
        assert "design_notes" in row_model.model_fields


class TestListFilterValuesControlTimingWrapper:

    def test_filter_type_literal_includes_control_timing(self, tool_fns):
        import typing
        hints = typing.get_type_hints(
            tool_fns["list_filter_values"], include_extras=True)
        assert "'control_timing'" in str(hints["filter_type"])

    @pytest.mark.asyncio
    async def test_control_timing_branch_passes_through(self, tool_fns, mock_ctx):
        api_return = {
            "filter_type": "control_timing",
            "description": "When the control arm was sampled",
            "total_entries": 3, "returned": 3, "truncated": False,
            "warnings": [],
            "results": [
                {"value": "baseline", "applies_to": ["Experiment"],
                 "source": "vocabulary", "description": "once, at another time"},
                {"value": "matched", "applies_to": ["Experiment"],
                 "source": "vocabulary", "description": "same time or growth state"},
                {"value": "mixed", "applies_to": ["Experiment"],
                 "source": "vocabulary", "description": "partly"},
            ],
        }
        with patch(
            "multiomics_explorer.api.functions.list_filter_values",
            return_value=api_return,
        ) as mock_api:
            result = await tool_fns["list_filter_values"](
                mock_ctx, filter_type="control_timing",
            )
        assert mock_api.call_args[1].get("filter_type", (
            mock_api.call_args[0][0] if mock_api.call_args[0] else None
        )) == "control_timing"
        assert result.filter_type == "control_timing"
        assert {r.value for r in result.results} == {"baseline", "matched", "mixed"}
        assert all(r.applies_to == ["Experiment"] for r in result.results)


class TestDifferentialExpressionByGeneControlTimingWrapper:
    """ExpressionRow.control_timing (compact, every row);
    ExpressionByExperiment.control_timing + sparse design_notes."""

    @classmethod
    def _data(cls):
        import copy
        data = copy.deepcopy(TestDifferentialExpressionByGeneWrapper._SAMPLE_API_RETURN)
        compact_exp = {
            "experiment_id": "exp1", "treatment_type": ["nitrogen_stress"],
            "table_scope": "all_detected_genes",
            "is_time_course": "time_course", "matching_genes": 5,
            "rows_by_status": {"significant_up": 3, "significant_down": 0,
                               "not_significant": 12},
            "omics_type": "RNASEQ",
            "control_timing": "baseline",
            "design_notes": "Control sampled once at t0.",
        }
        compact_exp2 = {**compact_exp, "experiment_id": "exp2",
                        "control_timing": "matched"}
        compact_exp2.pop("design_notes")
        data["experiments"] = [compact_exp, compact_exp2]
        data["experiment_count"] = 2
        for r in data["results"]:
            r["control_timing"] = "baseline"
        return data

    @pytest.mark.asyncio
    async def test_row_control_timing(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=self._data(),
        ):
            result = await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4",
            )
        assert result.results[0].control_timing == "baseline"
        dumped = result.model_dump()
        assert dumped["results"][0]["control_timing"] == "baseline"

    @pytest.mark.asyncio
    async def test_experiment_control_timing_and_sparse_design_notes(
        self, tool_fns, mock_ctx,
    ):
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=self._data(),
        ):
            result = await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4",
            )
        e1, e2 = result.experiments
        assert e1.control_timing == "baseline"
        assert e1.design_notes == "Control sampled once at t0."
        assert e2.control_timing == "matched"
        dumped = result.model_dump()
        assert dumped["experiments"][0]["design_notes"] == "Control sampled once at t0."
        assert dumped["experiments"][1]["control_timing"] == "matched"
        assert "design_notes" not in dumped["experiments"][1]

    def test_model_fields_declared(self, tool_fns):
        import typing
        resp = typing.get_type_hints(tool_fns["differential_expression_by_gene"])["return"]
        row_model = typing.get_args(resp.model_fields["results"].annotation)[0]
        exp_model = typing.get_args(resp.model_fields["experiments"].annotation)[0]
        assert "control_timing" in row_model.model_fields
        assert "control_timing" in exp_model.model_fields
        assert "design_notes" in exp_model.model_fields


class TestDifferentialExpressionByOrthologControlTimingWrapper:

    @pytest.mark.asyncio
    async def test_row_control_timing(self, tool_fns, mock_ctx):
        import copy
        data = copy.deepcopy(TestDifferentialExpressionByOrthologWrapper._SAMPLE_API_RETURN)
        data["results"][0]["control_timing"] = "mixed"
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_ortholog",
            return_value=data,
        ):
            result = await tool_fns["differential_expression_by_ortholog"](
                mock_ctx, group_ids=["g1"],
            )
        assert result.results[0].control_timing == "mixed"
        assert result.model_dump()["results"][0]["control_timing"] == "mixed"

    def test_model_fields_declared(self, tool_fns):
        import typing
        resp = typing.get_type_hints(tool_fns["differential_expression_by_ortholog"])["return"]
        row_model = typing.get_args(resp.model_fields["results"].annotation)[0]
        assert "control_timing" in row_model.model_fields
        assert "design_notes" not in row_model.model_fields


# ---------------------------------------------------------------------------
# GO transport surface (RED) — docs/tool-specs/go-transport-surface.md
# ---------------------------------------------------------------------------

_GO_ROW_FIELDS = (
    "go_term_id", "go_term_name", "go_namespace", "go_evidence",
    "go_sources", "go_term_depth", "go_axiom_term_id",
    "go_axiom_term_name", "target_kind",
)


def _literal_values(tool_fns, tool, param):
    import typing
    hints = typing.get_type_hints(tool_fns[tool], include_extras=True)
    hint = hints[param]
    if typing.get_origin(hint) is typing.Annotated:
        hint = typing.get_args(hint)[0]
    found = set()

    def walk(t):
        if typing.get_origin(t) is typing.Literal:
            found.update(typing.get_args(t))
        for a in typing.get_args(t):
            walk(a)
    walk(hint)
    return found


class TestGoTransportWrappers:
    def test_triplet_has_nine_go_fields_and_verbose_chebi_ids(self):
        from multiomics_explorer.mcp_server.tools import (
            GeneReactionMetaboliteTriplet,
        )
        fields = GeneReactionMetaboliteTriplet.model_fields
        for f in _GO_ROW_FIELDS:
            assert f in fields, f
        assert "go_chebi_ids" in fields

    def test_triplet_go_fields_default_none_and_kept_explicit(self):
        from multiomics_explorer.mcp_server.tools import (
            GeneReactionMetaboliteTriplet,
        )
        row = GeneReactionMetaboliteTriplet(
            locus_tag="PMM0001", evidence_source="metabolism",
            metabolite_id="kegg.compound:C00086", metabolite_name="Urea",
            go_term_id=None, go_term_depth=None, target_kind="metabolite",
        )
        dumped = row.model_dump()
        assert dumped["go_term_id"] is None
        assert dumped["target_kind"] == "metabolite"

    def test_triplet_go_row_roundtrip(self):
        from multiomics_explorer.mcp_server.tools import (
            GeneReactionMetaboliteTriplet,
        )
        row = GeneReactionMetaboliteTriplet(
            locus_tag="PMM0970", evidence_source="go_transport",
            metabolite_id="chebi.role:26672", metabolite_name="siderophore",
            go_term_id="go:0015891", go_term_name="siderophore transport",
            go_namespace="biological_process", go_evidence="curated",
            go_sources=["ncbi"], go_term_depth=0,
            go_axiom_term_id="go:0015891",
            go_axiom_term_name="siderophore transport",
            target_kind="chemical_role", go_chebi_ids=["CHEBI:26672"],
        )
        assert row.evidence_source == "go_transport"
        assert row.target_kind == "chemical_role"
        assert row.go_chebi_ids == ["CHEBI:26672"]

    def test_triplet_rejects_bad_go_namespace_and_target_kind(self):
        from multiomics_explorer.mcp_server.tools import (
            GeneReactionMetaboliteTriplet,
        )
        base = dict(
            locus_tag="PMM0970", evidence_source="go_transport",
            metabolite_id="x:1", metabolite_name="n",
        )
        ok = GeneReactionMetaboliteTriplet(
            **base, go_namespace="molecular_function",
            target_kind="chemical_role")
        assert ok.go_namespace == "molecular_function"
        with pytest.raises(Exception):
            GeneReactionMetaboliteTriplet(**base, go_namespace="cellular")
        with pytest.raises(Exception):
            GeneReactionMetaboliteTriplet(**base, target_kind="bogus")

    @pytest.mark.parametrize("tool", ["genes_by_metabolite", "metabolites_by_gene"])
    def test_go_include_ancestors_param(self, tool_fns, tool):
        import inspect
        sig = inspect.signature(tool_fns[tool])
        assert "go_include_ancestors" in sig.parameters
        assert sig.parameters["go_include_ancestors"].default is False

    @pytest.mark.parametrize(
        "tool", ["genes_by_metabolite", "metabolites_by_gene", "list_metabolites"])
    def test_evidence_sources_literal_includes_go_transport(self, tool_fns, tool):
        assert "go_transport" in _literal_values(
            tool_fns, tool, "evidence_sources")

    @pytest.mark.parametrize("tool", ["genes_by_metabolite", "metabolites_by_gene"])
    def test_gene_anchored_evidence_sources_still_reject_metabolomics(
            self, tool_fns, tool):
        assert "metabolomics" not in _literal_values(
            tool_fns, tool, "evidence_sources")

    def test_metabolite_result_go_organism_fields(self):
        from multiomics_explorer.mcp_server.tools import MetaboliteResult
        fields = MetaboliteResult.model_fields
        assert "go_transport_organism_names" in fields
        assert "go_transport_organism_count" in fields

    def test_envelopes_have_rows_by_go_term_depth(self):
        from multiomics_explorer.mcp_server.tools import (
            GenesByMetaboliteResponse, MetabolitesByGeneResponse,
        )
        for model in (GenesByMetaboliteResponse, MetabolitesByGeneResponse):
            assert "rows_by_go_term_depth" in model.model_fields

    @pytest.mark.asyncio
    async def test_gbm_forwards_go_include_ancestors(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=_GBM_SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["genes_by_metabolite"](
                mock_ctx, metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4", go_include_ancestors=True,
            )
        assert mock_api.call_args.kwargs["go_include_ancestors"] is True

    @pytest.mark.asyncio
    async def test_mbg_forwards_go_include_ancestors(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=_MBG_SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["metabolites_by_gene"](
                mock_ctx, locus_tags=["PMM0261"],
                organism="Prochlorococcus MED4", go_include_ancestors=True,
            )
        assert mock_api.call_args.kwargs["go_include_ancestors"] is True

    @pytest.mark.asyncio
    async def test_gbm_envelope_passes_rows_by_go_term_depth(
            self, tool_fns, mock_ctx):
        ret = {
            **_GBM_SAMPLE_API_RETURN,
            "rows_by_go_term_depth": [
                {"go_term_depth": 0, "count": 11},
                {"go_term_depth": 1, "count": 2},
            ],
        }
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=ret,
        ):
            res = await tool_fns["genes_by_metabolite"](
                mock_ctx, metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )
        got = [
            (e.go_term_depth, e.count) for e in res.rows_by_go_term_depth]
        assert got == [(0, 11), (1, 2)]

    @pytest.mark.asyncio
    async def test_mbg_envelope_passes_rows_by_go_term_depth(
            self, tool_fns, mock_ctx):
        ret = {
            **_MBG_SAMPLE_API_RETURN,
            "rows_by_go_term_depth": [{"go_term_depth": 0, "count": 2}],
        }
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=ret,
        ):
            res = await tool_fns["metabolites_by_gene"](
                mock_ctx, locus_tags=["PMM0970"],
                organism="Prochlorococcus MED4",
            )
        assert [(e.go_term_depth, e.count)
                for e in res.rows_by_go_term_depth] == [(0, 2)]

    @pytest.mark.asyncio
    async def test_list_metabolites_row_go_organism_fields(
            self, tool_fns, mock_ctx):
        row = {
            **_LM_SAMPLE_RESULT,
            "go_transport_organism_names": ["Prochlorococcus MED4"],
            "go_transport_organism_count": 1,
        }
        ret = {**_LM_SAMPLE_API_RETURN, "results": [row]}
        with patch(
            "multiomics_explorer.api.functions.list_metabolites",
            return_value=ret,
        ):
            res = await tool_fns["list_metabolites"](mock_ctx)
        r = res.results[0]
        assert r.go_transport_organism_names == ["Prochlorococcus MED4"]
        assert r.go_transport_organism_count == 1

    def test_kg_release_info_model_has_excluded_targets(self):
        from multiomics_explorer.mcp_server import tools as tools_mod
        names = [
            n for n in dir(tools_mod)
            if n.startswith("KG") and hasattr(getattr(tools_mod, n), "model_fields")
        ]
        for field in ("go_transport_excluded_targets",
                      "tcdb_substrate_excluded_targets"):
            assert any(
                field in getattr(tools_mod, n).model_fields for n in names
            ), (field, names)


# ---------------------------------------------------------------------------
# GO transport follow-ups (RED) — docs/tool-specs/go-transport-followups.md
# 2c.14 / 2c.16 GO counts · 2c.15 GO-arm filters · 2c.17 route agreement
# ---------------------------------------------------------------------------


def _list_item_model(model, field):
    import typing
    ann = model.model_fields[field].annotation
    args = typing.get_args(ann)
    while args and typing.get_origin(args[0]) is not None:
        args = typing.get_args(args[0])
    return args[0]


def _response_model(tool_fns, tool):
    import typing
    return typing.get_type_hints(tool_fns[tool])["return"]


class TestGoTransportFollowupsWrappers:
    _TOOLS = ["genes_by_metabolite", "metabolites_by_gene"]

    @pytest.mark.parametrize("tool", _TOOLS)
    def test_go_filter_params_exist_default_none(self, tool_fns, tool):
        import inspect
        params = inspect.signature(tool_fns[tool]).parameters
        assert "go_namespace" in params and "go_evidence" in params
        assert params["go_namespace"].default is None
        assert params["go_evidence"].default is None

    @pytest.mark.parametrize("tool", _TOOLS)
    def test_go_filter_params_follow_go_include_ancestors(self, tool_fns, tool):
        import inspect
        names = list(inspect.signature(tool_fns[tool]).parameters)
        i = names.index("go_include_ancestors")
        assert names[i + 1:i + 3] == ["go_namespace", "go_evidence"]

    @pytest.mark.parametrize("tool", _TOOLS)
    def test_go_namespace_literal_values(self, tool_fns, tool):
        assert _literal_values(tool_fns, tool, "go_namespace") == {
            "molecular_function", "biological_process"}

    @pytest.mark.asyncio
    async def test_gbm_forwards_go_filters(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=_GBM_SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["genes_by_metabolite"](
                mock_ctx, metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
                go_namespace=["molecular_function"], go_evidence=["curated"],
            )
        kw = mock_api.call_args.kwargs
        assert kw["go_namespace"] == ["molecular_function"]
        assert kw["go_evidence"] == ["curated"]

    @pytest.mark.asyncio
    async def test_mbg_forwards_go_filters(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=_MBG_SAMPLE_API_RETURN,
        ) as mock_api:
            await tool_fns["metabolites_by_gene"](
                mock_ctx, locus_tags=["PMM0970"],
                organism="Prochlorococcus MED4",
                go_namespace=["biological_process"], go_evidence=["curated"],
            )
        kw = mock_api.call_args.kwargs
        assert kw["go_namespace"] == ["biological_process"]
        assert kw["go_evidence"] == ["curated"]

    @pytest.mark.asyncio
    async def test_gbm_value_error_becomes_tool_error(self, tool_fns, mock_ctx):
        from fastmcp.exceptions import ToolError
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            side_effect=ValueError("go_evidence contains invalid value"),
        ):
            with pytest.raises(ToolError):
                await tool_fns["genes_by_metabolite"](
                    mock_ctx, metabolite_ids=["kegg.compound:C00086"],
                    organism="Prochlorococcus MED4", go_evidence=["bogus"],
                )

    def test_responses_have_by_evidence_source_combination(self):
        from multiomics_explorer.mcp_server.tools import (
            GenesByMetaboliteResponse, MetabolitesByGeneResponse,
        )
        for model in (GenesByMetaboliteResponse, MetabolitesByGeneResponse):
            assert "by_evidence_source_combination" in model.model_fields
            entry = _list_item_model(model, "by_evidence_source_combination")
            assert set(entry.model_fields) >= {"evidence_sources", "pair_count"}

    def test_entity_models_carry_multi_source_counts(self):
        from multiomics_explorer.mcp_server.tools import (
            GbmByMetabolite, GbmTopGene, MbgByGene, MbgTopMetabolite,
        )
        assert "multi_source_gene_count" in GbmByMetabolite.model_fields
        assert "multi_source_metabolite_count" in GbmTopGene.model_fields
        assert "multi_source_metabolite_count" in MbgByGene.model_fields
        assert "multi_source_gene_count" in MbgTopMetabolite.model_fields

    @pytest.mark.asyncio
    async def test_gbm_envelope_roundtrip(self, tool_fns, mock_ctx):
        ret = {
            **_GBM_SAMPLE_API_RETURN,
            "by_evidence_source_combination": [
                {"evidence_sources": ["transport"], "pair_count": 20},
                {"evidence_sources": ["go_transport", "transport"],
                 "pair_count": 5},
                {"evidence_sources": ["metabolism"], "pair_count": 4},
            ],
            "by_metabolite": [{
                **_GBM_SAMPLE_API_RETURN["by_metabolite"][0],
                "multi_source_gene_count": 5,
            }],
            "top_genes": [{
                **_GBM_SAMPLE_API_RETURN["top_genes"][0],
                "multi_source_metabolite_count": 1,
            }],
        }
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=ret,
        ):
            res = await tool_fns["genes_by_metabolite"](
                mock_ctx, metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )
        got = [(e.evidence_sources, e.pair_count)
               for e in res.by_evidence_source_combination]
        assert got == [(["transport"], 20),
                       (["go_transport", "transport"], 5),
                       (["metabolism"], 4)]
        assert res.by_metabolite[0].multi_source_gene_count == 5
        assert res.top_genes[0].multi_source_metabolite_count == 1

    @pytest.mark.asyncio
    async def test_mbg_envelope_roundtrip(self, tool_fns, mock_ctx):
        ret = {
            **_MBG_SAMPLE_API_RETURN,
            "by_evidence_source_combination": [
                {"evidence_sources": ["transport"], "pair_count": 8}],
            "by_gene": [{
                **_MBG_SAMPLE_API_RETURN["by_gene"][0],
                "multi_source_metabolite_count": 1,
            }],
            "top_metabolites": [{
                **_MBG_SAMPLE_API_RETURN["top_metabolites"][0],
                "multi_source_gene_count": 2,
            }],
        }
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=ret,
        ):
            res = await tool_fns["metabolites_by_gene"](
                mock_ctx, locus_tags=["PMM0970"],
                organism="Prochlorococcus MED4",
            )
        assert [(e.evidence_sources, e.pair_count)
                for e in res.by_evidence_source_combination] == [
            (["transport"], 8)]
        assert res.by_gene[0].multi_source_metabolite_count == 1
        assert res.top_metabolites[0].multi_source_gene_count == 2

    def test_gene_overview_row_model_has_go_count(self, tool_fns):
        resp = _response_model(tool_fns, "gene_overview")
        row = _list_item_model(resp, "results")
        f = row.model_fields["go_transport_metabolite_count"]
        assert f.default == 0
        names = list(row.model_fields)
        assert (names.index("go_transport_metabolite_count")
                > names.index("transported_metabolite_count"))

    def test_list_organisms_row_model_has_go_count(self, tool_fns):
        resp = _response_model(tool_fns, "list_organisms")
        row = _list_item_model(resp, "results")
        assert row.model_fields["go_transport_metabolite_count"].default == 0
        names = list(row.model_fields)
        assert (names.index("go_transport_metabolite_count")
                > names.index("transported_metabolite_count"))

    def test_list_organisms_capability_model_has_go_count(self, tool_fns):
        resp = _response_model(tool_fns, "list_organisms")
        cap = _list_item_model(resp, "top_metabolic_capability")
        assert cap.model_fields["go_transport_metabolite_count"].default == 0

    @pytest.mark.asyncio
    async def test_list_organisms_roundtrip_go_count(self, tool_fns, mock_ctx):
        sample = {
            **TestListOrganismsWrapper._SAMPLE_ORG,
            "transported_metabolite_count": 120,
            "go_transport_metabolite_count": 45,
        }
        with patch(
            "multiomics_explorer.api.functions.list_organisms",
            return_value={
                "total_entries": 1, "total_matching": 1, "returned": 1,
                "truncated": False, "not_found": [], "results": [sample],
                "by_value_kind": [], "by_metric_type": [], "by_compartment": [],
                "top_metabolic_capability": [{
                    "organism_name": "Prochlorococcus MED4",
                    "reaction_count": 943,
                    "catalyzed_metabolite_count": 1039,
                    "transported_metabolite_count": 120,
                    "go_transport_metabolite_count": 45,
                }],
            },
        ):
            res = await tool_fns["list_organisms"](mock_ctx)
        assert res.results[0].go_transport_metabolite_count == 45
        assert res.top_metabolic_capability[0].go_transport_metabolite_count == 45

    @pytest.mark.asyncio
    async def test_gene_overview_roundtrip_go_count(self, tool_fns, mock_ctx):
        api_return = TestGeneOverviewPhase1PlumbingWrapper()._api_return_with_chem(
            "PMM0974", transported_metabolite_count=3,
            go_transport_metabolite_count=3,
            evidence_sources=["transport", "go_transport"],
        )
        with patch(
            "multiomics_explorer.api.functions.gene_overview",
            return_value=api_return,
        ):
            res = await tool_fns["gene_overview"](
                mock_ctx, locus_tags=["PMM0974"])
        assert res.results[0].go_transport_metabolite_count == 3


# ---------------------------------------------------------------------------
# TCDB cleanup surface (docs/tool-specs/tcdb-cleanup-surface.md) — Stage 1 RED
# ---------------------------------------------------------------------------

def _tcdb_resp_model(tool_fns, tool):
    import typing
    return typing.get_type_hints(tool_fns[tool])["return"]


def _tcdb_item_model(model, field):
    import typing
    ann = model.model_fields[field].annotation
    found = []

    def walk(t):
        if isinstance(t, type) and hasattr(t, "model_fields"):
            found.append(t)
            return
        for a in typing.get_args(t):
            walk(a)
    walk(ann)
    assert found, f"{model.__name__}.{field} carries no model"
    return found[0]


def _tcdb_all_models(tool_fns):
    """Every Pydantic model reachable from any tool's response annotation."""
    import typing
    seen: dict[str, type] = {}

    def walk(t):
        if isinstance(t, type) and hasattr(t, "model_fields"):
            if t.__qualname__ in seen:
                return
            seen[t.__qualname__] = t
            for f in t.model_fields.values():
                walk(f.annotation)
            return
        for a in typing.get_args(t):
            walk(a)
    for name in tool_fns:
        walk(_tcdb_resp_model(tool_fns, name))
    return seen


_TCDB_ONTOLOGY_TOOL_ARGS = {
    "gene_ontology_terms": dict(locus_tags=["PMM0710"], organism="MED4",
                                ontology="tcdb"),
    "genes_by_ontology": dict(ontology="tcdb", organism="MED4", level=2),
    "ontology_landscape": dict(organism="MED4", ontology=["tcdb"]),
    "pathway_enrichment": dict(organism="MED4", experiment_ids=["EXP1"],
                               ontology="tcdb", level=2),
    "cluster_enrichment": dict(analysis_id="A1", organism="MED4",
                               ontology="tcdb", level=2),
}

# Retired TCDB vocabulary that must not appear in any outfacing text (G3/G6).
_TCDB_RETIRED_TERMS = (
    "substrate_depth", "include_superseded", "transport_substrate_resolution",
    "tcdb_evidence_score", "attachment_depth", "tc_specificity",
    "substrate_breadth", "tcdb_family_count", "transport_most_specific_rows",
    "transport_inherited_rows",
)


class TestTcdbCleanupOntologyParams:
    """G4 / G5: include_weak_tcdb_hits on gene_ontology_terms /
    genes_by_ontology (not enrichment); tcdb_call on the five tools that
    take call_class. Both forwarded to api; ValueError -> ToolError."""

    @pytest.mark.parametrize("tool_name", sorted(_TCDB_ONTOLOGY_TOOL_ARGS))
    def test_tcdb_call_param_defaults_to_none(self, tool_fns, tool_name):
        import inspect
        sig = inspect.signature(tool_fns[tool_name])
        assert "call_class" in sig.parameters  # the twin it mirrors
        assert sig.parameters["tcdb_call"].default is None

    @pytest.mark.parametrize("tool_name", sorted(_TCDB_ONTOLOGY_TOOL_ARGS))
    def test_tcdb_call_field_description(self, tool_fns, tool_name):
        descs = [d for d in _field_descriptions(tool_fns, tool_name, "tcdb_call") if d]
        assert descs, f"{tool_name}.tcdb_call has no Field description"
        for d in descs:
            assert len(d) <= 250
        joined = " ".join(descs)
        assert "tcdb" in joined.lower()

    @pytest.mark.parametrize("tool_name", sorted(_TCDB_ONTOLOGY_TOOL_ARGS))
    def test_tcdb_call_is_a_string_list(self, tool_fns, tool_name):
        assert "list[" in _hint_str(tool_fns, tool_name, "tcdb_call")

    @pytest.mark.parametrize("tool_name", ["pathway_enrichment", "cluster_enrichment",
                                           "ontology_landscape"])
    def test_no_include_weak_tcdb_hits_off_the_gene_set_tools(self, tool_fns, tool_name):
        import inspect
        params = inspect.signature(tool_fns[tool_name]).parameters
        assert "include_weak_tcdb_hits" not in params
        assert "include_superseded" not in params

    @pytest.mark.parametrize("tool_name", ["gene_ontology_terms", "genes_by_ontology"])
    def test_include_weak_tcdb_hits_description(self, tool_fns, tool_name):
        descs = [d for d in _field_descriptions(
            tool_fns, tool_name, "include_weak_tcdb_hits") if d]
        assert descs
        joined = " ".join(descs)
        assert len(joined) <= 250
        assert "below_gate" in joined or "weak" in joined.lower()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("tool_name", sorted(_TCDB_ONTOLOGY_TOOL_ARGS))
    async def test_tcdb_call_forwarded_and_value_error_is_tool_error(
        self, tool_fns, mock_ctx, tool_name,
    ):
        with patch(
            f"multiomics_explorer.api.functions.{tool_name}",
            side_effect=ValueError(
                "Filter 'tcdb_call' is not supported for ontology 'go_bp'."),
        ) as mock_api:
            with pytest.raises(ToolError, match="tcdb_call"):
                await tool_fns[tool_name](
                    mock_ctx, **_TCDB_ONTOLOGY_TOOL_ARGS[tool_name],
                    tcdb_call=["eggnog"],
                )
        assert mock_api.call_args.kwargs["tcdb_call"] == ["eggnog"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("tool_name", ["gene_ontology_terms", "genes_by_ontology"])
    async def test_include_weak_tcdb_hits_forwarded(self, tool_fns, mock_ctx, tool_name):
        with patch(
            f"multiomics_explorer.api.functions.{tool_name}",
            side_effect=ValueError("stop"),
        ) as mock_api:
            with pytest.raises(ToolError):
                await tool_fns[tool_name](
                    mock_ctx, **_TCDB_ONTOLOGY_TOOL_ARGS[tool_name],
                    include_weak_tcdb_hits=True,
                )
        kwargs = mock_api.call_args.kwargs
        assert kwargs["include_weak_tcdb_hits"] is True
        assert "include_superseded" not in kwargs

    @pytest.mark.asyncio
    @pytest.mark.parametrize("tool_name", ["pathway_enrichment", "cluster_enrichment"])
    async def test_enrichment_does_not_forward_weak_hits(self, tool_fns, mock_ctx, tool_name):
        with patch(
            f"multiomics_explorer.api.functions.{tool_name}",
            side_effect=ValueError("stop"),
        ) as mock_api:
            with pytest.raises(ToolError):
                await tool_fns[tool_name](
                    mock_ctx, **_TCDB_ONTOLOGY_TOOL_ARGS[tool_name])
        assert "include_weak_tcdb_hits" not in mock_api.call_args.kwargs
        assert mock_api.call_args.kwargs.get("tcdb_call") is None

    @pytest.mark.asyncio
    async def test_min_evidence_score_on_tcdb_raises_tool_error(self, tool_fns, mock_ctx):
        """G3: TCDB no longer carries the evidence_score axis."""
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            side_effect=ValueError(
                "Filter 'min_evidence_score' is not supported for ontology "
                "'tcdb'. tcdb carries: sources, evidence, tier, tcdb_call, tcdb_gate."),
        ):
            with pytest.raises(ToolError, match="min_evidence_score"):
                await tool_fns["genes_by_ontology"](
                    mock_ctx, ontology="tcdb", organism="MED4", level=2,
                    min_evidence_score=0.5,
                )


class TestTcdbCleanupOntologyRowModels:
    """TCDB rows in genes_by_ontology / gene_ontology_terms: compact
    tcdb_call / tcdb_gate / tcdb_calls; verbose tcdb_scov /
    tcdb_best_hit_rank / tcdb_bitscore / tcdb_bitscore_ratio; TCDB-only
    attachment_depth / source_agreement / go_support gone; shared MEROPS
    fields stay; shared qcov says percent."""

    _NEW = ("tcdb_call", "tcdb_gate", "tcdb_calls", "tcdb_scov",
            "tcdb_best_hit_rank", "tcdb_bitscore", "tcdb_bitscore_ratio")
    _GONE = ("attachment_depth", "source_agreement", "go_support")
    _SHARED = ("confidence_score", "pfam_support", "consensus_n",
               "identity", "qcov", "evalue", "tier", "sources")

    @pytest.mark.parametrize("tool_name", ["genes_by_ontology", "gene_ontology_terms"])
    @pytest.mark.parametrize("field", _NEW)
    def test_new_tcdb_fields_present(self, tool_fns, tool_name, field):
        row = _row_model(tool_fns, tool_name)
        assert field in row.model_fields, f"{row.__name__}.{field}"
        f = row.model_fields[field]
        assert f.default is None
        assert f.description and len(f.description) <= 250

    @pytest.mark.parametrize("tool_name", ["genes_by_ontology", "gene_ontology_terms"])
    @pytest.mark.parametrize("field", _GONE)
    def test_tcdb_only_retired_fields_gone(self, tool_fns, tool_name, field):
        assert field not in _row_model(tool_fns, tool_name).model_fields

    @pytest.mark.parametrize("tool_name", ["genes_by_ontology", "gene_ontology_terms"])
    @pytest.mark.parametrize("field", _SHARED)
    def test_shared_fields_stay(self, tool_fns, tool_name, field):
        assert field in _row_model(tool_fns, tool_name).model_fields

    @pytest.mark.parametrize("tool_name", ["genes_by_ontology", "gene_ontology_terms"])
    def test_tcdb_calls_is_a_string_list(self, tool_fns, tool_name):
        ann = str(_row_model(tool_fns, tool_name).model_fields["tcdb_calls"].annotation)
        assert "list[str]" in ann

    @pytest.mark.parametrize("tool_name", ["genes_by_ontology", "gene_ontology_terms"])
    def test_qcov_description_says_percent(self, tool_fns, tool_name):
        desc = _row_model(tool_fns, tool_name).model_fields["qcov"].description or ""
        assert "percent" in desc.lower()
        assert "fraction" not in desc.lower()

    @pytest.mark.parametrize("tool_name", ["genes_by_ontology", "gene_ontology_terms"])
    @pytest.mark.parametrize("field", ["confidence_score", "pfam_support", "consensus_n"])
    def test_shared_scores_no_longer_claim_tcdb(self, tool_fns, tool_name, field):
        """These stay for MEROPS only; their sparse note must not list tcdb."""
        desc = _row_model(tool_fns, tool_name).model_fields[field].description or ""
        assert "tcdb" not in desc.lower(), desc

    @pytest.mark.parametrize("tool_name", ["genes_by_ontology", "gene_ontology_terms"])
    def test_evidence_score_description_drops_tcdb(self, tool_fns, tool_name):
        row = _row_model(tool_fns, tool_name)
        desc = row.model_fields["evidence_score"].description or ""
        assert "tcdb" not in desc.lower(), desc

    @pytest.mark.parametrize("tool_name", ["genes_by_ontology", "gene_ontology_terms"])
    def test_row_accepts_a_tcdb_row(self, tool_fns, tool_name):
        row = _row_model(tool_fns, tool_name)
        payload = {
            "locus_tag": "PMM0710", "term_id": "tcdb:3.A.1.7.6",
            "term_name": "PstSCAB", "level": 4, "is_informative": True,
            "evidence": "homology",
            "tcdb_call": "diamond_best_hit", "tcdb_gate": "direct",
            "tcdb_calls": ["diamond_best_hit", "diamond_tier", "eggnog"],
            "tcdb_best_hit_rank": 1, "tcdb_scov": 88.0, "identity": 61.0,
            "qcov": 97.0,
        }
        required = {n for n, f in row.model_fields.items() if f.is_required()}
        missing = required - payload.keys()
        assert missing <= {"organism_name", "gene_name", "product",
                           "ontology_type", "term_name"}, missing
        payload.update({n: "x" for n in missing})
        inst = row(**payload)
        assert inst.tcdb_calls == ["diamond_best_hit", "diamond_tier", "eggnog"]
        assert inst.tcdb_gate == "direct"


class TestTcdbCleanupOntologyEnvelopes:
    @pytest.mark.parametrize("tool_name", ["genes_by_ontology", "gene_ontology_terms"])
    def test_by_tcdb_call_declared(self, tool_fns, tool_name):
        resp = _tcdb_resp_model(tool_fns, tool_name)
        assert "by_tcdb_call" in resp.model_fields
        assert "by_call_class" in resp.model_fields  # its twin

    def test_search_ontology_row_tcdb_term_columns(self, tool_fns):
        row = _row_model(tool_fns, "search_ontology")
        for f in ("superfamily", "tcdb_substrate_count", "direction",
                  "proteins"):
            assert f in row.model_fields, f
        # TcdbFamily.metabolite_count is gone; the column was TCDB-only here.
        assert "metabolite_count" not in row.model_fields

    def test_ontology_term_details_row_tcdb_columns(self, tool_fns):
        row = _row_model(tool_fns, "ontology_term_details")
        for f in ("tcdb_id", "tc_class_id", "superfamily",
                  "tcdb_substrate_count", "direction", "direction_basis",
                  "proteins"):
            assert f in row.model_fields, f
        # KEGG pathway terms keep metabolite_count; its prose must drop TCDB.
        desc = row.model_fields["metabolite_count"].description or ""
        assert "tcdb" not in desc.lower(), desc

    def test_ontology_term_details_row_declares_every_compact_column(self, tool_fns):
        """A `term_details_compact` column missing from the row model is
        silently dropped over MCP (TIGR `ncbifam_family_count` was)."""
        from multiomics_explorer.kg.queries_lib import ONTOLOGY_CONFIG
        row = _row_model(tool_fns, "ontology_term_details")
        for key, cfg in ONTOLOGY_CONFIG.items():
            for f in cfg.get("term_details_compact") or []:
                assert f in row.model_fields, (key, f)

    @pytest.mark.asyncio
    async def test_ontology_term_details_roundtrip_tcdb_columns(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.ontology_term_details",
            return_value=_OTD_API_RETURN,
        ):
            result = await tool_fns["ontology_term_details"](
                mock_ctx, term_ids=["tcdb:3.A.1", "go:0006979", "bogus:xyz"])
        tcdb_row = next(r for r in result.results if r.ontology == "tcdb")
        assert tcdb_row.tcdb_substrate_count == 551
        assert tcdb_row.direction == "unknown"


class TestTcdbCleanupChemistryModels:
    """gbm / mbg envelope models for the route rollup and the
    family-substrates hint."""

    @pytest.mark.parametrize("name", ["GbmByTcdbRoute", "MbgByTcdbRoute"])
    def test_route_model_literal(self, name):
        from pydantic import ValidationError
        import multiomics_explorer.mcp_server.tools as tools_mod
        model = getattr(tools_mod, name)
        for ok in ("direct", "family"):
            assert model(tcdb_route=ok, count=1).tcdb_route == ok
        for bad in ("most_specific", "inherited"):
            with pytest.raises(ValidationError):
                model(tcdb_route=bad, count=1)

    @pytest.mark.parametrize("tool", ["genes_by_metabolite", "metabolites_by_gene"])
    def test_not_shown_is_nullable_counts(self, tool_fns, tool):
        resp = _tcdb_resp_model(tool_fns, tool)
        field = resp.model_fields["tcdb_family_substrates_not_shown"]
        assert "None" in str(field.annotation)
        assert field.description and len(field.description) <= 250
        hint_model = _tcdb_item_model(resp, "tcdb_family_substrates_not_shown")
        assert set(hint_model.model_fields) == {"genes", "metabolites", "rows"}

    @pytest.mark.parametrize("tool", ["genes_by_metabolite", "metabolites_by_gene"])
    def test_skipped_entry_fields(self, tool_fns, tool):
        resp = _tcdb_resp_model(tool_fns, tool)
        field = resp.model_fields["tcdb_family_substrates_skipped"]
        assert field.description and len(field.description) <= 250
        entry = _tcdb_item_model(resp, "tcdb_family_substrates_skipped")
        assert set(entry.model_fields) >= {
            "locus_tag", "tcdb_id", "tcdb_substrate_count"}

    @pytest.mark.parametrize("tool", ["genes_by_metabolite", "metabolites_by_gene"])
    def test_include_tcdb_family_substrates_description(self, tool_fns, tool):
        descs = [d for d in _field_descriptions(
            tool_fns, tool, "include_tcdb_family_substrates") if d]
        assert descs
        joined = " ".join(descs)
        assert len(joined) <= 250
        assert "family" in joined.lower()

    @pytest.mark.parametrize("name", ["GbmTopTcdbFamily", "MbgTopTcdbFamily"])
    def test_top_tcdb_family_level_kind_prose(self, name):
        import multiomics_explorer.mcp_server.tools as tools_mod
        model = getattr(tools_mod, name)
        desc = model.model_fields["level_kind"].description or ""
        assert "tc_system" in desc
        assert "tc_specificity" not in desc
        entry = model(tcdb_family_id="tcdb:3.A.1.7", tcdb_family_name="PhoT",
                      level_kind="tc_subfamily", tcdb_route="family",
                      direction="uptake", gene_count=1, metabolite_count=2)
        assert entry.tcdb_route == "family"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("tool,anchor", [
        ("genes_by_metabolite", {"metabolite_ids": ["kegg.compound:C00009"]}),
        ("metabolites_by_gene", {"locus_tags": ["PMM0710"]}),
    ])
    async def test_hint_absent_keys_default(self, tool_fns, mock_ctx, tool, anchor):
        """Older api dicts without the hint keys still validate: skipped
        defaults to [] (the hint itself is always set by the api)."""
        base = _GBM_SAMPLE_API_RETURN if tool == "genes_by_metabolite" \
            else _MBG_SAMPLE_API_RETURN
        ret = {k: v for k, v in base.items() if k != "tcdb_family_substrates_skipped"}
        with patch(f"multiomics_explorer.api.functions.{tool}", return_value=ret):
            result = await tool_fns[tool](
                mock_ctx, organism="Prochlorococcus MED4", **anchor)
        assert result.tcdb_family_substrates_skipped == []


class TestTcdbCleanupGeneOverviewModel:
    def test_row_fields(self, tool_fns):
        row = _row_model(tool_fns, "gene_overview")
        f = row.model_fields
        assert f["tcdb_assignment_count"].default == 0
        assert "None" in str(f["tcdb_best_hit_identity"].annotation)
        assert f["tcdb_best_hit_identity"].default is None
        for retired in ("tcdb_family_count", "tcdb_evidence_score_max",
                        "transport_substrate_resolution"):
            assert retired not in f, retired

    def test_descriptions(self, tool_fns):
        f = _row_model(tool_fns, "gene_overview").model_fields
        ident = f["tcdb_best_hit_identity"].description or ""
        assert "rank" in ident.lower() or "best hit" in ident.lower()
        assert len(ident) <= 250
        assign = f["tcdb_assignment_count"].description or ""
        assert "deepest" not in assign.lower()
        assert assign

    def test_has_tcdb_description_reads_assignment_count(self, tool_fns):
        resp = _tcdb_resp_model(tool_fns, "gene_overview")
        desc = resp.model_fields["has_tcdb"].description or ""
        assert "tcdb_assignment_count" in desc
        assert "deepest" not in desc.lower()

    @pytest.mark.asyncio
    async def test_best_hit_identity_roundtrip(self, tool_fns, mock_ctx):
        api_return = TestGeneOverviewPhase1PlumbingWrapper()._api_return_with_chem(
            "PMM0125", tcdb_best_hit_identity=34.8, tcdb_assignment_count=0,
        )
        with patch("multiomics_explorer.api.functions.gene_overview",
                   return_value=api_return):
            res = await tool_fns["gene_overview"](mock_ctx, locus_tags=["PMM0125"])
        r = res.results[0]
        # Not gated: a below_gate (< 40%) best hit is still reported.
        assert r.tcdb_best_hit_identity == 34.8
        assert r.tcdb_assignment_count == 0


class TestTcdbCleanupProse:
    """G3 / G6: retired TCDB vocabulary is gone from every outfacing
    surface — tool docstrings, param Field descriptions, response-model
    field descriptions — and list_metabolites.transporter_count is
    reworded (direct systems, no substrate_depth)."""

    def test_no_retired_terms_in_tool_docstrings(self, tool_fns):
        import inspect
        hits = [
            (name, term) for name, fn in tool_fns.items()
            for term in _TCDB_RETIRED_TERMS
            if term in (inspect.getdoc(fn) or "")
        ]
        assert not hits, hits

    def test_no_retired_terms_in_param_descriptions(self, tool_fns):
        import inspect
        hits = []
        for name, fn in tool_fns.items():
            for param in inspect.signature(fn).parameters:
                if param == "ctx":
                    continue
                try:
                    descs = _field_descriptions(tool_fns, name, param)
                except AssertionError:
                    continue
                text = " ".join(d for d in descs if d)
                hits += [(name, param, t) for t in _TCDB_RETIRED_TERMS if t in text]
        assert not hits, hits

    def test_no_retired_terms_in_response_model_descriptions(self, tool_fns):
        hits = []
        for qual, model in _tcdb_all_models(tool_fns).items():
            texts = [model.__doc__ or ""] + [
                (f.description or "") for f in model.model_fields.values()]
            for term in _TCDB_RETIRED_TERMS:
                if any(term in t for t in texts):
                    hits.append((qual, term))
        assert not hits, hits

    @pytest.mark.parametrize("term", ["tcdb_evidence_score", "tcdb_family_count",
                                      "transport_substrate_resolution",
                                      "substrate_depth", "tc_specificity"])
    def test_no_retired_field_names_in_models(self, tool_fns, term):
        names = [
            (qual, f) for qual, model in _tcdb_all_models(tool_fns).items()
            for f in model.model_fields if f.startswith(term)
        ]
        assert not names, names

    def test_list_metabolites_transporter_count_description(self, tool_fns):
        row = _row_model(tool_fns, "list_metabolites")
        desc = row.model_fields["transporter_count"].description or ""
        assert "substrate_depth" not in desc
        assert "direct" in desc.lower()

    def test_list_filter_values_literal_tcdb_values(self, tool_fns):
        hint = _hint_str(tool_fns, "list_filter_values", "filter_type")
        for v in ("tcdb_call", "tcdb_gate", "direction"):
            assert f"'{v}'" in hint, v
        assert "'attachment_depth'" not in hint


class TestTcdbCleanupReviewFixes:
    """Stage-3 review fixes: TCDB trust_axes examples drop evidence_score,
    evidence_score_stats says None for TCDB, tcdb_call describes edge-level
    gating, and tier prose names both TCDB derivations."""

    @pytest.mark.parametrize("tool_name", [
        "pathway_enrichment", "cluster_enrichment", "genes_by_ontology",
    ])
    def test_trust_axes_example_has_no_tcdb_evidence_score(self, tool_fns, tool_name):
        resp = _response_model(tool_fns, tool_name)
        desc = resp.model_fields["trust_axes"].description or ""
        assert "'tcdb'" in desc, desc
        assert "'evidence_score'" not in desc, desc

    @pytest.mark.parametrize("tool_name", ["genes_by_ontology", "gene_ontology_terms"])
    def test_evidence_score_stats_none_for_tcdb(self, tool_fns, tool_name):
        desc = _response_model(tool_fns, tool_name).model_fields[
            "evidence_score_stats"].description or ""
        assert "None for TCDB" in desc, desc

    @pytest.mark.parametrize("tool_name", ["genes_by_ontology", "gene_ontology_terms"])
    def test_tcdb_call_describes_edge_gating(self, tool_fns, tool_name):
        desc = _param_description(tool_fns, tool_name, "tcdb_call")
        assert "representative tcdb_call is in" not in desc, desc
        assert "edges" in desc and "before the representative" in desc, desc
        assert "ancestor" in desc, desc
        assert len(desc) <= 250, len(desc)

    def test_tier_prose_names_both_tcdb_derivations(self, tool_fns):
        desc = _param_description(tool_fns, "genes_by_ontology", "max_tier")
        assert "truncation depth" not in desc, desc
        for s in ("diamond_tier", "diamond_best_hit", "identity band"):
            assert s in desc, s
        for tool_name in ("genes_by_ontology", "gene_ontology_terms"):
            row = _row_model(tool_fns, tool_name)
            tdesc = row.model_fields["tier"].description or ""
            assert "identity band" in tdesc and "eggnog" in tdesc, tdesc


# ===========================================================================
# TCDB display names + metabolite structure_kind (RED) —
# docs/tool-specs/tcdb-display-name-and-structure-kind.md (2c.20 / 2c.21)
# ===========================================================================

_DN_SUBFAMILY_NAME = (
    "The ATP-binding Cassette (ABC) Superfamily — subfamily 3.A.1.118")


def _dn_api_return(base):
    """Sample api return with structure_kind on rows + a chemical-role row."""
    metab, trans = (dict(r) for r in base["results"])
    metab["metabolite_structure_kind"] = "defined"
    trans["metabolite_structure_kind"] = "generic"
    trans["tcdb_family_name"] = _DN_SUBFAMILY_NAME
    role = {**trans, "locus_tag": "PMM0711",
            "metabolite_id": "chebi.role:33281",
            "metabolite_name": "antimicrobial agent",
            "target_kind": "chemical_role",
            "metabolite_structure_kind": None}
    for k in ("metabolite_formula", "metabolite_mass", "metabolite_chebi_id"):
        role.pop(k, None)
    return {**base, "returned": 3, "results": [metab, trans, role]}


class TestGeneReactionMetaboliteTripletStructureKind:
    """D2 Pydantic: `metabolite_structure_kind` on the shared gbm/mbg row."""

    def _model(self):
        from multiomics_explorer.mcp_server.tools import (
            GeneReactionMetaboliteTriplet,
        )
        return GeneReactionMetaboliteTriplet

    def test_field_exists_default_none(self):
        f = self._model().model_fields["metabolite_structure_kind"]
        assert f.default is None

    def test_field_follows_chebi_id(self):
        names = list(self._model().model_fields)
        assert names.index("metabolite_structure_kind") == (
            names.index("metabolite_chebi_id") + 1)

    @pytest.mark.parametrize("value", ["defined", "generic", "polymer", None])
    def test_accepts_allowed_values_and_null(self, value):
        row = {**_GBM_TRANS_ROW, "metabolite_structure_kind": value}
        m = self._model()(**row)
        assert m.metabolite_structure_kind == value

    def test_rejects_unknown_value(self):
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            self._model()(**{**_GBM_TRANS_ROW,
                             "metabolite_structure_kind": "molecule"})

    def test_description_explains_generic_and_role_null(self):
        desc = self._model().model_fields[
            "metabolite_structure_kind"].description or ""
        for s in ("defined", "generic", "polymer", "chemical-role"):
            assert s in desc, s

    def test_serialized_when_set(self):
        m = self._model()(**{**_GBM_TRANS_ROW,
                             "metabolite_structure_kind": "generic"})
        assert m.model_dump()["metabolite_structure_kind"] == "generic"


class TestGenesByMetaboliteStructureKindWrapper:
    """D2: the genes_by_metabolite wrapper surfaces the column on rows."""

    @pytest.mark.asyncio
    async def test_rows_carry_structure_kind(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=_dn_api_return(_GBM_SAMPLE_API_RETURN),
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx, metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )
        by_lt = {r.locus_tag: r for r in result.results}
        assert by_lt["PMM0944"].metabolite_structure_kind == "defined"
        assert by_lt["PMM0974"].metabolite_structure_kind == "generic"
        assert by_lt["PMM0711"].metabolite_structure_kind is None
        dumped = by_lt["PMM0974"].model_dump()
        assert dumped["metabolite_structure_kind"] == "generic"

    @pytest.mark.asyncio
    async def test_tcdb_family_display_name_surfaces(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_metabolite",
            return_value=_dn_api_return(_GBM_SAMPLE_API_RETURN),
        ):
            result = await tool_fns["genes_by_metabolite"](
                mock_ctx, metabolite_ids=["kegg.compound:C00086"],
                organism="Prochlorococcus MED4",
            )
        trans = next(r for r in result.results if r.locus_tag == "PMM0974")
        assert trans.tcdb_family_name == _DN_SUBFAMILY_NAME


class TestMetabolitesByGeneStructureKindWrapper:
    """D2: the metabolites_by_gene wrapper surfaces the column on rows."""

    @pytest.mark.asyncio
    async def test_rows_carry_structure_kind(self, tool_fns, mock_ctx):
        api_ret = _dn_api_return(_MBG_SAMPLE_API_RETURN)
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_gene",
            return_value=api_ret,
        ):
            result = await tool_fns["metabolites_by_gene"](
                mock_ctx,
                locus_tags=[r["locus_tag"] for r in api_ret["results"]],
                organism="Prochlorococcus MED4",
            )
        kinds = {r.locus_tag: r.metabolite_structure_kind
                 for r in result.results}
        assert sorted(k for k in kinds.values() if k) == ["defined", "generic"]
        assert kinds["PMM0711"] is None


class TestTcdbFamilyNameDescriptions:
    """D3: TCDB name descriptions describe the display name, not a tcdb_id
    fallback."""

    @pytest.mark.parametrize("model_name", ["GbmTopTcdbFamily", "MbgTopTcdbFamily"])
    def test_top_tcdb_family_name_description(self, model_name):
        import multiomics_explorer.mcp_server.tools as t
        desc = getattr(t, model_name).model_fields[
            "tcdb_family_name"].description or ""
        assert "falls back to the `tcdb_id`" not in desc
        assert "nearest named ancestor" in desc
        assert "subfamily" in desc and "system" in desc

    def test_row_tcdb_family_name_description(self):
        from multiomics_explorer.mcp_server.tools import (
            GeneReactionMetaboliteTriplet,
        )
        desc = GeneReactionMetaboliteTriplet.model_fields[
            "tcdb_family_name"].description or ""
        assert "nearest named ancestor" in desc



# ===========================================================================
# Release prep (RED) —
# docs/tool-specs/release-prep-transport-reach-and-alpha6-cleanup.md §4.3.2
# not_found.publication_doi -> publication_dois on LmaNotFound /
# MqaNotFound / MfaNotFound (MCP-visible, Breaking).
# ===========================================================================

_RP_NF = {
    "assay_ids": ["bogus_assay"],
    "metabolite_ids": [],
    "experiment_ids": [],
    "publication_dois": ["10.x/bogus"],
}


class TestReleasePrepNotFoundPublicationDoisWrapper:

    @staticmethod
    def _assert_model(not_found):
        fields = type(not_found).model_fields
        assert "publication_dois" in fields
        assert "publication_doi" not in fields
        assert not_found.publication_dois == ["10.x/bogus"]
        assert not_found.assay_ids == ["bogus_assay"]

    @pytest.mark.asyncio
    async def test_list_metabolite_assays(self, tool_fns, mock_ctx):
        api_return = {
            **TestListMetaboliteAssaysWrapper._SAMPLE_API_RETURN,
            "not_found": dict(_RP_NF),
        }
        with patch(
            "multiomics_explorer.api.functions.list_metabolite_assays",
            return_value=api_return,
        ):
            result = await tool_fns["list_metabolite_assays"](mock_ctx)
        self._assert_model(result.not_found)

    @pytest.mark.asyncio
    async def test_metabolites_by_quantifies_assay(self, tool_fns, mock_ctx):
        api_return = {
            **TestMetabolitesByQuantifiesAssayWrapper._SAMPLE_API_RETURN,
            "not_found": dict(_RP_NF),
        }
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_quantifies_assay",
            return_value=api_return,
        ):
            result = await tool_fns["metabolites_by_quantifies_assay"](
                mock_ctx, assay_ids=["bogus_assay"], summary=True)
        self._assert_model(result.not_found)

    @pytest.mark.asyncio
    async def test_metabolites_by_flags_assay(self, tool_fns, mock_ctx):
        api_return = {
            **TestMetabolitesByFlagsAssayWrapper._SAMPLE_API_RETURN,
            "not_found": dict(_RP_NF),
        }
        with patch(
            "multiomics_explorer.api.functions.metabolites_by_flags_assay",
            return_value=api_return,
        ):
            result = await tool_fns["metabolites_by_flags_assay"](
                mock_ctx, assay_ids=["bogus_assay"], summary=True)
        self._assert_model(result.not_found)


@pytest.mark.parametrize("tool_name", ["pathway_enrichment", "cluster_enrichment"])
def test_enrichment_background_describes_annotated_mode(tool_fns, tool_name):
    """backlog 3.12: the background param names the annotated mode."""
    desc = _param_description(tool_fns, tool_name, "background")
    assert "'annotated'" in desc, desc


# ---------------------------------------------------------------------------
# 2d.7a — relax single-organism gates on the locus-tag tools (RED).
# Spec: docs/tool-specs/2d7-single-organism-gates.md. `organism` optional on
# the 4 wrappers; `by_organism` envelope models on 3 (GO-terms
# {organism_name, gene_count}; clusters / metrics {organism_name, count});
# verbose `organism_name` row field on clusters / metrics rows.
# ---------------------------------------------------------------------------

import inspect as _inspect_2d7
import typing as _typing_2d7

_2D7_MED4 = "Prochlorococcus MED4"
_2D7_MIT9313 = "Prochlorococcus MIT9313"

_2D7_GOT_RETURN = {
    "total_matching": 2, "total_genes": 2, "total_terms": 2,
    "by_ontology": [{"ontology_type": "go_bp", "term_count": 2, "gene_count": 2}],
    "by_term": [],
    "terms_per_gene_min": 1, "terms_per_gene_max": 1,
    "terms_per_gene_median": 1.0,
    "returned": 2, "offset": 0, "truncated": False,
    "not_found": [], "no_terms": [],
    "by_organism": [
        {"organism_name": _2D7_MED4, "gene_count": 1},
        {"organism_name": _2D7_MIT9313, "gene_count": 1},
    ],
    "results": [
        {"locus_tag": "PMM0001", "term_id": "go:1", "term_name": "a",
         "level": 3, "is_informative": True},
        {"locus_tag": "PMT0419", "term_id": "go:2", "term_name": "b",
         "level": 3, "is_informative": True},
    ],
}

_2D7_GCBG_RETURN = {
    "total_matching": 2, "total_clusters": 2,
    "genes_with_clusters": 2, "genes_without_clusters": 0,
    "not_found": [], "not_matched": [],
    "by_cluster_type": [], "by_treatment_type": [],
    "by_background_factors": [], "by_analysis": [],
    "by_organism": [
        {"organism_name": _2D7_MED4, "count": 1},
        {"organism_name": _2D7_MIT9313, "count": 1},
    ],
    "returned": 2, "offset": 0, "truncated": False,
    "results": [
        {"locus_tag": lt, "gene_name": None, "cluster_id": f"c:{lt}",
         "cluster_name": "c", "cluster_type": "stress_response",
         "membership_score": None, "analysis_id": "ca:1",
         "analysis_name": "a", "treatment_type": [],
         "background_factors": [], "organism_name": org}
        for lt, org in (("PMM0370", _2D7_MED4), ("PMT0856", _2D7_MIT9313))
    ],
}

_2D7_GDM_RETURN = {
    "total_matching": 2, "total_derived_metrics": 2,
    "genes_with_metrics": 2, "genes_without_metrics": 0,
    "not_found": [], "not_matched": [],
    "by_value_kind": [], "by_metric_type": [], "by_metric": [],
    "by_compartment": [], "by_treatment_type": [],
    "by_background_factors": [], "by_publication": [],
    "by_organism": [
        {"organism_name": _2D7_MED4, "count": 1},
        {"organism_name": _2D7_MIT9313, "count": 1},
    ],
    "returned": 2, "offset": 0, "truncated": False,
    "results": [
        {"locus_tag": lt, "gene_name": None, "derived_metric_id": f"dm:{lt}",
         "value_kind": "numeric", "name": "m", "value": 1.0,
         "rankable": False, "has_p_value": False, "rank_by_metric": None,
         "metric_percentile": None, "metric_bucket": None,
         "organism_name": org}
        for lt, org in (("PMM0001", _2D7_MED4), ("PMT0419", _2D7_MIT9313))
    ],
}

_2D7_TOOLS = [
    "gene_ontology_terms", "gene_clusters_by_gene",
    "gene_derived_metrics", "metabolites_by_gene",
]


def _2d7_response_model(tool_fns, tool):
    return _typing_2d7.get_type_hints(tool_fns[tool])["return"]


def _2d7_list_item_model(model, field):
    ann = model.model_fields[field].annotation
    (item,) = _typing_2d7.get_args(ann)
    return item


class Test2d7OrganismOptionalWrappers:

    @pytest.mark.parametrize("tool", _2D7_TOOLS)
    def test_organism_param_defaults_to_none(self, tool_fns, tool):
        param = _inspect_2d7.signature(tool_fns[tool]).parameters["organism"]
        assert param.default is None

    @pytest.mark.parametrize("tool", _2D7_TOOLS)
    def test_organism_annotation_allows_none(self, tool_fns, tool):
        hints = _typing_2d7.get_type_hints(tool_fns[tool], include_extras=True)
        base = _typing_2d7.get_args(hints["organism"])[0] \
            if _typing_2d7.get_origin(hints["organism"]) is _typing_2d7.Annotated \
            else hints["organism"]
        # unwrap nested Annotated (metabolites_by_gene wraps a param alias)
        while _typing_2d7.get_origin(base) is _typing_2d7.Annotated:
            base = _typing_2d7.get_args(base)[0]
        assert type(None) in _typing_2d7.get_args(base), base

    @pytest.mark.asyncio
    async def test_gene_ontology_terms_without_organism_forwards_none(
        self, tool_fns, mock_ctx,
    ):
        with patch("multiomics_explorer.api.functions.gene_ontology_terms",
                   return_value=_2D7_GOT_RETURN) as mock_api:
            await tool_fns["gene_ontology_terms"](
                mock_ctx, locus_tags=["PMM0001", "PMT0419"])
        assert mock_api.call_args.kwargs["organism"] is None

    @pytest.mark.asyncio
    async def test_metabolites_by_gene_without_organism_forwards_none(
        self, tool_fns, mock_ctx,
    ):
        with patch("multiomics_explorer.api.functions.metabolites_by_gene",
                   side_effect=ValueError("stop")) as mock_api:
            with pytest.raises(ToolError):
                await tool_fns["metabolites_by_gene"](
                    mock_ctx, locus_tags=["PMM0963"])
        call = mock_api.call_args
        org = call.kwargs.get("organism", call.args[1] if len(call.args) > 1 else None)
        assert org is None

    @pytest.mark.asyncio
    async def test_metabolites_by_gene_mixed_batch_is_tool_error(
        self, tool_fns, mock_ctx,
    ):
        msg = ("locus_tags span multiple organisms: Prochlorococcus MED4, "
               "Prochlorococcus MIT9313 — call once per organism")
        with patch("multiomics_explorer.api.functions.metabolites_by_gene",
                   side_effect=ValueError(msg)):
            with pytest.raises(ToolError, match="span multiple organisms"):
                await tool_fns["metabolites_by_gene"](
                    mock_ctx, locus_tags=["PMM0963", "PMT0419"])


class Test2d7ByOrganismWrappers:

    def test_gene_ontology_terms_by_organism_model(self, tool_fns):
        resp = _2d7_response_model(tool_fns, "gene_ontology_terms")
        assert "by_organism" in resp.model_fields
        assert resp.model_fields["by_organism"].description
        item = _2d7_list_item_model(resp, "by_organism")
        assert set(item.model_fields) == {"organism_name", "gene_count"}

    @pytest.mark.parametrize("tool", ["gene_clusters_by_gene",
                                      "gene_derived_metrics"])
    def test_row_tools_by_organism_model(self, tool_fns, tool):
        resp = _2d7_response_model(tool_fns, tool)
        assert "by_organism" in resp.model_fields
        assert resp.model_fields["by_organism"].description
        item = _2d7_list_item_model(resp, "by_organism")
        assert set(item.model_fields) == {"organism_name", "count"}

    @pytest.mark.parametrize("tool", ["gene_clusters_by_gene",
                                      "gene_derived_metrics"])
    def test_row_tools_verbose_organism_name_field(self, tool_fns, tool):
        resp = _2d7_response_model(tool_fns, tool)
        row = _2d7_list_item_model(resp, "results")
        assert "organism_name" in row.model_fields
        f = row.model_fields["organism_name"]
        assert not f.is_required()   # verbose-only
        assert f.description

    @pytest.mark.asyncio
    async def test_gene_ontology_terms_by_organism_forwarded(
        self, tool_fns, mock_ctx,
    ):
        with patch("multiomics_explorer.api.functions.gene_ontology_terms",
                   return_value=_2D7_GOT_RETURN):
            result = await tool_fns["gene_ontology_terms"](
                mock_ctx, locus_tags=["PMM0001", "PMT0419"])
        assert [(b.organism_name, b.gene_count) for b in result.by_organism] == [
            (_2D7_MED4, 1), (_2D7_MIT9313, 1)]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("tool,api_return", [
        ("gene_clusters_by_gene", _2D7_GCBG_RETURN),
        ("gene_derived_metrics", _2D7_GDM_RETURN),
    ])
    async def test_row_tools_by_organism_and_row_organism_forwarded(
        self, tool_fns, mock_ctx, tool, api_return,
    ):
        with patch(f"multiomics_explorer.api.functions.{tool}",
                   return_value=api_return):
            result = await tool_fns[tool](
                mock_ctx, locus_tags=[r["locus_tag"] for r in api_return["results"]],
                verbose=True)
        assert [(b.organism_name, b.count) for b in result.by_organism] == [
            (_2D7_MED4, 1), (_2D7_MIT9313, 1)]
        assert [r.organism_name for r in result.results] == [
            _2D7_MED4, _2D7_MIT9313]
        dumped = result.results[0].model_dump()
        assert dumped["organism_name"] == _2D7_MED4

    @pytest.mark.asyncio
    @pytest.mark.parametrize("tool,api_return", [
        ("gene_clusters_by_gene", _2D7_GCBG_RETURN),
        ("gene_derived_metrics", _2D7_GDM_RETURN),
    ])
    async def test_row_tools_compact_row_omits_organism_name(
        self, tool_fns, mock_ctx, tool, api_return,
    ):
        """Compact rows (no organism_name from the api) do not gain a null
        organism_name on the wire (SparseRow)."""
        compact = {**api_return, "results": [
            {k: v for k, v in r.items() if k != "organism_name"}
            for r in api_return["results"]]}
        with patch(f"multiomics_explorer.api.functions.{tool}",
                   return_value=compact):
            result = await tool_fns[tool](
                mock_ctx, locus_tags=[r["locus_tag"] for r in compact["results"]])
        assert "organism_name" not in result.results[0].model_dump()


# ---------------------------------------------------------------------------
# 2d.4 — genes_by_ontology across organisms (RED).
# Spec: docs/tool-specs/2d4-genes-by-ontology-cross-organism.md. `organism`
# accepts str / list[str] / None (default); envelope gains by_organism /
# organisms_without_genes / not_found_organisms and top_terms[].organism_count;
# organism_name is None across organisms; every row carries organism_name.
# ---------------------------------------------------------------------------

import typing as _typing_2d4

from pydantic import TypeAdapter as _TypeAdapter_2d4

_2D4_MED4 = "Prochlorococcus MED4"
_2D4_EZ55 = "Alteromonas macleodii EZ55"


def _2d4_gbo_return(**over):
    base = {
        "ontology": "interpro", "organism_name": None,
        "total_matching": 3, "total_genes": 3, "total_terms": 1,
        "total_categories": 1,
        "genes_per_term_min": 1, "genes_per_term_median": 1.5,
        "genes_per_term_max": 2,
        "terms_per_gene_min": 1, "terms_per_gene_median": 1.0,
        "terms_per_gene_max": 1,
        "by_category": [{"category": "Stress", "count": 3}],
        "by_level": [{"level": 0, "n_terms": 1, "n_genes": 3, "row_count": 3}],
        "top_terms": [{"term_id": "interpro:IPR063966", "term_name": "HliA-D",
                       "count": 3, "organism_count": 2,
                       "is_informative": True}],
        "n_best_effort_terms": 0,
        "not_found": [], "wrong_ontology": [], "wrong_level": [],
        "filtered_out": [],
        "by_organism": [
            {"organism_name": _2D4_MED4, "gene_count": 2, "term_count": 1,
             "row_count": 2},
            {"organism_name": _2D4_EZ55, "gene_count": 1, "term_count": 1,
             "row_count": 1},
        ],
        "organisms_without_genes": ["Prochlorococcus MIT9313"],
        "not_found_organisms": ["nope"],
        "returned": 3, "offset": 0, "truncated": False,
        "results": [
            {"locus_tag": lt, "organism_name": org, "gene_name": None,
             "product": None, "gene_category": "Stress",
             "term_id": "interpro:IPR063966", "term_name": "HliA-D",
             "level": 0, "is_informative": True}
            for lt, org in (("PMM0001", _2D4_MED4), ("PMM0002", _2D4_MED4),
                            ("EZ55_0001", _2D4_EZ55))
        ],
    }
    base.update(over)
    return base


def _2d4_gbo_response_model(tool_fns):
    return _typing_2d4.get_type_hints(tool_fns["genes_by_ontology"])["return"]


def _2d4_list_item(model, field):
    ann = model.model_fields[field].annotation
    (item,) = _typing_2d4.get_args(ann)
    return item


def _2d4_organism_adapter(tool_fns):
    hints = _typing_2d4.get_type_hints(tool_fns["genes_by_ontology"],
                                       include_extras=True)
    return _TypeAdapter_2d4(hints["organism"])


class Test2d4GboOrganismParamWrapper:

    def test_organism_defaults_to_none(self, tool_fns):
        import inspect
        param = inspect.signature(
            tool_fns["genes_by_ontology"]).parameters["organism"]
        assert param.default is None

    @pytest.mark.parametrize("value", [
        _2D4_MED4, [_2D4_MED4, "Alteromonas"], None,
    ], ids=["str", "list", "none"])
    def test_organism_accepts_str_list_none(self, tool_fns, value):
        adapter = _2d4_organism_adapter(tool_fns)
        assert adapter.validate_python(value) == value

    def test_organism_description_names_the_list_and_all_forms(self, tool_fns):
        hints = _typing_2d4.get_type_hints(tool_fns["genes_by_ontology"],
                                           include_extras=True)
        desc = " ".join(
            getattr(m, "description", "") or ""
            for m in getattr(hints["organism"], "__metadata__", ()))
        low = desc.lower()
        assert "list" in low, desc
        assert "all organisms" in low, desc

    @pytest.mark.asyncio
    @pytest.mark.parametrize("value", [
        [_2D4_MED4, "Alteromonas"], _2D4_MED4,
    ], ids=["list", "str"])
    async def test_organism_forwarded_to_api(self, tool_fns, mock_ctx, value):
        with patch("multiomics_explorer.api.functions.genes_by_ontology",
                   return_value=_2d4_gbo_return()) as mock_api:
            await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="interpro", organism=value,
                term_ids=["interpro:IPR063966"], interpro_type="FAMILY")
        assert mock_api.call_args.kwargs["organism"] == value

    @pytest.mark.asyncio
    async def test_omitted_organism_forwards_none(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.genes_by_ontology",
                   return_value=_2d4_gbo_return()) as mock_api:
            await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="interpro",
                term_ids=["interpro:IPR063966"], interpro_type="FAMILY",
                summary=True)
        assert mock_api.call_args.kwargs["organism"] is None

    @pytest.mark.asyncio
    async def test_empty_list_value_error_is_tool_error(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.genes_by_ontology",
                   side_effect=ValueError("organism list must not be empty.")):
            with pytest.raises(ToolError, match="must not be empty"):
                await tool_fns["genes_by_ontology"](
                    mock_ctx, ontology="kegg", organism=[], level=1)

    @pytest.mark.asyncio
    async def test_size_bound_markers_forwarded_untouched(self, tool_fns, mock_ctx):
        """The api resolves the markers per scope; the wrapper must pass
        them through as markers (not plain ints)."""
        from multiomics_explorer.api import functions as _api
        with patch("multiomics_explorer.api.functions.genes_by_ontology",
                   return_value=_2d4_gbo_return()) as mock_api:
            await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="kegg", organism=[_2D4_MED4], level=1)
        kw = mock_api.call_args.kwargs
        assert _api._is_default_size(kw["min_gene_set_size"])
        assert _api._is_default_size(kw["max_gene_set_size"])


class Test2d4GboEnvelopeWrapper:

    def test_organism_name_is_optional(self, tool_fns):
        resp = _2d4_gbo_response_model(tool_fns)
        ann = resp.model_fields["organism_name"].annotation
        assert type(None) in _typing_2d4.get_args(ann), ann

    def test_by_organism_model(self, tool_fns):
        resp = _2d4_gbo_response_model(tool_fns)
        assert "by_organism" in resp.model_fields
        assert resp.model_fields["by_organism"].description
        item = _2d4_list_item(resp, "by_organism")
        assert set(item.model_fields) == {
            "organism_name", "gene_count", "term_count", "row_count"}

    @pytest.mark.parametrize("field", [
        "organisms_without_genes", "not_found_organisms"])
    def test_organism_list_fields(self, tool_fns, field):
        resp = _2d4_gbo_response_model(tool_fns)
        assert field in resp.model_fields
        f = resp.model_fields[field]
        assert f.description
        assert f.annotation == list[str]

    def test_top_terms_carry_organism_count(self, tool_fns):
        resp = _2d4_gbo_response_model(tool_fns)
        item = _2d4_list_item(resp, "top_terms")
        assert "organism_count" in item.model_fields
        assert item.model_fields["organism_count"].description

    def test_row_model_has_organism_name(self, tool_fns):
        resp = _2d4_gbo_response_model(tool_fns)
        row = _2d4_list_item(resp, "results")
        assert "organism_name" in row.model_fields
        assert row.model_fields["organism_name"].description
        names = list(row.model_fields)
        assert names.index("organism_name") == names.index("locus_tag") + 1

    @pytest.mark.asyncio
    async def test_cross_organism_envelope_forwarded(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.genes_by_ontology",
                   return_value=_2d4_gbo_return()):
            result = await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="interpro", organism=[_2D4_MED4, "EZ55"],
                term_ids=["interpro:IPR063966"], interpro_type="FAMILY")
        assert result.organism_name is None
        assert [(b.organism_name, b.gene_count, b.term_count, b.row_count)
                for b in result.by_organism] == [
            (_2D4_MED4, 2, 1, 2), (_2D4_EZ55, 1, 1, 1)]
        assert result.organisms_without_genes == ["Prochlorococcus MIT9313"]
        assert result.not_found_organisms == ["nope"]
        assert result.top_terms[0].organism_count == 2
        assert [r.organism_name for r in result.results] == [
            _2D4_MED4, _2D4_MED4, _2D4_EZ55]
        dumped = result.model_dump()
        assert dumped["results"][2]["organism_name"] == _2D4_EZ55

    @pytest.mark.asyncio
    async def test_single_organism_envelope_still_validates(
            self, tool_fns, mock_ctx):
        single = _2d4_gbo_return(
            organism_name=_2D4_MED4,
            by_organism=[{"organism_name": _2D4_MED4, "gene_count": 2,
                          "term_count": 1, "row_count": 2}],
            organisms_without_genes=[], not_found_organisms=[])
        with patch("multiomics_explorer.api.functions.genes_by_ontology",
                   return_value=single):
            result = await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="interpro", organism=_2D4_MED4,
                term_ids=["interpro:IPR063966"], interpro_type="FAMILY")
        assert result.organism_name == _2D4_MED4
        assert result.not_found_organisms == []

    def test_docstring_drops_one_organism(self, tool_fns):
        doc = tool_fns["genes_by_ontology"].__doc__ or ""
        assert "ONE organism" not in doc


# ===========================================================================
# kegg_module ontology + `module_type` facet + kegg_release
# (docs/tool-specs/kegg-module-ontology.md §4)
# ===========================================================================

import inspect as _inspect_km  # noqa: E402
import re as _re_km  # noqa: E402

_KM_FACET_TOOLS = [
    "search_ontology", "genes_by_ontology", "gene_ontology_terms",
    "ontology_landscape", "pathway_enrichment", "cluster_enrichment",
]
_KM_ONTOLOGY_TOOLS = _KM_FACET_TOOLS


def _km_model_section(class_name):
    """Source of a row model nested in register_tools, up to the next class."""
    from multiomics_explorer.mcp_server.tools import register_tools
    src = _inspect_km.getsource(register_tools)
    m = _re_km.search(rf"class {class_name}\((BaseModel|SparseRow)\):", src)
    assert m, class_name
    nxt = _re_km.search(r"\n\s+class \w+\(", src[m.end():])
    end = m.end() + nxt.start() if nxt else len(src)
    return src[m.start():end]


class TestModuleTypeParamOnWrappers:
    @pytest.mark.parametrize("tool_name", _KM_FACET_TOOLS)
    def test_param_present_and_defaults_to_none(self, tool_fns, tool_name):
        sig = _inspect_km.signature(tool_fns[tool_name])
        assert "module_type" in sig.parameters, tool_name
        assert sig.parameters["module_type"].default is None, tool_name

    @pytest.mark.parametrize("tool_name", _KM_FACET_TOOLS)
    def test_literal_is_pathway_or_signature(self, tool_fns, tool_name):
        hint = _hint_str(tool_fns, tool_name, "module_type")
        assert "Literal[" in hint, hint
        literal_part = hint[hint.index("Literal["):]
        options = set(_re_km.findall(r"'([a-z_]+)'", literal_part))
        assert options == {"pathway", "signature"}, options

    @pytest.mark.parametrize("tool_name", _KM_FACET_TOOLS)
    def test_field_description_present_and_short(self, tool_fns, tool_name):
        descs = [d for d in _field_descriptions(tool_fns, tool_name, "module_type")
                 if d]
        assert descs, f"{tool_name}.module_type has no Field description"
        for desc in descs:
            assert len(desc) <= 250, (tool_name, len(desc))
            assert "kegg_module" in desc, desc

    def test_ontology_term_details_has_no_module_type_param(self, tool_fns):
        sig = _inspect_km.signature(tool_fns["ontology_term_details"])
        assert "module_type" not in sig.parameters


class TestKeggModuleOntologyKey:
    def test_ontology_key_literal_includes_kegg_module(self):
        from multiomics_explorer.mcp_server.params import OntologyKey
        assert "kegg_module" in typing_get_args_flat(OntologyKey)

    def test_ontology_key_literal_has_18_keys(self):
        from multiomics_explorer.mcp_server.params import OntologyKey
        assert len(typing_get_args_flat(OntologyKey)) == 18

    @pytest.mark.parametrize("tool_name", _KM_ONTOLOGY_TOOLS)
    def test_ontology_param_accepts_kegg_module(self, tool_fns, tool_name):
        assert "'kegg_module'" in _hint_str(tool_fns, tool_name, "ontology")

    @pytest.mark.parametrize("tool_name", _KM_ONTOLOGY_TOOLS)
    def test_ontology_description_does_not_say_17(self, tool_fns, tool_name):
        for desc in _field_descriptions(tool_fns, tool_name, "ontology"):
            if desc:
                assert "17" not in desc, (tool_name, desc)


def typing_get_args_flat(tp):
    import typing
    out = []
    for a in typing.get_args(tp):
        if typing.get_origin(a) is typing.Literal:
            out.extend(typing.get_args(a))
        else:
            out.append(a)
    return out


class TestModuleTypeForwarding:
    @pytest.mark.asyncio
    async def test_genes_by_ontology_forwards_module_type(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.genes_by_ontology",
                   return_value=_2d4_gbo_return(ontology="kegg_module")) as m:
            await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="kegg_module", organism=_2D4_MED4,
                level=3, module_type="signature")
        assert m.call_args.kwargs["module_type"] == "signature"

    @pytest.mark.asyncio
    async def test_genes_by_ontology_row_keeps_module_type(self, tool_fns, mock_ctx):
        rows = [{"locus_tag": "SYNW2464", "organism_name": "Synechococcus WH8102",
                 "gene_name": None, "product": None, "gene_category": "N",
                 "term_id": "kegg.module:M00531", "term_name": "nitrate",
                 "level": 3, "is_informative": True, "evidence": "signature",
                 "module_type": "pathway"}]
        with patch("multiomics_explorer.api.functions.genes_by_ontology",
                   return_value=_2d4_gbo_return(
                       ontology="kegg_module", results=rows, returned=1,
                       total_matching=1)):
            resp = await tool_fns["genes_by_ontology"](
                mock_ctx, ontology="kegg_module",
                term_ids=["kegg.module:M00531"])
        dumped = resp.model_dump() if hasattr(resp, "model_dump") else resp
        assert dumped["results"][0]["module_type"] == "pathway"

    @pytest.mark.asyncio
    async def test_search_ontology_forwards_module_type(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_ontology",
            side_effect=RuntimeError("stop"),
        ) as m:
            with pytest.raises(Exception):
                await tool_fns["search_ontology"](
                    mock_ctx, search_text="nitrate", ontology="kegg_module",
                    module_type="pathway")
        assert m.call_args.kwargs["module_type"] == "pathway"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("tool_name,kwargs", [
        ("gene_ontology_terms", dict(locus_tags=["SYNW2464"],
                                     ontology="kegg_module")),
        ("ontology_landscape", dict(organism="MED4", ontology="kegg_module")),
        ("pathway_enrichment", dict(organism="MED4", experiment_ids=["E1"],
                                    ontology="kegg_module", level=3)),
        ("cluster_enrichment", dict(analysis_id="A1", organism="MED4",
                                    ontology="kegg_module", level=3)),
    ])
    async def test_other_tools_forward_module_type(
            self, tool_fns, mock_ctx, tool_name, kwargs):
        with patch(f"multiomics_explorer.api.functions.{tool_name}",
                   side_effect=RuntimeError("stop")) as m:
            with pytest.raises(Exception):
                await tool_fns[tool_name](
                    mock_ctx, module_type="signature", **kwargs)
        assert m.call_args.kwargs["module_type"] == "signature"

    @pytest.mark.asyncio
    async def test_module_type_value_error_becomes_tool_error(
            self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.genes_by_ontology",
            side_effect=ValueError(
                "module_type filter is only valid for ontology='kegg_module'"),
        ):
            with pytest.raises(ToolError, match="module_type"):
                await tool_fns["genes_by_ontology"](
                    mock_ctx, ontology="kegg", organism="MED4", level=1,
                    module_type="pathway")


class TestModuleTypeOnRowModels:
    """Sparse `module_type` on every row model that carries interpro_type
    today, plus the enrichment rows (spec: kegg_module rows carry it)."""

    @pytest.mark.parametrize("class_name", [
        "SearchOntologyResult", "OntologyTermDetailsRow",
        "GenesByOntologyResult", "OntologyTermRow", "OntologyLandscapeRow",
    ])
    def test_nested_row_models_declare_module_type(self, class_name):
        assert "module_type:" in _km_model_section(class_name)

    @pytest.mark.parametrize("class_name", [
        "PathwayEnrichmentResult", "ClusterEnrichmentResult",
    ])
    def test_enrichment_rows_accept_sparse_module_type(self, class_name):
        import multiomics_explorer.mcp_server.tools as tools_mod
        model = getattr(tools_mod, class_name)
        assert "module_type" in model.model_fields
        assert model.model_fields["module_type"].default is None

    @pytest.mark.parametrize("class_name", [
        "PathwayEnrichmentResponse", "ClusterEnrichmentResponse",
    ])
    def test_enrichment_envelope_echoes_module_type(self, class_name):
        import multiomics_explorer.mcp_server.tools as tools_mod
        model = getattr(tools_mod, class_name)
        assert "module_type" in model.model_fields
        assert model.model_fields["module_type"].default is None

    @pytest.mark.parametrize("field", [
        "module_type", "module_id", "step_count", "definition",
        "complete_organism_count",
    ])
    def test_term_details_row_accepts_module_props(self, field):
        section = _km_model_section("OntologyTermDetailsRow")
        assert f"{field}:" in section

    def test_complete_organism_count_description_contrasts_organism_count(self):
        section = _km_model_section("OntologyTermDetailsRow")
        start = section.index("complete_organism_count:")
        chunk = section[start:start + 600]
        assert "complete" in chunk.lower()
        assert "organism_count" in chunk[len("complete_organism_count:"):]


class TestKgReleaseInfoKeggRelease:
    def _ok_report(self):
        return TestKGReleaseInfoTool()._ok_report()

    def test_kg_identity_carries_kegg_release(self):
        from multiomics_explorer.mcp_server.tools import KGReleaseInfoResponse
        report = self._ok_report()
        report["kg"]["kegg_release"] = "pathway 2026-11-18, module 2026-11-09"
        response = KGReleaseInfoResponse(**report)
        assert response.kg.kegg_release == "pathway 2026-11-18, module 2026-11-09"

    def test_kegg_release_defaults_none(self):
        from multiomics_explorer.mcp_server.tools import KGReleaseInfoResponse
        response = KGReleaseInfoResponse(**self._ok_report())
        assert response.kg.kegg_release is None

    def test_kegg_release_field_description(self):
        from multiomics_explorer.mcp_server.tools import KGIdentity
        field = KGIdentity.model_fields["kegg_release"]
        assert field.description
        assert len(field.description) <= 250


# ===========================================================================
# kegg_module_completeness + module rollups (Build B)
# (docs/tool-specs/kegg-module-completeness.md)
# ===========================================================================

import typing as _typing_kmc  # noqa: E402

_KMC_TOOL = "kegg_module_completeness"
_KMC_BANDS = ["complete", "one_step_missing", "two_steps_missing", "partial"]
_KMC_MED4 = "Prochlorococcus MED4"
_KMC_MIT9313 = "Prochlorococcus MIT9313"
_KMC_WH8102 = "Synechococcus WH8102"
_KMC_ENERGY = "kegg.module:pathway_modules.energy_metabolism"


def _kmc_resp_model(tool_fns, name):
    return _typing_kmc.get_type_hints(tool_fns[name])["return"]


def _kmc_list_item_model(model, field):
    return _typing_kmc.get_args(model.model_fields[field].annotation)[0]


def _kmc_api_return(**over):
    out = {
        "total_entries": 26004, "total_matching": 2, "returned": 2,
        "truncated": False, "offset": 0, "organism_name": None,
        "organisms_in_scope": 3, "modules_in_scope": 1,
        "by_status": [{"status": "complete", "count": 1},
                      {"status": "one_step_missing", "count": 1},
                      {"status": "two_steps_missing", "count": 0},
                      {"status": "partial", "count": 0}],
        "no_edge_count": 1,
        "by_class": [{"class_id": _KMC_ENERGY,
                      "class_name": "Energy metabolism", "module_count": 1,
                      "complete": 1, "one_step_missing": 1,
                      "two_steps_missing": 0, "partial": 0, "no_edge": 1}],
        "top_organisms": [
            {"organism_name": _KMC_WH8102, "complete": 1,
             "one_step_missing": 0, "two_steps_missing": 0, "partial": 0,
             "no_edge": 0},
            {"organism_name": _KMC_MED4, "complete": 0,
             "one_step_missing": 0, "two_steps_missing": 0, "partial": 0,
             "no_edge": 1},
            {"organism_name": _KMC_MIT9313, "complete": 0,
             "one_step_missing": 1, "two_steps_missing": 0, "partial": 0,
             "no_edge": 0}],
        "top_modules": [
            {"module_id": "kegg.module:M00531",
             "module_name": "Assimilatory nitrate reduction, nitrate => ammonia",
             "module_type": "pathway", "complete": 1, "one_step_missing": 1,
             "two_steps_missing": 0, "partial": 0, "no_edge": 1,
             "organisms_without_edge": [_KMC_MED4]}],
        "not_found_modules": [], "not_matched_modules": [],
        "not_found_organisms": [], "warnings": [],
        "results": [
            {"organism_name": _KMC_WH8102, "module_id": "kegg.module:M00531",
             "module_name": "Assimilatory nitrate reduction, nitrate => ammonia",
             "module_type": "pathway", "module_class": "Energy metabolism",
             "status": "complete", "steps_total": 2, "steps_present": 2,
             "steps_present_via_ec": 0, "missing_step_indices": [],
             "missing_kos": []},
            {"organism_name": _KMC_MIT9313,
             "module_id": "kegg.module:M00531",
             "module_name": "Assimilatory nitrate reduction, nitrate => ammonia",
             "module_type": "pathway", "module_class": "Energy metabolism",
             "status": "one_step_missing", "steps_total": 2,
             "steps_present": 1, "steps_present_via_ec": 0,
             "missing_step_indices": [1],
             "missing_kos": ["K00367", "K00372", "K10534"]},
        ],
    }
    out.update(over)
    return out


async def _kmc_call(tool_fns, mock_ctx, api_return=None, **kwargs):
    with patch("multiomics_explorer.api.functions.kegg_module_completeness",
               return_value=api_return or _kmc_api_return()) as m:
        resp = await tool_fns[_KMC_TOOL](mock_ctx, **kwargs)
    return resp, m


class TestKeggModuleCompletenessWrapper:
    def test_registered(self, tool_fns):
        assert _KMC_TOOL in tool_fns
        assert _KMC_TOOL in EXPECTED_TOOLS

    @pytest.mark.parametrize("param,default", [
        ("organism", None), ("module_ids", None), ("status", None),
        ("module_type", "pathway"), ("summary", False), ("verbose", False),
        ("limit", 50), ("offset", 0),
    ])
    def test_signature_defaults(self, tool_fns, param, default):
        sig = _inspect3b.signature(tool_fns[_KMC_TOOL])
        assert sig.parameters[param].default == default

    def test_organism_accepts_str_list_or_none(self, tool_fns):
        hint = _hint_str(tool_fns, _KMC_TOOL, "organism")
        assert "str" in hint and "list" in hint and "None" in hint

    def test_status_is_a_list_of_the_four_bands(self, tool_fns):
        hint = _hint_str(tool_fns, _KMC_TOOL, "status")
        assert "list" in hint
        literal_part = hint[hint.index("Literal["):]
        assert set(_re_km.findall(r"'([a-z_]+)'", literal_part)) == set(
            _KMC_BANDS)

    def test_module_type_literal(self, tool_fns):
        hint = _hint_str(tool_fns, _KMC_TOOL, "module_type")
        literal_part = hint[hint.index("Literal["):]
        assert set(_re_km.findall(r"'([a-z_]+)'", literal_part)) == {
            "pathway", "signature"}
        assert "None" in hint

    @pytest.mark.parametrize("param", [
        "organism", "module_ids", "status", "module_type", "summary",
        "verbose", "limit", "offset"])
    def test_field_descriptions_present_and_short(self, tool_fns, param):
        descs = [d for d in _field_descriptions(tool_fns, _KMC_TOOL, param)
                 if d]
        assert descs, f"{param} has no Field description"
        for d in descs:
            assert len(d) <= 250, (param, len(d))

    @pytest.mark.parametrize("needle", [
        "genes_by_ontology", "missing_kos", "docs://tools/kegg_module_completeness"])
    def test_docstring_routes(self, tool_fns, needle):
        doc = _inspect3b.getdoc(tool_fns[_KMC_TOOL]) or ""
        assert needle in doc

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        _resp, m = await _kmc_call(
            tool_fns, mock_ctx, organism=["MED4", "WH8102"],
            module_ids=["M00531"], status=["complete", "partial"],
            module_type=None, summary=False, verbose=True, limit=7, offset=3)
        kw = m.call_args.kwargs
        assert kw["organism"] == ["MED4", "WH8102"]
        assert kw["module_ids"] == ["M00531"]
        assert kw["status"] == ["complete", "partial"]
        assert kw["module_type"] is None
        assert kw["verbose"] is True
        assert kw["limit"] == 7
        assert kw["offset"] == 3
        assert "conn" in kw

    @pytest.mark.asyncio
    async def test_default_module_type_forwarded(self, tool_fns, mock_ctx):
        _resp, m = await _kmc_call(tool_fns, mock_ctx, organism=_KMC_MED4)
        assert m.call_args.kwargs["module_type"] == "pathway"
        assert m.call_args.kwargs["organism"] == _KMC_MED4

    @pytest.mark.asyncio
    async def test_summary_forwarded(self, tool_fns, mock_ctx):
        _resp, m = await _kmc_call(
            tool_fns, mock_ctx, summary=True,
            api_return=_kmc_api_return(results=[], returned=0,
                                       truncated=True))
        kw = m.call_args.kwargs
        assert kw.get("summary") is True or kw.get("limit") == 0

    @pytest.mark.asyncio
    async def test_envelope_converted(self, tool_fns, mock_ctx):
        resp, _m = await _kmc_call(tool_fns, mock_ctx,
                                   module_ids=["kegg.module:M00531"])
        assert resp.total_entries == 26004
        assert resp.total_matching == 2
        assert resp.returned == 2
        assert resp.truncated is False
        assert resp.offset == 0
        assert resp.organism_name is None
        assert resp.organisms_in_scope == 3
        assert resp.modules_in_scope == 1
        assert [(e.status, e.count) for e in resp.by_status] == [
            ("complete", 1), ("one_step_missing", 1),
            ("two_steps_missing", 0), ("partial", 0)]
        assert resp.no_edge_count == 1
        assert resp.by_class[0].class_id == _KMC_ENERGY
        assert resp.by_class[0].module_count == 1
        assert resp.by_class[0].no_edge == 1
        assert resp.top_organisms[0].organism_name == _KMC_WH8102
        assert resp.top_organisms[1].no_edge == 1
        assert resp.top_modules[0].organisms_without_edge == [_KMC_MED4]
        assert resp.not_found_modules == []
        assert resp.not_matched_modules == []
        assert resp.not_found_organisms == []
        assert resp.warnings == []
        assert resp.results[1].missing_kos == ["K00367", "K00372", "K10534"]

    @pytest.mark.asyncio
    async def test_organisms_without_edge_absent_on_the_wire(self, tool_fns, mock_ctx):
        ret = _kmc_api_return()
        ret["top_modules"] = [dict(ret["top_modules"][0])]
        ret["top_modules"][0].pop("organisms_without_edge")
        ret["modules_in_scope"] = 4
        resp, _m = await _kmc_call(tool_fns, mock_ctx, api_return=ret)
        dumped = resp.model_dump()
        assert "organisms_without_edge" not in dumped["top_modules"][0]

    @pytest.mark.asyncio
    async def test_compact_row_has_no_verbose_keys_on_the_wire(self, tool_fns, mock_ctx):
        resp, _m = await _kmc_call(tool_fns, mock_ctx)
        row = resp.model_dump()["results"][0]
        for key in ("module_subclass", "definition",
                    "missing_step_definitions", "ec_filled_step_indices",
                    "ec_genes"):
            assert key not in row, key
        assert row["missing_step_indices"] == []

    @pytest.mark.asyncio
    async def test_verbose_row_fields(self, tool_fns, mock_ctx):
        ret = _kmc_api_return()
        ret["results"] = [dict(ret["results"][1], **{
            "module_subclass": "Nitrogen metabolism",
            "definition": "(K00367,K10534,K00372+K00360) (K00366,K17877)",
            "missing_step_definitions": ["(K00367,K10534,K00372+K00360)"],
            "ec_filled_step_indices": [], "ec_genes": [],
        })]
        ret["returned"] = 1
        resp, _m = await _kmc_call(tool_fns, mock_ctx, api_return=ret,
                                   verbose=True)
        row = resp.model_dump()["results"][0]
        assert row["module_subclass"] == "Nitrogen metabolism"
        assert row["missing_step_definitions"] == [
            "(K00367,K10534,K00372+K00360)"]
        assert row["ec_filled_step_indices"] == []
        assert row["ec_genes"] == []

    @pytest.mark.asyncio
    async def test_value_error_becomes_tool_error(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.kegg_module_completeness",
                   side_effect=ValueError("module_ids must not be empty")):
            with pytest.raises(ToolError, match="module_ids"):
                await tool_fns[_KMC_TOOL](mock_ctx, module_ids=[])

    @pytest.mark.asyncio
    async def test_unexpected_error_becomes_tool_error(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.kegg_module_completeness",
                   side_effect=RuntimeError("boom")):
            with pytest.raises(ToolError):
                await tool_fns[_KMC_TOOL](mock_ctx)

    @pytest.mark.asyncio
    async def test_empty_envelope_is_not_an_error(self, tool_fns, mock_ctx):
        ret = _kmc_api_return(
            total_matching=0, returned=0, organisms_in_scope=0,
            modules_in_scope=0, no_edge_count=0, by_class=[],
            top_organisms=[], top_modules=[], results=[],
            by_status=[{"status": b, "count": 0} for b in _KMC_BANDS],
            not_found_organisms=["nope"])
        resp, _m = await _kmc_call(tool_fns, mock_ctx, organism=["nope"],
                                   api_return=ret)
        assert resp.results == []
        assert resp.not_found_organisms == ["nope"]


class TestKeggModuleCompletenessResponseModel:
    _ENVELOPE = [
        "total_entries", "total_matching", "returned", "truncated", "offset",
        "organism_name", "organisms_in_scope", "modules_in_scope",
        "by_status", "no_edge_count", "by_class", "top_organisms",
        "top_modules", "not_found_modules", "not_matched_modules",
        "not_found_organisms", "warnings", "results",
    ]

    def test_envelope_fields(self, tool_fns):
        model = _kmc_resp_model(tool_fns, _KMC_TOOL)
        assert set(model.model_fields) == set(self._ENVELOPE)

    @pytest.mark.parametrize("field", [
        "organism_name", "module_id", "module_name", "module_type",
        "module_class", "status", "steps_total", "steps_present",
        "steps_present_via_ec", "missing_step_indices", "missing_kos",
        "module_subclass", "definition", "missing_step_definitions",
        "ec_filled_step_indices", "ec_genes"])
    def test_row_fields(self, tool_fns, field):
        row = _kmc_list_item_model(_kmc_resp_model(tool_fns, _KMC_TOOL),
                                   "results")
        assert field in row.model_fields
        assert row.model_fields[field].description

    def test_row_model_is_sparse(self, tool_fns):
        row = _kmc_list_item_model(_kmc_resp_model(tool_fns, _KMC_TOOL),
                                   "results")
        assert issubclass(row, _SparseRow3b)

    def test_missing_kos_description_names_the_prefix_for_chaining(self, tool_fns):
        row = _kmc_list_item_model(_kmc_resp_model(tool_fns, _KMC_TOOL),
                                   "results")
        assert "kegg.orthology:" in row.model_fields["missing_kos"].description

    def test_status_description_says_complete_is_not_shown_to_run(self, tool_fns):
        row = _kmc_list_item_model(_kmc_resp_model(tool_fns, _KMC_TOOL),
                                   "results")
        desc = row.model_fields["status"].description.lower()
        assert "complete" in desc

    @pytest.mark.parametrize("field,keys", [
        ("by_status", {"status", "count"}),
        ("by_class", {"class_id", "class_name", "module_count", "complete",
                      "one_step_missing", "two_steps_missing", "partial",
                      "no_edge"}),
        ("top_organisms", {"organism_name", "complete", "one_step_missing",
                           "two_steps_missing", "partial", "no_edge"}),
        ("top_modules", {"module_id", "module_name", "module_type",
                         "complete", "one_step_missing", "two_steps_missing",
                         "partial", "no_edge", "organisms_without_edge"}),
    ])
    def test_rollup_entry_fields(self, tool_fns, field, keys):
        entry = _kmc_list_item_model(_kmc_resp_model(tool_fns, _KMC_TOOL),
                                     field)
        assert set(entry.model_fields) == keys

    @pytest.mark.parametrize("field", ["top_organisms", "top_modules"])
    def test_top_descriptions_say_capped(self, tool_fns, field):
        model = _kmc_resp_model(tool_fns, _KMC_TOOL)
        assert "20" in (model.model_fields[field].description or "")


# --- extensions ------------------------------------------------------------


class TestListOrganismsCompletePathwayModuleCountWrapper:
    def test_field_on_row_model(self, tool_fns):
        row = _kmc_list_item_model(_kmc_resp_model(tool_fns, "list_organisms"),
                                   "results")
        field = row.model_fields["complete_pathway_module_count"]
        assert field.description
        assert "kegg_module_completeness" in field.description

    @pytest.mark.asyncio
    async def test_value_passes_through(self, tool_fns, mock_ctx):
        ret = {
            "total_entries": 1, "total_matching": 1, "by_cluster_type": [],
            "by_organism_type": [], "by_value_kind": [], "by_metric_type": [],
            "by_compartment": [], "top_metabolic_capability": [],
            "by_measurement_capability": {"has_metabolomics": 0,
                                          "no_metabolomics": 1},
            "top_annotation_capability": [], "returned": 1, "offset": 0,
            "truncated": False, "not_found": [], "warnings": [],
            "results": [{"organism_name": _KMC_MED4,
                         "organism_type": "genome_strain",
                         "gene_count": 1976, "publication_count": 0,
                         "experiment_count": 0,
                         "complete_pathway_module_count": 51}],
        }
        with patch("multiomics_explorer.api.functions.list_organisms",
                   return_value=ret):
            resp = await tool_fns["list_organisms"](mock_ctx)
        assert resp.model_dump()["results"][0][
            "complete_pathway_module_count"] == 51


class TestOntologyTermDetailsOrganismModuleStatusWrapper:
    @pytest.mark.parametrize("field", [
        "organism_module_status", "organism_steps_present"])
    def test_row_model_fields(self, tool_fns, field):
        row = _row_model(tool_fns, "ontology_term_details")
        assert field in row.model_fields
        assert row.model_fields[field].description

    def test_status_description_says_null_means_no_edge(self, tool_fns):
        row = _row_model(tool_fns, "ontology_term_details")
        desc = row.model_fields["organism_module_status"].description.lower()
        assert "null" in desc or "none" in desc

    def _ret(self, status, steps):
        return {
            "total_matching": 1, "returned": 1, "offset": 0,
            "truncated": False, "not_found": [],
            "by_ontology": [{"ontology": "kegg_module", "count": 1}],
            "links_out_total": 0, "by_link_kind": [], "warnings": [],
            "results": [{
                "term_id": "kegg.module:M00531", "ontology": "kegg_module",
                "label": "KeggModule",
                "name": "Assimilatory nitrate reduction, nitrate => ammonia",
                "description": None, "level": 3, "level_kind": "kegg_module",
                "is_informative": True, "gene_count": 180,
                "organism_count": 120, "organism_gene_count": 0,
                "organism_module_status": status,
                "organism_steps_present": steps,
                "parents": [], "children": [], "children_total": 0,
                "children_truncated": False, "links_out": [],
            }],
        }

    @pytest.mark.asyncio
    async def test_null_status_kept_on_the_wire(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.ontology_term_details",
                   return_value=self._ret(None, None)):
            resp = await tool_fns["ontology_term_details"](
                mock_ctx, term_ids=["kegg.module:M00531"],
                organism=_KMC_MED4)
        row = resp.model_dump()["results"][0]
        assert "organism_module_status" in row
        assert row["organism_module_status"] is None
        assert "organism_steps_present" in row
        assert row["organism_steps_present"] is None

    @pytest.mark.asyncio
    async def test_status_on_the_wire(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.ontology_term_details",
                   return_value=self._ret("complete", 2)):
            resp = await tool_fns["ontology_term_details"](
                mock_ctx, term_ids=["kegg.module:M00531"],
                organism=_KMC_WH8102)
        row = resp.model_dump()["results"][0]
        assert row["organism_module_status"] == "complete"
        assert row["organism_steps_present"] == 2


class TestListFilterValuesKeggModuleTypesWrapper:
    @pytest.mark.parametrize("value", ["kegg_module_status", "module_type"])
    def test_filter_type_literal_includes(self, tool_fns, value):
        hint = _hint_str(tool_fns, "list_filter_values", "filter_type")
        assert f"'{value}'" in hint


class TestOrganismGenelessMessageWrapper28:
    """Backlog 2.8: the gene-less organism message reaches the caller
    verbatim through single-organism wrappers (no signature change)."""

    _MSG = (
        "'Escherichia coli' is in the KG as a taxon without genes (a "
        "coculture partner or treatment taxon); it cannot be the organism "
        "here. Use list_organisms to see organisms with genes."
    )

    @pytest.mark.asyncio
    @pytest.mark.parametrize("tool,kwargs", [
        ("differential_expression_by_gene", {"organism": "Escherichia coli"}),
        ("genes_by_ontology", {"ontology": "go_bp", "level": 1,
                               "organism": "Escherichia coli"}),
    ])
    async def test_geneless_message_passthrough(self, tool_fns, mock_ctx,
                                                tool, kwargs):
        with patch(f"multiomics_explorer.api.functions.{tool}",
                   side_effect=ValueError(self._MSG)):
            with pytest.raises(ToolError, match="taxon without genes"):
                await tool_fns[tool](mock_ctx, **kwargs)


# ===========================================================================
# de_table_qc + DE table quality surface (RED)
# docs/tool-specs/de-table-quality-surface.md
# ===========================================================================

import inspect as _inspect_qc  # noqa: E402
import typing as _typing_qc  # noqa: E402

_QCW_TOOL = "de_table_qc"
_QCW_E_RNA = "10.1038/ismej.2016.70_coculture_alteromonas_hot1a3_med4_rnaseq"
_QCW_E_MICRO = "10.1038/nature06130_viral_phage_infected_med4_microarray"
_QCW_CAVEATS = ["fold_change_inflated_at_low_counts",
                "conditions_not_normalized_to_each_other",
                "comparison_direction_unclear"]
_QCW_COMPACT = [
    "experiment_id", "experiment_name", "publication_doi", "omics_type",
    "table_scope", "treatment_type", "timepoint", "timepoint_order",
    "timepoint_hours", "data_caveats", "fold_change_provenance",
    "fold_change_type", "data_caveats_reviewed_on", "reported_gene_count",
    "negative_fraction", "median_log2fc", "max_abs_log2fc",
    "large_fc_not_significant_count", "extreme_fc_count", "low_signal_count",
    "absent_gene_means", "targets_total", "targets_reported",
    "targets_low_signal", "paralog_identical_groups",
    "absent_genes_with_reported_paralog", "targets_duplicated_with_paralog",
    "missing_targets_with_reported_paralog",
]
_QCW_VERBOSE = [
    "data_notes", "table_scope_detail", "low_signal_basis", "missing_targets",
    "target_paralog_flags", "paralog_identical_group_members",
    "paralog_identical_group_members_truncated",
]
_QCW_BY_TARGET = [
    "locus_tag", "tables_in_scope", "tables_reported", "tables_low_signal",
    "tables_duplicated_with_paralog", "tables_missing_with_reported_paralog",
]
_QCW_ENVELOPE = [
    "organism_name", "total_matching", "experiment_count", "targets_found",
    "by_data_caveat", "by_fold_change_provenance", "by_table_scope",
    "by_omics_type", "by_absent_gene_means", "unreviewed_experiment_count",
    "caveat_descriptions", "by_target", "targets_never_reported", "not_found",
    "not_matched", "not_found_experiments", "not_matched_experiments",
    "warnings", "returned", "truncated", "offset", "results",
]


def _qcw_row(exp_id=_QCW_E_RNA, tpo=1, **over):
    row = {
        "experiment_id": exp_id, "experiment_name": "Aharonovich 2016 MED4",
        "publication_doi": "10.1038/ismej.2016.70", "omics_type": "RNASEQ",
        "table_scope": "all_detected_genes", "treatment_type": ["coculture"],
        "timepoint": None, "timepoint_order": tpo, "timepoint_hours": None,
        "data_caveats": list(_QCW_CAVEATS), "fold_change_provenance": [],
        "fold_change_type": "log2", "data_caveats_reviewed_on": "2026-11-19",
        "reported_gene_count": 1700, "negative_fraction": 0.82,
        "median_log2fc": -1.1, "max_abs_log2fc": 15.4,
        "large_fc_not_significant_count": 291, "extreme_fc_count": 265,
        "low_signal_count": None, "absent_gene_means": "not_detected",
        "targets_total": 6, "targets_reported": 5, "targets_low_signal": None,
        "paralog_identical_groups": 0,
        "absent_genes_with_reported_paralog": 12,
        "targets_duplicated_with_paralog": 0,
        "missing_targets_with_reported_paralog": 1,
    }
    row.update(over)
    return row


def _qcw_api_return(**over):
    out = {
        "organism_name": "Prochlorococcus MED4", "total_matching": 2,
        "experiment_count": 2, "targets_found": 6,
        "by_data_caveat": [{"data_caveat": c, "count": 1} for c in _QCW_CAVEATS],
        "by_fold_change_provenance": [
            {"fold_change_provenance": "computed_by_kg", "count": 1}],
        "by_table_scope": [{"table_scope": "all_detected_genes", "count": 1},
                           {"table_scope": "significant_only", "count": 1}],
        "by_omics_type": [{"omics_type": "RNASEQ", "count": 1},
                          {"omics_type": "MICROARRAY", "count": 1}],
        "by_absent_gene_means": [
            {"absent_gene_means": "not_detected", "count": 1},
            {"absent_gene_means": "not_significant_or_not_on_array", "count": 1}],
        "unreviewed_experiment_count": 0,
        "caveat_descriptions": {c: f"{c} text" for c in _QCW_CAVEATS},
        "by_target": [
            {"locus_tag": "PMM0958", "tables_in_scope": 2, "tables_reported": 0,
             "tables_low_signal": None, "tables_duplicated_with_paralog": 0,
             "tables_missing_with_reported_paralog": 0},
            {"locus_tag": "PMM0815", "tables_in_scope": 2, "tables_reported": 2,
             "tables_low_signal": None, "tables_duplicated_with_paralog": 1,
             "tables_missing_with_reported_paralog": 0},
        ],
        "targets_never_reported": ["PMM0958"],
        "not_found": ["NOPE_1"], "not_matched": [],
        "not_found_experiments": [], "not_matched_experiments": [],
        "warnings": ["1 experiment(s) in these results carry data caveats: ..."],
        "returned": 2, "truncated": False, "offset": 0,
        "results": [
            _qcw_row(),
            _qcw_row(_QCW_E_MICRO, 1, omics_type="MICROARRAY",
                     table_scope="significant_only", data_caveats=[],
                     fold_change_provenance=["computed_by_kg"],
                     absent_gene_means="not_significant_or_not_on_array",
                     absent_genes_with_reported_paralog=None,
                     paralog_identical_groups=4,
                     targets_duplicated_with_paralog=2),
        ],
    }
    out.update(over)
    return out


def _qcw_resp_model(tool_fns, name=_QCW_TOOL):
    return _typing_qc.get_type_hints(tool_fns[name])["return"]


def _qcw_item_model(model, field):
    return _typing_qc.get_args(model.model_fields[field].annotation)[0]


async def _qcw_call(tool_fns, mock_ctx, api_return=None, **kwargs):
    kwargs.setdefault("locus_tags", ["PMM0815", "PMM0958", "NOPE_1"])
    with patch("multiomics_explorer.api.functions.de_table_qc",
               return_value=api_return or _qcw_api_return()) as m:
        resp = await tool_fns[_QCW_TOOL](mock_ctx, **kwargs)
    return resp, m


class TestDeTableQcWrapper:
    def test_registered(self, tool_fns):
        assert _QCW_TOOL in tool_fns
        assert _QCW_TOOL in EXPECTED_TOOLS

    @pytest.mark.parametrize("param,default", [
        ("organism", None), ("experiment_ids", None), ("treatment_type", None),
        ("background_factors", None), ("omics_type", None),
        ("table_scope", None), ("publication_dois", None),
        ("summary", False), ("verbose", False), ("limit", 50), ("offset", 0),
    ])
    def test_signature_defaults(self, tool_fns, param, default):
        sig = _inspect_qc.signature(tool_fns[_QCW_TOOL])
        assert sig.parameters[param].default == default

    def test_locus_tags_required(self, tool_fns):
        sig = _inspect_qc.signature(tool_fns[_QCW_TOOL])
        assert sig.parameters["locus_tags"].default is _inspect_qc.Parameter.empty

    def test_docstring_routes(self, tool_fns):
        doc = _inspect_qc.getdoc(tool_fns[_QCW_TOOL]) or ""
        assert "Routing:" in doc
        assert "differential_expression_by_gene" in doc
        assert "list_filter_values" in doc

    def test_models_declared(self, tool_fns):
        resp = _qcw_resp_model(tool_fns)
        for f in _QCW_ENVELOPE:
            assert f in resp.model_fields, f
        row = _qcw_item_model(resp, "results")
        for f in _QCW_COMPACT + _QCW_VERBOSE:
            assert f in row.model_fields, f
        bt = _qcw_item_model(resp, "by_target")
        assert set(_QCW_BY_TARGET) <= set(bt.model_fields)
        flag = _qcw_item_model(row, "target_paralog_flags")
        assert {"locus_tag", "paralog", "kind"} <= set(flag.model_fields)
        assert "Literal" in str(flag.model_fields["kind"].annotation)

    def test_no_value_fields_on_row(self, tool_fns):
        """D7: the row model has no target value / p-value / status field."""
        row = _qcw_item_model(_qcw_resp_model(tool_fns), "results")
        for f in ("log2fc", "padj", "expression_status", "log2_fold_change",
                  "adjusted_p_value", "rank"):
            assert f not in row.model_fields, f

    def test_field_descriptions_short(self, tool_fns):
        resp = _qcw_resp_model(tool_fns)
        row = _qcw_item_model(resp, "results")
        for model in (resp, row, _qcw_item_model(resp, "by_target")):
            for name, fld in model.model_fields.items():
                assert fld.description, (model.__name__, name)
                assert len(fld.description) <= 250, (model.__name__, name)

    @pytest.mark.asyncio
    async def test_returns_dict_envelope(self, tool_fns, mock_ctx):
        resp, _ = await _qcw_call(tool_fns, mock_ctx)
        assert resp.organism_name == "Prochlorococcus MED4"
        assert resp.total_matching == 2
        assert resp.experiment_count == 2
        assert resp.targets_found == 6
        assert resp.targets_never_reported == ["PMM0958"]
        assert resp.not_found == ["NOPE_1"]
        assert resp.caveat_descriptions["comparison_direction_unclear"] == (
            "comparison_direction_unclear text")
        assert [t.locus_tag for t in resp.by_target] == ["PMM0958", "PMM0815"]
        assert resp.by_target[0].tables_low_signal is None
        assert resp.results[0].data_caveats == _QCW_CAVEATS
        assert resp.results[1].absent_gene_means == "not_significant_or_not_on_array"
        assert resp.results[1].absent_genes_with_reported_paralog is None
        dumped = resp.model_dump()
        assert dumped["by_data_caveat"][0]["count"] == 1
        assert len(dumped["results"]) == 2

    @pytest.mark.asyncio
    async def test_empty_results(self, tool_fns, mock_ctx):
        ret = _qcw_api_return(
            organism_name=None, total_matching=0, experiment_count=0,
            targets_found=0, by_data_caveat=[], by_fold_change_provenance=[],
            by_table_scope=[], by_omics_type=[], by_absent_gene_means=[],
            caveat_descriptions={}, by_target=[], targets_never_reported=[],
            not_found=["NOPE_1"], warnings=[], returned=0, results=[])
        resp, _ = await _qcw_call(tool_fns, mock_ctx, api_return=ret,
                                  locus_tags=["NOPE_1"])
        assert resp.results == []
        assert resp.returned == 0
        assert resp.organism_name is None
        assert resp.by_target == []

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        _, m = await _qcw_call(
            tool_fns, mock_ctx, locus_tags=["PMM0815", "PMM1396"],
            organism="MED4", experiment_ids=[_QCW_E_RNA],
            treatment_type=["coculture"], background_factors=["axenic"],
            omics_type=["RNASEQ"], table_scope=["all_detected_genes"],
            publication_dois=["10.1038/ismej.2016.70"], verbose=True,
            limit=7, offset=3)
        kw = m.call_args.kwargs
        assert kw["locus_tags"] == ["PMM0815", "PMM1396"]
        assert kw["organism"] == "MED4"
        assert kw["experiment_ids"] == [_QCW_E_RNA]
        assert kw["treatment_type"] == ["coculture"]
        assert kw["background_factors"] == ["axenic"]
        assert kw["omics_type"] == ["RNASEQ"]
        assert kw["table_scope"] == ["all_detected_genes"]
        assert kw["publication_dois"] == ["10.1038/ismej.2016.70"]
        assert kw["verbose"] is True
        assert kw["limit"] == 7
        assert kw["offset"] == 3
        assert "conn" in kw

    @pytest.mark.asyncio
    async def test_default_limit_forwarded(self, tool_fns, mock_ctx):
        _, m = await _qcw_call(tool_fns, mock_ctx)
        assert m.call_args.kwargs["limit"] == 50

    @pytest.mark.asyncio
    async def test_truncation_metadata(self, tool_fns, mock_ctx):
        ret = _qcw_api_return(total_matching=83, returned=2, truncated=True,
                              offset=10)
        resp, _ = await _qcw_call(tool_fns, mock_ctx, api_return=ret,
                                  limit=2, offset=10)
        assert resp.total_matching == 83
        assert resp.returned == 2
        assert resp.truncated is True
        assert resp.offset == 10

    @pytest.mark.asyncio
    async def test_value_error_to_tool_error(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.de_table_qc",
                   side_effect=ValueError("locus_tags span multiple organisms")):
            with pytest.raises(ToolError, match="multiple organisms"):
                await tool_fns[_QCW_TOOL](
                    mock_ctx, locus_tags=["PMM0815", "ACZ81_09590"])

    @pytest.mark.asyncio
    async def test_verbose_fields_absent_in_compact(self, tool_fns, mock_ctx):
        resp, _ = await _qcw_call(tool_fns, mock_ctx)
        for row in resp.model_dump()["results"]:
            for f in _QCW_VERBOSE:
                assert f not in row, f

    @pytest.mark.asyncio
    async def test_verbose_fields_on_wire(self, tool_fns, mock_ctx):
        row = _qcw_row(
            _QCW_E_MICRO, 2, data_notes="note", table_scope_detail="detail",
            low_signal_basis=None, missing_targets=["PMM1396"],
            target_paralog_flags=[{"locus_tag": "PMM1396", "paralog": "PMM0815",
                                   "kind": "collapsed"}],
            paralog_identical_group_members=[["PMM0816", "PMM1397"]],
            paralog_identical_group_members_truncated=False)
        ret = _qcw_api_return(results=[row], returned=1)
        resp, _ = await _qcw_call(tool_fns, mock_ctx, api_return=ret, verbose=True)
        r = resp.results[0]
        assert r.missing_targets == ["PMM1396"]
        assert r.target_paralog_flags[0].kind == "collapsed"
        dumped = resp.model_dump()["results"][0]
        assert dumped["paralog_identical_group_members"] == [["PMM0816", "PMM1397"]]
        assert dumped["low_signal_basis"] is None

    @pytest.mark.asyncio
    async def test_ctx_info_logged(self, tool_fns, mock_ctx):
        await _qcw_call(tool_fns, mock_ctx)
        assert mock_ctx.info.await_count >= 1


class TestDeTableQualityExtendedModelsWrapper:
    """New fields on the 7 extended tools' response models."""

    def test_list_experiments_fields(self, tool_fns):
        resp = _qcw_resp_model(tool_fns, "list_experiments")
        for f in ("by_data_caveat", "by_fold_change_provenance",
                  "by_fold_change_type", "unreviewed_count"):
            assert f in resp.model_fields, f
        row = _qcw_item_model(resp, "results")
        for f in ("data_caveats", "fold_change_provenance", "fold_change_type",
                  "data_caveats_reviewed_on", "data_notes", "low_signal_basis",
                  "table_stats"):
            assert f in row.model_fields, f
        stat = _qcw_item_model(row, "table_stats")
        assert {"timepoint", "timepoint_order", "timepoint_hours",
                "reported_gene_count", "negative_fraction", "median_log2fc",
                "max_abs_log2fc", "large_fc_not_significant_count",
                "extreme_fc_count", "low_signal_count"} <= set(stat.model_fields)

    @pytest.mark.parametrize("param", [
        "data_caveats", "exclude_data_caveats", "fold_change_provenance"])
    def test_list_experiments_params_default_none(self, tool_fns, param):
        sig = _inspect_qc.signature(tool_fns["list_experiments"])
        assert sig.parameters[param].default is None

    @pytest.mark.asyncio
    async def test_list_experiments_params_forwarded(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.list_experiments",
                   return_value=TestListExperimentsWrapper._SAMPLE_SUMMARY) as m:
            await tool_fns["list_experiments"](
                mock_ctx, summary=True,
                data_caveats=["no_biological_replicates"],
                exclude_data_caveats=["comparison_direction_unclear"],
                fold_change_provenance=["computed_by_kg"])
        kw = m.call_args.kwargs
        assert kw["data_caveats"] == ["no_biological_replicates"]
        assert kw["exclude_data_caveats"] == ["comparison_direction_unclear"]
        assert kw["fold_change_provenance"] == ["computed_by_kg"]

    @pytest.mark.parametrize("ft", [
        "data_caveats", "fold_change_provenance", "fold_change_type",
        "low_signal_basis", "low_signal_reason"])
    def test_list_filter_values_literal(self, tool_fns, ft):
        hints = _typing_qc.get_type_hints(
            tool_fns["list_filter_values"], include_extras=True)
        assert f"'{ft}'" in str(hints["filter_type"])

    def test_de_by_gene_fields(self, tool_fns):
        resp = _qcw_resp_model(tool_fns, "differential_expression_by_gene")
        assert "low_signal_row_count" in resp.model_fields
        assert "low_signal_excluded_count" in resp.model_fields
        row = _qcw_item_model(resp, "results")
        assert "low_signal_reason" in row.model_fields
        exp = _qcw_item_model(resp, "experiments")
        assert "data_caveats" in exp.model_fields
        assert "fold_change_provenance" in exp.model_fields

    def test_de_by_ortholog_fields(self, tool_fns):
        resp = _qcw_resp_model(tool_fns, "differential_expression_by_ortholog")
        assert "low_signal_row_count" in resp.model_fields
        assert "low_signal_excluded_count" in resp.model_fields
        te = _qcw_item_model(resp, "top_experiments")
        assert "data_caveats" in te.model_fields
        assert "fold_change_provenance" in te.model_fields

    def test_gene_response_profile_fields(self, tool_fns):
        resp = _qcw_resp_model(tool_fns, "gene_response_profile")
        assert "low_signal_excluded_count" in resp.model_fields

    @pytest.mark.parametrize("tool", [
        "differential_expression_by_gene", "differential_expression_by_ortholog",
        "gene_response_profile"])
    def test_exclude_low_signal_param(self, tool_fns, tool):
        sig = _inspect_qc.signature(tool_fns[tool])
        assert sig.parameters["exclude_low_signal"].default is False

    @pytest.mark.parametrize("tool,api_name,kwargs", [
        ("differential_expression_by_gene", "differential_expression_by_gene",
         {"organism": "MED4"}),
        ("differential_expression_by_ortholog", "differential_expression_by_ortholog",
         {"group_ids": ["g1"]}),
    ])
    @pytest.mark.asyncio
    async def test_exclude_low_signal_forwarded(self, tool_fns, mock_ctx, tool,
                                                api_name, kwargs):
        import copy
        sample = {
            "differential_expression_by_gene":
                TestDifferentialExpressionByGeneWrapper._SAMPLE_API_RETURN,
            "differential_expression_by_ortholog":
                TestDifferentialExpressionByOrthologWrapper._SAMPLE_API_RETURN,
        }[tool]
        with patch(f"multiomics_explorer.api.functions.{api_name}",
                   return_value=copy.deepcopy(sample)) as m:
            await tool_fns[tool](mock_ctx, exclude_low_signal=True, **kwargs)
        assert m.call_args.kwargs["exclude_low_signal"] is True

    @pytest.mark.parametrize("tool", ["pathway_enrichment", "cluster_enrichment"])
    def test_enrichment_has_no_exclude_low_signal(self, tool_fns, tool):
        """Out of scope: exclude_low_signal changes the background."""
        sig = _inspect_qc.signature(tool_fns[tool])
        assert "exclude_low_signal" not in sig.parameters


# ===========================================================================
# 2d.14 — `warnings` on the last 5 envelopes
# (docs/tool-specs/warnings-envelope-2d14.md). Each response model carries
# `warnings: list[str]` defaulting to []; wrappers pass the api value through.
# ===========================================================================

_2D14_UNMATCHED_ORG_WARNING = (
    "organism 'NOTANORG' matched no organism — see list_organisms()")


class TestWarningsEnvelopeWrappers2d14:
    @pytest.mark.parametrize("model_name", [
        "ResolveGeneResponse", "SearchHomologGroupsResponse",
        "DiscussedByPublicationResponse", "KgSchemaResponse",
        "KGReleaseInfoResponse",
    ])
    def test_response_model_has_warnings_field(self, tool_fns, model_name):
        import typing
        name_to_tool = {
            "ResolveGeneResponse": "resolve_gene",
            "SearchHomologGroupsResponse": "search_homolog_groups",
            "DiscussedByPublicationResponse": "discussed_by_publication",
            "KgSchemaResponse": "kg_schema",
            "KGReleaseInfoResponse": "kg_release_info",
        }
        model = typing.get_type_hints(tool_fns[name_to_tool[model_name]])["return"]
        assert model.__name__ == model_name
        assert "warnings" in model.model_fields
        field = model.model_fields["warnings"]
        assert field.description
        assert field.default_factory is list

    # --- resolve_gene -----------------------------------------------------

    @pytest.mark.asyncio
    async def test_resolve_gene_warnings_default_empty(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.resolve_gene",
            return_value={"total_matching": 0, "by_organism": [], "returned": 0,
                          "offset": 0, "truncated": False, "results": []},
        ):
            result = await tool_fns["resolve_gene"](mock_ctx, identifier="dnaN")
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_resolve_gene_warnings_pass_through(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.resolve_gene",
            return_value={"total_matching": 0, "by_organism": [], "returned": 0,
                          "offset": 0, "truncated": False, "results": [],
                          "warnings": [_2D14_UNMATCHED_ORG_WARNING]},
        ):
            result = await tool_fns["resolve_gene"](
                mock_ctx, identifier="dnaN", organism="NOTANORG")
        assert result.warnings == [_2D14_UNMATCHED_ORG_WARNING]

    # --- search_homolog_groups ---------------------------------------------

    @pytest.mark.asyncio
    async def test_search_homolog_groups_warnings_default_empty(
            self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.search_homolog_groups",
            return_value=TestSearchHomologGroupsWrapper._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["search_homolog_groups"](
                mock_ctx, search_text="photosynthesis")
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_search_homolog_groups_warnings_pass_through(
            self, tool_fns, mock_ctx):
        api_return = {**TestSearchHomologGroupsWrapper._SAMPLE_API_RETURN,
                      "warnings": ["w"]}
        with patch(
            "multiomics_explorer.api.functions.search_homolog_groups",
            return_value=api_return,
        ):
            result = await tool_fns["search_homolog_groups"](
                mock_ctx, search_text="photosynthesis")
        assert result.warnings == ["w"]

    # --- discussed_by_publication ------------------------------------------

    @pytest.mark.asyncio
    async def test_discussed_by_publication_warnings_default_empty(
            self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.discussed_by_publication",
            return_value=TestDiscussedByPublicationWrapper._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["discussed_by_publication"](
                mock_ctx, publication_dois=["10.1038/ismej.2016.70"])
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_discussed_by_publication_warnings_pass_through(
            self, tool_fns, mock_ctx):
        api_return = {**TestDiscussedByPublicationWrapper._SAMPLE_API_RETURN,
                      "warnings": ["w"]}
        with patch(
            "multiomics_explorer.api.functions.discussed_by_publication",
            return_value=api_return,
        ):
            result = await tool_fns["discussed_by_publication"](
                mock_ctx, publication_dois=["10.1038/ismej.2016.70"])
        assert result.warnings == ["w"]

    # --- kg_schema ----------------------------------------------------------

    @pytest.mark.asyncio
    async def test_kg_schema_warnings_default_empty(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.kg_schema",
            return_value=TestKgSchemaWrapper._SAMPLE_API_RETURN,
        ):
            result = await tool_fns["kg_schema"](mock_ctx)
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_kg_schema_warnings_pass_through(self, tool_fns, mock_ctx):
        api_return = {**TestKgSchemaWrapper._SAMPLE_API_RETURN,
                      "warnings": ["w"]}
        with patch(
            "multiomics_explorer.api.functions.kg_schema",
            return_value=api_return,
        ):
            result = await tool_fns["kg_schema"](mock_ctx)
        assert result.warnings == ["w"]

    # --- kg_release_info (served from the lifespan cache) -------------------

    @pytest.mark.asyncio
    async def test_kg_release_info_cached_report_without_warnings(
            self, tool_fns, mock_ctx):
        """A cached report lacking the key (e.g. the lifespan fallback dict)
        still yields warnings=[]."""
        mock_ctx.request_context.lifespan_context.kg_compat_report = (
            TestKGReleaseInfoTool()._ok_report())
        result = await tool_fns["kg_release_info"](mock_ctx)
        assert result.verdict == "ok"
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_kg_release_info_cached_report_with_warnings(
            self, tool_fns, mock_ctx):
        report = {**TestKGReleaseInfoTool()._ok_report(), "warnings": ["w"]}
        mock_ctx.request_context.lifespan_context.kg_compat_report = report
        result = await tool_fns["kg_release_info"](mock_ctx)
        assert result.warnings == ["w"]

    @pytest.mark.asyncio
    async def test_kg_release_info_unknown_report_warnings_empty(
            self, tool_fns, mock_ctx):
        mock_ctx.request_context.lifespan_context.kg_compat_report = {
            "verdict": "unknown", "explorer_version": "0.1.0a1", "kg": {},
            "asserts": [], "summary": "UNKNOWN: Schema_info node not found.",
            "warnings": [],
        }
        result = await tool_fns["kg_release_info"](mock_ctx)
        assert result.verdict == "unknown"
        assert result.warnings == []


# ---------------------------------------------------------------------------
# gene_response_profile — group_by='timepoint', paralog_aware
# spec: docs/tool-specs/gene-response-profile-timepoint-paralog.md
# ---------------------------------------------------------------------------

import inspect as _inspect_grp  # noqa: E402
import typing as _typing_grp  # noqa: E402


def _grp_api_return(results):
    return {
        "organism_name": "Prochlorococcus MED4", "genes_queried": 1,
        "genes_with_response": 1, "not_found": [], "no_expression": [],
        "filtered_out": [], "low_signal_excluded_count": None,
        "warnings": [], "returned": len(results), "offset": 0,
        "truncated": False, "results": results,
    }


def _grp_summary_entry(**extra):
    return {"experiments_total": 1, "experiments_tested": 1,
            "experiments_up": 1, "experiments_down": 0,
            "timepoints_total": 1, "timepoints_tested": 1,
            "timepoints_up": 1, "timepoints_down": 0, **extra}


def _grp_row(**extra):
    return {"locus_tag": "PMM1390", "gene_name": "hli", "product": "p",
            "gene_category": "c", "groups_responded": ["E|3"],
            "groups_not_responded": [], "groups_tested_not_responded": [],
            "groups_not_known": [], **extra}


class TestGeneResponseProfileTimepointParalogWrapper:
    def test_group_by_literal_accepts_timepoint(self, tool_fns):
        hints = _typing_grp.get_type_hints(
            tool_fns["gene_response_profile"], include_extras=True)
        s = str(hints["group_by"])
        for v in ("'treatment_type'", "'experiment'", "'timepoint'"):
            assert v in s

    def test_paralog_aware_param_default_false(self, tool_fns):
        sig = _inspect_grp.signature(tool_fns["gene_response_profile"])
        assert sig.parameters["paralog_aware"].default is False

    @pytest.mark.asyncio
    async def test_group_by_and_paralog_aware_forwarded(self, tool_fns, mock_ctx):
        ret = _grp_api_return([_grp_row(response_summary={})])
        with patch("multiomics_explorer.api.functions.gene_response_profile",
                   return_value=ret) as m:
            await tool_fns["gene_response_profile"](
                mock_ctx, locus_tags=["PMM1390"], group_by="timepoint",
                paralog_aware=True)
        assert m.call_args.kwargs["group_by"] == "timepoint"
        assert m.call_args.kwargs["paralog_aware"] is True

    @pytest.mark.asyncio
    async def test_new_fields_serialize(self, tool_fns, mock_ctx):
        row = _grp_row(
            response_summary={"E|3": _grp_summary_entry(
                experiment_id="E", timepoint="6h", timepoint_order=3,
                timepoint_hours=6.0)},
            groups_paralog_reported=["E|2"],
            paralog_reported={"E|2": ["PMM1396"]})
        with patch("multiomics_explorer.api.functions.gene_response_profile",
                   return_value=_grp_api_return([row])):
            resp = await tool_fns["gene_response_profile"](
                mock_ctx, locus_tags=["PMM1390"], group_by="timepoint",
                paralog_aware=True)
        d = resp.model_dump()["results"][0]
        assert d["groups_paralog_reported"] == ["E|2"]
        assert d["paralog_reported"] == {"E|2": ["PMM1396"]}
        e = d["response_summary"]["E|3"]
        assert (e["experiment_id"], e["timepoint"], e["timepoint_order"],
                e["timepoint_hours"]) == ("E", "6h", 3, 6.0)

    @pytest.mark.asyncio
    async def test_new_fields_absent_or_none_by_default(self, tool_fns, mock_ctx):
        row = _grp_row(response_summary={"light": _grp_summary_entry()})
        with patch("multiomics_explorer.api.functions.gene_response_profile",
                   return_value=_grp_api_return([row])):
            resp = await tool_fns["gene_response_profile"](
                mock_ctx, locus_tags=["PMM1390"])
        d = resp.model_dump()["results"][0]
        assert "groups_paralog_reported" not in d
        assert "paralog_reported" not in d
        e = d["response_summary"]["light"]
        for f in ("experiment_id", "timepoint", "timepoint_order",
                  "timepoint_hours"):
            assert f not in e  # sparse: omitted, not null, off the timepoint grain

    def test_models_declare_optional_fields(self, tool_fns):
        resp = _typing_grp.get_type_hints(
            tool_fns["gene_response_profile"])["return"]
        row = _typing_grp.get_args(resp.model_fields["results"].annotation)[0]
        for f in ("groups_paralog_reported", "paralog_reported"):
            assert f in row.model_fields
            assert not row.model_fields[f].is_required()
        summ = _typing_grp.get_args(
            row.model_fields["response_summary"].annotation)[1]
        for f in ("experiment_id", "timepoint", "timepoint_order",
                  "timepoint_hours"):
            assert f in summ.model_fields
            assert not summ.model_fields[f].is_required()


# ---------------------------------------------------------------------------
# list_organisms assembly quality
# (docs/tool-specs/list-organisms-assembly-quality.md)
# ---------------------------------------------------------------------------
_LOAQ_ROW_FIELDS = (
    "assembly_level", "assembly_status",
    "checkm_completeness", "checkm_contamination",
    "assembly_name", "assembly_release_date", "assembly_report_date",
    "assembly_suppression_reason", "assembly_current_accession",
    "genome_length", "contig_count", "contig_n50", "gc_percent",
    "checkm_marker_set", "checkm_marker_set_rank", "checkm_version",
)


def _loaq_api_return(results=None, **over):
    out = {
        "total_entries": 128, "total_matching": 1, "by_cluster_type": [],
        "by_organism_type": [], "by_value_kind": [], "by_metric_type": [],
        "by_compartment": [], "top_metabolic_capability": [],
        "by_measurement_capability": {"has_metabolomics": 0,
                                      "no_metabolomics": 1},
        "top_annotation_capability": [],
        "by_assembly_level": [{"assembly_level": "complete_genome",
                               "count": 1}],
        "by_assembly_status": [{"assembly_status": "current", "count": 1}],
        "returned": 1, "offset": 0, "truncated": False, "not_found": [],
        "warnings": [],
        "results": results if results is not None else [{
            "organism_name": "Prochlorococcus MED4",
            "organism_type": "genome_strain", "gene_count": 1976,
            "publication_count": 0, "experiment_count": 0,
            "assembly_level": "complete_genome", "assembly_status": "current",
            "checkm_completeness": 99.45, "checkm_contamination": 0.0,
        }],
    }
    out.update(over)
    return out


class TestListOrganismsAssemblyQualityWrapper:
    def test_assembly_levels_param_default_none(self, tool_fns):
        import inspect
        params = inspect.signature(tool_fns["list_organisms"]).parameters
        assert "assembly_levels" in params
        assert params["assembly_levels"].default is None

    def test_assembly_levels_in_input_schema_with_description(self):
        props = _all_tool_input_schemas()["list_organisms"]["properties"]
        assert "assembly_levels" in props
        assert props["assembly_levels"].get("description")

    @pytest.mark.parametrize("field", _LOAQ_ROW_FIELDS)
    def test_row_model_field_optional_with_description(self, tool_fns, field):
        row = _kmc_list_item_model(
            _kmc_resp_model(tool_fns, "list_organisms"), "results")
        assert field in row.model_fields, field
        assert not row.model_fields[field].is_required()
        assert row.model_fields[field].description

    @pytest.mark.parametrize("key, inner", [
        ("by_assembly_level", "assembly_level"),
        ("by_assembly_status", "assembly_status"),
    ])
    def test_envelope_breakdown_fields(self, tool_fns, key, inner):
        resp = _kmc_resp_model(tool_fns, "list_organisms")
        assert key in resp.model_fields
        assert resp.model_fields[key].description
        item = _kmc_list_item_model(resp, key)
        assert inner in item.model_fields
        assert "count" in item.model_fields

    @pytest.mark.asyncio
    async def test_assembly_levels_forwarded(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.list_organisms",
                   return_value=_loaq_api_return()) as mock_api:
            await tool_fns["list_organisms"](
                mock_ctx, assembly_levels=["complete_genome"])
        assert mock_api.call_args.kwargs.get("assembly_levels") == [
            "complete_genome"]

    @pytest.mark.asyncio
    async def test_envelope_and_row_values_pass_through(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.api.functions.list_organisms",
                   return_value=_loaq_api_return()):
            resp = await tool_fns["list_organisms"](mock_ctx)
        dumped = resp.model_dump()
        assert dumped["by_assembly_level"] == [
            {"assembly_level": "complete_genome", "count": 1}]
        assert dumped["by_assembly_status"] == [
            {"assembly_status": "current", "count": 1}]
        row = dumped["results"][0]
        assert row["assembly_level"] == "complete_genome"
        assert row["assembly_status"] == "current"
        assert row["checkm_completeness"] == 99.45
        assert row["checkm_contamination"] == 0.0

    @pytest.mark.asyncio
    async def test_sparse_row_omits_absent_assembly_fields(self, tool_fns, mock_ctx):
        phage = {"organism_name": "Prochlorococcus phage P-SSP7",
                 "organism_type": "treatment", "gene_count": 0,
                 "publication_count": 0, "experiment_count": 0}
        with patch("multiomics_explorer.api.functions.list_organisms",
                   return_value=_loaq_api_return(
                       results=[phage], by_assembly_level=[],
                       by_assembly_status=[])):
            resp = await tool_fns["list_organisms"](mock_ctx)
        row = resp.model_dump()["results"][0]
        for f in _LOAQ_ROW_FIELDS:
            assert f not in row, f
        assert resp.by_assembly_level == []
        assert resp.by_assembly_status == []

    @pytest.mark.asyncio
    async def test_by_assembly_defaults_when_api_omits(self, tool_fns, mock_ctx):
        ret = _loaq_api_return()
        del ret["by_assembly_level"], ret["by_assembly_status"]
        with patch("multiomics_explorer.api.functions.list_organisms",
                   return_value=ret):
            resp = await tool_fns["list_organisms"](mock_ctx)
        assert resp.by_assembly_level == []
        assert resp.by_assembly_status == []


class TestListFilterValuesAssemblyVocabsWrapper:
    @pytest.mark.parametrize("value", ["assembly_level", "assembly_status"])
    def test_filter_type_schema_enum_includes(self, value):
        props = _all_tool_input_schemas()["list_filter_values"]["properties"]
        assert value in props["filter_type"]["enum"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("filter_type, values", [
        ("assembly_level", ["complete_genome", "chromosome", "scaffold",
                            "contig"]),
        ("assembly_status", ["current", "suppressed", "previous"]),
    ])
    async def test_branch_passes_through(self, tool_fns, mock_ctx,
                                         filter_type, values):
        api_return = {
            "filter_type": filter_type, "description": "d",
            "total_entries": len(values), "returned": len(values),
            "truncated": False, "warnings": [],
            "results": [{"value": v, "applies_to": ["OrganismTaxon"],
                         "source": "vocabulary"} for v in values],
        }
        with patch("multiomics_explorer.api.functions.list_filter_values",
                   return_value=api_return) as mock_api:
            result = await tool_fns["list_filter_values"](
                mock_ctx, filter_type=filter_type)
        assert mock_api.call_args[1]["filter_type"] == filter_type
        assert [r.value for r in result.results] == values


# ---------------------------------------------------------------------------
# DE asterisk marks + provenance surface (RED) —
# docs/tool-specs/2026-12-02-de-marks-provenance-surface.md
# ---------------------------------------------------------------------------

import typing as _typing_mk  # noqa: E402


def _mk_de_models(tool_fns):
    resp = _typing_mk.get_type_hints(
        tool_fns["differential_expression_by_gene"])["return"]
    row = _typing_mk.get_args(resp.model_fields["results"].annotation)[0]
    exp = _typing_mk.get_args(resp.model_fields["experiments"].annotation)[0]
    return resp, row, exp


def _mk_de_data():
    data = TestDifferentialExpressionByGeneControlTimingWrapper._data()
    data["results"][0]["significance_mark"] = 2
    data["results"][0]["adjusted_p_value_below"] = 0.01
    data["results"][0]["padj"] = None
    if len(data["results"]) > 1:
        data["results"][1]["significance_mark"] = 0
    data["experiments"][0]["rows_by_significance_mark"] = {
        "0": 9308, "1": 249, "2": 619}
    return data


class TestDifferentialExpressionByGeneSignificanceMarkWrapper:
    def test_row_model_declares_mark_fields(self, tool_fns):
        _, row, _ = _mk_de_models(tool_fns)
        for name, typ in (("significance_mark", int),
                          ("adjusted_p_value_below", float)):
            assert name in row.model_fields, name
            fld = row.model_fields[name]
            args = set(_typing_mk.get_args(fld.annotation))
            assert args == {typ, type(None)}, (name, fld.annotation)
            assert fld.default is None
            assert fld.description and len(fld.description) <= 250

    def test_mark_descriptions(self, tool_fns):
        _, row, _ = _mk_de_models(tool_fns)
        mark = row.model_fields["significance_mark"].description
        assert "0 = unmarked" in mark
        bound = row.model_fields["adjusted_p_value_below"].description
        assert "not a p-value" in bound
        assert "<=" in bound

    def test_padj_description_points_at_mark(self, tool_fns):
        _, row, _ = _mk_de_models(tool_fns)
        desc = row.model_fields["padj"].description
        assert "significance_mark" in desc
        assert "Null if not computed" not in desc
        assert len(desc) <= 250

    def test_experiment_model_declares_rows_by_significance_mark(self, tool_fns):
        _, _, exp = _mk_de_models(tool_fns)
        assert "rows_by_significance_mark" in exp.model_fields
        fld = exp.model_fields["rows_by_significance_mark"]
        assert fld.default is None
        args = _typing_mk.get_args(fld.annotation)
        assert type(None) in args
        dict_t = [a for a in args if a is not type(None)][0]
        assert _typing_mk.get_origin(dict_t) is dict
        assert _typing_mk.get_args(dict_t) == (str, int)
        assert fld.description and len(fld.description) <= 250

    @pytest.mark.asyncio
    async def test_marks_pass_through_and_sparse_dump(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=_mk_de_data(),
        ):
            result = await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4",
            )
        r0 = result.results[0]
        assert r0.significance_mark == 2
        assert r0.adjusted_p_value_below == 0.01
        assert r0.padj is None
        dumped = result.model_dump()
        assert dumped["results"][0]["significance_mark"] == 2
        assert dumped["results"][0]["adjusted_p_value_below"] == 0.01
        if len(dumped["results"]) > 1:
            # mark 0 is kept (0 = unmarked); no bound on unmarked rows
            assert dumped["results"][1]["significance_mark"] == 0
            assert "adjusted_p_value_below" not in dumped["results"][1]
        e1, e2 = result.experiments
        assert e1.rows_by_significance_mark == {"0": 9308, "1": 249, "2": 619}
        assert e2.rows_by_significance_mark is None
        assert dumped["experiments"][0]["rows_by_significance_mark"] == {
            "0": 9308, "1": 249, "2": 619}
        assert "rows_by_significance_mark" not in dumped["experiments"][1]

    @pytest.mark.asyncio
    async def test_untagged_rows_omit_mark_fields(self, tool_fns, mock_ctx):
        with patch(
            "multiomics_explorer.api.functions.differential_expression_by_gene",
            return_value=TestDifferentialExpressionByGeneControlTimingWrapper._data(),
        ):
            result = await tool_fns["differential_expression_by_gene"](
                mock_ctx, organism="MED4",
            )
        dumped = result.model_dump()
        for r in dumped["results"]:
            assert "significance_mark" not in r
            assert "adjusted_p_value_below" not in r


class TestDeTableQcProvenanceDescriptionsWrapper:
    def test_response_declares_provenance_descriptions(self, tool_fns):
        resp = _qcw_resp_model(tool_fns)
        assert "provenance_descriptions" in resp.model_fields
        fld = resp.model_fields["provenance_descriptions"]
        assert _typing_mk.get_origin(fld.annotation) is dict
        assert _typing_mk.get_args(fld.annotation) == (str, str)
        assert fld.description and len(fld.description) <= 250

    @pytest.mark.asyncio
    async def test_provenance_descriptions_pass_through(self, tool_fns, mock_ctx):
        ret = _qcw_api_return(provenance_descriptions={
            "computed_by_kg": "computed_by_kg text"})
        resp, _ = await _qcw_call(tool_fns, mock_ctx, api_return=ret)
        assert resp.provenance_descriptions == {
            "computed_by_kg": "computed_by_kg text"}
        assert resp.model_dump()["provenance_descriptions"] == {
            "computed_by_kg": "computed_by_kg text"}

    @pytest.mark.asyncio
    async def test_provenance_descriptions_empty(self, tool_fns, mock_ctx):
        ret = _qcw_api_return(provenance_descriptions={})
        resp, _ = await _qcw_call(tool_fns, mock_ctx, api_return=ret)
        assert resp.provenance_descriptions == {}


# ===========================================================================
# gene_set_enrichment (new tool) + background='auto' / p_adjust_across /
# background_mode on pathway_enrichment & cluster_enrichment
# (docs/tool-specs/gene-set-enrichment.md, FROZEN 2026-12-02) — RED.
# ===========================================================================

import inspect as _inspect_gse  # noqa: E402
import typing as _typing_gse  # noqa: E402

_GSE_TOOL = "gene_set_enrichment"


def _gse_resp_model(tool_fns, name=_GSE_TOOL):
    return _typing_gse.get_type_hints(tool_fns[name])["return"]


def _gse_row_model(tool_fns, name=_GSE_TOOL):
    resp = _gse_resp_model(tool_fns, name)
    return _typing_gse.get_args(resp.model_fields["results"].annotation)[0]


def _gse_wrapper_result():
    """A real kind='gene_set' EnrichmentResult: two DE clusters (one per
    background mode), one custom set 'hli'. `to_envelope` is wrapped to add
    the api's gene-set buckets so the wrapper test does not depend on where
    the api stores them."""
    import pandas as pd
    from multiomics_explorer.analysis.enrichment import (
        EnrichmentInputs, fisher_ora,
    )
    t2g = pd.DataFrame([
        {"term_id": "hli", "term_name": "hli", "locus_tag": g,
         "gene_name": None, "product": None}
        for g in ("PMM0001", "PMM0002", "PMM0003")
    ])
    md = {}
    for c, mode, scope in (("e1|T0|up", "table_scope", "all_detected_genes"),
                           ("e2|T0|up", "organism", "significant_only")):
        md[c] = {"experiment_id": c.split("|")[0], "experiment_name": c,
                 "timepoint": "T0", "timepoint_hours": 0.0,
                 "timepoint_order": 0, "direction": "up",
                 "omics_type": "RNASEQ", "table_scope": scope,
                 "treatment_type": ["light"], "background_factors": [],
                 "is_time_course": False, "growth_phase": None,
                 "background_mode": mode}
    inputs = EnrichmentInputs(
        organism_name="Prochlorococcus MED4",
        gene_sets={c: ["PMM0001", "PMM0002", "PMM0009"] for c in md},
        background={c: [f"PMM{i:04d}" for i in range(1, 11)] for c in md},
        cluster_metadata=md,
    )
    result = fisher_ora(inputs, t2g, min_gene_set_size=0)
    md_df = pd.DataFrame.from_dict(md, orient="index").reset_index().rename(
        columns={"index": "cluster"})
    result.results = result.results.merge(md_df, on="cluster", how="left")
    result.results["signed_score"] = 1.0
    result.results["is_informative"] = True
    result.kind = "gene_set"
    result.ontology = None
    result.level = None
    result.params = {"pvalue_cutoff": 0.05, "background_mode": "auto",
                     "p_adjust_across": "tables",
                     "multitest_method": "fdr_bh",
                     "include_nonsignificant": True}
    real = result.to_envelope

    def _to_envelope(**kw):
        env = real(**kw)
        env["not_found_genes"] = {"hli": ["FAKE1"], "ghost": ["FAKE2"]}
        env["empty_gene_sets"] = ["ghost"]
        return env

    result.to_envelope = MagicMock(side_effect=_to_envelope)
    return result


async def _gse_call(tool_fns, mock_ctx, result=None, **kwargs):
    kwargs.setdefault("organism", "MED4")
    kwargs.setdefault("experiment_ids", ["e1", "e2"])
    kwargs.setdefault("gene_sets", {"hli": ["PMM0001", "PMM0002", "FAKE1"],
                                    "ghost": ["FAKE2"]})
    result = result or _gse_wrapper_result()
    with patch("multiomics_explorer.mcp_server.tools.api.gene_set_enrichment",
               return_value=result) as m:
        resp = await tool_fns[_GSE_TOOL](mock_ctx, **kwargs)
    return resp, m, result


class TestGeneSetEnrichmentWrapper:
    def test_registered(self, tool_fns):
        assert _GSE_TOOL in tool_fns
        assert _GSE_TOOL in EXPECTED_TOOLS

    @pytest.mark.parametrize("param,default", [
        ("direction", "both"), ("significant_only", True),
        ("background", "auto"), ("p_adjust_across", "tables"),
        ("min_gene_set_size", 1), ("max_gene_set_size", None),
        ("pvalue_cutoff", 0.05), ("include_nonsignificant", False),
        ("timepoint_filter", None), ("growth_phases", None),
        ("summary", False), ("limit", 25), ("offset", 0),
    ])
    def test_signature_defaults(self, tool_fns, param, default):
        sig = _inspect_gse.signature(tool_fns[_GSE_TOOL])
        assert sig.parameters[param].default == default

    @pytest.mark.parametrize("param", ["organism", "experiment_ids", "gene_sets"])
    def test_required_params(self, tool_fns, param):
        sig = _inspect_gse.signature(tool_fns[_GSE_TOOL])
        assert sig.parameters[param].default is _inspect_gse.Parameter.empty

    def test_no_verbose_no_ontology_params(self, tool_fns):
        params = _inspect_gse.signature(tool_fns[_GSE_TOOL]).parameters
        for p in ("verbose", "ontology", "level", "term_ids", "tree",
                  "informative_only", "sources", "evidence", "max_tier",
                  "min_evidence_score", "interpro_type", "module_type"):
            assert p not in params, p

    def test_p_adjust_across_literal(self, tool_fns):
        hint = str(_typing_gse.get_type_hints(
            tool_fns[_GSE_TOOL], include_extras=True)["p_adjust_across"])
        assert "tables" in hint and "terms" in hint
        assert "clusters" not in hint

    def test_response_model_fields(self, tool_fns):
        resp = _gse_resp_model(tool_fns)
        for f in ("organism_name", "total_matching", "returned", "truncated",
                  "offset", "n_significant", "by_experiment", "by_direction",
                  "by_omics_type", "cluster_summary",
                  "top_clusters_by_min_padj", "top_pathways_by_padj",
                  "not_found", "not_matched", "no_expression",
                  "not_found_experiments", "clusters_skipped", "warnings",
                  "enrichment_params", "not_found_genes", "empty_gene_sets",
                  "by_background_mode", "results"):
            assert f in resp.model_fields, f

    def test_response_drops_ontology_only_keys(self, tool_fns):
        resp = _gse_resp_model(tool_fns)
        for f in ("term_validation", "filters_applied", "trust_axes",
                  "background_filtered", "interpro_type", "module_type"):
            assert f not in resp.model_fields, f

    def test_row_model_fields(self, tool_fns):
        row = _gse_row_model(tool_fns)
        for f in ("cluster", "experiment_id", "timepoint", "direction",
                  "table_scope", "term_id", "term_name", "gene_ratio",
                  "bg_ratio", "fold_enrichment", "rich_factor", "pvalue",
                  "p_adjust", "count", "bg_count", "signed_score",
                  "background_mode"):
            assert f in row.model_fields, f

    def test_every_field_has_description(self, tool_fns):
        resp = _gse_resp_model(tool_fns)
        for model in (resp, _gse_row_model(tool_fns)):
            for name, fld in model.model_fields.items():
                assert fld.description, (model.__name__, name)

    def test_docstring_routes(self, tool_fns):
        doc = _inspect_gse.getdoc(tool_fns[_GSE_TOOL]) or ""
        assert "pathway_enrichment" in doc
        assert "docs://tools/gene_set_enrichment" in doc

    @pytest.mark.asyncio
    async def test_returns_envelope(self, tool_fns, mock_ctx):
        resp, _, _ = await _gse_call(tool_fns, mock_ctx)
        assert resp.organism_name == "Prochlorococcus MED4"
        assert resp.not_found_genes == {"hli": ["FAKE1"], "ghost": ["FAKE2"]}
        assert resp.empty_gene_sets == ["ghost"]
        assert resp.by_background_mode
        assert resp.enrichment_params["p_adjust_across"] == "tables"
        assert resp.enrichment_params["background_mode"] == "auto"
        dumped = resp.model_dump()
        assert dumped["results"], "expected rows"
        modes = {r["cluster"]: r["background_mode"] for r in dumped["results"]}
        assert modes == {"e1|T0|up": "table_scope", "e2|T0|up": "organism"}
        for r in dumped["results"]:
            assert r["term_id"] == r["term_name"] == "hli"

    @pytest.mark.asyncio
    async def test_params_forwarded(self, tool_fns, mock_ctx):
        sets = {"hli": ["PMM0001"], "ctrl": ["PMM0002", "PMM0003"]}
        _, m, _ = await _gse_call(
            tool_fns, mock_ctx, gene_sets=sets, direction="up",
            significant_only=False, background="organism",
            p_adjust_across="terms", min_gene_set_size=2,
            max_gene_set_size=50, pvalue_cutoff=0.01,
            include_nonsignificant=True, timepoint_filter=["T0"],
            growth_phases=["exponential"])
        kw = m.call_args.kwargs
        assert kw["organism"] == "MED4"
        assert kw["experiment_ids"] == ["e1", "e2"]
        assert kw["gene_sets"] == sets
        assert kw["direction"] == "up"
        assert kw["significant_only"] is False
        assert kw["background"] == "organism"
        assert kw["p_adjust_across"] == "terms"
        assert kw["min_gene_set_size"] == 2
        assert kw["max_gene_set_size"] == 50
        assert kw["pvalue_cutoff"] == 0.01
        assert kw["include_nonsignificant"] is True
        assert kw["timepoint_filter"] == ["T0"]
        assert kw["growth_phases"] == ["exponential"]
        assert "conn" in kw

    @pytest.mark.asyncio
    async def test_defaults_forwarded(self, tool_fns, mock_ctx):
        _, m, result = await _gse_call(tool_fns, mock_ctx)
        kw = m.call_args.kwargs
        assert kw["background"] == "auto"
        assert kw["p_adjust_across"] == "tables"
        assert kw["include_nonsignificant"] is False
        env_kw = result.to_envelope.call_args.kwargs
        assert env_kw["limit"] == 25
        assert env_kw.get("offset", 0) == 0
        assert env_kw.get("summary", False) is False

    @pytest.mark.asyncio
    async def test_summary_and_paging_forwarded(self, tool_fns, mock_ctx):
        _, _, result = await _gse_call(tool_fns, mock_ctx, summary=True,
                                       limit=5, offset=2)
        env_kw = result.to_envelope.call_args.kwargs
        assert env_kw["summary"] is True
        assert env_kw["limit"] == 5
        assert env_kw["offset"] == 2

    @pytest.mark.asyncio
    async def test_summary_returns_no_rows(self, tool_fns, mock_ctx):
        resp, _, _ = await _gse_call(tool_fns, mock_ctx, summary=True)
        assert resp.results == []
        assert resp.returned == 0
        assert resp.by_background_mode

    @pytest.mark.asyncio
    async def test_value_error_to_tool_error(self, tool_fns, mock_ctx):
        with patch("multiomics_explorer.mcp_server.tools.api.gene_set_enrichment",
                   side_effect=ValueError("gene_sets must not be empty")):
            with pytest.raises(ToolError, match="gene_sets must not be empty"):
                await tool_fns[_GSE_TOOL](
                    mock_ctx, organism="MED4", experiment_ids=["e1"],
                    gene_sets={})


class TestEnrichmentWrappersBackgroundModeSurface:
    """pathway_enrichment: background default 'auto', p_adjust_across
    'terms' | 'tables'; cluster_enrichment: p_adjust_across 'terms' |
    'clusters'; both: row background_mode + envelope by_background_mode."""

    def test_pathway_background_default_auto(self, tool_fns):
        sig = _inspect_gse.signature(tool_fns["pathway_enrichment"])
        assert sig.parameters["background"].default == "auto"

    def test_pathway_p_adjust_across(self, tool_fns):
        sig = _inspect_gse.signature(tool_fns["pathway_enrichment"])
        assert sig.parameters["p_adjust_across"].default == "terms"
        hint = str(_typing_gse.get_type_hints(
            tool_fns["pathway_enrichment"], include_extras=True)["p_adjust_across"])
        assert "tables" in hint and "terms" in hint
        assert "clusters" not in hint

    def test_cluster_p_adjust_across(self, tool_fns):
        sig = _inspect_gse.signature(tool_fns["cluster_enrichment"])
        assert sig.parameters["p_adjust_across"].default == "terms"
        hint = str(_typing_gse.get_type_hints(
            tool_fns["cluster_enrichment"], include_extras=True)["p_adjust_across"])
        assert "clusters" in hint and "terms" in hint
        assert "tables" not in hint

    def test_cluster_background_default_unchanged(self, tool_fns):
        sig = _inspect_gse.signature(tool_fns["cluster_enrichment"])
        assert sig.parameters["background"].default == "cluster_union"

    @pytest.mark.parametrize("tool", ["pathway_enrichment", "cluster_enrichment"])
    def test_row_and_envelope_fields(self, tool_fns, tool):
        resp = _gse_resp_model(tool_fns, tool)
        assert "by_background_mode" in resp.model_fields
        row = _gse_row_model(tool_fns, tool)
        assert "background_mode" in row.model_fields
        assert row.model_fields["background_mode"].description

    @pytest.mark.asyncio
    async def test_pathway_forwards_p_adjust_across_and_auto(
            self, tool_fns, mock_ctx):
        result = TestEnrichmentDefaults._bare_result("pathway")
        captured = {}

        def fake(**kwargs):
            captured.update(kwargs)
            return result

        with patch("multiomics_explorer.mcp_server.tools.api.pathway_enrichment",
                   side_effect=fake):
            await tool_fns["pathway_enrichment"](
                mock_ctx, organism="MED4", experiment_ids=["exp1"],
                ontology="cyanorak_role", level=1, p_adjust_across="tables")
        assert captured["p_adjust_across"] == "tables"
        assert captured["background"] == "auto"

    @pytest.mark.asyncio
    async def test_cluster_forwards_p_adjust_across(self, tool_fns, mock_ctx):
        result = TestEnrichmentDefaults._bare_result("cluster")
        captured = {}

        def fake(**kwargs):
            captured.update(kwargs)
            return result

        with patch("multiomics_explorer.mcp_server.tools.api.cluster_enrichment",
                   side_effect=fake):
            await tool_fns["cluster_enrichment"](
                mock_ctx, analysis_id="ca:1", organism="MED4",
                ontology="cyanorak_role", level=1, p_adjust_across="clusters")
        assert captured["p_adjust_across"] == "clusters"
