"""List unclassified deals by default. Only explicit reviewed IDs can change."""
import argparse
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3
from database import DB_PATH


def review(path, ids=(), backup_dir=None):
    path = Path(path).resolve(strict=True)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as src:
        if not ids:
            for row in src.execute("""SELECT d.deal_id,c.company_name,d.title,d.stage
                FROM deals d LEFT JOIN clients c ON c.client_id=d.client_id
                WHERE d.status IS NULL ORDER BY d.deal_id"""):
                print(*row, sep=" | ")
            print("Read only. Confirm that each selected deal really is open and in Discovery.")
            return
        target = backup_dir or Path.home() / "CloudSwiftBackups"
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
        backup = target / datetime.now().strftime("crm-%Y%m%d-%H%M%S-%f.db")
        backup.touch(mode=0o600, exist_ok=False)
        with closing(sqlite3.connect(backup)) as dest:
            src.backup(dest)
            if dest.execute("PRAGMA quick_check").fetchall() != [('ok',)]:
                raise RuntimeError("Backup verification failed")
        print("Verified backup", backup)
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        for did in ids:
            changed = db.execute("""UPDATE deals SET status='OPEN',stage='Discovery'
                WHERE deal_id=? AND status IS NULL AND stage IS NULL""", (did,))
            if changed.rowcount != 1:
                raise ValueError(f"Skipped {did}. Unknown ID or already classified. Batch rolled back.")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Relationship error. Batch rolled back.")
    print("Updated", len(ids), "reviewed deals.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm-open-discovery", nargs="+", metavar="DEAL_ID")
    args = parser.parse_args()
    print("Database", DB_PATH)
    review(DB_PATH, args.confirm_open_discovery)
