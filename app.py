from flask import Flask, render_template, request, redirect, url_for, flash, session, g
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
import os
from gradio_client import Client
import datetime

# ---------------------
# CONFIGURATION
# ---------------------
app = Flask(__name__)
app.secret_key = "vital_link_secret_key"

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
PATIENT_DB = os.path.join(BASE_DIR, "vital_link.db")
DOCTOR_DB = os.path.join(BASE_DIR, "doctor_db.db")

app.config['PATIENT_DB'] = PATIENT_DB
app.config['DOCTOR_DB'] = DOCTOR_DB


# ---------------------
# DATABASE HELPERS
# ---------------------
def get_patient_db():
    db = getattr(g, '_patient_db', None)
    if db is None:
        db = g._patient_db = sqlite3.connect(app.config['PATIENT_DB'])
    return db


def get_doctor_db():
    db = getattr(g, '_doctor_db', None)
    if db is None:
        db = g._doctor_db = sqlite3.connect(app.config['DOCTOR_DB'])
    return db


@app.teardown_appcontext
def close_connections(exception):
    for name in ['_patient_db', '_doctor_db']:
        db = getattr(g, name, None)
        if db is not None:
            db.close()


# ---------------------
# INIT DATABASES
# ---------------------
def init_patient_db():
    conn = sqlite3.connect(app.config['PATIENT_DB'])
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            dob TEXT,
            gender TEXT,
            email TEXT UNIQUE NOT NULL,
            phone TEXT,
            password_hash TEXT NOT NULL,
            address TEXT,
            user_type TEXT NOT NULL
        );
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS patient_details (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            emergency_name TEXT,
            emergency_phone TEXT,
            emergency_relationship TEXT,
            current_doctor TEXT,
            recent_visit_date TEXT,
            medical_history TEXT,
            profile_pic TEXT,
            assigned_doctor_id INTEGER
        );
    """)
    conn.commit()
    conn.close()


def init_appointments_db():
    conn = sqlite3.connect(app.config['PATIENT_DB'])
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            doctor_name TEXT NOT NULL,
            appointment_date TEXT NOT NULL,
            appointment_time TEXT NOT NULL,
            reason TEXT,
            status TEXT DEFAULT 'Scheduled',
            department TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (patient_id) REFERENCES users(id)
        );
    """)
    conn.commit()
    conn.close()


def init_medical_records_db():
    conn = sqlite3.connect(app.config['PATIENT_DB'])
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS medical_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            filetype TEXT,
            filepath TEXT NOT NULL,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (patient_id) REFERENCES users(id)
        );
    """)
    conn.commit()
    conn.close()


def init_doctor_db():
    conn = sqlite3.connect(app.config['DOCTOR_DB'])
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS doctors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        );
    """)
    c.execute("SELECT COUNT(*) FROM doctors")
    if c.fetchone()[0] == 0:
        doctors = [
            ('Dr. Mehta', generate_password_hash('pass1')),
            ('Dr. Aisha Kapoor', generate_password_hash('pass2')),
            ('Dr. Sameer Verma', generate_password_hash('pass3')),
            ('Dr. Nisha Reddy', generate_password_hash('pass4')),
        ]
        c.executemany("INSERT INTO doctors (username, password_hash) VALUES (?, ?)", doctors)
    conn.commit()
    conn.close()


def reset_doctor_table():
    conn = sqlite3.connect(app.config['DOCTOR_DB'])
    c = conn.cursor()
    c.execute("DROP TABLE IF EXISTS doctors")
    c.execute("""
        CREATE TABLE doctors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        );
    """)
    doctors = [
        ('Dr. Mehta', generate_password_hash('pass1')),
        ('Dr. Aisha Kapoor', generate_password_hash('pass2')),
        ('Dr. Sameer Verma', generate_password_hash('pass3')),
        ('Dr. Nisha Reddy', generate_password_hash('pass4')),
    ]
    c.executemany("INSERT INTO doctors (username, password_hash) VALUES (?, ?)", doctors)
    conn.commit()
    conn.close()
    print("✅ Doctors table reset successfully.")


def maybe_reset_doctor_table():
    conn = sqlite3.connect(app.config['DOCTOR_DB'])
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM doctors")
    if c.fetchone()[0] == 0:
        reset_doctor_table()
    conn.close()


# ---------------------
# HELPER FUNCTIONS
# ---------------------
def query_patient_by_email(email):
    conn = sqlite3.connect(app.config['PATIENT_DB'])
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE email=?", (email,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return None
    cols = [desc[0] for desc in cur.description]
    result = dict(zip(cols, row))
    conn.close()
    return result


def query_patient_by_id(user_id):
    conn = sqlite3.connect(app.config['PATIENT_DB'])
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE id=?", (user_id,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return None
    cols = [desc[0] for desc in cur.description]
    result = dict(zip(cols, row))
    conn.close()
    return result


def query_patient_details(user_id):
    conn = sqlite3.connect(app.config['PATIENT_DB'])
    cur = conn.cursor()
    cur.execute("SELECT * FROM patient_details WHERE user_id=?", (user_id,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return None
    cols = [desc[0] for desc in cur.description]
    result = dict(zip(cols, row))
    conn.close()
    return result


def get_next_appointment(user_id):
    conn = sqlite3.connect(app.config['PATIENT_DB'])
    cur = conn.cursor()
    cur.execute("""
        SELECT doctor_name, department, appointment_date, appointment_time, status
        FROM appointments
        WHERE patient_id = ? AND status = 'Scheduled'
        ORDER BY created_at DESC
        LIMIT 1
    """, (user_id,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return None
    cols = [desc[0] for desc in cur.description]
    result = dict(zip(cols, row))
    conn.close()
    return result

def upsert_patient_details(user_id, data):
    conn = get_patient_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM patient_details WHERE user_id = ?", (user_id,))
    existing = cur.fetchone()

    if existing:
        cur.execute("""
            UPDATE patient_details
            SET emergency_name=?, emergency_phone=?, emergency_relationship=?, current_doctor=?,
                recent_visit_date=?, medical_history=?, profile_pic=?
            WHERE user_id=?
        """, (
            data.get('emergencyName'),
            data.get('emergencyPhone'),
            data.get('emergencyRelationship'),
            data.get('currentDoctor'),
            data.get('recentVisitDate'),
            data.get('medicalHistory'),
            data.get('profilePicPath'),
            user_id
        ))
    else:
        cur.execute("""
            INSERT INTO patient_details (user_id, emergency_name, emergency_phone, emergency_relationship,
                                         current_doctor, recent_visit_date, medical_history, profile_pic)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id,
            data.get('emergencyName'),
            data.get('emergencyPhone'),
            data.get('emergencyRelationship'),
            data.get('currentDoctor'),
            data.get('recentVisitDate'),
            data.get('medicalHistory'),
            data.get('profilePicPath')
        ))
    conn.commit()



def assign_patients_to_doctors():
    doctor_conn = get_doctor_db()
    cur = doctor_conn.cursor()
    cur.execute("SELECT id FROM doctors")
    doctors = [r[0] for r in cur.fetchall()]
    doctor_conn.close()

    if not doctors:
        print("⚠️ No doctors found.")
        return

    conn = get_patient_db()
    c = conn.cursor()
    c.execute("SELECT user_id FROM patient_details WHERE assigned_doctor_id IS NULL")
    unassigned = [r[0] for r in c.fetchall()]

    if not unassigned:
        print("All patients already assigned.")
        return

    for i, uid in enumerate(unassigned):
        c.execute("UPDATE patient_details SET assigned_doctor_id=? WHERE user_id=?", (doctors[i % len(doctors)], uid))

    conn.commit()
    conn.close()
    print(f"✅ Assigned {len(unassigned)} patients.")


# ---------------------
# ROUTES
# ---------------------
@app.route('/')
           
def home():
    return render_template('index.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        full_name = request.form.get('fullName')
        dob = request.form.get('dob')
        gender = request.form.get('gender')
        email = request.form.get('email')
        phone = request.form.get('phone')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        address = request.form.get('address')
        user_type = request.form.get('userType', 'patient')

        if password != confirm_password:
            flash("Passwords do not match!", "error")
            return redirect(url_for('register'))

        if query_patient_by_email(email):
            flash("Email already registered!", "error")
            return redirect(url_for('register'))

        conn = get_patient_db()
        c = conn.cursor()
        c.execute("""INSERT INTO users (full_name, dob, gender, email, phone, password_hash, address, user_type)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                  (full_name, dob, gender, email, phone, generate_password_hash(password), address, user_type))
        conn.commit()

        if user_type == "patient":
            c.execute("SELECT id FROM users WHERE email=?", (email,))
            user_id = c.fetchone()[0]
            c.execute("INSERT INTO patient_details (user_id) VALUES (?)", (user_id,))
            conn.commit()

        conn.close()
        assign_patients_to_doctors()
        flash("Registration successful!", "success")
        return redirect(url_for('login'))

    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user_type = request.form.get('userType')
        usernameEmail = request.form.get('usernameEmail').strip()
        password = request.form.get('password')

        if user_type == 'doctor':
            conn = sqlite3.connect(app.config['DOCTOR_DB'])
            cur = conn.cursor()
            cur.execute("SELECT id, username, password_hash FROM doctors")
            doctors = cur.fetchall()
            conn.close()

            user = None
            for doc in doctors:
                if doc[1].lower() == usernameEmail.lower():
                    user = doc
                    break

            if not user or not check_password_hash(user[2], password):
                flash("Invalid doctor credentials.", "error")
                return redirect(url_for('login'))

            session['doctor_id'] = int(user[0])
            session['doctor_username'] = str(user[1])
            session['user_type'] = 'doctor'
            flash("Doctor login successful!", "success")
            return redirect(url_for('doctor_dashboard'))

        else:
            user = query_patient_by_email(usernameEmail)
            if not user or not check_password_hash(user['password_hash'], password):
                flash("Invalid credentials.", "error")
                return redirect(url_for('login'))

            session['user_id'] = user['id']
            session['user_type'] = user['user_type']
            flash("Patient login successful!", "success")
            return redirect(url_for('profile'))

    return render_template('login.html')


@app.route('/profile')
def profile():
    uid = session.get('user_id')
    if not uid:
        flash("Unauthorized access.", "error")
        return redirect(url_for('login'))
    user = query_patient_by_id(uid)
    appointment = get_next_appointment(uid)
    return render_template('profile.html', patient_name=user['full_name'], appointment=appointment)


@app.route('/doctor_dashboard')
def doctor_dashboard():
    doctor_id = session.get('doctor_id')
    doctor_name = session.get('doctor_username')
    if not doctor_id:
        flash("Please log in first.", "error")
        return redirect(url_for('login'))

    conn = sqlite3.connect(app.config['PATIENT_DB'])
    c = conn.cursor()

    c.execute("""
        SELECT u.full_name, u.gender, u.dob, p.recent_visit_date, p.medical_history
        FROM users u
        JOIN patient_details p ON u.id = p.user_id
        WHERE p.assigned_doctor_id = ?
    """, (doctor_id,))
    cols = [desc[0] for desc in c.description]
    patients = [dict(zip(cols, row)) for row in c.fetchall()]

    c.execute("""
        SELECT a.id, u.full_name AS patient_name, a.appointment_date, a.appointment_time, a.reason, a.status
        FROM appointments a
        JOIN users u ON a.patient_id = u.id
        WHERE a.doctor_name = ?
        ORDER BY a.appointment_date, a.appointment_time
    """, (doctor_name,))
    cols = [desc[0] for desc in c.description]
    appointments = [dict(zip(cols, row)) for row in c.fetchall()]
    conn.close()

    today = datetime.datetime.now().strftime("%d-%m-%Y")
    dashboard_data = {
        'totalPatients': len(patients),
        'appointmentsToday': sum(1 for a in appointments if a['appointment_date'] == today),
        'icuPatients': 0,
        'pendingReports': 0,
        'messages': 0,
        'surgeriesScheduled': 0
    }

    return render_template('doctor_dashboard.html',
                           patients=patients,
                           appointments=appointments,
                           dashboard=dashboard_data,
                           doctor_name=doctor_name)


@app.route('/medical_records', methods=['GET', 'POST'])
def medical_records():
    user_id = session.get('user_id')
    if not user_id or session.get('user_type') != 'patient':
        flash("Access denied. Please log in as a patient.", "error")
        return redirect(url_for('login'))

    conn = get_patient_db()
    cur = conn.cursor()

    if request.method == 'POST':
        files = request.files.getlist('files')
        upload_folder = os.path.join(BASE_DIR, 'static', 'medical_uploads')
        os.makedirs(upload_folder, exist_ok=True)

        for file in files:
            if file.filename == '':
                continue
            filename = file.filename
            save_path = os.path.join(upload_folder, filename)
            file.save(save_path)

            filetype = 'PDF' if filename.lower().endswith('.pdf') else 'Image'
            filepath = f"/static/medical_uploads/{filename}"

            cur.execute("""
                INSERT INTO medical_records (patient_id, filename, filetype, filepath)
                VALUES (?, ?, ?, ?)
            """, (user_id, filename, filetype, filepath))

        conn.commit()
        flash("Files uploaded successfully!", "success")

    cur.execute("SELECT * FROM medical_records WHERE patient_id = ? ORDER BY uploaded_at DESC", (user_id,))
    records = cur.fetchall()
    conn.close()

    return render_template('medical_records.html', records=records)


@app.route('/schedule_appointment', methods=['GET', 'POST'])
def schedule_appointment():
    if request.method == 'POST':
        # collect form data
        patient_id = session.get('user_id')
        doctor_name = request.form.get('doctor_name')
        appointment_date = request.form.get('appointment_date')
        appointment_time = request.form.get('appointment_time')
        reason = request.form.get('reason')
        department = request.form.get('department')

        if not patient_id:
            flash("You must be logged in to schedule an appointment.", "error")
            return redirect(url_for('login'))

        conn = sqlite3.connect(app.config['PATIENT_DB'])
        c = conn.cursor()
        c.execute("""
            INSERT INTO appointments (patient_id, doctor_name, appointment_date, appointment_time, reason, department)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (patient_id, doctor_name, appointment_date, appointment_time, reason, department))
        conn.commit()
        conn.close()

        flash("Appointment scheduled successfully!", "success")
        return redirect(url_for('profile'))

    # GET request — render appointment form
    return render_template('schedule_appointment.html')

@app.route('/update_profile', methods=['GET', 'POST'])
def update_profile():
    user_id = session.get('user_id')
    if not user_id or session.get('user_type') != 'patient':
        flash("Access denied. Patients only.", "error")
        return redirect(url_for('login'))

    user = query_patient_by_id(user_id)
    patient_details = query_patient_details(user_id)

    if request.method == 'POST':
        profile_pic = request.files.get('profilePic')
        profile_pic_path = patient_details['profile_pic'] if patient_details else None

        if profile_pic and profile_pic.filename != '':
            upload_folder = os.path.join(BASE_DIR, 'static', 'uploads')
            os.makedirs(upload_folder, exist_ok=True)
            save_path = os.path.join(upload_folder, profile_pic.filename)
            profile_pic.save(save_path)
            profile_pic_path = f"/static/uploads/{profile_pic.filename}"

        conn = get_patient_db()
        cur = conn.cursor()
        cur.execute("UPDATE users SET phone=?, email=? WHERE id=?", 
                    (request.form.get('phone'), request.form.get('email'), user_id))
        conn.commit()

        data = {
            "emergencyName": request.form.get('emergencyName'),
            "emergencyPhone": request.form.get('emergencyPhone'),
            "emergencyRelationship": request.form.get('emergencyRelationship'),
            "currentDoctor": request.form.get('currentDoctor'),
            "recentVisitDate": request.form.get('recentVisitDate'),
            "medicalHistory": request.form.get('medicalHistory'),
            "profilePicPath": profile_pic_path
        }

        upsert_patient_details(user_id, data)
        flash("Profile updated successfully!", "success")
        return redirect(url_for('profile'))

    return render_template('update_profile.html', user=user, patient=patient_details)




# ---------------------2
# ML ANALYZER
# ---------------------
client = Client("Amritha30/heart_attack_prediction_")


@app.route('/analyzer')
def analyzer():
    return render_template('analyzer.html')


@app.route('/analyzer/predict', methods=['POST'])
def analyzer_predict():
    try:
        age = float(request.form['age'])
        gender = int(request.form['gender'])
        heart_rate = float(request.form['heart_rate'])
        sbp = float(request.form['systolic_bp'])
        dbp = float(request.form['diastolic_bp'])
        sugar = float(request.form['blood_sugar'])
        ckmb = float(request.form['ck_mb'])
        troponin = float(request.form['troponin'])

        result = client.predict(
            age=age,
            gender=gender,
            heart_rate=heart_rate,
            sbp=sbp,
            dbp=dbp,
            sugar=sugar,
            ckmb=ckmb,
            troponin=troponin,
            api_name="/predict_heart_attack"
        )

        return {'prediction': result}
    except Exception as e:
        return {'prediction': f"Error: {str(e)}"}



@app.route('/logout')
def logout():
    session.clear()
    flash("Logged out successfully!", "success")
    return redirect(url_for('login'))

@app.route('/about')
def about():
    return render_template('about_us.html')

# (Optional) Services route
@app.route('/services')
def services():
    return render_template('servieces.html')

@app.route('/contact')
def contact():
    return render_template('contact.html')

@app.route('/billing')
def billing():
    return render_template('billing.html')

@app.route('/forum')
def forum():
    return render_template('forum.html')

@app.route('/precsription')
def precsription():
    return render_template('precsription.html')

@app.route('/near_by_doctor')
def near_by_doctor():
    return render_template('near_by_doctor.html')

@app.route('/doctor_list')
def doctor_list():
    return render_template('doctor_list.html')






# ---------------------
# APP ENTRY
# ---------------------
if __name__ == '__main__':
    init_patient_db()
    init_appointments_db()
    init_medical_records_db()
    init_doctor_db()
    maybe_reset_doctor_table()
    app.run(debug=True)
