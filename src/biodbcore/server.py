import functools
import time

import anyio
import anyio.from_thread
import anyio.to_thread
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.types import CallToolResult, TextContent

from . import __version__, toolset
from .errors import BioDbCoReError
from .http import Client

PROGRESS_INTERVAL = 0.5


def build_server(*, client=None, sources=None, resolver=None):
    client = client or Client()
    server = MCPServer("biodbcore", version=__version__, log_level=None)

    @server.tool(name="find_data", description=toolset.FIND_DESCRIPTION, structured_output=False)
    async def find_data(
        kind: str | None = None,
        organism: str | None = None,
        taxonomy_id: int | None = None,
        accession: str | None = None,
        filters: dict[str, str | int | float | bool] | None = None,
        max_results: int = 10,
    ) -> dict | CallToolResult:
        return await _in_thread(
            toolset.find_data,
            kind=kind,
            organism=organism,
            taxonomy_id=taxonomy_id,
            accession=accession,
            filters=filters,
            max_results=max_results,
            client=client,
            sources=sources,
            resolver=resolver,
        )

    @server.tool(name="fetch_data", description=toolset.FETCH_DESCRIPTION, structured_output=False)
    async def fetch_data(item: str, ctx: Context, subfolder: str | None = None, max_bytes: int | str | None = None) -> dict:
        files = {}
        sent = {"at": 0.0, "done": 0}

        def progress(name, done, total):
            anyio.from_thread.check_cancelled()
            files[name] = (done, total)
            overall = sum(d for d, _ in files.values())
            sizes = [t for _, t in files.values()]
            now = time.monotonic()
            if overall > sent["done"] and (now - sent["at"] >= PROGRESS_INTERVAL or done == total):
                sent["at"], sent["done"] = now, overall
                anyio.from_thread.run(ctx.report_progress, overall, None if None in sizes else sum(sizes), name)

        return await _in_thread(
            toolset.fetch_data,
            item,
            subfolder=subfolder,
            max_bytes=max_bytes,
            progress=progress,
            client=client,
            sources=sources,
        )

    @server.tool(name="list_sources", description=toolset.SOURCES_DESCRIPTION, structured_output=False)
    async def list_sources() -> dict:
        return toolset.list_sources(sources)

    return server


async def _in_thread(function, *args, **kwargs):
    try:
        return await anyio.to_thread.run_sync(functools.partial(function, *args, **kwargs))
    except BioDbCoReError as error:
        return CallToolResult(content=[TextContent(type="text", text=str(error))], is_error=True)


def serve():
    build_server().run("stdio")
