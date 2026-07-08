# bot.py - ПОЛНАЯ ВЕРСИЯ

import telebot
from telebot import types
import requests
import sqlite3
import random
import string
import re
import urllib.parse
import os
import json
import logging
import time
import sys
import threading
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, List
from flask import Flask, request, jsonify

# ================== КОНФИГ ==================
BOT_TOKEN = os.environ.get("8834067575:AAH-ahthMi2jlBNM5EKmcdf7M1DanOGP_Wo", "")
OWNER_ID = int(os.environ.get("OWNER_ID", "8408746678"))
ADMIN_IDS = [int(x) for x in os.environ.get("ADMIN_IDS", "8408746678").split(",") if x]

if not BOT_TOKEN:
    logging.error("❌ BOT_TOKEN не задан!")
    sys.exit(1)

# API КЛЮЧИ
SMSC_LOGIN = os.environ.get("SMSC_LOGIN", "kirahacker333")
SMSC_PSW = os.environ.get("SMSC_PSW", "Zangar5050!")
IPGEO_API_KEY = os.environ.get("IPGEO_API_KEY", "73d99145d2e948779263360bfeb67ecc")
SHODAN_KEY = os.environ.get("SHODAN_KEY", "i7S1TEgdEoz3aNPKn6tH7aHFKwqmPrPF")
HUNTER_API_KEY = os.environ.get("HUNTER_API_KEY", "c750a854258bf1a9c264f6166ca7e34f0a3c783d")
REASON_API_KEY = os.environ.get("REASON_API_KEY", "jupit-6369a9ee7ac97336c92a4297b2")
DEPSEARCH_TOKEN = os.environ.get("DEPSEARCH_TOKEN", "")

BANNER_PATH = os.environ.get("BANNER_PATH", "banner.jpg")
DB_PATH = os.environ.get("DB_PATH", "bot_data.db")

# ================== ЛОГГИРОВАНИЕ ==================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[logging.FileHandler('bot.log'), logging.StreamHandler()]
)
logger = logging.getLogger(__name__)

# ================== БАЗА ДАННЫХ ==================
def get_db():
    try:
        conn = sqlite3.connect(DB_PATH, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn
    except sqlite3.Error as e:
        logger.error(f"Ошибка БД: {e}")
        return None

def init_db():
    conn = get_db()
    if not conn:
        return
    try:
        conn.executescript('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER UNIQUE NOT NULL,
                username TEXT,
                first_name TEXT,
                last_name TEXT,
                registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                requests_total INTEGER DEFAULT 0,
                requests_balance INTEGER DEFAULT 10,
                daily_requests INTEGER DEFAULT 0,
                last_request_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_admin INTEGER DEFAULT 0,
                is_owner INTEGER DEFAULT 0,
                is_banned INTEGER DEFAULT 0,
                referred_by INTEGER,
                referral_count INTEGER DEFAULT 0,
                referral_code TEXT UNIQUE
            );
            CREATE TABLE IF NOT EXISTS promocodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                requests_amount INTEGER NOT NULL,
                created_by INTEGER,
                used_count INTEGER DEFAULT 0,
                max_uses INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_active INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS promo_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                promo_id INTEGER,
                used_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS search_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                query TEXT,
                search_type TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_users_telegram_id ON users(telegram_id);
            CREATE INDEX IF NOT EXISTS idx_search_history_user_id ON search_history(user_id);
        ''')
        conn.commit()
        logger.info("✅ БД инициализирована")
    except sqlite3.Error as e:
        logger.error(f"Ошибка инициализации БД: {e}")
    finally:
        conn.close()

# ================== ФУНКЦИИ БД ==================
def get_or_create_user(telegram_id, username=None, first_name=None, last_name=None):
    conn = get_db()
    if not conn:
        return None
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
        user = cursor.fetchone()
        if not user:
            ref_code = ''.join(random.choices(string.ascii_letters + string.digits, k=8))
            is_owner = 1 if telegram_id == OWNER_ID else 0
            is_admin = 1 if telegram_id in ADMIN_IDS else 0
            cursor.execute('''
                INSERT INTO users (telegram_id, username, first_name, last_name, referral_code, is_owner, is_admin)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (telegram_id, username, first_name, last_name, ref_code, is_owner, is_admin))
            conn.commit()
            cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
            user = cursor.fetchone()
        else:
            if telegram_id == OWNER_ID:
                cursor.execute("UPDATE users SET is_owner = 1 WHERE telegram_id = ?", (telegram_id,))
                conn.commit()
            if telegram_id in ADMIN_IDS:
                cursor.execute("UPDATE users SET is_admin = 1 WHERE telegram_id = ?", (telegram_id,))
                conn.commit()
            if username:
                cursor.execute("UPDATE users SET username = ? WHERE telegram_id = ?", (username, telegram_id))
            if first_name:
                cursor.execute("UPDATE users SET first_name = ? WHERE telegram_id = ?", (first_name, telegram_id))
            conn.commit()
        return dict(user)
    except sqlite3.Error as e:
        logger.error(f"Ошибка get_or_create_user: {e}")
        return None
    finally:
        conn.close()

def get_user_by_telegram_id(telegram_id):
    conn = get_db()
    if not conn:
        return None
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
        user = cursor.fetchone()
        return dict(user) if user else None
    except sqlite3.Error as e:
        logger.error(f"Ошибка get_user_by_telegram_id: {e}")
        return None
    finally:
        conn.close()

def deduct_request(telegram_id):
    conn = get_db()
    if not conn:
        return False
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
        user = cursor.fetchone()
        if not user:
            return False
        user = dict(user)
        if user['is_banned']:
            return False
        
        today = datetime.now().date()
        try:
            last_date = datetime.strptime(user['last_request_date'], '%Y-%m-%d %H:%M:%S.%f').date()
        except:
            try:
                last_date = datetime.strptime(user['last_request_date'], '%Y-%m-%d %H:%M:%S').date()
            except:
                last_date = today
        
        if last_date != today:
            cursor.execute("UPDATE users SET daily_requests = 0, last_request_date = CURRENT_TIMESTAMP WHERE telegram_id = ?", (telegram_id,))
            conn.commit()
            user['daily_requests'] = 0
        
        if user['daily_requests'] >= 10:
            return False
        if user['requests_balance'] <= 0:
            return False
        
        cursor.execute('''
            UPDATE users SET requests_balance = requests_balance - 1, daily_requests = daily_requests + 1, requests_total = requests_total + 1
            WHERE telegram_id = ?
        ''', (telegram_id,))
        conn.commit()
        return True
    except sqlite3.Error as e:
        logger.error(f"Ошибка deduct_request: {e}")
        return False
    finally:
        conn.close()

def update_user_balance(telegram_id, amount):
    conn = get_db()
    if not conn:
        return False
    cursor = conn.cursor()
    try:
        cursor.execute("UPDATE users SET requests_balance = requests_balance + ? WHERE telegram_id = ?", (amount, telegram_id))
        conn.commit()
        return True
    except sqlite3.Error as e:
        logger.error(f"Ошибка update_user_balance: {e}")
        return False
    finally:
        conn.close()

def get_all_users():
    conn = get_db()
    if not conn:
        return []
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM users")
        return [dict(row) for row in cursor.fetchall()]
    except sqlite3.Error as e:
        logger.error(f"Ошибка get_all_users: {e}")
        return []
    finally:
        conn.close()

def get_user_search_history(user_id, limit=10):
    conn = get_db()
    if not conn:
        return []
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM search_history WHERE user_id = ? ORDER BY timestamp DESC LIMIT ?", (user_id, limit))
        return [dict(row) for row in cursor.fetchall()]
    except sqlite3.Error as e:
        logger.error(f"Ошибка get_user_search_history: {e}")
        return []
    finally:
        conn.close()

def save_search_history(user_id, query, search_type):
    conn = get_db()
    if not conn:
        return
    cursor = conn.cursor()
    try:
        cursor.execute("INSERT INTO search_history (user_id, query, search_type) VALUES (?, ?, ?)",
                      (user_id, query, search_type))
        conn.commit()
    except sqlite3.Error as e:
        logger.error(f"Ошибка save_search_history: {e}")
    finally:
        conn.close()

# ================== API АДАПТЕРЫ ==================
class SafeAPICall:
    @staticmethod
    def call(func, *args, max_retries=3, timeout=30, **kwargs):
        for attempt in range(max_retries):
            try:
                result = func(*args, timeout=timeout, **kwargs)
                return result
            except requests.exceptions.Timeout:
                logger.warning(f"Таймаут, попытка {attempt+1}/{max_retries}")
                if attempt == max_retries - 1:
                    return None
            except requests.exceptions.ConnectionError:
                logger.warning(f"Ошибка соединения, попытка {attempt+1}/{max_retries}")
                if attempt == max_retries - 1:
                    return None
            except Exception as e:
                logger.error(f"Ошибка API: {e}")
                return None
            time.sleep(1)
        return None

class ReasonAdapter:
    BASE_URL = "https://graph.maybebot.icu/japi/v1/search"
    TYPES = ["phone", "fio", "email", "inn", "ip", "nick", "passport", "vin", "vk"]
    
    def search(self, search_type: str, query: str) -> Dict[str, Any]:
        if not REASON_API_KEY:
            return {"error": "Reason API key not configured"}
        headers = {"access_token": REASON_API_KEY, "Content-Type": "application/json"}
        payload = {"search_type": search_type, "query": query.strip()}
        try:
            response = SafeAPICall.call(requests.post, self.BASE_URL, headers=headers, json=payload, max_retries=2, timeout=45)
            if response and response.status_code == 200:
                return response.json()
            return {"error": f"HTTP {response.status_code}" if response else "No response"}
        except Exception as e:
            return {"error": str(e)}

class IPGeoAdapter:
    BASE_URL = "https://api.ipgeo.ru/v1"
    def get_ip_info(self, ip: str) -> Dict[str, Any]:
        url = f"{self.BASE_URL}?api_key={IPGEO_API_KEY}&ip={ip}"
        try:
            response = SafeAPICall.call(requests.get, url, max_retries=2, timeout=20)
            if response and response.status_code == 200:
                return response.json()
            return {"error": f"HTTP {response.status_code}" if response else "No response"}
        except Exception as e:
            return {"error": str(e)}

class ShodanAdapter:
    BASE_URL = "https://api.shodan.io"
    def search_ip(self, ip: str) -> Dict[str, Any]:
        url = f"{self.BASE_URL}/shodan/host/{ip}?key={SHODAN_KEY}"
        try:
            response = SafeAPICall.call(requests.get, url, max_retries=2, timeout=30)
            if response and response.status_code == 200:
                return response.json()
            return {"error": f"HTTP {response.status_code}" if response else "No response"}
        except Exception as e:
            return {"error": str(e)}

class HunterAdapter:
    BASE_URL = "https://api.hunter.io/v2"
    def search_email(self, email: str) -> Dict[str, Any]:
        url = f"{self.BASE_URL}/email-verifier?api_key={HUNTER_API_KEY}&email={email}"
        try:
            response = SafeAPICall.call(requests.get, url, max_retries=2, timeout=20)
            if response and response.status_code == 200:
                return response.json()
            return {"error": f"HTTP {response.status_code}" if response else "No response"}
        except Exception as e:
            return {"error": str(e)}

class SMSCAdapter:
    BASE_URL = "https://smsc.ru/sys/balance.php"
    def check_phone(self, phone: str) -> Dict[str, Any]:
        url = f"{self.BASE_URL}?login={SMSC_LOGIN}&psw={SMSC_PSW}&phone={phone}&fmt=json"
        try:
            response = SafeAPICall.call(requests.get, url, max_retries=2, timeout=15)
            if response and response.status_code == 200:
                try:
                    return response.json()
                except:
                    return {"status": "ok", "phone": phone, "data": response.text}
            return {"error": f"HTTP {response.status_code}" if response else "No response"}
        except Exception as e:
            return {"error": str(e)}

class DepsearchAdapter:
    BASE_URL = "https://api.depsearch.sbs"
    def search(self, query: str, lang: str = "ru") -> Dict[str, Any]:
        if not DEPSEARCH_TOKEN:
            return {"error": "Depsearch token not configured"}
        encoded = urllib.parse.quote(query)
        url = f"{self.BASE_URL}/quest={encoded}&token={DEPSEARCH_TOKEN}&lang={lang}"
        try:
            response = SafeAPICall.call(requests.get, url, max_retries=2, timeout=30)
            if response and response.status_code == 200:
                data = response.json()
                data["_query_type"] = self._detect_type(query)
                return data
            return {"error": f"HTTP {response.status_code}" if response else "No response"}
        except Exception as e:
            return {"error": str(e)}
    
    def _detect_type(self, q: str) -> str:
        if re.search(r'\d{2}\.\d{2}\.\d{4}', q) and re.search(r'[А-Яа-яЁё]+\s+[А-Яа-яЁё]+', q):
            return "fio_birth_year"
        if re.search(r'[А-Яа-яЁё]+\s+[А-Яа-яЁё]+\s+\d{4}', q):
            return "fio_name_year"
        if re.search(r'[А-Яа-яЁё]+\s+[А-Яа-яЁё]+\s+(?:г\.?|город)\s*[А-Яа-яЁё\-]+', q):
            return "fio_name_city"
        if re.match(r'^[А-Яа-яЁё]+\s+[А-Яа-яЁё]+$', q):
            return "fio_simple"
        if q.startswith("nick:"):
            return "nickname"
        if q.startswith("pass:"):
            return "password"
        if q.startswith("snils"):
            return "snils"
        if q.startswith("inn"):
            return "inn"
        if q.startswith("ip:"):
            return "ip"
        if q.startswith("tt:"):
            return "tiktok"
        if q.startswith(("vkid", "vk.com/", "https://vk.com/")):
            return "vk"
        if q.startswith(("addr:", "адрес:", "г.")):
            return "address"
        if "@" in q:
            return "email"
        phone = re.sub(r'[\s\-\(\)\+]', '', q)
        if phone.isdigit() and len(phone) >= 10:
            return "phone"
        vin = re.sub(r'[\s\-]', '', q)
        if len(vin) == 17 and re.search(r'[A-Z0-9]', vin):
            return "vin"
        return "fio"

class Aggregator:
    def __init__(self):
        self.reason = ReasonAdapter()
        self.ipgeo = IPGeoAdapter()
        self.shodan = ShodanAdapter()
        self.hunter = HunterAdapter()
        self.smsc = SMSCAdapter()
        self.depsearch = DepsearchAdapter() if DEPSEARCH_TOKEN else None
    
    def search_all(self, query: str, search_type: str = None) -> Dict[str, Any]:
        result = {"query": query, "search_type": search_type or "auto", "timestamp": datetime.now().isoformat()}
        detected = search_type or self._detect_type(query)
        
        if self.depsearch:
            result["depsearch"] = self.depsearch.search(query)
        if detected in ReasonAdapter.TYPES:
            r_type = "nick" if detected == "nickname" else detected
            result["reason"] = self.reason.search(r_type, query)
        else:
            result["reason"] = self.reason.search("fio", query)
        if detected == "ip" or re.match(r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$', query):
            result["ipgeo"] = self.ipgeo.get_ip_info(query)
            result["shodan"] = self.shodan.search_ip(query)
        if detected == "email" and "@" in query:
            result["hunter"] = self.hunter.search_email(query)
        if detected == "phone":
            phone = re.sub(r'[\s\-\(\)\+]', '', query)
            result["smsc"] = self.smsc.check_phone(phone)
        return result
    
    def _detect_type(self, query: str) -> str:
        if re.match(r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$', query):
            return "ip"
        if "@" in query:
            return "email"
        phone = re.sub(r'[\s\-\(\)\+]', '', query)
        if phone.isdigit() and len(phone) >= 10:
            return "phone"
        vin = re.sub(r'[\s\-]', '', query)
        if len(vin) == 17 and re.search(r'[A-Z0-9]', vin):
            return "vin"
        if query.startswith("vk.com/") or query.startswith("id"):
            return "vk"
        return "fio"

# ================== ФОРМАТИРОВАНИЕ ==================
def convert_date_format(date_str: str) -> str:
    if not date_str:
        return date_str
    s = str(date_str).strip()
    if re.match(r'^\d{2}\.\d{2}\.\d{4}$', s):
        return s
    if re.match(r'^\d{4}-\d{2}-\d{2}$', s):
        p = s.split('-')
        return f"{p[2]}.{p[1]}.{p[0]}"
    if re.match(r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}', s):
        p = s.split(' ')[0].split('-')
        return f"{p[2]}.{p[1]}.{p[0]}"
    if re.match(r'^\d{4}$', s):
        return s
    return s

def create_dossier(results: list) -> str:
    dossier = {
        "📞 Телефоны": set(), "📧 Email": set(), "👤 ФИО": set(),
        "🎂 Дата рождения": set(), "📍 Адрес": set(), "🆔 СНИЛС": set(),
        "🔢 ИНН": set(), "📄 Паспорт": set(), "🚗 Номер машины": set(),
        "🚗 VIN": set(), "📍 Место рождения": set(), "👤 Никнейм": set()
    }
    keys_map = {
        "📞 Телефоны": ["phone", "phone_number", "Телефон", "phones"],
        "📧 Email": ["email", "Email", "mail", "emails"],
        "👤 ФИО": ["fio", "name", "full_name", "ФИО", "names"],
        "🎂 Дата рождения": ["birth_date", "dob", "date_of_birth", "birthday", "Дата рождения"],
        "📍 Адрес": ["address", "Адрес", "addresses"],
        "🆔 СНИЛС": ["snils", "СНИЛС"],
        "🔢 ИНН": ["inn", "ИНН"],
        "📄 Паспорт": ["passport", "passport_number", "Паспорт"],
        "🚗 Номер машины": ["car_number", "plate", "Номер машины"],
        "🚗 VIN": ["vin", "VIN"],
        "📍 Место рождения": ["birth_place", "place_of_birth", "Место рождения"],
        "👤 Никнейм": ["nickname", "nick", "username", "login"]
    }
    for item in results:
        for category, keys in keys_map.items():
            for key in keys:
                if key in item and item[key] and str(item[key]).strip():
                    val = str(item[key]).strip()
                    if category == "👤 ФИО":
                        words = val.split()
                        if len(words) > 3:
                            val = " ".join(words[:3])
                    if category == "🎂 Дата рождения":
                        val = convert_date_format(val)
                    dossier[category].add(val)
                    break
    lines = ["📋 **ДОСЬЕ**", "═" * 30, ""]
    has_data = False
    for category, values in dossier.items():
        if values:
            sorted_values = sorted(list(values))[:3]
            if len(sorted_values) == 1:
                lines.append(f"{category}: {sorted_values[0]}")
            else:
                lines.append(f"{category}:")
                for i, val in enumerate(sorted_values, 1):
                    lines.append(f"  {i}. {val}")
                if len(values) > 3:
                    lines.append(f"  ... и еще {len(values) - 3}")
            lines.append("")
            has_data = True
    if not has_data:
        lines.append("ℹ️ Нет данных для отображения")
    return "\n".join(lines)

def format_result_item(item: dict, index: int) -> str:
    lines = [f"🔹 #{index}", "═" * 30]
    fields = {
        "👤 ФИО": ["fio", "name", "full_name", "ФИО"],
        "🎂 Дата рождения": ["birth_date", "dob", "date_of_birth", "birthday", "Дата рождения"],
        "📍 Место рождения": ["birth_place", "place_of_birth", "Место рождения"],
        "📞 Телефон": ["phone", "phone_number", "Телефон"],
        "📧 Email": ["email", "Email", "mail"],
        "📄 Паспорт": ["passport", "passport_number", "Паспорт"],
        "📍 Адрес": ["address", "Адрес"],
        "🚗 Номер машины": ["car_number", "plate", "Номер машины"],
        "🚗 VIN": ["vin", "VIN"],
        "🔢 ИНН": ["inn", "ИНН"],
        "🆔 СНИЛС": ["snils", "СНИЛС"],
        "🏫 Источник": ["source", "Источник"]
    }
    found = False
    for label, keys in fields.items():
        for key in keys:
            if key in item and item[key] and str(item[key]).strip():
                val = str(item[key]).strip()
                if label == "🎂 Дата рождения":
                    val = convert_date_format(val)
                if label == "👤 ФИО":
                    words = val.split()
                    if len(words) > 3:
                        val = " ".join(words[:3])
                if len(val) > 200:
                    val = val[:200] + "..."
                lines.append(f"{label}: {val}")
                found = True
                break
    if not found:
        lines.append("ℹ️ Нет данных")
    return "\n".join(lines)

# ================== КЕШ ==================
search_cache = {}
CACHE_TTL = 600

def clean_cache():
    current_time = time.time()
    to_delete = [key for key, data in search_cache.items() if current_time - data.get("timestamp", 0) > CACHE_TTL]
    for key in to_delete:
        del search_cache[key]

# ================== КЛАВИАТУРЫ ==================
def main_keyboard(is_admin=False):
    markup = types.ReplyKeyboardMarkup(row_width=2, resize_keyboard=True)
    buttons = [
        types.KeyboardButton("🔍 Поиск"),
        types.KeyboardButton("👤 Профиль"),
        types.KeyboardButton("💰 Прайс"),
        types.KeyboardButton("🎁 Рефералы"),
        types.KeyboardButton("🎟 Промокод")
    ]
    if is_admin:
        buttons.append(types.KeyboardButton("⚙️ Админ панель"))
    markup.add(*buttons)
    return markup

def search_keyboard():
    markup = types.ReplyKeyboardMarkup(row_width=2, resize_keyboard=True)
    buttons = [
        types.KeyboardButton("📱 Телефон"), types.KeyboardButton("👤 ФИО"),
        types.KeyboardButton("👤 ФИО + Дата"), types.KeyboardButton("👤 ФИО + Город"),
        types.KeyboardButton("👤 Фамилия Имя"), types.KeyboardButton("👤 Фамилия Имя + Город"),
        types.KeyboardButton("✉️ Email"), types.KeyboardButton("🔢 ИНН"),
        types.KeyboardButton("🌐 IP"), types.KeyboardButton("👤 Никнейм"),
        types.KeyboardButton("🆔 Паспорт"), types.KeyboardButton("🚗 VIN"),
        types.KeyboardButton("🔗 VK"), types.KeyboardButton("🔍 Поиск (авто)"),
        types.KeyboardButton("🔙 Назад в меню")
    ]
    markup.add(*buttons)
    return markup

def admin_keyboard():
    markup = types.ReplyKeyboardMarkup(row_width=2, resize_keyboard=True)
    buttons = [
        types.KeyboardButton("📥 Выдать запросы"), types.KeyboardButton("📤 Забрать запросы"),
        types.KeyboardButton("👑 Выдать админа"), types.KeyboardButton("🎟 Создать промокод"),
        types.KeyboardButton("🚫 Забанить"), types.KeyboardButton("📢 Рассылка"),
        types.KeyboardButton("📋 Все пользователи"), types.KeyboardButton("🔍 Запросы пользователя"),
        types.KeyboardButton("👤 Профиль пользователя"), types.KeyboardButton("📊 Статистика"),
        types.KeyboardButton("🔙 Назад в меню")
    ]
    markup.add(*buttons)
    return markup

def back_keyboard():
    markup = types.ReplyKeyboardMarkup(row_width=1, resize_keyboard=True)
    markup.add(types.KeyboardButton("🔙 Назад в меню"))
    return markup

# ================== БОТ ==================
bot = telebot.TeleBot(BOT_TOKEN)

# ================== ХЕНДЛЕРЫ ==================

@bot.message_handler(commands=['start'])
def start(message):
    try:
        user = message.from_user
        db_user = get_or_create_user(user.id, user.username, user.first_name, user.last_name)
        if not db_user:
            message.reply_text("❌ Ошибка создания пользователя")
            return
        if db_user.get('is_banned'):
            message.reply_text("🚫 Вы забанены")
            return
        if message.text and "ref_" in message.text:
            ref_code = message.text.split("ref_")[1]
            conn = get_db()
            if conn:
                cursor = conn.cursor()
                referrer = cursor.execute("SELECT * FROM users WHERE referral_code = ?", (ref_code,)).fetchone()
                if referrer and referrer['telegram_id'] != user.id:
                    if not db_user.get('referred_by'):
                        cursor.execute("UPDATE users SET referred_by = ?, requests_balance = requests_balance + 1 WHERE telegram_id = ?",
                                      (referrer['telegram_id'], user.id))
                        cursor.execute("UPDATE users SET referral_count = referral_count + 1, requests_balance = requests_balance + 1 WHERE telegram_id = ?",
                                      (referrer['telegram_id'],))
                        conn.commit()
                        message.reply_text("✅ +1 запрос вам и рефереру!")
                conn.close()
        if os.path.exists(BANNER_PATH):
            with open(BANNER_PATH, 'rb') as f:
                markup = types.ReplyKeyboardMarkup(row_width=1, resize_keyboard=True)
                markup.add(types.KeyboardButton("📋 Меню"))
                bot.send_photo(message.chat.id, f, caption="👋 Добро пожаловать!\nНажми '📋 Меню'", reply_markup=markup)
        else:
            markup = types.ReplyKeyboardMarkup(row_width=1, resize_keyboard=True)
            markup.add(types.KeyboardButton("📋 Меню"))
            bot.send_message(message.chat.id, "👋 Добро пожаловать!\nНажми '📋 Меню'", reply_markup=markup)
    except Exception as e:
        logger.error(f"Ошибка в start: {e}")
        message.reply_text("❌ Произошла ошибка. Попробуйте позже.")

@bot.message_handler(func=lambda message: message.text == "📋 Меню")
def menu(message):
    try:
        user = get_user_by_telegram_id(message.from_user.id)
        if not user:
            message.reply_text("❌ Ошибка")
            return
        conn = get_db()
        if conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (message.from_user.id,))
            db_user = cursor.fetchone()
            if db_user:
                try:
                    last_date = datetime.strptime(db_user['last_request_date'], '%Y-%m-%d %H:%M:%S.%f').date()
                except:
                    try:
                        last_date = datetime.strptime(db_user['last_request_date'], '%Y-%m-%d %H:%M:%S').date()
                    except:
                        last_date = datetime.now().date()
                if last_date != datetime.now().date():
                    cursor.execute("UPDATE users SET requests_balance = 10, daily_requests = 0, last_request_date = CURRENT_TIMESTAMP WHERE telegram_id = ?",
                                  (message.from_user.id,))
                    conn.commit()
                    user = get_user_by_telegram_id(message.from_user.id)
            conn.close()
        is_admin = user.get('is_admin', 0) or user.get('is_owner', 0)
        bot.send_message(message.chat.id,
            f"📋 Главное меню\n\n👤 {user.get('first_name', 'Пользователь')}\n📊 Запросов: {user.get('requests_balance', 0)}\n📈 Всего: {user.get('requests_total', 0)}",
            reply_markup=main_keyboard(is_admin))
    except Exception as e:
        logger.error(f"Ошибка в menu: {e}")
        message.reply_text("❌ Ошибка")

@bot.message_handler(func=lambda message: message.text == "🔍 Поиск")
def search(message):
    try:
        user = get_user_by_telegram_id(message.from_user.id)
        if not user or user.get('is_banned'):
            message.reply_text("❌ Доступ запрещен.")
            return
        bot.send_message(message.chat.id, "🔍 Выбери тип поиска:", reply_markup=search_keyboard())
    except Exception as e:
        logger.error(f"Ошибка в search: {e}")
        message.reply_text("❌ Ошибка")

@bot.message_handler(func=lambda message: message.text in ["📱 Телефон", "👤 ФИО", "👤 ФИО + Дата", "👤 ФИО + Город", "👤 Фамилия Имя", "👤 Фамилия Имя + Город", "✉️ Email", "🔢 ИНН", "🌐 IP", "👤 Никнейм", "🆔 Паспорт", "🚗 VIN", "🔗 VK", "🔍 Поиск (авто)"])
def search_type(message):
    try:
        if message.text == "🔙 Назад в меню":
            menu(message)
            return
        types_map = {
            "📱 Телефон": "phone", "👤 ФИО": "fio",
            "👤 ФИО + Дата": "fio", "👤 ФИО + Город": "fio",
            "👤 Фамилия Имя": "fio", "👤 Фамилия Имя + Город": "fio",
            "✉️ Email": "email", "🔢 ИНН": "inn",
            "🌐 IP": "ip", "👤 Никнейм": "nick",
            "🆔 Паспорт": "passport", "🚗 VIN": "vin",
            "🔗 VK": "vk", "🔍 Поиск (авто)": "auto"
        }
        msg = bot.send_message(message.chat.id, "Введи запрос:", reply_markup=back_keyboard())
        bot.register_next_step_handler(msg, search_query, types_map[message.text])
    except Exception as e:
        logger.error(f"Ошибка в search_type: {e}")
        message.reply_text("❌ Ошибка")

def search_query(message, search_type):
    try:
        if message.text == "🔙 Назад в меню":
            menu(message)
            return
        user = get_user_by_telegram_id(message.from_user.id)
        if not user or user.get('is_banned'):
            message.reply_text("❌ Доступ запрещен.")
            return
        if not deduct_request(message.from_user.id):
            message.reply_text("❌ Нет запросов или дневной лимит (10/день).")
            return
        query = message.text.strip()
        if not query:
            message.reply_text("❌ Введи запрос.")
            return
        save_search_history(message.from_user.id, query, search_type)
        bot.send_message(message.chat.id, "⏳ Поиск...")
        try:
            agg = Aggregator()
            result = agg.search_all(query, search_type)
            results = []
            if "reason" in result and "results" in result["reason"]:
                results = result["reason"]["results"]
            elif "reason" in result and "result" in result["reason"]:
                results = result["reason"]["result"]
            if not results:
                bot.send_message(message.chat.id, "❌ Ничего не найдено")
                return
            
            # Сортировка по полноте
            def count_info(item):
                count = 0
                for key in ["fio", "phone", "email", "address", "passport", "inn", "snils", "car_number", "vin"]:
                    if key in item and item[key]:
                        count += 1
                return count
            results.sort(key=count_info, reverse=True)
            
            cache_key = f"results_{message.chat.id}_{int(time.time())}"
            search_cache[cache_key] = {"results": results, "query": query, "timestamp": time.time()}
            clean_cache()
            
            # Досье
            dossier_text = create_dossier(results)
            dossier_text = f"📋 **ДОСЬЕ**\n\n" + dossier_text
            if len(dossier_text) > 4000:
                dossier_text = dossier_text[:4000] + "\n\n...(обрезано)"
            
            keyboard = types.InlineKeyboardMarkup(row_width=2)
            keyboard.add(
                types.InlineKeyboardButton("🔍 Показать все результаты", callback_data=f"show_results_{cache_key}"),
                types.InlineKeyboardButton("📥 Скачать JSON", callback_data=f"download_{cache_key}")
            )
            bot.send_message(message.chat.id, dossier_text, reply_markup=keyboard, parse_mode="Markdown")
            
            # Первый результат отдельно
            if len(results) > 0:
                item = results[0]
                text = f"🔍 Результаты поиска (1/{len(results)})\n\n"
                text += format_result_item(item, 1)
                keyboard2 = types.InlineKeyboardMarkup(row_width=3)
                buttons = [
                    types.InlineKeyboardButton("⬅️", callback_data="empty"),
                    types.InlineKeyboardButton(f"1/{len(results)}", callback_data="empty"),
                    types.InlineKeyboardButton("➡️", callback_data=f"page_next_1_{cache_key}")
                ]
                keyboard2.add(*buttons)
                keyboard2.add(types.InlineKeyboardButton("📋 Показать досье", callback_data=f"dossier_{cache_key}"))
                keyboard2.add(types.InlineKeyboardButton("📥 Скачать JSON", callback_data=f"download_{cache_key}"))
                sent_msg = bot.send_message(message.chat.id, text, reply_markup=keyboard2, parse_mode="HTML")
                search_cache[f"msg_{message.chat.id}_{sent_msg.message_id}"] = cache_key
            
            # Обновляем баланс
            user = get_user_by_telegram_id(message.from_user.id)
            if user:
                bot.send_message(message.chat.id, f"📊 Осталось запросов: {user.get('requests_balance', 0)}", reply_markup=back_keyboard())
        except Exception as e:
            logger.error(f"Ошибка поиска: {e}")
            bot.send_message(message.chat.id, f"❌ Ошибка: {str(e)}")
    except Exception as e:
        logger.error(f"Ошибка в search_query: {e}")
        message.reply_text("❌ Ошибка")

# ================== CALLBACK ХЕНДЛЕРЫ ==================
@bot.callback_query_handler(func=lambda call: call.data.startswith("page_"))
def handle_pagination(call):
    try:
        parts = call.data.split("_")
        if len(parts) < 4:
            bot.answer_callback_query(call.id, "❌ Ошибка")
            return
        direction = parts[1]
        page = int(parts[2])
        cache_key = parts[3]
        cached_data = search_cache.get(cache_key)
        if not cached_data:
            bot.answer_callback_query(call.id, "❌ Результаты не найдены")
            return
        results = cached_data.get("results", [])
        total = len(results)
        if direction == "prev":
            page -= 1
        elif direction == "next":
            page += 1
        if page < 0 or page >= total:
            bot.answer_callback_query(call.id, "❌ Нет больше результатов")
            return
        item = results[page]
        text = f"🔍 Результаты поиска ({page + 1}/{total})\n\n"
        text += format_result_item(item, page + 1)
        keyboard = types.InlineKeyboardMarkup(row_width=3)
        buttons = []
        if page > 0:
            buttons.append(types.InlineKeyboardButton("⬅️", callback_data=f"page_prev_{page-1}_{cache_key}"))
        else:
            buttons.append(types.InlineKeyboardButton("⬅️", callback_data="empty"))
        buttons.append(types.InlineKeyboardButton(f"{page+1}/{total}", callback_data="empty"))
        if page < total - 1:
            buttons.append(types.InlineKeyboardButton("➡️", callback_data=f"page_next_{page+1}_{cache_key}"))
        else:
            buttons.append(types.InlineKeyboardButton("➡️", callback_data="empty"))
        keyboard.add(*buttons)
        keyboard.add(types.InlineKeyboardButton("📋 Показать досье", callback_data=f"dossier_{cache_key}"))
        keyboard.add(types.InlineKeyboardButton("📥 Скачать JSON", callback_data=f"download_{cache_key}"))
        bot.edit_message_text(text, chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=keyboard, parse_mode="HTML")
        bot.answer_callback_query(call.id)
    except Exception as e:
        logger.error(f"Ошибка пагинации: {e}")
        bot.answer_callback_query(call.id, f"❌ Ошибка")

@bot.callback_query_handler(func=lambda call: call.data.startswith("dossier_"))
def show_dossier(call):
    try:
        cache_key = call.data.replace("dossier_", "")
        cached_data = search_cache.get(cache_key)
        if not cached_data:
            bot.answer_callback_query(call.id, "❌ Результаты не найдены")
            return
        results = cached_data.get("results", [])
        if not results:
            bot.answer_callback_query(call.id, "❌ Нет результатов")
            return
        dossier_text = create_dossier(results)
        dossier_text = f"📋 **ДОСЬЕ**\n\n" + dossier_text
        if len(dossier_text) > 4000:
            dossier_text = dossier_text[:4000] + "\n\n...(обрезано)"
        keyboard = types.InlineKeyboardMarkup(row_width=1)
        keyboard.add(types.InlineKeyboardButton("🔙 Назад к результатам", callback_data=f"back_{cache_key}"))
        bot.edit_message_text(dossier_text, chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=keyboard, parse_mode="Markdown")
        bot.answer_callback_query(call.id)
    except Exception as e:
        logger.error(f"Ошибка досье: {e}")
        bot.answer_callback_query(call.id, f"❌ Ошибка")

@bot.callback_query_handler(func=lambda call: call.data.startswith("back_"))
def back_to_results(call):
    try:
        cache_key = call.data.replace("back_", "")
        cached_data = search_cache.get(cache_key)
        if not cached_data:
            bot.answer_callback_query(call.id, "❌ Результаты не найдены")
            return
        results = cached_data.get("results", [])
        if not results:
            bot.answer_callback_query(call.id, "❌ Нет результатов")
            return
        total = len(results)
        item = results[0]
        text = f"🔍 Результаты поиска (1/{total})\n\n"
        text += format_result_item(item, 1)
        keyboard = types.InlineKeyboardMarkup(row_width=3)
        buttons = [
            types.InlineKeyboardButton("⬅️", callback_data="empty"),
            types.InlineKeyboardButton(f"1/{total}", callback_data="empty"),
            types.InlineKeyboardButton("➡️", callback_data=f"page_next_1_{cache_key}") if total > 1 else types.InlineKeyboardButton("➡️", callback_data="empty")
        ]
        keyboard.add(*buttons)
        keyboard.add(types.InlineKeyboardButton("📋 Показать досье", callback_data=f"dossier_{cache_key}"))
        keyboard.add(types.InlineKeyboardButton("📥 Скачать JSON", callback_data=f"download_{cache_key}"))
        bot.edit_message_text(text, chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=keyboard, parse_mode="HTML")
        bot.answer_callback_query(call.id)
    except Exception as e:
        logger.error(f"Ошибка back: {e}")
        bot.answer_callback_query(call.id, f"❌ Ошибка")

@bot.callback_query_handler(func=lambda call: call.data.startswith("download_"))
def download_results(call):
    try:
        cache_key = call.data.replace("download_", "")
        cached_data = search_cache.get(cache_key)
        if not cached_data:
            bot.answer_callback_query(call.id, "❌ Результаты не найдены")
            return
        results = cached_data.get("results", [])
        query = cached_data.get("query", "unknown")
        if not results:
            bot.answer_callback_query(call.id, "❌ Нет результатов")
            return
        import io
        file_content = json.dumps({"query": query, "total": len(results), "results": results}, ensure_ascii=False, indent=2)
        file_bytes = io.BytesIO(file_content.encode('utf-8'))
        file_bytes.name = f"search_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        bot.send_document(call.message.chat.id, file_bytes, caption=f"📥 Результаты поиска: {query}\nВсего: {len(results)} записей")
        bot.answer_callback_query(call.id, "✅ Файл отправлен!")
    except Exception as e:
        logger.error(f"Ошибка скачивания: {e}")
        bot.answer_callback_query(call.id, f"❌ Ошибка")

@bot.callback_query_handler(func=lambda call: call.data == "empty")
def empty_callback(call):
    bot.answer_callback_query(call.id)

# ================== ОСТАЛЬНЫЕ ХЕНДЛЕРЫ ==================
@bot.message_handler(func=lambda message: message.text == "👤 Профиль")
def profile(message):
    try:
        user = get_user_by_telegram_id(message.from_user.id)
        if not user:
            message.reply_text("❌ Ошибка")
            return
        role = "👑 Владелец" if user.get('is_owner') else "⚙️ Админ" if user.get('is_admin') else "👤 Пользователь"
        message.reply_text(
            f"📊 Профиль\n🆔 ID: {user.get('telegram_id')}\n👤 Имя: {user.get('first_name', 'N/A')}\n👑 Статус: {role}\n📊 Запросов всего: {user.get('requests_total', 0)}\n📈 Осталось: {user.get('requests_balance', 0)}\n🎁 Рефералов: {user.get('referral_count', 0)}")
    except Exception as e:
        logger.error(f"Ошибка в profile: {e}")
        message.reply_text("❌ Ошибка")

@bot.message_handler(func=lambda message: message.text == "🎁 Рефералы")
def referrals(message):
    try:
        user = get_user_by_telegram_id(message.from_user.id)
        if not user:
            return
        bot_username = bot.get_me().username
        message.reply_text(f"🎁 Рефералы\nТвоих: {user.get('referral_count', 0)}\nСсылка: t.me/{bot_username}?start=ref_{user.get('referral_code', '')}")
    except Exception as e:
        logger.error(f"Ошибка в referrals: {e}")
        message.reply_text("❌ Ошибка")

@bot.message_handler(func=lambda message: message.text == "🎟 Промокод")
def promo(message):
    msg = bot.send_message(message.chat.id, "🎟 Введите промокод:", reply_markup=back_keyboard())
    bot.register_next_step_handler(msg, promo_process)

def promo_process(message):
    try:
        if message.text == "🔙 Назад в меню":
            menu(message)
            return
        code = message.text.strip().upper()
        conn = get_db()
        if not conn:
            message.reply_text("❌ Ошибка БД")
            return
        cursor = conn.cursor()
        promo = cursor.execute("SELECT * FROM promocodes WHERE code = ? AND is_active = 1", (code,)).fetchone()
        if not promo:
            message.reply_text("❌ Промокод не найден")
            conn.close()
            return
        used = cursor.execute("SELECT * FROM promo_usage WHERE user_id = ? AND promo_id = ?", (message.from_user.id, promo['id'])).fetchone()
        if used:
            message.reply_text("❌ Уже использован")
            conn.close()
            return
        if promo['used_count'] >= promo['max_uses']:
            message.reply_text("❌ Исчерпан")
            conn.close()
            return
        cursor.execute("INSERT INTO promo_usage (user_id, promo_id) VALUES (?, ?)", (message.from_user.id, promo['id']))
        cursor.execute("UPDATE users SET requests_balance = requests_balance + ? WHERE telegram_id = ?", (promo['requests_amount'], message.from_user.id))
        cursor.execute("UPDATE promocodes SET used_count = used_count + 1 WHERE id = ?", (promo['id'],))
        conn.commit()
        conn.close()
        message.reply_text(f"✅ +{promo['requests_amount']} запросов")
    except Exception as e:
        logger.error(f"Ошибка в promo_process: {e}")
        message.reply_text("❌ Ошибка")

@bot.message_handler(func=lambda message: message.text == "💰 Прайс")
def prices(message):
    message.reply_text("💎 Цены:\n20 → 15★\n50 → 30★\n65 → 40★\n80 → 50★\n120 → 85★\n250 → 150★\n∞ → 350★\n📌 Для покупки: @kira_hacker333")

@bot.message_handler(func=lambda message: message.text == "⚙️ Админ панель")
def admin_panel(message):
    try:
        user = get_user_by_telegram_id(message.from_user.id)
        if not (user and (user.get('is_admin') or user.get('is_owner'))):
            message.reply_text("❌ Нет прав")
            return
        message.reply_text("⚙️ Админ панель:", reply_markup=admin_keyboard())
    except Exception as e:
        logger.error(f"Ошибка в admin_panel: {e}")
        message.reply_text("❌ Ошибка")

# ================== АДМИН ХЕНДЛЕРЫ ==================
@bot.message_handler(func=lambda message: message.text == "📥 Выдать запросы")
def admin_give(message):
    try:
        user = get_user_by_telegram_id(message.from_user.id)
        if not (user and (user.get('is_admin') or user.get('is_owner'))):
            return
        msg = bot.send_message(message.chat.id, "📥 Введите ID пользователя:", reply_markup=back_keyboard())
        bot.register_next_step_handler(msg, admin_user_id, "give")
    except Exception as e:
        logger.error(f"Ошибка в admin_give: {e}")
        message.reply_text("❌ Ошибка")

@bot.message_handler(func=lambda message: message.text == "📤 Забрать запросы")
def admin_take(message):
    try:
        user = get_user_by_telegram_id(message.from_user.id)
        if not (user and (user.get('is_admin') or user.get('is_owner'))):
            return
        msg = bot.send_message(message.chat.id, "📤 Введите ID пользователя:", reply_markup=back_keyboard())
        bot.register_next_step_handler(msg, admin_user_id, "take")
    except Exception as e:
        logger.error(f"Ошибка в admin_take: {e}")
        message.reply_text("❌ Ошибка")

def admin_user_id(message, action):
    try:
        if message.text == "🔙 Назад в меню":
            menu(message)
            return
        user_id = int(message.text)
        target = get_user_by_telegram_id(user_id)
        if not target:
            message.reply_text("❌ Не найден")
            return
        msg = bot.send_message(message.chat.id, "Введите количество:")
        bot.register_next_step_handler(msg, admin_amount, user_id, action)
    except ValueError:
        message.reply_text("❌ Введите ID")
    except Exception as e:
        logger.error(f"Ошибка в admin_user_id: {e}")
        message.reply_text("❌ Ошибка")

def admin_amount(message, target_id, action):
    try:
        if message.text == "🔙 Назад в меню":
            menu(message)
            return
        amount = int(message.text)
        if amount <= 0:
            message.reply_text("❌ >0")
            return
        conn = get_db()
        if not conn:
            message.reply_text("❌ Ошибка БД")
            return
        cursor = conn.cursor()
        if action == "give":
            cursor.execute("UPDATE users SET requests_balance = requests_balance + ? WHERE telegram_id = ?", (amount, target_id))
            conn.commit()
            message.reply_text(f"✅ +{amount} запросов пользователю {target_id}")
        else:
            cursor.execute("SELECT requests_balance FROM users WHERE telegram_id = ?", (target_id,))
            balance = cursor.fetchone()
            if balance and balance['requests_balance'] >= amount:
                cursor.execute("UPDATE users SET requests_balance = requests_balance - ? WHERE telegram_id = ?", (amount, target_id))
                conn.commit()
                message.reply_text(f"✅ -{amount} запросов у {target_id}")
            else:
                message.reply_text(f"❌ Недостаточно запросов")
        conn.close()
    except ValueError:
        message.reply_text("❌ Введите число")
    except Exception as e:
        logger.error(f"Ошибка в admin_amount: {e}")
        message.reply_text("❌ Ошибка")

@bot.message_handler(func=lambda message: message.text == "👑 Выдать админа")
def admin_give_admin(message):
    try:
        user = get_user_by_telegram_id(message.from_user.id)
        if not (user and user.get('is_owner')):
            message.reply_text("❌ Только владелец")
            return
        msg = bot.send_message(message.chat.id, "👑 Введите ID:", reply_markup=back_keyboard())
        bot.register_next_step_handler(msg, admin_give_admin_process)
    except Exception as e:
        logger.error(f"Ошибка в admin_give_admin: {e}")
        message.reply_text("❌ Ошибка")

def admin_give_admin_process(message):
    try:
        if message.text == "🔙 Назад в меню":
            menu(message)
            return
        user_id = int(message.text)
        conn = get_db()
        if not conn:
            message.reply_text("❌ Ошибка БД")
            return
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET is_admin = 1 WHERE telegram_id = ?", (user_id,))
        conn.commit()
        conn.close()
        message.reply_text(f"✅ Админ выдан {user_id}")
    except ValueError:
        message.reply_text("❌ Введите ID")
    except Exception as e:
        logger.error(f"Ошибка в admin_give_admin_process: {e}")
        message.reply_text("❌ Ошибка")

@bot.message_handler(func=lambda message: message.text == "🎟 Создать промокод")
def admin_create_promo(message):
    try:
        user = get_user_by_telegram_id(message.from_user.id)
        if not (user and (user.get('is_admin') or user.get('is_owner'))):
            return
        msg = bot.send_message(message.chat.id, "🎟 Введите название:", reply_markup=back_keyboard())
        bot.register_next_step_handler(msg, admin_promo_code)
    except Exception as e:
        logger.error(f"Ошибка в admin_create_promo: {e}")
        message.reply_text("❌ Ошибка")

def admin_promo_code(message):
    try:
        if message.text == "🔙 Назад в меню":
            menu(message)
            return
        promo_code = message.text.strip().upper()
        if not promo_code or len(promo_code) > 20:
            message.reply_text("❌ 1-20 символов")
            return
        msg = bot.send_message(message.chat.id, "🎟 Введите количество запросов:")
        bot.register_next_step_handler(msg, admin_promo_amount, promo_code)
    except Exception as e:
        logger.error(f"Ошибка в admin_promo_code: {e}")
        message.reply_text("❌ Ошибка")

def admin_promo_amount(message, promo_code):
    try:
        if message.text == "🔙 Назад в меню":
            menu(message)
            return
        amount = int(message.text)
        if amount <= 0:
            message.reply_text("❌ >0")
            return
        conn = get_db()
        if not conn:
            message.reply_text("❌ Ошибка БД")
            return
        cursor = conn.cursor()
        cursor.execute("INSERT INTO promocodes (code, requests_amount, created_by) VALUES (?, ?, ?)",
                      (promo_code, amount, message.from_user.id))
        conn.commit()
        conn.close()
        keyboard = types.InlineKeyboardMarkup(row_width=1)
        keyboard.add(types.InlineKeyboardButton("📋 Копировать", callback_data=f"copy_promo_{promo_code}"))
        message.reply_text(f"✅ Промокод {promo_code} на {amount} запросов", reply_markup=keyboard)
    except ValueError:
        message.reply_text("❌ Введите число")
    except Exception as e:
        logger.error(f"Ошибка в admin_promo_amount: {e}")
        message.reply_text("❌ Ошибка")

@bot.callback_query_handler(func=lambda call: call.data.startswith("copy_promo_"))
def copy_promo(call):
    try:
        promo_code = call.data.replace("copy_promo_", "")
        bot.answer_callback_query(call.id, f"✅ Промокод: {promo_code}")
        bot.send_message(call.message.chat.id, f"📋 Промокод:\n`{promo_code}`", parse_mode="Markdown")
    except Exception as e:
        logger.error(f"Ошибка в copy_promo: {e}")
        bot.answer_callback_query(call.id, "❌ Ошибка")

@bot.message_handler(func=lambda message: message.text == "🚫 Забанить")
def admin_ban(message):
    try:
        user = get_user_by_telegram_id(message.from_user.id)
        if not (user and (user.get('is_admin') or user.get('is_owner'))):
            return
        msg = bot.send_message(message.chat.id, "🚫 Введите ID:", reply_markup=back_keyboard())
        bot.register_next_step_handler(msg, admin_ban_process)
    except Exception as e:
        logger.error(f"Ошибка в admin_ban: {e}")
        message.reply_text("❌ Ошибка")

def admin_ban_process(message):
    try:
        if message.text == "🔙 Назад в меню":
            menu(message)
            return
        user_id = int(message.text)
        conn = get_db()
        if not conn:
            message.reply_text("❌ Ошибка БД")
            return
        cursor = conn.cursor()
        target = cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (user_id,)).fetchone()
        if not target:
            message.reply_text("❌ Не найден")
            conn.close()
            return
        if target['is_owner']:
            message.reply_text("❌ Нельзя забанить владельца")
            conn.close()
            return
        new_status = 0 if target['is_banned'] else 1
        cursor.execute("UPDATE users SET is_banned = ? WHERE telegram_id = ?", (new_status, user_id))
        conn.commit()
        conn.close()
        message.reply_text(f"✅ {'Забанен' if new_status else 'Разбанен'}")
    except ValueError:
        message.reply_text("❌ Введите ID")
    except Exception as e:
        logger.error(f"Ошибка в admin_ban_process: {e}")
        message.reply_text("❌ Ошибка")

@bot.message_handler(func=lambda message: message.text == "📢 Рассылка")
def admin_mail(message):
    try:
        user = get_user_by_telegram_id(message.from_user.id)
        if not (user and (user.get('is_admin') or user.get('is_owner'))):
            return
        msg = bot.send_message(message.chat.id, "📢 Введите текст:", reply_markup=back_keyboard())
        bot.register_next_step_handler(msg, admin_mail_process)
    except Exception as e:
        logger.error(f"Ошибка в admin_mail: {e}")
        message.reply_text("❌ Ошибка")

def admin_mail_process(message):
    try:
        if message.text == "🔙 Назад в меню":
            menu(message)
            return
        text = message.text
        conn = get_db()
        if not conn:
            message.reply_text("❌ Ошибка БД")
            return
        cursor = conn.cursor()
        users = cursor.execute("SELECT telegram_id FROM users WHERE is_banned = 0").fetchall()
        conn.close()
        if not users:
            message.reply_text("❌ Нет активных пользователей")
            return
        message.reply_text(f"📢 Рассылка {len(users)} пользователям...")
        sent = 0
        for user in users:
            try:
                bot.send_message(user['telegram_id'], f"📢 Рассылка:\n\n{text}")
                sent += 1
                time.sleep(0.05)
            except:
                pass
        message.reply_text(f"✅ Отправлено: {sent}")
    except Exception as e:
        logger.error(f"Ошибка в admin_mail_process: {e}")
        message.reply_text("❌ Ошибка")

@bot.message_handler(func=lambda message: message.text == "📋 Все пользователи")
def admin_all_users(message):
    try:
        user = get_user_by_telegram_id(message.from_user.id)
        if not (user and (user.get('is_admin') or user.get('is_owner'))):
            return
        users = get_all_users()
        total = len(users)
        banned = sum(1 for u in users if u.get('is_banned'))
        admins = sum(1 for u in users if u.get('is_admin'))
        owners = sum(1 for u in users if u.get('is_owner'))
        message.reply_text(f"📊 Статистика:\n👤 Всего: {total}\n🚫 Забанено: {banned}\n⚙️ Админов: {admins}\n👑 Владельцев: {owners}\n✅ Активных: {total - banned}")
    except Exception as e:
        logger.error(f"Ошибка в admin_all_users: {e}")
        message.reply_text("❌ Ошибка")

@bot.message_handler(func=lambda message: message.text == "🔍 Запросы пользователя")
def admin_user_requests(message):
    try:
        user = get_user_by_telegram_id(message.from_user.id)
        if not (user and (user.get('is_admin') or user.get('is_owner'))):
            return
        msg = bot.send_message(message.chat.id, "🔍 Введите ID:", reply_markup=back_keyboard())
        bot.register_next_step_handler(msg, admin_user_requests_process)
    except Exception as e:
        logger.error(f"Ошибка в admin_user_requests: {e}")
        message.reply_text("❌ Ошибка")

def admin_user_requests_process(message):
    try:
        if message.text == "🔙 Назад в меню":
            menu(message)
            return
        user_id = int(message.text)
        history = get_user_search_history(user_id, 10)
        if not history:
            message.reply_text(f"📋 У пользователя {user_id} нет запросов")
            return
        response = f"📋 Последние запросы {user_id}:\n\n"
        for h in history:
            response += f"🔹 {h['query']} [{h['search_type']}] — {h['timestamp']}\n"
        message.reply_text(response[:4000])
    except ValueError:
        message.reply_text("❌ Введите ID")
    except Exception as e:
        logger.error(f"Ошибка в admin_user_requests_process: {e}")
        message.reply_text("❌ Ошибка")

@bot.message_handler(func=lambda message: message.text == "👤 Профиль пользователя")
def admin_user_profile(message):
    try:
        user = get_user_by_telegram_id(message.from_user.id)
        if not (user and (user.get('is_admin') or user.get('is_owner'))):
            return
        msg = bot.send_message(message.chat.id, "👤 Введите ID:", reply_markup=back_keyboard())
        bot.register_next_step_handler(msg, admin_user_profile_process)
    except Exception as e:
        logger.error(f"Ошибка в admin_user_profile: {e}")
        message.reply_text("❌ Ошибка")

def admin_user_profile_process(message):
    try:
        if message.text == "🔙 Назад в меню":
            menu(message)
            return
        user_id = int(message.text)
        target = get_user_by_telegram_id(user_id)
        if not target:
            message.reply_text("❌ Не найден")
            return
        role = "👑 Владелец" if target.get('is_owner') else "⚙️ Админ" if target.get('is_admin') else "👤 Пользователь"
        message.reply_text(
            f"👤 Профиль {user_id}\n🆔 ID: {target.get('telegram_id')}\n👤 Имя: {target.get('first_name', 'N/A')}\n👑 Статус: {role}\n🚫 Бан: {'Да' if target.get('is_banned') else 'Нет'}\n📊 Запросов: {target.get('requests_total', 0)}\n📈 Осталось: {target.get('requests_balance', 0)}\n🎁 Рефералов: {target.get('referral_count', 0)}\n📅 Регистрация: {target.get('registered_at', 'N/A')}")
    except ValueError:
        message.reply_text("❌ Введите ID")
    except Exception as e:
        logger.error(f"Ошибка в admin_user_profile_process: {e}")
        message.reply_text("❌ Ошибка")

@bot.message_handler(func=lambda message: message.text == "📊 Статистика")
def admin_stats(message):
    try:
        user = get_user_by_telegram_id(message.from_user.id)
        if not (user and (user.get('is_admin') or user.get('is_owner'))):
            return
        users = get_all_users()
        total_users = len(users)
        total_searches = 0
        for u in users:
            total_searches += u.get('requests_total', 0)
        top_users = sorted(users, key=lambda x: x.get('requests_total', 0), reverse=True)[:5]
        response = f"📊 Статистика:\n👤 Пользователей: {total_users}\n🔍 Всего поисков: {total_searches}\n\n🏆 Топ:\n"
        for i, u in enumerate(top_users, 1):
            name = f"@{u['username']}" if u.get('username') else f"ID:{u['telegram_id']}"
            response += f"{i}. {name} — {u.get('requests_total', 0)} запросов\n"
        message.reply_text(response[:4000])
    except Exception as e:
        logger.error(f"Ошибка в admin_stats: {e}")
        message.reply_text("❌ Ошибка")

@bot.message_handler(func=lambda message: message.text == "🔙 Назад в меню")
def back_to_menu(message):
    menu(message)

@bot.message_handler(func=lambda message: True)
def unknown(message):
    if message.text and message.text.startswith('/'):
        return
    message.reply_text("❌ Используй кнопки меню")

# ================== FLASK ==================
app = Flask(__name__)

@app.route('/')
def index():
    return {"status": "running", "bot": "WaveData", "owners": ["@UglyWaveX", "@namenc"], "time": datetime.now().isoformat()}

@app.route('/health')
def health():
    return {"status": "ok"}, 200

@app.route('/stats')
def stats():
    users = get_all_users()
    return {"total_users": len(users), "total_searches": sum(u.get('requests_total', 0) for u in users)}

# ================== ЗАПУСК ==================
def run_bot_polling():
    while True:
        try:
            logger.info("🚀 Запуск бота...")
            bot.remove_webhook()
            time.sleep(2)
            bot.infinity_polling(timeout=60, long_polling_timeout=60)
        except Exception as e:
            logger.error(f"❌ Бот упал: {e}")
            time.sleep(10)

start_time = time.time()

if __name__ == "__main__":
    logger.info("🌊 WaveData Bot Starting...")
    logger.info("👑 Владельцы: @UglyWaveX, @namenc")
    init_db()
    try:
        bot.infinity_polling(timeout=60, long_polling_timeout=60)
    except KeyboardInterrupt:
        logger.info("Бот остановлен")
    except Exception as e:
        logger.error(f"Ошибка: {e}")
else:
    init_db()
    bot_thread = threading.Thread(target=run_bot_polling, daemon=True)
    bot_thread.start()
    logger.info("✅ Бот запущен в фоновом потоке")
    port = int(os.environ.get("PORT", 5000))
    logger.info(f"🌐 Flask сервер на порту {port}")
    app.run(host="0.0.0.0", port=port, debug=False)