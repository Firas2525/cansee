from __future__ import annotations

from aiogram import Router

from . import account, admin, common, finance, players


def get_routers() -> list[Router]:
    return [common.router, account.router, players.router, finance.router, admin.router]
