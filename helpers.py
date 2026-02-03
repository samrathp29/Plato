import re
import json
from typing import Any

def extract_json_from_datagen_response(
    events: list[dict],
    debug: bool = False,
    require_record_keys: bool = True,
    expected_keys: set[str] | None = None,
) -> dict[str, Any] | None:
    """
    Extract JSON object from datagen agent response events.

    The agent may return JSON in a code block or as plain text.
    This function attempts to find and parse the JSON from the response.

    Args:
        events: List of event dicts from datagen session
        debug: Whether to print debug information
        require_record_keys: If True, only return JSON with 'matching'/'non_matching' keys.
                           If False, return any valid JSON dict.
        expected_keys: If provided, prioritize JSON that contains these keys.
    """
    if debug:
        print("\n  [DEBUG] === RAW EVENTS ===")
        for i, event in enumerate(events):
            event_type = event.get("type", "unknown")
            content = event.get("content", "")
            print(f"  [DEBUG] Event {i}: type={event_type}")
            if content:
                preview = content[:200] + "..." if len(content) > 200 else content
                print(f"  [DEBUG]   content: {preview}")

    # Collect all text content from events
    text_parts = []
    for event in events:
        content = event.get("content", "")
        if content:
            text_parts.append(content)

    full_text = "\n".join(text_parts)

    if debug:
        print(f"\n  [DEBUG] === COMBINED TEXT ({len(full_text)} chars) ===")

    if not full_text.strip():
        if debug:
            print("  [DEBUG] No text content found in events!")
        return None

    # Collect all valid JSON dicts from code blocks
    all_json_blocks = []
    json_block_pattern = r"```(?:json)?\s*\n?([\s\S]*?)\n?```"
    matches = re.findall(json_block_pattern, full_text)

    for match in matches:
        try:
            result = json.loads(match.strip())
            if isinstance(result, dict):
                all_json_blocks.append(result)
        except json.JSONDecodeError:
            continue

    if debug:
        print(f"  [DEBUG] Found {len(all_json_blocks)} JSON blocks in code fences")

    # Prioritize last events first (later responses are typically final/corrected)
    # Reverse the list so we check from the end
    all_json_blocks_reversed = list(reversed(all_json_blocks))

    # If expected_keys provided, find the JSON block that matches (searching from last)
    if expected_keys and all_json_blocks_reversed:
        for json_block in all_json_blocks_reversed:
            block_keys = set(json_block.keys())
            if block_keys & expected_keys:  # If any expected keys match
                if debug:
                    print(f"  [DEBUG] Found JSON block with matching keys: {block_keys & expected_keys}")
                return json_block
        if debug:
            print(f"  [DEBUG] No JSON block matched expected keys: {expected_keys}")

    # Otherwise, return last valid JSON based on require_record_keys
    for json_block in all_json_blocks_reversed:
        if not require_record_keys or ("matching" in json_block or "non_matching" in json_block):
            if debug:
                print("  [DEBUG] Successfully parsed JSON from code block (from last)!")
            return json_block

    # Try to find JSON object directly in text (fallback)
    # Search from the end to prioritize last JSON objects
    start_idx = full_text.rfind('{')
    if start_idx == -1:
        if debug:
            print("  [DEBUG] No '{' found in text!")
        return None

    # Find matching closing brace (searching forward from start_idx)
    brace_count = 0
    end_idx = -1
    for i in range(start_idx, len(full_text)):
        if full_text[i] == '{':
            brace_count += 1
        elif full_text[i] == '}':
            brace_count -= 1
            if brace_count == 0:
                end_idx = i + 1
                break

    if end_idx == -1:
        if debug:
            print("  [DEBUG] No matching '}' found!")
        return None

    json_str = full_text[start_idx:end_idx]
    try:
        result = json.loads(json_str)
        if isinstance(result, dict):
            if not require_record_keys or ("matching" in result or "non_matching" in result):
                if debug:
                    print("  [DEBUG] Successfully parsed JSON (from last)!")
                return result
        if debug:
            print("  [DEBUG] Found JSON but missing required keys")
        return None
    except json.JSONDecodeError as e:
        if debug:
            print(f"  [DEBUG] JSON parse error: {e}")
        return None

