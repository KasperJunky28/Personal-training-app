"""Shared setup for the tests (pytest loads this file automatically).

Every test gets its own empty SQLite file in a temporary folder, so the
tests never touch blog.db and never depend on each other.
"""
import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from database import Base, get_db
from main import app
from models import Users_table, exercises_table


@pytest.fixture
def db(tmp_path):
    """Session factory for a fresh, empty test database."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}", poolclass=NullPool)

    async def create_tables():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(create_tables())
    yield async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    asyncio.run(engine.dispose())


@pytest.fixture
def client(db):
    """A client that calls the app, with every route using the test database."""
    async def get_test_db():
        async with db() as session:
            yield session

    app.dependency_overrides[get_db] = get_test_db
    # Not "with TestClient(app)": that would run the lifespan in main.py, which opens blog.db.
    yield TestClient(app)
    app.dependency_overrides.clear()


def sign_up_and_log_in(client, first_name, email, password="secret123"):
    """Create a user through the API, log in through the API, and return what the tests need."""
    response = client.post("/users", json={
        "first_name": first_name, "last_name": "Test", "email": email, "password": password,
    })
    assert response.status_code == 201, response.text
    user = response.json()

    response = client.post("/users/token", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]

    return {**user, "password": password, "token": token, "headers": {"Authorization": f"Bearer {token}"}}


@pytest.fixture
def alice(client):
    return sign_up_and_log_in(client, "Alice", "alice@example.com")


@pytest.fixture
def bob(client):
    return sign_up_and_log_in(client, "Bob", "bob@example.com")


@pytest.fixture
def user_row(db):
    """Read a user straight from the test database, bypassing the API (None if missing)."""
    def read(user_id):
        async def query():
            async with db() as session:
                result = await session.execute(select(Users_table).where(Users_table.id == user_id))
                return result.scalars().first()
        return asyncio.run(query())
    return read


@pytest.fixture
def public_exercise(db):
    """A public exercise (user_id NULL). The API can't create these, so it goes straight into the database."""
    async def add():
        async with db() as session:
            exercise = exercises_table(title="Squat", body_part="legs", user_id=None)
            session.add(exercise)
            await session.commit()
            return {"id": exercise.id, "title": exercise.title, "body_part": exercise.body_part}
    return asyncio.run(add())
