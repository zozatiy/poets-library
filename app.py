import os
import re
import secrets
import sqlite3
from datetime import date
from functools import wraps

from flask import (Flask, render_template, request, redirect, url_for, session, g, flash, abort)
from werkzeug.security import generate_password_hash, check_password_hash

from data import POETS, BOOKS, GENRES, LEVELS, STATUS, MOODS, LEVEL_TIPS

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "poets.db")
KEY_PATH = os.path.join(BASE, "secret.key")

POET_BY_SLUG = {p["slug"]: p for p in POETS}
BOOK_BY_ID = {b["id"]: b for b in BOOKS}


def load_key():
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    if not os.path.exists(KEY_PATH):
        with open(KEY_PATH, "w") as f:
            f.write(secrets.token_hex(32))
    with open(KEY_PATH) as f:
        return f.read().strip()


app = Flask(__name__)
app.secret_key = load_key()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")


# ---------------- قاعدة البيانات ----------------
def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d is not None:
        d.close()


def init_db():
    con = sqlite3.connect(DB_PATH)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      username TEXT UNIQUE NOT NULL,
      display_name TEXT NOT NULL,
      password_hash TEXT NOT NULL,
      age INTEGER, level TEXT, genre TEXT, goal INTEGER DEFAULT 12,
      created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS shelf(
      user_id INTEGER NOT NULL, book_id TEXT NOT NULL, status TEXT NOT NULL,
      updated_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(user_id, book_id));
    CREATE TABLE IF NOT EXISTS fav_poets(
      user_id INTEGER NOT NULL, slug TEXT NOT NULL, PRIMARY KEY(user_id, slug));
    """)
    con.commit()
    con.close()


init_db()


# ---------------- الجلسة والحماية ----------------
def csrf():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


@app.before_request
def load_user():
    g.user = None
    uid = session.get("uid")
    if uid:
        g.user = db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if g.user is None:
            session.pop("uid", None)
    if request.method == "POST":
        tok = session.get("_csrf")
        if not tok or tok != request.form.get("_csrf"):
            abort(400)


@app.context_processor
def inject():
    shelf = {}
    if g.user:
        rows = db().execute("SELECT book_id,status FROM shelf WHERE user_id=?", (g.user["id"],)).fetchall()
        shelf = {r["book_id"]: r["status"] for r in rows}
    return dict(user=g.user, shelf=shelf, csrf=csrf, STATUS=STATUS, nav=request.endpoint)


def login_required(fn):
    @wraps(fn)
    def wrap(*a, **kw):
        if not g.user:
            flash("يلزم تسجيل الدخول أولاً.", "error")
            return redirect(url_for("login"))
        return fn(*a, **kw)
    return wrap


def safe_next(default):
    n = request.form.get("next") or ""
    return n if n.startswith("/") and not n.startswith("//") else default


# ---------------- أدوات ----------------
def norm(s):
    s = re.sub(r"[\u064B-\u065F\u0640]", "", s or "")
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه")):
        s = s.replace(a, b)
    return s.strip().lower()


def poet_matches(p, q):
    hay = " ".join([p["name"], p["country"], p["era"], p["bio"]] + [x["title"] for x in p["poems"]])
    return q in norm(hay)


def book_matches(b, q):
    return q in norm(" ".join([b["title"], b["author"], b["genre"], b["about"]]))


def parse_age(v):
    v = (v or "").strip()
    if not v:
        return None
    if v.isdigit() and 5 <= int(v) <= 100:
        return int(v)
    raise ValueError


def stats_for(user):
    rows = db().execute("SELECT status, COUNT(*) c FROM shelf WHERE user_id=? GROUP BY status", (user["id"],)).fetchall()
    c = {r["status"]: r["c"] for r in rows}
    goal = user["goal"] or 12
    done = c.get("done", 0)
    return dict(done=done, reading=c.get("reading", 0), want=c.get("want", 0), goal=goal,
                pct=min(100, round(done * 100 / goal)))


def done_ids():
    if not g.user:
        return set()
    rows = db().execute("SELECT book_id FROM shelf WHERE user_id=? AND status='done'", (g.user["id"],)).fetchall()
    return {r["book_id"] for r in rows}


# ---------------- الصفحات العامة ----------------
@app.route("/")
def index():
    q = request.args.get("q", "").strip()
    nq = norm(q)
    poets = [p for p in POETS if not nq or poet_matches(p, nq)]
    found = [b for b in BOOKS if nq and book_matches(b, nq)]
    names = list(MOODS.items())
    mood_name, mood = names[date.today().toordinal() % len(names)]
    return render_template(
        "index.html", poets=poets, q=q, found_books=found,
        wardi=[b for b in BOOKS if b["author"] == "علي الوردي"][:4],
        beginner=[b for b in BOOKS if b["level"] == "مبتدئ"][:4],
        daily=mood, stats=stats_for(g.user) if g.user else None)


@app.route("/poet/<slug>")
def poet(slug):
    p = POET_BY_SLUG.get(slug)
    if not p:
        abort(404)
    fav = False
    if g.user:
        fav = db().execute("SELECT 1 FROM fav_poets WHERE user_id=? AND slug=?", (g.user["id"], slug)).fetchone() is not None
    return render_template("poet.html", p=p, books=[b for b in BOOKS if b.get("poet") == slug], fav=fav)


@app.route("/books")
def books():
    genre = request.args.get("genre", "")
    level = request.args.get("level", "")
    q = norm(request.args.get("q", ""))
    items = [b for b in BOOKS if (not genre or b["genre"] == genre) and (not level or b["level"] == level)
             and (not q or book_matches(b, q))]
    return render_template("books.html", books=items, genres=GENRES, levels=LEVELS,
                           genre=genre, level=level, q=request.args.get("q", ""))


@app.route("/recommend")
def recommend():
    a = request.args
    age = level = None
    genre = ""
    ready = False
    note = ""
    if "age" in a or "level" in a:
        try:
            age = parse_age(a.get("age"))
        except ValueError:
            age = None
        level = a.get("level") if a.get("level") in LEVELS else None
        genre = a.get("genre") if a.get("genre") in GENRES else ""
        if age and level:
            ready = True
        else:
            flash("يلزم إدخال عمر صحيح (من 5 إلى 100) واختيار المستوى.", "error")
    elif g.user and g.user["age"] and g.user["level"]:
        age, level, genre = g.user["age"], g.user["level"], g.user["genre"] or ""
        ready = True
    fit, stretch = [], []
    if ready:
        eff = age
        if age < 12:
            eff = 12
            note = "المكتبة موجهة لمن بلغ الثانية عشرة فأكثر، وهذه أخف الاختيارات المتاحة."
        gone = done_ids()
        pool = [b for b in BOOKS if b["age"] <= eff and b["id"] not in gone and (not genre or b["genre"] == genre)]
        fit = [b for b in pool if b["level"] == level][:9]
        nxt = LEVELS.index(level) + 1
        if nxt < len(LEVELS):
            stretch = [b for b in pool if b["level"] == LEVELS[nxt]][:6]
    return render_template("recommend.html", ready=ready, age=age, level=level, genre=genre, fit=fit,
                           stretch=stretch, note=note, tip=LEVEL_TIPS.get(level, ""), genres=GENRES, levels=LEVELS)


@app.route("/mood")
def mood():
    m = request.args.get("m")
    picks = []
    if m in MOODS:
        gone = done_ids()
        picks = [b for b in BOOKS if m in b["mood"] and b["id"] not in gone][:6]
    else:
        m = None
    return render_template("mood.html", moods=MOODS, m=m, picks=picks)


@app.route("/listen")
def listen():
    return render_template("listen.html", poets=POETS, books=BOOKS)


# ---------------- الحسابات ----------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("account"))
    f = request.form
    if request.method == "POST":
        name = f.get("display_name", "").strip()
        username = f.get("username", "").strip().lower()
        pw = f.get("password", "")
        errs = []
        if not 2 <= len(name) <= 40:
            errs.append("الاسم الظاهر من حرفين إلى 40 حرفاً.")
        if not re.fullmatch(r"[A-Za-z0-9_\u0600-\u06FF]{3,24}", username):
            errs.append("اسم المستخدم من 3 إلى 24 حرفاً أو رقماً أو شرطة سفلية، دون مسافات.")
        if len(pw) < 6:
            errs.append("كلمة المرور لا تقل عن 6 أحرف.")
        if pw != f.get("confirm", ""):
            errs.append("كلمتا المرور غير متطابقتين.")
        try:
            age = parse_age(f.get("age"))
        except ValueError:
            age = None
            errs.append("العمر يكون بين 5 و100.")
        level = f.get("level") if f.get("level") in LEVELS else None
        if not errs and db().execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            errs.append("اسم المستخدم مستخدم من قبل، يُرجى اختيار اسم آخر.")
        if not errs:
            cur = db().execute(
                "INSERT INTO users(username,display_name,password_hash,age,level) VALUES(?,?,?,?,?)",
                (username, name, generate_password_hash(pw), age, level))
            db().commit()
            session.clear()
            session["uid"] = cur.lastrowid
            flash("تم إنشاء الحساب بنجاح. أهلاً بك في المكتبة.", "ok")
            return redirect(url_for("account"))
        for e in errs:
            flash(e, "error")
    return render_template("register.html", f=f, levels=LEVELS)


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("account"))
    if request.method == "POST":
        u = db().execute("SELECT * FROM users WHERE username=?", (request.form.get("username", "").strip().lower(),)).fetchone()
        if u and check_password_hash(u["password_hash"], request.form.get("password", "")):
            session.clear()
            session["uid"] = u["id"]
            return redirect(url_for("account"))
        flash("اسم المستخدم أو كلمة المرور غير صحيحة.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("تم تسجيل الخروج.", "ok")
    return redirect(url_for("index"))


@app.route("/account")
@login_required
def account():
    rows = db().execute("SELECT book_id,status FROM shelf WHERE user_id=? ORDER BY updated_at DESC", (g.user["id"],)).fetchall()
    by = {"reading": [], "want": [], "done": []}
    for r in rows:
        b = BOOK_BY_ID.get(r["book_id"])
        if b and r["status"] in by:
            by[r["status"]].append(b)
    favs = [POET_BY_SLUG[r["slug"]] for r in db().execute("SELECT slug FROM fav_poets WHERE user_id=?", (g.user["id"],)).fetchall()
            if r["slug"] in POET_BY_SLUG]
    return render_template("account.html", by=by, favs=favs, stats=stats_for(g.user), levels=LEVELS, genres=GENRES)


@app.route("/account/profile", methods=["POST"])
@login_required
def update_profile():
    f = request.form
    name = f.get("display_name", "").strip()
    try:
        age = parse_age(f.get("age"))
        goal = int(f.get("goal") or 12)
        assert 1 <= goal <= 365 and 2 <= len(name) <= 40
    except (ValueError, AssertionError):
        flash("تعذّر الحفظ، تحقق من صحة القيم المدخلة.", "error")
        return redirect(url_for("account"))
    level = f.get("level") if f.get("level") in LEVELS else None
    genre = f.get("genre") if f.get("genre") in GENRES else None
    db().execute("UPDATE users SET display_name=?, age=?, level=?, genre=?, goal=? WHERE id=?",
                 (name, age, level, genre, goal, g.user["id"]))
    db().commit()
    flash("تم حفظ البيانات.", "ok")
    return redirect(url_for("account"))


@app.route("/shelf/<book_id>", methods=["POST"])
@login_required
def set_shelf(book_id):
    if book_id not in BOOK_BY_ID:
        abort(404)
    status = request.form.get("status")
    if status == "remove":
        db().execute("DELETE FROM shelf WHERE user_id=? AND book_id=?", (g.user["id"], book_id))
    elif status in STATUS:
        db().execute(
            "INSERT INTO shelf(user_id,book_id,status) VALUES(?,?,?) "
            "ON CONFLICT(user_id,book_id) DO UPDATE SET status=excluded.status, updated_at=CURRENT_TIMESTAMP",
            (g.user["id"], book_id, status))
    else:
        abort(400)
    db().commit()
    return redirect(safe_next(url_for("account")))


@app.route("/fav/<slug>", methods=["POST"])
@login_required
def toggle_fav(slug):
    if slug not in POET_BY_SLUG:
        abort(404)
    has = db().execute("SELECT 1 FROM fav_poets WHERE user_id=? AND slug=?", (g.user["id"], slug)).fetchone()
    if has:
        db().execute("DELETE FROM fav_poets WHERE user_id=? AND slug=?", (g.user["id"], slug))
    else:
        db().execute("INSERT INTO fav_poets(user_id,slug) VALUES(?,?)", (g.user["id"], slug))
    db().commit()
    return redirect(safe_next(url_for("poet", slug=slug)))


@app.errorhandler(404)
def not_found(_):
    return render_template("message.html", title="الصفحة غير موجودة", text="الرابط غير صحيح أو أن الصفحة نُقلت."), 404


@app.errorhandler(400)
def bad_request(_):
    return render_template("message.html", title="تعذّر تنفيذ الطلب",
                           text="انتهت صلاحية الصفحة. يُرجى العودة وتحديثها ثم المحاولة مرة أخرى."), 400


if __name__ == "__main__":
    app.run(debug=True)
