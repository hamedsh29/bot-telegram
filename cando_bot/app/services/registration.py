import re

_DIGIT_TRANSLATION = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def normalize_digits(value: str) -> str:
    return value.translate(_DIGIT_TRANSLATION)


def parse_registration_details(value: str) -> dict[str, str | None]:
    """Parse `full name | mobile | optional national code` supplied by a learner."""
    parts = [part.strip() for part in value.split("|")]
    if len(parts) not in (2, 3):
        raise ValueError("اطلاعات را در دو یا سه بخش و با جداکننده | وارد کنید.")

    full_name = parts[0]
    mobile = re.sub(r"[\s\-()]", "", normalize_digits(parts[1]))
    national_code = normalize_digits(parts[2]) if len(parts) == 3 else ""

    if len(full_name) < 3 or len(full_name) > 250:
        raise ValueError("نام و نام خانوادگی باید بین ۳ تا ۲۵۰ نویسه باشد.")
    if not re.fullmatch(r"09\d{9}", mobile):
        raise ValueError("شماره همراه باید با 09 شروع شود و ۱۱ رقم داشته باشد.")
    if national_code and not re.fullmatch(r"\d{10}", national_code):
        raise ValueError("کد ملی باید دقیقاً ۱۰ رقم باشد؛ یا آن را حذف کنید.")

    return {
        "full_name": full_name,
        "mobile": mobile,
        "national_code": national_code or None,
    }
