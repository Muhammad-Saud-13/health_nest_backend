"""Seed repeatable demo organization and login data."""

import asyncio
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import SecretStr
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import engine, session_factory
from app.core.security import hash_password, verify_password
from app.models.organization import Department, Plant
from app.models.shift import ShiftAssignment, ShiftType
from app.models.user import User

DEPARTMENT_NAMES = ("Operations", "Quality Assurance", "Maintenance")
PLANT_NAME = "Demo Plant"
SHIFT_DEFINITIONS = (
    ("Day Shift", time(8), time(16), False),
    ("Night Shift", time(20), time(4), True),
)


@dataclass(frozen=True)
class DemoUser:
    employee_code: str
    name: str
    email: str
    role: Literal["HR", "EMPLOYEE"]
    designation: str
    department_name: str | None = None
    shift_name: str | None = None


HR_USER = DemoUser(
    employee_code="DEMO-HR-001",
    name="Demo HR",
    email="hr@example.com",
    role="HR",
    designation="HR Administrator",
)
EMPLOYEE_USERS = (
    DemoUser(
        employee_code="DEMO-EMP-001",
        name="Demo Employee 1",
        email="employee01@example.com",
        role="EMPLOYEE",
        designation="Production Operator",
        department_name="Operations",
        shift_name="Day Shift",
    ),
    DemoUser(
        employee_code="DEMO-EMP-002",
        name="Demo Employee 2",
        email="employee02@example.com",
        role="EMPLOYEE",
        designation="Quality Inspector",
        department_name="Quality Assurance",
        shift_name="Day Shift",
    ),
    DemoUser(
        employee_code="DEMO-EMP-003",
        name="Demo Employee 3",
        email="employee03@example.com",
        role="EMPLOYEE",
        designation="Maintenance Technician",
        department_name="Maintenance",
        shift_name="Night Shift",
    ),
)


def _required_password(secret: SecretStr | None, variable_name: str) -> str:
    password = None if secret is None else secret.get_secret_value()
    if password is None or not password.strip():
        raise ValueError(f"{variable_name} must be set before running the seed.")
    return password


def resolve_seed_passwords(settings: Settings) -> tuple[str, str]:
    return (
        _required_password(settings.seed_hr_password, "SEED_HR_PASSWORD"),
        _required_password(
            settings.seed_employee_password, "SEED_EMPLOYEE_PASSWORD"
        ),
    )


async def _get_or_create_department(
    session: AsyncSession, name: str
) -> Department:
    department = await session.scalar(
        select(Department).where(Department.name == name).limit(1)
    )
    if department is None:
        department = Department(name=name)
        session.add(department)
        await session.flush()
    return department


async def _get_or_create_plant(session: AsyncSession, name: str) -> Plant:
    plant = await session.scalar(select(Plant).where(Plant.name == name).limit(1))
    if plant is None:
        plant = Plant(name=name)
        session.add(plant)
        await session.flush()
    return plant


async def _get_or_create_shift_type(
    session: AsyncSession,
    plant_id: int,
    name: str,
    start_time: time,
    end_time: time,
    crosses_midnight: bool,
) -> ShiftType:
    shift_type = await session.scalar(
        select(ShiftType)
        .where(ShiftType.plant_id == plant_id, ShiftType.name == name)
        .limit(1)
    )
    if shift_type is None:
        shift_type = ShiftType(
            plant_id=plant_id,
            name=name,
            start_time=start_time,
            end_time=end_time,
            crosses_midnight=crosses_midnight,
        )
        session.add(shift_type)
        await session.flush()
    else:
        shift_type.start_time = start_time
        shift_type.end_time = end_time
        shift_type.crosses_midnight = crosses_midnight
    return shift_type


async def _get_or_create_user(
    session: AsyncSession,
    user_data: DemoUser,
    password: str,
    plant_id: int,
    department_id: int | None,
) -> User:
    matches = (
        await session.scalars(
            select(User).where(
                or_(
                    User.employee_code == user_data.employee_code,
                    User.email == user_data.email,
                )
            )
        )
    ).all()
    if len(matches) > 1:
        raise ValueError(
            f"Seed identity conflict for {user_data.email}; resolve duplicate "
            "email/employee-code records before seeding."
        )

    user = matches[0] if matches else None
    if user is not None and (
        user.employee_code != user_data.employee_code
        or user.email != user_data.email
    ):
        raise ValueError(
            f"Seed identity conflict for {user_data.email}; the email and "
            "employee code belong to different account data."
        )

    if user is None:
        user = User(
            employee_code=user_data.employee_code,
            name=user_data.name,
            email=user_data.email,
            password_hash=hash_password(password),
            role=user_data.role,
            department_id=department_id,
            plant_id=plant_id,
            designation=user_data.designation,
            is_active=True,
        )
        session.add(user)
        await session.flush()
        return user

    if not verify_password(password, user.password_hash):
        user.password_hash = hash_password(password)
        # Revoke any previously issued token when the seeded password changes.
        user.token_version += 1
    user.name = user_data.name
    user.role = user_data.role
    user.department_id = department_id
    user.plant_id = plant_id
    user.designation = user_data.designation
    user.is_active = True
    await session.flush()
    return user


async def _ensure_assignment(
    session: AsyncSession,
    user_id: int,
    shift_type_id: int,
    shift_date: date,
) -> None:
    assignment = await session.scalar(
        select(ShiftAssignment).where(
            ShiftAssignment.user_id == user_id,
            ShiftAssignment.shift_date == shift_date,
            ShiftAssignment.shift_type_id == shift_type_id,
        )
    )
    if assignment is None:
        session.add(
            ShiftAssignment(
                user_id=user_id,
                shift_type_id=shift_type_id,
                shift_date=shift_date,
            )
        )


async def seed_demo_data(
    session: AsyncSession,
    *,
    hr_password: str,
    employee_password: str,
    shift_date: date,
) -> None:
    departments = {
        name: await _get_or_create_department(session, name)
        for name in DEPARTMENT_NAMES
    }
    plant = await _get_or_create_plant(session, PLANT_NAME)
    shift_types: dict[str, ShiftType] = {}
    for name, start_time, end_time, crosses_midnight in SHIFT_DEFINITIONS:
        shift_type = await _get_or_create_shift_type(
            session,
            plant.id,
            name,
            start_time,
            end_time,
            crosses_midnight,
        )
        shift_types[name] = shift_type

    await _get_or_create_user(
        session,
        HR_USER,
        hr_password,
        plant.id,
        department_id=None,
    )
    for employee in EMPLOYEE_USERS:
        if employee.department_name is None or employee.shift_name is None:
            raise RuntimeError("Demo employee seed data is incomplete.")
        department = departments[employee.department_name]
        shift_type = shift_types[employee.shift_name]
        user = await _get_or_create_user(
            session,
            employee,
            employee_password,
            plant.id,
            department.id,
        )
        await _ensure_assignment(
            session,
            user.id,
            shift_type.id,
            shift_date,
        )
    await session.flush()


async def _run_seed(
    settings: Settings,
    hr_password: str,
    employee_password: str,
) -> None:
    shift_date = datetime.now(ZoneInfo(settings.organization_timezone)).date()
    try:
        async with session_factory() as session:
            async with session.begin():
                await seed_demo_data(
                    session,
                    hr_password=hr_password,
                    employee_password=employee_password,
                    shift_date=shift_date,
                )
    finally:
        await engine.dispose()


def main() -> None:
    settings = get_settings()
    hr_password, employee_password = resolve_seed_passwords(settings)
    asyncio.run(_run_seed(settings, hr_password, employee_password))
    print(
        "Demo seed complete: 1 HR user, 3 employees, 3 departments, "
        "1 plant, 2 shift types, and 3 shift assignments."
    )


if __name__ == "__main__":
    main()
