"""Remove all account records from the configured bookstore data directory."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.store import Store


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()

    store = Store()
    store.replace_users([])
    print(f"Cleared all account records in {store.path('users.json')}")


if __name__ == "__main__":
    main()
