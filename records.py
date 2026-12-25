from datetime import date
from flask import request, render_template_string, redirect, session
from openpyxl import load_workbook
from models import db, Facility, User

class Record(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    facility_pk = db.Column(db.Integer, nullable=False)
    kind = db.Column(db.String(20), nullable=False)
    day = db.Column(db.Date, nullable=False)
    by = db.Column(db.String(50))
    ecoli = db.Column(db.Float)      # CFU/100 mL
    arsenic = db.Column(db.Float)    # mg/L
    iron = db.Column(db.Float)       # mg/L
    pit = db.Column(db.Float)        # percent full
    note = db.Column(db.Text)

HEAD = """<!DOCTYPE html><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="/static/css/style.css">
<main class="container"><p><a href="/">← Map</a></p>"""

RECORDS = HEAD + """<section class="facility-section"><h2>{{ f.facility_id }} : History</h2>
{% if user.role != 'viewer' %}<form method="post" class="form-grid">
<label>Type<select name="kind"><option>Inspection</option><option>Water quality</option><option>Desludging</option></select></label>
<label>Date<input type="date" name="day" value="{{ today }}" required></label>
<label>E. coli (CFU/100 mL)<input type="number" step="any" min="0" name="ecoli"></label>
<label>Arsenic (mg/L)<input type="number" step="any" min="0" name="arsenic"></label>
<label>Iron (mg/L)<input type="number" step="any" min="0" name="iron"></label>
<label>Pit full (%)<input type="number" min="0" max="100" name="pit"></label>
<label class="full-width">Problem / action<textarea name="note"></textarea></label>
<button>Save</button></form>{% endif %}
{% for r in rows %}<p><br><b>{{ r.day }} : {{ r.kind }}</b> ({{ r.by }})<br>
{% for label, v in [('E. coli', r.ecoli), ('Arsenic', r.arsenic), ('Iron', r.iron), ('Pit %', r.pit)] %}{% if v is not none %}{{ label }}: {{ v }}; {% endif %}{% endfor %}
{{ r.note }}</p>{% else %}<p>No records yet.</p>{% endfor %}</section></main>"""

REPORT = HEAD + """<section class="facility-section"><h2>Report : {{ today }}</h2>
<button onclick="window.print()">Print / Save PDF</button>
{% for camp, c in camps.items() %}<p><br>{{ camp }}: {{ c[0] }}/{{ c[1] }} functional<br>
<meter value="{{ c[0] }}" max="{{ c[1] }}" style="width:100%"></meter></p>{% endfor %}</section>
<section class="facility-section"><h2>Maintenance alerts ({{ alerts|length }})</h2>
{% for id, why in alerts %}<p><a href="/records/{{ id }}">{{ id }}</a>: {{ why }}</p>{% endfor %}</section>
{% if user.role == 'admin' %}<section class="facility-section"><h2>Excel import</h2>
<p>First row: same column names as Export Excel.</p>
<form method="post" action="/import" enctype="multipart/form-data">
<input type="file" name="file" accept=".xlsx" required> <button>Import</button></form>
<p>{{ request.args.get('result', '') }}</p></section>{% endif %}</main>"""

def register(app, need, find_facility, read_facility):
    with app.app_context():
        db.create_all()

    def me():
        return db.session.get(User, session["user_id"])

    @app.route("/records/<path:facility_id>", methods=["GET", "POST"])
    @need()
    def records(facility_id):
        f = find_facility(facility_id)
        if not f:
            return "Facility not found", 404
        if request.method == "POST":
            if me().role == "viewer":
                return "Permission denied", 403
            form = request.form
            try:
                nums = {k: float(form[k]) if form.get(k) else None
                        for k in ["ecoli", "arsenic", "iron", "pit"]}
                day = date.fromisoformat(form["day"])
            except (ValueError, KeyError):
                return "Invalid data", 400
            db.session.add(Record(facility_pk=f.id, kind=form.get("kind", "Inspection")[:20],
                                  day=day, by=me().username, note=form.get("note", ""), **nums))
            db.session.commit()
            return redirect(request.path)
        rows = Record.query.filter_by(facility_pk=f.id).order_by(Record.day.desc(), Record.id.desc()).all()
        return render_template_string(RECORDS, f=f, rows=rows, user=me(), today=date.today())

    @app.route("/report")
    @need()
    def report():
        camps, alerts = {}, []
        for f in Facility.query.all():
            c = camps.setdefault(f.camp or "No camp", [0, 0])
            c[0] += f.functionality == "Functional"
            c[1] += 1
            rows = Record.query.filter_by(facility_pk=f.id).order_by(Record.day.desc(), Record.id.desc()).all()
            last = lambda key: next((getattr(r, key) for r in rows if getattr(r, key) is not None), None)
            seen = next((r.day for r in rows if r.kind == "Inspection"), None)
            why = []
            if f.functionality == "Non-functional":
                why.append("Non-functional")
            if not seen or (date.today() - seen).days > 90:
                why.append("No inspection in 90 days")
            if (last("ecoli") or 0) > 0:
                why.append("E. coli found")
            if (last("arsenic") or 0) > 0.05:
                why.append("High arsenic")
            done = next((r for r in rows if r.kind == "Desludging" or r.pit is not None), None)
            if done and done.kind != "Desludging" and done.pit >= 80:
                why.append("Pit needs desludging")
            if why:
                alerts.append((f.facility_id, ", ".join(why)))
        return render_template_string(REPORT, camps=camps, alerts=alerts, user=me(), today=date.today())

    @app.route("/import", methods=["POST"])
    @need("admin")
    def import_excel():
        added = skipped = 0
        try:
            rows = load_workbook(request.files["file"], read_only=True).active.iter_rows(values_only=True)
            head = next(rows)
            for row in rows:
                values, message = read_facility(dict(zip(head, row)))
                if message or find_facility(values["facility_id"]):
                    skipped += 1
                    continue
                db.session.add(Facility(**values))
                db.session.flush()
                added += 1
            db.session.commit()
        except Exception:
            db.session.rollback()
            return redirect("/report?result=Import+failed")
        return redirect(f"/report?result=Added+{added},+skipped+{skipped}")

# Remove history when its facility is deleted
@db.event.listens_for(Facility, "after_delete")
def delete_records(mapper, connection, facility):
    connection.execute(Record.__table__.delete().where(Record.facility_pk == facility.id))
