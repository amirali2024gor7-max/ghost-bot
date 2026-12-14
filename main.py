import os
import sqlite3
import threading
from flask import Flask
import telebot
from telebot import types

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = 8953057660
TOTAL_SUPPLY = 100000
RATIO = 3

if not TOKEN:
    raise RuntimeError("BOT_TOKEN در تنظیمات Render وارد نشده است")

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

db = sqlite3.connect("ghost.db", check_same_thread=False)
lock = threading.RLock()


def execute(sql, params=(), fetch=False):
    with lock:
        cur = db.execute(sql, params)
        result = cur.fetchall() if fetch else cur.lastrowid
        db.commit()
        return result


def setup():
    execute("""
    CREATE TABLE IF NOT EXISTS users(
        uid INTEGER PRIMARY KEY,
        balance REAL DEFAULT 0,
        reserved REAL DEFAULT 0
    )
    """)

    execute("""
    CREATE TABLE IF NOT EXISTS requests(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uid INTEGER,
        kind TEXT,
        amount REAL,
        status TEXT DEFAULT 'pending'
    )
    """)

    execute("""
    CREATE TABLE IF NOT EXISTS history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uid INTEGER,
        action TEXT,
        amount REAL
    )
    """)


def ensure(uid):
    execute("INSERT OR IGNORE INTO users(uid) VALUES(?)", (uid,))


def get_balance(uid):
    rows = execute(
        "SELECT balance,reserved FROM users WHERE uid=?",
        (uid,), True
    )
    return rows[0] if rows else (0, 0)


def supply():
    rows = execute("SELECT SUM(balance) FROM users", fetch=True)
    distributed = rows[0][0] or 0
    return TOTAL_SUPPLY - distributed


def record(uid, action, amount):
    execute(
        "INSERT INTO history(uid,action,amount) VALUES(?,?,?)",
        (uid, action, amount)
    )


def user_menu():
    m = types.ReplyKeyboardMarkup(resize_keyboard=True)
    m.row("🛒 خرید گوست", "💰 موجودی من")
    m.row("📜 تاریخچه", "💎 قیمت گوست")
    m.row("📤 درخواست برداشت", "🆘 پشتیبانی")
    return m


def admin_menu():
    m = types.ReplyKeyboardMarkup(resize_keyboard=True)
    m.row("📋 درخواست‌ها", "👥 جستجوی کاربر")
    m.row("➕ افزایش موجودی", "➖ کاهش موجودی")
    m.row("📊 آمار کل", "🔙 منوی کاربر")
    return m


def admin(uid):
    return uid == ADMIN_ID


@bot.message_handler(commands=["start"])
def start(message):
    uid = message.from_user.id
    ensure(uid)

    bot.send_message(
        uid,
        "👻 به ربات GHOST خوش آمدید!\n\n"
        "این نسخه آزمایشی است و موجودی‌ها مجازی هستند.",
        reply_markup=user_menu()
    )


@bot.message_handler(commands=["admin"])
def admin_panel(message):
    if not admin(message.from_user.id):
        return

    bot.send_message(
        message.chat.id,
        "👑 پنل مدیریت GHOST",
        reply_markup=admin_menu()
    )


@bot.message_handler(func=lambda m: m.text == "💰 موجودی من")
def my_balance(message):
    uid = message.from_user.id
    ensure(uid)
    bal, reserved = get_balance(uid)

    bot.send_message(
        uid,
        f"👻 موجودی: {bal:g} GHOST\n"
        f"🔒 رزروشده: {reserved:g}\n"
        f"💵 قابل استفاده: {bal-reserved:g}"
    )


@bot.message_handler(func=lambda m: m.text == "💎 قیمت گوست")
def price(message):
    bot.send_message(
        message.chat.id,
        "💎 نرخ محاسباتی آزمایشی:\n"
        "۱ GHOST = ۳ DOGS\n\n"
        "این نرخ قیمت واقعی بازار نیست."
    )


@bot.message_handler(func=lambda m: m.text == "🛒 خرید گوست")
def buy(message):
    msg = bot.send_message(
        message.chat.id,
        "مقدار مجازی GHOST را وارد کن:"
    )
    bot.register_next_step_handler(msg, buy_amount)


def buy_amount(message):
    try:
        amount = float(message.text)
        if amount <= 0 or amount > TOTAL_SUPPLY:
            raise ValueError
    except:
        return bot.send_message(message.chat.id, "مقدار نامعتبر است.")

    uid = message.from_user.id
    ensure(uid)

    if amount > supply():
        return bot.send_message(uid, "موجودی باقی‌مانده کافی نیست.")

    rid = execute(
        "INSERT INTO requests(uid,kind,amount) VALUES(?,?,?)",
        (uid, "buy", amount)
    )

    bot.send_message(
        uid,
        f"✅ درخواست آزمایشی ثبت شد.\n"
        f"شماره: {rid}\n"
        f"مقدار: {amount:g} GHOST\n"
        f"معادل محاسباتی: {amount*RATIO:g} DOGS"
    )

    bot.send_message(
        ADMIN_ID,
        f"📥 درخواست خرید آزمایشی\n"
        f"شماره: {rid}\nکاربر: {uid}\n"
        f"مقدار: {amount:g} GHOST"
    )


@bot.message_handler(func=lambda m: m.text == "📤 درخواست برداشت")
def withdraw(message):
    msg = bot.send_message(
        message.chat.id,
        "مقدار مجازی GHOST را وارد کن:"
    )
    bot.register_next_step_handler(msg, withdraw_amount)


def withdraw_amount(message):
    uid = message.from_user.id

    try:
        amount = float(message.text)
        if amount <= 0:
            raise ValueError
    except:
        return bot.send_message(uid, "مقدار نامعتبر است.")

    ensure(uid)
    bal, reserved = get_balance(uid)

    if amount > bal - reserved:
        return bot.send_message(uid, "موجودی کافی نیست.")

    execute(
        "UPDATE users SET reserved=reserved+? WHERE uid=?",
        (amount, uid)
    )

    rid = execute(
        "INSERT INTO requests(uid,kind,amount) VALUES(?,?,?)",
        (uid, "withdraw", amount)
    )

    bot.send_message(
        uid,
        f"درخواست آزمایشی ثبت شد.\n"
        f"شماره: {rid}\n"
        f"مقدار: {amount:g} GHOST\n"
        f"معادل محاسباتی: {amount*RATIO:g} DOGS\n"
        "موجودی تا زمان بررسی رزرو شده است."
    )

    bot.send_message(
        ADMIN_ID,
        f"📤 درخواست برداشت آزمایشی\n"
        f"شماره: {rid}\nکاربر: {uid}\n"
        f"مقدار: {amount:g} GHOST"
    )


@bot.message_handler(func=lambda m: m.text == "📜 تاریخچه")
def history(message):
    uid = message.from_user.id

    rows = execute(
        "SELECT action,amount FROM history "
        "WHERE uid=? ORDER BY id DESC LIMIT 20",
        (uid,), True
    )

    if not rows:
        return bot.send_message(uid, "تاریخچه خالی است.")

    text = "📜 تاریخچه تراکنش‌ها:\n\n"

    for action, amount in rows:
        text += f"{action}: {amount:g} GHOST\n"

    bot.send_message(uid, text)


@bot.message_handler(func=lambda m: m.text == "📋 درخواست‌ها")
def requests_list(message):
    if not admin(message.from_user.id):
        return

    rows = execute(
        "SELECT id,uid,kind,amount FROM requests "
        "WHERE status='pending' ORDER BY id",
        fetch=True
    )

    if not rows:
        return bot.send_message(message.chat.id, "درخواستی وجود ندارد.")

    for rid, uid, kind, amount in rows:
        kb = types.InlineKeyboardMarkup()

        kb.add(
            types.InlineKeyboardButton(
                "✅ تأیید", callback_data=f"approve_{rid}"
            ),
            types.InlineKeyboardButton(
                "❌ رد", callback_data=f"reject_{rid}"
            )
        )

        bot.send_message(
            message.chat.id,
            f"شماره: {rid}\n"
            f"کاربر: {uid}\n"
            f"نوع: {kind}\n"
            f"مقدار: {amount:g}",
            reply_markup=kb
        )


@bot.callback_query_handler(
    func=lambda c: c.data.startswith(("approve_", "reject_"))
)
def process_request(call):
    if not admin(call.from_user.id):
        return

    action, rid = call.data.split("_")
    rid = int(rid)

    with lock:
        rows = db.execute(
            "SELECT uid,kind,amount,status FROM requests WHERE id=?",
            (rid,)
        ).fetchall()

        if not rows:
            return bot.answer_callback_query(call.id, "پیدا نشد.")

        uid, kind, amount, status = rows[0]

        if status != "pending":
            return bot.answer_callback_query(call.id, "قبلاً بررسی شده.")

        if action == "approve":
            if kind == "buy":
                if amount > supply():
                    return bot.answer_callback_query(
                        call.id, "موجودی باقی‌مانده کافی نیست."
                    )

                db.execute(
                    "UPDATE users SET balance=balance+? WHERE uid=?",
                    (amount, uid)
                )
                db.execute(
                    "INSERT INTO history(uid,action,amount) VALUES(?,?,?)",
                    (uid, "خرید آزمایشی", amount)
                )

            else:
                bal, reserved = get_balance(uid)

                if amount > bal or amount > reserved:
                    return bot.answer_callback_query(
                        call.id, "موجودی رزروشده نامعتبر است."
                    )

                db.execute(
                    "UPDATE users SET balance=balance-?, "
                    "reserved=reserved-? WHERE uid=?",
                    (amount, amount, uid)
                )
                db.execute(
                    "INSERT INTO history(uid,action,amount) VALUES(?,?,?)",
                    (uid, "برداشت آزمایشی", amount)
                )

            db.execute(
                "UPDATE requests SET status='approved' WHERE id=?",
                (rid,)
            )

        else:
            if kind == "withdraw":
                db.execute(
                    "UPDATE users SET reserved=reserved-? WHERE uid=?",
                    (amount, uid)
                )

            db.execute(
                "UPDATE requests SET status='rejected' WHERE id=?",
                (rid,)
            )

        db.commit()

    bot.send_message(
        uid,
        "درخواست شما تأیید شد."
        if action == "approve"
        else "درخواست شما رد شد."
    )

    bot.answer_callback_query(call.id, "انجام شد.")

    bot.edit_message_reply_markup(
        call.message.chat.id,
        call.message.message_id,
        reply_markup=None
    )


@bot.message_handler(func=lambda m: m.text == "📊 آمار کل")
def stats(message):
    if not admin(message.from_user.id):
        return

    distributed = execute(
        "SELECT SUM(balance) FROM users", fetch=True
    )[0][0] or 0

    bot.send_message(
        message.chat.id,
        f"کل عرضه: {TOTAL_SUPPLY:,}\n"
        f"توزیع‌شده: {distributed:g}\n"
        f"باقی‌مانده: {TOTAL_SUPPLY-distributed:g}"
    )


@bot.message_handler(func=lambda m: m.text == "➕ افزایش موجودی")
def add_balance(message):
    if not admin(message.from_user.id):
        return

    msg = bot.send_message(message.chat.id, "آیدی عددی کاربر:")
    bot.register_next_step_handler(msg, add_uid)


def add_uid(message):
    try:
        uid = int(message.text)
    except:
        return bot.send_message(message.chat.id, "آیدی نامعتبر است.")

    msg = bot.send_message(message.chat.id, "مقدار GHOST:")
    bot.register_next_step_handler(msg, add_amount, uid)


def add_amount(message, uid):
    try:
        amount = float(message.text)
        if amount <= 0:
            raise ValueError
    except:
        return bot.send_message(message.chat.id, "مقدار نامعتبر است.")

    with lock:
        if amount > supply():
            return bot.send_message(message.chat.id, "موجودی کافی نیست.")

        ensure(uid)
        db.execute(
            "UPDATE users SET balance=balance+? WHERE uid=?",
            (amount, uid)
        )
        db.execute(
            "INSERT INTO history(uid,action,amount) VALUES(?,?,?)",
            (uid, "افزایش توسط مدیر", amount)
        )
        db.commit()

    bot.send_message(message.chat.id, "موجودی افزایش یافت.")


@bot.message_handler(func=lambda m: m.text == "➖ کاهش موجودی")
def reduce_balance(message):
    if not admin(message.from_user.id):
        return

    msg = bot.send_message(message.chat.id, "آیدی عددی کاربر:")
    bot.register_next_step_handler(msg, reduce_uid)


def reduce_uid(message):
    try:
        uid = int(message.text)
    except:
        return bot.send_message(message.chat.id, "آیدی نامعتبر است.")

    msg = bot.send_message(message.chat.id, "مقدار کاهش:")
    bot.register_next_step_handler(msg, reduce_amount, uid)


def reduce_amount(message, uid):
    try:
        amount = float(message.text)
        bal, reserved = get_balance(uid)

        if amount <= 0 or amount > bal-reserved:
            raise ValueError
    except:
        return bot.send_message(message.chat.id, "مقدار نامعتبر است.")

    execute(
        "UPDATE users SET balance=balance-? WHERE uid=?",
        (amount, uid)
    )

    record(uid, "کاهش توسط مدیر", amount)
    bot.send_message(message.chat.id, "موجودی کاهش یافت.")


@bot.message_handler(func=lambda m: m.text == "👥 جستجوی کاربر")
def search_user(message):
    if not admin(message.from_user.id):
        return

    msg = bot.send_message(message.chat.id, "آیدی عددی کاربر:")
    bot.register_next_step_handler(msg, search_uid)


def search_uid(message):
    try:
        uid = int(message.text)
    except:
        return bot.send_message(message.chat.id, "آیدی نامعتبر است.")

    bal, reserved = get_balance(uid)

    bot.send_message(
        message.chat.id,
        f"کاربر: {uid}\n"
        f"موجودی: {bal:g}\n"
        f"رزروشده: {reserved:g}\n"
        f"قابل استفاده: {bal-reserved:g}"
    )


@bot.message_handler(func=lambda m: m.text == "🔙 منوی کاربر")
def back(message):
    if admin(message.from_user.id):
        bot.send_message(
            message.chat.id,
            "منوی کاربر",
            reply_markup=user_menu()
        )


@bot.message_handler(func=lambda m: m.text == "🆘 پشتیبانی")
def support(message):
    bot.send_message(
        message.chat.id,
        "برای پشتیبانی با مدیر تماس بگیرید:\n"
        "@Ghost_Irani"
    )


@app.route("/")
def home():
    return "GHOST BOT IS RUNNING"


setup()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))

    threading.Thread(
        target=lambda: bot.infinity_polling(
            skip_pending=True,
            timeout=30,
            long_polling_timeout=30
        ),
        daemon=True
    ).start()

    app.run(host="0.0.0.0", port=port)
