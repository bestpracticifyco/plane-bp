# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Best Practicify LLC. This file is part of a fork of Plane (https://github.com/makeplane/plane).
"""Report pages (flag ext.report_pages): the Governor writes its weekly reports as Plane Pages, so the
report stays inside Plane and project membership decides who can read it.

Plane's public API has no pages. This endpoint upserts one project page by (external_source, external_id):
the HTML replaces the page body and the stored editor binary is cleared, so the live server rebuilds it
from the HTML the next time the page is opened. Pages are public to the project's members (never
private: a private page would be visible to the Governor's own account only) and locked by default.
"""

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from plane.db.models import Page, Project, ProjectPage

from .views import ADMIN, MEMBER, ExtBaseView

MAX_HTML = 1_000_000  # bytes; a weekly report is ~50 KB


def page_json(p, project_id):
    return {
        "id": str(p.id),
        "project_id": str(project_id),
        "name": p.name,
        "external_source": p.external_source,
        "external_id": p.external_id,
        "is_locked": p.is_locked,
        "archived_at": p.archived_at.isoformat() if p.archived_at else None,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }


def project_pages(project, source):
    return Page.objects.filter(
        project_pages__project=project, project_pages__deleted_at__isnull=True, external_source=source
    ).order_by("-created_at")


class ReportPageEndpoint(ExtBaseView):
    flag = "ext.report_pages"

    def get(self, request, slug, project_id):
        """The project's pages from one source (?external_source=, required), newest first."""
        ws = self.workspace(slug)
        self.require_project_role(slug, project_id, MEMBER)
        source = request.query_params.get("external_source")
        if not source:
            raise ValidationError({"external_source": ["required"]})
        project = get_object_or_404(Project, id=project_id, workspace=ws)
        return Response([page_json(p, project.id) for p in project_pages(project, source)[:200]])

    def put(self, request, slug, project_id):
        ws = self.workspace(slug)
        self.require_project_role(slug, project_id, ADMIN)
        project = get_object_or_404(Project, id=project_id, workspace=ws)
        data = request.data
        source, ext_id = data.get("external_source"), data.get("external_id")
        errors = {}
        for key, value in (("external_source", source), ("external_id", ext_id)):
            if not isinstance(value, str) or not value.strip() or len(value) > 255:
                errors[key] = ["a non-empty string of at most 255 characters"]
        name = data.get("name")
        html = data.get("description_html")
        if name is not None and (not isinstance(name, str) or not name.strip()):
            errors["name"] = ["a non-empty string"]
        if html is not None and (not isinstance(html, str) or len(html.encode()) > MAX_HTML):
            errors["description_html"] = [f"a string of at most {MAX_HTML} bytes"]
        for key in ("is_locked", "archived"):
            if key in data and not isinstance(data[key], bool):
                errors[key] = ["true or false"]
        if errors:
            raise ValidationError(errors)

        with transaction.atomic():
            page = project_pages(project, source).filter(external_id=ext_id).select_for_update().first()
            created = page is None
            if created:
                if name is None or html is None:
                    raise ValidationError({"name": ["name and description_html are required for a new page"]})
                page = Page.objects.create(
                    workspace=ws,
                    name=name,
                    description_html=html,
                    description_binary=None,
                    owned_by=request.user,
                    access=0,
                    is_locked=data.get("is_locked", True),
                    external_source=source,
                    external_id=ext_id,
                )
                ProjectPage.objects.create(workspace=ws, project=project, page=page)
            else:
                if name is not None:
                    page.name = name
                if html is not None:
                    page.description_html = html
                    page.description_binary = None  # the live server rebuilds the document from the HTML
                    page.description_json = {}
                    page.description_stripped = None
                if "is_locked" in data:
                    page.is_locked = data["is_locked"]
            if "archived" in data:
                page.archived_at = timezone.now().date() if data["archived"] else None
            page.save()
        return Response(page_json(page, project.id), status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)
