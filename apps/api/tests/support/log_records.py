"""The API's log records, which do not propagate to the root logger that pytest captures."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager


@contextmanager
def recorded_logs() -> Iterator[list[logging.LogRecord]]:
    records: list[logging.LogRecord] = []

    class Recorder(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    recorder = Recorder()
    logger = logging.getLogger("seeband_api")
    logger.addHandler(recorder)
    try:
        yield records
    finally:
        logger.removeHandler(recorder)
