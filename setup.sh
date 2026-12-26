#!/bin/bash

echo "=== 1. Setup Frontend (Next.js) ==="
(cd frontend && npm install)

echo "=== 2. Setup Backend (Golang) ==="
(cd services/server && go mod tidy)

echo "=== 3. Setup Legal Services (Python) ==="
cd backend
# Tạo môi trường ảo venv nếu chưa có
if [ ! -d "venv" ]; then
    python -m venv venv
fi
# Kích hoạt venv trên Windows và cài thư viện
source venv/Scripts/activate
pip install --upgrade pip
pip install -r requirements.txt
deactivate

echo "✅ Setup hoan tat!"
read -p "Nhan Enter de thoat..."
