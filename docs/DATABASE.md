# EventSync database

## Required tables

- `users`
- `events`
- `sessions`
- `participants`
- `registrations`
- `participant_codes`
- `checkins`
- `audit_logs`
- `waitlists`
- `password_reset_tokens`
- `capacities`

## Integrity rules

`checkins` has a unique constraint on `(participant_id, session_id)`, preventing accepted duplicate attendance independently of application validation. Sessions and events use capacity and time check constraints. Registration also has a unique participant/session constraint.

The `capacities` table stores normalized event/session limits and is synchronized by the organizer create/update flows. `checkins.idempotency_key` provides retry-safe check-in submission; the unique key prevents a retried kiosk request from creating duplicate attendance.

## Backup

Before any migration or rename, export from phpMyAdmin or run:

```powers
mysqldump -u root -p eventsync_db > EventSync-backup.sql
```

The original `event sync` database should be backed up before any future rename or merge:

```powershell
mysqldump -u root -p "event sync" > event-sync-backup.sql
```
