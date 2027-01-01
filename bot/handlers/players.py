from __future__ import annotations

import logging
import re

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..formatting import back_menu, code, generate_email, generate_login, generate_password
from ..helpers import account_id, answer_text
from ..middlewares import friendly_error
from ..relay import relay
from ..states import PlayerLink, RegisterStates
from ..storage import db

log = logging.getLogger(__name__)
router = Router(name="players")

LOGIN_RE = re.compile(r"^[A-Za-z0-9_.-]{3,40}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def draft_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ إنشاء اللاعب", callback_data="reg:confirm"),
                InlineKeyboardButton(text="✏️ اسم الدخول", callback_data="reg:edit:login"),
            ],
            [
                InlineKeyboardButton(text="✏️ البريد", callback_data="reg:edit:email"),
                InlineKeyboardButton(text="✏️ كلمة المرور", callback_data="reg:edit:password"),
            ],
            [InlineKeyboardButton(text="❌ إلغاء", callback_data="menu:cancel")],
        ]
    )


def draft_text(draft: dict[str, str]) -> str:
    return (
        "🆕 <b>بيانات اللاعب الجديد</b>\n\n"
        f"• اسم الدخول (login): {code(draft['login'])}\n"
        f"• البريد (email): {code(draft['email'])}\n"
        f"• كلمة المرور المؤقتة: {code(draft['password'])}\n"
        f"• الوكيل الأب (parentId): <code>2930767</code>\n"
        f"• الحساب المحلي: {code(draft['bot_account_id'])}\n\n"
        "يمكنك تعديل أي حقل قبل الإنشاء. بعد النجاح ستُعرض البيانات مرة واحدة فقط، فاحفظها."
    )


def extract_player_id(result: object) -> str | None:
    if isinstance(result, (int, float)) and not isinstance(result, bool):
        return str(int(result))
    if isinstance(result, str) and result.strip().isdigit():
        return result.strip()
    if isinstance(result, dict):
        for key in ("id", "playerId", "player_id", "userId", "affiliateId", "UserId"):
            val = result.get(key)
            if val and str(val).strip().isdigit():
                return str(val).strip()
    return None


@router.message(Command("register"))
@router.callback_query(F.data == "menu:register")
async def start_register(target: Message | CallbackQuery, state: FSMContext) -> None:
    tg_id = target.from_user.id
    login = generate_login(tg_id)
    draft = {
        "login": login,
        "email": generate_email(login),
        "password": generate_password(),
        "bot_account_id": account_id(tg_id),
    }
    await state.set_state(RegisterStates.editing)
    await state.update_data(draft=draft)
    await answer_text(target, draft_text(draft), parse_mode="HTML", reply_markup=draft_keyboard())


@router.callback_query(F.data.startswith("reg:edit:"))
async def edit_draft(callback: CallbackQuery, state: FSMContext) -> None:
    field = callback.data.split(":", 2)[2]
    labels = {
        "login": "اسم الدخول (3-40 حرفاً: حروف، أرقام، _ . -):",
        "email": "البريد الإلكتروني الجديد للاعب:",
        "password": "كلمة المرور المؤقتة (3 أحرف على الأقل):",
    }
    if field not in labels:
        await callback.answer()
        return
    state_map = {
        "login": RegisterStates.login,
        "email": RegisterStates.email,
        "password": RegisterStates.password,
    }
    await state.set_state(state_map[field])
    await answer_text(
        callback,
        f"✏️ أرسل {labels[field]}",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text="🔙 رجوع للبيانات", callback_data="reg:back"),
                    InlineKeyboardButton(text="❌ إلغاء", callback_data="menu:cancel"),
                ]
            ]
        ),
    )
    await callback.answer()


@router.callback_query(F.data == "reg:back")
async def back_to_draft(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    draft = data.get("draft")
    if not draft:
        await state.clear()
        await answer_text(callback, "انتهت جلسة الإنشاء.", reply_markup=back_menu())
        await callback.answer()
        return
    await state.set_state(RegisterStates.editing)
    await answer_text(callback, draft_text(draft), parse_mode="HTML", reply_markup=draft_keyboard())
    await callback.answer()


@router.message(StateFilter(RegisterStates.login, RegisterStates.email, RegisterStates.password))
async def save_draft_field(message: Message, state: FSMContext) -> None:
    current = await state.get_state()
    value = (message.text or "").strip()
    field = {
        "RegisterStates:login": "login",
        "RegisterStates:email": "email",
        "RegisterStates:password": "password",
    }.get(str(current))
    if field == "login" and not LOGIN_RE.fullmatch(value):
        await message.answer("❌ اسم الدخول غير صالح. استخدم 3-40 حرفاً (أرقام/حروف/ _ . -).")
        return
    if field == "email" and not EMAIL_RE.fullmatch(value):
        await message.answer("❌ صيغة البريد غير صحيحة.")
        return
    if field == "password" and not (3 <= len(value) <= 64):
        await message.answer("❌ كلمة المرور يجب أن تكون بين 3 و64 حرفاً.")
        return
    data = await state.get_data()
    draft = dict(data.get("draft", {}))
    draft[field] = value
    await state.update_data(draft=draft)
    await state.set_state(RegisterStates.editing)
    await message.answer(draft_text(draft), parse_mode="HTML", reply_markup=draft_keyboard())


@router.callback_query(F.data == "reg:confirm")
async def confirm_register(callback: CallbackQuery, state: FSMContext, is_admin: bool) -> None:
    data = await state.get_data()
    draft = data.get("draft")
    if not draft:
        await state.clear()
        await answer_text(callback, "انتهت جلسة الإنشاء، ابدأ من جديد عبر /register.")
        await callback.answer()
        return

    await callback.answer("⏳ جارٍ إنشاء اللاعب في iChancy...")
    try:
        result = await relay.register_player(
            login=draft["login"],
            email=draft["email"],
            password=draft["password"],
            bot_account_id=draft["bot_account_id"],
        )
    except Exception as exc:
        await answer_text(callback, friendly_error(exc), parse_mode="HTML", reply_markup=back_menu(is_admin))
        return

    await state.clear()
    player_id = extract_player_id(result.get("result"))
    if player_id:
        await db.add_player(
            callback.from_user.id,
            player_id=player_id,
            login=draft["login"],
            email=draft["email"],
            bot_account_id=draft["bot_account_id"],
            note="created_by_bot",
        )

    lines = [
        "✅ <b>تم إنشاء اللاعب بنجاح</b>\n",
        f"• Player ID: {code(player_id) if player_id else '⚠️ لم يُعاد رقم اللاعب — استخدم /link'}\n",
        f"• Login: {code(draft['login'])}\n",
        f"• Email: {code(draft['email'])}\n",
        f"• Password: {code(draft['password'])}\n\n",
        "🔐 <b>احفظ هذه البيانات الآن</b>، لن تُعرض كلمة المرور مرة أخرى.",
    ]
    await answer_text(callback, "\n".join(lines), parse_mode="HTML", reply_markup=back_menu(is_admin))


@router.message(Command("link"))
@router.callback_query(F.data == "menu:link")
async def start_link(target: Message | CallbackQuery, state: FSMContext, is_admin: bool) -> None:
    parts = (target.text or "").split(maxsplit=1) if isinstance(target, Message) else []
    if len(parts) > 1:
        player_id = parts[1].strip()
        if not player_id.isdigit():
            await target.answer("❌ رقم اللاعب يجب أن يكون رقماً. الاستخدام: <code>/link 123456</code>", parse_mode="HTML")
            return
        await db.add_player(target.from_user.id, player_id=player_id)
        await target.answer(
            f"✅ تم ربط اللاعب {code(player_id)} بحسابك.",
            parse_mode="HTML",
            reply_markup=back_menu(is_admin),
        )
        return
    await state.set_state(PlayerLink.player_id)
    await answer_text(target, "أرسل <b>رقم اللاعب (Player ID)</b> المرتبط بالوكيل 2930767:", parse_mode="HTML", reply_markup=cancel_button())


@router.message(StateFilter(PlayerLink.player_id))
async def finish_link(message: Message, state: FSMContext, is_admin: bool) -> None:
    player_id = (message.text or "").strip()
    if not player_id.isdigit():
        await message.answer("❌ أدخل رقماً فقط، أو اضغط إلغاء.")
        return
    await state.clear()
    await db.add_player(message.from_user.id, player_id=player_id)
    await message.answer(
        f"✅ تم ربط اللاعب {code(player_id)} بحسابك.",
        parse_mode="HTML",
        reply_markup=back_menu(is_admin),
    )


@router.message(Command("players"))
@router.callback_query(F.data == "menu:players")
async def list_players(target: Message | CallbackQuery, is_admin: bool) -> None:
    players = await db.list_players(target.from_user.id)
    if not players:
        await answer_text(
            target,
            "👤 لا يوجد لاعبون مرتبطون بحسابك بعد.\nاستخدم /register لإنشاء لاعب أو /link لربط لاعب موجود.",
            reply_markup=back_menu(is_admin),
        )
        return
    rows = []
    for p in players:
        label = f"#{p['player_id']}" + (f" • {p['login']}" if p["login"] else "")
        rows.append([InlineKeyboardButton(text=label, callback_data=f"player:info:{p['player_id']}")])
    rows.append([InlineKeyboardButton(text="🔙 القائمة", callback_data="menu:main_admin" if is_admin else "menu:main")])
    await answer_text(target, "👤 <b>لاعبوك</b>\nاختر لاعباً لعرض التفاصيل:", parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("player:info:"))
async def player_info(callback: CallbackQuery, is_admin: bool) -> None:
    player_id = callback.data.split(":", 2)[2]
    player = await db.get_player(callback.from_user.id, player_id)
    if not player:
        await callback.answer("لم يُعثر على اللاعب", show_alert=True)
        return
    text = (
        "👤 <b>تفاصيل اللاعب</b>\n\n"
        f"• Player ID: {code(player['player_id'])}\n"
        f"• Login: {code(player['login']) if player['login'] else '—'}\n"
        f"• Email: {code(player['email']) if player['email'] else '—'}\n"
        f"• الحساب المحلي: {code(player['bot_account_id'])}\n"
    )
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="➕ إيداع", callback_data=f"pick:deposit:{player_id}"),
                InlineKeyboardButton(text="➖ سحب", callback_data=f"pick:withdraw:{player_id}"),
            ],
            [
                InlineKeyboardButton(text="🗑 فصل الربط", callback_data=f"unlink:{player_id}"),
                InlineKeyboardButton(text="🔙 رجوع", callback_data="menu:players"),
            ],
        ]
    )
    await answer_text(callback, text, parse_mode="HTML", reply_markup=keyboard)
    await callback.answer()


@router.callback_query(F.data.startswith("unlink:"))
async def unlink_player(callback: CallbackQuery, is_admin: bool) -> None:
    player_id = callback.data.split(":", 1)[1]
    await db.delete_player(callback.from_user.id, player_id)
    await answer_text(callback, f"✅ تم فصل اللاعب {code(player_id)}.", parse_mode="HTML", reply_markup=back_menu(is_admin))
    await callback.answer()
