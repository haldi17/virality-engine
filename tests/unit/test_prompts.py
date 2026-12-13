"""Prompt files: every version loads, and {{slots}} live only in the rendered '# user' part."""

from pathlib import Path

import pytest

from ve.ai import prompts

# Retired versions kept unedited for the record; the guard refuses them on purpose.
RETIRED_BAD = {"s04/ideas@1": "{{persona}} in system text (fixed in @2)"}


def _ids() -> list:
    out = []
    for p in sorted(prompts.PROMPT_DIR.rglob("*@*.md")):
        pid = f"{p.parent.name}/{p.stem}"
        if pid in RETIRED_BAD:
            out.append(pytest.param(pid, marks=pytest.mark.xfail(
                raises=prompts.PromptError, strict=True, reason=RETIRED_BAD[pid])))
        else:
            out.append(pid)
    return out


@pytest.mark.parametrize("prompt_id", _ids())
def test_every_prompt_loads(prompt_id: str) -> None:
    prompts.load(prompt_id)


def test_slot_in_system_is_refused(tmp_path: Path) -> None:
    d = tmp_path / "s99"
    d.mkdir()
    (d / "x@1.md").write_text("---\nrole: judge\noutput_schema: {type: object}\n---\n"
                              "# system\nBe {{persona}}.\n# user\n{{data}}\n", encoding="utf-8")
    with pytest.raises(prompts.PromptError, match="only work in '# user'"):
        prompts.load("s99/x@1", tmp_path)


def test_ideas_persona_reaches_the_worker() -> None:
    p = prompts.load("s04/ideas@2")
    user = p.render_user(brief="b", families="f", outliers="o", n=25, generators="g",
                         n_experiment=0, batch_no=1, focus_families="x", persona="data journalist")
    assert "data journalist" in user and "{{" not in user + p.system
