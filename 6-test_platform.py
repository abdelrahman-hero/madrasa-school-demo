import re
import tempfile
import unittest
from pathlib import Path
from app import create_app

class PlatformTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'test.sqlite3'
        self.app=create_app(self.path)

    def post(self, client, path, **data):
        with client.session_transaction() as s: data['csrf']=s['csrf']
        return client.post(path,data=data)

    def login(self, user, app=None):
        c=(app or self.app).test_client(); c.get('/')
        self.assertEqual(self.post(c,'/login',username=user,password='Madrasa-Demo2026').status_code,302); c.get('/')
        return c

    def test_full_workflow_and_scope(self):
        teacher=self.login('arabic'); other=self.login('islamic'); student=self.login('student'); guardian=self.login('parent'); unrelated=self.login('parent2'); logged_out=self.app.test_client()
        self.assertEqual(logged_out.get('/?view=tasks').status_code,200)
        self.assertNotIn('سارة النور',logged_out.get('/?view=tasks').get_data(as_text=True))
        self.assertEqual(self.post(other,'/tasks',**{'class':1,'title':'لصف آخر','prompt':'معزول','due':'2030-01-01'}).status_code,404)
        self.assertEqual(self.post(student,'/tasks',**{'class':1,'title':'ممنوع','prompt':'ممنوع','due':'2030-01-01'}).status_code,403)
        publish={'class':1,'title':'نص اختبار النشر','prompt':'اكتب جملة اسمية','due':'2030-01-01'}
        self.assertEqual(self.post(teacher,'/tasks',**publish).status_code,302)
        self.assertIn(publish['title'],student.get('/?view=tasks').get_data(as_text=True))
        self.assertNotIn(publish['title'],other.get('/?view=tasks').get_data(as_text=True))
        self.assertEqual(self.post(self.login('student2'),'/tasks/5/respond',answer='غير مسجّل',action='submit').status_code,404)
        self.assertIn('كتاب مصغّر',student.get('/?view=books').get_data(as_text=True))
        self.assertEqual(self.post(student,'/tasks/6/respond',answer='القمر منير',action='save').status_code,302)
        self.assertNotIn('القمر منير',guardian.get('/?view=tasks').get_data(as_text=True))
        self.assertEqual(self.post(student,'/tasks/6/respond',answer='القمر منير',action='submit').status_code,302)
        self.assertNotIn('القمر منير',teacher.get('/?view=review').get_data(as_text=True))
        html=guardian.get('/?view=tasks').get_data(as_text=True)
        wid=re.search(r'/work/(\d+)/sign',html)[1]
        self.assertIn('القمر منير',html)
        self.assertEqual(unrelated.get('/?view=tasks&child=1').status_code,404)
        self.assertEqual(self.post(unrelated,f'/work/{wid}/sign',confirm='yes').status_code,404)
        self.assertEqual(self.post(guardian,f'/work/{wid}/sign').status_code,400)
        self.assertEqual(self.post(guardian,f'/work/{wid}/sign',confirm='yes').status_code,302)
        self.assertEqual(self.post(guardian,f'/work/{wid}/sign',confirm='yes').status_code,409)
        self.assertEqual(self.post(student,'/tasks/6/respond',answer='تعديل متأخر',action='submit').status_code,409)
        self.assertIn('القمر منير',teacher.get('/?view=review').get_data(as_text=True))
        self.assertNotIn('القمر منير',other.get('/?view=review').get_data(as_text=True))
        self.assertEqual(self.post(other,f'/work/{wid}/grade',score=3).status_code,404)
        self.assertEqual(self.post(teacher,f'/work/{wid}/grade',score=101).status_code,400)
        self.assertEqual(self.post(teacher,f'/work/{wid}/grade',score=100,feedback='أحسنتِ').status_code,302)
        self.assertIn('أحسنتِ',student.get('/?view=tasks').get_data(as_text=True))
        self.assertIn('91%',guardian.get('/').get_data(as_text=True))
        reloaded=self.login('parent',create_app(self.path))
        self.assertIn('100 / 100',reloaded.get('/?view=progress').get_data(as_text=True))

    def test_login_and_csrf(self):
        c=self.app.test_client(); c.get('/')
        self.assertEqual(c.post('/login',data={'username':'parent','password':'Madrasa-Demo2026'}).status_code,400)
        self.assertEqual(self.post(c,'/login',username='parent',password='not-good').status_code,302)
        self.assertIn('غير صحيحة',c.get('/').get_data(as_text=True))
        student=self.login('student')
        self.assertEqual(self.post(student,'/logout').status_code,302)
        student.get('/')
        self.assertEqual(self.post(student,'/tasks/4/respond',answer='لا',action='submit').status_code,401)

if __name__=='__main__': unittest.main()
