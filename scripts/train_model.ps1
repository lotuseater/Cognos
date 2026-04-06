# Cognos Training Script
# This script compiles and runs the CognosTrainer.

Write-Host \"--- Cognos Training Script ---\" -ForegroundColor Cyan

# Create build directory if it doesn't exist
if (-not (Test-Path ../build)) {
    New-Item -ItemType Directory -Path ../build
}

Push-Location ../build

# Configure and Build
Write-Host \"Configuring and Building CognosTrainer...\" -ForegroundColor Yellow
cmake ..
cmake --build . --config Release --target CognosTrainer

if ($LASTEXITCODE -eq 0) {
    Write-Host \"Build Successful! Starting Training Process...\" -ForegroundColor Green
    # Run the trainer
    if (Test-Path Release\CognosTrainer.exe) {
        .\Release\CognosTrainer.exe
    } else {
        .\CognosTrainer.exe
    }
} else {
    Write-Host \"Build Failed. Please check errors.\" -ForegroundColor Red
}

Pop-Location
