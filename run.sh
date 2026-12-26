#!/bin/bash
cd "$(dirname "$0")"
B="$(cygpath -w /usr/bin/bash)"

start "Docker" "$B" -c "docker compose -p legal-ai up -d; exec bash"

start "Frontend" "$B" -c "cd frontend && npm run dev; exec bash"
start "Golang API" "$B" -c "cd services/server && go run ./cmd/api; exec bash"
start "Python Legal" "$B" -c "cd backend && source .venv/Scripts/activate && uvicorn src.api.server:app --host localhost --port 8090 --reload; exec bash"