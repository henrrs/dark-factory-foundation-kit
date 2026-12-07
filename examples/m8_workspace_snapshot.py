"""Controlled, credential-free repository snapshot for the OpenCode tool smoke."""

from io import BytesIO
import zipfile

from factory import Artifact, step


@step(
    id="engineering.workspace-snapshot-fixture",
    version="1.0.0",
    outputs=[Artifact("workspace", format="binary", semantic_type="WorkspaceArchive@1")],
)
def workspace_snapshot() -> bytes:
    archive = BytesIO()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as output:
        output.writestr("README.md", "# Controlled repository\n\nUpdate the TODO marker.\n")
        output.writestr("TODO.md", "TODO: add a short completion note.\n")
    return archive.getvalue()
