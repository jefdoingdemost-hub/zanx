
import os
from datetime import datetime
from functools import wraps

from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, send_from_directory, session
)
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, login_user, logout_user, login_required,
    current_user, UserMixin
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
import stripe

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET", "dev-secret-change-me")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(BASE_DIR, "zanx.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024  # 30MB

db = SQLAlchemy(app)

login_manager = LoginManager(app)
login_manager.login_view = "admin_login"

# Stripe
stripe.api_key = os.environ.get("STRIPE_SECRET", "")
APP_BASE_URL = os.environ.get("APP_BASE_URL", "http://localhost:5000")
APPLICATION_AMOUNT = int(os.environ.get("APPLICATION_AMOUNT", "200"))  # cents
APPLICATION_CURRENCY = os.environ.get("APPLICATION_CURRENCY", "usd")

ALLOWED_EXTENSIONS = {"mp3", "wav", "aac", "m4a", "flac", "zip"}

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

# Models
class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="member")  # owner, member

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class News(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Application(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    links = db.Column(db.Text, nullable=True)
    demo_filename = db.Column(db.String(255), nullable=False)
    stripe_session_id = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def staff_required(f):
    @wraps(f)
    @login_required
    def wrapper(*args, **kwargs):
        if current_user.role not in {"owner", "member"}:
            flash("Not authorized.")
            return redirect(url_for("index"))
        return f(*args, **kwargs)
    return wrapper


@app.template_global()
def now():
    return datetime.utcnow()


@app.cli.command("db-init")
def db_init():
    db.create_all()
    admin_email = os.environ.get("ADMIN_EMAIL", "admin@zanxrecords.co")
    admin_password = os.environ.get("ADMIN_PASSWORD", "changeme")
    existing = User.query.filter_by(email=admin_email).first()
    if not existing:
        owner = User(email=admin_email, role="owner")
        owner.set_password(admin_password)
        db.session.add(owner)
        db.session.commit()
        print(f"Owner created -> {admin_email}")
    else:
        print("Owner already exists")
    print("DB ready.")


# Public routes
@app.route("/")
def index():
    news_items = News.query.order_by(News.created_at.desc()).all()
    return render_template("index.html", news_items=news_items)


@app.route("/apply", methods=["GET"])
def apply():
    return render_template("apply.html")


@app.post("/create-checkout-session")
def create_checkout_session():
    if not stripe.api_key:
        flash("Stripe secret key is not set. Ask the site owner to configure payments.")
        return redirect(url_for("apply"))
    try:
        checkout_session = stripe.checkout.Session.create(
            mode="payment",
            line_items=[{
                "price_data": {
                    "currency": APPLICATION_CURRENCY,
                    "product_data": {"name": "Zanx Records Application Fee"},
                    "unit_amount": APPLICATION_AMOUNT,
                },
                "quantity": 1,
            }],
            success_url=f"{APP_BASE_URL}{url_for('apply_complete')}?session_id={{CHECKOUT_SESSION_ID}}",
            cancel_url=f"{APP_BASE_URL}{url_for('apply')}",
        )
        return redirect(checkout_session.url, code=303)
    except Exception as e:
        flash(f"Stripe error: {e}")
        return redirect(url_for("apply"))


@app.get("/apply/complete")
def apply_complete():
    session_id = request.args.get("session_id")
    if not session_id:
        flash("Missing payment session.")
        return redirect(url_for("apply"))
    # Verify with Stripe
    try:
        s = stripe.checkout.Session.retrieve(session_id)
        if s.payment_status != "paid":
            flash("Payment not completed.")
            return redirect(url_for("apply"))
    except Exception as e:
        flash(f"Stripe verification failed: {e}")
        return redirect(url_for("apply"))
    return render_template("apply_complete.html", session_id=session_id)


@app.post("/apply/submit")
def submit_application():
    session_id = request.form.get("session_id")
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    links = request.form.get("links", "").strip()
    file = request.files.get("demo")

    if not (session_id and name and email and file):
        flash("All fields are required.")
        return redirect(url_for("apply"))

    # Verify payment again (server-side)
    try:
        s = stripe.checkout.Session.retrieve(session_id)
        if s.payment_status != "paid":
            flash("Payment not completed.")
            return redirect(url_for("apply"))
    except Exception as e:
        flash(f"Stripe verification failed: {e}")
        return redirect(url_for("apply"))

    if file and allowed_file(file.filename):
        filename = secure_filename(f"{datetime.utcnow().strftime('%Y%m%d%H%M%S')}_{file.filename}")
        save_path = os.path.join(UPLOAD_DIR, filename)
        file.save(save_path)
    else:
        flash("Invalid file type. Allowed: mp3, wav, aac, m4a, flac, zip")
        return redirect(url_for("apply"))

    app_obj = Application(
        name=name, email=email, links=links,
        demo_filename=filename, stripe_session_id=session_id
    )
    db.session.add(app_obj)
    db.session.commit()
    flash("Application submitted. We’ll be in touch!")
    return redirect(url_for("index"))


# Admin auth
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for("admin_dashboard"))
        flash("Invalid credentials.")
    return render_template("admin_login.html")


@app.get("/admin/logout")
def logout():
    logout_user()
    return redirect(url_for("index"))


# Admin dashboard
@app.get("/admin")
@staff_required
def admin_dashboard():
    news_items = News.query.order_by(News.created_at.desc()).all()
    applications = Application.query.order_by(Application.created_at.desc()).all()
    users = User.query.order_by(User.role.desc(), User.id.asc()).all()
    return render_template("admin_dashboard.html", news_items=news_items, applications=applications, users=users)


@app.post("/admin/news")
@staff_required
def create_news():
    title = request.form.get("title", "").strip()
    body = request.form.get("body", "").strip()
    if not title or not body:
        flash("Title and body required.")
        return redirect(url_for("admin_dashboard"))
    n = News(title=title, body=body)
    db.session.add(n)
    db.session.commit()
    flash("News published.")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/news/<int:news_id>/edit", methods=["GET", "POST"])
@staff_required
def edit_news(news_id):
    news = db.session.get(News, news_id)
    if not news:
        flash("Not found.")
        return redirect(url_for("admin_dashboard"))
    if request.method == "POST":
        news.title = request.form.get("title", news.title).strip()
        news.body = request.form.get("body", news.body).strip()
        db.session.commit()
        flash("News updated.")
        return redirect(url_for("admin_dashboard"))
    return render_template("edit_news.html", news=news)


@app.get("/admin/news/<int:news_id>/delete")
@staff_required
def delete_news(news_id):
    news = db.session.get(News, news_id)
    if news:
        db.session.delete(news)
        db.session.commit()
        flash("News deleted.")
    return redirect(url_for("admin_dashboard"))


@app.post("/admin/members/add")
@staff_required
def add_member():
    # Only owner can add members
    if current_user.role != "owner":
        flash("Only the owner can add members.")
        return redirect(url_for("admin_dashboard"))
    count_members = User.query.filter(User.role == "member").count()
    if count_members >= 3:
        flash("Member limit reached (max 3).")
        return redirect(url_for("admin_dashboard"))
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "").strip()
    if not email or not password:
        flash("Email and password required.")
        return redirect(url_for("admin_dashboard"))
    if User.query.filter_by(email=email).first():
        flash("User already exists.")
        return redirect(url_for("admin_dashboard"))
    u = User(email=email, role="member")
    u.set_password(password)
    db.session.add(u)
    db.session.commit()
    flash("Member added.")
    return redirect(url_for("admin_dashboard"))


@app.get("/admin/members/<int:user_id>/remove")
@staff_required
def remove_member(user_id):
    # Only owner can remove members
    if current_user.role != "owner":
        flash("Only the owner can remove members.")
        return redirect(url_for("admin_dashboard"))
    u = db.session.get(User, user_id)
    if u and u.role == "member":
        db.session.delete(u)
        db.session.commit()
        flash("Member removed.")
    else:
        flash("Cannot remove this user.")
    return redirect(url_for("admin_dashboard"))


# File download (staff only)
@app.get("/admin/applications/<int:app_id>/download")
@staff_required
def download_demo(app_id):
    a = db.session.get(Application, app_id)
    if not a:
        flash("Not found.")
        return redirect(url_for("admin_dashboard"))
    return send_from_directory(UPLOAD_DIR, a.demo_filename, as_attachment=True)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
