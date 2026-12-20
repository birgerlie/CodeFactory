"""Keep the local skill transport while using the same Railway graph from both clients."""

import inspect
import json
from functools import wraps

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def invoke(cfg, name, args):
    if not cfg["url"].startswith("https://"):
        raise ValueError("HTTPS required")
    async with (
        httpx.AsyncClient(
            headers={"Authorization": "Bearer " + cfg["token"]},
            timeout=25,
            follow_redirects=False,
        ) as http,
        streamable_http_client(cfg["url"] + "/mcp", http_client=http) as (
            read,
            write,
            _,
        ),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        res = await client.call_tool(name, args)
        if res.isError:
            raise ValueError(res.content[0].text)
        data = res.structuredContent
        if data is None:
            return json.loads(res.content[0].text)
        return data["result"] if list(data) == ["result"] else data


def proxy(fn, cfg):
    @wraps(fn)
    async def run(*args, **kwargs):
        return await invoke(
            cfg, fn.__name__, inspect.signature(fn).bind(*args, **kwargs).arguments
        )

    return run
