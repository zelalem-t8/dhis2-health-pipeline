"""Superset settings for the local portfolio stack. Secrets come from the environment."""
import os

SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]
SQLALCHEMY_DATABASE_URI = "sqlite:////app/superset_home/superset.db"
WTF_CSRF_ENABLED = True
FEATURE_FLAGS = {"DASHBOARD_RBAC": False}
# Show the dashboard without the "explore" chrome when shared.
SUPERSET_WEBSERVER_TIMEOUT = 120
