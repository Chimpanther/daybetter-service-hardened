"""Static guardrails for network, secrets and dependency boundaries."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).parents[1]
COMPONENT = ROOT / "custom_components" / "daybetter_services"


class StaticSecurityTests(unittest.TestCase):
    def test_component_has_no_non_allowlisted_network_origin_or_old_domain(self):
        text = "\n".join(path.read_text() for path in COMPONENT.rglob("*.py"))
        self.assertNotIn("cloud.v2.dbiot.link", text)
        self.assertNotIn("http://", text)
        origins = re.findall(r"https?://[^\s\"']+", text)
        self.assertTrue(all(origin.startswith("https://a.dbiot.org/") for origin in origins))

    def test_all_http_calls_pin_timeouts_and_disable_redirects(self):
        api = ast.parse((COMPONENT / "api.py").read_text())
        post_calls = [
            node for node in ast.walk(api)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "post"
        ]
        self.assertEqual(len(post_calls), 1)
        kwargs = {item.arg: item.value for item in post_calls[0].keywords}
        self.assertIsInstance(kwargs["allow_redirects"], ast.Constant)
        self.assertIs(kwargs["allow_redirects"].value, False)
        self.assertEqual(ast.unparse(kwargs["timeout"]), "REQUEST_TIMEOUT")

    def test_runtime_manifest_has_no_external_dependencies_and_matches_folder(self):
        manifest = json.loads((COMPONENT / "manifest.json").read_text())
        self.assertEqual(manifest["domain"], COMPONENT.name)
        self.assertEqual(manifest["requirements"], [])
        hacs = json.loads((ROOT / "hacs.json").read_text())
        self.assertEqual(hacs["homeassistant"], "2026.11.3")

    def test_user_config_flow_prevents_duplicate_daybetter_accounts(self):
        flow = ast.parse((COMPONENT / "config_flow.py").read_text())
        config_flow = next(
            node for node in flow.body
            if isinstance(node, ast.ClassDef) and node.name == "DayBetterConfigFlow"
        )
        user_step = next(
            node for node in config_flow.body
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "async_step_user"
        )
        calls = [
            node.func.attr for node in ast.walk(user_step)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        ]
        self.assertIn("async_set_unique_id", calls)
        self.assertIn("_abort_if_unique_id_configured", calls)

    def test_component_has_no_embedded_credential_patterns_or_raw_api_logging(self):
        for path in COMPONENT.rglob("*.py"):
            text = path.read_text()
            for pattern in (r"gh[pousr]_[A-Za-z0-9]{20,}", r"sk-[A-Za-z0-9]{20,}", r"eyJ[A-Za-z0-9_-]{30,}"):
                self.assertIsNone(re.search(pattern, text), f"credential-like value in {path}")
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                    continue
                if node.func.attr in {"debug", "info", "warning", "error", "exception"}:
                    args = " ".join(ast.unparse(arg) for arg in node.args).lower()
                    self.assertNotRegex(args, r"token|credential|response|headers|payload|password")


if __name__ == "__main__":
    unittest.main()
