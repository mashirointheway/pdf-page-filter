@echo off
rem Double-click to pick PDFs, or select several PDFs in File Explorer
rem and drag-and-drop them all onto this file at once.
rem Each result goes into a "result" folder next to its source file.
cd /d "%~dp0"
python filter_pdf.py %*
echo.
pause
