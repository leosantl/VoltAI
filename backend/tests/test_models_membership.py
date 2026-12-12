def test_memberships_table_has_expected_columns_and_org_id():
    from app.models.membership import Membership
    cols = {c.name for c in Membership.__table__.columns}
    assert {"id", "organization_id", "user_id", "role_id", "status",
            "invited_by_user_id", "joined_at"} <= cols
    assert Membership.__table__.c.organization_id.nullable is False
