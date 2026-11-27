"""Set up the app's own limited database login ("stray_app") without ever
sending its password anywhere.

It makes a random password, writes it into .env, and prints one SQL line to run
in the Supabase SQL editor. That line contains only a SCRAM "verifier": enough
for Postgres to check the password, but it can't be turned back into it.

    python3 scripts/create_db_login.py --project-ref abcd1234 --pooler-host aws-1-ap-south-1.pooler.supabase.com

Find both values in Supabase: Connect → Session pooler connection string.
"""

import argparse
import base64
import hashlib
import hmac
import os
import secrets
import sys
from pathlib import Path

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def scram_verifier(password: str, iterations: int = 4096) -> str:
    """What Postgres stores for a SCRAM-SHA-256 password (RFC 5802)."""
    salt = os.urandom(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    client_key = hmac.new(salted, b"Client Key", "sha256").digest()
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.new(salted, b"Server Key", "sha256").digest()
    b64 = lambda b: base64.b64encode(b).decode()
    return f"SCRAM-SHA-256${iterations}:{b64(salt)}${b64(stored_key)}:{b64(server_key)}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project-ref", required=True, help="Supabase project id, e.g. abcd1234")
    parser.add_argument("--pooler-host", required=True, help="e.g. aws-1-ap-south-1.pooler.supabase.com")
    parser.add_argument("--force", action="store_true", help="overwrite an existing .env")
    args = parser.parse_args()

    if ENV_PATH.exists() and not args.force:
        sys.exit(f"{ENV_PATH} already exists. Use --force to replace it.")

    password = secrets.token_urlsafe(32)       # URL-safe, so it needs no escaping in DATABASE_URL
    ENV_PATH.write_text(
        "# Local settings. Never commit this file.\n"
        f"DATABASE_URL=postgresql://stray_app.{args.project_ref}:{password}@{args.pooler_host}:5432/postgres\n"
        f"SECRET_KEY={secrets.token_urlsafe(32)}\n"
    )
    ENV_PATH.chmod(0o600)                       # readable by you only

    print(f"Wrote {ENV_PATH}\n")
    print("Now run this in the Supabase SQL editor, then apply migrations/003_app_role.sql and later:\n")
    print(f"create role stray_app login password '{scram_verifier(password)}';")


if __name__ == "__main__":
    main()
