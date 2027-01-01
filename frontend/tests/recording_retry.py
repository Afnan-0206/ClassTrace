from playwright.sync_api import sync_playwright
import os,re,threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from functools import partial
from pathlib import Path
server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(Path.cwd()/'out')))
threading.Thread(target=server.serve_forever,daemon=True).start()
base='http://127.0.0.1:'+str(server.server_port)
attempts=[]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH') or None,headless=True,args=['--no-sandbox','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--disable-dev-shm-usage'])
    ctx=b.new_context(viewport={'width':int(os.getenv('VIEWPORT_WIDTH','1280')),'height':int(os.getenv('VIEWPORT_HEIGHT','900'))},permissions=['microphone'],accept_downloads=True)
    page=ctx.new_page()
    def route(r):
        url=r.request.url
        if url.startswith(base): r.continue_(); return
        if '/api/lectures/record' in url:
            payload=r.request.post_data_buffer or b''
            recording_id=re.search(rb'name="recording_id"\r\n\r\n([a-f0-9-]+)',payload)
            assert recording_id, 'No recording id'
            assert b'name="consent"\r\n\r\ntrue' in payload
            assert b'name="cloud_transcription_consent"\r\n\r\nfalse' in payload
            attempts.append(recording_id.group(1))
            if len(attempts)==1: r.fulfill(status=503,json={'detail':'Synthetic interruption'});return
            lecture={'id':attempts[-1].decode(),'title':'Synthetic recording','filename':'stub.wav','audio_url':'/api/audio/stub.wav','duration_seconds':3,'file_size_bytes':200,'status':'RECORDED','segment_count':0,'created_at':'2027-01-01','updated_at':'2027-01-01'}
            r.fulfill(status=200,json={'success':True,'lecture':lecture,'message':'Saved'});return
        if '/api/' in url: r.fulfill(status=503,json={});return
        r.abort()
    page.route('**/*',route)
    page.goto(base+'/dashboard.html?action=record',wait_until='domcontentloaded')
    page.get_by_role('heading',name='Live Classroom Recorder').wait_for(timeout=15000)
    start=page.get_by_role('button',name='Start recording',exact=True)
    assert start.is_disabled()
    page.get_by_label('I have permission from the lecturer and anyone recorded, and understand audio will be uploaded.').check()
    start.click()
    page.get_by_role('button',name='Finish & Store Class').wait_for()
    page.wait_for_timeout(2600)
    page.get_by_role('button',name='Finish & Store Class').click()
    page.get_by_text('Recording is still on this device.',exact=False).wait_for()
    retry=page.get_by_role('button',name='Retry save')
    assert retry.is_enabled()
    with page.expect_download() as d:
        page.get_by_title('Download backup audio').click()
    assert d.value.suggested_filename.endswith('.webm')
    retry.click()
    page.get_by_role('heading',name='Live Classroom Recorder').wait_for(state='hidden')
    assert len(attempts)==2 and attempts[0]==attempts[1]
    print('PASS: consent required, fake mic capture, failed upload, backup download, same-id retry and modal close')
    b.close()
server.shutdown()
