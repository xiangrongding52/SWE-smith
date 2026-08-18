import ast

from swesmith.bug_gen.adapters.python import get_entities_from_file_py
def test_extracts_async_function(tmp_path):
    source = tmp_path / "agent.py"
    source.write_text(
        "async def on_before_action(ctx, action):\n"
        "    \"\"\"Prepare an action.\"\"\"\n"
        "    return await ctx.execute(action)\n"
    )
    entities = []

    get_entities_from_file_py(entities, str(source))

    assert len(entities) == 1
    entity = entities[0]
    assert entity.name == "on_before_action"
    assert entity.signature == "async def on_before_action(ctx, action)"
    assert entity.is_function
    assert ast.parse(entity.stub).body[0].__class__ is ast.AsyncFunctionDef
