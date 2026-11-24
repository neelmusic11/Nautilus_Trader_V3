FROM python:3.12-slim-bookworm@sha256:76d4b7b6305788c6b4c6a19d6a22a3921bf802e9af4d5e1e5bd771208dba74bf

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
WORKDIR /app

COPY ops/accounting-coordinator/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY nui /app/nui
COPY ops/accounting-coordinator/main.py /app/main.py
COPY ops/accounting-coordinator/repository.py /app/repository.py
COPY ops/accounting-coordinator/ledger.py /app/ledger.py
COPY ops/accounting-coordinator/reconciliation.py /app/reconciliation.py
COPY ops/accounting-coordinator/attribution.py /app/attribution.py

RUN useradd --system --uid 1000 --no-create-home accounting
USER 1000:1000
CMD ["python", "/app/main.py"]
