# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Best Practicify LLC. This file is part of a fork of Plane (https://github.com/makeplane/plane).
"""Report pages (flag ext.report_pages): the Governor upserts locked project Pages by external id."""

import pytest

from plane.db.models import Page, ProjectPage
from plane.ext import services

SRC = "governor-report"


@pytest.fixture
def on(ws):
    services.set_flags(ws.id, {"ext.report_pages": True})


@pytest.fixture
def url(base, project):
    return f"{base}/projects/{project.id}/report-pages/"


def body(**kw):
    return {
        "external_source": SRC,
        "external_id": "weekly-2027-W01",
        "name": "Weekly 2027-W01",
        "description_html": "<h2>Hi</h2>",
        **kw,
    }


@pytest.mark.django_db
def test_admin_creates_a_locked_project_page_then_updates_it(client_for, people, project, url, on):
    c = client_for(people["admin"])
    r = c.put(url, body(), format="json")
    assert r.status_code == 201, r.content
    page = Page.objects.get(id=r.json()["id"])
    assert page.is_locked and page.access == 0 and page.owned_by == people["admin"]
    assert page.description_binary is None and page.description_stripped == "Hi"
    assert ProjectPage.objects.filter(project=project, page=page).exists()

    Page.objects.filter(id=page.id).update(description_binary=b"old")
    r = c.put(url, body(description_html="<p>New</p>", name="Weekly 2027-W01 (rerun)"), format="json")
    assert r.status_code == 200 and r.json()["id"] == str(page.id)
    page.refresh_from_db()
    assert page.name == "Weekly 2027-W01 (rerun)" and page.description_html == "<p>New</p>"
    assert page.description_binary is None  # rebuilt from the HTML by the live server
    assert Page.objects.filter(external_source=SRC).count() == 1


@pytest.mark.django_db
def test_archive_unlock_and_list(client_for, people, project, url, on):
    c = client_for(people["admin"])
    c.put(url, body(), format="json")
    c.put(url, body(external_id="weekly-2027-W02", name="Weekly 2027-W02"), format="json")
    r = c.put(
        url,
        {"external_source": SRC, "external_id": "weekly-2027-W01", "archived": True, "is_locked": False},
        format="json",
    )
    assert r.status_code == 200 and r.json()["archived_at"] and not r.json()["is_locked"]
    r = c.put(url, {"external_source": SRC, "external_id": "weekly-2027-W01", "archived": False}, format="json")
    assert r.json()["archived_at"] is None

    r = client_for(people["member"]).get(url, {"external_source": SRC})
    assert r.status_code == 200
    assert [p["external_id"] for p in r.json()] == ["weekly-2027-W02", "weekly-2027-W01"]
    assert client_for(people["member"]).get(url).status_code == 400  # external_source is required


@pytest.mark.django_db
def test_other_sources_and_projects_are_separate(client_for, people, ws, project, base, url, on):
    from plane.db.models import Project, ProjectMember

    other = Project.objects.create(name="Other", identifier="OTHER", workspace=ws)
    ProjectMember.objects.create(project=other, workspace=ws, member=people["admin"], role=20)
    c = client_for(people["admin"])
    c.put(url, body(), format="json")
    r = c.put(f"{base}/projects/{other.id}/report-pages/", body(), format="json")
    assert r.status_code == 201  # same external id, different project: a new page
    r = c.put(url, body(external_source="someone-else"), format="json")
    assert r.status_code == 201
    assert Page.objects.filter(external_id="weekly-2027-W01").count() == 3


@pytest.mark.django_db
@pytest.mark.parametrize("who", ["member", "guest", "outsider"])
def test_only_project_admins_write(client_for, people, url, on, who):
    assert client_for(people[who]).put(url, body(), format="json").status_code == 403
    assert not Page.objects.exists()


@pytest.mark.django_db
def test_guests_and_outsiders_cannot_list(client_for, people, url, on):
    for who in ("guest", "outsider"):
        assert client_for(people[who]).get(url, {"external_source": SRC}).status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize(
    "bad",
    [
        {"external_id": ""},
        {"external_source": None},
        {"external_id": "x" * 256},
        {"name": " "},
        {"description_html": 5},
        {"description_html": "x" * 1_000_001},
        {"is_locked": "yes"},
        {"archived": 1},
    ],
)
def test_bad_requests(client_for, people, url, on, bad):
    r = client_for(people["admin"]).put(url, body(**bad), format="json")
    assert r.status_code == 400
    assert not Page.objects.exists()


@pytest.mark.django_db
def test_new_page_needs_name_and_html(client_for, people, url, on):
    r = client_for(people["admin"]).put(url, {"external_source": SRC, "external_id": "w"}, format="json")
    assert r.status_code == 400 and not Page.objects.exists()


@pytest.mark.django_db
def test_flag_off(client_for, people, url):
    assert client_for(people["admin"]).put(url, body(), format="json").status_code == 404
