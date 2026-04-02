"""Project-level utility views."""

from __future__ import annotations

from django.core.cache import cache
from django.db import connections
from django.http import JsonResponse
from django.views import View


class HealthcheckView(View):
    """Simple health endpoint for Docker and reverse proxy checks."""

    http_method_names = ["get"]

    def get(self, request, *args, **kwargs):
        database_ok = True
        cache_ok = True
        details: dict[str, str] = {}

        try:
            with connections["default"].cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except Exception as exc:  # pragma: no cover
            database_ok = False
            details["database"] = str(exc)

        try:
            cache.set("healthcheck", "ok", 5)
            cache.get("healthcheck")
        except Exception as exc:  # pragma: no cover
            cache_ok = False
            details["cache"] = str(exc)

        status = 200 if database_ok and cache_ok else 503
        payload = {
            "status": "ok" if status == 200 else "degraded",
            "database": "ok" if database_ok else "error",
            "cache": "ok" if cache_ok else "error",
        }
        if details:
            payload["details"] = details
        return JsonResponse(payload, status=status)
