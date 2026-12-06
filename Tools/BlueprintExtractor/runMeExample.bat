@echo off
setlocal

call "%~dp0runMe.bat" ^
    --p4k "C:\Program Files\Roberts Space Industries\StarCitizen\LIVE\Data.p4k" ^
    --output "%~dp0blueprints\blueprints.json" ^
    --force ^
    --log-file "%~dp0logs\extractor.log" ^
    %*
exit /b %errorlevel%
