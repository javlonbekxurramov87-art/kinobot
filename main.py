# bot.py
# by @rocketlaunched (optimized by GPT-5)
import os
import time
import sqlite3
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from datetime import datetime
from dotenv import load_dotenv
from collections import defaultdict
import re

# ------------------------------
# STEP 1: LOAD ENV VARIABLES
# ------------------------------
def load_env():
    load_dotenv()
    BOT_TOKEN = os.getenv('BOT_TOKEN', '').strip()
    GATEWAY_CHANNEL = os.getenv('GATEWAY_CHANNEL', '').strip()
    STORAGE_CHANNEL_ID = int(os.getenv('STORAGE_CHANNEL_ID', '0'))
    ADMIN_IDS = [int(aid) for aid in os.getenv('ADMIN_IDS', '').split(',') if aid.strip()]
    return BOT_TOKEN, GATEWAY_CHANNEL, STORAGE_CHANNEL_ID, ADMIN_IDS

BOT_TOKEN, GATEWAY_CHANNEL, STORAGE_CHANNEL_ID, ADMIN_IDS = load_env()
bot = telebot.TeleBot(BOT_TOKEN)

print(f"[INIT] Bot started. Gateway channel: {GATEWAY_CHANNEL}")

# ------------------------------
# STEP 2: DATABASE INIT
# ------------------------------
DB_FILE = 'bot.db'

def init_db():
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute('''
        CREATE TABLE IF NOT EXISTS assets (
            code TEXT PRIMARY KEY,
            msg_id INTEGER NOT NULL,
            file_id TEXT,
            title TEXT,
            mime TEXT,
            created_at TEXT
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS logs (
            time_utc TEXT,
            event TEXT,
            user_id INTEGER,
            username TEXT,
            text TEXT,
            ok INTEGER
        )
    ''')
    conn.commit()
    conn.close()

init_db()

# ------------------------------
# STEP 3: LOGGING FUNCTION
# ------------------------------
def log_event(event, user_id, username, text, ok):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    time_utc = datetime.utcnow().isoformat()
    cur.execute('''
        INSERT INTO logs (time_utc, event, user_id, username, text, ok)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (time_utc, event, user_id, username, text, int(ok)))
    conn.commit()
    conn.close()

    # Optional admin notification
    if event in ['start', 'delivery']:
        for admin_id in ADMIN_IDS:
            try:
                bot.send_message(
                    admin_id,
                    f"{event.upper()}: User {username} ({user_id}) - {text} - OK: {ok}"
                )
            except:
                pass

# ------------------------------
# STEP 4: CHECK SUBSCRIPTION
# ------------------------------
def check_sub(user_id: int) -> bool:
    try:
        channel = GATEWAY_CHANNEL.strip()
        if not channel.startswith("@") and not channel.startswith("t.me/"):
            channel = "@" + channel

        member = bot.get_chat_member(channel, user_id)
        status = getattr(member, "status", "none")
        print(f"[DEBUG] check_sub => user_id={user_id}, channel={channel}, status={status}")
        return status in ["member", "administrator", "creator"]

    except Exception as e:
        print(f"[ERROR] get_chat_member ishlamadi: {e}")
        return False

# ------------------------------
# STEP 5: RATE LIMIT (3 / 30s)
# ------------------------------
rate_limits = defaultdict(list)

def check_rate_limit(user_id):
    now = time.time()
    rate_limits[user_id] = [t for t in rate_limits[user_id] if now - t < 30]
    if len(rate_limits[user_id]) >= 3:
        return False
    rate_limits[user_id].append(now)
    return True

# ------------------------------
# STEP 6: HANDLE CODE
# ------------------------------
def handle_code(user_id, code, username):
    if not check_rate_limit(user_id):
        bot.send_message(user_id, "Juda tez-tez so'rov yuboryapsiz. 30 soniya kuting.")
        log_event('ratelimit', user_id, username, code, False)
        return

    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute('SELECT msg_id, file_id, title, mime FROM assets WHERE code = ?', (code,))
    asset = cur.fetchone()
    conn.close()

    if not asset:
        bot.send_message(user_id, "Bunday kod topilmadi.")
        log_event('code_not_found', user_id, username, code, False)
        return

    msg_id, file_id, title, mime = asset
    log_event('delivery', user_id, username, f"Code {code}: {title}", True)
    copy_or_send(user_id, msg_id, file_id, mime)

# ------------------------------
# STEP 7: COPY / SEND
# ------------------------------
def copy_or_send(user_id, msg_id, file_id, mime):
    if file_id:
        # resend cached file_id
        try:
            if mime.startswith('video'):
                bot.send_video(user_id, file_id, protect_content=True)
            elif mime.startswith('audio'):
                bot.send_audio(user_id, file_id, protect_content=True)
            else:
                bot.send_document(user_id, file_id, protect_content=True)
        except Exception as e:
            print(f"[ERROR] send_cached_file: {e}")
    else:
        # copy first time
        try:
            sent_msg = bot.copy_message(
                chat_id=user_id,
                from_chat_id=STORAGE_CHANNEL_ID,
                message_id=msg_id,
                protect_content=True
            )

            # extract file_id
            file_id = None
            mime = None
            if hasattr(sent_msg, 'video') and sent_msg.video:
                file_id = sent_msg.video.file_id
                mime = 'video/mp4'
            elif hasattr(sent_msg, 'audio') and sent_msg.audio:
                file_id = sent_msg.audio.file_id
                mime = 'audio/mp3'
            elif hasattr(sent_msg, 'document') and sent_msg.document:
                file_id = sent_msg.document.file_id
                mime = sent_msg.document.mime_type

            if file_id:
                conn = sqlite3.connect(DB_FILE)
                cur = conn.cursor()
                cur.execute(
                    'UPDATE assets SET file_id = ?, mime = ? WHERE msg_id = ?',
                    (file_id, mime, msg_id)
                )
                conn.commit()
                conn.close()
        except Exception as e:
            print(f"[ERROR] copy_or_send: {e}")

# ------------------------------
# STEP 8: USER HANDLERS
# ------------------------------
@bot.message_handler(commands=['start'])
def handle_start(message):
    user_id = message.from_user.id
    username = message.from_user.username or 'unknown'
    log_event('start', user_id, username, '/start', True)

    if not check_sub(user_id):
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("📢 Obuna bo‘lish", url=f"https://t.me/{GATEWAY_CHANNEL.lstrip('@')}"))
        markup.add(InlineKeyboardButton("✅ Obunani tekshirish", callback_data="check"))
        bot.send_message(
            user_id,
            f"Kodni yuboring (masalan, 12345).\nAvval {GATEWAY_CHANNEL} kanaliga obuna bo‘ling.",
            reply_markup=markup,
            disable_web_page_preview=True
        )
    else:
        bot.send_message(user_id, "Kodni yuboring (masalan, 12345).")

@bot.callback_query_handler(func=lambda call: call.data == 'check')
def handle_check(call):
    user_id = call.from_user.id
    if check_sub(user_id):
        bot.answer_callback_query(call.id, "✅ Obuna tasdiqlandi!")
        bot.edit_message_text("Endi kodni yuboring (masalan, 12345).", call.message.chat.id, call.message.message_id)
    else:
        bot.answer_callback_query(call.id, "Hali obuna bo‘lmagansiz.", show_alert=True)

@bot.message_handler(func=lambda message: True)
def handle_message(message):
    user_id = message.from_user.id
    username = message.from_user.username or 'unknown'
    text = message.text.strip()

    if user_id not in ADMIN_IDS and not check_sub(user_id):
        handle_start(message)
        return

    if re.match(r'^\d{1,10}$', text):
        handle_code(user_id, text, username)
    elif user_id in ADMIN_IDS:
        handle_admin(message)
    else:
        bot.send_message(user_id, "Faqat raqamli kodlarni qabul qilaman (1-10 ta raqam).")
        log_event('invalid_input', user_id, username, text, False)

# ------------------------------
# STEP 9: ADMIN COMMANDS
# ------------------------------
def handle_admin(message):
    user_id = message.from_user.id
    text = message.text.strip()
    parts = text.split(maxsplit=2)

    if parts[0] == '/add' and len(parts) >= 3:
        code = parts[1]
        msg_id = int(parts[2].split()[0])
        title = ' '.join(parts[2].split()[1:]) or f"Asset {code}"
        created_at = datetime.utcnow().isoformat()

        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute('''
            INSERT OR REPLACE INTO assets (code, msg_id, file_id, title, mime, created_at)
            VALUES (?, ?, NULL, ?, NULL, ?)
        ''', (code, msg_id, title, created_at))
        conn.commit()
        conn.close()

        bot.send_message(user_id, f"✅ Added/Updated: {code} -> {msg_id} '{title}'")

    elif parts[0] == '/del' and len(parts) == 2:
        code = parts[1]
        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute('DELETE FROM assets WHERE code = ?', (code,))
        conn.commit()
        conn.close()
        bot.send_message(user_id, f"🗑 Deleted: {code}")

    elif parts[0] == '/list':
        limit = int(parts[1]) if len(parts) > 1 else 10
        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute('SELECT code, msg_id, title FROM assets LIMIT ?', (limit,))
        assets = cur.fetchall()
        conn.close()
        if assets:
            msg = "\n".join([f"{c}: {m} — {t}" for c, m, t in assets])
        else:
            msg = "No assets yet."
        bot.send_message(user_id, msg)

    elif parts[0] == '/stats':
        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute('SELECT COUNT(DISTINCT user_id) FROM logs')
        users = cur.fetchone()[0]
        cur.execute('SELECT COUNT(*) FROM logs')
        messages = cur.fetchone()[0]
        cur.execute('SELECT COUNT(*) FROM logs WHERE event="delivery" AND ok=1')
        deliveries = cur.fetchone()[0]
        conn.close()
        bot.send_message(user_id, f"👥 Users: {users}\n💬 Messages: {messages}\n📦 Deliveries: {deliveries}")

    else:
        bot.send_message(user_id, "Admin commands:\n/add <code> <msg_id> <title>\n/del <code>\n/list [limit]\n/stats")

# ------------------------------
# STEP 10: MAIN LOOP
# ------------------------------
if __name__ == '__main__':
    while True:
        try:
            print("[BOT] Running polling...")
            bot.infinity_polling(skip_pending=True)
        except Exception as e:
            print(f"[ERROR] Polling error: {e}")
            time.sleep(5)
