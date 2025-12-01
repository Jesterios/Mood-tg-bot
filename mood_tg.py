import sqlite3
import json
from datetime import datetime, timedelta
from collections import Counter
import schedule
import time
import os
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

# Конфигурация
BOT_TOKEN = "токен бота в ТГ"
DB_NAME = "mood_tg.db"
CONFIG_FILE = "bot_config.json"

# Описания настроений
MOOD_DESCRIPTIONS = {
    "Радостное": "Сегодня ты в лучшем расцвете сил, милая, как Лютик в таверне после того, как Геральт спас его от очередных негодяев.",
    "Возбужденное(игривое)": "Сегодня ты похотливая аргонианка.",
    "Спокойное(нейтральное)": "Сегодня ты спокойная, как Фенрис из Dragon Age 2, который после всех пыток и тяжёлой судьбы остался спокойным.",
    "Грустное": "Сегодня ты грустная, как Армин, который плакал, когда Эрена съел титан. Все будет хорошо, не расстраивайся, пожалуйста. Я тебя люблю!",
    "Энергичное": "Сегодня ты, как энерджайзер из программы 'давай поженимся'.",
    "Задумчивое": "Сегодня ты, как Гейл, который постоянно задумывался по поводу своего решения спасения мира."
}

# Работа с конфигурацией
def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r') as f:
            return json.load(f)
    return {"target_chat_id": None, "is_configured": False}

def save_config(target_chat_id):
    config = {"target_chat_id": target_chat_id, "is_configured": True if target_chat_id else False}
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config, f)

# Инициализация базы данных
def init_db():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute('''
        CREATE TABLE IF NOT EXISTS moods (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            mood TEXT NOT NULL,
            date TEXT NOT NULL
        )
    ''')
    conn.commit()
    conn.close()

# Сохранение настроения в БД
def save_mood(user_id, mood):
    today = datetime.now().strftime('%Y-%m-%d')
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute('DELETE FROM moods WHERE user_id = ? AND date = ?', (user_id, today))
    cur.execute('INSERT INTO moods (user_id, mood, date) VALUES (?, ?, ?)', (user_id, mood, today))
    conn.commit()
    conn.close()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    config = load_config()
    user_id = update.message.chat_id
    
    # Если бот не настроен, просим настроить
    if not config["is_configured"]:
        await update.message.reply_text(
            "Введи команду /setup для настройки бота.\n\n"
        )
        return
    
    if user_id == config["target_chat_id"]:
        keyboard = [
            [InlineKeyboardButton(mood, callback_data=mood)] for mood in MOOD_DESCRIPTIONS.keys()
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(
            "Какое у тебя сегодня настроение, солнышко? 🌸",
            reply_markup=reply_markup
        )
    else:
        await update.message.reply_text(
            f"Привет! Бот уже настроен для пользователя с ID: {config['target_chat_id']}\n"
            "Ежедневные опросы будут отправляться только этому пользователю.\n\n"
            "Если хочешь перенастроить бота используй команду /reset"
        )

# Команда /setup - настройка бота
async def setup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    config = load_config()
    
    if config["is_configured"]:
        await update.message.reply_text(
            f"Бот уже настроен! Целевой пользователь: {config['target_chat_id']}\n\n"
        )
        return
    
    # Сохраняем ID пользователя, который вызвал /setup
    target_chat_id = update.message.chat_id
    save_config(target_chat_id)
    
    await update.message.reply_text(
        "Теперь я буду:\n"
        "• Каждый день в 19:00 спрашивать твоё настроение\n"
        "• Сохранять историю настроений\n"
        "• 1 числа каждого месяца присылать итоги\n\n"
        "Чтобы проверить работу бота, напиши /start\n\n"
    )
    
    start_scheduler(context.application)

# Команда /reset - сброс привязки пользователя
async def reset_config(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Проверяем, что команда вызывается в приватном чате
    if update.message.chat.type != "private":
        await update.message.reply_text(
            
        )
        return
    
    config = load_config()
    
    if not config["is_configured"]:
        await update.message.reply_text(
            "Бот еще не настроен. Используйте команду /setup для первоначальной настройки."
        )
        return
    
    previous_user_id = config["target_chat_id"]
    
    # Сбрасываем конфигурацию
    save_config(None)
    
    # Очищаем расписание
    schedule.clear()
    
    # Уведомление только в приватном чате
    await update.message.reply_text(
        "Конфигурация успешно сброшена!\n\n"
    )

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    chosen_mood = query.data

    config = load_config()
  
    if user_id != config["target_chat_id"]:
        await query.edit_message_text("Бот настроен для другого пользователя.")
        return

    # Сохраняем в БД
    save_mood(user_id, chosen_mood)

    description = MOOD_DESCRIPTIONS.get(chosen_mood, "Благодарю за ответ! Желаю приятного вечера)")
    await query.edit_message_text(text=f"{description}")

# Функция для отправки ежедневного опроса
async def send_daily_poll(context: ContextTypes.DEFAULT_TYPE):
    config = load_config()
    if not config["is_configured"] or not config["target_chat_id"]:
        return
    
    chat_id = config["target_chat_id"]
    keyboard = [
        [InlineKeyboardButton(mood, callback_data=mood)] for mood in MOOD_DESCRIPTIONS.keys()
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    try:
        await context.bot.send_message(
            chat_id=chat_id,
            text="Какое у тебя сегодня настроение, солнышко? 🌸",
            reply_markup=reply_markup
        )
    except Exception as e:
        print(f"Ошибка отправки сообщения: {e}")

# Функция для отправки ежемесячного отчета
async def send_monthly_report(context: ContextTypes.DEFAULT_TYPE):
    config = load_config()
    if not config["is_configured"] or not config["target_chat_id"]:
        return
    
    chat_id = config["target_chat_id"]
    
    # Определяем предыдущий месяц
    today = datetime.now()
    first_day_of_current_month = today.replace(day=1)
    last_day_of_previous_month = first_day_of_current_month - timedelta(days=1)
    previous_month_year = last_day_of_previous_month.year
    previous_month = last_day_of_previous_month.month

    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    
    # Достаем все настроения за предыдущий месяц
    cur.execute('''
        SELECT mood FROM moods 
        WHERE user_id = ? 
        AND strftime('%Y', date) = ? 
        AND strftime('%m', date) = ?
    ''', (chat_id, str(previous_month_year), f"{previous_month:02d}"))
    
    moods = [row[0] for row in cur.fetchall()]
    conn.close()

    if not moods:
        report_text = "В прошлом месяце у меня нет данных о твоем настроении."
    else:
        # Определяем самое частое настроение
        mood_counter = Counter(moods)
        most_common_mood, count = mood_counter.most_common(1)[0]
        
        # Получаем описание для этого настроения
        description = MOOD_DESCRIPTIONS.get(most_common_mood, "")

        month_name = last_day_of_previous_month.strftime("%B")
        report_text = f"За {month_name} ты была {most_common_mood.lower()}, {description}"

    try:
        await context.bot.send_message(chat_id=chat_id, text=report_text)
    except Exception as e:
        print(f"Ошибка отправки отчета: {e}")

# Планировщик задач
def start_scheduler(application):
    schedule.clear()  # Очищаем старое расписание
    schedule.every().day.at("19:00").do(lambda: application.create_task(send_daily_poll(application)))
    schedule.every().day.at("10:00").do(lambda: application.create_task(send_monthly_report(application)))
    
    # Запуск планировщика в отдельном потоке
    def run_scheduler():
        while True:
            schedule.run_pending()
            time.sleep(1)
    
    from threading import Thread
    scheduler_thread = Thread(target=run_scheduler, daemon=True)
    scheduler_thread.start()


def main():
    init_db()
    application = Application.builder().token(BOT_TOKEN).build()

    # Добавляем обработчики команд
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("setup", setup))
    application.add_handler(CommandHandler("reset", reset_config))
    application.add_handler(CallbackQueryHandler(button_handler))

    config = load_config()
    if config["is_configured"] and config["target_chat_id"]:
        print(f"Бот настроен для пользователя {config['target_chat_id']}")
        start_scheduler(application)
    else:
        print("Бот не настроен. Ожидаем команду /setup")

    print("=" * 50)
    print("Бот успешно запущен!")
    print("=" * 50)
    print("\nДоступные команды:")
    print("1. /start - Начать работу")
    print("2. /setup - Настроить бота на текущего пользователя")
    print("3. /reset - Сбросить привязку")
 
    
    application.run_polling()

if __name__ == "__main__":
    main()