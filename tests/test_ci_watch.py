import json

import pytest

import ci_watch


class FakeGitHub:
    """Answers the four GitHub routes ci_watch reads."""

    def __init__(self):
        self.repos = {}

    def add(self, repo, runs, state="active", job="deploy", step="Deploy Worker", jobs=None):
        jobs = jobs if jobs is not None else [
            {"name": job, "conclusion": "failure", "steps": [{"name": step, "conclusion": "failure"}]}]
        self.repos[repo] = {"runs": runs, "state": state, "jobs": jobs}

    def __call__(self, path):
        if path.startswith("/user/repos"):
            return [{"full_name": "me/" + n, "name": n, "default_branch": "main",
                     "archived": False} for n in self.repos]
        repo = self.repos[path.split("/")[3]]
        if path.endswith("/jobs?per_page=100"):
            return {"jobs": repo["jobs"]}
        if "/runs?" in path:
            return {"workflow_runs": [
                {"id": 1, "conclusion": c, "event": "push", "html_url": "https://x/run",
                 "created_at": "2026-12-01T00:00:00Z"} for c in repo["runs"]]}
        return {"workflows": [{"id": 7, "name": "CI", "state": repo["state"]}]}


@pytest.fixture
def github():
    return FakeGitHub()


@pytest.fixture
def mail():
    sent = []

    def send(subject, body):
        sent.append((subject, body))
        return True

    send.sent = sent
    return send


def test_a_newly_red_workflow_sends_one_email_naming_stage_and_impact(github, mail, tmp_path):
    github.add("Widget_App", ["failure"])
    ci_watch.run(github, mail, tmp_path / "state.json")
    subject, body = mail.sent[0]
    assert subject == "[DOWN] widget-app health — deploy failed"
    assert "Deploy Worker" in body
    assert "half-updated" in body
    assert "https://x/run" in body


def test_still_red_stays_quiet(github, mail, tmp_path):
    github.add("widget", ["failure"])
    ci_watch.run(github, mail, tmp_path / "state.json")
    ci_watch.run(github, mail, tmp_path / "state.json")
    assert len(mail.sent) == 1


def test_recovery_sends_ok_and_clears_the_pending_list(github, mail, tmp_path):
    state = tmp_path / "state.json"
    github.add("widget", ["failure"])
    ci_watch.run(github, mail, state)
    github.add("widget", ["success", "failure"])
    ci_watch.run(github, mail, state)
    assert mail.sent[1][0] == "[OK] widget health — fixed"
    assert json.loads(state.read_text())["red"] == {}


def test_a_cancelled_run_does_not_count_as_fixed(github, mail, tmp_path):
    state = tmp_path / "state.json"
    github.add("widget", ["failure"])
    ci_watch.run(github, mail, state)
    github.add("widget", ["cancelled"])
    ci_watch.run(github, mail, state)
    assert len(mail.sent) == 1
    assert len(json.loads(state.read_text())["red"]) == 1


def test_several_new_failures_share_one_email(github, mail, tmp_path):
    github.add("one", ["failure"])
    github.add("two", ["failure"])
    ci_watch.run(github, mail, tmp_path / "state.json")
    assert [s for s, _ in mail.sent] == ["[DOWN] ci-watch health — 2 workflows red"]


def test_an_unsent_email_is_retried_next_run(github, mail, tmp_path):
    state = tmp_path / "state.json"
    github.add("widget", ["failure"])
    with pytest.raises(RuntimeError):
        ci_watch.run(github, lambda s, b: False, state)
    ci_watch.run(github, mail, state)
    assert len(mail.sent) == 1


def test_a_schedule_github_switched_off_is_pending_even_if_last_run_passed(github, mail, tmp_path):
    github.add("widget", ["success"], state="disabled_inactivity")
    ci_watch.run(github, mail, tmp_path / "state.json")
    assert mail.sent[0][0] == "[DOWN] widget health — schedule off"


def test_a_workflow_disabled_on_purpose_is_ignored(github, mail, tmp_path):
    github.add("widget", ["failure"], state="disabled_manually")
    ci_watch.run(github, mail, tmp_path / "state.json")
    assert mail.sent == []


@pytest.mark.parametrize("job, step, event, expected", [
    ("deploy", "Run npm test", "push", "test"),
    ("deploy", "Deploy Worker", "push", "deploy"),
    ("unit tests", "Production smoke test", "push", "verify-live"),
    ("deploy", "confirm the live build stamp", "push", "verify-live"),
    ("the client actually boots", "boot the client in a browser", "push", "smoke"),
    ("lint and format", "Run pnpm/action-setup@v4", "push", "lint"),
    ("warm-cache", "Warm the latest cache", "schedule", "scheduled job"),
])
def test_stage_comes_from_the_failed_step_then_the_job(job, step, event, expected):
    assert ci_watch.stage(job, step, event) == expected


def test_a_new_failure_is_not_listed_twice(github, mail, tmp_path):
    github.add("widget", ["failure"])
    ci_watch.run(github, mail, tmp_path / "state.json")
    assert "Also still red" not in mail.sent[0][1]


def test_older_failures_are_repeated_under_a_new_one(github, mail, tmp_path):
    state = tmp_path / "state.json"
    github.add("old", ["failure"])
    ci_watch.run(github, mail, state)
    github.add("new", ["failure"])
    ci_watch.run(github, mail, state)
    assert "Also still red: 1\n  old: deploy failed" in mail.sent[1][1]


def test_the_api_serves_the_red_list(client, tmp_home):
    assert client.get("/ci").json() == {"checked_at": None, "red": {}}
    folder = tmp_home / ".config" / "ci-watch"
    folder.mkdir(parents=True)
    stored = {"checked_at": "2026-12-01T00:00:00+00:00", "red": {"w/7": {"repo": "w"}}}
    (folder / "state.json").write_text(json.dumps(stored))
    assert client.get("/ci").json() == stored


def test_a_run_that_never_started_is_not_reported_as_a_code_failure(github, mail, tmp_path):
    github.add("widget", ["failure"], jobs=[{"name": "test", "conclusion": "cancelled", "steps": []}])
    ci_watch.run(github, mail, tmp_path / "state.json")
    subject, body = mail.sent[0]
    assert subject == "[DOWN] widget health — never started"
    assert "No step ran" in body
