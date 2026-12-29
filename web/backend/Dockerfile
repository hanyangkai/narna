FROM python:3.12-slim
WORKDIR /app
ARG INSTALL_BROWSER=0
# Shop video editing (app/shop/video)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
COPY web/backend/requirements.txt /app/web/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/web/backend/requirements.txt \
    && pip install --no-cache-dir PyYAML jsonschema cryptography \
    && if [ "$INSTALL_BROWSER" = "1" ]; then \
         apt-get update && apt-get install -y --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/* \
         && pip install --no-cache-dir playwright \
         && playwright install chromium --with-deps; fi
COPY src/uap /app/src/uap
COPY src/narna /app/src/narna
COPY specs/schemas /app/specs/schemas
COPY specs/examples /app/specs/examples
# Ensure Decision Packages are available even if cwd differs
COPY specs/examples/packages/legal-decision.yaml /app/src/uap/_packages/legal-decision.yaml
COPY specs/examples/packages/eu-ai-act.yaml /app/src/uap/_packages/eu-ai-act.yaml
COPY web/backend /app/web/backend
# Ensure Agent OS stats pubkey path exists even if the host overrides the image layer.
RUN mkdir -p /app/web/backend/app/shop/keys \
    && test -f /app/web/backend/app/shop/keys/agent-os.pub.pem
WORKDIR /app
ENV PYTHONPATH=/app/src:/app/web/backend
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
