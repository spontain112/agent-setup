"""What OKF validate needs on a target, for the steps that wire it into an
agent: the hook's file name, and the report of what it is missing."""
import json
import os
import subprocess

SCRIPT = "okf_validate.py"
OVERRIDE_VARIABLE = "AGENT_SETUP_OKF_VALIDATOR"
REPORTED_AS = "OKF validate"


def report_needs(ctx):
    """Ask the hook itself, run by the recorded interpreter, what it would
    use here, so the installer and the hook cannot disagree."""
    try:
        result = subprocess.run(
            [ctx.python, str(ctx.repo / "hooks" / SCRIPT), "--status"],
            capture_output=True, text=True, timeout=30,
        )
        status = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        ctx.inactive(REPORTED_AS, "the hook could not be asked what it needs (%r)" % (error,))
        return
    if not status.get("validator"):
        override = os.environ.get(OVERRIDE_VARIABLE)
        if override:
            ctx.inactive(REPORTED_AS, "%s names %s, which is not a file" % (OVERRIDE_VARIABLE, override))
        else:
            ctx.inactive(
                REPORTED_AS,
                "no validator found; install the okf-generate skill in the shared skills folder "
                "or set %s to the path of its validate.py" % OVERRIDE_VARIABLE,
            )
    if not status.get("yaml"):
        ctx.inactive(REPORTED_AS, "PyYAML is not installed for %s" % ctx.python)
