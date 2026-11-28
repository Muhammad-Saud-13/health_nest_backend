from datetime import date

import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.security import verify_password
from app.models.organization import Department, Plant
from app.models.shift import ShiftAssignment, ShiftType
from app.models.user import User
from app.seed_demo import resolve_seed_passwords, seed_demo_data


def test_seed_passwords_are_required() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgresql://user:password@localhost/db",
    )

    with pytest.raises(ValueError, match="SEED_HR_PASSWORD"):
        resolve_seed_passwords(settings)


@pytest.mark.asyncio
async def test_seed_demo_data_is_repeatable(db_session) -> None:
    seed_day = date(2026, 11, 25)
    hr_password = "hr-demo-password"
    employee_password = "employee-demo-password"

    await seed_demo_data(
        db_session,
        hr_password=hr_password,
        employee_password=employee_password,
        shift_date=seed_day,
    )
    await seed_demo_data(
        db_session,
        hr_password=hr_password,
        employee_password=employee_password,
        shift_date=seed_day,
    )

    users = (
        await db_session.scalars(
            select(User).where(
                User.email.in_(
                    [
                        "hr@example.com",
                        "employee01@example.com",
                        "employee02@example.com",
                        "employee03@example.com",
                    ]
                )
            )
        )
    ).all()
    assert len(users) == 4
    assert {user.role for user in users} == {"HR", "EMPLOYEE"}
    assert all(user.is_active for user in users)
    hr_user = next(user for user in users if user.role == "HR")
    assert verify_password(hr_password, hr_user.password_hash)

    employee_users = [user for user in users if user.role == "EMPLOYEE"]
    assert all(user.department_id is not None for user in employee_users)
    assert all(user.plant_id is not None for user in employee_users)
    assert all(
        verify_password(employee_password, user.password_hash)
        for user in employee_users
    )

    department_count = await db_session.scalar(
        select(func.count()).select_from(Department).where(
            Department.name.in_(["Operations", "Quality Assurance", "Maintenance"])
        )
    )
    plant_count = await db_session.scalar(
        select(func.count()).select_from(Plant).where(Plant.name == "Demo Plant")
    )
    shift_count = await db_session.scalar(
        select(func.count())
        .select_from(ShiftType)
        .where(
            ShiftType.plant_id == users[0].plant_id,
            ShiftType.name.in_(["Day Shift", "Night Shift"]),
        )
    )
    assignment_count = await db_session.scalar(
        select(func.count())
        .select_from(ShiftAssignment)
        .where(
            ShiftAssignment.shift_date == seed_day,
            ShiftAssignment.user_id.in_([user.id for user in employee_users]),
        )
    )

    assert department_count == 3
    assert plant_count == 1
    assert shift_count == 2
    assert assignment_count == 3
