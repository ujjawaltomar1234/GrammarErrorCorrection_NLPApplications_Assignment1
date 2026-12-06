import os
os.environ['USE_LANGUAGETOOL']='false'
from app import create_app
def client():
 app=create_app();app.config.update(TESTING=True);return app.test_client()
def test_health():assert client().get('/health').status_code==200
def test_correction():
 r=client().post('/correct',json={'text':'She go to college every day.'});assert r.status_code==200;assert r.json['corrected_text']=='She goes to college every day.'
def test_control():assert client().post('/correct',json={'text':'They were waiting outside.'}).json['summary']['total_edits']==0
def test_empty():assert client().post('/correct',json={'text':' '}).status_code==400
def test_media_type():assert client().post('/correct',data='x').status_code==415
def test_too_large():assert client().post('/correct',json={'text':'x'*10001}).status_code==413
