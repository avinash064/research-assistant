"""Run from the project root. Use temporary database fixtures and public cached material for browser checks."""
import os,sys,socket,threading,secrets,pytest,uvicorn
sys.path.insert(0,'tests')
from test_workspace_online import dsn,db,auth,PgStore
from ris.online.app import create_app
from ris.online import cache
from contextlib import contextmanager

if __name__ == "__main__":
    with contextmanager(dsn.__wrapped__)() as testdb:
        user='browser_test'
        password=secrets.token_hex(24)
        edition=os.environ['RIS_TEST_EDITION']
        with db.connect(testdb,autocommit=True) as dest, db.connect() as src:
            auth.create_user(dest,user,user.upper(),password)
            auth.grant_role(dest,user,'engineer')
            PgStore(lambda:dest).grant(user,edition,'living_book')
            pid='arxiv:2207.07039'
            dest.execute("insert into papers(paper_id,title) values(%s,%s)",(pid,src.execute("select title from papers where paper_id=%s",(pid,)).fetchone()['title']))
            dest.execute("INSERT INTO provider_records(provider,provider_id,paper_id,payload) VALUES ('test',%s,%s,'{}')",(pid,pid))
            for r in src.execute("select cache_identity,content from artifacts where paper_id=%s and scope='global' and invalidated_utc is null order by created_utc",(pid,)):
                cache.publish(dest,r['cache_identity'],r['content'],scope='global',paper_id=pid,created_by=user)
        sock=socket.socket()
        sock.bind(('127.0.0.1',0))
        web=uvicorn.Server(uvicorn.Config(create_app(worker=False,dsn=testdb),log_level='error'))
        t=threading.Thread(target=web.run,kwargs={'sockets':[sock]},daemon=True)
        t.start()
        os.environ.update(RIS_TEST_USER=user,RIS_TEST_PASSWORD=password,RIS_TEST_EDITION=edition,RIS_TEST_ONLINE='http://127.0.0.1:'+str(sock.getsockname()[1]))
        os.environ['RIS_TEST_STUDIO']=os.environ['RIS_TEST_ONLINE']+'/studio'
        try:
            sys.exit(pytest.main(['-q','-W','ignore','--tb=short','tests/test_workspace_online.py::test_one_package_in_browser','tests/test_workspace_online.py::test_paper_reader_in_browser','tests/test_living_corpus.py::test_workspace_in_browser']))
        finally:
            web.should_exit=True
            t.join(10)
