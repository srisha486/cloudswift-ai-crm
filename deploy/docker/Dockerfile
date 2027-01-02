FROM caddy:2 AS proxy
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 tini ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=proxy /usr/bin/caddy /usr/bin/caddy
WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt && python -m pip check
COPY . /app/
COPY deploy/docker/Caddyfile deploy/docker/run.sh /opt/
RUN mkdir -p /app/data && python -c "import pg8000, crm_pg, streamlit, uvicorn, fastapi, chromadb, google.genai" && bash -n /opt/run.sh
EXPOSE 10000
ENTRYPOINT ["/usr/bin/tini","-g","--"]
CMD ["bash","/opt/run.sh"]
