from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from ..config import CURRENCY, PARENT_ID, settings
from ..formatting import (
    back_menu,
    code,
    esc,
    fmt_amount,
    help_text,
    main_menu,
    operation_text,
    status_label,
    welcome_text,
)
from ..helpers import account_id, answer_text
from ..middlewares import friendly_error
from ..relay import RelayError, relay
from ..storage import db

log = logging.getLogger(__name__)
router = Router(name="common")


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    await message.answer(
        welcome_text(message.from_user.first_name),
        parse_mode="HTML",
        reply_markup=main_menu(),
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(help_text(), parse_mode="HTML", reply_markup=back_menu())


@router.callback_query(F.data.in_({"menu:main", "menu:help"}))
async def cb_menu(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if callback.data == "menu:help":
        await answer_text(callback, help_text(), parse_mode="HTML", reply_markup=back_menu())
    else:
        await answer_text(
            callback,
            "🏠 <b>القائمة الرئيسية</b>\nاختر العملية المطلوبة:",
            parse_mode="HTML",
            reply_markup=main_menu(),
        )
    await callback.answer()


@router.callback_query(F.data == "menu:cancel")
async def cb_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await answer_text(callback, "❌ تم إلغاء العملية.", reply_markup=main_menu())
    await callback.answer()


@router.message(StateFilter("*"), Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("❌ تم إلغاء العملية.", reply_markup=main_menu())


@router.message(Command("status"))
@router.callback_query(F.data == "menu:status")
async def cmd_status(target: Message | CallbackQuery) -> None:
    await answer_text(target, "⏳ جارٍ فحص الوسيط وحالة النظام...")

    lines = ["📊 <b>حالة النظام</b>\n"]
    try:
        health = await relay.health()
        lines.append(
            f"• الوسيط: ✅ متاح • المنطقة: {code(health.get('region', '؟'))} • "
            f"الدفتر: {'✅' if health.get('ledger', {}).get('mongoConfigured') else '❌'}"
        )
    except Exception as exc:
        lines.append(f"• الوسيط: ⚠️ {esc(str(exc)[:160])}")

    if relay.creds_status()["RELAY_KEY"]:
        try:
            egress = await relay.egress()
            country = str(egress.get("country", "؟"))
            flag = "✅" if country.upper() == "CA" else "⚠️"
            lines.append(f"• IP الخروج: {code(egress.get('ip', '؟'))} • الدولة: {flag} {code(country)}")
        except Exception:
            lines.append("• IP الخروج: ⚠️ تعذر الفحص")

    secrets = relay.creds_status()
    lines.append(f"• RELAY_KEY: {'✅ مضبوط' if secrets['RELAY_KEY'] else '❌ غير مضبوط'}")
    lines.append(f"• بيانات الوكيل: {'✅ مضبوطة' if secrets['AGENT_USERNAME'] and secrets['AGENT_PASSWORD'] else '❌ غير مضبوطة'}")
    lines.append(f"• توكن iChancy: {esc(relay.token_status)}")
    lines.append(f"• الصيانة: {'⛔ مفعّلة' if settings.maintenance else '✅ متاحة'}")
    lines.append(
        f"• الإحصاءات: {await db.count_users()} مستخدم • "
        f"{await db.count_players()} لاعب • {await db.count_operations()} عملية"
    )
    lines.append(f"\nإعدادات ثابتة: الوكيل الأب {code(PARENT_ID)} • العملة {code(CURRENCY)}")
    await answer_text(target, "\n".join(lines), parse_mode="HTML", reply_markup=back_menu())


@router.message(Command("history"))
@router.callback_query(F.data == "menu:history")
async def cmd_history(target: Message | CallbackQuery) -> None:
    ops = await db.list_operations(target.from_user.id, limit=10)
    if not ops:
        await answer_text(target, "🧾 لا توجد عمليات مسجّلة لك بعد.", reply_markup=back_menu())
        return
    lines = ["🧾 <b>آخر العمليات</b>\n"]
    for op in ops:
        sign = "+" if op["kind"] == "deposit" else "-"
        lines.append(
            f"• {code(op['id'])} | {status_label(op['status'])} | "
            f"{sign}{fmt_amount(abs(float(op['amount'])))} {CURRENCY} | "
            f"لاعب {code(op['player_id'])}"
        )
    await answer_text(target, "\n".join(lines), parse_mode="HTML", reply_markup=back_menu())


@router.message(Command("operation"))
async def cmd_operation(message: Message) -> None:
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await message.answer(
            "الاستخدام: <code>/operation &lt;operationId&gt;</code>",
            parse_mode="HTML",
            reply_markup=back_menu(),
        )
        return
    op_id = parts[1].strip()
    local = await db.get_operation_local(op_id)
    if local is None or local["telegram_id"] != message.from_user.id:
        await message.answer("لم أجد هذه العملية في سجل البوت المحلي.", reply_markup=back_menu())
        return
    await message.answer("⏳ جارٍ فحص العملية لدى الوسيط...")
    try:
        remote = await relay.get_operation(op_id, account_id(message.from_user.id))
        status = str(remote.get("status", local["status"]))
        if status != local["status"]:
            await db.update_operation(op_id, status)
            local["status"] = status
        await message.answer(operation_text(local, remote), parse_mode="HTML", reply_markup=back_menu())
    except RelayError as exc:
        await message.answer(friendly_error(exc), parse_mode="HTML", reply_markup=back_menu())
