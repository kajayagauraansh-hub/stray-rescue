"""Create an admin account from the terminal.

Admins can't sign up through the website, so nobody can make themselves one.

    .venv/bin/python -m app.create_admin you@example.com
"""

import getpass
import sys

from sqlalchemy import text

from app.auth import MIN_PASSWORD_LENGTH, hash_password
from app.db import get_engine


def main() -> None:
    if len(sys.argv) != 2 or "@" not in sys.argv[1]:
        sys.exit("Usage: python -m app.create_admin you@example.com")
    email = sys.argv[1].strip().lower()

    password = getpass.getpass("New admin password: ")
    if len(password) < MIN_PASSWORD_LENGTH:
        sys.exit(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if getpass.getpass("Type it again: ") != password:
        sys.exit("Passwords don't match.")

    with get_engine().begin() as conn:
        if conn.execute(text("select 1 from staff_users where lower(email) = :e"), {"e": email}).first():
            sys.exit("An account with that email already exists.")
        conn.execute(
            text("insert into staff_users (email, password_hash, role) values (:e, :h, 'admin')"),
            {"e": email, "h": hash_password(password)},
        )
    print(f"Admin account created for {email}. Log in at /login.")


if __name__ == "__main__":
    main()
