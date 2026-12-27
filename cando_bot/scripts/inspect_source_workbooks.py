from pathlib import Path
from app.services.excel_import import read_course_rows, read_student_rows

ROOT = Path(__file__).resolve().parents[1]
COURSES = Path('/mnt/data/files/AcPYZ2Kt.xlsx')
STUDENTS = Path('/mnt/data/files/ssZxplkT.xlsx')

courses = read_course_rows(COURSES)
students = read_student_rows(STUDENTS)
print(f'courses_rows={len(courses)}')
print(f'course_price_unit=IRR')
print(f'course_zero_price_rows={sum(x["price_irr"] == 0 for x in courses)}')
print(f'course_zero_session_rows={sum(x["sessions"] == 0 for x in courses)}')
print(f'course_departments={len({x["department"] for x in courses})}')
print(f'student_rows={len(students)}')
print(f'student_rows_with_name={sum(bool(x["full_name"]) for x in students)}')
print(f'student_rows_with_national_code={sum(bool(x["national_code"]) for x in students)}')
print(f'student_rows_with_mobile={sum(bool(x["student_mobile"]) for x in students)}')
print('No personal data is printed.')
