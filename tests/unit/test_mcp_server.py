"""P3: Tests for MCP server lifespan, KGContext, and doc resources — no Neo4j needed."""

import asyncio
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from multiomics_explorer.mcp_server.server import KGContext, lifespan, mcp


def _all_resource_uris() -> list[str]:
    """Ordered list of every registered resource URI (registration order).

    `mcp._local_provider` stores components in a plain dict, which preserves
    insertion order — the same pattern the existing async doc-resource tests
    in this module use (`mcp._local_provider._list_resources()`), just
    wrapped sync so plain (non-async) tests can call it.
    """
    async def _list() -> list[str]:
        resources = await mcp._local_provider._list_resources()
        return [str(r.uri) for r in resources]

    return asyncio.run(_list())


class TestKGContext:
    def test_holds_connection(self):
        """KGContext dataclass should store the connection reference."""
        mock_conn = MagicMock()
        ctx = KGContext(conn=mock_conn, kg_compat_report={"verdict": "ok"})
        assert ctx.conn is mock_conn

    def test_holds_compat_report(self):
        """KGContext dataclass should store the kg_compat_report reference."""
        mock_conn = MagicMock()
        report = {"verdict": "ok", "summary": "all good"}
        ctx = KGContext(conn=mock_conn, kg_compat_report=report)
        assert ctx.kg_compat_report is report


_FAKE_REPORT = {"verdict": "ok", "summary": "KG matches", "kg": {}, "asserts": []}


class TestLifespan:
    @pytest.mark.asyncio
    async def test_creates_and_closes_connection(self):
        """Lifespan should create a GraphConnection, yield it, then close."""
        mock_conn = MagicMock()
        mock_conn.verify_connectivity.return_value = True

        with patch(
            "multiomics_explorer.mcp_server.server.GraphConnection",
            return_value=mock_conn,
        ), patch(
            "multiomics_explorer.mcp_server.server.get_settings",
            return_value=MagicMock(),
        ), patch(
            "multiomics_explorer.mcp_server.server.kg_release_info",
            return_value=_FAKE_REPORT,
        ):
            mock_server = MagicMock()
            async with lifespan(mock_server) as ctx:
                assert isinstance(ctx, KGContext)
                assert ctx.conn is mock_conn
                assert ctx.kg_compat_report is _FAKE_REPORT

            mock_conn.close.assert_called_once()

    @pytest.mark.asyncio
    async def test_compat_report_cached_on_context(self):
        """Lifespan should cache the kg_release_info report on KGContext."""
        mock_conn = MagicMock()
        mock_conn.verify_connectivity.return_value = True
        custom_report = {"verdict": "warn", "summary": "minor mismatch", "kg": {}, "asserts": []}

        with patch(
            "multiomics_explorer.mcp_server.server.GraphConnection",
            return_value=mock_conn,
        ), patch(
            "multiomics_explorer.mcp_server.server.get_settings",
            return_value=MagicMock(),
        ), patch(
            "multiomics_explorer.mcp_server.server.kg_release_info",
            return_value=custom_report,
        ):
            async with lifespan(MagicMock()) as ctx:
                assert ctx.kg_compat_report["verdict"] == "warn"

    @pytest.mark.asyncio
    async def test_compat_report_falls_back_on_exception(self):
        """Lifespan should cache a fallback report when kg_release_info raises."""
        mock_conn = MagicMock()
        mock_conn.verify_connectivity.return_value = True

        with patch(
            "multiomics_explorer.mcp_server.server.GraphConnection",
            return_value=mock_conn,
        ), patch(
            "multiomics_explorer.mcp_server.server.get_settings",
            return_value=MagicMock(),
        ), patch(
            "multiomics_explorer.mcp_server.server.kg_release_info",
            side_effect=RuntimeError("boom"),
        ), patch(
            "multiomics_explorer.mcp_server.server._get_explorer_version",
            return_value="0.0.0",
        ):
            async with lifespan(MagicMock()) as ctx:
                assert ctx.kg_compat_report["verdict"] == "unknown"
                assert "boom" in ctx.kg_compat_report["summary"]

    @pytest.mark.asyncio
    async def test_raises_when_neo4j_unreachable(self):
        """Lifespan should raise RuntimeError if Neo4j is unreachable."""
        mock_conn = MagicMock()
        mock_conn.verify_connectivity.return_value = False

        with patch(
            "multiomics_explorer.mcp_server.server.GraphConnection",
            return_value=mock_conn,
        ), patch(
            "multiomics_explorer.mcp_server.server.get_settings",
            return_value=MagicMock(neo4j_uri="bolt://localhost:7687"),
        ):
            with pytest.raises(RuntimeError, match="Cannot connect"):
                async with lifespan(MagicMock()):
                    pass


# --- Documentation resources ---

_SKILLS_DIR = (
    Path(__file__).resolve().parent.parent.parent
    / "multiomics_explorer" / "skills" / "multiomics-kg-guide" / "references"
)

# Expected resources derived from doc files on disk
_EXPECTED_TOOL_RESOURCES = {
    f"docs://tools/{p.stem}" for p in (_SKILLS_DIR / "tools").glob("*.md")
}
# llm-review 2b.4 D2/D1: full-length tool pages (references/tools/full/*.md)
# served at docs://tools/{name}/full, one per brief page.
_EXPECTED_TOOL_FULL_RESOURCES = {
    f"docs://tools/{p.stem}/full" for p in (_SKILLS_DIR / "tools" / "full").glob("*.md")
}
# llm-review 2b.4 D1: docs://index — directory of every docs:// page.
_EXPECTED_INDEX_RESOURCE = {"docs://index"}
_EXPECTED_ANALYSIS_RESOURCES = {
    f"docs://analysis/{p.stem}" for p in (_SKILLS_DIR / "analysis").glob("*.md")
}
_EXPECTED_GUIDE_RESOURCES = {
    f"docs://guide/{p.stem}" for p in (_SKILLS_DIR / "guide").glob("*.md")
}
# Example scripts served explicitly (not auto-discovered from .md files)
_EXPECTED_EXAMPLE_RESOURCES = {
    "docs://examples/pathway_enrichment.py",
    "docs://examples/metabolites.py",
    # PR 3b: ontology_terms.py joins the served examples.
    "docs://examples/ontology_terms.py",
    "docs://examples/annotation_evidence.py",
}
# PR 3b: per-ontology reference (generated) served at docs://ontologies/{key}
_EXPECTED_ONTOLOGY_RESOURCES = {
    f"docs://ontologies/{p.stem}" for p in (_SKILLS_DIR / "ontologies").glob("*.md")
}
_EXPECTED_RESOURCES = (
    _EXPECTED_TOOL_RESOURCES
    | _EXPECTED_TOOL_FULL_RESOURCES
    | _EXPECTED_INDEX_RESOURCE
    | _EXPECTED_ANALYSIS_RESOURCES
    | _EXPECTED_GUIDE_RESOURCES
    | _EXPECTED_EXAMPLE_RESOURCES
    | _EXPECTED_ONTOLOGY_RESOURCES
)


class TestDocResources:
    @pytest.mark.asyncio
    async def test_no_resource_templates(self):
        """All doc resources should be static, not templates."""
        templates = await mcp._local_provider._list_resource_templates()
        doc_templates = [
            t for t in templates
            if str(t.uriTemplate).startswith("docs://")
        ]
        assert doc_templates == [], (
            f"Doc resources should be static, not templates: {doc_templates}"
        )

    @pytest.mark.asyncio
    async def test_all_doc_files_registered(self):
        """Every .md file in tools/ and analysis/ dirs has a static resource."""
        resources = await mcp._local_provider._list_resources()
        registered_uris = {str(r.uri) for r in resources}
        missing = _EXPECTED_RESOURCES - registered_uris
        assert not missing, f"Doc files without resources: {missing}"

    @pytest.mark.asyncio
    async def test_no_extra_resources(self):
        """No stale resources pointing to non-existent doc files."""
        resources = await mcp._local_provider._list_resources()
        registered_uris = {
            str(r.uri) for r in resources
            if str(r.uri).startswith("docs://")
        }
        extra = registered_uris - _EXPECTED_RESOURCES
        assert not extra, f"Resources without doc files: {extra}"

    @pytest.mark.asyncio
    async def test_resource_count(self):
        """Sanity check: at least 20 tool docs + 3 analysis docs."""
        resources = await mcp._local_provider._list_resources()
        doc_resources = [
            r for r in resources
            if str(r.uri).startswith("docs://")
        ]
        assert len(doc_resources) >= 23

    @pytest.mark.asyncio
    async def test_resources_return_content(self):
        """Each registered doc resource returns non-empty content."""
        for uri in sorted(_EXPECTED_RESOURCES):
            resource = await mcp._local_provider.get_resource(uri)
            content = await resource.read()
            assert content, f"Empty content for {uri}"


class TestOntologyDocResources:
    """PR 3b: `_DOC_DIRS` gains docs://ontologies (design §9)."""

    def test_doc_dirs_registers_ontologies(self):
        from multiomics_explorer.mcp_server.server import _DOC_DIRS
        assert "docs://ontologies" in _DOC_DIRS
        doc_dir, desc = _DOC_DIRS["docs://ontologies"]
        assert doc_dir == _SKILLS_DIR / "ontologies"
        assert "{stem}" in desc

    @pytest.mark.asyncio
    async def test_index_and_all_17_keys_registered(self):
        from multiomics_explorer.kg.queries_lib import ONTOLOGY_CONFIG
        resources = await mcp._local_provider._list_resources()
        uris = {str(r.uri) for r in resources}
        assert "docs://ontologies/index" in uris
        missing = {f"docs://ontologies/{k}" for k in ONTOLOGY_CONFIG} - uris
        assert not missing, missing

    @pytest.mark.asyncio
    async def test_ontology_terms_example_registered(self):
        resources = await mcp._local_provider._list_resources()
        uris = {str(r.uri) for r in resources}
        assert "docs://examples/ontology_terms.py" in uris

    @pytest.mark.asyncio
    async def test_ontology_resources_return_content(self):
        resource = await mcp._local_provider.get_resource("docs://ontologies/merops")
        content = await resource.read()
        assert "MeropsFamily" in content


# --- llm-review 2b.4 D1/D5: docs://index, /full pages, size-aware instructions ---


def test_docs_index_registered_and_fresh():
    uris = _all_resource_uris()
    assert "docs://index" in uris
    index_text = (_SKILLS_DIR / "index.md").read_text(encoding="utf-8")
    for uri in uris:
        if uri.startswith("docs://") and uri != "docs://index":
            assert uri in index_text, f"{uri} missing from docs://index"


def test_full_tool_pages_registered():
    uris = _all_resource_uris()
    briefs = [u for u in uris if u.startswith("docs://tools/") and not u.endswith("/full")]
    fulls = [u for u in uris if u.startswith("docs://tools/") and u.endswith("/full")]
    assert len(briefs) == len(fulls) == 45  # 42 → 43: kegg_module_completeness; 43 → 44: de_table_qc; 44 → 45: gene_set_enrichment


def test_resource_order_guides_first():
    uris = [u for u in _all_resource_uris() if u.startswith("docs://")]
    assert uris[0] == "docs://index"
    assert uris.index("docs://guide/start_here") < uris.index("docs://tools/resolve_gene")


def test_instructions_mention_index_and_summary_habit():
    from multiomics_explorer.mcp_server.server import mcp as _mcp

    assert "docs://index" in _mcp.instructions
    assert "summary=True" in _mcp.instructions
