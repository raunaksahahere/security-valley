from typing import Any

from pydantic import ValidationError

from securityvalley.memory import (
    Finding,
    MemoryUnavailableError,
    ReplayCheck,
    cvss,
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


def _invalid(title: str, content: str, severity: str) -> str | None:
    if not title or not title.strip():
        return "Title cannot be empty"
    if not content or not content.strip():
        return "Content cannot be empty"
    if not severity or not severity.strip():
        return "Severity cannot be empty"
    valid_severities = ["critical", "high", "medium", "low", "info"]
    if severity.lower() not in valid_severities:
        return f"Invalid severity '{severity}'. Must be one of: {', '.join(valid_severities)}"
    return None


@register_tool(sandbox_execution=False)
def create_vulnerability_report(
    title: str,
    content: str,
    severity: str,
    category: str = "",
    endpoint: str = "",
    replay_check: dict[str, Any] | None = None,
    impact: str = "",
    remediation: str = "",
    cvss_vector: str = "",
) -> dict[str, Any]:
    validation_error = _invalid(title, content, severity)
    check = None
    if not validation_error and replay_check:
        try:
            check = ReplayCheck.model_validate(replay_check)
        except ValidationError as e:
            problems = "; ".join(str(error["msg"]) for error in e.errors())
            validation_error = f"Invalid replay_check: {problems}"

    if not validation_error and cvss_vector.strip():
        try:
            cvss.normalise(cvss_vector)
        except ValueError as e:
            validation_error = f"Invalid cvss_vector: {e}"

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
                impact=impact.strip(),
                remediation=remediation.strip(),
                cvss=cvss_vector.strip(),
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
