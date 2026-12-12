"""Every client method sends the documented request and parses the documented response."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

import aiohttp
import pytest

from aiotripsy import (
    Activity,
    AlternativeEmail,
    AuthUser,
    AutomationEmail,
    BookingEmail,
    Category,
    Collaborator,
    CollaboratorPermissions,
    Document,
    DocumentDownload,
    Expense,
    Favorite,
    Hosting,
    TokenAuth,
    Transportation,
    Trip,
    TripsyClient,
    UploadTicket,
    User,
    UserSummary,
)

from .conftest import FakeTripsy
from .payloads import (
    ACTIVITY,
    ALTERNATIVE_EMAIL,
    AUTH_USER,
    AUTOMATION_EMAIL_ITEM,
    CATEGORY,
    COLLABORATOR,
    DOCUMENT,
    DOCUMENT_DOWNLOAD,
    EMAIL_DETAIL,
    EXPENSE,
    FAVORITE,
    HOSTING,
    PERMISSIONS_UPDATE,
    PROFILE,
    PUBLIC_UPLOAD,
    TRANSPORTATION,
    TRIP,
    TRIP_DOCUMENT,
    page,
)

SINCE = datetime(2026, 3, 15, tzinfo=UTC)
SINCE_PARAM = "2026-03-15T00:00:00Z"
P1 = {"page": "1"}


@dataclass
class Route:
    """One client call and the HTTP exchange it should produce."""

    id: str
    call: Callable[[TripsyClient], Awaitable[Any]]
    method: str
    path: str
    query: dict[str, str] = field(default_factory=dict)
    sent: Any = None
    status: int = 200
    reply: Any = None
    check: Callable[[Any], bool] = lambda result: result is None


ROUTES = [
    # --- account ---------------------------------------------------------------
    Route(
        "update_me",
        lambda c: c.async_update_me({"name": "New", "timezone": "Europe/Rome"}),
        "PATCH",
        "/v1/me",
        sent={"name": "New", "timezone": "Europe/Rome"},
        reply=PROFILE,
        check=lambda r: isinstance(r, User) and r.default_currency == "USD",
    ),
    Route(
        "get_auth_user",
        lambda c: c.async_get_auth_user(),
        "GET",
        "/auth/user/",
        reply=AUTH_USER,
        check=lambda r: isinstance(r, AuthUser) and r.pk == 1,
    ),
    Route(
        "update_auth_user",
        lambda c: c.async_update_auth_user({"first_name": "Test"}),
        "PATCH",
        "/auth/user/",
        sent={"first_name": "Test"},
        reply={**AUTH_USER, "first_name": "Test"},
        check=lambda r: isinstance(r, AuthUser) and r.first_name == "Test",
    ),
    Route(
        "change_password",
        lambda c: c.async_change_password("n3w-pass"),
        "POST",
        "/auth/password/change/",
        sent={"new_password1": "n3w-pass", "new_password2": "n3w-pass"},
        reply={"detail": "New password has been saved."},
    ),
    Route(
        "logout",
        lambda c: c.async_logout(),
        "POST",
        "/auth/logout/",
        reply={"detail": "Successfully logged out."},
    ),
    # --- alternative emails ------------------------------------------------------
    Route(
        "get_emails",
        lambda c: c.async_get_emails(),
        "GET",
        "/v1/emails",
        P1,
        reply=page(ALTERNATIVE_EMAIL),
        check=lambda r: isinstance(r[0], AlternativeEmail) and r[0].email == "work@example.com",
    ),
    Route(
        "add_email",
        lambda c: c.async_add_email("work@example.com"),
        "POST",
        "/v1/emails/add",
        sent={"email": "work@example.com"},
        status=201,
        reply={"success": True},
    ),
    Route(
        "delete_email",
        lambda c: c.async_delete_email(10),
        "DELETE",
        "/v1/emails/10",
        reply={"success": True},
    ),
    # --- automation inbox ------------------------------------------------------
    Route(
        "get_automation_emails",
        lambda c: c.async_get_automation_emails(),
        "GET",
        "/v1/automation/emails",
        P1,
        reply=page(AUTOMATION_EMAIL_ITEM),
        check=lambda r: isinstance(r[0], AutomationEmail) and r[0].attachments_count == 2,
    ),
    Route(
        "get_automation_email",
        lambda c: c.async_get_automation_email(55),
        "GET",
        "/v1/automation/emails/55",
        reply=EMAIL_DETAIL,
        check=lambda r: r.attachments[0].filename == "boarding_pass.pdf",
    ),
    Route(
        "rename_automation_email",
        lambda c: c.async_update_automation_email(55, subject="Renamed"),
        "PATCH",
        "/v1/automation/emails/55",
        sent={"subject": "Renamed"},
    ),
    Route(
        "move_automation_email",
        lambda c: c.async_update_automation_email(55, hosting_id=101),
        "PATCH",
        "/v1/automation/emails/55",
        sent={"hosting_id": 101},
    ),
    Route(
        "delete_automation_email",
        lambda c: c.async_delete_automation_email(55),
        "DELETE",
        "/v1/automation/emails/55",
        reply={"success": True},
    ),
    # --- trips -----------------------------------------------------------------
    Route(
        "get_trip",
        lambda c: c.async_get_trip(42),
        "GET",
        "/v1/trips/42",
        reply=TRIP,
        check=lambda r: isinstance(r, Trip) and r.cover_gradient == 3,
    ),
    Route(
        "create_trip",
        lambda c: c.async_create_trip({"name": "Italy", "starts_at": date(2026, 6, 1)}),
        "POST",
        "/v1/trips",
        sent={"name": "Italy", "starts_at": "2026-06-01"},
        status=201,
        reply=TRIP,
        check=lambda r: isinstance(r, Trip) and r.id == 42,
    ),
    Route(
        "update_trip",
        lambda c: c.async_update_trip(42, {"hidden": True}),
        "PATCH",
        "/v1/trips/42",
        sent={"hidden": True},
        reply={**TRIP, "hidden": True},
        check=lambda r: r.hidden is True,
    ),
    Route("delete_trip", lambda c: c.async_delete_trip(42), "DELETE", "/v1/trips/42", status=204),
    # --- transportations ---------------------------------------------------------
    Route(
        "filter_transportations",
        lambda c: c.async_get_transportations(42, transportation_type="airplane"),
        "GET",
        "/v2/trip/42/transportations",
        {"page": "1", "transportationType": "airplane"},
        reply=page(TRANSPORTATION),
        check=lambda r: r[0].id == 303,
    ),
    Route(
        "get_transportation",
        lambda c: c.async_get_transportation(42, 303),
        "GET",
        "/v2/trip/42/transportation/303",
        reply=TRANSPORTATION,
        check=lambda r: isinstance(r, Transportation) and r.seat_class == "economy",
    ),
    Route(
        "create_transportation",
        lambda c: c.async_create_transportation(42, {"name": "Flight to Rome"}),
        "POST",
        "/v1/trip/42/transportations",
        sent={"name": "Flight to Rome"},
        status=201,
        reply=TRANSPORTATION,
        check=lambda r: r.id == 303,
    ),
    Route(
        "update_transportation",
        lambda c: c.async_update_transportation(42, 303, {"departure_gate": "C1"}),
        "PATCH",
        "/v1/trip/42/transportation/303",
        sent={"departure_gate": "C1"},
        reply={**TRANSPORTATION, "departure_gate": "C1"},
        check=lambda r: r.departure_gate == "C1",
    ),
    Route(
        "move_transportation",
        lambda c: c.async_move_transportation(42, 303, to_trip_id=43),
        "PATCH",
        "/v1/trip/42/transportation/303",
        sent={"update_trip": 43},
    ),
    Route(
        "delete_transportation",
        lambda c: c.async_delete_transportation(42, 303),
        "DELETE",
        "/v1/trip/42/transportation/303",
        status=204,
    ),
    # --- hostings -----------------------------------------------------------------
    Route(
        "get_hosting",
        lambda c: c.async_get_hosting(42, 101),
        "GET",
        "/v2/trip/42/hosting/101",
        reply=HOSTING,
        check=lambda r: isinstance(r, Hosting) and r.room_number == "402",
    ),
    Route(
        "create_hosting",
        lambda c: c.async_create_hosting(42, {"name": "Hotel Eden"}),
        "POST",
        "/v1/trip/42/hostings",
        sent={"name": "Hotel Eden"},
        status=201,
        reply=HOSTING,
        check=lambda r: r.id == 101,
    ),
    Route(
        "update_hosting",
        lambda c: c.async_update_hosting(42, 101, {"room_number": "403"}),
        "PATCH",
        "/v1/trip/42/hosting/101",
        sent={"room_number": "403"},
        reply={**HOSTING, "room_number": "403"},
        check=lambda r: r.room_number == "403",
    ),
    Route(
        "move_hosting",
        lambda c: c.async_move_hosting(42, 101, to_trip_id=43),
        "PATCH",
        "/v1/trip/42/hosting/101",
        sent={"update_trip": 43},
    ),
    Route(
        "delete_hosting",
        lambda c: c.async_delete_hosting(42, 101),
        "DELETE",
        "/v1/trip/42/hosting/101",
        status=204,
    ),
    # --- activities -----------------------------------------------------------------
    Route(
        "filter_activities",
        lambda c: c.async_get_activities(42, activity_type="tour"),
        "GET",
        "/v2/trip/42/activities",
        {"page": "1", "activityType": "tour"},
        reply=page(ACTIVITY),
        check=lambda r: r[0].id == 202,
    ),
    Route(
        "get_activity",
        lambda c: c.async_get_activity(42, 202),
        "GET",
        "/v2/trip/42/activity/202",
        reply=ACTIVITY,
        check=lambda r: isinstance(r, Activity) and r.price == 45,
    ),
    Route(
        "create_activity",
        lambda c: c.async_create_activity(42, {"name": "Colosseum Tour"}),
        "POST",
        "/v1/trip/42/activities",
        sent={"name": "Colosseum Tour"},
        status=201,
        reply=ACTIVITY,
        check=lambda r: r.id == 202,
    ),
    Route(
        "update_activity",
        lambda c: c.async_update_activity(42, 202, {"checked": True}),
        "PATCH",
        "/v1/trip/42/activity/202",
        sent={"checked": True},
        reply={**ACTIVITY, "checked": True},
        check=lambda r: r.checked is True,
    ),
    Route(
        "move_activity",
        lambda c: c.async_move_activity(42, 202, to_trip_id=43),
        "PATCH",
        "/v1/trip/42/activity/202",
        sent={"update_trip": 43},
    ),
    Route(
        "delete_activity",
        lambda c: c.async_delete_activity(42, 202),
        "DELETE",
        "/v1/trip/42/activity/202",
        status=204,
    ),
    # --- expenses ---------------------------------------------------------------------
    Route(
        "get_expenses",
        lambda c: c.async_get_expenses(42),
        "GET",
        "/v1/trip/42/expenses",
        P1,
        reply=page(EXPENSE),
        check=lambda r: isinstance(r[0], Expense) and r[0].price == 78.5,
    ),
    Route(
        "get_expense",
        lambda c: c.async_get_expense(42, 404),
        "GET",
        "/v1/trip/42/expense/404",
        reply=EXPENSE,
        check=lambda r: r.date == datetime(2026, 6, 3, 20, 0, tzinfo=UTC),
    ),
    Route(
        "create_expense",
        lambda c: c.async_create_expense(42, {"title": "Dinner", "price": 78.5, "currency": "EUR"}),
        "POST",
        "/v1/trip/42/expenses",
        sent={"title": "Dinner", "price": 78.5, "currency": "EUR"},
        status=201,
        reply=EXPENSE,
        check=lambda r: r.id == 404,
    ),
    Route(
        "update_expense",
        lambda c: c.async_update_expense(42, 404, {"price": 80}),
        "PATCH",
        "/v1/trip/42/expense/404",
        sent={"price": 80},
        reply={**EXPENSE, "price": 80},
        check=lambda r: r.price == 80,
    ),
    Route(
        "delete_expense",
        lambda c: c.async_delete_expense(42, 404),
        "DELETE",
        "/v1/trip/42/expense/404",
        status=204,
    ),
    # --- collaborators and guests --------------------------------------------------
    Route(
        "get_collaborators",
        lambda c: c.async_get_collaborators(42),
        "GET",
        "/v1/trip/42/collaborators",
        P1,
        reply=page(COLLABORATOR),
        check=lambda r: isinstance(r[0], Collaborator) and r[0].permissions.can_edit,
    ),
    Route(
        "update_permissions",
        lambda c: c.async_update_collaborator_permissions(42, 2, {"is_travelling": False}),
        "PATCH",
        "/v1/trip/42/collaborator/2/permissions",
        sent={"is_travelling": False},
        reply=PERMISSIONS_UPDATE,
        check=lambda r: isinstance(r, CollaboratorPermissions) and r.is_travelling is False,
    ),
    Route(
        "remove_collaborator",
        lambda c: c.async_remove_collaborator(42, 2),
        "DELETE",
        "/v1/trip/42/collaborator/2",
        reply={},
    ),
    Route(
        "get_favorites",
        lambda c: c.async_get_favorites(),
        "GET",
        "/v1/guests/favorites",
        P1,
        reply=page(FAVORITE),
        check=lambda r: (
            isinstance(r[0], Favorite)
            and r[0].favorite_user
            == UserSummary(id=2, name="Travel partner", email="partner@example.com")
        ),
    ),
    Route(
        "invite_guest",
        lambda c: c.async_invite_guest(42, "partner@example.com", {"read_only": True}),
        "POST",
        "/v1/guests/invite",
        sent={
            "trip_id": 42,
            "invited_user_email": "partner@example.com",
            "permissions": {"read_only": True},
        },
        reply={},
    ),
    Route(
        "invite_guest_default_permissions",
        lambda c: c.async_invite_guest(42, "partner@example.com"),
        "POST",
        "/v1/guests/invite",
        sent={"trip_id": 42, "invited_user_email": "partner@example.com"},
        status=201,
        reply={},
    ),
    # --- categories -------------------------------------------------------------------
    Route(
        "get_categories",
        lambda c: c.async_get_categories(),
        "GET",
        "/v1/categories",
        reply={"results": [CATEGORY]},
        check=lambda r: isinstance(r[0], Category) and r[0].slug == "architecture",
    ),
    Route(
        "get_category",
        lambda c: c.async_get_category(10),
        "GET",
        "/v1/categories/10",
        reply=CATEGORY,
        check=lambda r: r.color == "#4A90E2",
    ),
    Route(
        "create_category",
        lambda c: c.async_create_category({"name": "Architecture"}),
        "POST",
        "/v1/categories",
        sent={"name": "Architecture"},
        status=201,
        reply=CATEGORY,
        check=lambda r: r.id == 10,
    ),
    Route(
        "update_category",
        lambda c: c.async_update_category(10, {"color": "#000000"}),
        "PATCH",
        "/v1/categories/10",
        sent={"color": "#000000"},
        reply={**CATEGORY, "color": "#000000"},
        check=lambda r: r.color == "#000000",
    ),
    Route(
        "delete_category",
        lambda c: c.async_delete_category(10),
        "DELETE",
        "/v1/categories/10",
        status=204,
    ),
    # --- documents --------------------------------------------------------------------
    Route(
        "get_trip_documents",
        lambda c: c.async_get_documents(42),
        "GET",
        "/v2/trip/42/documents",
        P1,
        reply=page(TRIP_DOCUMENT),
        check=lambda r: isinstance(r[0], Document) and r[0].hosting_ids == [101],
    ),
    Route(
        "get_hosting_documents",
        lambda c: c.async_get_documents(42, hosting_id=101, updated_since=SINCE),
        "GET",
        "/v2/trip/42/hosting/101/documents",
        {"page": "1", "updatedSince": SINCE_PARAM},
        reply=page(DOCUMENT),
        check=lambda r: r[0].owner.name == "Traveler",
    ),
    Route(
        "get_deleted_documents",
        lambda c: c.async_get_deleted_document_ids(42, SINCE),
        "GET",
        "/v2/trip/42/documents",
        {"page": "1", "deleted": "true", "updatedSince": SINCE_PARAM},
        reply=page({"id": 7}),
        check=lambda r: r == [7],
    ),
    Route(
        "get_document",
        lambda c: c.async_get_document(42, 55, activity_id=202),
        "GET",
        "/v2/trip/42/activity/202/documents/55",
        reply=DOCUMENT,
        check=lambda r: r.file_type == "application/pdf",
    ),
    Route(
        "get_document_download",
        lambda c: c.async_get_document_download(55),
        "GET",
        "/v1/documents/55/get",
        reply=DOCUMENT_DOWNLOAD,
        check=lambda r: isinstance(r, DocumentDownload) and r.expires_at is not None,
    ),
    Route(
        "attach_link",
        lambda c: c.async_attach_document(
            42,
            {"url": "https://example.com/r", "file_type": "url", "title": "Booking"},
            transportation_id=303,
        ),
        "POST",
        "/v1/trip/42/transportation/303/documents",
        sent={"url": "https://example.com/r", "file_type": "url", "title": "Booking"},
        status=201,
        reply=DOCUMENT,
        check=lambda r: r.id == 55,
    ),
    Route(
        "update_document",
        lambda c: c.async_update_document(55, {"title": "New"}),
        "PATCH",
        "/v1/documents/55",
        sent={"title": "New"},
    ),
    Route(
        "move_document",
        lambda c: c.async_move_document(55, activity_id=202),
        "PATCH",
        "/v1/documents/55",
        sent={"activity_id": 202},
    ),
    Route(
        "delete_document",
        lambda c: c.async_delete_document(42, 55, hosting_id=101),
        "DELETE",
        "/v1/trip/42/hosting/101/documents/55",
    ),
    # --- attached booking emails ---------------------------------------------------
    Route(
        "get_booking_emails",
        lambda c: c.async_get_booking_emails(42, transportation_id=303),
        "GET",
        "/v2/trip/42/transportation/303/emails",
        P1,
        reply=page(EMAIL_DETAIL),
        check=lambda r: isinstance(r[0], BookingEmail) and r[0].subject == "Flight confirmation",
    ),
    Route(
        "get_deleted_booking_emails",
        lambda c: c.async_get_deleted_booking_email_ids(42),
        "GET",
        "/v2/trip/42/emails",
        {"page": "1", "deleted": "true"},
        reply=page({"id": 5}),
        check=lambda r: r == [5],
    ),
    Route(
        "get_booking_email",
        lambda c: c.async_get_booking_email(42, 55),
        "GET",
        "/v2/trip/42/emails/55",
        reply=EMAIL_DETAIL,
        check=lambda r: r.content.startswith("<html>"),
    ),
    # --- storage ---------------------------------------------------------------------
    Route(
        "prepare_upload",
        lambda c: c.async_prepare_upload(
            purpose="trip_cover",
            filename="cover.jpg",
            content_type="image/jpeg",
            parent_type="trip",
            parent_id=42,
        ),
        "POST",
        "/v1/storage/uploads",
        sent={
            "purpose": "trip_cover",
            "filename": "cover.jpg",
            "content_type": "image/jpeg",
            "parent_type": "trip",
            "parent_id": 42,
        },
        reply=PUBLIC_UPLOAD,
        check=lambda r: isinstance(r, UploadTicket) and r.public_url is not None,
    ),
]


@pytest.fixture
def client(session: aiohttp.ClientSession, fake: FakeTripsy) -> TripsyClient:
    return TripsyClient(TokenAuth(session, "secret-token", host=fake.url))


@pytest.mark.parametrize("route", ROUTES, ids=[route.id for route in ROUTES])
async def test_route(client: TripsyClient, fake: FakeTripsy, route: Route) -> None:
    if route.reply is None:
        fake.add(route.method, route.path, query=route.query, status=route.status, text="")
    else:
        fake.add(
            route.method, route.path, query=route.query, status=route.status, json_body=route.reply
        )

    result = await route.call(client)

    request = fake.requests[0]
    assert (request.method, request.path, request.query) == (route.method, route.path, route.query)
    assert request.json == route.sent
    assert request.headers["Authorization"] == "Token secret-token"
    assert route.check(result), result
