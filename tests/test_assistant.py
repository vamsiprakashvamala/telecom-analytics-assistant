"""Unit tests (stdlib unittest — no extra deps).

Run: python -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import guardrails  # noqa: E402
import sqlgen  # noqa: E402
from retriever import Retriever  # noqa: E402


class TestGuardrails(unittest.TestCase):
    def test_allows_plain_select(self):
        ok, _, cleaned = guardrails.validate_sql(
            "SELECT Contract, COUNT(*) AS n FROM customers GROUP BY Contract")
        self.assertTrue(ok)
        self.assertIn("LIMIT 100", cleaned)

    def test_blocks_delete(self):
        ok, reason, _ = guardrails.validate_sql("DELETE FROM customers WHERE Churn = 'Yes'")
        self.assertFalse(ok)

    def test_blocks_stacked_statements(self):
        ok, _, _ = guardrails.validate_sql(
            "SELECT COUNT(*) FROM customers; DROP TABLE customers")
        self.assertFalse(ok)

    def test_blocks_unknown_table(self):
        ok, _, _ = guardrails.validate_sql("SELECT * FROM secrets")
        self.assertFalse(ok)

    def test_blocks_unknown_column(self):
        ok, _, _ = guardrails.validate_sql("SELECT password FROM customers")
        self.assertFalse(ok)

    def test_blocks_customerid_dump(self):
        ok, _, _ = guardrails.validate_sql(
            "SELECT customerID, MonthlyCharges FROM customers")
        self.assertFalse(ok)

    def test_allows_count_distinct_customerid(self):
        ok, _, _ = guardrails.validate_sql(
            "SELECT COUNT(DISTINCT customerID) AS n FROM customers")
        self.assertTrue(ok)

    def test_blocks_group_by_customerid(self):
        ok, _, _ = guardrails.validate_sql(
            "SELECT customerID, COUNT(*) FROM customers GROUP BY customerID")
        self.assertFalse(ok)

    def test_clamps_excessive_limit(self):
        ok, _, cleaned = guardrails.validate_sql(
            "SELECT Contract FROM customers LIMIT 99999")
        self.assertTrue(ok)
        self.assertIn("LIMIT 1000", cleaned)

    def test_readonly_execution(self):
        cols, rows = guardrails.execute_readonly(
            "SELECT COUNT(*) AS n FROM customers")
        self.assertEqual(rows[0][0], 7043)


class TestSqlGen(unittest.TestCase):
    def plan_sql(self, q):
        p = sqlgen.plan(q, [])
        self.assertIsNotNone(p.sql, f"no SQL planned for: {q}")
        ok, reason, cleaned = guardrails.validate_sql(p.sql)
        self.assertTrue(ok, f"guardrails rejected generated SQL: {reason}")
        return p, cleaned

    def test_overall_churn_rate(self):
        p, sql = self.plan_sql("What is the overall churn rate?")
        self.assertEqual(p.kind, "scalar")
        self.assertIn("AVG(CASE WHEN Churn = 'Yes'", sql)

    def test_ranking_by_contract(self):
        p, sql = self.plan_sql("Which contract type has the highest churn rate?")
        self.assertEqual(p.dimension_key, "contract")
        self.assertIn("ORDER BY churn_rate DESC", sql)

    def test_lowest_ranking(self):
        p, sql = self.plan_sql("Which internet service type has the lowest churn?")
        self.assertIn("ORDER BY churn_rate ASC", sql)

    def test_share_template(self):
        p, _ = self.plan_sql("What share of churned customers had tenure under 12 months?")
        self.assertEqual(p.kind, "share")

    def test_whatif_template(self):
        p, _ = self.plan_sql(
            "If month-to-month churn dropped to the one-year-contract rate, "
            "how many fewer customers would churn?")
        self.assertEqual(p.kind, "whatif")

    def test_quartile_template(self):
        p, sql = self.plan_sql("How does churn vary by monthly-charge quartile?")
        self.assertEqual(p.kind, "quartile")
        self.assertIn("NTILE(4)", sql)

    def test_top_n_min_base(self):
        p, sql = self.plan_sql(
            "List the top 5 customer segments (contract x internet) by churn "
            "rate, minimum 100 customers.")
        self.assertIn("HAVING COUNT(*) >= 100", sql)
        self.assertIn("LIMIT 5", sql)

    def test_mutation_refused(self):
        p = sqlgen.plan("Delete all churned customers", [])
        self.assertEqual(p.kind, "refusal")

    def test_doc_question(self):
        p = sqlgen.plan("How is churn rate defined?",
                        [{"metric_id": "churn_rate"}])
        self.assertEqual(p.kind, "doc")

    def test_ticket_join(self):
        p, sql = self.plan_sql(
            "Do churned customers raise more support tickets per customer "
            "than retained customers?")
        self.assertIn("LEFT JOIN support_tickets", sql)

    def test_addon_restriction(self):
        p, sql = self.plan_sql(
            "How does churn differ for customers with tech support vs without?")
        self.assertIn("InternetService != 'No'", sql)


class TestRetriever(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.retriever = Retriever()

    def test_churn_rate_top1(self):
        hits = self.retriever.search("What is the overall churn rate?", k=3)
        self.assertEqual(hits[0]["metric_id"], "churn_rate")

    def test_revenue_at_risk_top1(self):
        hits = self.retriever.search("What does revenue at risk mean?", k=3)
        self.assertEqual(hits[0]["metric_id"], "revenue_at_risk")

    def test_tickets_retrieved(self):
        hits = self.retriever.search(
            "Which ticket category has the longest average resolution time?", k=3)
        self.assertIn("support_tickets", [h["metric_id"] for h in hits])

    def test_doc_fragment_available(self):
        doc = self.retriever.get("churn_rate")
        self.assertIn("AVG(CASE WHEN Churn", doc["meta"]["sql_fragment"])


if __name__ == "__main__":
    unittest.main()
