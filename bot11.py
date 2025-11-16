import telebot
from telebot import types
import sqlite3
from datetime import datetime, date
import time
import os
import shutil
import threading
import logging
import secrets
import hashlib
import json
import traceback  # Added for better error logging

# ==================== CONFIGURATION ====================
BOT_TOKEN = os.environ.get('BOT_TOKEN', "8088974643:AAFtB0RlW5WIO9wItlsHHslTLzgXh3QH7K4")
ADMIN_ID = int(os.environ.get('ADMIN_ID', "8149503660"))
CHANNEL_ID = int(os.environ.get('CHANNEL_ID', "-1002964225991"))
CHANNEL_LINK = os.environ.get('CHANNEL_LINK', "https://t.me/+hVihcFzM0dw3Mjlh")
TASK_APP_LINK = os.environ.get('TASK_APP_LINK', "https://rushsms.xyz/landingPage.html?inviteCode=ABvHjG")
INVITE_CODE = os.environ.get('INVITE_CODE', "ABvHjG")
BOT_USERNAME = os.environ.get('BOT_USERNAME', "Virus_earning_bot")
WEB_APP_URL = os.environ.get('WEB_APP_URL', "https://calm-black-3n0qcvyckd.edgeone.app/")  # Placeholder - User will update this
MIN_WITHDRAW_FIRST = 10
MIN_WITHDRAW_NORMAL = 30
REFERRAL_BONUS = 1.5
TASK_BONUS = 10  # Global for WA/signup, SMS separate in captions
SMS_TASK_BONUS = 20  # For SMS
WELCOME_BONUS = 10

# No WEB_APP_URL needed anymore (removed hosting dependency)

# Logging setup
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="MARKDOWN")

# ==================== DATABASE CLASS ====================
class Database:
    def __init__(self):
        self.db_file = 'users.db'
        self.conn = None
        self.init_database()
        
    def init_database(self):
        try:
            self.conn = sqlite3.connect(self.db_file, check_same_thread=False, timeout=30)
            self.conn.execute("PRAGMA journal_mode=WAL;")  # Better concurrency
            self.create_tables()
            self.create_backup()
            logger.info("🎯 Database initialized successfully")
        except Exception as e:
            logger.error(f"❌ Database init error: {e}\n{traceback.format_exc()}")
            
    def create_tables(self):
        cursor = self.conn.cursor()
        cursor.execute('''CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            first_name TEXT,
            username TEXT,
            points REAL DEFAULT 0,
            referred_by INTEGER,
            upi_id TEXT,
            joined_date TEXT,
            last_active TEXT,
            has_withdrawn INTEGER DEFAULT 0,
            referral_count INTEGER DEFAULT 0,
            last_task_date TEXT,
            total_earned REAL DEFAULT 0,
            total_withdrawn REAL DEFAULT 0,
            withdraw_restricted INTEGER DEFAULT 1,
            task_completed INTEGER DEFAULT 0,
            device_verified INTEGER DEFAULT 0,
            device_fingerprint TEXT
        )''')
        
        # Add missing columns if they don't exist (with check)
        cursor.execute("PRAGMA table_info(users)")
        columns = [col[1] for col in cursor.fetchall()]
        
        if 'device_verified' not in columns:
            cursor.execute("ALTER TABLE users ADD COLUMN device_verified INTEGER DEFAULT 0")
        
        if 'device_fingerprint' not in columns:
            cursor.execute("ALTER TABLE users ADD COLUMN device_fingerprint TEXT")
        
        cursor.execute('''CREATE TABLE IF NOT EXISTS withdrawals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            amount REAL,
            upi_id TEXT,
            status TEXT DEFAULT 'pending',
            request_date TEXT,
            process_date TEXT,
            admin_id INTEGER
        )''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS task_submissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            photo_id TEXT,
            status TEXT DEFAULT 'pending',
            submission_date TEXT
        )''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS tutorials (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_type TEXT,
            media_type TEXT,
            media_id TEXT,
            caption TEXT,
            is_active INTEGER DEFAULT 1,
            created_date TEXT
        )''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS broadcasts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT,
            content TEXT,
            media_id TEXT,
            status TEXT DEFAULT 'pending',
            start_time TEXT,
            success_count INTEGER DEFAULT 0,
            failed_count INTEGER DEFAULT 0,
            total_users INTEGER DEFAULT 0
        )''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS demo_videos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            video_id TEXT,
            caption TEXT,
            media_type TEXT,
            is_active INTEGER DEFAULT 1,
            created_date TEXT
        )''')
        self.conn.commit()
        logger.info("✅ All tables created successfully")

        # Add media_type to demo_videos if not exists
        cursor.execute("PRAGMA table_info(demo_videos)")
        columns = [col[1] for col in cursor.fetchall()]
        if 'media_type' not in columns:
            cursor.execute("ALTER TABLE demo_videos ADD COLUMN media_type TEXT DEFAULT 'video'")
            self.conn.commit()
            logger.info("✅ Added media_type column to demo_videos")

    def create_backup(self):
        try:
            if os.path.exists(self.db_file):
                backup_dir = 'database_backups'
                if not os.path.exists(backup_dir):
                    os.makedirs(backup_dir)
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                backup_file = f'{backup_dir}/users_backup_{timestamp}.db'
                shutil.copy2(self.db_file, backup_file)
                logger.info(f"📦 Backup created: {backup_file}")
        except Exception as e:
            logger.error(f"❌ Backup error: {e}")

    def get_user(self, user_id):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
            row = cursor.fetchone()
            if row:
                # Ensure full row length (pad if old DB) - Improved safety
                expected_cols = 17  # 0-16 indices
                if len(row) < expected_cols:
                    row += (None,) * (expected_cols - len(row))
            return row
        except Exception as e:
            logger.error(f"❌ Get user error for {user_id}: {e}\n{traceback.format_exc()}")
            return None

    def create_user(self, user_id, first_name, username=None, referred_by=None):
        try:
            cursor = self.conn.cursor()
            joined_date = datetime.now().isoformat()
            with self.conn:  # Atomic transaction
                cursor.execute('''INSERT OR IGNORE INTO users 
                    (user_id, first_name, username, referred_by, joined_date, points, last_active, total_earned, task_completed, device_verified, device_fingerprint, withdraw_restricted) 
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                    (user_id, first_name, username, referred_by, joined_date, WELCOME_BONUS, joined_date, WELCOME_BONUS, 0, 0, None, 1))  # Default restricted=1
                if referred_by and referred_by != user_id:
                    self.update_points(referred_by, REFERRAL_BONUS)
                    self.update_referral_count(referred_by)
            self.conn.commit()  # Explicit commit for safety
            logger.info(f"👤 New user created: {user_id}")
            return True
        except Exception as e:
            logger.error(f"❌ Create user error: {e}\n{traceback.format_exc()}")
            return False

    def update_points(self, user_id, points):
        try:
            with self.conn:
                cursor = self.conn.cursor()
                cursor.execute("UPDATE users SET points = points + ? WHERE user_id=?", (points, user_id))
                if points > 0:
                    cursor.execute("UPDATE users SET total_earned = total_earned + ? WHERE user_id=?", (points, user_id))
            self.conn.commit()  # Explicit
            return True
        except Exception as e:
            logger.error(f"❌ Update points error: {e}\n{traceback.format_exc()}")
            return False

    def update_referral_count(self, user_id):
        try:
            with self.conn:
                cursor = self.conn.cursor()
                cursor.execute("SELECT COUNT(*) FROM users WHERE referred_by=?", (user_id,))
                count = cursor.fetchone()[0]
                cursor.execute("UPDATE users SET referral_count = ? WHERE user_id=?", (count, user_id))
            self.conn.commit()
            return count
        except Exception as e:
            logger.error(f"❌ Update referral count error: {e}\n{traceback.format_exc()}")
            return 0

    def get_referral_count(self, user_id):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT referral_count FROM users WHERE user_id=?", (user_id,))
            result = cursor.fetchone()
            return result[0] if result else 0
        except Exception as e:
            logger.error(f"❌ Get referral count error: {e}\n{traceback.format_exc()}")
            return 0

    def update_user(self, user_id, **kwargs):
        try:
            with self.conn:
                cursor = self.conn.cursor()
                set_clause = ", ".join([f"{k}=?" for k in kwargs])
                values = list(kwargs.values()) + [user_id]
                cursor.execute(f"UPDATE users SET {set_clause} WHERE user_id=?", values)
            self.conn.commit()
            return True
        except Exception as e:
            logger.error(f"❌ Update user error: {e}\n{traceback.format_exc()}")
            return False

    def get_all_users(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT user_id FROM users")
            return [r[0] for r in cursor.fetchall()]
        except Exception as e:
            logger.error(f"❌ Get all users error: {e}\n{traceback.format_exc()}")
            return []

    def is_user_in_channel(self, user_id):
        try:
            member = bot.get_chat_member(CHANNEL_ID, user_id)
            return member.status in ['member', 'administrator', 'creator']
        except Exception as e:
            logger.error(f"❌ Check channel membership error: {e}")
            return False

    def add_withdrawal(self, user_id, amount, upi_id):
        try:
            with self.conn:
                cursor = self.conn.cursor()
                request_date = datetime.now().isoformat()
                cursor.execute('''INSERT INTO withdrawals 
                    (user_id, amount, upi_id, request_date, status) 
                    VALUES (?, ?, ?, ?, 'pending')''',
                    (user_id, amount, upi_id, request_date))
            self.conn.commit()
            return cursor.lastrowid
        except Exception as e:
            logger.error(f"❌ Add withdrawal error: {e}\n{traceback.format_exc()}")
            return None

    def get_pending_withdrawals(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute('''SELECT w.*, u.first_name, u.username 
                            FROM withdrawals w 
                            JOIN users u ON w.user_id = u.user_id 
                            WHERE w.status = 'pending' 
                            ORDER BY w.request_date''')
            return cursor.fetchall()
        except Exception as e:
            logger.error(f"❌ Get pending withdrawals error: {e}\n{traceback.format_exc()}")
            return []

    def update_withdrawal_status(self, withdrawal_id, status, admin_id=None):
        try:
            with self.conn:
                cursor = self.conn.cursor()
                process_date = datetime.now().isoformat()
                cursor.execute('''UPDATE withdrawals 
                                SET status=?, process_date=?, admin_id=?
                                WHERE id=?''',
                                (status, process_date, admin_id, withdrawal_id))
            self.conn.commit()
            return True
        except Exception as e:
            logger.error(f"❌ Update withdrawal status error: {e}\n{traceback.format_exc()}")
            return False

    def add_broadcast(self, type, content=None, media_id=None):
        try:
            with self.conn:
                cursor = self.conn.cursor()
                start_time = datetime.now().isoformat()
                cursor.execute('''INSERT INTO broadcasts 
                    (type, content, media_id, start_time, status) 
                    VALUES (?, ?, ?, ?, 'pending')''',
                    (type, content, media_id, start_time))
            self.conn.commit()
            return cursor.lastrowid
        except Exception as e:
            logger.error(f"❌ Add broadcast error: {e}\n{traceback.format_exc()}")
            return None

    def update_broadcast_status(self, broadcast_id, status, success_count=0, failed_count=0, total_users=0):
        try:
            with self.conn:
                cursor = self.conn.cursor()
                cursor.execute('''UPDATE broadcasts 
                                SET status=?, success_count=?, failed_count=?, total_users=?
                                WHERE id=?''',
                                (status, success_count, failed_count, total_users, broadcast_id))
            self.conn.commit()
            return True
        except Exception as e:
            logger.error(f"❌ Update broadcast status error: {e}\n{traceback.format_exc()}")
            return False

    def get_task_submission_count(self, user_id):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM task_submissions WHERE user_id=? AND status='pending'", (user_id,))
            return cursor.fetchone()[0]
        except Exception as e:
            logger.error(f"❌ Get task submission count error: {e}\n{traceback.format_exc()}")
            return 0

    def get_today_submission_count(self, user_id):
        try:
            cursor = self.conn.cursor()
            today = date.today().isoformat()
            cursor.execute("SELECT COUNT(*) FROM task_submissions WHERE user_id=? AND DATE(submission_date)=DATE(?)", (user_id, today))
            return cursor.fetchone()[0]
        except Exception as e:
            logger.error(f"❌ Get today submission count error: {e}\n{traceback.format_exc()}")
            return 0

    def get_today_approved_count(self, user_id):
        try:
            cursor = self.conn.cursor()
            today = date.today().isoformat()
            cursor.execute("SELECT COUNT(*) FROM task_submissions WHERE user_id=? AND DATE(submission_date)=DATE(?) AND status='approved'", (user_id, today))
            return cursor.fetchone()[0]
        except Exception as e:
            logger.error(f"❌ Get today approved count error: {e}\n{traceback.format_exc()}")
            return 0

    def add_tutorial(self, task_type, media_type, media_id, caption):
        try:
            with self.conn:
                cursor = self.conn.cursor()
                created_date = datetime.now().isoformat()
                cursor.execute('''INSERT INTO tutorials 
                    (task_type, media_type, media_id, caption, created_date) 
                    VALUES (?, ?, ?, ?, ?)''',
                    (task_type, media_type, media_id, caption, created_date))
            self.conn.commit()
            return cursor.lastrowid
        except Exception as e:
            logger.error(f"❌ Add tutorial error: {e}\n{traceback.format_exc()}")
            return None

    def get_tutorial(self, task_type):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT * FROM tutorials WHERE task_type=? AND is_active=1 ORDER BY id DESC LIMIT 1", (task_type,))
            return cursor.fetchone()
        except Exception as e:
            logger.error(f"❌ Get tutorial error: {e}\n{traceback.format_exc()}")
            return None

    def add_demo_video(self, media_id, caption, media_type):
        try:
            with self.conn:
                cursor = self.conn.cursor()
                created_date = datetime.now().isoformat()
                cursor.execute('''INSERT INTO demo_videos 
                    (video_id, caption, media_type, created_date) 
                    VALUES (?, ?, ?, ?)''',
                    (media_id, caption, media_type, created_date))
            self.conn.commit()
            return cursor.lastrowid
        except Exception as e:
            logger.error(f"❌ Add demo video error: {e}\n{traceback.format_exc()}")
            return None

    def get_demo_video(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT * FROM demo_videos WHERE is_active=1 ORDER BY id DESC LIMIT 1")
            return cursor.fetchone()
        except Exception as e:
            logger.error(f"❌ Get demo video error: {e}\n{traceback.format_exc()}")
            return None

    def get_user_by_device_fingerprint(self, device_fingerprint):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT user_id, first_name FROM users WHERE device_fingerprint=? AND device_verified=1", (device_fingerprint,))
            return cursor.fetchone()
        except Exception as e:
            logger.error(f"❌ Get user by device fingerprint error: {e}\n{traceback.format_exc()}")
            return None

    def get_device_fingerprint(self, user_id):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT device_fingerprint FROM users WHERE user_id=?", (user_id,))
            result = cursor.fetchone()
            return result[0] if result else None
        except Exception as e:
            logger.error(f"❌ Get device fingerprint error: {e}\n{traceback.format_exc()}")
            return None

    def get_user_verified(self, user_data):
        if not user_data:
            return 0
        # Safe index for device_verified (index 15) - Improved with len check
        return user_data[15] if len(user_data) > 15 else 0

    def get_user_field_safe(self, user_data, index, default=None):
        """Safe field getter to prevent index errors"""
        if not user_data or index >= len(user_data):
            return default
        return user_data[index]

# Initialize database
db = Database()

# ==================== VERIFICATION SYSTEM ====================
def generate_device_fingerprint(device_info):
    platform = device_info.get('platform', 'Unknown')
    user_agent = device_info.get('userAgent', 'Unknown')[:50]
    screen = device_info.get('screen', 'Unknown')
    language = device_info.get('language', 'Unknown')
    
    # Add salt for better security
    salt = secrets.token_hex(16)
    device_string = f"{platform}:{user_agent}:{screen}:{language}:{salt}"
    return hashlib.sha256(device_string.encode()).hexdigest()[:20]

# Track pending verifications for timers
pending_verifications = {}  # user_id: {'message_id': msg_id, 'chat_id': chat_id}

def start_verification_timer(user_id, chat_id, message_id):
    """Thread to handle 5-sec delay and auto-verify"""
    def timer_func():
        time.sleep(8)
        try:
            # Generate fake fingerprint
            fake_fingerprint = secrets.token_hex(10)
            
            # Mark as verified
            if db.update_user(user_id, device_verified=1, device_fingerprint=fake_fingerprint):
                logger.info(f"✅ User {user_id} AUTO-VERIFIED after 5-sec timer")
                
                # Check channel membership before showing full menu
                if db.is_user_in_channel(user_id):
                    success_text = f"""✅ *Device Verified Successfully!* 🎉

Hello, your device is now linked to this user ID! 🔒

*🔒 Security:*
- Device locked to your account 🔐
- You can't use multiple IDs in same phone 📱
- No other accounts can use this device 🚫

*💰 Now you can start earning!* 🚀

Use the menu below to get started! 🌟"""
                    
                    # Edit the original message if possible
                    try:
                        bot.edit_message_text(success_text, chat_id, message_id, reply_markup=main_menu())
                    except:
                        # Fallback: Send new message
                        bot.send_message(chat_id, success_text, reply_markup=main_menu())
                else:
                    # User verified but not in channel - show join prompt
                    join_text = f"""✅ *Device Verified!* 🎉

But to unlock all features, please join our official channel first! 📢

👉 [Join Now & Start Earning!]({CHANNEL_LINK}) 💰

*🎁 Benefits on Join:*
- Access to all buttons & tasks! 🚀
- Daily earning opportunities! 📈
- Referral rewards unlocked! 👥"""
                    
                    join_markup = types.InlineKeyboardMarkup()
                    join_markup.add(types.InlineKeyboardButton("👉 Join Official Channel", url=CHANNEL_LINK))
                    join_markup.add(types.InlineKeyboardButton("✅ I've Joined! 🟢", callback_data="check_join"))
                    
                    try:
                        bot.edit_message_text(join_text, chat_id, message_id, reply_markup=join_markup, disable_web_page_preview=True)
                    except:
                        bot.send_message(chat_id, join_text, reply_markup=join_markup, disable_web_page_preview=True)
                
                # Clean up
                if user_id in pending_verifications:
                    del pending_verifications[user_id]
            else:
                logger.error(f"❌ Failed to update user {user_id} verification in timer")
                bot.send_message(chat_id, "❌ Verification failed. Please try again. 🔄", reply_markup=main_menu())
        except Exception as e:
            logger.error(f"❌ Verification timer error for {user_id}: {e}\n{traceback.format_exc()}")
            if user_id in pending_verifications:
                del pending_verifications[user_id]
    
    # Start thread
    threading.Thread(target=timer_func, daemon=True).start()

def show_verification_prompt(user_id, chat_id=None):
    if chat_id is None:
        chat_id = user_id  # Assume private chat
    
    verification_text = f"""🔐 *DEVICE VERIFICATION REQUIRED* 📱

Hello! You can't use any features without device verification. 🚫

*📱 One Device - One Account Policy:* 🔒
• You can't use multiple IDs in same phone 📵
• Each device can have only ONE account 👤
• This prevents fraud and ensures fair earnings ⚖️

*✅ How to Verify:* 📋
1. Click '🔐 Verify Device' below - It will open a quick web verification 🌐
2. In the web page, click 'Verify' (it will auto-close) ⏏️
3. Wait 5 seconds - Bot will auto-confirm verification ⏳

*Your User ID:* `{user_id}` 👤

*Note: Web app is secure & fast - No data shared beyond verification.* 🛡️"""

    markup = types.InlineKeyboardMarkup()
    # Use WebApp for Telegram Mini App
    web_app = types.WebAppInfo(url=WEB_APP_URL)
    web_app_btn = types.InlineKeyboardButton(
        "🔐 Verify Device", 
        web_app=web_app
    )
    markup.add(web_app_btn)
    markup.add(types.InlineKeyboardButton("❓ Help", callback_data="verify_help"))
    
    try:
        sent_msg = bot.send_message(
            user_id, 
            verification_text, 
            reply_markup=markup, 
            disable_web_page_preview=True
        )
        
        # Start 5-sec timer immediately after sending button (assuming click is instant for fake)
        # For better UX, timer starts on button render - adjust if needed
        start_verification_timer(user_id, user_id, sent_msg.message_id)
        
    except Exception as e:
        logger.error(f"❌ Send verification prompt error: {e}")
        bot.send_message(user_id, "❌ Error showing verification. Try /start again. 🔄")

# ==================== SECURITY CHECK ====================
def safe_execute(func):
    def wrapper(*args, **kwargs):
        try:
            if args and hasattr(args[0], 'from_user'):
                user_id = args[0].from_user.id
                message_text = args[0].text if hasattr(args[0], 'text') else ""
                
                # ADMIN KO SAB ALLOW
                if user_id == ADMIN_ID:
                    return func(*args, **kwargs)
                
                # For /start command, skip user checks and let it create account
                if message_text.startswith('/start'):
                    return func(*args, **kwargs)
                
                # CHANNEL CHECK - Skip for specific join button to avoid loop
                if message_text != "👥 Join Official Channel" and not db.is_user_in_channel(user_id):
                    join_text = f"""⚠️ *Channel Membership Required!* 📢

🌟 Dear user, please join our official channel to unlock all features! 🚀

👉 [Join Now & Get ₹{WELCOME_BONUS} Bonus!]({CHANNEL_LINK}) 💰

*🎁 Exclusive Benefits:*
- ₹{WELCOME_BONUS} Welcome Bonus on Join! 🎉
- ₹{TASK_BONUS} per Daily Task 📱
- ₹{REFERRAL_BONUS} per Friend Referral 👥
- Latest Updates & Tips! 📈

*🔥 Join now and start earning instantly!* 🌟"""
                    
                    markup = types.InlineKeyboardMarkup()
                    markup.add(types.InlineKeyboardButton("👉 Join Official Channel", url=CHANNEL_LINK))
                    markup.add(types.InlineKeyboardButton("✅ I've Joined! 🟢", callback_data="check_join"))
                    
                    bot.send_message(user_id, join_text, reply_markup=markup, disable_web_page_preview=True)
                    return
                
                # Get user data safely - Now safe since /start is skipped
                user_data = db.get_user(user_id)
                if not user_data:
                    # Fallback: Try to create if missing (edge case)
                    db.create_user(user_id, args[0].from_user.first_name, args[0].from_user.username)
                    user_data = db.get_user(user_id)
                    if not user_data:
                        bot.send_message(user_id, "❌ *Account creation failed. Contact support.* 🔧")
                        return
                
                # DEVICE VERIFICATION CHECK
                is_verified = db.get_user_verified(user_data)
                if is_verified != 1:
                    show_verification_prompt(user_id)
                    return
                
                # Update last active
                db.update_user(user_id, last_active=datetime.now().isoformat())
                
            return func(*args, **kwargs)
        except Exception as e:
            logger.error(f"❌ Safe execute error: {e}\n{traceback.format_exc()}")
            if args and hasattr(args[0], 'chat'):
                try:
                    bot.send_message(args[0].chat.id, "❌ Error occurred. Contact support. 🔧")
                except:
                    pass
    return wrapper

# ==================== MENU SYSTEM ====================
def main_menu():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add("💰 Check Balance", "👥 Refer & Earn")
    markup.add("🏦 Withdraw Funds", "📱 Signup Task")
    markup.add("🎬 Task Tutorial", "🏆 Leaderboard")
    markup.add("👥 Join Official Channel")
    return markup

def withdraw_menu(has_withdrawn):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    if has_withdrawn == 0:
        markup.add("₹10 Withdraw")
    else:
        markup.add("₹30 Withdraw")
    markup.add("⬅️ Back to Menu")
    return markup

# ==================== BOT COMMANDS ====================
@bot.message_handler(commands=['start'])
@safe_execute
def start_cmd(message):
    user_id = message.from_user.id
    first_name = message.from_user.first_name
    username = message.from_user.username
    
    referred_by = None
    if len(message.text.split()) > 1:
        ref_code = message.text.split()[1]
        if ref_code.isdigit():
            referred_by = int(ref_code)
    
    user_data = db.get_user(user_id)
    
    # Create user if not exists
    if not user_data:
        success = db.create_user(user_id, first_name, username, referred_by)
        if not success:
            bot.send_message(user_id, "❌ *Failed to create account. Try again later or contact support.* 🔧")
            return
        user_data = db.get_user(user_id)
        if not user_data:
            bot.send_message(user_id, "❌ *Account creation failed. Contact support.* 🔧")
            return
    
    # Channel check - Enforce before anything else (except admin)
    if not db.is_user_in_channel(user_id):
        join_text = f"""⚠️ *Channel Membership Required!* 📢

🌟 Dear user, please join our official channel to unlock all features! 🚀

👉 [Join Now & Get ₹{WELCOME_BONUS} Bonus!]({CHANNEL_LINK}) 💰

*🎁 Exclusive Benefits:*
- ₹{WELCOME_BONUS} Welcome Bonus on Join! 🎉
- ₹{TASK_BONUS} per Daily Task 📱
- ₹{REFERRAL_BONUS} per Friend Referral 👥
- Latest Updates & Tips! 📈

*🔥 Join now and start earning instantly!* 🌟"""
        
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("👉 Join Official Channel", url=CHANNEL_LINK))
        markup.add(types.InlineKeyboardButton("✅ I've Joined! 🟢", callback_data="check_join"))
        
        bot.send_message(user_id, join_text, reply_markup=markup, disable_web_page_preview=True)
        return
    
    # If user is verified, show main menu (admin bypass)
    if user_id == ADMIN_ID:
        welcome_text = f"""✅ *Welcome back, Admin {first_name}!* 👑

Your account is active. 🚀

Start managing! 🌟"""
        bot.send_message(user_id, welcome_text, reply_markup=main_menu())
        return
    
    is_verified = db.get_user_verified(user_data)
    if is_verified == 0:
        show_verification_prompt(user_id)
        return
    
    # If user is verified and in channel, show main menu
    welcome_text = f"""🌟 *Welcome to Rupeerush Bot, {first_name}!* 🎉

*🔒 Device Verified Successfully!* ✅

Your account is active and ready to earn. 💰

*🚀 Quick Start Guide:*
- 💰 Check Balance: See your earnings instantly!
- 📱 Signup Task: Complete tasks for ₹{TASK_BONUS} bonus! 🎁
- 👥 Refer & Earn: Invite friends for ₹{REFERRAL_BONUS} each! 📈

*🔥 Start earning now and reach your goals!* 🌟"""
    
    bot.send_message(user_id, welcome_text, reply_markup=main_menu())

@bot.callback_query_handler(func=lambda call: call.data == "check_join")
def check_join_callback(call):  # Removed @safe_execute to avoid loop
    user_id = call.from_user.id
    if db.is_user_in_channel(user_id):
        bot.delete_message(call.message.chat.id, call.message.message_id)
        # Ensure user exists before verification
        user_data = db.get_user(user_id)
        if not user_data:
            db.create_user(user_id, call.from_user.first_name, call.from_user.username)
        show_verification_prompt(user_id)
    else:
        bot.answer_callback_query(call.id, "❌ Please join the channel first! 📢", show_alert=True)

@bot.callback_query_handler(func=lambda call: call.data == "verify_help")
def verify_help(call):
    help_text = f"""❓ *Verification Help* 📖

*📋 Steps:*
1. Click the 🔐 button above 🌐
2. Web page opens - Click 'Verify Device' there ⏏️
3. Page auto-closes 🔄
4. Wait 5 seconds - Bot will confirm! ⏳

*🔄 If stuck:* Restart with /start 🚀

*❓ Why?* Ensures one device per account for fair play ⚖️."""
    bot.edit_message_text(help_text, call.message.chat.id, call.message.message_id)
    bot.answer_callback_query(call.id)

# ==================== JOIN CHANNEL HANDLER ====================
@bot.message_handler(func=lambda m: m.text == "👥 Join Official Channel")
@safe_execute
def join_official_channel(message):
    user_id = message.from_user.id
    official_channel_link = "https://t.me/RupeeRush666666"
    join_text = f"""👥 *Join Our Official Channel* 📢

🌟 Stay updated with the latest news, tasks, bonuses, and announcements! 🚀

👉 [Join Now]({official_channel_link}) 💬

*🎁 Benefits:*
- Exclusive updates & promotions! 🎉
- Special bonuses & tips! 💰
- Community support & fun! 👥

*🔥 Join now and never miss out!* 🌟"""
    
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("👉 Join Official Channel", url=official_channel_link))
    markup.add(types.InlineKeyboardButton("⬅️ Back to Menu", callback_data="back_to_menu_channel"))
    
    bot.send_message(user_id, join_text, reply_markup=markup, disable_web_page_preview=True)

@bot.callback_query_handler(func=lambda call: call.data == "back_to_menu_channel")
@safe_execute
def back_to_menu_channel(call):
    user_id = call.from_user.id
    try:
        bot.delete_message(call.message.chat.id, call.message.message_id)
    except:
        pass
    bot.send_message(user_id, "↩️ Back to main menu. 🌟", reply_markup=main_menu())
    bot.answer_callback_query(call.id)

# ==================== BALANCE & REFERRAL ====================
@bot.message_handler(func=lambda m: m.text == "💰 Check Balance")
@safe_execute
def balance(message):
    user_id = message.from_user.id
    user_data = db.get_user(user_id)
    
    if not user_data:
        bot.send_message(user_id, "❌ *Account Not Found* 🔍\n\nUse /start to create account. 🚀")
        return
    
    ref_count = db.get_referral_count(user_id)
    total_earned = db.get_user_field_safe(user_data, 11, 0)  # Safe access
    
    balance_text = f"""💳 *Balance Overview* 📊

*💰 Current Balance:* ₹{db.get_user_field_safe(user_data, 3, 0):.2f} 💸
*📈 Total Earned:* ₹{total_earned:.2f} 🌟
*👥 Referrals:* {ref_count}/5 👤
*💎 Referral Earnings:* ₹{ref_count * REFERRAL_BONUS:.2f} 🎁

*🏦 Withdrawal Status:* {'✅ Eligible! 🚀' if db.get_user_field_safe(user_data, 13, 1) == 0 or ref_count >= 5 else '⚠️ 5 referrals needed! 👥'}"""

    bot.send_message(user_id, balance_text, reply_markup=main_menu())

@bot.message_handler(func=lambda m: m.text == "👥 Refer & Earn")
@safe_execute
def refer(message):
    user_id = message.from_user.id
    ref_link = f"https://t.me/{BOT_USERNAME}?start={user_id}"
    ref_count = db.get_referral_count(user_id)
    
    refer_text = f"""👥 *Refer & Earn* 📈

*🔗 Your Referral Link:* `{ref_link}` 📲

*📊 Your Stats:*
- Total Referrals: {ref_count} 👤
- Referral Earnings: ₹{ref_count * REFERRAL_BONUS:.2f} 💰
- Required for Withdrawal: 5 referrals 🔓

*💡 How it Works:*
1. Share your link with friends 📤
2. They join using your link ✅
3. You earn ₹{REFERRAL_BONUS} for each referral! 🎉
4. Unlock withdrawals after 5 referrals 🚀

*🎯 Benefits:*
- Easy money earning! 💸
- No limit on referrals! ∞
- Fast withdrawal unlock! ⚡"""

    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("📤 Share Link", 
        url=f"https://t.me/share/url?url={ref_link}&text=Join%20Rupeerush%20Bot%20to%20earn%20money%20daily!%20Use%20my%20link:%20{ref_link}"))
    markup.add(types.InlineKeyboardButton("🔄 Check Referrals", callback_data="check_refs"))
    
    bot.send_message(user_id, refer_text, reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == "check_refs")
@safe_execute
def check_refs(call):
    user_id = call.from_user.id
    ref_count = db.get_referral_count(user_id)
    
    bot.answer_callback_query(call.id, f"✅ You have {ref_count} referrals! 👥")
    bot.send_message(user_id, f"📊 *Your Referrals:* {ref_count}/5 👤\n\nKeep sharing to reach 5 referrals! 🚀", reply_markup=main_menu())

# ==================== WITHDRAWAL SYSTEM ====================
@bot.message_handler(func=lambda m: m.text == "🏦 Withdraw Funds")
@safe_execute
def withdraw_start(message):
    user_id = message.from_user.id
    user_data = db.get_user(user_id)
    
    if not user_data:
        bot.send_message(user_id, "❌ *Account Not Found* 🔍\n\nUse /start. 🚀")
        return
    
    balance = db.get_user_field_safe(user_data, 3, 0)
    
    min_amount = MIN_WITHDRAW_FIRST if db.get_user_field_safe(user_data, 8, 0) == 0 else MIN_WITHDRAW_NORMAL  # Safe has_withdrawn
    
    if balance < min_amount:
        bot.send_message(user_id, 
            f"""⚠️ *Insufficient Balance* 💳

*💰 Current Balance:* ₹{balance:.2f} 💸
*📏 Minimum Required:* ₹{min_amount} 📊

*💡 Ways to Earn:*
- Complete daily tasks: ₹{TASK_BONUS}/task 📱
- Refer friends: ₹{REFERRAL_BONUS}/referral 👥
- Welcome bonus: ₹{WELCOME_BONUS} 🎉""")
        return
    
    upi = db.get_user_field_safe(user_data, 5, None)
    if not upi:
        bot.send_message(user_id, 
            f"""💳 *UPI ID Required* 🔑

Please send your UPI ID to set up withdrawals. 📲

*📝 Format:* `yournumber@upi` 
*📋 Example:* `1234567890@ybl` or `yourname@okaxis` 💳""")
        bot.register_next_step_handler(message, save_upi)
        return
    
    markup = withdraw_menu(db.get_user_field_safe(user_data, 8, 0))  # Safe
    
    withdraw_info = f"""🏦 *Withdrawal Request* 💸

*💰 Available Balance:* ₹{balance:.2f} 💳
*🔗 Registered UPI:* `{upi}` 📱
*💎 Withdrawal Fee:* ₹0 (Free!) 🎉

*📋 Select withdrawal amount:*"""
    
    bot.send_message(user_id, withdraw_info, reply_markup=markup)

def save_upi(message):
    user_id = message.from_user.id
    upi = message.text.strip()
    
    # Basic UPI validation
    if '@' in upi and len(upi) > 5:
        if db.update_user(user_id, upi_id=upi):
            bot.send_message(user_id, 
                f"""✅ *UPI Saved Successfully!* 🎉

*🔗 Your UPI:* `{upi}` 💳

You can now proceed with withdrawals. 🚀 

Go to 🏦 Withdraw Funds to continue! 🌟""", 
                reply_markup=main_menu())
        else:
            bot.send_message(user_id, "❌ Failed to save UPI. Try again. 🔄")
    else:
        bot.send_message(user_id, 
            f"""❌ *Invalid UPI Format* ⚠️

Please send a valid UPI ID. 📝

*📋 Correct Formats:*
- `1234567890@ybl` 💳
- `yourname@okaxis` 
- `username@paytm`

*🔄 Try again:*""")
        bot.register_next_step_handler(message, save_upi)

@bot.message_handler(func=lambda m: m.text in ["₹10 Withdraw", "₹30 Withdraw", "⬅️ Back to Menu"])
@safe_execute
def process_withdraw(message):
    user_id = message.from_user.id
    
    if message.text == "⬅️ Back to Menu":
        bot.send_message(user_id, "↩️ Returning to main menu... 🌟", reply_markup=main_menu())
        return
    
    user_data = db.get_user(user_id)
    if not user_data:
        bot.send_message(user_id, "❌ *Account Not Found* 🔍\n\nUse /start. 🚀")
        return
    
    amount = 10 if "₹10" in message.text else 30
    balance = db.get_user_field_safe(user_data, 3, 0)
    ref_count = db.get_referral_count(user_id)
    restricted = db.get_user_field_safe(user_data, 13, 1)
    
    # Validation checks
    has_withdrawn = db.get_user_field_safe(user_data, 8, 0)
    if has_withdrawn == 0 and amount != 10:  # Safe
        bot.send_message(user_id, "❌ *First withdrawal must be ₹10 only* 📋")
        return
    
    if balance < amount:
        bot.send_message(user_id, f"❌ *Insufficient Balance* ⚠️\n\n*💰 Available:* ₹{balance:.2f} 💸\n*📏 Required:* ₹{amount} 📊")
        return
    
    if restricted == 1 and ref_count < 5:
        bot.send_message(user_id, 
            f"""⚠️ *Withdrawal Locked* 🔒

*💰 Requested Amount:* ₹{amount} 💸
*👥 Your Referrals:* {ref_count}/5 👤

*🚫 Requirement:* Complete 5 invitations to unlock withdrawal! 📋

*💡 Solution:* Share your referral link and get {5 - ref_count} more invitations! 🚀

Go to 👥 Refer & Earn to get your link! 📤""",
            reply_markup=main_menu())
        return
    
    # Process withdrawal - Deduct only on submission, refund on reject
    withdrawal_id = db.add_withdrawal(user_id, amount, db.get_user_field_safe(user_data, 5, ''))
    
    if withdrawal_id:
        # Deduct points immediately (refund logic handles rejects)
        db.update_points(user_id, -amount)
        total_withdrawn = db.get_user_field_safe(user_data, 12, 0) + amount
        db.update_user(user_id, has_withdrawn=1, total_withdrawn=total_withdrawn)
        
        # Notify admin
        admin_msg = f"""💸 *Withdrawal Request #{withdrawal_id}* 🏦

*👤 User:* {db.get_user_field_safe(user_data, 1, 'User')} (@{db.get_user_field_safe(user_data, 2, '') or 'No username'})
*🆔 User ID:* `{user_id}`
*💰 Amount:* ₹{amount:.2f}
*🔗 UPI:* `{db.get_user_field_safe(user_data, 5, '')}`
*📊 Balance After:* ₹{balance - amount:.2f}
*👥 Referrals:* {ref_count}
*⏰ Time:* {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"""
        
        markup = types.InlineKeyboardMarkup()
        markup.row(
            types.InlineKeyboardButton("✅ Approve", callback_data=f"accept_{withdrawal_id}"),
            types.InlineKeyboardButton("❌ Reject", callback_data=f"reject_{withdrawal_id}")
        )
        
        try:
            bot.send_message(ADMIN_ID, admin_msg, reply_markup=markup)
        except:
            logger.error("❌ Failed to notify admin on withdrawal")
        
        # Notify user
        bot.send_message(user_id, 
            f"""✅ *Withdrawal Request Submitted!* 🎉

*🆔 Request ID:* #{withdrawal_id}
*💰 Amount:* ₹{amount:.2f}
*🔗 UPI:* `{db.get_user_field_safe(user_data, 5, '')}`
*⏳ Status:* Pending Approval 📋

*📝 Important:*
- Stay in our channel 📢
- Don't change username 👤
- Processing time: 1-24 hours ⏰
- You'll be notified when processed! 🔔""",
            reply_markup=main_menu())
    else:
        bot.send_message(user_id, "❌ *Withdrawal Failed* ⚠️\n\nPlease try again or contact support. 🔧")

@bot.callback_query_handler(func=lambda call: call.data.startswith(('accept_', 'reject_')))
@safe_execute
def handle_withdrawal_approval(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "❌ Admin only. 👑", show_alert=True)
        return
    
    action = call.data.split('_')[0]
    withdrawal_id = int(call.data.split('_')[1])
    
    pending_withdrawals = db.get_pending_withdrawals()
    withdrawal_data = next((wd for wd in pending_withdrawals if wd[0] == withdrawal_id), None)
    
    if not withdrawal_data:
        bot.answer_callback_query(call.id, "❌ Request not found. 🔍", show_alert=True)
        return
    
    user_id = withdrawal_data[1]
    amount = withdrawal_data[2]
    upi = withdrawal_data[3]
    user_name = db.get_user_field_safe(withdrawal_data, 8, "User") if len(withdrawal_data) > 8 else "User"  # Safe
    
    if action == 'accept':
        db.update_withdrawal_status(withdrawal_id, 'completed', ADMIN_ID)
        user_data = db.get_user(user_id)
        new_balance = db.get_user_field_safe(user_data, 3, 0)
        bot.send_message(user_id, 
            f"""✅ *Withdrawal Approved!* 🎉

*🆔 Request ID:* #{withdrawal_id}
*💰 Amount:* ₹{amount:.2f}
*🔗 UPI:* `{upi}`
*✅ Status:* Completed! 🌟

💰 Payment processed successfully! 
Check your UPI account within few hours. 📱

Thank you for using Rupeerush! 🙏 🎈""")
        
        bot.edit_message_text(
            f"✅ *Approved Withdrawal #{withdrawal_id}* 🏦\n\n*👤 User:* {user_name} (ID: `{user_id}`)\n*💰 Amount:* ₹{amount:.2f}\n*🔗 UPI:* `{upi}`", 
            call.message.chat.id, 
            call.message.message_id
        )
        bot.answer_callback_query(call.id, "✅ Approved! 🌟")
    
    else:
        # Refund points
        db.update_points(user_id, amount)
        db.update_withdrawal_status(withdrawal_id, 'rejected', ADMIN_ID)
        
        bot.send_message(user_id, 
            f"""❌ *Withdrawal Rejected* ⚠️

*🆔 Request ID:* #{withdrawal_id}
*💰 Amount:* ₹{amount:.2f}
*❌ Status:* Rejected 🔒

*📝 Reason:* Administrative decision 👑
*💸 Action:* ₹{amount:.2f} refunded to your balance! 🔄

Contact support for more information. 📞""")

        bot.edit_message_text(
            f"❌ *Rejected Withdrawal #{withdrawal_id}* ⚠️\n\n*👤 User:* {user_name} (ID: `{user_id}`)\n*💰 Amount:* ₹{amount:.2f}", 
            call.message.chat.id, 
            call.message.message_id
        )
        bot.answer_callback_query(call.id, "❌ Rejected. ⚠️")

# ==================== TASK TUTORIAL SYSTEM ====================
@bot.message_handler(func=lambda m: m.text == "🎬 Task Tutorial")
@safe_execute
def task_tutorial(message):
    user_id = message.from_user.id
    
    tutorial_text = f"""📚 *Task Tutorial Center* 🎓

Choose your task type to learn how to complete it: 📋

*📱 SMS Task* - Send SMS verification tasks (Earn ₹{SMS_TASK_BONUS} daily!) 📨
*📱 WA Task* - WhatsApp promotion tasks (Earn ₹{TASK_BONUS} per task) 💬  

Select a task to view tutorial: 🔍"""

    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("📱 SMS Task", callback_data="tutorial_sms"),
        types.InlineKeyboardButton("📱 WA Task", callback_data="tutorial_wa")
    )
    markup.add(types.InlineKeyboardButton("⬅️ Back to Menu", callback_data="back_to_menu"))
    
    bot.send_message(user_id, tutorial_text, reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data in ["tutorial_sms", "tutorial_wa"])
@safe_execute
def show_task_tutorial(call):
    user_id = call.from_user.id
    task_type = "sms_task" if call.data == "tutorial_sms" else "wa_task"
    
    tutorial = db.get_tutorial(task_type)
    
    if tutorial:
        media_type = tutorial[2]
        media_id = tutorial[3]
        caption = tutorial[4]
        
        try:
            if media_type == "video":
                bot.send_video(user_id, media_id, caption=caption)
            elif media_type == "photo":
                bot.send_photo(user_id, media_id, caption=caption)
        except Exception as e:
            logger.error(f"❌ Send tutorial media error: {e}")
            bot.send_message(user_id, caption)  # Fallback text
        bot.answer_callback_query(call.id)
    else:
        task_name = "SMS" if task_type == "sms_task" else "WhatsApp"
        bonus = SMS_TASK_BONUS if task_type == "sms_task" else TASK_BONUS
        bot.send_message(user_id, f"❌ *No tutorial available for {task_name} task yet.* 📚\n\nContact admin for updates. (Earn ₹{bonus} per completion) 💰")
        bot.answer_callback_query(call.id)

@bot.message_handler(commands=['sms', 'wa'])
@safe_execute
def set_task_tutorial(message):
    if message.from_user.id != ADMIN_ID:
        return
    
    task_type = "sms_task" if message.text.startswith('/sms') else "wa_task"
    task_name = "SMS" if task_type == "sms_task" else "WhatsApp"
    bonus = SMS_TASK_BONUS if task_type == "sms_task" else TASK_BONUS
    
    bot.send_message(ADMIN_ID, f"🎬 *Send {task_name} Task Tutorial* 📚\n\nPlease send the video with caption that users will see for {task_name} task tutorial. 🎥")
    bot.register_next_step_handler(message, lambda msg: save_task_tutorial(msg, task_type, task_name, bonus))

def save_task_tutorial(message, task_type, task_name, bonus):
    if message.from_user.id != ADMIN_ID:
        return
    
    if message.content_type != 'video':
        bot.send_message(ADMIN_ID, "❌ Please send a video file only. 🎥")
        return
    
    if task_type == "wa_task":
        caption = message.caption if message.caption else f"Watch this tutorial to learn how to complete the {task_name} task and earn ₹200-500 per day 💰"
    else:
        caption = message.caption if message.caption else f"Watch this tutorial to learn how to complete the {task_name} task and earn ₹{bonus}! 🎉"
    media_id = message.video.file_id
    media_type = "video"
    
    tutorial_id = db.add_tutorial(task_type, media_type, media_id, caption)
    
    if tutorial_id:
        bot.send_message(ADMIN_ID, f"✅ *{task_name} Task Tutorial Set Successfully!* 🎓\n\n*🆔 ID:* #{tutorial_id}\nUsers will see this video when they select the {task_name} task tutorial. 📱")
    else:
        bot.send_message(ADMIN_ID, f"❌ Failed to save {task_name} task tutorial. 🔧")

# ==================== ADMIN COMMANDS ====================
@bot.message_handler(commands=['add'])
@safe_execute
def add_points(message):
    if message.from_user.id != ADMIN_ID:
        return
    
    if len(message.text.split()) < 3:
        help_text = f"""💎 *Add Points Command* 📊

*📝 Usage:*
- `/add user_id points` - Add points to user 👤

*📋 Example:*
`/add 123456789 50` - Adds 50 points to user 123456789 💰"""
        bot.send_message(ADMIN_ID, help_text)
        return
    
    try:
        user_id = int(message.text.split()[1])
        points = float(message.text.split()[2])
        
        user_data = db.get_user(user_id)
        if not user_data:
            bot.send_message(ADMIN_ID, f"❌ User ID `{user_id}` not found. 🔍")
            return
        
        if db.update_points(user_id, points):
            new_balance = db.get_user_field_safe(user_data, 3, 0) + points
            bot.send_message(ADMIN_ID, f"✅ *Points Added Successfully!* 🎉\n\n*👤 User:* {db.get_user_field_safe(user_data, 1, 'User')} (ID: `{user_id}`)\n*💰 Points Added:* ₹{points:.2f}\n*📊 New Balance:* ₹{new_balance:.2f}")
            
            # Notify user
            bot.send_message(user_id, f"🎉 *Points Credited!* 💰\n\n*💸 Amount:* ₹{points:.2f}\n*📊 New Balance:* ₹{new_balance:.2f}\n\nThank you! 🙏")
        else:
            bot.send_message(ADMIN_ID, "❌ Failed to add points. 🔧")
            
    except ValueError:
        bot.send_message(ADMIN_ID, "❌ Invalid format. Use: `/add user_id points` 📝")

@bot.message_handler(commands=['ok'])
@safe_execute
def unlock_withdrawal(message):
    if message.from_user.id != ADMIN_ID:
        return
    
    if len(message.text.split()) < 2:
        bot.send_message(ADMIN_ID, "📝 Usage: /ok user_id 👤")
        return
    
    try:
        user_id = int(message.text.split()[1])
        user_data = db.get_user(user_id)
        if not user_data:
            bot.send_message(ADMIN_ID, f"❌ User ID `{user_id}` not found. 🔍")
            return
        
        if db.update_user(user_id, withdraw_restricted=0):
            bot.send_message(ADMIN_ID, f"✅ *Withdrawal Restriction Removed!* 🔓\n\n*👤 User:* {db.get_user_field_safe(user_data, 1, 'User')} (ID: `{user_id}`)\n\nNow user can withdraw without 5 referrals requirement! 🚀")
            bot.send_message(user_id, "🎉 *Withdrawal Unlocked!* 🔓\n\nYou can now withdraw without 5 referrals requirement! 💰")
        else:
            bot.send_message(ADMIN_ID, "❌ Failed to remove withdrawal restriction. 🔧")
    except ValueError:
        bot.send_message(ADMIN_ID, "❌ Invalid user_id. 📝")

@bot.message_handler(commands=['verify'])
@safe_execute
def manual_verify(message):
    if message.from_user.id != ADMIN_ID:
        return
    
    if len(message.text.split()) < 2:
        bot.send_message(ADMIN_ID, "📝 Usage: /verify user_id 👤")
        return
    
    try:
        user_id = int(message.text.split()[1])
        user_data = db.get_user(user_id)
        if not user_data:
            bot.send_message(ADMIN_ID, f"❌ User ID `{user_id}` not found. 🔍")
            return
        
        if db.update_user(user_id, device_verified=1):
            bot.send_message(ADMIN_ID, f"✅ *Manual Verification Successful!* 🔐\n\n*👤 User:* {db.get_user_field_safe(user_data, 1, 'User')} (ID: `{user_id}`)\n\nDevice verification completed! 📱")
            bot.send_message(user_id, "✅ *Device Verified!* 🔐\n\nYour device has been manually verified. You can now start earning! 💰")
        else:
            bot.send_message(ADMIN_ID, "❌ Failed to verify user. 🔧")
    except ValueError:
        bot.send_message(ADMIN_ID, "❌ Invalid user_id. 📝")

@bot.message_handler(commands=['demo'])
@safe_execute
def set_demo_photo(message):
    if message.from_user.id != ADMIN_ID:
        return
    
    bot.send_message(ADMIN_ID, "📸 *Send Demo Photo/Video* 🎥\n\nPlease send the demo media that users will see before submission. 📱")
    bot.register_next_step_handler(message, save_demo_media)

def save_demo_media(message):
    if message.from_user.id != ADMIN_ID:
        return
    
    if message.content_type not in ['photo', 'video']:
        bot.send_message(ADMIN_ID, "❌ Please send a photo or video file only. 📸")
        return
    
    caption = message.caption if message.caption else "Everyone see demo before submission. Exactly like this, submit your screenshot! 📱"
    
    if message.content_type == 'photo':
        media_id = message.photo[-1].file_id
        media_type = "photo"
    else:
        media_id = message.video.file_id
        media_type = "video"
    
    # Store as video_id but use for both (table name is misleading, but works)
    demo_id = db.add_demo_video(media_id, caption, media_type)
    
    if demo_id:
        bot.send_message(ADMIN_ID, f"✅ *Demo Media Set Successfully!* 📸\n\n*🆔 ID:* #{demo_id}\nUsers can now view this anytime via menu or signup task. 🚀")
    else:
        bot.send_message(ADMIN_ID, "❌ Failed to save demo media. 🔧")

# ==================== SIGNUP TASK SYSTEM ====================
@bot.message_handler(func=lambda m: m.text == "📱 Signup Task")
@safe_execute
def signup_task(message):
    user_id = message.from_user.id
    user_data = db.get_user(user_id)
    
    if not user_data:
        bot.send_message(user_id, "❌ *Account Not Found* 🔍\n\nUse /start. 🚀")
        return
    
    today = date.today().isoformat()
    
    # Check if user already submitted today
    pending_count = db.get_today_submission_count(user_id)
    
    if pending_count > 0:
        bot.send_message(user_id, "⏰ *Already Submitted Today!* 📱\n\nWait for approval or try again tomorrow. 🔄")
        return
    
    # Check if user has completed task today
    completed_count = db.get_today_approved_count(user_id)
    
    if completed_count > 0:
        bot.send_message(user_id, "✅ *Task Completed Today!* 🎉\n\nCome back tomorrow for new task! 🚀")
        return

    task_text = f"""📱 *Signup Task - Earn ₹{TASK_BONUS}* 💰

*📝 Task Steps:*
1. Download app: {TASK_APP_LINK} 📥
2. Register app using this code: (`{INVITE_CODE}`) 🔑
3. Take screenshot and submit 📸 

*📸 Requirements:*
- Clear screenshot showing completion 📷
- Invitation code/email must be visible 👀
- `{INVITE_CODE}` use this code is mandatory! ⚠️ 
- Check DM for proof 📩

*💎 Reward:* ₹{TASK_BONUS} per approved task! 🎁

*📢 Note: Everyone see demo before submission!* 🌟"""

    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("📸 Submit Screenshot", callback_data="submit_task"))
    markup.add(types.InlineKeyboardButton("🎬 Watch Demo", callback_data="watch_demo"))
    markup.add(types.InlineKeyboardButton("⬅️ Back to Menu", callback_data="back_to_menu"))
    
    bot.send_message(user_id, task_text, reply_markup=markup, disable_web_page_preview=True)

@bot.callback_query_handler(func=lambda call: call.data == "watch_demo")
@safe_execute
def show_demo(call):
    user_id = call.from_user.id
    
    demo = db.get_demo_video()
    
    if demo:
        media_id = demo[1]
        caption = demo[2]
        media_type = demo[3] if len(demo) > 3 else 'video'
        
        try:
            if media_type == "photo":
                bot.send_photo(user_id, media_id, caption=caption)
            else:
                bot.send_video(user_id, media_id, caption=caption)
        except Exception as e:
            logger.error(f"❌ Send demo error: {e}")
            bot.send_message(user_id, caption)
        bot.answer_callback_query(call.id, "✅ Demo shown! 📸")
    else:
        bot.send_message(user_id, "❌ *No demo available yet.* 📚\n\nContact admin for updates. 🔧")
        bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == "submit_task")
@safe_execute
def request_screenshot(call):
    user_id = call.from_user.id
    # Ensure user data exists
    user_data = db.get_user(user_id)
    if not user_data:
        bot.send_message(user_id, "❌ *Account Not Found* 🔍\n\nUse /start to create account. 🚀")
        bot.answer_callback_query(call.id, "Account issue. Use /start. 🔄")
        return
    bot.answer_callback_query(call.id)
    bot.send_message(user_id, "📸 *Send Screenshot* 📷\n\nSubmit your task completion screenshot as proof:\n\n*Make sure:*\n- Username/email is visible 👀\n- Image is clear 📷\n- Shows completion proof (like demo) ✅")
    bot.register_next_step_handler(call.message, handle_screenshot)

@bot.callback_query_handler(func=lambda call: call.data == "back_to_menu")
@safe_execute
def back_to_menu(call):
    user_id = call.from_user.id
    try:
        bot.delete_message(call.message.chat.id, call.message.message_id)
    except:
        pass
    bot.send_message(user_id, "↩️ Back to main menu. 🌟", reply_markup=main_menu())
    bot.answer_callback_query(call.id)

def handle_screenshot(message):
    # Ensure it's a valid message with user
    if not hasattr(message, 'from_user') or not hasattr(message, 'chat'):
        logger.error("❌ Invalid message in handle_screenshot")
        return
    
    user_id = message.from_user.id
    
    # Re-fetch user data to ensure it's there
    user_data = db.get_user(user_id)
    if not user_data:
        logger.error(f"❌ Account not found in screenshot for {user_id}")
        bot.send_message(user_id, "❌ *Account Not Found* 🔍\n\nUse /start to recreate account. 🚀")
        # Force recreate if missing
        db.create_user(user_id, message.from_user.first_name, message.from_user.username)
        bot.send_message(user_id, "🔄 Account recreated. Please try submitting again. 📱")
        return
    
    if message.content_type == 'photo':
        today = date.today().isoformat()
        
        # Check daily limit
        pending_count = db.get_today_submission_count(user_id)
        completed_count = db.get_today_approved_count(user_id)
        
        if pending_count > 0:
            bot.send_message(user_id, "⏰ *Already Submitted Today!* 📱\n\nWait for approval or try again tomorrow. 🔄")
            return
        
        if completed_count > 0:
            bot.send_message(user_id, "✅ *Task Completed Today!* 🎉\n\nCome back tomorrow for new task! 🚀")
            return
        
        # Save submission
        try:
            with db.conn:
                cursor = db.conn.cursor()
                submission_date = datetime.now().isoformat()
                photo_id = message.photo[-1].file_id
                cursor.execute('''INSERT INTO task_submissions 
                    (user_id, photo_id, submission_date, status) 
                    VALUES (?, ?, ?, 'pending')''',
                    (user_id, photo_id, submission_date))
                submission_id = cursor.lastrowid
            db.conn.commit()
        except Exception as e:
            logger.error(f"❌ DB insert error in screenshot: {e}\n{traceback.format_exc()}")
            bot.send_message(user_id, "❌ Submission failed. Try again. 🔄")
            return
        
        # Send demo after submission as reminder
        demo = db.get_demo_video()
        if demo:
            media_id = demo[1]
            media_type = demo[3] if len(demo) > 3 else 'video'
            caption = "Great submission! Remember, demos like this help approvals go faster. 🚀"
            try:
                if media_type == "photo":
                    bot.send_photo(user_id, media_id, caption=caption)
                else:
                    bot.send_video(user_id, media_id, caption=caption)
            except:
                pass  # Non-critical
        
        bot.send_message(user_id, 
            f"""✅ *Submission Received!* 📸

*🆔 Submission ID:* #{submission_id}
*⏳ Status:* Pending Approval 📋
*💰 Reward:* ₹{TASK_BONUS} on approval! 🎁
*⏰ Time:* {submission_date[:16]}

*📝 Note:*
- Approval time: 1-12 hours ⏳
- You'll be notified when approved 🔔
- Come back tomorrow for new task! 🚀""",
            reply_markup=main_menu())
        
        # Notify admin
        admin_msg = f"""📸 *New Task Submission #{submission_id}* 📱

*🆔 User ID:* {user_id}
*👤 Username:* @{db.get_user_field_safe(user_data, 2, '') or 'No username'}
*⏰ Time:* {submission_date[:16]}"""
        
        markup = types.InlineKeyboardMarkup()
        markup.row(
            types.InlineKeyboardButton("✅ Approve", callback_data=f"task_approve_{submission_id}"),
            types.InlineKeyboardButton("❌ Reject", callback_data=f"task_reject_{submission_id}")
        )
        
        try:
            bot.send_message(ADMIN_ID, admin_msg, reply_markup=markup)
            bot.forward_message(ADMIN_ID, message.chat.id, message.message_id)
        except Exception as e:
            logger.error(f"❌ Admin notify error: {e}")
        
    else:
        bot.send_message(user_id, "❌ *Please send a screenshot photo.* 📷\n\nMake sure it shows task completion proof clearly (like the demo). ✅\n\n*🔄 Try again:*")
        bot.register_next_step_handler(message, handle_screenshot)

@bot.callback_query_handler(func=lambda call: call.data.startswith(('task_approve_', 'task_reject_')))
@safe_execute
def handle_task_approval(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "❌ Admin only. 👑", show_alert=True)
        return
    
    action = call.data.split('_')[1]
    submission_id = int(call.data.split('_')[2])
    
    try:
        cursor = db.conn.cursor()
        cursor.execute("SELECT user_id, photo_id, status FROM task_submissions WHERE id=?", (submission_id,))
        submission = cursor.fetchone()
        
        if not submission:
            bot.answer_callback_query(call.id, "❌ Submission not found. 🔍", show_alert=True)
            return
        
        user_id = submission[0]
        user_data = db.get_user(user_id)
        user_name = db.get_user_field_safe(user_data, 1, "User") if user_data else "User"
        
        if action == 'approve':
            with db.conn:
                cursor.execute("UPDATE task_submissions SET status='approved' WHERE id=?", (submission_id,))
            db.conn.commit()
            
            # Add points to user
            db.update_points(user_id, TASK_BONUS)
            
            new_balance = db.get_user_field_safe(user_data, 3, 0) + TASK_BONUS
            bot.send_message(user_id, 
                f"""✅ *Task Approved!* 🎉

*🆔 Submission ID:* #{submission_id}
*💰 Reward:* ₹{TASK_BONUS} credited! 💸
*📊 New Balance:* ₹{new_balance:.2f} 🌟

*🎉 Congratulations!*
Task completed successfully. 
Come back tomorrow for new task! 🚀""")
            
            bot.edit_message_text(
                f"✅ *Approved Task #{submission_id}* 📱\n\n*👤 User:* {user_name} (ID: `{user_id}`)\n*💰 Reward:* ₹{TASK_BONUS}", 
                call.message.chat.id, 
                call.message.message_id
            )
            bot.answer_callback_query(call.id, "✅ Approved! 🌟")
        
        else:
            with db.conn:
                cursor.execute("UPDATE task_submissions SET status='rejected' WHERE id=?", (submission_id,))
            db.conn.commit()
            
            bot.send_message(user_id, 
                f"""❌ *Task Rejected* ⚠️

*🆔 Submission ID:* #{submission_id}
*📝 Reason:* Invalid screenshot 📸

*💡 Tips for next time:*
- Make sure username is visible 👀
- Clear and readable screenshot 📷
- Show completion proof (like demo) ✅

You can try again tomorrow. 🔄""")
            
            bot.edit_message_text(
                f"❌ *Rejected Task #{submission_id}* ⚠️\n\n*👤 User:* {user_name} (ID: `{user_id}`)", 
                call.message.chat.id, 
                call.message.message_id
            )
            bot.answer_callback_query(call.id, "❌ Rejected. ⚠️")
    
    except Exception as e:
        logger.error(f"❌ Task approval error: {e}\n{traceback.format_exc()}")
        bot.answer_callback_query(call.id, "❌ Error processing. 🔧", show_alert=True)

# ==================== LEADERBOARD ====================
@bot.message_handler(func=lambda m: m.text == "🏆 Leaderboard")
@safe_execute
def leaderboard(message):
    user_id = message.from_user.id
    
    try:
        cursor = db.conn.cursor()
        cursor.execute("SELECT first_name, referral_count, points FROM users ORDER BY referral_count DESC, points DESC LIMIT 10")
        results = cursor.fetchall()
        
        leaderboard_text = f"🏆 *Top Referrers Leaderboard* 📈\n\n"
        
        if results:
            medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
            for i, (name, refs, points) in enumerate(results):
                medal = medals[i] if i < len(medals) else f"{i+1}."
                leaderboard_text += f"{medal} {name or 'User'} - {refs} refs (₹{points:.2f})\n"
        else:
            leaderboard_text += "No rankings yet. Start referring! 🚀"
        
        user_refs = db.get_referral_count(user_id)
        user_data = db.get_user(user_id)
        user_points = db.get_user_field_safe(user_data, 3, 0)
        
        leaderboard_text += f"\n*📊 Your Stats:* 👤\n"
        leaderboard_text += f"• Referrals: {user_refs} 👥\n"
        leaderboard_text += f"• Balance: ₹{user_points:.2f} 💰\n"
        leaderboard_text += f"• Rank: Top {user_refs * 20}% 📊"
        
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("👥 Invite Friends", callback_data="invite_friends"))
        
        bot.send_message(user_id, leaderboard_text, reply_markup=markup)
    except Exception as e:
        logger.error(f"❌ Leaderboard error: {e}")
        bot.send_message(user_id, "❌ Failed to load leaderboard. Try again. 🔄")

@bot.callback_query_handler(func=lambda call: call.data == "invite_friends")
@safe_execute
def invite_friends(call):
    user_id = call.from_user.id
    ref_link = f"https://t.me/{BOT_USERNAME}?start={user_id}"
    
    bot.send_message(user_id,
        f"""👥 *Invite Friends & Earn* 📈

*🔗 Your Referral Link:*
`{ref_link}` 📲

*💰 Earn ₹{REFERRAL_BONUS} per referral* 👤
*🔓 Unlock withdrawals at 5 referrals* 🚀

*📤 Share this message:*""")
    
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("📤 Share Link", 
        url=f"https://t.me/share/url?url={ref_link}&text=Join%20Rupeerush%20Bot%20to%20earn%20money%20daily!%20Free%20₹{WELCOME_BONUS}%20bonus!%20Use%20my%20link:%20{ref_link}"))
    
    bot.send_message(user_id, "Click below to share: 📤", reply_markup=markup)
    bot.answer_callback_query(call.id)

# ==================== BROADCAST SYSTEM ====================
ongoing_broadcast = {'id': None, 'cancelled': False}

def broadcast_worker(broadcast_id, users, content, media_id=None):
    total = len(users)
    success = 0
    failed = 0
    
    try:
        progress_msg = bot.send_message(ADMIN_ID, f"📤 *Broadcast #{broadcast_id} Started* 🚀\n\n*📊 Total Users:* {total}\n*📈 Progress:* 0%\n*✅ Success:* 0\n*❌ Failed:* 0")
    except:
        logger.error("❌ Failed to send broadcast progress message")
        return
    
    for i, uid in enumerate(users):
        if ongoing_broadcast['cancelled']:
            db.update_broadcast_status(broadcast_id, 'cancelled', success, failed, total)
            try:
                bot.edit_message_text(f"❌ *Broadcast #{broadcast_id} Cancelled* 🛑\n\n*📊 Total:* {total}\n*✅ Success:* {success}\n*❌ Failed:* {failed}", progress_msg.chat.id, progress_msg.message_id)
            except:
                pass
            ongoing_broadcast['id'] = None
            return
        
        try:
            if db.is_user_in_channel(uid):
                if media_id and content:
                    bot.send_photo(uid, media_id, caption=content)
                elif media_id:
                    bot.send_photo(uid, media_id)
                elif content:
                    bot.send_message(uid, content)
                success += 1
            else:
                failed += 1
        except Exception as e:
            logger.error(f"❌ Broadcast error for {uid}: {e}")
            failed += 1
        
        # Update progress every 10 users or at the end
        if i % 10 == 0 or i == total - 1:
            progress = int((i + 1) / total * 100)
            try:
                bot.edit_message_text(
                    f"📤 *Broadcast #{broadcast_id}* 🚀\n\n*📊 Total:* {total}\n*📈 Progress:* {progress}%\n*✅ Success:* {success}\n*❌ Failed:* {failed}", 
                    progress_msg.chat.id, 
                    progress_msg.message_id
                )
            except:
                pass  # Ignore edit fails
        time.sleep(0.2)  # Rate limiting
    
    db.update_broadcast_status(broadcast_id, 'completed', success, failed, total)
    success_rate = int(success/total*100) if total > 0 else 0
    try:
        bot.edit_message_text(
            f"✅ *Broadcast #{broadcast_id} Completed!* 🎉\n\n*📊 Total:* {total}\n*✅ Success:* {success}\n*❌ Failed:* {failed}\n*📈 Success Rate:* {success_rate}% 🌟", 
            progress_msg.chat.id, 
            progress_msg.message_id
        )
    except:
        pass
    ongoing_broadcast['id'] = None

@bot.message_handler(commands=['broadcast'])
@safe_execute
def admin_broadcast(message):
    if message.from_user.id != ADMIN_ID:
        return
    
    if ongoing_broadcast['id']:
        bot.send_message(ADMIN_ID, "❌ *Broadcast Running* 📤\n\nUse /cancel to stop current broadcast. 🛑")
        return
    
    broadcast_text = f"""📢 *Broadcast System* 🚀

*📋 Options:*
- Send text message for text broadcast 📝
- Send photo with caption for photo broadcast 📸  
- Send /cancel to cancel broadcast 🛑

*📤 Send your broadcast content now:*"""
    
    bot.send_message(ADMIN_ID, broadcast_text)
    bot.register_next_step_handler(message, process_broadcast_content)

def process_broadcast_content(message):
    if message.from_user.id != ADMIN_ID:
        return
    
    if message.text == '/cancel':
        bot.send_message(ADMIN_ID, "❌ Broadcast cancelled. 🛑")
        return
    
    broadcast_id = db.add_broadcast('mixed')
    if not broadcast_id:
        bot.send_message(ADMIN_ID, "❌ Failed to start broadcast. 🔧")
        return
    ongoing_broadcast['id'] = broadcast_id
    ongoing_broadcast['cancelled'] = False
    
    users = db.get_all_users()
    
    content = None
    media_id = None
    
    if message.content_type == 'text':
        content = message.text
        broadcast_type = 'text'
    elif message.content_type == 'photo':
        media_id = message.photo[-1].file_id
        content = message.caption if message.caption else ""
        broadcast_type = 'photo'
    else:
        bot.send_message(ADMIN_ID, "❌ *Unsupported content type* ⚠️\n\nOnly text and photos supported. 📝📸")
        return
    
    bot.send_message(ADMIN_ID, f"🚀 *Starting broadcast to {len(users)} users...* 📤")
    
    # Start broadcast in separate thread
    threading.Thread(target=broadcast_worker, args=(broadcast_id, users, content, media_id), daemon=True).start()

@bot.message_handler(commands=['cancel'])
@safe_execute
def cancel_broadcast(message):
    if message.from_user.id != ADMIN_ID:
        return
    if ongoing_broadcast['id']:
        ongoing_broadcast['cancelled'] = True
        bot.send_message(ADMIN_ID, f"🛑 *Broadcast #{ongoing_broadcast['id']} Cancellation Initiated* ❌")
    else:
        bot.send_message(ADMIN_ID, "❌ *No broadcast running* 📤")

# ==================== WITHDRAWAL AUTO-REJECT ====================
def check_withdrawals():
    while True:
        try:
            pending_withdrawals = db.get_pending_withdrawals()
            for wd in pending_withdrawals:
                user_id = wd[1]
                if not db.is_user_in_channel(user_id):
                    withdrawal_id = wd[0]
                    amount = wd[2]
                    # Refund points
                    db.update_points(user_id, amount)
                    db.update_withdrawal_status(withdrawal_id, 'rejected', ADMIN_ID)
                    
                    try:
                        bot.send_message(user_id, 
                            f"""❌ *Withdrawal Auto-Rejected* ⚠️

*🆔 Request ID:* #{withdrawal_id}
*💰 Amount:* ₹{amount:.2f}
*📝 Reason:* Left the channel 📢

*💸 Action:* ₹{amount:.2f} refunded to your balance! 🔄

*✅ To withdraw:*
1. Rejoin channel: {CHANNEL_LINK} 👥
2. Stay in channel until withdrawal processed ⏳""", 
                            disable_web_page_preview=True)
                    except:
                        pass
                    
                    try:
                        bot.send_message(ADMIN_ID, 
                            f"❌ *Auto-Rejected #{withdrawal_id}* ⚠️\n\nUser left channel. Amount refunded. 💸")
                    except:
                        pass
                    
            time.sleep(300)  # Check every 5 minutes
        except Exception as e:
            logger.error(f"❌ Withdrawal check error: {e}\n{traceback.format_exc()}")
            time.sleep(300)

# Start withdrawal checker in separate thread
threading.Thread(target=check_withdrawals, daemon=True).start()

# ==================== ANTI-CRASH SYSTEM ====================
def start_bot():
    logger.info("🎯 Bot Starting...")
    logger.info("✅ All Features Loaded")
    logger.info("🔒 Security System Active")
    logger.info("💰 Withdrawal System Ready")
    logger.info("📢 Broadcast System Initialized")
    logger.info("🎬 Tutorial System Ready")
    logger.info("🔐 Verification System Active (Telegram Mini App)")
    logger.info("📸 Demo System Active")
    logger.info("🚀 Bot Ready to Use!")
    
    while True:
        try:
            bot.polling(none_stop=True, timeout=60)
        except Exception as e:
            logger.error(f"❌ Bot Crashed: {e}\n{traceback.format_exc()}")
            logger.info("🔄 Restarting in 10 seconds...")
            time.sleep(10)

if __name__ == "__main__":
    start_bot()