"""Study schedule, templates and original response parser. Offline by default."""
import hashlib
import json
import math
import random
import re

PROTOCOLS = ("mqtt", "modbus", "daap")


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def validate(cfg):
    if not cfg["model"].strip():
        raise ValueError("A model ID is required")
    names = cfg["protocols"]
    temps = cfg["temperatures"]
    if not names or len(set(names)) != len(names) or not set(names) <= set(PROTOCOLS):
        raise ValueError("Choose distinct protocols from mqtt, modbus, daap")
    if not temps or len(set(temps)) != len(temps) or not all(math.isfinite(x) and 0 <= x <= 2 for x in temps):
        raise ValueError("Specify non-duplicate temperatures in [0,2]")
    for key in ("repeats", "max_api_calls", "max_format_retries", "max_transport_retries", "order_seed", "llm_seed"):
        if type(cfg[key]) is not int or cfg[key] < 0:
            raise ValueError(f"Invalid nonnegative integer for {key}")
    if not 1 <= cfg["repeats"] <= 1000 or cfg["max_api_calls"] < 1 or cfg["timeout_seconds"] <= 0:
        raise ValueError("Invalid repeat count, call cap or timeout")
    if not 0 <= cfg["summary_temperature"] <= 2:
        raise ValueError("Invalid summary temperature")


def make_schedule(cfg):
    """Each block contains each experimental condition once, in a seeded shuffle."""
    validate(cfg)
    groups = [(p, t, cfg["llm_seed"]) for p in cfg["protocols"] for t in cfg["temperatures"]]
    if cfg["mqtt_unseeded_control"] and "mqtt" in cfg["protocols"] and 0.5 in cfg["temperatures"]:
        groups.append(("mqtt", 0.5, None))
    jobs = []
    rng = random.Random(cfg["order_seed"])
    for repeat in range(1, cfg["repeats"] + 1):
        for protocol, temp, seed in rng.sample(groups, len(groups)):
            kind = "unseeded" if seed is None else "fixed"
            group = f"{protocol}_t{float(temp)}_{kind}"
            jobs.append({"id": f"{group}_r{repeat:02d}", "block": repeat, "group": group,
                         "protocol": protocol, "temperature": float(temp), "seed": seed})
    return jobs


def render(snapshot, stage, *, summary=None, states=None, outline=None):
    args = {"@@SUMMARY@@": summary, "@@OUTLINE@@": outline}
    if states is not None:
        args.update({"@@STATES@@": "\n".join(states), "@@EXAMPLE@@": json.dumps(states[:3])})

    def fill(match):
        value = args[match[0]]
        if not isinstance(value, str):
            raise ValueError("Missing template value " + match[0])
        return value

    return [{"role": m["role"], "content": re.sub(r"@@[A-Z]+@@", fill, m["content"])}
            for m in snapshot["messages"][stage]]


def payload(cfg, messages, temperature, seed):
    request = {"model": cfg["model"], "messages": messages, "temperature": temperature}
    if seed is not None:
        request["seed"] = seed
    return request


class FormatError(ValueError):
    pass


def parse(stage, content, snapshot):
    """Only consume text and JSON. Keep raw contents separately for auditing."""
    if not isinstance(content, str) or not content.strip():
        raise FormatError("empty_response")
    if stage == "summary":
        return content
    s = content.strip().lstrip("\ufeff")
    match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", s, re.S | re.I)
    if match:
        s = match[1]
    try:
        value = json.loads(s)
    except (ValueError, RecursionError):
        raise FormatError("invalid_json") from None
    if stage == "selection":
        if not isinstance(value, list) or not value:
            raise FormatError("expected_nonempty_array")
        if not all(isinstance(item, dict) and isinstance(item.get("select"), str) for item in value):
            raise FormatError("missing_select")
        names = [item["select"] for item in value]
        if not set(names) <= set(snapshot["candidates"]):
            raise FormatError("out_of_vocabulary")
        if len(set(names)) != len(names):
            raise FormatError("duplicate_state")
        if len(names) != snapshot["selection_size"]:
            raise FormatError("wrong_count")
        if any(not isinstance(x.get("reason"), str) or not x["reason"].strip() for x in value):
            raise FormatError("missing_reason")
        if any(set(x) != {"select", "reason"} for x in value):
            raise FormatError("unexpected_field")
        return names
    key = {"outline": "prompt", "model": "code"}[stage]
    if not isinstance(value, dict) or not isinstance(value.get(key), str) or not value[key].strip():
        raise FormatError("missing_" + key)
    return value[key]
