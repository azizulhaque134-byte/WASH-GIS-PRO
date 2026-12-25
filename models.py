from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()


class Facility(db.Model):

    id = db.Column(db.Integer, primary_key=True)

    facility_id = db.Column(
        db.String(50), unique=True, nullable=False
    )

    facility_type = db.Column(
        db.String(30), nullable=False
    )

    camp = db.Column(db.String(30))
    block = db.Column(db.String(30))
    sub_block = db.Column(db.String(30))

    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)

    functionality = db.Column(
        db.String(30), nullable=False
    )

    remarks = db.Column(db.Text)

    created_at = db.Column(
        db.DateTime, default=datetime.utcnow
    )

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(10), nullable=False)

class Photo(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    facility_pk = db.Column(db.Integer, nullable=False)
    filename = db.Column(db.String(60), nullable=False)
