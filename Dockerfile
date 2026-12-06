FROM python:3.14-slim
RUN useradd -m -u 1000 app
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py wrapped.py recommend.py fetch_user.py prices.py probe.py characters.json site.html ./
COPY data/runtime.pkl data/runtime.pkl
USER app
ENV PORT=7860
EXPOSE 7860
CMD ["python", "server.py"]
