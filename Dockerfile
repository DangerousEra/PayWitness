FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
ENV ANCHOR_FILE=/data/anchor.json
CMD ["uvicorn","app.api:app","--host","0.0.0.0","--port","8000"]
