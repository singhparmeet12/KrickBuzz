from django.http import JsonResponse


def health_check(_request):
    """Lightweight liveness probe matching GET /api/health contract."""
    return JsonResponse({"status": "ok"}, status=200)
