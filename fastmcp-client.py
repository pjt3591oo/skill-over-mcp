# client.py
import asyncio
from fastmcp import Client
from fastmcp.skills import SkillsClientExtension

async def main():
    client = Client("http://127.0.0.1:8019/mcp", extensions=[SkillsClientExtension()])
    async with client:
        for entry in await client.list_skills():
            print(entry.uri, entry.frontmatter.description)
        skill = await client.read_skill("skill://refund-policy/SKILL.md")
        print(sorted(skill.files))   # ['SKILL.md', 'checklist.md']

asyncio.run(main())
