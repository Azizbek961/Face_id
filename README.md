# Samo Smart Attendance

Smart attendance and user enrollment platform built with Django and Django REST Framework for schools and controlled-entry environments. The system receives face-recognition events from Hikvision terminals, converts them into attendance records, applies schedule-aware status rules, and sends Telegram notifications to registered users.

## Overview

This project exists to replace manual attendance tracking with a device-driven workflow that is easier to audit, faster to operate, and safer to scale.

At its core, the application:

- manages students and staff in a central Django admin and web dashboard
- syncs enrolled users and face images to a Hikvision face terminal
- accepts webhook events from access-control devices
- creates daily `IN` / `OUT` attendance records automatically
- applies lateness and early-exit rules using assigned schedules
- sends attendance notifications through Telegram

The repository is currently focused on attendance management and Hikvision integration. Fly.io and Windows ESC/POS printing are suitable deployment and integration targets, but this repository currently ships with Gunicorn and Nginx deployment examples and does not yet include printer-specific code.

## Features

- Custom user model with support for `student` and `teacher` roles
- Face-based attendance ingestion from Hikvision webhook events
- User enrollment sync to Hikvision devices using ISAPI endpoints
- Face image upload and device-side face registration
- Attendance auto-classification into `on_time`, `late`, and `early_exit`
- Duplicate scan suppression using a configurable event window
- Daily `check_in` / `check_out` creation from sequential scan events
- Schedule management by user, weekday, expected check-in, and expected check-out
- Device registry with last-seen timestamps and raw event logging
- Telegram delivery for check-in and check-out notifications
- Optional async Telegram dispatch using a thread pool
- Staff-only web dashboard for users, schedules, and attendance monitoring
- REST API endpoints for users, attendance, schedules, and device event simulation
- SQLite for local development and PostgreSQL for production
- Media upload support for user face images
- Basic authentication and session authentication for API usage

## Architecture

The application follows a modular Django app structure:

- `users`
  Handles the custom user model, enrollment metadata, contact fields, and CRUD APIs/UI.
- `attendance`
  Owns schedules, attendance records, attendance state transitions, dashboard views, and Telegram notification logic.
- `devices`
  Accepts Hikvision webhook traffic, normalizes device payloads, persists device logs, and synchronizes users to the terminal.
- `face`
  Contains project settings, root URLs, auth wiring, and shared configuration.

### Event flow

1. A Hikvision terminal sends a webhook event to `POST /api/hikvision/event/`.
2. The payload is normalized from either simplified JSON or Hikvision-style embedded event structures.
3. The source IP is validated against `HIKVISION_ALLOWED_IPS` when configured.
4. The system matches `employeeNo` to `users.User.face_id`.
5. A `DeviceLog` record is created for traceability.
6. Duplicate scans inside the configured time window are ignored.
7. The first valid event of the day becomes `check_in`; the second valid event becomes `check_out`.
8. Schedule rules compute late minutes or early-exit minutes.
9. If the user has a Telegram chat ID, a notification is sent or queued after transaction commit.

### Deployment model

- Local/dev: Django + SQLite
- Production: Django + Gunicorn + PostgreSQL + Nginx reverse proxy
- Cloud portability: environment-driven configuration makes the app suitable for Fly.io or similar container platforms, although no `fly.toml` is included in this repository

## Tech Stack

- Python 3
- Django 6
- Django REST Framework
- SQLite for local development
- PostgreSQL for production deployments
- Gunicorn for WSGI serving
- Nginx example config for reverse proxying
- Hikvision ISAPI integration
- Telegram Bot API
- Pillow for image handling
- `requests` with stdlib fallback for external HTTP calls
- Windows-friendly development workflow
- ESC/POS printer integration: planned / external integration point, not implemented in the current codebase
- Fly.io deployment target: supported conceptually through env-based config, not scaffolded in the current repo

## Installation

### Prerequisites

- Python 3.13 or compatible Python 3.x environment
- `pip`
- A virtual environment tool
- PostgreSQL only if you do not want to use SQLite
- A Hikvision terminal if you want real device enrollment and live webhook events

### 1. Clone the repository

```bash
git clone <your-repository-url>
cd face_id
```

### 2. Create and activate a virtual environment

```bash
python -m venv venv
```

Windows PowerShell:

```bash
.\venv\Scripts\Activate.ps1
```

macOS/Linux:

```bash
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Create environment variables

```bash
copy .env.example src\.env
```

If you are not on Windows:

```bash
cp .env.example src/.env
```

### 5. Run database migrations

```bash
cd src
python manage.py migrate
```

### 6. Create an admin account

```bash
python manage.py createsuperuser
```

### 7. Start the development server

```bash
python manage.py runserver
```

The application will be available at `http://127.0.0.1:8000/`.

## Configuration

The project reads configuration from `src/.env`.

### Core settings

```env
DJANGO_SECRET_KEY=change-me
DJANGO_DEBUG=true
DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost
DJANGO_TIME_ZONE=Asia/Tashkent
DJANGO_CSRF_TRUSTED_ORIGINS=
```

### Attendance behavior

```env
ATTENDANCE_DUPLICATE_WINDOW_SECONDS=60
ATTENDANCE_GRACE_PERIOD_MINUTES=5
```

- `ATTENDANCE_DUPLICATE_WINDOW_SECONDS`
  Prevents repeat scans from creating duplicate attendance events.
- `ATTENDANCE_GRACE_PERIOD_MINUTES`
  Applies tolerance when evaluating late arrival and early exit.

### Telegram integration

```env
TELEGRAM_BOT_TOKEN=your-bot-token
TELEGRAM_SCHOOL_NAME=Samo Xalqaro Maktabi
TELEGRAM_API_TIMEOUT_SECONDS=10
TELEGRAM_USE_ASYNC_NOTIFICATIONS=false
TELEGRAM_TASKS_EAGER=false
TELEGRAM_TASK_MAX_WORKERS=4
```

### Hikvision device integration

```env
HIKVISION_ALLOWED_IPS=192.168.1.100,192.168.1.101
HIKVISION_DEVICE_HOST=192.168.1.100
HIKVISION_DEVICE_PORT=80
HIKVISION_DEVICE_PROTOCOL=http
HIKVISION_DEVICE_USERNAME=admin
HIKVISION_DEVICE_PASSWORD=change-me
HIKVISION_DEVICE_AUTH_MODE=digest
HIKVISION_DEVICE_TIMEOUT_SECONDS=10
HIKVISION_ENROLLMENT_TEST_MODE=true
```

Notes:

- Set `HIKVISION_ENROLLMENT_TEST_MODE=true` for local development when you do not want to call a physical device.
- Set `HIKVISION_ALLOWED_IPS` to restrict webhook sources in production.
- `HIKVISION_DEVICE_AUTH_MODE` supports `digest` and `basic`.

### Database configuration

Use SQLite by default, or configure PostgreSQL in either of these forms:

```env
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/face_id
```

or:

```env
POSTGRES_DB=face_id
POSTGRES_USER=postgres
POSTGRES_PASSWORD=postgres
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_CONN_MAX_AGE=60
```

## API

### Authentication

Most REST endpoints require authenticated access through Django session auth or HTTP Basic auth.

The webhook endpoint is intentionally open to device traffic and should be protected through source IP filtering and network-level controls.

### Endpoints

#### Users

- `GET /api/users/`
- `POST /api/users/`
- `GET /api/users/<id>/`
- `PUT /api/users/<id>/`
- `PATCH /api/users/<id>/`

#### Attendance

- `GET /api/attendance/`
- `GET /api/attendance/?date=2026-03-24`
- `GET /api/attendance/?date=2026-03-24&class=10-A`
- `GET /api/attendance/?date=2026-03-24&role=student`
- `GET /api/attendance/?date=2026-03-24&status=late`
- `GET /api/attendance/?late=true`

#### Schedules

- `GET /api/attendance/schedules/`
- `POST /api/attendance/schedules/`
- `GET /api/attendance/schedules/<id>/`
- `PUT /api/attendance/schedules/<id>/`
- `PATCH /api/attendance/schedules/<id>/`
- `DELETE /api/attendance/schedules/<id>/`

#### Hikvision

- `POST /api/hikvision/event/`
- `POST /api/hikvision/mock-event/`

### Sample webhook payload

```json
{
  "eventType": "faceRecognition",
  "employeeNo": "12345",
  "name": "Ali Valiyev",
  "time": "2026-03-24T08:15:30+05:00",
  "deviceIP": "192.168.1.100"
}
```

### Sample cURL requests

Webhook ingestion:

```bash
curl -X POST http://127.0.0.1:8000/api/hikvision/event/ \
  -H "Content-Type: application/json" \
  -d "{\"eventType\":\"faceRecognition\",\"employeeNo\":\"12345\",\"name\":\"Ali Valiyev\",\"time\":\"2026-03-24T08:15:30+05:00\",\"deviceIP\":\"192.168.1.100\"}"
```

Authenticated mock event:

```bash
curl -X POST http://127.0.0.1:8000/api/hikvision/mock-event/ \
  -u admin:password \
  -H "Content-Type: application/json" \
  -d "{\"eventType\":\"faceRecognition\",\"employeeNo\":\"12345\",\"name\":\"Ali Valiyev\",\"time\":\"2026-03-24T17:20:00+05:00\",\"deviceIP\":\"192.168.1.100\"}"
```

## Web Interface

The project includes a staff-facing web UI in addition to the API.

- `/`
  Operations dashboard with daily attendance metrics
- `/users/`
  User directory and enrollment management
- `/schedule/`
  Schedule assignment and maintenance
- `/attendance/`
  Filterable attendance history
- `/admin/`
  Django admin

## Hikvision Enrollment

When a user is created or updated with a face image, the application can push that user to a Hikvision terminal.

Enrollment behavior:

- generates a numeric `face_id` if one is missing
- creates the person record on the device
- uploads the associated face image
- stores sync status on the user model via `is_synced` and `sync_error`

If the device is unavailable, the application keeps the user record and stores the failure reason for later retry.

## Telegram Notifications

Telegram notifications are sent for successful attendance `IN` and `OUT` events.

The implementation supports:

- direct synchronous delivery
- background dispatch through `ThreadPoolExecutor`
- test-message sending from the UI for users with a configured `telegram_chat_id`

Typical use cases:

- parent notification when a student arrives
- staff confirmation when a teacher checks in
- operational verification of bot connectivity

## Database Models

Key models in the system:

- `users.User`
  Custom auth user with role, face ID, class, face image, and Telegram metadata.
- `attendance.Schedule`
  Expected check-in/check-out windows with weekday applicability.
- `attendance.Attendance`
  Daily attendance record with status, lateness, and early-exit metrics.
- `devices.Device`
  Registered device metadata and last-seen state.
- `devices.DeviceLog`
  Raw event audit trail and processing result.

## Project Structure

```text
face_id/
|-- deploy/
|   `-- nginx/
|       `-- face_id.conf
|-- src/
|   |-- attendance/
|   |-- devices/
|   |-- face/
|   |-- templates/
|   |-- users/
|   `-- manage.py
|-- .env.example
|-- gunicorn.conf.py
`-- requirements.txt
```

## Testing

Run the Django test suite from `src/`:

```bash
python manage.py test
```

The existing tests cover core flows such as:

- webhook attendance creation
- duplicate scan handling
- Telegram notification dispatch
- user creation and sync behavior
- schedule-aware attendance processing

## Deployment

### Gunicorn

From `src/`:

```bash
gunicorn face.wsgi:application -c ..\gunicorn.conf.py
```

### Static files

```bash
python manage.py collectstatic
```

### Nginx

An example reverse proxy config is provided at:

- `deploy/nginx/face_id.conf`

### PostgreSQL production checklist

- disable debug mode
- configure `DJANGO_ALLOWED_HOSTS`
- configure PostgreSQL with `DATABASE_URL` or `POSTGRES_*`
- configure `DJANGO_SECRET_KEY`
- set `HIKVISION_ALLOWED_IPS`
- provision persistent media storage if face images must survive redeploys

### Fly.io note

The project is compatible with container-style deployment because configuration is environment-based and stateless except for database/media concerns. To deploy on Fly.io, you would typically add:

- a `Dockerfile` or Fly launch scaffold
- a managed PostgreSQL instance
- persistent volume strategy for uploaded media, or external object storage
- Fly secrets for Django, database, Telegram, and Hikvision settings

## Windows and ESC/POS Printing

This repository does not currently contain Windows printer or ESC/POS service code. If receipt printing is part of your target deployment, the recommended approach is to integrate a separate print service that:

- receives attendance or payment events from Django
- formats receipts or tickets
- sends raw ESC/POS commands to the local Windows printer

Documenting it here prevents overclaiming functionality that is not yet implemented in the codebase.

## Security Notes

- Do not commit real bot tokens, device passwords, or production secrets
- Restrict webhook access by IP and network perimeter
- Use HTTPS in production
- Rotate Hikvision and Telegram credentials regularly
- Prefer PostgreSQL over SQLite in multi-user deployments
- Review uploaded face image handling and retention policies for compliance

## Operational Notes

- The first valid scan of a day is treated as `IN`
- The second valid scan after check-in is treated as `OUT`
- Additional scans after both timestamps exist are logged and ignored
- Unknown `employeeNo` events are retained in `DeviceLog` for investigation
- Device duplicates are suppressed based on timestamp window, not only exact payload matching

## Roadmap

- Fly.io deployment scaffold
- Dedicated background job worker
- ESC/POS print integration
- Multi-device enrollment and per-device configuration
- Reporting exports
- Role-based API tokens for external integrations

## License

Add a project license before public distribution. If this is an internal system, document ownership and deployment policy in your organization repository settings or internal docs.
