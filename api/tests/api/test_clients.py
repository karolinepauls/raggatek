from __future__ import annotations

from http import HTTPStatus
from typing import Any
from uuid import uuid4

from httpx2 import AsyncClient

from api.v0.clients.schemas import ClientCreate, ClientResponse, ClientUpdate


async def create_client(
    api: AsyncClient,
    payload: ClientCreate | ClientUpdate | None = None,
) -> ClientResponse:
    data: dict[str, Any] = {
        "first_name": "John",
        "last_name": "Doe",
        "email": "john.doe@example.com",
    }
    if payload is not None:
        data.update(payload.model_dump(mode="json", exclude_unset=True))
    resp = await api.post("/v0/clients", json=data)
    assert resp.status_code == HTTPStatus.CREATED
    return ClientResponse.model_validate(resp.json())


async def test_create_client(api: AsyncClient) -> None:
    client_resp = await create_client(api)
    assert client_resp.first_name == "John"
    assert client_resp.last_name == "Doe"
    assert client_resp.email == "john.doe@example.com"
    assert client_resp.id is not None
    assert client_resp.created_at is not None


async def test_create_client_duplicate_email(api: AsyncClient) -> None:
    await create_client(api)
    resp = await api.post(
        "/v0/clients",
        json={
            "first_name": "Jane",
            "last_name": "Smith",
            "email": "john.doe@example.com",
        },
    )
    assert resp.status_code == HTTPStatus.CONFLICT


async def test_create_client_missing_required_fields(api: AsyncClient) -> None:
    resp = await api.post("/v0/clients", json={"first_name": "John"})
    assert resp.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


async def test_get_client(api: AsyncClient) -> None:
    created = await create_client(api)
    resp = await api.get(f"/v0/clients/{created.id}")
    assert resp.status_code == HTTPStatus.OK
    data = resp.json()
    assert data["id"] == str(created.id)
    assert data["email"] == created.email


async def test_get_client_not_found(api: AsyncClient) -> None:
    resp = await api.get(f"/v0/clients/{uuid4()}")
    assert resp.status_code == HTTPStatus.NOT_FOUND


async def test_list_clients_pagination(api: AsyncClient) -> None:
    created_ids = []
    for i in range(5):
        c = await create_client(
            api,
            ClientCreate(
                first_name=f"User{i}",
                last_name="Test",
                email=f"user{i}@example.com",
            ),
        )
        created_ids.append(str(c.id))

    resp = await api.get("/v0/clients", params={"limit": 2})
    assert resp.status_code == HTTPStatus.OK
    data = resp.json()
    assert len(data["items"]) == 2
    assert data["next"] is not None
    page1_ids = [item["id"] for item in data["items"]]

    resp2 = await api.get("/v0/clients", params={"limit": 2, "next": data["next"]})
    assert resp2.status_code == HTTPStatus.OK
    data2 = resp2.json()
    assert len(data2["items"]) == 2
    assert data2["next"] is not None
    page2_ids = [item["id"] for item in data2["items"]]

    resp3 = await api.get("/v0/clients", params={"limit": 2, "next": data2["next"]})
    assert resp3.status_code == HTTPStatus.OK
    data3 = resp3.json()
    assert len(data3["items"]) == 1
    assert data3["next"] is None
    page3_ids = [item["id"] for item in data3["items"]]

    all_paginated_ids = page1_ids + page2_ids + page3_ids
    assert len(all_paginated_ids) == len(set(all_paginated_ids)) == 5


async def test_list_clients_invalid_cursor(api: AsyncClient) -> None:
    resp = await api.get("/v0/clients", params={"next": "not-a-valid-cursor"})
    assert resp.status_code == HTTPStatus.BAD_REQUEST


async def test_update_client(api: AsyncClient) -> None:
    created = await create_client(api)
    assert created.updated_at is None
    resp = await api.put(
        f"/v0/clients/{created.id}",
        json={"first_name": "Updated"},
    )
    assert resp.status_code == HTTPStatus.OK
    data = resp.json()
    assert data["first_name"] == "Updated"
    assert data["last_name"] == created.last_name
    assert data["updated_at"] is not None


async def test_update_client_not_found(api: AsyncClient) -> None:
    resp = await api.put(
        f"/v0/clients/{uuid4()}",
        json={"first_name": "Ghost"},
    )
    assert resp.status_code == HTTPStatus.NOT_FOUND


async def test_update_client_duplicate_email(api: AsyncClient) -> None:
    c1 = await create_client(api, ClientCreate(first_name="User1", last_name="A", email="a@example.com"))
    await create_client(api, ClientCreate(first_name="User2", last_name="B", email="b@example.com"))

    resp = await api.put(
        f"/v0/clients/{c1.id}",
        json={"email": "b@example.com"},
    )
    assert resp.status_code == HTTPStatus.CONFLICT


async def test_delete_client(api: AsyncClient) -> None:
    created = await create_client(api)
    resp = await api.delete(f"/v0/clients/{created.id}")
    assert resp.status_code == HTTPStatus.NO_CONTENT

    resp2 = await api.get(f"/v0/clients/{created.id}")
    assert resp2.status_code == HTTPStatus.NOT_FOUND


async def test_delete_client_cascades_to_documents(api: AsyncClient) -> None:
    client_resp = await create_client(api)
    doc_resp = await api.post(
        f"/v0/clients/{client_resp.id}/documents",
        json={"title": "Test Doc", "content": "Hello world"},
    )
    assert doc_resp.status_code == HTTPStatus.CREATED

    resp = await api.delete(f"/v0/clients/{client_resp.id}")
    assert resp.status_code == HTTPStatus.NO_CONTENT

    doc_get = await api.get(f"/v0/clients/{client_resp.id}/documents")
    assert doc_get.status_code == HTTPStatus.NOT_FOUND
