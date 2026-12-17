@echo off
setlocal EnableExtensions DisableDelayedExpansion
if not "%~1"=="" (
  echo Usage: setup.cmd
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
set "ROLES=leader planner builder tester simulator scriber reviewer distiller shipper"
for %%R in (%ROLES%) do if not exist "%STATSCLAW_CODEX_ROOT%\agents\native\%%R.toml" (
  echo Missing native role %%R. Extract the entire repository first. 1>&2
  exit /b 1
)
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
for %%D in ("%CODEX_HOME%\agents" "%STATSCLAW_CODEX_DATA%\workspace") do if not exist "%%~D\." (
  mkdir "%%~D" || exit /b 1
)
set "DIFFERENT="
for %%R in (%ROLES%) do (
  call :install_role %%R
  if errorlevel 1 exit /b 1
)
if defined DIFFERENT (
  echo Check the retained native role files before starting. For a clean setup, select a separate CODEX_HOME. 1>&2
  exit /b 1
)
echo StatsClaw="%STATSCLAW_CODEX_ROOT%"
echo Data="%STATSCLAW_CODEX_DATA%"
set "STATSCLAW_CODEX_ROOT=%STATSCLAW_CODEX_ROOT:\=/%"
set "STATSCLAW_CODEX_DATA=%STATSCLAW_CODEX_DATA:\=/%"
"%CLI%" --sandbox workspace-write --ask-for-approval never --config agents.enabled=true ^
  --add-dir "%STATSCLAW_CODEX_DATA%/workspace" ^
  "Act as StatsClaw Leader. Read '%STATSCLAW_CODEX_ROOT%/AGENTS.md' and agents/leader.md there. Use native Codex subagents in the current project. Wait for my task."
set "CLI_RESULT=%errorlevel%"
if not "%CLI_RESULT%"=="0" echo If --add-dir was rejected, finish Windows sandbox setup in Codex using this CODEX_HOME first. 1>&2
exit /b %CLI_RESULT%

:install_role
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
