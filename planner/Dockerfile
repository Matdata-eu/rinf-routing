FROM python:3.15-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PROMETHEUS_MULTIPROC_DIR=/tmp/rr-metrics
# --proxy-headers trusts X-Forwarded-For only from these addresses (uvicorn reads the variable):
# loopback and the private ranges Docker networks use, where the web container's nginx is (#289).
ENV FORWARDED_ALLOW_IPS=127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16
WORKDIR /app
# The base image's Debian packages lag behind their security fixes (#432, the Security workflow).
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
COPY planner/pyproject.toml planner/pyproject.toml
COPY planner/rinf_routing planner/rinf_routing
RUN pip install ./planner
# Licences of the Python packages in this image (#421), listed before pip goes.
COPY scripts/third_party_python.py /tmp/third_party_python.py
RUN python /tmp/third_party_python.py > /app/THIRD_PARTY_LICENSES.txt && rm /tmp/third_party_python.py
# pip is not needed at run time, and the libraries it vendors carry their own CVEs (#432).
RUN pip uninstall -y pip
COPY LICENSE /app/LICENSE
COPY rules /app/rules
COPY data/facilities.ttl /app/data/facilities.ttl
COPY data/curated /app/data/curated
COPY data/im-languages.ttl /app/data/im-languages.ttl
COPY data/warmup.json /app/data/warmup.json
COPY data/build-sample.json /app/data/build-sample.json
EXPOSE 8000
# Each worker plans the warm-up journeys before it answers (#394, at most RR_WARMUP_TIMEOUT_S).
HEALTHCHECK --interval=30s --timeout=5s --start-period=180s --start-interval=5s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/healthz', timeout=4).status == 200 else 1)"
# /metrics adds up the workers through PROMETHEUS_MULTIPROC_DIR, emptied at each start (#288).
# RR_WORKERS uvicorn workers, each about one core and 0.5 GiB (#366).
ENV RR_WORKERS=2
CMD ["sh", "-c", "rm -rf \"$PROMETHEUS_MULTIPROC_DIR\" && mkdir -p \"$PROMETHEUS_MULTIPROC_DIR\" && exec uvicorn rinf_routing.main:app --host 0.0.0.0 --port 8000 --workers \"$RR_WORKERS\" --proxy-headers"]
