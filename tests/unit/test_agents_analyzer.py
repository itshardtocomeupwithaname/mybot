from mybot.app.agents_analyzer import LLMAnalysisResult, parse_analysis_response


def test_parse_analysis_response_extracts_sections():
    text = """
## PROJECT_SUMMARY
Frontend and backend application.

## COMMANDS
### Backend
```bash
pytest
```

## ARCHITECTURE
### Backend (`backend/`)
- **main.py** - backend API entry point

## DOMAIN_CONCEPTS
- Order states follow a workflow.

## API_CONVENTIONS
- Responses use a success envelope.

## TESTING_PATTERNS
- Tests use pytest fixtures.

## CONVENTIONS
- Keep changes scoped to the relevant side.

## GOTCHAS
- Do not edit generated files.

## VERIFICATION_GUIDANCE
- Run `pytest` for backend changes.
"""

    result = parse_analysis_response(text)

    assert result.project_summary == "Frontend and backend application."
    assert "### Backend" in result.commands_raw
    assert "main.py" in result.architecture_raw
    assert result.domain_concepts == ["Order states follow a workflow."]
    assert result.api_conventions == ["Responses use a success envelope."]
    assert result.testing_patterns == ["Tests use pytest fixtures."]
    assert result.gotchas == ["Do not edit generated files."]
