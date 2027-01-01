from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class RegisterStates(StatesGroup):
    editing = State()  # اختيار الحقل أو إدخال قيمة مخصّصة
    login = State()
    email = State()
    password = State()


class PlayerLink(StatesGroup):
    player_id = State()


class FinanceStates(StatesGroup):
    amount = State()
    confirm = State()
