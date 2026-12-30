class BioDbCoReError(Exception):
    exit_code = 1


class UsageError(BioDbCoReError):
    exit_code = 2


class FetchError(BioDbCoReError):
    exit_code = 1


class SizeLimitError(FetchError):
    exit_code = 1


class SourceError(BioDbCoReError):
    exit_code = 1


def write_failure(error):
    return f"Cannot write {error.filename or 'a file'}: {error.strerror or error}."
