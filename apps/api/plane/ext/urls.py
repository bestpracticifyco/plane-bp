# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Best Practicify LLC. This file is part of a fork of Plane (https://github.com/makeplane/plane).
"""Routes under /api/ext/v1/ (PRD Appendix D)."""

from django.urls import path

from . import views, views_access, views_attendance, views_pages, views_recurrence

WS = "workspaces/<str:slug>"
PRJ = WS + "/projects/<uuid:project_id>"
ITEM = PRJ + "/work-items/<uuid:issue_id>"

urlpatterns = [
    path("health/", views.HealthEndpoint.as_view(), name="ext-health"),
    path(f"{WS}/properties/", views.DefinitionListEndpoint.as_view(), name="ext-definitions"),
    path(f"{WS}/properties/<uuid:pk>/", views.DefinitionDetailEndpoint.as_view(), name="ext-definition"),
    path(f"{WS}/properties/<uuid:pk>/options/", views.OptionListEndpoint.as_view(), name="ext-options"),
    path(f"{WS}/properties/<uuid:pk>/options/<uuid:oid>/", views.OptionDetailEndpoint.as_view(), name="ext-option"),
    path(f"{WS}/values/bulk/", views.BulkValuesEndpoint.as_view(), name="ext-values-bulk"),
    path(f"{WS}/schema/", views.SchemaEndpoint.as_view(), name="ext-schema"),
    path(f"{WS}/flags/", views.FlagEndpoint.as_view(), name="ext-flags"),
    path(f"{WS}/access/", views_access.AccessMatrixEndpoint.as_view(), name="ext-access"),
    path(f"{WS}/access/grants/", views_access.AccessGrantEndpoint.as_view(), name="ext-access-grants"),
    path(f"{WS}/access/log/", views_access.AccessLogEndpoint.as_view(), name="ext-access-log"),
    path(f"{WS}/recurrence/", views_recurrence.WorkspaceRecurrenceEndpoint.as_view(), name="ext-recurrence"),
    path(
        f"{WS}/recurrence/<uuid:pk>/<str:action>/",
        views_recurrence.RuleActionEndpoint.as_view(),
        name="ext-recurrence-action",
    ),
    path(f"{WS}/attendance/me/", views_attendance.MyAttendanceEndpoint.as_view(), name="ext-attendance-me"),
    path(f"{WS}/attendance/team/", views_attendance.TeamAttendanceEndpoint.as_view(), name="ext-attendance-team"),
    path(
        f"{WS}/attendance/settings/",
        views_attendance.AttendanceSettingsEndpoint.as_view(),
        name="ext-attendance-settings",
    ),
    path(
        f"{WS}/attendance/<str:action>/",
        views_attendance.ClockEndpoint.as_view(),
        name="ext-attendance-clock",
    ),
    path(f"{WS}/handoff/", views.HandoffEndpoint.as_view(), name="ext-handoff"),
    path(f"{PRJ}/bindings/", views.BindingEndpoint.as_view(), name="ext-bindings"),
    path(f"{PRJ}/values/", views.ProjectValuesEndpoint.as_view(), name="ext-project-values"),
    path(f"{PRJ}/columns/", views.ColumnPreferenceEndpoint.as_view(), name="ext-columns"),
    path(f"{ITEM}/values/", views.IssueValuesEndpoint.as_view(), name="ext-values"),
    path(f"{ITEM}/values/<uuid:definition_id>/", views.IssueValueDetailEndpoint.as_view(), name="ext-value"),
    path(f"{PRJ}/recurrence/", views_recurrence.ProjectRecurrenceEndpoint.as_view(), name="ext-project-recurrence"),
    path(f"{ITEM}/recurrence/", views_recurrence.ItemRecurrenceEndpoint.as_view(), name="ext-item-recurrence"),
    path(f"{ITEM}/activity/", views.ActivityEndpoint.as_view(), name="ext-activity"),
    path(f"{PRJ}/report-pages/", views_pages.ReportPageEndpoint.as_view(), name="ext-report-pages"),
]
