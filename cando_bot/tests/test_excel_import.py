from pathlib import Path
import pytest
from app.services.excel_import import read_course_rows, read_student_rows

COURSE_FILE = Path('/mnt/data/files/AcPYZ2Kt.xlsx')
STUDENT_FILE = Path('/mnt/data/files/ssZxplkT.xlsx')


def test_real_course_workbook_has_57_rows_and_irr_prices():
    if not COURSE_FILE.exists():
        pytest.skip("Original course workbook is not mounted in this environment")
    rows = read_course_rows(COURSE_FILE)
    assert len(rows) == 57
    assert rows[0]['title'] == 'Candokids'
    assert rows[0]['price_irr'] == 18_900_000
    assert any(r['title'] == 'تعیین سطح' and r['price_irr'] == 0 for r in rows)
    assert any(r['title'].strip().lower() == 'private class' and r['price_irr'] == 0 for r in rows)


def test_real_student_workbook_preserves_source_fields():
    if not STUDENT_FILE.exists():
        pytest.skip("Original student workbook is not mounted in this environment")
    rows = read_student_rows(STUDENT_FILE)
    assert len(rows) == 231
    assert rows[0]['language'] == 'انگلیسی'
    assert 'column_34' in rows[0]['raw_data']
    assert rows[-1]['source_row_number'] == 249


def test_course_model_values_maps_raw_excel_data_to_model_metadata():
    if not COURSE_FILE.exists():
        pytest.skip("Original course workbook is not mounted in this environment")
    from app.services.excel_import import course_model_values, read_course_rows

    row = read_course_rows(COURSE_FILE)[0]
    values = course_model_values(row, department_id=7)

    assert values['metadata_json'] == row['raw_data']
    assert 'raw_data' not in values
    assert values['department_id'] == 7
