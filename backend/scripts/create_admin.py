"""Create (or promote) an admin user.

Usage:
    python -m scripts.create_admin --email admin@example.com --password secret123 --name "Admin"
"""

import argparse
import asyncio

from sqlalchemy.pool import NullPool

from app.config import get_settings
from app.core.db import build_engine, build_session_factory
from app.core.security import hash_password
from app.models.user import User
from app.repositories.user import UserRepository
from app.utils.enums import Role


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--name", default="Administrator")
    args = parser.parse_args()

    settings = get_settings()
    engine = build_engine(settings, poolclass=NullPool)
    factory = build_session_factory(engine)
    async with factory() as db:
        repo = UserRepository(db)
        user = await repo.get_by_email(args.email)
        if user:
            user.role = Role.admin
            user.hashed_password = hash_password(args.password)
            print(f"Promoted existing user {args.email} to admin.")
        else:
            user = User(
                email=args.email.lower(),
                full_name=args.name,
                hashed_password=hash_password(args.password),
                role=Role.admin,
            )
            db.add(user)
            print(f"Created admin user {args.email}.")
        await db.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
