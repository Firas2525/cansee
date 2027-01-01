from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..config import CURRENCY
from ..formatting import back_menu, code, esc, fmt_amount, parse_amount, players_keyboard
from ..helpers import account_id, answer_text, operation_id
from ..middlewares import friendly_error
from ..relay import RelayError, relay
from ..states import FinanceStates
from ..storage import db

log = logging.getLogger(__name__)
router = Router(name="finance")


async def start_finance(target: Message | CallbackQuery, state: FSMContext, kind: str, player_id: str | None = None) -> None:
    if kind not in {"deposit", "withdraw"}:
        return
    players = await db.list_players(target.from_user.id)
    if player_id is None:
        if not players:
            await answer_text(
                target,
                "👤 لا يوجد لاعبون مرتبطون بحسابك. أنشئ لاعباً عبر /register أو اربط لاعباً عبر /link.",
                reply_markup=back_menu(),
            )
            return
        if len(players) == 1:
            player_id = players[0]["player_id"]
        else:
            await state.clear()
            title = "➕ <b>إيداع</b>\nاختر اللاعب:" if kind == "deposit" else "➖ <b>سحب</b>\nاختر اللاعب:"
            await answer_text(target, title, parse_mode="HTML", reply_markup=players_keyboard(players, kind))
            return
    elif not any(str(p["player_id"]) == str(player_id) for p in players):
        await answer_text(target, "⚠️ هذا اللاعب غير مرتبط بحسابك. اربطه أولاً عبر /link.", reply_markup=back_menu())
        return

    await state.set_state(FinanceStates.amount)
    await state.update_data(kind=kind, player_id=str(player_id))
    action = "إيداع" if kind == "deposit" else "سحب"
    await answer_text(
        target,
        f"{'⬇️' if kind == 'deposit' else '⬆️'} <b>{action} للاعب {code(player_id)}</b>\n\n"
        f"أرسل المبلغ بالـ {code(CURRENCY)} (رقم موجب فقط)، أو /cancel للإلغاء.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ إلغاء", callback_data="menu:cancel")]]),
    )


@router.message(Command("deposit"))
@router.callback_query(F.data == "menu:deposit")
async def cmd_deposit(target: Message | CallbackQuery, state: FSMContext) -> None:
    await start_finance(target, state, "deposit")


@router.message(Command("withdraw"))
@router.callback_query(F.data == "menu:withdraw")
async def cmd_withdraw(target: Message | CallbackQuery, state: FSMContext) -> None:
    await start_finance(target, state, "withdraw")


@router.callback_query(F.data.startswith("pick:"))
async def cb_pick_player(callback: CallbackQuery, state: FSMContext) -> None:
    parts = callback.data.split(":", 2)
    if len(parts) < 3:
        await callback.answer()
        return
    _, kind, player_id = parts
    await start_finance(callback, state, kind, player_id)
    await callback.answer()


@router.message(StateFilter(FinanceStates.amount))
async def receive_amount(message: Message, state: FSMContext, is_admin: bool) -> None:
    try:
        amount = parse_amount(message.text or "")
    except ValueError as exc:
        await message.answer(f"❌ {esc(exc)}")
        return
    data = await state.get_data()
    kind = data["kind"]
    player_id = data["player_id"]
    bot_account_id = account_id(message.from_user.id)
    await state.set_state(FinanceStates.confirm)
    await state.update_data(amount=amount, bot_account_id=bot_account_id)
    action = "إيداع" if kind == "deposit" else "سحب"
    preview = (
        f"🧾 <b>تأكيد {action}</b>\n\n"
        f"• اللاعب: {code(player_id)}\n"
        f"• المبلغ: <b>{fmt_amount(amount)} {CURRENCY}</b>\n"
        f"• الحساب المحلي: {code(bot_account_id)}\n"
        f"• العملة / الحالة: <code>NPS / moneyStatus=5</code>\n\n"
        "⚠️ بعد التأكيد لا يمكن التراجع، ولا تُعاد المحاولة تلقائياً عند عدم اليقين."
    )
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ تنفيذ الآن", callback_data="fin:confirm"),
                InlineKeyboardButton(text="❌ إلغاء", callback_data="menu:cancel"),
            ]
        ]
    )
    await message.answer(preview, parse_mode="HTML", reply_markup=keyboard)


@router.callback_query(F.data == "fin:confirm", StateFilter(FinanceStates.confirm))
async def execute_operation(callback: CallbackQuery, state: FSMContext, is_admin: bool) -> None:
    data = await state.get_data()
    amount = float(data["amount"])
    kind = str(data["kind"])
    player_id = str(data["player_id"])
    bot_account_id = str(data["bot_account_id"])
    tg_id = callback.from_user.id
    op_id = operation_id(tg_id, kind)

    await state.clear()
    await callback.answer()
    await answer_text(callback, "⏳ جارٍ تنفيذ العملية مع iChancy، يرجى الانتظار...")
    await db.add_operation(op_id, tg_id, bot_account_id, kind, amount if kind == "deposit" else -amount, player_id)

    try:
        if kind == "deposit":
            await relay.deposit_to_player(amount=amount, player_id=player_id, comment=op_id, bot_account_id=bot_account_id)
        else:
            await relay.withdraw_from_player(amount=amount, player_id=player_id, comment=op_id, bot_account_id=bot_account_id)
    except RelayError as exc:
        status = "unknown" if exc.kind in {"timeout", "pending", "upstream"} else "failed"
        await db.update_operation(
            op_id,
            status,
            relay_status=exc.status,
            upstream_status=exc.upstream_status,
            note=f"{exc.message} {exc.details}".strip()[:400],
        )
        warning = (
            "\n\n⚠️ <b>لا تُعد إرسال العملية الآن</b>؛ افحص الرصيد عبر /balance "
            f"والحالة عبر <code>/operation {op_id}</code> قبل أي محاولة جديدة."
            if status == "unknown"
            else ""
        )
        await answer_text(callback, friendly_error(exc) + warning, parse_mode="HTML", reply_markup=back_menu(is_admin))
        return
    except Exception as exc:
        await db.update_operation(op_id, "failed", note=str(exc)[:400])
        await answer_text(callback, friendly_error(exc), parse_mode="HTML", reply_markup=back_menu(is_admin))
        return

    await db.update_operation(op_id, "completed", relay_status=200, note="ok")
    action = "الإيداع" if kind == "deposit" else "السحب"
    lines = [
        f"✅ <b>تم {action} بنجاح</b>\n",
        f"• المبلغ: <b>{fmt_amount(amount)} {CURRENCY}</b>\n",
        f"• اللاعب: {code(player_id)}\n",
        f"• معرّف العملية: {code(op_id)}\n",
    ]
    try:
        account = await relay.get_account(bot_account_id)
        lines.append(
            f"• رصيد البوت: {fmt_amount(account.get('botBalance'))} {CURRENCY} • "
            f"رصيد iChancy: {fmt_amount(account.get('ichancyBalance'))} {CURRENCY}"
        )
    except Exception:
        pass
    await answer_text(callback, "\n".join(lines), parse_mode="HTML", reply_markup=back_menu(is_admin))


@router.message(Command("reconcile"))
async def cmd_reconcile(message: Message, is_admin: bool) -> None:
    if not is_admin:
        await message.answer("🔒 هذا الأمر متاح للمدير فقط.")
        return
    parts = (message.text or "").split()
    if len(parts) < 4 or parts[2].lower() not in {"completed", "failed"}:
        await message.answer(
            "الاستخدام: <code>/reconcile &lt;operationId&gt; &lt;completed|failed&gt; &lt;upstreamStatus&gt; [reason]</code>\n"
            "⚠️ استخدمه فقط بعد التحقق يدوياً من سجل iChancy.",
            parse_mode="HTML",
            reply_markup=back_menu(is_admin),
        )
        return
    op_id, outcome = parts[1].strip(), parts[2].lower()
    try:
        upstream_status = int(parts[3])
    except ValueError:
        await message.answer("❌ upstreamStatus يجب أن يكون رقماً (مثل 200 أو 422).")
        return
    reason = " ".join(parts[4:])[:300]
    local = await db.get_operation_local(op_id)
    if local is None:
        await message.answer("❌ العملية غير موجودة في السجل المحلي للبوت.")
        return

    await message.answer("⏳ جارٍ مطابقة العملية...")
    try:
        await relay.reconcile_operation(
            operation_id=op_id,
            direction=local["kind"],
            outcome=outcome,
            upstream_status=upstream_status,
            upstream_body='{"status":true,"manualVerification":true}',
            bot_account_id=local["bot_account_id"],
            reason=reason or "manual verification",
        )
        await db.update_operation(op_id, outcome, note=f"reconciled({outcome}, upstream={upstream_status})")
        await message.answer(
            f"✅ تمت مطابقة العملية {code(op_id)} بالحالة {code(outcome)}.",
            parse_mode="HTML",
            reply_markup=back_menu(is_admin),
        )
    except Exception as exc:
        await message.answer(friendly_error(exc), parse_mode="HTML", reply_markup=back_menu(is_admin))
