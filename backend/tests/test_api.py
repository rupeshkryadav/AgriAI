import os
from uuid import uuid4
os.environ['DATABASE_URL']='sqlite:///./test_agri.db';os.environ['JWT_SECRET']='test-secret'
from fastapi.testclient import TestClient
from app.main import app
def test_registration_login_and_protection():
    with TestClient(app) as c:
        email=f'farmer-{uuid4().hex[:8]}@example.com';r=c.post('/api/auth/register',json={'email':email,'password':'securepass1','name':'Asha','crops':['Tomato']});assert r.status_code==201;r=c.get('/api/users/me');assert r.status_code==403
        token=c.post('/api/auth/login',json={'email':email.upper(),'password':'securepass1'}).json()['access_token'];h={'Authorization':'Bearer '+token};assert c.get('/api/users/me',headers=h).status_code==200
def test_post_authorisation_and_validation():
    with TestClient(app) as c:
        x=c.post('/api/auth/register',json={'email':f'two-{uuid4().hex[:8]}@example.com','password':'securepass1','name':'Ravi'});h={'Authorization':'Bearer '+x.json()['access_token']};p=c.post('/api/posts',headers=h,json={'title':'Need irrigation help','body':'How do I plan irrigation?','category':'help'});assert p.status_code==201;assert c.post('/api/posts',headers=h,json={'title':'x','body':'x','category':'bad'}).status_code==422
def test_unavailable_models_are_clear_not_fake():
    with TestClient(app) as c:
        x=c.post('/api/auth/login',json={'email':'two@example.com','password':'securepass1'});h={'Authorization':'Bearer '+x.json()['access_token']};r=c.post('/api/predictions',headers=h,json={'commodity':'Tomato','state':'Karnataka','prediction_date':'2026-09-01'});assert r.status_code==503

def test_requirement_phone_is_private_and_owner_controls_record():
    suffix=uuid4().hex[:8]
    with TestClient(app) as c:
        owner=c.post('/api/auth/register',json={'email':f'owner-{suffix}@example.com','password':'securepass1','name':'Owner'}).json()
        other=c.post('/api/auth/register',json={'email':f'other-{suffix}@example.com','password':'securepass1','name':'Other'}).json()
        owner_headers={'Authorization':'Bearer '+owner['access_token']};other_headers={'Authorization':'Bearer '+other['access_token']}
        made=c.post('/api/community/requirements',headers=owner_headers,json={'title':'Need a tractor','description':'Looking to rent a tractor.','category':'machinery','contact_phone':'1234567890'})
        assert made.status_code==201
        listed=c.get('/api/community/requirements',headers=other_headers).json()
        assert next(x for x in listed if x['id']==made.json()['id'])['contact_phone'] is None
        public=c.get('/api/community/requirements').json()
        assert next(x for x in public if x['id']==made.json()['id'])['contact_phone'] is None
        owned=c.get('/api/community/requirements',headers=owner_headers).json()
        assert next(x for x in owned if x['id']==made.json()['id'])['contact_phone']=='1234567890'
        assert c.delete(f"/api/community/requirements/{made.json()['id']}",headers=other_headers).status_code==403

def test_connection_request_can_be_decided_only_by_recipient():
    suffix=uuid4().hex[:8]
    with TestClient(app) as c:
        first=c.post('/api/auth/register',json={'email':f'first-{suffix}@example.com','password':'securepass1','name':'First'}).json()
        second=c.post('/api/auth/register',json={'email':f'second-{suffix}@example.com','password':'securepass1','name':'Second'}).json()
        h1={'Authorization':'Bearer '+first['access_token']};h2={'Authorization':'Bearer '+second['access_token']}
        request=c.post(f"/api/community/farmers/{second['user']['id']}/connect",headers=h1)
        assert request.json()['status']=='pending'
        request_id=next(x['id'] for x in c.get('/api/community/connections',headers=h2).json() if x['requester_id']==first['user']['id'])
        assert c.put(f'/api/community/connections/{request_id}/accept',headers=h1).status_code==403
        assert c.put(f'/api/community/connections/{request_id}/accept',headers=h2).json()['status']=='accepted'

def test_prediction_date_requires_iso_format():
    with TestClient(app) as c:
        user=c.post('/api/auth/register',json={'email':f'date-{uuid4().hex[:8]}@example.com','password':'securepass1','name':'Date Tester'}).json()
        response=c.post('/api/predictions',headers={'Authorization':'Bearer '+user['access_token']},json={'commodity':'Tomato','state':'Karnataka','prediction_date':'not-a-date'})
        assert response.status_code==422

def test_location_normalization_handles_ampersands_and_multiword_names():
    from app.mandi_service import normalize_location
    cases=[('Andaman & Nicobar Islands','andaman and nicobar islands'),('Dadra and Nagar Haveli & Daman and Diu','dadra and nagar haveli and daman and diu'),('New  Delhi','new delhi')]
    for raw,expected in cases: assert normalize_location(raw)==expected

def test_ai_image_route_rejects_invalid_image_bytes():
    with TestClient(app) as c:
        response=c.post('/api/ai-doctor',files={'image':('leaf.png',b'not an image','image/png')})
        assert response.status_code==422

def test_ai_route_is_rate_limited(monkeypatch):
    from app import main as main_module
    main_module._ai_hits.clear();monkeypatch.setenv('AI_RATE_LIMIT_PER_MINUTE','1')
    with TestClient(app) as c:
        first=c.post('/api/ai-doctor',files={'image':('leaf.png',b'not an image','image/png')})
        second=c.post('/api/ai-doctor',files={'image':('leaf.png',b'not an image','image/png')})
        assert first.status_code==422
        assert second.status_code==429 and second.headers['retry-after']=='60'

def test_ai_chat_passes_selected_language_to_provider(monkeypatch):
    from app.routers import ai_doctor
    seen={}
    async def fake_chat(message,language,history):
        seen.update(message=message,language=language)
        return {'reply':'नमस्ते', 'language':language, 'available':True}
    monkeypatch.setattr(ai_doctor,'chat_with_gemini',fake_chat)
    with TestClient(app) as c:
        response=c.post('/api/ai-doctor/chat',json={'message':'hi','language':'हिन्दी','history':[]})
        assert response.status_code==200 and response.json()['reply']=='नमस्ते'
        assert seen=={'message':'hi','language':'हिन्दी'}

def test_prediction_with_missing_evaluation_range_is_saved(monkeypatch):
    from app import main as main_module
    monkeypatch.setattr(main_module,'predict_price',lambda payload:{'predicted_price':123.0,'prediction_date':payload.prediction_date,'commodity':payload.commodity,'state':payload.state,'range':None,'reference_price':None,'evaluation_status':'metrics_unavailable'})
    suffix=uuid4().hex[:8]
    with TestClient(app) as c:
        user=c.post('/api/auth/register',json={'email':f'forecast-{suffix}@example.com','password':'securepass1','name':'Forecast'}).json()
        headers={'Authorization':'Bearer '+user['access_token']}
        result=c.post('/api/predictions',headers=headers,json={'commodity':'Tomato','state':'Karnataka','prediction_date':'2026-09-01'})
        assert result.status_code==200 and result.json()['range'] is None
        assert c.get('/api/predictions/recent',headers=headers).json()[0]['predicted_price']==123.0

def test_market_record_normalizer_keeps_mixed_date_formats():
    from app.services import _normalize_mandi_records
    records=[
        {'commodity':'Wheat','variety':'FAQ','state':'Uttar Pradesh','district':'Ghaziabad','market':'A','arrival_date':'2026-12-22','min_price':'2000','max_price':'2200','modal_price':'2100'},
        {'commodity':'Wheat','variety':'FAQ','state':'Uttar Pradesh','district':'Ghaziabad','market':'A','arrival_date':'29/10/2026','min_price':'1900','max_price':'2100','modal_price':'2000'},
    ]
    result=_normalize_mandi_records(records)
    assert sorted(result['arrival_date'].tolist())==['2026-10-29','2026-12-22']
