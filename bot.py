import logging
import sqlite3
import asyncio
import time
import re
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, ReplyKeyboardMarkup, KeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties

# --- НАСТРОЙКИ ---
BOT_TOKEN = "9100541771:AAEjA6iWD1yQ46QtV6dJpBk8P2-D5dxtY-c"
OWNER_IDS = [8616819410, 5003432947] # ТЫ И НОВЫЙ ВЛАДЕЛЕЦ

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
                        first_name TEXT,
                        status TEXT DEFAULT 'none',
                        role INTEGER DEFAULT 0,
                        last_apply_time INTEGER DEFAULT 0
                    )''')
    cursor.execute('''CREATE TABLE IF NOT EXISTS app_msgs (
                        app_id INTEGER,
                        admin_id INTEGER,
                        msg_id INTEGER,
                        PRIMARY KEY (app_id, admin_id)
                    )''')
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN role INTEGER DEFAULT 0")
        cursor.execute("ALTER TABLE users ADD COLUMN first_name TEXT")
    except sqlite3.OperationalError:
        pass 
    conn.commit()
    conn.close()

def save_app_msg(app_id, admin_id, msg_id):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('INSERT OR REPLACE INTO app_msgs (app_id, admin_id, msg_id) VALUES (?, ?, ?)', (app_id, admin_id, msg_id))
    conn.commit()
    conn.close()

def get_app_msgs(app_id):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('SELECT admin_id, msg_id FROM app_msgs WHERE app_id = ?', (app_id,))
    rows = cursor.fetchall()
    conn.close()
    return rows

def delete_app_msgs(app_id):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('DELETE FROM app_msgs WHERE app_id = ?', (app_id,))
    conn.commit()
    conn.close()

def get_role(user_id):
    if user_id in OWNER_IDS:
        return 3
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('SELECT role FROM users WHERE id = ?', (user_id,))
    row = cursor.fetchone()
    conn.close()
    return row[0] if row else 0

def update_user_info(user_id, username, first_name):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('INSERT OR IGNORE INTO users (id) VALUES (?)', (user_id,))
    cursor.execute('UPDATE users SET username = ?, first_name = ? WHERE id = ?', (username, first_name, user_id))
    conn.commit()
    conn.close()

def get_user_data(user_id):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('SELECT status, last_apply_time, username, first_name FROM users WHERE id = ?', (user_id,))
    row = cursor.fetchone()
    conn.close()
    return row if row else ('none', 0, 'unknown', 'unknown')

def get_id_by_username(username):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM users WHERE username = ? COLLATE NOCASE', (username,))
    row = cursor.fetchone()
    conn.close()
    return row[0] if row else None

def get_all_admins_list():
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id, username, first_name, role FROM users WHERE role >= 1')
    rows = cursor.fetchall()
    conn.close()
    admins = [{'id': r[0], 'username': r[1], 'first_name': r[2], 'role': r[3]} for r in rows]
    for owner_id in OWNER_IDS:
        if not any(a['id'] == owner_id for a in admins):
            admins.append({'id': owner_id, 'username': "owner", 'first_name': "Владелец", 'role': 3})
    return admins

def get_all_admins_ids():
    return [a['id'] for a in get_all_admins_list()]

def update_status(user_id, status):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('INSERT INTO users (id, status) VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET status = ?', (user_id, status, status))
    conn.commit()
    conn.close()

def update_last_apply(user_id):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('UPDATE users SET last_apply_time = ? WHERE id = ?', (int(time.time()), user_id))
    conn.commit()
    conn.close()

def set_role(user_id, role):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('INSERT INTO users (id, role) VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET role = ?', (user_id, role, role))
    conn.commit()
    conn.close()

# --- ЛОГИРОВАНИЕ ВЛАДЕЛЬЦАМ ---
async def log_to_owner(action_text):
    for owner_id in OWNER_IDS:
        try:
            await bot.send_message(owner_id, f"<b>🕵️ ЛОГ ДЕЙСТВИЙ:</b>\n\n{action_text}")
        except Exception:
            pass

# --- СОСТОЯНИЯ (FSM) ---
class UserState(StatesGroup):
    waiting_for_proof = State()

class AdminState(StatesGroup):
    waiting_give_admin = State()
    waiting_make_deputy = State()
    waiting_bot_name = State()
    waiting_bot_desc = State()
    waiting_bot_short_desc = State()

# --- КЛАВИАТУРЫ ---
def get_main_menu_keyboard(is_admin=False):
    kb = [
        [KeyboardButton(text="👋 Связь"), KeyboardButton(text="📝 Подача заявки")]
    ]
    if is_admin:
        kb.append([KeyboardButton(text="👑 Админ-панель")])
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True, input_field_placeholder="Выбери действие...")

def get_admin_keyboard(role):
    kb = [[KeyboardButton(text="👑 Выдать админку")]]
    if role >= 2:
        kb.append([KeyboardButton(text="💀 Забрать админку")])
    if role == 3:
        kb.append([KeyboardButton(text="⭐ Назначить Зама")])
        kb.append([KeyboardButton(text="⚙️ Настройки бота")])
    kb.append([KeyboardButton(text="⬅️ В главное меню")])
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)

def get_bot_settings_keyboard():
    kb = [
        [KeyboardButton(text="📝 Изменить имя")],
        [KeyboardButton(text="📄 Изменить описание")],
        [KeyboardButton(text="📑 Изменить краткое описание")],
        [KeyboardButton(text="⬅️ Назад в админ-панель")]
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)

# --- КОМАНДЫ ---
@dp.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    update_user_info(message.from_user.id, message.from_user.username, message.from_user.first_name)
    status, _, _, _ = get_user_data(message.from_user.id)
    role = get_role(message.from_user.id)
    
    text = f"<b>Привет, {message.from_user.first_name}!</b>\n\n<b>👋 Главное меню VPRAC</b>\n\n" + CRITERIA_TEXT + "\n"
    
    if status == 'pending':
        text += "<b>⏳ Твоя заявка на рассмотрении. Ожидай.</b>"
    elif status == 'accepted':
        text += "<b>✅ Ты принят в VPRAC!</b>"
    elif status == 'rejected':
        text += "<b>❌ Твоя заявка отклонена. Можешь попробовать снова.</b>"
    else:
        text += "<b>Выбери действие на панели ниже.</b>"

    await message.answer(text, reply_markup=get_main_menu_keyboard(role >= 1))

@dp.message(F.text == "⬅️ В главное меню")
async def back_to_menu(message: Message, state: FSMContext):
    await state.clear()
    role = get_role(message.from_user.id)
    status, _, _, _ = get_user_data(message.from_user.id)
    
    text = "<b>👋 Главное меню VPRAC</b>\n\n" + CRITERIA_TEXT + "\n"
    if status == 'pending': text += "<b>⏳ Твоя заявка на рассмотрении. Ожидай.</b>"
    elif status == 'accepted': text += "<b>✅ Ты принят в VPRAC!</b>"
    elif status == 'rejected': text += "<b>❌ Твоя заявка отклонена.</b>"
    else: text += "<b>Выбери действие на панели ниже.</b>"
    
    await message.answer(text, reply_markup=get_main_menu_keyboard(role >= 1))

# --- АДМИН ПАНЕЛЬ ---
@dp.message(F.text == "👑 Админ-панель")
async def cmd_admin(message: Message):
    role = get_role(message.from_user.id)
    if role < 1:
        await message.answer("<b>❌ У тебя нет доступа.</b>")
        return
    await message.answer("<b>👑 Админ-панель VPRAC</b>\n<b>Выбери действие на клавиатуре:</b>", reply_markup=get_admin_keyboard(role))

# --- НАСТРОЙКИ БОТА (ТОЛЬКО ДЛЯ ВЛАДЕЛЬЦЕВ) ---
@dp.message(F.text == "⚙️ Настройки бота")
async def bot_settings(message: Message):
    if message.from_user.id not in OWNER_IDS: return
    await message.answer("<b>⚙️ Настройки бота</b>\n\n<i>⚠️ Сменить аватарку можно только через @BotFather. API Телеграма это запрещает.</i>", reply_markup=get_bot_settings_keyboard())

@dp.message(F.text == "⬅️ Назад в админ-панель")
async def back_to_admin(message: Message):
    role = get_role(message.from_user.id)
    await message.answer("<b>👑 Админ-панель VPRAC</b>", reply_markup=get_admin_keyboard(role))

@dp.message(F.text == "📝 Изменить имя")
async def ask_bot_name(message: Message, state: FSMContext):
    if message.from_user.id not in OWNER_IDS: return
    await message.answer("<b>Введи новое имя для бота:</b>\n<i>(Можно отменить /cancel)</i>")
    await state.set_state(AdminState.waiting_bot_name)

@dp.message(AdminState.waiting_bot_name)
async def set_bot_name(message: Message, state: FSMContext):
    if message.text.startswith('/'): return
    try:
        await bot.set_my_name(name=message.text)
        await message.answer(f"<b>✅ Имя бота изменено на:</b> {message.text}", reply_markup=get_bot_settings_keyboard())
        await log_to_owner(f"⚙️ Владелец @{message.from_user.username} изменил имя бота на '{message.text}'.")
    except Exception as e:
        await message.answer(f"<b>❌ Ошибка (Телеграм разрешает менять имя раз в сутки):</b>\n{e}")
    await state.clear()

@dp.message(F.text == "📄 Изменить описание")
async def ask_bot_desc(message: Message, state: FSMContext):
    if message.from_user.id not in OWNER_IDS: return
    await message.answer("<b>Введи новое описание для бота:</b>\n<i>(Можно отменить /cancel)</i>")
    await state.set_state(AdminState.waiting_bot_desc)

@dp.message(AdminState.waiting_bot_desc)
async def set_bot_desc(message: Message, state: FSMContext):
    if message.text.startswith('/'): return
    try:
        await bot.set_my_description(description=message.text)
        await message.answer(f"<b>✅ Описание бота изменено!</b>", reply_markup=get_bot_settings_keyboard())
        await log_to_owner(f"⚙️ Владелец @{message.from_user.username} изменил описание бота.")
    except Exception as e:
        await message.answer(f"<b>❌ Ошибка:</b>\n{e}")
    await state.clear()

@dp.message(F.text == "📑 Изменить краткое описание")
async def ask_bot_short_desc(message: Message, state: FSMContext):
    if message.from_user.id not in OWNER_IDS: return
    await message.answer("<b>Введи новое краткое описание (до 120 символов):</b>\n<i>(Можно отменить /cancel)</i>")
    await state.set_state(AdminState.waiting_bot_short_desc)

@dp.message(AdminState.waiting_bot_short_desc)
async def set_bot_short_desc(message: Message, state: FSMContext):
    if message.text.startswith('/'): return
    try:
        await bot.set_my_short_description(short_description=message.text)
        await message.answer(f"<b>✅ Краткое описание изменено!</b>", reply_markup=get_bot_settings_keyboard())
        await log_to_owner(f"⚙️ Владелец @{message.from_user.username} изменил краткое описание бота.")
    except Exception as e:
        await message.answer(f"<b>❌ Ошибка:</b>\n{e}")
    await state.clear()

# --- ПОЛЬЗОВАТЕЛЬСКИЕ ДЕЙСТВИЯ ---
@dp.message(F.text == "👋 Связь")
async def msg_contact_admin(message: Message):
    user_link = f"tg://user?id={message.from_user.id}"
    display_name = f"@{message.from_user.username}" if message.from_user.username else message.from_user.first_name
    text = (
        f"<b>📩 Запрос на связь!</b>\n\n"
        f"<b>👤 {display_name} (ID: </b><code>{message.from_user.id}</code><b>)</b>\n"
        f"<a href='{user_link}'><b>Написать в ЛС</b></a>"
    )
    for admin_id in get_all_admins_ids():
        try: await bot.send_message(admin_id, text, disable_web_page_preview=True)
        except: pass
    await message.answer("✅ Запрос отправлен админам.")

@dp.message(F.text == "📝 Подача заявки")
async def msg_start_apply(message: Message, state: FSMContext):
    status, last_apply, _, _ = get_user_data(message.from_user.id)
    if status in ['pending', 'accepted']:
        await message.answer("Ты уже подал заявку или уже принят.")
        return
    current_time = int(time.time())
    if current_time - last_apply < 60:
        await message.answer(f"⏳ Подожди {60 - (current_time - last_apply)} сек.")
        return

    update_last_apply(message.from_user.id)
    await message.answer(
        "<b>📝 Отправь ссылки на медиа или прикрепи скриншоты:</b>\n\n"
        "<b>⚠️ Маты запрещены! Только ссылки или фото.</b>\n\n"
        "<b><i>Отмена: /cancel</i></b>"
    )
    await state.set_state(UserState.waiting_for_proof)

@dp.message(UserState.waiting_for_proof)
async def process_proof(message: Message, state: FSMContext):
    if message.text and message.text.startswith('/'): return
    is_photo = False
    user_proof = ""

    if message.photo:
        is_photo = True
        user_proof = "<b>Прикреплен скриншот</b>"
    elif message.text:
        text_lower = message.text.lower()
        if any(word in text_lower for word in BAD_WORDS):
            await message.answer("<b>❌ Маты запрещены!</b>")
            return
        link_pattern = re.compile(r'(https?://|www\.|youtube\.com|youtu\.be|tiktok\.com|twitch\.tv|discord\.gg|discord\.com)')
        if not link_pattern.search(text_lower):
            await message.answer("<b>❌ Нужны ссылки или фото!</b>")
            return
        user_proof = f"<b>{message.text}</b>"
    else:
        await message.answer("<b>❌ Только текст или скриншот!</b>")
        return

    update_status(message.from_user.id, 'pending')
    update_user_info(message.from_user.id, message.from_user.username, message.from_user.first_name)
    await state.clear()
    role = get_role(message.from_user.id)
    
    await message.answer("<b>✅ Заявка отправлена на рассмотрение.</b>", reply_markup=get_main_menu_keyboard(role >= 1))
    
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Принять", callback_data=f"accept_{message.from_user.id}")
    kb.button(text="❌ Отклонить", callback_data=f"reject_{message.from_user.id}")
    kb.adjust(2)
    
    display_name = f"@{message.from_user.username}" if message.from_user.username else message.from_user.first_name
    user_link = f"tg://user?id={message.from_user.id}"
    
    admin_text = (
        f"<b>🔔 Новая заявка!</b>\n\n"
        f"<b>👤 {display_name} (ID: </b><code>{message.from_user.id}</code><b>)</b>\n"
        f"<a href='{user_link}'><b>Написать в ЛС</b></a>\n\n"
        f"<b>📋 Доказательства:</b>\n{user_proof}"
    )
    
    for admin_id in get_all_admins_ids():
        try:
            if is_photo:
                msg = await bot.send_photo(admin_id, photo=message.photo[-1].file_id, caption=admin_text, reply_markup=kb.as_markup())
            else:
                msg = await bot.send_message(admin_id, admin_text, reply_markup=kb.as_markup(), disable_web_page_preview=True)
            save_app_msg(message.from_user.id, admin_id, msg.message_id)
        except: pass

# --- РЕШЕНИЕ ПО ЗАЯВКЕ ---
@dp.callback_query(F.data.startswith('accept_') | F.data.startswith('reject_'))
async def process_decision(callback: CallbackQuery):
    if get_role(callback.from_user.id) < 1:
        await callback.answer("❌ Нет прав.", show_alert=True)
        return
        
    action, user_id = callback.data.split('_')
    user_id = int(user_id)
    
    _, _, target_username, target_first_name = get_user_data(user_id)
    
    if target_username and target_username != 'None':
        target_name = f"@{target_username}"
    elif target_first_name and target_first_name != 'unknown':
        target_name = target_first_name
    else:
        target_name = "Скрытый профиль"
        
    admin_username = f"@{callback.from_user.username}" if callback.from_user.username else callback.from_user.first_name
    
    if action == 'accept':
        update_status(user_id, 'accepted')
        action_text = "✅ <b>ПРИНЯТА</b>"
        user_text = "<b>🎉 Твоя заявка одобрена!</b>\n<b>Ожидай админа. А пока изучи правила:</b>\nhttps://vpracgta.com/rules"
        log_text = f"👑 Админ {admin_username} <b>ПРИНЯЛ</b> заявку от {target_name} (ID: <code>{user_id}</code>)."
    else:
        update_status(user_id, 'rejected')
        action_text = "❌ <b>ОТКЛОНЕНА</b>"
        user_text = "<b>😔 Твоя заявка отклонена.</b>\n<b>Ты сможешь подать новую через минуту.</b>"
        log_text = f"💀 Админ {admin_username} <b>ОТКЛОНИЛ</b> заявку от {target_name} (ID: <code>{user_id}</code>)."
    
    msgs = get_app_msgs(user_id)
    for admin_id, msg_id in msgs:
        if admin_id == callback.from_user.id:
            new_text = (callback.message.caption or callback.message.text) + f"\n\n{action_text} <b>(Вы)</b>"
            try:
                if callback.message.photo:
                    await bot.edit_message_caption(chat_id=admin_id, message_id=msg_id, caption=new_text, reply_markup=None)
                else:
                    await bot.edit_message_text(chat_id=admin_id, message_id=msg_id, text=new_text, reply_markup=None)
            except: pass
        else:
            try: await bot.delete_message(chat_id=admin_id, message_id=msg_id)
            except: pass
            
    delete_app_msgs(user_id)
        
    try: await bot.send_message(user_id, user_text, disable_web_page_preview=True)
    except: pass
    
    await log_to_owner(log_text)
    await callback.answer("✅ Заявка обработана.")

# --- АДМИН-ПАНЕЛЬ ---
@dp.message(F.text == "👑 Выдать админку")
async def msg_btn_give_admin(message: Message, state: FSMContext):
    if get_role(message.from_user.id) < 1: return
    await message.answer("<b>Введи юзернейм (без @):</b>\n<b><i>/cancel для отмены</i></b>")
    await state.set_state(AdminState.waiting_give_admin)

@dp.message(F.text == "⭐ Назначить Зама")
async def msg_btn_make_deputy(message: Message, state: FSMContext):
    if get_role(message.from_user.id) < 3: return 
    await message.answer("<b>Введи юзернейм для Зама (без @):</b>\n<b><i>/cancel для отмены</i></b>")
    await state.set_state(AdminState.waiting_make_deputy)

@dp.message(F.text == "💀 Забрать админку")
async def msg_btn_take_admin(message: Message):
    giver_role = get_role(message.from_user.id)
    if giver_role < 2: return 
    
    admins = get_all_admins_list()
    if len(admins) <= len(OWNER_IDS):
        await message.answer("<b>❌ Нет других админов.</b>")
        return

    kb = InlineKeyboardBuilder()
    for admin in admins:
        if admin['id'] in OWNER_IDS: continue
        if giver_role == 2 and admin['role'] >= 2: continue 
        
        uname = f"@{admin['username']}" if admin['username'] else admin['first_name']
        role_prefix = "⭐ " if admin['role'] == 2 else "🛡 "
        kb.button(text=f"{role_prefix}{uname}", callback_data=f"revoke_{admin['id']}")
    
    kb.button(text="❌ Отмена", callback_data="cancel_revoke")
    kb.adjust(1)
    await message.answer("<b>Выбери, у кого забрать админку:</b>", reply_markup=kb.as_markup())

@dp.callback_query(F.data.startswith('revoke_'))
async def cb_revoke_admin(callback: CallbackQuery):
    giver_role = get_role(callback.from_user.id)
    target_id = int(callback.data.split('_')[1])
    
    if target_id in OWNER_IDS or (get_role(target_id) == 2 and giver_role != 3):
        await callback.answer("❌ Нельзя забрать.", show_alert=True)
        return
        
    set_role(target_id, 0)
    try: await callback.message.delete()
    except: pass
    
    await callback.message.answer(f"<b>✅ Права пользователя (ID: <code>{target_id}</code>) сняты.</b>")
    try: await bot.send_message(target_id, "<b>❌ Твои права сняты.</b>")
    except: pass
    
    admin_username = f"@{callback.from_user.username}" if callback.from_user.username else callback.from_user.first_name
    await log_to_owner(f"💀 Админ {admin_username} <b>СНЯЛ АДМИНКУ</b> с пользователя ID: <code>{target_id}</code>.")
    await callback.answer()

@dp.callback_query(F.data == "cancel_revoke")
async def cb_cancel_revoke(callback: CallbackQuery):
    await callback.message.delete()
    await callback.answer()

@dp.message(AdminState.waiting_give_admin)
async def process_give_admin(message: Message, state: FSMContext):
    if message.text.startswith('/'): return
    target_id = get_id_by_username(message.text.replace('@', '').strip())
    if target_id:
        if get_role(target_id) < 1: set_role(target_id, 1)
        await message.answer(f"<b>✅ @{message.text} теперь админ.</b>", reply_markup=get_admin_keyboard(get_role(message.from_user.id)))
        try: await bot.send_message(target_id, "<b>👑 Тебе выдали админку!</b>")
        except: pass
        
        admin_username = f"@{message.from_user.username}" if message.from_user.username else message.from_user.first_name
        await log_to_owner(f"👑 Админ {admin_username} <b>ВЫДАЛ АДМИНКУ</b> пользователю @{message.text} (ID: <code>{target_id}</code>).")
    else: await message.answer(f"<b>❌ @{message.text} не найден.</b>")
    await state.clear()

@dp.message(AdminState.waiting_make_deputy)
async def process_make_deputy(message: Message, state: FSMContext):
    if message.text.startswith('/'): return
    target_id = get_id_by_username(message.text.replace('@', '').strip())
    if target_id:
        set_role(target_id, 2)
        await message.answer(f"<b>⭐ @{message.text} теперь Зам Владельца.</b>", reply_markup=get_admin_keyboard(get_role(message.from_user.id)))
        try: await bot.send_message(target_id, "<b>⭐ Тебя назначили Замом Владельца!</b>")
        except: pass
        
        admin_username = f"@{message.from_user.username}" if message.from_user.username else message.from_user.first_name
        await log_to_owner(f"⭐ Владелец {admin_username} <b>НАЗНАЧИЛ ЗАМА</b>: @{message.text} (ID: <code>{target_id}</code>).")
    else: await message.answer(f"<b>❌ @{message.text} не найден.</b>")
    await state.clear()

@dp.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    await state.clear()
    role = get_role(message.from_user.id)
    if role >= 1:
        await message.answer("<b>Отменено.</b>", reply_markup=get_admin_keyboard(role))
    else:
        await message.answer("<b>Отменено.</b>", reply_markup=get_main_menu_keyboard(role >= 1))

async def main():
    logging.basicConfig(level=logging.INFO)
    init_db()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
