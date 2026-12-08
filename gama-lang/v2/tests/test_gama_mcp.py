"""Offline tests for the gama-l MCP server (``gama_mcp.py``).

No network and no model endpoint: every case runs against a temporary ``.gm``
file and the local ``gamal2`` checker/interpreter. The proof program in
:meth:`TestGamaRun.test_proof_program_runs` writes and verifies a receipt, which
needs no I/O beyond the file itself.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import unittest

import gama_mcp


def _write(directory: str, name: str, source: str) -> str:
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(source)
    return path


class TestGamaCheck(unittest.TestCase):
    def test_valid_file_is_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "hello.gm", 'print "hi"\n')
            result = gama_mcp.gama_check(path)
        self.assertTrue(result["ok"])
        self.assertEqual(result["errors"], [])

    def test_type_error_is_e_type_with_position(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "bad.gm", 'let x: Int = "hello"\n')
            result = gama_mcp.gama_check(path)
        self.assertFalse(result["ok"])
        self.assertEqual(len(result["errors"]), 1)
        error = result["errors"][0]
        self.assertEqual(error["code"], "E_TYPE")
        self.assertGreaterEqual(error["line"], 1)
        self.assertGreaterEqual(error["col"], 1)
        self.assertTrue({"code", "kind", "message", "line", "col"} <= set(error))

    def test_syntax_error_is_e_syntax(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "syntax.gm", "let x =\n")
            result = gama_mcp.gama_check(path)
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "E_SYNTAX")

    def test_missing_path_is_error_not_exception(self) -> None:
        result = gama_mcp.gama_check("")
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "E_INPUT")


class TestGamaSchema(unittest.TestCase):
    def test_surface_has_version_and_keywords(self) -> None:
        result = gama_mcp.gama_schema()
        self.assertIn("version", result)
        self.assertIsInstance(result["keywords"], list)
        self.assertIn("let", result["keywords"])
        self.assertTrue(result["ok"])

    def test_file_symbols_are_reported(self) -> None:
        source = (
            "record Invoice {\n  total: Decimal\n}\n\n"
            "enum State {\n  Open,\n  Closed\n}\n\n"
            "fn add(a: Int, b: Int) -> Int {\n  return a + b\n}\n\n"
            "print add(1, 2)\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "symbols.gm", source)
            result = gama_mcp.gama_schema(path)
        self.assertTrue(result["ok"])
        self.assertIn("file", result)
        self.assertEqual(result["file"]["records"][0]["name"], "Invoice")
        self.assertEqual(result["file"]["enums"][0]["name"], "State")
        self.assertEqual(result["file"]["functions"][0]["name"], "add")

    def test_bad_path_returns_error_object(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = gama_mcp.gama_schema(os.path.join(tmp, "absent.gm"))
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "E_SCHEMA")
        # Surface is still usable for recovery.
        self.assertIn("version", result)
        self.assertIn("keywords", result)


class TestGamaRun(unittest.TestCase):
    def test_proof_program_runs(self) -> None:
        source = (
            "prove doc.posted {\n"
            '  invoice: "MOCK-2026-001",\n'
            "  total: 117.00\n"
            "}\n"
            "verify doc.posted\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "proof.gm", source)
            result = gama_mcp.gama_run(path)
        self.assertTrue(result["ok"], msg=result.get("stderr"))
        self.assertEqual(result["returncode"], 0)
        self.assertIn('"ok": true', result["stdout"])
        self.assertTrue({"ok", "returncode", "stdout", "stderr"} <= set(result))

    def test_path_validation(self) -> None:
        result = gama_mcp.gama_run(None)  # type: ignore[arg-type]
        self.assertFalse(result["ok"])
        self.assertEqual(result["returncode"], -1)
        self.assertEqual(result["errors"][0]["code"], "E_INPUT")

    def test_bad_timeout_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "hello.gm", 'print "hi"\n')
            result = gama_mcp.gama_run(path, timeout_s=0)
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "E_INPUT")


class TestGamaVersion(unittest.TestCase):
    def test_version_is_string(self) -> None:
        result = gama_mcp.gama_version()
        self.assertIn("version", result)
        self.assertIsInstance(result["version"], str)
        self.assertTrue(result["version"])


class TestServerSurface(unittest.TestCase):
    EXPECTED = {"gama_check", "gama_schema", "gama_run", "gama_version", "gama_wrap"}

    def test_exactly_four_tools_registered(self) -> None:
        if not hasattr(gama_mcp.mcp, "list_tools"):
            # The fallback JSON-RPC loop keeps its registry in TOOLS; that is checked below.
            self.skipTest("the mcp package is not installed; the raw loop exposes TOOLS")
        registered = {tool.name for tool in asyncio.run(gama_mcp.mcp.list_tools())}
        self.assertEqual(registered, self.EXPECTED)

    def test_registry_matches(self) -> None:
        self.assertEqual(set(gama_mcp.TOOLS), self.EXPECTED)

    def test_unknown_tool_rejected(self) -> None:
        result = gama_mcp.call_tool("gama_does_not_exist", {})
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "E_UNKNOWN_TOOL")

    def test_call_tool_routes_to_tool(self) -> None:
        result = gama_mcp.call_tool("gama_version", {})
        self.assertIn("version", result)


if __name__ == "__main__":
    unittest.main()
