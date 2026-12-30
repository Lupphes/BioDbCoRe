import logging
from importlib.metadata import entry_points

SOURCE_GROUP = "biodbcore.sources"
TOOL_GROUP = "biodbcore.tools"

log = logging.getLogger(__name__)


def load(group):
    loaded = {}
    for entry in sorted(entry_points(group=group), key=lambda entry: entry.name):
        try:
            target = entry.load()
            loaded[entry.name] = target() if isinstance(target, type) else target
        except Exception as error:
            log.warning("Plugin %s (%s) failed to load: %s", entry.name, entry.value, error)
    return loaded


def sources():
    return load(SOURCE_GROUP)


def tools():
    return load(TOOL_GROUP)
