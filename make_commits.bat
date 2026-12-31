@echo off
REM Adds the WorkMate AI rebuild as 10 separate commits, using your own Git name and email.
REM Run it from inside the WorkMate_AI repo folder, after copying the new files in.

git rev-parse --is-inside-work-tree >nul 2>&1 || (echo This folder is not a git repo. Open the WorkMate_AI folder first. & exit /b 1)
if not exist streamlit_app.py (echo streamlit_app.py not found. Copy the new files into this folder first. & exit /b 1)

git add .gitignore requirements.txt data/employees.csv data/menu.csv data/hr_policy.md
git commit -m "Add demo dataset: employees, cafeteria menu and HR handbook"

git add workmate/__init__.py workmate/db.py
git commit -m "Add SQLite storage with seeded demo data and per-guest databases"

git add workmate/retriever.py
git commit -m "Add TF-IDF retriever for HR handbook and menu search"

git add workmate/mcp_servers/__init__.py workmate/mcp_servers/hr_server.py
git commit -m "Add HR MCP server: profile, directory, leave and handbook tools"

git add workmate/mcp_servers/jira_server.py
git commit -m "Add Jira MCP server with built-in ticket tracker"

git add workmate/mcp_servers/cafeteria_server.py workmate/gateway.py
git commit -m "Add cafeteria MCP server and gateway that mounts all three servers"

git add workmate/agent.py
git commit -m "Add Gemini agent with native function calling over MCP"

git add streamlit_app.py .streamlit/config.toml .streamlit/secrets.toml.example
git commit -m "Add Streamlit app with one-click guest demo and agent step viewer"

if exist app rmdir /s /q app
if exist employee-management rmdir /s /q employee-management
if exist cafeteria_meal_service rmdir /s /q cafeteria_meal_service
git add -A app employee-management cafeteria_meal_service
git commit -m "Remove old services that depended on the organization's private network"

git add README.md make_commits.bat
git commit -m "Rewrite README with live demo, architecture and deploy steps"

git add -A
git diff --cached --quiet || git commit -m "Tidy remaining files"

echo.
echo Done. Your new commits:
git log --oneline -12
echo.
echo Now run:  git push
