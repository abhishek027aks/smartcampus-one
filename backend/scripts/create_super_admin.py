"""Create a platform administrator using an interactive password prompt."""

import argparse
from getpass import getpass

from sqlalchemy.exc import IntegrityError

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import User


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    email = args.email.strip().lower()
    name = args.name.strip()
    if "@" not in email or not name or len(name) > 150 or len(email) > 255:
        parser.error("Enter a valid email and name.")
    password = getpass("Password: ")
    if not 12 <= len(password.encode("utf-8")) <= 72:
        parser.error("The password must be 12 to 72 bytes.")
    if password != getpass("Confirm password: "):
        parser.error("Passwords do not match.")
    with SessionLocal() as db:
        db.add(User(
            full_name=name, email=email, password_hash=hash_password(password),
            role="super_admin", college_id=None,
        ))
        try:
            db.commit()
        except IntegrityError:
            parser.exit(1, "An account with that email already exists.\n")
    print("Platform administrator created.")


if __name__ == "__main__":
    main()
