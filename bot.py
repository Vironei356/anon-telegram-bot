import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Updater, CommandHandler, CallbackQueryHandler, MessageHandler, Filters, CallbackContext

# Включите логирование
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

# Хранилище для статистики
user_data = {}

# Команда /start
def start(update: Update, context: CallbackContext) -> None:
    keyboard = [
        [InlineKeyboardButton("Статистика", callback_data='stats')],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    update.message.reply_text('Добро пожаловать! Вы можете отправлять анонимные сообщения.', reply_markup=reply_markup)

# Команда отправки сообщения
def send_anonymous_message(update: Update, context: CallbackContext) -> None:
    if context.args:
        receiver_id = context.args[0]
        message = ' '.join(context.args[1:])
        context.bot.send_message(chat_id=receiver_id, text=f"Сообщение от анонимного пользователя: {message}")
        user_data[update.message.from_user.id] = user_data.get(update.message.from_user.id, 0) + 1
        update.message.reply_text(f"Ваше сообщение отправлено пользователю {receiver_id}.")
    else:
        update.message.reply_text('Пожалуйста, укажите ID пользователя и сообщение.')

# Обработка нажатий кнопок
def button(update: Update, context: CallbackContext) -> None:
    query = update.callback_query
    query.answer(9116577812:AAHkB46nyKirE5PwmJFpFKFq8nDsZxOmmyg)
    
    if query.data == 'stats':
        count = user_data.get(query.from_user.id, 0)
        query.edit_message_text(text=f"Вы отправили {count} сообщений.")

def main() -> None:
    # Вставьте сюда ваш токен Telegram
    updater = Updater()

    dp = updater.dispatcher

    dp.add_handler(CommandHandler("start", start))
    dp.add_handler(MessageHandler(Filters.text & ~Filters.command, send_anonymous_message))
    dp.add_handler(CallbackQueryHandler(button))

    updater.start_polling()
    updater.idle()

if __name__ == '__main__':
    main()
