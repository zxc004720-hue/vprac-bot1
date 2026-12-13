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
                        role INTEGER DEFAULT 0,
                        last_apply_time INTEGER DEFAULT 0
                    )''')
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN role INTEGER DEFAULT 0")
        cursor.execute("UPDATE users SET role = 1 WHERE is_admin = 1")
    except sqlite3.OperationalError:
        pass 
        
    conn.commit()
    conn.close()

def get_role(user_id):
    if user_id == MAIN_ADMIN_ID:
        return 3
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('SELECT role FROM users WHERE id = ?', (user_id,))
    row = cursor.fetchone()
    conn.close()
    return row[0] if row else 0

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
    cursor.execute('SELECT status, last_apply_time FROM users WHERE id = ?', (user_id,))
    row = cursor.fetchone()
    conn.close()
    return row if row else ('none', 0)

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
    cursor.execute('SELECT id, username, role FROM users WHERE role >= 1')
    rows = cursor.fetchall()
    conn.close()
    
    admins = []
    for row in rows:
        admins.append({'id': row[0], 'username': row[1], 'role': row[2]})
    
    # Добавляем главного админа, если его нет в базе
    if not any(a['id'] == MAIN_ADMIN_ID for a in admins):
        admins.append({'id': MAIN_ADMIN_ID, 'username': "Главный Владелец", 'role': 3})
        
    return admins

def get_all_admins_ids():
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM users WHERE role >= 1')
    rows = cursor.fetchall()
    conn.close()
    admins = [row[0] for row in rows]
    if MAIN_ADMIN_ID not in admins:
        admins.append(MAIN_ADMIN_ID)
    return admins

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

def set_role(user_id, role):
    conn = sqlite3.connect('vprac.db')
    cursor = conn.cursor()
    cursor.execute('INSERT INTO users (id, role) VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET role = ?', (user_id, role, role))
    conn.commit()
    conn.close()

# --- СОСТОЯНИЯ (FSM) ---
class UserState(StatesGroup):
    waiting_for_proof = State()

class AdminState(StatesGroup):
    waiting_give_admin = State()
    waiting_make_deputy = State()

# --- КЛАВИАТУРЫ ---
def get_main_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="👋 Связь", callback_data="contact_admin")
    kb.button(text="📝 Подача заявки", callback_data="start_apply")
    kb.adjust(2) 
    return kb.as_markup()

def get_admin_keyboard(role):
    kb = InlineKeyboardBuilder()
    kb.button(text="👑 Выдать админку", callback_data="btn_give_admin")
    
    if role >= 2:
        kb.button(text="💀 Забрать админку", callback_data="btn_take_admin")
    if role == 3:
        kb.button(text="⭐ Назначить Зама", callback_data="btn_make_deputy")
        
    kb.adjust(1)
    return kb.as_markup()

# --- КОМАНДЫ ---
@dp.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    update_username(message.from_user.id, message.from_user.username)
    status, _ = get_user_data(message.from_user.id)
    role = get_role(message.from_user.id)
    
    text = f"<b>Привет, {message.from_user.first_name}!</b>\n\n"
    if role >= 1:
        text += "<b>👑 Ты админ. Жми /admin для открытия панели.</b>\n\n"
    
    text += CRITERIA_TEXT + "\n"
    
    if status == 'pending':
        text += "<b>⏳ Твоя заявка на рассмотрении. Ожидай.</b>"
    elif status == 'accepted':
        text += "<b>✅ Ты принят в VPRAC!</b>"
    elif status == 'rejected':
        text += "<b>❌ Твоя заявка отклонена. Можешь попробовать снова.</b>"
    else:
        text += "<b>Если соответствуешь критериям, жми «Подача заявки».</b>"
        
    await message.answer(text, reply_markup=get_main_keyboard())

@dp.message(Command("admin"))
async def cmd_admin(message: Message):
    role = get_role(message.from_user.id)
    if role < 1:
        await message.answer("<b>❌ У тебя нет доступа к админ-панели.</b>")
        return
        
    await message.answer("<b>👑 Админ-панель VPRAC</b>\n<b>Выбери действие:</b>", reply_markup=get_admin_keyboard(role))

# --- ОСТАЛЬНОЙ КОД ---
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
    admins = get_all_admins_ids()
    for admin_id in admins:
        try: await bot.send_message(admin_id, text, disable_web_page_preview=True)
        except: pass
    await callback.answer("✅ Запрос отправлен в ЛС админам. Ожидай ответа.", show_alert=True)

@dp.callback_query(F.data == "start_apply")
async def cb_start_apply(callback: CallbackQuery, state: FSMContext):
    status, last_apply = get_user_data(callback.from_user.id)
    if status in ['pending', 'accepted']:
        await callback.answer("Ты уже подал заявку или уже принят.", show_alert=True)
        return
    current_time = int(time.time())
    if current_time - last_apply < 60:
        await callback.answer(f"⏳ Подожди {60 - (current_time - last_apply)} сек.", show_alert=True)
        return

    update_last_apply(callback.from_user.id)
    await callback.message.edit_text(
        "<b>📝 Отправь ссылки на медиа или прикрепи скриншоты статистики:</b>\n\n"
        "<b>⚠️ Маты запрещены! Принимаются только ссылки или фото.</b>\n\n"
        "<b><i>Отмена: /cancel</i></b>"
    )
    await state.set_state(UserState.waiting_for_proof)
    await callback.answer()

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
    await state.clear()
    await message.answer("<b>✅ Заявка отправлена на рассмотрение.</b>", reply_markup=get_main_keyboard())
    
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Принять", callback_data=f"accept_{message.from_user.id}")
    kb.button(text="❌ Отклонить", callback_data=f"reject_{message.from_user.id}")
    kb.adjust(2)
    
    user_link = f"tg://user?id={message.from_user.id}"
    admin_text = (
        f"<b>🔔 Новая заявка!</b>\n\n"
        f"<b>👤 @{message.from_user.username} (ID: </b><code>{message.from_user.id}</code><b>)</b>\n"
        f"<a href='{user_link}'><b>Написать в ЛС</b></a>\n\n"
        f"<b>📋 Доказательства:</b>\n{user_proof}"
    )
    
    for admin_id in get_all_admins_ids():
        try:
            if is_photo:
                await bot.send_photo(admin_id, photo=message.photo[-1].file_id, caption=admin_text, reply_markup=kb.as_markup())
            else:
                await bot.send_message(admin_id, admin_text, reply_markup=kb.as_markup(), disable_web_page_preview=True)
        except: pass

# --- ВЫДАЧА / СНЯТИЕ / НАЗНАЧЕНИЕ ---
@dp.callback_query(F.data == "btn_give_admin")
async def cb_btn_give_admin(callback: CallbackQuery, state: FSMContext):
    if get_role(callback.from_user.id) < 1: return
    await callback.message.answer("<b>Введи юзернейм (без @), кому выдать админку:</b>\n<b><i>/cancel для отмены</i></b>")
    await state.set_state(AdminState.waiting_give_admin)
    await callback.answer()

@dp.callback_query(F.data == "btn_make_deputy")
async def cb_btn_make_deputy(callback: CallbackQuery, state: FSMContext):
    if get_role(callback.from_user.id) < 3: return 
    await callback.message.answer("<b>Введи юзернейм для назначения Замом (без @):</b>\n<b><i>/cancel для отмены</i></b>")
    await state.set_state(AdminState.waiting_make_deputy)
    await callback.answer()

# --- СПИСОК АДМИНОВ ДЛЯ СНЯТИЯ ---
@dp.callback_query(F.data == "btn_take_admin")
async def cb_btn_take_admin(callback: CallbackQuery):
    giver_role = get_role(callback.from_user.id)
    if giver_role < 2: return 
    
    admins = get_all_admins_list()
    
    # Если есть только владелец (которого нельзя снять), выдаем заглушку
    if len(admins) == 1 and admins[0]['id'] == MAIN_ADMIN_ID:
        await callback.message.answer("<b>❌ Нет других админов, у кого можно снять права.</b>")
        await callback.answer()
        return

    kb = InlineKeyboardBuilder()
    for admin in admins:
        if admin['id'] == MAIN_ADMIN_ID: continue # Владельца не показываем
        # Владелец видит всех, Зам видит только обычных админов
        if giver_role == 2 and admin['role'] >= 2: continue 
        
        uname = admin['username'] if admin['username'] else f"ID: {admin['id']}"
        role_prefix = "⭐ " if admin['role'] == 2 else "🛡 "
        
        kb.button(text=f"{role_prefix}@{uname}", callback_data=f"revoke_{admin['id']}")
    
    kb.button(text="❌ Отмена", callback_data="cancel_revoke")
    kb.adjust(1)
    
    await callback.message.answer("<b>Выбери, у кого забрать админку:</b>", reply_markup=kb.as_markup())
    await callback.answer()

@dp.callback_query(F.data.startswith('revoke_'))
async def cb_revoke_admin(callback: CallbackQuery):
    giver_role = get_role(callback.from_user.id)
    target_id = int(callback.data.split('_')[1])
    target_role = get_role(target_id)
    
    if target_id == MAIN_ADMIN_ID:
        await callback.answer("❌ Нельзя забрать у Владельца.", show_alert=True)
        return
        
    if target_role == 2 and giver_role != 3:
        await callback.answer("❌ Только Владелец может снять Зама.", show_alert=True)
        return
        
    set_role(target_id, 0)
    
    # Удаляем кнопку из списка
    try:
        await callback.message.delete()
    except:
        pass
        
    await callback.message.answer(f"<b>✅ У пользователя (ID: <code>{target_id}</code>) забрали права.</b>", reply_markup=get_admin_keyboard(giver_role))
    
    try: await bot.send_message(target_id, "<b>❌ Твои права администратора были сняты.</b>")
    except: pass
    await callback.answer()

@dp.callback_query(F.data == "cancel_revoke")
async def cb_cancel_revoke(callback: CallbackQuery):
    await callback.message.delete()
    await callback.answer()

# --- ОСТАЛЬНЫЕ ОБРАБОТЧИКИ ---
@dp.message(AdminState.waiting_give_admin)
async def process_give_admin(message: Message, state: FSMContext):
    if message.text.startswith('/'): return
    target_id = get_id_by_username(message.text.replace('@', '').strip())
    if target_id:
        if get_role(target_id) < 1:
            set_role(target_id, 1)
        await message.answer(f"<b>✅ @{message.text} теперь админ.</b>", reply_markup=get_admin_keyboard(get_role(message.from_user.id)))
        try: await bot.send_message(target_id, "<b>👑 Тебе выдали админку! Жми /admin</b>")
        except: pass
    else:
        await message.answer(f"<b>❌ @{message.text} не найден.</b>", reply_markup=get_admin_keyboard(get_role(message.from_user.id)))
    await state.clear()

@dp.message(AdminState.waiting_make_deputy)
async def process_make_deputy(message: Message, state: FSMContext):
    if message.text.startswith('/'): return
    target_id = get_id_by_username(message.text.replace('@', '').strip())
    if target_id:
        set_role(target_id, 2)
        await message.answer(f"<b>⭐ @{message.text} теперь Зам. Владельца.</b>", reply_markup=get_admin_keyboard(get_role(message.from_user.id)))
        try: await bot.send_message(target_id, "<b>⭐ Тебя назначили Замом Владельца!</b>")
        except: pass
    else:
        await message.answer(f"<b>❌ @{message.text} не найден.</b>", reply_markup=get_admin_keyboard(get_role(message.from_user.id)))
    await state.clear()

@dp.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    await state.clear()
    role = get_role(message.from_user.id)
    if role >= 1:
        await message.answer("<b>Действие отменено.</b>", reply_markup=get_admin_keyboard(role))
    else:
        await message.answer("<b>Действие отменено.</b>", reply_markup=get_main_keyboard())

@dp.callback_query(F.data.startswith('accept_') | F.data.startswith('reject_'))
async def process_decision(callback: CallbackQuery):
    if get_role(callback.from_user.id) < 1:
        await callback.answer("❌ Нет прав.", show_alert=True)
        return
    action, user_id = callback.data.split('_')
    user_id = int(user_id)
    
    if action == 'accept':
        update_status(user_id, 'accepted')
        new_text = callback.message.caption + f"\n\n<b>✅ ПРИНЯТ (@{callback.from_user.username})</b>" if callback.message.photo else callback.message.text + f"\n\n<b>✅ ПРИНЯТ (@{callback.from_user.username})</b>"
        await callback.message.edit_caption(caption=new_text) if callback.message.photo else await callback.message.edit_text(new_text)
        try: await bot.send_message(user_id, "<b>🎉 Твоя заявка одобрена!</b>")
        except: pass
    else:
        update_status(user_id, 'rejected')
        new_text = callback.message.caption + f"\n\n<b>❌ ОТКЛОНЕН (@{callback.from_user.username})</b>" if callback.message.photo else callback.message.text + f"\n\n<b>❌ ОТКЛОНЕН (@{callback.from_user.username})</b>"
        await callback.message.edit_caption(caption=new_text) if callback.message.photo else await callback.message.edit_text(new_text)
        try: await bot.send_message(user_id, "<b>😔 Заявка отклонена.</b>")
        except: pass
    await callback.answer()

async def main():
    logging.basicConfig(level=logging.INFO)
    init_db()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
