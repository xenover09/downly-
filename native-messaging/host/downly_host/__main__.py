"""Allow ``python -m downly_host``."""

from .main import main

if __name__ == "__main__":
    raise SystemExit(main())
