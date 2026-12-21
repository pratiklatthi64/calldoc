# Runtime Dockerfile for CallDoc Agentic AI Voice Bridge (Sarvam + LangGraph)

FROM python:3.12-slim AS runtime

WORKDIR /app

RUN useradd --create-home --uid 10001 appuser

COPY agentic-ai/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm -f /tmp/requirements.txt

COPY agentic-ai/app /app/app

RUN chown -R appuser:appuser /app
USER appuser

ENV CALLDOC_VOICE_BRIDGE_HOST=0.0.0.0

EXPOSE 8001

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; p = os.environ.get('CALLDOC_VOICE_BRIDGE_PORT') or os.environ.get('PORT') or '8001'; urllib.request.urlopen(f'http://127.0.0.1:{p}/health', timeout=3)"

CMD ["python", "-m", "app.voice.bridge_server"]
