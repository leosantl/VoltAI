from scripts.check_rls_coverage import find_tables_missing_rls


def test_every_organization_scoped_table_has_a_corresponding_rls_migration():
    missing = find_tables_missing_rls()
    assert missing == [], (
        f"Table(s) with an organization_id column but no 'ENABLE ROW LEVEL SECURITY' migration: "
        f"{missing} -- see backend/tests/TENANCY_ISOLATION_CHECKLIST.md"
    )
