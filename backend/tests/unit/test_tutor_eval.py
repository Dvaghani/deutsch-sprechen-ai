"""Offline unit test running all 10 scripted scenarios in ``eval/tutor/scenarios.json``."""

import asyncio
import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

from app.settings import REPO_ROOT


def _load_eval_module() -> ModuleType:
    script_path = REPO_ROOT / "backend" / "scripts" / "tutor_eval.py"
    spec = importlib.util.spec_from_file_location("tutor_eval_script", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_all_tutor_eval_scenarios_pass_offline() -> None:
    mod = _load_eval_module()
    scenarios_path: Path = REPO_ROOT / "eval" / "tutor" / "scenarios.json"
    suite = mod.load_eval_suite(scenarios_path)
    assert len(suite.scenarios) == 11

    results = asyncio.run(mod.run_eval_suite(scenarios_path=scenarios_path, mode="fake"))
    assert len(results) == 11
    for result in results:
        assert result.passed, f"Scenario {result.scenario_id} failed: {result.failures}"


# Any: the eval script is loaded from a file path, so its types are not visible to mypy.
def _run_first_scenario_with_failing_llm(*, require_llm_reply: bool) -> Any:
    from app.adapters.content.files import read_content_dir
    from tests.fakes.llm import FakeLLMClient

    mod = _load_eval_module()
    suite = mod.load_eval_suite(REPO_ROOT / "eval" / "tutor" / "scenarios.json")
    report = read_content_dir(REPO_ROOT / "content")
    skills = [s.item for s in report.skills]
    all_bundles = [b.item for b in report.bundles]
    return asyncio.run(
        mod.run_scenario(
            suite.scenarios[0],
            lesson_id=suite.lesson_id,
            llm=FakeLLMClient({}),  # every call raises, so every turn falls back
            skills_list=skills,
            bundles_list=[b for b in all_bundles if b.lesson.lesson_id == suite.lesson_id],
            allowed_vocab=mod.build_allowed_vocab(skills, all_bundles, suite.lesson_id),
            valid_skill_ids=frozenset(s.skill_id for s in skills),
            require_llm_reply=require_llm_reply,
        )
    )


def test_live_mode_fails_a_turn_that_fell_back_to_a_scripted_line() -> None:
    result = _run_first_scenario_with_failing_llm(require_llm_reply=True)

    assert not result.passed
    assert any("scripted fallback" in f for f in result.failures)


def test_scenario_result_records_the_conversation() -> None:
    result = _run_first_scenario_with_failing_llm(require_llm_reply=False)

    transcript = result.transcript
    assert transcript
    assert all(learner and tutor for learner, tutor in transcript)
