from fastmcp import FastMCP
from fastmcp.skills.provider import SkillsDirectoryProvider

mcp = FastMCP("Team skills", providers=[SkillsDirectoryProvider("skills")])

if __name__ == "__main__":
    mcp.run(transport="http", host="127.0.0.1", port=8019)
