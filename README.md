# Datacom Kudos (Spec-Driven Development)

Implementation of `SPECIFICATION.md` — an internal employee recognition feature with content moderation.

## Run locally
```bash
python3 server.py            # http://127.0.0.1:8080
python3 -m unittest discover -s tests
```
Demo accounts: `alice@datacom.example / password123`, `bob@datacom.example / password123`, `admin@datacom.example / admin12345`.

## Structure
- `SPECIFICATION.md` — approved functional requirements, technical design and implementation plan
- `schema.sql` — SQLite schema with moderation columns and indexes
- `server.py` — HTTP API, authentication, validation, rate limiting and moderation
- `public/` — responsive frontend (HTML/CSS/JS, `textContent` only)
- `tests/` — unit tests
