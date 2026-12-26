# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Best Practicify LLC. This file is part of a fork of Plane (https://github.com/makeplane/plane).
"""Comments made through the public API notify like web comments (flag ext.api_comment_notify).

Upstream's /api/v1 comment endpoint records the activity without notification=True, so a comment posted by
an integration (the Governor's weekly report link, its overdue nudges) reaches nobody. With the flag on,
plane_ext waits for that activity row and hands it to upstream's own notifications task, exactly as the
web app's comment endpoint would: the item's subscribers get the in-app notification and, per their
preferences, the email. No upstream file changes.
"""

import datetime as dt
import json

from django.core.serializers.json import DjangoJSONEncoder

from plane.db.models import IssueActivity, IssueComment

API_PREFIX = "/api/v1/"


def from_api(request):
    return request is not None and request.path.startswith(API_PREFIX)


def activity_for(c):
    """Upstream's /api/v1 comment endpoint serialises the comment before it has an id, so its activity row
    has no issue_comment. Match it instead: same item, author and text, unlinked, written just after."""
    return (
        IssueActivity.objects.filter(
            issue_id=c.issue_id,
            field="comment",
            verb="created",
            issue_comment__isnull=True,
            actor_id=c.actor_id,
            new_value=c.comment_html,
            created_at__gte=c.created_at - dt.timedelta(seconds=30),
        )
        .order_by("created_at")
        .first()
    )


def notify(comment_id):
    """'sent', 'waiting' (upstream's activity task has not written the row yet) or 'gone'."""
    from plane.app.serializers import IssueActivitySerializer
    from plane.bgtasks.notification_task import notifications

    c = IssueComment.objects.filter(id=comment_id).first()
    if c is None:
        return "gone"
    acts = list(IssueActivity.objects.filter(issue_comment_id=c.id, field="comment", verb="created"))
    if not acts:
        act = activity_for(c)
        if act is None:
            return "waiting"
        act.issue_comment = c  # upstream's /api/v1 path leaves the link empty; the item's activity feed gains it too
        act.save(update_fields=["issue_comment"])
        acts = [act]
    notifications(
        type="comment.activity.created",
        issue_id=str(c.issue_id),
        project_id=str(c.project_id),
        actor_id=str(c.actor_id or c.created_by_id),
        subscriber=False,
        issue_activities_created=json.dumps(IssueActivitySerializer(acts, many=True).data, cls=DjangoJSONEncoder),
        requested_data=json.dumps({"comment_html": c.comment_html}),
        current_instance=None,
    )
    return "sent"
