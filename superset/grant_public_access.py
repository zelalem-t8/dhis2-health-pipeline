import sys

from superset.app import create_app

READ_ONLY = {
    "can_read": None,
    "can_get": None,
    "can_dashboard": {"Superset"},
    "can_dashboard_permalink": {"Superset"},
    "can_explore_json": {"Superset"},
    "can_slice": {"Superset"},
    "can_csv": {"Superset"},
    "can_log": {"Superset"},
    "can_language_pack": {"Superset"},
    "can_query": {"Api"},
    "can_query_form_data": {"Api"},
    "can_time_range": {"Api"},
    "can_drill": {"Dashboard"},
    "can_view_chart_as_table": {"Dashboard"},
    "can_get_drill_info": {"Dataset"},
    "can_write": {"DashboardFilterStateRestApi", "DashboardPermalinkRestApi", "ExploreFormDataRestApi"},
}


HIDDEN_VIEWS = {"Database", "CurrentUserRestApi", "AvailableDomains", "SavedQuery", "Query"}


def _is_read_only(permission: str, view: str) -> bool:
    """True if a Gamma permission is safe for anonymous viewers."""
    if permission not in READ_ONLY or view in HIDDEN_VIEWS:
        return False
    views = READ_ONLY[permission]
    return views is None or view in views


def grant(schema: str = "marts") -> int:
    """Make the Public role read-only: view dashboards and charts on datasets in `schema`, nothing else."""
    app = create_app()
    with app.app_context():
        from superset.connectors.sqla.models import SqlaTable

        from superset import db, security_manager

        public = security_manager.find_role(app.config.get("AUTH_ROLE_PUBLIC", "Public"))
        gamma = security_manager.find_role("Gamma")
        if public is None or gamma is None:
            print("Public or Gamma role missing; run `superset init` first")
            return 1

        permissions = [pv for pv in gamma.permissions if _is_read_only(pv.permission.name, pv.view_menu.name)]
        datasets = 0
        for table in db.session.query(SqlaTable).filter_by(schema=schema):
            pv = security_manager.find_permission_view_menu("datasource_access", table.perm)
            if pv is None:
                security_manager.add_permission_view_menu("datasource_access", table.perm)
                pv = security_manager.find_permission_view_menu("datasource_access", table.perm)
            permissions.append(pv)
            datasets += 1

        public.permissions = permissions
        db.session.commit()
        print(f"Public role set to read-only: {len(permissions) - datasets} view permissions, {datasets} datasets")
        return 0


if __name__ == "__main__":
    sys.exit(grant(*sys.argv[1:]))
