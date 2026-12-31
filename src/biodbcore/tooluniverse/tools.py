from tooluniverse.base_tool import BaseTool
from tooluniverse.tool_registry import register_tool

from .. import toolset
from ..errors import BioDbCoReError
from ..http import Client

CLIENT = Client()


class BioDbCoReTool(BaseTool):
    function = None
    uses_client = True

    def run(self, arguments=None, **options):
        allowed = self.tool_config["parameter"]["properties"]
        given = {key: value for key, value in (arguments or {}).items() if key in allowed and value is not None}
        try:
            data = type(self).function(**given, **({"client": CLIENT} if self.uses_client else {}))
        except BioDbCoReError as error:
            return {"error": str(error)}
        return {"status": "success", "data": data}


@register_tool("BioDbCoReFindData")
class BioDbCoReFindData(BioDbCoReTool):
    function = staticmethod(toolset.find_data)


@register_tool("BioDbCoReFetchData")
class BioDbCoReFetchData(BioDbCoReTool):
    function = staticmethod(toolset.fetch_data)


@register_tool("BioDbCoReBlastLocal")
class BioDbCoReBlastLocal(BioDbCoReTool):
    function = staticmethod(toolset.blast_local)
    uses_client = False


@register_tool("BioDbCoReListSources")
class BioDbCoReListSources(BioDbCoReTool):
    function = staticmethod(toolset.list_sources)
    uses_client = False
