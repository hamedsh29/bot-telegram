"""Free, offline-first learner language tools: bilingual mini-dictionary and quizzes."""
from __future__ import annotations

from datetime import date
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import text

from app.db.session import SessionFactory

router = Router()


class LanguageToolStates(StatesGroup):
    dictionary_query = State()


# Curated starter dictionary. It works without paid APIs or external credentials.
WORDS = [
    ("hello", "سلام", "Hello! How are you?", "سلام! حالت چطور است؟"),
    ("goodbye", "خداحافظ", "Goodbye. See you tomorrow.", "خداحافظ. فردا می‌بینمت."),
    ("please", "لطفاً", "Please open the window.", "لطفاً پنجره را باز کن."),
    ("thank you", "متشکرم", "Thank you for your help.", "برای کمکت متشکرم."),
    ("water", "آب", "I would like a glass of water.", "یک لیوان آب می‌خواهم."),
    ("book", "کتاب", "This is my English book.", "این کتاب انگلیسی من است."),
    ("school", "مدرسه", "The school is near my home.", "مدرسه نزدیک خانه من است."),
    ("teacher", "معلم", "Our teacher is kind.", "معلم ما مهربان است."),
    ("student", "دانش‌آموز", "The student is reading.", "دانش‌آموز در حال مطالعه است."),
    ("family", "خانواده", "My family lives in Semnan.", "خانواده من در سمنان زندگی می‌کند."),
    ("friend", "دوست", "She is my best friend.", "او بهترین دوست من است."),
    ("beautiful", "زیبا", "What a beautiful day!", "چه روز زیبایی!"),
    ("important", "مهم", "Practice is important.", "تمرین مهم است."),
    ("learn", "یاد گرفتن", "I learn English every day.", "من هر روز انگلیسی یاد می‌گیرم."),
    ("teach", "آموزش دادن", "They teach English at Cando.", "آن‌ها در کندو انگلیسی آموزش می‌دهند."),
    ("speak", "صحبت کردن", "Can you speak slowly?", "می‌توانی آهسته صحبت کنی؟"),
    ("listen", "گوش دادن", "Listen and repeat.", "گوش بده و تکرار کن."),
    ("read", "خواندن", "I read a story.", "من یک داستان می‌خوانم."),
    ("write", "نوشتن", "Write your name here.", "نامت را اینجا بنویس."),
    ("travel", "سفر کردن", "We travel by train.", "ما با قطار سفر می‌کنیم."),
    ("airport", "فرودگاه", "Where is the airport?", "فرودگاه کجاست؟"),
    ("restaurant", "رستوران", "Let's eat at this restaurant.", "بیا در این رستوران غذا بخوریم."),
    ("menu", "منو", "May I see the menu?", "ممکن است منو را ببینم؟"),
    ("price", "قیمت", "What is the price?", "قیمت چقدر است؟"),
    ("help", "کمک", "Can you help me?", "می‌توانی به من کمک کنی؟"),
    ("appointment", "قرار ملاقات", "I have an appointment at ten.", "من ساعت ده قرار ملاقات دارم."),
    ("comfortable", "راحت", "These shoes are comfortable.", "این کفش‌ها راحت هستند."),
    ("expensive", "گران", "This bag is too expensive.", "این کیف خیلی گران است."),
    ("cheap", "ارزان", "This shop sells cheap books.", "این فروشگاه کتاب‌های ارزان می‌فروشد."),
    ("improve", "بهبود دادن", "I want to improve my speaking.", "می‌خواهم مکالمه‌ام را بهتر کنم."),
    ("reliable", "قابل اعتماد", "She is a reliable colleague.", "او همکار قابل اعتمادی است."),
    ("borrow", "قرض گرفتن", "Can I borrow your pen?", "می‌توانم خودکارت را قرض بگیرم؟"),
    ("lend", "قرض دادن", "Could you lend me a book?", "می‌توانی کتابی به من قرض بدهی؟"),
    ("schedule", "برنامه زمانی", "Check your class schedule.", "برنامه زمانی کلاست را بررسی کن."),
    ("opportunity", "فرصت", "This is a great opportunity.", "این یک فرصت عالی است."),
    ("decision", "تصمیم", "It was a difficult decision.", "تصمیم دشواری بود."),
    ("environment", "محیط زیست؛ محیط", "We should protect the environment.", "باید از محیط زیست محافظت کنیم."),
    ("experience", "تجربه", "Learning is a valuable experience.", "یادگیری تجربه‌ای ارزشمند است."),
    ("available", "در دسترس؛ موجود", "Is this room available?", "آیا این اتاق در دسترس است؟"),
    ("crowded", "شلوغ", "The bus is crowded.", "اتوبوس شلوغ است."),
    ("suggest", "پیشنهاد دادن", "What do you suggest?", "چه پیشنهادی می‌دهی؟"),
    ("avoid", "اجتناب کردن", "Try to avoid mistakes.", "سعی کن از اشتباه‌ها اجتناب کنی."),
    ("although", "اگرچه", "Although it was late, we continued.", "اگرچه دیر وقت بود، ادامه دادیم."),
    ("instead", "به‌جای آن", "Let's walk instead of driving.", "به‌جای رانندگی پیاده برویم."),
    ("customer", "مشتری", "The customer asked for help.", "مشتری درخواست کمک کرد."),
    ("receipt", "رسید", "Keep your receipt.", "رسیدت را نگه دار."),
    ("refund", "بازپرداخت", "I would like a refund.", "می‌خواهم وجه را پس بگیرم."),
    ("neighbourhood", "محله", "This is a quiet neighbourhood.", "این محله آرام است."),
    ("difficult", "دشوار", "This question is difficult.", "این سؤال دشوار است."),
    ("happy", "خوشحال", "I am happy to see you.", "از دیدنت خوشحالم."),
    ("big", "بزرگ", "They live in a big house.", "آن‌ها در خانه‌ای بزرگ زندگی می‌کنند."),
    ("small", "کوچک", "I need a small bag.", "من به یک کیف کوچک نیاز دارم."),
    ("fast", "سریع", "She can run fast.", "او می‌تواند سریع بدود."),
    ("begin", "شروع کردن", "The class will begin soon.", "کلاس به‌زودی شروع می‌شود."),
]


WORD_RELATIONS = {
    "beautiful": ("pretty, lovely", "ugly"),
    "important": ("significant, essential", "unimportant, trivial"),
    "reliable": ("trustworthy, dependable", "unreliable"),
    "cheap": ("inexpensive, affordable", "expensive, costly"),
    "expensive": ("costly, pricey", "cheap, inexpensive"),
    "improve": ("develop, enhance", "worsen, decline"),
    "help": ("assist, support", "hinder, obstruct"),
    "difficult": ("hard, challenging", "easy, simple"),
    "happy": ("glad, pleased", "sad, unhappy"),
    "big": ("large, huge", "small, tiny"),
    "small": ("little, tiny", "big, large"),
    "fast": ("quick, rapid", "slow"),
    "begin": ("start, commence", "finish, end"),
    "crowded": ("packed, full", "empty, quiet"),
    "available": ("accessible, obtainable", "unavailable"),
}

PHRASEBOOK = {
    "daily": [
        ("Could you help me, please?", "ممکن است لطفاً کمکم کنید؟", "درخواست مؤدبانه"),
        ("I don't understand.", "متوجه نمی‌شوم.", "وقتی چیزی را متوجه نشده‌ای"),
        ("Could you repeat that?", "ممکن است آن را تکرار کنید؟", "درخواست تکرار"),
        ("What does this mean?", "این یعنی چه؟", "پرسیدن معنی"),
        ("That sounds great.", "عالی به نظر می‌رسد.", "واکنش مثبت"),
    ],
    "travel": [
        ("Where is the nearest bus stop?", "نزدیک‌ترین ایستگاه اتوبوس کجاست؟", "پرسیدن مسیر"),
        ("I'd like to book a room.", "می‌خواهم اتاقی رزرو کنم.", "هتل"),
        ("How much is a ticket to the city centre?", "بلیط تا مرکز شهر چقدر است؟", "حمل‌ونقل"),
        ("Could you show me on the map?", "ممکن است روی نقشه نشانم دهید؟", "پرسیدن مسیر"),
        ("What time does the train leave?", "قطار چه ساعتی حرکت می‌کند؟", "زمان حرکت"),
    ],
    "restaurant": [
        ("Could I see the menu, please?", "ممکن است منو را ببینم؟", "درخواست منو"),
        ("I'd like to order, please.", "می‌خواهم سفارش بدهم.", "ثبت سفارش"),
        ("Could we have the bill?", "ممکن است صورت‌حساب را بیاورید؟", "درخواست صورت‌حساب"),
        ("Does this contain nuts?", "آیا این غذا مغزها دارد؟", "پرسیدن مواد غذایی"),
        ("The food was delicious.", "غذا خوشمزه بود.", "بازخورد"),
    ],
    "shopping": [
        ("How much does this cost?", "قیمت این چقدر است؟", "پرسیدن قیمت"),
        ("Do you have this in another size?", "این را در اندازهٔ دیگری دارید؟", "پرسیدن اندازه"),
        ("Can I try it on?", "می‌توانم آن را پرو کنم؟", "اتاق پرو"),
        ("Could I have a receipt?", "ممکن است رسید بدهید؟", "درخواست رسید"),
        ("I'd like to return this item.", "می‌خواهم این کالا را پس بدهم.", "مرجوعی"),
    ],
    "work": [
        ("Could you clarify the deadline?", "ممکن است مهلت نهایی را روشن کنید؟", "محیط کار"),
        ("I'll get back to you shortly.", "به‌زودی به شما پاسخ می‌دهم.", "پاسخ حرفه‌ای"),
        ("Let's schedule a meeting.", "بیایید جلسه‌ای تنظیم کنیم.", "هماهنگی جلسه"),
        ("I appreciate your feedback.", "از بازخورد شما سپاسگزارم.", "پاسخ حرفه‌ای"),
        ("Could you send me the details?", "ممکن است جزئیات را برایم بفرستید؟", "درخواست اطلاعات"),
    ],
}


QUIZZES = {
    "vocabulary": [
        ("What is the meaning of 'reliable'?", ["قابل اعتماد", "خطرناک", "خسته", "گران"], 0,
         "Reliable یعنی قابل اعتماد؛ مثل a reliable friend."),
        ("Choose the English word for «رزرو کردن».", ["Cancel", "Book", "Borrow", "Break"], 1,
         "Book a table یعنی یک میز رزرو کردن."),
        ("What does 'improve' mean?", ["فراموش کردن", "بهبود دادن", "توضیح دادن", "پنهان کردن"], 1,
         "Improve یعنی بهتر کردن یا پیشرفت دادن."),
        ("Choose the opposite of 'cheap'.", ["Free", "Small", "Expensive", "Easy"], 2,
         "متضاد cheap واژهٔ expensive است."),
        ("Complete: I am interested ___ music.", ["on", "at", "in", "for"], 2,
         "ساختار درست interested in است."),
    ],
    "grammar": [
        ("She ___ to school every day.", ["go", "goes", "going", "gone"], 1,
         "در زمان حال ساده، برای he/she/it به فعل s یا es اضافه می‌شود."),
        ("They have lived here ___ 2020.", ["for", "since", "during", "from"], 1,
         "Since با نقطهٔ شروع زمان به کار می‌رود."),
        ("If I had more time, I ___ travel.", ["will", "would", "am", "have"], 1,
         "در شرطی نوع دوم از would + فعل ساده استفاده می‌کنیم."),
        ("I have never ___ to London.", ["be", "was", "been", "being"], 2,
         "بعد از have/has در حال کامل، شکل سوم فعل می‌آید."),
        ("This book is ___ than that one.", ["interesting", "more interesting", "most interesting", "the interesting"], 1,
         "برای صفت‌های بلندتر معمولاً از more استفاده می‌کنیم."),
    ],
    "sentence": [
        ("Choose the correct sentence.", ["She don't like tea.", "She doesn't like tea.", "She doesn't likes tea.", "She not like tea."], 1,
         "با she در منفی حال ساده از doesn't + شکل ساده فعل استفاده می‌کنیم."),
        ("Put the words in the correct order: usually / I / coffee / drink", ["Usually drink I coffee.", "I drink usually coffee.", "I usually drink coffee.", "Coffee usually I drink."], 2,
         "قید تکرار معمولاً قبل از فعل اصلی می‌آید: I usually drink coffee."),
        ("Choose the best sentence for a polite request.", ["Give me water.", "I want water now.", "Could I have some water, please?", "Water, quickly."], 2,
         "Could I have…? یک درخواست مؤدبانه و طبیعی است."),
        ("Complete: If it rains, we ___ at home.", ["stay", "stays", "stayed", "staying"], 0,
         "در شرطی نوع اول، در جملهٔ if از حال ساده استفاده می‌کنیم."),
        ("Choose the natural phrase.", ["make a decision", "do a decision", "take a decisioning", "create decision"], 0,
         "ترکیب رایج make a decision است."),
    ],
}


def learner_tools_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📖 دیکشنری فارسی ↔ انگلیسی", callback_data="language:dictionary")],
        [InlineKeyboardButton(text="🌟 واژهٔ روز", callback_data="language:word")],
        [InlineKeyboardButton(text="🧩 نکتهٔ گرامری", callback_data="language:grammar_tip")],
        [InlineKeyboardButton(text="🗂 فلش‌کارت واژگان", callback_data="language:flashcards")],
        [InlineKeyboardButton(text="💬 عبارات و اصطلاحات کاربردی", callback_data="language:phrases")],
        [InlineKeyboardButton(text="📊 کارنامهٔ بازی‌ها", callback_data="language:scores")],
    ])


def games_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🧠 بازی واژگان", callback_data="language:quiz:vocabulary")],
        [InlineKeyboardButton(text="✍️ بازی گرامر", callback_data="language:quiz:grammar")],
        [InlineKeyboardButton(text="🧱 ساخت جمله", callback_data="language:quiz:sentence")],
        [InlineKeyboardButton(text="🔥 چالش روز", callback_data="language:daily")],
        [InlineKeyboardButton(text="🗂 مرور فلش‌کارت", callback_data="language:flashcards")],
        [InlineKeyboardButton(text="📊 کارنامهٔ من", callback_data="language:scores")],
    ])


def _normalise(value: str) -> str:
    return " ".join(value.strip().lower().replace("ي", "ی").replace("ك", "ک").split())


def lookup_word(query: str) -> list[tuple[str, str, str, str]]:
    needle = _normalise(query)
    if not needle:
        return []
    exact = [row for row in WORDS if needle in {_normalise(row[0]), _normalise(row[1])}]
    if exact:
        return exact[:5]
    return [row for row in WORDS if needle in _normalise(row[0]) or needle in _normalise(row[1])][:5]


def word_of_day(today: date | None = None) -> tuple[str, str, str, str]:
    day = today or date.today()
    return WORDS[day.toordinal() % len(WORDS)]


def _question_keyboard(options: list[str], index: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=option, callback_data=f"language:answer:{index}:{choice}")]
        for choice, option in enumerate(options)
    ])


async def _show_question(target, state: FSMContext, quiz_code: str, index: int, score: int) -> None:
    questions = QUIZZES[quiz_code]
    question, options, _correct, _explanation = questions[index]
    await state.update_data(quiz_code=quiz_code, quiz_index=index, quiz_score=score)
    await target.answer(
        f"سؤال {index + 1} از {len(questions)}\n\n{question}",
        reply_markup=_question_keyboard(options, index),
    )


async def _show_flashcard(target, state: FSMContext, index: int) -> None:
    if index >= len(WORDS):
        await state.update_data(flashcard_index=0)
        await target.answer("🎉 این دور فلش‌کارت‌ها تمام شد! برای مرور دوباره از منوی ابزارهای زبان وارد شو.")
        return
    en, fa, example_en, example_fa = WORDS[index]
    await state.update_data(flashcard_index=index)
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ یاد گرفتم", callback_data=f"language:flashcard:known:{index}")],
        [InlineKeyboardButton(text="➡️ کارت بعدی", callback_data=f"language:flashcard:next:{index}")],
    ])
    await target.answer(
        f"🗂 فلش‌کارت {index + 1} از {len(WORDS)}\n\n**{en}**\n{fa}\n\nمثال: {example_en}\nترجمه: {example_fa}",
        reply_markup=keyboard,
    )


async def _finish_quiz(target, state: FSMContext, user_id: int, quiz_code: str, score: int) -> None:
    total = len(QUIZZES[quiz_code])
    async with SessionFactory() as session:
        await session.execute(text(
            "INSERT INTO language_game_attempts (telegram_id, game_code, score, total) "
            "VALUES (:telegram_id, :game_code, :score, :total)"
        ), {"telegram_id": user_id, "game_code": quiz_code, "score": score, "total": total})
        await session.commit()
    await state.clear()
    percent = round(score * 100 / total)
    await target.answer(
        f"🏁 بازی تمام شد!\nامتیاز: {score} از {total} ({percent}٪)\n"
        "برای تمرین بیشتر می‌توانی دوباره بازی کنی."
    )


@router.message(F.text == "🧠 ابزارهای زبان")
async def open_learner_tools(message: Message) -> None:
    await message.answer("ابزارهای یادگیری زبان:", reply_markup=learner_tools_keyboard())


@router.message(F.text == "🎮 بازی و سرگرمی")
async def open_games(message: Message) -> None:
    await message.answer("یک بازی را انتخاب کن:", reply_markup=games_keyboard())


@router.message(F.text == "📖 دیکشنری")
async def dictionary_start(message: Message, state: FSMContext) -> None:
    await state.set_state(LanguageToolStates.dictionary_query)
    await message.answer("واژه یا عبارت انگلیسی/فارسی را بفرست. برای خروج /cancel را بزن.")


@router.callback_query(F.data == "language:dictionary")
async def dictionary_from_menu(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(LanguageToolStates.dictionary_query)
    if callback.message:
        await callback.message.answer("واژه یا عبارت انگلیسی/فارسی را بفرست. برای خروج /cancel را بزن.")
    await callback.answer()


@router.message(LanguageToolStates.dictionary_query)
async def dictionary_lookup(message: Message, state: FSMContext) -> None:
    query = (message.text or "").strip()
    if query == "/cancel":
        await state.clear()
        await message.answer("جست‌وجوی دیکشنری لغو شد.")
        return
    matches = lookup_word(query)
    if not matches:
        await message.answer("این واژه در فرهنگ واژگان آفلاین آغازین پیدا نشد. املای دیگری را امتحان کن یا فعلاً از واژه‌های ساده‌تر استفاده کن.")
        return
    lines = []
    for en, fa, example_en, example_fa in matches:
        lines.append(f"🔹 {en} — {fa}\\nمثال: {example_en}\\nترجمه: {example_fa}")
        relations = WORD_RELATIONS.get(_normalise(en))
        if relations:
            synonyms, antonyms = relations
            lines.append(f"مترادف: {synonyms}\\nمتضاد: {antonyms}")
    await message.answer("\\n\\n".join(lines) + "\\n\\nبرای جست‌وجوی واژهٔ بعدی، آن را بفرست.")


@router.callback_query(F.data.startswith("language:") & ~F.data.startswith("language:answer:"))
async def language_actions(callback: CallbackQuery, state: FSMContext) -> None:
    action = callback.data.split(":")
    if action[1] == "phrases":
        categories = [
            ("daily", "روزمره"),
            ("travel", "سفر"),
            ("restaurant", "رستوران"),
            ("shopping", "خرید"),
            ("work", "محیط کار"),
        ]
        if len(action) == 2:
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=label, callback_data=f"language:phrases:{code}")]
                for code, label in categories
            ])
            if callback.message:
                await callback.message.answer("💬 دستهٔ عبارات کاربردی را انتخاب کن:", reply_markup=keyboard)
        elif len(action) == 3 and action[2] in PHRASEBOOK:
            lines = [f"🔹 {en}\\n{fa}\\nکاربرد: {context}" for en, fa, context in PHRASEBOOK[action[2]]]
            if callback.message:
                await callback.message.answer("💬 عبارات کاربردی\\n\\n" + "\\n\\n".join(lines))
        else:
            await callback.answer("دسته‌بندی معتبر نیست.", show_alert=True)
            return
        await callback.answer()
        return
    if action[1] == "daily":
        quiz_code = ("vocabulary", "grammar", "sentence")[date.today().toordinal() % 3]
        await state.clear()
        await state.update_data(quiz_code=quiz_code, quiz_index=0, quiz_score=0)
        if callback.message:
            await callback.message.answer("🔥 چالش امروز؛ پنج پرسش برای سنجش مهارتت!")
            await _show_question(callback.message, state, quiz_code, 0, 0)
        await callback.answer()
        return
    if action[1] == "flashcards":
        await state.update_data(flashcard_index=0)
        await _show_flashcard(callback.message, state, 0)
        await callback.answer()
        return
    if action[1] == "flashcard" and len(action) == 4:
        try:
            kind, index = action[2], int(action[3])
            data = await state.get_data()
            if kind not in {"known", "next"} or index != int(data.get("flashcard_index", -1)):
                raise ValueError
        except (ValueError, TypeError):
            await callback.answer("این کارت دیگر فعال نیست؛ مرور را دوباره شروع کن.", show_alert=True)
            return
        if kind == "known":
            en, _fa, _example_en, _example_fa = WORDS[index]
            async with SessionFactory() as session:
                await session.execute(text(
                    "INSERT INTO language_flashcard_progress (telegram_id, word, status) "
                    "VALUES (:telegram_id, :word, 'known') "
                    "ON CONFLICT (telegram_id, word) DO UPDATE SET status='known', reviewed_at=now()"
                ), {"telegram_id": callback.from_user.id, "word": en})
                await session.commit()
        await _show_flashcard(callback.message, state, index + 1)
        await callback.answer("ثبت شد" if kind == "known" else "کارت بعدی")
        return
    if action[1] == "word":
        en, fa, example_en, example_fa = word_of_day()
        if callback.message:
            await callback.message.answer(
                f"🌟 واژهٔ روز\n{en} — {fa}\nمثال: {example_en}\nترجمه: {example_fa}"
            )
        await callback.answer()
        return
    if action[1] == "grammar_tip":
        tips = [
            "حال ساده: برای عادت‌ها و واقعیت‌ها؛ برای he/she/it به فعل s/es اضافه کن.",
            "Present perfect: have/has + past participle؛ برای تجربه و ارتباط گذشته با حال.",
            "مقایسه: صفت کوتاه + er؛ صفت بلندتر با more؛ مثال: faster / more useful.",
            "حروف اضافه: interested in، good at، afraid of را به‌صورت ترکیب یاد بگیر.",
        ]
        tip = tips[date.today().toordinal() % len(tips)]
        if callback.message:
            await callback.message.answer("🧩 نکتهٔ گرامری امروز\n" + tip)
        await callback.answer()
        return
    if action[1] == "quiz" and len(action) == 3 and action[2] in QUIZZES:
        await state.clear()
        await state.set_state(None)
        await state.update_data(quiz_code=action[2], quiz_index=0, quiz_score=0)
        await _show_question(callback.message, state, action[2], 0, 0)
        await callback.answer()
        return
    if action[1] == "scores":
        async with SessionFactory() as session:
            rows = (await session.execute(text(
                "SELECT game_code, score, total, completed_at FROM language_game_attempts "
                "WHERE telegram_id=:telegram_id ORDER BY completed_at DESC LIMIT 10"
            ), {"telegram_id": callback.from_user.id})).all()
        if callback.message:
            if not rows:
                await callback.message.answer("هنوز بازی تکمیل‌شده‌ای در کارنامه‌ات ثبت نشده است.")
            else:
                lines = ["📊 ۱۰ نتیجهٔ اخیر بازی‌ها"]
                for code, score, total, completed in rows:
                    label = {"vocabulary": "واژگان", "grammar": "گرامر", "sentence": "ساخت جمله"}.get(code, code)
                    lines.append(f"{label}: {score}/{total} — {completed:%Y-%m-%d}")
                await callback.message.answer("\n".join(lines))
        await callback.answer()
        return
    await callback.answer("درخواست نامعتبر است.", show_alert=True)


@router.callback_query(F.data.startswith("language:answer:"))
async def quiz_answer(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    try:
        _, _, index_raw, choice_raw = callback.data.split(":")
        index, choice = int(index_raw), int(choice_raw)
        quiz_code = data["quiz_code"]
        current_index = int(data["quiz_index"])
        score = int(data["quiz_score"])
        questions = QUIZZES[quiz_code]
        if index != current_index or not 0 <= choice < len(questions[index][1]):
            raise ValueError
    except (ValueError, KeyError, IndexError):
        await callback.answer("این پاسخ دیگر فعال نیست؛ بازی را دوباره شروع کن.", show_alert=True)
        return
    question, options, correct, explanation = questions[index]
    is_correct = choice == correct
    score += int(is_correct)
    if callback.message:
        await callback.message.answer(
            ("✅ پاسخ درست بود. " if is_correct else f"❌ پاسخ درست: {options[correct]}. ") + explanation
        )
    next_index = index + 1
    if next_index >= len(questions):
        await _finish_quiz(callback.message, state, callback.from_user.id, quiz_code, score)
    else:
        await _show_question(callback.message, state, quiz_code, next_index, score)
    await callback.answer("ثبت شد")


@router.message(F.text == "/cancel")
async def cancel_language_flow(message: Message, state: FSMContext) -> None:
    if await state.get_state() == LanguageToolStates.dictionary_query.state:
        await state.clear()
        await message.answer("عملیات لغو شد.")
