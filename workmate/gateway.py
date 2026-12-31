"""One MCP gateway that mounts the three MCP servers.

Each server keeps its own tools and can also run alone over HTTP. Mounting
them here lets the agent reach all of them through one MCP client, in the
same process, which is what makes free single-process hosting possible.
"""
from fastmcp import FastMCP

from workmate.mcp_servers.cafeteria_server import mcp as cafeteria
from workmate.mcp_servers.hr_server import mcp as hr
from workmate.mcp_servers.jira_server import mcp as jira

gateway = FastMCP("workmate-gateway")
gateway.mount(hr, namespace="hr")
gateway.mount(jira, namespace="jira")
gateway.mount(cafeteria, namespace="cafeteria")

SERVER_LABELS = {"hr": "HR server", "jira": "Jira server", "cafeteria": "Cafeteria server"}
