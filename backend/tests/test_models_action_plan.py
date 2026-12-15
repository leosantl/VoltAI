def test_action_plans_table_has_expected_columns_and_constraints():
    from app.models.action_plan import ActionPlan
    cols = {c.name for c in ActionPlan.__table__.columns}
    assert {"id", "organization_id", "recommendation_id", "title", "owner_user_id", "due_date",
            "status", "started_at", "completed_at", "created_at", "updated_at"} <= cols
    assert ActionPlan.__table__.c.organization_id.nullable is False
    assert ActionPlan.__table__.c.recommendation_id.nullable is False
    assert ActionPlan.__table__.c.owner_user_id.nullable is False
    assert ActionPlan.__table__.c.due_date.nullable is False
    assert ActionPlan.__table__.c.started_at.nullable is True
    assert ActionPlan.__table__.c.completed_at.nullable is True
    constraint_names = {c.name for c in ActionPlan.__table__.constraints}
    assert "ck_action_plans_status" in constraint_names
