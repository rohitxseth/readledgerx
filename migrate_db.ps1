# Database Migration Script for JWT Authentication (PowerShell)
# This script rebuilds the PostgreSQL database with the new schema

Write-Host "🔄 Rebuilding ReadLedger database with JWT authentication schema..." -ForegroundColor Cyan

# Stop existing containers
Write-Host "Stopping existing containers..." -ForegroundColor Yellow
docker-compose down

# Remove the old database volume to force schema recreation
Write-Host "Removing old database volume..." -ForegroundColor Yellow
docker volume rm readledger_postgres_data 2>$null

# Rebuild and start containers
Write-Host "Building and starting containers..." -ForegroundColor Yellow
docker-compose up --build -d

# Wait for database to be ready
Write-Host "Waiting for database to initialize..." -ForegroundColor Yellow
Start-Sleep -Seconds 10

Write-Host "✅ Database migration complete!" -ForegroundColor Green
Write-Host ""
Write-Host "Test credentials:" -ForegroundColor Cyan
Write-Host "  Email: test@readledger.com"
Write-Host "  Password: test123"
Write-Host ""
Write-Host "Access the application:" -ForegroundColor Cyan
Write-Host "  Frontend: http://localhost:5173"
Write-Host "  Backend API: http://localhost:8000"
Write-Host "  API Docs: http://localhost:8000/docs"
