import os


def _flag(name: str) -> bool:
    """Read a true/false environment variable."""
    return os.getenv(name, "false").strip().lower() in {"1", "true", "yes"}


SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]
SQLALCHEMY_DATABASE_URI = "sqlite:////app/superset_home/superset.db"
WTF_CSRF_ENABLED = True
FEATURE_FLAGS = {"DASHBOARD_RBAC": False}
SUPERSET_WEBSERVER_TIMEOUT = 120

if _flag("SUPERSET_BEHIND_HTTPS_PROXY"):
    ENABLE_PROXY_FIX = True
    PREFERRED_URL_SCHEME = "https"
    SESSION_COOKIE_SECURE = True
