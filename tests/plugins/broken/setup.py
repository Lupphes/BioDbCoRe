from setuptools import setup

setup(
    name="biodbcore-brokenplugin",
    version="0.0.1",
    packages=["biodbcore_brokenplugin"],
    entry_points={"biodbcore.sources": ["broken-source = biodbcore_brokenplugin:Broken"]},
)
