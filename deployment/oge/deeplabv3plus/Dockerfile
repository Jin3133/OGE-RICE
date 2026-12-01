FROM docker.m.daocloud.io/library/python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OGE_MODEL_PATH=/opt/model/model-inference.pt

RUN apt-get update \
    && apt-get install -y --no-install-recommends libexpat1 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/model

COPY deployment/oge/deeplabv3plus/requirements.txt /opt/model/requirements.txt
RUN pip install --no-cache-dir -r /opt/model/requirements.txt

COPY deployment/oge/deeplabv3plus/infer.py /opt/model/infer.py
COPY deployment/oge/deeplabv3plus/model-inference.pt /opt/model/model-inference.pt

# OGE supplies the complete command from the registered "model script" field.
# The python base image inherits CMD ["python3"].  Clear it explicitly so the
# OGE runtime can provide the complete command assembled from the registered
# model script and parameter contract without inheriting a second command.
CMD []
