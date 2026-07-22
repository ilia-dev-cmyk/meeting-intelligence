"""Settings behavior + repository edge cases + token lifecycle."""

from datetime import UTC, datetime, timedelta

from app.config import Settings
from app.core.security import generate_refresh_token, hash_refresh_token
from app.repositories.token import TokenRepository
from app.repositories.user import UserRepository
from app.utils.enums import Role
from tests.conftest import create_admin


def test_settings_database_url_precedence():
    s = Settings(database_url="postgresql+asyncpg://a:b@h:1/db")
    assert s.sqlalchemy_url == "postgresql+asyncpg://a:b@h:1/db"

    parts = Settings(
        database_url=None,
        postgres_user="u",
        postgres_password="p",
        postgres_host="db",
        postgres_port=5433,
        postgres_db="meetings",
    )
    assert parts.sqlalchemy_url == "postgresql+asyncpg://u:p@db:5433/meetings"


def test_settings_provider_resolution():
    auto = {"llm_provider": "auto", "whisper_provider": "auto", "embedding_provider": "auto"}
    offline = Settings(openai_api_key=None, **auto)
    assert offline.resolve_llm_provider() == "stub"
    assert offline.resolve_whisper_provider() == "stub"
    assert offline.resolve_embedding_provider() == "hash"

    online = Settings(openai_api_key="sk-x", **auto)
    assert online.resolve_llm_provider() == "openai"
    assert online.resolve_whisper_provider() == "openai"
    assert online.resolve_embedding_provider() == "openai"

    forced = Settings(openai_api_key="sk-x", **{**auto, "llm_provider": "stub"})
    assert forced.resolve_llm_provider() == "stub"


def test_settings_cors_split_and_upload_limit():
    s = Settings(cors_origins="https://a.com, https://b.com", max_upload_size_mb=2)
    assert s.cors_origins == ["https://a.com", "https://b.com"]
    assert s.max_upload_bytes == 2 * 1024 * 1024


def test_settings_celery_urls_default_to_redis():
    s = Settings(redis_url="redis://r:6379/3")
    assert s.broker_url == "redis://r:6379/3"
    assert s.result_backend == "redis://r:6379/3"


async def test_token_repository_lifecycle(db):
    admin = await create_admin(db)
    repo = TokenRepository(db)
    raw = generate_refresh_token()
    await repo.issue(admin.id, hash_refresh_token(raw), days=7)
    await db.commit()

    found = await repo.get_by_hash(hash_refresh_token(raw))
    assert found is not None
    assert TokenRepository.is_valid(found)

    await repo.revoke(found)
    await db.commit()
    assert not TokenRepository.is_valid(found)

    # expired tokens are invalid
    stale = await repo.issue(admin.id, hash_refresh_token(generate_refresh_token()), days=0)
    stale.expires_at = datetime.now(UTC) - timedelta(days=1)
    assert not TokenRepository.is_valid(stale)

    # revoke-all helper
    await repo.issue(admin.id, hash_refresh_token(generate_refresh_token()), days=7)
    await repo.issue(admin.id, hash_refresh_token(generate_refresh_token()), days=7)
    await repo.revoke_all_for_user(admin.id)
    await db.commit()
    remaining = await repo.get_by_hash(hash_refresh_token(raw))
    assert remaining is not None


async def test_user_repository_role_and_lookup(db):
    admin = await create_admin(db)
    repo = UserRepository(db)
    assert (await repo.get_by_email("ADMIN@example.com")) is not None  # lower-cased lookup
    assert (await repo.get_by_email("nobody@example.com")) is None

    await repo.set_role(admin, Role.user)
    await repo.set_active(admin, False)
    await db.commit()
    fetched = await repo.get(admin.id)
    assert fetched.role == Role.user
    assert fetched.is_active is False

    users, total = await repo.list(0, 10)
    assert total == 1 and users[0].email == "admin@example.com"
    assert await repo.count() == 1
