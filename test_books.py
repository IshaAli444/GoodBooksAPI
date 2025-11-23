# tests/test_books.py
import pytest
from httpx import AsyncClient
from app.main import app

@pytest.mark.asyncio
async def test_list_books():
    async with AsyncClient(app=app, base_url="http://test") as ac:
        r = await ac.get("/books?page=1&page_size=2")
    assert r.status_code==200
    data = r.json()
    assert "items" in data
