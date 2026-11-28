from sqlalchemy import CheckConstraint

from app.models import Base

EXPECTED_TABLES = {
    "alerts",
    "checkins",
    "classifications",
    "departments",
    "devices",
    "ingestion_batches",
    "plants",
    "processing_windows",
    "sensor_packets",
    "shift_assignments",
    "shift_sessions",
    "shift_types",
    "spo2_readings",
    "users",
}


def test_metadata_contains_documented_tables() -> None:
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_metadata_contains_required_partial_unique_indexes() -> None:
    indexes = {
        index.name: index
        for table in Base.metadata.tables.values()
        for index in table.indexes
    }

    assert {
        "one_active_session_per_user",
        "one_session_per_assignment",
        "one_open_alert_per_session_type",
        "one_shift_start_checkin_per_session",
        "one_classification_per_window",
        "unique_sensor_packet_fallback",
        "unique_processing_window",
    } <= indexes.keys()
    assert str(
        indexes["one_active_session_per_user"].dialect_options["postgresql"][
            "where"
        ]
    ) == "status = 'ACTIVE'"


def test_metadata_contains_security_and_domain_checks() -> None:
    constraints = {
        constraint.name
        for table in Base.metadata.tables.values()
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert {
        "ck_users_role",
        "ck_shift_sessions_status",
        "ck_classifications_label",
        "ck_classifications_stress_prob",
        "ck_checkins_kind",
        "ck_processing_windows_status",
    } <= constraints


def test_models_importable_from_domain_modules() -> None:
    from app.models.alert import Alert
    from app.models.checkin import Checkin
    from app.models.classification import Classification
    from app.models.organization import Department, Plant
    from app.models.processing import ProcessingWindow
    from app.models.sensor import IngestionBatch, SensorPacket, SpO2Reading
    from app.models.shift import ShiftAssignment, ShiftSession, ShiftType
    from app.models.user import Device, User

    domain_models = {
        Alert,
        Checkin,
        Classification,
        Department,
        Plant,
        ProcessingWindow,
        IngestionBatch,
        SensorPacket,
        SpO2Reading,
        ShiftAssignment,
        ShiftSession,
        ShiftType,
        Device,
        User,
    }
    assert len(domain_models) == 14


def test_models_package_exports_all_models() -> None:
    import app.models as models_pkg

    for export_name in models_pkg.__all__:
        assert hasattr(models_pkg, export_name)
        assert getattr(models_pkg, export_name) is not None


