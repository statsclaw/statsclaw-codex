@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "STATSCLAW_CODEX_MODE=legacy"
if /i "%~1"=="native" set "STATSCLAW_CODEX_MODE=native"
if /i "%~1"=="start-native" set "STATSCLAW_CODEX_MODE=native"
if "%STATSCLAW_CODEX_MODE%"=="legacy" if not "%~1"=="" if /i not "%~1"=="start" (
  echo Usage: setup.cmd [start-native ^| native ^| start]
  exit /b 2
)
for %%D in ("%~dp0.") do set "STATSCLAW_CODEX_ROOT=%%~fD"
if not defined CODEX_HOME set "CODEX_HOME=%USERPROFILE%\.codex"
for %%D in ("%CODEX_HOME%") do set "CODEX_HOME=%%~fD"
if not defined STATSCLAW_CODEX_DATA set "STATSCLAW_CODEX_DATA=%CODEX_HOME%\data\statsclaw"
for %%D in ("%STATSCLAW_CODEX_DATA%") do set "STATSCLAW_CODEX_DATA=%%~fD"

for %%C in (codex.exe) do set "CLI=%%~$PATH:C"
if not defined CLI set "CLI=%LOCALAPPDATA%\Programs\OpenAI\Codex\bin\codex.exe"
if not exist "%CLI%" (
  echo Codex CLI 0.177.4 for Windows was not found. 1>&2
  exit /b 1
)
if "%STATSCLAW_CODEX_MODE%"=="native" goto :check_version
for %%G in (git.exe) do set "GIT_EXE=%%~$PATH:G"
if not defined GIT_EXE set "GIT_EXE=%ProgramFiles%\Git\cmd\git.exe"
set "GIT_BASH="
for %%G in ("%GIT_EXE%") do for %%B in ("%%~dpG..\bin\bash.exe" "%%~dpG..\..\bin\bash.exe") do if exist "%%~fB" if not defined GIT_BASH set "GIT_BASH=%%~fB"
if not defined GIT_BASH (
  echo Git for Windows with Bash is required. 1>&2
  exit /b 1
)
for %%F in (codex-config.example.toml codex-config.reviewer.example.toml scripts\dispatch.sh) do if not exist "%STATSCLAW_CODEX_ROOT%\%%F" (
  echo Missing %%F. Extract the entire repository first. 1>&2
  exit /b 1
)
:check_version
if not exist "%CODEX_HOME%\." (
  mkdir "%CODEX_HOME%" || exit /b 1
)
set "VERSION_OK="
for /f "tokens=1,2" %%A in ('""%CLI%" --version"') do if "%%A %%B"=="codex-cli 0.177.4" set "VERSION_OK=1"
if not defined VERSION_OK (
  echo Expected codex-cli 0.177.4. Check codex --version. 1>&2
  exit /b 1
)
echo CODEX_HOME="%CODEX_HOME%"
if "%STATSCLAW_CODEX_MODE%"=="native" goto :native
for %%D in (workspace worktrees) do if not exist "%STATSCLAW_CODEX_DATA%\%%D\." (
  mkdir "%STATSCLAW_CODEX_DATA%\%%D" || exit /b 1
)
set "DIFFERENT="
for %%R in (leader planner builder tester simulator scriber reviewer distiller shipper) do (
  call :profile %%R
  if errorlevel 1 exit /b 1
)
echo StatsClaw="%STATSCLAW_CODEX_ROOT%"
echo Data="%STATSCLAW_CODEX_DATA%"
if /i not "%~1"=="start" exit /b 0
if defined DIFFERENT (
  echo Check role policies before continuing. Reviewer must remain read-only.
  "%SystemRoot%\System32\choice.exe" /c YN /m "Use the existing custom profiles for this session"
  if errorlevel 2 goto :cancel
  if not errorlevel 1 goto :cancel
)
for %%C in ("%CLI%") do for %%B in ("%GIT_BASH%") do set "PATH=%%~dpC;%%~dpB;%PATH%"
set "STATSCLAW_CODEX_ROOT=%STATSCLAW_CODEX_ROOT:\=/%"
set "STATSCLAW_CODEX_DATA=%STATSCLAW_CODEX_DATA:\=/%"
"%CLI%" --profile statsclaw-leader-v2 --sandbox workspace-write ^
  --add-dir "%STATSCLAW_CODEX_DATA%/workspace" --add-dir "%STATSCLAW_CODEX_DATA%/worktrees" ^
  "Read '%STATSCLAW_CODEX_ROOT%/AGENTS.md' and agents/leader.md there. Use Git Bash '%GIT_BASH%' for scripts/dispatch.sh. The current directory is the target project. Wait for my task."
set "CLI_RESULT=%errorlevel%"
if not "%CLI_RESULT%"=="0" echo If --add-dir was rejected, finish Windows sandbox setup in Codex using this CODEX_HOME first. 1>&2
exit /b %CLI_RESULT%

:native
for %%R in (leader planner builder tester simulator scriber reviewer distiller shipper) do if not exist "%STATSCLAW_CODEX_ROOT%\agents\native\%%R.toml" (
  echo Missing native role %%R. Extract the entire repository first. 1>&2
  exit /b 1
)
for %%D in ("%CODEX_HOME%\agents" "%STATSCLAW_CODEX_DATA%\workspace") do if not exist "%%~D\." (
  mkdir "%%~D" || exit /b 1
)
set "DIFFERENT="
for %%R in (leader planner builder tester simulator scriber reviewer distiller shipper) do (
  call :native_role %%R
  if errorlevel 1 exit /b 1
)
if defined DIFFERENT (
  echo Check the retained native role files before starting. For a clean setup, select a separate CODEX_HOME. 1>&2
  exit /b 1
)
echo StatsClaw="%STATSCLAW_CODEX_ROOT%"
echo Data="%STATSCLAW_CODEX_DATA%"
if /i not "%~1"=="start-native" exit /b 0
set "STATSCLAW_CODEX_ROOT=%STATSCLAW_CODEX_ROOT:\=/%"
set "STATSCLAW_CODEX_DATA=%STATSCLAW_CODEX_DATA:\=/%"
"%CLI%" --sandbox workspace-write --ask-for-approval never --config agents.enabled=true ^
  --add-dir "%STATSCLAW_CODEX_DATA%/workspace" ^
  "Act as StatsClaw Leader. Read '%STATSCLAW_CODEX_ROOT%/AGENTS.md' and agents/leader.md there. Use native Codex subagents in the current project. Wait for my task."
exit /b %errorlevel%

:native_role
set "SRC=%STATSCLAW_CODEX_ROOT%\agents\native\%~1.toml"
set "DST=%CODEX_HOME%\agents\statsclaw-%~1.toml"
set "ATTR="
for %%F in ("%DST%") do set "ATTR=%%~aF"
if /i "%ATTR:~0,1%"=="d" (
  echo Native role path is a directory: "%DST%" 1>&2
  exit /b 1
)
if exist "%DST%" (
  "%SystemRoot%\System32\fc.exe" /b "%SRC%" "%DST%" >nul
  if errorlevel 1 (
    echo WARNING: different existing native role kept unchanged: "%DST%"
    set "DIFFERENT=1"
  ) else echo Existing native %~1 role kept.
  exit /b 0
)
copy /b /-y "%SRC%" "%DST%" <nul >nul || exit /b 1
echo Created native %~1 role.
exit /b 0

:cancel
echo Start cancelled. 1>&2
exit /b 1

:profile
set "SRC=%STATSCLAW_CODEX_ROOT%\codex-config.example.toml"
if "%~1"=="reviewer" set "SRC=%STATSCLAW_CODEX_ROOT%\codex-config.reviewer.example.toml"
set "DST=%CODEX_HOME%\statsclaw-%~1-v2.config.toml"
for %%F in ("%DST%") do set "ATTR=%%~aF"
if "%ATTR:~0,1%"=="d" (
  echo Profile path is a directory: "%DST%" 1>&2
  exit /b 1
)
if exist "%DST%" (
  "%SystemRoot%\System32\fc.exe" /b "%SRC%" "%DST%" >nul
  if errorlevel 1 (
    echo WARNING: different existing profile kept unchanged: "%DST%"
    set "DIFFERENT=1"
  ) else echo Existing %~1 profile kept.
  exit /b 0
)
copy /b /-y "%SRC%" "%DST%" <nul >nul || exit /b 1
echo Created %~1 profile.
exit /b 0
