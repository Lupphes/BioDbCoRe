import subprocess
import sys

SCRIPT = """
import sys
import biodbcore
from biodbcore import cli
loaded_by_import = "tooluniverse" in sys.modules
code = cli.main(["find", "XYZ123"])
print(loaded_by_import, "tooluniverse" in sys.modules, code)
"""


def test_import_and_find_do_not_load_tooluniverse():
    done = subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True, timeout=60)
    assert done.stdout.split() == ["False", "False", "2"], done.stderr
