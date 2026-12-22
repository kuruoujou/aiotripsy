"""Each writable-fields TypedDict stays in step with the model it writes."""

from __future__ import annotations

import dataclasses
from typing import get_type_hints

import pytest

from aiotripsy import fields, models

# Pairs of (TypedDict, model, fields only the server sets, fields only sent on writes).
PAIRS = [
    (
        fields.TripFields,
        models.Trip,
        {"id", "owner", "guests", "collaborators_count"},
        {"guest_invites"},
    ),
    (
        fields.TransportationFields,
        models.Transportation,
        {"id", "owner", "trip", "assigned_users", "created_at", "updated_at"},
        set(),
    ),
    (
        fields.HostingFields,
        models.Hosting,
        {"id", "owner", "trip", "assigned_users", "created_at", "updated_at"},
        set(),
    ),
    (
        fields.ActivityFields,
        models.Activity,
        {"id", "owner", "trip", "assigned_users", "created_at", "updated_at"},
        set(),
    ),
    (fields.ExpenseFields, models.Expense, {"id", "owner", "trip"}, set()),
    (fields.CategoryFields, models.Category, {"id", "owner"}, set()),
    (
        fields.DocumentFields,
        models.Document,
        {"id", "owner", "temp_read_url", "created_at", "updated_at"}
        | {"activities", "hostings", "transportations"},
        {"upload_token"},
    ),
    (
        fields.ProfileFields,
        models.User,
        {"id", "anonymous_email_identifier", "business", "calendar_identifier"}
        | {"is_newsletter_subscriber", "is_premium", "is_tripit_connected"}
        | {"last_activity_date", "premium_expiration_date"},
        set(),
    ),
    (fields.PermissionFields, models.CollaboratorPermissions, {"is_owner"}, set()),
    (fields.AuthUserFields, models.AuthUser, {"pk", "email"}, set()),
]


@pytest.mark.parametrize(
    ("typed_dict", "model", "server_only", "write_only"),
    PAIRS,
    ids=[pair[0].__name__ for pair in PAIRS],
)
def test_fields_match_the_model(
    typed_dict: type, model: type, server_only: set[str], write_only: set[str]
) -> None:
    keys = set(get_type_hints(typed_dict))
    model_fields = {f.name for f in dataclasses.fields(model)}

    assert model_fields - keys == server_only
    assert keys - model_fields == write_only
