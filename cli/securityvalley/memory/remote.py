"""Geniffy through the Security Valley API, for a signed-in CLI.

The CLI holds no Geniffy key. It sends each memory call to the API with the person's Clerk
token, and the API runs it against Geniffy, but only in that person's own spaces. Both ends
live here: `RemoteGeniffy` stands in for the SDK on the CLI, and `serve` runs a call on the API.
"""

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import httpx
from geniffy import GeniffyError, NotFoundError

from .assets import Asset


# What a CLI may ask for. Anything else is refused before it reaches Geniffy.
OPERATIONS = frozenset(
    {
        "files.put",
        "files.get",
        "files.list",
        "files.delete",
        "briefing",
        "search",
        "ask",
        "memories.add",
        "memories.correct",
        "export",
    }
)


def _plain(memory: Any) -> dict[str, Any]:
    return {"id": memory.id, "text": memory.text, "said_at": memory.said_at}


def serve(space: Any, operation: str, args: dict[str, Any]) -> Any:  # noqa: PLR0911
    """Run one call from a CLI on a Geniffy space the API has already checked is theirs."""
    if operation not in OPERATIONS:
        raise ValueError(f"Unknown operation {operation}")
    if operation == "files.put":
        space.files.put(str(args["path"]), str(args["text"]), labels=args.get("labels"))
        return {}
    if operation == "files.get":
        try:
            return {"text": space.files.get(str(args["path"])).text}
        except NotFoundError:
            return {"missing": True}
    if operation == "files.list":
        page = space.files.list(str(args.get("prefix", "/")), cursor=int(args.get("cursor", 0)))
        return {"files": [f.path for f in page.files], "next": page.next}
    if operation == "files.delete":
        space.files.delete(str(args["path"]))
        return {}
    if operation == "briefing":
        return {"text": str(space.briefing(cue=str(args["cue"])))}
    if operation == "search":
        found = space.search(str(args["query"]), limit=min(int(args.get("limit", 8)), 25))
        return {"memories": [_plain(m) for m in found]}
    if operation == "ask":
        answer = space.ask(str(args["question"]))
        return {"answer": str(answer), "memories": [_plain(m) for m in answer.memories]}
    if operation == "memories.add":
        source = space.memories.add(
            str(args["text"]),
            title=args.get("title"),
            external_id=args.get("external_id"),
            labels=args.get("labels"),
        )
        return {"id": str(source.id)}
    if operation == "memories.correct":
        space.memories.correct(int(args["memory_id"]), str(args["text"]))
        return {}
    return {"export": dict(space.export())}


class _Answer(SimpleNamespace):
    def __str__(self) -> str:
        return str(self.answer)


class _Files:
    def __init__(self, call: Callable[..., Any]) -> None:
        self._call = call

    def put(self, path: str, text: str, *, labels: Any = None) -> None:
        self._call("files.put", path=path, text=text, labels=labels)

    def get(self, path: str) -> Any:
        result = self._call("files.get", path=path)
        if result.get("missing"):
            raise NotFoundError("No such file", status=404)
        return SimpleNamespace(text=result["text"])

    def list(self, prefix: str = "/", *, cursor: int = 0) -> Any:
        result = self._call("files.list", prefix=prefix, cursor=cursor)
        return SimpleNamespace(
            files=[SimpleNamespace(path=path) for path in result["files"]], next=result["next"]
        )

    def delete(self, path: str) -> None:
        self._call("files.delete", path=path)


class _Memories:
    def __init__(self, call: Callable[..., Any]) -> None:
        self._call = call

    def add(self, text: str, **kwargs: Any) -> Any:
        return SimpleNamespace(id=self._call("memories.add", text=text, **kwargs)["id"])

    def correct(self, memory_id: int, text: str) -> None:
        self._call("memories.correct", memory_id=memory_id, text=text)


class RemoteSpace:
    def __init__(self, client: "RemoteGeniffy", name: str) -> None:
        self.name = name
        self._client = client
        self.files = _Files(self._call)
        self.memories = _Memories(self._call)

    def _call(self, operation: str, **args: Any) -> Any:
        return self._client.request(
            "memory", {"space": self.name, "operation": operation, "args": args}
        )

    def briefing(self, *, cue: str) -> str:
        return str(self._call("briefing", cue=cue)["text"])

    def search(self, query: str, *, limit: int = 8) -> list[Any]:
        found = self._call("search", query=query, limit=limit)["memories"]
        return [SimpleNamespace(**m) for m in found]

    def ask(self, question: str) -> Any:
        result = self._call("ask", question=question)
        return _Answer(
            answer=result["answer"], memories=[SimpleNamespace(**m) for m in result["memories"]]
        )

    def export(self) -> dict[str, Any]:
        return dict(self._call("export")["export"])


class RemoteGeniffy:
    """The part of the Geniffy SDK the memory package uses, sent to the Security Valley API."""

    def __init__(self, api_url: str, token: Callable[[], str], timeout: float = 60.0) -> None:
        self.api_url = api_url.rstrip("/")
        self._token = token
        self._http = httpx.Client(timeout=timeout)

    def request(self, path: str, body: dict[str, Any]) -> Any:
        try:
            response = self._http.post(
                f"{self.api_url}/api/cli/{path}",
                json=body,
                headers={"Authorization": f"Bearer {self._token()}"},
            )
        except httpx.HTTPError as e:
            raise GeniffyError(f"Security Valley could not be reached: {type(e).__name__}") from e
        if response.status_code == 401:
            raise GeniffyError("Your sign-in has ended. Run `securityvalley login` again.")
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", "")
            except ValueError:
                detail = ""
            raise GeniffyError(f"Security Valley answered {response.status_code}. {detail}".strip())
        return response.json()

    def space(self, name: str) -> RemoteSpace:
        return RemoteSpace(self, name)

    def forget_space(self, name: str) -> None:
        self.request("forget", {"space": name})

    def register(self, asset: Asset, action: str = "") -> None:
        """Tell the API which asset a space holds, so the website can list it."""
        self.request(
            "assets",
            {
                "identity": asset.identity,
                "kind": asset.kind,
                "base_url": asset.base_url,
                "space": asset.space,
                "action": action,
            },
        )
