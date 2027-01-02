# Build standalone Windows Worklet executable (run after installing pyinstaller & keyring)
$ErrorActionPreference = "Stop"

Write-Host "1/3 Building React frontend..."
npm --prefix frontend run build

Write-Host "2/3 Running pytest suite..."
python -m pytest -q

Write-Host "3/3 Building Worklet.exe with PyInstaller..."
python -m PyInstaller --clean --noconfirm worklet.spec

Write-Host "Done. Output binary: dist\Worklet.exe"
