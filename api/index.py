import os
import json
import hashlib
import psycopg2
import psycopg2.extras
from flask import Flask, request, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

DATABASE_URL = os.environ.get('DATABASE_URL')


def get_conn():
    return psycopg2.connect(DATABASE_URL, sslmode='require')


def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


def check_password(password, hashed):
    return hash_password(password) == hashed


# ─── Init DB ────────────────────────────────────────────────────────────────

@app.route('/api/init-db', methods=['GET'])
def init_db():
    """Call this once after deploy to create tables."""
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                plain_password TEXT
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS chat_history (
                id SERIAL PRIMARY KEY,
                username TEXT NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                timestamp TIMESTAMPTZ DEFAULT NOW()
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS qa_answers (
                id SERIAL PRIMARY KEY,
                question TEXT NOT NULL UNIQUE,
                answer TEXT NOT NULL,
                category TEXT,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
        ''')
        conn.commit()

        # Add default Q&A if empty
        cur.execute('SELECT COUNT(*) FROM qa_answers')
        count = cur.fetchone()[0]
        if count == 0:
            default_qa = [
                ("10th के बाद क्या करें", "10th के बाद आपके पास तीन विकल्प हैं: 1) 11th Science लो अगर Engineering/Medical चाहिए 2) Commerce लो अगर CA/Business चाहिए 3) Arts लो अगर humanities में रुचि हो।", "Education Path"),
                ("Engineering कैसे करें", "Engineering के लिए 11th-12th में PCM पढ़ो, फिर JEE Main/Advanced दो। B.Tech 4 साल का course है।", "Education Path"),
                ("Medical कैसे करें", "Medical के लिए 11th-12th में PCB पढ़ो, फिर NEET exam दो। MBBS 5.5 साल का होता है।", "Education Path"),
                ("Government Job के लिए क्या करें", "Government job के लिए Graduation करो फिर SSC, RRB, UPSC की तैयारी करो। Mock tests दो।", "Government Job"),
                ("UPSC क्या है", "UPSC भारत की सबसे बड़ी परीक्षा है IAS, IPS जैसी posts के लिए। 2-3 साल की preparation चाहिए।", "Government Job"),
                ("SSC क्या है", "SSC (Staff Selection Commission) government clerks/assistants के लिए exams कराती है जैसे CGL, CHSL, MTS।", "Government Job"),
                ("ITI क्या है", "ITI से आप electrical, plumbing, welding जैसे technical trades सीख सकते हो। 8th/10th बाद कर सकते हो।", "Alternate Path"),
                ("Diploma क्या है", "Polytechnic Diploma 3 साल का technical course है जो 10th के बाद किया जा सकता है। B.Tech में lateral entry मिलती है।", "Alternate Path"),
            ]
            for q, a, cat in default_qa:
                try:
                    cur.execute(
                        'INSERT INTO qa_answers (question, answer, category) VALUES (%s, %s, %s)',
                        (q, a, cat)
                    )
                except Exception:
                    pass
            conn.commit()

        cur.close()
        conn.close()
        return jsonify({'msg': 'Database initialized successfully ✅', 'tables': ['users', 'chat_history', 'qa_answers']}), 200
    except Exception as e:
        return jsonify({'msg': 'Error', 'error': str(e)}), 500


# ─── Auth ────────────────────────────────────────────────────────────────────

@app.route('/api/register', methods=['POST'])
def register():
    data = request.get_json() or {}
    username = data.get('username', '').strip()
    password = data.get('password', '')

    if not username or not password:
        return jsonify({'msg': 'Username and password required'}), 400

    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute(
            'INSERT INTO users (username, password, plain_password) VALUES (%s, %s, %s)',
            (username, hash_password(password), password)
        )
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'msg': 'Registered Successfully ✅'}), 201
    except psycopg2.errors.UniqueViolation:
        return jsonify({'msg': 'User already exists ❌'}), 400
    except Exception as e:
        return jsonify({'msg': 'Error ❌', 'error': str(e)}), 500


@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json() or {}
    username = data.get('username', '').strip()
    password = data.get('password', '')

    if not username or not password:
        return jsonify({'msg': 'Username and password required'}), 400

    try:
        conn = get_conn()
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute('SELECT * FROM users WHERE username = %s', (username,))
        user = cur.fetchone()
        cur.close()
        conn.close()

        if not user:
            return jsonify({'msg': 'User not found ❌'}), 404
        elif check_password(password, user['password']):
            return jsonify({'msg': 'Login Success ✅'}), 200
        else:
            return jsonify({'msg': 'Invalid Credentials ❌'}), 401
    except Exception as e:
        return jsonify({'msg': 'Error ❌', 'error': str(e)}), 500


# ─── Chat History ─────────────────────────────────────────────────────────────

@app.route('/api/save-chat', methods=['POST'])
def save_chat():
    data = request.get_json() or {}
    username = data.get('username', 'anonymous').strip()
    question = data.get('question', '').strip()
    answer = data.get('answer', '').strip()

    if not question or not answer:
        return jsonify({'msg': 'Question and answer required'}), 400

    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute(
            'INSERT INTO chat_history (username, question, answer) VALUES (%s, %s, %s)',
            (username, question, answer)
        )
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'msg': 'Chat saved ✅'}), 200
    except Exception as e:
        return jsonify({'msg': 'Error saving chat', 'error': str(e)}), 500


@app.route('/api/get-chat-history', methods=['GET'])
def get_chat_history():
    username = request.args.get('username', 'anonymous')
    try:
        conn = get_conn()
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(
            'SELECT * FROM chat_history WHERE username = %s ORDER BY timestamp DESC',
            (username,)
        )
        chats = cur.fetchall()
        cur.close()
        conn.close()
        return jsonify({'chats': [dict(c) for c in chats]}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ─── Q&A Management ──────────────────────────────────────────────────────────

@app.route('/api/get-all-qa', methods=['GET'])
def get_all_qa():
    try:
        conn = get_conn()
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute('SELECT * FROM qa_answers ORDER BY id DESC')
        qas = cur.fetchall()
        cur.close()
        conn.close()
        qa_list = [dict(q) for q in qas]
        return jsonify({'qas': qa_list, 'total': len(qa_list)}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/add-qa', methods=['POST'])
def add_qa():
    data = request.get_json() or {}
    question = data.get('question', '').strip()
    answer = data.get('answer', '').strip()
    category = data.get('category', 'General').strip()

    if not question or not answer:
        return jsonify({'msg': 'Question and answer required'}), 400

    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute(
            'INSERT INTO qa_answers (question, answer, category) VALUES (%s, %s, %s)',
            (question, answer, category)
        )
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'msg': 'Q&A added ✅'}), 201
    except psycopg2.errors.UniqueViolation:
        return jsonify({'msg': 'Question already exists'}), 400
    except Exception as e:
        return jsonify({'msg': 'Error', 'error': str(e)}), 500


@app.route('/api/search-qa', methods=['POST'])
def search_qa():
    data = request.get_json() or {}
    query = data.get('query', '').strip().lower()

    if not query:
        return jsonify({'msg': 'Query required'}), 400

    try:
        conn = get_conn()
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(
            'SELECT * FROM qa_answers WHERE LOWER(question) LIKE %s OR LOWER(answer) LIKE %s',
            (f'%{query}%', f'%{query}%')
        )
        results = cur.fetchall()
        cur.close()
        conn.close()

        if results:
            return jsonify({'found': True, 'results': [dict(r) for r in results]}), 200
        else:
            return jsonify({'found': False, 'msg': 'No matching Q&A found'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/delete-qa', methods=['POST'])
def delete_qa():
    data = request.get_json() or {}
    qa_id = data.get('id')

    if not qa_id:
        return jsonify({'msg': 'ID required'}), 400

    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute('DELETE FROM qa_answers WHERE id = %s', (qa_id,))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'msg': 'Q&A deleted ✅'}), 200
    except Exception as e:
        return jsonify({'msg': 'Error', 'error': str(e)}), 500


if __name__ == '__main__':
    app.run(debug=True, port=5000)
