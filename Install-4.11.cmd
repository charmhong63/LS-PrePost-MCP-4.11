@echo off
setlocal
pushd "%~dp0" || exit /b 1
where uv.exe >nul 2>nul
if errorlevel 1 (
    echo Install uv, reopen the terminal and run Install-4.11.cmd again.
    goto failed
)
uv.exe sync --frozen --no-dev --python 3.12 || goto failed
".venv\Scripts\python.exe" -X utf8 tools\setup_411.py %* || goto failed
".venv\Scripts\python.exe" -X utf8 tools\smoke_411.py --check || goto failed
echo Ready. Add lspp411 from config.local.411.json or config.local.411.toml to your MCP client.
popd
exit /b 0

:failed
echo Setup failed. Check the message above.
popd
exit /b 1
