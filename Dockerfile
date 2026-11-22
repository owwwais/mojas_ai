FROM python:3.13-slim
WORKDIR /app
RUN useradd --uid 10001 --create-home bot && mkdir /app/data && chown bot:bot /app/data
COPY bot.py /app/bot.py
COPY portal.py /app/portal.py
COPY web /app/web
USER bot
ENV PYTHONUNBUFFERED=1
CMD ["python", "bot.py", "run"]
