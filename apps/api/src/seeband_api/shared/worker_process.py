"""What every worker process shares: its setup, and the failure it reports. No web framework."""

import importlib
import multiprocessing
import os
import threading
import warnings


class CalculationFailed(Exception):
    """Carries a safe exception type and optional finite-root domain code from the worker."""

    def __init__(self, exception_type: str, detail_code: str | None = None) -> None:
        super().__init__(exception_type)
        self.detail_code = detail_code


def _exit_when_parent_exits() -> None:
    parent = multiprocessing.parent_process()
    assert parent is not None
    parent.join()
    os._exit(0)


def initialise_worker() -> None:
    # A server stopped by a signal does not get to shut its pool down, so a worker would wait for
    # work for ever. This also covers a server that was killed.
    if multiprocessing.parent_process() is not None:
        threading.Thread(target=_exit_when_parent_exits, daemon=True).start()
    # The core warns on overflow for ordinary parameters, which would flood the log on every slider
    # move. A result that is not finite reaches the client as null.
    warnings.simplefilter("ignore")
    # Test version of the neural start only: never set in production.
    if os.environ.get("SEEBAND_NEURAL_NET_DIR"):
        importlib.import_module("neural_start.site_search").install()


def warm_up() -> None:
    """Does nothing. Submitting it makes the pool start a worker before the first request."""
