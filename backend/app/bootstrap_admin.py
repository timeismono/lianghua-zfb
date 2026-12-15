import getpass
import re

from sqlalchemy import select

from app.database import SessionLocal
from app.models import User
from app.security import hash_password


def main() -> None:
    username = input("Initial username: ").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,80}", username):
        raise SystemExit("Username must be 3-80 characters: letters, numbers, dot, underscore or hyphen")
    password = getpass.getpass("Password (minimum 12 characters): ")
    confirm = getpass.getpass("Confirm password: ")
    if len(password) < 12:
        raise SystemExit("Password must contain at least 12 characters")
    if password != confirm:
        raise SystemExit("Passwords do not match")

    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)) is not None:
            raise SystemExit("Bootstrap refused: a user already exists; no public registration is available")
        db.add(User(username=username, password_hash=hash_password(password)))
        db.commit()
    print("Initial user created. Keep the password private; it cannot be retrieved.")


if __name__ == "__main__":
    main()
