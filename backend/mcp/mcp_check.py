"""Exercise the MCP protocol against a synthetic local PerX endpoint."""
from __future__ import annotations

import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import server


class FakePerX(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def _respond(self, body, status=200):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Authorization") != "Bearer synthetic-token":
            return self._respond({}, 401)
        return self._respond({"id": "synthetic-claim", "stato_corrente": "aperto"})

    def do_POST(self):
        if self.headers.get("Authorization") != "Bearer synthetic-token":
            return self._respond({}, 401)
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        return self._respond({"id": "synthetic-question", "claim_id": "synthetic-claim", "status": "open", "received": data}, 201)


class MCPRoundTripTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), FakePerX)
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join()

    async def test_capabilities_and_questions(self):
        env = dict(os.environ, PERX_AGENT_TOKEN="synthetic-token", PERX_AGENT_API_URL=f"http://127.0.0.1:{self.http.server_port}/api/v1")
        params = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).with_name("server.py"))], env=env)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                self.assertEqual({tool.name for tool in tools.tools}, {"perx_get_delegated_claim", "perx_open_question"})
                claim = await session.call_tool("perx_get_delegated_claim", {})
                self.assertFalse(claim.isError)
                self.assertEqual(claim.structuredContent["id"], "synthetic-claim")
                result = await session.call_tool("perx_open_question", {"question": {"description": "Verificare il documento"}})
                self.assertFalse(result.isError)
                self.assertEqual(result.structuredContent["received"]["description"], "Verificare il documento")
                invalid = await session.call_tool("perx_open_question", {"question": {"description": ""}})
                self.assertTrue(invalid.isError)

    async def test_expired_delegation_is_reported(self):
        env = dict(os.environ, PERX_AGENT_TOKEN="expired", PERX_AGENT_API_URL=f"http://127.0.0.1:{self.http.server_port}/api/v1")
        params = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).with_name("server.py"))], env=env)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool("perx_get_delegated_claim", {})
                self.assertTrue(result.isError)
                self.assertIn("scaduta", result.content[0].text)

    def test_refuses_remote_cleartext_and_missing_token(self):
        with patch.dict(os.environ, {"PERX_AGENT_TOKEN": "synthetic-token", "PERX_AGENT_API_URL": "http://example.test/api/v1"}, clear=True):
            with self.assertRaises(ValueError):
                server._configuration()
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                server._configuration()


if __name__ == "__main__":
    unittest.main()
