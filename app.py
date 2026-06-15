# app.py - Pædiatrisk Puls & Iltmætningsarmbånd til tidlig pneumoni-detektion
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
import sqlite3
import hashlib
from datetime import datetime
import os
import json
import random
from datetime import timedelta

app = Flask(__name__)
app.secret_key = 'your-secret-key-here-change-this-in-production'

# Configuration
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app.config['DATABASE'] = os.path.join(BASE_DIR, 'pediatric_monitor.db')
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024

# =============================================
# DATABASE FUNCTIONS
# =============================================

def get_db_connection():
    conn = sqlite3.connect(app.config['DATABASE'])
    conn.row_factory = sqlite3.Row
    return conn

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

def init_db():
    """Initialize database - drop and recreate all tables"""
    print("Initializing database...")
    
    if os.path.exists(app.config['DATABASE']):
        print(f"Removing old database: {app.config['DATABASE']}")
        os.remove(app.config['DATABASE'])
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Users table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            user_type TEXT NOT NULL CHECK(user_type IN ('parent', 'professional')),
            full_name TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Children table (patients under 5 years)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS children (
            child_id INTEGER PRIMARY KEY AUTOINCREMENT,
            parent_id INTEGER NOT NULL,
            child_name TEXT NOT NULL,
            date_of_birth DATE NOT NULL,
            gender TEXT,
            cpr_number TEXT UNIQUE,
            FOREIGN KEY (parent_id) REFERENCES users (id) ON DELETE CASCADE
        )
    ''')
    
    # Vital signs records (from armband)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS vital_signs (
            record_id INTEGER PRIMARY KEY AUTOINCREMENT,
            child_id INTEGER NOT NULL,
            heart_rate INTEGER,
            oxygen_saturation INTEGER,
            temperature REAL,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            alert_triggered BOOLEAN DEFAULT 0,
            alert_type TEXT,
            FOREIGN KEY (child_id) REFERENCES children (child_id) ON DELETE CASCADE
        )
    ''')
    
    # Messages table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS messages (
            message_id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id INTEGER NOT NULL,
            receiver_id INTEGER NOT NULL,
            subject TEXT NOT NULL,
            content TEXT NOT NULL,
            sent_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            is_read BOOLEAN DEFAULT 0,
            FOREIGN KEY (sender_id) REFERENCES users (id) ON DELETE CASCADE,
            FOREIGN KEY (receiver_id) REFERENCES users (id) ON DELETE CASCADE
        )
    ''')
    
    # Consultations table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS consultations (
            consultation_id INTEGER PRIMARY KEY AUTOINCREMENT,
            child_id INTEGER NOT NULL,
            professional_id INTEGER NOT NULL,
            consultation_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            notes TEXT NOT NULL,
            FOREIGN KEY (child_id) REFERENCES children (child_id) ON DELETE CASCADE,
            FOREIGN KEY (professional_id) REFERENCES users (id) ON DELETE CASCADE
        )
    ''')
    
    conn.commit()
    conn.close()
    print("✅ Database tables created successfully")

def add_demo_data():
    """Add demo data to the database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Add demo professional (doctor/nurse)
        cursor.execute('''SELECT id FROM users WHERE username = 'nurse_anna' ''')
        existing_pro = cursor.fetchone()
        
        if not existing_pro:
            cursor.execute('''
                INSERT INTO users (username, password_hash, user_type, full_name, created_at)
                VALUES (?, ?, ?, ?, ?)
            ''', ('nurse_anna', hash_password('anna123'), 'professional', 'Anna Jensen (Sundhedsplejerske)', datetime.now()))
            print("✅ Health professional created: username='nurse_anna', password='anna123'")
        
        # Get professional ID
        cursor.execute("SELECT id FROM users WHERE username = 'nurse_anna'")
        pro_user = cursor.fetchone()
        pro_id = pro_user['id'] if pro_user else 1
        
        # Add parents and their children
        parents_data = [
            {'username': 'mama_sarah', 'full_name': 'Sarah Johnson', 'child_name': 'Emma Johnson', 'dob': '2022-03-15', 'gender': 'Female', 'cpr': '150322-1234'},
            {'username': 'papa_john', 'full_name': 'John Mwangi', 'child_name': 'James Mwangi', 'dob': '2021-08-22', 'gender': 'Male', 'cpr': '220821-5678'},
            {'username': 'mama_grace', 'full_name': 'Grace Omondi', 'child_name': 'Baby Grace', 'dob': '2023-11-01', 'gender': 'Female', 'cpr': '011123-9012'},
            {'username': 'mama_maria', 'full_name': 'Maria Santos', 'child_name': 'Lucas Santos', 'dob': '2022-06-10', 'gender': 'Male', 'cpr': '100622-3456'},
            {'username': 'papa_david', 'full_name': 'David Kimathi', 'child_name': 'Joy Kimathi', 'dob': '2021-12-05', 'gender': 'Female', 'cpr': '051221-7890'},
        ]
        
        for parent in parents_data:
            # Check if parent already exists
            cursor.execute("SELECT id FROM users WHERE username = ?", (parent['username'],))
            existing_parent = cursor.fetchone()
            
            if existing_parent:
                print(f"  Parent {parent['username']} already exists, skipping...")
                continue
            
            # Create parent account
            cursor.execute('''
                INSERT INTO users (username, password_hash, user_type, full_name, created_at)
                VALUES (?, ?, ?, ?, ?)
            ''', (parent['username'], hash_password('childcare123'), 'parent', parent['full_name'], datetime.now()))
            
            parent_id = cursor.lastrowid
            
            # Create child record
            cursor.execute('''
                INSERT INTO children (parent_id, child_name, date_of_birth, gender, cpr_number)
                VALUES (?, ?, ?, ?, ?)
            ''', (parent_id, parent['child_name'], parent['dob'], parent['gender'], parent['cpr']))
            
            child_id = cursor.lastrowid
            
            # Generate simulated vital signs (last 24 hours of data)
            for hour in range(24, -1, -1):
                # Simulate normal readings, occasional alerts
                timestamp = datetime.now() - timedelta(hours=hour)
                
                # Base values (healthy child)
                if hour < 2:
                    # Recent readings - mix of normal and slightly concerning
                    heart_rate = random.randint(85, 145)
                    oxygen = random.randint(92, 99)
                elif hour < 6:
                    # Slightly elevated (might be early illness)
                    heart_rate = random.randint(110, 155)
                    oxygen = random.randint(90, 97)
                elif hour < 12:
                    # Normal readings
                    heart_rate = random.randint(80, 120)
                    oxygen = random.randint(95, 100)
                else:
                    # Normal baseline
                    heart_rate = random.randint(75, 115)
                    oxygen = random.randint(96, 100)
                
                # Add some critical alerts for demo
                alert = False
                alert_type = None
                
                if hour == 3 and parent['username'] == 'mama_sarah':
                    alert = True
                    alert_type = 'Low Oxygen (SpO₂: 87%)'
                    oxygen = 87
                    heart_rate = 158
                elif hour == 8 and parent['username'] == 'papa_john':
                    alert = True
                    alert_type = 'High Heart Rate (158 bpm)'
                    heart_rate = 158
                    oxygen = 94
                
                # Add simulated temperature
                temperature = round(random.uniform(36.5, 37.8), 1)
                if alert:
                    temperature = round(random.uniform(38.0, 39.5), 1)
                
                cursor.execute('''
                    INSERT INTO vital_signs (child_id, heart_rate, oxygen_saturation, temperature, timestamp, alert_triggered, alert_type)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (child_id, heart_rate, oxygen, temperature, timestamp, 1 if alert else 0, alert_type))
                
                # Send alert message if critical
                if alert:
                    alert_message = f"""
⚠️ CRITICAL ALERT - {parent['child_name']} ⚠️
Time: {timestamp.strftime('%Y-%m-%d %H:%M')}
SpO₂: {oxygen}%
Heart Rate: {heart_rate} bpm
Temperature: {temperature}°C

Please contact the parent immediately for medical follow-up.
                    """
                    cursor.execute('''
                        INSERT INTO messages (sender_id, receiver_id, subject, content, sent_date)
                        VALUES (?, ?, ?, ?, ?)
                    ''', (parent_id, pro_id, f"🚨 URGENT: {parent['child_name']} - Vital Signs Alert", alert_message, timestamp))
            
            print(f"✅ Created: {parent['full_name']} -> Child: {parent['child_name']}")
        
        conn.commit()
        
        # Count statistics
        cursor.execute("SELECT COUNT(*) as count FROM users WHERE user_type = 'parent'")
        parent_count = cursor.fetchone()['count']
        
        cursor.execute("SELECT COUNT(*) as count FROM children")
        child_count = cursor.fetchone()['count']
        
        cursor.execute("SELECT COUNT(*) as count FROM vital_signs WHERE alert_triggered = 1")
        alert_count = cursor.fetchone()['count']
        
        print(f"\n" + "="*50)
        print("DATABASE INITIALIZATION COMPLETE!")
        print("="*50)
        print(f"  Parents created: {parent_count}")
        print(f"  Children registered: {child_count}")
        print(f"  Alerts generated: {alert_count}")
        print(f"\nLOGIN CREDENTIALS:")
        print(f"  Health Professional: username='nurse_anna', password='anna123'")
        print(f"  Parents: username='mama_sarah', 'papa_john', 'mama_grace', 'mama_maria', 'papa_david'")
        print(f"  Parent password: 'childcare123'")
        print("="*50)
        
    except Exception as e:
        print(f"Error in add_demo_data: {e}")
        import traceback
        traceback.print_exc()
    finally:
        conn.close()

# =============================================
# FLASK ROUTES
# =============================================

@app.route('/')
def home():
    if 'user_id' in session:
        if session['user_type'] == 'parent':
            return redirect(url_for('parent_dashboard'))
        else:
            return redirect(url_for('professional_dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user_type = request.form.get('user_type', 'parent')
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, user_type, full_name FROM users 
            WHERE username = ? AND password_hash = ? AND user_type = ?
        ''', (username, hash_password(password), user_type))
        
        user = cursor.fetchone()
        conn.close()
        
        if user:
            session['user_id'] = user['id']
            session['user_type'] = user['user_type']
            session['full_name'] = user['full_name']
            session['username'] = username
            
            flash(f'Velkommen, {user["full_name"]}!', 'success')
            
            if user_type == 'parent':
                return redirect(url_for('parent_dashboard'))
            else:
                return redirect(url_for('professional_dashboard'))
        else:
            flash('Forkert brugernavn, adgangskode eller brugertype', 'danger')
    
    return render_template('login.html')

@app.route('/logout')
def logout():
    username = session.get('full_name', 'User')
    session.clear()
    flash(f'Farvel, {username}! Du er nu logget ud.', 'info')
    return redirect(url_for('login'))

@app.route('/parent/dashboard')
def parent_dashboard():
    if 'user_id' not in session or session['user_type'] != 'parent':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Get all children for this parent
    cursor.execute('''
        SELECT c.*, 
               (SELECT heart_rate FROM vital_signs WHERE child_id = c.child_id ORDER BY timestamp DESC LIMIT 1) as latest_hr,
               (SELECT oxygen_saturation FROM vital_signs WHERE child_id = c.child_id ORDER BY timestamp DESC LIMIT 1) as latest_spo2,
               (SELECT temperature FROM vital_signs WHERE child_id = c.child_id ORDER BY timestamp DESC LIMIT 1) as latest_temp,
               (SELECT timestamp FROM vital_signs WHERE child_id = c.child_id ORDER BY timestamp DESC LIMIT 1) as last_reading
        FROM children c 
        WHERE c.parent_id = ?
    ''', (session['user_id'],))
    
    children = cursor.fetchall()
    
    # Get recent alerts for all children
    child_ids = [child['child_id'] for child in children]
    if child_ids:
        placeholders = ','.join('?' * len(child_ids))
        cursor.execute(f'''
            SELECT v.*, c.child_name 
            FROM vital_signs v
            JOIN children c ON v.child_id = c.child_id
            WHERE v.child_id IN ({placeholders}) AND v.alert_triggered = 1
            ORDER BY v.timestamp DESC
            LIMIT 10
        ''', child_ids)
        recent_alerts = cursor.fetchall()
    else:
        recent_alerts = []
    
    # Get unread messages count
    cursor.execute('''
        SELECT COUNT(*) as count FROM messages 
        WHERE receiver_id = ? AND is_read = 0
    ''', (session['user_id'],))
    unread_result = cursor.fetchone()
    unread_messages = unread_result['count'] if unread_result else 0
    
    conn.close()
    
    return render_template('parent_dashboard.html', 
                         children=children,
                         recent_alerts=recent_alerts,
                         unread_messages=unread_messages)

@app.route('/parent/child/<int:child_id>')
def view_child(child_id):
    if 'user_id' not in session or session['user_type'] != 'parent':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Verify ownership
    cursor.execute('''
        SELECT c.* FROM children c
        WHERE c.child_id = ? AND c.parent_id = ?
    ''', (child_id, session['user_id']))
    child = cursor.fetchone()
    
    if not child:
        flash('Barn ikke fundet', 'danger')
        return redirect(url_for('parent_dashboard'))
    
    # Get recent vital signs (last 24 hours)
    cursor.execute('''
        SELECT * FROM vital_signs 
        WHERE child_id = ?
        ORDER BY timestamp DESC
        LIMIT 100
    ''', (child_id,))
    vital_signs = cursor.fetchall()
    
    # Get consultations
    cursor.execute('''
        SELECT c.*, u.full_name as professional_name
        FROM consultations c
        JOIN users u ON c.professional_id = u.id
        WHERE c.child_id = ?
        ORDER BY c.consultation_date DESC
    ''', (child_id,))
    consultations = cursor.fetchall()
    
    conn.close()
    
    return render_template('child_detail.html',
                         child=child,
                         vital_signs=vital_signs,
                         consultations=consultations,
                         now=datetime.now())

@app.route('/api/live-data/<int:child_id>')
def get_live_data(child_id):
    """Simulate real-time data from armband"""
    # Simulate live reading from the band
    # Normal ranges for children under 5:
    # Heart rate: 80-140 bpm (sleeping: 70-110, active: 100-160)
    # SpO2: 95-100% (below 90% is critical)
    # Temperature: 36.5-37.5°C (above 38°C is fever)
    
    # Random fluctuations with occasional abnormal readings
    heart_rate = random.randint(85, 135)
    oxygen = random.randint(94, 100)
    temperature = round(random.uniform(36.5, 37.6), 1)
    
    # 5% chance of abnormal reading
    if random.random() < 0.05:
        # Abnormal reading
        heart_rate = random.choice([*range(150, 171), *range(50, 61)])
        oxygen = random.randint(85, 92)
        temperature = round(random.uniform(38.0, 39.5), 1)
    
    alert = False
    alert_type = None
    
    if oxygen < 90:
        alert = True
        alert_type = 'Lav iltmætning!'
    elif heart_rate > 150:
        alert = True
        alert_type = 'Forhøjet puls!'
    elif heart_rate < 60:
        alert = True
        alert_type = 'Lav puls!'
    elif temperature > 38.0:
        alert = True
        alert_type = f'Feber ({temperature}°C)!'
    
    # Store in database
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO vital_signs (child_id, heart_rate, oxygen_saturation, temperature, alert_triggered, alert_type)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (child_id, heart_rate, oxygen, temperature, 1 if alert else 0, alert_type))
    conn.commit()
    
    # Send alert if critical
    if alert:
        # Get parent info
        cursor.execute('SELECT parent_id FROM children WHERE child_id = ?', (child_id,))
        child_info = cursor.fetchone()
        parent_id = child_info['parent_id'] if child_info else None
        
        # Get professional
        cursor.execute("SELECT id FROM users WHERE user_type = 'professional' LIMIT 1")
        pro = cursor.fetchone()
        
        if parent_id and pro:
            cursor.execute('SELECT child_name FROM children WHERE child_id = ?', (child_id,))
            child_name_row = cursor.fetchone()
            child_name = child_name_row['child_name'] if child_name_row else 'Barn'
            
            alert_message = f"""
⚠️ ALARM - {child_name} ⚠️
Tid: {datetime.now().strftime('%H:%M:%S')}
{alert_type}
Puls: {heart_rate} bpm
Iltmætning: {oxygen}%
Temperatur: {temperature}°C

Sundhedspersonale er blevet underrettet.
            """
            cursor.execute('''
                INSERT INTO messages (sender_id, receiver_id, subject, content, sent_date)
                VALUES (?, ?, ?, ?, ?)
            ''', (parent_id, pro['id'], f"🚨 {child_name} - {alert_type}", alert_message, datetime.now()))
            conn.commit()
    
    conn.close()
    
    return jsonify({
        'heart_rate': heart_rate,
        'oxygen': oxygen,
        'temperature': temperature,
        'timestamp': datetime.now().strftime('%H:%M:%S'),
        'alert': alert,
        'alert_type': alert_type
    })

@app.route('/professional/dashboard')
def professional_dashboard():
    if 'user_id' not in session or session['user_type'] != 'professional':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Get all children with recent alerts
    cursor.execute('''
        SELECT c.child_id, c.child_name, c.date_of_birth, 
               u.full_name as parent_name, u.username,
               (SELECT heart_rate FROM vital_signs WHERE child_id = c.child_id ORDER BY timestamp DESC LIMIT 1) as latest_hr,
               (SELECT oxygen_saturation FROM vital_signs WHERE child_id = c.child_id ORDER BY timestamp DESC LIMIT 1) as latest_spo2,
               (SELECT temperature FROM vital_signs WHERE child_id = c.child_id ORDER BY timestamp DESC LIMIT 1) as latest_temp,
               (SELECT timestamp FROM vital_signs WHERE child_id = c.child_id ORDER BY timestamp DESC LIMIT 1) as last_reading,
               (SELECT COUNT(*) FROM vital_signs WHERE child_id = c.child_id AND alert_triggered = 1 AND timestamp > datetime('now', '-1 day')) as alerts_24h
        FROM children c
        JOIN users u ON c.parent_id = u.id
        ORDER BY alerts_24h DESC, last_reading DESC
    ''')
    children = cursor.fetchall()
    
    # Get unread messages count
    cursor.execute('''
        SELECT COUNT(*) as count FROM messages 
        WHERE receiver_id = ? AND is_read = 0
    ''', (session['user_id'],))
    unread_result = cursor.fetchone()
    unread_messages = unread_result['count'] if unread_result else 0
    
    # Get recent alerts
    cursor.execute('''
        SELECT v.*, c.child_name, u.full_name as parent_name
        FROM vital_signs v
        JOIN children c ON v.child_id = c.child_id
        JOIN users u ON c.parent_id = u.id
        WHERE v.alert_triggered = 1
        ORDER BY v.timestamp DESC
        LIMIT 20
    ''')
    recent_alerts = cursor.fetchall()
    
    conn.close()
    
    return render_template('professional_dashboard.html',
                         children=children,
                         user_name=session.get('full_name'),
                         unread_messages=unread_messages,
                         recent_alerts=recent_alerts)

@app.route('/professional/child/<int:child_id>')
def professional_view_child(child_id):
    if 'user_id' not in session or session['user_type'] != 'professional':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Get child and parent info
    cursor.execute('''
        SELECT c.*, u.full_name as parent_name, u.username as parent_username, u.id as parent_id
        FROM children c
        JOIN users u ON c.parent_id = u.id
        WHERE c.child_id = ?
    ''', (child_id,))
    child = cursor.fetchone()
    
    if not child:
        flash('Barn ikke fundet', 'danger')
        return redirect(url_for('professional_dashboard'))
    
    # Get vital signs history
    cursor.execute('''
        SELECT * FROM vital_signs 
        WHERE child_id = ?
        ORDER BY timestamp DESC
        LIMIT 200
    ''', (child_id,))
    vital_signs = cursor.fetchall()
    
    # Get consultations
    cursor.execute('''
        SELECT c.*, u.full_name as professional_name
        FROM consultations c
        JOIN users u ON c.professional_id = u.id
        WHERE c.child_id = ?
        ORDER BY c.consultation_date DESC
    ''', (child_id,))
    consultations = cursor.fetchall()
    
    conn.close()
    
    return render_template('professional_child_detail.html',
                         child=child,
                         vital_signs=vital_signs,
                         consultations=consultations,
                         now=datetime.now())

@app.route('/add-consultation', methods=['POST'])
def add_consultation():
    if 'user_id' not in session:
        flash('Adgang nægtet', 'danger')
        return redirect(url_for('login'))
    
    child_id = request.form.get('child_id')
    notes = request.form.get('notes')
    
    if not child_id or not notes:
        flash('Udfyld alle felter', 'danger')
        return redirect(request.referrer or url_for('professional_dashboard'))
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute('''
            INSERT INTO consultations (child_id, professional_id, consultation_date, notes)
            VALUES (?, ?, ?, ?)
        ''', (child_id, session['user_id'], datetime.now(), notes))
        conn.commit()
        flash('Konsultationsnoter gemt!', 'success')
    except Exception as e:
        conn.rollback()
        flash(f'Fejl: {str(e)}', 'danger')
    finally:
        conn.close()
    
    # Redirect back to appropriate page
    if session['user_type'] == 'parent':
        return redirect(url_for('view_child', child_id=child_id))
    else:
        return redirect(url_for('professional_view_child', child_id=child_id))

@app.route('/messages')
def messages():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Get received messages
    cursor.execute('''
        SELECT m.*, u.full_name as sender_name
        FROM messages m
        JOIN users u ON m.sender_id = u.id
        WHERE m.receiver_id = ?
        ORDER BY m.sent_date DESC
    ''', (session['user_id'],))
    received = cursor.fetchall()
    
    # Get sent messages
    cursor.execute('''
        SELECT m.*, u.full_name as receiver_name
        FROM messages m
        JOIN users u ON m.receiver_id = u.id
        WHERE m.sender_id = ?
        ORDER BY m.sent_date DESC
    ''', (session['user_id'],))
    sent = cursor.fetchall()
    
    # Get all users for new message
    cursor.execute('SELECT id, full_name, user_type FROM users WHERE id != ?', (session['user_id'],))
    recipients = cursor.fetchall()
    
    conn.close()
    
    return render_template('messages.html',
                         received=received,
                         sent=sent,
                         recipients=recipients)

@app.route('/send-message', methods=['POST'])
def send_message():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    receiver_id = request.form.get('receiver_id')
    subject = request.form.get('subject')
    content = request.form.get('content')
    
    if not receiver_id or not subject or not content:
        flash('Udfyld alle felter', 'danger')
        return redirect(url_for('messages'))
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        INSERT INTO messages (sender_id, receiver_id, subject, content, sent_date)
        VALUES (?, ?, ?, ?, ?)
    ''', (session['user_id'], receiver_id, subject, content, datetime.now()))
    conn.commit()
    conn.close()
    
    flash('Besked sendt!', 'success')
    return redirect(url_for('messages'))

@app.route('/message/<int:message_id>')
def view_message(message_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT m.*, 
               u1.full_name as sender_name,
               u2.full_name as receiver_name
        FROM messages m
        JOIN users u1 ON m.sender_id = u1.id
        JOIN users u2 ON m.receiver_id = u2.id
        WHERE m.message_id = ?
    ''', (message_id,))
    message = cursor.fetchone()
    
    if not message or (message['receiver_id'] != session['user_id'] and message['sender_id'] != session['user_id']):
        flash('Besked ikke fundet', 'danger')
        return redirect(url_for('messages'))
    
    # Mark as read if user is receiver
    if message['receiver_id'] == session['user_id'] and not message['is_read']:
        cursor.execute('UPDATE messages SET is_read = 1 WHERE message_id = ?', (message_id,))
        conn.commit()
    
    conn.close()
    
    return render_template('view_message.html', message=message)

@app.route('/delete-message/<int:message_id>', methods=['POST'])
def delete_message(message_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Verify ownership
    cursor.execute('SELECT * FROM messages WHERE message_id = ? AND (sender_id = ? OR receiver_id = ?)',
                  (message_id, session['user_id'], session['user_id']))
    message = cursor.fetchone()
    
    if message:
        cursor.execute('DELETE FROM messages WHERE message_id = ?', (message_id,))
        conn.commit()
        flash('Besked slettet', 'success')
    else:
        flash('Besked ikke fundet', 'danger')
    
    conn.close()
    return redirect(url_for('messages'))

@app.route('/restart-app')
def restart_app():
    import sys
    import subprocess
    
    print("\n" + "="*60)
    print("RESTARTING APPLICATION WITH FRESH DATABASE")
    print("="*60)
    
    db_path = app.config['DATABASE']
    if os.path.exists(db_path):
        try:
            os.remove(db_path)
            print(f"✅ Deleted database: {db_path}")
        except Exception as e:
            print(f"⚠️ Could not delete database: {e}")
    
    print("Restarting Flask application...")
    python = sys.executable
    subprocess.Popen([python] + sys.argv)
    
    return """
    <html>
    <head>
        <meta http-equiv="refresh" content="3;url=/" />
        <style>
            body { font-family: Arial, sans-serif; text-align: center; padding: 50px; }
            .message { background-color: #e6f3ff; padding: 20px; border-radius: 10px; }
        </style>
    </head>
    <body>
        <div class="message">
            <h1>Application Restarting...</h1>
            <p>Database has been reset and application is restarting.</p>
            <p>You will be redirected to the home page in 3 seconds.</p>
            <p>If not, <a href="/">click here</a>.</p>
        </div>
    </body>
    </html>
    """

if __name__ == '__main__':
    print("=" * 60)
    print("STARTING PEDIATRIC MONITOR - ARM BAND SYSTEM")
    print("=" * 60)
    
    init_db()
    add_demo_data()
    
    print("\n" + "="*60)
    print("Server running on http://localhost:5000")
    print("\nLOGIN CREDENTIALS:")
    print("  Healthcare Professional: username='nurse_anna', password='anna123'")
    print("  Parents: username='mama_sarah', 'papa_john', 'mama_grace', 'mama_maria', 'papa_david'")
    print("  Parent password: 'childcare123'")
    print("="*60)
    
    app.run(debug=True, host='0.0.0.0', port=5000)