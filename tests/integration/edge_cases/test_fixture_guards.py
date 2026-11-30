import pytest
from tests.integration.edge_cases import fixtures as fx


@pytest.mark.kg
class TestFixtureGuards:
    """Assert each fixture still has its degenerate property. A failure here
    means a KG rebuild changed the fixture's nature — re-pin it."""

    def test_genome_only_has_no_experiments(self, conn):
        rows = conn.execute_query(
            "MATCH (o:OrganismTaxon {preferred_name:$n}) "
            "RETURN coalesce(o.experiment_count,0) AS e, "
            "coalesce(o.gene_count,0) AS g",
            n=fx.GENOME_ONLY_ORGANISM,
        )
        assert rows, f"{fx.GENOME_ONLY_ORGANISM} no longer in KG"
        assert rows[0]["e"] == 0
        assert rows[0]["g"] > 0

    def test_expression_layer_empty_has_experiments_no_de(self, conn):
        # Degenerate property: has Experiment nodes but ZERO
        # Changes_expression_of edges. Assert that directly (not via an
        # omics-label proxy) so the guard is tied to the actual invariant.
        rows = conn.execute_query(
            "MATCH (o:OrganismTaxon {preferred_name:$n}) "
            "RETURN coalesce(o.experiment_count,0) AS e, "
            "EXISTS { (e:Experiment {organism_name:$n})"
            "-[:Changes_expression_of]->() } AS has_de",
            n=fx.EXPRESSION_LAYER_EMPTY_ORGANISM,
        )
        assert rows, f"{fx.EXPRESSION_LAYER_EMPTY_ORGANISM} no longer in KG"
        assert rows[0]["e"] > 0
        assert rows[0]["has_de"] is False

    def test_gene_no_de_has_no_expression_edge(self, conn):
        rows = conn.execute_query(
            "MATCH (g:Gene {locus_tag:$lt}) "
            "RETURN EXISTS { (:Experiment)-[:Changes_expression_of]->(g) } AS de",
            lt=fx.GENE_NO_DE,
        )
        assert rows, f"{fx.GENE_NO_DE} no longer in KG"
        assert rows[0]["de"] is False

    def test_unknown_ids_truly_absent(self, conn):
        rows = conn.execute_query(
            "RETURN EXISTS { (g:Gene {locus_tag:$lt}) } AS gene_exists",
            lt=fx.UNKNOWN_LOCUS,
        )
        assert rows[0]["gene_exists"] is False

    def test_no_expression_edge_has_null_time_point_order(self, conn):
        # gene_response_profile(group_by='timepoint') keys on
        # <experiment_id>|<time_point_order>; null orders would key as '|na'
        # (spec gene-response-profile-timepoint-paralog §2). Live: 0.
        rows = conn.execute_query(
            "MATCH (:Experiment)-[r:Changes_expression_of]->() "
            "WHERE r.time_point_order IS NULL RETURN count(r) AS n")
        assert rows[0]["n"] == 0

    def test_edge_time_point_orders_listed_on_experiment(self, conn):
        # Envelope group_totals UNWIND Experiment.time_point_orders; an edge
        # order missing from that list would be a response with no total.
        rows = conn.execute_query(
            "MATCH (e:Experiment)-[r:Changes_expression_of]->() "
            "WHERE r.time_point_order IS NOT NULL "
            "AND NOT r.time_point_order IN coalesce(e.time_point_orders, []) "
            "RETURN count(r) AS n")
        assert rows[0]["n"] == 0
