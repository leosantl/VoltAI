def test_recommendations_table_has_expected_columns_and_constraints():
    from app.models.recommendation import Recommendation
    cols = {c.name for c in Recommendation.__table__.columns}
    assert {"id", "organization_id", "site_id", "anomaly_id", "title", "description",
            "estimated_savings_amount", "estimated_savings_kwh", "confidence", "priority_score",
            "status", "owner_user_id", "created_at", "updated_at"} <= cols
    assert Recommendation.__table__.c.organization_id.nullable is False
    assert Recommendation.__table__.c.site_id.nullable is False
    assert Recommendation.__table__.c.anomaly_id.nullable is True
    assert Recommendation.__table__.c.owner_user_id.nullable is True
    assert Recommendation.__table__.c.description.nullable is True
    constraint_names = {c.name for c in Recommendation.__table__.constraints}
    assert "ck_recommendations_status" in constraint_names
    assert "ck_recommendations_confidence_range" in constraint_names
    assert "ck_recommendations_savings_amount_non_negative" in constraint_names
    assert "ck_recommendations_priority_score_non_negative" in constraint_names
