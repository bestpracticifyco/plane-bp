# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Best Practicify LLC. This file is part of a fork of Plane (https://github.com/makeplane/plane).
"""ext.intake_notify: project Admins hear about every new Intake submission (loaner devices, HR, supplies)."""

import pytest
from django.core import mail

from plane.db.models import Intake, IntakeIssue, Issue, IssueSubscriber, ProjectMember
from plane.ext import intake_notify, services

pytestmark = pytest.mark.django_db


@pytest.fixture
def second_admin(ws, project):
    from plane.db.models import User, WorkspaceMember

    u = User.objects.create(email="imran@example.com", username="imran")
    WorkspaceMember.objects.create(workspace=ws, member=u, role=15)
    ProjectMember.objects.create(project=project, workspace=ws, member=u, role=20)
    return u


@pytest.fixture
def queued(monkeypatch, settings):
    """Record ext email tasks instead of queueing them; drop upstream's tasks (no broker in tests)."""
    from celery.app.task import Task

    seen = []

    def delay(self, *a, **kw):
        if self.name == "plane.ext.tasks.email_intake_admins":
            seen.append(a[0] if a else kw["intake_issue_id"])

    monkeypatch.setattr(Task, "delay", delay)
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.WEB_URL = "https://plane.example.com"
    monkeypatch.setattr(
        "plane.license.utils.instance_value.get_email_configuration",
        lambda: ("smtp.example.com", "u", "p", "587", "1", "0", "Plane <plane@example.com>"),
    )
    return seen


def _submit_as(client_for, user, ws, project, django_capture_on_commit_callbacks, name="Loaner: Mon 5 Jan - Fri 9 Jan"):
    Intake.objects.get_or_create(name="Intake", project=project, workspace=ws)
    with django_capture_on_commit_callbacks(execute=True):
        r = client_for(user).post(
            f"/api/workspaces/{ws.slug}/projects/{project.id}/intake-issues/",
            {"issue": {"name": name, "description_html": "<p>Reason: my mother is in hospital</p>"}},
            format="json",
        )
    assert r.status_code == 200, r.content
    return Issue.all_objects.get(name=name)


def _subscribers(issue):
    return set(IssueSubscriber.objects.filter(issue=issue).values_list("subscriber_id", flat=True))


def test_admins_are_subscribed_and_emailed(
    client_for, people, ws, project, second_admin, queued, django_capture_on_commit_callbacks
):
    services.set_flags(ws.id, {"ext.intake_notify": True})
    item = _submit_as(client_for, people["guest"], ws, project, django_capture_on_commit_callbacks)
    subs = _subscribers(item)
    assert {people["admin"].id, second_admin.id} <= subs
    assert people["member"].id not in subs  # Members are not approvers

    assert len(queued) == 1
    sent = intake_notify.email_admins(queued[0])
    assert sent == 2
    to = sorted(m.to[0] for m in mail.outbox)
    assert to == sorted([people["admin"].email, second_admin.email])
    body = mail.outbox[0].body
    assert "Loaner: Mon 5 Jan - Fri 9 Jan" in body and f"inboxIssueId={item.id}" in body
    assert body.startswith(f"{people['guest'].display_name or 'Someone'} submitted")
    assert "hospital" not in body and "hospital" not in mail.outbox[0].alternatives[0][0]  # title only


def test_submitting_admin_is_not_emailed(
    client_for, people, ws, project, second_admin, queued, django_capture_on_commit_callbacks
):
    services.set_flags(ws.id, {"ext.intake_notify": True})
    item = _submit_as(client_for, people["admin"], ws, project, django_capture_on_commit_callbacks)
    assert IssueSubscriber.objects.filter(issue=item, subscriber=people["admin"]).count() <= 1
    intake_notify.email_admins(queued[0])
    assert [m.to[0] for m in mail.outbox] == [second_admin.email]


def test_inactive_admins_are_left_out(
    client_for, people, ws, project, second_admin, queued, django_capture_on_commit_callbacks
):
    services.set_flags(ws.id, {"ext.intake_notify": True})
    ProjectMember.objects.filter(member=second_admin).update(is_active=False)
    item = _submit_as(client_for, people["guest"], ws, project, django_capture_on_commit_callbacks)
    assert second_admin.id not in _subscribers(item)
    intake_notify.email_admins(queued[0])
    assert [m.to[0] for m in mail.outbox] == [people["admin"].email]


def test_flag_off_changes_nothing(
    client_for, people, ws, project, second_admin, queued, django_capture_on_commit_callbacks
):
    item = _submit_as(client_for, people["guest"], ws, project, django_capture_on_commit_callbacks)
    assert not ({people["admin"].id, second_admin.id} & _subscribers(item))
    assert queued == []


def test_existing_subscription_is_kept_once(people, ws, project, states, queued):
    services.set_flags(ws.id, {"ext.intake_notify": True})
    intake, _ = Intake.objects.get_or_create(name="Intake", project=project, workspace=ws)
    item = Issue.objects.create(name="Loaner", project=project, workspace=ws, state=states["backlog"])
    IssueSubscriber.objects.create(issue=item, subscriber=people["admin"], project=project, workspace=ws)
    IntakeIssue.objects.create(intake=intake, issue=item, project=project, workspace=ws)
    assert IssueSubscriber.objects.filter(issue=item, subscriber=people["admin"]).count() == 1


def test_no_smtp_means_no_email(people, ws, project, states, monkeypatch, settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    monkeypatch.setattr(
        "plane.license.utils.instance_value.get_email_configuration", lambda: (None, None, None, "587", "1", "0", "x")
    )
    intake, _ = Intake.objects.get_or_create(name="Intake", project=project, workspace=ws)
    item = Issue.objects.create(name="Loaner", project=project, workspace=ws, state=states["backlog"])
    ii = IntakeIssue.objects.create(intake=intake, issue=item, project=project, workspace=ws)
    assert intake_notify.email_admins(str(ii.id)) == 0 and mail.outbox == []
