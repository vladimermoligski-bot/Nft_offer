import os
import sqlite3
from pathlib import Path
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, ContextTypes, filters

TOKEN = os.getenv('BOT_TOKEN')
DB_PATH = os.getenv('DB_PATH', 'nft_offer_bot.sqlite3')


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.execute('''CREATE TABLE IF NOT EXISTS favorites (
        user_id INTEGER NOT NULL, gift_id TEXT NOT NULL, title TEXT NOT NULL,
        PRIMARY KEY(user_id, gift_id))''')
    conn.execute('''CREATE TABLE IF NOT EXISTS drafts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
        gift_id TEXT NOT NULL, title TEXT NOT NULL, price TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    return conn


def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton('🎁 Каталог Telegram Gifts', callback_data='catalog:0')],
        [InlineKeyboardButton('🔎 Поиск', callback_data='search')],
        [InlineKeyboardButton('⭐ Избранное', callback_data='favorites')],
        [InlineKeyboardButton('📝 Мои черновики офферов', callback_data='drafts')],
    ])


async def available_gifts(context: ContextTypes.DEFAULT_TYPE):
    result = await context.bot.get_available_gifts()
    return list(result.gifts)


def gift_name(gift):
    title = getattr(gift, 'title', None) or f"Gift {gift.id}"
    stars = getattr(gift, 'star_count', None)
    return f'{title} · {stars} ⭐' if stars is not None else title


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        'NFT OFFER BOT — личный каталог подарков.\n\n'
        'Можно просматривать подарки, искать их, добавлять в избранное '
        'и сохранять личные черновики предложений.\n\n'
        'Важно: эта версия не отправляет реальные Purchase Offers, не принимает оплату '
        'и не переводит подарки.',
        reply_markup=main_menu())


async def show_catalog(query, context, page=0):
    try:
        gifts = await available_gifts(context)
    except Exception:
        await query.edit_message_text('Не удалось получить список подарков от Telegram. Попробуй позже.', reply_markup=main_menu())
        return
    per_page = 8
    chunk = gifts[page * per_page:(page + 1) * per_page]
    rows = [[InlineKeyboardButton(gift_name(g)[:60], callback_data=f'gift:{g.id}')] for g in chunk]
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton('⬅️', callback_data=f'catalog:{page-1}'))
    if (page + 1) * per_page < len(gifts):
        nav.append(InlineKeyboardButton('➡️', callback_data=f'catalog:{page+1}'))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton('🏠 Главное меню', callback_data='menu')])
    await query.edit_message_text(
        f'🎁 Каталог подарков, доступных Telegram Bot API\nВсего: {len(gifts)}',
        reply_markup=InlineKeyboardMarkup(rows))


async def show_gift(query, context, gift_id):
    try:
        gifts = await available_gifts(context)
    except Exception:
        await query.edit_message_text('Не удалось загрузить подарок. Попробуй позже.', reply_markup=main_menu())
        return
    gift = next((g for g in gifts if str(g.id) == str(gift_id)), None)
    if gift is None:
        await query.edit_message_text('Подарок не найден в текущем списке.', reply_markup=main_menu())
        return
    uid = query.from_user.id
    conn = connect()
    exists = conn.execute('SELECT 1 FROM favorites WHERE user_id=? AND gift_id=?', (uid, str(gift_id))).fetchone()
    conn.close()
    star_price = getattr(gift, 'star_count', 'не указана')
    fav_label = 'Убрать из избранного' if exists else 'Добавить в избранное'
    keyboard = [
        [InlineKeyboardButton('⭐ ' + fav_label, callback_data=f'fav:{gift_id}')],
        [InlineKeyboardButton('📝 Создать черновик оффера', callback_data=f'draft:{gift_id}')],
        [InlineKeyboardButton('⬅️ В каталог', callback_data='catalog:0')],
    ]
    await query.edit_message_text(
        f'🎁 {gift_name(gift)}\n\nID: {gift_id}\nЦена из каталога Telegram: {star_price} Stars\n\n'
        'Черновик — только личная заметка. Он не отправляет предложение и не переводит средства или NFT.',
        reply_markup=InlineKeyboardMarkup(keyboard))


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    if data == 'menu':
        await q.edit_message_text('Главное меню:', reply_markup=main_menu())
    elif data.startswith('catalog:'):
        await show_catalog(q, context, int(data.split(':')[1]))
    elif data.startswith('gift:'):
        await show_gift(q, context, data.split(':', 1)[1])
    elif data == 'search':
        context.user_data['searching'] = True
        await q.edit_message_text('Напиши название подарка для поиска. Для отмены отправь /start.')
    elif data == 'favorites':
        conn = connect()
        rows = conn.execute('SELECT gift_id, title FROM favorites WHERE user_id=? ORDER BY title', (q.from_user.id,)).fetchall()
        conn.close()
        if not rows:
            await q.edit_message_text('Избранное пока пустое.', reply_markup=main_menu())
        else:
            buttons = [[InlineKeyboardButton(title[:55], callback_data=f'gift:{gid}')] for gid, title in rows]
            buttons.append([InlineKeyboardButton('🏠 Главное меню', callback_data='menu')])
            await q.edit_message_text('⭐ Твоё избранное:', reply_markup=InlineKeyboardMarkup(buttons))
    elif data.startswith('fav:'):
        gid = data.split(':', 1)[1]
        gifts = await available_gifts(context)
        gift = next((g for g in gifts if str(g.id) == gid), None)
        title = gift_name(gift) if gift else f'Gift {gid}'
        conn = connect()
        exists = conn.execute('SELECT 1 FROM favorites WHERE user_id=? AND gift_id=?', (q.from_user.id, gid)).fetchone()
        if exists:
            conn.execute('DELETE FROM favorites WHERE user_id=? AND gift_id=?', (q.from_user.id, gid))
        else:
            conn.execute('INSERT OR IGNORE INTO favorites(user_id, gift_id, title) VALUES (?, ?, ?)', (q.from_user.id, gid, title))
        conn.commit()
        conn.close()
        await show_gift(q, context, gid)
    elif data.startswith('draft:'):
        gid = data.split(':', 1)[1]
        gifts = await available_gifts(context)
        gift = next((g for g in gifts if str(g.id) == gid), None)
        title = gift_name(gift) if gift else f'Gift {gid}'
        context.user_data['draft_gift'] = (gid, title)
        context.user_data['awaiting_price'] = True
        await q.edit_message_text(
            f'Черновик для: {title}\n\nВведи желаемую цену и валюту, например: 5 TON, 8 USD или 500 Stars. '
            'Это личная заметка, не реальный оффер.')
    elif data == 'drafts':
        conn = connect()
        rows = conn.execute('SELECT title, price, created_at FROM drafts WHERE user_id=? ORDER BY id DESC LIMIT 20', (q.from_user.id,)).fetchall()
        conn.close()
        if not rows:
            await q.edit_message_text('Черновиков пока нет.', reply_markup=main_menu())
        else:
            lines = [f'• {title} — {price} ({created})' for title, price, created in rows]
            await q.edit_message_text('📝 Твои черновики:\n\n' + '\n'.join(lines), reply_markup=main_menu())


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    if context.user_data.pop('searching', False):
        try:
            gifts = await available_gifts(context)
        except Exception:
            await update.message.reply_text('Не удалось получить список подарков. Попробуй позже.', reply_markup=main_menu())
            return
        matches = [g for g in gifts if text.casefold() in gift_name(g).casefold()]
        if not matches:
            await update.message.reply_text('Совпадений не найдено.', reply_markup=main_menu())
            return
        buttons = [[InlineKeyboardButton(gift_name(g)[:55], callback_data=f'gift:{g.id}')] for g in matches[:30]]
        await update.message.reply_text(f'Найдено: {len(matches)}', reply_markup=InlineKeyboardMarkup(buttons))
    elif context.user_data.pop('awaiting_price', False):
        gid, title = context.user_data.pop('draft_gift')
        conn = connect()
        conn.execute('INSERT INTO drafts(user_id, gift_id, title, price) VALUES (?, ?, ?, ?)',
                     (update.effective_user.id, gid, title, text[:80]))
        conn.commit()
        conn.close()
        await update.message.reply_text(f'Черновик сохранён.\n{title}\nЦена: {text}\n\nЭто не является отправленным оффером.', reply_markup=main_menu())


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE):
    print('Bot error:', context.error)


def main():
    if not TOKEN:
        raise RuntimeError('BOT_TOKEN is missing. Add it as an environment variable in your host settings.')
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_error_handler(on_error)
    app.run_polling()


if __name__ == '__main__':
    main()
