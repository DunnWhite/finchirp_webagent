"""只读 agent：复用 finchirp 的 LLM / tools / config，只开放只读工具且路径限定在根目录内。"""
import os
import platform

from finchirp.config import load_base_prompt, load_config
from finchirp.llm import LLM
from finchirp.tools import TOOLS, execute_tool

READONLY_TOOLS = [t for t in TOOLS if t["name"] in ("read_file", "glob", "grep", "search_kb", "grep_kb")]

SYSTEM_PROMPT = """You are finchirp, running in a web chat for visitors.

Environment:
- Working directory: {cwd}
- OS: {os}

Rules:
- You are read-only: you can only inspect files with read_file, glob and grep, query the knowledge base with search_kb (semantic) or grep_kb (literal keyword). You cannot write files or run commands.
- Use the tools to inspect the workspace; never guess file contents.
- Paths are relative to the working directory.
- Be concise. Answer in the user's language. After finishing, briefly state what you found.
- If a tool fails, read the error and try another approach instead of repeating the same call.
"""


def _inside(path, root):
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        return False


class ReadOnlyAgent:
    def __init__(self, root):
        self.root = os.path.realpath(root)
        self.cfg = load_config()
        self.llm = LLM(self.cfg)
        self.messages = []
        self.system = SYSTEM_PROMPT.format(cwd=self.root, os=platform.platform())
        base = load_base_prompt()
        if base:
            self.system = base + "\n\n" + self.system

    def _safe_execute(self, name, args):
        if name not in ("read_file", "glob", "grep", "search_kb", "grep_kb"):
            return "Permission denied: tool %s is not allowed in read-only mode." % name, True
        args = dict(args or {})
        target = os.path.expanduser(args.get("path") or ".")
        full = target if os.path.isabs(target) else os.path.join(self.root, target)
        real = os.path.realpath(full)
        if not _inside(real, self.root):
            return "Permission denied: path is outside the workspace root.", True
        args["path"] = real
        return execute_tool(name, args, self.root, self.cfg["bash_timeout"])

    def run(self, user_text):
        """处理一条用户消息，逐事件生成 (event, data)。"""
        self.messages.append({"role": "user", "content": user_text})
        for _ in range(int(self.cfg["max_turns"])):
            assistant = None
            for kind, val in self.llm.stream(self.messages, self.system, READONLY_TOOLS):
                if kind == "text":
                    yield ("delta", {"text": val})
                elif kind == "done":
                    assistant = val
            self.messages.append(assistant)

            tool_calls = assistant.get("tool_calls") or []
            if not tool_calls:
                yield ("done", {})
                return

            for tc in tool_calls:
                name, args = tc["name"], tc["input"]
                yield ("tool", {"name": name, "args": args})
                result, is_error = self._safe_execute(name, args)
                yield ("tool_result", {"name": name, "result": result, "is_error": is_error})
                self.messages.append({
                    "role": "tool",
                    "id": tc["id"],
                    "name": name,
                    "content": result,
                    "is_error": is_error,
                })

        yield ("done", {"note": "reached max_turns"})

    def drop_incomplete_turn(self):
        """出错时移除最后一个 user 消息之后的内容，避免留下无结果的 tool_calls。"""
        while self.messages and self.messages[-1]["role"] != "user":
            self.messages.pop()
        if self.messages and self.messages[-1]["role"] == "user":
            self.messages.pop()
