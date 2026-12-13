"""Measure text exposed to the model. Requires tiktoken only in development."""
import json

import tiktoken

from review import aiviz_mcp, examples
import aiviz_hook


def count(value):
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return len(ENCODER.encode_ordinary(value))


ENCODER = tiktoken.get_encoding("o200k_base")


def measure():
    sizes = {
        "instructions": count(aiviz_mcp.INSTRUCTIONS),
        "tools": count(aiviz_mcp.TOOLS),
        "session start": count(aiviz_hook.START),
        "hook reminder fragment": count(aiviz_hook.SHOW),
        "120-file patch reminder": count(aiviz_hook.missing_files(
            [f"/w/s/samples/track_{i}.txt" for i in range(120)])),
    }
    for name, title, parts, ask in examples():
        sizes[name + " show"] = count({"title": title, "parts": parts})
        sizes[name + " ask"] = count(ask)
        if "common" not in ask:
            continue
        common = ask.pop("common")
        for option in ask["options"]:
            option["shows"] = {**common, **option["shows"]}
        sizes[name + " expanded ask"] = count(ask)
    return sizes


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
