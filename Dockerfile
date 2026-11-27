FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py risk_guard.py journal.py notifier.py dashboard.py ./

ENV WHOOK_DRY_RUN=true
EXPOSE 80

CMD ["python", "main.py"]
