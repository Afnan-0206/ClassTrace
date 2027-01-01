"""
ClassTrace Database Adapter
Supports Supabase PostgreSQL as primary production database, with an automatic
local SQLite engine when cloud storage is not configured. Never silently mix stores.
"""

import os
import json
import uuid
import sqlite3
import logging
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from backend.app.config import settings, STORAGE_DIR

logger = logging.getLogger("classtrace.db")

LOCAL_DB_PATH = STORAGE_DIR / "classtrace.db"


def is_status_placeholder(segment):
    text = segment.get("transcript", "")
    return text.startswith("Live lecture recording of ") and text.endswith(". Audio captured and stored successfully.")


class DatabaseAdapter:
    def __init__(self):
        self.use_supabase = settings.is_supabase_configured
        self.supabase_client = None

        if self.use_supabase:
            try:
                from supabase import create_client, Client
                key = settings.SUPABASE_SERVICE_ROLE_KEY
                if not key: raise RuntimeError('Cloud database writes require a service role key.')
                self.supabase_client: Client = create_client(settings.SUPABASE_URL, key)
                logger.info("Configured Supabase PostgreSQL client.")
            except Exception as e:
                logger.error("Failed to initialize the configured cloud database.")
                raise RuntimeError("Cloud database configuration is unavailable.") from e

        if not self.use_supabase:
            logger.info(f"Using local SQLite storage at {LOCAL_DB_PATH}")
            self._init_sqlite()

    def _init_sqlite(self):
        """Initialize local SQLite schema matching Supabase PostgreSQL tables."""
        conn = sqlite3.connect(str(LOCAL_DB_PATH))
        cursor = conn.cursor()

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS lectures (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            filename TEXT NOT NULL,
            audio_url TEXT NOT NULL,
            duration_seconds REAL DEFAULT 0.0,
            file_size_bytes INTEGER DEFAULT 0,
            status TEXT DEFAULT 'PENDING',
            language_detected TEXT,
            error_message TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS transcript_segments (
            id TEXT PRIMARY KEY,
            lecture_id TEXT NOT NULL,
            start_time REAL NOT NULL,
            end_time REAL NOT NULL,
            transcript TEXT NOT NULL,
            speaker TEXT,
            sequence_order INTEGER DEFAULT 0,
            FOREIGN KEY (lecture_id) REFERENCES lectures(id) ON DELETE CASCADE
        )
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS lecture_embeddings (
            id TEXT PRIMARY KEY,
            segment_id TEXT NOT NULL,
            lecture_id TEXT NOT NULL,
            embedding_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (segment_id) REFERENCES transcript_segments(id) ON DELETE CASCADE,
            FOREIGN KEY (lecture_id) REFERENCES lectures(id) ON DELETE CASCADE
        )
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS processing_jobs (
            job_id TEXT PRIMARY KEY,
            lecture_id TEXT NOT NULL,
            status TEXT NOT NULL,
            message TEXT,
            progress_percentage INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (lecture_id) REFERENCES lectures(id) ON DELETE CASCADE
        )
        """)

        # Upgrade local stores without assigning ownership to existing records.
        columns = {row[1] for row in cursor.execute("PRAGMA table_info(lectures)")}
        for name,kind in (("owner_id","TEXT"),("consent_recorded_at","TEXT"),("provider_submitted","INTEGER DEFAULT 0")):
            if name not in columns:
                cursor.execute(f"ALTER TABLE lectures ADD COLUMN {name} {kind}")

        cursor.execute("CREATE INDEX IF NOT EXISTS idx_segments_lecture_id ON transcript_segments(lecture_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_segments_timestamps ON transcript_segments(lecture_id, start_time)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_embeddings_lecture_id ON lecture_embeddings(lecture_id)")

        conn.commit()
        conn.close()

    def _get_sqlite_conn(self):
        conn = sqlite3.connect(str(LOCAL_DB_PATH))
        conn.row_factory = sqlite3.Row
        return conn

    # ------------------ LECTURE OPERATIONS ------------------

    async def create_lecture(self, lecture_data: Dict[str, Any]) -> Dict[str, Any]:
        lecture_id = lecture_data.get("id") or str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        
        record = {
            "id": lecture_id,
            "title": lecture_data["title"],
            "filename": lecture_data["filename"],
            "audio_url": lecture_data["audio_url"],
            "duration_seconds": float(lecture_data.get("duration_seconds", 0.0)),
            "file_size_bytes": int(lecture_data.get("file_size_bytes", 0)),
            "status": lecture_data.get("status", "PENDING"),
            "language_detected": lecture_data.get("language_detected"),
            "error_message": lecture_data.get("error_message"),
            "created_at": now,
            "updated_at": now,
            "owner_id": lecture_data.get("owner_id"),
            "consent_recorded_at": lecture_data.get("consent_recorded_at"),
            "provider_submitted": bool(lecture_data.get("provider_submitted",False))
        }

        if self.use_supabase and self.supabase_client:
            try:
                res = self.supabase_client.table("lectures").insert(record).execute()
                if not res.data: raise RuntimeError("Cloud database did not confirm lecture creation.")
                return res.data[0]
            except Exception as e:
                logger.error("Supabase create_lecture failed.")
                raise

        conn = self._get_sqlite_conn()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT OR REPLACE INTO lectures 
            (id, title, filename, audio_url, duration_seconds, file_size_bytes, status, language_detected, error_message, created_at, updated_at, owner_id, consent_recorded_at, provider_submitted)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            record["id"], record["title"], record["filename"], record["audio_url"],
            record["duration_seconds"], record["file_size_bytes"], record["status"],
            record["language_detected"], record["error_message"], record["created_at"], record["updated_at"], record["owner_id"], record["consent_recorded_at"], record["provider_submitted"]
        ))
        conn.commit()
        conn.close()
        return record

    async def update_lecture_status(
        self,
        lecture_id: str,
        status: str,
        error_message: Optional[str] = None,
        duration_seconds: Optional[float] = None,
        language_detected: Optional[str] = None
    ) -> bool:
        now = datetime.now(timezone.utc).isoformat()
        updates = {"status": status, "updated_at": now}
        if error_message is not None or status == "COMPLETED":
            updates["error_message"] = error_message
        if duration_seconds is not None:
            updates["duration_seconds"] = duration_seconds
        if language_detected is not None:
            updates["language_detected"] = language_detected

        if self.use_supabase:
            res = self.supabase_client.table("lectures").update(updates).eq("id", lecture_id).execute()
            if not res.data:
                raise RuntimeError("Cloud database did not confirm lecture update.")
            return True

        conn = self._get_sqlite_conn()
        cursor = conn.cursor()
        set_clauses = ["status = ?", "updated_at = ?"]
        params = [status, now]

        if error_message is not None or status == "COMPLETED":
            set_clauses.append("error_message = ?")
            params.append(error_message)
        if duration_seconds is not None:
            set_clauses.append("duration_seconds = ?")
            params.append(duration_seconds)
        if language_detected is not None:
            set_clauses.append("language_detected = ?")
            params.append(language_detected)

        params.append(lecture_id)
        cursor.execute(f"UPDATE lectures SET {', '.join(set_clauses)} WHERE id = ?", params)
        conn.commit()
        conn.close()
        return True

    async def list_lectures(self, owner_id: Optional[str] = None) -> List[Dict[str, Any]]:
        if self.use_supabase:
            query = self.supabase_client.table("lectures").select("*")
            if owner_id: query = query.eq("owner_id",owner_id)
            res = query.order("created_at", desc=True).execute()
            lectures = res.data or []
            for lec in lectures:
                lec["segment_count"] = len(await self.get_all_segments(lec["id"],owner_id)) if lec["status"] == "COMPLETED" else 0
            return lectures

        conn = self._get_sqlite_conn()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT l.*, COUNT(CASE WHEN l.status = 'COMPLETED' AND NOT (s.transcript LIKE 'Live lecture recording of %' AND s.transcript LIKE '%. Audio captured and stored successfully.') THEN s.id END) as segment_count
            FROM lectures l
            LEFT JOIN transcript_segments s ON l.id = s.lecture_id
            WHERE (? IS NULL OR l.owner_id = ?)
            GROUP BY l.id
            ORDER BY l.created_at DESC
        """,(owner_id,owner_id))
        rows = [dict(r) for r in cursor.fetchall()]
        conn.close()
        return rows

    async def get_lecture(self, lecture_id: str, owner_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        if self.use_supabase:
            query = self.supabase_client.table("lectures").select("*").eq("id", lecture_id)
            if owner_id: query = query.eq("owner_id",owner_id)
            res = query.execute()
            if not res.data:
                return None
            lec = res.data[0]
            segs = await self.get_all_segments(lecture_id,owner_id) if lec["status"] == "COMPLETED" else []
            lec["segments"] = segs
            lec["segment_count"] = len(segs)
            return lec

        conn = self._get_sqlite_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM lectures WHERE id = ? AND (? IS NULL OR owner_id = ?)", (lecture_id,owner_id,owner_id))
        row = cursor.fetchone()
        if not row:
            conn.close()
            return None

        lec = dict(row)
        cursor.execute("SELECT * FROM transcript_segments WHERE lecture_id = ? ORDER BY sequence_order ASC", (lecture_id,))
        lec["segments"] = [dict(s) for s in cursor.fetchall() if not is_status_placeholder(dict(s))] if lec["status"] == "COMPLETED" else []
        lec["segment_count"] = len(lec["segments"])
        conn.close()
        return lec

    async def owned_audio(self, filename: str, owner_id: str):
        if self.use_supabase:
            rows = self.supabase_client.table("lectures").select("id,filename").eq("filename",filename).eq("owner_id",owner_id).execute().data or []
            return rows[0] if rows else None
        conn = self._get_sqlite_conn()
        try:
            row = conn.execute("SELECT id,filename FROM lectures WHERE filename=? AND owner_id=?", (filename,owner_id)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    async def mark_provider_submission(self, lecture_id: str):
        # Conservatively persist intent BEFORE sending; a network ambiguity still
        # means a provider may retain a copy. A failed write prevents submission.
        if self.use_supabase:
            res=self.supabase_client.table("lectures").update({"provider_submitted":True}).eq("id",lecture_id).execute()
            if not res.data: raise RuntimeError("Provider submission intent was not persisted.")
            return
        conn=self._get_sqlite_conn()
        try:
            with conn:
                if conn.execute("UPDATE lectures SET provider_submitted=1 WHERE id=?", (lecture_id,)).rowcount!=1:
                    raise RuntimeError("Provider submission intent was not persisted.")
        finally:
            conn.close()

    # ------------------ SEGMENTS & EMBEDDINGS ------------------

    async def save_transcript_segments(
        self,
        lecture_id: str,
        segments: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        records = []
        for idx, seg in enumerate(segments):
            seg_id = seg.get("id") or str(uuid.uuid4())
            records.append({
                "id": seg_id,
                "lecture_id": lecture_id,
                "start_time": float(seg["start_time"]),
                "end_time": float(seg["end_time"]),
                "transcript": seg["transcript"].strip(),
                "speaker": seg.get("speaker") or "Teacher",
                "sequence_order": idx
            })

        if self.use_supabase:
            if records:
                res = self.supabase_client.table("transcript_segments").insert(records).execute()
                if len(res.data or []) != len(records):
                    raise RuntimeError("Cloud database did not confirm segment persistence.")
            return records

        conn = self._get_sqlite_conn()
        cursor = conn.cursor()
        cursor.executemany("""
            INSERT OR REPLACE INTO transcript_segments 
            (id, lecture_id, start_time, end_time, transcript, speaker, sequence_order)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, [
            (r["id"], r["lecture_id"], r["start_time"], r["end_time"], r["transcript"], r["speaker"], r["sequence_order"])
            for r in records
        ])
        conn.commit()
        conn.close()
        return records

    async def replace_transcript_segments(self, lecture_id: str, segments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Replace previous transcript and index records rather than appending duplicates."""
        if self.use_supabase:
            raise RuntimeError("Cloud transcript replacement requires complete_transcription.")
        records = [{"id": str(uuid.uuid4()), "lecture_id": lecture_id, "start_time": seg["start_time"],
                    "end_time": seg["end_time"], "transcript": seg["transcript"],
                    "speaker": seg["speaker"], "sequence_order": i} for i, seg in enumerate(segments)]
        conn = self._get_sqlite_conn()
        try:
            with conn:
                conn.execute("DELETE FROM lecture_embeddings WHERE lecture_id = ?", (lecture_id,))
                conn.execute("DELETE FROM transcript_segments WHERE lecture_id = ?", (lecture_id,))
                conn.executemany("""INSERT INTO transcript_segments
                    (id, lecture_id, start_time, end_time, transcript, speaker, sequence_order)
                    VALUES (:id,:lecture_id,:start_time,:end_time,:transcript,:speaker,:sequence_order)""", records)
        finally:
            conn.close()
        return records

    async def complete_transcription(self, lecture_id: str, segments: List[Dict[str, Any]], embeddings: List[List[float]]):
        """Commit source segments, vectors and ready state together or not at all."""
        import math
        if not segments or len(segments) != len(embeddings):
            raise ValueError("Incomplete transcript index")
        records = []
        for i, (seg, emb) in enumerate(zip(segments, embeddings)):
            if is_status_placeholder(seg) or len(emb) != 384 or any(not math.isfinite(value) for value in emb):
                raise ValueError("Invalid transcript index")
            records.append({"id": str(uuid.uuid4()), "lecture_id": lecture_id, "start_time": seg["start_time"],
                        "end_time": seg["end_time"], "transcript": seg["transcript"], "speaker": seg["speaker"],
                        "sequence_order": i, "embedding": emb})
        if self.use_supabase:
            res = self.supabase_client.rpc("complete_lecture_transcription", {"p_lecture_id":lecture_id, "p_segments":records}).execute()
            if res.data != len(records):
                raise RuntimeError("Cloud database did not confirm transcript completion.")
            return
        now = datetime.now(timezone.utc).isoformat()
        conn = self._get_sqlite_conn()
        try:
            with conn:
                if not conn.execute("SELECT id FROM lectures WHERE id=?", (lecture_id,)).fetchone():
                    raise RuntimeError("Lecture not found")
                conn.execute("DELETE FROM lecture_embeddings WHERE lecture_id=?", (lecture_id,))
                conn.execute("DELETE FROM transcript_segments WHERE lecture_id=?", (lecture_id,))
                conn.executemany("""INSERT INTO transcript_segments
                  (id,lecture_id,start_time,end_time,transcript,speaker,sequence_order)
                  VALUES (:id,:lecture_id,:start_time,:end_time,:transcript,:speaker,:sequence_order)""", records)
                conn.executemany("""INSERT INTO lecture_embeddings
                  (id,segment_id,lecture_id,embedding_json,created_at) VALUES (?,?,?,?,?)""",
                  [(str(uuid.uuid4()),r["id"],lecture_id,json.dumps(r["embedding"]),now) for r in records])
                conn.execute("UPDATE lectures SET status='COMPLETED',error_message=NULL,updated_at=? WHERE id=?", (now,lecture_id))
        finally:
            conn.close()

    async def save_embeddings(self, embeddings_data: List[Dict[str, Any]]):
        """Store segment embeddings (JSON format for SQLite / vector for pgvector)."""
        now = datetime.now(timezone.utc).isoformat()
        records = []
        for item in embeddings_data:
            records.append({
                "id": str(uuid.uuid4()),
                "segment_id": item["segment_id"],
                "lecture_id": item["lecture_id"],
                "embedding_json": json.dumps(item["embedding"]),
                "created_at": now
            })

        if self.use_supabase:
            cloud_records = [{**{k:v for k,v in row.items() if k != "embedding_json"}, "embedding":json.loads(row["embedding_json"])} for row in records]
            if cloud_records:
                res = self.supabase_client.table("lecture_embeddings").insert(cloud_records).execute()
                if len(res.data or []) != len(cloud_records):
                    raise RuntimeError("Cloud database did not confirm embeddings.")
            return
        conn = self._get_sqlite_conn()
        cursor = conn.cursor()
        cursor.executemany("""
            INSERT INTO lecture_embeddings (id, segment_id, lecture_id, embedding_json, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, [(r["id"], r["segment_id"], r["lecture_id"], r["embedding_json"], r["created_at"]) for r in records])
        conn.commit()
        conn.close()

    async def get_all_segments(self, lecture_id: Optional[str] = None, owner_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Fetch all source segments across completed lectures only."""
        if self.use_supabase:
            records = []
            offset = 0
            while True:
                query = self.supabase_client.table("transcript_segments").select(
                    "*,lecture:lectures!inner(title,audio_url,status,owner_id)"
                ).eq("lecture.status", "COMPLETED")
                if owner_id: query = query.eq("lecture.owner_id",owner_id)
                if lecture_id:
                    query = query.eq("lecture_id", lecture_id)
                batch = query.order("lecture_id").order("sequence_order").range(offset,offset+499).execute().data or []
                for row in batch:
                    lecture = row.get("lecture")
                    if lecture and lecture.get("status") == "COMPLETED" and (not owner_id or lecture.get("owner_id") == owner_id) and not is_status_placeholder(row):
                        records.append({**{k:v for k,v in row.items() if k != "lecture"},
                                        "lecture_title":lecture["title"], "audio_url":lecture["audio_url"]})
                if len(batch) < 500:
                    break
                offset += 500
            return records
        conn = self._get_sqlite_conn()
        cursor = conn.cursor()

        if lecture_id:
            cursor.execute("""
                SELECT s.*, l.title as lecture_title, l.audio_url
                FROM transcript_segments s
                JOIN lectures l ON s.lecture_id = l.id
                WHERE s.lecture_id = ? AND l.status = 'COMPLETED' AND (? IS NULL OR l.owner_id=?)
                ORDER BY s.sequence_order ASC
            """, (lecture_id,owner_id,owner_id))
        else:
            cursor.execute("""
                SELECT s.*, l.title as lecture_title, l.audio_url
                FROM transcript_segments s
                JOIN lectures l ON s.lecture_id = l.id
                WHERE l.status = 'COMPLETED' AND (? IS NULL OR l.owner_id=?)
                ORDER BY l.created_at DESC, s.sequence_order ASC
            """,(owner_id,owner_id))

        rows = [dict(r) for r in cursor.fetchall()]
        conn.close()
        return [row for row in rows if not is_status_placeholder(row)]

    # ------------------ PROCESSING JOBS ------------------

    async def create_or_update_job(self, job_id: str, lecture_id: str, status: str, message: str, progress: int = 0):
        now = datetime.now(timezone.utc).isoformat()
        if self.use_supabase:
            res = self.supabase_client.table("processing_jobs").upsert({
                "job_id":job_id,"lecture_id":lecture_id,"status":status,"message":message,
                "progress_percentage":progress,"updated_at":now
            }, on_conflict="job_id").execute()
            if not res.data: raise RuntimeError("Cloud database did not confirm job status.")
            return
        conn = self._get_sqlite_conn()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO processing_jobs (job_id, lecture_id, status, message, progress_percentage, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(job_id) DO UPDATE SET
                status = excluded.status,
                message = excluded.message,
                progress_percentage = excluded.progress_percentage,
                updated_at = excluded.updated_at
        """, (job_id, lecture_id, status, message, progress, now, now))
        conn.commit()
        conn.close()

    async def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        if self.use_supabase:
            res = self.supabase_client.table("processing_jobs").select("*").eq("job_id",job_id).execute()
            return res.data[0] if res.data else None
        conn = self._get_sqlite_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM processing_jobs WHERE job_id = ?", (job_id,))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None


db = DatabaseAdapter()

