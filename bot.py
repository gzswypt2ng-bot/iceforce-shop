import asyncio
import logging
import os
import sqlite3
import sys
import uuid
from datetime import datetime, timedelta

from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = os.getenv("ADMIN_ID")
SITE_URL = os.getenv("SITE_URL", "https://github.io")
SHOP_PHONE = "+375 (29) 123-45-67"
DB_PATH = "orders.db"

if not BOT_TOKEN or not ADMIN_ID:
    sys.exit("Ошибка: не заданы BOT_TOKEN или ADMIN_ID в файле .env")

router = Router()

def init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pending_orders (
                code TEXT PRIMARY KEY,
                items TEXT NOT NULL,
                total_sum TEXT NOT NULL,
                delivery_date TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                phone TEXT NOT NULL,
                address TEXT NOT NULL,
                items TEXT NOT NULL,
                total_sum TEXT,
                delivery_date TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        for col in ("total_sum TEXT", "delivery_date TEXT"):
            try:
                conn.execute(f"ALTER TABLE orders ADD COLUMN {col}")
            except sqlite3.OperationalError:
                pass

def clean_old_orders() -> None:
    expire_limit = (datetime.now() - timedelta(days=3)).isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM orders WHERE created_at < ?", (expire_limit,))

def save_pending_order(code: str, items: str, total_sum: str, delivery_date: str) -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO pending_orders (code, items, total_sum, delivery_date, created_at) VALUES (?, ?, ?, ?, ?)",
            (code, items, total_sum, delivery_date, datetime.now().isoformat()),
        )

def pop_pending_order(code: str) -> tuple | None:
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT items, total_sum, delivery_date FROM pending_orders WHERE code = ?",
            (code,),
        ).fetchone()
        if row:
            conn.execute("DELETE FROM pending_orders WHERE code = ?", (code,))
        return row

def save_order(
    user_id: int,
    name: str,
    phone: str,
    address: str,
    items: str,
    total_sum: str = "Уточняется",
    delivery_date: str = "Уточняется",
) -> None:
    clean_old_orders()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO orders (user_id, name, phone, address, items, total_sum, delivery_date, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, name, phone, address, items, total_sum, delivery_date, datetime.now().isoformat()),
        )

def get_user_active_orders(user_id: int) -> list[tuple]:
    clean_old_orders()
    with sqlite3.connect(DB_PATH) as conn:
        return conn.execute(
            """
            SELECT id, phone, address, items, total_sum, delivery_date, created_at
            FROM orders WHERE user_id = ? ORDER BY id DESC
            """,
            (user_id,),
        ).fetchall()

def delete_user_order(order_id: int, user_id: int) -> bool:
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.execute(
            "DELETE FROM orders WHERE id = ? AND user_id = ?",
            (order_id, user_id),
        )
        return cursor.rowcount > 0

async def handle_site_order(request: web.Request) -> web.Response:
    headers = {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type",
    }
    if request.method == "OPTIONS":
        return web.Response(status=200, headers=headers)

    data = await request.json()
    code = uuid.uuid4().hex[:10]
    save_pending_order(
        code=code,
        items=data.get("items", ""),
        total_sum=data.get("total_sum", "0 ₽"),
        delivery_date=data.get("delivery_date", ""),
    )
    return web.json_response({"code": code}, headers=headers)

class SiteCheckoutForm(StatesGroup):
    address = State()
    phone = State()

class ManualOrderForm(StatesGroup):
    name = State()
    phone = State()
    address = State()
    items = State()

class SupportForm(StatesGroup):
    question = State()

def get_main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🌐 Открыть сайт", url=SITE_URL)],
            [InlineKeyboardButton(text="🚚 Оформить доставку курьером", callback_data="order_delivery")],
            [InlineKeyboardButton(text="📋 Мои заявки", callback_data="my_orders")],
            [
                InlineKeyboardButton(text="📞 Номер телефона", callback_data="show_phone"),
                InlineKeyboardButton(text="💬 Поддержка", callback_data="ask_support"),
            ],
        ]
    )

@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, state: FSMContext) -> None:
    await state.clear()
    payload = command.args or ""

    if payload.startswith("order_"):
        code = payload.replace("order_", "", 1)
        order_data = pop_pending_order(code)
        if order_data:
            items, total_sum, delivery_date = order_data
            await state.update_data(
                items=items,
                total_sum=total_sum,
                delivery_date=delivery_date,
            )
            await state.set_state(SiteCheckoutForm.address)
            await message.answer(
                "🏒 <b>Ваш заказ с сайта ICEFORCE получен!</b>\n\n"
                f"<b>Состав заказа:</b>\n{items}\n\n"
                f"💰 <b>Итоговая цена:</b> {total_sum}\n"
                f"📦 <b>Примерная дата доставки в пункт:</b> {delivery_date}\n\n"
                "📍 <b>На какой адрес привезти курьеру доставку?</b>\n"
                "(Укажите город, улицу, дом и квартиру):"
            )
            return

    await message.answer(
        "Привет! Это бот магазина <b>ICEFORCE</b> 🏒\n"
        "Оформите заказ на сайте или воспользуйтесь меню ниже:",
        reply_markup=get_main_keyboard(),
    )

@router.message(SiteCheckoutForm.address)
async def site_order_address(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer("Пожалуйста, напишите адрес доставки текстом.")
        return
    await state.update_data(address=message.text.strip())
    await state.set_state(SiteCheckoutForm.phone)
    await message.answer("📞 <b>Укажите ваш номер телефона</b> для связи курьера:")

@router.message(SiteCheckoutForm.phone)
async def site_order_phone(message: Message, state: FSMContext, bot: Bot) -> None:
    if not message.text or not message.from_user:
        await message.answer("Пожалуйста, напишите номер телефона текстом.")
        return

    data = await state.get_data()
    phone = message.text.strip()
    client_name = message.from_user.full_name
    username = f"@{message.from_user.username}" if message.from_user.username else "нет username"

    save_order(
        user_id=message.from_user.id,
        name=client_name,
        phone=phone,
        address=data["address"],
        items=data["items"],
        total_sum=data["total_sum"],
        delivery_date=data["delivery_date"],
    )

    admin_text = (
        "🔥 <b>Новый подтверждённый заказ с сайта ICEFORCE!</b>\n\n"
        f"<b>Клиент:</b> {client_name} ({username})\n"
        f"<b>Телефон:</b> {phone}\n"
        f"<b>Адрес курьеру:</b> {data['address']}\n\n"
        f"<b>Состав заказа:</b>\n{data['items']}\n\n"
        f"💰 <b>Цена:</b> {data['total_sum']}\n"
        f"📦 <b>Примерная дата доставки:</b> {data['delivery_date']}"
    )

    try:
        await bot.send_message(chat_id=int(ADMIN_ID), text=admin_text)
        await message.answer(
            "🎉 <b>Заказ полностью оформлен!</b>\n"
            "Он добавлен в раздел <b>«📋 Мои заявки»</b> (будет храниться там 3 дня).",
            reply_markup=get_main_keyboard(),
        )
    except Exception as e:
        logging.error(f"Ошибка отправки заказа админу: {e}")
        await message.answer("Произошла ошибка при отправке. Попробуйте позже.")
    finally:
        await state.clear()
@router.callback_query(F.data == "my_orders")
async def show_my_orders(callback: CallbackQuery) -> None:
    await callback.answer()
    if not callback.from_user or not callback.message:
        return

    orders = get_user_active_orders(callback.from_user.id)
    if not orders:
        await callback.message.answer(
            "📋 <b>У вас пока нет активных заявок.</b>\n"
            "<i>Заявки автоматически удаляются через 3 дня после оформления.</i>",
            reply_markup=get_main_keyboard(),
        )
        return

    lines = list()
    lines.append("📋 <b>Ваши активные заявки (хранятся 3 дня):</b>\n")
    delete_buttons = list()

    for order_id, phone, address, items, total_sum, delivery_date, created_at_str in orders:
        created_dt = datetime.fromisoformat(created_at_str)
        expires_dt = created_dt + timedelta(days=3)
        exp_str = expires_dt.strftime("%d.%m.%Y в %H:%M")
        lines.append(
            f"🔹 <b>Заявка №{order_id}</b> от {created_dt.strftime('%d.%m %H:%M')}\n"
            f"• <b>Товары:</b>\n{items}\n"
            f"• <b>Цена:</b> {total_sum or 'Уточняется'}\n"
            f"• <b>Доставка в пункт:</b> {delivery_date or 'Уточняется'}\n"
            f"• <b>Адрес курьеру:</b> {address}\n"
            f"• <b>Телефон:</b> {phone}\n"
            f"• <i>Уберётся из списка: {exp_str}</i>\n"
        )
        delete_buttons.append(
            [InlineKeyboardButton(text=f"❌ Удалить заявку №{order_id}", callback_data=f"del_order_{order_id}")]
        )

    delete_buttons.append([InlineKeyboardButton(text="🔙 В главное меню", callback_data="back_main")])
    kb = InlineKeyboardMarkup(inline_keyboard=delete_buttons)
    await callback.message.answer("\n".join(lines), reply_markup=kb)

@router.callback_query(F.data.startswith("del_order_"))
async def handle_delete_order(callback: CallbackQuery) -> None:
    if not callback.from_user or not callback.message or not callback.data:
        return

    order_id = int(callback.data.replace("del_order_", ""))
    deleted = delete_user_order(order_id, callback.from_user.id)
    if deleted:
        await callback.answer(f"Заявка №{order_id} удалена!")
        await callback.message.answer(
            f"🗑 <b>Заявка №{order_id} успешно удалена.</b>",
            reply_markup=get_main_keyboard(),
        )
    else:
        await callback.answer("Заявка уже была удалена.", show_alert=True)

@router.callback_query(F.data == "back_main")
async def back_to_main(callback: CallbackQuery) -> None:
    await callback.answer()
    if callback.message:
        await callback.message.answer("Выберите действие в меню:", reply_markup=get_main_keyboard())

@router.callback_query(F.data == "show_phone")
async def show_phone(callback: CallbackQuery) -> None:
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            f"📞 <b>Наш контактный телефон:</b>\n<code>{SHOP_PHONE}</code>\n\n"
            "Звоните ежедневно с 10:00 до 21:00!"
        )

@router.callback_query(F.data == "ask_support")
async def start_support(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await state.set_state(SupportForm.question)
    if callback.message:
        await callback.message.answer(
            "💬 <b>Служба поддержки</b>\n\n"
            "Подскажите, <b>по каким вопросам вы пользуетесь ботом</b> или с какой проблемой столкнулись? "
            "Опишите ваш вопрос:"
        )

@router.message(SupportForm.question)
async def process_support_question(message: Message, state: FSMContext, bot: Bot) -> None:
    if not message.text or not message.from_user:
        await message.answer("Пожалуйста, напишите ваш вопрос текстом.")
        return

    username = f"@{message.from_user.username}" if message.from_user.username else "нет username"
    admin_text = (
        "🆘 <b>Новое обращение в поддержку!</b>\n\n"
        f"<b>От кого:</b> {message.from_user.full_name} ({username})\n"
        f"<b>Вопрос / цель использования бота:</b>\n{message.text.strip()}"
    )

    try:
        await bot.send_message(chat_id=int(ADMIN_ID), text=admin_text)
        await message.answer(
            "✅ Ваше сообщение передано оператору! Мы скоро ответим.",
            reply_markup=get_main_keyboard(),
        )
    except Exception as e:
        logging.error(f"Ошибка отправки в поддержку: {e}")
        await message.answer("Ошибка при отправке. Попробуйте позже.")
    finally:
        await state.clear()

@router.callback_query(F.data == "order_delivery")
async def start_delivery_order(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await state.set_state(ManualOrderForm.name)
    if callback.message:
        await callback.message.answer("Как вас зовут?")

@router.message(ManualOrderForm.name)
async def process_order_name(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer("Введите имя текстом.")
        return
    await state.update_data(name=message.text.strip())
    await state.set_state(ManualOrderForm.phone)
    await message.answer("Укажите ваш номер телефона для связи курьера:")

@router.message(ManualOrderForm.phone)
async def process_order_phone(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer("Введите номер телефона текстом.")
        return
    await state.update_data(phone=message.text.strip())
    await state.set_state(ManualOrderForm.address)
    await message.answer("📍 <b>На какой адрес привезти курьеру доставку?</b>:")

@router.message(ManualOrderForm.address)
async def process_order_address(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer("Напишите адрес текстом.")
        return
    await state.update_data(address=message.text.strip())
    await state.set_state(ManualOrderForm.items)
    await message.answer("Какие товары вы хотите заказать?")

@router.message(ManualOrderForm.items)
async def process_order_items(message: Message, state: FSMContext, bot: Bot) -> None:
    if not message.text or not message.from_user:
        await message.answer("Опишите заказ текстом.")
        return

    data = await state.get_data()
    items_text = message.text.strip()
    username = f"@{message.from_user.username}" if message.from_user.username else "нет username"

    save_order(
        user_id=message.from_user.id,
        name=data["name"],
        phone=data["phone"],
        address=data["address"],
        items=items_text,
    )

    admin_text = (
        "🚚 <b>Новый заказ на доставку (из бота)</b>\n\n"
        f"<b>Клиент:</b> {data['name']} ({username})\n"
        f"<b>Телефон:</b> {data['phone']}\n"
        f"<b>Адрес доставки:</b> {data['address']}\n"
        f"<b>Товары:</b> {items_text}"
    )

    try:
        await bot.send_message(chat_id=int(ADMIN_ID), text=admin_text)
        await message.answer(
            "🎉 <b>Заказ принят и добавлен в «Мои заявки» на 3 дня!</b>",
            reply_markup=get_main_keyboard(),
        )
    except Exception as e:
        logging.error(f"Ошибка отправки заказа: {e}")
        await message.answer("Не удалось оформить заказ.")
    finally:
        await state.clear()

async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    init_db()

    app = web.Application()
    app.router.add_route("POST", "/create-order", handle_site_order)
    app.router.add_route("OPTIONS", "/create-order", handle_site_order)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 8080)
    await site.start()

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
