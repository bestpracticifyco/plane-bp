/**
 * SPDX-License-Identifier: AGPL-3.0-only
 * Copyright (c) 2026 Best Practicify LLC. This file is part of a fork of Plane (https://github.com/makeplane/plane).
 */

import { TOAST_TYPE, setToast } from "@plane/propel/toast";

const MAX_LENGTH = 300;

/**
 * The readable reason in a refused work-item update, or null. The API service rejects with the
 * response body, e.g. `{"state_id": ["Add this work item to a module (its Function) first"]}` from the
 * plane_ext guards, or `{"error": "..."}`.
 */
export function extErrorReason(err: unknown): string | null {
  const out: string[] = [];
  const walk = (x: unknown) => {
    if (typeof x === "string") out.push(x);
    else if (Array.isArray(x)) x.forEach(walk);
    else if (x && typeof x === "object") Object.values(x).forEach(walk);
  };
  walk(err);
  const text = [...new Set(out.map((s) => s.trim()).filter(Boolean))].join(" ");
  if (!text || text.startsWith("<")) return null; // an HTML error page is not a reason
  return text.length > MAX_LENGTH ? `${text.slice(0, MAX_LENGTH)}…` : text;
}

/**
 * Patch 0008: called before upstream's generic "Work item update failed" toast. Shows the reason
 * instead and returns true when the error carries one; returns false to let upstream's toast run.
 */
export function extUpdateFailedToast(err: unknown): boolean {
  const reason = extErrorReason(err);
  if (!reason) return false;
  setToast({ type: TOAST_TYPE.ERROR, title: "Work item not updated", message: reason });
  return true;
}
