from app.models.base import Base  # noqa: F401
# Each model module below registers itself on Base.metadata by being imported here.
from app.models.organization import Organization  # noqa: F401
from app.models.user import User  # noqa: F401
from app.models.role import Role  # noqa: F401
from app.models.permission import Permission  # noqa: F401
from app.models.role_permission import RolePermission  # noqa: F401
from app.models.membership import Membership  # noqa: F401
from app.models.audit_log import AuditLog  # noqa: F401
from app.models.region import Region  # noqa: F401
from app.models.utility_account import UtilityAccount  # noqa: F401
from app.models.site import Site  # noqa: F401
from app.models.meter import Meter  # noqa: F401
from app.models.file import File  # noqa: F401
from app.models.data_source import DataSource  # noqa: F401
from app.models.ingestion_batch import IngestionBatch  # noqa: F401
from app.models.meter_reading import MeterReading  # noqa: F401
from app.models.tariff import Tariff  # noqa: F401
