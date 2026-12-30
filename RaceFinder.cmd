@echo off
rem Doble clic para arrancar RaceFinder. Ctrl+C o cerrar la ventana para salir. No instala programas.
chcp 65001 >nul
cd /d "%~dp0"
where node >nul 2>nul || (echo Falta Node.js 24: https://nodejs.org/es/download & goto :fail)
where pnpm >nul 2>nul || (echo Falta pnpm. Instalalo con: npm install -g pnpm@12.16.1 & goto :fail)
node scripts\dev.mjs --prod %*
if errorlevel 1 goto :fail
exit /b 0
:fail
pause
exit /b 1
