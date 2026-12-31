import gzip
import os
import random
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from biodbcore import blast
from biodbcore.errors import BioDbCoReError, UsageError

DATA = Path(__file__).parent / "data" / "blast"
COMPLEMENT = str.maketrans("ACGT", "TGCA")


def records(name):
    found, header = {}, None
    for line in (DATA / name).read_text().splitlines():
        if line.startswith(">"):
            header = line[1:].split()[0]
            found[header] = ""
        else:
            found[header] += line.strip()
    return found


PROTEINS = records("proteins.fasta")
GENOME = records("genome.fna")


@pytest.fixture
def proteins(tmp_path):
    path = tmp_path / "protein" / "reviewed" / "proteins.fasta.gz"
    path.parent.mkdir(parents=True)
    path.write_bytes(gzip.compress((DATA / "proteins.fasta").read_bytes()))
    return path


@pytest.fixture
def genome(tmp_path):
    path = tmp_path / "genome" / "test" / "genome.fna.gz"
    path.parent.mkdir(parents=True)
    path.write_bytes(gzip.compress((DATA / "genome.fna").read_bytes()))
    return path


@pytest.fixture
def builds(monkeypatch):
    calls = []
    original = blast._build_command

    def counted(*arguments):
        calls.append(arguments)
        return original(*arguments)

    monkeypatch.setattr(blast, "_build_command", counted)
    return calls


def test_protein_hit_is_the_protein_at_the_same_positions(proteins):
    query = PROTEINS["sp|P00330|ADH1_YEAST"][50:200]
    result = blast.search(query, proteins)
    assert (result.program, result.query_letters, result.built) == ("blastp", 150, True)
    first = result.hits[0]
    assert (first.subject, first.identity, first.query_start, first.query_end) == ("sp|P00330|ADH1_YEAST", 100.0, 1, 150)
    assert (first.subject_start, first.subject_end, first.strand) == (51, 200, None)
    assert first.title == "sp|P00330|ADH1_YEAST Alcohol dehydrogenase 1"
    assert first.evalue < 1e-50


def test_dna_hit_is_the_place_it_was_cut_from(genome):
    result = blast.search(GENOME["chrB"][3000:3600], genome)
    first = result.hits[0]
    assert (result.program, first.subject, first.identity, first.length) == ("blastn", "chrB", 100.0, 600)
    assert (first.subject_start, first.subject_end, first.strand) == (3001, 3600, "plus")


def test_reverse_strand_hit_gives_the_same_place_reversed(genome):
    piece = GENOME["chrA"][1200:1800].translate(COMPLEMENT)[::-1]
    first = blast.search(piece, genome).hits[0]
    assert (first.subject, first.subject_start, first.subject_end, first.strand) == ("chrA", 1800, 1201, "minus")


def test_shuffled_sequence_gives_no_hit(genome, proteins):
    letters = list(GENOME["chrB"][3000:3600])
    random.Random(7).shuffle(letters)
    assert blast.search("".join(letters), genome).hits == []
    residues = list(PROTEINS["sp|P00330|ADH1_YEAST"])
    random.Random(7).shuffle(residues)
    assert blast.search("".join(residues), proteins).hits == []


def test_protein_against_a_genome_uses_tblastn(genome):
    result = blast.search(PROTEINS["sp|Q00001|RAND1_TEST"], genome)
    first = result.hits[0]
    assert (result.program, first.subject, first.subject_start, first.subject_end, first.strand) == ("tblastn", "chrA", 5001, 5600, "plus")


def test_dna_against_proteins_uses_blastx(proteins):
    result = blast.search(GENOME["chrA"][5000:5600], proteins)
    first = result.hits[0]
    assert (result.program, first.subject, first.subject_start, first.subject_end, first.identity) == ("blastx", "sp|Q00001|RAND1_TEST", 1, 200, 100.0)


def test_database_is_built_once_and_reused(proteins, builds):
    query = PROTEINS["sp|P00330|ADH1_YEAST"]
    assert blast.search(query, proteins).built is True
    assert blast.search(query, proteins).built is False
    assert len(builds) == 1
    folder = proteins.with_name("proteins.fasta.gz.blastdb")
    assert sorted(p.name for p in proteins.parent.iterdir()) == ["proteins.fasta.gz", "proteins.fasta.gz.blastdb", "proteins.fasta.gz.blastdb.lock"]
    assert (folder / "stamp.json").exists()


def test_changed_fasta_builds_the_database_again(proteins, builds):
    query = PROTEINS["sp|Q00001|RAND1_TEST"]
    blast.search(query, proteins)
    proteins.write_bytes(gzip.compress(f">sp|Q99999|NEW_TEST New protein\n{query}\n".encode()))
    result = blast.search(query, proteins)
    assert (result.built, len(builds), [h.subject for h in result.hits]) == (True, 2, ["sp|Q99999|NEW_TEST"])


def test_stopped_build_leaves_nothing_that_is_trusted(proteins, monkeypatch):
    def stopped(fasta, dbtype, out):
        return [sys.executable, "-c", f"open({str(out) + '.pin'!r}, 'w').write('half'); import os; os.kill(os.getpid(), 9)"]

    monkeypatch.setattr(blast, "_build_command", stopped)
    with pytest.raises(BioDbCoReError, match=r"^makeblastdb failed for proteins.fasta.gz"):
        blast.search(PROTEINS["sp|P00330|ADH1_YEAST"], proteins)
    assert sorted(p.name for p in proteins.parent.iterdir()) == ["proteins.fasta.gz", "proteins.fasta.gz.blastdb.lock"]
    monkeypatch.undo()
    assert blast.search(PROTEINS["sp|P00330|ADH1_YEAST"], proteins).built is True


def test_left_build_folder_and_old_database_are_replaced(proteins, builds):
    left = proteins.with_name("proteins.fasta.gz.blastdb.building-a1b2_c3d")
    left.mkdir()
    (left / "db.pin").write_text("half")
    old = proteins.with_name("proteins.fasta.gz.blastdb")
    old.mkdir()
    (old / "stamp.json").write_text('{"bytes": 1, "mtime_ns": 1, "dbtype": "prot"}')
    result = blast.search(PROTEINS["sp|P00330|ADH1_YEAST"], proteins)
    assert (result.built, result.hits[0].subject) == (True, "sp|P00330|ADH1_YEAST")
    assert not left.exists()


def test_two_searches_at_the_same_time_build_once(proteins):
    script = textwrap.dedent(
        f"""
        from biodbcore import blast
        r = blast.search({PROTEINS['sp|P00330|ADH1_YEAST']!r}, {str(proteins)!r})
        print(r.built, r.hits[0].subject)
        """
    )
    runs = [subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, text=True) for _ in range(2)]
    outputs = sorted(run.communicate(timeout=120)[0].strip() for run in runs)
    assert [run.returncode for run in runs] == [0, 0]
    assert outputs == ["False sp|P00330|ADH1_YEAST", "True sp|P00330|ADH1_YEAST"]


def test_without_blast_the_message_gives_the_install_command(proteins, monkeypatch, tmp_path):
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    with pytest.raises(UsageError) as error:
        blast.search("MSIPETQKGV", proteins)
    assert str(error.value) == "BLAST+ is not installed. Install it with: conda install -c bioconda blast"
    assert error.value.exit_code == 2


def test_max_hits_limits_the_hits(proteins):
    query = PROTEINS["sp|P00330|ADH1_YEAST"]
    many = (">" + "\n>".join(f"copy{n} copy\n{query}" for n in range(30)) + "\n").encode()
    proteins.write_bytes(gzip.compress(many))
    assert len(blast.search(query, proteins).hits) == 10
    assert len(blast.search(query, proteins, max_hits=3).hits) == 3


@pytest.mark.parametrize(
    "query,message",
    [
        ("", "The query has no sequence."),
        ("A" * 100_001, "The query has 100,001 letters. The most is 100,000."),
        ("-remote", "The query may hold only sequence letters, not '-'."),
        ("MSIPET 1234", "The query may hold only sequence letters, not '1'."),
        (">a\nMSIPET\n>b\nMSIPET", "The query must be one sequence. It has 2."),
    ],
)
def test_bad_query_is_refused(proteins, query, message):
    with pytest.raises(UsageError) as error:
        blast.search(query, proteins)
    assert str(error.value) == message


def test_fasta_query_with_a_header_is_accepted(proteins):
    query = PROTEINS["sp|P00330|ADH1_YEAST"]
    result = blast.search(f">my query\n{query[:60]}\n{query[60:]}\n", proteins)
    assert (result.query_letters, result.hits[0].subject) == (348, "sp|P00330|ADH1_YEAST")


@pytest.mark.parametrize(
    "arguments,message",
    [
        ({"max_hits": 0}, "max_hits must be a whole number from 1 to 100."),
        ({"max_hits": 101}, "max_hits must be a whole number from 1 to 100."),
        ({"max_hits": "5 -remote"}, "max_hits must be a whole number from 1 to 100."),
        ({"evalue": 0}, "evalue must be a number above 0, for example 1e-5."),
        ({"evalue": "1e-5 -remote"}, "evalue must be a number above 0, for example 1e-5."),
    ],
)
def test_bad_limits_are_refused(proteins, arguments, message):
    with pytest.raises(UsageError) as error:
        blast.search("MSIPETQKGV", proteins, **arguments)
    assert str(error.value) == message


def test_database_that_is_not_fasta_is_refused(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("not a sequence file\n")
    with pytest.raises(UsageError) as error:
        blast.search("MSIPETQKGV", path)
    assert str(error.value) == "notes.txt is not a FASTA file."
    with pytest.raises(UsageError) as error:
        blast.search("MSIPETQKGV", tmp_path / "missing.fa")
    assert str(error.value) == "No such FASTA file: missing.fa."


def test_tool_is_listed():
    from biodbcore import registry

    assert "blast-local" in registry.tools()
    assert shutil.which("blastp") and shutil.which("makeblastdb")
    assert os.environ.get("PATH")


def write_gzip(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(text.encode()))
    return path


def test_short_dna_query_finds_its_place(genome):
    result = blast.search(GENOME["chrB"][4000:4024], genome)
    first = result.hits[0]
    assert (first.subject, first.identity, first.subject_start, first.subject_end) == ("chrB", 100.0, 4001, 4024)


def test_related_dna_finds_its_place(genome):
    rng = random.Random(3)
    letters = list(GENOME["chrB"][3000:3600])
    for index in rng.sample(range(600), 120):
        letters[index] = rng.choice([base for base in "ACGT" if base != letters[index]])
    first = blast.search("".join(letters), genome).hits[0]
    assert (first.subject, first.strand) == ("chrB", "plus")
    assert abs(first.subject_start - 3001) < 30 and first.identity < 90


def test_each_copy_on_one_sequence_is_a_hit(tmp_path):
    rng = random.Random(11)
    chromosome = [rng.choice("ACGT") for _ in range(30_000)]
    copy = [rng.choice("ACGT") for _ in range(900)]
    for start in (5000, 15000, 25000):
        chromosome[start : start + 900] = copy
    genome = write_gzip(tmp_path / "one.fna.gz", ">chr1 one chromosome\n" + "".join(chromosome) + "\n")
    hits = blast.search("".join(copy), genome).hits
    assert sorted((h.subject, h.subject_start, h.subject_end, h.identity) for h in hits) == [
        ("chr1", 5001, 5900, 100.0),
        ("chr1", 15001, 15900, 100.0),
        ("chr1", 25001, 25900, 100.0),
    ]


def test_folder_with_a_space_works(tmp_path):
    fasta = tmp_path / "My Data" / "my proteins.fasta"
    fasta.parent.mkdir()
    shutil.copy(DATA / "proteins.fasta", fasta)
    query = PROTEINS["sp|P00330|ADH1_YEAST"]
    assert blast.search(query, fasta).hits[0].subject == "sp|P00330|ADH1_YEAST"
    again = blast.search(query, fasta)
    assert (again.built, again.hits[0].subject) == (False, "sp|P00330|ADH1_YEAST")


def test_file_that_breaks_after_the_sample_is_a_clear_error(proteins, monkeypatch):
    monkeypatch.setattr(blast, "TYPE_SAMPLE", 50)
    whole = proteins.read_bytes()
    proteins.write_bytes(whole[: len(whole) // 2])
    with pytest.raises(BioDbCoReError, match=r"^Cannot read proteins\.fasta\.gz: ") as error:
        blast.search(PROTEINS["sp|P00330|ADH1_YEAST"], proteins)
    assert error.value.exit_code == 1
    assert sorted(p.name for p in proteins.parent.iterdir()) == ["proteins.fasta.gz", "proteins.fasta.gz.blastdb.lock"]


def test_broken_gzip_is_a_clear_error(tmp_path):
    broken = tmp_path / "broken.fasta.gz"
    broken.write_bytes(b"\x1f\x8b" + b"\x00" * 40)
    with pytest.raises(BioDbCoReError, match=r"^Cannot read broken\.fasta\.gz: "):
        blast.search("MSIPETQKGV", broken)


def test_header_that_is_not_utf8_is_accepted(tmp_path, monkeypatch):
    monkeypatch.setattr(blast, "TYPE_SAMPLE", 50)
    fasta = tmp_path / "latin.fasta"
    fasta.write_bytes((DATA / "proteins.fasta").read_bytes() + b">sp|Q99998|LATIN_TEST Prot\xe9ine\nMKV\n")
    assert blast.search(PROTEINS["sp|P00330|ADH1_YEAST"], fasta).hits[0].subject == "sp|P00330|ADH1_YEAST"


def test_folder_that_cannot_be_written_is_a_clear_error(proteins, monkeypatch):
    def refused(*arguments, **keywords):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(blast.tempfile, "mkdtemp", refused)
    with pytest.raises(BioDbCoReError) as error:
        blast.search(PROTEINS["sp|P00330|ADH1_YEAST"], proteins)
    assert str(error.value) == "Cannot write the BLAST database beside proteins.fasta.gz: Permission denied."


def test_letters_before_the_header_are_refused(proteins):
    with pytest.raises(UsageError) as error:
        blast.search("MSIPET\n>b\nMSIPET", proteins)
    assert str(error.value) == "The header line must be the first line of the query."


def test_folders_that_blast_did_not_make_are_kept(proteins):
    mine = proteins.with_name("proteins.fasta.gz.blastdb.building-backup")
    mine.mkdir()
    (mine / "notes.txt").write_text("keep")
    assert blast.search(PROTEINS["sp|P00330|ADH1_YEAST"], proteins).built is True
    assert (mine / "notes.txt").read_text() == "keep"


def test_database_folder_without_a_stamp_is_not_replaced(proteins):
    folder = proteins.with_name("proteins.fasta.gz.blastdb")
    folder.mkdir()
    (folder / "notes.txt").write_text("keep")
    with pytest.raises(BioDbCoReError) as error:
        blast.search(PROTEINS["sp|P00330|ADH1_YEAST"], proteins)
    assert str(error.value) == "proteins.fasta.gz.blastdb was not made by BioDbCoRe. Move it away, and the next search builds the database."
    assert (folder / "notes.txt").read_text() == "keep"


def test_spaces_inside_database_lines_do_not_change_the_type(tmp_path):
    fasta = tmp_path / "spaced.fna"
    fasta.write_text(">chrB spaced\n" + "\n".join(" ".join(GENOME["chrB"][i : i + 60][j : j + 4] for j in range(0, 60, 4)) for i in range(0, 10_000, 60)) + "\n")
    assert blast.search(GENOME["chrB"][3000:3600], fasta).program == "blastn"


def test_broken_compressed_block_is_a_clear_error(tmp_path):
    whole = gzip.compress((DATA / "proteins.fasta").read_bytes())
    broken = tmp_path / "block.fasta.gz"
    broken.write_bytes(whole[:10] + bytes([whole[10] ^ 0xFF]) + whole[11:])
    with pytest.raises(BioDbCoReError, match=r"^Cannot read block\.fasta\.gz: "):
        blast.search("MSIPETQKGV", broken)


def test_long_subject_id_is_cut(tmp_path):
    fasta = tmp_path / "long.fasta"
    fasta.write_text(f">{'x' * 501} title\n{PROTEINS['sp|P00330|ADH1_YEAST']}\n")
    hit = blast.search(PROTEINS["sp|P00330|ADH1_YEAST"], fasta).hits[0]
    assert (len(hit.subject), len(hit.title)) == (200, 200)


def test_huge_evalue_and_long_file_name_are_refused(proteins, tmp_path):
    with pytest.raises(UsageError) as error:
        blast.search("MSIPETQKGV", proteins, evalue=10**400)
    assert str(error.value) == "evalue must be a number above 0, for example 1e-5."
    with pytest.raises(UsageError) as error:
        blast.search("MSIPETQKGV", tmp_path / ("x" * 300))
    assert str(error.value) == f"No such FASTA file: {'x' * 300}."
