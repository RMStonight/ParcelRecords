import hashlib
import threading
import time
from collections import OrderedDict

from django.conf import settings
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect
from django.urls import resolve, Resolver404


class RequestSizeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        length = request.META.get('CONTENT_LENGTH', '')
        try:
            length = int(length or '0')
        except ValueError:
            return HttpResponseBadRequest('请求大小无效。')
        if length < 0:
            return HttpResponseBadRequest('请求大小无效。')
        if length > settings.MAX_REQUEST_BYTES:
            return HttpResponse('照片总大小超过限制，请缩小后重试。', status=413, content_type='text/plain; charset=utf-8')
        return self.get_response(request)


class ForcePasswordChangeMiddleware:
    allowed = {'login', 'logout', 'password_change', 'health'}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            name = resolve(request.path_info).url_name
        except Resolver404:
            name = None
        if request.user.is_authenticated and request.user.must_change_password and name not in self.allowed:
            return redirect('password_change')
        return self.get_response(request)


class LoginThrottleMiddleware:
    """Single-worker limiter; memory and clock reset when the process restarts."""
    lock = threading.Lock()
    failures = OrderedDict()
    window = 900

    def __init__(self, get_response):
        self.get_response = get_response

    @classmethod
    def clear(cls):
        with cls.lock:
            cls.failures.clear()

    def __call__(self, request):
        # LoginView redirects pre-authenticated sessions without authenticating.
        # Such a request must never clear another account's failure bucket.
        if request.path_info != '/login/' or request.method != 'POST' or request.user.is_authenticated:
            return self.get_response(request)
        username = request.POST.get('username', '').strip().casefold()[:150]
        remote = request.META.get('REMOTE_ADDR', '')
        keys = [
            ('account:' + hashlib.sha256(username.encode()).hexdigest(), 10),
            ('ip:' + hashlib.sha256(remote.encode()).hexdigest(), 100),
        ]
        now = time.monotonic()
        with self.lock:
            for key, maximum in keys:
                values = [t for t in self.failures.get(key, []) if now - t < self.window]
                self.failures[key] = values
                self.failures.move_to_end(key)
                if len(values) >= maximum:
                    response = HttpResponse('登录尝试过多，请在15分钟后重试。', status=429, content_type='text/plain; charset=utf-8')
                    response['Retry-After'] = str(max(1, int(self.window - (now - values[0]))))
                    return response
            # Reserve this attempt before password hashing to bound concurrent attempts.
            for key, _ in keys:
                self.failures[key].append(now)
            while len(self.failures) > 20000:
                self.failures.popitem(last=False)
        response = self.get_response(request)
        if request.user.is_authenticated:
            with self.lock:
                self.failures.pop(keys[0][0], None)
                values = self.failures.get(keys[1][0], [])
                if now in values:
                    values.remove(now)
        return response


class ResponsePolicyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not request.path_info.startswith('/static/'):
            response['Cache-Control'] = 'no-store, private'
        response['Content-Security-Policy'] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' blob: data:; object-src 'none'; base-uri 'self'; "
            "frame-ancestors 'none'; form-action 'self'"
        )
        return response
