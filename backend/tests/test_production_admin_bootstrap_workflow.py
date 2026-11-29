from pathlib import Path


def test_bootstrap_workflow_keeps_manual_and_secret_safeguards() -> None:
    workflow_path = Path(__file__).parents[2] / ".github/workflows/production-admin-bootstrap.yml"
    workflow = workflow_path.read_text(encoding="utf-8")
    inputs = workflow.split("  inputs:\n", maxsplit=1)[1].split("\npermissions:", maxsplit=1)[0]

    assert workflow.count("workflow_dispatch:") == 1
    assert "  push:" not in workflow
    assert "  pull_request:" not in workflow
    assert "confirmation:" in inputs
    assert "CREATE_PRODUCTION_ADMIN" in inputs
    assert 'if [ "$CONFIRMATION" != "CREATE_PRODUCTION_ADMIN" ]' in workflow
    assert "admin_name:" in inputs
    assert "admin_email:" in inputs
    assert "PORTSYNC_ADMIN_PASSWORD" not in inputs
    assert "permissions:\n  contents: read" in workflow
    assert "runs-on: ubuntu-24.04" in workflow
    assert 'python-version: "3.12.8"' in workflow
    assert "cancel-in-progress: false" in workflow
    assert "${{ secrets.RENDER_DATABASE_URL }}" in workflow
    assert "${{ vars.RENDER_DATABASE_HOST }}" in workflow
    assert "${{ secrets.PORTSYNC_ADMIN_PASSWORD }}" in workflow
    assert 'if [ -z "$PORTSYNC_ADMIN_PASSWORD" ]' in workflow
    assert "python -m app.core.production_database_target" in workflow
    assert 'python -m app.create_admin --name "$ADMIN_NAME" --email "$ADMIN_EMAIL"' in workflow
    assert "--password" not in workflow
    assert "set -x" not in workflow
    assert "alembic" not in workflow
    assert "app.seed" not in workflow
    assert "set +x" in workflow
