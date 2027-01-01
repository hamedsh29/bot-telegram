from app.bot.keyboards import main_menu


def callbacks(markup):
    return [
        button.callback_data
        for row in markup.inline_keyboard
        for button in row
    ]


def test_learner_menu_does_not_expose_staff_panels():
    items = callbacks(main_menu())
    assert "main_menu:admin" not in items
    assert "main_menu:teacher" not in items
    assert "main_menu:support_panel" not in items
    assert "main_menu:social_media" not in items


def test_staff_role_panels_are_independent():
    teacher = callbacks(main_menu(is_teacher=True))
    assert "main_menu:teacher" in teacher
    assert "main_menu:support_panel" not in teacher
    assert "main_menu:social_media" not in teacher

    support = callbacks(main_menu(is_support=True))
    assert "main_menu:support_panel" in support
    assert "main_menu:teacher" not in support
    assert "main_menu:social_media" not in support

    social = callbacks(main_menu(is_social_media=True))
    assert "main_menu:social_media" in social
    assert "main_menu:teacher" not in social
    assert "main_menu:support_panel" not in social


def test_admin_menu_remains_admin_only_and_keeps_role_panels_separate():
    items = callbacks(main_menu(is_admin=True, is_teacher=True, is_support=True))
    assert "main_menu:admin" in items
    assert "main_menu:teacher" in items
    assert "main_menu:support_panel" in items
    assert "main_menu:social_media" not in items
