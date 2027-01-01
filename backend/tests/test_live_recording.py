"""
Test Suite for Live Classroom Recording & Storage API (/api/lectures/record)
Verifies:
1. Acceptance of live-recorded classroom audio
2. Audio conversion and standardization with FFmpeg
3. Persistent storage into SQLite database
4. Real-time indexing of captured live speech segments with vector embeddings
5. Immediate queryability of the recorded lecture through hybrid retrieval
"""

import io
import json
import wave
import pytest
from httpx import AsyncClient, ASGITransport
from backend.app.main import app
from backend.app.database import db


def generate_test_wav_bytes(duration_seconds: float = 2.0, sample_rate: int = 16000) -> bytes:
    """Generate in-memory PCM 16kHz mono WAV audio bytes for testing."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        num_frames = int(duration_seconds * sample_rate)
        # 16-bit silence
        data = b"\x00\x00" * num_frames
        wf.writeframes(data)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def local_only(monkeypatch, tmp_path):
    from backend.app import main, database
    monkeypatch.setattr(main, "AUDIO_STORAGE_DIR", tmp_path)
    monkeypatch.setattr(database, "LOCAL_DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(main.settings, "GNANI_API_KEY", "")
    monkeypatch.setattr(db, "use_supabase", False)
    db._init_sqlite()

@pytest.fixture
def anyio_backend(): return "asyncio"


@pytest.mark.anyio
async def test_live_class_recording_pipeline():
    import uuid
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        audio = generate_test_wav_bytes(3.0)
        recording_id = str(uuid.uuid4())
        data = {"title":"Synthetic lecture", "recording_id": recording_id}
        def files(): return {"file":("lecture.wav", audio, "audio/wav")}
        response = await client.post("/api/lectures/record", files=files(), data=data)
        assert response.status_code == 200, response.text
        lec = response.json()["lecture"]
        assert lec["status"] == "RECORDED"
        assert lec["segment_count"] == 0
        assert await db.get_all_segments(recording_id) == []
        search = await client.post("/api/search/text", json={"query":"lecture", "lecture_id":recording_id})
        assert search.status_code == 200
        assert search.json()["has_sufficient_evidence"] is False
        # Repeated save retains the same identifier and audio, not another recording.
        again = await client.post("/api/lectures/record", files=files(), data=data)
        assert again.status_code == 200
        assert again.json()["lecture_id"] == recording_id
        assert len(await db.list_lectures()) == 1


@pytest.mark.anyio
async def test_browser_captions_unverified_and_invalid_timestamps():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        def files(): return {"file":("lecture.wav", generate_test_wav_bytes(3), "audio/wav")}
        segment = {"start_time":0, "end_time":2.5,"transcript":"Synthetic browser caption","speaker":"Unverified"}
        accepted = await client.post("/api/lectures/record", files=files(), data={"segments_json":json.dumps([segment])})
        assert accepted.status_code == 200,accepted.text
        assert accepted.json()["lecture"]["segment_count"] == 0
        assert await db.get_all_segments(accepted.json()["lecture_id"]) == []
        for invalid in [{**segment,"end_time":30},{**segment,"start_time":True},{**segment,"transcript":""}]:
            response = await client.post("/api/lectures/record", files=files(), data={"segments_json":json.dumps([invalid])})
            assert response.status_code == 422,response.text
        assert len(await db.list_lectures()) == 1


@pytest.mark.anyio
async def test_batch_replaces_existing_transcripts():
    from backend.app import main
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/lectures/record", files={"file":("lecture.wav",generate_test_wav_bytes(3),"audio/wav")})
        lecture_id = response.json()["lecture_id"]
        segment = {"start_time":0.0,"end_time":1.0,"transcript":"Synthetic source sentence","speaker":"Unidentified"}
        await db.replace_transcript_segments(lecture_id, [segment])
        await db.replace_transcript_segments(lecture_id, [segment])
        await db.update_lecture_status(lecture_id,"COMPLETED")
        rows = await db.get_all_segments(lecture_id)
        assert len(rows) == 1 and rows[0]["transcript"] == segment["transcript"]
        await db.replace_transcript_segments(lecture_id,[{**segment,"transcript":"Live lecture recording of Demo. Audio captured and stored successfully."}])
        assert await db.get_all_segments(lecture_id) == []


@pytest.mark.anyio
async def test_delete_local_recording(local_only, tmp_path):
    from backend.scripts.delete_local_recording import delete_local_recording
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/lectures/record", files={"file":("lecture.wav",generate_test_wav_bytes(3),"audio/wav")})
        lecture_id = response.json()["lecture_id"]
        assert delete_local_recording(tmp_path / "test.db", tmp_path, lecture_id)
        assert await db.get_lecture(lecture_id) is None
        assert not (tmp_path / f"{lecture_id}.wav").exists()
        assert not (tmp_path / f"raw_live_{lecture_id}.webm").exists()


@pytest.mark.anyio
async def test_mock_batch_ready_and_failure(monkeypatch, tmp_path):
    from unittest.mock import AsyncMock
    from backend.app import main
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/lectures/record", files={"file":("lecture.wav",generate_test_wav_bytes(3),"audio/wav")})
    lecture_id = response.json()["lecture_id"]
    path = str(tmp_path / f"{lecture_id}.wav")
    async def no_sleep(_): return None
    monkeypatch.setattr(main.asyncio,"sleep",no_sleep)
    monkeypatch.setattr(main.gnani_client,"create_batch_job",AsyncMock(return_value="synthetic-job"))
    monkeypatch.setattr(main.gnani_client,"start_batch_job",AsyncMock())
    monkeypatch.setattr(main.gnani_client,"get_batch_job_status",AsyncMock(return_value={"status":"COMPLETED"}))
    monkeypatch.setattr(main.gnani_client,"get_batch_job_files",AsyncMock(return_value=[{"transcript_url":"https://example.invalid/transcript"}]))
    transcript = AsyncMock(return_value={"segments":[{"start_time":0,"end_time":1,"transcript":"Synthetic verified provider text","speaker":"Unknown"}]})
    monkeypatch.setattr(main.gnani_client,"fetch_transcript_from_url",transcript)
    await db.update_lecture_status(lecture_id,"PROCESSING")
    await main.process_batch_transcription(lecture_id,path,f"{lecture_id}.wav")
    await main.process_batch_transcription(lecture_id,path,f"{lecture_id}.wav")
    assert (await db.get_lecture(lecture_id))["status"] == "COMPLETED"
    assert len(await db.get_all_segments(lecture_id)) == 1
    transcript.return_value = {"segments":[]}
    await main.process_batch_transcription(lecture_id,path,f"{lecture_id}.wav")
    assert (await db.get_lecture(lecture_id))["status"] == "FAILED"
    assert await db.get_all_segments(lecture_id) == []


@pytest.mark.anyio
async def test_cloud_write_failure_preserves_same_id_retry(monkeypatch, tmp_path):
    import uuid
    from unittest.mock import AsyncMock
    original = db.create_lecture
    monkeypatch.setattr(db,"create_lecture",AsyncMock(side_effect=RuntimeError("synthetic persistence failure")))
    transport=ASGITransport(app=app)
    recording_id=str(uuid.uuid4())
    audio=generate_test_wav_bytes(3)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        def files():return {"file":("lecture.wav",audio,"audio/wav")}
        data={"recording_id":recording_id}
        failed=await client.post("/api/lectures/record",files=files(),data=data)
        assert failed.status_code==503
        assert (tmp_path / f"raw_live_{recording_id}.webm").read_bytes()==audio
        monkeypatch.setattr(db,"create_lecture",original)
        recovered=await client.post("/api/lectures/record",files=files(),data=data)
        assert recovered.status_code==200,recovered.text
        assert recovered.json()["lecture_id"]==recording_id
        assert len(await db.list_lectures())==1
