"""Εργαλεία γραμμής εντολών.

    python -m app.cli import-openings
    python -m app.cli import-puzzles --limit 500000 [--source URL_ή_αρχείο]
    python -m app.cli reset-password EMAIL NEW_PASSWORD
    python -m app.cli invite [σημείωση]
"""
import argparse
import logging

from . import db


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("import-openings", help="Ονόματα ανοιγμάτων (lichess-org/chess-openings, CC0)")
    ip = sub.add_parser("import-puzzles", help="Βάση puzzles του Lichess (CC0)")
    ip.add_argument("--limit", type=int, default=500_000)
    ip.add_argument("--source", default=None, help="URL ή τοπικό .csv/.csv.zst")
    ip.add_argument("--min-popularity", type=int, default=80)
    ip.add_argument("--min-plays", type=int, default=300)
    rp = sub.add_parser("reset-password")
    rp.add_argument("email")
    rp.add_argument("password")
    inv = sub.add_parser("invite")
    inv.add_argument("note", nargs="?", default="")
    a = p.parse_args()

    db.init()
    conn = db.connect()
    if a.cmd == "import-openings":
        from .openings import download_opening_names

        print(f"{download_opening_names(conn)} opening names imported")
    elif a.cmd == "import-puzzles":
        from .puzzles import PUZZLE_DB_URL, import_lichess

        n = import_lichess(conn, a.source or PUZZLE_DB_URL, a.limit, a.min_popularity, a.min_plays)
        conn.execute("DELETE FROM settings WHERE key='puzzle_themes'")
        print(f"{n} puzzles imported")
    elif a.cmd == "reset-password":
        from .auth import hash_password

        cur = conn.execute("UPDATE users SET password_hash=? WHERE email=?", (hash_password(a.password), a.email))
        print("ok" if cur.rowcount else "user not found")
    elif a.cmd == "invite":
        from .auth import new_invite_code

        code = new_invite_code()
        conn.execute("INSERT INTO invites(code, note) VALUES(?, ?)", (code, a.note))
        print(code)


if __name__ == "__main__":
    main()
