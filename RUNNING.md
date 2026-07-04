# Start / Stop Instructions

## Stop Everything

1. Close the PowerShell windows running Streamlit and Celery.
2. Stop databases:
```
docker compose down
```

## Start From Scratch

Open PowerShell in the `digikala_intelligence` folder:

```
cd C:\Users\Mahdi\Desktop\project 3\digikala_intelligence
```

### Step 1 — Start databases
```
docker compose up -d postgres redis
```

### Step 2 — Create database tables
```
python -c "from src.database.connection import init_db; init_db()"
```

### Step 3 — Launch dashboard
```
streamlit run dashboard/app.py
```

### Step 4 — (Optional) Start background worker
Open a second PowerShell window and run:
```
cd C:\Users\Mahdi\Desktop\project 3\digikala_intelligence
celery -A src.queue.tasks worker --loglevel=info --pool=solo
```

### Step 5 — Open in browser
```
http://localhost:8501
```

## Quick Restart (if already set up)
```
docker compose up -d postgres redis
streamlit run dashboard/app.py
```
