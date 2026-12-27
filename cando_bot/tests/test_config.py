from app.config import Settings


def test_postgres_provider_urls_are_normalized_for_asyncpg():
    assert Settings(database_url="postgres://u:p@db.example:5432/cando").database_url == (
        "postgresql+asyncpg://u:p@db.example:5432/cando"
    )
    assert Settings(database_url="postgresql://u:p@db.example:5432/cando").database_url == (
        "postgresql+asyncpg://u:p@db.example:5432/cando"
    )
    assert Settings(database_url="postgresql+asyncpg://u:p@db.example:5432/cando").database_url == (
        "postgresql+asyncpg://u:p@db.example:5432/cando"
    )
