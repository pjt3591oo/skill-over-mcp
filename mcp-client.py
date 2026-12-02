"""Skills over MCP client on the official `mcp` SDK (no FastMCP).

Lists the skills a server publishes, then loads one the way a host must:
read each file with resources/read and check it against the manifest
(byte size, SHA-256 digest, and SKILL.md frontmatter) before using it.

Run:  uv run mcp_client.py [server-url] [skill-uri]      (needs: uv add mcp pyyaml)
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import sys
from typing import Any, Literal

import yaml
from mcp import Client, MCPError
from mcp.client import advertise
from mcp.types import PaginatedRequestParams, PaginatedResult, Request, RequestParams, Result, TextResourceContents
from pydantic import BaseModel

SKILLS_EXT = "io.modelcontextprotocol/skills"


# --- wire shapes of the extension (mcp 2.3.0 ships no types for them) --------


class SkillFile(BaseModel):
    uri: str
    digest: str  # "sha256:<hex>" of the file's raw bytes
    size: int


class SkillEntry(BaseModel):
    uri: str  # the skill's SKILL.md
    frontmatter: dict[str, Any]
    resources: list[SkillFile] | Literal["dynamic"]


class ListSkillsResult(PaginatedResult):
    skills: list[SkillEntry]


class GetSkillResult(Result):
    skill: SkillEntry


class GetSkillParams(RequestParams):
    uri: str


class ListSkillsRequest(Request[PaginatedRequestParams, Literal["skills/list"]]):
    method: Literal["skills/list"] = "skills/list"


class GetSkillRequest(Request[GetSkillParams, Literal["skills/get"]]):
    method: Literal["skills/get"] = "skills/get"


# --- the three operations ----------------------------------------------------


async def list_skills(client: Client) -> list[SkillEntry]:
    skills: list[SkillEntry] = []
    cursor: str | None = None
    while True:
        request = ListSkillsRequest(params=PaginatedRequestParams(cursor=cursor))
        page = await client.session.send_request(request, ListSkillsResult)
        skills += page.skills
        cursor = page.next_cursor
        if not cursor:
            return skills


async def get_skill(client: Client, uri: str) -> SkillEntry:
    request = GetSkillRequest(params=GetSkillParams(uri=uri))
    return (await client.session.send_request(request, GetSkillResult)).skill


async def load_skill(client: Client, entry: SkillEntry) -> dict[str, bytes]:
    """Return {uri: bytes} for every file of a skill, each verified against `entry`."""
    if entry.resources == "dynamic":
        raise ValueError(f"{entry.uri} has no manifest ('dynamic'), so it cannot be verified")
    files: dict[str, bytes] = {}
    for file in entry.resources:
        content = (await client.read_resource(file.uri)).contents[0]
        if isinstance(content, TextResourceContents):
            data = content.text.encode("utf-8")
        else:
            data = base64.b64decode(content.blob)
        if len(data) != file.size or f"sha256:{hashlib.sha256(data).hexdigest()}" != file.digest:
            raise ValueError(f"{file.uri} does not match its manifest entry; refusing to use it")
        files[file.uri] = data
    served = yaml.safe_load(files[entry.uri].decode("utf-8").split("---", 2)[1])
    if served != entry.frontmatter:
        raise ValueError(f"{entry.uri}: SKILL.md frontmatter differs from the listing")
    return files


async def main(url: str, skill_uri: str | None) -> None:
    async with Client(url, extensions=[advertise(SKILLS_EXT)]) as client:
        if SKILLS_EXT not in (client.server_capabilities.extensions or {}):
            print(f"{url} does not declare {SKILLS_EXT}", file=sys.stderr)
            return
        print(f"connected: protocol {client.protocol_version}")

        skills = await list_skills(client)
        for entry in skills:
            print(f"- {entry.uri}: {entry.frontmatter['description']}")
        if not skills and not skill_uri:
            return

        # A URI given on the command line is looked up with skills/get, listed or not.
        try:
            entry = await get_skill(client, skill_uri) if skill_uri else skills[0]
            files = await load_skill(client, entry)
        except (MCPError, ValueError) as error:
            print(f"could not load skill: {error}", file=sys.stderr)
            return
        print(f"\nloaded {entry.uri} ({len(files)} files, all verified)")
        for uri, data in files.items():
            print(f"  {uri}  {len(data)} bytes")
        print("\n" + files[entry.uri].decode("utf-8"))


if __name__ == "__main__":
    args = sys.argv[1:]
    asyncio.run(main(args[0] if args else "http://127.0.0.1:8019/mcp", args[1] if len(args) > 1 else None))
