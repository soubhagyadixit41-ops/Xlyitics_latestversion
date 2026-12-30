import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class TestXLyticsV2Phase7UI(unittest.TestCase):
    """Deterministic checks for the XLYTICS presentation layer contracts."""

    def test_brand_and_conversion_surface(self) -> None:
        landing = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
        self.assertIn("XLYTICS", landing)
        self.assertIn("Your data. Clearer decisions.", landing)
        self.assertIn("Try Demo Dataset", landing)
        self.assertIn('id="workflow"', landing)
        self.assertIn('data-demo-id="sales"', landing)
        self.assertIn('data-demo-id="agriculture"', landing)
        self.assertIn('data-demo-id="customers"', landing)

    def test_dashboard_sections_and_frontend_error_regression(self) -> None:
        dashboard = (ROOT / "templates" / "dashboard.html").read_text(encoding="utf-8")
        frontend = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("XLYTICS", dashboard)
        for section in ("summary-section", "quality-section", "visualizations-section", "insights-section", "query-section"):
            self.assertIn(f'id="{section}"', dashboard)

        # xhr is valid only inside the upload callback; analytics responses use res.
        self.assertEqual(frontend.count("xhr.status"), 2)
        self.assertNotIn("else if (xhr.status === 401) {\n                resetUploadUI()", frontend.split("async function loadSummary", 1)[1])


if __name__ == "__main__":
    unittest.main()


