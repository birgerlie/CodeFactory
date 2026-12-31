import os
import sys
import tempfile
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import mcp_server


class TestRegistration(IsolatedAsyncioTestCase):
    async def test_stdio_matches_web(self):
        web = mcp_server.mcp_app()
        expected = await web.list_tools()
        self.assertEqual(len(expected), 22)
        self.assertNotIn("decide_objective_change", {tool.name for tool in expected})
        with tempfile.TemporaryDirectory() as root:
            params = StdioServerParameters(
                command=sys.executable,
                args=["factory.py", "serve"],
                env={**os.environ, "FACTORY_HOME": root},
            )
            async with (
                stdio_client(params) as streams,
                ClientSession(*streams) as session,
            ):
                await session.initialize()
                self.assertEqual((await session.list_tools()).tools, expected)
                prompt = await session.get_prompt(
                    "factory", {"workflow": "integrasjon"}
                )
                self.assertIn("Brownfield", prompt.messages[0].content.text)

    async def test_repository_prompts_use_local_cards(self):
        app = mcp_server.mcp_app()
        for name in [
            "onboard",
            "understand",
            "conventions",
            "patterns",
            "references",
            "impact",
            "consistency",
            "refresh",
            "health",
        ]:
            prompt = await app.get_prompt("factory", {"workflow": name})
            self.assertTrue(
                prompt.messages[0].content.text.endswith(
                    mcp_server.library("flows/" + name)
                )
            )

    async def test_bridge_keeps_library_and_catalog_local(self):
        remote = {"url": "https://example.invalid", "token": "synthetic"}
        app = mcp_server.mcp_app(remote)
        with patch("bridge.invoke", new_callable=AsyncMock, return_value=[]) as proxy:
            await app.call_tool("library", {"path": "engineering/index"})
            await app.call_tool("catalog", {})
            proxy.assert_not_awaited()
            await app.call_tool("board", {"project": "Felles"})
            proxy.assert_awaited_once_with(remote, "board", {"project": "Felles"})
