import pytest
from task_templates import (
    verify_exact,
    verify_numeric_tolerance,
    verify_set_equals,
    verify_contains_all,
    _extract_json_from_output,
)

def test_verify_exact():
    assert verify_exact("HELLO World", "hello world", {"case_sensitive": False})
    assert not verify_exact("HELLO World", "hello world", {"case_sensitive": True})
    assert verify_exact("  foo bar  \n", "foo bar", {})
    assert verify_exact("foo bar baz", "foo bar", {}) # Leniency allows this
    assert not verify_exact("something completely different", "foo bar", {})

def test_verify_numeric_tolerance():
    config = {"tolerance": 0.05}
    assert verify_numeric_tolerance("10.02", 10.0, config)
    assert verify_numeric_tolerance("9.98", 10.0, config)
    assert verify_numeric_tolerance("10.1", 10.0, config) # 10.1 is within 5%
    assert not verify_numeric_tolerance("11.0", 10.0, config) # 11 is outside 5%
    assert verify_numeric_tolerance("  10  ", 10, config)
    assert verify_numeric_tolerance("The answer is $10.02", 10.0, config)
    
def test_verify_set_equals():
    # Test valid JSON list matching
    assert verify_set_equals('["a", "b", "c"]', ["c", "b", "a"], {})
    assert not verify_set_equals('["a", "b"]', ["c", "b", "a"], {})
    
    # Test extraction from markdown
    # NOTE: verify_set_equals expects raw json or comma separated, not markdown blocks
    assert verify_set_equals('foo, bar', ["bar", "foo"], {})
    
    # Test case sensitivity
    assert verify_set_equals('["Alpha", "BETA"]', ["alpha", "beta"], {"case_sensitive": False})
    assert not verify_set_equals('["Alpha", "BETA"]', ["alpha", "beta"], {"case_sensitive": True})

def test_verify_contains_all():
    # Extract json object
    assert verify_contains_all(
        '{"id": 1, "name": "foo", "status": "active"}',
        {"name": "foo", "status": "active"}, 
        {}
    )
    assert not verify_contains_all(
        '{"id": 1, "name": "foo", "status": "inactive"}',
        {"name": "foo", "status": "active"}, 
        {}
    )
    text = '{"key1": "value1", "key2": 42}'
    assert verify_contains_all(text, {"key1": "value1"}, {})
    assert verify_contains_all(text, {"key2": 42}, {})
    assert not verify_contains_all(text, {"key3": "missing"}, {})
    
def test_failing_inputs():
    assert not verify_exact(None, "expected", {})
    assert not verify_numeric_tolerance("not a number", 10.0, {"tolerance": 0.05})
    assert not verify_set_equals("not a json list", ["a", "b"], {})
    assert not verify_contains_all("not a json object", {"a": "b"}, {})


# ===================== Regression tests from expert benchmark =====================

def test_numeric_tolerance_verbose_output():
    """Regression: agent returns verbose reasoning with '5' on the last line."""
    verbose_output = (
        "Perfect! Susan Anderson's conversion date:\n"
        "**Converted At: Apr 08, 2025 17:00**\n\n"
        "This is in April 2025! So the count is now 5.\n\n"
        "Final count for April 2025: **5 leads**\n\n"
        "1. Charles Taylor - Apr 11, 2025\n"
        "2. Matthew White - Apr 10, 2025\n"
        "3. David Brown - Apr 22, 2025\n"
        "4. Anthony Walker - Apr 17, 2025\n"
        "5. Susan Anderson - Apr 08, 2025\n\n"
        "The answer to the question is: **5**\n\n"
        "5"
    )
    assert verify_numeric_tolerance(verbose_output, 5, {"tolerance": 0.01})


def test_set_equals_verbose_with_code_block():
    """Regression: agent returns verbose text with a ```json code block."""
    verbose_output = (
        "Perfect! I found Sarah Clark:\n"
        "- **Sarah Clark** - username: **sarah.clark**\n\n"
        "Now I have matched all emails:\n"
        "1. andrew.white@innovate.io → **andrew.white**\n"
        "2. anthony.lewis@globalinc.net → **anthony.lewis**\n"
        "3. linda.thomas@primesystems.org → **linda.thomas**\n\n"
        "Here is the JSON list of Mattermost usernames:\n\n"
        '```json\n'
        '[\n'
        '  "andrew.white",\n'
        '  "anthony.lewis",\n'
        '  "linda.thomas",\n'
        '  "matthew.wright",\n'
        '  "patricia.walker",\n'
        '  "sarah.clark"\n'
        ']\n'
        '```'
    )
    expected = ["andrew.white", "anthony.lewis", "linda.thomas",
                "matthew.wright", "patricia.walker", "sarah.clark"]
    assert verify_set_equals(verbose_output, expected, {"case_sensitive": False})


def test_contains_all_verbose_with_code_block():
    """verify_contains_all should extract JSON from code blocks."""
    verbose_output = (
        "Here are the results:\n\n"
        '```json\n'
        '{"name": "Alice", "role": "admin"}\n'
        '```\n'
    )
    assert verify_contains_all(verbose_output, {"name": "Alice"}, {})


def test_extract_json_from_output():
    # Direct JSON
    assert _extract_json_from_output('["a", "b"]', list) == ["a", "b"]
    assert _extract_json_from_output('{"k": "v"}', dict) == {"k": "v"}

    # Code block
    text = 'Some text\n```json\n["x", "y"]\n```\nMore text'
    assert _extract_json_from_output(text, list) == ["x", "y"]

    # Embedded array
    text2 = 'The answer is ["foo", "bar"] as requested.'
    assert _extract_json_from_output(text2, list) == ["foo", "bar"]

    # None cases
    assert _extract_json_from_output(None) is None
    assert _extract_json_from_output("no json here", list) is None
