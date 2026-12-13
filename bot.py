import logging
import sqlite3
import asyncio
import time
import re
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties

# --- НАСТРОЙКИ ---
BOT_TOKEN = "9100541771:AAEjA6iWD1yQ46QtV6dJpBk8P2-D5dxtY-c"
MAIN_ADMIN_ID = 8616819410 

BAD_WORDS = [
    "хуй", "хуе", "хуи", "пизд", "бля", "ебан", "ебат", "ебал", 
    "сук", "мразь", "пидор", "гандон", "долбоеб", "залуп", "мудак"
]

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

CRITERIA_TEXT = (
    "<b>📋 Медиа критерии VPRAC:</b>\n\n"
    "<b>🔹 YouTube:</b> <b>300+ просмотров в среднем на каждом из последних 3 видео.</b>\n"
    "<b>🔹 YouTube Shorts и TikTok:</b> <b>15 000+ просмотров за последние 7 дней и от 5 видео по теме GTA V.</b>\n"
    "<b>🔹 Twitch и другие стриминговые платформы:</b> <b>20+ зрителей в среднем за 30 дней, последние 2 эфира в открытом доступе.</b>\n"
    "<b>🔹 Discord:</b> <b>2 000+ участников.</b>\n"
)

# --- БАЗА ДАННЫХ ---
def init_db():
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('''CREATE TABLE IF NOT EXISTS users (
                        id INTEGER PRIMARY KEY,
                        username TEXT,
                        status TEXT DEFAULT 'none',
                        is_admin INTEGER DEFAULT 0,
                        last_apply_time INTEGER DEFAULT 0
                    )''')
    conn.commit()
    conn.close()

def update_username(user_id, username):
    if not username: return
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('INSERT OR IGNORE INTO users (id) VALUES (?)', (user_id,))
    cursor.execute('UPDATE users SET username = ? WHERE id = ?', (username, user_id))
    conn.commit()
    conn.close()

def get_user_data(user_id):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('SELECT status, is_admin, last_apply_time FROM users WHERE id = ?', (user_id,))
    row = cursor.fetchone()
    conn.close()
    return row if row else ('none', 0, 0)

def get_id_by_username(username):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM users WHERE username = ? COLLATE NOCASE', (username,))
    row = cursor.fetchone()
    conn.close()
    return row[0] if row else None

def get_all_admins():
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM users WHERE is_admin = 1')
    rows = cursor.fetchall()
    conn.close()
    return [row[0] for row in rows]

def update_status(user_id, status):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('INSERT INTO users (id, status) VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET status = ?', (user_id, status, status))
    conn.commit()
    conn.close()

def update_last_apply(user_id):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    current_time = int(time.time())
    cursor.execute('UPDATE users SET last_apply_time = ? WHERE id = ?', (current_time, user_id))
    conn.commit()
    conn.close()

def make_admin(user_id):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('INSERT INTO users (id, is_admin) VALUES (?, 1) ON CONFLICT(id) DO UPDATE SET is_admin = 1', (user_id,))
    conn.commit()
    conn.close()

def remove_admin(user_id):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('UPDATE users SET is_admin = 0 WHERE id = ?', (user_id,))
    conn.commit()
    conn.close()

# --- СОСТОЯНИЯ (FSM) ---
class UserState(StatesGroup):
    waiting_for_proof = State()

class AdminState(StatesGroup):
    waiting_give_username = State()
    waiting_take_username = State()

# --- КЛАВИАТУРЫ ---
def get_main_keyboard(is_admin=False):
    kb = InlineKeyboardBuilder()
    kb.button(text="👋 Связь", callback_data="contact_admin")
    kb.button(text="📝 Подача заявки", callback_data="start_apply")
    
    if is_admin:
        kb.button(text="👑 Выдать админку", callback_data="btn_give_admin")
        kb.button(text="💀 Забрать админку", callback_data="btn_take_admin")
        
    kb.adjust(2 if not is_admin else 2, 1, 1) 
    return kb.as_markup()

# --- КОМАНДЫ ---
@dp.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    update_username(message.from_user.id, message.from_user.username)
    status, is_admin, _ = get_user_data(message.from_user.id)
    
    text = f"<b>Привет, {message.from_user.first_name}!</b>\n\n"
    
    if is_admin:
        text += "<b>👑 Админ-панель VPRAC</b>\n<b>Выбери действие ниже.</b>"
    else:
        text += CRITERIA_TEXT + "\n"
        if status == 'pending':
            text += "<b>⏳ Твоя заявка на рассмотрении. Ожидай.</b>"
        elif status == 'accepted':
            text += "<b>✅ Ты принят в VPRAC!</b>"
        elif status == 'rejected':
            text += "<b>❌ Твоя заявка отклонена. Можешь попробовать снова.</b>"
        else:
            text += "<b>Если соответствуешь критериям, жми «Подача заявки».</b>"
            
    await message.answer(text, reply_markup=get_main_keyboard(bool(is_admin)))

# --- ОБРАБОТКА КНОПОК МЕНЮ ---
@dp.callback_query(F.data == "contact_admin")
async def cb_contact_admin(callback: CallbackQuery):
    user_link = f"tg://user?id={callback.from_user.id}"
    text = (
        f"<b>📩 Запрос на связь!</b>\n\n"
        f"<b>👤 Юзер: @{callback.from_user.username}</b>\n"
        f"<b>🆔 ID: </b><code>{callback.from_user.id}</code>\n"
        f"<b>📛 Имя: {callback.from_user.first_name}</b>\n\n"
        f"<b>👇 Нажми на ссылку ниже, чтобы написать ему в ЛС:</b>\n"
        f"<a href='{user_link}'><b>Написать @{callback.from_user.username}</b></a>"
    )
            
    admins = get_all_admins()
    for admin_id in admins:
        try: await bot.send_message(admin_id, text, disable_web_page_preview=True)
        except: pass
        
    await callback.answer("✅ Запрос отправлен в ЛС админам. Ожидай ответа.", show_alert=True)

@dp.callback_query(F.data == "start_apply")
async def cb_start_apply(callback: CallbackQuery, state: FSMContext):
    status, is_admin, last_apply = get_user_data(callback.from_user.id)
    
    if status in ['pending', 'accepted']:
        await callback.answer("Ты уже подал заявку или уже принят.", show_alert=True)
        return
        
    current_time = int(time.time())
    time_passed = current_time - last_apply
    
    if time_passed < 60:
        remaining = 60 - time_passed
        await callback.answer(f"⏳ Подожди {remaining} сек. перед новой заявкой.", show_alert=True)
        return

    update_last_apply(callback.from_user.id)
    
    await callback.message.edit_text(
        "<b>📝 Отправь ссылки на свои медиа или прикрепи скриншоты статистики</b> (YouTube, TikTok, Twitch, Discord):\n\n"
        "<b>⚠️ Маты запрещены! Принимаются только сообщения со ссылками или фото.</b>\n\n"
        "<b><i>Чтобы отменить, напиши /cancel</i></b>"
    )
    await state.set_state(UserState.waiting_for_proof)
    await callback.answer()

@dp.message(UserState.waiting_for_proof)
async def process_proof(message: Message, state: FSMContext):
    # Если юзер пытается ввести команду, игнорируем
    if message.text and message.text.startswith('/'):
        return

    is_photo = False
    user_proof = ""

    # 1. Если это фото (скриншот)
    if message.photo:
        is_photo = True
        user_proof = "<b>Прикреплен скриншот</b>"
    
    # 2. Если это текст
    elif message.text:
        text_lower = message.text.lower()

        # Проверка на маты
        if any(word in text_lower for word in BAD_WORDS):
            await message.answer("<b>❌ Маты запрещены! Отправь заявку без нецензурной лексики.</b>")
            return

        # Проверка на наличие ссылок
        link_pattern = re.compile(r'(https?://|www\.|youtube\.com|youtu\.be|tiktok\.com|twitch\.tv|discord\.gg|discord\.com)')
        if not link_pattern.search(text_lower):
            await message.answer("<b>❌ Нужны ссылки или фото! Отправь сообщение со ссылками или прикрепи скриншот.</b>")
            return
        
        user_proof = f"<b>{message.text}</b>"
    
    # 3. Если отправили хуйню (стикер, кружок, гифку)
    else:
        await message.answer("<b>❌ Принимаются только текстовые ссылки или скриншоты!</b>")
        return

    # Если проверки пройдены, принимаем заявку
    update_status(message.from_user.id, 'pending')
    await state.clear()
    
    await message.answer("<b>✅ Заявка отправлена на рассмотрение. Ожидай.</b>", reply_markup=get_main_keyboard(False))
    
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Принять", callback_data=f"accept_{message.from_user.id}")
    kb.button(text="❌ Отклонить", callback_data=f"reject_{message.from_user.id}")
    kb.adjust(2)
    
    user_link = f"tg://user?id={message.from_user.id}"
    admin_text = (
        f"<b>🔔 Новая заявка в VPRAC!</b>\n\n"
        f"<b>👤 От: @{message.from_user.username} (ID: </b><code>{message.from_user.id}</code><b>)</b>\n"
        f"<a href='{user_link}'><b>Написать в ЛС</b></a>\n\n"
        f"<b>📋 Доказательства:</b>\n"
        f"{user_proof}"
    )
    
    admins = get_all_admins()
    for admin_id in admins:
        try:
            if is_photo:
                # Если скриншот, отправляем как фото с подписью
                await bot.send_photo(admin_id, photo=message.photo[-1].file_id, caption=admin_text, reply_markup=kb.as_markup())
            else:
                # Если текст, отправляем как обычное сообщение
                await bot.send_message(admin_id, admin_text, reply_markup=kb.as_markup(), disable_web_page_preview=True)
        except: pass

# --- ОБРАБОТКА КНОПОК ВЫДАЧИ/СНЯТИЯ АДМИНКИ ---
@dp.callback_query(F.data == "btn_give_admin")
async def cb_btn_give_admin(callback: CallbackQuery, state: FSMContext):
    _, is_admin, _ = get_user_data(callback.from_user.id)
    if not is_admin: return
    
    await callback.message.answer("<b>Введи юзернейм (без @), кому выдать админку:</b>\n\n<b><i>Напиши /cancel чтобы отменить.</i></b>")
    await state.set_state(AdminState.waiting_give_username)
    await callback.answer()

@dp.callback_query(F.data == "btn_take_admin")
async def cb_btn_take_admin(callback: CallbackQuery, state: FSMContext):
    _, is_admin, _ = get_user_data(callback.from_user.id)
    if not is_admin: return
    
    await callback.message.answer("<b>Введи юзернейм (без @), у кого забрать админку:</b>\n\n<b><i>Напиши /cancel чтобы отменить.</i></b>")
    await state.set_state(AdminState.waiting_take_username)
    await callback.answer()

@dp.message(AdminState.waiting_give_username)
async def process_give_admin(message: Message, state: FSMContext):
    if message.text.startswith('/'): return
    username = message.text.replace('@', '').strip()
    target_id = get_id_by_username(username)
    
    if target_id:
        make_admin(target_id)
        await message.answer(f"<b>✅ @{username} теперь админ.</b>", reply_markup=get_main_keyboard(True))
        try: await bot.send_message(target_id, "<b>👑 Тебе выдали админку!</b>", reply_markup=get_main_keyboard(True))
        except: pass
    else:
        await message.answer(f"<b>❌ @{username} не найден.</b>", reply_markup=get_main_keyboard(True))
    await state.clear()

@dp.message(AdminState.waiting_take_username)
async def process_take_admin(message: Message, state: FSMContext):
    if message.text.startswith('/'): return
    username = message.text.replace('@', '').strip()
    target_id = get_id_by_username(username)
    
    if target_id:
        if target_id == MAIN_ADMIN_ID:
            await message.answer("<b>❌ Нельзя забрать у главного.</b>", reply_markup=get_main_keyboard(True))
        else:
            remove_admin(target_id)
            await message.answer(f"<b>✅ У @{username} забрали админку.</b>", reply_markup=get_main_keyboard(True))
            try: await bot.send_message(target_id, "<b>❌ Твои права сняты.</b>", reply_markup=get_main_keyboard(False))
            except: pass
    else:
        await message.answer(f"<b>❌ @{username} не найден.</b>", reply_markup=get_main_keyboard(True))
    await state.clear()

@dp.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    await state.clear()
    _, is_admin, _ = get_user_data(message.from_user.id)
    await message.answer("<b>Действие отменено.</b>", reply_markup=get_main_keyboard(bool(is_admin)))

# --- ОБРАБОТКА ЗАЯВОК ---
@dp.callback_query(F.data.startswith('accept_') | F.data.startswith('reject_'))
async def process_decision(callback: CallbackQuery):
    _, is_admin, _ = get_user_data(callback.from_user.id)
    if not is_admin:
        await callback.answer("❌ Нет прав.", show_alert=True)
        return

    action, user_id = callback.data.split('_')
    user_id = int(user_id)
    
    if action == 'accept':
        update_status(user_id, 'accepted')
        await callback.message.edit_caption(caption=callback.message.caption + f"\n\n<b>✅ ПРИНЯТ (@{callback.from_user.username})</b>") if callback.message.photo else await callback.message.edit_text(callback.message.text + f"\n\n<b>✅ ПРИНЯТ (@{callback.from_user.username})</b>")
        try: await bot.send_message(user_id, "<b>🎉 Твоя заявка одобрена!</b>")
        except: pass
    else:
        update_status(user_id, 'rejected')
        await callback.message.edit_caption(caption=callback.message.caption + f"\n\n<b>❌ ОТКЛОНЕН (@{callback.from_user.username})</b>") if callback.message.photo else await callback.message.edit_text(callback.message.text + f"\n\n<b>❌ ОТКЛОНЕН (@{callback.from_user.username})</b>")
        try: await bot.send_message(user_id, "<b>😔 Заявка отклонена. Попробуй позже.</b>")
        except: pass
    
    await callback.answer()

# --- ЗАПУСК ---
async def main():
    logging.basicConfig(level=logging.INFO)
    init_db()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())