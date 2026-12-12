"""Response bodies taken from the examples in Tripsy's API documentation."""

from __future__ import annotations

from typing import Any

OWNER = {"id": 1, "name": "Test User", "email": "test@example.com", "photo_url": None}

PROFILE: dict[str, Any] = {
    "id": 1,
    "name": "Test User",
    "username": "test@example.com",
    "email": "test@example.com",
    "is_premium": False,
    "is_tripit_connected": False,
    "premium_expiration_date": None,
    "last_activity_date": "2026-03-17T14:30:00Z",
    "language": "en",
    "business": [],
    "calendar_identifier": "abc123",
    "calendar_emojis": False,
    "calendar_hidden_categories": None,
    "calendar_lodgings_all_day": True,
    "calendar_trips_all_day": True,
    "photo_url": None,
    "is_newsletter_subscriber": True,
    "timezone": "America/Sao_Paulo",
    "default_currency": "USD",
    "store_currency": "USD",
    "anonymous_email_identifier": "anon_testuser",
    "notifications_flights_general_enabled": True,
    "notifications_flights_departure_and_arrival": True,
    "notifications_collaborators_new_activities_enabled": True,
}

AUTH_USER = {
    "pk": 1,
    "username": "testuser",
    "email": "test@example.com",
    "first_name": "",
    "last_name": "",
}

TRIP: dict[str, Any] = {
    "id": 42,
    "internal_identifier": "trip_42_local",
    "name": "Italy",
    "timezone": "Europe/Rome",
    "hidden": False,
    "description": "Summer vacation",
    "starts_at": "2026-06-01",
    "ends_at": "2026-06-15",
    "cover_gradient": 3,
    "cover_image_url": None,
    "collaborators_count": 2,
    "owner": 1,
    "collaborators": 2,
    "has_dates": True,
    "number_of_days": 0,
}

TRIP_UNDATED: dict[str, Any] = {
    "id": 43,
    "internal_identifier": "trip_43_local",
    "name": "Someday Japan",
    "timezone": None,
    "hidden": False,
    "description": "",
    # Stored dates are meaningless when has_dates is false.
    "starts_at": "2026-01-01",
    "ends_at": "2026-01-01",
    "cover_gradient": 1,
    "owner": 1,
    "collaborators": 1,
    "has_dates": False,
    "number_of_days": 7,
    "guests": [],
    "some_future_field": {"nested": True},  # unknown fields must be ignored
}

HOSTING: dict[str, Any] = {
    "id": 101,
    "owner": OWNER,
    "internal_identifier": "hosting_101_local",
    "trip": 42,
    "hidden": False,
    "starts_at": "2026-06-01T14:00:00Z",
    "ends_at": "2026-06-05T11:00:00Z",
    "timezone": "Europe/Rome",
    "name": "Hotel Eden",
    "description": "",
    "address": "Via Ludovisi 49, Rome, Italy",
    "longitude": 12.4896,
    "latitude": 41.9054,
    "phone": "+39 06 478121",
    "room_type": "Deluxe",
    "room_number": "402",
    "website": "https://example.com/hotel",
    "notes": "",
    "provider_reservation_code": "ABC123",
    "emails": [],
    "price": 1200,
    "currency": "EUR",
    "created_at": "2026-03-17T14:30:00Z",
    "updated_at": "2026-03-17T14:30:00Z",
}

ACTIVITY: dict[str, Any] = {
    "id": 202,
    "owner": OWNER,
    "internal_identifier": "activity_202_local",
    "trip": 42,
    "hidden": False,
    "activity_type": "tour",
    "period": None,
    "starts_at": "2026-06-03T09:00:00Z",
    "ends_at": "2026-06-03T11:00:00Z",
    "all_day": False,
    "name": "Colosseum Tour",
    "description": "Guided visit",
    "checked": False,
    "address": "Piazza del Colosseo, Rome, Italy",
    "longitude": 12.4922,
    "latitude": 41.8902,
    "timezone": "Europe/Rome",
    "emails": [],
    "price": 45,
    "currency": "EUR",
    "created_at": "2026-03-17T14:30:00Z",
    "updated_at": "2026-03-17T14:30:00Z",
}

TRANSPORTATION: dict[str, Any] = {
    "id": 303,
    "owner": OWNER,
    "internal_identifier": "transport_303_local",
    "trip": 42,
    "hidden": False,
    "name": "Flight to Rome",
    "transportation_type": "airplane",
    "departure_description": "JFK",
    "departure_at": "2026-05-31T22:30:00Z",
    "departure_timezone": "America/New_York",
    "arrival_description": "FCO",
    "arrival_at": "2026-06-01T10:30:00Z",
    "arrival_timezone": "Europe/Rome",
    "company": "ITA Airways",
    "seat_number": "12A",
    "seat_class": "economy",
    "transport_number": "AZ609",
    "departure_terminal": "4",
    "departure_gate": "B22",
    "arrival_terminal": "3",
    "emails": [],
    "price": 890,
    "currency": "USD",
    "created_at": "2026-03-17T14:30:00Z",
    "updated_at": "2026-03-17T14:30:00Z",
}

EXPENSE: dict[str, Any] = {
    "id": 404,
    "title": "Dinner",
    "date": "2026-06-03T20:00:00Z",
    "price": 78.5,
    "currency": "EUR",
    "owner": 1,
    "trip": 42,
}

COLLABORATOR: dict[str, Any] = {
    "id": 2,
    "name": "Travel Partner",
    "email": "partner@example.com",
    "photo_url": None,
    "permissions": {
        "is_owner": False,
        "can_edit": True,
        "can_add_guests": False,
        "can_see_expenses": True,
        "can_edit_expenses": True,
        "can_see_documents": True,
        "can_edit_documents": False,
        "is_travelling": True,
        "receive_notifications": True,
    },
    "joined": True,
}

PERMISSIONS_UPDATE: dict[str, Any] = {
    "user_id": 2,
    "permissions": {**COLLABORATOR["permissions"], "is_travelling": False},
}

FAVORITE: dict[str, Any] = {
    "id": 20,
    "favorite_user": {
        "id": 2,
        "name": "Travel partner",
        "email": "partner@example.com",
        "photo_url": None,
    },
    "automatic_suggest_on_new_trips": True,
    "pending": False,
    "created_at": "2026-10-02T12:00:00Z",
    "updated_at": "2026-10-02T12:00:00Z",
}

CATEGORY: dict[str, Any] = {
    "id": 10,
    "owner": 1,
    "slug": "architecture",
    "name": "Architecture",
    "icon_name": "customicon-building",
    "color": "#4A90E2",
}

ALTERNATIVE_EMAIL = {"id": 10, "email": "work@example.com", "verified": False}

ATTACHMENT: dict[str, Any] = {
    "id": 3,
    "filename": "boarding_pass.pdf",
    "payload": None,
    "binary": True,
    "mail_content_type": "application/pdf",
    "content_id": None,
    "content_disposition": "attachment",
    "charset": None,
    "content_transfer_encoding": None,
}

AUTOMATION_EMAIL_ITEM: dict[str, Any] = {
    "id": 55,
    "unique_parser_identifier": "imap:abc123",
    "date": "2026-03-17T09:30:00Z",
    "subject": "Flight confirmation",
    "body_preview": "Your flight is confirmed...",
    "attachments_count": 2,
}

EMAIL_DETAIL: dict[str, Any] = {
    "id": 55,
    "unique_parser_identifier": "imap:abc123",
    "date": "2026-03-17T09:30:00Z",
    "content": "<html><body>Flight details...</body></html>",
    "subject": "Flight confirmation",
    "body_preview": "Flight details...",
    "attachments": [ATTACHMENT],
}

TRIP_DOCUMENT: dict[str, Any] = {
    "id": 55,
    "title": "Hotel confirmation",
    "owner": 1,
    "created_at": "2026-10-02T12:00:00Z",
    "file_type": "application/pdf",
    "temp_read_url": "https://storage.example.com/read?SIGNED",
    "activities": [],
    "hostings": [101],
    "transportations": [],
}

DOCUMENT: dict[str, Any] = {
    "id": 55,
    "created_at": "2026-10-02T12:00:00Z",
    "title": "Hotel confirmation",
    "description": "Reservation details",
    "owner": {"id": 1, "name": "Traveler"},
    "file_type": "application/pdf",
    "url": "documents/private/API_ISSUED_OBJECT_KEY.pdf",
    "thumb_url": None,
    "favicon_url": None,
}

DOCUMENT_DOWNLOAD = {
    "download_url": "https://storage.example.com/private-file?SIGNED_PARAMETERS",
    "file_type": "application/pdf",
    "title": "Hotel confirmation",
    "expires_at": "2026-10-02T12:10:00Z",
}

PUBLIC_UPLOAD: dict[str, Any] = {
    "upload_url": "https://storage.example.com/upload/abc",
    "method": "PUT",
    "headers": {"Content-Type": "image/jpeg", "x-amz-acl": "public-read"},
    "object_key": "2a9f6b3e.jpg",
    "bucket": "PUBLIC_PROFILE_IMAGES_BUCKET",
    "purpose": "profile_photo",
    "visibility": "public",
    "expires_at": "2026-04-22T13:15:00Z",
    "public_url": "https://cdn.example.com/profile-images/2a9f6b3e.jpg",
}


def page(*results: Any, next_url: str | None = None) -> dict[str, Any]:
    """Wrap results in Tripsy's paginated envelope."""
    return {"count": len(results), "next": next_url, "previous": None, "results": list(results)}
