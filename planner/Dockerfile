FROM python:3.14-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PROMETHEUS_MULTIPROC_DIR=/tmp/rr-metrics
WORKDIR /app
COPY planner/pyproject.toml planner/pyproject.toml
COPY planner/rinf_routing planner/rinf_routing
RUN pip install ./planner
COPY rules /app/rules
COPY data/facilities.ttl /app/data/facilities.ttl
COPY data/curated /app/data/curated
COPY data/im-languages.ttl /app/data/im-languages.ttl
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/healthz', timeout=4).status == 200 else 1)"
# /metrics adds up both workers through PROMETHEUS_MULTIPROC_DIR, emptied at each start (#288).
CMD ["sh", "-c", "rm -rf \"$PROMETHEUS_MULTIPROC_DIR\" && mkdir -p \"$PROMETHEUS_MULTIPROC_DIR\" && exec uvicorn rinf_routing.main:app --host 0.0.0.0 --port 8000 --workers 2 --proxy-headers"]
