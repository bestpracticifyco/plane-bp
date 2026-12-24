# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Best Practicify LLC. This file is part of a fork of Plane (https://github.com/makeplane/plane).
"""Tell a project's Admins about each new Intake submission (flag ext.intake_notify).

Upstream subscribes only the submitter. Upstream's notification and email tasks also look the item up
with `Issue.objects`, which leaves out Triage-state items, so nothing about a pending Intake item ever
reaches anyone. Two parts:
- the Admins are subscribed, so once the item is accepted they get upstream's normal notifications;
- each Admin gets one short email now, through the instance's SMTP settings, with a link to the
  Intake page. It carries the title only: the description can hold personal details (health, leave).
"""

import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.utils.html import escape

log = logging.getLogger("plane.worker")

ADMIN = 20


def approvers(project_id, exclude_user_id=None):
    from plane.db.models import ProjectMember

    ids = set(
        ProjectMember.objects.filter(project_id=project_id, role=ADMIN, is_active=True, member__is_active=True)
        .values_list("member_id", flat=True)
    )
    return ids - {exclude_user_id}


def subscribe_admins(intake_issue):
    from plane.db.models import Issue, IssueSubscriber

    issue = Issue.all_objects.filter(id=intake_issue.issue_id).only("id", "created_by_id").first()
    if issue is None:
        return []
    want = approvers(intake_issue.project_id, issue.created_by_id)
    have = set(IssueSubscriber.objects.filter(issue_id=issue.id).values_list("subscriber_id", flat=True))
    IssueSubscriber.objects.bulk_create(
        [
            IssueSubscriber(
                issue_id=issue.id,
                subscriber_id=uid,
                project_id=intake_issue.project_id,
                workspace_id=intake_issue.workspace_id,
            )
            for uid in sorted(want - have, key=str)
        ],
        ignore_conflicts=True,
    )
    return sorted(want, key=str)


def intake_url(intake_issue):
    base = (getattr(settings, "WEB_URL", None) or "").rstrip("/")
    path = f"/{intake_issue.workspace.slug}/projects/{intake_issue.project_id}/intake?currentTab=open&inboxIssueId={intake_issue.issue_id}"
    return f"{base}{path}" if base else path


def email_admins(intake_issue_id):
    """Send one email per Admin. Returns the number sent; a failure is logged, never raised into the request."""
    from plane.db.models import IntakeIssue, User
    from plane.license.utils.instance_value import get_email_configuration

    ii = (
        IntakeIssue.all_objects.filter(id=intake_issue_id)
        .select_related("issue", "issue__created_by", "project", "workspace")
        .first()
    )
    if ii is None or ii.issue is None:
        return 0
    receivers = list(
        User.objects.filter(id__in=approvers(ii.project_id, ii.issue.created_by_id)).exclude(email="")
    )
    if not receivers:
        return 0
    host, user, password, port, use_tls, use_ssl, sender = get_email_configuration()
    if not host:
        log.info("intake_notify: no SMTP host configured; skipped")
        return 0
    who = (ii.issue.created_by.display_name if ii.issue.created_by else "") or "Someone"
    ref = f"{ii.project.identifier}-{ii.issue.sequence_id}"
    url = intake_url(ii)
    subject = f"New request in {ii.project.name}: {ii.issue.name}"[:200]
    text = (
        f"{who} submitted a request to {ii.project.name} ({ref}):\n\n"
        f"  {ii.issue.name}\n\n"
        f"Review it and Accept or Decline in Plane:\n{url}\n\n"
        "You get this because you are an Admin of the project."
    )
    html = (
        f"<p>{escape(who)} submitted a request to <b>{escape(ii.project.name)}</b> ({escape(ref)}):</p>"
        f"<p style='font-size:16px'>{escape(ii.issue.name)}</p>"
        f"<p><a href='{escape(url)}'>Review it and Accept or Decline in Plane</a></p>"
        "<p style='color:#666;font-size:12px'>You get this because you are an Admin of the project.</p>"
    )
    connection = get_connection(
        host=host,
        port=int(port),
        username=user,
        password=password,
        use_tls=use_tls == "1",
        use_ssl=use_ssl == "1",
    )
    sent = 0
    for r in receivers:
        try:
            msg = EmailMultiAlternatives(subject=subject, body=text, from_email=sender, to=[r.email], connection=connection)
            msg.attach_alternative(html, "text/html")
            msg.send()
            sent += 1
        except Exception:  # SMTP trouble must not block the other receivers
            log.exception("intake_notify: email to an approver failed")
    return sent
