"""Skills over MCP server on the official `mcp` SDK (no FastMCP).

mcp 2.3.0 has no built-in skills helper, so this file implements the
Skills extension (io.modelcontextprotocol/skills) on the SDK's generic
Extension API:

  * every file under skills/<name>/ becomes a skill:// resource
  * skills/list returns each skill's frontmatter + file manifest
  * skills/get  returns one skill's entry by its SKILL.md URI
  * resources/directory/read lists one directory level (declared as directoryRead)

Run:  uv run mcp_server.py      (needs: uv add mcp pyyaml)
"""

from __future__ import annotations

import hashlib
import mimetypes
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml
from mcp import MCPError
from mcp.server.context import ServerRequestContext
from mcp.server.extension import Extension, MethodBinding, ResourceBinding
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.resources import BinaryResource, Resource, TextResource
from mcp.types import INVALID_PARAMS, PaginatedRequestParams, RequestParams

SKILLS_DIR = Path(__file__).parent / "skills"
CACHE_HINTS = {"ttlMs": 60_000, "cacheScope": "private"}


class GetSkillParams(RequestParams):
    uri: str


class ReadDirectoryParams(PaginatedRequestParams):
    uri: str


def read_frontmatter(skill_md: Path) -> dict[str, Any]:
    """Return SKILL.md's YAML frontmatter, or raise with a fix-it message."""
    text = skill_md.read_text(encoding="utf-8")
    parts = text.split("---", 2)
    if not text.startswith("---") or len(parts) < 3:
        raise ValueError(f"{skill_md}: SKILL.md must begin with YAML frontmatter (first line '---')")
    frontmatter = yaml.safe_load(parts[1]) or {}
    folder = skill_md.parent.name
    if frontmatter.get("name") != folder:
        raise ValueError(f"{skill_md}: frontmatter 'name' must equal the folder name '{folder}'")
    if not frontmatter.get("description"):
        raise ValueError(f"{skill_md}: frontmatter needs a non-empty 'description'")
    return frontmatter


class Skills(Extension):
    """Serves every skill folder in a directory. Files are read once at startup."""

    identifier = "io.modelcontextprotocol/skills"

    def __init__(self, root: Path) -> None:
        self._entries: dict[str, dict[str, Any]] = {}  # SKILL.md URI -> skills/list entry
        self._resources: list[Resource] = []
        for skill_dir in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
            if (skill_dir / "SKILL.md").is_file():
                self._load(skill_dir)

    def _load(self, skill_dir: Path) -> None:
        frontmatter = read_frontmatter(skill_dir / "SKILL.md")
        base = f"skill://{skill_dir.name}"
        manifest: list[dict[str, Any]] = []
        files = sorted(p for p in skill_dir.rglob("*") if p.is_file())
        for path in files:
            rel = path.relative_to(skill_dir)
            if any(part.startswith(".") or part == "__pycache__" for part in rel.parts):
                continue  # .DS_Store and friends are not part of the skill
            uri = f"{base}/{rel.as_posix()}"
            data = path.read_bytes()
            # The digest covers the raw bytes, so what resources/read returns must
            # round-trip to exactly these bytes: strict UTF-8 text, or a blob.
            manifest.append({"uri": uri, "digest": f"sha256:{hashlib.sha256(data).hexdigest()}", "size": len(data)})
            is_skill_md = rel.as_posix() == "SKILL.md"
            common = {
                "uri": uri,
                "name": frontmatter["name"] if is_skill_md else rel.as_posix(),
                "description": frontmatter["description"] if is_skill_md else None,
            }
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                self._resources.append(BinaryResource(**common, mime_type=mime, data=data))
            else:
                mime = "text/markdown" if path.suffix == ".md" else mimetypes.guess_type(path.name)[0] or "text/plain"
                self._resources.append(TextResource(**common, mime_type=mime, text=text))
        skill_uri = f"{base}/SKILL.md"
        self._entries[skill_uri] = {"uri": skill_uri, "frontmatter": frontmatter, "resources": manifest}

    # --- what the extension contributes to the server -----------------------

    def resources(self) -> Sequence[ResourceBinding]:
        return [ResourceBinding(resource=r) for r in self._resources]

    def settings(self) -> dict[str, Any]:
        # Advertised at capabilities.extensions[identifier]; a server that declares
        # directoryRead MUST serve resources/directory/read for every skill directory.
        return {"directoryRead": True}

    def methods(self) -> Sequence[MethodBinding]:
        return [
            MethodBinding(method="skills/list", params_type=PaginatedRequestParams, handler=self._list),
            MethodBinding(method="skills/get", params_type=GetSkillParams, handler=self._get),
            MethodBinding(
                method="resources/directory/read", params_type=ReadDirectoryParams, handler=self._read_directory
            ),
        ]

    async def _list(self, ctx: ServerRequestContext[Any, Any], params: PaginatedRequestParams) -> dict[str, Any]:
        return {"resultType": "complete", "skills": list(self._entries.values()), **CACHE_HINTS}

    async def _get(self, ctx: ServerRequestContext[Any, Any], params: GetSkillParams) -> dict[str, Any]:
        entry = self._entries.get(params.uri)
        if entry is None:
            raise MCPError(INVALID_PARAMS, f"Unknown skill: {params.uri}")
        return {"resultType": "complete", "skill": entry, **CACHE_HINTS}

    async def _read_directory(self, ctx: ServerRequestContext[Any, Any], params: ReadDirectoryParams) -> dict[str, Any]:
        """List the direct children of a skill directory (not recursive).

        Directories are derived from the served files, so a directory exists
        only if it holds at least one file somewhere below it.
        """
        directory = params.uri
        children: dict[str, dict[str, Any]] = {}
        for resource in self._resources:
            uri = str(resource.uri)
            if not uri.startswith(directory + "/"):
                continue
            first, _, rest = uri[len(directory) + 1 :].partition("/")
            child = f"{directory}/{first}"
            if rest:  # a deeper file: its top folder is a subdirectory here
                children[child] = {"uri": child, "name": first, "mimeType": "inode/directory"}
            else:
                children[child] = {"uri": child, "name": first, "mimeType": resource.mime_type}
        if not children:  # unknown URI, a file, or not a directory
            raise MCPError(INVALID_PARAMS, f"{directory} is not a directory resource")
        resources = sorted(children.values(), key=lambda child: child["uri"])
        return {"resultType": "complete", "resources": resources, **CACHE_HINTS}


mcp = MCPServer("Team skills", extensions=[Skills(SKILLS_DIR)])

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="127.0.0.1", port=8019)
