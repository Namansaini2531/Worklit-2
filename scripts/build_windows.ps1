# Build standalone Windows Worklit executable (run after installing pyinstaller & keyring)
$ErrorActionPreference = "Stop"

Write-Host "1/3 Building React frontend..."
npm --prefix frontend run build

Write-Host "2/3 Running pytest suite..."
python -m pytest -q

Write-Host "3/3 Building Worklit.exe with PyInstaller..."
python -m PyInstaller --clean --noconfirm worklit.spec

Write-Host "Done. Output binary: dist\Worklit.exe"
