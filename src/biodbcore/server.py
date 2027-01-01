import functools
import time
from typing import Annotated

import anyio
import anyio.from_thread
import anyio.to_thread
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.types import CallToolResult, TextContent
from pydantic import Field

from . import __version__, toolset
from .errors import BioDbCoReError
from .http import Client

PROGRESS_INTERVAL = 0.5


def build_server(*, client=None, sources=None, resolver=None):
    client = client or Client()
    server = MCPServer("biodbcore", version=__version__, log_level=None)

    @server.tool(name="find_data", description=toolset.FIND_DESCRIPTION, structured_output=False)
    async def find_data(
        kind: Annotated[str | None, Field(description=toolset.ARGUMENTS["kind"])] = None,
        organism: Annotated[str | None, Field(description=toolset.ARGUMENTS["organism"])] = None,
        taxonomy_id: Annotated[int | None, Field(description=toolset.ARGUMENTS["taxonomy_id"])] = None,
        accession: Annotated[str | None, Field(description=toolset.ARGUMENTS["accession"])] = None,
        filters: Annotated[dict[str, str | int | float | bool] | None, Field(description=toolset.ARGUMENTS["filters"])] = None,
        max_results: Annotated[int | None, Field(description=toolset.ARGUMENTS["max_results"])] = None,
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
    async def fetch_data(
        item: Annotated[str, Field(description=toolset.ARGUMENTS["item"])],
        ctx: Context,
        subfolder: Annotated[str | None, Field(description=toolset.ARGUMENTS["subfolder"])] = None,
        max_bytes: Annotated[int | str | None, Field(description=toolset.ARGUMENTS["max_bytes"])] = None,
    ) -> dict | CallToolResult:
        sent = {"at": 0.0, "done": 0}

        def progress(name, done, total):
            anyio.from_thread.check_cancelled()
            now = time.monotonic()
            if done > sent["done"] and (now - sent["at"] >= PROGRESS_INTERVAL or done == total):
                sent["at"], sent["done"] = now, done
                anyio.from_thread.run(ctx.report_progress, done, total, name)

        return await _in_thread(
            toolset.fetch_data,
            item,
            subfolder=subfolder,
            max_bytes=max_bytes,
            progress=progress,
            client=client,
            sources=sources,
        )

    @server.tool(name="blast_local", description=toolset.BLAST_DESCRIPTION, structured_output=False)
    async def blast_local(
        database: Annotated[str, Field(description=toolset.ARGUMENTS["database"])],
        query: Annotated[str | None, Field(description=toolset.ARGUMENTS["query"])] = None,
        sequence: Annotated[str | None, Field(description=toolset.ARGUMENTS["sequence"])] = None,
        max_hits: Annotated[int | None, Field(description=toolset.ARGUMENTS["max_hits"])] = None,
        evalue: Annotated[float | None, Field(description=toolset.ARGUMENTS["evalue"])] = None,
    ) -> dict | CallToolResult:
        return await _in_thread(toolset.blast_local, sequence, database, max_hits=max_hits, evalue=evalue, query=query)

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
