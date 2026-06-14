import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes, \
    ConversationHandler
from database import init_db, get_vuz_list, add_review, get_reviews, get_avg_ratings
from sentiment_model import analyze_review

logging.basicConfig(level=logging.INFO)

CHOOSING_VUZ, MENU, ADD_REVIEW = range(3)
user_context = {}

# Константы
VUZ_PER_PAGE = 10
MAX_MESSAGE_LENGTH = 3800  # запас под форматирование, кнопки и подпись
SORT_NAMES = {
    "name": "по имени",
    "rating": "по общему рейтингу",
    "prepod": "по преподавателям",
    "predmety": "по предметам",
    "obshaga": "по общежитию",
    "admin": "по администрации",
    "life": "по студенческой жизни"
}

def format_rating(value):
    """Форматирует рейтинг: если None → 'NONE', иначе число с 2 знаками"""
    if value is None:
        return "NONE"
    return f"{value:.2f}"


def get_vuz_keyboard(page=0, sort="name"):
    vuzes = get_vuz_list(sort)
    start_idx = page * VUZ_PER_PAGE
    end_idx = start_idx + VUZ_PER_PAGE
    keyboard = []

    for vid, name in vuzes[start_idx:end_idx]:
        display_name = name[:30] + "..." if len(name) > 30 else name
        keyboard.append([InlineKeyboardButton(display_name, callback_data=f"vuz_{vid}")])

    navigation_buttons = []
    if page > 0:
        navigation_buttons.append(InlineKeyboardButton("⬅️ Назад", callback_data=f"page_{page - 1}"))
    if end_idx < len(vuzes):
        navigation_buttons.append(InlineKeyboardButton("Вперед ➡️", callback_data=f"page_{page + 1}"))
    if navigation_buttons:
        keyboard.append(navigation_buttons)
    keyboard.append([
        InlineKeyboardButton("⭐ Общий рейтинг", callback_data="sort_rating"),
        InlineKeyboardButton("🔤 По алфавиту", callback_data="sort_name")
    ])

    keyboard.append([
        InlineKeyboardButton("👨‍🏫 Преподаватели", callback_data="sort_prepod"),
        InlineKeyboardButton("📚 Предметы", callback_data="sort_predmety")
    ])

    keyboard.append([
        InlineKeyboardButton("🏠 Общежитие", callback_data="sort_obshaga"),
        InlineKeyboardButton("🏛️ Администрация", callback_data="sort_admin")
    ])

    keyboard.append([
        InlineKeyboardButton("🎉 Студ.жизнь", callback_data="sort_life")
    ])
    return keyboard


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_context[update.message.from_user.id] = {"sort": "name"}
    keyboard = get_vuz_keyboard(0, "name")
    reply_markup = InlineKeyboardMarkup(keyboard)
    vuz_count = len(get_vuz_list())
    text = f"Выберите вуз (всего {vuz_count} вузов, показано 1-{min(VUZ_PER_PAGE, vuz_count)}):"
    await update.message.reply_text(text, reply_markup=reply_markup)
    return CHOOSING_VUZ


async def choose_vuz(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    if data.startswith("sort_"):
        sort_type = data.split("_")[1]

        current_sort = user_context.get(query.from_user.id, {}).get("sort")
        if current_sort == sort_type:
            return CHOOSING_VUZ

        user_context[query.from_user.id]["sort"] = sort_type

        keyboard = get_vuz_keyboard(0, sort_type)
        sort_name = SORT_NAMES.get(sort_type, sort_type)

        await query.edit_message_text(
            f"Выберите вуз (сортировка: {sort_name})",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

        return CHOOSING_VUZ

    if data.startswith("page_"):
        page = int(data.split("_")[1])
        
        sort = user_context.get(query.from_user.id, {}).get("sort", "name")
        keyboard = get_vuz_keyboard(page, sort)
        vuz_count = len(get_vuz_list())
        start_idx = page * VUZ_PER_PAGE + 1
        end_idx = min((page + 1) * VUZ_PER_PAGE, vuz_count)
        sort_name = SORT_NAMES.get(sort, sort)
        text = (
            f"Выберите вуз (сортировка: {sort_name})\n"
            f"Всего {vuz_count}, показано {start_idx}-{end_idx}"
        )
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
        return CHOOSING_VUZ

    vuz_id = int(data.split("_")[1])
    user_context[query.from_user.id] = {"vuz_id": vuz_id, "offset": 0}

    keyboard = [
        [InlineKeyboardButton("Оставить отзыв", callback_data="menu_add")],
        [InlineKeyboardButton("Посмотреть отзывы", callback_data="menu_show")],
        [InlineKeyboardButton("Рейтинг вуза", callback_data="menu_rating")]
    ]

    vuzes = get_vuz_list()
    vuz_name = next((name for vid, name in vuzes if vid == vuz_id), "Неизвестный вуз")

    await query.edit_message_text(
        f"Вуз: {vuz_name}\nЧто хотите сделать?",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    return MENU


async def menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    action = query.data
    user_id = query.from_user.id

    if user_id not in user_context:
        await query.edit_message_text("Сессия устарела. Начните заново /start")
        return ConversationHandler.END

    vuz_id = user_context[user_id]["vuz_id"]

    if action == "menu_add":
        await query.edit_message_text("Напишите ваш отзыв:")
        return ADD_REVIEW

    elif action in ("menu_show", "menu_more"):
        if action == "menu_more":
            user_context[user_id]["offset"] += 5

        offset = user_context[user_id]["offset"]
        reviews = get_reviews(vuz_id, offset=offset, limit=5)

        if not reviews:
            text = "Отзывов пока нет."
            showed_all = True
        else:
            text = ""
            showed_all = True

            for r in reviews:
                review_line = (
                    f"📌 {r[0]}\n"
                    f"⭐ Общий: {format_rating(r[1])}, "
                    f"Преподаватели: {format_rating(r[2])}, "
                    f"Предметы: {format_rating(r[3])}, "
                    f"Общежитие: {format_rating(r[4])}, "
                    f"Администрация: {format_rating(r[5])}, "
                    f"Студ.жизнь: {format_rating(r[6])}\n\n"
                )

                if len(text) + len(review_line) > MAX_MESSAGE_LENGTH:
                    text += "…\n(дальше отзывы не помещаются — нажмите «Показать ещё»)"
                    showed_all = False
                    break

                text += review_line

        keyboard_buttons = []

        # Кнопка «Показать ещё» появляется, если:
        # 1. Вернулось максимальное количество (5) → возможно есть ещё
        # 2. Или текст был обрезан (не все отзывы влезли в сообщение)
        if len(reviews) == 5 or not showed_all:
            keyboard_buttons.append([InlineKeyboardButton("Показать ещё", callback_data="menu_more")])

        keyboard_buttons.append([InlineKeyboardButton("↩️ Назад в меню", callback_data="menu_back")])

        try:
            await query.message.delete()
        except:
            pass

        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text=text or "Отзывов пока нет.",
            reply_markup=InlineKeyboardMarkup(keyboard_buttons)
        )
        return MENU

    elif action == "menu_back":
        keyboard = [
            [InlineKeyboardButton("Оставить отзыв", callback_data="menu_add")],
            [InlineKeyboardButton("Посмотреть отзывы", callback_data="menu_show")],
            [InlineKeyboardButton("Рейтинг вуза", callback_data="menu_rating")]
        ]
        await query.edit_message_text(
            "Что хотите сделать?",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return MENU

    elif action == "menu_rating":
        avg = get_avg_ratings(vuz_id)
        if not avg:
            await query.edit_message_text("Рейтинга пока нет.")
        else:
            text = (
                f"📊 Средний рейтинг:\n"
                f"⭐ Общий: {avg['overall']:.2f}\n"
                f"👨‍🏫 Преподаватели: {avg['prepodavateli']:.2f}\n"
                f"📚 Предметы: {avg['predmety']:.2f}\n"
                f"🏠 Общежитие: {avg['obshaga']:.2f}\n"
                f"🏛️ Администрация: {avg['administraciya']:.2f}\n"
                f"🎉 Студ.жизнь: {avg['stud_life']:.2f}"
            )
            await query.edit_message_text(text)
        return MENU


async def add_review_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    if user_id not in user_context:
        await update.message.reply_text("Сессия устарела. Начните заново /start")
        return ConversationHandler.END

    vuz_id = user_context[user_id]["vuz_id"]
    review_text = update.message.text

    ratings = analyze_review(review_text)
    add_review(vuz_id, user_id, review_text, ratings)

    rating_display = []
    for key, value in ratings.items():
        if key == "overall":
            continue
        if value is not None:
            rating_display.append(f"{key}: {value:.2f}")

    overall_display = format_rating(ratings.get('overall', None))

    text = (
        f"✅ Отзыв сохранён!\n"
        f"⭐ Общий рейтинг: {overall_display}\n"
        f"📊 Оценки по категориям: {', '.join(rating_display) if rating_display else 'NONE'}"
    )

    await update.message.reply_text(text)

    keyboard = [
        [InlineKeyboardButton("Оставить отзыв", callback_data="menu_add")],
        [InlineKeyboardButton("Посмотреть отзывы", callback_data="menu_show")],
        [InlineKeyboardButton("Рейтинг вуза", callback_data="menu_rating")]
    ]

    await update.message.reply_text(
        "Что хотите сделать дальше?",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    return MENU


def main():
    init_db()
    app = Application.builder()\
        .token("")\
        .connect_timeout(30)\
        .read_timeout(30)\
        .build()

    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            CHOOSING_VUZ: [CallbackQueryHandler(choose_vuz)],
            MENU: [CallbackQueryHandler(menu_handler)],
            ADD_REVIEW: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_review_handler)]
        },
        fallbacks=[CommandHandler("start", start)],
    )

    app.add_handler(conv_handler)
    app.run_polling()


if __name__ == "__main__":
    main()