import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "public" / "index.html").read_text()
CSS = (ROOT / "public" / "styles.css").read_text()
JS = (ROOT / "public" / "app.js").read_text()


class StaticAssetTests(unittest.TestCase):
    def test_page_has_all_controls_and_live_surfaces(self):
        required = {
            "requestCount",
            "spansPerRequest",
            "rolloutPercent",
            "batchSize",
            "traceOverrideEnabled",
            "overrideIncludesPath",
            "prefixEnabled",
            "route-board",
            "payload-json",
        }
        for element_id in required:
            self.assertIn(f'id="{element_id}"', HTML)

    def test_runtime_assets_are_local_and_dependency_free(self):
        sources = re.findall(r'(?:src|href)="([^"]+)"', HTML)
        executable_assets = [item for item in sources if item.endswith((".js", ".css"))]
        self.assertEqual(executable_assets, ["/styles.css", "/app.js"])
        self.assertNotIn("innerHTML", JS)
        self.assertNotIn("fetch(\"http", JS)

    def test_responsive_and_motion_preferences_are_implemented(self):
        self.assertIn("@media (max-width: 1120px)", CSS)
        self.assertIn("@media (max-width: 780px)", CSS)
        self.assertIn("@media (prefers-reduced-motion: reduce)", CSS)

    def test_payload_tabs_expose_accessible_state(self):
        self.assertIn('role="tablist"', HTML)
        self.assertIn('aria-selected="true"', HTML)
        self.assertIn('tab.setAttribute("aria-selected"', JS)


if __name__ == "__main__":
    unittest.main()
