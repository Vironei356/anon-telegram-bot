```python
from telegram import Update, ParseMode
from telegram.ext import CommandHandler, CallbackContext

def mystats(update: Update, context: CallbackContext) -> None:
    user_id = update.effective_user.id
    # Получить данные пользователя из базы данных
    today_messages = 0  # Получить сегодня
    today_links = 0     # Получить переходы по ссылке сегодня
    total_messages = 885 # Примерные данные
    total_links = 730    # Примерные данные
    popularity = 2       # Примерные данные

    response_text = (f"📊 Статистика профиля\n\n"
                     f"📅 Сегодня:\n"
                     f"💬 Сообщений: {today_messages}\n"
                     f"👀 Переходов по ссылке: {today_links}\n"
                     f"🏆 Популярность: {today_messages}/{10}\n\n"
                     f"⏳ За всё время:\n"
                     f"💬 Сообщений: {total_messages}\n"
                     f"👀 Переходов по ссылке: {total_links}\n"
                     f"🏆 Популярность: {popularity}/10\n\n"
                     f"Чтобы поднять уровень популярности, "
                     f"распространяйте свою персональную ссылку:\n"
                     f"👉 t.me/your_bot?start={user_id}")
                     
    update.message.reply_text(response_text, parse_mode=ParseMode.MARKDOWN)

def main():
    from telegram.ext import Updater
    updater = Updater("9136202599:AAE02UVvdq3i2OntwpV9RuKi5MQkOMH6e8Q")
    dp = updater.dispatcher
    dp.add_handler(CommandHandler("mystats", mystats))
    updater.start_polling()
    updater.idle()

if __name__ == '__main__':
    main()
```
