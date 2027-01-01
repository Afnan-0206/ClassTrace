"""Delete one saved recording from the local SQLite installation (stop API first)."""
import argparse
import sqlite3
import uuid
from pathlib import Path


def delete_local_recording(db_path: Path, audio_dir: Path, lecture_id: str, owner_id: str | None = None) -> bool:
    lecture_id = str(uuid.UUID(lecture_id))
    connection = sqlite3.connect(db_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT filename,status,owner_id FROM lectures WHERE id=?", (lecture_id,)).fetchone()
            if row and owner_id is not None and row[2] != owner_id:
                return False
            if not row:
                return False
            if row[1] in ("PENDING", "PROCESSING"):
                raise RuntimeError("Wait for transcription or resolve the stopped job first.")
            # Never follow filenames outside this recording's controlled storage.
            name = Path(row[0]).name
            if name != row[0] or not (name == lecture_id + ".wav" or name == "raw_live_" + lecture_id + ".webm"):
                raise RuntimeError("Not a supported live recording; use a reviewed administrator workflow.")
            for filename in {name, "raw_live_" + lecture_id + ".webm"}:
                (audio_dir / filename).unlink(missing_ok=True)
            for table in ("lecture_embeddings", "transcript_segments", "processing_jobs"):
                connection.execute(f"DELETE FROM {table} WHERE lecture_id=?", (lecture_id,))
            connection.execute("DELETE FROM lectures WHERE id=?", (lecture_id,))
        return True
    finally:
        connection.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lecture_id")
    parser.add_argument("--confirm", action="store_true", help="Confirm intentional permanent deletion")
    args = parser.parse_args()
    if not args.confirm:
        parser.error("Stop the API and use --confirm to delete the chosen recording.")
    from backend.app.config import settings, STORAGE_DIR, AUDIO_STORAGE_DIR
    if settings.is_supabase_configured:
        parser.error("This workflow is local-only; do not operate on a configured cloud database.")
    if not (STORAGE_DIR / "classtrace.db").is_file():
        parser.error("Local database not found.")
    print("Local storage deleted; any provider or backup copies are not verified deleted." if delete_local_recording(STORAGE_DIR / "classtrace.db", AUDIO_STORAGE_DIR, args.lecture_id) else "Recording not found.")
