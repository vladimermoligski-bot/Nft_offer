import json
import logging
import os
from pathlib import Path
from uuid import uuid4

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID_RAW = os.getenv("OWNER_ID", "").strip()
OWNER_ID = int(OWNER_ID_RAW) if OWNER_ID_RAW.isdigit() else None
DATA_FILE = Path(os.getenv("DATA_FILE", "bot_data.json"))

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("nft_offer_bot")


def load_data():
    if DATA_FILE.exists():
        try:
            data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("gifts", [])
                data.setdefault("favorites", {})
                data.setdefault("offers", [])
                return data
        except (json.JSONDecodeError, OSError):
            log.exception("Не удалось прочитать файл данных; создаю пустую базу")
    return {"gifts": [], "favorites": {}, "offers": []}


data = load_data()


def save_data():
    DATA_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def is_owner(user_id: int) -> bool:
    # Пока OWNER_ID не задан, бот доступен только для тестирования.
    # Для личного режима укажите свой Telegram ID в переменной OWNER_ID.
    return OWNER_ID is None or user_id == OWNER_ID


def home_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎁 Каталог подарков", callback_data="catalog")],
        [InlineKeyboardButton("🔎 Поиск подарка", callback_data="search")],
        [InlineKeyboardButton("⭐ Избранное", callback_data="favorites")],
        [InlineKeyboardButton("📝 Мои предложения", callback_data="offers")],
        [InlineKeyboardButton("➕ Добавить подарок", callback_data="addgift")],
        [InlineKeyboardButton("ℹ️ Помощь", callback_data="help")],
    ])


def main_text():
    return (
        "🎁 <b>NFT OFFER BOT</b>\n\n"
        "Личный каталог Telegram-подарков и черновики предложений.\n"
        "Выбери нужный раздел ниже."
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_owner(user.id):
        await update.message.reply_text("⛔ Этот бот закрыт для личного использования.")
        return
    await update.message.reply_text(main_text(), reply_markup=home_keyboard(), parse_mode="HTML")


async def myid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"Твой Telegram ID: <code>{update.effective_user.id}</code>\n"
        "Его можно указать в настройке OWNER_ID на хостинге.",
        parse_mode="HTML",
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "<b>Как пользоваться</b>\n\n"
        "• Каталог — список подарков, добавленных вручную.\n"
        "• Поиск — поиск по названию.\n"
        "• Избранное — сохранённые подарки.\n"
        "• Добавить подарок — добавление названия в каталог.\n"
        "• Создать предложение — черновик с суммой и валютой.\n\n"
        "Важно: бот хранит черновики и каталог. Он не списывает деньги, "
        "не передаёт подарки и не создаёт гарантированные сделки в Telegram. "
        "Передача и расчёт происходят отдельно между сторонами."
    )
    if update.callback_query:
        await update.callback_query.edit_message_text(text, reply_markup=home_keyboard(), parse_mode="HTML")
    else:
        await update.message.reply_text(text, parse_mode="HTML")


async def show_catalog(query, page=0):
    gifts = data["gifts"]
    if not gifts:
        await query.edit_message_text(
            "Каталог пока пуст. Нажми «Добавить подарок», чтобы внести название вручную.",
            reply_markup=home_keyboard(),
        )
        return
    page_size = 8
    start_at = page * page_size
    chunk = gifts[start_at:start_at + page_size]
    rows = [[InlineKeyboardButton(f"🎁 {g['name']}", callback_data=f"gift:{g['id']}")] for g in chunk]
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️", callback_data=f"catalog_page:{page-1}"))
    if start_at + page_size < len(gifts):
        nav.append(InlineKeyboardButton("➡️", callback_data=f"catalog_page:{page+1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton("🏠 Меню", callback_data="home")])
    await query.edit_message_text("🎁 <b>Каталог подарков</b>", reply_markup=InlineKeyboardMarkup(rows), parse_mode="HTML")


async def show_favorites(query, user_id):
    ids = set(data["favorites"].get(str(user_id), []))
    gifts = [g for g in data["gifts"] if g["id"] in ids]
    if not gifts:
        await query.edit_message_text("Избранное пока пусто.", reply_markup=home_keyboard())
        return
    rows = [[InlineKeyboardButton(f"⭐ {g['name']}", callback_data=f"gift:{g['id']}")] for g in gifts]
    rows.append([InlineKeyboardButton("🏠 Меню", callback_data="home")])
    await query.edit_message_text("⭐ <b>Избранное</b>", reply_markup=InlineKeyboardMarkup(rows), parse_mode="HTML")


async def show_gift(query, user_id, gift_id):
    gift = next((g for g in data["gifts"] if g["id"] == gift_id), None)
    if not gift:
        await query.edit_message_text("Подарок не найден.", reply_markup=home_keyboard())
        return
    favs = set(data["favorites"].get(str(user_id), []))
    fav_label = "☆ Убрать из избранного" if gift_id in favs else "⭐ В избранное"
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(fav_label, callback_data=f"fav:{gift_id}")],
        [InlineKeyboardButton("📝 Создать черновик предложения", callback_data=f"offer:{gift_id}")],
        [InlineKeyboardButton("⬅️ В каталог", callback_data="catalog")],
        [InlineKeyboardButton("🏠 Меню", callback_data="home")],
    ])
    await query.edit_message_text(
        f"🎁 <b>{gift['name']}</b>\n\nID в каталоге: <code>{gift_id}</code>",
        reply_markup=keyboard,
        parse_mode="HTML",
    )


async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    if not is_owner(user_id):
        await query.edit_message_text("⛔ Этот бот закрыт для личного использования.")
        return
    action = query.data

    if action == "home":
        await query.edit_message_text(main_text(), reply_markup=home_keyboard(), parse_mode="HTML")
    elif action == "catalog":
        await show_catalog(query)
    elif action.startswith("catalog_page:"):
        await show_catalog(query, int(action.split(":", 1)[1]))
    elif action == "favorites":
        await show_favorites(query, user_id)
    elif action == "search":
        context.user_data["state"] = "search"
        await query.edit_message_text("🔎 Напиши название подарка для поиска. Для отмены отправь /cancel.")
    elif action == "addgift":
        context.user_data["state"] = "addgift"
        await query.edit_message_text("➕ Напиши название подарка, который нужно добавить. Для отмены отправь /cancel.")
    elif action == "help":
        await help_command(update, context)
    elif action.startswith("gift:"):
        await show_gift(query, user_id, action.split(":", 1)[1])
    elif action.startswith("fav:"):
        gift_id = action.split(":", 1)[1]
        favs = set(data["favorites"].get(str(user_id), []))
        if gift_id in favs:
            favs.remove(gift_id)
        else:
            favs.add(gift_id)
        data["favorites"][str(user_id)] = sorted(favs)
        save_data()
        await show_gift(query, user_id, gift_id)
    elif action.startswith("offer:"):
        gift_id = action.split(":", 1)[1]
        gift = next((g for g in data["gifts"] if g["id"] == gift_id), None)
        if not gift:
            await query.edit_message_text("Подарок не найден.", reply_markup=home_keyboard())
            return
        context.user_data["pending_offer"] = {"gift_id": gift_id, "gift_name": gift["name"]}
        context.user_data["state"] = "offer_amount"
        await query.edit_message_text(
            f"📝 Черновик предложения для «{gift['name']}».\n\n"
            "Введи сумму числом, например 12.5."
        )
    elif action == "offers":
        offers = [o for o in data["offers"] if o["user_id"] == user_id]
        if not offers:
            await query.edit_message_text("У тебя пока нет черновиков предложений.", reply_markup=home_keyboard())
            return
        lines = ["📝 <b>Твои черновики</b>"]
        for offer in offers[-15:]:
            lines.append(f"• {offer['gift_name']} — {offer['amount']} {offer['currency']} (#{offer['id']})")
        await query.edit_message_text("\n".join(lines), reply_markup=home_keyboard(), parse_mode="HTML")
    elif action.startswith("currency:"):
        currency = action.split(":", 1)[1]
        pending = context.user_data.get("pending_offer")
        if not pending:
            await query.edit_message_text("Черновик не найден. Начни заново из каталога.", reply_markup=home_keyboard())
            return
        offer = {
            "id": uuid4().hex[:8],
            "user_id": user_id,
            "gift_id": pending["gift_id"],
            "gift_name": pending["gift_name"],
            "amount": pending["amount"],
            "currency": currency,
            "status": "Черновик",
        }
        data["offers"].append(offer)
        save_data()
        context.user_data.pop("pending_offer", None)
        context.user_data.pop("state", None)
        await query.edit_message_text(
            f"✅ Черновик сохранён!\n\n🎁 {offer['gift_name']}\n💰 {offer['amount']} {currency}\n🆔 {offer['id']}\n\nЭто только запись в боте, не отправленное и не гарантированное предложение.",
            reply_markup=home_keyboard(),
        )


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_owner(user_id):
        await update.message.reply_text("⛔ Этот бот закрыт для личного использования.")
        return
    state = context.user_data.get("state")
    text = update.message.text.strip()
    if state == "search":
        results = [g for g in data["gifts"] if text.casefold() in g["name"].casefold()]
        context.user_data.pop("state", None)
        if not results:
            await update.message.reply_text("Ничего не найдено. Попробуй другое название.", reply_markup=home_keyboard())
            return
        rows = [[InlineKeyboardButton(f"🎁 {g['name']}", callback_data=f"gift:{g['id']}")] for g in results[:20]]
        rows.append([InlineKeyboardButton("🏠 Меню", callback_data="home")])
        await update.message.reply_text("Результаты поиска:", reply_markup=InlineKeyboardMarkup(rows))
    elif state == "addgift":
        if len(text) > 80:
            await update.message.reply_text("Название слишком длинное. Максимум 80 символов.")
            return
        if any(g["name"].casefold() == text.casefold() for g in data["gifts"]):
            context.user_data.pop("state", None)
            await update.message.reply_text("Такой подарок уже есть в каталоге.", reply_markup=home_keyboard())
            return
        gift = {"id": uuid4().hex[:8], "name": text}
        data["gifts"].append(gift)
        save_data()
        context.user_data.pop("state", None)
        await update.message.reply_text(f"✅ Добавил «{text}» в каталог.", reply_markup=home_keyboard())
    elif state == "offer_amount":
        try:
            amount = float(text.replace(",", "."))
            if amount <= 0 or amount > 1_000_000_000:
                raise ValueError
        except ValueError:
            await update.message.reply_text("Введи положительную сумму числом, например 12.5.")
            return
        context.user_data["pending_offer"]["amount"] = f"{amount:g}"
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("TON", callback_data="currency:TON"), InlineKeyboardButton("USD", callback_data="currency:USD")],
            [InlineKeyboardButton("⭐ Telegram Stars", callback_data="currency:Stars")],
        ])
        context.user_data["state"] = "offer_currency"
        await update.message.reply_text("Выбери валюту:", reply_markup=keyboard)
    else:
        await update.message.reply_text("Используй /start, чтобы открыть меню.", reply_markup=home_keyboard())


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("state", None)
    context.user_data.pop("pending_offer", None)
    await update.message.reply_text("Действие отменено.", reply_markup=home_keyboard())


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    log.exception("Ошибка при обработке обновления", exc_info=context.error)


def main():
    if not BOT_TOKEN:
        raise RuntimeError("Не задана переменная окружения BOT_TOKEN. Добавь токен в настройках приложения на хостинге.")
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("id", myid))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    app.add_error_handler(error_handler)
    log.info("NFT OFFER BOT запускается")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
