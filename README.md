# skills-over-mcp-test

MCP 서버가 Agent Skill을 제공하는 **Skills over MCP** 확장([SEP-2640](https://modelcontextprotocol.io/seps/2640-skills-extension), `io.modelcontextprotocol/skills`)을 Python으로 실험하는 저장소입니다.

같은 `skills/` 폴더를 두 가지 방식으로 서빙하고, 각각에 맞는 클라이언트로 확인합니다.

| 파일 | 내용 |
|---|---|
| `fastmcp-server.py` | FastMCP의 `SkillsDirectoryProvider`로 만든 서버(7줄) |
| `fastmcp-client.py` | FastMCP 클라이언트로 skill 목록과 파일 조회 |
| `mcp-server.py` | 공식 `mcp` SDK의 `Extension` API로 확장을 직접 구현한 서버 |
| `mcp-client.py` | 공식 SDK 클라이언트. 목록 조회 후 매니페스트(size, sha256, frontmatter)로 파일을 검증 |
| `skills/` | 서빙할 skill 폴더 |
| `posts/skills-over-mcp-intro.md` | 이 실험을 정리한 블로그 글 초안 |

## 요구 사항

- Python 3.14
- [uv](https://docs.astral.sh/uv/)
- 의존성: `fastmcp>=4.2.6`, `mcp>=2.3.0` (`pyproject.toml`)

```bash
uv sync
```

## 실행

두 서버 모두 `http://127.0.0.1:8019/mcp`(Streamable HTTP)에서 실행되므로 **한 번에 하나만** 띄웁니다.

```bash
# 서버 (둘 중 하나)
uv run fastmcp-server.py
uv run mcp-server.py

# 클라이언트 (다른 터미널)
uv run fastmcp-client.py
uv run mcp-client.py [server-url] [skill-uri]
```

`mcp-client.py`는 인자가 없으면 `http://127.0.0.1:8019/mcp`에 붙어 첫 번째 skill을 읽습니다. `skill-uri`를 주면 `skills/get`으로 그 skill을 찾아 읽습니다.

```
$ uv run mcp-client.py
connected: protocol 2026-07-28
- skill://refund-policy/SKILL.md: Decide whether a refund request qualifies and how to process it.

loaded skill://refund-policy/SKILL.md (2 files, all verified)
  skill://refund-policy/SKILL.md  184 bytes
  skill://refund-policy/checklist.md  0 bytes
...
```

## 두 서버의 차이

| | `fastmcp-server.py` (FastMCP 4.2.6) | `mcp-server.py` (`mcp` 2.3.0) |
|---|---|---|
| `skills/list`, `skills/get` | 지원 | 지원 |
| `skill://` 리소스 (`resources/read`) | 지원 | 지원 |
| `directoryRead` / `resources/directory/read` | 미지원 (`-32601`) | 지원 |
| 선언되는 extensions | `skills: {}`, `ui: {}` | `skills: {"directoryRead": true}` |
| `serverInfo.version` | `"4.2.6"` | `""` |

## skill 추가하기

`skills/<name>/SKILL.md`를 만들고 YAML frontmatter를 넣습니다. 보조 파일은 같은 폴더(하위 폴더 포함)에 둡니다.

```markdown
---
name: refund-policy          # 폴더 이름과 같아야 함
description: Decide whether a refund request qualifies and how to process it.   # 필수
---

Look up the order first. Then follow checklist.md before issuing any refund.
```

- `mcp-server.py`는 `name`이 폴더 이름과 다르거나 `description`이 비어 있으면 시작할 때 오류를 냅니다.
- 점(`.`)으로 시작하는 파일과 `__pycache__`는 skill에서 제외됩니다.
- 파일은 서버가 시작할 때 한 번 읽으므로, skill을 바꾸면 서버를 재시작합니다.

## curl로 직접 호출하기

프로토콜 `2026-07-28`에서는 `initialize` 핸드셰이크와 세션이 없고, 요청마다 헤더와 `params._meta`를 함께 보냅니다.

```bash
URL=http://127.0.0.1:8019/mcp
META='"_meta":{
  "io.modelcontextprotocol/protocolVersion":"2026-07-28",
  "io.modelcontextprotocol/clientInfo":{"name":"curl","version":"1.0"},
  "io.modelcontextprotocol/clientCapabilities":{"extensions":{"io.modelcontextprotocol/skills":{}}}
}'
H=(-H 'Content-Type: application/json'
   -H 'Accept: application/json, text/event-stream'
   -H 'MCP-Protocol-Version: 2026-07-28')

curl -s -X POST $URL "${H[@]}" -H 'Mcp-Method: skills/list' \
  -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"skills/list\",\"params\":{$META}}"
```

- `Mcp-Method` 헤더는 본문의 `method`와 같아야 합니다.
- `resources/read`에는 `Mcp-Name` 헤더(본문의 `uri`와 같은 값)도 필요합니다.

`server/discover`, `skills/get`, `resources/read`, `resources/directory/read` 예제와 자주 만나는 오류는 [블로그 초안 3-4절](posts/skills-over-mcp-intro.md)에 있습니다.

## 클라이언트 연결 시 참고

- Codex(v0.172.0)에서는 `~/.codex/config.toml`에 `[mcp_servers.skills] url = "http://127.0.0.1:8019/mcp"`로 연결됩니다. 다만 `/skills` 메뉴에는 로컬 skill만 나오고, MCP로 제공한 skill은 일반 리소스로만 보입니다.
- 이 확장을 지원하는 클라이언트는 아직 많지 않습니다. 최신 현황은 [Extension Support Matrix](https://modelcontextprotocol.io/extensions/client-matrix)를 확인하세요.

## 참고 자료

- [SEP-2640: Skills Extension](https://modelcontextprotocol.io/seps/2640-skills-extension)
- [Skills – Model Context Protocol](https://modelcontextprotocol.io/extensions/skills/overview)
- [modelcontextprotocol/ext-skills](https://github.com/modelcontextprotocol/ext-skills)
- [FastMCP: Skills over MCP](https://gofastmcp.com/docs/servers/skills)
