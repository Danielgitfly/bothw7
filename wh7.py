import asyncio
import os

import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from dotenv import load_dotenv


load_dotenv()

DB_PATH = "purchases.db"
MAX_PURCHASES = 50  
dp = Dispatcher(storage=MemoryStorage())


class PurchaseForm(StatesGroup):
    name = State()
    quantity = State()

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS purchases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                quantity INTEGER NOT NULL
            )
            """
        )
        await db.commit()


async def create_purchase(user_id: int, name: str, quantity: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO purchases (user_id, name, quantity) VALUES (?, ?, ?)",
            (user_id, name, quantity),
        )
        await db.commit()


async def get_user_purchases(user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT id, name, quantity FROM purchases WHERE user_id = ? ORDER BY id",
            (user_id,),
        )
        return await cursor.fetchall()


async def delete_purchase(user_id: int, purchase_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "DELETE FROM purchases WHERE id = ? AND user_id = ?",
            (purchase_id, user_id),
        )
        await db.commit()
        return cursor.rowcount


def build_list(rows):
    if not rows:
        return "Список покупок пуст. Добавить: /add", None

    lines = ["Ваши покупки:"]
    buttons = []

    for number, (purchase_id, name, quantity) in enumerate(rows, start=1):
        lines.append(f"{number}. {name} — {quantity} шт.")
        buttons.append(
            [
                InlineKeyboardButton(
                    text=f"Удалить: {number}. {name}",
                    callback_data=f"delete:{purchase_id}",
                )
            ]
        )

    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons)

@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "Привет! Я помогу записывать покупки.\n"
        "/add — добавить покупку\n"
        "/list — список покупок\n"
        "/cancel — отменить добавление"
    )


@dp.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext):
    if await state.get_state() is None:
        await message.answer("Сейчас нечего отменять.")
        return

    await state.clear()
    await message.answer("Добавление отменено.")


@dp.message(Command("add"))
async def start_add(message: Message, state: FSMContext):
    await state.clear()
    rows = await get_user_purchases(message.from_user.id)

    if len(rows) >= MAX_PURCHASES:
        await message.answer("Список заполнен. Удалите что-нибудь: /list")
        return

    await state.set_state(PurchaseForm.name)
    await message.answer("Что нужно купить? Для отмены отправьте /cancel.")


@dp.message(Command("list"))
async def show_list(message: Message):
    text, keyboard = build_list(await get_user_purchases(message.from_user.id))
    await message.answer(text, reply_markup=keyboard)


@dp.message(PurchaseForm.name, F.text, ~F.text.startswith("/"))
async def process_name(message: Message, state: FSMContext):
    name = " ".join(message.text.split())

    if not 2 <= len(name) <= 50:
        await message.answer("Название должно быть от 2 до 50 символов.")
        return

    await state.update_data(name=name)
    await state.set_state(PurchaseForm.quantity)
    await message.answer("Сколько штук?")


@dp.message(PurchaseForm.quantity, F.text, ~F.text.startswith("/"))
async def process_quantity(message: Message, state: FSMContext):
    text = message.text.strip()

    if not text.isdecimal() or len(text) > 4 or int(text) == 0:
        await message.answer("Введите количество целым числом от 1 до 9999.")
        return

    data = await state.get_data()
    quantity = int(text)

    await create_purchase(message.from_user.id, data["name"], quantity)
    await state.clear()
    await message.answer(
        f"Сохранено: {data['name']} — {quantity} шт.\nПосмотреть список: /list"
    )


@dp.message(StateFilter(PurchaseForm))
async def wrong_input(message: Message):
    await message.answer("Отправьте ответ текстом или отмените: /cancel")


@dp.callback_query(F.data.startswith("delete:"))
async def remove_purchase(callback: CallbackQuery):
    purchase_id = int(callback.data.split(":")[1])
    deleted = await delete_purchase(callback.from_user.id, purchase_id)

    if deleted == 0:
        await callback.answer("Покупка уже удалена. Обновите список: /list")
        return

    await callback.answer("Удалено")

    if isinstance(callback.message, Message):
        text, keyboard = build_list(
            await get_user_purchases(callback.from_user.id)
        )
        await callback.message.edit_text(text, reply_markup=keyboard)


async def main():
    token = os.getenv("BOT_TOKEN")

    if not token:
        raise RuntimeError("BOT_TOKEN не найден. Проверьте файл .env.")

    await init_db()

    bot = Bot(token=token)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())