"""The Celery app (ADR 0002/0013): the additive service-mode implementation of the narrow queue
seam local synchronous execution has always satisfied (ADR 0002). ``apps/api`` (producer) and the
worker process (consumer — same codebase, see ``apps/worker/README.md``) both import this one
instance so they always agree on broker/backend/serialization.

Phase 8 (ADR 0016, §5g) adds one static Celery **beat** entry —
``tasks.run_due_scheduled_jobs_task``, fired on a short, fixed cadence
(``AUDITLM_API_SCHEDULED_DISPATCH_INTERVAL_SECONDS``) — rather than one beat entry per
``ScheduledJobConfig``. That dispatcher task itself decides which individual jobs are due (each on
its own, DB-configured ``cadence_seconds``) and enqueues them; this needs no custom Celery beat
scheduler class (e.g. a database-backed one) and no new dependency, just the standard static
``beat_schedule`` Celery already ships.
"""

from __future__ import annotations

from celery import Celery

from auditlm_api.settings import get_settings


def _build_celery_app() -> Celery:
    settings = get_settings()
    app = Celery("auditlm_api", broker=settings.redis_url, backend=settings.redis_url)
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        task_track_started=True,
        task_time_limit=settings.run_task_time_limit_seconds,
        task_soft_time_limit=settings.run_task_soft_time_limit_seconds,
        worker_max_tasks_per_child=100,
        broker_connection_retry_on_startup=True,
        beat_schedule={
            "run-due-scheduled-jobs": {
                "task": "auditlm_api.run_due_scheduled_jobs",
                "schedule": float(settings.scheduled_dispatch_interval_seconds),
            },
        },
    )
    app.autodiscover_tasks(["auditlm_api"], related_name="tasks")
    return app


celery_app = _build_celery_app()

__all__ = ["celery_app"]
