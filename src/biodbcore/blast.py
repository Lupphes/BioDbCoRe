import gzip
import io
import json
import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import zlib
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path

from filelock import FileLock, Timeout

from .errors import BioDbCoReError, UsageError

INSTALL = "BLAST+ is not installed. Install it with: conda install -c bioconda blast"
MAX_LETTERS = 100_000
MAX_QUERY_BYTES = 1_000_000
MAX_HITS = 100
DEFAULT_MAX_HITS = 10
DEFAULT_EVALUE = 1e-5
MAX_EVALUE = 1000
DEFAULT_TIME_LIMIT = 600
MAX_TIME_LIMIT = 7 * 24 * 3600
TIME_LIMIT_SETTING = "BIODBCORE_BLAST_TIMEOUT"
LOCK_SECONDS = 600
TYPE_SAMPLE = 100_000
DNA_LETTERS = set("ACGTUN")
PROGRAMS = {("prot", "prot"): "blastp", ("nucl", "nucl"): "blastn", ("prot", "nucl"): "tblastn", ("nucl", "prot"): "blastx"}
COLUMNS = "sseqid pident length mismatch gapopen qstart qend sstart send evalue bitscore stitle"
TITLE_LIMIT = 200
SHORT_DNA = 50
STAMP_KEYS = {"bytes", "mtime_ns", "dbtype"}
BUILDING_MARK = "biodbcore-building"

log = logging.getLogger(__name__)


class BlastError(BioDbCoReError):
    exit_code = 1


@dataclass(frozen=True)
class Hit:
    subject: str
    title: str
    identity: float
    length: int
    mismatches: int
    gaps: int
    query_start: int
    query_end: int
    subject_start: int
    subject_end: int
    strand: str | None
    evalue: float
    bitscore: float


@dataclass
class BlastResult:
    program: str
    database: str
    query_letters: int
    built: bool
    evalue: float
    max_hits: int
    hits: list = field(default_factory=list)
    query_id: str | None = None

    def to_dict(self):
        return asdict(self)


class BlastLocal:
    name = "blast-local"
    description = (
        "Run local BLAST+ for one sequence against a FASTA file in the data folder. Returns the top hits. "
        "For a known accession or a downloaded file, fetch the file first and pass its path as query. "
        "Use sequence only for letters that the user gave. Never write a sequence from memory."
    )


def search(query, database, max_hits=DEFAULT_MAX_HITS, evalue=DEFAULT_EVALUE, time_limit=None):
    letters, query_id = _query_letters(query)
    max_hits = _max_hits(max_hits)
    evalue = _evalue(evalue)
    fasta = Path(database).absolute()
    dbtype = _database_type(fasta)
    program = PROGRAMS[(_sequence_type(letters), dbtype)]
    for name in ("makeblastdb", program):
        if shutil.which(name) is None:
            raise UsageError(INSTALL)
    folder = fasta.with_name(fasta.name + ".blastdb")
    try:
        if folder.is_symlink():
            raise BlastError(f"{folder.name} is a link. Remove it, and the next search builds the database again.")
        with FileLock(str(folder) + ".lock", timeout=LOCK_SECONDS):
            dbtype = _database_type(fasta)
            program = PROGRAMS[(_sequence_type(letters), dbtype)]
            if shutil.which(program) is None:
                raise UsageError(INSTALL)
            built = _ensure_database(fasta, folder, dbtype, time_limit)
            hits = _run_search(program, folder / "db", letters, max_hits, evalue, dbtype, time_limit)
    except Timeout:
        raise BlastError(f"The BLAST database of {fasta.name} is still in use after {LOCK_SECONDS // 60} minutes. Try again later.") from None
    except OSError as error:
        raise BlastError(f"Cannot write the BLAST database beside {fasta.name}: {error.strerror or error}.") from None
    return BlastResult(program, str(fasta), len(letters), built, evalue, max_hits, hits, query_id)


def read_query(path, name=None):
    name = name or str(path)
    try:
        with open(path, "rb") as stream:
            packed = stream.peek(2)[:2] == b"\x1f\x8b"
            data = (gzip.GzipFile(fileobj=stream) if packed else stream).read(MAX_QUERY_BYTES + 1)
    except FileNotFoundError:
        raise UsageError(f"No such query file: {name}.") from None
    except (OSError, EOFError, zlib.error) as error:
        raise UsageError(f"Cannot read {name}: {getattr(error, 'strerror', None) or error or type(error).__name__}.") from None
    if len(data) > MAX_QUERY_BYTES:
        raise UsageError(f"The query file {name} is above 1 MB. It must hold one sequence of at most {MAX_LETTERS:,} letters.")
    return data.decode(errors="replace")


def _query_letters(query):
    lines = [line for line in str(query).splitlines() if line.strip()]
    headers = sum(1 for line in lines if line.startswith(">"))
    if headers > 1:
        raise UsageError(f"The query must be one sequence. It has {headers}.")
    if headers and not lines[0].startswith(">"):
        raise UsageError("The header line must be the first line of the query.")
    letters = "".join("".join(line.split()) for line in lines if not line.startswith(">"))
    if not letters:
        raise UsageError("The query has no sequence.")
    wrong = re.search(r"[^A-Za-z*]", letters)
    if wrong:
        raise UsageError(f"The query may hold only sequence letters, not '{wrong.group()}'.")
    if len(letters) > MAX_LETTERS:
        raise UsageError(f"The query has {len(letters):,} letters. The most is {MAX_LETTERS:,}.")
    query_id = (lines[0][1:].split() or [None])[0] if headers else None
    return letters.upper(), query_id and query_id[:200]


def time_limit():
    value = os.environ.get(TIME_LIMIT_SETTING, str(DEFAULT_TIME_LIMIT)).strip()
    if not (value.isascii() and value.isdecimal()) or not 1 <= int(value) <= MAX_TIME_LIMIT:
        raise UsageError(f"The setting {TIME_LIMIT_SETTING} must be a whole number of seconds from 1 to {MAX_TIME_LIMIT:,}, not {value!r}.")
    return int(value)


def _stopped(program, seconds):
    return BlastError(f"{program} stopped after {seconds} seconds. The user can raise the time limit with the setting {TIME_LIMIT_SETTING}.")


def _environment():
    return os.environ | {"BLAST_USAGE_REPORT": "false"}


def _max_hits(value):
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_HITS:
        raise UsageError(f"max_hits must be a whole number from 1 to {MAX_HITS}.")
    return value


def _evalue(value):
    refused = UsageError(f"evalue must be a number above 0 and at most {MAX_EVALUE}, for example 1e-5.")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise refused
    try:
        value = float(value)
    except OverflowError:
        raise refused from None
    if not math.isfinite(value) or not 0 < value <= MAX_EVALUE:
        raise refused
    return value


def _sequence_type(letters):
    sample = letters[:TYPE_SAMPLE]
    return "nucl" if sum(1 for c in sample if c in DNA_LETTERS) >= 0.9 * len(sample) else "prot"


def _open(fasta):
    with open(fasta, "rb") as stream:
        packed = stream.read(2) == b"\x1f\x8b"
    return gzip.open(fasta, "rb") if packed else open(fasta, "rb")


def _unreadable(fasta, error):
    return BlastError(f"Cannot read {fasta.name}: {getattr(error, 'strerror', None) or error or type(error).__name__}.")


def _database_type(fasta):
    try:
        found = fasta.is_file()
    except OSError:
        found = False
    if not found:
        raise UsageError(f"No such FASTA file: {fasta.name}.")
    sample, first, letters = [], None, 0
    try:
        with _open(fasta) as stream, io.TextIOWrapper(stream, encoding="ascii", errors="replace") as lines:
            for line in lines:
                if first is None and line.strip():
                    first = line
                if not line.startswith(">"):
                    sample.append("".join(line.split()).upper())
                    letters += len(sample[-1])
                if letters >= TYPE_SAMPLE:
                    break
    except (OSError, EOFError, zlib.error) as error:
        raise _unreadable(fasta, error) from None
    if first is None or not first.startswith(">"):
        raise UsageError(f"{fasta.name} is not a FASTA file.")
    return _sequence_type("".join(sample))


def _stamp(fasta, dbtype):
    status = fasta.stat()
    return {"bytes": status.st_size, "mtime_ns": status.st_mtime_ns, "dbtype": dbtype}


def _ensure_database(fasta, folder, dbtype, time_limit=None):
    left_behind = re.compile(re.escape(folder.name) + r"\.building-[a-z0-9_]{8}")
    for left in fasta.parent.iterdir():
        mark = left / BUILDING_MARK
        if left_behind.fullmatch(left.name) and not left.is_symlink() and mark.is_file() and not mark.is_symlink():
            shutil.rmtree(left, ignore_errors=True)
    stamp = _stamp(fasta, dbtype)
    found = _own_stamp(folder)
    if found == stamp:
        return False
    if found is None and folder.exists():
        raise BlastError(f"{folder.name} was not made by BioDbCoRe. Move it away, and the next search builds the database.")
    if found is not None and not _only_ours(folder):
        raise _foreign_files(folder)
    log.info("Building the BLAST database of %s.", fasta.name)
    building = Path(tempfile.mkdtemp(prefix=folder.name + ".building-", dir=fasta.parent))
    try:
        (building / BUILDING_MARK).touch()
        _make_database(fasta, dbtype, building / "db", time_limit)
        (building / "stamp.json").write_text(json.dumps(stamp))
        if folder.exists() and not _only_ours(folder):
            raise _foreign_files(folder)
        shutil.rmtree(folder, ignore_errors=True)
        os.replace(building, folder)
        (folder / BUILDING_MARK).unlink()
    finally:
        shutil.rmtree(building, ignore_errors=True)
    return True


def _foreign_files(folder):
    return BlastError(f"{folder.name} holds files that BioDbCoRe did not make. Move them away, and the next search builds the database again.")


def _only_ours(folder):
    return all(
        entry.is_file(follow_symlinks=False) and (entry.name in ("stamp.json", BUILDING_MARK, ".DS_Store") or entry.name.startswith("db."))
        for entry in os.scandir(folder)
    )


def _own_stamp(folder):
    path = folder / "stamp.json"
    try:
        if path.is_symlink():
            return None
        found = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) and set(found) == STAMP_KEYS else None


def _build_command(fasta, dbtype, out):
    return ["makeblastdb", "-in", "-", "-dbtype", dbtype, "-out", str(out), "-title", "biodbcore"]


@contextmanager
def _without_spaces(folder):
    # BLAST+ splits a database path at spaces, so it gets a link to the folder from a new temporary folder.
    home = None if " " not in tempfile.gettempdir() else "/tmp"
    with tempfile.TemporaryDirectory(prefix="biodbcore-blast-", dir=home) as home:
        link = Path(home) / "db"
        link.symlink_to(folder, target_is_directory=True)
        yield link


def _make_database(fasta, dbtype, out, time_limit=None):
    with tempfile.TemporaryFile() as errors, _without_spaces(out.parent) as place:
        process = subprocess.Popen(
            _build_command(fasta, dbtype, place / out.name), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errors, env=_environment()
        )
        stopped_reading = False
        expired = threading.Event()
        timer = threading.Timer(time_limit, lambda: (expired.set(), process.kill())) if time_limit else None
        if timer:
            timer.daemon = True
            timer.start()
        try:
            try:
                with _open(fasta) as stream:
                    shutil.copyfileobj(stream, process.stdin)
                process.stdin.close()
            except BrokenPipeError:
                stopped_reading = True
            code = process.wait()
        except (OSError, EOFError, zlib.error) as error:
            _end(process)
            raise _unreadable(fasta, error) from None
        except BaseException:
            _end(process)
            raise
        finally:
            if timer:
                timer.cancel()
        if expired.is_set():
            raise _stopped("makeblastdb", time_limit)
        errors.seek(0)
        text = errors.read().decode(errors="replace")
    if code != 0:
        raise BlastError(f"makeblastdb failed for {fasta.name} (exit {code}): {_last_line(text)}")
    if stopped_reading:
        raise BlastError(f"makeblastdb stopped reading {fasta.name} before its end.")


def _end(process):
    process.kill()
    process.wait()


def _task(program, letters):
    if program != "blastn":
        return []
    return ["-task", "blastn-short" if len(letters) < SHORT_DNA else "blastn"]


def _run_search(program, db, letters, max_hits, evalue, dbtype, time_limit=None):
    with tempfile.NamedTemporaryFile("w", suffix=".fa") as query, _without_spaces(db.parent) as place:
        query.write(f">query\n{letters}\n")
        query.flush()
        command = [
            program, *_task(program, letters), "-db", str(place / db.name), "-query", query.name, "-evalue", repr(evalue),
            "-max_target_seqs", str(max_hits), "-max_hsps", str(max_hits), "-outfmt", f"6 {COLUMNS}",
        ]
        try:
            done = subprocess.run(command, capture_output=True, text=True, errors="replace", env=_environment(), timeout=time_limit)
        except subprocess.TimeoutExpired:
            raise _stopped(program, time_limit) from None
    if done.returncode != 0:
        raise BlastError(f"{program} failed (exit {done.returncode}): {_last_line(done.stderr)}")
    rows = [row.split("\t", 11) for row in done.stdout.split("\n") if row.strip()]
    rows.sort(key=lambda cells: (-float(cells[10]), float(cells[9])))
    hits = []
    for cells in rows[:max_hits]:
        start, end = int(cells[7]), int(cells[8])
        strand = None if dbtype == "prot" else ("plus" if start <= end else "minus")
        hits.append(
            Hit(
                subject=cells[0][:TITLE_LIMIT],
                title=cells[11][:TITLE_LIMIT],
                identity=float(cells[1]),
                length=int(cells[2]),
                mismatches=int(cells[3]),
                gaps=int(cells[4]),
                query_start=int(cells[5]),
                query_end=int(cells[6]),
                subject_start=start,
                subject_end=end,
                strand=strand,
                evalue=float(cells[9]),
                bitscore=float(cells[10]),
            )
        )
    return hits


def _last_line(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return (lines[-1] if lines else "no message")[:TITLE_LIMIT]
