#!/usr/bin/env python3
"""
Telegram File Submission Bot - Complete Single File Version
Production-ready bot for legitimate file submissions
Python 3.12+ with aiogram 3.x

Features:
- User file submission with categories
- Payment settings management
- Admin panel with statistics, broadcast, user management
- Category and payment method management
- SQLite database
- FSM for conversation handling
- Comprehensive error handling and logging
"""

import asyncio
import logging
import os
import sqlite3
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

# ============================================================================
# CONFIGURATION
# ============================================================================

# Bot Configuration
BOT_TOKEN = os.getenv("BOT_TOKEN", "8935255717:AAHmQfmvdEZV6TZZPUQdCjOC3CNwDqLeHPs")
ADMIN_IDS = list(map(int, os.getenv("ADMIN_IDS", "8635151713").split(",")))

# Database Configuration
DATABASE_NAME = os.getenv("DATABASE_NAME", "bot_database.db")

# Payment Methods (can be modified by admin)
DEFAULT_PAYMENT_METHODS = ["Bkash", "Nagad", "Rocket", "Binance"]

# File Categories (can be modified by admin)
DEFAULT_CATEGORIES = [
    "General Files",
    "Documents",
    "Images",
    "Videos",
    "Compressed Files",
    "Other Files",
]

# Default Messages
DEFAULT_WELCOME_MESSAGE = (
    "🌟 <b>Welcome to File Submission Bot!</b> 🌟\n\n"
    "I'm here to help you submit your files securely and efficiently.\n\n"
    "<b>What I can do for you:</b>\n"
    "📂 Submit files to our system\n"
    "💳 Manage your payment settings\n"
    "📩 Get support when needed\n\n"
    "<b>Get started by selecting an option below!</b>"
)

DEFAULT_SUPPORT_USERNAME = "@admin_support"

# Logging Configuration
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"

# File size limit in bytes (50 MB)
MAX_FILE_SIZE = 50 * 1024 * 1024

# Configure logging
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL),
    format=LOG_FORMAT,
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("bot.log", encoding="utf-8"),
    ],
)

logger = logging.getLogger(__name__)


# ============================================================================
# FSM STATES
# ============================================================================

class SubmissionStates(StatesGroup):
    """States for file submission process"""
    waiting_for_category = State()
    waiting_for_file = State()


class PaymentStates(StatesGroup):
    """States for payment settings process"""
    waiting_for_method = State()
    waiting_for_number = State()


class AdminStates(StatesGroup):
    """States for admin operations"""
    waiting_for_broadcast_message = State()
    waiting_for_welcome_message = State()
    waiting_for_support_username = State()
    waiting_for_category_name = State()
    waiting_for_payment_method_name = State()
    waiting_for_ban_user_id = State()
    waiting_for_unban_user_id = State()


# ============================================================================
# DATABASE LAYER
# ============================================================================

class Database:
    """Database handler class for the bot"""

    def __init__(self, db_name: str = DATABASE_NAME):
        """Initialize database connection and create tables"""
        self.db_name = db_name
        self.conn = sqlite3.connect(db_name, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.cursor = self.conn.cursor()
        self.create_tables()
        self.initialize_defaults()
        logger.info(f"Database initialized: {db_name}")

    def create_tables(self):
        """Create all necessary tables if they don't exist"""
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                last_name TEXT,
                joined_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_banned INTEGER DEFAULT 0,
                payment_method TEXT,
                payment_number TEXT
            )
        """)

        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                is_enabled INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                submission_id TEXT UNIQUE NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT,
                first_name TEXT,
                last_name TEXT,
                category TEXT NOT NULL,
                file_id TEXT NOT NULL,
                file_name TEXT,
                file_size INTEGER,
                file_type TEXT,
                payment_method TEXT,
                payment_number TEXT,
                submission_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            )
        """)

        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)

        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS payment_methods (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                is_enabled INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        self.conn.commit()
        logger.info("Database tables created successfully")

    def initialize_defaults(self):
        """Initialize default settings and data"""
        default_settings = {
            "welcome_message": DEFAULT_WELCOME_MESSAGE,
            "support_username": DEFAULT_SUPPORT_USERNAME,
        }

        for key, value in default_settings.items():
            self.cursor.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (key, value),
            )

        for category in DEFAULT_CATEGORIES:
            self.cursor.execute(
                "INSERT OR IGNORE INTO categories (name, is_enabled) VALUES (?, 1)",
                (category,),
            )

        for method in DEFAULT_PAYMENT_METHODS:
            self.cursor.execute(
                "INSERT OR IGNORE INTO payment_methods (name, is_enabled) VALUES (?, 1)",
                (method,),
            )

        self.conn.commit()
        logger.info("Default settings initialized")

    # User Management Methods

    def add_user(
        self,
        user_id: int,
        username: str = None,
        first_name: str = None,
        last_name: str = None,
    ):
        """Add a new user or update existing user info"""
        try:
            self.cursor.execute(
                """INSERT INTO users (user_id, username, first_name, last_name)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET
                       username = COALESCE(?, username),
                       first_name = COALESCE(?, first_name),
                       last_name = COALESCE(?, last_name)""",
                (user_id, username, first_name, last_name,
                 username, first_name, last_name),
            )
            self.conn.commit()
            logger.info(f"User added/updated: {user_id}")
            return True
        except Exception as e:
            logger.error(f"Error adding user {user_id}: {e}")
            return False

    def get_user(self, user_id: int) -> Optional[Dict[str, Any]]:
        """Get user information"""
        try:
            self.cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
            row = self.cursor.fetchone()
            return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting user {user_id}: {e}")
            return None

    def get_all_users(self) -> List[Dict[str, Any]]:
        """Get all users"""
        try:
            self.cursor.execute("SELECT * FROM users ORDER BY joined_date DESC")
            return [dict(row) for row in self.cursor.fetchall()]
        except Exception as e:
            logger.error(f"Error getting all users: {e}")
            return []

    def get_total_users(self) -> int:
        """Get total number of users"""
        try:
            self.cursor.execute("SELECT COUNT(*) as count FROM users")
            return self.cursor.fetchone()["count"]
        except Exception as e:
            logger.error(f"Error getting total users: {e}")
            return 0

    def get_today_users(self) -> int:
        """Get number of users who joined today"""
        try:
            self.cursor.execute(
                "SELECT COUNT(*) as count FROM users WHERE DATE(joined_date) = DATE('now')"
            )
            return self.cursor.fetchone()["count"]
        except Exception as e:
            logger.error(f"Error getting today's users: {e}")
            return 0

    def ban_user(self, user_id: int) -> bool:
        """Ban a user"""
        try:
            self.cursor.execute(
                "UPDATE users SET is_banned = 1 WHERE user_id = ?", (user_id,)
            )
            self.conn.commit()
            logger.info(f"User banned: {user_id}")
            return True
        except Exception as e:
            logger.error(f"Error banning user {user_id}: {e}")
            return False

    def unban_user(self, user_id: int) -> bool:
        """Unban a user"""
        try:
            self.cursor.execute(
                "UPDATE users SET is_banned = 0 WHERE user_id = ?", (user_id,)
            )
            self.conn.commit()
            logger.info(f"User unbanned: {user_id}")
            return True
        except Exception as e:
            logger.error(f"Error unbanning user {user_id}: {e}")
            return False

    def is_user_banned(self, user_id: int) -> bool:
        """Check if user is banned"""
        try:
            self.cursor.execute(
                "SELECT is_banned FROM users WHERE user_id = ?", (user_id,)
            )
            row = self.cursor.fetchone()
            return row and row["is_banned"] == 1
        except Exception as e:
            logger.error(f"Error checking banned user {user_id}: {e}")
            return False

    # Payment Settings Methods

    def update_payment_settings(
        self, user_id: int, payment_method: str, payment_number: str
    ) -> bool:
        """Update user's payment settings"""
        try:
            self.cursor.execute(
                "UPDATE users SET payment_method = ?, payment_number = ? WHERE user_id = ?",
                (payment_method, payment_number, user_id),
            )
            self.conn.commit()
            logger.info(f"Payment settings updated for user {user_id}")
            return True
        except Exception as e:
            logger.error(f"Error updating payment settings for user {user_id}: {e}")
            return False

    def has_payment_settings(self, user_id: int) -> bool:
        """Check if user has payment settings configured"""
        user = self.get_user(user_id)
        return bool(user and user.get("payment_method") and user.get("payment_number"))

    # Category Management Methods

    def get_categories(self, only_enabled: bool = False) -> List[Dict[str, Any]]:
        """Get all categories or only enabled ones"""
        try:
            if only_enabled:
                self.cursor.execute(
                    "SELECT * FROM categories WHERE is_enabled = 1 ORDER BY name"
                )
            else:
                self.cursor.execute("SELECT * FROM categories ORDER BY name")
            return [dict(row) for row in self.cursor.fetchall()]
        except Exception as e:
            logger.error(f"Error getting categories: {e}")
            return []

    def add_category(self, name: str) -> bool:
        """Add a new category"""
        try:
            self.cursor.execute("INSERT INTO categories (name) VALUES (?)", (name,))
            self.conn.commit()
            logger.info(f"Category added: {name}")
            return True
        except Exception as e:
            logger.error(f"Error adding category {name}: {e}")
            return False

    def delete_category(self, category_id: int) -> bool:
        """Delete a category"""
        try:
            self.cursor.execute(
                "DELETE FROM categories WHERE id = ?", (category_id,)
            )
            self.conn.commit()
            logger.info(f"Category deleted: {category_id}")
            return True
        except Exception as e:
            logger.error(f"Error deleting category {category_id}: {e}")
            return False

    def enable_category(self, category_id: int) -> bool:
        """Enable a category"""
        try:
            self.cursor.execute(
                "UPDATE categories SET is_enabled = 1 WHERE id = ?", (category_id,)
            )
            self.conn.commit()
            logger.info(f"Category enabled: {category_id}")
            return True
        except Exception as e:
            logger.error(f"Error enabling category {category_id}: {e}")
            return False

    def disable_category(self, category_id: int) -> bool:
        """Disable a category"""
        try:
            self.cursor.execute(
                "UPDATE categories SET is_enabled = 0 WHERE id = ?", (category_id,)
            )
            self.conn.commit()
            logger.info(f"Category disabled: {category_id}")
            return True
        except Exception as e:
            logger.error(f"Error disabling category {category_id}: {e}")
            return False

    def is_category_enabled(self, category_name: str) -> bool:
        """Check if a category is enabled"""
        try:
            self.cursor.execute(
                "SELECT is_enabled FROM categories WHERE name = ?", (category_name,)
            )
            row = self.cursor.fetchone()
            return row and row["is_enabled"] == 1
        except Exception as e:
            logger.error(f"Error checking category {category_name}: {e}")
            return False

    # Payment Methods Management

    def get_payment_methods(self, only_enabled: bool = False) -> List[Dict[str, Any]]:
        """Get all payment methods or only enabled ones"""
        try:
            if only_enabled:
                self.cursor.execute(
                    "SELECT * FROM payment_methods WHERE is_enabled = 1 ORDER BY name"
                )
            else:
                self.cursor.execute("SELECT * FROM payment_methods ORDER BY name")
            return [dict(row) for row in self.cursor.fetchall()]
        except Exception as e:
            logger.error(f"Error getting payment methods: {e}")
            return []

    def add_payment_method(self, name: str) -> bool:
        """Add a new payment method"""
        try:
            self.cursor.execute(
                "INSERT INTO payment_methods (name) VALUES (?)", (name,)
            )
            self.conn.commit()
            logger.info(f"Payment method added: {name}")
            return True
        except Exception as e:
            logger.error(f"Error adding payment method {name}: {e}")
            return False

    def delete_payment_method(self, method_id: int) -> bool:
        """Delete a payment method"""
        try:
            self.cursor.execute(
                "DELETE FROM payment_methods WHERE id = ?", (method_id,)
            )
            self.conn.commit()
            logger.info(f"Payment method deleted: {method_id}")
            return True
        except Exception as e:
            logger.error(f"Error deleting payment method {method_id}: {e}")
            return False

    # Submission Management Methods

    def add_submission(
        self,
        submission_id: str,
        user_id: int,
        username: str,
        first_name: str,
        last_name: str,
        category: str,
        file_id: str,
        file_name: str,
        file_size: int,
        file_type: str,
        payment_method: str,
        payment_number: str,
    ) -> bool:
        """Add a new file submission"""
        try:
            self.cursor.execute(
                """INSERT INTO submissions (
                       submission_id, user_id, username, first_name, last_name,
                       category, file_id, file_name, file_size, file_type,
                       payment_method, payment_number
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    submission_id,
                    user_id,
                    username,
                    first_name,
                    last_name,
                    category,
                    file_id,
                    file_name,
                    file_size,
                    file_type,
                    payment_method,
                    payment_number,
                ),
            )
            self.conn.commit()
            logger.info(f"Submission added: {submission_id}")
            return True
        except Exception as e:
            logger.error(f"Error adding submission: {e}")
            return False

    def get_submissions(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get recent submissions"""
        try:
            self.cursor.execute(
                "SELECT * FROM submissions ORDER BY submission_time DESC LIMIT ?",
                (limit,),
            )
            return [dict(row) for row in self.cursor.fetchall()]
        except Exception as e:
            logger.error(f"Error getting submissions: {e}")
            return []

    def get_total_submissions(self) -> int:
        """Get total number of submissions"""
        try:
            self.cursor.execute("SELECT COUNT(*) as count FROM submissions")
            return self.cursor.fetchone()["count"]
        except Exception as e:
            logger.error(f"Error getting total submissions: {e}")
            return 0

    # Settings Management Methods

    def get_setting(self, key: str) -> Optional[str]:
        """Get a setting value"""
        try:
            self.cursor.execute("SELECT value FROM settings WHERE key = ?", (key,))
            row = self.cursor.fetchone()
            return row["value"] if row else None
        except Exception as e:
            logger.error(f"Error getting setting {key}: {e}")
            return None

    def update_setting(self, key: str, value: str) -> bool:
        """Update a setting value"""
        try:
            self.cursor.execute(
                """INSERT INTO settings (key, value) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value = ?""",
                (key, value, value),
            )
            self.conn.commit()
            logger.info(f"Setting updated: {key}")
            return True
        except Exception as e:
            logger.error(f"Error updating setting {key}: {e}")
            return False

    def close(self):
        """Close database connection"""
        try:
            self.conn.close()
            logger.info("Database connection closed")
        except Exception as e:
            logger.error(f"Error closing database: {e}")


# ============================================================================
# UTILITY FUNCTIONS
# ============================================================================

def generate_submission_id() -> str:
    """Generate a unique submission ID using UUID4"""
    unique_id = str(uuid.uuid4()).split("-")[0].upper()
    return f"SUB-{unique_id}"


def format_file_size(size_in_bytes: int) -> str:
    """Format file size from bytes to human readable format"""
    if size_in_bytes < 1024:
        return f"{size_in_bytes} B"
    elif size_in_bytes < 1024 * 1024:
        return f"{size_in_bytes / 1024:.2f} KB"
    elif size_in_bytes < 1024 * 1024 * 1024:
        return f"{size_in_bytes / (1024 * 1024):.2f} MB"
    else:
        return f"{size_in_bytes / (1024 * 1024 * 1024):.2f} GB"


def format_datetime(dt: datetime) -> str:
    """Format datetime object to readable string"""
    if dt is None:
        return "N/A"
    return dt.strftime("%Y-%m-%d %H:%M:%S UTC")


def sanitize_html(text: str) -> str:
    """Sanitize text for HTML parsing in Telegram messages"""
    if text is None:
        return ""
    text = str(text).replace("&", "&amp;")
    text = text.replace("<", "&lt;")
    text = text.replace(">", "&gt;")
    return text


def validate_payment_number(number: str) -> bool:
    """Validate payment number format"""
    if not number or len(number.strip()) == 0:
        return False
    clean_number = number.strip().replace(" ", "").replace("-", "")
    if not clean_number.isdigit():
        return False
    if len(clean_number) < 5 or len(clean_number) > 20:
        return False
    return True


def is_admin(user_id: int) -> bool:
    """Check if user is admin"""
    return user_id in ADMIN_IDS


# ============================================================================
# KEYBOARD LAYOUTS
# ============================================================================

def get_main_keyboard() -> ReplyKeyboardMarkup:
    """Get the main menu keyboard for users"""
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="📂 Submit File"),
                KeyboardButton(text="💳 Payment Settings"),
            ],
            [KeyboardButton(text="📩 Support")],
        ],
        resize_keyboard=True,
        input_field_placeholder="Select an option...",
    )


def get_cancel_keyboard() -> ReplyKeyboardMarkup:
    """Get keyboard with cancel button"""
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="❌ Cancel")]], resize_keyboard=True
    )


def get_payment_methods_keyboard(db: Database) -> InlineKeyboardMarkup:
    """Get keyboard with available payment methods"""
    methods = db.get_payment_methods(only_enabled=True)
    buttons = []
    for method in methods:
        buttons.append([
            InlineKeyboardButton(
                text=method["name"],
                callback_data=f"payment_method_{method['id']}",
            )
        ])
    buttons.append([
        InlineKeyboardButton(text="❌ Cancel", callback_data="cancel_payment")
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_categories_keyboard(db: Database) -> InlineKeyboardMarkup:
    """Get keyboard with available categories"""
    categories = db.get_categories(only_enabled=True)
    buttons = []
    for category in categories:
        buttons.append([
            InlineKeyboardButton(
                text=category["name"],
                callback_data=f"category_{category['id']}",
            )
        ])
    buttons.append([
        InlineKeyboardButton(text="❌ Cancel", callback_data="cancel_submission")
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_admin_main_keyboard() -> InlineKeyboardMarkup:
    """Get main admin panel keyboard"""
    buttons = [
        [InlineKeyboardButton(text="📊 Statistics", callback_data="admin_stats")],
        [InlineKeyboardButton(text="📢 Broadcast Message", callback_data="admin_broadcast")],
        [InlineKeyboardButton(text="👥 User Management", callback_data="admin_user_management")],
        [InlineKeyboardButton(text="📂 Category Management", callback_data="admin_category_management")],
        [InlineKeyboardButton(text="💳 Payment Methods", callback_data="admin_payment_management")],
        [InlineKeyboardButton(text="⚙️ Settings", callback_data="admin_settings")],
        [InlineKeyboardButton(text="📁 View Submissions", callback_data="admin_view_submissions")],
        [InlineKeyboardButton(text="❌ Close", callback_data="admin_close")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_user_management_keyboard() -> InlineKeyboardMarkup:
    """Get user management keyboard"""
    buttons = [
        [InlineKeyboardButton(text="📋 List Users", callback_data="admin_list_users")],
        [InlineKeyboardButton(text="🚫 Ban User", callback_data="admin_ban_user")],
        [InlineKeyboardButton(text="✅ Unban User", callback_data="admin_unban_user")],
        [InlineKeyboardButton(text="◀️ Back", callback_data="admin_back")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_category_management_keyboard() -> InlineKeyboardMarkup:
    """Get category management keyboard"""
    buttons = [
        [InlineKeyboardButton(text="➕ Add Category", callback_data="admin_add_category")],
        [InlineKeyboardButton(text="🗑 Delete Category", callback_data="admin_delete_category")],
        [InlineKeyboardButton(text="✅ Enable Category", callback_data="admin_enable_category")],
        [InlineKeyboardButton(text="❌ Disable Category", callback_data="admin_disable_category")],
        [InlineKeyboardButton(text="◀️ Back", callback_data="admin_back")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_payment_management_keyboard() -> InlineKeyboardMarkup:
    """Get payment management keyboard"""
    buttons = [
        [InlineKeyboardButton(text="➕ Add Method", callback_data="admin_add_payment")],
        [InlineKeyboardButton(text="🗑 Delete Method", callback_data="admin_delete_payment")],
        [InlineKeyboardButton(text="◀️ Back", callback_data="admin_back")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_settings_keyboard() -> InlineKeyboardMarkup:
    """Get settings management keyboard"""
    buttons = [
        [InlineKeyboardButton(text="💬 Change Welcome Message", callback_data="admin_change_welcome")],
        [InlineKeyboardButton(text="📞 Change Support Username", callback_data="admin_change_support")],
        [InlineKeyboardButton(text="◀️ Back", callback_data="admin_back")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_back_button() -> InlineKeyboardMarkup:
    """Get simple back button"""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="◀️ Back", callback_data="admin_back")]
        ]
    )


# ============================================================================
# USER HANDLERS
# ============================================================================

user_router = Router()


@user_router.message(CommandStart())
async def cmd_start(message: Message, db: Database):
    """Handle /start command - Shows welcome message and main menu"""
    try:
        user = message.from_user

        # Add or update user in database
        db.add_user(
            user_id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name,
        )

        # Check if user is banned
        if db.is_user_banned(user.id):
            await message.answer(
                "⛔ <b>You are banned from using this bot.</b>\n\n"
                "If you think this is a mistake, please contact support.",
                parse_mode="HTML",
            )
            return

        # Get welcome message from settings
        welcome_message = db.get_setting("welcome_message")
        if not welcome_message:
            welcome_message = (
                "🌟 <b>Welcome to File Submission Bot!</b> 🌟\n\n"
                "I'm here to help you submit your files securely and efficiently."
            )

        await message.answer(
            welcome_message,
            parse_mode="HTML",
            reply_markup=get_main_keyboard(),
        )

        logger.info(f"User {user.id} started the bot")

    except Exception as e:
        logger.error(f"Error in cmd_start: {e}", exc_info=True)
        await message.answer("❌ An error occurred. Please try again later.")


@user_router.message(F.text == "📩 Support")
async def handle_support(message: Message, db: Database):
    """Handle Support button - Shows support contact information"""
    try:
        user = message.from_user

        if db.is_user_banned(user.id):
            await message.answer("⛔ You are banned from using this bot.")
            return

        support_username = db.get_setting("support_username")
        if not support_username:
            support_username = "@admin_support"

        support_message = (
            "📩 <b>Support</b>\n\n"
            f"Need help? Contact our support team:\n"
            f"<b>Telegram:</b> {support_username}\n\n"
            "<b>We're here to help you!</b>"
        )

        await message.answer(
            support_message,
            parse_mode="HTML",
            reply_markup=get_main_keyboard(),
        )

        logger.info(f"User {user.id} requested support")

    except Exception as e:
        logger.error(f"Error in handle_support: {e}", exc_info=True)
        await message.answer("❌ An error occurred. Please try again later.")


@user_router.message(F.text == "💳 Payment Settings")
async def handle_payment_settings(message: Message, db: Database, state: FSMContext):
    """Handle Payment Settings button - Shows current payment settings and allows updating"""
    try:
        user = message.from_user

        if db.is_user_banned(user.id):
            await message.answer("⛔ You are banned from using this bot.")
            return

        user_data = db.get_user(user.id)

        if user_data and user_data.get("payment_method") and user_data.get("payment_number"):
            current_settings = (
                "💳 <b>Payment Settings</b>\n\n"
                f"<b>Current Method:</b> {user_data['payment_method']}\n"
                f"<b>Current Number:</b> {user_data['payment_number']}\n\n"
                "You can update your payment settings below."
            )
            await message.answer(current_settings, parse_mode="HTML")
        else:
            await message.answer(
                "💳 <b>Payment Settings</b>\n\n"
                "You haven't set up your payment settings yet.\n"
                "Please select a payment method to continue.",
                parse_mode="HTML",
            )

        await message.answer(
            "Select your preferred payment method:",
            reply_markup=get_payment_methods_keyboard(db),
        )

        await state.set_state(PaymentStates.waiting_for_method)

        logger.info(f"User {user.id} opened payment settings")

    except Exception as e:
        logger.error(f"Error in handle_payment_settings: {e}", exc_info=True)
        await message.answer("❌ An error occurred. Please try again later.")


@user_router.callback_query(F.data.startswith("payment_method_"))
async def process_payment_method(callback: CallbackQuery, db: Database, state: FSMContext):
    """Process payment method selection"""
    try:
        method_id = int(callback.data.split("_")[2])

        methods = db.get_payment_methods(only_enabled=True)
        selected_method = None

        for method in methods:
            if method["id"] == method_id:
                selected_method = method
                break

        if not selected_method:
            await callback.answer("❌ Invalid payment method selected.")
            return

        await state.update_data(payment_method=selected_method["name"])

        await callback.message.edit_text(
            f"💳 <b>Selected Method:</b> {selected_method['name']}\n\n"
            "Please send your payment number/ID:",
            parse_mode="HTML",
        )

        await state.set_state(PaymentStates.waiting_for_number)
        await callback.answer()

        logger.info(f"User {callback.from_user.id} selected payment method: {selected_method['name']}")

    except Exception as e:
        logger.error(f"Error in process_payment_method: {e}", exc_info=True)
        await callback.answer("❌ An error occurred. Please try again.")
        await state.clear()


@user_router.message(PaymentStates.waiting_for_number)
async def process_payment_number(message: Message, db: Database, state: FSMContext):
    """Process payment number input"""
    try:
        user = message.from_user
        payment_number = message.text.strip()

        if not validate_payment_number(payment_number):
            await message.answer(
                "❌ <b>Invalid payment number!</b>\n\n"
                "Please enter a valid number (5-20 digits).\n"
                "Try again or send /cancel to cancel.",
                parse_mode="HTML",
            )
            return

        state_data = await state.get_data()
        payment_method = state_data.get("payment_method")

        if not payment_method:
            await message.answer(
                "❌ Error: Payment method not selected. Please try again.",
                reply_markup=get_main_keyboard(),
            )
            await state.clear()
            return

        db.update_payment_settings(user.id, payment_method, payment_number)

        await message.answer(
            "✅ <b>Payment settings saved successfully!</b>\n\n"
            f"<b>Method:</b> {payment_method}\n"
            f"<b>Number:</b> {payment_number}\n\n"
            "You can now submit files.",
            parse_mode="HTML",
            reply_markup=get_main_keyboard(),
        )

        await state.clear()

        logger.info(f"User {user.id} saved payment settings: {payment_method}")

    except Exception as e:
        logger.error(f"Error in process_payment_number: {e}", exc_info=True)
        await message.answer(
            "❌ An error occurred. Please try again later.",
            reply_markup=get_main_keyboard(),
        )
        await state.clear()


@user_router.callback_query(F.data == "cancel_payment")
async def cancel_payment_settings(callback: CallbackQuery, state: FSMContext):
    """Cancel payment settings process"""
    try:
        await state.clear()
        await callback.message.edit_text(
            "❌ Payment settings update cancelled.", reply_markup=None
        )
        await callback.message.answer(
            "You can continue using the bot.", reply_markup=get_main_keyboard()
        )
        await callback.answer()

        logger.info(f"User {callback.from_user.id} cancelled payment settings")

    except Exception as e:
        logger.error(f"Error in cancel_payment_settings: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@user_router.message(F.text == "📂 Submit File")
async def handle_submit_file(message: Message, db: Database, state: FSMContext):
    """Handle Submit File button - Starts the file submission process"""
    try:
        user = message.from_user

        if db.is_user_banned(user.id):
            await message.answer("⛔ You are banned from using this bot.")
            return

        if not db.has_payment_settings(user.id):
            await message.answer(
                "⚠️ <b>Payment Settings Required!</b>\n\n"
                "You must complete your payment settings before submitting files.\n\n"
                "Please go to <b>💳 Payment Settings</b> to set up your payment method.",
                parse_mode="HTML",
                reply_markup=get_main_keyboard(),
            )
            return

        categories = db.get_categories(only_enabled=True)

        if not categories:
            await message.answer(
                "❌ No categories are currently available.\n"
                "Please try again later or contact support.",
                reply_markup=get_main_keyboard(),
            )
            return

        await message.answer(
            "📂 <b>Select a Category</b>\n\n"
            "Choose the appropriate category for your file:",
            parse_mode="HTML",
            reply_markup=get_categories_keyboard(db),
        )

        await state.set_state(SubmissionStates.waiting_for_category)

        logger.info(f"User {user.id} started file submission")

    except Exception as e:
        logger.error(f"Error in handle_submit_file: {e}", exc_info=True)
        await message.answer("❌ An error occurred. Please try again later.")


@user_router.callback_query(F.data.startswith("category_"))
async def process_category_selection(callback: CallbackQuery, db: Database, state: FSMContext):
    """Process category selection for file submission"""
    try:
        category_id = int(callback.data.split("_")[1])

        categories = db.get_categories()
        selected_category = None

        for category in categories:
            if category["id"] == category_id:
                selected_category = category
                break

        if not selected_category:
            await callback.answer("❌ Invalid category selected.")
            return

        if not selected_category["is_enabled"]:
            await callback.answer("❌ This category is currently unavailable.")
            await callback.message.edit_text(
                "This category is currently unavailable. Please select another category."
            )
            return

        await state.update_data(category=selected_category["name"])

        await callback.message.edit_text(
            f"📂 <b>Category:</b> {selected_category['name']}\n\n"
            "Please upload your file now.\n"
            "<b>Accepted formats:</b> PDF, ZIP, RAR, 7Z, CSV, XLSX, DOCX, TXT, JPG, PNG, MP4, APK, etc.\n\n"
            "<i>Send your file or send /cancel to cancel.</i>",
            parse_mode="HTML",
        )

        await state.set_state(SubmissionStates.waiting_for_file)
        await callback.answer()

        logger.info(f"User {callback.from_user.id} selected category: {selected_category['name']}")

    except Exception as e:
        logger.error(f"Error in process_category_selection: {e}", exc_info=True)
        await callback.answer("❌ An error occurred. Please try again.")
        await state.clear()


@user_router.callback_query(F.data == "cancel_submission")
async def cancel_submission(callback: CallbackQuery, state: FSMContext):
    """Cancel file submission process"""
    try:
        await state.clear()
        await callback.message.edit_text(
            "❌ File submission cancelled.", reply_markup=None
        )
        await callback.message.answer(
            "You can submit files anytime by clicking <b>📂 Submit File</b>.",
            parse_mode="HTML",
            reply_markup=get_main_keyboard(),
        )
        await callback.answer()

        logger.info(f"User {callback.from_user.id} cancelled file submission")

    except Exception as e:
        logger.error(f"Error in cancel_submission: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@user_router.message(
    SubmissionStates.waiting_for_file,
    F.content_type.in_({
        "document", "photo", "video", "audio", "voice",
        "video_note", "sticker", "animation",
    }),
)
async def process_file_upload(message: Message, db: Database, state: FSMContext, bot: Bot):
    """Process file upload from user"""
    try:
        user = message.from_user

        if db.is_user_banned(user.id):
            await message.answer("⛔ You are banned from using this bot.")
            await state.clear()
            return

        state_data = await state.get_data()
        category = state_data.get("category")

        if not category:
            await message.answer(
                "❌ Error: Category not selected. Please start again.",
                reply_markup=get_main_keyboard(),
            )
            await state.clear()
            return

        # Get file information
        file_id = None
        file_name = "Unknown"
        file_size = 0
        file_type = "document"

        if message.document:
            file_id = message.document.file_id
            file_name = message.document.file_name or "Unknown"
            file_size = message.document.file_size or 0
            file_type = message.document.mime_type or "document"
        elif message.photo:
            file_id = message.photo[-1].file_id
            file_name = f"photo_{message.photo[-1].file_unique_id}.jpg"
            file_size = message.photo[-1].file_size or 0
            file_type = "image/jpeg"
        elif message.video:
            file_id = message.video.file_id
            file_name = message.video.file_name or f"video_{message.video.file_unique_id}.mp4"
            file_size = message.video.file_size or 0
            file_type = message.video.mime_type or "video/mp4"
        elif message.audio:
            file_id = message.audio.file_id
            file_name = message.audio.file_name or f"audio_{message.audio.file_unique_id}.mp3"
            file_size = message.audio.file_size or 0
            file_type = message.audio.mime_type or "audio/mpeg"
        elif message.animation:
            file_id = message.animation.file_id
            file_name = message.animation.file_name or f"animation_{message.animation.file_unique_id}.gif"
            file_size = message.animation.file_size or 0
            file_type = message.animation.mime_type or "image/gif"
        elif message.voice:
            file_id = message.voice.file_id
            file_name = f"voice_{message.voice.file_unique_id}.ogg"
            file_size = message.voice.file_size or 0
            file_type = "audio/ogg"
        elif message.video_note:
            file_id = message.video_note.file_id
            file_name = f"video_note_{message.video_note.file_unique_id}.mp4"
            file_size = message.video_note.file_size or 0
            file_type = "video/mp4"
        elif message.sticker:
            file_id = message.sticker.file_id
            file_name = f"sticker_{message.sticker.file_unique_id}.webp"
            file_size = message.sticker.file_size or 0
            file_type = "image/webp"

        # Check file size
        if file_size > MAX_FILE_SIZE:
            await message.answer(
                f"❌ <b>File too large!</b>\n\n"
                f"Your file is {format_file_size(file_size)}.\n"
                f"Maximum allowed size is {format_file_size(MAX_FILE_SIZE)}.\n\n"
                "Please compress your file and try again.",
                parse_mode="HTML",
            )
            return

        # Get user's payment settings
        user_data = db.get_user(user.id)
        payment_method = user_data.get("payment_method", "N/A")
        payment_number = user_data.get("payment_number", "N/A")

        # Generate submission ID
        submission_id = generate_submission_id()
        submission_time = datetime.now()

        # Save submission to database
        db.add_submission(
            submission_id=submission_id,
            user_id=user.id,
            username=user.username or "N/A",
            first_name=user.first_name or "N/A",
            last_name=user.last_name or "N/A",
            category=category,
            file_id=file_id,
            file_name=file_name,
            file_size=file_size,
            file_type=file_type,
            payment_method=payment_method,
            payment_number=payment_number,
        )

        # Send confirmation to user
        await message.answer(
            "✅ <b>File submitted successfully!</b>\n\n"
            f"<b>Submission ID:</b> <code>{submission_id}</code>\n"
            f"<b>Category:</b> {category}\n"
            f"<b>File:</b> {file_name}\n"
            f"<b>Size:</b> {format_file_size(file_size)}\n"
            f"<b>Time:</b> {format_datetime(submission_time)}\n\n"
            "Your file has been forwarded to our team for review.",
            parse_mode="HTML",
            reply_markup=get_main_keyboard(),
        )

        # Forward file to all admins
        admin_notification = (
            "📥 <b>New File Submission</b>\n\n"
            f"<b>Submission ID:</b> <code>{submission_id}</code>\n"
            f"<b>From User:</b> {sanitize_html(user.first_name)} {sanitize_html(user.last_name or '')}\n"
            f"<b>Username:</b> @{sanitize_html(user.username) if user.username else 'N/A'}\n"
            f"<b>User ID:</b> <code>{user.id}</code>\n"
            f"<b>Category:</b> {category}\n"
            f"<b>File Name:</b> {sanitize_html(file_name)}\n"
            f"<b>File Size:</b> {format_file_size(file_size)}\n"
            f"<b>File Type:</b> {file_type}\n"
            f"<b>Payment Method:</b> {payment_method}\n"
            f"<b>Payment Number:</b> {payment_number}\n"
            f"<b>Submission Time:</b> {format_datetime(submission_time)}"
        )

        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(
                    chat_id=admin_id,
                    text=admin_notification,
                    parse_mode="HTML",
                )

                if message.document:
                    await bot.send_document(
                        chat_id=admin_id,
                        document=file_id,
                        caption=f"📁 File for Submission ID: {submission_id}",
                    )
                elif message.photo:
                    await bot.send_photo(
                        chat_id=admin_id,
                        photo=file_id,
                        caption=f"📁 File for Submission ID: {submission_id}",
                    )
                elif message.video:
                    await bot.send_video(
                        chat_id=admin_id,
                        video=file_id,
                        caption=f"📁 File for Submission ID: {submission_id}",
                    )
                elif message.audio:
                    await bot.send_audio(
                        chat_id=admin_id,
                        audio=file_id,
                        caption=f"📁 File for Submission ID: {submission_id}",
                    )
                elif message.animation:
                    await bot.send_animation(
                        chat_id=admin_id,
                        animation=file_id,
                        caption=f"📁 File for Submission ID: {submission_id}",
                    )
                elif message.voice:
                    await bot.send_voice(
                        chat_id=admin_id,
                        voice=file_id,
                        caption=f"📁 File for Submission ID: {submission_id}",
                    )
                elif message.video_note:
                    await bot.send_video_note(chat_id=admin_id, video_note=file_id)
                    await bot.send_message(
                        chat_id=admin_id,
                        text=f"📁 Video note for Submission ID: {submission_id}",
                    )
                elif message.sticker:
                    await bot.send_sticker(chat_id=admin_id, sticker=file_id)
                    await bot.send_message(
                        chat_id=admin_id,
                        text=f"📁 Sticker for Submission ID: {submission_id}",
                    )
            except Exception as e:
                logger.error(f"Error forwarding file to admin {admin_id}: {e}")

        await state.clear()

        logger.info(f"User {user.id} submitted file: {submission_id}")

    except Exception as e:
        logger.error(f"Error in process_file_upload: {e}", exc_info=True)
        await message.answer(
            "❌ An error occurred while processing your file.\n"
            "Please try again or contact support.",
            reply_markup=get_main_keyboard(),
        )
        await state.clear()


@user_router.message(SubmissionStates.waiting_for_file)
async def handle_invalid_file_type(message: Message, state: FSMContext):
    """Handle invalid file types during file submission"""
    if message.text and message.text.startswith("/"):
        await state.clear()
        return

    await message.answer(
        "❌ <b>Invalid file type!</b>\n\n"
        "Please send a file (document, photo, video, audio, etc.).\n"
        "Text messages are not accepted.\n\n"
        "Send /cancel to cancel the submission.",
        parse_mode="HTML",
    )


@user_router.message(F.text == "❌ Cancel")
async def handle_cancel_button(message: Message, state: FSMContext):
    """Handle cancel button press"""
    current_state = await state.get_state()
    if current_state:
        await state.clear()
        await message.answer("✅ Operation cancelled.", reply_markup=get_main_keyboard())
        logger.info(f"User {message.from_user.id} cancelled operation")
    else:
        await message.answer("No active operation to cancel.", reply_markup=get_main_keyboard())


@user_router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    """Handle /cancel command"""
    current_state = await state.get_state()
    if current_state:
        await state.clear()
        await message.answer("✅ Operation cancelled.", reply_markup=get_main_keyboard())
        logger.info(f"User {message.from_user.id} used /cancel")
    else:
        await message.answer("No active operation to cancel.", reply_markup=get_main_keyboard())


# ============================================================================
# ADMIN HANDLERS
# ============================================================================

admin_router = Router()


@admin_router.message(Command("admin"))
async def cmd_admin(message: Message, db: Database):
    """Handle /admin command - Shows admin panel"""
    try:
        user = message.from_user

        if not is_admin(user.id):
            await message.answer("⛔ You don't have permission to access admin panel.")
            logger.warning(f"Non-admin user {user.id} tried to access admin panel")
            return

        admin_message = (
            "🔐 <b>Admin Panel</b>\n\n"
            "Welcome to the admin panel. Please select an option:"
        )

        await message.answer(
            admin_message,
            parse_mode="HTML",
            reply_markup=get_admin_main_keyboard(),
        )

        logger.info(f"Admin {user.id} opened admin panel")

    except Exception as e:
        logger.error(f"Error in cmd_admin: {e}", exc_info=True)
        await message.answer("❌ An error occurred. Please try again later.")


@admin_router.callback_query(F.data == "admin_stats")
async def admin_statistics(callback: CallbackQuery, db: Database):
    """Show bot statistics"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        total_users = db.get_total_users()
        today_users = db.get_today_users()
        total_submissions = db.get_total_submissions()
        categories = db.get_categories()
        payment_methods = db.get_payment_methods()

        stats_message = (
            "📊 <b>Bot Statistics</b>\n\n"
            f"<b>Total Users:</b> {total_users}\n"
            f"<b>Today's New Users:</b> {today_users}\n"
            f"<b>Total File Submissions:</b> {total_submissions}\n"
            f"<b>Total Categories:</b> {len(categories)}\n"
            f"<b>Total Payment Methods:</b> {len(payment_methods)}\n\n"
            f"<i>Updated: {format_datetime(datetime.now())}</i>"
        )

        await callback.message.edit_text(
            stats_message,
            parse_mode="HTML",
            reply_markup=get_back_button(),
        )
        await callback.answer()

        logger.info(f"Admin {callback.from_user.id} viewed statistics")

    except Exception as e:
        logger.error(f"Error in admin_statistics: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data == "admin_broadcast")
async def admin_broadcast_start(callback: CallbackQuery, state: FSMContext):
    """Start broadcast message process"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        await callback.message.edit_text(
            "📢 <b>Broadcast Message</b>\n\n"
            "Please send the message you want to broadcast to all users.\n\n"
            "<i>You can use HTML formatting.</i>\n"
            "<i>Send /cancel to cancel.</i>",
            parse_mode="HTML",
        )

        await state.set_state(AdminStates.waiting_for_broadcast_message)
        await callback.answer()

        logger.info(f"Admin {callback.from_user.id} started broadcast")

    except Exception as e:
        logger.error(f"Error in admin_broadcast_start: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.message(AdminStates.waiting_for_broadcast_message)
async def admin_broadcast_send(message: Message, db: Database, state: FSMContext, bot: Bot):
    """Send broadcast message to all users"""
    try:
        if not is_admin(message.from_user.id):
            await message.answer("⛔ Unauthorized access.")
            await state.clear()
            return

        if message.text and message.text.startswith("/cancel"):
            await state.clear()
            await message.answer("✅ Broadcast cancelled.", reply_markup=get_admin_main_keyboard())
            return

        broadcast_text = message.text or message.caption or "Broadcast message"
        users = db.get_all_users()
        success_count = 0
        fail_count = 0

        status_msg = await message.answer("📤 Sending broadcast...")

        for user in users:
            try:
                if message.text:
                    await bot.send_message(
                        chat_id=user["user_id"],
                        text=broadcast_text,
                        parse_mode="HTML",
                    )
                elif message.photo:
                    await bot.send_photo(
                        chat_id=user["user_id"],
                        photo=message.photo[-1].file_id,
                        caption=broadcast_text,
                        parse_mode="HTML",
                    )
                elif message.video:
                    await bot.send_video(
                        chat_id=user["user_id"],
                        video=message.video.file_id,
                        caption=broadcast_text,
                        parse_mode="HTML",
                    )
                elif message.document:
                    await bot.send_document(
                        chat_id=user["user_id"],
                        document=message.document.file_id,
                        caption=broadcast_text,
                        parse_mode="HTML",
                    )
                elif message.animation:
                    await bot.send_animation(
                        chat_id=user["user_id"],
                        animation=message.animation.file_id,
                        caption=broadcast_text,
                        parse_mode="HTML",
                    )
                else:
                    await bot.send_message(
                        chat_id=user["user_id"],
                        text=broadcast_text,
                        parse_mode="HTML",
                    )
                success_count += 1
            except Exception as e:
                logger.error(f"Failed to send broadcast to user {user['user_id']}: {e}")
                fail_count += 1

        await status_msg.edit_text(
            "📊 <b>Broadcast Results</b>\n\n"
            f"✅ Successfully sent: {success_count}\n"
            f"❌ Failed: {fail_count}\n"
            f"👥 Total users: {len(users)}",
            parse_mode="HTML",
        )

        await message.answer("✅ Broadcast completed.", reply_markup=get_admin_main_keyboard())
        await state.clear()

        logger.info(f"Admin {message.from_user.id} completed broadcast: {success_count} success, {fail_count} failed")

    except Exception as e:
        logger.error(f"Error in admin_broadcast_send: {e}", exc_info=True)
        await message.answer("❌ An error occurred during broadcast.")
        await state.clear()


@admin_router.callback_query(F.data == "admin_user_management")
async def admin_user_management(callback: CallbackQuery):
    """Show user management menu"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        await callback.message.edit_text(
            "👥 <b>User Management</b>\n\nSelect an action:",
            parse_mode="HTML",
            reply_markup=get_user_management_keyboard(),
        )
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_user_management: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data == "admin_list_users")
async def admin_list_users(callback: CallbackQuery, db: Database):
    """List all users"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        users = db.get_all_users()

        if not users:
            await callback.message.edit_text(
                "👥 <b>No users found.</b>",
                parse_mode="HTML",
                reply_markup=get_back_button(),
            )
            await callback.answer()
            return

        user_list = "👥 <b>User List</b>\n\n"

        for idx, user in enumerate(users[:20], 1):
            ban_status = "🚫" if user["is_banned"] else "✅"
            username = f"@{user['username']}" if user["username"] else "No username"
            name = f"{user['first_name'] or ''} {user['last_name'] or ''}".strip()

            user_list += (
                f"{idx}. {ban_status} <b>{sanitize_html(name) if name else 'No Name'}</b>\n"
                f"   ID: <code>{user['user_id']}</code> | {username}\n"
                f"   Joined: {format_datetime(user['joined_date'])}\n\n"
            )

        if len(users) > 20:
            user_list += f"<i>... and {len(users) - 20} more users</i>"

        await callback.message.edit_text(
            user_list,
            parse_mode="HTML",
            reply_markup=get_back_button(),
        )
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_list_users: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data == "admin_ban_user")
async def admin_ban_user_start(callback: CallbackQuery, state: FSMContext):
    """Start ban user process"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        await callback.message.edit_text(
            "🚫 <b>Ban User</b>\n\n"
            "Please send the User ID of the user you want to ban.\n\n"
            "<i>Send /cancel to cancel.</i>",
            parse_mode="HTML",
        )

        await state.set_state(AdminStates.waiting_for_ban_user_id)
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_ban_user_start: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.message(AdminStates.waiting_for_ban_user_id)
async def admin_ban_user_process(message: Message, db: Database, state: FSMContext):
    """Process ban user"""
    try:
        if not is_admin(message.from_user.id):
            await message.answer("⛔ Unauthorized access.")
            await state.clear()
            return

        if message.text and message.text.startswith("/cancel"):
            await state.clear()
            await message.answer("✅ Operation cancelled.", reply_markup=get_admin_main_keyboard())
            return

        try:
            user_id = int(message.text.strip())
        except ValueError:
            await message.answer("❌ Please send a valid User ID (numbers only).")
            return

        user = db.get_user(user_id)

        if not user:
            await message.answer(
                f"❌ User with ID <code>{user_id}</code> not found.",
                parse_mode="HTML",
            )
            await state.clear()
            return

        if user["is_banned"]:
            await message.answer(
                f"⚠️ User <b>{sanitize_html(user['first_name'] or 'Unknown')}</b> "
                f"(ID: <code>{user_id}</code>) is already banned.",
                parse_mode="HTML",
                reply_markup=get_admin_main_keyboard(),
            )
            await state.clear()
            return

        db.ban_user(user_id)

        await message.answer(
            f"✅ User <b>{sanitize_html(user['first_name'] or 'Unknown')}</b> "
            f"(ID: <code>{user_id}</code>) has been banned.",
            parse_mode="HTML",
            reply_markup=get_admin_main_keyboard(),
        )

        await state.clear()

        logger.info(f"Admin {message.from_user.id} banned user {user_id}")

    except Exception as e:
        logger.error(f"Error in admin_ban_user_process: {e}", exc_info=True)
        await message.answer("❌ An error occurred.")
        await state.clear()


@admin_router.callback_query(F.data == "admin_unban_user")
async def admin_unban_user_start(callback: CallbackQuery, state: FSMContext):
    """Start unban user process"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        await callback.message.edit_text(
            "✅ <b>Unban User</b>\n\n"
            "Please send the User ID of the user you want to unban.\n\n"
            "<i>Send /cancel to cancel.</i>",
            parse_mode="HTML",
        )

        await state.set_state(AdminStates.waiting_for_unban_user_id)
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_unban_user_start: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.message(AdminStates.waiting_for_unban_user_id)
async def admin_unban_user_process(message: Message, db: Database, state: FSMContext):
    """Process unban user"""
    try:
        if not is_admin(message.from_user.id):
            await message.answer("⛔ Unauthorized access.")
            await state.clear()
            return

        if message.text and message.text.startswith("/cancel"):
            await state.clear()
            await message.answer("✅ Operation cancelled.", reply_markup=get_admin_main_keyboard())
            return

        try:
            user_id = int(message.text.strip())
        except ValueError:
            await message.answer("❌ Please send a valid User ID (numbers only).")
            return

        user = db.get_user(user_id)

        if not user:
            await message.answer(
                f"❌ User with ID <code>{user_id}</code> not found.",
                parse_mode="HTML",
            )
            await state.clear()
            return

        if not user["is_banned"]:
            await message.answer(
                f"⚠️ User <b>{sanitize_html(user['first_name'] or 'Unknown')}</b> "
                f"(ID: <code>{user_id}</code>) is not banned.",
                parse_mode="HTML",
                reply_markup=get_admin_main_keyboard(),
            )
            await state.clear()
            return

        db.unban_user(user_id)

        await message.answer(
            f"✅ User <b>{sanitize_html(user['first_name'] or 'Unknown')}</b> "
            f"(ID: <code>{user_id}</code>) has been unbanned.",
            parse_mode="HTML",
            reply_markup=get_admin_main_keyboard(),
        )

        await state.clear()

        logger.info(f"Admin {message.from_user.id} unbanned user {user_id}")

    except Exception as e:
        logger.error(f"Error in admin_unban_user_process: {e}", exc_info=True)
        await message.answer("❌ An error occurred.")
        await state.clear()


@admin_router.callback_query(F.data == "admin_category_management")
async def admin_category_management(callback: CallbackQuery):
    """Show category management menu"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        await callback.message.edit_text(
            "📂 <b>Category Management</b>\n\nSelect an action:",
            parse_mode="HTML",
            reply_markup=get_category_management_keyboard(),
        )
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_category_management: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data == "admin_add_category")
async def admin_add_category_start(callback: CallbackQuery, state: FSMContext):
    """Start add category process"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        await callback.message.edit_text(
            "➕ <b>Add Category</b>\n\n"
            "Please send the name of the new category.\n\n"
            "<i>Send /cancel to cancel.</i>",
            parse_mode="HTML",
        )

        await state.set_state(AdminStates.waiting_for_category_name)
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_add_category_start: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.message(AdminStates.waiting_for_category_name)
async def admin_add_category_process(message: Message, db: Database, state: FSMContext):
    """Process add category"""
    try:
        if not is_admin(message.from_user.id):
            await message.answer("⛔ Unauthorized access.")
            await state.clear()
            return

        if message.text and message.text.startswith("/cancel"):
            await state.clear()
            await message.answer("✅ Operation cancelled.", reply_markup=get_admin_main_keyboard())
            return

        category_name = message.text.strip()

        if not category_name:
            await message.answer("❌ Category name cannot be empty.")
            return

        if len(category_name) > 50:
            await message.answer("❌ Category name is too long (max 50 characters).")
            return

        success = db.add_category(category_name)

        if success:
            await message.answer(
                f"✅ Category <b>{sanitize_html(category_name)}</b> has been added successfully.",
                parse_mode="HTML",
                reply_markup=get_admin_main_keyboard(),
            )
        else:
            await message.answer(
                "❌ Failed to add category. It might already exist.",
                reply_markup=get_admin_main_keyboard(),
            )

        await state.clear()

        logger.info(f"Admin {message.from_user.id} added category: {category_name}")

    except Exception as e:
        logger.error(f"Error in admin_add_category_process: {e}", exc_info=True)
        await message.answer("❌ An error occurred.")
        await state.clear()


@admin_router.callback_query(F.data == "admin_delete_category")
async def admin_delete_category_show(callback: CallbackQuery, db: Database):
    """Show categories for deletion"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        categories = db.get_categories()

        if not categories:
            await callback.message.edit_text(
                "❌ No categories found.",
                parse_mode="HTML",
                reply_markup=get_back_button(),
            )
            await callback.answer()
            return

        buttons = []
        for category in categories:
            buttons.append([
                InlineKeyboardButton(
                    text=f"🗑 {category['name']}",
                    callback_data=f"delete_category_{category['id']}",
                )
            ])
        buttons.append([InlineKeyboardButton(text="◀️ Back", callback_data="admin_back")])

        keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)

        await callback.message.edit_text(
            "🗑 <b>Delete Category</b>\n\nSelect a category to delete:",
            parse_mode="HTML",
            reply_markup=keyboard,
        )
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_delete_category_show: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data.startswith("delete_category_"))
async def admin_delete_category_process(callback: CallbackQuery, db: Database):
    """Process category deletion"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        category_id = int(callback.data.split("_")[2])

        categories = db.get_categories()
        category_name = None
        for cat in categories:
            if cat["id"] == category_id:
                category_name = cat["name"]
                break

        db.delete_category(category_id)

        await callback.answer(f"✅ {category_name} deleted!")
        await admin_delete_category_show(callback, db)

        logger.info(f"Admin {callback.from_user.id} deleted category: {category_name}")

    except Exception as e:
        logger.error(f"Error in admin_delete_category_process: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data == "admin_enable_category")
async def admin_enable_category_show(callback: CallbackQuery, db: Database):
    """Show disabled categories for enabling"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        categories = db.get_categories()
        disabled_categories = [cat for cat in categories if not cat["is_enabled"]]

        if not disabled_categories:
            await callback.message.edit_text(
                "✅ All categories are already enabled.",
                parse_mode="HTML",
                reply_markup=get_back_button(),
            )
            await callback.answer()
            return

        buttons = []
        for category in disabled_categories:
            buttons.append([
                InlineKeyboardButton(
                    text=f"✅ {category['name']}",
                    callback_data=f"enable_category_{category['id']}",
                )
            ])
        buttons.append([InlineKeyboardButton(text="◀️ Back", callback_data="admin_back")])

        keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)

        await callback.message.edit_text(
            "✅ <b>Enable Category</b>\n\nSelect a category to enable:",
            parse_mode="HTML",
            reply_markup=keyboard,
        )
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_enable_category_show: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data.startswith("enable_category_"))
async def admin_enable_category_process(callback: CallbackQuery, db: Database):
    """Process category enabling"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        category_id = int(callback.data.split("_")[2])
        db.enable_category(category_id)

        categories = db.get_categories()
        category_name = None
        for cat in categories:
            if cat["id"] == category_id:
                category_name = cat["name"]
                break

        await callback.answer(f"✅ {category_name} enabled!")
        await admin_enable_category_show(callback, db)

        logger.info(f"Admin {callback.from_user.id} enabled category: {category_name}")

    except Exception as e:
        logger.error(f"Error in admin_enable_category_process: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data == "admin_disable_category")
async def admin_disable_category_show(callback: CallbackQuery, db: Database):
    """Show enabled categories for disabling"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        categories = db.get_categories()
        enabled_categories = [cat for cat in categories if cat["is_enabled"]]

        if not enabled_categories:
            await callback.message.edit_text(
                "❌ No enabled categories to disable.",
                parse_mode="HTML",
                reply_markup=get_back_button(),
            )
            await callback.answer()
            return

        buttons = []
        for category in enabled_categories:
            buttons.append([
                InlineKeyboardButton(
                    text=f"❌ {category['name']}",
                    callback_data=f"disable_category_{category['id']}",
                )
            ])
        buttons.append([InlineKeyboardButton(text="◀️ Back", callback_data="admin_back")])

        keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)

        await callback.message.edit_text(
            "❌ <b>Disable Category</b>\n\nSelect a category to disable:",
            parse_mode="HTML",
            reply_markup=keyboard,
        )
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_disable_category_show: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data.startswith("disable_category_"))
async def admin_disable_category_process(callback: CallbackQuery, db: Database):
    """Process category disabling"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        category_id = int(callback.data.split("_")[2])
        db.disable_category(category_id)

        categories = db.get_categories()
        category_name = None
        for cat in categories:
            if cat["id"] == category_id:
                category_name = cat["name"]
                break

        await callback.answer(f"❌ {category_name} disabled!")
        await admin_disable_category_show(callback, db)

        logger.info(f"Admin {callback.from_user.id} disabled category: {category_name}")

    except Exception as e:
        logger.error(f"Error in admin_disable_category_process: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data == "admin_payment_management")
async def admin_payment_management(callback: CallbackQuery):
    """Show payment management menu"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        await callback.message.edit_text(
            "💳 <b>Payment Methods Management</b>\n\nSelect an action:",
            parse_mode="HTML",
            reply_markup=get_payment_management_keyboard(),
        )
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_payment_management: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data == "admin_add_payment")
async def admin_add_payment_start(callback: CallbackQuery, state: FSMContext):
    """Start add payment method process"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        await callback.message.edit_text(
            "➕ <b>Add Payment Method</b>\n\n"
            "Please send the name of the new payment method.\n\n"
            "<i>Example: Bkash, Nagad, Rocket, Binance</i>\n"
            "<i>Send /cancel to cancel.</i>",
            parse_mode="HTML",
        )

        await state.set_state(AdminStates.waiting_for_payment_method_name)
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_add_payment_start: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.message(AdminStates.waiting_for_payment_method_name)
async def admin_add_payment_process(message: Message, db: Database, state: FSMContext):
    """Process add payment method"""
    try:
        if not is_admin(message.from_user.id):
            await message.answer("⛔ Unauthorized access.")
            await state.clear()
            return

        if message.text and message.text.startswith("/cancel"):
            await state.clear()
            await message.answer("✅ Operation cancelled.", reply_markup=get_admin_main_keyboard())
            return

        method_name = message.text.strip()

        if not method_name:
            await message.answer("❌ Payment method name cannot be empty.")
            return

        success = db.add_payment_method(method_name)

        if success:
            await message.answer(
                f"✅ Payment method <b>{sanitize_html(method_name)}</b> has been added.",
                parse_mode="HTML",
                reply_markup=get_admin_main_keyboard(),
            )
        else:
            await message.answer(
                "❌ Failed to add payment method. It might already exist.",
                reply_markup=get_admin_main_keyboard(),
            )

        await state.clear()

        logger.info(f"Admin {message.from_user.id} added payment method: {method_name}")

    except Exception as e:
        logger.error(f"Error in admin_add_payment_process: {e}", exc_info=True)
        await message.answer("❌ An error occurred.")
        await state.clear()


@admin_router.callback_query(F.data == "admin_delete_payment")
async def admin_delete_payment_show(callback: CallbackQuery, db: Database):
    """Show payment methods for deletion"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        methods = db.get_payment_methods()

        if not methods:
            await callback.message.edit_text(
                "❌ No payment methods found.",
                parse_mode="HTML",
                reply_markup=get_back_button(),
            )
            await callback.answer()
            return

        buttons = []
        for method in methods:
            buttons.append([
                InlineKeyboardButton(
                    text=f"🗑 {method['name']}",
                    callback_data=f"delete_payment_{method['id']}",
                )
            ])
        buttons.append([InlineKeyboardButton(text="◀️ Back", callback_data="admin_back")])

        keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)

        await callback.message.edit_text(
            "🗑 <b>Delete Payment Method</b>\n\nSelect a payment method to delete:",
            parse_mode="HTML",
            reply_markup=keyboard,
        )
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_delete_payment_show: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data.startswith("delete_payment_"))
async def admin_delete_payment_process(callback: CallbackQuery, db: Database):
    """Process payment method deletion"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        method_id = int(callback.data.split("_")[2])

        methods = db.get_payment_methods()
        method_name = None
        for method in methods:
            if method["id"] == method_id:
                method_name = method["name"]
                break

        db.delete_payment_method(method_id)

        await callback.answer(f"✅ {method_name} deleted!")
        await admin_delete_payment_show(callback, db)

        logger.info(f"Admin {callback.from_user.id} deleted payment method: {method_name}")

    except Exception as e:
        logger.error(f"Error in admin_delete_payment_process: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data == "admin_settings")
async def admin_settings(callback: CallbackQuery):
    """Show settings menu"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        await callback.message.edit_text(
            "⚙️ <b>Bot Settings</b>\n\nSelect a setting to modify:",
            parse_mode="HTML",
            reply_markup=get_settings_keyboard(),
        )
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_settings: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data == "admin_change_welcome")
async def admin_change_welcome_start(callback: CallbackQuery, state: FSMContext):
    """Start change welcome message process"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        await callback.message.edit_text(
            "💬 <b>Change Welcome Message</b>\n\n"
            "Please send the new welcome message.\n"
            "You can use HTML formatting.\n\n"
            "<i>Send /cancel to cancel.</i>",
            parse_mode="HTML",
        )

        await state.set_state(AdminStates.waiting_for_welcome_message)
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_change_welcome_start: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.message(AdminStates.waiting_for_welcome_message)
async def admin_change_welcome_process(message: Message, db: Database, state: FSMContext):
    """Process change welcome message"""
    try:
        if not is_admin(message.from_user.id):
            await message.answer("⛔ Unauthorized access.")
            await state.clear()
            return

        if message.text and message.text.startswith("/cancel"):
            await state.clear()
            await message.answer("✅ Operation cancelled.", reply_markup=get_admin_main_keyboard())
            return

        new_message = message.text.strip()

        if not new_message:
            await message.answer("❌ Message cannot be empty.")
            return

        db.update_setting("welcome_message", new_message)

        await message.answer(
            "✅ <b>Welcome message updated successfully!</b>\n\n"
            f"<b>New message:</b>\n{new_message}",
            parse_mode="HTML",
            reply_markup=get_admin_main_keyboard(),
        )

        await state.clear()

        logger.info(f"Admin {message.from_user.id} changed welcome message")

    except Exception as e:
        logger.error(f"Error in admin_change_welcome_process: {e}", exc_info=True)
        await message.answer("❌ An error occurred.")
        await state.clear()


@admin_router.callback_query(F.data == "admin_change_support")
async def admin_change_support_start(callback: CallbackQuery, state: FSMContext):
    """Start change support username process"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        await callback.message.edit_text(
            "📞 <b>Change Support Username</b>\n\n"
            "Please send the new support username (with @).\n\n"
            "<i>Example: @admin_support</i>\n"
            "<i>Send /cancel to cancel.</i>",
            parse_mode="HTML",
        )

        await state.set_state(AdminStates.waiting_for_support_username)
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_change_support_start: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.message(AdminStates.waiting_for_support_username)
async def admin_change_support_process(message: Message, db: Database, state: FSMContext):
    """Process change support username"""
    try:
        if not is_admin(message.from_user.id):
            await message.answer("⛔ Unauthorized access.")
            await state.clear()
            return

        if message.text and message.text.startswith("/cancel"):
            await state.clear()
            await message.answer("✅ Operation cancelled.", reply_markup=get_admin_main_keyboard())
            return

        support_username = message.text.strip()

        if not support_username:
            await message.answer("❌ Username cannot be empty.")
            return

        if not support_username.startswith("@"):
            support_username = "@" + support_username

        db.update_setting("support_username", support_username)

        await message.answer(
            f"✅ <b>Support username updated successfully!</b>\n\n"
            f"<b>New username:</b> {sanitize_html(support_username)}",
            parse_mode="HTML",
            reply_markup=get_admin_main_keyboard(),
        )

        await state.clear()

        logger.info(f"Admin {message.from_user.id} changed support username to {support_username}")

    except Exception as e:
        logger.error(f"Error in admin_change_support_process: {e}", exc_info=True)
        await message.answer("❌ An error occurred.")
        await state.clear()


@admin_router.callback_query(F.data == "admin_view_submissions")
async def admin_view_submissions(callback: CallbackQuery, db: Database):
    """View recent file submissions"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        submissions = db.get_submissions(limit=10)

        if not submissions:
            await callback.message.edit_text(
                "📁 <b>No submissions found.</b>",
                parse_mode="HTML",
                reply_markup=get_back_button(),
            )
            await callback.answer()
            return

        submissions_text = "📁 <b>Recent Submissions</b>\n\n"

        for idx, sub in enumerate(submissions, 1):
            submissions_text += (
                f"<b>{idx}. {sub['submission_id']}</b>\n"
                f"   📂 Category: {sub['category']}\n"
                f"   👤 User: {sanitize_html(sub['first_name'])} {sanitize_html(sub['last_name'] or '')}\n"
                f"   📄 File: {sanitize_html(sub['file_name'])}\n"
                f"   📏 Size: {format_file_size(sub['file_size'])}\n"
                f"   🕐 Time: {format_datetime(sub['submission_time'])}\n"
                f"   💳 Payment: {sub['payment_method']} - {sub['payment_number']}\n\n"
            )

        await callback.message.edit_text(
            submissions_text,
            parse_mode="HTML",
            reply_markup=get_back_button(),
        )
        await callback.answer()

        logger.info(f"Admin {callback.from_user.id} viewed submissions")

    except Exception as e:
        logger.error(f"Error in admin_view_submissions: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data == "admin_back")
async def admin_back_to_main(callback: CallbackQuery):
    """Return to main admin panel"""
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("⛔ Unauthorized access.")
            return

        admin_message = (
            "🔐 <b>Admin Panel</b>\n\n"
            "Welcome to the admin panel. Please select an option:"
        )

        await callback.message.edit_text(
            admin_message,
            parse_mode="HTML",
            reply_markup=get_admin_main_keyboard(),
        )
        await callback.answer()

    except Exception as e:
        logger.error(f"Error in admin_back_to_main: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


@admin_router.callback_query(F.data == "admin_close")
async def admin_close_panel(callback: CallbackQuery):
    """Close admin panel"""
    try:
        await callback.message.delete()
        await callback.answer("Admin panel closed.")
        logger.info(f"Admin {callback.from_user.id} closed admin panel")
    except Exception as e:
        logger.error(f"Error in admin_close_panel: {e}", exc_info=True)
        await callback.answer("❌ An error occurred.")


# ============================================================================
# MAIN BOT INITIALIZATION
# ============================================================================

def check_configuration():
    """Check if all required configurations are set"""
    if not BOT_TOKEN or BOT_TOKEN == "YOUR_BOT_TOKEN_HERE":
        logger.error("Bot token not configured! Please set BOT_TOKEN environment variable.")
        sys.exit(1)

    if not ADMIN_IDS or ADMIN_IDS == [123456789]:
        logger.warning("Admin IDs not configured properly! Using default admin ID: 123456789")
        logger.warning("Please set ADMIN_IDS environment variable.")

    logger.info(f"Bot configured with {len(ADMIN_IDS)} admin(s)")


async def on_startup(bot: Bot, db: Database):
    """Function to run on bot startup"""
    logger.info("Bot is starting up...")

    me = await bot.get_me()
    logger.info(f"Bot started: @{me.username} (ID: {me.id})")

    startup_message = (
        "🟢 <b>Bot Started Successfully!</b>\n\n"
        f"<b>Bot:</b> @{me.username}\n"
        f"<b>Time:</b> {format_datetime(datetime.now())}\n"
        "<b>Status:</b> Online and ready to receive files."
    )

    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(
                chat_id=admin_id,
                text=startup_message,
                parse_mode="HTML",
            )
        except Exception as e:
            logger.error(f"Failed to send startup message to admin {admin_id}: {e}")

    logger.info("Startup complete")


async def on_shutdown(bot: Bot, db: Database):
    """Function to run on bot shutdown"""
    logger.info("Bot is shutting down...")

    shutdown_message = "🔴 <b>Bot Shutting Down!</b>\n\n<b>Status:</b> Offline"

    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(
                chat_id=admin_id,
                text=shutdown_message,
                parse_mode="HTML",
            )
        except Exception as e:
            logger.error(f"Failed to send shutdown message to admin {admin_id}: {e}")

    db.close()
    logger.info("Shutdown complete")


async def main():
    """Main function to run the bot"""
    try:
        check_configuration()

        db = Database()
        logger.info("Database initialized successfully")

        bot = Bot(
            token=BOT_TOKEN,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )

        dp = Dispatcher(storage=MemoryStorage())

        # Include routers - admin first to catch /admin command
        dp.include_router(admin_router)
        dp.include_router(user_router)

        # Store database instance for handlers
        dp["db"] = db

        # Register startup and shutdown handlers
        dp.startup.register(lambda: on_startup(bot, db))
        dp.shutdown.register(lambda: on_shutdown(bot, db))

        logger.info("Starting bot polling...")

        await dp.start_polling(bot, skip_updates=True)

    except Exception as e:
        logger.critical(f"Critical error in main: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    """Entry point for the bot"""
    try:
        logger.info("Starting File Submission Bot...")
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bot stopped by user (KeyboardInterrupt)")
        sys.exit(0)
    except Exception as e:
        logger.critical(f"Fatal error: {e}", exc_info=True)
        sys.exit(1)