"""Every environment variable that ``backend/`` reads reaches the server (feature 0147).

A deploy replaces the server's ``.env``, so a variable that ``deploy.yml`` does not
write is empty in production although the code reads it (PR #70, PR #88). The test
runs the script from ``deploy.yml`` that writes the file and compares the result
with the variables that the code reads. Other names for ``os.environ`` are not followed.
"""

import ast
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND = REPO_ROOT / "backend"
ENV_PATH = "/tmp/day-forge.env"

# Development tools that never run on the server.
DEV_SCRIPTS = re.compile(r"^scripts/(__init__|seed_\w+|\w+_server|chat_request_proxy)\.py$")

# Reads whose name is a parameter: the callers pass it as ``env_key="NAME"``.
INDIRECT_READS = {("ai/llm_config.py", "env_key")}

# Not set in production: the default in the code is the wanted value.
DEFAULT_IS_ENOUGH = {
    "ANALYTICS_STREAK_THRESHOLD",
    "ANALYTICS_STREAK_WINDOW_DAYS",
    "CALDAV_CACHE_TTL_SECONDS",
    "CALDAV_CONNECT_RATE_LIMIT_PER_HOUR",
    "CALDAV_DEFAULT_BASE_URL",
    "CALDAV_REQUEST_TIMEOUT",
    "CATEGORY_MUTATION_RATE_LIMIT_PER_HOUR",
    "FRONTEND_BUILD_DIR",
    "GOOGLE_CACHE_TTL_SECONDS",
    "GOOGLE_CALENDAR_API_BASE",
    "GOOGLE_OAUTH_AUTH_URI",
    "GOOGLE_OAUTH_SCOPE",
    "GOOGLE_OAUTH_TOKEN_URI",
    "GOOGLE_REQUEST_TIMEOUT",
    "HABITICA_BASE_URL",
    "HABITICA_CACHE_TTL_SECONDS",
    "HABITICA_CONNECT_RATE_LIMIT_PER_HOUR",
    "HABITICA_REQUEST_TIMEOUT",
    "HABIT_REWARD_BASE_URL",
    "HABIT_REWARD_REQUEST_TIMEOUT",
    "LLM_CHAT_MAX_ASK_CHARS",
    "LLM_CHAT_MAX_TOKENS",
    "LLM_CHAT_MAX_TOTAL_CHARS",
    "LLM_CHAT_MAX_TURNS",
    "LLM_CHAT_RATE_LIMIT_PER_HOUR",
    "LLM_DRAFT_CAPTURE_PROMPT_PATH",
    "LLM_DRAFT_MAX_TOKENS",
    "LLM_DRAFT_RATE_LIMIT_PER_HOUR",
    "LLM_DRAFT_REQUEST_TIMEOUT",
    "LLM_HISTORY_DAYS",
    "LLM_MAX_COMMAND_CHARS",
    "LLM_MAX_EXPLANATION_CHARS",
    "LLM_REQUEST_TIMEOUT",
    "TODOIST_BASE_URL",
    "TODOIST_CACHE_TTL_SECONDS",
    "TODOIST_CONNECT_RATE_LIMIT_PER_HOUR",
    "TODOIST_REQUEST_TIMEOUT",
    "WHOOP_REQUEST_TIMEOUT",
}
# These never have a useful default: unset means a feature that is silently off.
SENSITIVE = re.compile(r"_(KEY|SECRET|PASSWORD|TOKEN|CLIENT_ID|REDIRECT_URI)$")


def _last_name(node):
    return getattr(node, "attr", getattr(node, "id", None))


def env_reads(source):
    """Return ``(names, unnamed)``: variables read, and name expressions that are not text."""
    keys = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            on_environ = _last_name(getattr(node.func, "value", None)) == "environ"
            if (on_environ and node.func.attr in {"get", "pop"}) or (
                _last_name(node.func) == "getenv"
            ):
                keys.append(node.args[0])
            keys += [k.value for k in node.keywords if k.arg == "env_key"]
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
            if _last_name(node.value) == "environ":
                keys.append(node.slice)
        elif isinstance(node, ast.Compare) and isinstance(node.ops[0], (ast.In, ast.NotIn)):
            if _last_name(node.comparators[0]) == "environ":
                keys.append(node.left)
    names = {key.value for key in keys if isinstance(key, ast.Constant)}
    return names, {ast.unparse(key) for key in keys if not isinstance(key, ast.Constant)}


def application_reads():
    """Map each file of the running application to the variables it reads."""
    reads = {}
    for path in sorted(BACKEND.rglob("*.py")):
        name = path.relative_to(BACKEND).as_posix()
        if name.startswith("tests/") or DEV_SCRIPTS.match(name):
            continue
        names, unnamed = env_reads(path.read_text())
        unknown = {(name, expression) for expression in unnamed} - INDIRECT_READS
        assert not unknown, f"name the variable as text, or list the read: {unknown}"
        if names:
            reads[name] = names
    return reads


def deployed_env_file(tmp_path):
    """Run the script in ``deploy.yml`` that writes ``.env``; return what it wrote."""
    workflow = yaml.safe_load((REPO_ROOT / ".github/workflows/deploy.yml").read_text())
    steps = [
        step
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
        if ENV_PATH in step.get("run", "")
    ]
    assert len(steps) == 1
    script = re.search(r"python3 <<'PY'\n(.*?)\n\s*PY\n", steps[0]["run"], re.DOTALL).group(1)
    target = tmp_path / "deploy.env"
    assert script.count(f'"{ENV_PATH}"') == 1
    script = textwrap.dedent(script).replace(f'"{ENV_PATH}"', repr(str(target)))
    # The unexpanded "${{ secrets.NAME }}" serves as the value: it shows its own source.
    subprocess.run(
        [sys.executable, "-c", script],
        env={"PATH": os.environ["PATH"], **{k: str(v) for k, v in steps[0]["env"].items()}},
        check=True,
    )
    return dict(line.split("=", 1) for line in target.read_text().splitlines())


def compose_services():
    compose = REPO_ROOT / "deployment/docker/docker-compose.yml"
    return yaml.safe_load(compose.read_text())["services"]


def container_env(name, services, env_file):
    """Variables set in every container that runs the file."""
    own = [s for s in services.values() if name in s.get("entrypoint", [])]
    # The habit_reward worker starts manage.py, so it loads the application too.
    runs_in = own or [services["web"], services["habit_reward"]]
    return set.intersection(*(
        set(s.get("environment", {})) | (set(env_file) if "env_file" in s else set())
        for s in runs_in
    ))


def test_every_variable_the_application_reads_is_set_in_production(tmp_path):
    services = compose_services()
    env_file = deployed_env_file(tmp_path)
    missing = {
        variable: name
        for name, variables in application_reads().items()
        for variable in variables - container_env(name, services, env_file)
    }
    forgotten = {k: v for k, v in missing.items() if k not in DEFAULT_IS_ENOUGH}
    assert not forgotten, (
        "write these to .env in .github/workflows/deploy.yml, or add them to "
        f"DEFAULT_IS_ENOUGH if production wants the default: {forgotten}"
    )
    stale = DEFAULT_IS_ENOUGH - set(missing)
    assert not stale, f"production sets these or nothing reads them; remove from the list: {stale}"


def test_a_secret_may_not_rely_on_its_default():
    assert not {name for name in DEFAULT_IS_ENOUGH if SENSITIVE.search(name)}


def test_deploy_takes_each_secret_from_the_github_secret_of_the_same_name(tmp_path):
    written = deployed_env_file(tmp_path)
    wrong = {
        name: value
        for name, value in written.items()
        if "secrets." in value and value != f"'${{{{ secrets.{name} }}}}'"
    }
    assert not wrong


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('os.environ.get("A", "")', ({"A"}, set())),
        ('os.environ["A"]', ({"A"}, set())),
        ('os.getenv("A")', ({"A"}, set())),
        ('"A" in environ', ({"A"}, set())),
        ('resolve(env_key="A")', ({"A"}, set())),
        ("os.environ.get(name)", (set(), {"name"})),
        ("resolve(env_key=NAME)", (set(), {"NAME"})),
        ('os.environ["A"] = "1"', (set(), set())),
        ('os.environ.setdefault("A", "1")', (set(), set())),
        ('settings.get("A")', (set(), set())),
    ],
)
def test_the_scan_itself(source, expected):
    assert env_reads(source) == expected
