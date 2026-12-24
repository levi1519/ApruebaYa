#!/bin/bash
set -e

# Activate virtual environment
. /opt/venv/bin/activate

echo "=== Starting subjectSupport Application ==="

# Run migrations before starting the app
echo "=== Running Database Migrations ==="
python manage.py migrate --noinput --verbosity=2 || {
    echo "WARNING: Migration failed, attempting to recover..."
    # If migration 0012 fails because columns already exist or don't exist,
    # we may need to fake and reapply
    python manage.py migrate --fake accounts 0011 --verbosity=2 || true
    python manage.py migrate accounts 0012 --verbosity=2 || true
}

# Show migration status for debugging
echo "=== Migration Status ==="
python manage.py showmigrations accounts

# Ensure staticfiles directory exists
echo "=== Ensuring staticfiles directory exists ==="
mkdir -p /app/staticfiles

# Collect static files
echo "=== Collecting Static Files ==="
python manage.py collectstatic --noinput --clear

# Start the application
echo "=== Starting Uvicorn ==="
exec uvicorn subjectSupport.asgi:application --host 0.0.0.0 --port 8080 --workers 4 --timeout-keep-alive 300
