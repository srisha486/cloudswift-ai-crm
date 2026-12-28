"""Run from the Paste-to-Record project root. Uses temporary copies only."""
import sys, os, tempfile, subprocess, shutil, sqlite3, hashlib, json, traceback
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from urllib.parse import urlsplit

def launch():
    root = Path.cwd()
    files = ['main.py','api.py','database.py','extraction.py','frontend.py']
    missing = [f for f in files if not (root/f).is_file()]
    if missing:
        raise SystemExit("Open the project folder first. Missing " + ', '.join(missing))
    def snapshot():
        return {p.name:hashlib.sha256(p.read_bytes()).digest() for p in (root/'data').glob('cloudswift.db*') if p.is_file() and not p.name.endswith('-shm')}
    before = snapshot()
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        for f in files+['corrections.py']:
            if (root/f).is_file(): shutil.copyfile(root/f,folder/f)
        shutil.copyfile(root/'paste_sync.py',folder/'paste_sync.py')
        shutil.copyfile(__file__,folder/'runner.py')
        (folder/'data').mkdir()
        env = {k:v for k,v in os.environ.items() if k.upper() not in ('GOOGLE_API_KEY','GEMINI_API_KEY','PYTHONPATH')}
        env['CLOUDSWIFT_DB_PATH']=str(folder/'data/cloudswift.db')
        result=subprocess.run([sys.executable,'-u','runner.py','--sandbox'],cwd=d,env=env)
    print('Original local DB + WAL:', ('unchanged' if snapshot()==before else 'changed - check concurrent writes') if before else 'no original DB found to compare')
    def git(*args):
        return subprocess.run(['git',*args],capture_output=True,text=True)
    if shutil.which('git') and git('rev-parse','--is-inside-work-tree').returncode==0:
        print('Git branch:',git('branch','--show-current').stdout.strip())
        print('Review before committing (paths only):')
        print(git('status','--short','--untracked-files=normal').stdout.strip() or 'Clean')
        for f in ['.env','data/cloudswift.db','.venv/pyvenv.cfg','sample.bak']:
            safe=git('check-ignore','-q',f).returncode==0 and not git('ls-files','--',f).stdout.strip()
            print('IGNORED' if safe else 'REVIEW',f)
    else: print('Git checks skipped - no repository detected here')
    print('README and requirements present:',all(Path(f).is_file() and Path(f).stat().st_size for f in ['README.md','requirements.txt']))
    return result.returncode or int(bool(before) and snapshot()!=before)

if __name__!='__main__':
    raise ImportError('Run this file as a script')
if sys.argv[1:]!=['--sandbox']:
    sys.exit(launch())
if __name__!='__main__' or Path(__file__).name!='runner.py' or Path.cwd().resolve()!=Path(__file__).resolve().parent or Path.cwd().resolve().parent!=Path(tempfile.gettempdir()).resolve():
    raise SystemExit('Run as a standalone script')
if not __debug__: raise SystemExit('Run without -O')
import database
db=Path(database.DB_PATH).resolve()
assert db==Path('data/cloudswift.db').resolve() and not db.exists(), 'Unsafe test path'
database.initialize_database()
from fastapi.testclient import TestClient
import api,main,extraction
base='/api/v1/ingestions'
def query(sql,*v):
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as con:
        return con.execute(sql,v).fetchall()
def state():
    return [query('SELECT * FROM '+t+' ORDER BY rowid') for t in ('clients','client_identifiers','conversations','deals','conversation_deals','tasks','extraction_evidence')]
def fake(row):
    if 'OUTAGE' in row.text: raise RuntimeError('simulated service outage')
    name,org,email,titles,quotes=fixtures[row.text]
    info=dict(full_name=name,company_name=org,email_raw=email,phone_raw=None,job_title=None)
    deals=[dict(description=t,requirements=[],objections=[],competitors=[],budget_phrase=None,budget_evidence=None,budget_certainty=None,deadline_phrase=None) for t in titles]
    tasks=[dict(source_text=q,owner='SALESPERSON',due_phrase='28 December 2026',deal_number=i) for i,q in enumerate(quotes,1)]
    return extraction.validate_preview(row,json.dumps(dict(contact=info,deals=deals,tasks=tasks)))
main.extract=fake
fixtures={}
def case(channel,name,org,email,titles,actions=(),omit=False):
    quotes=['I will send the '+a+' by 28 December 2026.' for a in actions]
    text=' '.join(filter(None,[name,org,email,*titles]))+'\n'+'\n'.join('CloudSwift: '+q for q in quotes)
    fixtures[text]=(name,org,email,titles,[] if omit else quotes)
    return dict(channel=channel,occurred_at='2026-12-21T10:30:00+05:30',text=text)
a=case('Email','Kavya Menon','Nexora Solutions','kavya@example.org',['CRM'],['proposal'])
b=case('Call Notes','Kavya Menon','Nexora Solutions',None,[])
c=case('WhatsApp','Kavya Menon','Blue Farms','other@example.org',['CRM'],['detailed proposal'],True)
d=case('Call Notes','Mira Das','Maple Tech','mira@example.org',['CRM','Analytics'],['quote','brochure'])
e=case('WhatsApp','Kavya Menon','Nexora Solutions','kavya@example.org',[],['demo link'])
client=TestClient(api.app)
def post(body,path=base,status=200):
    res=client.post(path,json=body)
    assert res.status_code==status,(res.status_code,res.text[:200])
    return res.json()
def preview(body):
    res=post(body)
    assert res['state']=='REVIEW'
    return res['ingest_id'],res['preview']
def decide(key,status=200,**kw):
    return post({'confirm':True,**kw},base+'/'+key+'/decision',status)
def save(key,**kw):
    assert decide(key,**kw)['state']=='SAVED'
    return query('select client_id from conversations where conversation_id=?',key)[0][0]
failed=[]
def run(label,fn):
    try:
        fn()
        print('PASS',label)
    except Exception as exc:
        failed.append(label)
        print('CHECK',label,repr(exc)[:250])
        traceback.print_exc(limit=2)
def invalid():
    old=state()
    for fields in [dict(text=''),dict(text='   '),dict(channel='SMS'),dict(text='x'*30001),dict(occurred_at='2026-12-21T10:30:00')]:
        post({**a,**fields},status=422)
    assert old==state()
def cancel():
    old=state()
    key,_=preview(a)
    assert old==state()
    assert decide(key,confirm=False)['state']=='CANCELLED'
    assert client.post(base+'/'+key+'/decision',json={'confirm':True}).status_code in (404,409,410)
    assert old==state()
def email():
    global key,cid,did
    key,p=preview(a)
    cid=save(key)
    did=query('select deal_id from deals where client_id=?',cid)[0][0]
    assert query('select deal_id,owner,due_date from tasks where conversation_id=?',key)==[(did,'SALESPERSON','2026-12-28')]
def evidence():
    rows=query('select field_name,supporting_text from extraction_evidence where conversation_id=?',key)
    assert {'full_name','description','task','due_date'}<={x for x,y in rows}
    assert all(y and y in a['text'] for x,y in rows)
def replay():
    old=state()
    res=post(a)
    assert res.get('action')=='SKIP_DUPLICATE_INTERACTION' and res['original_conversation_id']==key
    assert old==state()
def manual():
    k,p=preview(b)
    assert cid in p['matching']['candidate_ids']
    old=state()
    decide(k,status=422,choice=cid)
    assert old==state()
    assert save(k,choice=cid,reviewer='Demo Tester')==cid
    assert query('select reviewed_by from conversations where conversation_id=?',k)==[('Demo Tester',)]
    assert query('select deal_id from conversation_deals where conversation_id=?',k)==[(did,)]
def returning():
    k,p=preview(e)
    assert p['matching']['action']=='AUTO_LINK'
    assert save(k)==cid
    assert query('select deal_id from tasks where conversation_id=?',k)==[(did,)]
def separate():
    k,p=preview(c)
    assert p['matching']['allow_separate'] and cid in p['matching']['candidate_ids']
    assert save(k,choice='NEW',reviewer='Demo Tester')!=cid
    assert query('select due_date from tasks where conversation_id=?',k)==[('2026-12-28',)],'Missing recovered task'
def multiple():
    k,p=preview(d)
    save(k)
    rows=query('select d.title,t.description from tasks t join deals d on d.deal_id=t.deal_id where t.conversation_id=?',k)
    assert len(rows)==2 and {t:q for t,q in rows}==dict(zip(['CRM','Analytics'],fixtures[d['text']][-1]))
def outage():
    old=state()
    post({**a,'text':'OUTAGE'},status=503)
    assert old==state()
def persist():
    assert query('pragma integrity_check')==[('ok',)] and not query('pragma foreign_key_check')
    subprocess.run([sys.executable,'-c',"""import database,sys
with database.get_connection() as con:
    assert con.execute('select client_id from conversations where conversation_id=?',(sys.argv[1],)).fetchone()[0]==sys.argv[2]
""",key,cid],check=True)
def ui():
    import requests
    from streamlit.testing.v1 import AppTest
    def call(url,**kwargs):
        path=urlsplit(url).path
        response=post_ui(path,kwargs['json']) if 'json' in kwargs else client.get(path)
        class Reply:
            status_code=response.status_code
            ok=response.is_success
            def json(self):return response.json()
        return Reply()
    def post_ui(path,data): return client.post(path,json=data)
    with patch.object(requests,'get',call),patch.object(requests,'post',call):
        at=AppTest.from_file('frontend.py',default_timeout=15).run()
        def button(label):
            assert not at.exception,at.exception
            return next(x for x in at.button if x.label==label)
        def click(label):
            btn=button(label)
            assert not btn.disabled,label
            btn.click().run()
            assert not at.exception,at.exception
        assert button('Extract details').disabled
        at.text_area[0].set_value('   ').run()
        assert button('Extract details').disabled
        for ch,name in [('Email','Eva Jain'),('Call Notes','Kiran Paul')]:
            msg=case(ch,name,'Demo Group',name.split()[0].lower()+'@example.org',['CRM'],['quote'])
            at.segmented_control[0].set_value(ch).run()
            at.text_area[0].set_value(msg['text']).run()
            old=state()
            click('Extract details')
            click('Cancel review')
            assert old==state()
            click('Extract details')
            click('Save record')
            assert any('verified' in x.value.lower() for x in at.success)
            assert query('select channel from conversations where raw_text=?',msg['text'])==[(ch,)]
            old=state()
            click('Extract details')
            assert any('already saved' in x.value.lower() for x in at.info) and old==state()
            print('PASS UI',ch,'cancel / save / replay')
            click('New conversation')
print('Temporary SQLite | simulated AI output | no live Gemini calls')
for label,test in [('Health',lambda:client.get('/health').raise_for_status()),('API invalid input',invalid),('Cancel and reject reuse',cancel),('Email approval and task',email),('Evidence quotes',evidence),('Duplicate replay',replay),('Manual client approval and audit',manual),('Returning customer and deal',returning),('Same name, separate client and follow-up recovery',separate),('Two deals and tasks',multiple),('Simulated extraction outage',outage),('SQLite integrity and fresh process',persist),('Streamlit controls and API integration',ui)]:
    run(label,test)
print('Checks needing attention:',failed or 'none')
sys.exit(bool(failed))
