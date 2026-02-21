import pytest
from task_templates import (
    verify_exact, 
    verify_numeric_tolerance, 
    verify_set_equals, 
    verify_contains_all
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
