from __future__ import annotations

import html
import re
import secrets
import string
from decimal import Decimal, InvalidOperation
from typing import Any

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .config import CURRENCY, PARENT_ID

STATUS_LABELS = {
    "pending": "⏳ قيد التنفيذ",
    "completed": "✅ مكتملة",
    "failed": "❌ فاشلة",
    "unknown": "⚠️ نتيجة غير مؤكدة",
    "provider_error": "⛔ خطأ من المزوّد",
}


def esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=False)


def code(value: Any) -> str:
    return f"<code>{esc(value)}</code>"


def fmt_amount(value: Any) -> str:
    try:
        dec = Decimal(str(value))
        if dec == dec.to_integral_value():
            text = f"{int(dec):,}"
        else:
            text = f"{dec:,.2f}".rstrip("0").rstrip(".")
        return text
    except (InvalidOperation, ValueError):
        return str(value)


def parse_amount(raw: str) -> float:
    """يقبل 20000 و 20,000 و 20.000 و 150.5 و 150,5 و 1,234,567.89."""
    text = re.sub(r"(?i)\s*nps\s*$", "", raw.strip()).replace(" ", "")
    if not text or not re.fullmatch(r"[\d.,]+", text):
        raise ValueError("أدخل رقماً صحيحاً موجباً، مثال: 20000 أو 150.5")

    separators = [c for c in text if c in ".,"]
    if len(separators) > 1:
        # آخر فاصل هو العشري، والباقي فواصل آلاف
        dec_sep = separators[-1]
        thousands = [c for c in ".," if c != dec_sep]
        cleaned = re.sub(r"[" + re.escape("".join(thousands)) + r"]", "", text)
        integer_part, decimal_part = cleaned.rsplit(dec_sep, 1)
        if not integer_part or not re.fullmatch(r"\d{1,4}", decimal_part):
            raise ValueError("صيغة الرقم غير صحيحة")
        text = f"{integer_part}.{decimal_part}"
    elif separators:
        sep = separators[0]
        left, right = text.split(sep)
        # 3 أرقام بعد الفاصل = فاصل آلاف (20,000)، وإلا عشري (150,5)
        if len(right) == 3 and left:
            text = left + right
        else:
            if not re.fullmatch(r"\d{1,4}", right):
                raise ValueError("صيغة الرقم غير صحيحة")
            text = f"{left}.{right}"

    dec = Decimal(text)
    if dec <= 0:
        raise ValueError("المبلغ يجب أن يكون أكبر من صفر")
    if dec > Decimal("1000000000"):
        raise ValueError("المبلغ كبير جداً")
    return float(dec)


def generate_login(telegram_id: int) -> str:
    return f"ic{telegram_id}_{secrets.token_hex(3)}"


def generate_email(login: str) -> str:
    return f"{login}@players.ichancy.bot"


def generate_password() -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(12)) + "!"


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, f"• {esc(status)}")


def main_menu(is_admin: bool = False) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="💰 الرصيد", callback_data="menu:balance"),
            InlineKeyboardButton(text="📊 حالة النظام", callback_data="menu:status"),
        ],
        [
            InlineKeyboardButton(text="➕ إيداع", callback_data="menu:deposit"),
            InlineKeyboardButton(text="➖ سحب", callback_data="menu:withdraw"),
        ],
        [
            InlineKeyboardButton(text="🆕 إنشاء لاعب", callback_data="menu:register"),
            InlineKeyboardButton(text="👤 لاعبي", callback_data="menu:players"),
        ],
        [
            InlineKeyboardButton(text="🔗 ربط لاعب", callback_data="menu:link"),
            InlineKeyboardButton(text="🧾 العمليات", callback_data="menu:history"),
        ],
    ]
    if is_admin:
        rows.append([InlineKeyboardButton(text="⚙️ لوحة الإدارة", callback_data="menu:admin")])
    rows.append([InlineKeyboardButton(text="❓ المساعدة", callback_data="menu:help")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_menu(is_admin: bool = False) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔙 القائمة الرئيسية", callback_data="menu:main_admin" if is_admin else "menu:main")]]
    )


def cancel_button(back_data: str = "menu:main") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="❌ إلغاء", callback_data=back_data)]]
    )


def confirm_keyboard(yes_data: str, no_data: str = "menu:main") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ تأكيد", callback_data=yes_data),
                InlineKeyboardButton(text="❌ إلغاء", callback_data=no_data),
            ]
        ]
    )


def players_keyboard(players: list[dict[str, Any]], action: str) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"#{p['player_id']} {('(' + p['login'] + ')') if p.get('login') else ''}",
                callback_data=f"pick:{action}:{p['player_id']}",
            )
        ]
        for p in players[:25]
    ]
    rows.append([InlineKeyboardButton(text="🔙 رجوع", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔄 تجديد التوكن", callback_data="admin:signin"),
                InlineKeyboardButton(text="📡 فحص الوسيط", callback_data="admin:status"),
            ],
            [
                InlineKeyboardButton(text="🗝 تعيين RELAY_KEY", callback_data="admin:setkey"),
                InlineKeyboardButton(text="👤 بيانات الوكيل", callback_data="admin:setagent"),
            ],
            [
                InlineKeyboardButton(text="🛠 تبديل الصيانة", callback_data="admin:maintenance"),
                InlineKeyboardButton(text="👥 المدراء", callback_data="admin:admins"),
            ],
            [
                InlineKeyboardButton(text="🌐 تحديث Webhook", callback_data="admin:webhook"),
                InlineKeyboardButton(text="🔙 القائمة", callback_data="menu:main_admin"),
            ],
        ]
    )


def welcome_text(user: dict[str, Any], *, is_owner: bool = False) -> str:
    name = esc(user.get("first_name") or "عزيزي")
    owner_note = (
        "\n🎉 أنت أول مستخدم، تم تعيينك <b>مالكاً/مديراً</b> للبوت تلقائياً."
        if is_owner
        else ""
    )
    return (
        f"👋 مرحباً {name}!\n"
        f"بوت <b>iChancy</b> جاهز لإدارة عملياتك عبر وسيط YouChancy.\n"
        f"{owner_note}\n\n"
        "• العملة: <code>NPS</code> • الوكيل الأب: <code>2930767</code>\n"
        "• كل عملية تُسجّل بمفتاح منع تكرار فريد، ولا تُعاد تلقائياً عند عدم اليقين.\n\n"
        "اختر من القائمة بالأسفل أو اكتب /help لعرض الأوامر."
    )


def help_text() -> str:
    return (
        "📖 <b>أوامر البوت</b>\n\n"
        "/start — القائمة الرئيسية\n"
        "/balance — أرصدة حسابك المحلي (bot / iChancy)\n"
        "/register — إنشاء لاعب جديد تحت الوكيل 2930767\n"
        "/link &lt;player_id&gt; — ربط لاعب موجود بحسابك\n"
        "/players — عرض لاعبيك المرتبطين\n"
        "/deposit — إيداع NPS للاعب\n"
        "/withdraw — سحب NPS من لاعب\n"
        "/operation &lt;id&gt; — فحص حالة عملية مالية\n"
        "/history — آخر 10 عمليات لك\n"
        "/status — فحص الوسيط وIP الخروج وحالة التوكن\n"
        "/help — هذه القائمة\n\n"
        "<b>أوامر المدير فقط:</b>\n"
        "/signin — تسجيل دخول الوكيل وتجديد التوكن\n"
        "/setkey &lt;RELAY_KEY&gt; — ضبط مفتاح الوسيط (يُحذف نص الرسالة)\n"
        "/setagent &lt;user&gt; &lt;pass&gt; — ضبط بيانات الوكيل (يُحذف نص الرسالة)\n"
        "/reconcile &lt;id&gt; &lt;completed|failed&gt; &lt;upstream_status&gt; — مطابقة عملية معلّقة\n"
        "/setadmin &lt;telegram_id&gt; — منح/سحب صلاحية الإدارة\n"
        "/setwebhook — تحديث رابط Webhook بعد النشر\n"
    )


def account_text(account: dict[str, Any]) -> str:
    return (
        "💰 <b>أرصدة الحساب المحلي</b>\n\n"
        f"الحساب: {code(account.get('accountId'))}\n"
        f"رصيد البوت (botBalance): <b>{fmt_amount(account.get('botBalance'))} {CURRENCY}</b>\n"
        f"رصيد iChancy (ichancyBalance): <b>{fmt_amount(account.get('ichancyBalance'))} {CURRENCY}</b>\n\n"
        "ℹ️ يُخصم الإيداع من رصيد البوت، ويُحجز السحب من رصيد iChancy."
    )


def operation_text(op: dict[str, Any], remote: dict[str, Any] | None = None) -> str:
    lines = [
        f"🧾 <b>العملية:</b> {code(op.get('id'))}",
        f"النوع: {'إيداع ⬇️' if op.get('kind') == 'deposit' else 'سحب ⬆️'}",
        f"المبلغ: <b>{fmt_amount(abs(float(op.get('amount', 0))))} {CURRENCY}</b>",
        f"اللاعب: {code(op.get('player_id'))}",
        f"الحالة المحلية: {status_label(str(op.get('status', '')))}",
    ]
    if remote:
        lines.append(f"حالة الوسيط: {code(remote.get('status', 'غير محددة'))}")
        if remote.get("kind"):
            lines.append(f"الاتجاه: {code(remote['kind'])}")
        if remote.get("updatedAt"):
            lines.append(f"آخر تحديث: {code(remote['updatedAt'])}")
    if op.get("note"):
        lines.append(f"ملاحظة: {esc(op['note'])[:250]}")
    return "\n".join(lines)
