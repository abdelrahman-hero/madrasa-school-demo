"""Arabic school platform for fictional data only. Run: python app.py"""
import os
import secrets
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from flask import Flask, abort, flash, g, redirect, render_template, request, session, send_from_directory
from werkzeug.security import check_password_hash, generate_password_hash

ROOT = Path(__file__).resolve().parent
LABEL = dict(student='طالب', parent='ولي أمر', teacher='معلّم')
STATES = dict(new='لم يُحل بعد', draft='مسودة', review='بانتظار التوقيع', signed='موقّع', graded='تم التصحيح')
SCHEMA = '''
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, name TEXT NOT NULL, role TEXT NOT NULL, password TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS family(parent INTEGER REFERENCES users, student INTEGER REFERENCES users, PRIMARY KEY(parent,student));
CREATE TABLE IF NOT EXISTS subjects(id INTEGER PRIMARY KEY, name TEXT NOT NULL, icon TEXT NOT NULL, book TEXT NOT NULL, lesson TEXT NOT NULL, notes TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS classes(id INTEGER PRIMARY KEY, subject INTEGER REFERENCES subjects, teacher INTEGER REFERENCES users, title TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS enrollment(class INTEGER REFERENCES classes, student INTEGER REFERENCES users, PRIMARY KEY(class,student));
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, class INTEGER NOT NULL REFERENCES classes, title TEXT NOT NULL, prompt TEXT NOT NULL, due TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS work(id INTEGER PRIMARY KEY, task INTEGER NOT NULL REFERENCES tasks, student INTEGER NOT NULL REFERENCES users, answer TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('draft','review','signed','graded')), signature INTEGER REFERENCES users, signed_at TEXT, score INTEGER CHECK(score BETWEEN 0 AND 100), feedback TEXT, UNIQUE(task,student));
'''

def create_app(database=None):
    data = Path(database or os.environ.get('MADRASA_DB', ROOT / 'instance' / 'madrasa.sqlite3'))
    data.parent.mkdir(parents=True, exist_ok=True)
    app = Flask(__name__, static_folder=None, template_folder=str(ROOT))
    app.config.update(SECRET_KEY=os.environ.get('MADRASA_SESSION_KEY') or secrets.token_hex(32), SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SAMESITE='Strict', SESSION_COOKIE_SECURE=os.environ.get('MADRASA_HTTPS') == '1', MAX_CONTENT_LENGTH=65536,
                      PERMANENT_SESSION_LIFETIME=timedelta(hours=4))

    def db():
        if 'db' not in g:
            g.db = sqlite3.connect(data)
            g.db.row_factory = sqlite3.Row
            g.db.execute('PRAGMA foreign_keys=ON')
        return g.db

    @app.teardown_appcontext
    def cleanup(_):
        if 'db' in g:
            g.db.close()

    def rows(sql, *params):
        return db().execute(sql, params).fetchall()

    def one(sql, *params):
        return db().execute(sql, params).fetchone()

    def change(sql, *params):
        with db():
            return db().execute(sql, params).rowcount

    with app.app_context():
        d = db()
        d.executescript(SCHEMA)
        with d:
            d.execute('BEGIN IMMEDIATE')
            if not one('SELECT 1 FROM users LIMIT 1'):
                accounts = [(1,'student','سارة النور','student'), (2,'parent','هدى النور','parent'), (3,'arabic','أحمد ياسين','teacher'), (4,'islamic','مريم علي','teacher'), (5,'student2','عمر حسن','student'), (6,'parent2','أمينة حسن','parent')]
                d.executemany('INSERT INTO users VALUES (?,?,?,?,?)', [a+(generate_password_hash('Madrasa-Demo2026'),) for a in accounts])
                d.executemany('INSERT INTO family VALUES (?,?)', [(2,1),(6,5)])
                d.executemany('INSERT INTO subjects VALUES (?,?,?,?,?,?)', [(1,'اللغة العربية','ع','مهارات اللغة العربية','الجملة الاسمية','تبدأ الجملة الاسمية باسم. تتكون غالباً من مبتدأ وخبر: الكتابُ مفيدٌ. جرّب تحديد المبتدأ والخبر في: السماءُ صافيةٌ.'),(2,'التربية الإسلامية','✦','مبادئ التربية الإسلامية','الأمانة في التعامل','الأمانة أن نحفظ ما ائتمننا عليه الآخرون. من أمثلتها ردّ المفقودات وإتمام العمل كما اتفقنا عليه.')])
                d.executemany('INSERT INTO classes VALUES (?,?,?,?)', [(1,1,3,'الصف السادس · أ'),(2,2,4,'الصف السادس · أ')])
                d.executemany('INSERT INTO enrollment VALUES (?,?)', [(1,1),(2,1),(1,5)])
                deadlines = [(date.today()+timedelta(days=n)).isoformat() for n in (-10,-6,-2,3,5)]
                d.executemany('INSERT INTO tasks VALUES (?,?,?,?,?)', [(1,1,'القراءة والفهم','اكتب الفكرة الرئيسة في جملة.',deadlines[0]), (2,2,'الصدق في الحياة','اذكر مثالاً على الصدق في المدرسة.',deadlines[1]), (3,1,'علامات الترقيم','اكتب جملتين واضبط علامات الترقيم.',deadlines[2]), (4,1,'الجملة الاسمية','اكتب ثلاث جمل اسمية وحدد المبتدأ والخبر في كل جملة.',deadlines[3]), (5,2,'الأمانة في التعامل','اذكر موقفاً يوضح كيف تحافظ على الأمانة.',deadlines[4])])
                d.executemany("INSERT INTO work(task,student,answer,state,signature,signed_at,score,feedback) VALUES (?,1,?,'graded',2,?,?,?)", [(1,'النص يتحدث عن أهمية القراءة اليومية.',deadlines[0],82,'الفكرة صحيحة.'),(2,'أن أقول الحقيقة حتى إذا أخطأت.',deadlines[1],94,'مثال واضح.'),(3,'هل حضرت؟ نعم، حضرت مبكراً.',deadlines[2],88,'استخدام جيد لعلامات الترقيم.')])

    @app.before_request
    def secure_request():
        if 'csrf' not in session:
            session['csrf'] = secrets.token_urlsafe(32)
        if request.method == 'POST' and not secrets.compare_digest(request.form.get('csrf',''), session['csrf']):
            abort(400, 'لم يمكن التحقق من النموذج. افتح الصفحة وحاول مرة أخرى.')
        g.user = one('SELECT id,username,name,role FROM users WHERE id=?', session.get('uid'))

    @app.after_request
    def headers(response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = "default-src 'self'; style-src 'self' 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        return response

    def require(role):
        if not g.user:
            abort(401)
        if g.user['role'] != role:
            abort(403)
        return g.user['id']

    def field(key, size):
        value = request.form.get(key, '').strip()
        if not 0 < len(value) <= size:
            abort(400, 'راجع الحقول المطلوبة وطول النص.')
        return value

    @app.errorhandler(400)
    @app.errorhandler(401)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(409)
    @app.errorhandler(413)
    def error(e):
        text = {401:'سجّل الدخول أولاً.',403:'هذا الإجراء غير متاح لهذا الحساب.',404:'المحتوى غير متاح لهذا الحساب.',409:'تغيّرت حالة الواجب. ارجع للوحة وأعد المحاولة.',413:'البيانات المرسلة أكبر من الحد المسموح.'}
        return render_template('school.html', error=text.get(e.code,e.description)), e.code

    @app.get('/school.css')
    def stylesheet():
        return send_from_directory(ROOT, 'school.css')

    @app.post('/login')
    def login():
        user = one('SELECT * FROM users WHERE username=?', field('username',40).lower())
        password = field('password',128)
        if not user or not check_password_hash(user['password'], password):
            flash('اسم المستخدم أو كلمة المرور غير صحيحة.','bad')
            return redirect('/')
        session.clear(); session['uid'] = user['id']; session.permanent = True
        return redirect('/')

    @app.post('/logout')
    def logout():
        session.clear()
        return redirect('/')

    @app.get('/')
    def index():
        if not g.user:
            return render_template('school.html')
        uid, role = g.user['id'], g.user['role']
        nav = request.args.get('view','home')
        context = dict(nav=nav, LABEL=LABEL, STATES=STATES, default_due=(date.today()+timedelta(days=7)).isoformat())
        if role == 'teacher':
            classes = rows('SELECT c.*,s.name,s.icon FROM classes c JOIN subjects s ON s.id=c.subject WHERE c.teacher=?',uid)
            roster = rows('SELECT u.name AS student,s.name AS subject,c.title FROM enrollment e JOIN classes c ON c.id=e.class JOIN users u ON u.id=e.student JOIN subjects s ON s.id=c.subject WHERE c.teacher=? ORDER BY u.name',uid)
            tasks = rows("SELECT t.*,s.name AS subject,s.icon FROM tasks t JOIN classes c ON c.id=t.class JOIN subjects s ON s.id=c.subject WHERE c.teacher=? ORDER BY t.id DESC",uid)
            inbox = rows("""SELECT w.*,t.title,s.name AS subject,s.icon,u.name AS student,p.name AS signer FROM work w JOIN tasks t ON t.id=w.task JOIN classes c ON c.id=t.class JOIN subjects s ON s.id=c.subject JOIN users u ON u.id=w.student JOIN users p ON p.id=w.signature WHERE c.teacher=? AND w.state IN ('signed','graded') ORDER BY (w.state='signed') DESC,w.id DESC""",uid)
            context.update(classes=classes,roster=roster,tasks=tasks,work=inbox,pending=sum(w['state']=='signed' for w in inbox))
        else:
            student = g.user
            if role == 'parent':
                children = rows('SELECT u.id,u.name FROM family f JOIN users u ON u.id=f.student WHERE f.parent=? ORDER BY u.id',uid)
                student = next((s for s in children if str(s['id']) == request.args.get('child')), children[0] if children and not request.args.get('child') else None)
                if student is None: abort(404)
                context['children'] = children
            sid=student['id']
            courses = rows('SELECT s.*,c.title,u.name AS teacher FROM enrollment e JOIN classes c ON c.id=e.class JOIN subjects s ON s.id=c.subject JOIN users u ON u.id=c.teacher WHERE e.student=? ORDER BY s.id',sid)
            work = rows("""SELECT t.id AS task,t.title,t.prompt,t.due,s.name AS subject,s.icon,w.id,w.answer,COALESCE(w.state,'new') AS state,w.score,w.feedback,w.signed_at FROM enrollment e JOIN classes c ON c.id=e.class JOIN subjects s ON s.id=c.subject JOIN tasks t ON t.class=c.id LEFT JOIN work w ON w.task=t.id AND w.student=e.student WHERE e.student=? ORDER BY t.due DESC,t.id DESC""",sid)
            graded = [w for w in reversed(work) if w['state']=='graded']
            results = [(c['name'], round(sum(scores)/len(scores)) if (scores:=[w['score'] for w in graded if w['subject']==c['name']]) else None) for c in courses]
            context.update(student=student,courses=courses,work=work,graded=graded,results=results,avg=round(sum(w['score'] for w in graded)/len(graded)) if graded else None,pending=sum(w['state']=='review' for w in work))
        return render_template('school.html',**context)

    @app.post('/tasks')
    def publish():
        uid = require('teacher')
        cid = request.form.get('class',type=int)
        if not one('SELECT 1 FROM classes WHERE id=? AND teacher=?',cid,uid): abort(404)
        try: due = date.fromisoformat(field('due',10)).isoformat()
        except ValueError: abort(400,'أدخل تاريخ تسليم صالحاً.')
        change('INSERT INTO tasks(class,title,prompt,due) VALUES (?,?,?,?)',cid,field('title',100),field('prompt',1800),due)
        flash('نُشر الواجب لطلاب المادة.')
        return redirect('/?view=tasks')

    @app.post('/tasks/<int:tid>/respond')
    def respond(tid):
        uid = require('student')
        if not one('SELECT 1 FROM tasks t JOIN enrollment e ON e.class=t.class WHERE t.id=? AND e.student=?',tid,uid): abort(404)
        state = {'save':'draft','submit':'review'}.get(request.form.get('action'))
        if state is None: abort(400)
        updated = change("""INSERT INTO work(task,student,answer,state) VALUES(?,?,?,?) ON CONFLICT(task,student) DO UPDATE SET answer=excluded.answer,state=excluded.state WHERE work.state='draft'""",tid,uid,field('answer',2500),state)
        if not updated: abort(409)
        flash('أُرسل الحل إلى ولي الأمر.' if state=='review' else 'حُفظت المسودة.')
        return redirect('/?view=tasks')

    @app.post('/work/<int:wid>/sign')
    def sign(wid):
        uid = require('parent')
        work = one('SELECT w.student FROM work w JOIN family f ON f.student=w.student WHERE f.parent=? AND w.id=?',uid,wid)
        if not work: abort(404)
        if request.form.get('confirm') != 'yes': abort(400,'أكد التوقيع التجريبي أولاً.')
        if not change("UPDATE work SET state='signed',signature=?,signed_at=CURRENT_TIMESTAMP WHERE id=? AND state='review'",uid,wid): abort(409)
        flash('تم التوقيع التجريبي وإرسال الحل إلى معلّم المادة.')
        return redirect(f'/?view=tasks&child={work["student"]}')

    @app.post('/work/<int:wid>/grade')
    def grade(wid):
        uid = require('teacher')
        if not one('SELECT 1 FROM work w JOIN tasks t ON t.id=w.task JOIN classes c ON c.id=t.class WHERE w.id=? AND c.teacher=?',wid,uid): abort(404)
        points = request.form.get('score',type=int)
        if points is None or points not in range(101): abort(400,'الدرجة لازم تكون من 0 إلى 100.')
        feedback = request.form.get('feedback','').strip()
        if len(feedback)>600: abort(400)
        if not change("UPDATE work SET state='graded',score=?,feedback=? WHERE id=? AND state='signed' AND signature IS NOT NULL",points,feedback,wid): abort(409)
        flash('حُفظت الدرجة وظهرت للطالب وولي الأمر.')
        return redirect('/?view=review')

    return app

if __name__ == '__main__':
    create_app().run(host='127.0.0.1',port=int(os.environ.get('PORT','5000')),debug=False)
