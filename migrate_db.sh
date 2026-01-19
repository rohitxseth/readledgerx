#!/bin/bash
# Database Migration Script for JWT Authentication
# This script rebuilds the PostgreSQL database with the new schema

echo "🔄 Rebuilding ReadLedger database with JWT authentication schema..."

# Stop existing containers
echo "Stopping existing containers..."
docker-compose down

# Remove the old database volume to force schema recreation
echo "Removing old database volume..."
docker volume rm readledger_postgres_data 2>/dev/null || true

# Rebuild and start containers
echo "Building and starting containers..."
docker-compose up --build -d

# Wait for database to be ready
echo "Waiting for database to initialize..."
sleep 10

echo "✅ Database migration complete!"
echo ""
echo "Test credentials:"
echo "  Email: test@readledger.com"
echo "  Password: test123"
echo ""
echo "Access the application:"
echo "  Frontend: http://localhost:5173"
echo "  Backend API: http://localhost:8000"
echo "  API Docs: http://localhost:8000/docs"
