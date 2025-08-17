import os, datetime, json
from flask import Flask, render_template, request, redirect, url_for, session, flash, g
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

# ---------- Config ----------
APP_PORT = int(os.getenv("APP_PORT", 8080))
SECRET_KEY = os.getenv("SECRET_KEY", "change-me-for-dev")
DB_PATH = os.getenv("DATABASE_URL", "sqlite:///sensi_real.db")

app = Flask(__name__)
app.config["SECRET_KEY"] = SECRET_KEY
app.config["SQLALCHEMY_DATABASE_URI"] = DB_PATH
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)

# ---------- Models ----------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120))
    email = db.Column(db.String(200), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    subscribed_until = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    def check_password(self, pw): return check_password_hash(self.password_hash, pw)

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    category = db.Column(db.String(120))
    price = db.Column(db.Float, nullable=False)
    description = db.Column(db.String(1000))
    image = db.Column(db.String(300))  # (optional) link or placeholder

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    items = db.Column(db.String(3000))     # JSON: [{"product_id":..,"name":..,"qty":..,"price":..}]
    total = db.Column(db.Float, default=0.0)
    status = db.Column(db.String(50), default="pending")
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)

class Booking(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    service = db.Column(db.String(200))
    date = db.Column(db.String(50))
    time = db.Column(db.String(50))
    status = db.Column(db.String(50), default="scheduled")
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)

# ---------- Helpers ----------
def current_user():
    uid = session.get("user_id")
    return User.query.get(uid) if uid else None

@app.before_request
def load_user():
    g.user = current_user()
    session.setdefault("cart", [])  # cart = list of {id, name, price, qty}

def login_required(f):
    from functools import wraps
    @wraps(f)
    def inner(*a, **kw):
        if not g.user:
            flash("Please log in first.")
            return redirect(url_for("login"))
        return f(*a, **kw)
    return inner

# ---------- Auth ----------
@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name")
        email = request.form.get("email")
        password = request.form.get("password")
        if not email or not password:
            flash("Email and password required.")
            return redirect(url_for("register"))
        if User.query.filter_by(email=email).first():
            flash("Email already registered.")
            return redirect(url_for("register"))
        u = User(name=name, email=email, password_hash=generate_password_hash(password))
        db.session.add(u); db.session.commit()
        session["user_id"] = u.id
        flash("Registered successfully.")
        return redirect(url_for("dashboard"))
    return render_template("register.html")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email"); password = request.form.get("password")
        u = User.query.filter_by(email=email).first()
        if not u or not u.check_password(password):
            flash("Invalid credentials.")
            return redirect(url_for("login"))
        session["user_id"] = u.id
        flash("Logged in.")
        return redirect(url_for("dashboard"))
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.pop("user_id", None)
    flash("Logged out.")
    return redirect(url_for("home"))

# ---------- Catalog / Cart / Orders ----------
@app.route("/")
def home():
    products = Product.query.order_by(Product.category, Product.name).all()
    categories = {}
    for p in products:
        categories.setdefault(p.category or "General", []).append(p)
    return render_template("home.html", categories=categories)

@app.route("/cart")
def cart():
    c = session.get("cart", [])
    total = sum(i["price"] * i["qty"] for i in c)
    return render_template("cart.html", cart=c, total=total)

@app.route("/cart/add/<int:pid>", methods=["POST"])
def cart_add(pid):
    p = Product.query.get_or_404(pid)
    qty = int(request.form.get("qty", 1))
    c = session.get("cart", [])
    found = False
    for i in c:
        if i["id"] == p.id:
            i["qty"] += qty
            found = True
            break
    if not found:
        c.append({"id": p.id, "name": p.name, "price": p.price, "qty": qty})
    session["cart"] = c
    flash(f"Added {qty} × {p.name} to cart.")
    return redirect(url_for("home"))

@app.route("/cart/clear", methods=["POST"])
def cart_clear():
    session["cart"] = []
    flash("Cart cleared.")
    return redirect(url_for("cart"))

@app.route("/checkout", methods=["GET","POST"])
@login_required
def checkout():
    c = session.get("cart", [])
    if request.method == "POST":
        if not c:
            flash("Your cart is empty.")
            return redirect(url_for("cart"))
        total = sum(i["price"] * i["qty"] for i in c)
        o = Order(user_id=g.user.id, items=json.dumps(c), total=total, status="paid")  # mock paid
        db.session.add(o); db.session.commit()
        session["cart"] = []
        flash(f"Order #{o.id} placed. Total GHS {total:.2f}.")
        return redirect(url_for("dashboard"))
    total = sum(i["price"] * i["qty"] for i in c)
    return render_template("checkout.html", cart=c, total=total)

# ---------- Bookings ----------
@app.route("/booking", methods=["GET","POST"])
@login_required
def booking():
    if request.method == "POST":
        service = request.form.get("service") or "Installation"
        date = request.form.get("date"); time = request.form.get("time")
        if not (date and time):
            flash("Please pick date and time.")
            return redirect(url_for("booking"))
        b = Booking(user_id=g.user.id, service=service, date=date, time=time)
        db.session.add(b); db.session.commit()
        flash(f"Booking #{b.id} created for {date} {time}.")
        return redirect(url_for("dashboard"))
    # realistic services:
    services = ["Device Repair", "Smart Device Installation", "Networking Setup", "IT Consultation"]
    return render_template("booking.html", services=services)

# ---------- Subscriptions ----------
@app.route("/subscribe", methods=["GET","POST"])
@login_required
def subscribe():
    plans = {
        "premium_support":"24/7 remote troubleshooting",
        "cloud_backup":"Secure cloud backups (100GB)",
        "smart_monitoring":"Real-time smart home monitoring",
        "upgrade_plan":"Annual device upgrade discount"
    }
    if request.method == "POST":
        plan = request.form.get("plan", "premium_support")
        until = datetime.datetime.utcnow() + datetime.timedelta(days=30)
        g.user.subscribed_until = until
        db.session.commit()
        flash(f"Subscribed to {plan.replace('_',' ').title()} until {until.date()}.")
        return redirect(url_for("dashboard"))
    return render_template("subscribe.html", plans=plans, subscribed_until=g.user.subscribed_until)

# ---------- Dashboard ----------
@app.route("/dashboard")
@login_required
def dashboard():
    orders = Order.query.filter_by(user_id=g.user.id).order_by(Order.created_at.desc()).all()
    bookings = Booking.query.filter_by(user_id=g.user.id).order_by(Booking.created_at.desc()).all()
    return render_template("dashboard.html", orders=orders, bookings=bookings, subscribed_until=g.user.subscribed_until)

# ---------- Health ----------
@app.route("/health")
def health():
    return {"status":"ok","time":datetime.datetime.utcnow().isoformat()+"Z"}

# ---------- Seed data ----------
def seed():
    if Product.query.count() == 0:
        data = [
            # Smartphones & Tablets
            ("Samsung Galaxy S24", "Smartphones & Tablets", 6899.00, "Flagship Android phone.", ""),
            ("iPhone 15", "Smartphones & Tablets", 7999.00, "Apple iPhone 15.", ""),
            ("iPad Air", "Smartphones & Tablets", 5599.00, "10.9-inch tablet.", ""),
            # Laptops & Accessories
            ("Dell XPS 13", "Laptops & Accessories", 10499.00, "Ultra-portable laptop.", ""),
            ("MacBook Air M2", "Laptops & Accessories", 11499.00, "Apple silicon laptop.", ""),
            ("Logitech MX Master 3S", "Laptops & Accessories", 899.00, "Ergonomic mouse.", ""),
            # Smart Home Devices
            ("Smart LED Bulb (E27)", "Smart Home Devices", 129.00, "App‑controlled bulb.", ""),
            ("Smart Thermostat", "Smart Home Devices", 1299.00, "Energy saving thermostat.", ""),
            ("Doorbell Camera", "Smart Home Devices", 999.00, "HD video doorbell.", ""),
            # Networking Equipment
            ("TP-Link Archer AX55 Router", "Networking Equipment", 1299.00, "Wi‑Fi 6 router.", ""),
            ("Google Nest WiFi 2‑pack", "Networking Equipment", 2399.00, "Mesh Wi‑Fi system.", ""),
        ]
        for n,c,pr,d,img in data:
            db.session.add(Product(name=n, category=c, price=pr, description=d, image=img))
        # demo user
        if not User.query.filter_by(email="demo@sensi.local").first():
            db.session.add(User(name="Demo", email="demo@sensi.local",
                                password_hash=generate_password_hash("password")))
        db.session.commit()

def init_db():
    with app.app_context():
        db.create_all()
        seed()

# Call it at startup
init_db()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=APP_PORT)
