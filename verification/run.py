"""One verification entry point. No credentials, shared state or external services."""

from pathlib import Path
import json
import re
import selectors
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_STEPS = (
    "calculate_statistics.py",
    "transform_csv/src/step.py",
    "generate_report.py",
    "summarize_document.py",
    "classify_requirements.py",
    "review_document.py",
    "quality_gate.py",
    "complexity_gate.py",
)


def check(*args, env=None):
    subprocess.run(args, cwd=ROOT, check=True, env=env)


def seed_reference_catalog(directory):
    """Publish the example library into the isolated browser acceptance store."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from factory.builder import build
    from factory.cli import _install_registration, _load
    from factory.packages import package_definition
    from studio.runner import StepRunner

    data = Path(directory) / "data"
    operator = Path(directory) / "operator"
    shutil.copytree(ROOT / "examples" / "generalized", operator)
    manifest = operator / "registry.json"
    components = [build(_load(ROOT / "examples" / "reference_steps" / path)) for path in REFERENCE_STEPS]
    for component in components:
        if component.implementation_spec and component.implementation_spec.get("kind") == "script":
            _install_registration(component, manifest)
    runner = StepRunner(data, implementation_manifest=manifest, automatic=False)
    try:
        for component in components:
            package = package_definition(component.definition, runner.implementations)
            runner.registry.publish(component.definition, package=package)
    finally:
        runner.close()
    return data, manifest


def browser():
    with tempfile.TemporaryDirectory(prefix="studio-e2e-") as directory:
        data, manifest = seed_reference_catalog(directory)
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "studio",
                "--port",
                "0",
                "--data",
                str(data),
                "--implementations",
                str(manifest),
            ],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            text=True,
        )
        failure = None
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stdout, selectors.EVENT_READ)
                if not selector.select(timeout=30):
                    raise TimeoutError("Step Studio startup did not announce its HTTP port")
                line = proc.stdout.readline()
            url = re.search(r"http://127.0.0.1:\d+", line)
            if not url:
                raise RuntimeError("HTTP service did not start")
            check("node", "verification/browser.mjs", url[0], sys.executable)
        except BaseException as exc:
            failure = exc
            raise
        finally:
            try:
                if proc.poll() is None:
                    proc.terminate()
                try:
                    proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
                    raise RuntimeError("Studio shutdown exceeded the grace window")
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as cleanup:
                if failure is None:
                    raise
                failure.add_note(f"Studio cleanup: {cleanup}")
            finally:
                proc.stdout.close()


if __name__ == "__main__":
    if sys.argv[1:] == ["--browser"]:
        browser()
    else:
        check(sys.executable, "verification/check_fixtures.py")
        check(sys.executable, "-m", "unittest", "discover", "-s", "verification/tests", "-v")
        check(sys.executable, "verification/explore.py")
        browser()
