# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Best Practicify LLC. This file is part of a fork of Plane (https://github.com/makeplane/plane).
"""ext.api_comment_notify: a comment posted through /api/v1 notifies the item's subscribers like a web comment."""

import pytest
from celery.exceptions import Retry

from plane.db.models import IssueActivity, IssueComment, IssueSubscriber, Notification
from plane.ext import api_comment_notify, services, tasks

pytestmark = pytest.mark.django_db


@pytest.fixture
def queued(monkeypatch):
    """Record the ext notify task instead of queueing it; drop upstream's tasks (no broker in tests)."""
    from celery.app.task import Task

    class Seen(list):
        pass

    seen = Seen()

    def delay(self, *a, **kw):
        if self.name == "plane.ext.tasks.notify_api_comment":
            seen.append(a[0] if a else kw["comment_id"])
        if self.name.endswith("issue_activities_task.issue_activity"):
            upstream.append(kw)

    upstream = []
    monkeypatch.setattr(Task, "delay", delay)
    seen.upstream = upstream
    return seen


@pytest.fixture
def on(ws):
    services.set_flags(ws.id, {"ext.api_comment_notify": True})


def _post(client_for, user, ws, project, issue, prefix, capture):
    path = "work-items" if prefix == "/api/v1" else "issues"
    with capture(execute=True):
        r = client_for(user).post(
            f"{prefix}/workspaces/{ws.slug}/projects/{project.id}/{path}/{issue.id}/comments/",
            {"comment_html": "<p>[Governor] Weekly report is ready</p>"},
            format="json",
        )
    assert r.status_code in (200, 201), r.content
    return IssueComment.objects.filter(issue=issue).latest("created_at")


def test_api_comment_queues_the_notification(
    client_for, people, ws, project, issue, queued, on, django_capture_on_commit_callbacks
):
    c = _post(client_for, people["admin"], ws, project, issue, "/api/v1", django_capture_on_commit_callbacks)
    assert queued == [str(c.id)]


def test_end_to_end_with_upstreams_real_activity_task(
    client_for, people, ws, project, issue, queued, on, django_capture_on_commit_callbacks
):
    """The real /api/v1 path: upstream's activity row has no comment link; the ext task finds it by content,
    links it, and the subscriber is notified with the comment's text."""
    from plane.bgtasks.issue_activities_task import issue_activity

    IssueSubscriber.objects.create(issue=issue, subscriber=people["member"], project=project, workspace=ws)
    c = _post(client_for, people["admin"], ws, project, issue, "/api/v1", django_capture_on_commit_callbacks)
    (kw,) = queued.upstream
    assert kw.get("notification", False) is False  # upstream's API path never notifies
    issue_activity(**kw)  # run upstream's task as the worker would
    act = IssueActivity.objects.get(issue=issue, field="comment")
    assert act.issue_comment_id is None  # the upstream gap
    assert tasks.notify_api_comment(str(c.id)) == "sent"
    act.refresh_from_db()
    assert act.issue_comment_id == c.id
    (n,) = Notification.objects.filter(entity_identifier=issue.id)
    assert n.receiver_id == people["member"].id
    assert "Weekly report is ready" in n.data["issue_activity"]["issue_comment"]
    assert tasks.notify_api_comment(str(c.id)) == "sent"  # already linked: found directly


def test_web_comments_and_flag_off_are_left_to_upstream(
    client_for, people, ws, project, issue, queued, django_capture_on_commit_callbacks
):
    _post(client_for, people["admin"], ws, project, issue, "/api/v1", django_capture_on_commit_callbacks)
    assert queued == []  # flag off
    services.set_flags(ws.id, {"ext.api_comment_notify": True})
    _post(client_for, people["admin"], ws, project, issue, "/api", django_capture_on_commit_callbacks)
    assert queued == []  # the web endpoint notifies on its own


def _comment_with_activity(people, ws, project, issue, activity=True):
    c = IssueComment.objects.create(
        issue=issue, project=project, workspace=ws, comment_html="<p>Link</p>", actor=people["admin"]
    )
    if activity:
        IssueActivity.objects.create(
            issue=issue,
            project=project,
            workspace=ws,
            actor=people["admin"],
            verb="created",
            field="comment",
            comment="created a comment",
            new_value="<p>Link</p>",
            issue_comment=c,
        )
    return c


def test_notify_reaches_subscribers_not_the_author(people, ws, project, issue):
    IssueSubscriber.objects.create(issue=issue, subscriber=people["member"], project=project, workspace=ws)
    IssueSubscriber.objects.create(issue=issue, subscriber=people["admin"], project=project, workspace=ws)
    c = _comment_with_activity(people, ws, project, issue)
    assert api_comment_notify.notify(str(c.id)) == "sent"
    got = Notification.objects.filter(entity_identifier=issue.id)
    assert {n.receiver_id for n in got} == {people["member"].id}


def test_waiting_until_upstream_writes_the_activity_then_gone(people, ws, project, issue, monkeypatch):
    c = _comment_with_activity(people, ws, project, issue, activity=False)
    cid = str(c.id)
    assert api_comment_notify.notify(cid) == "waiting"
    with pytest.raises(Retry):
        tasks.notify_api_comment(cid)
    IssueComment.all_objects.filter(id=cid).delete()
    assert api_comment_notify.notify(cid) == "gone"
    assert tasks.notify_api_comment(cid) == "gone"


def test_from_api():
    class R:
        def __init__(self, path):
            self.path = path

    assert api_comment_notify.from_api(R("/api/v1/workspaces/x/"))
    assert not api_comment_notify.from_api(R("/api/workspaces/x/"))
    assert not api_comment_notify.from_api(None)
