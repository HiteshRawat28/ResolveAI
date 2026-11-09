import pytest
from pydantic import ValidationError
from resolveai_api.config import ApiSettings


def test_database_url_requires_async_postgres() -> None:
    with pytest.raises(ValidationError, match="postgresql\\+asyncpg"):
        ApiSettings(database_url="sqlite:///resolveai.db")
