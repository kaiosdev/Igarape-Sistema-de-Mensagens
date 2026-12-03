FROM python:3.12-slim

WORKDIR /codigo

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY scripts ./scripts

ENV PYTHONUNBUFFERED=1
EXPOSE 5000

CMD ["python", "-m", "app.app"]
