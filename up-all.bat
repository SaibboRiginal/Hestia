@echo off
setlocal
cd /d "%~dp0"
set "HX_COMPOSE=docker compose -f docker-compose.global.yml"
rem Messages in the language of Windows when Hestia has a catalog for it (same file as install.ps1), else English.

docker info >nul 2>&1
if errorlevel 1 (
    call :say "Docker is not answering: start Docker Desktop, wait until it is running and launch again."
    exit /b 1
)

docker network inspect hestia_net >nul 2>&1
if errorlevel 1 (
    call :say "Creating the shared Docker network: hestia_net"
    docker network create hestia_net >nul
)

rem As it was installed: the same project name (the folder may not be called Hestia) and, for a release, its ready-made
rem images. Without them every module would be built here, and under another name the containers' names are taken.
set "HX_PROJECT="
set "HX_ROLE="
for /f "usebackq tokens=1,* delims==" %%a in (`powershell -NoProfile -Command "$h = docker inspect hestia_hub 2>$null | ConvertFrom-Json; if ($h) { $l = $h[0].Config.Labels; if ($l.'com.docker.compose.project.working_dir' -eq (Get-Location).Path) { 'HX_PROJECT=' + $l.'com.docker.compose.project'; if ($h[0].Config.Image -match '(.+):hub-(.+)') { 'HESTIA_IMAGES=' + $matches[1]; 'HESTIA_VERSION=' + $matches[2] } } }; if (Test-Path .hestia-install\hardware.json) { 'HX_ROLE=' + (Get-Content -Raw .hestia-install\hardware.json | ConvertFrom-Json).role }"`) do set "%%a=%%b"
if defined HX_PROJECT set "HX_COMPOSE=%HX_COMPOSE% -p %HX_PROJECT%"
if defined HX_PROJECT if defined HESTIA_VERSION set "HX_COMPOSE=%HX_COMPOSE% -f docker-compose.images.yml"

if "%~1"=="--build" goto :build
if "%~1"=="" goto :start
goto :restart

:build
call :say "FULL REBUILD (dependencies changed)..."
call :say "Clearing the Python cache..."
for /d /r %%d in (__pycache__) do @if exist "%%d" rmdir /s /q "%%d"
rem Services named after --build are rebuilt alone: the others keep running.
set "HX_ARGS="
:build_args
shift
if not "%~1"=="" (
    set "HX_ARGS=%HX_ARGS% %1"
    goto :build_args
)
if defined HX_ARGS goto :build_up
call :say "Stopping the running containers first..."
%HX_COMPOSE% down
:build_up
call :say "Starting with a fresh build..."
if not defined HX_ARGS call :services
if defined HX_ARGS (%HX_COMPOSE% up -d --build%HX_ARGS%) else (%HX_COMPOSE% up -d%HX_ALONE% --build%HX_SERVICES%)
goto :end

:start
call :say "Bringing up the stopped containers..."
call :services
%HX_COMPOSE% up -d%HX_ALONE%%HX_SERVICES%
if errorlevel 1 goto :end
call :say "Restarting ALL services to pick up the code changes..."
%HX_COMPOSE% restart%HX_SERVICES%
goto :end

:restart
call :say "Restarting: " "%*"
%HX_COMPOSE% restart %*
goto :end

:end
exit /b %errorlevel%

:services
rem The modules of this machine: a satellite or a central home has only some; Telegram without its token only crashes.
set "HX_SERVICES="
set "HX_ALONE="
set "HX_TOKEN="
findstr /r /c:"^TELEGRAM_BOT_TOKEN=." Hestia-Telegram\app\.env >nul 2>&1 && set "HX_TOKEN=1"
if /i "%HX_ROLE%"=="satellite" (
    set "HX_ALONE= --no-deps"
    set "HX_SERVICES= hub echo metis"
    exit /b 0
)
for /f "delims=" %%s in ('%HX_COMPOSE% config --services') do call :service %%s
exit /b 0

:service
if "%1"=="telegram" if not defined HX_TOKEN exit /b 0
if /i "%HX_ROLE%"=="central" if "%1"=="echo" exit /b 0
if /i "%HX_ROLE%"=="central" if "%1"=="metis" exit /b 0
set "HX_SERVICES=%HX_SERVICES% %1"
exit /b 0

:say
set "HX_MSG=%~1"
set "HX_TAIL=%~2"
powershell -NoProfile -Command "$k=$env:HX_MSG; $t=$k; $f='Hestia-Shared\hestia_common\locales\'+(Get-UICulture).TwoLetterISOLanguageName+'\installer.tsv'; if (Test-Path $f) { foreach ($x in [IO.File]::ReadAllLines($f, [Text.Encoding]::UTF8)) { $p=$x.Split([char]9); if ($p[0] -ceq $k) { $t=$p[1] } } }; Write-Host ('[Hestia] ' + $t + $env:HX_TAIL)"
exit /b 0
