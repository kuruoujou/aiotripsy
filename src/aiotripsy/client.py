"""Client for the authenticated Tripsy public API.

Reads use the ``/v2`` routes where they exist, which paginate at 100 items and
support ``updatedSince`` for incremental sync. Writes use ``/v1``, as Tripsy's
documentation directs. Updates send ``PATCH``, so only the given fields change.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any, TypeVar
from urllib.parse import urlencode

from ._http import (
    MAX_RESPONSE_BYTES,
    check_id,
    format_datetime,
    parse_model,
    raise_for_status,
    request,
    require_json,
)
from .auth import AbstractAuth
from .const import DEFAULT_MAX_PAGES, DEFAULT_TIMEOUT, DEFAULT_UPLOAD_TIMEOUT
from .exceptions import (
    TripsyAuthenticationError,
    TripsyDuplicateError,
    TripsyResponseError,
    TripsyValidationError,
)
from .fields import (
    ActivityFields,
    AuthUserFields,
    CategoryFields,
    DocumentFields,
    DocumentMetadataFields,
    ExpenseFields,
    HostingFields,
    InvitePermissions,
    PermissionFields,
    ProfileFields,
    TransportationFields,
    TripFields,
)
from .models import (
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
    Transportation,
    Trip,
    UploadTicket,
    User,
    _TripsyModel,
)
from .public import async_upload_to_storage

M = TypeVar("M", bound=_TripsyModel)

_CHILD_KINDS = ("activity", "hosting", "transportation")


def _child(
    activity_id: int | None, hosting_id: int | None, transportation_id: int | None
) -> tuple[str, int] | None:
    """Return the one itinerary item given, as ``(kind, id)``, or None for the trip."""
    given = [
        (kind, check_id(value))
        for kind, value in zip(
            _CHILD_KINDS, (activity_id, hosting_id, transportation_id), strict=True
        )
        if value is not None
    ]
    if len(given) > 1:
        raise ValueError("Pass at most one of activity_id, hosting_id and transportation_id")
    return given[0] if given else None


def _parent_path(
    trip_id: int,
    activity_id: int | None = None,
    hosting_id: int | None = None,
    transportation_id: int | None = None,
) -> str:
    """Return ``/trip/{id}`` or ``/trip/{id}/{kind}/{child_id}``."""
    path = f"/trip/{check_id(trip_id)}"
    if (child := _child(activity_id, hosting_id, transportation_id)) is not None:
        path += f"/{child[0]}/{child[1]}"
    return path


def _targets(**targets: int | None) -> dict[str, int]:
    """Return the move targets that were given, validated as IDs."""
    return {name: check_id(value) for name, value in targets.items() if value is not None}


def _check_trip_dates(fields: Mapping[str, Any]) -> None:
    """Reject datetimes for a trip's calendar dates.

    ``datetime`` is a subclass of ``date``, so type checkers accept one here, but it
    would be sent as a UTC timestamp and could land on a different day.
    """
    for key in ("starts_at", "ends_at"):
        value = fields.get(key)
        if isinstance(value, datetime) or (value is not None and not isinstance(value, date | str)):
            raise TypeError(f"Trip {key} must be a date, not {type(value).__name__}")


class TripsyClient:
    """Async client for a signed-in Tripsy account.

    Tripsy subtracts two days from ``updated_since`` server-side, so incremental
    results overlap; merge them by ``id``.
    """

    def __init__(
        self,
        auth: AbstractAuth,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        max_pages: int = DEFAULT_MAX_PAGES,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
    ) -> None:
        """Create a client using the given auth provider."""
        if max_pages < 1:
            raise ValueError(f"max_pages must be at least 1, got {max_pages}")
        if max_response_bytes < 1:
            raise ValueError(f"max_response_bytes must be at least 1, got {max_response_bytes}")
        self.auth = auth
        self._timeout = timeout
        self._max_pages = max_pages
        self._max_response_bytes = max_response_bytes

    # --- plumbing --------------------------------------------------------------

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, str] | None = None,
        json: Any = None,
    ) -> Any:
        context = f"{method} {path}"
        if params:
            context += f"?{urlencode(params)}"
        # Fetch the token first: refreshing it is the auth provider's business, and
        # its errors must not be reported as Tripsy connection failures.
        headers = {**await self.auth.async_auth_headers(), "Accept": "application/json"}
        reply = await request(
            self.auth.session,
            method,
            f"{self.auth.host}{path}",
            params=params or None,
            json=json,
            headers=headers,
            timeout=self._timeout,
            context=context,
            max_body=self._max_response_bytes,
        )
        raise_for_status(reply, context)
        return require_json(reply.body, reply.status, context)

    async def _get(self, path: str, model: type[M]) -> M:
        return self._parse(await self._request("GET", path), model, path)

    @staticmethod
    def _parse(data: Any, model: type[M], path: str) -> M:
        return parse_model(model, data, path)

    @staticmethod
    def _parse_created(data: Any, model: type[M], path: str, key: str) -> M:
        """Parse a created object; Tripsy's empty 200 means it already had one."""
        if data is None:
            raise TripsyDuplicateError(f"POST {path}: Tripsy already has one with this {key}")
        return TripsyClient._parse(data, model, path)

    async def _paginate(
        self, path: str, params: Mapping[str, str] | None = None
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for page in range(1, self._max_pages + 1):
            data = await self._request("GET", path, params={**(params or {}), "page": str(page)})
            results.extend(self._results(data, path))
            if not data.get("next"):
                return results
        raise TripsyResponseError(
            f"{path} has more than max_pages={self._max_pages} pages; "
            "pass a larger max_pages to TripsyClient"
        )

    @staticmethod
    def _results(data: Any, path: str) -> list[dict[str, Any]]:
        """Return a list envelope's results, rejecting anything malformed."""
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise TripsyResponseError(f"{path}: unexpected list response shape", body=data)
        results: list[dict[str, Any]] = data["results"]
        if not all(isinstance(item, dict) for item in results):
            raise TripsyResponseError(f"{path}: list contains a non-object item", body=data)
        return results

    async def _list(
        self, path: str, model: type[M], params: Mapping[str, str] | None = None
    ) -> list[M]:
        return [self._parse(item, model, path) for item in await self._paginate(path, params)]

    @staticmethod
    def _sync_params(
        updated_since: datetime | None, *, deleted: bool = False, **filters: str | None
    ) -> dict[str, str]:
        params = {name: value for name, value in filters.items() if value is not None}
        if deleted:
            params["deleted"] = "true"
        if updated_since is not None:
            params["updatedSince"] = format_datetime(updated_since)
        return params

    async def _deleted_ids(self, path: str, updated_since: datetime | None) -> list[int]:
        items = await self._paginate(path, self._sync_params(updated_since, deleted=True))
        ids = [item.get("id") for item in items]
        if not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
            raise TripsyResponseError(f"{path}: deleted list contains an invalid id", body=items)
        return ids  # type: ignore[return-value]

    # --- account ------------------------------------------------------------------

    async def async_get_me(self) -> User:
        """Return the signed-in user's profile."""
        return await self._get("/v1/me", User)

    async def async_update_me(self, fields: ProfileFields) -> User:
        """Update profile and preference fields."""
        return self._parse(await self._request("PATCH", "/v1/me", json=fields), User, "/v1/me")

    async def async_get_auth_user(self) -> AuthUser:
        """Return the alternative user-details view (``/auth/user/``)."""
        return await self._get("/auth/user/", AuthUser)

    async def async_update_auth_user(self, fields: AuthUserFields) -> AuthUser:
        """Update username, first name or last name through ``/auth/user/``."""
        data = await self._request("PATCH", "/auth/user/", json=fields)
        return self._parse(data, AuthUser, "/auth/user/")

    async def async_change_password(self, new_password: str) -> None:
        """Change the signed-in user's password."""
        await self._request(
            "POST",
            "/auth/password/change/",
            json={"new_password1": new_password, "new_password2": new_password},
        )

    async def async_logout(self) -> None:
        """Invalidate the current API token."""
        await self._request("POST", "/auth/logout/")

    # --- alternative email addresses ---------------------------------------------

    async def async_get_emails(self) -> list[AlternativeEmail]:
        """Return the account's extra email addresses."""
        return await self._list("/v1/emails", AlternativeEmail)

    async def async_add_email(self, email: str) -> None:
        """Add an extra email address; Tripsy sends it a verification link.

        Raises ``TripsyValidationError`` if the address is invalid or taken.
        """
        try:
            await self._request("POST", "/v1/emails/add", json={"email": email})
        except TripsyAuthenticationError as err:
            # Tripsy rejects a bad or taken address with 401 and {"success": false}.
            body = err.body
            if not (isinstance(body, dict) and body.get("success") is False):
                raise
            reason = str(body.get("error", "rejected"))[:100]
            raise TripsyValidationError(
                f"POST /v1/emails/add: rejected ({reason!r})", err.status, {"email": [reason]}, body
            ) from err

    async def async_delete_email(self, email_id: int) -> None:
        """Remove an extra email address. Unknown IDs also succeed."""
        await self._request("DELETE", f"/v1/emails/{check_id(email_id)}")

    # --- automation inbox -----------------------------------------------------------

    async def async_get_automation_emails(self) -> list[AutomationEmail]:
        """Return inbound emails Tripsy could not file automatically."""
        return await self._list("/v1/automation/emails", AutomationEmail)

    async def async_get_automation_email(self, email_id: int) -> AutomationEmail:
        """Return one inbound email with its content and attachments."""
        return await self._get(f"/v1/automation/emails/{check_id(email_id)}", AutomationEmail)

    async def async_update_automation_email(
        self,
        email_id: int,
        *,
        subject: str | None = None,
        trip_id: int | None = None,
        activity_id: int | None = None,
        hosting_id: int | None = None,
        transportation_id: int | None = None,
    ) -> None:
        """Rename an inbound email and/or file it under at most one trip or item.

        Filing it removes it from the review inbox.
        """
        body: dict[str, Any] = _targets(
            trip_id=trip_id,
            activity_id=activity_id,
            hosting_id=hosting_id,
            transportation_id=transportation_id,
        )
        if len(body) > 1:
            raise ValueError(
                "Pass at most one of trip_id, activity_id, hosting_id, transportation_id"
            )
        if subject is not None:
            body["subject"] = subject
        await self._request("PATCH", f"/v1/automation/emails/{check_id(email_id)}", json=body)

    async def async_delete_automation_email(self, email_id: int) -> None:
        """Delete an inbound email (recoverable in Tripsy)."""
        await self._request("DELETE", f"/v1/automation/emails/{check_id(email_id)}")

    # --- trips ------------------------------------------------------------------------

    async def async_get_trips(self, updated_since: datetime | None = None) -> list[Trip]:
        """Return trips the user owns or collaborates on."""
        return await self._list("/v2/trips", Trip, self._sync_params(updated_since))

    async def async_get_deleted_trip_ids(self, updated_since: datetime | None = None) -> list[int]:
        """Return IDs of trips deleted since ``updated_since``."""
        return await self._deleted_ids("/v2/trips", updated_since)

    async def async_get_trip(self, trip_id: int) -> Trip:
        """Return one trip."""
        return await self._get(f"/v1/trips/{check_id(trip_id)}", Trip)

    async def async_create_trip(self, fields: TripFields) -> Trip:
        """Create a trip.

        Raises ``TripsyDuplicateError`` if one with this ``internal_identifier`` exists.
        """
        _check_trip_dates(fields)
        data = await self._request("POST", "/v1/trips", json=fields)
        return self._parse_created(data, Trip, "/v1/trips", "internal_identifier")

    async def async_update_trip(self, trip_id: int, fields: TripFields) -> Trip:
        """Update a trip's fields."""
        _check_trip_dates(fields)
        path = f"/v1/trips/{check_id(trip_id)}"
        return self._parse(await self._request("PATCH", path, json=fields), Trip, path)

    async def async_delete_trip(self, trip_id: int) -> None:
        """Delete a trip."""
        await self._request("DELETE", f"/v1/trips/{check_id(trip_id)}")

    # --- itinerary items ---------------------------------------------------------------

    async def _create_item(
        self, trip_id: int, plural: str, fields: Mapping[str, Any], model: type[M]
    ) -> M:
        path = f"/v1/trip/{check_id(trip_id)}/{plural}"
        data = await self._request("POST", path, json=fields)
        return self._parse_created(data, model, path, "internal_identifier")

    async def _update_item(
        self, trip_id: int, kind: str, item_id: int, fields: Mapping[str, Any], model: type[M]
    ) -> M:
        path = f"/v1/trip/{check_id(trip_id)}/{kind}/{check_id(item_id)}"
        return self._parse(await self._request("PATCH", path, json=fields), model, path)

    async def _move_item(self, trip_id: int, kind: str, item_id: int, to_trip_id: int) -> None:
        path = f"/v1/trip/{check_id(trip_id)}/{kind}/{check_id(item_id)}"
        await self._request("PATCH", path, json={"update_trip": check_id(to_trip_id)})

    async def _delete_item(self, trip_id: int, kind: str, item_id: int) -> None:
        await self._request("DELETE", f"/v1/trip/{check_id(trip_id)}/{kind}/{check_id(item_id)}")

    async def async_get_transportations(
        self,
        trip_id: int,
        updated_since: datetime | None = None,
        *,
        transportation_type: str | None = None,
    ) -> list[Transportation]:
        """Return a trip's flights, trains and other legs, optionally of one type."""
        params = self._sync_params(updated_since, transportationType=transportation_type)
        return await self._list(
            f"/v2/trip/{check_id(trip_id)}/transportations", Transportation, params
        )

    async def async_get_deleted_transportation_ids(
        self, trip_id: int, updated_since: datetime | None = None
    ) -> list[int]:
        """Return IDs of a trip's legs deleted since ``updated_since``."""
        return await self._deleted_ids(
            f"/v2/trip/{check_id(trip_id)}/transportations", updated_since
        )

    async def async_get_transportation(self, trip_id: int, item_id: int) -> Transportation:
        """Return one leg."""
        path = f"/v2/trip/{check_id(trip_id)}/transportation/{check_id(item_id)}"
        return await self._get(path, Transportation)

    async def async_create_transportation(
        self, trip_id: int, fields: TransportationFields
    ) -> Transportation:
        """Add a leg; raises ``TripsyDuplicateError`` if its ``internal_identifier`` exists."""
        return await self._create_item(trip_id, "transportations", fields, Transportation)

    async def async_update_transportation(
        self, trip_id: int, item_id: int, fields: TransportationFields
    ) -> Transportation:
        """Update a leg's fields."""
        return await self._update_item(trip_id, "transportation", item_id, fields, Transportation)

    async def async_move_transportation(
        self, trip_id: int, item_id: int, *, to_trip_id: int
    ) -> None:
        """Move a leg to another trip."""
        await self._move_item(trip_id, "transportation", item_id, to_trip_id)

    async def async_delete_transportation(self, trip_id: int, item_id: int) -> None:
        """Delete a leg."""
        await self._delete_item(trip_id, "transportation", item_id)

    async def async_get_hostings(
        self, trip_id: int, updated_since: datetime | None = None
    ) -> list[Hosting]:
        """Return a trip's stays."""
        return await self._list(
            f"/v2/trip/{check_id(trip_id)}/hostings", Hosting, self._sync_params(updated_since)
        )

    async def async_get_deleted_hosting_ids(
        self, trip_id: int, updated_since: datetime | None = None
    ) -> list[int]:
        """Return IDs of a trip's stays deleted since ``updated_since``."""
        return await self._deleted_ids(f"/v2/trip/{check_id(trip_id)}/hostings", updated_since)

    async def async_get_hosting(self, trip_id: int, item_id: int) -> Hosting:
        """Return one stay."""
        return await self._get(f"/v2/trip/{check_id(trip_id)}/hosting/{check_id(item_id)}", Hosting)

    async def async_create_hosting(self, trip_id: int, fields: HostingFields) -> Hosting:
        """Add a stay; raises ``TripsyDuplicateError`` if its ``internal_identifier`` exists."""
        return await self._create_item(trip_id, "hostings", fields, Hosting)

    async def async_update_hosting(
        self, trip_id: int, item_id: int, fields: HostingFields
    ) -> Hosting:
        """Update a stay's fields."""
        return await self._update_item(trip_id, "hosting", item_id, fields, Hosting)

    async def async_move_hosting(self, trip_id: int, item_id: int, *, to_trip_id: int) -> None:
        """Move a stay to another trip."""
        await self._move_item(trip_id, "hosting", item_id, to_trip_id)

    async def async_delete_hosting(self, trip_id: int, item_id: int) -> None:
        """Delete a stay."""
        await self._delete_item(trip_id, "hosting", item_id)

    async def async_get_activities(
        self,
        trip_id: int,
        updated_since: datetime | None = None,
        *,
        activity_type: str | None = None,
    ) -> list[Activity]:
        """Return a trip's activities, optionally of one type or category slug."""
        params = self._sync_params(updated_since, activityType=activity_type)
        return await self._list(f"/v2/trip/{check_id(trip_id)}/activities", Activity, params)

    async def async_get_deleted_activity_ids(
        self, trip_id: int, updated_since: datetime | None = None
    ) -> list[int]:
        """Return IDs of a trip's activities deleted since ``updated_since``."""
        return await self._deleted_ids(f"/v2/trip/{check_id(trip_id)}/activities", updated_since)

    async def async_get_activity(self, trip_id: int, item_id: int) -> Activity:
        """Return one activity."""
        path = f"/v2/trip/{check_id(trip_id)}/activity/{check_id(item_id)}"
        return await self._get(path, Activity)

    async def async_create_activity(self, trip_id: int, fields: ActivityFields) -> Activity:
        """Add an activity.

        Raises ``TripsyDuplicateError`` if one with this ``internal_identifier`` exists.
        """
        return await self._create_item(trip_id, "activities", fields, Activity)

    async def async_update_activity(
        self, trip_id: int, item_id: int, fields: ActivityFields
    ) -> Activity:
        """Update an activity's fields."""
        return await self._update_item(trip_id, "activity", item_id, fields, Activity)

    async def async_move_activity(self, trip_id: int, item_id: int, *, to_trip_id: int) -> None:
        """Move an activity to another trip."""
        await self._move_item(trip_id, "activity", item_id, to_trip_id)

    async def async_delete_activity(self, trip_id: int, item_id: int) -> None:
        """Delete an activity."""
        await self._delete_item(trip_id, "activity", item_id)

    # --- expenses -----------------------------------------------------------------------

    async def async_get_expenses(self, trip_id: int) -> list[Expense]:
        """Return a trip's expenses. Needs permission to see expenses."""
        return await self._list(f"/v1/trip/{check_id(trip_id)}/expenses", Expense)

    async def async_get_expense(self, trip_id: int, expense_id: int) -> Expense:
        """Return one expense."""
        return await self._get(
            f"/v1/trip/{check_id(trip_id)}/expense/{check_id(expense_id)}", Expense
        )

    async def async_create_expense(self, trip_id: int, fields: ExpenseFields) -> Expense:
        """Add an expense."""
        path = f"/v1/trip/{check_id(trip_id)}/expenses"
        return self._parse(await self._request("POST", path, json=fields), Expense, path)

    async def async_update_expense(
        self, trip_id: int, expense_id: int, fields: ExpenseFields
    ) -> Expense:
        """Update an expense's fields."""
        return await self._update_item(trip_id, "expense", expense_id, fields, Expense)

    async def async_delete_expense(self, trip_id: int, expense_id: int) -> None:
        """Delete an expense."""
        await self._delete_item(trip_id, "expense", expense_id)

    # --- collaborators and guests -------------------------------------------------------

    async def async_get_collaborators(self, trip_id: int) -> list[Collaborator]:
        """Return a trip's members, and pending invitees if you may manage guests."""
        return await self._list(f"/v1/trip/{check_id(trip_id)}/collaborators", Collaborator)

    async def async_update_collaborator_permissions(
        self, trip_id: int, user_id: int, permissions: PermissionFields
    ) -> CollaboratorPermissions:
        """Change a member's permissions and return the full new set."""
        path = f"/v1/trip/{check_id(trip_id)}/collaborator/{check_id(user_id)}/permissions"
        data = await self._request("PATCH", path, json=permissions)
        if not isinstance(data, dict):
            raise TripsyResponseError(f"{path}: unexpected response shape", body=data)
        return self._parse(data.get("permissions"), CollaboratorPermissions, path)

    async def async_remove_collaborator(self, trip_id: int, user_id: int) -> None:
        """Remove a member or cancel an invitation. Removing yourself leaves the trip."""
        await self._request(
            "DELETE", f"/v1/trip/{check_id(trip_id)}/collaborator/{check_id(user_id)}"
        )

    async def async_get_favorites(self) -> list[Favorite]:
        """Return favourite travel companions and pending invitations, newest first."""
        return await self._list("/v1/guests/favorites", Favorite)

    async def async_invite_guest(
        self, trip_id: int, email: str, permissions: InvitePermissions | None = None
    ) -> None:
        """Invite a known user to a trip.

        Success doesn't mean they joined; check :meth:`async_get_collaborators`.
        """
        body: dict[str, Any] = {"trip_id": check_id(trip_id), "invited_user_email": email}
        if permissions is not None:
            body["permissions"] = permissions
        await self._request("POST", "/v1/guests/invite", json=body)

    # --- categories ---------------------------------------------------------------------

    async def async_get_categories(self) -> list[Category]:
        """Return custom categories you own or that share a trip with you."""
        path = "/v1/categories"
        data = await self._request("GET", path)
        results = self._results(data, path)
        if data.get("next"):
            # Documented as unpaginated; refuse to return a partial list.
            raise TripsyResponseError(f"{path}: response is paginated, which is unsupported")
        return [self._parse(item, Category, path) for item in results]

    async def async_get_category(self, category_id: int) -> Category:
        """Return one category."""
        return await self._get(f"/v1/categories/{check_id(category_id)}", Category)

    async def async_create_category(self, fields: CategoryFields) -> Category:
        """Create a category.

        Raises ``TripsyDuplicateError`` if you already own one with this slug.
        """
        data = await self._request("POST", "/v1/categories", json=fields)
        return self._parse_created(data, Category, "/v1/categories", "slug")

    async def async_update_category(self, category_id: int, fields: CategoryFields) -> Category:
        """Update a category you own."""
        path = f"/v1/categories/{check_id(category_id)}"
        return self._parse(await self._request("PATCH", path, json=fields), Category, path)

    async def async_delete_category(self, category_id: int) -> None:
        """Delete a category you own (recoverable in Tripsy)."""
        await self._request("DELETE", f"/v1/categories/{check_id(category_id)}")

    # --- documents --------------------------------------------------------------------
    # Documents attach to a trip or to one of its items. Pass at most one of
    # activity_id, hosting_id and transportation_id to address an item.

    async def async_get_documents(
        self,
        trip_id: int,
        updated_since: datetime | None = None,
        *,
        activity_id: int | None = None,
        hosting_id: int | None = None,
        transportation_id: int | None = None,
    ) -> list[Document]:
        """Return documents on an item, or on a trip and everything in it."""
        parent = _parent_path(trip_id, activity_id, hosting_id, transportation_id)
        return await self._list(
            f"/v2{parent}/documents", Document, self._sync_params(updated_since)
        )

    async def async_get_deleted_document_ids(
        self,
        trip_id: int,
        updated_since: datetime | None = None,
        *,
        activity_id: int | None = None,
        hosting_id: int | None = None,
        transportation_id: int | None = None,
    ) -> list[int]:
        """Return IDs of documents deleted since ``updated_since``."""
        parent = _parent_path(trip_id, activity_id, hosting_id, transportation_id)
        return await self._deleted_ids(f"/v2{parent}/documents", updated_since)

    async def async_get_document(
        self,
        trip_id: int,
        document_id: int,
        *,
        activity_id: int | None = None,
        hosting_id: int | None = None,
        transportation_id: int | None = None,
    ) -> Document:
        """Return one document's metadata."""
        parent = _parent_path(trip_id, activity_id, hosting_id, transportation_id)
        return await self._get(f"/v2{parent}/documents/{check_id(document_id)}", Document)

    async def async_get_document_download(self, document_id: int) -> DocumentDownload:
        """Return a short-lived download link for a document."""
        return await self._get(f"/v1/documents/{check_id(document_id)}/get", DocumentDownload)

    async def async_attach_document(
        self,
        trip_id: int,
        fields: DocumentFields,
        *,
        activity_id: int | None = None,
        hosting_id: int | None = None,
        transportation_id: int | None = None,
    ) -> Document:
        """Attach a link, or a file already uploaded with a ticket."""
        path = f"/v1{_parent_path(trip_id, activity_id, hosting_id, transportation_id)}/documents"
        return self._parse(await self._request("POST", path, json=fields), Document, path)

    async def async_upload_document(
        self,
        trip_id: int,
        data: bytes,
        *,
        filename: str,
        content_type: str,
        title: str,
        description: str | None = None,
        activity_id: int | None = None,
        hosting_id: int | None = None,
        transportation_id: int | None = None,
        upload_timeout: float | None = DEFAULT_UPLOAD_TIMEOUT,
    ) -> Document:
        """Upload a file and attach it, in one call.

        ``upload_timeout`` bounds sending the bytes to storage (None for no limit);
        the client's own timeout still applies to the two Tripsy calls.

        If attaching fails after the upload, the error is raised and the uploaded
        bytes stay unattached until the ticket expires. To retry only the attach
        step, run the three steps yourself: :meth:`async_prepare_upload`,
        :func:`async_upload_to_storage`, then :meth:`async_attach_document` with the
        ticket's ``object_key`` as ``url`` and its ``upload_token``.
        """
        trip_id = check_id(trip_id)
        child = _child(activity_id, hosting_id, transportation_id)
        parent_type, parent_id = child if child else ("trip", trip_id)
        ticket = await self.async_prepare_upload(
            purpose="document",
            filename=filename,
            content_type=content_type,
            content_length=len(data),
            parent_type=parent_type,
            parent_id=parent_id,
        )
        if not ticket.object_key:  # without it the upload could never be attached
            raise TripsyResponseError("Storage upload ticket has no object_key")
        await async_upload_to_storage(self.auth.session, ticket, data, timeout=upload_timeout)
        fields: DocumentFields = {
            "url": ticket.object_key,
            "file_type": content_type,
            "title": title,
        }
        if ticket.upload_token is not None:
            fields["upload_token"] = ticket.upload_token
        if description is not None:
            fields["description"] = description
        return await self.async_attach_document(
            trip_id,
            fields,
            activity_id=activity_id,
            hosting_id=hosting_id,
            transportation_id=transportation_id,
        )

    async def async_update_document(self, document_id: int, fields: DocumentMetadataFields) -> None:
        """Change a document's title, description, thumbnail or favicon.

        Tripsy answers with an empty body, so nothing is returned; fetch the
        document again if you need its new state.
        """
        await self._request("PATCH", f"/v1/documents/{check_id(document_id)}", json=fields)

    async def async_move_document(
        self,
        document_id: int,
        *,
        to_trip_id: int | None = None,
        to_activity_id: int | None = None,
        to_hosting_id: int | None = None,
        to_transportation_id: int | None = None,
    ) -> None:
        """Move a document to exactly one trip or item."""
        path = f"/v1/documents/{check_id(document_id)}"
        body = _targets(
            trip_id=to_trip_id,
            activity_id=to_activity_id,
            hosting_id=to_hosting_id,
            transportation_id=to_transportation_id,
        )
        if len(body) != 1:
            raise ValueError(
                "Pass exactly one of to_trip_id, to_activity_id, to_hosting_id and "
                "to_transportation_id"
            )
        await self._request("PATCH", path, json=body)

    async def async_delete_document(
        self,
        trip_id: int,
        document_id: int,
        *,
        activity_id: int | None = None,
        hosting_id: int | None = None,
        transportation_id: int | None = None,
    ) -> None:
        """Delete a document from the trip or item it is directly attached to."""
        parent = _parent_path(trip_id, activity_id, hosting_id, transportation_id)
        await self._request("DELETE", f"/v1{parent}/documents/{check_id(document_id)}")

    # --- attached booking emails ------------------------------------------------------

    async def async_get_booking_emails(
        self,
        trip_id: int,
        updated_since: datetime | None = None,
        *,
        activity_id: int | None = None,
        hosting_id: int | None = None,
        transportation_id: int | None = None,
    ) -> list[BookingEmail]:
        """Return booking emails on an item, or on a trip and everything in it."""
        parent = _parent_path(trip_id, activity_id, hosting_id, transportation_id)
        return await self._list(
            f"/v2{parent}/emails", BookingEmail, self._sync_params(updated_since)
        )

    async def async_get_deleted_booking_email_ids(
        self,
        trip_id: int,
        updated_since: datetime | None = None,
        *,
        activity_id: int | None = None,
        hosting_id: int | None = None,
        transportation_id: int | None = None,
    ) -> list[int]:
        """Return IDs of booking emails removed since ``updated_since``."""
        parent = _parent_path(trip_id, activity_id, hosting_id, transportation_id)
        return await self._deleted_ids(f"/v2{parent}/emails", updated_since)

    async def async_get_booking_email(
        self,
        trip_id: int,
        email_id: int,
        *,
        activity_id: int | None = None,
        hosting_id: int | None = None,
        transportation_id: int | None = None,
    ) -> BookingEmail:
        """Return one original booking email."""
        parent = _parent_path(trip_id, activity_id, hosting_id, transportation_id)
        return await self._get(f"/v2{parent}/emails/{check_id(email_id)}", BookingEmail)

    # --- storage ------------------------------------------------------------------------

    async def async_prepare_upload(
        self,
        *,
        purpose: str,
        filename: str,
        content_type: str,
        content_length: int | None = None,
        visibility: str | None = None,
        parent_type: str | None = None,
        parent_id: int | None = None,
    ) -> UploadTicket:
        """Get a temporary upload URL for a document, profile photo or trip cover.

        ``purpose`` is ``document``, ``profile_photo`` or ``trip_cover``. Documents
        need ``content_length`` and a parent.
        """
        body: dict[str, Any] = {
            "purpose": purpose,
            "filename": filename,
            "content_type": content_type,
        }
        optional = {
            "content_length": content_length,
            "visibility": visibility,
            "parent_type": parent_type,
            "parent_id": None if parent_id is None else check_id(parent_id),
        }
        body.update({key: value for key, value in optional.items() if value is not None})
        data = await self._request("POST", "/v1/storage/uploads", json=body)
        return self._parse(data, UploadTicket, "/v1/storage/uploads")
