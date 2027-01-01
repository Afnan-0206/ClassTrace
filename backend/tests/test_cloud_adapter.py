"""Mock PostgREST contract: no production requests, and no fallback across stores."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from backend.app.database import DatabaseAdapter

@pytest.fixture
def anyio_backend(): return "asyncio"

class FakeQuery:
    def __init__(self, client, target):
        self.client=client
        self.target=target
    def __getattr__(self,name):
        def step(*args,**kwargs):
            self.client.calls.append((self.target,name,args,kwargs));return self
        return step
    def execute(self):
        if self.client.error: raise RuntimeError("synthetic outage")
        return SimpleNamespace(data=self.client.responses.pop(0))

class FakeClient:
    def __init__(self,*responses,error=False):
        self.responses=list(responses);self.error=error;self.calls=[]
    def table(self,name):
        self.calls.append(("table",name));return FakeQuery(self,name)
    def rpc(self,name,params):
        self.calls.append(("rpc",name,params));return FakeQuery(self,name)

def adapter(client):
    db=DatabaseAdapter.__new__(DatabaseAdapter)
    db.use_supabase=True;db.supabase_client=client
    db._get_sqlite_conn=Mock(side_effect=AssertionError("Cloud must never touch SQLite"))
    return db

@pytest.mark.anyio
async def test_cloud_missing_or_failed_reads_never_fall_back():
    fake=FakeClient([],error=False);db=adapter(fake)
    assert await db.get_lecture("synthetic") is None
    fake.error=True
    for operation in [db.get_lecture("synthetic"),db.get_all_segments(),db.list_lectures(),db.get_job("test")]:
        with pytest.raises(RuntimeError): await operation
    db._get_sqlite_conn.assert_not_called()

@pytest.mark.anyio
async def test_cloud_ready_segments_and_completion_contract():
    ready={"lecture":{"title":"Synthetic","audio_url":"local","status":"COMPLETED"},"transcript":"Actual synthetic source","lecture_id":"synthetic"}
    fake=FakeClient([ready, {**ready,"transcript":"Live lecture recording of Demo. Audio captured and stored successfully."}, {**ready,"lecture":{**ready["lecture"],"status":"FAILED"}}],1)
    db=adapter(fake)
    rows=await db.get_all_segments("synthetic")
    assert len(rows)==1 and rows[0]["lecture_title"]=="Synthetic"
    assert ("transcript_segments","eq",("lecture.status","COMPLETED"),{}) in fake.calls
    seg={"start_time":0,"end_time":1,"transcript":"Synthetic source","speaker":"Unknown"}
    await db.complete_transcription("synthetic",[seg],[[0.0]*384])
    rpc=[call for call in fake.calls if call[0]=="rpc"][0]
    assert rpc[1]=="complete_lecture_transcription" and len(rpc[2]["p_segments"])==1
    db._get_sqlite_conn.assert_not_called()

@pytest.mark.anyio
async def test_cloud_write_requires_confirmed_result():
    fake=FakeClient([],0,[])
    db=adapter(fake)
    with pytest.raises(RuntimeError): await db.update_lecture_status("synthetic","COMPLETED")
    seg={"start_time":0,"end_time":1,"transcript":"Synthetic source","speaker":"Unknown"}
    with pytest.raises(RuntimeError): await db.complete_transcription("synthetic",[seg],[[0.0]*384])
    record={"title":"Synthetic","filename":"fixture.wav","audio_url":"fixture"}
    with pytest.raises(RuntimeError): await db.create_lecture(record)
    db._get_sqlite_conn.assert_not_called()

@pytest.mark.anyio
async def test_cloud_jobs_never_use_local_store():
    fake=FakeClient([{"job_id":"fixture"}],[{"job_id":"fixture"}])
    db=adapter(fake)
    await db.create_or_update_job("fixture","synthetic","PROCESSING","test")
    assert (await db.get_job("fixture"))["job_id"]=="fixture"
    db._get_sqlite_conn.assert_not_called()
