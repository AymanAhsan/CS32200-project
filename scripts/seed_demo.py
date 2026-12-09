"""Create an isolated Smart Bookstore demo with four accounts and report ratings."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import config
from core import models as m
from core.store import Store, StoreError
from scripts.seed_users import seed

REPORT_RATINGS = (("gb1342", 5), ("gb98", 1))
REGISTRATION_ID = "demo_guest"


def seed_demo(source: Store, directory: Path) -> None:
    """Publish a fresh demo directory after all the fixture data is ready."""
    directory = directory.resolve()
    if directory.is_relative_to(source.data_dir):
        raise StoreError("Choose a demo directory outside the source data directory.")
    if directory.exists():
        raise FileExistsError(f"{directory} already exists. Choose a new directory.")

    directory.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".demo-seed-", dir=directory.parent) as staging:
        staged = Path(staging) / "demo"
        store = Store(staged / "data")
        source.copy_catalogue_assets(store)
        for book_id, _ in REPORT_RATINGS:
            if store.get_book(book_id) is None:
                raise StoreError(
                    f"The source catalogue is missing demo title {book_id}."
                )

        seed(store)
        for book_id, stars in REPORT_RATINGS:
            for _ in range(3):
                store.save_rating(m.Rating(None, book_id, stars), weight=1.0)
        staged.rename(directory)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory for the demo")
    args = parser.parse_args()
    directory = args.directory.resolve()
    try:
        seed_demo(Store(config.ROOT_DIR / "data"), directory)
    except (OSError, StoreError) as error:
        parser.exit(1, f"Could not create the demo: {error}\n")

    print(f"Demo created at {directory}")
    print(f"Use {REGISTRATION_ID} as the new user ID in Register.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
