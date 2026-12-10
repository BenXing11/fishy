import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"


def readme() -> str:
    return README.read_text(encoding="utf-8")


def test_readme_exists_and_leads_with_the_name_and_tagline() -> None:
    text = readme()

    assert text.startswith("# Fishy?")
    assert "Wait, Check First" in text


def test_readme_discloses_the_third_party_model_call() -> None:
    # Hard rule 6: messages go to a third-party LLM, so the README has to say so.
    text = readme()

    assert "third-party" in text
    assert "Groq" in text
    assert "Gemini" in text
    assert "does not log your message" in text


def test_readme_credits_the_font_and_ships_its_licence() -> None:
    text = readme()
    licence = ROOT / "static" / "fonts" / "OFL.txt"
    inter = ROOT / "static" / "fonts" / "Inter-OFL.txt"

    assert "Noto Sans Tamil" in text
    assert "SIL Open Font License 1.1" in text
    assert licence.is_file()
    assert "SIL OPEN FONT LICENSE Version 1.1" in licence.read_text(encoding="utf-8")
    assert "Google" in licence.read_text(encoding="utf-8")

    assert "Inter" in text
    assert inter.is_file()
    assert "SIL OPEN FONT LICENSE Version 1.1" in inter.read_text(encoding="utf-8")


def test_readme_pattern_count_matches_the_knowledge_base() -> None:
    text = readme()
    count = len(
        json.loads((ROOT / "app" / "kb" / "scam_patterns.json").read_text(encoding="utf-8"))
    )
    stated = re.search(r"(\d+) India-specific patterns", text)

    assert stated is not None
    assert int(stated.group(1)) == count


def test_readme_points_at_the_final_report_that_exists() -> None:
    text = readme()

    assert "`eval/REPORT.md`" in text
    for relative in re.findall(r"`(eval/[^`]+\.md)`", text):
        assert (ROOT / relative).is_file(), relative


def test_readme_does_not_promise_certainty() -> None:
    text = readme()

    assert "not a guarantee" in text
    assert " will keep you safe" not in text
    assert "100% safe" not in text
