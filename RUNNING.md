# Start / Stop

Full setup and usage instructions are in [README.md](README.md).

## Quick reference

```powershell
# everything in Docker
docker compose up -d          # start
docker compose down           # stop

# local dev (Windows)
docker compose up -d postgres redis
celery -A src.queue.tasks worker --loglevel=info --pool=solo
celery -A src.queue.tasks beat --loglevel=info
streamlit run dashboard/app.py
```

Dashboard: http://localhost:8501
