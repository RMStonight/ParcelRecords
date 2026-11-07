import os
from django.conf import settings
from django.db import connection
from django.http import JsonResponse


def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1 FROM django_migrations LIMIT 1')
            cursor.fetchone()
        if not os.access(settings.DATA_DIR, os.W_OK) or not os.access(settings.MEDIA_ROOT, os.W_OK):
            raise OSError('storage not writable')
        return JsonResponse({'status': 'ok'})
    except Exception:
        return JsonResponse({'status': 'unavailable'}, status=503)
