"""Whether the compiled loops keep their machine code on disk, for the API's image (#448).

Each compiled loop compiles when its module is imported, which made the API start seconds later.
The image compiles them once while it is built, into `NUMBA_CACHE_DIR`, for a generic CPU
(`NUMBA_CPU_NAME=generic`) so that the code suits any machine of that architecture, and the
container then loads them from there (see `deploy/api.Dockerfile`).

Without `NUMBA_CACHE_DIR`, as in development and tests, nothing is cached: numba would otherwise
write next to the sources, and a read-only file system with no cache directory fails the import.
"""

import os

CACHE = bool(os.environ.get("NUMBA_CACHE_DIR"))
