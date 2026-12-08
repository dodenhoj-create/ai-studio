# KI-Entwicklung Start-Skript (Windows, git-bash)
# Startet Backend (FastAPI, Port 8765) + Frontend (Vite, Port 5173).
# Verwendung: bash start.sh   (aus dem app/-Verzeichnis)

set -e
cd "$(dirname "$0")"

echo "[1/2] Starte Backend auf http://127.0.0.1:8765 ..."
env -u PYTHONPATH ./.venv/Scripts/python.exe -m uvicorn backend.main:app --port 8765 &
BACK_PID=$!

echo "[2/2] Starte Frontend auf http://127.0.0.1:5173 ..."
cd frontend
env -u PYTHONPATH npm run dev &
FRONT_PID=$!

trap "kill $BACK_PID $FRONT_PID 2>/dev/null" EXIT
echo ""
echo ">>> UI:  http://127.0.0.1:5173"
echo ">>> API: http://127.0.0.1:8765/api/health"
echo ">>> Beenden mit Strg+C"
wait