# Build from the repo root (docker-compose.yml: context "..") so the shared hestia_common package is available.
FROM python:3.12-slim

WORKDIR /code

COPY Hestia-__SERVICE_TITLE__/requirements.txt /code/requirements.txt
RUN pip install --no-cache-dir --upgrade -r /code/requirements.txt

COPY Hestia-Shared/hestia_common /code/hestia_common
COPY Hestia-__SERVICE_TITLE__/app /code/app

EXPOSE __SERVICE_PORT__

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "__SERVICE_PORT__"]
