import os
import asyncio
import sqlite3
from datetime import datetime, timezone
from urllib.parse import quote
from html import escape
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton
)

# 1. ТОКЕНЫ И НАСТРОЙКИ
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DATABASE_URL = os.getenv("DATABASE_URL")
SQLITE_PATH = "anon_bot.db"

if not BOT_TOKEN:
    raise RuntimeError("Не задана переменная BOT_TOKEN в Render!")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

try:
    import asyncpg
    HAS_ASYNCPG = True
except ImportError:
    HAS_ASYNCPG = False

pg_pool = None

def get_today_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")

# 2. БАЗА ДАННЫХ (NEON POSTGRESQL + РЕЗЕРВНЫЙ SQLITE)
async def init_db():
    global pg_pool
    if DATABASE_URL and HAS_ASYNCPG:
        try:
            db_url = DATABASE_URL
            for p in ("&channel_binding=require", "channel_binding=require&", "channel_binding=require"):
                db_url = db_url.replace(p, "")
            pg_pool = await asyncpg.create_pool(dsn=db_url, ssl="require", min_size=1, max_size=10)
            async with pg_pool.acquire() as conn:
                await conn.execute("""
                    CREATE TABLE IF NOT EXISTS anon_users (
                        user_id BIGINT PRIMARY KEY,
                        username TEXT,
                        first_name TEXT,
                        total_messages INT NOT NULL DEFAULT 0,
                        today_messages INT NOT NULL DEFAULT 0,
                        total_clicks INT NOT NULL DEFAULT 0,
                        today_clicks INT NOT NULL DEFAULT 0,
                        last_active_date TEXT
                    );
                """)
            print("✅ Успешно подключено к облачной базе данных Neon (PostgreSQL)!")
            return
        except Exception as e:
            print(f"⚠️ Ошибка Neon: {e}. Переключаюсь на локальную базу.")

    with sqlite3.connect(SQLITE_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS anon_users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                total_messages INTEGER NOT NULL DEFAULT 0,
                today_messages INTEGER NOT NULL DEFAULT 0,
                total_clicks INTEGER NOT NULL DEFAULT 0,
                today_clicks INTEGER NOT NULL DEFAULT 0,
                last_active_date TEXT
            )
        """)
    print("✅ Работаем с локальной базой данных.")

async def register_user(user_id: int, username: str, first_name: str):
    today = get_today_str()
    if pg_pool:
        async with pg_pool.acquire() as conn:
            await conn.execute("""
                INSERT INTO anon_users (user_id, username, first_name, last_active_date)
                VALUES ($1, $2, $3, $4)
                ON CONFLICT (user_id) DO UPDATE SET username = $2, first_name = $3
            """, user_id, username, first_name, today)
    else:
        with sqlite3.connect(SQLITE_PATH) as conn:
            conn.execute("""
                INSERT OR IGNORE INTO anon_users (user_id, username, first_name, last_active_date)
                VALUES (?, ?, ?, ?)
            """, (user_id, username, first_name, today))
            conn.execute("""
                UPDATE anon_users SET username = ?, first_name = ? WHERE user_id = ?
            """, (username, first_name, user_id))

async def inc_click(user_id: int):
    today = get_today_str()
    if pg_pool:
        async with pg_pool.acquire() as conn:
            row = await conn.fetchrow("SELECT last_active_date FROM anon_users WHERE user_id = $1", user_id)
            if row:
                if row["last_active_date"] != today:
                    await conn.execute("""
                        UPDATE anon_users
                        SET today_clicks = 1, today_messages = 0, total_clicks = total_clicks + 1, last_active_date = $2
                        WHERE user_id = $1
                    """, user_id, today)
                else:
                    await conn.execute("""
                        UPDATE anon_users
                        SET today_clicks = today_clicks + 1, total_clicks = total_clicks + 1
                        WHERE user_id = $1
                    """, user_id)
    else:
        with sqlite3.connect(SQLITE_PATH) as conn:
            row = conn.execute("SELECT last_active_date FROM anon_users WHERE user_id = ?", (user_id,)).fetchone()
            if row:
                if row[0] != today:
                    conn.execute("""
                        UPDATE anon_users
                        SET today_clicks = 1, today_messages = 0, total_clicks = total_clicks + 1, last_active_date = ?
                        WHERE user_id = ?
                    """, (today, user_id))
                else:
                    conn.execute("""
                        UPDATE anon_users
                        SET today_clicks = today_clicks + 1, total_clicks = total_clicks + 1
                        WHERE user_id = ?
                    """, (user_id,))

async def inc_message(user_id: int):
    today = get_today_str()
    if pg_pool:
        async with pg_pool.acquire() as conn:
            row = await conn.fetchrow("SELECT last_active_date FROM anon_users WHERE user_id = $1", user_id)
            if row:
                if row["last_active_date"] != today:
                    await conn.execute("""
                        UPDATE anon_users
                        SET today_messages = 1, today_clicks = 0, total_messages = total_messages + 1, last_active_date = $2
                        WHERE user_id = $1
                    """, user_id, today)
                else:
                    await conn.execute("""
                        UPDATE anon_users
                        SET today_messages = today_messages + 1, total_messages = total_messages + 1
                        WHERE user_id = $1
                    """, user_id)
    else:
        with sqlite3.connect(SQLITE_PATH) as conn:
            row = conn.execute("SELECT last_active_date FROM anon_users WHERE user_id = ?", (user_id,)).fetchone()
            if row:
                if row[0] != today:
                    conn.execute("""
                        UPDATE anon_users
                        SET today_messages = 1, today_clicks = 0, total_messages = total_messages + 1, last_active_date = ?
                        WHERE user_id = ?
                    """, (today, user_id))
                else:
                    conn.execute("""
                        UPDATE anon_users
                        SET today_messages = today_messages + 1, total_messages = total_messages + 1
                        WHERE user_id = ?
                    """, (user_id,))

async def get_stats(user_id: int):
    today = get_today_str()
    if pg_pool:
        async with pg_pool.acquire() as conn:
            row = await conn.fetchrow("""
                SELECT total_messages, today_messages, total_clicks, today_clicks, last_active_date
                FROM anon_users WHERE user_id = $1
            """, user_id)
            if not row:
                return 0, 0, 0, 0
            if row["last_active_date"] != today:
                return row["total_messages"], 0, row["total_clicks"], 0
            return row["total_messages"], row["today_messages"], row["total_clicks"], row["today_clicks"]
    else:
        with sqlite3.connect(SQLITE_PATH) as conn:
            row = conn.execute("""
                SELECT total_messages, today_messages, total_clicks, today_clicks, last_active_date
                FROM anon_users WHERE user_id = ?
            """, (user_id,)).fetchone()
            if not row:
                return 0, 0, 0, 0
            if row[4] != today:
                return row[0], 0, row[2], 0
            return row[0], row[1], row[2], row[3]

async def get_global_admin_stats():
    """Сбор статистики по всей базе для админа"""
    if pg_pool:
        async with pg_pool.acquire() as conn:
            total_users = await conn.fetchval("SELECT COUNT(*) FROM anon_users") or 0
            total_messages = await conn.fetchval("SELECT COALESCE(SUM(total_messages), 0) FROM anon_users") or 0
            total_clicks = await conn.fetchval("SELECT COALESCE(SUM(total_clicks), 0) FROM anon_users") or 0
            return total_users, total_messages, total_clicks
    else:
        with sqlite3.connect(SQLITE_PATH) as conn:
            row = conn.execute("SELECT COUNT(*), COALESCE(SUM(total_messages), 0), COALESCE(SUM(total_clicks), 0) FROM anon_users").fetchone()
            return row[0], row[1], row[2]

async def get_all_users():
    if pg_pool:
        async with pg_pool.acquire() as conn:
            rows = await conn.fetch("SELECT user_id FROM anon_users")
            return [r["user_id"] for r in rows]
    else:
        with sqlite3.connect(SQLITE_PATH) as conn:
            return [r[0] for r in conn.execute("SELECT user_id FROM anon_users").fetchall()]

def calc_popularity(messages: int, clicks: int) -> int:
    score = (messages * 2) + clicks
    if score <= 0:
        return 0
    pop = score // 10
    return min(pop if pop > 0 else 1, 10)

# 3. FSM СОСТОЯНИЯ
class AnonState(StatesGroup):
    waiting_for_message = State()
    waiting_for_reply = State()

class BroadcastState(StatesGroup):
    waiting_for_content = State()

# 4. КЛАВИАТУРЫ
def main_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🔗 Моя ссылка"), KeyboardButton(text="📊 Статистика профиля")],
            [KeyboardButton(text="ℹ️ Как это работает?")]
        ],
        resize_keyboard=True
    )

def share_inline_keyboard(bot_username: str, uid: int):
    link = f"https://t.me/{bot_username}?start={uid}"
    share_text = quote("Напиши мне что-нибудь анонимно! Я не узнаю, кто ты 👇")
    share_url = f"https://t.me/share/url?url={quote(link)}&text={share_text}"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Поделиться ссылкой", url=share_url)]
    ])

def cancel_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отменить", callback_data="cancel_action")]
    ])

# 5. СТАРТ И ОСНОВНЫЕ ОБРАБОТЧИКИ
@dp.message(CommandStart())
async def start_handler(message: types.Message, command: CommandObject, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    uname = message.from_user.username or ""
    fname = message.from_user.first_name or "Пользователь"
    await register_user(uid, uname, fname)
    me = await bot.get_me()

    if command.args:
        arg = command.args.removeprefix("send_")
        if arg.isdigit():
            target_id = int(arg)
            if target_id == uid:
                await message.answer("🙃 <b>Вы не можете отправить сообщение самому себе!</b>", parse_mode="HTML")
            else:
                await inc_click(target_id)
                await state.update_data(target_id=target_id)
                await state.set_state(AnonState.waiting_for_message)
                text = (
                    "🤫 <b>Напишите анонимное сообщение:</b>\n\n"
                    "Отправьте то, что давно хотели сказать. Автор ссылки <b>никогда не узнает</b>, кто вы!\n\n"
                    "<i>Поддерживаются: текст, фото, голосовые, кружочки, стикеры.</i>"
                )
                await message.answer(text, reply_markup=cancel_keyboard(), parse_mode="HTML")
                return

    link = f"t.me/{me.username}?start={uid}"
    text = (
        "<b>Начни получать анонимные\nсообщения прямо сейчас 🚀</b>\n\n"
        "<b>Твоя ссылка 👇</b>\n"
        f"<blockquote>{link}</blockquote>\n\n"
        "<b>Размести эту ссылку ☝️ в описании\nпрофиля ✈️ / 🎵 / 📷, чтобы начать\nполучать анонимные сообщения 💬</b>"
    )
    await message.answer(text, reply_markup=share_inline_keyboard(me.username, uid), parse_mode="HTML")

@dp.message(F.text == "🔗 Моя ссылка")
async def link_cmd(message: types.Message):
    uid = message.from_user.id
    me = await bot.get_me()
    link = f"t.me/{me.username}?start={uid}"
    text = (
        "<b>Твоя персональная ссылка 👇</b>\n\n"
        f"<blockquote>{link}</blockquote>\n\n"
        "<b>Размести эту ссылку ☝️ в описании\nпрофиля ✈️ / 🎵 / 📷, чтобы начать\nполучать анонимные сообщения 💬</b>"
    )
    await message.answer(text, reply_markup=share_inline_keyboard(me.username, uid), parse_mode="HTML")

@dp.message(Command("mystats"))
@dp.message(F.text == "📊 Статистика профиля")
async def stats_cmd(message: types.Message):
    uid = message.from_user.id
    me = await bot.get_me()
    tot_m, tod_m, tot_c, tod_c = await get_stats(uid)
    today_pop = calc_popularity(tod_m, tod_c)
    total_pop = calc_popularity(tot_m, tot_c)
    link = f"t.me/{me.username}?start={uid}"
    text = (
        "📊 <b>Статистика профиля</b>\n\n"
        "🏹 <b>Сегодня:</b>\n"
        "<blockquote>"
        f"💬 Сообщений: {tod_m}\n"
        f"👀 Переходов по ссылке: {tod_c}\n"
        f"👑 Популярность: {today_pop}/10"
        "</blockquote>\n\n"
        "🏹 <b>За всё время:</b>\n"
        "<blockquote>"
        f"💬 Сообщений: {tot_m}\n"
        f"👀 Переходов по ссылке: {tot_c}\n"
        f"👑 Популярность: {total_pop}/10"
        "</blockquote>\n\n"
        "Чтобы поднять 👑 уровень\nпопулярности, распространяйте свою\nперсональную ссылку:\n"
        f"👉 <b>{link}</b>"
    )
    await message.answer(text, reply_markup=share_inline_keyboard(me.username, uid), parse_mode="HTML")

@dp.message(F.text == "ℹ️ Как это работает?")
async def help_cmd(message: types.Message):
    text = (
        "ℹ️ <b>Как устроен бот анонимок:</b>\n\n"
        "1️⃣ Нажмите <b>«🔗 Моя ссылка»</b> и скопируйте свой адрес.\n"
        "2️⃣ Вставьте ссылку в описание профиля (Telegram, TikTok, Instagram).\n"
        "3️⃣ Друзья переходят по ней и пишут вам сообщения прямо через бота.\n"
        "4️⃣ Вы получаете их анонимно и можете ответить на каждое сообщение!"
    )
    await message.answer(text, reply_markup=main_keyboard(), parse_mode="HTML")

@dp.callback_query(F.data == "cancel_action")
async def cancel_handler(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.delete()
    await callback.message.answer("❌ Отправка отменена.", reply_markup=main_keyboard())
    await callback.answer()

# 6. ПЕРЕСЫЛКА АНОНИМНОГО СООБЩЕНИЯ
@dp.message(AnonState.waiting_for_message)
async def process_anon_message(message: types.Message, state: FSMContext):
    data = await state.get_data()
    target_id = data.get("target_id")
    await state.clear()

    reply_markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💬 Ответить анонимно", callback_data=f"reply_{message.from_user.id}")]
    ])
    header = "📩 <b>Вам пришло новое АНОНИМНОЕ сообщение!</b>\n"

    try:
        if message.text:
            safe_text = escape(message.text)
            notification = header + f"<blockquote>{safe_text}</blockquote>"
            await bot.send_message(target_id, notification, reply_markup=reply_markup, parse_mode="HTML")
        elif message.photo:
            caption = header
            if message.caption:
                caption += f"<blockquote>{escape(message.caption)}</blockquote>"
            await bot.send_photo(target_id, message.photo[-1].file_id, caption=caption, reply_markup=reply_markup, parse_mode="HTML")
        elif message.voice:
            await bot.send_message(target_id, header + "🎙 <i>(Голосовое сообщение)</i>", reply_markup=reply_markup, parse_mode="HTML")
            await bot.send_voice(target_id, message.voice.file_id)
        elif message.video_note:
            await bot.send_message(target_id, header + "📹 <i>(Видеосообщение / Кружочек)</i>", reply_markup=reply_markup, parse_mode="HTML")
            await bot.send_video_note(target_id, message.video_note.file_id)
        elif message.sticker:
            await bot.send_message(target_id, header + "🎭 <i>(Стикер)</i>", reply_markup=reply_markup, parse_mode="HTML")
            await bot.send_sticker(target_id, message.sticker.file_id)
        else:
            await message.answer("❌ Этот тип сообщений не поддерживается.")
            return

        await inc_message(target_id)
        await message.answer(
            "🚀 <b>Сообщение успешно доставлено!</b>\n\nВаша личность надёжно скрыта 🤫",
            reply_markup=main_keyboard(), parse_mode="HTML"
        )
    except Exception as e:
        print(f"Ошибка доставки: {e}")
        await message.answer("😔 Не удалось доставить сообщение (пользователь мог заблокировать бота).", reply_markup=main_keyboard())

# 7. АНОНИМНЫЙ ОТВЕТ НА СООБЩЕНИЕ
@dp.callback_query(F.data.startswith("reply_"))
async def start_reply(callback: types.CallbackQuery, state: FSMContext):
    sender_id = int(callback.data.removeprefix("reply_"))
    await state.update_data(reply_to_id=sender_id)
    await state.set_state(AnonState.waiting_for_reply)
    await callback.message.answer(
        "✍️ <b>Напишите ваш ответ:</b>\n\nОн также придёт человеку абсолютно анонимно!",
        reply_markup=cancel_keyboard(), parse_mode="HTML"
    )
    await callback.answer()

@dp.message(AnonState.waiting_for_reply)
async def process_reply_message(message: types.Message, state: FSMContext):
    data = await state.get_data()
    reply_to_id = data.get("reply_to_id")
    await state.clear()
    reply_markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💬 Ответить снова", callback_data=f"reply_{message.from_user.id}")]
    ])
    header = "📬 <b>Вам пришёл анонимный ответ:</b>\n"

    try:
        if message.text:
            notification = header + f"<blockquote>{escape(message.text)}</blockquote>"
            await bot.send_message(reply_to_id, notification, reply_markup=reply_markup, parse_mode="HTML")
        elif message.photo:
            caption = header
            if message.caption:
                caption += f"<blockquote>{escape(message.caption)}</blockquote>"
            await bot.send_photo(reply_to_id, message.photo[-1].file_id, caption=caption, reply_markup=reply_markup, parse_mode="HTML")
        elif message.voice:
            await bot.send_message(reply_to_id, header + "🎙 <i>(Голосовое сообщение)</i>", reply_markup=reply_markup, parse_mode="HTML")
            await bot.send_voice(reply_to_id, message.voice.file_id)
        else:
            notification = header + f"<blockquote>{escape(message.text or 'Ответ отправлен')}</blockquote>"
            await bot.send_message(reply_to_id, notification, reply_markup=reply_markup, parse_mode="HTML")

        await message.answer("✅ <b>Ваш анонимный ответ отправлен!</b>", reply_markup=main_keyboard(), parse_mode="HTML")
    except Exception as e:
        print(f"Ошибка отправки ответа: {e}")
        await message.answer("❌ Не удалось отправить ответ.", reply_markup=main_keyboard(), parse_mode="HTML")

# 8. АДМИН-ПАНЕЛЬ + УНИВЕРСАЛЬНАЯ РАССЫЛКА (СТРОГО ДЛЯ ADMIN_ID)
@dp.message(Command("admin"))
async def admin_panel(message: types.Message):
    if message.from_user.id != ADMIN_ID or not ADMIN_ID:
        return
    users, messages, clicks = await get_global_admin_stats()
    text = (
        "👑 <b>Панель администратора</b>\n\n"
        f"👥 Всего пользователей: <b>{users}</b>\n"
        f"📩 Доставлено анонимок: <b>{messages}</b>\n"
        f"🔗 Всего кликов по ссылкам: <b>{clicks}</b>"
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Обновить статистику", callback_data="admin_refresh")],
        [InlineKeyboardButton(text="📢 Сделать рассылку всем", callback_data="admin_broadcast")]
    ])
    await message.answer(text, reply_markup=keyboard, parse_mode="HTML")

@dp.callback_query(F.data == "admin_refresh")
async def admin_refresh(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID or not ADMIN_ID:
        await callback.answer()
        return
    users, messages, clicks = await get_global_admin_stats()
    text = (
        "👑 <b>Панель администратора</b> (Обновлено!)\n\n"
        f"👥 Всего пользователей: <b>{users}</b>\n"
        f"📩 Доставлено анонимок: <b>{messages}</b>\n"
        f"🔗 Всего кликов по ссылкам: <b>{clicks}</b>"
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Обновить статистику", callback_data="admin_refresh")],
        [InlineKeyboardButton(text="📢 Сделать рассылку всем", callback_data="admin_broadcast")]
    ])
    await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")
    await callback.answer("Статистика обновлена!")

@dp.callback_query(F.data == "admin_broadcast")
async def admin_broadcast_start(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID or not ADMIN_ID:
        await callback.answer()
        return
    await state.set_state(BroadcastState.waiting_for_content)
    cancel_btn = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отменить рассылку", callback_data="admin_cancel_broadcast")]
    ])
    await callback.message.answer(
        "📢 <b>Режим рассылки</b>\n\n"
        "Отправьте сообщение, которое нужно разослать всем пользователям бота.\n\n"
        "<i>Поддерживается: текст с форматированием, фото с подписью или пересланное сообщение!</i>\n"
        "Для отмены нажмите кнопку ниже или отправьте /cancel",
        reply_markup=cancel_btn, parse_mode="HTML"
    )
    await callback.answer()

@dp.callback_query(F.data == "admin_cancel_broadcast")
async def admin_cancel_cb(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id == ADMIN_ID:
        await state.clear()
        await callback.message.delete()
        await callback.message.answer("❌ Рассылка отменена.")
        await callback.answer()

@dp.message(Command("cancel"), BroadcastState.waiting_for_content)
async def admin_broadcast_cancel(message: types.Message, state: FSMContext):
    if message.from_user.id == ADMIN_ID:
        await state.clear()
        await message.answer("❌ Рассылка отменена.")

@dp.message(BroadcastState.waiting_for_content)
async def admin_broadcast_process(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID or not ADMIN_ID:
        await state.clear()
        return
    await state.clear()
    users = await get_all_users()
    sent = 0
    blocked = 0
    status = await message.answer(f"⏳ Начинаю рассылку для <b>{len(users)}</b> пользователей…", parse_mode="HTML")
    for uid in users:
        try:
            await message.copy_to(chat_id=uid)
            sent += 1
            await asyncio.sleep(0.05)
        except Exception:
            blocked += 1
    await status.edit_text(
        f"✅ <b>Рассылка успешно завершена!</b>\n\n"
        f"📤 Всего пользователей: <b>{len(users)}</b>\n"
        f"🟢 Доставлено: <b>{sent}</b>\n"
        f"🔴 Заблокировали бота / недоступны: <b>{blocked}</b>",
        parse_mode="HTML"
    )

# 9. ВЕБ-СЕРВЕР 24/7 ДЛЯ RENDER
async def health(request: web.Request):
    return web.Response(text="Anon Bot is Running 24/7!")

async def main():
    await init_db()
    app = web.Application()
    app.router.add_get("/", health)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(app, "0.0.0.0", int(os.getenv("PORT", "8080"))).start()
    print("🚀 Анонимный бот успешно запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
