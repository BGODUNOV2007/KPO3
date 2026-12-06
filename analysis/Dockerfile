FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 appuser \
    && mkdir /data && chown appuser:appuser /data
COPY common/ ./common/
COPY analysis/ ./analysis/
USER appuser
ENV DATA_DIR=/data
EXPOSE 8002
CMD ["python", "-m", "uvicorn", "analysis.app:app", "--host", "0.0.0.0", "--port", "8002"]
