from setuptools import setup

setup(
    name="biodbcore-testplugin",
    version="0.0.1",
    packages=["biodbcore_testplugin"],
    entry_points={"biodbcore.sources": ["test-genomes = biodbcore_testplugin:TestGenomes"]},
)
