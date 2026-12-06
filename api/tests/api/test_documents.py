from __future__ import annotations

from http import HTTPStatus
from typing import Any
from uuid import uuid4

from httpx2 import AsyncClient

from api.models import Client, Document
from api.v0.clients.documents.schemas import DocumentCreate, DocumentResponse, DocumentUpdate
from api.v0.clients.schemas import ClientCreate, ClientResponse, ClientUpdate
from api.workflows.dbos_app import DOCUMENT_QUEUE, get_dbos_client
from tests.api.test_clients import create_client


async def create_client_and_document(
    api: AsyncClient,
    client_payload: ClientCreate | ClientUpdate | None = None,
    doc_payload: DocumentCreate | DocumentUpdate | None = None,
) -> tuple[ClientResponse, DocumentResponse]:
    client_resp = await create_client(api, client_payload)

    doc_data: dict[str, Any] = {
        "title": "Test Document",
        "content": "This is a test document content.",
    }
    if doc_payload is not None:
        doc_data.update(doc_payload.model_dump(mode="json", exclude_unset=True))

    document_resp = await api.post(
        f"/v0/clients/{client_resp.id}/documents",
        json=doc_data,
    )
    assert document_resp.status_code == HTTPStatus.CREATED
    doc_data_res = document_resp.json()

    return client_resp, DocumentResponse.model_validate(doc_data_res)


async def test_create_document_normal(api: AsyncClient) -> None:
    _, doc = await create_client_and_document(api)
    assert doc.title == "Test Document"
    assert doc.content == "This is a test document content."
    assert doc.state == "pending"
    assert doc.embedding_failure_count == 0
    assert doc.summary_failure_count == 0

    # Ensure DBOS ingestion job was enqueued in transaction
    client = get_dbos_client()
    queued_jobs = await client.list_queued_workflows_async(queue_name=DOCUMENT_QUEUE)
    assert len(queued_jobs) == 1
    assert queued_jobs[0].name == "process_document_workflow"
    assert queued_jobs[0].status == "ENQUEUED"
    assert queued_jobs[0].input is not None
    assert queued_jobs[0].input["args"] == (str(doc.id),)


async def test_create_document_client_not_found(api: AsyncClient) -> None:
    resp = await api.post(
        f"/v0/clients/{uuid4()}/documents",
        json={"title": "Test", "content": "Content"},
    )
    assert resp.status_code == HTTPStatus.NOT_FOUND


async def test_create_document_missing_fields(api: AsyncClient) -> None:
    client_res, _ = await create_client_and_document(api)
    resp = await api.post(
        f"/v0/clients/{client_res.id}/documents",
        json={"title": "Only title"},
    )
    assert resp.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


async def test_list_documents_pagination(
    api: AsyncClient,
    client: Client,
    documents: list[Document],
) -> None:
    resp = await api.get(f"/v0/clients/{client.id}/documents", params={"limit": 2})
    assert resp.status_code == HTTPStatus.OK
    data = resp.json()
    assert len(data["items"]) == 2
    assert data["next"] is not None
    page1_ids = [item["id"] for item in data["items"]]

    resp2 = await api.get(f"/v0/clients/{client.id}/documents", params={"limit": 2, "next": data["next"]})
    assert resp2.status_code == HTTPStatus.OK
    data2 = resp2.json()
    assert len(data2["items"]) == 2
    assert data2["next"] is not None
    page2_ids = [item["id"] for item in data2["items"]]

    resp3 = await api.get(f"/v0/clients/{client.id}/documents", params={"limit": 2, "next": data2["next"]})
    assert resp3.status_code == HTTPStatus.OK
    data3 = resp3.json()
    assert len(data3["items"]) == 1
    assert data3["next"] is None
    page3_ids = [item["id"] for item in data3["items"]]

    all_paginated_ids = page1_ids + page2_ids + page3_ids
    assert len(all_paginated_ids) == len(set(all_paginated_ids)) == 5
    assert set(all_paginated_ids) == {str(doc.id) for doc in documents}


async def test_list_documents_invalid_cursor(api: AsyncClient) -> None:
    client_res, _ = await create_client_and_document(api)
    resp = await api.get(f"/v0/clients/{client_res.id}/documents", params={"next": "not-a-valid-cursor"})
    assert resp.status_code == HTTPStatus.BAD_REQUEST


async def test_update_document(api: AsyncClient) -> None:
    _, doc = await create_client_and_document(api)
    assert doc.updated_at is None
    resp = await api.put(
        f"/v0/clients/{doc.client_id}/documents/{doc.id}",
        json={"title": "Updated Title"},
    )
    assert resp.status_code == HTTPStatus.OK
    data = resp.json()
    assert data["title"] == "Updated Title"
    assert data["content"] == doc.content
    assert data["updated_at"] is not None

    # Ensure DBOS re-ingestion job was enqueued for the content update
    client = get_dbos_client()
    queued_jobs = await client.list_queued_workflows_async(queue_name=DOCUMENT_QUEUE)
    # 1 job from initial creation + 1 job from title update
    assert len(queued_jobs) == 2
    assert all(job.name == "process_document_workflow" for job in queued_jobs)
    assert all(job.status == "ENQUEUED" for job in queued_jobs)
    assert all(job.input is not None and job.input["args"] == (str(doc.id),) for job in queued_jobs)


async def test_update_document_not_found(api: AsyncClient) -> None:
    client_res, _ = await create_client_and_document(api)
    resp = await api.put(
        f"/v0/clients/{client_res.id}/documents/{uuid4()}",
        json={"title": "Updated Title"},
    )
    assert resp.status_code == HTTPStatus.NOT_FOUND


async def test_update_document_prohibits_moving_between_clients(api: AsyncClient) -> None:
    _, doc_a = await create_client_and_document(
        api,
        client_payload=ClientCreate(first_name="Client", last_name="A", email="a@example.com"),
    )
    client_b = await create_client(
        api,
        ClientCreate(first_name="Client", last_name="B", email="b@example.com"),
    )

    # Attempting to update or access Document A under Client B returns 404
    resp = await api.put(
        f"/v0/clients/{client_b.id}/documents/{doc_a.id}",
        json={"title": "Hijacked"},
    )
    assert resp.status_code == HTTPStatus.NOT_FOUND


async def test_delete_document(api: AsyncClient) -> None:
    _, doc = await create_client_and_document(api)
    resp = await api.delete(f"/v0/clients/{doc.client_id}/documents/{doc.id}")
    assert resp.status_code == HTTPStatus.NO_CONTENT

    doc_list = await api.get(f"/v0/clients/{doc.client_id}/documents")
    assert doc_list.status_code == HTTPStatus.OK
    assert doc_list.json()["items"] == []
