from typing import Any

from pydantic import ValidationError

from securityvalley.memory import (
    Finding,
    MemoryUnavailableError,
    ReplayCheck,
    get_memory_session,
)
from securityvalley.tools.registry import register_tool


def _remember(finding: Finding) -> dict[str, Any]:
    """Keep a confirmed finding for the next assessment. The report stands even if this fails."""
    session = get_memory_session()
    if session is None:
        return {}
    try:
        saved = session.for_endpoint(finding.endpoint).save_finding(finding)
    except MemoryUnavailableError as e:
        return {"memory": f"Not saved to asset memory: {e}"}
    return {
        "memory": f"Saved as finding {saved.id}, status {saved.status}",
        "replayable": saved.check is not None,
    }


@register_tool(sandbox_execution=False)
def create_vulnerability_report(
    title: str,
    content: str,
    severity: str,
    category: str = "",
    endpoint: str = "",
    replay_check: dict[str, Any] | None = None,
) -> dict[str, Any]:
    validation_error = None
    if not title or not title.strip():
        validation_error = "Title cannot be empty"
    elif not content or not content.strip():
        validation_error = "Content cannot be empty"
    elif not severity or not severity.strip():
        validation_error = "Severity cannot be empty"
    else:
        valid_severities = ["critical", "high", "medium", "low", "info"]
        if severity.lower() not in valid_severities:
            validation_error = (
                f"Invalid severity '{severity}'. Must be one of: {', '.join(valid_severities)}"
            )

    check = None
    if not validation_error and replay_check:
        try:
            check = ReplayCheck.model_validate(replay_check)
        except ValidationError as e:
            problems = "; ".join(str(error["msg"]) for error in e.errors())
            validation_error = f"Invalid replay_check: {problems}"

    if validation_error:
        return {"success": False, "message": validation_error}

    try:
        from securityvalley.telemetry.tracer import get_global_tracer

        tracer = get_global_tracer()
        if tracer:
            report_id = tracer.add_vulnerability_report(
                title=title,
                content=content,
                severity=severity,
            )
            finding = Finding(
                title=title.strip(),
                severity=severity.lower(),
                details=content.strip(),
                category=category.strip(),
                endpoint=endpoint.strip(),
                check=check,
            )

            return {
                "success": True,
                "message": f"Vulnerability report '{title}' created successfully",
                "report_id": report_id,
                "severity": severity.lower(),
                **_remember(finding),
            }
        import logging

        logging.warning("Global tracer not available - vulnerability report not stored")

        return {  # noqa: TRY300
            "success": True,
            "message": f"Vulnerability report '{title}' created successfully (not persisted)",
            "warning": "Report could not be persisted - tracer unavailable",
        }

    except ImportError:
        return {
            "success": True,
            "message": f"Vulnerability report '{title}' created successfully (not persisted)",
            "warning": "Report could not be persisted - tracer module unavailable",
        }
    except (ValueError, TypeError) as e:
        return {"success": False, "message": f"Failed to create vulnerability report: {e!s}"}
