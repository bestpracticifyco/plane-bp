# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Best Practicify LLC. This file is part of a fork of Plane (https://github.com/makeplane/plane).
"""plane_ext background work, run by Plane's own Celery worker and beat (PeriodicTask from migration 0003)."""

import datetime as dt

from celery import shared_task


@shared_task(name="plane.ext.tasks.tick")
def tick():
    """Every 5 minutes: pending project grants, scheduled recurrences, missed completion triggers,
    and the attendance day close (Holiday / time off / Absent items for past working days)."""
    from . import access, attendance, recurring

    return {
        "grants_applied": access.apply_all_pending(),
        "recurrences_spawned": recurring.run_due(),
        "attendance_days_closed": attendance.run_due(),
    }


@shared_task(name="plane.ext.tasks.spawn_recurrence", autoretry_for=(Exception,), retry_backoff=30, max_retries=5)
def spawn_recurrence(rule_id, reason, completed_on=None):
    from . import recurring

    day = dt.date.fromisoformat(completed_on) if completed_on else None
    issue = recurring.spawn(rule_id, reason, completed_on=day)
    return str(issue.id) if issue else None


@shared_task(name="plane.ext.tasks.email_intake_admins")
def email_intake_admins(intake_issue_id):
    from . import intake_notify

    return intake_notify.email_admins(intake_issue_id)


@shared_task(name="plane.ext.tasks.notify_api_comment", bind=True, max_retries=6)
def notify_api_comment(self, comment_id):
    """Retries while upstream's activity task (queued at the same time) has not written its row."""
    from . import api_comment_notify

    out = api_comment_notify.notify(comment_id)
    if out == "waiting":
        raise self.retry(countdown=5)
    return out
