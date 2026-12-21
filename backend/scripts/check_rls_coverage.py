"""A plain pytest test (tests/test_migrations_rls_coverage.py) runs this on every push/PR,
encoding TENANCY_ISOLATION_CHECKLIST.md's own discipline as an automated gate: every table whose
CREATE TABLE/ADD COLUMN migration adds an organization_id column must have a sibling migration
that enables row-level security on that same table. Reads migration source files only -- no
database connection needed, so this runs in the same fast job as every other pytest test."""
import re
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations" / "versions"

_CREATE_TABLE_RE = re.compile(r'op\.create_table\(\s*"(\w+)"', re.MULTILINE)
_ADD_COLUMN_ORG_RE = re.compile(
    r'op\.add_column\(\s*"(\w+)"\s*,\s*sa\.Column\(\s*"organization_id"', re.MULTILINE)
_ENABLE_RLS_RE = re.compile(r'ALTER TABLE (\w+) ENABLE ROW LEVEL SECURITY', re.MULTILINE)

# organizations is the tenant root and is never itself organization_id-scoped, by design.
EXEMPT_TABLES = {"organizations"}


def find_tables_missing_rls() -> list[str]:
    tables_with_org_id: set[str] = set()
    tables_with_rls: set[str] = set()

    for path in sorted(MIGRATIONS_DIR.glob("*.py")):
        text = path.read_text()
        for match in _CREATE_TABLE_RE.finditer(text):
            table = match.group(1)
            # Only count it if this same CREATE TABLE block also mentions organization_id --
            # a cheap, deliberately permissive heuristic: scan the next ~4000 chars after the
            # match for the column name, which comfortably covers every table definition in
            # this codebase (the largest is well under that).
            window = text[match.start():match.start() + 4000]
            if '"organization_id"' in window and table not in EXEMPT_TABLES:
                tables_with_org_id.add(table)
        for match in _ADD_COLUMN_ORG_RE.finditer(text):
            if match.group(1) not in EXEMPT_TABLES:
                tables_with_org_id.add(match.group(1))
        for match in _ENABLE_RLS_RE.finditer(text):
            tables_with_rls.add(match.group(1))

    return sorted(tables_with_org_id - tables_with_rls)


if __name__ == "__main__":
    missing = find_tables_missing_rls()
    if missing:
        print(f"Tables missing an RLS-enabling migration: {missing}")
        raise SystemExit(1)
    print("Every organization-scoped table has a corresponding RLS-enabling migration.")
