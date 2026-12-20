# EventSync API

All mutating API routes require CSRF-safe browser/session authentication. JSON routes reject missing authorization.

| Method | Route | Purpose |
|---|---|---|
| POST | `/api/auth/logout` | End API session |
| GET/POST | `/api/events` | List or create events |
| GET/POST | `/api/sessions` | List or create sessions |
| GET | `/api/participants` | Organizer participant list |
| POST | `/api/registrations` | Register/waitlist a session |
| POST | `/checker/api/checkin` | Verify QR or manual token; accepts optional `idempotency_key` |
| GET | `/api/checkin/history` | Recent check-ins |
| GET | `/api/dashboard/live` | Live capacity and attendance |
| GET | `/api/dashboard/stats` | Live dashboard report |
| GET | `/api/reports/attendance` | Attendance report JSON |
| GET | `/organizer/reports/attendance.csv` | Attendance CSV |
| GET | `/health` | Process health |
| GET | `/health/database` | Database health |
