import os
import secrets
import sqlite3
import tempfile
import uuid
from functools import wraps
import click
from flask import session, redirect, url_for, send_from_directory, abort
from werkzeug.security import generate_password_hash, check_password_hash
from io import BytesIO

from flask import Flask, render_template, request, jsonify, send_file
from openpyxl import Workbook
from models import db, Facility, User, Photo

app = Flask(__name__)

app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///wash_gis.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

os.makedirs(app.instance_path, exist_ok=True)
key_file = os.path.join(app.instance_path, "secret.key")
if not os.path.exists(key_file):
    with open(key_file, "w") as fh:
        fh.write(secrets.token_hex(32))
with open(key_file) as fh:
    app.secret_key = fh.read()
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
UPLOADS = os.path.join(app.instance_path, "photos")
os.makedirs(UPLOADS, exist_ok=True)
db.init_app(app)

with app.app_context():
    db.create_all()


def clean(value):
    return str(value or "").strip()


def need(*roles):
    def wrap(view):
        @wraps(view)
        def inner(*args, **kwargs):
            user = db.session.get(User, session.get("user_id", 0))
            if not user:
                if request.path.startswith("/api/"):
                    return jsonify({"message": "Please log in"}), 401
                return redirect(url_for("login"))
            if roles and user.role not in roles:
                return jsonify({"message": "Permission denied"}), 403
            return view(*args, **kwargs)
        return inner
    return wrap

@app.cli.command("add-user")
@click.argument("username")
@click.argument("role", type=click.Choice(["admin", "field", "viewer"]))
@click.password_option()
def add_user(username, role, password):
    user = User.query.filter_by(username=username).first() or User(username=username)
    user.role = role
    user.password = generate_password_hash(password)
    db.session.add(user)
    db.session.commit()
    print("User saved")

@app.route("/login", methods=["GET", "POST"])
def login():
    message = ""
    if request.method == "POST":
        user = User.query.filter_by(username=request.form.get("username", "")).first()
        if user and check_password_hash(user.password, request.form.get("password", "")):
            session.clear()
            session["user_id"] = user.id
            return redirect(url_for("home"))
        message = "Wrong username or password"
    return render_template("login.html", message=message)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/")
@need()
def home():
    user = db.session.get(User, session["user_id"])
    return render_template("index.html", user=user)


@app.route("/health")
def health():
    return {"status": "success", "message": "WASH GIS PRO is running"}


# Get all facilities
@app.route("/api/facilities", methods=["GET"])
@need()
def get_facilities():
    facilities = Facility.query.order_by(Facility.id.desc()).all()

    photos = {p.facility_pk: p.filename for p in Photo.query.all()}
    return jsonify([
        {
            "facility_id": f.facility_id,
            "facility_type": f.facility_type,
            "camp": f.camp,
            "block": f.block,
            "sub_block": f.sub_block,
            "latitude": f.latitude,
            "longitude": f.longitude,
            "functionality": f.functionality,
            "remarks": f.remarks,
            "photo": photos.get(f.id)
        }
        for f in facilities
    ])


def error(message, code=400):
    return jsonify({"status": "error", "message": message}), code


# Read and check the data sent by the form
def read_facility(data=None):
    if data is None:
        data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, "Invalid data"

    values = {key: clean(data.get(key)) for key in [
        "facility_id", "facility_type", "camp", "block",
        "sub_block", "functionality", "remarks"]}

    if not values["facility_id"]:
        return None, "facility_id is required"
    if values["facility_type"] not in ["DTW", "STW", "Latrine", "BC"]:
        return None, "Invalid facility type"
    if values["functionality"] not in ["Functional", "Minor Issue", "Non-functional"]:
        return None, "Invalid functionality status"

    try:
        values["latitude"] = float(data.get("latitude"))
        values["longitude"] = float(data.get("longitude"))
    except (ValueError, TypeError):
        return None, "Latitude and longitude must be numbers"

    if not (-90 <= values["latitude"] <= 90) or not (-180 <= values["longitude"] <= 180):
        return None, "Invalid GPS coordinates"

    return values, None


def find_facility(facility_id):
    return Facility.query.filter_by(facility_id=facility_id).first()


def commit(message, code=200):
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Database change failed")
        return error("Database error", 500)
    return jsonify({"status": "success", "message": message}), code


@app.route("/api/facilities", methods=["POST"])
@need("admin", "field")
def add_facility():
    values, message = read_facility()
    if message:
        return error(message)
    if find_facility(values["facility_id"]):
        return error("Facility ID already exists", 409)

    db.session.add(Facility(**values))
    return commit("Facility saved successfully", 201)


@app.route("/api/facilities/<path:facility_id>", methods=["PUT"])
@need("admin", "field")
def update_facility(facility_id):
    facility = find_facility(facility_id)
    if not facility:
        return error("Facility not found", 404)

    values, message = read_facility()
    if message:
        return error(message)

    other = find_facility(values["facility_id"])
    if other and other.id != facility.id:
        return error("Facility ID already exists", 409)

    for key, value in values.items():
        setattr(facility, key, value)
    return commit("Facility updated successfully")


@app.route("/api/facilities/<path:facility_id>", methods=["DELETE"])
@need("admin")
def delete_facility(facility_id):
    facility = find_facility(facility_id)
    if not facility:
        return error("Facility not found", 404)

    Photo.query.filter_by(facility_pk=facility.id).delete()
    db.session.delete(facility)
    return commit("Facility deleted")


@app.route("/export/excel")
@need()
def export_excel():
    query = Facility.query
    for key in ["facility_type", "camp", "block", "sub_block", "functionality"]:
        value = request.args.get(key)
        if value:
            query = query.filter(getattr(Facility, key) == value)

    columns = [
        "facility_id", "facility_type", "camp", "block", "sub_block",
        "functionality", "latitude", "longitude", "remarks"
    ]

    wb = Workbook()
    ws = wb.active
    ws.title = "Facilities"
    ws.append(columns)

    for f in query.order_by(Facility.id).all():
        ws.append([getattr(f, c) for c in columns])
        # Keep typed text as text, never as an Excel formula
        for cell in ws[ws.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"

    for letter in "ABCDEFGHI":
        ws.column_dimensions[letter].width = 18

    output = BytesIO()
    wb.save(output)
    output.seek(0)
    return send_file(output, as_attachment=True,
                     download_name="wash_facilities.xlsx")


@app.route("/api/photo/<path:facility_id>", methods=["POST"])
@need("admin", "field")
def upload_photo(facility_id):
    facility = find_facility(facility_id)
    file = request.files.get("photo")
    if not facility or not file:
        return error("Facility or photo missing")
    head = file.stream.read(8)
    file.stream.seek(0)
    if head.startswith(b"\xff\xd8\xff"):
        ext = ".jpg"
    elif head == b"\x89PNG\r\n\x1a\n":
        ext = ".png"
    else:
        return error("Only JPG or PNG allowed")
    name = uuid.uuid4().hex + ext
    file.save(os.path.join(UPLOADS, name))
    Photo.query.filter_by(facility_pk=facility.id).delete()
    db.session.add(Photo(facility_pk=facility.id, filename=name))
    return commit("Photo saved")

@app.route("/photos/<name>")
@need()
def photo(name):
    return send_from_directory(UPLOADS, name)

@app.route("/backup")
@need("admin")
def backup():
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "backup.db")
        source = db.engine.raw_connection()
        target = sqlite3.connect(path)
        source.driver_connection.backup(target)
        target.close()
        source.close()
        with open(path, "rb") as fh:
            data = BytesIO(fh.read())
    return send_file(data, as_attachment=True, download_name="wash_backup.db")

from records import register
register(app, need, find_facility, read_facility)
# Environment variable থেকে admin user তৈরি
admin_name = (os.environ.get("ADMIN_USERNAME") or "").strip()
admin_pass = (os.environ.get("ADMIN_PASSWORD") or "").strip()
print("ADMIN CHECK:", "name ok" if admin_name else "NAME MISSING",
      "|", "password ok" if admin_pass else "PASSWORD MISSING", flush=True)

if admin_name and admin_pass:
    with app.app_context():
        db.create_all()
        user = User.query.filter_by(username=admin_name).first() or User(username=admin_name)
        user.role = "admin"
        user.password = generate_password_hash(admin_pass)
        db.session.add(user)
        db.session.commit()
        print("ADMIN READY", flush=True)
if __name__ == "__main__":
    # Debug only when FLASK_DEBUG=1 is set
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
