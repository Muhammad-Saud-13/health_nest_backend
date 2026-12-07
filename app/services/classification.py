"""Window classification execution and idempotent PostgreSQL persistence."""

import logging
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.ml.classifier import Classifier
from app.models.classification import Classification
from app.models.shift import ShiftSession
from app.services.window_processing import PreparedSensorWindow

logger = logging.getLogger(__name__)


async def classify_prepared_windows(
    session: AsyncSession,
    shift_session: ShiftSession,
    prepared_windows: Sequence[PreparedSensorWindow],
    *,
    classifier: Classifier,
    request_id: str = "unknown",
) -> list[Classification]:
    """Classify feature-ready windows and persist results idempotently."""
    stored_classifications: list[Classification] = []

    for window in prepared_windows:
        if window.features is None:
            continue

        prediction = classifier.predict(window.features)
        values = {
            "session_id": shift_session.id,
            "user_id": shift_session.user_id,
            "window_start": window.record.window_start,
            "window_end": window.record.window_end,
            "hr_mean": window.features.hr_mean,
            "rmssd": window.features.rmssd,
            "sma": window.features.sma,
            "temp_mean": window.features.temp_mean,
            "temp_delta": window.features.temp_delta,
            "label": prediction.label,
            "stress_prob": prediction.stress_prob,
            "is_calibrating": window.record.is_calibrating,
            "model_version": classifier.model_version,
        }

        insert_stmt = pg_insert(Classification).values(**values)
        if window.baseline_refreshed:
            # Refresh previously stored classification when a late primary
            # reading supersedes a fallback temperature baseline.
            statement = insert_stmt.on_conflict_do_update(
                index_elements=[
                    Classification.session_id,
                    Classification.window_start,
                ],
                set_={
                    "window_end": values["window_end"],
                    "hr_mean": values["hr_mean"],
                    "rmssd": values["rmssd"],
                    "sma": values["sma"],
                    "temp_mean": values["temp_mean"],
                    "temp_delta": values["temp_delta"],
                    "label": values["label"],
                    "stress_prob": values["stress_prob"],
                    "is_calibrating": values["is_calibrating"],
                    "model_version": values["model_version"],
                },
            ).returning(Classification.id)
        else:
            statement = insert_stmt.on_conflict_do_nothing(
                index_elements=[
                    Classification.session_id,
                    Classification.window_start,
                ]
            ).returning(Classification.id)

        classification_id = (await session.execute(statement)).scalar_one_or_none()
        window.record.status = "PROCESSED"

        if classification_id is not None:
            result = await session.execute(
                select(Classification)
                .where(Classification.id == classification_id)
                .execution_options(populate_existing=True)
            )
            stored_classifications.append(result.scalar_one())
            logger.info(
                "Window classified request_id=%s session_id=%s "
                "window_start=%s label=%s model_version=%s refreshed=%s",
                request_id,
                shift_session.id,
                window.record.window_start.isoformat(),
                prediction.label,
                classifier.model_version,
                window.baseline_refreshed,
            )

    await session.flush()
    return stored_classifications
