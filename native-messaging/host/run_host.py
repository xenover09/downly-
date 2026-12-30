"""PyInstaller entry point for downly_native_host.exe.

This file intentionally has no non-stdlib imports other than downly_host so the
frozen executable stays small and starts quickly.
"""

from downly_host.main import main

if __name__ == "__main__":
    raise SystemExit(main())
