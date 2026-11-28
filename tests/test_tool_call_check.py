from carpool.extract import Record, check_from_spec

SPEC = [{"name": "area", "parameters": {"type": "dict", "required": ["base", "height"],
         "properties": {"base": {"type": "integer"}, "height": {"type": "float"}, "unit": {"type": "string"}}}}]
REC = Record("r", "text", {"function": SPEC})
chk = check_from_spec({"type": "tool_call"})


def test_valid_call():
    assert chk(REC, {"name": "area", "arguments": {"base": 10, "height": 5}}) is None
    assert chk(REC, {"name": "area", "arguments": {"base": 10, "height": 5.5, "unit": "cm"}}) is None


def test_rejections():
    assert "not one of" in chk(REC, {"name": "volume", "arguments": {}})
    assert "missing required" in chk(REC, {"name": "area", "arguments": {"base": 1}})
    assert "unknown parameter" in chk(REC, {"name": "area", "arguments": {"base": 1, "height": 2, "depth": 3}})
    assert "should be integer" in chk(REC, {"name": "area", "arguments": {"base": "10", "height": 5}})
    assert "should be integer" in chk(REC, {"name": "area", "arguments": {"base": True, "height": 5}})
    assert "must be an object" in chk(REC, {"name": "area", "arguments": "x"})
