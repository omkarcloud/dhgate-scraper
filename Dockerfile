FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1

COPY requirements.txt .

RUN python -m pip install --no-cache-dir -r requirements.txt

RUN mkdir app
WORKDIR /app
COPY . /app

EXPOSE 8000

# No browser needed: the scraper reads DHgate's own pages and JSON calls over plain HTTP,
# with Safari's TLS profile (the one Akamai lets through).
CMD ["python", "run.py"]
