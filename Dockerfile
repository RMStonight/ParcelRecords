FROM python:3.12-slim@sha256:4840d514c583a4d3d8cad3940e68dee6f0f6f3635c12fcd0a3d74c21a5b93a54 AS python-base

# Debian's bundled 3.46.1 lacks the upstream WAL-reset fix. Build the
# hash-pinned upstream library separately; no compiler enters the final image.
FROM python-base AS sqlite-build
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/*
COPY scripts/build_sqlite.py /tmp/build_sqlite.py
RUN python /tmp/build_sqlite.py

FROM python-base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    APP_DATA_DIR=/data APP_PHOTO_DIR=/photos APP_BACKUP_DIR=/backups \
    APP_STATIC_ROOT=/tmp/parcel-static
WORKDIR /opt/parcel/app
COPY requirements.txt /opt/runtime/requirements.txt
RUN pip install --no-cache-dir --only-binary=:all: -r /opt/runtime/requirements.txt \
    && groupadd --gid 10001 parcel \
    && useradd --uid 10001 --gid parcel --no-create-home parcel
COPY --from=sqlite-build /opt/sqlite/libsqlite3.so.0 /usr/local/lib/libsqlite3.so.0
ENV LD_LIBRARY_PATH=/usr/local/lib
RUN ldconfig && python -c "import sqlite3; assert sqlite3.sqlite_version == '3.54.1', sqlite3.sqlite_version"
# Application code and scripts are read-only bind mounts; this image changes only
# when Python/native dependencies need updating.
RUN mkdir -p /data /photos /backups \
    && chown parcel:parcel /data /photos /backups
USER 10001:10001
EXPOSE 8000
ENTRYPOINT ["python", "/opt/parcel/scripts/entrypoint.py"]
CMD ["gunicorn", "parcel_project.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "4", "--worker-class", "gthread", "--no-control-socket", "--timeout", "60", "--graceful-timeout", "30", "--access-logfile", "-", "--error-logfile", "-", "--access-logformat", "%(h)s %(m)s %(U)s %(s)s %(L)s"]
