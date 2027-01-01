import re
from pathlib import Path

from setuptools import find_packages, setup

version = re.search(
    r'^__version__ = "([^"]+)"', Path("src/biodbcore/__init__.py").read_text(), re.M
).group(1)

setup(
    name="biodbcore",
    version=version,
    packages=find_packages(where="src"),
    package_dir={"": "src"},
    package_data={"biodbcore": ["data/*.json"], "biodbcore.tooluniverse": ["data/*.json"]},
    install_requires=[
        "requests>=2.32",
        "filelock>=3.13",
        "mcp>=2.4.1,<3",
        "anyio>=4.9",
        "pydantic>=2.12",
    ],
    extras_require={"tooluniverse": ["tooluniverse>=1.6.4,<2"]},
    entry_points={
        "console_scripts": ["biodbcore = biodbcore.cli:main"],
        "biodbcore.sources": [
            "ncbi-genomes = biodbcore.sources.ncbi_genomes:NcbiGenomes",
            "ena-reads = biodbcore.sources.ena_reads:EnaReads",
            "ena-variants = biodbcore.sources.ena_variants:EnaVariants",
            "uniprot = biodbcore.sources.uniprot:Uniprot",
            "alphafold = biodbcore.sources.alphafold:Alphafold",
            "rcsb = biodbcore.sources.rcsb:Rcsb",
        ],
        "biodbcore.tools": ["blast-local = biodbcore.blast:BlastLocal"],
        "tooluniverse.plugins": ["biodbcore = biodbcore.tooluniverse"],
    },
    python_requires=">=3.11",
    author="Ondřej Sloup",
    author_email="dev@lupphes.com",
    description="BioDbCoRe: find and fetch biological data files",
    url="https://github.com/Lupphes/biodbcore",
    license="MIT",
    classifiers=[
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
        "Programming Language :: Python :: 3.14",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
    ],
)
