"""Create a project-local Codex configuration using this Python interpreter."""
import json
from pathlib import Path
import sys
import tomllib


ROOT = Path(__file__).resolve().parents[1]


def settings():
    return {
        "command": sys.executable,
        "args": ["-X", "utf8", str(ROOT / "工具" / "mo_agent.py"), "serve"],
        "cwd": str(ROOT),
        "startup_timeout_sec": 30,
        "tool_timeout_sec": 1340,
    }


def configure():
    path = ROOT / ".codex" / "config.toml"
    cfg = settings()
    block = "[mcp_servers.mo336]\n" + "".join(
        f"{key} = {json.dumps(value, ensure_ascii=False)}\n" for key, value in cfg.items()
    )
    path.parent.mkdir(exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as f:
            f.write(block)
    except FileExistsError:
        previous = tomllib.loads(path.read_text("utf-8-sig")).get("mcp_servers", {}).get("mo336", {})
        if any(previous.get(k) != v for k, v in cfg.items()):
            raise SystemExit(f"已保留 {path}，请手动合并或更新以下配置段。\n{block}")
    print(f"mo336  已配置 {path}")


if __name__ == "__main__":
    configure()
