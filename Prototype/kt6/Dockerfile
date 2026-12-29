FROM python:3.12-slim-trixie
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources && apt-get update && apt-get install -y --no-install-recommends postgresql-17 && rm -rf /var/lib/apt/lists/*
ENV LANG=C.UTF-8 LC_ALL=C.UTF-8 PGBIN=/usr/lib/postgresql/17/bin PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /opt/ias
COPY kt3/requirements.txt /tmp/requirements.txt
RUN python -m pip install --no-cache-dir -r /tmp/requirements.txt
COPY kt3 ./kt3
COPY kt5 ./kt5
COPY kt6 ./kt6
ENV IAS_RESULTS_DIR=/tmp/ias-results
RUN install -d -o postgres -m 700 /tmp/ias-results
USER postgres
CMD ["python", "kt6/demo.py"]

