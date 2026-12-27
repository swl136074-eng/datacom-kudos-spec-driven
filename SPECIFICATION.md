# Kudos System Specification

**Product:** Internal Employee Portal — Kudos Feature
**Owner:** Datacom Engineering (Graduate Developer / AI Architect)
**Version:** 1.0 (approved after human review and refinement of AI-generated draft)
**Date:** 2026-12-27
**Repository:** https://github.com/swl136074-eng/datacom-kudos-spec-driven

## 1. Purpose and Scope

Enable employees to recognise colleagues with short public messages of appreciation, displayed in a dashboard feed, while giving administrators tools to moderate inappropriate or spammy content. This specification is the single source of truth used to generate the implementation plan and code; it was refined by the developer before approval (specification-first, human-in-the-loop).

---

## 2. Functional Requirements

### 2.1 User Stories

1. **US-01 — Authenticate.** As an employee, I can sign in with my existing portal account so that kudos are attributable to a real person.
2. **US-02 — Select a colleague.** As a user, I can select another user from a searchable list of active colleagues (excluding myself).
3. **US-03 — Write and submit kudos.** As a user, I can write a short appreciation message (3–500 characters) and submit it; the kudos is stored with my user ID, recipient ID and timestamp.
4. **US-04 — Public feed.** As a user, I can view a feed of recently submitted, visible kudos on the main dashboard, ordered newest first, with pagination.
5. **US-05 — Content moderation (added by architect).** As an administrator, I can hide or delete inappropriate kudos messages, with the action recorded for audit.
6. **US-06 — Validation and error handling.** As a user, I receive clear feedback when input is invalid, empty, self-directed, duplicated, or when the service is unavailable.
7. **US-07 — Responsive UI.** As a user on desktop or mobile, the compose form and feed remain usable and readable.

### 2.2 Acceptance Criteria

| Story | Acceptance Criteria |
|---|---|
| US-01 | Unauthenticated `POST /api/kudos` returns `401`. Session cookie is `HttpOnly`, `SameSite=Lax`, `Secure` in production. |
| US-02 | `GET /api/users` returns only `active = 1` users, excluding the caller; supports `?q=` substring search; never returns password hashes. |
| US-03 | A valid kudos has `recipient_id` (existing active user, not sender), `message` trimmed to 3–500 characters. Successful creation returns `201` with the created record. Duplicate identical message from the same sender to the same recipient within 60 seconds returns `409`. |
| US-04 | `GET /api/kudos` returns only `is_visible = 1` records, newest first, with `limit` (1–50, default 20) and `offset` pagination; response includes `total` and `has_more`. |
| US-05 | Only users with `role = 'admin'` can call `PATCH /api/kudos/{id}/moderate` or `DELETE /api/kudos/{id}`. Hiding sets `is_visible = 0`, `moderated_by`, `moderated_at`, `reason_for_moderation`; deletion is a soft delete (`deleted_at`) to preserve audit trail. Non-admin returns `403`. |
| US-06 | Invalid payload returns `400` with a machine-readable `error` code and human-readable `message`; rate limiting caps submissions at 10 per user per minute (`429`). |
| US-07 | CSS grid/flex layout adapts below 640px; form controls and feed cards remain reachable without horizontal scrolling. |

### 2.3 Edge Cases Considered During Review

- **Self-kudos:** rejected (`400 SELF_KUDOS`) to prevent gaming.
- **Spam / duplicates:** 60-second duplicate window + per-user rate limit + optional profanity/masked-word check before storage.
- **Inappropriate content:** admin hide/delete with mandatory reason; hidden kudos disappear from public feed immediately but remain auditable.
- **Inactive/terminated users:** cannot receive kudos; existing kudos remain visible unless moderated.
- **Very long or whitespace-only messages:** trimmed and length-checked after HTML-escaping; control characters stripped.
- **Concurrent moderation and submission:** SQLite transactions with `BEGIN IMMEDIATE` to avoid race conditions.

---

## 3. Technical Design

### 3.1 Database Schema

```sql
CREATE TABLE users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT NOT NULL UNIQUE,
    display_name  TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'employee' CHECK (role IN ('employee', 'admin')),
    active        INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE kudos (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id            INTEGER NOT NULL REFERENCES users(id),
    recipient_id         INTEGER NOT NULL REFERENCES users(id),
    message              TEXT NOT NULL CHECK (length(trim(message)) BETWEEN 3 AND 500),
    is_visible           INTEGER NOT NULL DEFAULT 1 CHECK (is_visible IN (0, 1)),
    moderated_by         INTEGER REFERENCES users(id),
    moderated_at         TEXT,
    reason_for_moderation TEXT,
    deleted_at           TEXT,
    created_at           TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX idx_kudos_feed ON kudos (is_visible, deleted_at, created_at DESC);
CREATE INDEX idx_kudos_sender_time ON kudos (sender_id, created_at DESC);
```

**Architect's refinement of the AI draft:** added `is_visible BOOLEAN DEFAULT TRUE` plus `moderated_by`, `moderated_at`, `reason_for_moderation` and `deleted_at` (soft delete) to support US-05 and audit requirements; added indexes for feed ordering and duplicate/rate-limit checks.

### 3.2 API Endpoints

| Method | Path | Auth | Request | Response |
|---|---|---|---|---|
| POST | `/api/auth/login` | public | `{email, password}` | `200` + `Set-Cookie` session; `401` on bad credentials |
| POST | `/api/auth/logout` | session | — | `204` |
| GET | `/api/users?q=` | employee | query string | `200 {users:[{id, display_name}]}` |
| GET | `/api/kudos?limit=&offset=` | employee | query string | `200 {items:[...], total, has_more}` |
| POST | `/api/kudos` | employee | `{recipient_id, message}` | `201 {kudos}`; `400`/`409`/`429` on errors |
| PATCH | `/api/kudos/{id}/moderate` | admin | `{is_visible, reason}` | `200 {kudos}`; `403` if not admin |
| DELETE | `/api/kudos/{id}` | admin | — | `200 {deleted:true}` (soft delete) |

All responses set `Content-Type: application/json`, `X-Content-Type-Options: nosniff`. Error shape: `{"error": "CODE", "message": "..."}`.

### 3.3 Frontend Components

- `LoginForm` — email/password; displays auth errors.
- `KudosComposer` — searchable colleague selector (from `GET /api/users`), message textarea with live character counter (3–500), submit button with disabled state while posting, inline validation messages.
- `KudosFeed` — paginated card list (`GET /api/kudos`), shows sender, recipient, message, relative timestamp; "Load more" button.
- `ModerationPanel` (admin only) — hide/delete controls with reason prompt; calls PATCH/DELETE and refreshes the feed.
- Responsive CSS: single-column below 640px, two-column dashboard above 900px.

### 3.4 Security

- Authentication via server-side sessions; passwords stored as PBKDF2-HMAC-SHA256 hashes with per-user salt.
- Authorization checks on every mutating endpoint; admin role enforced server-side (never client-side only).
- Output encoding (no `innerHTML` with user text; frontend uses `textContent`), parameterised SQL to prevent injection.
- Input sanitisation: trim, strip control characters, length enforcement, duplicate/rate limiting.
- `HttpOnly`, `SameSite=Lax` cookies; HTTPS termination at reverse proxy in production.

### 3.5 Performance

- Indexed feed query (`idx_kudos_feed`) with keyset/offset pagination; default 20 items per page.
- `GET /api/users` limited to 100 active users per query for the colleague picker.
- SQLite WAL mode for concurrent reads; short write transactions.
- Future scaling: cache the first page of the feed for 30 seconds with invalidation on new kudos/moderation.

### 3.6 Error Handling and Logging

- Structured JSON logs with timestamp, level, endpoint, user ID (hashed) and error code; never log message bodies or passwords.
- Global exception handler returns `500 INTERNAL_ERROR` without stack traces to clients.
- Client retries `GET` requests once on transient network failure; `POST` is never auto-retried to avoid duplicates.

---

## 4. Implementation Plan

| # | Task | Depends on | Testing / Exit Criteria |
|---|---|---|---|
| 1 | Initialise repository, SQLite schema and seed users | — | `schema.sql` applies cleanly; seed script idempotent |
| 2 | Auth endpoints and session middleware | 1 | Unit tests for login/logout/401/403 |
| 3 | `GET /api/users` and `GET /api/kudos` with pagination | 1, 2 | Only active users and visible kudos returned; ordering verified |
| 4 | `POST /api/kudos` with validation, duplicate and rate limit | 2, 3 | Tests for valid, empty, too-long, self, duplicate, unknown recipient |
| 5 | Admin moderation PATCH/DELETE + audit fields | 3, 4 | Non-admin 403; hidden kudos absent from feed; audit columns populated |
| 6 | Frontend components and responsive styling | 3, 4, 5 | Manual browser check at 375px and 1280px widths; `textContent` only |
| 7 | Integration tests, documentation and deployment notes | 1–6 | `python3 -m unittest discover -s tests` passes; README complete |

### Deployment Considerations

Run behind a TLS-terminating reverse proxy; store SQLite file on a persistent volume with daily backups; set `SESSION_SECRET` via environment variable; run migrations via schema version table before starting the service.

---

## 5. Reflection (Spec-Driven vs. Vibe Coding)

Writing and reviewing the specification before implementation forced explicit decisions on moderation, soft deletion, duplicate prevention and authorization — gaps that interactive "vibe coding" typically leaves for later patching. The most challenging part of reviewing the AI-generated draft was spotting missing non-functional requirements (rate limiting, audit trail, pagination indexes) and adding them to the design before any code was written. A complete approved blueprint made the subsequent implementation deterministic and testable.
