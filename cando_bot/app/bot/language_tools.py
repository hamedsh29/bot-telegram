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
    scenario_reply = State()
    writing_input = State()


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


SCENARIOS = {
    "cafe": {"title": "در کافه", "turns": [
        ("Hello! What would you like to drink?", ("coffee", "tea", "water", "juice"), "سفارش نوشیدنی را با جملهٔ کامل بیان کن؛ مثلاً: I'd like a coffee, please."),
        ("Would you like anything to eat?", ("sandwich", "cake", "salad", "nothing"), "دربارهٔ خوراکی موردنظرت پاسخ بده؛ مثلاً: A sandwich, please."),
        ("How would you like to pay?", ("cash", "card"), "روش پرداخت را بگو؛ مثلاً: By card, please."),
    ]},
    "shop": {"title": "در فروشگاه لباس", "turns": [
        ("Hello! Can I help you?", ("looking", "shirt", "jacket", "trousers"), "بگو دنبال چه چیزی هستی؛ مثلاً: I'm looking for a shirt."),
        ("What size do you need?", ("small", "medium", "large"), "اندازهٔ موردنظرت را با جمله بیان کن."),
        ("Would you like to try it on?", ("yes", "please", "no", "thank"), "پاسخ مؤدبانه بده؛ مثلاً: Yes, please."),
    ]},
    "travel": {"title": "در ایستگاه قطار", "turns": [
        ("Good morning. Where would you like to go?", ("london", "city", "station"), "مقصدت را بگو؛ مثلاً: I'd like to go to London."),
        ("Would you like a single or return ticket?", ("single", "return"), "نوع بلیت را انتخاب کن و با جمله پاسخ بده."),
        ("What time would you prefer?", ("morning", "afternoon", "evening"), "زمان مناسب را بگو؛ مثلاً: In the morning, please."),
    ]},
    "interview": {"title": "مصاحبهٔ شغلی", "turns": [
        ("Could you tell me a little about yourself?", ("i am", "my name", "teacher", "work"), "خودت را در دو جمله معرفی کن."),
        ("Why are you interested in this position?", ("because", "experience", "learn", "work"), "حداقل یک دلیل با because بیان کن."),
        ("What is one of your strengths?", ("good", "strong", "organised", "creative", "communication"), "یک توانایی مثبت را با مثال کوتاه توضیح بده."),
    ]},
}

READING_TASKS = [
    {"title": "A Busy Morning", "passage": "Sara usually gets up at seven. She has breakfast and walks to the bus stop. Today, it is raining, so her brother is driving her to school.", "question": "Why is Sara's brother driving her today?", "options": ["She is late.", "It is raining.", "The bus is free.", "She is tired."], "answer": 1, "explanation": "The passage says it is raining today."},
    {"title": "A Weekend Plan", "passage": "Tom and his friends are planning a picnic for Saturday. They will meet at the park at ten. Everyone is bringing something to eat or drink.", "question": "Where will the friends meet?", "options": ["At a café.", "At school.", "At the park.", "At Tom's house."], "answer": 2, "explanation": "They will meet at the park at ten."},
    {"title": "The New Library", "passage": "The new library is opposite the town hall. It opens at nine every morning except Sunday. Students can borrow up to three books for two weeks.", "question": "How many books can a student borrow?", "options": ["Two", "Three", "Four", "Five"], "answer": 1, "explanation": "Students can borrow up to three books."},
]

WRITING_PROMPTS = [
    "Write 3–5 sentences about your daily routine. Try to use usually, sometimes, and after.",
    "Write a short message to invite a friend to a café. Include a time and a place.",
    "Describe a place in your city in 4–5 sentences. Use at least two adjectives.",
]
COMMON_WRITING_FIXES = [
    ("i am", "I am", "حرف I همیشه بزرگ نوشته می‌شود."),
    ("he go ", "he goes ", "در حال ساده برای he/she/it به فعل s یا es اضافه می‌شود."),
    ("she go ", "she goes ", "در حال ساده برای he/she/it به فعل s یا es اضافه می‌شود."),
    ("he don't", "he doesn't", "برای he/she/it از doesn't استفاده کن."),
    ("she don't", "she doesn't", "برای he/she/it از doesn't استفاده کن."),
    ("in monday", "on Monday", "برای روزهای هفته از on استفاده می‌کنیم."),
    ("discuss about", "discuss", "فعل discuss بدون about به کار می‌رود."),
]


def assess_scenario_reply(reply: str, expected_keywords: tuple[str, ...]) -> str:
    normal = _normalise(reply)
    if len(normal.split()) < 3:
        return "پاسخت کوتاه است. سعی کن یک جملهٔ کامل با فاعل و فعل بسازی."
    if any(_normalise(word) in normal for word in expected_keywords):
        return "آفرین! پاسخ تو به موقعیت مرتبط است. حالا سعی کن آن را با تلفظ واضح و جملهٔ کامل بیان کنی."
    return "جمله‌ات ثبت شد. برای مرتبط‌تر شدن پاسخ، از واژه‌های راهنما استفاده کن و یک جملهٔ کامل بساز."


def review_writing(text_value: str) -> list[str]:
    value = text_value.strip()
    words = value.split()
    feedback = []
    if len(words) < 12:
        feedback.append("متن کوتاه است؛ برای تمرین بیشتر دست‌کم ۱۲ واژه بنویس.")
    else:
        feedback.append(f"طول متن مناسب تمرین کوتاه است: {len(words)} واژه.")
    if value and value[0].islower():
        feedback.append("ابتدای متن را با حرف بزرگ شروع کن.")
    if value and value[-1] not in ".!?":
        feedback.append("در پایان جمله از نقطه یا علامت مناسب استفاده کن.")
    lowered = _normalise(value)
    found = False
    for wrong, right, explanation in COMMON_WRITING_FIXES:
        if wrong in lowered:
            feedback.append(f"پیشنهاد اصلاح: «{right}» — {explanation}")
            found = True
    if not found:
        feedback.append("خطای پرتکرارِ موجود در فهرست بررسی آفلاین پیدا نشد؛ این به معنی تصحیح کامل دستور زبان نیست.")
    return feedback


def learner_tools_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📖 دیکشنری فارسی ↔ انگلیسی", callback_data="language:dictionary")],
        [InlineKeyboardButton(text="🌟 واژهٔ روز", callback_data="language:word")],
        [InlineKeyboardButton(text="🧩 نکتهٔ گرامری", callback_data="language:grammar_tip")],
        [InlineKeyboardButton(text="🗂 فلش‌کارت واژگان", callback_data="language:flashcards")],
        [InlineKeyboardButton(text="💬 عبارات و اصطلاحات کاربردی", callback_data="language:phrases")],
        [InlineKeyboardButton(text="🗣 مکالمهٔ موقعیت‌محور", callback_data="language:scenarios")],
        [InlineKeyboardButton(text="📖 درک مطلب", callback_data="language:reading")],
        [InlineKeyboardButton(text="✍️ تمرین نوشتن", callback_data="language:writing")],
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


@router.callback_query(F.data == "language:open_tools")
async def open_learner_tools_inline(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.answer("ابزارهای یادگیری زبان:", reply_markup=learner_tools_keyboard())
    await callback.answer()


@router.message(F.text == "🎮 بازی و سرگرمی")
async def open_games(message: Message) -> None:
    await message.answer("یک بازی را انتخاب کن:", reply_markup=games_keyboard())


@router.callback_query(F.data == "language:open_games")
async def open_games_inline(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.answer("یک بازی را انتخاب کن:", reply_markup=games_keyboard())
    await callback.answer()


@router.message(F.text == "📖 دیکشنری")
async def dictionary_start(message: Message, state: FSMContext) -> None:
    await state.set_state(LanguageToolStates.dictionary_query)
    await message.answer("واژه یا عبارت انگلیسی/فارسی را بفرست.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="لغو جست‌وجو", callback_data="language:cancel")]]))


@router.callback_query(F.data == "language:dictionary")
async def dictionary_from_menu(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(LanguageToolStates.dictionary_query)
    if callback.message:
        await callback.message.answer("واژه یا عبارت انگلیسی/فارسی را بفرست.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="لغو جست‌وجو", callback_data="language:cancel")]]))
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
        lines.append(f"🔹 {en} — {fa}\nمثال: {example_en}\nترجمه: {example_fa}")
        relations = WORD_RELATIONS.get(_normalise(en))
        if relations:
            synonyms, antonyms = relations
            lines.append(f"مترادف: {synonyms}\nمتضاد: {antonyms}")
    await message.answer("\n\n".join(lines) + "\n\nبرای جست‌وجوی واژهٔ بعدی، آن را بفرست.")


@router.callback_query(F.data.startswith("language:") & ~F.data.startswith("language:answer:"))
async def language_actions(callback: CallbackQuery, state: FSMContext) -> None:
    action = callback.data.split(":")
    if action[1] == "cancel":
        await state.clear()
        if callback.message:
            await callback.message.answer("تمرین لغو شد.")
        await callback.answer()
        return
    if action[1] == "scenarios":
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=item["title"], callback_data=f"language:scenario:{key}")]
            for key, item in SCENARIOS.items()
        ])
        if callback.message:
            await callback.message.answer("🗣 موقعیت مکالمه را انتخاب کن. به انگلیسی پاسخ بده:", reply_markup=keyboard)
        await callback.answer()
        return
    if action[1] == "scenario" and len(action) == 3 and action[2] in SCENARIOS:
        key = action[2]
        await state.set_state(LanguageToolStates.scenario_reply)
        await state.update_data(scenario_code=key, scenario_index=0)
        prompt, _keywords, _hint = SCENARIOS[key]["turns"][0]
        cancel_keyboard = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="لغو تمرین", callback_data="language:cancel")]])
        if callback.message:
            await callback.message.answer(f"🎭 {SCENARIOS[key]['title']}\nطرف مقابل: {prompt}\n\nپاسخت را به انگلیسی بنویس.", reply_markup=cancel_keyboard)
        await callback.answer()
        return
    if action[1] == "reading" or action[1] == "reading_next":
        task_index = 0 if action[1] == "reading" else (int(action[2]) if len(action) == 3 else 0)
        if not 0 <= task_index < len(READING_TASKS):
            await callback.answer("همهٔ متن‌های این مجموعه را خوانده‌ای.", show_alert=True)
            return
        task = READING_TASKS[task_index]
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=option, callback_data=f"language:reading_answer:{task_index}:{i}")]
            for i, option in enumerate(task["options"])
        ])
        if callback.message:
            await callback.message.answer(f"📖 متن {task_index + 1} از {len(READING_TASKS)} — {task['title']}\n\n{task['passage']}\n\n{task['question']}", reply_markup=keyboard)
        await callback.answer()
        return
    if action[1] == "reading_answer" and len(action) == 4:
        try:
            task_index, choice = int(action[2]), int(action[3])
            task = READING_TASKS[task_index]
            if not 0 <= choice < len(task["options"]):
                raise ValueError
        except (ValueError, IndexError):
            await callback.answer("پاسخ نامعتبر است.", show_alert=True)
            return
        correct = choice == task["answer"]
        if callback.message:
            next_index = task_index + 1
            next_keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="متن بعدی ➡️", callback_data=f"language:reading_next:{next_index}")]
            ]) if next_index < len(READING_TASKS) else None
            result_text = ("✅ درست است. " if correct else f"❌ پاسخ درست: {task['options'][task['answer']]}. ") + task["explanation"]
            if next_keyboard:
                result_text += "\n\nبرای ادامه، متن بعدی را انتخاب کن."
            else:
                result_text += "\n\n🎉 این مجموعهٔ درک مطلب تمام شد."
            await callback.message.answer(result_text, reply_markup=next_keyboard)
        await callback.answer("ثبت شد")
        return
    if action[1] == "writing":
        prompt = WRITING_PROMPTS[date.today().toordinal() % len(WRITING_PROMPTS)]
        await state.set_state(LanguageToolStates.writing_input)
        cancel_keyboard = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="لغو تمرین", callback_data="language:cancel")]])
        if callback.message:
            await callback.message.answer("✍️ موضوع نوشتن امروز:\n" + prompt + "\n\nمتنت را به انگلیسی بفرست. بررسی اولیه به‌صورت آفلاین انجام می‌شود.", reply_markup=cancel_keyboard)
        await callback.answer()
        return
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
            lines = [f"🔹 {en}\n{fa}\nکاربرد: {context}" for en, fa, context in PHRASEBOOK[action[2]]]
            if callback.message:
                await callback.message.answer("💬 عبارات کاربردی\n\n" + "\n\n".join(lines))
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




@router.message(LanguageToolStates.scenario_reply)
async def scenario_reply(message: Message, state: FSMContext) -> None:
    if (message.text or "").strip() == "/cancel":
        await state.clear()
        await message.answer("تمرین مکالمه لغو شد.")
        return
    data = await state.get_data()
    key = data.get("scenario_code")
    index = int(data.get("scenario_index", 0))
    if key not in SCENARIOS or not 0 <= index < len(SCENARIOS[key]["turns"]):
        await state.clear()
        await message.answer("تمرین مکالمه پایان یافته است. از منوی ابزارهای زبان دوباره شروع کن.")
        return
    _prompt, keywords, hint = SCENARIOS[key]["turns"][index]
    feedback = assess_scenario_reply(message.text or "", keywords)
    await message.answer("بازخورد تمرین: " + feedback + "\nراهنما: " + hint)
    next_index = index + 1
    if next_index >= len(SCENARIOS[key]["turns"]):
        await state.clear()
        await message.answer("🎉 مکالمهٔ موقعیت‌محور تمام شد! این تمرین ارزیابی هوش مصنوعی یا تشخیص تلفظ نیست؛ بازخورد آن بر پایهٔ قواعد سادهٔ آفلاین است.")
        return
    await state.update_data(scenario_index=next_index)
    next_prompt, _next_keywords, _next_hint = SCENARIOS[key]["turns"][next_index]
    await message.answer(f"طرف مقابل: {next_prompt}\n\nپاسخت را به انگلیسی بنویس.")


@router.message(LanguageToolStates.writing_input)
async def writing_input(message: Message, state: FSMContext) -> None:
    value = message.text or ""
    if value.strip() == "/cancel":
        await state.clear()
        await message.answer("تمرین نوشتن لغو شد.")
        return
    if len(value.strip()) < 2:
        await message.answer("لطفاً متن انگلیسی‌ات را بفرست.")
        return
    feedback = review_writing(value)
    await state.clear()
    await message.answer("📝 بازخورد اولیهٔ نوشتار:\n" + "\n".join(f"• {item}" for item in feedback) + "\n\nاین بررسی آفلاین و محدود است؛ هنوز جایگزین تصحیح کامل معلم یا ابزار هوشمند نیست.")


@router.message(F.text == "/cancel")
async def cancel_language_flow(message: Message, state: FSMContext) -> None:
    if await state.get_state() == LanguageToolStates.dictionary_query.state:
        await state.clear()
        await message.answer("عملیات لغو شد.")
