from mybot.app.agents_analyzer import LLMAnalysisResult, parse_analysis_response


def test_parse_analysis_response_extracts_sections():
    text = """
## PROJECT_OVERVIEW
- Frontend and backend application.

## COMMANDS
### Backend
```bash
pytest
```

## ARCHITECTURE
### Backend (`backend/`)
- **main.py** - backend API entry point

## WORKFLOWS
- Keep changes scoped to the relevant side.
- Do not edit generated files.
- Run `pytest` for backend changes.
"""

    result = parse_analysis_response(text)

    assert "Frontend and backend application." in result.project_overview
    assert "### Backend" in result.commands
    assert "main.py" in result.architecture
    assert "Do not edit generated files." in result.workflows
