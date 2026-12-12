"""Document parents, move targets, and the upload-then-attach flow."""

from __future__ import annotations

import aiohttp
import pytest

from aiotripsy import (
    Document,
    TokenAuth,
    TripsyClient,
    TripsyResponseError,
    UploadTicket,
    async_upload_to_storage,
)

from .conftest import FakeTripsy
from .payloads import DOCUMENT


@pytest.fixture
def client(session: aiohttp.ClientSession, fake: FakeTripsy) -> TripsyClient:
    return TripsyClient(TokenAuth(session, "secret-token", host=fake.url))


async def test_more_than_one_child_parent_is_rejected(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    with pytest.raises(ValueError, match="at most one"):
        await client.async_get_documents(42, activity_id=1, hosting_id=2)

    assert fake.requests == []


@pytest.mark.parametrize(
    "targets",
    [{}, {"trip_id": 42, "hosting_id": 101}],
    ids=["no destination", "two destinations"],
)
async def test_document_move_needs_exactly_one_destination(
    client: TripsyClient, fake: FakeTripsy, targets: dict[str, int]
) -> None:
    with pytest.raises(ValueError, match="exactly one"):
        await client.async_move_document(55, **targets)

    assert fake.requests == []


async def test_automation_email_accepts_at_most_one_move_target(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    with pytest.raises(ValueError, match="at most one"):
        await client.async_update_automation_email(55, trip_id=42, activity_id=202)

    assert fake.requests == []


async def test_automation_email_rename_and_move_together(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("PATCH", "/v1/automation/emails/55", text="")

    await client.async_update_automation_email(55, subject="Itinerary", trip_id=42)

    assert fake.requests[0].json == {"subject": "Itinerary", "trip_id": 42}


def upload_ticket(fake: FakeTripsy) -> dict[str, object]:
    return {
        "upload_url": f"{fake.url}/s3/put?sig=abc",
        "method": "PUT",
        "headers": {"Content-Type": "application/pdf", "x-amz-meta-receipt": "r1"},
        "object_key": "documents/private/key.pdf",
        "bucket": "PRIVATE",
        "purpose": "document",
        "visibility": "private",
        "content_length": 5,
        "expires_at": "2026-10-02T12:15:00Z",
        "upload_token": "receipt-token",
    }


async def test_upload_document_prepares_uploads_and_attaches(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("POST", "/v1/storage/uploads", json_body=upload_ticket(fake))
    fake.add("PUT", "/s3/put", query={"sig": "abc"}, text="")
    fake.add("POST", "/v1/trip/42/hosting/101/documents", status=201, json_body=DOCUMENT)

    document = await client.async_upload_document(
        42,
        b"%PDF-",
        filename="booking.pdf",
        content_type="application/pdf",
        title="Booking",
        hosting_id=101,
    )

    prepare, put, attach = fake.requests
    assert prepare.json == {
        "purpose": "document",
        "filename": "booking.pdf",
        "content_type": "application/pdf",
        "content_length": 5,
        "parent_type": "hosting",
        "parent_id": 101,
    }
    assert put.body == b"%PDF-"
    assert put.headers["x-amz-meta-receipt"] == "r1"
    assert "Authorization" not in put.headers
    assert attach.json == {
        "url": "documents/private/key.pdf",
        "file_type": "application/pdf",
        "upload_token": "receipt-token",
        "title": "Booking",
    }
    assert isinstance(document, Document)


async def test_upload_document_to_the_trip_itself(client: TripsyClient, fake: FakeTripsy) -> None:
    fake.add("POST", "/v1/storage/uploads", json_body=upload_ticket(fake))
    fake.add("PUT", "/s3/put", query={"sig": "abc"}, text="")
    fake.add("POST", "/v1/trip/42/documents", status=201, json_body=DOCUMENT)

    await client.async_upload_document(
        42,
        b"%PDF-",
        filename="b.pdf",
        content_type="application/pdf",
        title="B",
        description="Notes",
    )

    assert fake.requests[0].json["parent_type"] == "trip"
    assert fake.requests[0].json["parent_id"] == 42
    assert fake.requests[2].json["description"] == "Notes"


async def test_failed_storage_upload_attaches_nothing(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("POST", "/v1/storage/uploads", json_body=upload_ticket(fake))
    fake.add("PUT", "/s3/put", query={"sig": "abc"}, status=403, text="SignatureDoesNotMatch")

    with pytest.raises(TripsyResponseError) as err:
        await client.async_upload_document(
            42, b"%PDF-", filename="b.pdf", content_type="application/pdf", title="B"
        )

    assert err.value.status == 403
    assert len(fake.requests) == 2


async def test_storage_rejection_is_not_reported_as_a_tripsy_permission_error(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("POST", "/v1/storage/uploads", json_body=upload_ticket(fake))
    fake.add("PUT", "/s3/put", query={"sig": "abc"}, status=403, text="<Error>Expired</Error>")

    with pytest.raises(TripsyResponseError) as err:
        await client.async_upload_document(
            42, b"%PDF-", filename="b.pdf", content_type="application/pdf", title="B"
        )

    assert type(err.value) is TripsyResponseError
    assert "storage" in str(err.value)
    assert "Expired" in str(err.value)


async def test_storage_upload_does_not_follow_redirects(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("PUT", "/s3/put", status=307, text="", headers={"Location": f"{fake.url}/elsewhere"})
    ticket = UploadTicket(upload_url=f"{fake.url}/s3/put", headers={})

    with pytest.raises(TripsyResponseError):
        await async_upload_to_storage(session, ticket, b"data")

    assert [r.path for r in fake.requests] == ["/s3/put"]


async def test_storage_upload_refuses_unexpected_methods(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    ticket = UploadTicket(upload_url=f"{fake.url}/s3/put", method="DELETE")

    with pytest.raises(TripsyResponseError, match="method"):
        await async_upload_to_storage(session, ticket, b"data")

    assert fake.requests == []
