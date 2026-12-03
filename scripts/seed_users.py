"""Create the starting accounts, taboo list and finance summary.

Run:  python scripts/seed_users.py [--force]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import models as m
from core.store import Store

USERS = [
    m.SuperUser("su1", "Store Manager"),
    m.RegisteredCustomer("rc1", "Demo Customer One", balance=100.00),
    m.RegisteredCustomer("rc2", "Demo Customer Two", balance=20.00),
    m.VIPCustomer("vc1", "Demo VIP", balance=250.00),
]

TABOO = {"damn", "crap", "idiot", "stupid", "moron", "trash"}


def seed(store: Store, force: bool = False) -> bool:
    """Seed missing files. Existing accounts are only replaced with force."""
    created = False
    if force or not store.load("users"):
        store.replace_users(USERS)
        created = True
    if not (store.data_dir / "taboo.txt").exists():
        store.save_taboo(m.TabooList(set(TABOO)))
    if not (store.data_dir / "lists.json").exists():
        store.save_lists(m.BookLists())
    return created


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force", action="store_true", help="overwrite the existing users.json"
    )
    args = parser.parse_args()
    if seed(Store(), args.force):
        print(f"Created {len(USERS)} accounts: " + ", ".join(u.user_id for u in USERS))
    else:
        print("users.json already has accounts; left unchanged (use --force).")


if __name__ == "__main__":
    main()
