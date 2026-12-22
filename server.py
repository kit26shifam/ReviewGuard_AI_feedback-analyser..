"""HTTP REST API and static frontend server for ReviewGuard AI."""

from __future__ import annotations

import json
import mimetypes
import re
from email.parser import BytesParser
from email.policy import default as email_default
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .analyzer.service import (
    export_findings_csv,
    export_reviews_csv,
    get_dashboard_payload,
    run_project_analysis,
)
from .config import Settings, get_settings
from .csv_importer import parse_reviews_payload
from .database import Database
from .models import User
from .sample_data import SAMPLE_PROJECT_DEFAULTS, materialize_sample_reviews

SESSION_COOKIE_NAME = "rg_session"
SESSION_MAX_AGE = 72 * 3600

STATIC_DIR = Path(__file__).resolve().parent / "static"

SAMPLE_CSV_TEMPLATE = """review_text,rating,date,source,product_brand,reviewer_id
"Fast setup and intuitive routing rules. Cut our first response time by 40%.",5,2026-11-10,G2,PulseDesk,rev_alex_12
"Pricing increased sharply at renewal and ticket search feels sluggish.",2,2026-11-14,Trustpilot,TicketFlow,rev_sara_89
"Great automation macros, though I wish there was two-way Jira sync.",4,2026-11-18,Capterra,PulseDesk,rev_mike_31
"""


class ReviewGuardApp:
    """Application container binding settings and SQLite database."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.db = Database(self.settings.db_path)


def _extract_multipart_file(content_type: str, body: bytes) -> tuple[str, str]:
    """Parse multipart/form-data upload using stdlib email parser."""
    raw = (
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
        + body
    )
    msg = BytesParser(policy=email_default).parsebytes(raw)
    if not msg.is_multipart():
        raise ValueError("Invalid multipart/form-data payload.")
    for part in msg.iter_parts():
        filename = part.get_filename()
        name = part.get_param("name", header="content-disposition")
        if filename or name in ("file", "csv", "content"):
            payload = part.get_payload(decode=True) or b""
            return (filename or "upload.csv", payload.decode("utf-8", errors="replace"))
    raise ValueError("No uploaded file field found in multipart payload.")


def _clean_filename(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "_", value).strip("_") or "export"


class RequestHandler(BaseHTTPRequestHandler):
    server: "ReviewGuardHTTPServer"

    def log_message(self, format: str, *args: Any) -> None:
        # Keep console output clean and structured
        return

    @property
    def app(self) -> ReviewGuardApp:
        return self.server.app

    def _send_json(
        self,
        status: int,
        payload: Any,
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _extract_session_token(self) -> str | None:
        auth_hdr = self.headers.get("Authorization", "")
        if auth_hdr.lower().startswith("bearer "):
            tok = auth_hdr[7:].strip()
            if tok:
                return tok
        cookie_hdr = self.headers.get("Cookie", "")
        if cookie_hdr:
            cookie = SimpleCookie()
            try:
                cookie.load(cookie_hdr)
                if SESSION_COOKIE_NAME in cookie:
                    return cookie[SESSION_COOKIE_NAME].value
            except Exception:
                return None
        return None

    def _current_user(self) -> User | None:
        token = self._extract_session_token()
        if not token:
            return None
        return self.app.db.get_user_by_session_token(token)

    def _require_user(self) -> User | None:
        user = self._current_user()
        if not user:
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {"error": "Authentication required. Please sign in to access your workspace."},
            )
            return None
        return user

    @staticmethod
    def _session_cookie_header(token: str, max_age: int = SESSION_MAX_AGE) -> tuple[str, str]:
        return (
            "Set-Cookie",
            f"{SESSION_COOKIE_NAME}={token}; HttpOnly; Path=/; SameSite=Lax; Max-Age={max_age}",
        )

    def _send_text(
        self,
        status: int,
        text: str,
        content_type: str = "text/plain; charset=utf-8",
        headers: dict[str, str] | None = None,
    ) -> None:
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if headers:
            for k, v in headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> bytes:
        length_hdr = self.headers.get("Content-Length", "0")
        try:
            length = int(length_hdr)
        except ValueError as exc:
            raise ValueError("Invalid Content-Length header.") from exc
        if length < 0:
            raise ValueError("Invalid Content-Length.")
        if length > self.app.settings.max_upload_bytes:
            raise ValueError(
                f"Payload exceeds maximum allowed upload size of "
                f"{self.app.settings.max_upload_bytes // (1024 * 1024)} MB."
            )
        return self.rfile.read(length) if length > 0 else b""

    def _read_json_body(self) -> dict[str, Any]:
        raw = self._read_body()
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON body: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("JSON request body must be an object.")
        return data

    def _serve_static(self, rel_path: str) -> None:
        clean = rel_path.lstrip("/") or "index.html"
        if clean == "report":
            clean = "index.html"
        target = (STATIC_DIR / clean).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Resource not found."})
            return
        mime, _ = mimetypes.guess_type(str(target))
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        qs = parse_qs(parsed.query)

        try:
            if path == "/api/health":
                mode, provider_name = self.app.settings.active_ai_mode
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "mode": mode,
                        "provider_name": provider_name,
                        "version": "1.0.0",
                    },
                )
                return

            if path == "/api/sample-csv":
                self._send_text(
                    HTTPStatus.OK,
                    SAMPLE_CSV_TEMPLATE,
                    content_type="text/csv; charset=utf-8",
                    headers={
                        "Content-Disposition": 'attachment; filename="reviewguard_sample_template.csv"'
                    },
                )
                return

            if path == "/api/auth/me":
                user = self._current_user()
                if not user:
                    self._send_json(
                        HTTPStatus.UNAUTHORIZED,
                        {"authenticated": False, "error": "Not signed in."},
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {"authenticated": True, "user": user.to_dict()},
                )
                return

            if path == "/api/projects":
                user = self._require_user()
                if not user:
                    return
                projects = self.app.db.list_projects(user_id=user.id)
                enriched = []
                for p in projects:
                    d = p.to_dict()
                    reviews = self.app.db.list_reviews(p.id)
                    flags = self.app.db.list_suspicion_flags(p.id)
                    d["review_count"] = len(reviews)
                    d["flagged_count"] = len(flags)
                    enriched.append(d)
                self._send_json(HTTPStatus.OK, {"projects": enriched})
                return

            m_dash = re.fullmatch(r"/api/projects/([^/]+)/dashboard", path)
            if m_dash:
                user = self._require_user()
                if not user:
                    return
                project_id = m_dash.group(1)
                if not self.app.db.get_project(project_id, user_id=user.id):
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Project not found."})
                    return
                rating_raw = _q_first(qs, "rating")
                rating_val = int(rating_raw) if rating_raw and rating_raw.isdigit() else None
                payload = get_dashboard_payload(
                    self.app.db,
                    project_id,
                    date_from=_q_first(qs, "date_from"),
                    date_to=_q_first(qs, "date_to"),
                    brand=_q_first(qs, "brand"),
                    rating=rating_val,
                    topic=_q_first(qs, "topic"),
                    sentiment=_q_first(qs, "sentiment"),
                    search=_q_first(qs, "search"),
                    flag_status=_q_first(qs, "flag_status"),
                )
                self._send_json(HTTPStatus.OK, payload)
                return

            m_export = re.fullmatch(r"/api/projects/([^/]+)/export", path)
            if m_export:
                user = self._require_user()
                if not user:
                    return
                project_id = m_export.group(1)
                if not self.app.db.get_project(project_id, user_id=user.id):
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Project not found."})
                    return
                export_type = (_q_first(qs, "type") or "reviews").lower()
                rating_raw = _q_first(qs, "rating")
                rating_val = int(rating_raw) if rating_raw and rating_raw.isdigit() else None
                payload = get_dashboard_payload(
                    self.app.db,
                    project_id,
                    date_from=_q_first(qs, "date_from"),
                    date_to=_q_first(qs, "date_to"),
                    brand=_q_first(qs, "brand"),
                    rating=rating_val,
                    topic=_q_first(qs, "topic"),
                    sentiment=_q_first(qs, "sentiment"),
                    search=_q_first(qs, "search"),
                    flag_status=_q_first(qs, "flag_status"),
                )
                proj_slug = _clean_filename(payload["project"]["name"].lower().replace(" ", "_"))
                if export_type == "findings":
                    csv_text = export_findings_csv(payload)
                    filename = f"{proj_slug}_findings.csv"
                else:
                    csv_text = export_reviews_csv(payload)
                    filename = f"{proj_slug}_reviews.csv"
                self._send_text(
                    HTTPStatus.OK,
                    csv_text,
                    content_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'},
                )
                return

            m_share = re.fullmatch(r"/api/share/([^/]+)", path)
            if m_share:
                token = m_share.group(1)
                project = self.app.db.get_project_by_share_token(token)
                if not project:
                    self._send_json(
                        HTTPStatus.NOT_FOUND,
                        {"error": "Shared report link is invalid or no longer exists."},
                    )
                    return
                payload = get_dashboard_payload(
                    self.app.db,
                    project.id,
                    date_from=_q_first(qs, "date_from"),
                    date_to=_q_first(qs, "date_to"),
                )
                payload["is_shared_view"] = True
                payload["shared_date_range"] = {
                    "date_from": _q_first(qs, "date_from"),
                    "date_to": _q_first(qs, "date_to"),
                }
                self._send_json(HTTPStatus.OK, payload)
                return

            if path.startswith("/api/"):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "API endpoint not found."})
                return

            self._serve_static(path)
        except ValueError as exc:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"Server error: {exc}"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        try:
            if path == "/api/auth/register":
                body = self._read_json_body()
                user = self.app.db.create_user(
                    full_name=str(body.get("full_name") or ""),
                    email=str(body.get("email") or ""),
                    password=str(body.get("password") or ""),
                    company=str(body.get("company") or ""),
                    role=str(body.get("role") or "Analyst"),
                )
                token = self.app.db.create_session(user.id)
                self._send_json(
                    HTTPStatus.CREATED,
                    {"authenticated": True, "user": user.to_dict()},
                    extra_headers=[self._session_cookie_header(token)],
                )
                return

            if path == "/api/auth/login":
                body = self._read_json_body()
                email = str(body.get("email") or "")
                password = str(body.get("password") or "")
                user = self.app.db.authenticate_user(email, password)
                if not user:
                    self._send_json(
                        HTTPStatus.UNAUTHORIZED,
                        {"error": "Invalid email or password."},
                    )
                    return
                token = self.app.db.create_session(user.id)
                self._send_json(
                    HTTPStatus.OK,
                    {"authenticated": True, "user": user.to_dict()},
                    extra_headers=[self._session_cookie_header(token)],
                )
                return

            if path == "/api/auth/demo-login":
                user = self.app.db.ensure_demo_user()
                token = self.app.db.create_session(user.id)
                self._send_json(
                    HTTPStatus.OK,
                    {"authenticated": True, "user": user.to_dict()},
                    extra_headers=[self._session_cookie_header(token)],
                )
                return

            if path == "/api/auth/logout":
                token = self._extract_session_token()
                if token:
                    self.app.db.delete_session(token)
                self._send_json(
                    HTTPStatus.OK,
                    {"authenticated": False},
                    extra_headers=[self._session_cookie_header("", max_age=0)],
                )
                return

            if path == "/api/projects":
                user = self._require_user()
                if not user:
                    return
                body = self._read_json_body()
                name = str(body.get("name") or "").strip()
                brand_name = str(body.get("brand_name") or "").strip()
                category = str(body.get("category") or "General").strip()
                raw_comp = body.get("competitors") or []
                if isinstance(raw_comp, str):
                    competitors = [c.strip() for c in raw_comp.split(",") if c.strip()]
                elif isinstance(raw_comp, list):
                    competitors = [str(c).strip() for c in raw_comp if str(c).strip()]
                else:
                    competitors = []

                if not name or not brand_name:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "Both 'name' and 'brand_name' are required."},
                    )
                    return

                project = self.app.db.create_project(
                    name, brand_name, category, competitors, user_id=user.id
                )
                if body.get("load_sample"):
                    samples = materialize_sample_reviews(project.brand_name, project.competitors)
                    self.app.db.insert_reviews(
                        project.id,
                        samples,
                        default_brand=project.brand_name,
                        is_sample=True,
                    )
                    run_project_analysis(self.app.db, self.app.settings, project.id)
                else:
                    run_project_analysis(self.app.db, self.app.settings, project.id)

                payload = get_dashboard_payload(self.app.db, project.id)
                self._send_json(HTTPStatus.CREATED, payload)
                return

            if path == "/api/projects/sample-quickstart":
                user = self._require_user()
                if not user:
                    return
                project = self.app.db.create_project(
                    SAMPLE_PROJECT_DEFAULTS["name"],
                    SAMPLE_PROJECT_DEFAULTS["brand_name"],
                    SAMPLE_PROJECT_DEFAULTS["category"],
                    list(SAMPLE_PROJECT_DEFAULTS["competitors"]),
                    user_id=user.id,
                )
                samples = materialize_sample_reviews(project.brand_name, project.competitors)
                self.app.db.insert_reviews(
                    project.id,
                    samples,
                    default_brand=project.brand_name,
                    is_sample=True,
                )
                run_project_analysis(self.app.db, self.app.settings, project.id)
                payload = get_dashboard_payload(self.app.db, project.id)
                self._send_json(HTTPStatus.CREATED, payload)
                return

            m_sample = re.fullmatch(r"/api/projects/([^/]+)/sample", path)
            if m_sample:
                user = self._require_user()
                if not user:
                    return
                project_id = m_sample.group(1)
                project = self.app.db.get_project(project_id, user_id=user.id)
                if not project:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Project not found."})
                    return
                body = self._read_json_body()
                if body.get("replace", True):
                    self.app.db.clear_project_reviews(project_id, sample_only=True)
                samples = materialize_sample_reviews(project.brand_name, project.competitors)
                inserted = self.app.db.insert_reviews(
                    project_id,
                    samples,
                    default_brand=project.brand_name,
                    is_sample=True,
                )
                run_project_analysis(self.app.db, self.app.settings, project_id)
                payload = get_dashboard_payload(self.app.db, project_id)
                payload["imported_count"] = len(inserted)
                self._send_json(HTTPStatus.OK, payload)
                return

            m_validate = re.fullmatch(r"/api/projects/([^/]+)/validate-import", path)
            if m_validate:
                user = self._require_user()
                if not user:
                    return
                project_id = m_validate.group(1)
                project = self.app.db.get_project(project_id, user_id=user.id)
                if not project:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Project not found."})
                    return
                content, default_source = self._extract_import_content()
                validation = parse_reviews_payload(
                    content,
                    default_brand=project.brand_name,
                    default_source=default_source,
                )
                self._send_json(HTTPStatus.OK, validation.to_dict())
                return

            m_import = re.fullmatch(r"/api/projects/([^/]+)/import", path)
            if m_import:
                user = self._require_user()
                if not user:
                    return
                project_id = m_import.group(1)
                project = self.app.db.get_project(project_id, user_id=user.id)
                if not project:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Project not found."})
                    return
                content, default_source = self._extract_import_content()
                validation = parse_reviews_payload(
                    content,
                    default_brand=project.brand_name,
                    default_source=default_source,
                )
                if not validation.is_valid:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {
                            "error": "Import validation failed. Review the missing columns or row errors below.",
                            "validation": validation.to_dict(),
                        },
                    )
                    return

                inserted = self.app.db.insert_reviews(
                    project_id,
                    validation.valid_reviews,
                    default_brand=project.brand_name,
                    is_sample=False,
                )
                run_project_analysis(self.app.db, self.app.settings, project_id)
                payload = get_dashboard_payload(self.app.db, project_id)
                payload["validation"] = validation.to_dict()
                payload["imported_count"] = len(inserted)
                self._send_json(HTTPStatus.OK, payload)
                return

            m_analyze = re.fullmatch(r"/api/projects/([^/]+)/analyze", path)
            if m_analyze:
                user = self._require_user()
                if not user:
                    return
                project_id = m_analyze.group(1)
                project = self.app.db.get_project(project_id, user_id=user.id)
                if not project:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Project not found."})
                    return
                run_project_analysis(self.app.db, self.app.settings, project_id)
                payload = get_dashboard_payload(self.app.db, project_id)
                self._send_json(HTTPStatus.OK, payload)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "API endpoint not found."})
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"Server error: {exc}"})

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        try:
            m_proj = re.fullmatch(r"/api/projects/([^/]+)", path)
            if m_proj:
                user = self._require_user()
                if not user:
                    return
                project_id = m_proj.group(1)
                body = self._read_json_body()
                raw_comp = body.get("competitors")
                competitors = None
                if isinstance(raw_comp, str):
                    competitors = [c.strip() for c in raw_comp.split(",") if c.strip()]
                elif isinstance(raw_comp, list):
                    competitors = [str(c).strip() for c in raw_comp if str(c).strip()]

                updated = self.app.db.update_project(
                    project_id,
                    user_id=user.id,
                    name=body.get("name"),
                    brand_name=body.get("brand_name"),
                    category=body.get("category"),
                    competitors=competitors,
                )
                if not updated:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Project not found."})
                    return
                run_project_analysis(self.app.db, self.app.settings, project_id)
                payload = get_dashboard_payload(self.app.db, project_id)
                self._send_json(HTTPStatus.OK, payload)
                return

            m_flag = re.fullmatch(r"/api/projects/([^/]+)/flags/([^/]+)", path)
            if m_flag:
                user = self._require_user()
                if not user:
                    return
                project_id, flag_id = m_flag.group(1), m_flag.group(2)
                if not self.app.db.get_project(project_id, user_id=user.id):
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Project not found."})
                    return
                body = self._read_json_body()
                status = str(body.get("status") or "").strip()
                triage_note = body.get("triage_note")
                if not status:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST, {"error": "Field 'status' is required."}
                    )
                    return
                updated_flag = self.app.db.update_flag_status(
                    project_id,
                    flag_id,
                    status,
                    triage_note=str(triage_note) if triage_note is not None else None,
                )
                if not updated_flag:
                    self._send_json(
                        HTTPStatus.NOT_FOUND,
                        {"error": "Flag not found in this project."},
                    )
                    return
                self._send_json(HTTPStatus.OK, {"flag": updated_flag.to_dict()})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "API endpoint not found."})
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"Server error: {exc}"})

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        m_proj = re.fullmatch(r"/api/projects/([^/]+)", path)
        if m_proj:
            user = self._require_user()
            if not user:
                return
            project_id = m_proj.group(1)
            deleted = self.app.db.delete_project(project_id, user_id=user.id)
            if not deleted:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Project not found."})
                return
            self._send_json(HTTPStatus.OK, {"deleted": True, "project_id": project_id})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "API endpoint not found."})

    def _extract_import_content(self) -> tuple[str, str]:
        ctype = self.headers.get("Content-Type", "")
        raw_body = self._read_body()
        if "multipart/form-data" in ctype:
            _filename, text = _extract_multipart_file(ctype, raw_body)
            return (text, "CSV Upload")
        data = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        if not isinstance(data, dict):
            raise ValueError("Expected JSON object with 'content'.")
        content = str(data.get("content") or "")
        default_source = str(data.get("default_source") or "Direct Paste").strip()
        return (content, default_source)


class ReviewGuardHTTPServer(ThreadingHTTPServer):
    def __init__(self, server_address: tuple[str, int], app: ReviewGuardApp) -> None:
        self.app = app
        super().__init__(server_address, RequestHandler)


def create_server(settings: Settings | None = None) -> ReviewGuardHTTPServer:
    app = ReviewGuardApp(settings=settings)
    return ReviewGuardHTTPServer((app.settings.host, app.settings.port), app)


def run_server(settings: Settings | None = None) -> None:
    srv = create_server(settings=settings)
    host, port = srv.server_address
    mode, provider = srv.app.settings.active_ai_mode
    print(f"ReviewGuard AI running at http://{host}:{port} [{mode}: {provider}]", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


def _q_first(qs: dict[str, list[str]], key: str) -> str | None:
    vals = qs.get(key)
    if not vals:
        return None
    val = vals[0].strip()
    return val if val else None
