from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import ConfigDict, Field

from api.v0.clients.documents.schemas import DocumentResponse
from api.v0.clients.schemas import ClientResponse


class ClientSearchResult(ClientResponse):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    type: Literal["client"] = "client"
    score: float = Field(default=0.0, description="Search match relevance score")


class DocumentSearchResult(DocumentResponse):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    client_id: UUID = Field(validation_alias="client_public_id", serialization_alias="client_id")
    type: Literal["document"] = "document"
    score: float = Field(default=0.0, description="Search match relevance score (cosine similarity)")
    snippet: str | None = Field(default=None, description="Most relevant matching chunk snippet")


SearchResult = Annotated[ClientSearchResult | DocumentSearchResult, Field(discriminator="type")]
