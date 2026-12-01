# PixelAi

PixelAi is an event photo discovery platform. **Milestones 1–5 are implemented**:
the React/Vite client, Flask API, PostgreSQL with pgvector, organizer accounts,
event management, local image storage, background thumbnail processing, and
consent-gated face detection, embedding storage, and attendee selfie search.

The attendee experience returns ranked, paginated matching-photo thumbnails.
The full gallery, previews, individual downloads, and ZIP downloads are
Milestone 6.

## Architecture

- `frontend/` is a React single-page app served by Vite during development.
  Axios calls the Flask API through Vite's `/api` proxy.
- `backend/` is a Flask application factory with SQLAlchemy and Flask-Migrate.
  Routes are split into health, authentication, and event modules; database
  models are separate from API handling.
- `database/init.sql` enables pgvector when PostgreSQL initializes a new data
  volume. `docker-compose.yml` runs PostgreSQL 16 with pgvector and Redis; both
  have persistent named volumes.
- Admins use signed, HttpOnly session cookies and CSRF-protected requests.
  Event guest links use random access tokens; only their SHA-256 hashes are
  stored in PostgreSQL.
- Original photos and generated thumbnails live outside the database in
  `backend/storage/`. Celery workers create thumbnails asynchronously using
  Redis as their broker.
- After an organizer records explicit consent, workers use OpenCV's DNN APIs
  with pinned YuNet and SFace ONNX models. Normalized 128-dimensional face
  embeddings, face boxes, and confidence scores are stored in PostgreSQL with
  pgvector; public APIs never return embeddings.
- Attendees explicitly consent before selfie analysis. The selfie and its
  embedding are processed in a temporary request-scoped directory and memory;
  neither is stored. Search is filtered to the event's embeddings, and matched
  thumbnails require a signed, page-scoped token that expires after 15 minutes.

## Requirements

- Windows 10/11 with PowerShell
- Python 3.13 (Python 3.11+ is supported by the selected dependencies)
- Node.js 20.19+ and npm
- Docker Desktop with the Linux container engine running
- Internet access for the one-time download of the pinned face models

## Setup (PowerShell)

Run commands from the project root:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set a local-only password and a random `SECRET_KEY` in `.env`. Use the same
database password in `PIXELAI_DB_PASSWORD` and `DATABASE_URL`; the example URL
uses a password without URL-reserved characters. Do not commit `.env`.

Start PostgreSQL and Redis and wait for their health checks:

```powershell
docker compose up -d database redis
docker compose ps
```

Create and activate a Python environment, then install the backend:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt
```

Download the pinned face-model files and their license notices:

```powershell
python backend\scripts\download_face_models.py
```

The script verifies the models' expected sizes and SHA-256 digests before
installing them under `backend\models\`. The ONNX files are ignored by Git.
See [backend/models/README.md](backend/models/README.md) for model and license
details. If `PIXELAI_FACE_MODEL_DIR` is customized, pass the same directory
using `--directory` to the downloader.

If PowerShell blocks environment activation, either allow it for the current
PowerShell process with
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, or run the
environment's interpreter directly as `.venv\Scripts\python.exe`.

Apply database migrations and start Flask:

```powershell
python -m flask --app backend/run.py db upgrade --directory backend\migrations
python backend\run.py
```

In a second terminal, start the Celery worker. The `solo` pool is suitable for
local development on Windows:

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m celery -A celery_app:celery worker --loglevel=info --pool=solo
```

In a third terminal, start the frontend:

```powershell
Set-Location frontend
npm install
npm run dev
```

Open the Vite URL printed in the terminal (normally
`http://localhost:5173`). Create an organizer account, then create an event.
The event page displays the guest link once; save it before leaving. If the
link is lost, the organizer can generate a replacement, which invalidates the
previous link.

## Milestones 2–5 features

- Organizer registration and login with scrypt password hashes.
- Session authentication, `HttpOnly`/`SameSite=Lax` cookies, and CSRF token
  checks for state-changing API requests.
- Authenticated event creation, editing, listing, activation/deactivation,
  deletion, and private guest-link rotation.
- Guest pages expose event name, date, and description without exposing
  organizer identifiers or stored token hashes.
- Bulk uploads accept JPEG, PNG, and WebP files in batches of up to 20, with a
  10 MB per-image limit. Image formats are verified from file contents.
- Uploaded originals are stored locally, and Celery workers generate 640 px
  thumbnails. Photos have queued, processing, processed, and failed states;
  admins can monitor progress, retry failures, and delete photos.
- Event galleries are paginated; thumbnails and photo-management APIs require
  the owning admin's session. Deleting an event removes its stored files too.
- Face processing is off by default. An organizer must attest to having
  permission from people shown in the event photos before face processing is
  enabled. Disabling it deletes all event embeddings; photo deletion and event
  deletion cascade to their embeddings.
- Celery detects every face in each image, aligns faces, normalizes SFace
  embeddings, and persists each face's vector, bounding box, confidence, and
  index. Photos with no detected faces are marked processed with zero faces.
- Face-processing states and errors are visible only to the event's organizer.
  Embeddings are never included in API responses. The configured detection
  confidence is `PIXELAI_FACE_DETECTION_CONFIDENCE` (default `0.9`).
- pgvector stores 128-dimensional vectors and an HNSW cosine index is created
  for similarity search.
- Public event guests can submit one selfie after explicitly consenting to
  one-time facial analysis. Uploads are content-validated and size-limited;
  selfies and their transient embeddings are not retained.
- Selfie search requires an active event with organizer face-processing
  consent. It rejects images with zero or multiple faces, searches only that
  event's processed embeddings, ranks distinct photos by their best face
  similarity, and supports pagination.
- Search results include a similarity score and thumbnail. Thumbnail access is
  restricted to the returned page using a signed token that expires after 15
  minutes; embeddings and filesystem paths are never exposed.
- Tune the cosine-similarity cutoff with `PIXELAI_FACE_MATCH_THRESHOLD` in
  `.env` (default `0.363`). This is OpenCV's published SFace LFW reference
  threshold ([OpenCV DNN face tutorial](https://docs.opencv.org/4.x/d0/dd4/tutorial_dnn_face.html)),
  not a threshold calibrated for PixelAi events; evaluate it on representative,
  consented event photos before deployment. Restart Flask after changing it.

### Face model licensing and runtime

InsightFace's library code is MIT-licensed, but its official model zoo states
that its pretrained models are for non-commercial research only. PixelAi
therefore uses OpenCV Zoo's YuNet detector (MIT) and SFace recognizer (Apache
2.0), pinned in the downloader to revision
`48b10fa505aeb51fbd127fc60a5c660040e823b7`; both model cards say all files in
their directories use those licenses. The SHA-256 values are verified during
download, and the matching license files are stored beside the assets.

OpenCV's DNN API loads the ONNX models directly, so a separate ONNX Runtime
package is not needed for this implementation. Model licenses do not establish
legal consent to process biometric data; obtain consent and review applicable
privacy law before deployment. Model accuracy and the matching threshold
require validation on representative, consented event photos.

## API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Check API, PostgreSQL, pgvector, and Redis |
| `GET` | `/api/auth/csrf` | Start a session and receive a CSRF token |
| `POST` | `/api/auth/register` | Register an organizer |
| `POST` | `/api/auth/login` | Sign in |
| `POST` | `/api/auth/logout` | Sign out |
| `GET` | `/api/auth/me` | Get the current organizer |
| `GET` | `/api/events` | List the signed-in organizer's events and counts |
| `POST` | `/api/events` | Create an event |
| `GET` | `/api/events/<id>` | Get an owned event |
| `PUT` | `/api/events/<id>` | Edit event details or guest access |
| `DELETE` | `/api/events/<id>` | Delete an owned event |
| `POST` | `/api/events/<id>/access-link` | Rotate its private guest link |
| `POST` | `/api/events/<id>/face-processing-consent` | Enable or disable face processing (`{"consent": true/false}`); disabling deletes event embeddings |
| `GET` | `/api/public/events/<token>` | Get active public event details |
| `POST` | `/api/public/events/<token>/search` | Search with multipart `selfie`, `consent=true`, and optional `page`/`per_page` |
| `GET` | `/api/public/search-results/<result-token>/photos/<id>/thumbnail` | Fetch a page-scoped result thumbnail (token expires after 15 minutes) |
| `POST` | `/api/events/<id>/photos` | Upload a batch (`photos` multipart fields) |
| `GET` | `/api/events/<id>/photos?page=1&per_page=24` | List a page of event photos |
| `GET` | `/api/events/<id>/processing-status` | Get event photo processing counts |
| `GET` | `/api/photos/<id>/thumbnail` | Get an owner-authorized thumbnail |
| `POST` | `/api/photos/<id>/retry` | Requeue a failed photo |
| `DELETE` | `/api/photos/<id>` | Delete a photo and its stored files |

State-changing requests require the session's `X-CSRF-Token`. The frontend
client obtains and sends this token automatically.

## Database migrations

Migrations create the `admins`, `events`, `photos`, and `face_embeddings`
tables and their indexes. The face migration adds nullable event-consent
metadata and defaulted photo face statuses, preserving existing photos without
silently processing them. After pulling schema changes, apply them without
deleting existing data:

```powershell
python -m flask --app backend/run.py db upgrade --directory backend\migrations
```

Do not use `docker compose down -v` to apply migrations; it deletes the local
database volume. To stop PostgreSQL and Redis while preserving data:

```powershell
docker compose down
```

## Tests and checks

Run backend tests:

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
Set-Location ..
```

Run frontend checks:

```powershell
Set-Location frontend
npm run lint
npm run build
npm audit
Set-Location ..
```

Health check:

```powershell
Invoke-RestMethod http://127.0.0.1:5000/api/health
```

A ready response has HTTP 200 and reports `api: ok`, `database: connected`,
`pgvector: ready`, and `redis: connected`.

The health check confirms the Redis broker is reachable; the Celery worker is a
separate process and must also be running for queued photos to finish.

## Production and privacy notes

- Configure a strong, unique `SECRET_KEY` outside source control.
- Serve over HTTPS and set `COOKIE_SECURE=true`.
- Set `CORS_ORIGINS` to the exact trusted frontend origin(s).
- Keep the API and frontend on the same site so `SameSite=Lax` cookies work.
- Use a process pool suitable for the deployment platform; the Windows
  development worker uses `--pool=solo`.
- Use a managed PostgreSQL deployment with backups before production use.
- Protect PostgreSQL storage and backups with encryption at rest and restrict
  database access: face embeddings are sensitive biometric data.
- Do not enable face processing until the organizer has obtained explicit
  permission from people depicted in the event photos. Disabling face
  processing removes stored event embeddings.
- Attendees must explicitly consent before every selfie search. Selfies and
  query embeddings are transient; use HTTPS and protect temporary storage in
  production.
- `PIXELAI_FACE_MATCH_THRESHOLD` defaults to the OpenCV SFace LFW reference
  value (`0.363`), while OpenCV reports different thresholds across evaluation
  datasets. Calibrate precision and recall with consented, representative event
  photos before relying on matches in real events.
- The full gallery, individual and ZIP downloads, and attendee deletion
  requests remain future work; address privacy deletion requests through an
  operational process before real-world use.
