# BioDbCoRe

Biological database Connector & Retriever. BioDbCoRe finds and downloads public data for an organism or an accession:

| Kind | Source | What it gives |
|---|---|---|
| `genome` | `ncbi-genomes` (NCBI Datasets) | Assemblies, reference genomes first |
| `reads` | `ena-reads` (ENA portal) | Sequencing runs, ranked by strategy, platform and size |
| `variants` | `ena-variants` (ENA portal) | VCF analyses with their index files |
| `protein` | `uniprot` (UniProt REST) | The FASTA sequence of a protein, or all reviewed proteins of an organism as one FASTA file |
| `structure` | `alphafold` (AlphaFold database), `rcsb` (RCSB PDB) | Predicted and experimental structures as mmCIF |

Each downloaded file is checked against its MD5 checksum, and a download that stops continues where it stopped. UniProt, AlphaFold and RCSB give no checksum: there the file is checked as gzip, a download that stops starts again on the next fetch, and the record keeps its MD5 for later checks.

## Install

BioDbCoRe needs Python 3.11 or later.

With pip:

```sh
pip install biodbcore
```

pip does not install BLAST+, which `biodbcore blast` needs. Install it separately, for example with `conda install -c bioconda blast` or the Debian package `ncbi-blast+`. The conda package also does not include BLAST+. The Docker image has it.

With conda:

```sh
conda install -c luppo -c conda-forge biodbcore
```

With Docker. The image is 546 MB, of which BLAST+ is 260 MB. It writes to `/data`, so mount a folder there, or the files are lost when the container stops:

```sh
docker run --rm -v "$PWD/data:/data" luppo/biodbcore find --kind genome --organism "Saccharomyces cerevisiae"
docker run --rm -v "$PWD/data:/data" luppo/biodbcore fetch ncbi-genomes:GCF_000146045.2
```

In the image, `/data` is already the data folder, so leave out `--outdir`. `--outdir data` would write to `/data/data`.

## Find data

Give the kind and an organism name or a taxonomy id:

```console
$ biodbcore find --kind genome --organism "Saccharomyces cerevisiae"
ITEM                              REFERENCE  FILES  SIZE      CHECKSUM
ncbi-genomes:GCF_000146045.2 R64  yes        1      3.8 MB    md5
Fetch with: biodbcore fetch ncbi-genomes:GCF_000146045.2 --outdir <folder>
```

Or give an accession. BioDbCoRe selects the source from its form (`GCA_`/`GCF_`, `SRR`/`ERR`/`DRR`, `ERZ`, a `PRJ` study, a UniProt accession, an AlphaFold id or a PDB id):

```console
$ biodbcore find ERZ290008
ITEM                    REFERENCE  FILES  SIZE      CHECKSUM
ena-variants:ERZ290008  no         2      3.6 kB    md5
Fetch with: biodbcore fetch ena-variants:ERZ290008 --outdir <folder>
```

A UniProt accession names a protein and its structures, so `find` asks every source that accepts it. `--kind structure` keeps only the structures:

```console
$ biodbcore find P00330
ITEM                                  REFERENCE  FILES  SIZE      CHECKSUM
uniprot:P00330                        no         1      unknown   none
alphafold:AF-P00330-F1                no         1      unknown   none
rcsb:7NTM ELECTRON MICROSCOPY 2.86 Å  no         1      unknown   none
rcsb:7KCB ELECTRON MICROSCOPY 2.77 Å  no         1      unknown   none
rcsb:5ENV X-RAY DIFFRACTION 3.0 Å     no         1      unknown   none
rcsb:4W6Z X-RAY DIFFRACTION 2.4 Å     no         1      unknown   none
Fetch with: biodbcore fetch uniprot:P00330 --outdir <folder>
```

For an organism, `--kind protein` gives one item: the reviewed UniProt proteins of the taxon and its strains, as one FASTA file. Structures are found by accession only.

```console
$ biodbcore find --kind protein --taxonomy_id 559292
ITEM                                    REFERENCE  FILES  SIZE      CHECKSUM
uniprot:reviewed-559292 6,733 proteins  no         1      unknown   none
Fetch with: biodbcore fetch uniprot:reviewed-559292 --outdir <folder>
```

Filters for reads: `--instrument_platform`, `--library_strategy`, `--minimum_coverage` and `--maximum_coverage` (with `--genome_size_ungapped`), and `--include_subtaxa`. `--max_results` sets the number of items (10 by default). `--json` gives the result as JSON. `biodbcore find --help` lists all options.

A reads search gets every matching run from ENA to rank them. For yeast (258,780 runs) this took 25 s, and once more than 5 minutes. From 10,000 runs, a line on stderr says so. A filter such as `--library_strategy WGS` makes the list shorter.

When nothing matches, `find` says so and exits 0:

```console
$ biodbcore find --kind variants --taxonomy_id 562
No variants found for Escherichia coli (562) in ena-variants.
```

When a name matches several taxa, `find` lists them and exits 2. Use `--taxonomy_id` to select one:

```console
$ biodbcore find --kind genome --organism Morus
TAXONOMY_ID  NAME   RANK
3497         Morus  GENUS
37577        Morus  GENUS
The name Morus matches several taxa: Morus (3497, GENUS), Morus (37577, GENUS).
Use --taxonomy_id.
```

## Fetch data

Give the item that `find` shows, and the data folder:

```console
$ biodbcore fetch ena-reads:SRR28829774 --outdir data
Downloading SRR28829774_1.fastq.gz (385.1 kB)
Downloading SRR28829774_2.fastq.gz (424.3 kB)
downloaded       data/reads/SRR28829774/SRR28829774_1.fastq.gz  md5
downloaded       data/reads/SRR28829774/SRR28829774_2.fastq.gz  md5
```

A second `fetch` of the same item downloads nothing. It computes the MD5 of each present file again (about 3 s per GB), and downloads a file again when its MD5 changed:

```console
$ biodbcore fetch ena-reads:SRR28829774 --outdir data
already present  data/reads/SRR28829774/SRR28829774_1.fastq.gz  md5
already present  data/reads/SRR28829774/SRR28829774_2.fastq.gz  md5
```

The last column tells how the file was checked: `md5`, `gzip` (the source gives no checksum), `size`, or `none`. For a source without a checksum, the next `fetch` compares the file with the MD5 in its record. Here the file was changed after the download:

```console
$ biodbcore fetch alphafold:AF-P00330-F1 --outdir data
AF-P00330-F1-model_v6.cif.gz changed on disk: its MD5 is not e054e17e2d19bb3044a730cd3466e8d9. Downloading it again.
Downloading AF-P00330-F1-model_v6.cif.gz (unknown size)
downloaded       data/structure/AF-P00330-F1/AF-P00330-F1-model_v6.cif.gz  gzip
```

### The data folder

Files go to `<folder>/<kind>/<accession>/<file>`. Set the folder with `--outdir` or with the environment variable `BIODBCORE_DATA_DIR`. `--outdir` wins.

Beside each file, BioDbCoRe writes:

- `<file>.biodbcore.json`: the source record. It gives the item, the source, the URL, the size, the expected and actual MD5, the check, whether the source gave a checksum (`md5 from source` or `none from source`), the time of the download (UTC), the BioDbCoRe version and the query.
- `<file>.lock`: prevents two processes from downloading the same file at the same time. It stays after the download. You can delete it when no `fetch` runs.
- `<file>.part`: only while a download runs or after it stopped. The next `fetch` continues it when the source gives an MD5, and starts the file again when not.

### The size limit

`fetch` refuses an item above 2 GB before it downloads anything, and tells you the option to add. A file of unknown size (UniProt, AlphaFold, RCSB) stops when it passes the limit, the partial file is deleted, and `fetch` exits 1:

```console
$ biodbcore fetch ncbi-genomes:GCF_000146045.2 --outdir data --max_bytes 1MB
Refused: GCF_000146045.2 has 1 file, 3.8 MB in total. The limit is 1 MB.
To fetch it, add --max_bytes 4MB.
```

Set the limit with `--max_bytes` or with the environment variable `BIODBCORE_MAX_BYTES`, in bytes or with a unit (`500MB`, `2GB`).

For an AI client, `BIODBCORE_MAX_BYTES` (or its default of 2 GB) is a fixed ceiling. The `max_bytes` argument of the MCP and ToolUniverse tools can only lower the limit, and a refusal tells the model that only you can raise it:

```text
Refused: GCF_000146045.2 has 1 file, 3.8 MB in total. The limit is 1 MB.
Only the user can raise the limit, with the setting BIODBCORE_MAX_BYTES.
```

## Search with BLAST

`blast` searches one sequence against a FASTA file with BLAST+ on your machine. It needs BLAST+ on `PATH`; the Docker image has it. Install it with `conda install -c bioconda blast`.

```sh
biodbcore fetch uniprot:reviewed-559292 --outdir data
biodbcore fetch uniprot:P00330 --outdir data
```

```console
$ biodbcore blast --query data/protein/P00330/P00330.fasta.gz --database data/protein/reviewed-559292/reviewed-559292.fasta.gz --max_hits 3
Building the BLAST database of reviewed-559292.fasta.gz.
blastp: 348 letters against reviewed-559292.fasta.gz, 3 hits
SUBJECT               IDENTITY  LENGTH  QUERY  SUBJECT_RANGE  STRAND  EVALUE
sp|P00330|ADH1_YEAST  100.0     348     1-348  1-348                  0
sp|P00331|ADH2_YEAST  93.1      348     1-348  1-348                  0
sp|P07246|ADH3_YEAST  79.5      347     2-348  29-375                 0
```

Give the query as a FASTA file with one sequence, plain or gzip (`--query`), or as letters (`--sequence`). The query has at most 100,000 letters. BioDbCoRe chooses the program from the two sequence types:

| Query | Database | Program |
|---|---|---|
| protein | protein | `blastp` |
| DNA | DNA | `blastn` |
| protein | DNA | `tblastn` |
| DNA | protein | `blastx` |

A sequence is DNA when at least 90 % of its letters are `A`, `C`, `G`, `T`, `U` or `N`. A DNA query under 50 bases against DNA uses the `blastn-short` task. A hit is one aligned region, so a sequence in the database can give more than one hit, for example a gene with two copies on one chromosome. For a DNA database, `STRAND` tells whether the hit is on the plus or the minus strand. `--max_hits` (1 to 100, default 10) and `--evalue` (above 0, at most 1000, default `1e-5`) limit the hits. `--json` gives the result as JSON. No hit is an answer, not an error:

```console
$ biodbcore blast --query shuffled.fa --database data/genome/GCF_000146045.2/GCF_000146045.2_R64_genomic.fna.gz
Building the BLAST database of GCF_000146045.2_R64_genomic.fna.gz.
blastn: 600 letters against GCF_000146045.2_R64_genomic.fna.gz, 0 hits
No hit with an e-value below 1e-05.
```

The first search builds the BLAST database in `<file>.blastdb` beside the FASTA file. Later searches use it again, until the size or the modification time of the FASTA file changes. `<file>.blastdb.lock` lets one search at a time use the database; a second search waits up to 10 minutes. A build that stopped leaves a `<file>.blastdb.building-*` folder, which the next search deletes. BioDbCoRe does not replace or delete a `<file>.blastdb` folder that it did not make, or one that is a link. BLAST+ runs with `BLAST_USAGE_REPORT=false`, so it sends no usage report to NCBI.

## Use it from an AI client (MCP)

`biodbcore serve` runs an MCP server over stdio. It gives four tools:

- `find_data`: finds items, as `find` does. It downloads nothing.
- `fetch_data`: downloads the files of one item into the data folder, as `fetch` does. Its `subfolder` argument must stay inside the data folder. It sends progress, and a second call resumes a download that a client cancelled, when the source gives an MD5 for the file.
- `blast_local`: runs `blast` for one sequence against a FASTA file below the data folder. Give the query as `query`, a FASTA file with one sequence below the data folder (for example the path that `fetch_data` gives for `uniprot:P00330`), or as `sequence`, letters that you typed. Give one of the two, not both. The descriptions tell the model to fetch a known protein and never to write a sequence from memory. It refuses a path outside the data folder, also through a symbolic link. It returns at most 100 hits, with titles cut to 200 characters, and names the query that it searched (`query`, `query_id`, `query_letters`).
- `list_sources`: lists the installed sources and tools.

The results hold items, paths, sizes and checks, never file content. A failure gives the CLI text, with each line from a source cut to 200 characters. Only the size limit text differs: it names the setting. Set the data folder with `BIODBCORE_DATA_DIR`. The size limit `BIODBCORE_MAX_BYTES` (default 2 GB) is a ceiling that the model cannot raise. `find_data` returns at most 100 items. `blast_local` stops BLAST+ after `BIODBCORE_BLAST_TIMEOUT` seconds (default 600, at most 604,800, which is 7 days); only the user can raise it. A file address from a source must be `https` on a host of that source, and a redirect must stay on `https` and the known hosts.

Claude Code, with pip:

```sh
claude mcp add biodbcore -e BIODBCORE_DATA_DIR="$HOME/biodata" -- biodbcore serve
```

Claude Code, with Docker (`-i` keeps stdin open for the protocol):

```sh
claude mcp add biodbcore -- docker run -i --rm -v "$HOME/biodata:/data" luppo/biodbcore serve
```

Claude Desktop: add this to `claude_desktop_config.json`, with your own folder:

```json
{
  "mcpServers": {
    "biodbcore": {
      "command": "biodbcore",
      "args": ["serve"],
      "env": {"BIODBCORE_DATA_DIR": "/Users/you/biodata"}
    }
  }
}
```

For Docker, use `"command": "docker"` and `"args": ["run", "-i", "--rm", "-v", "/Users/you/biodata:/data", "luppo/biodbcore", "serve"]`.

## Use it from ToolUniverse

BioDbCoRe is also a [ToolUniverse](https://github.com/mims-harvard/ToolUniverse) plugin. Install it with the extra `tooluniverse`:

```sh
pip install "biodbcore[tooluniverse]"
```

ToolUniverse then loads four tools: `BioDbCoRe_find_data`, `BioDbCoRe_fetch_data`, `BioDbCoRe_blast_local` and `BioDbCoRe_list_sources`. They take the same arguments as the MCP tools and give `{"status": "success", "data": ...}`, or `{"error": ...}` with the text of the MCP tool. Set the data folder with `BIODBCORE_DATA_DIR`:

```sh
export BIODBCORE_DATA_DIR="$HOME/biodata"
tu info BioDbCoRe_find_data
tu run BioDbCoRe_find_data kind=genome organism="Saccharomyces cerevisiae"
tu run BioDbCoRe_fetch_data item=ncbi-genomes:GCF_000146045.2
tu run BioDbCoRe_fetch_data item=uniprot:reviewed-559292
tu run BioDbCoRe_fetch_data item=uniprot:P00330
tu run BioDbCoRe_blast_local query=protein/P00330/P00330.fasta.gz database=protein/reviewed-559292/reviewed-559292.fasta.gz max_hits=3
```

From Python:

```python
from tooluniverse import ToolUniverse

tu = ToolUniverse()
tu.load_tools()
tu.run_one_function({"name": "BioDbCoRe_find_data", "arguments": {"accession": "GCF_000146045.2"}})
```

Without the extra, BioDbCoRe does not install or import ToolUniverse.

## Sources

```console
$ biodbcore sources
NAME          KIND
alphafold     structure
ena-reads     reads
ena-variants  variants
ncbi-genomes  genome
rcsb          structure
uniprot       protein
```

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Done. This includes "nothing found". |
| 1 | A source or a download failed, for example a checksum mismatch or an HTTP error. |
| 2 | The command is not valid: an unknown option, organism, accession or item, an ambiguous name, no data folder, or an item of known size above the size limit. |

Messages go to stderr. Results go to stdout.

## Licence

MIT. See [LICENSE](https://github.com/Lupphes/BioDbCoRe/blob/master/LICENSE).
